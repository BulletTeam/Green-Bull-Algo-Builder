"""Bounded, explicit historical dispatcher primitives. No background loop.

Only trusted server-side identity pool enumerates active owners. The actual
claim and publication continue to use DB-enforced owner/revision/lease gates.
A host may schedule tick() in a dedicated historical supervisor later; this
module never starts one or changes any production configuration.
"""
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from uuid import UUID

from sqlalchemy import text
from desk_auth import Denied
from . import long_backtest_worker as worker
from . import long_backtest_worker_runtime as runtime
from . import long_backtest_worker_capacity as capacity
from . import pg_backtest_long_jobs as jobs
from .backtest_long_saved_policy import LongSavedBacktestPolicy
from .long_backtest_supervisor_link import FULL_WINDOWS

MAX_OWNER_PAGE=32
MAX_JOB_PAGE=64
READY_SECONDS=15


def _bounded(after,limit,maximum):
    if after is not None and type(after) is not UUID:
        raise ValueError("trusted UUID keyset required")
    if type(limit) is not int or not 1<=limit<=maximum:
        raise ValueError("invalid historical dispatch page")


def active_owner_page(identity,after=None,limit=MAX_OWNER_PAGE):
    if identity.service!="identity":
        raise ValueError("trusted identity pool required")
    _bounded(after,limit,MAX_OWNER_PAGE)
    with identity.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION READ ONLY")
        rows=c.execute(text("""SELECT uid FROM gb_identity.users WHERE active
            AND (CAST(:after AS uuid) IS NULL OR uid>CAST(:after AS uuid))
            ORDER BY uid LIMIT :limit"""),{"after":after,"limit":limit+1}).scalars().all()
    if any(type(v) is not UUID for v in rows):
        raise ValueError("invalid historical owner identity")
    return tuple(rows[:limit]), rows[limit-1] if len(rows)>limit else None


def _recover_expired_page(workspace,owner,policy,bootstrap,after=None,limit=MAX_JOB_PAGE):
    """DB-clock expiration + same immutable policy/source retry, bounded keyset.

    No new source is invented. Stored source hashes are retained; worker reopen
    will independently verify exact generation (or fail closed). No raw table
    privileges to the job-state relation are added.
    """
    if workspace.service!="workspace" or type(owner) is not UUID or type(policy) is not LongSavedBacktestPolicy:
        raise ValueError("trusted historical recovery scope required")
    _bounded(after,limit,MAX_JOB_PAGE)
    if not runtime.still_enabled(bootstrap):
        raise ValueError("historical worker unavailable")
    with workspace.workspace(owner) as c:
        rows=c.execute(text("""SELECT run_id FROM gb_private.long_backtest_jobs
            WHERE owner_id=:owner AND (CAST(:after AS uuid) IS NULL OR run_id>CAST(:after AS uuid))
            ORDER BY run_id LIMIT :limit"""),{"owner":owner,"after":after,"limit":limit+1}).scalars().all()
    if any(type(v) is not UUID for v in rows):
        raise ValueError("invalid historical job identity")
    recovered=0
    for rid in rows[:limit]:
        if not runtime.still_enabled(bootstrap):
            raise ValueError("historical worker unavailable")
        try:
            with workspace.workspace(owner) as c:
                state=jobs.inspect(c,owner,rid)
                if state["policy"]!=policy.receipt():
                    continue
                if state["state"]=="running":
                    now=c.execute(text("SELECT clock_timestamp()")).scalar_one()
                    if state["lease_until"]>now:
                        continue
                    # Transition rechecks expiry using actual DB clock/row lock.
                    if jobs.interrupt_expired(c,owner,rid)!="interrupted":
                        continue
                elif state["state"]!="interrupted":
                    continue
                if jobs.requeue(c,owner,rid,state["source_hash"])=="queued":
                    recovered+=1
        except Denied:
            # Owner/revision/source changed, concurrent retry or cancellation.
            # This transaction rolls back; never force a transition.
            continue
    return recovered, rows[limit-1] if len(rows)>limit else None


@dataclass(frozen=True,slots=True)
class DispatchCursor:
    owner_after:UUID|None=None
    owner:UUID|None=None
    job_after:UUID|None=None


class Dispatcher:
    def __init__(self,identity,workspace,policy,engine_sha256,profile,limits,*,
                 local_path,core_path,slot_path,lease_seconds=60):
        if (identity.service!="identity" or workspace.service!="workspace"
                or type(policy) is not LongSavedBacktestPolicy):
            raise ValueError("dedicated historical dispatcher roles required")
        self.identity=identity
        self.workspace=workspace
        self.policy=policy
        self.engine_sha256=engine_sha256
        self.profile=profile
        self.limits=limits
        self.local_path=local_path
        self.core_path=core_path
        self.slot_path=slot_path
        self.lease_seconds=lease_seconds
        self._heartbeat=None
        self._lock=Lock()

    def _prepare(self):
        if not runtime.enabled():
            self._heartbeat=None
            raise ValueError("historical worker disabled")
        self._heartbeat=None
        capacity.admit(self.profile,self.limits,
            capacity.probe_linux(self.local_path,self.core_path),self.policy,self.engine_sha256)
        bootstrap=runtime.preflight(self.engine_sha256)
        runtime.verify_supervisor_pool(self.identity,bootstrap,"identity")
        runtime.verify_supervisor_pool(self.workspace,bootstrap,"workspace")
        if not self.identity.check_ready() or not self.workspace.check_ready():
            raise ValueError("historical supervisor pools unavailable")
        if not runtime.still_enabled(bootstrap):
            raise ValueError("historical bootstrap changed")
        self._heartbeat=(monotonic(),bootstrap)

    def readiness(self,owner,saved,scope=None):
        """Compatible with LongBacktestHttp(owner, saved, scope) callback.

        A fresh successful tick and complete measured full-window envelope are
        required. Merely having the classes, fixtures or feature flag is not
        readiness. No vault reads or DB claims when disabled/stale.
        """
        evidence=self._heartbeat
        if (not runtime.enabled() or evidence is None
                or monotonic()-evidence[0]>=READY_SECONDS):
            return None,"worker_unavailable"
        if self.policy.input.calendar_days not in FULL_WINDOWS:
            return None,"full_window_policy_unavailable"
        # Owner/revision already authenticated by the caller; no workspace
        # transaction or source scan in this bounded readiness path.
        if (type(owner) is not UUID or type(saved) is not dict
                or type(saved.get("instrument")) is not str
                or saved["instrument"] not in worker.source_authority.INSTRUMENTS
                or not capacity._hash(saved.get("snapshot_hash"))):
            return None,"worker_unavailable"
        if scope is not None:
            try:
                if (type(scope) is not dict or set(scope)!={"instrument","first","last"}
                        or scope["instrument"]!=saved["instrument"]):
                    raise ValueError()
                first,last=worker.source_authority._scope(scope["instrument"],scope["first"],scope["last"])
                if (last-first).days+1>self.policy.input.calendar_days:
                    raise ValueError()
            except (ValueError,TypeError,KeyError):
                return None,"full_window_policy_unavailable"
        if not runtime.still_enabled(evidence[1]):
            return None,"worker_unavailable"
        return self.policy,None

    def tick(self,cursor=DispatchCursor()):
        """One bounded owner/recovery page and at most one spawned job.

        Caller's cursor persists across sweeps; None means idle/end of pass.
        This is an explicit synchronous trusted supervisor entry, not HTTP.
        """
        if type(cursor) is not DispatchCursor:
            raise ValueError("invalid historical dispatch cursor")
        if not self._lock.acquire(blocking=False):
            return cursor,"busy"
        try:
            self._prepare()
            owner=cursor.owner
            if owner is None:
                owners,_=active_owner_page(self.identity,cursor.owner_after,1)
                if not owners:
                    return DispatchCursor(),"idle"
                owner=owners[0]
            elif type(owner) is not UUID:
                raise ValueError("trusted historical owner required")
            # Revalidate owner before recovery/claim; never hold identity tx
            # across workspace transaction or heavy computation.
            with self.identity.transaction() as c:
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                active=c.execute(text("SELECT uid FROM gb_identity.users WHERE uid=:u AND active"),
                                 {"u":owner}).scalar_one_or_none()
            if active!=owner:
                return DispatchCursor(owner_after=owner),"owner_unavailable"
            _,job_after=_recover_expired_page(self.workspace,owner,self.policy,self._heartbeat[1],cursor.job_after)
            if job_after is not None:
                # Continue the same owner's bounded scan on another tick.
                return DispatchCursor(cursor.owner_after,owner,job_after),"recovery_page"
            try:
                result=worker.supervise_one(self.workspace,owner,self.policy,self.engine_sha256,
                    self.profile,self.limits,local_path=self.local_path,core_path=self.core_path,
                    slot_path=self.slot_path,lease_seconds=self.lease_seconds)
            except worker.HistoricalPolicyMismatch:
                # Preserve the queued request; other owners still get a turn.
                result="policy_mismatch"
            finally:
                # Long execution invalidates any previously advertised
                # freshness; only the next actual preflight can renew it.
                self._heartbeat=None
            # Refresh after a completed/idle supervised call; a stopped
            # worker or changed capacity cannot appear ready merely because
            # a previous tick started. Readiness remains short-lived.
            if result in (None,"succeeded","cancelled","failed"):
                self._prepare()
            return DispatchCursor(owner_after=owner),result or "idle"
        finally:
            self._lock.release()

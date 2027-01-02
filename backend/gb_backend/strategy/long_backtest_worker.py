"""One isolated historical Backtest worker lane (internal, not started here).

No HTTP/broker/Live/Paper/service startup. Dedicated host wiring supplies
historical workspace+reader pools from separate existing-role credentials,
an approved completed cold profile, and a trusted owner dispatcher.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import UUID
import fcntl
import importlib
import json
import multiprocessing
from multiprocessing.reduction import DupFd
import os
import stat
import time

from desk_auth import Denied
from . import pg_backtest_long_jobs as jobs
from . import pg_backtest_reports as reports
from . import pg_backtest_paged as paged
from . import pg_backtest_model_snapshots as model_store
from . import backtest_model_snapshot as codec
from . import backtest_source_snapshot as source_pipeline
from . import long_backtest_worker_capacity as capacity
from .backtest_long_input_policy import LongInputPolicy
from .backtest_long_saved_policy import LongSavedBacktestPolicy
from .pg_strategy_library import lock_active_revision, export_owned
from ..database import backtest_source_generation as source_authority

# Fixed historical-only credential bootstrap. No arbitrary import path or
# credentials from jobs/requests. Production startup is separate.
_RUNTIME_FACTORY="gb_backend.strategy.long_backtest_worker_runtime"


class HistoricalPolicyMismatch(ValueError):
    """A queued job is bound to a different approved policy; lease rolled back."""


@dataclass(frozen=True,slots=True)
class Lease:
    owner:UUID
    run_id:UUID
    epoch:int
    token:UUID
    seconds:int

    def __post_init__(self):
        if (any(type(x) is not UUID for x in (self.owner,self.run_id,self.token))
                or type(self.epoch) is not int or self.epoch<1
                or type(self.seconds) is not int or not 1<=self.seconds<=300):
            raise ValueError("invalid internal historical lease")


@dataclass(frozen=True,slots=True)
class WorkerContext:
    pid:int
    supervisor_pid:int
    lock_fd:int

    def verify_isolated(self):
        if self.pid!=os.getpid() or self.pid==self.supervisor_pid or not stat.S_ISREG(os.fstat(self.lock_fd).st_mode):
            raise ValueError("historical evaluator must be isolated")
        # Spawned child owns a duplicate of the same OS lock description;
        # it remains held if the supervisor crashes after the handoff.
        fcntl.flock(self.lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)


@dataclass(frozen=True,slots=True)
class HistoricalDependencies:
    workspace:object
    reader:object
    engine:object
    close:object


def _policy(job):
    receipt=job["policy"]
    if type(receipt) is not dict or type(receipt.get("input")) is not dict:
        raise ValueError("exact admitted long Backtest policy missing")
    policy=LongSavedBacktestPolicy(input=LongInputPolicy(**receipt["input"]),
        **{k:v for k,v in receipt.items() if k!="input"})
    if policy.receipt()!=receipt:
        raise ValueError("stored long Backtest policy mismatch")
    return policy


def _saved(workspace,lease):
    with workspace.workspace(lease.owner) as c:
        job=jobs.inspect(c,lease.owner,lease.run_id)
        if job["state"]!="running" or job["lease_epoch"]!=lease.epoch:
            raise Denied("long_backtest_lease_unavailable")
        lock_active_revision(c,lease.owner,UUID(job["strategy_id"]),job["snapshot_hash"],instrument=job["instrument"])
        # Exact active owner/revision and live DB-clock lease in same short
        # transaction before expensive work; parent renews independently.
        jobs.renew(c,lease.owner,lease.run_id,lease.epoch,lease.token,lease.seconds)
        saved=export_owned(c,lease.owner,job["strategy_id"])
        if saved["snapshot_hash"]!=job["snapshot_hash"]:
            raise Denied("long_backtest_binding_conflict")
    return job,saved


def _source_binding(coverage,prepared):
    m=prepared.published.manifest
    return dict(source="existing_archive",routing=None,coverage_token=coverage["coverage_token"],
        dataset_sha256=prepared.receipt["dataset_sha256"],strategy_id=coverage["strategy_id"],
        revision_hash=coverage["snapshot_hash"],scope=dict(prepared.receipt["scope"]),
        snapshot=dict(generation=prepared.receipt["source_generation"],model_sha256=m.model_sha256,
            seal_sha256=m.seal_sha256,receipt_sha256=m.receipt_sha256,binding_sha256=m.binding_sha256,
            engine_sha256=prepared.binding["engine_sha256"]))


def _reopen_prepared(workspace,reader,lease,job,engine):
    """Read exact retained model manifest by immutable scoped hashes.

    No raw archive rescan, latest-source fallback, reconstruction in this
    helper or stale source replacement. Existing verified snapshot reader
    subsequently rebuilds typed model exactly once for evaluation.
    """
    expected=job["source"]
    snap=expected["snapshot"]
    scope=job["scope"]
    if (expected["dataset_sha256"] is None or snap["engine_sha256"]!=source_pipeline._engine_sha(engine)
            or any(snap["generation"].get(k)!=scope[k] for k in ("instrument","first","last"))):
        raise Denied("archive_coverage_changed")
    source_authority._validate_expected(snap["generation"])
    with workspace.workspace(lease.owner) as c:
        row=reports._q(c,"""SELECT s.attempt_id,f.manifest
            FROM gb_private.model_snapshot_seals s
            JOIN gb_private.model_snapshot_attempts a USING(owner_id,attempt_id)
            JOIN gb_private.model_snapshot_frozen f USING(owner_id,attempt_id)
            WHERE s.owner_id=:u AND s.strategy_id=:s AND s.revision_hash=:rev
              AND s.instrument=:inst AND s.first_day=CAST(:first AS date)
              AND s.last_day=CAST(:last AS date) AND s.source_hash=:dataset
              AND s.receipt_hash=:receipt AND s.engine_hash=:engine AND s.codec_version=:ver
              AND s.seal_hash=:seal AND a.binding_hash=:binding AND a.model_hash=:model""",
              u=lease.owner,s=UUID(job["strategy_id"]),rev=job["snapshot_hash"],
              inst=scope["instrument"],first=scope["first"],last=scope["last"],
              dataset=expected["dataset_sha256"],receipt=snap["receipt_sha256"],
              engine=snap["engine_sha256"],ver=codec.VERSION,seal=snap["seal_sha256"],
              binding=snap["binding_sha256"],model=snap["model_sha256"]).mappings().first()
    if row is None:
        raise Denied("archive_coverage_changed")
    raw=bytes(row["manifest"])
    if not 0<len(raw)<=codec.MAX_MANIFEST_BYTES:
        raise Denied("archive_coverage_changed")
    metadata=json.loads(raw)
    receipt=json.loads(metadata["receipt_json"])
    binding=json.loads(metadata["binding_json"])
    decoded=codec.decode_model_snapshot(raw,receipt,binding)
    if (decoded.model_sha256!=snap["model_sha256"] or decoded.seal_sha256!=snap["seal_sha256"]
            or decoded.receipt_sha256!=snap["receipt_sha256"] or decoded.binding_sha256!=snap["binding_sha256"]
            or receipt.get("dataset_sha256")!=expected["dataset_sha256"]
            or receipt.get("source_generation")!=snap["generation"]
            or binding!=dict(owner_id=str(lease.owner),strategy_id=job["strategy_id"],
                snapshot_hash=job["snapshot_hash"],engine_sha256=snap["engine_sha256"],**scope)):
        raise Denied("archive_coverage_changed")
    with source_authority.publication_guard(reader,snap["generation"]):
        published=model_store.get_published(workspace,lease.owner,receipt,binding)
    if published is None or published.attempt_id!=row["attempt_id"] or published.manifest!=decoded:
        raise Denied("archive_coverage_changed")
    return source_pipeline.PreparedSourceSnapshot(receipt,binding,published)


def execute_claimed_job(deps,context,lease,profile,limits,local_path,core_path):
    """Heavy computation runs only in an isolated historical child process.

    This is not a production source/coverage claim. Missing exact approved
    cold profile, stale authority or invalid lease fails closed.
    """
    context.verify_isolated()
    if (type(deps) is not HistoricalDependencies or deps.workspace.service!="workspace"
            or deps.reader.service!="reader"):
        raise ValueError("historical-only workspace and reader required")
    workspace,reader,engine=deps.workspace,deps.reader,deps.engine
    job,saved=_saved(workspace,lease)
    policy=_policy(job)
    engine_sha=source_pipeline._engine_sha(engine)
    capacity.admit(profile,limits,capacity.probe_linux(local_path,core_path),policy,engine_sha)
    return _execute_admitted_job(deps,context,lease,job,saved,policy)


def _execute_admitted_job(deps,context,lease,job,saved,policy):
    """Private historical pipeline after independent admission; no public caller."""
    context.verify_isolated()
    workspace,reader,engine=deps.workspace,deps.reader,deps.engine
    scope=job["scope"]
    if job["source"] is None:
        prepared=source_pipeline.prepare_source_snapshot(reader,workspace,lease.owner,
            saved["strategy_id"],saved["snapshot_hash"],scope,engine,capacity_admitted=True,
            max_rows=policy.input.max_raw_option_rows,max_series=policy.input.max_series,
            payload_budget=policy.max_model_payload_bytes,frame_budget=policy.max_model_frames,
            long_policy=policy)
    else:
        prepared=_reopen_prepared(workspace,reader,lease,job,engine)
    # Pure metadata, no Preview engine evaluation here.
    coverage,checked,_,_,_=source_pipeline.snapshot_coverage_contract(lease.owner,saved,prepared,
        archive_end=scope["last"],long_policy=policy,explicit_scope=scope)
    if checked!=scope:
        raise Denied("archive_coverage_changed")
    binding=_source_binding(coverage,prepared)
    with workspace.workspace(lease.owner) as c:
        source_hash=jobs.bind_source(c,lease.owner,lease.run_id,lease.epoch,lease.token,binding)
    if job["source_hash"] is not None and job["source_hash"]!=source_hash:
        raise Denied("archive_coverage_changed")

    def transaction():
        return workspace.workspace(lease.owner)

    def retain_completed(actual,candidate,render_trade):
        if (actual["coverage_token"]!=coverage["coverage_token"]
                or candidate.get("dataset")!=prepared.receipt
                or candidate.get("strategy_id")!=saved["strategy_id"]
                or candidate.get("snapshot_hash")!=saved["snapshot_hash"]
                or candidate.get("backtest_performed") is not True
                or candidate.get("execution_eligible") is not False
                or candidate.get("live_orders_enabled") is not False):
            raise Denied("archive_coverage_changed")
        def final_binding(c):
            exact=jobs.authorize_publication(c,lease.owner,lease.run_id,lease.epoch,
                lease.token,source_hash)
            if exact!=binding or source_pipeline._engine_sha(engine)!=snap_engine:
                raise Denied("archive_coverage_changed")
            return exact
        snap_engine=binding["snapshot"]["engine_sha256"]
        gen=binding["snapshot"]["generation"]
        return paged.retain_paged(transaction,lease.owner,lease.run_id,job["request_hash"],saved,
            dict(candidate,archive_source="existing_archive"),render_trade,
            binding=binding,recheck_binding=final_binding,
            publication_guard=lambda:source_authority.publication_guard(reader,gen),
            bounded_policy=policy,**policy.page_limits())

    # Exactly one full engine evaluation, not preview and then run.
    source_pipeline.saved_snapshot_availability(reader,workspace,lease.owner,saved,prepared,
        archive_end=scope["last"],explicit_scope=scope,long_policy=policy,
        full_window_request=(coverage["max_days"],coverage["coverage_token"]),
        retain_completed=retain_completed)
    with workspace.workspace(lease.owner) as c:
        final=jobs.inspect(c,lease.owner,lease.run_id)
        if final["state"]!="succeeded" or final["source_hash"]!=source_hash:
            raise Denied("long_backtest_binding_conflict")
    # No giant result or confidential source witness through IPC.
    return "succeeded"


@contextmanager
def exclusive_slot(local_path,slot_path):
    """One process/model per existing host slot, no lockfile deletion."""
    local=Path(local_path).resolve(strict=True)
    slot=Path(slot_path)
    if not local.is_dir() or slot.parent.resolve(strict=True)!=local or slot.name!="long_backtest.slot":
        raise ValueError("explicit historical worker slot required")
    fd=os.open(str(slot),os.O_CREAT|os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise ValueError("unsafe historical worker slot")
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        yield fd
    finally:
        os.close(fd)


def _child_main(handle,supervisor_pid,lease,profile,limits,local_path,core_path,bootstrap):
    fd=None
    try:
        fd=handle.detach()
        context=WorkerContext(os.getpid(),supervisor_pid,fd)
        context.verify_isolated()
        # Spawn passes only an immutable nonsecret descriptor, and the
        # dedicated child opens only historical DB pools.
        adapter=importlib.import_module(_RUNTIME_FACTORY)
        deps=adapter.make_historical_dependencies(bootstrap)
        if type(deps) is not HistoricalDependencies or not callable(deps.close):
            raise ValueError("invalid historical dependency bootstrap")
        try:
            try:
                execute_claimed_job(deps,context,lease,profile,limits,local_path,core_path)
            except Denied as exc:
                reason={"archive_coverage_changed":"source_changed",
                    "archive_coverage_unavailable":"source_changed",
                    "long_backtest_binding_conflict":"source_changed",
                    "backtest_staging_quota_unavailable":"storage_quota",
                    "strategy_revision_conflict":"revision_unavailable",
                    "not_found":"revision_unavailable"}.get(exc.code)
                # Only a current lease may record a deterministic failure.
                # Unknown/expired/cancelled failures remain restartable by
                # lease expiry, never by a child asserting its own success.
                if reason is not None:
                    try:
                        with deps.workspace.workspace(lease.owner) as c:
                            jobs.fail(c,lease.owner,lease.run_id,lease.epoch,lease.token,reason)
                    except Denied:pass
                raise
        finally:
            deps.close()
    except BaseException:
        # Never emit raw exception text, credential paths or source data
        # across the process boundary. DB state is the authoritative result.
        raise SystemExit(1) from None
    finally:
        if fd is not None:os.close(fd)


def _process_resource(pid):
    # Read only the exact child PID; Process.is_alive() is checked by caller.
    try:
        status=Path(f"/proc/{pid}/status").read_text()
        rss=next(int(line.split()[1])*1024 for line in status.splitlines() if line.startswith("VmRSS:"))
        tail=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
        # Fields 14/15 are utime/stime; tail starts after field 2.
        cpu=(int(tail[11])+int(tail[12]))*1000//os.sysconf("SC_CLK_TCK")
        return rss,cpu
    except (OSError,ValueError,StopIteration,IndexError) as exc:
        raise ValueError("historical worker process resource evidence unavailable") from exc


def _stop(process):
    if process.is_alive():
        process.terminate()
        process.join(timeout=3)
    if process.is_alive():
        process.kill()
        process.join(timeout=3)
    if process.is_alive():
        raise RuntimeError("historical child did not terminate")


def supervise_one(workspace,owner,policy,engine_sha256,profile,limits,*,local_path,core_path,
                  slot_path,lease_seconds=60,poll_seconds=0.5):
    """Private one-owner/one-slot supervisor entry; no service loop.

    Missing or disabled historical bootstrap fails before claiming anything.
    No actual startup is part of this repository implementation.
    """
    if (type(owner) is not UUID or workspace.service!="workspace"
            or type(lease_seconds) is not int or not 3<=lease_seconds<=300
            or type(poll_seconds) not in (int,float) or not 0<poll_seconds<lease_seconds/3):
        raise ValueError("invalid historical supervisor scope")
    adapter=importlib.import_module(_RUNTIME_FACTORY)
    if not adapter.enabled():
        raise ValueError("historical worker disabled")
    with exclusive_slot(local_path,slot_path) as fd:
        if fd is None:return None
        initial=capacity.probe_linux(local_path,core_path)
        capacity.admit(profile,limits,initial,policy,engine_sha256)
        bootstrap=adapter.preflight(engine_sha256)
        adapter.verify_supervisor_pool(workspace,bootstrap,"workspace")
        if not adapter.still_enabled(bootstrap):
            raise ValueError("historical bootstrap changed")
        with workspace.workspace(owner) as c:
            claim=jobs.claim_next(c,owner,lease_seconds)
            if claim is None:return None
            job=claim["job"]
            lease=Lease(owner,UUID(job["run_id"]),claim["lease_epoch"],claim["lease_id"],lease_seconds)
            if job["policy"]!=policy.receipt():
                # Raising inside the transaction rolls back the lease claim
                # and attempt increment. A different admitted policy is not
                # proof of invalid user input.
                raise HistoricalPolicyMismatch("queued historical policy mismatch")
        process=multiprocessing.get_context("spawn").Process(target=_child_main,
            args=(DupFd(fd),os.getpid(),lease,profile,limits,str(local_path),str(core_path),bootstrap),
            name="green-bull-historical-backtest")
        started=time.monotonic()
        next_renew=started+lease_seconds/3
        process.start()
        try:
            while process.is_alive():
                now=time.monotonic()
                process.join(timeout=poll_seconds)
                if not process.is_alive():break
                if not adapter.still_enabled(bootstrap):
                    _stop(process)
                    break
                try:
                    rss,cpu=_process_resource(process.pid)
                    capacity.check_running_capacity(initial,capacity.probe_linux(local_path,core_path),
                        limits,rss,cpu,int((time.monotonic()-started)*1000))
                except ValueError:
                    if not process.is_alive():break
                    _stop(process)
                    # Keep immutable successful parent if a commit won the
                    # race; stale lease cannot record failure.
                    try:
                        with workspace.workspace(owner) as c:
                            state=jobs.inspect(c,owner,lease.run_id)["state"]
                            if state=="running":
                                jobs.fail(c,owner,lease.run_id,lease.epoch,lease.token,"engine_failed")
                    except Denied:pass
                    break
                if now>=next_renew:
                    stop=False
                    try:
                        with workspace.workspace(owner) as c:
                            current=jobs.inspect(c,owner,lease.run_id)
                            if current["state"]!="running" or current["lease_epoch"]!=lease.epoch:
                                stop=True
                            else:
                                try:
                                    lock_active_revision(c,owner,UUID(current["strategy_id"]),
                                        current["snapshot_hash"],instrument=current["instrument"])
                                except Denied:
                                    jobs.fail(c,owner,lease.run_id,lease.epoch,lease.token,"revision_unavailable")
                                    stop=True
                                if not stop:
                                    jobs.renew(c,owner,lease.run_id,lease.epoch,lease.token,lease.seconds)
                    except Denied:
                        stop=True
                    # Never wait for a process while holding a core DB txn.
                    if stop:
                        _stop(process);break
                    next_renew=time.monotonic()+lease_seconds/3
        finally:
            _stop(process)
            process.join(timeout=0)
            process.close()
        with workspace.workspace(owner) as c:
            final=jobs.inspect(c,owner,lease.run_id)
        # A crashed child never claims success from its exit status. Leave
        # current running lease to expire, then existing explicit recovery
        # may retry the same immutable request/source under a new epoch.
        return final["state"]

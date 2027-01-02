"""Authenticated, bounded long saved Backtest HTTP contract.

Registration has separate disposable-test and dedicated production-supervisor
paths. Both require worker/capacity admission; confirmed data coverage still
comes only from the exact worker result. No HTTP caller supplies an owner, lease, policy, source hash or
engine authority. Start queues work; it never evaluates or imports data.
"""
from datetime import date,datetime,timedelta
import json
from uuid import UUID
from sqlalchemy import text
from starlette.responses import Response

from desk_auth import Denied
from gb_backend.database.derivative_plans import IST
from gb_backend.strategy import pg_backtest_long_jobs as jobs
from gb_backend.strategy import pg_backtest_result_views as views
from gb_backend.strategy.pg_backtest_reports import parse_run_id
from gb_backend.strategy.pg_backtest_paged import read_paged_chart
from gb_backend.strategy.revision_review import owned_revision
from gb_backend.strategy.backtest_long_input_policy import MAX_LONG_BACKTEST_CALENDAR_DAYS
from gb_backend.strategy.long_backtest_supervisor_link import FULL_WINDOWS

PREFIX="/api/workspace/backtest/long/"
KEYS={
    "capability":{"strategy_id","snapshot_hash"},
    "list":{"strategy_id","snapshot_hash","before"},
    "start":{"strategy_id","snapshot_hash","first","last","run_id"},
    "status":{"run_id"},
    "cancel":{"run_id"},
    "retry":{"run_id"},
    "summary":{"run_id"},
    "trade-page":{"run_id","page_ordinal"},
    "chart":{"run_id","trade_index","leg_index"},
}
PATHS=frozenset(PREFIX+k for k in KEYS)
MAX_RESPONSE=5*1024*1024
LIST_LIMIT=30
LOT_STATES={"queued","running","interrupted","cancelled","failed","succeeded"}
REASONS={"source_changed","revision_unavailable","invalid_input","storage_quota",
         "engine_failed","lease_expired","attempt_limit","user_cancelled","worker_unavailable",
         "capacity_unavailable","source_authority_unavailable","full_window_policy_unavailable"}


def _date(value):
    if type(value) is not str or len(value)!=10:
        raise ValueError("invalid archived calendar date")
    day=date.fromisoformat(value)
    if day.isoformat()!=value:raise ValueError("invalid archived calendar date")
    return day


def _status(job):
    if job["state"] not in LOT_STATES:raise ValueError("invalid long Backtest state")
    state=job["state"]
    bound=job.get("source_hash") is not None
    phase={"queued":"queued","interrupted":"interrupted","cancelled":"cancelled",
           "failed":"failed","succeeded":"completed"}.get(state)
    if state=="running":phase="evaluating_and_storing" if bound else "preparing_exact_archive"
    reason=job.get("reason")
    return dict(run_id=str(job["run_id"]),strategy_id=str(job["strategy_id"]),snapshot_hash=job["snapshot_hash"],
                instrument=job["instrument"],first=str(job["first"]),last=str(job["last"]),
                state=state,phase=phase,reason=reason if reason in REASONS else None,
                changed_at=job["changed_at"].isoformat(),
                retry_available=state in ("failed","interrupted") and reason not in
                    ("source_changed","revision_unavailable","invalid_input","attempt_limit") and
                    job.get("lease_epoch",0)<job.get("attempt_limit",0),
                result_available=state=="succeeded",execution_eligible=False,live_orders_enabled=False)


def bounded_response(value,status=200):
    """One bounded actual wire payload per summary/page/chart, never full array."""
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
    if len(raw)>MAX_RESPONSE:
        return Response(b'{"error":"long_backtest_response_too_large"}',413,media_type="application/json",
            headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    return Response(raw,status,media_type="application/json",
        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})


def job_error(code):
    status={"long_backtest_binding_conflict":409,"long_backtest_result_not_ready":409,
            "long_backtest_bounded_read_required":409,"long_backtest_new_run_required":409,
            "long_backtest_unavailable":503,"long_backtest_admission_unavailable":429,
            "long_backtest_lease_unavailable":409}.get(code)
    return None if status is None else bounded_response({"error":code},status)


class LongBacktestHttp:
    """A trusted readiness callback must return (admitted server policy, reason).

    It must actually check the existing worker/capacity/source authority,
    never return a synthetic ready flag. None denies new submission. The
    callback runs outside the authenticated workspace transaction and must
    remain bounded; it is not an archive scan, evaluator or quota writer.
    """
    def __init__(self,readiness):
        if not callable(readiness):raise ValueError("long Backtest readiness required")
        self.readiness=readiness

    def _policy(self,owner,saved,scope):
        from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
        policy,reason=self.readiness(owner,saved,scope)
        if policy is None:return None,reason if reason in REASONS else "worker_unavailable"
        if (type(policy) is not LongSavedBacktestPolicy or policy.input.calendar_days not in FULL_WINDOWS
                or policy.wide_chart_fixture_profile is not None):
            return None,"full_window_policy_unavailable"
        if scope is not None and (_date(scope["last"])-_date(scope["first"])).days+1>policy.input.calendar_days:
            return None,"full_window_policy_unavailable"
        return policy,None

    def _request(self,saved,body):
        first,last=_date(body["first"]),_date(body["last"])
        today=datetime.now(IST).date()
        if (not date(1990,1,1)<=first<=last<today
                or (last-first).days+1>MAX_LONG_BACKTEST_CALENDAR_DAYS):
            raise ValueError("choose exact completed start/end within reviewed historical bounds")
        general=saved["settings"]["general"]
        if ((general.get("from") and first<_date(general["from"])) or
                (general.get("to") and last>_date(general["to"])) or general.get("secondary_index")):
            raise ValueError("range outside saved strategy")
        return dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                    instrument=saved["instrument"],first=first.isoformat(),last=last.isoformat(),source="existing_archive")

    def _status_list(self,c,owner,body):
        sid=parse_run_id(body["strategy_id"]);revision=body["snapshot_hash"]
        from gb_backend.strategy.pg_strategy_library import revision_hash_valid
        if not revision_hash_valid(revision):raise ValueError("invalid saved revision")
        args=dict(u=owner,s=sid,h=revision,limit=LIST_LIMIT+1)
        before=body["before"];cursor=""
        if before is not None:
            rid=parse_run_id(before)
            row=c.execute(text("""SELECT created_at FROM gb_private.long_backtest_jobs
                WHERE owner_id=:u AND strategy_id=:s AND revision_hash=:h AND run_id=:r"""),
                dict(args,r=rid)).first()
            if row is None:raise Denied("not_found")
            args.update(t=row[0],r=rid)
            cursor="AND (j.created_at,j.run_id)<(:t,:r)"
        rows=c.execute(text(f"""SELECT j.run_id,j.strategy_id,j.revision_hash AS snapshot_hash,
            j.instrument,j.first_day AS first,j.last_day AS last,
            src.source_hash,st.state,st.changed_at,st.reason,st.lease_epoch,st.attempt_limit
            FROM gb_private.long_backtest_jobs j
            LEFT JOIN gb_private.long_backtest_job_sources src USING(owner_id,run_id)
            CROSS JOIN LATERAL gb_private.long_backtest_status(j.owner_id,j.run_id) st
            WHERE j.owner_id=:u AND j.strategy_id=:s AND j.revision_hash=:h {cursor}
            ORDER BY j.created_at DESC,j.run_id DESC LIMIT :limit"""),args).mappings().all()
        return dict(items=[_status(x) for x in rows[:LIST_LIMIT]],
                    next= str(rows[LIST_LIMIT-1]["run_id"]) if len(rows)>LIST_LIMIT else None)

    def reject_legacy(self,auth,token,body):
        """Keep old full report reader for non-job rows only."""
        if set(body)!={"run_id"}:return
        rid=parse_run_id(body["run_id"])
        with auth.workspace(token) as (c,owner):
            row=c.execute(text("""SELECT 1 FROM gb_private.long_backtest_jobs
                WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=rid)).first()
            if row is not None:raise Denied("long_backtest_bounded_read_required")

    def handle(self,auth,token,path,body):
        if path not in PATHS or type(body) is not dict or set(body)!=KEYS[path[len(PREFIX):]]:
            raise ValueError("invalid long Backtest request")
        action=path[len(PREFIX):]
        if action=="capability":
            with auth.workspace(token) as (c,owner):
                saved=owned_revision(c,owner,body["strategy_id"],body["snapshot_hash"])
            policy,reason=self._policy(owner,saved,None)
            general=saved["settings"]["general"]
            return 200,dict(available=policy is not None,reason=reason,
                max_calendar_days=policy.input.calendar_days if policy is not None else None,
                latest_completed_day=(datetime.now(IST).date()-timedelta(days=1)).isoformat(),
                saved_first=general.get("from"),saved_last=general.get("to"),source="existing_archive",
                execution_eligible=False,live_orders_enabled=False)
        if action=="list":
            with auth.workspace(token) as (c,owner):return 200,self._status_list(c,owner,body)
        if action=="start":
            rid=parse_run_id(body["run_id"])
            with auth.workspace(token) as (c,owner):
                try:previous=jobs.inspect(c,owner,rid)
                except Denied as exc:
                    if exc.code!="not_found":raise
                    previous=None
                if previous is not None:
                    request=dict(strategy_id=body["strategy_id"],snapshot_hash=body["snapshot_hash"],
                        instrument=previous["instrument"],first=body["first"],last=body["last"],source="existing_archive")
                    if request!=previous["request"]:raise Denied("long_backtest_binding_conflict")
                    return 200,_status(previous)
                saved=owned_revision(c,owner,body["strategy_id"],body["snapshot_hash"])
                request=self._request(saved,body)
            scope={k:request[k] for k in ("instrument","first","last")}
            policy,reason=self._policy(owner,saved,scope)
            if policy is None:return 503,{"error":"long_backtest_unavailable","reason":reason}
            with auth.workspace(token) as (c,principal):
                if principal!=owner:raise Denied("not_found")
                saved=owned_revision(c,owner,body["strategy_id"],body["snapshot_hash"])
                if self._request(saved,body)!=request:raise Denied("long_backtest_binding_conflict")
                job=jobs.submit(c,owner,rid,saved,request,scope,policy.receipt())
                return 202,_status(job)
        rid=parse_run_id(body["run_id"])
        if action=="retry":
            with auth.workspace(token) as (c,owner):
                job=jobs.inspect(c,owner,rid)
                if not _status(job)["retry_available"]:
                    raise Denied("long_backtest_new_run_required")
                saved=owned_revision(c,owner,job["strategy_id"],job["snapshot_hash"])
            policy,reason=self._policy(owner,saved,job["scope"])
            if policy is None:return 503,{"error":"long_backtest_unavailable","reason":reason}
            if policy.receipt()!=job["policy"]:raise Denied("long_backtest_new_run_required")
            with auth.workspace(token) as (c,principal):
                if principal!=owner:raise Denied("not_found")
                current=jobs.inspect(c,owner,rid)
                if current["source_hash"]!=job["source_hash"]:raise Denied("long_backtest_binding_conflict")
                jobs.requeue(c,owner,rid,job["source_hash"])
                return 202,_status(jobs.inspect(c,owner,rid))
        with auth.workspace(token) as (c,owner):
            job=jobs.inspect(c,owner,rid)
            if action=="status":return 200,_status(job)
            if action=="cancel":
                jobs.cancel(c,owner,rid)
                return 200,_status(jobs.inspect(c,owner,rid))
            if job["state"]!="succeeded":raise Denied("long_backtest_result_not_ready")
            # Core111 success is an actual parent insert; independently keep
            # the exact job/request result boundary in this public reader.
            row=c.execute(text("""SELECT request_hash,storage_format FROM gb_private.completed_backtest_reports
                WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=rid)).first()
            if row is None or tuple(row)!=(job["request_hash"],"paged_v1"):
                raise Denied("long_backtest_result_not_ready")
            if action=="summary":return 200,views.read_result_summary(c,owner,rid)
            if action=="trade-page":return 200,views.read_result_trade_page(c,owner,rid,body["page_ordinal"])
            if action=="chart":return 200,read_paged_chart(c,owner,rid,body["trade_index"],body["leg_index"])
        raise ValueError("invalid long Backtest operation")


class SupervisorLongBacktestHttp(LongBacktestHttp):
    """Production registration accepts only the dedicated local readiness link.

    With no verified live supervisor the existing capability returns an
    explicit unavailable reason, and start/retry cannot queue work. No test
    injection or historical worker bootstrap occurs in the Web process.
    """

    def __init__(self, socket_path, port):
        from gb_backend.strategy.long_backtest_supervisor_link import SupervisorReadiness
        super().__init__(SupervisorReadiness(socket_path, port))

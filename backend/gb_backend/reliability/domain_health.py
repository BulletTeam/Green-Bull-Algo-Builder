"""Bounded, redacted Desk-process diagnostics, not independent host uptime.

Only existing in-process health snapshots are read. No job invocation, provider
request, user/account/run identifiers, credentials or execution authority.
"""
from datetime import datetime,timezone
from math import isfinite


def _count(v):
    if type(v) is not int or not 0<=v<=10**15:raise ValueError("invalid health count")
    return v


def _age(v):
    if v is None:return None
    if type(v) not in (int,float) or not 0<=v<=10**12 or not isfinite(v):
        raise ValueError("invalid health age")
    return round(v,2)


def _enum(v,allowed):
    if v not in allowed:raise ValueError("invalid health state")
    return v


def _timestamp_age(v,now):
    if v is None:return None
    stamp=datetime.fromisoformat(v)
    if stamp.utcoffset() is None:raise ValueError("invalid health timestamp")
    return _age((now-stamp).total_seconds())


def _reconciliation(monitor):
    raw=monitor.health()
    state=_enum(raw["state"],("stopped","stalled","processing","idle","not_started"))
    worker=monitor.thread
    if worker is not None and not worker.is_alive() and state!="stopped":state="thread_unavailable"
    return dict(state=state,phase=_enum(raw["phase"],(None,"readonly","paper","review","active")),
        cycle_age_seconds=_age(raw["cycle_age_seconds"]),failures=_count(raw["failures"]),
        last_outcome=_enum(raw["last_outcome"],(None,"stopped","idle","observed","recovered","unavailable",
                                              "reviewed","processed","disabled","outside_regular_session")))


def _research(monitor,now):
    raw=monitor.snapshot([])
    if raw.get("source")!="canonical_stored_market" or raw.get("live") is not False or raw.get("execution_eligible") is not False:
        raise ValueError("invalid research health scope")
    return dict(state=_enum(raw["state"],("stopped","degraded","running","not_started")),
        last_cycle_age_seconds=_timestamp_age(raw["last_cycle"],now),completed_sweeps=_count(raw["completed_sweeps"]),
        retained=_count(raw["retained"]),deferred=_count(raw["deferred"]),checked=_count(raw["counters"]["checked"]),
        failed=_count(raw["counters"]["failed"]))


def _stress(monitor):
    raw=monitor.health()
    if raw.get("execution_eligible") is not False or raw.get("live_orders_enabled") is not False:
        raise ValueError("invalid stress health scope")
    state=_enum(raw["state"],("not_started","starting","processing","idle","stalled","stopping",
                              "thread_unavailable","stopped","unavailable"))
    if state=="unavailable":return dict(state=state)
    phase=_enum(raw["phase"],(None,"startup","observation","between_cycles"))
    cycle_age=_age(raw["cycle_age_seconds"]);last_age=_age(raw["last_cycle_age_seconds"])
    outcome=_enum(raw["last_outcome"],(None,"completed","partial","unavailable"))
    # No invented progress from an alive thread or malformed heartbeat.
    if ((phase in ("startup","observation"))!=(cycle_age is not None)
            or (last_age is None)!=(outcome is None)
            or (state=="starting" and phase!="startup")
            or (state=="processing" and phase!="observation")
            or (state=="idle" and (phase!="between_cycles" or last_age is None))
            or (state=="stalled" and cycle_age is None and last_age is None)):
        raise ValueError("invalid stress health evidence")
    return dict(state=state,phase=phase,cycle_age_seconds=cycle_age,
                last_cycle_age_seconds=last_age,last_outcome=outcome,failures=_count(raw["failures"]))

def _charts(sessions):
    raw=sessions.health_counts()
    state=_enum(raw["state"],("closed","observed","idle","unavailable"))
    if state=="unavailable":return dict(state=state)
    keys=("sessions","worker_alive","connecting","receiving","stopping","stopped","failed","inactive","revoked","unavailable")
    clean={k:_count(raw[k]) for k in keys}
    receipt_keys=("receiving_receipt_fresh","receiving_receipt_stale","receiving_receipt_unavailable")
    receipts={k:_count(raw[k]) for k in receipt_keys}
    if (clean["sessions"]>64 or clean["worker_alive"]>clean["sessions"] or
            sum(clean[k] for k in keys[2:])!=clean["sessions"] or
            clean["receiving"]>clean["worker_alive"] or sum(receipts.values())!=clean["receiving"]):
        raise ValueError("invalid chart worker health")
    return dict(state=state,**clean,**receipts)


def collect_desk_domain_health(auth,*,now=None):
    now=now or datetime.now(timezone.utc)
    def observe(attribute,probe):
        worker=getattr(auth,attribute,None)
        if worker is None:return dict(state="not_configured")
        try:return probe(worker)
        except Exception:return dict(state="unavailable")
    return dict(scope="desk_process_only",execution_eligible=False,
        reconciliation=observe("reconciliation_monitor",_reconciliation),
        stored_research=observe("research_monitor",lambda worker:_research(worker,now)),
        stress_observer=observe("stress_observer",_stress),
        chart_workers=observe("chart_sessions",_charts),
        paper_warmup=dict(state="configured" if callable(getattr(auth,"paper_warmup",None)) else "not_configured"))

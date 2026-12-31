"""Independent local observer. No order, strategy, or code authority.

The existing launcher owns process restart. This service only measures fixed
loopback listener reachability, DB reads and bounded host resources. A TCP
listener is not application readiness. Only its own notice journal has an
opt-in idempotent retry. Do not log raw exception messages.
"""
import argparse
import json
import logging
import os
import shutil
import signal
import socket
import time
from pathlib import Path
from threading import Event
from uuid import uuid4
from .heartbeat import private_dir,write_heartbeat

from sqlalchemy import text

LOG=logging.getLogger(__name__)
CHECKS=("market_port","builder_port","desk_port","identity_db","market_db","disk","memory","load")
STATES=("healthy","warning","critical","unavailable")
LOCK=573418694

def result(state,**evidence):
    return dict(state=state,evidence=evidence)

def tcp_probe(port):
    try:
        with socket.create_connection(("127.0.0.1",port),timeout=1):
            return result("healthy",kind="tcp_listener",port=port)
    except OSError:
        return result("critical",kind="tcp_listener",port=port,reason="unreachable")

def market_http_probe():
    """Fixed local HTTP liveness, no redirects or arbitrary URL."""
    from http.client import HTTPConnection,HTTPException
    conn=HTTPConnection("127.0.0.1",8000,timeout=2)
    try:
        start=time.monotonic()
        conn.request("GET","/health",headers={"Connection":"close"})
        response=conn.getresponse()
        body=response.read(1025)
        if response.status!=200 or len(body)>1024:
            return result("critical",kind="http_liveness",reason="unexpected_health_response")
        # Keep exact JSON object pairs: duplicate keys must not be silently
        # overwritten, and Python's bool/int equality is not protocol identity.
        payload=json.loads(body,object_pairs_hook=tuple)
        if type(payload) is not tuple or len(payload)!=1 or payload[0][0]!="ok" or payload[0][1] is not True:
            return result("critical",kind="http_liveness",reason="unexpected_health_response")
        ms=round((time.monotonic()-start)*1000)
        return result("warning" if ms>=1000 else "healthy",kind="http_liveness",latency_ms=ms)
    except (OSError,HTTPException,ValueError,UnicodeError):
        return result("critical",kind="http_liveness",reason="health_request_unavailable")
    finally:conn.close()

def db_probe(pool):
    if pool is None:return result("unavailable",reason="not_configured")
    try:
        start=time.monotonic()
        with pool.transaction() as c:
            if c.execute(text("SELECT 1")).scalar_one()!=1:raise RuntimeError()
        ms=round((time.monotonic()-start)*1000)
        return result("warning" if ms>=1000 else "healthy",kind="select_1",latency_ms=ms)
    except Exception:
        return result("critical",kind="select_1",reason="query_unavailable")

def disk_probe(directory):
    try:
        total,_,free=shutil.disk_usage(directory)
        if total<=0:raise ValueError()
        pct=round(100*free/total,2)
        state="critical" if free<256*1024**2 or pct<2 else "warning" if free<1024**3 or pct<5 else "healthy"
        return result(state,free_bytes=free,total_bytes=total,free_pct=pct)
    except (OSError,ValueError):
        return result("unavailable",reason="disk_probe_unavailable")

def ingestion_guard(home, reserve_bytes=1_000_000_000, *, volumes=(), free=None, paused=None):
    """Shared stop decision for acquisition and archive writes; no data mutation."""
    if type(reserve_bytes) is not int or reserve_bytes < 1_000_000_000:
        raise ValueError("invalid storage reserve")
    home=Path(home)
    if (paused() if paused is not None else any((home/name).exists() for name in
            (".central_sync.pause", ".pg_archive_sync.pause"))):
        return "paused"
    try:
        available=free() if free is not None else min(shutil.disk_usage(p).free for p in (home,*volumes))
        if type(available) is not int or available < reserve_bytes:
            return "low_storage"
    except OSError:
        return "low_storage"
    return None


def memory_probe(path=Path("/proc/meminfo")):
    try:
        values={}
        with path.open() as f:
            for line in f:
                name,sep,value=line.partition(":")
                if sep and name in ("MemTotal","MemAvailable"):
                    values[name]=int(value.split()[0])*1024
        total,free=values["MemTotal"],values["MemAvailable"]
        if not 0<=free<=total or total<=0:raise ValueError()
        pct=round(100*free/total,2)
        return result("critical" if pct<3 else "warning" if pct<10 else "healthy",
                      available_bytes=free,total_bytes=total,available_pct=pct,kind="host_memory")
    except (OSError,ValueError,KeyError,IndexError):
        return result("unavailable",reason="memory_probe_unavailable")

def load_probe():
    try:
        load=round(os.getloadavg()[0],2);cpus=os.cpu_count() or 1
        return result("warning" if load>cpus*2 else "healthy",load_1m=load,logical_cpus=cpus,kind="host_load")
    except (OSError,AttributeError):
        return result("unavailable",reason="load_probe_unavailable")

def collect(identity,market,directory,desk_port=8443):
    return dict(market_port=market_http_probe(),builder_port=tcp_probe(8001),desk_port=tcp_probe(desk_port),
                identity_db=db_probe(identity),market_db=db_probe(market),disk=disk_probe(directory),
                memory=memory_probe(),load=load_probe())

# Only fixed probe evidence may enter the durable host journal. Reject raw
# exception strings, arbitrary payloads, nested values and secret fields.
EVIDENCE_TEXT={
    "kind":frozenset(("tcp_listener","http_liveness","select_1","host_memory","host_load")),
    "reason":frozenset(("unreachable","unexpected_health_response","health_request_unavailable",
                       "not_configured","query_unavailable","disk_probe_unavailable",
                       "memory_probe_unavailable","load_probe_unavailable","probe_failed"))
}
EVIDENCE_NUMERIC=frozenset(("port","latency_ms","free_bytes","total_bytes","free_pct",
                            "available_bytes","available_pct","load_1m","logical_cpus","interval_seconds"))

def validate_probe_evidence(evidence):
    """Redact at both journal write and presentation boundaries."""
    import math
    if not isinstance(evidence,dict):raise ValueError("invalid health evidence")
    for key,value in evidence.items():
        if key in EVIDENCE_TEXT:
            if not isinstance(value,str) or value not in EVIDENCE_TEXT[key]:raise ValueError("invalid health evidence")
        elif key in EVIDENCE_NUMERIC:
            if type(value) not in (int,float) or not 0<=value<=10**18 or not math.isfinite(value):
                raise ValueError("invalid health evidence")
            if key in ("free_pct","available_pct") and value>100:raise ValueError("invalid health evidence")
            if key=="interval_seconds" and (type(value) is not int or not 15<=value<=300):raise ValueError("invalid health evidence")
        else:raise ValueError("invalid health evidence")
    return dict(evidence)


def validate_report_evidence(evidence):
    if (not isinstance(evidence,dict) or set(evidence)!={"samples","scope"}
            or evidence["scope"]!="observed_5_minute_buckets_not_uptime"
            or not isinstance(evidence["samples"],dict)
            or any(k not in STATES or type(v) is not int or not 0<=v<=100000 for k,v in evidence["samples"].items())):
        raise ValueError("invalid report evidence")
    return dict(samples=dict(evidence["samples"]),scope=evidence["scope"])


def validate_cycle(samples):
    if not isinstance(samples,dict) or set(samples)!=set(CHECKS):
        raise ValueError("invalid health checks")
    validated={}
    for name in CHECKS:
        sample=samples[name]
        if not isinstance(sample,dict) or set(sample)!={"state","evidence"} or sample["state"] not in STATES:
            raise ValueError("invalid health state")
        validated[name]=dict(state=sample["state"],evidence=validate_probe_evidence(sample["evidence"]))
    return validated


def record_cycle(identity,samples):
    samples=validate_cycle(samples)
    with identity.transaction() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(:key)"),dict(key=LOCK))
        for name in CHECKS:
            sample=samples[name];state=sample["state"]
            if state not in STATES:raise ValueError("invalid health state")
            p=dict(check=name,state=state,evidence=json.dumps(sample["evidence"],allow_nan=False))
            c.execute(text("""INSERT INTO gb_identity.guardian_health(check_id,state,evidence)
                VALUES(:check,:state,CAST(:evidence AS jsonb)) ON CONFLICT(check_id)
                DO UPDATE SET state=EXCLUDED.state,evidence=EXCLUDED.evidence,sampled_at=clock_timestamp()"""),p)
            c.execute(text("""INSERT INTO gb_identity.guardian_samples(check_id,bucket,state,evidence)
                VALUES(:check,date_bin(interval '5 minutes',clock_timestamp(),TIMESTAMPTZ '2000-01-01 00:00:00+00'),:state,CAST(:evidence AS jsonb))
                ON CONFLICT(check_id,bucket) DO UPDATE SET state=EXCLUDED.state,evidence=EXCLUDED.evidence"""),p)
            if state=="healthy":
                c.execute(text("""UPDATE gb_identity.guardian_incidents SET resolved_at=clock_timestamp()
                    WHERE check_id=:check AND resolved_at IS NULL"""),p)
            else:
                c.execute(text("""INSERT INTO gb_identity.guardian_incidents(incident_id,check_id,severity,evidence,critical_seen)
                    VALUES(:id,:check,:state,CAST(:evidence AS jsonb),:state='critical')
                    ON CONFLICT(check_id) WHERE resolved_at IS NULL DO UPDATE SET
                    severity=EXCLUDED.severity,evidence=EXCLUDED.evidence,last_seen=clock_timestamp(),
                    critical_seen=gb_identity.guardian_incidents.critical_seen OR EXCLUDED.critical_seen,
                    occurrences=gb_identity.guardian_incidents.occurrences+1"""),dict(p,id=uuid4()))

def record_daily_report(identity):
    """Summarize the previous IST day from observed samples only, never uptime."""
    with identity.transaction() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(:key)"),dict(key=LOCK))
        day=c.execute(text("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date-1")).scalar_one()
        rows=c.execute(text("""SELECT state,count(*) AS n FROM gb_identity.guardian_samples
            WHERE (bucket AT TIME ZONE 'Asia/Kolkata')::date=:day GROUP BY state"""),dict(day=day)).mappings().all()
        if rows:
            evidence=dict(samples={r["state"]:r["n"] for r in rows},scope="observed_5_minute_buckets_not_uptime")
            c.execute(text("""INSERT INTO gb_identity.guardian_daily_reports(report_day,evidence)
                VALUES(:day,CAST(:evidence AS jsonb)) ON CONFLICT DO NOTHING"""),
                dict(day=day,evidence=json.dumps(evidence)))
        # Only this purpose-built telemetry table is subject to retention;
        # incidents, reports, notifications and all trading records are untouched.
        c.execute(text("""DELETE FROM gb_identity.guardian_samples
            WHERE bucket IN (SELECT bucket FROM gb_identity.guardian_samples
                WHERE bucket<clock_timestamp()-interval '7 days' ORDER BY bucket LIMIT 256)"""))

def _verified_periodic_notice(workspace,owner,event_id,severity,message):
    """Immutable owner receipt must match exact informational content."""
    params=dict(u=owner,id=event_id,s=severity,m=message)
    with workspace.workspace(owner) as w:
        w.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
            VALUES(:u,:id,'system',:s,'informational',:m) ON CONFLICT DO NOTHING"""),params)
        verified=w.execute(text("""SELECT event_id FROM gb_private.notifications
            WHERE owner_id=:u AND event_id=:id AND category='system' AND severity=:s
              AND execution_mode='informational' AND message=:m AND run_id IS NULL"""),params).scalar()
    if verified!=event_id:
        LOG.warning("Guardian periodic notice receipt conflict")
        return False
    return True


def deliver_periodic(identity,workspace,cursors=None):
    """Bounded daily summaries/reminders, exact receipt or remain pending.

    Per-process keyset cursors rotate through pending rows, including old
    immutable conflicts, so a bounded page cannot permanently starve later
    observations. They carry no delivery authority. Every write is rechecked.
    """
    cursors=cursors or {}
    with identity.transaction() as c:
        day=c.execute(text("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date")).scalar_one()
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one_or_none()
        if owner is None:return {}
        reports_sql="SELECT report_day FROM gb_identity.guardian_daily_reports WHERE NOT delivered"
        after=cursors.get("reports")
        if after is not None:reports_sql+=" AND report_day>:after"
        reports=c.execute(text(reports_sql+" ORDER BY report_day LIMIT 4"),
            {} if after is None else dict(after=after)).mappings().all()
        incidence_sql="""SELECT incident_id,first_seen FROM gb_identity.guardian_incidents
            WHERE critical_seen AND acknowledged_at IS NULL AND resolved_at IS NULL
              AND first_seen<clock_timestamp()-interval '15 minutes'
              AND (last_reminder_day IS NULL OR last_reminder_day<:day)"""
        reminder_after=cursors.get("reminders")
        args=dict(day=day)
        if reminder_after is not None:
            incidence_sql+=" AND (first_seen,incident_id)>(:at,:id)"
            args.update(at=reminder_after[0],id=reminder_after[1])
        incidents=c.execute(text(incidence_sql+" ORDER BY first_seen,incident_id LIMIT 8"),args).mappings().all()
    next_cursors=dict(reports=reports[-1]["report_day"] if len(reports)==4 else None,
        reminders=(incidents[-1]["first_seen"],incidents[-1]["incident_id"]) if len(incidents)==8 else None)
    for r in reports:
        with identity.transaction() as c:
            if not c.execute(text("SELECT uid FROM gb_identity.users WHERE uid=:u AND role='owner' AND active FOR SHARE"),dict(u=owner)).scalar():return {}
            current=c.execute(text("""SELECT evidence FROM gb_identity.guardian_daily_reports
                WHERE report_day=:d AND NOT delivered FOR UPDATE"""),dict(d=r["report_day"])).scalar()
            if current is None:continue
            try:
                counts=validate_report_evidence(current)["samples"]
                summary=", ".join(k+" "+str(v) for k,v in sorted(counts.items()))+" observed buckets"
            except ValueError:
                # Malformed legacy evidence is never emitted as arbitrary text.
                summary="recorded evidence unavailable"
            message="Daily reliability "+str(r["report_day"])+": "+summary+"; not uptime."
            if not _verified_periodic_notice(workspace,owner,"guardian:daily:"+str(r["report_day"]),"info",message):continue
            c.execute(text("UPDATE gb_identity.guardian_daily_reports SET delivered=true WHERE report_day=:d"),dict(d=r["report_day"]))
    for r in incidents:
        with identity.transaction() as c:
            if not c.execute(text("SELECT uid FROM gb_identity.users WHERE uid=:u AND role='owner' AND active FOR SHARE"),dict(u=owner)).scalar():return {}
            current=c.execute(text("""SELECT check_id FROM gb_identity.guardian_incidents WHERE incident_id=:id
                AND critical_seen AND acknowledged_at IS NULL AND resolved_at IS NULL
                AND first_seen<clock_timestamp()-interval '15 minutes'
                AND (last_reminder_day IS NULL OR last_reminder_day<:day) FOR UPDATE"""),
                dict(id=r["incident_id"],day=day)).scalar()
            if current is None:continue
            event_id="guardian:"+str(r["incident_id"])+":reminder:"+str(day)
            if not _verified_periodic_notice(workspace,owner,event_id,"critical","Unacknowledged critical incident: "+current):continue
            c.execute(text("UPDATE gb_identity.guardian_incidents SET last_reminder_day=:day WHERE incident_id=:id"),
                      dict(day=day,id=r["incident_id"]))
    return next_cursors

_NOTICE_PHASES=("opened","critical","resolved")
_NOTICE_RECEIPT_COLUMNS={"opened":"opened_delivery","critical":"critical_delivery","resolved":"resolved_delivery"}
_NOTICE_RETRY_POLICY="retry_idempotent_job"


class _NoticeConflict(RuntimeError):
    """Exact incident receipt conflicts are local; service failures are not."""


class _NoticeRecoveryUnavailable(RuntimeError):
    """Redacted service failure during a retry; never a local conflict permit."""


def _notice_due(row,phase):
    return not row[_NOTICE_RECEIPT_COLUMNS[phase]] and (
        phase=="opened" or (phase=="critical" and row["critical_seen"]) or
        (phase=="resolved" and row["resolved_at"] is not None))


def _locked_notice(c,owner,incident,phase):
    # Fixed owner and incident acquired in the same order for normal/recovery delivery.
    if c.execute(text("""SELECT uid FROM gb_identity.users
        WHERE uid=:u AND role='owner' AND active FOR SHARE"""),dict(u=owner)).scalar() is None:
        return None
    row=c.execute(text("""SELECT incident_id,check_id,last_seen,resolved_at,opened_delivery,resolved_delivery,
            critical_seen,critical_delivery FROM gb_identity.guardian_incidents WHERE incident_id=:i FOR UPDATE"""),
        dict(i=incident)).mappings().first()
    return row if row is not None and _notice_due(row,phase) else None


def _write_notice(c,workspace,owner,row,phase):
    # Stable ID makes this idempotent even if the workspace insert commits
    # and the identity transaction fails before marking the receipt.
    event_id="guardian:"+str(row["incident_id"])+":"+phase
    expected=dict(u=owner,id=event_id,severity={"opened":"warning","critical":"critical","resolved":"info"}[phase],
                  message="System observation: "+row["check_id"]+" "+phase)
    with workspace.workspace(owner) as w:
        w.execute(text("""INSERT INTO gb_private.notifications
            (owner_id,event_id,category,severity,execution_mode,message)
            VALUES(:u,:id,'system',:severity,'informational',:message) ON CONFLICT DO NOTHING"""),expected)
        verified=w.execute(text("""SELECT event_id FROM gb_private.notifications
            WHERE owner_id=:u AND event_id=:id AND category='system' AND execution_mode='informational'
              AND severity=:severity AND message=:message"""),expected).scalar()
        if verified!=event_id:raise _NoticeConflict("notice_reconciliation_failed")
    column=_NOTICE_RECEIPT_COLUMNS[phase]
    matched=c.execute(text("UPDATE gb_identity.guardian_incidents SET "+column+
        "=true WHERE incident_id=:i AND last_seen=:v RETURNING incident_id"),
        dict(i=row["incident_id"],v=row["last_seen"])).scalar()
    if matched!=row["incident_id"]:raise _NoticeConflict("notice_version_changed")


def _recovery_permission(c):
    # An enabled bit from a missing or no-longer-authorized actor cannot
    # grant an automatic retry. Retain the exact policy version under lock.
    return c.execute(text("""SELECT p.updated_at FROM gb_identity.guardian_playbook_policy p
        JOIN gb_identity.users u ON u.uid=p.updated_by
        WHERE p.playbook=:p AND p.enabled AND u.active AND u.role='owner'
        FOR SHARE OF p,u"""),dict(p=_NOTICE_RETRY_POLICY)).scalar()


def _recovery_result(c,run,outcome):
    c.execute(text("""INSERT INTO gb_identity.guardian_notice_recovery_result(run_id,outcome)
        VALUES(:r,:o) ON CONFLICT DO NOTHING"""),dict(r=run,o=outcome))


def _retry_incident_notice(identity,workspace,owner,incident,phase,version,resolved_at):
    """The sole retry action: one fixed, verified notice write per incident phase."""
    run=uuid4()
    try:
        with identity.transaction() as c:
            policy=_recovery_permission(c)
            if policy is None:return False
            row=_locked_notice(c,owner,incident,phase)
            if row is None or (row["last_seen"],row["resolved_at"])!=(version,resolved_at):return False
            receipt=c.execute(text("""INSERT INTO gb_identity.guardian_notice_recovery
                (run_id,incident_id,phase,incident_version,policy_version) VALUES(:r,:i,:p,:v,:pv)
                ON CONFLICT(incident_id,phase) DO NOTHING RETURNING run_id"""),
                dict(r=run,i=incident,p=phase,v=version,pv=policy)).scalar()
            if receipt!=run:return False
    except Exception:
        # A permission/claim transaction outage is not an explicit policy
        # decline. Do not let a previous local conflict authorize fan-out.
        raise _NoticeRecoveryUnavailable("notice_retry_unavailable") from None
    try:
        with identity.transaction() as c:
            # Re-read under lock at the real action boundary. A policy change,
            # incident update, owner change or prior receipt defeats replay.
            row=_locked_notice(c,owner,incident,phase) if _recovery_permission(c)==policy else None
            if row is None or (row["last_seen"],row["resolved_at"])!=(version,resolved_at):
                _recovery_result(c,run,"superseded")
                return False
            _write_notice(c,workspace,owner,row,phase)
            _recovery_result(c,run,"recovered")
    except Exception as exc:
        try:
            with identity.transaction() as c:_recovery_result(c,run,"failed")
        except Exception:
            LOG.warning("Guardian notice retry finish unavailable")
            raise _NoticeRecoveryUnavailable("notice_retry_finish_unavailable") from None
        # A repeated exact receipt conflict is still local. Any other retry
        # failure (including its policy/owner/database boundary) stops the
        # batch, even if the initial regular attempt was a local conflict.
        if isinstance(exc,_NoticeConflict):return False
        raise _NoticeRecoveryUnavailable("notice_retry_unavailable") from None
    return True


def deliver_notices(identity,workspace,cursor=None):
    """Deliver a bounded private inbox batch, with an opt-in single retry.

    A caller-owned scan hint rotates through immutable local conflicts. It
    carries no authority; a global outage leaves the current page unchanged.
    """
    with identity.transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one_or_none()
        if owner is None:
            if cursor is not None:cursor.clear()
            return
        sql="""SELECT incident_id,last_seen,resolved_at,opened_delivery,resolved_delivery,critical_seen,critical_delivery,
                   first_seen,NOT (critical_seen AND NOT critical_delivery) AS noncritical
            FROM gb_identity.guardian_incidents
            WHERE (NOT opened_delivery OR (critical_seen AND NOT critical_delivery) OR
                   (resolved_at IS NOT NULL AND NOT resolved_delivery))"""
        order=" ORDER BY (critical_seen AND NOT critical_delivery) DESC,first_seen,incident_id LIMIT 16"
        after=cursor.get("after") if cursor is not None else None
        if after is not None:
            rows=c.execute(text(sql+" AND (NOT (critical_seen AND NOT critical_delivery),first_seen,incident_id)>(:low,:at,:id)"+order),
                dict(low=after[0],at=after[1],id=after[2])).mappings().all()
            # If previous selection exhausted the tail, wrap without a blank
            # success cycle while unresolved older conflicts still exist.
            if not rows:rows=c.execute(text(sql+order)).mappings().all()
        else:rows=c.execute(text(sql+order)).mappings().all()
    conflict=None
    for row in rows:
        for phase in _NOTICE_PHASES:
            if not _notice_due(row,phase):continue
            # Use the latest scoped reservation if the observation changed
            # between selection and the regular delivery attempt.
            attempted=row
            try:
                with identity.transaction() as c:
                    current=_locked_notice(c,owner,row["incident_id"],phase)
                    if current is None:continue
                    attempted=current
                    _write_notice(c,workspace,owner,current,phase)
            except Exception as exc:
                if not _retry_incident_notice(identity,workspace,owner,row["incident_id"],phase,
                    attempted["last_seen"],attempted["resolved_at"]):
                    if not isinstance(exc,_NoticeConflict):
                        # A service, authorization or connection failure may
                        # affect every row. Do not fan out those failures.
                        raise
                    # This fixed event/receipt conflict is local to the
                    # selected phase. Its existing receipt remains unmarked;
                    # other selected notices still reauthorize their owners and
                    # incident locks independently. Keep main's error/backoff.
                    if conflict is None:conflict=exc
    if cursor is not None:
        if len(rows)==16:
            last=rows[-1]
            cursor["after"]=(last["noncritical"],last["first_seen"],last["incident_id"])
        else:cursor.clear()
    if conflict is not None:raise conflict

# Fixed redacted descriptions. A claim or launch is not recovered health, and
# a busy cache is not a successful invalidation. No incident/run/account IDs,
# exception text or credentials from the underlying record enter these messages.
RECOVERY_NOTICE_TEXT={
    "restart_started":("info","Guardian watchdog restart started; health not yet verified."),
    "stress_restart_claimed":("info","Dead diagnostic stress observer restart claimed; worker launch not yet verified."),
    "stress_restart_started":("info","Diagnostic stress observer thread restart started; health not yet verified."),
    "stress_restart_failed":("warning","Diagnostic stress observer restart failed; retry budget consumed."),
    "stress_restart_fenced":("info","Diagnostic stress observer restart fenced by changed scope, policy or shutdown."),
    "stress_restart_start_uncertain":("warning","Diagnostic stress observer restart outcome uncertain; do not retry."),

    "cache_recovered":("info","Idle public research computation cache invalidated."),
    "cache_busy":("warning","Public cache recovery skipped: computation still active."),
    "checkpoint_claimed":("info","Expired Paper checkpoint claimed; worker health and model reconciliation not yet verified."),
    "reconnect_started":("info","Bounded diagnostic reconnect started; receiving feed not yet verified."),
    "notice_retry_recovered":("info","Private incident notice retry recorded success."),
    "notice_retry_superseded":("info","Private incident notice retry superseded by changed incident or policy."),
    "notice_retry_failed":("warning","Private incident notice retry failed; incident delivery may need review."),
}
_RECOVERY_PAGE_SIZE=8


def _recovery_page(c,source,before=None):
    # All sources have immutable append-only receipts and existing recent
    # indexes; fixed selectors only. Keyset order also handles equal times.
    if source=="action":
        statement="""SELECT event_id,action,created_at FROM gb_identity.guardian_actions
            WHERE action IN ('restart_started','cache_recovered','cache_busy','checkpoint_claimed','reconnect_started')"""
        time_col,id_col="created_at","event_id"
    elif source=="notice":
        statement="""SELECT run_id AS event_id,'notice_retry_'||outcome AS action,finished_at AS created_at
            FROM gb_identity.guardian_notice_recovery_result WHERE outcome IN ('recovered','superseded','failed')"""
        time_col,id_col="finished_at","run_id"
    elif source=="stress_claim":
        statement="""SELECT generation AS event_id,'stress_restart_claimed' AS action,claimed_at AS created_at
            FROM gb_identity.guardian_stress_restart WHERE true"""
        time_col,id_col="claimed_at","generation"
    elif source=="stress_result":
        statement="""SELECT generation AS event_id,'stress_restart_'||outcome AS action,finished_at AS created_at
            FROM gb_identity.guardian_stress_restart_result WHERE outcome IN ('started','failed','fenced','start_uncertain')"""
        time_col,id_col="finished_at","generation"
    else:raise ValueError("invalid recovery notice source")
    params=dict(limit=_RECOVERY_PAGE_SIZE)
    if before is not None:
        statement+=f" AND ({time_col},{id_col})<(:at,:id)"
        params.update(at=before[0],id=before[1])
    statement+=f" ORDER BY {time_col} DESC,{id_col} DESC LIMIT :limit"
    return c.execute(text(statement),params).mappings().all()


def deliver_recovery_notices(identity,workspace,cursors=None):
    """Bound recovery audit notices with durable receipt deduplication.

    Each cycle checks recent events and one older keyset page per source. The
    process cursor is merely a fair scan hint: restart revisits recent and older
    records and the unique owner/event receipt prevents duplicate inbox entries.
    No new policy/action is executed here; delivery is system informational.
    """
    cursors=cursors or {}
    next_cursors={};batch=[]
    with identity.transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one_or_none()
        if owner is None:return {}
        for source in ("action","notice","stress_claim","stress_result"):
            recent=_recovery_page(c,source)
            before=cursors.get(source)
            older=_recovery_page(c,source,before) if before is not None else recent
            batch.extend((source,row) for row in recent)
            if before is not None:batch.extend((source,row) for row in older)
            next_cursors[source]=(older[-1]["created_at"],older[-1]["event_id"]) if len(older)==_RECOVERY_PAGE_SIZE else None
    seen=set()
    for source,row in batch:
        event_id="guardian:recovery:"+source+":"+str(row["event_id"])
        if event_id in seen:continue
        seen.add(event_id)
        severity,message=RECOVERY_NOTICE_TEXT[row["action"]]
        expected=dict(u=owner,id=event_id,severity=severity,message=message)
        with identity.transaction() as c:
            if c.execute(text("SELECT uid FROM gb_identity.users WHERE uid=:u AND role='owner' AND active FOR SHARE"),dict(u=owner)).scalar() is None:
                return {}
            with workspace.workspace(owner) as w:
                w.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                    VALUES(:u,:id,'system',:severity,'informational',:message) ON CONFLICT DO NOTHING"""),expected)
                verified=w.execute(text("""SELECT event_id FROM gb_private.notifications
                    WHERE owner_id=:u AND event_id=:id AND category='system' AND execution_mode='informational'
                    AND severity=:severity AND message=:message AND run_id IS NULL"""),expected).scalar()
                if verified!=event_id:
                    # Existing immutable conflicting receipt survives. Other
                    # records still get a chance; rotation will revisit it.
                    LOG.warning("Guardian recovery notice receipt conflict")
    return next_cursors


def _deliver_cycle_notices(identity,workspace,incident_cursor,periodic_cursors,recovery_cursors):
    """Keep independent reporting lanes progressing on an exact local conflict.

    Only an immutable incident receipt/version conflict is isolated; shared
    service, authorization and database errors still abort the cycle. Preserve
    completed scan hints, then re-raise the conflict so the heartbeat and
    retry backoff never falsely report a healthy journal.
    """
    conflict=None
    try:
        deliver_notices(identity,workspace,incident_cursor)
    except _NoticeConflict as exc:
        conflict=exc
    record_daily_report(identity)
    next_periodic=deliver_periodic(identity,workspace,periodic_cursors)
    periodic_cursors.clear();periodic_cursors.update(next_periodic)
    next_recovery=deliver_recovery_notices(identity,workspace,recovery_cursors)
    recovery_cursors.clear();recovery_cursors.update(next_recovery)
    if conflict is not None:raise conflict


def main(argv=None):
    from pg_provision import DEFAULT_DIR,credentials
    from credential_vault import LocalVault
    from pg_runtime import RuntimePool
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runtime-dir",type=Path,default=DEFAULT_DIR)
    p.add_argument("--pg-port",type=int,default=5433)
    p.add_argument("--desk-port",type=int,default=8443)
    p.add_argument("--interval",type=int,default=30)
    args=p.parse_args(argv)
    if not 15<=args.interval<=300 or not 1<=args.desk_port<=65535 or not 1<=args.pg_port<=65535:
        p.error("invalid guardian bounds")
    logging.basicConfig(level=logging.INFO)
    stop=Event()
    for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:stop.set())
    pools={};lock_fd=None;owns_lock=False
    try:
        import fcntl
        directory=private_dir(args.runtime_dir)
        lock_fd=os.open(directory/"guardian-observer.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:fcntl.flock(lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 2
        owns_lock=True
        pw=credentials(LocalVault(args.runtime_dir),args.pg_port)
        for service in ("identity","reader","workspace"):
            pools[service]=RuntimePool(service,pw[service],port=args.pg_port,pool_size=1)
        failures=0
        recovery_notice_cursors={}
        periodic_notice_cursors={}
        incident_notice_cursor={}
        while not stop.is_set():
            write_heartbeat(directory,interval=args.interval,phase="sampling")
            try:
                samples=collect(pools["identity"],pools["reader"],args.runtime_dir,args.desk_port)
                for sample in samples.values():sample['evidence']['interval_seconds']=args.interval
                record_cycle(pools["identity"],samples)
                _deliver_cycle_notices(pools["identity"],pools["workspace"],incident_notice_cursor,
                    periodic_notice_cursors,recovery_notice_cursors)
                write_heartbeat(directory,interval=args.interval,phase="journal_ok")
                failures=0
            except Exception:
                write_heartbeat(directory,interval=args.interval,phase="journal_unavailable")
                failures=min(failures+1,5)
                LOG.warning("Guardian journal or delivery unavailable; retrying with bounded backoff")
            stop.wait(min(300,args.interval*2**failures))
        return 0
    except Exception:
        LOG.error("Guardian configuration or runtime unavailable")
        return 1
    finally:
        for pool in pools.values():pool.dispose()
        try:
            if owns_lock:write_heartbeat(directory,interval=args.interval,phase="stopped")
        finally:
            if lock_fd is not None:os.close(lock_fd)

if __name__=="__main__":raise SystemExit(main())

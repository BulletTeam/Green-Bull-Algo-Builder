"""Admin-only central data inspection over bounded PostgreSQL observations.

A reviewed calendar defines the expected grid. Missing calendars or listing
status are unknown, not automatically weekends or missing data. This module
does not repair, synthesize, delete, trade or fetch provider data directly.
The separate owner-gated controller requests the existing scheduler only.
"""
from datetime import date,datetime,timedelta,timezone
from collections import Counter
from decimal import Decimal
from zoneinfo import ZoneInfo
import uuid
import re
import fcntl
import os
import shutil
import stat
import subprocess
import sys
import threading
from pathlib import Path
from sqlalchemy import text
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from gb_backend.market_data.observation_gaps import classify_reviewed_gap
from .reference_plans import SEGMENTS,digest
from .pg_index_minutes import INSTRUMENTS,EPOCH,SOURCE,SOURCES,UPSTOX_SOURCE,spot_repair_attempts
from .pg_market import iso_day,isin_valid,daily_request_evidence,yahoo_attempts,yahoo_repair_attempts

IST=ZoneInfo("Asia/Kolkata")
MAX_DAYS=31
MAX_SELECTION=16
INDEX_SEGMENTS={"N50":"NSE_EQ","BN":"NSE_EQ","FIN":"NSE_EQ","SEN":"BSE_EQ"}


def q(c,sql,**params):
    return c.execute(text(sql),params)


def stamp(v):
    return v.isoformat() if v is not None else None


def days(first,last):
    a,b=iso_day(first),iso_day(last)
    if not 0<=(b-a).days<MAX_DAYS:raise ValueError("select up to 31 days")
    return [(a+timedelta(days=i)).isoformat() for i in range((b-a).days+1)]


def validate_scope(body,today=None):
    if not isinstance(body,dict) or not {"first","last","isins","indices"}<=set(body) or set(body)-{"first","last","isins","indices","index_source"}:
        raise ValueError("invalid data inspection scope")
    dates=days(body["first"],body["last"])
    if iso_day(dates[-1])>=(today or datetime.now(IST).date()):
        raise ValueError("inspection requires completed dates")
    ids=body["isins"];indices=body["indices"]
    if not isinstance(ids,list) or not isinstance(indices,list) or not 1<=len(ids)+len(indices)<=MAX_SELECTION:
        raise ValueError("select one to sixteen exact identities")
    ids=[isin_valid(i) for i in ids]
    if any(not isinstance(i,str) or i not in INSTRUMENTS for i in indices):
        raise ValueError("unsupported index")
    if len(ids)!=len(set(ids)) or len(indices)!=len(set(indices)):
        raise ValueError("duplicate selection")
    source=body.get("index_source",SOURCE)
    if source not in SOURCES:raise ValueError("unsupported index source")
    result=dict(first=dates[0],last=dates[-1],isins=sorted(ids),indices=sorted(indices))
    if "index_source" in body:result["index_source"]=source
    return result


def calendar_rows(c,first,last):
    rows=q(c,"""SELECT d.segment,d.trade_day,d.status,d.source_url,d.spans,d.evidence_digest,d.batch_digest,
        s.fetched_at,s.valid_from,s.valid_through
        FROM gb_market.reviewed_session_days d LEFT JOIN LATERAL (
            SELECT fetched_at,valid_from,valid_through FROM gb_market.reviewed_session_sources s
            WHERE (s.segment,s.trade_day,s.source_url,s.evidence_digest)=(d.segment,d.trade_day,d.source_url,d.evidence_digest)
            AND s.fetched_at<=now() ORDER BY fetched_at DESC LIMIT 1
        ) s ON true WHERE d.trade_day BETWEEN :a AND :b ORDER BY d.segment,d.trade_day""",
        a=iso_day(first),b=iso_day(last)).mappings().all()
    result={}
    for r in rows:
        row=dict(r);row['trade_day']=stamp(row['trade_day'])
        fetched,first,last=(row.pop(k) for k in ('fetched_at','valid_from','valid_through'))
        row['source_review']=dict(fetched_at=fetched.astimezone(timezone.utc).isoformat(),valid_from=stamp(first),valid_through=stamp(last)) if fetched else None
        result[row['segment'],row['trade_day']]=row
    return result


def empty_calendar(segment,day):
    return dict(segment=segment,trade_day=day,status="unknown",spans=None,
                source_url=None,evidence_digest=None,batch_digest=None,source_review=None)


def _calendar(calendar,segment,day):
    return reviewed_calendar_day(calendar,segment,day)


def date_state(calendar,membership,present):
    """Only exact-day active membership can classify an equity gap candidate."""
    if calendar["status"]=="closed":
        return "unexpected_observation" if present else "closed"
    if calendar["status"]=="unknown":
        return "observed_calendar_unknown" if present else "calendar_unknown"
    if membership is None:
        return "observed_membership_unknown" if present else "membership_unknown"
    if not membership["active"]:
        return "observed_inactive" if present else "inactive_snapshot"
    if membership["listed_on"] is not None and membership["listed_on"]>calendar["trade_day"]:
        return "observed_before_listing" if present else "not_yet_listed"
    return "observed" if present else "missing_candidate"


def _daily_row(r):
    if r is None:return None
    retained,earliest,latest=(r["retained_revisions"],r["first_observed_at"],r["observed_at"])
    # The database's exact (instrument, day, provider, acquisition) key is
    # unique. Multiple retained acquisitions on a date are revisions, not
    # additional market-day observations or duplicate exact identities.
    if (type(retained) is not int or retained<1 or
            not isinstance(earliest,datetime) or earliest.utcoffset() is None or
            not isinstance(latest,datetime) or latest.utcoffset() is None or
            earliest>latest or (earliest==latest)!=(retained==1)):
        raise ValueError("invalid retained daily revision evidence")
    return dict(day=stamp(r["trade_day"]),observed_at=stamp(latest),
                retained_revisions=retained,first_observed_at=stamp(earliest),
                open=str(r["open"]),high=str(r["high"]),low=str(r["low"]),
                close=str(r["close"]),volume=str(r["volume"]) if r["volume"] is not None else None,
                provider="yahoo",price_basis=r.get("basis") or "unknown",
                adjusted_close=str(r["adjusted_close"]) if r.get("adjusted_close") is not None else None,
                acquisition_request=r.get("request_evidence"))


def _membership(r):
    if r is None:return None
    return dict(observed_day=stamp(r["observed_day"]),symbol=r["symbol"],series=r["series"],
                listed_on=stamp(r["listed_on"]),active=r["active"],evidence_digest=r["evidence_digest"])


def equity_report(identity,dates,calendar,membership,observations,repairs=None,acquisition=None):
    result=[]
    for day in dates:
        cal=_calendar(calendar,"NSE_EQ",day)
        m=membership.get(day);o=observations.get(day)
        state=date_state(cal,m,o is not None)
        gap=classify_reviewed_gap(cal,[0] if o else [],unit="session") if state in ("observed","missing_candidate","closed","unexpected_observation") else dict(kind="unknown",unit="session",expected=None,covered=None,missing_ranges=None,extra_ranges=None)
        attempt=(repairs or {}).get(day)
        if state=="missing_candidate" and attempt and attempt["state"]=="source_empty":
            gap=classify_reviewed_gap(cal,[],unit="session",provider_empty=True)
        result.append(dict(day=day,state=state,calendar=cal,membership=m,observation=o,gap=gap,
                           repair_attempt=attempt,retained_revisions=o["retained_revisions"] if o else 0))
    counts=dict(sorted(Counter(x["state"] for x in result).items()))
    return dict(kind="equity",identity=identity,days=result,counts=counts,
                observed_days=sum(x["observation"] is not None for x in result),
                retained_daily_acquisition_rows=sum(x["retained_revisions"] for x in result),
                multi_revision_days=sum(x["retained_revisions"]>1 for x in result),
                missing_candidates=counts.get("missing_candidate",0),
                unknown_volume_days=sum(x["observation"] is not None and x["observation"]["volume"] is None for x in result),
                explicit_price_basis_days=sum(x["observation"] is not None and x["observation"].get("price_basis")=="auto_adjust_false" for x in result),
                latest_acquisition=acquisition,complete=False,coverage_scope="current stored latest versions, exact-day catalog evidence only")



def instrument_catalog(c, instrument_ids):
    """Accepted complete NSE snapshots; legacy membership is not listing proof."""
    result={str(i):dict(state="unknown",symbol=None,symbol_history=[],listing_intervals=[],
                        exchange_metadata=None) for i in instrument_ids}
    if not result:return result
    symbols=q(c,"""SELECT instrument_id,symbol,valid_from,valid_to,source_digest
        FROM gb_market.instrument_symbol_history WHERE instrument_id=ANY(:ids)
        ORDER BY instrument_id,valid_from,symbol""",ids=instrument_ids).mappings().all()
    intervals=q(c,"""SELECT instrument_id,listed_from,absent_from,evidence_digest_from,evidence_digest_to
        FROM gb_market.instrument_listing_intervals WHERE instrument_id=ANY(:ids)
        ORDER BY instrument_id,listed_from""",ids=instrument_ids).mappings().all()
    metadata=q(c,"""SELECT DISTINCT ON(instrument_id) instrument_id,observed_at,series,
        paid_up_value,market_lot,face_value,listing_date,source_digest
        FROM gb_market.instrument_exchange_metadata WHERE instrument_id=ANY(:ids)
        ORDER BY instrument_id,observed_at DESC""",ids=instrument_ids).mappings().all()
    for r in symbols:
        item=result[str(r["instrument_id"])]
        item["symbol"]=r["symbol"]
        item["symbol_history"].append(dict(symbol=r["symbol"],valid_from=stamp(r["valid_from"]),
            valid_to=stamp(r["valid_to"]),source_digest=r["source_digest"]))
    for r in intervals:
        item=result[str(r["instrument_id"])]
        item["state"]="listed" if r["absent_from"] is None else "delisted"
        item["listing_intervals"].append(dict(listed_from=stamp(r["listed_from"]),
            absent_from=stamp(r["absent_from"]),evidence_digest_from=r["evidence_digest_from"],
            evidence_digest_to=r["evidence_digest_to"]))
    for r in metadata:
        item=result[str(r["instrument_id"])]
        item["exchange_metadata"]=dict(observed_at=stamp(r["observed_at"]),series=r["series"],
            paid_up_value=str(r["paid_up_value"]) if r["paid_up_value"] is not None else None,
            market_lot=r["market_lot"],face_value=str(r["face_value"]) if r["face_value"] is not None else None,
            listing_date=stamp(r["listing_date"]),source_digest=r["source_digest"])
    return result


def _read_equities(c,scope,calendar):
    ids=scope["isins"]
    if not ids:return []
    rows=q(c,"""SELECT instrument_id,isin,symbol,exchange FROM gb_market.instruments
        WHERE exchange='NSE' AND isin=ANY(:ids)""",ids=ids).mappings().all()
    by_isin={r["isin"]:r for r in rows}
    if len(rows)!=len(by_isin):raise ValueError("ambiguous stable catalog identity")
    instrument_ids=[r["instrument_id"] for r in rows]
    catalog=instrument_catalog(c,instrument_ids)
    memberships={}
    observations={}
    if instrument_ids:
        m=q(c,"""SELECT instrument_id,observed_day,symbol,series,listed_on,active,evidence_digest
            FROM gb_market.universe_observations
            WHERE instrument_id=ANY(:ids) AND observed_day BETWEEN :a AND :b
            ORDER BY instrument_id,observed_day""",ids=instrument_ids,
            a=iso_day(scope["first"]),b=iso_day(scope["last"])).mappings().all()
        for r in m:memberships.setdefault(r["instrument_id"],{})[stamp(r["observed_day"])]=_membership(r)
        o=q(c,"""WITH bounded AS (
              SELECT d.*, count(*) OVER(PARTITION BY instrument_id,trade_day,provider) AS retained_revisions,
                     min(observed_at) OVER(PARTITION BY instrument_id,trade_day,provider) AS first_observed_at
              FROM gb_market.daily_observations d
              WHERE instrument_id=ANY(:ids) AND provider='yahoo' AND trade_day BETWEEN :a AND :b
                AND observed_at<=now()
            ), latest AS (
              SELECT DISTINCT ON(instrument_id,trade_day) * FROM bounded
              ORDER BY instrument_id,trade_day,observed_at DESC
            )
            SELECT instrument_id,trade_day,observed_at,d.retained_revisions,d.first_observed_at,
                   d.open,d.high,d.low,d.close,d.volume,b.basis,f.adjusted_close
            FROM latest d
            LEFT JOIN gb_market.daily_price_basis b USING(instrument_id,trade_day,provider,observed_at)
            LEFT JOIN gb_market.daily_source_fields f USING(instrument_id,trade_day,provider,observed_at)
            ORDER BY instrument_id,trade_day""",ids=instrument_ids,
            a=iso_day(scope["first"]),b=iso_day(scope["last"])).mappings().all()
        requests=daily_request_evidence(c,instrument_ids,scope["first"],scope["last"])
        for r in o:
            key=(str(r["instrument_id"]),stamp(r["trade_day"]),r["observed_at"].astimezone(timezone.utc).isoformat())
            observations.setdefault(r["instrument_id"],{})[stamp(r["trade_day"])]=_daily_row(dict(r,request_evidence=requests.get(key)))
    attempts=yahoo_attempts(c,ids)
    repairs=yahoo_repair_attempts(c,ids,scope["first"],scope["last"])
    dates=days(scope["first"],scope["last"])
    out=[]
    for isin in ids:
        r=by_isin.get(isin)
        if r is None:
            out.append(dict(kind="equity",identity=dict(isin=isin,exchange="NSE",symbol=None,instrument_id=None),
                            state="catalog_unavailable",days=[],counts={},observed_days=0,missing_candidates=0,
                            retained_daily_acquisition_rows=None,multi_revision_days=None,
                            unknown_volume_days=0,complete=False))
            continue
        history=catalog[str(r["instrument_id"])]
        symbol=history["symbol"] or r["symbol"]
        identity=dict(isin=isin,exchange="NSE",symbol=symbol,instrument_id=str(r["instrument_id"]))
        key=(isin,symbol)
        exact_repairs={d:repairs[(*key,d)] for d in dates if (*key,d) in repairs}
        report=equity_report(identity,dates,calendar,memberships.get(r["instrument_id"],{}),
                             observations.get(r["instrument_id"],{}),exact_repairs,attempts.get(key))
        report["instrument_catalog"]=history
        out.append(report)
    return out


def minute_ranges(minutes):
    """Compact inclusive/exclusive contiguous minute ranges in IST day minutes."""
    ranges=[]
    for m in sorted(set(minutes)):
        if ranges and ranges[-1][1]==m:ranges[-1][1]=m+1
        else:ranges.append([m,m+1])
    return ranges


def index_day(instrument,day,calendar,observations,attempt=None):
    got={r["minute"]:r for r in observations}
    if len(got)!=len(observations):raise ValueError("duplicate stored minute identity")
    segment=INDEX_SEGMENTS[instrument]
    cal=_calendar(calendar,segment,day)
    state=cal["status"]
    gap=classify_reviewed_gap(cal,got,provider_empty=bool(attempt and attempt["state"]=="source_empty"))
    missing=gap["missing_ranges"];unexpected=gap["extra_ranges"];expected=gap["expected"];covered=gap["covered"]
    if state=="unknown":state="observed_calendar_unknown" if got else "calendar_unknown"
    elif state=="closed":state="unexpected_observation" if got else "closed"
    else:state="gap_or_extra_candidate" if missing or unexpected else "grid_observed"
    return dict(day=day,state=state,calendar=cal,gap=gap,repair_attempt=attempt,observed_minutes=len(got),
                expected_minutes=expected,covered_minutes=covered,missing_ranges=missing,
                unexpected_ranges=unexpected,observed_ranges=minute_ranges(got),
                unknown_volume_minutes=sum(r["volume"] is None for r in observations),
                zero_volume_minutes=sum(r["volume"]==0 for r in observations))


def _read_indices(c,scope,calendar):
    indices=scope["indices"]
    if not indices:return []
    source=scope.get("index_source",SOURCE)
    lo=(iso_day(scope["first"])-EPOCH).days*1440
    hi=((iso_day(scope["last"])-EPOCH).days+1)*1440
    rows=q(c,"""SELECT instrument,minute,volume FROM gb_market.index_minute_bars
        WHERE instrument=ANY(:ids) AND source=:source AND minute>=:lo AND minute<:hi
        ORDER BY instrument,minute""",ids=indices,source=source,lo=lo,hi=hi).mappings().all()
    grouped={}
    for r in rows:
        day=stamp(EPOCH+timedelta(days=r["minute"]//1440))
        grouped.setdefault((r["instrument"],day),[]).append(dict(minute=r["minute"]%1440,volume=r["volume"]))
    attempts=spot_repair_attempts(c,indices,scope["first"],scope["last"]) if source==UPSTOX_SOURCE else {}
    out=[]
    for inst in indices:
        evidence=[index_day(inst,d,calendar,grouped.get((inst,d),[]),attempts.get((inst,d))) for d in days(scope["first"],scope["last"])]
        out.append(dict(kind="index_minute",identity=dict(instrument=inst,segment=INDEX_SEGMENTS[inst],source=source),
                        days=evidence,counts=dict(sorted(Counter(r["state"] for r in evidence).items())),
                        observed_minutes=sum(r["observed_minutes"] for r in evidence),
                        missing_candidate_minutes=sum(sum(b-a for a,b in r["missing_ranges"] or []) for r in evidence),
                        unknown_volume_minutes=sum(r["unknown_volume_minutes"] for r in evidence),
                        provider_verified=False,complete=False))
    return out


def inspect(pool,body):
    if pool.service!="reader":raise ValueError("reader service required")
    scope=validate_scope(body)
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        calendar=calendar_rows(c,scope["first"],scope["last"])
        items=_read_equities(c,scope,calendar)+_read_indices(c,scope,calendar)
        acquired=q(c,"SELECT now()").scalar_one().isoformat()
    report=dict(scope=scope,items=items,read_at=acquired,live=False,execution_eligible=False,
                method="Latest stored observations compared only with explicitly reviewed calendar days and exact-day membership. Gaps are repair candidates, not proof of provider error.",
                limitations=["No calendar inferred from weekdays or holidays.",
                             "No membership inferred from current catalog or listing date alone.",
                             "Daily acquisition counts include retained Yahoo revisions through the inspection snapshot, not extra sessions or duplicate exact source keys.",
                             "Legacy minute evidence is regular-grid only; special-session minutes outside its import bounds may be absent.",
                             "No corporate-action adjustment, live data, historical acquisition-cutoff or exchange certification."])
    return dict(report,evidence_sha256=digest(report))



def live_minute_overview(c, trade_day):
    """Current-session committed evidence only; mapping is not subscription proof."""
    if type(trade_day) is not date:raise ValueError('invalid live coverage day')
    mappings=q(c,"""SELECT segment,count(DISTINCT instrument_id) AS mapped_instruments,
        count(*) AS provider_mappings FROM gb_market.minute_source_mapping
        WHERE trade_day=:day GROUP BY segment ORDER BY segment""",day=trade_day).mappings().all()
    bars=q(c,"""SELECT segment,count(DISTINCT instrument_id) AS observed_instruments,
        count(DISTINCT (instrument_id,minute_start)) FILTER (WHERE finality='provider_final') AS provider_minutes,
        count(DISTINCT (instrument_id,minute_start)) FILTER (WHERE finality='sampled') AS sampled_minutes,
        max(minute_start) AS latest_minute,max(observed_at) AS latest_commit
        FROM gb_market.minute_observations WHERE trade_day=:day
        GROUP BY segment ORDER BY segment""",day=trade_day).mappings().all()
    gaps=q(c,"""SELECT segment,state,count(*) AS minutes FROM gb_market.minute_gap_queue
        WHERE trade_day=:day GROUP BY segment,state ORDER BY segment,state""",day=trade_day).mappings().all()
    return dict(trade_day=trade_day.isoformat(),mappings=[dict(x) for x in mappings],
                observations=[dict(x,latest_minute=stamp(x['latest_minute']),latest_commit=stamp(x['latest_commit'])) for x in bars],
                gaps=[dict(x) for x in gaps],coverage_verified=False,
                note='Mapped instruments and committed evidence only; sampled and provider minutes may overlap. No-trade, pending or unmapped instruments are not certified coverage.')


def sync_observation_summary(receipts,now):
    """Bounded receipt-window evidence, not full history, provider health or uptime."""
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("aware observation time required")
    latest={}
    for row in receipts:
        dataset=row["dataset"]
        if dataset not in latest:latest[dataset]=row
    items=[]
    for dataset,row in sorted(latest.items()):
        finished=row["finished_at"]
        age=(now-finished).total_seconds() if isinstance(finished,datetime) and finished.utcoffset() is not None else None
        items.append(dict(dataset=dataset,last_state=row["state"],
            age_seconds=int(age) if age is not None and age>=0 else None,
            freshness="unknown" if age is None or age<0 else "receipt_age_only",
            source="stored_sync_receipt",health_verified=False))
    return dict(scope="latest_30_receipts",items=items,complete=False,
                state="observed" if items else "unavailable",execution_eligible=False)


# Keep these file names and the worker argv in sync with central_sync.py.
_SYNC_PAUSE=".central_sync.pause"
_ARCHIVE_PAUSE=".pg_archive_sync.pause"
_ARCHIVE_ENABLED=".pg_archive_sync.enabled"
_SYNC_LOCK=".central_sync.lock"
_LEGACY_LOCK=".market_sync.lock"
_CONTROL_LOCK=".central_sync.control.lock"
_LAUNCH_LOCK=".central_sync.api-launch.lock"
_SYNC_RESERVE_BYTES=5_000_000_000


def _sync_home(home):
    if home is None:
        from central_sync import HOME
        home=HOME
    home=Path(home).resolve(strict=True)
    info=home.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o022:
        raise OSError("unsafe scheduler directory")
    return home


def _safe_sync_file(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
            or info.st_nlink!=1 or info.st_mode&0o022):
        raise OSError("unsafe scheduler state")


def _sync_present(path):
    try:
        _safe_sync_file(path.lstat())
        return True
    except FileNotFoundError:
        return False


def _sync_fd(path,create=False):
    flags=os.O_NOFOLLOW|os.O_CLOEXEC|(os.O_RDWR|os.O_CREAT if create else os.O_RDONLY)
    fd=os.open(path,flags,0o600)
    try:
        _safe_sync_file(os.fstat(fd))
    except BaseException:
        os.close(fd)
        raise
    return fd


def _sync_locked(path):
    try:
        fd=_sync_fd(path)
    except FileNotFoundError:
        return False
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True
    finally:
        os.close(fd)


def _set_sync_pause(flag):
    try:
        fd=os.open(flag,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    except FileExistsError:
        _sync_present(flag)
    else:
        os.close(fd)


def _observed_sync_status(home):
    paused=_sync_present(home/_SYNC_PAUSE)
    running=_sync_locked(home/_SYNC_LOCK)
    launching=_sync_locked(home/_LAUNCH_LOCK)
    legacy=_sync_locked(home/_LEGACY_LOCK)
    archive_paused=_sync_present(home/_ARCHIVE_PAUSE)
    archive_enabled=_sync_present(home/_ARCHIVE_ENABLED)
    state="paused" if paused else "active" if running else "starting" if launching else "idle"
    return dict(state=state,paused=paused,running=running,launching=launching,
                legacy_running=legacy,archive_paused=archive_paused,archive_enabled=archive_enabled,
                provider_verified=False,live=False)


def scheduler_status(home=None):
    """Inspection without creating lock files or launching a provider process."""
    try:
        return _observed_sync_status(_sync_home(home))
    except (OSError,RuntimeError):
        return dict(state="unavailable",reason="scheduler_state_unavailable",
                    provider_verified=False,live=False)


def _run_scheduler(home):
    from central_sync import ROOT
    script=ROOT/"central_sync.py"
    if not script.is_file():
        raise ValueError("scheduler_start_unavailable")
    lease=_sync_fd(home/_LAUNCH_LOCK,True)
    try:
        try:
            fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        # The child inherits the same open file description. It keeps this
        # lease until exit, including the interval before its canonical lock.
        # Only the fixed scheduler command can be run; request data is not argv.
        try:
            child=subprocess.Popen([sys.executable,str(script),"loop"],cwd=str(ROOT),
                env=dict(os.environ,GB_HOME=str(home)),pass_fds=(lease,),
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,start_new_session=True)
        except OSError:
            raise ValueError("scheduler_start_unavailable") from None
        try:
            threading.Thread(target=child.wait,daemon=True).start()
        except RuntimeError:
            # The child is already running and still has the lease.
            pass
        return True
    finally:
        # Do not explicitly unlock a lease handed to the child.
        os.close(lease)


def scheduler_control(home,action):
    """Apply one owner-authorized operation using the canonical scheduler gate."""
    if action not in ("start","pause","resume"):
        raise ValueError("invalid_scheduler_action")
    try:
        home=_sync_home(home)
        control=_sync_fd(home/_CONTROL_LOCK,True)
        try:
            try:
                fcntl.flock(control,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("scheduler_busy") from None
            observed=_observed_sync_status(home)
            flag=home/_SYNC_PAUSE
            if action=="pause":
                _set_sync_pause(flag)
                outcome="pause_requested"
            else:
                was_paused=observed["paused"]
                if action=="start" and was_paused:
                    raise ValueError("resume_required")
                if observed["legacy_running"]:
                    raise ValueError("legacy_scheduler_running")
                archive=observed["archive_enabled"]
                if archive and observed["archive_paused"]:
                    raise ValueError("archive_paused")
                volumes=[home]
                if archive:
                    volumes.append(Path(os.environ.get("GB_PG_DATA",str(Path.home()/"greenbull-pg/data"))))
                try:
                    enough=all(shutil.disk_usage(volume).free>=_SYNC_RESERVE_BYTES for volume in volumes)
                except OSError:
                    enough=False
                if not enough:
                    raise ValueError("low_storage")
                try:
                    if was_paused:flag.unlink()
                    started=not (observed["running"] or observed["launching"]) and _run_scheduler(home)
                except Exception:
                    if was_paused:_set_sync_pause(flag)
                    raise
                outcome=("start_requested" if started else
                         "resume_requested" if action=="resume" else "already_requested")
            # An accepted host change is still accepted if this follow-up
            # observation cannot identify the scheduler state.
            return dict(result=outcome,status=scheduler_status(home))
        finally:
            os.close(control)
    except (OSError,RuntimeError):
        raise ValueError("scheduler_state_unavailable") from None


def overview(pool):
    """Bounded aggregate counts for the existing Admin data center."""
    if pool.service!="reader":raise ValueError("reader service required")
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        ref=q(c,"""SELECT kind,count(*) AS batches,sum(observation_count) AS attempted_rows,max(imported_at) AS last_import
            FROM gb_market.reference_batches GROUP BY kind ORDER BY kind""").mappings().all()
        calendars=q(c,"""SELECT segment,status,count(*) AS days,min(trade_day) AS first,max(trade_day) AS last
            FROM gb_market.reviewed_session_days GROUP BY segment,status ORDER BY segment,status""").mappings().all()
        latest=q(c,"""SELECT active,count(*) AS instruments FROM
            (SELECT DISTINCT ON(instrument_id) instrument_id,active FROM gb_market.universe_observations
            ORDER BY instrument_id,observed_day DESC) u GROUP BY active ORDER BY active""").mappings().all()
        actions=q(c,"""SELECT count(*) AS observations,count(DISTINCT event_digest) AS distinct_events,
            count(DISTINCT report_digest) AS reports,max(observed_at) AS latest_fetch
            FROM gb_market.action_report_observations""").mappings().one()
        receipts=q(c,"""SELECT run_id,sequence,dataset,scope - 'checkpoint' AS scope,state,observations,source_digest,error_code,
            started_at,finished_at FROM gb_market.sync_run_receipts
            WHERE scope->>'kind' IS DISTINCT FROM 'daily_request_evidence' ORDER BY finished_at DESC,run_id,sequence LIMIT 30""").mappings().all()
        live_minutes=live_minute_overview(c,datetime.now(IST).date())
        observed_at=q(c,"SELECT now()").scalar_one()
    from central_sync import source_health
    try:
        health=source_health()
    except (OSError,ValueError,TypeError):
        health=dict(state="unavailable",reason="scheduler_journal_unavailable")
    return dict(source_health=health,live_minute_coverage=live_minutes,
                sync_observation=sync_observation_summary(receipts,observed_at),
                health_scope=dict(database="stored_reader_snapshot",scheduler="local_journal",
                    execution="unavailable",broker_sessions="unavailable",worker_readiness="unavailable",
                    ai="unavailable",storage="unavailable",live_feed="unavailable"),
                reference_batches=[dict(r,last_import=stamp(r["last_import"])) for r in ref],
                calendars=[dict(r,first=stamp(r["first"]),last=stamp(r["last"])) for r in calendars],
                latest_catalog_snapshots=[dict(r) for r in latest],
                actions=dict(actions,latest_fetch=stamp(actions["latest_fetch"])),
                sync_receipts=[dict(r,run_id=str(r["run_id"]),started_at=stamp(r["started_at"]),
                                    finished_at=stamp(r["finished_at"])) for r in receipts],
                live=False,provider_verified=False)


def action_search(pool,body):
    if pool.service!="reader":raise ValueError("reader service required")
    if not isinstance(body,dict) or set(body)!={"symbol","first","last","after"}:
        raise ValueError("invalid action query")
    symbol=body["symbol"]
    if not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",symbol):
        raise ValueError("invalid action symbol")
    a,b=iso_day(body["first"]),iso_day(body["last"])
    if not 0<=(b-a).days<366:raise ValueError("select up to 366 action ex-dates")
    after=body["after"]
    if after is not None:
        from .reference_plans import action_cursor
        cursor=action_cursor(after)
    else:cursor=("","")
    with pool.transaction() as c:
        rows=q(c,"""SELECT report_digest,event_digest,source_url,observed_at,symbol,series,
            ex_day,record_day,purpose,categories,raw_payload FROM gb_market.action_report_observations
            WHERE symbol=:symbol AND ex_day BETWEEN :a AND :b AND (report_digest,event_digest)>(:r,:e)
            ORDER BY report_digest,event_digest LIMIT 51""",symbol=symbol,a=a,b=b,r=cursor[0],e=cursor[1]).mappings().all()
    more=len(rows)>50;rows=rows[:50]
    items=[dict(r,observed_at=stamp(r["observed_at"]),ex_day=stamp(r["ex_day"]),record_day=stamp(r["record_day"])) for r in rows]
    response=dict(symbol=symbol,first=a.isoformat(),last=b.isoformat(),after=after,items=items,
                  next=[rows[-1]["report_digest"],rows[-1]["event_digest"]] if more else None,
                  live=False,execution_eligible=False,identity_verified=False,
                  method="Exact archived symbol/series and ex-date match; historical ISIN and adjustment factors are not inferred. Rows with unknown ex-date are excluded.")
    return dict(response,evidence_sha256=digest(response))

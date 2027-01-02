"""Bounded owner-private spot gap loader using stored reviewed exchange evidence."""
import argparse
from datetime import date, datetime, timedelta
import fcntl
import json
import os
import shutil
import stat
import time
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_plans import IST, wall_bounds
from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
from gb_backend.database.pg_index_minutes import SOURCE, UPSTOX_FIRST, UPSTOX_SOURCE
from gb_backend.database.reference_plans import canonical, digest
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from gb_backend.security.credential_vault import read_private
from private_upstox_auto import save, secure_directory
from private_upstox_intake import DEFAULT_DIR, _binding, from_vault, ingest

MAX_DAYS = 31
MAX_RUNS = 8
BACKLOG_START = date(2024,10,1)
MAX_BACKLOG_CHECKS = 16
STOP = frozenset(("account_unavailable","upstox_token_rejected","upstox_token_expired",
                 "provider_unavailable","rate_limited","shared_upstox_budget_unavailable",
                 "calendar_changed"))
# Whole-day intake would duplicate known shared minutes on a partial day.
ELIGIBLE = frozenset(("missing",))
REPAIR = frozenset(("partial","shared_out_of_session","shared_ambiguous","private_conflict"))


def _role(identity,owner):
    if not isinstance(owner,UUID):
        raise ValueError("invalid archive owner")
    with identity.identity.transaction() as c:
        return c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active"),
                         dict(u=owner)).scalar_one_or_none()


def _read_market(reader,code,day,reviewed_at):
    if reader.service!="reader" or code not in INDEX_SEGMENTS or day>=reviewed_at.astimezone(IST).date():
        raise ValueError("completed archive scope required")
    label=day.isoformat()
    with reader.transaction() as c:
        try:
            observed=reviewed_calendar_day(calendar_rows(c,label,label),INDEX_SEGMENTS[code],label)
            review=observed["source_review"]
            if observed["status"]=="unknown":
                return "calendar_unknown",None
            if not review or datetime.fromisoformat(review["fetched_at"])>reviewed_at:
                return "calendar_stale",None
            if observed["status"]=="closed":
                return "calendar_closed",None
            spans=observed["spans"]
            if not spans or observed["evidence_digest"] is None:
                return "calendar_stale",None
        except (KeyError,TypeError,ValueError):
            return "calendar_stale",None
        lo,hi=wall_bounds(day,day)
        expected={lo+n for a,b in spans for n in range(a,b)}
        def read_source(source):
            return c.execute(text("""SELECT minute FROM gb_market.index_minute_bars
                WHERE instrument=:code AND source=:source AND minute>=:lo AND minute<:hi
                ORDER BY minute LIMIT 1441"""),dict(code=code,source=source,lo=lo,hi=hi)).scalars().all()
        rows=read_source(UPSTOX_SOURCE)
        source=UPSTOX_SOURCE
        # Retained Termux bars are not new provider evidence; they do prevent
        # a duplicate whole-day private download. Never union two sources.
        if not rows:
            rows=read_source(SOURCE)
            source=SOURCE
    evidence=(observed["evidence_digest"],spans)
    if any(type(x) is not int for x in rows) or len(rows)!=len(set(rows)):
        return "shared_ambiguous",None
    actual=set(rows)
    if expected<=actual:
        # Extra closing-auction minutes remain stored; the reviewed continuous
        # session is complete and automatic reads project only that session.
        return ("shared_complete" if source==UPSTOX_SOURCE else "legacy_complete"),evidence
    return ("partial" if actual else "missing"),evidence


def _read_private(pool,owner,account,binding,code,day,evidence,today):
    if pool.service!="workspace":
        raise ValueError("private workspace required")
    with pool.workspace(owner) as c:
        if archive.selected_account(c,owner,account)!=binding:
            return "account_unavailable"
        row=c.execute(text("""SELECT digest,payload FROM gb_private.upstox_minute_batches
            WHERE owner_id=:u AND account_id=:a AND instrument=:code AND kind='spot'
              AND series_key=:code AND trade_day=CAST(:day AS date)"""),
            dict(u=owner,a=account,code=code,day=day.isoformat())).mappings().first()
    if row is None:
        return "absent"
    try:
        blob=row["payload"]
        witness,spans=evidence
        if row["digest"]!=digest(blob) or blob["calendar_digest"]!=witness:
            return "private_conflict"
        check=archive.minute_batch(code,day.isoformat(),witness,spans,blob["rows"],today=today)
        return "private_complete" if canonical(check)==canonical(blob) else "private_conflict"
    except (KeyError,TypeError,ValueError):
        return "private_conflict"


def assess(identity,owner,pin,code,day,reviewed_at):
    stage,review=_read_market(identity.market_reader,code,day,reviewed_at)
    if stage not in ("missing","partial"):
        return stage,review
    private=_read_private(identity.workspaces,owner,*pin,code,day,review,reviewed_at.astimezone(IST).date())
    return (stage if private=="absent" else private),review


def _backlog_scope(owner, account, first, codes):
    return dict(owner=str(owner),account=str(account),first=first.isoformat(),codes=list(codes),
                order="newest_first")


def _backlog_cursor(state, scope, first, last, codes):
    try:
        value=json.loads(read_private(state/"last-cycle.json"))
    except FileNotFoundError:
        return last,0
    if not isinstance(value,dict) or set(value)!={"scope","next_day","next_code"}:
        raise ValueError("invalid spot backlog cursor")
    if value["scope"]!=scope:
        return last,0
    next_day=date.fromisoformat(value["next_day"])
    next_code=value["next_code"]
    if (next_day.isoformat()!=value["next_day"] or next_day<first
            or type(next_code) is not int or not 0<=next_code<len(codes)):
        raise ValueError("invalid spot backlog scope")
    # A requested clock rollback restarts scanning. Neither cursor nor wrap
    # implies that a source date was complete.
    return (last,0) if next_day>last else (next_day,next_code)


def _advance_backlog(day, code_index, first, last, codes):
    if code_index+1<len(codes):
        return day,code_index+1,False
    if day>first:
        return day-timedelta(days=1),0,False
    return last,0,True


def run(identity,owner,*,now=None,lookback=14,limit=4,instruments=None,preview=False,
        fetch_one=ingest,backlog_first=None,state=None,guard=lambda:None,
        clock=time.monotonic,budget=85):
    if (type(lookback) is not int or not 1<=lookback<=MAX_DAYS
        or type(limit) is not int or not 1<=limit<=MAX_RUNS
        or type(budget) is not int or not 1<=budget<=85):
        raise ValueError("invalid automatic gap limits")
    if ((backlog_first is None)!=(state is None)
            or (backlog_first is not None and
                (type(backlog_first) is not date or backlog_first<BACKLOG_START
                 or limit<2 or not isinstance(state,Path)))):
        raise ValueError("invalid automatic backlog scope")
    codes=tuple(sorted(INDEX_SEGMENTS)) if instruments is None else tuple(instruments)
    if not codes or len(codes)!=len(set(codes)) or any(x not in INDEX_SEGMENTS for x in codes):
        raise ValueError("invalid automatic gap instruments")
    now=now or datetime.now(IST)
    if now.utcoffset() is None:
        raise ValueError("aware gap clock required")
    today=now.astimezone(IST).date()
    if backlog_first is not None and backlog_first>=today:
        raise ValueError("completed backlog dates required")
    deadline=clock()+budget

    def stop():
        return guard() or ("deadline_reached" if clock()>=deadline else None)

    report=dict(state="preview" if preview else "completed_bounded_cycle",coverage_verified=False,
                counts={},eligible=0,selected=0,attempted=0,receipts=[],repair_blockers=[],
                backlog_checked=0,backlog_eligible=0,backlog_attempted=0,backlog_wraps=0)
    blocked=stop()
    if blocked:
        return dict(report,state=blocked)
    try:
        selected=_binding(identity,owner) if _role(identity,owner)=="owner" else None
    except (OSError,ValueError):
        selected=None
    if selected is None:
        return dict(report,state="account_unavailable")
    pin=selected[0],selected[2]
    del selected
    candidates=[]
    old_candidates=[]
    repairs=report["repair_blockers"]

    def inspect_day(code,day,old=False):
        state,witness=assess(identity,owner,pin,code,day,now)
        counts=report["counts"]
        counts[state]=counts.get(state,0)+1
        if old:
            report["backlog_checked"]+=1
        if state in REPAIR:
            repairs.append(dict(instrument=code,day=day.isoformat(),state=state))
        if state in ELIGIBLE:
            report["eligible"]+=1
            if old:
                report["backlog_eligible"]+=1
            return (code,day,witness,old),None
        return None,state if state in STOP else None

    for delta in range(1,lookback+1):
        day=today-timedelta(days=delta)
        if day<UPSTOX_FIRST:
            break
        for code in codes:
            blocked=stop()
            if blocked:
                return dict(report,state=blocked)
            item,blocked=inspect_day(code,day)
            if blocked:
                return dict(report,state=blocked)
            if item and len(candidates)<limit:
                candidates.append(item)

    scope=next_position=None
    old_last=today-timedelta(days=lookback+1)
    if backlog_first is not None and backlog_first<=old_last:
        scope=_backlog_scope(owner,pin[0],backlog_first,codes)
        day,code_index=_backlog_cursor(state,scope,backlog_first,old_last,codes)
        # Reserve at least one slot for historical repair even if recent
        # dates keep producing gaps. Never exceed the original total cap.
        old_limit=max(limit-len(candidates),max(1,limit//2))
        for _ in range(MAX_BACKLOG_CHECKS):
            blocked=stop()
            if blocked:
                return dict(report,state=blocked)
            item,blocked=inspect_day(codes[code_index],day,True)
            if blocked:
                return dict(report,state=blocked)
            if item:
                old_candidates.append(item)
            day,code_index,wrapped=_advance_backlog(day,code_index,backlog_first,old_last,codes)
            next_position=(day,code_index)
            if wrapped:
                report["backlog_wraps"]+=1
                break
            if len(old_candidates)>=old_limit:
                break

    selected=candidates[:limit-len(old_candidates)]+old_candidates
    report["selected"]=len(selected)
    if preview:
        return report
    failed=False
    for code,day,witness,old in selected:
        blocked=stop()
        if blocked:
            return dict(report,state=blocked)
        stage,fresh=assess(identity,owner,pin,code,day,now)
        if stage not in ELIGIBLE or fresh!=witness:
            outcome=stage if stage not in ELIGIBLE else "calendar_changed"
            # A calendar digest change or newly unreviewed session is not an
            # ordinary gap skip; stop before advancing the persisted cursor.
            if fresh!=witness and stage not in STOP:
                outcome="calendar_changed"
            report["receipts"].append(dict(instrument=code,day=day.isoformat(),state=outcome))
            if stage in REPAIR:
                repairs.append(dict(instrument=code,day=day.isoformat(),state=stage))
            if outcome in STOP:
                return dict(report,state=outcome)
            continue
        blocked=stop()
        if blocked:
            return dict(report,state=blocked)
        receipt=fetch_one(identity,owner,code,day.isoformat(),pin=pin,resume=True,today=today,
                          expected_review=witness)
        stage=receipt["state"]
        report["attempted"]+=1
        if old:
            report["backlog_attempted"]+=1
        report["receipts"].append(dict(instrument=code,day=day.isoformat(),state=stage))
        if stage not in ("stored","already_stored"):
            failed=True
        if stage in STOP:
            # Transport/rate/account failure must not advance historical
            # progress past an unattempted selected date.
            return dict(report,state=stage)

    if next_position is not None:
        # Only cursor hints are retained. A crash before this save merely
        # repeats reviewed checks; complete source rows are never re-fetched.
        # All unknown/empty days are revisited on the next bounded sweep.
        save(state,dict(scope=scope,next_day=next_position[0].isoformat(),
                        next_code=next_position[1]))
    if not selected:
        counts=report["counts"]
        report["state"]=("spot_gap_repair_required" if repairs else
                         "no_eligible_gap" if counts.get("shared_complete") or counts.get("legacy_complete") or counts.get("private_complete")
                         else "reviewed_sessions_unavailable")
    elif failed:
        report["state"]="spot_gap_fetch_incomplete"
    elif repairs:
        report["state"]="spot_gap_repair_required"
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",type=UUID,required=True)
    p.add_argument("--lookback",type=int,default=14)
    p.add_argument("--limit",type=int,default=4)
    p.add_argument("--instrument",choices=sorted(INDEX_SEGMENTS),action="append")
    p.add_argument("--preview",action="store_true")
    p.add_argument("--backlog-first",type=date.fromisoformat)
    p.add_argument("--state-directory",type=Path)
    p.add_argument("--pg-data-directory",type=Path)
    p.add_argument("--scheduler-home",type=Path)
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--port",type=int,default=5433)
    a=p.parse_args(argv)
    identity=None
    fd=None
    try:
        backlog=a.backlog_first is not None
        if backlog != all(x is not None for x in (a.state_directory,a.pg_data_directory,a.scheduler_home)):
            raise ValueError("automatic backlog runtime scope required")
        if not backlog and any(x is not None for x in (a.state_directory,a.pg_data_directory,a.scheduler_home)):
            raise ValueError("incomplete backlog runtime scope")
        def guard():
            if not backlog:
                return None
            if os.path.lexists(a.scheduler_home/".central_sync.pause"):
                return "paused"
            if not (a.pg_data_directory/"PG_VERSION").is_file():
                return "runtime_configuration_unavailable"
            return ("low_storage" if min(shutil.disk_usage(a.pg_data_directory).free,
                     shutil.disk_usage(a.state_directory).free)<5_000_000_000 else None)
        state=secure_directory(a.state_directory) if backlog else None
        if state is not None:
            fd=os.open(state/"spot.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
            st=os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid()
                    or st.st_mode&0o077 or st.st_nlink!=1):
                raise ValueError("unsafe spot backlog lock")
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                print(json.dumps(dict(state="already_running",coverage_verified=False,attempted=0)))
                return 1
        blocked=guard()
        if blocked:
            result=dict(state=blocked,coverage_verified=False,attempted=0)
        else:
            identity=from_vault(a.directory,a.port)
            result=run(identity,a.owner,lookback=a.lookback,limit=a.limit,
                       instruments=a.instrument,preview=a.preview,backlog_first=a.backlog_first,
                       state=state,guard=guard)
    except Exception:
        result=dict(state="spot_gap_loader_unavailable",coverage_verified=False,attempted=0)
    finally:
        if identity is not None:
            identity.dispose()
        if fd is not None:
            os.close(fd)
    print(json.dumps(result,sort_keys=True))
    return 0 if result["state"] in ("preview","completed_bounded_cycle","no_eligible_gap") else 1


if __name__=="__main__":
    raise SystemExit(main())

"""Bounded owner-private spot gap loader using stored reviewed exchange evidence."""
import argparse
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_plans import IST, wall_bounds
from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
from gb_backend.database.pg_index_minutes import UPSTOX_FIRST, UPSTOX_SOURCE
from gb_backend.database.reference_plans import canonical, digest
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from private_upstox_intake import DEFAULT_DIR, _binding, from_vault, ingest

MAX_DAYS = 31
MAX_RUNS = 8
STOP = frozenset(("account_unavailable","upstox_token_rejected","upstox_token_expired"))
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
        rows=c.execute(text("""SELECT minute FROM gb_market.index_minute_bars
            WHERE instrument=:code AND source=:source AND minute>=:lo AND minute<:hi
            ORDER BY minute LIMIT 1441"""),dict(code=code,source=UPSTOX_SOURCE,lo=lo,hi=hi)).scalars().all()
    evidence=(observed["evidence_digest"],spans)
    if any(type(x) is not int for x in rows) or len(rows)!=len(set(rows)):
        return "shared_ambiguous",None
    actual=set(rows)
    if actual==expected or (expected<=actual):
        # Extra closing-auction minutes remain stored; the reviewed continuous
        # session is complete and automatic reads project only that session.
        return "shared_complete",evidence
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


def run(identity,owner,*,now=None,lookback=14,limit=4,instruments=None,preview=False,fetch_one=ingest):
    if (type(lookback) is not int or not 1<=lookback<=MAX_DAYS
        or type(limit) is not int or not 1<=limit<=MAX_RUNS):
        raise ValueError("invalid automatic gap limits")
    codes=tuple(sorted(INDEX_SEGMENTS)) if instruments is None else tuple(instruments)
    if not codes or len(codes)!=len(set(codes)) or any(x not in INDEX_SEGMENTS for x in codes):
        raise ValueError("invalid automatic gap instruments")
    now=now or datetime.now(IST)
    if now.utcoffset() is None:
        raise ValueError("aware gap clock required")
    today=now.astimezone(IST).date()
    try:
        selected=_binding(identity,owner) if _role(identity,owner)=="owner" else None
    except (OSError,ValueError):
        selected=None
    if selected is None:
        return dict(state="account_unavailable",coverage_verified=False,attempted=0)
    pin=selected[0],selected[2]
    del selected
    candidates=[]
    states={}
    repairs=[]
    total=0
    for delta in range(1,lookback+1):
        day=today-timedelta(days=delta)
        if day<UPSTOX_FIRST:
            break
        for code in codes:
            state,witness=assess(identity,owner,pin,code,day,now)
            states[state]=states.get(state,0)+1
            if state=="account_unavailable":
                return dict(state=state,coverage_verified=False,attempted=0,counts=states)
            if state in REPAIR:
                repairs.append(dict(instrument=code,day=day.isoformat(),state=state))
            if state in ELIGIBLE:
                total+=1
                if len(candidates)<limit:
                    candidates.append((code,day,witness))
    report=dict(state="preview" if preview else "completed_bounded_cycle",coverage_verified=False,
                counts=states,eligible=total,selected=len(candidates),attempted=0,receipts=[],repair_blockers=repairs)
    if preview:
        return report
    if not candidates:
        report["state"]=("spot_gap_repair_required" if repairs else
                          "no_eligible_gap" if states.get("shared_complete") or states.get("private_complete")
                          else "reviewed_sessions_unavailable")
        return report
    failed=False
    for code,day,witness in candidates:
        state,fresh=assess(identity,owner,pin,code,day,now)
        if state not in ELIGIBLE or fresh!=witness:
            report["receipts"].append(dict(instrument=code,day=day.isoformat(),
                state=state if state not in ELIGIBLE else "calendar_changed"))
            if state in REPAIR:
                repairs.append(dict(instrument=code,day=day.isoformat(),state=state))
            if state in STOP:
                report["state"]=state
                break
            continue
        receipt=fetch_one(identity,owner,code,day.isoformat(),pin=pin,resume=True,today=today,
                          expected_review=witness)
        state=receipt["state"]
        report["attempted"]+=1
        report["receipts"].append(dict(instrument=code,day=day.isoformat(),state=state))
        if state not in ("stored","already_stored"):
            failed=True
        if state in STOP:
            report["state"]=state
            break
    if failed and report["state"]=="completed_bounded_cycle":
        report["state"]="spot_gap_fetch_incomplete"
    elif repairs and report["state"]=="completed_bounded_cycle":
        report["state"]="spot_gap_repair_required"
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",type=UUID,required=True)
    p.add_argument("--lookback",type=int,default=14)
    p.add_argument("--limit",type=int,default=4)
    p.add_argument("--instrument",choices=sorted(INDEX_SEGMENTS),action="append")
    p.add_argument("--preview",action="store_true")
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--port",type=int,default=5433)
    a=p.parse_args(argv)
    identity=None
    try:
        identity=from_vault(a.directory,a.port)
        result=run(identity,a.owner,lookback=a.lookback,limit=a.limit,
                   instruments=a.instrument,preview=a.preview)
    except Exception:
        result=dict(state="spot_gap_loader_unavailable",coverage_verified=False,attempted=0)
    finally:
        if identity is not None:
            identity.dispose()
    print(json.dumps(result,sort_keys=True))
    return 0 if result["state"] in ("preview","completed_bounded_cycle","no_eligible_gap") else 1


if __name__=="__main__":
    raise SystemExit(main())

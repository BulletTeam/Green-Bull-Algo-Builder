"""Explicit bounded import of existing gb.db index bars into gb_market.
Legacy archive and explicitly acquired Upstox evidence share one immutable importer.
Provider requests are made by the existing downloader, never by the reader.
No credentials in output and no inferred exchange-session completeness.
"""
import argparse
import datetime as dt
import hashlib
import json
import sqlite3
import sys
import uuid
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from sqlalchemy import text
from pg_market import price,volume
from groww_paper_candles import IST

SOURCE="legacy_gb_spot"
UPSTOX_SOURCE="upstox_spot"
SOURCES=(SOURCE,UPSTOX_SOURCE)
UPSTOX_DOC="https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/"
UPSTOX_FIRST=dt.date(2022,1,1)  # provider documented availability, not coverage evidence
INSTRUMENTS=("N50","BN","SEN","FIN")
EPOCH=dt.date(1970,1,1)
MAX_ROWS=30*1440

def read_plan(path,instrument,first,last,*,today=None):
    today=today or dt.datetime.now(IST).date()
    a,b=dt.date.fromisoformat(first),dt.date.fromisoformat(last)
    if instrument not in INSTRUMENTS or a.isoformat()!=first or b.isoformat()!=last or not 0<=(b-a).days<30 or b>=today:
        raise ValueError("Choose one index and up to 30 calendar days ending before today IST")
    path=Path(path).expanduser()
    if path.is_symlink() or not path.is_file():raise ValueError("Missing or unsafe source")
    lo,hi=(a-EPOCH).days*1440,((b-EPOCH).days+1)*1440
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        rows=db.execute("SELECT t,o,h,l,c,v FROM bars WHERE instr=? AND t>=? AND t<? ORDER BY t LIMIT ?",
                        (instrument,lo,hi,MAX_ROWS+1)).fetchall()
    if not 1<=len(rows)<=MAX_ROWS:raise ValueError("Empty or oversized minute batch")
    return dict(version=1,source=SOURCE,instrument=instrument,first=first,last=last,
                rows=normalize_rows(rows,lo,hi))


def normalize_rows(rows,lo,hi):
    if not 1<=len(rows)<=MAX_ROWS:raise ValueError("Empty or oversized minute batch")
    result=[];prev=-1
    for t,o,h,l,c,v in rows:
        if type(t) is not int or not lo<=t<hi or t<=prev:
            raise ValueError("Invalid minute identity")
        o,h,l,c=map(price,(o,h,l,c))
        if not l<=min(o,c)<=max(o,c)<=h:raise ValueError("Invalid OHLC")
        result.append({"minute":t,"open":str(o),"high":str(h),"low":str(l),"close":str(c),"volume":volume(v)})
        prev=t
    return result

def report(plan):
    digest=hashlib.sha256(json.dumps(plan,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    return {"sha256":digest,"source":plan["source"],"instrument":plan["instrument"],"first":plan["first"],"last":plan["last"],
            "observations":len(plan["rows"]),"live":False,"provider_verified":False,"calendar_verified":False}

def _reviewed_provider_rows(c,plan):
    """Select only genuine provider bars inside an exact reviewed cash session."""
    from .market_inspector import INDEX_SEGMENTS,calendar_rows
    from ..market_data.chart_sessions import reviewed_calendar_day

    segment=INDEX_SEGMENTS[plan["instrument"]]
    calendar=calendar_rows(c,plan["first"],plan["last"])
    accepted=[];sessions={};unknown=outside=0
    for row in plan["rows"]:
        day_number,minute=divmod(row["minute"],1440)
        day=(EPOCH+dt.timedelta(days=day_number)).isoformat()
        if day not in sessions:
            sessions[day]=reviewed_calendar_day(calendar,segment,day)
        reviewed=sessions[day]
        if reviewed["status"]=="unknown":
            unknown+=1
        elif reviewed["status"]=="open" and any(a<=minute<b for a,b in reviewed["spans"]):
            accepted.append(row)
        else:
            outside+=1
    evidence={day:sessions[day]["evidence_digest"] for day in sorted(sessions)}
    return accepted,evidence,unknown,outside


def _spot_day_repair_scope(c,instrument,day):
    """Resolve one reviewed central Upstox grid, without consulting legacy/private rows."""
    from .market_inspector import INDEX_SEGMENTS,calendar_rows
    from ..market_data.chart_sessions import reviewed_calendar_day
    segment=INDEX_SEGMENTS[instrument]
    review=reviewed_calendar_day(calendar_rows(c,day,day),segment,day)
    if review["status"]!="open" or not review["source_review"] or not review["spans"]:
        raise ValueError("reviewed open spot day required")
    base=(dt.date.fromisoformat(day)-EPOCH).days*1440
    grid={base+n for a,b in review["spans"] for n in range(a,b)}
    if not 1<=len(grid)<=1440:raise ValueError("invalid reviewed spot grid")
    minutes=c.execute(text("""SELECT minute FROM gb_market.index_minute_bars
        WHERE instrument=:i AND source=:s AND minute>=:lo AND minute<:hi
        ORDER BY minute LIMIT 1441"""),dict(i=instrument,s=UPSTOX_SOURCE,lo=base,hi=base+1440)).scalars().all()
    if len(minutes)>1440 or any(type(m) is not int for m in minutes) or len(minutes)!=len(set(minutes)):
        raise ValueError("ambiguous retained spot identity")
    # Existing auction/out-of-session rows remain untouched, never count as the grid.
    return review,grid,set(minutes)&grid


def spot_repair_preflight(pool,instrument,day):
    """Read-only exact-day repair candidate; no history watermark or other source."""
    if pool.service!="ingest":raise ValueError("central ingest scope required")
    validate_spot_scope(instrument,day,day,spot_request(instrument,day,day))
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        review,grid,existing=_spot_day_repair_scope(c,instrument,day)
    state="partial" if 0<len(existing)<len(grid) else "already_complete" if existing==grid else "no_shared_overlap"
    return dict(state=state,review=review,expected_minutes=len(grid),existing_minutes=len(existing))


def _verified_rows(c,rows,inst,source):
    """Every supplied identity and OHLCV value must match (including NULL vs 0)."""
    for i in range(0,len(rows),500):
        batch=rows[i:i+500]
        params={"p":json.dumps(batch),"inst":inst,"source":source}
        count=c.execute(text("""SELECT count(*) FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS b(
          minute bigint,open numeric,high numeric,low numeric,close numeric,volume bigint)
          JOIN gb_market.index_minute_bars d USING(minute)
          WHERE d.instrument=:inst AND d.source=:source AND
          (d.open,d.high,d.low,d.close)=(b.open,b.high,b.low,b.close)
          AND d.volume IS NOT DISTINCT FROM b.volume"""),params).scalar_one()
        if count!=len(batch):raise ValueError("Conflicting minute evidence; import rolled back")


def apply_plan(pool,plan,expected,*,check=lambda:None,repair_review=None):
    info=report(plan)
    if pool.service!="ingest" or info["sha256"]!=expected:raise ValueError("Invalid ingest scope or confirmation")
    if plan["source"] not in SOURCES or plan["instrument"] not in INSTRUMENTS or not 1<=len(plan["rows"])<=MAX_ROWS:
        raise ValueError("Invalid plan")
    a,b=dt.date.fromisoformat(plan["first"]),dt.date.fromisoformat(plan["last"])
    if not 0<=(b-a).days<30 or b>=dt.datetime.now(IST).date():raise ValueError("Invalid minute scope")
    lo,hi=(a-EPOCH).days*1440,((b-EPOCH).days+1)*1440
    if plan["source"]==UPSTOX_SOURCE:
        validate_spot_scope(plan["instrument"],plan["first"],plan["last"],plan.get("request"))
    if repair_review is not None and (plan["source"]!=UPSTOX_SOURCE or a!=b):
        raise ValueError("repair requires one exact completed shared provider day")
    previous=-1
    for row in plan["rows"]:
        t=row["minute"]
        if type(t) is not int or not lo<=t<hi or t<=previous:raise ValueError("Invalid minute identity")
        previous=t
        o,h,l,c=map(price,(row["open"],row["high"],row["low"],row["close"]))
        if not l<=min(o,c)<=max(o,c)<=h or volume(row["volume"])!=row["volume"]:
            raise ValueError("Invalid minute values")
    check()
    with pool.transaction() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(573418684)"))
        rows=plan["rows"];publish_digest=expected
        if plan["source"]==UPSTOX_SOURCE:
            rows,evidence,unknown,outside=_reviewed_provider_rows(c,plan)
            # Do not mistake an old unfiltered import receipt for this exact
            # accepted subset. Bind the receipt to raw evidence AND the calendar.
            publish_digest=report(dict(plan,rows=rows,raw_digest=expected,reviewed_sessions=evidence))["sha256"]
            info=dict(info,observations=len(rows),source_observations=len(plan["rows"]),
                      outside_reviewed_session=outside,calendar_unknown=unknown,
                      publish_sha256=publish_digest)
            if not rows and repair_review is None:
                return dict(info,state="source_unavailable",
                            error_code="calendar_unavailable" if unknown else "outside_reviewed_session")
        receipt_exists=c.execute(text("SELECT 1 FROM gb_market.import_batches WHERE digest=:d"),{"d":publish_digest}).scalar()
        if repair_review is not None:
            review,grid,existing=_spot_day_repair_scope(c,plan["instrument"],plan["first"])
            if review!=repair_review:raise ValueError("spot repair calendar changed")
            if {row["minute"] for row in rows}!=grid:
                raise ValueError("provider response misses reviewed spot minutes")
            if not existing:raise ValueError("repair requires existing shared provider overlap")
            overlap=[row for row in rows if row["minute"] in existing]
            check()
            _verified_rows(c,overlap,plan["instrument"],plan["source"])
            missing=[row for row in rows if row["minute"] not in existing]
            info=dict(info,inserted_minutes=len(missing),overlap_minutes=len(overlap),expected_minutes=len(grid))
            if receipt_exists and missing:raise ValueError("repair receipt conflicts with retained minutes")
            if not missing:
                check()
                return dict(info,state="already_complete")
            insert_rows=missing
        else:
            if receipt_exists:return dict(info,state="already_imported")
            insert_rows=rows
        # Insert and verify typed evidence in bounded sets. Conflicts never overwrite.
        for i in range(0,len(insert_rows),500):
            check()
            batch=insert_rows[i:i+500]
            params={"p":json.dumps(batch),"inst":plan["instrument"],"source":plan["source"]}
            c.execute(text("""INSERT INTO gb_market.index_minute_bars(instrument,source,minute,open,high,low,close,volume)
              SELECT :inst,:source,b.minute,b.open,b.high,b.low,b.close,b.volume
              FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS b(minute bigint,open numeric,high numeric,low numeric,close numeric,volume bigint)
              ON CONFLICT DO NOTHING"""),params)
            _verified_rows(c,batch,plan["instrument"],plan["source"])
        if repair_review is not None:
            check()
            _verified_rows(c,rows,plan["instrument"],plan["source"])
            check()
        c.execute(text("""INSERT INTO gb_market.import_batches(digest,kind,instrument_count,observation_count)
                   VALUES(:d,'index_minute',1,:n)"""),{"d":publish_digest,"n":len(rows)})
    return dict(info,state="imported")


def spot_request(instrument,first,last):
    from config import INSTR
    return dict(provider="upstox",instrument_key=INSTR[instrument]["key"],first=first,last=last,
                unit="minutes",interval=1,source_url=UPSTOX_DOC)


def validate_spot_scope(instrument,first,last,request):
    from .pg_market import iso_day
    a,b=iso_day(first),iso_day(last)
    if instrument not in INSTRUMENTS or not UPSTOX_FIRST<=a<=b<dt.datetime.now(IST).date() or (b-a).days>=28:
        raise ValueError("invalid completed provider window")
    if request!=spot_request(instrument,first,last):raise ValueError("provider request identity mismatch")
    return a,b


def provider_plan(instrument,first,last,candles):
    request=spot_request(instrument,first,last)
    a,b=validate_spot_scope(instrument,first,last,request)
    lo,hi=(a-EPOCH).days*1440,((b-EPOCH).days+1)*1440
    if not isinstance(candles,list) or len(candles)>MAX_ROWS:raise ValueError("invalid provider response")
    rows=[]
    for row in candles:
        if not isinstance(row,(list,tuple)) or len(row)<6:raise ValueError("invalid provider candle")
        stamp=dt.datetime.fromisoformat(row[0])
        if stamp.utcoffset() is None or stamp.second or stamp.microsecond:raise ValueError("invalid minute timestamp")
        local=stamp.astimezone(IST);minute=(local.date()-EPOCH).days*1440+local.hour*60+local.minute
        rows.append((minute,*row[1:6]))
    rows.sort(key=lambda x:x[0])
    return dict(version=1,source=UPSTOX_SOURCE,instrument=instrument,first=first,last=last,
                request=request,rows=normalize_rows(rows,lo,hi) if rows else [])


def spot_acquisition_state(pool,instrument,first,today):
    """A fetch cursor is not a coverage claim; reviewed missing minutes stay repairable."""
    from gb_backend.database.market_inspector import INDEX_SEGMENTS
    if instrument not in INSTRUMENTS:raise ValueError("invalid index")
    with pool.transaction() as c:
        ranges=c.execute(text("""SELECT DISTINCT scope->'request'->>'first' AS first,scope->'request'->>'last' AS last
            FROM gb_market.sync_run_receipts WHERE dataset='index_minute' AND scope->>'kind'='upstox_acquisition'
            AND scope->>'instrument'=:i AND scope->>'repair'='false'
            AND (state IN ('imported','already_imported','source_empty') OR
                 (state='source_unavailable' AND error_code IN ('calendar_unavailable','outside_reviewed_session')))
            AND scope->'request'->>'last'>=:first AND scope->'request'->>'first'<:today ORDER BY first,last"""),
            dict(i=instrument,first=first.isoformat(),today=today.isoformat())).all()
        cursor=first
        for a,b in ranges:
            a,b=dt.date.fromisoformat(a),dt.date.fromisoformat(b)
            if a>cursor:break
            if b>=cursor:cursor=min(today,b+dt.timedelta(days=1))
        last=(cursor-dt.timedelta(days=1)).isoformat() if cursor>first else None
        repair=c.execute(text("""SELECT s.trade_day FROM gb_market.reviewed_session_days s
            WHERE s.segment=:segment AND s.status='open' AND s.trade_day>=:first AND s.trade_day<:today
            AND (CAST(:last AS date) IS NOT NULL AND s.trade_day<=CAST(:last AS date))
            AND NOT EXISTS(SELECT 1 FROM gb_market.sync_run_receipts r WHERE r.dataset='index_minute'
                AND r.scope->>'kind'='upstox_acquisition' AND r.scope->>'instrument'=:i
                AND r.scope->>'repair'='true' AND r.scope->'request'->>'first'=s.trade_day::text
                AND r.finished_at>now()-interval '1 hour')
            AND EXISTS(SELECT 1 FROM jsonb_array_elements(s.spans) span
                CROSS JOIN LATERAL generate_series((span->>0)::int,(span->>1)::int-1) m(minute)
                WHERE NOT EXISTS(SELECT 1 FROM gb_market.index_minute_bars b WHERE b.instrument=:i
                    AND b.source=:source AND b.minute=(s.trade_day-DATE '1970-01-01')::bigint*1440+m.minute))
            ORDER BY s.trade_day LIMIT 1"""),dict(segment=INDEX_SEGMENTS[instrument],i=instrument,source=UPSTOX_SOURCE,
                first=first,today=today,last=last)).scalar_one_or_none()
    return dict(last=dt.date.fromisoformat(last) if last else None,repair=repair)


def record_spot_attempt(pool,instrument,first,last,repair,started,state,count,digest=None,error=None):
    from .reference_store import write_receipt
    write_receipt(pool,dict(run_id=str(uuid.uuid4()),sequence=0,dataset="index_minute",
        scope=dict(kind="upstox_acquisition",instrument=instrument,repair=repair,request=spot_request(instrument,first,last)),
        state=state,observations=count,source_digest=digest,error_code=error,
        started_at=started.isoformat(),finished_at=max(started,dt.datetime.now(dt.timezone.utc)).isoformat()))


def spot_repair_attempts(c,indices,first,last):
    if not indices:return {}
    rows=c.execute(text("""SELECT DISTINCT ON(scope->>'instrument',scope->'request'->>'first')
        scope->>'instrument' AS instrument,scope->'request'->>'first' AS day,state,finished_at,source_digest,error_code
        FROM gb_market.sync_run_receipts WHERE dataset='index_minute' AND scope->>'kind'='upstox_acquisition'
        AND scope->>'repair'='true' AND scope->>'instrument'=ANY(:ids)
        AND scope->'request'->>'first' BETWEEN :first AND :last
        ORDER BY scope->>'instrument',scope->'request'->>'first',finished_at DESC,run_id DESC"""),
        dict(ids=list(indices),first=first,last=last)).mappings().all()
    return {(r['instrument'],r['day']):dict(state=r['state'],finished_at=r['finished_at'].isoformat(),
                source_digest=r['source_digest'],error_code=r['error_code']) for r in rows}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["plan","apply"])
    p.add_argument("--db",required=True,type=Path)
    p.add_argument("--instrument",required=True,choices=INSTRUMENTS)
    p.add_argument("--from",dest="first",required=True);p.add_argument("--to",dest="last",required=True)
    p.add_argument("--expected-sha256");p.add_argument("--confirm-dev",action="store_true")
    p.add_argument("--directory",type=Path);p.add_argument("--port",type=int,default=5433)
    a=p.parse_args()
    if a.mode=="apply" and not(a.confirm_dev and a.expected_sha256):p.error("apply requires --confirm-dev and --expected-sha256")
    pool=None
    try:
        plan=read_plan(a.db,a.instrument,a.first,a.last)
        if a.mode=="plan":r=report(plan)
        else:
            from pg_provision import DEFAULT_DIR,credentials
            from credential_vault import LocalVault
            from pg_runtime import RuntimePool
            pw=credentials(LocalVault(a.directory or DEFAULT_DIR),a.port)
            pool=RuntimePool("ingest",pw["ingest"],port=a.port)
            r=apply_plan(pool,plan,a.expected_sha256)
        print(json.dumps(r,sort_keys=True))
    except Exception as exc:
        print("MINUTE IMPORT FAILED:",type(exc).__name__,file=sys.stderr);return 1
    finally:
        if pool:pool.dispose()
    return 0

if __name__=="__main__":raise SystemExit(main())



# Exact keys from the index acquisition catalog. This is deliberately not an
# arbitrary provider instrument, a derivative, a rolling key, or a live quote.
PROVIDER_INDEX_KEYS = {"BN": "NSE_INDEX|Nifty Bank", "N50": "NSE_INDEX|Nifty 50"}
PROVIDER_FINAL_INDEX_SOURCE = "stored_upstox_provider_final"
PROVIDER_INDEX_SQL = """
    SELECT DISTINCT ON (o.minute_start)
           o.minute_start,o.open,o.high,o.low,o.close,o.volume,
           count(*) OVER (PARTITION BY o.minute_start,o.observed_at) AS revision_ties
      FROM gb_market.minute_source_mapping m
      JOIN gb_market.minute_instrument_terms t USING (instrument_id,segment)
      JOIN gb_market.minute_observations o
        USING (instrument_id,segment,trade_day,provider,source_key)
     WHERE m.segment='NSE_EQ' AND t.kind='index'
       AND m.trade_day=:day AND m.provider='upstox' AND m.source_key=:key
       AND o.finality='provider_final'
       AND o.minute_start+interval '65 seconds'<=:asof AND o.observed_at<=:asof
     ORDER BY o.minute_start,o.observed_at DESC,o.source_digest DESC
     LIMIT 1441
"""


def provider_final_index_minutes(pool, instrument, *, now=None):
    """One exact, reviewed IST session. No provider request or historical merge."""
    from .market_inspector import calendar_rows
    from ..market_data.chart_sessions import reviewed_calendar_day
    if type(instrument) is not str or instrument not in PROVIDER_INDEX_KEYS:
        raise ValueError("unsupported provider-final index chart")
    if pool is None or pool.service != "reader":
        from desk_auth import Denied
        raise Denied("market_service_unavailable")
    now = dt.datetime.now(dt.timezone.utc) if now is None else now
    if not isinstance(now, dt.datetime) or now.utcoffset() is None:
        raise ValueError("invalid index chart clock")
    day = now.astimezone(IST).date()
    label = day.isoformat()
    result = dict(symbol=instrument, exchange="INDEX", trade_day=label,
                  source=PROVIDER_FINAL_INDEX_SOURCE, live=False, execution_eligible=False,
                  state="storage_unavailable", closed_minutes_expected=None, latest_ist=None, chart_minutes=[])
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        c.exec_driver_sql("SET LOCAL statement_timeout='3s'")
        relations = c.execute(text("""SELECT
            to_regclass('gb_market.minute_source_mapping') IS NOT NULL,
            to_regclass('gb_market.minute_instrument_terms') IS NOT NULL,
            to_regclass('gb_market.minute_observations') IS NOT NULL""")).one()
        if not all(relations):
            return result
        try:
            row = reviewed_calendar_day(calendar_rows(c,label,label),"NSE_EQ",label)
        except (ValueError, TypeError, KeyError):
            return dict(result,state="calendar_stale")
        if row["status"] == "unknown":
            return dict(result,state="calendar_unreviewed")
        if row["source_review"] is None:
            return dict(result,state="calendar_stale")
        if row["status"] == "closed":
            return dict(result,state="session_closed",closed_minutes_expected=0)
        base = dt.datetime.combine(day, dt.time.min, IST)
        spans = {}
        for start,end in row["spans"]:
            start_dt,end_dt = (base+dt.timedelta(minutes=x) for x in (start,end))
            for mark in range(start,end):
                slot = base+dt.timedelta(minutes=mark)
                if slot+dt.timedelta(seconds=65)<=now:
                    spans[slot]=(start_dt,end_dt)
        result["closed_minutes_expected"]=len(spans)
        if not spans:
            return dict(result,state="waiting_for_first_close")
        rows = c.execute(text(PROVIDER_INDEX_SQL),dict(day=day,key=PROVIDER_INDEX_KEYS[instrument],asof=now)).mappings().all()
    if not rows:
        return dict(result,state="provider_minutes_unavailable")
    chart=[]
    last=None
    for item in rows:
        slot=item["minute_start"]
        if item["revision_ties"]!=1 or slot not in spans or (last is not None and slot<=last):
            return dict(result,state="invalid_provider_evidence")
        last=slot
        start,end=spans[slot]
        chart.append(dict(start_ms=int(slot.timestamp()*1000),calendar_known=True,
                          calendar_digest=row["evidence_digest"],session_start_ms=int(start.timestamp()*1000),
                          session_end_ms=int(end.timestamp()*1000),
                          **{k:str(item[k]) if item[k] is not None else None
                             for k in ("open","high","low","close","volume")}))
    state=("stored_behind_expected" if last<max(spans) else "stored_with_gaps" if
           len(chart)<len(spans) else "stored_closed_minutes")
    return dict(result,state=state,latest_ist=last.astimezone(IST).isoformat(),chart_minutes=chart)

def research_minutes(pool, instrument, days, today, *, study_warmup=False):
    """One exact index and window, with optional internal-only closed study history."""
    if type(study_warmup) is not bool:raise ValueError("invalid study history request")
    from gb_backend.ai.workspace_research import intraday_cycles, intraday_cycle_evidence
    from gb_backend.reliability.stress import replay
    from gb_backend.database.market_inspector import calendar_rows,index_day,INDEX_SEGMENTS
    if instrument not in INSTRUMENTS or type(days) is not int or days not in (5, 10, 20):
        raise ValueError('Select an index and a supported calendar window')
    if type(today) is not dt.date or today>dt.datetime.now(IST).date():
        raise ValueError('Select a completed archive cutoff')
    if pool is None:
        from desk_auth import Denied
        raise Denied('market_service_unavailable')
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        end = c.execute(text("""SELECT max(minute) FROM gb_market.index_minute_bars
            WHERE instrument=:i AND source=:s AND minute<:cutoff"""),
            dict(i=instrument,s=SOURCE,cutoff=(today-EPOCH).days*1440)).scalar_one()
        last_day=(EPOCH+dt.timedelta(days=end//1440) if end is not None
                  else today-dt.timedelta(days=1))
        first_day=last_day-dt.timedelta(days=days-1)
        rows=[]
        if end is not None:
            rows=c.execute(text("""SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_bars
                WHERE instrument=:i AND source=:s AND minute BETWEEN :first AND :last
                ORDER BY minute LIMIT :cap"""),dict(i=instrument,s=SOURCE,
                first=(first_day-EPOCH).days*1440,last=end,cap=days*1440)).mappings().all()
        calendar=calendar_rows(c,first_day.isoformat(),last_day.isoformat())
    # Give every selected calendar day a state, including holidays and days
    # with no bars at all. A foreign or unknown review cannot fill a missing
    # session. Keep existing observations and their volume precision unchanged.
    grouped={}
    for r in rows:
        day=(EPOCH+dt.timedelta(days=r["minute"]//1440)).isoformat()
        grouped.setdefault(day,[]).append(dict(minute=r["minute"]%1440,volume=r["volume"]))
    calendar_days=[(first_day+dt.timedelta(days=i)).isoformat() for i in range(days)]
    coverage=dict(anchor="archived_day" if end is not None else "last_completed_day_no_archive",
                  uncovered_recent_calendar_days=(today-last_day).days-1 if end is not None else None,
                  days=[index_day(instrument,day,calendar,grouped.get(day,[])) for day in calendar_days])
    def label(m):
        return f'{EPOCH+dt.timedelta(days=m//1440)} {m%1440//60:02}:{m%60:02}'
    session_count = len({r['minute']//1440 for r in rows})
    exact_minutes=[]
    # The same canonical query supplied these rows. Do not broaden the
    # instrument, days or provider, and preserve the public chart's 480 cap.
    for r in rows[-(1000 if study_warmup else 480):]:
        minute=r['minute'];day=(EPOCH+dt.timedelta(days=minute//1440)).isoformat()
        evidence=calendar.get((INDEX_SEGMENTS[instrument],day))
        span=next(((a,b) for a,b in evidence['spans'] if a<=minute%1440<b),None) if evidence else None
        midnight=(minute//1440)*1440*60000-19800000
        exact_minutes.append(dict(start_ms=minute*60000-19800000,**{
            k:str(r[k]) if r[k] is not None else None for k in ('open','high','low','close','volume')},
            calendar_known=evidence is not None,calendar_digest=evidence['evidence_digest'] if evidence else None,
            session_start_ms=midnight+span[0]*60000 if span else None,
            session_end_ms=midnight+span[1]*60000 if span else None))
    chart_minutes=exact_minutes[-480:]
    return dict(exchange='INDEX',symbol=instrument,source=SOURCE,timeframe='intraday',window=days,
                **({'study_minutes':exact_minutes} if study_warmup else {}),
                status='stored_history' if rows else 'no_history',live=False,execution_eligible=False,
                observations=len(rows),sessions=session_count,first=label(rows[0]['minute']) if rows else None,
                last=label(end) if end is not None else None,calendar_verified=False,provider_verified=False,
                session_coverage=coverage,buckets=intraday_cycles(rows),cycle_evidence=intraday_cycle_evidence(rows,calendar,INDEX_SEGMENTS[instrument],selected_days=calendar_days),
                chart_minutes=chart_minutes,stress_replay=replay(chart_minutes),bars=[dict(day=label(r['minute']), **{
                    k:str(r[k]) if r[k] is not None else None for k in ('open','high','low','close','volume')})
                    for r in rows[-120:]])

def research_calendar_periods(pool,instrument,timeframe,window,today):
    """Exact stored index reference only, never a Groww/live or option contract chart."""
    from .market_inspector import calendar_rows, INDEX_SEGMENTS
    from gb_backend.ai.workspace_research import selection, completed_periods, contiguous_period_suffix, time_cycles
    from gb_backend.ai.instrument_research import summarize
    from gb_backend.ai.research_evidence import canonical
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day

    selection(timeframe,window)
    if instrument not in INSTRUMENTS or type(today) is not dt.date or today>dt.datetime.now(IST).date():
        raise ValueError("invalid index calendar scope")
    if pool is None or pool.service!="reader":
        from desk_auth import Denied
        raise Denied("market_service_unavailable")
    cap=185 if timeframe=="daily" else 370
    first=today-dt.timedelta(days=cap)
    last=today-dt.timedelta(days=1)
    lo,hi=(first-EPOCH).days*1440,(today-EPOCH).days*1440
    segment=INDEX_SEGMENTS[instrument]
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        c.exec_driver_sql("SET LOCAL statement_timeout = '4s'")
        review=calendar_rows(c,first.isoformat(),last.isoformat())
        # Uniqueness of (instrument,source,minute), 375 distinct keys and
        # exact endpoints together prove the contiguous regular session.
        rows=c.execute(text("""SELECT minute/1440 AS day_index,count(*) AS observed,min(minute) AS first,max(minute) AS last,
               (array_agg(open ORDER BY minute))[1] AS open,max(high) AS high,min(low) AS low,
               (array_agg(close ORDER BY minute DESC))[1] AS close,
               CASE WHEN count(volume)=count(*) THEN sum(volume) END AS volume
            FROM gb_market.index_minute_bars
            WHERE instrument=:i AND source=:s AND minute>=:lo AND minute<:hi
            GROUP BY minute/1440 ORDER BY minute/1440"""),
            dict(i=instrument,s=SOURCE,lo=lo,hi=hi)).mappings().all()
    calendar={day:reviewed_calendar_day(review,lane,day) for lane,day in review if lane==segment}
    daily, rejected = [], {}
    by_day={r["day_index"]:r for r in rows}
    for index in range(lo//1440,hi//1440):
        day=EPOCH+dt.timedelta(days=index); key=day.isoformat()
        reviewed=calendar.get(key)
        obs=by_day.get(index)
        if not reviewed or not reviewed["source_review"]:
            rejected[key]="calendar_unknown";continue
        if reviewed["status"]=="closed" and not obs:
            continue
        if reviewed["status"]!="open" or reviewed["spans"]!=[[555,930]]:
            rejected[key]="not_reviewed_regular_session";continue
        base=index*1440
        if not obs or (obs["observed"],obs["first"],obs["last"])!=(375,base+555,base+929):
            rejected[key]="minute_grid_incomplete";continue
        daily.append(dict(day=key,**{k:str(obs[k]) if obs[k] is not None else None
                    for k in ("open","high","low","close","volume")},
                    period_start=key,period_end=(day+dt.timedelta(days=1)).isoformat(),
                    coverage_state="complete_reviewed_minutes",expected_minutes=375,source_bars=375,
                    price_basis="stored_index_spot",fetched_at=None,
                    calendar_evidence_sha256=canonical(reviewed)[1]))
    if timeframe=="daily":
        complete=daily
        cutoff=max((key for key in rejected if daily and key<daily[-1]["day"]),default="")
        contiguous=[r for r in daily if r["day"]>cutoff]
        status=dict(completed=len(complete),current_period_excluded=True,end_exclusive=True)
    else:
        # When irregular/unknown/missing days exist, the exact per-day
        # observations cannot match the period's required reviewed date set.
        safe_calendar={day:r for day,r in calendar.items() if rejected.get(day)!="not_reviewed_regular_session"}
        complete,status=completed_periods(daily,safe_calendar,timeframe,today)
        contiguous=contiguous_period_suffix(complete)
    research=contiguous[-window:]
    status.update(continuous_observations=len(contiguous),period_history_calendar_days=cap,
                  rejected_day_counts={reason:sum(v==reason for v in rejected.values()) for reason in sorted(set(rejected.values()))},
                  current_period_excluded=True)
    result=dict(exchange="INDEX",symbol=instrument,instrument_key=instrument,source=SOURCE,timeframe=timeframe,window=window,
                chart_periods=complete[-window:],bars=research,period_quality=status,status="stored_history" if complete else "no_proven_period",
                live=False,execution_eligible=False,as_of=research[-1]["day"] if research else None,
                calendar_scope="regular_reviewed_sessions_only",provider_verified=False,acquired_at_available=False,
                technical=summarize(research),time=time_cycles(research,timeframe))
    return dict(result,evidence_sha256=canonical(result)[1])


def setup_scan_minutes(pool,instrument,start,end,*,source=SOURCE):
    """Read only the exact stored instrument and closed date window; never fill gaps."""
    if instrument not in INSTRUMENTS or source not in SOURCES or type(start) is not dt.date or type(end) is not dt.date or not 0<=(end-start).days<7:
        raise ValueError("invalid setup scan archive scope")
    if end>=dt.datetime.now(IST).date():
        raise ValueError("setup scan requires a closed date window")
    if pool is None:
        from desk_auth import Denied
        raise Denied("market_service_unavailable")
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        return _setup_rows(c,instrument,start,end,source=source)


def _setup_rows(c,instrument,start,end,*,source):
    lo,hi=(start-EPOCH).days*1440,((end-EPOCH).days+1)*1440
    cap=((end-start).days+1)*375
    rows=c.execute(text("""SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_bars
        WHERE instrument=:i AND source=:s AND minute>=:lo AND minute<:hi
        ORDER BY minute LIMIT :cap"""),dict(i=instrument,s=source,lo=lo,hi=hi,cap=cap+1)).mappings().all()
    if len(rows)>cap:raise ValueError("archive exceeds nominal minute bounds")
    if any(type(r["minute"]) is not int or not lo<=r["minute"]<hi or not 555<=r["minute"]%1440<930 for r in rows):
        raise ValueError("invalid archived minute identity")
    return [dict(minute=r["minute"],**{k:str(r[k]) if r[k] is not None else None
                for k in ("open","high","low","close","volume")}) for r in rows]

def setup_context_minutes(pool,instrument,start,end,*,source=SOURCE):
    """Exact bounded selected spot and reviewed day evidence in one snapshot."""
    from .market_inspector import INDEX_SEGMENTS,calendar_rows
    from ..market_data.chart_sessions import reviewed_calendar_day
    from gb_backend.strategy.setup_context import MAX_CONTEXT_DAYS
    if (instrument not in INSTRUMENTS or source not in SOURCES or type(start) is not dt.date or type(end) is not dt.date
            or not 0<=(end-start).days<MAX_CONTEXT_DAYS or end>=dt.datetime.now(IST).date()):
        raise ValueError("invalid retained setup context archive scope")
    if pool is None or pool.service!="reader":raise ValueError("market reader required")
    segment=INDEX_SEGMENTS[instrument]
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        rows=_setup_rows(c,instrument,start,end,source=source)
        evidence=calendar_rows(c,start.isoformat(),end.isoformat())
        calendar={}
        for i in range((end-start).days+1):
            day=(start+dt.timedelta(days=i)).isoformat()
            calendar[day]=reviewed_calendar_day(evidence,segment,day)
    return dict(scope=dict(instrument=instrument,source=source,first=start.isoformat(),last=end.isoformat()),rows=rows,calendar=calendar)

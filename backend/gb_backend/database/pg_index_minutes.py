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

def apply_plan(pool,plan,expected,*,check=lambda:None):
    info=report(plan)
    if pool.service!="ingest" or info["sha256"]!=expected:raise ValueError("Invalid ingest scope or confirmation")
    if plan["source"] not in SOURCES or plan["instrument"] not in INSTRUMENTS or not 1<=len(plan["rows"])<=MAX_ROWS:
        raise ValueError("Invalid plan")
    a,b=dt.date.fromisoformat(plan["first"]),dt.date.fromisoformat(plan["last"])
    if not 0<=(b-a).days<30 or b>=dt.datetime.now(IST).date():raise ValueError("Invalid minute scope")
    lo,hi=(a-EPOCH).days*1440,((b-EPOCH).days+1)*1440
    if plan["source"]==UPSTOX_SOURCE:
        validate_spot_scope(plan["instrument"],plan["first"],plan["last"],plan.get("request"))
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
        if c.execute(text("SELECT 1 FROM gb_market.import_batches WHERE digest=:d"),{"d":expected}).scalar():
            return dict(info,state="already_imported")
        # Insert and verify typed evidence in bounded sets. Conflicts never overwrite.
        for i in range(0,len(plan["rows"]),500):
            check()
            batch=plan["rows"][i:i+500]
            params={"p":json.dumps(batch),"inst":plan["instrument"],"source":plan["source"]}
            c.execute(text("""INSERT INTO gb_market.index_minute_bars(instrument,source,minute,open,high,low,close,volume)
              SELECT :inst,:source,b.minute,b.open,b.high,b.low,b.close,b.volume
              FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS b(minute bigint,open numeric,high numeric,low numeric,close numeric,volume bigint)
              ON CONFLICT DO NOTHING"""),params)
            count=c.execute(text("""SELECT count(*) FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS b(
              minute bigint,open numeric,high numeric,low numeric,close numeric,volume bigint)
              JOIN gb_market.index_minute_bars d USING(minute)
              WHERE d.instrument=:inst AND d.source=:source AND
              (d.open,d.high,d.low,d.close)=(b.open,b.high,b.low,b.close)
              AND d.volume IS NOT DISTINCT FROM b.volume"""),params).scalar_one()
            if count!=len(batch):raise ValueError("Conflicting minute evidence; import rolled back")
        c.execute(text("""INSERT INTO gb_market.import_batches(digest,kind,instrument_count,observation_count)
                   VALUES(:d,'index_minute',1,:n)"""),{"d":expected,"n":len(plan["rows"])})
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
            AND scope->>'instrument'=:i AND scope->>'repair'='false' AND state IN ('imported','already_imported','source_empty')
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


def checked_archive_rows(rows,lo,hi):
    # Verify the reader projection before any chart, cycle or setup calculation.
    # Keep bigint counts as integers and preserve explicitly unavailable volume.
    result=[];previous=lo-1
    for row in rows:
        minute=row["minute"]
        if type(minute) is not int or not lo<=minute<hi or minute<=previous:
            raise ValueError("invalid archived minute identity")
        o,h,l,c=(price(row[k]) for k in ("open","high","low","close"))
        v=row["volume"]
        if not l<=min(o,c)<=max(o,c)<=h or (v is not None and (type(v) is not int or not 0<=v<2**63)):
            raise ValueError("invalid archived minute evidence")
        result.append(dict(minute=minute,open=o,high=h,low=l,close=c,volume=v))
        previous=minute
    return result


def research_minutes(pool, instrument, days, today):
    """Read one exact index key, anchoring the calendar window at the last stored session."""
    from gb_backend.ai.workspace_research import intraday_cycles, intraday_cycle_evidence
    from gb_backend.reliability.stress import replay
    from gb_backend.database.market_inspector import calendar_rows,INDEX_SEGMENTS
    if instrument not in INSTRUMENTS or type(days) is not int or days not in (5, 10, 20) or type(today) is not dt.date:
        raise ValueError('Select an index and a supported calendar window')
    if pool is None:
        from desk_auth import Denied
        raise Denied('market_service_unavailable')
    if pool.service!="reader":raise ValueError("reader service required")
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        end = c.execute(text("""SELECT max(minute) FROM gb_market.index_minute_bars
            WHERE instrument=:i AND source=:s AND minute<:cutoff"""),
            dict(i=instrument,s=SOURCE,cutoff=(today-EPOCH).days*1440)).scalar_one()
        rows = [];calendar={}
        if end is not None:
            cutoff=(today-EPOCH).days*1440
            if type(end) is not int or not 0<=end<cutoff:raise ValueError("invalid archive cutoff")
            rows = c.execute(text("""SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_bars
                WHERE instrument=:i AND source=:s AND minute BETWEEN :first AND :last
                ORDER BY minute LIMIT :cap"""), dict(i=instrument,s=SOURCE,
                first=(end//1440-days+1)*1440,last=end,cap=days*1440)).mappings().all()
            first_day=EPOCH+dt.timedelta(days=end//1440-days+1)
            last_day=EPOCH+dt.timedelta(days=end//1440)
            rows=checked_archive_rows(rows,(end//1440-days+1)*1440,end+1)
            if not rows or rows[-1]["minute"]!=end:raise ValueError("archive snapshot mismatch")
            raw_calendar=calendar_rows(c,first_day.isoformat(),last_day.isoformat())
            segment=INDEX_SEGMENTS[instrument]
            calendar={(seg,day):reviewed_calendar_day(raw_calendar,seg,day)
                      for seg,day in raw_calendar if seg==segment}
    def label(m):
        return f'{EPOCH+dt.timedelta(days=m//1440)} {m%1440//60:02}:{m%60:02}'
    session_count = len({r['minute']//1440 for r in rows})
    chart_minutes=[]
    for r in rows[-480:]:
        minute=r['minute'];day=(EPOCH+dt.timedelta(days=minute//1440)).isoformat()
        evidence=calendar.get((INDEX_SEGMENTS[instrument],day))
        span=next(((a,b) for a,b in evidence['spans'] if a<=minute%1440<b),None) if evidence else None
        midnight=(minute//1440)*1440*60000-19800000
        chart_minutes.append(dict(start_ms=minute*60000-19800000,**{
            k:str(r[k]) if r[k] is not None else None for k in ('open','high','low','close','volume')},
            calendar_known=evidence is not None,calendar_digest=evidence['evidence_digest'] if evidence else None,
            session_start_ms=midnight+span[0]*60000 if span else None,
            session_end_ms=midnight+span[1]*60000 if span else None))
    return dict(exchange='INDEX',symbol=instrument,source=SOURCE,timeframe='intraday',window=days,
                status='stored_history' if rows else 'no_history',live=False,execution_eligible=False,
                observations=len(rows),sessions=session_count,first=label(rows[0]['minute']) if rows else None,
                last=label(end) if end is not None else None,calendar_verified=False,provider_verified=False,
                buckets=intraday_cycles(rows),cycle_evidence=intraday_cycle_evidence(rows,calendar,INDEX_SEGMENTS[instrument]),
                chart_minutes=chart_minutes,stress_replay=replay(chart_minutes),bars=[dict(day=label(r['minute']), **{
                    k:str(r[k]) if r[k] is not None else None for k in ('open','high','low','close','volume')})
                    for r in rows[-120:]])

def setup_scan_minutes(pool,instrument,start,end):
    """Read only the exact stored instrument and closed date window; never fill gaps."""
    if instrument not in INSTRUMENTS or type(start) is not dt.date or type(end) is not dt.date or not 0<=(end-start).days<7:
        raise ValueError("invalid setup scan archive scope")
    if pool is None:
        from desk_auth import Denied
        raise Denied("market_service_unavailable")
    if pool.service!="reader":raise ValueError("reader service required")
    if end>=dt.datetime.now(IST).date():raise ValueError("setup scan requires completed dates")
    lo,hi=(start-EPOCH).days*1440,((end-EPOCH).days+1)*1440
    cap=((end-start).days+1)*375
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        rows=c.execute(text("""SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_bars
            WHERE instrument=:i AND source=:s AND minute>=:lo AND minute<:hi
            ORDER BY minute LIMIT :cap"""),dict(i=instrument,s=SOURCE,lo=lo,hi=hi,cap=cap+1)).mappings().all()
    if len(rows)>cap:raise ValueError("archive exceeds nominal minute bounds")
    rows=checked_archive_rows(rows,lo,hi)
    if any(not 555<=r["minute"]%1440<930 for r in rows):
        raise ValueError("invalid archived minute identity")
    return [dict(minute=r["minute"],**{k:str(r[k]) if r[k] is not None else None
                for k in ("open","high","low","close","volume")}) for r in rows]

"""Bounded offline SQLite -> PostgreSQL market importer and read-only data center.
Supports stored NSE catalog, Yahoo daily OHLCV and normalized financial facts. Import/read
routines do not access live quotes or fetching services. GB AI news is a separate explicit public read. Daily optional source fields retain adjusted-close provenance.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
import uuid
from contextlib import closing
from decimal import Decimal,ROUND_HALF_EVEN,localcontext
from pathlib import Path
from zoneinfo import ZoneInfo
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from desk_auth import Denied
from instrument_research import summarize,MAX_BARS
from research_risk import risk_metrics
from . import financial_facts
from gb_ai import parse_command, reply
from gb_ai_walkforward import MAX_HISTORY
from gb_ai_regime import MAX_REGIME_BARS
from gb_ai_journal import snapshot, evaluate
from gb_ai_scorecard import summarize_outcomes, LIMIT as SCORECARD_LIMIT
from gb_ai_validation import HORIZON

IST=ZoneInfo("Asia/Kolkata")
NAMESPACE=uuid.UUID("638c34b3-ec9a-4a9b-a9a1-65167b458c73")
MAX_CATALOG=10000
MAX_DAYS=366
MAX_ISINS=25
MAX_ROWS=MAX_DAYS*MAX_ISINS
def q(c,s,/,**p):return c.execute(text(s),p)
def isin_valid(s):
    if not isinstance(s,str) or not re.fullmatch(r"[A-Z0-9]{12}",s):raise ValueError("Invalid ISIN")
    return s
def iso_day(s):
    d=dt.date.fromisoformat(s)
    if d.isoformat()!=s:raise ValueError("Invalid ISO date")
    return d
def bounds(start,end):
    a,b=iso_day(start),iso_day(end)
    if not 0<=(b-a).days<MAX_DAYS or b>=dt.datetime.now(IST).date():raise ValueError("Choose at most 366 calendar days, ending before today IST")
    return a,b
def price(v):
    d=Decimal(str(v))
    if not d.is_finite() or not 0<d<Decimal("1000000000000"):raise ValueError("Invalid OHLC")
    d=d.quantize(Decimal("0.00000001"),rounding=ROUND_HALF_EVEN)
    if not d>0:raise ValueError("Price precision underflow")
    return d
def volume(v):
    if v is None:return None
    d=Decimal(str(v))
    if not d.is_finite() or d<0 or d>9223372036854775807 or d!=d.to_integral_value():raise ValueError("Invalid volume")
    return int(d)
def source_fields(adjusted,dividends,splits):
    def nonnegative(value):
        if value is None:return None
        d=Decimal(str(value))
        if not d.is_finite() or not 0<=d<Decimal("1000000000000"):
            raise ValueError("Invalid source action value")
        return format(d.quantize(Decimal("0.00000001"),rounding=ROUND_HALF_EVEN),"f")
    return dict(adjusted_close=str(price(adjusted)) if adjusted is not None else None,
                dividends=nonnegative(dividends),stock_splits=nonnegative(splits))

def stamp(v,day):
    t=dt.datetime.fromisoformat(v)
    if t.utcoffset() is None or t.astimezone(IST).date()<iso_day(day) or t>dt.datetime.now(dt.timezone.utc):
        raise ValueError("Invalid fetch timestamp")
    return t.astimezone(dt.timezone.utc).isoformat()
def instrument(isin,symbol):
    isin_valid(isin)
    if not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",symbol):raise ValueError("Invalid symbol")
    return {"instrument_id":str(uuid.uuid5(NAMESPACE,"NSE:"+isin)),"exchange":"NSE","canonical_key":isin,"symbol":symbol,"isin":isin}
def validate_daily_request(window,day):
    if not isinstance(window,dict) or window.get("interval")!="1d" or window.get("auto_adjust") is not False:
        raise ValueError("invalid daily request evidence")
    if set(window)=={"period","interval","auto_adjust"} and window["period"]=="max":return window
    if set(window)!={"start","end","interval","auto_adjust"} or not iso_day(window["start"])<=iso_day(day)<iso_day(window["end"]):
        raise ValueError("daily request window mismatch")
    return window


def daily_request_evidence(c,ids,first,last):
    """Exact stored acquisition request metadata; legacy or ambiguous evidence is unknown."""
    if not ids:return {}
    rows=q(c,"""SELECT e.instrument_id,e.trade_day,e.observed_at,e.request_window,r.source_digest
        FROM gb_market.sync_run_receipts r
        CROSS JOIN LATERAL jsonb_to_recordset(CASE WHEN r.scope->>'kind'='daily_request_evidence'
           THEN r.scope->'requests' ELSE '[]'::jsonb END) AS e(instrument_id uuid,trade_day date,observed_at timestamptz,request_window jsonb)
        WHERE r.dataset='daily' AND r.scope->>'kind'='daily_request_evidence'
          AND r.scope->>'first'<=:last AND r.scope->>'last'>=:first
          AND e.instrument_id=ANY(:ids) AND e.trade_day BETWEEN CAST(:first AS date) AND CAST(:last AS date)
          AND e.observed_at=(SELECT max(d.observed_at) FROM gb_market.daily_observations d
            WHERE d.instrument_id=e.instrument_id AND d.trade_day=e.trade_day AND d.provider='yahoo' AND d.observed_at<=now())
        ORDER BY r.finished_at,r.run_id""",ids=ids,first=first,last=last).mappings().all()
    result={}
    for r in rows:
        key=(str(r["instrument_id"]),r["trade_day"].isoformat(),r["observed_at"].astimezone(dt.timezone.utc).isoformat())
        value=dict(request_window=r["request_window"],source_digest=r["source_digest"])
        if key in result and (result[key] is None or result[key]["request_window"]!=value["request_window"]):result[key]=None
        else:result[key]=value
    return result


def write_daily_request_evidence(c,plan,source_digest):
    requests=[]
    for r in plan["observations"]:
        if "request_window" not in r:continue
        if r.get("price_basis")!="auto_adjust_false" or r["provider"]!="yahoo":raise ValueError("request basis mismatch")
        requests.append(dict(instrument_id=r["instrument_id"],trade_day=r["trade_day"],observed_at=r["observed_at"],
                             request_window=validate_daily_request(r["request_window"],r["trade_day"])))
    if not requests:return
    scope=dict(kind="daily_request_evidence",first=plan["start"],last=plan["end"],requests=requests)
    q(c,"""INSERT INTO gb_market.sync_run_receipts(run_id,sequence,dataset,scope,state,observations,source_digest,started_at,finished_at)
        VALUES(:run,0,'daily',CAST(:scope AS jsonb),'imported',:n,:digest,now(),now()) ON CONFLICT DO NOTHING""",
        run=uuid.uuid5(NAMESPACE,"daily-request:"+source_digest),scope=json.dumps(scope,sort_keys=True),n=len(requests),digest=source_digest)


def daily_observation(ins,day,o,h,l,cl,v,t,adjusted,dividends,splits,basis,request):
    raw=[Decimal(str(x)) for x in (o,h,l,cl)]
    if any(not x.is_finite() or x<=0 for x in raw) or not raw[2]<=min(raw[0],raw[3]) or not raw[1]>=max(raw[0],raw[3]):raise ValueError("Invalid OHLC")
    o,h,l,cl=map(price,(o,h,l,cl))
    item={"instrument_id":ins["instrument_id"],"trade_day":day,"provider":"yahoo","observed_at":stamp(t,day),"open":str(o),"high":str(h),"low":str(l),"close":str(cl),"volume":volume(v)}
    fields=source_fields(adjusted,dividends,splits)
    if any(v is not None for v in fields.values()):item["source_fields"]=fields
    if basis is not None:
        if basis!="auto_adjust_false":raise ValueError("invalid price basis")
        item["price_basis"]=basis
    if request is not None:
        if basis is None:raise ValueError("request evidence without price basis")
        item["request_window"]=validate_daily_request(json.loads(request),day)
    return item


def yahoo_acquisition_state(pool,isin,symbol,today):
    """Only durable central evidence advances the Yahoo watermark or repair queue."""
    identity=uuid.UUID(instrument(isin,symbol)["instrument_id"])
    with pool.transaction() as c:
        # Legacy candle imports and earlier ticker names cannot advance this
        # ticker's watermark. Re-establish max once for an unlinked archive.
        last,full=q(c,"""SELECT max(CAST(scope->>'last' AS date)),
            coalesce(bool_or(scope->'request'->>'period'='max'),false)
            FROM gb_market.sync_run_receipts
            WHERE dataset='daily' AND scope->>'kind'='yahoo_response' AND state='imported'
              AND scope->>'isin'=:isin AND scope->>'symbol'=:symbol
              AND scope->>'last'<:today AND observations>0""",
            isin=isin,symbol=symbol,today=today.isoformat()).one()
        repair=q(c,"""SELECT u.observed_day FROM gb_market.universe_observations u
            JOIN gb_market.reviewed_session_days s ON s.segment='NSE_EQ' AND s.trade_day=u.observed_day AND s.status='open'
            WHERE u.instrument_id=:i AND u.active AND u.symbol=:symbol AND u.observed_day<:today
            AND (u.listed_on IS NULL OR u.listed_on<=u.observed_day)
            AND NOT EXISTS(SELECT 1 FROM gb_market.daily_observations d WHERE d.instrument_id=u.instrument_id
                AND d.trade_day=u.observed_day AND d.provider='yahoo' AND d.observed_at<=now())
            AND NOT EXISTS(SELECT 1 FROM gb_market.sync_run_receipts r WHERE r.dataset='daily'
                AND r.scope->>'kind'='yahoo_acquisition' AND r.scope->>'isin'=:isin AND r.scope->>'symbol'=:symbol
                AND r.scope->>'repair_day'=u.observed_day::text AND r.finished_at>now()-interval '1 hour')
            ORDER BY u.observed_day LIMIT 1""",i=identity,isin=isin,symbol=symbol,today=today).scalar_one_or_none()
    return dict(last=last.isoformat() if last else None,full=bool(full),repair=repair.isoformat() if repair else None)


def yahoo_attempts(c,isins):
    if not isins:return {}
    rows=q(c,"""SELECT DISTINCT ON(scope->>'isin',scope->>'symbol') scope->>'isin' AS isin,
        scope->>'symbol' AS symbol,scope->'request' AS request,state,finished_at,observations,error_code
        FROM gb_market.sync_run_receipts WHERE dataset='daily' AND scope->>'kind'='yahoo_acquisition'
        AND scope->>'isin'=ANY(:ids) AND scope->>'repair_day' IS NULL
        ORDER BY scope->>'isin',scope->>'symbol',finished_at DESC,run_id DESC""",ids=list(isins)).mappings().all()
    return {(r["isin"],r["symbol"]):dict(state=r["state"],finished_at=r["finished_at"].isoformat(),
            request=r["request"],observations=r["observations"],error_code=r["error_code"]) for r in rows}


def yahoo_repair_attempts(c,isins,first,last):
    if not isins:return {}
    rows=q(c,"""SELECT DISTINCT ON(scope->>'isin',scope->>'symbol',scope->>'repair_day')
        scope->>'isin' AS isin,scope->>'symbol' AS symbol,scope->>'repair_day' AS day,
        state,finished_at,error_code FROM gb_market.sync_run_receipts
        WHERE dataset='daily' AND scope->>'kind'='yahoo_acquisition' AND scope->>'isin'=ANY(:ids)
          AND scope->>'repair_day' BETWEEN :first AND :last
        ORDER BY scope->>'isin',scope->>'symbol',scope->>'repair_day',finished_at DESC,run_id DESC""",
        ids=list(isins),first=first,last=last).mappings().all()
    return {(r["isin"],r["symbol"],r["day"]):dict(state=r["state"],finished_at=r["finished_at"].isoformat(),
            error_code=r["error_code"]) for r in rows}


def record_yahoo_attempt(pool,isin,symbol,request,repair_day,started,state,count,error=None):
    from .reference_store import write_receipt
    write_receipt(pool,dict(run_id=str(uuid.uuid4()),sequence=0,dataset="daily",
        scope=dict(kind="yahoo_acquisition",isin=isin,symbol=symbol,request=request,repair_day=repair_day),
        state=state,observations=count,source_digest=None,error_code=error,
        started_at=started.isoformat(),finished_at=max(started,dt.datetime.now(dt.timezone.utc)).isoformat()))


def publish_yahoo_rows(pool,isin,symbol,rows,request,check):
    """Reuse the immutable importer; each committed window is bounded to 366 days."""
    ins=instrument(isin,symbol)
    rows=sorted(rows,key=lambda r:r[1]);offset=0
    if not rows:
        raise ValueError("empty Yahoo response")
    if any(a[1]==b[1] for a,b in zip(rows,rows[1:])):
        raise ValueError("duplicate Yahoo provider day")
    if any(r[11]!=rows[0][11] for r in rows):
        raise ValueError("mixed Yahoo acquisition timestamps")
    prior_batches=[]
    while offset<len(rows):
        first=iso_day(rows[offset][1]);end=first+dt.timedelta(days=MAX_DAYS-1)
        stop=offset
        while stop<len(rows) and iso_day(rows[stop][1])<=end:stop+=1
        observations=[]
        for r in rows[offset:stop]:
            _,day,provider,o,h,l,cl,v,adjusted,dividends,splits,t=r
            if r[0]!=isin or provider!="yahoo":raise ValueError("daily source identity mismatch")
            observations.append(daily_observation(ins,day,o,h,l,cl,v,t,adjusted,dividends,splits,"auto_adjust_false",request))
        plan=dict(version=1,kind="daily",instruments=[ins],start=rows[offset][1],end=rows[stop-1][1],observations=observations)
        if stop==len(rows):
            plan["yahoo_response"]=dict(isin=isin,symbol=symbol,ticker=symbol+".NS",
                first=rows[0][1],last=rows[-1][1],rows=len(rows),observed_at=observations[-1]["observed_at"],
                request=json.loads(request),prior_batches=prior_batches.copy(),
                volume_unknown=sum(r[7] is None for r in rows),
                adjusted_close_unknown=sum(r[8] is None for r in rows))
        check()
        digest=report(plan)["sha256"]
        result=apply_plan(pool,plan,digest)
        if result["state"] not in ("imported","already_imported"):raise ValueError("daily import not committed")
        prior_batches.append(digest)
        offset=stop
        yield len(observations)


def read_plan(path,kind,isins=(),start=None,end=None):
    path=Path(path).expanduser()
    if path.is_symlink() or not path.is_file():raise ValueError("Missing or unsafe source")
    isins=sorted(set(isin_valid(s) for s in isins))
    if kind not in ("catalog","daily","financial"):raise ValueError("Unknown import kind")
    if kind in ("daily","financial"):
        if not 1<=len(isins)<=MAX_ISINS:raise ValueError("Select 1 to 25 ISINs")
        if kind=="financial":
            first,last=iso_day(start),iso_day(end)
            if not 0<=(last-first).days<MAX_DAYS or last>dt.datetime.now(IST).date():
                raise ValueError("Select at most 366 financial period days through today IST")
        else:
            bounds(start,end)
    elif isins or start or end:raise ValueError("Catalog takes no date or ISIN filter")
    result={"version":1,"kind":kind,"instruments":[],"observations":[]}
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as c:
        c.execute("PRAGMA query_only=ON");c.execute("BEGIN")
        if kind=="financial":
            facts=financial_facts.read_facts(c,isins,start,end)
            return dict(result,start=start,end=end,instruments=isins,observations=facts)
        if kind=="catalog":
            rows=c.execute("SELECT isin,symbol FROM universe WHERE active=1 ORDER BY isin LIMIT ?",(MAX_CATALOG+1,)).fetchall()
            if not 1<=len(rows)<=MAX_CATALOG:raise ValueError("Empty or oversized catalog")
        else:
            rows=c.execute("SELECT isin,symbol FROM universe WHERE isin IN ("+",".join("?" for _ in isins)+") ORDER BY isin",isins).fetchall()
            if [r[0] for r in rows]!=isins:raise ValueError("Missing catalog identity")
        result["instruments"]=[instrument(*r) for r in rows]
        if len({r["isin"] for r in result["instruments"]})!=len(rows):raise ValueError("Duplicate ISIN")
        if kind=="daily":
            result.update(start=start,end=end)
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for ins in result["instruments"]:
                basis_sql=",(SELECT basis FROM daily_price_basis p WHERE p.isin=d.isin AND p.day=d.day AND p.source=d.source AND p.fetched_at=d.fetched_at)" if "daily_price_basis" in tables else ",NULL"
                request_sql=",(SELECT request_json FROM daily_fetch_requests p WHERE p.isin=d.isin AND p.day=d.day AND p.source=d.source AND p.fetched_at=d.fetched_at)" if "daily_fetch_requests" in tables else ",NULL"
                rows=c.execute("""SELECT day,open,high,low,close,volume,fetched_at,adjusted_close,dividend,split"""+basis_sql+request_sql+""" FROM daily_bars d
                  WHERE isin=? AND source='yahoo' AND day>=? AND day<=? ORDER BY day LIMIT ?""",
                  (ins["isin"],start,end,MAX_DAYS+1)).fetchall()
                if len(rows)>MAX_DAYS:raise ValueError("Too many bars")
                seen=set()
                for day,o,h,l,cl,v,t,adjusted,dividends,splits,basis,request in rows:
                    d=iso_day(day)
                    if day in seen or not iso_day(start)<=d<=iso_day(end):raise ValueError("Invalid or duplicate day")
                    seen.add(day)
                    result["observations"].append(daily_observation(ins,day,o,h,l,cl,v,t,adjusted,dividends,splits,basis,request))
    return result
def report(plan):
    raw=json.dumps(plan,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    financial=plan["kind"]=="financial"
    return {"sha256":hashlib.sha256(raw).hexdigest(),"kind":plan["kind"],"instruments":len(plan["instruments"]),
        "observations":len(plan["observations"]),"instruments_with_history":len({r["isin" if financial else "instrument_id"] for r in plan["observations"]}),
        "start":plan.get("start"),"end":plan.get("end"),"source":"normalized Yahoo/NSE financial archives" if financial else "stored SQLite NSE catalog / Yahoo OHLCV","live":False}

def _verify_financial_import_scope(plan):
    error="Invalid financial import scope"
    keys={"version","kind","instruments","start","end","observations"}
    if set(plan)!=keys or type(plan["version"]) is not int or plan["version"]!=1:
        raise ValueError(error)
    instruments,observations=plan["instruments"],plan["observations"]
    if (not isinstance(instruments,list) or not 1<=len(instruments)<=MAX_ISINS
            or not isinstance(observations,list) or not 1<=len(observations)<=financial_facts.MAX_FACTS):
        raise ValueError(error)
    try:
        selected={isin_valid(i) for i in instruments}
        start,end=iso_day(plan["start"]),iso_day(plan["end"])
        if len(selected)!=len(instruments) or not 0<=(end-start).days<MAX_DAYS or end>dt.datetime.now(IST).date():
            raise ValueError(error)
        for row in observations:
            if (not isinstance(row,dict) or row.get("isin") not in selected
                    or not start<=iso_day(row.get("period"))<=end):
                raise ValueError(error)
    except (TypeError,ValueError) as exc:
        raise ValueError(error) from exc


def apply_plan(pool,plan,expected):
    if plan.get("kind")=="financial":_verify_financial_import_scope(plan)
    r=report(plan)
    if expected!=r["sha256"]:raise ValueError("Plan changed or confirmation mismatch")
    if pool.service!="ingest":raise ValueError("Ingest pool required")
    if plan["kind"]=="daily" and not r["observations"]:raise ValueError("No observations; nothing imported")
    with pool.transaction() as c:
        q(c,"SELECT pg_advisory_xact_lock(573418684)")
        if q(c,"SELECT 1 FROM gb_market.import_batches WHERE digest=:d",d=expected).scalar():
            return dict(r,state="already_imported")
        if plan["kind"]=="financial":
            financial_facts.insert_facts(c,plan["observations"])
        else:
            _insert_market_observations(c,plan)
            if plan["kind"]=="daily":write_daily_request_evidence(c,plan,expected)
        q(c,"INSERT INTO gb_market.import_batches(digest,kind,instrument_count,observation_count) VALUES(:d,:k,:i,:n)",d=expected,k=plan["kind"],i=r["instruments"],n=r["observations"])
        if "yahoo_response" in plan:
            response=plan["yahoo_response"]
            # Commit the response and its final page atomically. A stopped
            # publisher can leave earlier pages, never a completed response.
            scope=dict(response,kind="yahoo_response",batch_digests=[*response["prior_batches"],expected])
            del scope["prior_batches"]
            q(c,"""INSERT INTO gb_market.sync_run_receipts
                (run_id,sequence,dataset,scope,state,observations,source_digest,started_at,finished_at)
                VALUES(:id,0,'daily',CAST(:scope AS jsonb),'imported',:n,:digest,:started,clock_timestamp())""",
                id=uuid.uuid5(NAMESPACE,"yahoo-response:"+expected),scope=json.dumps(scope),
                n=response["rows"],digest=expected,started=dt.datetime.fromisoformat(response["observed_at"]))
    return dict(r,state="imported")

def _insert_market_observations(c,plan):
    # Set-based batches, not a query per candle. Existing IDs and observed
    # versions must match exactly; conflicting source data aborts the whole batch.
    instruments=[{**x,"instrument_id":uuid.UUID(x["instrument_id"])} for x in plan["instruments"]]
    c.execute(text("""INSERT INTO gb_market.instruments(instrument_id,exchange,canonical_key,symbol,isin)
      VALUES(:instrument_id,:exchange,:canonical_key,:symbol,:isin) ON CONFLICT DO NOTHING"""),instruments)
    actual=q(c,"SELECT instrument_id,exchange,canonical_key,symbol,isin FROM gb_market.instruments WHERE instrument_id=ANY(:ids)",ids=[x["instrument_id"] for x in instruments]).mappings().all()
    # Symbol is an observed label, not part of stable exchange+ISIN identity.
    # The separately imported universe snapshots retain actual symbol changes.
    if {tuple(x[k] for k in ("instrument_id","exchange","canonical_key","isin")) for x in actual}!={tuple(x[k] for k in ("instrument_id","exchange","canonical_key","isin")) for x in instruments}:
        raise ValueError("Instrument identity changed; manual reconciliation required")
    keys=("instrument_id","trade_day","provider","observed_at","open","high","low","close","volume")
    for i in range(0,len(plan["observations"]),500):
        batch=[]
        for row in plan["observations"][i:i+500]:
            x={k:row[k] for k in keys};x["instrument_id"]=uuid.UUID(x["instrument_id"]);x["trade_day"]=iso_day(x["trade_day"]);x["observed_at"]=dt.datetime.fromisoformat(x["observed_at"])
            for k in ("open","high","low","close"):x[k]=Decimal(x[k])
            batch.append(x)
        c.execute(text("""INSERT INTO gb_market.daily_observations(instrument_id,trade_day,provider,observed_at,open,high,low,close,volume)
          VALUES(:instrument_id,:trade_day,:provider,:observed_at,:open,:high,:low,:close,:volume) ON CONFLICT DO NOTHING"""),batch)
        # Re-read exact keys in a single bounded join. Numeric and timestamps
        # are compared as typed values, not string formatting.
        payload=json.dumps([{k:str(x[k]) if k not in ("volume",) else x[k] for k in keys} for x in batch])
        count=q(c,"""SELECT count(*) FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS b(
            instrument_id uuid,trade_day date,provider text,observed_at timestamptz,open numeric,high numeric,low numeric,close numeric,volume bigint)
          JOIN gb_market.daily_observations d USING(instrument_id,trade_day,provider,observed_at)
          WHERE (d.open,d.high,d.low,d.close)=(b.open,b.high,b.low,b.close) AND d.volume IS NOT DISTINCT FROM b.volume""",p=payload).scalar_one()
        if count!=len(batch):raise ValueError("Observation conflict; batch rolled back")
        # Supplement legacy exact rows only where source actually supplied
        # additional fields. Never overwrite an already retained revision.
        extras=[]
        for original,x in zip(plan["observations"][i:i+500],batch):
            if "source_fields" not in original:continue
            fields=original["source_fields"]
            if not isinstance(fields,dict) or set(fields)!={"adjusted_close","dividends","stock_splits"}:
                raise ValueError("Invalid daily source fields")
            normal=source_fields(fields["adjusted_close"],fields["dividends"],fields["stock_splits"])
            if normal!=fields or not any(v is not None for v in fields.values()):
                raise ValueError("Invalid daily source evidence")
            extras.append({**{k:str(x[k]) for k in ("instrument_id","trade_day","provider","observed_at")},**fields})
        if extras:
            records="""FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS b(
              instrument_id uuid,trade_day date,provider text,observed_at timestamptz,
              adjusted_close numeric,dividends numeric,stock_splits numeric)"""
            params={"p":json.dumps(extras)}
            c.execute(text("""INSERT INTO gb_market.daily_source_fields(instrument_id,trade_day,provider,observed_at,
              adjusted_close,dividends,stock_splits) SELECT b.* """+records+" ON CONFLICT DO NOTHING"),params)
            matched=c.execute(text("SELECT count(*) "+records+"""
              JOIN gb_market.daily_source_fields d USING(instrument_id,trade_day,provider,observed_at)
              WHERE (d.adjusted_close,d.dividends,d.stock_splits)
                IS NOT DISTINCT FROM (b.adjusted_close,b.dividends,b.stock_splits)"""),params).scalar_one()
            if matched!=len(extras):raise ValueError("Daily source field conflict; batch rolled back")
        basis_rows=[]
        for original,x in zip(plan["observations"][i:i+500],batch):
            if "price_basis" not in original:continue
            if original["price_basis"]!="auto_adjust_false" or x["provider"]!="yahoo":raise ValueError("Invalid price basis evidence")
            basis_rows.append({**{k:str(x[k]) for k in ("instrument_id","trade_day","provider","observed_at")},"basis":original["price_basis"]})
        if basis_rows:
            records="""FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS b(instrument_id uuid,trade_day date,provider text,observed_at timestamptz,basis text)"""
            params={"p":json.dumps(basis_rows)}
            c.execute(text("INSERT INTO gb_market.daily_price_basis(instrument_id,trade_day,provider,observed_at,basis) SELECT b.* "+records+" ON CONFLICT DO NOTHING"),params)
            matched=c.execute(text("SELECT count(*) "+records+" JOIN gb_market.daily_price_basis d USING(instrument_id,trade_day,provider,observed_at) WHERE d.basis=b.basis"),params).scalar_one()
            if matched!=len(basis_rows):raise ValueError("Daily price basis conflict; batch rolled back")


def _instrument_catalog(c,asof,include_delisted=False):
    """Read complete-snapshot intervals; legacy history pages are not absence proof."""
    from .reference_plans import _universe_number
    rows=q(c,"""SELECT i.instrument_id,i.isin,i.exchange,sh.symbol,
           li.listed_from,li.absent_from,li.evidence_digest_from,li.evidence_digest_to,
           sh.valid_from AS symbol_valid_from,sh.valid_to AS symbol_valid_to,sh.source_digest AS symbol_source_digest,
           u.name,u.observed_day,u.batch_digest AS observation_digest,
           m.series,m.paid_up_value,m.market_lot,m.face_value,m.listing_date,
           m.observed_at AS metadata_observed_at,m.source_digest AS metadata_source_digest,
           latest.raw_digest AS snapshot_digest,latest.source_digest AS snapshot_batch_digest
        FROM gb_market.instruments i
        CROSS JOIN (SELECT source_digest,scope->>'raw_digest' AS raw_digest,CAST(scope->>'snapshot_day' AS date) AS snapshot_day FROM gb_market.sync_run_receipts
          WHERE dataset='universe' AND state='imported' AND scope->>'kind'='nse_universe_snapshot'
            AND scope->>'snapshot_day'<=:day_text ORDER BY scope->>'snapshot_day' DESC LIMIT 1) latest
        JOIN LATERAL (SELECT * FROM gb_market.instrument_listing_intervals l
          WHERE l.instrument_id=i.instrument_id AND l.listed_from<=:day ORDER BY l.listed_from DESC LIMIT 1) li ON true
        JOIN LATERAL (SELECT * FROM gb_market.instrument_symbol_history h
          WHERE h.instrument_id=i.instrument_id AND h.valid_from<=:day ORDER BY h.valid_from DESC LIMIT 1) sh ON true
        LEFT JOIN LATERAL (SELECT o.name,o.observed_day,o.batch_digest FROM gb_market.universe_observations o
          WHERE o.instrument_id=i.instrument_id AND o.observed_day<=latest.snapshot_day
          ORDER BY o.observed_day DESC LIMIT 1) u ON true
        LEFT JOIN LATERAL (SELECT * FROM gb_market.instrument_exchange_metadata m0
          WHERE m0.instrument_id=i.instrument_id AND m0.observed_at<:cutoff ORDER BY m0.observed_at DESC LIMIT 1) m ON true
        WHERE i.exchange='NSE' AND (:include OR li.absent_from IS NULL OR li.absent_from>:day)
        ORDER BY i.isin""",day=asof,day_text=asof.isoformat(),
        cutoff=dt.datetime.combine(asof+dt.timedelta(days=1),dt.time.min,IST),include=include_delisted).mappings().all()
    result=[]
    for raw in rows:
        r=dict(raw);r["instrument_id"]=str(r["instrument_id"])
        r["active"]=r["absent_from"] is None or r["absent_from"]>asof
        r["listing_state"]="listed" if r["active"] else "inactive_snapshot"
        # Do not reveal future changes in a historical catalog query.
        if r["active"]:r["absent_from"]=r["evidence_digest_to"]=None
        if r["symbol_valid_to"] is not None and r["symbol_valid_to"]>asof:r["symbol_valid_to"]=None
        r["segment"]="NSE_EQ"
        r["listed_on"]=r.pop("listing_date")
        for key in ("paid_up_value","face_value"):r[key]=_universe_number(r[key])
        for key in ("listed_from","absent_from","symbol_valid_from","symbol_valid_to","observed_day","listed_on","metadata_observed_at"):
            if r[key] is not None:r[key]=r[key].isoformat()
        result.append(r)
    return result


def instrument_catalog(pool,as_of_date,include_delisted=False):
    """Point-in-time NSE catalog from reviewed complete snapshot evidence only.

    Interval dates are observation dates, not claimed legal delisting dates.
    Prior to the first complete snapshot there is no verified universe.
    """
    day=iso_day(as_of_date)
    if type(include_delisted) is not bool or day>dt.datetime.now(IST).date():
        raise ValueError("invalid catalog date or inclusion flag")
    with pool.transaction() as c:
        return _instrument_catalog(c,day,include_delisted)


def instrument_history(pool,instrument_id,*,daily_after=None,daily_limit=MAX_ROWS):
    """Exact symbol, listing, metadata and immutable daily revisions by stable ID.

    Delisting does not remove observations. Large histories are keyset-paged
    explicitly, never silently truncated. Legacy membership evidence is
    returned separately rather than promoted into complete listing intervals.
    """
    from .reference_plans import _universe_number
    try:identity=uuid.UUID(str(instrument_id))
    except (ValueError,TypeError,AttributeError) as exc:raise ValueError("invalid instrument id") from exc
    if type(daily_limit) is not int or not 1<=daily_limit<=MAX_ROWS:raise ValueError("invalid daily history limit")
    params=dict(i=identity,n=daily_limit+1)
    predicate=""
    if daily_after is not None:
        if not isinstance(daily_after,(tuple,list)) or len(daily_after)!=3 or not isinstance(daily_after[1],str):
            raise ValueError("invalid daily history cursor")
        seen=dt.datetime.fromisoformat(daily_after[2])
        if seen.utcoffset() is None:raise ValueError("invalid daily history timestamp")
        params.update(day=iso_day(daily_after[0]),provider=daily_after[1],seen=seen)
        predicate=" AND (trade_day,provider,observed_at)>(:day,:provider,:seen)"
    def serialize(rows):
        return [{k:(str(v) if isinstance(v,(Decimal,uuid.UUID)) else v.isoformat() if isinstance(v,(dt.date,dt.datetime)) else v)
                 for k,v in dict(r).items()} for r in rows]
    with pool.transaction() as c:
        ins=q(c,"SELECT instrument_id,exchange,canonical_key,isin FROM gb_market.instruments WHERE instrument_id=:i",i=identity).mappings().first()
        if ins is None:raise ValueError("unknown instrument id")
        history=dict(instrument=serialize([ins])[0])
        for key,table,order in (("symbol_history","instrument_symbol_history","valid_from,symbol"),
            ("listing_intervals","instrument_listing_intervals","listed_from"),
            ("exchange_metadata","instrument_exchange_metadata","observed_at"),
            ("universe_observations","universe_observations","observed_day")):
            history[key]=serialize(q(c,"SELECT * FROM gb_market."+table+" WHERE instrument_id=:i ORDER BY "+order,i=identity).mappings().all())
        for row in history["exchange_metadata"]:
            for key in ("paid_up_value","face_value"):row[key]=_universe_number(row[key])
        daily=serialize(q(c,"""SELECT d.*,coalesce(b.basis,'unknown') AS price_basis,
            f.adjusted_close,f.dividends,f.stock_splits FROM gb_market.daily_observations d
            LEFT JOIN gb_market.daily_price_basis b USING(instrument_id,trade_day,provider,observed_at)
            LEFT JOIN gb_market.daily_source_fields f USING(instrument_id,trade_day,provider,observed_at)
            WHERE instrument_id=:i"""+predicate+
            " ORDER BY trade_day,provider,observed_at LIMIT :n",**params).mappings().all())
        history["daily_observations"]=daily[:daily_limit]
        history["daily_next"]=[daily[daily_limit-1][k] for k in ("trade_day","provider","observed_at")] if len(daily)>daily_limit else None
        return history


def yahoo_history_coverage(c, today):
    """Count current snapshot members even when they have no linked Yahoo response."""
    from .reference_store import _latest_snapshot
    snapshot=_latest_snapshot(c)
    if snapshot is None:
        return dict(state="universe_unknown",instruments=None,counts={},snapshot_day=None)
    day=snapshot["scope"]["snapshot_day"]
    rows=q(c,"""WITH responses AS (
            SELECT scope->>'isin' AS isin,scope->>'symbol' AS symbol,
                bool_or(scope->'request'->>'period'='max') AS has_max,
                max(started_at) FILTER (WHERE scope->'request'->>'period'='max') AS max_acquired
            FROM gb_market.sync_run_receipts WHERE dataset='daily' AND state='imported'
                AND scope->>'kind'='yahoo_response' AND observations>0
            GROUP BY 1,2
        ), attempts AS (
            SELECT DISTINCT ON(scope->>'isin',scope->>'symbol') scope->>'isin' AS isin,
                scope->>'symbol' AS symbol,state,started_at,finished_at
            FROM gb_market.sync_run_receipts WHERE dataset='daily' AND scope->>'kind'='yahoo_acquisition'
                AND scope->>'repair_day' IS NULL
            ORDER BY scope->>'isin',scope->>'symbol',started_at DESC,finished_at DESC,run_id DESC
        )
        SELECT i.isin,h.symbol,r.has_max,r.max_acquired,a.state,a.started_at,a.finished_at
        FROM gb_market.instrument_listing_intervals l
        JOIN gb_market.instruments i USING(instrument_id)
        JOIN gb_market.instrument_symbol_history h USING(instrument_id)
        LEFT JOIN responses r ON r.isin=i.isin AND r.symbol=h.symbol
        LEFT JOIN attempts a ON a.isin=i.isin AND a.symbol=h.symbol
        WHERE l.listed_from<=:day AND (l.absent_from IS NULL OR l.absent_from>:day)
          AND h.valid_from<=:day AND (h.valid_to IS NULL OR h.valid_to>:day)
        ORDER BY i.isin""",day=iso_day(day)).mappings()
    counts=dict.fromkeys(("missing_max","stale_acquisition","failed","source_empty","paused",
                          "low_storage","source_unavailable","max_archived"),0)
    with_max=0
    for r in rows:
        with_max+=bool(r["has_max"])
        state=r["state"]
        # Keep baseline coverage independent of the last non-repair attempt.
        if state in ("failed","source_empty","paused","low_storage","source_unavailable") and (
                r["max_acquired"] is None or r["finished_at"]>=r["max_acquired"]):
            counts[state]+=1
        elif not r["has_max"]:
            counts["missing_max"]+=1
        else:
            latest=r["max_acquired"]
            if state=="imported":
                latest=max(latest,r["started_at"])
            counts["stale_acquisition" if latest.astimezone(IST).date()<today else "max_archived"]+=1
    total=sum(counts.values())
    return dict(state="max_responses_archived" if total and counts["max_archived"]==total else "partial",
                snapshot_day=day,snapshot_digest=snapshot["source_digest"],acquisition_day=today.isoformat(),
                instruments=total,with_max_response=with_max,counts=counts,
                scope="Symbols in the indicated NSE snapshot. Stale means no successful refresh today IST. "
                      "Max covers returned Yahoo rows; exchange-session completeness is unverified.")


def coverage(pool):
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        total=q(c,"SELECT count(*) FROM gb_market.instruments").scalar_one()
        row=q(c,"""SELECT count(*) AS observations,count(DISTINCT instrument_id) AS covered,
            min(trade_day) AS first_day,max(trade_day) AS last_day,max(observed_at) AS latest_fetch
            FROM gb_market.daily_observations WHERE provider='yahoo'""").mappings().one()
        last=q(c,"SELECT count(DISTINCT instrument_id) FROM gb_market.daily_observations WHERE provider='yahoo' AND trade_day=:d",d=row["last_day"]).scalar_one() if row["last_day"] else 0
        basis=q(c,"SELECT count(*) FROM gb_market.daily_price_basis").scalar_one()
        batches=q(c,"SELECT kind,instrument_count,observation_count,created_at FROM gb_market.import_batches ORDER BY created_at DESC LIMIT 10").mappings().all()
        return {"yahoo_history_coverage":yahoo_history_coverage(c,dt.datetime.now(IST).date()),
            "registered_instruments":total,"history_instruments":row["covered"],"observations":row["observations"],"explicit_price_basis_observations":basis,
            "first_day":str(row["first_day"]) if row["first_day"] else None,"last_day":str(row["last_day"]) if row["last_day"] else None,
            "latest_fetch":row["latest_fetch"].isoformat() if row["latest_fetch"] else None,"instruments_on_last_day":last,
            "batches":[{**dict(b),"created_at":b["created_at"].isoformat()} for b in batches],"live":False,
            "note":"Stored Yahoo observations; registered catalog is not a current exchange universe. Multiple revisions count separately; not session completeness."}


def archive_dates(pool, *, today=None):
    """Owner-facing dates from committed observations, not visits or receipts."""
    from sqlalchemy.exc import DBAPIError
    from time import monotonic

    if pool.service != "reader":
        raise ValueError("reader service required")
    today = today or dt.datetime.now(IST).date()
    first = today - dt.timedelta(days=30)
    epoch = dt.date(1970, 1, 1)
    bounds = dict(first=first, today=today, lo=(first-epoch).days*1440,
                  hi=((today-epoch).days+1)*1440)
    spot = """SELECT DATE '1970-01-01' + CAST(minute/1440 AS integer)
              FROM gb_market.index_minute_bars
              WHERE instrument=:instrument AND source IN ('upstox_spot','legacy_gb_spot')
              AND minute>=:lo AND minute<:hi ORDER BY minute DESC LIMIT 1"""
    derivative = """WITH candidates AS MATERIALIZED (
        SELECT series_id FROM gb_market.derivative_series WHERE archive=:archive
        AND identity_kind=:identity ORDER BY series_id LIMIT 2049
      ), latest AS (
        SELECT recent.trade_day FROM candidates s
        CROSS JOIN LATERAL (
          SELECT d.trade_day FROM gb_market.derivative_observations d
          WHERE d.series_id=s.series_id AND d.trade_day BETWEEN :first AND :today
          ORDER BY d.trade_day DESC LIMIT 1
        ) recent
      ) SELECT CASE WHEN (SELECT count(*) FROM candidates)>2048 THEN NULL ELSE
        (SELECT max(trade_day) FROM latest) END,
        (SELECT count(*) FROM candidates)>2048"""
    minute = """SELECT o.trade_day FROM gb_market.minute_observations o
        JOIN gb_market.minute_instrument_terms t USING(instrument_id)
        WHERE o.trade_day BETWEEN :first AND :today
          AND o.finality='provider_final' AND t.kind=:kind
        ORDER BY o.trade_day DESC LIMIT 1"""
    daily = """SELECT d.trade_day FROM gb_market.daily_observations d
        JOIN gb_market.instruments i USING(instrument_id)
        WHERE d.trade_day BETWEEN :first AND :today AND i.isin IS NOT NULL
          AND i.exchange IN ('NSE','BSE') ORDER BY d.trade_day DESC LIMIT 1"""
    tasks = [(f"spot_{i.lower()}", spot, {"instrument":i}, False)
             for i in ("BN","N50","FIN","SEN")]
    tasks.extend([
        ("options", derivative, dict(archive="upstox_option",identity="expired_option"), True),
        ("futures_exact", minute, {"kind":"future"}, False),
        ("futures_proxy", derivative, dict(archive="upstox_future_proxy",identity="continuous_future_proxy"), True),
        ("stock_daily", daily, {}, False),
        ("stock_minute", minute, {"kind":"equity"}, False),
    ])
    deadline = monotonic()+2.7
    items = []
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        for offset, (key, sql, params, capped) in enumerate(tasks):
            left = int((deadline-monotonic())*1000)
            if left <= 0:
                items.append(dict(key=key,state="timeout",last_day=None))
                continue
            state, day = "not_observed_in_window", None
            try:
                with c.begin_nested():
                    # A cancelled lookup rolls back its savepoint so later
                    # datasets can still return evidence within the budget.
                    timeout = min(left, 400)
                    if capped:
                        # Indexed per-series probes need a little cold-read room.
                        # Reserve time for subsequent lanes before raising the cap.
                        reserve = 125*(len(tasks)-offset-1)
                        timeout = min(left, 1050, max(timeout, left-reserve))
                    c.exec_driver_sql(f"SET LOCAL statement_timeout = {timeout}")
                    result = q(c,sql,**bounds,**params)
                    day, exceeded = result.one() if capped else (result.scalar_one_or_none(),False)
                    if exceeded:
                        state = "unavailable"
                    elif day is not None:
                        state = "observed"
            except DBAPIError as err:
                state = "timeout" if getattr(err.orig,"sqlstate",None)=="57014" else "unavailable"
            items.append(dict(key=key,state=state,last_day=day.isoformat() if day else None))
    return dict(items=items,first_day=first.isoformat(),last_checked_day=today.isoformat(),
                coverage_verified=False,live=False,execution_eligible=False)


def public_journal(row):
    p=row["payload"]
    return dict(entry_id=str(row["entry_id"]),symbol=row["symbol"],exchange=row["exchange"],
                instrument_id=str(row["instrument_id"]),isin=p["instrument"]["isin"],
                recorded_day=row["recorded_day"].isoformat(),created_at=row["created_at"].isoformat(),
                evidence_digest=row["evidence_digest"],rule=p["rule"],
                source=p["source"],evidence_count=len(p["evidence"]),
                horizon_observations=p["horizon_observations"],execution_eligible=False)


def value_manual_holdings(pool, rows, truncated=False):
    """Bounded illustration from exact catalog matches and completed stored closes.
    No broker identity/position confirmation, live quote or realized P&L.
    """
    source="stored_yahoo_daily"
    with localcontext() as ctx:
        ctx.prec=64
        items=[]
        total_cost=Decimal(0)
        for r in rows:
            cost=Decimal(r["quantity"])*Decimal(r["average_price"])
            total_cost+=cost
            items.append(dict(id=str(r["id"]),cost=format(cost,"f"),state="market_unavailable",
                day=None,close=None,market_value=None,unrealized_difference=None,isin=None))
        result=dict(source=source,live=False,broker_verified=False,execution_eligible=False,
                    items=items,covered=0,total=len(rows),truncated=truncated,
                    invested_cost=None if truncated else format(total_cost,"f"),
                    market_value=None,unrealized_difference=None,as_of=None)
        if not rows:return dict(result,state="empty")
        if pool is None:return dict(result,state="market_unavailable")
        inputs=json.dumps([dict(id=str(r["id"]),symbol=r["symbol"],exchange=r["exchange"]) for r in rows])
        try:
            with pool.transaction() as c:
                prices=q(c,"""SELECT h.id,m.matches,m.isin,o.trade_day,o.close
                  FROM jsonb_to_recordset(CAST(:p AS jsonb)) AS h(id uuid,symbol text,exchange text)
                  LEFT JOIN LATERAL (
                    SELECT count(*) AS matches,min(x.instrument_id::text)::uuid AS instrument_id,min(x.isin) AS isin
                    FROM (SELECT instrument_id,isin FROM gb_market.instruments
                          WHERE exchange=h.exchange AND symbol=h.symbol LIMIT 2) x
                  ) m ON true
                  LEFT JOIN LATERAL (
                    SELECT trade_day,close FROM gb_market.daily_observations
                    WHERE m.matches=1 AND m.isin IS NOT NULL AND instrument_id=m.instrument_id
                      AND provider='yahoo' AND trade_day<:today AND observed_at<=now()
                    ORDER BY trade_day DESC,observed_at DESC LIMIT 1
                  ) o ON true""",p=inputs,today=dt.datetime.now(IST).date()).mappings().all()
        except SQLAlchemyError:
            return dict(result,state="market_unavailable")
        by_id={str(r["id"]):r for r in prices}
        days=set();value=Decimal(0)
        for item,r in zip(items,rows):
            p=by_id.get(item["id"])
            if p is None or p["matches"]!=1 or p["isin"] is None:
                item["state"]="ambiguous_catalog" if p is not None and p["matches"]>1 else "catalog_unavailable"
                continue
            item["isin"]=p["isin"]
            if p["close"] is None:
                item["state"]="no_history"
                continue
            close=p["close"];v=Decimal(r["quantity"])*close;value+=v
            day=p["trade_day"].isoformat();days.add(day)
            item.update(state="stored_close",day=day,close=format(close,"f"),market_value=format(v,"f"),
                        unrealized_difference=format(v-Decimal(item["cost"]),"f"))
            result["covered"]+=1
        complete=result["covered"]==len(rows) and len(days)==1 and not truncated
        if complete:
            result.update(state="same_day_stored_close",market_value=format(value,"f"),
                          unrealized_difference=format(value-total_cost,"f"),as_of=next(iter(days)))
        else:result["state"]="partial_or_mixed_dates"
        return result


class MarketMixin:
    def manual_holding_valuation(self,rows,truncated):
        return value_manual_holdings(self.market_reader,rows,truncated)

    def record_gb_analysis(self,token,body):
        # Only a server-calculated read-only snapshot; never accepts a client verdict/date.
        research=self.instrument_research(token,body)
        payload,digest=snapshot(research)
        instrument_id=uuid.UUID(research["instrument"]["id"])
        with self.workspace(token) as (c,owner):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="gb-ai-journal:"+str(owner))
            day=q(c,"SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date").scalar_one()
            existing=q(c,"""SELECT * FROM gb_private.gb_ai_journal
                WHERE owner_id=:u AND instrument_id=:i AND recorded_day=:d""",
                u=owner,i=instrument_id,d=day).mappings().first()
            if existing:
                return dict(public_journal(existing),already_recorded=True)
            if q(c,"SELECT count(*) FROM gb_private.gb_ai_journal WHERE owner_id=:u",u=owner).scalar_one()>=1000:
                raise Denied("journal_limit")
            row=q(c,"""INSERT INTO gb_private.gb_ai_journal(owner_id,entry_id,instrument_id,symbol,exchange,
                recorded_day,evidence_digest,payload) VALUES(:u,:id,:i,:s,:e,:d,:h,CAST(:p AS jsonb)) RETURNING *""",
                u=owner,id=uuid.uuid4(),i=instrument_id,s=research["symbol"],e=research["exchange"],d=day,h=digest,
                p=json.dumps(payload)).mappings().one()
            return dict(public_journal(row),already_recorded=False)

    def gb_analysis_journal(self,token):
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT * FROM gb_private.gb_ai_journal WHERE owner_id=:u
                ORDER BY created_at DESC,entry_id LIMIT 101""",u=owner).mappings().all()
            return dict(items=[public_journal(r) for r in rows[:100]],truncated=len(rows)>100,execution_eligible=False)

    def gb_analysis_scorecard(self,token):
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT * FROM gb_private.gb_ai_journal WHERE owner_id=:u
                ORDER BY created_at DESC,entry_id LIMIT :n""",u=owner,n=SCORECARD_LIMIT+1).mappings().all()
            truncated=len(rows)>SCORECARD_LIMIT
            rows=rows[:SCORECARD_LIMIT]
            outcomes=[]
            if rows:
                if self.market_reader is None:raise Denied("market_service_unavailable")
                inputs=json.dumps([dict(entry_id=str(r["entry_id"]),instrument_id=str(r["instrument_id"]),
                                        recorded_day=r["recorded_day"].isoformat()) for r in rows])
                # Single bounded market query; same read snapshot for all selected entries.
                with self.market_reader.transaction() as mc:
                    observations=q(mc,"""SELECT j.entry_id,o.trade_day,o.open,o.high,o.low,o.close
                        FROM jsonb_to_recordset(CAST(:inputs AS jsonb))
                            AS j(entry_id uuid,instrument_id uuid,recorded_day date)
                        CROSS JOIN LATERAL (
                            SELECT DISTINCT ON (trade_day) trade_day,observed_at,open,high,low,close
                            FROM gb_market.daily_observations WHERE instrument_id=j.instrument_id
                            AND provider='yahoo' AND trade_day>j.recorded_day AND trade_day<:today
                            AND observed_at<=now()
                            ORDER BY trade_day ASC,observed_at DESC LIMIT :n
                        ) o ORDER BY j.entry_id,o.trade_day""",
                        inputs=inputs,today=dt.datetime.now(IST).date(),n=HORIZON+1).mappings().all()
                by_id={r["entry_id"]:[] for r in rows}
                for x in observations:
                    by_id[x["entry_id"]].append({"day":x["trade_day"].isoformat(),
                        **{k:str(x[k]) for k in ("open","high","low","close")}})
                outcomes=[evaluate(r["payload"],r["recorded_day"],by_id[r["entry_id"]]) for r in rows]
            return dict(summarize_outcomes(outcomes),truncated=truncated,scope="latest_100_saved",
                        evaluated_at=dt.datetime.now(dt.timezone.utc).isoformat())

    def evaluate_gb_analysis(self,token,body):
        try:
            entry=uuid.UUID(body["entry_id"])
        except (TypeError,ValueError,AttributeError):
            raise ValueError("invalid entry")
        with self.workspace(token) as (c,owner):
            row=q(c,"""SELECT * FROM gb_private.gb_ai_journal WHERE owner_id=:u AND entry_id=:id""",
                  u=owner,id=entry).mappings().first()
            if row is None:raise Denied("not_found")
            if self.market_reader is None:raise Denied("market_service_unavailable")
            with self.market_reader.transaction() as mc:
                observations=q(mc,"""SELECT DISTINCT ON (trade_day) trade_day,observed_at,open,high,low,close
                    FROM gb_market.daily_observations WHERE instrument_id=:i AND provider='yahoo'
                    AND trade_day>:recorded AND trade_day<:today AND observed_at<=now()
                    ORDER BY trade_day ASC,observed_at DESC LIMIT :n""",i=row["instrument_id"],
                    recorded=row["recorded_day"],today=dt.datetime.now(IST).date(),n=HORIZON+1).mappings().all()
            bars=[{"day":x["trade_day"].isoformat(),**{k:str(x[k]) for k in ("open","high","low","close")}}
                  for x in observations]
            return dict(entry=public_journal(row),outcome=evaluate(row["payload"],row["recorded_day"],bars),
                        execution_eligible=False)

    def gb_ai_command(self,token,body):
        with self.identity.transaction() as c:
            self.principal(c,token)
        task,selection=parse_command(body["command"],body["context"])
        limit={"walkforward":MAX_HISTORY,"regime":MAX_REGIME_BARS}.get(task,MAX_BARS)
        through=None
        if "through_day" in body:
            value=body["through_day"]
            if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
                raise ValueError("invalid research cutoff")
            through=dt.date.fromisoformat(value)
            if through>=dt.datetime.now(IST).date():
                raise ValueError("select a completed IST day")
        if task=="news":
            if through is not None:raise ValueError("history cutoff is not available for news")
            from ..ai.gb_ai_news import TITLES, public_company_news
            report=None
            if selection is not None:
                now=dt.datetime.now(IST).date()
                company=TITLES.get(selection["symbol"])
                if company is None and self.market_reader is not None:
                    with self.market_reader.transaction() as market:
                        rows=q(market, """SELECT u.name FROM gb_market.instruments i
                           JOIN LATERAL (SELECT o.name FROM gb_market.universe_observations o
                             WHERE o.instrument_id=i.instrument_id AND o.observed_day<=:now
                             ORDER BY o.observed_day DESC LIMIT 1) u ON true
                           WHERE i.exchange=:exchange AND i.symbol=:symbol LIMIT 2""",
                           now=now,**selection).scalars().all()
                    if len(rows)==1:company=rows[0]
                report=public_company_news(company,selection["exchange"]) if company else dict(state="unknown_instrument",items=[])
            return reply(task,selection,news=report)
        data=None
        if selection and task in ("research","risk","backtest","walkforward","regime","structure"):
            data=self.instrument_research(token,selection,history_limit=limit,through_day=through)
        result=reply(task,selection,data)
        if data is not None and through is not None:
            result["through_day"]=through.isoformat()
        return result

    def _drawing_instrument(self,body):
        raw=body["instrument_id"]
        if not isinstance(raw,str):raise ValueError("invalid instrument")
        instrument=uuid.UUID(raw)
        if self.market_reader is None:raise Denied("market_service_unavailable")
        with self.market_reader.transaction() as c:
            if q(c,"SELECT 1 FROM gb_market.instruments WHERE instrument_id=:i",i=instrument).scalar() is None:
                raise Denied("not_found")
        return instrument

    def chart_drawings(self,token,body):
        with self.workspace(token) as (c,owner):
            instrument=self._drawing_instrument(body)
            row=q(c,"""SELECT revision,drawings FROM gb_private.chart_drawings
                WHERE owner_id=:u AND instrument_id=:i""",u=owner,i=instrument).mappings().first()
        return dict(instrument_id=str(instrument),revision=row["revision"] if row else 0,
                    drawings=row["drawings"] if row else [])

    def save_chart_drawings(self,token,body):
        import math
        version,drawings=body["revision"],body["drawings"]
        if type(version) is not int or not 0<=version<2**53-1 or not isinstance(drawings,list) or len(drawings)>32:
            raise ValueError("invalid chart layout")
        for drawing in drawings:
            if not isinstance(drawing,dict) or set(drawing)!={"kind","anchors"} or drawing["kind"] not in ("horizontal","trendline"):
                raise ValueError("invalid drawing")
            anchors=drawing["anchors"]
            if not isinstance(anchors,list) or len(anchors)!=(1 if drawing["kind"]=="horizontal" else 2):
                raise ValueError("invalid anchors")
            for a in anchors:
                if not isinstance(a,dict) or set(a)!={"time_ms","price"}:
                    raise ValueError("invalid anchor")
                if type(a["time_ms"]) is not int or not 946684800000<=a["time_ms"]<=4102444800000:
                    raise ValueError("invalid timestamp")
                p=a["price"]
                if type(p) not in (int,float) or not 0<p<1e12 or not math.isfinite(p):
                    raise ValueError("invalid price")
            if len(anchors)==2 and anchors[0]["time_ms"]==anchors[1]["time_ms"]:
                raise ValueError("identical trend timestamps")
        from .chart_drawing_history import retain
        with self.workspace(token) as (c,owner):
            instrument=self._drawing_instrument(body)
            if version==0:
                new=q(c,"""INSERT INTO gb_private.chart_drawings(owner_id,instrument_id,drawings)
                    VALUES(:u,:i,CAST(:d AS jsonb)) ON CONFLICT DO NOTHING RETURNING revision,drawings,updated_at""",
                    u=owner,i=instrument,d=json.dumps(drawings,allow_nan=False)).mappings().first()
            else:
                prior=q(c,"""SELECT revision,drawings,updated_at FROM gb_private.chart_drawings
                    WHERE owner_id=:u AND instrument_id=:i AND revision=:r FOR UPDATE""",
                    u=owner,i=instrument,r=version).mappings().first()
                if prior is None:raise Denied("stale_or_missing")
                retain(c,owner,instrument,prior)
                new=q(c,"""UPDATE gb_private.chart_drawings SET drawings=CAST(:d AS jsonb),
                    revision=revision+1,updated_at=clock_timestamp()
                    WHERE owner_id=:u AND instrument_id=:i AND revision=:r RETURNING revision,drawings,updated_at""",
                    u=owner,i=instrument,d=json.dumps(drawings,allow_nan=False),r=version).mappings().first()
            if new is None:raise Denied("stale_or_missing")
            retain(c,owner,instrument,new)
        return dict(instrument_id=str(instrument),revision=new["revision"],drawings=drawings)

    def lab_chart_drawing_citations(self,token):
        from .chart_drawing_history import list_owned
        with self.workspace(token) as (c,owner):
            return dict(items=list_owned(c,owner),private=True,execution_eligible=False)

    def lab_chart_drawing_citation(self,token,body):
        from .chart_drawing_history import inspect
        from gb_backend.ai.research_artifacts import notebook_citations
        ref=notebook_citations([dict(kind='chart_drawing_revision',**body)])[0]
        with self.workspace(token) as (c,owner):
            return inspect(c,owner,ref)

    def lab_scan_match_citations(self,token,body):
        from gb_backend.ai.research_artifacts import retained_scan_matches
        receipt=self.read_research(token,body)
        return dict(items=retained_scan_matches(receipt),private=True,execution_eligible=False)

    def lab_scan_match_citation(self,token,body):
        from gb_backend.ai.research_artifacts import notebook_citations
        ref=notebook_citations([dict(kind='scan_match',**body)])[0]
        matches=self.lab_scan_match_citations(token,dict(report_id=ref['report_id']))
        for match in matches['items']:
            if match['ref']==ref:return dict(match,private=True,execution_eligible=False)
        raise Denied('not_found')

    def workspace_research(self,token,body):
        from gb_backend.ai.workspace_research import selection
        timeframe, window = body["timeframe"], body["window"]
        if body["exchange"]=="INDEX":
            from .pg_index_minutes import research_minutes,research_calendar_periods
            with self.identity.transaction() as c:
                self.principal(c,token)
            now=dt.datetime.now(IST).date()
            if timeframe=="intraday":
                from gb_backend.ai.index_archive_snapshot import prepare
                return prepare(research_minutes(self.market_reader,body["symbol"],window,now))
            return research_calendar_periods(self.market_reader,body["symbol"],timeframe,window,now)
        selection(timeframe, window)
        # Genesis uses the same bounded raw history, while other engines keep
        # the user's selected observation window. Financial evidence is read
        # within the same repeatable-read snapshot as the stored price history.
        limit = MAX_HISTORY
        data = self.instrument_research(token, body, history_limit=limit, include_facts=True,
                                        include_financial_history=True,include_calendar=timeframe in ("weekly","monthly"))
        result=self._prepare_workspace_report(data,timeframe,window,dt.datetime.now(IST).date())
        with self.identity.transaction() as c:self.principal(c,token)
        return result

    def workspace_xray_prefix(self,token,body):
        from gb_backend.ai.market_xray import request_scope,selected_prefix,PrefixUnavailable
        selection,expected,rid,_=request_scope(body)
        with self.identity.transaction() as c:owner=self.principal(c,token)["uid"]
        if rid is None:
            report=self.workspace_research(token,selection)
            if report.get("evidence_sha256")!=expected:raise Denied("research_changed_refresh")
        else:
            receipt=self.read_research(token,{"report_id":rid})
            if receipt.get("private") is not True or receipt.get("evidence_sha256")!=expected:
                raise Denied("research_changed_refresh")
            report=receipt["report"]
        try:result=selected_prefix(report,body)
        except PrefixUnavailable:raise Denied("xray_observation_unavailable") from None
        with self.identity.transaction() as c:
            if self.principal(c,token)["uid"]!=owner:raise Denied("stale_or_missing")
        return result

    def workspace_index_provider_minutes(self,token,body):
        """Signed-in Chart Terminal, separate from strategy and archive reads."""
        from .pg_index_minutes import provider_final_index_minutes
        with self.identity.transaction() as c:
            owner=self.principal(c,token)["uid"]
        result=provider_final_index_minutes(self.market_reader,body["symbol"])
        with self.identity.transaction() as c:
            if self.principal(c,token)["uid"]!=owner:
                raise Denied("stale_or_missing")
        return result

    def workspace_calendar_chart_studies(self,token,body):
        """Reopen precisely the authorized stored chart receipt; never consume caller prices."""
        from gb_backend.ai.advanced_scan import validate_chart_indicator_selections
        from gb_backend.ai.workspace_research import calendar_chart_studies,lab_calendar_chart,selection
        symbol,exchange,frame,window=(body[k] for k in ("symbol","exchange","timeframe","window"))
        expected=body["evidence_sha256"]
        selection(frame,window)
        if (type(expected) is not str or not re.fullmatch(r"[a-f0-9]{64}",expected)
                or type(symbol) is not str or not 1<=len(symbol)<=40
                or exchange not in ("NSE","BSE","INDEX")
                or ("view" in body and (body["view"]!="lab" or exchange=="INDEX" or window!=MAX_BARS))):
            raise ValueError("invalid stored chart scope")
        studies=validate_chart_indicator_selections(body["studies"])
        scope={k:v for k,v in body.items() if k!="studies"}
        today=dt.datetime.now(IST).date()
        calendar=None
        with self.identity.transaction() as c:
            owner=self.principal(c,token)["uid"]
        if exchange=="INDEX":
            from .pg_index_minutes import research_calendar_periods
            receipt=research_calendar_periods(self.market_reader,symbol,frame,window,today)
            actual=receipt["evidence_sha256"]
            # Compute only on the loader's newest contiguous valid period series.
            bars=receipt["bars"]
        elif body.get("view")=="lab":
            data=self._stored_instrument_research(scope,include_calendar=True,today=today)
            chart=lab_calendar_chart(data,today)
            bars=chart[{"daily":"bars","weekly":"chart_weeks","monthly":"chart_months"}[frame]]
            actual=chart["chart_receipts"][frame]
            calendar=data.get("reviewed_calendar",{})
        else:
            data=self._stored_instrument_research(scope,history_limit=MAX_HISTORY,include_facts=True,
                      include_financial_history=True,include_calendar=True,today=today)
            receipt=self._prepare_workspace_report(data,frame,window,today)
            actual=receipt["evidence_sha256"]
            bars=receipt["bars"]
            calendar=data.get("reviewed_calendar",{})
        with self.identity.transaction() as c:
            if self.principal(c,token)["uid"]!=owner:raise Denied("stale_or_missing")
        reason=None if actual==expected else "chart_receipt_changed"
        state="stale" if reason else "observed" if bars else "unavailable"
        if not reason and not bars:reason="no_verified_closed_period"
        result=calendar_chart_studies(bars if state=="observed" else [],frame,studies,today=today,calendar=calendar,
                                      reviewed_daily_suffix=exchange=="INDEX" and frame=="daily")
        if state!="observed":
            for item in result["indicators"]:item["reason"]=reason
        return dict(**scope,state=state,reason=reason,studies=result,live=False,execution_eligible=False)

    def workspace_chart_indicator_catalog(self,token):
        from gb_backend.ai.advanced_scan import chart_indicator_catalog
        with self.identity.transaction() as c:
            self.principal(c,token)
        return chart_indicator_catalog()

    def workspace_chart_research(self,token,body):
        """Authenticated research on exactly the chart's source, identity and closed minutes."""
        from gb_backend.ai.workspace_research import chart_research,chart_research_selection
        from gb_backend.market_data.dedicated_feed_worker import FeedKey
        from gb_backend.brokers.groww.groww_stream import GrowwLtpSnapshots
        from .pg_index_minutes import INSTRUMENTS,SOURCE,research_minutes
        kind,instrument=body["source"],body["instrument"]
        seconds,window,anchor,generation=(body[k] for k in ("timeframe_seconds","window","anchor_ms","generation"))
        chart_research_selection(seconds,window,anchor)
        if not isinstance(instrument,dict):raise ValueError("invalid chart identity")
        scope=dict(source=kind,instrument=dict(instrument),timeframe_seconds=seconds,
                   window=window,anchor_ms=anchor,generation=generation)
        selections=None
        if "studies" in body:
            from gb_backend.ai.advanced_scan import validate_chart_indicator_selections
            selections=validate_chart_indicator_selections(body["studies"])
        def analyze(rows=(), **kwargs):
            return chart_research(scope,rows,now_ms=now_ms(),studies=selections,**kwargs)
        def now_ms():return int(self.groww_sessions.clock().timestamp()*1000)
        if kind in ("groww_chart","strategy_run_chart"):
            run=kind=="strategy_run_chart"
            id_field="run_id" if run else "account_id"
            if (set(instrument)!={id_field,"exchange","segment","exchange_token"} or
                    type(generation) is not int or not 1<=generation<=2**53-1):
                raise ValueError("invalid live chart identity")
            requested_id=instrument[id_field]
            if not isinstance(requested_id,str):raise ValueError("invalid chart scope")
            identifier=uuid.UUID(requested_id)
            if str(identifier)!=requested_id:raise ValueError("invalid chart scope")
            ex,segment,exchange_token=(instrument[k] for k in ("exchange","segment","exchange_token"))
            if any(type(v) is not str for v in (ex,segment,exchange_token)):raise ValueError("invalid chart identity")
            GrowwLtpSnapshots([dict(exchange=ex,segment=segment,exchange_token=exchange_token)])
            with self.workspace(token) as (c,owner):
                if run:
                    row=q(c,"""SELECT 1 FROM gb_private.strategy_runs
                        WHERE owner_id=:u AND run_id=:r FOR SHARE""",u=owner,r=identifier).scalar()
                    if row is None:raise Denied("not_found")
                    key,revision,actual,*_=self._run_observation_scope(c,owner,identifier)
                    if actual!=(ex,segment,exchange_token):
                        return analyze(reason="different_chart_scope")
                else:
                    row=self._chart_account(c,owner,identifier)
                    if row is None:raise Denied("not_found")
                    key=FeedKey(owner,identifier,"groww")
                    revision=self.groww_sessions.revision(bytes(row["groww_session"] or row["envelope"]))
                snapshot=self.chart_sessions.snapshot(key,revision)
            scope["source_detail"]="groww_sdk_snapshot"
            if (snapshot.get("mode")=="strategy_run_observation")!=run:
                return analyze(reason="different_chart_session")
            chart=snapshot.get("chart")
            if snapshot.get("state")!="receiving" or not isinstance(chart,dict):
                return analyze(reason="source_stale_or_missing")
            if snapshot.get("instrument")!=[ex,segment,exchange_token] or snapshot.get("interval_seconds")!=60:
                return analyze(reason="different_chart_scope")
            if chart.get("generation")!=generation:
                return analyze(reason="chart_generation_changed")
            rows=chart.get("closed")
            if not isinstance(rows,list) or not rows or rows[-1].get("start_ms")!=anchor:
                return analyze(reason="chart_anchor_changed")
            minute_segment=ex.lower()+("_cm" if segment=="CASH" else "_fo")
            source_ident=("groww_sdk_snapshot",minute_segment,exchange_token)
            second=chart.get("last_observed_second") or {}
            current=chart.get("current") or {}
            if (any((r.get("source"),r.get("segment"),r.get("token"))!=source_ident or
                        r.get("interval_ms")!=60000 or r.get("execution_eligible") is not False for r in rows) or
                    (second.get("source"),second.get("segment"),second.get("token"))!=source_ident or
                    (current.get("source"),current.get("segment"),current.get("token"))!=source_ident or
                    type(current.get("start_ms")) is not int or current["start_ms"]<anchor+60000 or
                    any(r.get("volume") is not None for r in rows)):
                return analyze(reason="unverified_chart_observation")
            return analyze(rows,source_time_ms=second.get("last_observed_ms"))
        if kind=="index_archive":
            if (set(instrument)!={"symbol","days"} or generation is not None or
                    instrument["symbol"] not in INSTRUMENTS or type(instrument["days"]) is not int or
                    instrument["days"] not in (5,10,20)):
                raise ValueError("invalid archive chart identity")
            with self.identity.transaction() as c:
                initial=self.principal(c,token)["uid"]
            archive=research_minutes(self.market_reader,instrument["symbol"],instrument["days"],
                                     self.groww_sessions.clock().astimezone(IST).date(),
                                     **({"study_warmup":True} if selections else {}))
            with self.identity.transaction() as c:
                if self.principal(c,token)["uid"]!=initial:raise Denied("stale_or_missing")
            scope["source_detail"]=SOURCE
            if (archive.get("source")!=SOURCE or archive.get("symbol")!=instrument["symbol"] or
                    archive.get("window")!=instrument["days"] or archive.get("timeframe")!="intraday" or
                    archive.get("live") is not False or archive.get("execution_eligible") is not False):
                return analyze(reason="different_chart_scope")
            rows=archive.get("chart_minutes")
            if not isinstance(rows,list) or not rows:
                return analyze(reason="archive_empty")
            if rows[-1].get("start_ms")!=anchor:
                return analyze(reason="chart_anchor_changed")
            if selections:
                retained=archive.get("study_minutes")
                if not isinstance(retained,list) or not len(rows)<=len(retained)<=1000 or retained[-len(rows):]!=rows:
                    return analyze(reason="different_chart_scope")
                rows=retained
            days={x["day"]:x["state"] for x in archive["session_coverage"]["days"]}
            return analyze(rows,source_time_ms=anchor+60000,reviewed_days=days)
        raise ValueError("unsupported chart research source")

    @staticmethod
    def _prepare_workspace_report(data,timeframe,window,today):
        from gb_backend.ai.workspace_research import analyze,prepare_workspace_scope
        from gb_backend.ai.prepared_math import PUBLIC_MATH,prepared_daily_metrics
        from gb_backend.ai.research_evidence import canonical
        capped=len(data["bars"])==MAX_HISTORY
        # Resolve the exact completed observation dependency before entering the
        # full report flight; unchanged bars share the same daily math across
        # Scanner, Chart, Labs and financial fact revisions. No nested waiting.
        scope=prepare_workspace_scope(data,timeframe,window,today=today,history_capped=capped)
        dependency=prepared_daily_metrics(scope[1])
        def prepare():
            report=analyze(data,timeframe,window,today=today,history_capped=capped,_prepared=(scope,dependency))
            report["evidence_sha256"]=canonical(report)[1]
            return report
        return PUBLIC_MATH.get("workspace-calendar-periods-v6",[data,timeframe,window,MAX_HISTORY,today.isoformat()],prepare)

    def _research_monitor_page(self,after,limit,today):
        """Bounded public catalog scan, excluding explicitly inactive listings."""
        if self.market_reader is None or self.market_reader.service!="reader":
            raise RuntimeError("Market reader unavailable")
        if type(limit) is not int or not 1<=limit<=8:raise ValueError("invalid monitor page")
        cursor=uuid.UUID(after) if after is not None else None
        with self.market_reader.transaction() as c:
            rows=q(c,"""SELECT i.instrument_id, i.exchange, coalesce(u.symbol,i.symbol) AS symbol
                FROM gb_market.instruments i
                LEFT JOIN LATERAL (SELECT symbol,active FROM gb_market.universe_observations
                    WHERE instrument_id=i.instrument_id AND observed_day<=:today
                    ORDER BY observed_day DESC LIMIT 1) u ON true
                WHERE i.exchange IN ('NSE','BSE') AND i.isin IS NOT NULL AND u.active IS DISTINCT FROM false
                AND (CAST(:after AS uuid) IS NULL OR i.instrument_id>CAST(:after AS uuid))
                ORDER BY i.instrument_id LIMIT :lim""",today=today,after=cursor,lim=limit).mappings().all()
        return [dict(id=str(x["instrument_id"]),exchange=x["exchange"],symbol=x["symbol"]) for x in rows]

    def _research_monitor_load(self,item,today):
        return self._stored_instrument_research(item,history_limit=MAX_HISTORY,include_facts=True,
                    include_financial_history=True,today=today)

    def make_research_monitor(self,*,interval=5,batch=4):
        from gb_backend.ai.research_monitor import ResearchMonitor
        return ResearchMonitor(self._research_monitor_page,self._research_monitor_load,
            lambda data,today:self._prepare_workspace_report(data,"daily",MAX_BARS,today),
            interval=interval,batch=batch)

    def lab_catalog(self,token,body):
        prefix,exchange=body["prefix"],body["exchange"]
        if not isinstance(prefix,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._ -]{0,39}",prefix) or exchange not in ("NSE","BSE"):
            raise ValueError("invalid catalog search")
        with self.identity.transaction() as c:self.principal(c,token)
        if self.market_reader is None:raise Denied("market_service_unavailable")
        # The suggestion and the actual Instrument Home use the same current
        # observed label. Do not return ambiguous symbols or guessed company names.
        with self.market_reader.transaction() as c:
            rows=q(c,"""WITH catalog AS (
              SELECT coalesce(u.symbol,i.symbol) AS symbol,i.isin,u.name,u.active
              FROM gb_market.instruments i
              LEFT JOIN LATERAL (
                SELECT symbol,name,active FROM gb_market.universe_observations o
                WHERE o.instrument_id=i.instrument_id AND o.observed_day<=:day
                ORDER BY o.observed_day DESC LIMIT 1
              ) u ON true WHERE i.exchange=:e
            ), matches AS (
              SELECT symbol,min(isin) AS isin,min(name) AS name,bool_and(active) AS active
              FROM catalog GROUP BY symbol HAVING count(*)=1 AND min(isin) IS NOT NULL
            )
            SELECT symbol,isin,name,active FROM matches
            WHERE starts_with(symbol,:prefix) OR starts_with(upper(coalesce(name,'')),:prefix)
            ORDER BY (symbol=:prefix) DESC,starts_with(symbol,:prefix) DESC,
                     active DESC NULLS LAST,symbol LIMIT 30""",
            e=exchange,prefix=prefix,day=dt.datetime.now(IST).date()).mappings().all()
        with self.identity.transaction() as c:self.principal(c,token)
        return dict(items=[dict(r,exchange=exchange) for r in rows])

    def lab_data(self,token,body):
        from gb_backend.ai.lab_layout import selection,portfolio,benchmark_selection
        kind=body["kind"]
        members,strategy=selection(kind,body["members"],body["strategy"])
        reference=benchmark_selection(kind,body.get("benchmark"))
        from gb_backend.ai.portfolio_book import validate_book
        book=validate_book(kind,members,body.get("book"))
        with self.identity.transaction() as c:self.principal(c,token)
        if kind=="options":
            review=self.review_strategy_revision(token,strategy) if strategy else None
            return dict(kind=kind,review=review,live=False,execution_eligible=False)
        from gb_backend.ai.workspace_research import lab_calendar_chart
        today=dt.datetime.now(IST).date()
        results=[lab_calendar_chart(self.instrument_research(token,m,include_calendar=True),today) for m in members]
        from gb_backend.ai.lab_analytics import portfolio_extras
        report=dict(kind=kind,results=results,portfolio=portfolio(members,results) if kind=="portfolio" else None,
                    extras=portfolio_extras(members,results),live=False,execution_eligible=False,snapshot_atomic=False)
        if kind=="portfolio":
            from gb_backend.ai.portfolio_benchmark import comparison
            benchmark=None
            if reference:
                benchmark=next((r for r in results if r["exchange"]==reference["exchange"] and r["symbol"]==reference["symbol"]),None)
                if benchmark is None:benchmark=self.instrument_research(token,reference)
            report["comparison"]=comparison(members,results,reference,benchmark)
            if book is not None:
                from gb_backend.ai.portfolio_positions import analyze
                report["position_book"]=analyze(members,results,book,reference,benchmark)
        with self.identity.transaction() as c:self.principal(c,token)
        return report

    def lab_evidence(self,token,body):
        from gb_backend.ai.lab_layout import selection
        from gb_backend.ai.research_evidence import evidence,canonical
        from gb_backend.ai.prepared_math import PUBLIC_MATH
        kind=body["kind"];members,_=selection(kind,body["members"],None)
        if kind=="options":raise ValueError("equity observations only")
        with self.identity.transaction() as c:self.principal(c,token)
        items=[]
        for member in members:
            data=self.instrument_research(token,member,include_facts=True)
            def prepare():
                r=evidence(data["bars"],data.get("facts",[]))
                return dict(report=r,evidence_sha256=canonical(r)[1])
            prepared=PUBLIC_MATH.get("lab-evidence-v4",[data["bars"],data.get("facts",[])],prepare)
            items.append(dict(exchange=data["exchange"],symbol=data["symbol"],status=data["status"],source=data["source"],**prepared))
        with self.identity.transaction() as c:self.principal(c,token)
        return dict(items=items,live=False,execution_eligible=False,snapshot_atomic=False)

    def lab_engines(self,token,body):
        from gb_backend.ai.lab_layout import selection
        from gb_backend.ai.research_engine_views import engine_scope,project
        from gb_backend.ai.research_evidence import canonical
        members,_=selection(body["kind"],body["members"],None)
        if body["kind"]=="options":raise ValueError("equity research engines only")
        scope=engine_scope(body["scope"])
        with self.identity.transaction() as c:self.principal(c,token)
        items=[]
        for member in members:
            report=self.workspace_research(token,dict(exchange=member["exchange"],symbol=member["symbol"],**scope))
            items.append(project(report))
        with self.identity.transaction() as c:self.principal(c,token)
        receipt=dict(kind=body["kind"],scope=scope,items=items,live=False,execution_eligible=False,snapshot_atomic=False)
        monitor=getattr(self,"research_monitor",None)
        if monitor is not None:
            ids=list(dict.fromkeys(x["instrument"]["id"] for x in items if x["instrument"]))
            receipt["monitor"]=monitor.snapshot(ids)
        return dict(receipt,evidence_sha256=canonical(receipt)[1])

    def lab_equation(self,token,body):
        from gb_backend.ai.lab_layout import selection
        from gb_backend.ai.market_workbench import price_equation
        members,_=selection(body['kind'],body['members'],None)
        if body['kind']=='options':raise ValueError('equity comparison only')
        with self.identity.transaction() as c:self.principal(c,token)
        results=[self.instrument_research(token,m) for m in members]
        from gb_backend.ai.workspace_research import week,weekly_bars
        today=dt.datetime.now(IST).date()
        for result in results:
            # Chart-only projection of this exact stored snapshot, not a feed.
            bars=result["bars"]
            result["chart_weeks"]=[
                dict(bar,week_start=week(bar["day"]).isoformat())
                for bar in weekly_bars(bars,today,len(bars)>=MAX_BARS)
                if bar["price_basis"]!="mixed"
            ]
        report=price_equation(results,body['assumptions'])
        with self.identity.transaction() as c:self.principal(c,token)
        return report

    def lab_financial_history(self,token,body):
        from gb_backend.ai.lab_layout import selection
        from gb_backend.ai.market_workbench import financial_history,seal
        from gb_backend.ai.reviewed_action_replay import reviewed_action_replay,unavailable
        requested=body.get("include_reviewed_actions",False)
        if type(requested) is not bool:raise ValueError("invalid reviewed action request")
        with self.identity.transaction() as c:
            actor=self.principal(c,token)
            owner_actions=requested and actor["role"]=="owner"
        members,_=selection('stock',[body['member']],None)
        through=financial_facts.financial_cutoff(body['through_day'])['through'] if 'through_day' in body else None
        if 'through_day' in body and through is None:raise ValueError('invalid financial cutoff')
        # One market snapshot supplies both the bars and their financial evidence.
        # A concurrent ingest must not splice later facts into an earlier read.
        data=self.instrument_research(token,members[0],through_day=through,include_financial_history=True,include_reviewed_actions=owner_actions)
        if data['instrument'] is None:raise Denied('not_found')
        sample=data['financial_history']
        report=financial_history(data['bars'],sample['facts'])
        actions=reviewed_action_replay(data['bars'],data['reviewed_actions']) if owner_actions else unavailable('owner_scope_required' if requested else 'not_requested')
        with self.identity.transaction() as c:
            actor=self.principal(c,token)
            if owner_actions and actor["role"]!="owner":raise Denied("forbidden")
        return seal(dict(exchange=data['exchange'],symbol=data['symbol'],instrument=data['instrument'],report=report,
                         action_history=actions,truncated=sample['truncated'],per_metric_limit=sample['per_metric_limit'],snapshot_atomic=True,
                         through_day=through.isoformat() if through else None))

    def lab_transaction_cost(self,token,body):
        from gb_backend.ai.market_workbench import transaction_cost
        with self.identity.transaction() as c:self.principal(c,token)
        return transaction_cost(body['assumptions'])

    def lab_scenario(self,token,body):
        from gb_backend.ai.lab_analytics import scenario_compare
        with self.identity.transaction() as c:self.principal(c,token)
        return scenario_compare(body["kind"],body["members"],body["draft"],body["assumptions"])

    def lab_option_catalog(self,token,body):
        from gb_backend.ai.lab_analytics import current_catalog
        from kotak_readonly import NeoError
        with self.identity.transaction() as c:self.principal(c,token)
        try:r=current_catalog(body["underlying"],body["expiry"],body["prefix"],body["after"])
        except NeoError:raise Denied("catalog_unavailable") from None
        with self.identity.transaction() as c:self.principal(c,token)
        return r

    def lab_option_model(self,token,body):
        from gb_backend.ai.lab_analytics import model
        with self.identity.transaction() as c:self.principal(c,token)
        return model(body["draft"])

    def lab_option_risk(self,token,body):
        from gb_backend.ai.option_risk_analysis import analyze
        with self.identity.transaction() as c:self.principal(c,token)
        report=analyze(body["draft"],body["terms"])
        with self.identity.transaction() as c:self.principal(c,token)
        return report

    def lab_sheet(self,token,body):
        from gb_backend.ai.research_sheet import evaluate_sheet,validate_cells
        from gb_backend.ai.lab_layout import selection
        cells=validate_cells(body["cells"])
        members,_=selection(body["kind"],body["members"],None)
        with self.identity.transaction() as c:self.principal(c,token)
        results=[self.instrument_research(token,m) for m in members]
        from gb_backend.ai.workspace_research import week,weekly_bars
        today=dt.datetime.now(IST).date()
        for result in results:
            # Chart-only projection of this exact stored snapshot, not a feed.
            bars=result["bars"]
            result["chart_weeks"]=[
                dict(bar,week_start=week(bar["day"]).isoformat())
                for bar in weekly_bars(bars,today,len(bars)>=MAX_BARS)
                if bar["price_basis"]!="mixed"
            ]
        return evaluate_sheet(cells,results,body.get("sheet_settings"))

    def _lab_pinned_sheet_inputs(self,token,members,cells,ids):
        from gb_backend.ai.research_artifacts import pinned_results
        from gb_backend.ai.scan_result_snapshot import KIND,mapping,unchanged_literal_lineage
        receipts=[self.read_research(token,{"report_id":i}) for i in ids]
        scan=[r for r in receipts if r["report"].get("snapshot_kind")==KIND]
        daily=[r for r in receipts if r["report"].get("snapshot_kind")!=KIND]
        if len(scan)>1:raise ValueError("one selected scan mapping per sheet")
        literals=unchanged_literal_lineage(mapping(scan[0],members),cells) if scan else None
        return dict(results=pinned_results(members,daily),literal_lineage=literals,
                    pins=[dict(report_id=r["report_id"],evidence_sha256=r["evidence_sha256"]) for r in receipts])

    def lab_sheet_model_iv(self,token,body):
        from gb_backend.ai.sheet_model_iv import parse_scope,prepare
        from gb_backend.ai.research_evidence import canonical
        scope=parse_scope(body)
        with self.workspace(token) as (c,owner):pass
        report=prepare(self.read_research(token,{"report_id":scope["report_id"]}),scope)
        raw,digest=canonical(report);expected=scope["expected_sha256"]
        if expected is not None and expected!=digest:raise ValueError("modeled IV changed; preview again")
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
            saved=None
            if expected is not None:
                q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418701))",u=str(owner))
                row=q(c,"SELECT report_id,created_at FROM gb_private.research_library WHERE owner_id=:u AND digest=:d",u=owner,d=digest).mappings().first()
                if row is None:
                    if q(c,"SELECT count(*) FROM gb_private.research_library WHERE owner_id=:u",u=owner).scalar_one()>=100:raise Denied("research_library_full")
                    row=q(c,"""INSERT INTO gb_private.research_library(owner_id,report_id,digest,report)
                        VALUES(:u,:i,:d,:r) RETURNING report_id,created_at""",u=owner,i=uuid.uuid4(),d=digest,r=raw).mappings().one()
                saved=dict(report_id=str(row["report_id"]),created_at=row["created_at"].isoformat())
        return dict(canonical_json=raw,evidence_sha256=digest,saved=saved,private=True,live=False,execution_eligible=False)

    def lab_sheet_snapshot(self,token,body):
        from gb_backend.ai.research_artifacts import report_ids
        from gb_backend.ai.lab_layout import selection
        from gb_backend.ai.research_sheet import evaluate_sheet,validate_cells
        members,_=selection(body["kind"],body["members"],None)
        cells=validate_cells(body["cells"]);ids=report_ids(body["report_ids"])
        if not ids:raise ValueError("select saved evidence")
        inputs=self._lab_pinned_sheet_inputs(token,members,cells,ids)
        result=evaluate_sheet(cells,inputs["results"],body.get("sheet_settings"),literal_lineage=inputs["literal_lineage"])
        with self.identity.transaction() as c:self.principal(c,token)
        return dict(result,snapshot_mode=True,report_ids=ids)

    def lab_sheet_graph(self,token,body):
        from gb_backend.ai.research_sheet_graph import graph_scope,evaluate_graph
        lab,sheets=graph_scope(body["lab"])
        with self.workspace(token) as (c,owner):pass
        from gb_backend.ai.lab_layout import strategy_references
        if len({i for sheet in sheets for i in sheet["report_ids"]})>16:
            raise ValueError("linked workbook saved report bound exceeded")
        for strategy in strategy_references(dict(labs=[lab])):
            self.review_strategy_revision(token,strategy)
        # Each source is re-read from this authorized owner's immutable
        # saved evidence. No current-data substitution or cross-Lab fetch.
        sources={}
        for sheet in sheets:
            ids=sheet["report_ids"]
            sources[sheet["sheet_id"]]=self._lab_pinned_sheet_inputs(token,sheet["members"],sheet["cells"],ids) if ids else dict(results=[],literal_lineage=None,pins=[])
        packet=evaluate_graph(lab["id"],sheets,sources)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
        return packet

    def lab_sheet_graph_export(self,token,body):
        from gb_backend.ai.research_workbook import export_graph_workbook
        if not isinstance(body["expected_sha256"],str) or not re.fullmatch("[a-f0-9]{64}",body["expected_sha256"]):
            raise ValueError("invalid linked workbook receipt digest")
        packet=self.lab_sheet_graph(token,{"lab":body["lab"]})
        if packet["evidence_sha256"]!=body["expected_sha256"]:raise ValueError("linked workbook changed; calculate again")
        workbook=export_graph_workbook(packet)
        with self.workspace(token) as (c,owner):pass
        return dict(workbook=workbook,evidence_sha256=packet["evidence_sha256"],live=False,execution_eligible=False)

    def lab_dataset_correlation(self,token,body):
        from gb_backend.ai.dataset_correlation import compare
        for side in ("left","right"):
            if not isinstance(body[side],dict) or "report_id" not in body[side]:
                raise ValueError("invalid pinned correlation report")
        with self.workspace(token) as (c,owner):pass
        left=self.read_research(token,{"report_id":body["left"]["report_id"]})
        right=self.read_research(token,{"report_id":body["right"]["report_id"]})
        result=compare(left,right,body)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
        return result

    def lab_dataset_transform(self,token,body):
        from gb_backend.ai.dataset_transform import transform
        return transform(self.read_research(token,{"report_id":body["report_id"]}),body)

    def lab_dataset(self,token,body):
        from gb_backend.ai.research_artifacts import dataset
        return dataset(self.read_research(token,{"report_id":body["report_id"]}),body["start"],body["end"])

    def lab_sheet_xlsx_preview_workbook(self,token,body):
        from gb_backend.ai.research_workbook import preview_visible_workbook
        from gb_backend.ai.research_evidence import canonical
        with self.workspace(token) as (c,owner):pass
        result=preview_visible_workbook(body["workbook"])
        raw,digest=canonical(result)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
        return dict(canonical_json=raw,evidence_sha256=digest,private=True,live=False,execution_eligible=False)

    def lab_sheet_xlsx_import(self,token,body):
        from gb_backend.ai.research_workbook import import_workbook
        with self.identity.transaction() as c:self.principal(c,token)
        return dict(cells=import_workbook(body["workbook"]),live=False,execution_eligible=False)

    def lab_sheet_xlsx_export(self,token,body):
        from gb_backend.ai.research_workbook import export_workbook
        from gb_backend.ai.research_artifacts import report_ids
        from gb_backend.ai.research_evidence import canonical
        ids=report_ids(body["report_ids"])
        args=dict(kind=body["kind"],members=body["members"],cells=body["cells"])
        if "sheet_settings" in body:args["sheet_settings"]=body["sheet_settings"]
        result=self.lab_sheet_snapshot(token,dict(args,report_ids=ids)) if ids else self.lab_sheet(token,args)
        workbook=export_workbook(body["cells"],result)
        with self.identity.transaction() as c:self.principal(c,token)
        return dict(workbook=workbook,evidence_sha256=canonical(result)[1],live=False,execution_eligible=False)

    def lab_sheet_import(self,token,body):
        from gb_backend.ai.research_artifacts import literal_csv
        with self.identity.transaction() as c:self.principal(c,token)
        return dict(cells=literal_csv(body["csv"]),live=False,execution_eligible=False)

    def lab_scenario_board(self,token,body):
        from gb_backend.ai.research_artifacts import board
        with self.workspace(token) as (c,owner):pass
        receipts={}
        def load(rid):
            if rid not in receipts:
                if len(receipts)>=16:raise ValueError("portfolio risk saved report limit exceeded")
                receipts[rid]=self.read_research(token,{"report_id":rid})
            return receipts[rid]
        result=board(body["kind"],body["members"],body["draft"],body["branches"],load_receipt=load)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
        return result

    def lab_layout(self,token):
        with self.workspace(token) as (c,owner):
            row=q(c,"SELECT revision,layout FROM gb_private.lab_layout WHERE owner_id=:u",u=owner).mappings().first()
        if row:
            layout=self._authorized_lab_layout(token,row["layout"])
            return dict(revision=row["revision"],layout=layout)
        return dict(revision=0,layout=None)

    def lab_strategy_citation(self,token,body):
        """Inspect retained immutable identity, independent of executability or archive state."""
        from gb_backend.ai.research_artifacts import notebook_citations
        from gb_backend.strategy.pg_strategy_library import verify_saved_revision
        ref=notebook_citations([dict(kind='strategy_revision',**body)])[0]
        with self.workspace(token) as (c,owner):
            row=q(c,"""SELECT name,instrument,settings,revision_hash,archived_at FROM gb_private.strategy_library
                WHERE owner_id=:u AND strategy_id=:s AND revision_hash=:h""",
                u=owner,s=uuid.UUID(ref['strategy_id']),h=ref['snapshot_hash']).mappings().first()
            if row is None:raise Denied('not_found')
            verify_saved_revision(row)
            return dict(strategy_id=ref['strategy_id'],snapshot_hash=ref['snapshot_hash'],
                name=row['name'],instrument=row['instrument'],case_count=len(row['settings']['cases']),
                archived=row['archived_at'] is not None,execution_eligible=False,live_orders_enabled=False)

    def _authorize_notebook_citations(self,token,citations,receipt):
        """Verify each retained owner-scoped reference; never recompute a scan or backtest."""
        from gb_backend.ai.research_artifacts import notebook_citations
        def same_stamp(a,b):
            return dt.datetime.fromisoformat(a.replace('Z','+00:00'))==dt.datetime.fromisoformat(b.replace('Z','+00:00'))
        for ref in notebook_citations(citations):
            kind=ref['kind']
            if kind=='strategy_revision':
                self.lab_strategy_citation(token,{k:ref[k] for k in ('strategy_id','snapshot_hash')})
            elif kind=='chart_drawing_revision':
                self.lab_chart_drawing_citation(token,{k:v for k,v in ref.items() if k!='kind'})
            elif kind=='scan_match':
                self.lab_scan_match_citation(token,{k:v for k,v in ref.items() if k!='kind'})
            elif kind in ('backtest_run','scan_definition'):
                with self.workspace(token) as (c,owner):
                    if kind=='backtest_run':
                        stamp=q(c,"""SELECT created_at FROM gb_private.completed_backtest_reports WHERE owner_id=:u
                            AND run_id=:r AND strategy_id=:s AND revision_hash=:h""",u=owner,r=uuid.UUID(ref['run_id']),s=uuid.UUID(ref['strategy_id']),h=ref['snapshot_hash']).scalar()
                    else:
                        # This is the saved *definition*, not an immutable observed match.
                        stamp=q(c,"""SELECT created_at FROM gb_private.saved_scans WHERE owner_id=:u
                            AND scan_id=:s AND digest=:h""",u=owner,s=uuid.UUID(ref['scan_id']),h=ref['digest']).scalar()
                    if stamp is None or not same_stamp(ref['created_at'],stamp.isoformat()):raise Denied('not_found')
            else:
                r=receipt(ref['report_id'])
                if r['evidence_sha256']!=ref['evidence_sha256'] or not same_stamp(ref['created_at'],r['created_at']):raise Denied('not_found')
                if kind=='research_range':
                    report=r['report'];rows=report.get('bars')
                    if report.get('timeframe')!='daily' or not isinstance(rows,list):raise Denied('not_found')
                    days={x.get('day') for x in rows if isinstance(x,dict)}
                    if ref['first'] not in days or ref['last'] not in days:raise Denied('not_found')

    def _authorized_lab_layout(self,token,layout):
        from gb_backend.ai.lab_layout import validate,strategy_references
        layout=validate(layout)
        for strategy in strategy_references(layout):
            self.review_strategy_revision(token,strategy)
        receipts={}
        def receipt(i):
            if i not in receipts:receipts[i]=self.read_research(token,{"report_id":i})
            return receipts[i]
        scan_refs={(panel["saved_scan_ref"]["scan_id"],panel["saved_scan_ref"]["digest"])
                   for lab in layout["labs"] for panel in lab["panels"] if "saved_scan_ref" in panel}
        if scan_refs:
            with self.workspace(token) as (c,owner):
                for scan_id,digest in scan_refs:
                    # Archived owned definitions may still be reopened as an
                    # unavailable reference; the execution read remains active-only.
                    row=q(c,"SELECT digest FROM gb_private.saved_scans WHERE owner_id=:u AND scan_id=:i",u=owner,i=uuid.UUID(scan_id)).scalar()
                    if row!=digest:raise Denied("not_found")
        for lab in layout["labs"]:
            for panel in lab["panels"]:
                for i in panel.get("notebook",{}).get("reports",[]):receipt(i)
                self._authorize_notebook_citations(token,panel.get("notebook",{}).get("citations",[]),receipt)
                if panel.get("sheet_pins"):
                    # Validate ownership even if current master selection changed; calculation itself fails closed.
                    for i in panel["sheet_pins"]:receipt(i)
                for branch in panel.get("branches",[]):
                    risk=branch["assumptions"].get("portfolio_inputs",{}).get("risk_scope")
                    if risk:
                        for ref in risk["reports"]:
                            r=receipt(ref["report_id"])
                            if (r.get("private") is not True or r["report"].get("timeframe")!="daily" or
                                r["evidence_sha256"]!=ref["report_sha256"] or
                                (r["report"].get("exchange"),r["report"].get("symbol"))!=(ref["exchange"],ref["symbol"])):
                                raise ValueError("scenario risk pinned report mismatch")
        return layout

    def lab_projects(self,token):
        from gb_backend.ai.lab_layout import project_metadata
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT project_id,name,revision,updated_at,layout->'project_meta' AS project_meta FROM gb_private.lab_projects
                         WHERE owner_id=:u ORDER BY updated_at DESC,project_id LIMIT 12""",u=owner).mappings().all()
        return dict(items=[dict(project_id=str(r["project_id"]),name=r["name"],revision=r["revision"],
                                updated_at=r["updated_at"].isoformat(),
                                project_meta=project_metadata(r["project_meta"]) if r["project_meta"] is not None else None) for r in rows])

    def lab_project_history(self,token,body):
        from gb_backend.ai.lab_layout import ident,project_metadata
        project=uuid.UUID(ident(body["project_id"]))
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT revision,name,updated_at AS saved_at,true AS current,layout->'project_meta' AS project_meta
                         FROM gb_private.lab_projects WHERE owner_id=:u AND project_id=:p
                         UNION ALL
                         SELECT revision,name,saved_at,false AS current,layout->'project_meta' AS project_meta FROM gb_private.lab_project_revisions
                         WHERE owner_id=:u AND project_id=:p ORDER BY revision DESC LIMIT 65""",u=owner,p=project).mappings().all()
            if not rows:raise Denied("not_found")
        return dict(project_id=str(project),items=[dict(r,saved_at=r["saved_at"].isoformat(),project_meta=project_metadata(r["project_meta"]) if r["project_meta"] is not None else None) for r in rows])

    def read_lab_project_revision(self,token,body):
        from gb_backend.ai.lab_layout import ident
        from gb_backend.ai.research_evidence import canonical
        project=uuid.UUID(ident(body["project_id"]));rev=body["revision"]
        if type(rev) is not int or not 1<=rev<2**53-1:raise ValueError("invalid revision")
        with self.workspace(token) as (c,owner):
            row=q(c,"""SELECT name,revision,layout,updated_at AS saved_at,true AS current FROM gb_private.lab_projects
                         WHERE owner_id=:u AND project_id=:p AND revision=:r
                         UNION ALL
                         SELECT name,revision,layout,saved_at,false AS current FROM gb_private.lab_project_revisions
                         WHERE owner_id=:u AND project_id=:p AND revision=:r""",u=owner,p=project,r=rev).mappings().first()
            if row is None:raise Denied("not_found")
        layout=self._authorized_lab_layout(token,row["layout"])
        payload=dict(project_id=str(project),name=row["name"],revision=row["revision"],layout=layout,
                     saved_at=row["saved_at"].isoformat(),live=False,execution_eligible=False)
        return dict(payload,evidence_sha256=canonical(payload)[1],current=row["current"])

    def lab_project_package(self,token,body):
        from gb_backend.ai.project_package import validate_scope,build_package
        scope=validate_scope(body)
        with self.workspace(token) as (c,owner):pass
        project=self.read_lab_project_revision(token,{"project_id":scope["project_id"],"revision":scope["revision"]})
        report,raw,digest=build_package(scope,project,lambda rid:self.read_research(token,{"report_id":rid}),
            load_chart=lambda ref:self.lab_chart_drawing_citation(token,{k:v for k,v in ref.items() if k!="kind"}))
        expected=scope["expected_sha256"]
        if expected is not None and expected!=digest:raise ValueError("selected package changed; preview again")
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
            saved=None
            if expected is not None:
                q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418701))",u=str(owner))
                stored=q(c,"SELECT report_id,created_at FROM gb_private.research_library WHERE owner_id=:u AND digest=:d",u=owner,d=digest).mappings().first()
                if stored is None:
                    if q(c,"SELECT count(*) FROM gb_private.research_library WHERE owner_id=:u",u=owner).scalar_one()>=100:
                        raise Denied("research_library_full")
                    stored=q(c,"""INSERT INTO gb_private.research_library(owner_id,report_id,digest,report)
                        VALUES(:u,:i,:d,:r) RETURNING report_id,created_at""",u=owner,i=uuid.uuid4(),d=digest,r=raw).mappings().one()
                saved=dict(report_id=str(stored["report_id"]),created_at=stored["created_at"].isoformat())
        result=dict(project_id=scope["project_id"],revision=scope["revision"],selections=scope["selections"],
                    evidence_sha256=digest,canonical_json=raw,saved=saved,private=True,live=False,execution_eligible=False)
        if scope.get("citation_selections"):result["citation_selections"]=scope["citation_selections"]
        return result

    def _linked_replay(self,token,operation,body,*,acquired=False):
        from gb_backend.ai import linked_replay,acquired_linked_replay
        engine=acquired_linked_replay if acquired else linked_replay
        with self.identity.transaction() as c:
            owner=self.principal(c,token)["uid"]
        project=lambda p,r:self.read_lab_project_revision(token,{"project_id":p,"revision":r})
        report=lambda r:self.read_research(token,{"report_id":r})
        result=(engine.prepare(body,project,report) if operation=="prepare"
                else engine.reopen(body["file"],project,report))
        with self.identity.transaction() as c:
            if self.principal(c,token)["uid"]!=owner:raise Denied("authentication_required")
        return result

    def lab_linked_replay_prepare(self,token,body):
        return self._linked_replay(token,"prepare",body)

    def lab_linked_replay_reopen(self,token,body):
        return self._linked_replay(token,"reopen",body)

    def lab_acquired_replay_prepare(self,token,body):
        return self._linked_replay(token,"prepare",body,acquired=True)

    def lab_acquired_replay_reopen(self,token,body):
        return self._linked_replay(token,"reopen",body,acquired=True)

    def lab_portfolio_import(self,token,body):
        from gb_backend.ai.lab_layout import ident,selection
        from gb_backend.ai.research_evidence import canonical
        ids=body["holding_ids"]
        if not isinstance(ids,list) or not 1<=len(ids)<=8:raise ValueError("select one to eight holdings")
        ids=[uuid.UUID(ident(i)) for i in ids]
        if len(set(ids))!=len(ids):raise ValueError("duplicate holding")
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT id,symbol,exchange,quantity,average_price,revision FROM gb_private.manual_holdings
                         WHERE owner_id=:u AND id=ANY(:ids) ORDER BY exchange,symbol""",u=owner,ids=ids).mappings().all()
            if len(rows)!=len(ids):raise Denied("not_found")
        with localcontext() as ctx:
            ctx.prec=48
            costs=[r["quantity"]*r["average_price"] for r in rows];total=sum(costs)
            if total<=0:raise ValueError("invalid holding basis")
            members=[dict(exchange=r["exchange"],symbol=r["symbol"],weight=format((100*v/total).quantize(Decimal("0.01")),"f")) for r,v in zip(rows,costs)]
            # A tiny holding must not silently receive an exaggerated weight.
            members,_=selection("portfolio",members,None)
        evidence=[dict(holding_id=str(r["id"]),symbol=r["symbol"],exchange=r["exchange"],quantity=str(r["quantity"]),
                       average_price=str(r["average_price"]),revision=r["revision"],cost_basis=str(v)) for r,v in zip(rows,costs)]
        from gb_backend.ai.portfolio_book import imported_book,validate_book
        book=validate_book("portfolio",members,imported_book(evidence))
        result=dict(members=members,holdings=evidence,book=book,source="manual_unverified",basis="relative recorded cost basis, rounded to 0.01 percentage point; not current value",
                    live=False,execution_eligible=False)
        return dict(result,evidence_sha256=canonical(result)[1])

    def read_lab_project(self,token,body):
        from gb_backend.ai.lab_layout import ident
        project=uuid.UUID(ident(body["project_id"]))
        with self.workspace(token) as (c,owner):
            row=q(c,"""SELECT name,revision,layout,chart_preferences FROM gb_private.lab_projects
                         WHERE owner_id=:u AND project_id=:p""",u=owner,p=project).mappings().first()
            if row is None:raise Denied("not_found")
        layout=self._authorized_lab_layout(token,row["layout"])
        return dict(project_id=str(project),name=row["name"],revision=row["revision"],
                    layout=layout,chart_preferences=row["chart_preferences"])

    def save_lab_chart_preferences(self,token,body):
        """Save only presentation preferences; never evaluate or publish a layout."""
        from gb_backend.ai.lab_layout import ident
        project=uuid.UUID(ident(body["project_id"]))
        mode,crosshair,timeframe=(body[k] for k in ("mode","crosshair","timeframe"))
        if mode not in ("independent","linked") or type(crosshair) is not bool or type(timeframe) is not bool:
            raise ValueError("invalid chart preferences")
        value=dict(mode=mode,crosshair=crosshair,timeframe=timeframe)
        with self.workspace(token) as (c,owner):
            saved=q(c,"""UPDATE gb_private.lab_projects SET chart_preferences=CAST(:prefs AS jsonb)
                         WHERE owner_id=:u AND project_id=:p RETURNING chart_preferences""",
                    prefs=json.dumps(value),u=owner,p=project).scalar()
            if saved is None:raise Denied("not_found")
        return dict(project_id=str(project),chart_preferences=saved)

    def save_lab_project(self,token,body):
        from gb_backend.ai.lab_layout import ident,label
        project=uuid.UUID(ident(body["project_id"]));name=label(body["name"],60);rev=body["revision"]
        if type(rev) is not int or not 0<=rev<2**53-1:raise ValueError("invalid revision")
        layout=self._authorized_lab_layout(token,body["layout"])
        raw=json.dumps(layout,ensure_ascii=False,allow_nan=False)
        if len(raw.encode())>30000:raise ValueError("project too large")
        with self.workspace(token) as (c,owner):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418702))",u=str(owner))
            if rev==0:
                if q(c,"SELECT count(*) FROM gb_private.lab_projects WHERE owner_id=:u",u=owner).scalar_one()>=12:
                    raise Denied("project_limit")
                new=q(c,"""INSERT INTO gb_private.lab_projects(owner_id,project_id,name,revision,layout)
                      VALUES(:u,:p,:n,1,CAST(:l AS jsonb)) ON CONFLICT DO NOTHING RETURNING revision,chart_preferences""",
                      u=owner,p=project,n=name,l=raw).mappings().first()
            else:
                duplicate=q(c,"""SELECT 1 FROM gb_private.lab_projects WHERE owner_id=:u
                                   AND name=:n AND project_id<>:p""",u=owner,n=name,p=project).scalar()
                if duplicate:raise Denied("project_name_exists")
                if q(c,"SELECT count(*) FROM gb_private.lab_project_revisions WHERE owner_id=:u AND project_id=:p",u=owner,p=project).scalar_one()>=64:
                    raise Denied("project_history_limit")
                # The old revision is captured in the same transaction. A stale
                # write rolls back both the archive and the attempted update.
                q(c,"""INSERT INTO gb_private.lab_project_revisions(owner_id,project_id,revision,name,layout,saved_at)
                      SELECT owner_id,project_id,revision,name,layout,updated_at FROM gb_private.lab_projects
                      WHERE owner_id=:u AND project_id=:p AND revision=:r""",u=owner,p=project,r=rev)
                new=q(c,"""UPDATE gb_private.lab_projects SET revision=revision+1,name=:n,
                           layout=CAST(:l AS jsonb),updated_at=clock_timestamp()
                           WHERE owner_id=:u AND project_id=:p AND revision=:r RETURNING revision,chart_preferences""",
                           u=owner,p=project,n=name,l=raw,r=rev).mappings().first()
            if new is None:raise Denied("stale_or_missing")
        return dict(project_id=str(project),name=name,revision=new["revision"],layout=layout,
                    chart_preferences=new["chart_preferences"])

    def save_lab_layout(self,token,body):
        layout=self._authorized_lab_layout(token,body["layout"]);revision=body["revision"]
        if type(revision) is not int or not 0<=revision<2**53-1:raise ValueError("invalid revision")
        raw=json.dumps(layout,ensure_ascii=False,allow_nan=False)
        if len(raw.encode())>7600:raise ValueError("layout too large")
        with self.workspace(token) as (c,owner):
            if revision==0:
                new=q(c,"""INSERT INTO gb_private.lab_layout(owner_id,revision,layout)
                    VALUES(:u,1,CAST(:l AS jsonb)) ON CONFLICT DO NOTHING RETURNING revision""",u=owner,l=raw).scalar()
            else:
                new=q(c,"""UPDATE gb_private.lab_layout SET revision=revision+1,layout=CAST(:l AS jsonb),updated_at=clock_timestamp()
                    WHERE owner_id=:u AND revision=:r RETURNING revision""",u=owner,l=raw,r=revision).scalar()
            if new is None:raise Denied("stale_or_missing")
        return dict(revision=new,layout=layout)

    def _scan_criteria(self,body):
        from gb_backend.ai.advanced_scan import validate,validate_view,validate_universe
        if not isinstance(body,dict) or set(body)-{"view","timeframe","symbols"}!={"exchange","as_of","filters"} or body["exchange"] not in ("NSE","BSE"):
            raise ValueError("invalid scan scope")
        day=body["as_of"]
        if day is not None:
            if not isinstance(day,str) or iso_day(day)>=dt.datetime.now(IST).date():raise ValueError("historical closed day required")
        criteria=dict(exchange=body["exchange"],as_of=day,filters=validate(body["filters"]))
        if "view" in body:criteria["view"]=validate_view(body["view"])
        if "timeframe" in body:
            if body["timeframe"] not in ("daily","weekly"):raise ValueError("invalid scan timeframe")
            criteria["timeframe"]=body["timeframe"]
        if "symbols" in body:criteria["symbols"]=validate_universe(body["symbols"])
        return criteria

    def _resolve_scan(self,token,body):
        with self.workspace(token) as (c,owner):
            if body["scan_id"] is not None:
                if body["criteria"] is not None:raise ValueError("choose saved or custom scan")
                if not isinstance(body["scan_id"],str):raise ValueError("invalid scan")
                row=q(c,"SELECT criteria FROM gb_private.saved_scans WHERE owner_id=:u AND scan_id=:i AND archived_at IS NULL",
                      u=owner,i=uuid.UUID(body["scan_id"])).scalar()
                if row is None:raise Denied("not_found")
                criteria=self._scan_criteria(row)
            else:criteria=self._scan_criteria(body["criteria"])
        return criteria

    def strategy_setup_scan(self,token,body,*,capture_inputs=False):
        """Saved revision spot-condition research, with no order or run authority."""
        from gb_backend.strategy.revision_review import owned_revision
        from gb_backend.strategy.setup_scan import date_window,scan,normalized,engine_module
        from gb_backend.strategy.setup_contracts import selected_keys
        from .pg_index_minutes import setup_scan_minutes,SOURCE,SOURCES
        with self.workspace(token) as (c,owner):
            saved=owned_revision(c,owner,body["strategy_id"],body["snapshot_hash"])
        start,end=date_window(body["start"],body["end"],dt.datetime.now(IST).date())
        if saved["instrument"]=="MAPPED":
            # This central Dhan archive is an owner/admin Data Centre source,
            # not ordinary Workspace market data. Never attempt local/provider access.
            reader=self._admin_market_reader(token)
            if "context_start" in body or "spot_source" in body:raise Denied("mapped_setup_requires_exact_saved_source")
            from .mapped_setup_archive import read_mapped_setup_archive
            from gb_backend.strategy.setup_mapped_archive import evaluate_mapped
            try:
                binding=saved["settings"]["general"]["mapped_series"]
                data=read_mapped_setup_archive(reader,binding,start,end)
                result=evaluate_mapped(saved,data,start,end)
            except (KeyError,AttributeError,OverflowError,IndexError,TypeError,ValueError):
                raise Denied("mapped_setup_research_unavailable") from None
            self._admin_market_reader(token)
            with self.workspace(token) as (c,owner):
                owned_revision(c,owner,body["strategy_id"],body["snapshot_hash"])
            return (saved,dict(kind="mapped",archive=data),result) if capture_inputs else result
        try:
            source=body.get("spot_source",SOURCE)
            if not isinstance(source,str) or source not in SOURCES:raise ValueError("invalid spot archive source")
            settings=normalized(engine_module(),saved["settings"])
            secondary=settings["general"].get("secondary_index")
            if secondary is not None and source!=SOURCE:raise Denied("paired_setup_requires_legacy_spot_source")
            if "context_start" in body:
                from gb_backend.strategy.setup_context import context_window,scan_context
                from .pg_index_minutes import setup_context_minutes
                context=context_window(body["context_start"],start,end,dt.datetime.now(IST).date())
                if settings["general"].get("secondary_index") is not None:raise Denied("retained_context_requires_single_spot_index")
                if settings["general"]["chart"]=="prem":
                    from gb_backend.strategy.setup_premium_context import premium_context_key,scan_premium_context
                    from .builder_history import read_setup_dataset
                    key=premium_context_key(settings)
                    data,_=read_setup_dataset(self.market_reader,dict(instrument=saved["instrument"],
                        first=context.isoformat(),last=end.isoformat(),spot_source=source,option_archive="upstox_option"),
                        [key],premium_context=True)
                    result=scan_premium_context(saved,data,context,start,end,spot_source=source)
                    if capture_inputs:inputs=dict(kind="premium_context",dataset=data)
                else:
                    archive=setup_context_minutes(self.market_reader,saved["instrument"],context,end,source=source)
                    result=scan_context(saved,archive,context,start,end,spot_source=source)
                    if capture_inputs:inputs=dict(kind="spot_context",archive=archive)
            else:
                data=None
                keys=selected_keys(settings)
                if keys or secondary is not None:
                    # One repeatable-read snapshot, exact primary and secondary
                    # identities, and optional exact selected option keys.
                    from .builder_history import read_setup_dataset
                    data,_=read_setup_dataset(self.market_reader,dict(instrument=saved["instrument"],
                        first=start.isoformat(),last=end.isoformat(),spot_source=source,
                        option_archive="upstox_option" if keys else None),keys,secondary_index=secondary)
                rows=data["spot"] if data is not None else setup_scan_minutes(self.market_reader,saved["instrument"],start,end,**({} if source==SOURCE else {"source":source}))
                result=scan(saved,rows,start,end,contract_data=data if keys else None,
                            secondary_data=data["secondary"] if secondary is not None else None,spot_source=source)
                if capture_inputs:
                    # The exact combined dataset already includes primary and
                    # optional secondary rows; avoid serializing them twice.
                    inputs=dict(kind="session_local",dataset=data) if data is not None else dict(kind="session_local",spot_rows=rows)
        except (KeyError,AttributeError,OverflowError,IndexError,TypeError,ValueError):
            raise Denied("strategy_setup_research_unavailable") from None
        # Reauthorize immediately before releasing private evidence.
        with self.workspace(token) as (c,owner):
            owned_revision(c,owner,body["strategy_id"],body["snapshot_hash"])
        return (saved,inputs,result) if capture_inputs else result

    def strategy_setup_export(self,token,body):
        """Explicit expected receipt identity; no latest substitution or write."""
        from gb_backend.strategy.setup_reproduction import prepare,require_hash
        from gb_backend.strategy.revision_review import owned_revision
        expected=require_hash(body["expected_evidence_sha256"])
        request={k:v for k,v in body.items() if k!="expected_evidence_sha256"}
        saved,inputs,receipt=self.strategy_setup_scan(token,request,capture_inputs=True)
        if receipt["evidence_sha256"]!=expected:raise Denied("setup_research_evidence_changed")
        try:package=prepare(saved,request,inputs,receipt)
        except ValueError as exc:
            if str(exc)=="setup_reproduction_size_limit":raise Denied("setup_reproduction_size_limit") from None
            raise Denied("setup_reproduction_unavailable") from None
        if saved["instrument"]=="MAPPED":self._admin_market_reader(token)
        with self.workspace(token) as (c,owner):
            owned_revision(c,owner,request["strategy_id"],request["snapshot_hash"])
        return package

    def save_scan_result_snapshot(self,token,body):
        from gb_backend.ai.scan_result_snapshot import prepare
        from gb_backend.ai.research_evidence import canonical
        expected=body["expected_page_sha256"]
        if not isinstance(expected,str) or not re.fullmatch("[0-9a-f]{64}",expected):
            raise ValueError("exact scan page hash required")
        with self.workspace(token) as (c,owner):pass
        criteria=self._resolve_scan(token,body)
        page=self._scan_page(token,criteria,body["after"])
        if page["evidence_sha256"]!=expected:raise Denied("scan_changed_refresh")
        report=prepare(page,body["selected_ids"],body["after"])
        raw,digest=canonical(report)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418701))",u=str(owner))
            existing=q(c,"SELECT report_id,created_at FROM gb_private.research_library WHERE owner_id=:u AND digest=:d",u=owner,d=digest).mappings().first()
            if existing is None:
                if q(c,"SELECT count(*) FROM gb_private.research_library WHERE owner_id=:u",u=owner).scalar_one()>=100:
                    raise Denied("research_library_full")
                existing=q(c,"""INSERT INTO gb_private.research_library(owner_id,report_id,digest,report)
                    VALUES(:u,:i,:d,:r) RETURNING report_id,created_at""",u=owner,i=uuid.uuid4(),d=digest,r=raw).mappings().one()
        return dict(report_id=str(existing["report_id"]),evidence_sha256=digest,created_at=existing["created_at"].isoformat(),
                    selected_rows=len(report["bars"]),scan_page_sha256=expected,live=False,execution_eligible=False)

    def lab_scan_dataset_mapping(self,token,body):
        from gb_backend.ai.scan_result_snapshot import mapping
        from gb_backend.ai.lab_layout import selection
        members,_=selection(body["kind"],body["members"],None)
        return mapping(self.read_research(token,{"report_id":body["report_id"]}),members,body["report_sha256"])

    def run_advanced_scan(self,token,body):
        return self._scan_page(token,self._resolve_scan(token,body),body["after"])

    def _scan_page(self,token,criteria,after):
        with self.identity.transaction() as c:self.principal(c,token)
        result=self._scan_page_public(criteria,after)
        with self.identity.transaction() as c:self.principal(c,token)
        return result

    def _scan_page_public(self,criteria,after):
        """Server-internal stored market evaluator; never accepts a caller principal."""
        from gb_backend.ai.advanced_scan import evaluate,VERSION
        from gb_backend.ai.research_evidence import canonical
        from gb_backend.ai.scan_receipts import observation_digest,seal_page
        from gb_backend.ai.workspace_research import weekly_bars
        timeframe=criteria.get("timeframe","daily")
        symbols=criteria.get("symbols",[])
        history_limit=700 if timeframe=="weekly" else 131
        if after is not None and not isinstance(after,str):raise ValueError("invalid cursor")
        cursor=uuid.UUID(after) if after is not None else None
        if self.market_reader is None:raise Denied("market_service_unavailable")
        historical=criteria["as_of"] is not None
        limit=iso_day(criteria["as_of"])+dt.timedelta(days=1) if historical else dt.datetime.now(IST).date()
        cutoff=dt.datetime.combine(limit,dt.time.min,tzinfo=IST) if historical else None
        # One repeatable-read transaction per bounded catalog page. The
        # catalog itself is not historical membership; never imply otherwise.
        with self.market_reader.transaction() as c:
            c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            ids=q(c,"""SELECT instrument_id,symbol,isin FROM gb_market.instruments
                WHERE exchange=:e AND (CAST(:after AS uuid) IS NULL OR instrument_id>:after)
                  AND (NOT :restricted OR symbol=ANY(CAST(:symbols AS text[])))
                ORDER BY instrument_id LIMIT 51""",e=criteria["exchange"],after=cursor,restricted=bool(symbols),symbols=symbols).mappings().all()
            selected=ids[:50]
            grouped={str(r["instrument_id"]):[] for r in selected}
            if selected:
                history=q(c,"""SELECT i.instrument_id,b.* FROM gb_market.instruments i
                    CROSS JOIN LATERAL (
                      SELECT DISTINCT ON (trade_day) trade_day,observed_at,open,high,low,close,volume
                      FROM gb_market.daily_observations WHERE instrument_id=i.instrument_id
                        AND provider='yahoo' AND trade_day<:lim AND observed_at<=now()
                        AND (CAST(:cutoff AS timestamptz) IS NULL OR observed_at<:cutoff)
                      ORDER BY trade_day DESC,observed_at DESC LIMIT :history_limit
                    ) b WHERE i.instrument_id=ANY(:ids) ORDER BY i.instrument_id,b.trade_day""",
                    lim=limit,cutoff=cutoff,history_limit=history_limit,ids=[r["instrument_id"] for r in selected]).mappings().all()
                for r in history:
                    grouped[str(r["instrument_id"])].append(dict(day=r["trade_day"].isoformat(),fetched_at=r["observed_at"].isoformat(),
                        **{k:str(r[k]) if r[k] is not None else None for k in ("open","high","low","close","volume")}))
        items=[];counts=dict(match=0,no_match=0,unknown=0)
        for r in selected:
            ident=str(r["instrument_id"]);rows=grouped[ident]
            if timeframe=="weekly":rows=weekly_bars(rows,limit,len(rows)==history_limit)[-131:]
            inputs=rows if r["isin"] else []
            result=evaluate(inputs,criteria["filters"])
            # The requested day is a cutoff, not proof of a fresh session.
            items.append(dict(result,instrument_id=ident,symbol=r["symbol"],exchange=criteria["exchange"],
                              observation_sha256=observation_digest(inputs)))
            counts[result["state"]]+=1
        # Explicit symbols absent from the catalog are not silently treated as no match.
        missing=sorted(set(symbols)-{r["symbol"] for r in items}) if symbols and cursor is None else []
        return seal_page(dict(criteria=criteria,criteria_sha256=canonical(criteria)[1],method=VERSION,items=items,counts=counts,
                    timeframe=timeframe,missing_catalog_symbols=missing,
                    next=str(selected[-1]["instrument_id"]) if len(ids)>50 else None,scanned=len(items),
                    source="stored_yahoo_daily",live=False,execution_eligible=False,calendar_verified=False,
                    historical_catalog_verified=False,whole_universe_complete=False,
                    page_snapshot_atomic=True,across_pages_snapshot_atomic=False,as_of_cutoff_exclusive=limit.isoformat()))

    def advanced_scan_history(self,token,body):
        """Bounded historical snapshots of the exact same filter; no fills or look-ahead."""
        from gb_backend.ai.research_evidence import canonical
        from gb_backend.ai.advanced_scan import history_window,history_coverage,history_transitions
        from gb_backend.ai.scan_receipts import seal_page
        criteria=self._resolve_scan(token,body)
        start,end=bounds(body["start"],body["end"])
        last,next_start=history_window(start,end)
        pages=[];identity=None;prior=[]
        # One extra bounded read establishes the preceding acquisition cutoff,
        # including the first day of each subsequent date window.
        if start>dt.date.min:
            baseline=self._scan_page(token,{**criteria,"as_of":(start-dt.timedelta(days=1)).isoformat()},body["after"])
            identity=([r["instrument_id"] for r in baseline["items"]],baseline["next"],baseline["missing_catalog_symbols"])
            prior=baseline["items"]
        for offset in range((last-start).days+1):
            day=(start+dt.timedelta(days=offset)).isoformat()
            page=self._scan_page(token,{**criteria,"as_of":day},body["after"])
            key=([r["instrument_id"] for r in page["items"]],page["next"],page["missing_catalog_symbols"])
            if identity is not None and identity!=key:raise Denied("catalog_changed_retry")
            identity=key
            items,transitions=history_transitions(page["items"],prior,day)
            prior=page["items"]
            record=dict(cutoff_day=day,coverage=history_coverage(items,day),**{**page,"items":items},
                        transition_counts=transitions)
            pages.append(seal_page(record))
        # Recheck saved ownership/availability after the bounded batch.
        if self._resolve_scan(token,body)!=criteria:raise Denied("scan_changed_retry")
        receipt=dict(criteria=criteria,criteria_sha256=canonical(criteria)[1],days=pages,
                    next=pages[-1]["next"],window_start=start.isoformat(),window_end=last.isoformat(),
                    range_end=end.isoformat(),next_start=next_start.isoformat() if next_start else None,
                    live=False,execution_eligible=False,across_days_snapshot_atomic=False,
                    method="Historical acquisition-time snapshots; compare adjacent cutoff states. New observation matches require an advancing observation date and a known prior no-match; a completed week or late-acquired day may predate the cutoff. Same-bar revisions and unknown prior conditions remain distinct. Not trades or verified exchange sessions.")
        return seal_page(receipt)

    def save_advanced_scan(self,token,body):
        from gb_backend.ai.research_evidence import canonical
        name=body["name"]
        if not isinstance(name,str) or not 1<=len(name.strip())<=100:raise ValueError("invalid scan name")
        name=name.strip();criteria=self._scan_criteria(body["criteria"]);digest=canonical({"name":name,"criteria":criteria})[1]
        with self.workspace(token) as (c,owner):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418702))",u=str(owner))
            row=q(c,"SELECT scan_id,archived_at FROM gb_private.saved_scans WHERE owner_id=:u AND digest=:d",u=owner,d=digest).mappings().first()
            if row is None:
                if q(c,"SELECT count(*) FROM gb_private.saved_scans WHERE owner_id=:u",u=owner).scalar_one()>=100:
                    raise Denied("scan_library_full")
                ident=uuid.uuid4()
                q(c,"""INSERT INTO gb_private.saved_scans(owner_id,scan_id,name,digest,criteria)
                    VALUES(:u,:i,:n,:d,CAST(:c AS jsonb))""",u=owner,i=ident,n=name,d=digest,c=json.dumps(criteria))
            else:
                if row["archived_at"] is not None:raise Denied("scan_revision_archived")
                ident=row["scan_id"]
        return dict(scan_id=str(ident),name=name,digest=digest,criteria=criteria)

    def saved_scan_alert_list(self,token):
        from .saved_scan_alerts import list_alerts
        return list_alerts(self,token)

    def saved_scan_alert_set(self,token,body):
        from .saved_scan_alerts import set_alert
        return set_alert(self,token,body)

    def configured_alert_rules(self,token):
        from .saved_scan_alerts import configured_rules
        return configured_rules(self,token)

    def configured_alert_create(self,token,body):
        from .saved_scan_alerts import create_rule
        return create_rule(self,token,body)

    def advanced_scan_library(self,token):
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT scan_id,name,digest,criteria,created_at FROM gb_private.saved_scans
                WHERE owner_id=:u AND archived_at IS NULL ORDER BY created_at DESC,scan_id LIMIT 100""",u=owner).mappings().all()
        return dict(items=[dict(r,scan_id=str(r["scan_id"]),created_at=r["created_at"].isoformat()) for r in rows])

    def archive_advanced_scan(self,token,body):
        if not isinstance(body["scan_id"],str):raise ValueError("invalid scan")
        with self.workspace(token) as (c,owner):
            row=q(c,"""UPDATE gb_private.saved_scans SET archived_at=COALESCE(archived_at,clock_timestamp())
                WHERE owner_id=:u AND scan_id=:i RETURNING scan_id""",u=owner,i=uuid.UUID(body["scan_id"])).scalar()
            if row is None:raise Denied("not_found")
        return dict(scan_id=str(row),archived=True)

    def compare_research(self,token,body):
        from gb_backend.ai.research_evidence import relationships
        left,right=body["left"],body["right"]
        for item in (left,right):
            if not isinstance(item,dict) or set(item)!={"symbol","exchange"}:raise ValueError("invalid comparison")
        if left==right:raise ValueError("choose distinct instruments")
        a=self.instrument_research(token,left);b=self.instrument_research(token,right)
        return dict(relationships(a["bars"],b["bars"]),left=left,right=right,
                    left_status=a["status"],right_status=b["status"],source="stored_yahoo_daily",
                    snapshot_atomic=False,corporate_actions_verified=False,calendar_verified=False)

    def save_research(self,token,body):
        from gb_backend.ai.research_evidence import canonical
        selection=body["selection"];expected=body["evidence_sha256"]
        if (not isinstance(selection,dict) or set(selection)!={"symbol","exchange","timeframe","window"}
            or selection["timeframe"] not in ("daily","weekly","monthly","intraday")
            or selection["timeframe"]=="intraday" and selection["exchange"]!="INDEX"
            or not isinstance(expected,str) or not re.fullmatch("[0-9a-f]{64}",expected)):
            raise ValueError("invalid research snapshot")
        # Recompute server-side; never accept a client-provided calculation or market snapshot.
        report=self.workspace_research(token,selection)
        if selection["timeframe"]=="intraday":
            from gb_backend.ai.index_archive_snapshot import KIND
            if (report.get("snapshot_kind")!=KIND or not report.get("chart_minutes")
                    or report.get("point_in_time_verified") is not False):
                raise Denied("not_found")
            if report.get("snapshot_saveable") is not True:raise ValueError("report too large")
        elif not report.get("instrument") or not report["bars"]:raise Denied("not_found")
        digest=report.pop("evidence_sha256")
        raw,actual=canonical(report)
        if digest!=expected or actual!=expected:raise Denied("research_changed_refresh")
        if len(raw.encode("utf-8"))>524288:raise ValueError("report too large")
        with self.workspace(token) as (c,owner):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418701))",u=str(owner))
            existing=q(c,"SELECT report_id,created_at FROM gb_private.research_library WHERE owner_id=:u AND digest=:d",u=owner,d=digest).mappings().first()
            if existing is None:
                if q(c,"SELECT count(*) FROM gb_private.research_library WHERE owner_id=:u",u=owner).scalar_one()>=100:
                    raise Denied("research_library_full")
                existing=q(c,"""INSERT INTO gb_private.research_library(owner_id,report_id,digest,report)
                    VALUES(:u,:i,:d,:r) RETURNING report_id,created_at""",u=owner,i=uuid.uuid4(),d=digest,r=raw).mappings().one()
        return dict(report_id=str(existing["report_id"]),evidence_sha256=digest,created_at=existing["created_at"].isoformat())

    def research_library(self,token):
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT report_id,digest,created_at,report::jsonb->>'symbol' AS symbol,
                report::jsonb->>'exchange' AS exchange,report::jsonb->>'timeframe' AS timeframe,
                report::jsonb->>'as_of' AS as_of,report::jsonb->>'snapshot_kind' AS snapshot_kind,
                report::jsonb->'source_scope'->>'expiry' AS option_expiry,
                report::jsonb->'source_scope'->>'day' AS option_day FROM gb_private.research_library
                WHERE owner_id=:u ORDER BY created_at DESC,report_id LIMIT 100""",u=owner).mappings().all()
        items=[]
        for r in rows:
            item=dict(r,report_id=str(r["report_id"]),created_at=r["created_at"].isoformat())
            if item.pop("snapshot_kind")!="option_archive_snapshot_v1":
                item.pop("option_expiry");item.pop("option_day")
            items.append(item)
        return dict(items=items,private=True)

    def share_research(self,token,body):
        from desk_auth import username
        from gb_backend.ai.lab_layout import ident
        report=uuid.UUID(ident(body["report_id"]));name=username(body["recipient"])
        with self.identity.transaction() as identity:
            actor=self.principal(identity,token)
            recipient=q(identity,"SELECT uid FROM gb_identity.users WHERE username=:n AND active FOR SHARE",n=name).scalar()
            if recipient is None or recipient==actor["uid"]:raise Denied("not_found")
            with self.workspaces.workspace(actor["uid"]) as c:
                owner=actor["uid"]
                if not q(c,"SELECT 1 FROM gb_private.research_library WHERE owner_id=:u AND report_id=:r",u=owner,r=report).scalar():
                    raise Denied("not_found")
                q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:k,0))",k="research-share:"+str(owner))
                row=q(c,"""SELECT share_id,expires_at FROM gb_private.research_shares
                    WHERE owner_id=:u AND report_id=:r AND recipient_id=:v AND revoked_at IS NULL
                    AND expires_at>clock_timestamp()""",u=owner,r=report,v=recipient).mappings().first()
                if row is None:
                    if q(c,"SELECT count(*) FROM gb_private.research_shares WHERE owner_id=:u",u=owner).scalar_one()>=256:
                        raise Denied("research_share_history_limit")
                    row=q(c,"""INSERT INTO gb_private.research_shares(share_id,owner_id,report_id,recipient_id,expires_at)
                        VALUES(:s,:u,:r,:v,statement_timestamp()+interval '23 hours 59 minutes')
                        RETURNING share_id,expires_at""",s=uuid.uuid4(),u=owner,r=report,v=recipient).mappings().one()
        return dict(share_id=str(row["share_id"]),report_id=str(report),recipient=name,
                    expires_at=row["expires_at"].isoformat(),permission="read_only")

    def research_shares(self,token):
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT s.share_id,s.report_id,s.owner_id,s.recipient_id,s.created_at,s.expires_at,s.revoked_at,
                    l.report::jsonb->>'symbol' AS symbol,l.report::jsonb->>'exchange' AS exchange,l.digest
                FROM gb_private.research_shares s JOIN gb_private.research_library l
                  ON l.owner_id=s.owner_id AND l.report_id=s.report_id
                WHERE (s.owner_id=:u OR s.recipient_id=:u) AND s.revoked_at IS NULL
                  AND s.expires_at>clock_timestamp() ORDER BY s.created_at DESC LIMIT 256""",u=owner).mappings().all()
        items=[dict(share_id=str(r["share_id"]),report_id=str(r["report_id"]),symbol=r["symbol"],exchange=r["exchange"],
                    evidence_sha256=r["digest"],created_at=r["created_at"].isoformat(),expires_at=r["expires_at"].isoformat(),
                    recipient_id=str(r["recipient_id"]),permission="read_only",direction="outgoing" if r["owner_id"]==owner else "incoming") for r in rows]
        return dict(items=items)

    def revoke_research_share(self,token,body):
        from gb_backend.ai.lab_layout import ident
        share=uuid.UUID(ident(body["share_id"]))
        with self.workspace(token) as (c,owner):
            changed=q(c,"""UPDATE gb_private.research_shares SET revoked_at=clock_timestamp()
                WHERE share_id=:s AND owner_id=:u AND revoked_at IS NULL RETURNING share_id""",s=share,u=owner).scalar()
            if changed is None:raise Denied("not_found")
        return dict(share_id=str(share),revoked=True)

    def read_shared_research(self,token,body):
        from gb_backend.ai.lab_layout import ident
        from gb_backend.ai.research_evidence import canonical
        share=uuid.UUID(ident(body["share_id"]))
        with self.workspace(token) as (c,viewer):
            row=q(c,"""SELECT l.report,l.digest,l.created_at,s.report_id,s.expires_at
                FROM gb_private.research_shares s JOIN gb_private.research_library l
                  ON l.owner_id=s.owner_id AND l.report_id=s.report_id
                WHERE s.share_id=:s AND s.recipient_id=:u AND s.revoked_at IS NULL
                  AND s.expires_at>clock_timestamp()""",s=share,u=viewer).mappings().first()
            if row is None:raise Denied("not_found")
        report=json.loads(row["report"])
        if canonical(report)[1]!=row["digest"]:raise Denied("research_integrity_failure")
        # Recheck current session and revocation after decoding the receipt.
        with self.workspace(token) as (c,after):
            if after!=viewer or not q(c,"""SELECT 1 FROM gb_private.research_shares
                WHERE share_id=:s AND recipient_id=:u AND revoked_at IS NULL AND expires_at>clock_timestamp()""",
                s=share,u=viewer).scalar():raise Denied("not_found")
        return dict(share_id=str(share),report_id=str(row["report_id"]),evidence_sha256=row["digest"],
                    created_at=row["created_at"].isoformat(),expires_at=row["expires_at"].isoformat(),
                    report=report,permission="read_only",live=False,execution_eligible=False)

    def lab_option_term_compare(self,token,body):
        from gb_backend.ai.retained_option_term_compare import compare
        with self.workspace(token) as (c,owner):pass
        result=compare(body,lambda rid:self.read_research(token,{"report_id":rid}))
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
        return result

    def read_research(self,token,body):
        from gb_backend.ai.research_evidence import canonical
        if not isinstance(body["report_id"],str):raise ValueError("invalid report id")
        ident=uuid.UUID(body["report_id"])
        with self.workspace(token) as (c,owner):
            row=q(c,"""SELECT report,digest,created_at FROM gb_private.research_library
                WHERE owner_id=:u AND report_id=:i""",u=owner,i=ident).mappings().first()
            if row is None:raise Denied("not_found")
        report=json.loads(row["report"])
        if canonical(report)[1]!=row["digest"]:raise Denied("research_integrity_failure")
        return dict(report_id=str(ident),evidence_sha256=row["digest"],created_at=row["created_at"].isoformat(),
                    report=report,canonical_json=row["report"],private=True)

    def instrument_research(self,token,body,*,history_limit=MAX_BARS,through_day=None,include_facts=False,
                            include_financial_history=False,include_calendar=False,include_reviewed_actions=False):
        with self.identity.transaction() as c:
            actor=self.principal(c,token)
            if include_reviewed_actions and actor["role"]!="owner":raise Denied("forbidden")
            owner=actor["uid"]
        result=self._stored_instrument_research(body,history_limit=history_limit,through_day=through_day,
                    include_facts=include_facts,include_financial_history=include_financial_history,include_calendar=include_calendar,
                    include_reviewed_actions=include_reviewed_actions)
        # Even a warm or restart-cache hit is not a capability: reauthorize
        # before releasing the canonical retained evidence to the caller.
        with self.identity.transaction() as c:
            actor=self.principal(c,token)
            if actor["uid"]!=owner:raise Denied("stale_or_missing")
            if include_reviewed_actions and actor["role"]!="owner":raise Denied("forbidden")
        return result

    def _stored_instrument_research(self,body,*,history_limit=MAX_BARS,through_day=None,include_facts=False,
                                    include_financial_history=False,today=None,include_calendar=False,include_reviewed_actions=False):
        """Server-only market reader; reviewed action archive flag requires owner gate upstream."""
        if history_limit not in (MAX_BARS,MAX_HISTORY,MAX_REGIME_BARS):raise ValueError('invalid history limit')
        today=today or dt.datetime.now(IST).date()
        symbol,exchange=body["symbol"],body["exchange"]
        if not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",symbol) or exchange not in ("NSE","BSE"):
            raise Denied("invalid_instrument")
        if self.market_reader is None:raise Denied("market_service_unavailable")
        result={"symbol":symbol,"exchange":exchange,"source":"stored_yahoo_daily",
                "live":False,"execution_eligible":False,"broker_mapping_verified":False,
                "session_coverage_verified":False,"corporate_actions_verified":False,
                "ai_status":"not_connected","fundamentals_status":"unavailable",
                "derivatives_status":"unavailable","bars":[],"instrument":None}
        with self.market_reader.transaction() as c:
            c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            # Resolve current observed catalog symbol, not a stale immutable
            # creation label. Historical as-of reads use only snapshots known
            # by that date; when absent, retain the legacy exact-label scope.
            matches=q(c,"""SELECT i.instrument_id,i.isin FROM gb_market.instruments i
                LEFT JOIN LATERAL (SELECT symbol,active FROM gb_market.universe_observations
                    WHERE instrument_id=i.instrument_id AND observed_day<=:catalog_day
                    ORDER BY observed_day DESC LIMIT 1) u ON true
                WHERE i.exchange=:e AND coalesce(u.symbol,i.symbol)=:s LIMIT 2""",
                e=exchange,s=symbol,catalog_day=through_day or today).mappings().all()
            if len(matches)!=1 or matches[0]["isin"] is None:
                result["status"]="ambiguous_catalog" if len(matches)>1 else "catalog_unavailable"
                return result
            match=matches[0]
            result["instrument"]={"id":str(match["instrument_id"]),"isin":match["isin"]}
            if include_facts:
                result["facts"]=financial_facts.latest_facts(c,match["instrument_id"],through_day=through_day)
            if include_financial_history:
                result["financial_history"]=financial_facts.research_history(c,match["instrument_id"],through_day=through_day)
            # A historical query uses both the trading day and the recorded
            # observation timestamp, so a later correction cannot enter the sample.
            day_limit=today if through_day is None else through_day+dt.timedelta(days=1)
            cutoff=dt.datetime.combine(day_limit,dt.time.min,tzinfo=IST)
            rows=q(c,"""SELECT DISTINCT ON (d.trade_day) d.trade_day,d.observed_at,d.open,d.high,d.low,d.close,d.volume,
                  f.adjusted_close,f.dividends,f.stock_splits,b.basis
                FROM gb_market.daily_observations d LEFT JOIN gb_market.daily_source_fields f
                USING(instrument_id,trade_day,provider,observed_at)
                LEFT JOIN gb_market.daily_price_basis b USING(instrument_id,trade_day,provider,observed_at)
                WHERE d.instrument_id=:i AND d.provider='yahoo'
                  AND d.trade_day<:day_limit AND d.observed_at<=now()
                  AND (CAST(:cutoff AS timestamptz) IS NULL OR d.observed_at<:cutoff)
                ORDER BY d.trade_day DESC,d.observed_at DESC LIMIT :n""",
                i=match["instrument_id"],day_limit=day_limit,cutoff=cutoff if through_day else None,n=history_limit).mappings().all()
            if include_reviewed_actions:
                from .reviewed_action_history import read_reviewed_actions
                action_cutoff=cutoff if through_day else c.execute(text("SELECT transaction_timestamp()")).scalar_one()
                result["reviewed_actions"]=read_reviewed_actions(c,exchange,symbol,rows[-1]["trade_day"] if rows else None,
                    rows[0]["trade_day"] if rows else None,action_cutoff)
            if rows and include_calendar:
                from .market_inspector import calendar_rows
                from gb_backend.market_data.chart_sessions import reviewed_calendar_day
                from gb_backend.ai.workspace_research import period_end,period_start
                oldest,newest=rows[-1]["trade_day"],rows[0]["trade_day"]
                first=max(min(period_start(oldest,"weekly"),period_start(oldest,"monthly")),
                          day_limit-dt.timedelta(days=366*6))
                last=min(day_limit-dt.timedelta(days=1),max(
                    period_end(period_start(newest,"weekly"),"weekly"),
                    period_end(period_start(newest,"monthly"),"monthly"))-dt.timedelta(days=1))
                segment=f"{exchange}_EQ"
                reviewed={}
                if first<=last:
                    evidence=calendar_rows(c,first.isoformat(),last.isoformat())
                    for (lane,day) in evidence:
                        if lane==segment:
                            reviewed[day]=reviewed_calendar_day(evidence,segment,day)
                result["reviewed_calendar"]=reviewed

        bars=[{"day":x["trade_day"].isoformat(),"fetched_at":x["observed_at"].isoformat(),
               **{k:str(x[k]) for k in ("open","high","low","close")},
               "volume":str(x["volume"]) if x["volume"] is not None else None,
               "price_basis":x["basis"] or "unknown",
               **{k:str(x[k]) if x[k] is not None else None for k in ("adjusted_close","dividends","stock_splits")}}
              for x in reversed(rows)]
        from gb_backend.ai.prepared_math import prepared_daily_metrics,prepared_chart_sma
        sample=bars[-MAX_BARS:]
        prepared=dict(metrics=prepared_daily_metrics(sample),chart_sma=prepared_chart_sma(sample))
        result.update(bars=bars,status="stored_history" if bars else "no_history",
                      price_basis=(bars[0]["price_basis"] if bars and len({b["price_basis"] for b in bars})==1 else "mixed" if bars else "unknown"),
                      explicit_price_basis_observations=sum(b["price_basis"]!="unknown" for b in bars),
                      adjusted_close_observations=sum(b["adjusted_close"] is not None for b in bars),
                      adjusted_prices_reconstructed=False,**prepared)
        return result

    def builder_history(self,token,body):
        """Authenticated research input; no administration or execution capability."""
        from .builder_history import read_dataset
        # Hold the authenticated identity scope during the bounded read.
        # This API exposes only the input receipt, not a global database audit
        # or a new strategy engine.
        with self.identity.transaction() as c:
            self.principal(c,token)
            if self.market_reader is None:raise Denied("market_service_unavailable")
            _,receipt=read_dataset(self.market_reader,body)
            return receipt

    def _admin_market_reader(self,token):
        with self.identity.transaction() as c:
            if self.principal(c,token)["role"]!="owner":raise Denied("forbidden")
        if self.market_reader is None:raise Denied("market_service_unavailable")
        return self.market_reader

    def market_status(self,token):
        reader=self._admin_market_reader(token)
        result=coverage(reader)
        self._admin_market_reader(token)
        return result

    def market_archive_dates(self,token):
        reader=self._admin_market_reader(token)
        result=archive_dates(reader)
        self._admin_market_reader(token)
        return result

    def data_scheduler_status(self,token):
        from .market_inspector import scheduler_status
        with self.identity.transaction() as c:
            if self.principal(c,token)["role"]!="owner":raise Denied("forbidden")
            return scheduler_status()

    def data_scheduler_control(self,token,body):
        from .market_inspector import scheduler_control
        request_id=str(uuid.uuid4())
        try:
            with self.mutate() as c:
                actor=self.principal(c,token)
                if actor["role"]!="owner":raise Denied("forbidden")
                if (not isinstance(body,dict) or set(body)!={"action"}
                        or body["action"] not in ("start","pause","resume")):
                    raise Denied("invalid_scheduler_action")
                action=body["action"]
                self.audit(c,actor["uid"],"central_scheduler_request",request_id+":"+action)
        except SQLAlchemyError:
            raise Denied("scheduler_audit_unavailable") from None

        # The authorization is durable before touching the host. Recheck the
        # active owner under the existing lock before applying the request.
        result=None
        blocked=None
        try:
            with self.mutate() as c:
                actor=self.principal(c,token)
                if actor["role"]!="owner":raise Denied("forbidden")
                try:
                    result=scheduler_control(None,action)
                except ValueError as exc:
                    code=str(exc)
                    blocked=code if code in {"resume_required","scheduler_busy","legacy_scheduler_running",
                        "archive_paused","low_storage","scheduler_start_unavailable","scheduler_state_unavailable"} else "scheduler_state_unavailable"
                self.audit(c,actor["uid"],"central_scheduler_result",
                           request_id+":"+(result["result"] if result is not None else blocked))
        except SQLAlchemyError:
            if result is not None:
                # The filesystem/process operation cannot be rolled back with
                # PostgreSQL. Return what happened and avoid inviting a retry.
                return dict(result,request_id=request_id,audit_state="request_recorded_outcome_unavailable")
            if blocked is None:
                raise Denied("scheduler_audit_unavailable") from None
        if blocked is not None:
            raise Denied(blocked)
        return dict(result,request_id=request_id,audit_state="recorded")

    def market_reference_status(self,token):
        from .market_inspector import overview
        result=overview(self._admin_market_reader(token))
        self._admin_market_reader(token)
        return result

    def instrument_catalog(self,token,as_of_date,include_delisted=False):
        result=instrument_catalog(self._admin_market_reader(token),as_of_date,include_delisted)
        self._admin_market_reader(token)
        return result

    def instrument_history(self,token,instrument_id,**pagination):
        result=instrument_history(self._admin_market_reader(token),instrument_id,**pagination)
        self._admin_market_reader(token)
        return result

    def market_inspection(self,token,body):
        from .market_inspector import inspect
        result=inspect(self._admin_market_reader(token),body)
        self._admin_market_reader(token)
        return result

    def _derivative_archive_read(self,token,fn,*args):
        reader=self._admin_market_reader(token)
        result=fn(reader,*args)
        self._admin_market_reader(token)
        return result

    def derivative_archive_status(self,token):
        from .derivative_reader import overview
        return self._derivative_archive_read(token,overview)

    def derivative_archive_catalog(self,token,body):
        from .derivative_reader import catalog
        return self._derivative_archive_read(token,catalog,body)

    def derivative_archive_inspect(self,token,body):
        from .derivative_reader import inspect
        return self._derivative_archive_read(token,inspect,body)

    def derivative_archive_bars(self,token,body):
        from .derivative_reader import bars
        return self._derivative_archive_read(token,bars,body)

    def derivative_archive_receipt(self,token,body):
        from .derivative_reader import receipt
        return self._derivative_archive_read(token,receipt,body)

    def market_action_search(self,token,body):
        from .market_inspector import action_search
        result=action_search(self._admin_market_reader(token),body)
        self._admin_market_reader(token)
        return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["plan","apply"])
    p.add_argument("--kind",required=True,choices=["catalog","daily","financial"])
    p.add_argument("--db",type=Path,required=True);p.add_argument("--isin",action="append",default=[])
    p.add_argument("--from",dest="start");p.add_argument("--to",dest="end")
    p.add_argument("--expected-sha256");p.add_argument("--confirm-dev",action="store_true");p.add_argument("--directory",type=Path);p.add_argument("--port",type=int,default=5433)
    a=p.parse_args()
    if a.mode=="apply" and not(a.confirm_dev and a.expected_sha256):p.error("apply requires --confirm-dev and --expected-sha256")
    pool=None
    try:
        plan=read_plan(a.db,a.kind,a.isin,a.start,a.end)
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
        print("MARKET IMPORT FAILED:",type(exc).__name__,file=sys.stderr);return 1
    finally:
        if pool:pool.dispose()
    return 0

if __name__=="__main__":raise SystemExit(main())

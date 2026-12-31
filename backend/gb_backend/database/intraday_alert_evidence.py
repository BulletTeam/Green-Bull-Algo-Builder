"""Bounded, informational equity minute alert evidence from canonical PostgreSQL.

Only named NSE/BSE equities, exact Upstox day mapping and provider-final
observations are admitted. No index, sampled quote, provider request or trading
authority. Require a complete reviewed elapsed grid, not a recent-looking row.
"""
from datetime import datetime, timedelta
from decimal import Decimal, DecimalException
import re, uuid
from zoneinfo import ZoneInfo
from sqlalchemy import text
from gb_backend.ai.advanced_scan import evaluate, VERSION, validate
from gb_backend.ai.research_evidence import canonical
from gb_backend.database.market_inspector import calendar_rows
from gb_backend.market_data.chart_sessions import reviewed_calendar_day

IST=ZoneInfo("Asia/Kolkata")
HASH=re.compile(r"[a-f0-9]{64}")
ISIN=re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
SOURCE="stored_upstox_equity_provider_final"
FIELDS=("open","high","low","close","volume")
MAX_MINUTES=1440

def literal_condition(criteria):
    f=criteria.get("filters")
    if not isinstance(f,dict) or set(f)!={"left","op","right"}:return False
    left,right=f["left"],f["right"]
    if (not isinstance(left,dict) or set(left)!={"field","offset"} or left["field"] not in FIELDS
            or type(left["offset"]) is not int or left["offset"]!=0 or not isinstance(right,dict)
            or set(right)!={"number"}):return False
    try:return validate(f)==f
    except (ValueError,TypeError,KeyError):return False

def unavailable(criteria,now,reason="reviewed_minute_unavailable"):
    day=now.astimezone(IST).date().isoformat()
    return dict(state="unavailable",reason=reason,source=SOURCE,timeframe="intraday",
                interval_seconds=60,trade_day=day,observed_day=None,observed_minute=None,
                criteria_sha256=canonical(criteria)[1],items=[],calendar=None,live=False,execution_eligible=False)

def _stamp(value):
    if not isinstance(value,str):raise ValueError("invalid timestamp")
    stamp=datetime.fromisoformat(value)
    if stamp.utcoffset() is None:raise ValueError("aware timestamp required")
    return stamp

def _grid(row,day,now):
    if row["status"]!="open":return []
    segment=row["segment"]
    checked=reviewed_calendar_day({(segment,day):row},segment,day)
    review=checked["source_review"]
    if (checked!=row or row["status"]!="open" or not isinstance(review,dict)
            or not HASH.fullmatch(str(row.get("batch_digest","")))
            or not HASH.fullmatch(str(row.get("evidence_digest","")))
            or not review["valid_from"]<=day<=review["valid_through"]
            or _stamp(review["fetched_at"])>now):return []
    start=datetime.combine(now.astimezone(IST).date(),datetime.min.time(),tzinfo=IST)
    grid=[];last=-1
    for a,b in row["spans"]:
        if not 0<=a<b<1440 or a<last:return []
        last=b
        for m in range(a,b):
            slot=start+timedelta(minutes=m)
            if slot+timedelta(seconds=65)<=now:grid.append((slot,a))
    return grid

def intraday_receipt(criteria,data,now):
    result=unavailable(criteria,now)
    try:
        symbols=criteria.get("symbols");exchange=criteria.get("exchange");day=result["trade_day"]
        if (criteria.get("timeframe")!="intraday" or criteria.get("as_of") is not None
                or exchange not in ("NSE","BSE") or not isinstance(symbols,list) or len(symbols)!=1
                or not literal_condition(criteria) or not isinstance(data,dict)
                or data.get("source")!=SOURCE or data.get("trade_day")!=day or data.get("symbol")!=symbols[0]
                or data.get("exchange")!=exchange or data.get("live") is not False
                or data.get("execution_eligible") is not False):return result
        ident=data["instrument"];instrument=str(uuid.UUID(ident["instrument_id"]))
        if (instrument!=ident["instrument_id"] or not ISIN.fullmatch(ident["isin"]) or ident["kind"]!="equity"
                or ident["segment"]!=exchange+"_EQ" or ident["source_key"]!=ident["segment"]+"|"+ident["isin"]
                or not HASH.fullmatch(ident["identity_digest"]) or not HASH.fullmatch(ident["mapping_digest"])):return result
        calendar=data["calendar"]
        if calendar["segment"]!=ident["segment"] or calendar["trade_day"]!=day:return result
        grid=_grid(calendar,day,now)
        rows=data["rows"]
        if not grid or len(grid)>MAX_MINUTES or not isinstance(rows,list) or len(rows)!=len(grid):
            return result
        suffix=[];raw=[]
        for (slot,span),row in zip(grid,rows):
            if (_stamp(row["minute_start"])!=slot or row["revision_ties"]!=1
                    or row["finality"]!="provider_final" or not HASH.fullmatch(row["source_digest"])
                    or not slot+timedelta(minutes=1)<=_stamp(row["observed_at"])<=now):return result
            o,h,l,c=(Decimal(str(row[k])) for k in ("open","high","low","close"))
            if any(not v.is_finite() or v<=0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:return result
            if row["volume"] is not None:
                volume=Decimal(str(row["volume"]))
                if not volume.is_finite() or volume<0 or volume!=volume.to_integral_value():return result
            raw.append(row)
            if span==grid[-1][1]:suffix.append({k:row[k] for k in FIELDS})
        latest=rows[-1];digest=canonical(dict(instrument=ident,calendar=calendar,rows=raw))[1]
        result.update(calendar=calendar,observed_day=day,observed_minute=latest["minute_start"],
            expected_minutes=len(grid),observed_minutes=len(rows),span_minutes=len(suffix),input_sha256=digest,method=VERSION)
        evaluation=evaluate(suffix,criteria["filters"],intraday_price_only=True)
        conditions=evaluation.get("conditions")
        if (evaluation.get("state") not in ("match","no_match") or not isinstance(conditions,list) or len(conditions)!=1
                or conditions[0].get("left_operand")!=criteria["filters"]["left"]
                or conditions[0].get("right_operand")!=criteria["filters"]["right"]
                or conditions[0].get("op")!=criteria["filters"]["op"]
                or conditions[0].get("matched") is not (evaluation["state"]=="match")):
            result["reason"]="condition_history_unavailable";return result
        result.update(state=evaluation["state"],reason=None,items=[dict(instrument_id=instrument,symbol=symbols[0],
            exchange=exchange,day=day,minute_start=latest["minute_start"],fetched_at=latest["observed_at"],
            source_digest=latest["source_digest"],identity_digest=ident["identity_digest"],mapping_digest=ident["mapping_digest"],
            observation_sha256=digest,state=evaluation["state"],conditions=conditions)])
        return result
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,DecimalException,OverflowError):return result

def read_equity_minutes(pool,criteria,now):
    """Exact current-day canonical mapping and bounded elapsed-grid read."""
    exchange=criteria["exchange"];symbol=criteria["symbols"][0]
    day=now.astimezone(IST).date().isoformat();segment=exchange+"_EQ"
    if pool is None or pool.service!="reader" or exchange not in ("NSE","BSE"):return {}
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        c.exec_driver_sql("SET LOCAL statement_timeout='3s'")
        calendar=reviewed_calendar_day(calendar_rows(c,day,day),segment,day)
        if not _grid(calendar,day,now):return {}
        # Resolve the symbol BEFORE joining mappings: two catalog identities
        # must not silently become one because only one has today's mapping.
        instruments=c.execute(text("""SELECT instrument_id,isin FROM gb_market.instruments
            WHERE exchange=:exchange AND symbol=:symbol LIMIT 2"""),dict(exchange=exchange,symbol=symbol)).mappings().all()
        if len(instruments)!=1:return {}
        ins=instruments[0]
        identity=c.execute(text("""SELECT t.kind,t.segment,t.identity_digest,m.source_key,m.mapping_digest
            FROM gb_market.minute_instrument_terms t JOIN gb_market.minute_source_mapping m USING(instrument_id,segment)
            WHERE t.instrument_id=:i AND t.kind='equity' AND t.segment=:segment
              AND m.trade_day=:day AND m.provider='upstox'"""),dict(i=ins["instrument_id"],segment=segment,day=day)).mappings().all()
        if len(identity)!=1:return {}
        rows=c.execute(text("""SELECT DISTINCT ON (o.minute_start)
               o.minute_start,o.observed_at,o.source_digest,o.finality,o.open,o.high,o.low,o.close,o.volume,
               count(*) OVER (PARTITION BY o.minute_start,o.observed_at) AS revision_ties
            FROM gb_market.minute_observations o
            WHERE o.instrument_id=:i AND o.segment=:segment AND o.trade_day=:day
              AND o.provider='upstox' AND o.source_key=:key AND o.finality='provider_final'
              AND o.minute_start+interval '65 seconds'<=:asof AND o.observed_at<=:asof
            ORDER BY o.minute_start,o.observed_at DESC,o.source_digest DESC LIMIT 1441"""),
            dict(i=ins["instrument_id"],segment=segment,day=day,key=identity[0]["source_key"],asof=now)).mappings().all()
    def observation(row):
        return {**{k:str(row[k]) if row[k] is not None else None for k in FIELDS},
            **{k:row[k].astimezone(IST).isoformat() for k in ("minute_start","observed_at")},
            **{k:row[k] for k in ("source_digest","finality","revision_ties")}}
    return dict(source=SOURCE,exchange=exchange,symbol=symbol,trade_day=day,live=False,execution_eligible=False,
                instrument=dict(identity[0],instrument_id=str(ins["instrument_id"]),isin=ins["isin"]),
                calendar=calendar,rows=[observation(r) for r in rows])

"""Strict weekly alert evidence from canonical retained daily/calendar snapshots.

The research chart's observed-only weekly projection is not trigger evidence.
Use the already shared reviewed-period projector, contiguous history and
advanced scan evaluator; no provider, order or transport calls.
"""
from datetime import date,datetime,timedelta
from decimal import Decimal,DecimalException
from zoneinfo import ZoneInfo
import re,uuid

from gb_backend.ai.advanced_scan import evaluate,VERSION
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import observation_digest
from gb_backend.ai.workspace_research import completed_periods,contiguous_period_suffix,period_start
from gb_backend.market_data.chart_sessions import reviewed_calendar_day

IST=ZoneInfo("Asia/Kolkata")
HASH=re.compile(r"^[0-9a-f]{64}$")
MAX_INPUTS=1000
MAX_WEEKS=131

def unavailable(criteria,now,reason="reviewed_week_unavailable"):
    today=now.astimezone(IST).date()
    end=period_start(today,"weekly")
    first=end-timedelta(days=7)
    return dict(state="unavailable",reason=reason,source="stored_yahoo_daily",timeframe="weekly",
        week_start=first.isoformat(),week_end_exclusive=end.isoformat(),calendar=None,observed_day=None,
        criteria_sha256=canonical(criteria)[1],items=[],live=False,execution_eligible=False)

def _stamp(value):
    if not isinstance(value,str):raise ValueError("invalid acquisition")
    stamp=datetime.fromisoformat(value)
    if stamp.utcoffset() is None:raise ValueError("aware acquisition required")
    return stamp

def _qualified_week(period,raw,calendar,segment,now):
    first=date.fromisoformat(period["period_start"])
    end=date.fromisoformat(period["period_end"])
    if first.weekday()!=0 or end-first!=timedelta(days=7):return None
    keys=[(first+timedelta(days=i)).isoformat() for i in range(7)]
    reviewed=[];required=[]
    for key in keys:
        r=calendar.get(key)
        if (not isinstance(r,dict) or r.get("segment")!=segment or r.get("trade_day")!=key
                or r.get("status") not in ("open","closed")
                or not HASH.fullmatch(str(r.get("batch_digest",""))) or not HASH.fullmatch(str(r.get("evidence_digest","")))):
            return None
        if reviewed_calendar_day({(segment,key):r},segment,key)!=r:return None
        review=r.get("source_review")
        if (not isinstance(review,dict) or not review.get("valid_from")<=key<=review.get("valid_through")
                or _stamp(review.get("fetched_at"))>now):
            return None
        spans=r.get("spans")
        if r["status"]=="open":
            if not isinstance(spans,list) or not spans:return None
            last=-1
            for span in spans:
                if (not isinstance(span,(list,tuple)) or len(span)!=2 or any(type(v) is not int for v in span)
                        or not 0<=span[0]<span[1]<1440 or span[0]<last):return None
                last=span[1]
            required.append(key)
        elif spans!=[]:return None
        reviewed.append(r)
    if not required or [b["day"] for b in raw]!=required:return None
    for b in raw:
        day=b["day"]
        if b.get("price_basis")!="auto_adjust_false":return None
        close=datetime.combine(date.fromisoformat(day),datetime.min.time(),tzinfo=IST)+timedelta(minutes=calendar[day]["spans"][-1][1])
        fetched=_stamp(b.get("fetched_at"))
        if not close<=fetched<=now:return None
        o,h,l,c=(Decimal(str(b[k])) for k in ("open","high","low","close"))
        if any(not x.is_finite() or x<=0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:return None
        if b.get("volume") is not None:
            v=Decimal(str(b["volume"]))
            if not v.is_finite() or v<0 or v!=v.to_integral_value():return None
    if (period.get("day")!=required[-1] or period.get("expected_sessions")!=len(required)
            or period.get("source_bars")!=len(required) or period.get("coverage_state")!="complete_reviewed_sessions"
            or period.get("calendar_evidence_sha256")!=canonical(reviewed)[1]
            or period.get("observation_evidence_sha256")!=canonical(raw)[1]):return None
    return reviewed

def weekly_receipt(criteria,data,now):
    receipt=unavailable(criteria,now)
    try:
        symbols=criteria.get("symbols")
        if (criteria.get("timeframe")!="weekly" or criteria.get("as_of") is not None
                or not isinstance(symbols,list) or len(symbols)!=1
                or not isinstance(data,dict) or data.get("symbol")!=symbols[0]
                or data.get("exchange")!=criteria.get("exchange") or data.get("source")!="stored_yahoo_daily"
                or data.get("status")!="stored_history" or data.get("live") is not False
                or data.get("execution_eligible") is not False):return receipt
        instrument=data.get("instrument")
        if (not isinstance(instrument,dict) or not isinstance(instrument.get("isin"),str)
                or len(instrument["isin"])!=12):return receipt
        ident=str(uuid.UUID(instrument["id"]))
        if ident!=instrument["id"]:return receipt
        rows=data.get("bars");calendar=data.get("reviewed_calendar")
        if not isinstance(rows,list) or not 1<=len(rows)<=MAX_INPUTS or not isinstance(calendar,dict):return receipt
        by_period={};previous=None;today=now.astimezone(IST).date()
        for row in rows:
            day=date.fromisoformat(row["day"])
            if day>=today or row["day"]!=day.isoformat() or (previous is not None and day<=previous):return receipt
            previous=day
            by_period.setdefault(period_start(day,"weekly").isoformat(),[]).append(row)
        periods,_=completed_periods(rows,calendar,"weekly",today)
        qualified=[];reviews={}
        for period in periods:
            start=period["period_start"]
            try:review=_qualified_week(period,by_period[start],calendar,criteria["exchange"]+"_EQ",now)
            except (ValueError,TypeError,KeyError,IndexError,DecimalException):review=None
            if review is not None:
                qualified.append(period);reviews[start]=review
        suffix=contiguous_period_suffix(qualified)[-MAX_WEEKS:]
        if (not suffix or suffix[-1]["period_start"]!=receipt["week_start"]
                or suffix[-1]["period_end"]!=receipt["week_end_exclusive"]):return receipt
        week=suffix[-1];digest=observation_digest(suffix)
        receipt.update(observed_day=week["day"],verified_periods=len(suffix),history_first=suffix[0]["period_start"],
            input_sha256=digest,method=VERSION,calendar=dict(week_start=week["period_start"],week_end_exclusive=week["period_end"],
                expected_sessions=week["expected_sessions"],reviewed_days=reviews[week["period_start"]],
                calendar_evidence_sha256=week["calendar_evidence_sha256"]),
            observation_evidence_sha256=week["observation_evidence_sha256"])
        result=evaluate(suffix,criteria["filters"])
        conditions=result.get("conditions")
        if (result.get("state") not in ("match","no_match") or not isinstance(conditions,list) or len(conditions)!=1
                or not isinstance(conditions[0],dict) or conditions[0].get("left_operand")!=criteria["filters"]["left"]
                or conditions[0].get("right_operand")!=criteria["filters"]["right"]
                or conditions[0].get("op")!=criteria["filters"]["op"]
                or conditions[0].get("matched") is not (result["state"]=="match")):
            receipt["reason"]="condition_history_unavailable"
            return receipt
        receipt.update(state=result["state"],reason=None,items=[dict(instrument_id=ident,symbol=symbols[0],
            exchange=criteria["exchange"],day=week["day"],fetched_at=week["fetched_at"],
            observation_sha256=digest,state=result["state"],conditions=conditions)])
        return receipt
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,DecimalException,OverflowError):
        return receipt

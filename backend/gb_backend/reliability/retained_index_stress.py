"""Fixed central provider-final benchmark/sector lanes, diagnostic only.

Read the existing canonical mapped Upstox minute store. These are independent
read-only snapshots at one cutoff, not live subscriptions, market breadth,
provider ticks, halt evidence or account readiness.
"""
from datetime import datetime,time,timezone
from zoneinfo import ZoneInfo

from sqlalchemy.exc import SQLAlchemyError
from desk_auth import Denied
from .stress import evaluate,DEFAULT_WARNING,DEFAULT_CRITICAL
from .retained_realized_range import evaluate_retained_range,unavailable as range_unavailable

IST=ZoneInfo("Asia/Kolkata")
MINUTE=60000
LANES=(("benchmark","N50","Nifty 50 benchmark"),("sector","BN","Nifty Bank banking sector"))
UNAVAILABLE_STATES=frozenset(("storage_unavailable","calendar_stale","calendar_unreviewed","session_closed",
    "waiting_for_first_close","provider_minutes_unavailable","invalid_provider_evidence","stored_behind_expected"))


def stress_clock():
    return datetime.now(timezone.utc)


def _base(lane,symbol,label,now):
    from gb_backend.database.pg_index_minutes import PROVIDER_INDEX_KEYS,PROVIDER_FINAL_INDEX_SOURCE
    return dict(scope=lane,key=symbol,label=label,source=PROVIDER_FINAL_INDEX_SOURCE,
                source_key=PROVIDER_INDEX_KEYS[symbol],trade_day=now.astimezone(IST).date().isoformat(),
                state="unavailable",coverage="unavailable",expected_closed_minutes=None,observed_closed_minutes=0,
                missing_closed_minutes=None,live=False,execution_eligible=False,live_orders_enabled=False,
                basis="stored_provider_final_closed_minutes",realized_range=range_unavailable("retained_session_unavailable"))


def evaluate_retained_index(lane,symbol,label,report,now,*,warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL):
    out=_base(lane,symbol,label,now)
    invalid=dict(out,reason="invalid_retained_index_evidence")
    if (not isinstance(report,dict) or report.get("symbol")!=symbol or report.get("exchange")!="INDEX"
            or report.get("source")!=out["source"] or report.get("trade_day")!=out["trade_day"]
            or report.get("live") is not False or report.get("execution_eligible") is not False):
        return invalid
    state=report.get("state")
    rows=report.get("chart_minutes")
    expected=report.get("closed_minutes_expected")
    if (not isinstance(rows,list) or len(rows)>1440 or
            expected is not None and (type(expected) is not int or not 0<=expected<=1440 or len(rows)>expected)):
        return invalid
    out.update(expected_closed_minutes=expected,observed_closed_minutes=len(rows),
               missing_closed_minutes=None if expected is None else expected-len(rows),archive_state=state)
    if state in UNAVAILABLE_STATES:
        return dict(out,reason=state)
    if state not in ("stored_closed_minutes","stored_with_gaps") or not rows or expected is None:
        return invalid
    local=now.astimezone(IST);day=local.date()
    start=int(datetime.combine(day,time(9,15),IST).timestamp()*1000)
    end=start+375*MINUTE;clock=int(now.timestamp()*1000)
    if day.weekday()>=5 or not start<=clock<end:
        return dict(out,reason="outside_supported_current_session")
    # The canonical reader admits completed minutes only after a 65s grace.
    due=max(0,min(375,(clock-start-65000)//MINUTE+1))
    if expected!=due or due<1:
        return dict(out,reason="unsupported_or_mismatched_reviewed_session")
    try:
        digest=rows[-1]["calendar_digest"];previous=-1
        if not isinstance(digest,str) or len(digest)!=64 or any(ch not in "0123456789abcdef" for ch in digest):
            return invalid
        for row in rows:
            t=row["start_ms"]
            if (type(t) is not int or (t-start)%MINUTE or not start<=t<start+due*MINUTE or t<=previous
                    or row.get("calendar_known") is not True or row.get("calendar_digest")!=digest
                    or row.get("session_start_ms")!=start or row.get("session_end_ms")!=end):
                return invalid
            previous=t
        latest=rows[-1]["start_ms"]
        reported=datetime.fromisoformat(report["latest_ist"])
        if (latest!=start+(due-1)*MINUTE or not 65000<=clock-latest<125000
                or reported.utcoffset() is None or int(reported.timestamp()*1000)!=latest
                or (state=="stored_closed_minutes")!=(len(rows)==expected)):
            return invalid
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
        return invalid
    evidence=evaluate(rows[-5:],warning=warning,critical=critical)
    if evidence["state"]=="unavailable":return dict(out,reason=evidence.get("reason","price_window_unavailable"))
    result={k:evidence[k] for k in ("state","direction","return_pct","close_return_pct","trigger_kind","minutes","warning_pct","critical_pct") if k in evidence}
    return dict(out,**result,coverage="observed" if len(rows)==expected else "partial",
                calendar_digest=digest,last_closed_minute_start_ms=latest,
                closed_age_seconds=(clock-latest-MINUTE)//1000,
                windows=evidence["windows"],observed_gap=evidence["observed_gap"],
                realized_range=evaluate_retained_range(rows) if len(rows)==expected
                               else range_unavailable("incomplete_retained_session"))


def collect_retained_index_stress(pool,*,now=None,warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL,symbols=None):
    from gb_backend.database.pg_index_minutes import provider_final_index_minutes
    clock=stress_clock() if now is None else now
    if not isinstance(clock,datetime) or clock.utcoffset() is None:
        raise ValueError("invalid retained index stress clock")
    canonical=tuple(lane[1] for lane in LANES)
    if symbols is None:symbols=canonical
    elif (not isinstance(symbols,tuple) or not symbols or
          any(symbol not in canonical for symbol in symbols) or len(set(symbols))!=len(symbols)):
        raise ValueError("invalid retained index stress lanes")
    result={"benchmarks":[],"sectors":[]}
    for lane,symbol,label in LANES:
        if symbol not in symbols:continue
        try:
            report=provider_final_index_minutes(pool,symbol,now=clock)
            reading=evaluate_retained_index(lane,symbol,label,report,clock,warning=warning,critical=critical)
        except (Denied,SQLAlchemyError):
            reading=dict(_base(lane,symbol,label,clock),reason="storage_unavailable")
        except (ValueError,TypeError,KeyError,OverflowError):
            reading=dict(_base(lane,symbol,label,clock),reason="invalid_retained_index_evidence")
        result["benchmarks" if lane=="benchmark" else "sectors"].append(reading)
    return dict(result,as_of=clock.isoformat(),read_snapshots_atomic=False,
                source_scope="canonical_mapped_upstox_closed_index_minutes",
                market_coverage_verified=False,live=False,execution_eligible=False,live_orders_enabled=False)


def add_retained_index_scope(chart_bundle,index_bundle):
    """Keep owner Groww chart basket and central stored index lanes distinct."""
    coverage=dict(chart_bundle["coverage"])
    coverage["benchmark"]=index_bundle["benchmarks"][0]["coverage"]
    # Only banking sector has exact supported stored mapping. Never imply
    # market-wide sector breadth even when that single sector is complete.
    coverage["sector"]="partial" if index_bundle["sectors"][0]["coverage"]!="unavailable" else "unavailable"
    return dict(chart_bundle,coverage=coverage,benchmarks=index_bundle["benchmarks"],sectors=index_bundle["sectors"],
                retained_index_sources={k:index_bundle[k] for k in ("as_of","read_snapshots_atomic","source_scope","live")},
                market_coverage_verified=False,execution_eligible=False,live_orders_enabled=False)

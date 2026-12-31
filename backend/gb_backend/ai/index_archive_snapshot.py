"""Owner-saveable typed report of exact stored index archive observations.

The existing server archive reader supplies these rows; no request can supply
prices, identities, or a synthetic candle. This is retrospective close-time
evidence, never acquired/effective-time or point-in-time certification.
"""
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal,InvalidOperation
import re
from zoneinfo import ZoneInfo
from .research_evidence import canonical

KIND="index_archive_snapshot_v1"
MAX_REPORT_BYTES=524288
MAX_MINUTES=480
SOURCE="legacy_gb_spot"
INDEXES=("N50","BN","SEN","FIN")
IST=ZoneInfo("Asia/Kolkata")
MINUTE=60000
_FIELDS={"start_ms","open","high","low","close","volume","calendar_known",
         "calendar_digest","session_start_ms","session_end_ms"}


def _timestamp_ms(value):
    return type(value) is int and -19800000<=value<=4102444800000 and value%MINUTE==0


def _row(row,previous,days):
    if not isinstance(row,dict) or set(row)!=_FIELDS:
        raise ValueError("invalid archive chart observation")
    start=row["start_ms"]
    if not _timestamp_ms(start) or previous is not None and start<=previous:
        raise ValueError("invalid archive minute chronology")
    if datetime.fromtimestamp(start/1000,IST).date().isoformat() not in days:
        raise ValueError("archive minute outside selected dates")
    try:
        if any(not isinstance(row[k],str) or not 1<=len(row[k])<=64 for k in ("open","high","low","close")):
            raise ValueError("invalid archive prices")
        op,high,low,close=(Decimal(row[k]) for k in ("open","high","low","close"))
    except (ValueError,InvalidOperation) as exc:
        raise ValueError("invalid archive prices") from exc
    if not all(x.is_finite() and 0<x<Decimal("1e12") for x in (op,high,low,close)) or not low<=min(op,close)<=max(op,close)<=high:
        raise ValueError("invalid archive OHLC")
    volume=row["volume"]
    if volume is not None and (not isinstance(volume,str) or not re.fullmatch("[0-9]{1,19}",volume) or int(volume)>2**63-1):
        raise ValueError("invalid archive volume")
    known,digest=row["calendar_known"],row["calendar_digest"]
    begin,end=row["session_start_ms"],row["session_end_ms"]
    if type(known) is not bool or (known and (not isinstance(digest,str) or not re.fullmatch("[a-f0-9]{64}",digest))
            or not known and digest is not None):
        raise ValueError("invalid archive calendar evidence")
    if begin is not None or end is not None:
        if (not known or not _timestamp_ms(begin) or not _timestamp_ms(end) or not begin<=start<end):
            raise ValueError("invalid archive session span")
    return dict(row,close_ms=start+MINUTE)


def prepare(report):
    """Seal exact report and its bounded retained chart subset separately."""
    if (not isinstance(report,dict) or report.get("exchange")!="INDEX"
            or report.get("timeframe")!="intraday" or report.get("source")!=SOURCE
            or report.get("symbol") not in INDEXES or report.get("window") not in (5,10,20)
            or type(report["window"]) is not int
            or any(report.get(k) is not False for k in ("live","execution_eligible","provider_verified","calendar_verified"))
            or report.get("status") not in ("stored_history","no_history")
            or "evidence_sha256" in report or "study_minutes" in report):
        raise ValueError("invalid index archive snapshot scope")
    window=report["window"]
    coverage=report.get("session_coverage")
    entries=coverage.get("days") if isinstance(coverage,dict) else None
    if not isinstance(entries,list) or len(entries)!=window or any(not isinstance(r,dict) for r in entries):
        raise ValueError("invalid archive selected date coverage")
    days=[]
    for item in entries:
        value=item.get("day")
        if not isinstance(value,str):raise ValueError("invalid archive selected date")
        day=date.fromisoformat(value)
        if day.isoformat()!=value or days and day!=date.fromisoformat(days[-1])+timedelta(days=1):
            raise ValueError("invalid archive selected date chronology")
        days.append(value)
    rows=report.get("chart_minutes");total=report.get("observations")
    if (type(total) is not int or not 0<=total<=window*1440 or not isinstance(rows,list)
            or len(rows)!=min(MAX_MINUTES,total) or bool(rows)!=(report["status"]=="stored_history")
            or not isinstance(report.get("bars"),list) or bool(report["bars"])!=bool(rows)):
        raise ValueError("invalid bounded archive observation count")
    chart=[];previous=None
    for row in rows:
        checked=_row(row,previous,days);previous=checked["start_ms"];chart.append(checked)
    scope=dict(exchange="INDEX",symbol=report["symbol"],source=SOURCE,interval_seconds=60,
               scope_first_day=days[0],scope_last_day=days[-1],window_days=window,
               archive_observations=total,retained_chart_observations=len(chart),
               retained_chart_only=True,source_acquisition_available=False,
               observation_basis="completed_minute_close_retrospective",
               first_observed_close_ms=chart[0]["close_ms"] if chart else None,
               last_observed_close_ms=chart[-1]["close_ms"] if chart else None)
    # This digest deliberately covers exactly the retained chart subset, not
    # unretained source bars used by full-window aggregate distributions.
    source_hash=canonical(dict(scope=scope,rows=chart))[1]
    result=dict(report,chart_minutes=chart,snapshot_kind=KIND,source_scope=scope,
                source_snapshot_sha256=source_hash,point_in_time_verified=False,
                snapshot_saveable=bool(chart),
                as_of=(datetime.fromtimestamp(chart[-1]["close_ms"]/1000,timezone.utc).isoformat() if chart else None))
    # Preserve the normal archive response even if a worst-case report is
    # too large for the existing immutable library; explicitly disable save.
    if len(canonical(result)[0].encode("utf-8"))>MAX_REPORT_BYTES:
        result["snapshot_saveable"]=False
    result["evidence_sha256"]=canonical(result)[1]
    return result

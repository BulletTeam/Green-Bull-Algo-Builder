"""Bounded immutable daily Workbench transformation.

Only authorized receipts supplied by the caller are accepted. Group totals
describe selected stored observations, never complete calendar coverage.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import date
from decimal import Decimal, DecimalException, localcontext
from .research_artifacts import _daily_receipt
from .research_evidence import canonical

METRICS = ("close_mean", "close_min", "close_max", "known_volume_sum", "change_mean_pct")
UNITS = dict(close_mean="stored price",close_min="stored price",close_max="stored price",
             known_volume_sum="stored volume count",change_mean_pct="percent")


def _day(value):
    if not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value:
        raise ValueError("exact observation date required")
    return value


def _limit(value):
    if value is None:return None
    if not isinstance(value,str) or len(value)>32:
        raise ValueError("invalid close filter")
    try:v=Decimal(value)
    except DecimalException:raise ValueError("invalid close filter") from None
    if not v.is_finite() or not 0<=v<=Decimal("1e12"):
        raise ValueError("invalid close filter")
    return v


def _decimal(value):
    if value is None:return None
    return Decimal(str(value))


def _fmt(value):
    return format(value,".8f") if value is not None else None


def transform(receipt, body):
    expect={"report_id","report_sha256","exchange","symbol","start","end","min_close",
            "max_close","volume_state","group_by","metrics"}
    if not isinstance(body,dict) or set(body)!=expect:
        raise ValueError("invalid transform scope")
    rid,digest,report,_=_daily_receipt(receipt)
    if (receipt.get("private") is not True or rid!=body["report_id"] or digest!=body["report_sha256"] or
            (report["exchange"],report["symbol"])!=(body["exchange"],body["symbol"])):
        raise ValueError("immutable dataset scope changed")
    start,end=_day(body["start"]),_day(body["end"])
    if start>end:raise ValueError("invalid observation range")
    minimum,maximum=_limit(body["min_close"]),_limit(body["max_close"])
    if minimum is not None and maximum is not None and minimum>maximum:
        raise ValueError("reversed close filter")
    vol_state,group_by,metrics=body["volume_state"],body["group_by"],body["metrics"]
    if vol_state not in ("all","known","unknown") or group_by not in ("all","month"):
        raise ValueError("invalid group or filter")
    if not isinstance(metrics,list) or not 1<=len(metrics)<=len(METRICS) or any(not isinstance(x,str) or x not in METRICS for x in metrics) or len(set(metrics))!=len(metrics):
        raise ValueError("invalid metric columns")
    source=[r for r in report["bars"] if start<=r["day"]<=end]
    rows=[];groups=defaultdict(list);change_values={}
    unknown_volume=0
    with localcontext() as ctx:
        ctx.prec=40
        previous=None
        for raw in source:
            close=_decimal(raw["close"])
            volume=_decimal(raw.get("volume"))
            change=None if previous is None else (close/_decimal(previous["close"])-1)*100
            # Advance predecessor on all in-range source rows, even filtered
            # rows, so a filter never rewrites the definition of return.
            prev=previous
            previous=raw
            unknown_volume+=volume is None
            if ((minimum is not None and close<minimum) or (maximum is not None and close>maximum) or
                (vol_state=="known" and volume is None) or (vol_state=="unknown" and volume is not None)):
                continue
            row=dict(day=raw["day"],close=str(raw["close"]),volume=str(raw["volume"]) if volume is not None else None,
                fetched_at=raw["fetched_at"],change_from_previous_observed_pct=_fmt(change),
                preceding_day=prev["day"] if prev else None,preceding_row_sha256=canonical(prev)[1] if prev else None,
                source_row_sha256=canonical(raw)[1])
            rows.append(row)
            if change is not None:change_values[row["day"]]=change
            groups[row["day"][:7] if group_by=="month" else "all"].append(row)
        pivot=[]
        for key,group in sorted(groups.items()):
            closes=[_decimal(row["close"]) for row in group]
            volumes=[_decimal(row["volume"]) for row in group if row["volume"] is not None]
            changes=[change_values[row["day"]] for row in group if row["day"] in change_values]
            values=dict(close_mean=_fmt(sum(closes)/len(closes)),close_min=str(min(closes)),close_max=str(max(closes)),
                known_volume_sum=str(sum(volumes)) if volumes else None,change_mean_pct=_fmt(sum(changes)/len(changes)) if changes else None)
            pivot.append(dict(group=key,observations=len(group),known_volume_count=len(volumes),
                unknown_volume_count=len(group)-len(volumes),known_change_count=len(changes),
                values={k:values[k] for k in metrics},
                input_rows_sha256=canonical(group)[1],source_days=[row["day"] for row in group]))
    result=dict(version="daily_pinned_transform_v1",report_id=rid,source_evidence_sha256=digest,
        exchange=report["exchange"],symbol=report["symbol"],source=report.get("source"),
        scope=deepcopy(body),source_observations=len(source),source_unknown_volume_count=unknown_volume,
        selected_observations=len(rows),excluded_observations=len(source)-len(rows),
        rows=rows,pivot=pivot,units={k:UNITS[k] for k in metrics},
        method="Close change uses immediately preceding retained observation in the selected range before filtering. Group averages are unweighted and rounded to 8 decimal places; volume sum includes known rows only. Missing observations not filled; no verified exchange-session coverage.",
        live=False,execution_eligible=False,point_in_time_verified=False)
    return dict(result,evidence_sha256=canonical(result)[1])

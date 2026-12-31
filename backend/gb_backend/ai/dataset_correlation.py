"""Exact owner-pinned two-snapshot correlation and observation lineage."""
from datetime import date
from copy import deepcopy
import re
from .lab_layout import ident
from .research_artifacts import _daily_receipt
from .research_evidence import canonical,relationships


def _date(value):
    if not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value:
        raise ValueError("invalid correlation date")
    return value


def _source(receipt,ref,start,end):
    if not isinstance(ref,dict) or set(ref)!={"report_id","report_sha256","exchange","symbol"}:
        raise ValueError("exact selected source required")
    rid,digest,report,_=_daily_receipt(receipt)
    if (receipt.get("private") is not True or rid!=ref["report_id"] or digest!=ref["report_sha256"] or
            (report["exchange"],report["symbol"])!=(ref["exchange"],ref["symbol"])):
        raise ValueError("pinned correlation source mismatch")
    identity=report.get("instrument")
    if not isinstance(identity,dict) or set(identity)!={"id","isin"} or not isinstance(identity["isin"],str) or not re.fullmatch("[A-Z]{2}[A-Z0-9]{9}[0-9]",identity["isin"]):
        raise ValueError("exact instrument identity required")
    ident(identity["id"])
    rows=[r for r in report["bars"] if start<=r["day"]<=end]
    return dict(ref,instrument=identity,source=report.get("source"),observations=len(rows),
                first_day=rows[0]["day"] if rows else None,last_day=rows[-1]["day"] if rows else None,
                selected_rows_sha256=canonical(rows)[1]),rows


def compare(left_receipt,right_receipt,scope):
    if not isinstance(scope,dict) or set(scope)!={"left","right","start","end"}:
        raise ValueError("invalid pinned relationship scope")
    start,end=_date(scope["start"]),_date(scope["end"])
    if start>end:raise ValueError("invalid correlation range")
    left,a=_source(left_receipt,scope["left"],start,end)
    right,b=_source(right_receipt,scope["right"],start,end)
    if left["instrument"]["id"]==right["instrument"]["id"] or left["instrument"]["isin"]==right["instrument"]["isin"] or (left["exchange"],left["symbol"])==(right["exchange"],right["symbol"]):
        raise ValueError("choose distinct instrument snapshots")
    result=relationships(a,b)
    left_by={r["day"]:r for r in a};right_by={r["day"]:r for r in b}
    def ref(row):
        return dict(day=row["day"],close=row["close"],fetched_at=row["fetched_at"],source_row_sha256=canonical(row)[1])
    # Each matched return is linked to its four exact source endpoint rows.
    for obs in result["observations"]:
        s,e=obs["start"],obs["end"]
        obs["left_endpoints"]=[ref(left_by[s]),ref(left_by[e])]
        obs["right_endpoints"]=[ref(right_by[s]),ref(right_by[e])]
    payload=dict(version="pinned_daily_relationship_v1",scope=deepcopy(scope),left=left,right=right,
                 result=result,calendar_verified=False,point_in_time_verified=False,
                 live=False,execution_eligible=False)
    return dict(payload,evidence_sha256=canonical(payload)[1])

"""Typed least-data projection for explicit selected market evidence.

Original source receipt SHA is retained separately. The projection SHA binds
only these included inputs, not omitted original report bytes.
"""
from copy import deepcopy

COMMON=("snapshot_kind","exchange","symbol","timeframe","as_of","source","live","execution_eligible")
DAILY=("day","fetched_at","open","high","low","close","volume","price_basis","adjusted_close","dividends","stock_splits")
INDEX=("start_ms","close_ms","open","high","low","close","volume","calendar_known","calendar_digest","session_start_ms","session_end_ms")
OPTION=("minute","close_ms","close_time","open","high","low","close","volume","oi","source_batch_sha256","source_acquired_at","spot_close","oi_delta")
CONTRACT=("series_id","symbol","strike","option_type","expiry","metadata_digest","identity_certified")
SCAN=("instrument_id","exchange","symbol","state","day","fetched_at","close","change_pct","volume","observation_sha256")
COVERAGE=("archive_observations","retained_observations","expected_minutes","missing_minutes","calendar_verified")
INDEX_SCOPE=("exchange","symbol","source","interval_seconds","scope_first_day","scope_last_day","window_days",
    "archive_observations","retained_chart_observations","retained_chart_only","source_acquisition_available",
    "observation_basis","first_observed_close_ms","last_observed_close_ms")
OPTION_SCOPE=("underlying","day","expiry","source","spot_source","interval_seconds","source_acquisition_available",
    "observation_basis","archive_union_observations","retained_union_observations","first_retained_close_ms",
    "last_retained_close_ms","retention_policy","retention_reason")
SCAN_SCOPE=("criteria_sha256","page_sha256","catalog_after","page_scanned","as_of_cutoff_exclusive","source",
    "scanner_method","calendar_verified","historical_catalog_verified")

def _fields(obj,keys):
    if not isinstance(obj,dict):raise ValueError("invalid typed source projection")
    result={}
    for key in keys:
        if key not in obj:continue
        value=obj[key]
        if value is not None and type(value) not in (str,bool,int,float):raise ValueError("invalid typed scalar source projection")
        if isinstance(value,str) and len(value)>1024:raise ValueError("source projection scalar too large")
        result[key]=value
    return result

def _rows(rows,keys,bound):
    if not isinstance(rows,list) or len(rows)>bound:raise ValueError("invalid source projection rows")
    return [_fields(x,keys) for x in rows]

def _ids(values,bound):
    if not isinstance(values,list) or len(values)>bound or any(not isinstance(x,str) or len(x)>64 for x in values):
        raise ValueError("invalid source projection identity list")
    return list(values)

def project_source(report):
    out=_fields(report,COMMON)
    kind=report.get("snapshot_kind")
    if kind=="scan_result_snapshot_v1":
        out["bars"]=_rows(report["bars"],SCAN,12)
        scope=_fields(report["source_scope"],SCAN_SCOPE)
        scope["selected_ids"]=_ids(report["source_scope"]["selected_ids"],12)
        out.update(source_scope=scope,**_fields(report,("selected_rows_sha256",)))
        # Exact criterion/page/row receipt hashes remain; unrelated rule text,
        # arbitrary condition payloads and catalog metadata are not copied.
    elif kind=="option_archive_snapshot_v1":
        out["bars"]=_rows(report["bars"],OPTION,480)
        scope=_fields(report["source_scope"],OPTION_SCOPE)
        scope["contract_ids"]=_ids(report["source_scope"]["contract_ids"],4)
        scope["spot_coverage"]=_fields(report["source_scope"]["spot_coverage"],COVERAGE)
        series=report["series"]
        if not isinstance(series,list) or not 1<=len(series)<=4:raise ValueError("invalid option projection series")
        out["series"]=[dict(contract=_fields(s["contract"],CONTRACT),coverage=_fields(s["coverage"],COVERAGE),
                              points=_rows(s["points"],OPTION,480)) for s in series]
        timeline=report["timeline"]
        if not isinstance(timeline,list) or len(timeline)>480 or any(type(x) is not int for x in timeline):raise ValueError("invalid option projection timeline")
        out.update(source_scope=scope,timeline=list(timeline),**_fields(report,("source_snapshot_sha256","point_in_time_verified")))
    elif kind=="index_archive_snapshot_v1":
        out["chart_minutes"]=_rows(report["chart_minutes"],INDEX,480)
        out.update(source_scope=_fields(report["source_scope"],INDEX_SCOPE),
                   **_fields(report,("source_snapshot_sha256","point_in_time_verified","calendar_verified","provider_verified")))
    elif kind is None:
        out["bars"]=_rows(report["bars"],DAILY,1000)
        if report.get("instrument") is not None:
            out["instrument"]=_fields(report["instrument"],("instrument_id","isin","symbol","exchange","name","status","active"))
        out.update(_fields(report,("window","price_basis","adjusted_prices_reconstructed","corporate_actions_verified","calendar_verified","session_coverage_verified")))
    else:raise ValueError("unsupported source projection kind")
    return out

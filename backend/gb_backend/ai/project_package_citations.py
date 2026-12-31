"""Explicit selected Notebook citation summaries; never copy source rows or private IDs."""
from datetime import datetime
from uuid import UUID
from .research_artifacts import notebook_citations,retained_scan_matches
from .research_evidence import canonical
from .project_package_source import _fields

SUPPORTED=frozenset(("research_snapshot","research_range","scan_match","chart_drawing_revision"))

def _stamp(value):
    if not isinstance(value,str) or len(value)>64:raise ValueError("invalid citation timestamp")
    try:stamp=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:raise ValueError("invalid citation timestamp") from None
    if stamp.utcoffset() is None:raise ValueError("citation timestamp requires timezone")
    return stamp

def _maybe_uuid(value):
    if not isinstance(value,str):return None
    try:return str(UUID(value))
    except ValueError:return None

def project_notebook_citation(ref,load_report,*,load_chart=None):
    """Revalidate exact owner snapshot/row identity; project only typed metadata."""
    ref=notebook_citations([ref])[0]
    kind=ref["kind"]
    if kind not in SUPPORTED:raise ValueError("citation kind cannot be included in a redacted evidence package")
    if kind=="chart_drawing_revision":
        if load_chart is None:raise ValueError("authorized exact chart revision reader required")
        receipt=load_chart(ref)
        if (not isinstance(receipt,dict) or receipt.get("private") is not True
                or receipt.get("execution_eligible") is not False or receipt.get("ref")!=ref
                or not isinstance(receipt.get("drawings"),list)):
            raise ValueError("exact private chart revision required")
        payload=dict(instrument_id=ref["instrument_id"],revision=ref["revision"],
                     drawings=receipt["drawings"],created_at=ref["created_at"])
        if canonical(payload)[1]!=ref["evidence_sha256"]:raise ValueError("chart revision integrity mismatch")
        return dict(kind=kind,source_evidence_sha256=ref["evidence_sha256"],
                    source_created_at=ref["created_at"],revision=ref["revision"],
                    source_report_complete=False,live=False,execution_eligible=False,
                    limitation="Exact retained chart revision metadata only; instrument identity, drawings, points and prices excluded."),{ref["instrument_id"]}
    rid=ref["report_id"];receipt=load_report(rid)
    if (not isinstance(receipt,dict) or receipt.get("private") is not True or receipt.get("report_id")!=rid
            or receipt.get("evidence_sha256")!=ref["evidence_sha256"] or not isinstance(receipt.get("report"),dict)):
        raise ValueError("exact private saved citation required")
    if _stamp(receipt.get("created_at"))!=_stamp(ref["created_at"]):raise ValueError("citation timestamp changed")
    r=receipt["report"]
    if canonical(r)[1]!=ref["evidence_sha256"] or r.get("live") is not False or r.get("execution_eligible") is not False:
        raise ValueError("citation source integrity mismatch")
    private_ids={rid}
    instrument=r.get("instrument")
    if isinstance(instrument,dict):
        for key in ("id","instrument_id"):
            value=_maybe_uuid(instrument.get(key))
            if value:private_ids.add(value)
    projection=dict(kind=kind,source_evidence_sha256=ref["evidence_sha256"],source_created_at=ref["created_at"],
                    source_report_complete=False,live=False,execution_eligible=False)
    if kind=="scan_match":
        matches=[x for x in retained_scan_matches(receipt) if x["ref"]==ref]
        if len(matches)!=1:raise ValueError("exact retained scan match unavailable")
        match=matches[0];row=match["row"]
        private_ids.add(ref["instrument_id"])
        projection.update(_fields(row,("exchange","symbol","state","day","fetched_at","observation_sha256")))
        projection.update(_fields(r["source_scope"],("source","as_of_cutoff_exclusive","calendar_verified","historical_catalog_verified")),
                          scan_page_sha256=match["scan_page_sha256"],scan_row_sha256=ref["row_sha256"],
                          limitation="Selected retained match metadata only; no criterion, condition, raw observation or whole-universe/session certification.")
    else:
        # Do not implicitly qualify derived option/model/package or replay
        # receipts just because a Notebook references one.
        if (r.get("snapshot_kind") is not None or r.get("exchange") not in ("NSE","BSE","INDEX")
                or r.get("timeframe") not in ("daily","weekly","monthly")
                or not isinstance(r.get("symbol"),str) or not r["symbol"]
                or not isinstance(r.get("source"),str) or not r["source"]
                or not isinstance(r.get("bars"),list) or not r["bars"]):
            raise ValueError("only ordinary stored market research citation summaries supported")
        projection.update(_fields(r,("exchange","symbol","timeframe","as_of","source")))
        if kind=="research_range":
            if r["timeframe"]!="daily":raise ValueError("exact retained daily range required")
            days={x.get("day") for x in r["bars"] if isinstance(x,dict)}
            if ref["first"] not in days or ref["last"] not in days:raise ValueError("retained range endpoints missing")
            projection.update(first_observed_day=ref["first"],last_observed_day=ref["last"])
        projection["limitation"]="Saved market receipt metadata only; original observations and private instrument identity excluded. Dates do not certify full session coverage."
    return projection,private_ids

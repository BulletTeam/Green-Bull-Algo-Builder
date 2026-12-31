"""Explicit immutable selected screener rows and literal Workbench mapping.

Only server-recomputed exact page receipts can produce this private report.
The original scan page hash binds the criterion and every examined row, while
the saved dataset contains only the selected rows (not an exhaustive scan).
"""
from copy import deepcopy
from datetime import date
from decimal import Decimal,DecimalException
import re
from .lab_layout import ident
from .scan_receipts import seal_page
from .research_evidence import canonical

KIND="scan_result_snapshot_v1"
MAX_ROWS=12
FIELDS=("instrument","state","close","change_pct","volume","day")
UNITS=dict(instrument="instrument_identity",state="descriptive_state",close="INR",change_pct="percent",
           volume="reported_volume",day="observation_date")


def _digest(value):
    if not isinstance(value,str) or not re.fullmatch("[a-f0-9]{64}",value):
        raise ValueError("invalid scan evidence hash")
    return value


def _row(row,exchange):
    if (not isinstance(row,dict) or row.get("exchange")!=exchange or
            not isinstance(row.get("symbol"),str) or not re.fullmatch("[A-Z0-9][A-Z0-9&._-]{0,39}",row["symbol"]) or
            row.get("state") not in ("match","no_match","unknown")):
        raise ValueError("invalid scan row identity")
    ident(row["instrument_id"]);_digest(row["observation_sha256"])
    if row.get("day") is not None and (not isinstance(row["day"],str) or date.fromisoformat(row["day"]).isoformat()!=row["day"]):
        raise ValueError("invalid scan observation day")
    for k in ("close","change_pct","volume"):
        value=row.get(k)
        if value is None:continue
        if type(value) not in (str,int,float) or len(str(value))>48:
            raise ValueError("invalid scan numeric value")
        try:d=Decimal(str(value))
        except DecimalException:raise ValueError("invalid scan numeric value") from None
        if not d.is_finite() or abs(d)>Decimal("1e20") or (d and d.as_tuple().exponent < -128):
            raise ValueError("invalid scan numeric bound")
    return row


def prepare(page,selected_ids,after):
    if (not isinstance(page,dict) or page.get("live") is not False or page.get("execution_eligible") is not False or
            seal_page(page)!=page or not isinstance(page.get("items"),list) or len(page["items"])>50 or
            page.get("cutoff_day") is not None):
        raise ValueError("exact ordinary scan page receipt required")
    if not isinstance(selected_ids,list) or not 1<=len(selected_ids)<=MAX_ROWS:
        raise ValueError("select one to twelve scan rows")
    selected_ids=[ident(i) for i in selected_ids]
    if len(set(selected_ids))!=len(selected_ids):
        raise ValueError("duplicate selected scan row")
    if after is not None:ident(after)
    criteria=page["criteria"];exchange=criteria["exchange"]
    if exchange not in ("NSE","BSE") or canonical(criteria)[1]!=page["criteria_sha256"]:
        raise ValueError("scan criterion integrity failure")
    by={row["instrument_id"]:row for row in page["items"]}
    if len(by)!=len(page["items"]) or any(i not in by for i in selected_ids):
        raise ValueError("selected scan row is outside exact page")
    rows=[deepcopy(_row(by[i],exchange)) for i in selected_ids]
    if len({r["symbol"] for r in rows})!=len(rows):
        raise ValueError("ambiguous selected symbol")
    scope=dict(criteria=deepcopy(criteria),criteria_sha256=page["criteria_sha256"],page_sha256=_digest(page["evidence_sha256"]),
        catalog_after=after,selected_ids=selected_ids,page_scanned=page["scanned"],as_of_cutoff_exclusive=page["as_of_cutoff_exclusive"],
        source=page["source"],scanner_method=page["method"],calendar_verified=False,historical_catalog_verified=False)
    result=dict(snapshot_kind=KIND,exchange=exchange,symbol="SCAN-"+page["criteria_sha256"][:12].upper(),
        timeframe="scan_result",as_of=page["as_of_cutoff_exclusive"],bars=rows,source_scope=scope,
        selected_rows_sha256=canonical(rows)[1],live=False,execution_eligible=False,
        method="Explicit selected rows of one exact recomputed immutable scan page. Not whole-universe results, session verification, a trade or future prediction.")
    if len(canonical(result)[0].encode("utf-8"))>524288:
        raise ValueError("selected scan dataset exceeds library bound; choose fewer rows")
    return result


def mapping(receipt,members,expected_sha256=None):
    if not isinstance(receipt,dict) or receipt.get("private") is not True:
        raise ValueError("private saved scan dataset required")
    rid=ident(receipt["report_id"]);digest=_digest(receipt["evidence_sha256"]);report=receipt["report"]
    if (expected_sha256 is not None and digest!=expected_sha256 or canonical(report)[1]!=digest or
            report.get("snapshot_kind")!=KIND or report.get("timeframe")!="scan_result" or
            report.get("live") is not False or report.get("execution_eligible") is not False):
        raise ValueError("immutable scan dataset scope mismatch")
    rows=report.get("bars");scope=report.get("source_scope")
    if (not isinstance(rows,list) or not 1<=len(rows)<=MAX_ROWS or not isinstance(scope,dict) or
            canonical(rows)[1]!=report.get("selected_rows_sha256") or canonical(scope.get("criteria"))[1]!=scope.get("criteria_sha256") or
            scope.get("selected_ids")!=[r.get("instrument_id") for r in rows]):
        raise ValueError("invalid retained scan dataset")
    page_sha=_digest(scope["page_sha256"])
    allowed={(m["exchange"],m["symbol"]) for m in members}
    cells={};lineage={}
    for i,row in enumerate(rows,1):
        row=_row(row,report["exchange"]);key=(row["exchange"],row["symbol"])
        if key not in allowed:
            raise ValueError("add every selected scan instrument to the destination Lab first")
        values=[key[0]+":"+key[1],row["state"]]
        for f in FIELDS[2:]:
            value=row.get(f)
            values.append("Unavailable" if value is None else str(value) if f=="day" else format(Decimal(str(value)),"f"))
        row_sha=canonical(row)[1]
        for col,f,value in zip("ABCDEF",FIELDS,values):
            cell=col+str(i);cells[cell]=value
            lineage[cell]=[dict(exchange=key[0],symbol=key[1],field="SCAN_"+f.upper(),unit=UNITS[f],day=row.get("day"),
                fetched_at=row.get("fetched_at"),report_id=rid,evidence_sha256=digest,scan_page_sha256=page_sha,
                scan_row_sha256=row_sha,observation_sha256=row["observation_sha256"])]
    from .research_sheet import validate_cells
    validate_cells(cells)
    return dict(report_id=rid,evidence_sha256=digest,scan_page_sha256=page_sha,
        cells=cells,lineage=lineage,columns=dict(zip("ABCDEF",FIELDS)),rows=rows,
        live=False,execution_eligible=False)


def unchanged_literal_lineage(mapped,cells):
    """Only exact literal cells still matching the explicit original mapping.

    Editing a raw value/formula removes that cell's scan lineage; dependent
    formulas inherit only the evidence of current unchanged input literals.
    """
    return {k:deepcopy(refs) for k,refs in mapped["lineage"].items()
            if k in cells and cells[k]==mapped["cells"][k] and not cells[k].startswith("=")}

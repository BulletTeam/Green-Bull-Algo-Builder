"""Least-data, non-executable selected-package projection of an exact modeled IV pin."""
import ast
import io
import json
import tokenize
from .research_evidence import canonical
from .sheet_model_iv import pinned_value
from .option_archive_snapshot import KIND as ARCHIVE_KIND
from .project_package_source import _fields

def project_model_iv(receipt,load_report):
    """Recheck the retained upstream owner receipt, never rerun the model."""
    verified=pinned_value(receipt)
    r=receipt["report"];s=r["source_receipt"];upstream_id=s["report_id"]
    upstream=load_report(upstream_id)
    if (not isinstance(upstream,dict) or upstream.get("private") is not True
            or upstream.get("report_id")!=upstream_id or not isinstance(upstream.get("report"),dict)
            or upstream.get("evidence_sha256")!=s["evidence_sha256"]):
        raise ValueError("exact private modeled IV upstream source required")
    a=upstream["report"]
    if (canonical(a)[1]!=s["evidence_sha256"] or a.get("snapshot_kind")!=ARCHIVE_KIND
            or a.get("exchange")!="OPTION_ARCHIVE" or a.get("timeframe")!="intraday"
            or a.get("source")!="central_upstox_option_archive" or a.get("point_in_time_verified") is not False
            or a.get("live") is not False or a.get("execution_eligible") is not False):
        raise ValueError("modeled IV upstream evidence mismatch")
    scope=a["source_scope"]
    if (scope.get("source_acquisition_available") is not False
            or any(scope.get(k)!=s.get(k) for k in ("underlying","day","expiry"))
            or a["source_snapshot_sha256"]!=s["archive_scope_sha256"]
            or canonical(dict(scope=scope,spot=a["bars"],series=a["series"],pairs=a["pairs"]))[1]!=s["archive_scope_sha256"]):
        raise ValueError("modeled IV upstream archive scope mismatch")
    series=[x for x in a["series"] if x["contract"].get("series_id")==s["contract"].get("series_id")]
    spot=[x for x in a["bars"] if x["close_ms"]==s["close_ms"]]
    if len(series)!=1 or len(spot)!=1 or series[0]["contract"]!=s["contract"]:
        raise ValueError("modeled IV upstream contract or spot receipt missing")
    option=[x for x in series[0]["points"] if x["close_ms"]==s["close_ms"]]
    if (len(option)!=1 or option[0]!=s["option_row"] or spot[0]!=s["spot_row"]
            or canonical(option[0])[1]!=s["option_row_sha256"] or canonical(spot[0])[1]!=s["spot_row_sha256"]
            or option[0].get("source_batch_sha256")!=s["source_batch_sha256"]
            or option[0].get("close_time")!=s.get("closed_at") or spot[0].get("close_time")!=s.get("closed_at")
            or option[0].get("minute")!=spot[0].get("minute") or r.get("as_of")!=s.get("closed_at")
            or s.get("source")!=a["source"] or s["contract"].get("expiry")!=scope["expiry"]
            or s.get("source_acquired_at") is not None or s.get("point_in_time_verified") is not False):
        raise ValueError("modeled IV exact upstream rows mismatch")
    # Only this derived result, explicit model assumptions, public contract
    # descriptor, clocks and hashes. Neither source UUID nor original rows.
    projection=_fields(r,("snapshot_kind","exchange","symbol","timeframe","as_of","source","state",
        "implied_volatility_pct","repriced_premium","unit","provider_reported","point_in_time_verified","live","execution_eligible"))
    projection["assumptions"]=_fields(r["assumptions"],("risk_free_rate_pct","nominal_expiry_cutoff_ist",
        "remaining_seconds","year_fraction","year_basis","dividend_yield_assumed_zero"))
    projection["source_receipt"]=_fields(s,("evidence_sha256","archive_scope_sha256","source","underlying","day","expiry",
        "close_ms","closed_at","option_row_sha256","spot_row_sha256","source_batch_sha256","source_acquired_at","point_in_time_verified"))
    projection["source_receipt"]["contract"]=_fields(s["contract"],("strike","option_type","expiry","identity_certified"))
    projection["limitations"]=["Derived modeled IV from exact retained matched closes, not provider IV, a quote, trade or forecast.",
        "Underlying archived report identity and raw spot/option observations are omitted; original receipt digests are provenance only, not sufficient to reproduce model inversion."]
    # Bind alias to entire original model receipt hash. It is not an ID any
    # workspace endpoint or GB.IV calculation can resolve.
    alias="MODEL_IV_SHA256:"+verified["evidence_sha256"]
    return dict(source_ref=alias,evidence_sha256=verified["evidence_sha256"],created_at=receipt["created_at"],
                projection_sha256=canonical(projection)[1],source_report_complete=False,report=projection),upstream_id

def model_formula_display(raw,aliases):
    """Rewrite only exact literal GB.IV pin arguments, without executing formulas."""
    if not raw.startswith("="):return raw,set()
    try:
        tokens=[t for t in tokenize.generate_tokens(io.StringIO(raw[1:]).readline)
                if t.type not in (tokenize.NL,tokenize.NEWLINE,tokenize.INDENT,tokenize.DEDENT,tokenize.ENDMARKER)]
    except (tokenize.TokenError,IndentationError):
        raise ValueError("invalid modeled IV sheet formula") from None
    used=set();replacements=[]
    for i in range(len(tokens)-5):
        if [t.string for t in tokens[i:i+4]]!=["GB",".","IV","("]:continue
        token=tokens[i+4]
        if token.type!=tokenize.STRING or tokens[i+5].string!=")":continue
        try:value=ast.literal_eval(token.string)
        except (SyntaxError,ValueError):raise ValueError("invalid modeled IV literal") from None
        if not isinstance(value,str) or value not in aliases:continue
        if token.start[0]!=1 or token.end[0]!=1:raise ValueError("multiline modeled IV formula not supported")
        used.add(value);replacements.append((token.start[1]+1,token.end[1]+1,json.dumps(aliases[value])))
    for a,b,value in reversed(replacements):raw=raw[:a]+value+raw[b:]
    return raw,used

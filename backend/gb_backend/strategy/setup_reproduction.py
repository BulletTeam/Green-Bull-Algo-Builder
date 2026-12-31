"""Bounded reproducible owner research package; no database/provider replay."""
from datetime import date
from hashlib import sha256
from pathlib import Path
from importlib import import_module
import json
import platform
import re
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page

MAX_EXPORT_BYTES=4*1024*1024
METHOD="saved_setup_reproduction_v1"
COMPONENTS={
    "setup_scan":"gb_backend.strategy.setup_scan",
    "setup_sources":"gb_backend.strategy.setup_sources",
    "setup_evidence":"gb_backend.strategy.setup_evidence",
    "setup_contracts":"gb_backend.strategy.setup_contracts",
    "setup_paired_index":"gb_backend.strategy.setup_paired_index",
    "setup_context":"gb_backend.strategy.setup_context",
    "setup_premium_context":"gb_backend.strategy.setup_premium_context",
    "setup_eligibility":"gb_backend.strategy.setup_eligibility",
    "setup_mapped_archive":"gb_backend.strategy.setup_mapped_archive",
    "mapped_session":"gb_backend.strategy.mapped_session",
    "derivative_identity":"gb_backend.database.derivative_identity",
    "normalizer":"gb_backend.execution.pg_order_lifecycle",
    "saved_revision":"gb_backend.strategy.pg_strategy_library",
    "research_canonical":"gb_backend.ai.research_evidence",
    "scan_receipts":"gb_backend.ai.scan_receipts",
    "setup_reproduction":"gb_backend.strategy.setup_reproduction",
}


def components(engine):
    files={"builder_engine":getattr(engine,"__file__",None)}
    files.update({key:getattr(import_module(module),"__file__",None) for key,module in COMPONENTS.items()})
    result={}
    for key,path in files.items():
        if path is None:raise ValueError("exact setup evaluator source unavailable")
        try:result[key]=sha256(Path(path).read_bytes()).hexdigest()
        except OSError:raise ValueError("exact setup evaluator source unavailable") from None
    return result


def runtime_evidence(engine):
    return dict(python=platform.python_version(),numpy=engine.np.__version__,pandas=engine.pd.__version__)


def require_hash(value):
    if not isinstance(value,str) or not re.fullmatch("[0-9a-f]{64}",value):raise ValueError("exact evidence hash required")
    return value


def saved_snapshot(saved):
    # Only immutable revision inputs; never export Library sharing code,
    # owner identity, visibility metadata or other account records.
    from .pg_strategy_library import verify_saved_revision
    keys=("strategy_id","name","instrument","snapshot_hash","settings")
    result={key:saved[key] for key in keys}
    verify_saved_revision(dict(name=result["name"],instrument=result["instrument"],settings=result["settings"],
                              revision_hash=result["snapshot_hash"]))
    return result


def _bounded(raw):
    encoded=raw.encode("utf-8")
    if len(encoded)>MAX_EXPORT_BYTES:raise ValueError("setup_reproduction_size_limit")
    return encoded


def prepare(saved,request,inputs,receipt,*,engine=None):
    from .setup_scan import engine_module
    engine=engine or engine_module();s=saved_snapshot(saved)
    if receipt!=seal_page(receipt) or receipt.get("execution_eligible") is not False or receipt.get("live") is not False:
        raise ValueError("invalid research receipt")
    if (request["strategy_id"],request["snapshot_hash"])!=(s["strategy_id"],s["snapshot_hash"]) or (receipt["strategy_id"],receipt["snapshot_hash"])!=(s["strategy_id"],s["snapshot_hash"]):
        raise ValueError("setup revision mismatch")
    if (receipt["start"],receipt["end"])!=(request["start"],request["end"]) or receipt["instrument"]!=s["instrument"] or receipt["source"]!=("dhan_intraday" if s["instrument"]=="MAPPED" else request.get("spot_source","legacy_gb_spot")):
        raise ValueError("setup receipt date/source scope mismatch")
    payload=dict(schema_version=1,method=METHOD,execution_eligible=False,live=False,
        strategy_revision=s,request=request,input_snapshot=inputs,input_snapshot_sha256=canonical(inputs)[1],
        evaluated_receipt=receipt,component_sha256=components(engine),runtime=runtime_evidence(engine),
        point_in_time_verified=False,limitations=["Exact exported retained source rows only; no provider or current archive lookup.",
            "Component hashes identify the evaluator source; runtime versions are recorded, not a provider/exchange certification.",
            "Independent replay verifies condition evidence only, never execution, risk approval, historical availability or fills."])
    payload["package_sha256"]=canonical(payload)[1]
    raw=canonical(payload)[0];encoded=_bounded(raw)
    return dict(method=METHOD,evidence_sha256=receipt["evidence_sha256"],package_sha256=payload["package_sha256"],
                file_sha256=sha256(encoded).hexdigest(),byte_count=len(encoded),export_json=raw,execution_eligible=False,live=False)


def reproduce(export_json,*,engine=None):
    """Independent offline re-evaluation from the exported exact inputs only."""
    from .setup_scan import scan,date_window,engine_module
    from .setup_context import scan_context,context_window
    from .setup_premium_context import scan_premium_context
    from .setup_mapped_archive import evaluate_mapped
    from datetime import datetime,timezone,timedelta
    engine=engine or engine_module()
    if not isinstance(export_json,str):raise ValueError("expected exact package JSON")
    _bounded(export_json)
    package=json.loads(export_json)
    keys={"schema_version","method","execution_eligible","live","strategy_revision","request","input_snapshot",
          "input_snapshot_sha256","evaluated_receipt","component_sha256","runtime","point_in_time_verified","limitations","package_sha256"}
    if (not isinstance(package,dict) or set(package)!=keys or package["schema_version"]!=1 or package["method"]!=METHOD or
        package["execution_eligible"] is not False or package["live"] is not False or package["point_in_time_verified"] is not False):
        raise ValueError("invalid setup reproduction envelope")
    if canonical({k:v for k,v in package.items() if k!="package_sha256"})[1]!=require_hash(package["package_sha256"]):raise ValueError("setup package digest mismatch")
    if package["component_sha256"]!=components(engine):raise ValueError("exact setup evaluator component revision unavailable")
    inputs=package["input_snapshot"]
    if canonical(inputs)[1]!=require_hash(package["input_snapshot_sha256"]):raise ValueError("setup input snapshot digest mismatch")
    s=saved_snapshot(package["strategy_revision"]);request=package["request"]
    required={"strategy_id","snapshot_hash","start","end"}
    if not isinstance(request,dict) or not required<=set(request)<=required|{"context_start","spot_source"}:
        raise ValueError("invalid setup reproduction request")
    if (s["strategy_id"],s["snapshot_hash"])!=(request["strategy_id"],request["snapshot_hash"]):raise ValueError("setup revision mismatch")
    today=datetime.now(timezone(timedelta(hours=5,minutes=30))).date()
    start,end=date_window(request["start"],request["end"],today);source=request.get("spot_source","legacy_gb_spot")
    kind=inputs["kind"]
    if kind=="session_local" and set(inputs) in ({"kind","spot_rows"},{"kind","dataset"}) and "context_start" not in request and s["instrument"]!="MAPPED":
        dataset=inputs.get("dataset")
        if dataset is None:
            result=scan(s,inputs["spot_rows"],start,end,engine=engine,spot_source=source)
        else:
            result=scan(s,dataset["spot"],start,end,engine=engine,
                contract_data=dataset if dataset["scope"]["option_archive"] is not None else None,
                secondary_data=dataset.get("secondary"),spot_source=source)
    elif kind=="spot_context" and set(inputs)=={"kind","archive"} and "context_start" in request and s["instrument"]!="MAPPED":
        first=context_window(request["context_start"],start,end,today)
        result=scan_context(s,inputs["archive"],first,start,end,engine=engine,spot_source=source)
    elif kind=="premium_context" and set(inputs)=={"kind","dataset"} and "context_start" in request and s["instrument"]!="MAPPED":
        first=context_window(request["context_start"],start,end,today)
        result=scan_premium_context(s,inputs["dataset"],first,start,end,engine=engine,spot_source=source)
    elif kind=="mapped" and set(inputs)=={"kind","archive"} and set(request)==required and s["instrument"]=="MAPPED":
        result=evaluate_mapped(s,inputs["archive"],start,end,engine=engine)
    else:raise ValueError("setup raw input mode differs from exact request")
    if result!=package["evaluated_receipt"] or result!=seal_page(result):raise ValueError("independent setup evidence differs")
    return dict(state="reproduced",execution_eligible=False,evidence_sha256=result["evidence_sha256"],
                package_sha256=package["package_sha256"],runtime_match=runtime_evidence(engine)==package["runtime"],receipt=result)


if __name__=="__main__":
    import sys
    if len(sys.argv)!=2:raise SystemExit("Usage: python -m gb_backend.strategy.setup_reproduction exported-package.json")
    path=Path(sys.argv[1])
    if path.stat().st_size>MAX_EXPORT_BYTES:raise SystemExit("setup_reproduction_size_limit")
    result=reproduce(path.read_text(encoding="utf-8"))
    print(canonical({k:v for k,v in result.items() if k!="receipt"})[0])

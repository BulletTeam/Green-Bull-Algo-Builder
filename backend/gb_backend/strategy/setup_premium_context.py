"""One exact premium contract finite seed research, no dynamic mapping."""
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page
from .setup_scan import engine_module,normalized
from .setup_contracts import exact_contracts,selected_key
from .setup_context import scan_context
from .setup_eligibility import grouped_spot,gap_evidence,gate_evidence
from datetime import date


def premium_context_key(settings):
    cases=[c for c in settings["cases"] if c["on"]]
    if (settings["general"]["chart"]!="prem" or settings["general"].get("secondary_index") is not None
        or len(cases)!=1 or len(cases[0]["legs"])!=1 or cases[0]["trigger"]=="time"):
        raise ValueError("premium context requires one enabled condition case and one exact selected contract")
    key=selected_key(cases[0]["legs"][0])
    if key is None:raise ValueError("premium context requires fixed strike and selected expiry")
    return key


def scan_premium_context(saved,dataset,first,start,end,*,engine=None,spot_source="legacy_gb_spot"):
    engine=engine or engine_module();settings=normalized(engine,saved["settings"])
    key=premium_context_key(settings)
    if end.isoformat()>key[0]:raise ValueError("premium context cannot continue after saved contract expiry")
    scope=dataset["scope"]
    if scope.get("spot_source")!=spot_source:raise ValueError("premium context spot scope mismatch")
    bindings=exact_contracts(saved["instrument"],dataset,first,end,[key])
    if key not in bindings:raise ValueError("exact retained premium contract unavailable")
    item=bindings[key];identity=item["identity"];calendar=dataset["option_calendar"]
    segment="BSE_FNO" if saved["instrument"]=="SEN" else "NSE_FNO"
    if any(row.get("segment")!=segment for row in calendar.values()):raise ValueError("premium context calendar segment mismatch")
    rows=[row for d in sorted(item["days"]) for row in item["days"][d]]
    archive=dict(scope=dict(instrument=saved["instrument"],first=first.isoformat(),last=end.isoformat(),source=spot_source),
                 rows=rows,calendar=calendar)
    # Never pass associated spot rows into the canonical premium indicator engine.
    binding={k:identity[k] for k in ("series_id","source_key","metadata_digest","expiry","option_type","strike")}
    result=scan_context(saved,archive,first,start,end,engine=engine,spot_source=spot_source,premium_contract=binding)
    # Spot gap is a distinct general filter; do not calculate it using
    # premium prices. No derivative calendar substitutes for spot continuity.
    grouped=grouped_spot(dataset["spot"])
    for day in result["days"]:
        d=date.fromisoformat(day["day"])
        gap=gap_evidence(engine,settings["general"],grouped,d,source=spot_source)
        for case in day["cases"]:
            case["eligibility"]=gate_evidence(settings["cases"][case["case_index"]],settings["general"],d,gap)
    result.update(contract_dataset_sha256=canonical(dataset)[1],method="builder_exact_premium_retained_complete_prefix_v1",
                  associated_spot_observations=len(dataset["spot"]))
    return seal_page(result)

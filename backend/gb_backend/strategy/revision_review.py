"""Read-only saved strategy review using the real Builder normalizer.

This is configuration inspection, not a simulation, order preflight or certification.
No market data, account routing, broker APIs or strategy state are modified.
"""
import sys
from pathlib import Path
from .pg_strategy_library import export_owned
from desk_auth import Denied

def owned_revision(c,owner,strategy_id,revision):
    """Resolve an exact active owner-scoped immutable saved revision."""
    if not isinstance(revision,str) or len(revision)!=64 or any(c not in "0123456789abcdef" for c in revision):
        raise Denied("invalid_strategy")
    saved=export_owned(c,owner,strategy_id)
    if saved["snapshot_hash"]!=revision:raise Denied("not_found")
    return saved

def review(c,owner,strategy_id,revision):
    saved=owned_revision(c,owner,strategy_id,revision)
    settings=saved["settings"]
    if not settings["cases"]:raise Denied("invalid_strategy")
    # Reuse the same locked one-minute normalization as confirmed run review.
    from gb_backend.execution.pg_order_lifecycle import _normalized_review_settings
    builder=str(Path(__file__).resolve().parents[3]/"builder")
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder as engine
    try:
        st,_=_normalized_review_settings(engine,settings)
        g=st["general"];cases=[]
        for i,case in enumerate(st["cases"]):
            start,end=engine.case_entry_bounds(g,case)
            if not isinstance(start,int) or not isinstance(end,int) or (case["on"] and start>end):
                raise ValueError("invalid case window")
            legs=[dict(action=leg["action"],option_type=leg["opt"],role=leg["role"],expiry=leg["exp"],
                       lots=leg["lots"],strike_mode=leg["strike"]["mode"],partial_targets=leg["tg"]["on"],
                       stop_mode=leg["sl"]["mode"],target_mode=leg["tp"]["mode"]) for leg in case["legs"]]
            original_legs=settings["cases"][i].get("legs") or []
            notes=[]
            if len(original_legs)==len(legs):
                for raw,normalized in zip(original_legs,legs):
                    if "lots" in raw and raw["lots"]!=normalized["lots"]:
                        notes.append("Saved leg lots differ from normalized leg lots; inspect sizing before use.")
            cases.append(dict(normalization_notes=notes,case_index=i,enabled=bool(case["on"]),trigger=case["trigger"],
                              entry_start=engine.hm_str(start),entry_end=engine.hm_str(end),legs=legs,
                              entry_conditions=sum(bool(x["on"]) for x in case["entry"]),
                              exit_conditions=sum(bool(x["on"]) for x in case["exit"]),
                              dynamic_adjustment=case["basket"]["adjust"],reentry=case["basket"]["reentry"]))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
        raise Denied("strategy_normalization_unavailable") from None
    return dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],instrument=saved["instrument"],
                timeframe=g["tf"],signal_chart=g["chart"],cases=cases,source="shared_builder_normalization",
                normalized_only=True,backtest_performed=False,execution_eligible=False,
                live_orders_enabled=False,limitations=["Configuration normalization only; no historical evaluation or fill validation.",
                "Exact historical option contracts, expiries, quantities and source coverage are required for backtest.",
                "This review does not authorize a Paper or Live start."])

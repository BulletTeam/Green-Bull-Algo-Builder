"""Read-only saved strategy review using the real Builder normalizer.

This is configuration inspection, not a simulation, order preflight or certification.
No market data, account routing, broker APIs or strategy state are modified.
"""
import sys
import math
from copy import deepcopy
from pathlib import Path
from .pg_strategy_library import export_owned
from .setup_evidence import slot_definition
from desk_auth import Denied

def owned_revision(c,owner,strategy_id,revision):
    """Resolve an exact active owner-scoped immutable saved revision."""
    if not isinstance(revision,str) or len(revision)!=64 or any(c not in "0123456789abcdef" for c in revision):
        raise Denied("invalid_strategy")
    saved=export_owned(c,owner,strategy_id)
    if saved["snapshot_hash"]!=revision:raise Denied("not_found")
    return saved

def _condition_summary(rows):
    active=[row for row in rows if row["on"]]
    depth=maximum=0
    for row in active:
        depth+=row.get("group_open",0)
        maximum=max(maximum,depth)
        depth-=row.get("group_close",0)
    return dict(enabled=len(active),disabled=len(rows)-len(active),
                max_group_depth=maximum,explicit_groups=maximum>0,
                evaluation_order="explicit_parentheses_then_left_to_right",
                rows=deepcopy(rows))


def _review_leg(leg):
    return dict(action=leg["action"],option_type=leg["opt"],role=leg["role"],expiry=leg["exp"],
                expiry_date=leg.get("expiry_date") if leg["exp"]=="selected" else None,
                lots=leg["lots"],strike_mode=leg["strike"]["mode"],partial_targets=leg["tg"]["on"],
                stop_mode=leg["sl"]["mode"],target_mode=leg["tp"]["mode"],
                strike=deepcopy(leg["strike"]),stop=deepcopy(leg["sl"]),
                target=deepcopy(leg["tp"]),trailing=deepcopy(leg["trail"]),
                breakeven=deepcopy(leg["be"]),partial_target_rules=deepcopy(leg["tg"]))


def _assert_finite(value):
    if isinstance(value,float) and not math.isfinite(value):
        raise ValueError("nonfinite strategy setting")
    if isinstance(value,dict):
        for item in value.values():_assert_finite(item)
    elif isinstance(value,(list,tuple)):
        for item in value:_assert_finite(item)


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
            legs=[_review_leg(leg) for leg in case["legs"]]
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
                              dynamic_adjustment=case["basket"]["adjust"],reentry=case["basket"]["reentry"],
                              entry_rule_review=_condition_summary(case["entry"]),
                              entry_research_conditions=[slot_definition(row) for row in case["entry"]],
                              exit_rule_review=_condition_summary(case["exit"]),
                              entry_time=case["entry_time"],time_stop=case["time_stop"],
                              basket_risk=deepcopy(case["basket"])))
        sizing={k:g[k] for k in ("capital","lots","size_mode","risk_pct","max_lots")}
        limits={k:g[k] for k in ("max_trades","day_loss","day_profit","win_from","win_to","sqoff",
                                 "min_dte","max_dte","skip_expiry_day","delay","dows")}
        costs={k:g[k] for k in ("brokerage","slip","charges_pct","margin_naked","margin_hedged")}
        _assert_finite([cases,sizing,limits,costs])
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
        raise Denied("strategy_normalization_unavailable") from None
    return dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],instrument=saved["instrument"],
                timeframe=g["tf"],signal_chart=g["chart"],cases=cases,source="shared_builder_normalization",
                sizing=sizing,configured_limits=limits,modeled_cost_inputs=costs,
                normalized_only=True,backtest_performed=False,execution_eligible=False,
                live_orders_enabled=False,limitations=["Configuration normalization only; no historical evaluation or fill validation.",
                "Exact historical option contracts, expiries, quantities and source coverage are required for backtest.",
                "This review does not authorize a Paper or Live start."])

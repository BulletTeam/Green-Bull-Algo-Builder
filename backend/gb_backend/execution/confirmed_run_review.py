"""Read-only run review from pinned saved settings and completed option candles.

No browser strategy inputs, order reservation, broker mutation or inferred fills.
The shared evaluator owns all exit rules. A missing or ambiguous case-leg mapping
is unavailable rather than guessed. This reviews confirmed positions; it does
not certify how a broker entry was selected or authorize an exit.
"""
from datetime import date,datetime
from pathlib import Path
from uuid import UUID
import sys
from groww_paper_candles import IST
from .pg_order_lifecycle import (
    q, _normalized_review_settings, review_confirmed_single_leg_exit,
    review_confirmed_basket_exit,
)


def review_scope(state, now):
    """Only same-session, settled, non-flat observations can be reviewed."""
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("aware review clock required")
    if state["execution_mode"]!="live" or state["source"]!="live_run_broker_evidence":
        raise ValueError("invalid confirmed review scope")
    if state["pending_bindings"]:return "pending_reconciliation"
    if not any(l["remaining_quantity"] for l in state["legs"]):return "flat"
    if now.astimezone(IST).date().isoformat()!=state["session_day"]:return "session_changed"
    if len(state["legs"])>24:return "review_contract_budget_exceeded"
    return None


def project_confirmed_review(c,owner,run_id,state,samples,now,*,engine=None):
    """Owner-scoped, non-executable projection from the existing review gates."""
    if state["run_id"]!=str(run_id):raise ValueError("run review identity mismatch")
    base=dict(source="confirmed_run_exit_review",run_id=str(run_id),
              account_id=state["account_id"],session_day=state["session_day"],
              reviewed_at=now.isoformat(),execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason,candidates=[])
    status=review_scope(state,now)
    if status:return blocked(status)
    # Resolve only the immutable revision retained on THIS run, never a public
    # strategy owned by another user or the newest edited revision.
    settings=q(c,"""SELECT l.settings FROM gb_private.strategy_runs r
        JOIN gb_private.strategy_library l ON l.owner_id=r.owner_id
          AND l.strategy_id=r.strategy_id AND l.revision_hash=r.strategy_revision
          AND l.instrument=r.instrument
        WHERE r.owner_id=:u AND r.run_id=:r AND r.execution_mode='live'""",
        u=owner,r=run_id).scalar()
    if settings is None:return blocked("saved_revision_unavailable")
    try:
        if engine is None:
            builder=str(Path(__file__).resolve().parents[3]/"builder")
            if builder not in sys.path:sys.path.insert(0,builder)
            import algo_builder as engine
        _,cases=_normalized_review_settings(engine,settings)
        if len(cases)!=1 or len(cases[0]["legs"])!=len(state["legs"]):
            return blocked("case_leg_mapping_unavailable")
        case=cases[0]
        if any(x.get("on") for x in case["exit"]):
            return blocked("condition_exit_evidence_required")
        ordered=[]
        for spec in case["legs"]:
            matches=[l for l in state["legs"] if l["entry_side"]==spec["action"].lower()
                     and l["contract_identity"]["option_type"]==spec["opt"]]
            if len(matches)!=1 or matches[0] in ordered:
                return blocked("case_leg_mapping_unavailable")
            ordered.append(matches[0])
        entries=[datetime.fromisoformat(m["timestamp"]).astimezone(IST)
                 for m in state["markers"] if m["kind"]=="entry"]
        if not entries:return blocked("entry_time_unavailable")
        local=now.astimezone(IST)
        start=max(entries)
        if start.date()!=local.date() or start>=local:return blocked("entry_time_unavailable")
        day=(local.date()-date(1970,1,1)).days*1440
        first=day+start.hour*60+start.minute+1
        cutoff=day+min(local.hour*60+local.minute,930)
        if first>=cutoff:return blocked("awaiting_completed_post_fill_bar")
        def series(leg):
            contract=leg["contract_identity"]
            key=(contract["exchange"],contract["groww_symbol"])
            rows=samples.get(key,[])
            selected={}
            for row in rows:
                if not isinstance(row,(tuple,list)) or len(row)!=6 or type(row[0]) is not int:
                    raise ValueError("invalid review sample")
                if first<=row[0]<cutoff:
                    if row[0] in selected:raise ValueError("duplicate review sample")
                    selected[row[0]]=tuple(row[1:5])
            return selected
        series_by_leg=[series(leg) for leg in ordered]
        if any(set(rows)!=set(range(first,cutoff)) for rows in series_by_leg):
            return blocked("incomplete_post_fill_bars")
        if len(ordered)==1:
            leg=ordered[0];rows=series_by_leg[0]
            result=review_confirmed_single_leg_exit(c,owner,run_id,UUID(leg["leg_id"]),
                engine=engine,settings=settings,contract=leg["contract_identity"],
                bars=[(minute,*rows[minute]) for minute in range(first,cutoff)],now=now)
            candidates=[dict(leg_id=leg["leg_id"],contract=leg["contract_identity"],
                side=result["side"],quantity=result["quantity"])] if result["state"]=="exit_signal_review" else []
            if candidates and "target_tag" in result:
                candidates[0].update(target_tag=result["target_tag"],target_quantity=result["target_quantity"])
        else:
            keys=[(l["contract_identity"]["exchange"],l["contract_identity"]["groww_symbol"]) for l in ordered]
            marks=[(minute,{key:rows[minute][3] for key,rows in zip(keys,series_by_leg)})
                   for minute in range(first,cutoff)]
            result=review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,
                leg_ids=[UUID(l["leg_id"]) for l in ordered],bars=marks,now=now)
            candidates=result["legs"]
    except (ImportError,ValueError,TypeError,KeyError,OverflowError):
        return blocked("review_evidence_unavailable")
    # Expose only the evaluator's actual-position decision, no threshold price
    # represented as an executable order price, and no stored private settings.
    fields={k:result[k] for k in ("reason","trigger_minute","historical_trigger") if k in result}
    return dict(base,state=result["state"],candidates=[
        {**{k:x[k] for k in ("leg_id","side","quantity","target_tag","target_quantity") if k in x},
         "symbol":x["contract"]["trading_symbol"]} for x in candidates],**fields)

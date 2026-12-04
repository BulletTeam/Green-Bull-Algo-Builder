"""Serial reservation of confirmed single-leg and whole-basket exits.

Trusted host only. No order transport, activation or automatic retries.
Run ownership, review and reservation occur under the existing transaction
lock. The host supplies a fresh, separately validated execution-account
limit, never a historical signal candle price.
"""
from datetime import date, datetime
from hashlib import sha256
from uuid import UUID, uuid5
from groww_paper_candles import IST
from .pg_order_lifecycle import (
    _live_run, read_live_run_state, review_confirmed_basket_exit,
    stage_live_order_attempt, review_confirmed_single_leg_exit, _normalized_review_settings,
)


def reserve_next_basket_close(c,owner,run_id,*,engine,settings,leg_ids,bars,
                              now,limit_evidence,catalog,spot_samples=None):
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid basket coordination time")
    _live_run(c,owner,run_id)
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(state,**fields):return dict(base,state=state,**fields)
    state=read_live_run_state(c,owner,run_id)
    if state["pending_bindings"]:
        return result("pending_reconciliation",pending_bindings=state["pending_bindings"])
    review=review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,
        leg_ids=leg_ids,bars=bars,now=now,spot_samples=spot_samples)
    if review["state"]!="basket_exit_signal_review":
        return result(review["state"])
    # Always close short exposure first. Do not reserve another leg until
    # this attempt is terminal and its actual filled quantity is reconciled.
    candidate=review["legs"][0]
    return _reserve_reviewed_exit(c,owner,run_id,state,candidate,review,now,
                                  limit_evidence,catalog,namespace="basket-close")


def reserve_single_leg_close(c,owner,run_id,leg_id,*,engine,settings,contract,bars,
                             now,limit_evidence,catalog,condition_samples=None):
    """Reserve only the shared evaluator's next confirmed unmet exit.

    Trusted host supplies route-verified bars and independent limit evidence.
    For condition exits, supply complete session rows on the configured chart,
    never precomputed signal minutes. Target allocation is evaluator-derived.
    This does not submit an order or authorize execution.
    """
    if not isinstance(now,datetime) or now.utcoffset() is None or not isinstance(leg_id,UUID):
        raise ValueError("invalid single leg coordination scope")
    _live_run(c,owner,run_id)
    state=read_live_run_state(c,owner,run_id)
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    if state["pending_bindings"]:
        return dict(base,state="pending_reconciliation",pending_bindings=state["pending_bindings"])
    if len(state["legs"])!=1 or state["legs"][0]["leg_id"]!=str(leg_id):
        return dict(base,state="single_leg_run_required")
    # The same canonical condition evaluator used by history and basket exits
    # derives single-leg signals here. The underlying ledger reviewer still
    # verifies the exact saved revision, actual fill timeline and all bars.
    st,cases=_normalized_review_settings(engine,settings)
    exit_signal_minutes=None
    if len(cases)==1 and len(cases[0]["legs"])==1 and any(
            x.get("on",True) for x in cases[0]["exit"]):
        local=now.astimezone(IST)
        if local.date().isoformat()!=state["session_day"]:
            return dict(base,state="session_changed")
        if not state["legs"][0]["remaining_quantity"]:
            return dict(base,state="flat")
        day=(local.date()-date(1970,1,1)).days*1440
        cutoff=day+min(local.hour*60+local.minute,930)
        if (not isinstance(bars,list) or not bars
                or not all(isinstance(row,(tuple,list)) and len(row)==5
                           and type(row[0]) is int for row in bars)):
            return dict(base,state="incomplete_post_fill_bars")
        first=bars[0][0]
        if not day+555<=first<cutoff or [r[0] for r in bars]!=list(range(first,cutoff)):
            return dict(base,state="incomplete_post_fill_bars")
        from .confirmed_run_review import completed_condition_minutes
        error,exit_signal_minutes=completed_condition_minutes(
            engine,st,cases[0],condition_samples,day,first,cutoff)
        if error:return dict(base,state=error)
        if st["general"]["chart"]=="prem":
            # A premium condition cannot be evaluated on a different series
            # than the confirmed post-fill risk/exit evaluation.
            selected=[tuple(row[:5]) for row in condition_samples if first<=row[0]<cutoff]
            if selected!=[tuple(row) for row in bars]:
                return dict(base,state="condition_premium_series_mismatch")
    review=review_confirmed_single_leg_exit(c,owner,run_id,leg_id,engine=engine,
        settings=settings,contract=contract,bars=bars,now=now,exit_signal_minutes=exit_signal_minutes)
    if review["state"]!="exit_signal_review":
        return dict(base,state=review["state"])
    candidate=dict(leg_id=str(leg_id),contract=contract,side=review["side"],quantity=review["quantity"])
    return _reserve_reviewed_exit(c,owner,run_id,state,candidate,review,now,
                                  limit_evidence,catalog,namespace="single-close")


def _reserve_reviewed_exit(c,owner,run_id,state,candidate,review,now,limit_evidence,catalog,*,namespace):
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(status,**fields):return dict(base,state=status,**fields)
    leg=next(l for l in state["legs"] if l["leg_id"]==candidate["leg_id"])
    if leg["exit_attempts"] and leg["exit_attempts"][-1]["filled_quantity"]==0:
        return result("zero_fill_exit_requires_review",leg_id=leg["leg_id"])
    if not isinstance(limit_evidence,dict) or set(limit_evidence)!={
            "account_id","contract","side","quantity","limit_price","observed_at"}:
        return result("fresh_execution_limit_required",candidate=candidate)
    stamp=limit_evidence["observed_at"]
    if (not isinstance(stamp,datetime) or stamp.utcoffset() is None
            or not 0<=(now-stamp).total_seconds()<=5
            or limit_evidence["account_id"]!=state["account_id"]
            or limit_evidence["contract"]!=candidate["contract"]
            or limit_evidence["side"]!=candidate["side"]
            or type(limit_evidence["quantity"]) is not int
            or limit_evidence["quantity"]!=candidate["quantity"]):
        return result("stale_or_mismatched_execution_limit",candidate=candidate)
    if not 555<=now.astimezone(IST).hour*60+now.astimezone(IST).minute<930:
        return result("outside_regular_session")
    lid=UUID(leg["leg_id"])
    index=len(leg["exit_attempts"])+1
    attempt_id=uuid5(run_id,namespace+":"+str(lid)+":"+str(index))
    reference="GB"+sha256(attempt_id.bytes).hexdigest()[:18].upper()
    contract=candidate["contract"]
    # Use the immutable original broker binding for order terms. The review
    # contract is the validated catalog identity, not a replacement route.
    original=leg["contract"]
    if (contract["trading_symbol"],contract["exchange"],contract["segment"])!=(
            original["symbol"],original["exchange"],original["segment"]):
        raise ValueError("basket close contract scope mismatch")
    expected=dict(reference=reference,symbol=original["symbol"],
        exchange=original["exchange"],segment=original["segment"],
        product=original["product"],side=candidate["side"],
        quantity=candidate["quantity"],limit_price=limit_evidence["limit_price"],
        session_day=state["session_day"])
    target={k:review[k] for k in ("target_tag","target_quantity") if k in review}
    staged=stage_live_order_attempt(c,owner,run_id,attempt_id,lid,index,expected,catalog,**target)
    return result("reserved_for_review",attempt_id=str(attempt_id),leg_id=str(lid),
        event_index=index,trigger_minute=review["trigger_minute"],reason=review["reason"],
        terms=staged["terms"],**target)

"""Serial reservation of confirmed single-leg and whole-basket exits.

Trusted host only. No order transport, activation or automatic retries.
Run ownership, review and reservation occur under the existing transaction
lock. The host supplies a fresh, separately validated execution-account
limit, never a historical signal candle price.
"""
from datetime import date, datetime
from hashlib import sha256
from decimal import Decimal, InvalidOperation
import json
from uuid import UUID, uuid5
from groww_paper_candles import IST
from .pg_order_lifecycle import (
    _live_run, read_live_run_state, review_confirmed_basket_exit,
    stage_live_order_attempt, review_confirmed_single_leg_exit, _normalized_review_settings,
    _confirmed_review_state, _confirmed_observations_at, _run_contract, q, read_live_attempt,
    confirmed_delta_inputs,
)


def reserve_next_basket_close(c,owner,run_id,*,engine,settings,leg_ids,bars,
                              now,limit_evidence,catalog,spot_samples=None,leg_samples=None):
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid basket coordination time")
    _live_run(c,owner,run_id)
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(state,**fields):return dict(base,state=state,**fields)
    state=read_live_run_state(c,owner,run_id)
    if state["pending_bindings"]:
        return result("pending_reconciliation",pending_bindings=state["pending_bindings"])
    if state.get("basket_abort_requested"):return result("basket_recovery_required")
    review=review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,
        leg_ids=leg_ids,bars=bars,now=now,spot_samples=spot_samples,leg_samples=leg_samples)
    if review["state"]!="basket_exit_signal_review":
        return result(review["state"])
    # Always close short exposure first. Do not reserve another leg until
    # this attempt is terminal and its actual filled quantity is reconciled.
    candidates=review.get("legs")
    if not isinstance(candidates,list) or not candidates or not isinstance(candidates[0],dict):
        return result("basket_exit_evidence_unavailable")
    candidate=candidates[0]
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
    # Under the run lock, a stale review may not exceed the current residual
    # quantity or reverse the direction of the confirmed position.
    matches=[l for l in state["legs"] if l["leg_id"]==candidate.get("leg_id")]
    if len(matches)!=1:
        return result("confirmed_exit_leg_unavailable")
    leg=matches[0]
    remaining=leg.get("remaining_quantity")
    qty=candidate.get("quantity")
    if type(remaining) is not int or type(qty) is not int or not 0<qty<=remaining:
        return result("confirmed_exit_quantity_changed",leg_id=leg["leg_id"])
    side=leg.get("entry_side")
    if side not in ("buy","sell") or candidate.get("side")!=("buy" if side=="sell" else "sell"):
        return result("confirmed_exit_side_mismatch",leg_id=leg["leg_id"])
    identity=leg.get("contract_identity")
    if identity is not None and candidate.get("contract")!=identity:
        return result("confirmed_exit_contract_changed",leg_id=leg["leg_id"])
    if state["session_day"]!=now.astimezone(IST).date().isoformat():
        return result("session_changed")
    if leg["exit_attempts"]:
        previous=leg["exit_attempts"][-1]
        cancel=state.get("cancel_states",{}).get(previous["binding_id"],{})
        replacement=cancel.get("replacement_review_allowed") is True
        if cancel.get("state")=="cancelled_confirmed" and not replacement:
            return result("operator_cancelled_exit_requires_review",leg_id=leg["leg_id"])
        if previous["filled_quantity"]==0 and not replacement:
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
        if namespace!="basket-recovery-close":return result("outside_regular_session")
        from .pg_order_lifecycle import _live_run
        if _live_run(c,owner,run_id)["snapshot"].get("_certified_execution_provider")!="kotak":
            return result("outside_regular_session")
        from .kotak_recovery_policy import durable_recovery_window
        if not durable_recovery_window(c,owner,run_id,now):return result("outside_reviewed_recovery_session")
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


def _roll_leg_basis(leg):
    """Immutable original entry basis; observation versions can advance."""
    return {k:leg[k] for k in ("leg_id","entry_side","entry_quantity","contract_identity","contract")}


def _roll_digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),
                             allow_nan=False).encode()).hexdigest()


def _replacement_contract(instrument,catalog,model,old,quantity,session_day):
    """Map the shared model choice to a unique exact execution catalog row."""
    matches=[]
    for row in catalog.values():
        if (row.get("exchange")!=old["exchange"] or row.get("segment")!="FNO"
                or row.get("underlying_symbol_raw")!=old["underlying_symbol"]
                or row.get("underlying_exchange_token_raw")!=old["underlying_token"]
                or row.get("expiry_date_raw")!=model["expiry"]
                or row.get("instrument_type")!=model["option_type"]):
            continue
        try:
            if Decimal(row["strike_price_raw"])==Decimal(str(model["strike"])):
                matches.append(row)
        except (KeyError,InvalidOperation,TypeError):
            continue
    if len(matches)!=1:return None
    row=matches[0]
    try:
        # The tick is used only to validate catalog identity. It is never
        # persisted or returned as a trading price.
        contract=_run_contract(instrument,dict(exchange=row["exchange"],segment="FNO",
            symbol=row["trading_symbol"],session_day=session_day,quantity=quantity,
            limit_price=row["tick_size_raw"]),catalog)
    except (ValueError,KeyError,TypeError,InvalidOperation):
        return None
    if (contract["lot_size"]!=model["lot_size"] or contract["groww_symbol"]==old["groww_symbol"]):
        return None
    return contract



def _roll_history(c,owner,run_id,state,plans,now):
    """Validate completed roll prefix; return closed IDs and original entry time.

    Only append-only observed fills count. Later attempts may exist, but
    cannot rewrite a prior close, replacement or original entry basis.
    """
    if not plans or len(plans)>16:raise ValueError("invalid roll history")
    actual={l["leg_id"]:l for l in state["legs"]}
    original=set(plans[0]["basis"]);known=set(original);closed=set()
    markers=state["markers"]
    initial=[datetime.fromisoformat(m["timestamp"]).astimezone(IST)
             for m in markers if m["kind"]=="entry" and m["leg_id"] in original]
    if not initial or len({(t.date(),t.hour,t.minute) for t in initial})!=1:
        raise ValueError("staggered original entry")
    last=max(initial)
    for plan in plans:
        old=plan["close_leg_id"];new=plan["replacement_leg_id"];qty=plan["quantity"]
        if (set(plan["basis"])!=known or old not in known-closed or new in known
                or new not in actual or qty<=0):
            raise ValueError("roll history identity conflict")
        if any(_roll_leg_basis(actual[lid])!=basis for lid,basis in plan["basis"].items()):
            raise ValueError("roll history basis conflict")
        prefix=[m for m in markers if m["leg_id"] in known and
                (m["kind"]=="entry" or m["kind"]=="exit" and m["leg_id"] in closed)]
        if _roll_digest(prefix)!=plan["entry_markers_digest"]:
            raise ValueError("roll history marker conflict")
        a=actual[old];b=actual[new];exits=a["exit_attempts"]
        entry_id=uuid5(run_id,"initial-entry:"+new)
        entry=read_live_attempt(c,owner,entry_id)
        if (len(exits)!=1 or exits[0]["binding_id"]!=plan["close_attempt_id"]
                or not exits[0]["terminal"] or exits[0]["requested_quantity"]!=qty
                or exits[0]["filled_quantity"]!=qty or a["remaining_quantity"]
                or a["closed_quantity"]!=qty or a["entry_quantity"]!=qty
                or entry["run_id"]!=run_id or str(entry["leg_id"])!=new or entry["event_index"]!=0
                or entry["contract"]!=plan["replacement_contract"]
                or b["contract_identity"]!=plan["replacement_contract"]
                or b["entry_side"]!="sell" or b["entry_quantity"]!=qty
                or entry["terms"]["quantity"]!=qty or entry["terms"]["side"]!="sell"):
            raise ValueError("roll history fill conflict")
        exits=[m for m in markers if m["leg_id"]==old and m["kind"]=="exit"]
        entries=[m for m in markers if m["leg_id"]==new and m["kind"]=="entry"]
        started=datetime.fromisoformat(plan["reserved_at"])
        if (started<=last or started>now or not exits or not entries
                or sum(m["quantity"] for m in exits)!=qty or sum(m["quantity"] for m in entries)!=qty
                or any(m["binding_id"]!=plan["close_attempt_id"] or
                       not started<=datetime.fromisoformat(m["timestamp"])<=now for m in exits)):
            raise ValueError("roll history chronology conflict")
        last_close=max(datetime.fromisoformat(m["timestamp"]) for m in exits)
        if any(m["binding_id"]!=str(entry_id) or
               not last_close<=datetime.fromisoformat(m["timestamp"])<=now for m in entries):
            raise ValueError("roll history chronology conflict")
        last=max(datetime.fromisoformat(m["timestamp"]).astimezone(IST) for m in entries)
        minute=(last.date()-date(1970,1,1)).days*1440+last.hour*60+last.minute
        if minute!=plan["decision_minute"]:raise ValueError("staggered roll requires replay")
        known.add(new);closed.add(old)
    return original,known,closed,max(initial),last

def reserve_first_basket_roll(c,owner,run_id,*,engine,settings,leg_ids,bars,now,
                              spot_samples,dataset,route,limit_evidence,catalog,advance=False,leg_samples=None):
    """First or explicitly advanced roll reservation on a stopped observation run, no dispatch.

    Pin the shared next-open model choice with the first close reservation.
    Only exact full, terminal broker fills unlock one replacement reservation.
    Any partial, changed or expired sequence requires reconciliation.
    Whole-basket risk and spot-condition rules use complete historical replay.
    Competing per-leg exits and re-entry remain unavailable. No real execution authorization.
    """
    from .confirmed_run_review import review_confirmed_basket_replacement
    from .strategy_model_orders import _reserve_initial_candidate
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid roll coordination clock")
    run=_live_run(c,owner,run_id)
    state=_confirmed_review_state(c,owner,run_id,settings)
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(status,**fields):return dict(base,state=status,**fields)
    if state.get("basket_abort_requested"):return result("basket_recovery_required")
    saved_route=q(c,"""SELECT route_binding FROM gb_private.strategy_runs
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
        u=owner,r=run_id).scalar()
    if saved_route is None or saved_route!=route:return result("route_binding_changed")
    local=now.astimezone(IST)
    if local.date().isoformat()!=state["session_day"]:return result("session_changed")
    if state["pending_bindings"]:return result("pending_reconciliation")
    day=(local.date()-date(1970,1,1)).days*1440
    minute=day+local.hour*60+local.minute
    plan=run["snapshot"].get("_first_basket_roll")
    history=run["snapshot"].get("_basket_roll_history",[])
    if history and not plan:return result("roll_ledger_conflict")
    if state.get("basket_mixed_roll_enabled"):
        return _reserve_mixed_basket_roll(c,owner,run_id,run,state,engine=engine,settings=settings,
            leg_ids=leg_ids,bars=bars,leg_samples=leg_samples,now=now,spot_samples=spot_samples,
            dataset=dataset,route=route,limit_evidence=limit_evidence,catalog=catalog,advance=advance)
    closed=set()
    if history:
        try:
            _,_,closed,_,_=_roll_history(c,owner,run_id,state,history,now)
        except (KeyError,TypeError,ValueError,InvalidOperation):
            return result("roll_ledger_conflict")
    previous=plan
    if plan is not None and advance and any(l["leg_id"]==plan["replacement_leg_id"] for l in state["legs"]):
        try:
            _,known,closed,_,_=_roll_history(c,owner,run_id,state,history+[plan],now)
        except (KeyError,TypeError,ValueError,InvalidOperation):
            return result("roll_completion_required")
        if known!={l["leg_id"] for l in state["legs"]}:return result("roll_ledger_conflict")
        plan=None
    if plan is None:
        st,cases=_normalized_review_settings(engine,settings)
        if len(cases)!=1:return result("one_basket_case_required")
        cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,cases[0]))
        if not 1<=int(cfg["rules"]["adj_max"])<=16 or len(history)+(previous is not None)>=int(cfg["rules"]["adj_max"]):
            return result("roll_budget_exhausted")
        if any(x.get("on",True) for x in cases[0]["exit"]) and st["general"]["chart"]!="spot":
            return result("basket_premium_condition_mapping_unavailable")
        review=review_confirmed_basket_replacement(c,owner,run_id,engine=engine,settings=settings,
            leg_ids=leg_ids,bars=bars,now=now,spot_samples=spot_samples,dataset=dataset,route=route)
        if review["state"]!="basket_replacement_model_review":return result(review["state"])
        if (minute>=day+engine.hm(cfg["exit"]["time"]) or
                cfg["entry"].get("end_time") and minute>day+engine.entry_window_minute(cfg["entry"]["end_time"])):
            return result("roll_window_expired")
        if not day+555<=minute<day+930:return result("outside_regular_session")
        time_stop=int(float(cases[0].get("time_stop",0) or 0))
        if time_stop>0:
            entry=min(datetime.fromisoformat(m["timestamp"]).astimezone(IST)
                      for m in state["markers"] if m["kind"]=="entry")
            if minute>=day+entry.hour*60+entry.minute+time_stop:return result("roll_window_expired")
        legs={l["leg_id"]:l for l in state["legs"]}
        if (state["recorded_attempts"]!=len(legs)+len(closed) or not legs
                or any(l["exit_attempts"] or l["entry_quantity"]<=0
                       or l["remaining_quantity"]!=l["entry_quantity"] or l["closed_quantity"]
                       or l["state"]!="open" for lid,l in legs.items() if lid not in closed)):
            return result("roll_original_basis_unavailable")
        old=legs[review["close_leg_id"]]
        quantity=review["quantity"]
        if (old["entry_side"]!="sell" or old["contract"]["product"]!="MIS"
                or quantity!=old["remaining_quantity"] or review["replacement"]["side"]!="sell"):
            return result("roll_original_basis_unavailable")
        replacement=_replacement_contract(run["instrument"],catalog,review["replacement"],
                                          old["contract_identity"],quantity,state["session_day"])
        if replacement is None:return result("replacement_contract_unavailable")
        if any(l["contract_identity"]==replacement for lid,l in legs.items() if lid not in closed):
            return result("replacement_contract_already_present")
        candidate=dict(leg_id=old["leg_id"],contract=old["contract_identity"],side="buy",quantity=quantity)
        close=_reserve_reviewed_exit(c,owner,run_id,state,candidate,
            dict(trigger_minute=review["trigger_minute"],reason="Adjust (roll)"),now,
            limit_evidence,catalog,namespace="first-roll-close")
        if close["state"]!="reserved_for_review":return close
        plan=dict(close_leg_id=old["leg_id"],close_attempt_id=close["attempt_id"],
            replacement_leg_id=str(uuid5(run_id,"first-roll-replacement:"+old["leg_id"])),
            replacement_contract=replacement,quantity=quantity,decision_minute=minute,
            trigger_minute=review["trigger_minute"],selection_minute=review["selection_minute"],
            reserved_at=now.isoformat(),basis={lid:_roll_leg_basis(l) for lid,l in legs.items()},
            entry_markers_digest=_roll_digest(state["markers"]))
        if previous is None:
            changed=q(c,"""UPDATE gb_private.strategy_runs
                SET snapshot=jsonb_set(snapshot,'{_first_basket_roll}',CAST(:p AS jsonb)),
                    version=version+1,updated_at=clock_timestamp()
                WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
                  AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only') OR (status='running' AND snapshot->>'source'='live_supervisor'))
                  AND NOT (snapshot ? '_first_basket_roll') RETURNING version""",
                u=owner,r=run_id,p=json.dumps(plan,allow_nan=False)).scalar()
        else:
            changed=q(c,"""UPDATE gb_private.strategy_runs
                SET snapshot=jsonb_set(jsonb_set(snapshot,'{_first_basket_roll}',CAST(:p AS jsonb)),
                    '{_basket_roll_history}',CAST(:h AS jsonb)),
                    version=version+1,updated_at=clock_timestamp()
                WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
                  AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only') OR (status='running' AND snapshot->>'source'='live_supervisor'))
                  AND snapshot->'_first_basket_roll'=CAST(:prior AS jsonb) RETURNING version""",
                u=owner,r=run_id,p=json.dumps(plan,allow_nan=False),
                prior=json.dumps(previous,allow_nan=False),
                h=json.dumps(history+[previous],allow_nan=False)).scalar()
        if changed is None:raise ValueError("roll checkpoint conflict")
        return dict(close,roll_phase="close_reserved")

    # Recover the exact original plan, never recompute a new roll after fills.
    old_id=plan["close_leg_id"];new_id=plan["replacement_leg_id"]
    legs={l["leg_id"]:l for l in state["legs"]}
    original_ids=set(plan["basis"])
    if set(legs) not in (original_ids,original_ids|{new_id}):
        return result("roll_ledger_conflict")
    if state["recorded_attempts"]!=len(legs)+len(closed)+1:
        return result("roll_ledger_conflict")
    if any(_roll_leg_basis(legs[lid])!=basis for lid,basis in plan["basis"].items()):
        return result("roll_ledger_conflict")
    entry_markers=[m for m in state["markers"] if m["leg_id"] in original_ids and
                   (m["kind"]=="entry" or m["kind"]=="exit" and m["leg_id"] in closed)]
    if _roll_digest(entry_markers)!=plan["entry_markers_digest"]:
        return result("roll_ledger_conflict")
    if any(legs[lid]["exit_attempts"] or legs[lid]["closed_quantity"]
           or legs[lid]["remaining_quantity"]!=legs[lid]["entry_quantity"]
           for lid in original_ids-{old_id}-closed):
        return result("roll_ledger_conflict")
    old=legs[old_id];exits=old["exit_attempts"]
    if len(exits)!=1 or exits[0]["binding_id"]!=plan["close_attempt_id"]:
        return result("roll_ledger_conflict")
    quantity=plan["quantity"]
    if (not exits[0]["terminal"] or exits[0]["requested_quantity"]!=quantity
            or exits[0]["filled_quantity"]!=quantity or old["remaining_quantity"]!=0
            or old["closed_quantity"]!=quantity):
        return result("roll_close_partial_requires_review")
    if not _confirmed_observations_at(c,owner,run_id,now):
        return result("roll_observation_unavailable")
    close_markers=[m for m in state["markers"] if m["kind"]=="exit" and m["leg_id"] not in closed]
    started=datetime.fromisoformat(plan["reserved_at"])
    if (not close_markers or sum(m["quantity"] for m in close_markers)!=quantity
            or any(m["leg_id"]!=old_id or m["binding_id"]!=plan["close_attempt_id"]
                   or not started<=datetime.fromisoformat(m["timestamp"])<=now for m in close_markers)):
        return result("roll_fill_timeline_conflict")
    last_close=max(datetime.fromisoformat(m["timestamp"]) for m in close_markers)
    new_contract=plan["replacement_contract"]
    if new_id in legs:
        new=legs[new_id]
        attempt_id=uuid5(run_id,"initial-entry:"+new_id)
        entry=read_live_attempt(c,owner,attempt_id)
        if (entry["run_id"]!=run_id or str(entry["leg_id"])!=new_id or entry["event_index"]!=0
                or new["contract_identity"]!=new_contract or entry["contract"]!=new_contract
                or new["entry_side"]!="sell" or new["exit_attempts"]
                or entry["terms"]["quantity"]!=quantity):
            return result("roll_ledger_conflict")
        if new["entry_quantity"]!=quantity or new["remaining_quantity"]!=quantity:
            return result("roll_replacement_partial_requires_review")
        fills=[m for m in state["markers"] if m["leg_id"]==new_id]
        if (not fills or sum(m["quantity"] for m in fills)!=quantity
                or any(m["kind"]!="entry" or m["binding_id"]!=str(attempt_id)
                       or not last_close<=datetime.fromisoformat(m["timestamp"])<=now for m in fills)):
            return result("roll_fill_timeline_conflict")
        return result("roll_confirmed",closed_leg_id=old_id,replacement_leg_id=new_id,
                      quantity=quantity,post_roll_replay_required=True)
    if minute!=plan["decision_minute"] or not day+555<=minute<day+930 or now<last_close:
        return result("roll_window_expired")
    candidate=dict(candidate_id=new_id,contract=new_contract,side="sell",quantity=quantity,
                   signal_minute=plan["trigger_minute"])
    reserved=_reserve_initial_candidate(c,owner,run_id,candidate,state["session_day"],
        now=now,limit_evidence=limit_evidence,catalog=catalog)
    if reserved["state"]!="reserved_for_review":return reserved
    return dict(reserved,roll_phase="replacement_reserved")



def _reserve_mixed_basket_roll(c,owner,run_id,run,state,*,engine,settings,leg_ids,bars,leg_samples,
                               now,spot_samples,dataset,route,limit_evidence,catalog,advance):
    """Use the same serial close/entry reservation path for generation replay.

    No transport. Only a complete confirmed residual close on the pinned
    decision minute may unlock its original replacement.
    """
    from .confirmed_run_review import review_confirmed_basket_replacement
    from .strategy_model_orders import _reserve_initial_candidate
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(status,**fields):return dict(base,state=status,**fields)
    snap=run["snapshot"];plan=snap.get("_first_basket_roll")
    history=snap.get("_basket_roll_history",[])
    st,cases=_normalized_review_settings(engine,settings)
    if len(cases)!=1:return result("one_basket_case_required")
    cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,cases[0]))
    local=now.astimezone(IST);day=(local.date()-date(1970,1,1)).days*1440
    minute=day+local.hour*60+local.minute
    actual={l["leg_id"]:l for l in state["legs"]}
    previous=plan
    if plan is not None and plan["replacement_leg_id"] not in actual:
        try:
            _,specs,_=confirmed_reentry_lineage(c,owner,run_id,engine,cfg,actual,now,
                state=state,roll_plans=history)
            last=_mixed_roll_prefix(run_id,state,plan,specs,now,complete=False)
        except (KeyError,TypeError,ValueError,InvalidOperation,OverflowError):
            return result("roll_close_partial_requires_review")
        if minute!=plan["decision_minute"] or not day+555<=minute<day+930 or now<last:
            return result("roll_window_expired")
        if not _confirmed_observations_at(c,owner,run_id,now):
            return result("roll_observation_unavailable")
        candidate=dict(candidate_id=plan["replacement_leg_id"],contract=plan["replacement_contract"],
            side="sell",quantity=plan["quantity"],signal_minute=plan["trigger_minute"])
        reserved=_reserve_initial_candidate(c,owner,run_id,candidate,state["session_day"],
            now=now,limit_evidence=limit_evidence,catalog=catalog)
        return dict(reserved,roll_phase="replacement_reserved") if reserved["state"]=="reserved_for_review" else reserved
    try:
        _,specs,events=confirmed_reentry_lineage(c,owner,run_id,engine,cfg,actual,now,state=state)
    except (KeyError,TypeError,ValueError,InvalidOperation,OverflowError):
        return result("basket_generation_lineage_unavailable")
    if plan is not None and not advance:
        return result("roll_confirmed",closed_leg_id=plan["close_leg_id"],
            replacement_leg_id=plan["replacement_leg_id"],quantity=plan["quantity"],post_roll_replay_required=True)
    if not 1<=int(cfg["rules"]["adj_max"])<=16 or len(history)+(previous is not None)>=int(cfg["rules"]["adj_max"]):
        return result("roll_budget_exhausted")
    if not day+555<=minute<day+930:return result("outside_regular_session")
    square=day+engine.hm(cfg["exit"]["time"])
    stop=int(float(cases[0].get("time_stop",0) or 0))
    if stop>0:
        entry=min(datetime.fromisoformat(m["timestamp"]).astimezone(IST)
                  for m in state["markers"] if m["kind"]=="entry")
        square=min(square,day+entry.hour*60+entry.minute+stop)
    if minute>=square or (cfg["entry"].get("end_time") and
            minute>day+engine.entry_window_minute(cfg["entry"]["end_time"])):
        return result("roll_window_expired")
    review=review_confirmed_basket_replacement(c,owner,run_id,engine=engine,settings=settings,
        leg_ids=leg_ids,bars=bars,leg_samples=leg_samples,now=now,spot_samples=spot_samples,dataset=dataset,route=route)
    if review["state"]!="basket_replacement_model_review":return result(review["state"])
    if minute!=review["selection_minute"]+1:return result("roll_window_expired")
    old=actual[review["close_leg_id"]];quantity=review["quantity"]
    if (old["entry_side"]!="sell" or old["contract"]["product"]!="MIS" or specs[old["leg_id"]]["role"]!="core"
            or quantity<=0 or quantity!=old["remaining_quantity"] or review["replacement"]["side"]!="sell"):
        return result("roll_original_basis_unavailable")
    replacement=_replacement_contract(run["instrument"],catalog,review["replacement"],
        old["contract_identity"],quantity,state["session_day"])
    if replacement is None:return result("replacement_contract_unavailable")
    if any(l["remaining_quantity"] and l["contract_identity"]==replacement for l in actual.values()):
        return result("replacement_contract_already_present")
    candidate=dict(leg_id=old["leg_id"],contract=old["contract_identity"],side="buy",quantity=quantity)
    close=_reserve_reviewed_exit(c,owner,run_id,state,candidate,
        dict(trigger_minute=review["trigger_minute"],reason="Adjust (roll)"),now,
        limit_evidence,catalog,namespace="first-roll-close")
    if close["state"]!="reserved_for_review":return close
    plan=dict(mixed=True,close_leg_id=old["leg_id"],close_attempt_id=close["attempt_id"],
        replacement_leg_id=str(uuid5(run_id,"first-roll-replacement:"+old["leg_id"])),
        replacement_contract=replacement,quantity=quantity,decision_minute=minute,
        trigger_minute=review["trigger_minute"],selection_minute=review["selection_minute"],
        reserved_at=now.isoformat(),basis={lid:_roll_leg_basis(l) for lid,l in actual.items()},
        prefix_count=len(state["markers"]),entry_markers_digest=_roll_digest(state["markers"]))
    prior_history=history+([previous] if previous is not None else [])
    changed=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=jsonb_set(jsonb_set(snapshot,'{_first_basket_roll}',CAST(:p AS jsonb)),
                '{_basket_roll_history}',CAST(:h AS jsonb)),version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live' AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only') OR (status='running' AND snapshot->>'source'='live_supervisor'))
          AND NOT (snapshot ? '_basket_abort')
          AND COALESCE(snapshot->'_first_basket_roll','null'::jsonb)=CAST(:prior AS jsonb)
        RETURNING version""",u=owner,r=run_id,p=json.dumps(plan,allow_nan=False),
        h=json.dumps(prior_history,allow_nan=False),prior=json.dumps(previous,allow_nan=False)).scalar()
    if changed is None:raise ValueError("mixed roll checkpoint conflict")
    return dict(close,roll_phase="close_reserved")



def roll_mark_schedule(state,plans,first,cutoff):
    """Exact leg identities open at each completed minute of a full roll replay.

    Closed legs remain in the ledger; the replacement is used only from
    its confirmed decision minute. A complete chain is verified separately.
    """
    actual={l["leg_id"]:l for l in state["legs"]}
    active=set(plans[0]["basis"])
    schedule={}
    closed=set()
    index=0
    for minute in range(first,cutoff):
        while index<len(plans) and plans[index]["decision_minute"]<=minute:
            plan=plans[index]
            active.remove(plan["close_leg_id"]);closed.add(plan["close_leg_id"])
            if plan["replacement_leg_id"] in active:raise ValueError("duplicate roll leg")
            active.add(plan["replacement_leg_id"]);index+=1
        schedule[minute]=([actual[lid] for lid in sorted(active)],set(closed))
    if index!=len(plans):raise ValueError("uncompleted roll minute")
    return schedule


def roll_risk_enabled(cfg,case):
    return bool(any(cfg["exit"][k] for k in
        ("basket_sl","basket_tp","lock_at","lock_to","trail_step","trail_lock"))
        or any(x.get("on",True) for x in case["exit"]))


def review_post_roll_exit(c,owner,run_id,*,engine,settings,bars,now,spot_samples=None,_risk_only=False):
    """Read confirmed first-roll basis and review final time exit/residuals.

    This covers a bounded chain of completed premium-ratio/delta rolls,
    with protective wings and complete basket risk/condition replay.
    Competing per-leg exits and re-entry remain unavailable. No fabricated fills.
    The original time-stop clock is retained, never restarted on replacement.
    """
    from decimal import localcontext
    from math import isfinite
    from .order_intents import validate_confirmed_exit
    run=_live_run(c,owner,run_id)
    state=_confirmed_review_state(c,owner,run_id,settings)
    base=dict(source="confirmed_post_roll_exit_review",run_id=str(run_id),
              account_id=state["account_id"],execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason,legs=[])
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid roll review clock")
    if state["pending_bindings"]:return blocked("pending_reconciliation")
    if not any(l["remaining_quantity"] for l in state["legs"]):return blocked("flat")
    plan=run["snapshot"].get("_first_basket_roll")
    if not plan:return blocked("roll_checkpoint_unavailable")
    local=now.astimezone(IST)
    if local.date().isoformat()!=state["session_day"]:return blocked("session_changed")
    st,cases=_normalized_review_settings(engine,settings)
    if len(cases)!=1:return blocked("one_basket_case_required")
    case=cases[0];cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,case))
    rules=cfg["rules"];X=cfg["exit"]
    if (not rules["adjust"] or not 1<=int(rules["adj_max"])<=16 or rules["reentry_max"]
            or cfg["size"]["mode"]!="fixed"
            or any(l["sl"] or l["tp"] or l["be"] or l["trail"] or l["tg"].get("on") for l in cfg["legs"])):
        return blocked("competing_post_roll_rules_require_replay")
    plans=run["snapshot"].get("_basket_roll_history",[])+[plan]
    actual={l["leg_id"]:l for l in state["legs"]}
    try:
        original,known,closed,initial_stamp,fill_stamp=_roll_history(c,owner,run_id,state,plans,now)
    except (KeyError,TypeError,ValueError,InvalidOperation):
        return blocked("roll_completion_required")
    if set(actual)!=known or len(plans)>int(rules["adj_max"]):
        return blocked("roll_ledger_conflict")
    if state["recorded_attempts"]!=len(actual)+sum(len(l["exit_attempts"]) for l in actual.values()):
        return blocked("roll_ledger_conflict")
    if not _confirmed_observations_at(c,owner,run_id,now):return blocked("roll_observation_unavailable")
    day=(local.date()-date(1970,1,1)).days*1440
    cutoff=day+min(local.hour*60+local.minute,930)
    def time_of(m):
        stamp=datetime.fromisoformat(m["timestamp"]).astimezone(IST)
        if stamp.date()!=local.date() or stamp>local:raise ValueError("roll fill timeline")
        return stamp
    def minute_of(stamp):return day+stamp.hour*60+stamp.minute
    try:
        if initial_stamp.date()!=local.date() or fill_stamp.date()!=local.date():
            return blocked("session_changed")
        initial=minute_of(initial_stamp);fill_minute=minute_of(fill_stamp)
        first=fill_minute+1
        square=day+engine.hm(X["time"])
        stop=int(float(case.get("time_stop",0) or 0))
        if stop>0:square=min(square,initial+stop)
        if square<=fill_minute:return blocked("roll_completed_after_exit_deadline")
        active=[l for lid,l in actual.items() if lid not in closed]
        if rules["auto_hedge"]:
            from .strategy_model_orders import confirmed_auto_hedge_specs
            by_id=confirmed_auto_hedge_specs(engine,cfg,run["snapshot"]["_initial_basket_plan"],actual)
            if set(by_id)!=original:return blocked("roll_ledger_conflict")
            for p in plans:
                old=p["close_leg_id"];new=p["replacement_leg_id"]
                old_contract=actual[old]["contract_identity"];new_contract=actual[new]["contract_identity"]
                if (by_id[old]["act"]!="SELL" or old_contract["expiry"]!=new_contract["expiry"]
                        or old_contract["option_type"]!=new_contract["option_type"]
                        or (Decimal(new_contract["strike"])>Decimal(old_contract["strike"])
                            if old_contract["option_type"]=="CE" else
                            Decimal(new_contract["strike"])<Decimal(old_contract["strike"]))):
                    return blocked("roll_protection_conflict")
                by_id[new]=by_id.pop(old)
            if set(by_id)!={l["leg_id"] for l in active}:return blocked("roll_ledger_conflict")
            mapping=[(l,by_id[l["leg_id"]]) for l in active]
        else:
            if len(original)!=len(cfg["legs"]) or len(active)!=len(cfg["legs"]):
                return blocked("roll_ledger_conflict")
            mapping=[]
            for spec in cfg["legs"]:
                matches=[l for l in active if l["entry_side"]==spec["act"].lower()
                         and l["contract_identity"]["option_type"]==spec["opt"]]
                if len(matches)!=1:return blocked("adjustment_core_mapping_unavailable")
                mapping.append((matches[0],spec))
            if len({l["leg_id"] for l,_ in mapping})!=len(active):return blocked("roll_ledger_conflict")
        entry_cost={};entry_qty={};exit_qty={};final_exit_minutes=[]
        for m in state["markers"]:
            lid=m["leg_id"];stamp=time_of(m)
            if lid not in actual:raise ValueError("unknown roll leg")
            qty=m["quantity"]
            if m["kind"]=="entry":
                entry_qty[lid]=entry_qty.get(lid,0)+qty
                with localcontext() as ctx:
                    ctx.prec=40
                    entry_cost[lid]=entry_cost.get(lid,Decimal(0))+Decimal(m["premium"])*qty
            elif m["kind"]=="exit":
                exit_qty[lid]=exit_qty.get(lid,0)+qty
                if lid not in closed:final_exit_minutes.append(minute_of(stamp))
            else:raise ValueError("invalid roll marker")
        if any(entry_qty.get(l["leg_id"])!=l["entry_quantity"]
               or exit_qty.get(l["leg_id"],0)!=l["closed_quantity"]
               or l["remaining_quantity"]%l["contract_identity"]["lot_size"]
               for l in actual.values()):
            return blocked("roll_fill_timeline_conflict")
    except (KeyError,TypeError,ValueError,InvalidOperation,OverflowError):
        return blocked("roll_fill_timeline_conflict")
    if fill_minute>=cutoff:return blocked("awaiting_completed_post_roll_bar")
    full_risk=roll_risk_enabled(cfg,case)
    signal_minutes=set()
    conditional=any(x.get("on",True) for x in case["exit"])
    if conditional:
        if st["general"]["chart"]!="spot":return blocked("basket_premium_condition_mapping_unavailable")
        from .confirmed_run_review import completed_condition_minutes
        error,signal_minutes=completed_condition_minutes(engine,st,case,spot_samples,day,initial+1,cutoff)
        if error:return blocked(error)
    provenance="completed_session_bars" if conditional else "not_required"
    if full_risk:
        first=initial+1
    if first>=cutoff:return blocked("awaiting_completed_post_roll_bar")
    if (not isinstance(bars,list) or len(bars)!=cutoff-first or len(bars)>375):
        return blocked("incomplete_post_roll_marks")
    try:
        schedule=roll_mark_schedule(state,plans,first,cutoff) if full_risk else {}
    except (KeyError,ValueError,TypeError):
        return blocked("roll_ledger_conflict")
    series=[]
    for i,row in enumerate(bars):
        minute=first+i
        replay_legs,replay_closed=schedule[minute] if full_risk else (active,closed)
        keys={(l["contract_identity"]["exchange"],l["contract_identity"]["groww_symbol"]) for l in replay_legs}
        if (not isinstance(row,(list,tuple)) or len(row)!=2 or type(row[0]) is not int
                or row[0]!=minute or not isinstance(row[1],dict) or set(row[1])!=keys):
            return blocked("incomplete_post_roll_marks")
        try:
            prices={k:Decimal(str(v)) for k,v in row[1].items()}
            if any(not p.is_finite() or p<=0 or p>Decimal("100000000000000") for p in prices.values()):
                return blocked("invalid_post_roll_mark")
            with localcontext() as ctx:
                ctx.prec=40
                gross=sum((Decimal(actual[lid]["realized_gross"]) for lid in replay_closed),Decimal(0))+sum(
                    ((prices[(l["contract_identity"]["exchange"],l["contract_identity"]["groww_symbol"])]
                      *l["entry_quantity"]-entry_cost[l["leg_id"]])*(1 if l["entry_side"]=="buy" else -1)
                     for l in replay_legs),Decimal(0))
            if not isfinite(float(gross)):return blocked("invalid_post_roll_mark")
        except (InvalidOperation,ValueError,TypeError,OverflowError):
            return blocked("invalid_post_roll_mark")
        series.append((minute,gross,prices))
    peak=None
    remaining_rolls=not _risk_only and len(plans)<int(rules["adj_max"])
    delta_required=remaining_rolls and rules["adj_delta"]>0
    spot_closes={};delta_legs={};delta_lot=None
    mult=engine.basket_size_multiplier(cfg)
    limits=[X[k]*mult for k in ("basket_sl","basket_tp","lock_at","lock_to","trail_step","trail_lock")]
    if not all(isfinite(x) and x>=0 for x in limits):raise ValueError("invalid basket risk thresholds")
    if delta_required:
        spot_closes,delta_legs,delta_lot=confirmed_delta_inputs(engine,mapping,
            spot_samples,day,cutoff,local.date())
    first_final_exit=min(final_exit_minutes) if final_exit_minutes else None
    for minute,gross,prices in series:
        if first_final_exit is not None and minute>=first_final_exit:
            return blocked("roll_reduction_before_verified_exit")
        peak=gross if peak is None else max(peak,gross)
        reason=engine.basket_mtm_exit_reason(float(gross),float(peak),*limits)
        if reason is None and minute>=square:reason="Square-off"
        reason=engine.basket_signal_exit_reason(reason,minute,initial,signal_minutes)
        if reason is not None:
            if minute<fill_minute:return blocked("roll_after_exit_signal_requires_review")
            candidates=[]
            for leg in sorted(active,key=lambda l:l["entry_side"]!="sell"):
                qty=leg["remaining_quantity"];side="buy" if leg["entry_side"]=="sell" else "sell"
                if not qty:continue
                validate_confirmed_exit(leg["entry_side"],qty,side,qty)
                candidates.append(dict(leg_id=leg["leg_id"],contract=leg["contract_identity"],
                                       side=side,quantity=qty))
            return dict(base,state="basket_exit_signal_review",reason=reason,trigger_minute=minute,
                historical_trigger=minute<cutoff-1,gross=str(gross),peak_gross=str(peak),
                residual_review=any(l["closed_quantity"] for l in active),condition_evidence=provenance,
                completed_rolls=len(plans),legs=candidates)
        if minute<=fill_minute:continue
        if remaining_rolls and (not cfg["entry"].get("end_time") or
                minute<day+engine.entry_window_minute(cfg["entry"]["end_time"])):
            legs=[]
            for leg,spec in mapping:
                ident=leg["contract_identity"]
                legs.append(dict(act=spec["act"],role=spec["role"],opt=spec["opt"],
                    leg_id=leg["leg_id"],last=float(prices[(ident["exchange"],ident["groww_symbol"])]),
                    qty=leg["entry_quantity"]))
            if delta_required:
                if delta_lot is None:return blocked("adjustment_delta_evidence_required")
                for leg in legs:leg.update(delta_legs[leg["leg_id"]])
            try:
                signal=engine.basket_adjustment_trigger(legs,rules,delta_lot or 1,mult,minute,
                    lambda:spot_closes.get(minute),require_delta=delta_required)
            except (ValueError,OverflowError,ZeroDivisionError):
                return blocked("adjustment_delta_evidence_required")
            if signal is not None:
                if any(l["closed_quantity"] for l in active):
                    return blocked("roll_reduction_before_verified_exit")
                winner,target,trigger=signal
                return dict(base,state="basket_adjustment_signal_review",reason="Adjust (roll)",
                    trigger_minute=trigger,historical_trigger=trigger<cutoff-1,
                    adjustment_leg_id=winner["leg_id"],adjustment_target_premium=target,
                    adjustment_quantity=winner["qty"],completed_rolls=len(plans),
                    gross=str(gross),peak_gross=str(peak),condition_evidence=provenance,legs=[])
    return dict(base,state="awaiting_basket_exit_signal",gross=str(series[-1][1]),peak_gross=str(peak),
                completed_rolls=len(plans),condition_evidence=provenance,legs=[])


def review_static_basket_leg_exits(engine,cfg,selected,specs,state,leg_samples,
                                   gross_series,first,cutoff,square,signal_minutes,base,provenance,local,*,reentries=(),original=None,
                                   mixed=False,spot_samples=None,risk_only=False):
    """Replay shared leg rules against actual fills; never book a model fill.

    Initial basket entries share one confirmed minute. Later re-entries
    have separately pinned identities and actual fills. Outstanding exits
    remain latched across minutes; confirmed quantity alone advances state.
    """
    from math import isfinite
    from .order_intents import validate_confirmed_exit
    def blocked(reason):return dict(base,state=reason,legs=[])
    if not isinstance(leg_samples,dict) or set(leg_samples)!={key for _,key,_ in selected}:
        return blocked("complete_basket_leg_ohlc_required")
    samples={}
    for key,rows in leg_samples.items():
        if not isinstance(rows,list) or len(rows)!=cutoff-first:
            return blocked("complete_basket_leg_ohlc_required")
        series={}
        for i,row in enumerate(rows):
            if (not isinstance(row,(list,tuple)) or len(row)!=5 or type(row[0]) is not int
                    or row[0]!=first+i or any(type(v) not in (float,int) or not isfinite(v) or v<=0 for v in row[1:])
                    or row[2]<max(row[1],row[4]) or row[3]>min(row[1],row[4])):
                return blocked("invalid_basket_leg_ohlc")
            series[row[0]]=tuple(row[1:])
        samples[key]=series
    for minute,_,prices in gross_series:
        if any(Decimal(str(samples[key][minute][3]))!=price for key,price in prices.items()):
            return blocked("basket_leg_close_series_mismatch")
    actual={leg["leg_id"]:leg for leg,_,_ in selected}
    original=set(actual) if original is None else original
    children={p["child"]:p for p in reentries}
    by_parent={p["parent"]:p for p in reentries if p.get("kind","reentry")=="reentry"}
    rolls=[p for p in reentries if p.get("kind")=="roll"]
    roll_triggers={p["trigger_minute"]:p for p in rolls}
    roll_decisions={p["decision_minute"]:p for p in rolls}
    if len(roll_triggers)!=len(rolls) or len(roll_decisions)!=len(rolls):
        return blocked("mixed_roll_timeline_conflict")
    roots={lid:lid for lid in original};generation={lid:0 for lid in original}
    for p in reentries:
        is_roll=p.get("kind")=="roll"
        roots[p["child"]]=p["child"] if is_roll else roots[p["parent"]]
        generation[p["child"]]=generation[p["parent"]]+(not is_roll)
    models={};keys={};remaining={};realized=Decimal(0)
    attempts={};fills={};target_filled={};entry={};entry_minutes={};entry_cost={};entry_units={}
    scheduled={};waiting={};seen_children=set()
    try:
        for (leg,key,_),spec in zip(selected,specs):
            lid=leg["leg_id"];price=Decimal(leg["average_entry_price"]);lot=leg["contract_identity"]["lot_size"]
            if not price.is_finite() or price<=0:return blocked("invalid_confirmed_basket_entry")
            entry[lid]=price;remaining[lid]=leg["entry_quantity"];keys[lid]=key
            models[lid]=engine.basket_open_leg(spec,float(price),remaining[lid],lot,first-1,0,0)
            if lid not in original:remaining[lid]=0
            for attempt in leg["exit_attempts"]:attempts[attempt["binding_id"]]=attempt
            planned={tag:n*lot for _,n,tag in models[lid].get("partial_plan",[])}
            for tag,progress in leg["target_progress"].items():
                if planned.get(tag)!=progress["planned_quantity"]:
                    return blocked("confirmed_basket_target_allocation_conflict")
            target_filled[lid]={}
        day=(local.date()-date(1970,1,1)).days*1440
        for m in state["markers"]:
            stamp=datetime.fromisoformat(m["timestamp"]).astimezone(IST)
            minute=day+stamp.hour*60+stamp.minute
            lid=m["leg_id"];qty=m["quantity"];price=Decimal(m["premium"])
            if (type(qty) is not int or qty<=0 or not price.is_finite() or price<=0
                    or stamp.date()!=local.date()):
                return blocked("confirmed_basket_fill_timeline_conflict")
            if m["kind"]=="entry":
                if lid not in original:
                    if lid not in children or minute!=children[lid]["decision_minute"] or not first<=minute<cutoff:
                        return blocked("basket_reentry_fill_timeline_conflict")
                    if (m["binding_id"]!=str(uuid5(UUID(base["run_id"]),"initial-entry:"+lid))
                            or stamp<datetime.fromisoformat(children[lid]["reserved_at"])):
                        return blocked("basket_reentry_fill_identity_conflict")
                    entry_minutes[lid]=minute
                    entry_units[lid]=entry_units.get(lid,0)+qty
                    entry_cost[lid]=entry_cost.get(lid,Decimal(0))+price*qty
                continue
            if m["kind"]!="exit" or not first<=minute<cutoff:
                return blocked("confirmed_basket_fill_timeline_conflict")
            attempt=attempts[m["binding_id"]]
            fills.setdefault(minute,[]).append((stamp,lid,qty,price,attempt["target_tag"]))
        if any(entry_units.get(lid)!=actual[lid]["entry_quantity"] or
                abs(entry_cost[lid]-entry[lid]*entry_units[lid])>Decimal("0.000001")*entry_units[lid] for lid in children):
            return blocked("basket_reentry_fill_identity_conflict")
    except (ValueError,KeyError,TypeError,InvalidOperation,OverflowError):
        return blocked("confirmed_basket_leg_evidence_unavailable")
    rules=cfg["rules"];X=cfg["exit"];mult=engine.basket_size_multiplier(cfg)
    limits=[X[k]*mult for k in ("basket_sl","basket_tp","lock_at","lock_to","trail_step","trail_lock")]
    pending=[];peak=None;gross=Decimal(0);whole_reason=None;last_trigger=None
    reentry_max=int(rules["reentry_max"])
    roll_limit=int(rules["adj_max"]) if mixed else 0
    roll_signal=None;completed_rolls=0
    delta_required=bool(mixed and rules["adj_delta"]>0 and (rolls or not risk_only))
    spot_closes={};delta_legs={};delta_lot=None
    if delta_required:
        spot_closes,delta_legs,delta_lot=confirmed_delta_inputs(engine,
            [(l,spec) for (l,_,_),spec in zip(selected,specs)],spot_samples,day,cutoff,local.date())
        if delta_lot is None:return blocked("adjustment_delta_evidence_required")
    deadline=min(square-1,day+engine.entry_window_minute(cfg["entry"]["end_time"])
                 if cfg["entry"].get("end_time") else square-1)
    def basket_reason(minute,gross,peak):
        reason=engine.basket_mtm_exit_reason(float(gross),float(peak),*limits)
        if reason is None and minute>=square:reason="Square-off"
        return engine.basket_signal_exit_reason(reason,minute,first-1,signal_minutes)
    def queue(lid,reason,minute,qty,tag=None,level=None,move=False):
        if qty<=0:return
        pending.append(dict(lid=lid,reason=reason,minute=minute,left=qty,total=qty,
                            tag=tag,level=level,move=move))
    def ordered(ids):
        return sorted(ids,key=lambda lid:(actual[lid]["entry_side"]!="sell",lid))
    def all_close(reason,minute):
        for lid in ordered(remaining):
            queue(lid,reason,minute,remaining[lid])
    def protected_reentry(lid,quantity=None):
        if not rules["auto_hedge"]:return True
        x=models[lid];contract=actual[lid]["contract_identity"]
        if x["act"]!="SELL" or x["role"]!="core":return False
        qty=0
        for wing,w in models.items():
            if w["role"]!="hedge" or w["act"]!="BUY" or not remaining[wing]:continue
            c=actual[wing]["contract_identity"]
            if (c["exchange"],c["expiry"],c["option_type"],c["underlying_token"])!=(
                    contract["exchange"],contract["expiry"],contract["option_type"],contract["underlying_token"]):
                continue
            strike,short=Decimal(c["strike"]),Decimal(contract["strike"])
            if strike>short if contract["option_type"]=="CE" else strike<short:
                qty+=remaining[wing]
        # Initial plan has only one core short of each option type.
        # The parent must be flat before its replacement is considered.
        return qty>=(actual[lid]["entry_quantity"] if quantity is None else quantity) and not any(
            remaining[other] and models[other]["act"]=="SELL"
            and actual[other]["contract_identity"]["option_type"]==contract["option_type"]
            and actual[other]["contract_identity"]["expiry"]==contract["expiry"]
            for other in remaining if other!=lid)
    for minute,_,prices in gross_series:
        changed=set()
        roll=roll_decisions.get(minute)
        if roll is not None:
            parent=roll["parent"]
            if (scheduled.get(roll["child"])!=minute or pending or whole_reason
                    or remaining[parent]!=roll["quantity"] or not protected_reentry(parent,roll["quantity"])):
                return blocked("mixed_roll_without_verified_signal")
            queue(parent,"Adjust (roll)",roll["trigger_minute"],roll["quantity"])
        for _,lid,qty,price,tag in sorted(fills.get(minute,[]),key=lambda row:row[0]):
            if not pending:return blocked("basket_reduction_before_verified_trigger")
            action=pending[0]
            if (action["lid"]!=lid or action["tag"]!=tag or minute<=action["minute"]
                    or qty>action["left"] or qty>remaining[lid]):
                return blocked("confirmed_basket_fill_sequence_conflict")
            x=models[lid]
            realized+=(price-entry[lid])*x["side"]*qty
            remaining[lid]-=qty;action["left"]-=qty;changed.add(lid)
            if "remaining_qty" in x:x["remaining_qty"]=remaining[lid]
            if tag is not None:target_filled[lid][tag]=target_filled[lid].get(tag,0)+qty
            if action["left"]:continue
            pending.pop(0)
            if tag is not None:
                x["partial_records"].append((action["total"],action["level"],minute,tag))
                if action["move"]:engine.basket_apply_target_stop(x,action["level"],tag)
            elif remaining[lid]!=0:return blocked("confirmed_basket_fill_sequence_conflict")
            if remaining[lid]==0:
                x["open"]=False
                if action["reason"]=="Leg SL":
                    if x["role"]=="core" and rules.get("exit_all_on_sl"):
                        whole_reason="Leg SL → সব বন্ধ"
                    if not whole_reason and generation[lid]<reentry_max and minute<deadline:
                        waiting[lid]=minute
                    if rules["sl_to_cost"]:
                        for other,y in models.items():
                            if other!=lid and remaining[other] and y["role"]=="core" and y["act"]=="SELL":
                                y["sl_px"]=y["entry_raw"] if y["sl_px"] is None else min(y["sl_px"],y["entry_raw"])
        # Apply replacement entries only after the parent's actual close.
        for lid,when in entry_minutes.items():
            if when!=minute:continue
            if scheduled.get(lid)!=minute or lid in seen_children or remaining[children[lid]["parent"]] or pending:
                return blocked("basket_generation_fill_without_verified_signal")
            seen_children.add(lid);remaining[lid]=actual[lid]["entry_quantity"]
            models[lid]["t_in"]=minute
            if children[lid].get("kind")=="roll":completed_rolls+=1
            changed.add(lid)
        gross=realized+sum(((prices[keys[lid]]-entry[lid])*models[lid]["side"]*qty
                            for lid,qty in remaining.items()),Decimal(0))
        if not isfinite(float(gross)):return blocked("invalid_basket_leg_mark")
        peak=gross if peak is None else max(peak,gross)
        risk=basket_reason(minute,gross,peak)
        # Preserve the first unresolved exit and any later basket-wide stop.
        # No fresh entry is allowed while exit exposure is unresolved.
        if pending:
            roll_signal=None
            if risk is not None:whole_reason=whole_reason or risk
            if whole_reason:waiting.clear()
            for lid in ordered(remaining):
                if not remaining[lid] or lid in changed or any(a["lid"]==lid for a in pending):continue
                x=models[lid];bar=samples[keys[lid]][minute]
                hit,targets=engine.basket_leg_signal(x,bar)
                rest=remaining[lid]
                if not whole_reason:
                    for p,n,tag in targets:
                        qty=n*x["lot_size"]
                        if qty>rest:return blocked("confirmed_basket_target_allocation_conflict")
                        queue(lid,tag,minute,qty,tag,p,hit is None);rest-=qty
                    if hit:queue(lid,"Leg "+hit[0],minute,rest)
                    else:engine.basket_update_leg_trailing(x,bar)
            continue
        if whole_reason:
            waiting.clear()
            all_close(whole_reason,minute);last_trigger=minute
            if pending:continue
        if not any(remaining.values()) and not waiting:continue
        # An actual fill within a minute has unknown intrabar chronology.
        # Do not run a new threshold on that leg's pre-fill high/low.
        for lid in ordered(remaining):
            if not remaining[lid] or lid in changed:continue
            x=models[lid];bar=samples[keys[lid]][minute]
            hit,targets=engine.basket_leg_signal(x,bar)
            rest=remaining[lid]
            for p,n,tag in targets:
                qty=n*x["lot_size"]
                if qty>rest:return blocked("confirmed_basket_target_allocation_conflict")
                queue(lid,tag,minute,qty,tag,p,hit is None);rest-=qty
            if hit:queue(lid,"Leg "+hit[0],minute,rest)
            else:engine.basket_update_leg_trailing(x,bar)
        if pending:
            roll_signal=None
            if risk is not None:whole_reason=whole_reason or risk
            if whole_reason:waiting.clear()
            last_trigger=minute
            continue
        if risk:
            all_close(risk,minute);last_trigger=minute;whole_reason=risk;waiting.clear();roll_signal=None
            continue
        if whole_reason or minute>=deadline:waiting.clear();roll_signal=None;continue
        # A roll requires a completed trigger AND a completed selection bar.
        # Leg exits and whole-basket risk on either bar take precedence over
        # any fresh entry; never chase a missed historical reservation.
        if roll_signal is not None:
            winner,target,trigger=roll_signal;roll_signal=None
            if minute==trigger+1:
                lid=winner["leg_id"];qty=winner["qty"]
                plan=roll_triggers.get(trigger)
                if remaining[lid]!=qty or not protected_reentry(lid,qty):
                    if plan:return blocked("mixed_roll_residual_conflict")
                elif plan:
                    if plan["parent"]!=lid or plan["quantity"]!=qty or plan["selection_minute"]!=minute:
                        return blocked("mixed_roll_signal_history_conflict")
                    scheduled[plan["child"]]=minute+1
                    continue
                elif minute==cutoff-1 and not risk_only:
                    if set(children)!=seen_children or any(remaining[i]!=l["remaining_quantity"] for i,l in actual.items()):
                        return blocked("confirmed_basket_residual_conflict")
                    if any(target_filled[i].get(tag,0)!=p["confirmed_filled_quantity"]
                           for i,l in actual.items() for tag,p in l["target_progress"].items()):
                        return blocked("confirmed_basket_target_allocation_conflict")
                    return dict(base,state="basket_adjustment_signal_review",reason="Adjust (roll)",
                        trigger_minute=trigger,historical_trigger=True,adjustment_leg_id=lid,
                        adjustment_quantity=qty,adjustment_target_premium=target,completed_rolls=completed_rolls,
                        gross=str(gross),peak_gross=str(peak),condition_evidence=provenance,legs=[])
        for lid in ordered(waiting):
            if minute<=waiting[lid]:continue
            x=models[lid]
            if not engine.basket_reentry_allowed(rules["reentry_mode"],x["act"],
                    samples[keys[lid]][minute][0],float(entry[roots[lid]])):
                continue
            if not protected_reentry(lid):
                return blocked("basket_reentry_protective_coverage_unavailable")
            plan=by_parent.get(lid)
            child=str(uuid5(UUID(base["run_id"]),"basket-reentry:"+lid))
            if plan:
                if plan["child"]!=child or plan["selection_minute"]!=minute or plan["decision_minute"]!=minute+1:
                    return blocked("basket_reentry_signal_history_conflict")
                scheduled[child]=minute+1;waiting.pop(lid)
                continue
            if minute!=cutoff-1:
                # Missed historical opening decisions cannot be chased.
                waiting.pop(lid)
                continue
            if set(children)!=seen_children:
                return blocked("basket_reentry_fill_without_verified_signal")
            if any(remaining[i]!=leg["remaining_quantity"] for i,leg in actual.items()):
                return blocked("confirmed_basket_residual_conflict")
            if any(target_filled[i].get(tag,0)!=p["confirmed_filled_quantity"]
                   for i,leg in actual.items() for tag,p in leg["target_progress"].items()):
                return blocked("confirmed_basket_target_allocation_conflict")
            leg=actual[lid]
            return dict(base,state="basket_reentry_signal_review",reason="Leg SL re-entry",
                trigger_minute=minute,historical_trigger=False,legs=[],condition_evidence=provenance,
                reentry=dict(leg_id=child,candidate_id=child,parent=lid,contract=leg["contract_identity"],
                             side=leg["entry_side"],quantity=leg["entry_quantity"],signal_minute=minute))
        # Shared canonical trigger sees only currently open actual units.
        if mixed and completed_rolls<roll_limit and (not risk_only or completed_rolls<len(rolls)):
            legs=[]
            for lid in ordered(remaining):
                if not remaining[lid]:continue
                x=models[lid]
                item=dict(act=x["act"],opt=x["opt"],role=x["role"],leg_id=lid,
                    last=float(prices[keys[lid]]),qty=remaining[lid],remaining_qty=remaining[lid])
                if delta_required:item.update(delta_legs[lid])
                legs.append(item)
            try:
                signal=engine.basket_adjustment_trigger(legs,rules,delta_lot or 1,mult,minute,
                    lambda:spot_closes.get(minute),require_delta=delta_required)
            except (ValueError,OverflowError,ZeroDivisionError):
                return blocked("adjustment_delta_evidence_required")
            if signal is not None:
                winner,target,trigger=signal
                if trigger in roll_triggers:
                    p=roll_triggers[trigger]
                    if p["parent"]!=winner["leg_id"] or p["quantity"]!=winner["qty"]:
                        return blocked("mixed_roll_signal_history_conflict")
                roll_signal=signal
                if minute==cutoff-1 and not risk_only:
                    if set(children)!=seen_children or any(remaining[i]!=l["remaining_quantity"] for i,l in actual.items()):
                        return blocked("confirmed_basket_residual_conflict")
                    if any(target_filled[i].get(tag,0)!=p["confirmed_filled_quantity"]
                           for i,l in actual.items() for tag,p in l["target_progress"].items()):
                        return blocked("confirmed_basket_target_allocation_conflict")
                    return dict(base,state="basket_adjustment_signal_review",reason="Adjust (roll)",
                        trigger_minute=trigger,historical_trigger=False,adjustment_leg_id=winner["leg_id"],
                        adjustment_quantity=winner["qty"],adjustment_target_premium=target,completed_rolls=completed_rolls,
                        gross=str(gross),peak_gross=str(peak),condition_evidence=provenance,legs=[])
    if set(children)!=seen_children:
        return blocked("basket_reentry_fill_without_verified_signal")
    if any(remaining[lid]!=leg["remaining_quantity"] for lid,leg in actual.items()):
        return blocked("confirmed_basket_residual_conflict")
    for lid,leg in actual.items():
        if any(target_filled[lid].get(tag,0)!=p["confirmed_filled_quantity"]
               for tag,p in leg["target_progress"].items()):
            return blocked("confirmed_basket_target_allocation_conflict")
    if not pending:
        return dict(base,state="awaiting_basket_exit_signal" if any(remaining.values()) or waiting else "flat",
                    gross=str(gross),peak_gross=str(peak),completed_rolls=completed_rolls,
                    condition_evidence=provenance,legs=[])
    action=pending[0];lid=action["lid"];leg=actual[lid]
    qty=action["left"];side="buy" if leg["entry_side"]=="sell" else "sell"
    if qty%leg["contract_identity"]["lot_size"]:return blocked("non_whole_lot_position")
    validate_confirmed_exit(leg["entry_side"],leg["remaining_quantity"],side,qty)
    candidate=dict(leg_id=lid,contract=leg["contract_identity"],side=side,quantity=qty)
    target={} if action["tag"] is None else dict(target_tag=action["tag"],target_quantity=action["total"])
    return dict(base,state="basket_exit_signal_review",reason=action["reason"],
        trigger_minute=action["minute"],historical_trigger=action["minute"]<cutoff-1,
        gross=str(gross),peak_gross=str(peak),condition_evidence=provenance,
        residual_review=any(l["closed_quantity"] for l in actual.values()),
        legs=[dict(candidate,**target)],**target)


def request_basket_abort(c,owner,run_id,*,now,reason):
    """Trusted-host latch, not an order or cancellation.

    May be set while a prior reservation is unresolved. The latch prevents
    new entries/roll replacements; existing claims still require reconciliation.
    It is irreversible for this run and requires explicit host selection.
    """
    if (not isinstance(now,datetime) or now.utcoffset() is None or
            reason not in ("incomplete_entry","incomplete_roll","operator_abort")):
        raise ValueError("invalid basket abort request")
    run=_live_run(c,owner,run_id);snap=run["snapshot"]
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    if now.astimezone(IST).date().isoformat()!=snap["session_day"]:
        return dict(base,state="session_changed")
    if snap.get("_basket_abort"):return dict(base,state="basket_abort_latched")
    if not (snap.get("_initial_basket_plan") or snap.get("_first_basket_roll")):
        return dict(base,state="basket_plan_required")
    if reason=="incomplete_entry" and not snap.get("_initial_basket_plan"):
        return dict(base,state="basket_plan_required")
    if reason=="incomplete_roll" and not snap.get("_first_basket_roll"):
        return dict(base,state="basket_plan_required")
    record=dict(reason=reason,requested_at=now.isoformat())
    changed=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=jsonb_set(snapshot,'{_basket_abort}',CAST(:p AS jsonb)),
            version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
          AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only') OR (status='running' AND snapshot->>'source'='live_supervisor'))
          AND NOT (snapshot ? '_basket_abort') RETURNING version""",
        u=owner,r=run_id,p=json.dumps(record,allow_nan=False)).scalar()
    if changed is None:raise ValueError("basket abort checkpoint conflict")
    return dict(base,state="basket_abort_latched")


def reserve_basket_recovery_close(c,owner,run_id,*,now,limit_evidence,catalog):
    """Reserve one actual residual after explicit abort, shorts before longs.

    No price inference, dispatch, automatic retry, or new position. In-flight
    orders must first become terminal and independently reconciled. A
    zero-fill exit remains an operator-review blocker.
    """
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid basket recovery clock")
    run=_live_run(c,owner,run_id);snap=run["snapshot"]
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    if not snap.get("_basket_abort"):return dict(base,state="basket_abort_required")
    if now.astimezone(IST).date().isoformat()!=snap["session_day"]:
        return dict(base,state="session_changed")
    if now<datetime.fromisoformat(snap["_basket_abort"]["requested_at"]):
        return dict(base,state="basket_abort_clock_conflict")
    state=read_live_run_state(c,owner,run_id)
    if state["pending_bindings"]:
        return dict(base,state="pending_reconciliation",pending_bindings=state["pending_bindings"])
    if not _confirmed_observations_at(c,owner,run_id,now):
        return dict(base,state="broker_evidence_after_review")
    if any(datetime.fromisoformat(m["timestamp"])>now for m in state["markers"]):
        return dict(base,state="broker_evidence_after_review")
    active=sorted((leg for leg in state["legs"] if leg["remaining_quantity"]),
                  key=lambda leg:(leg["entry_side"]!="sell",leg["leg_id"]))
    if not active:return dict(base,state="basket_recovery_flat")
    leg=active[0];qty=leg["remaining_quantity"];contract=leg["contract_identity"]
    if qty<=0 or qty%contract["lot_size"]:return dict(base,state="non_whole_lot_position")
    candidate=dict(leg_id=leg["leg_id"],contract=contract,
                   side="buy" if leg["entry_side"]=="sell" else "sell",quantity=qty)
    local=now.astimezone(IST)
    minute=(local.date()-date(1970,1,1)).days*1440+local.hour*60+local.minute
    return _reserve_reviewed_exit(c,owner,run_id,state,candidate,
        dict(trigger_minute=minute,reason="Basket recovery"),now,limit_evidence,catalog,
        namespace="basket-recovery-close")


def _mixed_roll_prefix(run_id,state,plan,specs,now,*,complete):
    """Verify exact pre-roll marker prefix, terminal close and new fill.
    Earlier T1/T2 fills are retained, never folded into a replacement price.
    """
    actual={l["leg_id"]:l for l in state["legs"]}
    old=plan["close_leg_id"];new=plan["replacement_leg_id"];qty=plan["quantity"]
    if (plan.get("mixed") is not True or old not in specs or new in specs
            or new!=str(uuid5(run_id,"first-roll-replacement:"+old))
            or set(plan["basis"])!=set(specs)
            or any(_roll_leg_basis(actual[lid])!=basis for lid,basis in plan["basis"].items())
            or specs[old]["act"]!="SELL" or specs[old]["role"]!="core"
            or type(qty) is not int or qty<=0
            or plan["selection_minute"]!=plan["trigger_minute"]+1
            or plan["decision_minute"]!=plan["selection_minute"]+1):
        raise ValueError("mixed roll identity conflict")
    a=actual[old];contract=a["contract_identity"];replacement=plan["replacement_contract"]
    if (any(replacement[k]!=contract[k] for k in
            ("exchange","segment","expiry","option_type","underlying_symbol","underlying_token"))
            or replacement["groww_symbol"]==contract["groww_symbol"]
            or qty%contract["lot_size"] or qty%replacement["lot_size"]
            or a["entry_quantity"]<qty):
        raise ValueError("mixed roll contract conflict")
    stamp=datetime.fromisoformat(plan["reserved_at"]);local=stamp.astimezone(IST)
    day=(local.date()-date(1970,1,1)).days*1440
    if (stamp.utcoffset() is None or stamp>now or local.date().isoformat()!=state["session_day"]
            or day+local.hour*60+local.minute!=plan["decision_minute"]):
        raise ValueError("mixed roll clock conflict")
    count=plan["prefix_count"];markers=state["markers"]
    if (type(count) is not int or not 0<count<=len(markers)
            or _roll_digest(markers[:count])!=plan["entry_markers_digest"]
            or any(m["leg_id"] not in specs or datetime.fromisoformat(m["timestamp"])>stamp
                   for m in markers[:count])):
        raise ValueError("mixed roll prefix conflict")
    prefix=markers[:count]
    entered=sum(m["quantity"] for m in prefix if m["leg_id"]==old and m["kind"]=="entry")
    reduced=sum(m["quantity"] for m in prefix if m["leg_id"]==old and m["kind"]=="exit")
    if entered-reduced!=qty or entered!=a["entry_quantity"]:
        raise ValueError("mixed roll residual conflict")
    exits=a["exit_attempts"]
    if (not exits or exits[-1]["binding_id"]!=plan["close_attempt_id"]
            or exits[-1]["target_tag"] is not None or not exits[-1]["terminal"]
            or exits[-1]["requested_quantity"]!=qty or exits[-1]["filled_quantity"]!=qty
            or a["remaining_quantity"] or a["closed_quantity"]!=a["entry_quantity"]):
        raise ValueError("mixed roll close not fully confirmed")
    closing=[m for m in markers[count:] if m["binding_id"]==plan["close_attempt_id"]]
    if (not closing or sum(m["quantity"] for m in closing)!=qty
            or any(m["leg_id"]!=old or m["kind"]!="exit" or
                not stamp<=datetime.fromisoformat(m["timestamp"])<=now for m in closing)):
        raise ValueError("mixed roll close evidence conflict")
    last=max(datetime.fromisoformat(m["timestamp"]) for m in closing)
    if not complete:
        if new in actual or len(markers)!=count+len(closing):
            raise ValueError("mixed roll pending prefix conflict")
        return last
    b=actual[new];entry_id=uuid5(run_id,"initial-entry:"+new)
    opening=[m for m in markers[count:] if m["leg_id"]==new and m["kind"]=="entry"]
    if (b["entry_side"]!="sell" or b["entry_quantity"]!=qty or b["contract_identity"]!=replacement
            or not opening or sum(m["quantity"] for m in opening)!=qty
            or any(m["binding_id"]!=str(entry_id) or not last<=datetime.fromisoformat(m["timestamp"])<=now
                   for m in opening)
            or any((datetime.fromisoformat(m["timestamp"]).astimezone(IST).hour*60+
                    datetime.fromisoformat(m["timestamp"]).astimezone(IST).minute)!=plan["decision_minute"]%1440
                   or datetime.fromisoformat(m["timestamp"]).astimezone(IST).date()!=local.date()
                   for m in closing+opening)):
        raise ValueError("mixed roll replacement not fully confirmed")
    tail=markers[count:count+len(closing)+len(opening)]
    if {m["binding_id"] for m in tail}!={plan["close_attempt_id"],str(entry_id)}:
        raise ValueError("mixed roll interleaved fill conflict")
    return last


def confirmed_reentry_lineage(c,owner,run_id,engine,cfg,actual,now,*,state=None,roll_plans=None):
    """Validate the immutable initial candidate set and append-only generation chain."""
    run=_live_run(c,owner,run_id);snapshot=run["snapshot"]
    pin=snapshot["_initial_basket_plan"]
    mixed=pin.get("mixed_roll_candidates") is not None
    candidates=pin["mixed_roll_candidates"] if mixed else pin["reentry_candidates"]
    if mixed and pin.get("reentry_candidates",candidates)!=candidates:
        raise ValueError("conflicting generation plan")
    if not isinstance(candidates,list) or _roll_digest(candidates)!=pin["digest"]:
        raise ValueError("invalid initial re-entry plan")
    original={d["candidate_id"] for d in candidates}
    if len(candidates)!=len(original):
        raise ValueError("invalid initial re-entry identities")
    specs={}
    if cfg["rules"]["auto_hedge"]:
        from .strategy_model_orders import confirmed_auto_hedge_specs
        if pin.get("auto_hedge_candidates")!=candidates:
            raise ValueError("hedge/re-entry plan conflict")
        specs=confirmed_auto_hedge_specs(engine,cfg,pin,{lid:actual[lid] for lid in original})
    else:
        if len(original)!=len(cfg["legs"]):raise ValueError("invalid initial re-entry identities")
        for spec in cfg["legs"]:
            matches=[d for d in candidates if d["side"]==spec["act"].lower()
                     and d["contract"]["option_type"]==spec["opt"]]
            if len(matches)!=1:raise ValueError("ambiguous initial leg")
            d=matches[0];lid=d["candidate_id"];leg=actual[lid]
            if (lid in specs or leg["entry_side"]!=d["side"] or leg["entry_quantity"]!=d["quantity"]
                    or any(leg["contract_identity"].get(k)!=v for k,v in d["contract"].items() if k!="data_provider")):
                raise ValueError("initial confirmed leg mismatch")
            specs[lid]=spec
    generation={lid:0 for lid in specs}
    history=snapshot.get("_basket_reentries",[])
    if not isinstance(history,list) or len(history)>30:raise ValueError("invalid re-entry history")
    if roll_plans is None:
        roll_plans=(snapshot.get("_basket_roll_history",[])+([snapshot["_first_basket_roll"]]
                   if snapshot.get("_first_basket_roll") else [])) if mixed else []
    if (not isinstance(roll_plans,list) or len(roll_plans)>16
            or len(roll_plans)>int(cfg["rules"]["adj_max"]) or roll_plans and not mixed):
        raise ValueError("invalid generation roll history")
    events=[dict(p,kind="reentry") for p in history]+[
        dict(p,kind="roll",parent=p["close_leg_id"],child=p["replacement_leg_id"],
             contract=p["replacement_contract"],side="sell") for p in roll_plans]
    events.sort(key=lambda p:datetime.fromisoformat(p["reserved_at"]))
    used=set();last_stamp=None
    for plan in events:
        parent=plan["parent"];child=plan["child"];kind=plan["kind"]
        stamp=datetime.fromisoformat(plan["reserved_at"])
        if (parent not in specs or parent in used or child in specs or stamp.utcoffset() is None
                or stamp>now or last_stamp is not None and stamp<=last_stamp
                or plan["decision_minute"]!=plan["selection_minute"]+1):
            raise ValueError("invalid generation order")
        a=actual[parent];b=actual[child]
        if kind=="roll":
            if state is None:raise ValueError("roll evidence required")
            _mixed_roll_prefix(run_id,state,plan,specs,now,complete=True)
            if cfg["rules"]["auto_hedge"]:
                old=Decimal(a["contract_identity"]["strike"]);new=Decimal(b["contract_identity"]["strike"])
                if (new>old if specs[parent]["opt"]=="CE" else new<old):
                    raise ValueError("mixed roll protection conflict")
            generation[child]=generation[parent]
        else:
            if (child!=str(uuid5(run_id,"basket-reentry:"+parent))
                    or generation[parent]>=int(cfg["rules"]["reentry_max"])
                    or cfg["rules"]["auto_hedge"] and (specs[parent]["role"]!="core" or specs[parent]["act"]!="SELL")
                    or a["remaining_quantity"] or a["closed_quantity"]!=a["entry_quantity"]
                    or b["contract_identity"]!=a["contract_identity"] or b["entry_side"]!=a["entry_side"]
                    or b["entry_quantity"]!=a["entry_quantity"] or b["entry_quantity"]!=plan["quantity"]
                    or plan["contract"]!=a["contract_identity"] or plan["side"]!=a["entry_side"]):
                raise ValueError("re-entry requires full exact confirmed entry")
            generation[child]=generation[parent]+1
        attempt=read_live_attempt(c,owner,uuid5(run_id,"initial-entry:"+child))
        if (attempt["run_id"]!=run_id or str(attempt["leg_id"])!=child or attempt["event_index"]!=0
                or attempt["contract"]!=plan["contract"] or attempt["terms"]["quantity"]!=plan["quantity"]
                or attempt["terms"]["side"]!=plan["side"]):
            raise ValueError("generation binding mismatch")
        specs[child]=specs[parent];used.add(parent);last_stamp=stamp
    if set(specs)!=set(actual):raise ValueError("unbound generation leg")
    return original,specs,events


def reserve_basket_reentry(c,owner,run_id,*,engine,settings,leg_ids,bars,leg_samples,
                           now,route,limit_evidence,catalog,spot_samples=None):
    """Reserve a bounded next generation from verified completed bars.
    Actual new entry must be observed before any subsequent strategy decision.
    No transport, no stale catch-up, no independent strategy engine.
    """
    from .strategy_model_orders import _reserve_initial_candidate
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid basket re-entry clock")
    run=_live_run(c,owner,run_id)
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(status,**fields):return dict(base,state=status,**fields)
    if run["snapshot"].get("_basket_abort"):return result("basket_recovery_required")
    if q(c,"""SELECT route_binding FROM gb_private.strategy_runs
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
        u=owner,r=run_id).scalar()!=route:return result("route_binding_changed")
    review=review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,leg_ids=leg_ids,
        bars=bars,now=now,spot_samples=spot_samples,leg_samples=leg_samples)
    if review["state"]!="basket_reentry_signal_review":return result(review["state"])
    candidate=review["reentry"];local=now.astimezone(IST)
    minute=(local.date()-date(1970,1,1)).days*1440+local.hour*60+local.minute
    if not 555<=minute%1440<930 or minute!=candidate["signal_minute"]+1:
        return result("basket_reentry_window_expired")
    history=run["snapshot"].get("_basket_reentries",[])
    if len(history)>=30:return result("basket_reentry_capacity")
    reserved=_reserve_initial_candidate(c,owner,run_id,candidate,run["snapshot"]["session_day"],
        now=now,limit_evidence=limit_evidence,catalog=catalog)
    if reserved["state"]!="reserved_for_review":return reserved
    plan=dict(parent=candidate["parent"],child=candidate["candidate_id"],contract=candidate["contract"],
        side=candidate["side"],quantity=candidate["quantity"],selection_minute=candidate["signal_minute"],
        decision_minute=minute,reserved_at=now.isoformat())
    changed=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=jsonb_set(snapshot,'{_basket_reentries}',CAST(:p AS jsonb)),
            version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
          AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only') OR (status='running' AND snapshot->>'source'='live_supervisor'))
          AND NOT (snapshot ? '_basket_abort')
          AND COALESCE(snapshot->'_basket_reentries','[]'::jsonb)=CAST(:prior AS jsonb)
        RETURNING version""",u=owner,r=run_id,p=json.dumps(history+[plan],allow_nan=False),
        prior=json.dumps(history,allow_nan=False)).scalar()
    if changed is None:raise ValueError("basket re-entry checkpoint conflict")
    return dict(reserved,reentry_parent=candidate["parent"],reentry_generation_recorded=True)

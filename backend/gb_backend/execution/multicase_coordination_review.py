"""Stopped multi-case ledger coordination evidence, never an order plan.

The owner journal already validates the immutable saved revision, account and
per-leg observations. Reconcile those reductions again by exact leg identity,
not by equal contract symbols. Gross confirmed premium basis is not marked
exposure, account margin or complete account position. All active dispatch
and candidate creation remain unavailable. No provider or database I/O here.
"""
from datetime import date,datetime
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from uuid import UUID

from groww_paper_candles import IST
from .execution_safety import account_risk_basis, LIVE_RISK_FIELDS, _risk_decimal


def _ids(values,capacity):
    if not isinstance(values,list) or len(values)>capacity:
        raise ValueError("invalid coordination identity set")
    if any(not isinstance(x,str) or str(UUID(x))!=x for x in values) or len(set(values))!=len(values):
        raise ValueError("invalid coordination identity set")
    return set(values)


def _units(value):
    if type(value) is not int or not 0<=value<=999999999:
        raise ValueError("invalid coordination units")
    return value


def _money(value,*,negative=False):
    amount=_risk_decimal(value)
    if amount<0 and not negative:raise ValueError("invalid coordination basis")
    return amount


def _facts(leg):
    if not isinstance(leg,dict) or leg.get("entry_side") not in ("buy","sell"):
        raise ValueError("invalid coordination leg")
    entry,closed,remaining=(_units(leg[k]) for k in ("entry_quantity","closed_quantity","remaining_quantity"))
    cost=_money(leg["remaining_cost"]);gross=_money(leg["realized_gross"],negative=True)
    if entry!=closed+remaining or (remaining==0)!=(cost==0):
        raise ValueError("invalid confirmed leg reduction")
    contract=leg["contract_identity"]
    if not isinstance(contract,dict) or contract["exchange"] not in ("NSE","BSE") or contract["segment"]!="FNO":
        raise ValueError("invalid coordination contract")
    pending=_ids(leg["pending_bindings"],512)
    return dict(side=leg["entry_side"],entry=entry,closed=closed,remaining=remaining,cost=cost,gross=gross,
                contract=contract,pending=pending)


def _leg_map(legs):
    if not isinstance(legs,list) or len(legs)>32:
        raise ValueError("invalid coordination leg scope")
    ids=_ids([leg["leg_id"] for leg in legs],32)
    return {leg["leg_id"]:_facts(leg) for leg in legs},ids


def _totals(legs):
    with localcontext() as ctx:
        ctx.prec=60
        return dict(open_legs=sum(x["remaining"]>0 for x in legs),
                    confirmed_long_open_units=sum(x["remaining"] for x in legs if x["side"]=="buy"),
                    confirmed_short_open_units=sum(x["remaining"] for x in legs if x["side"]=="sell"),
                    confirmed_remaining_premium_basis=format(sum((x["cost"] for x in legs),Decimal(0)),"f"),
                    confirmed_realized_gross=format(sum((x["gross"] for x in legs),Decimal(0)),"f"))


def _scope(state,now):
    if (not isinstance(now,datetime) or now.utcoffset() is None or not isinstance(state,dict)
            or state.get("source")!="live_run_broker_evidence" or state.get("execution_mode")!="live"
            or state.get("multicase_observation_only") is not True or state.get("checkpoint_status")!="interrupted"
            or state.get("stop_requested") is not True or state.get("execution_eligible") is not False
            or state.get("live_orders_enabled") is not False or type(state.get("basket_abort_requested")) is not bool):
        raise ValueError("stopped multicase observation scope required")
    _ids([state["run_id"]],1);_ids([state["account_id"]],1)
    if date.fromisoformat(state["session_day"]).isoformat()!=state["session_day"]:raise ValueError("invalid session day")


def coordination_review(state,now):
    """Truthful global holds and per-case state from the exact durable readback."""
    _scope(state,now)
    from .pg_order_lifecycle import _review_evidence_digest
    groups=state.get("confirmed_case_groups")
    if not isinstance(groups,list) or len(groups)>32:
        raise ValueError("confirmed case groups unavailable")
    legs,observed_ids=_leg_map(state["legs"])
    all_expected=set();all_observed=set();all_pending=set();cases=[];revision=None;strategy=None
    for group in groups:
        index=group["case_index"]
        if type(index) is not int or not 0<=index<32 or cases and index<=cases[-1]["case_index"]:
            raise ValueError("invalid coordination case index")
        _ids([group["strategy_id"]],1)
        rev=group["strategy_revision"]
        if not isinstance(rev,str) or len(rev)!=64 or any(ch not in "0123456789abcdef" for ch in rev):
            raise ValueError("invalid coordination revision")
        if revision is not None and (revision!=rev or strategy!=group["strategy_id"]):
            raise ValueError("coordination revision mismatch")
        revision=rev;strategy=group["strategy_id"]
        expected=_ids(group["initial_leg_ids"],32)
        missing=_ids(group["missing_leg_ids"],32)
        scoped,ids=_leg_map(group["legs"])
        pending=_ids(group["pending_bindings"],512)
        if (not expected or all_expected&expected or missing!=expected-ids or ids-expected
                or ids-observed_ids or any(scoped[lid]!=legs[lid] for lid in ids)
                or pending!=set().union(*(x["pending"] for x in scoped.values()))
                or all_pending&pending
                or (ids and group.get("account_id")!=state["account_id"])
                or group.get("execution_eligible") is not False or group.get("live_orders_enabled") is not False):
            raise ValueError("conflicting durable coordination groups")
        all_expected|=expected;all_observed|=ids;all_pending|=pending
        totals=_totals(list(scoped.values()))
        status="awaiting_observation" if missing else "pending_reconciliation" if pending else (
            "observed_open" if totals["open_legs"] else "observed_flat")
        cases.append(dict(case_index=index,state=status,expected_legs=len(expected),observed_legs=len(ids),
                          missing_legs=len(missing),pending_bindings=len(pending),**totals))
    if (len(all_expected)>32 or all_observed!=observed_ids or all_pending!=_ids(state["pending_bindings"],512)
            or all_pending!=set().union(*(x["pending"] for x in legs.values()))):
        raise ValueError("global coordination scope mismatch")
    holds=[]
    if state["basket_abort_requested"]:holds.append("global_abort_latched")
    if now.astimezone(IST).date().isoformat()!=state["session_day"]:holds.append("session_changed")
    if not cases:holds.append("case_model_unpinned")
    elif all_expected!=all_observed:holds.append("case_observations_incomplete")
    if all_pending:holds.append("pending_reconciliation")
    totals=_totals(list(legs.values()))
    group_state=("unobserved" if not cases or all_expected!=all_observed else "pending_reconciliation" if all_pending
                 else "observed_open" if totals["open_legs"] else "observed_groups_flat")
    # An observed-open or even settled-flat group is NOT an account readiness
    # result. Account book, current marks, margin and independent live approval
    # are absent. A future active coordinator must use its existing gates.
    holds.extend(("account_risk_unavailable","multicase_observation_only","active_multicase_coordination_unavailable"))
    return dict(source="durable_multicase_coordination_review",state="fenced",group_state=group_state,
                global_holds=holds,case_count=len(cases),groups=cases,**totals,
                missing_legs=len(all_expected-all_observed),pending_bindings=len(all_pending),
                strategy_revision=revision,evidence_digest=_review_evidence_digest(state),
                complete_account_position=False,account_risk_state="unavailable_without_complete_broker_book",
                basis="confirmed_selected_run_average_cost_not_marked_exposure",fees_included=False,
                execution_eligible=False,live_orders_enabled=False,candidates=[])


def safe_coordination_review(state,now):
    try:return coordination_review(state,now)
    except (ValueError,TypeError,KeyError,OverflowError):
        return dict(source="durable_multicase_coordination_review",state="unavailable",
                    global_holds=["invalid_group_evidence","account_risk_unavailable","multicase_observation_only"],
                    complete_account_position=False,execution_eligible=False,live_orders_enabled=False,candidates=[])


def evaluate_supplied_account_book(state,now,journal,*,account_id,session_day,orders,positions,marks):
    """Offline trusted-fixture account-book comparison; no freshness/authority.

    The journal is the existing owner/account/session durable observation scope.
    The supplied order/position book and bid/ask marks must reconcile exactly,
    but this pure function cannot establish completeness of an external book.
    No browser input, broker transport, strategy action or candidate terms.
    """
    _scope(state,now)
    if (account_id!=state["account_id"] or session_day!=state["session_day"]
            or now.astimezone(IST).date().isoformat()!=session_day):
        raise ValueError("dry-run account scope mismatch")
    if not isinstance(journal,dict) or set(journal)!={"policy","observations","digest"}:
        raise ValueError("invalid dry-run account journal")
    bundle={k:journal[k] for k in ("policy","observations")}
    digest=sha256(json.dumps(bundle,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    if digest!=journal["digest"]:raise ValueError("account journal digest changed")
    observations=bundle["observations"]
    if (not isinstance(observations,list) or any(row["terms"]["session_day"]!=session_day
            or row["observation"]["account_id"]!=account_id or row["observation"]["account_ucc_matched"] is not True
            for row in observations)):
        raise ValueError("dry-run account observation identity mismatch")
    net,cash=account_risk_basis(observations,orders,positions)
    if not isinstance(marks,dict) or set(marks)!=set(net):
        raise ValueError("dry-run account mark coverage mismatch")
    with localcontext() as ctx:
        ctx.prec=60
        pnl=_money(cash,negative=True);gross=Decimal(0)
        for key,qty in net.items():
            bid=_risk_decimal(marks[key]["bid"],positive=True);ask=_risk_decimal(marks[key]["ask"],positive=True)
            if bid>=ask:raise ValueError("invalid dry-run liquidation book")
            pnl+=qty*(bid if qty>0 else ask)
            gross+=abs(qty)*ask
        policy=bundle["policy"];holds=[]
        if policy.get("emergency_latched") is True:holds.append("emergency_latched")
        elif policy.get("emergency_latched") is not False:raise ValueError("invalid dry-run account latch")
        configured=all(policy.get(k) is not None for k in LIVE_RISK_FIELDS)
        loss=None
        if configured:
            limits={k:_risk_decimal(policy[k],positive=True) for k in LIVE_RISK_FIELDS}
            if limits["daily_cost_reserve"]>=limits["max_daily_loss"] or limits["max_spread_bps"]>10000:
                raise ValueError("invalid dry-run account risk policy")
            loss=max(Decimal(0),limits["daily_cost_reserve"]-pnl)
            if gross>limits["max_account_gross"]:holds.append("account_gross_limit_exceeded")
            if loss>=limits["max_daily_loss"]:holds.append("daily_loss_limit_reached")
        else:holds.append("account_risk_limits_unconfigured")
    return dict(source="supplied_account_book_dry_run",book_reconciled=True,complete_account_position=False,
        journal_digest=digest,marked_contract_count=len(net),gross_at_supplied_asks=format(gross,"f"),
        liquidation_gross_pnl=format(pnl,"f"),loss_with_cost_reserve=format(loss,"f") if loss is not None else None,
        policy_holds=holds,external_book_completeness_verified=False,freshness_verified=False,
        execution_eligible=False,live_orders_enabled=False,candidates=[])

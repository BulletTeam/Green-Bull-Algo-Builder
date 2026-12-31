"""Versioned read-only per-case Paper lifecycle from the retained model and ledger.

No order writes, provider queries, live gate or inferred predecessor links.
"""
import json
from collections import defaultdict
from decimal import Decimal
from uuid import UUID,uuid5

from sqlalchemy import text
from gb_backend.execution.strategy_model_orders import MAX_ORDERS,model_legs,model_orders,positive
from .paper_model_trace import validate_paper_model_trace
from .paper_receipt import validate_trade_case_identity


def _base(state):
    return dict(projection_version=1,state=state,source="paper_model_ledger",
                synthetic_only=True,execution_eligible=False,live_orders_enabled=False)


def _read_rows(c,owner,run_id,version):
    # All intents and their latest synthetic fill states are read in one
    # statement, at the same exact version as the chart's retained snapshot.
    return c.execute(text("""SELECT r.execution_account_id,i.request_id,i.account_id,
           i.symbol,i.exchange,i.segment,i.side,i.quantity,i.limit_price,
           i.contract_identity,i.model_event,e.execution_mode,e.state
        FROM gb_private.strategy_runs r
        LEFT JOIN LATERAL (SELECT * FROM gb_private.order_intents
             WHERE owner_id=r.owner_id AND strategy_run_id=r.run_id
             ORDER BY request_id LIMIT 1001) i ON true
        LEFT JOIN LATERAL (SELECT execution_mode,state FROM gb_private.order_execution_events
             WHERE owner_id=r.owner_id AND request_id=i.request_id ORDER BY version DESC LIMIT 1) e ON true
        WHERE r.owner_id=:u AND r.run_id=:r AND r.execution_mode='paper' AND r.version=:v"""),
        dict(u=owner,r=run_id,v=version)).mappings().all()


def _project(row,run_id,receipt,rows):
    s=row["snapshot"];now=s["now"]
    account=row["route_binding"]["execution_account_id"]
    if not rows or str(rows[0]["execution_account_id"])!=account:
        raise ValueError("unbound checkpoint account")
    validate_paper_model_trace(s)
    if rows[0]["request_id"] is None:
        if len(rows)!=1:raise ValueError("invalid empty ledger")
        rows=[]
    if len(rows)>MAX_ORDERS:raise ValueError("model order capacity")
    catalog={};by_id={}
    for rec in rows:
        rid=rec["request_id"];contract=rec["contract_identity"]
        if (not isinstance(rid,UUID) or rid in by_id or str(rec["account_id"])!=account
                or not isinstance(contract,dict) or rec["exchange"] not in ("NSE","BSE")
                or rec["segment"]!="FNO" or rec["symbol"]!=contract.get("groww_symbol")
                or rec["exchange"]!=contract.get("exchange")):
            raise ValueError("model order identity")
        symbol=rec["symbol"]
        if symbol in catalog and catalog[symbol]!=contract:raise ValueError("ambiguous model contract")
        catalog[symbol]=contract;by_id[rid]=rec
    exchanges={rec["exchange"] for rec in rows}
    if len(exchanges)>1:raise ValueError("mixed execution exchange")
    exchange=next(iter(exchanges),"NSE")
    desired=model_orders(run_id,s,list(catalog.values()),exchange)
    markers=s["execution_evidence"]["committed_markers"]
    recorded={UUID(m["id"]):m for m in markers}
    if (set(by_id)!=set(desired) or set(recorded)!=set(desired)
            or len(recorded)!=len(markers) or s["execution_evidence"]["committed_orders"]!=len(desired)):
        raise ValueError("model ledger incomplete")
    grouped=defaultdict(list)
    for rid,d in desired.items():
        rec=by_id[rid];state=rec["state"];contract=d["contract"];event=d["event"];marker=recorded[rid]
        qty=d["quantity"];price=Decimal(d["price"])
        if (rec["contract_identity"]!=contract or rec["model_event"]!=event
                or rec["side"]!=d["side"] or rec["quantity"]!=qty or rec["limit_price"]!=price
                or rec["execution_mode"]!="paper" or not isinstance(state,dict)
                or state.get("state")!="simulated_filled" or state.get("execution_mode")!="paper"
                or state.get("synthetic_only") is not True or state.get("execution_eligible") is not False
                or state.get("live_orders_enabled") is not False or state.get("request_id")!=str(rid)
                or state.get("account_id")!=account or type(state.get("filled_quantity")) is not int
                or state["filled_quantity"]!=qty or type(state.get("remaining_quantity")) is not int
                or state["remaining_quantity"]!=0 or Decimal(state["filled_notional"])!=price*qty):
            raise ValueError("simulated model fill not reconciled")
        label=f"{d['side'].upper()} {contract['option_type']} {contract['strike']} {contract['expiry']}"
        if (marker["source"]!="paper_model_ledger" or marker["kind"]!=event["phase"]
                or marker["minute"]!=event["minute"] or marker["quantity"]!=qty
                or marker["contract_label"]!=label or positive(marker["premium"])!=price):
            raise ValueError("stored marker does not reconcile")
        grouped[event["trade_key"]].append(dict(id=str(rid),kind=event["phase"],index=event["event_index"],
                  minute=event["minute"],quantity=qty,premium=float(price)))
    case_groups={};used=set();contract_keys={(v["expiry"],v["option_type"],positive(v["strike"])):v for v in catalog.values()}
    cases=s["settings"]["cases"]
    for trade in s["closed"]+s["today"]:
        ci,name=validate_trade_case_identity(trade,cases)
        basket=trade.get("basket") is True
        state=(trade["credit_state"] if basket else "modeled_open_mark" if trade["open"] else "modeled_closed")
        case=case_groups.setdefault(ci,dict(case_index=ci,case_name=name,trades=[]))
        # Parent identity is stable across partials, close and appended legs.
        start=trade["entry_minute"]
        parent=str(uuid5(run_id,json.dumps(["paper_model_trade",ci,start,trade["side"]],separators=(",",":"))))
        children=[]
        for leg in model_legs([trade]):
            con=contract_keys[(leg["expiry"],leg["option_type"],positive(leg["option_strike"]))]
            side=leg["side"].split()[0]
            key=[leg["entry_minute"],ci,side,con["groww_symbol"],con["expiry"]]
            if basket:key.extend(["basket",leg["basket_entry_minute"],leg["basket_leg_index"]])
            key=json.dumps(key,separators=(",",":"))
            if key in used or key not in grouped:raise ValueError("model leg identity")
            used.add(key)
            events=sorted(grouped[key],key=lambda e:e["index"])
            if (events[0]["kind"]!="entry" or any(e["index"]!=i for i,e in enumerate(events))
                    or events[0]["quantity"]!=leg["qty"]):
                raise ValueError("model leg event order")
            exited=sum(e["quantity"] for e in events[1:]);remaining=leg["qty"]-exited
            final=leg["exit_details"][-1]
            if (remaining<0 or (remaining>0)!=leg["open"]
                    or final["kind"]!=("mark" if remaining else "exit")):
                raise ValueError("model leg terminal state")
            children.append(dict(leg_id=events[0]["id"],leg_index=leg.get("basket_leg_index",0),
                 side=side,option_type=con["option_type"],strike=con["strike"],expiry=con["expiry"],
                 entry_quantity=leg["qty"],exited_quantity=exited,remaining_quantity=remaining,
                 terminal_kind=final["kind"],terminal_minute=final["minute"],
                 terminal_premium=float(positive(final["price"])),terminal_reason=leg["reason"],
                 events=events))
        if not children or (state=="modeled_pending_reentry" and any(l["remaining_quantity"] for l in children)):
            raise ValueError("model trade lifecycle")
        case["trades"].append(dict(trade_id=parent,entry_minute=start,side=trade["side"],
                                  state=state,legs=children))
    if used!=set(grouped):raise ValueError("unassigned model events")
    expected={g["case_index"]:g for g in receipt["cases"]}
    if set(expected)!=set(case_groups):raise ValueError("model case totals")
    for ci,g in case_groups.items():
        closed=sum(t["state"]=="modeled_closed" for t in g["trades"])
        if (g["case_name"]!=expected[ci]["case_name"] or closed!=expected[ci]["closed_count"]
                or len(g["trades"])-closed!=expected[ci]["open_count"]):
            raise ValueError("model case lifecycle counts")
    return dict(_base("reconciled"),run_id=str(run_id),checkpoint_version=row["version"],
                observed_minute=now,cases=[case_groups[k] for k in sorted(case_groups)])


def read_paper_lifecycle(c,owner,run_id,row,receipt):
    if receipt.get("state")!="reconciled_model_receipt":
        return _base("unavailable")
    try:
        return _project(row,run_id,receipt,_read_rows(c,owner,run_id,row["version"]))
    except (ValueError,KeyError,TypeError,OverflowError,AttributeError,IndexError,ArithmeticError):
        return _base("unavailable")

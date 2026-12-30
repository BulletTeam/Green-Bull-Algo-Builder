"""Immutable intent serialization and comparison; never dispatch to a broker."""
from datetime import date
from decimal import Decimal,InvalidOperation,localcontext
import re


class ExecutionTermsError(ValueError):
    """A GB ledger term failed validation before broker mapping."""


def execution_order_id(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",value):
        raise ExecutionTermsError("invalid_order_id")
    return value


def execution_reference(value):
    if (not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{6,18}[A-Za-z0-9]",value)
            or value.count("-")>2):
        raise ExecutionTermsError("invalid_order_reference")
    return value


def execution_quantity(value,*,positive=False):
    if type(value) is int:n=value
    elif isinstance(value,str) and re.fullmatch(r"[0-9]{1,9}",value):n=int(value)
    else:raise ExecutionTermsError("invalid_execution_quantity")
    if not (int(positive)<=n<=999999999):raise ExecutionTermsError("invalid_execution_quantity")
    return n


def execution_price(value):
    if type(value) not in (str,int,float,Decimal):raise ExecutionTermsError("invalid_execution_price")
    try:n=Decimal(str(value))
    except InvalidOperation:raise ExecutionTermsError("invalid_execution_price") from None
    if (not n.is_finite() or n<=0 or n>=Decimal("100000000000000")
            or n.as_tuple().exponent < -6):
        raise ExecutionTermsError("invalid_execution_price")
    return n


def execution_binding(expected):
    """Validate immutable GB limit-order terms independently of provider.

    Adapters translate the canonical fields to/from their native wire shape.
    Passing this validation does not verify a broker order or authorize sends.
    """
    required={"reference","order_id","symbol","exchange","segment","product",
              "side","quantity","limit_price","session_day"}
    if not isinstance(expected,dict) or set(expected)!=required:
        raise ExecutionTermsError("invalid_execution_binding")
    ref=execution_reference(expected["reference"]);oid=execution_order_id(expected["order_id"])
    seg=expected["segment"];ex=expected["exchange"];side=expected["side"];prod=expected["product"]
    symbol=expected["symbol"]
    if (seg not in ("CASH","FNO") or ex not in ("NSE","BSE") or side not in ("buy","sell")
            or prod not in (("CNC","MIS") if seg=="CASH" else ("MIS","NRML"))
            or not isinstance(symbol,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._-]{0,127}",symbol)):
        raise ExecutionTermsError("invalid_execution_binding")
    qty=execution_quantity(expected["quantity"],positive=True)
    limit=execution_price(expected["limit_price"])
    try:
        day=date.fromisoformat(expected["session_day"])
        if day.isoformat()!=expected["session_day"]:raise ValueError()
    except (ValueError,TypeError):raise ExecutionTermsError("invalid_execution_day") from None
    return dict(reference=ref,order_id=oid,symbol=symbol,exchange=ex,segment=seg,
                product=prod,side=side,quantity=qty,limit_price=format(limit.normalize(),"f"),
                session_day=day.isoformat())


def same_intent(row,preview):
    return (row.get("segment","CASH")=="CASH" and str(row["account_id"])==preview["account_id"] and
            all(row[k]==preview[k] for k in ("symbol","exchange","side","quantity")) and
            Decimal(row["limit_price"])==Decimal(preview["limit_price"]))

def public_intent(row):
    with localcontext() as ctx:
        ctx.prec=32
        gross=Decimal(row["limit_price"])*row["quantity"]
    return {"request_id":str(row["request_id"]),"account_id":str(row["account_id"]),
            "symbol":row["symbol"],"exchange":row["exchange"],"side":row["side"],
            "quantity":row["quantity"],"limit_price":str(row["limit_price"]),
            "gross_value":format(gross,"f"),"safety_at_record":row["safety_at_record"],
            "created_at":row["created_at"].isoformat(),"state":"recorded_not_sent",
            "execution_eligible":False,"live_orders_enabled":False}


def reduce_execution_transition(record,event):
    """Pure mode-neutral reducer of already normalized execution evidence.

    Adapter/ledger callers must authenticate source, scope, event identity,
    ordering and version before calling. This function cannot authorize,
    transmit, persist or attest an order. No synthetic event is broker proof.
    """
    state=record['state']
    qty=record['filled_quantity']
    notional=record['filled_notional']
    intent=record['intent']
    open_states=('accepted','partially_filled')
    kind=event.kind
    if kind=='fill' and state not in open_states:
        raise ValueError('invalid fill transition')
    if kind=='reconcile_fill' and state!='unknown':
        raise ValueError('reconciliation required')
    if kind in ('fill','reconcile_fill'):
        if type(event.quantity) is not int or event.quantity<=0:
            raise ValueError('invalid fill quantity')
        price=Decimal(event.price)
        limit=Decimal(intent.limit_price)
        if not price.is_finite() or price<=0:
            raise ValueError('invalid fill price')
        if qty+event.quantity>intent.quantity:
            raise ValueError('fixture overfill')
        if (intent.side=='buy' and price>limit) or (intent.side=='sell' and price<limit):
            raise ValueError('fixture limit violation')
        qty+=event.quantity
        with localcontext() as ctx:
            ctx.prec=40
            notional+=price*event.quantity
        if qty==intent.quantity:
            state='filled'
        elif kind=='fill':
            state='partially_filled'
        # Incomplete reconcile_fill stays unknown until explicit confirmation.
    elif kind=='unknown' and state in open_states:
        state='unknown'
    elif kind=='cancel' and state in open_states:
        state='cancelled'
    elif kind=='reject' and state=='accepted' and qty==0:
        state='rejected'
    elif kind=='confirm_open' and state=='unknown':
        state='partially_filled' if qty else 'accepted'
    elif kind=='confirm_cancelled' and state=='unknown':
        state='cancelled'
    elif kind=='confirm_rejected' and state=='unknown' and qty==0:
        state='rejected'
    else:
        raise ValueError('invalid execution transition')
    return dict(record,state=state,filled_quantity=qty,filled_notional=notional,
                version=record['version']+1)


def apply_order_transition(record,event):
    """Existing Paper adapter compatibility boundary.

    Paper state labels and persisted event format remain unchanged. Never
    accept a Live record here, even if its numerical values match Paper.
    A future verified broker adapter must call the same pure reducer only
    after independent authentication, reconciliation and Live authorization.
    """
    state=record['state']
    if record.get('execution_mode','paper')!='paper':
        raise ValueError('paper execution mode required')
    if not state.startswith('simulated_'):
        raise ValueError('invalid simulation transition')
    updated=reduce_execution_transition(dict(record,state=state[len('simulated_'):]),event)
    updated['state']='simulated_'+updated['state']
    return updated



def reconcile_order_observation(binding,account_id,current,previous=None,*,provider="groww"):
    """Validate a full actual-order observation against its immutable scope.

    Both initial and later observations use the same order reducer as Paper.
    This is historical evidence, never a grant of order authority.
    A missing/revised fill or a terminal-state regression stops reconciliation.
    """
    import re
    from datetime import datetime
    from types import SimpleNamespace
    from uuid import UUID
    from zoneinfo import ZoneInfo
    if not isinstance(account_id,UUID):raise ValueError("invalid observation account")
    if execution_binding(binding)!=binding:
        raise ExecutionTermsError("noncanonical execution binding")
    statuses={
        "groww":(("EXECUTED","COMPLETED","DELIVERY_AWAITED"),("CANCELLED",),("OPEN","APPROVED")),
        "dhan":(("TRADED",),("CANCELLED","EXPIRED"),("PENDING","PART_TRADED")),
        "upstox":(("COMPLETE",),("CANCELLED",),("OPEN","PENDING")),
        "kotak":(("COMPLETE",),("CANCELLED",),("OPEN","PENDING"))}
    if provider not in statuses:raise ValueError("unsupported observation provider")
    filled_status,cancel_status,open_status=statuses[provider]
    def stamp(value):
        if not isinstance(value,str) or len(value)>64:raise ValueError("invalid observation time")
        d=datetime.fromisoformat(value)
        if d.utcoffset() is None:raise ValueError("invalid observation time")
        return d
    def ident(value):
        return isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}",value)
    def validate(o):
        required={"source","account_ucc_matched","account_id","order_id","reference",
                  "order_binding","broker_status","state","quantity","filled_quantity",
                  "remaining_quantity","filled_notional","fills","observed_at","atomic_snapshot",
                  "execution_eligible","live_orders_enabled"}
        if (not isinstance(o,dict) or set(o)!=required
                or o["source"]!=provider+"_order_trade_observation" or o["account_ucc_matched"] is not True
                or o["account_id"]!=str(account_id) or o["order_binding"]!=binding
                or o["order_id"]!=binding["order_id"] or o["reference"]!=binding["reference"]
                or o["atomic_snapshot"] is not False or o["execution_eligible"] is not False
                or o["live_orders_enabled"] is not False):
            raise ValueError("observation scope or provenance mismatch")
        qty=binding["quantity"]
        observed=stamp(o["observed_at"]);ist=ZoneInfo("Asia/Kolkata")
        if observed.astimezone(ist).date().isoformat()!=binding["session_day"]:
            raise ValueError("observation day mismatch")
        if (type(o["quantity"]) is not int or o["quantity"]!=qty
                or type(o["filled_quantity"]) is not int or type(o["remaining_quantity"]) is not int
                or not isinstance(o["fills"],list) or len(o["fills"])>400):
            raise ValueError("invalid observation quantity")
        record=dict(intent=SimpleNamespace(quantity=qty,side=binding["side"],
                    limit_price=binding["limit_price"]),state="accepted",version=0,
                    filled_quantity=0,filled_notional=Decimal(0))
        fills={};exchange_ids=set();exchange_orders=set();last=None
        for f in o["fills"]:
            if (not isinstance(f,dict) or set(f)!={"fill_id","exchange_trade_id","exchange_order_id",
                                                   "quantity","price","timestamp"}
                    or not all(ident(f[k]) for k in ("fill_id","exchange_trade_id","exchange_order_id"))
                    or f["fill_id"] in fills or f["exchange_trade_id"] in exchange_ids
                    or type(f["quantity"]) is not int or not isinstance(f["price"],str)
                    or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,6})?",f["price"])):
                raise ValueError("invalid or duplicate broker fill")
            when=stamp(f["timestamp"])
            order=(when,f["fill_id"])
            if (when>observed or when.astimezone(ist).date().isoformat()!=binding["session_day"]
                    or (last is not None and order<=last)):
                raise ValueError("invalid broker fill time")
            last=order
            exchange_orders.add(f["exchange_order_id"])
            if len(exchange_orders)>1:
                raise ValueError("broker exchange order identity changed")
            record=reduce_execution_transition(record,SimpleNamespace(kind="fill",
                                      quantity=f["quantity"],price=f["price"]))
            fills[f["fill_id"]]=f;exchange_ids.add(f["exchange_trade_id"])
        n=record["filled_quantity"]
        observed_notional=o["filled_notional"]
        if (not isinstance(observed_notional,str)
                or not re.fullmatch(r"[0-9]{1,24}(?:\.[0-9]{1,6})?",observed_notional)):
            raise ValueError("invalid observation notional")
        if (n!=o["filled_quantity"] or qty-n!=o["remaining_quantity"]
                or Decimal(observed_notional)!=record["filled_notional"]):
            raise ValueError("observation quantity or notional mismatch")
        status=o["broker_status"]
        if not isinstance(status,str) or not re.fullmatch(r"[A-Z_]{1,40}",status):
            raise ValueError("invalid broker status")
        state="unknown"
        if status in filled_status:
            if n!=qty:raise ValueError("invalid filled status")
            state="filled"
        elif status in cancel_status:
            state=reduce_execution_transition(record,SimpleNamespace(kind="cancel"))["state"]
        elif status=="REJECTED":
            state=reduce_execution_transition(record,SimpleNamespace(kind="reject"))["state"]
        elif provider=="kotak" and status=="PART_TRADED":
            # NativeExecution already normalizes this status. Accept only a
            # strictly partial quantity backed by the exact reconciled trades;
            # a status label alone cannot create a fill or execution permit.
            if not 0<n<qty:raise ValueError("invalid partial fill status")
            state=record["state"]
        elif status in open_status and n<qty:
            state=record["state"]
        if o["state"]!=state:raise ValueError("observation state mismatch")
        return observed,fills
    now,fills=validate(current)
    if previous is not None:
        before,old=validate(previous)
        if now<before or (now==before and current!=previous):
            raise ValueError("stale broker observation")
        if not old.keys()<=fills.keys() or any(fills[k]!=f for k,f in old.items()):
            raise ValueError("previous broker fill missing or revised")
        if previous["state"] in ("filled","cancelled","rejected"):
            if current["state"]!=previous["state"] or fills!=old:
                raise ValueError("terminal broker state changed")
        # An already complete earlier snapshot cannot gain older fills.
        if old and any(stamp(f["timestamp"])<max(stamp(x["timestamp"]) for x in old.values())
                       for k,f in fills.items() if k not in old):
            raise ValueError("late historical broker fill")
    return current


def validate_confirmed_exit(entry_side,remaining_quantity,side,quantity,*,pending=False):
    """Common Paper/Live close guard, independent of transport or price.

    The caller must use authenticated leg-scoped evidence. A pending order
    cannot grant capacity for a subsequent new exit. Never round quantities.
    """
    if (entry_side not in ("buy","sell") or side not in ("buy","sell")
            or type(remaining_quantity) is not int or not 0<=remaining_quantity<=999999999
            or type(quantity) is not int or not 0<quantity<=999999999
            or type(pending) is not bool):
        raise ValueError("invalid confirmed exit quantity")
    if pending:raise ValueError("prior leg order awaiting reconciliation")
    if side==entry_side or quantity>remaining_quantity:
        raise ValueError("wrong side or over-exit of confirmed position")
    return quantity


def apply_position_fill(position,*,phase,side,quantity,notional):
    """Mode-neutral accounting for one explicitly identified strategy leg.

    The caller must validate identity, ordering, provenance and idempotency.
    No quote, acknowledgement or unfilled order is a position. The entry may
    fill in pieces before an exit; reversing or over-closing a leg is invalid.
    Actual exchange fills may be odd quantities within a lot, so lot sizing
    remains the strategy/order adapter's separate responsibility.
    """
    if (phase not in ("entry","exit") or side not in ("buy","sell")
            or type(quantity) is not int or not 0<quantity<=999999999
            or not isinstance(notional,Decimal) or not notional.is_finite() or notional<=0):
        raise ValueError("invalid confirmed position fill")
    if position is None:
        if phase!="entry":raise ValueError("exit without confirmed entry")
        position=dict(side=side,entry_quantity=0,remaining_quantity=0,
                      entry_notional=Decimal(0),exit_notional=Decimal(0))
    p=dict(position)
    with localcontext() as ctx:
        ctx.prec=40
        if phase=="entry":
            if side!=p["side"] or p["entry_quantity"]!=p["remaining_quantity"]:
                raise ValueError("entry after position reduction or wrong side")
            if p["entry_quantity"]+quantity>999999999:raise ValueError("position quantity capacity")
            p["entry_quantity"]+=quantity
            p["remaining_quantity"]+=quantity
            p["entry_notional"]+=notional
        else:
            p["remaining_quantity"]-=validate_confirmed_exit(
                p["side"],p["remaining_quantity"],side,quantity)
            p["exit_notional"]+=notional
    return p


def position_totals(position):
    """Average-cost gross accounting; fees, marks and exposure not implied."""
    if position is None:
        return dict(entry_quantity=0,remaining_quantity=0,closed_quantity=0,
                    average_entry_price=None,remaining_cost=Decimal(0),realized_gross=Decimal(0))
    p=position
    with localcontext() as ctx:
        ctx.prec=40
        closed=p["entry_quantity"]-p["remaining_quantity"]
        average=p["entry_notional"]/p["entry_quantity"]
        # Compute closed basis from the original cost; full close remains exact.
        closed_cost=p["entry_notional"]*closed/p["entry_quantity"]
        return dict(entry_quantity=p["entry_quantity"],remaining_quantity=p["remaining_quantity"],
                    closed_quantity=closed,average_entry_price=average,
                    remaining_cost=p["entry_notional"]-closed_cost,
                    realized_gross=(p["exit_notional"]-closed_cost)*(1 if p["side"]=="buy" else -1))


def project_observed_leg(account,entry,exits):
    """Project only an explicit, already bound set of actual broker orders.

    This is a read-only position derived from selected fills, NOT a complete
    account position, a live strategy run, or an executable close allowance.
    Pending/missing orders block follow-on decisions; no inferred fills.
    """
    from datetime import datetime
    from uuid import UUID
    if (not isinstance(account,UUID) or not isinstance(exits,list) or len(exits)>128
            or not isinstance(entry,dict)):
        raise ValueError("invalid observed leg scope")
    terms=entry["terms"]
    identity=tuple(terms[k] for k in ("exchange","segment","symbol","product","session_day"))
    entry_side=terms["side"]
    if entry_side not in ("buy","sell"):raise ValueError("invalid entry side")
    seen=set();seen_fills=set();seen_exchange=set();versions={}
    position=None;pending=[];last_entry=None;exit_fills=[];exit_attempts=[]
    terminal=("filled","cancelled","rejected")
    for index,row in enumerate([entry]+exits):
        bid=row["binding_id"]
        if (not isinstance(bid,UUID) or bid in seen or row["account_id"]!=account
                or row.get("provider","groww")!=entry.get("provider","groww")):
            raise ValueError("duplicate binding or account mismatch")
        seen.add(bid)
        t=row["terms"]
        if (tuple(t[k] for k in ("exchange","segment","symbol","product","session_day"))!=identity
                or t["side"]!=(entry_side if index==0 else ("sell" if entry_side=="buy" else "buy"))):
            raise ValueError("observed leg contract or side mismatch")
        o=row["observation"];version=row["version"]
        versions[str(bid)]=version
        if o is None:
            if version is not None:raise ValueError("missing observed version")
            pending.append(str(bid))
            if index:
                exit_attempts.append(dict(binding_id=str(bid),event_index=index,state="unobserved",
                    requested_quantity=t["quantity"],filled_quantity=None,unfilled_requested_quantity=None,
                    filled_notional=None,average_fill_price=None,observation_version=None,terminal=False))
            continue
        if type(version) is not int or not 1<=version<=2048:raise ValueError("invalid observed version")
        reconcile_order_observation(t,account,o,provider=row.get("provider","groww"))
        if o["state"] not in terminal:pending.append(str(bid))
        if index:
            with localcontext() as ctx:
                ctx.prec=40
                filled=Decimal(o["filled_notional"])
                average=filled/o["filled_quantity"] if o["filled_quantity"] else None
            exit_attempts.append(dict(binding_id=str(bid),event_index=index,state=o["state"],
                requested_quantity=t["quantity"],filled_quantity=o["filled_quantity"],
                unfilled_requested_quantity=o["remaining_quantity"],filled_notional=format(filled,"f"),
                average_fill_price=format(average,"f") if average is not None else None,
                observation_version=version,terminal=o["state"] in terminal))
        for f in o["fills"]:
            exid=(t["exchange"],f["exchange_trade_id"])
            if f["fill_id"] in seen_fills or exid in seen_exchange:
                raise ValueError("duplicate fill across observed orders")
            seen_fills.add(f["fill_id"]);seen_exchange.add(exid)
            when=datetime.fromisoformat(f["timestamp"])
            with localcontext() as ctx:
                ctx.prec=40
                gross=Decimal(f["price"])*f["quantity"]
            if index==0:
                position=apply_position_fill(position,phase="entry",side=entry_side,
                                        quantity=f["quantity"],notional=gross)
                last_entry=when
            else:exit_fills.append((when,f["fill_id"],t["side"],f["quantity"],gross))
    for when,fid,side,qty,gross in sorted(exit_fills):
        if last_entry is None or when<last_entry:
            raise ValueError("exit precedes confirmed entry completion")
        position=apply_position_fill(position,phase="exit",side=side,quantity=qty,notional=gross)
    totals=position_totals(position)
    # No fresh risk/position certification is implied by terminal statuses.
    result={k:(format(v,"f") if isinstance(v,Decimal) else v) for k,v in totals.items()}
    return dict(result,source="selected_broker_fill_observations",account_id=str(account),
                contract=dict(zip(("exchange","segment","symbol","product","session_day"),identity)),
                entry_side=entry_side,observation_versions=versions,pending_bindings=pending,
                exit_attempts=exit_attempts,
                state="awaiting_reconciliation" if pending else "open" if totals["remaining_quantity"] else "flat",
                confirmed_quantity_for_review=0 if pending else totals["remaining_quantity"],
                complete_account_position=False,fees_included=False,execution_eligible=False,
                live_orders_enabled=False)



def project_observed_basket(account,legs):
    """Read-only combined accounting of explicitly selected actual-fill legs.

    Reuse the single-leg reducer; never net quantities across contracts or
    treat an order acknowledgement as a fill. The selected set is not a
    registered strategy run, an account position or execution authority.
    """
    from datetime import datetime
    from uuid import UUID
    if not isinstance(account,UUID) or not isinstance(legs,list) or not 1<=len(legs)<=32:
        raise ValueError("invalid observed basket scope")
    seen_legs=set();seen_orders=set();seen_fills=set();seen_exchange=set()
    results=[];markers=[];pending=[];day=None
    for leg in legs:
        if (not isinstance(leg,dict) or set(leg)!={"leg_id","entry","exits"}
                or not isinstance(leg["leg_id"],UUID) or leg["leg_id"] in seen_legs):
            raise ValueError("invalid or duplicate basket leg")
        lid=leg["leg_id"];seen_legs.add(lid)
        result=project_observed_leg(account,leg["entry"],leg["exits"])
        session_day=result["contract"]["session_day"]
        if day is not None and day!=session_day:
            raise ValueError("basket session day mismatch")
        day=session_day
        for index,row in enumerate([leg["entry"]]+leg["exits"]):
            bid=row["binding_id"]
            if bid in seen_orders:raise ValueError("duplicate binding across basket legs")
            seen_orders.add(bid)
            if len(seen_orders)>512:raise ValueError("basket order capacity")
            o=row["observation"]
            if o is None:continue
            for f in o["fills"]:
                exid=(row["terms"]["exchange"],f["exchange_trade_id"])
                if f["fill_id"] in seen_fills or exid in seen_exchange:
                    raise ValueError("duplicate fill across basket legs")
                seen_fills.add(f["fill_id"]);seen_exchange.add(exid)
                if len(seen_fills)>4096:raise ValueError("basket fill capacity")
                markers.append(dict(leg_id=str(lid),binding_id=str(bid),fill_id=f["fill_id"],
                    exchange_trade_id=f["exchange_trade_id"],timestamp=f["timestamp"],
                    quantity=f["quantity"],premium=f["price"],side=row["terms"]["side"],
                    kind="entry" if index==0 else "exit",contract=result["contract"],
                    source=o["source"]))
        pending.extend(result["pending_bindings"])
        results.append(dict(result,leg_id=str(lid)))
    markers.sort(key=lambda m:(datetime.fromisoformat(m["timestamp"]),m["fill_id"]))
    with localcontext() as ctx:
        ctx.prec=40
        gross=sum((Decimal(x["realized_gross"]) for x in results),Decimal(0))
    return dict(source="selected_broker_basket_observations",account_id=str(account),
        session_day=day,legs=results,markers=markers,pending_bindings=pending,
        realized_gross=format(gross,"f"),
        state="awaiting_reconciliation" if pending else "open" if any(
            x["remaining_quantity"] for x in results) else "flat",
        complete_account_position=False,fees_included=False,
        execution_eligible=False,live_orders_enabled=False)

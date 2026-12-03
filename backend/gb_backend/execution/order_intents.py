"""Immutable intent serialization and comparison; never dispatch to a broker."""
from decimal import Decimal,localcontext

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


def apply_order_transition(record,event):
    """Shared deterministic lifecycle for normalized, authenticated events.
    No adapter, persistence, network, event idempotency or execution authority.
    Callers validate scope, evidence and versions before committing a transition.
    Exact instrument identity is validated by the caller; synthetic transition is shared.
    """
    state=record['state']
    qty=record['filled_quantity']
    notional=record['filled_notional']
    intent=record['intent']
    open_states=('simulated_accepted','simulated_partially_filled')
    kind=event.kind
    if kind=='fill' and state not in open_states:
        raise ValueError('invalid fill transition')
    if kind=='reconcile_fill' and state!='simulated_unknown':
        raise ValueError('reconciliation required')
    if kind in ('fill','reconcile_fill'):
        price=Decimal(event.price)
        limit=Decimal(intent.limit_price)
        if qty+event.quantity>intent.quantity:
            raise ValueError('fixture overfill')
        if (intent.side=='buy' and price>limit) or (intent.side=='sell' and price<limit):
            raise ValueError('fixture limit violation')
        qty+=event.quantity
        with localcontext() as ctx:
            ctx.prec=40
            notional+=price*event.quantity
        if qty==intent.quantity:
            state='simulated_filled'
        elif kind=='fill':
            state='simulated_partially_filled'
        # Incomplete reconcile_fill stays unknown until explicit confirmation.
    elif kind=='unknown' and state in open_states:
        state='simulated_unknown'
    elif kind=='cancel' and state in open_states:
        state='simulated_cancelled'
    elif kind=='reject' and state=='simulated_accepted' and qty==0:
        state='simulated_rejected'
    elif kind=='confirm_open' and state=='simulated_unknown':
        state='simulated_partially_filled' if qty else 'simulated_accepted'
    elif kind=='confirm_cancelled' and state=='simulated_unknown':
        state='simulated_cancelled'
    elif kind=='confirm_rejected' and state=='simulated_unknown' and qty==0:
        state='simulated_rejected'
    else:
        raise ValueError('invalid simulation transition')
    updated=dict(record,state=state,filled_quantity=qty,filled_notional=notional,
                 version=record['version']+1)
    return updated

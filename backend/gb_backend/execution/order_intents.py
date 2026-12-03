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

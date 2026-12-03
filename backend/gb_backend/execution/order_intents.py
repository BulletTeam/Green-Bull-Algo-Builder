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



def reconcile_order_observation(binding,account_id,current,previous=None):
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
                or o["source"]!="groww_order_trade_observation" or o["account_ucc_matched"] is not True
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
        fills={};exchange_ids=set();last=None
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
            record=reduce_execution_transition(record,SimpleNamespace(kind="fill",
                                      quantity=f["quantity"],price=f["price"]))
            fills[f["fill_id"]]=f;exchange_ids.add(f["exchange_trade_id"])
        n=record["filled_quantity"]
        if (n!=o["filled_quantity"] or qty-n!=o["remaining_quantity"]
                or not isinstance(o["filled_notional"],str)
                or Decimal(o["filled_notional"])!=record["filled_notional"]):
            raise ValueError("observation quantity or notional mismatch")
        status=o["broker_status"]
        if not isinstance(status,str) or not re.fullmatch(r"[A-Z_]{1,40}",status):
            raise ValueError("invalid broker status")
        state="unknown"
        if status in ("EXECUTED","COMPLETED","DELIVERY_AWAITED"):
            if n!=qty:raise ValueError("invalid filled status")
            state="filled"
        elif status=="CANCELLED":
            state=reduce_execution_transition(record,SimpleNamespace(kind="cancel"))["state"]
        elif status=="REJECTED":
            state=reduce_execution_transition(record,SimpleNamespace(kind="reject"))["state"]
        elif status in ("OPEN","APPROVED") and n<qty:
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

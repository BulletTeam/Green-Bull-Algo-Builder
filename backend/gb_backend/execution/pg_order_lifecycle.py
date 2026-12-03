"""Trusted synthetic execution ledger and immutable actual-order observations.
No broker I/O, no public event-ingestion endpoint, no live execution authority.
Persist evidence before returning a state. Restart reads the last committed event;
unknown outcome must be reconciled explicitly, never resent automatically.
"""
import json
from dataclasses import asdict
from decimal import Decimal,localcontext
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from execution_safety import describe,policy_blockers
from order_intents import apply_order_transition
from priority_order_worker import Intent,SimulationEvent

def q(c,s,/,**p):return c.execute(text(s),p)

def _intent(c,owner,request_id):
    if not isinstance(owner,UUID) or not isinstance(request_id,UUID):raise ValueError("invalid scope")
    # Use the same owner-scoped advisory lock as the immutable intent writer.
    q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="intent:"+str(owner))
    row=q(c,"SELECT * FROM gb_private.order_intents WHERE owner_id=:u AND request_id=:r",
          u=owner,r=request_id).mappings().first()
    if row is None:raise Denied("not_found")
    return Intent(owner,row["account_id"],request_id,row["symbol"],row["exchange"],row["side"],
                  row["quantity"],str(row["limit_price"]))

def _latest(c,i):
    return q(c,"""SELECT state FROM gb_private.order_execution_events
           WHERE owner_id=:u AND request_id=:r ORDER BY version DESC LIMIT 1""",
           u=i.owner,r=i.request_id).scalar()

def _append(c,i,event_id,evidence,state):
    q(c,"""INSERT INTO gb_private.order_execution_events
       (owner_id,request_id,version,event_id,execution_mode,evidence,state)
       VALUES(:u,:r,:v,:e,'paper',CAST(:p AS jsonb),CAST(:s AS jsonb))""",
       u=i.owner,r=i.request_id,v=state["version"],e=event_id,
       p=json.dumps(evidence,allow_nan=False,default=str),s=json.dumps(state,allow_nan=False))
    return state

def begin_paper_intent(c,owner,request_id):
    i=_intent(c,owner,request_id)
    prior=_latest(c,i)
    if prior is not None:return prior
    row=q(c,"""SELECT max_quantity,max_gross,emergency_latched
      FROM gb_private.execution_safety WHERE owner_id=:u AND account_id=:a FOR SHARE""",
      u=owner,a=i.account).mappings().first()
    policy=describe(row)
    with localcontext() as ctx:
        ctx.prec=40
        blockers=policy_blockers(policy,i.quantity,Decimal(i.limit_price)*i.quantity)
    state={"request_id":str(i.request_id),"account_id":str(i.account),
           "state":"blocked" if blockers else "simulated_accepted",
           "reason":blockers[0] if blockers else None,"version":0,
           "filled_quantity":0,"remaining_quantity":i.quantity,"filled_notional":"0",
           "execution_mode":"paper","synthetic_only":True,
           "execution_eligible":False,"live_orders_enabled":False}
    return _append(c,i,i.request_id,{"kind":"decision","policy":policy,"blockers":blockers},state)

def record_paper_event(c,owner,event):
    if type(event) is not SimulationEvent or event.owner!=owner:raise ValueError("invalid event scope")
    i=_intent(c,owner,event.request_id)
    if i.account!=event.account:raise ValueError("invalid event account")
    state=_latest(c,i)
    if state is None:raise ValueError("paper decision missing")
    evidence=json.loads(json.dumps(asdict(event),default=str,allow_nan=False))
    old=q(c,"""SELECT evidence FROM gb_private.order_execution_events
        WHERE owner_id=:u AND request_id=:r AND event_id=:e""",
        u=owner,r=i.request_id,e=event.event_id).scalar()
    if old is not None:
        if old!=evidence:raise ValueError("event idempotency conflict")
        return state
    if event.expected_version!=state["version"]:raise ValueError("stale event version")
    if state["version"]>=128:raise ValueError("event capacity reached")
    record={**state,"intent":i,"filled_notional":Decimal(state["filled_notional"])}
    updated=apply_order_transition(record,event)
    updated.pop("intent")
    updated["filled_notional"]=format(updated["filled_notional"],"f")
    updated["remaining_quantity"]=i.quantity-updated["filled_quantity"]
    return _append(c,i,event.event_id,evidence,updated)

def read_paper_intent(c,owner,request_id):
    i=_intent(c,owner,request_id)
    return _latest(c,i)


# Actual broker observations are deliberately not simulated intent events.
# Persist the existing normalized read-only broker evidence with append-only
# identity/version checks. Neither these rows nor an account match authorize a send.
def _observed_scope(c,owner,binding_id):
    if not isinstance(owner,UUID) or not isinstance(binding_id,UUID):
        raise ValueError("invalid observed order scope")
    q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="intent:"+str(owner))


def bind_observed_order(c,owner,account,binding_id,expected):
    from groww_readonly import execution_binding
    if not isinstance(account,UUID):raise ValueError("invalid observed order account")
    _observed_scope(c,owner,binding_id)
    expected=execution_binding(expected)
    provider=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:a",
               u=owner,a=account).scalar()
    if provider!="groww":raise Denied("not_found")
    prior=q(c,"SELECT account_id,terms FROM gb_private.broker_order_bindings WHERE owner_id=:u AND binding_id=:b",
            u=owner,b=binding_id).mappings().first()
    if prior is not None:
        if prior["account_id"]!=account or prior["terms"]!=expected:
            raise ValueError("broker order binding conflict")
        return expected
    q(c,"""INSERT INTO gb_private.broker_order_bindings(owner_id,binding_id,account_id,
         provider,session_day,broker_order_id,order_reference,terms)
         VALUES(:u,:b,:a,'groww',CAST(:d AS date),:o,:r,CAST(:t AS jsonb))""",
      u=owner,b=binding_id,a=account,d=expected["session_day"],o=expected["order_id"],
      r=expected["reference"],t=json.dumps(expected,allow_nan=False))
    return expected


def read_observed_order(c,owner,binding_id):
    if not isinstance(owner,UUID) or not isinstance(binding_id,UUID):raise ValueError("invalid observed order scope")
    row=q(c,"""SELECT b.account_id,b.terms,o.version,o.observation
      FROM gb_private.broker_order_bindings b LEFT JOIN LATERAL
      (SELECT version,observation FROM gb_private.broker_order_observations
       WHERE owner_id=b.owner_id AND binding_id=b.binding_id ORDER BY version DESC LIMIT 1) o ON true
      WHERE b.owner_id=:u AND b.binding_id=:b""",u=owner,b=binding_id).mappings().first()
    if row is None:raise Denied("not_found")
    return dict(row)


def record_observed_order(c,owner,binding_id,account,observation):
    from .order_intents import reconcile_order_observation
    _observed_scope(c,owner,binding_id)
    prior=read_observed_order(c,owner,binding_id)
    if prior["account_id"]!=account:raise ValueError("observed order account changed")
    checked=reconcile_order_observation(prior["terms"],account,observation,prior["observation"])
    if prior["observation"]==checked:return prior
    version=(prior["version"] or 0)+1
    if version>2048:raise ValueError("broker observation capacity reached")
    raw=json.dumps(checked,allow_nan=False,separators=(",",":"))
    if len(raw.encode("utf-8"))>512*1024:raise ValueError("broker observation too large")
    q(c,"""INSERT INTO gb_private.broker_order_observations
         (owner_id,binding_id,version,observation) VALUES(:u,:b,:v,CAST(:o AS jsonb))""",
      u=owner,b=binding_id,v=version,o=raw)
    return dict(prior,version=version,observation=checked)


def read_observed_leg_state(c,owner,account,entry_binding,exit_bindings):
    """Owner-locked coherent database read; observations need not be simultaneous."""
    from .order_intents import project_observed_leg
    if (not isinstance(account,UUID) or not isinstance(exit_bindings,list)
            or len(exit_bindings)>128 or not all(isinstance(x,UUID) for x in [entry_binding]+exit_bindings)):
        raise ValueError("invalid observed leg scope")
    _observed_scope(c,owner,entry_binding)
    def read(bid):
        return dict(read_observed_order(c,owner,bid),binding_id=bid)
    return project_observed_leg(account,read(entry_binding),[read(b) for b in exit_bindings])



def read_observed_basket_state(c,owner,account,legs):
    """Read all selected actual leg evidence under one owner transaction lock."""
    from .order_intents import project_observed_basket
    if not isinstance(account,UUID) or not isinstance(legs,list) or not 1<=len(legs)<=32:
        raise ValueError("invalid observed basket scope")
    seen=set();leg_ids=set()
    for leg in legs:
        if (not isinstance(leg,dict) or set(leg)!={"leg_id","entry_binding","exit_bindings"}
                or not isinstance(leg["leg_id"],UUID) or leg["leg_id"] in leg_ids
                or not isinstance(leg["exit_bindings"],list) or len(leg["exit_bindings"])>128):
            raise ValueError("invalid observed basket leg")
        leg_ids.add(leg["leg_id"])
        for bid in [leg["entry_binding"]]+leg["exit_bindings"]:
            if not isinstance(bid,UUID) or bid in seen:
                raise ValueError("invalid or duplicate basket binding")
            seen.add(bid)
            if len(seen)>512:raise ValueError("basket order capacity")
    _observed_scope(c,owner,legs[0]["entry_binding"])
    def read(bid):
        return dict(read_observed_order(c,owner,bid),binding_id=bid)
    return project_observed_basket(account,[dict(leg_id=leg["leg_id"],
        entry=read(leg["entry_binding"]),exits=[read(b) for b in leg["exit_bindings"]])
        for leg in legs])

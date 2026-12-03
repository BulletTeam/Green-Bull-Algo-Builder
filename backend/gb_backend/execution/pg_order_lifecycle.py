"""Trusted synthetic execution ledger for existing PostgreSQL cash and bound option intents.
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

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
from execution_safety import describe,policy_blockers,valid_contract_size,valid_contract_price
from order_intents import apply_order_transition,execution_binding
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


def bind_observed_order(c,owner,account,binding_id,expected,*,expected_provider="groww"):
    if not isinstance(account,UUID):raise ValueError("invalid observed order account")
    _observed_scope(c,owner,binding_id)
    if expected_provider=="kotak" and q(c,"SELECT 1 FROM gb_private.broker_unsubmitted_attempts WHERE owner_id=:u AND attempt_id=:a",u=owner,a=binding_id).scalar():
        raise Denied("dispatch_locally_retired")
    expected=execution_binding(expected)
    ack=q(c,"""SELECT acknowledgement FROM gb_private.broker_dispatch_outcomes
        WHERE owner_id=:u AND attempt_id=:b AND outcome='acknowledged'""",u=owner,b=binding_id).scalar()
    if ack is not None and (ack["reference"]!=expected["reference"] or ack["order_id"]!=expected["order_id"]):
        raise ValueError("dispatch acknowledgement identity conflict")
    # A previously reserved run reference cannot be attached to a different
    # order/basket, and original terms cannot change after loss of an ACK.
    reserved=q(c,"""SELECT attempt_id,account_id,terms FROM gb_private.broker_run_attempts
        WHERE owner_id=:u AND (attempt_id=:b OR
        (account_id=:a AND session_day=CAST(:d AS date) AND order_reference=:ref))""",
        u=owner,b=binding_id,a=account,d=expected["session_day"],ref=expected["reference"]).mappings().all()
    if reserved and (len(reserved)!=1 or reserved[0]["attempt_id"]!=binding_id
            or reserved[0]["account_id"]!=account
            or reserved[0]["terms"]!={k:x for k,x in expected.items() if k!="order_id"}):
        raise ValueError("reserved broker reference conflict")
    provider=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:a",
               u=owner,a=account).scalar()
    if provider!=expected_provider or provider not in ("groww","kotak","dhan","upstox"):raise Denied("not_found")
    prior=q(c,"SELECT account_id,terms FROM gb_private.broker_order_bindings WHERE owner_id=:u AND binding_id=:b",
            u=owner,b=binding_id).mappings().first()
    if prior is not None:
        if prior["account_id"]!=account or prior["terms"]!=expected:
            raise ValueError("broker order binding conflict")
        return expected
    q(c,"""INSERT INTO gb_private.broker_order_bindings(owner_id,binding_id,account_id,
         provider,session_day,broker_order_id,order_reference,terms)
         VALUES(:u,:b,:a,:provider,CAST(:d AS date),:o,:r,CAST(:t AS jsonb))""",
      u=owner,b=binding_id,a=account,provider=provider,d=expected["session_day"],o=expected["order_id"],
      r=expected["reference"],t=json.dumps(expected,allow_nan=False))
    return expected


def read_observed_order(c,owner,binding_id):
    if not isinstance(owner,UUID) or not isinstance(binding_id,UUID):raise ValueError("invalid observed order scope")
    row=q(c,"""SELECT b.account_id,b.provider,b.terms,o.version,o.observation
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
    checked=reconcile_order_observation(prior["terms"],account,observation,prior["observation"],provider=prior["provider"])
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


def _require_pinned_case_scope(snapshot,owner,run_id,account,strategy_id,revision):
    """Validate any new binding; never infer a case for older ledgers."""
    from uuid import uuid5

    if "_confirmed_case_binding" not in snapshot:
        return
    binding=snapshot["_confirmed_case_binding"]
    keys={"version","owner_id","run_id","account_id","strategy_id","strategy_revision","case_index","legs"}
    if (not isinstance(binding,dict) or set(binding)!=keys or type(binding["version"]) is not int
            or binding["version"]!=1 or type(binding["case_index"]) is not int or binding["case_index"]<0
            or binding["owner_id"]!=str(owner) or binding["run_id"]!=str(run_id)
            or binding["account_id"]!=str(account) or binding["strategy_id"]!=str(strategy_id)
            or binding["strategy_revision"]!=revision
            or not isinstance(binding["legs"],dict) or not 1<=len(binding["legs"])<=24):
        raise ValueError("invalid confirmed case binding")
    model_indices=[]
    for leg_id,leg in binding["legs"].items():
        if (not isinstance(leg,dict) or set(leg)!={"trade_key","side","quantity","contract","signal_minute"}
                or not isinstance(leg["trade_key"],str) or not 1<=len(leg["trade_key"])<=512
                or not isinstance(leg["contract"],dict)
                or type(leg["signal_minute"]) is not int or leg["signal_minute"]<=0
                or type(leg["quantity"]) is not int or leg["quantity"]<=0
                or leg["side"] not in ("buy","sell")):
            raise ValueError("invalid confirmed case leg")
        try:identity=json.loads(leg["trade_key"])
        except ValueError:raise ValueError("invalid confirmed case leg") from None
        if (not isinstance(identity,list) or len(identity) not in (5,8)
                or type(identity[0]) is not int or identity[0]!=leg["signal_minute"]
                or type(identity[1]) is not int or identity[1]!=binding["case_index"]
                or identity[2]!=leg["side"].upper()
                or not isinstance(identity[3],str) or identity[3]!=leg["contract"].get("groww_symbol")
                or not isinstance(identity[4],str) or identity[4]!=leg["contract"].get("expiry")
                or json.dumps(identity,separators=(",",":"))!=leg["trade_key"]
                or str(uuid5(run_id,leg["trade_key"]+":0"))!=leg_id):
            raise ValueError("invalid confirmed case leg")
        if len(identity)==8:
            if (identity[5]!="basket" or type(identity[6]) is not int or identity[6]!=identity[0]
                    or type(identity[7]) is not int or not 0<=identity[7]<24):
                raise ValueError("invalid confirmed case leg")
            model_indices.append(identity[7])
        else:model_indices.append(None)
    if model_indices!=[None] and (None in model_indices or len(model_indices)<2
            or sorted(model_indices)!=list(range(len(model_indices)))):
        raise ValueError("invalid confirmed case leg indices")


MULTICASE_OBSERVATION_FLAG="_multicase_observation_only"
MULTICASE_OBSERVATION_GROUPS="_confirmed_case_groups"


def _validate_case_groups(groups,owner,run_id,account,strategy_id,revision,session_day):
    """Validate the immutable first-minute grouping; never coalesce equal tokens."""
    from datetime import date
    if not isinstance(groups,list) or not 1<=len(groups)<=32:
        raise ValueError("invalid multicase observation groups")
    case_indices=[];all_legs={};minutes=set()
    day=(date.fromisoformat(session_day)-date(1970,1,1)).days
    for group in groups:
        _require_pinned_case_scope({"_confirmed_case_binding":group},owner,run_id,account,strategy_id,revision)
        index=group["case_index"]
        case_indices.append(index)
        for lid,pin in group["legs"].items():
            if lid in all_legs or pin["signal_minute"]//1440!=day:
                raise ValueError("multicase observation leg scope conflict")
            all_legs[lid]=pin
            minutes.add(pin["signal_minute"])
    if case_indices!=sorted(set(case_indices)) or len(all_legs)>32 or len(minutes)!=1:
        raise ValueError("multicase observation case scope conflict")
    return all_legs


def _multicase_pins(snapshot,owner,run_id,account,strategy_id,revision):
    if MULTICASE_OBSERVATION_FLAG not in snapshot and MULTICASE_OBSERVATION_GROUPS not in snapshot:
        return None
    if (snapshot.get(MULTICASE_OBSERVATION_FLAG) is not True
            or snapshot.get("source")!="live_observation_only" or snapshot.get("chart_only")
            or any(key in snapshot for key in ("_confirmed_case_binding","_initial_basket_plan",
                     "_first_basket_roll","_basket_roll_history","_basket_reentries","_live_cancel_journal"))):
        raise ValueError("invalid multicase observation run mode")
    if MULTICASE_OBSERVATION_GROUPS not in snapshot:return {}
    return _validate_case_groups(snapshot[MULTICASE_OBSERVATION_GROUPS],owner,run_id,account,
                                 strategy_id,revision,snapshot["session_day"])


def pin_multicase_observation_model(c,owner,run_id,*,engine,dataset,route,contracts,now):
    """Pin fresh model identities only on an explicitly created stopped ledger.

    This records an observation *scope*, not a fill or dispatch candidate.
    Existing active/legacy runs cannot be converted to this mode.
    """
    from .strategy_model_orders import review_initial_live_entry
    run=_live_run(c,owner,run_id)
    snapshot=run["snapshot"]
    if snapshot.get(MULTICASE_OBSERVATION_FLAG) is not True:
        raise Denied("multicase_observation_required")
    prior=snapshot.get(MULTICASE_OBSERVATION_GROUPS)
    review=review_initial_live_entry(c,owner,run_id,engine=engine,dataset=dataset,
                                      route=route,contracts=contracts,now=now)
    if review["state"]!="multi_case_initial_model_review" or review["candidates"]:
        raise Denied("multicase_model_scope_unavailable")
    groups=review["case_reviews"]
    _validate_case_groups(groups,owner,run_id,run["execution_account_id"],run["strategy_id"],
                         run["strategy_revision"],snapshot["session_day"])
    if prior is not None:
        if prior!=groups:raise ValueError("multicase observation scope immutable")
        return prior
    changed=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=jsonb_set(snapshot,'{_confirmed_case_groups}',CAST(:groups AS jsonb)),
            version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
          AND status='interrupted' AND stop_requested
          AND snapshot->>'source'='live_observation_only'
          AND snapshot->'_multicase_observation_only'='true'::jsonb
          AND NOT (snapshot ? '_confirmed_case_groups')
          AND NOT EXISTS (SELECT 1 FROM gb_private.broker_run_attempts a
                          WHERE a.owner_id=:u AND a.run_id=:r)
        RETURNING version""",u=owner,r=run_id,groups=json.dumps(groups,allow_nan=False)).scalar()
    if changed is None:raise Denied("multicase_observation_scope_changed")
    return groups


def register_live_observation_run(c,owner,run_id,*,strategy_id,strategy_revision,
                                  dataset_digest,instrument,name,route,session_day,active=False,chart_only=False,verify_active_execution=None,
                                  multicase_observation=False):
    """Register an explicitly identified, stopped observation-only run.

    Trusted host only. No strategy start, dispatch permission or simulated fills.
    The host must have selected the real strategy revision and original route.
    """
    from datetime import date
    if (type(active) is not bool or type(chart_only) is not bool or type(multicase_observation) is not bool
            or (active and chart_only) or (multicase_observation and (active or chart_only))):
        raise ValueError("invalid live run mode")
    from routing_preferences import parse,pin_run_route
    import re
    if (not all(isinstance(x,UUID) for x in (owner,run_id,strategy_id))
            or not isinstance(strategy_revision,str) or not re.fullmatch(r"[0-9a-f]{64}",strategy_revision)
            or not isinstance(dataset_digest,str) or not re.fullmatch(r"[0-9a-f]{64}",dataset_digest)
            or instrument not in ("N50","BN","SEN") or not isinstance(name,str) or not 1<=len(name)<=100
            or not isinstance(route,dict) or route.get("live_orders_enabled") is not False
            or route.get("source_role") not in ("primary","backup")
            or route.get("scope") not in ("saved_default","temporary_override")
            or date.fromisoformat(session_day).isoformat()!=session_day):
        raise ValueError("invalid live observation scope")
    selected=parse({k:route[k] for k in ("data_mode","data_account_id","backup_account_id","execution_account_id","revision")})
    if selected["data_mode"]!="own" or selected["revision"]<1:
        raise ValueError("private data route required")
    if route["source_role"]=="backup" and selected["backup_account_id"] is None:
        raise ValueError("backup data route missing")
    providers={}
    for field in ("data_account_id","backup_account_id","execution_account_id"):
        mid=selected[field]
        if mid is None:continue
        provider=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:a",
                   u=owner,a=mid).scalar()
        if provider is None:raise Denied("not_found")
        providers[field]=provider
    broker=providers.get("execution_account_id")
    if multicase_observation and broker!="groww":
        raise Denied("multicase_observation_provider_unsupported")
    if providers!=route.get("providers") or (not chart_only and broker not in ("groww","kotak")):
        raise ValueError("unsupported execution account")
    data_field="data_account_id" if route["source_role"]=="primary" else "backup_account_id"
    if chart_only and providers.get(data_field)!="groww":
        raise ValueError("unsupported observation data account")
    kotak_active=broker=="kotak" and active
    if kotak_active:
        if (providers.get(data_field)!="groww" or not callable(verify_active_execution)
                or verify_active_execution(c,owner,selected["execution_account_id"],broker) is not True):
            raise ValueError("unsupported execution account")
    route_fields={key:route[key] for key in ("data_mode","data_account_id","backup_account_id","execution_account_id","revision")}
    override={key:route_fields[key] for key in ("data_account_id","backup_account_id","execution_account_id")} if route["scope"]=="temporary_override" else None
    pin=pin_run_route(owner=owner,run=run_id,mode="live",strategy=strategy_id,
        strategy_revision=strategy_revision,saved=route_fields,revision=selected["revision"],
        role=route["source_role"],owned_accounts={selected[key]:p for key,p in providers.items()},override=override)
    _observed_scope(c,owner,run_id)
    if active:
        from .execution_safety import describe,policy_blockers
        policy=q(c,"""SELECT max_quantity,max_gross,emergency_latched FROM gb_private.execution_safety
            WHERE owner_id=:u AND account_id=:a FOR SHARE""",u=owner,a=selected["execution_account_id"]).mappings().first()
        blockers=policy_blockers(describe(policy),1,Decimal("0"))
        if blockers:raise Denied(blockers[0])
        if q(c,"""SELECT 1 FROM gb_private.strategy_runs WHERE owner_id=:u
            AND execution_account_id=:a AND execution_mode='live' AND status='running' AND run_id<>:r""",
            u=owner,a=selected["execution_account_id"],r=run_id).scalar():
            raise Denied("live_account_already_running")
    status="running" if active else "interrupted"
    snapshot=dict(id=str(run_id),name=name,execution_mode="live",source="live_supervisor" if active else "live_observation_only",
                  session_day=session_day,route_digest=pin.digest,live_orders_enabled=False,execution_eligible=False)
    if chart_only:snapshot["chart_only"]=True
    if multicase_observation:snapshot[MULTICASE_OBSERVATION_FLAG]=True
    if kotak_active:snapshot["_certified_execution_provider"]="kotak"
    prior=q(c,"""SELECT strategy_id,strategy_revision,dataset_digest,instrument,route_binding,
        snapshot,execution_mode,status,stop_requested FROM gb_private.strategy_runs
        WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id).mappings().first()
    if prior is not None:
        _require_pinned_case_scope(prior["snapshot"],owner,run_id,selected["execution_account_id"],
                                   strategy_id,strategy_revision)
        _multicase_pins(prior["snapshot"],owner,run_id,selected["execution_account_id"],strategy_id,strategy_revision)
        # Existing observation runs predate this evidence digest. Retry still
        # requires all the previous immutable keys and the exact route.
        if "route_digest" not in prior["snapshot"]:
            snapshot.pop("route_digest")
        if (prior["execution_mode"]!="live" or prior["status"]!=status or prior["stop_requested"]!=(not active)
                or prior["strategy_id"]!=strategy_id or prior["strategy_revision"]!=strategy_revision
                or prior["dataset_digest"]!=dataset_digest or prior["instrument"]!=instrument
                or prior["route_binding"]!=route or {k:v for k,v in prior["snapshot"].items()
                    if k not in ("_initial_basket_plan","_first_basket_roll","_basket_roll_history","_basket_abort","_basket_reentries","_live_review_checkpoint","_live_cancel_journal","_confirmed_case_binding",MULTICASE_OBSERVATION_GROUPS)}!=snapshot):
            raise ValueError("run identity conflict")
        return snapshot
    if chart_only and q(c,"""SELECT count(*) FROM gb_private.strategy_runs WHERE owner_id=:u
        AND execution_mode='live' AND snapshot->>'chart_only'='true' AND snapshot->>'session_day'=:day""",
        u=owner,day=session_day).scalar_one()>=8:
        raise Denied("chart_observation_limit")
    q(c,"""INSERT INTO gb_private.strategy_runs(owner_id,run_id,strategy_id,strategy_revision,
         execution_mode,instrument,data_account_id,backup_account_id,execution_account_id,
         route_binding,dataset_digest,snapshot,status,stop_requested)
         VALUES(:u,:r,:s,:rev,'live',:inst,:data,:backup,:account,CAST(:route AS jsonb),:digest,
         CAST(:snapshot AS jsonb),:status,:stop)""",u=owner,r=run_id,s=strategy_id,rev=strategy_revision,
         inst=instrument,data=selected["data_account_id"],backup=selected["backup_account_id"],
         account=selected["execution_account_id"],route=json.dumps(route,allow_nan=False),
         digest=dataset_digest,snapshot=json.dumps(snapshot,allow_nan=False),status=status,stop=not active)
    return snapshot


def _live_run(c,owner,run_id):
    _observed_scope(c,owner,run_id)
    row=q(c,"""SELECT execution_account_id,instrument,execution_mode,status,stop_requested,snapshot,
         route_binding,strategy_id,strategy_revision FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r""",
         u=owner,r=run_id).mappings().first()
    if row is None:raise Denied("not_found")
    source=row["snapshot"].get("source")
    observation=source=="live_observation_only" and row["status"]=="interrupted" and row["stop_requested"]
    active=source=="live_supervisor" and (row["status"]=="running" or
        row["status"]=="stopped" and row["stop_requested"])
    if row["execution_mode"]!="live" or not (observation or active):
        raise ValueError("not a live ledger run")
    if "_confirmed_case_binding" in row["snapshot"]:
        _require_pinned_case_scope(row["snapshot"],owner,run_id,row["execution_account_id"],
                                   row["strategy_id"],row["strategy_revision"])
    pins=_multicase_pins(row["snapshot"],owner,run_id,row["execution_account_id"],row["strategy_id"],row["strategy_revision"])
    if pins is not None and not observation:raise ValueError("invalid multicase observation status")
    return row


def require_active_live_run(c,owner,run_id,*,entry=False):
    """A retained observation ledger is never a real submission permit."""
    run=_live_run(c,owner,run_id)
    if run["snapshot"].get("source")!="live_supervisor" or run["status"]!="running":
        raise Denied("live_run_not_active")
    if entry and (run["stop_requested"] or run["snapshot"].get("_basket_abort")):
        raise Denied("live_run_stopping")
    return run


def request_active_live_stop(c,owner,run_id,now,*,reason="operator_abort"):
    """Latch stop under the owner ledger lock; never erase actual exposure."""
    from datetime import datetime
    if not isinstance(now,datetime) or now.utcoffset() is None:raise ValueError("aware stop clock required")
    if reason not in ("operator_abort","entry_approval_expired","entry_grant_unavailable"):
        raise ValueError("invalid stop reason")
    run=_live_run(c,owner,run_id)
    if run["snapshot"].get("source")!="live_supervisor":raise Denied("live_run_not_active")
    if run["status"]=="running":
        snap=dict(run["snapshot"])
        snap.setdefault("_basket_abort",dict(reason=reason,requested_at=now.isoformat()))
        state=read_live_run_state(c,owner,run_id)
        flat=not state["pending_bindings"] and all(l["remaining_quantity"]==0 for l in state["legs"])
        # Kotak live recovery must not claim broker-flat from local ledger alone.
        kotak=(snap.get("_certified_execution_provider")=="kotak"
               and run["route_binding"].get("providers",{}).get("execution_account_id")=="kotak")
        status="stopped" if flat and not kotak else "running"
        if not run["stop_requested"] or status=="stopped":
            q(c,"""UPDATE gb_private.strategy_runs SET snapshot=CAST(:p AS jsonb),status=:s,
                stop_requested=true,version=version+1,updated_at=clock_timestamp()
                WHERE owner_id=:u AND run_id=:r AND status='running'""",
                p=json.dumps(snap,allow_nan=False),s=status,u=owner,r=run_id)
    else:status=run["status"]
    return dict(run_id=str(run_id),checkpoint_status=status,stop_requested=True,
        worker_acknowledged=status=="stopped",live_orders_enabled=False)


def finish_active_live_stop(c,owner,run_id,now):
    run=require_active_live_run(c,owner,run_id)
    if not run["stop_requested"]:return False
    if run["snapshot"].get("_certified_execution_provider")=="kotak":return False
    state=read_live_run_state(c,owner,run_id)
    if state["pending_bindings"] or any(l["remaining_quantity"] for l in state["legs"]):return False
    return request_active_live_stop(c,owner,run_id,now)["checkpoint_status"]=="stopped"


def _original_terms(expected):
    if not isinstance(expected,dict) or "order_id" in expected:
        raise ValueError("original reference terms required")
    return {k:x for k,x in execution_binding(dict(expected,order_id="UNRESOLVED")).items()
            if k!="order_id"}


def _run_contract(instrument,terms,catalog):
    """Existing Groww catalog preview contract; never routes an order.

    Some Groww-specific previews pass their own catalog directly. Keep that
    pure compatibility interface. Ledger reservations must instead use the
    persisted execution account and the explicit provider selector below.
    """
    return _run_provider_contract(instrument,terms,catalog,provider="groww")


def _run_provider_contract(instrument,terms,catalog,*,provider,certified_kotak=False):
    """Validate contract/session/size in GB; the selected adapter maps native IDs."""
    from datetime import date
    import re
    exchange,underlying={"N50":("NSE","NIFTY"),"BN":("NSE","BANKNIFTY"),
                         "SEN":("BSE","SENSEX")}[instrument]
    if terms["exchange"]!=exchange or terms["segment"]!="FNO":
        raise ValueError("run instrument mismatch")
    # Groww is the supported source of *canonical* strategy identities here.
    # A certified Kotak executor still maps this identity independently to
    # native broker terms before dispatch; this is not venue fallback.
    if provider!="groww" and not (provider=="kotak" and certified_kotak is True):
        raise Denied("execution_contract_provider_not_supported")
    from groww_instruments import resolve_live_option_identity
    identity=resolve_live_option_identity(catalog,exchange,underlying,terms["symbol"])
    expiry=date.fromisoformat(identity["expiry_raw"])
    if expiry<date.fromisoformat(terms["session_day"]):raise ValueError("expired contract")
    def number(k):
        raw=identity[k+"_raw"]
        if not isinstance(raw,str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?",raw):
            raise ValueError("invalid run contract number")
        n=Decimal(raw)
        if n<=0:raise ValueError("invalid run contract number")
        return n
    lot=number("lot_size");tick=number("tick_size");strike=number("strike_price")
    if lot!=lot.to_integral_value() or lot>10**7 or not valid_contract_size(terms["quantity"],int(lot)):
        raise ValueError("invalid run contract lot")
    if not valid_contract_price(Decimal(terms["limit_price"]),tick):raise ValueError("invalid run contract tick")
    return dict(exchange=exchange,segment="FNO",trading_symbol=identity["trading_symbol"],
                groww_symbol=identity["groww_symbol"],exchange_token=identity["exchange_token"],
                underlying_symbol=underlying,underlying_token=identity["underlying_token"],
                expiry=expiry.isoformat(),option_type=identity["option_type"],
                strike=format(strike.normalize(),"f"),lot_size=int(lot),tick_size=format(tick.normalize(),"f"))


def stage_live_order_attempt(c,owner,run_id,attempt_id,leg_id,event_index,expected,catalog,*,target_tag=None,target_quantity=None):
    """Persist original terms BEFORE any order transport, with no send authority."""
    if (not isinstance(attempt_id,UUID) or not isinstance(leg_id,UUID)
            or type(event_index) is not int or not 0<=event_index<=128):
        raise ValueError("invalid live attempt identity")
    if target_tag is not None or target_quantity is not None:
        if (target_tag not in ("T1","T2") or type(target_quantity) is not int
                or not 1<=target_quantity<=999999999 or event_index==0):
            raise ValueError("invalid exit target attribution")
    run=_live_run(c,owner,run_id);account=run["execution_account_id"]
    if run["snapshot"].get("chart_only") is True:raise Denied("live_order_mutations_disabled_for_chart")
    if run["snapshot"].get("source")=="live_supervisor":require_active_live_run(c,owner,run_id,entry=event_index==0)
    terms=_original_terms(expected)
    if terms["session_day"]!=run["snapshot"]["session_day"]:
        raise ValueError("run session day mismatch")
    route=run["route_binding"]
    providers=route.get("providers") if isinstance(route,dict) else None
    if not isinstance(providers,dict) or route.get("execution_account_id")!=str(account):
        raise Denied("execution_route_changed")
    broker=providers.get("execution_account_id")
    certified_kotak=(broker=="kotak" and run["snapshot"].get("source")=="live_supervisor"
        and run["snapshot"].get("_certified_execution_provider")=="kotak")
    if certified_kotak:
        from .live_reconciliation import _active_execution_provider
        if _active_execution_provider(c,owner,run)!="kotak":
            raise Denied("execution_route_changed")
    contract=_run_provider_contract(run["instrument"],terms,catalog,provider=broker,
        certified_kotak=certified_kotak)
    pins=None
    if MULTICASE_OBSERVATION_FLAG in run["snapshot"] or MULTICASE_OBSERVATION_GROUPS in run["snapshot"]:
        pins=_multicase_pins(run["snapshot"],owner,run_id,account,run["strategy_id"],run["strategy_revision"])
    if pins is not None:
        pin=pins.get(str(leg_id))
        if (pin is None or (event_index==0 and (terms["side"]!=pin["side"] or terms["quantity"]!=pin["quantity"]
                or any(contract.get(key)!=value for key,value in pin["contract"].items() if key!="data_provider")))):
            raise ValueError("multicase observation attempt binding mismatch")
    prior=q(c,"""SELECT run_id,account_id,leg_id,event_index,terms,contract,target_tag,target_quantity
        FROM gb_private.broker_run_attempts WHERE owner_id=:u AND attempt_id=:b""",
        u=owner,b=attempt_id).mappings().first()
    checked=dict(run_id=run_id,account_id=account,leg_id=leg_id,event_index=event_index,
                 terms=terms,contract=contract,target_tag=target_tag,target_quantity=target_quantity)
    if prior is not None:
        if dict(prior)!=checked:raise ValueError("live attempt identity conflict")
        return checked
    if q(c,"""SELECT 1 FROM gb_private.broker_order_bindings WHERE owner_id=:u AND
         (binding_id=:b OR (account_id=:a AND session_day=CAST(:d AS date) AND order_reference=:ref))""",
         u=owner,b=attempt_id,a=account,d=terms["session_day"],ref=terms["reference"]).scalar():
        raise ValueError("broker order already bound before run reservation")
    rows=q(c,"""SELECT leg_id,event_index,terms,contract FROM gb_private.broker_run_attempts
          WHERE owner_id=:u AND run_id=:r ORDER BY leg_id,event_index LIMIT 513""",
          u=owner,r=run_id).mappings().all()
    same=[x for x in rows if x["leg_id"]==leg_id]
    if len(rows)>=512 or (not same and len({x["leg_id"] for x in rows})>=32):
        raise ValueError("live run attempt capacity")
    if event_index!=len(same):raise ValueError("live leg event sequence")
    if event_index==0 and run["snapshot"].get("_basket_abort"):
        raise Denied("basket_recovery_required")
    if same:
        entry=same[0]
        if (contract!=entry["contract"] or terms["side"]==entry["terms"]["side"]
                or terms["product"]!=entry["terms"]["product"]):
            raise ValueError("live exit contract or side mismatch")
        # Under the same owner lock, consume confirmed actual position, not
        # requested entry quantity. Existing staged attempts remain idempotent.
        from .order_intents import validate_confirmed_exit
        state=read_live_run_state(c,owner,run_id)
        leg=next(x for x in state["legs"] if x["leg_id"]==str(leg_id))
        validate_confirmed_exit(leg["entry_side"],leg["remaining_quantity"],
            terms["side"],terms["quantity"],pending=bool(leg["pending_bindings"]))
        if target_tag is not None:
            lot=contract["lot_size"]
            progress=leg["target_progress"]
            if leg["entry_quantity"]%lot or target_quantity%lot:
                raise ValueError("target requires whole-lot allocation")
            if any(a["target_tag"] is None and (a["filled_quantity"] or 0)>0 for a in leg["exit_attempts"]):
                raise ValueError("unattributed prior exit fill")
            previous=progress.get(target_tag)
            if previous is not None and previous["planned_quantity"]!=target_quantity:
                raise ValueError("target allocation immutable")
            total=target_quantity+sum(p["planned_quantity"] for tag,p in progress.items() if tag!=target_tag)
            if total>leg["entry_quantity"]-lot:
                raise ValueError("target allocation must retain one runner lot")
            filled=previous["confirmed_filled_quantity"] if previous else 0
            if terms["quantity"]>target_quantity-filled:
                raise ValueError("target quantity exceeded")
    q(c,"""INSERT INTO gb_private.broker_run_attempts(owner_id,run_id,account_id,attempt_id,
         leg_id,event_index,session_day,order_reference,terms,contract,target_tag,target_quantity)
         VALUES(:u,:r,:a,:b,:leg,:idx,CAST(:d AS date),:ref,CAST(:t AS jsonb),CAST(:contract AS jsonb),:tag,:target_qty)""",
         u=owner,r=run_id,a=account,b=attempt_id,leg=leg_id,idx=event_index,d=terms["session_day"],
         ref=terms["reference"],t=json.dumps(terms),contract=json.dumps(contract),tag=target_tag,target_qty=target_quantity)
    return checked


def read_live_attempt(c,owner,attempt_id):
    _observed_scope(c,owner,attempt_id)
    row=q(c,"""SELECT run_id,account_id,leg_id,event_index,terms,contract,target_tag,target_quantity
         FROM gb_private.broker_run_attempts WHERE owner_id=:u AND attempt_id=:b""",
         u=owner,b=attempt_id).mappings().first()
    if row is None:raise Denied("not_found")
    _live_run(c,owner,row["run_id"])
    return dict(row)


def retire_unsubmitted_entry(c,owner,attempt_id,now):
    """Record a stopped Kotak entry proven never dispatched, not a broker result.

    The owner ledger lock is shared with claim and observed-binding writes.
    Existing unknown claims are never retired or resent. Original attempt
    identity remains immutable and readable for audit.
    """
    from datetime import datetime
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("aware retirement clock required")
    attempt=read_live_attempt(c,owner,attempt_id)
    run=require_active_live_run(c,owner,attempt["run_id"])
    if (attempt["event_index"]!=0 or not run["stop_requested"]
            or run["execution_account_id"]!=attempt["account_id"]
            or run["snapshot"].get("_certified_execution_provider")!="kotak"
            or run["route_binding"].get("providers",{}).get("execution_account_id")!="kotak"):
        raise Denied("unsubmitted_retirement_scope")
    if q(c,"""SELECT 1 FROM gb_private.broker_dispatch_claims WHERE owner_id=:u AND attempt_id=:a
        UNION ALL SELECT 1 FROM gb_private.broker_dispatch_outcomes WHERE owner_id=:u AND attempt_id=:a
        UNION ALL SELECT 1 FROM gb_private.broker_order_bindings WHERE owner_id=:u AND (binding_id=:a OR
            (account_id=:account AND session_day=CAST(:day AS date) AND order_reference=:ref))
        UNION ALL SELECT 1 FROM gb_private.broker_order_observations WHERE owner_id=:u AND binding_id=:a
        LIMIT 1""",u=owner,a=attempt_id,account=attempt["account_id"],day=attempt["terms"]["session_day"],
        ref=attempt["terms"]["reference"]).scalar():
        raise Denied("unsubmitted_retirement_not_proven")
    q(c,"""INSERT INTO gb_private.broker_unsubmitted_attempts(owner_id,attempt_id,reason,retired_at)
        VALUES(:u,:a,'stopped_before_dispatch',:now) ON CONFLICT DO NOTHING""",u=owner,a=attempt_id,now=now)
    return dict(state="local_never_dispatched",attempt_id=str(attempt_id),execution_eligible=False,live_orders_enabled=False)


def read_live_run_state(c,owner,run_id):
    """All reserved attempts, including those with no broker response yet."""
    from .order_intents import project_observed_basket
    run=_live_run(c,owner,run_id);account=run["execution_account_id"]
    route=run.get("route_binding")
    providers=route.get("providers") if isinstance(route,dict) else None
    provider=providers.get("execution_account_id") if isinstance(providers,dict) else None
    if provider not in ("groww","kotak","dhan","upstox"):
        raise ValueError("run execution provider unavailable")
    kotak_active=provider=="kotak"
    retirement_column="t.retired_at" if kotak_active else "NULL::timestamptz"
    retirement_join=("LEFT JOIN gb_private.broker_unsubmitted_attempts t ON t.owner_id=a.owner_id AND t.attempt_id=a.attempt_id" if kotak_active else "")
    rows=q(c,f"""SELECT a.attempt_id,a.leg_id,a.event_index,a.terms AS original,a.contract,a.target_tag,a.target_quantity,
        b.terms,b.account_id,b.provider,o.version,o.observation,
        d.claim_id AS dispatch_claim,do_.outcome AS dispatch_outcome,{retirement_column} AS local_retired_at
        FROM gb_private.broker_run_attempts a
        LEFT JOIN gb_private.broker_dispatch_claims d ON d.owner_id=a.owner_id AND d.attempt_id=a.attempt_id
        LEFT JOIN gb_private.broker_dispatch_outcomes do_ ON do_.owner_id=a.owner_id AND do_.attempt_id=a.attempt_id
        {retirement_join}
        LEFT JOIN gb_private.broker_order_bindings b ON b.owner_id=a.owner_id AND b.binding_id=a.attempt_id
        LEFT JOIN LATERAL (SELECT version,observation FROM gb_private.broker_order_observations
          WHERE owner_id=a.owner_id AND binding_id=a.attempt_id ORDER BY version DESC LIMIT 1) o ON true
        WHERE a.owner_id=:u AND a.run_id=:r ORDER BY a.leg_id,a.event_index LIMIT 513""",
        u=owner,r=run_id).mappings().all()
    if len(rows)>512:raise ValueError("live run attempt capacity")
    legs={};contracts={};targets={};recorded_events={};retired_legs=set();retired=[]
    scope=run["snapshot"].get("_confirmed_case_binding")
    case_pins=None
    if MULTICASE_OBSERVATION_FLAG in run["snapshot"] or MULTICASE_OBSERVATION_GROUPS in run["snapshot"]:
        case_pins=_multicase_pins(run["snapshot"],owner,run_id,account,run["strategy_id"],run["strategy_revision"])
    for row in rows:
        leg_id=row["leg_id"]
        if row["event_index"]!=recorded_events.get(leg_id,0) or leg_id in retired_legs:
            raise ValueError("live run attempt sequence")
        recorded_events[leg_id]=row["event_index"]+1
        if row["local_retired_at"] is not None:
            if (provider!="kotak" or run["snapshot"].get("source")!="live_supervisor"
                    or row["event_index"]!=0 or row["dispatch_claim"] is not None
                    or row["dispatch_outcome"] is not None or row["terms"] is not None
                    or row["version"] is not None or row["observation"] is not None
                    or str(row["attempt_id"]) in run["snapshot"].get("_live_cancel_journal",{})):
                raise ValueError("retired entry has contradictory broker evidence")
            retired_legs.add(leg_id);retired.append(str(row["attempt_id"]));continue
        if case_pins is not None:
            pinned=case_pins.get(str(row["leg_id"]))
            if (pinned is None or (row["event_index"]==0 and (row["original"]["side"]!=pinned["side"]
                    or row["original"]["quantity"]!=pinned["quantity"]
                    or any(row["contract"].get(key)!=value for key,value in pinned["contract"].items()
                           if key!="data_provider")))):
                raise ValueError("multicase observation attempt binding mismatch")
        if row["provider"] is not None and row["provider"]!=provider:
            raise ValueError("live run provider scope mismatch")
        if scope and row["event_index"]==0:
            pinned=scope["legs"].get(str(row["leg_id"]))
            if pinned and (row["original"]["side"]!=pinned["side"]
                    or row["original"]["quantity"]!=pinned["quantity"]
                    or any(row["contract"].get(field)!=value for field,value in pinned["contract"].items()
                           if field!="data_provider")):
                raise ValueError("confirmed case attempt binding mismatch")
        terms=row["terms"]
        if terms is None:
            terms=dict(row["original"],order_id="UNRESOLVED")
        elif row["account_id"]!=account or _original_terms({k:x for k,x in terms.items() if k!="order_id"})!=row["original"]:
            raise ValueError("live run order evidence scope mismatch")
        leg=legs.setdefault(row["leg_id"],[])
        if row["event_index"]!=len(leg):raise ValueError("live run attempt sequence")
        if row["leg_id"] in contracts and contracts[row["leg_id"]]!=row["contract"]:
            raise ValueError("live run contract changed")
        contracts[row["leg_id"]]=row["contract"]
        targets[str(row["attempt_id"])]=(row["target_tag"],row["target_quantity"])
        leg.append(dict(binding_id=row["attempt_id"],account_id=account,terms=terms,
                        provider=provider,version=row["version"],observation=row["observation"]))
    if legs:
        state=project_observed_basket(account,[dict(leg_id=lid,entry=items[0],exits=items[1:])
                                             for lid,items in legs.items()])
        for item in state["legs"]:
            item["contract_identity"]=contracts[UUID(item["leg_id"])]
            progress={}
            for attempt in item["exit_attempts"]:
                tag,planned=targets[attempt["binding_id"]]
                attempt.update(target_tag=tag,target_quantity=planned)
                if tag is None:continue
                p=progress.setdefault(tag,dict(planned_quantity=planned,confirmed_filled_quantity=0,pending=False))
                if p["planned_quantity"]!=planned:raise ValueError("inconsistent target allocation")
                p["confirmed_filled_quantity"]+=attempt["filled_quantity"] or 0
                p["pending"]|=not attempt["terminal"]
                if p["confirmed_filled_quantity"]>planned:raise ValueError("target fill exceeds allocation")
            for p in progress.values():
                p["remaining_quantity"]=p["planned_quantity"]-p["confirmed_filled_quantity"]
                p["complete"]=p["remaining_quantity"]==0 and not p["pending"]
            item["target_progress"]=progress
    else:
        state=dict(source="selected_broker_basket_observations",account_id=str(account),
                   session_day=run["snapshot"]["session_day"],legs=[],markers=[],pending_bindings=[],
                   realized_gross="0",state="awaiting_reconciliation",complete_account_position=False,
                   fees_included=False,execution_eligible=False,live_orders_enabled=False)
    from .live_dispatch import cancel_projection
    cancels=run["snapshot"].get("_live_cancel_journal",{})
    cancel_states={str(row["attempt_id"]):cancel_projection(cancels[str(row["attempt_id"])],row["version"],row["observation"])
        for row in rows if str(row["attempt_id"]) in cancels}
    case_scope={}
    if scope:
        case_scope={"confirmed_case_scope":dict(case_index=scope["case_index"],initial_legs=[
            dict(leg_id=lid,model_index=(identity[7] if len(identity)==8 else None))
            for lid,pin in scope["legs"].items() for identity in [json.loads(pin["trade_key"])]])}
    if case_pins is not None:
        reviews=[]
        for group in run["snapshot"].get(MULTICASE_OBSERVATION_GROUPS,[]):
            expected=set(group["legs"])
            observed={str(lid):items for lid,items in legs.items() if str(lid) in expected}
            if observed:
                projection=project_observed_basket(account,[dict(leg_id=UUID(lid),entry=items[0],exits=items[1:])
                                                           for lid,items in observed.items()])
            else:projection=dict(state="awaiting_observation",legs=[],markers=[],pending_bindings=[],
                                 realized_gross="0",complete_account_position=False,execution_eligible=False,
                                 live_orders_enabled=False)
            for leg in projection["legs"]:
                leg["contract_identity"]=contracts[UUID(leg["leg_id"])]
            missing=sorted(expected-set(observed))
            if missing:projection["state"]="awaiting_observation"
            reviews.append(dict(projection,case_index=group["case_index"],
                                strategy_id=group["strategy_id"],strategy_revision=group["strategy_revision"],
                                initial_leg_ids=sorted(expected),missing_leg_ids=missing))
        if not reviews or any(review["missing_leg_ids"] for review in reviews):
            state["state"]="awaiting_observation"
        case_scope={"multicase_observation_only":True,"confirmed_case_groups":reviews}
    return dict(state,**case_scope,**({"cancel_states":cancel_states} if cancel_states else {}),run_id=str(run_id),execution_mode="live",source="live_run_broker_evidence",
                execution_provider=provider,stop_requested=run["stop_requested"] is True,
                checkpoint_status=run["status"],recorded_attempts=len(rows),worker_liveness="not_checked" if run["snapshot"].get("source")=="live_supervisor" else "not_started",
                first_roll_recorded=bool(run["snapshot"].get("_first_basket_roll")),
                basket_abort_requested=bool(run["snapshot"].get("_basket_abort")),
                basket_reentry_enabled=bool((run["snapshot"].get("_initial_basket_plan") or {}).get("reentry_candidates")),
                basket_mixed_roll_enabled=bool((run["snapshot"].get("_initial_basket_plan") or {}).get("mixed_roll_candidates")),
                **({"local_retired_bindings":retired} if retired else {}),
                dispatch_states={str(row["attempt_id"]):("local_never_dispatched" if row["local_retired_at"] is not None
                    else "not_claimed" if row["dispatch_claim"] is None else row["dispatch_outcome"] or "unknown") for row in rows})



def _review_evidence_digest(state):
    """Stable digest of the exact observed run projection, not an order permit."""
    from hashlib import sha256
    import json
    return sha256(json.dumps(state,sort_keys=True,separators=(",",":"),
        ensure_ascii=False,allow_nan=False).encode("utf-8")).hexdigest()


def _live_builder_signal_evidence(run,evidence,stamp):
    """Seal only rule-bar identities from the same routed supervisor sample."""
    from datetime import date
    from groww_paper_candles import IST
    import re
    if not isinstance(evidence,dict) or evidence.get("route")!=run["route_binding"]:return None
    spot=evidence.get("spot")
    scope={"N50":("NSE","NIFTY"),"BN":("NSE","BANKNIFTY"),"SEN":("BSE","SENSEX")}.get(run["instrument"])
    if (not isinstance(spot,dict) or scope is None or (spot.get("exchange"),spot.get("trading_symbol"))!=scope
            or spot.get("segment")!="CASH" or spot.get("groww_symbol")!="-".join(scope)
            or not re.fullmatch(r"[0-9]{1,20}",str(spot.get("exchange_token","")))
            or type(spot.get("exchange_token")) is not str
            or not re.fullmatch(r"[a-f0-9]{64}",str(evidence.get("route_generation","")))):
        return None
    local=stamp.astimezone(IST)
    day=(local.date()-date(1970,1,1)).days*1440
    minute=day+local.hour*60+local.minute
    opening=day+555
    if (not opening<minute<day+930 or type(evidence.get("observed_minute")) is not int
            or evidence["observed_minute"]!=minute
            or evidence.get("completed_minutes")!=list(range(opening,minute))):
        return None
    observations=evidence.get("events")
    if (not isinstance(observations,list) or len(observations)>128
            or (not observations and run["snapshot"].get("chart_only") is not True)):
        return None
    events={}
    for event in observations:
        if (not isinstance(event,list) or len(event)!=4 or any(type(x) is not int for x in event)):
            return None
        case,start,end,tf=event
        if not 0<=case<32 or not 1<=tf<=375 or not opening<=start<end<=minute or end-start!=tf or (start-opening)%tf:
            return None
        anchor=start*60000-19800000
        events[(anchor,case)]=dict(kind="entry_rule",case_index=case,time_ms=anchor,
                                   bar_close_ms=end*60000-19800000,interval_seconds=tf*60)
    return dict(spot={k:spot[k] for k in ("exchange","segment","exchange_token","trading_symbol","groww_symbol")},
                instrument=run["instrument"],strategy_revision=run["strategy_revision"],
                route=run["route_binding"],route_generation=evidence["route_generation"],
                events=[events[k] for k in sorted(events)])


def record_live_review_checkpoint(c,owner,run_id,state,review):
    """Persist server-owned, non-executable review status under the owner lock.

    A later observed fill, pending reservation or abort invalidates the record.
    No terms, prices, settings, credentials or executable candidate are stored.
    """
    import json,re
    from datetime import datetime
    from groww_paper_candles import IST
    run=_live_run(c,owner,run_id)
    actual=read_live_run_state(c,owner,run_id)
    if actual!=state:return False
    if (review.get("run_id")!=str(run_id) or review.get("account_id")!=actual["account_id"]
            or review.get("session_day")!=actual["session_day"]
            or review.get("execution_eligible") is not False or review.get("live_orders_enabled") is not False
            or not isinstance(review.get("state"),str) or not re.fullmatch("[a-z_]{1,100}",review["state"])
            or not isinstance(review.get("candidates"),list) or len(review["candidates"])>32):
        raise ValueError("invalid live review checkpoint")
    stamp=datetime.fromisoformat(review["reviewed_at"])
    if stamp.utcoffset() is None or stamp.astimezone(IST).date().isoformat()!=actual["session_day"]:
        raise ValueError("invalid live review checkpoint time")
    prior=run["snapshot"].get("_live_review_checkpoint")
    if prior and stamp<datetime.fromisoformat(prior["reviewed_at"]):return False
    record=dict(reviewed_at=stamp.isoformat(),decision_state=review["state"],
        candidate_count=len(review["candidates"]),evidence_digest=_review_evidence_digest(actual))
    builder=_live_builder_signal_evidence(run,review.get("_builder_signal_audit"),stamp)
    last=prior.get("builder_signal_review") if isinstance(prior,dict) else None
    if (isinstance(last,dict) and last.get("route")==run["route_binding"]
            and last.get("strategy_revision")==run["strategy_revision"]):
        if builder is None:
            builder=last
        elif all(last.get(k)==builder[k] for k in ("route_generation","spot","instrument")):
            # Observed historical hits survive subsequent no-hit reviews.
            hits={(e["time_ms"],e["case_index"]):e for e in last["events"]+builder["events"]}
            builder["events"]=[hits[k] for k in sorted(hits)[-128:]]
    if builder is not None:record["builder_signal_review"]=builder
    from .multicase_review_journal import prepare_review_events,append_review_events
    journal=prepare_review_events(owner,run_id,run,actual,review,stamp)
    def save_checkpoint():
        if prior==record:return True
        updated=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=jsonb_set(snapshot,'{_live_review_checkpoint}',CAST(:p AS jsonb)),
            version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
          AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only') OR (status='running' AND snapshot->>'source'='live_supervisor'))
          AND COALESCE(snapshot->'_live_review_checkpoint','null'::jsonb)=CAST(:prior AS jsonb)
        RETURNING version""",u=owner,r=run_id,p=json.dumps(record,allow_nan=False),
        prior=json.dumps(prior,allow_nan=False)).scalar()
        return updated is not None
    if journal is None:return save_checkpoint()
    # A malformed or refused append cannot leave even a generic checkpoint.
    with c.begin_nested():
        if not save_checkpoint():return False
        append_review_events(c,journal)
    return True


def read_live_builder_signals(c,owner,run_id,route_generation,*,instrument=None):
    """Return only chart presentation fields from the current authorized route."""
    payload=dict(state="unavailable",source="builder_closed_bar_review",events=[],execution_eligible=False)
    run=q(c,"""SELECT snapshot,route_binding,instrument,strategy_revision
        FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
        u=owner,r=run_id).mappings().first()
    if run is None:return None,payload
    record=run["snapshot"].get("_live_review_checkpoint")
    receipt=record.get("builder_signal_review") if isinstance(record,dict) else None
    if (not isinstance(receipt,dict) or receipt.get("route_generation")!=route_generation
            or receipt.get("route")!=run["route_binding"] or receipt.get("instrument")!=run["instrument"]
            or receipt.get("strategy_revision")!=run["strategy_revision"]):
        return None,payload
    spot=receipt["spot"]
    keys=("exchange","segment","exchange_token")
    if instrument is not None and tuple(spot[k] for k in keys)!=tuple(instrument):return None,payload
    return spot,dict(payload,state="observed",events=receipt["events"]) if receipt["events"] else payload


def live_review_checkpoint_status(snapshot,state):
    """Public owner projection of last review; never a current worker heartbeat."""
    record=snapshot.get("_live_review_checkpoint")
    base=dict(source="server_readonly_review",execution_eligible=False,live_orders_enabled=False,
              worker_liveness="not_checked")
    if not record:return dict(base,state="not_recorded")
    if record["evidence_digest"]!=_review_evidence_digest(state):
        return dict(base,state="evidence_changed",reviewed_at=record["reviewed_at"])
    return dict(base,state="last_review_recorded",reviewed_at=record["reviewed_at"],
        decision_state=record["decision_state"],candidate_count=record["candidate_count"])


def live_chart_spot(state,instrument):
    """Derive exact underlying only from this run's persisted contract identities."""
    expected={"N50":("NSE","NIFTY"),"BN":("NSE","BANKNIFTY"),"SEN":("BSE","SENSEX")}.get(instrument)
    if expected is None or not state["legs"]:return None
    spots=set()
    import re
    for leg in state["legs"]:
        c=leg["contract_identity"]
        token=c.get("underlying_token")
        if ((c.get("exchange"),c.get("underlying_symbol"))!=expected
                or not isinstance(token,str) or not re.fullmatch(r"[0-9]{1,20}",token)):
            raise ValueError("invalid persisted underlying identity")
        spots.add(token)
    if len(spots)!=1:raise ValueError("conflicting persisted underlying identity")
    return dict(exchange=expected[0],segment="CASH",exchange_token=next(iter(spots)),
                trading_symbol=expected[1],groww_symbol="-".join(expected))


def live_run_payoff_basis(state,bars):
    """Scenario inputs from confirmed run fills, not a live valuation.

    A historical spot observation must not precede any fill in the current
    projection. Pending orders and expired open legs block the scenario.
    Never round a partially filled lot to a different quantity.
    """
    from datetime import datetime,time,timezone
    from groww_paper_candles import IST
    from math import isfinite
    if state["source"]!="live_run_broker_evidence" or state["execution_mode"]!="live":
        raise ValueError("invalid payoff evidence scope")
    base=dict(source="confirmed_run_fill_basis",run_id=state["run_id"],
        account_id=state["account_id"],session_day=state["session_day"],
        fees_included=False,execution_eligible=False,live_orders_enabled=False)
    if state["pending_bindings"]:return dict(base,state="pending_reconciliation")
    opened=[l for l in state["legs"] if l["remaining_quantity"]>0]
    if not opened:return dict(base,state="flat")
    if not bars:return dict(base,state="spot_unavailable")
    last=bars[-1]
    anchor=datetime.fromtimestamp((last["start_ms"]+60000)/1000,timezone.utc)
    local=anchor.astimezone(IST)
    if local.date().isoformat()!=state["session_day"]:
        return dict(base,state="spot_unavailable")
    if any(datetime.fromisoformat(m["timestamp"])>=anchor for m in state["markers"]):
        return dict(base,state="spot_precedes_fill")
    spot=float(last["close"])
    if not isfinite(spot) or spot<=0:raise ValueError("invalid payoff spot")
    legs=[]
    for l in opened:
        c=l["contract_identity"]
        expiry=datetime.fromisoformat(c["expiry"]).date()
        expiry_time=datetime.combine(expiry,time(15,30),tzinfo=IST)
        seconds=(expiry_time-anchor).total_seconds()
        if seconds<=0:return dict(base,state="expiry_horizon_unavailable")
        qty=l["remaining_quantity"];lot=c["lot_size"]
        premium=Decimal(l["average_entry_price"])
        if not premium.is_finite() or premium<=0 or type(qty) is not int or qty<=0 or type(lot) is not int or lot<=0:
            raise ValueError("invalid payoff position")
        legs.append(dict(leg_id=l["leg_id"],act=l["entry_side"].upper(),opt=c["option_type"],strike=c["strike"],
            expiry=c["expiry"],qty=qty,lot_size=lot,premium=format(premium,"f"),
            T_days=seconds/86400))
    return dict(base,state="scenario_available",spot=spot,anchor_ms=last["start_ms"]+60000,
        legs=legs,assumed_iv_pct=20,assumed_rate=0.07)


def marked_basket_result(state,bars,marks):
    """Gross run P&L at one completed minute using confirmed remaining cost."""
    from decimal import localcontext
    result=dict(source="groww_completed_minute_history",run_id=state["run_id"],
                account_id=state["account_id"],fees_included=False)
    if state["pending_bindings"]:
        return dict(result,state="pending_reconciliation")
    legs=[leg for leg in state["legs"] if leg["remaining_quantity"]]
    realized=Decimal(state["realized_gross"])
    if not legs:
        return dict(result,state="flat",realized=str(realized),unrealized="0",gross=str(realized))
    basis=live_run_payoff_basis(state,bars)
    if basis["state"]!="scenario_available":
        return dict(result,state=basis["state"])
    with localcontext() as ctx:
        ctx.prec=40
        unrealized=Decimal(0)
        details=[]
        for leg in legs:
            contract=leg["contract_identity"]
            price=marks.get((contract["exchange"],contract["groww_symbol"]))
            if price is None:
                continue
            close=Decimal(str(price))
            if not close.is_finite() or close<=0:
                continue
            qty=leg["remaining_quantity"]
            pnl=(close*qty-Decimal(leg["remaining_cost"]))*(1 if leg["entry_side"]=="buy" else -1)
            unrealized+=pnl
            details.append(dict(leg_id=leg["leg_id"],symbol=contract["trading_symbol"],quantity=qty,
                                close=str(close),unrealized=str(pnl)))
        if len(details)!=len(legs):
            return dict(result,state="missing_contract_close",legs=details,anchor_ms=basis["anchor_ms"])
        return dict(result,state="marked",anchor_ms=basis["anchor_ms"],legs=details,
                    realized=str(realized),unrealized=str(unrealized),gross=str(realized+unrealized))


def next_pending_live_attempt(c,owner,session_day,after=None):
    """One same-day pending original reference in the trusted owner's RLS scope.

    Cursor wraps; terminal orders and historical sessions are never polled.
    This is a read selection, not authority to submit or cancel an order.
    """
    from datetime import date
    if not isinstance(owner,UUID) or type(session_day) is not date or (after is not None and not isinstance(after,UUID)):
        raise ValueError("invalid pending order cursor")
    row=q(c,"""SELECT a.attempt_id,a.run_id
        FROM gb_private.broker_run_attempts a
        JOIN gb_private.strategy_runs r ON r.owner_id=a.owner_id AND r.run_id=a.run_id
        LEFT JOIN LATERAL (
          SELECT observation FROM gb_private.broker_order_observations
          WHERE owner_id=a.owner_id AND binding_id=a.attempt_id ORDER BY version DESC LIMIT 1
        ) o ON true
        WHERE a.owner_id=:u AND a.session_day=:d AND r.execution_mode='live'
          AND ((r.status='interrupted' AND r.stop_requested AND r.snapshot->>'source'='live_observation_only')
            OR (r.status='running' AND r.snapshot->>'source'='live_supervisor'))
          AND NOT EXISTS(SELECT 1 FROM gb_private.broker_unsubmitted_attempts t
              WHERE t.owner_id=a.owner_id AND t.attempt_id=a.attempt_id)
          AND (o.observation IS NULL OR o.observation->>'state' NOT IN ('filled','cancelled','rejected'))
        ORDER BY CASE WHEN CAST(:after AS uuid) IS NULL OR a.attempt_id>CAST(:after AS uuid) THEN 0 ELSE 1 END,a.attempt_id
        LIMIT 1""",u=owner,d=session_day,after=after).mappings().first()
    return None if row is None else dict(row)


def _confirmed_review_state(c,owner,run_id,settings):
    """Single immutable-revision gate shared by every confirmed exit review."""
    from hashlib import sha256
    _live_run(c,owner,run_id)
    revision=q(c,"""SELECT strategy_revision FROM gb_private.strategy_runs
        WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id).scalar()
    digests={sha256(json.dumps(settings,ensure_ascii=ascii_only,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode()).hexdigest() for ascii_only in (True,False)}
    if revision not in digests:raise ValueError("strategy revision mismatch")
    return read_live_run_state(c,owner,run_id)


def _confirmed_observations_at(c,owner,run_id,now):
    """Latest confirmed broker observations must exist and precede review."""
    from datetime import datetime
    observations=q(c,"""SELECT o.observation->>'observed_at'
        FROM gb_private.broker_run_attempts a JOIN LATERAL (
          SELECT observation FROM gb_private.broker_order_observations
          WHERE owner_id=a.owner_id AND binding_id=a.attempt_id
          ORDER BY version DESC LIMIT 1
        ) o ON true WHERE a.owner_id=:u AND a.run_id=:r""",u=owner,r=run_id).scalars().all()
    return bool(observations) and all(datetime.fromisoformat(x)<=now for x in observations)


def _normalized_review_settings(engine,settings):
    """Normalize under the existing engine lock; restore the prior timeframe."""
    with engine.RUN_LOCK:
        previous=engine.BASE_TF
        try:
            engine.BASE_TF=1
            st=engine.norm_settings(settings)
        finally:engine.BASE_TF=previous
    return st,[x for x in st["cases"] if x["on"]]


def pinned_static_case_order(state, settings, *, observation_case_index=None):
    """Resolve immutable initial model indices back to the saved spec order.

    The shared basket engine stably sorts BUY legs before SELL legs at entry.
    Do not join duplicate side/option pairs by guess. Generated hedges and
    post-roll/re-entry lineages are handled by their existing scoped paths.
    """
    scope=state.get("confirmed_case_scope")
    if scope is None:
        return None  # legacy single-case observation review remains separate
    if (not isinstance(scope,dict) or set(scope)!={"case_index","initial_legs"}
            or type(scope["case_index"]) is not int):
        raise ValueError("invalid case scope")
    cases=settings["cases"]
    index=scope["case_index"]
    grouped=(observation_case_index is not None and state.get("multicase_observation_only") is True
             and state.get("multicase_case_index")==observation_case_index==index)
    if (not 0<=index<len(cases) or cases[index]["on"] is not True
            or (observation_case_index is not None and not grouped)
            or (not grouped and sum(cs["on"] is True for cs in cases)!=1)):
        raise ValueError("case scope does not match immutable revision")
    specs=cases[index]["legs"]
    actual={l["leg_id"]:l for l in state["legs"]}
    pins=scope["initial_legs"]
    if (not isinstance(pins,list) or not 1<=len(pins)<=24 or len(pins)!=len(specs)
            or len(actual)!=len(state["legs"])
            or len(actual)!=len(pins)):
        raise ValueError("incomplete initial case binding")
    by_index={}
    for pin in pins:
        if not isinstance(pin,dict) or set(pin)!={"leg_id","model_index"}:
            raise ValueError("invalid case leg projection")
        lid=pin["leg_id"]
        model_index=pin["model_index"]
        if len(specs)==1:
            if model_index is not None:raise ValueError("single-leg scope mismatch")
            model_index=0
        if (type(model_index) is not int or not 0<=model_index<len(specs)
                or model_index in by_index or lid not in actual or lid in by_index.values()):
            raise ValueError("invalid case leg index")
        by_index[model_index]=lid
    # This is the exact stable ordering in _sell_day_setup: buys first,
    # preserving the original relative order within each side.
    model_order=sorted(range(len(specs)),key=lambda i:specs[i]["action"]!="BUY")
    ordered=[None]*len(specs)
    for model_index,saved_index in enumerate(model_order):
        lid=by_index[model_index]
        spec=specs[saved_index]
        leg=actual[lid]
        if (leg["entry_side"]!=spec["action"].lower()
                or leg["contract_identity"]["option_type"]!=spec["opt"]):
            raise ValueError("case leg does not match saved spec")
        ordered[saved_index]=lid
    return ordered


def _observed_static_case_context(run,state,owner,run_id,engine,st,index):
    """Scope actual fills to exactly one pinned case of a stopped ledger.

    The caller has already verified the hash of the complete saved revision;
    do not filter, rehash, or infer the case from matching contract symbols.
    """
    snapshot=run["snapshot"]
    if (snapshot.get(MULTICASE_OBSERVATION_FLAG) is not True
            or state.get("multicase_observation_only") is not True
            or state.get("checkpoint_status")!="interrupted" or state.get("stop_requested") is not True):
        raise Denied("multicase_observation_required")
    pins=_multicase_pins(snapshot,owner,run_id,run["execution_account_id"],run["strategy_id"],run["strategy_revision"])
    group=next((g for g in snapshot.get(MULTICASE_OBSERVATION_GROUPS,[]) if g["case_index"]==index),None)
    if group is None or type(index) is not int or not 0<=index<len(st["cases"]) or st["cases"][index]["on"] is not True:
        raise ValueError("multicase observation case scope conflict")
    cs=st["cases"][index]
    if st["general"]["size_mode"]!="fixed":raise Denied("fixed_size_required")
    if any(x.get("on",True) for x in cs["exit"]):raise Denied("condition_exit_evidence_required")
    if len(cs["legs"])>1:
        cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,cs))
        rules=cfg["rules"]
        if rules["auto_hedge"] or rules["adjust"] or rules["reentry_max"]:
            raise Denied("dynamic_case_review_unavailable")
    expected=set(group["legs"])
    actual=[l for l in state["legs"] if l["leg_id"] in expected]
    if {l["leg_id"] for l in actual}!=expected:raise Denied("multicase_leg_evidence_incomplete")
    for l in actual:
        pin=pins[l["leg_id"]]
        if (l["entry_side"]!=pin["side"] or l["entry_quantity"]>pin["quantity"]
                or any(l["contract_identity"].get(k)!=v for k,v in pin["contract"].items()
                       if k!="data_provider")):
            raise ValueError("multicase observation attempt binding mismatch")
    scoped=dict(state,legs=actual,markers=[m for m in state["markers"] if m["leg_id"] in expected],
        pending_bindings=[bid for l in actual for bid in l["pending_bindings"]],
        confirmed_case_scope=dict(case_index=index,initial_legs=[
            dict(leg_id=lid,model_index=(identity[7] if len(identity)==8 else None))
            for lid,pin in group["legs"].items() for identity in [json.loads(pin["trade_key"])]]),
        multicase_case_index=index)
    order=pinned_static_case_order(scoped,st,observation_case_index=index)
    return scoped,st,cs,index,order


def review_multicase_observation_exits(c,owner,run_id,*,engine,settings,samples,now,expected_state=None):
    """Read-only static per-case exit review of real retained observations.

    Scope every case to the immutable complete strategy hash and exact leg
    pins, then reuse the existing confirmed-fill evaluators. Results contain
    no proposed order terms, no quantities/prices to submit, no dispatch
    candidates. Dynamic roll/re-entry/hedge and conditional exit evaluation
    remain explicitly unavailable in this limited observation path.
    """
    from datetime import datetime,date
    from math import isfinite
    from groww_paper_candles import IST
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid observation review time")
    state=_confirmed_review_state(c,owner,run_id,settings)
    if expected_state is not None and state!=expected_state:
        raise ValueError("observed case scope changed")
    run=_live_run(c,owner,run_id)
    if (run["snapshot"].get(MULTICASE_OBSERVATION_FLAG) is not True
            or state.get("multicase_observation_only") is not True
            or state.get("checkpoint_status")!="interrupted" or state.get("stop_requested") is not True):
        raise Denied("multicase_observation_required")
    _multicase_pins(run["snapshot"],owner,run_id,run["execution_account_id"],run["strategy_id"],run["strategy_revision"])
    base=dict(source="confirmed_multicase_observation_review",run_id=str(run_id),account_id=state["account_id"],
              session_day=state["session_day"],reviewed_at=now.isoformat(),execution_eligible=False,
              live_orders_enabled=False,candidates=[],multicase_observation_only=True,
              strategy_revision=run["strategy_revision"])
    local=now.astimezone(IST)
    if local.date().isoformat()!=state["session_day"]:return dict(base,state="session_changed",case_reviews=[])
    if not isinstance(samples,dict):raise ValueError("invalid observed samples")
    st,_=_normalized_review_settings(engine,settings)
    from .multicase_review_journal import case_projection_digest,completed_market_digest,_groups
    projections=_groups(state)
    pins=run["snapshot"].get(MULTICASE_OBSERVATION_GROUPS,[])
    if list(projections)!=[g["case_index"] for g in pins]:raise ValueError("observed case projection mismatch")
    results=[]
    for group in pins:
        index=group["case_index"]
        identity=dict(case_index=index,strategy_id=group["strategy_id"],strategy_revision=group["strategy_revision"],
                      case_evidence_sha256=case_projection_digest(projections[index],state),market_evidence_sha256=None,
                      execution_eligible=False,live_orders_enabled=False,candidates=[])
        try:ctx=_observed_static_case_context(run,state,owner,run_id,engine,st,index)
        except Denied as exc:
            results.append(dict(identity,state=str(exc)));continue
        scoped,_,case,_,order=ctx
        if scoped["pending_bindings"]:
            results.append(dict(identity,state="pending_reconciliation"));continue
        if scoped.get("basket_abort_requested"):
            results.append(dict(identity,state="basket_recovery_required"));continue
        if not any(l["remaining_quantity"] for l in scoped["legs"]):
            results.append(dict(identity,state="flat"));continue
        entries=[datetime.fromisoformat(m["timestamp"]).astimezone(IST)
                 for m in scoped["markers"] if m["kind"]=="entry"]
        if not entries:
            results.append(dict(identity,state="entry_time_unavailable"));continue
        last=max(entries)
        day=(local.date()-date(1970,1,1)).days*1440
        first=day+last.hour*60+last.minute+1;cutoff=day+min(local.hour*60+local.minute,930)
        if last.date()!=local.date() or last>=local or first>=cutoff:
            results.append(dict(identity,state="awaiting_completed_post_fill_bar"));continue
        by_leg={l["leg_id"]:l for l in scoped["legs"]}
        selected=[by_leg[lid] for lid in order]
        leg_samples={};bad=False
        for leg in selected:
            contract=leg["contract_identity"];key=(contract["exchange"],contract["groww_symbol"])
            rows=samples.get(key)
            if (not isinstance(rows,(list,tuple)) or len(rows)>375
                    or any(not isinstance(row,(list,tuple)) or len(row) not in (5,6) or type(row[0]) is not int for row in rows)):
                bad=True;break
            window=[tuple(row[:5]) for row in rows if first<=row[0]<cutoff]
            if ([r[0] for r in window]!=list(range(first,cutoff))
                    or any(any(type(v) not in (float,int) or not isfinite(v) or v<=0 for v in r[1:])
                           or not r[3]<=min(r[1],r[4])<=max(r[1],r[4])<=r[2] for r in window)):
                bad=True;break
            leg_samples[key]=window
        if bad:
            results.append(dict(identity,state="incomplete_post_fill_bars" if len(selected)==1 else "incomplete_basket_marks"));continue
        identity["market_evidence_sha256"]=completed_market_digest(leg_samples)
        if len(selected)==1:
            contract=selected[0]["contract_identity"];key=(contract["exchange"],contract["groww_symbol"])
            outcome=_review_confirmed_single_leg_exit(c,owner,run_id,UUID(order[0]),engine=engine,
                settings=settings,contract=contract,bars=leg_samples[key],now=now,_observation_context=ctx)
        else:
            marks=[(first+i,{key:window[i][4] for key,window in leg_samples.items()})
                   for i in range(cutoff-first)]
            outcome=_review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,
                leg_ids=[UUID(lid) for lid in order],bars=marks,leg_samples=leg_samples,now=now,_observation_context=ctx)
        # Explicit read-only state name and only the reason/completed minute;
        # never propagate evaluator order candidates, price or quantity.
        if outcome["state"] in ("exit_signal_review","basket_exit_signal_review"):
            results.append(dict(identity,state="observed_case_exit_signal",reason=outcome["reason"],
                                trigger_minute=outcome["trigger_minute"]))
        elif outcome["state"] in ("basket_adjustment_signal_review","basket_reentry_signal_review"):
            results.append(dict(identity,state="dynamic_case_review_unavailable"))
        else:results.append(dict(identity,state=outcome["state"]))
    return dict(base,state="multicase_observation_review",case_reviews=results)


def review_confirmed_single_leg_exit(c,owner,run_id,leg_id,*,engine,settings,contract,bars,now,exit_signal_minutes=None):
    """Trusted normal single-case exit review; never a broker execution permit."""
    return _review_confirmed_single_leg_exit(c,owner,run_id,leg_id,engine=engine,settings=settings,
                contract=contract,bars=bars,now=now,exit_signal_minutes=exit_signal_minutes)


def _review_confirmed_single_leg_exit(c,owner,run_id,leg_id,*,engine,settings,contract,bars,now,
                                     exit_signal_minutes=None,_observation_context=None):
    """Trusted host review using the existing Builder single-leg evaluator.

    Input candles and signal minutes must come from the exact verified data
    route, not an HTTP body. No price, fill, order or broker mutation is
    generated. Review only the first unfulfilled trigger for an actual
    completed entry. Multi-target reductions require explicit target attribution.
    """
    from datetime import datetime,date
    from math import isfinite
    from groww_paper_candles import IST
    if not isinstance(leg_id,UUID) or not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid confirmed leg review scope")
    state=_confirmed_review_state(c,owner,run_id,settings) if _observation_context is None else _observation_context[0]
    leg=next((l for l in state["legs"] if l["leg_id"]==str(leg_id)),None)
    if leg is None:raise Denied("not_found")
    if contract!=leg["contract_identity"]:raise ValueError("review contract mismatch")
    base=dict(source="confirmed_fill_exit_review",run_id=str(run_id),leg_id=str(leg_id),
              account_id=state["account_id"],execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason,quantity=0)
    if state["pending_bindings"]:return blocked("pending_reconciliation")
    if leg["remaining_quantity"]==0:return blocked("flat")
    lot=contract["lot_size"];qty=leg["remaining_quantity"]
    if qty%lot or leg["entry_quantity"]%lot:return blocked("non_whole_lot_position")
    local=now.astimezone(IST)
    if local.date().isoformat()!=state["session_day"]:return blocked("session_changed")
    if not _confirmed_observations_at(c,owner,run_id,now):
        return blocked("broker_evidence_after_review")
    markers=[m for m in state["markers"] if m["leg_id"]==str(leg_id) and m["kind"]=="entry"]
    if not markers:raise ValueError("confirmed entry marker missing")
    last=max(datetime.fromisoformat(m["timestamp"]) for m in markers).astimezone(IST)
    if last>=local or last.date()!=local.date():return blocked("entry_time_unavailable")
    day=(local.date()-date(1970,1,1)).days*1440
    first=day+last.hour*60+last.minute+1
    cutoff=day+min(local.hour*60+local.minute,930)
    if first>=cutoff:return blocked("awaiting_completed_post_fill_bar")
    if (not isinstance(bars,list) or len(bars)>375 or len(bars)!=cutoff-first
            or not all(isinstance(row,(tuple,list)) and len(row)==5 for row in bars)):
        return blocked("incomplete_post_fill_bars")
    for i,row in enumerate(bars):
        if (type(row[0]) is not int or row[0]!=first+i
                or any(type(x) not in (int,float) or not isfinite(x) or x<=0 for x in row[1:])
                or row[2]<max(row[1],row[4]) or row[3]>min(row[1],row[4])):
            return blocked("invalid_post_fill_bars")
    if exit_signal_minutes is not None and (not isinstance(exit_signal_minutes,(list,tuple,set)) or
            any(type(x) is not int or not first<=x<cutoff for x in exit_signal_minutes)):
        raise ValueError("invalid completed exit signal minutes")
    # Use the original single-leg settings; never reinterpret a basket's
    # combined MTM/roll decisions as independent leg orders.
    if _observation_context is None:
        st,cases=_normalized_review_settings(engine,settings);observation_case_index=None
    else:
        _,st,case,observation_case_index,_=_observation_context;cases=[case]
    if len(cases)!=1 or len(cases[0]["legs"])!=1:
        return blocked("single_leg_strategy_required")
    cs=cases[0];G=st["general"]
    if state.get("confirmed_case_scope") is not None:
        try:order=pinned_static_case_order(state,st,observation_case_index=observation_case_index)
        except (ValueError,TypeError,KeyError,IndexError):return blocked("case_leg_mapping_unavailable")
        if order!=[str(leg_id)]:return blocked("case_leg_mapping_unavailable")
    target_progress=leg["target_progress"]
    target_evidence=None
    if target_progress:
        allocations={tag:p["planned_quantity"] for tag,p in target_progress.items()}
        attempts={a["binding_id"]:a["target_tag"] for a in leg["exit_attempts"]}
        fills=[]
        for m in state["markers"]:
            if m["leg_id"]!=str(leg_id) or m["kind"]!="exit":continue
            tag=attempts.get(m["binding_id"])
            if tag is None:return blocked("confirmed_exit_target_attribution_required")
            stamp=datetime.fromisoformat(m["timestamp"]).astimezone(IST)
            minute=day+stamp.hour*60+stamp.minute
            if stamp.date()!=local.date() or minute<first:
                return blocked("confirmed_target_timeline_conflict")
            if minute>=cutoff-1:return blocked("awaiting_completed_post_target_bar")
            fills.append((minute,tag,m["quantity"]))
        if sum(x[2] for x in fills)!=leg["closed_quantity"]:
            return blocked("confirmed_exit_target_attribution_required")
        target_evidence=dict(allocations=allocations,fills=fills)
    elif leg["closed_quantity"] and cs["tg"]["on"]:
        return blocked("confirmed_exit_target_attribution_required")
    if cs["action"].lower()!=leg["entry_side"] or cs["opt"]!=contract["option_type"]:
        raise ValueError("strategy leg identity mismatch")
    # None means no verified signal evidence; an explicit empty set is a
    # trusted evaluator assertion that no condition exit occurred.
    if any(x.get("on") for x in cs["exit"]) and exit_signal_minutes is None:
        return blocked("condition_exit_evidence_required")
    premium=Decimal(leg["average_entry_price"])
    if not premium.is_finite() or premium<=0:raise ValueError("invalid confirmed average")
    ct=tuple(engine.np.array(col,dtype="int64" if i==0 else "float64")
             for i,col in enumerate(zip(*bars)))
    kwargs=dict(confirmed_entry=(float(premium),leg["entry_quantity"]))
    if target_evidence is not None:kwargs["confirmed_targets"]=target_evidence
    review=engine.evaluate_leg_trade(cs,set(exit_signal_minutes or ()),ct,0,first-1,day+1440,lot,G,{},cutoff,
                                    engine.hm(G["sqoff"]),0,bool(G["sl_first"]),**kwargs)
    if review["state"]=="exit_signal_review":
        from .order_intents import validate_confirmed_exit
        if leg["closed_quantity"] and target_evidence is None:
            # A whole-position exit persists for the confirmed residual.
            review["quantity"]=qty
        review["side"]="sell" if leg["entry_side"]=="buy" else "buy"
        validate_confirmed_exit(leg["entry_side"],qty,review["side"],review["quantity"])
        # This may be an older unmet trigger, never a marketable price/order.
        review["historical_trigger"]=review["trigger_minute"]<cutoff-1
    return dict(base,**review)


def confirmed_delta_inputs(engine,leg_specs,spot_samples,day,cutoff,session_date):
    """Shared first/subsequent roll inputs from exact confirmed contracts.

    The canonical Builder normalizes delta by the original near-expiry lot
    and multiplier. Require a common near-expiry lot, complete spot session,
    and valid exact contract metadata; never substitute a different lot.
    """
    from datetime import date
    from math import isfinite
    closes={};extras={}
    try:
        if not isinstance(spot_samples,(list,tuple)) or len(spot_samples)!=cutoff-(day+555):
            raise ValueError("incomplete spot history")
        for index,row in enumerate(spot_samples):
            if (not isinstance(row,(tuple,list)) or len(row)!=6
                    or type(row[0]) is not int or row[0]!=day+555+index
                    or any(type(v) not in (int,float) or not isfinite(v) or v<=0 for v in row[1:5])
                    or not row[3]<=min(row[1],row[4])<=max(row[1],row[4])<=row[2]):
                raise ValueError("invalid spot history")
            closes[row[0]]=float(row[4])
        expiries=set();lots=set()
        for leg,spec in leg_specs:
            contract=leg["contract_identity"]
            expiry=date.fromisoformat(contract["expiry"])
            strike=float(contract["strike"]);lot=contract["lot_size"]
            if (spec["exp"]!=0 or expiry<session_date or not isfinite(strike)
                    or strike<=0 or type(lot) is not int or lot<1
                    or leg["entry_side"] not in ("buy","sell")):
                raise ValueError("unverified delta base lot")
            expiries.add(expiry);lots.add(lot)
            extras[leg["leg_id"]]=dict(ex=engine.day_int(expiry.isoformat()),strike=strike,
                                      side=1 if leg["entry_side"]=="buy" else -1)
        if len(expiries)!=1 or len(lots)!=1 or len(extras)!=len(leg_specs):
            raise ValueError("mixed or ambiguous delta base lot")
        return closes,extras,next(iter(lots))
    except (KeyError,TypeError,ValueError,OverflowError):
        return {},{},None


def review_confirmed_basket_exit(c,owner,run_id,*,engine,settings,leg_ids,bars,now,spot_samples=None,leg_samples=None,_risk_only=False):
    """Trusted normal single-case basket exit review; no order submission."""
    return _review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,leg_ids=leg_ids,
        bars=bars,now=now,spot_samples=spot_samples,leg_samples=leg_samples,_risk_only=_risk_only)


def _review_confirmed_basket_exit(c,owner,run_id,*,engine,settings,leg_ids,bars,now,spot_samples=None,
                                  leg_samples=None,_risk_only=False,_observation_context=None):
    """Read-only whole-basket risk review, not a broker execution instruction.

    Trusted host supplies exact case-leg mapping and complete, route-verified
    contract close samples. Fixed-size baskets without competing leg-level
    or adjustment exits support verified whole-basket spot conditions.
    Signal minutes are derived here, never accepted from a caller. No fill is inferred.
    """
    from datetime import datetime,date
    from math import isfinite
    from decimal import InvalidOperation
    from groww_paper_candles import IST
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid basket review time")
    state=_confirmed_review_state(c,owner,run_id,settings) if _observation_context is None else _observation_context[0]
    base=dict(source="confirmed_basket_exit_review",run_id=str(run_id),
              account_id=state["account_id"],execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason,legs=[])
    if state.get("basket_abort_requested"):return blocked("basket_recovery_required")
    mixed=bool(state.get("basket_mixed_roll_enabled"))
    if state.get("first_roll_recorded") and not mixed:
        from .basket_close_coordination import review_post_roll_exit
        return review_post_roll_exit(c,owner,run_id,engine=engine,settings=settings,bars=bars,now=now,spot_samples=spot_samples,_risk_only=_risk_only)
    if state["pending_bindings"]:return blocked("pending_reconciliation")
    if not state["legs"] or (not any(l["remaining_quantity"] for l in state["legs"])
            and not state.get("basket_reentry_enabled")):
        return blocked("flat")
    local=now.astimezone(IST)
    if local.date().isoformat()!=state["session_day"]:return blocked("session_changed")
    if _observation_context is None:
        st,cases=_normalized_review_settings(engine,settings);observation_case_index=None
    else:
        _,st,case,observation_case_index,_=_observation_context;cases=[case]
    if len(cases)!=1 or len(cases[0]["legs"])<2:
        return blocked("one_basket_case_required")
    cs=cases[0]
    cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,cs))
    R=cfg["rules"]; X=cfg["exit"]
    per_leg=any(l["sl"] or l["tp"] or l["be"] or l["trail"] or l["tg"].get("on") for l in cfg["legs"])
    reentry=bool(R["reentry_max"])
    if (cfg["size"]["mode"]!="fixed" or (per_leg or reentry) and R["adjust"] and not mixed
            or mixed and not (R["adjust"] and (per_leg or reentry))):
        return blocked("competing_basket_rules_require_replay")
    actual={l["leg_id"]:l for l in state["legs"]}
    mult=engine.basket_size_multiplier(cfg)
    specs=cfg["legs"];reentries=[];original=set(actual)
    if reentry or mixed:
        from .basket_close_coordination import confirmed_reentry_lineage
        if mixed and state.get("first_roll_recorded"):
            plan=_live_run(c,owner,run_id)["snapshot"].get("_first_basket_roll")
            if not plan or plan["replacement_leg_id"] not in actual:
                return blocked("roll_completion_required")
        try:
            original,by_id,reentries=confirmed_reentry_lineage(c,owner,run_id,engine,cfg,actual,now,state=state)
        except (KeyError,TypeError,ValueError,InvalidOperation):
            return blocked("basket_generation_lineage_unavailable" if mixed else "basket_reentry_lineage_unavailable")
        if not isinstance(leg_ids,list) or {str(x) for x in leg_ids} not in (original,set(actual)):
            return blocked("basket_reentry_mapping_unavailable")
        leg_ids=[UUID(lid) for lid in by_id]
        specs=[by_id[str(lid)] for lid in leg_ids]
    if R["auto_hedge"] and not (reentry or mixed):
        from .strategy_model_orders import confirmed_auto_hedge_specs
        plan=_live_run(c,owner,run_id)["snapshot"].get("_initial_basket_plan") or {}
        try:
            if set(actual)!={d["candidate_id"] for d in plan.get("auto_hedge_candidates",[])}:
                return blocked("auto_hedge_completion_required")
            by_id=confirmed_auto_hedge_specs(engine,cfg,plan,actual)
            if not isinstance(leg_ids,list) or {str(x) for x in leg_ids}!=set(by_id):
                return blocked("auto_hedge_mapping_unavailable")
            specs=[by_id[str(lid)] for lid in leg_ids]
        except (KeyError,TypeError,ValueError,InvalidOperation,ZeroDivisionError):
            return blocked("auto_hedge_checkpoint_unavailable")
    if state.get("confirmed_case_scope") is not None and not (reentry or mixed or R["auto_hedge"]):
        try:order=pinned_static_case_order(state,st,observation_case_index=observation_case_index)
        except (ValueError,TypeError,KeyError,IndexError):return blocked("case_leg_mapping_unavailable")
        if not isinstance(leg_ids,list) or [str(x) for x in leg_ids]!=order:
            return blocked("case_leg_mapping_unavailable")
    if (not isinstance(leg_ids,list) or len(leg_ids)!=len(specs)
            or len(leg_ids)!=len(state["legs"]) or not all(isinstance(x,UUID) for x in leg_ids)
            or len(set(leg_ids))!=len(leg_ids)):
        raise ValueError("invalid basket leg mapping")
    if set(actual)!={str(x) for x in leg_ids}:raise ValueError("basket leg scope mismatch")
    keys=set();selected=[]
    for lid,spec in zip(leg_ids,specs):
        leg=actual[str(lid)];contract=leg["contract_identity"]
        qty=leg["remaining_quantity"]
        if (qty<0 or qty%contract["lot_size"] or leg["entry_quantity"]-qty!=leg["closed_quantity"]
                or (str(lid) in original and leg["entry_quantity"]!=spec["lots"]*mult*contract["lot_size"])
                or leg["entry_side"]!=spec["act"].lower() or contract["option_type"]!=spec["opt"]):
            return blocked("confirmed_basket_allocation_mismatch")
        key=(contract["exchange"],contract["groww_symbol"])
        cost=Decimal(leg["remaining_cost"])
        if not cost.is_finite() or cost<0 or (qty>0 and cost==0):raise ValueError("invalid confirmed basket cost")
        keys.add(key);selected.append((leg,key,cost))
    day=(local.date()-date(1970,1,1)).days*1440
    entry_minutes=set();entry_legs=set();exit_minutes=[];entry_cost={};entry_units={};exit_units={}
    for m in state["markers"]:
        stamp=datetime.fromisoformat(m["timestamp"]).astimezone(IST)
        if stamp.date()!=local.date() or stamp>=local or m["leg_id"] not in actual:
            return blocked("basket_fill_timeline_conflict")
        minute=day+stamp.hour*60+stamp.minute
        lid=m["leg_id"]
        if m["kind"]=="entry":
            if lid in original:entry_minutes.add(minute)
            entry_legs.add(lid)
            entry_units[lid]=entry_units.get(lid,0)+m["quantity"]
            with localcontext() as ctx:
                ctx.prec=40
                entry_cost[lid]=entry_cost.get(lid,Decimal(0))+Decimal(m["premium"])*m["quantity"]
        elif m["kind"]=="exit":
            exit_minutes.append(minute)
            exit_units[lid]=exit_units.get(lid,0)+m["quantity"]
        else:return blocked("basket_fill_timeline_conflict")
    if entry_legs!=set(actual) or len(entry_minutes)!=1:
        return blocked("staggered_basket_entry_requires_replay")
    entry=next(iter(entry_minutes));first=entry+1
    for leg,_,_ in selected:
        lid=leg["leg_id"]
        if (entry_units.get(lid)!=leg["entry_quantity"]
                or exit_units.get(lid,0)!=leg["closed_quantity"]):
            return blocked("basket_fill_timeline_conflict")
    first_exit=min(exit_minutes) if exit_minutes else None
    # First roll only. Once exposure has changed the original-entry replay
    # cannot establish the adjustment counter, replacement or new basis.
    adjustment=bool(not mixed and not _risk_only and R["adjust"] and int(R["adj_max"])>0)
    if adjustment:
        if exit_minutes and not (any(X[k] for k in ("basket_sl","basket_tp","lock_at","lock_to","trail_step","trail_lock"))
                or any(x.get("on",True) for x in cs["exit"])):
            return blocked("adjustment_fill_replay_required")
        core=[(l,s) for (l,_,_),s in zip(selected,specs)
              if s["act"]=="SELL" and s["role"]=="core"]
        if sorted(s["opt"] for _,s in core)!=["CE","PE"]:
            return blocked("adjustment_core_mapping_unavailable")
    cutoff=day+min(local.hour*60+local.minute,930)
    if first>=cutoff:return blocked("awaiting_completed_post_fill_bar")
    if exit_minutes and max(exit_minutes)>=cutoff-1:
        return blocked("awaiting_completed_post_exit_bar")
    if not _confirmed_observations_at(c,owner,run_id,now):
        return blocked("broker_evidence_after_review")
    signal_minutes=set()
    conditional=any(x.get("on",True) for x in cs["exit"])
    if conditional:
        if st["general"]["chart"]!="spot":
            return blocked("basket_premium_condition_mapping_unavailable")
        from .confirmed_run_review import completed_condition_minutes
        error,signal_minutes=completed_condition_minutes(engine,st,cs,spot_samples,day,first,cutoff)
        if error:return blocked(error)
    provenance="completed_session_bars" if conditional else "not_required"
    if not isinstance(bars,list) or len(bars)>375 or len(bars)!=cutoff-first:
        return blocked("incomplete_basket_marks")
    limits=[X[k]*mult for k in ("basket_sl","basket_tp","lock_at","lock_to","trail_step","trail_lock")]
    if not all(isfinite(x) and x>=0 for x in limits):raise ValueError("invalid basket risk thresholds")
    # Validate every sample before returning even an earlier historical trigger.
    gross_series=[]
    for i,row in enumerate(bars):
        if (not isinstance(row,(list,tuple)) or len(row)!=2 or type(row[0]) is not int
                or row[0]!=first+i or not isinstance(row[1],dict) or set(row[1])!=keys):
            return blocked("incomplete_basket_marks")
        prices={}
        for key,value in row[1].items():
            if type(value) not in (int,float,str,Decimal):return blocked("invalid_basket_mark")
            try:price=Decimal(str(value))
            except InvalidOperation:return blocked("invalid_basket_mark")
            if not price.is_finite() or price<=0 or price>Decimal("100000000000000"):
                return blocked("invalid_basket_mark")
            prices[key]=price
        with localcontext() as ctx:
            ctx.prec=40
            gross=sum(((prices[key]*l["entry_quantity"]-entry_cost[l["leg_id"]])*(1 if l["entry_side"]=="buy" else -1)
                       for l,key,cost in selected),Decimal(0))
        if not isfinite(float(gross)):return blocked("invalid_basket_mark")
        gross_series.append((row[0],gross,prices))
    square=day+engine.hm(X["time"])
    time_stop=int(float(cs.get("time_stop",0) or 0))
    if time_stop>0:square=min(square,entry+time_stop)
    if per_leg or reentry or mixed:
        from .basket_close_coordination import review_static_basket_leg_exits
        return review_static_basket_leg_exits(engine,cfg,selected,specs,state,leg_samples,
            gross_series,first,cutoff,square,signal_minutes,base,provenance,local,
            reentries=reentries,original=original,mixed=mixed,spot_samples=spot_samples,risk_only=_risk_only)
    delta_required=adjustment and R["adj_delta"]>0
    spot_closes={};delta_legs={};delta_lot=None
    if delta_required:
        spot_closes,delta_legs,delta_lot=confirmed_delta_inputs(engine,
            [(l,s) for (l,_,_),s in zip(selected,specs)],
            spot_samples,day,cutoff,local.date())
    peak=None
    from .order_intents import validate_confirmed_exit
    for minute,gross,prices in gross_series:
        if first_exit is not None and minute>=first_exit:
            return blocked("basket_reduction_before_verified_trigger")
        peak=gross if peak is None else max(peak,gross)
        reason=engine.basket_mtm_exit_reason(float(gross),float(peak),*limits)
        if reason is None and minute>=square:reason="Square-off"
        reason=engine.basket_signal_exit_reason(reason,minute,entry,signal_minutes)
        if reason is not None:
            candidates=[]
            for leg,_,_ in sorted(selected,key=lambda x:x[0]["entry_side"]!="sell"):
                qty=leg["remaining_quantity"];side="buy" if leg["entry_side"]=="sell" else "sell"
                if not qty:continue
                validate_confirmed_exit(leg["entry_side"],qty,side,qty)
                candidates.append(dict(leg_id=leg["leg_id"],contract=leg["contract_identity"],side=side,quantity=qty))
            return dict(base,state="basket_exit_signal_review",reason=reason,trigger_minute=minute,
                        historical_trigger=minute<cutoff-1,gross=str(gross),peak_gross=str(peak),
                        residual_review=bool(exit_minutes),condition_evidence=provenance,legs=candidates)
        if adjustment and minute<square and (not cfg["entry"].get("end_time")
                or minute<day+engine.entry_window_minute(cfg["entry"]["end_time"])):
            legs=[dict(act=s["act"],role=s["role"],opt=s["opt"],
                       last=float(prices[key]),leg_id=l["leg_id"],qty=l["remaining_quantity"])
                  for (l,key,_),s in zip(selected,specs)]
            if delta_required:
                if delta_lot is None:return blocked("adjustment_delta_evidence_required")
                for leg in legs:leg.update(delta_legs[leg["leg_id"]])
            try:
                signal=engine.basket_adjustment_trigger(legs,R,delta_lot or 1,mult,minute,
                    lambda:spot_closes.get(minute),require_delta=delta_required)
            except (ValueError,OverflowError,ZeroDivisionError):
                return blocked("adjustment_delta_evidence_required")
            if signal is not None:
                if exit_minutes:return blocked("adjustment_fill_replay_required")
                winner,target,trigger=signal
                leg=actual[winner["leg_id"]]
                # Read-only roll decision. Never use target as an execution price.
                return dict(base,state="basket_adjustment_signal_review",
                    reason="Adjust (roll)",trigger_minute=trigger,historical_trigger=trigger<cutoff-1,
                    adjustment_leg_id=leg["leg_id"],adjustment_target_premium=target,
                    adjustment_quantity=leg["remaining_quantity"],gross=str(gross),
                    peak_gross=str(peak),condition_evidence=provenance,legs=[])
    return dict(base,state="awaiting_basket_exit_signal",gross=str(gross_series[-1][1]),peak_gross=str(peak),condition_evidence=provenance,legs=[])


def live_account_risk_scope(c,owner,account,run_id,session_day,*,ignore_attempt=None):
    """Account-wide evidence and policy under the same owner journal lock.
    An ignored attempt must be the single just-reserved unobserved candidate.
    Its reservation does not change the previously approved account basis.
    """
    from hashlib import sha256
    from .execution_safety import describe,live_policy
    run=_live_run(c,owner,run_id)
    if run["execution_account_id"]!=account or run["snapshot"]["session_day"]!=session_day:
        raise Denied("execution_account_changed")
    policy=q(c,"""SELECT max_quantity,max_gross,emergency_latched,max_account_gross,max_daily_loss,
        daily_cost_reserve,max_spread_bps FROM gb_private.execution_safety
        WHERE owner_id=:u AND account_id=:a FOR SHARE""",u=owner,a=account).mappings().first()
    policy={**describe(policy),**live_policy(policy)}
    provider=run["route_binding"].get("providers",{}).get("execution_account_id")
    retirement_column="t.retired_at" if provider=="kotak" else "NULL::timestamptz"
    retirement_join=("LEFT JOIN gb_private.broker_unsubmitted_attempts t ON t.owner_id=a.owner_id AND t.attempt_id=a.attempt_id" if provider=="kotak" else "")
    rows=q(c,f"""SELECT a.attempt_id,a.run_id,a.event_index,a.terms AS original,a.contract AS canonical_contract,b.terms,o.observation,
        d.claim_id AS dispatch_claim,do_.outcome AS dispatch_outcome,{retirement_column} AS local_retired_at
        FROM gb_private.broker_run_attempts a
        LEFT JOIN gb_private.broker_dispatch_claims d ON d.owner_id=a.owner_id AND d.attempt_id=a.attempt_id
        LEFT JOIN gb_private.broker_dispatch_outcomes do_ ON do_.owner_id=a.owner_id AND do_.attempt_id=a.attempt_id
        {retirement_join}
        LEFT JOIN gb_private.broker_order_bindings b ON b.owner_id=a.owner_id AND b.binding_id=a.attempt_id
        LEFT JOIN LATERAL (SELECT observation FROM gb_private.broker_order_observations
          WHERE owner_id=a.owner_id AND binding_id=a.attempt_id ORDER BY version DESC LIMIT 1) o ON true
        WHERE a.owner_id=:u AND a.account_id=:a AND a.session_day=CAST(:d AS date)
        ORDER BY a.attempt_id LIMIT 513""",u=owner,a=account,d=session_day).mappings().all()
    if len(rows)>512:raise Denied("account_risk_capacity")
    positions={}
    observations=[];ignored=False
    for row in rows:
        if row["local_retired_at"] is not None:
            if (provider!="kotak" or row["event_index"]!=0 or row["attempt_id"]==ignore_attempt
                    or row["dispatch_claim"] is not None or row["dispatch_outcome"] is not None
                    or row["terms"] is not None or row["observation"] is not None):
                raise Denied("retired_entry_evidence_conflict")
            continue
        if row["attempt_id"]==ignore_attempt:
            if row["run_id"]!=run_id or row["terms"] is not None or row["observation"] is not None:
                raise Denied("account_risk_evidence_changed")
            ignored=True;continue
        if row["terms"] is None or row["observation"] is None or row["observation"].get("state") not in ("filled","cancelled","rejected"):
            raise Denied("account_pending_reconciliation")
        if {k:v for k,v in row["terms"].items() if k!="order_id"}!=row["original"]:
            raise Denied("account_order_scope_changed")
        observations.append(dict(terms=row["terms"],observation=row["observation"]))
        if provider=="kotak":
            terms=row["terms"];contract=row["canonical_contract"]
            key=(terms["exchange"],terms["symbol"])
            if (not isinstance(contract,dict) or contract.get("exchange")!=key[0]
                    or contract.get("trading_symbol")!=key[1] or contract.get("segment")!="FNO"
                    or (key in positions and positions[key]!=contract)):
                raise Denied("kotak_account_contract_evidence_changed")
            positions[key]=dict(contract)
    if ignore_attempt is not None and not ignored:raise Denied("account_risk_evidence_changed")
    bundle=dict(policy=policy,observations=observations)
    if provider=="kotak":
        if len(positions)>8:raise Denied("kotak_account_contract_evidence_capacity")
        bundle["canonical_contracts"]=[positions[k] for k in sorted(positions)]
    digest=sha256(json.dumps(bundle,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    return dict(bundle,digest=digest)

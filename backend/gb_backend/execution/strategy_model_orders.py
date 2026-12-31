"""Commit existing Builder single-leg and basket model orders via the existing reducer.
Only simulated evidence; never dispatch or imply actual broker fills.
"""
import json
import re
from datetime import date
from decimal import Decimal,InvalidOperation
from uuid import uuid5
from sqlalchemy import text
from .pg_order_lifecycle import begin_paper_intent,record_paper_event,read_paper_intent
from .priority_order_worker import Intent,SimulationEvent
from .order_intents import apply_position_fill,position_totals

EPOCH=date(1970,1,1)
MAX_ORDERS=1000

def positive(value):
    if type(value) not in (int,float,str):raise ValueError("invalid model number")
    raw=str(value)
    if len(raw)>64:raise ValueError("invalid model number")
    try:n=Decimal(raw)
    except InvalidOperation:raise ValueError("invalid model number") from None
    if (not n.is_finite() or n<=0 or n>Decimal("100000000000000")
            or n.adjusted() < -12 or n.normalize().as_tuple().exponent < -12):
        raise ValueError("invalid model number")
    return n

def minute(day,clock):
    d=date.fromisoformat(day)
    if d.isoformat()!=day or not isinstance(clock,str) or not re.fullmatch(r"\d{2}:\d{2}",clock):
        raise ValueError("invalid model time")
    h,m=map(int,clock.split(":"))
    if h>23 or m>59:raise ValueError("invalid model time")
    return (d-EPOCH).days*1440+h*60+m

def quantity(v,lot):
    if type(v) is not int or not 0<v<=999999999 or v%lot:
        raise ValueError("invalid model lot quantity")
    return v

def model_legs(trades):
    """Expand the existing basket evaluator's actual leg evidence.
    Do not interpret basket credit, margin or MTM as an executable premium.
    Single-leg trades keep their existing IDs. Basket leg indices are stable
    in the evaluator's append-only leg sequence (including re-entry).
    """
    for t in trades:
        if not t.get("basket"):
            yield t
            continue
        legs=t["legs"]
        if not isinstance(legs,list) or not 2<=len(legs)<=128:
            raise ValueError("invalid basket leg evidence")
        if type(t["open"]) is not bool:raise ValueError("invalid basket state")
        if not t["open"] and any(lg["exit_is_mark"] for lg in legs):
            raise ValueError("basket open leg not reconciled")
        for index,lg in enumerate(legs):
            marked=lg["exit_is_mark"]
            if type(marked) is not bool:raise ValueError("invalid leg mark")
            # Partial basket exits use the same explicit exit evidence as
            # single legs. Existing all-or-nothing leg snapshots stay readable.
            if "exit_details" in lg:
                if not isinstance(lg["exit_details"],list) or not 1<=len(lg["exit_details"])<=128:
                    raise ValueError("invalid basket exit evidence")
                rem=lg["rem"]
                if type(rem) is not int or rem<0 or (rem>0)!=marked:
                    raise ValueError("invalid basket remaining lots")
                exit_details=lg["exit_details"]
            else:
                rem=lg["lots"] if marked else 0
                exit_details=[{"kind":"mark" if marked else "exit","minute":lg["exit_minute"],
                               "quantity":lg["qty"],"price":lg["exit"]}]
            yield {"date":t["date"],"case_index":t["case_index"],
                   "basket_entry_minute":t["entry_minute"],"basket_leg_index":index,
                   "side":f"{lg['act']} {lg['opt']} {lg['strike']}",
                   "option_type":lg["opt"],"option_strike":lg["strike"],"expiry":lg["expiry"],
                   "in":lg["in"],"entry_minute":lg["entry_minute"],"entry":lg["entry"],
                   "qty":lg["qty"],"lot_size":lg["lot_size"],"open":marked,
                   "rem":rem,"reason":lg["why"],"exit_details":exit_details}

def model_orders(run_id,snapshot,contracts,exchange):
    if exchange not in ("NSE","BSE") or not isinstance(contracts,list) or len(contracts)>10000:
        raise ValueError("invalid contract mapping")
    now=snapshot["now"];start=snapshot["execution_started_minute"]
    if type(now) is not int or type(start) is not int or not 0<start<=now or now//1440!=start//1440:
        raise ValueError("invalid model session")
    catalog={};symbols=set();tokens=set()
    for item in contracts:
        expiry=item["expiry"];exp=date.fromisoformat(expiry)
        typ=item["option_type"];strike=positive(item["strike"]);lot=item["lot_size"]
        symbol=item["groww_symbol"];token=item["exchange_token"]
        if (exp.isoformat()!=expiry or typ not in ("CE","PE") or type(lot) is not int or not 1<=lot<=10**7
                or not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",symbol)
                or not symbol.startswith(exchange+"-") or not isinstance(token,str)
                or not re.fullmatch(r"[0-9]{1,20}",token)):
            raise ValueError("invalid contract identity")
        key=(expiry,typ,strike)
        if key in catalog or symbol in symbols or token in tokens:
            raise ValueError("ambiguous contract")
        symbols.add(symbol);tokens.add(token)
        catalog[key]={"data_provider":"groww","exchange":exchange,"segment":"FNO",
                      "groww_symbol":symbol,"exchange_token":token,"expiry":expiry,
                      "option_type":typ,"strike":format(strike.normalize(),"f"),
                      "lot_size":lot,"tick_size":format(positive(item["tick_size"]).normalize(),"f")}
    trades=snapshot["closed"]+snapshot["today"]
    if len(trades)>MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
    result={};trade_ids=set()
    for t in model_legs(trades):
        if len(result)>=MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
        side=t["side"].split()[0];typ=t["option_type"]
        if side not in ("BUY","SELL") or t["side"].split()[1]!=typ:
            raise ValueError("unsupported model leg")
        contract=catalog.get((t["expiry"],typ,positive(t["option_strike"])))
        if contract is None:raise ValueError("exact option identity missing")
        if date.fromisoformat(contract["expiry"])<date.fromisoformat(t["date"]):
            raise ValueError("expired model contract")
        lot=contract["lot_size"];qty=quantity(t["qty"],lot)
        if t["lot_size"]!=lot or type(t["open"]) is not bool:
            raise ValueError("model lot mismatch")
        entry=t["entry_minute"]
        if (type(entry) is not int or entry!=minute(t["date"],t["in"])
                or not start<=entry<now or entry//1440!=now//1440):
            raise ValueError("historical or unobserved model entry")
        case=t["case_index"]
        if type(case) is not int or case<0:raise ValueError("invalid case identity")
        identity=[entry,case,side,contract["groww_symbol"],contract["expiry"]]
        if "basket_leg_index" in t:
            basket_start=t["basket_entry_minute"]
            if type(basket_start) is not int or not start<=basket_start<=entry:
                raise ValueError("invalid basket lineage")
            identity.extend(["basket",t["basket_entry_minute"],t["basket_leg_index"]])
        key=json.dumps(identity,separators=(",",":"))
        if key in trade_ids:raise ValueError("ambiguous model trade")
        trade_ids.add(key)
        def add(phase,index,when,n,price,action):
            if type(when) is not int or not entry<=when<now or when//1440!=now//1440:
                raise ValueError("unobserved model event")
            if len(result)>=MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
            rid=uuid5(run_id,key+":"+str(index))
            result[rid]={"contract":contract,"side":action,"quantity":quantity(n,lot),
                        "price":format(positive(price).normalize(),"f"),
                        "event":{"source":"paper_model","trade_key":key,"phase":phase,
                                 "event_index":index,"minute":when,
                                 **({"basket_entry_minute":t["basket_entry_minute"],
                                     "basket_leg_index":t["basket_leg_index"]} if "basket_leg_index" in t else {})}}
        add("entry",0,entry,qty,t["entry"],side.lower())
        exited=0;index=0;previous=entry;marked=False
        for e in t["exit_details"]:
            if e.get("kind")=="mark":
                when=e.get("minute")
                if (marked or not t["open"] or type(e.get("quantity")) is not int
                        or e["quantity"]!=qty-exited or type(when) is not int or not previous<=when<now):
                    raise ValueError("invalid open model mark")
                marked=True
                continue
            if marked or e.get("kind")!="exit" or e["minute"]<previous:
                raise ValueError("invalid model exit sequence")
            index+=1;previous=e["minute"];n=quantity(e["quantity"],lot);exited+=n
            if exited>qty:raise ValueError("model over-exit")
            add("exit" if exited==qty else "partial",index,previous,n,e["price"],
                "sell" if side=="BUY" else "buy")
        if t["open"]!=(exited<qty) or marked!=t["open"]:
            raise ValueError("model position does not reconcile")
        if t["open"] and t["rem"]*lot!=qty-exited:
            raise ValueError("model remaining quantity mismatch")
        if not t["open"] and t.get("reason")=="Day End":
            raise ValueError("square-off candle not observed")
    if len(result)>MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
    return result

def commit_model_orders(c,owner,run_id,account,previous,snapshot,contracts,exchange,*,verify_only=False):
    # The caller locks and version-checks the strategy row in this transaction.
    c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":"intent:"+str(owner)})
    desired=model_orders(run_id,snapshot,contracts,exchange)
    rows=c.execute(text("""SELECT * FROM gb_private.order_intents
        WHERE owner_id=:u AND strategy_run_id=:r ORDER BY request_id LIMIT 1001"""),
        {"u":owner,"r":run_id}).mappings().all()
    old={r["request_id"]:r for r in rows}
    if len(rows)>MAX_ORDERS or not old.keys()<=desired.keys():
        raise ValueError("previous model order disappeared")
    if verify_only and old.keys()!=desired.keys():
        raise ValueError("saved model ledger missing an order")
    previous_minute=previous.get("now") or snapshot["execution_started_minute"]
    if previous.get("execution_started_minute")!=snapshot["execution_started_minute"]:
        raise ValueError("model start boundary changed")
    if previous.get("now") and snapshot["now"] not in (previous["now"],previous["now"]+1):
        raise ValueError("model checkpoint gap")
    positions = {}
    position_states = {}
    committed_markers = []
    for rid,d in sorted(desired.items(),key=lambda pair:(pair[1]["event"]["minute"],pair[1]["event"]["event_index"],str(pair[0]))):
        contract=d["contract"]
        i=Intent(owner,account,rid,contract["groww_symbol"],exchange,d["side"],d["quantity"],d["price"])
        prior=old.get(rid)
        if prior is not None:
            if (prior["account_id"]!=account or prior["segment"]!="FNO"
                    or prior["symbol"]!=i.symbol or prior["exchange"]!=exchange
                    or prior["side"]!=i.side or prior["quantity"]!=i.quantity
                    or prior["limit_price"]!=Decimal(i.limit_price)
                    or prior["contract_identity"]!=contract or prior["model_event"]!=d["event"]):
                raise ValueError("previous model order revised")
            state=read_paper_intent(c,owner,rid)
        else:
            if verify_only:raise ValueError("saved model ledger missing an order")
            if d["event"]["minute"]<previous_minute:
                raise ValueError("late historical model event")
            c.execute(text("""INSERT INTO gb_private.order_intents(
                owner_id,request_id,account_id,symbol,exchange,side,quantity,limit_price,
                safety_at_record,segment,strategy_run_id,contract_identity,model_event)
                VALUES(:u,:id,:a,:symbol,:exchange,:side,:qty,:price,
                CAST(:safety AS jsonb),'FNO',:run,CAST(:contract AS jsonb),CAST(:event AS jsonb))"""),
                {"u":owner,"id":rid,"a":account,"symbol":i.symbol,"exchange":exchange,
                 "side":i.side,"qty":i.quantity,"price":Decimal(i.limit_price),"run":run_id,
                 "contract":json.dumps(contract),"event":json.dumps(d["event"]),
                 "safety":json.dumps({"execution_eligible":False,"live_orders_enabled":False,
                    "source":"paper_model","policy_evidence":"order_execution_events version 0"})})
            decision=begin_paper_intent(c,owner,rid)
            if decision["state"]!="simulated_accepted":
                raise ValueError("model order blocked by configured policy")
            state=record_paper_event(c,owner,SimulationEvent(owner,account,rid,
                    uuid5(rid,"paper-model-fill"),0,"fill",i.quantity,i.limit_price))
        # Every accepted tick, not only a reclaimed checkpoint, must consume
        # authenticated Paper-scoped, confirmed fills from its own ledger.
        if (not isinstance(state,dict) or state.get("execution_mode")!="paper"
                or state.get("synthetic_only") is not True
                or state.get("live_orders_enabled") is not False
                or state.get("execution_eligible") is not False
                or state.get("request_id")!=str(rid) or state.get("account_id")!=str(account)
                or type(state.get("filled_quantity")) is not int
                or type(state.get("remaining_quantity")) is not int
                or state.get("remaining_quantity")!=0):
            raise ValueError("saved model fill scope or provenance mismatch")
        if (state is None or state["state"]!="simulated_filled" or state["filled_quantity"]!=i.quantity
                or Decimal(state["filled_notional"])!=Decimal(i.limit_price)*i.quantity):
            raise ValueError("model order ledger does not reconcile")
        key = d["event"]["trade_key"]
        filled = state["filled_quantity"]
        committed_markers.append({
            "id": str(rid), "kind": d["event"]["phase"],
            "minute": d["event"]["minute"],
            "contract_label": f"{i.side.upper()} {contract['option_type']} {contract['strike']} {contract['expiry']}",
            "quantity": filled,
            "premium": float(Decimal(state["filled_notional"]) / filled),
            "source": "paper_model_ledger",
        })
        entry=d["event"]["phase"]=="entry"
        position_states[key]=apply_position_fill(position_states.get(key),phase="entry" if entry else "exit",
            side=i.side,quantity=filled,notional=Decimal(state["filled_notional"]))
        totals=position_totals(position_states[key])
        if entry:
            positions[key] = {
                "act": i.side.upper(), "opt": contract["option_type"],
                "strike": float(contract["strike"]), "expiry": contract["expiry"],
                "qty": totals["remaining_quantity"], "lot_size": contract["lot_size"],
                "premium": float(totals["average_entry_price"]),
            }
        else:
            positions[key]["qty"] = totals["remaining_quantity"]
    summary={"source":"paper_model_ledger","committed_orders":len(desired),
            "open_legs":[leg for leg in positions.values() if leg["qty"] > 0],
            "committed_markers":committed_markers,
            "synthetic_only":True,"live_orders_enabled":False}


    if verify_only and previous.get("execution_evidence")!=summary:
        raise ValueError("saved model position or marker evidence changed")
    return summary


def verify_model_checkpoint(c,owner,run_id,account,snapshot,contracts,exchange):
    """Read and reconcile every prior committed intent, fill and position.

    Called inside the existing version-fenced checkpoint transaction before
    any next model order. A missing historical event is never recreated.
    """
    if not snapshot.get("now"):
        # The initial unexecuted run is permitted only with no prior orders.
        c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":"intent:"+str(owner)})
        exists=c.execute(text("""SELECT 1 FROM gb_private.order_intents
            WHERE owner_id=:u AND strategy_run_id=:r LIMIT 1"""),
            {"u":owner,"r":run_id}).scalar()
        if exists or snapshot.get("closed") or snapshot.get("today") or snapshot.get("open"):
            raise ValueError("uninitialized run contains prior orders or positions")
        return None
    return commit_model_orders(c,owner,run_id,account,snapshot,snapshot,contracts,exchange,verify_only=True)

def review_initial_live_entry(c,owner,run_id,*,engine,dataset,route,contracts,now):
    return _review_initial_live_entry(c,owner,run_id,engine=engine,dataset=dataset,
                                      route=route,contracts=contracts,now=now,allow_multi_case_preview=True)


def auto_hedge_entry_specs(engine,cfg,candidates):
    """Validate the exact shared evaluator's simple protective wing basket.

    One core short per CE/PE with generated protective longs. Static
    short-side leg controls, bounded re-entry and adjustment may retain
    these wings. Confirmed generation replay validates actual changes.
    Contract selection itself remains in the existing Builder.
    Coverage uses units (not assumed identical lots) and exact expiry.
    """
    rules=cfg["rules"]
    specs=cfg["legs"]
    if (cfg["size"]["mode"]!="fixed" or not rules["auto_hedge"]
            or not 0<=int(rules["reentry_max"])<=8 or len(specs)!=2
            or any(s["act"]!="SELL" or s["role"]!="core" for s in specs)
            or sorted(s["opt"] for s in specs)!=["CE","PE"]):
        raise ValueError("unsupported auto hedge rules")
    if len(candidates)!=4 or len({d["candidate_id"] for d in candidates})!=4:
        raise ValueError("incomplete auto hedge basket")
    mult=engine.basket_size_multiplier(cfg)
    result={}
    for spec in specs:
        typ=spec["opt"]
        shorts=[d for d in candidates if d["side"]=="sell" and d["contract"]["option_type"]==typ]
        wings=[d for d in candidates if d["side"]=="buy" and d["contract"]["option_type"]==typ]
        if len(shorts)!=1 or len(wings)!=1:raise ValueError("ambiguous auto hedge leg")
        short,wing=shorts[0],wings[0]
        sc,wc=short["contract"],wing["contract"]
        n=short["quantity"];h=wing["quantity"];lot=wc["lot_size"]
        if (n!=spec["lots"]*mult*sc["lot_size"] or sc["expiry"]!=wc["expiry"]
                or sc["exchange"]!=wc["exchange"] or sc["groww_symbol"]==wc["groww_symbol"]
                or type(lot) is not int or lot<=0 or h%lot or h<n
                or (positive(wc["strike"])<=positive(sc["strike"]) if typ=="CE"
                    else positive(wc["strike"])>=positive(sc["strike"]))):
            raise ValueError("unverified protective coverage")
        expected=((spec["lots"]*sc["lot_size"]+lot-1)//lot)*mult*lot
        if h!=expected:raise ValueError("auto hedge quantity mismatch")
        result[short["candidate_id"]]=spec
        result[wing["candidate_id"]]=dict(act="BUY",opt=typ,role="hedge",lots=h//(mult*lot),
            exp=spec["exp"],sl=0,tp=0,be=None,trail=None,tg={"on":False})
    return result


def confirmed_auto_hedge_specs(engine,cfg,plan,actual):
    """Resolve generated roles from the immutable, complete entry plan."""
    from hashlib import sha256
    candidates=plan.get("auto_hedge_candidates")
    if (not isinstance(candidates,list) or
            sha256(json.dumps(candidates,sort_keys=True,separators=(",",":"),
            allow_nan=False).encode()).hexdigest()!=plan["digest"]):
        raise ValueError("auto hedge checkpoint unavailable")
    specs=auto_hedge_entry_specs(engine,cfg,candidates)
    for d in candidates:
        leg=actual[d["candidate_id"]]
        if (leg["entry_side"]!=d["side"] or leg["entry_quantity"]!=d["quantity"]
                or any(leg["contract_identity"].get(k)!=v for k,v in d["contract"].items()
                       if k!="data_provider")):
            raise ValueError("auto hedge completion required")
    return specs


def _review_initial_live_entry(c,owner,run_id,*,engine,dataset,route,contracts,now,
                               basket_prefix=False,include_case_binding=False,closed_rule_observations=None,
                               allow_multi_case_preview=False):
    """Trusted host, read-only first-entry review for a stopped Live run.

    Dataset and catalog must be assembled by the exact authenticated feed,
    not supplied by an HTTP client. This is a model decision, never a fill,
    executable price, broker reservation, or permission to start trading.
    Only a first, still-open, fixed-size case on the latest completed minute
    is eligible for reservation review; adjustment and existing exposure need
    authoritative fill-driven replay. The separate read-only preview may group
    several pristine cases, but cannot reserve them or change these gates.
    """
    from datetime import datetime
    from uuid import UUID
    from groww_paper_candles import IST
    from .pg_order_lifecycle import q,_live_run,_confirmed_review_state,_normalized_review_settings
    if not isinstance(run_id,UUID) or not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid entry review scope")
    _live_run(c,owner,run_id)
    base=dict(run_id=str(run_id),source="initial_entry_model_review",
              execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason,candidates=[])
    row=q(c,"""SELECT r.instrument,r.route_binding,r.strategy_id,r.strategy_revision,l.settings
        FROM gb_private.strategy_runs r
        JOIN gb_private.strategy_library l ON l.owner_id=r.owner_id
          AND l.strategy_id=r.strategy_id AND l.revision_hash=r.strategy_revision
          AND l.instrument=r.instrument
        WHERE r.owner_id=:u AND r.run_id=:r AND r.execution_mode='live'
          AND l.archived_at IS NULL FOR SHARE OF l""",u=owner,r=run_id).mappings().first()
    if row is None:return blocked("active_saved_revision_required")
    if row["route_binding"]!=route:return blocked("route_binding_changed")
    state=_confirmed_review_state(c,owner,run_id,row["settings"])
    if state.get("basket_abort_requested"):return blocked("basket_recovery_required")
    if state["pending_bindings"]:return blocked("pending_reconciliation")
    if not basket_prefix and (state["recorded_attempts"] or state["legs"]):
        return blocked("initial_entry_requires_empty_ledger")
    local=now.astimezone(IST)
    if local.date().isoformat()!=state["session_day"]:return blocked("session_changed")
    clock=local.hour*60+local.minute
    if not 555<clock<930:return blocked("outside_regular_session")
    cutoff=(local.date()-EPOCH).days*1440+clock
    opening=cutoff-clock+555
    if getattr(dataset,"_strict_paper",False) is not True or getattr(dataset,"base",None)!=1:
        return blocked("strict_bound_dataset_required")
    # The verified feed must supply every completed session spot minute,
    # never a partial, missing, duplicate or future row.
    times=[int(t) for t in dataset.t if t>=opening]
    if times!=list(range(opening,cutoff)):
        return blocked("entry_history_incomplete")
    st,cases=_normalized_review_settings(engine,row["settings"])
    if len(cases)!=1 or st["general"]["size_mode"]!="fixed":
        if (len(cases)>1 and st["general"]["size_mode"]=="fixed"
                and allow_multi_case_preview and not basket_prefix and not include_case_binding):
            return _preview_initial_case_groups(owner,run_id,row,state,engine,dataset,st,
                                                cutoff,contracts,base,closed_rule_observations)
        return blocked("initial_fixed_case_required")
    case=cases[0]
    auto_hedge=False;mixed_roll=False
    if len(case["legs"])>1:
        cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,case))
        rules=cfg["rules"]
        auto_hedge=bool(rules["auto_hedge"])
        per_leg=any(l["sl"] or l["tp"] or l["be"] or l["trail"] or l["tg"].get("on") for l in cfg["legs"])
        mixed_roll=bool(rules["adjust"] and (per_leg or rules["reentry_max"]))
        if (rules["reentry_max"] or mixed_roll) and (not 0<=int(rules["reentry_max"])<=8
                or cfg["size"]["mode"]!="fixed"
                or len({(l["act"],l["opt"]) for l in cfg["legs"]})!=len(cfg["legs"])):
            return blocked("dynamic_basket_requires_fill_replay")
        if rules["adjust"]:
            if (not 1<=int(rules["adj_max"])<=16 or
                    (any(x.get("on",True) for x in case["exit"]) and st["general"]["chart"]!="spot")
                    or sorted(l["opt"] for l in cfg["legs"] if l["act"]=="SELL" and l["role"]=="core")!=["CE","PE"]):
                return blocked("dynamic_basket_requires_fill_replay")
    try:
        options=(dict(closed_rule_observations=closed_rule_observations)
                 if type(closed_rule_observations) is list and st["general"]["chart"]=="spot" else {})
        trades=engine.clean(engine.paper_eval(dataset,st,cutoff,**options))
        if not trades:return blocked("awaiting_entry_signal")
        if len(trades)!=1 or not trades[0]["open"] or trades[0]["entry_minute"]!=cutoff-1:
            return blocked("historical_or_competing_model_trade")
        exchange={"N50":"NSE","BN":"NSE","SEN":"BSE"}[row["instrument"]]
        orders=model_orders(run_id,dict(now=cutoff,execution_started_minute=cutoff-1,
                           closed=[],today=trades),contracts,exchange)
    except (ValueError,KeyError,TypeError,OverflowError,IndexError):
        return blocked("entry_model_evidence_unavailable")
    if (not orders or (not auto_hedge and len(orders)!=len(case["legs"])) or
            any(d["event"]["phase"]!="entry" or d["event"]["minute"]!=cutoff-1
                for d in orders.values())):
        return blocked("initial_entry_model_not_pristine")
    candidates=[dict(candidate_id=str(key),contract=d["contract"],side=d["side"],
                     quantity=d["quantity"],signal_minute=d["event"]["minute"])
                for key,d in orders.items()]
    if auto_hedge:
        try:auto_hedge_entry_specs(engine,cfg,candidates)
        except (ValueError,KeyError,TypeError,InvalidOperation,ZeroDivisionError):
            return blocked("auto_hedge_entry_unavailable")
    binding={}
    if include_case_binding:
        try:
            binding={"_case_binding":_initial_case_binding(owner,run_id,state["account_id"],row,st,orders)}
        except (ValueError,TypeError,KeyError,IndexError):
            return blocked("initial_case_binding_unavailable")
    return dict(base,state="initial_entry_signal_review",candidates=candidates,**binding,
                session_day=state["session_day"],**({"auto_hedge":True} if auto_hedge else {}),
                **({"reentry_enabled":True} if len(case["legs"])>1 and rules["reentry_max"] else {}),
                **({"mixed_roll_enabled":True} if mixed_roll else {}))


CASE_BINDING_KEY="_confirmed_case_binding"


def _initial_case_binding(owner,run_id,account_id,revision,settings,orders):
    """Bind exactly the case selected by the canonical model before reservation.

    Retain the original trade key, not a best-effort join by side or strike.
    The current single-case execution gate is still authoritative.
    """
    from uuid import UUID

    account=UUID(account_id)
    strategy=UUID(str(revision["strategy_id"]))
    digest=revision["strategy_revision"]
    if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise ValueError("invalid saved revision")
    legs={}
    selected_case=None
    for leg_id,order in orders.items():
        event=order["event"]
        trade_key=event["trade_key"]
        identity=json.loads(trade_key)
        if not isinstance(identity,list) or len(identity) not in (5,8):
            raise ValueError("invalid model trade identity")
        entry,case,side,symbol,expiry=identity[:5]
        contract=order["contract"]
        if (type(case) is not int or not 0<=case<len(settings["cases"])
                or settings["cases"][case]["on"] is not True
                or (selected_case is not None and selected_case!=case)
                or type(entry) is not int or entry!=event["minute"] or event["phase"]!="entry"
                or event["event_index"]!=0 or side not in ("BUY","SELL")
                or side.lower()!=order["side"] or symbol!=contract["groww_symbol"]
                or expiry!=contract["expiry"] or uuid5(run_id,trade_key+":0")!=leg_id
                or json.dumps(identity,separators=(",",":"))!=trade_key):
            raise ValueError("model case identity conflict")
        if len(identity)==8:
            marker,basket_minute,leg_index=identity[5:]
            if (marker!="basket" or type(basket_minute) is not int or basket_minute!=entry
                    or type(leg_index) is not int or leg_index<0
                    or event.get("basket_entry_minute")!=basket_minute or event.get("basket_leg_index")!=leg_index):
                raise ValueError("basket case identity conflict")
        selected_case=case
        legs[str(leg_id)]=dict(trade_key=trade_key,side=order["side"],quantity=order["quantity"],
                               contract=contract,signal_minute=entry)
    if not legs:
        raise ValueError("case binding requires entries")
    return dict(version=1,owner_id=str(owner),run_id=str(run_id),account_id=str(account),
                strategy_id=str(strategy),strategy_revision=digest,case_index=selected_case,legs=legs)


def _preview_initial_case_groups(owner,run_id,revision,state,engine,dataset,settings,
                                 cutoff,contracts,base,closed_rule_observations):
    """Read-only first-entry model scope for multiple enabled cases.

    Evaluate the *full* settings once, preserving canonical case arbitration.
    Each group has its original immutable case index and exact leg identities.
    No flat candidates, no reserved plan, no execution permit or guessed fill.
    The singular active reservation and confirmed lifecycle stay unchanged.
    """
    def blocked(reason):return dict(base,state=reason,candidates=[],case_reviews=[])
    try:
        options=(dict(closed_rule_observations=closed_rule_observations)
                 if type(closed_rule_observations) is list and settings["general"]["chart"]=="spot" else {})
        trades=engine.clean(engine.paper_eval(dataset,settings,cutoff,**options))
        if not trades:return blocked("awaiting_entry_signal")
        # A first-entry preview cannot treat earlier hypothetical positions,
        # completed exits or duplicate trade groups as confirmed run history.
        if (any(not t["open"] or t["entry_minute"]!=cutoff-1 for t in trades)
                or len({t["case_index"] for t in trades})!=len(trades)):
            return blocked("historical_or_competing_model_trade")
        exchange={"N50":"NSE","BN":"NSE","SEN":"BSE"}[revision["instrument"]]
        orders=model_orders(run_id,dict(now=cutoff,execution_started_minute=cutoff-1,
                            closed=[],today=trades),contracts,exchange)
        grouped={}
        for rid,order in orders.items():
            event=order["event"]
            if event["phase"]!="entry" or event["minute"]!=cutoff-1:
                return blocked("initial_entry_model_not_pristine")
            index=json.loads(event["trade_key"])[1]
            grouped.setdefault(index,{})[rid]=order
        if set(grouped)!={t["case_index"] for t in trades}:
            return blocked("initial_case_binding_unavailable")
        bindings=[]
        for index,group in sorted(grouped.items()):
            case=settings["cases"][index]
            if len(case["legs"])>1:
                cfg=engine.sell_norm(engine.unified_to_sell_cfg(settings,case))
                if cfg["rules"]["auto_hedge"]:
                    candidates=[dict(candidate_id=str(rid),side=o["side"],quantity=o["quantity"],
                                     contract=o["contract"]) for rid,o in group.items()]
                    auto_hedge_entry_specs(engine,cfg,candidates)
                elif len(group)!=len(case["legs"]):
                    return blocked("initial_entry_model_not_pristine")
            elif len(group)!=1:
                return blocked("initial_entry_model_not_pristine")
            bindings.append(_initial_case_binding(owner,run_id,state["account_id"],revision,settings,group))
    except (ValueError,KeyError,TypeError,OverflowError,IndexError,InvalidOperation,ZeroDivisionError):
        return blocked("entry_model_evidence_unavailable")
    return dict(base,state="multi_case_initial_model_review",candidates=[],case_reviews=bindings,
                session_day=state["session_day"])


def _pin_initial_case_binding(c,owner,run_id,binding,receipt,plan=None):
    """Same owner-locked transaction as the initial ledger reservation."""
    from .pg_order_lifecycle import q
    if (binding["owner_id"]!=str(owner) or binding["run_id"]!=str(run_id)
            or receipt["leg_id"] not in binding["legs"]):
        raise ValueError("initial case checkpoint conflict")
    changed=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=CASE WHEN CAST(:plan AS jsonb) IS NULL
            THEN jsonb_set(snapshot,'{_confirmed_case_binding}',CAST(:binding AS jsonb))
            ELSE jsonb_set(jsonb_set(snapshot,'{_confirmed_case_binding}',CAST(:binding AS jsonb)),
                           '{_initial_basket_plan}',CAST(:plan AS jsonb)) END,
            version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
          AND execution_account_id=CAST(:a AS uuid) AND strategy_id=CAST(:s AS uuid)
          AND strategy_revision=:revision
          AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only')
               OR (status='running' AND snapshot->>'source'='live_supervisor'))
          AND NOT (snapshot ? '_initial_basket_plan')
          AND NOT (snapshot ? '_confirmed_case_binding')
          AND EXISTS (SELECT 1 FROM gb_private.broker_run_attempts a
                      WHERE a.owner_id=:u AND a.run_id=:r AND a.account_id=CAST(:a AS uuid)
                        AND a.attempt_id=CAST(:attempt AS uuid) AND a.leg_id=CAST(:leg AS uuid)
                        AND a.event_index=0) RETURNING version""",u=owner,r=run_id,
        a=binding["account_id"],s=binding["strategy_id"],revision=binding["strategy_revision"],
        attempt=receipt["attempt_id"],leg=receipt["leg_id"],
        binding=json.dumps(binding,sort_keys=True,allow_nan=False),
        plan=json.dumps(plan,allow_nan=False) if plan is not None else None).scalar()
    if changed is None:
        # The staged attempt and the checkpoint update must roll back together.
        raise ValueError("initial case checkpoint conflict")


def reserve_initial_live_entry(c,owner,run_id,*,engine,dataset,route,contracts,now,
                               limit_evidence,catalog,closed_rule_observations=None):
    """Reserve only the next reviewed initial leg, never submit or infer fills.

    Single-leg behavior is unchanged. Fixed baskets pin the shared evaluator's
    complete candidate sequence and reserve one leg at a time, buys before
    sells. Subsequent legs require exact full terminal fills of the prefix.
    Continuation is deliberately limited to the same decision minute; a late
    or partial basket needs explicit reconciliation, not a fresh entry.
    """
    from datetime import datetime
    from hashlib import sha256
    from groww_paper_candles import IST
    from .pg_order_lifecycle import _live_run,read_live_run_state,_confirmed_observations_at
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid entry review clock")
    run=_live_run(c,owner,run_id)
    if run.get("snapshot",{}).get("_basket_abort"):
        return dict(run_id=str(run_id),state="basket_recovery_required",
                    execution_eligible=False,live_orders_enabled=False)
    plan=run.get("snapshot",{}).get("_initial_basket_plan")
    base=dict(run_id=str(run_id),source="initial_entry_reservation",
              execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason)
    pinned=run.get("snapshot",{}).get(CASE_BINDING_KEY)
    if plan is not None:
        if pinned is None:return blocked("legacy_case_binding_unavailable")
        if (not isinstance(plan,dict) or type(plan.get("decision_minute")) is not int
                or not isinstance(plan.get("reserved_at"),str)):
            return blocked("initial_case_binding_changed")
        try:reserved_at=datetime.fromisoformat(plan["reserved_at"])
        except ValueError:return blocked("initial_case_binding_changed")
        if reserved_at.utcoffset() is None:return blocked("initial_case_binding_changed")
        local=now.astimezone(IST)
        minute=(local.date()-EPOCH).days*1440+local.hour*60+local.minute
        if minute!=plan["decision_minute"] or now<reserved_at:
            return blocked("basket_entry_window_expired")
    review=_review_initial_live_entry(c,owner,run_id,engine=engine,dataset=dataset,
        route=route,contracts=contracts,now=now,basket_prefix=plan is not None,include_case_binding=True,
        closed_rule_observations=closed_rule_observations)
    if review["state"]!="initial_entry_signal_review":return review
    candidates=sorted(review["candidates"],key=lambda d:(d["side"]!="buy",d["candidate_id"]))
    binding=review["_case_binding"]
    if plan is not None:
        try:match=json.dumps(pinned,sort_keys=True,allow_nan=False)==json.dumps(binding,sort_keys=True,allow_nan=False)
        except (ValueError,TypeError,OverflowError):match=False
        if not match:return blocked("initial_case_binding_changed")
    elif pinned is not None:
        return blocked("initial_case_binding_already_pinned")
    if len(candidates)==1 and plan is None:
        result=_reserve_initial_candidate(c,owner,run_id,candidates[0],review["session_day"],
                                          now=now,limit_evidence=limit_evidence,catalog=catalog)
        if result["state"]=="reserved_for_review":
            _pin_initial_case_binding(c,owner,run_id,binding,result)
        return result
    if not 2<=len(candidates)<=24:
        return blocked("basket_entry_capacity_or_identity")
    # Pin the entire candidate set, not just the previously filled leg.
    # No price or credential is stored in this private checkpoint metadata.
    digest=sha256(json.dumps(candidates,sort_keys=True,separators=(",",":"),
                             allow_nan=False).encode()).hexdigest()
    state=read_live_run_state(c,owner,run_id)
    if state["pending_bindings"]:return blocked("pending_reconciliation")
    if state["recorded_attempts"]!=len(state["legs"]):
        return blocked("basket_entry_prefix_conflict")
    if plan is None:
        if state["legs"]:return blocked("initial_entry_requires_empty_ledger")
        plan=dict(digest=digest,decision_minute=candidates[0]["signal_minute"]+1,
                  reserved_at=now.isoformat(),total_legs=len(candidates))
        if review.get("auto_hedge"):plan["auto_hedge_candidates"]=candidates
        if review.get("reentry_enabled"):plan["reentry_candidates"]=candidates
        if review.get("mixed_roll_enabled"):plan["mixed_roll_candidates"]=candidates
        index=0
    else:
        if plan["digest"]!=digest:return blocked("basket_entry_plan_changed")
        index=len(state["legs"])
        if not 1<=index<=len(candidates):return blocked("basket_entry_prefix_conflict")
        actual={leg["leg_id"]:leg for leg in state["legs"]}
        if set(actual)!={d["candidate_id"] for d in candidates[:index]}:
            return blocked("basket_entry_prefix_conflict")
        for d in candidates[:index]:
            leg=actual[d["candidate_id"]]
            if (leg["entry_side"]!=d["side"] or leg["exit_attempts"]
                    or any(leg["contract_identity"].get(k)!=v
                           for k,v in d["contract"].items() if k!="data_provider")):
                return blocked("basket_entry_prefix_conflict")
            if (leg["entry_quantity"]!=d["quantity"] or leg["remaining_quantity"]!=d["quantity"]
                    or leg["closed_quantity"]!=0 or leg["state"]!="open"):
                return blocked("basket_entry_partial_requires_review")
        if not _confirmed_observations_at(c,owner,run_id,now):
            return blocked("basket_entry_observation_unavailable")
        first=datetime.fromisoformat(plan["reserved_at"])
        if not state["markers"] or any(m["kind"]!="entry" or
                not first<=datetime.fromisoformat(m["timestamp"])<=now for m in state["markers"]):
            return blocked("basket_entry_fill_timeline_conflict")
        if index==len(candidates):
            return dict(base,state="basket_entry_complete",confirmed_legs=index,total_legs=index)
    result=_reserve_initial_candidate(c,owner,run_id,candidates[index],review["session_day"],
                                       now=now,limit_evidence=limit_evidence,catalog=catalog)
    if result["state"]!="reserved_for_review":return result
    if index==0:
        _pin_initial_case_binding(c,owner,run_id,binding,result,plan)
    return dict(result,basket=True,confirmed_legs=index,total_legs=len(candidates))


def _reserve_initial_candidate(c,owner,run_id,candidate,session_day,*,now,limit_evidence,catalog):
    from hashlib import sha256
    from uuid import UUID
    from datetime import datetime
    from .pg_order_lifecycle import _live_run,_run_contract,_original_terms,stage_live_order_attempt
    base=dict(run_id=str(run_id),source="initial_entry_reservation",
              execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason)
    contract=candidate["contract"]
    account=_live_run(c,owner,run_id)["execution_account_id"]
    required={"account_id","contract","side","quantity","product","limit_price","observed_at"}
    if not isinstance(limit_evidence,dict) or set(limit_evidence)!=required:
        return dict(base,state="fresh_execution_limit_required",candidate=dict(candidate,product="MIS"))
    stamp=limit_evidence["observed_at"]
    if (not isinstance(stamp,datetime) or stamp.utcoffset() is None
            or not 0<=(now-stamp).total_seconds()<=5
            or limit_evidence["account_id"]!=str(account)
            or limit_evidence["contract"]!=contract
            or limit_evidence["side"]!=candidate["side"]
            or type(limit_evidence["quantity"]) is not int
            or limit_evidence["quantity"]!=candidate["quantity"]
            or limit_evidence["product"]!="MIS"):
        return blocked("stale_or_mismatched_execution_limit")
    matches=[row for row in catalog.values()
             if row.get("groww_symbol")==contract["groww_symbol"]
             and row.get("exchange")==contract["exchange"]
             and row.get("segment")=="FNO"]
    if len(matches)!=1:return blocked("execution_contract_mapping_unavailable")
    leg_id=UUID(candidate["candidate_id"])
    attempt=uuid5(run_id,"initial-entry:"+str(leg_id))
    reference="GB"+sha256(attempt.bytes).hexdigest()[:18].upper()
    expected=dict(reference=reference,symbol=matches[0]["trading_symbol"],
        exchange=contract["exchange"],segment="FNO",product=limit_evidence["product"],
        side=candidate["side"],quantity=candidate["quantity"],
        limit_price=limit_evidence["limit_price"],session_day=session_day)
    run=_live_run(c,owner,run_id)
    terms=_original_terms(expected)
    exact=_run_contract(run["instrument"],terms,catalog)
    if any(exact.get(k)!=v for k,v in contract.items() if k!="data_provider"):
        return blocked("execution_contract_identity_mismatch")
    staged=stage_live_order_attempt(c,owner,run_id,attempt,leg_id,0,terms,catalog)
    return dict(base,state="reserved_for_review",attempt_id=str(attempt),leg_id=str(leg_id),
                signal_minute=candidate["signal_minute"],terms=staged["terms"])

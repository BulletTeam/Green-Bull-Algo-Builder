"""Read-only run review from pinned saved settings and completed option candles.

No browser strategy inputs, order reservation, broker mutation or inferred fills.
The shared evaluator owns all exit rules. A missing or ambiguous case-leg mapping
is unavailable rather than guessed. This reviews confirmed positions; it does
not certify how a broker entry was selected or authorize an exit.
"""
from datetime import date,datetime
from pathlib import Path
from math import isfinite
from uuid import UUID
import sys
from groww_paper_candles import IST
from .pg_order_lifecycle import (
    q, _normalized_review_settings, review_confirmed_single_leg_exit,
    review_confirmed_basket_exit,pinned_static_case_order,
)


def review_scope(state, now):
    """Only same-session, settled, non-flat observations can be reviewed."""
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("aware review clock required")
    if state["execution_mode"]!="live" or state["source"]!="live_run_broker_evidence":
        raise ValueError("invalid confirmed review scope")
    # Stopped multicase pins describe the entire group universe. No confirmed
    # open units does not mean all pinned legs were observed, and a global
    # abort must remain visible even when there is pending/flat evidence.
    if state.get("multicase_observation_only") is True:
        if state.get("basket_abort_requested"):return "basket_recovery_required"
        if now.astimezone(IST).date().isoformat()!=state["session_day"]:return "session_changed"
        if state["pending_bindings"]:return "pending_reconciliation"
        groups=state.get("confirmed_case_groups")
        if isinstance(groups,list) and (not groups or any(g.get("missing_leg_ids") for g in groups)):
            return "awaiting_observation"
        if not state["legs"] and not groups:return "awaiting_observation"
    if state["pending_bindings"]:return "pending_reconciliation"
    if not any(l["remaining_quantity"] for l in state["legs"]) and not state.get("basket_reentry_enabled"):return "flat"
    if state.get("basket_abort_requested"):return "basket_recovery_required"
    if now.astimezone(IST).date().isoformat()!=state["session_day"]:return "session_changed"
    if len(state["legs"])>24:return "review_contract_budget_exceeded"
    return None


# These source families depend only on the current nominal trading session.
# Recursive/rolling/previous-session indicators cannot be seeded arbitrarily
# from an intraday snapshot. Do not turn missing prior history into a false
# condition or reuse a differently sourced warm-up dataset.
_SESSION_PRICE_SOURCES=frozenset({
    "open","high","low","close","hl2","hlc3","ohlc4","body","bodyp","rng",
    "uw","lw","uwp","lwp","cdir","minsopen","dayo","dayh","dayl",
    "orbh","orbl","orbm","orbr","swh","swl","bos","choch","fvgb","fvgs","insb","nr7",
})


# Finite-window sources can be reproduced from a single session once their
# entire configured window is present. Recursive indicators need prior history.
_ROLLING_GROUPS = {
    "ma1":"ma1","ma2":"ma2","ma3":"ma3","bbup":"bb","bbmid":"bb","bblow":"bb","bbw":"bb",
    "donhi":"don","donlo":"don","volsma":"vol","rvol":"vol",
}


def _review_indicators(engine,settings,sources):
    from math import isfinite
    ind=engine.default_settings()["ind"]
    groups={_ROLLING_GROUPS[src] for src in sources if src in _ROLLING_GROUPS}
    if sources & {"orbh","orbl","orbm","orbr"}:
        groups.add("orb")
    for group in groups:
        config=settings[group]
        for key in ind[group]:
            value=config[key]
            if key in ("len","n","mins","tf"):
                minimum=0 if key=="tf" else 1
                if type(value) is not int or not minimum<=value<=375:
                    return None
            elif key=="type" and value not in ("sma","wma","hma"):
                return None
            elif key=="src" and value not in ("open","high","low","close","hl2","hlc3","ohlc4"):
                return None
            elif key=="mult" and (type(value) not in (int,float) or not isfinite(value)):
                return None
            ind[group][key]=value
    return ind


def completed_condition_minutes(engine,st,case,rows,day,first,cutoff):
    """Run the canonical condition evaluator on completed session-only bars.

    Returns (blocker, minute set). Only a verified empty set means no signal.
    No partial TF bar, pre-open shift, missing history or unknown volume may
    be converted into a no-signal assertion. Never returns order prices.
    """
    from math import isfinite
    general=st["general"]
    chart=general["chart"];tf=general["tf"]
    if chart not in ("spot","prem") or type(tf) is not int or not 1<=tf<=375:
        return "condition_timeframe_unavailable",set()
    enabled=[slot for slot in case["exit"] if slot.get("on",True)]
    if not enabled:return None,set()
    sources=set();lookback=0
    for slot in enabled:
        lhs,rhs=slot["l"],slot["r"]
        if lhs=="number":raise ValueError("invalid condition source")
        sources.update(engine.slot_source_names(slot,"left"))
        op=slot["op"]
        if op not in ("above","below","cross_above","cross_below","rising","falling"):
            raise ValueError("invalid condition operator")
        if op not in ("rising","falling"):
            sources.update(engine.slot_source_names(slot,"right"))
        ls,rs=slot["ls"],slot["rs"]
        if any(type(x) is not int or not 0<=x<=375 for x in (ls,rs)):
            raise ValueError("invalid condition shift")
        if not all(isfinite(float(slot[k])) for k in ("mul","num")):
            raise ValueError("invalid condition value")
        lag=max(ls,rs if (rhs!="number" or slot.get("right_formula")) and op not in ("rising","falling") else 0)
        lookback=max(lookback,lag+(op not in ("above","below")))
    allowed=_SESSION_PRICE_SOURCES|set(_ROLLING_GROUPS)|{"number","volume","vwap"}
    if not sources<=allowed:return "condition_source_requires_warmup",set()
    needs_volume=bool(sources&{"volume","vwap","volsma","rvol"})
    # Backtest contract_view deliberately has no actual option volume source.
    # Do not invent a premium-volume interpretation different from that model.
    if needs_volume and chart=="prem":return "condition_volume_unavailable",set()
    opening=day+555
    if not isinstance(rows,(list,tuple)) or len(rows)!=cutoff-opening:
        return "condition_history_incomplete",set()
    for i,row in enumerate(rows):
        if (not isinstance(row,(list,tuple)) or len(row)!=6 or
                type(row[0]) is not int or row[0]!=opening+i or
                any(type(v) not in (int,float) or not isfinite(v) or v<=0 for v in row[1:5]) or
                not row[3]<=min(row[1],row[4])<=max(row[1],row[4])<=row[2]):
            return "condition_history_incomplete",set()
        if needs_volume and (type(row[5]) is not int or not 0<=row[5]<=10**15):
            return "condition_volume_unavailable",set()
    with engine.RUN_LOCK:
        previous=engine.BASE_TF
        try:
            engine.BASE_TF=1
            ind=_review_indicators(engine,st["ind"],sources)
            if ind is None:return "condition_source_requires_warmup",set()
            np=engine.np
            ct=tuple(np.array([r[i] for r in rows],dtype="int64" if i==0 else "float64")
                     for i in range(5))
            view=engine.contract_view(None,ct)
            if chart=="spot":
                # Unknown volume remains NaN; it is never used by an
                # enabled condition requiring observed volume.
                view.v=np.array([r[5] if r[5] is not None else np.nan for r in rows],dtype="float64")
            S,B=engine.compute_sources(view,tf,ind)
            relevant=np.flatnonzero((B.e>=first)&(B.e<cutoff))
            if not len(relevant):return None,set()
            if int(relevant[0])<lookback:
                return "condition_prior_session_required",set()
            # Do not silently read NaN from an incomplete rolling window as
            # a false rule. Include the previous operand for crossing/slope.
            for slot in enabled:
                op=slot["op"]
                if engine.condition_has_formula(slot):
                    left,right=engine.slot_operands(S,slot,B.n)
                    indices=relevant if op in ("above","below") else np.concatenate((relevant,relevant-1))
                    values=(left,) if right is None else (left,right)
                    if any(not np.isfinite(v[indices]).all() for v in values):
                        return "condition_formula_operands_unknown",set()
                    continue
                operands=[(slot["l"],slot["ls"])]
                if op not in ("rising","falling"):
                    operands.append((slot["r"],slot["rs"]))
                for source,shift in operands:
                    if source not in _ROLLING_GROUPS:continue
                    indices=relevant-shift
                    if op not in ("above","below"):
                        indices=np.concatenate((indices,indices-1))
                    if not np.isfinite(S[source][indices]).all():
                        return "condition_source_requires_warmup",set()
            hits=engine.eval_cond(S,enabled,B.n)
            return None,{int(B.e[i]) for i in relevant if hits[i]}
        finally:
            engine.BASE_TF=previous



def confirmed_monitor(state,now):
    """Non-executable, same-session broker receipt health for the run monitor."""
    local=now.astimezone(IST)
    events=state.get("markers")
    if not isinstance(events,list) or len(events)>4096:
        raise ValueError("broker fill timeline unavailable")
    timestamps=[]
    entries=exits=0
    for m in events:
        stamp=datetime.fromisoformat(m["timestamp"])
        if stamp.utcoffset() is None or stamp>=local or stamp.astimezone(IST).date()!=local.date():
            raise ValueError("broker fill timeline conflict")
        if m["kind"]=="entry":
            entries+=1
        elif m["kind"]=="exit":
            exits+=1
        else:
            raise ValueError("unknown broker marker")
        timestamps.append(stamp)
    return dict(open_legs=sum(leg["remaining_quantity"]>0 for leg in state["legs"]),
                pending_bindings=len(state["pending_bindings"]),entry_fill_markers=entries,
                exit_fill_markers=exits,broker_evidence_age_seconds=(
                    int((local-max(timestamps)).total_seconds()) if timestamps else None),
                stop_requested=state.get("stop_requested") is True,
                execution_eligible=False)

def project_confirmed_review(c,owner,run_id,state,samples,now,*,engine=None,spot_samples=None,_coordinate=None):
    """Owner-scoped, non-executable projection from the existing review gates."""
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("aware review clock required")
    if state["run_id"]!=str(run_id):raise ValueError("run review identity mismatch")
    base=dict(source="confirmed_run_exit_review",run_id=str(run_id),
              account_id=state["account_id"],session_day=state["session_day"],
              reviewed_at=now.isoformat(),execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason,candidates=[])
    observation_multicase=state.get("multicase_observation_only") is True
    if observation_multicase:
        from .multicase_coordination_review import safe_coordination_review
        base["coordination"]=safe_coordination_review(state,now)
    if observation_multicase and _coordinate is not None:return blocked("multicase_observation_only")
    status=review_scope(state,now)
    partial_readonly=observation_multicase and (status=="pending_reconciliation" or
        status=="awaiting_observation" and any(l["remaining_quantity"] for l in state["legs"]))
    if status and not partial_readonly:return blocked(status)
    # Resolve only the immutable revision retained on THIS run, never a public
    # strategy owned by another user or the newest edited revision.
    settings=q(c,"""SELECT l.settings FROM gb_private.strategy_runs r
        JOIN gb_private.strategy_library l ON l.owner_id=r.owner_id
          AND l.strategy_id=r.strategy_id AND l.revision_hash=r.strategy_revision
          AND l.instrument=r.instrument
        WHERE r.owner_id=:u AND r.run_id=:r AND r.execution_mode='live'""",
        u=owner,r=run_id).scalar()
    if settings is None:return blocked("saved_revision_unavailable")
    try:
        base["monitor"]=confirmed_monitor(state,now)
    except (TypeError,ValueError,KeyError,OverflowError):
        return blocked("broker_fill_timeline_conflict")
    try:
        if engine is None:
            builder=str(Path(__file__).resolve().parents[3]/"builder")
            if builder not in sys.path:sys.path.insert(0,builder)
            import algo_builder as engine
        if observation_multicase:
            from .pg_order_lifecycle import review_multicase_observation_exits
            result=review_multicase_observation_exits(c,owner,run_id,engine=engine,
                settings=settings,samples=samples,now=now,expected_state=state)
            return dict(result,source=base["source"],monitor=base["monitor"],coordination=base["coordination"])
        st,cases=_normalized_review_settings(engine,settings)
        if len(cases)!=1:return blocked("case_leg_mapping_unavailable")
        review_legs=state["legs"];plans=[]
        mixed=bool(state.get("basket_mixed_roll_enabled"))
        if state.get("first_roll_recorded") and not mixed:
            from .pg_order_lifecycle import _live_run
            plan=_live_run(c,owner,run_id)["snapshot"].get("_first_basket_roll")
            if not plan or not any(l["leg_id"]==plan["replacement_leg_id"] for l in review_legs):
                return blocked("roll_completion_required")
            plans=_live_run(c,owner,run_id)["snapshot"].get("_basket_roll_history",[])+[plan]
            closed={p["close_leg_id"] for p in plans}
            review_legs=[l for l in review_legs if l["leg_id"] not in closed]
        case=cases[0]
        reentry=state.get("basket_reentry_enabled",False)
        if reentry or mixed:
            from .pg_order_lifecycle import _live_run
            pin=_live_run(c,owner,run_id)["snapshot"]["_initial_basket_plan"]
            original={x["candidate_id"] for x in pin["mixed_roll_candidates" if mixed else "reentry_candidates"]}
            review_legs=[l for l in review_legs if l["leg_id"] in original]
        auto_hedge=bool(len(case["legs"])>1 and case["basket"].get("auto_hedge"))
        if not auto_hedge and len(case["legs"])!=len(review_legs):
            return blocked("case_leg_mapping_unavailable")
        conditional=any(x.get("on",True) for x in case["exit"])
        ordered=[]
        if auto_hedge:
            # The ledger validates the immutable auto-hedge candidate plan,
            # including generated protective legs absent from saved specs.
            ordered=review_legs
        pinned=False
        if state.get("confirmed_case_scope") is not None and not (plans or reentry or mixed or auto_hedge):
            try:order=pinned_static_case_order(state,st)
            except (ValueError,TypeError,KeyError,IndexError):return blocked("case_leg_mapping_unavailable")
            actual={l["leg_id"]:l for l in review_legs}
            ordered=[actual[lid] for lid in order]
            pinned=True
        for spec in ([] if auto_hedge or pinned else case["legs"]):
            matches=[l for l in review_legs if l["entry_side"]==spec["action"].lower()
                     and l["contract_identity"]["option_type"]==spec["opt"]]
            if len(matches)!=1 or matches[0] in ordered:
                return blocked("case_leg_mapping_unavailable")
            ordered.append(matches[0])
        entries=[datetime.fromisoformat(m["timestamp"]).astimezone(IST)
                 for m in state["markers"] if m["kind"]=="entry"]
        if not entries:return blocked("entry_time_unavailable")
        local=now.astimezone(IST)
        full_risk=False
        if plans:
            from .basket_close_coordination import roll_risk_enabled,roll_mark_schedule
            cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,case))
            full_risk=roll_risk_enabled(cfg,case)
        start=min(entries) if full_risk or reentry or mixed else max(entries)
        if start.date()!=local.date() or start>=local:return blocked("entry_time_unavailable")
        day=(local.date()-date(1970,1,1)).days*1440
        first=day+start.hour*60+start.minute+1
        cutoff=day+min(local.hour*60+local.minute,930)
        if first>=cutoff:return blocked("awaiting_completed_post_fill_bar")
        def series(leg):
            contract=leg["contract_identity"]
            key=(contract["exchange"],contract["groww_symbol"])
            rows=samples.get(key,[])
            selected={}
            for row in rows:
                if not isinstance(row,(tuple,list)) or len(row)!=6 or type(row[0]) is not int:
                    raise ValueError("invalid review sample")
                if first<=row[0]<cutoff:
                    if row[0] in selected:raise ValueError("duplicate review sample")
                    if any(type(val) not in (int,float) or not isfinite(val) or val<=0 for val in row[1:5]):
                        raise ValueError("invalid review OHLC")
                    o,h,l,c=row[1:5]
                    if h<max(o,l,c) or l>min(o,h,c):
                        raise ValueError("inconsistent review OHLC")
                    selected[row[0]]=(o,h,l,c)
            return selected
        signal_minutes=None
        if conditional and len(ordered)==1:
            if not st.get("general"):
                return blocked("condition_exit_evidence_required")
            contract=ordered[0]["contract_identity"]
            signal_rows=(spot_samples if st["general"]["chart"]=="spot" else
                         samples.get((contract["exchange"],contract["groww_symbol"])))
            error,signal_minutes=completed_condition_minutes(engine,st,case,signal_rows,day,first,cutoff)
            if error:return blocked(error)
        mark_legs=state["legs"] if mixed else ordered
        series_by_leg=[series(leg) for leg in mark_legs]
        if not full_risk and any(set(rows)!=set(range(first,cutoff)) for rows in series_by_leg):
            return blocked("incomplete_post_fill_bars")
        if len(ordered)==1:
            leg=ordered[0];rows=series_by_leg[0]
            single_bars=[(minute,*rows[minute]) for minute in range(first,cutoff)]
            result=review_confirmed_single_leg_exit(c,owner,run_id,UUID(leg["leg_id"]),
                engine=engine,settings=settings,contract=leg["contract_identity"],
                bars=single_bars,now=now,exit_signal_minutes=signal_minutes)
            context=dict(leg_id=UUID(leg["leg_id"]),contract=leg["contract_identity"],
                bars=single_bars,condition_samples=signal_rows if conditional else None)
            candidates=[dict(leg_id=leg["leg_id"],contract=leg["contract_identity"],
                side=result["side"],quantity=result["quantity"])] if result["state"]=="exit_signal_review" else []
            if candidates and "target_tag" in result:
                candidates[0].update(target_tag=result["target_tag"],target_quantity=result["target_quantity"])
        else:
            keys=[(l["contract_identity"]["exchange"],l["contract_identity"]["groww_symbol"]) for l in mark_legs]
            if full_risk:
                schedule=roll_mark_schedule(state,plans,first,cutoff)
                all_series={l["leg_id"]:series(l) for l in state["legs"]}
                marks=[]
                for minute,(legs,_) in schedule.items():
                    if any(minute not in all_series[l["leg_id"]] for l in legs):
                        return blocked("incomplete_post_fill_bars")
                    marks.append((minute,{(l["contract_identity"]["exchange"],l["contract_identity"]["groww_symbol"]):
                        all_series[l["leg_id"]][minute][3] for l in legs}))
            else:
                marks=[(minute,{key:rows[minute][3] for key,rows in zip(keys,series_by_leg)})
                       for minute in range(first,cutoff)]
            leg_samples={key:[(minute,*row) for minute,row in sorted(rows.items())]
                         for key,rows in zip(keys,series_by_leg)}
            result=review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,
                leg_ids=[UUID(l["leg_id"]) for l in ordered],bars=marks,now=now,
                spot_samples=spot_samples,leg_samples=leg_samples)
            context=dict(leg_ids=[UUID(l["leg_id"]) for l in ordered],bars=marks,
                leg_samples=leg_samples,spot_samples=spot_samples)
            candidates=result["legs"]
            if result["state"]=="basket_reentry_signal_review":candidates=[result["reentry"]]
    except (ImportError,ValueError,TypeError,KeyError,OverflowError):
        return blocked("review_evidence_unavailable")
    # Only the trusted host coordinator may reuse these validated private
    # inputs. Browser projections remain non-mutating. Reservation exceptions
    # must propagate outside the evidence-validation catch to roll back writes.
    if _coordinate is not None:
        return _coordinate(result,settings,engine,context)
    # Expose only the evaluator's actual-position decision, no threshold price
    # represented as an executable order price, and no stored private settings.
    fields={k:result[k] for k in ("reason","trigger_minute","historical_trigger","completed_rolls") if k in result}
    if result["state"]=="basket_adjustment_signal_review":
        fields.update(adjustment_leg_id=result["adjustment_leg_id"],
                      adjustment_quantity=result["adjustment_quantity"])

    provenance=(("completed_session_bars" if conditional else "not_required") if len(ordered)==1
                else result.get("condition_evidence","unavailable" if conditional else "not_required"))
    return dict(base,state=result["state"],condition_evidence=provenance,candidates=[
        {**{k:x[k] for k in ("leg_id","side","quantity","target_tag","target_quantity") if k in x},
         "symbol":x["contract"]["trading_symbol"]} for x in candidates],**fields)


def review_confirmed_basket_replacement(c,owner,run_id,*,engine,settings,leg_ids,bars,
                                        now,spot_samples,dataset,route,leg_samples=None):
    """Trusted-host historical next-open roll selection, never a reservation.

    Reuses the confirmed first-roll decision and strict Paper candidate window.
    A completed following bar proves a model selection only; its open is
    already historical and is never returned as an executable limit or fill.
    """
    from math import isfinite
    from .pg_order_lifecycle import _live_run,read_live_run_state
    _live_run(c,owner,run_id)
    base=dict(run_id=str(run_id),source="confirmed_basket_replacement_review",
              execution_eligible=False,live_orders_enabled=False)
    def blocked(reason):return dict(base,state=reason)
    saved_route=q(c,"""SELECT route_binding FROM gb_private.strategy_runs
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
        u=owner,r=run_id).scalar()
    if saved_route is None or route!=saved_route:return blocked("route_binding_changed")
    review=review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,
        leg_ids=leg_ids,bars=bars,now=now,spot_samples=spot_samples,leg_samples=leg_samples)
    if review["state"]!="basket_adjustment_signal_review":return blocked(review["state"])
    local=now.astimezone(IST)
    day=(local.date()-date(1970,1,1)).days*1440
    cutoff=day+min(local.hour*60+local.minute,930)
    minute=review["trigger_minute"]+1
    if minute>=cutoff:return blocked("awaiting_completed_replacement_bar")
    if minute!=cutoff-1:return blocked("historical_replacement_requires_replay")
    if getattr(dataset,"_strict_paper",False) is not True or getattr(dataset,"base",None)!=1:
        return blocked("strict_bound_dataset_required")
    st,cases=_normalized_review_settings(engine,settings)
    cfg=engine.sell_norm(engine.unified_to_sell_cfg(st,cases[0]))
    if minute>=day+engine.hm(cfg["exit"]["time"]):
        return blocked("replacement_window_expired")
    if cfg["entry"].get("end_time") and minute>day+engine.entry_window_minute(cfg["entry"]["end_time"]):
        return blocked("replacement_window_expired")
    from .basket_close_coordination import roll_risk_enabled
    mixed=bool(cfg["rules"]["adjust"] and (cfg["rules"]["reentry_max"] or any(
        l["sl"] or l["tp"] or l["be"] or l["trail"] or l["tg"].get("on") for l in cfg["legs"])))
    if roll_risk_enabled(cfg,cases[0]) or mixed:
        risk=review_confirmed_basket_exit(c,owner,run_id,engine=engine,settings=settings,
            leg_ids=leg_ids,bars=bars,now=now,spot_samples=spot_samples,leg_samples=leg_samples,_risk_only=True)
        if risk["state"]!="awaiting_basket_exit_signal":return blocked(risk["state"])
    state=read_live_run_state(c,owner,run_id)
    time_stop=int(float(cases[0].get("time_stop",0) or 0))
    if time_stop>0:
        entry=min(datetime.fromisoformat(m["timestamp"]).astimezone(IST)
                  for m in state["markers"] if m["kind"]=="entry")
        if minute>=day+entry.hour*60+entry.minute+time_stop:
            return blocked("replacement_window_expired")
    leg=next(x for x in state["legs"] if x["leg_id"]==review["adjustment_leg_id"])
    contract=leg["contract_identity"]
    try:
        times=[int(t) for t in dataset.t if t>=day+555]
        if times!=list(range(day+555,cutoff)):return blocked("replacement_spot_history_incomplete")
        index=int(engine.np.searchsorted(dataset.t,minute))
        spot=float(dataset.o[index])
        if not isfinite(spot) or spot<=0:return blocked("replacement_spot_history_incomplete")
        if (not isinstance(spot_samples,(tuple,list)) or len(spot_samples)!=len(times)
                or any(len(row)!=6 or row[0]!=t or float(row[1])!=float(dataset.o[index-len(times)+1+i])
                       or float(row[4])!=float(dataset.c[index-len(times)+1+i])
                       for i,(row,t) in enumerate(zip(spot_samples,times)))):
            return blocked("replacement_spot_history_incomplete")
        expiry=engine.day_int(contract["expiry"]);typ=contract["option_type"]
        strike=float(contract["strike"])
        # Current open and completed closes must match the same dataset used
        # by the confirmed review. No missing old-leg series can be ignored.
        for actual in state["legs"]:
            ident=actual["contract_identity"]
            key=(ident["exchange"],ident["groww_symbol"])
            option=(engine.day_int(ident["expiry"]),ident["option_type"],float(ident["strike"]))
            relevant=[(t,marks[key]) for t,marks in bars if key in marks]
            if not relevant:continue
            series=dataset.opt[option]
            for t,mark in relevant:
                ix=int(engine.np.searchsorted(series[0],t))
                if ix>=len(series[0]) or int(series[0][ix])!=t or float(series[4][ix])!=float(mark):
                    return blocked("replacement_mark_series_mismatch")
        if (expiry,typ) not in dataset._basket_catalog_strikes:
            return blocked("replacement_catalog_unavailable")
        allowed=lambda k:(not cfg["rules"]["auto_hedge"] or
                          (k<=strike if typ=="CE" else k>=strike))
        candidates=engine.basket_exact_candidates(dataset,expiry,typ,minute,spot,
                                                   cfg["rules"]["adjust_search_steps"],allowed)
        choice=engine.basket_roll_choice(candidates,review["adjustment_target_premium"])
        if choice is None or choice[0]==strike:return blocked("no_distinct_replacement")
        new_strike=choice[0]
        lot=dataset.opt_contract_lot.get((expiry,typ,new_strike))
        if type(lot) is not int or lot<=0 or leg["remaining_quantity"]%lot:
            return blocked("replacement_lot_mismatch")
    except (AttributeError,IndexError,KeyError,TypeError,ValueError,OverflowError):
        return blocked("replacement_evidence_unavailable")
    return dict(base,state="basket_replacement_model_review",trigger_minute=review["trigger_minute"],
        selection_minute=minute,close_leg_id=leg["leg_id"],quantity=leg["remaining_quantity"],
        replacement=dict(expiry=contract["expiry"],option_type=typ,strike=new_strike,
                         side=leg["entry_side"],lot_size=lot),
        historical_selection=True)

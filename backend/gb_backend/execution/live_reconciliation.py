"""Bounded server-owned recovery of saved Live references and Paper checkpoints.

No order mutations, no browser sessions, no secret storage, no implicit provider
fallback. Explicit service configuration enables this worker; all existing
Live execution gates remain unchanged. PostgreSQL is the durable source.
"""
from datetime import datetime,timezone
from threading import Event,Lock,Thread,current_thread
from time import monotonic
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from groww_paper_candles import IST
from .pg_order_lifecycle import next_pending_live_attempt


def next_live_review_run(c,owner,day,after=None,*,include_empty=False):
    """Bounded exact stopped run selection. Pending orders stay with reconciliation."""
    row=c.execute(text("""SELECT r.run_id FROM gb_private.strategy_runs r
        WHERE r.owner_id=:u AND r.execution_mode='live' AND r.status='interrupted'
          AND r.stop_requested AND r.snapshot->>'source'='live_observation_only'
          AND r.snapshot->>'session_day'=:day
          AND (:empty OR EXISTS (SELECT 1 FROM gb_private.broker_run_attempts a
            WHERE a.owner_id=r.owner_id AND a.run_id=r.run_id))
          AND NOT EXISTS (
            SELECT 1 FROM gb_private.broker_run_attempts a LEFT JOIN LATERAL (
              SELECT observation FROM gb_private.broker_order_observations
              WHERE owner_id=a.owner_id AND binding_id=a.attempt_id
              ORDER BY version DESC LIMIT 1
            ) o ON true WHERE a.owner_id=r.owner_id AND a.run_id=r.run_id
              AND (o.observation IS NULL OR o.observation->>'state' NOT IN ('filled','cancelled','rejected')))
        ORDER BY CASE WHEN CAST(:after AS uuid) IS NULL OR r.run_id>CAST(:after AS uuid)
                      THEN 0 ELSE 1 END,r.run_id LIMIT 1"""),
        dict(u=owner,day=day.isoformat(),after=after,empty=include_empty)).scalar()
    return row


def _saved_action_scope(c,owner,run_id,route):
    """Resolve the owner, immutable revision, route and evidence under one lock."""
    from .pg_order_lifecycle import _live_run,q,read_live_run_state,_review_evidence_digest
    run=_live_run(c,owner,run_id)
    row=q(c,"""SELECT r.version,r.route_binding,l.settings
        FROM gb_private.strategy_runs r LEFT JOIN gb_private.strategy_library l
          ON l.owner_id=r.owner_id AND l.strategy_id=r.strategy_id
          AND l.revision_hash=r.strategy_revision AND l.instrument=r.instrument
        WHERE r.owner_id=:u AND r.run_id=:r AND r.execution_mode='live'""",
        u=owner,r=run_id).mappings().first()
    if row is None or row["route_binding"]!=route:raise Denied("route_binding_changed")
    state=read_live_run_state(c,owner,run_id)
    fence=(row["version"],_review_evidence_digest(state))
    return run,row["settings"],state,fence


def reserve_next_saved_live_action(c,owner,run_id,*,engine,route,now,catalog,
                                   samples,spot_samples=None,dataset=None,contracts=None,
                                   limit_evidence=None,closed_rule_observations=None):
    """Trusted-host next-action coordination for the existing stopped run ledger.

    Empty limit evidence previews the exact candidate without a reservation.
    No browser strategy, leg IDs, guessed price, transport or active-run
    authorization. All actual rule decisions stay in the canonical evaluators.
    """
    from .pg_order_lifecycle import _normalized_review_settings
    from .strategy_model_orders import reserve_initial_live_entry
    from .basket_close_coordination import (reserve_basket_recovery_close,
        reserve_single_leg_close,reserve_next_basket_close,reserve_first_basket_roll,
        reserve_basket_reentry)
    from .confirmed_run_review import project_confirmed_review
    if not all(isinstance(v,UUID) for v in (owner,run_id)) or not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid saved action scope")
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(status,**extra):return dict(base,state=status,**extra)
    try:run,settings,state,_=_saved_action_scope(c,owner,run_id,route)
    except Denied as exc:
        if str(exc)=="route_binding_changed":return result("route_binding_changed")
        raise
    # Explicitly fence stopped multicase observation ledgers BEFORE any
    # recovery, order preview, quote or reservation path. Never promote a
    # stopped observation run or override the active one-case contract.
    if state.get("multicase_observation_only") is True:
        from .multicase_coordination_review import safe_coordination_review
        return result("multicase_observation_only",coordination=safe_coordination_review(state,now),candidates=[])
    local=now.astimezone(IST);minute=local.hour*60+local.minute
    if local.date().isoformat()!=state["session_day"]:return result("session_changed")
    if state["pending_bindings"]:return result("pending_reconciliation",pending_bindings=state["pending_bindings"])
    if not 555<=minute<930:
        if not (state.get("basket_abort_requested") and run["snapshot"].get("_certified_execution_provider")=="kotak"):
            return result("outside_regular_session")
        from .kotak_recovery_policy import durable_recovery_window
        if not durable_recovery_window(c,owner,run_id,now):return result("outside_reviewed_recovery_session")
    common=dict(now=now,catalog=catalog,limit_evidence=limit_evidence)
    if state.get("basket_abort_requested"):
        return reserve_basket_recovery_close(c,owner,run_id,**common)
    if settings is None:return result("saved_revision_unavailable")
    st,cases=_normalized_review_settings(engine,settings)
    if len(cases)!=1:return result("one_case_required")
    case=cases[0];snap=run["snapshot"]
    initial=snap.get("_initial_basket_plan")
    expected=len(case["legs"])
    if expected>1 and case["basket"].get("auto_hedge"):expected=4
    if initial is not None and initial.get("total_legs",expected)!=expected:
        return result("initial_plan_scope_conflict")
    if not state["recorded_attempts"] or initial is not None and len(state["legs"])<expected:
        if dataset is None or contracts is None:return result("entry_dataset_required")
        return reserve_initial_live_entry(c,owner,run_id,engine=engine,dataset=dataset,
            route=route,contracts=contracts,closed_rule_observations=closed_rule_observations,**common)
    roll=snap.get("_first_basket_roll")
    if roll and not any(l["leg_id"]==roll["replacement_leg_id"] for l in state["legs"]):
        # A pinned close must be terminal before its original replacement.
        # The existing roll recovery code checks exact fill chronology and
        # the decision window without recomputing another contract.
        return reserve_first_basket_roll(c,owner,run_id,engine=engine,settings=settings,
            leg_ids=[],bars=[],leg_samples=None,spot_samples=spot_samples,dataset=dataset,
            route=route,**common)

    def coordinate(review,revision,model,context):
        args=dict(engine=model,settings=revision,**context,**common)
        decision=review["state"]
        if decision=="exit_signal_review":
            return reserve_single_leg_close(c,owner,run_id,**args)
        if decision=="basket_exit_signal_review":
            return reserve_next_basket_close(c,owner,run_id,**args)
        if decision=="basket_reentry_signal_review":
            return reserve_basket_reentry(c,owner,run_id,route=route,**args)
        if decision=="basket_adjustment_signal_review":
            if dataset is None:return result("replacement_dataset_required")
            return reserve_first_basket_roll(c,owner,run_id,dataset=dataset,route=route,
                advance=bool(roll),**args)
        return result(decision)
    return project_confirmed_review(c,owner,run_id,state,samples,now,engine=engine,
        spot_samples=spot_samples,_coordinate=coordinate)


def coordinate_saved_live_action(workspace,owner,run_id,*,clock,read_limit,engine,
                                 route,catalog,samples,spot_samples=None,dataset=None,contracts=None,
                                 expected_fence=None,expected_minute=None):
    """One two-phase server reservation cycle; no broker mutation.

    The host supplies the pinned market bundle and independent execution
    account quote reader. Never keep a database transaction open during
    provider I/O. A changed run version, observation, route or minute aborts
    the candidate rather than sending/repricing a stale decision.
    """
    from copy import deepcopy
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    def result(status):return dict(base,state=status)
    def tick():
        value=clock()
        if not isinstance(value,datetime) or value.utcoffset() is None:raise ValueError("aware action clock required")
        return value
    inputs=dict(engine=engine,route=route,catalog=catalog,samples=samples,
        spot_samples=spot_samples,dataset=dataset,contracts=contracts)
    with workspace(owner) as c:
        _,_,state,fence=_saved_action_scope(c,owner,run_id,route)
        # Sample the decision clock only after the owner ledger lock is held.
        now=tick()
        if expected_fence is not None and expected_fence!=fence:return result("execution_evidence_changed")
        if expected_minute is not None and expected_minute!=_minute(now):return result("decision_window_changed")
        preview=reserve_next_saved_live_action(c,owner,run_id,now=now,**inputs)
    if preview["state"]!="fresh_execution_limit_required":return preview
    candidate=preview.get("candidate")
    if not isinstance(candidate,dict):return result("candidate_scope_unavailable")
    try:
        evidence=read_limit(owner,UUID(state["account_id"]),deepcopy(candidate))
    except (Denied,ValueError):
        return result("execution_limit_unavailable")
    after=tick()
    if after<now or after.astimezone(IST).replace(second=0,microsecond=0)!=now.astimezone(IST).replace(second=0,microsecond=0):
        return result("decision_window_changed")
    with workspace(owner) as c:
        try:_,_,_,current=_saved_action_scope(c,owner,run_id,route)
        except Denied as exc:
            if str(exc)=="route_binding_changed":return result("route_binding_changed")
            raise
        if current!=fence:return result("execution_evidence_changed")
        # Owner lock contention and decision recomputation can both outlast
        # the observed minute/quote. Never reserve using the pre-lock clock.
        stamp=evidence.get("observed_at") if isinstance(evidence,dict) else None
        def check_clock(current_time,lower_bound):
            if current_time<lower_bound or _minute(current_time)!=_minute(now):
                return "decision_window_changed"
            if (not isinstance(stamp,datetime) or stamp.utcoffset() is None
                    or not 0<=(current_time-stamp).total_seconds()<=5):
                return "stale_or_mismatched_execution_limit"
            return None
        locked=tick()
        blocker=check_clock(locked,after)
        if blocker:return result(blocker)
        checked=reserve_next_saved_live_action(c,owner,run_id,now=locked,**inputs)
        if checked["state"]!="fresh_execution_limit_required" or checked.get("candidate")!=candidate:
            return result("execution_decision_changed")
        ready=tick()
        blocker=check_clock(ready,locked)
        if blocker:return result(blocker)
        return reserve_next_saved_live_action(c,owner,run_id,now=ready,
            limit_evidence=evidence,**inputs)



def _saved_market_scope(c,owner,run_id):
    from .pg_order_lifecycle import q
    row=q(c,"""SELECT instrument,route_binding,dataset_digest,snapshot->'chart_only' AS chart_only FROM gb_private.strategy_runs
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",u=owner,r=run_id).mappings().first()
    if row is None:raise Denied("not_found")
    run,settings,state,fence=_saved_action_scope(c,owner,run_id,row["route_binding"])
    return dict(row),settings,state,fence


def _bound_live_data(auth,c,owner,route):
    """Reuse the existing exact-account Paper binding, with no provider fallback."""
    role=route["source_role"]
    mid=UUID(route["data_account_id" if role=="primary" else "backup_account_id"])
    override=({k:route[k] for k in ("data_account_id","backup_account_id","execution_account_id")}
              if route["scope"]=="temporary_override" else None)
    ucc,envelope,issued,status,binding=auth._paper_route_selection(
        c,owner,mid,route["revision"],role,override)
    if binding!=route:raise Denied("route_binding_changed")
    return mid,ucc,envelope,issued


def _minute(now):
    from datetime import date
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("aware supervisor clock required")
    local=now.astimezone(IST)
    return (local.date()-date(1970,1,1)).days*1440+local.hour*60+local.minute



def register_saved_live_supervisor(auth,owner,run_id,*,strategy_id,strategy_revision,route,
                                   active=False,session_token=None,chart_only=False):
    """Trusted-host registration of an explicitly selected review-only run.

    This uses the same active owner-owned strategy library selection and
    PostgreSQL warmup as Paper. It does not activate a broker, reserve an
    order or turn an existing Paper position into a Live order.
    """
    from gb_backend.strategy.pg_paper_start import selected_template
    from .pg_order_lifecycle import register_live_observation_run,_normalized_review_settings
    from .live_dispatch import active_execution_adapter,live_runtime_available
    from gb_backend.strategy.pg_strategy_library import lock_active_revision
    if type(active) is not bool or type(chart_only) is not bool or (active and chart_only):
        raise ValueError("invalid live run mode")
    if chart_only and session_token is None:raise Denied("authentication_required")
    if active and (session_token is None or not live_runtime_available(auth)):raise Denied("live_mutations_disabled")
    if not all(isinstance(x,UUID) for x in (owner,run_id,strategy_id)):
        raise ValueError("invalid supervisor registration")
    now=auth.groww_sessions.clock()
    session_day=now.astimezone(IST).date()
    if session_day.weekday()>=5 or _minute(now)%1440>=930:
        raise Denied("market_session_closed")
    with auth.paper_worker_workspace(owner) as c:
        template=selected_template(c,owner,str(strategy_id),str(strategy_id),strategy_revision)
        binding=_bound_live_data(auth,c,owner,route)
    loader=getattr(auth,"paper_warmup",None)
    if not callable(loader):raise Denied("warmup_unavailable")
    engine,warmup=loader(template["instrument"])
    digest=engine.replay_dataset_digest(warmup)
    if active:
        st,cases=_normalized_review_settings(engine,template["settings"])
        if len(cases)!=1:raise Denied("one_case_required")
        if st["general"]["size_mode"]!="fixed":raise Denied("fixed_size_required")
    from contextlib import contextmanager
    @contextmanager
    def registration_scope():
        if session_token is None:
            with auth.paper_worker_workspace(owner) as c:yield c
        else:
            with auth.workspace(session_token) as (c,principal):
                if principal!=owner:raise Denied("not_found")
                yield c
    with registration_scope() as c:
        if active and not live_runtime_available(auth):raise Denied("live_mutations_disabled")
        if active or chart_only:
            lock_active_revision(c,owner,strategy_id,strategy_revision,instrument=template["instrument"])
        latest=selected_template(c,owner,str(strategy_id),str(strategy_id),strategy_revision)
        if latest!=template or _bound_live_data(auth,c,owner,route)!=binding:
            raise Denied("stale_or_missing")
        after=auth.groww_sessions.clock()
        if after<now or after.astimezone(IST).date()!=session_day or _minute(after)%1440>=930:
            raise Denied("session_changed")
        authority={}
        if active and route.get("providers",{}).get("execution_account_id")=="kotak":
            def verify_executor(connection,actor,account,provider):
                if actor!=owner or provider!="kotak":
                    return False
                supplied={"execution_account_id":account,"route_binding":route}
                if _active_execution_provider(connection,actor,supplied)!="kotak":
                    return False
                adapter=active_execution_adapter(auth,actor,provider)
                check=getattr(adapter,"require_saved_session",None)
                if not callable(check):return False
                check(connection,account)
                return True
            authority["verify_active_execution"]=verify_executor
        registered=register_live_observation_run(c,owner,run_id,strategy_id=strategy_id,
            strategy_revision=strategy_revision,dataset_digest=digest,
            instrument=template["instrument"],name=template["name"],route=route,
            session_day=session_day.isoformat(),active=active,chart_only=chart_only,**authority)
        if active and route.get("providers",{}).get("execution_account_id")=="kotak":
            pin=getattr(auth,"pin_kotak_recovery_grant",None)
            if not callable(pin):raise Denied("kotak_recovery_grant_required")
            # Same owner-lock registration transaction; no run or grant survives
            # a failed reviewed horizon, exact binding or expired entry check.
            pin(c,owner,run_id,dict(template,settings=st))
        return registered


def prepare_saved_live_bundle(auth,owner,run_id,now,*,audit_market_scope=None):
    """Build a complete same-minute input with the very same Paper feed and builder.

    The original route, warmup digest, historical contracts and session must
    remain exact. No credential, settings or model price is returned to a
    browser. The owner lock is released before catalog/candle IO.
    """
    from .pg_order_lifecycle import _normalized_review_settings
    if not all(isinstance(x,UUID) for x in (owner,run_id)):raise ValueError("invalid saved run scope")
    minute=_minute(now)
    if not 555<minute%1440<930:raise Denied("outside_regular_session")
    with auth.paper_worker_workspace(owner) as c:
        row,settings,state,fence=_saved_market_scope(c,owner,run_id)
        if settings is None:raise Denied("saved_revision_unavailable")
        if state["session_day"]!=now.astimezone(IST).date().isoformat():raise Denied("session_changed")
        if state["pending_bindings"]:raise Denied("pending_reconciliation")
        binding=_bound_live_data(auth,c,owner,row["route_binding"])
    loader=getattr(auth,"paper_warmup",None)
    if not callable(loader):raise Denied("warmup_unavailable")
    engine,warmup=loader(row["instrument"])
    if engine.replay_dataset_digest(warmup)!=row["dataset_digest"]:
        raise Denied("warmup_digest_changed")
    st,cases=_normalized_review_settings(engine,settings)
    if len(cases)!=1:raise Denied("one_case_required")
    mid,ucc,envelope,issued=binding
    credentials=auth._bound_paper_credentials(owner,mid,ucc,envelope,issued)
    feed=auth._make_bound_paper_feed(owner,mid,issued,credentials)
    if getattr(feed,"strict_complete",False) is not True:raise Denied("strict_bound_dataset_required")
    ls=engine.LiveState(feed,row["instrument"],3,int(st["general"]["min_dte"]))
    ls.slot={"stop":False}
    ls.basket_offsets=engine.bound_basket_offsets(st)
    ls.basket_dynamic=engine.bound_basket_dynamic(st)
    ls.expiry_count=2 if any(exp=="next" for _,_,exp in ls.basket_offsets+ls.basket_dynamic) else 1
    feed.set_minute(minute)
    ls.pick_expiry(minute//1440)
    # Retain all historical generations, including already closed contracts:
    # replay must not substitute a different strike or drop old target fills.
    hold=set()
    for leg in state["legs"]:
        contract=leg["contract_identity"]
        key=ls.contract_key(contract["option_type"],float(contract["strike"]),contract["expiry"])
        if ls.contracts.get(key)!=(contract["groww_symbol"],contract["lot_size"]):
            raise Denied("saved_contract_mapping_changed")
        hold.add(key)
    ls.hold_keys=hold
    if not ls.refresh(minute):raise Denied("completed_market_bars_unavailable")
    if any(r[5] is None for r in ls.spot) and engine.paper_needs_spot_volume(st):
        raise Denied("required_spot_volume_unavailable")
    dataset=ls.build(warmup,minute)
    opening=minute-minute%1440+555
    spot=[tuple(r) for r in ls.spot if opening<=r[0]<minute]
    expected=list(range(opening,minute))
    if [r[0] for r in spot]!=expected:raise Denied("entry_history_incomplete")
    samples={}
    for key,rows in ls.opt.items():
        symbol,_=ls.contracts[key]
        series=[tuple(r) for r in rows if opening<=r[0]<minute]
        if [r[0] for r in series]!=expected:raise Denied("option_history_incomplete")
        samples[(feed.exchange,symbol)]=series
    if not feed.has_token():raise Denied("connect_saved_broker_first")
    after=auth.groww_sessions.clock()
    if after<now or _minute(after)!=minute:raise Denied("decision_window_changed")
    with auth.paper_worker_workspace(owner) as c:
        latest,_,_,current=_saved_market_scope(c,owner,run_id)
        if latest!=row or current!=fence:raise Denied("execution_evidence_changed")
        if _bound_live_data(auth,c,owner,row["route_binding"])!=binding:raise Denied("stale_or_missing")
    if type(audit_market_scope) is dict and st["general"]["chart"]=="spot":
        from hashlib import sha256
        try:instrument=feed.spot_identity()
        except (AttributeError,ValueError,KeyError,TypeError):instrument=None
        if isinstance(instrument,dict) and isinstance(issued,bytes):
            audit_market_scope.update(route=row["route_binding"],spot=instrument,
                                      route_generation=sha256(issued+run_id.bytes).hexdigest(),
                                      observed_minute=minute,completed_minutes=expected)
    return dict(engine=engine,route=row["route_binding"],catalog=feed.catalog,
        samples=samples,spot_samples=spot,dataset=dataset,contracts=feed.mapping["options"]),fence,minute


def supervise_saved_live_run(auth,owner,run_id):
    """Actual server-owned decision cycle, independent of browser login.

    Production deliberately operates in review-only mode. Pending exact
    references are observed first; a settled run uses the full shared feed
    and coordinator (including a pristine initial-entry candidate). Never
    reserve an unattended order which cannot legally be dispatched.
    """
    from .pg_order_lifecycle import record_live_review_checkpoint
    clock=auth.groww_sessions.clock
    now=clock()
    with auth.paper_worker_workspace(owner) as c:
        row,settings,state,fence=_saved_market_scope(c,owner,run_id)
    base=dict(run_id=str(run_id),execution_eligible=False,live_orders_enabled=False)
    # Registration validates this immutable route against the saved accounts.
    # A Kotak observation must never call the Groww-only read/recovery methods.
    is_kotak=(row["route_binding"].get("providers",{}).get("execution_account_id")=="kotak")
    if state["session_day"]!=now.astimezone(IST).date().isoformat():
        return dict(base,state="session_changed")
    if state["pending_bindings"]:
        # Poll only a retained reference, never POST again.
        attempt=UUID(state["pending_bindings"][0])
        if is_kotak:
            from gb_backend.workspace.kotak import recover_kotak_saved_strategy_attempt
            try:recover_kotak_saved_strategy_attempt(auth,owner,run_id,attempt,clock=clock)
            except (Denied,ValueError):return dict(base,state="kotak_read_only_pending_reconciliation")
        else:
            auth.reconcile_saved_live_attempt(owner,run_id,attempt)
        return dict(base,state="pending_reconciliation_observed")
    audit_market_scope={}
    try:
        bundle,sampled,sample_minute=prepare_saved_live_bundle(auth,owner,run_id,now,audit_market_scope=audit_market_scope)
    except Denied as exc:
        decision=str(exc)
        if decision not in ("outside_regular_session","saved_revision_unavailable","session_changed",
                "pending_reconciliation","warmup_unavailable","warmup_digest_changed","one_case_required",
                "strict_bound_dataset_required","saved_contract_mapping_changed","completed_market_bars_unavailable",
                "required_spot_volume_unavailable","entry_history_incomplete","option_history_incomplete",
                "connect_saved_broker_first","decision_window_changed","execution_evidence_changed",
                "route_binding_changed","stale_or_missing"):
            decision="market_bundle_unavailable"
        bundle=None
    except (ValueError,KeyError,TypeError,OverflowError):
        bundle=None;decision="market_bundle_unavailable"
    after=clock()
    with auth.paper_worker_workspace(owner) as c:
        latest,_,current,version=_saved_market_scope(c,owner,run_id)
        if latest!=row or version!=fence:return dict(base,state="execution_evidence_changed")
        if after<now or after.astimezone(IST).date().isoformat()!=state["session_day"]:
            return dict(base,state="session_changed")
        count=0;closed_rules=[]
        if bundle is not None:
            if sampled!=fence or _minute(after)!=sample_minute:
                return dict(base,state="decision_window_changed")
            if row.get("chart_only") is True:
                # Browser-created observation runs never enter any reservation
                # or execution coordinator. Ignore modeled trades entirely.
                action={}
                decision="builder_signal_unavailable"
                if audit_market_scope and not current["recorded_attempts"] and not current["legs"]:
                    try:
                        from .pg_order_lifecycle import _normalized_review_settings
                        revision,_=_normalized_review_settings(bundle["engine"],settings)
                        bundle["engine"].paper_eval(bundle["dataset"],revision,sample_minute,
                            closed_rule_observations=closed_rules)
                    except (ValueError,KeyError,TypeError,OverflowError,IndexError):
                        pass
                    if closed_rules:decision="builder_entry_observed"
            else:
                action=reserve_next_saved_live_action(c,owner,run_id,now=after,
                    closed_rule_observations=closed_rules if audit_market_scope else None,**bundle)
                if action["state"]=="reserved_for_review":
                    raise ValueError("read-only supervisor cannot reserve an order")
                count=int(action["state"]=="fresh_execution_limit_required" and isinstance(action.get("candidate"),dict))
                decision=("kotak_candidate_needs_execution_preflight" if is_kotak else "candidate_ready") if count else action["state"]
        review=dict(base,account_id=current["account_id"],session_day=current["session_day"],
            state=decision,reviewed_at=after.isoformat(),candidates=[{} for _ in range(count)])
        if audit_market_scope and (closed_rules or row.get("chart_only") is True):
            review["_builder_signal_audit"]=dict(audit_market_scope,events=[list(e) for e in closed_rules])
        # Optional actual execution-account preflight runs outside owner lock.
        # Never persist quote prices, margins, or a reservation in this cycle.
        candidate=action.get("candidate") if bundle is not None and count else None
        bound_reader=getattr(auth,"read_approved_kotak_strategy_terms",None) if is_kotak else None
        diagnostic=(getattr(auth,"live_execution_preflight",False) is True and candidate is not None
                    and (not is_kotak or callable(bound_reader)))
        if not diagnostic:
            if not record_live_review_checkpoint(c,owner,run_id,current,review):
                return dict(base,state="execution_evidence_changed")
            return dict(base,state=decision,candidate_count=count)
    try:
        if is_kotak:
            from .kotak_readiness import review_saved_kotak_strategy_candidate
            account=UUID(current["account_id"])
            terms=bound_reader(owner,account,run_id,candidate)
            if (not isinstance(terms,dict) or terms.get("side")!=candidate["side"]
                    or type(terms.get("quantity")) is not int or terms["quantity"]!=candidate["quantity"]):
                raise ValueError("unexpected Kotak strategy terms")
            evidence=review_saved_kotak_strategy_candidate(auth,owner,run_id,
                canonical_contract=candidate["contract"],terms=terms,clock=clock)
            if (evidence.get("account_id")!=str(account) or evidence.get("execution_eligible") is not False
                    or evidence.get("live_orders_enabled") is not False or not isinstance(evidence.get("risk"),dict)):
                raise ValueError("Kotak preflight scope mismatch")
            risk=evidence["risk"]
        else:
            evidence=auth.read_saved_execution_preflight(owner,run_id,candidate)
            expected={k:v for k,v in candidate["contract"].items() if k!="data_provider"}
            if (evidence.get("account_id")!=current["account_id"] or evidence.get("contract")!=expected
                    or evidence.get("side")!=candidate["side"] or evidence.get("quantity")!=candidate["quantity"]
                    or evidence.get("execution_eligible") is not False or evidence.get("live_orders_enabled") is not False
                    or evidence.get("margin_pass") is not True):
                raise ValueError("preflight scope mismatch")
            risk=evidence.get("account_risk")
        decision=("account_risk_observed" if risk.get("blockers")==[] else "account_risk_blocked") if isinstance(risk,dict) else "quote_margin_observed"
    except (Denied,ValueError,KeyError,TypeError):
        decision="execution_preflight_unavailable"
    checked=clock()
    with auth.paper_worker_workspace(owner) as c:
        latest,_,fresh,version=_saved_market_scope(c,owner,run_id)
        if latest!=row or version!=fence or fresh!=current:
            return dict(base,state="execution_evidence_changed")
        if checked<after or _minute(checked)!=sample_minute:
            return dict(base,state="decision_window_changed")
        review.update(state=decision,reviewed_at=checked.isoformat())
        if not record_live_review_checkpoint(c,owner,run_id,fresh,review):
            return dict(base,state="execution_evidence_changed")
    return dict(base,state=decision,candidate_count=count)


def _drive_certification_cycle(workspace,owner,run_id,*,clock,bundle,read_limit,
                               submit_fixture,reconcile,dispatch_reserved=None,
                               expected_fence=None,expected_minute=None):
    """Shared reservation/dispatch cycle for fixtures and certified active runs.

    A pending reference always wins over a new decision. Unknown submissions
    are never retried. Active callers use the separately authorized dispatcher.
    """
    from .pg_order_lifecycle import read_live_run_state,read_live_attempt
    from .live_dispatch import dispatch_state,_dispatch_once
    base=dict(run_id=str(run_id),live_orders_enabled=False,execution_eligible=False)
    with workspace(owner) as c:
        state=read_live_run_state(c,owner,run_id)
        pending=state["pending_bindings"]
    if pending:
        reconcile(owner,run_id,UUID(pending[0]))
        return dict(base,state="reconciliation_observed")
    start=clock()
    quote_stamp=None
    def quote(*args):
        nonlocal quote_stamp
        evidence=read_limit(*args)
        if isinstance(evidence,dict):quote_stamp=evidence.get("observed_at")
        return evidence
    inputs=dict(bundle)
    if expected_fence is not None:inputs["expected_fence"]=expected_fence
    if expected_minute is not None:inputs["expected_minute"]=expected_minute
    action=coordinate_saved_live_action(workspace,owner,run_id,clock=clock,
        read_limit=quote,**inputs)
    if action["state"]!="reserved_for_review":return action
    attempt=UUID(action["attempt_id"])
    with workspace(owner) as c:
        bound=read_live_attempt(c,owner,attempt)
        if bound["run_id"]!=run_id or bound["terms"]!=action["terms"]:
            raise ValueError("reserved attempt scope conflict")
        current=read_live_run_state(c,owner,run_id)
        if current["pending_bindings"]!=[str(attempt)] or dispatch_state(c,owner,attempt)["state"]!="not_claimed":
            return dict(base,state="pending_reconciliation")
    # A stale committed reservation stays visible for operator reconciliation,
    # never becomes a send permit after a slow transaction or restart.
    after=clock()
    if (not isinstance(quote_stamp,datetime) or quote_stamp.utcoffset() is None
            or _minute(after)!=_minute(start) or not 0<=(after-quote_stamp).total_seconds()<=5):
        return dict(base,state="reserved_requires_reconciliation",attempt_id=str(attempt))
    outcome=(dispatch_reserved(attempt) if dispatch_reserved is not None else
        _dispatch_once(workspace,owner,attempt,submit_fixture,clock))
    return dict(base,state="dispatch_"+outcome["state"],attempt_id=str(attempt))



def next_active_live_run(c,owner,day,after=None):
    return c.execute(text("""SELECT run_id FROM gb_private.strategy_runs
        WHERE owner_id=:u AND execution_mode='live' AND status='running'
          AND snapshot->>'source'='live_supervisor' AND snapshot->>'session_day'=:day
        ORDER BY CASE WHEN CAST(:after AS uuid) IS NULL OR run_id>CAST(:after AS uuid)
            THEN 0 ELSE 1 END,run_id LIMIT 1"""),dict(u=owner,day=day.isoformat(),after=after)).scalar()


def _active_execution_provider(c,owner,run):
    """Bind an active strategy to its saved owner account, never its data feed."""
    from .pg_order_lifecycle import q
    account=run["execution_account_id"];route=run["route_binding"]
    providers=route.get("providers") if isinstance(route,dict) else None
    if (not isinstance(account,UUID) or not isinstance(providers,dict)
            or route.get("execution_account_id")!=str(account)):
        raise Denied("execution_route_changed")
    claimed=providers.get("execution_account_id")
    if not isinstance(claimed,str):
        raise Denied("execution_route_changed")
    actual=q(c,"""SELECT provider FROM gb_private.broker_accounts
        WHERE owner_id=:u AND account_id=:a""",u=owner,a=account).scalar()
    if claimed!=actual:
        raise Denied("execution_route_changed")
    return claimed


def drive_active_live_run(auth,owner,run_id):
    """Run the shared evaluator/reservation/transport lifecycle once.
    External provider/depth and account-wide risk certification are mandatory.
    """
    from .pg_order_lifecycle import (require_active_live_run,read_live_run_state,
        finish_active_live_stop,read_live_attempt,read_observed_order,request_active_live_stop,retire_unsubmitted_entry,q)
    from .live_dispatch import (active_execution_adapter,live_runtime_available,
        submit_reserved_live_attempt,cancel_reserved_live_attempt,read_cancel_state,dispatch_state)
    if not live_runtime_available(auth):raise Denied("live_mutations_disabled")
    with auth.paper_worker_workspace(owner) as c:
        run=require_active_live_run(c,owner,run_id)
        provider=_active_execution_provider(c,owner,run)
        adapter=active_execution_adapter(auth,owner,provider)
        clock=adapter.clock;now=clock()
        state=read_live_run_state(c,owner,run_id)
        if state["account_id"]!=str(run["execution_account_id"]):
            raise Denied("execution_account_changed")
        stopping=run["stop_requested"]
        if provider=="kotak" and not stopping:
            reason=None
            try:
                if not adapter.entry_window_open(c,run_id):reason="entry_approval_expired"
            except Denied:reason="entry_grant_unavailable"
            if reason is not None:
                request_active_live_stop(c,owner,run_id,now,reason=reason)
                stopping=True
                state=read_live_run_state(c,owner,run_id)
        emergency=q(c,"""SELECT emergency_latched FROM gb_private.execution_safety
            WHERE owner_id=:u AND account_id=:a""",u=owner,a=run["execution_account_id"]).scalar()
        if emergency and not stopping:
            stopped=request_active_live_stop(c,owner,run_id,now)
            if stopped["checkpoint_status"]=="stopped":return dict(run_id=str(run_id),state="stopped")
            stopping=True
        if stopping and provider!="kotak" and finish_active_live_stop(c,owner,run_id,now):
            return dict(run_id=str(run_id),state="stopped")
    if state["session_day"]!=now.astimezone(IST).date().isoformat():
        return dict(run_id=str(run_id),state="session_changed")
    if state["pending_bindings"]:
        attempt=UUID(state["pending_bindings"][0])
        if stopping and provider=="kotak":
            with auth.paper_worker_workspace(owner) as c:
                item=read_live_attempt(c,owner,attempt)
                pending_dispatch=dispatch_state(c,owner,attempt)["state"]
                if item["event_index"]==0 and pending_dispatch=="not_claimed":
                    retire_unsubmitted_entry(c,owner,attempt,clock())
                    return dict(run_id=str(run_id),state="local_never_dispatched")
                if item["event_index"]>0 and pending_dispatch=="not_claimed":
                    # A stale exit reservation cannot become a new send grant.
                    # Retain existing exposure and its immutable sequence for
                    # manual reconciliation, never pretend broker-flat.
                    return dict(run_id=str(run_id),state="kotak_unsubmitted_exit_requires_manual_reconciliation",
                                attempt_id=str(attempt),live_orders_enabled=False)
        adapter.reconcile(owner,run_id,attempt)
        # A DAY order may remain open well beyond the decision minute. Never
        # issue another attempt until terminal fill/cancel evidence arrives.
        # An incomplete entry is aborted; a stale exit is cancelled and can
        # only be replaced by a fresh independently reviewed residual.
        purpose=None
        with auth.paper_worker_workspace(owner) as c:
            item=read_live_attempt(c,owner,attempt)
            try:obs=read_observed_order(c,owner,attempt)["observation"]
            except Denied:obs=None
            if obs and obs["state"] in ("accepted","partially_filled"):
                stamp=q(c,"""SELECT recorded_at FROM gb_private.broker_run_attempts
                    WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt).scalar()
                expired=stamp is not None and _minute(clock())>_minute(stamp)
                if (stopping or expired) and read_cancel_state(c,owner,attempt)["state"]=="not_requested":
                    if item["event_index"]==0:
                        request_active_live_stop(c,owner,run_id,clock())
                        purpose="cancel"
                    elif expired:purpose="replace_exit"
        if purpose is not None:
            cancel_reserved_live_attempt(auth,owner,attempt,purpose=purpose)
        return dict(run_id=str(run_id),state="reconciliation_observed")
    # A stopped strategy must be able to close confirmed residual exposure
    # even when historical strategy candles are missing. The same serial
    # recovery reservation still uses exact catalog and actual broker fills.
    if stopping:
        if provider=="kotak" and not any(leg["remaining_quantity"] for leg in state["legs"]):
            try:
                if adapter.finish_verified_flat(run_id):return dict(run_id=str(run_id),state="stopped")
            except Denied:pass
            return dict(run_id=str(run_id),state="broker_flat_evidence_unavailable")
        with auth.paper_worker_workspace(owner) as c:
            row,_,_,fence=_saved_market_scope(c,owner,run_id)
            if row["route_binding"]!=run["route_binding"]:
                raise Denied("execution_route_changed")
        catalog=adapter.exit_catalog(run_id) if provider=="kotak" else adapter.exit_catalog()
        minute=_minute(now)
        bundle=dict(engine=None,route=row["route_binding"],catalog=catalog,samples={})
    else:
        bundle,fence,minute=prepare_saved_live_bundle(auth,owner,run_id,now)
    proof=None
    def read_limit(u,account,candidate):
        nonlocal proof
        if u!=owner or str(account)!=state["account_id"]:raise Denied("execution_account_changed")
        report=adapter.read_preflight(run_id,candidate)
        # An independently certified risk authority must verify complete
        # account exposure, daily loss, open orders and configured limits.
        if adapter.prove_account_risk(account,run_id,candidate,report) is not True:
            raise Denied("account_risk_not_certified")
        proof=dict(report,account_risk_verified=True)
        return adapter.validate_limit(proof,account,candidate,clock())
    return _drive_certification_cycle(auth.paper_worker_workspace,owner,run_id,
        clock=clock,bundle=bundle,read_limit=read_limit,submit_fixture=None,
        reconcile=adapter.reconcile,
        dispatch_reserved=lambda attempt:submit_reserved_live_attempt(auth,owner,attempt,report=proof),
        expected_fence=fence,expected_minute=minute)



def _observe_saved_execution_attempt(auth,owner,run_id,attempt_id,*,clock):
    """Read the already-claimed order only from its persisted execution venue."""
    from .pg_order_lifecycle import _live_run
    with auth.paper_worker_workspace(owner) as c:
        provider=_active_execution_provider(c,owner,_live_run(c,owner,run_id))
    if provider=="kotak":
        from gb_backend.workspace.kotak import recover_kotak_saved_strategy_attempt
        return recover_kotak_saved_strategy_attempt(auth,owner,run_id,attempt_id,clock=clock)
    if provider=="groww":
        return auth.reconcile_saved_live_attempt(owner,run_id,attempt_id)
    raise Denied("live_provider_not_certified")


class LiveReconciliation:
    def __init__(self,auth,*,interval=60,clock=None,owner_page=None,reconcile_live=True,recover_paper=False,review_live=False,full_review=False,active_execution=False):
        if type(interval) is not int or not 30<=interval<=3600:
            raise ValueError("invalid reconciliation interval")
        self.auth=auth
        self.interval=interval
        if clock is not None and not callable(clock):raise ValueError("invalid recovery clock")
        if owner_page is not None and not callable(owner_page):raise ValueError("invalid owner page loader")
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.owner_page=owner_page or self._active_page
        if (any(type(v) is not bool for v in (reconcile_live,recover_paper,review_live))
                or not (reconcile_live or recover_paper or review_live)):
            raise ValueError("invalid recovery configuration")
        if type(full_review) is not bool or full_review and not review_live:
            raise ValueError("full strategy review requires review worker")
        if type(active_execution) is not bool or active_execution and not full_review:
            raise ValueError("active execution requires full supervisor")
        self.active_execution=active_execution
        self.active_cursor=None;self.active_run_cursors={};self.active_day=None
        self.full_review=full_review
        self.reconcile_live,self.recover_paper,self.review_live=reconcile_live,recover_paper,review_live
        self.review_cursor=None
        self.review_run_cursors={}
        self.review_day=None
        self.owner_cursor=None
        self.paper_cursor=None
        self.attempt_cursors={}
        self.paper_run_cursors={}
        self.paper_day=None
        self.day=None
        self.stop=Event()
        self.thread=None
        self._cycle_lock=Lock()
        self._health_lock=Lock()
        self._monotonic=monotonic
        self._heartbeat=dict(phase=None,started=None,finished=None,last_outcome=None,failures=0)

    def _active_page(self,after):
        with self.auth.identity.transaction() as c:
            return list(c.execute(text("""SELECT uid FROM gb_identity.users
                WHERE active AND (CAST(:after AS uuid) IS NULL OR uid>CAST(:after AS uuid))
                ORDER BY uid LIMIT 16"""),dict(after=after)).scalars())

    def _now(self):
        now=self.clock()
        if not isinstance(now,datetime) or now.utcoffset() is None:
            raise ValueError("timezone-aware recovery clock required")
        return now

    def _validate_owners(self,owners):
        if (not isinstance(owners,(list,tuple)) or len(owners)>16
                or any(not isinstance(u,UUID) for u in owners)
                or len(set(owners))!=len(owners)):
            raise ValueError("invalid recovery owner page")
        return owners

    def cycle(self):
        """At most 16 scoped owner reads and one provider observation.

        Rotate owners and attempts, including failures; no immediate retry of
        the same reference, no locks or identity transactions during I/O.
        """
        now=self._now()
        day=now.astimezone(IST).date()
        if day!=self.day:
            self.day=day;self.attempt_cursors.clear();self.owner_cursor=None
        owners=self.owner_page(self.owner_cursor)
        if not owners and self.owner_cursor is not None:
            self.owner_cursor=None
            owners=self.owner_page(None)
        owners=self._validate_owners(owners)
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.owner_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    item=next_pending_live_attempt(c,owner,day,self.attempt_cursors.get(owner))
            except Denied:
                continue
            if item is None:continue
            if not isinstance(item,dict) or any(not isinstance(item.get(k),UUID) for k in ("run_id","attempt_id")):
                raise ValueError("invalid pending live attempt identity")
            # Bound process-only cursors; database stays authoritative.
            if len(self.attempt_cursors)>=1024 and owner not in self.attempt_cursors:
                self.attempt_cursors.pop(next(iter(self.attempt_cursors)))
            self.attempt_cursors[owner]=item["attempt_id"]
            if self.stop.is_set():return "stopped"
            try:
                _observe_saved_execution_attempt(self.auth,owner,item["run_id"],item["attempt_id"],clock=self.clock)
            except (Denied,ValueError):
                return "unavailable"
            return "observed"
        return "idle"

    def paper_cycle(self):
        """At most one expired Paper run per cycle. Existing evaluator performs
        all same-day, dataset digest, exact route, gap and CAS checks."""
        from gb_backend.strategy.pg_paper_checkpoints import next_expired_paper_run
        now=self._now()
        day=now.astimezone(IST).date()
        if day!=self.paper_day:
            self.paper_day=day;self.paper_run_cursors.clear();self.paper_cursor=None
        owners=self.owner_page(self.paper_cursor)
        if not owners and self.paper_cursor is not None:
            self.paper_cursor=None
            owners=self.owner_page(None)
        owners=self._validate_owners(owners)
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.paper_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    item=next_expired_paper_run(c,owner,day,self.paper_run_cursors.get(owner))
            except Denied:
                continue
            if item is None:continue
            if (not isinstance(item,dict) or not isinstance(item.get("run_id"),UUID)
                    or type(item.get("version")) is not int or item["version"]<0):
                raise ValueError("invalid expired paper run identity")
            # Advance even on failure: one unavailable pinned broker or
            # dataset must not starve the owner's other expired workers.
            if len(self.paper_run_cursors)>=1024 and owner not in self.paper_run_cursors:
                self.paper_run_cursors.pop(next(iter(self.paper_run_cursors)))
            self.paper_run_cursors[owner]=item["run_id"]
            if self.stop.is_set():return "stopped"
            try:self.auth.recover_saved_paper_run(owner,item["run_id"],item["version"])
            except (Denied,ValueError):return "unavailable"
            return "recovered"
        return "idle"

    def review_cycle(self):
        """At most one same-day settled run review; no order staging/dispatch."""
        now=self._now()
        local=now.astimezone(IST);day=local.date()
        if not 555<local.hour*60+local.minute<=930:return "outside_regular_session"
        if day!=self.review_day:
            self.review_day=day;self.review_cursor=None;self.review_run_cursors.clear()
        owners=self.owner_page(self.review_cursor)
        if not owners and self.review_cursor is not None:
            self.review_cursor=None;owners=self.owner_page(None)
        owners=self._validate_owners(owners)
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.review_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    if self.full_review:
                        run=next_live_review_run(c,owner,day,self.review_run_cursors.get(owner),include_empty=True)
                    else:
                        run=next_live_review_run(c,owner,day,self.review_run_cursors.get(owner))
            except Denied:continue
            if run is None:continue
            if not isinstance(run,UUID):raise ValueError("invalid review run identity")
            if len(self.review_run_cursors)>=1024 and owner not in self.review_run_cursors:
                self.review_run_cursors.pop(next(iter(self.review_run_cursors)))
            self.review_run_cursors[owner]=run
            if self.stop.is_set():return "stopped"
            try:
                if self.full_review:supervise_saved_live_run(self.auth,owner,run)
                else:self.auth.review_saved_live_run(owner,run)
            except (Denied,ValueError):return "unavailable"
            return "reviewed"
        return "idle"

    def active_cycle(self):
        from .live_dispatch import live_runtime_available
        if not self.active_execution or not live_runtime_available(self.auth):return "disabled"
        now=self._now();local=now.astimezone(IST);day=local.date()
        if day!=self.active_day:
            self.active_day=day;self.active_cursor=None;self.active_run_cursors.clear()
        if not 555<local.hour*60+local.minute<930:return "outside_regular_session"
        owners=self.owner_page(self.active_cursor)
        if not owners and self.active_cursor is not None:
            self.active_cursor=None;owners=self.owner_page(None)
        owners=self._validate_owners(owners)
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.active_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    run=next_active_live_run(c,owner,day,self.active_run_cursors.get(owner))
                if run is None:continue
                if not isinstance(run,UUID):raise ValueError("invalid active run")
                if len(self.active_run_cursors)>=1024 and owner not in self.active_run_cursors:
                    self.active_run_cursors.pop(next(iter(self.active_run_cursors)))
                self.active_run_cursors[owner]=run
                if self.stop.is_set():return "stopped"
                drive_active_live_run(self.auth,owner,run)
            except (Denied,ValueError):return "unavailable"
            return "processed"
        return "idle"

    def health(self):
        """Process health, not proof that a broker or a ledger is available."""
        with self._health_lock:
            status=dict(self._heartbeat)
        now=self._monotonic()
        running=status["started"] is not None and status["finished"] is None
        age=now-status["started"] if running else None
        stopped=self.stop.is_set() and (self.thread is None or not self.thread.is_alive())
        state=("stopped" if stopped else "stalled" if running and age>self.interval+60 else
               "processing" if running else "idle" if status["finished"] is not None else "not_started")
        return dict(state=state,phase=status["phase"],cycle_age_seconds=age,
                    last_outcome=status["last_outcome"],failures=status["failures"],
                    live_orders_enabled=False,execution_eligible=False)

    def _supervised_cycle(self,phase,callback):
        """Serialize cycles and never retry an ambiguous operation in-place."""
        import logging
        if self.stop.is_set():
            return "stopped"
        if not self._cycle_lock.acquire(blocking=False):
            return "busy"
        try:
            with self._health_lock:
                self._heartbeat.update(phase=phase,started=self._monotonic(),finished=None)
            try:
                result=callback()
            except Exception:
                logging.getLogger(__name__).warning("Server recovery cycle unavailable")
                result="unavailable"
            # Never copy callback dicts, credentials, account identifiers or
            # private error text into a process health response.
            known={"stopped","idle","observed","recovered","unavailable","reviewed","processed","disabled","outside_regular_session"}
            label=result if isinstance(result,str) and result in known else "unavailable"
            with self._health_lock:
                self._heartbeat.update(finished=self._monotonic(),last_outcome=label,
                    failures=self._heartbeat["failures"]+int(label=="unavailable"))
            return label
        finally:
            self._cycle_lock.release()

    def _loop(self):
        cycles=[(name,fn) for enabled,name,fn in (
            (self.reconcile_live,"readonly",self.cycle),
            (self.recover_paper,"paper",self.paper_cycle),
            (self.review_live,"review",self.review_cycle)) if enabled]
        due=self._monotonic()
        turn=0
        while not self.stop.is_set():
            if self.active_execution:
                self._supervised_cycle("active",self.active_cycle)
            if not self.active_execution or self._monotonic()>=due:
                phase,fn=cycles[turn]
                self._supervised_cycle(phase,fn)
                turn=(turn+1)%len(cycles)
                due=self._monotonic()+self.interval
            self.stop.wait(2 if self.active_execution else self.interval)

    def start(self):
        if self.thread is not None or self.stop.is_set():
            raise ValueError("reconciliation worker already used")
        self.thread=Thread(target=self._loop,name="gb-live-reconciliation",daemon=True)
        self.thread.start()

    def close(self,timeout=5):
        if type(timeout) not in (int,float) or not 0<=timeout<=60:
            raise ValueError("invalid shutdown timeout")
        self.stop.set()
        if self.thread is not None and self.thread is not current_thread():
            self.thread.join(timeout)
        return self.thread is None or not self.thread.is_alive()

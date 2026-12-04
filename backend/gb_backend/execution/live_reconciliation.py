"""Bounded server-owned recovery of saved Live references and Paper checkpoints.

No order mutations, no browser sessions, no secret storage, no implicit provider
fallback. Explicit service configuration enables this worker; all existing
Live execution gates remain unchanged. PostgreSQL is the durable source.
"""
from datetime import datetime,timezone
from threading import Event,Thread
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from groww_paper_candles import IST
from .pg_order_lifecycle import next_pending_live_attempt


def next_live_review_run(c,owner,day,after=None):
    """Bounded exact stopped run selection. Pending orders stay with reconciliation."""
    row=c.execute(text("""SELECT r.run_id FROM gb_private.strategy_runs r
        WHERE r.owner_id=:u AND r.execution_mode='live' AND r.status='interrupted'
          AND r.stop_requested AND r.snapshot->>'source'='live_observation_only'
          AND r.snapshot->>'session_day'=:day
          AND EXISTS (SELECT 1 FROM gb_private.broker_run_attempts a
            WHERE a.owner_id=r.owner_id AND a.run_id=r.run_id)
          AND NOT EXISTS (
            SELECT 1 FROM gb_private.broker_run_attempts a LEFT JOIN LATERAL (
              SELECT observation FROM gb_private.broker_order_observations
              WHERE owner_id=a.owner_id AND binding_id=a.attempt_id
              ORDER BY version DESC LIMIT 1
            ) o ON true WHERE a.owner_id=r.owner_id AND a.run_id=r.run_id
              AND (o.observation IS NULL OR o.observation->>'state' NOT IN ('filled','cancelled','rejected')))
        ORDER BY CASE WHEN CAST(:after AS uuid) IS NULL OR r.run_id>CAST(:after AS uuid)
                      THEN 0 ELSE 1 END,r.run_id LIMIT 1"""),
        dict(u=owner,day=day.isoformat(),after=after)).scalar()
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
                                   limit_evidence=None):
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
    local=now.astimezone(IST);minute=local.hour*60+local.minute
    if local.date().isoformat()!=state["session_day"]:return result("session_changed")
    if state["pending_bindings"]:return result("pending_reconciliation",pending_bindings=state["pending_bindings"])
    if not 555<=minute<930:return result("outside_regular_session")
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
            route=route,contracts=contracts,**common)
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
                                 route,catalog,samples,spot_samples=None,dataset=None,contracts=None):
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
    now=tick()
    with workspace(owner) as c:
        _,_,state,fence=_saved_action_scope(c,owner,run_id,route)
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
        checked=reserve_next_saved_live_action(c,owner,run_id,now=after,**inputs)
        if checked["state"]!="fresh_execution_limit_required" or checked.get("candidate")!=candidate:
            return result("execution_decision_changed")
        return reserve_next_saved_live_action(c,owner,run_id,now=after,
            limit_evidence=evidence,**inputs)



class LiveReconciliation:
    def __init__(self,auth,*,interval=60,clock=None,owner_page=None,reconcile_live=True,recover_paper=False,review_live=False):
        if type(interval) is not int or not 30<=interval<=3600:
            raise ValueError("invalid reconciliation interval")
        self.auth=auth
        self.interval=interval
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.owner_page=owner_page or self._active_page
        if (any(type(v) is not bool for v in (reconcile_live,recover_paper,review_live))
                or not (reconcile_live or recover_paper or review_live)):
            raise ValueError("invalid recovery configuration")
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

    def _active_page(self,after):
        with self.auth.identity.transaction() as c:
            return list(c.execute(text("""SELECT uid FROM gb_identity.users
                WHERE active AND (CAST(:after AS uuid) IS NULL OR uid>CAST(:after AS uuid))
                ORDER BY uid LIMIT 16"""),dict(after=after)).scalars())

    def cycle(self):
        """At most 16 scoped owner reads and one provider observation.

        Rotate owners and attempts, including failures; no immediate retry of
        the same reference, no locks or identity transactions during I/O.
        """
        now=self.clock()
        if not isinstance(now,datetime) or now.tzinfo is None:
            raise ValueError("timezone-aware reconciliation clock required")
        day=now.astimezone(IST).date()
        if day!=self.day:
            self.day=day;self.attempt_cursors.clear();self.owner_cursor=None
        owners=self.owner_page(self.owner_cursor)
        if not owners and self.owner_cursor is not None:
            self.owner_cursor=None
            owners=self.owner_page(None)
        if len(owners)>16 or any(not isinstance(u,UUID) for u in owners):
            raise ValueError("invalid reconciliation owner page")
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.owner_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    item=next_pending_live_attempt(c,owner,day,self.attempt_cursors.get(owner))
            except Denied:
                continue
            if item is None:continue
            # Bound process-only cursors; database stays authoritative.
            if len(self.attempt_cursors)>=1024 and owner not in self.attempt_cursors:
                self.attempt_cursors.pop(next(iter(self.attempt_cursors)))
            self.attempt_cursors[owner]=item["attempt_id"]
            if self.stop.is_set():return "stopped"
            try:
                self.auth.reconcile_saved_live_attempt(owner,item["run_id"],item["attempt_id"])
            except (Denied,ValueError):
                return "unavailable"
            return "observed"
        return "idle"

    def paper_cycle(self):
        """At most one expired Paper run per cycle. Existing evaluator performs
        all same-day, dataset digest, exact route, gap and CAS checks."""
        from gb_backend.strategy.pg_paper_checkpoints import next_expired_paper_run
        now=self.clock()
        if not isinstance(now,datetime) or now.utcoffset() is None:
            raise ValueError("timezone-aware recovery clock required")
        day=now.astimezone(IST).date()
        if day!=self.paper_day:
            self.paper_day=day;self.paper_run_cursors.clear();self.paper_cursor=None
        owners=self.owner_page(self.paper_cursor)
        if not owners and self.paper_cursor is not None:
            self.paper_cursor=None
            owners=self.owner_page(None)
        if len(owners)>16 or any(not isinstance(u,UUID) for u in owners):
            raise ValueError("invalid recovery owner page")
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.paper_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    item=next_expired_paper_run(c,owner,day,self.paper_run_cursors.get(owner))
            except Denied:
                continue
            if item is None:continue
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
        now=self.clock()
        if not isinstance(now,datetime) or now.utcoffset() is None:
            raise ValueError("timezone-aware review clock required")
        local=now.astimezone(IST);day=local.date()
        if not 555<local.hour*60+local.minute<=930:return "outside_regular_session"
        if day!=self.review_day:
            self.review_day=day;self.review_cursor=None;self.review_run_cursors.clear()
        owners=self.owner_page(self.review_cursor)
        if not owners and self.review_cursor is not None:
            self.review_cursor=None;owners=self.owner_page(None)
        if len(owners)>16 or any(not isinstance(u,UUID) for u in owners):
            raise ValueError("invalid review owner page")
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.review_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    run=next_live_review_run(c,owner,day,self.review_run_cursors.get(owner))
            except Denied:continue
            if run is None:continue
            if not isinstance(run,UUID):raise ValueError("invalid review run identity")
            if len(self.review_run_cursors)>=1024 and owner not in self.review_run_cursors:
                self.review_run_cursors.pop(next(iter(self.review_run_cursors)))
            self.review_run_cursors[owner]=run
            if self.stop.is_set():return "stopped"
            try:self.auth.review_saved_live_run(owner,run)
            except (Denied,ValueError):return "unavailable"
            return "reviewed"
        return "idle"

    def _loop(self):
        import logging
        logger=logging.getLogger(__name__)
        cycles=[fn for enabled,fn in ((self.reconcile_live,self.cycle),
            (self.recover_paper,self.paper_cycle),(self.review_live,self.review_cycle)) if enabled]
        turn=0
        while not self.stop.is_set():
            try:cycles[turn]()
            except Exception:
                # Never log credentials, owner IDs, raw broker errors or terms.
                logger.warning("Server recovery cycle unavailable")
            turn=(turn+1)%len(cycles)
            self.stop.wait(self.interval)

    def start(self):
        if self.thread is not None or self.stop.is_set():
            raise ValueError("reconciliation worker already used")
        self.thread=Thread(target=self._loop,name="gb-live-reconciliation",daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:self.thread.join()

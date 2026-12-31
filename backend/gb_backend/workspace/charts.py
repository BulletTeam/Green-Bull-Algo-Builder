"""Owner-scoped charts workspace operations."""
from . import shared
from .shared import (
    Denied,
    decrypt_profile,
    FeedKey,
    market_window_seconds,
    CHART_INTERVALS,
    GrowwLtpSnapshots,
    q,
    uid,
    revision,
)


class ChartsMixin:
    def _chart_account(self,c,owner,account):
        return q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
            FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
            ON a.owner_id=v.owner_id AND a.account_id=v.account_id
            WHERE a.owner_id=:u AND a.account_id=:i AND a.provider='groww'
            FOR SHARE OF v""",u=owner,i=account).mappings().first()


    def _run_observation_scope(self,c,owner,run_id,*,history=False):
        from datetime import date
        from hashlib import sha256
        from groww_paper_candles import IST
        row=q(c,"""SELECT instrument,route_binding,snapshot,execution_mode
            FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r""",
            u=owner,r=run_id).mappings().first()
        if row is None:raise Denied("not_found")
        s=row["snapshot"];route=row["route_binding"];role=route["source_role"]
        now=self.groww_sessions.clock()
        day=(now.astimezone(IST).date()-date(1970,1,1)).days
        if row["execution_mode"]=="live":
            from gb_backend.execution.pg_order_lifecycle import read_live_run_state,live_chart_spot
            session_day=date.fromisoformat(s["session_day"])
            today=now.astimezone(IST).date()
            if session_day>today or (not history and session_day!=today):
                raise Denied("run_observation_unavailable")
            spot=live_chart_spot(read_live_run_state(c,owner,run_id),row["instrument"])
        elif not history and row["execution_mode"]=="paper" and s.get("feed_day")==day:
            spot=s.get("chart_spot")
        else:raise Denied("run_observation_unavailable")
        mid=uid(route["data_account_id" if role=="primary" else "backup_account_id"])
        override={k:route[k] for k in ("data_account_id","backup_account_id","execution_account_id")} if route["scope"]=="temporary_override" else None
        ucc,envelope,issued,status,binding=self._paper_route_selection(c,owner,mid,route["revision"],role,override)
        if binding!=route:raise Denied("stale_or_missing")
        rev=sha256(issued+run_id.bytes).hexdigest()
        if spot is None and row["execution_mode"]=="live":
            from gb_backend.execution.pg_order_lifecycle import read_live_builder_signals
            spot,_=read_live_builder_signals(c,owner,run_id,rev)
        identity={"N50":("NSE","NIFTY"),"BN":("NSE","BANKNIFTY"),"SEN":("BSE","SENSEX")}.get(row["instrument"])
        if (not isinstance(spot,dict) or identity is None or
                (spot.get("exchange"),spot.get("trading_symbol"))!=identity
                or spot.get("segment")!="CASH" or spot.get("groww_symbol")!="-".join(identity)):
            raise Denied("run_observation_unavailable")
        sub={k:spot[k] for k in ("exchange","segment","exchange_token")}
        GrowwLtpSnapshots([sub])
        instrument=tuple(sub[k] for k in ("exchange","segment","exchange_token"))
        return FeedKey(owner,mid,"groww"),rev,instrument,status,ucc,now


    def create_strategy_chart_observation(self,token,b):
        """Explicit read-only review of one saved owner strategy; no trading start."""
        import json,os
        from uuid import uuid5
        from groww_paper_candles import IST
        from ..execution.live_reconciliation import register_saved_live_supervisor
        if b.get("confirm_observation") is not True:raise Denied("explicit_chart_observation_confirmation_required")
        if os.environ.get("GB_LIVE_STRATEGY_REVIEW")!="full_readonly":
            raise Denied("chart_readonly_review_unavailable")
        if b["source_id"]!=b["strategy_id"]:raise Denied("not_found")
        selected=uid(b["strategy_id"])
        owner,route,_=self._bind_paper_worker(token,b["route"])
        session=self.groww_sessions.clock().astimezone(IST).date().isoformat()
        key=json.dumps([str(selected),b["snapshot_hash"],route,session],sort_keys=True,separators=(",",":"))
        run_id=uuid5(owner,"read-only strategy chart:"+key)
        saved=register_saved_live_supervisor(self,owner,run_id,strategy_id=selected,
            strategy_revision=b["snapshot_hash"],route=route,active=False,session_token=token,chart_only=True)
        if saved.get("chart_only") is not True or saved.get("session_day")!=session:
            raise Denied("session_changed")
        return dict(run_id=str(run_id),execution_mode="live",observation_only=True,
                    execution_eligible=False,live_orders_enabled=False)


    def start_run_observation(self,token,b):
        run_id=uid(b["run_id"])
        with self.workspace(token) as (c,owner):
            key,rev,inst,status,ucc,now=self._run_observation_scope(c,owner,run_id)
            seconds=market_window_seconds(now,status.expires_at)
            factory=shared.market_chart_factory(status.access,ucc,seconds=seconds)
            started=self.chart_sessions.start(key,rev,inst,60,factory,mode="strategy_run_observation")
        return {"run_id":str(run_id),"started":started,"max_session_seconds":seconds,
                "data_account_id":str(key.account),"instrument":list(inst),"interval_seconds":60,
                "execution_eligible":False,"live_orders_enabled":False}


    def read_run_observation(self,token,b):
        from ..reliability.stress import run_stress_evidence, stress_gate
        run_id=uid(b["run_id"])
        with self.workspace(token) as (c,owner):
            # Keep the route and credential revision pinned together through
            # this read. The returned stress decision is review-only.
            row=q(c,"""SELECT execution_mode,route_binding FROM gb_private.strategy_runs
                WHERE owner_id=:u AND run_id=:r FOR SHARE""",u=owner,r=run_id).mappings().first()
            if row is None:raise Denied("not_found")
            key,rev,inst,_,_,now=self._run_observation_scope(c,owner,run_id)
            result=self.chart_sessions.snapshot(key,rev)
            from pg_paper_checkpoints import read_chart
            evidence=read_chart(c,owner,run_id)
            mode=evidence["execution_mode"]
            route=evidence["route_binding"]
            role=route["source_role"]
            selected=route["data_account_id" if role=="primary" else "backup_account_id"]
            if (mode not in ("live","paper") or evidence["run_id"]!=str(run_id)
                    or selected!=str(key.account) or mode!=row["execution_mode"]
                    or route!=row["route_binding"]):
                raise Denied("stale_or_missing")
            execution_account=route["execution_account_id"]
            if mode=="live" and evidence["execution_evidence"]["account_id"]!=execution_account:
                raise Denied("stale_or_missing")
            route=row["route_binding"]
            execution=route.get("execution_account_id")
            stress_evidence=run_stress_evidence(result,route=route,data_account=str(key.account),
                instrument=inst,now_ms=int(now.timestamp()*1000))
            state=stress_evidence["state"]
            decision=(self._stress_decision(c,owner,uid(execution),evidence=state)
                      if execution is not None else stress_gate(None,None))
            result["stress_review"]=dict(decision,scope="prospective_entry_review",
                authority="read_only",execution_account_id=execution,
                reason=stress_evidence.get("reason"),observation_bucket_start_ms=stress_evidence.get("last_ms"))
            builder_signals=evidence.get("builder_signals")
            if mode=="live" and result.get("instrument")==list(inst):
                from gb_backend.execution.pg_order_lifecycle import read_live_builder_signals
                _,builder_signals=read_live_builder_signals(c,owner,run_id,rev,instrument=inst)
            if not isinstance(builder_signals,dict) or result.get("instrument")!=list(inst):
                builder_signals=dict(state="unavailable",source="builder_closed_bar_review",events=[],execution_eligible=False)
            result.update(execution_mode=mode,run_checkpoint=True,builder_signals=builder_signals,
                marker_source=evidence["marker_source"],
                markers=evidence["markers"],
                markers_truncated=evidence["markers_truncated"],
                execution_account_id=execution_account,
                marker_state="unavailable" if evidence["marker_source"]=="unavailable" else
                    ("available" if evidence["markers"] else "empty"),
                markers_simulated=mode=="paper")
        return {**result,"run_id":str(run_id),"data_account_id":str(key.account),
                "execution_eligible":False,"live_orders_enabled":False}



    def read_live_run_history(self,token,b):
        return ChartsMixin._read_live_run_history(self,lambda:self.workspace(token),uid(b["run_id"]))


    def review_saved_live_run(self,owner,run_id):
        """Server-owned review of a settled observation run, independent of login."""
        from contextlib import contextmanager
        from uuid import UUID
        from gb_backend.execution.pg_order_lifecycle import read_live_run_state,record_live_review_checkpoint
        from gb_backend.execution.confirmed_run_review import review_scope
        if not isinstance(owner,UUID) or not isinstance(run_id,UUID):
            raise ValueError("invalid server review scope")
        with self.paper_worker_workspace(owner) as c:
            state=read_live_run_state(c,owner,run_id)
            now=self.groww_sessions.clock()
            reason=review_scope(state,now)
            if reason:
                review=dict(run_id=str(run_id),account_id=state["account_id"],session_day=state["session_day"],
                    reviewed_at=now.isoformat(),state=reason,candidates=[],execution_eligible=False,live_orders_enabled=False)
                if state.get("multicase_observation_only") is True:
                    from gb_backend.execution.multicase_coordination_review import safe_coordination_review
                    review["coordination"]=safe_coordination_review(state,now)
                if reason!="session_changed":
                    from groww_paper_candles import IST
                    if now.astimezone(IST).date().isoformat()==state["session_day"]:
                        record_live_review_checkpoint(c,owner,run_id,state,review)
                return review
        @contextmanager
        def scope():
            with self.paper_worker_workspace(owner) as c:
                yield c,owner
        return ChartsMixin._read_live_run_history(self,scope,run_id,persist_review=True)["exit_review"]


    def _read_live_run_history(self,workspace,run_id,*,persist_review=False):
        """Read original run's underlying session with its pinned data account.

        No interpolation, tick reconstruction, fallback or order mutations.
        Today's incomplete candle is excluded.
        """
        from datetime import date,datetime,time
        import requests
        from groww_paper_candles import IST,bounds
        from pg_paper_checkpoints import read_chart
        from kotak_readonly import NeoError
        if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):
            raise Denied("rate_limited")
        try:
            with workspace() as (c,owner):
                key,rev,inst,status,ucc,now=self._run_observation_scope(c,owner,run_id,history=True)
                evidence=read_chart(c,owner,run_id)
                session_day=date.fromisoformat(evidence["execution_evidence"]["session_day"])
                spot=evidence["chart_spot"]
                if spot is None:
                    from gb_backend.execution.pg_order_lifecycle import read_live_builder_signals
                    spot,_=read_live_builder_signals(c,owner,run_id,rev,instrument=inst)
                    if spot is None:raise Denied("run_observation_unavailable")
            cutoff=now if session_day==now.astimezone(IST).date() else datetime.combine(session_day,time(15,30),tzinfo=IST)
            bounds(cutoff)
            evidence_state=evidence["execution_evidence"]
            marks={};option_samples={}
            from gb_backend.execution.confirmed_run_review import review_scope,project_confirmed_review
            review_ready=review_scope(evidence_state,now) is None
            try:
                with requests.Session() as session:
                    session.trust_env=False
                    sample=shared.fetch_paper_candles(session,status.access,ucc,
                        exchange=spot["exchange"],segment="CASH",groww_symbol=spot["groww_symbol"],now=cutoff)
                    if sample["rows"] and not evidence_state["pending_bindings"]:
                        minute=sample["rows"][-1][0]
                        for leg in evidence_state["legs"]:
                            if not leg["remaining_quantity"] and not review_ready:
                                continue
                            contract=leg["contract_identity"]
                            identity=(contract["exchange"],contract["groww_symbol"])
                            if identity in marks:
                                continue
                            try:
                                candles=shared.fetch_paper_candles(session,status.access,ucc,
                                    exchange=identity[0],segment="FNO",groww_symbol=identity[1],now=cutoff)
                            except NeoError as exc:
                                if str(exc)!="groww_report_unavailable":
                                    raise
                                marks[identity]=None
                                continue
                            option_samples[identity]=candles["rows"]
                            marks[identity]=next((row[4] for row in candles["rows"] if row[0]==minute),None)
            except NeoError as exc:
                if str(exc)=="rate_limited":raise Denied("rate_limited") from None
                raise Denied("run_history_unavailable") from None
            with workspace() as (c,after):
                if after!=owner:raise Denied("stale_or_missing")
                k2,r2,i2,s2,u2,_=self._run_observation_scope(c,owner,run_id,history=True)
                fresh=read_chart(c,owner,run_id)
                from gb_backend.execution.pg_order_lifecycle import read_live_builder_signals
                observed_spot,builder_signals=read_live_builder_signals(c,owner,run_id,r2,instrument=i2)
                if (key,rev,inst,status.access,ucc)!=(k2,r2,i2,s2.access,u2) or (
                    fresh["execution_evidence"]["session_day"]!=session_day.isoformat()
                    or (fresh["chart_spot"] or observed_spot)!=spot or fresh["route_binding"]!=evidence["route_binding"]):
                    raise Denied("stale_or_missing")
                # Review only the same evidence snapshot sampled above. Any
                # intervening fill invalidates the option history for this review.
                current=fresh["execution_evidence"]
                exit_review=project_confirmed_review(c,owner,run_id,current,
                    option_samples if current==evidence_state else {},now,
                    spot_samples=sample["rows"] if current==evidence_state else None)
                if persist_review and current==evidence_state and session_day==now.astimezone(IST).date():
                    from gb_backend.execution.pg_order_lifecycle import record_live_review_checkpoint
                    record_live_review_checkpoint(c,owner,run_id,current,exit_review)
            bars=[dict(start_ms=t*60000-19800000,open=o,high=h,low=l,close=cl,volume=vol)
                  for t,o,h,l,cl,vol in sample["rows"]]
            times={bar["start_ms"] for bar in bars}
            matched=sum((m["time_ms"]//60000*60000 in times) for m in fresh["markers"])
            from gb_backend.execution.pg_order_lifecycle import live_run_payoff_basis
            payoff=live_run_payoff_basis(fresh["execution_evidence"],bars)
            from gb_backend.execution.pg_order_lifecycle import marked_basket_result
            valuation=marked_basket_result(fresh["execution_evidence"],bars,
                marks if fresh["execution_evidence"]==evidence_state else {})
            return dict(run_id=str(run_id),execution_mode="live",data_account_id=str(key.account),
                execution_account_id=fresh["execution_evidence"]["account_id"],instrument=list(inst),
                **({"strategy_revision":fresh["strategy_revision"]} if current.get("multicase_observation_only") is True else {}),
                interval_seconds=60,run_checkpoint=True,session_day=session_day.isoformat(),
                source="groww_completed_minute_history",marker_source="groww_order_trade_observation",
                markers=fresh["markers"],markers_truncated=fresh["markers_truncated"],builder_signals=builder_signals,
                payoff_basis=payoff,basket_valuation=valuation,exit_review=exit_review,matched_markers=matched,expected_minutes=sample["expected_minutes"],
                missing_minutes=sample["missing_minutes"],
                chart=dict(generation=str(run_id)+":history",closed=bars,current=None),
                continuity_verified=False,execution_eligible=False,live_orders_enabled=False)
        finally:shared.GROWW_FETCH_LOCK.release()


    def stop_run_observation(self,token,b):
        run_id=uid(b["run_id"])
        with self.workspace(token) as (c,owner):
            key,rev,_,_,_,_=self._run_observation_scope(c,owner,run_id)
            stopped=self.chart_sessions.stop(key,rev)
        return {"run_id":str(run_id),"stopped":stopped,"live_orders_enabled":False}


    def start_groww_chart(self,token,b):
        return self._start_groww_chart(token,b,market_window=False)


    def start_groww_market_chart(self,token,b):
        return self._start_groww_chart(token,b,market_window=True)


    def _start_groww_chart(self,token,b,*,market_window):
        mid=uid(b["id"])
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        subscription={k:b[k] for k in ("exchange","segment","exchange_token")}
        instrument=tuple(subscription[k] for k in ("exchange","segment","exchange_token"))
        GrowwLtpSnapshots([subscription])
        interval=b["interval_seconds"]
        if type(interval) is not int or interval not in CHART_INTERVALS:
            raise Denied("invalid_interval")
        with self.workspace(token) as (c,owner):
            row=self._chart_account(c,owner,mid)
            if row is None:raise Denied("not_found")
            envelope=bytes(row["envelope"])
            try:profile=decrypt_profile(self.broker_key,owner,mid,"groww",envelope)
            except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
            seconds=120
            if profile.get("auto_connect") is True:
                status=self.groww_sessions.read(owner,mid,envelope,row["groww_session"])
                if status is None:raise Denied("connect_saved_broker_first")
                access=status.access
                now=self.groww_sessions.clock()
                if market_window:
                    try:seconds=market_window_seconds(now,status.expires_at)
                    except ValueError as exc:raise Denied(str(exc)) from None
                else:
                    seconds=min(seconds,int((status.expires_at-now).total_seconds()))
                    if seconds<5:raise Denied("connect_saved_broker_first")
            else:
                if market_window:raise Denied("verified_saved_session_required")
                access=profile["access_token"]
            key=FeedKey(owner,mid,"groww")
            rev=self.groww_sessions.revision(bytes(row["groww_session"] or envelope))
            mode="market_window_observation" if market_window else "bounded_diagnostic"
            transport=shared.market_chart_factory if market_window else shared.chart_factory
            factory=transport(access,row["canonical_account_id"],seconds=seconds)
            started=self.chart_sessions.start(key,rev,instrument,interval,factory,mode=mode)
        return {"started":started,"mode":mode,"max_session_seconds":seconds,
                "execution_eligible":False,"live_orders_enabled":False}


    def groww_chart_snapshot(self,token,b):
        mid=uid(b["id"])
        with self.workspace(token) as (c,owner):
            row=self._chart_account(c,owner,mid)
            if row is None:raise Denied("not_found")
            result=self.chart_sessions.snapshot(FeedKey(owner,mid,"groww"),
                self.groww_sessions.revision(bytes(row["groww_session"] or row["envelope"])))
            return {"mode":"bounded_diagnostic",**result,"live_orders_enabled":False}


    def groww_chart_stream_reader(self,token,b):
        """Authorize a short-lived read-only stream window; no DB handle escapes."""
        mid=uid(b["id"])
        with self.workspace(token) as (c,owner):
            row=self._chart_account(c,owner,mid)
            if row is None:raise Denied("not_found")
            key=FeedKey(owner,mid,"groww")
            rev=self.groww_sessions.revision(bytes(row["groww_session"] or row["envelope"]))
            reader=self.chart_sessions.stream_reader(key,rev)
        return reader


    def stop_groww_chart(self,token,b):
        mid=uid(b["id"])
        with self.workspace(token) as (c,owner):
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i AND provider='groww'",
                 u=owner,i=mid).scalar() is None:raise Denied("not_found")
            stopped=self.chart_sessions.stop(FeedKey(owner,mid,"groww"))
        return {"stopped":stopped,"live_orders_enabled":False}

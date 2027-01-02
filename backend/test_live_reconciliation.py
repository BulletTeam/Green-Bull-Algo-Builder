import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from gb_backend.execution.live_reconciliation import LiveReconciliation
from desk_auth import Denied


class TestLiveReconciliation(unittest.TestCase):
    def setUp(self):
        self.a,self.b=uuid4(),uuid4()
        self.run,self.attempt=uuid4(),uuid4()
        @contextmanager
        def scope(owner):
            yield owner
        self.auth=SimpleNamespace(paper_worker_workspace=scope,
            reconcile_saved_live_attempt=Mock())
        def page(after):
            return [self.a,self.b] if after is None else [self.b] if after==self.a else []
        self.worker=LiveReconciliation(self.auth,clock=lambda:datetime(2026,12,4,5,tzinfo=timezone.utc),
            owner_page=page)
    def test_bounded_round_robin_and_failure(self):
        with patch("gb_backend.execution.live_reconciliation.next_pending_live_attempt",
                   return_value=dict(run_id=self.run,attempt_id=self.attempt)) as lookup,patch(
                   "gb_backend.execution.live_reconciliation._observe_saved_execution_attempt",
                   side_effect=lambda auth,owner,run,attempt,**_:auth.reconcile_saved_live_attempt(owner,run,attempt)):
            self.auth.reconcile_saved_live_attempt.side_effect=Denied("fixture")
            self.assertEqual(self.worker.cycle(),"unavailable")
            self.auth.reconcile_saved_live_attempt.side_effect=None
            self.assertEqual(self.worker.cycle(),"observed")
            self.assertEqual(self.worker.cycle(),"observed")
            self.assertEqual([x.args[0] for x in self.auth.reconcile_saved_live_attempt.call_args_list],
                             [self.a,self.b,self.a])
            self.assertEqual(lookup.call_args.args[-1],self.attempt)
    def test_heartbeat_reports_stalled_and_refuses_overlapping_cycle(self):
        tick=[100.]
        self.worker._monotonic=lambda:tick[0]
        def observed():
            self.assertEqual(self.worker.health()["state"],"processing")
            self.assertEqual(self.worker._supervised_cycle("readonly",lambda:"unexpected"),"busy")
            tick[0]+=self.worker.interval+61
            self.assertEqual(self.worker.health()["state"],"stalled")
            return "observed"
        self.assertEqual(self.worker._supervised_cycle("readonly",observed),"observed")
        self.assertEqual(self.worker.health()["state"],"idle")
        self.assertEqual(self.worker.health()["last_outcome"],"observed")
        self.assertEqual(self.worker.health()["failures"],0)

    def test_recovery_exception_summary_never_exports_broker_details(self):
        def fail():
            raise RuntimeError("private user and broker response")
        with self.assertLogs("gb_backend.execution.live_reconciliation",level="WARNING"):
            self.assertEqual(self.worker._supervised_cycle("readonly",fail),"unavailable")
        health=self.worker.health()
        self.assertEqual((health["last_outcome"],health["failures"]),("unavailable",1))
        self.assertNotIn("private",str(health))
        self.assertFalse(health["live_orders_enabled"])
        self.assertTrue(self.worker.close(timeout=0))
        self.assertEqual(self.worker.health()["state"],"stopped")

    def test_empty_and_closed(self):
        with patch("gb_backend.execution.live_reconciliation.next_pending_live_attempt",return_value=None):
            self.assertEqual(self.worker.cycle(),"idle")
            self.auth.reconcile_saved_live_attempt.assert_not_called()
            self.worker.close()
            self.assertEqual(self.worker.cycle(),"stopped")
    def test_paper_recovery_rotation_and_failure(self):
        self.auth.recover_saved_paper_run=Mock()
        with patch("gb_backend.strategy.pg_paper_checkpoints.next_expired_paper_run",
                   return_value=dict(run_id=self.run,version=3)):
            self.auth.recover_saved_paper_run.side_effect=Denied("fixture")
            self.assertEqual(self.worker.paper_cycle(),"unavailable")
            self.auth.recover_saved_paper_run.side_effect=None
            self.assertEqual(self.worker.paper_cycle(),"recovered")
            self.assertEqual(self.auth.recover_saved_paper_run.call_args.args,(self.b,self.run,3))
            self.auth.reconcile_saved_live_attempt.assert_not_called()

    def test_unavailable_paper_run_does_not_starve_same_owner(self):
        second=uuid4()
        self.worker.owner_page=lambda after:[self.a] if after is None else []
        self.auth.recover_saved_paper_run=Mock()
        def select(c,owner,day,after=None):
            self.assertEqual(owner,self.a)
            return dict(run_id=second if after==self.run else self.run,version=3)
        self.auth.recover_saved_paper_run.side_effect=lambda owner,run,version: (
            self.fail_first() if run==self.run else None)
        with patch("gb_backend.strategy.pg_paper_checkpoints.next_expired_paper_run",side_effect=select) as lookup:
            self.assertEqual(self.worker.paper_cycle(),"unavailable")
            self.assertEqual(self.worker.paper_cycle(),"recovered")
            self.assertEqual(lookup.call_args.args[-1],self.run)
            self.assertEqual(self.auth.recover_saved_paper_run.call_args.args,(self.a,second,3))
            self.worker.clock=lambda:datetime(2026,12,5,5,tzinfo=timezone.utc)
            self.assertEqual(self.worker.paper_cycle(),"unavailable")
            self.assertIsNone(lookup.call_args.args[-1])

    @staticmethod
    def fail_first():
        raise Denied("fixture")

    def test_worker_lifecycle(self):
        started=Event()
        self.worker.cycle=lambda:started.set()
        self.worker.start()
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(self.worker.thread.is_alive())
        finally:self.worker.close()
        self.assertFalse(self.worker.thread.is_alive())
        with self.assertRaises(ValueError):self.worker.start()

    def test_readonly_strategy_review_rotation(self):
        second=uuid4()
        self.worker.owner_page=lambda after:[self.a] if after is None else []
        self.auth.review_saved_live_run=Mock()
        self.auth.review_saved_live_run.side_effect=[Denied("fixture"),None]
        def select(c,owner,day,after=None):
            self.assertEqual(owner,self.a)
            return second if after==self.run else self.run
        with patch("gb_backend.execution.live_reconciliation.next_live_review_run",side_effect=select) as lookup:
            self.assertEqual(self.worker.review_cycle(),"unavailable")
            self.assertEqual(self.worker.review_cycle(),"reviewed")
            self.assertEqual(lookup.call_args.args[-1],self.run)
            self.assertEqual(self.auth.review_saved_live_run.call_args.args,(self.a,second))
            self.auth.reconcile_saved_live_attempt.assert_not_called()
            self.worker.clock=lambda:datetime(2026,12,4,16,tzinfo=timezone.utc)
            self.assertEqual(self.worker.review_cycle(),"outside_regular_session")
            self.assertEqual(self.auth.review_saved_live_run.call_count,2)


    def test_two_phase_reservation_rechecks_scope_and_clock(self):
        from gb_backend.execution.live_reconciliation import coordinate_saved_live_action
        from datetime import timedelta
        now=self.worker.clock()
        candidate=dict(leg_id=str(uuid4()),contract={"trading_symbol":"TEST"},side="buy",quantity=5)
        state=dict(account_id=str(self.b))
        fence=(3,"digest")
        preview=dict(state="fresh_execution_limit_required",candidate=candidate)
        reserved=dict(state="reserved_for_review",live_orders_enabled=False)
        inside=[]
        @contextmanager
        def workspace(owner):
            self.assertEqual(owner,self.a)
            self.assertFalse(inside)
            inside.append(owner)
            try:yield owner
            finally:inside.clear()
        def quote(owner,account,item):
            self.assertFalse(inside)
            self.assertEqual((owner,account,item),(self.a,self.b,candidate))
            item["quantity"]=999  # caller receives a copy, not the reviewed object
            return {"observed_at":now,"fixture":"independent_limit"}
        def run(clock):
            return coordinate_saved_live_action(workspace,self.a,self.run,clock=clock,
                read_limit=quote,engine=None,route={},catalog={},samples={})
        with patch("gb_backend.execution.live_reconciliation._saved_action_scope",
                   return_value=({},None,state,fence)) as scope, \
                patch("gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                      side_effect=[preview,preview,reserved]) as reserve:
            self.assertEqual(run(lambda:now),reserved)
            self.assertEqual(scope.call_count,2)
            self.assertEqual(reserve.call_count,3)
            self.assertEqual(reserve.call_args.kwargs["limit_evidence"]["fixture"],"independent_limit")
        for changed in ((4,"digest"),(3,"other")):
            with patch("gb_backend.execution.live_reconciliation._saved_action_scope",
                       side_effect=[({},None,state,fence),({},None,state,changed)]), \
                    patch("gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                          return_value=preview) as reserve:
                self.assertEqual(run(lambda:now)["state"],"execution_evidence_changed")
                self.assertEqual(reserve.call_count,1)
        with patch("gb_backend.execution.live_reconciliation._saved_action_scope",
                   return_value=({},None,state,fence)), \
                patch("gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                      return_value=preview) as reserve:
            clock=iter((now,now+timedelta(minutes=1)))
            self.assertEqual(run(lambda:next(clock))["state"],"decision_window_changed")
            self.assertEqual(reserve.call_count,1)
        with patch("gb_backend.execution.live_reconciliation._saved_action_scope",
                   return_value=({},None,state,fence)), \
                patch("gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                      side_effect=[preview,dict(preview,candidate=dict(candidate,quantity=6))]) as reserve:
            self.assertEqual(run(lambda:now)["state"],"execution_decision_changed")
            self.assertEqual(reserve.call_count,2)



    def test_two_phase_reservation_rechecks_freshness_after_waiting_for_owner_lock(self):
        from gb_backend.execution.live_reconciliation import coordinate_saved_live_action
        from datetime import timedelta
        now=self.worker.clock()
        state=dict(account_id=str(self.b));fence=(3,"digest")
        candidate=dict(leg_id=str(uuid4()),contract={"trading_symbol":"TEST"},side="buy",quantity=5)
        preview=dict(state="fresh_execution_limit_required",candidate=candidate)
        for quote_time,delay,expected in ((now,timedelta(seconds=6),"stale_or_mismatched_execution_limit"),
                               (now,timedelta(minutes=1),"decision_window_changed"),
                               (now,timedelta(seconds=-1),"decision_window_changed"),
                               (datetime(2026,12,4,18,29,58,tzinfo=timezone.utc),
                                timedelta(seconds=3),"decision_window_changed")):
            current=[quote_time]
            calls=[0]
            def scope(*args):
                calls[0]+=1
                if calls[0]==2:
                    current[0]+=delay  # owner-lock acquisition delayed after quote returned
                return {},None,state,fence
            reserve=Mock(return_value=preview)
            def reservation(c,owner,run,*,now,limit_evidence=None,**kwargs):
                if limit_evidence is not None:
                    return {"state":"reserved_for_review"}
                return preview
            reserve.side_effect=reservation
            with self.subTest(quote_time=quote_time,delay=delay),patch(
                    "gb_backend.execution.live_reconciliation._saved_action_scope",side_effect=scope),patch(
                    "gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",reserve):
                result=coordinate_saved_live_action(self.auth.paper_worker_workspace,self.a,self.run,
                    clock=lambda:current[0],read_limit=lambda *args:{"observed_at":quote_time},
                    engine=None,route={},catalog={},samples={})
                self.assertEqual(result["state"],expected)
                self.assertFalse(any("limit_evidence" in call.kwargs for call in reserve.call_args_list))


    def test_two_phase_reservation_rechecks_freshness_after_recomputing_decision(self):
        from gb_backend.execution.live_reconciliation import coordinate_saved_live_action
        from datetime import timedelta
        now=self.worker.clock()
        state=dict(account_id=str(self.b));fence=(3,"digest")
        candidate=dict(leg_id=str(uuid4()),contract={"trading_symbol":"TEST"},side="buy",quantity=5)
        preview=dict(state="fresh_execution_limit_required",candidate=candidate)
        current=[now]
        calls=[0]
        def reservation(c,owner,run,*,now,limit_evidence=None,**kwargs):
            calls[0]+=1
            if limit_evidence is not None:
                return {"state":"reserved_for_review"}
            if calls[0]==2:
                current[0]+=timedelta(seconds=6)
            return preview
        with patch("gb_backend.execution.live_reconciliation._saved_action_scope",
                   return_value=({},None,state,fence)),patch(
                "gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                side_effect=reservation) as reserve:
            result=coordinate_saved_live_action(self.auth.paper_worker_workspace,self.a,self.run,
                clock=lambda:current[0],read_limit=lambda *args:{"observed_at":now},
                engine=None,route={},catalog={},samples={})
        self.assertEqual(result["state"],"stale_or_mismatched_execution_limit")
        self.assertEqual(reserve.call_count,2)
        self.assertFalse(any("limit_evidence" in call.kwargs for call in reserve.call_args_list))


    def test_two_phase_reservation_preserves_exact_five_second_boundary_and_denies_future_quote(self):
        from gb_backend.execution.live_reconciliation import coordinate_saved_live_action
        from datetime import timedelta
        now=self.worker.clock()
        state=dict(account_id=str(self.b));fence=(3,"digest")
        candidate=dict(leg_id=str(uuid4()),contract={"trading_symbol":"TEST"},side="buy",quantity=5)
        preview=dict(state="fresh_execution_limit_required",candidate=candidate)
        reserved={"state":"reserved_for_review"}
        for stamp,expected in (
                (now-timedelta(seconds=5),"reserved_for_review"),
                (now-timedelta(seconds=5,microseconds=1),"stale_or_mismatched_execution_limit"),
                (now+timedelta(microseconds=1),"stale_or_mismatched_execution_limit"),
                (now.replace(tzinfo=None),"stale_or_mismatched_execution_limit"),
                (None,"stale_or_mismatched_execution_limit")):
            with self.subTest(stamp=stamp),patch(
                    "gb_backend.execution.live_reconciliation._saved_action_scope",
                    return_value=({},None,state,fence)),patch(
                    "gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                    side_effect=[preview,preview,reserved]) as reserve:
                result=coordinate_saved_live_action(self.auth.paper_worker_workspace,self.a,self.run,
                    clock=lambda:now,read_limit=lambda *args:{"observed_at":stamp},
                    engine=None,route={},catalog={},samples={})
                self.assertEqual(result["state"],expected)
                self.assertEqual(any("limit_evidence" in call.kwargs for call in reserve.call_args_list),
                                 expected=="reserved_for_review")

    def test_full_worker_selects_empty_observation_runs(self):
        worker=LiveReconciliation(self.auth,clock=self.worker.clock,owner_page=lambda after:[self.a],
            review_live=True,full_review=True)
        with patch("gb_backend.execution.live_reconciliation.next_live_review_run",return_value=self.run) as lookup, \
                patch("gb_backend.execution.live_reconciliation.supervise_saved_live_run") as supervise:
            self.assertEqual(worker.review_cycle(),"reviewed")
            self.assertTrue(lookup.call_args.kwargs["include_empty"])
            supervise.assert_called_once_with(self.auth,self.a,self.run)
        with self.assertRaises(ValueError):
            LiveReconciliation(self.auth,full_review=True)

    def test_supervisor_pending_first_and_readonly_checkpoint(self):
        from gb_backend.execution.live_reconciliation import supervise_saved_live_run,_minute
        now=self.worker.clock()
        self.auth.groww_sessions=SimpleNamespace(clock=lambda:now)
        row={"instrument":"N50","route_binding":{}}
        state={"session_day":"2026-12-04","pending_bindings":[str(self.attempt)],"account_id":str(self.b)}
        fence=(1,"digest")
        with patch("gb_backend.execution.live_reconciliation._saved_market_scope",return_value=(row,{},state,fence)), \
                patch("gb_backend.execution.live_reconciliation.prepare_saved_live_bundle") as prepare:
            self.assertEqual(supervise_saved_live_run(self.auth,self.a,self.run)["state"],"pending_reconciliation_observed")
            self.auth.reconcile_saved_live_attempt.assert_called_once_with(self.a,self.run,self.attempt)
            prepare.assert_not_called()
        state=dict(state,pending_bindings=[])
        with patch("gb_backend.execution.live_reconciliation._saved_market_scope",return_value=(row,{},state,fence)), \
                patch("gb_backend.execution.live_reconciliation.prepare_saved_live_bundle",return_value=({},fence,_minute(now))), \
                patch("gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                      return_value={"state":"fresh_execution_limit_required","candidate":{"side":"buy"}}) as preview, \
                patch("gb_backend.execution.pg_order_lifecycle.record_live_review_checkpoint",return_value=True) as checkpoint:
            result=supervise_saved_live_run(self.auth,self.a,self.run)
            self.assertEqual(result["state"],"candidate_ready")
            self.assertEqual(result["candidate_count"],1)
            self.assertFalse(result["live_orders_enabled"])
            self.assertNotIn("limit_evidence",preview.call_args.kwargs)
            self.assertEqual(checkpoint.call_args.args[-1]["candidates"],[{}])

    def test_certification_cycle_never_retries_pending_or_stale_attempt(self):
        from gb_backend.execution.live_reconciliation import _drive_certification_cycle
        from datetime import timedelta
        now=self.worker.clock()
        terms={"reference":"fixture"}
        state={"pending_bindings":[]}
        pending={"pending_bindings":[str(self.attempt)]}
        quote=Mock(return_value={"observed_at":now})
        submit=Mock()
        reconcile=Mock()
        def reserve(workspace,owner,run,**kw):
            kw["read_limit"](owner,self.b,{})
            return {"state":"reserved_for_review","attempt_id":str(self.attempt),"terms":terms}
        def drive(clock):
            return _drive_certification_cycle(self.auth.paper_worker_workspace,self.a,self.run,clock=clock,
                bundle={},read_limit=quote,submit_fixture=submit,reconcile=reconcile)
        with patch("gb_backend.execution.pg_order_lifecycle.read_live_run_state",side_effect=[state,pending,pending]), \
                patch("gb_backend.execution.pg_order_lifecycle.read_live_attempt",return_value={"run_id":self.run,"terms":terms}), \
                patch("gb_backend.execution.live_reconciliation.coordinate_saved_live_action",side_effect=reserve) as coordinator, \
                patch("gb_backend.execution.live_dispatch.dispatch_state",return_value={"state":"not_claimed"}), \
                patch("gb_backend.execution.live_dispatch._dispatch_once",return_value={"state":"unknown"}) as dispatch:
            self.assertEqual(drive(lambda:now)["state"],"dispatch_unknown")
            self.assertEqual(drive(lambda:now)["state"],"reconciliation_observed")
            dispatch.assert_called_once()
            coordinator.assert_called_once()
            reconcile.assert_called_once_with(self.a,self.run,self.attempt)
        with patch("gb_backend.execution.pg_order_lifecycle.read_live_run_state",side_effect=[state,pending]), \
                patch("gb_backend.execution.pg_order_lifecycle.read_live_attempt",return_value={"run_id":self.run,"terms":terms}), \
                patch("gb_backend.execution.live_reconciliation.coordinate_saved_live_action",side_effect=reserve), \
                patch("gb_backend.execution.live_dispatch.dispatch_state",return_value={"state":"not_claimed"}), \
                patch("gb_backend.execution.live_dispatch._dispatch_once") as dispatch:
            ticks=iter((now,now+timedelta(seconds=6)))
            self.assertEqual(drive(lambda:next(ticks))["state"],"reserved_requires_reconciliation")
            dispatch.assert_not_called()

    def test_bundle_reuses_paper_feed_and_historical_contracts(self):
        from gb_backend.execution.live_reconciliation import prepare_saved_live_bundle,_minute
        now=self.worker.clock()
        minute=_minute(now)
        opening=minute-minute%1440+555
        rows=[(t,100,101,99,100,10) for t in range(opening,minute)]
        key=("CE",25000.0)
        ls=Mock()
        ls.contracts={key:("NSE-TEST",50)}
        ls.contract_key.return_value=key
        ls.spot=rows
        ls.opt={key:rows}
        ls.refresh.return_value=True
        ls.build.return_value="dataset"
        engine=Mock()
        engine.replay_dataset_digest.return_value="digest"
        engine.LiveState.return_value=ls
        engine.bound_basket_offsets.return_value=[("CE",0,"near")]
        engine.bound_basket_dynamic.return_value=[]
        feed=Mock(strict_complete=True,exchange="NSE",catalog={},mapping={"options":[]})
        feed.has_token.return_value=True
        self.auth.groww_sessions=SimpleNamespace(clock=lambda:now)
        self.auth.paper_warmup=Mock(return_value=(engine,"warmup"))
        self.auth._bound_paper_credentials=Mock()
        self.auth._make_bound_paper_feed=Mock(return_value=feed)
        row={"instrument":"N50","route_binding":{},"dataset_digest":"digest"}
        state={"session_day":"2026-12-04","pending_bindings":[],"legs":[{"contract_identity":{
            "option_type":"CE","strike":25000,"expiry":"2026-12-10","groww_symbol":"NSE-TEST","lot_size":50}}]}
        fence=(1,"digest")
        with patch("gb_backend.execution.live_reconciliation._saved_market_scope",return_value=(row,{},state,fence)), \
                patch("gb_backend.execution.live_reconciliation._bound_live_data",return_value=(self.b,"ucc","env","issued")), \
                patch("gb_backend.execution.pg_order_lifecycle._normalized_review_settings",return_value=({"general":{"min_dte":0}},[{}])):
            bundle,actual,stamp=prepare_saved_live_bundle(self.auth,self.a,self.run,now)
            self.assertEqual((actual,stamp),(fence,minute))
            self.assertEqual(bundle["dataset"],"dataset")
            self.assertEqual(bundle["samples"][("NSE","NSE-TEST")],rows)
            self.assertEqual(ls.hold_keys,{key})
            ls.contracts[key]=("WRONG",50)
            with self.assertRaisesRegex(Denied,"saved_contract_mapping_changed"):
                prepare_saved_live_bundle(self.auth,self.a,self.run,now)
            engine.replay_dataset_digest.return_value="changed"
            with self.assertRaisesRegex(Denied,"warmup_digest_changed"):
                prepare_saved_live_bundle(self.auth,self.a,self.run,now)


    def test_supervisor_execution_preflight_fenced_without_reservation(self):
        from gb_backend.execution.live_reconciliation import supervise_saved_live_run,_minute
        now=self.worker.clock()
        self.auth.groww_sessions=SimpleNamespace(clock=lambda:now)
        self.auth.live_execution_preflight=True
        row={"instrument":"N50","route_binding":{}}
        state={"session_day":"2026-12-04","pending_bindings":[],"account_id":str(self.b)}
        fence=(1,"digest")
        candidate={"contract":{"trading_symbol":"TEST"},"side":"buy","quantity":50}
        self.auth.read_saved_execution_preflight=Mock(return_value=dict(candidate,account_id=str(self.b),
            execution_eligible=False,live_orders_enabled=False,margin_pass=True))
        with patch("gb_backend.execution.live_reconciliation._saved_market_scope",return_value=(row,{},state,fence)), \
                patch("gb_backend.execution.live_reconciliation.prepare_saved_live_bundle",return_value=({},fence,_minute(now))), \
                patch("gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                      return_value={"state":"fresh_execution_limit_required","candidate":candidate}) as preview, \
                patch("gb_backend.execution.pg_order_lifecycle.record_live_review_checkpoint",return_value=True) as checkpoint:
            result=supervise_saved_live_run(self.auth,self.a,self.run)
            self.assertEqual(result["state"],"quote_margin_observed")
            self.assertFalse(result["live_orders_enabled"])
            self.auth.read_saved_execution_preflight.assert_called_once_with(self.a,self.run,candidate)
            self.assertNotIn("limit_evidence",preview.call_args.kwargs)
            self.assertEqual(checkpoint.call_args.args[-1]["state"],"quote_margin_observed")
            self.auth.read_saved_execution_preflight.return_value["account_id"]=str(self.a)
            self.assertEqual(supervise_saved_live_run(self.auth,self.a,self.run)["state"],"execution_preflight_unavailable")


    def test_certified_execution_proof_rejects_diagnostic_and_stale_scope(self):
        from gb_backend.execution.live_dispatch import validate_certified_limit,live_runtime_available
        from datetime import timedelta
        now=self.worker.clock()
        candidate=dict(contract={"trading_symbol":"TEST"},side="buy",quantity=50,product="MIS")
        report=dict(account_id=str(self.b),contract=candidate["contract"],side="buy",quantity=50,
            margin_pass=True,account_identity_matched=True,depth_timestamp_verified=False,
            account_risk_verified=True,credential_binding="fixture",limit_price="100.05",observed_at=now.isoformat())
        self.assertFalse(live_runtime_available(self.auth))
        with self.assertRaisesRegex(Denied,"execution_preflight_not_certified"):
            validate_certified_limit(report,self.b,candidate,now)
        report["depth_timestamp_verified"]=True
        self.assertEqual(validate_certified_limit(report,self.b,candidate,now)["product"],"MIS")
        with self.assertRaisesRegex(Denied,"execution_preflight_stale"):
            validate_certified_limit(report,self.b,candidate,now+timedelta(seconds=6))
        with self.assertRaisesRegex(Denied,"execution_preflight_not_certified"):
            validate_certified_limit(report,self.a,candidate,now)


    def test_active_runtime_default_closed_and_rotation(self):
        from gb_backend.execution.live_dispatch import live_runtime_available
        from gb_backend.execution.live_reconciliation import LiveReconciliation
        self.auth.live_execution_enabled=True
        self.auth.certified_live_account_risk=lambda *args:True
        self.auth.paper_warmup=lambda *args:None
        self.assertFalse(live_runtime_available(self.auth))
        worker=LiveReconciliation(self.auth,clock=self.worker.clock,owner_page=lambda after:[self.a],
            review_live=True,full_review=True,active_execution=True)
        with patch("groww_readonly.LIVE_MUTATIONS_CERTIFIED",True), \
                patch("gb_backend.execution.live_reconciliation.next_active_live_run",return_value=self.run), \
                patch("gb_backend.execution.live_reconciliation.drive_active_live_run") as drive:
            self.assertTrue(live_runtime_available(self.auth))
            self.assertEqual(worker.active_cycle(),"processed")
            drive.assert_called_once_with(self.auth,self.a,self.run)

    def test_invalid_recovery_clock_and_owner_page_fail_before_io(self):
        self.worker.clock=lambda:datetime(2026,12,4,5)
        with self.assertRaises(ValueError):self.worker.cycle()
        with self.assertRaises(ValueError):self.worker.paper_cycle()
        with self.assertRaises(ValueError):self.worker.review_cycle()
        self.worker.clock=lambda:datetime(2026,12,4,5,tzinfo=timezone.utc)
        for owners in ([self.a,self.a],["bad"],[uuid4() for _ in range(17)],42):
            self.worker.owner_page=lambda after,owners=owners:owners
            with self.subTest(owners=owners),self.assertRaises(ValueError):self.worker.cycle()
        self.auth.reconcile_saved_live_attempt.assert_not_called()

    def test_malformed_pending_attempt_and_paper_version_never_reach_worker(self):
        with patch("gb_backend.execution.live_reconciliation.next_pending_live_attempt",
                   return_value=dict(run_id=self.run,attempt_id="not-uuid")):
            with self.assertRaises(ValueError):self.worker.cycle()
        self.auth.reconcile_saved_live_attempt.assert_not_called()
        self.auth.recover_saved_paper_run=Mock()
        with patch("gb_backend.strategy.pg_paper_checkpoints.next_expired_paper_run",
                   return_value=dict(run_id=self.run,version=True)):
            with self.assertRaises(ValueError):self.worker.paper_cycle()
        self.auth.recover_saved_paper_run.assert_not_called()

    def test_active_cycle_rejects_naive_clock_without_broker_call(self):
        worker=LiveReconciliation(self.auth,clock=lambda:datetime(2026,12,4,5),
            owner_page=lambda after:[self.a],review_live=True,full_review=True,active_execution=True)
        with patch("gb_backend.execution.live_dispatch.live_runtime_available",return_value=True), \
                patch("gb_backend.execution.live_reconciliation.drive_active_live_run") as drive:
            with self.assertRaises(ValueError):worker.active_cycle()
            drive.assert_not_called()


class LiveRunChartScopeTests(unittest.TestCase):
    def test_conflicting_broker_account_never_becomes_chart_evidence(self):
        from contextlib import nullcontext
        from gb_backend.workspace.trading import TradingMixin
        owner,run,data,execution,other=[uuid4() for _ in range(5)]
        host=SimpleNamespace(workspace=lambda token:nullcontext((None,owner)),
                             reconcile_saved_live_attempt=Mock())
        chart=dict(run_id=str(run),execution_mode='live',markers=[],
                   route_binding=dict(source_role='primary',data_account_id=str(data),
                                      backup_account_id=None,execution_account_id=str(execution)),
                   execution_evidence=dict(account_id=str(other),pending_bindings=['unknown']))
        with patch('pg_paper_checkpoints.read_chart',return_value=chart):
            with self.assertRaises(Denied):
                TradingMixin.bound_paper_chart(host,'token',{'run_id':str(run)})
            chart['execution_evidence']['account_id']=str(execution)
            result=TradingMixin.bound_paper_chart(host,'token',{'run_id':str(run)})
        self.assertFalse(result['execution_eligible'])
        self.assertFalse(result['live_orders_enabled'])
        self.assertFalse(result['markers_simulated'])
        self.assertEqual(result['execution_evidence']['pending_bindings'],['unknown'])
        host.reconcile_saved_live_attempt.assert_not_called()

class LiveContractBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.account=uuid4()
        self.terms=dict(reference="GB-123456",exchange="NSE",segment="FNO",symbol="NIFTY-25000-CE",
            session_day="2026-12-08",quantity=75,limit_price="100.05",product="MIS",side="buy")
        self.spot=dict(exchange="NSE",segment="CASH",trading_symbol="NIFTY",groww_symbol="NSE-NIFTY",
            exchange_token="100",instrument_type="INDEX")
        self.option=dict(exchange="NSE",segment="FNO",trading_symbol=self.terms["symbol"],groww_symbol="NSE-OPT",
            exchange_token="200",instrument_type="CE",underlying_symbol_raw="NIFTY",
            underlying_exchange_token_raw="100",expiry_date_raw="2026-12-17",lot_size_raw="75",
            tick_size_raw="0.05",strike_price_raw="25000")

    def test_contract_identity_is_mapped_and_gb_enforces_terms(self):
        from gb_backend.execution.pg_order_lifecycle import _run_contract,_run_provider_contract

        catalog={"spot":self.spot,"option":self.option}
        proof=_run_provider_contract("N50",self.terms,catalog,provider="groww")
        self.assertEqual(_run_contract("N50",self.terms,catalog),proof)
        self.assertEqual((proof["underlying_token"],proof["exchange_token"],proof["lot_size"],
                          proof["tick_size"]),("100","200",75,"0.05"))
        for changes,reason in ((dict(quantity=1),"invalid run contract lot"),
                               (dict(limit_price="100.04"),"invalid run contract tick"),
                               (dict(session_day="2026-12-18"),"expired contract")):
            with self.subTest(changes=changes),self.assertRaisesRegex(ValueError,reason):
                _run_provider_contract("N50",dict(self.terms,**changes),catalog,provider="groww")
        other_catalog=dict(catalog,option=dict(self.option,underlying_exchange_token_raw="101"))
        with self.assertRaisesRegex(ValueError,"run contract underlying mismatch"):
            _run_provider_contract("N50",self.terms,other_catalog,provider="groww")

    def test_staging_never_uses_the_data_broker_or_an_unbound_account(self):
        from gb_backend.execution import pg_order_lifecycle as ledger

        for route,reason in (
            (dict(execution_account_id=str(self.account),
                  providers=dict(data_account_id="groww",execution_account_id="kotak")),
             "execution_contract_provider_not_supported"),
            (dict(execution_account_id=str(uuid4()),
                  providers=dict(data_account_id="groww",execution_account_id="groww")),
             "execution_route_changed"),
        ):
            run=dict(execution_account_id=self.account,instrument="N50",route_binding=route,
                snapshot=dict(source="live_observation_only",session_day=self.terms["session_day"]))
            with self.subTest(route=route),patch.object(ledger,"_live_run",return_value=run), \
                    patch.object(ledger,"q") as db,patch("groww_instruments.resolve_live_option_identity") as lookup:
                with self.assertRaisesRegex(Denied,reason):
                    ledger.stage_live_order_attempt("db",uuid4(),uuid4(),uuid4(),uuid4(),0,self.terms,{})
                db.assert_not_called()
                lookup.assert_not_called()


class SavedExecutionAdapterTests(unittest.TestCase):
    def setUp(self):
        from gb_backend.execution import live_dispatch as dispatch,live_reconciliation as worker
        from gb_backend.execution import pg_order_lifecycle as ledger
        self.dispatch,self.worker,self.ledger=dispatch,worker,ledger
        self.owner,self.run,self.account,self.attempt=(uuid4() for _ in range(4))
        self.now=datetime(2026,12,9,5,tzinfo=timezone.utc)
        self.route=dict(execution_account_id=str(self.account),
            providers=dict(data_account_id="groww",execution_account_id="kotak"))
        self.row=dict(execution_account_id=self.account,route_binding=self.route,stop_requested=False)
        self.state=dict(account_id=str(self.account),session_day="2026-12-09",pending_bindings=[])
        self.auth=SimpleNamespace(paper_worker_workspace=self.workspace)

    @contextmanager
    def workspace(self,owner):
        self.assertEqual(owner,self.owner)
        yield "db"

    def query(self,c,sql,**params):
        self.assertEqual(params["u"],self.owner)
        value="kotak" if "SELECT provider" in sql else False
        return SimpleNamespace(scalar=lambda:value)

    def test_uncertified_kotak_strategy_does_not_fall_back_to_its_groww_data_feed(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch.object(self.dispatch,"live_runtime_available",return_value=True))
            stack.enter_context(patch.object(self.ledger,"require_active_live_run",return_value=self.row))
            lookup=stack.enter_context(patch.object(self.ledger,"q",side_effect=self.query))
            drive=stack.enter_context(patch.object(self.worker,"_drive_certification_cycle"))
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                self.worker.drive_active_live_run(self.auth,self.owner,self.run)
            self.assertEqual(lookup.call_args.kwargs,{"u":self.owner,"a":self.account})
            drive.assert_not_called()
            lookup.return_value=SimpleNamespace(scalar=lambda:"groww")
            lookup.side_effect=None
            with self.assertRaisesRegex(Denied,"execution_route_changed"):
                self.worker.drive_active_live_run(self.auth,self.owner,self.run)
            drive.assert_not_called()

    def test_stopped_kotak_never_claimed_exit_requires_manual_without_retirement_or_wire(self):
        from contextlib import ExitStack
        self.row["stop_requested"]=True
        state=dict(self.state,pending_bindings=[str(self.attempt)],
                   legs=[{"remaining_quantity":50}])
        adapter=SimpleNamespace(clock=lambda:self.now,reconcile=Mock())
        with ExitStack() as stack:
            for module,name,reply in (
                (self.dispatch,"live_runtime_available",True),
                (self.dispatch,"active_execution_adapter",adapter),
                (self.ledger,"require_active_live_run",self.row),
                (self.ledger,"read_live_run_state",state),
                (self.ledger,"read_live_attempt",dict(event_index=1)),
                (self.dispatch,"dispatch_state",dict(state="not_claimed")),
            ):
                stack.enter_context(patch.object(module,name,return_value=reply))
            stack.enter_context(patch.object(self.ledger,"q",side_effect=self.query))
            retire=stack.enter_context(patch.object(self.ledger,"retire_unsubmitted_entry"))
            submit=stack.enter_context(patch.object(self.dispatch,"submit_reserved_live_attempt"))
            cancel=stack.enter_context(patch.object(self.dispatch,"cancel_reserved_live_attempt"))
            result=self.worker.drive_active_live_run(self.auth,self.owner,self.run)
        self.assertEqual(result["state"],"kotak_unsubmitted_exit_requires_manual_reconciliation")
        self.assertEqual(result["attempt_id"],str(self.attempt))
        self.assertFalse(result["live_orders_enabled"])
        self.assertEqual(state["legs"][0]["remaining_quantity"],50)
        for action in (adapter.reconcile,retire,submit,cancel):action.assert_not_called()

    def test_saved_strategy_uses_shared_dispatch_and_kotak_wire_in_simulation(self):
        from contextlib import ExitStack
        from ipaddress import IPv4Address
        from types import MappingProxyType
        import json
        from gb_backend.brokers.common import native_execution
        from gb_backend.brokers.kotak import kotak_egress
        from gb_backend.workspace import kotak

        terms=dict(reference="GB0123456789ABCDEF12",symbol="GB-OPTION",
            exchange="NSE",segment="FNO",product="MIS",side="buy",
            quantity=50,limit_price="100.05",session_day="2026-12-09")
        identity=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",
            expiry="2026-12-10",strike="25000",option_type="CE",lot_size=50,tick_size="0.05")
        identity["trading_symbol"]=terms["symbol"]
        native=dict(identity,provider="kotak",instrument_key="321",trading_symbol="KOTAK-OPTION",
            freeze_quantity=500,tick_size_verified=True,master_day=terms["session_day"])
        session=Mock(trust_env=False,proxies={})
        lease=kotak_egress.ExecutorSession("https://cis.kotaksecurities.com",
            MappingProxyType({"Auth":"fixture","Sid":"fixture"}),session,IPv4Address("8.8.8.8"),
            self.now.date(),b"fixture",b"fixture")
        self.auth.broker_key="fixture"
        self.auth.kotak_live_execution_enabled=True
        self.auth.certify_kotak_live_attempt=Mock(side_effect=lambda **kw:dict(
            broker_whitelist_verified=True,operator_approved=True,claim_id=kw["claim_id"],authority="entry",
            permit_until=(self.now+__import__("datetime").timedelta(minutes=5)).isoformat()))
        saved=dict(run_id=self.run,account_id=self.account,terms=terms,contract=identity,event_index=0)
        risk=dict(digest="fixture-digest",policy=dict(emergency_latched=False))
        preflight=dict(run_id=str(self.run),account_id=str(self.account),
            session_day=terms["session_day"],observed_at=self.now.isoformat(),state="review_passed",
            execution_eligible=False,live_orders_enabled=False,account_risk_digest=risk["digest"],
            oldest_broker_observed_at=self.now.isoformat(),
            risk={"blockers":[]},contract=native,preflight=dict(reference=terms["reference"],
                instrument_key="321",side="buy",quantity=50,limit_price="100.05",
                broker_observed_at=self.now.isoformat()))
        claims={}
        projected={}
        candidate=dict(contract=identity,side="buy",quantity=50)
        def run_candidate(_scope,owner,run,**ports):
            self.assertEqual(ports["read_limit"](owner,self.account,candidate),{"validated":True})
            return ports["dispatch_reserved"](self.attempt)
        def send(u,a,t,report,claim_id):
            self.assertEqual(claim_id,claims[self.attempt])
            return kotak.submit_claimed_kotak_order(self.auth,u,self.run,self.attempt,a,t,report,claim_id,
                session=session,lease=lease,registered_ip="8.8.8.8",clock=lambda:self.now)
        def claim(_c,_u,a,claim_id,_now):
            if a in claims:raise Denied("dispatch_already_claimed")
            claims[a]=claim_id
            return dict(account_id=self.account,terms=terms)
        def query(_c,sql,/,**params):
            self.assertEqual(params["u"],self.owner)
            if "kotak_wire_consumptions" in sql:
                return SimpleNamespace(scalar=lambda:params["claim"])
            if "broker_dispatch_claims" in sql:
                return SimpleNamespace(scalar=lambda:self.now if claims.get(params["a"])==params["claim"] else None)
            return SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:
                dict(canonical_account_id="FIXTURE",envelope=b"fixture-envelope")))
        def persist(_c,_u,a,claim_id,ack,*,transport=None):
            self.assertIsNotNone(transport)
            self.assertEqual(claims[a],claim_id)
            projected.update(acknowledgement=ack)
        provider=SimpleNamespace(clock=lambda:self.now,read_preflight=lambda *_:preflight,
            prove_account_risk=lambda *_:True,validate_limit=lambda *_:{"validated":True},
            reconcile=Mock(),submit_after_claim=send,permit_submit=Mock(),entry_window_open=lambda *_:True)
        with ExitStack() as stack:
            for module,name,settings in (
                (self.dispatch,"live_runtime_available",dict(return_value=True)),
                (self.dispatch,"_ACTIVE_EXECUTION_ADAPTERS",dict(new={"kotak":Mock(return_value=provider)})),
                (self.ledger,"require_active_live_run",dict(return_value=self.row)),
                (self.ledger,"read_live_run_state",dict(side_effect=lambda *_:dict(
                    self.state,pending_bindings=[str(self.attempt)] if self.attempt in claims else []))),
                (self.ledger,"q",dict(side_effect=self.query)),
                (self.ledger,"read_live_attempt",dict(return_value=saved)),
                (self.ledger,"live_account_risk_scope",dict(return_value=risk)),
                (self.worker,"prepare_saved_live_bundle",dict(return_value=({},None,60))),
                (self.worker,"_drive_certification_cycle",dict(side_effect=run_candidate)),
                (self.dispatch,"_saved_execution_route",dict(return_value=(self.account,"kotak"))),
                (self.dispatch,"claim_dispatch",dict(side_effect=claim)),
                (self.dispatch,"record_dispatch_outcome",dict(side_effect=persist)),
                (self.dispatch,"dispatch_state",dict(side_effect=lambda *_:dict(projected))),
                (kotak,"q",dict(side_effect=query)),
                (kotak,"decrypt_token",dict(return_value="fixture-consumer")),
                (kotak_egress,"recheck_bound_account_egress",dict(return_value={"configured_ip_matches":True})),
            ):
                stack.enter_context(patch.object(module,name,**settings))
            wire=stack.enter_context(patch.object(native_execution,"request",return_value={"stat":"Ok","nOrdNo":"TEST-ACK"}))
            result=self.worker.drive_active_live_run(self.auth,self.owner,self.run)
            self.assertEqual(result["acknowledgement"]["order_id"],"TEST-ACK")
            self.assertFalse(result["acknowledgement"]["confirmed_fill"])
            with self.assertRaisesRegex(Denied,"dispatch_already_claimed"):
                self.dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt,report=preflight)
            wire.assert_called_once()
            self.assertEqual(wire.call_args.args[1],"POST")
            self.assertTrue(wire.call_args.args[2].endswith("/quick/order/rule/ms/place"))
            self.assertEqual(json.loads(wire.call_args.kwargs["data"]["jData"])["ig"],terms["reference"])


class KotakObservationRunTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.run,self.strategy,self.data,self.account=(uuid4() for _ in range(5))
        self.now=datetime(2026,12,9,5,tzinfo=timezone.utc)
        self.day="2026-12-09"
        self.route=dict(data_mode="own",data_account_id=str(self.data),backup_account_id=None,
            execution_account_id=str(self.account),revision=3,source_role="primary",scope="saved_default",
            live_orders_enabled=False,providers=dict(data_account_id="groww",execution_account_id="kotak"))

    def test_kotak_registration_is_stopped_and_never_enables_an_order(self):
        from gb_backend.execution import pg_order_lifecycle as ledger

        writes=[]
        actual="kotak"
        def query(c,sql,/,**p):
            self.assertEqual(p["u"],self.owner)
            if "SELECT provider" in sql:
                return SimpleNamespace(scalar=lambda:"groww" if p["a"]==self.data else actual)
            if "SELECT strategy_id" in sql:
                return SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:None))
            self.assertIn("INSERT INTO gb_private.strategy_runs",sql)
            writes.append(p)

        def register(active):
            return ledger.register_live_observation_run(None,self.owner,self.run,strategy_id=self.strategy,
                strategy_revision="a"*64,dataset_digest="b"*64,instrument="N50",name="fixture",
                route=self.route,session_day=self.day,active=active)

        with patch.object(ledger,"q",side_effect=query),patch.object(ledger,"_observed_scope"):
            snapshot=register(False)
            self.assertEqual(snapshot["source"],"live_observation_only")
            self.assertFalse(snapshot["execution_eligible"])
            self.assertFalse(snapshot["live_orders_enabled"])
            self.assertEqual((writes[0]["status"],writes[0]["stop"]),("interrupted",True))
            with self.assertRaisesRegex(ValueError,"unsupported execution account"):
                register(True)
            actual="groww"
            with self.assertRaisesRegex(ValueError,"unsupported execution account"):
                register(False)
            self.assertEqual(len(writes),1)

    def test_kotak_preview_never_reads_or_reconciles_through_groww(self):
        from gb_backend.execution import live_reconciliation as worker,pg_order_lifecycle as ledger
        @contextmanager
        def scope(actor):
            self.assertEqual(actor,self.owner)
            yield "workspace"
        auth=SimpleNamespace(paper_worker_workspace=scope,
            groww_sessions=SimpleNamespace(clock=lambda:self.now),live_execution_preflight=True,
            read_saved_execution_preflight=Mock(),reconcile_saved_live_attempt=Mock())
        row=dict(route_binding=self.route)
        state=dict(account_id=str(self.account),session_day=self.day,pending_bindings=[])
        fence=(1,"stable")
        with patch.object(worker,"_saved_market_scope",return_value=(row,{},state,fence)),patch.object(
                worker,"prepare_saved_live_bundle",return_value=({},fence,worker._minute(self.now))),patch.object(
                worker,"reserve_next_saved_live_action",return_value={
                    "state":"fresh_execution_limit_required","candidate":{"side":"buy"}}) as preview,patch.object(
                ledger,"record_live_review_checkpoint",return_value=True) as checkpoint:
            result=worker.supervise_saved_live_run(auth,self.owner,self.run)
            self.assertEqual(result["state"],"kotak_candidate_needs_execution_preflight")
            self.assertEqual(result["candidate_count"],1)
            self.assertFalse(result["live_orders_enabled"])
            self.assertNotIn("limit_evidence",preview.call_args.kwargs)
            self.assertEqual(checkpoint.call_args.args[-1]["candidates"],[{}])
            pending=uuid4()
            state["pending_bindings"]=[str(pending)]
            with patch("gb_backend.workspace.kotak.recover_kotak_saved_strategy_attempt",
                       side_effect=Denied("fixture_unavailable")) as recover:
                self.assertEqual(worker.supervise_saved_live_run(auth,self.owner,self.run)["state"],
                    "kotak_read_only_pending_reconciliation")
                self.assertEqual(recover.call_args.args,(auth,self.owner,self.run,pending))
        auth.read_saved_execution_preflight.assert_not_called()
        auth.reconcile_saved_live_attempt.assert_not_called()


class SavedLiveLaunchTests(unittest.TestCase):
    def test_launch_uses_selected_account_without_fallback_or_bypassing_policy(self):
        from contextlib import ExitStack
        from gb_backend.execution import live_dispatch,live_reconciliation
        from gb_backend.workspace import trading

        owner,account,strategy=(uuid4() for _ in range(3))
        route=dict(execution_account_id=str(account),providers={
            "data_account_id":"groww","execution_account_id":"kotak"})
        request=dict(confirm_live=True,strategy_id=str(strategy),source_id=str(strategy),
            route={},snapshot_hash="a"*64)
        policy=dict(max_quantity=100,max_gross="10000",max_account_gross="10000",
            max_daily_loss="100",daily_cost_reserve="10",max_spread_bps="25",emergency_latched=False)
        @contextmanager
        def scope(_):
            yield "workspace",owner
        auth=trading.TradingMixin()
        auth.workspace=scope
        auth._bind_paper_worker=Mock(return_value=(owner,route,None))
        auth._chart_account=Mock()
        with ExitStack() as stack:
            stack.enter_context(patch.object(live_dispatch,"live_runtime_available",return_value=True))
            lookup=stack.enter_context(patch.object(live_reconciliation,"_active_execution_provider",return_value="kotak"))
            selected=stack.enter_context(patch.object(live_dispatch,"active_execution_adapter",
                side_effect=Denied("live_provider_not_certified")))
            register=stack.enter_context(patch.object(live_reconciliation,"register_saved_live_supervisor"))
            stack.enter_context(patch("gb_backend.strategy.pg_paper_start.selected_template",return_value={"strategy_id":strategy,"settings":{"general":{},"ind":{},"cases":[{"on":True}]}}))
            stack.enter_context(patch.object(trading,"q",return_value=SimpleNamespace(
                mappings=lambda:SimpleNamespace(first=lambda:policy))))
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                auth.start_live_template("fixture",request)
            selected.assert_called_once_with(auth,owner,"kotak")
            self.assertEqual(lookup.call_args.args[2],{"execution_account_id":account,"route_binding":route})
            register.assert_not_called()
            auth._chart_account.assert_not_called()
            port=SimpleNamespace(require_saved_session=Mock())
            selected.side_effect=None
            selected.return_value=port
            policy["emergency_latched"]=True
            with self.assertRaisesRegex(Denied,"emergency_latched"):
                auth.start_live_template("fixture",request)
            port.require_saved_session.assert_not_called()
            register.assert_not_called()
            policy["emergency_latched"]=False
            self.assertTrue(auth.start_live_template("fixture",request)["live_orders_enabled"])
            port.require_saved_session.assert_called_once_with("workspace",account)
            self.assertIs(register.call_args.kwargs["active"],True)


class KotakWholeRouteTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.run,self.attempt,self.account=(uuid4() for _ in range(4))
        self.now=datetime(2026,12,9,5,tzinfo=timezone.utc)
        self.auth=SimpleNamespace(paper_worker_workspace=self.workspace,reconcile_saved_live_attempt=Mock())

    @contextmanager
    def workspace(self,actor):
        self.assertEqual(actor,self.owner)
        yield "db"

    def test_known_provider_controls_read_only_recovery_without_any_fallback(self):
        from gb_backend.execution import live_reconciliation as worker,pg_order_lifecycle as ledger
        from gb_backend.workspace import kotak

        with patch.object(ledger,"_live_run",return_value={"run":"fixture"}),patch.object(
                worker,"_active_execution_provider",return_value="kotak") as route,patch.object(
                kotak,"recover_kotak_saved_strategy_attempt",return_value="read-kotak") as read:
            args=(self.auth,self.owner,self.run,self.attempt)
            self.assertEqual(worker._observe_saved_execution_attempt(*args,clock=lambda:self.now),"read-kotak")
            self.assertEqual(read.call_args.args,args)
            self.auth.reconcile_saved_live_attempt.assert_not_called()
            route.return_value="groww"
            worker._observe_saved_execution_attempt(*args,clock=lambda:self.now)
            self.auth.reconcile_saved_live_attempt.assert_called_once_with(self.owner,self.run,self.attempt)
            route.return_value="upstox"
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                worker._observe_saved_execution_attempt(*args,clock=lambda:self.now)

    def test_active_kotak_port_requires_private_host_permissions_and_rechecks_account(self):
        from gb_backend.brokers.kotak import kotak_egress
        from gb_backend.execution import live_dispatch
        from types import MappingProxyType
        from ipaddress import IPv4Address
        self.auth.kotak_live_execution_enabled=True
        with patch.object(live_dispatch,"live_runtime_available",return_value=True):
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                live_dispatch.active_execution_adapter(self.auth,self.owner,"kotak")
            session=Mock()
            lease=kotak_egress.ExecutorSession("https://cis.kotaksecurities.com",MappingProxyType({}),
                session,IPv4Address("8.8.8.8"),self.now.date(),b"fixture",b"fixture")
            context=dict(owner_id=self.owner,account_id=self.account,session=session,lease=lease,
                registered_ip="8.8.8.8",operator_approved=True,broker_whitelist_verified=True)
            self.auth.certified_kotak_executor_context=Mock(return_value=context)
            self.auth.read_approved_kotak_strategy_terms=Mock()
            self.auth.read_certified_kotak_exit_catalog=Mock()
            self.auth.certify_kotak_live_attempt=Mock()
            for port in ("check_kotak_recovery_grant","certified_kotak_recovery_context","read_kotak_recovery_terms",
                         "read_certified_kotak_recovery_exit_catalog","permit_kotak_recovery_claim",
                         "permit_kotak_recovery_cancel","finish_kotak_verified_flat"):
                setattr(self.auth,port,Mock())
            adapter=live_dispatch.active_execution_adapter(self.auth,self.owner,"kotak")
            adapter.require_saved_session("db",self.account)
            # A valid aggregate clock cannot hide a stale broker source clock.
            from datetime import timedelta
            proof=dict(account_id=str(self.account),state="review_passed",execution_eligible=False,
                account_risk_verified=True,risk={"blockers":[]},session_day=self.now.date().isoformat(),
                observed_at=self.now.isoformat(),
                oldest_broker_observed_at=(self.now-timedelta(seconds=2)).isoformat(),
                preflight=dict(broker_observed_at=(self.now-timedelta(seconds=1)).isoformat(),
                    side="buy",quantity=25,limit_price="100.05"))
            candidate=dict(contract={"trading_symbol":"FIXTURE"},side="buy",quantity=25)
            self.assertEqual(adapter.validate_limit(proof,self.account,candidate,
                self.now+timedelta(seconds=3))["limit_price"],"100.05")
            with self.assertRaisesRegex(Denied,"execution_preflight_stale"):
                adapter.validate_limit(proof,self.account,candidate,self.now+timedelta(seconds=4))
            with self.assertRaisesRegex(Denied,"kotak_executor_not_certified"):
                adapter.require_saved_session("db",uuid4())
            context["broker_whitelist_verified"]=False
            with self.assertRaisesRegex(Denied,"kotak_executor_not_certified"):
                adapter.require_saved_session("db",self.account)
            session.request.assert_not_called()

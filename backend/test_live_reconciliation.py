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
                   return_value=dict(run_id=self.run,attempt_id=self.attempt)) as lookup:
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

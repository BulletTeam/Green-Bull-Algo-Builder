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

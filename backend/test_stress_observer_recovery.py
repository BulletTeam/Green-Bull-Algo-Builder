"""One fixed diagnostic observer generation, claim before any restart."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock,patch
from gb_backend.reliability.stress import StressObserver,diagnostic_event_id

class Worker:
    def __init__(self,*,alive=False,fail=False,uncertain=False):
        self.alive=alive;self.fail=fail;self.uncertain=uncertain;self.started=0;self.joined=0
    def is_alive(self):return self.alive
    def start(self):
        self.started+=1
        if self.fail:
            self.alive=self.uncertain;raise RuntimeError("fixture start failure")
        self.alive=True
    def join(self):self.joined+=1;self.alive=False

class ObserverRecovery(TestCase):
    def setUp(self):
        self.auth=Mock()
        self.observer=StressObserver(self.auth,warning="0.8",critical="1.8",interval=7)
        self.observer.thread=Worker()
        self.observer.cursor=12

    def test_only_durable_claim_allows_one_dead_worker_restart(self):
        observer=self.observer;record=Mock(return_value=True);worker=Worker()
        self.assertTrue(observer.recovery_status()["restart_available"])
        with patch.object(observer,"_worker",return_value=worker) as factory:
            self.assertEqual(observer.launch_dead_restart(object()),"fenced")
            factory.assert_not_called()
            token=observer.claim_dead_restart(record);record.assert_called_once_with(observer.restart_generation)
            factory.assert_not_called();self.assertFalse(observer.recovery_status()["restart_available"])
            self.assertEqual(observer.launch_dead_restart(token),"started")
            self.assertIs(observer.thread,worker);self.assertEqual(observer.launch_dead_restart(token),"fenced")
            self.assertEqual(worker.started,1);factory.assert_called_once()
            self.assertEqual(observer.cursor,12)
            self.assertEqual((observer.warning,observer.critical,observer.interval),(Decimal("0.8"),Decimal("1.8"),7))
            self.assertEqual(diagnostic_event_id("scope","primary",1,"down","critical"),
                             diagnostic_event_id("scope","primary",1,"down","critical"))
            worker.alive=False
            with self.assertRaisesRegex(ValueError,"budget_exhausted"):observer.claim_dead_restart(record)
        self.auth.assert_not_called()

    def test_active_intentionally_stopped_or_unconfigured_never_claimed(self):
        record=Mock(return_value=True)
        for thread,stopped in ((None,False),(Worker(alive=True),False),(Worker(),True)):
            observer=StressObserver(self.auth);observer.thread=thread
            if stopped:observer.stop.set()
            with self.assertRaisesRegex(ValueError,"not_failed"):observer.claim_dead_restart(record)
        record.assert_not_called()

    def test_journal_failure_consumes_budget_and_never_launches(self):
        observer=self.observer
        with patch.object(observer,"_worker") as factory:
            with self.assertRaisesRegex(RuntimeError,"outage"):
                observer.claim_dead_restart(Mock(side_effect=RuntimeError("outage")))
            self.assertFalse(observer.recovery_status()["restart_available"])
            with self.assertRaisesRegex(ValueError,"budget_exhausted"):observer.claim_dead_restart(Mock(return_value=True))
            factory.assert_not_called()

    def test_close_or_late_fence_invalidates_pending_claim(self):
        for close in (True,False):
            observer=StressObserver(self.auth);observer.thread=Worker()
            token=observer.claim_dead_restart(Mock(return_value=True))
            if close:observer.close()
            else:observer.cancel_dead_restart(token)
            with patch.object(observer,"_worker") as factory:
                self.assertEqual(observer.launch_dead_restart(token),"fenced")
                factory.assert_not_called()
            self.assertTrue(observer.recovery_status()["restart_attempted"])

    def test_start_failure_and_uncertainty_cannot_retry(self):
        for uncertain,label in ((False,"failed"),(True,"start_uncertain")):
            observer=StressObserver(self.auth);prior=Worker();observer.thread=prior
            token=observer.claim_dead_restart(Mock(return_value=True));worker=Worker(fail=True,uncertain=uncertain)
            with patch.object(observer,"_worker",return_value=worker):
                self.assertEqual(observer.launch_dead_restart(token),label)
                self.assertIs(observer.thread,worker if uncertain else prior)
                with self.assertRaisesRegex(ValueError,"budget_exhausted"):observer.claim_dead_restart(Mock(return_value=True))

    def test_concurrent_claims_only_one_and_no_duplicate_worker(self):
        observer=self.observer;record=Mock(return_value=True)
        def claim():
            try:return observer.claim_dead_restart(record)
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=8) as pool:tokens=list(pool.map(lambda _:claim(),range(20)))
        valid=[token for token in tokens if token is not None]
        self.assertEqual(len(valid),1);record.assert_called_once()
        with patch.object(observer,"_worker",return_value=Worker()) as factory:
            self.assertEqual(observer.launch_dead_restart(valid[0]),"started")
            self.assertEqual(observer.launch_dead_restart(valid[0]),"fenced")
            factory.assert_called_once()


    def test_existing_explicit_retained_alert_cursor_preserved_not_enabled_by_recovery(self):
        # No central or provider reads performed by this synthetic worker.
        for opted_in in (False,True):
            observer=StressObserver(self.auth,retained_index_alerts=opted_in)
            observer.thread=Worker()
            retained=observer.retained_index_alerts
            self.assertEqual(retained is not None,opted_in)
            if retained is not None:retained.last_due=123456
            claim=observer.claim_dead_restart(Mock(return_value=True))
            with patch.object(observer,"_worker",return_value=Worker()):
                self.assertEqual(observer.launch_dead_restart(claim),"started")
            self.assertIs(observer.retained_index_alerts,retained)
            if retained is not None:self.assertEqual(retained.last_due,123456)

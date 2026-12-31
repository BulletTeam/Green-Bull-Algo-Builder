"""Claim commit and owner/policy recheck ordering, simulated journal failures."""
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4
from desk_auth import Denied
from gb_backend.reliability.stress import StressObserver
from gb_backend.reliability.stress_observer_recovery import recover_failed_stress_observer
from test_stress_observer_recovery import Worker

class Identity:
    def __init__(self,fail=None,after_claim=None):
        self.n=0;self.fail=fail;self.after_claim=after_claim;self.committed=[]
    @contextmanager
    def transaction(self):
        self.n+=1;n=self.n
        yield n
        if self.fail==n:raise RuntimeError("fixture identity commit unavailable")
        self.committed.append(n)
        if n==1 and self.after_claim:self.after_claim()

class JournalTests(TestCase):
    def setUp(self):
        self.observer=StressObserver(Mock());self.observer.thread=Worker()
        self.actor=uuid4();self.version=datetime(2026,12,4,tzinfo=timezone.utc)
        self.authorize=Mock(return_value=(self.actor,self.version));self.current=Mock(return_value=True)
        self.journal=Mock();self.journal.claim.return_value=True;self.journal.pending.return_value=True;self.journal.finish.return_value=True
        self.worker=Worker()

    def recover(self,identity):
        return recover_failed_stress_observer(identity,self.observer,self.authorize,self.current,journal=self.journal)

    def test_claim_commits_before_start_and_records_fixed_outcome(self):
        identity=Identity()
        def start():
            self.assertEqual(identity.committed,[1]);self.worker.alive=True
        self.worker.start=Mock(side_effect=start)
        with patch.object(self.observer,"_worker",return_value=self.worker):
            r=self.recover(identity)
        self.journal.claim.assert_called_once_with(1,self.observer.restart_generation,self.actor,self.version)
        self.journal.pending.assert_called_once_with(2,self.observer.restart_generation,self.actor,self.version)
        self.journal.finish.assert_called_once_with(2,self.observer.restart_generation,"started")
        self.assertEqual(identity.committed,[1,2]);self.assertEqual(r["outcome"],"started")
        self.assertEqual(r["audit_state"],"recorded");self.assertFalse(r["live_orders_enabled"])

    def test_first_commit_uncertainty_consumes_without_start(self):
        with patch.object(self.observer,"_worker") as worker:
            with self.assertRaises(RuntimeError):self.recover(Identity(fail=1))
            worker.assert_not_called()
            self.assertTrue(self.observer.recovery_status()["restart_attempted"])

    def test_disabled_or_changed_policy_at_boundary_is_fenced(self):
        self.authorize.side_effect=[(self.actor,self.version),(self.actor,self.version+timedelta(seconds=1))]
        with patch.object(self.observer,"_worker") as worker,self.assertRaises(Denied):
            self.recover(Identity())
        worker.assert_not_called();self.journal.finish.assert_called_once_with(2,self.observer.restart_generation,"fenced")

    def test_closed_or_replaced_observer_during_claim_never_starts(self):
        for action in ("closed","replaced"):
            self.setUp()
            identity=Identity(after_claim=self.observer.close if action=="closed" else lambda:setattr(self.current,"return_value",False))
            with patch.object(self.observer,"_worker") as worker:
                r=self.recover(identity)
            worker.assert_not_called();self.assertEqual(r["outcome"],"fenced")

    def test_lost_result_commit_is_explicit_and_no_retry(self):
        identity=Identity(fail=2)
        with patch.object(self.observer,"_worker",return_value=self.worker) as worker:
            r=self.recover(identity)
            self.assertEqual(r["outcome"],"started");self.assertEqual(r["audit_state"],"outcome_unavailable")
            with self.assertRaisesRegex(ValueError,"budget_exhausted"):self.recover(Identity())
            worker.assert_called_once()

"""Server-side saved backtest authorization and post-compute revision recheck."""
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4
import unittest
from desk_auth import Denied
from gb_backend.workspace.trading import TradingMixin
from gb_backend.strategy import revision_review
from gb_backend.database import builder_history


class SavedBacktestAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.owner=uuid4()
        self.sid=str(uuid4())
        self.digest="a"*64
        self.identity=dict(strategy_id=self.sid,snapshot_hash=self.digest)
        self.coverage=dict(state="verified",coverage_token="b"*64,max_days=2,
                           through_date="2026-11-27",covered_dates=["2026-11-27","2026-11-26"])
        self.body=dict(self.identity,days=2,coverage_token=self.coverage["coverage_token"])
        self.archive_proof=patch.object(builder_history,"saved_backtest_availability",return_value=self.coverage)
        self.prove=self.archive_proof.start()
        self.addCleanup(self.archive_proof.stop)
        self.saved=dict(strategy_id=self.sid,snapshot_hash=self.digest,instrument="N50",
                        settings=dict(general={},ind={},cases=[{}]))
        self.conn=object()
        self.reader=object()
        self.events=[]
        outer=self
        class Host(TradingMixin):
            market_reader=outer.reader
            @contextmanager
            def workspace(self,token):
                if token!="owner-token":raise Denied("authentication_required")
                outer.events.append("scope")
                yield outer.conn,outer.owner
        self.host=Host()

    def test_exact_revision_is_rechecked_before_release(self):
        result=dict(backtest_performed=True,execution_eligible=False,live_orders_enabled=False)
        with patch.object(revision_review,"owned_revision",return_value=self.saved) as select, \
             patch.object(builder_history,"run_saved_backtest",return_value=result) as run:
            self.assertIs(self.host.backtest_saved_strategy("owner-token",self.body),result)
        self.assertEqual(select.call_count,2)
        for call in select.call_args_list:
            self.assertEqual(call.args,(self.conn,self.owner,self.sid,self.digest))
        run.assert_called_once_with(self.reader,self.saved,dict(
            first="2026-11-26",last="2026-11-27",instrument="N50"))
        self.prove.assert_called_once_with(self.reader,self.saved)

    def test_no_unauthenticated_or_cross_owner_compute_and_no_client_settings(self):
        with patch.object(revision_review,"owned_revision",side_effect=Denied("not_found")), \
             patch.object(builder_history,"run_saved_backtest") as run:
            for token,body in (("bad-token",self.body),("owner-token",self.body)):
                with self.assertRaises(Denied):self.host.backtest_saved_strategy(token,body)
            with self.assertRaises(ValueError):
                self.host.backtest_saved_strategy("owner-token",dict(self.body,settings={}))
            run.assert_not_called()
            self.prove.assert_not_called()

    def test_coverage_releases_only_if_owner_revision_remains_current(self):
        with patch.object(revision_review,"owned_revision",side_effect=[self.saved,Denied("not_found")]), \
             patch.object(builder_history,"run_saved_backtest") as run:
            with self.assertRaises(Denied):
                self.host.backtest_saved_strategy("owner-token",self.identity,coverage_only=True)
            self.prove.assert_called_once_with(self.reader,self.saved)
            run.assert_not_called()

    def test_archived_during_compute_never_releases_result(self):
        with patch.object(revision_review,"owned_revision",side_effect=[self.saved,Denied("not_found")]), \
             patch.object(builder_history,"run_saved_backtest",return_value={"private":"fixture"}) as run:
            with self.assertRaises(Denied):
                self.host.backtest_saved_strategy("owner-token",self.body)
            run.assert_called_once()


if __name__=="__main__":unittest.main()

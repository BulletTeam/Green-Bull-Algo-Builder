from contextlib import nullcontext
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4
import os

from auto_private_upstox_equity import choose_day, decision, protected, read_cursor, read_progress, store_cursor
from private_upstox_equity import acquire, planned_missing


class AutomaticDailyFixtures(TestCase):
    def test_already_present_means_zero_provider_auth_or_data_requests(self):
        today,day=date(2026,12,16),date(2026,12,15)
        account,owner=uuid4(),uuid4()
        identity=Mock()
        principal,workspace=Mock(),Mock()
        principal.execute.return_value.scalar_one_or_none.return_value="owner"
        workspace.execute.return_value.scalars.return_value=["INE848E01016"]
        identity.identity.transaction.return_value=nullcontext(principal)
        identity.workspaces.workspace.return_value=nullcontext(workspace)
        transport,session=Mock(),Mock()
        card=SimpleNamespace(isin="INE848E01016",evidence_digest="a"*64,listed_on=None)
        with patch("private_upstox_intake._binding",return_value=(account,"subject","pin","fixture")), \
             patch("private_upstox_equity.selected_account",return_value="pin"), \
             patch("private_upstox_equity.reviewed_equities",return_value=[card]):
            report=acquire(identity,owner,day,day,day,Mock(),today=today,missing_only=True,
                           pinned_account=account,transport=transport,session_factory=session)
        self.assertEqual(report["state"],"sweep_finished")
        self.assertEqual(report["stored_rows"],0)
        self.assertFalse(report["coverage_verified"])
        transport.assert_not_called()
        session.assert_not_called()
        query,bind=workspace.execute.call_args.args
        self.assertIn("gb_private.upstox_equity_daily",str(query))
        self.assertEqual(bind,dict(u=owner,a=account,keys=[card.isin],d=day))

    def test_exact_single_day_acquisition_and_no_false_coverage(self):
        today,day=date(2026,12,16),date(2026,12,15)
        account,owner=uuid4(),uuid4()
        identity=Mock()
        principal,workspace=Mock(),Mock()
        principal.execute.return_value.scalar_one_or_none.return_value="owner"
        workspace.execute.return_value.scalar_one.return_value=False
        workspace.execute.return_value.scalars.return_value=[]
        identity.identity.transaction.return_value=nullcontext(principal)
        identity.workspaces.workspace.return_value=nullcontext(workspace)
        transport=Mock(side_effect=[(200,{"data":{"user_id":"subject","is_active":True}}),
            (200,{"status":"success","data":{"candles":[["2026-12-15T00:00:00+05:30",2,3,1,2,100,0]]}})])
        session=MagicMock()
        card=SimpleNamespace(isin="INE848E01016",evidence_digest="a"*64,listed_on=None)
        publisher=Mock(return_value="stored")
        with patch("private_upstox_intake._binding",return_value=(account,"subject","pin","fixture")), \
             patch("private_upstox_equity.selected_account",return_value="pin"), \
             patch("private_upstox_equity.reviewed_equities",return_value=[card]):
            report=acquire(identity,owner,day,day,day,publisher,today=today,missing_only=True,
                           pinned_account=account,transport=transport,session_factory=session,wait=Mock())
        self.assertEqual(report["stored_rows"],1)
        self.assertFalse(report["coverage_verified"])
        self.assertTrue(transport.call_args.args[1].endswith("/NSE_EQ%7CINE848E01016/days/1/2026-12-15/2026-12-15"))
        self.assertEqual(publisher.call_args.args[1:4],(owner,account,"pin"))

    def test_private_cursor_is_scoped_and_never_skips_failed_item(self):
        owner,account=uuid4(),uuid4()
        day=date(2026,12,15)
        marker="INE848E01016"
        with TemporaryDirectory() as path:
            fd=protected(Path(path))
            try:
                store_cursor(fd,owner,account,day,day,marker)
                self.assertEqual(read_cursor(fd,owner,account,day,day),marker)
                self.assertEqual(read_cursor(fd,owner,uuid4(),day,day),"")
            finally:os.close(fd)
        self.assertEqual(decision(marker,{"state":"upstox_token_rejected"}),(marker,"upstox_token_rejected"))
        self.assertEqual(decision(marker,{"state":"universe_unavailable"}),(marker,"universe_unavailable"))
        self.assertEqual(decision(marker,{"state":"deferred_retry"}),("","deferred_retry"))
        self.assertEqual(decision(marker,{"state":"deferred_retry"},retried=True),("","sweep_finished_deferred"))

    def test_day_boundary_does_not_drop_unfinished_prior_day(self):
        today=date(2026,12,17)
        old,new=date(2026,12,15),date(2026,12,16)
        progress=dict(day=old,universe_day=old,after="INE848E01016",finished=False)
        reviewed=lambda day: "open" if day in (old,new) else "unknown"
        self.assertEqual(choose_day(today,None,progress,reviewed),(old,"selected"))
        self.assertEqual(choose_day(today,new,progress,reviewed),(None,"unfinished_prior_day"))
        progress["finished"]=True
        self.assertEqual(choose_day(today,None,progress,reviewed),(new,"selected"))
        self.assertEqual(choose_day(date(2027,1,1),None,progress,reviewed),(None,"backlog_stale"))

    def test_completed_queue_picks_earliest_reviewed_successor(self):
        today=date(2026,12,18)
        old,middle,new=date(2026,12,15),date(2026,12,16),date(2026,12,17)
        progress=dict(day=old,universe_day=old,after="",finished=True)
        self.assertEqual(choose_day(today,None,progress,lambda d:"open" if d in (middle,new) else "closed"),(middle,"selected"))
        self.assertEqual(choose_day(today,None,progress,lambda d:"open" if d==new else "unknown"),
                         (None,"reviewed_scope_unavailable"))

    def test_2631_present_never_consume_48_slots_before_missing_tail(self):
        owner,account=uuid4(),uuid4()
        day=date(2026,12,15)
        pool,conn=Mock(),Mock()
        pool.workspace.return_value=nullcontext(conn)
        cards=[SimpleNamespace(isin=f"IN{i:09d}0",listed_on=None) for i in range(2648)]
        conn.execute.return_value.scalars.return_value=[c.isin for c in cards[:2631]]
        with patch("private_upstox_equity.selected_account",return_value="pin"):
            due,missing,skipped=planned_missing(pool,owner,account,"pin",cards,day,"",48)
        self.assertEqual((due,missing,skipped),(cards[2631:],17,2631))
        conn.execute.assert_called_once()
        self.assertIn("gb_private.upstox_equity_daily",str(conn.execute.call_args.args[0]))

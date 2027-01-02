"""Read-before-fetch exact shared/private spot and bounded scheduler fixtures."""
from contextlib import nullcontext
from datetime import date, datetime, timezone, timedelta
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from gb_backend.database.derivative_plans import wall_bounds
import private_upstox_auto_spot as auto

NOW=datetime(2026,12,15,8,tzinfo=timezone.utc)
DAY=date(2026,12,14)
GRID=("1"*64,[[555,557]])
OWNER,ACCOUNT=uuid4(),uuid4()
PIN=(ACCOUNT,(1,NOW))


class AutoSpotTests(TestCase):
    def test_exact_shared_source_grid_not_row_count_or_union(self):
        reader=Mock(service="reader")
        c=Mock()
        reader.transaction.return_value=nullcontext(c)
        lo,_=wall_bounds(DAY,DAY)
        proof=dict(status="open",source_review={"fetched_at":NOW.isoformat()},
                   spans=GRID[1],evidence_digest=GRID[0])
        with (patch.object(auto,"calendar_rows",return_value={}),
              patch.object(auto,"reviewed_calendar_day",return_value=proof)):
            c.execute.return_value.scalars.return_value.all.return_value=[lo+555,lo+556]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("shared_complete",GRID))
            self.assertEqual(c.execute.call_args.args[1]["source"],"upstox_spot")
            # A missing reviewed minute is still a gap even when another minute exists outside the span.
            c.execute.return_value.scalars.return_value.all.return_value=[lo+555,lo+557]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("partial",GRID))
            # Complete continuous session plus stored closing-auction minutes is complete;
            # the extra minutes are never rewritten or deleted.
            c.execute.return_value.scalars.return_value.all.return_value=[lo+555,lo+556,lo+930,lo+931]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("shared_complete",GRID))
            c.execute.return_value.scalars.return_value.all.return_value=[lo+930]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("partial",GRID))
            proof["source_review"]=None
            c.reset_mock()
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("calendar_stale",None))
            c.execute.assert_not_called()
        with self.assertRaises(ValueError):
            auto._read_market(reader,"BN",NOW.date(),NOW)

    def test_calendar_change_and_complete_sources_never_fetch(self):
        fake=Mock()
        with (patch.object(auto,"_role",return_value="owner"),
              patch.object(auto,"_binding",return_value=(ACCOUNT,"UCC",PIN[1],"fixture")),
              patch.object(auto,"assess",side_effect=[
                   ("shared_complete",GRID),("private_complete",GRID),("missing",GRID),
                   ("missing",("3"*64,GRID[1]))])):
            r=auto.run(Mock(),OWNER,now=NOW,lookback=3,limit=1,instruments=["BN"],fetch_one=fake)
        fake.assert_not_called()
        self.assertEqual((r["eligible"],r["attempted"]),(1,0))
        self.assertEqual(r["receipts"][0]["state"],"calendar_changed")
        self.assertFalse(r["coverage_verified"])

    def test_bounded_selected_owner_fetch_receives_pinned_review(self):
        fake=Mock(return_value={"state":"stored"})
        identity=Mock()
        with (patch.object(auto,"_role",return_value="owner"),
              patch.object(auto,"_binding",return_value=(ACCOUNT,"UCC",PIN[1],"fixture")),
              patch.object(auto,"assess",return_value=("missing",GRID))):
            r=auto.run(identity,OWNER,now=NOW,lookback=3,limit=1,instruments=["BN"],fetch_one=fake)
        fake.assert_called_once_with(identity,OWNER,"BN","2026-12-14",pin=PIN,
            resume=True,today=NOW.date(),expected_review=GRID)
        self.assertEqual((r["eligible"],r["selected"],r["attempted"]),(3,1,1))
        self.assertNotIn("fixture",str(r))

    def test_either_complete_source_skips_provider_and_none_is_explicit(self):
        f=Mock()
        with (patch.object(auto,"_role",return_value="owner"),
              patch.object(auto,"_binding",return_value=(ACCOUNT,"UCC",PIN[1],"fixture")),
              patch.object(auto,"assess",side_effect=[("private_complete",GRID),("calendar_unknown",None)])):
            yes=auto.run(Mock(),OWNER,now=NOW,lookback=1,instruments=["BN"],fetch_one=f)
            no=auto.run(Mock(),OWNER,now=NOW,lookback=1,instruments=["BN"],fetch_one=f)
        f.assert_not_called()
        self.assertEqual((yes["state"],no["state"]),("no_eligible_gap","reviewed_sessions_unavailable"))

    def test_read_private_proves_digest_account_and_exact_calendar_grid(self):
        from gb_backend.database.derivative_plans import epoch_bounds
        p=Mock(service="workspace")
        c=Mock()
        p.workspace.return_value=nullcontext(c)
        t=epoch_bounds(DAY,DAY)[0]+555*60
        b=auto.archive.minute_batch("BN",DAY.isoformat(),GRID[0],GRID[1],
            [[t,10,11,9,10,0,None],[t+60,10,11,9,10,1,None]],today=NOW.date())
        c.execute.return_value.mappings.return_value.first.return_value=dict(digest=auto.digest(b),payload=b)
        with patch.object(auto.archive,"selected_account",return_value=PIN[1]):
            self.assertEqual(auto._read_private(p,OWNER,*PIN,"BN",DAY,GRID,NOW.date()),"private_complete")
            self.assertEqual(auto._read_private(p,OWNER,*PIN,"BN",DAY,("9"*64,GRID[1]),NOW.date()),"private_conflict")
        c.reset_mock()
        with patch.object(auto.archive,"selected_account",return_value=(2,NOW)):
            self.assertEqual(auto._read_private(p,OWNER,*PIN,"BN",DAY,GRID,NOW.date()),"account_unavailable")
        c.execute.assert_not_called()

    def test_shared_anomaly_partial_and_race_do_not_refetch(self):
        fetch=Mock()
        with (patch.object(auto,"_role",return_value="owner"),
              patch.object(auto,"_binding",return_value=(ACCOUNT,"UCC",PIN[1],"fixture")),
              patch.object(auto,"_read_market",side_effect=[
                   ("shared_out_of_session",GRID),("partial",GRID),("shared_complete",GRID),
                   ("missing",GRID),("partial",GRID)]),
              patch.object(auto,"_read_private",return_value="absent")):
            report=auto.run(Mock(),OWNER,now=NOW,lookback=4,instruments=["BN"],fetch_one=fetch)
        fetch.assert_not_called()
        self.assertEqual((report["state"],report["eligible"],report["attempted"]),
                         ("spot_gap_repair_required",1,0))
        self.assertEqual(report["repair_blockers"],[
            dict(instrument="BN",day="2026-12-14",state="shared_out_of_session"),
            dict(instrument="BN",day="2026-12-13",state="partial"),
            dict(instrument="BN",day="2026-12-11",state="partial")])


class AutomaticSpotBacklogTests(TestCase):
    def setUp(self):
        self.identity=Mock()
        self.state=Path("/private-spot-test-state")
        self.value=None

    def load_cursor(self,path):
        if self.value is None:
            raise FileNotFoundError
        return json.dumps(self.value).encode()

    def save_cursor(self,path,value):
        self.assertEqual(path,self.state)
        self.value=value

    def run_cycle(self,assess,fetch,**kw):
        args=dict(now=NOW,lookback=1,limit=4,instruments=["BN"],
                  backlog_first=auto.BACKLOG_START,state=self.state,fetch_one=fetch)
        args.update(kw)
        with (patch.object(auto,"_role",return_value="owner"),
              patch.object(auto,"_binding",return_value=(ACCOUNT,"UCC",PIN[1],"fixture")),
              patch.object(auto,"assess",side_effect=assess),
              patch.object(auto,"read_private",side_effect=self.load_cursor),
              patch.object(auto,"save",side_effect=self.save_cursor)):
            return auto.run(self.identity,OWNER,**args)

    def test_nearest_historical_gap_automatically_reserved_even_with_recent_gaps(self):
        fetch=Mock(return_value={"state":"stored"})
        report=self.run_cycle(lambda *_:("missing",GRID),fetch,
                              instruments=["BN","FIN","N50","SEN"])
        self.assertEqual(report["attempted"],4)
        self.assertEqual(report["backlog_attempted"],2)
        self.assertEqual([(call.args[2],call.args[3]) for call in fetch.call_args_list],
                         [("BN","2026-12-14"),("FIN","2026-12-14"),
                          ("BN","2026-12-13"),("FIN","2026-12-13")])
        self.assertEqual((self.value["next_day"],self.value["next_code"]),("2026-12-13",2))
        self.assertEqual(self.value["scope"]["account"],str(ACCOUNT))
        self.assertEqual(self.value["scope"]["first"],"2024-10-01")
        self.assertEqual(self.value["scope"]["order"],"newest_first")
        self.assertNotIn("fixture",str(self.value))
        for call in fetch.call_args_list:
            self.assertEqual(call.kwargs["pin"],PIN)
            self.assertTrue(call.kwargs["resume"])
            self.assertEqual(call.kwargs["expected_review"],GRID)
        self.assertFalse(report["coverage_verified"])

    def test_unknown_dates_wrap_and_get_rechecked_after_calendar_review(self):
        first=date(2026,12,12)
        def initial(_,owner,pin,code,day,now):
            return ("legacy_complete",GRID) if day==DAY else ("calendar_unknown",None)
        fetch=Mock(return_value={"state":"stored"})
        report=self.run_cycle(initial,fetch,backlog_first=first)
        self.assertEqual((report["backlog_checked"],report["backlog_wraps"]),(2,1))
        self.assertEqual(self.value["next_day"],"2026-12-13")
        fetch.assert_not_called()
        def reviewed(_,owner,pin,code,day,now):
            return ("missing",GRID) if day==first else ("legacy_complete",GRID)
        report=self.run_cycle(reviewed,fetch,backlog_first=first)
        self.assertEqual(report["backlog_attempted"],1)
        fetch.assert_called_once_with(self.identity,OWNER,"BN",first.isoformat(),pin=PIN,
                                      resume=True,today=NOW.date(),expected_review=GRID)
        self.assertFalse(report["coverage_verified"])

    def test_empty_or_partial_sources_do_not_claim_complete_and_bound_checks(self):
        def assess(_,owner,pin,code,day,now):
            if day==DAY:
                return "shared_complete",GRID
            return "partial",GRID
        f=Mock()
        r=self.run_cycle(assess,f)
        self.assertEqual(r["backlog_checked"],auto.MAX_BACKLOG_CHECKS)
        self.assertEqual(r["state"],"spot_gap_repair_required")
        self.assertEqual(len(r["repair_blockers"]),auto.MAX_BACKLOG_CHECKS)
        self.assertFalse(r["coverage_verified"])
        self.assertEqual(self.value["next_day"],
                         (DAY-timedelta(days=1+auto.MAX_BACKLOG_CHECKS)).isoformat())
        f.assert_not_called()

    def test_durable_resume_and_inclusive_lower_bound(self):
        f=Mock(return_value={"state":"stored"})
        self.run_cycle(lambda *_:("missing",GRID),f,instruments=["BN","FIN","N50","SEN"])
        f.reset_mock()
        self.run_cycle(lambda *_:("missing",GRID),f,instruments=["BN","FIN","N50","SEN"])
        self.assertEqual([(call.args[2],call.args[3]) for call in f.call_args_list[-2:]],
                         [("N50","2026-12-13"),("SEN","2026-12-13")])
        self.assertEqual((self.value["next_day"],self.value["next_code"]),("2026-12-12",0))
        self.value=dict(scope=auto._backlog_scope(OWNER,ACCOUNT,auto.BACKLOG_START,("BN",)),
                        next_day="2024-10-01",next_code=0)
        f.reset_mock()
        r=self.run_cycle(lambda *_:("missing",GRID),f)
        self.assertEqual(f.call_args_list[-1].args[3],"2024-10-01")
        self.assertEqual(r["backlog_wraps"],1)
        self.assertEqual(self.value["next_day"],"2026-12-13")

    def test_provider_failure_stops_without_cursor_advance(self):
        def assess(_,owner,pin,code,day,now):
            return ("private_complete",GRID) if day==DAY else ("missing",GRID)
        for fence in ("provider_unavailable","shared_upstox_budget_unavailable","calendar_changed"):
            with self.subTest(fence=fence):
                f=Mock(return_value={"state":fence})
                r=self.run_cycle(assess,f)
                self.assertEqual(r["state"],fence)
                self.assertEqual(r["attempted"],1)
                self.assertIsNone(self.value)
                f.assert_called_once()
                self.assertFalse(r["coverage_verified"])

    def test_review_change_no_fetch_and_preview_no_cursor_write(self):
        old=DAY-timedelta(days=1)
        def assess(_,owner,pin,code,day,now):
            return ("missing",GRID) if day==old else ("private_complete",GRID)
        f=Mock()
        self.run_cycle(assess,f,preview=True)
        self.assertIsNone(self.value)
        f.assert_not_called()
        counts={}
        def racing(_,owner,pin,code,day,now):
            if day!=old:
                return "private_complete",GRID
            counts[day]=counts.get(day,0)+1
            return "missing",GRID if counts[day]==1 else ("9"*64,GRID[1])
        r=self.run_cycle(racing,f)
        self.assertEqual(r["attempted"],0)
        self.assertEqual(r["receipts"][0]["state"],"calendar_changed")
        self.assertEqual(r["state"],"calendar_changed")
        self.assertIsNone(self.value)
        f.assert_not_called()
        self.assertFalse(r["coverage_verified"])

    def test_owner_account_scope_change_restarts_not_skips(self):
        self.value=dict(scope=auto._backlog_scope(uuid4(),uuid4(),auto.BACKLOG_START,("BN",)),
                        next_day="2026-12-01",next_code=0)
        f=Mock(return_value={"state":"already_stored"})
        r=self.run_cycle(lambda *_:("missing",GRID),f)
        self.assertEqual(f.call_args_list[1].args[3],"2026-12-13")
        self.assertEqual(r["backlog_attempted"],3)
        self.assertEqual(self.value["scope"]["owner"],str(OWNER))

    def test_guard_and_deadline_before_provider_or_cursor(self):
        f=Mock()
        with patch.object(auto,"_binding") as binding:
            r=auto.run(self.identity,OWNER,now=NOW,backlog_first=auto.BACKLOG_START,
                       state=self.state,guard=lambda:"low_storage",fetch_one=f)
            self.assertEqual(r["state"],"low_storage")
            binding.assert_not_called()
        f.assert_not_called()
        self.assertIsNone(self.value)
        with patch.object(auto,"_binding") as binding:
            ticks=iter((0,86))
            r=auto.run(self.identity,OWNER,now=NOW,backlog_first=auto.BACKLOG_START,
                       state=self.state,clock=lambda:next(ticks),fetch_one=f)
            self.assertEqual(r["state"],"deadline_reached")
            binding.assert_not_called()


class LegacySpotDedupTests(TestCase):
    def test_exact_legacy_grid_skips_duplicate_but_no_source_union(self):
        reader=Mock(service="reader")
        c=Mock()
        reader.transaction.return_value=nullcontext(c)
        lo,_=wall_bounds(DAY,DAY)
        proof=dict(status="open",source_review={"fetched_at":NOW.isoformat()},
                   spans=GRID[1],evidence_digest=GRID[0])
        with (patch.object(auto,"calendar_rows",return_value={}),
              patch.object(auto,"reviewed_calendar_day",return_value=proof)):
            c.execute.return_value.scalars.return_value.all.side_effect=[[],[lo+555,lo+556]]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("legacy_complete",GRID))
            self.assertEqual(c.execute.call_args.args[1]["source"],"legacy_gb_spot")
            c.reset_mock()
            c.execute.return_value.scalars.return_value.all.side_effect=[[lo+555],[lo+556]]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("partial",GRID))
            self.assertEqual(c.execute.call_count,1)
            c.reset_mock()
            c.execute.return_value.scalars.return_value.all.side_effect=[[],[lo+555]]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("partial",GRID))
            c.execute.return_value.scalars.return_value.all.side_effect=[[],[lo+555,lo+555]]
            self.assertEqual(auto._read_market(reader,"BN",DAY,NOW),("shared_ambiguous",None))

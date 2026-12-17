"""Read-before-fetch exact shared/private spot and bounded scheduler fixtures."""
from contextlib import nullcontext
from datetime import date, datetime, timezone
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

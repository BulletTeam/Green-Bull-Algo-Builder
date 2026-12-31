from datetime import date,timedelta
from unittest import TestCase
from gb_backend.strategy.setup_scan import scan,engine_module
from gb_backend.strategy.setup_context import scan_context
from gb_backend.strategy.setup_eligibility import gap_evidence,grouped_spot
from gb_backend.ai.scan_receipts import seal_page


class SetupEligibilityEvidenceTests(TestCase):
    def setUp(self):
        self.engine=engine_module();self.first=date(2025,10,1);self.second=self.first+timedelta(days=1)
        self.settings=self.engine.default_settings()
        self.settings["general"].update(tf=5,fresh=False,win_from="09:20",win_to="09:30",gap_max=5,max_dte=1,ivp_min=20)
        case=self.engine.default_case()
        case.update(exp="selected",expiry_date="2025-10-05",strike={"mode":"fixed","fixed":26000},
                    entry=[self.engine.slot("close","above","number",0)])
        self.settings["cases"]=[case]
        self.saved=dict(strategy_id="exact",snapshot_hash="a"*64,instrument="N50",settings=self.settings)
        self.rows=self.rows_for(self.first,100)+self.rows_for(self.second,110)

    def rows_for(self,d,p):
        minute0=(d-date(1970,1,1)).days*1440
        return [dict(minute=minute0+m,open=str(p),high=str(p+1),low=str(p-1),close=str(p),volume=10) for m in range(555,930)]

    def test_known_dte_gap_rejection_separate_raw_matches(self):
        r=scan(self.saved,self.rows,self.first,self.second,engine=self.engine)
        self.assertEqual(r,seal_page(r))
        first,second=[d["cases"][0] for d in r["days"]]
        self.assertEqual(first["eligibility"]["spot_gap_filter"]["state"],"unknown")
        self.assertEqual(second["matches"],3)
        e=second["eligibility"];self.assertTrue(e["known_filter_rejection"])
        self.assertEqual(e["state"],"known_filter_rejection")
        leg,=e["selected_expiry_date_filters"]
        self.assertEqual(leg["dte_calendar_days"],3)
        self.assertEqual(leg["reason"],"selected_expiry_above_saved_max_dte")
        self.assertAlmostEqual(float(e["spot_gap_filter"]["observed_gap_pct"]),10)
        self.assertEqual(e["spot_gap_filter"]["state"],"known_rejection")
        self.assertEqual(e["spot_gap_filter"]["prior_close"],"100")
        self.assertEqual(e["iv_percentile_filter"]["state"],"unknown")
        self.assertEqual(e["base_expiry_selection"]["state"],"unknown")
        self.assertFalse(e["full_setup_verified"] or e["execution_eligible"])

    def test_relative_expiry_and_missing_gap_remain_unknown(self):
        self.settings["cases"][0]["exp"]="near"
        r=scan(self.saved,self.rows[1:],self.first,self.second,engine=self.engine)
        e=r["days"][1]["cases"][0]["eligibility"]
        self.assertEqual(e["selected_expiry_date_filters"][0]["state"],"unknown")
        self.assertEqual(e["spot_gap_filter"]["state"],"unknown")
        self.assertFalse(e["known_filter_rejection"])
        self.assertEqual(e["state"],"full_eligibility_unknown")
        self.settings["cases"][0].update(exp="selected",expiry_date=self.second.isoformat())
        self.settings["general"]["skip_expiry_day"]=True
        r=scan(self.saved,self.rows,self.first,self.second,engine=self.engine)
        self.assertEqual(r["days"][1]["cases"][0]["eligibility"]["selected_expiry_date_filters"][0]["reason"],"saved_skip_expiry_day")

    def test_context_skips_only_reviewed_closed_day_for_spot_gap(self):
        third=self.second+timedelta(days=1)
        rows=self.rows_for(self.first,100)+self.rows_for(third,105)
        calendar={}
        for d,status in ((self.first,"unknown"),(self.second,"closed"),(third,"unknown")):
            calendar[d.isoformat()]=dict(trade_day=d.isoformat(),status=status,spans=[] if status=="closed" else None,
                                          evidence_digest="a"*64 if status=="closed" else None,batch_digest="b"*64 if status=="closed" else None)
        archive=dict(scope=dict(instrument="N50",first=self.first.isoformat(),last=third.isoformat(),source="legacy_gb_spot"),rows=rows,calendar=calendar)
        r=scan_context(self.saved,archive,self.first,third,third,engine=self.engine)
        gap=r["days"][0]["cases"][0]["eligibility"]["spot_gap_filter"]
        self.assertEqual(gap["prior_day"],self.first.isoformat())
        self.assertAlmostEqual(float(gap["observed_gap_pct"]),5)
        self.assertEqual(gap["state"],"known_rejection" if abs(float(gap["observed_gap_pct"]))>5 else "known_filter_pass")
        archive["calendar"][self.second.isoformat()].update(status="unknown",spans=None,evidence_digest=None,batch_digest=None)
        r=scan_context(self.saved,archive,self.first,third,third,engine=self.engine)
        self.assertEqual(r["days"][0]["cases"][0]["eligibility"]["spot_gap_filter"]["state"],"unknown")

from datetime import date
from unittest import TestCase
from gb_backend.strategy.setup_scan import date_window, scan, engine_module
from gb_backend.ai.scan_receipts import seal_page


class SavedSetupScanTests(TestCase):
    def setUp(self):
        self.engine=engine_module()
        self.day=date(2025,10,1)
        minute0=(self.day-date(1970,1,1)).days*1440
        self.rows=[dict(minute=minute0+m,open="101",high="102",low="100",close="101",volume=None) for m in range(555,930)]
        self.settings=self.engine.default_settings()
        self.settings["general"].update(tf=5,fresh=False,win_from="09:20",win_to="09:30")
        case=self.engine.default_case()
        case["entry"]=[self.engine.slot("close","above","number",100)]
        self.settings["cases"]=[case]
        self.saved=dict(strategy_id="fixture",snapshot_hash="a"*64,instrument="N50",settings=self.settings)

    def test_complete_nominal_session_and_exact_saved_window(self):
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        self.assertEqual(result,seal_page(result))
        self.assertFalse(result["execution_eligible"])
        case=result["days"][0]["cases"][0]
        self.assertEqual(case["matches"],3)
        self.assertEqual(case["samples"][0]["closed_at"],"2025-10-01T09:20:00+05:30")
        self.assertEqual(case["full_setup_state"],"unknown_contract_and_execution_evidence")
        self.assertEqual(scan(self.saved,self.rows[1:],self.day,self.day,engine=self.engine)["days"][0]["cases"][0]["state"],"missing_or_incomplete_nominal_session")

    def test_unsupported_premium_and_indicator_not_silently_ignored(self):
        self.settings["general"]["chart"]="prem"
        case=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(case["state"],"premium_chart_requires_contract_history")
        self.settings["general"]["chart"]="spot"
        self.settings["cases"][0]["entry"]=[self.engine.slot("rsi","above","number",50)]
        case=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(case["state"],"condition_source_or_operator_unavailable")

    def test_first_bar_offset_is_unknown_and_not_a_match(self):
        self.settings["general"]["win_to"]="09:20"
        self.settings["cases"][0]["entry"]=[self.engine.slot("close","above","number",100,ls=1)]
        case=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(case["state"],"unknown")
        self.assertEqual(case["unknown_bars"],1)

    def test_bounds(self):
        for a,b in [("2025-10-01","2025-10-08"),("2025-10-02","2025-10-01"),("2025-10-01","2025-10-10")]:
            with self.assertRaises(ValueError):date_window(a,b,date(2025,10,10))
        self.assertEqual(date_window("2025-10-01","2025-10-07",date(2025,10,10))[0],self.day)

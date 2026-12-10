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

    def test_candle_and_finite_moving_average_with_operand_evidence(self):
        self.settings["ind"]["ma1"].update(type="sma",len=3)
        self.settings["general"].update(win_to="09:40")
        self.settings["cases"][0]["entry"]=[self.engine.slot("ma1","above","number",100),
            self.engine.slot("body","below","number",1)]
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        case=result["days"][0]["cases"][0]
        self.assertEqual(case["unknown_bars"],2)
        self.assertEqual(case["matches"],3)
        self.assertEqual(case["samples"][0]["conditions"][0]["left"],"101.0")
        self.assertEqual(case["samples"][0]["conditions"][1]["state"],"match")
        self.assertEqual(result["cases"][0]["entry_conditions"][0]["num"],"100.0")

    def test_missing_volume_not_a_zero_volume_match(self):
        self.settings["cases"][0]["entry"]=[self.engine.slot("volume","below","number",1)]
        case=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(case["state"],"unknown")
        self.assertEqual(case["unknown_bars"],3)
        for row in self.rows:row["volume"]="0"
        case=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(case["matches"],3)

    def test_oversized_condition_budget(self):
        self.settings["cases"][0]["entry"]=[self.engine.slot()]*17
        with self.assertRaises(ValueError):scan(self.saved,self.rows,self.day,self.day,engine=self.engine)

    def test_setup_scan_never_rounds_or_invents_volume_evidence(self):
        self.settings['cases'][0]['entry']=[self.engine.slot('volume','above','number',1)]
        for row in self.rows:
            row['volume']='9007199254740993'
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        case=result['days'][0]['cases'][0]
        self.assertEqual((case['state'],case['matches'],case['unknown_bars']),('unknown',0,3))
        for raw in ('NaN','1.5',True):
            with self.subTest(raw=raw):
                self.rows[0]['volume']=raw
                with self.assertRaisesRegex(ValueError,'invalid archived volume'):
                    scan(self.saved,self.rows,self.day,self.day,engine=self.engine)

    def test_volume_gap_is_local_to_dependent_windows_but_breaks_session_vwap(self):
        from gb_backend.strategy.setup_scan import complete_data
        from gb_backend.strategy.setup_sources import session_sources,source_plan
        np=self.engine.np
        self.settings['ind']['vol']['len']=2
        for row in self.rows:
            row['volume']='1'
        self.rows[5]['volume']=None
        data=complete_data(self.engine,self.rows,self.day)
        params,available=source_plan(self.engine,self.settings)
        sources,_=session_sources(self.engine,data,5,params,available)
        self.assertEqual(sources['volume'][0],5)
        self.assertTrue(np.isnan(sources['volume'][1]))
        self.assertEqual(sources['volume'][2],5)
        self.assertTrue(np.isnan(sources['volsma'][2]))
        self.assertEqual(sources['volsma'][3],5)
        self.assertTrue(np.isfinite(sources['vwap'][0]))
        self.assertTrue(np.isnan(sources['vwap'][1:]).all())

    def test_inexact_volume_marks_only_affected_observation_unknown_in_receipt(self):
        from gb_backend.ai.scan_receipts import observation_digest

        self.settings["cases"][0]["entry"]=[self.engine.slot("volume","above","number",1)]
        for row in self.rows:
            row["volume"]="1"
        self.rows[5]["volume"]="9007199254740993"
        receipt=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        day=receipt["days"][0]
        case=day["cases"][0]
        self.assertEqual((case["state"],case["matches"],case["unknown_bars"]),("spot_condition_matches",2,1))
        self.assertEqual([s["closed_at"][-14:-6] for s in case["samples"]],["09:20:00","09:30:00"])
        self.assertEqual([s["conditions"][0]["left"] for s in case["samples"]],["5.0","5.0"])
        self.assertTrue(day["nominal_grid_complete"])
        self.assertEqual(day["observation_sha256"],observation_digest(self.rows))
        self.assertEqual(case["full_setup_state"],"unknown_contract_and_execution_evidence")
        self.assertFalse(receipt["execution_eligible"])

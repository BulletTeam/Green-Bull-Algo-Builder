from datetime import date, datetime, timedelta, timezone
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

    def test_saved_unary_trigger_does_not_require_hidden_rhs(self):
        # Builder's rising operator uses only current/prior left values.
        # The saved editor may retain its previous RHS selection (RSI), which
        # has no session-local evidence and must not gate a unary operator.
        for i,row in enumerate(self.rows):
            v=101+i//5
            row.update(open=str(v),high=str(v+1),low=str(v-1),close=str(v))
        self.settings["cases"][0]["entry"]=[self.engine.slot("close","rising","rsi")]
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        c=result["days"][0]["cases"][0]
        self.assertEqual((c["state"],c["matches"],c["unknown_bars"]),("spot_condition_matches",2,1))
        self.assertEqual([sample["closed_at"] for sample in c["samples"]],
                         ["2025-10-01T09:25:00+05:30","2025-10-01T09:30:00+05:30"])
        self.assertTrue(all(sample["conditions"][0]["right"] is None for sample in c["samples"]))
        self.assertEqual(result,seal_page(result))
        self.assertFalse(result["execution_eligible"])
        # Same RHS genuinely participates in a binary operator and remains unavailable.
        self.settings["cases"][0]["entry"]=[self.engine.slot("close","above","rsi")]
        denied=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(denied["state"],"condition_source_or_operator_unavailable")
        # An absent actual left operand is never approximated.
        self.settings["cases"][0]["entry"]=[self.engine.slot("rsi","rising","close")]
        denied=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(denied["state"],"condition_source_or_operator_unavailable")

    def contract_dataset(self):
        from gb_backend.database.derivative_identity import upstox_option_identity
        expiry="2025-10-02"
        identity=upstox_option_identity("NSE_FO|101|02-10-2025","N50",expiry,26000,"CE",1,65,"FIXTURE CE")
        start=int(datetime.fromisoformat("2025-10-01T09:15:00+05:30").timestamp())
        options=[dict(series_id=identity["series_id"],ts=start+i*60,trade_day=self.day.isoformat(),
                      open="25",high="26",low="24",close="25",volume=3,volume_zero_ambiguous=False,
                      revision_epoch=0,batch_digest="b"*64) for i in range(375)]
        return dict(scope=dict(instrument="N50",option_archive="upstox_option",first=self.day.isoformat(),last=self.day.isoformat()),spot=self.rows,
                    contracts=[identity],options=options)

    def fixed_selected_case(self):
        c=self.settings["cases"][0]
        c.update(exp="selected",expiry_date="2025-10-02",strike={"mode":"fixed","fixed":26000},
                 entry=[self.engine.slot("close","above","number",20)])
        return c

    def test_exact_premium_single_contract_and_incomplete_session(self):
        self.fixed_selected_case()
        self.settings["general"]["chart"]="prem"
        data=self.contract_dataset()
        # 09:20 open/minute close belongs to the NEXT chart bucket.
        data["options"][5].update(open="99",high="100",low="98",close="99")
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine,contract_data=data)
        c=result["days"][0]["cases"][0]
        self.assertEqual(result["scope"],"saved_entry_condition_research")
        self.assertEqual((c["state"],c["matches"]),("premium_condition_matches",3))
        self.assertEqual(c["samples"][0]["conditions"][0]["left"],"25.0")
        self.assertEqual(c["samples"][0]["condition_state"],"premium_condition_true")
        self.assertEqual(c["contract_evidence"][0]["state"],"complete_nominal_contract_session")
        self.assertEqual(c["contract_evidence"][0]["series_id"],data["contracts"][0]["series_id"])
        self.assertEqual(c["contract_evidence"][0]["sample_closes"][0],
                         {"closed_at":"2025-10-01T09:20:00+05:30","close":"25"})
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["contract_mapping_verified"])
        # A missing minute cannot be filled by a spot observation or another strike.
        data["options"].pop(0)
        c=scan(self.saved,self.rows,self.day,self.day,engine=self.engine,contract_data=data)["days"][0]["cases"][0]
        self.assertEqual((c["state"],c["matches"]),("missing_or_incomplete_contract_session",0))
        self.settings["cases"][0]["strike"]["fixed"]=26050
        data.update(contracts=[],options=[])
        c=scan(self.saved,self.rows,self.day,self.day,engine=self.engine,contract_data=data)["days"][0]["cases"][0]
        self.assertEqual((c["state"],c["matches"]),("exact_archived_contract_unavailable",0))

    def test_spot_multi_leg_reports_each_exact_retained_state(self):
        c=self.fixed_selected_case()
        ce=self.engine.default_leg("BUY","CE")
        pe=self.engine.default_leg("SELL","PE")
        for leg, strike in ((ce,26000),(pe,25900)):
            leg.update(exp="selected",expiry_date="2025-10-02",strike={"mode":"fixed","fixed":strike})
        c["legs"]=[ce,pe]
        data=self.contract_dataset()
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine,contract_data=data)
        c=result["days"][0]["cases"][0]
        self.assertEqual(c["state"],"spot_condition_matches")
        self.assertEqual([e["state"] for e in c["contract_evidence"]],
                         ["complete_nominal_contract_session","exact_archived_contract_unavailable"])
        self.assertEqual(c["full_setup_state"],"unknown_contract_and_execution_evidence")
        self.assertFalse(result["execution_eligible"])
        self.settings["general"]["chart"]="prem"
        c=scan(self.saved,self.rows,self.day,self.day,engine=self.engine,contract_data=data)["days"][0]["cases"][0]
        self.assertEqual(c["state"],"premium_chart_requires_single_fixed_selected_contract")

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

    def test_grouped_receipt_preserves_saved_expression_and_shared_truth(self):
        slot=self.engine.slot
        rows=[slot("close","above","number",100),
              dict(slot("close","below","number",100,join="OR"),group_open=1),
              dict(slot("high","above","number",200),group_close=1)]
        self.settings["cases"][0]["entry"]=rows
        grouped=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        result=grouped["days"][0]["cases"][0]
        self.assertEqual(result["matches"],3)
        self.assertEqual(result["unknown_bars"],0)
        self.assertEqual(grouped,seal_page(grouped))
        self.assertFalse(grouped["execution_eligible"])
        receipt=grouped["cases"][0]["entry_conditions"]
        for index, key in ((1,"group_open"),(2,"group_close")):
            self.assertIs(type(receipt[index][key]),int)
            self.assertEqual(receipt[index][key],1)
        self.assertEqual([x["state"] for x in result["samples"][0]["conditions"]],
                         ["match","no_match","no_match"])
        rows[1].pop("group_open");rows[2].pop("group_close")
        flat=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        self.assertEqual(flat["days"][0]["cases"][0]["matches"],0)
        self.assertNotEqual(grouped["cases"],flat["cases"])

    def test_grouped_unknown_operand_not_reported_as_complete_evidence(self):
        slot=self.engine.slot
        self.settings["cases"][0]["entry"]=[
            slot("close","above","number",100),
            dict(slot("volume","above","number",0,join="OR"),group_open=1),
            dict(slot("high","above","number",100),group_close=1)]
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(result["state"],"unknown")
        self.assertEqual((result["matches"],result["unknown_bars"]),(0,3))
        self.assertEqual(result["samples"],[])
        for row in self.rows:row["volume"]="1"
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual((result["matches"],result["unknown_bars"]),(3,0))

    def test_malformed_saved_parentheses_fail_closed(self):
        case=self.settings["cases"][0]
        slot=self.engine.slot
        for rows in ([dict(slot(),group_open=1)],
                     [dict(slot(),group_close=1)],
                     [dict(slot(),on=False,group_open=1,group_close=1)],
                     [dict(slot(),group_open=1.5,group_close=1)]):
            case["entry"]=rows
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                scan(self.saved,self.rows,self.day,self.day,engine=self.engine)

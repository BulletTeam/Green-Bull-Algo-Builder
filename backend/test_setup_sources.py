from datetime import date
from unittest import TestCase
from gb_backend.strategy.setup_scan import complete_data,engine_module,normalized
from gb_backend.strategy.setup_sources import source_plan,session_sources


class SetupSourceTests(TestCase):
    def setUp(self):
        self.engine=engine_module()
        self.day=date(2025,10,1)
        base=(self.day-date(1970,1,1)).days*1440
        self.rows=[dict(minute=base+i,open="100",high="103",low="99",close="102",volume="10") for i in range(555,930)]

    def test_finite_sources_use_saved_parameters_and_shared_builder(self):
        e=self.engine
        settings=normalized(e,{"general":{"tf":5},"ind":{"ma1":{"type":"sma","len":3},"bb":{"len":3,"mult":2},"orb":{"mins":15}},"cases":[]})
        params,available=source_plan(e,settings)
        self.assertTrue({"ma1","bbup","orbh","body","rvol"}<=available)
        self.assertFalse({"rsi","ma2","pdh","vrpz"}&available)
        d=complete_data(e,self.rows,self.day)
        sources,b=session_sources(e,d,5,params,available)
        self.assertEqual(sources["body"][0],2)
        self.assertEqual(sources["volume"][0],50)
        self.assertTrue(e.np.isnan(sources["ma1"][1]))
        self.assertEqual(sources["ma1"][2],102)
        self.assertTrue(e.np.isnan(sources["orbh"][2]))
        self.assertEqual(sources["orbh"][3],103)
        self.assertEqual(sources["bbmid"][2],102)

    def test_exact_higher_timeframe_finite_windows_use_only_closed_bars(self):
        e=self.engine
        # First complete 15m bar closes at 100, second at 130, third at
        # 900. The future third value must not leak into 09:45/09:50.
        for i,row in enumerate(self.rows):
            p=100 if i<15 else 130 if i<30 else 900
            row.update(open=str(p),high=str(p+1),low=str(p-1),close=str(p))
        settings=normalized(e,{"general":{"tf":5},"ind":{
            "ma1":{"type":"sma","len":2,"tf":15},
            "ma2":{"type":"wma","len":2,"tf":15},
            "ma3":{"type":"hma","len":2,"tf":15},
            "bb":{"len":2,"tf":15,"mult":2}},"cases":[]})
        params,available=source_plan(e,settings)
        self.assertTrue({"ma1","ma2","ma3","bbmid","bbup"}<=available)
        sources,bars=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        self.assertTrue(e.np.isnan(sources["ma1"][:5]).all())
        self.assertTrue(e.np.isnan(sources["bbmid"][:5]).all())
        self.assertEqual(sources["ma1"][5:8].tolist(),[115.,115.,115.])
        self.assertEqual(sources["ma2"][5:8].tolist(),[120.,120.,120.])
        self.assertEqual(sources["bbmid"][5:8].tolist(),[115.,115.,115.])
        self.assertEqual(sources["ma1"][8],515.)
        self.assertEqual([e.hm_str(t) for t in bars.e[5:8]],["09:45","09:50","09:55"])
        # Changing every future observation leaves the closed prefix intact.
        for row in self.rows[30:]:
            row.update(open="1000",high="1001",low="999",close="1000")
        changed,_=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        for key in ("ma1","ma2","ma3","bbmid","bbup"):
            self.assertTrue(e.np.array_equal(sources[key][:8],changed[key][:8],equal_nan=True))
        # Lower, non-aligned and ragged higher timeframes remain unavailable.
        for tf in (1,7,10,30):
            settings["ind"]["ma1"]["tf"]=tf
            self.assertNotIn("ma1",source_plan(e,settings)[1])

    def test_saved_rule_higher_timeframe_unknown_warmup_and_match(self):
        from gb_backend.strategy.setup_scan import scan
        e=self.engine
        for i,row in enumerate(self.rows):
            p=100 if i<15 else 130 if i<30 else 900
            row.update(open=str(p),high=str(p+1),low=str(p-1),close=str(p))
        settings=e.default_settings()
        settings["general"].update(tf=5,fresh=False,win_from="09:20",win_to="09:50")
        settings["ind"]["ma1"].update(type="sma",len=2,tf=15)
        settings["cases"][0]["entry"]=[e.slot("ma1","above","number",110)]
        saved=dict(strategy_id="fixture",snapshot_hash="a"*64,instrument="N50",settings=settings)
        result=scan(saved,self.rows,self.day,self.day,engine=e)
        case,=result["days"][0]["cases"]
        self.assertEqual((case["matches"],case["unknown_bars"]),(2,5))
        self.assertEqual([s["closed_at"][-14:-6] for s in case["samples"]],["09:45:00","09:50:00"])
        self.assertEqual([s["conditions"][0]["left"] for s in case["samples"]],["115.0","115.0"])
        self.assertFalse(result["execution_eligible"])

    def test_unknown_volume_and_unbounded_parameters(self):
        e=self.engine
        settings=normalized(e,{"general":{"tf":5},"ind":{"ma1":{"type":"sma","len":1000000},"bb":{"tf":7},"orb":{"mins":0}},"cases":[]})
        params,available=source_plan(e,settings)
        self.assertFalse({"ma1","bbup","orbh"}&available)
        self.rows[0]["volume"]=None
        sources,b=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        self.assertTrue(e.np.isnan(sources["volume"][0]))
        self.assertTrue((sources["volume"][1:]==50).all())
        self.assertTrue(e.np.isnan(sources["vwap"]).all())
        width=params["vol"]["len"]
        for key,expected in (("volsma",50),("rvol",1)):
            self.assertTrue(e.np.isnan(sources[key][:width]).all())
            self.assertTrue((sources[key][width:]==expected).all())
        self.assertEqual(sources["close"][-1],102)

    def test_zero_volume_has_no_observed_vwap(self):
        e=self.engine
        for row in self.rows:row["volume"]="0"
        settings=normalized(e,{"general":{"tf":5},"ind":{},"cases":[]})
        params,available=source_plan(e,settings)
        sources,b=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        self.assertTrue((sources["volume"]==0).all())
        self.assertTrue(e.np.isnan(sources["vwap"]).all())

    def test_zero_volume_and_mid_session_gap_do_not_poison_independent_bars(self):
        e=self.engine
        for i in range(5):
            self.rows[i]["volume"]="0"
        for i in range(5,10):
            self.rows[i]["volume"]="20"
        self.rows[10]["volume"]=None
        settings=normalized(e,{"general":{"tf":5},"ind":{"vol":{"len":3}},"cases":[]})
        params,available=source_plan(e,settings)
        sources,bars=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        self.assertEqual(bars.n,75)
        np=e.np
        self.assertEqual(sources["volume"][:2].tolist(),[0.,100.])
        self.assertTrue(np.isnan(sources["volume"][2]))
        self.assertTrue((sources["volume"][3:6]==50).all())
        self.assertTrue(np.isnan(sources["vwap"][0]))
        self.assertTrue(np.isfinite(sources["vwap"][1]))
        self.assertTrue(np.isnan(sources["vwap"][2:]).all())
        for key,expected in (("volsma",50),("rvol",1)):
            self.assertTrue(np.isnan(sources[key][:5]).all())
            self.assertEqual(sources[key][5],expected)
        self.assertTrue((sources["close"]==102).all())

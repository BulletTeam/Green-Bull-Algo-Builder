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

    def test_unknown_volume_and_unbounded_parameters(self):
        e=self.engine
        settings=normalized(e,{"general":{"tf":5},"ind":{"ma1":{"type":"sma","len":1000000},"bb":{"tf":15},"orb":{"mins":0}},"cases":[]})
        params,available=source_plan(e,settings)
        self.assertFalse({"ma1","bbup","orbh"}&available)
        self.rows[0]["volume"]=None
        sources,b=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        self.assertTrue(e.np.isnan(sources["volume"][0]))
        self.assertTrue((sources["volume"][1:]==50).all())
        self.assertTrue(e.np.isnan(sources["vwap"]).all())
        self.assertTrue(e.np.isnan(sources["volsma"][0]))
        self.assertTrue(e.np.isnan(sources["rvol"][0]))
        self.assertEqual(sources["close"][-1],102)

    def test_zero_volume_has_no_observed_vwap(self):
        e=self.engine
        for row in self.rows:row["volume"]="0"
        settings=normalized(e,{"general":{"tf":5},"ind":{},"cases":[]})
        params,available=source_plan(e,settings)
        sources,b=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        self.assertTrue((sources["volume"]==0).all())
        self.assertTrue(e.np.isnan(sources["vwap"]).all())

    def test_missing_later_minute_never_invalidates_earlier_volume(self):
        e=self.engine
        settings=normalized(e,{"general":{"tf":5},"ind":{"vol":{"len":2}},"cases":[]})
        params,available=source_plan(e,settings)
        self.rows[10]["volume"]=None
        sources,b=session_sources(e,complete_data(e,self.rows,self.day),5,params,available)
        self.assertEqual(sources["volume"][0],50)
        self.assertEqual(sources["volsma"][1],50)
        self.assertEqual(sources["rvol"][1],1)
        self.assertTrue(e.np.isfinite(sources["vwap"][:2]).all())
        self.assertTrue(e.np.isnan(sources["vwap"][2:]).all())
        self.assertTrue(e.np.isnan(sources["volume"][2]))
        self.assertTrue(e.np.isnan(sources["volsma"][2:4]).all())
        self.assertEqual(sources["volsma"][4],50)

    def test_corrupt_and_unrepresentable_archive_counts(self):
        for v in ("NaN","1.5","-1",True,"Infinity",2**63):
            with self.subTest(v=v),self.assertRaises(ValueError):
                self.rows[0]["volume"]=v
                complete_data(self.engine,self.rows,self.day)
        self.rows[0]["volume"]=2**53
        d=complete_data(self.engine,self.rows,self.day)
        self.assertTrue(self.engine.np.isnan(d.v[0]))
        self.assertEqual(d.v[1],10)

from datetime import date,timedelta
from unittest import TestCase
from gb_backend.strategy.setup_context import (scan_context,context_window,combined_data,context_plan)
from gb_backend.strategy.setup_scan import engine_module,complete_data,scan,normalized
from gb_backend.strategy.setup_sources import session_sources
from gb_backend.ai.scan_receipts import seal_page


class RetainedSetupContextTests(TestCase):
    def setUp(self):
        self.engine=engine_module()
        self.first=date(2025,10,1)
        self.second=self.first+timedelta(days=1)
        self.third=self.second+timedelta(days=1)
        self.settings=self.engine.default_settings()
        self.settings["general"].update(tf=5,fresh=False,win_from="09:20",win_to="09:30")
        case=self.engine.default_case()
        case["entry"]=[self.engine.slot("close","above","pdh"),
                       self.engine.slot("close","above","ma1"),
                       self.engine.slot("rsi","above","number",50)]
        self.settings["ind"]["ma1"].update(type="ema",len=3)
        self.settings["cases"]=[case]
        self.saved=dict(strategy_id="fixture",snapshot_hash="a"*64,instrument="N50",settings=self.settings)
        self.rows1=self.rows(self.first,100)
        self.rows2=self.rows(self.second,110)
        self.rows3=self.rows(self.third,250)

    @staticmethod
    def rows(day,price,volume="5"):
        minute0=(day-date(1970,1,1)).days*1440
        return [dict(minute=minute0+m,open=str(price),high=str(price+2),low=str(price-2),close=str(price),volume=volume)
                for m in range(555,930)]

    def archive(self,rows,end,closed=None):
        calendar={}
        for offset in range((end-self.first).days+1):
            d=self.first+timedelta(days=offset);day=d.isoformat()
            status="closed" if closed==d else "unknown"
            calendar[day]=dict(trade_day=day,status=status,spans=[] if status=="closed" else None,
                evidence_digest="a"*64 if status=="closed" else None,batch_digest="b"*64 if status=="closed" else None)
        return dict(scope=dict(instrument="N50",first=self.first.isoformat(),last=end.isoformat(),source="legacy_gb_spot"),rows=rows,calendar=calendar)

    def evaluate(self,rows,end=None,start=None,closed=None):
        end=end or self.second
        return scan_context(self.saved,self.archive(rows,end,closed),self.first,start or end,end,engine=self.engine)

    def test_recursive_prior_day_matches_canonical_builder_and_no_future_dependency(self):
        old=scan(self.saved,self.rows2,self.second,self.second,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual(old["state"],"condition_source_or_operator_unavailable")
        result=self.evaluate(self.rows1+self.rows2);c=result["days"][0]["cases"][0]
        self.assertEqual(result,seal_page(result))
        self.assertEqual(result["context_seed_day"],self.first.isoformat())
        self.assertFalse(result["acquisition_cutoff_verified"])
        self.assertEqual(c["matches"],3)
        data=combined_data(self.engine,[complete_data(self.engine,self.rows1,self.first),complete_data(self.engine,self.rows2,self.second)])
        expected,bars=self.engine.compute_sources(data,5,normalized(self.engine,self.settings)["ind"])
        for i,sample in enumerate(c["samples"],75):
            for key,cond in zip(("pdh","ma1","rsi"),sample["conditions"]):
                field="left" if key=="rsi" else "right"
                self.assertAlmostEqual(float(cond[field]),expected[key][i])
        extended=self.evaluate(self.rows1+self.rows2+self.rows3,self.third,self.second)
        self.assertEqual(result["days"][0],extended["days"][0])

    def test_wholly_or_partially_missing_prior_day_blocks_later(self):
        for rows in (self.rows1+self.rows3,self.rows1+self.rows2[:-1]+self.rows3):
            result=self.evaluate(rows,self.third)
            self.assertEqual(result["days"][0]["cases"][0]["state"],"prior_context_gap")
            self.assertEqual(result["days"][0]["cases"][0]["matches"],0)
            self.assertNotEqual(result["context_days"][1]["state"],"complete_retained_nominal_session")
        result=self.evaluate(self.rows1+self.rows3,self.third,closed=self.second)
        self.assertEqual(result["context_days"][1]["state"],"reviewed_closed")
        self.assertEqual(result["days"][0]["cases"][0]["matches"],3)
        conflict=self.evaluate(self.rows1+self.rows2+self.rows3,self.third,closed=self.second)
        self.assertEqual(conflict["context_days"][1]["state"],"reviewed_calendar_conflict_or_nonregular_session")
        self.assertEqual(conflict["days"][0]["cases"][0]["state"],"prior_context_gap")

    def test_missing_volume_does_not_contaminate_next_session_and_scope_validated(self):
        data=combined_data(self.engine,[complete_data(self.engine,self.rows(self.first,100,None),self.first),
                                       complete_data(self.engine,self.rows2,self.second)])
        params,available=context_plan(self.engine,normalized(self.engine,self.settings))
        sources,bars=session_sources(self.engine,data,5,params,available)
        self.assertTrue(self.engine.np.isnan(sources["vwap"][:75]).all())
        self.assertTrue((sources["vwap"][75:]==110).all())
        self.settings["general"]["secondary_index"]="BN"
        with self.assertRaisesRegex(ValueError,"single saved spot"):self.evaluate(self.rows1+self.rows2)
        self.settings["general"].pop("secondary_index")
        self.settings["general"]["chart"]="prem"
        with self.assertRaisesRegex(ValueError,"spot-chart"):self.evaluate(self.rows1+self.rows2)
        with self.assertRaises(ValueError):context_window("2025-08-01",self.second,self.second,self.third)
        self.assertEqual(context_window(self.first.isoformat(),self.second,self.second,self.third),self.first)

"""Regression evidence for existing backtest risk and forward-excursion analytics."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class BacktestAnalyticsEvidenceTests(unittest.TestCase):
    def trade(self,day="2026-01-05",net=10,ib=10,**kwargs):
        t=dict(date=day,net=net,gross=net+1,costs=1,r=None,hold=5,mae=2,mfe=4,
               entry=100,qty=10,deployed=1000,side="BUY CE 100",expiry="2026-01-29",
               **{"in":"09:20"},dow=gb.DOWN[0],ib=ib)
        t.update(kwargs)
        return t

    def dataset(self,days,prices=(100,105),*,missing=False):
        d=gb.day_int(days[0]);te=d*1440+560
        ts=np.arange(te,te+5)
        if missing:ts=np.delete(ts,2)
        n=len(ts)
        ct=(ts,np.full(n,100.),np.full(n,105.),np.full(n,98.))
        return SimpleNamespace(du=np.array([gb.day_int(x) for x in days]),
            dO=np.asarray(prices,float),dC=np.asarray(prices,float),base=1,
            opt={(gb.day_int("2026-01-29"),"CE",100.):ct})

    def test_daily_scope_zero_net_day_and_missing_deployment(self):
        trades=[self.trade(net=10),self.trade("2026-01-06",0,deployed=None,basket=True,
                                              side="BASKET 2")]
        out=gb.advanced_stats(trades,10000,["2026-01-07","2026-01-05","2026-01-05"])
        self.assertEqual(out["days"],3)
        self.assertEqual(out["daily_win"],50)
        self.assertEqual(out["sample_scope"]["zero_trade_days"],1)
        self.assertFalse(out["sample_scope"]["exchange_calendar_certified"])
        self.assertEqual(out["deployment_coverage"],{"observed":1,"total":2})
        self.assertEqual(out["avg_deployed"],1000)
        self.assertIsNone(out["roi_deployed"])

    def test_excursion_scatter_and_ratio_never_pool_distinct_denominators(self):
        trades=[self.trade(net=10,mae=2,mfe=8),self.trade(net=-5,basket=True,margin=1000,mtm_low=-100,mtm_peak=200),
                self.trade(net=0,basket=True,margin=None,mtm_low=-50,mtm_peak=100)]
        r=gb.advanced_stats(trades,10000,["2026-01-05"])
        self.assertIsNone(r["eratio"]);self.assertEqual(r["scatter"],[])
        ev=r["excursion_evidence"];self.assertEqual((ev["observed"],ev["unknown"],ev["total"]),(2,1,3))
        g={x["basis"]:x for x in ev["groups"]}
        self.assertEqual(g["single_entry_premium_pct"]["eratio"],4.)
        self.assertEqual(g["single_entry_premium_pct"]["scatter"],[[2.,8.,1]])
        self.assertEqual(g["basket_model_margin_pct"]["eratio"],2.)
        self.assertEqual(g["basket_model_margin_pct"]["scatter"],[[10.,20.,-1]])

    def test_benchmark_gaps_never_use_next_session_price(self):
        first,last="2026-01-05","2026-01-07"
        days=[first,"2026-01-06",last]
        out=gb.advanced_stats([self.trade()],10000,days,D=self.dataset([first,last]))
        self.assertEqual(out["sync"]["dates"],days)
        self.assertEqual(out["sync"]["spot"],[0,None,500])
        self.assertEqual(out["sync"]["benchmark_observed"],2)
        self.assertEqual(out["sync"]["benchmark_base_date"],first)

    def test_forward_excursion_requires_complete_horizon(self):
        first,last="2026-01-05","2026-01-07"
        trade=self.trade()
        out=gb.advanced_stats([trade],10000,[first,last],D=self.dataset([first,last]))
        self.assertEqual(out["eratio_decay"],[dict(min=5,n=1,total=1,mfe=5.,mae=2.,ratio=2.5)])
        out=gb.advanced_stats([trade],10000,[first,last],D=self.dataset([first,last],missing=True))
        self.assertEqual(out["eratio_decay"],[])

    def test_atr_regime_independent_of_future_observations(self):
        a=np.r_[np.arange(1.,11.),100.,np.full(20,200.)]
        trades=[self.trade()]
        out=gb.advanced_stats(trades,10000,["2026-01-05"],Sx={"atr":a})
        a[11:]=.001
        altered=gb.advanced_stats(trades,10000,["2026-01-05"],Sx={"atr":a})
        self.assertEqual(out["regime"]["atr"],altered["regime"]["atr"])
        self.assertEqual(out["regime"]["atr"][0]["n"],1)
        self.assertIn("বেশি",out["regime"]["atr"][0]["k"])

    def test_drawdown_length_and_unavailable_gap(self):
        first,last="2026-01-05","2026-01-07"
        days=[first,"2026-01-06",last]
        trades=[self.trade(net=-10),self.trade("2026-01-06",net=10)]
        out=gb.advanced_stats(trades,10000,days,D=self.dataset([first,last]))
        self.assertEqual(out["top_dd"][0]["days"],1)
        self.assertNotIn("gap",out["regime"])


if __name__=="__main__":
    unittest.main()

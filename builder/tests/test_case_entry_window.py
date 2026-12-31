"""Case-level entry cutoff on shared Backtest/Paper signals."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class EntryWindowTests(unittest.TestCase):
    def setUp(self):
        self.day=gb.day_int("2026-12-03")*1440
        self.B=SimpleNamespace(e=np.arange(self.day+560,self.day+571),day=np.full(11,self.day//1440),n=11)
        self.ent=np.ones(11,dtype=bool)
        self.G=dict(win_from="09:20",win_to="14:30",sqoff="15:15",fresh=False)
        self.cs=dict(trigger="both",entry_time="09:22",entry_start="",entry_end="09:25")

    def minutes(self,**kw):
        return (self.B.e[gb.case_entry_signals(self.G,self.cs,self.B,self.ent,**kw)]%1440).tolist()

    def test_inclusive_end_and_delayed_fill(self):
        self.assertEqual(self.minutes(),[562,563,564,565])
        self.assertEqual(self.minutes(delay=2),[562,563])
        self.assertEqual(self.minutes(premium=True),[562,563,564,565])

    def test_independent_conditional_and_fixed_time_windows(self):
        self.cs.update(trigger="cond",entry_start="09:24")
        self.assertEqual(self.minutes(),[564,565])
        self.cs.update(trigger="time",entry_time="09:25")
        self.assertEqual(self.minutes(),[565])
        self.assertEqual(self.minutes(delay=1),[])
        self.cs.update(entry_end="")
        self.assertEqual(self.minutes(delay=1),[565])

    def test_validation_and_old_strategy(self):
        with patch.object(gb,"BASE_TF",1):
            raw=dict(general=dict(tf=1),cases=[dict(trigger="both",entry_time="10:00",entry_end="09:59")])
            with self.assertRaisesRegex(ValueError,"Entry start"):gb.norm_settings(raw)
            for invalid in ("09:60","25:00","9:30",None):
                raw["cases"][0]["entry_end"]=invalid
                with self.assertRaises(ValueError):gb.norm_settings(raw)
            raw["cases"][0].pop("entry_end")
            st=gb.norm_settings(raw)
            self.assertEqual(st["cases"][0]["entry_end"],"")
            self.assertEqual(gb.case_entry_bounds(st["general"],st["cases"][0]),(600,870))

    def test_basket_cutoff_forwarded(self):
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(dict(general=dict(tf=1),cases=[dict(trigger="both",entry_time="09:22",
                entry_end="09:25",legs=[gb.default_leg("BUY","CE"),gb.default_leg("BUY","PE")])]))
            cfg=gb.sell_norm(gb.unified_to_sell_cfg(st,st["cases"][0]))
            self.assertEqual(cfg["entry"]["end_time"],"09:25")
            self.assertEqual(cfg["exit"]["time"],"15:15")

    def test_delayed_fill_cannot_open_at_squareoff_without_explicit_case_end(self):
        self.G["sqoff"]="09:25"
        self.cs.update(trigger="cond",entry_start="",entry_end="")
        self.assertEqual(self.minutes(delay=2),[560,561,562])
        self.B=SimpleNamespace(e=np.zeros(0,dtype=int),day=np.zeros(0,dtype=int),n=0)
        self.ent=np.zeros(0,dtype=bool)
        self.assertEqual(self.minutes(),[])

    def test_premium_scope_does_not_reduce_basket_to_primary_leg(self):
        expiry=gb.day_int("2026-12-10")
        key=(expiry,"CE",100.)
        data=SimpleNamespace(opt={key:object()})
        v=SimpleNamespace(t=self.B.e,_cache={})
        self.B.c=np.full(len(self.B.e),100.)
        with patch.object(gb,"BASE_TF",1):
            settings=gb.norm_settings(dict(general=dict(tf=1,chart="prem"),cases=[
                dict(legs=[gb.default_leg("SELL","CE"),gb.default_leg("BUY","PE","hedge")]),
                dict(action="BUY",opt="CE")]))
        with patch.object(gb,"contract_view",return_value=v),              patch.object(gb,"compute_sources",return_value=({},self.B)),              patch.object(gb,"eval_cond_evidence",return_value=(self.ent,np.ones_like(self.ent))), patch.object(gb,"eval_cond",return_value=self.ent):
            reports=gb.prem_signals(data,settings,{expiry})
        self.assertEqual(set(reports[key]),{1})

    def test_nested_entry_rules_combined_timed_stop_and_no_unfinished_paper_candle(self):
        d=self.day//1440
        t=np.arange(self.day+555,self.day+569,dtype="int64")
        D=gb.Data()
        D._bars,D._cache={},{}
        D.t=t
        D.o=np.full(len(t),100.)
        D.c=np.array([99,99,101,103,104,104,103,102,103,103,103,103,103,103],dtype=float)
        D.h=np.maximum(D.o,D.c)+1
        D.l=np.minimum(D.o,D.c)-1
        D.v=np.full(len(t),100.)
        gb._spot_finish(D,lambda *_:None,view=True)
        D.base=1
        expiry=d+7
        key=(expiry,"CE",100.)
        prices=np.arange(40.,40.+len(t))
        D.opt={key:(t,prices,prices+1,prices-1,prices)}
        D.exp_range={expiry:(int(t[0]),int(t[-1]))};D.expiries=[expiry]
        D.exp_lot={expiry:5};D.opt_contract_lot={key:5}
        D.strikes={(expiry,"CE"):np.array([100.])}
        raw={"general":{"tf":1,"fresh":False,"win_from":"09:15","win_to":"09:25","sqoff":"09:26",
                        "slip":0,"brokerage":0,"charges_pct":0,"max_trades":1,"delay":1},
             "cases":[{"trigger":"both","entry_time":"09:18","entry_end":"09:19","time_stop":1,
                       "sl":{"mode":"none"},"tp":{"mode":"none"},"exit":[],
                       "entry":[gb.slot("close","above","number",100),
                                 dict(gb.slot("volume","above","number",1000,join="OR"),group_open=1),
                                 dict(gb.slot("close","below","number",98),group_close=1)]}]}
        with patch.object(gb,"BASE_TF",1):
            model=gb.backtest(D,raw,light="trades")["trades"]
            early=gb.paper_eval(D,raw,self.day+558)
            complete=gb.paper_eval(D,raw,self.day+566)
        self.assertEqual(early,[])
        self.assertEqual([(r["in"],r["out"],r["qty"],r["gross"]) for r in model],
                         [("09:19","09:20",5,5.)])
        self.assertEqual(complete,model)


class PremiumDelayTests(unittest.TestCase):
    """Premium signals must honor the same fill-delay and cutoff model."""
    def setUp(self):
        self.day=gb.day_int("2026-12-03")
        t=np.arange(self.day*1440+555,self.day*1440+575,dtype="int64")
        self.D=gb.Data()
        D=self.D
        D._bars,D._cache={},{}
        D.t=t
        D.o=D.c=np.full(len(t),100.)
        D.h,D.l,D.v=D.o+1,D.o-1,np.full(len(t),100.)
        gb._spot_finish(D,lambda *_:None,view=True)
        D.base=1
        expiry=self.day+7
        key=(expiry,"CE",100.)
        prices=np.arange(40.,40.+len(t))
        D.opt={key:(t,prices,prices+1,prices-1,prices)}
        D.exp_range={expiry:(int(t[0]),int(t[-1]))}
        D.expiries=[expiry]
        D.exp_lot={expiry:5}
        D.opt_contract_lot={key:5}
        D.strikes={(expiry,"CE"):np.array([100.])}
        self.raw={"general":{"chart":"prem","tf":1,"win_from":"09:15","win_to":"09:29",
                             "sqoff":"09:30","slip":0,"brokerage":0,"charges_pct":0,
                             "max_trades":1,"delay":2},
                  "cases":[{"trigger":"time","entry_time":"09:20","entry_end":"09:25",
                            "time_stop":1,"sl":{"mode":"none"},"tp":{"mode":"none"},"exit":[]}]}

    def run_model(self, **kwargs):
        with patch.object(gb,"BASE_TF",1):
            return gb.backtest(self.D,self.raw,light="trades",**kwargs)["trades"]

    def test_delay_moves_entry_and_exit_on_actual_premium_series(self):
        trade,=self.run_model()
        self.assertEqual((trade["in"],trade["out"],trade["entry"],trade["exit"]),
                         ("09:22","09:23",47.,48.))

    def test_delay_cache_and_inclusive_case_cutoff(self):
        self.raw["cases"][0]["entry_end"]="09:21"
        self.raw["general"]["delay"]=0
        self.assertEqual(self.run_model()[0]["in"],"09:20")
        self.raw["general"]["delay"]=2
        self.assertEqual(self.run_model(),[])
        self.raw["general"]["delay"]=1
        self.assertEqual(self.run_model()[0]["in"],"09:21")

    def test_delayed_fill_at_squareoff_is_not_an_entry(self):
        self.raw["cases"][0]["entry_end"]=""
        self.raw["cases"][0]["entry_start"]="09:20"
        self.raw["general"].update(sqoff="09:22",win_to="09:21")
        self.assertEqual(self.run_model(),[])

    def test_prefix_cannot_open_future_delayed_trade(self):
        self.assertEqual(self.run_model(now=self.day*1440+561),[])

    def test_paper_prefix_uses_same_delayed_contract_entry_and_result(self):
        with patch.object(gb,"BASE_TF",1):
            settings=gb.norm_settings(self.raw)
            self.assertEqual(gb.paper_eval(self.D,settings,self.day*1440+561),[])
            self.assertEqual(gb.paper_eval(self.D,settings,self.day*1440+566),self.run_model())

    def test_missing_exact_delayed_option_bar_is_not_a_fill(self):
        key=next(iter(self.D.opt))
        contract=self.D.opt[key]
        keep=contract[0]!=self.day*1440+562
        self.D.opt[key]=tuple(column[keep] for column in contract)
        self.assertEqual(self.run_model(),[])

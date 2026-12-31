"""Validated user-defined arithmetic uses the existing shared strategy evaluator."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class CustomFormulaTests(unittest.TestCase):
    def test_validation_never_evaluates_python_code(self):
        good=dict(gb.slot("close","above","number",0),left_formula="(close-open)/open*100",
                  right_formula="ma1 * 1.01")
        raw={"cases":[{"entry":[good],"exit":[]}]}
        self.assertEqual(gb.norm_settings(raw)["cases"][0]["entry"][0]["left_formula"],good["left_formula"])
        self.assertEqual(gb.slot_source_names(good,"left"),["close","open"])
        self.assertEqual(gb.slot_source_names(good,"right"),["ma1"])
        for expr in ("__import__('os')","close.__class__","close[0]","abs(close)","close**2",
                     "close//2","close>0","close and open","number+close","missing_source+close",
                     "close+1e309","close+1000000000001","True+close","5+3","close+#x",
                     "close"+"+1"*50,None,[],False):
            with self.subTest(expr=expr):
                bad=dict(good,left_formula=expr)
                with self.assertRaises(ValueError):
                    gb.norm_settings({"cases":[{"entry":[bad]}]})

    def test_arithmetic_lag_unknown_division_and_future_gap(self):
        S={"close":np.array([100.,110.,120.,130.]),"open":np.array([100.,100.,0.,100.]),
           "high":np.array([101.,111.,121.,131.]),"low":np.array([99.,99.,119.,99.])}
        rule=dict(gb.slot("close","above","number",999),left_formula="(close-open)/open*100",
                  right_formula="(high-low)*0.1")
        left,right=gb.slot_operands(S,rule,4)
        np.testing.assert_allclose(left,[0,10,np.nan,30],equal_nan=True)
        np.testing.assert_allclose(right,[.2,1.2,.2,3.2])
        np.testing.assert_array_equal(gb.eval_slot(S,rule,4),[False,True,False,True])
        # Lag cannot bridge a missing observed candle even if both operands at
        # the endpoints are finite. A gap must not manufacture a formula signal.
        shifted=dict(rule,ls=1,rs=1)
        np.testing.assert_array_equal(gb.eval_slot(S,shifted,4,adjacent=[True,True,False,True]),
                                      [False,False,False,False])
        crossing=dict(gb.slot("close","cross_above","number",5),left_formula="(close-open)/open*100")
        np.testing.assert_array_equal(gb.eval_slot(S,crossing,4),[False,True,False,False])

    def model_fixture(self):
        day=gb.day_int("2026-12-03")*1440
        t=np.arange(day+555,day+569,dtype="int64")
        D=gb.Data();D._bars,D._cache={},{};D.t=t
        D.o=np.full(len(t),100.);D.c=np.array([99,99,101,103,104,104,103,102,103,103,103,103,103,103],dtype=float)
        D.h=np.maximum(D.o,D.c)+1;D.l=np.minimum(D.o,D.c)-1;D.v=np.full(len(t),100.)
        gb._spot_finish(D,lambda *_:None,view=True);D.base=1
        expiry=day//1440+7;key=(expiry,"CE",100.)
        prices=np.arange(40.,40.+len(t))
        D.opt={key:(t,prices,prices+1,prices-1,prices)}
        D.exp_range={expiry:(int(t[0]),int(t[-1]))};D.expiries=[expiry]
        D.exp_lot={expiry:5};D.opt_contract_lot={key:5};D.strikes={(expiry,"CE"):np.array([100.])}
        raw={"general":{"tf":1,"fresh":False,"win_from":"09:15","win_to":"09:25","sqoff":"09:26",
                        "slip":0,"brokerage":0,"charges_pct":0,"max_trades":1},
             "cases":[{"trigger":"both","entry_time":"09:18","entry_end":"09:19","time_stop":1,
                       "sl":{"mode":"none"},"tp":{"mode":"none"},"exit":[],
                       "entry":[dict(gb.slot("close","above","number",2),left_formula="close-open")]}]}
        return D,raw,day

    def test_actual_backtest_and_paper_share_formula_and_case_window(self):
        D,raw,day=self.model_fixture()
        with patch.object(gb,"BASE_TF",1):
            model=gb.backtest(D,raw,light="trades")["trades"]
            early=gb.paper_eval(D,raw,day+558)
            complete=gb.paper_eval(D,raw,day+566)
            raw["cases"][0]["entry_end"]="09:18"
            no_window=gb.backtest(D,raw,light="trades")["trades"]
        self.assertEqual(early,[])
        self.assertEqual([(r["in"],r["out"],r["qty"],r["gross"]) for r in model],[("09:19","09:20",5,5.)])
        self.assertEqual(complete,model)
        self.assertEqual(no_window,[])

    def make_zero_range(self,D,index):
        D.o[index]=D.c[index]=D.h[index]=D.l[index]=100.
        D._bars.clear();D._cache.clear()
        gb._spot_finish(D,lambda *_:None,view=True);D.base=1

    def test_active_formula_unknown_errors_but_future_and_outside_window_do_not(self):
        D,raw,day=self.model_fixture()
        raw["cases"][0]["entry"][0].update(left_formula="close/(high-low)",num=0)
        self.make_zero_range(D,0) # 09:16 close is outside the 09:18 entry window
        with patch.object(gb,"BASE_TF",1):
            self.assertTrue(gb.backtest(D,raw,light="trades")["trades"])
        D,raw,day=self.model_fixture()
        raw["cases"][0]["entry"][0].update(left_formula="close/(high-low)",num=0)
        self.make_zero_range(D,3) # 09:19 close not yet known at 09:18
        with patch.object(gb,"BASE_TF",1):
            gb.paper_eval(D,raw,day+558)
            with self.assertRaisesRegex(ValueError,"Custom formula operands unknown.*entry window"):
                gb.paper_eval(D,raw,day+559)
            with self.assertRaisesRegex(ValueError,"Custom formula operands unknown.*entry window"):
                gb.backtest(D,raw,light="trades")
        D,raw,day=self.model_fixture()
        raw["cases"][0]["entry"][0].update(left_formula="rsi+1",num=0)
        with patch.object(gb,"BASE_TF",1):
            with self.assertRaisesRegex(ValueError,"Custom formula operands unknown"):
                gb.backtest(D,raw,light="trades")

    def test_incomplete_active_chart_bucket_is_not_a_zero_trade_formula_report(self):
        D,raw,day=self.model_fixture()
        raw["general"].update(tf=5,win_from="09:20",win_to="09:20")
        raw["cases"][0].update(trigger="cond",entry_end="09:20")
        for field in ("t","o","h","l","c","v"):
            setattr(D,field,np.delete(getattr(D,field),2))
        D._bars.clear();D._cache.clear();gb._spot_finish(D,lambda *_:None,view=True);D.base=1
        with patch.object(gb,"BASE_TF",1):
            with self.assertRaisesRegex(ValueError,"Custom formula operands unknown.*entry window"):
                gb.backtest(D,raw,light="trades")

    def test_exit_formula_unknown_only_during_modeled_exposure_is_blocker(self):
        for index,blocked in ((5,False),(4,True)):
            D,raw,day=self.model_fixture()
            raw["cases"][0]["exit"]=[dict(gb.slot("close","above","number",10000),left_formula="close/(high-low)")]
            self.make_zero_range(D,index)
            with patch.object(gb,"BASE_TF",1):
                if blocked:
                    with self.assertRaisesRegex(ValueError,"Custom formula operands unknown.*exit window"):
                        gb.backtest(D,raw,light="trades")
                else:
                    self.assertEqual(gb.backtest(D,raw,light="trades")["trades"][0]["out"],"09:20")

    def test_rejected_formula_keeps_closed_rule_audit_inert(self):
        D,raw,day=self.model_fixture()
        D._strict_paper=True
        raw["cases"][0]["entry"][0].update(left_formula="close/(high-low)",num=0)
        raw["cases"][0]["entry"].append(gb.slot("close","above","number",0,join="OR"))
        self.make_zero_range(D,3)
        audit=[]
        with patch.object(gb,"BASE_TF",1):
            with self.assertRaisesRegex(ValueError,"Custom formula operands unknown"):
                gb.paper_eval(D,raw,day+559,closed_rule_observations=audit)
        self.assertEqual(audit,[])

    def test_premium_formula_unknown_on_exact_candidate_contract(self):
        D,raw,day=self.model_fixture()
        raw["general"]["chart"]="prem"
        raw["cases"][0].update(trigger="cond",entry_start="09:18",entry_end="09:19")
        raw["cases"][0]["entry"][0].update(left_formula="close/(high-low)",num=0)
        key=next(iter(D.opt))
        times,o,h,l,c=D.opt[key]
        h[2]=l[2]=o[2]=c[2]=42.
        with patch.object(gb,"BASE_TF",1):
            with self.assertRaisesRegex(ValueError,"Custom formula operands unknown.*entry window"):
                gb.backtest(D,raw,light="trades")

    def test_paper_volume_gate_tracks_formula_and_advisor_abstains(self):
        st=gb.norm_settings({"cases":[{"entry":[dict(gb.slot(),left_formula="volume/close")]}]})
        self.assertTrue(gb.paper_needs_spot_volume(st))
        st["cases"][0]["entry"][0].update(left_formula="close-open",l="volume")
        self.assertFalse(gb.paper_needs_spot_volume(st))
        for advise in (gb.advise,gb.advise2,gb.advise_v4):
            with self.assertRaisesRegex(ValueError,"custom formulas"):
                advise(None,st,{})


if __name__=="__main__":
    unittest.main()

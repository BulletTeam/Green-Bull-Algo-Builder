"""Same-session exit-condition evidence uses the actual Builder evaluator."""
import sys
import unittest
from pathlib import Path
from datetime import date
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"builder"))
sys.path.insert(0,str(ROOT/"backend"))
import algo_builder as gb
from gb_backend.execution.confirmed_run_review import completed_condition_minutes
from gb_backend.execution.pg_order_lifecycle import _normalized_review_settings


class CompletedConditionTests(unittest.TestCase):
    def setUp(self):
        self.day=(date(2026,12,3)-date(1970,1,1)).days*1440
        self.opening=self.day+555
        self.cutoff=self.opening+8
        self.rows=[(self.opening+i,p,p,p,p,None)
                   for i,p in enumerate([100.,100.,110.,100.,100.,110.,110.,110.])]
        self.raw=dict(general=dict(tf=1,chart="spot"),ind={},
            cases=[dict(on=True,entry=[],exit=[dict(l="close",op="above",r="number",num=105)])])

    def evaluate(self,first=None):
        st,cases=_normalized_review_settings(gb,self.raw)
        return completed_condition_minutes(gb,st,cases[0],self.rows,self.day,
                                           self.opening+1 if first is None else first,self.cutoff)

    def test_exact_completed_minutes_and_tf_boundary(self):
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))
        self.raw["general"]["tf"]=3
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6}))
        # The last partial TF bucket never yields a signal.
        self.assertEqual(self.evaluate(self.opening+7),(None,set()))

    def test_missing_history_unknown_volume_and_prior_session(self):
        self.rows.pop(0)
        self.assertEqual(self.evaluate()[0],"condition_history_incomplete")
        self.rows.insert(0,(self.opening,100.,100.,100.,100.,None))
        slot=self.raw["cases"][0]["exit"][0]
        slot.update(l="volume")
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        self.rows=[(*r[:5],200) for r in self.rows]
        self.assertEqual(self.evaluate()[0],None)
        self.raw["general"]["chart"]="prem"
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        slot.update(l="close",op="cross_above",ls=1)
        self.assertEqual(self.evaluate()[0],"condition_prior_session_required")

    def test_recursive_indicator_explicitly_unavailable(self):
        self.raw["cases"][0]["exit"][0].update(l="rsi")
        self.assertEqual(self.evaluate()[0],"condition_source_requires_warmup")
        self.raw["cases"][0]["exit"][0].update(l="close")
        self.raw["general"]["chart"]="prem"
        self.assertEqual(self.evaluate()[0],None)

    def test_configured_finite_windows_use_only_completed_signal_bars(self):
        self.raw["ind"]={"ma1":{"type":"sma","len":2,"tf":2,"src":"close"}}
        slot=self.raw["cases"][0]["exit"][0]
        slot.update(l="ma1",num=104)
        self.assertEqual(self.evaluate()[0],"condition_source_requires_warmup")
        self.assertEqual(self.evaluate(self.opening+4),(None,{self.opening+6,self.opening+7}))
        slot.update(op="rising")
        self.assertEqual(self.evaluate(self.opening+4)[0],"condition_source_requires_warmup")
        self.assertEqual(self.evaluate(self.opening+5),(None,{self.opening+6}))

    def test_rolling_volume_needs_observed_volume_and_complete_window(self):
        self.raw["ind"]={"vol":{"len":3}}
        self.raw["cases"][0]["exit"][0].update(l="rvol",num=0)
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        self.rows=[(*row[:5],10) for row in self.rows]
        self.assertEqual(self.evaluate(self.opening+2)[0],"condition_source_requires_warmup")
        self.assertEqual(self.evaluate(self.opening+3),(None,set(range(self.opening+3,self.cutoff))))

    def test_nested_exit_conditions_use_identical_completed_bar_evaluation(self):
        # A OR (B AND C) differs from legacy (A OR B) AND C.
        a=dict(l="close",op="above",r="number",num=105)
        b=dict(l="close",op="below",r="number",num=105,join="OR",group_open=1)
        c=dict(l="close",op="above",r="number",num=105,join="AND",group_close=1)
        self.raw["cases"][0]["exit"]=[a,b,c]
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))
        b.pop("group_open");c.pop("group_close")
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))
        # Make C false for all bars; explicit group must preserve A.
        c["num"]=120
        self.assertEqual(self.evaluate(),(None,set()))
        b["group_open"]=1;c["group_close"]=1
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))

    def test_grouped_conditions_fail_closed_on_unknown_volume(self):
        self.raw["cases"][0]["exit"]=[
            dict(l="close",op="above",r="number",num=105),
            dict(l="volume",op="above",r="number",num=0,join="OR",group_open=1),
            dict(l="close",op="above",r="number",num=105,group_close=1)]
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        self.rows=[(*row[:5],200) for row in self.rows]
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))


    def test_completed_signal_evidence_rejects_future_duplicate_and_bad_price(self):
        original=list(self.rows)
        expected=self.evaluate()
        for rows in (
            original+[(self.cutoff,999.,999.,999.,999.,None)],
            original[:3]+[original[2]]+original[4:],
            original[:3]+[(original[3][0],100.,99.,98.,100.,None)]+original[4:],
        ):
            with self.subTest(rows=rows):
                self.rows=rows
                self.assertEqual(self.evaluate(),("condition_history_incomplete",set()))
        self.rows=original
        self.assertEqual(self.evaluate(),expected)

    def test_spot_and_premium_price_only_conditions_share_signal_minutes(self):
        from unittest.mock import patch
        for tf in (1,2,3):
            self.raw["general"]["tf"]=tf
            self.raw["general"]["chart"]="spot"
            before=gb.BASE_TF
            with patch.object(gb,"eval_cond",wraps=gb.eval_cond) as canonical:
                spot=self.evaluate()
                self.raw["general"]["chart"]="prem"
                premium=self.evaluate()
                self.assertEqual(spot,premium)
                self.assertIsNone(spot[0])
                self.assertEqual(canonical.call_count,2)
            self.assertEqual(gb.BASE_TF,before)
            self.assertTrue(all(self.opening<minute<self.cutoff for minute in spot[1]))

    def test_engine_failure_restores_shared_timeframe(self):
        from unittest.mock import patch
        st,cases=_normalized_review_settings(gb,self.raw)
        original=gb.BASE_TF
        with patch.object(gb,"eval_cond",side_effect=RuntimeError("fixture evaluator failure")):
            with self.assertRaisesRegex(RuntimeError,"fixture evaluator failure"):
                completed_condition_minutes(gb,st,cases[0],self.rows,self.day,
                                           self.opening+1,self.cutoff)
        self.assertEqual(gb.BASE_TF,original)


class ConditionGrammarTests(unittest.TestCase):
    def setUp(self):
        self.S={k:gb.np.array(v,dtype=float) for k,v in {
            "close":[1,1,0,0,1,0,1,0],
            "open":[0,1,1,0,1,0,0,1],
            "high":[0,0,1,1,1,0,1,1],
            "low":[0,1,0,1,0,1,1,0]}.items()}
        self.n=8

    def row(self,source,join="AND",**kw):
        return dict(gb.slot(source,"above","number",.5,join=join),**kw)

    def test_nested_groups_and_legacy_left_to_right(self):
        a,b,c,d=(self.S[k]>.5 for k in ("close","open","high","low"))
        flat=[self.row("close"),self.row("open","OR"),self.row("high"),self.row("low","OR")]
        gb.np.testing.assert_array_equal(gb.eval_cond(self.S,flat,self.n),((a|b)&c)|d)
        grouped=[self.row("close"),self.row("open","OR",group_open=1),
                 self.row("high",group_open=1),self.row("low","OR",group_close=2)]
        gb.np.testing.assert_array_equal(gb.eval_cond(self.S,grouped,self.n),a|(b&(c|d)))

    def test_disabled_rows_do_not_move_group_boundaries(self):
        a,b=self.S["close"]>.5,self.S["open"]>.5
        rows=[self.row("high",on=False),self.row("close",group_open=1),
              self.row("low","OR",on=False),self.row("open",group_close=1)]
        gb.np.testing.assert_array_equal(gb.eval_cond(self.S,rows,self.n),a&b)
        self.assertIsNone(gb.eval_cond(self.S,[self.row("close",on=False)],self.n))
        self.assertIsNone(gb.eval_cond(self.S,[],self.n))

    def test_invalid_group_shapes_rejected_before_evaluation(self):
        for row in (self.row("close",group_open=1),self.row("close",group_close=1),
                    self.row("close",group_open=9,group_close=9),
                    self.row("close",group_open=True,group_close=1),
                    self.row("close",group_open=1.0,group_close=1),
                    self.row("close",group_open=-1),
                    self.row("close",on=False,group_open=1,group_close=1),
                    self.row("close","XOR")):
            with self.subTest(row=row),self.assertRaises(ValueError):
                gb.eval_cond(self.S,[row],self.n)

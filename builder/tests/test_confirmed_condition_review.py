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

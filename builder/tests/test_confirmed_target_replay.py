"""Actual-fill replay of the existing single-leg target/stop evaluator."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class ConfirmedTargetReplayTests(unittest.TestCase):
    def setUp(self):
        self.cs=dict(action="BUY",sl=dict(mode="pct",val=10),tp=dict(mode="pct",val=50),
            tg=dict(on=True,unit="pct",t1=dict(val=10,qty=50),t2=dict(on=True,val=20,qty=25),
                    a1=dict(mode="be"),a2=dict(mode="t1")),
            trail=dict(mode="none"),be=dict(on=False,val=0),time_stop=0)
        self.rows=[(601,100,111,99,110),(602,110,112,101,111),
                   (603,112,121,101,120),(604,120,122,111,121),
                   (605,111,112,109,110)]

    def review(self,count,allocations=None,fills=()):
        bars=self.rows[:count]
        ct=tuple(gb.np.array(col,dtype="int64" if i==0 else "float64")
                 for i,col in enumerate(zip(*bars)))
        kwargs=dict(confirmed_entry=(100,40))
        if allocations is not None:
            kwargs["confirmed_targets"]=dict(allocations=allocations,fills=list(fills))
        return gb.evaluate_leg_trade(self.cs,set(),ct,0,600,1440,10,{},None,600+count+1,
                                     920,0,True,**kwargs)

    def test_first_target_has_exact_plan(self):
        a=self.review(1)
        self.assertEqual((a["reason"],a["quantity"],a["target_quantity"]),("T1",20,20))
        self.assertEqual(a["stop"],90)

    def test_partial_target_does_not_move_stop(self):
        a=self.review(3,{"T1":20},[(602,"T1",10)])
        self.assertEqual((a["reason"],a["quantity"],a["target_quantity"]),("T1",10,20))
        self.assertEqual(a["stop"],90)

    def test_actual_target_completion_moves_stop_then_review_next_target(self):
        a=self.review(3,{"T1":20},[(602,"T1",20)])
        self.assertEqual((a["reason"],a["quantity"],a["stop"]),("T2",10,100))
        a=self.review(5,{"T1":20,"T2":10},[(602,"T1",20),(604,"T2",10)])
        self.assertEqual((a["reason"],a["quantity"]),("SL",10))
        self.assertAlmostEqual(a["stop"],110)

    def test_plan_and_timeline_conflicts_fail_closed(self):
        self.assertEqual(self.review(3,{"T1":10},[(602,"T1",10)])["state"],
                         "confirmed_target_plan_mismatch")
        self.assertEqual(self.review(3,{"T1":20},[(601,"T1",20)])["state"],
                         "confirmed_target_timeline_conflict")
        self.assertEqual(self.review(4,{"T2":10},[(604,"T2",10)])["state"],
                         "confirmed_target_timeline_conflict")
        self.rows[1]=(602,85,112,84,111)
        self.assertEqual(self.review(3,{"T1":20},[(602,"T1",20)])["state"],
                         "confirmed_target_timeline_conflict")

    def test_nested_exit_needs_observed_cross_and_keeps_actual_target_remainder(self):
        self.cs["tg"]["t2"]["on"]=False
        source={"close":gb.np.array([98.,101.,98.,103.,102.]),
                "ma1":gb.np.array([float("nan"),100.,100.,100.,100.]),
                "volume":gb.np.array([0.,100.,100.,100.,0.])}
        rule=[dict(gb.slot("close","cross_above","ma1"),group_open=1),
              dict(gb.slot("volume","above","number",50),group_close=1)]
        active=gb.eval_cond(source,rule,5)
        completed={m for (m,*_),passed in zip(self.rows,active) if passed}
        self.assertEqual(completed,{604})
        bars=tuple(gb.np.array(col,dtype="int64" if i==0 else "float64")
                   for i,col in enumerate(zip(*self.rows)))
        result=gb.evaluate_leg_trade(self.cs,completed,bars,0,600,1440,10,{},None,606,
                                     920,0,True,confirmed_entry=(100,40),
                                     confirmed_targets={"allocations":{"T1":20},"fills":[(602,"T1",20)]})
        self.assertEqual((result["state"],result["reason"],result["trigger_minute"],
                          result["quantity"],result["stop"]),
                         ("exit_signal_review","Signal Exit",604,20,100.))
        self.assertNotIn("filled_quantity",result)

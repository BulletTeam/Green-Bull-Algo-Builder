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
        with patch.object(gb,"contract_view",return_value=v),              patch.object(gb,"compute_sources",return_value=({},self.B)),              patch.object(gb,"eval_cond",return_value=self.ent):
            reports=gb.prem_signals(data,settings,{expiry})
        self.assertEqual(set(reports[key]),{1})

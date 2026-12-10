"""Regression tests for shared settings, grouped conditions and exact entry windows."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class TradingSettingsTests(unittest.TestCase):
    def normalize(self,case,**general):
        return gb.norm_settings(dict(general=dict(tf=gb.BASE_TF,**general),cases=[case]))

    def test_entry_end_is_inclusive_but_squareoff_is_excluded(self):
        st=self.normalize(dict(trigger='cond',entry_start='09:25',entry_end='15:20'),
                          win_from='09:20',win_to='15:25',sqoff='15:20')
        self.assertEqual(gb.case_entry_bounds(st['general'],st['cases'][0]),(565,919))

    def test_time_and_combined_triggers_cannot_enter_before_start(self):
        with self.assertRaises(ValueError):
            self.normalize(dict(trigger='time',entry_time='09:20',entry_start='09:25'))
        st=self.normalize(dict(trigger='both',entry_time='09:20',entry_start='09:25',entry_end='09:30'))
        self.assertEqual(gb.case_entry_bounds(st['general'],st['cases'][0]),(565,570))

    def test_invalid_condition_settings_fail_closed(self):
        for row in (dict(op='XOR'),dict(ls=-1),dict(rs=1.5),dict(num=float('nan')),
                    dict(mul=float('inf')),dict(group_open=1),dict(join='XOR')):
            with self.subTest(row=row),self.assertRaises(ValueError):
                self.normalize(dict(entry=[row]))
        for case in (dict(trigger='unknown'),dict(entry_time='25:00'),dict(entry=[None])):
            with self.subTest(case=case),self.assertRaises(ValueError):
                self.normalize(case)

    def test_basket_leg_identity_and_risk_never_silently_default(self):
        case=dict(legs=[gb.default_leg("SELL","CE"),gb.default_leg("BUY","PE","hedge")])
        case["legs"][1]["exp"]="next"
        normalized=self.normalize(case)["cases"][0]
        self.assertEqual([x["exp"] for x in normalized["legs"]],["near","next"])
        self.assertEqual([x["action"] for x in normalized["legs"]],["SELL","BUY"])
        for diff in ({"opt":"bad"},{"lots":1.5},{"exp":"unknown"},{"action":"exit"},
                     {"strike":{"mode":"delta","delta":2}},{"strike":{"mode":"offset","off":1.8}}):
            with self.subTest(diff=diff),self.assertRaises(ValueError):
                self.normalize(dict(legs=[case["legs"][0],dict(case["legs"][1],**diff)]))
        for risk in ({"mtm_sl":float("nan")},{"reentry":2.5},{"adj_ratio":float("inf")}):
            with self.subTest(risk=risk),self.assertRaises(ValueError):
                self.normalize(dict(case,basket=risk))
        with self.assertRaises(ValueError):self.normalize(case,capital=float("nan"))

    def test_group_roundtrip_and_existing_mapped_binding(self):
        rows=[dict(l='close',op='above',r='number',num=100,group_open=1),
              dict(l='close',op='below',r='number',num=120,join='OR',group_close=1)]
        raw=dict(general=dict(tf=5),cases=[dict(entry=rows,exit=rows)])
        st=gb.norm_settings(raw)
        self.assertEqual(st['cases'][0]['entry'],st['cases'][0]['exit'])
        self.assertEqual(st['cases'][0]['entry'][0]['group_open'],1)
        self.assertEqual(st['cases'][0]['entry'][1]['group_close'],1)
        raw['general']['mapped_series']='bound-example'
        with self.assertRaises(ValueError):gb.norm_settings(raw)
        mapped=gb.norm_settings(raw,mapped_binding='bound-example',source_interval=5)
        self.assertEqual(mapped['general']['mapped_series'],'bound-example')


if __name__=='__main__':unittest.main()

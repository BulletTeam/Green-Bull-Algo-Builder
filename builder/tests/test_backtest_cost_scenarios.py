import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class CostScenarios(unittest.TestCase):
    def test_only_explicit_cost_changes_with_unchanged_baseline(self):
        raw={"general": {"delay": 1, "slip": .5, "brokerage": 20, "charges_pct": .15}}
        observed=[]
        fixture=SimpleNamespace(base=1)
        def run(data, settings, light):
            self.assertIs(data,fixture)
            self.assertTrue(light)
            g=settings["general"]
            observed.append(g.copy())
            costs=g["brokerage"]+g["slip"]
            return {"stats":{"all":dict(n=1, gross=100,costs=costs,net=100-costs,dd=-5,win=100,pf=99,
                                         profit_factor_state="unbounded",exp=100-costs)}}
        with patch.object(gb,"backtest",run):
            result=gb.tc_backtest_scenarios(fixture,raw,[dict(name="Wider",slippage_multiplier=2,
                                                             brokerage_multiplier=1.5,extra_delay_bars=2)])
        self.assertEqual(raw["general"]["delay"],1)
        self.assertEqual([x["delay"] for x in observed],[1,3])
        self.assertEqual([x["slip"] for x in observed],[.5,1])
        self.assertEqual(result["rows"][1]["delta_net"],-10.5)
        self.assertEqual(result["rows"][1]["profit_factor_state"],"unbounded")
        self.assertFalse(result["live_certified"])

    def test_validation_occurs_before_any_engine_run(self):
        invalid=[[],[dict(name="baseline")],[dict(name="wrong",extra_delay_bars=True)],
                 [dict(name="wrong",slippage_multiplier=float("nan"))],
                 [dict(name="same"),dict(name="Same")],
                 [dict(name="wrong",auto_optimize=True)],
                 [dict(name="wrong",extra_delay_bars=5)]]
        with patch.object(gb,"backtest") as run:
            for scenarios in invalid:
                with self.subTest(scenarios=scenarios),self.assertRaises(ValueError):
                    gb.tc_backtest_scenarios(SimpleNamespace(base=1),{"general":{"delay":1}},scenarios)
            run.assert_not_called()

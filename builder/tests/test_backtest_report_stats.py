"""Close-only P&L, model costs and measured leg coverage in reports."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class ReportStats(unittest.TestCase):
    def test_baskets_reconcile_model_gross_not_attributed_net(self):
        out = gb.backtest_pnl_evidence([
            dict(gross=10, costs=3, net=7, basket=True, legs=[
                dict(act="BUY", opt="CE", role="hedge", pnl=-2),
                dict(act="SELL", opt="PE", role="core", pnl=12)]),
            dict(gross=-4, costs=1, net=-5),
            dict(gross=500, costs=0, net=500, open=True),
        ], 100)
        self.assertEqual(out["equity"], [100, 107, 102])
        self.assertEqual(out["basket"], dict(count=1, gross=10, costs=3, net=7))
        self.assertEqual(out["single"]["net"], -5)
        self.assertEqual(out["leg_gross"]["status"], "observed")
        self.assertEqual(out["leg_gross"]["groups"][0]["gross"], -2)
        self.assertIsNone(out["leg_gross"]["groups"][0]["net"])
        self.assertEqual(out["distribution"]["median"], 1)
        self.assertEqual(out["open_excluded"], 1)

    def test_missing_imbalanced_and_empty_are_distinct(self):
        f = gb.backtest_pnl_evidence
        self.assertIsNone(f([], 100)["distribution"]["median"])
        self.assertEqual(f([], 100)["leg_gross"]["status"], "not_applicable")
        trade = dict(basket=True, gross=20, costs=2, net=18,
                     legs=[dict(act="BUY", opt="CE", pnl=10)])
        result=f([trade], 100)
        self.assertEqual(result["leg_gross"]["status"], "partial")
        self.assertEqual(result["leg_gross"]["unreconciled_baskets"], 1)
        self.assertEqual(result["leg_gross"]["groups"], [])
        trade["legs"]=[]
        self.assertEqual(f([trade],100)["leg_gross"]["missing_baskets"],1)

    def test_invalid_capital_is_not_fabricated(self):
        self.assertIsNone(gb.backtest_pnl_evidence([], 0)["equity"])

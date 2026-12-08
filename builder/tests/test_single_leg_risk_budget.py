"""Independent numerical examples for whole-lot model sizing."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class SingleLegRiskBudgetTests(unittest.TestCase):
    def settings(self, **updates):
        return dict(dict(capital=10000, lots=1, max_lots=100,
                         size_mode="risk", risk_pct=1), **updates)

    def test_cannot_afford_one_lot(self):
        self.assertEqual(gb.single_leg_size(self.settings(), 0, 100, 1, "pts", 10, 75),
                         (0, "risk_budget_below_one_lot"))

    def test_no_artificial_equity_floor(self):
        g = self.settings(capital=100000, lots=10)
        self.assertEqual(gb.single_leg_size(g, -95000, 100, 1, "pts", 10, 1), (5, None))
        self.assertEqual(gb.single_leg_size(g, -100000, 100, 1, "pts", 10, 1),
                         (0, "capital_exhausted"))

    def test_decimal_boundary_and_direction(self):
        g = self.settings(capital=1000)
        self.assertEqual(gb.single_leg_size(g, 0, 100.2, 1, "pts", 0.1, 1), (100, None))
        self.assertEqual(gb.single_leg_size(g, 0, 100, -1, "pct", 2, 1), (5, None))
        self.assertEqual(gb.single_leg_size(g, 0, 100, 1, "pct", 2, 1), (5, None))

    def test_missing_stop_is_not_fixed_size_fallback(self):
        self.assertEqual(gb.single_leg_size(self.settings(), 0, 100, 1, "none", 0, 75),
                         (0, "risk_stop_required"))

    def test_compound_equity_below_one_lot(self):
        g = self.settings(size_mode="compound", lots=2)
        self.assertEqual(gb.single_leg_size(g, -8000, 100, 1, "none", 0, 75),
                         (0, "equity_below_one_lot"))

    def test_fixed_size_preserves_explicit_quantity(self):
        self.assertEqual(gb.single_leg_size(self.settings(size_mode="fixed", lots=3),
                         0, 100, 1, "none", 0, 75), (3, None))

    def test_invalid_values(self):
        for cap in (float("nan"), -1, 0):
            self.assertEqual(gb.single_leg_size(self.settings(capital=cap),
                             0, 100, 1, "pts", 10, 75), (0, "invalid_sizing_input"))
        self.assertEqual(gb.single_leg_size(self.settings(), 0, 100, 1, "pts", 10, 0),
                         (0, "invalid_sizing_input"))


if __name__ == "__main__":
    unittest.main()

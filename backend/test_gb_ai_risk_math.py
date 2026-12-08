import unittest
from gb_backend.ai.gb_ai_risk_math import risk_reward, breakeven_win_rate_pct, position_size


class RiskMath(unittest.TestCase):
    def test_rr_long_and_short(self):
        self.assertEqual(risk_reward(100, 95, 110)["rr"], 2.0)
        r = risk_reward(100, 105, 90)
        self.assertEqual((r["rr"], r["direction"]), (2.0, "short"))

    def test_rr_rejects_wrong_side_and_bad_input(self):
        self.assertEqual(risk_reward(100, 95, 98)["state"], "target_on_loss_side")
        for bad in ((100, 100, 110), (0, 95, 110), (True, 95, 110), (100, 95, float("nan")), ("100", 95, 110)):
            self.assertEqual(risk_reward(*bad)["state"], "invalid_input")

    def test_breakeven(self):
        self.assertEqual(breakeven_win_rate_pct(1), 50.0)
        self.assertEqual(breakeven_win_rate_pct(3), 25.0)
        self.assertIsNone(breakeven_win_rate_pct(0))

    def test_size_known_answer(self):
        # 1% of 500000 = 5000 risk; 10 per unit -> 500 units
        r = position_size(500000, 1, 200, 190)
        self.assertEqual((r["state"], r["quantity"], r["risk_amount"]), ("ok", 500, 5000.0))
        self.assertEqual(r["notional"], 100000.0)

    def test_size_rounds_down_to_lots(self):
        r = position_size(500000, 1, 200, 190, lot_size=75)
        self.assertEqual((r["lots"], r["quantity"]), (6, 450))
        self.assertLessEqual(r["risk_amount"], 5000.0)

    def test_exposure_cap_and_zero_size(self):
        r = position_size(500000, 1, 200, 190, max_exposure_pct=10)
        self.assertEqual((r["quantity"], r["capped_by"]), (250, "max_exposure"))
        z = position_size(10000, 0.05, 200, 190)
        self.assertEqual((z["state"], z["quantity"]), ("zero_size", 0))

    def test_invalid(self):
        for args in ((0, 1, 200, 190), (1000, 0, 200, 190), (1000, 1, 200, 200), (1000, 101, 200, 190)):
            self.assertEqual(position_size(*args)["state"], "invalid_input")
        self.assertEqual(position_size(1000, 1, 200, 190, lot_size=0)["state"], "invalid_input")
        self.assertIsNone(position_size(1000, 1, 200, 190, lot_size=True)["quantity"])


if __name__ == "__main__":
    unittest.main()

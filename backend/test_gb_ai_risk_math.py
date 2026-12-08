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


    def test_exact_decimal_boundary(self):
        # 10 rupees risk budget / 0.10 rupee stop distance = 100.
        r = position_size(1000, 1, 100.2, 100.1)
        self.assertEqual((r["quantity"], r["risk_amount"]), (100, 10.0))

    def test_never_round_up_across_risk_boundary(self):
        # Budget is strictly below 10; 100 units would exceed it.
        r = position_size(9.999999999999998, 100, 0.3, 0.2)
        self.assertEqual(r["quantity"], 99)

    def test_exact_exposure_boundary_and_whole_lots(self):
        # 30 exposure budget / 0.30 per unit = 100, or 10 lots.
        r = position_size(300, 100, 0.3, 0.2, lot_size=10, max_exposure_pct=10)
        self.assertEqual((r["quantity"], r["lots"], r["notional"], r["capped_by"]),
                         (100, 10, 30.0, "max_exposure"))

    def test_overflow_returns_explicit_invalid_state(self):
        self.assertEqual(position_size(10**400, 1, 100, 90)["state"], "invalid_input")
        self.assertEqual(position_size(1e308, 100, 1e308, 9e307)["state"], "invalid_input")
        self.assertEqual(risk_reward(1.0, 0.9999999999999999, 1e308)["state"], "invalid_input")


    def test_tiny_nonzero_risk_is_not_rounded_to_zero(self):
        result=risk_reward(1.000001,1,1.000003)
        self.assertEqual(result["state"],"ok")
        self.assertEqual(result["rr"],2)
        self.assertGreater(result["risk_per_unit"],0)
        self.assertGreater(result["reward_per_unit"],0)
        self.assertGreater(breakeven_win_rate_pct(1e10),0)
        result=position_size(1,0.001,1.000001,1)
        self.assertEqual(result["quantity"],10)
        self.assertGreater(result["risk_amount"],0)

    def test_browser_unsafe_quantities_are_rejected(self):
        self.assertEqual(position_size(1e18,100,100,99)["state"],"invalid_input")
        self.assertEqual(position_size(1e18,100,100,99,lot_size=2**53)["state"],"invalid_input")
        self.assertEqual(position_size(1000,1,100,99)["quantity"],10)


if __name__ == "__main__":
    unittest.main()

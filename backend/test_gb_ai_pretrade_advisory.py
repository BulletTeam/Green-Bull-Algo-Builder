import unittest
from gb_backend.ai.gb_ai_pretrade_advisory import advise

ORDER = dict(symbol="RELIANCE", side="BUY", quantity=100, entry=1000, stop=990, target=1030)
CTX = dict(capital=500000, risk_pct_limit=1.0, min_rr=2.0, data_age_seconds=3, max_data_age_seconds=30,
           market_open=True, day_pnl=-500, daily_loss_limit=5000, typical_quantity=100, loss_streak=0)


def codes(r):
    return {f["code"] for f in r["findings"]}


class Pretrade(unittest.TestCase):
    def test_clean_order_is_ok_and_advisory(self):
        r = advise(ORDER, CTX)
        self.assertEqual((r["verdict"], r["findings"], r["advisory_only"]), ("ok", [], True))

    def test_no_stop_blocks(self):
        r = advise(dict(ORDER, stop=None), CTX)
        self.assertEqual(r["verdict"], "block")
        self.assertIn("no_stop", codes(r))

    def test_wrong_side_stop_blocks(self):
        self.assertIn("stop_wrong_side", codes(advise(dict(ORDER, stop=1010), CTX)))

    def test_risk_over_limit_blocks(self):
        r = advise(dict(ORDER, quantity=1000), CTX)  # 10*1000=10000 = 2% > 1%
        self.assertIn("risk_over_limit", codes(r))
        self.assertEqual(r["verdict"], "block")

    def test_low_rr_warns(self):
        r = advise(dict(ORDER, target=1010), CTX)
        self.assertEqual((r["verdict"], "low_rr" in codes(r)), ("warn", True))

    def test_stale_closed_and_loss_limit_block(self):
        self.assertIn("stale_data", codes(advise(ORDER, dict(CTX, data_age_seconds=90))))
        self.assertIn("market_closed", codes(advise(ORDER, dict(CTX, market_open=False))))
        self.assertIn("daily_loss_limit", codes(advise(ORDER, dict(CTX, day_pnl=-5000))))

    def test_unknown_context_is_never_a_pass(self):
        r = advise(ORDER, {})
        self.assertEqual(r["verdict"], "warn")
        self.assertTrue({"unknown_capital", "unknown_data_age", "unknown_market_state"} <= codes(r))

    def test_revenge_sizing_and_duplicate(self):
        r = advise(dict(ORDER, quantity=200, stop=995), dict(CTX, loss_streak=2,
                   recent_orders=[dict(symbol="RELIANCE", side="BUY", seconds_ago=20)]))
        self.assertTrue({"size_up_after_loss", "duplicate_order"} <= codes(r))

    def test_invalid_order_blocks(self):
        for bad in (None, {}, dict(ORDER, side="HOLD"), dict(ORDER, quantity=0), dict(ORDER, entry=-1)):
            self.assertEqual(advise(bad, CTX)["verdict"], "block")


    def test_invalid_quantity_and_stop_never_pass(self):
        for quantity in (1.5,2**53,10**400):
            with self.subTest(quantity=quantity):
                self.assertEqual(advise(dict(ORDER,quantity=quantity),CTX)["verdict"],"block")
        for side,stop in (("BUY",0),("BUY",-1),("SELL",1000)):
            self.assertIn("stop_wrong_side",codes(advise(dict(ORDER,side=side,stop=stop),CTX)))

    def test_unknown_policy_and_malformed_market_state_are_warnings(self):
        r=advise(ORDER,dict(CTX,market_open=1,max_data_age_seconds=None,min_rr=None,daily_loss_limit=None))
        self.assertEqual(r["verdict"],"warn")
        self.assertFalse(r["execution_eligible"])
        self.assertTrue({"unknown_market_state","unknown_data_age_limit","unknown_min_rr","unknown_daily_loss"}<=codes(r))
        self.assertIn("unknown_data_age",codes(advise(ORDER,dict(CTX,data_age_seconds=-1))))
        self.assertIn("unknown_recent_orders",codes(advise(ORDER,dict(CTX,recent_orders=[None]))))
        self.assertEqual(advise([],CTX)["verdict"],"block")


if __name__ == "__main__":
    unittest.main()

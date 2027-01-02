"""Trade outcome and drawdown semantics for the shared Builder statistics."""
import math
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class TradeStatisticsTests(unittest.TestCase):
    def trade(self, net, day="2026-01-05", **extra):
        row = dict(date=day, net=net, gross=net+1, costs=1, hold=5,
                   r=None, mae=2.0, mfe=10.0, ret=0.0, rret=0.0,
                   side="BUY CE 100", dte=3, entry=100, case="Case 1",
                   reason="Square-off", dow=gb.DOWN[0],
                   **{"in": "09:20", "out": "09:25"})
        row.update(extra)
        return row

    def test_flat_outcome_is_neither_loss_nor_win_and_breaks_streak(self):
        rows = [self.trade(x) for x in (-10, 0, -20, 30)]
        stats = gb.calc_stats(rows, 1000)
        self.assertEqual((stats["wins"], stats["losses"], stats["flat"]), (1, 2, 1))
        self.assertEqual(stats["mcl"], 1)
        self.assertEqual(stats["avg_l"], -15)
        self.assertEqual(stats["pf"], 1)
        self.assertEqual(stats["rr"], 2)
        self.assertEqual(stats["win"], 25)
        self.assertEqual(stats["dd"], -30)

    def test_initial_capital_peak_and_recovery(self):
        rows = [self.trade(-10), self.trade(-20, "2026-01-06"),
                self.trade(30, "2026-01-07")]
        result = gb.analyze(rows, 1000, 1)
        info = result["dd_info"]
        self.assertEqual(result["dd"], [-10, -30, 0])
        self.assertIsNone(info["peak_date"])
        self.assertTrue(info["peak_at_initial_capital"])
        self.assertEqual(info["trough_date"], "2026-01-06")
        self.assertEqual(info["rec_date"], "2026-01-07")
        self.assertEqual(info["trades_in_dd"], 2)
        self.assertEqual(info["state"], "recovered")

    def test_last_equal_high_and_unrecovered_drawdown(self):
        dd, peak, trough, recovery = gb._trade_drawdown([10, 0, -3, -2])
        np.testing.assert_array_equal(dd, [0, 0, -3, -5])
        self.assertEqual((peak, trough, recovery), (2, 4, None))
        info = gb.analyze([self.trade(10), self.trade(0)], 1000, 1)["dd_info"]
        self.assertEqual(info["state"], "no_drawdown")
        self.assertIsNone(info["trough_date"])
        self.assertEqual(info["trades_in_dd"], 0)

    def test_basket_grouping_and_excursion_excludes_flat(self):
        rows = [self.trade(10, side="Basket", basket=True, margin=1000,mtm_low=-40,mtm_peak=200),
                self.trade(0, mae=100, mfe=100),
                self.trade(-5, mae=4, mfe=5)]
        result = gb.analyze(rows, 1000, 1)
        self.assertEqual({g["k"] for g in result["by_type"]}, {"BASKET", "CE"})
        exc = result["exc"]
        self.assertEqual((exc["nw"], exc["nl"], exc["flat"]), (1, 1, 1))
        self.assertEqual(exc["state"],"mixed_bases")
        self.assertNotIn("mae_l",exc)
        groups={g["basis"]:g for g in exc["groups"]}
        single=groups["single_entry_premium_pct"];basket=groups["basket_model_margin_pct"]
        self.assertEqual(single["mae_l"],[4]*4)
        self.assertEqual((single["flat"],single["l_touch"]["10"]),(1,0))
        self.assertEqual(basket["mae_w"],[4]*4)
        self.assertEqual(basket["mfe_w"],[20]*4)
        self.assertAlmostEqual(basket["give_avg"],18.9)
        self.assertEqual((exc["observed"],exc["unknown"]),(3,0))

    def test_missing_margin_and_joint_marks_are_unknown_not_zero(self):
        rows=[self.trade(10,basket=True,margin=0,mtm_low=-20,mtm_peak=100,mae=0,mfe=0),
              self.trade(10,basket=True,margin=1000,mtm_low=1e18,mtm_peak=-1e18,mae=0,mfe=0),
              self.trade(10,mae=0,mfe=0)]
        exc=gb.analyze(rows,1000,1)["exc"]
        self.assertEqual((exc["state"],exc["observed"],exc["unknown"]),("partial",1,2))
        self.assertIsNone(exc["groups"][0]["eratio"])
        self.assertNotIn("eratio",exc)
        self.assertEqual(gb.basket_excursion_values(rows[0]),(None,None))
        self.assertEqual(gb.basket_excursion_values(rows[1]),(None,None))
        self.assertEqual(gb.basket_excursion_values(dict(margin=1000,mtm_low=0,mtm_peak=0)),(0,0))

    def test_case_breakdown_keeps_exact_index_for_duplicate_names(self):
        rows = [self.trade(120, case="Same case", case_index=0),
                self.trade(-50, case="Same case", case_index=1),
                self.trade(-20, "2026-01-06", case="Same case", case_index=1)]
        before = [dict(t) for t in rows]
        result = gb.analyze(rows, 1000, 1)
        exact = result["by_case"]
        self.assertEqual([r["case_index"] for r in exact], [0, 1])
        self.assertEqual([r["case_name"] for r in exact], ["Same case", "Same case"])
        self.assertEqual([r["case_identity"] for r in exact], ["exact_case_index"]*2)
        self.assertEqual(len({r["k"] for r in exact}), 2)
        self.assertEqual([(r["n"], r["net"], r["wins"], r["losses"]) for r in exact],
                         [(1, 120, 1, 0), (2, -70, 0, 2)])
        self.assertEqual([r["profit_factor_state"] for r in exact], ["unbounded", "finite"])
        self.assertEqual(sum(r["net"] for r in exact), gb.calc_stats(rows, 1000)["net"])
        self.assertEqual(sum(r["n"] for r in exact), len(rows))
        self.assertEqual(rows, before)

    def test_case_breakdown_does_not_alias_legacy_label_to_exact_case(self):
        rows = [self.trade(10, case="Same case", case_index=0),
                self.trade(-5, case="Same case"),
                self.trade(3, case="Same case", case_index=True)]
        result = gb.analyze(rows, 1000, 1)["by_case"]
        self.assertEqual([(r["case_index"], r["case_identity"], r["n"], r["net"]) for r in result],
                         [(0, "exact_case_index", 1, 10), (None, "unverified_legacy_label", 2, -2)])
        self.assertEqual(len({r["k"] for r in result}), 2)
        self.assertEqual(sum(r["net"] for r in result), 8)
        with self.assertRaisesRegex(ValueError, "case identity"):
            gb.analyze([self.trade(1, case="A", case_index=0),
                        self.trade(2, case="B", case_index=0)], 1000, 1)

    def test_metric_state_distinguishes_unbounded_and_missing(self):
        self.assertEqual(gb.calc_stats([], 1000)["profit_factor_state"], "no_trades")
        self.assertEqual(gb.calc_stats([self.trade(0)], 1000)["profit_factor_state"], "undefined")
        self.assertEqual(gb.calc_stats([self.trade(1)], 1000)["profit_factor_state"], "unbounded")
        self.assertEqual(gb.calc_stats([self.trade(100), self.trade(-1)], 1000)["profit_factor_state"], "capped")
        self.assertEqual(gb.tail_risk_stats([1, 2], 1000)["state"], "insufficient_sample")
        self.assertEqual(gb.tail_risk_stats([1, 2, 3, 4, 5], -1)["state"], "invalid_capital")
        self.assertEqual(gb.tail_risk_stats([1, 2, 3, 4, 5], 1000)["omega_ratio_state"], "unbounded")
        self.assertEqual(gb.deflated_sharpe_ratio([1]*12, 1)["state"], "zero_variance")
        with self.assertRaises(ValueError):
            gb.deflated_sharpe_ratio(list(range(12)), 2, sr_var=-1)
        with self.assertRaises(ValueError):
            gb.calc_stats([self.trade(math.nan)], 1000)


if __name__ == "__main__":
    unittest.main()

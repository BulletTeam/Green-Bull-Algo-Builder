import unittest
from gb_backend.ai.gb_ai_iv_stats import iv_rank_percentile, term_slope

H = [10 + i * 0.1 for i in range(100)]  # 10.0 .. 19.9


class IV(unittest.TestCase):
    def test_rank_and_percentile_known(self):
        r = iv_rank_percentile(H, 15.0)
        self.assertEqual(r["state"], "ok")
        self.assertAlmostEqual(r["rank"], (15.0 - 10.0) / (19.9 - 10.0) * 100, places=1)
        self.assertEqual(r["percentile"], 50.0)

    def test_outside_range_flagged_and_clamped(self):
        r = iv_rank_percentile(H, 25.0)
        self.assertEqual((r["rank"], r["outside_range"]), (100.0, True))

    def test_short_and_invalid_history(self):
        self.assertEqual(iv_rank_percentile(H[:10], 12)["state"], "insufficient_history")
        for bad in ([0] * 80, [True] * 80, [float("nan")] * 80):
            self.assertEqual(iv_rank_percentile(bad, 12)["state"], "invalid_input")
        self.assertEqual(iv_rank_percentile(H, -1)["state"], "invalid_input")

    def test_flat_history_has_no_rank(self):
        self.assertIsNone(iv_rank_percentile([12.0] * 70, 12.0)["rank"])

    def test_term_shapes(self):
        self.assertEqual(term_slope([(7, 12), (30, 15)])["shape"], "contango")
        self.assertEqual(term_slope([(30, 12), (7, 18)])["shape"], "backwardation")
        self.assertEqual(term_slope([(7, 12), (30, 12.05)])["shape"], "flat")
        self.assertEqual(term_slope([(7, 12), (30, 15)])["far_minus_near_pct"], 25.0)

    def test_term_insufficient_invalid(self):
        self.assertEqual(term_slope([(7, 12)])["state"], "insufficient")
        self.assertEqual(term_slope([(7, 12), (7, 13)])["state"], "insufficient")
        self.assertEqual(term_slope([(7, 12), (0, 13)])["state"], "invalid_input")
        self.assertEqual(term_slope([(7, 12), "x"])["state"], "invalid_input")


if __name__ == "__main__":
    unittest.main()

"""Known-answer regressions for the V4 Advisor, without broker or LLM calls."""
import copy
import math
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class AdvisorEvidenceTests(unittest.TestCase):
    def test_trials_and_work_are_distinct_on_warm_cache(self):
        cache, cold, warm, work = {}, set(), set(), []
        def evaluate(settings):
            work.append(settings)
            return {"trades": []}
        for settings in ({"x": 1}, {"x": 2}, {"x": 1.0}):
            gb.advisor_trial(settings, cache, cold, evaluate)
        self.assertEqual(len(cold), 2)
        self.assertEqual(len(work), 2)
        for settings in ({"x": 1}, {"x": 2}, {"x": 1.0}):
            gb.advisor_trial(settings, cache, warm, evaluate)
        self.assertEqual(cold, warm)
        self.assertEqual(len(work), 2, "warm cache must not rerun evaluations")

    def test_failed_attempt_is_counted_without_caching_a_result(self):
        cache, seen = {}, set()
        def fail(_):
            raise ValueError("failed evaluation")
        with self.assertRaises(ValueError):
            gb.advisor_trial({"x": 1}, cache, seen, fail)
        self.assertEqual(len(seen), 1)
        self.assertFalse(cache)

    def days(self):
        return [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(12)]

    def test_bootstrap_constant_loss_known_answer(self):
        days = self.days()
        r = gb.block_mc_fan([{"date": d, "net": -10} for d in days], 200,
                            n=300, observed_days=days)
        self.assertEqual(r["dd_p95"], -120)
        self.assertEqual(r["final"]["p50"], -120)
        self.assertEqual(r["cap20"], 600)
        self.assertEqual(r["p_profit"], 0)
        self.assertEqual(r["p_ruin"], 100)

    def test_bootstrap_preserves_observed_no_trade_days(self):
        days = self.days()
        trades = [{"date": days[0], "net": 10}]
        self.assertIsNone(gb.block_mc_fan(trades, 100))
        r = gb.block_mc_fan(trades, 100, n=300, observed_days=days)
        self.assertEqual(r["n_days"], 12)
        self.assertEqual(r["no_trade_days"], 11)
        self.assertEqual(r["probability_basis"], "historical_bootstrap_frequency_not_forecast")
        self.assertEqual(r["dd_p95"], 0)
        with self.assertRaises(ValueError):
            gb.block_mc_fan(trades, 100, observed_days=days[1:])

    def test_bootstrap_nonfinite_rejected(self):
        days = self.days()
        with self.assertRaises(ValueError):
            gb.block_mc_fan([{"date": days[0], "net": math.nan}], 100, observed_days=days)

    def evidence(self):
        return {"n_base": 300, "final": {"all": {"n": 105}, "test": {"n": 30, "net": 500}},
                "health": {"score": 80}, "quant": {"dsr": {"dsr": 0.95}},
                "wfo": {"oos": {"net": 1000}}, "slip2x_net": 500,
                "perturb": {"runs": 30, "profitable_pct": 80, "state": "observed"}}

    def test_gate_uses_recommended_trade_count_and_heldout(self):
        a = self.evidence()
        self.assertEqual(gb.promotion_gate(a)["status"], "VERIFIED")
        a["final"]["all"]["n"] = 20
        self.assertIn("trades", {f["id"] for f in gb.promotion_gate(a)["failed"]})
        a = self.evidence()
        a["final"]["test"]["net"] = -1
        self.assertIn("heldout", {f["id"] for f in gb.promotion_gate(a)["failed"]})
        a["final"]["test"] = {"n": 0, "net": 0}
        self.assertNotEqual(gb.promotion_gate(a)["status"], "VERIFIED")

    def test_incomplete_perturbation_blocks_verification(self):
        a = self.evidence()
        a["perturb"]["state"] = "incomplete"
        self.assertIn("perturb_complete", {f["id"] for f in gb.promotion_gate(a)["failed"]})


if __name__ == "__main__":
    unittest.main()

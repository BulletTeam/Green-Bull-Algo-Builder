import unittest
from gb_backend.ai.gb_ai_answer_contract import build_answer

C = [dict(text="Close above 20-day high", source="daily_observations:RELIANCE", value=2950.5)]
R = dict(max_loss_pct=1.0, confidence=dict(sample_size=120, wilson_low_pct=48.0))


class Contract(unittest.TestCase):
    def test_complete_take(self):
        a = build_answer("take", C, "Close below 2900", R)
        self.assertEqual((a["verdict"], a["downgraded_because"], a["rejected_claims"]), ("take", None, 0))
        self.assertEqual(a["confidence"]["wilson_low_pct"], 48.0)

    def test_unsourced_claims_rejected_and_no_view(self):
        bad = [dict(text="Looks bullish", source="", value=1), dict(text="x", source="s", value=None), "junk"]
        a = build_answer("take", bad, "inv", R)
        self.assertEqual((a["verdict"], a["downgraded_because"], a["rejected_claims"]),
                         ("no_view", "no_sourced_claims", 3))

    def test_take_needs_invalidation_and_risk(self):
        self.assertEqual(build_answer("take", C, "", R)["downgraded_because"], "take_without_invalidation")
        self.assertEqual(build_answer("take", C, "inv", None)["downgraded_because"], "take_without_risk")

    def test_wait_and_avoid_do_not_need_invalidation(self):
        self.assertEqual(build_answer("wait", C, None, None)["verdict"], "wait")
        self.assertEqual(build_answer("avoid", C, None, None)["verdict"], "avoid")

    def test_unknown_verdict_degrades(self):
        self.assertEqual(build_answer("moon", C, "inv", R)["verdict"], "no_view")

    def test_confidence_needs_sample_and_bound(self):
        weak = dict(R, confidence=dict(sample_size=5, wilson_low_pct=90))
        self.assertIsNone(build_answer("take", C, "inv", weak)["confidence"])
        self.assertIsNone(build_answer("take", C, "inv", dict(R, confidence=87))["confidence"])
        self.assertIsNone(build_answer("take", C, "inv", dict(R, confidence=dict(sample_size=100, wilson_low_pct=150)))["confidence"])

    def test_data_gaps_kept_and_cleaned(self):
        a = build_answer("wait", C, None, None, ["options OI missing", "", None])
        self.assertEqual(a["data_gaps"], ["options OI missing"])


if __name__ == "__main__":
    unittest.main()

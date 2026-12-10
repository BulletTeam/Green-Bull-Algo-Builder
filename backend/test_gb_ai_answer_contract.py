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

    def test_nonfinite_and_empty_values_are_not_sourced_observations(self):
        for value in (float("nan"),float("inf"),"",[],{},{"x":float("nan")}):
            result=build_answer("take",[dict(C[0],value=value)],"inv",R)
            self.assertEqual(result["verdict"],"no_view")
        for malformed in (None,True,1,{}, "text"):
            self.assertEqual(build_answer("take",malformed,"inv",R)["verdict"],"no_view")
        self.assertEqual(build_answer("wait",[dict(C[0],value=0)],None,None)["verdict"],"wait")

    def test_risk_and_mutable_evidence_are_not_implicitly_certified(self):
        for risk in (True,{"confidence":R["confidence"]},dict(R,max_loss_pct=-1),
                     dict(R,max_loss_pct=float("inf")),dict(R,max_loss_pct=True)):
            self.assertEqual(build_answer("take",C,"inv",risk)["downgraded_because"],"take_without_risk")
        claim=dict(C[0],value={"observations":[100]})
        a=build_answer("take",[claim],"inv",R)
        a["claims"][0]["value"]["observations"].append(200)
        self.assertEqual(claim["value"]["observations"],[100])
        self.assertFalse(a["sources_independently_verified"])
        self.assertFalse(a["confidence_is_future_probability"])
        self.assertFalse(a["execution_eligible"])

    def test_data_gaps_kept_and_cleaned(self):
        a = build_answer("wait", C, None, None, ["options OI missing", "", None])
        self.assertEqual(a["data_gaps"], ["options OI missing"])


    def test_unknown_values_cannot_support_a_conditional_take(self):
        for value in ("NaN","N/A","unknown","unavailable","-Infinity",{"indicator":"missing"}):
            with self.subTest(value=value):
                self.assertEqual(build_answer("take",[dict(C[0],value=value)],"inv",R)["verdict"],"no_view")

    def test_risk_requires_explicit_numeric_loss_scope(self):
        for risk in ({"description":"low"},{"max_loss_amount":200},{"max_loss_amount":200,"currency":"inr"},
                     {"max_loss_amount":200,"currency":"INR","max_loss_pct":-1},{"max_loss_pct":1,"max_loss_amount":0}):
            self.assertEqual(build_answer("take",C,"inv",risk)["downgraded_because"],"take_without_risk")
        result=build_answer("take",C,"inv",dict(max_loss_amount=200,currency="INR"))
        self.assertEqual(result["verdict"],"take")
        self.assertFalse(result["confidence_independently_verified"])
        self.assertFalse(result["sources_independently_verified"])


if __name__ == "__main__":
    unittest.main()

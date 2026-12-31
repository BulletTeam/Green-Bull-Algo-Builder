"""Fixed hand-labelled synthetic diagnostic rehearsal."""
from unittest import TestCase
from gb_backend.reliability.stress_scenarios import run_scenarios,scenarios,evaluate_scenario

class SyntheticStressScenarios(TestCase):
    def test_expected_vs_observed_and_scope(self):
        r=run_scenarios()
        self.assertEqual(r["scenario_count"],14)
        self.assertEqual(r["expected_alert_count"],7)
        self.assertEqual(r["observed_alert_count"],7)
        self.assertTrue(r["passed"],r)
        self.assertEqual((r["synthetic_unexpected_alert_count"],r["synthetic_missing_alert_count"],r["evidence_mismatch_count"]),(0,0,0))
        self.assertTrue(r["synthetic_only"])
        self.assertFalse(r["actual_detection_latency_measured"] or r["actual_delivery_latency_measured"] or
                         r["market_false_positive_rate_measured"] or r["execution_eligible"] or r["live"])
        self.assertTrue(all(a["synthetic_detection_bucket_delta"]==0 for s in r["scenarios"] for a in s["observed_alerts"]))
    def test_unknown_conditions_remain_unknown_and_missing_not_gap(self):
        cases={x.name:evaluate_scenario(x) for x in scenarios()}
        for name in ("stale_bucket","future_bucket","observation_identity_changed","halt_hypothesis_without_observations",
                     "broker_outage_hypothesis_without_observations","invalid_ohlc"):
            self.assertEqual(cases[name]["observed_state"],"unavailable")
            self.assertEqual(cases[name]["observed_alerts"],[])
        self.assertEqual(cases["halt_hypothesis_without_observations"]["external_condition"],"exchange_halt_unverified")
        self.assertEqual(cases["broker_outage_hypothesis_without_observations"]["external_condition"],"broker_outage_unverified")
        self.assertEqual(cases["missing_previous_minute_not_price_gap"]["observed_gap"],"unavailable")
        self.assertEqual(cases["missing_previous_minute_not_price_gap"]["observed_five"],"unavailable")

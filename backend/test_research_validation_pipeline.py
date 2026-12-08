"""Cross-engine evidence regression; historical fixtures only, never live orders."""
from datetime import date,timedelta
from decimal import Decimal
from unittest import TestCase
from gb_backend.ai.gb_ai_validation import current_rule,replay,history_digest
from gb_backend.ai.gb_ai_walkforward import walkforward
from gb_backend.ai.gb_ai_bootstrap import simulate
from gb_backend.ai.gb_ai_data_status import dataset_status
from gb_backend.ai.gb_ai_change_digest import digest
from gb_backend.ai.gb_ai_answer_contract import build_answer
from gb_backend.ai.gb_ai_scorecard import summarize_outcomes


def history(n):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                 open=str(100+i),high=str(101+i),low=str(99+i),close=str(100+i))
            for i in range(n)]


class ResearchValidationPipeline(TestCase):
    def test_history_revision_and_out_of_sample_boundaries(self):
        rows=history(266)
        report=walkforward(rows)
        self.assertEqual(report["observation_sha256"],history_digest(rows))
        self.assertEqual(report["bootstrap"]["sample_periods"],report["metrics"]["tested_periods"])
        self.assertEqual(report["bootstrap"]["status"],"historical_resampling")
        self.assertEqual(report["bootstrap"]["metrics"]["excess_p95_pp"],"0.0000")
        short=replay(rows[:81])
        self.assertEqual(short["periods"][0]["signal_observation_sha256"],
                         current_rule(rows[:50])["observation_sha256"])
        changed=[dict(r) for r in rows]
        changed[120]["fetched_at"]="2025-06-01T18:00:00+05:30"
        revised=walkforward(changed)
        self.assertNotEqual(report["observation_sha256"],revised["observation_sha256"])
        self.assertEqual(report["folds"][0]["train_observation_sha256"],
                         revised["folds"][0]["train_observation_sha256"])
        self.assertNotEqual(report["folds"][0]["test_observation_sha256"],
                            revised["folds"][0]["test_observation_sha256"])
        self.assertFalse(revised["point_in_time_verified"])
        self.assertFalse(revised["execution_eligible"])

    def test_missing_dataset_is_not_a_verified_answer_or_prediction(self):
        now="2026-12-08T10:00:00+05:30"
        def snapshot(actual):
            report=dataset_status([dict(name="equity",expected=1000000,actual=actual,
                                    last_ok_iso=now)],now)
            return dict(datasets={x["name"]:x for x in report["datasets"]})
        prev,curr=snapshot(1000000),snapshot(999999)
        self.assertEqual(curr["datasets"]["equity"]["coverage_pct"],99.99)
        changes=digest(prev,curr)
        self.assertEqual(changes["worsened"],1)
        missing=snapshot(None)
        self.assertIsNone(missing["datasets"]["equity"]["coverage_pct"])
        claim=dict(text="Equity data coverage",source="dataset_status",
                   value=missing["datasets"]["equity"]["coverage_pct"])
        answer=build_answer("take",[claim],"price below level",dict(max_loss_pct=1))
        self.assertEqual(answer["verdict"],"no_view")
        self.assertFalse(answer["execution_eligible"])
        self.assertFalse(answer["sources_independently_verified"])

    def test_scenario_receipts_and_saved_outcomes_are_descriptive(self):
        a=simulate([(Decimal(1),Decimal(1))]*30)
        self.assertEqual(a["metrics"]["loss_path_pct"],"0.0000")
        self.assertFalse(a["execution_eligible"])
        result=summarize_outcomes([dict(status="historical_outcome",execution_eligible=False,
            point_in_time_verified=False,metrics=dict(rule_return_pct="0",benchmark_return_pct="-1",
                excess_return_pp="1",active_profitable=None))])
        self.assertEqual(result["counts"]["cash"],1)
        self.assertIsNone(result["active_profit_rate_pct"])
        self.assertFalse(result["independent_sample_verified"])

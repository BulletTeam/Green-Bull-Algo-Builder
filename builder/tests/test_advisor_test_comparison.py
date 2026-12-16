"""The Advisor's holdout veto cannot be replaced by a TRAIN winner or a UI hint."""
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class AdvisorHoldoutComparisonTest(unittest.TestCase):
    def setUp(self):
        self.current = gb.norm_settings(gb.default_settings())
        for i, case in enumerate(self.current["cases"]):
            case["on"] = i == 0
        self.base = deepcopy(self.current)
        self.base["general"]["split"] = 70
        self.candidate = deepcopy(self.base)
        self.candidate["cases"][0]["sl"].update(mode="pct", val=37)
        self.test_meta = dict(days=40, cases_active=1, skipped={"missing": 0},
                              **{"from": "2026-01-01", "split_date": "2026-01-20", "to": "2026-02-10"})

    def report(self, test_pair, *, training_net=100, days=10, **meta):
        sample = [{"date": "2026-01-19", "net": training_net}]
        for i in range(days):
            day = (date(2026, 1, 20) + timedelta(days=i)).isoformat()
            sample += [{"date": day, "net": x} for x in test_pair]
        return dict(trades=sample, meta={**self.test_meta, **meta})

    def run_pair(self, new, *, base=None, original=None, candidate=None, settings=None):
        return gb.advisor_test_decision(self.current if original is None else original,
            self.base if settings is None else settings, self.report((20,-5)) if base is None else base,
            self.candidate if candidate is None else candidate,new,0)

    def test_same_test_and_strict_pareto_both_edges(self):
        for pair in ((21,-5),(19,-4),(21,-4)):
            answer = self.run_pair(self.report(pair, training_net=-100000))
            self.assertTrue(answer["eligible"])
            self.assertEqual(answer["action"],"candidate_for_draft")
            self.assertEqual(answer["reason"],"strict_pareto_on_test")
            self.assertEqual(answer["baseline"],dict(net=150.0,drawdown=5.0,trades=20,trade_days=10))
            self.assertEqual(answer["test_from"],"2026-01-20")

    def test_larger_train_profit_does_not_rescue_tie_or_test_regression(self):
        for pair, reason in (((20,-5),"no_strict_improvement"),((18,-4),"worse_on_test"),
                             ((40,-8),"worse_on_test"),((20,-5.0001),"no_strict_improvement")):
            result=self.run_pair(self.report(pair,training_net=99999999))
            self.assertFalse(result["eligible"])
            self.assertEqual(result["action"],"keep_baseline")
            self.assertEqual(result["reason"],reason)

    def test_rejects_small_both_sides_changed_window_and_skips(self):
        for result, reason in (
            (self.run_pair(self.report((35,-3),days=9)), "insufficient_test_sample"),
            (self.run_pair(self.report((35,-3)),base=self.report((20,-5),days=5)), "insufficient_test_sample"),
            (self.run_pair(self.report((35,-3),split_date="2026-01-21")), "test_window_not_comparable"),
            (self.run_pair(self.report((35,-3),skipped={"missing":1})), "skipped_evidence_not_comparable"),
            (self.run_pair(self.report((35,float("nan")))), "comparison_unavailable"),
        ):
            self.assertFalse(result["eligible"])
            self.assertEqual(result["reason"],reason)

    def test_cost_or_capital_variants_and_multi_case_baseline_fail_closed(self):
        for key, val in (("slip",1.25),("capital",999999)):
            altered=deepcopy(self.candidate)
            altered["general"][key]=val
            self.assertEqual(self.run_pair(self.report((35,-3)),candidate=altered)["reason"],"settings_not_comparable")
        multi=deepcopy(self.current)
        multi["cases"].append(deepcopy(multi["cases"][0]))
        self.assertEqual(self.run_pair(self.report((35,-3)),original=multi)["reason"],"full_strategy_replay_required")
        mismatched=deepcopy(self.base)
        mismatched["cases"][0]["sl"]["val"]+=10
        self.assertEqual(self.run_pair(self.report((35,-3)),settings=mismatched)["reason"],"settings_not_comparable")

    def test_closed_result_order_and_incompatible_original_cost_fail_closed(self):
        out=self.report((30,-3))
        out["trades"][-1]["open"]=True
        self.assertFalse(self.run_pair(out)["eligible"])
        original=deepcopy(self.current)
        original["general"]["slip"]=98.0
        self.assertEqual(self.run_pair(self.report((35,-3)),original=original)["reason"],"settings_not_comparable")

    def test_promotion_never_claims_verified_when_baseline_vetoed(self):
        baseline=dict(n_base=300,final={"all":{"n":105},"test":{"n":30,"net":500}},
            health={"score":80},quant={"dsr":{"dsr":.95}}, wfo={"oos":{"net":1000}},slip2x_net=500,
            perturb={"runs":30,"profitable_pct":80,"state":"observed"})
        self.assertEqual(gb.promotion_gate(baseline)["status"],"VERIFIED")
        baseline["apply_comparison"]=self.run_pair(self.report((40,-8)))
        result=gb.promotion_gate(baseline)
        self.assertNotEqual(result["status"],"VERIFIED")
        self.assertIn("baseline_non_regression",{r["id"] for r in result["failed"]})
        baseline["promotion_gate"]=result
        self.assertIn("বর্তমান সেটিং রাখুন",gb.recommended_plan(baseline,None,1000)["steps"][0])


if __name__ == "__main__":
    unittest.main()

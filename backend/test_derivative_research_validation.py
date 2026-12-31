"""Historical minute coverage regressions; no broker transport."""
from copy import deepcopy
from unittest import TestCase
from gb_backend.ai.derivative_research import historical_research
from test_market_workbench import bundle


class ModelFixture:
    def bs_price(self,*args,**kwargs):
        return 5.0
    def bs_iv(self,premiums,*args,**kwargs):
        return [0.0 for _ in premiums]


class HistoricalCoverageTests(TestCase):
    def report(self,value):
        return historical_research(value,dict(rate_pct="5",iv_pct="20"),ModelFixture())

    def test_reported_count_mismatch_is_not_published_as_coverage(self):
        b=bundle()
        b["items"][0]["sample"]["rows"].pop()
        b["spot"]["rows"].pop()
        out=self.report(b)
        s=out["series"][0]
        self.assertEqual((s["observations"],s["missing_minutes"],s["reported_missing_minutes"]),(2,373,372))
        self.assertEqual(s["coverage_state"],"reported_count_mismatch")
        self.assertEqual(out["spot_missing_minutes"],373)
        self.assertEqual(out["spot_coverage_state"],"reported_count_mismatch")
        self.assertFalse(out["execution_eligible"])
        # A pricing-only adapter cannot supply Greeks; keep all observed coverage and explicitly unavailable Greek fields.
        self.assertTrue(all(p["model_greeks"] is None for p in s["points"]))
        self.assertIn("model_calculation_unavailable",{p["model_greeks_state"] for p in s["points"]})

    def test_invalid_minute_and_coverage_evidence_rejected(self):
        b=bundle()
        for change in ("expected","date","price","duplicate","shape"):
            invalid=deepcopy(b)
            sample=invalid["items"][0]["sample"]
            if change=="expected":sample["expected_minutes"]=1
            elif change=="date":invalid["day"]="20250102"
            elif change=="price":
                row=list(sample["rows"][0]);row[2]="1e500";sample["rows"][0]=row
            elif change=="duplicate":sample["rows"].append(sample["rows"][-1])
            else:sample["rows"][0]=None
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.report(invalid)

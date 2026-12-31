"""Fixed-assumption chart Greek regression: local deterministic fixtures only."""
from datetime import date, datetime
from math import exp
from unittest import TestCase
from unittest.mock import patch

from gb_backend.ai.derivative_research import historical_research
from gb_backend.ai.research_evidence import canonical


DAY = "2025-01-02"
EXP = "2025-01-09"
BASE = (date.fromisoformat(DAY) - date(1970, 1, 1)).days * 1440 + 555


def sample(rows):
    return dict(rows=rows, expected_minutes=375, missing_minutes=375-len(rows))


def bundle(expiry=EXP, minute=BASE):
    spots = [(minute, 100, 103, 98, 100, 10)]
    if expiry != DAY:
        spots.append((minute+1, 100, 103, 98, 101, 10))
    items = []
    for side in ("CE", "PE"):
        rows = [(minute, 5, 6, 4, 5, 10, 100)]
        if expiry != DAY:
            rows.extend([(minute+1, 5, 6, 4, 5, 10, 120),
                         (minute+3, 5, 6, 4, 5, 10, None)])
        items.append(dict(contract=dict(symbol="LOCAL-FIXTURE-"+side,
                                        expiry=expiry, strike="100",
                                        option_type=side), sample=sample(rows)))
    return dict(day=DAY, expiry=expiry, underlying="NIFTY",
                spot=sample(spots), items=items, source="fixture")


ASSUMPTIONS = dict(iv_pct="20", rate_pct="5")


class HistoricalModelGreekTests(TestCase):
    def test_put_call_unit_identities_and_exact_scope(self):
        # Independent European identities check the unit conventions, not
        # simply a comparison with a second call to the same Greek adapter.
        report = historical_research(bundle(), ASSUMPTIONS)
        evidence = report["greeks_evidence"]
        self.assertEqual(evidence["assumptions_basis"], "fixed_user_iv_rate")
        self.assertTrue(evidence["per_unit"])
        for k in ("live", "provider_reported", "execution_eligible"):
            self.assertIs(evidence[k], False)
        ce, pe = report["series"]
        self.assertEqual((ce["contract"]["option_type"], pe["contract"]["option_type"]), ("CE","PE"))
        for c, p in zip(ce["points"][:2], pe["points"][:2]):
            self.assertEqual(c["minute"], p["minute"])
            self.assertEqual(c["spot_close"], p["spot_close"])
            self.assertEqual(c["model_greeks_state"], "fixed_user_assumptions")
            self.assertEqual(p["model_greeks_state"], "fixed_user_assumptions")
            years = (datetime.fromisoformat(EXP+"T15:30:00+05:30") -
                     datetime.fromisoformat(c["close_time"])).total_seconds()/(365*86400)
            cg = {k: float(v) for k, v in c["model_greeks"].items()}
            pg = {k: float(v) for k, v in p["model_greeks"].items()}
            discount = 100*exp(-.05*years)
            self.assertGreater(cg["delta"], 0)
            self.assertLess(pg["delta"], 0)
            self.assertGreater(cg["gamma"], 0)
            self.assertGreater(cg["vega"], 0)
            self.assertGreater(cg["rho"], 0)
            self.assertLess(pg["rho"], 0)
            self.assertAlmostEqual(cg["delta"]-pg["delta"], 1, places=10)
            self.assertAlmostEqual(cg["gamma"], pg["gamma"], places=10)
            self.assertAlmostEqual(cg["vega"], pg["vega"], places=10)
            self.assertAlmostEqual(cg["theta"]-pg["theta"], -.05*discount/365, places=10)
            self.assertAlmostEqual(cg["rho"]-pg["rho"], years*discount/100, places=8)
        for s in report["series"]:
            self.assertIsNone(s["points"][-1]["model_greeks"])
            self.assertEqual(s["points"][-1]["model_greeks_state"], "spot_unavailable")
        self.assertTrue(all(x["known"]==2 and x["unavailable"]==1
                            for x in evidence["contracts"]))

    def test_expiry_and_optional_overlay_size_limit(self):
        expired = historical_research(bundle(DAY, BASE+374), ASSUMPTIONS)
        for s in expired["series"]:
            self.assertIsNone(s["points"][0]["model_greeks"])
            self.assertEqual(s["points"][0]["model_greeks_state"], "expiry_unavailable")
        full = historical_research(bundle(), ASSUMPTIONS)
        budget = len(canonical(full)[0].encode("utf-8"))-100
        with patch("gb_backend.ai.derivative_research.MAX_HISTORICAL_REPORT_BYTES", budget):
            limited = historical_research(bundle(), ASSUMPTIONS)
        self.assertEqual(limited["greeks_evidence"]["state"], "unavailable_size_limit")
        self.assertEqual([len(s["points"]) for s in limited["series"]], [3, 3])
        self.assertTrue(all("model_greeks" not in p for s in limited["series"] for p in s["points"]))
        self.assertTrue(all(x["known"]==0 and x["unavailable"]==3
                            for x in limited["greeks_evidence"]["contracts"]))
        self.assertLessEqual(len(canonical(limited)[0].encode("utf-8")), budget)
        with patch("gb_backend.ai.derivative_research.MAX_HISTORICAL_REPORT_BYTES", 1500):
            unavailable = historical_research(bundle(), ASSUMPTIONS)
        self.assertEqual(unavailable["state"], "unavailable_size_limit")
        self.assertNotIn("series", unavailable)
        self.assertEqual(unavailable["contract_symbols"], ["LOCAL-FIXTURE-CE","LOCAL-FIXTURE-PE"])
        self.assertFalse(unavailable["execution_eligible"])
        self.assertLessEqual(len(canonical(unavailable)[0].encode("utf-8")), 1500)

from copy import deepcopy
from decimal import Decimal
from unittest import TestCase
from gb_backend.ai.option_risk_analysis import analyze,builder
from gb_backend.ai.scan_receipts import seal_page
from gb_backend.ai.lab_analytics import model
from test_option_risk_terms import leg,draft,terms,branch


class OptionRiskAnalysisTests(TestCase):
    def setUp(self):
        self.d=draft(leg(),leg(strike="105",entry="2",side="SELL",exchange_token="124"))
        self.t=terms(self.d)
        self.t["legs"][0].update(role="primary",entry_cost="2.50",exit_cost="1")
        self.t["legs"][1].update(role="hedge",entry_cost="1.50",exit_cost="2")
        self.t["branches"]=[branch(2,name="IV skew",iv_shifts_pp=["5","-3"]),
                            branch(2,name="Past expiry",elapsed_days=31)]
        self.t["grid"].update(spot_min_pct=-10,spot_max_pct=10,spot_step_pct=10,iv_shifts_pp=[-25,0,5])

    def test_same_canonical_builder_model_and_costs(self):
        e=builder()
        r=analyze(self.d,self.t,e)
        old=model(self.d,e)
        self.assertAlmostEqual(float(r["baseline"]["gross_pnl"]),old["model_pnl"],places=3)
        self.assertEqual(r["total_assumed_cost"],"7.000000")
        self.assertAlmostEqual(float(r["baseline"]["net_pnl"]),old["model_pnl"]-7,places=3)
        self.assertAlmostEqual(sum(float(x["net_pnl"]) for x in r["baseline"]["legs"]),
                               float(r["baseline"]["net_pnl"]),places=5)
        self.assertEqual({x["role"] for x in r["role_attribution"]},{"primary","hedge"})
        self.assertTrue(all(x["observed_premium"] is None for x in r["identities"]))
        self.assertFalse(r["execution_eligible"])
        self.assertFalse(r["contract_verified"])
        self.assertEqual(r,seal_page(r))

    def test_scenario_per_leg_iv_and_unavailable_expired(self):
        r=analyze(self.d,self.t)
        good,bad=r["branches"]
        self.assertEqual(good["state"],"modeled")
        self.assertEqual(good["legs"][0]["iv_pct"],"25.000000")
        self.assertEqual(good["legs"][1]["iv_pct"],"17.000000")
        self.assertEqual(good["legs"][0]["nominal_dte"],27)
        self.assertEqual(good["spot"],"90.000000")
        self.assertEqual(bad["reason"],"past_first_nominal_expiry")
        self.assertIsNone(bad["net_pnl"])
        self.assertEqual(bad["legs"],[])

    def test_grid_unknowns_not_zero_and_baseline_cell(self):
        r=analyze(self.d,self.t)
        g=r["grid"]
        self.assertEqual(g["known_cells"],6)
        self.assertEqual(g["unknown_cells"],3)
        self.assertTrue(all(c["net_pnl"] is None and c["reason"]=="iv_outside_model_bounds" for c in g["rows"][0]["cells"]))
        mid=g["rows"][1]["cells"][1]
        self.assertEqual(mid["net_pnl"],r["baseline"]["net_pnl"])
        self.assertEqual(mid["change_from_baseline"],"0.000000")
        self.assertEqual(g["spot_shifts_pct"],[-10,0,10])
        all_values=[Decimal(c["net_pnl"]) for row in g["rows"] for c in row["cells"] if c["net_pnl"] is not None]
        self.assertEqual(Decimal(g["sampled_maximum_net_pnl"]),max(all_values))

    def test_digest_and_input_immutability(self):
        original=deepcopy(self.t)
        r=analyze(self.d,self.t)
        self.assertEqual(original,self.t)
        self.t["legs"][0]["exit_cost"]="3"
        revised=analyze(self.d,self.t)
        self.assertNotEqual(r["input_sha256"],revised["input_sha256"])
        self.assertNotEqual(r["evidence_sha256"],revised["evidence_sha256"])

    def test_invalid_scenarios_explicitly_unavailable(self):
        d=draft(leg(iv_pct="499"),rate_pct="29")
        t=terms(d)
        t["branches"]=[branch(name="Rate",rate_shift_pp="2"),branch(name="IV",iv_shifts_pp=["2"])]
        r=analyze(d,t)
        self.assertEqual([b["reason"] for b in r["branches"]],["rate_outside_model_bounds","iv_outside_model_bounds"])
        self.assertTrue(all(b["net_pnl"] is None for b in r["branches"]))

    def test_mixed_expiry_and_empty_draft(self):
        d=draft(leg(),leg(expiry="2027-01-07",side="SELL"))
        r=analyze(d)
        self.assertEqual(r["expiry"]["state"],"mixed_expiry_unavailable")
        self.assertIsNone(r["expiry"]["basket"])
        self.assertIsNotNone(r["baseline"]["net_pnl"])
        with self.assertRaises(ValueError):analyze(draft())

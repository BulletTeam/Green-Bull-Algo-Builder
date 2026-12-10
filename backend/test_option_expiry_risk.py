from decimal import Decimal
from unittest import TestCase
from gb_backend.ai.lab_analytics import validate_draft
from gb_backend.ai.option_expiry_risk import expiry_report,envelope,payoff
from test_option_risk_terms import leg,draft,terms


class ExactExpiryRiskTests(TestCase):
    def report(self,*legs,cost="0"):
        d=draft(*legs);t=terms(d)
        if t["legs"]:t["legs"][0]["entry_cost"]=cost
        return expiry_report(validate_draft(d),t)

    def test_long_call_with_explicit_cost(self):
        g=self.report(leg(),cost="10")["basket"]
        self.assertEqual(g["net_entry_cash"],"-50.000000")
        self.assertEqual(g["maximum_loss"],"60.000000")
        self.assertIsNone(g["maximum_profit"])
        self.assertTrue(g["upside_unbounded"])
        self.assertEqual(g["break_even_spots"],["106.000000"])
        self.assertEqual(g["tail_slope"],"10.000000")

    def test_short_call_unbounded_loss(self):
        g=self.report(leg(side="SELL"),cost="10")["basket"]
        self.assertEqual(g["maximum_profit"],"40.000000")
        self.assertIsNone(g["maximum_loss"])
        self.assertTrue(g["downside_loss_unbounded"])
        self.assertEqual(g["break_even_spots"],["104.000000"])

    def test_long_put_lower_bound(self):
        g=self.report(leg(option_type="PE"))["basket"]
        self.assertEqual(g["maximum_profit"],"950.000000")
        self.assertEqual(g["maximum_loss"],"50.000000")
        self.assertEqual(g["break_even_spots"],["95.000000"])
        self.assertFalse(g["upside_unbounded"])

    def test_bull_call_spread_with_round_trip_cost(self):
        g=self.report(leg(),leg(strike="110",entry="2",side="SELL"),cost="5")["basket"]
        self.assertEqual(g["maximum_profit"],"65.000000")
        self.assertEqual(g["maximum_loss"],"35.000000")
        self.assertEqual(g["break_even_spots"],["103.500000"])
        self.assertEqual(g["tail_slope"],"0.000000")

    def test_iron_condor_two_break_even_points(self):
        g=self.report(leg(option_type="PE",strike="90",entry="1"),
                      leg(option_type="PE",strike="95",entry="3",side="SELL"),
                      leg(strike="105",entry="3",side="SELL"),
                      leg(strike="110",entry="1"))["basket"]
        self.assertEqual(g["maximum_profit"],"40.000000")
        self.assertEqual(g["maximum_loss"],"10.000000")
        self.assertEqual(g["break_even_spots"],["91.000000","109.000000"])

    def test_zero_flat_intervals_and_no_fake_isolated_roots(self):
        g=self.report(leg(),leg(side="SELL"))["basket"]
        self.assertEqual(g["maximum_loss"],"0.000000")
        self.assertEqual(g["maximum_profit"],"0.000000")
        self.assertEqual(g["break_even_spots"],[])
        self.assertEqual(g["zero_intervals"],[dict(from_spot="0.000000",to_spot=None)])
        g=self.report(leg(entry="0"))["basket"]
        self.assertEqual(g["zero_intervals"],[dict(from_spot="0.000000",to_spot="100.000000")])
        self.assertEqual(g["break_even_spots"],[])

    def test_root_at_strike_and_zero_boundary(self):
        g=self.report(leg(strike="100",entry="5"),
                      leg(strike="105",entry="0",side="SELL"))["basket"]
        self.assertEqual(g["zero_intervals"],[dict(from_spot="105.000000",to_spot=None)])
        self.assertEqual(g["maximum_profit"],"0.000000")
        g=self.report(leg(option_type="PE",entry="100"))["basket"]
        self.assertEqual(g["break_even_spots"],["0.000000"])

    def test_mixed_expiry_never_a_combined_terminal_payoff(self):
        r=self.report(leg(),leg(expiry="2027-01-07",side="SELL"))
        self.assertEqual(r["state"],"mixed_expiry_unavailable")
        self.assertIsNone(r["basket"])
        self.assertEqual(len(r["expiry_groups"]),2)
        self.assertTrue(all(g["standalone_only"] for g in r["expiry_groups"]))

    def test_piecewise_slopes_match_direct_intrinsic_math(self):
        d=validate_draft(draft(leg(),leg(strike="105",side="SELL",quantity=20),
                               leg(option_type="PE",strike="95",entry="3",quantity=5)))
        cost=Decimal("5")
        g=envelope(d["legs"],cost)
        for s in g["segments"]:
            lo=Decimal(s["from_spot"])
            hi=Decimal(s["to_spot"]) if s["to_spot"] else lo+Decimal(100)
            middle=(lo+hi)/2
            self.assertEqual(payoff(d["legs"],middle,cost),
                             Decimal(s["from_pnl"])+Decimal(s["slope"])*(middle-lo))

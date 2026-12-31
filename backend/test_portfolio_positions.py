from copy import deepcopy
from decimal import Decimal
from unittest import TestCase
from gb_backend.ai.portfolio_positions import analyze
from gb_backend.ai.scan_receipts import seal_page
from test_portfolio_book import member,position,book


def result(symbol,values):
    return dict(exchange="NSE",symbol=symbol,status="stored_history" if values else "no_history",
                instrument=dict(id="fixture-"+symbol),source="stored_yahoo_daily",
                bars=[dict(day=d,close=str(v),fetched_at="2025-01-08T00:00:00+00:00") for d,v in values])


class PortfolioPositionAnalyticsTests(TestCase):
    def setUp(self):
        self.members=[member("A"),member("B")]
        self.a=result("A",[("2025-01-01",100),("2025-01-02",110),("2025-01-03",120),("2025-01-06",90)])
        self.b=result("B",[("2025-01-01",50),("2025-01-03",60),("2025-01-06",75)])
        self.book=book(position("A","2","80","Finance"),position("B","4","50"))
        self.ref=dict(exchange="NSE",symbol="C")
        self.benchmark=result("C",[("2025-01-01",100),("2025-01-03",110),("2025-01-06",105)])

    def report(self,reference=None,benchmark=None):
        return analyze(self.members,[self.a,self.b],self.book,reference,benchmark)

    def test_complete_valuation_and_unclassified(self):
        r=self.report()
        v=r["valuation"]
        self.assertEqual(v["day"],"2025-01-06")
        self.assertEqual(v["invested_value"],"480.0000")
        self.assertEqual(v["total_value"],"580.0000")
        self.assertEqual(v["cost_basis"],"360.0000")
        self.assertEqual(v["unrealized_pnl"],"120.0000")
        self.assertEqual(v["rows"][0]["value"],"180.0000")
        self.assertEqual(v["rows"][1]["invested_weight_pct"],"62.5000")
        c=r["concentration"]
        self.assertEqual(c["classified_invested_weight_pct"],"37.5000")
        self.assertEqual(c["sectors"][1]["classification"],"unclassified")
        self.assertEqual(c["member_hhi"],"0.5312")
        self.assertFalse(c["classification_verified"])
        self.assertEqual(r,seal_page(r))
        self.assertFalse(r["execution_eligible"])

    def test_history_uses_only_common_dates_and_static_quantity(self):
        r=self.report()
        p=r["performance"]
        self.assertEqual(r["common_days"],3)
        self.assertEqual([x["day"] for x in p["series"]],["2025-01-01","2025-01-03","2025-01-06"])
        self.assertEqual([x["value"] for x in p["series"]],["500.0000","580.0000","580.0000"])
        self.assertEqual(p["return_pct"],"16.0000")
        self.assertEqual(p["drawdown_pct"],"0.0000")
        self.assertEqual(p["contributions"][0]["pnl"],"-20.0000")
        self.assertEqual(p["contributions"][1]["return_contribution_pp"],"20.0000")
        self.assertEqual(sum(Decimal(x["return_contribution_pp"]) for x in p["contributions"]),Decimal(p["return_pct"]))
        self.assertIsNotNone(p["volatility_pct"])
        self.assertEqual(sum(Decimal(x["variance_contribution_pct"]) for x in p["risk_contributions"]),Decimal("100.0000"))
        self.assertEqual(p["pairs"][0]["intervals"],2)

    def test_benchmark_aligned_returns_and_tracking(self):
        r=self.report(self.ref,self.benchmark)
        b=r["benchmark"]
        self.assertEqual(b["common_days"],3)
        self.assertEqual(b["basket_return_pct"],"16.0000")
        self.assertEqual(b["benchmark_return_pct"],"5.0000")
        self.assertEqual(b["excess_return_pp"],"11.0000")
        self.assertIsNotNone(b["tracking_error_pct"])
        self.assertEqual(b["series"][-1]["difference"],"11.0000")
        missing=self.report(self.ref,result("C",[]))
        self.assertIsNone(missing["benchmark"]["basket_return_pct"])
        self.assertEqual(missing["performance"]["return_pct"],"16.0000")

    def test_custom_and_isolated_scenarios(self):
        self.book["scenarios"]=[dict(name="Split shock",shocks={"NSE:A":"-10","NSE:B":"20"},cost="5")]
        r=self.report()
        scenario=r["scenarios"]["custom"][0]
        self.assertEqual(scenario["gross_change"],"42.0000")
        self.assertEqual(scenario["net_change"],"37.0000")
        self.assertEqual(scenario["after_total"],"617.0000")
        self.assertEqual(scenario["rows"][0]["pnl"],"-18.0000")
        self.assertEqual(r["scenarios"]["isolated"][1]["net_change"],"-30.0000")
        self.assertEqual(r["scenarios"]["uniform"][0]["net_change"],"-96.0000")
        self.assertEqual(self.book["cash"],"100")

    def test_missing_cost_never_imputed(self):
        self.book["positions"][1]["entry_price"]=None
        r=self.report()
        self.assertIsNone(r["valuation"]["cost_basis"])
        self.assertIsNone(r["valuation"]["unrealized_pnl"])
        self.assertEqual(r["valuation"]["rows"][0]["cost_basis"],"160.0000")
        self.assertIsNone(r["valuation"]["rows"][1]["cost_basis"])

    def test_incomplete_position_and_missing_common_price(self):
        self.book["positions"].pop()
        r=self.report()
        self.assertEqual(r["state"],"incomplete_positions")
        self.assertIsNone(r["valuation"])
        self.assertFalse(r["coverage"][1]["position_defined"])
        self.book["positions"].append(position("B","4","50"))
        self.b["bars"]=[]
        r=self.report()
        self.assertEqual(r["state"],"missing_common_prices")
        self.assertIsNone(r["performance"])
        self.assertIsNone(r["scenarios"])

    def test_one_observation_values_but_not_risk(self):
        self.b["bars"]=self.b["bars"][-1:]
        r=self.report()
        self.assertEqual(r["valuation"]["total_value"],"580.0000")
        self.assertEqual(r["performance"]["state"],"insufficient_common_observations")
        self.assertIsNone(r["performance"]["volatility_pct"])
        self.assertEqual(r["performance"]["series"],[])

    def test_digest_changes_with_prices_assumptions_and_acquisition(self):
        original=self.report()
        self.a["bars"][0]["fetched_at"]="2025-01-09T00:00:00+00:00"
        revised=self.report()
        self.assertNotEqual(original["input_sha256"],revised["input_sha256"])
        self.assertEqual(original["performance"],revised["performance"])
        self.book["cash"]="200"
        self.assertNotEqual(revised["evidence_sha256"],self.report()["evidence_sha256"])

    def test_constant_basket_has_unknown_variance_contributions(self):
        self.a=result("A",[("2025-01-01",100),("2025-01-03",100),("2025-01-06",100)])
        self.b=result("B",[("2025-01-01",50),("2025-01-03",50),("2025-01-06",50)])
        r=self.report()
        self.assertEqual(r["performance"]["volatility_pct"],"0.0000")
        self.assertTrue(all(x["variance_contribution_pct"] is None for x in r["performance"]["risk_contributions"]))
        self.assertIsNone(r["performance"]["pairs"][0]["correlation"])

    def test_wrong_price_identity_is_never_used_for_valuation(self):
        for results in ([self.b,self.a],[dict(self.a,live=True),self.b],
                        [dict(self.a,bars=self.a["bars"]+[self.a["bars"][-1]]),self.b]):
            with self.subTest(results=results),self.assertRaises(ValueError):
                analyze(self.members,results,self.book)
        with self.assertRaises(ValueError):self.report(self.ref,self.a)
        with self.assertRaises(ValueError):self.report(None,self.benchmark)
        self.b["bars"]=[]
        with self.assertRaises(ValueError):self.report(self.ref,self.a)

    def test_missing_benchmark_does_not_invalidate_position_performance(self):
        r=self.report(self.ref,None)
        self.assertEqual(r["benchmark"]["state"],"unavailable")
        self.assertIsNone(r["benchmark"]["benchmark_return_pct"])
        self.assertEqual(r["performance"]["return_pct"],"16.0000")

    def test_observation_interval_and_active_benchmark_evidence(self):
        r=self.report(self.ref,self.benchmark)
        for coverage in (r["performance"]["interval_coverage"],r["benchmark"]["interval_coverage"]):
            self.assertEqual(coverage["observed_intervals"],2)
            self.assertEqual(coverage["elapsed_calendar_days"],5)
            self.assertEqual(coverage["shortest_calendar_days"],2)
            self.assertEqual(coverage["longest_calendar_days"],3)
            self.assertFalse(coverage["equal_duration"])
        self.assertEqual(r["benchmark"]["benchmark_drawdown_pct"],"-4.5455")
        self.assertEqual(r["benchmark"]["active_return_intervals"],dict(above=2,equal=0,below=0))
        missing=self.report(self.ref,None)["benchmark"]
        self.assertIsNone(missing["benchmark_drawdown_pct"])
        self.assertIsNone(missing["active_return_intervals"])
        self.assertIsNone(missing["interval_coverage"]["equal_duration"])

    def test_pinned_position_book_survives_working_scenario_and_attribution_edits(self):
        from gb_backend.ai.research_evidence import canonical

        self.book["scenarios"]=[dict(name="Test shock",shocks={"NSE:A":"-10"},cost="5")]
        working=self.report(self.ref,self.benchmark)
        pinned=seal_page(working)
        working["book"]["scenarios"][0]["shocks"]["NSE:A"]="90"
        working["performance"]["contributions"][0]["pnl"]="1234"
        self.book["scenarios"][0]["shocks"]["NSE:A"]="20"
        self.book["positions"][1]["entry_price"]=None
        revised=self.report(self.ref,self.benchmark)
        # Changing assumptions cannot silently replace historical prices or
        # estimated basis in a previously pinned research-only receipt.
        self.assertEqual(pinned["scenarios"]["custom"][0]["net_change"],"-23.0000")
        self.assertEqual(revised["scenarios"]["custom"][0]["net_change"],"31.0000")
        self.assertEqual(pinned["valuation"]["cost_basis"],"360.0000")
        self.assertIsNone(revised["valuation"]["cost_basis"])
        self.assertEqual(pinned["benchmark"],revised["benchmark"])
        self.assertEqual(pinned["book"]["scenarios"][0]["shocks"]["NSE:A"],"-10")
        self.assertEqual(pinned["performance"]["contributions"][0]["pnl"],"-20.0000")
        self.assertNotEqual(pinned["input_sha256"],revised["input_sha256"])
        self.assertEqual(pinned["evidence_sha256"],
                         canonical({k:v for k,v in pinned.items() if k!="evidence_sha256"})[1])
        self.assertFalse(pinned["live"])
        self.assertFalse(pinned["execution_eligible"])

    def test_unqualified_member_or_benchmark_bars_cannot_supply_prices(self):
        for receipt in (self.a,self.benchmark):
            for bad in (dict(receipt,status="no_history"),dict(receipt,status="unavailable"),
                        dict(receipt,status="unknown"),{k:v for k,v in receipt.items() if k!="status"}):
                with self.subTest(symbol=receipt["symbol"],status=bad.get("status")),self.assertRaises(ValueError):
                    analyze(self.members,[bad if receipt is self.a else self.a,self.b],self.book,
                            self.ref,bad if receipt is self.benchmark else self.benchmark)
        self.assertEqual(self.report(self.ref,self.benchmark)["valuation"]["total_value"],"580.0000")

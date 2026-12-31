from unittest import TestCase
from gb_backend.ai.portfolio_benchmark import comparison
from gb_backend.ai.scan_receipts import seal_page

def result(values,symbol="A"):
    return dict(exchange="NSE",symbol=symbol,status="stored_history" if values else "no_history",
                bars=[dict(day=d,close=str(v)) for d,v in values])

class PortfolioBenchmarkTests(TestCase):
    def test_identical_nonconstant_benchmark_shared_fit(self):
        from datetime import date,timedelta
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([((date(2025,1,1)+timedelta(days=i)).isoformat(),100+i%3)
                  for i in range(21)])
        r=comparison([m],[a],dict(exchange="NSE",symbol="A"),a)
        self.assertEqual(r["matched_return_fit"]["slope_left_on_right"],"1.0000")
        self.assertEqual(r["matched_return_fit"]["correlation"],"1.0000")
        self.assertEqual(r["matched_return_fit"]["residual_std_pp"],"0.0000")
        self.assertEqual(r["active_return_intervals"],dict(above=0,equal=20,below=0))

    def test_common_dates_fixed_weights_and_missing_benchmark(self):
        members=[dict(exchange="NSE",symbol="A",weight="1"),dict(exchange="NSE",symbol="B",weight="3")]
        ref=dict(exchange="NSE",symbol="C")
        a=result([("2025-01-01",100),("2025-01-02",120),("2025-01-03",120),("2025-01-06",132)])
        b=result([("2025-01-01",100),("2025-01-03",80),("2025-01-06",80)],"B")
        c=result([("2025-01-01",100),("2025-01-03",100),("2025-01-06",105)],"C")
        r=comparison(members,[a,b],ref,c)
        self.assertEqual(r["common_days"],3)
        self.assertEqual(r["return_pct"],"-7.0000")
        self.assertEqual(r["benchmark_return_pct"],"5.0000")
        self.assertEqual(r["excess_return_pp"],"-12.0000")
        self.assertEqual(r["drawdown_pct"],"-10.0000")
        self.assertIsNotNone(r["tracking_error_per_interval_pct"])
        self.assertFalse(r["execution_eligible"])
        self.assertEqual(r,seal_page(r))
        missing=comparison(members,[a,b],ref,result([],"C"))
        self.assertEqual(missing["state"],"insufficient_common_observations")
        self.assertIsNone(missing["return_pct"])
        self.assertIsNone(missing["benchmark_return_pct"])
        self.assertEqual(missing["series"],[])
        without=comparison(members,[a,b],None,None)
        self.assertIsNotNone(without["observed_interval_volatility_pct"])
        self.assertIsNone(without["tracking_error_per_interval_pct"])

    def test_identical_benchmark_has_zero_active_risk(self):
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([("2025-01-01",100),("2025-01-02",120),("2025-01-03",110)])
        r=comparison([m],[a],dict(exchange="NSE",symbol="A"),a)
        self.assertEqual(r["excess_return_pp"],"0.0000")
        self.assertEqual(r["tracking_error_per_interval_pct"],"0.0000")

    def test_missing_benchmark_distinct_from_available_portfolio(self):
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([("2025-01-01",100),("2025-01-02",110)])
        ref=dict(exchange="NSE",symbol="C")
        r=comparison([m],[a],ref,None)
        self.assertEqual(r["return_pct"],"10.0000")
        self.assertEqual(r["benchmark_state"],"unavailable")
        self.assertIsNone(r["benchmark_return_pct"])
        self.assertEqual(r["coverage"][-1]["status"],"unavailable")
        self.assertEqual(comparison([m],[a],None,None)["benchmark_state"],"not_selected")

    def test_wrong_evidence_identity_and_invalid_chronology(self):
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([("2025-01-01",100),("2025-01-02",110)])
        ref=dict(exchange="NSE",symbol="C")
        for evidence in (dict(a,symbol="B"),dict(a,bars=a["bars"][::-1]),
                         dict(a,bars=a["bars"]+[a["bars"][-1]]),dict(a,live=True)):
            with self.subTest(evidence=evidence),self.assertRaises(ValueError):
                comparison([m],[evidence],None,None)
        with self.assertRaises(ValueError):comparison([m],[a],ref,a)
        with self.assertRaises(ValueError):comparison([m],[a],None,a)

    def test_aligned_benchmark_drawdown_and_active_intervals(self):
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([("2025-01-01",100),("2025-01-02",110),("2025-01-03",99),("2025-01-06",99)])
        b=result([("2025-01-01",100),("2025-01-02",100),("2025-01-03",80),("2025-01-06",80)],"B")
        ref=dict(exchange="NSE",symbol="B")
        r=comparison([m],[a],ref,b)
        self.assertEqual(r["benchmark_max_drawdown_pct"],"-20.0000")
        self.assertEqual(r["active_return_intervals"],dict(above=2,equal=1,below=0))
        self.assertEqual(r["mean_active_return_pp"],"6.6667")
        missing=comparison([m],[a],ref,None)
        self.assertIsNone(missing["active_return_intervals"])
        self.assertIsNone(missing["benchmark_max_drawdown_pct"])

    def test_interval_coverage_uses_only_shared_dates(self):
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([("2025-01-01",100),("2025-01-02",110),("2025-01-03",120),("2025-01-06",130)])
        b=result([("2025-01-01",100),("2025-01-03",110),("2025-01-06",120)],"B")
        ref=dict(exchange="NSE",symbol="B")
        r=comparison([m],[a],ref,b)
        coverage=r["interval_coverage"]
        self.assertEqual(coverage["observed_intervals"],2)
        self.assertEqual(coverage["elapsed_calendar_days"],5)
        self.assertEqual(coverage["shortest_calendar_days"],2)
        self.assertEqual(coverage["longest_calendar_days"],3)
        self.assertFalse(coverage["equal_duration"])
        missing=comparison([m],[a],ref,result([],"B"))["interval_coverage"]
        self.assertIsNone(missing["elapsed_calendar_days"])
        self.assertIsNone(missing["equal_duration"])
        self.assertEqual(missing["observed_intervals"],0)

    def test_pinned_benchmark_receipt_keeps_reference_and_aligned_observations(self):
        from gb_backend.ai.research_evidence import canonical

        member=dict(exchange="NSE",symbol="A",weight="1")
        reference=dict(exchange="NSE",symbol="C")
        a=result([("2025-01-01",100),("2025-01-03",120),("2025-01-06",150)])
        c=result([("2025-01-01",100),("2025-01-02",110),("2025-01-06",125)],"C")
        snapshot=seal_page(comparison([member],[a],reference,c))
        self.assertEqual([x["day"] for x in snapshot["series"]],["2025-01-01","2025-01-06"])
        self.assertEqual(snapshot["excess_return_pp"],"25.0000")
        self.assertIsNone(snapshot["tracking_error_per_interval_pct"])
        reference["symbol"]="D"
        newer=comparison([member],[a],reference,result([("2025-01-06",99)],"D"))
        self.assertEqual(newer["state"],"insufficient_common_observations")
        self.assertEqual(snapshot["reference"],dict(exchange="NSE",symbol="C"))
        self.assertNotEqual(newer["input_sha256"],snapshot["input_sha256"])
        self.assertEqual(snapshot["evidence_sha256"],
                         canonical({k:v for k,v in snapshot.items() if k!="evidence_sha256"})[1])
        self.assertFalse(snapshot["execution_eligible"])

    def test_unavailable_or_unqualified_rows_never_yield_portfolio_returns(self):
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([("2025-01-01",100),("2025-01-02",110)])
        ref=dict(exchange="NSE",symbol="B")
        b=result([("2025-01-01",100),("2025-01-02",105)],"B")
        for receipt in (a,b):
            for status in ("no_history","unavailable","provider_unavailable","unknown",None,False):
                bad=dict(receipt,status=status)
                with self.subTest(symbol=receipt["symbol"],status=status),self.assertRaises(ValueError):
                    comparison([m],[bad if receipt is a else a],ref,bad if receipt is b else b)
            absent={k:v for k,v in receipt.items() if k!="status"}
            with self.subTest(symbol=receipt["symbol"],status="missing"),self.assertRaises(ValueError):
                comparison([m],[absent if receipt is a else a],ref,absent if receipt is b else b)
        self.assertEqual(comparison([m],[a],ref,b)["excess_return_pp"],"5.0000")

    def test_internal_close_only_math_keeps_absence_but_rejects_declared_unavailable(self):
        from gb_backend.ai.lab_layout import portfolio
        m=dict(exchange="NSE",symbol="A",weight="1")
        a=result([("2025-01-01",100),("2025-01-02",110)])
        self.assertEqual(portfolio([m],[{"bars":a["bars"]}])["return_pct"],"10.0000")
        with self.assertRaises(ValueError):portfolio([m],[dict(a,status="unavailable")])

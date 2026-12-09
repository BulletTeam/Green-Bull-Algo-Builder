from unittest import TestCase
from gb_backend.ai.portfolio_benchmark import comparison
from gb_backend.ai.scan_receipts import seal_page

def result(values):
    return dict(status="stored_history" if values else "no_history",
                bars=[dict(day=d,close=str(v)) for d,v in values])

class PortfolioBenchmarkTests(TestCase):
    def test_common_dates_fixed_weights_and_missing_benchmark(self):
        members=[dict(exchange="NSE",symbol="A",weight="1"),dict(exchange="NSE",symbol="B",weight="3")]
        ref=dict(exchange="NSE",symbol="C")
        a=result([("2025-01-01",100),("2025-01-02",120),("2025-01-03",120),("2025-01-06",132)])
        b=result([("2025-01-01",100),("2025-01-03",80),("2025-01-06",80)])
        c=result([("2025-01-01",100),("2025-01-03",100),("2025-01-06",105)])
        r=comparison(members,[a,b],ref,c)
        self.assertEqual(r["common_days"],3)
        self.assertEqual(r["return_pct"],"-7.0000")
        self.assertEqual(r["benchmark_return_pct"],"5.0000")
        self.assertEqual(r["excess_return_pp"],"-12.0000")
        self.assertEqual(r["drawdown_pct"],"-10.0000")
        self.assertIsNotNone(r["tracking_error_per_interval_pct"])
        self.assertFalse(r["execution_eligible"])
        self.assertEqual(r,seal_page(r))
        missing=comparison(members,[a,b],ref,result([]))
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

    def test_pinned_benchmark_receipt_keeps_reference_and_aligned_observations(self):
        from gb_backend.ai.research_evidence import canonical

        member=dict(exchange="NSE",symbol="A",weight="1")
        reference=dict(exchange="NSE",symbol="C")
        a=result([("2025-01-01",100),("2025-01-03",120),("2025-01-06",150)])
        c=result([("2025-01-01",100),("2025-01-02",110),("2025-01-06",125)])
        snapshot=seal_page(comparison([member],[a],reference,c))
        self.assertEqual([x["day"] for x in snapshot["series"]],["2025-01-01","2025-01-06"])
        self.assertEqual(snapshot["excess_return_pp"],"25.0000")
        self.assertIsNone(snapshot["tracking_error_per_interval_pct"])
        reference["symbol"]="D"
        newer=comparison([member],[a],reference,result([("2025-01-06",99)]))
        self.assertEqual(newer["state"],"insufficient_common_observations")
        self.assertEqual(snapshot["reference"],dict(exchange="NSE",symbol="C"))
        self.assertNotEqual(newer["input_sha256"],snapshot["input_sha256"])
        self.assertEqual(snapshot["evidence_sha256"],
                         canonical({k:v for k,v in snapshot.items() if k!="evidence_sha256"})[1])
        self.assertFalse(snapshot["execution_eligible"])

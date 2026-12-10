import tempfile
import unittest
from pathlib import Path

from kotak_portfolio_report import render, save, portfolio_totals, reported_amount

def fixture():
    return {"provider":"kotak","live_orders_enabled":False,"complete":False,
            "observed_at":"2026-12-02T13:00:00+00:00","reports":{
              "holdings":{"ok":True,"data":[{"symbol":"<script>alert(1)</script>","segment":"nse_cm","quantity":2,"average_price":"10","market_value":"24.5"}]},
              "limits":{"ok":True,"data":{"Net":"100"}},
              "orders":{"ok":False,"error":"broker_report_unavailable"},
              "positions":{"ok":True,"data":[]}}}

class ReportTests(unittest.TestCase):
    def test_escaped_partial_and_empty_reports(self):
        html=render(fixture())
        self.assertIn("&lt;script&gt;",html)
        self.assertNotIn("<script>",html)
        self.assertIn("₹24.5",html)
        self.assertIn("No records returned.",html)
        self.assertIn("Unavailable · broker_report_unavailable",html)
        self.assertIn("Unavailable · not requested",html)
        self.assertIn("No live orders",html)
        self.assertIn("default-src 'none'",html)
    def test_private_exclusive_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"report.html"
            save(fixture(),p)
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            before=p.read_bytes()
            with self.assertRaises(FileExistsError):save(fixture(),p)
            self.assertEqual(p.read_bytes(),before)
            link=Path(tmp)/"link.html"
            link.symlink_to(p)
            with self.assertRaises(FileExistsError):save(fixture(),link)
            self.assertEqual(p.read_bytes(),before)
    def test_reject_public_directory_and_live_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            p.chmod(0o755)
            with self.assertRaises(PermissionError):save(fixture(),p/"report.html")
            self.assertFalse((p/"report.html").exists())
        with self.assertRaises(ValueError):render({**fixture(),"live_orders_enabled":True})

    def test_totals_require_complete_unique_rows(self):
        data={"ok":True,"data":[{"isin":"A","quantity":3,"average_price":"10.123456789"},
                                {"isin":"B","quantity":2,"average_price":"0.01"}]}
        r=reported_amount(data,("quantity","average_price"),("isin",),nonnegative=True)
        self.assertEqual(r,{"state":"reported","value":"30.390370367","rows":2})
        for bad in ({**data,"truncated":True},{**data,"complete":False},{**data,"count":3},
                    {"ok":False},{"ok":True,"data":[data["data"][0]]*2},
                    {"ok":True,"data":[{"isin":"A","quantity":3}]},
                    {"ok":True,"data":[{"isin":"A","quantity":3,"average_price":"0E-100000"}]}):
            self.assertIsNone(reported_amount(bad,("quantity","average_price"),("isin",),nonnegative=True)["value"])
        self.assertEqual(reported_amount({"ok":True,"data":[]},("market_value",),("symbol",))["value"],"0")
        self.assertIsNone(reported_amount({"applicable":False},("realised_pnl",),("symbol",))["value"])

    def test_groww_segment_pnl_never_implies_account_total(self):
        r={"provider":"groww","account_ucc_matched":True,"reports":{
            "holdings":{"ok":True,"data":[{"isin":"A","quantity":2,"average_price":"100.01"}]},
            "positions_cash":{"ok":True,"data":[{"symbol":"A","exchange":"NSE","product":"CNC","realised_pnl":"-1.01"},
                                              {"symbol":"B","exchange":"NSE","product":"CNC","realised_pnl":"0.02"}]},
            "positions_fno":{"ok":False,"applicable":False}}}
        totals=portfolio_totals(r)
        self.assertEqual(totals["holding_cost"]["value"],"200.02")
        self.assertEqual(totals["realised_cash"]["value"],"-0.99")
        self.assertEqual(totals["realised_fno"]["state"],"not_applicable")
        self.assertIsNone(totals["account_total_pnl"])
        self.assertNotIn("holding_cost",portfolio_totals({**r,"account_ucc_matched":False}))


    def test_dhan_totals_preserve_account_and_completeness(self):
        report={"source":"dhan_account_observation","account_ucc_matched":True,"reports":{
            "holdings":{"state":"observed","complete":True,"data":[
                {"isin":"A","exchange":"NSE","security_id":"1","quantity":2,"average_price":"12.50"}]},
            "orders":{"state":"unavailable","complete":False,"data":None}}}
        out=portfolio_totals(report)
        self.assertEqual(out["holding_cost"]["value"],"25.00")
        self.assertEqual(out["coverage"],{"holdings":"reported","orders":"unavailable"})
        self.assertIsNone(out["account_total_pnl"])
        self.assertFalse(out["execution_eligible"])
        report["reports"]["holdings"]["complete"]=False
        self.assertIsNone(portfolio_totals(report)["holding_cost"]["value"])
        report["account_ucc_matched"]=False
        self.assertNotIn("holding_cost",portfolio_totals(report))


    def test_partial_source_coverage_is_not_complete_valuation(self):
        report=fixture()
        report["reports"]["holdings"]["truncated"]=True
        report["reports"]["holdings"]["count"]=2
        totals=portfolio_totals(report)
        self.assertEqual(totals["coverage"]["holdings"],"partial")
        self.assertEqual(totals["coverage"]["orders"],"unavailable")
        self.assertEqual(totals["coverage"]["positions"],"reported")
        self.assertEqual(totals["holding_market_value"]["state"],"incomplete")
        self.assertIsNone(totals["holding_market_value"]["value"])
        self.assertFalse(totals["account_identity_verified"])
        self.assertFalse(totals["execution_eligible"])
        self.assertIsNone(totals["account_total_pnl"])
        self.assertIn("Reported market value sum: Unavailable",render(report))

    def test_reported_zero_not_same_as_missing_and_reserved_source(self):
        report=fixture()
        report["reports"]["holdings"]["data"]=[]
        self.assertEqual(portfolio_totals(report)["holding_market_value"]["value"],"0")
        report["reports"]["holdings"]={"ok":False}
        self.assertIsNone(portfolio_totals(report)["holding_market_value"]["value"])
        report["provider"]="reserved"
        result=portfolio_totals(report)
        self.assertNotIn("holding_market_value",result)
        self.assertIsNone(result["account_total_pnl"])

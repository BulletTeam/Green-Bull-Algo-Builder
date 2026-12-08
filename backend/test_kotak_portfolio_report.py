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

    def test_incomplete_empty_reports_not_mistaken_for_zero(self):
        for changes in (dict(complete=False),dict(truncated=True),dict(count=True),
                        dict(count=0.0),dict(complete=1),dict(truncated="false")):
            item=dict(ok=True,data=[],**changes)
            self.assertEqual(reported_amount(item,("market_value",),("symbol",))["state"],"incomplete")
        r=fixture()
        r["reports"]["positions"]=dict(ok=True,data=[],truncated=True)
        html=render(r)
        self.assertIn("Incomplete report — totals and empty-book status unavailable.",html)
        self.assertNotIn("No records returned.",html)
        self.assertFalse(portfolio_totals(r)["execution_eligible"])

    def test_invalid_aggregation_fields_do_not_report_a_value(self):
        for fields,identity in (((),("symbol",)),(("market_value",),()),(("market_value","market_value"),("symbol",))):
            with self.assertRaises(ValueError):
                reported_amount(dict(ok=True,data=[]),fields,identity)

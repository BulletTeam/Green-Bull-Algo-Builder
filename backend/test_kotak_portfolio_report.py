import tempfile
import unittest
from pathlib import Path

from kotak_portfolio_report import render, save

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

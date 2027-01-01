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
            "holdings":{"ok":True,"complete":True,"data":[{"isin":"A","quantity":2,"average_price":"100.01"}]},
            "positions_cash":{"ok":True,"complete":True,"data":[{"symbol":"A","exchange":"NSE","product":"CNC","realised_pnl":"-1.01"},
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

    def test_kotak_complete_metadata_is_optional_but_never_coerced(self):
        from copy import deepcopy
        good=fixture()
        row=good["reports"]["holdings"]
        self.assertEqual(portfolio_totals(good)["holding_market_value"]["value"],"24.5")
        for patch in ({"complete":None},{"complete":0},{"complete":"true"},{"truncated":None},
                      {"truncated":"false"},{"truncated":0},{"count":True},{"count":1.0},
                      {"count":"1"},{"count":-1},{"applicable":None},{"applicable":False}):
            with self.subTest(patch=patch):
                case=deepcopy(good);case["reports"]["holdings"].update(patch)
                out=portfolio_totals(case)
                self.assertIsNone(out["holding_market_value"]["value"])
                self.assertNotEqual(out["coverage"]["holdings"],"reported")
                self.assertFalse(out["execution_eligible"])
        for patch in ({"complete":False},{"truncated":True},{"count":2}):
            case=deepcopy(good);case["reports"]["holdings"].update(patch)
            out=portfolio_totals(case)
            self.assertEqual(out["coverage"]["holdings"],"partial")
            self.assertEqual(out["holding_market_value"]["state"],"incomplete")
        row.update(complete=True,truncated=False,count=1,applicable=True)
        self.assertEqual(portfolio_totals(good)["holding_market_value"]["value"],"24.5")
        good["reports"]["holdings"]["data"]=[{}]
        out=portfolio_totals(good)
        self.assertEqual(out["coverage"]["holdings"],"unavailable")
        self.assertEqual(out["holding_market_value"]["state"],"missing_or_invalid_evidence")

    def test_groww_and_dhan_require_their_existing_complete_book_proof(self):
        from copy import deepcopy
        groww={"provider":"groww","source":"groww_account_observation","account_ucc_matched":True,
               "reports":{"holdings":{"ok":True,"complete":True,"data":[
                   {"isin":"ONE","quantity":3,"average_price":"5.25"}]},
                   "margin":{"ok":True,"complete":True,"data":{"net":"101"}},
                   "positions_fno":{"ok":False,"applicable":False}}}
        dhan={"source":"dhan_account_observation","account_ucc_matched":True,
              "reports":{"holdings":{"state":"observed","complete":True,"data":[
                  {"isin":"ONE","exchange":"NSE","security_id":"1","quantity":3,"average_price":"5.25"}]},
                  "limits":{"state":"observed","complete":True,"data":{"available_balance":"101"}}}}
        for provider in (groww,dhan):
            self.assertEqual(portfolio_totals(provider)["holding_cost"]["value"],"15.75")
            for patch in ({"complete":None},{"complete":0},{"complete":False},
                          {"truncated":"false"},{"count":True},{"data":None},{"data":{}}):
                case=deepcopy(provider);case["reports"]["holdings"].update(patch)
                out=portfolio_totals(case)
                self.assertIsNone(out["holding_cost"]["value"])
                self.assertNotEqual(out["coverage"]["holdings"],"reported")
            case=deepcopy(provider);del case["reports"]["holdings"]["complete"]
            self.assertIsNone(portfolio_totals(case)["holding_cost"]["value"])
            self.assertEqual(portfolio_totals(case)["coverage"]["holdings"],"unavailable")
        for malformed in (None,[],{"state":"observed","complete":True,"data":None}):
            case=deepcopy(dhan);case["reports"]["holdings"]=malformed
            out=portfolio_totals(case)
            self.assertIsNone(out["holding_cost"]["value"])
            self.assertEqual(out["coverage"]["holdings"],"unavailable")
        self.assertEqual(portfolio_totals(groww)["coverage"]["margin"],"reported")
        self.assertEqual(portfolio_totals(dhan)["coverage"]["limits"],"reported")
        case=deepcopy(groww);case["reports"]["margin"]["data"]=[]
        self.assertEqual(portfolio_totals(case)["coverage"]["margin"],"unavailable")

    def test_account_identity_proof_never_transfers_across_provider_flags(self):
        for report in ({"provider":"kotak","account_ucc_matched":True},
                       {"provider":"groww","account_independently_verified":True},
                       {"source":"dhan_account_observation","account_independently_verified":True},
                       {"provider":"groww","source":"dhan_account_observation","account_ucc_matched":True},
                       {"provider":"unknown","account_ucc_matched":True},
                       {"provider":"kotak","account_independently_verified":1}):
            self.assertFalse(portfolio_totals(report)["account_identity_verified"])
        for report in ({"provider":"kotak","account_independently_verified":True},
                       {"provider":"groww","account_ucc_matched":True},
                       {"source":"dhan_account_observation","account_ucc_matched":True}):
            self.assertTrue(portfolio_totals(report)["account_identity_verified"])
            self.assertIsNone(portfolio_totals(report)["account_total_pnl"])

    def test_whole_groww_total_before_transport_slice_and_partial_after_slice(self):
        report={"provider":"groww","account_ucc_matched":True,"reports":{
            "holdings":{"ok":True,"complete":True,"data":[
                {"isin":"ROW"+str(i),"quantity":2,"average_price":"1.25"} for i in range(201)]}}}
        full=portfolio_totals(report)
        self.assertEqual(full["holding_cost"],{"state":"reported","value":"502.50","rows":201})
        self.assertEqual(full["coverage"]["holdings"],"reported")
        item=report["reports"]["holdings"]
        item.update(count=201,truncated=True,data=item["data"][:200])
        clipped=portfolio_totals(report)
        self.assertEqual(clipped["coverage"]["holdings"],"partial")
        self.assertIsNone(clipped["holding_cost"]["value"])
        self.assertEqual(full["holding_cost"]["rows"],201)

    def test_partial_empty_render_never_claims_empty_book_or_full_fetch(self):
        report=fixture()
        report["complete"]=True
        report["reports"]["holdings"].update(data=[],count=5,truncated=True)
        html=render(report)
        holding=html.split("<h2>Holdings</h2>",1)[1].split("</section>",1)[0]
        self.assertIn("Empty display is not evidence of an empty book",holding)
        self.assertNotIn("No records returned",holding)
        self.assertNotIn("All five reports received",html)
        self.assertIn("Account identity not independently verified",html)
        report["account_independently_verified"]=True
        self.assertIn("Account identity independently verified at broker session; not complete reconciliation",render(report))

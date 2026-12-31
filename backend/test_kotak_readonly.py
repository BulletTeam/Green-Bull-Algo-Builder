import json
import unittest
from unittest.mock import Mock
import kotak_readonly as k

class Response:
    status_code=200
    def __init__(self,data,code=200):
        self.raw=json.dumps(data).encode();self.status_code=code
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def iter_content(self,size):yield self.raw

def login(kind,**kwargs):
    return Response({"data":{"status":"success","kType":kind,"token":"fixture-token","sid":"fixture-sid",**kwargs}})

class Tests(unittest.TestCase):
    def setUp(self):self.s=Mock()
    def auth(self):
        return k.authenticate(self.s,"consumer-fixture","+919000000000","TEST","123456","654321")
    def test_account_proof_requires_exact_ucc_from_trade_response(self):
        expected="AB1234"
        base="https://cis.kotaksecurities.com"
        for reported,matched in ((expected,True),("AB****",False),("XXX123",False),
                                 ("XXXXX",False),(None,False),(1234,False)):
            with self.subTest(reported=reported):
                self.s.reset_mock()
                self.s.request.side_effect=[login("View",ucc=expected),login("Trade",baseUrl=base,ucc=reported)]
                actual,headers,verified=k.authenticate(self.s,"consumer-fixture","+919000000000",
                    expected,"123456","654321",with_account_proof=True)
                self.assertEqual((actual,verified),(base,matched))
                self.assertEqual(headers["Auth"],"fixture-token")
                self.assertNotIn(expected,str(headers))
                self.assertEqual(self.s.request.call_count,2)
    def test_explicit_wrong_broker_ucc_does_not_return_session(self):
        self.s.request.side_effect=[login("View"),login("Trade",
            baseUrl="https://cis.kotaksecurities.com",ucc="OTHER123")]
        with self.assertRaisesRegex(k.NeoError,"^kotak_account_identity_mismatch$"):
            self.auth()
        self.assertEqual(self.s.request.call_count,2)
    def test_login_and_reports(self):
        self.s.request.side_effect=[login("View"),login("Trade",baseUrl="https://cis.kotaksecurities.com"),
          Response({"data":[{"symbol":"TEST","exchangeSegment":"nse_cm","quantity":2,"averagePrice":10,"mktValue":24}]}),
          Response({"stat":"Ok","stCode":200,"data":[{"trdSym":"TEST-EQ","exSeg":"nse_cm","prod":"CNC","qty":"2"}]}),
          Response({"stat":"Ok","stCode":200,"data":[]}),Response({"stat":"Ok","stCode":200,"data":[]}),
          Response({"stat":"Ok","stCode":200,"Net":"100","MarginUsed":"5"})]
        base,h=self.auth();r=k.fetch_reports(self.s,base,h)
        self.assertTrue(r["complete"]);self.assertFalse(r["live_orders_enabled"])
        self.assertEqual(r["reports"]["holdings"]["data"][0]["quantity"],2)
        self.assertNotIn("fixture-token",str(r));self.assertNotIn("consumer-fixture",str(r))
        calls=self.s.request.call_args_list
        self.assertEqual([c.args[0] for c in calls],["POST","POST","GET","GET","GET","GET","POST"])
        self.assertEqual([c.args[1] for c in calls[2:]],[base+p for p in k.PATHS.values()])
        self.assertTrue(all(not c.kwargs["allow_redirects"] for c in calls))
    def test_bad_host_denied_before_fetch(self):
        for host in ("https://evil.example","https://cis.kotaksecurities.com.evil.example","http://cis.kotaksecurities.com","https://cis.kotaksecurities.com:443","https://cis.kotaksecurities.com/path"):
            self.s.request.reset_mock()
            self.s.request.side_effect=[login("View"),login("Trade",baseUrl=host)]
            with self.assertRaisesRegex(k.NeoError,"invalid_broker_host"):self.auth()
            self.assertEqual(self.s.request.call_count,2)
    def test_login_failure_no_second_step(self):
        self.s.request.side_effect=[Response({"status":"error"})]
        with self.assertRaisesRegex(k.NeoError,"login_denied"):self.auth()
        self.assertEqual(self.s.request.call_count,1)
    def test_error_not_empty_and_rate_limit_stops(self):
        self.s.request.side_effect=[Response({"stat":"Not_Ok","stCode":5203}),Response({},429)]
        r=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
        self.assertFalse(r["complete"]);self.assertFalse(r["reports"]["holdings"]["ok"])
        self.assertEqual(r["reports"]["positions"]["error"],"rate_limited")
        self.assertEqual(self.s.request.call_count,2)
    def test_numbers_and_duplicate_orders(self):
        for x in (True,"NaN","Infinity","-1","1.2"):
            with self.assertRaises(k.NeoError):k.number(x,True,True)
        order={"nOrdNo":"one","trdSym":"TEST","qty":1,"ordSt":"open"}
        with self.assertRaisesRegex(k.NeoError,"duplicate_order_id"):
            k.normalize({"stat":"Ok","stCode":200,"data":[order,order]},"orders")
    def test_transport_redacted(self):
        self.s.request.side_effect=RuntimeError("private-fixture")
        with self.assertRaisesRegex(k.NeoError,"transport_or_response_failure") as e:self.auth()
        self.assertNotIn("private-fixture",str(e.exception))

    def test_input_normalization(self):
        for mobile in ("9000000000","919000000000","+91 90000-00000"):
            self.s.request.reset_mock()
            self.s.request.side_effect=[login("View"),login("Trade",baseUrl="https://cis.kotaksecurities.com")]
            k.authenticate(self.s," consumer-fixture ",mobile," TEST "," 012345 "," 065432 ")
            self.assertEqual(self.s.request.call_args_list[0].kwargs["json"],
                             {"mobileNumber":"+919000000000","ucc":"TEST","totp":"012345"})
            self.assertEqual(self.s.request.call_args_list[1].kwargs["json"],{"mpin":"065432"})
    def test_field_errors_without_network_or_secret_disclosure(self):
        values=["consumer-fixture","+919000000000","TEST","123456","654321"]
        for index,value,error in ((0,"Bearer secret-fixture","invalid_api_token_format"),
                                  (1,"wrong-mobile","invalid_mobile_format"),
                                  (1,"+91900000000","invalid_mobile_format"),
                                  (2,"","invalid_ucc_format"),
                                  (3,"1234","invalid_totp_format"),
                                  (4,"1234","invalid_mpin_format")):
            args=values[:];args[index]=value
            with self.assertRaisesRegex(k.NeoError,"^"+error+"$"):
                k.authenticate(self.s,*args)
            self.s.request.assert_not_called()

    def test_documented_empty_books_and_other_errors(self):
        empty={"stat":"Not_Ok","stCode":5203,"errMsg":"No Data","desc":"data not found"}
        for kind in ("orders","positions","trades"):
            self.assertEqual(k.normalize(empty,kind),[])
            for bad in ({**empty,"stCode":5204},{**empty,"data":[{"private":"row"}]},
                        {**empty,"error":[{"message":"error"}]}):
                with self.assertRaises(k.NeoError):k.normalize(bad,kind)
        for kind in ("holdings","limits"):
            with self.assertRaises(k.NeoError):k.normalize(empty,kind)
        self.s.request.side_effect=[Response({"data":[]}),Response(empty),Response(empty),Response(empty),
                                     Response({"stat":"Ok","stCode":200,"Net":"100"})]
        report=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
        self.assertTrue(report["complete"])
        self.assertEqual(report["reports"]["positions"],
                         {"ok":True,"data":[],"state":"no_data","broker_code":5203})
    def test_safe_broker_code_and_session_failure(self):
        self.s.request.side_effect=[Response({"data":[]}),
                                     Response({"stat":"Not_Ok","stCode":1003,"emsg":"private-message"})]
        report=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
        self.assertEqual(report["reports"]["positions"],
                         {"ok":False,"error":"authentication_denied","broker_code":1003})
        self.assertNotIn("private-message",str(report))
        self.assertEqual(self.s.request.call_count,2)
    def test_lowercase_success_status(self):
        self.assertEqual(k.normalize({"stat":"ok","stCode":200,"data":[]},"trades"),[])


    def test_invalid_numeric_scope_and_order_overfill(self):
        for value in ("0E-100000","1E-100000","0E+100000"):
            with self.assertRaises(k.NeoError):k.number(value)
        order={"nOrdNo":"one","trdSym":"TEST","qty":1,"fldQty":2,"ordSt":"open"}
        with self.assertRaisesRegex(k.NeoError,"invalid_order_fill_quantity"):
            k.normalize({"stat":"Ok","stCode":200,"data":[order]},"orders")
        with self.assertRaises(k.NeoError):k.normalize(None,"positions")
        pos={"trdSym":"TEST","exSeg":"nse_cm","prod":"CNC","qty":2}
        with self.assertRaisesRegex(k.NeoError,"duplicate_report_scope"):
            k.normalize({"stat":"Ok","stCode":200,"data":[pos,pos]},"positions")

    def test_transport_failure_stops_remaining_books_and_exposes_coverage(self):
        self.s.request.side_effect=[Response({"data":[]}),RuntimeError("private-fixture")]
        report=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
        self.assertEqual(self.s.request.call_count,2)
        self.assertEqual(report["coverage"]["holdings"],"reported")
        self.assertEqual(report["coverage"]["positions"],"unavailable")
        self.assertEqual(report["coverage"]["orders"],"not_fetched")
        self.assertFalse(report["execution_eligible"])
        self.assertNotIn("private-fixture",str(report))


    def test_normalized_books_preserve_scope_and_failure_not_empty(self):
        from kotak_portfolio_report import portfolio_totals
        holding={"symbol":"TEST","exchangeSegment":"nse_cm","quantity":2,"averagePrice":10,"mktValue":24}
        self.s.request.side_effect=[Response({"data":[holding]}),
            Response({"stat":"Ok","stCode":200,"data":[]}),Response({},401)]
        report=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
        self.assertEqual(self.s.request.call_count,3)
        self.assertFalse(report["complete"])
        self.assertEqual(report["coverage"]["positions"],"reported")
        self.assertEqual(report["coverage"]["orders"],"unavailable")
        self.assertEqual(report["coverage"]["trades"],"not_fetched")
        self.assertFalse(report["execution_eligible"])
        report["provider"]="kotak"
        totals=portfolio_totals(report)
        self.assertEqual(totals["holding_market_value"]["value"],"24")
        self.assertFalse(totals["account_identity_verified"])
        self.assertIsNone(totals["account_total_pnl"])

    def test_readonly_report_reconciliation_rejects_missing_order_and_derivative_scope(self):
        # End-to-end existing report pack with mock HTTP only. Every book
        # fetched, but no complete reconciliation or order permit follows.
        order={"nOrdNo":"one","trdSym":"PRIVATE-EQ","qty":3,"fldQty":3,"ordSt":"complete"}
        fill={"nOrdNo":"one","trdSym":"PRIVATE-EQ","qty":3,"fldQty":3,"flId":"fill1","exSeg":"nse_cm","prod":"CNC","trnsTp":"B"}
        position={"trdSym":"PRIVATE-EQ","exSeg":"nse_cm","prod":"CNC","qty":3,"flBuyQty":3,"flSellQty":0}
        derivative_order={"nOrdNo":"two","trdSym":"PRIVATE-FO","qty":2,"fldQty":2,"ordSt":"complete","exSeg":"nse_fo","prod":"NRML","trnsTp":"B"}
        derivative_fill={"nOrdNo":"two","trdSym":"PRIVATE-FO","qty":2,"fldQty":2,"flId":"fill2","exSeg":"nse_fo","prod":"NRML","trnsTp":"B"}
        def book(rows):return Response({"stat":"Ok","stCode":200,"data":rows})
        self.s.request.side_effect=[Response({"data":[]}),book([position]),
            book([order,derivative_order]),book([fill,derivative_fill]),Response({"stat":"Ok","stCode":200,"Net":"100"})]
        report=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
        r=report["reconciliation"]
        self.assertTrue(report["complete"])
        self.assertEqual(r["state"],"review_required")
        self.assertEqual(r["issue_counts"]["order_scope_missing"],1)
        self.assertEqual(r["issue_counts"]["noncash_order_not_reconciled"],1)
        self.assertEqual(r["issue_counts"]["noncash_fill_not_reconciled"],1)
        self.assertFalse(r["execution_eligible"] or r["live_orders_enabled"] or r["full_reconciliation"])
        self.assertNotIn("PRIVATE-EQ",str(r));self.assertNotIn("PRIVATE-FO",str(r))
        self.assertEqual([c.args[0] for c in self.s.request.call_args_list],["GET","GET","GET","GET","POST"])

    def test_readonly_report_abstains_from_disputed_cross_scope_comparison(self):
        def book(rows):return Response({"stat":"Ok","stCode":200,"data":rows})
        order={"nOrdNo":"private-one","trdSym":"PRIVATE-EQ","qty":3,"fldQty":3,
               "ordSt":"complete","exSeg":"nse_cm","prod":"CNC","trnsTp":"B"}
        fill={"nOrdNo":"private-one","trdSym":"OTHER-EQ","qty":3,"fldQty":1,
              "flId":"private-fill","exSeg":"nse_cm","prod":"CNC","trnsTp":"B"}
        pos={"trdSym":"PRIVATE-EQ","exSeg":"nse_cm","prod":"CNC","qty":3,
             "flBuyQty":3,"flSellQty":0}
        for symbol,disputed in (("OTHER-EQ",True),("PRIVATE-EQ",False)):
            self.s.reset_mock()
            self.s.request.side_effect=[Response({"data":[]}),book([pos]),book([order]),
                book([{**fill,"trdSym":symbol}]),Response({"stat":"Ok","stCode":200,"Net":"100"})]
            report=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
            r=report["reconciliation"]
            self.assertTrue(report["complete"])
            self.assertEqual(r["state"],"review_required")
            self.assertEqual(r["order_total_comparisons"],0 if disputed else 1)
            self.assertEqual(r["order_total_comparisons_abstained"],1 if disputed else 0)
            self.assertEqual(r["cash_positions_checked"],0 if disputed else 1)
            self.assertEqual(r["issue_counts"],{"order_trade_identity_mismatch":1} if disputed else
                {"cash_position_trade_difference":1,"order_trade_quantity_difference":1})
            self.assertEqual(r["cash_comparison_scope"],"unavailable_disputed_lineage" if disputed else
                "qualified_cash_day_positions_only")
            self.assertFalse(r["execution_eligible"] or r["live_orders_enabled"] or r["full_reconciliation"])
            self.assertNotIn("PRIVATE-EQ",str(r));self.assertNotIn("private-one",str(r))
            self.assertEqual([c.args[0] for c in self.s.request.call_args_list],["GET","GET","GET","GET","POST"])

    def test_actual_normalized_report_pack_whole_holdings_before_display_slice(self):
        from kotak_portfolio_report import portfolio_totals
        rows=[dict(symbol="FIXTURE"+str(i),exchangeSegment="nse_cm",quantity=2,averagePrice="1.25",
                   mktValue="2.50") for i in range(201)]
        empty={"stat":"Ok","stCode":200,"data":[]}
        self.s.request.side_effect=[Response({"data":rows}),Response(empty),Response(empty),Response(empty),
                                    Response({"stat":"Ok","stCode":200,"Net":"100"})]
        report=k.fetch_reports(self.s,"https://cis.kotaksecurities.com",{})
        self.assertTrue(report["complete"])
        self.assertNotIn("complete",report["reports"]["holdings"])
        full=portfolio_totals(report)
        self.assertEqual(full["holding_market_value"],{"state":"reported","value":"502.50","rows":201})
        self.assertEqual(full["coverage"]["holdings"],"reported")
        self.assertFalse(full["account_identity_verified"] or full["execution_eligible"])
        self.assertEqual(self.s.request.call_count,5)
        item=report["reports"]["holdings"]
        item.update(count=201,truncated=True,data=item["data"][:200])
        clipped=portfolio_totals(report)
        self.assertEqual(clipped["coverage"]["holdings"],"partial")
        self.assertIsNone(clipped["holding_market_value"]["value"])
        self.assertEqual(full["holding_market_value"]["value"],"502.50")

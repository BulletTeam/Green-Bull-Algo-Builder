import datetime as dt
import json
import unittest
from unittest.mock import Mock
from kotak_quotes import normalize,fetch_index_quotes,attach_quotes,INDICES
from kotak_readonly import NeoError

NOW=dt.datetime(2026,12,2,10,0,tzinfo=dt.timezone.utc)
STAMP=int(NOW.timestamp())
def row(index=0,**extra):
    ex,sym=INDICES[index]
    return dict(exchange=ex,exchange_token=sym,ltp="100.25",lstup_time=str(STAMP-5),**{})|extra

class Response:
    status_code=200
    def __init__(self,body):self.body=body
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def iter_content(self,size):yield json.dumps(self.body).encode()

class Tests(unittest.TestCase):
    def test_freshness_is_not_execution_readiness(self):
        result=normalize([row(),row(1,lstup_time=str(STAMP-61)),row(2,lstup_time="1900-01-01")],NOW)
        self.assertTrue(result["complete"])
        self.assertFalse(result["live"])
        self.assertFalse(result["execution_eligible"])
        self.assertEqual([x["freshness"] for x in result["items"]],["recent_at_fetch","stale_at_fetch","unknown"])
        self.assertEqual(result["items"][0]["age_seconds_at_fetch"],5)
        self.assertEqual(normalize([row(lstup_time=str(STAMP+1))],NOW)["items"][0]["freshness"],"unknown")
    def test_missing_duplicate_identity_and_price(self):
        self.assertEqual(normalize([row()],NOW)["missing"],["Nifty Bank","SENSEX"])
        for rows in ([row(),row()],[row(exchange_token="different")],[row(ltp="0")],[row(ltp="NaN")]):
            with self.assertRaises(NeoError):normalize(rows,NOW)
    def test_read_only_fixed_endpoint_and_redaction(self):
        session=Mock()
        session.request.return_value=Response([row()])
        result=fetch_index_quotes(session,"https://cis.kotaksecurities.com","private-fixture",lambda:NOW)
        call=session.request.call_args
        self.assertEqual(call.args[0],"GET")
        self.assertEqual(call.args[1],"https://cis.kotaksecurities.com/script-details/1.0/quotes/neosymbol/nse_cm|Nifty%2050,nse_cm|Nifty%20Bank,bse_cm|SENSEX/all")
        self.assertFalse(call.kwargs["allow_redirects"])
        self.assertNotIn("private-fixture",str(result))
    def test_skip_after_failure_and_partial_quotes(self):
        session=Mock()
        report={"reports":{"orders":{"ok":False,"error":"rate_limited"}}}
        self.assertEqual(attach_quotes(session,"https://cis.kotaksecurities.com","fixture",report)["market_quotes"]["error"],"skipped_after_broker_failure")
        session.request.assert_not_called()
        session.request.return_value=Response({"stat":"Not_Ok","stCode":1009,"emsg":"private-message"})
        report={"complete":True,"reports":{"holdings":{"ok":True}}}
        r=attach_quotes(session,"https://cis.kotaksecurities.com","fixture",report)
        self.assertTrue(r["complete"])
        self.assertEqual(r["market_quotes"]["error"],"quote_report_unavailable")
        self.assertNotIn("private-message",str(r))


    def test_quotes_skipped_for_failed_account_transport_coverage(self):
        import kotak_readonly as k
        from test_kotak_readonly import Response as BookResponse
        session=Mock()
        session.request.side_effect=[BookResponse({"data":[]}),RuntimeError("fixture transport")]
        account=k.fetch_reports(session,"https://cis.kotaksecurities.com",{})
        self.assertEqual(account["coverage"]["orders"],"not_fetched")
        self.assertEqual(session.request.call_count,2)
        result=attach_quotes(session,"https://cis.kotaksecurities.com","fixture",account)
        self.assertEqual(session.request.call_count,2)
        self.assertFalse(result["complete"])
        self.assertFalse(result["market_quotes"]["execution_eligible"])
        self.assertEqual(result["market_quotes"]["error"],"skipped_after_broker_failure")

    def test_reverse_response_order_preserves_exact_index_identity(self):
        result=normalize([row(2),row(0),row(1)],NOW)
        self.assertEqual([(x["segment"],x["index"]) for x in result["items"]],list(INDICES))
        self.assertTrue(result["complete"])
        self.assertFalse(result["execution_eligible"])
        for stamp in (str(STAMP*1000),True,"",str(STAMP+1)):
            result=normalize([row(lstup_time=stamp)],NOW)
            self.assertEqual(result["items"][0]["freshness"],"unknown")
            self.assertIsNone(result["items"][0]["broker_time"])

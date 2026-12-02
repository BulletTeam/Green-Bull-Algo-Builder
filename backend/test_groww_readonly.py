import json
import unittest
from unittest.mock import Mock
from groww_readonly import fetch_reports,redact,orders,ORDER_PAGES,ORDER_PAGE_SIZE
from kotak_readonly import NeoError

class Response:
    status_code=200
    def __init__(self,body,code=200):self.body=body;self.status_code=code
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def iter_content(self,size):yield json.dumps(self.body).encode()

def ok(**body):return Response({"status":"SUCCESS","payload":body})
def profile(ucc="TEST"):return ok(ucc=ucc,active_segments=["CASH"])
def order(oid="ORDER1"):return dict(groww_order_id=oid,trading_symbol="TEST",segment="CASH",order_status="COMPLETE",quantity=2,filled_quantity=2)

class Tests(unittest.TestCase):
    def test_account_mismatch_stops_before_portfolio(self):
        s=Mock();s.request.return_value=profile("OTHER")
        with self.assertRaisesRegex(NeoError,"account_mismatch"):fetch_reports(s,"token-fixture","TEST")
        self.assertEqual(s.request.call_count,1)
    def test_success_read_only_and_redacted(self):
        s=Mock();s.request.side_effect=[profile(),ok(holdings=[dict(isin="INEFIXTURE",trading_symbol="TEST",quantity=2,average_price=10)]),
            ok(clear_cash=100),ok(positions=[]),ok(order_list=[order()]),
            ok(trade_list=[dict(groww_order_id="ORDER1",groww_trade_id="FILL1",segment="CASH",trading_symbol="TEST",quantity=2,price=10)])]
        r=redact(fetch_reports(s,"token-fixture","TEST"))
        self.assertTrue(r["complete"])
        self.assertTrue(r["account_ucc_matched"])
        self.assertEqual(r["reports"]["trades_cash"]["count"],1)
        self.assertFalse(r["reports"]["orders_fno"]["applicable"])
        self.assertNotIn("token-fixture",str(r))
        self.assertNotIn("ORDER1",str(r))
        self.assertTrue(all(c.args[0]=="GET" and not c.kwargs["allow_redirects"] for c in s.request.call_args_list))
        self.assertEqual(s.request.call_args_list[0].kwargs["headers"]["X-API-VERSION"],"1.0")
    def test_rate_limit_never_empty(self):
        s=Mock();s.request.side_effect=[profile(),Response({},429)]
        r=fetch_reports(s,"token-fixture","TEST")
        self.assertFalse(r["complete"])
        self.assertEqual(r["reports"]["holdings"]["error"],"rate_limited")
        self.assertEqual(s.request.call_count,2)
    def test_page_cap_is_partial(self):
        s=Mock();s.request.side_effect=[ok(order_list=[order("O"+str(p*ORDER_PAGE_SIZE+n)) for n in range(ORDER_PAGE_SIZE)]) for p in range(ORDER_PAGES)]
        data,complete=orders(s,{},"CASH")
        self.assertEqual(len(data),ORDER_PAGES*ORDER_PAGE_SIZE)
        self.assertFalse(complete)
    def test_wrong_segment_and_duplicate_order(self):
        for rows in ([{**order(),"segment":"FNO"}],[order(),order()]):
            s=Mock();s.request.return_value=ok(order_list=rows)
            with self.assertRaises(NeoError):orders(s,{},"CASH")

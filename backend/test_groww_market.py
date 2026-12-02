import datetime as dt
import unittest
from unittest.mock import MagicMock,patch
from groww_instruments import parse,lookup,download,URL
from groww_quotes import normalize,attach
from kotak_readonly import NeoError

HEAD=b"exchange,segment,exchange_token,trading_symbol,groww_symbol,instrument_type,lot_size,expiry_date\n"
ROW=b"NSE,CASH,123,TEST,NSE-TEST,EQ,1,\n"
NOW=dt.datetime(2026,12,2,10,0,tzinfo=dt.timezone.utc)
MS=int(NOW.timestamp()*1000)

class Tests(unittest.TestCase):
    def test_master_exact_identity(self):
        rows,skipped=parse(HEAD+ROW+b"NSE,FNO,123,TESTFUT,NSE-TESTFUT,FUT,10,2026-12-31\n")
        self.assertEqual(skipped,0)
        self.assertEqual(lookup(rows,"NSE","FNO","TESTFUT")["lot_size_raw"],"10")
        with self.assertRaises(NeoError):lookup(rows,"NSE","CASH","TESTFUT")
    def test_duplicate_invalid_csv(self):
        for raw in (HEAD,HEAD+ROW+ROW,HEAD+ROW.replace(b"123",b"abc"),HEAD+ROW+b"broken\n"):
            with self.assertRaises(NeoError):parse(raw)
    def test_fixed_public_download(self):
        s=MagicMock();r=s.request.return_value.__enter__.return_value
        r.status_code=200;r.iter_content.return_value=[HEAD,ROW]
        self.assertEqual(download(s),HEAD+ROW)
        self.assertEqual(s.request.call_args.args,("GET",URL))
        self.assertEqual(s.request.call_args.kwargs["headers"],{"Accept":"text/csv"})
        self.assertFalse(s.request.call_args.kwargs["allow_redirects"])
    def test_quote_timestamp(self):
        for stamp,state in ((MS-5000,"recent_at_fetch"),(MS-61000,"stale_at_fetch"),(MS+1000,"unknown"),(None,"unknown")):
            self.assertEqual(normalize({"last_price":10,"last_trade_time":stamp},"NSE","NIFTY",NOW)["freshness"],state)
        with self.assertRaises(NeoError):normalize({"last_price":0},"NSE","NIFTY",NOW)
    def test_quote_failure_stops_and_redacts(self):
        with patch("groww_quotes.payload",side_effect=[{"last_price":10},NeoError("rate_limited")]) as p:
            r=attach(MagicMock(),"fixture-token",{"reports":{}},lambda:NOW)["market_quotes"]
            self.assertEqual(p.call_count,2)
            self.assertFalse(r["complete"])
            self.assertFalse(r["execution_eligible"])
            self.assertEqual(r["errors"]["SENSEX"],"skipped_after_broker_failure")
            self.assertNotIn("fixture-token",str(r))

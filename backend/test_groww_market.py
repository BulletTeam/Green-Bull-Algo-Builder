import datetime as dt
import unittest
from unittest.mock import MagicMock,patch
from groww_instruments import parse,lookup,download,URL
from groww_quotes import normalize,attach,attach_holding_quotes,MAX_HOLDING_QUOTES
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

    def holding_report(self,rows=None):
        return {"account_ucc_matched":True,"reports":{"holdings":{"ok":True,"complete":True,
            "data":rows if rows is not None else [{"isin":"INE000A01001","symbol":"TEST","quantity":2,"average_price":"10"}]}}}

    def quote_catalog(self):
        return {"NSE-TEST":{"exchange":"NSE","segment":"CASH","trading_symbol":"TEST","isin_raw":"INE000A01001"},
                "BSE-TEST":{"exchange":"BSE","segment":"CASH","trading_symbol":"TEST","isin_raw":"INE000A01001"}}

    def test_holding_valuation_exact_exchange_and_isin(self):
        with patch("groww_quotes.download",return_value=b"fixture"),patch("groww_quotes.parse",return_value=(self.quote_catalog(),0)),patch("groww_quotes.payload",return_value={"last_price":"12.5","last_trade_time":MS-5000}) as p:
            r=attach_holding_quotes(MagicMock(),"fixture-token",self.holding_report(),"BSE",clock=lambda:NOW,pause=lambda _:None)["holdings_valuation"]
            self.assertEqual(p.call_args.args[-1],{"exchange":"BSE","segment":"CASH","trading_symbol":"TEST"})
            self.assertEqual(r["state"],"complete_recent_quotes")
            self.assertEqual(r["market_value"],"25.0")
            self.assertEqual(r["unrealized_difference"],"5.0")
            self.assertFalse(r["live"])
            self.assertFalse(r["execution_eligible"])
            self.assertNotIn("fixture-token",str(r))

    def test_holding_valuation_missing_identity_or_stale_never_total(self):
        with patch("groww_quotes.download",return_value=b"fixture"),patch("groww_quotes.parse",return_value=(self.quote_catalog(),0)),patch("groww_quotes.payload",return_value={"last_price":"12.5","last_trade_time":MS-61000}) as p:
            r=attach_holding_quotes(MagicMock(),"fixture-token",self.holding_report(),"NSE",clock=lambda:NOW,pause=lambda _:None)["holdings_valuation"]
            self.assertIsNone(r["market_value"])
            self.assertEqual(r["items"][0]["state"],"stale_at_fetch")
            p.reset_mock()
            rows=[{"isin":"INE000B01002","symbol":"TEST","quantity":2,"average_price":"10"}]
            r=attach_holding_quotes(MagicMock(),"fixture-token",self.holding_report(rows),"NSE",clock=lambda:NOW,pause=lambda _:None)["holdings_valuation"]
            p.assert_not_called()
            self.assertEqual(r["items"][0]["state"],"missing_or_ambiguous_catalog")

    def test_holding_valuation_rechecks_freshness_and_stops_on_denial(self):
        with patch("groww_quotes.download",return_value=b"fixture"),patch("groww_quotes.parse",return_value=(self.quote_catalog(),0)),patch("groww_quotes.payload",return_value={"last_price":12,"last_trade_time":MS}) as p:
            times=iter([NOW,NOW+dt.timedelta(seconds=61)])
            r=attach_holding_quotes(MagicMock(),"fixture-token",self.holding_report(),"NSE",clock=lambda:next(times),pause=lambda _:None)["holdings_valuation"]
            self.assertEqual(r["items"][0]["state"],"stale_at_snapshot")
            self.assertIsNone(r["market_value"])
            p.side_effect=NeoError("authentication_denied")
            r=attach_holding_quotes(MagicMock(),"fixture-token",self.holding_report(),"NSE",clock=lambda:NOW,pause=lambda _:None)["holdings_valuation"]
            self.assertTrue(r["broker_failure"])
            self.assertIsNone(r["market_value"])

    def test_holding_valuation_requires_account_and_complete_book(self):
        with patch("groww_quotes.download") as d:
            r=self.holding_report();r["account_ucc_matched"]=False
            self.assertEqual(attach_holding_quotes(MagicMock(),"fixture-token",r,"NSE")["holdings_valuation"]["state"],"unavailable")
            r=self.holding_report();r["reports"]["holdings"]["complete"]=False
            self.assertIsNone(attach_holding_quotes(MagicMock(),"fixture-token",r,"NSE")["holdings_valuation"]["market_value"])
            d.assert_not_called()

    def test_quote_snapshot_rechecks_age_after_all_requests(self):
        times=iter([NOW,NOW,NOW,NOW+dt.timedelta(seconds=1,microseconds=1)])
        with patch("groww_quotes.payload",return_value={"last_price":10,"last_trade_time":MS-59000}):
            r=attach(MagicMock(),"fixture",{"reports":{}},lambda:next(times))["market_quotes"]
        self.assertTrue(r["complete"])
        self.assertFalse(r["all_recent_at_snapshot"])
        self.assertEqual(r["recent_quotes"],0)
        self.assertTrue(all(x["snapshot_freshness"]=="stale_at_snapshot" for x in r["items"]))
        self.assertFalse(r["atomic_snapshot"])

    def test_holding_catalog_consumes_quote_budget(self):
        times=iter([0,61,61])
        with patch("groww_quotes.download",return_value=b"fixture"),patch("groww_quotes.parse",
             return_value=(self.quote_catalog(),0)),patch("groww_quotes.payload") as provider:
            r=attach_holding_quotes(MagicMock(),"fixture",self.holding_report(),"NSE",
                clock=lambda:NOW,pause=lambda _:None,monotonic=lambda:next(times))["holdings_valuation"]
        provider.assert_not_called()
        self.assertTrue(r["quote_budget_exhausted"])
        self.assertIsNone(r["market_value"])

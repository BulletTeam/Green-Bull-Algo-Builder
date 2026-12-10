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


    def test_exact_option_catalog_evidence_never_certifies_execution(self):
        from groww_instruments import contract_evidence
        header=("exchange,segment,exchange_token,trading_symbol,groww_symbol,instrument_type,"
                "underlying_symbol,underlying_exchange_token,expiry_date,strike_price,lot_size,"
                "tick_size,freeze_quantity,buy_allowed,sell_allowed,is_reserved\n")
        spot="NSE,CASH,1,NIFTY,NSE-NIFTY,INDEX,,,,,1,0.05,,,,\n"
        option="NSE,FNO,2,TESTCE,NSE-TESTCE,CE,NIFTY,1,2026-12-31,25000,50,0.05,1000,true,false,false\n"
        rows,_=parse((header+spot+option).encode())
        args=dict(exchange="NSE",exchange_token="2",groww_symbol="NSE-TESTCE",trading_symbol="TESTCE",
                  underlying_symbol="NIFTY",underlying_token="1",expiry="2026-12-31",strike="25000.0",
                  option_type="CE",as_of=dt.date(2026,12,4))
        result=contract_evidence(rows,**args)
        self.assertEqual((result["lot_size"],result["tick_size"],result["freeze_quantity"]),(50,"0.05",1000))
        self.assertTrue(result["buy_allowed"])
        self.assertFalse(result["sell_allowed"])
        self.assertFalse(result["master_date_verified"])
        self.assertFalse(result["execution_eligible"])
        for changes in ({"exchange_token":"3"},{"strike":"25001"},{"underlying_token":"9"},
                        {"expiry":"2026-12-01"},{"as_of":dt.date(2027,1,1)}):
            with self.assertRaises(NeoError):contract_evidence(rows,**dict(args,**changes))
        rows["NSE-TESTCE"]["buy_allowed_raw"]=""
        self.assertIsNone(contract_evidence(rows,**args)["buy_allowed"])
        rows["NSE-TESTCE"]["freeze_quantity_raw"]=""
        with self.assertRaisesRegex(NeoError,"contract_metadata_unavailable"):contract_evidence(rows,**args)


    def test_quote_identity_and_fractional_staleness(self):
        for body in ({"last_price":10,"exchange":"BSE"},{"last_price":10,"trading_symbol":"OTHER"},None):
            with self.assertRaises(NeoError):normalize(body,"NSE","NIFTY",NOW)
        with self.assertRaises(NeoError):
            normalize({"last_price":10},"NSE","NIFTY",NOW.replace(tzinfo=None))
        quote=normalize({"last_price":10,"last_trade_time":MS-60001},"NSE","NIFTY",NOW)
        self.assertEqual(quote["freshness"],"stale_at_fetch")


    def test_quote_identity_mismatch_never_creates_holding_total(self):
        from kotak_portfolio_report import portfolio_totals
        with patch("groww_quotes.download",return_value=b"fixture"), \
             patch("groww_quotes.parse",return_value=(self.quote_catalog(),0)), \
             patch("groww_quotes.payload",return_value={"last_price":12,"last_trade_time":MS,
                   "exchange":"BSE","trading_symbol":"TEST"}) as request:
            report=self.holding_report()
            report["provider"]="groww"
            out=attach_holding_quotes(MagicMock(),"fixture-token",report,"NSE",
                                      clock=lambda:NOW,pause=lambda _:None)
            self.assertIsNone(out["holdings_valuation"]["market_value"])
            self.assertFalse(out["holdings_valuation"]["execution_eligible"])
            request.assert_called_once()
            totals=portfolio_totals(out)
            self.assertEqual(totals["holding_cost"]["value"],"20")
            self.assertTrue(totals["account_identity_verified"])
            self.assertIsNone(totals["account_total_pnl"])

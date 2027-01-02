import datetime as dt
import unittest
import kotak_instruments as kotak
from kotak_instruments import parse,lookup,select_link,master_link,download
from kotak_readonly import NeoError
from unittest.mock import MagicMock

DAY=dt.date(2026,12,2)
URL="https://lapi.kotaksecurities.com/wso2-scripmaster/v1/prod/2026-12-02/transformed-v1/nse_cm-v1.csv"
HEAD=b"pSymbol,pExchSeg,pTrdSymbol,pISIN,lLotSize ,lExpiryDate\n"
ROW=b"123,nse_cm,TEST-EQ,INE000000001,1,-1\n"

class Tests(unittest.TestCase):
    def test_exact_lookup_and_raw_fields(self):
        rows=parse(HEAD+ROW,"nse_cm")
        item=lookup(rows,"nse_cm","TEST-EQ")
        self.assertEqual(item["token"],"123")
        self.assertEqual(item["lot_raw"],"1")
        self.assertEqual(item["expiry_raw"],"-1")
        with self.assertRaises(NeoError):lookup(rows,"nse_cm","TEST")
        with self.assertRaises(NeoError):lookup(parse(HEAD+ROW+ROW.replace(b"123,",b"124,"),"nse_cm"),"nse_cm","TEST-EQ")
    def test_reject_invalid_and_duplicate_rows(self):
        for raw in (HEAD,HEAD+ROW+ROW,HEAD+ROW.replace(b"nse_cm",b"bse_cm"),
                    HEAD+ROW.replace(b"123,",b"abc,"),HEAD+ROW+b"broken\n",b"foo,bar\n1,2\n"):
            with self.assertRaises(NeoError):parse(raw,"nse_cm")
    def test_link_contract_and_ambiguity(self):
        self.assertEqual(select_link({"data":{"filesPaths":[URL]}},"nse_cm",DAY),(URL,DAY))
        for url in (URL.replace("lapi.kotaksecurities.com","evil.example"),URL+"?secret=x",
                    URL.replace("2026-12-02","2026-11-01"),URL.replace("2026-12-02","2026-12-03"),
                    URL.replace("https:","http:")):
            with self.assertRaises(NeoError):master_link(url,"nse_cm",DAY)
        for paths in ([],[URL,URL]):
            with self.assertRaises(NeoError):select_link({"data":{"filesPaths":paths}},"nse_cm",DAY)
    def test_download_has_no_credentials_and_no_redirects(self):
        s=MagicMock()
        r=s.request.return_value.__enter__.return_value
        r.status_code=200
        r.iter_content.return_value=[HEAD,ROW]
        self.assertEqual(download(s,URL),HEAD+ROW)
        self.assertEqual(s.request.call_args.kwargs["headers"],{"Accept":"text/csv"})
        self.assertFalse(s.request.call_args.kwargs["allow_redirects"])
        r.status_code=302
        with self.assertRaises(NeoError):download(s,URL)


    def test_download_rejects_untrusted_url_before_transport(self):
        s=MagicMock()
        for value in (URL.replace("lapi.kotaksecurities.com","evil.example"),URL+"?x=1",
                      URL.replace("2026-12-02","2026-02-30"),None):
            with self.assertRaises(NeoError):download(s,value)
        s.request.assert_not_called()
        with self.assertRaises(NeoError):select_link(None,"nse_cm",DAY)


    def test_derivative_master_preserves_raw_metadata_and_segment(self):
        header=b"pSymbol,pExchSeg,pTrdSymbol,lLotSize,lExpiryDate,pOptionType,dTickSize,lFreezeQty,dStrikePrice\n"
        option=b"123,nse_fo,TESTCE,50,1798675200,CE,5,1000,2500000\n"
        rows=parse(header+option,"nse_fo")
        result=lookup(rows,"nse_fo","TESTCE")
        self.assertEqual(result["token"],"123")
        self.assertEqual((result["lot_raw"],result["tick_raw"],result["freeze_raw"],result["strike_raw"]),
                         ("50","5","1000","2500000"))
        self.assertEqual(result["expiry_raw"],"1798675200")
        self.assertEqual(result["option_type"],"CE")
        with self.assertRaises(NeoError):lookup(rows,"nse_cm","TESTCE")
        result["token"]="changed"
        self.assertEqual(lookup(rows,"nse_fo","TESTCE")["token"],"123")
        with self.assertRaises(NeoError):parse(header+option,"bse_fo")


class KotakIndexOptionTests(unittest.TestCase):
    expiry=dt.date(2026,12,10)
    fields=b"pSymbol,pExchSeg,pTrdSymbol,pSymbolName,pInstType,pOptionType,pExpiryDate,dStrikePrice;,lLotSize,lFreezeQty,dTickSize,lPrecision\n"
    canonical=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",
                   expiry="2026-12-10",strike="25000.00",option_type="CE",lot_size=65)

    def line(self,**changes):
        expiry_seconds=int(dt.datetime.combine(self.expiry,dt.time(),dt.timezone.utc).timestamp())
        row=dict(token="321",segment="nse_fo",symbol="TEST-NATIVE-OPTION",underlying="NIFTY",
                 kind="OPTIDX",side="CE",expiry=expiry_seconds,strike="2500000",
                 lot="65",freeze="1800",tick="5",precision="2")
        return (",".join(str(v) for v in {**row,**changes}.values())+"\n").encode()

    def resolve(self,raw,*,today=DAY,source=None,canonical=None):
        rows=parse(self.fields+raw,"nse_fo")
        meta=dict(segment="nse_fo",master_day=DAY.isoformat(),same_day=True,rows=len(rows),sha256="a"*64)
        return kotak.resolve_index_option(rows,{**meta,**(source or {})},
            {**self.canonical,**(canonical or {})},today)

    def test_matches_exact_contract_from_same_day_and_keeps_tick_unverified(self):
        raw=self.line()+self.line(token="322",symbol="OTHER-STRIKE",strike="2505000")
        out=self.resolve(raw)
        self.assertEqual((out["instrument_key"],out["trading_symbol"],out["freeze_quantity"]),
                         ("321","TEST-NATIVE-OPTION",1800))
        self.assertEqual((out["broker_tick_raw"],out["broker_price_precision"]),("5",2))
        self.assertNotIn("tick_size",out)
        self.assertFalse(out["execution_eligible"])
        self.assertFalse(out["live_orders_enabled"])

    def test_duplicate_and_nearby_contracts_cannot_substitute(self):
        for raw in (self.line(side="PE"),self.line(underlying="BANKNIFTY"),
                    self.line(strike="2505000"),self.line()+self.line(token="322")):
            with self.subTest(raw=raw), self.assertRaisesRegex(NeoError,"missing_or_ambiguous_kotak_option"):
                self.resolve(raw)

    def test_wrong_lot_and_missing_freeze_or_tick_are_rejected(self):
        for attributes,error in (({"lot":"60"},"kotak_option_lot_mismatch"),
                                 ({"freeze":"0"},"invalid_kotak_option_quantity"),
                                 ({"freeze":"60"},"invalid_kotak_option_quantity"),
                                 ({"tick":"NaN"},"invalid_kotak_option_value"),
                                 ({"precision":""},"unverified_kotak_option_tick"),
                                 ({"expiry":"2026-12-10"},"unverified_kotak_option_expiry")):
            with self.subTest(attributes=attributes), self.assertRaisesRegex(NeoError,error):
                self.resolve(self.line(**attributes))

    def test_stale_and_expired_master_rejected_even_with_exact_symbol(self):
        with self.assertRaisesRegex(NeoError,"unverified_kotak_option_master"):
            self.resolve(self.line(),today=DAY+dt.timedelta(days=1))
        with self.assertRaisesRegex(NeoError,"unverified_kotak_option_master"):
            self.resolve(self.line(),source={"sha256":"unknown"})
        with self.assertRaisesRegex(NeoError,"expired_kotak_option"):
            self.resolve(self.line(),today=self.expiry+dt.timedelta(days=1))

    def test_nse_option_tick_requires_sourced_contract_and_exact_grid(self):
        reviewed=dt.date(2026,12,8)
        identity=self.resolve(self.line(),today=reviewed,source={"master_day":reviewed.isoformat()})
        checked=kotak.verify_nse_index_option_tick(identity,reviewed,limit_price="100.05")
        self.assertTrue(checked["tick_size_verified"])
        self.assertEqual(checked["tick_size"],"0.05")
        self.assertIn("nseindia.com",checked["tick_source"])
        self.assertFalse(checked["execution_eligible"])
        self.assertFalse(checked["live_orders_enabled"])
        self.assertNotIn("tick_size",identity)
        with self.assertRaisesRegex(NeoError,"kotak_limit_off_tick"):
            kotak.verify_nse_index_option_tick(identity,reviewed,limit_price="100.03")
        for field,val in (("broker_tick_raw","0.05"),("broker_price_precision",3),("exchange","BSE"),
                          ("underlying_symbol","UNKNOWN"),("master_day","2026-12-07")):
            with self.subTest(field=field),self.assertRaises(NeoError):
                kotak.verify_nse_index_option_tick(dict(identity,**{field:val}),reviewed)
        future=reviewed+dt.timedelta(days=4)
        with self.assertRaisesRegex(NeoError,"nse_option_tick_review_stale"):
            kotak.verify_nse_index_option_tick(dict(identity,master_day=future.isoformat()),future)

    def test_review_refresh_preserves_unreviewed_gap_and_future_expiry(self):
        from unittest.mock import patch
        for underlying in ("NIFTY","BANKNIFTY"):
            for day in (14,15,17):
                today=dt.date(2026,12,day)
                identity=dict(provider="kotak",exchange="NSE",segment="FNO",
                    underlying_symbol=underlying,option_type="CE",expiry="2026-12-29",
                    broker_price_precision=2,broker_tick_raw="5",
                    master_day=today.isoformat(),execution_eligible=False)
                checked=kotak.verify_nse_index_option_tick(identity,today,limit_price="100.05")
                self.assertEqual(checked["tick_reviewed"],"2026-12-14")
                self.assertFalse(checked["execution_eligible"])
                self.assertFalse(checked["live_orders_enabled"])
        for day in (12,13,18):
            today=dt.date(2026,12,day)
            with self.assertRaisesRegex(NeoError,"nse_option_tick_review_stale"):
                kotak.verify_nse_index_option_tick({},today)
            with patch.object(kotak,"fetch") as fetch:
                with self.assertRaisesRegex(NeoError,"nse_option_tick_review_stale"):
                    kotak.read_strategy_contract_mappings(None,None,None,[{}],today=today)
                fetch.assert_not_called()

    def test_jan2_tick_review_exact_sources_and_unchanged_expiry_window(self):
        from unittest.mock import patch
        reviewed=dt.date(2027,1,2)
        sources={
            "NIFTY":"https://betanseapi.nseindia.com/static/products-services/equity-derivatives-nifty50",
            "BANKNIFTY":"https://betanseapi.nseindia.com/static/products-services/equity-derivatives-banknifty",
        }
        for underlying,source in sources.items():
            for offset in (0,1,2,3):
                today=reviewed+dt.timedelta(days=offset)
                for option in ("CE","PE"):
                    identity=dict(provider="kotak",exchange="NSE",segment="FNO",
                        underlying_symbol=underlying,option_type=option,expiry="2027-01-26",
                        broker_price_precision=2,broker_tick_raw="5",
                        master_day=today.isoformat(),execution_eligible=False)
                    with self.subTest(underlying=underlying,today=today,option=option):
                        checked=kotak.verify_nse_index_option_tick(
                            dict(identity,tick_source="https://untrusted.example/tick"),
                            today,limit_price="100.05")
                        self.assertEqual(checked["tick_source"],source)
                        self.assertEqual(checked["tick_reviewed"],"2027-01-02")
                        self.assertEqual(checked["tick_size"],"0.05")
                        self.assertTrue(checked["tick_size_verified"])
                        self.assertFalse(checked["execution_eligible"])
                        self.assertFalse(checked["live_orders_enabled"])
                        for field,value in (("provider","upstox"),("exchange","BSE"),
                                            ("segment","CASH"),("option_type","FUTIDX"),
                                            ("underlying_symbol","FINNIFTY"),
                                            ("master_day",(today-dt.timedelta(days=1)).isoformat())):
                            with self.assertRaisesRegex(NeoError,"nse_option_tick_scope_unverified"):
                                kotak.verify_nse_index_option_tick(dict(identity,**{field:value}),today)
                        with self.assertRaisesRegex(NeoError,"kotak_limit_off_tick"):
                            kotak.verify_nse_index_option_tick(identity,today,limit_price="100.03")
                        with self.assertRaisesRegex(NeoError,"kotak_tick_broker_exchange_mismatch"):
                            kotak.verify_nse_index_option_tick(dict(identity,broker_tick_raw="10"),today)
        for offset in (-1,4):
            today=reviewed+dt.timedelta(days=offset)
            with patch.object(kotak,"fetch") as fetch:
                with self.assertRaisesRegex(NeoError,"nse_option_tick_review_stale"):
                    kotak.verify_nse_index_option_tick({},today)
                with self.assertRaisesRegex(NeoError,"nse_option_tick_review_stale"):
                    kotak.read_strategy_contract_mappings(None,None,None,[{}],today=today)
                fetch.assert_not_called()

import datetime as dt
import unittest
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

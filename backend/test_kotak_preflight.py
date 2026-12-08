"""Fixture-only tests for Kotak's read-only order-preflight evidence."""
import datetime as dt
import json
import unittest
from unittest.mock import Mock, patch

from kotak_readonly import NeoError
from gb_backend.brokers.kotak.kotak_preflight import read_limit_preflight

REQUEST="gb_backend.brokers.kotak.kotak_preflight.request"


class KotakPreflightTests(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,8,5,tzinfo=dt.timezone.utc)
        self.contract=dict(provider="kotak",exchange="NSE",segment="FNO",master_day="2026-12-08",
            expiry="2026-12-10",instrument_key="321",trading_symbol="TEST-OPTION",
            lot_size=50,freeze_quantity=1000)
        self.terms=dict(exchange="NSE",segment="FNO",session_day="2026-12-08",
            product="MIS",reference="GB0123456789ABCDEF12",side="buy",quantity=50,limit_price="101")
        self.margin=dict(stat="Ok",stCode=200,rmsVldtd="OK",reqdMrgn="10.50",avlMrgn="120",insufFund="0")
        self.market=dict(exchange="nse_fo",exchange_token="321",display_symbol="TEST-OPTION",
            lstup_time=str(int(self.now.timestamp())),depth={
                "buy":[dict(price="100",quantity="50"),dict(price="99.90",quantity="10")],
                "sell":[dict(price="100.05",quantity="24"),dict(price="100.10",quantity="26")],
            })
        self.verify=Mock(return_value=True)

    def check(self,**kw):
        return read_limit_preflight(Mock(),"https://cis.kotaksecurities.com","fixture-consumer",
            {"Auth":"fixture-trade","Sid":"fixture-sid"},account="ACCOUNT01",contract=self.contract,
            terms=self.terms,maximum_spread_bps="20",verify_account=self.verify,
            clock=kw.pop("clock",lambda:self.now),**kw)

    def test_rms_and_executable_depth_are_preflight_only(self):
        with patch(REQUEST,side_effect=[self.margin,[self.market]]) as request:
            result=self.check()
        margin,market=request.call_args_list
        self.assertTrue(margin.args[2].endswith("/quick/user/check-margin"))
        self.assertEqual(json.loads(margin.kwargs["data"]["jData"]),
            {"exSeg":"nse_fo","prc":"101","prcTp":"L","prod":"MIS","qty":"50","tok":"321","trnsTp":"B"})
        self.assertTrue(market.args[2].endswith("/nse_fo%7C321/all"))
        self.assertEqual(market.args[3],{"Authorization":"fixture-consumer"})
        self.assertNotIn("Authorization",margin.args[3])
        self.assertEqual(result["visible_at_limit"],50)
        self.assertEqual(result["margin_required"],"10.50")
        self.assertTrue(all(result[k] is False for k in
            ("tick_size_verified","account_risk_verified","execution_eligible","live_orders_enabled")))
        self.assertNotIn("fixture",str(result))

    def test_rms_denial_is_not_http_failure_or_approval(self):
        for change in (dict(rmsVldtd="NOT_OK"),dict(insufFund="1"),dict(avlMrgn="-1"),dict(rmsVldtd=None)):
            with self.subTest(change=change),patch(REQUEST,return_value={**self.margin,**change}) as request:
                with self.assertRaisesRegex(NeoError,"kotak_margin_not_approved"):self.check()
                request.assert_called_once()

    def test_non_fresh_or_wrong_contract_quotes_cannot_pass(self):
        for quote,error in ((dict(self.market,lstup_time=str(int(self.now.timestamp())-3)),"kotak_quote_stale"),
                            (dict(self.market,lstup_time=str(int(self.now.timestamp())+1)),"kotak_quote_stale"),
                            (dict(self.market,exchange_token="322"),"kotak_quote_scope_mismatch")):
            with self.subTest(quote=quote),patch(REQUEST,side_effect=[self.margin,[quote]]):
                with self.assertRaisesRegex(NeoError,error):self.check()

    def test_wide_crossed_or_insufficient_depth_is_not_evidence(self):
        for book,error in (
            (dict(self.market["depth"],sell=[dict(price="101",quantity="50")]),"kotak_depth_spread_exceeded"),
            (dict(self.market["depth"],sell=[dict(price="100",quantity="50")]),"kotak_depth_crossed"),
            (dict(self.market["depth"],sell=[dict(price="100.05",quantity="49")]),"kotak_depth_insufficient_at_limit"),
        ):
            with self.subTest(book=book),patch(REQUEST,side_effect=[self.margin,[dict(self.market,depth=book)]]):
                with self.assertRaisesRegex(NeoError,error):self.check()
        self.terms["limit_price"]="100.05"
        with patch(REQUEST,side_effect=[self.margin,[self.market]]):
            with self.assertRaisesRegex(NeoError,"kotak_depth_insufficient_at_limit"):self.check()

    def test_stale_run_credentials_and_unverified_account_fail_closed(self):
        self.verify.return_value=False
        with patch(REQUEST) as request:
            with self.assertRaisesRegex(NeoError,"kotak_preflight_account_unverified"):self.check()
            request.assert_not_called()
        self.verify.return_value=True
        self.terms["quantity"]=49
        with patch(REQUEST) as request:
            with self.assertRaisesRegex(NeoError,"invalid_kotak_preflight_scope"):self.check()
            request.assert_not_called()
        self.terms["quantity"]=50
        with patch(REQUEST,side_effect=[self.margin,[self.market]]):
            with self.assertRaisesRegex(NeoError,"kotak_preflight_stale"):
                self.check(clock=Mock(side_effect=[self.now,self.now+dt.timedelta(seconds=6)]))


class BoundedKotakQuoteTests(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.contract=dict(provider="kotak",exchange="NSE",segment="FNO",master_day="2026-12-09",
            expiry="2026-12-10",instrument_key="321",trading_symbol="KOTAK-OPTION",
            lot_size=25,freeze_quantity=200,tick_size="0.05",tick_size_verified=True)
        self.terms=dict(exchange="NSE",segment="FNO",session_day="2026-12-09",product="MIS",
            side="buy",quantity=50,reference="GB0123456789ABCDEF12",limit_price="100.20")
        self.quote=dict(exchange="nse_fo",exchange_token="321",display_symbol="KOTAK-OPTION",
            lstup_time=str(int(self.now.timestamp())),depth={
                "buy":[dict(price="100.00",quantity="25"),dict(price="99.95",quantity="25")],
                "sell":[dict(price="100.05",quantity="25"),dict(price="100.10",quantity="25")]})

    def review(self,**changes):
        from gb_backend.brokers.kotak.kotak_preflight import read_bounded_limit_candidate
        return read_bounded_limit_candidate(Mock(),"https://cis.kotaksecurities.com","fixture-consumer",
            contract=self.contract,terms=dict(self.terms,**changes),maximum_spread_bps="30",clock=lambda:self.now)

    def test_reads_only_and_selects_the_first_level_covering_size_in_either_direction(self):
        with patch(REQUEST,return_value=[self.quote]) as wire:
            buy=self.review()
            sell=self.review(side="sell",limit_price="99.90")
        self.assertEqual((buy["limit_price"],sell["limit_price"]),("100.10","99.95"))
        self.assertEqual(buy["visible_at_limit"],50)
        self.assertFalse(buy["live_orders_enabled"])
        self.assertEqual([x.args[1] for x in wire.call_args_list],["GET","GET"])
        self.assertTrue(all("check-margin" not in x.args[2] for x in wire.call_args_list))

    def test_empty_depth_outside_bound_off_grid_or_stale_never_becomes_a_candidate(self):
        with patch(REQUEST,return_value=[self.quote]) as wire:
            with self.assertRaisesRegex(NeoError,"kotak_depth_insufficient_at_limit"):
                self.review(limit_price="100.05")
            with self.assertRaisesRegex(NeoError,"kotak_limit_off_tick"):
                self.review(limit_price="100.12")
            wire.assert_called_once()
            self.quote["depth"]["sell"][1]["price"]="100.11"
            with self.assertRaisesRegex(NeoError,"kotak_quote_off_tick"):
                self.review()
            self.quote["lstup_time"]=str(int(self.now.timestamp())-3)
            with self.assertRaisesRegex(NeoError,"kotak_quote_stale"):
                self.review()

"""Fixture proof of the full Kotak read-only readiness path."""
import datetime as dt
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from gb_backend.execution.kotak_readiness import review_flat_limit_candidate
from kotak_readonly import NeoError

REVIEW_REQUEST="gb_backend.execution.kotak_readiness.request"
PREFLIGHT_REQUEST="gb_backend.brokers.kotak.kotak_preflight.request"


class KotakReadinessTests(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.terms=dict(exchange="NSE",segment="FNO",symbol="GB-NIFTY-OPTION",side="buy",
                        quantity=50,limit_price="100.05",product="MIS",session_day="2026-12-09",
                        reference="GB0123456789ABCDEF12")
        self.catalog={("NSE","GB-NIFTY-OPTION"):dict(provider="kotak",exchange="NSE",segment="FNO",
            underlying_symbol="NIFTY",option_type="CE",instrument_key="321",trading_symbol="TEST-OPTION",
            lot_size=50,freeze_quantity=1000,expiry="2026-12-15",master_day="2026-12-09",
            broker_tick_raw="5",broker_price_precision=2,execution_eligible=False,live_orders_enabled=False)}
        self.policy=dict(max_account_gross="100000",max_daily_loss="10000",daily_cost_reserve="100",max_spread_bps="20")
        self.empty=dict(stat="Not_Ok",stCode=5203)
        self.margin=dict(stat="Ok",stCode=200,rmsVldtd="OK",reqdMrgn="20",avlMrgn="100",insufFund="0")
        self.market=[dict(exchange="nse_fo",exchange_token="321",display_symbol="TEST-OPTION",
            lstup_time=str(int(self.now.timestamp())),depth={"buy":[dict(price="100",quantity="50")],
                                                          "sell":[dict(price="100.05",quantity="50")]})]
        self.verify=Mock(return_value=True)

    def review(self):
        return review_flat_limit_candidate(Mock(),"https://cis.kotaksecurities.com","fake-consumer",
            {"Auth":"fake-auth","Sid":"fake-sid"},account_id=UUID(int=1),account_ucc="UCC123",
            observations=[],catalog=self.catalog,terms=self.terms,policy=self.policy,
            verify_account=self.verify,clock=lambda:self.now)

    def test_composes_real_validation_and_only_read_or_estimate_calls(self):
        with patch(REVIEW_REQUEST,return_value=self.empty) as book,patch(PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]) as preflight:
            result=self.review()
        self.assertEqual(result["state"],"review_passed")
        self.assertTrue(result["contract"]["tick_size_verified"])
        self.assertEqual(result["risk"]["blockers"],[])
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["execution_eligible"])
        self.assertEqual(book.call_count,6)
        self.assertTrue(all(c.args[1]=="GET" for c in book.call_args_list))
        self.assertEqual([c.args[1] for c in preflight.call_args_list],["POST","GET"])
        self.assertTrue(preflight.call_args_list[0].args[2].endswith("/quick/user/check-margin"))
        self.assertEqual(self.verify.call_count,3)

    def test_account_policy_denial_stays_explicit(self):
        self.policy["max_account_gross"]="100"
        with patch(REVIEW_REQUEST,return_value=self.empty),patch(PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]):
            result=self.review()
        self.assertEqual(result["state"],"blocked")
        self.assertIn("account_gross_limit_exceeded",result["risk"]["blockers"])
        self.assertFalse(result["execution_eligible"])

    def test_order_appearing_between_reads_prevents_clean_result(self):
        unexpected=dict(stat="Ok",stCode=200,data=[dict(exSeg="nse_fo",prod="MIS",trdSym="TEST-OPTION",
                                                       ordDtTm="09-Dec-2026 10:29:00",nOrdNo="UNKNOWN")])
        with patch(REVIEW_REQUEST,side_effect=[self.empty,self.empty,self.empty,unexpected,self.empty,self.empty]),patch(
                PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]):
            with self.assertRaisesRegex(NeoError,"untracked_kotak_order"):self.review()

    def test_changed_session_and_off_grid_prices_cannot_pass(self):
        self.verify.side_effect=[True,True,False]
        with patch(REVIEW_REQUEST,return_value=self.empty),patch(PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]):
            with self.assertRaisesRegex(NeoError,"kotak_review_account_unverified"):self.review()
        self.terms["limit_price"]="100.03"
        with patch(REVIEW_REQUEST) as book,patch(PREFLIGHT_REQUEST) as preflight:
            with self.assertRaisesRegex(NeoError,"kotak_limit_off_tick"):self.review()
            book.assert_not_called()
            preflight.assert_not_called()

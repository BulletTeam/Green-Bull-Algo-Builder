"""Mock DB/vault/session boundaries, exercise the real saved Kotak review method."""
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch
from uuid import UUID

from desk_auth import Denied
from kotak_sessions import COOLDOWN, KotakSessions
from gb_backend.workspace.kotak import KotakMixin

MODULE="gb_backend.workspace.kotak"
REVIEW="gb_backend.execution.kotak_readiness.review_flat_limit_candidate"


class SavedKotakReviewTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.owner=UUID(int=1)
        self.account=UUID(int=2)
        self.auth=KotakMixin()
        self.auth.broker_key=b"fixture-vault"
        self.auth.kotak_sessions=KotakSessions(lambda:self.now)
        self.auth.kotak_sessions.put("x"*43,self.account,self.owner,b"fixture-envelope",
            "https://cis.kotaksecurities.com",{"Auth":"fixture-auth","Sid":"fixture-sid"},
            auto=True,account_verified=True)
        self.now=COOLDOWN
        self.auth.paper_worker_workspace=self.workspace
        self.row={"canonical_account_id":"ACCOUNT1","envelope":b"fixture-envelope"}
        self.db=Mock(side_effect=self.lookup)
        self.client=SimpleNamespace(trust_env=True)
        self.session=MagicMock()
        self.session.return_value.__enter__.return_value=self.client

    @contextmanager
    def workspace(self,owner):
        self.assertEqual(owner,self.owner)
        yield object()

    def lookup(self,conn,sql,**bind):
        self.assertIn("a.provider='kotak'",sql)
        self.assertEqual(bind,{"u":self.owner,"a":self.account})
        return SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:self.row))

    def review(self):
        return self.auth.review_bound_kotak_candidate(self.owner,self.account,
            observations=[],catalog={},terms={},policy={})

    def test_routes_only_verified_saved_session_to_readonly_review(self):
        def challenge(session,base,consumer,headers,**kw):
            self.assertIs(session,self.client)
            self.assertFalse(session.trust_env)
            self.assertEqual(consumer,"fixture-consumer")
            self.assertEqual(kw["account_id"],self.account)
            self.assertTrue(kw["verify_account"](session,base,headers,"ACCOUNT1"))
            self.assertFalse(kw["verify_account"](session,base,headers,"OTHER"))
            return {"state":"review_passed"}
        with patch(MODULE+".q",self.db),patch(MODULE+".decrypt_token",return_value="fixture-consumer"),patch(
                "requests.Session",self.session),patch(REVIEW,side_effect=challenge) as read:
            result=self.review()
        read.assert_called_once()
        self.assertEqual(result["state"],"review_passed")
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["broker_whitelist_verified"])
        self.assertNotIn("fixture",str(result))

    def test_credential_rotation_fails_even_if_review_returns(self):
        def rotate(*a,**k):
            self.row={"canonical_account_id":"ACCOUNT1","envelope":b"rotated"}
            return {"state":"review_passed"}
        with patch(MODULE+".q",self.db),patch(MODULE+".decrypt_token",return_value="fixture-consumer"),patch(
                "requests.Session",self.session),patch(REVIEW,side_effect=rotate):
            with self.assertRaisesRegex(Denied,"stale_or_missing"):self.review()

    def test_missing_saved_account_never_reaches_the_broker(self):
        self.row=None
        with patch(MODULE+".q",self.db),patch("requests.Session",self.session),patch(REVIEW) as read:
            with self.assertRaisesRegex(Denied,"connect_saved_broker_first"):self.review()
        read.assert_not_called()
        self.session.assert_not_called()


    def test_strategy_symbol_maps_to_native_symbol_on_verified_saved_session(self):
        from datetime import datetime,timezone
        when=datetime(2026,12,9,5,tzinfo=timezone.utc)
        terms=dict(exchange="NSE",symbol="GB-SYMBOL",session_day="2026-12-09")
        canonical=dict(exchange="NSE",trading_symbol="GB-SYMBOL")
        native=dict(provider="kotak",trading_symbol="NEO-SYMBOL",instrument_key="321",tick_size="0.05")
        mapper="gb_backend.brokers.kotak.kotak_instruments.read_strategy_contract_mapping"
        with patch(MODULE+".q",self.db),patch(MODULE+".decrypt_token",return_value="fixture-consumer"),patch(
                "requests.Session",self.session),patch(mapper,return_value=native) as map_option,patch(
                REVIEW,return_value={"state":"review_passed"}) as read:
            result=self.auth.review_bound_kotak_candidate(self.owner,self.account,observations=[],
                terms=terms,policy={},canonical_contract=canonical,clock=lambda:when)
            self.assertEqual(map_option.call_args.kwargs,{"today":when.date()})
            self.assertEqual(read.call_args.kwargs["catalog"],{("NSE","GB-SYMBOL"):native})
            self.assertFalse(result["live_orders_enabled"])
            self.assertFalse(result["execution_eligible"])
            with self.assertRaisesRegex(Denied,"kotak_strategy_contract_mismatch"):
                self.auth.review_bound_kotak_candidate(self.owner,self.account,observations=[],
                    terms=terms,policy={},canonical_contract=dict(canonical,trading_symbol="OTHER"),clock=lambda:when)
            map_option.assert_called_once()
            read.assert_called_once()

    def test_credential_rotation_during_catalog_mapping_never_reaches_review(self):
        from datetime import datetime,timezone
        when=datetime(2026,12,9,5,tzinfo=timezone.utc)
        def rotate(*args,**kwargs):
            self.row={"canonical_account_id":"ACCOUNT1","envelope":b"rotated"}
            return {"provider":"kotak","instrument_key":"321"}
        mapper="gb_backend.brokers.kotak.kotak_instruments.read_strategy_contract_mapping"
        with patch(MODULE+".q",self.db),patch(MODULE+".decrypt_token",return_value="fixture-consumer"),patch(
                "requests.Session",self.session),patch(mapper,side_effect=rotate),patch(REVIEW) as read:
            with self.assertRaisesRegex(Denied,"stale_or_missing"):
                self.auth.review_bound_kotak_candidate(self.owner,self.account,observations=[],policy={},
                    terms=dict(exchange="NSE",symbol="GB-SYMBOL",session_day="2026-12-09"),
                    canonical_contract=dict(exchange="NSE",trading_symbol="GB-SYMBOL"),clock=lambda:when)
        read.assert_not_called()

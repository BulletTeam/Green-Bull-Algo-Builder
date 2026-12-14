import datetime as dt
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kotak_readonly import NeoError
from gb_backend.brokers.kotak.kotak_egress import (
    CLIENT_IP_URL, open_executor_session, recheck_executor_egress,
)

AUTH="gb_backend.brokers.kotak.kotak_egress.authenticate"
REQUEST="gb_backend.brokers.kotak.kotak_egress.request"
REGISTERED="165.85.130.248"
OTHER="1.1.1.1"


class KotakEgressTests(unittest.TestCase):
    def setUp(self):
        self.session=SimpleNamespace(trust_env=False,proxies={})
        self.time=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.headers={"Auth":"fixture-auth","Sid":"fixture-sid"}
        self.login=("https://cis.kotaksecurities.com",self.headers,True)
        self.raw=dict(stCode=1000,status="success",data=[dict(ip=REGISTERED,time="2026-12-09 10:30:00.440")])

    def connect(self,expected=REGISTERED):
        return open_executor_session(self.session,"fixture-consumer","+919000000000","ACCOUNT1",
            "123456","654321",expected,clock=lambda:self.time)

    def probe(self,lease,expected=REGISTERED,session=None,consumer="fixture-consumer",clock=None):
        return recheck_executor_egress(lease,self.session if session is None else session,
            consumer,expected,clock=clock or (lambda:self.time))

    def test_same_direct_client_and_declared_egress_without_granting_live(self):
        with patch(AUTH,return_value=self.login) as auth,patch(REQUEST,return_value=self.raw) as req:
            lease=self.connect()
            result=self.probe(lease)
        self.assertIs(auth.call_args.args[0],self.session)
        self.assertTrue(auth.call_args.kwargs["with_account_proof"])
        self.assertEqual([c.args[1:3] for c in req.call_args_list],[("GET",CLIENT_IP_URL)]*2)
        self.assertTrue(all(c.args[0] is self.session for c in req.call_args_list))
        self.assertEqual(req.call_args.args[3],dict(Authorization="fixture-consumer",Sid="fixture-sid",
                                                  Auth="fixture-auth",Accept="application/json"))
        self.assertTrue(result["configured_ip_matches"])
        self.assertTrue(result["session_opened_by_this_executor"])
        self.assertFalse(result["broker_whitelist_verified"])
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["execution_eligible"])
        self.assertNotIn(REGISTERED,repr(result)+repr(lease))
        self.assertNotIn("fixture",repr(result)+repr(lease))

    def test_wrong_ip_private_ip_and_ambiguous_rows_never_prove_egress(self):
        with patch(AUTH,return_value=self.login),patch(REQUEST,return_value=self.raw):
            with self.assertRaisesRegex(NeoError,"kotak_executor_ip_mismatch"):self.connect(OTHER)
        for returned,error in ((dict(self.raw,data=self.raw["data"]*2),"kotak_executor_ip_unavailable"),
                               (dict(self.raw,data=[dict(ip="192.168.1.3",time=self.raw["data"][0]["time"])]),
                                "kotak_unverified_public_ipv4"),
                               (dict(self.raw,stCode=200),"kotak_executor_ip_unavailable")):
            with self.subTest(error=error),patch(AUTH,return_value=self.login),patch(REQUEST,return_value=returned):
                with self.assertRaisesRegex(NeoError,error):self.connect()

    def test_restored_or_different_session_login_key_or_day_invalidates_proof(self):
        with patch(AUTH,return_value=self.login),patch(REQUEST,return_value=self.raw):
            lease=self.connect()
        with patch(REQUEST) as req:
            with self.assertRaisesRegex(NeoError,"kotak_executor_session_reopen_required"):self.probe(lease,OTHER)
            with self.assertRaisesRegex(NeoError,"kotak_executor_session_reopen_required"):
                self.probe(lease,session=SimpleNamespace(trust_env=False,proxies={}))
            with self.assertRaisesRegex(NeoError,"kotak_executor_session_reopen_required"):
                self.probe(lease,consumer="another-key")
            self.time+=dt.timedelta(days=1)
            with self.assertRaisesRegex(NeoError,"kotak_executor_session_reopen_required"):self.probe(lease)
            req.assert_not_called()

    def test_unverified_trade_identity_and_environment_proxy_block(self):
        with patch(AUTH,return_value=(*self.login[:2],False)) as auth,patch(REQUEST) as req:
            with self.assertRaisesRegex(NeoError,"kotak_executor_account_unverified"):self.connect()
            self.session.trust_env=True
            with self.assertRaisesRegex(NeoError,"kotak_executor_transport_unverified"):self.connect()
        auth.assert_called_once()
        req.assert_not_called()

    def test_slow_response_is_not_current_route_evidence(self):
        with patch(AUTH,return_value=self.login),patch(REQUEST,return_value=self.raw):
            lease=self.connect()
            current=Mock(side_effect=[self.time,self.time,self.time+dt.timedelta(seconds=6)])
            with self.assertRaisesRegex(NeoError,"kotak_executor_probe_stale"):self.probe(lease,clock=current)


    def test_wrong_selected_account_blocks_before_the_second_ip_request(self):
        from gb_backend.brokers.kotak.kotak_egress import recheck_bound_account_egress

        with patch(AUTH,return_value=self.login),patch(REQUEST,return_value=self.raw) as req:
            lease=self.connect()
            with self.assertRaisesRegex(NeoError,"kotak_executor_account_changed"):
                recheck_bound_account_egress(lease,self.session,"fixture-consumer",REGISTERED,"ACCOUNT2",
                    clock=lambda:self.time)
        req.assert_called_once()

    def test_executor_candidate_evidence_uses_same_client_before_and_after_review(self):
        from uuid import uuid4
        from gb_backend.execution.kotak_readiness import review_executor_bound_candidate

        result=dict(observed_at=self.time.isoformat(),session_day="2026-12-09",state="review_passed")
        review_path="gb_backend.execution.kotak_readiness.review_flat_limit_candidate"
        def verify(lease):
            return review_executor_bound_candidate(lease,self.session,"fixture-consumer",REGISTERED,
                account_id=uuid4(),account_ucc="ACCOUNT1",observations=[],catalog={},terms={},policy={},
                verify_account=lambda *_:True,clock=lambda:self.time)
        with patch(AUTH,return_value=self.login),patch(REQUEST,return_value=self.raw) as req,patch(
                review_path,return_value=result) as review:
            lease=self.connect()
            checked=verify(lease)
            self.assertEqual([c.args[1:3] for c in req.call_args_list],[("GET",CLIENT_IP_URL)]*3)
            self.assertTrue(all(c.args[0] is self.session for c in req.call_args_list))
            self.assertIs(review.call_args.args[0],self.session)
            self.assertFalse(checked["broker_whitelist_verified"])
            self.assertFalse(checked["execution_eligible"])
            self.assertFalse(checked["live_orders_enabled"])
            result["observed_at"]=(self.time-dt.timedelta(seconds=6)).isoformat()
            with self.assertRaisesRegex(NeoError,"kotak_executor_candidate_stale"):
                verify(lease)

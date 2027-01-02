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


class KotakClaimedTransportTests(unittest.TestCase):
    def test_fixture_order_requires_current_claim_and_independent_operator_proof(self):
        import datetime as dt
        from contextlib import ExitStack
        from ipaddress import IPv4Address
        from types import MappingProxyType
        from uuid import uuid4
        from gb_backend.brokers.common import native_execution
        from gb_backend.brokers.kotak import kotak_egress
        from gb_backend.execution import live_dispatch,live_reconciliation,pg_order_lifecycle
        from gb_backend.workspace import kotak as workspace

        owner,run,attempt,account,claim=(uuid4() for _ in range(5))
        now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        terms=dict(reference="GB0123456789ABCDEF12",symbol="GB-OPTION",exchange="NSE",segment="FNO",
            product="MIS",side="buy",quantity=50,limit_price="100.05",session_day="2026-12-09")
        canonical=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",expiry="2026-12-10",
            strike="25000",option_type="CE",lot_size=50,tick_size="0.05")
        canonical["trading_symbol"]=terms["symbol"]
        mapping=dict(canonical,provider="kotak",instrument_key="321",trading_symbol="KOTAK-OPTION",
            freeze_quantity=500,tick_size_verified=True,master_day=terms["session_day"])
        evidence=dict(run_id=str(run),account_id=str(account),session_day=terms["session_day"],
            observed_at=now.isoformat(),state="review_passed",execution_eligible=False,
            account_risk_digest="digest",risk={"blockers":[]},contract=mapping,
            oldest_broker_observed_at=(now-dt.timedelta(seconds=2)).isoformat(),
            preflight=dict(reference=terms["reference"],instrument_key="321",
                side="buy",quantity=50,limit_price="100.05",
                broker_observed_at=(now-dt.timedelta(seconds=1)).isoformat()))
        current=[now]
        slow_final_binding=[False]
        row=dict(run_id=run,account_id=account,terms=terms,contract=canonical,event_index=0)
        risk=dict(digest="digest",policy=dict(emergency_latched=False))
        session=Mock(trust_env=False,proxies={})
        lease=kotak_egress.ExecutorSession("https://cis.kotaksecurities.com",
            MappingProxyType({"Auth":"fixture","Sid":"fixture"}),
            session,IPv4Address("8.8.8.8"),now.date(),b"fixture",b"fixture")
        @contextmanager
        def database(actor):
            self.assertEqual(actor,owner)
            yield "db"
        cert=Mock(return_value=dict(claim_id=claim,operator_approved=True,broker_whitelist_verified=False,
            authority="entry",permit_until=(now+dt.timedelta(minutes=5)).isoformat()))
        auth=SimpleNamespace(paper_worker_workspace=database,broker_key="fixture",
            kotak_live_execution_enabled=False,certify_kotak_live_attempt=cert)

        def query(_c,sql,/,**p):
            self.assertEqual(p["u"],owner)
            if "kotak_wire_consumptions" in sql:
                return SimpleNamespace(scalar=lambda:p["claim"])
            if "broker_dispatch_claims" in sql:
                self.assertIn("o.outcome IS NULL",sql)
                return SimpleNamespace(scalar=lambda:now if p["claim"]==claim else None)
            if slow_final_binding[0]:current[0]=now+dt.timedelta(seconds=4)
            return SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:
                dict(canonical_account_id="UCC01",envelope=b"envelope")))

        def send(ident=claim):
            return workspace.submit_claimed_kotak_order(auth,owner,run,attempt,account,
                terms,evidence,ident,session=session,lease=lease,registered_ip="8.8.8.8",clock=lambda:current[0])

        with ExitStack() as stack:
            for module,name,settings in (
                (live_dispatch,"live_runtime_available",dict(return_value=True)),
                (live_reconciliation,"_active_execution_provider",dict(return_value="kotak")),
                (pg_order_lifecycle,"read_live_attempt",dict(return_value=row)),
                (pg_order_lifecycle,"require_active_live_run",dict(return_value={})),
                (pg_order_lifecycle,"read_live_run_state",dict(return_value={"pending_bindings":[str(attempt)]})),
                (pg_order_lifecycle,"live_account_risk_scope",dict(return_value=risk)),
                (workspace,"q",dict(side_effect=query)),
                (workspace,"decrypt_token",dict(return_value="fixture-consumer")),
                (kotak_egress,"recheck_bound_account_egress",dict(return_value={"configured_ip_matches":True})),
            ):
                stack.enter_context(patch.object(module,name,**settings))
            wire=stack.enter_context(patch.object(native_execution,"request",return_value={"stat":"Ok","nOrdNo":"MOCK-ACK"}))
            with self.assertRaisesRegex(Denied,"kotak_live_mutations_disabled"):send()
            auth.kotak_live_execution_enabled=True
            with self.assertRaisesRegex(Denied,"kotak_execution_claim_not_current"):send(uuid4())
            with self.assertRaisesRegex(workspace.NeoError,"native_mutation_not_authorized"):send()
            wire.assert_not_called()
            cert.return_value["broker_whitelist_verified"]=True
            self.assertEqual(send()["order_id"],"MOCK-ACK")
            wire.assert_called_once()
            self.assertEqual(wire.call_args.args[1],"POST")
            wire.reset_mock()

            # Aggregate review is only four seconds old, but the oldest
            # broker evidence is six: it cannot reach the native mutation.
            current[0]=now+dt.timedelta(seconds=4)
            with self.assertRaisesRegex(Denied,"kotak_execution_evidence_stale"):send()
            wire.assert_not_called()
            current[0]=now
            def delayed_cert(**_):
                current[0]=now+dt.timedelta(seconds=4)
                return cert.return_value
            cert.side_effect=delayed_cert
            with self.assertRaisesRegex(workspace.NeoError,"native_mutation_not_authorized"):send()
            wire.assert_not_called()
            cert.side_effect=None
            current[0]=now
            def delayed_final_binding(**_):
                slow_final_binding[0]=True
                return cert.return_value
            cert.side_effect=delayed_final_binding
            with self.assertRaisesRegex(workspace.NeoError,"native_mutation_not_authorized"):send()
            wire.assert_not_called()
            cert.side_effect=None
            slow_final_binding[0]=False
            current[0]=now
            oldest=evidence.pop("oldest_broker_observed_at")
            with self.assertRaisesRegex(Denied,"kotak_execution_evidence_stale"):send()
            wire.assert_not_called()
            evidence["oldest_broker_observed_at"]=oldest

            # Certificate passes, but its actual deadline must cover the
            # last-byte handoff after the final database/evidence checks.
            cert.return_value["permit_until"]=(now+dt.timedelta(seconds=8)).isoformat()
            evidence["oldest_broker_observed_at"]=now.isoformat()
            evidence["preflight"]["broker_observed_at"]=now.isoformat()
            cert.side_effect=delayed_final_binding
            with self.assertRaisesRegex(workspace.NeoError,"native_mutation_not_authorized"):send()
            wire.assert_not_called()
            cert.side_effect=None
            slow_final_binding[0]=False
            current[0]=now
            cert.return_value["permit_until"]=(now+dt.timedelta(minutes=5)).isoformat()
            risk["digest"]="changed"
            with self.assertRaisesRegex(Denied,"kotak_execution_risk_changed"):send()
            wire.assert_not_called()


class KotakCancellationRecoveryTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime,timezone
        from ipaddress import IPv4Address
        from types import MappingProxyType
        from uuid import uuid4
        from gb_backend.brokers.kotak.kotak_egress import ExecutorSession

        self.owner,self.run,self.attempt,self.account,self.claim=(uuid4() for _ in range(5))
        self.now=datetime(2026,12,9,5,tzinfo=timezone.utc)
        self.terms=dict(reference="GB0123456789ABCDEF12",symbol="CANONICAL",exchange="NSE",segment="FNO",
            product="MIS",side="buy",quantity=50,limit_price="100.05",session_day="2026-12-09")
        self.order=dict(self.terms,order_id="NEO-ORDER")
        self.canonical=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",expiry="2026-12-10",
            strike="25000",option_type="CE",lot_size=50,tick_size="0.05")
        self.canonical["trading_symbol"]=self.terms["symbol"]
        self.mapping=dict(self.canonical,provider="kotak",instrument_key="321",trading_symbol="NEO-OPTION",
            freeze_quantity=500,tick_size_verified=True,master_day=self.terms["session_day"])
        self.entry=dict(claim_id=str(self.claim),claimed_at=self.now.isoformat(),outcome=None,
            acknowledgement=None,observed_version=1)
        self.row=dict(execution_account_id=self.account,snapshot={"_live_cancel_journal":{str(self.attempt):self.entry}})
        self.observed=dict(account_id=self.account,provider="kotak",terms=self.order,version=1,
            observation=dict(state="accepted",remaining_quantity=50))
        self.session=Mock(trust_env=False,proxies={})
        self.lease=ExecutorSession("https://cis.kotaksecurities.com",MappingProxyType({"Auth":"fixture","Sid":"fixture"}),
            self.session,IPv4Address("8.8.8.8"),self.now.date(),b"fixture",b"fixture")
        self.cert=Mock(return_value=dict(claim_id=self.claim,broker_whitelist_verified=False,operator_approved=True,
            authority="recovery",permit_until=(self.now+__import__("datetime").timedelta(minutes=5)).isoformat()))
        self.auth=SimpleNamespace(paper_worker_workspace=self.database,broker_key="fixture",
            kotak_live_execution_enabled=True,certify_kotak_live_attempt=self.cert,
            kotak_sessions=SimpleNamespace(borrow_verified_worker=Mock(return_value=self.lease),
                verified_worker_valid=Mock(return_value=True)))

    @contextmanager
    def database(self,actor):
        self.assertEqual(actor,self.owner)
        yield "db"

    def common(self,stack):
        from gb_backend.execution import live_dispatch,live_reconciliation,pg_order_lifecycle
        from gb_backend.workspace import kotak
        for m,key,reply in (
            (live_dispatch,"live_runtime_available",True),
            (live_dispatch,"dispatch_state",{"state":"unknown"}),
            (live_reconciliation,"_active_execution_provider","kotak"),
            (pg_order_lifecycle,"_live_run",self.row),
            (pg_order_lifecycle,"require_active_live_run",self.row),
            (pg_order_lifecycle,"read_observed_order",self.observed),
            (pg_order_lifecycle,"read_live_run_state",{"pending_bindings":[str(self.attempt)]}),
            (pg_order_lifecycle,"read_live_attempt",dict(run_id=self.run,account_id=self.account,
                terms=self.terms,contract=self.canonical)),
            (kotak,"q",SimpleNamespace(scalar=lambda:self.claim,mappings=lambda:SimpleNamespace(first=lambda:
                dict(canonical_account_id="UCC1",envelope=b"fixture-envelope")))),
            (kotak,"decrypt_token","fixture-consumer"),
        ):
            stack.enter_context(patch.object(m,key,return_value=reply))
        return kotak

    def test_cancellation_claim_and_exact_observed_version_gate_the_native_request(self):
        from contextlib import ExitStack
        from gb_backend.brokers.common import native_execution
        from gb_backend.brokers.kotak import kotak_egress
        from uuid import uuid4
        with ExitStack() as stack:
            kotak=self.common(stack)
            stack.enter_context(patch.object(kotak_egress,"recheck_bound_account_egress",
                return_value={"configured_ip_matches":True}))
            stack.enter_context(patch.object(native_execution.NativeExecution,"recover",
                return_value={"state":"accepted","remaining_quantity":50}))
            wire=stack.enter_context(patch.object(native_execution,"request",return_value={"stat":"Ok","nOrdNo":"NEO-ORDER"}))
            def cancel(claim=self.claim):
                return kotak.cancel_claimed_kotak_order(self.auth,self.owner,self.run,self.attempt,self.account,self.order,
                    claim,session=self.session,lease=self.lease,registered_ip="8.8.8.8",mapping=self.mapping,clock=lambda:self.now)
            with self.assertRaisesRegex(Denied,"kotak_cancel_claim_not_current"):cancel(uuid4())
            with self.assertRaisesRegex(kotak.NeoError,"native_mutation_not_authorized"):cancel()
            wire.assert_not_called()
            self.cert.return_value["broker_whitelist_verified"]=True
            self.assertEqual(cancel()["order_id"],"NEO-ORDER")
            wire.assert_called_once()
            self.assertTrue(wire.call_args.args[2].endswith("/quick/order/cancel"))
            self.assertEqual(self.cert.call_args.kwargs["action"],"cancel")
            wire.reset_mock()
            self.cert.return_value["permit_until"]=(self.now+__import__("datetime").timedelta(seconds=5)).isoformat()
            with self.assertRaisesRegex(kotak.NeoError,"native_mutation_not_authorized"):cancel()
            wire.assert_not_called()
            self.cert.return_value["permit_until"]=(self.now+__import__("datetime").timedelta(minutes=5)).isoformat()
            self.observed["version"]+=1
            with self.assertRaisesRegex(Denied,"kotak_cancel_binding_unverified"):cancel()
            wire.assert_not_called()

    def test_recovery_reproves_mapping_and_stops_if_the_saved_session_is_revoked(self):
        from contextlib import ExitStack
        from gb_backend.brokers.kotak import kotak_instruments
        from gb_backend.execution import kotak_recovery
        with ExitStack() as stack:
            kotak=self.common(stack)
            stack.enter_context(patch("requests.Session",MagicMock()))
            mapper=stack.enter_context(patch.object(kotak_instruments,"read_strategy_contract_mapping",return_value=self.mapping))
            recover=stack.enter_context(patch.object(kotak_recovery,"recover_saved_kotak_attempt",return_value={"state":"observed"}))
            def read():
                return kotak.recover_kotak_saved_strategy_attempt(self.auth,self.owner,self.run,self.attempt,clock=lambda:self.now)
            self.assertEqual(read()["state"],"observed")
            self.assertEqual(mapper.call_args.kwargs["today"],self.now.date())
            self.assertEqual(recover.call_args.args,(self.auth,self.owner,self.run,self.attempt,self.mapping))
            recover.reset_mock()
            self.auth.kotak_sessions.verified_worker_valid.return_value=False
            with self.assertRaisesRegex(Denied,"stale_or_missing"):read()
            recover.assert_not_called()

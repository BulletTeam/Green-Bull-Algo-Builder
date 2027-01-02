"""Fixture-only checks of real Kotak runtime approval and startup safety."""
import datetime as dt
import json
import tempfile
import unittest
from contextlib import ExitStack,contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from uuid import uuid4

from desk_auth import Denied
from gb_backend.execution import kotak_runtime as runtime


class KotakRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/runtime.FILENAME
        self.owner,self.account,self.strategy,self.run,self.attempt,self.claim=(uuid4() for _ in range(6))
        self.now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.option=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",expiry="2026-12-10",
            strike="25000",option_type="CE",lot_size=50,tick_size="0.05",trading_symbol="GB-SYMBOL")
        self.buy=dict(reference="GB0123456789ABCDEF12",symbol="GB-SYMBOL",exchange="NSE",segment="FNO",product="MIS",
            side="buy",quantity=50,limit_price="100.10",session_day="2026-12-09")
        self.sell=dict(self.buy,side="sell",limit_price="99.90")
        self.document=dict(owner_id=str(self.owner),account_id=str(self.account),strategy_id=str(self.strategy),
            strategy_revision="a"*64,registered_ip="8.8.8.8",approval_source="operator_verified_broker_allowlist",
            broker_whitelist_verified=True,operator_approved=True,approved_at=(self.now-dt.timedelta(seconds=1)).isoformat(),
            expires_at=(self.now+dt.timedelta(minutes=5)).isoformat(),orders=[
                {"option":self.option,"terms":self.buy},{"option":self.option,"terms":self.sell}])
        self.native=dict(provider="kotak",instrument_key="321",trading_symbol="NEO-SYMBOL")
        self.session=Mock(trust_env=True,proxies={})
        self.auth=SimpleNamespace(paper_worker_workspace=self.scope,broker_key="fixture")
        self.runtime=runtime.KotakExecutorRuntime(self.auth,self.tmp.name,
            clock=lambda:self.now,session_factory=lambda:self.session)
        self.addCleanup(self.runtime.close)

    @contextmanager
    def scope(self,actor):
        self.assertEqual(actor,self.owner)
        yield "db"

    def write(self,value=None,mode=0o600):
        self.path.write_text(json.dumps(self.document if value is None else value))
        self.path.chmod(mode)

    def fixture(self,stack):
        from gb_backend.brokers.kotak import kotak_egress,kotak_instruments
        from gb_backend.execution import pg_order_lifecycle
        from gb_backend.workspace import kotak
        stack.enter_context(patch.object(kotak,"_saved_execution_identity",return_value=("FIXTURE-UCC",b"envelope")))
        stack.enter_context(patch("broker_vault.decrypt_profile",return_value=dict(access_token="fixture",mobile="fixture",
            totp_secret="fixture",mpin="fixture",auto_connect=True)))
        stack.enter_context(patch("gb_backend.brokers.groww.groww_auth.totp_code",return_value="111111"))
        session=stack.enter_context(patch.object(kotak_egress,"open_executor_session",
            return_value=SimpleNamespace(base="https://cis.kotaksecurities.com")))
        stack.enter_context(patch.object(kotak_instruments,"read_strategy_contract_mappings",
            return_value={("NSE","GB-SYMBOL"):self.native}))
        stack.enter_context(patch.object(pg_order_lifecycle,"_live_run",return_value={"execution_account_id":self.account}))
        rows=stack.enter_context(patch.object(pg_order_lifecycle,"q",return_value=SimpleNamespace(mappings=lambda:
            SimpleNamespace(first=lambda:dict(strategy_id=self.strategy,strategy_revision="a"*64)))))
        return session,rows

    def test_private_and_fresh_operator_approval_is_required(self):
        with self.assertRaisesRegex(Denied,"kotak_operator_approval_unavailable"):
            runtime.read_operator_approval(self.tmp.name,self.now)
        self.write(mode=0o644)
        with self.assertRaisesRegex(Denied,"kotak_operator_approval_unavailable"):
            runtime.read_operator_approval(self.tmp.name,self.now)
        self.write()
        self.assertEqual(runtime.read_operator_approval(self.tmp.name,self.now)[0]["account_id"],self.account)
        with self.assertRaisesRegex(Denied,"kotak_operator_approval_invalid"):
            runtime.read_operator_approval(self.tmp.name,self.now+dt.timedelta(minutes=6))
        self.write(dict(self.document,orders=self.document["orders"]+[self.document["orders"][0]]))
        with self.assertRaisesRegex(Denied,"kotak_operator_approval_invalid"):
            runtime.read_operator_approval(self.tmp.name,self.now)

    def test_correct_executor_and_independent_entry_and_exit_approval(self):
        self.write()
        with ExitStack() as stack:
            session,rows=self.fixture(stack)
            self.runtime.prime()
            session.assert_called_once()
            self.assertIs(session.call_args.args[0],self.session)
            self.assertFalse(self.session.trust_env)
            self.assertIs(self.runtime.context(self.owner,self.account)["session"],self.session)
            with self.assertRaisesRegex(Denied,"kotak_executor_approval_changed"):
                self.runtime.context(self.owner,uuid4())
            entry=self.runtime.approved_terms(self.owner,self.account,self.run,
                dict(contract=self.option,side="buy",quantity=50))
            exit=self.runtime.approved_terms(self.owner,self.account,self.run,
                dict(contract=self.option,side="sell",quantity=50))
            self.assertNotEqual(entry["reference"],exit["reference"])
            self.assertTrue(entry["reference"].startswith("GBQ"))
            common=dict(owner=self.owner,account=self.account,run_id=self.run,attempt_id=self.attempt,
                claim_id=self.claim,action="submit",contract=self.native,now=self.now,
                egress=dict(configured_ip_matches=True,session_opened_by_this_executor=True))
            self.assertIsNone(self.runtime.certify(**common,evidence={"preflight":{"reference":entry["reference"]}},
                terms=dict(self.sell,limit_price="100")))
            self.assertEqual(self.runtime.certify(**common,evidence={"preflight":{"reference":exit["reference"]}},
                terms=dict(self.sell,limit_price="100"))["claim_id"],self.claim)
            self.assertIsNone(self.runtime.certify(**common,evidence={"preflight":{"reference":exit["reference"]}},
                terms=dict(self.sell,limit_price="99.85")))
            rows.return_value=SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:
                dict(strategy_id=self.strategy,strategy_revision="b"*64)))
            with self.assertRaisesRegex(Denied,"kotak_operator_strategy_not_approved"):
                self.runtime.approved_terms(self.owner,self.account,self.run,dict(contract=self.option,side="buy",quantity=50))
            self.write(dict(self.document,operator_approved=False))
            with self.assertRaisesRegex(Denied,"kotak_operator_approval_invalid"):
                self.runtime.context(self.owner,self.account)
            self.session.request.assert_not_called()

    def test_startup_requires_exact_build_position_proof_before_broker_login(self):
        from gb_backend.web.pg_identity_api import _prepare_kotak_runtime

        auth=SimpleNamespace(live_execution_enabled=True)
        with patch.object(runtime,"KotakExecutorRuntime") as factory:
            self.assertIsNone(_prepare_kotak_runtime(auth,self.tmp.name,{}))
            factory.assert_not_called()
            flags=dict(GB_KOTAK_EXECUTOR_MODE="authorized",GB_KOTAK_MUTATION_CERTIFICATION="operator_verified",
                GB_EXECUTOR_BUILD_REVISION="a"*40)
            installed=factory.return_value
            installed.require_position_release_proof.side_effect=Denied("kotak_position_release_evidence_required")
            with self.assertRaisesRegex(Denied,"kotak_position_release_evidence_required"):
                _prepare_kotak_runtime(auth,self.tmp.name,flags)
            installed.configure_recovery_authority.assert_called_once_with("a"*40)
            installed.prime.assert_not_called()
            installed.close.assert_called_once()
            installed.reset_mock()
            installed.require_position_release_proof.side_effect=None
            _prepare_kotak_runtime(auth,self.tmp.name,dict(flags,GB_KOTAK_EXECUTOR_MODE="verify_only"))
            installed.prime.assert_called_once()
            installed.require_position_release_proof.assert_not_called()
            installed.configure_recovery_authority.assert_not_called()
            self.assertIs(auth.kotak_live_execution_enabled,False)
            self.assertIs(auth.kotak_execution_certified,False)
            installed.reset_mock()
            self.assertIs(_prepare_kotak_runtime(auth,self.tmp.name,flags),installed)
            self.assertEqual([m.args for m in installed.require_position_release_proof.call_args_list],
                [("a"*40,),("a"*40,)])
            self.assertEqual(installed.require_position_release_proof.call_args_list[-1].kwargs,{"primed":True})
            self.assertIs(auth.kotak_execution_certified,True)

    def test_release_proof_is_revision_bound_complete_and_live_only_after_priming(self):
        stamp=dict(source="operator_verified_same_release",build_revision="a"*40,
            verified_at=self.now.isoformat(),proofs=sorted(runtime.RELEASE_PROOFS))
        self.write(dict(self.document,position_lifecycle=stamp))
        self.assertTrue(self.runtime.require_position_release_proof("a"*40))
        with self.assertRaisesRegex(Denied,"kotak_position_release_evidence_required"):
            self.runtime.require_position_release_proof("b"*40)
        with self.assertRaisesRegex(Denied,"kotak_executor_approval_changed"):
            self.runtime.require_position_release_proof("a"*40,primed=True)
        with ExitStack() as stack:
            self.fixture(stack)
            self.runtime.prime()
            self.assertTrue(self.runtime.require_position_release_proof("a"*40,primed=True))
            self.write(dict(self.document,position_lifecycle=dict(stamp,proofs=["entry"])))
            with self.assertRaisesRegex(Denied,"kotak_operator_approval_invalid"):
                self.runtime.require_position_release_proof("a"*40,primed=True)

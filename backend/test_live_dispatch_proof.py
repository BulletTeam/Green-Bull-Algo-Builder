"""Fail-closed execution proof validation; no provider calls or live orders."""
from datetime import datetime,timezone,timedelta
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4
import unittest
from unittest.mock import Mock,patch
from desk_auth import Denied
from gb_backend.execution import live_dispatch as dispatch
from gb_backend.execution.live_dispatch import validate_certified_limit


class LiveDispatchProofTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,4,5,tzinfo=timezone.utc)
        self.account=uuid4()
        self.candidate=dict(contract=dict(trading_symbol="TEST"),side="buy",quantity=1)
        self.ms=int(self.now.timestamp()*1000)
        self.report=dict(account_id=str(self.account),contract=self.candidate["contract"],
            side="buy",quantity=1,margin_pass=True,account_identity_matched=True,
            depth_timestamp_verified=True,account_risk_verified=True,credential_binding="fixture",
            limit_price="100.05",observed_at=self.now.isoformat(),
            depth_source="groww_sdk_market_depth",depth_broker_time_ms=self.ms-10,
            depth_received_time_ms=self.ms)

    def validate(self,**changes):
        return validate_certified_limit(dict(self.report,**changes),self.account,self.candidate,self.now)

    def test_exact_proof_and_strict_order_inputs(self):
        self.assertEqual(self.validate()["limit_price"],"100.05")
        for changes in (dict(quantity=True),dict(quantity=1.0),dict(credential_binding=" "),
                        dict(limit_price=True),dict(limit_price="NaN"),dict(limit_price="1e21"),
                        dict(account_risk_verified=1)):
            with self.subTest(changes=changes),self.assertRaises(Denied):self.validate(**changes)
        for value in (True,1.0,0,-1):
            with self.assertRaises(Denied):
                validate_certified_limit(self.report,self.account,dict(self.candidate,quantity=value),self.now)

    def test_receipt_must_not_be_in_future_or_stale(self):
        for changes in (dict(depth_received_time_ms=self.ms+1),
                        dict(depth_broker_time_ms=self.ms-2001),
                        dict(depth_received_time_ms=self.ms-11),
                        dict(observed_at=(self.now+timedelta(seconds=1)).isoformat())):
            with self.subTest(changes=changes),self.assertRaises(Denied):self.validate(**changes)
        with self.assertRaises(Denied):
            validate_certified_limit(self.report,self.account,self.candidate,self.now.replace(tzinfo=None))


    def test_unsupported_product_cannot_reuse_intraday_margin_proof(self):
        for product in ("NRML","CNC",None,True):
            with self.subTest(product=product),self.assertRaisesRegex(Denied,"execution_preflight_not_certified"):
                validate_certified_limit(self.report,self.account,dict(self.candidate,product=product),self.now)
        self.assertEqual(validate_certified_limit(self.report,self.account,
            dict(self.candidate,product="MIS"),self.now)["product"],"MIS")

    def test_reserved_product_rejected_before_dispatch_claim(self):
        from unittest.mock import patch
        from gb_backend.execution.live_dispatch import _authorize_reserved_submission, _reserved_limit_candidate
        attempt_id,owner,run_id=uuid4(),uuid4(),uuid4()
        terms=dict(segment="FNO",product="MIS",session_day="2026-12-04",side="buy",quantity=1)
        attempt=dict(terms=terms,contract=self.candidate["contract"],account_id=self.account,
            run_id=run_id,event_index=0)
        self.assertEqual(_reserved_limit_candidate(attempt),dict(self.candidate,product="MIS"))
        for segment,product in (("FNO","NRML"),("CASH","MIS"),("CASH","CNC"),("FNO",None)):
            wrong=dict(attempt,terms=dict(terms,segment=segment,product=product))
            with self.subTest(segment=segment,product=product), \
                    patch("gb_backend.execution.live_dispatch.read_live_attempt",return_value=wrong), \
                    patch("gb_backend.execution.pg_order_lifecycle.require_active_live_run"), \
                    patch("gb_backend.execution.live_dispatch.validate_certified_limit") as proof:
                with self.assertRaisesRegex(Denied,"execution_product_not_certified"):
                    _authorize_reserved_submission(object(),owner,attempt_id,self.report,self.now)
                proof.assert_not_called()

class LiveAdapterRoutingTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.attempt,self.run,self.account,self.claim=(uuid4() for _ in range(5))
        self.now=datetime(2026,12,9,5,tzinfo=timezone.utc)
        self.row=dict(account_id=self.account,run_id=self.run)
        self.route=dict(execution_account_id=self.account,provider="kotak",route_binding={
            "execution_account_id":str(self.account),
            "providers":{"data_account_id":"groww","execution_account_id":"kotak"}})
        self.auth=SimpleNamespace(paper_worker_workspace=self.workspace)
        self.adapter=SimpleNamespace(clock=lambda:self.now,submit_after_claim=Mock(return_value="submitted"),
            cancel_after_claim=Mock(return_value="cancelled"),permit_submit=Mock(),permit_cancel=Mock())
        self.kotak=Mock(return_value=self.adapter)
        self.groww=Mock()

    @contextmanager
    def workspace(self,owner):
        self.assertEqual(owner,self.owner)
        yield "tenant-db"

    def query(self,c,sql,**params):
        self.assertEqual(params,{"u":self.owner,"r":self.run})
        return SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:self.route))

    def submit_once(self,workspace,owner,attempt,send,clock,*,authorize,pass_claim):
        self.assertIs(pass_claim,True)
        self.assertEqual(attempt,self.attempt)
        with workspace(owner) as c:authorize(c,clock())
        return send(owner,self.account,{"reference":"fixture"},self.claim)

    def cancel_once(self,workspace,owner,attempt,send,clock,*,authorize,purpose,pass_claim):
        self.assertIs(pass_claim,True)
        self.assertEqual(attempt,self.attempt)
        self.assertEqual(purpose,"cancel")
        with workspace(owner) as c:authorize(c,clock())
        return send(owner,self.account,{"order_id":"fixture"},self.claim)

    def test_same_journals_select_execution_adapter_not_data_broker(self):
        with patch.object(dispatch,"live_runtime_available",return_value=True),patch.object(
            dispatch,"read_live_attempt",return_value=self.row),patch.object(dispatch,"q",side_effect=self.query),patch.object(
            dispatch,"_ACTIVE_EXECUTION_ADAPTERS",{"groww":self.groww,"kotak":self.kotak}),patch.object(
            dispatch,"_dispatch_once",side_effect=self.submit_once),patch.object(dispatch,"_cancel_once",side_effect=self.cancel_once):
            self.assertEqual(dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt,report={"x":1}),"submitted")
            self.assertEqual(dispatch.cancel_reserved_live_attempt(self.auth,self.owner,self.attempt),"cancelled")
        self.groww.assert_not_called()
        self.kotak.assert_called_with(self.auth,self.owner,self.attempt)
        self.adapter.permit_submit.assert_called_once_with("tenant-db",self.now,{"x":1})
        self.adapter.permit_cancel.assert_called_once_with("tenant-db",self.now)
        self.adapter.submit_after_claim.assert_called_once_with(self.owner,self.account,{"reference":"fixture"},{"x":1},self.claim)
        self.adapter.cancel_after_claim.assert_called_once_with(self.owner,self.account,{"order_id":"fixture"},self.claim)

    def test_default_rejects_an_uncertified_selected_broker_without_fallback(self):
        with patch.object(dispatch,"live_runtime_available",return_value=True),patch.object(
            dispatch,"read_live_attempt",return_value=self.row),patch.object(dispatch,"q",side_effect=self.query),patch.object(
            dispatch,"_dispatch_once") as journal:
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt)
            journal.assert_not_called()

    def test_account_or_route_change_between_resolution_and_claim_stops_send(self):
        def change(workspace,owner,attempt,send,clock,*,authorize,pass_claim):
            self.route["execution_account_id"]=uuid4()
            return self.submit_once(workspace,owner,attempt,send,clock,authorize=authorize,pass_claim=pass_claim)
        with patch.object(dispatch,"live_runtime_available",return_value=True),patch.object(
            dispatch,"read_live_attempt",return_value=self.row),patch.object(dispatch,"q",side_effect=self.query),patch.object(
            dispatch,"_ACTIVE_EXECUTION_ADAPTERS",{"kotak":self.kotak}),patch.object(
            dispatch,"_dispatch_once",side_effect=change):
            with self.assertRaisesRegex(Denied,"execution_account_changed"):
                dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt)
        self.adapter.submit_after_claim.assert_not_called()

    def test_adapter_without_claim_aware_transport_cannot_prepare_an_order(self):
        self.adapter.submit_after_claim=None
        self.adapter.cancel_after_claim=None
        with patch.object(dispatch,"live_runtime_available",return_value=True),patch.object(
                dispatch,"_select_active_execution_adapter",return_value=((self.account,"kotak"),self.adapter)),patch.object(
                dispatch,"_dispatch_once") as dispatch_once,patch.object(dispatch,"_cancel_once") as cancel_once:
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt)
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                dispatch.cancel_reserved_live_attempt(self.auth,self.owner,self.attempt)
        dispatch_once.assert_not_called()
        cancel_once.assert_not_called()

    def test_existing_global_live_gate_still_stops_before_any_router_access(self):
        with patch.object(dispatch,"live_runtime_available",return_value=False),patch.object(
            dispatch,"read_live_attempt") as read:
            with self.assertRaisesRegex(Denied,"live_mutations_disabled"):
                dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt)
            with self.assertRaisesRegex(Denied,"live_mutations_disabled"):
                dispatch.cancel_reserved_live_attempt(self.auth,self.owner,self.attempt)
        read.assert_not_called()


class SharedOrderTermsTests(unittest.TestCase):
    def setUp(self):
        self.terms=dict(reference="GB-123456",symbol="NIFTY17DEC25000CE",exchange="NSE",
            segment="FNO",product="MIS",side="buy",quantity=75,limit_price="100.050000",
            session_day="2026-12-08")
        self.ack=dict(reference=self.terms["reference"],order_id="order_123",broker_status="ACCEPTED",
            state="awaiting_reconciliation",confirmed_fill=False,execution_eligible=False)

    def test_ledger_dispatch_and_adapters_use_one_canonical_term_contract(self):
        from gb_backend.execution import order_intents,pg_order_lifecycle
        from gb_backend.brokers.common import native_execution
        from groww_readonly import execution_binding as groww_binding
        from kotak_readonly import NeoError

        self.assertIs(dispatch.execution_binding,order_intents.execution_binding)
        self.assertIs(pg_order_lifecycle.execution_binding,order_intents.execution_binding)
        bound=dict(self.terms,order_id=self.ack["order_id"])
        canonical=order_intents.execution_binding(bound)
        self.assertEqual(canonical["limit_price"],"100.05")
        for bind in (native_execution.execution_binding,groww_binding):
            self.assertEqual(bind(bound),canonical)
            for bad in (dict(bound,quantity=True),dict(bound,limit_price="NaN"),
                        dict(bound,order_id="unknown / id"),dict(bound,session_day="20261208")):
                with self.subTest(bad=bad):
                    with self.assertRaises(order_intents.ExecutionTermsError) as core:
                        order_intents.execution_binding(bad)
                    with self.assertRaises(NeoError) as wire:
                        bind(bad)
                    self.assertEqual(str(core.exception),str(wire.exception))

    def test_acknowledgement_is_not_a_fill_or_an_execution_permit(self):
        self.assertEqual(dispatch.normalize_ack(self.terms,self.ack),self.ack)
        for bad in (dict(self.ack,confirmed_fill=True),dict(self.ack,execution_eligible=True),
                    dict(self.ack,order_id="different / shape"),dict(self.ack,reference="GB-999999")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                dispatch.normalize_ack(self.terms,bad)

    def test_timeout_does_not_call_either_transport_twice(self):
        owner,account,attempt=(uuid4() for _ in range(3))
        for is_cancel,service,claim,outcome,projection,bound in (
            (False,dispatch._dispatch_once,"claim_dispatch","record_dispatch_outcome",
             "dispatch_state",self.terms),
            (True,dispatch._cancel_once,"claim_cancel","record_cancel_outcome",
             "read_cancel_state",dict(self.terms,order_id=self.ack["order_id"])),
        ):
            @contextmanager
            def workspace(actual_owner):
                self.assertEqual(actual_owner,owner)
                yield "db"
            send=Mock(side_effect=TimeoutError("ambiguous response"))
            now=lambda:datetime(2026,12,8,5,tzinfo=timezone.utc)
            with self.subTest(cancel=is_cancel),patch.object(dispatch,claim,side_effect=[
                    dict(account_id=account,terms=bound),Denied("already_claimed")]),patch.object(
                    dispatch,outcome) as persist,patch.object(dispatch,projection,return_value="unknown"):
                self.assertEqual(service(workspace,owner,attempt,send,now),"unknown")
                with self.assertRaisesRegex(Denied,"already_claimed"):
                    service(workspace,owner,attempt,send,now)
                send.assert_called_once_with(owner,account,bound)
                persist.assert_called_once()
                self.assertIsNone(persist.call_args.args[-1])


if __name__=="__main__":unittest.main()

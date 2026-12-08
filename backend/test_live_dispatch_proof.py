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


class LiveAdapterRoutingTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.attempt,self.run,self.account=(uuid4() for _ in range(4))
        self.now=datetime(2026,12,9,5,tzinfo=timezone.utc)
        self.row=dict(account_id=self.account,run_id=self.run)
        self.route=dict(execution_account_id=self.account,provider="kotak",route_binding={
            "execution_account_id":str(self.account),
            "providers":{"data_account_id":"groww","execution_account_id":"kotak"}})
        self.auth=SimpleNamespace(paper_worker_workspace=self.workspace)
        self.adapter=SimpleNamespace(clock=lambda:self.now,submit=Mock(return_value="submitted"),
            cancel=Mock(return_value="cancelled"),permit_submit=Mock(),permit_cancel=Mock())
        self.kotak=Mock(return_value=self.adapter)
        self.groww=Mock()

    @contextmanager
    def workspace(self,owner):
        self.assertEqual(owner,self.owner)
        yield "tenant-db"

    def query(self,c,sql,**params):
        self.assertEqual(params,{"u":self.owner,"r":self.run})
        return SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:self.route))

    def submit_once(self,workspace,owner,attempt,send,clock,*,authorize):
        self.assertEqual(attempt,self.attempt)
        with workspace(owner) as c:authorize(c,clock())
        return send(owner,self.account,{"reference":"fixture"})

    def cancel_once(self,workspace,owner,attempt,send,clock,*,authorize,purpose):
        self.assertEqual(attempt,self.attempt)
        self.assertEqual(purpose,"cancel")
        with workspace(owner) as c:authorize(c,clock())
        return send(owner,self.account,{"order_id":"fixture"})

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
        self.adapter.submit.assert_called_once_with(self.owner,self.account,{"reference":"fixture"},{"x":1})
        self.adapter.cancel.assert_called_once_with(self.owner,self.account,{"order_id":"fixture"})

    def test_default_rejects_an_uncertified_selected_broker_without_fallback(self):
        with patch.object(dispatch,"live_runtime_available",return_value=True),patch.object(
            dispatch,"read_live_attempt",return_value=self.row),patch.object(dispatch,"q",side_effect=self.query),patch.object(
            dispatch,"_dispatch_once") as journal:
            with self.assertRaisesRegex(Denied,"live_provider_not_certified"):
                dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt)
            journal.assert_not_called()

    def test_account_or_route_change_between_resolution_and_claim_stops_send(self):
        def change(workspace,owner,attempt,send,clock,*,authorize):
            self.route["execution_account_id"]=uuid4()
            return self.submit_once(workspace,owner,attempt,send,clock,authorize=authorize)
        with patch.object(dispatch,"live_runtime_available",return_value=True),patch.object(
            dispatch,"read_live_attempt",return_value=self.row),patch.object(dispatch,"q",side_effect=self.query),patch.object(
            dispatch,"_ACTIVE_EXECUTION_ADAPTERS",{"kotak":self.kotak}),patch.object(
            dispatch,"_dispatch_once",side_effect=change):
            with self.assertRaisesRegex(Denied,"execution_account_changed"):
                dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt)
        self.adapter.submit.assert_not_called()

    def test_existing_global_live_gate_still_stops_before_any_router_access(self):
        with patch.object(dispatch,"live_runtime_available",return_value=False),patch.object(
            dispatch,"read_live_attempt") as read:
            with self.assertRaisesRegex(Denied,"live_mutations_disabled"):
                dispatch.submit_reserved_live_attempt(self.auth,self.owner,self.attempt)
            with self.assertRaisesRegex(Denied,"live_mutations_disabled"):
                dispatch.cancel_reserved_live_attempt(self.auth,self.owner,self.attempt)
        read.assert_not_called()


if __name__=="__main__":unittest.main()

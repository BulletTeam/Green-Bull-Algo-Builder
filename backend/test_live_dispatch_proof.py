"""Fail-closed execution proof validation; no provider calls or live orders."""
from datetime import datetime,timezone,timedelta
from uuid import uuid4
import unittest
from desk_auth import Denied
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


if __name__=="__main__":unittest.main()

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch, Mock
from uuid import uuid4

from desk_auth import Denied
from gb_backend.execution import live_dispatch as dispatch


class DispatchFence(unittest.TestCase):
    def setUp(self):
        self.owner,self.attempt,self.account,self.claim= (uuid4() for _ in range(4))
        self.now=datetime(2026,12,4,5,tzinfo=timezone.utc)

    def test_claim_id_is_carried_only_after_durable_transaction(self):
        events=[]
        @contextmanager
        def workspace(owner):
            self.assertEqual(owner,self.owner)
            yield object()
            events.append("commit")
        def submit(owner,account,terms,claim_id):
            self.assertEqual((owner,account,claim_id),(self.owner,self.account,self.claim))
            self.assertEqual(events,["commit"])
            return {"fixture":True}
        with patch.object(dispatch,"uuid4",return_value=self.claim),\
             patch.object(dispatch,"claim_dispatch",return_value=dict(account_id=self.account,terms={})),\
             patch.object(dispatch,"normalize_ack",side_effect=lambda _,a:a),\
             patch.object(dispatch,"record_dispatch_outcome") as outcome,\
             patch.object(dispatch,"dispatch_state",return_value={"state":"acknowledged"}):
            self.assertEqual(dispatch._dispatch_once(workspace,self.owner,self.attempt,submit,lambda:self.now,
                            pass_claim=True)["state"],"acknowledged")
            self.assertEqual(outcome.call_args.args[-2:],(self.claim,{"fixture":True}))

    def test_existing_claim_is_not_generic_transport_authority(self):
        q=Mock()
        q.return_value.scalar.return_value=self.claim
        with patch.object(dispatch,"q",q),self.assertRaisesRegex(Denied,"dispatch_claim_mismatch"):
            dispatch._require_submit_claim(None,self.owner,self.attempt,uuid4())
        with patch.object(dispatch,"q",q):
            dispatch._require_submit_claim(None,self.owner,self.attempt,self.claim)

    def test_stress_checks_only_increasing_risk_and_never_submit(self):
        report={"stress_evidence":None}
        attempt=dict(account_id=self.account,event_index=0,contract=dict(exchange="NSE",underlying_symbol="NIFTY"))
        with patch.object(dispatch,"q") as q:
            q.return_value.mappings.return_value.first.return_value=dict(mode="block_new_orders",authorized=True)
            with self.assertRaisesRegex(Denied,"stress_evidence_unavailable"):
                dispatch._authorize_entry_stress(None,self.owner,attempt,report,self.now)
            q.reset_mock()
            dispatch._authorize_entry_stress(None,self.owner,dict(attempt,event_index=1),report,self.now)
            q.assert_not_called()

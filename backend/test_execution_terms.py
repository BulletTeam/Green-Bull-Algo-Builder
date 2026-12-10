import unittest
from copy import deepcopy
from uuid import uuid4
from gb_backend.execution.order_intents import execution_binding, reconcile_order_observation


class ExecutionTermsTests(unittest.TestCase):
    def setUp(self):
        self.account=uuid4()
        self.terms=dict(reference="GB0123456789ABCDEF12",order_id="OID",symbol="TESTCE",
                        exchange="NSE",segment="FNO",product="MIS",side="buy",
                        quantity=100,limit_price="100.05",session_day="2026-12-04")
        self.obs=dict(source="kotak_order_trade_observation",account_ucc_matched=True,account_id=str(self.account),
                      order_id="OID",reference=self.terms["reference"],order_binding=self.terms,
                      broker_status="OPEN",state="accepted",quantity=100,filled_quantity=0,
                      remaining_quantity=100,filled_notional="0",fills=[],
                      observed_at="2026-12-04T05:01:00+00:00",atomic_snapshot=False,
                      execution_eligible=False,live_orders_enabled=False)

    def test_provider_neutral_canonical_binding_keeps_immutable_identity(self):
        self.assertEqual(execution_binding(dict(self.terms,limit_price="100.0500",quantity="100")),self.terms)
        for bad in (dict(self.terms,quantity=True),dict(self.terms,session_day="20261204"),
                    dict(self.terms,account_id=str(self.account)),dict(self.terms,limit_price="NaN")):
            with self.assertRaises(ValueError):
                execution_binding(bad)

    def test_noncanonical_terms_and_notional_fail_closed(self):
        bad=dict(self.terms,symbol="../OTHER")
        with self.assertRaisesRegex(ValueError,"binding"):
            reconcile_order_observation(bad,self.account,dict(self.obs,order_binding=bad),provider="kotak")
        with self.assertRaisesRegex(ValueError,"notional"):
            reconcile_order_observation(self.terms,self.account,dict(self.obs,filled_notional="not verified"),provider="kotak")

    def test_fills_for_two_exchange_orders_cannot_be_joined(self):
        o=deepcopy(self.obs)
        o.update(broker_status="COMPLETE",state="filled",filled_quantity=100,remaining_quantity=0,filled_notional="10000")
        o["fills"]=[dict(fill_id=f"F{x}",exchange_trade_id=f"TRADE{x}",exchange_order_id=f"EX{x}",
                         quantity=50,price="100",timestamp=f"2026-12-04T05:00:0{x}+00:00") for x in (1,2)]
        with self.assertRaisesRegex(ValueError,"exchange order identity"):
            reconcile_order_observation(self.terms,self.account,o,provider="kotak")
        o["fills"][1]["exchange_order_id"]="EX1"
        self.assertEqual(reconcile_order_observation(self.terms,self.account,o,provider="kotak"),o)

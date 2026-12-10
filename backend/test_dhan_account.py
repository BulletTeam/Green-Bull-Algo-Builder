import unittest
from datetime import datetime,timezone
from unittest.mock import Mock,patch
from uuid import uuid4
from gb_backend.brokers.dhan.dhan_account import DhanAccount,NeoError,BASE

MOD="gb_backend.brokers.dhan.dhan_account"

class DhanAccountTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.account=uuid4(),uuid4()
        self.client=DhanAccount(Mock(),self.owner,self.account,"TEST","fixture-secret",
                                 clock=lambda:datetime(2026,12,4,tzinfo=timezone.utc))
        self.profile={"dhanClientId":"TEST"}
        self.holding={"exchange":"ALL","tradingSymbol":"TEST","securityId":"123",
                      "isin":"INE000A01001","totalQty":4,"avgCostPrice":"10.05"}
        self.limits={"dhanClientId":"TEST","availabelBalance":"1000.25"}

    def test_snapshot_exact_scope_and_readonly_paths(self):
        with patch(MOD+".request",side_effect=[self.profile,[self.holding],[],[],[],self.limits,self.profile]) as call:
            result=self.client.snapshot()
        self.assertEqual(result["account_id"],str(self.account))
        self.assertTrue(result["complete"])
        self.assertEqual(result["reports"]["holdings"]["data"][0]["average_price"],"10.05")
        self.assertEqual(result["reports"]["limits"]["data"]["available_balance"],"1000.25")
        self.assertIsNone(result["reports"]["limits"]["data"]["collateral"])
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["live_orders_enabled"])
        self.assertNotIn("fixture-secret",str(result))
        self.assertEqual([c.args[1] for c in call.call_args_list],["GET"]*7)
        self.assertEqual([c.args[2] for c in call.call_args_list],
                         [BASE+x for x in ("/profile","/holdings","/positions","/orders","/trades","/fundlimit","/profile")])

    def test_wrong_account_never_exposes_partial_report(self):
        for responses in ([{"dhanClientId":"OTHER"}],
                          [self.profile,[],[],[],[],self.limits,{"dhanClientId":"OTHER"}],
                          [self.profile,[],[{"dhanClientId":"OTHER"}]]):
            with patch(MOD+".request",side_effect=responses):
                with self.assertRaisesRegex(NeoError,"account_mismatch"):self.client.snapshot()

    def test_partial_and_rate_limit_are_not_empty_success(self):
        with patch(MOD+".request",side_effect=[self.profile,[self.holding,self.holding],
                                              NeoError("rate_limited"),self.profile]) as call:
            result=self.client.snapshot()
        self.assertFalse(result["complete"])
        self.assertEqual(result["reports"]["holdings"]["state"],"unavailable")
        self.assertIsNone(result["reports"]["holdings"]["data"])
        self.assertEqual(result["reports"]["positions"]["reason"],"rate_limited")
        self.assertEqual(result["reports"]["orders"]["reason"],"skipped_after_broker_failure")
        self.assertEqual(call.call_count,4)

    def test_recovery_reuses_existing_native_adapter_without_authorization(self):
        with patch(MOD+".native_contract",return_value={"fixture":1}) as mapping, \
             patch(MOD+".NativeExecution") as native:
            native.return_value.recover.return_value={"execution_eligible":False,"live_orders_enabled":False}
            result=self.client.recover_order({"reference":"fixture"},{},{})
            mapping.assert_called_once_with("dhan",{}, {})
            self.assertNotIn("authorize",native.call_args.kwargs)
            native.return_value.recover.assert_called_once_with({"reference":"fixture"},{"fixture":1},None)
            native.return_value.submit.assert_not_called()
            native.return_value.cancel.assert_not_called()
            self.assertEqual(result["account_id"],str(self.account))
            self.assertFalse(result["execution_eligible"])

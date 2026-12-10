import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from gb_backend.execution.execution_safety import (
    stress_entry_boundary, valid_contract_price, valid_contract_size,
)


class ExecutionStressBoundary(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,4,5,tzinfo=timezone.utc)
        self.owner,self.account=map(str,(uuid4(),uuid4()))
        self.policy=dict(mode="block_new_orders",authorized=True)
        self.context=dict(owner=self.owner,account=self.account,instrument="NIFTY",
                          sector="NSE_INDEX",market="NSE",now=self.now,increasing=True)
        self.fact=dict(owner=self.owner,account=self.account,scope="instrument",scope_key="NIFTY",
                       state="critical",direction="up",observed_at=self.now.isoformat(),verified=True)

    def decision(self,policy=None,fact=None,**ctx):
        return stress_entry_boundary(policy,fact,**dict(self.context,**ctx))

    def test_alert_only_and_narrow_blocking(self):
        self.assertEqual(self.decision(fact=self.fact)["state"],"critical")
        self.assertEqual(self.decision(fact=self.fact)["blockers"],[])
        self.assertEqual(self.decision(self.policy,self.fact)["blockers"],["stress_protection_block"])
        self.assertFalse(self.decision(self.policy,self.fact)["execution_eligible"])
        self.assertEqual(self.decision(self.policy,self.fact,increasing=False)["blockers"],[])
        for scope,key in (("market","NSE"),("sector","NSE_INDEX"),("account",self.account)):
            self.assertEqual(self.decision(self.policy,dict(self.fact,scope=scope,scope_key=key))["state"],"critical")

    def test_cross_account_future_and_missing_data_not_market_stress(self):
        for fact in (None,dict(self.fact,account=str(uuid4())),dict(self.fact,scope_key="OTHER"),
                     dict(self.fact,observed_at=(self.now-timedelta(seconds=301)).isoformat()),
                     dict(self.fact,observed_at=(self.now+timedelta(seconds=1)).isoformat()),
                     dict(self.fact,state="feed_gap")):
            result=self.decision(self.policy,fact)
            self.assertEqual(result["state"],"unavailable")
            self.assertEqual(result["blockers"],["stress_evidence_unavailable"])
        self.assertEqual(self.decision(self.policy,dict(self.fact,state="normal",direction=None))["blockers"],[])

    def test_grid_and_provider_size_are_exact(self):
        self.assertTrue(valid_contract_size(100,50,freeze_quantity=100))
        self.assertFalse(valid_contract_size(150,50,freeze_quantity=100))
        self.assertFalse(valid_contract_size(True,1))
        self.assertTrue(valid_contract_price(Decimal("100.15"),Decimal(".05")))
        self.assertFalse(valid_contract_price(Decimal("100.149999"),Decimal(".05")))
        self.assertFalse(valid_contract_price(Decimal("NaN"),Decimal(".05")))

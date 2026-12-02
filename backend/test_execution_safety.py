import unittest
from decimal import Decimal
from execution_safety import assess,describe

class Tests(unittest.TestCase):
    def test_default_fails_closed(self):
        r=assess(describe(None),1,Decimal("1"))
        self.assertEqual(r["policy_blockers"],["risk_limits_unconfigured"])
        self.assertFalse(r["execution_eligible"])
    def test_exact_boundary(self):
        p={"max_quantity":2,"max_gross":"10.125","emergency_latched":False}
        self.assertTrue(assess(p,2,Decimal("10.125"))["configured_limits_pass"])
        self.assertFalse(assess(p,2,Decimal("10.125"))["execution_eligible"])
        self.assertEqual(assess(p,3,Decimal("10.126"))["policy_blockers"],
                         ["quantity_limit_exceeded","gross_limit_exceeded"])
    def test_latch_overrides_limits(self):
        p={"max_quantity":2,"max_gross":"10","emergency_latched":True}
        self.assertEqual(assess(p,1,Decimal("1"))["policy_blockers"],["emergency_latched"])

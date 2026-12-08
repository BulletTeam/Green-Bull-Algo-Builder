"""Archived quantity and date-scope regression checks."""
from unittest import TestCase
from gb_backend.database.derivative_quality import actual_count,summarize


class DerivativeQualityScopeTests(TestCase):
    def test_exact_counts_and_legacy_ambiguity(self):
        self.assertEqual(actual_count(dict(volume="9007199254740993",volume_zero_ambiguous=False),"volume"),9007199254740993)
        self.assertEqual(actual_count(dict(oi=0,oi_zero_ambiguous=False),"oi"),0)
        self.assertIsNone(actual_count(dict(oi="0",oi_zero_ambiguous=True),"oi"))
        self.assertIsNone(actual_count(dict(oi=None,oi_zero_ambiguous=False),"oi"))
        for value,ambiguous in [(True,False),(1.9,False),("1.0",False),(-1,False),(2**63,False),(1,True),(None,True),(0,1)]:
            with self.subTest(value=value,ambiguous=ambiguous),self.assertRaises(ValueError):
                actual_count(dict(oi=value,oi_zero_ambiguous=ambiguous),"oi")

    def test_scope_must_include_every_observation(self):
        for dates,rows in [([],[]),(["2025-01-01"]*2,[]),(["2025-01-02","2025-01-01"],[]),
                           (["2025-01-01"],[dict(trade_day="2025-01-02")])]:
            with self.subTest(dates=dates),self.assertRaises(ValueError):
                summarize({},dates,rows,{})

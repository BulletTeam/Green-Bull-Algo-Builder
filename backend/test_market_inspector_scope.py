"""Exact-day scope regressions for the central market inspection reader."""
from unittest import TestCase
from gb_backend.database.market_inspector import equity_report,index_day


class InspectorScopeTests(TestCase):
    def test_equity_scope_and_unknown_calendar(self):
        day="2025-01-03"
        member=dict(observed_day=day,active=True,listed_on=None)
        observation=dict(day=day,provider="yahoo",volume=None)
        report=equity_report({},[day],{},{day:member},{day:observation})
        self.assertEqual(report["observed_days"],1)
        self.assertEqual(report["unknown_volume_days"],1)
        self.assertEqual(report["days"][0]["state"],"observed_calendar_unknown")
        for dates,members,rows in [([day,day],{},{}),([day,"2025-01-05"],{},{}),
                                   ([day],{"2025-01-02":member},{}),
                                   ([day],{day:dict(member,active=1)},{}),
                                   ([day],{},{day:dict(observation,day="2025-01-04")}),
                                   ([day],{},{day:dict(observation,provider="other")})]:
            with self.subTest(dates=dates,members=members,rows=rows),self.assertRaises(ValueError):
                equity_report({},dates,{},members,rows)

    def test_index_counts_preserve_missing_and_zero_volume(self):
        rows=[dict(minute=555,volume=None),dict(minute=556,volume=0)]
        report=index_day("N50","2025-01-03",{},rows)
        self.assertEqual(report["unknown_volume_minutes"],1)
        self.assertEqual(report["zero_volume_minutes"],1)
        self.assertIsNone(report["expected_minutes"])
        self.assertEqual(report["observed_ranges"],[[555,557]])
        for row in (dict(minute=True,volume=0),dict(minute=-1,volume=0),
                    dict(minute=1440,volume=0),dict(minute=557,volume=-1),
                    dict(minute=557,volume=True),dict(minute=555,volume=1)):
            with self.subTest(row=row),self.assertRaises(ValueError):
                index_day("N50","2025-01-03",{},[*rows,row])

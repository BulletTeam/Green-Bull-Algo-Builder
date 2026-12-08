"""Regression tests for raw-source validation and time-sensitive coverage."""
import copy
import datetime as dt
import json
import unittest

from event_ingest import parse_snapshot
from gb_backend.database.reference_event_plans import validate_event_plan, coverage_at


class ReferenceEventPlanTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 11, 28, tzinfo=dt.timezone.utc)
        self.stamp = '2026-11-26T12:00:00+05:30'
        self.isin = 'INE000A01001'
        self.plan = dict(version=1, isin=self.isin, captured_at=self.now.isoformat(),
                         coverage=dict(earnings_history='missing', calendar='available', announcements='missing'),
                         observations=parse_snapshot(self.isin, 'calendar', '2026-11-26', 'yahoo',
                             json.dumps({'Earnings Date':['2026-12-10','2026-12-12'],
                                         'Ex-Dividend Date':'2026-12-03'}),
                             self.stamp, now=self.now))

    def validate(self, plan):
        return validate_event_plan(plan, now=self.now)

    def test_exact_raw_replay_and_dates(self):
        digest = self.validate(self.plan)
        self.assertEqual(len(digest), 64)
        self.assertEqual(digest, self.validate(copy.deepcopy(self.plan)))
        for field, value in [('event_day','2026-12-11'), ('category','announcement'),
                             ('date_kind','published'), ('evidence_digest','0'*64),
                             ('raw_payload','{}')]:
            altered = copy.deepcopy(self.plan)
            altered['observations'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(altered)

    def test_missing_duplicate_and_unsupported_coverage(self):
        for observations in [self.plan['observations'][:1],
                             self.plan['observations']*2, []]:
            altered = dict(self.plan, observations=observations)
            with self.assertRaises(ValueError):
                self.validate(altered)
        with self.assertRaises(ValueError):
            self.validate(dict(self.plan, coverage=dict(self.plan['coverage'], announcements='available')))
        self.assertEqual(coverage_at('available',self.now,self.now,now=self.now), 'available')
        self.assertEqual(coverage_at('available',self.now-dt.timedelta(days=7),self.now,now=self.now),'stale')
        self.assertEqual(coverage_at('available',None,self.now,now=self.now),'missing')
        self.assertEqual(coverage_at('failed',self.now,self.now,now=self.now),'failed')
        self.assertEqual(coverage_at('missing',self.now,self.now,now=self.now),'missing')


if __name__ == '__main__':
    unittest.main()

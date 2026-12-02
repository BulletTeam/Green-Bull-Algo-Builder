import unittest
from observation_gaps import ObservationGaps

T = 1796200000000


class Tests(unittest.TestCase):
    def test_no_gap_for_adjacent_buckets(self):
        g = ObservationGaps(1000)
        for t in (T, T+1, T+1000):
            g.observe(1,t)
        self.assertEqual(g.snapshot()['count'],0)
        self.assertFalse(g.snapshot()['continuity_verified'])

    def test_missing_buckets_not_missing_trades(self):
        g = ObservationGaps(1000)
        g.observe(1,T+900);g.observe(1,T+4000)
        row = g.snapshot()['items'][0]
        self.assertEqual(row['unobserved_buckets'],3)
        self.assertEqual(row['reason'],'unobserved_buckets')
        self.assertFalse(g.snapshot()['backfill_applied'])

    def test_reconnect_same_bucket_and_clock_regression(self):
        g = ObservationGaps(1000)
        g.observe(1,T+500);g.observe(2,T+600);g.observe(3,T+400)
        rows = g.snapshot()['items']
        self.assertEqual(rows[0]['reason'],'reconnect')
        self.assertEqual(rows[0]['unobserved_buckets'],0)
        self.assertTrue(rows[1]['clock_regression'])
        self.assertIsNone(rows[1]['unobserved_buckets'])

    def test_bounded_copy(self):
        g = ObservationGaps(1000,limit=2)
        for gen in range(1,5):g.observe(gen,T)
        report=g.snapshot()
        self.assertEqual(report['count'],3)
        self.assertTrue(report['truncated'])
        report['items'][0]['reason']='changed'
        self.assertEqual(g.snapshot()['items'][0]['reason'],'reconnect')

    def test_order_and_type(self):
        g = ObservationGaps(1000);g.observe(2,T)
        for gen,t in ((1,T),(2,T-1),(True,T),(2,True)):
            with self.assertRaises(ValueError):g.observe(gen,t)
        self.assertEqual(g.snapshot()['count'],0)

if __name__=='__main__':unittest.main()

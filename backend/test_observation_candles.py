import unittest
from observation_candles import ObservationCandles

T=1796200000000


def row(t,p='100'):
    return dict(source='s',segment='e',token='t',broker_time_ms=t,ltp=p,execution_eligible=False)


class SessionTests(unittest.TestCase):
    def test_session_alignment_gap_and_clipped_final_bar(self):
        start=T+123000
        end=start+750000
        c=ObservationCandles('s','e','t',300,session_bounds=lambda _: (start,end))
        self.assertIsNone(c.push(row(start+1000)))
        c.push(row(start+2000,'105'))
        closed=c.push(row(start+601000,'90'))
        self.assertEqual((closed['start_ms'],closed['high'],closed['last_observed_ms']), (start,'105',start+2000))
        now=c.snapshot()
        self.assertEqual((now['start_ms'],now['end_ms'],now['unobserved_buckets_before']), (start+600000,end,1))
        self.assertFalse(now['execution_eligible'])
        self.assertIsNone(now['volume'])
        with self.assertRaises(ValueError):c.push(row(end))
        self.assertEqual(c.snapshot(),now)

    def test_session_transition_does_not_count_overnight_as_missing_buckets(self):
        first=(T,T+600000)
        second=(T+86400000,T+87000000)
        c=ObservationCandles('s','e','t',300,session_bounds=lambda t: first if t<first[1] else second)
        c.push(row(T+1))
        closed=c.push(row(second[0]+1))
        self.assertEqual(closed['session_bounds_ms'],list(first))
        self.assertIsNone(c.snapshot()['unobserved_buckets_before'])

    def test_default_epoch_alignment_and_provenance(self):
        c=ObservationCandles('s','e','t',1)
        c.push(row(T+10));closed=c.push(row(T+3010,'101'))
        self.assertEqual(closed['first_observed_ms'],T+10)
        self.assertEqual(c.snapshot()['unobserved_buckets_before'],2)
        self.assertIsNone(c.snapshot()['session_bounds_ms'])


if __name__=='__main__':unittest.main()

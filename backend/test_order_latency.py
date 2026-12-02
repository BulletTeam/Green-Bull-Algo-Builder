import unittest
from uuid import uuid4
from order_latency import OrderLatency


class Tests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.t=OrderLatency(2,lambda:self.now)

    def test_latency(self):
        r=uuid4();self.t.begin(r);self.now=1000000;self.t.submitted(r)
        self.now=4000000;self.t.finish(r,'simulated_ack')
        m=self.t.metrics()
        self.assertEqual((m['prepare_p50_ms'],m['simulated_ack_p99_ms'],m['total_p95_ms']),(1,3,4))
        self.assertFalse(m['live_orders_enabled'])

    def test_unknown_not_ack(self):
        r=uuid4();self.t.begin(r);self.t.submitted(r);self.t.finish(r,'unknown')
        self.assertEqual(self.t.metrics()['unknown'],1)
        self.assertIsNone(self.t.metrics()['simulated_ack_p50_ms'])

    def test_invalid_transition_and_capacity(self):
        a,b=uuid4(),uuid4();self.t.begin(a);self.t.begin(b)
        with self.assertRaises(ValueError):self.t.begin(a)
        with self.assertRaises(ValueError):self.t.begin(uuid4())
        with self.assertRaises(ValueError):self.t.finish(a,'simulated_ack')
        self.t.submitted(a)
        with self.assertRaises(ValueError):self.t.submitted(a)
        self.t.finish(a,'simulated_reject')
        with self.assertRaises(KeyError):self.t.finish(a,'simulated_ack')

    def test_bounded_samples_and_clock(self):
        for _ in range(3):
            r=uuid4();self.t.begin(r);self.t.submitted(r);self.now+=1;self.t.finish(r,'simulated_ack')
        self.assertEqual(self.t.metrics()['sample_count'],2)
        r=uuid4();self.t.begin(r);self.now-=1
        with self.assertRaises(ValueError):self.t.submitted(r)

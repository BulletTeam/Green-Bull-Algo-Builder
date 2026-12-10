import unittest
from live_tick_cache import LiveTickCache


def tick(token='1', **extra):
    return dict(segment='nse_cm', token=token, ltp='100', execution_eligible=False, **extra)


class Tests(unittest.TestCase):
    def setUp(self):
        self.now = 10000000
        self.cache = LiveTickCache(capacity=2, samples=3, clock=lambda: self.now)
        self.gen = self.cache.start()

    def test_latest_and_expiry(self):
        self.cache.publish(self.gen, [tick()], self.now)
        self.assertEqual(self.cache.latest('nse_cm','1',1)['ltp'], '100')
        self.now += 1000001
        self.assertIsNone(self.cache.latest('nse_cm','1',1))

    def test_reconnect_rejects_old_writer(self):
        self.cache.publish(self.gen, [tick()], self.now)
        self.cache.disconnect(self.gen)
        self.assertIsNone(self.cache.latest('nse_cm','1',100))
        new = self.cache.start()
        with self.assertRaises(ValueError):self.cache.publish(self.gen,[tick()],self.now)
        self.cache.disconnect(self.gen)
        self.cache.publish(new,[tick()],self.now)
        self.assertTrue(self.cache.metrics()['connected'])

    def test_capacity_fails_closed(self):
        with self.assertRaises(ValueError):self.cache.publish(self.gen,[tick('1'),tick('2'),tick('3')],self.now)
        self.assertFalse(self.cache.metrics()['connected'])
        self.assertEqual(self.cache.metrics()['cached_instruments'],0)

    def test_isolation_and_copy(self):
        row=tick(bids=[{'price':'100'}])
        self.cache.publish(self.gen,[row],self.now)
        row['bids'][0]['price']='0'
        self.cache.latest('nse_cm','1',1)['bids'][0]['price']='0'
        self.assertEqual(self.cache.latest('nse_cm','1',1)['bids'][0]['price'],'100')
        other=LiveTickCache(clock=lambda:self.now);other.start()
        self.assertIsNone(other.latest('nse_cm','1',1))

    def test_metrics_bounded_and_no_false_execution(self):
        for ms in (1,2,3,4):self.cache.publish(self.gen,[tick()],self.now-ms*1000000)
        m=self.cache.metrics()
        self.assertEqual((m['batches'],m['ticks'],m['sample_count']),(4,4,3))
        self.assertEqual((m['receive_to_cache_p50_ms'],m['receive_to_cache_p95_ms'],m['receive_to_cache_p99_ms']),(3,4,4))
        self.assertFalse(m['execution_eligible'])
        self.assertFalse(self.cache.latest('nse_cm','1',10)['execution_eligible'])

    def test_invalid_batch_atomic(self):
        with self.assertRaises(ValueError):self.cache.publish(self.gen,[tick(),{**tick('2'),'execution_eligible':True}],self.now)
        self.assertEqual(self.cache.metrics()['cached_instruments'],0)

    def test_delayed_receipt_never_replaces_newer_tick(self):
        self.cache.publish(self.gen,[tick(ltp_override="first")],self.now-1000)
        self.cache.publish(self.gen,[{**tick(),'ltp':'105'}],self.now)
        self.cache.publish(self.gen,[{**tick(),'ltp':'90'}],self.now-500)
        row=self.cache.latest('nse_cm','1',1)
        self.assertEqual(row['ltp'],'105')
        self.assertEqual(row['local_receipt_age_ms'],0)
        self.assertEqual(self.cache.metrics()['superseded_ticks'],1)

    def test_malformed_identity_is_rejected_atomically(self):
        for row in (None,{**tick(),'segment':[]},{**tick(),'token':None},{**tick(),'index':{}}):
            with self.subTest(row=row),self.assertRaises(ValueError):
                self.cache.publish(self.gen,[tick(),row],self.now)
            self.assertEqual(self.cache.metrics()['cached_instruments'],0)

    def test_invalid_clock_cannot_evict_a_valid_cache(self):
        self.cache.publish(self.gen,[tick("1")],self.now)
        with self.assertRaisesRegex(ValueError,"invalid receipt clock"):
            self.cache.publish(self.gen,[tick("2"),tick("3")],self.now+1)
        self.assertTrue(self.cache.metrics()["connected"])
        self.assertIsNotNone(self.cache.latest("nse_cm","1",1))

    def test_coalesced_batch_keeps_newer_quote_per_instrument(self):
        self.cache.publish(self.gen,[{**tick('1'),'ltp':'105'}],self.now)
        self.cache.publish(self.gen,[{**tick('1'),'ltp':'90'},
                                     {**tick('2'),'ltp':'199'},
                                     {**tick('2'),'ltp':'200'}],self.now-500000)
        latest=self.cache.latest('nse_cm','1',1)
        second=self.cache.latest('nse_cm','2',1)
        self.assertEqual((latest['ltp'],latest['local_receipt_age_ms']),('105',0))
        self.assertEqual((second['ltp'],second['local_receipt_age_ms']),('200',0.5))
        self.assertEqual(self.cache.metrics()['superseded_ticks'],1)
        self.assertFalse(latest['execution_eligible'] or second['execution_eligible'])

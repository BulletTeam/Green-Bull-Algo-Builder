import unittest
from threading import Event
from time import monotonic_ns
from unittest.mock import patch
from uuid import uuid4
from dedicated_feed_worker import DedicatedFeedRegistry, FeedKey, FeedError
from live_tick_cache import LiveTickCache

REV = 'a'*64
OTHER = 'b'*64


def tick(price='100'):
    return dict(segment='nse_cm', token='1', ltp=price, execution_eligible=False)


class Tests(unittest.TestCase):
    def setUp(self):
        self.r = DedicatedFeedRegistry(max_workers=3, per_owner=2)
        self.a = FeedKey(uuid4(), uuid4(), 'kotak')
        self.b = FeedKey(uuid4(), uuid4(), 'kotak')
        self.addCleanup(self.r.close)

    def launch(self, key, price='100'):
        ready = Event()
        def runner(ctx):
            g = ctx.connected()
            ctx.publish(g, [tick(price)], monotonic_ns())
            ready.set()
            ctx.cancel.wait(5)
        self.assertTrue(self.r.start(key, REV, runner))
        self.assertTrue(ready.wait(2))

    def latest(self, key, revision=REV):
        return self.r.latest(key, revision, 'nse_cm', '1', 60000)

    def test_owner_and_account_isolation(self):
        self.launch(self.a, '101'); self.launch(self.b, '202')
        self.assertEqual(self.latest(self.a)['ltp'], '101')
        self.assertEqual(self.latest(self.b)['ltp'], '202')
        self.assertIsNone(self.latest(FeedKey(self.b.owner, self.a.account, 'kotak')))
        self.assertIsNone(self.latest(FeedKey(self.a.owner, self.a.account, 'groww')))
        self.assertTrue(self.r.stop(self.a, REV))
        self.assertEqual(self.latest(self.b)['ltp'], '202')

    def test_duplicate_and_revision(self):
        self.launch(self.a)
        self.assertFalse(self.r.start(self.a, REV, lambda _: self.fail('duplicate runner')))
        for call in (lambda: self.r.start(self.a, OTHER, lambda _:None),
                     lambda: self.latest(self.a, OTHER), lambda: self.r.stop(self.a, OTHER)):
            with self.assertRaisesRegex(FeedError,'revision'):call()
        self.assertTrue(self.r.stop(self.a, REV))
        self.assertTrue(self.r.start(self.a, OTHER, lambda _: None))

    def test_capacity(self):
        self.launch(self.a)
        second=FeedKey(self.a.owner,uuid4(),'groww');self.launch(second)
        with self.assertRaisesRegex(FeedError,'capacity'):
            self.r.start(FeedKey(self.a.owner,uuid4(),'kotak'),REV,lambda _:None)
        self.launch(self.b)
        with self.assertRaisesRegex(FeedError,'capacity'):
            self.r.start(FeedKey(uuid4(),uuid4(),'kotak'),REV,lambda _:None)

    def test_stuck_stop_invalidates_immediately_and_blocks_duplicate(self):
        ready=Event(); release=Event();self.addCleanup(release.set)
        def runner(ctx):
            g=ctx.connected();ctx.publish(g,[tick()],monotonic_ns());ready.set();release.wait(5)
        self.r.start(self.a,REV,runner);self.assertTrue(ready.wait(2))
        self.assertFalse(self.r.stop(self.a,REV,timeout=0))
        self.assertIsNone(self.latest(self.a))
        self.assertFalse(self.r.start(self.a,REV,lambda _:None))
        release.set();self.assertTrue(self.r.stop(self.a,REV))

    def test_reconnect_generation(self):
        done=Event();failed=[]
        def runner(ctx):
            old=ctx.connected();ctx.publish(old,[tick()],monotonic_ns());ctx.disconnected(old)
            if ctx.cache.latest('nse_cm','1',60000) is not None:failed.append('old cached')
            new=ctx.connected()
            try:ctx.publish(old,[tick('999')],monotonic_ns())
            except FeedError:pass
            else:failed.append('old generation accepted')
            ctx.publish(new,[tick('202')],monotonic_ns());done.set();ctx.cancel.wait(5)
        self.r.start(self.a,REV,runner);self.assertTrue(done.wait(2))
        self.assertEqual(failed,[]);self.assertEqual(self.latest(self.a)['ltp'],'202')

    def test_receipt_regression_keeps_latest_and_generation_diagnostics(self):
        ready=Event(); observations=[]
        def runner(ctx):
            now=monotonic_ns()
            first=ctx.connected()
            ctx.publish(first,[tick("101")],now)
            try:ctx.publish(first,[tick("88")],now-1)
            except FeedError:observations.append("rejected")
            observations.append(ctx.latest("nse_cm","1",60000,None)["ltp"])
            observations.append(ctx.status().get("local_receipt_age_ms"))
            ctx.disconnected(first)
            observations.append(ctx.status().get("local_receipt_age_ms"))
            second=ctx.connected()
            observations.append(ctx.status().get("feed_generation"))
            ctx.publish(second,[tick("202")],monotonic_ns())
            ready.set();ctx.cancel.wait(5)
        self.assertTrue(self.r.start(self.a,REV,runner))
        self.assertTrue(ready.wait(2))
        self.assertEqual(observations[:2],["rejected","101"])
        self.assertGreaterEqual(observations[2],0)
        self.assertIsNone(observations[3])
        self.assertEqual(observations[4],2)
        self.assertEqual(self.latest(self.a)["ltp"],"202")
        self.assertFalse(self.r.status(self.a,REV)["execution_eligible"])

    def test_failure_redacted_and_cache_cleared(self):
        def runner(ctx):
            g=ctx.connected();ctx.publish(g,[tick()],monotonic_ns());raise ValueError('secret fixture')
        self.r.start(self.a,REV,runner)
        # A terminal status can be read until reaped by start/stop.
        self.r.workers[self.a].thread.join(2)
        status=self.r.status(self.a,REV)
        self.assertEqual(status['state'],'failed');self.assertNotIn('secret',str(status))
        self.assertIsNone(self.latest(self.a))

    def test_precise_freshness_cutoff_and_no_age_before_reconnect_data(self):
        now=[1_000_000_000]
        ready=Event()
        seen={}
        def clock():return now[0]
        def runner(ctx):
            first=ctx.connected()
            ctx.publish(first,[tick("101")],clock()-2_000_000)
            seen['at_limit']=ctx.latest('nse_cm','1',2,None)
            seen['first']=ctx.status()
            now[0]+=1
            seen['too_old']=ctx.latest('nse_cm','1',2,None)
            ctx.disconnected(first)
            second=ctx.connected()
            seen['empty_reconnect']=ctx.status()
            seen['old_chart']=ctx.latest('nse_cm','1',60000,None)
            now[0]+=10_000_000
            ctx.publish(second,[tick("202")],clock()-5_000_000)
            seen['fresh']=ctx.latest('nse_cm','1',5,None)
            seen['cache']=ctx.status()['cache']
            ready.set()
            ctx.cancel.wait(5)
        with patch('dedicated_feed_worker.monotonic_ns',clock,create=True), \
             patch('dedicated_feed_worker.LiveTickCache',side_effect=lambda **kw:LiveTickCache(clock=clock,**kw)):
            self.assertTrue(self.r.start(self.a,REV,runner))
            self.assertTrue(ready.wait(2))
            self.assertTrue(self.r.stop(self.a,REV))
        self.assertEqual(seen['at_limit']['local_receipt_age_ms'],2)
        self.assertEqual(seen['first']['feed_generation'],1)
        self.assertEqual(seen['first']['local_receipt_age_ms'],2)
        self.assertIsNone(seen['too_old'])
        self.assertEqual(seen['empty_reconnect']['feed_generation'],2)
        self.assertIsNone(seen['empty_reconnect']['local_receipt_age_ms'])
        self.assertIsNone(seen['old_chart'])
        self.assertEqual((seen['fresh']['ltp'],seen['fresh']['feed_generation']),('202',2))
        self.assertFalse(seen['fresh']['execution_eligible'])
        self.assertEqual([seen['cache'][f'receive_to_cache_p{p}_ms'] for p in (50,95,99)],[2,5,5])

    def test_upstox_scope_and_large_explicit_cache(self):
        registry=DedicatedFeedRegistry(cache_capacity=3000)
        self.addCleanup(registry.close)
        key=FeedKey(self.a.owner,uuid4(),'upstox')
        ready=Event()
        def runner(ctx):
            g=ctx.connected()
            ctx.publish(g,[dict(segment='nse_cm',token='NSE_EQ|'+str(i),ltp='100',execution_eligible=False)
                           for i in range(2648)],monotonic_ns())
            ready.set()
            ctx.cancel.wait(5)
        self.assertTrue(registry.start(key,REV,runner))
        self.assertTrue(ready.wait(3))
        self.assertEqual(registry.status(key,REV)['cache']['cached_instruments'],2648)
        self.assertIsNotNone(registry.latest(key,REV,'nse_cm','NSE_EQ|2647',60000))
        self.assertIsNone(registry.latest(FeedKey(uuid4(),key.account,'upstox'),REV,'nse_cm','NSE_EQ|2647',60000))
        with self.assertRaises(ValueError):DedicatedFeedRegistry(cache_capacity=10001)

    def test_shutdown_and_validation(self):
        self.launch(self.a);self.launch(self.b)
        self.assertTrue(self.r.close());self.assertIsNone(self.latest(self.a))
        with self.assertRaisesRegex(FeedError,'closed'):self.r.start(self.a,REV,lambda _:None)
        with self.assertRaises(ValueError):FeedKey('fake',uuid4(),'kotak')
        with self.assertRaises(ValueError):DedicatedFeedRegistry().start(self.a,'secret',lambda _:None)


if __name__=='__main__':unittest.main()

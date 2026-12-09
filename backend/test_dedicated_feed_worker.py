import unittest
from threading import Event
from time import monotonic_ns
from uuid import uuid4
from dedicated_feed_worker import DedicatedFeedRegistry, FeedKey, FeedError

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

    def test_shutdown_and_validation(self):
        self.launch(self.a);self.launch(self.b)
        self.assertTrue(self.r.close());self.assertIsNone(self.latest(self.a))
        with self.assertRaisesRegex(FeedError,'closed'):self.r.start(self.a,REV,lambda _:None)
        with self.assertRaises(ValueError):FeedKey('fake',uuid4(),'kotak')
        with self.assertRaises(ValueError):DedicatedFeedRegistry().start(self.a,'secret',lambda _:None)


if __name__=='__main__':unittest.main()

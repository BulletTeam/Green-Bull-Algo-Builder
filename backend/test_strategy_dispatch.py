import unittest
from threading import Event
from time import monotonic,monotonic_ns,sleep
from uuid import uuid4
from strategy_dispatch import StrategyDispatch
from dedicated_feed_worker import DedicatedFeedRegistry,FeedKey


def tick(price='100'):
    return dict(segment='nse_cm',token='1',ltp=price,execution_eligible=False)


def until(predicate):
    end=monotonic()+2
    while monotonic()<end:
        if predicate():return True
        sleep(.005)
    return predicate()


class Tests(unittest.TestCase):
    def lane(self, handlers, **options):
        d=StrategyDispatch(handlers,**options);d.activate(1)
        self.addCleanup(d.join);self.addCleanup(d.close)
        return d

    def test_slow_lane_does_not_block_fast_lane_and_overflow(self):
        entered=Event();release=Event();fast=[]
        def slow(rows):entered.set();release.wait(3)
        d=self.lane({'slow':slow,'fast':lambda rows:fast.extend(rows)},max_rows=2,max_age_ms=60000)
        self.addCleanup(release.set)
        d.submit(1,[tick()],monotonic_ns());self.assertTrue(entered.wait(2))
        self.assertTrue(until(lambda:d.metrics()['fast']['evaluated']==1))
        d.submit(1,[tick('101')],monotonic_ns())
        self.assertTrue(until(lambda:d.metrics()['fast']['evaluated']==2))
        d.submit(1,[tick('102')],monotonic_ns())
        self.assertTrue(until(lambda:d.metrics()['fast']['evaluated']==3))
        self.assertEqual(d.metrics()['slow']['error'],'strategy_backpressure')
        self.assertEqual([r['ltp'] for r in fast],['100','101','102'])
        release.set()

    def test_copy_isolation(self):
        seen=[]
        d=self.lane({'bad':lambda rows:rows[0].update(ltp='0'),'good':lambda rows:seen.extend(rows)})
        row=tick();d.submit(1,[row],monotonic_ns());row['ltp']='999'
        self.assertTrue(until(lambda:len(seen)==1));self.assertEqual(seen[0]['ltp'],'100')

    def test_reconnect_discards_old_inflight_and_queue(self):
        entered=Event();release=Event();seen=[]
        def handler(rows):
            seen.extend(rows);entered.set();release.wait(3)
        d=self.lane({'s':handler},max_age_ms=60000);self.addCleanup(release.set)
        d.submit(1,[tick()],monotonic_ns());self.assertTrue(entered.wait(2))
        d.submit(1,[tick('101')],monotonic_ns());d.invalidate(1);d.activate(2)
        with self.assertRaises(ValueError):d.submit(1,[tick()],monotonic_ns())
        d.submit(2,[tick('200')],monotonic_ns());release.set()
        self.assertTrue(until(lambda:d.metrics()['s']['evaluated']==1))
        self.assertEqual(d.metrics()['s']['discarded'],2)
        self.assertEqual([r['ltp'] for r in seen],['100','200'])

    def test_stale_receipt(self):
        called=[];d=self.lane({'s':lambda rows:called.append(rows)},max_age_ms=1,clock=lambda:10000000)
        d.submit(1,[tick()],0)
        self.assertTrue(until(lambda:d.metrics()['s']['error']=='strategy_stale_receipt'))
        self.assertFalse(called)

    def test_exception_redacted(self):
        def handler(rows):raise ValueError('private fixture')
        d=self.lane({'s':handler});d.submit(1,[tick()],monotonic_ns())
        self.assertTrue(until(lambda:d.metrics()['s']['error']=='strategy_evaluation_failed'))
        self.assertNotIn('private',str(d.metrics()))

    def test_invalid_batch(self):
        d=self.lane({'s':lambda _:None})
        with self.assertRaises(ValueError):d.submit(1,[{**tick(),'execution_eligible':True}],monotonic_ns())
        self.assertEqual(d.metrics()['s']['pending'],0)

    def test_registry_stop_blocks_replacement_until_evaluation_ends(self):
        entered=Event();release=Event();rev='a'*64;key=FeedKey(uuid4(),uuid4(),'kotak')
        registry=DedicatedFeedRegistry();self.addCleanup(registry.close);self.addCleanup(release.set)
        def handler(rows):entered.set();release.wait(3)
        def runner(ctx):
            gen=ctx.connected();ctx.publish(gen,[tick()],monotonic_ns());ctx.cancel.wait(3)
        self.assertTrue(registry.start(key,rev,runner,strategy_handlers={'s':handler}))
        self.assertTrue(entered.wait(2))
        self.assertFalse(registry.stop(key,rev,timeout=0))
        self.assertIsNone(registry.latest(key,rev,'nse_cm','1',60000))
        self.assertFalse(registry.start(key,rev,runner))
        release.set();self.assertTrue(registry.stop(key,rev))

    def test_generation_never_reused_and_malformed_rows_rejected(self):
        d=self.lane({"s":lambda rows:None})
        d.invalidate(1)
        for gen in (1,0,True):
            with self.assertRaises(ValueError):d.activate(gen)
        d.activate(2)
        for rows in ([None],[True],[{}]):
            with self.assertRaises(ValueError):d.submit(2,rows,monotonic_ns())
        self.assertEqual(d.metrics()["s"]["generation"],2)

    def test_callback_result_stale_at_completion(self):
        entered=Event();release=Event();now=[1000000]
        def handler(rows):
            entered.set();release.wait(3)
        d=self.lane({"s":handler},max_age_ms=1,clock=lambda:now[0])
        self.addCleanup(release.set)
        d.submit(1,[tick()],now[0])
        self.assertTrue(entered.wait(2))
        self.assertEqual(d.metrics()["s"]["inflight"],1)
        now[0]+=2000000;release.set()
        self.assertTrue(until(lambda:d.metrics()["s"]["error"]=="strategy_stale_completion"))
        m=d.metrics()["s"]
        self.assertEqual((m["evaluated"],m["discarded"],m["stale"],m["pending"]),(0,1,1,0))

    def test_old_generation_failure_does_not_poison_new_queue(self):
        entered=Event();release=Event()
        def handler(rows):
            if rows[0]["ltp"]=="100":
                entered.set();release.wait(3);raise RuntimeError("old generation")
        d=self.lane({"s":handler},max_age_ms=60000)
        self.addCleanup(release.set)
        d.submit(1,[tick()],monotonic_ns())
        self.assertTrue(entered.wait(2))
        d.invalidate(1);d.activate(2);d.submit(2,[tick("200")],monotonic_ns())
        self.assertEqual(d.metrics()["s"]["queued_rows"],1)
        release.set()
        self.assertTrue(until(lambda:d.metrics()["s"]["evaluated"]==1))
        m=d.metrics()["s"]
        self.assertIsNone(m["error"])
        self.assertEqual((m["discarded"],m["pending"]),(1,0))


    def test_receipt_regression_fences_both_readonly_lanes(self):
        now=1000000
        d=self.lane({"paper":lambda _:None,"live":lambda _:None},clock=lambda:now)
        d.submit(1,[tick()],now)
        self.assertTrue(until(lambda:all(m["evaluated"]==1 for m in d.metrics().values())))
        d.submit(1,[tick()],now-1)
        d.submit(1,[tick()],now)
        for m in d.metrics().values():
            self.assertEqual(m["error"],"strategy_receipt_regression")
            self.assertEqual((m["evaluated"],m["discarded"],m["pending"]),(1,2,0))
            self.assertFalse(m["execution_eligible"])

    def test_fatal_callback_never_accepts_new_work(self):
        def handler(_):raise SystemExit("private failure")
        d=self.lane({"s":handler},max_age_ms=60000)
        d.submit(1,[tick()],monotonic_ns())
        self.assertTrue(until(lambda:not d.metrics()["s"]["worker_alive"]))
        d.submit(1,[tick()],monotonic_ns())
        m=d.metrics()["s"]
        self.assertEqual(m["error"],"strategy_worker_terminated")
        self.assertEqual((m["evaluated"],m["discarded"],m["pending"]),(0,2,0))
        self.assertNotIn("private",str(m))

    def test_regressed_feed_receipt_does_not_reach_evaluation_lane(self):
        key=FeedKey(uuid4(),uuid4(),'kotak')
        revision='a'*64
        registry=DedicatedFeedRegistry()
        self.addCleanup(registry.close)
        seen=[]
        completed=Event()
        rejected=[]
        def runner(ctx):
            gen=ctx.connected()
            receipt=monotonic_ns()
            ctx.publish(gen,[tick('101')],receipt)
            try:
                ctx.publish(gen,[tick('99')],receipt-1000)
            except Exception as exc:
                rejected.append(str(exc))
            ctx.publish(gen,[tick('102')],monotonic_ns())
            completed.set()
            ctx.cancel.wait(3)
        self.assertTrue(registry.start(key,revision,runner,strategy_handlers={'fixture':seen.extend}))
        self.assertTrue(completed.wait(2))
        self.assertTrue(until(lambda:any(row['ltp']=='102' for row in seen)))
        self.assertEqual(rejected,['local_feed_receipt_regressed'])
        self.assertEqual([row['ltp'] for row in seen],['101','102'])
        self.assertTrue(all(row['execution_eligible'] is False for row in seen))


    def test_clock_failure_fences_and_clears_inflight_counter(self):
        approved=[True]
        def clock():
            if approved[0]:return 1000
            raise OSError("private clock failure")
        def handler(_):
            approved[0]=False
        d=self.lane({"paper":handler},clock=clock)
        d.submit(1,[tick()],1000)
        self.assertTrue(until(lambda:d.metrics()["paper"]["error"]=="strategy_clock_unavailable"))
        m=d.metrics()["paper"]
        self.assertEqual((m["inflight"],m["pending"],m["evaluated"],m["discarded"]),(0,0,0,1))
        self.assertNotIn("private",str(m))
        with self.assertRaisesRegex(ValueError,"invalid receipt clock"):
            d.submit(1,[tick()],1000)

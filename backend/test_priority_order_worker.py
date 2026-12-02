import unittest
from dataclasses import replace
from time import monotonic, sleep
from uuid import uuid4
from priority_order_worker import Intent, PriorityOrderWorker


class Tests(unittest.TestCase):
    def setUp(self):
        self.owner, self.account = uuid4(), uuid4()
        self.now = 1000000000

    def worker(self, **kwargs):
        opts = dict(max_quantity=10, max_gross='1000', clock=lambda: self.now)
        opts.update(kwargs)
        worker = PriorityOrderWorker(self.owner, self.account, **opts)
        self.addCleanup(worker.close)
        return worker

    def intent(self, **kwargs):
        return replace(Intent(self.owner,self.account,uuid4(),'TEST','NSE','buy',2,'100'), **kwargs)

    def drain(self, worker):
        end=monotonic()+2
        while monotonic()<end:
            if worker.metrics()['pending']==0:return
            sleep(.005)
        self.fail('worker did not drain')

    def test_priority_fifo(self):
        w=self.worker();a,b,c,d=[self.intent(priority=p) for p in (1,0,1,0)]
        for i in (a,b,c,d):w.submit(i)
        seen=[];original=w._decide
        def observe(record,now):
            seen.append(record['intent'].request_id);return original(record,now)
        w._decide=observe
        w.start();self.drain(w)
        self.assertEqual(seen,[b.request_id,d.request_id,a.request_id,c.request_id])
        self.assertEqual(w.status(a.request_id)['state'],'simulated_accepted')
        self.assertFalse(w.status(a.request_id)['execution_eligible'])

    def test_dedup_and_scope(self):
        w=self.worker();a=self.intent()
        self.assertEqual(w.submit(a),w.submit(a))
        with self.assertRaisesRegex(ValueError,'idempotency'):w.submit(replace(a,quantity=3))
        with self.assertRaisesRegex(ValueError,'scope'):w.submit(replace(a,owner=uuid4()))
        self.assertEqual(w.metrics()['record_count'],1)

    def test_risk_at_dequeue_and_no_priority_bypass(self):
        w=self.worker();a=self.intent(priority=0,quantity=6);b=self.intent(quantity=2,limit_price='600')
        w.submit(a);w.submit(b);w.set_limits(5,'1000');w.start();self.drain(w)
        self.assertEqual(w.status(a.request_id)['reason'],'quantity_limit_exceeded')
        self.assertEqual(w.status(b.request_id)['reason'],'gross_limit_exceeded')

    def test_stale_and_unconfigured(self):
        w=self.worker(max_gross=None);a=self.intent();w.submit(a);self.now+=501000000
        w.start();self.drain(w)
        self.assertEqual(w.status(a.request_id)['reason'],'stale_intent')
        b=self.intent();w.submit(b);self.drain(w)
        self.assertEqual(w.status(b.request_id)['reason'],'risk_limits_unconfigured')

    def test_emergency_sticky_and_close(self):
        w=self.worker();a=self.intent();w.submit(a);w.emergency_stop();w.set_limits(100,'10000')
        self.assertEqual(w.status(a.request_id)['reason'],'emergency_latched')
        with self.assertRaisesRegex(ValueError,'unavailable'):w.submit(self.intent(priority=0))
        self.assertTrue(w.metrics()['emergency_latched'])
        other=self.worker();b=self.intent();other.submit(b);other.close()
        self.assertEqual(other.status(b.request_id)['reason'],'worker_closed')

    def test_bounds_and_no_eviction(self):
        w=self.worker(capacity=1,record_limit=1);a=self.intent();w.submit(a)
        with self.assertRaisesRegex(ValueError,'capacity'):w.submit(self.intent())
        w.start();self.drain(w)
        with self.assertRaisesRegex(ValueError,'capacity'):w.submit(self.intent())
        self.assertEqual(w.submit(a)['state'],'simulated_accepted')

    def test_latency_and_validation(self):
        w=self.worker();a=self.intent();w.submit(a);self.now+=1000000;w.start();self.drain(w)
        m=w.metrics();self.assertEqual(m['sample_count'],1)
        self.assertEqual(m['queue_p99_ms'],1);self.assertEqual(m['decision_p50_ms'],0)
        self.assertFalse(m['live_orders_enabled'])
        for kwargs in ({'quantity':True},{'limit_price':'NaN'},{'priority':True},{'side':'bad'}):
            with self.assertRaises(ValueError):self.intent(**kwargs)

if __name__=='__main__':unittest.main()

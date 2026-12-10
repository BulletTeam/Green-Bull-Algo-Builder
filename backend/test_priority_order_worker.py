import unittest
import tempfile
import subprocess
import sys
from pathlib import Path
from dataclasses import replace
from time import monotonic, sleep
from uuid import uuid4
from priority_order_worker import Intent, PriorityOrderWorker, SimulationEvent
from execution_safety import assess
from decimal import Decimal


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

    def test_preview_and_paper_worker_share_configured_limits(self):
        # Compare identical valid intents and policy snapshots. This is not
        # a live execution test; broker readiness remains separately blocked.
        for quantity,price,limit,gross in ((10,"100",10,"1000"),(11,"100",10,"1000"),
                (2,"500.01",10,"1000"),(2,"100",None,None),(2,"100",10,None)):
            with self.subTest(quantity=quantity,price=price,limit=limit,gross=gross):
                w=self.worker(max_quantity=limit,max_gross=gross)
                i=self.intent(quantity=quantity,limit_price=price)
                preview=assess(dict(max_quantity=limit,max_gross=gross,emergency_latched=False),
                               quantity,Decimal(price)*quantity)
                w.submit(i);w.start();self.drain(w)
                state=w.status(i.request_id)
                self.assertEqual(state["reason"],next(iter(preview["policy_blockers"]),None))
                self.assertEqual(state["state"]=="simulated_accepted",preview["configured_limits_pass"])
                self.assertFalse(preview["execution_eligible"])
                self.assertFalse(state["execution_eligible"])
                w.close()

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

    def accepted(self, **kwargs):
        w=self.worker()
        i=self.intent(**kwargs)
        w.submit(i);w.start();self.drain(w)
        return w,i

    def event(self,i,kind,version=0,**kwargs):
        return SimulationEvent(i.owner,i.account,i.request_id,uuid4(),version,kind,**kwargs)

    def test_partial_fill_and_cancel_preserve_quantity(self):
        w,i=self.accepted(quantity=5)
        first=self.event(i,'fill',quantity=2,price='99.50')
        r=w.simulate_event(first)
        self.assertEqual((r['state'],r['filled_quantity'],r['remaining_quantity'],r['filled_notional']),
                         ('simulated_partially_filled',2,3,'199.00'))
        self.assertEqual(w.simulate_event(first),r)
        self.assertEqual(w.simulate_event(self.event(i,'cancel',1))['state'],'simulated_cancelled')
        self.assertEqual(w.status(i.request_id)['filled_quantity'],2)
        with self.assertRaises(ValueError):w.simulate_event(self.event(i,'fill',2,quantity=1,price='99'))
        self.assertFalse(w.status(i.request_id)['live_orders_enabled'])

    def test_unknown_requires_explicit_reconciliation(self):
        w,i=self.accepted(quantity=4)
        w.simulate_event(self.event(i,'unknown'))
        with self.assertRaisesRegex(ValueError,'invalid fill'):
            w.simulate_event(self.event(i,'fill',1,quantity=1,price='100'))
        r=w.simulate_event(self.event(i,'reconcile_fill',1,quantity=1,price='100'))
        self.assertEqual(r['state'],'simulated_unknown')
        self.assertEqual(w.simulate_event(self.event(i,'confirm_open',2))['state'],'simulated_partially_filled')
        r=w.simulate_event(self.event(i,'fill',3,quantity=3,price='100'))
        self.assertEqual((r['state'],r['filled_quantity'],r['remaining_quantity']),('simulated_filled',4,0))

    def test_scope_idempotency_and_stale_version(self):
        w,i=self.accepted()
        e=self.event(i,'unknown')
        with self.assertRaisesRegex(ValueError,'scope'):
            w.simulate_event(replace(e,account=uuid4()))
        r=w.simulate_event(e)
        with self.assertRaisesRegex(ValueError,'idempotency'):
            w.simulate_event(replace(e,kind='cancel'))
        with self.assertRaisesRegex(ValueError,'stale'):
            w.simulate_event(self.event(i,'confirm_cancelled'))
        self.assertEqual(w.status(i.request_id),r)

    def test_limit_and_overfill_rejected_without_mutation(self):
        for side,price in (('buy','101'),('sell','99')):
            w,i=self.accepted(side=side)
            old=w.status(i.request_id)
            for event in (self.event(i,'fill',quantity=3,price='100'),
                          self.event(i,'fill',quantity=1,price=price)):
                with self.assertRaises(ValueError):w.simulate_event(event)
                self.assertEqual(w.status(i.request_id),old)

    def test_queued_blocked_and_rejected_not_fillable(self):
        w=self.worker()
        i=self.intent(quantity=20)
        w.submit(i)
        with self.assertRaises(ValueError):w.simulate_event(self.event(i,'fill',quantity=1,price='100'))
        w.start();self.drain(w)
        with self.assertRaises(ValueError):w.simulate_event(self.event(i,'fill',quantity=1,price='100'))
        w,i=self.accepted()
        self.assertEqual(w.simulate_event(self.event(i,'reject'))['state'],'simulated_rejected')
        with self.assertRaises(ValueError):w.simulate_event(self.event(i,'unknown',1))

    def test_unknown_cancel_preserves_book(self):
        w,i=self.accepted(quantity=4)
        w.simulate_event(self.event(i,'fill',quantity=1,price='100'))
        w.simulate_event(self.event(i,'unknown',1))
        r=w.simulate_event(self.event(i,'confirm_cancelled',2))
        self.assertEqual((r['state'],r['filled_quantity'],r['filled_notional']),('simulated_cancelled',1,'100'))
        self.assertTrue(r['synthetic_only'] and not r['execution_eligible'])

    def test_durable_restart_dedup_reconcile_and_latch(self):
        with tempfile.TemporaryDirectory() as directory:
            w=self.worker(journal_dir=directory)
            i=self.intent(quantity=5)
            w.submit(i);w.start();self.drain(w)
            e=self.event(i,'fill',quantity=2,price='99.50')
            w.simulate_event(e)
            with self.assertRaises(BlockingIOError):self.worker(journal_dir=directory)
            w.close()
            w=self.worker(journal_dir=directory)
            r=w.status(i.request_id)
            self.assertEqual((r['state'],r['version'],r['filled_quantity'],r['filled_notional']),
                             ('simulated_unknown',2,2,'199.00'))
            self.assertEqual(w.submit(i),r)
            self.assertEqual(w.simulate_event(e),r)
            with self.assertRaisesRegex(ValueError,'stale'):
                w.simulate_event(self.event(i,'confirm_open',1))
            w.simulate_event(self.event(i,'confirm_cancelled',2))
            w.emergency_stop();w.close()
            w=self.worker(journal_dir=directory)
            self.assertTrue(w.metrics()['emergency_latched'])
            self.assertEqual(w.status(i.request_id)['state'],'simulated_cancelled')
            with self.assertRaisesRegex(ValueError,'unavailable'):w.submit(self.intent())
            w.close()
            with self.assertRaisesRegex(ValueError,'scope'):
                PriorityOrderWorker(uuid4(),self.account,journal_dir=directory)

    def test_abrupt_exit_never_replays_pending_intent(self):
        with tempfile.TemporaryDirectory() as directory:
            i=self.intent()
            script="""import sys,os
from uuid import UUID
from priority_order_worker import PriorityOrderWorker,Intent
d,o,a,r=sys.argv[1:]
w=PriorityOrderWorker(UUID(o),UUID(a),journal_dir=d,max_quantity=10,max_gross='1000')
w.submit(Intent(UUID(o),UUID(a),UUID(r),'TEST','NSE','buy',2,'100'))
os._exit(0)
"""
            subprocess.run([sys.executable,'-c',script,directory,str(i.owner),str(i.account),str(i.request_id)],
                           cwd=Path(__file__).resolve().parent,check=True,timeout=10)
            w=self.worker(journal_dir=directory)
            r=w.submit(i)
            self.assertEqual((r['state'],r['reason']),('blocked','restart_pending_not_replayed'))
            self.assertEqual(w.metrics()['pending'],0)
            w.close()

    def test_restart_does_not_accept_fill_totals_without_evidence(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as directory:
            w=self.worker(journal_dir=directory)
            i=self.intent()
            w.submit(i);w.start();self.drain(w)
            with w.journal.db as conn:
                raw,=conn.execute("SELECT snapshot FROM orders").fetchone()
                forged=dict(json.loads(raw),filled_quantity=1,filled_notional="100")
                conn.execute("UPDATE orders SET snapshot=?",(json.dumps(forged),))
            w.close()
            db=Path(directory)/"simulation.db"
            before=hashlib.sha256(db.read_bytes()).digest()
            with self.assertRaisesRegex(ValueError,"journal fill evidence mismatch"):
                self.worker(journal_dir=directory)
            self.assertEqual(hashlib.sha256(db.read_bytes()).digest(),before)

    def test_clock_loss_blocks_one_intent_without_worker_death(self):
        ticks=iter([1000,None,2000,3000,4000])
        def clock():
            val=next(ticks)
            if val is None:raise OSError("fixture clock missing")
            return val
        w=self.worker(clock=clock)
        first,second=self.intent(),self.intent()
        w.submit(first);w.start();self.drain(w)
        self.assertEqual(w.status(first.request_id)["reason"],"simulation_clock_unavailable")
        w.submit(second);self.drain(w)
        self.assertEqual(w.status(second.request_id)["state"],"simulated_accepted")

    def test_journal_failure_blocks_new_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            w=self.worker(journal_dir=directory)
            i=self.intent()
            def fail(*args,**kwargs):raise OSError('fixture')
            w.journal.save=fail
            with self.assertRaisesRegex(RuntimeError,'journal unavailable'):w.submit(i)
            self.assertIsNone(w.status(i.request_id))
            self.assertTrue(w.metrics()['journal_failed'])
            with self.assertRaisesRegex(ValueError,'unavailable'):w.submit(self.intent())
            w.close()



class ObservationRiskIsolationTests(unittest.TestCase):
    def test_observation_snapshot_cannot_clear_emergency_latch(self):
        from observation_candles import ObservationCandles
        start=1796200000000
        candle=ObservationCandles('fixture','nse_cm','2885',60,
                                  session_bounds=lambda _: (start,start+600000))
        owner,account=uuid4(),uuid4()
        worker=PriorityOrderWorker(owner,account,max_quantity=10,max_gross='1000',clock=lambda:1000000000)
        self.addCleanup(worker.close)
        worker.emergency_stop()
        for offset,price in ((1,'100'),(61000,'80'),(181000,'130')):
            candle.push(dict(source='fixture',segment='nse_cm',token='2885',
                             broker_time_ms=start+offset,ltp=price,execution_eligible=False))
            observation=candle.snapshot()
            self.assertFalse(observation['execution_eligible'])
            self.assertTrue(worker.metrics()['emergency_latched'])
        self.assertEqual(candle.snapshot()['unobserved_buckets_before'],1)
        intent=Intent(owner,account,uuid4(),'TEST','NSE','buy',2,'100')
        with self.assertRaisesRegex(ValueError,'unavailable'):
            worker.submit(replace(intent,priority=0))

if __name__=='__main__':unittest.main()

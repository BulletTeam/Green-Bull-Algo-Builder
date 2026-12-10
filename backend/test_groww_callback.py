import unittest
from threading import Event
from time import monotonic_ns
from uuid import uuid4
from groww_callback import GrowwCallbackInbox
from market_data_engine import MarketDataEngine
from dedicated_feed_worker import FeedKey
from test_market_data_engine import until,T,REV,INSTR


class SDK:
    def subscribe_ltp(self,instruments,on_data_received):
        self.instruments=instruments
        self.cb=on_data_received
    def emit(self,stamp,price):
        self.snapshot={'ltp':{'NSE':{'CASH':{'2885':{'tsInMillis':stamp,'ltp':price}}}}}
        self.cb(None)
    def get_ltp(self):return self.snapshot


class Tests(unittest.TestCase):
    def box(self,**kwargs):
        b=GrowwCallbackInbox(INSTR,wall_clock=lambda:T+1000,**kwargs)
        sdk=SDK();b.subscribe(sdk)
        self.addCleanup(b.close)
        return b,sdk

    def test_callback_and_duplicate(self):
        b,s=self.box();s.emit(T,100);s.emit(T,100);s.emit(T+1,101)
        self.assertEqual(s.instruments,INSTR)
        self.assertEqual(b.take(Event())[0][0]['ltp'],'100')
        self.assertEqual(b.take(Event())[0][0]['ltp'],'101')
        self.assertEqual(len(b.pending),0)
        b.close();s.emit(T+2,102);self.assertIsNone(b.take(Event()))

    def test_overflow_fails_closed(self):
        b,s=self.box(max_batches=1);s.emit(T,100);s.emit(T+1,101)
        self.assertEqual(len(b.pending),0)
        with self.assertRaisesRegex(RuntimeError,'backpressure'):b.take(Event())

    def test_invalid_snapshot_and_transport(self):
        b,s=self.box();s.emit(T,'NaN')
        with self.assertRaisesRegex(RuntimeError,'snapshot_failed'):b.take(Event())
        b,s=self.box();s.emit(T,100);b.transport_failed()
        with self.assertRaisesRegex(RuntimeError,'transport_failed'):b.take(Event())

    def test_stale_batch(self):
        now=[monotonic_ns()];b,s=self.box(clock=lambda:now[0]);s.emit(T,100)
        now[0]+=2000000001
        with self.assertRaisesRegex(RuntimeError,'stale_batch'):b.take(Event())

    def test_reconnect_resets_history_and_stops(self):
        engine=MarketDataEngine();self.addCleanup(engine.close)
        key=FeedKey(uuid4(),uuid4(),'groww')
        feeds=[];cleanups=[]
        def factory(box):
            sdk=SDK();box.subscribe(sdk);feeds.append((box,sdk))
            return lambda:cleanups.append(sdk)
        engine.start_groww(key,REV,INSTR,factory,callback_mode=True,
            attempts=3,retry_ms=200,wall_clock=lambda:T+1000)
        self.assertTrue(until(lambda:len(feeds)==1))
        box,sdk=feeds[0];sdk.emit(T,100)
        chart=lambda:engine.candles(key,REV,'nse_cm','2885',60000)
        self.assertTrue(until(lambda:chart()))
        first=chart()['generation']
        box.transport_failed(retryable=True)
        self.assertTrue(until(lambda:len(feeds)==2))
        self.assertIsNone(chart())
        feeds[1][1].emit(T+1000,110)
        self.assertTrue(until(lambda:chart()))
        self.assertNotEqual(chart()['generation'],first)
        self.assertEqual(chart()['closed'],[])
        self.assertEqual(chart()['current']['close'],'110')
        self.assertEqual(len(cleanups),1)
        self.assertTrue(engine.stop(key,REV))
        self.assertEqual(len(cleanups),2)
        self.assertIsNone(chart())

    def test_engine_pipeline(self):
        sdk=SDK();ready=Event();closed=Event();seen=[]
        engine=MarketDataEngine();self.addCleanup(engine.close)
        key=FeedKey(uuid4(),uuid4(),'groww')
        def factory(inbox):
            inbox.subscribe(sdk);ready.set();return closed.set
        self.assertTrue(engine.start_groww(key,REV,INSTR,factory,callback_mode=True,
            poll_ms=5000,wall_clock=lambda:T+1000,strategy_handlers={'test':lambda rows:seen.extend(rows)}))
        self.assertTrue(ready.wait(1));sdk.emit(T,100);sdk.emit(T+1000,110)
        chart=lambda:engine.candles(key,REV,'nse_cm','2885',60000)
        self.assertTrue(until(lambda:(chart() or {}).get('closed')))
        self.assertEqual(chart()['current']['close'],'110')
        self.assertTrue(until(lambda:len(seen)==2))
        self.assertTrue(engine.stop(key,REV));self.assertTrue(closed.is_set());self.assertIsNone(chart())
        sdk.emit(T+1000,120)


    def test_provider_age_cannot_be_extended_by_the_queue(self):
        wall=[T+1900];clock=[1000000000]
        b=GrowwCallbackInbox(INSTR,wall_clock=lambda:wall[0],clock=lambda:clock[0])
        self.addCleanup(b.close)
        sdk=SDK();b.subscribe(sdk);sdk.emit(T,100)
        wall[0]+=101;clock[0]+=101000000
        with self.assertRaisesRegex(RuntimeError,'stale_batch'):b.take(Event())
        self.assertEqual(len(b.pending),0)

    def test_provider_clock_rollback_rejects_queued_snapshot(self):
        wall=[T+1]
        b=GrowwCallbackInbox(INSTR,wall_clock=lambda:wall[0])
        self.addCleanup(b.close)
        sdk=SDK();b.subscribe(sdk);sdk.emit(T,100)
        wall[0]=T-1
        with self.assertRaisesRegex(RuntimeError,'stale_batch'):b.take(Event())

if __name__=='__main__':unittest.main()

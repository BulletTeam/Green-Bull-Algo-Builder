import unittest
from threading import Event
from time import monotonic,sleep
from uuid import uuid4
from dedicated_feed_worker import FeedKey,FeedError
from market_data_engine import MarketDataEngine

T=1796200000000
REV='a'*64
INSTR=[dict(exchange='NSE',segment='CASH',exchange_token='2885')]


def until(fn):
    end=monotonic()+3
    while monotonic()<end:
        value=fn()
        if value:return value
        sleep(.005)
    return fn()


class Feed:
    def __init__(self,rows):
        self.rows=list(rows)
        self.calls=0
    def get_ltp(self):
        self.calls+=1
        row=self.rows[min(self.calls-1,len(self.rows)-1)]
        if isinstance(row,Exception):raise row
        stamp,price=row
        return {'ltp':{'NSE':{'CASH':{'2885':{'tsInMillis':stamp,'ltp':price}}}}}


class Tests(unittest.TestCase):
    def setUp(self):
        self.e=MarketDataEngine(history_limit=2)
        self.addCleanup(self.e.close)
        self.key=FeedKey(uuid4(),uuid4(),'groww')

    def start(self,feed,key=None,**opts):
        closed=Event()
        settings=dict(wall_clock=lambda:T+5000,max_age_ms=10000,poll_ms=50)
        settings.update(opts)
        self.assertTrue(self.e.start_groww(key or self.key,REV,INSTR,lambda _:(feed,closed.set),**settings))
        return closed

    def chart(self,key=None):
        return self.e.candles(key or self.key,REV,'nse_cm','2885',60000)

    def test_pipeline_cache_dispatch_history(self):
        seen=[]
        closed=self.start(Feed([(T,100),(T+1,104),(T+1000,101)]),
                          strategy_handlers={'read_only':lambda rows:seen.extend(rows)})
        self.assertTrue(until(lambda:(self.chart() or {}).get('closed')))
        c=self.chart();self.assertEqual(c['closed'][0]['high'],'104')
        self.assertEqual(c['current']['close'],'101')
        self.assertEqual(self.e.latest(self.key,REV,'nse_cm','2885',60000)['ltp'],'101')
        self.assertTrue(until(lambda:len(seen)==3))
        self.assertTrue(all(not r['execution_eligible'] for r in seen))
        self.assertTrue(self.e.stop(self.key,REV))
        self.assertTrue(closed.is_set());self.assertIsNone(self.chart())

    def test_minute_ohlc_preserves_subsecond_extremes(self):
        from observation_candles import ObservationCandles
        c=ObservationCandles('groww_sdk_snapshot','nse_cm','2885',60)
        base=T//60000*60000
        for offset,price in ((0,100),(120,108),(340,93),(990,102),(59999,104)):
            self.assertIsNone(c.push(dict(source='groww_sdk_snapshot',segment='nse_cm',token='2885',
                broker_time_ms=base+offset,ltp=str(price),execution_eligible=False)))
        result=c.push(dict(source='groww_sdk_snapshot',segment='nse_cm',token='2885',
            broker_time_ms=base+60000,ltp='105',execution_eligible=False))
        self.assertEqual([result[k] for k in ('open','high','low','close')],['100','108','93','104'])
        self.assertFalse(result['complete'])
    def test_history_bound_and_no_gap_fill(self):
        self.start(Feed([(T,100),(T+1000,101),(T+3000,103),(T+5000,105)]))
        self.assertTrue(until(lambda:(self.chart() or {}).get('current',{}).get('close')=='105'))
        c=self.chart();self.assertEqual([b['start_ms'] for b in c['closed']],[T+1000,T+3000])
        self.assertIsNone(c['current']['volume']);self.assertFalse(c['current']['complete'])
        self.assertEqual(c['gaps']['count'],2)
        self.assertEqual([g['unobserved_buckets'] for g in c['gaps']['items']],[1,1])

    def test_owner_isolation_and_revision(self):
        other=FeedKey(uuid4(),self.key.account,'groww')
        self.start(Feed([(T,100)]));self.start(Feed([(T,200)]),other)
        self.assertTrue(until(self.chart));self.assertTrue(until(lambda:self.chart(other)))
        self.assertEqual(self.chart()['current']['close'],'100')
        self.assertEqual(self.chart(other)['current']['close'],'200')
        with self.assertRaises(FeedError):self.e.candles(self.key,'b'*64,'nse_cm','2885')
        self.e.stop(self.key,REV);self.assertIsNotNone(self.chart(other))

    def test_reconnect_resets_history(self):
        opened=[];closed=[]
        def factory(_):
            opened.append(1)
            feed=Feed([(T,100),ConnectionError()]) if len(opened)==1 else Feed([(T+1000,200)])
            return feed,lambda:closed.append(1)
        self.e.start_groww(self.key,REV,INSTR,factory,poll_ms=50,retry_ms=100,
                           wall_clock=lambda:T+1000)
        self.assertTrue(until(lambda:(self.chart() or {}).get('current',{}).get('close')=='200'))
        self.assertEqual(len(opened),2);self.assertEqual(len(closed),1)
        self.assertEqual(self.chart()['generation'],2);self.assertEqual(self.chart()['closed'],[])
        self.assertEqual(self.chart()['gaps']['items'][0]['reason'],'reconnect')
        self.assertEqual(self.chart()['gaps']['items'][0]['previous_generation'],1)

    def test_stale_or_failed_feed_not_served(self):
        self.start(Feed([(T,100),ValueError('fixture private')]))
        self.assertTrue(until(lambda:(self.e.status(self.key,REV) or {}).get('state')=='failed'))
        self.assertIsNone(self.chart())
        self.assertIsNone(self.e.latest(self.key,REV,'nse_cm','2885',60000))
        self.assertNotIn('fixture private',str(self.e.status(self.key,REV)))

    def test_invalid_scope_and_closed(self):
        with self.assertRaises(ValueError):
            self.e.start_groww(FeedKey(uuid4(),uuid4(),'kotak'),REV,INSTR,lambda _:None)
        self.assertTrue(self.e.close())
        with self.assertRaises(FeedError):
            self.e.start_groww(self.key,REV,INSTR,lambda _:None)

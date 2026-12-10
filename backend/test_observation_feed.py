import unittest
from unittest.mock import Mock
from groww_stream import GrowwLtpSnapshots
from observation_candles import ObservationCandles

T=1796200000000
I=dict(exchange='NSE',segment='CASH',exchange_token='2885')
def snap(t=T,p=100):
    return {'ltp':{'NSE':{'CASH':{'2885':{'tsInMillis':t,'ltp':p},'999':{'tsInMillis':t,'ltp':999}}}}}

class Tests(unittest.TestCase):
    def setUp(self):self.s=GrowwLtpSnapshots([I])
    def test_sdk_shape_and_dedup(self):
        feed=Mock();feed.get_ltp.return_value=snap(float(T))
        r=self.s.read(feed,T)[0];self.assertEqual((r['token'],r['ltp']),('2885','100'))
        self.assertFalse(r['execution_eligible']);self.assertEqual(self.s.read(feed,T),[])
        self.assertEqual(self.s.normalize(snap(T,101),T)[0]['ltp'],'101')
    def test_old_and_stale(self):
        self.assertEqual(self.s.normalize(snap(),T+2001),[])
        with self.assertRaisesRegex(ValueError,'receipt clock regressed'):
            self.s.normalize(snap(T+1),T+1)
        self.s.normalize(snap(T+2002),T+2002)
        self.assertEqual(self.s.normalize(snap(),T+2002),[])
    def test_invalid(self):
        for payload in (snap(T+1),snap(T,True),snap(T,'NaN'),snap(T,'1e-999')):
            with self.assertRaises(ValueError):self.s.normalize(payload,T)
        with self.assertRaises(ValueError):GrowwLtpSnapshots([I,I])
    def test_ohlc_and_gap(self):
        c=ObservationCandles('groww_sdk_snapshot','nse_cm','2885',1)
        for i,p in enumerate((100,104,98,102)):
            self.assertIsNone(c.push(self.s.normalize(snap(T+i,p),T+i)[0]))
        old=c.push(self.s.normalize(snap(T+5000,110),T+5000)[0])
        self.assertEqual([old[k] for k in ('open','high','low','close')],['100','104','98','102'])
        self.assertIsNone(old['volume']);self.assertFalse(old['complete'])
        self.assertEqual(c.snapshot()['start_ms'],T+5000)
    def test_scope_and_order(self):
        c=ObservationCandles('groww_sdk_snapshot','nse_cm','2885',5)
        r=self.s.normalize(snap(),T)[0];c.push(r)
        for row in ({**r,'token':'9'},{**r,'broker_time_ms':T-1},{**r,'execution_eligible':True}):
            with self.assertRaises(ValueError):c.push(row)
        self.assertEqual(c.snapshot()['observations'],1)
    def test_intervals(self):
        for i in (1,5,15,60,300,900,3600):
            c=ObservationCandles('groww_sdk_snapshot','nse_cm','2885',i)
            c.push(self.s.normalize(snap(T+i,100+i),T+i)[0]);self.assertEqual(c.snapshot()['interval_ms'],i*1000)
        with self.assertRaises(ValueError):ObservationCandles('s','e','t',True)

    def test_normalized_ticks_keep_session_alignment_and_gap(self):
        start=T+123000
        end=start+750000
        c=ObservationCandles('groww_sdk_snapshot','nse_cm','2885',300,
                             session_bounds=lambda _: (start,end))
        for t,price in ((start+1,100),(start+2,103)):
            self.assertIsNone(c.push(self.s.normalize(snap(t,price),t)[0]))
        t=start+601000
        closed=c.push(self.s.normalize(snap(t,110),t)[0])
        self.assertEqual((closed['start_ms'],closed['high']),(start,'103'))
        now=c.snapshot()
        self.assertEqual(now['unobserved_buckets_before'],1)
        self.assertEqual(now['end_ms'],end)
        self.assertEqual(now['last_observed_ms'],t)
        self.assertFalse(now['execution_eligible'])
        self.assertFalse(now['continuity_verified'])

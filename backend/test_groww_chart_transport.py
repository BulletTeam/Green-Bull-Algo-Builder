import multiprocessing as mp
import time
import unittest
from threading import Event
from groww_chart_transport import chart_factory, _send


def good(pipe,*args):
    _send(pipe,'verified')
    _send(pipe,'snapshot',ltp={'NSE':{'CASH':{'2885':{'tsInMillis':1,'ltp':'100'}}}})
    time.sleep(30)


def invalid(pipe,*args):
    _send(pipe,'snapshot',ltp={})


def ended(pipe,*args):
    _send(pipe,'verified');_send(pipe,'ended')


class Inbox:
    def __init__(self):
        self.rows=[];self.received=Event();self.failed=Event();self.closed=False
    def subscribe(self,feed):
        def cb(meta):
            self.rows.append(feed.get_ltp());self.received.set()
        feed.subscribe_ltp([dict(exchange='NSE',segment='CASH',exchange_token='2885')],cb)
    def transport_failed(self):self.failed.set()
    def close(self):self.closed=True


class Tests(unittest.TestCase):
    def test_relay_and_cleanup(self):
        before={p.pid for p in mp.active_children()}
        inbox=Inbox()
        close=chart_factory('fake','FIXTURE',child=good)(inbox)
        try:
            self.assertTrue(inbox.received.wait(2))
            self.assertEqual(inbox.rows[0]['ltp']['NSE']['CASH']['2885']['ltp'],'100')
        finally:close()
        self.assertEqual({p.pid for p in mp.active_children()},before)
        self.assertFalse(inbox.failed.is_set())

    def test_unverified_data_rejected(self):
        inbox=Inbox()
        with self.assertRaisesRegex(RuntimeError,'verification failed'):
            chart_factory('fake','FIXTURE',child=invalid)(inbox)
        self.assertTrue(inbox.closed);self.assertEqual(inbox.rows,[])

    def test_early_end(self):
        inbox=Inbox();close=chart_factory('fake','FIXTURE',child=ended)(inbox)
        try:self.assertTrue(inbox.failed.wait(2))
        finally:close()

    def test_invalid_settings(self):
        for kwargs in ({'seconds':1},{'startup_seconds':0},{'seconds':True}):
            with self.assertRaises(ValueError):chart_factory('fake','FIXTURE',**kwargs)
        with self.assertRaises(ValueError):chart_factory('fake','?')

if __name__=='__main__':unittest.main()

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


def silent_end(pipe,*args):
    _send(pipe,'verified')
    pipe.close()


def bad_after_verification(pipe,*args):
    _send(pipe,'verified');_send(pipe,'failed')


class Inbox:
    def __init__(self):
        self.rows=[];self.received=Event();self.failed=Event();self.closed=False;self.retryable=False
    def subscribe(self,feed):
        def cb(meta):
            self.rows.append(feed.get_ltp());self.received.set()
        feed.subscribe_ltp([dict(exchange='NSE',segment='CASH',exchange_token='2885')],cb)
    def transport_failed(self,*,retryable=False):self.retryable=retryable;self.failed.set()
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
        try:
            self.assertTrue(inbox.failed.wait(2));self.assertTrue(inbox.retryable)
        finally:close()

    def test_explicit_failure_not_retried(self):
        inbox=Inbox();close=chart_factory('fake','FIXTURE',child=bad_after_verification)(inbox)
        try:
            self.assertTrue(inbox.failed.wait(2));self.assertFalse(inbox.retryable)
        finally:close()

    def test_shared_deadline(self):
        from unittest.mock import patch
        with patch('groww_chart_transport.monotonic',return_value=100):
            factory=chart_factory('fake','FIXTURE',seconds=5,child=good)
        with patch('groww_chart_transport.monotonic',return_value=105):
            with self.assertRaisesRegex(RuntimeError,'deadline exhausted'):factory(Inbox())

    def test_market_window_does_not_extend_diagnostic(self):
        from unittest.mock import patch
        from groww_chart_transport import market_chart_factory
        with self.assertRaises(ValueError):chart_factory('fake','FIXTURE',seconds=121)
        with self.assertRaises(ValueError):market_chart_factory('fake','FIXTURE',seconds=22501)
        with patch('groww_chart_transport.monotonic',return_value=100):
            factory=market_chart_factory('fake','FIXTURE',seconds=600,child=good)
        with patch('groww_chart_transport.monotonic',return_value=700):
            with self.assertRaisesRegex(RuntimeError,'deadline exhausted'):factory(Inbox())

    def test_invalid_settings(self):
        for kwargs in ({'seconds':1},{'startup_seconds':0},{'seconds':True}):
            with self.assertRaises(ValueError):chart_factory('fake','FIXTURE',**kwargs)
        with self.assertRaises(ValueError):chart_factory('fake','?')


    def test_silent_child_exit_is_not_a_reconnect_signal(self):
        inbox=Inbox();close=chart_factory('fake','FIXTURE',child=silent_end)(inbox)
        try:
            self.assertTrue(inbox.failed.wait(2));self.assertFalse(inbox.retryable)
        finally:close()

    def test_cleanup_is_idempotent(self):
        inbox=Inbox();close=chart_factory('fake','FIXTURE',child=good)(inbox)
        close();close()
        self.assertFalse(inbox.failed.is_set())

if __name__=='__main__':unittest.main()

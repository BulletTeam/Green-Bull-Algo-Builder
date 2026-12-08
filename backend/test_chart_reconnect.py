import unittest
from threading import Event
from groww_callback import GrowwCallbackInbox
from groww_chart_transport import chart_factory, _send

INSTR=[dict(exchange='NSE',segment='CASH',exchange_token='2885')]
T=1796200000000


def end(pipe,*args):
    _send(pipe,'verified');_send(pipe,'ended')


def observation_then_wait(pipe,*args):
    import time
    _send(pipe,'verified')
    _send(pipe,'snapshot',ltp={'NSE':{'CASH':{'2885':{'tsInMillis':T,'ltp':'100'}}}})
    time.sleep(30)


class SDK:
    def subscribe_ltp(self,instruments,on_data_received):self.cb=on_data_received
    def get_ltp(self):return self.snapshot
    def emit(self,stamp,price):
        self.snapshot={'ltp':{'NSE':{'CASH':{'2885':{'tsInMillis':stamp,'ltp':price}}}}}
        self.cb(None)


class Tests(unittest.TestCase):
    def inbox(self,**kwargs):
        box=GrowwCallbackInbox(INSTR,wall_clock=lambda:T+1000,**kwargs)
        self.addCleanup(box.close)
        return box

    def test_explicit_transport_end_is_retryable(self):
        box=self.inbox();close=chart_factory('fake','FIXTURE',child=end)(box)
        try:
            with self.assertRaises(ConnectionError):box.take(Event())
        finally:close()

    def test_overflow_cannot_be_reclassified(self):
        box=self.inbox(max_batches=1);sdk=SDK();box.subscribe(sdk)
        sdk.emit(T,100);sdk.emit(T+1,101);box.transport_failed(retryable=True)
        with self.assertRaisesRegex(RuntimeError,'backpressure'):box.take(Event())

    def test_bad_snapshot_cannot_be_reclassified(self):
        box=self.inbox();sdk=SDK();box.subscribe(sdk)
        sdk.emit(T,'NaN');box.transport_failed(retryable=True)
        with self.assertRaisesRegex(RuntimeError,'snapshot_failed'):box.take(Event())

    def test_default_failure_is_not_retryable(self):
        box=self.inbox();box.transport_failed()
        with self.assertRaisesRegex(RuntimeError,'transport_failed'):box.take(Event())

    def test_normal_relay_close_revokes_queued_observations(self):
        from time import monotonic,sleep
        box=self.inbox()
        close=chart_factory('fake','FIXTURE',child=observation_then_wait)(box)
        try:
            deadline=monotonic()+3
            while monotonic()<deadline:
                with box.cv:
                    if box.pending:break
                sleep(.01)
            with box.cv:self.assertTrue(box.pending)
            close()
            self.assertIsNone(box.take(Event()))
            self.assertTrue(box.closed)
            self.assertFalse(box.pending)
            self.assertIsNone(box.error)
        finally:close()

if __name__=='__main__':unittest.main()

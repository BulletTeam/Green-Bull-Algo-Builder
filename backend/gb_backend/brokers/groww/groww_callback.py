"""Bounded SDK callback-to-worker bridge; not a verified exchange tick tape."""
from collections import deque
from threading import Condition
from time import monotonic_ns, time_ns
from groww_stream import GrowwLtpSnapshots


class GrowwCallbackInbox:
    def __init__(self, instruments, *, max_age_ms=2000, max_batches=32,
                 wall_clock=lambda:time_ns()//1000000, clock=monotonic_ns):
        if type(max_batches) is not int or not 1<=max_batches<=64:
            raise ValueError('invalid callback capacity')
        self.adapter=GrowwLtpSnapshots(instruments,max_age_ms)
        self.wall_clock=wall_clock
        self.clock=clock
        self.max_age_ns=max_age_ms*1000000
        self.max_batches=max_batches
        self.cv=Condition()
        self.pending=deque()
        self.closed=False
        self.error=None
        self.retryable=False
        self.bound=False

    def subscribe(self,feed):
        """Call once on a fresh authorized SDK feed; caller owns consume/stop."""
        with self.cv:
            if self.bound or self.closed or self.error:
                raise RuntimeError('callback inbox unavailable')
            self.bound=True

        def on_data_received(meta):
            # Serialize callbacks including SDK snapshot reads. No user code or
            # network order submission runs in the callback.
            with self.cv:
                if self.closed or self.error:return
                received=self.clock()
                try:
                    rows=self.adapter.normalize(feed.get_ltp(),self.wall_clock())
                    if not rows:return
                    if len(self.pending)>=self.max_batches:
                        self.error='callback_backpressure'
                    else:self.pending.append((rows,received))
                except Exception:
                    self.error='callback_snapshot_failed'
                if self.error:self.pending.clear()
                self.cv.notify_all()

        try:
            feed.subscribe_ltp(self.adapter.subscriptions(),on_data_received=on_data_received)
        except Exception:
            self.close()
            raise

    def transport_failed(self,*,retryable=False):
        """Trusted lifecycle must report a stopped or failed transport."""
        with self.cv:
            if not self.closed and not self.error:
                self.retryable=retryable is True
                self.error='callback_transport_failed'
                self.pending.clear()
                self.cv.notify_all()

    def take(self,cancel):
        with self.cv:
            while not self.pending and not self.error and not self.closed and not cancel.is_set():
                self.cv.wait(.05)
            if self.error:
                if self.retryable:raise ConnectionError(self.error)
                raise RuntimeError(self.error)
            if self.closed or cancel.is_set():return None
            rows,received=self.pending.popleft()
            elapsed=self.clock()-received
            now=self.wall_clock()
            # Queue freshness alone is insufficient: a broker snapshot may
            # already have consumed most of its freshness budget at receipt.
            if (not 0<=elapsed<=self.max_age_ns
                    or any(not 0<=now-row['broker_time_ms']<=self.adapter.max_age_ms for row in rows)):
                self.error='callback_stale_batch'
                self.pending.clear()
                self.cv.notify_all()
                raise RuntimeError(self.error)
            return rows,received

    def close(self):
        with self.cv:
            self.closed=True
            self.pending.clear()
            self.cv.notify_all()

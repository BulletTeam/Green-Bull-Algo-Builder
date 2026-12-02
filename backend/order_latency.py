"""Local monotonic order lifecycle telemetry, simulation only; no transport."""
from collections import deque
from threading import Lock
from time import monotonic_ns
from uuid import UUID


class OrderLatency:
    def __init__(self, capacity=1024, clock=monotonic_ns):
        if type(capacity) is not int or not 1 <= capacity <= 10000:
            raise ValueError('invalid capacity')
        self.capacity = capacity
        self.clock = clock
        self.lock = Lock()
        self.pending = {}
        self.samples = deque(maxlen=capacity)
        self.unknown = 0

    def begin(self, request_id):
        if not isinstance(request_id, UUID):
            raise ValueError('invalid request id')
        with self.lock:
            if request_id in self.pending or len(self.pending) >= self.capacity:
                raise ValueError('duplicate or capacity')
            self.pending[request_id] = (self.clock(), None)

    def submitted(self, request_id):
        with self.lock:
            start, sent = self.pending[request_id]
            now = self.clock()
            if sent is not None or now < start:
                raise ValueError('invalid submission')
            self.pending[request_id] = (start, now)

    def finish(self, request_id, outcome):
        if outcome not in ('simulated_ack', 'simulated_reject', 'unknown'):
            raise ValueError('invalid outcome')
        with self.lock:
            start, sent = self.pending[request_id]
            now = self.clock()
            if now < start or (sent is not None and now < sent):
                raise ValueError('invalid clock')
            if outcome != 'unknown' and sent is None:
                raise ValueError('submission required')
            del self.pending[request_id]
            if outcome == 'unknown':
                self.unknown += 1
                return
            self.samples.append(((sent-start)/1e6, (now-sent)/1e6, (now-start)/1e6))

    def metrics(self):
        with self.lock:
            def pct(i, p):
                values = sorted(row[i] for row in self.samples)
                return values[(len(values)*p+99)//100-1] if values else None
            return {'mode':'simulation', 'pending':len(self.pending), 'unknown':self.unknown,
                    'sample_count':len(self.samples), 'live_orders_enabled':False,
                    **{f'{name}_p{p}_ms':pct(i,p) for i,name in enumerate(
                        ('prepare','simulated_ack','total')) for p in (50,95,99)}}

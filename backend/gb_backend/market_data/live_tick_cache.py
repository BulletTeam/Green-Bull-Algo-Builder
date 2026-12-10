"""Connection-local latest-tick cache; never an execution price authority."""
from collections import deque
from copy import deepcopy
from threading import Lock
from time import monotonic_ns


class LiveTickCache:
    def __init__(self, capacity=256, samples=4096, clock=monotonic_ns):
        if type(capacity) is not int or not 1 <= capacity <= 10000:
            raise ValueError('invalid capacity')
        if type(samples) is not int or not 1 <= samples <= 65536:
            raise ValueError('invalid sample count')
        self.capacity = capacity
        self.clock = clock
        self.lock = Lock()
        self.rows = {}
        self.latencies = deque(maxlen=samples)
        self.generation = 0
        self.connected = False
        self.batches = 0
        self.ticks = 0
        self.superseded_ticks = 0

    def start(self):
        with self.lock:
            self.generation += 1
            self.rows.clear()
            self.connected = True
            return self.generation

    def disconnect(self, generation):
        with self.lock:
            if generation == self.generation:
                self.connected = False
                self.rows.clear()

    def publish(self, generation, rows, received_ns):
        # Called only by the validated broker decoder, not an HTTP input.
        if not isinstance(rows, list) or not 1 <= len(rows) <= 20000:
            raise ValueError('invalid batch')
        prepared = {}
        for row in rows:
            if not isinstance(row, dict) or row.get('execution_eligible') is not False:
                raise ValueError('invalid provenance')
            segment, index, token = row.get('segment'), row.get('index'), row.get('token')
            if (not isinstance(segment, str) or not segment or len(segment)>32
                    or not isinstance(token, str) or not token or len(token)>64
                    or (index is not None and (not isinstance(index,str) or not index or len(index)>128))):
                raise ValueError('invalid tick identity')
            key = (segment, index, token)
            prepared[key] = deepcopy(row)
        with self.lock:
            if not self.connected or generation != self.generation:
                raise ValueError('inactive generation')
            now = self.clock()
            if type(received_ns) is not int or not 0 <= received_ns <= now:
                raise ValueError('invalid receipt clock')
            if len(self.rows.keys() | prepared.keys()) > self.capacity:
                self.connected = False
                self.rows.clear()
                raise ValueError('cache capacity exceeded')
            # A delayed producer must not overwrite a newer local receipt.
            # Multiple updates from the same receipt retain decoder order.
            for key, value in prepared.items():
                prior = self.rows.get(key)
                if prior is not None and prior[0] > received_ns:
                    self.superseded_ticks += 1
                    continue
                self.rows[key] = (received_ns, value)
            self.ticks += len(rows)
            self.batches += 1
            self.latencies.append(now - received_ns)

    def latest(self, segment, token, max_age_ms, *, index=None):
        if type(max_age_ms) is not int or not 1 <= max_age_ms <= 60000:
            raise ValueError('invalid age limit')
        with self.lock:
            entry = self.rows.get((segment, index, token)) if self.connected else None
            if entry is None:
                return None
            age = self.clock() - entry[0]
            if age < 0 or age > max_age_ms * 1000000:
                return None
            return {**deepcopy(entry[1]), 'local_receipt_age_ms': age / 1000000,
                    'execution_eligible': False}

    def metrics(self):
        with self.lock:
            values = sorted(self.latencies)
            def percentile(p):
                return values[(len(values)*p+99)//100-1]/1000000 if values else None
            return {'batches': self.batches, 'ticks': self.ticks, 'superseded_ticks': self.superseded_ticks, 'sample_count': len(values),
                    'receive_to_cache_p50_ms': percentile(50), 'receive_to_cache_p95_ms': percentile(95),
                    'receive_to_cache_p99_ms': percentile(99), 'connected': self.connected,
                    'cached_instruments': len(self.rows), 'execution_eligible': False}

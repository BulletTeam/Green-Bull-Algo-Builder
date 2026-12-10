"""Bounded local monotonic order lifecycle telemetry; simulation only.

The class records preparation and observed terminal response latency, not
exchange fills or live broker latency. Rejections and unknown responses are
separate populations. A pending request must never become an implicit fill.
"""
from collections import deque
from threading import Lock
from time import monotonic_ns
from uuid import UUID


class OrderLatency:
    OUTCOMES = ("simulated_ack", "simulated_reject", "unknown")

    def __init__(self, capacity=1024, clock=monotonic_ns):
        if type(capacity) is not int or not 1 <= capacity <= 10000:
            raise ValueError("invalid capacity")
        if not callable(clock):
            raise ValueError("invalid clock")
        self.capacity = capacity
        self.clock = clock
        self.lock = Lock()
        self.pending = {}
        self.samples = deque(maxlen=capacity)
        self.recent = deque()
        self.recent_ids = set()
        self.counts = dict.fromkeys(self.OUTCOMES, 0)
        self.evicted_samples = 0

    def _now(self):
        value = self.clock()
        if type(value) is not int or value < 0:
            raise ValueError("invalid monotonic clock")
        return value

    @staticmethod
    def _id(request_id):
        if not isinstance(request_id, UUID):
            raise ValueError("invalid request id")

    def begin(self, request_id):
        self._id(request_id)
        with self.lock:
            if (request_id in self.pending or request_id in self.recent_ids
                    or len(self.pending) >= self.capacity):
                raise ValueError("duplicate or capacity")
            self.pending[request_id] = (self._now(), None)

    def submitted(self, request_id):
        self._id(request_id)
        with self.lock:
            start, sent = self.pending[request_id]
            now = self._now()
            if sent is not None or now < start:
                raise ValueError("invalid submission")
            self.pending[request_id] = (start, now)

    def finish(self, request_id, outcome):
        self._id(request_id)
        if outcome not in self.OUTCOMES:
            raise ValueError("invalid outcome")
        with self.lock:
            start, sent = self.pending[request_id]
            now = self._now()
            if now < start or (sent is not None and now < sent):
                raise ValueError("invalid clock")
            if outcome != "unknown" and sent is None:
                raise ValueError("submission required")
            del self.pending[request_id]
            if len(self.recent) >= self.capacity:
                self.recent_ids.remove(self.recent.popleft())
            self.recent.append(request_id)
            self.recent_ids.add(request_id)
            self.counts[outcome] += 1
            if outcome == "unknown":
                return
            if len(self.samples) == self.capacity:
                self.evicted_samples += 1
            self.samples.append((outcome, (sent-start)/1e6,
                                 (now-sent)/1e6, (now-start)/1e6))

    def metrics(self):
        with self.lock:
            def pct(rows, index, percentile):
                values = sorted(row[index] for row in rows)
                return values[(len(values)*percentile+99)//100-1] if values else None

            all_rows = list(self.samples)
            ack = [row for row in all_rows if row[0] == "simulated_ack"]
            reject = [row for row in all_rows if row[0] == "simulated_reject"]
            data = {"mode": "simulation", "pending": len(self.pending),
                    "unknown": self.counts["unknown"], "sample_count": len(all_rows),
                    "ack_sample_count": len(ack), "reject_sample_count": len(reject),
                    "completed_ack": self.counts["simulated_ack"],
                    "completed_reject": self.counts["simulated_reject"],
                    "evicted_samples": self.evicted_samples,
                    "sample_capacity": self.capacity,
                    "live_orders_enabled": False}
            for p in (50,95,99):
                data.update({
                    f"prepare_p{p}_ms": pct(all_rows,1,p),
                    f"simulated_ack_p{p}_ms": pct(ack,2,p),
                    f"simulated_reject_p{p}_ms": pct(reject,2,p),
                    f"total_p{p}_ms": pct(all_rows,3,p),
                    f"ack_total_p{p}_ms": pct(ack,3,p),
                    f"reject_total_p{p}_ms": pct(reject,3,p)})
            return data

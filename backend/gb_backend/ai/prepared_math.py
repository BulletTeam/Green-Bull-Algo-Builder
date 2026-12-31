"""Bounded public stored-market computation with foreground admission priority.

Every caller must obtain current authorized source evidence first. Never put
private account records, credentials, user sessions or live signals here.
This cache is exact-source keyed; it is not a shortcut around authorization.
"""
from collections import OrderedDict, deque
from concurrent.futures import Future, TimeoutError as FutureTimeout
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from threading import Condition, Lock, local
from time import monotonic


class PreparedBusy(RuntimeError):
    """The computation budget is occupied; no result was manufactured."""


_background = ContextVar("prepared_background", default=False)


@contextmanager
def background_preparation():
    token = _background.set(True)
    try:
        yield
    finally:
        _background.reset(token)


class PreparedMath:
    def __init__(self, max_bytes=8*1024*1024, max_entries=128, max_inflight=4,
                 max_pending=8, wait_seconds=3):
        if any(type(v) is not int or v < 1 for v in
               (max_bytes, max_entries, max_inflight, max_pending)):
            raise ValueError("invalid cache budget")
        if type(wait_seconds) not in (int, float) or not 0 < wait_seconds <= 15:
            raise ValueError("invalid computation wait budget")
        self.max_bytes = max_bytes
        self.max_entries = max_entries
        self.max_inflight = max_inflight
        self.max_pending = max_pending
        self.wait_seconds = wait_seconds
        self.lock = Lock()
        self.condition = Condition(self.lock)
        self.entries = OrderedDict()
        self.flights = {}
        self.queue = deque()
        self.followers = 0
        self.running = 0
        self.bytes = 0
        self.active = local()
        self.counters = dict(hit=0, miss=0, joined=0, evicted=0, bypassed=0,
                             rejected=0, deferred=0, peak_running=0,
                             compute_count=0, compute_ms=0, queue_wait_ms=0)

    @staticmethod
    def encode(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode()

    @staticmethod
    def key(method, source):
        # Stream canonical input into the digest rather than retaining a
        # second complete serialized copy of large histories in memory.
        digest = sha256()
        size = 0
        encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                                   ensure_ascii=False, allow_nan=False)
        for part in encoder.iterencode([method, source]):
            raw = part.encode()
            digest.update(raw)
            size += len(raw)
        return digest.digest(), size

    def _busy(self, background):
        self.counters["deferred" if background else "rejected"] += 1
        raise PreparedBusy("prepared computation budget busy")

    def get(self, method, source, compute):
        if not callable(compute):
            raise ValueError("invalid calculation callback")
        key, size = self.key(method, source)
        active = getattr(self.active, "keys", None)
        if active is None:
            active = self.active.keys = set()
        if key in active or len(active) >= 8:
            raise ValueError("recursive or excessively nested prepared calculation")
        nested = bool(active)
        active.add(key)
        try:
            return self._get(key, size, compute, nested, _background.get())
        finally:
            active.remove(key)

    def _get(self, key, size, compute, nested, background):
        started = monotonic()
        deadline = started + self.wait_seconds
        ticket = None
        follower = False
        outer = False
        cacheable = size <= self.max_bytes
        with self.condition:
            if not cacheable:
                self.counters["bypassed"] += 1
            try:
                while True:
                    cached = self.entries.get(key)
                    if cached is not None:
                        self.entries.move_to_end(key)
                        self.counters["hit"] += 1
                        return json.loads(cached)
                    future = self.flights.get(key)
                    if future is not None:
                        # A nested callback must never wait on another leader:
                        # that leader might depend on this thread's outer work.
                        if nested:
                            raise ValueError("nested prepared calculation would wait")
                        if background:
                            self._busy(True)
                        if ticket is not None:
                            self.queue.remove(ticket)
                            ticket = None
                        if len(self.queue) + self.followers >= self.max_pending:
                            self._busy(False)
                        self.followers += 1
                        self.counters["joined"] += 1
                        follower = True
                        break
                    if nested:
                        # Nested synchronous work stays within its outer slot;
                        # it cannot start another worker or block on a slot.
                        break
                    foreground_turn = not self.queue or self.queue[0] is ticket
                    background_limit = max(1, self.max_inflight - 1)
                    if (self.running < self.max_inflight and foreground_turn
                            and (not background or
                                 (not self.queue and self.running < background_limit))):
                        self.running += 1
                        outer = True
                        self.counters["peak_running"] = max(
                            self.counters["peak_running"], self.running)
                        break
                    if background:
                        self._busy(True)
                    if ticket is None:
                        if len(self.queue) + self.followers >= self.max_pending:
                            self._busy(False)
                        ticket = object()
                        self.queue.append(ticket)
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        self._busy(False)
                    self.condition.wait(remaining)
                if not follower:
                    future = Future()
                    self.flights[key] = future
                    self.counters["miss"] += 1
                self.counters["queue_wait_ms"] += round((monotonic() - started) * 1000)
            finally:
                if ticket is not None:
                    self.queue.remove(ticket)
                self.condition.notify_all()

        if follower:
            try:
                try:
                    raw = future.result(timeout=max(0, deadline - monotonic()))
                except FutureTimeout:
                    if future.done():
                        raw = future.result()  # preserve actual callback exception
                    else:
                        with self.condition:
                            self._busy(False)
                return json.loads(raw)
            finally:
                with self.condition:
                    self.followers -= 1
                    self.condition.notify_all()

        began = monotonic()
        try:
            value = self.encode(compute())
            with self.condition:
                if cacheable and len(value) <= self.max_bytes:
                    while self.entries and (self.bytes + len(value) > self.max_bytes
                                            or len(self.entries) >= self.max_entries):
                        _, removed = self.entries.popitem(last=False)
                        self.bytes -= len(removed)
                        self.counters["evicted"] += 1
                    self.entries[key] = value
                    self.bytes += len(value)
            future.set_result(value)
            return json.loads(value)
        except BaseException as exc:
            if not future.done():
                future.set_exception(exc)
            raise
        finally:
            with self.condition:
                self.flights.pop(key, None)
                if outer:
                    self.running -= 1
                    self.counters["compute_count"] += 1
                    self.counters["compute_ms"] += round((monotonic() - began) * 1000)
                self.condition.notify_all()

    def invalidate_idle(self, authorize_and_record):
        """Bounded public cache recovery under the condition and permission lock.

        Callback must authorize, record and invoke apply within its transaction.
        A failed journal or commit restores the exact original idle cache. Busy
        computations are never interrupted, waited on, or retried.
        """
        if not callable(authorize_and_record):
            raise ValueError("authorization callback required")
        with self.condition:
            busy = bool(self.flights or self.running or self.queue or self.followers)
            outcome = "busy" if busy else "recovered"
            old_entries, old_bytes, old_evictions = self.entries, self.bytes, self.counters["evicted"]
            applied = False
            def apply():
                nonlocal applied
                if applied:
                    raise RuntimeError("duplicate cache action")
                if not busy:
                    self.counters["evicted"] += len(self.entries)
                    self.entries = OrderedDict()
                    self.bytes = 0
                applied = True
            try:
                authorize_and_record(outcome, apply)
                if not applied:
                    raise RuntimeError("cache action not authorized")
            except BaseException:
                self.entries, self.bytes, self.counters["evicted"] = old_entries, old_bytes, old_evictions
                raise
            return outcome

    def stats(self):
        with self.condition:
            return dict(self.counters, entries=len(self.entries), bytes=self.bytes,
                        inflight=len(self.flights), running=self.running,
                        pending=len(self.queue)+self.followers,
                        foreground_queued=len(self.queue))


PUBLIC_MATH = PreparedMath()


def prepared_daily_metrics(bars):
    from .instrument_research import summarize
    from .research_risk import risk_metrics
    return PUBLIC_MATH.get("daily-metrics-v1", bars,
                           lambda: {**summarize(bars), **risk_metrics(bars)})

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
from functools import lru_cache
from importlib.resources import files
import sys
import json
from threading import Condition, Lock, local
from time import monotonic


class PreparedBusy(RuntimeError):
    """The computation budget is occupied; no result was manufactured."""


_background = ContextVar("prepared_background", default=False)

# Fixed public computations only; no source keys, account or instrument labels.
PUBLIC_METHODS = ("daily-metrics-v1", "chart-sma-v1", "workspace-calendar-periods-v6",
                  "lab-evidence-v4", "scan-configurable-indicator-v1")
LATENCY_SAMPLES = 128


def _latency_bucket():
    return dict(counts=dict(requests=0, warm_hits=0, cold_leaders=0, joined=0,
                            rejected=0, deferred=0, errors=0, durable_hits=0, durable_writes=0),
                **{name: deque(maxlen=LATENCY_SAMPLES)
                   for name in ("cold", "warm", "joined_latency", "admission")})


def _distribution(values):
    ordered = sorted(values)
    n = len(ordered)
    return dict(samples=n, **{f"p{p}_ms": ordered[(p*n+99)//100-1] if n else None
                              for p in (50, 95, 99)})


@lru_cache(maxsize=1)
def public_math_fingerprint():
    """Fingerprint only the bounded installed canonical source implementations.

    A method label alone is not a durable algorithm identity. A changed
    canonical implementation or Python runtime invalidates old disk keys even
    if a developer accidentally omits a method version bump. If source is not
    packaged or cannot be read, optional durable reuse remains disabled.
    """
    digest=sha256(b"green-bull-public-prepared-implementation-v1\0")
    digest.update(repr((sys.implementation.name,sys.version_info[:3])).encode("ascii"))
    try:
        package=files(__package__)
        for name in ("instrument_research.py","research_risk.py","prepared_math.py","prepared_public_store.py"):
            with package.joinpath(name).open("rb") as source:
                raw=source.read(128*1024+1)
            if not raw or len(raw)>128*1024:return None
            digest.update(name.encode("ascii"));digest.update(len(raw).to_bytes(4,"big"));digest.update(raw)
        return digest.digest()
    except (OSError,TypeError,AttributeError,ImportError):return None


def public_disk_key(key):
    fingerprint=public_math_fingerprint()
    if fingerprint is None:return None
    if type(key) is not bytes or len(key)!=32:raise ValueError("invalid public prepared source digest")
    return sha256(b"green-bull-public-disk-key-v1\0"+fingerprint+key).digest()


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
        # Background catalog sweeps may use spare capacity, never displace a
        # result already requested by foreground work.
        self.foreground_entries = set()
        self.foreground_flights = set()
        self.flights = {}
        self.queue = deque()
        self.followers = 0
        self.running = 0
        # Warm cached decode uses an independent bounded reader slot.
        self.warm_readers = 0
        # Fingerprinting is CPU work too; bound it before walking the source.
        self.fingerprinting = 0
        self.bytes = 0
        self.active = local()
        self.domain_latency = {method: _latency_bucket() for method in PUBLIC_METHODS}
        self.public_store = None
        self.public_store_suppressed = False
        # Exact canonical public results only. A background miss is an
        # eligible RAM value, not permission to churn the restart cache.
        # Entries are removed with their LRU victim or unretained flight.
        self.durable_states = {}
        self.durable_hits = self.durable_writes = 0
        self.counters = dict(hit=0, miss=0, joined=0, evicted=0, bypassed=0,
                             rejected=0, deferred=0, peak_running=0,
                             peak_warm_readers=0, peak_fingerprinting=0, background_retention_skipped=0, compute_count=0, compute_ms=0, queue_wait_ms=0)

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

    def _busy(self, background, trace=None):
        outcome = "deferred" if background else "rejected"
        self.counters[outcome] += 1
        if trace is not None:
            trace["outcome"] = outcome
        raise PreparedBusy("prepared computation budget busy")

    def _record_latency(self, method, trace, started):
        if trace is None:
            return
        elapsed = max(0, round((monotonic() - started) * 1000, 3))
        with self.condition:
            bucket = self.domain_latency[method]
            counts = bucket["counts"]
            counts["requests"] += 1
            path, outcome = trace.get("path"), trace.get("outcome")
            if path == "cold":
                counts["cold_leaders"] += 1
            elif path == "joined_latency":
                counts["joined"] += 1
            if outcome == "completed":
                if path == "warm":
                    counts["warm_hits"] += 1
                bucket[path].append(elapsed)
            elif outcome in ("rejected", "deferred", "errors"):
                counts[outcome] += 1
            if "admission_ms" in trace:
                bucket["admission"].append(trace["admission_ms"])

    def _fingerprint(self, method, source, background, trace):
        # Independent admission: no source walk under the scheduler mutex,
        # and no unbounded queue of readers before the established work budget.
        # Nested synchronous calculations never wait for a fingerprint slot.
        with self.condition:
            limit = max(1, self.max_inflight - 1) if background else self.max_inflight
            if self.fingerprinting >= limit:
                self._busy(background, trace)
            self.fingerprinting += 1
            self.counters["peak_fingerprinting"] = max(
                self.counters["peak_fingerprinting"], self.fingerprinting)
        try:
            return self.key(method, source)
        finally:
            with self.condition:
                self.fingerprinting -= 1
                self.condition.notify_all()

    def get(self, method, source, compute):
        return self._request(method, source, compute)

    def _request(self, method, source, compute, *, keyed=False, after=None):
        if not callable(compute):
            raise ValueError("invalid calculation callback")
        trace = {} if isinstance(method, str) and method in PUBLIC_METHODS else None
        started = monotonic() if trace is not None else None
        try:
            active = getattr(self.active, "keys", None)
            if active is None:
                active = self.active.keys = set()
            if len(active) >= 8:
                raise ValueError("recursive or excessively nested prepared calculation")
            background = _background.get()
            key, size = self._fingerprint(method, source, background, trace)
            if key in active:
                raise ValueError("recursive or excessively nested prepared calculation")
            nested = bool(active)
            active.add(key)
            try:
                callback = (lambda: compute(key)) if keyed else compute
                result = self._get(key, size, callback, nested, background, trace, after=after)
                if trace is not None:
                    trace["outcome"] = "completed"
                return result
            finally:
                active.remove(key)
        except BaseException:
            if trace is not None and trace.get("outcome") not in ("rejected", "deferred"):
                trace["outcome"] = "errors"
            raise
        finally:
            self._record_latency(method, trace, started)

    def _get(self, key, size, compute, nested, background, trace=None, *, after=None):
        started = monotonic()
        deadline = started + self.wait_seconds
        ticket = None
        follower = False
        outer = False
        cached = None
        cacheable = size <= self.max_bytes
        with self.condition:
            if not cacheable:
                self.counters["bypassed"] += 1
            try:
                while True:
                    cached = self.entries.get(key)
                    if cached is not None:
                        warm_limit = max(1, self.max_inflight - 1) if background else self.max_inflight
                        if self.warm_readers >= warm_limit:
                            self._busy(background, trace)
                        self.warm_readers += 1
                        self.counters["peak_warm_readers"] = max(
                            self.counters["peak_warm_readers"], self.warm_readers)
                        if not background:
                            self.foreground_entries.add(key)
                        # A background sweep must not refresh the foreground
                        # recency order and displace a more recently used chart.
                        if not background or key not in self.foreground_entries:
                            self.entries.move_to_end(key)
                        self.counters["hit"] += 1
                        if trace is not None:
                            trace["path"] = "warm"
                        # The LRU stores immutable bytes. Retain a reference
                        # and release the shared scheduler lock before decode;
                        # a large warm result must not block another domain.
                        break
                    future = self.flights.get(key)
                    if future is not None:
                        # A nested callback must never wait on another leader:
                        # that leader might depend on this thread's outer work.
                        if nested:
                            raise ValueError("nested prepared calculation would wait")
                        if background:
                            self._busy(True, trace)
                        if ticket is not None:
                            self.queue.remove(ticket)
                            ticket = None
                        if len(self.queue) + self.followers >= self.max_pending:
                            self._busy(False, trace)
                        self.followers += 1
                        # An admitted foreground caller following a background
                        # leader makes this exact in-flight result foreground.
                        self.foreground_flights.add(key)
                        self.counters["joined"] += 1
                        if trace is not None:
                            trace["path"] = "joined_latency"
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
                        self._busy(True, trace)
                    if ticket is None:
                        if len(self.queue) + self.followers >= self.max_pending:
                            self._busy(False, trace)
                        ticket = object()
                        self.queue.append(ticket)
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        self._busy(False, trace)
                    self.condition.wait(remaining)
                if cached is None and not follower:
                    future = Future()
                    self.flights[key] = future
                    self.counters["miss"] += 1
                    if trace is not None:
                        trace["path"] = "cold"
                if cached is None:
                    self.counters["queue_wait_ms"] += round((monotonic() - started) * 1000)
            finally:
                if trace is not None:
                    trace["admission_ms"] = max(0, round((monotonic() - started) * 1000, 3))
                if ticket is not None:
                    self.queue.remove(ticket)
                self.condition.notify_all()

        if cached is not None:
            # Warm decoding is part of end-to-end warm latency, not admission.
            try:
                value=json.loads(cached)
                if after is not None and not background:after(key,value)
                return value
            finally:
                with self.condition:
                    self.warm_readers -= 1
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
                            self._busy(False, trace)
                value = json.loads(raw)
                with self.condition:
                    current = self.entries.get(key)
                    if current == raw:
                        self.foreground_entries.add(key)
                        self.entries.move_to_end(key)
                    elif (current is None and cacheable and len(raw) <= self.max_bytes
                          and self.flights.get(key) in (None, future)):
                        # A foreground caller can join a completed background
                        # flight after its retention decision. Promote the
                        # exact bytes only if no different flight is present.
                        self._retain(key, raw, foreground=True)
                if after is not None and not background:after(key,value)
                return value
            finally:
                with self.condition:
                    self.followers -= 1
                    self.condition.notify_all()

        began = monotonic()
        try:
            value = self.encode(compute())
            with self.condition:
                if cacheable and len(value) <= self.max_bytes:
                    self._retain(key, value, foreground=not background or key in self.foreground_flights)
            future.set_result(value)
            decoded=json.loads(value)
            if after is not None and not background:after(key,decoded)
            return decoded
        except BaseException as exc:
            if not future.done():
                future.set_exception(exc)
            raise
        finally:
            with self.condition:
                self.flights.pop(key, None)
                self.foreground_flights.discard(key)
                if key not in self.entries:self.durable_states.pop(key,None)
                if outer:
                    self.running -= 1
                    self.counters["compute_count"] += 1
                    self.counters["compute_ms"] += round((monotonic() - began) * 1000)
                self.condition.notify_all()

    def _retain(self, key, value, *, foreground):
        """Called with the condition held; plan eviction before mutating LRU."""
        # Within each class, retain the existing least-recently-used order.
        # Foreground may reclaim background first; background may only reclaim
        # other background entries. If it cannot fit, leave all entries intact.
        needed_bytes = max(0, self.bytes + len(value) - self.max_bytes)
        needed_entries = max(0, len(self.entries) + 1 - self.max_entries)
        candidates = []
        if needed_bytes or needed_entries:
            candidates = [k for k in self.entries if k not in self.foreground_entries]
            if foreground:
                candidates.extend(k for k in self.entries if k in self.foreground_entries)
        victims, freed = [], 0
        for candidate in candidates:
            if freed >= needed_bytes and len(victims) >= needed_entries:
                break
            victims.append(candidate)
            freed += len(self.entries[candidate])
        if freed < needed_bytes or len(victims) < needed_entries:
            # A background result still returns to its caller/monitor; only
            # opportunistic process-local retention is skipped.
            self.counters["background_retention_skipped"] += 1
            return
        for victim in victims:
            self.bytes -= len(self.entries.pop(victim))
            self.foreground_entries.discard(victim)
            self.durable_states.pop(victim,None)
            self.counters["evicted"] += 1
        self.entries[key] = value
        self.bytes += len(value)
        if foreground:
            self.foreground_entries.add(key)

    def set_public_store(self, store):
        """Startup-only optional public numerical cache, never private results."""
        from .prepared_public_store import PublicPreparedStore
        if store is not None and not isinstance(store, PublicPreparedStore):
            raise TypeError("expected public prepared store")
        with self.condition:
            if self.flights or self.running or self.queue or self.followers or self.warm_readers or self.fingerprinting:
                raise PreparedBusy("prepared computation budget busy")
            self.public_store=store if store is not None and public_math_fingerprint() is not None else None
            self.public_store_suppressed=False
            self.durable_states.clear()

    def public_daily(self, method, bars):
        """Only concrete canonical numerical callbacks can enter durable storage."""
        from .prepared_public_store import METHODS
        if method not in METHODS:raise ValueError("unsupported public prepared calculation")
        from .instrument_research import summarize,chart_sma_series
        from .research_risk import risk_metrics
        def compute(key):
            with self.condition:
                store=None if self.public_store_suppressed else self.public_store
            # Optional persistent path only; the default in-memory scheduler
            # does not need another source digest or source-file read.
            disk_key=public_disk_key(key) if store is not None else None
            if store is not None and disk_key is not None:
                saved=store.get(method,disk_key)
                if saved is not None:
                    with self.condition:
                        self.durable_hits+=1
                        self.domain_latency[method]["counts"]["durable_hits"]+=1
                        self.durable_states[key]="handled"
                    return saved
            value=({**summarize(bars),**risk_metrics(bars)} if method=='daily-metrics-v1'
                   else chart_sma_series(bars))
            if store is not None and disk_key is not None:
                with self.condition:
                    self.durable_states[key]="eligible"
            return value
        def promote(key,value):
            # Called only for a foreground request while its existing
            # cold/warm/follower admission slot is held, outside the mutex.
            # A warmed background result can become durable when actually
            # requested. Generic callbacks and repeated warm requests have
            # no write authority, even if they use a public method label.
            with self.condition:
                store=None if self.public_store_suppressed else self.public_store
                if store is None or self.durable_states.get(key)!="eligible":return
                self.durable_states[key]="handled"
            disk_key=public_disk_key(key)
            if disk_key is not None and store.put(method,disk_key,value):
                with self.condition:
                    self.durable_writes+=1
                    self.domain_latency[method]["counts"]["durable_writes"]+=1
        return self._request(method,bars,compute,keyed=True,after=promote)

    def invalidate_idle(self, authorize_and_record):
        """Bounded public cache recovery under the condition and permission lock.

        Callback must authorize, record and invoke apply within its transaction.
        A failed journal or commit restores the exact original idle cache. Busy
        computations are never interrupted, waited on, or retried.
        """
        if not callable(authorize_and_record):
            raise ValueError("authorization callback required")
        with self.condition:
            busy = bool(self.flights or self.running or self.queue or self.followers or self.warm_readers or self.fingerprinting)
            outcome = "busy" if busy else "recovered"
            old_entries, old_bytes, old_evictions = self.entries, self.bytes, self.counters["evicted"]
            old_suppressed=self.public_store_suppressed
            old_foreground=self.foreground_entries
            old_durable_states=self.durable_states
            applied = False
            def apply():
                nonlocal applied
                if applied:
                    raise RuntimeError("duplicate cache action")
                if not busy:
                    self.counters["evicted"] += len(self.entries)
                    self.entries = OrderedDict()
                    self.foreground_entries = set()
                    self.durable_states = {}
                    self.bytes = 0
                    # Guardian recovery is process-scoped. Do not silently delete
                    # durable files; suppress their use until the next process start.
                    self.public_store_suppressed=True
                applied = True
            try:
                authorize_and_record(outcome, apply)
                if not applied:
                    raise RuntimeError("cache action not authorized")
            except BaseException:
                self.entries, self.bytes, self.counters["evicted"] = old_entries, old_bytes, old_evictions
                self.public_store_suppressed=old_suppressed
                self.foreground_entries=old_foreground
                self.durable_states=old_durable_states
                raise
            return outcome

    def stats(self):
        with self.condition:
            return dict(self.counters, entries=len(self.entries), bytes=self.bytes,
                        inflight=len(self.flights), running=self.running,
                        warm_readers=self.warm_readers, fingerprinting=self.fingerprinting,
                        foreground_entries=len(self.foreground_entries),
                        pending=len(self.queue)+self.followers,
                        foreground_queued=len(self.queue),
                        domain_sample_limit=LATENCY_SAMPLES,
                        domains={method: dict(bucket["counts"],
                                              **{name: _distribution(bucket[name]) for name in
                                                 ("cold", "warm", "joined_latency", "admission")})
                                 for method, bucket in self.domain_latency.items()},
                        durable_enabled=self.public_store is not None and not self.public_store_suppressed,
                        durable_hits=self.durable_hits,durable_writes=self.durable_writes)


PUBLIC_MATH = PreparedMath()


def prepared_daily_metrics(bars):
    return PUBLIC_MATH.public_daily("daily-metrics-v1",bars)

def prepared_chart_sma(bars):
    return PUBLIC_MATH.public_daily("chart-sma-v1",bars)

"""Process-local, read-only owner/account feed supervision; trusted backend callers only."""
from dataclasses import dataclass
from threading import Event, Lock, Thread, current_thread
from time import monotonic_ns
from uuid import UUID
import re
from live_tick_cache import LiveTickCache
from strategy_dispatch import StrategyDispatch


class FeedError(RuntimeError):
    pass


@dataclass(frozen=True)
class FeedKey:
    owner: UUID
    account: UUID
    provider: str

    def __post_init__(self):
        if not isinstance(self.owner, UUID) or not isinstance(self.account, UUID):
            raise ValueError('UUID scope required')
        if self.provider not in ('kotak', 'groww', 'upstox'):
            raise ValueError('unsupported provider')


def _revision(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('credential digest required')


class _Worker:
    def __init__(self, revision, runner, capacity, handlers=None):
        self.revision = revision
        self.cache = LiveTickCache(capacity=capacity)
        self.lock = Lock()
        self.cancel = Event()
        self.state = 'connecting'
        self.error = None
        self.generation = None
        self._last_received_ns = None
        self.dispatch = None
        self.handlers = handlers
        self.thread = Thread(target=self._run, args=(runner,), daemon=True)

    def check(self):
        if self.cancel.is_set():
            raise FeedError('feed_stopping')

    def _adapter_thread(self):
        if current_thread() is not self.thread:
            raise FeedError('wrong_adapter_thread')

    def connected(self):
        self._adapter_thread()
        with self.lock:
            self.check()
            if self.state != 'connecting':
                raise FeedError('invalid_feed_transition')
            self.generation = self.cache.start()
            self._last_received_ns = None
            if self.dispatch is not None:self.dispatch.activate(self.generation)
            self.state = 'receiving'
            return self.generation

    def publish(self, generation, rows, received_ns):
        self._adapter_thread()
        with self.lock:
            self.check()
            if self.state != 'receiving' or generation != self.generation:
                raise FeedError('inactive_feed_generation')
            if (type(received_ns) is int and self._last_received_ns is not None
                    and received_ns < self._last_received_ns):
                raise FeedError('local_feed_receipt_regressed')
            self.cache.publish(generation, rows, received_ns)
            self._last_received_ns = received_ns
            if self.dispatch is not None:self.dispatch.submit(generation, rows, received_ns)

    def disconnected(self, generation):
        self._adapter_thread()
        with self.lock:
            if generation == self.generation and self.state == 'receiving':
                self.cache.disconnect(generation)
                if self.dispatch is not None:self.dispatch.invalidate(generation)
                self.state = 'connecting'

    def request_stop(self):
        with self.lock:
            self.cancel.set()
            self.cache.disconnect(self.generation)
            if self.dispatch is not None:self.dispatch.close()
            if self.state not in ('stopped', 'failed'):
                self.state = 'stopping'

    def _run(self, runner):
        failed = False
        try:
            with self.lock:
                self.check()
                if self.handlers is not None:self.dispatch=StrategyDispatch(self.handlers)
            runner(self)
        except Exception:
            failed = True
        finally:
            with self.lock:
                self.cache.disconnect(self.generation)
                if self.dispatch is not None:self.dispatch.close()
                self.state = 'stopping'
            if self.dispatch is not None:self.dispatch.join()
            with self.lock:
                self.state = 'failed' if failed and not self.cancel.is_set() else 'stopped'
                self.error = 'feed_adapter_failed' if self.state == 'failed' else None

    def status(self):
        with self.lock:
            active=self.state=='receiving' and not self.cancel.is_set()
            age=(monotonic_ns()-self._last_received_ns
                 if active and self._last_received_ns is not None else None)
            return {'state': self.state, 'error': self.error, 'worker_alive': self.thread.is_alive(),
                    'feed_generation': self.generation if active else None,
                    'local_receipt_age_ms': age/1000000 if age is not None and age>=0 else None,
                    'cache': self.cache.metrics(), 'strategies': self.dispatch.metrics() if self.dispatch else {},
                    'execution_eligible': False}

    def latest(self, segment, token, max_age_ms, index):
        with self.lock:
            if self.state != 'receiving' or self.cancel.is_set():
                return None
            row=self.cache.latest(segment, token, max_age_ms, index=index)
            return {**row,'feed_generation':self.generation} if row is not None else None


class DedicatedFeedRegistry:
    """One active worker per exact scope, bounded across owners; no authorization claims.

    Only a trusted server caller may derive scope/revision from authenticated ownership
    and current encrypted credentials. This class must not be exposed to client input.
    Runner callbacks are cooperative and confined to the worker thread.
    """
    def __init__(self, max_workers=16, per_owner=4, cache_capacity=256):
        if (type(max_workers) is not int or not 1 <= max_workers <= 64 or
                type(per_owner) is not int or not 1 <= per_owner <= max_workers or
                type(cache_capacity) is not int or not 1 <= cache_capacity <= 10000):
            raise ValueError('invalid worker limits')
        self.max_workers = max_workers
        self.per_owner = per_owner
        self.cache_capacity = cache_capacity
        self.lock = Lock()
        self.workers = {}
        self.closed = False

    def _find(self, key, revision):
        if not isinstance(key, FeedKey):
            raise ValueError('invalid feed key')
        _revision(revision)
        worker = self.workers.get(key)
        if worker is not None and worker.revision != revision:
            raise FeedError('credential_revision_changed')
        return worker

    def start(self, key, revision, runner, *, strategy_handlers=None):
        with self.lock:
            if self.closed:
                raise FeedError('registry_closed')
            existing = self._find(key, revision)
            if existing is not None and existing.thread.is_alive():
                return False
            if not callable(runner):
                raise ValueError('invalid adapter')
            for old, worker in list(self.workers.items()):
                if not worker.thread.is_alive():
                    del self.workers[old]
            if (len(self.workers) >= self.max_workers or
                    sum(k.owner == key.owner for k in self.workers) >= self.per_owner):
                raise FeedError('feed_capacity_reached')
            if strategy_handlers is not None:
                if not isinstance(strategy_handlers,dict):raise ValueError('invalid strategy handlers')
                strategy_handlers=dict(strategy_handlers)
            worker = _Worker(revision, runner, self.cache_capacity, strategy_handlers)
            self.workers[key] = worker
            try:
                worker.thread.start()
            except Exception:
                del self.workers[key]
                raise
            return True

    def status(self, key, revision):
        with self.lock:
            worker = self._find(key, revision)
            return worker.status() if worker else None

    def latest(self, key, revision, segment, token, max_age_ms, *, index=None):
        with self.lock:
            worker = self._find(key, revision)
            return worker.latest(segment, token, max_age_ms, index) if worker else None

    def stop(self, key, revision, timeout=2):
        if type(timeout) not in (int, float) or not 0 <= timeout <= 10:
            raise ValueError('invalid stop timeout')
        with self.lock:
            worker = self._find(key, revision)
            if worker is None:
                return True
            worker.request_stop()
        worker.thread.join(timeout)
        with self.lock:
            if worker.thread.is_alive():
                return False
            if self.workers.get(key) is worker:
                del self.workers[key]
            return True

    def close(self):
        with self.lock:
            self.closed = True
            workers = tuple(self.workers.items())
            for _, worker in workers:
                worker.request_stop()
        # Never wait under registry lock. A stuck adapter is not reported stopped.
        for _, worker in workers:
            worker.thread.join(0.1)
        with self.lock:
            for key, worker in workers:
                if not worker.thread.is_alive() and self.workers.get(key) is worker:
                    del self.workers[key]
            return not self.workers

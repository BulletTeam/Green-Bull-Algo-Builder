"""Bounded priority worker for simulated intent decisions only; never sends orders."""
from collections import deque
from dataclasses import dataclass
from decimal import Decimal, localcontext
from heapq import heappop, heappush
from threading import Condition, Thread
from time import monotonic_ns
from uuid import UUID
import re


@dataclass(frozen=True)
class Intent:
    owner: UUID
    account: UUID
    request_id: UUID
    symbol: str
    exchange: str
    side: str
    quantity: int
    limit_price: str
    priority: int = 1  # 0 first, FIFO within each class; no risk exemption.

    def __post_init__(self):
        if not all(isinstance(v, UUID) for v in (self.owner, self.account, self.request_id)):
            raise ValueError('invalid scope')
        if (not isinstance(self.symbol, str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9&._-]{0,39}', self.symbol)
                or self.exchange not in ('NSE', 'BSE') or self.side not in ('buy', 'sell')):
            raise ValueError('invalid instrument or side')
        if type(self.quantity) is not int or not 1 <= self.quantity <= 999999999:
            raise ValueError('invalid quantity')
        if type(self.priority) is not int or self.priority not in (0, 1):
            raise ValueError('invalid priority')
        if (not isinstance(self.limit_price, str) or not re.fullmatch(r'[0-9]{1,14}(?:\.[0-9]{1,6})?', self.limit_price)
                or Decimal(self.limit_price) <= 0):
            raise ValueError('invalid price')


class PriorityOrderWorker:
    """Internal, one owner/account, simulated cash limit-order decisions.

    No network, broker callback, fill, or durable execution ledger. Every result
    remains non-executable. Records are bounded and never silently evicted.
    """
    def __init__(self, owner, account, *, max_quantity=None, max_gross=None,
                 capacity=64, record_limit=1024, max_age_ms=500, clock=monotonic_ns):
        if not isinstance(owner, UUID) or not isinstance(account, UUID):
            raise ValueError('invalid scope')
        if (type(capacity) is not int or type(record_limit) is not int
                or not 1 <= capacity <= 1024 or not capacity <= record_limit <= 10000
                or type(max_age_ms) is not int or not 1 <= max_age_ms <= 60000):
            raise ValueError('invalid worker limits')
        self.owner, self.account = owner, account
        self.cv = Condition()
        self.clock = clock
        self.capacity, self.record_limit = capacity, record_limit
        self.age_ns = max_age_ms * 1000000
        self.queue, self.records = [], {}
        self.sequence = 0
        self.latched = False
        self.closed = False
        self.started = False
        self.samples = deque(maxlen=1024)
        self.thread = Thread(target=self._run, daemon=True)
        self.set_limits(max_quantity, max_gross)

    def set_limits(self, quantity, gross):
        if quantity is not None and (type(quantity) is not int or not 1 <= quantity <= 999999999):
            raise ValueError('invalid quantity limit')
        if gross is not None and (not isinstance(gross, str) or not re.fullmatch(r'[0-9]{1,14}(?:\.[0-9]{1,6})?', gross) or Decimal(gross) <= 0):
            raise ValueError('invalid gross limit')
        with self.cv:
            self.max_quantity = quantity
            self.max_gross = Decimal(gross) if gross is not None else None

    def start(self):
        with self.cv:
            if self.closed or self.started:
                raise ValueError('worker unavailable')
            self.thread.start()
            self.started = True

    def submit(self, intent):
        if type(intent) is not Intent or (intent.owner, intent.account) != (self.owner, self.account):
            raise ValueError('scope mismatch')
        with self.cv:
            old = self.records.get(intent.request_id)
            if old is not None:
                if old['intent'] != intent:
                    raise ValueError('idempotency conflict')
                return self._public(old)
            if self.closed or self.latched:
                raise ValueError('worker unavailable')
            if len(self.records) >= self.record_limit or len(self.queue) >= self.capacity:
                raise ValueError('worker capacity reached')
            now = self.clock()
            self.sequence += 1
            record = dict(intent=intent, enqueued=now, state='queued', reason=None, queue_ms=None, decision_ms=None)
            self.records[intent.request_id] = record
            heappush(self.queue, (intent.priority, self.sequence, intent.request_id))
            self.cv.notify_all()
            return self._public(record)

    @staticmethod
    def _public(record):
        return {k: record[k] for k in ('state', 'reason', 'queue_ms', 'decision_ms')} | {
            'request_id': str(record['intent'].request_id), 'execution_eligible': False, 'live_orders_enabled': False}

    def status(self, request_id):
        with self.cv:
            record = self.records.get(request_id)
            return self._public(record) if record is not None else None

    def _decide(self, record, now):
        intent = record['intent']
        age = now - record['enqueued']
        if self.latched:
            return 'emergency_latched'
        if age < 0 or age > self.age_ns:
            return 'stale_intent'
        if self.max_quantity is None or self.max_gross is None:
            return 'risk_limits_unconfigured'
        with localcontext() as ctx:
            ctx.prec = 32
            gross = Decimal(intent.limit_price) * intent.quantity
        if intent.quantity > self.max_quantity:
            return 'quantity_limit_exceeded'
        if gross > self.max_gross:
            return 'gross_limit_exceeded'
        return None

    def _run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.closed or self.queue)
                if self.closed:
                    return
                _, _, request_id = heappop(self.queue)
                record = self.records[request_id]
                now = self.clock()
                try:
                    reason = self._decide(record, now)
                except Exception:
                    reason = 'simulation_failed'
                end = self.clock()
                record.update(state='simulated_accepted' if reason is None else 'blocked', reason=reason,
                              queue_ms=max(0, now-record['enqueued'])/1e6, decision_ms=max(0, end-now)/1e6)
                self.samples.append((record['queue_ms'], record['decision_ms']))
                self.cv.notify_all()

    def _block_pending(self, reason):
        for _, _, request_id in self.queue:
            self.records[request_id].update(state='blocked', reason=reason)
        self.queue.clear()
        self.cv.notify_all()

    def emergency_stop(self):
        with self.cv:
            self.latched = True
            self._block_pending('emergency_latched')

    def close(self):
        with self.cv:
            self.closed = True
            self._block_pending('worker_closed')
        if self.started:
            self.thread.join(2)
        return not self.thread.is_alive()

    def metrics(self):
        with self.cv:
            def pct(i, p):
                values = sorted(s[i] for s in self.samples)
                return values[(len(values)*p+99)//100-1] if values else None
            return {'pending': len(self.queue), 'record_count': len(self.records), 'sample_count': len(self.samples),
                    'emergency_latched': self.latched,
                    **{f'{name}_p{p}_ms': pct(i,p) for i,name in enumerate(('queue','decision')) for p in (50,95,99)},
                    'execution_eligible': False, 'live_orders_enabled': False}

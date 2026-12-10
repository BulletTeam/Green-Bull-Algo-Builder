"""Bounded priority worker for simulated intent decisions only; never sends orders."""
from collections import deque
from dataclasses import dataclass, asdict
from decimal import Decimal, InvalidOperation, localcontext
from heapq import heappop, heappush
from threading import Condition, Thread
from time import monotonic_ns
from uuid import UUID
import re
import json
import os
import sqlite3
import fcntl
from pathlib import Path
from execution_safety import policy_blockers
from order_intents import apply_order_transition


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


@dataclass(frozen=True)
class SimulationEvent:
    """Explicit synthetic fixture; never a broker acknowledgement or trade."""
    owner: UUID
    account: UUID
    request_id: UUID
    event_id: UUID
    expected_version: int
    kind: str
    quantity: int = 0
    price: str | None = None

    def __post_init__(self):
        if not all(isinstance(v, UUID) for v in (self.owner,self.account,self.request_id,self.event_id)):
            raise ValueError('invalid event scope')
        if type(self.expected_version) is not int or not 0 <= self.expected_version <= 128:
            raise ValueError('invalid event version')
        if self.kind not in ('fill','cancel','reject','unknown','confirm_open',
                             'confirm_cancelled','confirm_rejected','reconcile_fill'):
            raise ValueError('invalid simulation event')
        if self.kind in ('fill','reconcile_fill'):
            if type(self.quantity) is not int or not 1 <= self.quantity <= 999999999:
                raise ValueError('invalid fixture quantity')
            if (not isinstance(self.price,str) or not re.fullmatch(r'[0-9]{1,14}(?:\.[0-9]{1,6})?',self.price)
                    or Decimal(self.price)<=0):
                raise ValueError('invalid fixture price')
        elif type(self.quantity) is not int or self.quantity != 0 or self.price is not None:
            raise ValueError('unexpected fixture fill fields')


class _DurableSimulation:
    """Private, single-supervisor synthetic ledger; never a live-order store."""
    def __init__(self, directory, owner, account):
        path = Path(directory)
        if path.is_symlink() or not path.is_dir() or path.stat().st_mode & 0o077:
            raise PermissionError('private journal directory required')
        self.fd = os.open(path / 'simulation.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        self.db = None
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            dbpath = path / 'simulation.db'
            fd = os.open(dbpath, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                if os.fstat(fd).st_mode & 0o077:
                    raise PermissionError('private journal database required')
            finally:
                os.close(fd)
            self.db = sqlite3.connect(dbpath, timeout=2, check_same_thread=False)
            self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                self.db.execute('CREATE TABLE IF NOT EXISTS scope (id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT NOT NULL, account TEXT NOT NULL, latched INTEGER NOT NULL)')
                self.db.execute('CREATE TABLE IF NOT EXISTS orders (request_id TEXT PRIMARY KEY, snapshot TEXT NOT NULL)')
                self.db.execute('INSERT OR IGNORE INTO scope VALUES(1,?,?,0)', (str(owner),str(account)))
                scope = self.db.execute('SELECT owner,account,latched FROM scope WHERE id=1').fetchone()
                if scope[:2] != (str(owner),str(account)):
                    raise ValueError('journal scope mismatch')
                self.latched = bool(scope[2])
        except BaseException:
            self.close()
            raise

    @staticmethod
    def encode(record):
        return json.dumps({**record, 'intent':asdict(record['intent']),
            'filled_notional':str(record['filled_notional']),
            'events':[asdict(e) for e in record['events'].values()]},
            default=str, allow_nan=False, separators=(',',':'))

    @staticmethod
    def typed(cls, raw, keys):
        return cls(**{k:UUID(v) if k in keys else v for k,v in raw.items()})

    @staticmethod
    def _audit_snapshot(record,intent,events):
        version=record.get("version")
        quantity=record.get("filled_quantity")
        state=record.get("state")
        states={"queued","blocked","simulated_accepted","simulated_partially_filled",
                "simulated_filled","simulated_unknown","simulated_cancelled","simulated_rejected"}
        if (state not in states or type(version) is not int or not 0<=version<=1024
                or type(quantity) is not int or not 0<=quantity<=intent.quantity or len(events)>128):
            raise ValueError("invalid simulation journal state")
        versions=[e.expected_version for e in events.values()]
        if versions!=sorted(set(versions)) or any(v>=version for v in versions):
            raise ValueError("invalid simulation journal event version")
        fills=[e for e in events.values() if e.kind in ("fill","reconcile_fill")]
        with localcontext() as ctx:
            ctx.prec=60
            try:
                notional=Decimal(record["filled_notional"])
            except (KeyError,InvalidOperation,TypeError,ValueError):
                raise ValueError("journal fill evidence mismatch") from None
            if (not notional.is_finite() or notional<0
                    or sum(e.quantity for e in fills)!=quantity
                    or sum((Decimal(e.price)*e.quantity for e in fills),Decimal(0))!=notional):
                raise ValueError("journal fill evidence mismatch")
        if ((state in ("queued","blocked","simulated_accepted","simulated_rejected") and quantity)
                or (state=="simulated_filled" and quantity!=intent.quantity)
                or (state=="simulated_partially_filled" and not 0<quantity<intent.quantity)):
            raise ValueError("journal fill state mismatch")
        return notional

    def restore(self, owner, account, limit):
        records = {}
        changed = []
        rows = self.db.execute('SELECT request_id,snapshot FROM orders LIMIT ?', (limit+1,)).fetchall()
        if len(rows)>limit:
            raise ValueError('journal record limit exceeded')
        for rid, raw in rows:
            r=json.loads(raw)
            i=self.typed(Intent,r['intent'],('owner','account','request_id'))
            if (i.owner,i.account,str(i.request_id))!=(owner,account,rid):
                raise ValueError('journal scope mismatch')
            events={}
            for item in r['events']:
                e=self.typed(SimulationEvent,item,('owner','account','request_id','event_id'))
                if (e.owner,e.account,e.request_id)!=(owner,account,i.request_id) or e.event_id in events:
                    raise ValueError('invalid journal event scope')
                events[e.event_id]=e
            notional=self._audit_snapshot(r,i,events)
            r.update(intent=i,events=events,filled_notional=notional)
            if r['state']=='queued':
                r.update(state='blocked',reason='restart_pending_not_replayed')
                changed.append(r)
            elif r['state'] in ('simulated_accepted','simulated_partially_filled'):
                r.update(state='simulated_unknown',version=r['version']+1)
                changed.append(r)
            records[i.request_id]=r
        self.save(changed)
        return records

    def save(self, records, latch=False):
        with self.db:
            for r in records:
                self.db.execute('INSERT INTO orders VALUES(?,?) ON CONFLICT(request_id) DO UPDATE SET snapshot=excluded.snapshot',
                                (str(r['intent'].request_id),self.encode(r)))
            if latch:
                self.db.execute('UPDATE scope SET latched=1 WHERE id=1')

    def close(self):
        try:
            if self.db is not None:
                self.db.close()
                self.db=None
        finally:
            if self.fd is not None:
                os.close(self.fd)
                self.fd=None


class PriorityOrderWorker:
    """Internal, one owner/account, simulated cash limit-order decisions.

    No network, broker callback, real fill, or real execution ledger.
    Lifecycle events are explicit synthetic fixtures, never inferred fills.
    Every result remains non-executable. Records are bounded, never silently evicted.
    """
    def __init__(self, owner, account, *, max_quantity=None, max_gross=None,
                 capacity=64, record_limit=1024, max_age_ms=500, clock=monotonic_ns,
                 journal_dir=None):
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
        self.journal = None
        self.journal_failed = False
        if journal_dir is not None:
            self.journal = _DurableSimulation(journal_dir, owner, account)
            try:
                self.records = self.journal.restore(owner, account, record_limit)
                self.latched = self.journal.latched
            except BaseException:
                self.journal.close()
                raise

    def _persist(self, records, *, latch=False):
        if self.journal is not None:
            try:
                self.journal.save(records, latch=latch)
            except Exception:
                self.journal_failed = True
                self.closed = self.latched = True
                self.cv.notify_all()
                raise RuntimeError('simulation journal unavailable') from None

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
            record = dict(intent=intent, enqueued=now, state='queued', reason=None, queue_ms=None, decision_ms=None,
                          version=0, filled_quantity=0, filled_notional=Decimal(0), events={})
            self._persist([record])
            self.records[intent.request_id] = record
            heappush(self.queue, (intent.priority, self.sequence, intent.request_id))
            self.cv.notify_all()
            return self._public(record)

    @staticmethod
    def _public(record):
        return {k: record[k] for k in ('state', 'reason', 'queue_ms', 'decision_ms','version','filled_quantity')} | {
            'request_id': str(record['intent'].request_id),
            'remaining_quantity':record['intent'].quantity-record['filled_quantity'],
            'filled_notional':format(record['filled_notional'],'f'),
            'synthetic_only':True,'execution_eligible': False, 'live_orders_enabled': False}

    def status(self, request_id):
        with self.cv:
            record = self.records.get(request_id)
            return self._public(record) if record is not None else None

    def simulate_event(self,event):
        """Apply an explicit fixture after the risk decision, with no broker I/O."""
        if type(event) is not SimulationEvent or (event.owner,event.account)!=(self.owner,self.account):
            raise ValueError('scope mismatch')
        with self.cv:
            record=self.records.get(event.request_id)
            if record is None:
                raise ValueError('unknown request')
            old=record['events'].get(event.event_id)
            if old is not None:
                if old!=event:raise ValueError('event idempotency conflict')
                return self._public(record)
            if self.closed:raise ValueError('worker unavailable')
            if record['version']!=event.expected_version:raise ValueError('stale event version')
            if len(record['events'])>=128:raise ValueError('event capacity reached')
            updated=apply_order_transition(record,event)
            updated["events"]={**record["events"],event.event_id:event}
            self._persist([updated])
            self.records[event.request_id]=updated
            return self._public(updated)

    def _decide(self, record, now):
        intent = record['intent']
        age = now - record['enqueued']
        if self.latched:
            return 'emergency_latched'
        if age < 0 or age > self.age_ns:
            return 'stale_intent'
        with localcontext() as ctx:
            ctx.prec = 32
            gross = Decimal(intent.limit_price) * intent.quantity
        blockers=policy_blockers({"max_quantity":self.max_quantity,"max_gross":self.max_gross,
                                  "emergency_latched":self.latched},intent.quantity,gross)
        return blockers[0] if blockers else None

    def _run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.closed or self.queue)
                if self.closed:
                    return
                _, _, request_id = heappop(self.queue)
                record = self.records[request_id]
                try:
                    now = self.clock()
                    if type(now) is not int:
                        raise ValueError("invalid worker clock")
                except Exception:
                    now=end=record["enqueued"]
                    reason="simulation_clock_unavailable"
                else:
                    try:
                        reason = self._decide(record, now)
                    except Exception:
                        reason = 'simulation_failed'
                    try:
                        end = self.clock()
                        if type(end) is not int:
                            raise ValueError("invalid worker clock")
                    except Exception:
                        end=now
                        reason="simulation_clock_unavailable"
                updated=dict(record,state='simulated_accepted' if reason is None else 'blocked', reason=reason,
                             queue_ms=max(0, now-record['enqueued'])/1e6, decision_ms=max(0, end-now)/1e6)
                try:
                    self._persist([updated])
                except RuntimeError:
                    return
                self.records[request_id]=updated
                self.samples.append((updated['queue_ms'], updated['decision_ms']))
                self.cv.notify_all()

    def _block_pending(self, reason, *, latch=False):
        updates=[dict(self.records[rid],state='blocked',reason=reason) for _,_,rid in self.queue]
        self._persist(updates,latch=latch)
        for r in updates:
            self.records[r['intent'].request_id]=r
        self.queue.clear()
        self.cv.notify_all()

    def emergency_stop(self):
        with self.cv:
            self.latched = True
            if self.closed:
                raise ValueError('worker unavailable')
            self._block_pending('emergency_latched',latch=True)

    def close(self):
        try:
            with self.cv:
                if not self.closed:
                    self.closed = True
                    self.cv.notify_all()
                    self._block_pending('worker_closed')
        finally:
            if self.started:
                self.thread.join(2)
            if not self.thread.is_alive() and self.journal is not None:
                self.journal.close()
                self.journal=None
        return not self.thread.is_alive()

    def metrics(self):
        with self.cv:
            def pct(i, p):
                values = sorted(s[i] for s in self.samples)
                return values[(len(values)*p+99)//100-1] if values else None
            return {'pending': len(self.queue), 'record_count': len(self.records), 'sample_count': len(self.samples),
                    'emergency_latched': self.latched, 'journal_failed':self.journal_failed,
                    'durable_simulation':self.journal is not None,
                    **{f'{name}_p{p}_ms': pct(i,p) for i,name in enumerate(('queue','decision')) for p in (50,95,99)},
                    'execution_eligible': False, 'live_orders_enabled': False}

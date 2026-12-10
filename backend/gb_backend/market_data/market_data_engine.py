"""Internal read-only orchestration of dedicated feeds and observation history."""
from collections import deque
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic_ns, time_ns
from dedicated_feed_worker import DedicatedFeedRegistry, FeedKey, FeedError
from groww_stream import GrowwLtpSnapshots, SEGMENTS
from groww_callback import GrowwCallbackInbox
from observation_candles import ObservationCandles
from observation_gaps import ObservationGaps


class _History:
    def __init__(self, keys, interval, limit, backfill, max_buckets, max_span_ms, timeout_ms, slot):
        self.keys = frozenset(keys)
        self.interval = interval
        self.limit = limit
        self.lock = Lock()
        self.generation = None
        self.bars = {}
        self.seconds = {}
        self.gaps = {}
        self.backfill = backfill
        self.max_buckets = min(limit,max_buckets)
        self.max_span_ms = max_span_ms
        self.timeout_ms = timeout_ms
        self.slot = slot
        self.remaining = self.max_buckets
        self.deadline = None

    def activate(self, generation):
        with self.lock:
            self.generation = generation
            self.remaining = self.max_buckets
            self.deadline = None
            self.bars.clear()
            self.seconds.clear()

    def invalidate(self):
        with self.lock:
            self.generation = None
            self.bars.clear()
            self.seconds.clear()

    def _recover(self, tracker, gap, key, cancel):
        if gap['reason']!='reconnect':
            tracker.unfilled(gap,'not_reconnect')
            return []
        count=gap['unobserved_buckets']
        if not count or gap['clock_regression']:
            tracker.unfilled(gap,'no_recoverable_buckets')
            return []
        if self.backfill is None:
            tracker.unfilled(gap,'hook_unavailable')
            return []
        if count>self.remaining or count*tracker.interval>self.max_span_ms:
            tracker.unfilled(gap,'limit_exceeded')
            return []
        # One shared count/time budget per connection generation across instruments.
        if self.deadline is None:
            self.deadline=monotonic_ns()+self.timeout_ms*1000000
        if monotonic_ns()>=self.deadline:
            tracker.unfilled(gap,'timeout')
            return []
        if cancel.is_set():
            tracker.unfilled(gap,'cancelled')
            return []
        if not self.slot.acquire(blocking=False):
            tracker.unfilled(gap,'hook_busy')
            return []
        self.remaining-=count
        result=[]
        done=Event()
        deadline=self.deadline
        def fetch():
            try:
                result.append((True,self.backfill(segment=key[0],token=key[1],
                    start_ms=gap['start_ms'],end_ms=gap['end_ms'],
                    interval_ms=tracker.interval,limit=count,deadline_ns=deadline)))
            except Exception:
                result.append((False,None))
            finally:
                self.slot.release()
                done.set()
        # A blocking provider cannot stall the feed forever. At most one
        # historical hook is outstanding per engine, including after timeout.
        try:
            Thread(target=fetch,daemon=True,name='gb-history-backfill').start()
        except Exception:
            self.slot.release()
            tracker.unfilled(gap,'provider_failed')
            return []
        while not cancel.is_set():
            remaining=(deadline-monotonic_ns())/1000000000
            if remaining<=0:break
            if done.wait(min(remaining,.025)):break
        if cancel.is_set():
            tracker.unfilled(gap,'cancelled')
            return []
        if not done.is_set() or monotonic_ns()>=deadline:
            tracker.unfilled(gap,'timeout')
            return []
        if not result or not result[0][0]:
            tracker.unfilled(gap,'provider_failed')
            return []
        return tracker.recover(gap,result[0][1],*key,max_buckets=count,max_span_ms=self.max_span_ms)

    def push(self, generation, rows, cancel):
        with self.lock:
            if generation != self.generation or generation is None:
                raise FeedError('inactive candle generation')
            for row in rows:
                key = (row['segment'], row['token'])
                if key not in self.keys:
                    raise FeedError('unexpected instrument')
                if key not in self.bars:
                    self.bars[key] = (ObservationCandles('groww_sdk_snapshot', *key, self.interval),
                                      deque(maxlen=self.limit))
                acc, history = self.bars[key]
                if key not in self.seconds:
                    self.seconds[key]=ObservationCandles('groww_sdk_snapshot', *key, 1)
                self.seconds[key].push(row)
                closed = acc.push(row)
                if key not in self.gaps:self.gaps[key] = ObservationGaps(self.interval*1000,self.limit)
                tracker=self.gaps[key]
                gap=tracker.observe(generation,row['broker_time_ms'])
                if gap is not None:
                    history.extend(self._recover(tracker,gap,key,cancel))
                if closed is not None:
                    history.append(closed)

    def snapshot(self, key, *, blocking=True):
        # Chart readers must not queue behind a slow historical backfill.
        if not self.lock.acquire(blocking=blocking):
            return None
        try:
            if self.generation is None or key not in self.bars:
                return None
            acc, history = self.bars[key]
            return {'generation': self.generation, 'closed': [dict(x) for x in history],
                    'current': acc.snapshot(), 'last_observed_second':self.seconds[key].snapshot(),
                    'gaps': self.gaps[key].snapshot(), 'execution_eligible': False}
        finally:
            self.lock.release()


class MarketDataEngine:
    """Process-local, trusted backend only. No broker credentials or network routes.

    An injected session factory must yield an already subscribed and authorized SDK
    feed plus a cleanup callback. In callback mode the factory receives an inbox,
    subscribes a fresh authorized SDK feed, starts its transport, and returns
    cleanup that stops it. The factory must bound operations and clean partial
    startup failures. The engine does not assume the SDK has a stop method.
    """
    def __init__(self, registry=None, *, history_limit=120):
        if type(history_limit) is not int or not 1 <= history_limit <= 1000:
            raise ValueError('invalid history limit')
        self.registry = registry if registry is not None else DedicatedFeedRegistry()
        self.history_limit = history_limit
        self.lock = Lock()
        self.histories = {}
        self.closed = False
        self.backfill_slot = BoundedSemaphore(1)

    def start_groww(self, key, revision, instruments, open_feed, *,
                    interval_seconds=1, poll_ms=100, max_age_ms=2000,
                    attempts=2, retry_ms=1000, strategy_handlers=None,
                    wall_clock=lambda:time_ns()//1000000, callback_mode=False,
                    backfill=None, backfill_max_buckets=120, backfill_max_span_ms=300000,
                    backfill_timeout_ms=1000):
        # Trusted, already authorized historical reader; never dispatched live.
        # Hook receives exact instrument/range, count limit and monotonic deadline.
        if (backfill is not None and not callable(backfill) or
                type(backfill_max_buckets) is not int or not 1<=backfill_max_buckets<=1000 or
                type(backfill_max_span_ms) is not int or not 1000<=backfill_max_span_ms<=3600000 or
                type(backfill_timeout_ms) is not int or not 1<=backfill_timeout_ms<=5000):
            raise ValueError('invalid backfill policy')
        if type(callback_mode) is not bool:raise ValueError('invalid callback mode')
        if not isinstance(key, FeedKey) or key.provider != 'groww' or not callable(open_feed):
            raise ValueError('invalid feed scope or factory')
        if (type(poll_ms) is not int or not 50<=poll_ms<=5000 or
                type(attempts) is not int or not 1<=attempts<=5 or
                type(retry_ms) is not int or not 100<=retry_ms<=30000):
            raise ValueError('invalid polling policy')
        normalizer = GrowwLtpSnapshots(instruments, max_age_ms)
        subscriptions = normalizer.subscriptions()
        keys = [(SEGMENTS[(r['exchange'],r['segment'])],r['exchange_token']) for r in subscriptions]
        ObservationCandles('groww_sdk_snapshot', *keys[0], interval_seconds)
        history = _History(keys,interval_seconds,self.history_limit,backfill,backfill_max_buckets,
                           backfill_max_span_ms,backfill_timeout_ms,self.backfill_slot)

        def runner(ctx):
            try:
                for attempt in range(attempts):
                    ctx.check()
                    gen=None
                    cleanup=None
                    inbox=None
                    try:
                        adapter=GrowwLtpSnapshots(subscriptions,max_age_ms)
                        if callback_mode:
                            inbox=GrowwCallbackInbox(subscriptions,max_age_ms=max_age_ms,wall_clock=wall_clock)
                            cleanup=open_feed(inbox)
                            if not callable(cleanup) or not inbox.bound:
                                raise ValueError('invalid callback lifecycle')
                        else:
                            feed,cleanup=open_feed(adapter.subscriptions())
                        ctx.check()
                        gen=ctx.connected()
                        history.activate(gen)
                        while not ctx.cancel.is_set():
                            if inbox is not None:
                                batch=inbox.take(ctx.cancel)
                                if batch is None:return
                                rows,received=batch
                            else:
                                snapshot=feed.get_ltp()
                                received=monotonic_ns()
                                rows=adapter.normalize(snapshot,wall_clock())
                            if rows:
                                ctx.publish(gen,rows,received)
                                history.push(gen,rows,ctx.cancel)
                            if inbox is None:ctx.cancel.wait(poll_ms/1000)
                        return
                    except (ConnectionError,TimeoutError):
                        if attempt+1>=attempts:raise
                    finally:
                        history.invalidate()
                        if gen is not None:ctx.disconnected(gen)
                        if inbox is not None:inbox.close()
                        if callable(cleanup):cleanup()
                    if ctx.cancel.wait(retry_ms/1000):return
            finally:
                history.invalidate()

        with self.lock:
            if self.closed:raise FeedError('engine closed')
            started=self.registry.start(key,revision,runner,strategy_handlers=strategy_handlers)
            if started:
                # Registry reaps exited workers; mirror the bounded active/terminal set.
                for old,(old_revision,_) in list(self.histories.items()):
                    try:status=self.registry.status(old,old_revision)
                    except FeedError:status=None
                    if status is None:del self.histories[old]
                self.histories[key]=(revision,history)
            return started

    def latest(self,key,revision,segment,token,max_age_ms=500,*,index=None):
        return self.registry.latest(key,revision,segment,token,max_age_ms,index=index)

    def chart_snapshot(self,key,revision,segment,token,max_age_ms=2000):
        """Read-only, scoped chart state. Never invent missing observations."""
        def unavailable(state):
            return {'state':state,'chart':None,'execution_eligible':False}
        with self.lock:
            entry=self.histories.get(key)
            if entry is None:return unavailable('inactive')
            if entry[0]!=revision:raise FeedError('credential_revision_changed')
            history=entry[1]
            if (segment,token) not in history.keys:return unavailable('missing')
            status=self.registry.status(key,revision)
            if status is None:return unavailable('inactive')
            if status['state']!='receiving':return unavailable(status['state'])
            observation=self.registry.latest(key,revision,segment,token,max_age_ms)
            if observation is None:return unavailable('stale_or_missing')
            chart=history.snapshot((segment,token),blocking=False)
            if chart is None or chart['generation']!=observation.get('feed_generation'):
                return unavailable('pending')
            # Publishing precedes candle aggregation. A chart can be behind even
            # within the same generation; never label it as a fresh snapshot.
            current=chart['last_observed_second']
            latest=self.registry.latest(key,revision,segment,token,max_age_ms)
            if latest is None:return unavailable('stale_or_missing')
            if (latest.get('feed_generation')!=chart['generation'] or
                    current is None or current['start_ms']!=latest['broker_time_ms']//1000*1000 or
                    current['close']!=latest['ltp']):
                return unavailable('pending')
            return {'state':'available','chart':chart,
                    'source_time_ms':latest['broker_time_ms'],'execution_eligible':False}

    def candles(self,key,revision,segment,token,max_age_ms=2000):
        return self.chart_snapshot(key,revision,segment,token,max_age_ms)['chart']

    def status(self,key,revision):
        return self.registry.status(key,revision)

    def stop(self,key,revision,timeout=2):
        with self.lock:
            result=self.registry.stop(key,revision,timeout)
            entry=self.histories.get(key)
            if entry and entry[0]==revision:
                entry[1].invalidate()
                if result:del self.histories[key]
            return result

    def close(self):
        with self.lock:
            self.closed=True
            for _,history in self.histories.values():history.invalidate()
            result=self.registry.close()
            if result:self.histories.clear()
            return result

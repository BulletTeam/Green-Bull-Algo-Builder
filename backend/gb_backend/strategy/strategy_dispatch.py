"""Bounded read-only strategy evaluation lanes for one dedicated feed."""
from collections import deque
from copy import deepcopy
from threading import Condition, Thread
from time import monotonic_ns


class StrategyDispatch:
    """Trusted, side-effect-free evaluators only; return values are discarded.

    A lane fails closed on queue overflow, stale receipt or evaluator error.
    No result is an order, and running callbacks cannot be interrupted.
    """
    def __init__(self, handlers, *, max_rows=4096, max_batches=16, max_age_ms=500, clock=monotonic_ns):
        if (not isinstance(handlers, dict) or not 1 <= len(handlers) <= 4 or
                any(not isinstance(k,str) or not 1 <= len(k) <= 64 or not callable(v) for k,v in handlers.items())):
            raise ValueError('invalid strategy handlers')
        if (type(max_rows) is not int or not 1 <= max_rows <= 16384 or
                type(max_batches) is not int or not 1 <= max_batches <= 64 or
                type(max_age_ms) is not int or not 1 <= max_age_ms <= 60000):
            raise ValueError('invalid dispatch limits')
        self.cv=Condition()
        self.clock=clock
        self.max_rows=max_rows
        self.max_batches=max_batches
        self.max_age_ns=max_age_ms*1000000
        if not callable(clock):raise ValueError('invalid dispatch clock')
        self.generation=None
        self.last_generation=0
        self.last_received_ns=None
        self.closed=False
        self.lanes={k:dict(queue=deque(),pending=0,error=None,evaluated=0,discarded=0,
                          inflight=0,stale=0,thread=Thread(target=self._run,args=(k,v),daemon=True)) for k,v in handlers.items()}
        try:
            for lane in self.lanes.values():lane['thread'].start()
        except BaseException:
            self.close();self.join();raise

    def _clear(self,lane):
        lane['discarded']+=sum(len(rows) for _,rows,_ in lane['queue'])
        lane['pending']-=sum(len(rows) for _,rows,_ in lane['queue'])
        lane['queue'].clear()

    def activate(self,generation):
        with self.cv:
            if self.closed:raise ValueError('dispatch closed')
            if type(generation) is not int or generation<=self.last_generation or self.generation is not None:
                raise ValueError('invalid dispatch generation')
            self.generation=generation
            self.last_generation=generation
            self.last_received_ns=None

    def invalidate(self,generation):
        with self.cv:
            if type(generation) is int and generation==self.generation:
                self.generation=None
                for lane in self.lanes.values():self._clear(lane)

    def _receipt_clock(self):
        try:
            now=self.clock()
        except Exception:
            return None
        return now if type(now) is int and now>=0 else None

    def submit(self,generation,rows,received_ns):
        if not isinstance(rows,list) or not 1<=len(rows)<=20000 or any(not isinstance(r,dict) or r.get('execution_eligible') is not False for r in rows):
            raise ValueError('invalid strategy batch')
        now=self._receipt_clock()
        if now is None or type(received_ns) is not int or not 0<=received_ns<=now:raise ValueError('invalid receipt clock')
        # Single snapshot; each worker copies it before invoking its evaluator.
        snapshot=deepcopy(rows) if len(rows)<=self.max_rows else None
        with self.cv:
            if self.closed or type(generation) is not int or generation!=self.generation:
                raise ValueError('inactive dispatch generation')
            regression=self.last_received_ns is not None and received_ns<self.last_received_ns
            if not regression:self.last_received_ns=received_ns
            for lane in self.lanes.values():
                if not lane['thread'].is_alive() and not lane['error']:
                    lane['error']='strategy_worker_unavailable';self._clear(lane)
                if regression and not lane['error']:
                    lane['error']='strategy_receipt_regression';self._clear(lane)
                if lane['error']:
                    lane['discarded']+=len(rows);continue
                if snapshot is None or lane['pending']+len(rows)>self.max_rows or len(lane['queue'])>=self.max_batches:
                    lane['error']='strategy_backpressure';self._clear(lane);lane['discarded']+=len(rows);continue
                lane['queue'].append((generation,snapshot,received_ns));lane['pending']+=len(rows)
            self.cv.notify_all()

    def _run(self,key,handler):
        lane=self.lanes[key]
        while True:
            with self.cv:
                self.cv.wait_for(lambda:self.closed or lane['queue'])
                if self.closed:return
                gen,rows,received=lane['queue'].popleft()
                now=self._receipt_clock()
                age=now-received if now is not None else -1
                if age<0 or age>self.max_age_ns:
                    lane['error']='strategy_clock_unavailable' if now is None else 'strategy_stale_receipt'
                    lane['pending']-=len(rows);lane['discarded']+=len(rows);lane['stale']+=len(rows)
                    self._clear(lane)
                    continue
                lane['inflight']=len(rows)
            error=None
            fatal=False
            try:handler(deepcopy(rows))
            except BaseException as exc:
                fatal=not isinstance(exc,Exception)
                error='strategy_worker_terminated' if fatal else 'strategy_evaluation_failed'
            with self.cv:
                lane['pending']-=len(rows)
                lane['inflight']=0
                now=self._receipt_clock()
                if not error and (now is None or now<received or now-received>self.max_age_ns):
                    error='strategy_clock_unavailable' if now is None else 'strategy_stale_completion'
                    lane['stale']+=len(rows)
                # Do not let an invalidated generation's callback failure clear
                # a newer generation's queue. No old result is counted.
                if error and not self.closed and (gen==self.generation or fatal):
                    lane['error']=error;self._clear(lane)
                if self.closed or gen!=self.generation or lane['error'] or error:
                    lane['discarded']+=len(rows)
                else:lane['evaluated']+=len(rows)
                if fatal:return

    def metrics(self):
        with self.cv:
            return {k:{'pending':v['pending'],'evaluated':v['evaluated'],'discarded':v['discarded'],
                       'error':v['error'],'worker_alive':v['thread'].is_alive(),'execution_eligible':False,
                       'inflight':v['inflight'],'queued_rows':v['pending']-v['inflight'],
                       'stale':v['stale'],'generation':self.generation,
                       'last_received_ns':self.last_received_ns}
                    for k,v in self.lanes.items()}

    def close(self):
        with self.cv:
            self.closed=True;self.generation=None
            for lane in self.lanes.values():self._clear(lane)
            self.cv.notify_all()

    def join(self):
        # Called by owning feed thread after close, never under registry/worker locks.
        for lane in self.lanes.values():
            if lane['thread'].ident is not None:lane['thread'].join()

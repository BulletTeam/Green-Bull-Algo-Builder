"""Process-only monotonic evidence for the existing stress observation loop.

A live thread is not proof of progress, provider coverage, notification
delivery or execution readiness. No probe starts/stops a worker or reads
account information, provider data, the database or a wall clock.
"""
from math import isfinite
from threading import Lock
from time import monotonic

STALL_GRACE_SECONDS=60
MAX_COUNT=10**15


class StressHeartbeat:
    def __init__(self,interval,*,clock=monotonic):
        if type(interval) is not int or not 2<=interval<=30 or not callable(clock):
            raise ValueError("invalid stress heartbeat configuration")
        self.stall_after=interval+STALL_GRACE_SECONDS
        self._clock=clock
        self._lock=Lock()
        self._launch=None
        self._active=None
        self._finished=None
        self._last_outcome=None
        self._failures=0

    def _stamp(self):
        value=self._clock()
        if type(value) not in (int,float) or not isfinite(value) or value<0:
            raise ValueError("invalid stress heartbeat clock")
        return value

    def launched(self):
        with self._lock:
            if self._launch is not None:raise ValueError("stress heartbeat already launched")
            self._launch=self._stamp()

    def begin(self):
        with self._lock:
            if self._launch is None or self._active is not None:return False
            now=self._stamp()
            if now<(self._finished if self._finished is not None else self._launch):
                raise ValueError("stress heartbeat clock reversed")
            self._active=now
            return True

    def finish(self,outcome):
        # Never retain callback payloads, exception text or source/account IDs.
        if not isinstance(outcome,str) or outcome not in ("completed","partial","unavailable"):
            outcome="unavailable"
        with self._lock:
            if self._active is None:raise ValueError("stress heartbeat cycle missing")
            now=self._stamp()
            if now<self._active:raise ValueError("stress heartbeat clock reversed")
            self._finished=now
            self._active=None
            self._last_outcome=outcome
            if outcome!="completed":self._failures=min(MAX_COUNT,self._failures+1)
        return outcome

    def snapshot(self,thread,*,stop_requested):
        base=dict(execution_eligible=False,live_orders_enabled=False)
        try:
            if type(stop_requested) is not bool:raise ValueError("invalid stress lifecycle")
            with self._lock:
                now=self._stamp()
                launch,active,finished=self._launch,self._active,self._finished
                failures,outcome=self._failures,self._last_outcome
            alive=thread is not None and thread.is_alive()
            if type(alive) is not bool:raise ValueError("invalid stress thread status")
            def age(value):
                if value is None:return None
                delta=now-value
                if not isfinite(delta) or not 0<=delta<=10**12:
                    raise ValueError("invalid stress heartbeat age")
                return delta
            startup_age=age(launch);cycle_age=age(active);last_age=age(finished)
            # A stalled operation is still stalled after a stop signal;
            # a requested stop is not evidence that it finished.
            if not alive:
                state="stopped" if stop_requested else "thread_unavailable" if thread is not None or launch is not None else "not_started"
            elif launch is None:
                state="unavailable"
            elif (cycle_age is not None and cycle_age>=self.stall_after
                    or active is None and (last_age if last_age is not None else startup_age)>=self.stall_after):
                state="stalled"
            elif stop_requested:state="stopping"
            elif active is not None:state="processing"
            elif finished is not None:state="idle"
            else:state="starting"
            if state=="unavailable":return dict(base,state=state)
            phase="observation" if active is not None else "between_cycles" if finished is not None else "startup" if launch is not None else None
            return dict(base,state=state,phase=phase,cycle_age_seconds=startup_age if phase=="startup" else cycle_age,
                        last_cycle_age_seconds=last_age,
                        last_outcome=outcome,failures=failures)
        except (ValueError,TypeError,ArithmeticError,AttributeError,RuntimeError):
            return dict(base,state="unavailable")

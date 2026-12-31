"""Trusted process-local chart session ownership and explicit stop control."""
from threading import Lock
from time import monotonic
from math import isfinite

CHART_INTERVALS = (60, 300, 900, 3600)
# Same local receipt budget as the default chart observation reader. This
# is not an exchange timestamp, source admission or trading readiness.
CHART_HEALTH_RECEIPT_MAX_MS = 2000


def reviewed_calendar_day(calendar, segment, day):
    """Resolve exact reviewed session evidence, not a weekday approximation."""
    from datetime import date
    from gb_backend.database.reference_plans import SEGMENTS,session_row,calendar_source_review
    if segment not in SEGMENTS or date.fromisoformat(day).isoformat()!=day:
        raise ValueError("invalid session identity")
    row=calendar.get((segment,day))
    if row is None:
        return dict(segment=segment,trade_day=day,status="unknown",spans=None,
                    source_url=None,evidence_digest=None,batch_digest=None,source_review=None)
    if row.get("segment")!=segment or row.get("trade_day")!=day:
        raise ValueError("calendar identity mismatch")
    url=row["source_url"]
    checked=session_row(segment,day,row["status"],url,[(f"{a//60:02d}:{a%60:02d}",f"{b//60:02d}:{b%60:02d}",url) for a,b in row["spans"]])
    if checked["evidence_digest"]!=row.get("evidence_digest"):
        raise ValueError("calendar evidence mismatch")
    source_review=row.get('source_review')
    if source_review is not None:source_review=calendar_source_review(day,source_review)
    return dict(checked,batch_digest=row.get('batch_digest'),source_review=source_review)


class ChartSessions:
    def __init__(self, engine=None):
        if engine is None:
            from market_data_engine import MarketDataEngine
            engine=MarketDataEngine(history_limit=480)  # Bounded master-minute window; no extra feed.
        self.engine=engine
        self.lock=Lock()
        self.sessions={}
        self.recovery_deadlines={}
        # A failed worker stop is still a revoked read lease. Keep its slot
        # occupied until the engine confirms termination; never reuse it.
        self.revoked=set()
        self.closed=False

    def start(self,key,revision,instrument,interval,factory,*,mode='bounded_diagnostic'):
        if mode not in ('bounded_diagnostic','market_window_observation','strategy_run_observation'):
            raise ValueError('invalid_chart_mode')
        if type(interval) is not int or interval not in CHART_INTERVALS:
            raise ValueError('invalid_interval')
        with self.lock:
            if self.closed:raise ValueError('chart_service_closed')
            for old,(rev,_,_,_) in list(self.sessions.items()):
                status=self.engine.status(old,rev)
                if status is None or not status['worker_alive']:
                    self._stop_locked(old,rev)
            current=self.sessions.get(key)
            if current is not None:
                if key in self.revoked:raise ValueError('chart_worker_stopping')
                if current!=(revision,instrument,interval,mode):raise ValueError('stop_previous_chart_first')
                return False
            started=self.engine.start_groww(key,revision,[dict(zip(('exchange','segment','exchange_token'),instrument))],factory,
                                            interval_seconds=interval,callback_mode=True,attempts=3)
            if not started:raise ValueError('chart_worker_unavailable')
            lease=(revision,instrument,interval,mode)
            self.sessions[key]=lease
            deadline=getattr(factory,"recovery_deadline",None)
            now=monotonic()
            if (mode=='bounded_diagnostic' and type(deadline) in (int,float) and isfinite(deadline)
                    and now<deadline<=now+120):
                self.recovery_deadlines[key]=(lease,deadline)
            return True

    def health_counts(self):
        """Aggregate bounded registry liveness, never expose owners or tokens."""
        states=("connecting","receiving","stopping","stopped","failed","inactive","revoked","unavailable")
        counts=dict.fromkeys(states,0);alive=0
        receipts=dict.fromkeys(("receiving_receipt_fresh","receiving_receipt_stale","receiving_receipt_unavailable"),0)
        with self.lock:
            if len(self.sessions)>64:return dict(state="unavailable")
            for key,lease in self.sessions.items():
                if key in self.revoked:
                    counts["revoked"]+=1
                    continue
                try:status=self.engine.status(key,lease[0])
                except Exception:status=None
                if (not isinstance(status,dict) or status.get("state") not in states[:5]
                        or type(status.get("worker_alive")) is not bool):
                    counts["unavailable"]+=1;continue
                state=status["state"]
                if not status["worker_alive"] and state in ("connecting","receiving","stopping"):
                    state="unavailable"
                counts[state]+=1
                alive+=int(status["worker_alive"])
                if state=="receiving":
                    age=status.get("local_receipt_age_ms")
                    if type(age) not in (int,float) or not 0<=age<=10**12 or not isfinite(age):
                        receipt="unavailable"
                    elif age<=CHART_HEALTH_RECEIPT_MAX_MS:
                        receipt="fresh"
                    else:
                        receipt="stale"
                    receipts["receiving_receipt_"+receipt]+=1
            return dict(state="closed" if self.closed else "observed" if self.sessions else "idle",
                        sessions=len(self.sessions),worker_alive=alive,**counts,**receipts)

    def recovery_lease(self,key,revision):
        """Return an exact trusted process lease, never an arbitrary browser scope."""
        with self.lock:
            lease=self.sessions.get(key)
            bound=self.recovery_deadlines.get(key)
            if (self.closed or key in self.revoked or lease is None or lease[0]!=revision
                    or bound is None or bound[0] is not lease):
                raise ValueError("chart_reconnect_unavailable")
            return lease

    def reconnect_failed(self,key,revision,expected,make_factory):
        """One optional attempt on a failed bounded worker, original deadline.

        Consume the recovery authorization before starting any replacement.
        Never reuse a revoked, active, run-bound or naturally stopped lease.
        Old stream readers stay invalid after the replacement.
        """
        with self.lock:
            lease=self.sessions.get(key)
            bound=self.recovery_deadlines.get(key)
            if (self.closed or key in self.revoked or lease is None or lease is not expected
                    or lease[0]!=revision or lease[3]!='bounded_diagnostic'
                    or bound is None or bound[0] is not lease):
                raise ValueError("chart_reconnect_unavailable")
            status=self.engine.status(key,revision)
            if status is None or status.get("state")!="failed" or status.get("worker_alive") is not False:
                raise ValueError("chart_reconnect_unavailable")
            deadline=bound[1];remaining=int(deadline-monotonic())
            if remaining<5:raise ValueError("chart_reconnect_unavailable")
            factory=make_factory(deadline,remaining)
            capped=getattr(factory,"recovery_deadline",None)
            if (type(capped) not in (int,float) or not isfinite(capped) or not monotonic()<capped<=deadline):
                raise ValueError("chart_reconnect_unavailable")
            del self.recovery_deadlines[key]
            if not self._stop_locked(key,revision):raise ValueError("chart_reconnect_unavailable")
            _,instrument,interval,mode=lease
            if not self.engine.start_groww(key,revision,[dict(zip(('exchange','segment','exchange_token'),instrument))],
                                   factory,interval_seconds=interval,callback_mode=True,attempts=1):
                raise ValueError("chart_reconnect_unavailable")
            self.sessions[key]=(revision,instrument,interval,mode)
            return dict(started=True,mode=mode,max_session_seconds=max(0,int(capped-monotonic())),
                        execution_eligible=False,live_orders_enabled=False)

    def stream_reader(self,key,revision):
        # Pin the actual session object, not just the reusable account/revision.
        with self.lock:
            lease=self.sessions.get(key)
            if self.closed or key in self.revoked or lease is None or lease[0]!=revision or lease[3]=='strategy_run_observation':
                lease=None
        def read():
            if lease is None:return {'state':'inactive','chart':None,'execution_eligible':False}
            return self.snapshot(key,revision,expected=lease)
        return read

    def snapshot(self,key,revision,*,expected=None):
        with self.lock:
            current=self.sessions.get(key)
            if (self.closed or key in self.revoked or current is None or current[0]!=revision
                    or (expected is not None and current is not expected)):
                return {'state':'inactive','chart':None,'execution_eligible':False}
            _,instrument,interval,mode=current
            ex,seg,token=instrument
            segment=ex.lower()+('_cm' if seg=='CASH' else '_fo')
            status=self.engine.status(key,revision)
            chart=self.engine.candles(key,revision,segment,token,2000) if status and status['worker_alive'] else None
            return {'state':status['state'] if status else 'inactive','instrument':list(instrument),
                    'interval_seconds':interval,'mode':mode,'chart':chart,'execution_eligible':False}

    def _stop_locked(self,key,revision):
        self.revoked.add(key)
        self.recovery_deadlines.pop(key,None)
        stopped=self.engine.stop(key,revision,timeout=.1)
        if stopped:
            del self.sessions[key]
            self.revoked.discard(key)
        return stopped

    def stop(self,key,revision=None):
        with self.lock:
            current=self.sessions.get(key)
            if current is None or (revision is not None and current[0]!=revision):return True
            return self._stop_locked(key,current[0])

    def invalidate(self,*,owner=None,account=None):
        with self.lock:
            for key,current in list(self.sessions.items()):
                if (owner is None or key.owner==owner) and (account is None or key.account==account):
                    self._stop_locked(key,current[0])

    def close(self):
        with self.lock:
            self.closed=True
            self.recovery_deadlines.clear()
            result=self.engine.close()
            if result:
                self.sessions.clear()
                self.revoked.clear()
            return result

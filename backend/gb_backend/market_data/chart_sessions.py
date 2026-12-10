"""Trusted process-local chart session ownership and explicit stop control."""
from threading import Lock

CHART_INTERVALS = (60, 300, 900, 3600)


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
            self.sessions[key]=(revision,instrument,interval,mode)
            return True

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
            result=self.engine.close()
            if result:
                self.sessions.clear()
                self.revoked.clear()
            return result

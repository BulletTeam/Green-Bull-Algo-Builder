"""Continuously refresh the canonical public stored-market research report.

One bounded, read-only worker; no broker session, order, strategy, notification
or private user data. A monitor result is a process-local calculation receipt,
not a durable historical report or a live market quote.
"""
from collections import OrderedDict
from datetime import date, datetime, timezone
import logging
from threading import Event, Lock, Thread
from uuid import UUID
from zoneinfo import ZoneInfo

from .research_evidence import canonical
from .prepared_math import PreparedBusy, background_preparation

LOG=logging.getLogger(__name__)
IST=ZoneInfo("Asia/Kolkata")
MAX_CATALOG=10000
SCOPE={"timeframe":"daily","window":120}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def summarize_report(report):
    """Keep a bounded index of independent research, not a second engine."""
    if report.get("live") is not False or report.get("execution_eligible") is not False:
        raise ValueError("unexpected research authorization")
    if canonical({k:v for k,v in report.items() if k!="evidence_sha256"})[1]!=report.get("evidence_sha256"):
        raise ValueError("research report evidence digest mismatch")
    g=report["trend_genesis"]
    nearest=g["matches"][0] if g["matches"] else None
    return dict(report_sha256=report["evidence_sha256"],source_day=report["as_of"],
                source_status=report["status"],history_count=g["history_count"],
                history_sha256=g["source_history_sha256"],genesis_status=g["status"],
                candidate_count=g["candidate_count"],
                nearest_match={k:nearest[k] for k in ("phase","start_day","end_day","outcome","distance","common_channels")} if nearest else None,
                outcome_counts=dict(g["event_counts"]),
                financial_status=report["fundamental_evidence"]["status"],
                financial_facts=report["fundamental_evidence"]["history_fact_count"],
                participation=report["volume"]["volume_ratio5_50"],
                cycle_samples=report["fusion"]["seasonal_samples"],
                regime=report["volatility"]["regime"],
                engine_states=dict(report["fusion"]["engine_states"]))


class ResearchMonitor:
    """Keyset sweep, bounded memory, source-digest invalidation, failure isolation.

    The callbacks accept only public canonical market data. Authentication
    remains at every web entrypoint. One failed instrument must not stop the
    next. A failed page leaves the cursor unchanged for retry.
    """
    def __init__(self,page,load,prepare,*,interval=5,batch=4,capacity=MAX_CATALOG,clock=None):
        if not callable(page) or not callable(load) or not callable(prepare):
            raise ValueError("research monitor requires canonical callbacks")
        if type(interval) is not int or not 2<=interval<=300 or type(batch) is not int or not 1<=batch<=8 or type(capacity) is not int or not 1<=capacity<=MAX_CATALOG:
            raise ValueError("invalid research monitor bounds")
        self.page=page;self.load=load;self.prepare=prepare
        self.interval=interval;self.batch=batch;self.capacity=capacity
        self.clock=clock or (lambda:datetime.now(IST).date())
        if clock is not None and not callable(clock):raise ValueError("invalid research monitor clock")
        self.lock=Lock();self.cycle_lock=Lock();self.stop=Event();self.thread=None
        self.entries=OrderedDict();self.cursor=None;self.generation=0
        self.sweep_day=None;self.last_sweep_day=None
        self.last_sweep=None;self.last_cycle=None;self.page_error=False
        self.deferred=0;self.backpressure=False
        self.counts=dict(checked=0,recomputed=0,unchanged=0,failed=0,evicted=0)
        self.sweep_counts=dict.fromkeys(self.counts,0)
        self.last_completed_sweep=None
    def _record(self,key,record,outcome):
        # The snapshot must never show an entry ahead of its published cursor
        # or counts. Cancellation cannot commit a half-published observation.
        with self.lock:
            if self.stop.is_set():return False
            self.entries[key]=record
            self.entries.move_to_end(key)
            evicted=0
            while len(self.entries)>self.capacity:
                self.entries.popitem(last=False);evicted+=1
            for counts in (self.counts,self.sweep_counts):
                counts["checked"]+=1
                counts[outcome]+=1
                counts["evicted"]+=evicted
            self.cursor=key
            return True
    def _today(self):
        today=self.clock()
        if type(today) is not date:raise ValueError("research monitor requires an IST calendar date")
        return today
    def cycle(self):
        # A second invocation cannot race the worker's cursor or publish a
        # second result for the same page. Do not queue an overlapping sweep.
        if self.stop.is_set() or not self.cycle_lock.acquire(blocking=False):return
        try:
            with background_preparation():self._cycle()
        finally:self.cycle_lock.release()
    def _cycle(self):
        try:
            today=self._today()
            day=today.isoformat()
            with self.lock:
                if self.sweep_day!=day:
                    self.sweep_day=day;self.cursor=None
                    self.sweep_counts=dict.fromkeys(self.counts,0)
            items=self.page(self.cursor,self.batch,today)
            if not isinstance(items,list) or len(items)>self.batch:raise ValueError("catalog page bound")
            if any(not isinstance(row,dict) or not isinstance(row.get("id"),str)
                   or not isinstance(row.get("symbol"),str) or not 1<=len(row["symbol"])<=80
                   or row.get("exchange") not in ("NSE","BSE") for row in items):
                raise ValueError("invalid research catalog identity")
            keys=[str(UUID(row["id"])) for row in items]
            if keys!=sorted(set(keys)) or (keys and self.cursor is not None and keys[0]<=self.cursor):
                raise ValueError("invalid research catalog cursor")
        except Exception:
            with self.lock:
                self.page_error=True;self.last_cycle=stamp()
            LOG.warning("Research catalog page unavailable")
            return
        with self.lock:self.page_error=False;self.backpressure=False
        for item,key in zip(items,keys):
            if self.stop.is_set():return
            try:
                data=self.load(item,today)
                if (not data.get("instrument") or data["instrument"]["id"]!=key
                        or data.get("symbol")!=item["symbol"] or data.get("exchange")!=item["exchange"]):
                    raise ValueError("research instrument identity changed")
                source=canonical([today.isoformat(),data,SCOPE])[1]
                with self.lock:old=self.entries.get(key)
                unchanged=old is not None and old["state"]=="checked" and old["source_sha256"]==source
                if unchanged:result=old["result"]
                else:
                    report=self.prepare(data,today)
                    if (report.get("instrument")!=data["instrument"] or report.get("symbol")!=item["symbol"]
                            or report.get("exchange")!=item["exchange"]
                            or any(report.get(k)!=v for k,v in SCOPE.items())):
                        raise ValueError("research report scope mismatch")
                    result=summarize_report(report)
                if self.stop.is_set():return
                record=dict(id=key,symbol=item["symbol"],exchange=item["exchange"],state="checked",
                            source_sha256=source,checked_at=stamp(),checked_day=day,generation=self.generation,
                            result=result)
                if not self._record(key,record,"unchanged" if unchanged else "recomputed"):return
            except PreparedBusy:
                # A busy budget is not missing data. Do not advance the cursor
                # or replace the last validated receipt with a false failure.
                with self.lock:
                    self.backpressure=True;self.deferred+=1;self.last_cycle=stamp()
                return
            except Exception:
                if self.stop.is_set():return
                if not self._record(key,dict(id=key,symbol=item["symbol"],exchange=item["exchange"],state="unavailable",
                                    source_sha256=None,checked_at=stamp(),checked_day=day,generation=self.generation,result=None),"failed"):return
                LOG.warning("Stored research calculation unavailable")
        with self.lock:
            if self.stop.is_set():return
            self.last_cycle=stamp()
            if len(items)<self.batch:
                # Remove delisted/disappeared identities only after a full sweep.
                for key in list(self.entries):
                    if (self.entries[key]["generation"]!=self.generation or
                            self.entries[key]["checked_day"]!=day):del self.entries[key]
                self.generation+=1;self.cursor=None;self.last_sweep=self.last_cycle;self.last_sweep_day=day
                self.last_completed_sweep=dict(day=day,completed_at=self.last_cycle,
                    state="complete_with_failures" if self.sweep_counts["failed"] else "complete",
                    counters=dict(self.sweep_counts))
                self.sweep_counts=dict.fromkeys(self.counts,0)
    def snapshot(self,ids):
        """Authenticated caller supplies only already-resolved public IDs."""
        if not isinstance(ids,list) or len(ids)>8:raise ValueError("research monitor selection bound")
        keys=[str(UUID(v)) for v in ids]
        try:day=self._today().isoformat()
        except Exception:day=None
        with self.lock:
            selected=[]
            for key in keys:
                if key not in self.entries:continue
                item=dict(self.entries[key])
                if day is None or item["checked_day"]!=day:
                    item["state"]="stale"
                selected.append(item)
            result=dict(state="stopped" if self.stop.is_set() else "degraded" if self.page_error or day is None else
                        "running" if self.thread is not None and self.thread.is_alive() else
                        "degraded" if self.thread is not None else "not_started",
                        scope=dict(SCOPE),last_sweep=self.last_sweep,last_cycle=self.last_cycle,
                        backpressure=self.backpressure,deferred=self.deferred,
                        current_day=day,sweep_day=self.sweep_day,last_sweep_day=self.last_sweep_day,
                        completed_sweeps=self.generation,retained=len(self.entries),counters=dict(self.counts),
                        current_sweep=dict(day=self.sweep_day,counters=dict(self.sweep_counts),in_progress=self.cursor is not None),
                        last_completed_sweep=self.last_completed_sweep,
                        items=selected,live=False,execution_eligible=False,
                        durable=False,source="canonical_stored_market",interval_seconds=self.interval)
            # Return independent objects, never mutable references to worker state.
            import json
            return json.loads(canonical(result)[0])
    def _loop(self):
        while not self.stop.is_set():
            self.cycle()
            self.stop.wait(self.interval)
    def start(self):
        with self.lock:
            if self.thread is not None or self.stop.is_set():raise ValueError("research monitor already used")
            self.thread=Thread(target=self._loop,name="gb-stored-research-monitor",daemon=True)
            self.thread.start()
    def close(self):
        self.stop.set()
        with self.lock:thread=self.thread
        if thread is not None:thread.join()

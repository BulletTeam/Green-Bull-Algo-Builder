"""Bounded shared cache for public stored-market numerical evidence only.

Callers must authenticate and read current authorized source evidence first.
This cache does not store session data, credentials, broker data or live signals.
"""
from collections import OrderedDict
from concurrent.futures import Future
from hashlib import sha256
import json
from threading import Lock, local

class PreparedMath:
    def __init__(self,max_bytes=8*1024*1024,max_entries=128,max_inflight=4):
        if any(type(v) is not int or v<1 for v in (max_bytes,max_entries,max_inflight)):
            raise ValueError('invalid cache budget')
        self.max_bytes=max_bytes;self.max_entries=max_entries;self.max_inflight=max_inflight
        self.lock=Lock();self.entries=OrderedDict();self.flights={};self.bytes=0
        self.active=local()
        self.counters=dict(hit=0,miss=0,joined=0,evicted=0,bypassed=0)
    @staticmethod
    def encode(value):
        return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
    def get(self,method,source,compute):
        # Keys use exact source values, observation provenance and method/version.
        raw=self.encode([method,source])
        if not callable(compute):raise ValueError('invalid calculation callback')
        key=sha256(raw).digest()
        active=getattr(self.active,'keys',None)
        if active is None:active=self.active.keys=set()
        if key in active:raise ValueError('recursive prepared calculation')
        active.add(key)
        try:return self._get(key,len(raw),compute,active)
        finally:active.remove(key)
    def _get(self,key,size,compute,active):
        if size>self.max_bytes:
            with self.lock:self.counters["bypassed"]+=1
            # Bypassing storage must not bypass the JSON evidence contract
            # or return a mutable object owned by the calculation callback.
            return json.loads(self.encode(compute()))
        with self.lock:
            cached=self.entries.get(key)
            if cached is not None:
                self.entries.move_to_end(key);self.counters["hit"]+=1
                return json.loads(cached)
            future=self.flights.get(key)
            if future is not None:
                # Nested calculations cannot wait on another leader: that
                # leader may already depend on this thread's outer flight.
                if len(active)>1:raise ValueError('nested prepared calculation would wait')
                self.counters["joined"]+=1;leader=False
            elif len(self.flights)>=self.max_inflight:
                self.counters["bypassed"]+=1;leader=True
            else:
                future=Future();self.flights[key]=future
                self.counters["miss"]+=1;leader=True
        if not leader:return json.loads(future.result())
        try:
            value=self.encode(compute())
            with self.lock:
                if future is not None and len(value)<=self.max_bytes:
                    while self.entries and (self.bytes+len(value)>self.max_bytes or len(self.entries)>=self.max_entries):
                        _,removed=self.entries.popitem(last=False);self.bytes-=len(removed);self.counters["evicted"]+=1
                    self.entries[key]=value;self.bytes+=len(value)
            if future is not None:future.set_result(value)
            return json.loads(value)
        except BaseException as exc:
            if future is not None:future.set_exception(exc)
            raise
        finally:
            if future is not None:
                with self.lock:self.flights.pop(key,None)
    def stats(self):
        with self.lock:return dict(self.counters,entries=len(self.entries),bytes=self.bytes,inflight=len(self.flights))

PUBLIC_MATH=PreparedMath()

def prepared_daily_metrics(bars):
    from .instrument_research import summarize
    from .research_risk import risk_metrics
    return PUBLIC_MATH.get("daily-metrics-v1",bars,lambda:{**summarize(bars),**risk_metrics(bars)})

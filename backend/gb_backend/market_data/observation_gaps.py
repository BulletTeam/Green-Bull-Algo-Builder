"""Bounded observation-gap metadata, not proof of lost exchange ticks."""
from collections import deque
from copy import deepcopy
from decimal import Decimal, InvalidOperation


def classify_reviewed_gap(calendar, observed, *, unit="minute", provider_empty=False, stale=False):
    """Classify observed coverage without treating unknown dates as trading days."""
    from gap_recovery import compare_grid
    if unit not in ("minute","session") or type(provider_empty) is not bool or type(stale) is not bool:
        raise ValueError("invalid coverage classification")
    got=set(observed)
    if any(type(x) is not int or not 0<=x<(1440 if unit=="minute" else 1) for x in got):
        raise ValueError("invalid observation bucket")
    def ranges(values):
        out=[]
        for value in sorted(values):
            if out and out[-1][1]==value:out[-1][1]+=1
            else:out.append([value,value+1])
        return out
    state=calendar["status"]
    if state=="unknown":
        return dict(kind="unknown",unit=unit,expected=None,covered=None,missing_ranges=None,extra_ranges=None)
    if state not in ("open","closed"):raise ValueError("invalid reviewed session status")
    reviewed=calendar.get("spans")
    if (not isinstance(reviewed,(list,tuple)) or len(reviewed)>1440
            or bool(reviewed)!=(state=="open")):
        raise ValueError("invalid reviewed session spans")
    if unit=="session":
        compare_grid(reviewed,())
    spans=reviewed if unit=="minute" else ([[0,1]] if state=="open" else [])
    grid=compare_grid(spans,got)
    missing=grid["missing"];extra=grid["extra"];covered=grid["covered"]
    kind=("unexpected" if extra else "closed") if state=="closed" else (
        "provider_empty" if missing and not covered and provider_empty else
        "missing" if missing and not covered else "partial" if missing else
        "unexpected" if extra else "stale" if stale else "observed")
    return dict(kind=kind,unit=unit,expected=len(grid["expected"]),covered=len(covered),
                missing_ranges=ranges(missing),extra_ranges=ranges(extra))


class ObservationGaps:
    def __init__(self, interval_ms, limit=120):
        if type(interval_ms) is not int or interval_ms <= 0:
            raise ValueError('invalid interval')
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError('invalid gap limit')
        self.interval = interval_ms
        self.items = deque(maxlen=limit)
        self.count = 0
        self.previous = None

    def observe(self, generation, stamp):
        if type(generation) is not int or generation < 1 or type(stamp) is not int or stamp < 946684800000:
            raise ValueError('invalid observation')
        gap = None
        previous = self.previous
        if previous is not None:
            old_generation, old_stamp = previous
            if generation < old_generation or (generation == old_generation and stamp < old_stamp):
                raise ValueError('out of order observation')
            missing = max(0, stamp // self.interval - old_stamp // self.interval - 1)
            if generation != old_generation or missing:
                gap = dict(reason='reconnect' if generation != old_generation else 'unobserved_buckets',
                    previous_generation=old_generation, generation=generation,
                    previous_broker_time_ms=old_stamp, next_broker_time_ms=stamp,
                    unobserved_buckets=missing if stamp >= old_stamp else None,
                    clock_regression=stamp < old_stamp,
                    start_ms=(old_stamp // self.interval + 1) * self.interval if missing else None,
                    end_ms=stamp // self.interval * self.interval if missing else None,
                    backfill_status='unfilled', backfill_reason='not_requested',
                    backfill_evidence=[])
                self.items.append(gap)
                self.count += 1
        self.previous = (generation, stamp)
        return gap

    def unfilled(self, gap, reason):
        if not any(item is gap for item in self.items) or gap['backfill_status']=='filled':
            raise ValueError('inactive gap')
        gap['backfill_reason']=reason

    def recover(self, gap, rows, segment, token, *, max_buckets, max_span_ms):
        """Accept only exact, fully covered historical buckets from a trusted hook.

        A recovered bucket is provider-reported historical OHLC, not a live
        tick or proof of lossless exchange continuity. No partial writes.
        """
        if not any(item is gap for item in self.items) or gap['backfill_status']=='filled':
            raise ValueError('inactive gap')
        count=gap['unobserved_buckets']
        if gap['reason']!='reconnect' or not count or gap['clock_regression']:
            self.unfilled(gap,'no_recoverable_buckets')
            return []
        if count>max_buckets or count*self.interval>max_span_ms:
            self.unfilled(gap,'limit_exceeded')
            return []
        if not isinstance(rows,list):
            self.unfilled(gap,'invalid_evidence')
            return []
        if len(rows)>count:
            self.unfilled(gap,'limit_exceeded')
            return []
        if len(rows)<count:
            self.unfilled(gap,'provider_empty' if not rows else 'partial_coverage')
            return []
        bars={}
        try:
            for row in rows:
                start=row['start_ms']
                if (type(start) is not int or not gap['start_ms']<=start<gap['end_ms']
                        or start%self.interval or start in bars
                        or type(row['interval_ms']) is not int or row['interval_ms']!=self.interval
                        or (row['segment'],row['token'])!=(segment,token)):
                    raise ValueError('historical scope')
                source,evidence=row['source'],row['evidence_id']
                if any(not isinstance(x,str) or not x.strip() or len(x)>256 for x in (source,evidence)):
                    raise ValueError('historical provenance')
                prices={}
                for name in ('open','high','low','close'):
                    raw=row[name]
                    if type(raw) not in (str,int,float) or len(str(raw))>40:
                        raise ValueError('historical price')
                    px=Decimal(str(raw))
                    if not px.is_finite() or not 0<px<=Decimal('1000000000') or px.as_tuple().exponent < -12:
                        raise ValueError('historical price')
                    prices[name]=px
                if not prices['low']<=min(prices['open'],prices['close'])<=max(prices['open'],prices['close'])<=prices['high']:
                    raise ValueError('historical OHLC')
                bars[start]=dict(start_ms=start,interval_ms=self.interval,segment=segment,token=token,
                    source=source,evidence_id=evidence,**{k:str(v) for k,v in prices.items()},
                    volume=None,observations=None,complete=False,continuity_verified=False,
                    execution_eligible=False,backfilled=True)
        except (KeyError,TypeError,ValueError,InvalidOperation):
            self.unfilled(gap,'invalid_evidence')
            return []
        ordered=[bars[start] for start in sorted(bars)]
        gap.update(backfill_status='filled',backfill_reason=None,
                   backfill_evidence=[dict(start_ms=b['start_ms'],source=b['source'],evidence_id=b['evidence_id']) for b in ordered])
        return ordered

    def snapshot(self):
        return dict(items=deepcopy(list(self.items)), count=self.count,
                    truncated=self.count > len(self.items), continuity_verified=False,
                    backfill_applied=any(item['backfill_status']=='filled' for item in self.items))

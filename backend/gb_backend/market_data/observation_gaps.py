"""Bounded observation-gap metadata, not proof of lost exchange ticks."""
from collections import deque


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
    spans=calendar["spans"] if unit=="minute" else ([[0,1]] if state=="open" else [])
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
        previous = self.previous
        if previous is not None:
            old_generation, old_stamp = previous
            if generation < old_generation or (generation == old_generation and stamp < old_stamp):
                raise ValueError('out of order observation')
            missing = max(0, stamp // self.interval - old_stamp // self.interval - 1)
            if generation != old_generation or missing:
                self.items.append(dict(reason='reconnect' if generation != old_generation else 'unobserved_buckets',
                    previous_generation=old_generation, generation=generation,
                    previous_broker_time_ms=old_stamp, next_broker_time_ms=stamp,
                    unobserved_buckets=missing if stamp >= old_stamp else None,
                    clock_regression=stamp < old_stamp))
                self.count += 1
        self.previous = (generation, stamp)

    def snapshot(self):
        return dict(items=[dict(item) for item in self.items], count=self.count,
                    truncated=self.count > len(self.items), continuity_verified=False,
                    backfill_applied=False)

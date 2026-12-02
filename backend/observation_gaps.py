"""Bounded observation-gap metadata, not proof of lost exchange ticks."""
from collections import deque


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

"""Research-only historical clock and content-addressed checkpoints."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json


def _utc(value: str) -> str:
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError('timezone required')
    return dt.astimezone(timezone.utc).isoformat(timespec='microseconds')


def _encode(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=True, allow_nan=False).encode('utf-8')


def _hash(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


@dataclass(frozen=True)
class Observation:
    observed_at: str
    acquired_at: str | None
    effective_at: str | None
    payload: bytes
    evidence_hash: str
    calendar_revision: str = ''
    coverage_revision: str = ''
    verified: bool = False

    def __post_init__(self):
        for name in ('observed_at', 'acquired_at', 'effective_at'):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _utc(value))
        if not isinstance(self.payload, bytes) or _hash(self.payload) != self.evidence_hash:
            raise ValueError('evidence hash mismatch')
        if self.verified and (not self.acquired_at or not self.effective_at
                              or not self.calendar_revision or not self.coverage_revision):
            raise ValueError('verified evidence requires chronology, calendar and coverage')

    def available(self, cursor: str) -> bool:
        return (self.observed_at <= cursor and
                (self.acquired_at is None or self.acquired_at <= cursor) and
                (self.effective_at is None or self.effective_at <= cursor))


@dataclass(frozen=True)
class ReplayClock:
    panels: tuple[tuple[str, tuple[Observation, ...]], ...]
    cursor: str
    paused: bool = True
    pins: tuple[str, ...] = ()
    basis: str = "acquisition_aware"

    def __post_init__(self):
        object.__setattr__(self, 'cursor', _utc(self.cursor))
        if self.basis not in ("acquisition_aware","retrospective_observed"):
            raise ValueError('unsupported replay clock basis')
        if not isinstance(self.panels, tuple) or not self.panels:
            raise ValueError('selected panels required')
        names = set()
        for name, rows in self.panels:
            if not isinstance(name, str) or not name or name in names or not isinstance(rows, tuple):
                raise ValueError('unique selected panels required')
            names.add(name)
            if any(not isinstance(row, Observation) for row in rows):
                raise ValueError('invalid observation')
            times = tuple(row.observed_at for row in rows)
            if times != tuple(sorted(set(times))):
                raise ValueError('observations must be unique and ordered')
        if self.cursor not in self.timeline or any(pin not in self.timeline for pin in self.pins):
            raise ValueError('cursor and pins must be on available timeline')

    @property
    def timeline(self):
        # Retrospective observations preserve acquisition/effective metadata,
        # but step by observed dates only. They must never be marked point-in-time.
        if self.basis=="retrospective_observed":
            return tuple(sorted({r.observed_at for _,rows in self.panels for r in rows}))
        return tuple(sorted({max(x for x in (r.observed_at, r.acquired_at, r.effective_at)
                                  if x is not None) for _, rows in self.panels for r in rows}))

    def pause(self, paused=True):
        return replace(self, paused=bool(paused))

    def seek(self, timestamp):
        index = bisect_right(self.timeline, _utc(timestamp)) - 1
        if index < 0:
            raise ValueError('no available observation at requested time')
        return replace(self, cursor=self.timeline[index])

    def step(self, direction=1):
        if direction not in (-1, 1):
            raise ValueError('step must be -1 or 1')
        i = self.timeline.index(self.cursor) + direction
        return replace(self, cursor=self.timeline[min(max(i, 0), len(self.timeline)-1)])

    def pin(self):
        return replace(self, pins=tuple(dict.fromkeys((*self.pins, self.cursor))))

    def frame(self, max_age_seconds=None):
        if max_age_seconds is not None and max_age_seconds < 0:
            raise ValueError('invalid maximum age')
        result = {}
        for name, rows in self.panels:
            row = next((r for r in reversed(rows)
                        if (r.observed_at<=self.cursor if self.basis=="retrospective_observed" else r.available(self.cursor))),None)
            status = 'missing' if row is None else 'unverified'
            if row is not None and row.verified and self.basis=="acquisition_aware":
                status = 'verified'
                if max_age_seconds is not None and (datetime.fromisoformat(self.cursor) -
                        datetime.fromisoformat(row.observed_at)).total_seconds() > max_age_seconds:
                    status = 'stale'
            result[name] = {'mode': 'historical_replay', 'as_of': self.cursor,
                            'status': status, 'observation': row,
                            'point_in_time_verified': status == 'verified'}
        return result

    def checkpoint(self, *, inputs, layout, tool_revisions):
        panels = [[name, [{**r.__dict__, 'payload': r.payload.hex()} for r in rows]]
                  for name, rows in self.panels]
        payload={'version': 1, 'mode': 'historical_replay', 'panels': panels,
                 'cursor': self.cursor, 'paused': self.paused, 'pins': self.pins,
                 'inputs': inputs, 'layout': layout, 'tool_revisions': tool_revisions}
        if self.basis!="acquisition_aware":payload['basis']=self.basis
        body = _encode(payload)
        return body, _hash(body)


def reopen_checkpoint(body: bytes, expected_hash: str):
    """Rebuild solely from captured evidence; never read current market data."""
    if _hash(body) != expected_hash:
        raise ValueError('checkpoint integrity failure')
    data = json.loads(body)
    if data['version'] != 1 or data['mode'] != 'historical_replay':
        raise ValueError('unsupported checkpoint')
    panels = tuple((name, tuple(Observation(**{**r, 'payload': bytes.fromhex(r['payload'])})
                                for r in rows)) for name, rows in data['panels'])
    clock = ReplayClock(panels, data['cursor'], data['paused'], tuple(data['pins']),
                        data.get('basis','acquisition_aware'))
    return clock, {k: data[k] for k in ('inputs', 'layout', 'tool_revisions')}

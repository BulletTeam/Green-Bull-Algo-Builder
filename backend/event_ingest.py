"""Read actual equity_ingest SQLite snapshots; never infer publication dates."""
import datetime as dt
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
DATASETS = ('earnings_history', 'calendar')
MAX_PAYLOAD = 2_000_000
MAX_SNAPSHOTS = 1000


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[T ].+)?', value):
        raise ValueError('event date must be ISO text')
    if len(value) == 10:
        return dt.date.fromisoformat(value).isoformat()
    stamp = dt.datetime.fromisoformat(value)
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(IST)
    return stamp.date().isoformat()


def _stamp(value, now):
    stamp = dt.datetime.fromisoformat(value)
    if stamp.utcoffset() is None or stamp > now:
        raise ValueError('invalid snapshot timestamp')
    return stamp.astimezone(dt.timezone.utc)


def _reject_constant(value):
    raise ValueError('nonfinite source JSON')


def parse_snapshot(isin, dataset, observed_on, source, raw, fetched_at, *, now):
    """Preserve the entire original payload and label the actual date semantics."""
    if not re.fullmatch(r'[A-Z0-9]{12}', isin) or dataset not in DATASETS or source != 'yahoo':
        raise ValueError('unsupported snapshot identity')
    stamp = _stamp(fetched_at, now)
    if stamp.astimezone(IST).date().isoformat() != observed_on:
        raise ValueError('snapshot day mismatch')
    if not isinstance(raw, str) or len(raw.encode('utf-8')) > MAX_PAYLOAD:
        raise ValueError('invalid snapshot size')
    payload = json.loads(raw, parse_constant=_reject_constant)
    if not isinstance(payload, dict):
        raise ValueError('snapshot must be an object')
    events = []

    def add(category, kind, first, last=None):
        first = _day(first)
        last = _day(last) if last is not None else first
        if first > last:
            raise ValueError('reversed date range')
        event = dict(isin=isin, dataset=dataset, source=source, category=category,
                     date_kind=kind, event_day=first, event_end_day=last,
                     observed_at=stamp.isoformat(), raw_payload=raw)
        encoded = json.dumps(event, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
        event['evidence_digest'] = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
        events.append(event)

    if dataset == 'earnings_history':
        index, columns, data = (payload.get(k) for k in ('index', 'columns', 'data'))
        if not all(isinstance(v, list) for v in (index, columns, data)) or len(index) != len(data):
            raise ValueError('invalid split earnings frame')
        if not columns or len(index) > 1000 or len(set(index)) != len(index):
            raise ValueError('invalid earnings index')
        for day, values in zip(index, data):
            if not isinstance(values, list) or len(values) != len(columns):
                raise ValueError('invalid earnings row')
            add('earnings', 'fiscal_period_end', day)
    else:
        for key, category, kind in (('Earnings Date', 'earnings', 'expected_earnings_date'),
                                    ('Dividend Date', 'event', 'dividend_date'),
                                    ('Ex-Dividend Date', 'event', 'ex_dividend_date')):
            value = payload.get(key)
            if value is None or value == []:
                continue
            values = value if isinstance(value, list) else [value]
            if not 1 <= len(values) <= (2 if key == 'Earnings Date' else 1):
                raise ValueError('unsupported calendar date range')
            add(category, kind, values[0], values[-1])
    return events


def read_equity_events(path, isin, *, now=None, stale_after=dt.timedelta(days=7)):
    """Bounded, read-only source extraction for one ISIN; explicit coverage states.

    Old observations are returned even when the latest fetch failed or is stale.
    Yahoo calendar is not an exchange announcement feed.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.utcoffset() is None or stale_after <= dt.timedelta(0):
        raise ValueError('invalid freshness policy')
    if not isinstance(isin, str) or not re.fullmatch(r'[A-Z0-9]{12}', isin):
        raise ValueError('invalid ISIN')
    path = Path(path).expanduser()
    result = dict(isin=isin, observations=[], coverage={'announcements': 'missing'})
    if path.is_symlink() or not path.is_file():
        result['coverage'].update(dict.fromkeys(DATASETS, 'missing'))
        return result
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)) as c:
        c.execute('PRAGMA query_only=ON')
        c.execute('BEGIN')
        for dataset in DATASETS:
            try:
                rows = c.execute('SELECT observed_on,source,payload,fetched_at FROM snapshots '
                                 'WHERE isin=? AND dataset=? ORDER BY observed_on,source LIMIT ?',
                                 (isin, dataset, MAX_SNAPSHOTS+1)).fetchall()
                state = c.execute('SELECT status,last_attempt FROM sync_state WHERE isin=? AND dataset=?',
                                  (isin, dataset)).fetchone()
                if len(rows) > MAX_SNAPSHOTS:
                    raise ValueError('snapshot limit exceeded')
                events, stamps = [], []
                for day, source, raw, fetched in rows:
                    events.extend(parse_snapshot(isin, dataset, day, source, raw, fetched, now=now))
                    stamps.append(_stamp(fetched, now))
                if state and state[0] == 'error':
                    status = 'failed'
                elif state and state[0] == 'unavailable':
                    status = 'missing'
                elif not stamps or not events:
                    status = 'missing'
                elif now-max(stamps) >= stale_after or not state or state[0] != 'ok':
                    status = 'stale'
                else:
                    status = 'available'
                result['observations'].extend(events)
            except (sqlite3.Error, ValueError, TypeError, OverflowError):
                status = 'failed'
            result['coverage'][dataset] = status
    return result

"""Validated, bounded equity event import plans; source dates retain their semantics."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from zoneinfo import ZoneInfo

from event_ingest import DATASETS, parse_snapshot, read_equity_events

IST = ZoneInfo('Asia/Kolkata')
CATEGORIES = ('earnings', 'announcement', 'event')
STATES = ('available', 'missing', 'stale', 'failed')
COVERAGE_KEYS = (*DATASETS, 'announcements')
MAX_OBSERVATIONS = 10000
MAX_EVIDENCE_BYTES = 32_000_000
FRESHNESS = timedelta(days=7)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False, allow_nan=False)


def _digest(value):
    return sha256(_canonical(value).encode('utf-8')).hexdigest()


def _utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError('timestamp must be timezone-aware')
    return stamp.astimezone(timezone.utc)


def event_plan(path, isin, *, now=None):
    """Extract a reproducible plan from the actual equity cache (read-only)."""
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError('timezone-aware clock required')
    now = now.astimezone(timezone.utc)
    source = read_equity_events(path, isin, now=now, stale_after=FRESHNESS)
    plan = dict(version=1, isin=isin, captured_at=now.isoformat(),
                coverage=source['coverage'], observations=source['observations'])
    validate_event_plan(plan, now=now)
    return plan


def validate_event_plan(plan, *, now=None):
    """Re-parse raw evidence, reject forged fields and incomplete snapshot rows."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(plan, dict) or set(plan) != {
            'version', 'isin', 'captured_at', 'coverage', 'observations'} or type(plan['version']) is not int or plan['version'] != 1:
        raise ValueError('invalid event plan')
    isin = plan['isin']
    if not isinstance(isin, str) or not re.fullmatch(r'[A-Z0-9]{12}', isin):
        raise ValueError('invalid ISIN')
    captured = _utc(plan['captured_at'])
    if captured > now:
        raise ValueError('future acquisition')
    coverage, rows = plan['coverage'], plan['observations']
    if not isinstance(coverage, dict) or set(coverage) != set(COVERAGE_KEYS):
        raise ValueError('invalid coverage scope')
    if any(v not in STATES for v in coverage.values()) or coverage['announcements'] != 'missing':
        raise ValueError('unsupported coverage claim')
    if not isinstance(rows, list) or len(rows) > MAX_OBSERVATIONS:
        raise ValueError('event plan observation limit')
    expected = {}
    seen = {}
    size = 0
    fields = {'isin', 'dataset', 'source', 'category', 'date_kind', 'event_day',
              'event_end_day', 'observed_at', 'raw_payload', 'evidence_digest'}
    for row in rows:
        if not isinstance(row, dict) or set(row) != fields or row['isin'] != isin:
            raise ValueError('invalid event observation')
        if not all(isinstance(v, str) for v in row.values()):
            raise ValueError('event evidence must be text')
        size += len(row['raw_payload'].encode('utf-8'))
        if size > MAX_EVIDENCE_BYTES:
            raise ValueError('event plan evidence limit')
        stamp = _utc(row['observed_at'])
        key = (row['dataset'], row['source'], row['observed_at'], row['raw_payload'])
        if key not in expected:
            regenerated = parse_snapshot(isin, row['dataset'], stamp.astimezone(IST).date().isoformat(),
                                         row['source'], row['raw_payload'], row['observed_at'], now=captured)
            expected[key] = {r['evidence_digest']: r for r in regenerated}
            seen[key] = set()
        digest = row['evidence_digest']
        if expected[key].get(digest) != row or digest in seen[key]:
            raise ValueError('event evidence mismatch or duplicate')
        seen[key].add(digest)
    if any(set(expected[key]) != seen[key] for key in expected):
        raise ValueError('incomplete snapshot evidence')
    for dataset in DATASETS:
        stamps = [_utc(r['observed_at']) for r in rows if r['dataset'] == dataset]
        if coverage[dataset] == 'available' and (not stamps or captured-max(stamps) >= FRESHNESS):
            raise ValueError('available coverage without fresh evidence')
    return _digest(plan)


def coverage_at(coverage, latest_at, captured_at, *, now=None):
    """Do not turn a failed/missing fetch into success using old observations."""
    now = now or datetime.now(timezone.utc)
    if coverage not in STATES:
        raise ValueError('invalid stored coverage')
    if coverage != 'available':
        return coverage
    if latest_at is None or captured_at is None:
        return 'missing'
    if now-latest_at >= FRESHNESS or now-captured_at >= FRESHNESS:
        return 'stale'
    return 'available'

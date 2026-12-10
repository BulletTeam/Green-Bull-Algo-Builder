"""Owner-authenticated, bounded event evidence reader; no trading authority."""
from datetime import date, datetime, timezone
import re
from uuid import UUID

from sqlalchemy import text

from .reference_event_plans import CATEGORIES, COVERAGE_KEYS, coverage_at

MAX_WINDOW_DAYS = 366
MAX_PAGE = 20


def _day(value):
    if not isinstance(value, str):
        raise ValueError('invalid event date')
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError('invalid ISO event date')
    return day


def event_scope(body, *, now=None):
    """Validate a single instrument, inclusive date window, category and cursor."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError('invalid event cutoff')
    cutoff=now.astimezone(timezone.utc)
    required = {'instrument_id', 'first', 'last', 'category'}
    allowed = required | {'after', 'limit'}
    if not isinstance(body, dict) or not required <= set(body) <= allowed:
        raise ValueError('invalid event query scope')
    if not isinstance(body['instrument_id'], str):
        raise ValueError('invalid instrument ID')
    identity = UUID(body['instrument_id'])
    first, last = _day(body['first']), _day(body['last'])
    if not 0 <= (last-first).days < MAX_WINDOW_DAYS:
        raise ValueError('event window must be at most 366 days')
    category = body['category']
    if category is not None and category not in CATEGORIES:
        raise ValueError('invalid event category')
    limit = body.get('limit', MAX_PAGE)
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE:
        raise ValueError('invalid event page size')
    after = body.get('after')
    after_day, after_digest = None, None
    if after is not None:
        keys={'event_day','evidence_digest'}
        if not isinstance(after,dict) or not keys<=set(after)<=keys|{'as_of'}:
            raise ValueError('invalid event cursor')
        if 'as_of' in after:
            value=after['as_of']
            if not isinstance(value,str) or len(value)>40:raise ValueError('invalid event cutoff')
            try:stamp=datetime.fromisoformat(value)
            except ValueError as exc:raise ValueError('invalid event cutoff') from exc
            if stamp.utcoffset() is None or stamp>now:raise ValueError('invalid event cutoff')
            cutoff=stamp.astimezone(timezone.utc)
        after_day = _day(after['event_day'])
        after_digest = after['evidence_digest']
        if (after_day > last or not isinstance(after_digest, str)
                or not re.fullmatch(r'[0-9a-f]{64}', after_digest)):
            raise ValueError('invalid event cursor')
    return dict(instrument_id=identity, first=first, last=last, category=category,
                after_day=after_day, after_digest=after_digest, limit=limit,
                cutoff=cutoff)


def _query(c, sql, **params):
    return c.execute(text(sql), params)


def _read_events(pool, scope):
    if pool.service != 'reader':
        raise ValueError('market reader service required')
    params = dict(scope)
    params['limit'] += 1
    with pool.transaction() as c:
        c.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        identity = _query(c, """SELECT instrument_id,isin,symbol FROM gb_market.instruments
              WHERE instrument_id=:instrument_id AND exchange='NSE'""",
              instrument_id=scope['instrument_id']).mappings().one_or_none()
        if identity is None:
            raise ValueError('unknown event instrument')
        receipt = _query(c, """SELECT plan_digest,captured_at,coverage
              FROM gb_market.equity_event_imports WHERE instrument_id=:instrument_id
              AND captured_at<=:cutoff AND imported_at<=:cutoff
              ORDER BY captured_at DESC,plan_digest DESC LIMIT 1""",
              instrument_id=scope['instrument_id'], cutoff=scope['cutoff']).mappings().one_or_none()
        rows = _query(c, """SELECT o.evidence_digest,o.dataset,o.source,o.category,o.date_kind,
              o.event_day,o.event_end_day,o.observed_at,o.raw_payload
              FROM gb_market.equity_event_observations o
              JOIN gb_market.equity_event_imports r ON r.plan_digest=o.first_plan_digest
              WHERE o.instrument_id=:instrument_id AND o.event_day<=:last AND o.event_end_day>=:first
                AND o.observed_at<=r.captured_at AND r.captured_at<=:cutoff
                AND r.imported_at<=:cutoff AND r.instrument_id=o.instrument_id
                AND (CAST(:category AS text) IS NULL OR o.category=:category)
                AND (CAST(:after_day AS date) IS NULL OR
                     (o.event_day,o.evidence_digest)>(:after_day,:after_digest))
              ORDER BY o.event_day,o.evidence_digest LIMIT :limit""", **params).mappings().all()
        coverage = dict.fromkeys(COVERAGE_KEYS, 'missing')
        if receipt is not None:
            latest = dict(_query(c, """SELECT o.dataset,max(o.observed_at)
                  FROM gb_market.equity_event_observations o
                  JOIN gb_market.equity_event_imports r ON r.plan_digest=o.first_plan_digest
                  WHERE o.instrument_id=:instrument_id AND o.observed_at<=r.captured_at
                    AND r.captured_at<=:captured_at AND r.imported_at<=:cutoff
                    AND r.instrument_id=o.instrument_id GROUP BY o.dataset""",
                  instrument_id=scope['instrument_id'],captured_at=receipt['captured_at'],
                  cutoff=scope['cutoff']).all())
            coverage = {key: coverage_at(receipt['coverage'][key], latest.get(key),
                                        receipt['captured_at'], now=scope['cutoff'])
                        for key in COVERAGE_KEYS}
    items = []
    for row in rows[:scope['limit']]:
        item = dict(row)
        for key in ('event_day', 'event_end_day', 'observed_at'):
            item[key] = item[key].isoformat()
        items.append(item)
    cursor = None
    if len(rows) > scope['limit']:
        cursor = {key: items[-1][key] for key in ('event_day', 'evidence_digest')}
        cursor['as_of']=scope['cutoff'].isoformat()
    return dict(instrument_id=str(identity['instrument_id']), isin=identity['isin'],
                symbol=identity['symbol'], first=scope['first'].isoformat(),
                last=scope['last'].isoformat(), category=scope['category'],
                coverage=coverage, observations=items, next=cursor,
                coverage_captured_at=receipt['captured_at'].isoformat() if receipt else None,
                coverage_digest=receipt['plan_digest'] if receipt else None,
                exchange_announcements_verified=False)


def owner_event_search(identity_service, token, body):
    """Use the existing trusted owner gate, both before read and before release."""
    pool = identity_service._admin_market_reader(token)
    scope = event_scope(body)
    result = _read_events(pool, scope)
    identity_service._admin_market_reader(token)
    return result

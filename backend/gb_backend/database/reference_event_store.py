"""Atomic append-only PostgreSQL publication of equity event evidence."""
from datetime import datetime, timezone
import json

from sqlalchemy import text

from .reference_event_plans import event_plan, validate_event_plan

TABLE = 'gb_market.equity_event_observations'
RECEIPTS = 'gb_market.equity_event_imports'


def _q(conn, statement, **params):
    return conn.execute(text(statement), params)


def apply_event_plan(pool, plan, expected_digest, *, check=lambda: None, now=None):
    """Publish one verified plan, including zero-observation coverage receipts.

    Existing instrument identity must resolve exactly. No update/delete, no
    synthetic instrument creation, and no partial success on evidence conflict.
    """
    if pool.service != 'ingest':
        raise ValueError('market ingest service required')
    now = now or datetime.now(timezone.utc)
    digest = validate_event_plan(plan, now=now)
    if expected_digest != digest:
        raise ValueError('event plan digest mismatch')
    rows = plan['observations']
    captured = datetime.fromisoformat(plan['captured_at'])
    check()
    with pool.transaction() as c:
        identities = _q(c, """SELECT instrument_id FROM gb_market.instruments
            WHERE exchange='NSE' AND isin=:isin AND canonical_key=:isin""",
            isin=plan['isin']).scalars().all()
        if len(identities) != 1:
            raise ValueError('event instrument missing or ambiguous in central catalog')
        instrument_id = identities[0]
        _q(c, "SELECT pg_advisory_xact_lock(hashtextextended(:key,573418708))",
           key=str(instrument_id))
        existing=_q(c,"""SELECT plan_digest FROM gb_market.equity_event_imports
            WHERE instrument_id=:instrument_id AND captured_at=:captured_at""",
            instrument_id=instrument_id,captured_at=captured).scalar_one_or_none()
        if existing is not None and existing!=digest:
            raise ValueError('conflicting event capture receipt')
        receipt = dict(digest=digest, instrument_id=instrument_id, captured_at=captured,
                       coverage=json.dumps(plan['coverage'], sort_keys=True),
                       observations=len(rows))
        inserted = _q(c, """INSERT INTO gb_market.equity_event_imports
            (plan_digest,instrument_id,captured_at,coverage,observation_count)
            VALUES(:digest,:instrument_id,:captured_at,CAST(:coverage AS jsonb),:observations)
            ON CONFLICT(plan_digest) DO NOTHING RETURNING plan_digest""", **receipt).scalar_one_or_none()
        verified = _q(c, """SELECT count(*) FROM gb_market.equity_event_imports
            WHERE plan_digest=:digest AND instrument_id=:instrument_id AND captured_at=:captured_at
              AND coverage=CAST(:coverage AS jsonb) AND observation_count=:observations""",
            **receipt).scalar_one()
        if verified != 1:
            raise ValueError('event import receipt conflict')
        new_observations = 0
        for offset in range(0, len(rows), 100):
            check()
            batch = json.dumps(rows[offset:offset+100], ensure_ascii=False, allow_nan=False)
            params = dict(instrument_id=instrument_id, rows=batch, digest=digest)
            # A later receipt may repeat an old acquisition, but never attach
            # a different original payload to that same source and instant.
            conflict=_q(c,"""SELECT EXISTS (
                SELECT 1 FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
                    dataset text,source text,observed_at timestamptz,raw_payload text)
                JOIN gb_market.equity_event_observations o
                  ON o.instrument_id=:instrument_id AND o.dataset=r.dataset
                  AND o.source=r.source AND o.observed_at=r.observed_at
                WHERE o.raw_payload IS DISTINCT FROM r.raw_payload
            )""",instrument_id=instrument_id,rows=batch).scalar_one()
            if conflict:raise ValueError('conflicting event acquisition payload')
            new_observations += _q(c, """WITH incoming AS (
                SELECT * FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
                    dataset text, source text, category text, date_kind text,
                    event_day date, event_end_day date, observed_at timestamptz,
                    raw_payload text, evidence_digest text)
              ), inserted AS (
                INSERT INTO gb_market.equity_event_observations
                  (evidence_digest,instrument_id,dataset,source,category,date_kind,event_day,
                   event_end_day,observed_at,raw_payload,first_plan_digest)
                SELECT evidence_digest,:instrument_id,dataset,source,category,date_kind,event_day,
                   event_end_day,observed_at,raw_payload,:digest FROM incoming
                ON CONFLICT(evidence_digest) DO NOTHING RETURNING evidence_digest
              ) SELECT count(*) FROM inserted""", **params).scalar_one()
            matched = _q(c, """SELECT count(*) FROM
                jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(
                    dataset text, source text, category text, date_kind text,
                    event_day date, event_end_day date, observed_at timestamptz,
                    raw_payload text, evidence_digest text)
                JOIN gb_market.equity_event_observations o ON o.evidence_digest=r.evidence_digest
                WHERE o.instrument_id=:instrument_id AND o.dataset=r.dataset AND o.source=r.source
                  AND o.category=r.category AND o.date_kind=r.date_kind AND o.event_day=r.event_day
                  AND o.event_end_day=r.event_end_day AND o.observed_at=r.observed_at
                  AND o.raw_payload=r.raw_payload""", **params).scalar_one()
            if matched != len(rows[offset:offset+100]):
                raise ValueError('stored event evidence conflict')
        if inserted is None and new_observations:
            raise ValueError('replayed receipt had missing observations')
        check()
        return dict(state='imported' if inserted is not None else 'already_imported',
                    plan_digest=digest, instrument_id=str(instrument_id),
                    observations=len(rows), inserted_observations=new_observations,
                    coverage=dict(plan['coverage']))


def ingest_equity_events(pool, path, isin, *, check=lambda: None, now=None):
    """Read the existing equity_ingest cache and publish it transactionally."""
    if pool.service != 'ingest':
        raise ValueError('market ingest service required')
    now = now or datetime.now(timezone.utc)
    check()
    plan = event_plan(path, isin, now=now)
    check()
    return apply_event_plan(pool, plan, validate_event_plan(plan, now=now), check=check, now=now)

"""Set-based immutable PostgreSQL import for bounded derivative archive plans."""
from sqlalchemy import text

from .derivative_identity import dhan_identity
from .derivative_plans import (verify_plan,verify_future_contract_evidence,
                               verify_option_contract_evidence)
from ..brokers.dhan.dhan_manifest import future_terms,option_terms
from datetime import datetime,timezone
from .reference_plans import canonical

LOCK=573418684
CHUNK=250


def q(c,sql,**params):
    return c.execute(text(sql),params)


SERIES_FIELDS="""series_id text,archive text,source_key text,identity_kind text,underlying text,
    segment text,instrument_kind text,interval_minutes integer,expiry date,option_type text,
    strike numeric,lot_size integer,metadata jsonb,metadata_digest text"""
SERIES_COLS="""series_id,archive,source_key,identity_kind,underlying,segment,instrument_kind,
    interval_minutes,expiry,option_type,strike,lot_size,metadata,metadata_digest"""
SERIES_INSERT=f"""
INSERT INTO gb_market.derivative_series({SERIES_COLS})
SELECT {SERIES_COLS} FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b({SERIES_FIELDS})
ON CONFLICT DO NOTHING
"""
SERIES_VERIFY=f"""
SELECT count(*) FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b({SERIES_FIELDS})
JOIN gb_market.derivative_series d USING(series_id)
WHERE (d.archive,d.source_key,d.identity_kind,d.underlying,d.segment,d.instrument_kind,
       d.interval_minutes,d.expiry,d.option_type,d.strike,d.lot_size,d.metadata,d.metadata_digest)
    IS NOT DISTINCT FROM
      (b.archive,b.source_key,b.identity_kind,b.underlying,b.segment,b.instrument_kind,
       b.interval_minutes,b.expiry,b.option_type,b.strike,b.lot_size,b.metadata,b.metadata_digest)
"""
BAR_FIELDS="""ts bigint,revision_epoch bigint,trade_day date,open numeric,high numeric,low numeric,
    close numeric,volume bigint,oi bigint,iv numeric,observed_strike numeric,spot numeric,
    volume_zero_ambiguous boolean,oi_zero_ambiguous boolean"""
BAR_COLS="""ts,revision_epoch,trade_day,open,high,low,close,volume,oi,iv,observed_strike,spot,
    volume_zero_ambiguous,oi_zero_ambiguous"""
BAR_INSERT=f"""
INSERT INTO gb_market.derivative_observations(series_id,{BAR_COLS},batch_digest)
SELECT :series_id,{BAR_COLS},:batch FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b({BAR_FIELDS})
ON CONFLICT DO NOTHING
"""
BAR_VERIFY=f"""
SELECT count(*) FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b({BAR_FIELDS})
JOIN gb_market.derivative_observations d USING(ts,revision_epoch)
WHERE d.series_id=:series_id AND
    (d.trade_day,d.open,d.high,d.low,d.close,d.volume,d.oi,d.iv,d.observed_strike,d.spot,
     d.volume_zero_ambiguous,d.oi_zero_ambiguous)
    IS NOT DISTINCT FROM
    (b.trade_day,b.open,b.high,b.low,b.close,b.volume,b.oi,b.iv,b.observed_strike,b.spot,
     b.volume_zero_ambiguous,b.oi_zero_ambiguous)
"""
JOB_FIELDS="""first_day date,end_exclusive date,snapshot_digest text,status text,
    attempts integer,reported_rows integer"""
JOB_COLS="""first_day,end_exclusive,snapshot_digest,status,attempts,reported_rows"""
JOB_INSERT=f"""
INSERT INTO gb_market.derivative_source_jobs(series_id,{JOB_COLS},batch_digest)
SELECT :series_id,{JOB_COLS},:batch FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b({JOB_FIELDS})
ON CONFLICT DO NOTHING
"""
JOB_VERIFY=f"""
SELECT count(*) FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b({JOB_FIELDS})
JOIN gb_market.derivative_source_jobs d USING(first_day,end_exclusive,snapshot_digest)
WHERE d.series_id=:series_id AND
    (d.status,d.attempts,d.reported_rows)=(b.status,b.attempts,b.reported_rows)
"""


def _insert_verify(c,insert,verify,rows,series_id,batch):
    for offset in range(0,len(rows),CHUNK):
        part=rows[offset:offset+CHUNK]
        params=dict(rows=canonical(part),series_id=series_id,batch=batch)
        q(c,insert,**params)
        if q(c,verify,**params).scalar_one()!=len(part):
            raise ValueError("conflicting derivative evidence; transaction rolled back")


def _verify_retained_future_contract(c,identity,entries):
    if not entries:return
    value=entries[0]["evidence"]
    # Serialized by the existing archive advisory lock. Do not let a rebuilt
    # SQLite archive overwrite an already retained provider contract mapping.
    rows=q(c,"""SELECT DISTINCT ON (s.series_id) s.series_id,
            b.source_scope->'future_contract_evidence' AS evidence,s.metadata
        FROM gb_market.derivative_series s JOIN gb_market.derivative_batches b USING(series_id)
        WHERE s.archive='dhan' AND s.segment=:seg
          AND ltrim(s.metadata->>'security_id','0')=:sid
          AND b.source_scope ? 'future_contract_evidence'
        ORDER BY s.series_id,jsonb_array_length(b.source_scope->'future_contract_evidence') DESC,
                 b.imported_at DESC,b.digest DESC LIMIT 65""",
        seg=value["exchange_segment"],sid=str(int(value["security_id"]))).mappings().all()
    if len(rows)>64:raise ValueError("future contract series bound exceeded")
    for row in rows:
        old=row["evidence"]
        scoped=dict(identity,metadata=row["metadata"])
        verify_future_contract_evidence(scoped,old,datetime.now(timezone.utc))
        if future_terms(old[0]["evidence"])!=future_terms(value):
            raise ValueError("conflicting retained future contract identity")
        if row["series_id"]==identity["series_id"] and entries[:len(old)]!=old:
            raise ValueError("future contract evidence history is not append-only")


def _verify_retained_option_contract(c,identity,entries):
    if not entries:return  # Older archives may have no provider-master evidence.
    value=entries[0]["evidence"]
    # Called under the same advisory lock as the receipt insert. Keep different
    # timeframes on the same provider identity without merging their bar data.
    rows=q(c,"""SELECT DISTINCT ON (s.series_id) s.series_id,s.source_key,s.metadata,
            b.source_scope->'option_contract_evidence' AS evidence
        FROM gb_market.derivative_series s JOIN gb_market.derivative_batches b USING(series_id)
        WHERE s.archive='dhan' AND s.identity_kind='provider_security'
          AND s.instrument_kind IN ('OPTIDX','OPTSTK') AND s.segment=:seg
          AND ltrim(s.metadata->>'security_id','0')=:sid
          AND b.source_scope ? 'option_contract_evidence'
        ORDER BY s.series_id,jsonb_array_length(b.source_scope->'option_contract_evidence') DESC,
                 b.imported_at DESC,b.digest DESC LIMIT 65""",
        seg=value["exchange_segment"],sid=str(int(value["security_id"]))).mappings().all()
    if len(rows)>64:raise ValueError("option contract series bound exceeded")
    now=datetime.now(timezone.utc)
    for row in rows:
        old=row["evidence"]
        metadata=row["metadata"]
        prior=dhan_identity(row["source_key"],metadata["endpoint"],canonical(metadata["spec"]))
        if prior["series_id"]!=row["series_id"] or prior["metadata"]!=metadata:
            raise ValueError("retained option series identity mismatch")
        verify_option_contract_evidence(prior,old,now)
        if option_terms(old[0]["evidence"])!=option_terms(value):
            raise ValueError("conflicting retained option contract identity")
        if row["series_id"]==identity["series_id"] and entries[:len(old)]!=old:
            raise ValueError("option contract evidence history is not append-only")


def apply_plan(pool,plan,expected):
    info=verify_plan(plan)
    if pool.service!="ingest" or expected!=info["sha256"]:
        raise ValueError("derivative import digest or role mismatch")
    identity=plan["identity"];sid=identity["series_id"]
    with pool.transaction() as c:
        q(c,"SELECT pg_advisory_xact_lock(:lock)",lock=LOCK)
        if q(c,"SELECT 1 FROM gb_market.derivative_batches WHERE digest=:d",d=expected).scalar():
            return dict(info,state="already_imported")
        _verify_retained_future_contract(c,identity,plan["scope"].get("future_contract_evidence"))
        _verify_retained_option_contract(c,identity,plan["scope"].get("option_contract_evidence"))
        payload=canonical([identity])
        q(c,SERIES_INSERT,rows=payload)
        if q(c,SERIES_VERIFY,rows=payload).scalar_one()!=1:
            raise ValueError("conflicting derivative series metadata")
        q(c,"""INSERT INTO gb_market.derivative_batches(digest,archive,series_id,first_day,last_day,
               observation_count,source_scope)
            VALUES(:d,:archive,:sid,CAST(:first AS date),CAST(:last AS date),:n,CAST(:scope AS jsonb))""",
            d=expected,archive=identity["archive"],sid=sid,first=info["first"],last=info["last"],
            n=info["observations"],scope=canonical(plan["scope"]))
        _insert_verify(c,BAR_INSERT,BAR_VERIFY,plan["observations"],sid,expected)
        _insert_verify(c,JOB_INSERT,JOB_VERIFY,plan["jobs"],sid,expected)
    return dict(info,state="imported")


def batch_receipt(pool,digest):
    """Read the original stored receipt, never the mutable SQLite archive."""
    from .reference_plans import hash_text
    hash_text(digest)
    if pool.service!="reader":raise ValueError("reader service required")
    with pool.transaction() as c:
        r=q(c,"""SELECT digest,archive,series_id,first_day,last_day,observation_count,
                  source_scope,imported_at FROM gb_market.derivative_batches WHERE digest=:d""",d=digest).mappings().one_or_none()
    if r is None:raise ValueError("unknown derivative batch")
    return dict(r,first_day=r["first_day"].isoformat(),last_day=r["last_day"].isoformat(),
                imported_at=r["imported_at"].isoformat(),live=False,coverage_verified=False)

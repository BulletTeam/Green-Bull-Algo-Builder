"""Append-only PostgreSQL reference import and exact replay receipts."""
from datetime import datetime,timezone
import json
import uuid
from sqlalchemy import text
from .reference_plans import report,digest,canonical,hash_text,session_row,action_row,universe_row,SEGMENTS
from .pg_market import instrument,iso_day


def q(c,sql,**params):
    return c.execute(text(sql),params)


def _verify_plan(plan):
    info=report(plan)
    kind=plan["kind"]
    rows=plan["observations"]
    if plan["version"]!=1 or not rows:
        raise ValueError("empty or unsupported reference import")
    if kind=="calendar":
        official=plan['source']=='official_exchange_circular'
        if not official and plan['source']!='reviewed_sqlite_sessions':raise ValueError('unexpected calendar source')
        first,last=plan["scope"]["first"],plan["scope"]["last"]
        from .reference_plans import scope_days
        scope_days(first,last)
        keys=set()
        for row in rows:
            key=(row["segment"],row["trade_day"])
            if key in keys or not first<=key[1]<=last:raise ValueError("duplicate or outside calendar scope")
            keys.add(key)
            spans=[(f"{a//60:02d}:{a%60:02d}",f"{b//60:02d}:{b%60:02d}",row["source_url"]) for a,b in row["spans"]]
            base=session_row(*key,row['status'],row['source_url'],spans)
            if official:
                from .reference_plans import calendar_source_review
                base['source_review']=calendar_source_review(key[1],row.get('source_review'))
            if base!=row:raise ValueError('invalid calendar row')
    elif kind=="actions":
        if plan["source"]!="reviewed_sqlite_actions":raise ValueError("unexpected action source")
        keys=set()
        for row in rows:
            key=(row["report_digest"],row["event_digest"])
            if key in keys:raise ValueError("duplicate action receipt")
            keys.add(key)
            args=[row[x] for x in ("report_digest","event_digest","source_url","observed_at","symbol","series","ex_day","record_day","purpose")]
            if action_row(*args,json.dumps(row["categories"]),row["raw_payload"])!=row:
                raise ValueError("invalid action row")
    elif kind=="universe":
        if plan["source"]!="stored_sqlite_nse_catalog":raise ValueError("unexpected universe source")
        identities={}
        for ins in plan["instruments"]:
            if instrument(ins["isin"],ins["symbol"])!=ins or ins["instrument_id"] in identities:
                raise ValueError("invalid universe identity")
            identities[ins["instrument_id"]]=ins
        keys=set()
        for row in rows:
            ins=identities.get(row["instrument_id"])
            key=(row["instrument_id"],row["observed_day"])
            if ins is None or key in keys:raise ValueError("missing or duplicate universe identity")
            keys.add(key)
            if type(row["active"]) is not bool or universe_row(ins["isin"],row["symbol"],row["name"],
                    row["series"],row["listed_on"],int(row["active"]),row["observed_day"])!=row:
                raise ValueError("invalid universe evidence")
        if set(identities)!={r["instrument_id"] for r in rows}:raise ValueError("unused universe identity")
    else:raise ValueError("invalid reference kind")
    return info


# Each SQL pair inserts immutable rows then compares every typed value on the
# natural key. The readback is necessary even when the INSERT did nothing.
CALENDAR_INSERT="""
INSERT INTO gb_market.reviewed_session_days(segment,trade_day,status,source_url,spans,evidence_digest,batch_digest)
SELECT b.segment,b.trade_day,b.status,b.source_url,b.spans,b.evidence_digest,:digest
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
    segment text,trade_day date,status text,source_url text,spans jsonb,evidence_digest text)
ON CONFLICT DO NOTHING
"""
CALENDAR_VERIFY="""
SELECT count(*) FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
    segment text,trade_day date,status text,source_url text,spans jsonb,evidence_digest text)
JOIN gb_market.reviewed_session_days d USING(segment,trade_day)
WHERE (d.status,d.source_url,d.spans,d.evidence_digest)=(b.status,b.source_url,b.spans,b.evidence_digest)
"""
ACTION_INSERT="""
INSERT INTO gb_market.action_report_observations(report_digest,event_digest,source_url,observed_at,
    symbol,series,ex_day,record_day,purpose,categories,raw_payload,batch_digest)
SELECT b.report_digest,b.event_digest,b.source_url,b.observed_at,b.symbol,b.series,b.ex_day,b.record_day,
    b.purpose,b.categories,b.raw_payload,:digest
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
    report_digest text,event_digest text,source_url text,observed_at timestamptz,symbol text,series text,
    ex_day date,record_day date,purpose text,categories jsonb,raw_payload text)
ON CONFLICT DO NOTHING
"""
ACTION_VERIFY="""
SELECT count(*) FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
    report_digest text,event_digest text,source_url text,observed_at timestamptz,symbol text,series text,
    ex_day date,record_day date,purpose text,categories jsonb,raw_payload text)
JOIN gb_market.action_report_observations d USING(report_digest,event_digest)
WHERE (d.source_url,d.observed_at,d.symbol,d.series,d.purpose,d.categories,d.raw_payload)=
      (b.source_url,b.observed_at,b.symbol,b.series,b.purpose,b.categories,b.raw_payload)
AND d.ex_day IS NOT DISTINCT FROM b.ex_day AND d.record_day IS NOT DISTINCT FROM b.record_day
"""
UNIVERSE_INSERT="""
INSERT INTO gb_market.universe_observations(instrument_id,observed_day,symbol,series,name,listed_on,active,evidence_digest,batch_digest)
SELECT b.instrument_id,b.observed_day,b.symbol,b.series,b.name,b.listed_on,b.active,b.evidence_digest,:digest
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
    instrument_id uuid,observed_day date,symbol text,series text,name text,listed_on date,active boolean,evidence_digest text)
ON CONFLICT DO NOTHING
"""
UNIVERSE_VERIFY="""
SELECT count(*) FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
    instrument_id uuid,observed_day date,symbol text,series text,name text,listed_on date,active boolean,evidence_digest text)
JOIN gb_market.universe_observations d USING(instrument_id,observed_day)
WHERE (d.symbol,d.series,d.active,d.evidence_digest)=(b.symbol,b.series,b.active,b.evidence_digest)
AND d.name IS NOT DISTINCT FROM b.name AND d.listed_on IS NOT DISTINCT FROM b.listed_on
"""
STATEMENTS={
    "calendar":(CALENDAR_INSERT,CALENDAR_VERIFY),
    "actions":(ACTION_INSERT,ACTION_VERIFY),
    "universe":(UNIVERSE_INSERT,UNIVERSE_VERIFY)
}


def _universe_instruments(c,rows):
    # The stable catalog identity is exchange + ISIN. Symbol changes are
    # preserved in the reference history, never used to rewrite old identities.
    for offset in range(0,len(rows),250):
        batch=rows[offset:offset+250]
        raw=canonical(batch)
        q(c,"""INSERT INTO gb_market.instruments(instrument_id,exchange,canonical_key,symbol,isin)
            SELECT instrument_id,exchange,canonical_key,symbol,isin
            FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
              instrument_id uuid,exchange text,canonical_key text,symbol text,isin text)
            ON CONFLICT DO NOTHING""",rows=raw)
        matched=q(c,"""SELECT count(*) FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
              instrument_id uuid,exchange text,canonical_key text,symbol text,isin text)
            JOIN gb_market.instruments d USING(instrument_id)
            WHERE (d.exchange,d.canonical_key,d.isin)=(b.exchange,b.canonical_key,b.isin)""",rows=raw).scalar_one()
        if matched!=len(batch):raise ValueError("stable instrument identity conflict")


def _write_calendar_sources(c,rows,batch_digest):
    """Append metadata only when the exact canonical date, URL and digest match."""
    data=[dict(segment=r['segment'],trade_day=r['trade_day'],source_url=r['source_url'],
               evidence_digest=r['evidence_digest'],**r['source_review']) for r in rows]
    source="""FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
        segment text,trade_day date,source_url text,evidence_digest text,
        fetched_at timestamptz,valid_from date,valid_through date)
        JOIN gb_market.reviewed_session_days d USING(segment,trade_day)
        WHERE (d.source_url,d.evidence_digest)=(b.source_url,b.evidence_digest)"""
    params=dict(rows=canonical(data),digest=batch_digest)
    q(c,"""INSERT INTO gb_market.reviewed_session_sources(segment,trade_day,source_url,evidence_digest,
        fetched_at,valid_from,valid_through,batch_digest)
        SELECT b.segment,b.trade_day,b.source_url,b.evidence_digest,b.fetched_at,b.valid_from,b.valid_through,:digest """
        +source+" ON CONFLICT DO NOTHING",**params)
    matched=q(c,"SELECT count(*) "+source+""" AND EXISTS(SELECT 1 FROM gb_market.reviewed_session_sources s
        WHERE (s.segment,s.trade_day,s.source_url,s.evidence_digest,s.fetched_at,s.valid_from,s.valid_through)=
              (b.segment,b.trade_day,b.source_url,b.evidence_digest,b.fetched_at,b.valid_from,b.valid_through))""",**params).scalar_one()
    if matched!=len(data):raise ValueError('calendar source evidence conflict')


def apply_reference(pool,plan,expected,*,check=lambda:None):
    info=_verify_plan(plan)
    if pool.service!="ingest" or expected!=info["sha256"]:
        raise ValueError("reference import scope or digest mismatch")
    kind=plan["kind"]
    insert,verify=STATEMENTS[kind]
    check()
    with pool.transaction() as c:
        q(c,"SELECT pg_advisory_xact_lock(573418684)")
        if q(c,"SELECT 1 FROM gb_market.reference_batches WHERE digest=:d",d=expected).scalar():
            return dict(info,state="already_imported")
        q(c,"""INSERT INTO gb_market.reference_batches(digest,kind,source,observation_count)
            VALUES(:d,:k,:s,:n)""",d=expected,k=kind,s=plan["source"],n=info["observations"])
        if kind=="universe":_universe_instruments(c,plan["instruments"])
        for offset in range(0,len(plan['observations']),250):
            check()
            rows=plan['observations'][offset:offset+250]
            payload=canonical(rows)
            q(c,insert,rows=payload,digest=expected)
            matched=q(c,verify,rows=payload).scalar_one()
            if matched!=len(rows):raise ValueError("reference conflict; entire import rolled back")
            if kind=='calendar' and plan['source']=='official_exchange_circular':
                _write_calendar_sources(c,rows,expected)
    return dict(info,state="imported")


def write_receipt(pool,receipt):
    if pool.service!="ingest":raise ValueError("ingest service required")
    params=dict(receipt)
    params["run_id"]=uuid.UUID(str(params["run_id"]))
    params["scope"]=canonical(params["scope"])
    for field in ("started_at","finished_at"):
        params[field]=datetime.fromisoformat(params[field])
    with pool.transaction() as c:
        q(c,"""INSERT INTO gb_market.sync_run_receipts(run_id,sequence,dataset,scope,state,observations,
              source_digest,error_code,started_at,finished_at)
            VALUES(:run_id,:sequence,:dataset,CAST(:scope AS jsonb),:state,:observations,
              :source_digest,:error_code,:started_at,:finished_at)
            ON CONFLICT DO NOTHING""",**params)
        count=q(c,"""SELECT count(*) FROM gb_market.sync_run_receipts
            WHERE run_id=:run_id AND sequence=:sequence
            AND dataset=:dataset AND scope=CAST(:scope AS jsonb) AND state=:state
            AND observations=:observations
            AND source_digest IS NOT DISTINCT FROM :source_digest
            AND error_code IS NOT DISTINCT FROM :error_code
            AND started_at=:started_at AND finished_at=:finished_at""",**params).scalar_one()
        if count!=1:raise ValueError("sync receipt conflict")

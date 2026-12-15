"""Append-only PostgreSQL reference import and exact replay receipts."""
from datetime import datetime,timezone
import json
import uuid
from sqlalchemy import text
from .reference_plans import (report,digest,canonical,hash_text,session_row,action_row,action_cursor,universe_row,
    universe_diff,observation_stamp,MAX_ROWS,IST,SEGMENTS)
from .pg_market import instrument,iso_day
from .nse_archive_calendar import SOURCE as NSE_ARCHIVE_SOURCE, verify_archive_review


def q(c,sql,**params):
    return c.execute(text(sql),params)


SNAPSHOT_SOURCE="nse_equity_snapshot"
SNAPSHOT_URL="https://archives.nseindia.com/content/equities/EQUITY_L.csv"
METADATA_FIELDS=("series","paid_up_value","market_lot","face_value","listed_on")


def universe_snapshot_plan(rows,observed_at,source_digest):
    """Prepare a complete, validated EQUITY_L snapshot, not a history page.

    Caller supplies the SHA256 of the downloaded bytes and the actual fetch
    timestamp. All rows must be present/active; absent identities are derived
    only inside the serialized PostgreSQL transaction.
    """
    observed_at=observation_stamp(observed_at)
    day=datetime.fromisoformat(observed_at).astimezone(IST).date().isoformat()
    hash_text(source_digest)
    if not 100<=len(rows)<=MAX_ROWS:raise ValueError("suspicious NSE snapshot size")
    identities={};observations=[]
    for row in rows:
        ins=instrument(row["isin"],row["symbol"])
        key=ins["instrument_id"]
        if key in identities or row["series"] not in ("EQ","BE","BZ"):
            raise ValueError("duplicate or unsupported NSE snapshot identity")
        identities[key]=ins
        observations.append(universe_row(row["isin"],row["symbol"],row.get("name"),row["series"],
            row.get("listed_on"),1,day,**{k:row.get(k) for k in METADATA_FIELDS[1:4]}))
    return dict(version=1,kind="universe",source=SNAPSHOT_SOURCE,
        scope=dict(observed_at=observed_at,snapshot_day=day,raw_digest=source_digest,source_url=SNAPSHOT_URL),
        instruments=[identities[k] for k in sorted(identities)],
        observations=sorted(observations,key=lambda r:r["instrument_id"]))


def _snapshot_scope(plan):
    scope=plan["scope"]
    if set(scope)!={"observed_at","snapshot_day","raw_digest","source_url"} or scope["source_url"]!=SNAPSHOT_URL:
        raise ValueError("invalid complete snapshot scope")
    stamp=observation_stamp(scope["observed_at"])
    day=datetime.fromisoformat(stamp).astimezone(IST).date().isoformat()
    if stamp!=scope["observed_at"] or day!=scope["snapshot_day"]:
        raise ValueError("snapshot date/timestamp mismatch")
    hash_text(scope["raw_digest"])
    rows=plan["observations"]
    if not 100<=len(rows)<=MAX_ROWS or any(r["observed_day"]!=day or r["active"] is not True or
                                         r["series"] not in ("EQ","BE","BZ") for r in rows):
        raise ValueError("incomplete or invalid NSE snapshot")
    return scope


def _verify_plan(plan):
    info=report(plan)
    kind=plan["kind"]
    rows=plan["observations"]
    if type(plan["version"]) is not int or plan["version"]!=1 or not rows:
        raise ValueError("empty or unsupported reference import")
    if kind=="calendar":
        archived=plan['source']==NSE_ARCHIVE_SOURCE
        official=archived or plan['source']=='official_exchange_circular'
        if not official and plan['source']!='reviewed_sqlite_sessions':raise ValueError('unexpected calendar source')
        scope=plan['scope']
        first,last=scope['first'],scope['last']
        from .reference_plans import scope_days
        if 'current_session' in scope:
            if (set(scope)!={'first','last','current_session'} or scope['current_session'] is not True
                    or plan['source']!='official_exchange_circular' or first!=last
                    or first!=datetime.now(IST).date().isoformat() or len(rows)!=1
                    or rows[0].get('segment')!='NSE_EQ'):
                raise ValueError('invalid current NSE_EQ session scope')
        else:
            scope_days(first,last)
        keys=set()
        for row in rows:
            key=(row["segment"],row["trade_day"])
            if key in keys or not first<=key[1]<=last:raise ValueError("duplicate or outside calendar scope")
            keys.add(key)
            if not isinstance(row["spans"],list) or any(
                    not isinstance(span,list) or len(span)!=2 or any(type(v) is not int or not 0<=v<1440 for v in span)
                    for span in row["spans"]):
                raise ValueError("invalid calendar row spans")
            spans=[(f"{a//60:02d}:{a%60:02d}",f"{b//60:02d}:{b%60:02d}",row["source_url"]) for a,b in row["spans"]]
            base=session_row(*key,row['status'],row['source_url'],spans)
            if official:
                from .reference_plans import calendar_source_review
                base['source_review']=calendar_source_review(key[1],row.get('source_review'))
            if archived:
                base['archive_review']=verify_archive_review(row)
            if canonical(base)!=canonical(row):raise ValueError('invalid calendar row')
    elif kind=="actions":
        if plan["source"]!="reviewed_sqlite_actions":raise ValueError("unexpected action source")
        scope=plan["scope"]
        if not isinstance(scope,dict) or set(scope)!={"after","limit"} or "next" not in plan:
            raise ValueError("invalid action page scope")
        limit=scope["limit"]
        if type(limit) is not int or not isinstance(rows,list) or not 1<=len(rows)<=limit<=1000:
            raise ValueError("invalid action page size")
        previous=action_cursor(scope["after"])
        reports={}
        for row in rows:
            key=(hash_text(row["report_digest"]),hash_text(row["event_digest"]))
            if key<=previous:raise ValueError("action page order or cursor mismatch")
            previous=key
            args=[row[x] for x in ("report_digest","event_digest","source_url","observed_at","symbol","series","ex_day","record_day","purpose")]
            if action_row(*args,json.dumps(row["categories"]),row["raw_payload"])!=row:
                raise ValueError("invalid action row")
            acquisition=(row["source_url"],row["observed_at"])
            if reports.setdefault(key[0],acquisition)!=acquisition:
                raise ValueError("conflicting action report acquisition")
        if plan["next"] is not None and (len(rows)!=limit or action_cursor(plan["next"])!=previous):
            raise ValueError("action cursor does not match last receipt")
    elif kind=="universe":
        snapshot=plan["source"]==SNAPSHOT_SOURCE
        if not snapshot and plan["source"]!="stored_sqlite_nse_catalog":raise ValueError("unexpected universe source")
        if snapshot:_snapshot_scope(plan)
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
            metadata={k:row.get(k) for k in METADATA_FIELDS[1:4]}
            if not snapshot and any(v is not None for v in metadata.values()):
                raise ValueError("exchange metadata requires a complete timestamped snapshot")
            if type(row["active"]) is not bool or universe_row(ins["isin"],row["symbol"],row["name"],
                    row["series"],row["listed_on"],int(row["active"]),row["observed_day"],**metadata)!=dict(row,**metadata):
                raise ValueError("invalid universe evidence")
            if snapshot and ins["symbol"]!=row["symbol"]:raise ValueError("snapshot symbol mismatch")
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
JOIN gb_market.reference_batches rb ON rb.digest=d.batch_digest
WHERE (d.symbol,d.series,d.active)=(b.symbol,b.series,b.active)
AND ((d.evidence_digest=b.evidence_digest AND d.name IS NOT DISTINCT FROM b.name AND d.listed_on IS NOT DISTINCT FROM b.listed_on)
    OR (:snapshot AND rb.source='stored_sqlite_nse_catalog' AND (d.name IS NULL OR d.name=b.name)
        AND (d.listed_on IS NULL OR d.listed_on=b.listed_on))
    OR (NOT :snapshot AND rb.source='nse_equity_snapshot' AND (b.name IS NULL OR d.name=b.name)
        AND (b.listed_on IS NULL OR d.listed_on=b.listed_on)))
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


def _latest_snapshot(c):
    return q(c,"""SELECT source_digest,scope FROM gb_market.sync_run_receipts
        WHERE dataset='universe' AND scope->>'kind'='nse_universe_snapshot' AND state='imported'
        ORDER BY scope->>'snapshot_day' DESC LIMIT 1""").mappings().first()


def _write_universe_rows(c,rows,batch_digest,*,snapshot,check):
    for offset in range(0,len(rows),250):
        check();batch=rows[offset:offset+250];payload=canonical(batch)
        q(c,UNIVERSE_INSERT,rows=payload,digest=batch_digest)
        if q(c,UNIVERSE_VERIFY,rows=payload,snapshot=snapshot).scalar_one()!=len(batch):
            raise ValueError("universe evidence conflict; entire import rolled back")


def _persist_universe_snapshot(c,plan,batch_digest,previous,check):
    """Append snapshot evidence and close intervals once, under the import lock."""
    from .pg_market import _instrument_catalog
    scope=plan["scope"];day=scope["snapshot_day"];current=plan["observations"];source_digest=scope["raw_digest"]
    before=_instrument_catalog(c,iso_day(previous["scope"]["snapshot_day"]),True) if previous else []
    old={r["instrument_id"]:r for r in before};new={r["instrument_id"]:r for r in current}
    events=universe_diff(before,current)
    kinds={k:set() for k in ("listed","relisted","symbol_changed","delisted","metadata_changed")}
    for e in events:kinds[e["type"]].add(e["instrument_id"])
    opening=kinds["listed"]|kinds["relisted"]
    closing=kinds["delisted"]
    renames=kinds["symbol_changed"]-opening
    # An absent row is a membership inference at this complete snapshot, not
    # a fresh provider observation of the last-known exchange metadata.
    absent=[]
    for key in sorted(closing):
        r=old[key]
        absent.append(universe_row(r["isin"],r["symbol"],r["name"],r["series"],r["listed_on"],0,day))
    _write_universe_rows(c,current+absent,batch_digest,snapshot=True,check=check)
    def apply_ids(keys,sql):
        for offset in range(0,len(keys),250):
            check();batch=sorted(keys)[offset:offset+250]
            result=q(c,sql,ids=[uuid.UUID(k) for k in batch],day=day,digest=source_digest)
            if result.rowcount!=len(batch):raise ValueError("universe interval state conflict")
    apply_ids(closing|renames,"""UPDATE gb_market.instrument_symbol_history SET valid_to=CAST(:day AS date)
        WHERE instrument_id=ANY(:ids) AND valid_to IS NULL""")
    apply_ids(closing,"""UPDATE gb_market.instrument_listing_intervals SET absent_from=CAST(:day AS date),evidence_digest_to=:digest
        WHERE instrument_id=ANY(:ids) AND absent_from IS NULL""")
    apply_ids(opening,"""INSERT INTO gb_market.instrument_listing_intervals(instrument_id,listed_from,evidence_digest_from)
        SELECT id,CAST(:day AS date),:digest FROM unnest(CAST(:ids AS uuid[])) AS x(id)""")
    symbol_rows=[dict(instrument_id=k,symbol=new[k]["symbol"]) for k in sorted(opening|renames)]
    metadata_rows=[{k:r[k] for k in ("instrument_id",*METADATA_FIELDS)} for r in current
                   if r["instrument_id"] not in old or any(r.get(k)!=old[r["instrument_id"]].get(k) for k in METADATA_FIELDS)]
    for rows,sql in ((symbol_rows,"""INSERT INTO gb_market.instrument_symbol_history(instrument_id,symbol,valid_from,source_digest)
            SELECT b.instrument_id,b.symbol,CAST(:day AS date),:digest FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(instrument_id uuid,symbol text)"""),
        (metadata_rows,"""INSERT INTO gb_market.instrument_exchange_metadata(instrument_id,observed_at,series,paid_up_value,market_lot,face_value,listing_date,source_digest)
            SELECT b.instrument_id,CAST(:stamp AS timestamptz),b.series,b.paid_up_value,b.market_lot,b.face_value,b.listed_on,:digest
            FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(instrument_id uuid,series text,paid_up_value numeric,market_lot integer,face_value numeric,listed_on date)""")):
        for offset in range(0,len(rows),250):
            check();batch=rows[offset:offset+250]
            if q(c,sql,rows=canonical(batch),day=day,digest=source_digest,stamp=scope["observed_at"]).rowcount!=len(batch):
                raise ValueError("universe history write conflict")
    # Both the previous accepted complete snapshot and this snapshot are
    # retained as immutable evidence. Raw download digest is not an API price.
    receipt=dict(scope,kind="nse_universe_snapshot",previous_snapshot_digest=previous["source_digest"] if previous else None,
                 previous_raw_digest=previous["scope"]["raw_digest"] if previous else None,
                 rows_digest=digest(current),events={k:len(v) for k,v in kinds.items()},active_count=len(current))
    check()
    q(c,"""INSERT INTO gb_market.sync_run_receipts(run_id,sequence,dataset,scope,state,observations,source_digest,started_at,finished_at)
        VALUES(:run,0,'universe',CAST(:scope AS jsonb),'imported',:n,:digest,CAST(:stamp AS timestamptz),now())""",
        run=uuid.uuid5(uuid.NAMESPACE_URL,"nse-universe:"+batch_digest),scope=canonical(receipt),n=len(current),digest=batch_digest,stamp=scope["observed_at"])
    return events,receipt["events"]


def _preserve_reviewed_hours(c, plan):
    """Do not overwrite a matching, independently reviewed session.

    A daily report can corroborate an existing circular without taking over
    its immutable provenance. A conflicting status or window is still fatal.
    """
    from .market_inspector import calendar_rows
    from ..market_data.chart_sessions import reviewed_calendar_day

    scope = plan["scope"]
    current = calendar_rows(c, scope["first"], scope["last"])
    pending = []
    for row in plan["observations"]:
        seg, day = row["segment"], row["trade_day"]
        old = current.get((seg, day))
        if old is None or old["evidence_digest"] == row["evidence_digest"]:
            pending.append(row)
            continue
        reviewed = reviewed_calendar_day(current, seg, day)
        if (reviewed["source_review"] is None or reviewed["status"] != row["status"]
                or reviewed["spans"] != row["spans"]):
            raise ValueError("reference conflict; entire import rolled back")
    return pending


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
            return dict(info,state="already_imported",**({"events":[],"event_counts":{}} if kind=="universe" else {}))
        snapshot=kind=="universe" and plan["source"]==SNAPSHOT_SOURCE
        previous=_latest_snapshot(c) if snapshot else None
        if previous:
            prior=previous["scope"];scope=plan["scope"]
            if scope["snapshot_day"]<=prior["snapshot_day"]:
                if (scope["snapshot_day"]==prior["snapshot_day"] and scope["raw_digest"]==prior["raw_digest"]
                        and digest(plan["observations"])==prior["rows_digest"]):
                    return dict(info,state="already_imported",accepted_snapshot_digest=previous["source_digest"],events=[],event_counts={})
                raise ValueError("out-of-order or conflicting same-day NSE snapshot")
            if info["observations"]*5<prior["active_count"]*4:
                raise ValueError("suspicious NSE snapshot shrinkage")
        q(c,"""INSERT INTO gb_market.reference_batches(digest,kind,source,observation_count)
            VALUES(:d,:k,:s,:n)""",d=expected,k=kind,s=plan["source"],n=info["observations"])
        if kind=="universe":
            _universe_instruments(c,plan["instruments"])
            if snapshot:
                events,counts=_persist_universe_snapshot(c,plan,expected,previous,check)
                return dict(info,state="imported",events=events,event_counts=counts)
            _write_universe_rows(c,plan["observations"],expected,snapshot=False,check=check)
            return dict(info,state="imported")
        observations = plan["observations"]
        archive_calendar = kind == "calendar" and plan["source"] == NSE_ARCHIVE_SOURCE
        if archive_calendar:
            observations = _preserve_reviewed_hours(c, plan)
        for offset in range(0,len(observations),250):
            check()
            rows=observations[offset:offset+250]
            payload=canonical(rows)
            if kind=="actions" and q(c,"""SELECT EXISTS (
                SELECT 1 FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
                    report_digest text,source_url text,observed_at timestamptz)
                JOIN gb_market.action_report_observations o USING(report_digest)
                WHERE (o.source_url,o.observed_at) IS DISTINCT FROM (b.source_url,b.observed_at)
            )""",rows=payload).scalar_one():
                raise ValueError("stored action report acquisition conflict; entire import rolled back")
            q(c,insert,rows=payload,digest=expected)
            matched=q(c,verify,rows=payload).scalar_one()
            if matched!=len(rows):raise ValueError("reference conflict; entire import rolled back")
            if kind=='calendar' and plan['source'] in ('official_exchange_circular', NSE_ARCHIVE_SOURCE):
                _write_calendar_sources(c,rows,expected)
    return dict(info,state="imported",**(
        {"preserved_reviewed": len(plan["observations"]) - len(observations)} if archive_calendar else {}))


def publish_universe_snapshot(pool,rows,observed_at,source_digest):
    """Existing NSE acquisition entry point; one canonical persistence path."""
    normalized=[dict(isin=isin,symbol=symbol,name=name,series=series,listed_on=listed,**metadata)
                for isin,symbol,name,series,listed,metadata in rows]
    plan=universe_snapshot_plan(normalized,observed_at,source_digest)
    return apply_reference(pool,plan,report(plan)["sha256"])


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

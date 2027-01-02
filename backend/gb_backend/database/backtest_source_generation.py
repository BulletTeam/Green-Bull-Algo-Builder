"""Cheap, database-enforced freshness witness for the central retained archive.

This is not proof of coverage, model correctness, source authenticity or live
admission. Capture only in the same repeatable-read transaction as the raw
historical proof. Retain the witness with that exact authoritative receipt.
No provider calls, archive scan, writes, private archive or route changes.
"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json

from sqlalchemy import text

VERSION = "market_014"
LOCK = 573418684
from ..strategy.backtest_long_input_policy import MAX_LONG_BACKTEST_CALENDAR_DAYS
MAX_SCOPE_DAYS = MAX_LONG_BACKTEST_CALENDAR_DAYS
INSTRUMENTS = {"N50":"NSE_EQ", "BN":"NSE_EQ", "FIN":"NSE_EQ", "SEN":"BSE_EQ"}
DATA = ("index_minute_bars", "derivative_series", "derivative_observations",
        "reviewed_session_days", "reviewed_session_sources")
RECEIPTS = ("import_batches", "derivative_batches", "reference_batches")
TABLES = DATA + RECEIPTS
GENERATION_TABLE = "backtest_source_generations"


def _q(c, sql, **params):
    return c.execute(text(sql), params)


def _digest(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
                    separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()


def _scope(instrument, first, last):
    if type(instrument) is not str or instrument not in INSTRUMENTS:
        raise ValueError("central Backtest source instrument required")
    if type(first) is not str or type(last) is not str:
        raise ValueError("canonical central Backtest source dates required")
    a,b=date.fromisoformat(first),date.fromisoformat(last)
    if (a.isoformat()!=first or b.isoformat()!=last or
            not date(1990,1,1)<=a<=b or (b-a).days+1>MAX_SCOPE_DAYS):
        raise ValueError("invalid central Backtest source window")
    return a,b


def _check_contract(c):
    # Lock topology with ACCESS SHARE, compatible with normal append DML.
    # Runtime reader lacks any DDL privilege. Detect unsupported partition
    # topology or missing/not-always triggers before trusting generations.
    _q(c,"LOCK TABLE "+",".join("gb_market."+name for name in (*TABLES,GENERATION_TABLE))+" IN ACCESS SHARE MODE NOWAIT")
    if _q(c,"""SELECT
      has_table_privilege('gb_market_ingest','gb_market.backtest_source_generations',
                          'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
      OR has_table_privilege('gb_market_reader','gb_market.backtest_source_generations',
                             'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')""").scalar_one():
        raise ValueError("Backtest source generation write privilege unavailable")
    rows=_q(c,"""SELECT c.relname,c.relkind,c.relpersistence,c.relispartition,
        NOT EXISTS(SELECT 1 FROM pg_catalog.pg_inherits i
                   WHERE i.inhrelid=c.oid OR i.inhparent=c.oid) AS ordinary,
        t.tgname,t.tgenabled,t.tgtype,t.tgoldtable,t.tgnewtable,p.proname,pn.nspname AS function_schema
      FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
      LEFT JOIN pg_catalog.pg_trigger t ON t.tgrelid=c.oid AND NOT t.tgisinternal
        AND left(t.tgname,13)='gb_bt_source_'
      LEFT JOIN pg_catalog.pg_proc p ON p.oid=t.tgfoid
      LEFT JOIN pg_catalog.pg_namespace pn ON pn.oid=p.pronamespace
      WHERE n.nspname='gb_market' AND c.relname=ANY(CAST(:tables AS text[]))""",tables=[*TABLES,GENERATION_TABLE]).mappings().all()
    expected={}
    for table in TABLES:
        # pg_trigger.tgtype event masks (AFTER statement = event bit only).
        expected[(table,"gb_bt_source_lock")]=(30,None,None,"backtest_source_write_lock")
        expected[(table,"gb_bt_source_truncate")]=(34,None,None,"backtest_source_no_truncate")
        events=(("ins",4,None,"bt_new"),("upd",16,"bt_old","bt_new"),("del",8,"bt_old",None))
        for suffix,bits,old,new in events:
            if table in DATA:
                function="backtest_source_bump_"+table
            elif suffix=="ins":
                continue
            else:
                function="backtest_source_receipt_"+suffix
            expected[(table,"gb_bt_source_"+suffix)]=(bits,old,new,function)
    actual={}
    generation_table_seen=False
    for row in rows:
        if (row["relkind"],row["relpersistence"],row["relispartition"],row["ordinary"])!=("r","p",False,True):
            raise ValueError("Backtest source generation topology unavailable")
        if row["relname"]==GENERATION_TABLE:
            if row["tgname"] is not None:
                raise ValueError("Backtest source generation topology unavailable")
            generation_table_seen=True
            continue
        if row["tgenabled"]!="A" or row["function_schema"]!="gb_market":
            raise ValueError("Backtest source generation topology unavailable")
        key=(row["relname"],row["tgname"])
        actual[key]=(row["tgtype"],row["tgoldtable"],row["tgnewtable"],row["proname"])
    if not generation_table_seen or actual!=expected:
        raise ValueError("Backtest source generation trigger contract unavailable")


def _iso(value):
    if isinstance(value,datetime):
        if value.tzinfo is None:
            raise ValueError("untrusted calendar source timestamp")
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value,date):
        return value.isoformat()
    return value


def _witness(c, instrument, first, last):
    a,b=_scope(instrument,first,last)
    last_completed=_q(c,"SELECT (pg_catalog.transaction_timestamp() AT TIME ZONE 'Asia/Kolkata')::date").scalar_one()
    if b>=last_completed:
        raise ValueError("central Backtest source window not completed")
    _check_contract(c)
    eq=INSTRUMENTS[instrument]
    segments=[eq,eq.replace("_EQ","_FNO")]
    # A future-dated retained source could become eligible between the
    # snapshot and the guarded commit without any table mutation. Refuse
    # it rather than silently treating now() as immutable.
    future=_q(c,"""SELECT EXISTS(SELECT 1 FROM gb_market.reviewed_session_sources
        WHERE segment=ANY(CAST(:segments AS text[])) AND trade_day BETWEEN :a AND :b
        AND fetched_at>pg_catalog.transaction_timestamp())""",segments=segments,a=a,b=b).scalar_one()
    if future:
        raise ValueError("future-dated calendar evidence has no stable freshness witness")
    # Include both spot source families: newly repaired primary data can
    # replace a legacy fallback even though the legacy bars didn't change.
    # Series selection has a global expiry horizon extending +45 days.
    # Observation changes use a conservative shared derivative day-key:
    # a writer cannot misclassify through stale joined series metadata.
    rows=_q(c,"""SELECT domain,scope,day,generation::text AS generation
      FROM gb_market.backtest_source_generations
      WHERE domain IN ('epoch','receipt_repair')
      OR (domain='spot' AND scope=ANY(CAST(:spot AS text[])) AND day BETWEEN :a AND :b)
      OR (domain='option_observation' AND scope='*' AND day BETWEEN :a AND :b)
      OR (domain='option_series' AND scope=:instrument AND day BETWEEN :a AND :expiry_last)
      OR (domain='calendar' AND scope=ANY(CAST(:segments AS text[])) AND day BETWEEN :a AND :b)
      ORDER BY domain,scope,day""",spot=[instrument+":legacy_gb_spot",instrument+":upstox_spot"],
      instrument=instrument,a=a,b=b,expiry_last=b+timedelta(days=45),segments=segments).mappings().all()
    if sum(r["domain"]=="epoch" and r["scope"]=="*" and r["day"]==date(1,1,1) for r in rows)!=1:
        raise ValueError("Backtest source generation epoch unavailable")
    generation=[dict(domain=r["domain"],scope=r["scope"],day=r["day"].isoformat(),generation=r["generation"]) for r in rows]
    # Actual calendar selection includes source retrieval metadata and its
    # batch digest, not only the reviewed hours/evidence digest. Absence of a
    # row/review remains explicit; this helper does not certify completeness.
    calendar=_q(c,"""SELECT d.segment,d.trade_day,d.status,d.source_url,d.spans,d.evidence_digest,
          d.batch_digest,s.fetched_at,s.valid_from,s.valid_through,s.batch_digest AS source_batch_digest
        FROM gb_market.reviewed_session_days d LEFT JOIN LATERAL (
          SELECT fetched_at,valid_from,valid_through,batch_digest FROM gb_market.reviewed_session_sources s
          WHERE (s.segment,s.trade_day,s.source_url,s.evidence_digest)=
                (d.segment,d.trade_day,d.source_url,d.evidence_digest)
            AND s.fetched_at<=pg_catalog.transaction_timestamp()
          ORDER BY fetched_at DESC LIMIT 1
        ) s ON true WHERE d.segment=ANY(CAST(:segments AS text[]))
          AND d.trade_day BETWEEN :a AND :b ORDER BY d.segment,d.trade_day""",
        segments=segments,a=a,b=b).mappings().all()
    # Explicit scope in each witness prevents absence of a generation row
    # being misinterpreted as evidence for a different instrument/window.
    keys=dict(authority=VERSION,instrument=instrument,first=first,last=last)
    return dict(keys,
        generation_sha256=_digest(dict(scope=keys,rows=generation)),
        calendar_sha256=_digest(dict(scope=keys,rows=[{k:_iso(v) for k,v in row.items()} for row in calendar])))


def capture(c, instrument, first, last):
    """Called in the same read-only repeatable snapshot as raw dataset hashing."""
    isolation,readonly=_q(c,"SELECT current_setting('transaction_isolation'),current_setting('transaction_read_only')").one()
    if isolation not in ("repeatable read","serializable") or readonly!="on":
        raise ValueError("central Backtest generation capture requires same read-only repeatable snapshot")
    return _witness(c,instrument,first,last)


def _validate_expected(expected):
    if type(expected) is not dict or set(expected)!={"authority","instrument","first","last","generation_sha256","calendar_sha256"} or expected["authority"]!=VERSION:
        raise ValueError("exact central Backtest generation witness required")
    _scope(expected["instrument"],expected["first"],expected["last"])
    for name in ("generation_sha256","calendar_sha256"):
        value=expected[name]
        if type(value) is not str or len(value)!=64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("invalid central Backtest generation digest")


@contextmanager
def publication_guard(pool, expected):
    """Fresh final witness and scoped lock through a short **core** publication.

    Start this context before the core transaction. It may not contain a
    renderer, provider query, archive scan, page encoding or model evaluation.
    Taking the market lock before reading, and holding it until successful
    core commit, closes the cross-database check-to-commit mutation race.
    """
    _validate_expected(expected)
    expected=dict(expected)
    if pool is None or pool.service!="reader":
        raise ValueError("central market reader required")
    with pool.transaction() as c:
        isolation,readonly=_q(c,"SELECT current_setting('transaction_isolation'),current_setting('transaction_read_only')").one()
        if isolation!="read committed" or readonly!="on":
            raise ValueError("central publication requires fresh read-only snapshot")
        if not _q(c,"SELECT pg_catalog.pg_try_advisory_xact_lock_shared(:lock)",lock=LOCK).scalar_one():
            raise ValueError("central Backtest source writer busy; publication not attempted")
        current=_witness(c,expected["instrument"],expected["first"],expected["last"])
        if current!=expected:
            raise ValueError("central Backtest source generation changed")
        yield current

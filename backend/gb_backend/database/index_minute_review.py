"""Explicit completed-day repair, operated using a maintenance transaction only."""
from datetime import date, datetime
from hashlib import sha256
from json import dumps
from sqlalchemy import text

from .pg_index_minutes import EPOCH, IST, UPSTOX_SOURCE
from .market_inspector import INDEX_SEGMENTS, calendar_rows
from ..market_data.chart_sessions import reviewed_calendar_day


def _hash(value):
    return sha256(dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()).hexdigest()


def _rows(conn, table, params):
    # Both identifiers are fixed locally, never accepted from the caller.
    sql = {
        "raw": "SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_bars",
        "canonical": "SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_canonical",
    }[table]
    rows = conn.execute(text(sql + """ WHERE instrument=:instrument AND source=:source
        AND minute>=:lo AND minute<:hi ORDER BY minute"""), params)
    return [[n, str(o), str(h), str(l), str(c), v] for n,o,h,l,c,v in rows]


def _plan(conn, instrument, day, today):
    if instrument not in INDEX_SEGMENTS or type(day) is not date or day>=today:
        raise ValueError("completed exact review scope required")
    day_str=day.isoformat()
    segment=INDEX_SEGMENTS[instrument]
    reviewed=reviewed_calendar_day(calendar_rows(conn,day_str,day_str),segment,day_str)
    if reviewed["status"]!="open" or reviewed["source_review"] is None:
        raise ValueError("fresh reviewed open session required")
    lo=(day-EPOCH).days*1440
    params=dict(instrument=instrument,source=UPSTOX_SOURCE,lo=lo,hi=lo+1440)
    rows=_rows(conn,"raw",params)
    expected={lo+m for a,b in reviewed["spans"] for m in range(a,b)}
    keys={r[0] for r in rows}
    if len(keys)!=len(rows) or not expected<=keys:
        raise ValueError("incomplete or duplicate reviewed grid")
    accepted=[r for r in rows if r[0] in expected]
    excluded=[r[0] for r in rows if r[0] not in expected]
    if not excluded:
        raise ValueError("no extra observations to review")
    plan=dict(version=1,instrument=instrument,source=UPSTOX_SOURCE,trade_day=day_str,
              calendar_digest=reviewed["evidence_digest"],source_review=reviewed["source_review"],
              raw_digest=_hash(rows),canonical_digest=_hash(accepted),exclusion_digest=_hash(excluded),
              raw_count=len(rows),canonical_count=len(accepted),excluded_count=len(excluded))
    return dict(plan,digest=_hash(plan)),params,excluded


def preview(conn, instrument, day, *, today=None):
    """Return aggregate-only scope and digest in a separate read transaction."""
    return _plan(conn,instrument,day,today or datetime.now(IST).date())[0]


def apply(conn, instrument, day, approved_digest, *, today=None):
    """Recheck and append one review within a caller-owned maintenance transaction."""
    if not conn.in_transaction():
        raise ValueError("explicit maintenance transaction required")
    # The nested transaction also rolls back all review rows if verification
    # fails even when the outer caller handles the exception.
    with conn.begin_nested():
        conn.execute(text("SELECT pg_advisory_xact_lock(573418684)"))
        plan,params,excluded=_plan(conn,instrument,day,today or datetime.now(IST).date())
        if approved_digest!=plan["digest"]:
            raise ValueError("review plan changed or approval mismatch")
        fields={**plan,"trade_day":day}
        prior=conn.execute(text("""SELECT digest FROM gb_market.index_minute_review_batches
            WHERE instrument=:instrument AND source=:source AND trade_day=:trade_day"""),fields).scalar_one_or_none()
        if prior is not None and prior!=approved_digest:
            raise ValueError("conflicting prior review")
        if prior is None:
            if _hash(_rows(conn,"canonical",params))!=plan["raw_digest"]:
                raise ValueError("unexpected existing disposition")
            conn.execute(text("""INSERT INTO gb_market.index_minute_review_batches
                (digest,instrument,source,trade_day,calendar_digest,raw_digest,canonical_digest,excluded_count)
                VALUES(:digest,:instrument,:source,:trade_day,:calendar_digest,:raw_digest,:canonical_digest,:excluded_count)"""),fields)
            conn.execute(text("""INSERT INTO gb_market.index_minute_review_exclusions
                (instrument,source,minute,trade_day,review_digest)
                SELECT :instrument,:source,minute,:trade_day,:digest FROM unnest(CAST(:excluded AS bigint[])) t(minute)"""),
                dict(fields,excluded=excluded))
        if _hash(_rows(conn,"canonical",params))!=plan["canonical_digest"] or _hash(_rows(conn,"raw",params))!=plan["raw_digest"]:
            raise ValueError("post-review evidence mismatch")
        return dict(plan,state="already_reviewed" if prior else "reviewed")

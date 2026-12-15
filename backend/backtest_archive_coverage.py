"""Report stored historical coverage with reader-role queries; never runs Backtest."""
import argparse
from datetime import timedelta
import json
from pathlib import Path
import sys

from sqlalchemy import text

from gb_backend.database.derivative_plans import completed_range, wall_bounds
from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
from gb_backend.database.pg_index_minutes import SOURCE, UPSTOX_SOURCE
from gb_backend.market_data.chart_sessions import reviewed_calendar_day

MAX_DAYS = 31
REGULAR = [[555, 930]]
SPOT_SOURCES = (UPSTOX_SOURCE, SOURCE)
SPOT_SQL = """
    SELECT instrument, source, DATE '1970-01-01' + CAST(minute / 1440 AS integer) AS day,
           count(DISTINCT minute) FILTER (WHERE minute % 1440 >= 555 AND minute % 1440 < 930)
               AS minutes,
           count(*) FILTER (WHERE minute % 1440 < 555 OR minute % 1440 >= 930) AS outside
      FROM gb_market.index_minute_canonical
     WHERE instrument = ANY(:instruments) AND source = ANY(:sources)
       AND minute >= :lo AND minute < :hi
     GROUP BY instrument, source, day
"""
OPTION_SQL = """
    WITH observations AS (
        SELECT s.underlying AS instrument, s.expiry, s.option_type, s.series_id,
               o.trade_day AS day, o.revision_epoch, o.close,
               o.ts, o.ts - CAST(EXTRACT(EPOCH FROM (
                   CAST(o.trade_day AS timestamp) AT TIME ZONE 'Asia/Kolkata'
               )) AS bigint) AS seconds
          FROM gb_market.derivative_series s
          JOIN gb_market.derivative_observations o USING (series_id)
         WHERE s.archive = 'upstox_option' AND s.identity_kind = 'expired_option'
           AND s.instrument_kind = 'OPTIDX' AND s.interval_minutes = 1
           AND s.underlying = ANY(:instruments)
           AND s.segment = CASE WHEN s.underlying = 'SEN' THEN 'BSE_FNO' ELSE 'NSE_FNO' END
           AND s.expiry BETWEEN :first AND :horizon
           AND (CAST(:expiry AS date) IS NULL OR s.expiry = CAST(:expiry AS date))
           AND o.trade_day BETWEEN :first AND :last
    ), classified AS (
        SELECT *, (
                   revision_epoch <> 0 OR ts % 60 <> 0 OR seconds < 0
                   OR seconds >= 86400 OR day > expiry OR close IS NULL
               ) AS invalid,
               seconds >= 33300 AND seconds < 55800 AS in_session
          FROM observations
    )
    SELECT instrument, day, option_type,
           count(*) FILTER (WHERE NOT invalid AND in_session) AS bars,
           count(DISTINCT series_id) FILTER (WHERE NOT invalid AND in_session) AS contracts,
           count(DISTINCT expiry) FILTER (WHERE NOT invalid AND in_session) AS expiries,
           count(*) FILTER (WHERE NOT invalid AND NOT in_session) AS outside,
           count(*) FILTER (WHERE invalid) AS rejected
      FROM classified
     GROUP BY instrument, day, option_type
"""
UPSTREAM = """Acquisition limits (not coverage proof):
  Upstox Plus is required for expiry discovery, expired contracts and candles
  (UDAPI1149). Get Expiries returns up to six months of historical expiry dates:
  https://upstox.com/developer/api-documentation/get-expiries/
  Candles require the exact expired contract key, not an active or rolling key:
  https://upstox.com/developer/api-documentation/get-expired-option-contracts/
  https://upstox.com/developer/api-documentation/get-expired-historical-candle-data/

  Current archive behavior (options.py, config.py, store.py, central_archive_sync.py):
  - Only provider-listed, already expired dates are acquired, newest first.
  - Local retention starts 2024-10-01; each expiry uses at most the prior 14
    calendar days (weekly) or 35 (monthly), and a daily spot-based ATM band
    extending five strikes either side. No spot for the date means no band.
  - A successful candle response can be empty or sparse. The legacy done flag
    does not prove complete sessions and may skip rechecking an expiry after
    the local spot window or band changes. Bounded central archive import
    republishes stored evidence; it cannot fill missing provider returns.
  - Dhan and exchange EOD imports do not supply missing Upstox minute bars.
  - CE/PE counts do not prove paired strikes or coverage of a saved strategy.
    Counts can change by strike, expiry and day. Aggregate counts alone cannot
    attribute a specific missing date to access, provider data or import lag.
"""


def report_scope(first, last, instruments, expiry=None, *, today=None):
    first, last = completed_range(first, last, today)
    if (last - first).days >= MAX_DAYS:
        raise ValueError("coverage scope exceeds 31 calendar days")
    if (not instruments or len(instruments) != len(set(instruments))
            or not set(instruments) <= INDEX_SEGMENTS.keys()):
        raise ValueError("invalid instrument scope")
    if expiry is not None:
        expiry, _ = completed_range(expiry, expiry, today)
        if not first <= expiry <= last + timedelta(days=45):
            raise ValueError("option expiry outside report horizon")
    return first, last, expiry


def calendar_state(calendar, segment, day):
    """Describe proven status independently of whether nominal Backtest supports it."""
    segments = (segment, segment.replace("_EQ", "_FNO"))
    try:
        rows = [reviewed_calendar_day(calendar, name, day) for name in segments]
    except (ValueError, KeyError, TypeError):
        return "stale", None
    states = tuple(row["status"] for row in rows)
    if "unknown" in states:
        return "unknown", None
    if any(row["source_review"] is None for row in rows):
        return "stale", None
    if states == ("closed", "closed"):
        return "closed", None
    if states != ("open", "open"):
        return "conflicting", None
    # The backtest reader may reject special/extended spans even when proved.
    if any(row["spans"] != REGULAR for row in rows):
        return "unsupported_session", None
    return "open", sum(end - start for start, end in REGULAR)


def read_coverage(pool, first, last, instruments, *, expiry=None, today=None):
    first, last, expiry = report_scope(first, last, instruments, expiry, today=today)
    if pool.service != "reader":
        raise ValueError("market reader required")
    lo, hi = wall_bounds(first, last)
    codes = sorted(instruments)
    with pool.transaction() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.exec_driver_sql("SET LOCAL statement_timeout='10s'")
        calendar = calendar_rows(conn, first.isoformat(), last.isoformat())
        spots = {(r["instrument"], r["day"], r["source"]): r for r in conn.execute(
            text(SPOT_SQL), dict(instruments=codes, sources=list(SPOT_SOURCES), lo=lo, hi=hi)
        ).mappings()}
        options = {(r["instrument"], r["day"], r["option_type"]): r for r in conn.execute(
            text(OPTION_SQL), dict(instruments=codes, first=first, last=last,
                                   horizon=last + timedelta(days=45), expiry=expiry)
        ).mappings()}
    data = []
    for code in codes:
        report = dict(instrument=code, reviewed_open_days=0, reviewed_closed_days=0,
                      complete_spot_sources=[], spot_source_state="no_reviewed_regular_days",
                      missing_days=[], days=[])
        complete = set(SPOT_SOURCES)
        for offset in range((last - first).days + 1):
            day = first + timedelta(days=offset)
            label = day.isoformat()
            state, expected = calendar_state(calendar, INDEX_SEGMENTS[code], label)
            report["reviewed_open_days"] += state in ("open", "unsupported_session")
            report["reviewed_closed_days"] += state == "closed"
            spots_day = {
                src: {key: int(spots.get((code, day, src), {}).get(key, 0))
                      for key in ("minutes", "outside")}
                for src in SPOT_SOURCES
            }
            options_day = {
                side: {key: int(options.get((code, day, side), {}).get(key, 0))
                       for key in ("bars", "contracts", "expiries", "outside", "rejected")}
                for side in ("CE", "PE")
            }
            gaps = []
            if state not in ("open", "closed"):
                gaps.append("calendar_" + state)
            if state == "open":
                qualified = {src for src, counts in spots_day.items()
                             if counts["minutes"] == expected and not counts["outside"]}
                complete &= qualified
                if not qualified:
                    gaps.append("missing_or_non_nominal_spot_minutes")
                if any(counts["rejected"] for counts in options_day.values()):
                    gaps.append("rejected_option_observations")
                for side, counts in options_day.items():
                    if not counts["bars"]:
                        gaps.append("missing_exact_option_" + side)
            report["days"].append(dict(day=label, calendar=state, expected_spot_minutes=expected,
                                       spot=spots_day, option=options_day))
            if gaps:
                report["missing_days"].append(dict(day=label, reasons=gaps))
        if any(day["calendar"] == "open" for day in report["days"]):
            report["complete_spot_sources"] = sorted(complete)
            report["spot_source_state"] = ("one_source_covers_reviewed_regular_days" if complete
                                           else "no_single_complete_source")
        data.append(report)
    return dict(first=first.isoformat(), last=last.isoformat(),
                expiry=expiry.isoformat() if expiry else None,
                state="aggregate_inventory_only", coverage_verified=False, live=False,
                instruments=data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=UPSTREAM,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="first", required=True)
    parser.add_argument("--to", dest="last", required=True)
    parser.add_argument("--instrument", action="append", choices=sorted(INDEX_SEGMENTS))
    parser.add_argument("--expiry", help="Optional exact expired contract date (YYYY-MM-DD)")
    parser.add_argument("--directory", type=Path, help="Existing encrypted runtime vault directory")
    parser.add_argument("--port", type=int, default=5433)
    args = parser.parse_args(argv)
    instruments = args.instrument or sorted(INDEX_SEGMENTS)
    pool = None
    try:
        report_scope(args.first, args.last, instruments, args.expiry)
        from gb_backend.database.pg_provision import DEFAULT_DIR, credentials
        from gb_backend.database.pg_runtime import RuntimePool
        from credential_vault import LocalVault
        password = credentials(LocalVault(args.directory or DEFAULT_DIR), args.port)["reader"]
        pool = RuntimePool("reader", password, port=args.port, pool_size=1)
        result = read_coverage(pool, args.first, args.last, instruments, expiry=args.expiry)
        print(json.dumps(result, sort_keys=True))
    except Exception as exc:
        # Exception strings can contain SQL parameters or authentication details.
        print("BACKTEST ARCHIVE COVERAGE FAILED:", type(exc).__name__, file=sys.stderr)
        return 1
    finally:
        if pool is not None:
            pool.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

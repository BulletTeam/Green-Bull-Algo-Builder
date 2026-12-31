"""Exact completed index/date/source archive stress replay; diagnostic only.

No provider request, account lookup, event publication, policy application or
execution. A reviewed regular session defines the minute grid. Unknown
calendar, unsupported spans and unexpected stored timestamps remain explicit.
"""
from datetime import datetime, date
from hashlib import sha256
import json
from zoneinfo import ZoneInfo

from sqlalchemy import text

from .stress import evaluate, additional_alerts, policy, DEFAULT_WARNING, DEFAULT_CRITICAL

IST = ZoneInfo("Asia/Kolkata")
STATES = ("normal", "warning", "critical", "unavailable")


def _counts():
    return dict.fromkeys(STATES, 0)


def _report(scope, rows, calendar, *, warning, critical):
    from gb_backend.database.pg_index_minutes import EPOCH

    w, c = policy(warning, critical)
    day = date.fromisoformat(scope["day"])
    base = (day - EPOCH).days * 1440
    spans = calendar.get("spans")
    reviewed = calendar.get("source_review") is not None
    regular = reviewed and calendar["status"] == "open" and spans == [[555, 930]] and day.weekday() < 5
    closed = reviewed and calendar["status"] == "closed"
    expected = 375 if regular else 0 if closed else None
    by_minute = {}
    for row in rows:
        minute = row["minute"]
        if type(minute) is not int or not base <= minute < base + 1440 or minute in by_minute:
            raise ValueError("invalid stored minute identity")
        by_minute[minute] = dict(start_ms=minute * 60000 - 19800000,
            **{k:str(row[k]) for k in ("open","high","low","close")})
    unexpected = sum(not base + 555 <= k < base + 930 for k in by_minute) if regular else len(rows) if closed else None
    selected = [by_minute[k] for k in sorted(by_minute)]
    evidence = dict(scope=scope, calendar_digest=calendar.get("evidence_digest"), reviewed=reviewed,
                    spans=spans, warning_pct=str(w), critical_pct=str(c), rows=selected)
    digest = sha256(json.dumps(evidence,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    out = dict(**scope, evidence_sha256=digest, calendar_digest=evidence["calendar_digest"],
        calendar_status=calendar["status"], calendar_source_reviewed=reviewed,
        expected_minutes=expected, stored_minutes=len(rows), unexpected_minutes=unexpected,
        observed_minutes=None, missing_minutes=None, coverage_verified=False,
        source_identity="central_index_minute_archive", provider_verified=False, historical_only=True,
        live=False, live_orders_enabled=False, execution_eligible=False, policy="historical_replay_only",
        warning_pct=str(w), critical_pct=str(c), window_counts=None, primary_counts=None,
        events=[], event_count=0, diagnostic_events=[], diagnostic_event_count=0,
        measurement_limits="No independently labelled events, tick arrival or depth/halt evidence; detection latency and false-positive rate are not measured.")
    if not reviewed:
        return dict(out,state="calendar_unreviewed")
    if closed:
        return dict(out,state="unexpected_observations" if rows else "reviewed_closed",
                    observed_minutes=0,missing_minutes=0,coverage_verified=not rows)
    if not regular:
        return dict(out,state="unsupported_reviewed_session")
    observed = len(rows)-unexpected
    out.update(observed_minutes=observed,missing_minutes=expected-observed)
    if unexpected:
        return dict(out,state="unexpected_observations")
    primary = _counts(); windows = {"1":_counts(),"5":_counts()}
    events=[]; diagnostics=[]; invalid=False
    for minute in range(base+555,base+930):
        if minute not in by_minute:
            primary["unavailable"]+=1
            for counts in windows.values():counts["unavailable"]+=1
            continue
        available = [by_minute[k] for k in range(minute-4,minute+1) if k in by_minute]
        r = evaluate(available,warning=w,critical=c)
        primary[r["state"]]+=1
        if r["state"]=="unavailable":invalid=True
        seen={str(window["minutes"]):window["state"] for window in r["windows"]}
        for key,counts in windows.items():counts[seen.get(key,"unavailable")]+=1
        diagnostics.extend(additional_alerts(r))
        if r["state"] in ("warning","critical"):
            events.append({key:r[key] for key in ("state","direction","return_pct","minutes","last_ms")})
    return dict(out,state="invalid_observations" if invalid else "no_history" if not rows else
                "stored_with_gaps" if out["missing_minutes"] else "stored_complete_grid",
                coverage_verified=not invalid and not out["missing_minutes"],primary_counts=primary,
                window_counts=windows, events=events[-50:], event_count=len(events),
                diagnostic_events=diagnostics[-50:], diagnostic_event_count=len(diagnostics))


def read_historical_stress(pool, body, *, today=None, warning=DEFAULT_WARNING, critical=DEFAULT_CRITICAL):
    from gb_backend.database.pg_index_minutes import INSTRUMENTS, SOURCES, EPOCH
    from gb_backend.database.pg_market import iso_day
    from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day
    from desk_auth import Denied

    if (not isinstance(body,dict) or set(body)!={"instrument","day","source"} or
            body["instrument"] not in INSTRUMENTS or body["source"] not in SOURCES):
        raise ValueError("invalid historical stress scope")
    day=iso_day(body["day"])
    if day<date(2000,1,1) or day>=(today or datetime.now(IST).date()):
        raise ValueError("historical stress requires one completed date")
    if pool is None or pool.service!="reader":
        raise Denied("market_service_unavailable")
    scope=dict(instrument=body["instrument"],day=day.isoformat(),source=body["source"])
    lo=(day-EPOCH).days*1440
    with pool.transaction() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.exec_driver_sql("SET LOCAL statement_timeout='3s'")
        calendar=reviewed_calendar_day(calendar_rows(conn,scope["day"],scope["day"]),
                                       INDEX_SEGMENTS[scope["instrument"]],scope["day"])
        rows=conn.execute(text("""SELECT minute,open,high,low,close
            FROM gb_market.index_minute_bars WHERE instrument=:i AND source=:s
              AND minute>=:lo AND minute<:hi ORDER BY minute LIMIT 1441"""),
            dict(i=scope["instrument"],s=scope["source"],lo=lo,hi=lo+1440)).mappings().all()
    if len(rows)>1440:raise ValueError("oversized historical stress replay")
    return _report(scope,rows,calendar,warning=warning,critical=critical)

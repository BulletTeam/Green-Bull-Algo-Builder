"""Exact completed index/date/source archive stress replay; diagnostic only.

No provider request, account lookup, event publication, policy application or
execution. A reviewed regular session defines the minute grid. Unknown
calendar, unsupported spans and unexpected stored timestamps remain explicit.
"""
from datetime import datetime, date
from decimal import Decimal
from hashlib import sha256
import json
from zoneinfo import ZoneInfo

from sqlalchemy import text

from .stress import evaluate, additional_alerts, policy, DEFAULT_WARNING, DEFAULT_CRITICAL

IST = ZoneInfo("Asia/Kolkata")
STATES = ("normal", "warning", "critical", "unavailable")


def _counts():
    return dict.fromkeys(STATES, 0)


EPISODE_SCOPE="contiguous_primary_threshold_buckets_not_market_events"


WINDOW_AGREEMENT_SCOPE="same_bucket_one_five_minute_classifications"
WINDOW_CLASSES=("normal","warning_up","warning_down","critical_up","critical_down","unavailable")


def _window_class(window):
    if window is None or window["state"]=="unavailable":
        return "unavailable"
    if window["state"]=="normal":
        return "normal"
    classification=window["state"]+"_"+window["direction"]
    if classification not in WINDOW_CLASSES:
        raise ValueError("invalid replay window classification")
    return classification


def _window_agreement_unavailable():
    return dict(state="unavailable",scope=WINDOW_AGREEMENT_SCOPE,matrix=None,
                classified_grid_buckets=None,independent_market_events=False,
                execution_eligible=False,live=False)


def _window_agreement(matrix, windows, primary, *, partial):
    """One cell per reviewed grid bucket, not two independent events."""
    def severity(name):
        return name.split("_",1)[0]
    for index, key in enumerate(("1","5")):
        for state in STATES:
            total=sum(matrix[a][b] for a in WINDOW_CLASSES for b in WINDOW_CLASSES
                      if severity((a,b)[index])==state)
            if total!=windows[key][state]:
                raise ValueError("historical window margin mismatch")
    union=sum(matrix[a][b] for a in WINDOW_CLASSES for b in WINDOW_CLASSES
              if any(severity(x) in ("warning","critical") for x in (a,b)))
    if union!=primary["warning"]+primary["critical"]:
        raise ValueError("historical threshold window union mismatch")
    count=sum(sum(row.values()) for row in matrix.values())
    return dict(state="observed_partial_grid" if partial else "observed_complete_grid",
                scope=WINDOW_AGREEMENT_SCOPE,matrix=matrix,classified_grid_buckets=count,
                independent_market_events=False,execution_eligible=False,live=False)


TIMELINE_SCOPE="reviewed_regular_session_fixed_15_minute_grid"


def _timeline_unavailable():
    return dict(state="unavailable",scope=TIMELINE_SCOPE,blocks=[],grid_buckets=None,
                live=False,execution_eligible=False,uptime_measured=False,
                detection_latency_measured=False,independent_market_events=False)


def _timeline_block(start):
    return dict(start_ms=start,end_exclusive_ms=start+15*60000,
                grid_buckets=15,observed_buckets=0,missing_buckets=0,
                primary_counts=_counts(),threshold_directions={"up":0,"down":0},
                available_window_buckets={"1":0,"5":0})


def _timeline_record(block, state, seen, event, *, stored):
    block["observed_buckets" if stored else "missing_buckets"]+=1
    block["primary_counts"][state]+=1
    if event is not None:
        block["threshold_directions"][event["direction"]]+=1
    for key in ("1","5"):
        if seen.get(key,"unavailable")!="unavailable":
            block["available_window_buckets"][key]+=1


def _timeline(blocks,primary,windows,missing,*,partial):
    """A fixed completed-minute grid, not service uptime or event timing."""
    if (len(blocks)!=25 or sum(b["missing_buckets"] for b in blocks)!=missing or
            any(b["observed_buckets"]+b["missing_buckets"]!=15 or
                sum(b["primary_counts"].values())!=15 or
                b["primary_counts"]["unavailable"]!=b["missing_buckets"] or
                b["available_window_buckets"]["1"]!=b["observed_buckets"] or
                not 0<=b["available_window_buckets"]["5"]<=b["observed_buckets"] or
                sum(b["threshold_directions"].values())!=b["primary_counts"]["warning"]+b["primary_counts"]["critical"]
                for b in blocks) or
            any(sum(b["primary_counts"][state] for b in blocks)!=primary[state] for state in STATES) or
            any(sum(b["available_window_buckets"][key] for b in blocks)!=375-windows[key]["unavailable"]
                for key in ("1","5"))):
        raise ValueError("historical timeline partition mismatch")
    return dict(state="observed_partial_grid" if partial else "observed_complete_grid",
                scope=TIMELINE_SCOPE,grid_buckets=375,blocks=blocks,
                live=False,execution_eligible=False,uptime_measured=False,
                detection_latency_measured=False,independent_market_events=False)


def _episodes_unavailable(reason):
    return dict(state="unavailable",scope=EPISODE_SCOPE,reason=reason,
                episode_count=None,threshold_bucket_count=None,episodes=[],
                independently_labelled_market_events=False,actual_detection_latency_measured=False,
                live=False,execution_eligible=False)


def _threshold_episodes(samples,event_count,*,partial):
    """Group observed primary classifications, not underlying market events.

    A warning to critical escalation in one direction is a single run of
    classified buckets. Missing/unavailable, normal, direction changes and
    session end explicitly terminate it. Display peak uses retained rounded
    evaluator output, never reconstructed tick path or detection latency.
    """
    episodes=[];current=None
    def close(reason):
        nonlocal current
        if current is not None:
            episodes.append(dict(current,closed_by=reason))
            current=None
    for stamp,state,event in samples:
        if state not in ("warning","critical"):
            close("missing_bucket" if state=="missing_bucket" else
                  "invalid_bucket" if state=="unavailable" else "below_threshold")
            continue
        if (not isinstance(event,dict) or event.get("last_ms")!=stamp or event.get("state")!=state
                or event.get("direction") not in ("up","down") or event.get("minutes") not in (1,5)):
            raise ValueError("invalid historical threshold episode evidence")
        if current is not None:
            if current["end_ms"]+60000!=stamp:close("noncontiguous_bucket")
            elif current["direction"]!=event["direction"]:close("direction_changed")
        if current is None:
            current=dict(start_ms=stamp,end_ms=stamp,direction=event["direction"],
                         observed_bucket_count=0,warning_buckets=0,critical_buckets=0,
                         peak_state=state,peak_return_pct=event["return_pct"],
                         peak_bucket_ms=stamp,peak_window_minutes=event["minutes"])
        current["end_ms"]=stamp
        current["observed_bucket_count"]+=1
        current[state+"_buckets"]+=1
        rank=lambda severity,move:(severity=="critical",abs(Decimal(move)))
        if rank(state,event["return_pct"])>rank(current["peak_state"],current["peak_return_pct"]):
            current.update(peak_state=state,peak_return_pct=event["return_pct"],
                           peak_bucket_ms=stamp,peak_window_minutes=event["minutes"])
    close("session_end")
    if sum(e["observed_bucket_count"] for e in episodes)!=event_count:
        raise ValueError("historical threshold partition mismatch")
    return dict(state="observed_partial_grid" if partial else "observed_complete_grid",
                scope=EPISODE_SCOPE,episode_count=len(episodes),threshold_bucket_count=event_count,
                episodes=episodes[-50:],truncated=len(episodes)>50,
                independently_labelled_market_events=False,actual_detection_latency_measured=False,
                live=False,execution_eligible=False)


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
        threshold_episodes=_episodes_unavailable("calendar_scope_unavailable"),
        window_agreement=_window_agreement_unavailable(),
        intraday_timeline=_timeline_unavailable(),
        measurement_limits="No independently labelled events, tick arrival or depth/halt evidence; detection latency and false-positive rate are not measured.")
    if not reviewed:
        return dict(out,state="calendar_unreviewed")
    if closed:
        return dict(out,state="unexpected_observations" if rows else "reviewed_closed",
                    observed_minutes=0,missing_minutes=0,coverage_verified=not rows,
                    threshold_episodes=_episodes_unavailable("unexpected_observations" if rows else "reviewed_closed"))
    if not regular:
        return dict(out,state="unsupported_reviewed_session")
    observed = len(rows)-unexpected
    out.update(observed_minutes=observed,missing_minutes=expected-observed)
    if unexpected:
        return dict(out,state="unexpected_observations",threshold_episodes=_episodes_unavailable("unexpected_observations"))
    primary = _counts(); windows = {"1":_counts(),"5":_counts()}
    events=[]; diagnostics=[]; invalid=False; episode_samples=[]
    agreement={a:dict.fromkeys(WINDOW_CLASSES,0) for a in WINDOW_CLASSES}
    blocks=[_timeline_block((base+m)*60000-19800000) for m in range(555,930,15)]
    for minute in range(base+555,base+930):
        stamp=minute*60000-19800000
        block=blocks[(minute-base-555)//15]
        if minute not in by_minute:
            primary["unavailable"]+=1
            for counts in windows.values():counts["unavailable"]+=1
            episode_samples.append((stamp,"missing_bucket",None))
            agreement["unavailable"]["unavailable"]+=1
            _timeline_record(block,"unavailable",{},None,stored=False)
            continue
        available = [by_minute[k] for k in range(minute-4,minute+1) if k in by_minute]
        r = evaluate(available,warning=w,critical=c)
        primary[r["state"]]+=1
        if r["state"]=="unavailable":invalid=True
        window_rows={str(window["minutes"]):window for window in r["windows"]}
        seen={key:window["state"] for key,window in window_rows.items()}
        agreement[_window_class(window_rows.get("1"))][_window_class(window_rows.get("5"))]+=1
        for key,counts in windows.items():counts[seen.get(key,"unavailable")]+=1
        diagnostics.extend(additional_alerts(r))
        event=None
        if r["state"] in ("warning","critical"):
            event={key:r[key] for key in ("state","direction","return_pct","minutes","last_ms")}
            events.append(event)
        episode_samples.append((stamp,r["state"],event))
        _timeline_record(block,r["state"],seen,event,stored=True)
    threshold_episodes=(_episodes_unavailable("invalid_observations") if invalid else
                        _episodes_unavailable("no_history") if not rows else
                        _threshold_episodes(episode_samples,len(events),partial=bool(out["missing_minutes"])))
    return dict(out,state="invalid_observations" if invalid else "no_history" if not rows else
                "stored_with_gaps" if out["missing_minutes"] else "stored_complete_grid",
                coverage_verified=not invalid and not out["missing_minutes"],primary_counts=primary,
                window_counts=windows, events=events[-50:], event_count=len(events),
                diagnostic_events=diagnostics[-50:], diagnostic_event_count=len(diagnostics),
                threshold_episodes=threshold_episodes,
                window_agreement=_window_agreement_unavailable() if invalid or not rows else
                _window_agreement(agreement,windows,primary,partial=bool(out["missing_minutes"])),
                intraday_timeline=_timeline_unavailable() if invalid or not rows else
                _timeline(blocks,primary,windows,out["missing_minutes"],partial=bool(out["missing_minutes"])))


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

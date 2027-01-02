"""Build calendar evidence from positive NSE UDiFF reports and reviewed hours.

A Bhavcopy proves trading took place, not the hours or absence of trading.
No missing report, weekday, or provider price can create a calendar record.
"""
import hashlib
import io
import re
import zipfile
from datetime import date, datetime, timedelta
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .reference_plans import IST, calendar_source_review, checked_day, digest, session_row

SOURCE = "official_exchange_bhavcopy"
SEGMENTS = {"NSE_EQ": "CM", "NSE_FNO": "FO", "BSE_EQ": "CM", "BSE_FNO": "FO"}
NSE_SEGMENTS = ("NSE_EQ", "NSE_FNO")
BSE_ROOT = "https://www.bseindia.com/download/BhavCopy"
MAX_BYTES = 32 * 1024 * 1024
MAX_DAYS = 31
EXCHANGE = "https://archives.nseindia.com"


def _exchange(segment):
    return segment.split("_")[0]


def archive_location(segment, day):
    group = SEGMENTS[segment]
    if _exchange(segment) == "BSE":
        # BSE publishes the same UDiFF report as a plain, unzipped CSV.
        filename = f"BhavCopy_BSE_{group}_0_0_0_{checked_day(day).replace('-', '')}_F_0000.CSV"
        folder = "Equity" if group == "CM" else "Derivative"
        return f"{BSE_ROOT}/{folder}/{filename}", filename
    filename = f"BhavCopy_NSE_{group}_0_0_0_{checked_day(day).replace('-', '')}_F_0000.csv"
    return f"{EXCHANGE}/content/{group.lower()}/{filename}.zip", filename


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_archive(url, timeout=8):
    # Only archive_location's exact HTTPS URLs reach this path; no redirect.
    opener = build_opener(_NoRedirect())
    try:
        with opener.open(Request(url, headers={"User-Agent": "GreenBull-Calendar/1"}), timeout=timeout) as response:
            return response.read(MAX_BYTES + 1)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _report_digest(raw, segment, day):
    from reference_ingest import csv_rows

    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
        raise ValueError("invalid NSE archive size")
    _, expected = archive_location(segment, day)
    try:
        if _exchange(segment) == "BSE":
            body = raw
        else:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                items = archive.infolist()
                if len(items) != 1 or items[0].filename != expected or items[0].file_size > MAX_BYTES:
                    raise ValueError("unexpected NSE archive member")
                with archive.open(items[0]) as csv:
                    body = csv.read(MAX_BYTES + 1)
        found_trade = False
        for row in csv_rows(body, {"TRADDT", "BIZDT", "SGMT", "TTLTRADGVOL"}):
            if (row["TRADDT"], row["BIZDT"], row["SGMT"]) != (day, day, SEGMENTS[segment]):
                raise ValueError("NSE archive date or segment mismatch")
            qty = row["TTLTRADGVOL"]
            if not re.fullmatch(r"[0-9]{1,20}", qty):
                raise ValueError("invalid NSE archive volume")
            found_trade |= int(qty) > 0
        if not found_trade:
            raise ValueError("NSE archive contains no positive trading observation")
    except (zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError("invalid NSE archive") from exc
    return hashlib.sha256(raw).hexdigest()


def _schedule(raw):
    from reference_ingest import csv_rows, date_value, calendar_source_url

    fields = {"SEGMENT", "STATUS", "VALID_FROM", "VALID_THROUGH", "START", "END", "SOURCE", "FETCHED_AT"}
    result = {segment: [] for segment in SEGMENTS}
    for row in csv_rows(raw, fields):
        segment, status = row["SEGMENT"], row["STATUS"]
        if segment not in SEGMENTS or status not in {"open", "closed"}:
            raise ValueError("invalid NSE hours evidence")
        begin, end = (date_value(row[key], True) for key in ("VALID_FROM", "VALID_THROUGH"))
        notice = calendar_source_url(row["SOURCE"], _exchange(segment))
        review = calendar_source_review(begin, dict(fetched_at=row["FETCHED_AT"], valid_from=begin, valid_through=end))
        # Exact closures may take precedence over an ordinary timetable.
        if status == "closed" and (begin != end or row["START"] or row["END"]):
            raise ValueError("a closure must be exact-date evidence without hours")
        spans = [(row["START"], row["END"], notice)] if status == "open" else []
        session_row(segment, begin, status, notice, spans)
        result[segment].append((begin, end, status, notice, spans, review))
    if not any(result.values()):
        raise ValueError("no reviewed NSE timing evidence")
    for entries in result.values():
        # An exact-date circular can override ordinary hours. Two exact
        # rulings or two overlapping ordinary timetables are ambiguous.
        exact = [e[0] for e in entries if e[0] == e[1]]
        ordinary = sorted(e for e in entries if e[0] != e[1])
        if len(exact) != len(set(exact)) or any(a[1] >= b[0] for a, b in zip(ordinary, ordinary[1:])):
            raise ValueError("overlapping NSE timing evidence")
    return result


def _archive_row(segment, day, hours, archive_sha, fetched_at):
    start, end, status, notice, spans, review = hours
    if status == "closed":
        canonical = session_row(segment, day, status, notice, [])
        return dict(canonical, source_review=review,
                    archive_review=dict(notice_url=notice, report_sha256=None))
    url, _ = archive_location(segment, day)
    canonical = session_row(segment, day, status, url, [(a, b, url) for a, b, _ in spans])
    # The canonical metadata records the dated acquisition, not the hours
    # review's retrieval time (which may precede the daily report).
    return dict(canonical, source_review=calendar_source_review(day, dict(
        fetched_at=fetched_at, valid_from=start, valid_through=end)),
        archive_review=dict(notice_url=notice, report_sha256=archive_sha))


def calendar_apply_digest(plan):
    """Pin exact report bytes, dates and hours across preview and apply.

    Open-report retrieval timestamps are generated anew on each invocation;
    the database receipt still binds the actual retrieval timestamp.
    """
    rows = []
    for row in plan["observations"]:
        if row["status"] == "open":
            review = {k: v for k, v in row["source_review"].items() if k != "fetched_at"}
            row = dict(row, source_review=review)
        rows.append(row)
    return digest(dict(plan, observations=rows))


def archive_calendar_plan(raw, first, last, *, now=None, fetch=None, exact_raw=None):
    first, last = date.fromisoformat(checked_day(first)), date.fromisoformat(checked_day(last))
    now = now or datetime.now(IST)
    fetch = fetch or fetch_archive
    if now.tzinfo is None or not 0 <= (last - first).days < MAX_DAYS or last >= now.astimezone(IST).date():
        raise ValueError("select 1 to 31 completed calendar days")
    rows, outcomes = [], []
    schedule = _schedule(raw)
    exact_rows = {}
    if exact_raw is not None:
        from reference_ingest import parse_sessions
        groups, reviews = parse_sessions(exact_raw)
        for (segment, day), (status, notice, spans) in groups.items():
            if segment in SEGMENTS and first.isoformat() <= day <= last.isoformat():
                key = (segment, day)
                review = calendar_source_review(day, reviews[key])
                exact_rows[key] = (day, day, status, notice, spans, review)
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        label = day.isoformat()
        # BSE is only processed when its hours were explicitly reviewed, so NSE-only
        # runs keep their previous output.
        for segment in sorted(s for s in SEGMENTS if s in NSE_SEGMENTS or schedule[s]
                              or any(k[0] == s for k in exact_rows)):
            entries = schedule[segment]
            matches = [e for e in entries if e[0] <= label <= e[1]]
            bundled = exact_rows.get((segment, label))
            named = next((e for e in matches if e[0] == e[1]), None)
            if bundled and named and (
                    session_row(segment, label, *bundled[2:5]) !=
                    session_row(segment, label, *named[2:5])):
                raise ValueError("conflicting exact NSE session evidence")
            exact = bundled or named
            hours = exact or next((e for e in matches if e[2] == "open"), None)
            entry = dict(segment=segment, day=label)
            if hours is not None and hours[2] == "closed":
                rows.append(_archive_row(segment, label, hours, None, None))
                outcomes.append(dict(entry, state="closed", reason=None))
                continue
            if hours is None or (day.weekday() >= 5 and hours[0] != hours[1]):
                outcomes.append(dict(entry, state="stale" if entries and not matches else "unknown",
                    reason="hours_review_outside_effective_dates" if entries and not matches else "exact_session_hours_unreviewed"))
                continue
            url, _ = archive_location(segment, label)
            try:
                archive = fetch(url)
                if archive is None:
                    outcomes.append(dict(entry, state="unknown", reason="official_daily_report_missing"))
                    continue
                sha = _report_digest(archive, segment, label)
            except (OSError, TimeoutError, ValueError):
                outcomes.append(dict(entry, state="failed", reason="official_daily_report_invalid_or_unreachable"))
                continue
            rows.append(_archive_row(segment, label, hours, sha, now.isoformat()))
            outcomes.append(dict(entry, state="open", reason=None))
    plan = dict(version=1, kind="calendar", source=SOURCE,
                scope=dict(first=first.isoformat(), last=last.isoformat()), observations=rows)
    return plan, outcomes


def verify_archive_review(row):
    """Validate source relationships before the append-only database write."""
    from reference_ingest import calendar_source_url
    proof = row.get("archive_review")
    if not isinstance(proof, dict) or set(proof) != {"notice_url", "report_sha256"} or row["segment"] not in SEGMENTS:
        raise ValueError("invalid NSE archive evidence")
    notice = calendar_source_url(proof["notice_url"], _exchange(row["segment"]))
    sha = proof["report_sha256"]
    if row["status"] == "closed":
        if sha is not None or row["source_url"] != notice:
            raise ValueError("invalid NSE closure evidence")
    elif not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha) or \
            row["source_url"] != archive_location(row["segment"], row["trade_day"])[0]:
        raise ValueError("invalid NSE daily report evidence")
    return proof

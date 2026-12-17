"""Bounded expired-option gap acquisition using the existing private intake.

The legacy ATM band is reused, but neither the legacy SQLite store nor a shared
provider credential is opened. Retained shared evidence is not downloaded into
the personal archive. Partial/conflicting shared data is a repair blocker, not
a license to mix sources. Cursor receipts are hints, never coverage proof.
"""
import argparse
from collections import OrderedDict
from datetime import date, datetime, timedelta
from decimal import Decimal
import functools
import json
from pathlib import Path
import shutil
import time
from uuid import UUID

import requests
from sqlalchemy import text

from config import INSTR, OPT_START, MONTHLY_WINDOW, WEEKLY_WINDOW
from gb_backend.brokers.upstox import upstox
from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_identity import INDICES
from gb_backend.database.derivative_plans import IST, epoch_bounds, wall_bounds
from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
from gb_backend.database.pg_index_minutes import UPSTOX_SOURCE, SOURCE
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from gb_backend.security.credential_vault import read_private
from options import band_for
from private_upstox_auto import secure_directory, save
from private_upstox_auto_spot import _role
from private_upstox_intake import (
    DEFAULT_DIR, RejectedToken, _binding, _review, from_vault, ingest,
    option_identity, validate_scope,
)

MAX_LOOKBACK = 370
MAX_ATTEMPTS = 8
MAX_GROUPS = 12
MAX_CHECKS = 160
# Operator-started catch-up (never the 15-minute timer): same guards, larger bounds.
BACKFILL = dict(lookback=800, attempts=4000, groups=1000, checks=40000, budget=6900)
COMPLETE = "9999-12-31"


def stamp_order(day, code):
    return -date.fromisoformat(day).toordinal(), code


def read_cursor(state, owner, account):
    try:
        value = json.loads(read_private(state / "last-cycle.json"))
    except FileNotFoundError:
        return None
    if not isinstance(value, dict) or set(value) != {"owner", "account", "cursor"}:
        raise ValueError("invalid option progress")
    if (value["owner"], value["account"]) != (str(owner), str(account)):
        return None
    cursor = value["cursor"]
    if cursor is None:
        return None
    if not isinstance(cursor, list) or len(cursor) != 4:
        raise ValueError("invalid option cursor")
    day, code, expiry, key = cursor
    if (date.fromisoformat(day).isoformat() != day or code not in INSTR
            or date.fromisoformat(expiry).isoformat() != expiry
            or not isinstance(key, str) or len(key) > 128):
        raise ValueError("invalid option cursor scope")
    return tuple(cursor)


def write_cursor(state, owner, account, cursor):
    save(state, dict(owner=str(owner), account=str(account), cursor=cursor))


def reviewed_groups(reader, today, lookback):
    first = max(date.fromisoformat(OPT_START), today - timedelta(days=lookback))
    last = today - timedelta(days=1)
    if first > last:
        return []
    with reader.transaction() as c:
        calendar = calendar_rows(c, first.isoformat(), last.isoformat())
    groups = []
    for offset in range((last - first).days + 1):
        day = (last - timedelta(days=offset)).isoformat()
        for code in sorted(INSTR):
            eq = reviewed_calendar_day(calendar, INDEX_SEGMENTS[code], day)
            fo = reviewed_calendar_day(calendar, INDICES[code], day)
            if (eq["status"] == fo["status"] == "open"
                    and eq["source_review"] and fo["source_review"]
                    and eq["spans"] and fo["spans"]):
                groups.append((day, code, eq, fo))
    return groups


def spot_range(identity, owner, account, code, day, eq, today):
    target = date.fromisoformat(day)
    lo, hi = wall_bounds(target, target)
    expected = {lo + m for a, b in eq["spans"] for m in range(a, b)}
    # Never compute a strike band from a partial day or a union of sources.
    with identity.market_reader.transaction() as c:
        for source in (UPSTOX_SOURCE, SOURCE):
            rows = c.execute(text("""SELECT minute, low, high
                FROM gb_market.index_minute_bars
                WHERE instrument=:code AND source=:source AND minute>=:lo AND minute<:hi
                ORDER BY minute LIMIT 1441"""),
                dict(code=code, source=source, lo=lo, hi=hi)).all()
            # Closing-auction prints outside the reviewed spans stay stored but
            # never shape the strike band.
            rows = [r for r in rows if r[0] in expected]
            if len(rows) == len(expected) and {r[0] for r in rows} == expected:
                low, high = min(r[1] for r in rows), max(r[2] for r in rows)
                if 0 < low <= high:
                    return Decimal(str(low)), Decimal(str(high))
    blob = archive.read_batch(identity.workspaces, owner, account, code, day,
                              "spot", code, eq["evidence_digest"], today=today)
    if blob is None:
        return None
    valid = archive.minute_batch(code, day, eq["evidence_digest"], eq["spans"],
                                 blob["rows"], today=today)
    if valid != blob:
        raise ValueError("private spot evidence changed")
    low = min(Decimal(r[3]) for r in valid["rows"])
    high = max(Decimal(r[2]) for r in valid["rows"])
    return (low, high) if 0 < low <= high else None


def contract_plan(owner, code, day, expiry, records, spot, today):
    """Same daily ATM strike band as the legacy downloader; exact identities only."""
    if not isinstance(records, list) or len(records) > 5000:
        raise ValueError("invalid contract catalog")
    target = date.fromisoformat(day)
    by_key = {}
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("invalid contract catalog row")
        key = row.get("instrument_key")
        validate_scope(owner, code, day, option=(expiry, key), today=today)
        item = option_identity(code, expiry, key, row)
        if key in by_key:
            raise ValueError("duplicate provider contract identity")
        by_key[key] = item
    if not by_key:
        return []
    strikes = sorted({Decimal(i["strike"]) for i in by_key.values()})
    low, high = band_for(strikes, *spot)
    return [(expiry, k, i) for k, i in sorted(by_key.items())
            if low <= Decimal(i["strike"]) <= high
            and (expiry - target).days <=
                (WEEKLY_WINDOW if i["metadata"]["weekly"] is True else MONTHLY_WINDOW)]


def shared_status(reader, code, day, fo):
    target = date.fromisoformat(day)
    lo, hi = epoch_bounds(target, target)
    expected = [lo + m * 60 for a, b in fo["spans"] for m in range(a, b)]
    with reader.transaction() as c:
        rows = c.execute(text("""SELECT s.source_key, count(*) AS n,
            count(DISTINCT o.ts) FILTER (WHERE o.revision_epoch=0
                AND o.ts=ANY(:expected) AND o.close IS NOT NULL) AS valid
            FROM gb_market.derivative_series s
            JOIN gb_market.derivative_observations o USING(series_id)
            WHERE s.archive='upstox_option' AND s.identity_kind='expired_option'
                AND s.underlying=:code AND s.interval_minutes=1
                AND o.trade_day=CAST(:day AS date)
            GROUP BY s.source_key"""),
            dict(code=code, day=day, expected=expected)).all()
    return {k: "shared_complete" if n == valid == len(expected)
            else "shared_partial" for k, n, valid in rows}


def retained_status(identity, owner, account, pin, code, day, item, fo, today):
    from gb_backend.database.reference_plans import canonical, digest
    with identity.workspaces.workspace(owner) as c:
        if archive.selected_account(c, owner, account) != pin:
            return "account_unavailable"
        rows = c.execute(text("""SELECT digest,payload FROM gb_private.upstox_minute_batches
            WHERE owner_id=:u AND account_id=:a AND instrument=:code
              AND trade_day=CAST(:day AS date) AND kind='expired_option'
              AND (series_key=:key OR payload->'identity'->>'source_key'=:native)
            LIMIT 3"""), dict(u=owner,a=account,code=code,day=day,
                               key=item["series_id"],native=item["source_key"])).mappings().all()
    if not rows:
        return "missing"
    if len(rows) != 1:
        return "archive_conflict"
    try:
        row = rows[0]
        b = row["payload"]
        valid = archive.minute_batch(code, day, fo["evidence_digest"], fo["spans"],
                                     b["rows"], identity=b["identity"], today=today)
        if canonical(b) != canonical(valid) or digest(b) != row["digest"]:
            return "archive_conflict"
        previous = valid["identity"]
        if canonical(previous) == canonical(item):
            return "already_stored"
        # Legacy personal batches have a different series namespace. Still
        # skip the same economic contract/day rather than creating a second
        # retained copy. Never silently relabel the legacy evidence as native.
        fields = ("source_key", "underlying", "expiry", "strike", "option_type",
                  "lot_size", "interval_minutes", "segment", "instrument_kind")
        if (previous["metadata"]["selection"] == "private_legacy_sqlite_paise"
                and all(previous[k] == item[k] for k in fields)):
            return "already_stored"
    except (KeyError, TypeError, ValueError):
        pass
    return "archive_conflict"


class Discovery:
    """Reuse the Upstox client with the selected owner's session, never a token file."""
    def __init__(self, session, subject):
        self.session, self.subject = session, subject
        self.expiries, self.contracts = {}, {}
        self.verified = False

    def query(self, url):
        status, body = upstox.get(url, session=self.session)
        if status == 401:
            raise RejectedToken()
        return status, body

    def plans(self, owner, code, day, spot, today):
        if not self.verified:
            status, body = self.query("https://api.upstox.com/v2/user/profile")
            p = body.get("data") if isinstance(body, dict) else None
            if (status != 200 or not isinstance(p, dict)
                    or p.get("user_id") != self.subject or p.get("is_active") is not True):
                raise ValueError("provider identity unavailable")
            self.verified = True
        key = INSTR[code]["key"]
        if code not in self.expiries:
            xs = upstox.get_expiries(key, request=self.query)
            if xs is None or len(xs) > 500:
                raise ValueError("expiry discovery unavailable")
            self.expiries[code] = xs
        target = date.fromisoformat(day)
        for expiry in self.expiries[code]:
            if not target <= expiry < today or (expiry-target).days > MONTHLY_WINDOW:
                continue
            # Use the intake's existing reviewed expiry-session rules.
            if target == expiry and day >= "2026-12-07":
                continue
            scope = (code, expiry)
            if scope not in self.contracts:
                status, rows = upstox.get_contracts(key, expiry, request=self.query)
                if status != 200 or not rows:
                    raise ValueError("expired contracts unavailable")
                self.contracts[scope] = rows
            yield from contract_plan(owner, code, day, expiry,
                                     self.contracts[scope], spot, today)


class BatchFetch:
    """Backfill-only candle source for the intake's ``fetch`` hook.

    The legacy loader read an expired contract's whole life in one or two
    ranged calls. This keeps every intake guard (exact identity, owner proof,
    one-day validation, reviewed spans) but fetches each contract's window once
    and serves it day by day. Failed or malformed windows are never cached.
    """
    KEEP = 300

    def __init__(self, session, subject, discovery, *, origin=OPT_START):
        self.session, self.subject, self.discovery = session, subject, discovery
        self.origin = date.fromisoformat(origin)
        self.windows = OrderedDict()
        self.calls = 0

    def _window(self, key, expiry, span):
        if key in self.windows:
            self.windows.move_to_end(key)
            return self.windows[key]
        # A contract is only ever selected inside its weekly/monthly horizon
        # (contract_plan), so a weekly contract needs one provider call.
        first = max(self.origin, expiry - timedelta(days=span))
        ok, rows = upstox.fetch_option_1m(key, first, expiry, request=self.discovery.query)
        self.calls += 1
        if not ok:
            raise ValueError("exact expired option candles unavailable")
        by_day = {}
        for row in rows:
            if not isinstance(row, list) or not row or not isinstance(row[0], str):
                raise ValueError("invalid candle shape")
            by_day.setdefault(datetime.fromisoformat(row[0]).date(), []).append(row)
        self.windows[key] = by_day
        while len(self.windows) > self.KEEP:
            self.windows.popitem(last=False)
        return by_day

    def __call__(self, token, subject, code, day, *, option=None):
        if option is None or subject != self.subject:
            raise ValueError("backfill fetch serves expired options for the pinned account")
        if not self.discovery.verified:
            raise ValueError("provider identity unavailable")
        expiry, key = option
        catalog = self.discovery.contracts.get((code, expiry))
        matches = [x for x in (catalog or []) if x.get("instrument_key") == key]
        if len(matches) != 1:
            raise ValueError("exact expired option identity not found")
        identity = option_identity(code, expiry, key, matches[0])
        span = WEEKLY_WINDOW if identity["metadata"]["weekly"] is True else MONTHLY_WINDOW
        if not 0 <= (expiry - day).days <= span:
            raise ValueError("option day outside the contract horizon")
        return list(self._window(key, expiry, span).get(day, [])), identity


def run(identity, owner, state, *, guard, today=None, lookback=220, limit=4,
        budget=85, clock=time.monotonic, session_factory=requests.Session,
        discovery=Discovery, fetch_one=ingest, backfill=False):
    max_lookback, max_attempts, max_groups, max_checks = (
        (BACKFILL["lookback"], BACKFILL["attempts"], BACKFILL["groups"], BACKFILL["checks"])
        if backfill else (MAX_LOOKBACK, MAX_ATTEMPTS, MAX_GROUPS, MAX_CHECKS))
    if backfill and not 1 <= budget <= BACKFILL["budget"]:
        raise ValueError("invalid option acquisition bounds")
    if not 1 <= lookback <= max_lookback or not 1 <= limit <= max_attempts:
        raise ValueError("invalid option acquisition bounds")
    today = today or datetime.now(IST).date()
    deadline = clock() + budget
    result = dict(state="completed_bounded_cycle", attempted=0, stored=0,
                  already_stored=0, skipped=0, missing=0, checked=0,
                  repair_blockers=0,
                  coverage_verified=False)
    selected = _binding(identity, owner) if _role(identity, owner) == "owner" else None
    if selected is None:
        return dict(result, state="account_unavailable")
    account, subject, pin, token = selected
    del selected
    cursor = read_cursor(state, owner, account)
    groups = reviewed_groups(identity.market_reader, today, lookback)
    if not groups:
        return dict(result, state="no_reviewed_days")
    group_count = 0

    def stop():
        return guard() or ("deadline_reached" if clock() >= deadline else None)

    def advance(day, code, expiry, key):
        write_cursor(state, owner, account, (day, code, expiry, key))

    try:
        with session_factory() as session:
            session.trust_env = False
            session.headers.update({"Authorization": "Bearer " + token, "Accept":"application/json"})
            del token
            discover = discovery(session, subject)
            if backfill:
                fetch_one = functools.partial(
                    fetch_one, fetch=BatchFetch(session, subject, discover))
            for day, code, eq, fo in groups:
                if cursor and stamp_order(day, code) < stamp_order(*cursor[:2]):
                    continue
                if cursor and (day, code) == cursor[:2] and cursor[2] == COMPLETE:
                    continue
                blocked = stop()
                if blocked or group_count >= max_groups:
                    return dict(result, state=blocked or "cycle_bounded")
                group_count += 1
                with identity.workspaces.workspace(owner) as c:
                    if archive.selected_account(c, owner, account) != pin:
                        return dict(result, state="account_unavailable")
                spot = spot_range(identity, owner, account, code, day, eq, today)
                if spot is None:
                    result["missing"] += 1
                    advance(day, code, COMPLETE, "")
                    continue
                shared = shared_status(identity.market_reader, code, day, fo)
                for expiry, key, item in discover.plans(owner, code, day, spot, today):
                    if (cursor and (day, code) == cursor[:2]
                            and (expiry.isoformat(), key) <= cursor[2:]):
                        continue
                    blocked = stop()
                    if (blocked or result["attempted"] >= limit
                            or result["checked"] >= max_checks):
                        return dict(result, state=blocked or "cycle_bounded")
                    result["checked"] += 1
                    old = shared.get(key) or retained_status(
                        identity, owner, account, pin, code, day, item, fo, today)
                    if old == "account_unavailable":
                        return dict(result, state=old)
                    if old != "missing":
                        result["already_stored" if old in ("shared_complete","already_stored")
                               else "skipped"] += 1
                        if old not in ("shared_complete", "already_stored"):
                            result["repair_blockers"] += 1
                        advance(day, code, expiry.isoformat(), key)
                        continue
                    reviewed = _review(identity.market_reader, code, day, (expiry, key))
                    if reviewed != (fo["evidence_digest"], fo["spans"]):
                        return dict(result, state="calendar_changed")
                    receipt = fetch_one(identity, owner, code, day, option=(expiry,key),
                                        pin=(account,pin), resume=True, today=today,
                                        expected_review=reviewed)
                    result["attempted"] += 1
                    status = receipt["state"]
                    if status in ("stored","already_stored"):
                        result[status] += 1
                    elif status in ("account_unavailable","upstox_token_rejected",
                                    "upstox_token_expired","calendar_changed"):
                        return dict(result, state=status)
                    else:
                        result["missing"] += 1
                    # Failed/empty/sparse results are revisited on the next sweep;
                    # this cursor is not a completion marker or a source receipt.
                    advance(day, code, expiry.isoformat(), key)
                advance(day, code, COMPLETE, "")
        write_cursor(state, owner, account, None)
        return dict(result, state="sweep_finished")
    except (RejectedToken, upstox.TokenError):
        return dict(result, state="upstox_token_rejected")
    except (OSError, ValueError, requests.RequestException):
        return dict(result, state="provider_unavailable")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner", type=UUID, required=True)
    p.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    p.add_argument("--pg-data-directory", type=Path, required=True)
    p.add_argument("--state-directory", type=Path, required=True)
    p.add_argument("--scheduler-home", type=Path, required=True)
    p.add_argument("--port", type=int, default=5433)
    p.add_argument("--lookback", type=int, default=220)
    p.add_argument("--limit", type=int, default=4)
    p.add_argument("--backfill", action="store_true",
                   help="operator catch-up: larger bounds, same guards")
    p.add_argument("--budget", type=int, default=85)
    args = p.parse_args(argv)
    identity = None
    try:
        from private_upstox_auto import secure_directory
        state = secure_directory(args.state_directory)
        def guard():
            if (args.scheduler_home / ".central_sync.pause").exists():
                return "paused"
            if not (args.pg_data_directory / "PG_VERSION").is_file():
                return "runtime_configuration_unavailable"
            return ("low_storage" if min(shutil.disk_usage(args.pg_data_directory).free,
                    shutil.disk_usage(state).free) < 5_000_000_000 else None)
        blocked = guard()
        if blocked:
            report = dict(state=blocked, coverage_verified=False)
        else:
            # The parent scheduler owns its cycle lock. Also fence independently
            # launched option-only runs against one another.
            import fcntl, os, stat
            fd = os.open(state/"options.lock", os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK, 0o600)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
                    raise ValueError("unsafe option lock")
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    report = dict(state="already_running", coverage_verified=False)
                else:
                    identity = from_vault(args.directory, args.port)
                    report = run(identity, args.owner, state, guard=guard,
                                 lookback=args.lookback, limit=args.limit,
                                 budget=args.budget, backfill=args.backfill)
            finally:
                os.close(fd)
    except Exception:
        report = dict(state="private_archive_unavailable", coverage_verified=False)
    finally:
        if identity is not None:
            identity.dispose()
    print(json.dumps(report, sort_keys=True))
    return 0 if report["state"] in ("completed_bounded_cycle","cycle_bounded","sweep_finished",
                                     "deadline_reached","no_reviewed_days","already_running") else 1


if __name__ == "__main__":
    raise SystemExit(main())

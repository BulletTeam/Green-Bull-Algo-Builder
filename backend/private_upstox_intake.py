"""Explicit VPS operator command: one personal Upstox spot or option series and reviewed day.

Credentials never leave the process. This command does not start on a schedule,
promote results into gb_market, or claim Backtest readiness. No legacy fallback.
"""
import argparse
from datetime import date, datetime
import json
from pathlib import Path
import re
from uuid import UUID

import requests
from sqlalchemy import text

from config import INSTR
from broker_vault import decrypt_token
from gb_backend.brokers.upstox import upstox
from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_identity import INDICES
from gb_backend.database.derivative_plans import IST, completed_range, epoch_bounds
from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
from gb_backend.database.pg_identity import from_vault
from gb_backend.database.pg_provision import DEFAULT_DIR
from gb_backend.market_data.chart_sessions import reviewed_calendar_day


def _binding(identity, owner):
    # The operator-only command is never a web endpoint or UUID-taking RPC.
    with identity.paper_worker_workspace(owner) as c:
        row = c.execute(text("""SELECT a.account_id,a.canonical_account_id,v.envelope
            FROM gb_private.routing_preferences r
            JOIN gb_private.broker_accounts a ON (a.owner_id,a.account_id)=(r.owner_id,r.data_account_id)
            JOIN gb_private.broker_credentials v ON (v.owner_id,v.account_id)=(a.owner_id,a.account_id)
            WHERE r.owner_id=:u AND r.data_mode='own' AND a.provider='upstox'
            FOR SHARE OF r,v"""), dict(u=owner)).one_or_none()
        if row is None or identity.broker_key is None:
            return None
        account, subject, envelope = row
        binding = archive.selected_account(c, owner, account)
        token = decrypt_token(identity.broker_key, owner, account, "upstox", bytes(envelope))
        return account, subject, binding, token


def _review(reader, code, day, option=None):
    with reader.transaction() as c:
        row = reviewed_calendar_day(calendar_rows(c, day, day), INDICES[code] if option else INDEX_SEGMENTS[code], day)
    if row["status"] != "open" or not row["source_review"]:
        return None
    # From December 7 expiring NSE index derivatives can stop earlier
    # than the segment. Do not infer a contract-specific session here.
    if option is not None and day == option[0].isoformat() and day >= "2026-12-07":
        return None
    return row["evidence_digest"], row["spans"]


class RejectedToken(Exception):
    pass


def option_identity(code, expiry, key, row):
    """One exact provider contract validation for discovery and intake."""
    if not isinstance(row, dict) or row.get("instrument_key") != key:
        raise ValueError("expired option key mismatch")
    segment = "BSE_FO" if INDICES[code] == "BSE_FNO" else "NSE_FO"
    if (row.get("segment") != segment or row.get("expiry") != expiry.isoformat()
            or row.get("underlying_key", INSTR[code]["key"]) != INSTR[code]["key"]
            or row.get("instrument_type") not in ("CE", "PE")
            or row.get("strike_price") is None or type(row.get("lot_size")) is not int):
        raise ValueError("expired option identity mismatch")
    weekly = row.get("weekly")
    if weekly is not None and type(weekly) is not bool:
        raise ValueError("invalid expired option frequency")
    identity = archive.exact_option_identity(key, code, expiry.isoformat(), row["strike_price"],
                row["instrument_type"], weekly,
                row["lot_size"], row.get("trading_symbol"))
    return identity


def _fetch(token, subject, code, day, *, option=None, session_factory=requests.Session):
    """Pin ownership before calling history. No failed Profile shortcut."""
    with session_factory() as s:
        s.trust_env = False
        s.headers.update({"Authorization": "Bearer " + token, "Accept": "application/json"})

        def query(url):
            status, body = upstox.get(url, session=s)
            if status == 401:
                raise RejectedToken()
            return status, body

        st, body = query("https://api.upstox.com/v2/user/profile")
        data = body.get("data") if isinstance(body, dict) else None
        if st != 200 or not isinstance(data, dict) or data.get("user_id") != subject or data.get("is_active") is not True:
            raise ValueError("provider account proof unavailable")
        if option is None:
            return upstox.fetch_spot_1m(INSTR[code]["key"], day, day, request=query)
        expiry, key = option
        st, contracts = upstox.get_contracts(INSTR[code]["key"], expiry, request=query)
        if st != 200:
            raise ValueError("exact expired option lookup unavailable")
        matches = [x for x in contracts if x.get("instrument_key") == key]
        if len(matches) != 1:
            raise ValueError("exact expired option identity not found")
        identity = option_identity(code, expiry, key, matches[0])
        ok, rows = upstox.fetch_option_1m(key, day, day, request=query)
        if not ok:
            raise ValueError("exact expired option candles unavailable")
        return rows, identity


def validate_scope(owner, code, day, *, option=None, today=None):
    if not isinstance(owner, UUID) or code not in INDEX_SEGMENTS:
        raise ValueError("invalid private archive request")
    target, _ = completed_range(day, day, today)
    if option is not None:
        expiry, key = option
        segment = "BSE_FO" if INDICES[code] == "BSE_FNO" else "NSE_FO"
        if (type(expiry) is not date or not target <= expiry < (today or datetime.now(IST).date())
                or (expiry-target).days > 45 or not isinstance(key, str)
                or not re.fullmatch(segment + r"\|[0-9]{1,20}\|" + expiry.strftime("%d-%m-%Y"), key)):
            raise ValueError("invalid expired option scope")
    return target


def ingest(identity, owner, code, day, *, option=None, fetch=_fetch, today=None, pin=None, resume=False, expected_review=None):
    target = validate_scope(owner, code, day, option=option, today=today)
    with identity.identity.transaction() as c:
        actor = c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active"),
                          dict(u=owner)).scalar_one_or_none()
    if actor != "owner":
        return {"state": "account_unavailable", "coverage_verified": False}
    try:
        selected = _binding(identity, owner)
    except (OSError, ValueError):
        selected = None
    if selected is None:
        return {"state": "account_unavailable", "coverage_verified": False}
    account, subject, binding, token = selected
    if pin is not None and pin != (account, binding):
        return {"state": "account_unavailable", "coverage_verified": False}
    pool = identity.workspaces

    def result(state):
        receipt = archive.status(pool, owner, account)
        return dict(receipt, state=state)

    reviewed = _review(identity.market_reader, code, day, option)
    if reviewed is None:
        return result("calendar_unavailable")
    if expected_review is not None and reviewed != expected_review:
        return result("calendar_changed")
    if resume:
        with pool.workspace(owner) as c:
            unchanged = archive.selected_account(c, owner, account) == binding
            retained = unchanged and c.execute(text("""SELECT EXISTS (
                SELECT 1 FROM gb_private.upstox_minute_batches
                WHERE owner_id=:u AND account_id=:a AND instrument=:code
                  AND trade_day=CAST(:day AS date) AND kind=:kind
                  AND payload->>'calendar_digest'=:witness
                  AND (kind='spot' OR payload->'identity'->>'source_key'=:key))
            """), dict(u=owner,a=account,code=code,day=day,witness=reviewed[0],
                       kind="expired_option" if option else "spot",
                       key=option[1] if option else None)).scalar_one()
        if not unchanged:
            return result("account_unavailable")
        if retained:
            return result("already_stored")
    try:
        if option is None:
            raw, series = fetch(token, subject, code, target), None
        else:
            raw, series = fetch(token, subject, code, target, option=option)
            if series["expiry"] != option[0].isoformat() or series["source_key"] != option[1]:
                raise ValueError("wrong expired option evidence")
    except RejectedToken:
        # HTTP 401 alone is rejection, not proof of known token expiry.
        return result(archive.report_failure(pool, owner, account, binding, "upstox_token_rejected"))
    except (OSError, ValueError, requests.RequestException):
        return result(archive.report_failure(pool, owner, account, binding, "provider_unavailable"))
    finally:
        del token, selected
    if not raw:
        return result(archive.report_failure(pool, owner, account, binding, "provider_empty"))
    try:
        if not isinstance(raw, list) or len(raw) > 1440:
            raise ValueError("invalid candle response")
        lo, hi = epoch_bounds(target, target)
        witness, spans = reviewed
        rows = []
        for source in raw:
            if not isinstance(source, list) or len(source) not in (6, 7):
                raise ValueError("invalid candle shape")
            stamp = datetime.fromisoformat(source[0])
            if stamp.utcoffset() is None or stamp.microsecond or stamp.second:
                raise ValueError("invalid candle time")
            ts = int(stamp.timestamp())
            if not lo <= ts < hi:
                raise ValueError("foreign candle day")
            if any(a <= (ts-lo)//60 < b for a,b in spans):
                rows.append([ts, *source[1:6], source[6] if len(source) == 7 else None])
        rows.sort(key=lambda row: row[0])
        batch = archive.minute_batch(code, day, witness, spans, rows, identity=series, today=today)
    except (ValueError, TypeError, OverflowError):
        return result(archive.report_failure(pool, owner, account, binding, "provider_unavailable"))
    if _review(identity.market_reader, code, day, option) != reviewed:
        return result("calendar_changed")
    with identity.identity.transaction() as c:
        actor = c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active FOR SHARE"),
                          dict(u=owner)).scalar_one_or_none()
        if actor != "owner":
            return {"state": "account_unavailable", "coverage_verified": False}
        return result(archive.publish(pool, owner, account, binding, batch, today=today))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", type=UUID, required=True, help="Exact active installation owner UUID")
    parser.add_argument("--instrument", choices=sorted(INDEX_SEGMENTS), required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--expiry", type=date.fromisoformat)
    parser.add_argument("--contract", help="Exact expired contract key from Upstox; not a credential")
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--port", type=int, default=5433)
    args = parser.parse_args(argv)
    if (args.expiry is None) != (args.contract is None):
        parser.error("--expiry and --contract must be supplied together")
    identity = None
    try:
        completed_range(args.day, args.day)
        identity = from_vault(args.directory, args.port)
        report = ingest(identity, args.owner, args.instrument, args.day,
                        option=(args.expiry, args.contract) if args.expiry else None)
    except Exception:
        # Even an unexpected provider/database exception must not print raw data.
        report = {"state": "private_archive_unavailable", "coverage_verified": False}
    finally:
        if identity is not None:
            identity.dispose()
    print(json.dumps(report, sort_keys=True))
    return 0 if report["state"] in ("stored", "already_stored") else 1


if __name__ == "__main__":
    raise SystemExit(main())

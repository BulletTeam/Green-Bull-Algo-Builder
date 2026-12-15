"""Validation helpers for an isolated owner-private archive replay; no DB or file I/O."""
from datetime import datetime, date
from decimal import Decimal
import re

ACK = {"stored", "upstox_token_expired", "upstox_token_rejected",
       "provider_empty", "provider_unavailable", "archive_conflict"}


def enforce_scope(row, owner, account):
    if row["owner_id"] != owner or row["account_id"] != account:
        raise ValueError("archive owner/account mismatch")


def minute(row, owner, account, archive, expected_calendar_digest, expected_spans):
    enforce_scope(row, owner, account)
    payload = row["payload"]
    day = row["trade_day"].isoformat()
    normalized = archive.minute_batch(row["instrument"], day, expected_calendar_digest,
        expected_spans, payload["rows"], identity=payload["identity"])
    for field in ("instrument", "kind", "series_key"):
        if row[field] != normalized[field]:
            raise ValueError("archive key mismatch")
    if archive.canonical(payload) != archive.canonical(normalized) or row["digest"] != archive.digest(normalized):
        raise ValueError("archive digest mismatch")


def equity(row, owner, account, expected_universe_digest):
    enforce_scope(row, owner, account)
    if (not re.fullmatch(r"IN[A-Z0-9]{9}[0-9]", row["isin"])
            or not re.fullmatch(r"[0-9a-f]{64}", row["universe_digest"])
            or row["universe_digest"] != expected_universe_digest
            or type(row["trade_day"]) is not date or type(row["universe_day"]) is not date
            or type(row["volume"]) is not int or not 0 <= row["volume"] < 2**63):
        raise ValueError("archive equity evidence mismatch")
    op, high, low, close = (row[k] for k in ("open","high","low","close"))
    if not all(type(x) is Decimal and x.is_finite() for x in (op,high,low,close)):
        raise ValueError("invalid equity prices")
    if not 0 < low <= min(op,close) <= max(op,close) <= high < 10**20:
        raise ValueError("invalid equity price order")


def merge_status(existing, incoming):
    for row in (existing, incoming):
        if row is None:
            continue
        attempt, success = row["attempted_at"], row["last_success_at"]
        def aware(stamp):
            return isinstance(stamp, datetime) and stamp.utcoffset() is not None
        if (row["state"] not in ACK or not aware(attempt)
                or success is not None and (not aware(success) or success > attempt)
                or row["state"] == "stored" and success is None):
            raise ValueError("invalid intake timestamps")
    if existing is None:
        return {field:incoming[field] for field in ("state","attempted_at","last_success_at")}
    old, new = existing["attempted_at"], incoming["attempted_at"]
    if old == new and existing["state"] != incoming["state"]:
        raise ValueError("conflicting status at the same timestamp")
    latest = existing if old >= new else incoming
    stamp = max((r["last_success_at"] for r in (existing,incoming) if r["last_success_at"] is not None), default=None)
    return dict(state=latest["state"], attempted_at=latest["attempted_at"], last_success_at=stamp)

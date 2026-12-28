"""Offline diagnostics for a reviewed Upstox cash-index day.

This is a preflight, not the authority producer. It never reads credentials,
contacts a provider, writes an admission pointer, or certifies index prices.
The existing active observer retains its independent admission checks.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
import re
import stat

IST = timezone(timedelta(hours=5, minutes=30))
KEYS = ("NSE_INDEX|Nifty Bank", "NSE_INDEX|Nifty 50")
SPAN = [555, 930]
REST_ENDPOINT = "/v3/historical-candle/intraday/{instrument_key}/minutes/1"
SOURCE_FIELDS = {
    "official_eq_schedule_sha256", "official_eq_calendar_digest",
    "nse_index_identity_sha256", "active_provider_index_catalog_sha256",
}
SESSION_FIELDS = {
    "day", "underlying_key", "status", "spot_segment", "spot_span",
    "spot_evidence_digest", "index_clock_verified",
}
IDENTITY_FIELDS = {
    "day", "underlying_key", "exchange", "segment", "spot_exchange_token",
    "source_sha256", "provider_catalog_sha256", "review_digest",
    "provider_key_verified", "index_identity_verified",
}
BASIS_FIELDS = {
    "kind", "trade_day", "provider", "endpoint", "basis", "session_span",
    "indicative_values_excluded", "source_kind", "source_sha256",
    "instrument_tokens", "reviewed_at",
}
LIMITS = {"review_manifest": 1024, "review": 32768, "basis_receipt": 8192,
          "basis_source": 4 * 1024 * 1024}
HEX = re.compile(r"[0-9a-f]{64}\Z")
TOKEN = re.compile(r"[1-9][0-9]{0,19}\Z")


def _pin(v):
    return isinstance(v, str) and HEX.fullmatch(v) is not None


def _hash(raw):
    return sha256(raw).hexdigest()


def _pairs(items):
    out = {}
    for k, v in items:
        if k in out:
            raise ValueError("duplicate JSON key")
        out[k] = v
    return out


def _bad_constant(_):
    raise ValueError("non-finite JSON constant")


def _json(raw, label, blockers):
    if raw is None:
        blockers.add(label + "_missing")
        return None
    if type(raw) is not bytes or not raw or len(raw) > LIMITS[label]:
        blockers.add(label + "_invalid")
        return None
    try:
        v = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_bad_constant)
    except (ValueError, UnicodeError, RecursionError):
        v = None
    if not isinstance(v, dict):
        blockers.add(label + "_invalid")
        return None
    return v


def _strict_span(v):
    return isinstance(v, list) and len(v) == 2 and all(type(x) is int for x in v) and v == SPAN


def assess(*, trade_day: date, as_of: datetime,
           review_manifest: bytes | None = None, review: bytes | None = None,
           basis_receipt: bytes | None = None, expected_basis_sha256: str | None = None,
           basis_source: bytes | None = None) -> dict:
    """Check exact supplied review inputs. A positive report is not certification.

    The expected basis receipt digest is obtained independently by the operator.
    A digest proves byte identity, not the meaning or truth of the source. The
    separate source content must still be independently reviewed for applicability.
    """
    if type(trade_day) is not date or not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ValueError("explicit trading date and aware clock required")
    now = as_of.astimezone(IST)
    day = trade_day.isoformat()
    blockers = set()
    if now.date() != trade_day:
        blockers.add("requested_trade_day_not_current_ist")
    if trade_day.weekday() >= 5:
        blockers.add("normal_weekday_geometry_unavailable")

    manifest = _json(review_manifest, "review_manifest", blockers)
    draft = _json(review, "review", blockers)
    known_pins = set()
    tokens = {}
    identities = {}
    if manifest is not None:
        if (set(manifest) != {"kind", "trade_day", "review_sha256"} or
                manifest.get("kind") != "reviewed_cash_observer_day_manifest_v1" or
                not _pin(manifest.get("review_sha256"))):
            blockers.add("review_manifest_invalid")
        if manifest.get("trade_day") != day:
            blockers.add("review_manifest_day_mismatch")
        if (type(review) is bytes and 0 < len(review) <= LIMITS['review'] and
                _pin(manifest.get("review_sha256"))):
            if _hash(review) != manifest["review_sha256"]:
                blockers.add("review_digest_mismatch")
            else:
                known_pins.add(manifest["review_sha256"])
    if draft is not None:
        if (set(draft) != {"kind", "trade_day", "source_evidence", "sessions", "indices"} or
                draft.get("kind") != "reviewed_cash_observer_day_v1"):
            blockers.add("review_shape_invalid")
        if draft.get("trade_day") != day:
            blockers.add("review_day_mismatch")
        sources = draft.get("source_evidence")
        if not isinstance(sources, dict):
            sources = {}
        if set(sources) != SOURCE_FIELDS:
            blockers.add("review_source_scope_invalid")
        for field in SOURCE_FIELDS:
            if not _pin(sources.get(field)):
                blockers.add("source_pin_missing_or_invalid:" + field)
        pins = [sources[k] for k in SOURCE_FIELDS if _pin(sources.get(k))]
        if len(set(pins)) != len(pins):
            blockers.add("review_source_pins_not_distinct")
        known_pins.update(pins)

        sessions = draft.get("sessions")
        if not isinstance(sessions, dict):
            sessions = {}
        indices = draft.get("indices")
        if not isinstance(indices, dict):
            indices = {}
        if set(sessions) != set(KEYS) or set(indices) != set(KEYS):
            blockers.add("both_reviewed_index_scopes_required")
        for key in KEYS:
            s = sessions.get(key)
            if not isinstance(s, dict):
                blockers.add("session_review_missing:" + key)
            else:
                if (set(s) != SESSION_FIELDS or s.get("day") != day or
                        s.get("underlying_key") != key or s.get("status") != "open" or
                        s.get("spot_segment") != "NSE_EQ" or not _strict_span(s.get("spot_span"))):
                    blockers.add("session_review_scope_mismatch:" + key)
                if not _pin(s.get("spot_evidence_digest")) or (
                        s.get("spot_evidence_digest") != sources.get("official_eq_calendar_digest")):
                    blockers.add("session_calendar_pin_mismatch:" + key)
                if s.get("index_clock_verified") is not True:
                    blockers.add("reviewed_index_clock_unset:" + key)

            i = indices.get(key)
            if not isinstance(i, dict):
                blockers.add("identity_review_missing:" + key)
                continue
            token = i.get("spot_exchange_token")
            if (set(i) != IDENTITY_FIELDS or i.get("day") != day or
                    i.get("underlying_key") != key or i.get("exchange") != "NSE" or
                    i.get("segment") != "NSE_INDEX" or not isinstance(token, str) or
                    not TOKEN.fullmatch(token) or i.get("provider_key_verified") is not True or
                    i.get("index_identity_verified") is not True):
                blockers.add("identity_review_scope_mismatch:" + key)
            else:
                tokens[key] = token
            ipins = [i.get(x) for x in ("source_sha256", "provider_catalog_sha256", "review_digest")]
            if (not all(_pin(x) for x in ipins) or len(set(x for x in ipins if _pin(x))) != 3 or
                    i.get("source_sha256") != sources.get("nse_index_identity_sha256") or
                    i.get("provider_catalog_sha256") != sources.get("active_provider_index_catalog_sha256")):
                blockers.add("identity_source_pin_mismatch:" + key)
            if _pin(i.get("review_digest")):
                identities[key] = i["review_digest"]
        if len(tokens) == len(KEYS) and len(set(tokens.values())) != len(KEYS):
            blockers.add("index_exchange_tokens_not_distinct")
        if len(identities) == len(KEYS) and len(set(identities.values())) != len(KEYS):
            blockers.add("index_review_pins_not_distinct")
        known_pins.update(identities.values())

    receipt = _json(basis_receipt, "basis_receipt", blockers)
    if not _pin(expected_basis_sha256):
        blockers.add("independent_basis_receipt_pin_missing_or_invalid")
    if basis_source is None:
        blockers.add("basis_source_missing")
    elif type(basis_source) is not bytes or not basis_source or len(basis_source) > LIMITS["basis_source"]:
        blockers.add("basis_source_invalid")
    if receipt is not None:
        proof_pin = _hash(basis_receipt)
        if proof_pin != expected_basis_sha256:
            blockers.add("independent_basis_receipt_digest_mismatch")
        if (set(receipt) != BASIS_FIELDS or receipt.get("kind") != "reviewed_upstox_rest_actual_index_basis_v1" or
                receipt.get("provider") != "upstox" or receipt.get("endpoint") != REST_ENDPOINT or
                receipt.get("basis") != "actual_index_ohlc" or not _strict_span(receipt.get("session_span")) or
                receipt.get("indicative_values_excluded") is not True or receipt.get("source_kind") not in
                ("official_provider_contract", "independent_exact_exchange_reconciliation")):
            blockers.add("independent_rest_index_basis_scope_invalid")
        if receipt.get("trade_day") != day:
            blockers.add("independent_basis_day_mismatch")
        if set(tokens) != set(KEYS) or receipt.get("instrument_tokens") != tokens:
            blockers.add("independent_basis_identity_mismatch")
        try:
            reviewed = datetime.fromisoformat(receipt["reviewed_at"])
            if reviewed.utcoffset() is None or reviewed > now or reviewed.astimezone(IST).date() != trade_day:
                raise ValueError
            # A full same-day exchange reconciliation cannot precede the close.
            if receipt.get("source_kind") == "independent_exact_exchange_reconciliation" and (
                    reviewed.astimezone(IST).hour * 60 + reviewed.astimezone(IST).minute < SPAN[1]):
                blockers.add("same_session_reconciliation_not_completed")
        except (KeyError, ValueError, TypeError):
            blockers.add("independent_basis_review_time_invalid")
        source_pin = receipt.get("source_sha256")
        if not _pin(source_pin) or (type(basis_source) is bytes and
                0 < len(basis_source) <= LIMITS['basis_source'] and _hash(basis_source) != source_pin):
            blockers.add("independent_basis_source_digest_mismatch")
        if _pin(source_pin) and (source_pin in known_pins or proof_pin in known_pins or source_pin == proof_pin):
            blockers.add("independent_basis_pins_not_distinct")
    if any(x.startswith(("basis_", "independent_", "same_session_")) for x in blockers):
        blockers.add("independent_rest_actual_index_basis_unverified")

    return {
        "kind": "upstox_spot_admission_preflight_v1",
        "trade_day": day, "checked_at": now.isoformat(),
        "state": "review_inputs_incomplete" if blockers else "review_inputs_complete",
        "blockers": sorted(blockers), "structural_review_complete": not blockers,
        "index_clock_certified": False, "admission_ready": False,
        "execution_eligible": False, "live_orders_enabled": False, "published": False,
        "pending_runtime_checks": [
            "independent_operator_semantic_review",
            "secure_review_path_and_exact_manifest",
            "fresh_current_NSE_EQ_status_during_normal_session",
            "owner_bound_route_profile_and_completed_minute_guards",
        ],
    }


def _read(path, label):
    if path is None:
        return None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > LIMITS[label]:
                return b""
            return stream.read(LIMITS[label] + 1)
    except FileNotFoundError:
        return None
    except OSError:
        return b""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trade-day", required=True, type=date.fromisoformat)
    p.add_argument("--as-of", type=datetime.fromisoformat)
    for label in LIMITS:
        p.add_argument("--" + label.replace("_", "-"))
    p.add_argument("--expected-basis-sha256")
    a = p.parse_args(argv)
    report = assess(trade_day=a.trade_day, as_of=a.as_of or datetime.now(IST),
                    expected_basis_sha256=a.expected_basis_sha256,
                    **{k: _read(getattr(a, k), k) for k in LIMITS})
    print(json.dumps(report, sort_keys=True))
    return 0 if report["structural_review_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

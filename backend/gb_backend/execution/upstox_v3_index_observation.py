"""Offline screening of an explicitly supplied decoded Upstox V3 index capture.

This is a short observation diagnostic, not a WebSocket client, a candle
builder, a provider/account verifier or an admission authority. It never
reads credentials, connects, writes a receipt, or changes Paper/Live gates.
The caller must independently retain the authenticated original capture,
review the exchange session and actual-index basis, and verify the selected
owner/account binding before any runtime may use the observations.

Protocol references:
https://upstox.com/developer/api-documentation/v3/get-market-data-feed/
https://github.com/upstox/upstox-python/blob/master/examples/websocket/market_data/v3/MarketDataFeedV3.proto

Input is a bounded private JSON export of decoded messages and collector
receive times, not raw Protobuf bytes. The digest identifies only this
export; it cannot authenticate the provider or certify its clock.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
import re
import stat

IST = timezone(timedelta(hours=5, minutes=30))
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
INDEX_KEYS = ("NSE_INDEX|Nifty Bank", "NSE_INDEX|Nifty 50")
SEGMENTS = ("NSE_EQ", "NSE_INDEX")
MAX_CAPTURE_BYTES = 4 * 1024 * 1024
MAX_FRAMES = 512
MAX_STATUS_AGE_MS = 30_000
MAX_TRANSPORT_AGE_MS = 5_000
MAX_TICK_AGE_MS = 5_000
PIN = re.compile(r"[0-9a-f]{64}\Z")
MS = re.compile(r"[1-9][0-9]{12}\Z")


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("nonfinite JSON value")


def _ms(value):
    # Protobuf JSON encodes int64 as decimal strings. Never coerce a float,
    # boolean, partial timestamp, or seconds into milliseconds.
    if type(value) is int:
        value = str(value)
    if type(value) is not str or MS.fullmatch(value) is None:
        raise ValueError("invalid millisecond timestamp")
    return int(value)


def _clock_ms(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("explicit aware observation clock required")
    delta = value.astimezone(timezone.utc) - EPOCH
    return delta.days * 86_400_000 + delta.seconds * 1000 + delta.microseconds // 1000


def _in_session(value, day):
    observed = (EPOCH + timedelta(milliseconds=value)).astimezone(IST)
    minute = observed.hour * 60 + observed.minute
    # This diagnostic intentionally supports nominal weekday continuous cash
    # only. A weekday is not proof of an actual exchange session.
    return observed.date() == day and day.weekday() < 5 and 555 <= minute < 930


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _positive_price(value):
    if type(value) not in (int, float):
        raise ValueError("numeric index LTP required")
    try:
        price = Decimal(str(value))
        if not price.is_finite() or price <= 0:
            raise ValueError("invalid index LTP")
        # Keep exact decoded decimal value (do not round to a strike/tick).
        return str(price)
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError("invalid index LTP") from None


def _status_open(message):
    if message.get("type") != "market_info" or message.get("feeds"):
        return False
    info = message.get("marketInfo")
    if not isinstance(info, dict):
        return False
    status = info.get("segmentStatus")
    if not isinstance(status, dict) or any(status.get(seg) != "NORMAL_OPEN" for seg in SEGMENTS):
        return False
    # The official V3 schema includes separate auction and pre-open state.
    # Reject ambiguous entries rather than inferring NORMAL_OPEN is enough.
    for field in ("casMarketStatus", "preOpenSessionStatus"):
        states = info.get(field, {})
        if not isinstance(states, dict) or any(seg in states for seg in SEGMENTS):
            return False
    return True


def _extract_index(key, feed, current_ms, *, snapshot=False):
    if key not in INDEX_KEYS or not isinstance(feed, dict):
        raise ValueError("unexpected index identity")
    if set(feed) - {"fullFeed", "requestMode"} or feed.get("requestMode", "full_d5") != "full_d5":
        raise ValueError("unexpected feed union or mode")
    full = feed.get("fullFeed")
    if not isinstance(full, dict) or set(full) != {"indexFF"}:
        raise ValueError("index full-feed identity required")
    index = full["indexFF"]
    if not isinstance(index, dict) or set(index) - {"ltpc", "marketOHLC"}:
        raise ValueError("invalid index feed")
    ltpc = index.get("ltpc")
    if not isinstance(ltpc, dict) or not {"ltp", "ltt"} <= set(ltpc):
        raise ValueError("missing LTPC observation")
    # Neither indicative equilibrium price nor expiry settlement VWAP is a
    # substitute for the observed continuous-session index LTP.
    if set(ltpc) - {"ltp", "ltt", "cp", "ltq"}:
        raise ValueError("indicative, settlement or unknown LTPC field")
    timestamp = _ms(ltpc["ltt"])
    if timestamp > current_ms or (not snapshot and current_ms - timestamp > MAX_TICK_AGE_MS):
        raise ValueError("stale or future index observation")
    return timestamp, _positive_price(ltpc["ltp"])


def screen_capture(raw, *, trade_day, as_of, route_review_sha256):
    """Return structural screening only, never a ready or executable result.

    Input envelope:
      {"kind":"upstox_v3_decoded_capture_v1","frames":[
        {"received_at_ms": <epoch-ms>, "message": <decoded map>}, ...
      ]}
    First frame must be fresh market_info, second is deliberately ignored as
    the initial snapshot, and only subsequent live_feed frames can count.
    One captured connection epoch and at most 30s of status age are accepted.
    """
    if type(trade_day) is not date:
        raise ValueError("explicit observation date required")
    as_of_ms = _clock_ms(as_of)
    if type(route_review_sha256) is not str or PIN.fullmatch(route_review_sha256) is None:
        raise ValueError("explicit independently supplied route-review digest required")
    blockers = set()
    accepted = {key: [] for key in INDEX_KEYS}
    duplicates = {key: 0 for key in INDEX_KEYS}
    capture_digest = None
    frames = None
    if type(raw) is not bytes or not raw or len(raw) > MAX_CAPTURE_BYTES:
        blockers.add("capture_size_invalid")
    else:
        capture_digest = sha256(raw).hexdigest()
        try:
            doc = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_invalid_constant)
            if (not isinstance(doc, dict) or set(doc) != {"kind", "frames"}
                    or doc["kind"] != "upstox_v3_decoded_capture_v1"
                    or not isinstance(doc["frames"], list) or not 3 <= len(doc["frames"]) <= MAX_FRAMES):
                raise ValueError("invalid envelope")
            frames = doc["frames"]
        except (ValueError, UnicodeError, RecursionError):
            blockers.add("capture_envelope_invalid")
    if not _in_session(as_of_ms, trade_day):
        blockers.add("requested_clock_outside_nominal_session")

    status_ms = None
    snapshot_baseline = {}
    previous_received = previous_provider = None
    if frames is not None and not blockers:
        for i, frame in enumerate(frames):
            try:
                if not isinstance(frame, dict) or set(frame) != {"received_at_ms", "message"}:
                    raise ValueError("invalid frame")
                received = _ms(frame["received_at_ms"])
                message = frame["message"]
                if not isinstance(message, dict):
                    raise ValueError("invalid decoded message")
                current = _ms(message.get("currentTs"))
                if (not 0 <= received - current <= MAX_TRANSPORT_AGE_MS or received > as_of_ms
                        or not _in_session(received, trade_day) or not _in_session(current, trade_day)
                        or (previous_received is not None and received < previous_received)
                        or (previous_provider is not None and current < previous_provider)):
                    raise ValueError("frame clock outside ordered current capture")
                previous_received, previous_provider = received, current
            except (KeyError, ValueError, TypeError, OverflowError):
                blockers.add("frame_clock_or_shape_invalid")
                break
            if i == 0:
                if not _status_open(message):
                    blockers.add("market_info_not_normal_continuous")
                    break
                status_ms = current
                continue
            if status_ms is None or not 0 <= received - status_ms <= MAX_STATUS_AGE_MS:
                blockers.add("market_info_stale")
                break
            if i == 1:
                if message.get("type") not in ("initial_feed", "live_feed") or not isinstance(message.get("feeds"), dict):
                    blockers.add("initial_snapshot_missing")
                    break
                # The provider's initial snapshot may be delivered as a
                # live_feed frame. Retain only its comparison baseline; a
                # subsequent identical timestamp must not count as new.
                initial = message["feeds"]
                if set(initial) != set(INDEX_KEYS):
                    blockers.add("initial_snapshot_identity_incomplete")
                    break
                try:
                    snapshot_baseline = {key: _extract_index(key, initial[key], current, snapshot=True)
                                         for key in INDEX_KEYS}
                except (ValueError, TypeError, InvalidOperation, OverflowError):
                    blockers.add("initial_snapshot_identity_invalid")
                    break
                continue
            feeds = message.get("feeds")
            if message.get("type") != "live_feed" or "marketInfo" in message or not isinstance(feeds, dict):
                blockers.add("unexpected_connection_epoch_or_status_update")
                break
            if not feeds or set(feeds) - set(INDEX_KEYS):
                blockers.add("unexpected_instrument_scope")
                break
            for key in sorted(feeds):
                try:
                    ltt, price = _extract_index(key, feeds[key], current)
                    if not _in_session(ltt, trade_day):
                        raise ValueError("index LTT outside session")
                    rows = accepted[key]
                    if not rows:
                        initial_ltt, initial_price = snapshot_baseline[key]
                        if ltt < initial_ltt:
                            raise ValueError("index LTT precedes initial snapshot")
                        if ltt == initial_ltt:
                            if Decimal(price) != Decimal(initial_price):
                                raise ValueError("conflicting initial snapshot LTT")
                            duplicates[key] += 1
                            continue
                    if rows:
                        previous = rows[-1]
                        if ltt < previous[0]:
                            raise ValueError("index LTT moved backward")
                        if ltt == previous[0]:
                            if Decimal(price) != Decimal(previous[1]):
                                raise ValueError("conflicting index identity at LTT")
                            duplicates[key] += 1
                            continue
                    rows.append((ltt, price, current, received))
                except (ValueError, TypeError, InvalidOperation, OverflowError):
                    blockers.add("invalid_or_conflicting_index_observation:" + key)
                    break
            if blockers:
                break
        if previous_received is None or not 0 <= as_of_ms - previous_received <= MAX_TRANSPORT_AGE_MS:
            blockers.add("capture_end_not_current_to_requested_clock")

    for key in INDEX_KEYS:
        if not accepted[key]:
            blockers.add("subsequent_index_observation_missing:" + key)
        elif not 0 <= as_of_ms - accepted[key][-1][0] <= MAX_TICK_AGE_MS + MAX_TRANSPORT_AGE_MS:
            blockers.add("final_index_observation_stale:" + key)
    return {
        "kind": "upstox_v3_index_observation_screen_v1",
        "trade_day": trade_day.isoformat(),
        "checked_at": as_of.astimezone(IST).isoformat(),
        "source": "operator_supplied_decoded_upstox_v3_export",
        "decoded_capture_sha256": capture_digest,
        "supplied_route_review_sha256": route_review_sha256,
        "state": "structural_sample_complete" if not blockers else "structural_sample_incomplete",
        "structural_sample_complete": not blockers,
        "blockers": sorted(blockers),
        "indexes": {key: {"distinct_observations": len(accepted[key]), "duplicate_observations": duplicates[key],
                         "observation_sha256": _digest(accepted[key]) if accepted[key] else None,
                         "first_ltt_ms": accepted[key][0][0] if accepted[key] else None,
                         "last_ltt_ms": accepted[key][-1][0] if accepted[key] else None,
                         "last_ltp": accepted[key][-1][1] if accepted[key] else None}
                    for key in INDEX_KEYS},
        "owner_route_verified": False,
        "source_authenticated": False,
        "index_clock_certified": False,
        "complete_minutes_verified": False,
        "admission_ready": False,
        "paper_ready": False,
        "execution_eligible": False,
        "live_orders_enabled": False,
        "published": False,
        "pending_runtime_checks": [
            "authenticate_and_retain_original_provider_frames",
            "verify_current_owner_route_session_and_subscription_identity",
            "independent_actual_index_basis_and_exchange_session_review",
            "completed_minute_source_coverage_and_option_contracts",
        ],
    }


def _read_capture(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_CAPTURE_BYTES:
                return b""
            return stream.read(MAX_CAPTURE_BYTES + 1)
    except OSError:
        return b""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True)
    parser.add_argument("--trade-day", required=True, type=date.fromisoformat)
    parser.add_argument("--as-of", required=True, type=datetime.fromisoformat)
    parser.add_argument("--route-review-sha256", required=True)
    args = parser.parse_args(argv)
    report = screen_capture(_read_capture(args.capture), trade_day=args.trade_day,
                            as_of=args.as_of, route_review_sha256=args.route_review_sha256)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["structural_sample_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

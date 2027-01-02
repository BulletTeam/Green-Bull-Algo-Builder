"""Strict offline wire boundary for captured Upstox V3 index observations.

This intentionally implements only the two-index, full_d5 observation subset
of FeedResponse, not a general Upstox decoder, network client or admission
adapter. Unknown fields, alternate feed branches and duplicate map/oneof
entries fail closed instead of being silently overwritten by protobuf's normal
last-one-wins parsing. The original bytes remain independently digestible.

Wire field numbers and types are from Upstox's official V3 schema:
https://github.com/upstox/upstox-python/blob/master/examples/websocket/market_data/v3/MarketDataFeedV3.proto
The screen still requires separate authentication, session/route review and
actual index basis evidence. No production or Paper/Live gate is touched.
"""
from __future__ import annotations

import base64
import binascii
from hashlib import sha256
import json
from math import isfinite
from struct import unpack

from .upstox_v3_index_observation import (
    INDEX_KEYS, MAX_CAPTURE_BYTES, MAX_FRAMES, _invalid_constant, _pairs,
    screen_capture,
)

MAX_FRAME_BYTES = 64 * 1024
MAX_OHLC_ROWS = 32
MAX_MAP_ENTRIES = 64
MARKET_STATUS = ("PRE_OPEN_START", "PRE_OPEN_END", "NORMAL_OPEN",
                 "NORMAL_CLOSE", "CLOSING_START", "CLOSING_END")
RESPONSE_TYPES = ("initial_feed", "live_feed", "market_info")


def _varint(raw, pos):
    number = 0
    for index in range(10):
        if pos >= len(raw):
            raise ValueError("truncated varint")
        octet = raw[pos]
        pos += 1
        if index == 9 and octet > 1:
            raise ValueError("overflow varint")
        number |= (octet & 127) << (7 * index)
        if octet < 128:
            if index and not octet:
                raise ValueError("noncanonical varint")
            return number, pos
    raise ValueError("overflow varint")


def _fields(raw, schema, repeated=()):
    result = {}
    pos = 0
    while pos < len(raw):
        tag, pos = _varint(raw, pos)
        number, kind = tag >> 3, tag & 7
        if number not in schema or schema[number] != kind:
            raise ValueError("unknown field or wire type")
        if number in result and number not in repeated:
            raise ValueError("duplicate singular field")
        if kind == 0:
            value, pos = _varint(raw, pos)
        elif kind == 1:
            end = pos + 8
            if end > len(raw):
                raise ValueError("truncated double")
            value = unpack("<d", raw[pos:end])[0]
            pos = end
            if not isfinite(value):
                raise ValueError("nonfinite double")
        elif kind == 2:
            length, pos = _varint(raw, pos)
            end = pos + length
            if end > len(raw):
                raise ValueError("truncated message")
            value, pos = raw[pos:end], end
        else:
            raise ValueError("unsupported wire type")
        if number in repeated:
            rows = result.setdefault(number, [])
            if len(rows) >= MAX_MAP_ENTRIES:
                raise ValueError("repeat limit")
            rows.append(value)
        else:
            result[number] = value
    return result


def _int64(value):
    if value >= 1 << 63:
        raise ValueError("negative or overflowing int64")
    return str(value)


def _string(raw):
    value = raw.decode("utf-8", errors="strict")
    if not value or len(value) > 128:
        raise ValueError("invalid text")
    return value


def _map(entries, value_decoder, *, enum_default=None):
    result = {}
    for raw in entries:
        fields = _fields(raw, {1: 2, 2: 0 if enum_default is not None else 2})
        if 1 not in fields:
            raise ValueError("missing map key")
        key = _string(fields[1])
        if key in result:
            raise ValueError("duplicate map key")
        if 2 in fields:
            value = fields[2]
        elif enum_default is not None:
            value = enum_default
        else:
            raise ValueError("missing map value")
        result[key] = value_decoder(value)
    return result


def _enum(number, values):
    if number >= len(values):
        raise ValueError("unknown enum")
    return values[number]


def _status(raw):
    fields = _fields(raw, {1: 2, 2: 0})
    result = {}
    if 1 in fields:
        result["status"] = _string(fields[1])
    if 2 in fields:
        result["updatedTime"] = _int64(fields[2])
    return result


def _market_info(raw):
    fields = _fields(raw, {1: 2, 2: 2, 3: 2, 4: 2}, repeated=(1, 2, 3, 4))
    result = {}
    if 1 in fields:
        result["segmentStatus"] = _map(fields[1],
            lambda value: _enum(value, MARKET_STATUS), enum_default=0)
    for number, key in ((2, "casMarketStatus"), (3, "preOpenSessionStatus"),
                        (4, "expiringIndexStatus")):
        if number in fields:
            result[key] = _map(fields[number], _status)
    return result


def _ltpc(raw):
    # The official LTPC may contain wrappers for auction/settlement prices.
    # For this continuous-index screen their *presence* is an ambiguity, even
    # when a wrapper's default value is zero; never drop them during decoding.
    fields = _fields(raw, {1: 1, 2: 0, 3: 0, 4: 1, 5: 2, 6: 2})
    if 5 in fields or 6 in fields:
        raise ValueError("auction or settlement LTPC present")
    if not {1, 2} <= fields.keys():
        raise ValueError("missing scalar LTP or LTT")
    result = {"ltp": fields[1], "ltt": _int64(fields[2])}
    if 3 in fields:
        result["ltq"] = _int64(fields[3])
    if 4 in fields:
        result["cp"] = fields[4]
    return result


def _ohlc(raw):
    fields = _fields(raw, {1: 2, 2: 1, 3: 1, 4: 1, 5: 1, 6: 0, 7: 0})
    result = {}
    for number, key in ((1, "interval"), (2, "open"), (3, "high"),
                        (4, "low"), (5, "close"), (6, "vol"), (7, "ts")):
        if number in fields:
            value = fields[number]
            result[key] = _string(value) if number == 1 else (
                _int64(value) if number in (6, 7) else value)
    return result


def _feed(raw):
    fields = _fields(raw, {2: 2, 4: 0})
    if set(fields) != {2, 4} or fields[4] != 1:
        raise ValueError("explicit full_d5 feed required")
    full = _fields(fields[2], {2: 2})
    if set(full) != {2}:
        raise ValueError("exclusive indexFF required")
    index = _fields(full[2], {1: 2, 2: 2})
    if 1 not in index:
        raise ValueError("missing index LTPC")
    value = {"ltpc": _ltpc(index[1])}
    if 2 in index:
        bars = _fields(index[2], {1: 2}, repeated=(1,)).get(1, [])
        if len(bars) > MAX_OHLC_ROWS:
            raise ValueError("OHLC limit")
        value["marketOHLC"] = {"ohlc": [_ohlc(row) for row in bars]}
    return {"fullFeed": {"indexFF": value}, "requestMode": "full_d5"}


def decode_index_frame(raw):
    """Decode only the documented market-info/indexFF wire subset offline."""
    if type(raw) is not bytes or not raw or len(raw) > MAX_FRAME_BYTES:
        raise ValueError("invalid original frame size")
    fields = _fields(raw, {1: 0, 2: 2, 3: 0, 4: 2}, repeated=(2,))
    if 3 not in fields:
        raise ValueError("missing currentTs")
    result = {"type": _enum(fields.get(1, 0), RESPONSE_TYPES),
              "currentTs": _int64(fields[3])}
    if 2 in fields:
        result["feeds"] = _map(fields[2], _feed)
        if set(result["feeds"]) - set(INDEX_KEYS):
            raise ValueError("unexpected index identity")
    if 4 in fields:
        result["marketInfo"] = _market_info(fields[4])
    return result


def screen_wire_capture(raw, *, trade_day, as_of, route_review_sha256):
    """Screen an explicit in-memory timestamped base64 wire-frame capture.

    Envelope kind is upstox_v3_wire_capture_v1, frames are objects containing
    received_at_ms and frame_base64. This never authenticates bytes, starts a
    feed, publishes a receipt or permits admission. The decoded and original
    capture SHA256 values, plus ordered raw frame SHA256s, identify precisely
    what was screened. A malformed or incomplete capture remains blocked.
    """
    wire_digest = None
    frame_digests = []
    decoded = b""
    error = "wire_capture_invalid"
    if type(raw) is bytes and 0 < len(raw) <= MAX_CAPTURE_BYTES:
        wire_digest = sha256(raw).hexdigest()
        try:
            envelope = json.loads(raw, object_pairs_hook=_pairs,
                                  parse_constant=_invalid_constant)
            if (not isinstance(envelope, dict) or set(envelope) != {"kind", "frames"}
                    or envelope["kind"] != "upstox_v3_wire_capture_v1"
                    or not isinstance(envelope["frames"], list)
                    or not 3 <= len(envelope["frames"]) <= MAX_FRAMES):
                raise ValueError("invalid wire envelope")
            frames = []
            total = 0
            for frame in envelope["frames"]:
                if (not isinstance(frame, dict)
                        or set(frame) != {"received_at_ms", "frame_base64"}
                        or type(frame["frame_base64"]) is not str
                        or len(frame["frame_base64"]) > 4 * ((MAX_FRAME_BYTES + 2) // 3)):
                    raise ValueError("invalid wire frame envelope")
                wire = base64.b64decode(frame["frame_base64"], validate=True)
                if base64.b64encode(wire).decode("ascii") != frame["frame_base64"]:
                    raise ValueError("noncanonical base64")
                total += len(wire)
                if total > MAX_CAPTURE_BYTES:
                    raise ValueError("total wire bytes exceeded")
                message = decode_index_frame(wire)
                frame_digests.append(sha256(wire).hexdigest())
                frames.append({"received_at_ms": frame["received_at_ms"], "message": message})
            decoded = json.dumps({"kind": "upstox_v3_decoded_capture_v1", "frames": frames},
                                 sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            error = None
        except (ValueError, TypeError, OverflowError, UnicodeError,
                binascii.Error, RecursionError):
            frame_digests = []
    report = screen_capture(decoded, trade_day=trade_day, as_of=as_of,
                            route_review_sha256=route_review_sha256)
    report["kind"] = "upstox_v3_wire_observation_screen_v1"
    report["source"] = "operator_supplied_upstox_v3_wire_export"
    report["wire_capture_sha256"] = wire_digest
    report["wire_frame_sha256"] = frame_digests
    report["wire_decoded"] = error is None
    if error is not None:
        report["blockers"] = sorted(set(report["blockers"]) | {error})
    return report

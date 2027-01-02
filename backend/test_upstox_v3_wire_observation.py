"""Offline wire fixtures follow the official V3 field numbers; no provider capture."""
import base64
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from struct import pack
import unittest

from gb_backend.execution.upstox_v3_index_observation import INDEX_KEYS
from gb_backend.execution.upstox_v3_wire_observation import (
    MAX_FRAME_BYTES, decode_index_frame, screen_wire_capture,
)

IST = timezone(timedelta(hours=5, minutes=30))
DAY = date(2027, 1, 4)
START = datetime(2027, 1, 4, 9, 16, tzinfo=IST)
T0 = int(START.timestamp()) * 1000
PIN = "a" * 64


def vi(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def vfield(number, value):
    return vi(number << 3) + vi(value)


def dfield(number, value):
    return vi((number << 3) | 1) + pack("<d", value)


def mfield(number, payload):
    return vi((number << 3) | 2) + vi(len(payload)) + payload


def map_entry(outer, key, value, *, enum=False):
    return mfield(outer, mfield(1, key.encode()) +
                  (vfield(2, value) if enum else mfield(2, value)))


def status(ts):
    info = b"".join(map_entry(1, key, 2, enum=True)
                    for key in ("NSE_EQ", "NSE_INDEX"))
    return vfield(1, 2) + vfield(3, ts) + mfield(4, info)


def feed(price, ts, *, extra_ltpc=b"", full_extra=b"", feed_extra=b"", mode=1):
    ltpc = dfield(1, price) + vfield(2, ts) + dfield(4, price - 3)
    index = mfield(1, ltpc + extra_ltpc)
    full = mfield(2, index) + full_extra
    return mfield(2, full) + vfield(4, mode) + feed_extra


def index_frame(ts, *, initial=False, first=None, second=None, extra=b""):
    first = feed(40000.25, ts) if first is None else first
    second = feed(24000.5, ts) if second is None else second
    # proto3 initial_feed = 0 is naturally absent in encoded bytes.
    return ((b"" if initial else vfield(1, 1)) +
            map_entry(2, INDEX_KEYS[0], first) +
            map_entry(2, INDEX_KEYS[1], second) + vfield(3, ts) + extra)


def bundle(frames):
    return json.dumps({"kind": "upstox_v3_wire_capture_v1", "frames": [
        {"received_at_ms": T0 + i * 1000 + 100,
         "frame_base64": base64.b64encode(raw).decode("ascii")}
        for i, raw in enumerate(frames)
    ]}, separators=(",", ":")).encode()


def good_frames():
    return (status(T0), index_frame(T0 + 1000, initial=True),
            index_frame(T0 + 2000, first=feed(40001.25, T0+2000),
                        second=feed(24001.5, T0+2000)))


def screen(raw, *, as_of=None):
    return screen_wire_capture(raw, trade_day=DAY,
                               as_of=as_of or START + timedelta(seconds=2.2),
                               route_review_sha256=PIN)


class UpstoxV3WireObservationTests(unittest.TestCase):
    def test_independent_literal_frame(self):
        # Literal wire encoding independently derived from FeedResponse.
        # type market_info field 1=2, currentTs field 3=1,
        # marketInfo field 4 contains segmentStatus map field 1,
        # map key field 1="NSE_EQ", enum field 2 NORMAL_OPEN=2.
        wire = bytes.fromhex("08021801220c0a0a0a064e53455f45511002")
        self.assertEqual(decode_index_frame(wire), {
            "type": "market_info", "currentTs": "1",
            "marketInfo": {"segmentStatus": {"NSE_EQ": "NORMAL_OPEN"}},
        })

    def test_original_digest_and_decoded_screen(self):
        frames = good_frames()
        raw = bundle(frames)
        report = screen(raw)
        self.assertTrue(report["wire_decoded"])
        self.assertTrue(report["structural_sample_complete"])
        self.assertEqual(report["blockers"], [])
        self.assertEqual(report["wire_capture_sha256"], sha256(raw).hexdigest())
        self.assertEqual(report["wire_frame_sha256"], [sha256(f).hexdigest() for f in frames])
        self.assertEqual(report["indexes"][INDEX_KEYS[0]]["last_ltp"], "40001.25")
        self.assertEqual(report["indexes"][INDEX_KEYS[1]]["last_ltp"], "24001.5")
        for key in ("owner_route_verified", "source_authenticated", "index_clock_certified",
                    "complete_minutes_verified", "admission_ready", "paper_ready",
                    "execution_eligible", "live_orders_enabled", "published"):
            self.assertFalse(report[key], key)

    def test_initial_proto3_default_and_valid_ohlc(self):
        ts = T0 + 1000
        entry = mfield(1, b"I1") + dfield(2, 40000.0) + dfield(3, 40001.0)
        index = mfield(1, dfield(1, 40000.25) + vfield(2, ts))
        index += mfield(2, mfield(1, entry))
        actual = mfield(2, mfield(2, index)) + vfield(4, 1)
        frame = index_frame(ts, initial=True, first=actual)
        result = decode_index_frame(frame)
        self.assertEqual(result["type"], "initial_feed")
        self.assertEqual(result["feeds"][INDEX_KEYS[0]]["fullFeed"]["indexFF"]["marketOHLC"],
                         {"ohlc": [{"interval": "I1", "open": 40000.0, "high": 40001.0}]})

    def test_duplicate_maps_and_oneofs_never_last_wins(self):
        ts = T0 + 2000
        for bad in (
            index_frame(ts, extra=map_entry(2, INDEX_KEYS[0], feed(39999.0, ts))),
            index_frame(ts, first=feed(40000.0, ts, full_extra=mfield(1, b""))),
            index_frame(ts, first=feed(40000.0, ts, full_extra=mfield(2, b""))),
            index_frame(ts, first=feed(40000.0, ts, feed_extra=mfield(1, b""))),
            status(ts) + mfield(4, b""),
            vfield(1, 2) + vfield(3, ts) + mfield(4,
                map_entry(1, "NSE_EQ", 3, enum=True) +
                map_entry(1, "NSE_EQ", 2, enum=True)),
        ):
            with self.subTest(payload=bad.hex()[:30]):
                with self.assertRaises(ValueError):
                    decode_index_frame(bad)

    def test_auction_settlement_wrapper_and_wrong_mode(self):
        ts = T0 + 2000
        for bad_feed in (
            feed(40000.0, ts, extra_ltpc=mfield(5, b"")),
            feed(40000.0, ts, extra_ltpc=mfield(6, dfield(1, 40011.0))),
            feed(40000.0, ts, mode=0),
            feed(40000.0, ts, mode=3),
            feed(40000.0, ts, extra_ltpc=vfield(2, ts)),
        ):
            with self.subTest(payload=bad_feed.hex()[:30]):
                with self.assertRaises(ValueError):
                    decode_index_frame(index_frame(ts, first=bad_feed))

    def test_wire_malformed_unknown_values_and_size(self):
        ts = T0 + 2000
        for bad in (
            b"", b"\x08\x80", b"\x08" + b"\xff" * 10, b"\x08\x81\x00",
            vfield(1, 5) + vfield(3, ts), index_frame(ts)[:-1],
            index_frame(ts, extra=vfield(5, 1)), b"x" * (MAX_FRAME_BYTES + 1),
            index_frame(ts, first=feed(float("nan"), ts)),
            index_frame(ts, first=feed(40000.0, ts, extra_ltpc=vfield(3, 1 << 63))),
        ):
            with self.subTest(length=len(bad)):
                with self.assertRaises(ValueError):
                    decode_index_frame(bad)

    def test_bad_original_frame_remains_blocked_with_hash(self):
        raw = bundle((*good_frames()[:2], b"\x08\x80"))
        report = screen(raw)
        self.assertFalse(report["wire_decoded"])
        self.assertFalse(report["structural_sample_complete"])
        self.assertFalse(report["admission_ready"])
        self.assertEqual(report["wire_capture_sha256"], sha256(raw).hexdigest())
        self.assertEqual(report["wire_frame_sha256"], [])
        self.assertIn("wire_capture_invalid", report["blockers"])

    def test_wire_success_not_screen_success_replay_and_stale(self):
        frames = (*good_frames()[:2], index_frame(T0+2000,
                  first=feed(40000.25, T0+1000), second=feed(24000.5, T0+1000)))
        replay = screen(bundle(frames))
        self.assertTrue(replay["wire_decoded"])
        self.assertFalse(replay["structural_sample_complete"])
        self.assertFalse(replay["paper_ready"])
        stale = screen(bundle(good_frames()), as_of=START+timedelta(seconds=20))
        self.assertTrue(stale["wire_decoded"])
        self.assertFalse(stale["structural_sample_complete"])
        self.assertFalse(stale["execution_eligible"])

    def test_base64_duplicate_envelope_and_frame_bound(self):
        original = json.loads(bundle(good_frames()))
        original["frames"][0]["frame_base64"] += "\n"
        oversized = json.loads(bundle(good_frames()))
        oversized["frames"][0]["frame_base64"] = base64.b64encode(
            b"x" * (MAX_FRAME_BYTES + 1)).decode()
        duplicate = b'{"kind":"upstox_v3_wire_capture_v1","kind":"wrong","frames":[]}'
        for raw in (json.dumps(original).encode(), json.dumps(oversized).encode(), duplicate):
            report = screen(raw)
            self.assertFalse(report["wire_decoded"])
            self.assertFalse(report["execution_eligible"])


if __name__ == "__main__":
    unittest.main()

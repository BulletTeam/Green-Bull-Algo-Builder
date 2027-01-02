"""Synthetic offline examples only: no provider, credential, DB or activation."""
from copy import deepcopy
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import unittest

from gb_backend.execution.upstox_v3_index_observation import (
    INDEX_KEYS, IST, EPOCH, MAX_CAPTURE_BYTES, screen_capture,
)


DAY = date(2027, 1, 4)
START = datetime(2027, 1, 4, 9, 15, tzinfo=IST)
T = int((START - EPOCH) // timedelta(milliseconds=1))
PIN = "a" * 64


def feed(t, price):
    return {"fullFeed": {"indexFF": {"ltpc": {"ltt": str(t), "ltp": price, "cp": 12000}}}, "requestMode": "full_d5"}


def frame(current, message):
    return {"received_at_ms": current + 100, "message": {"currentTs": str(current), **message}}


def capture():
    return {"kind": "upstox_v3_decoded_capture_v1", "frames": [
        frame(T, {"type": "market_info", "marketInfo": {"segmentStatus": {"NSE_EQ": "NORMAL_OPEN", "NSE_INDEX": "NORMAL_OPEN"}}}),
        frame(T + 1000, {"type": "live_feed", "feeds": {k: feed(T, 1) for k in INDEX_KEYS}}),
        frame(T + 2000, {"type": "live_feed", "feeds": {
            INDEX_KEYS[0]: feed(T + 1900, 40001.25), INDEX_KEYS[1]: feed(T + 1950, 23004.5)}}),
        frame(T + 3000, {"type": "live_feed", "feeds": {
            INDEX_KEYS[0]: feed(T + 2900, 40002.25), INDEX_KEYS[1]: feed(T + 2950, 23006.5)}}),
    ]}


def evaluate(data=None, *, as_of=START + timedelta(seconds=4), day=DAY):
    raw = json.dumps(capture() if data is None else data).encode()
    return screen_capture(raw, trade_day=day, as_of=as_of, route_review_sha256=PIN)


class V3IndexObservationTests(unittest.TestCase):
    def test_both_exact_indexes_but_never_admission(self):
        data = capture()
        r = evaluate(data)
        self.assertTrue(r["structural_sample_complete"])
        self.assertEqual(r["decoded_capture_sha256"], sha256(json.dumps(data).encode()).hexdigest())
        self.assertEqual([r["indexes"][k]["distinct_observations"] for k in INDEX_KEYS], [2, 2])
        self.assertEqual(r["indexes"][INDEX_KEYS[0]]["first_ltt_ms"], T + 1900)
        for key in ("owner_route_verified", "source_authenticated", "index_clock_certified",
                    "complete_minutes_verified", "admission_ready", "paper_ready",
                    "execution_eligible", "live_orders_enabled", "published"):
            self.assertIs(r[key], False)
        self.assertEqual(r["supplied_route_review_sha256"], PIN)

    def test_snapshot_replay_cannot_count_as_new_index_observation(self):
        data = capture()
        for update in data["frames"][2:]:
            update["message"]["feeds"] = deepcopy(data["frames"][1]["message"]["feeds"])
        r = evaluate(data)
        self.assertFalse(r["structural_sample_complete"])
        self.assertEqual([r["indexes"][k]["distinct_observations"] for k in INDEX_KEYS], [0, 0])
        self.assertEqual([r["indexes"][k]["duplicate_observations"] for k in INDEX_KEYS], [2, 2])

    def test_no_snapshot_substitution_or_wrong_key(self):
        data = capture()
        for frame_ in data["frames"][2:]:
            frame_["message"]["feeds"].pop(INDEX_KEYS[1])
        self.assertIn("subsequent_index_observation_missing:" + INDEX_KEYS[1], evaluate(data)["blockers"])
        data["frames"][2]["message"]["feeds"]["BSE_INDEX|SENSEX"] = feed(T + 1950, 100)
        self.assertIn("unexpected_instrument_scope", evaluate(data)["blockers"])

    def test_auction_or_indicative_or_settlement_is_never_ltp(self):
        data = capture()
        data["frames"][0]["message"]["marketInfo"]["casMarketStatus"] = {"NSE_EQ":{"status": "CAS_LM_START"}}
        self.assertIn("market_info_not_normal_continuous", evaluate(data)["blockers"])
        for field in ("iep", "ctsVwap"):
            data = capture()
            data["frames"][2]["message"]["feeds"][INDEX_KEYS[0]]["fullFeed"]["indexFF"]["ltpc"][field] = 99999
            self.assertIn("invalid_or_conflicting_index_observation:" + INDEX_KEYS[0], evaluate(data)["blockers"])
        data = capture()
        data["frames"][0]["message"]["marketInfo"]["segmentStatus"]["NSE_EQ"] = "PRE_OPEN_END"
        self.assertIn("market_info_not_normal_continuous", evaluate(data)["blockers"])

    def test_malformed_or_stale_and_future_times(self):
        for timestamp in (True, 0, T // 1000, str(T + 20_000), str(T - 1), T + 1800.1):
            data = capture()
            data["frames"][2]["message"]["feeds"][INDEX_KEYS[0]]["fullFeed"]["indexFF"]["ltpc"]["ltt"] = timestamp
            self.assertFalse(evaluate(data)["structural_sample_complete"], timestamp)
        data = capture()
        data["frames"][2]["message"]["currentTs"] = str(T + 3000)
        self.assertIn("frame_clock_or_shape_invalid", evaluate(data)["blockers"])
        self.assertIn("capture_end_not_current_to_requested_clock",
                      evaluate(as_of=START + timedelta(seconds=90))["blockers"])

    def test_reject_wrong_union_and_bad_price(self):
        for price in (True, 0, -1, "1234", None):
            data = capture()
            data["frames"][2]["message"]["feeds"][INDEX_KEYS[0]] = feed(T + 1900, price)
            self.assertFalse(evaluate(data)["structural_sample_complete"], price)
        data = capture()
        data["frames"][2]["message"]["feeds"][INDEX_KEYS[0]] = {"fullFeed":{"marketFF":{"ltpc":{"ltp":123,"ltt": str(T+1900)}}}}
        self.assertFalse(evaluate(data)["structural_sample_complete"])

    def test_duplicate_and_conflicting_observation(self):
        data = capture()
        data["frames"][3]["message"]["feeds"][INDEX_KEYS[0]] = deepcopy(data["frames"][2]["message"]["feeds"][INDEX_KEYS[0]])
        r = evaluate(data)
        self.assertTrue(r["structural_sample_complete"])
        self.assertEqual(r["indexes"][INDEX_KEYS[0]]["distinct_observations"], 1)
        self.assertEqual(r["indexes"][INDEX_KEYS[0]]["duplicate_observations"], 1)
        data["frames"][3]["message"]["feeds"][INDEX_KEYS[0]]["fullFeed"]["indexFF"]["ltpc"]["ltp"] += 1
        self.assertIn("invalid_or_conflicting_index_observation:" + INDEX_KEYS[0], evaluate(data)["blockers"])

    def test_status_age_order_and_new_epoch_fail(self):
        data = capture()
        data["frames"][3]["received_at_ms"] = T + 31000
        data["frames"][3]["message"]["currentTs"] = str(T + 30900)
        self.assertIn("market_info_stale", evaluate(data, as_of=START+timedelta(seconds=32))["blockers"])
        data = capture()
        data["frames"][3]["message"]["type"] = "market_info"
        self.assertIn("unexpected_connection_epoch_or_status_update", evaluate(data)["blockers"])
        data = capture()
        data["frames"][3]["received_at_ms"] = T + 1200
        self.assertIn("frame_clock_or_shape_invalid", evaluate(data)["blockers"])

    def test_session_date_and_strict_json_budget(self):
        self.assertFalse(evaluate(day=DAY + timedelta(days=1))["structural_sample_complete"])
        for raw in (b'{"kind":"one","kind":"two"}', b'NaN', b'{}', b' ' * (MAX_CAPTURE_BYTES + 1)):
            r = screen_capture(raw, trade_day=DAY, as_of=START+timedelta(seconds=4), route_review_sha256=PIN)
            self.assertFalse(r["structural_sample_complete"])
            self.assertIs(r["published"], False)
        with self.assertRaises(ValueError):
            screen_capture(b"{}", trade_day=DAY, as_of=START.replace(tzinfo=None), route_review_sha256=PIN)
        with self.assertRaises(ValueError):
            screen_capture(b"{}", trade_day=DAY, as_of=START, route_review_sha256="unreviewed")


if __name__ == "__main__":
    unittest.main()

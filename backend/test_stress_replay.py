"""Replay/stress acceptance for GB-15-06 and the alert-only/blocking gate of GB-15-04.
Offline fixtures: detection latency, false positives, gap/halt/stale handling and
Paper/Live policy parity. Observed-price evidence only; never a live crash claim."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from gb_backend.reliability.stress import evaluate, evaluate_snapshot, replay
from gb_backend.reliability.stress import stress_gate

IST = ZoneInfo("Asia/Kolkata")
BASE = int(datetime(2026, 12, 4, 9, 15, tzinfo=IST).timestamp() * 1000)
MIN = 60000


def bar(i, o, c, gap=0):
    return dict(start_ms=BASE + (i + gap) * MIN, open=str(o), close=str(c),
                high=str(max(o, c)), low=str(min(o, c)), source="fixture", segment="nse_cm", token="1")


def series(prices, gap_at=None, gap=0):
    rows, prev = [], prices[0]
    for i, p in enumerate(prices):
        rows.append(bar(i, prev, p, gap if gap_at is not None and i >= gap_at else 0))
        prev = p
    return rows


def first_event_minute(rows, state):
    out = replay(rows)
    for i in range(len(rows)):
        if evaluate(rows[max(0, i - 4):i + 1])["state"] == state:
            return i
    return None


class ReplayMetrics(unittest.TestCase):
    def test_flat_market_has_zero_false_positives(self):
        r = replay(series([100.0] * 120))
        self.assertEqual(r["counts"]["warning"] + r["counts"]["critical"], 0)
        self.assertEqual(r["events"], [])

    def test_slow_drift_inside_threshold_is_not_alerted(self):
        r = replay(series([100 - 0.02 * i for i in range(60)]))
        self.assertEqual(r["counts"]["critical"], 0)

    def test_flash_crash_detected_within_one_bucket(self):
        prices = [100.0] * 20 + [97.0] + [97.0] * 10     # -3% in a single minute at index 20
        rows = series(prices)
        latency = first_event_minute(rows, "critical") - 20
        self.assertEqual(latency, 0)                     # detected in the crash minute itself
        r = replay(rows)
        self.assertGreaterEqual(r["counts"]["critical"], 1)
        self.assertTrue(all(e["direction"] == "down" for e in r["events"] if e["state"] == "critical"))

    def test_gradual_crash_detected_by_five_minute_window(self):
        prices = [100.0] * 10 + [100 - 0.5 * k for k in range(1, 9)] + [96.0] * 5
        rows = series(prices)
        minute = first_event_minute(rows, "critical")
        self.assertIsNotNone(minute)
        self.assertLessEqual(minute - 10, 5)             # within the 5-minute window length

    def test_upward_flash_move_reported_with_direction(self):
        rows = series([100.0] * 10 + [103.0])
        e = replay(rows)["events"][-1]
        self.assertEqual((e["state"], e["direction"]), ("critical", "up"))

    def test_gap_halt_or_stale_feed_is_unavailable_not_a_crash_alert(self):
        rows = series([100.0] * 8 + [90.0], gap_at=8, gap=7)   # 7-minute silence then a big print
        r = evaluate(rows[-2:])
        self.assertEqual(r["windows"][0]["state"], "critical")  # 1-minute bucket itself is real
        five = [w for w in r["windows"] if w["minutes"] == 5][0]
        self.assertEqual(five["state"], "unavailable")          # gapped 5-minute window refused
        self.assertFalse(r["coverage_verified"])

    def test_replay_is_never_live_or_execution_eligible_and_bounded(self):
        r = replay(series([100.0] * 600))
        self.assertEqual(r["samples"], 480)
        self.assertFalse(r["live"])
        self.assertFalse(r["execution_eligible"])
        self.assertEqual(r["policy"], "historical_replay_only")
        self.assertLessEqual(len(r["events"]), 50)

    def test_outside_session_and_invalid_data_unavailable(self):
        late = dict(bar(0, 100, 90), start_ms=int(datetime(2026, 12, 4, 20, 0, tzinfo=IST).timestamp() * 1000))
        self.assertEqual(evaluate([late])["state"], "unavailable")
        self.assertEqual(evaluate([bar(0, 0, 0)])["state"], "unavailable")

    def test_stale_or_unverified_snapshots_are_refused(self):
        self.assertEqual(evaluate_snapshot(None)["state"], "unavailable")
        snap = dict(state="receiving", interval_seconds=60,
                    chart=dict(current=None, closed=[], generation=1, execution_eligible=False))
        self.assertEqual(evaluate_snapshot(snap)["reason"], "stale_or_missing_observation")
        snap["chart"] = dict(current=bar(0, 100, 97), closed=[], generation=1, execution_eligible=True)
        self.assertEqual(evaluate_snapshot(snap)["reason"], "unverified_observation_scope")


class PolicyGate(unittest.TestCase):
    def test_default_is_alert_only_and_never_blocks(self):
        for ev in (None, "warning", "critical"):
            self.assertEqual(stress_gate(None, ev)["blockers"], [])
        self.assertEqual(stress_gate(None, "critical")["action"], "alert_only")
        self.assertEqual(stress_gate(None, None)["state"], "unavailable")

    def test_opted_in_gate_blocks_critical_or_unavailable_evidence(self):
        policy = dict(mode="block_new_orders", authorized=True)
        self.assertEqual(stress_gate(policy, "critical")["blockers"], ["stress_protection_block"])
        self.assertEqual(stress_gate(policy, "critical")["action"], "block")
        self.assertEqual(stress_gate(policy, "warning")["blockers"], [])
        self.assertEqual(stress_gate(policy, None)["blockers"], ["stress_evidence_unavailable"])
        unauth = dict(mode="block_new_orders", authorized=False)
        r = stress_gate(unauth, "critical")
        self.assertEqual((r["blockers"], r["note"]), ([], "policy_not_authorized"))

    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError):
            stress_gate(dict(mode="close_all", authorized=True), "critical")

    def test_paper_and_live_get_identical_decisions(self):
        # The gate has no mode input at all: one function, one decision for both adapters.
        import inspect
        self.assertEqual(list(inspect.signature(stress_gate).parameters), ["policy", "evidence"])
        policy = dict(mode="block_new_orders", authorized=True)
        self.assertEqual(stress_gate(policy, "critical"), stress_gate(dict(policy), "critical"))


if __name__ == "__main__":
    unittest.main()

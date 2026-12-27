"""Saved synthetic configuration through the actual Builder job boundary.

The fixture is deliberately limited to 60 synthetic sessions; it is not
owner CE500, exchange coverage, Strategy Library persistence or Live proof.
"""
import copy
import hashlib
import json
import time
import unittest
from unittest.mock import patch

from builder.tests import test_advisor_apply_parity as fixture_module

gb = fixture_module.gb


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


class BuilderBacktestAdvisorAcceptance(unittest.TestCase):
    def setUp(self):
        self.D, raw, self.opts = fixture_module.AdvisorApplyParityTests().fixture()
        raw["general"]["fresh"] = False
        raw["cases"][0].update(
            name="Synthetic grouped CE", trigger="cond",
            entry_start="09:20", entry_end="09:20",
            entry=[
                gb.slot("close", "above", "number", 99),
                dict(gb.slot("close", "above", "number", 200, join="OR"), group_open=1),
                dict(gb.slot("close", "below", "number", 0), group_close=1),
            ],
        )
        for scope in (
            patch.object(gb, "BASE_TF", 1),
            patch.dict(gb.DATA, {"D": self.D, "src": {"inst": "BN", "mode": "synthetic_fixture"}}),
            patch.dict(gb.JOBS, {}, clear=True),
        ):
            scope.start()
            self.addCleanup(scope.stop)
        # Immutable, canonical normalized synthetic saved revision; no storage or provider.
        self.saved = canonical(gb.norm_settings(raw))
        self.saved_sha = hashlib.sha256(self.saved.encode()).hexdigest()

    def job(self, kind, settings, opts=None):
        jid = gb.start_job(kind, {"settings": settings, "opts": opts or {}})
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            job = gb.JOBS[jid]
            if job["status"] in ("done", "error"):
                # Wait for the worker to release RUN_LOCK before resetting fixture globals.
                with gb.RUN_LOCK:
                    self.assertEqual(job["status"], "done", job.get("error"))
                    return job["result"]
            time.sleep(.01)
        self.fail("synthetic Builder job did not finish")

    def assert_metrics(self, result, predicted):
        for split in ("all", "train", "test"):
            for field in ("n", "net", "dd", "pf"):
                self.assertEqual(result[split][field], predicted[split][field], (split, field))

    def test_saved_grouped_strategy_report_and_replay(self):
        saved = json.loads(self.saved)
        baseline = self.job("run", saved)
        self.assertEqual((baseline["stats"]["all"]["n"], baseline["stats"]["all"]["net"]), (60, -2550))
        receipt = baseline["report"]
        self.assertEqual(receipt["settings_sha256"], self.saved_sha)
        self.assertEqual(receipt["settings"], saved)
        self.assertEqual(receipt["archive"]["dataset_sha256"], gb.replay_dataset_digest(self.D))
        self.assertFalse(receipt["coverage_certified"])
        self.assertFalse(receipt["live_certified"])
        replay = self.job("run", receipt["settings"])
        self.assertEqual(replay["trades"], baseline["trades"])
        self.assertEqual(replay["stats"], baseline["stats"])
        self.assertEqual(replay["report"], receipt)
        flat = copy.deepcopy(saved)
        for row in flat["cases"][0]["entry"]:
            row.pop("group_open", None)
            row.pop("group_close", None)
        different = self.job("run", flat)
        self.assertEqual(different["stats"]["all"]["n"], 0)
        self.assertNotEqual(different["report"]["settings_sha256"], receipt["settings_sha256"])

    def test_grouped_exit_and_report_privacy(self):
        saved = json.loads(self.saved)
        saved["cases"][0]["exit"] = [
            gb.slot("close", "above", "number", 99),
            dict(gb.slot("close", "above", "number", 200, join="OR"), group_open=1),
            dict(gb.slot("close", "below", "number", 0), group_close=1),
        ]
        # Non-engine payload keys may not leak through the whitelist.
        saved["cases"][0]["exit"][0]["token"] = "synthetic-secret"
        baseline = self.job("run", saved)
        receipt = baseline["report"]
        self.assertNotIn("synthetic-secret", canonical(receipt))
        self.assertEqual(receipt["settings"]["cases"][0]["exit"][1]["group_open"], 1)
        self.assertEqual(receipt["settings"]["cases"][0]["exit"][2]["group_close"], 1)
        replay = self.job("run", receipt["settings"])
        self.assertEqual(replay["trades"], baseline["trades"])
        self.assertEqual(replay["stats"], baseline["stats"])

    def test_actual_advisor_jobs_and_apply_replay_match_all_profiles(self):
        baseline = self.job("run", json.loads(self.saved))
        advised = self.job("advise_v4", json.loads(self.saved), self.opts)
        self.assertFalse(advised["execution_eligible"])
        self.assert_metrics(baseline["stats"], advised["base"])
        self.assertEqual({p["key"] for p in advised["profiles"]}, {"safe", "bal", "agg"})
        for profile in advised["profiles"]:
            applied = json.loads(self.saved)
            for mutation in profile["apply"]:
                gb.set_path(applied, mutation["path"], mutation["value"])
            rerun = self.job("run", applied)
            self.assert_metrics(rerun["stats"], profile["pack"])
            self.assertEqual((rerun["stats"]["all"]["n"], rerun["stats"]["all"]["net"],
                              rerun["stats"]["all"]["dd"]), (60, 3000, 0))
            self.assertEqual(rerun["report"]["settings"]["cases"][0]["tp"], {"mode":"pct", "val":20})
            self.assertEqual(applied["general"], json.loads(self.saved)["general"])
            replay = self.job("run", rerun["report"]["settings"])
            self.assertEqual(replay["trades"], rerun["trades"])
            self.assertEqual(replay["stats"], rerun["stats"])
        for _ in range(9):
            repeat = self.job("advise_v4", json.loads(self.saved), self.opts)
            self.assertEqual(repeat["profiles"], advised["profiles"])
            self.assertEqual(repeat["apply"], advised["apply"])
            self.assertEqual(repeat["base"], advised["base"])
            self.assertFalse(repeat["execution_eligible"])


if __name__ == "__main__":
    unittest.main()

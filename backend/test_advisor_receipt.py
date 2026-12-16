from copy import deepcopy
from hashlib import sha256
import json
import unittest
from uuid import uuid4

from gb_backend.strategy.advisor_receipt import project_advisor_profiles


class AdvisorReceiptTest(unittest.TestCase):
    def setUp(self):
        self.owner = uuid4()
        self.saved = dict(strategy_id=str(uuid4()), snapshot_hash="a" * 64, instrument="BN",
                          settings=dict(general={}, cases=[dict(on=True, time_stop=60)], ind={}))
        self.dataset = dict(state="stored_history", calendar_verified=True, gaps=[], dataset_sha256="b" * 64, scope=dict(instrument="BN", first="2026-01-01", last="2026-03-31"))
        self.seal()
        settings = deepcopy(self.saved["settings"])
        settings["general"].update({"from": "2026-01-01", "to": "2026-03-31"})
        settings["cases"][0]["time_stop"] = 120
        canonical = json.dumps(settings, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        self.candidate = dict(key="safe", apply=[{"path": "untrusted"}], apply_comparison=dict(
            eligible=True, reason="strict_pareto_on_test", basis="same_untouched_test_after_modeled_costs",
            baseline=dict(trades=20, trade_days=10, net=50, drawdown=20),
            candidate=dict(trades=20, trade_days=10, net=50, drawdown=10)),
            builder_draft=dict(profile="safe", case_index=0, scope="selected_case_only", historical_only=True,
                               execution_eligible=False, settings=settings,
                               settings_sha256=sha256(canonical.encode()).hexdigest()))
        self.canonical = json.dumps(dict(settings, general=self.saved["settings"]["general"]),
                                    sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    def seal(self):
        raw = json.dumps(self.saved["settings"], sort_keys=True, ensure_ascii=False,
                         allow_nan=False, separators=(",", ":"))
        self.saved["snapshot_hash"] = sha256(raw.encode()).hexdigest()

    def project(self, *, digest=None, profiles=None):
        return project_advisor_profiles(
            owner=self.owner, saved=self.saved, dataset=self.dataset,
            expected_dataset_sha256=digest or "b" * 64,
            research=dict(profiles=[self.candidate] if profiles is None else profiles, secret="not for browser"),
            normalize=deepcopy)

    def test_exact_bound_draft_has_only_reviewable_json(self):
        result = self.project()
        profile, = result["profiles"]
        self.assertEqual(profile["owner_id"], str(self.owner))
        for key in ("strategy_id", "snapshot_hash", "instrument"):
            self.assertEqual(profile[key], self.saved[key])
        self.assertEqual(profile["dataset_sha256"], self.dataset["dataset_sha256"])
        self.assertEqual(profile["builder_draft"]["settings_json"], self.canonical)
        self.assertTrue(profile["candidate_validated"])
        self.assertFalse(profile["live_orders_enabled"])
        self.assertNotIn("settings", profile["builder_draft"])
        self.assertNotIn("apply", profile)
        self.assertNotIn("secret", result)
        self.assertEqual(self.saved["settings"]["cases"][0]["time_stop"], 60)

    def test_old_hash_wrong_instrument_or_unready_data_do_not_yield_receipt(self):
        with self.assertRaisesRegex(ValueError, "history changed"):
            self.project(digest="c" * 64)
        with self.assertRaisesRegex(ValueError, "history changed"):
            self.dataset["gaps"].append(dict(reason="missing"))
            self.project()
        self.dataset["gaps"].clear()
        self.dataset["scope"]["instrument"] = "N50"
        with self.assertRaisesRegex(ValueError, "history changed"):
            self.project()
        self.dataset = dict(self.dataset, scope=dict(instrument="BN"), state="history_unavailable")
        with self.assertRaisesRegex(ValueError, "history changed"):
            self.project()

    def test_advisor_flag_cannot_override_insufficient_tied_or_worse_result(self):
        test = self.candidate["apply_comparison"]["candidate"]
        for mutation in (dict(trades=19), dict(trade_days=9), dict(drawdown=20),
                         dict(drawdown=21), dict(net=49), dict(net=float("inf"))):
            with self.subTest(mutation=mutation):
                test.update(trades=20, trade_days=10, drawdown=10, net=50)
                test.update(mutation)
                self.assertEqual(self.project()["profiles"], [])

    def test_hash_binding_duplicate_key_and_multi_case_block_apply(self):
        self.assertEqual(self.project(profiles=[self.candidate, self.candidate])["profiles"], [])
        raw = self.candidate["builder_draft"]
        raw["settings"]["cases"][0]["time_stop"] = 180
        self.assertEqual(self.project()["profiles"], [])
        raw["settings"]["cases"][0]["time_stop"] = 120
        self.saved["settings"]["cases"].append(dict(on=True))
        self.seal()
        self.assertEqual(self.project()["profiles"], [])

    def test_only_proven_replay_dates_are_rebased_and_revision_is_immutable(self):
        p, = self.project()["profiles"]
        self.assertEqual(json.loads(p["builder_draft"]["settings_json"])["general"], {})
        s = self.candidate["builder_draft"]["settings"]
        s["general"]["from"] = "2026-01-02"
        sha = sha256(json.dumps(s, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.candidate["builder_draft"]["settings_sha256"] = sha
        self.assertEqual(self.project()["profiles"], [])
        self.saved["settings"]["general"]["capital"] = 100000
        with self.assertRaisesRegex(ValueError, "revision changed"):
            self.project()

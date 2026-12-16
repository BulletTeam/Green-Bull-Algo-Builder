"""Regression tests for revision-preserving Advisor draft suggestions."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class AdvisorBuilderDraftTest(unittest.TestCase):
    def setUp(self):
        raw = gb.default_settings()
        raw["cases"] = [gb.default_case(1), gb.default_case(2)]
        for case in raw["cases"]:
            case["on"] = True
        self.base = gb.norm_settings(raw)
        self.tested = deepcopy(self.base)
        self.tested["cases"][0]["sl"].update(mode="pct", val=37.0)
        self.tested["cases"][1]["on"] = False  # Research isolates selected Case.
        self.tested["general"]["split"] = 70  # Research validation split, not draft settings.
        self.apply = [{"path": "cases.0.sl.mode", "value": "pct"},
                      {"path": "cases.0.sl.val", "value": 37.0}]

    def profile(self, mode, changes=None):
        return dict(key=mode, apply=self.apply if changes is None else changes)

    def test_each_old_profile_only_loads_an_editable_draft(self):
        for mode in ("safe", "bal", "agg"):
            with self.subTest(mode=mode):
                r = gb.advisor_builder_draft(self.base, self.tested, self.profile(mode), 0)
                self.assertIsNotNone(r)
                self.assertEqual(r["profile"], mode)
                self.assertEqual(r["settings"]["general"], self.base["general"])
                self.assertEqual(r["settings"]["cases"][1], self.base["cases"][1])
                self.assertEqual(r["settings"]["cases"][0]["sl"]["val"], 37.0)
                self.assertEqual(r["scope"], "selected_case_only")
                self.assertFalse(r["execution_eligible"])
                self.assertEqual(len(r["settings_sha256"]), 64)
        self.assertNotEqual(self.base["cases"][0]["sl"]["val"], 37.0)

    def test_untested_value_or_missing_patch_cannot_be_applied(self):
        changed = deepcopy(self.tested)
        changed["cases"][0]["sl"]["val"] = 55.0
        self.assertIsNone(gb.advisor_builder_draft(self.base, changed, self.profile("bal"), 0))
        self.assertIsNone(gb.advisor_builder_draft(self.base, self.tested, self.profile("bal", []), 0))

    def test_forbidden_scope_or_alternate_profile_cannot_be_applied(self):
        for path in ("general.capital", "cases.1.on", "cases.0.on",
                     "cases.0.__proto__", "ind.rsi.missing"):
            with self.subTest(path=path):
                self.assertIsNone(gb.advisor_builder_draft(self.base, self.tested,
                    self.profile("bal", self.apply + [dict(path=path, value=1)]), 0))
        self.assertIsNone(gb.advisor_builder_draft(self.base, self.tested, self.profile("fake"), 0))


if __name__ == "__main__":
    unittest.main()

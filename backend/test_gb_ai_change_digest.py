import unittest
from gb_backend.ai.gb_ai_change_digest import digest

PREV = dict(datasets={"equity": dict(state="complete", coverage_pct=100.0),
                      "options": dict(state="partial", coverage_pct=95.0)},
            alerts=["a1", "a2"], runs={"r1": "running"})


class Digest(unittest.TestCase):
    def test_no_baseline_is_not_nothing_changed(self):
        r = digest(None, PREV)
        self.assertEqual((r["state"], r["changes"]), ("no_baseline", []))

    def test_identical_has_no_changes(self):
        r = digest(PREV, PREV)
        self.assertEqual((r["state"], r["changes"], r["worsened"]), ("ok", [], 0))

    def test_dataset_state_and_coverage(self):
        cur = dict(PREV, datasets={"equity": dict(state="stale", coverage_pct=100.0),
                                   "options": dict(state="partial", coverage_pct=98.7),
                                   "futures": dict(state="complete", coverage_pct=100.0)})
        kinds = {(c["kind"], c["name"]) for c in digest(PREV, cur)["changes"]}
        self.assertEqual(kinds, {("dataset_worsened", "equity"), ("coverage_changed", "options"), ("dataset_added", "futures")})
        self.assertEqual(digest(PREV, cur)["worsened"], 1)

    def test_improved(self):
        cur = dict(PREV, datasets={"equity": dict(state="complete", coverage_pct=100.0),
                                   "options": dict(state="complete", coverage_pct=100.0)})
        self.assertIn(("dataset_improved", "options"), {(c["kind"], c["name"]) for c in digest(PREV, cur)["changes"]})

    def test_alerts_and_runs(self):
        cur = dict(PREV, alerts=["a2", "a3"], runs={"r1": "stopped", "r2": "running"})
        r = digest(PREV, cur)
        kinds = [(c["kind"], c.get("id")) for c in r["changes"] if c["kind"] != "run_state"]
        self.assertEqual(kinds, [("alert_new", "a3"), ("alert_cleared", "a1")])
        self.assertEqual([c["to"] for c in r["changes"] if c["kind"] == "run_state"], ["stopped", "running"])
        self.assertEqual(r["worsened"], 1)

    def test_coverage_loss_not_silently_ignored(self):
        a=dict(datasets={"a":{"state":"partial","coverage_pct":90},"b":{"state":"partial","coverage_pct":80}})
        b=dict(datasets={"a":{"state":"partial","coverage_pct":None},"b":{"state":"partial","coverage_pct":79.5}})
        r=digest(a,b)
        self.assertEqual(r["worsened"],2)
        self.assertEqual(r["changes"][0]["kind"],"coverage_unavailable")
        self.assertEqual(r["changes"][1]["delta_pct"],-0.5)
        self.assertEqual(digest(b,a)["changes"][0]["kind"],"coverage_available")

    def test_malformed_snapshot_never_looks_unchanged(self):
        for bad in ({"datasets":[]},{"datasets":{"x":{"state":"bogus"}}},
                    {"datasets":{"x":{"state":"partial","coverage_pct":True}}},
                    {"datasets":{"x":{"state":"partial","coverage_pct":float("nan")}}},
                    {"alerts":[{}]},{"runs":{"a":None}}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):digest(PREV,bad)
        with self.assertRaises(ValueError):digest([],PREV)

    def test_current_required(self):
        with self.assertRaises(ValueError):
            digest(PREV, None)


if __name__ == "__main__":
    unittest.main()

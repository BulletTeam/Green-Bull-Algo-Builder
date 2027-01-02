"""Review packet validation; no production database or provider access."""
from datetime import date
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from reference_ingest import parse_sessions, source_url
from gb_backend.database.reference_plans import official_calendar_plans, session_row
from gb_backend.database.reference_store import _preserve_reviewed_hours
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from gb_backend.market_data.observation_gaps import classify_reviewed_gap

DATA = Path(__file__).resolve().parent / "reference_data"
PACKET = DATA / "bse_muhurat_corrections_review_only_20270102.json"


def old_row(entry):
    old = entry["old_canonical"]
    url = old["source_url"]
    spans = [(f"{a//60:02d}:{a%60:02d}", f"{b//60:02d}:{b%60:02d}", url)
             for a, b in old["spans"]]
    row = session_row(entry["segment"], entry["trade_day"], old["status"], url, spans)
    # Source review below is test-only; raw production source-review metadata
    # is not available in the gap artifact.
    return dict(row, source_review={"fetched_at": "2026-12-24T00:00:00+00:00",
                                   "valid_from": entry["trade_day"],
                                   "valid_through": entry["trade_day"]})


class BSEMuhuratCorrectionReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = json.loads(PACKET.read_text(encoding="utf-8"))
        cls.raw = (DATA / cls.packet["correction_csv"]).read_bytes()
        cls.plans = list(official_calendar_plans(cls.raw, today=date(2027, 1, 2)))
        cls.new = {r["trade_day"]: r for p in cls.plans for r in p["observations"]}
        cls.old = {e["trade_day"]: old_row(e) for e in cls.packet["entries"]}

    def test_official_exact_review_rows(self):
        groups, reviews = parse_sessions(self.raw)
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(reviews), 2)
        self.assertEqual(self.packet["state"], "review_only_not_applied")
        self.assertIs(self.packet["production_mutation"], False)
        self.assertEqual(set(self.new), {"2024-11-01", "2025-10-21"})
        self.assertEqual(self.new["2024-11-01"]["spans"], [[1080, 1140]])
        self.assertEqual(self.new["2025-10-21"]["spans"], [[825, 885]])
        for e in self.packet["entries"]:
            day = e["trade_day"]
            row = self.new[day]
            self.assertEqual(row["segment"], "BSE_EQ")
            self.assertEqual(row["source_url"], e["candidate"]["source_url"])
            self.assertEqual(row["source_review"]["valid_from"], day)
            self.assertEqual(row["source_review"]["valid_through"], day)
            # Exact public BSE notice URLs are calendar-only, not generic
            # market data source or credential locators.
            with self.assertRaises(ValueError):
                source_url(row["source_url"], "BSE")

    def test_old_digest_and_conflicting_revision_remain_guarded(self):
        for e in self.packet["entries"]:
            with self.subTest(day=e["trade_day"]):
                day = e["trade_day"]
                row = self.old[day]
                self.assertEqual(row["evidence_digest"], e["old_canonical"]["evidence_digest"])
                self.assertNotEqual(row["evidence_digest"], self.new[day]["evidence_digest"])
                canonical = reviewed_calendar_day({("BSE_EQ", day): row}, "BSE_EQ", day)
                self.assertEqual(canonical["spans"], [[555, 930]])
                plan = {"scope": {"first": day, "last": day},
                        "observations": [self.new[day]]}
                with patch("gb_backend.database.market_inspector.calendar_rows",
                           return_value={("BSE_EQ", day): row}):
                    with self.assertRaisesRegex(ValueError, "reference conflict"):
                        _preserve_reviewed_hours(object(), plan)

    def test_both_exact_false_gaps_and_old_regular_grid_witness(self):
        a, b = self.packet["entries"]
        # The old 2024 audit saw zero inside the wrong regular 09:15-15:30
        # grid. A later authorized exact evening-grid readback (integer
        # minute keys, count=distinct=60) establishes all 60 possibilities.
        self.assertEqual(a["old_gap_artifact"]["observed_regular_grid"], 0)
        live_readback = a["actual_shared_readback"]
        self.assertEqual(live_readback["source"], "upstox_spot")
        self.assertEqual(live_readback["minute_span"], [1080, 1140])
        lo, hi = live_readback["minute_span"]
        self.assertEqual(live_readback["row_count"], hi-lo)
        self.assertEqual(live_readback["distinct_minute_count"], hi-lo)
        self.assertEqual(live_readback["duplicate_count"], 0)
        self.assertEqual(live_readback["result"], "Success")
        self.assertEqual(live_readback["receipt_id"],
                         "87422d31-30d0-4a9d-9380-ed5f1f6600f0")
        self.assertEqual(a["corrected_spot_coverage"]["verified_minutes"], 60)
        self.assertEqual(a["corrected_spot_coverage"]["state"],
                         "exact_grid_observed_readonly_not_published")
        evening = set(range(lo, hi))
        prior_evening = classify_reviewed_gap(self.old[a["trade_day"]], evening)
        proposed_evening = classify_reviewed_gap(self.new[a["trade_day"]], evening)
        self.assertEqual((prior_evening["expected"], prior_evening["covered"]), (375, 0))
        self.assertEqual((proposed_evening["kind"], proposed_evening["expected"],
                          proposed_evening["covered"]), ("observed", 60, 60))
        self.assertEqual(proposed_evening["missing_ranges"], [])
        self.assertEqual(proposed_evening["extra_ranges"], [])
        seen = {x for lo, hi in b["old_gap_artifact"]["observed_minute_spans_on_regular_grid"]
                for x in range(lo, hi)}
        self.assertEqual(seen, set(range(825, 885)))
        self.assertEqual(b["old_gap_artifact"]["duplicate_count"], 0)
        self.assertEqual(b["old_gap_artifact"]["shared_overlap"], 60)
        prior = classify_reviewed_gap(self.old[b["trade_day"]], seen)
        proposed = classify_reviewed_gap(self.new[b["trade_day"]], seen)
        self.assertEqual((prior["kind"], prior["expected"], prior["covered"]),
                         ("partial", 375, 60))
        self.assertEqual((proposed["kind"], proposed["expected"], proposed["covered"]),
                         ("observed", 60, 60))
        self.assertEqual(proposed["missing_ranges"], [])
        self.assertEqual(proposed["extra_ranges"], [])

    def test_residual_audit_counts_not_production_certification(self):
        entries = self.packet["residual_audited_spot_gaps"]
        self.assertEqual({e["day"]: e["minute_ist"] for e in entries},
                         {"2024-12-12": 582, "2025-03-25": 642,
                          "2025-04-04": 717, "2025-04-23": 636})
        for e in entries:
            self.assertEqual(set(e["indices"]), {"BN", "N50", "FIN", "SEN"})
        self.assertEqual(sum(len(e["indices"]) for e in entries), 16)
        self.assertEqual(sum(len(e["indices"]) for e in entries
                             if "2025-01-01" <= e["day"] <= "2026-12-31"), 12)
        counts = self.packet["coverage_summary"]
        self.assertEqual(counts["verified_false_gap_index_days"], 2)
        self.assertEqual(counts["remaining_unresolved_in_original_audit"], 16)
        self.assertEqual(counts["requested_2025_2026_confirmed_remaining_partial_index_days"], 12)
        self.assertIs(counts["complete_full_db_claim"], False)


if __name__ == "__main__":
    unittest.main()

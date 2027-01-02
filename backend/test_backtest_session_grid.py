"""Exact reviewed-grid planning and fail-closed typed Backtest admission.

All candles/calendar rows in these tests are fixtures. A 60-minute fixture
matching Muhurat wall hours is not a provider-coverage or production claim.
"""
from datetime import date
import unittest
from unittest.mock import patch

from gb_backend.database import builder_history as history
from gb_backend.database.reference_plans import session_row
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from gb_backend.strategy.backtest_partition_input import read_partitioned_saved_history
from gb_backend.strategy.backtest_session_grid import (
    EPOCH, NOMINAL_SPANS, reviewed_pair, wall_minutes,
)
import test_backtest_partition_input as prior


def pair(stamp, equity, derivative, *, statuses=("open", "open"), exchange="NSE"):
    url = (prior.URL if exchange == "NSE" else
           "https://www.bseindia.com/download/fixture-calendar")
    result = {}
    for segment, status, spans in zip((exchange+"_EQ", exchange+"_FNO"),
                                     statuses, (equity, derivative)):
        if status == "unknown":
            continue
        result[(segment, stamp)] = session_row(
            segment, stamp, status, url,
            [(a, b, url) for a, b in spans])
    return result


class ReviewedSessionGridTests(unittest.TestCase):
    def test_muhurat_and_short_session_have_exact_reviewed_wall_minutes(self):
        day = date(2025, 10, 21)
        stamp = day.isoformat()
        base = (day-EPOCH).days*1440
        for hours, expected in (
                (("13:45", "14:45"), (825, 885)),
                (("09:15", "10:15"), (555, 615)),
                (("18:00", "19:00"), (1080, 1140))):
            with self.subTest(hours=hours):
                rows = pair(stamp, [hours], [hours], exchange="BSE")
                grid = reviewed_pair(rows, "BSE_EQ", stamp)
                self.assertEqual(grid.equity_spans, (expected,))
                self.assertEqual(grid.derivative_spans, (expected,))
                self.assertEqual(grid.common_spans, (expected,))
                self.assertEqual(list(wall_minutes(day, grid.common_spans)),
                                 list(range(base+expected[0], base+expected[1])))
                detail = grid.detail()
                self.assertEqual(detail["common_expected_minutes"], 60)
                self.assertEqual(detail["calendar_evidence"],
                                 [rows[("BSE_EQ", stamp)]["evidence_digest"],
                                  rows[("BSE_FNO", stamp)]["evidence_digest"]])
                # Source geometry is representable; the current shared
                # model/snapshot isn't. Do not report model coverage.
                self.assertEqual(grid.reason, "reviewed_non_nominal_session_engine_unsupported")
                self.assertFalse(grid.engine_supported)
                self.assertEqual(grid.model_spans, ())
                self.assertFalse(detail["coverage_verified"])

    def test_split_session_preserves_actual_break_and_count(self):
        day = date(2026, 12, 7)
        stamp = day.isoformat()
        hours = [("09:15", "10:15"), ("11:30", "12:00")]
        grid = reviewed_pair(pair(stamp, hours, hours), "NSE_EQ", stamp)
        result = list(wall_minutes(day, grid.common_spans))
        self.assertEqual(len(result), 90)
        self.assertEqual([m%1440 for m in result],
                         list(range(555,615))+list(range(690,720)))
        self.assertNotIn(615, [m%1440 for m in result])
        self.assertEqual(grid.reason, "reviewed_split_session_engine_unsupported")
        self.assertFalse(grid.engine_supported)

    def test_closed_unknown_and_conflicting_geometry_not_interchangeable(self):
        stamp = "2026-12-07"
        standard = [("09:15", "15:30")]
        closed = reviewed_pair(pair(stamp, [], [], statuses=("closed", "closed")),
                               "NSE_EQ", stamp)
        self.assertEqual(closed.state, "closed")
        self.assertEqual(closed.detail()["common_expected_minutes"], 0)
        unknown = reviewed_pair(pair(stamp, standard, [], statuses=("open", "unknown")),
                                "NSE_EQ", stamp)
        self.assertEqual(unknown.state, "unavailable")
        self.assertIsNone(unknown.detail()["common_expected_minutes"])
        conflict = reviewed_pair(pair(stamp, standard, [], statuses=("open", "closed")),
                                 "NSE_EQ", stamp)
        self.assertEqual(conflict.reason, "reviewed_calendar_status_mismatch")
        mismatch = reviewed_pair(pair(stamp, standard, [("09:15", "14:45")]),
                                 "NSE_EQ", stamp)
        self.assertEqual(mismatch.reason, "reviewed_different_segment_hours_engine_unsupported")
        self.assertEqual(mismatch.detail()["common_expected_minutes"], 330)
        self.assertFalse(mismatch.engine_supported)
        self.assertEqual(mismatch.state, "engine_unsupported")
        disjoint = reviewed_pair(pair(stamp, [("09:15","10:15")], [("18:00","19:00")]),
                                 "NSE_EQ", stamp)
        self.assertEqual(disjoint.reason, "reviewed_disjoint_segment_sessions")
        self.assertEqual(disjoint.detail()["common_expected_minutes"], 0)
        self.assertEqual(disjoint.state, "conflict")

    def test_special_different_segment_hours_are_known_not_calendar_unknown(self):
        # Synthetic 70/80-minute special-session geometry: the independently
        # valid derivatives may continue after the equity close.
        stamp = "2026-11-08"
        grid = reviewed_pair(pair(stamp, [("14:20","15:30")], [("14:20","15:40")]),
                             "NSE_EQ", stamp)
        detail = grid.detail()
        self.assertEqual((detail["equity_expected_minutes"], detail["derivative_expected_minutes"],
                          detail["common_expected_minutes"]), (70, 80, 70))
        self.assertEqual(detail["common_spans"], [[860, 930]])
        self.assertEqual(grid.reason, "reviewed_different_segment_hours_engine_unsupported")
        self.assertEqual(grid.state, "engine_unsupported")
        self.assertFalse(grid.engine_supported)

    def test_nominal_and_derivative_extension_keep_explicit_geometry(self):
        stamp = "2026-12-07"
        normal = [("09:15", "15:30")]
        later = [("09:15", "15:45")]
        standard = reviewed_pair(pair(stamp, normal, normal), "NSE_EQ", stamp)
        self.assertTrue(standard.engine_supported)
        self.assertFalse(standard.has_projection)
        self.assertEqual(standard.model_spans, NOMINAL_SPANS)
        accepted = reviewed_pair(pair(stamp, normal, later), "NSE_EQ", stamp)
        self.assertTrue(accepted.engine_supported)
        self.assertTrue(accepted.has_projection)
        detail = accepted.detail()
        self.assertEqual(detail["equity_expected_minutes"], 375)
        self.assertEqual(detail["derivative_expected_minutes"], 390)
        self.assertEqual(detail["common_expected_minutes"], 375)
        self.assertEqual(detail["modeled_expected_minutes"], 375)
        self.assertEqual(detail["unmodeled_derivative_minutes"], 15)
        # If equity itself is extended, the old 375-minute model would
        # silently drop real common observations. Refuse admission.
        extended = reviewed_pair(pair(stamp, later, later), "NSE_EQ", stamp)
        self.assertEqual(extended.detail()["common_expected_minutes"], 390)
        self.assertFalse(extended.engine_supported)

    def test_invalid_calendar_digest_cannot_generate_model_plan(self):
        stamp = "2026-12-07"
        normal = [("09:15", "15:30")]
        calendar = pair(stamp, normal, normal)
        calendar[("NSE_EQ", stamp)]["evidence_digest"] = "a"*64
        with self.assertRaisesRegex(ValueError, "calendar evidence mismatch"):
            reviewed_pair(calendar, "NSE_EQ", stamp)


class LongTypedSessionAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = prior.PartitionReadTests()
        self.fixture.setUp()
        self.policy = LongInputPolicy(3, 1, 2259, 2,
                                      4*1024*1024, 1024*1024, 1125)

    def run_partition(self):
        def direct(c, scope, a, b, *, reviewed_days, excluded,
                   expiry_scope, typed_consumer):
            contracts, rows = self.fixture.option_read(
                c, scope, a, b, reviewed_days=reviewed_days,
                excluded=excluded, expiry_scope=expiry_scope)
            return contracts, typed_consumer(contracts, iter(rows))
        with patch("gb_backend.database.market_inspector.calendar_rows",
                   return_value=self.fixture.calendar), \
                patch.object(history, "_spot_rows",
                             side_effect=self.fixture.spot_read) as spot, \
                patch.object(history, "_option_rows", side_effect=direct) as opts:
            data, receipt = read_partitioned_saved_history(
                self.fixture.pool, prior.BODY, today=prior.TODAY,
                partition_days=1, typed_source=True, experimental_stream_typed=True,
                long_policy=self.policy)
            return data, receipt, spot, opts

    def test_non_nominal_in_middle_denies_entire_chronology_before_archive(self):
        day = prior.FIRST.replace(day=8)
        stamp = day.isoformat()
        for hours, reason, count in (
                ([("09:15", "10:15")], "reviewed_non_nominal_session_engine_unsupported", 60),
                ([("13:45", "14:45")], "reviewed_non_nominal_session_engine_unsupported", 60),
                ([("09:15", "10:15"), ("11:30", "12:00")],
                 "reviewed_split_session_engine_unsupported", 90)):
            with self.subTest(reason=reason, hours=hours):
                self.fixture.calendar.update(pair(stamp, hours, hours))
                data, receipt, spot, opts = self.run_partition()
                self.assertIsNone(data)
                self.assertEqual(receipt["scope"]["first"], prior.BODY["first"])
                self.assertEqual(receipt["scope"]["last"], prior.BODY["last"])
                self.assertEqual(receipt["state"], "history_unavailable")
                self.assertEqual(receipt["reason"], "unsupported_reviewed_session_geometry")
                self.assertFalse(receipt["coverage_verified"])
                self.assertEqual(len(receipt["gaps"]), 1)
                gap = receipt["gaps"][0]
                self.assertEqual(gap["date"], stamp)
                self.assertEqual(gap["reason"], reason)
                self.assertEqual(gap["common_expected_minutes"], count)
                self.assertEqual(gap["modeled_expected_minutes"], 0)
                self.assertIsNone(receipt["scope"]["spot_source"])
                spot.assert_not_called()
                opts.assert_not_called()

    def test_nominal_extension_receipt_carries_projection_and_exact_source_hash(self):
        regular_data, regular, _, _ = self.run_partition()
        self.assertIsNotNone(regular_data)
        self.assertNotIn("reviewed_session_projections", regular)
        regular_data["_typed_series"].abort_collection()
        del regular_data
        stamp = prior.FIRST.isoformat()
        self.fixture.calendar.update(pair(stamp, [("09:15", "15:30")],
                                          [("09:15", "15:45")]))
        data, receipt, spot, opts = self.run_partition()
        self.assertIsNotNone(data)
        self.assertEqual(receipt["reviewed_open_dates"], regular["reviewed_open_dates"])
        self.assertEqual(receipt["spot_rows"], 1125)
        self.assertEqual(receipt["option_rows"], regular["option_rows"])
        self.assertEqual(receipt["scope"], regular["scope"])
        self.assertNotEqual(receipt["dataset_sha256"], regular["dataset_sha256"])
        detail = receipt["reviewed_session_projections"][stamp]
        self.assertEqual(detail["unmodeled_derivative_minutes"], 15)
        self.assertEqual(detail["model_spans"], [[555,930]])
        self.assertEqual(detail["derivative_spans"], [[555,945]])
        self.assertEqual(detail["calendar_evidence"], receipt["calendar_evidence"][stamp])
        self.assertEqual(data["_typed_series"].evidence()["dataset_sha256"],
                         receipt["dataset_sha256"])
        self.assertEqual(spot.call_count, 3)
        self.assertEqual(opts.call_count, 3)
        self.assertFalse(receipt["coverage_verified"])
        data["_typed_series"].abort_collection()


if __name__ == "__main__":
    unittest.main()

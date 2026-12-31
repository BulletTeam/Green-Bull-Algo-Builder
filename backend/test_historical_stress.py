"""Exact archive evidence and missing windows; no real market event claims."""
import unittest
from datetime import date
from gb_backend.reliability.historical_stress import _report
from gb_backend.database.pg_index_minutes import EPOCH


class HistoricalStress(unittest.TestCase):
    scope = dict(instrument="N50",source="legacy_gb_spot",day="2024-03-18")
    base = (date(2024,3,18)-EPOCH).days*1440
    calendar = dict(status="open",spans=[[555,930]],source_review={"fixture":True},evidence_digest="a"*64)

    def report(self,rows,calendar=None,scope=None):
        return _report(scope or self.scope,rows,calendar or self.calendar,warning="0.75",critical="1.50")

    def bar(self,minute,o=100,c=100):
        return dict(minute=self.base+minute,open=o,high=max(o,c),low=min(o,c),close=c)

    def test_complete_flat_grid_no_false_alert_claim(self):
        rows=[self.bar(m) for m in range(555,930)]
        report=self.report(rows)
        self.assertEqual(report["state"],"stored_complete_grid")
        self.assertEqual(report["window_counts"]["1"],dict(normal=375,warning=0,critical=0,unavailable=0))
        self.assertEqual(report["window_counts"]["5"]["unavailable"],4)
        self.assertEqual(report["event_count"],0)
        self.assertTrue(report["coverage_verified"])
        self.assertFalse(report["provider_verified"])
        self.assertFalse(report["execution_eligible"])
        self.assertFalse(report["live_orders_enabled"])
        self.assertIn("false-positive rate are not measured",report["measurement_limits"])
        self.assertEqual(report["evidence_sha256"],self.report(rows)["evidence_sha256"])
        self.assertNotEqual(report["evidence_sha256"],self.report(rows,scope=dict(self.scope,source="upstox_spot"))["evidence_sha256"])

    def test_gap_and_crash_bucket_retains_direction(self):
        rows=[self.bar(m) for m in range(555,560)]+[self.bar(562,100,96)]
        report=self.report(rows)
        self.assertEqual(report["state"],"stored_with_gaps")
        self.assertEqual(report["missing_minutes"],369)
        self.assertEqual(report["window_counts"]["1"]["unavailable"],369)
        self.assertEqual(report["window_counts"]["5"]["unavailable"],374)
        self.assertEqual(report["events"][0]["direction"],"down")
        self.assertEqual(report["events"][0]["return_pct"],"-4.0000")
        self.assertEqual(report["events"][0]["minutes"],1)
        self.assertFalse(report["coverage_verified"])

    def test_unknown_closed_and_unexpected_calendar_not_market_event(self):
        unknown=self.report([self.bar(555,100,90)],dict(status="unknown",source_review=None))
        self.assertEqual(unknown["state"],"calendar_unreviewed")
        self.assertIsNone(unknown["expected_minutes"])
        self.assertEqual(unknown["events"],[])
        closed=dict(status="closed",spans=[],source_review={"fixture":True})
        self.assertEqual(self.report([],closed)["state"],"reviewed_closed")
        self.assertEqual(self.report([self.bar(555)],closed)["state"],"unexpected_observations")
        off=self.report([self.bar(200,100,90)])
        self.assertEqual(off["state"],"unexpected_observations")
        self.assertEqual(off["event_count"],0)
        self.assertEqual(self.report([],dict(self.calendar,spans=[[600,700]]))["state"],"unsupported_reviewed_session")
        self.assertEqual(self.report([],scope=dict(self.scope,day="2024-03-17"))["state"],"unsupported_reviewed_session")

    def test_unknown_data_not_filled_and_invalid_observation_not_healthy(self):
        report=self.report([])
        self.assertEqual(report["state"],"no_history")
        self.assertEqual(report["primary_counts"]["unavailable"],375)
        self.assertEqual(report["window_counts"]["5"]["unavailable"],375)
        self.assertEqual(self.report([self.bar(555,0,0)])["state"],"invalid_observations")
        with self.assertRaises(ValueError): self.report([self.bar(555),self.bar(555)])


if __name__=="__main__":unittest.main()

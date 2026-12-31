"""Exact index archive snapshot contract; no provider or live operations."""
from contextlib import nullcontext
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch
from gb_backend.database.pg_market import MarketMixin
from gb_backend.ai.research_evidence import canonical

START=1796183100000 # 2026-12-02 09:15 IST
SELECTION=dict(symbol="N50",exchange="INDEX",timeframe="intraday",window=5)


def fixture(rows=2):
    minute=lambda i:dict(start_ms=START+i*60000,open="100",high="102",low="99",close="101",
                          volume=None if i else "0",calendar_known=False,calendar_digest=None,
                          session_start_ms=None,session_end_ms=None)
    original=[minute(i) for i in range(rows)]
    dates=["2026-11-28","2026-11-29","2026-11-30","2026-12-01","2026-12-02"]
    return dict(**SELECTION,source="legacy_gb_spot",status="stored_history" if rows else "no_history",
                live=False,execution_eligible=False,calendar_verified=False,provider_verified=False,
                observations=rows,chart_minutes=original,bars=[dict(day="2026-12-02 09:15",close="101")] if rows else [],
                session_coverage=dict(days=[dict(day=d) for d in dates],uncovered_recent_calendar_days=0),
                cycle_evidence=dict(coverage=[]))


class IndexArchiveSnapshotTests(TestCase):
    def get(self,report):
        owner=MarketMixin();owner.identity=Mock();owner.identity.transaction.return_value=nullcontext(None)
        owner.principal=Mock(return_value={"uid":"fixture-owner"});owner.market_reader=Mock()
        with patch("gb_backend.database.pg_index_minutes.research_minutes",return_value=report) as read:
            result=owner.workspace_research("fixture-token",SELECTION)
            self.assertEqual(read.call_args.args[:3],(owner.market_reader,"N50",5))
        return result

    def test_existing_archive_response_produces_exact_stable_digest(self):
        original=fixture();a=self.get(original);b=self.get(original)
        self.assertEqual(a["snapshot_kind"],"index_archive_snapshot_v1")
        self.assertEqual(a,b)
        self.assertTrue(a["snapshot_saveable"])
        self.assertFalse(a["point_in_time_verified"])
        self.assertFalse(a["source_scope"]["source_acquisition_available"])
        self.assertEqual(a["chart_minutes"][0]["close_ms"],START+60000)
        self.assertEqual(a["chart_minutes"][1]["volume"],None)
        self.assertEqual(a["as_of"],datetime.fromtimestamp((START+120000)/1000,timezone.utc).isoformat())
        self.assertNotIn("close_ms",original["chart_minutes"][0])
        self.assertEqual(a["evidence_sha256"],canonical({k:v for k,v in a.items() if k!="evidence_sha256"})[1])
        self.assertEqual(a["source_snapshot_sha256"],canonical(dict(scope=a["source_scope"],rows=a["chart_minutes"]))[1])
        changed=fixture();changed["chart_minutes"][0]["close"]="100"
        self.assertNotEqual(self.get(changed)["source_snapshot_sha256"],a["source_snapshot_sha256"])
        self.assertNotEqual(self.get(changed)["evidence_sha256"],a["evidence_sha256"])

    def test_no_archive_and_size_bound(self):
        empty=self.get(fixture(0))
        self.assertFalse(empty["snapshot_saveable"])
        self.assertIsNone(empty["as_of"])
        large=fixture();large["cycle_evidence"]["large"]="x"*524288
        self.assertFalse(self.get(large)["snapshot_saveable"])

    def test_invalid_dates_timestamps_and_counts_fail_closed(self):
        for mutate in (
            lambda r:r["chart_minutes"][1].update(start_ms=START),
            lambda r:r["chart_minutes"][0].update(start_ms=START+1),
            lambda r:r["chart_minutes"][0].update(close="999"),
            lambda r:r["chart_minutes"][0].update(volume="-1"),
            lambda r:r.update(observations=3),
            lambda r:r.update(source="unverified_other_source"),
            lambda r:r["session_coverage"]["days"][0].update(day="2026-01-01"),
            lambda r:r["chart_minutes"][0].update(calendar_known=True),
        ):
            r=fixture();mutate(r)
            with self.subTest(r=r):
                with self.assertRaises(ValueError):self.get(r)


    def test_snapshot_save_refuses_stale_and_nonindex_before_storage(self):
        from desk_auth import Denied
        owner=MarketMixin();owner.workspace=Mock()
        report=self.get(fixture());owner.workspace_research=Mock(return_value=dict(report))
        with self.assertRaisesRegex(Denied,"research_changed_refresh"):
            owner.save_research("fixture-token",dict(selection=SELECTION,evidence_sha256="a"*64))
        owner.workspace.assert_not_called()
        owner.workspace_research.reset_mock()
        with self.assertRaisesRegex(ValueError,"invalid research snapshot"):
            owner.save_research("fixture-token",dict(selection=dict(SELECTION,exchange="NSE"),evidence_sha256=report["evidence_sha256"]))
        owner.workspace_research.assert_not_called()
        owner.workspace.assert_not_called()
        owner.workspace_research.return_value=self.get(fixture(0))
        with self.assertRaisesRegex(Denied,"not_found"):
            owner.save_research("fixture-token",dict(selection=SELECTION,evidence_sha256="a"*64))
        owner.workspace.assert_not_called()

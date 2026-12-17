"""Test the normal Builder request through the owner archive and real engine."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID
import json

from desk_auth import Denied
from gb_backend.database import builder_history, private_replay_registration as reg
from gb_backend.database import private_saved_replay as p
from gb_backend.workspace.trading import TradingMixin
from test_private_saved_replay import Fixture, FIRST, LAST, OWNER, OTHER, STRATEGY, REVISION


def artifact(attestation):
    a = attestation
    return dict(version=1, owner=str(a.owner), account=str(a.account),
                route_revision=a.route_revision, strategy_id=a.strategy_id, revision_hash=a.revision_hash,
                instrument=a.instrument, first=a.first.isoformat(), last=a.last.isoformat(),
                catalog_sha256=a.catalog_sha256,
                contracts=[dict(series_id=c.series_id, expiry=c.expiry.isoformat(), right=c.right,
                                strike=str(c.strike), lot=c.lot) for c in a.contracts],
                days=[dict(day=d.day.isoformat(), spot_calendar_sha256=d.spot_calendar_sha256,
                           option_segment_sha256=d.option_segment_sha256, spot_spans=d.spot_spans,
                           listed_expiries=[x.isoformat() for x in d.listed_expiries], listing_sha256=d.listing_sha256,
                           options=[dict(series_id=o.series_id, spans=o.spans, clock_sha256=o.exact_clock_sha256)
                                    for o in d.options]) for d in a.days])


class Host(TradingMixin, Fixture):
    pass


class PrivateRegistrationTests(TestCase):
    def setUp(self):
        self.host = Host()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "fixture.json"
        self.identity = dict(strategy_id=str(STRATEGY), snapshot_hash=REVISION, normal_from="", normal_to="")

    def write(self, value):
        data = json.dumps(value).encode()
        self.path.write_bytes(data)
        return sha256(data).hexdigest()

    def register(self, label=None):
        v = artifact(self.host.attestation)
        if label:
            v.update(label)
        obj = reg.from_pinned_artifact(self.path, self.write(v))
        self.host.registered_private_backtest = obj
        return obj

    def test_exact_normal_request_runs_saved_engine_and_keeps_private_provenance(self):
        self.register()
        with patch.object(p, "calendar_rows", return_value=self.host.sessions), \
             patch.object(builder_history, "run_builder_normal_backtest") as shared:
            receipt = self.host.backtest_saved_strategy("owner-fixture", self.identity)
        shared.assert_not_called()
        self.assertTrue(receipt["backtest_performed"])
        self.assertEqual(receipt["archive_source"], "private_upstox")
        self.assertEqual(receipt["normal_dates"], {"first":"", "last":""})
        self.assertEqual(receipt["dataset"]["scope"]["first"], FIRST.isoformat())
        self.assertEqual(receipt["dataset"]["scope"]["last"], LAST.isoformat())
        self.assertFalse(receipt["live_orders_enabled"])
        self.assertGreaterEqual(len(self.host.reads), 2)

    def test_explicit_version_two_registration_keeps_legacy_provenance(self):
        self.host.use_legacy()
        obj=self.register({"version":2,"option_family":"private_legacy_sqlite_paise"})
        self.assertEqual(obj.reviewed.option_family,"private_legacy_sqlite_paise")
        with patch.object(p,"calendar_rows",return_value=self.host.sessions):
            result=self.host.backtest_saved_strategy("owner-fixture",self.identity)
        self.assertTrue(result["backtest_performed"])
        self.assertEqual(result["archive_source"],"private_legacy")

    def test_same_registration_can_never_authorize_a_different_account_or_user(self):
        self.register()
        self.host.account = UUID(int=55)
        with patch.object(builder_history, "run_builder_normal_backtest") as shared, \
             self.assertRaises(Denied) as error:
            self.host.backtest_saved_strategy("owner-fixture", self.identity)
        self.assertEqual(error.exception.code, "archive_coverage_changed")
        with self.assertRaises(Denied):
            self.host.backtest_saved_strategy("other-fixture", self.identity)
        shared.assert_not_called()
        self.assertEqual(self.host.reads, [])

    def test_missing_private_batch_never_falls_back_to_shorter_history(self):
        self.register()
        self.host.data.pop()
        with patch.object(builder_history, "run_builder_normal_backtest") as shared, \
             self.assertRaises(Denied) as error:
            self.host.backtest_saved_strategy("owner-fixture", self.identity)
        self.assertEqual(error.exception.code, "private_backtest_candles_unavailable")
        shared.assert_not_called()

    def test_other_date_or_revision_cannot_use_private_registration(self):
        rt = self.register()
        saved = dict(strategy_id=str(STRATEGY), snapshot_hash=REVISION, instrument="N50")
        self.assertIsNone(rt.run(self.host, "owner-fixture", OWNER, saved, "2026-10-01", ""))
        self.assertIsNone(rt.run(self.host, "other-fixture", OTHER, saved, "", ""))
        self.assertIsNone(rt.run(self.host, "owner-fixture", OWNER, dict(saved,snapshot_hash="1"*64), "", ""))
        self.assertEqual(self.host.reads, [])

    def test_requires_pinned_bytes_and_exact_contiguous_days(self):
        v = artifact(self.host.attestation)
        h = self.write(v)
        with self.assertRaises(ValueError):
            reg.from_pinned_artifact(self.path,"f"*64)
        cut = dict(v, days=v["days"][1:])
        with self.assertRaisesRegex(ValueError, "not continuous"):
            reg.from_pinned_artifact(self.path,self.write(cut))
        self.path.write_text('{"version":1,"version":1}')
        with self.assertRaisesRegex(ValueError,"duplicate key"):
            reg.from_pinned_artifact(self.path,sha256(self.path.read_bytes()).hexdigest())

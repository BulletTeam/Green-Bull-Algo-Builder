"""Explicit operator intake boundaries using injected, non-network fixtures."""
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, patch
from datetime import datetime, timezone
from uuid import uuid4

import private_upstox_intake as cli
from test_private_upstox_archive import DAY, TODAY, WITNESS, SLOT


class IntakeTests(TestCase):
    def setUp(self):
        self.actor, self.account = uuid4(), uuid4()
        self.binding = (1, datetime.now(timezone.utc))
        self.identity = Mock()
        conn = Mock()
        conn.execute.return_value.scalar_one_or_none.return_value = "owner"
        self.identity.identity.transaction.return_value = nullcontext(conn)
        self.selected = (self.account, "FIXTURE", self.binding, "TEST-FIXTURE-NOT-A-TOKEN")

    def run_fixture(self, fetch, review):
        with (patch.object(cli, "_binding", return_value=self.selected),
              patch.object(cli, "_review", side_effect=review),
              patch.object(cli.archive, "publish", return_value="stored") as sink,
              patch.object(cli.archive, "report_failure", side_effect=lambda *a:a[-1]) as error,
              patch.object(cli.archive, "status", return_value={"coverage_verified": False})):
            result = cli.ingest(self.identity, self.actor, "BN", DAY, fetch=fetch, today=TODAY)
            return result, sink, error

    def test_exact_day_reviewed_spot_uses_private_sink(self):
        candle = [datetime.fromtimestamp(SLOT, timezone.utc).isoformat(), 10, 12, 8, 10, 0]
        review = (WITNESS, [[555, 556]])
        fetch = Mock(return_value=[candle])
        shown, sink, err = self.run_fixture(fetch, [review, review])
        self.assertEqual(shown, {"state": "stored", "coverage_verified": False})
        self.assertEqual(sink.call_args.args[1:4], (self.actor, self.account, self.binding))
        self.assertEqual(sink.call_args.args[4]["calendar_digest"], WITNESS)
        self.assertNotIn(self.selected[-1], repr(sink.call_args))
        err.assert_not_called()

    def test_rejection_and_calendar_recheck_never_write(self):
        review = (WITNESS, [[555, 556]])
        report, sink, err = self.run_fixture(Mock(side_effect=cli.RejectedToken), [review])
        self.assertEqual(report["state"], "upstox_token_rejected")
        self.assertEqual(err.call_args.args[-1], "upstox_token_rejected")
        sink.assert_not_called()
        candle = [datetime.fromtimestamp(SLOT, timezone.utc).isoformat(), 10, 12, 8, 10, 0]
        report, sink, _ = self.run_fixture(Mock(return_value=[candle]), [review, None])
        self.assertEqual(report["state"], "calendar_changed")
        sink.assert_not_called()

    def test_no_profile_match_never_calls_candles(self):
        app = Mock()
        session = Mock()
        app.return_value = nullcontext(session)
        with patch.object(cli.upstox, "get", return_value=(200, {"data":{"user_id":"OTHER","is_active":True}})) as get:
            with self.assertRaisesRegex(ValueError, "account proof unavailable"):
                cli._fetch("TEST-FIXTURE", "FIXTURE", "BN", TODAY, session_factory=app)
        get.assert_called_once()

    def test_expired_option_matches_provider_key_before_candle_request(self):
        expiry = TODAY.replace(month=10, day=30)
        key = "NSE_FO|47983|30-10-2025"
        row = {"instrument_key": key, "expiry": "2025-10-30", "segment": "NSE_FO",
               "underlying_key": "NSE_INDEX|Nifty Bank", "instrument_type": "CE",
               "strike_price": 43000, "lot_size": 30, "weekly": False}
        session = Mock()
        app = Mock(return_value=nullcontext(session))
        fake_profile = (200, {"data": {"user_id":"FIXTURE", "is_active":True}})
        candle = [datetime.fromtimestamp(SLOT, timezone.utc).isoformat(), 10, 12, 8, 10, 0, 3]
        with (patch.object(cli.upstox, "get", return_value=fake_profile),
              patch.object(cli.upstox, "get_contracts", return_value=(200, [row])),
              patch.object(cli.upstox, "fetch_option_1m", return_value=(True, [candle])) as get):
            rows, identity = cli._fetch("TEST-FIXTURE", "FIXTURE", "BN", TODAY, option=(expiry,key),
                                        session_factory=app)
            self.assertEqual(identity["source_key"], key)
            self.assertEqual(identity["metadata"]["price_unit"], "inr")
            self.assertEqual(identity["metadata"]["selection"], "private_provider_exact")
            self.assertEqual(rows, [candle])
            self.assertEqual(get.call_args.args[0], key)
        row["underlying_key"] = "NSE_INDEX|Nifty 50"
        with (patch.object(cli.upstox, "get", return_value=fake_profile),
              patch.object(cli.upstox, "get_contracts", return_value=(200, [row])),
              patch.object(cli.upstox, "fetch_option_1m") as get):
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                cli._fetch("TEST-FIXTURE", "FIXTURE", "BN", TODAY, option=(expiry,key), session_factory=app)
            get.assert_not_called()

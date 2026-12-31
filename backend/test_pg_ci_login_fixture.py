"""Unit scope fence for the disposable completed-backtest browser quota."""
import hashlib
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from pg_ci_login_fixture import reset_completed_backtest_fixture_quota


class CompletedBacktestFixtureQuotaTests(unittest.TestCase):
    def setUp(self):
        self.connection = Mock()
        self.pool = Mock(service="identity")
        self.pool.transaction.return_value = nullcontext(self.connection)
        self.flags = {"GITHUB_ACTIONS": "true", "GB_PG_DISPOSABLE": "yes"}

    def test_only_exact_disposable_owner_and_loopback_attempt_keys_deleted(self):
        with patch.dict("os.environ", self.flags, clear=True):
            reset_completed_backtest_fixture_quota(self.pool, "https://127.0.0.1:54321")
        self.pool.transaction.assert_called_once_with()
        self.connection.execute.assert_called_once()
        sql, params = self.connection.execute.call_args.args
        self.assertEqual(str(sql), "DELETE FROM gb_identity.attempts WHERE key IN (:owner,:source)")
        self.assertEqual(params, {"owner": hashlib.sha256(b"user:owner").hexdigest(),
                                  "source": hashlib.sha256(b"source:127.0.0.1").hexdigest()})

    def test_non_disposable_or_non_loopback_scope_never_opens_database(self):
        origin = "https://127.0.0.1:54321"
        for flags, target, service in (
                ({}, origin, "identity"),
                ({"GITHUB_ACTIONS":"true"}, origin, "identity"),
                ({"GB_PG_DISPOSABLE":"yes"}, origin, "identity"),
                (self.flags, "https://example.invalid:54321", "identity"),
                (self.flags, "https://127.0.0.1:54321/api", "identity"),
                (self.flags, origin, "workspace")):
            with self.subTest(flags=flags, target=target, service=service), patch.dict(
                    "os.environ", flags, clear=True):
                self.pool.service = service
                with self.assertRaisesRegex(RuntimeError, "Disposable loopback"):
                    reset_completed_backtest_fixture_quota(self.pool, target)
        self.pool.transaction.assert_not_called()
        self.connection.execute.assert_not_called()

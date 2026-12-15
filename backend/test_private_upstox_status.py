import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from gb_backend.security.desk_auth import Denied
from gb_backend.web.private_upstox_status import owner_status


class PrivateUpstoxStatusTests(unittest.TestCase):
    def setUp(self):
        self.owner, self.account = uuid4(), uuid4()
        self.db, self.auth, self.read = Mock(), Mock(), Mock()
        self.auth.me.return_value = {"role": "owner", "uid": str(self.owner)}
        self.auth.workspaces.workspace.return_value = nullcontext(self.db)
        self.db.execute.return_value.one.return_value = SimpleNamespace(data_mode="own", account_id=self.account)

    def test_session_binding_and_owner_check_before_any_read(self):
        self.assertIsNone(owner_status(self.auth, "fixture", str(uuid4()), read=self.read))
        self.auth.me.return_value["role"] = "trader"
        with self.assertRaises(Denied):
            owner_status(self.auth, "fixture", read=self.read)
        self.auth.workspaces.workspace.assert_not_called()
        self.read.assert_not_called()

    def test_missing_and_unselected_never_access_archive(self):
        self.db.execute.return_value.one.return_value = SimpleNamespace(data_mode=None, account_id=None)
        for found, expected in ((True, "account_unselected"), (False, "account_missing")):
            self.db.execute.return_value.scalar_one.return_value = found
            self.assertEqual(owner_status(self.auth, "fixture", read=self.read),
                             {"state": expected, "last_success_at": None})
        self.read.assert_not_called()

    def test_scoped_safe_status_only_expiry_is_distinct_from_rejection(self):
        for state in ("upstox_token_expired", "upstox_token_rejected", "stored"):
            self.read.return_value = dict(state=state, last_success_at="2026-12-15T12:00:00+00:00",
                                          raw_payload="should not leave the private archive")
            self.assertEqual(owner_status(self.auth, "fixture", read=self.read),
                             {"state": state, "last_success_at": "2026-12-15T12:00:00+00:00"})
        self.read.assert_called_with(self.auth.workspaces, self.owner, self.account)


class OwnerPrivateArchiveDateTests(unittest.TestCase):
    def test_only_selected_owner_aggregate_and_separate_missing_lanes(self):
        from contextlib import nullcontext
        from datetime import date
        from types import SimpleNamespace
        from unittest.mock import Mock
        from uuid import UUID
        from gb_backend.web.private_upstox_status import owner_archive_dates

        owner="14783af6-e8e8-4e12-82cd-d5c55a9faabc"
        auth=Mock()
        auth.me.return_value={"role":"owner","uid":owner}
        conn=Mock()
        auth.workspaces.workspace.return_value=nullcontext(conn)
        conn.execute.return_value.all.return_value=[
            SimpleNamespace(instrument="BN",kind="spot",day=date(2026,12,14)),
            SimpleNamespace(instrument="FIN",kind="expired_option",day=date(2026,12,8)),
            SimpleNamespace(instrument=None,kind="equity_daily",day=None),
        ]
        report=owner_archive_dates(auth,"fixture",owner,today=date(2026,12,15))
        auth.workspaces.workspace.assert_called_once_with(UUID(owner))
        sql,params=conn.execute.call_args.args
        self.assertEqual(params["owner"],UUID(owner))
        self.assertIn("r.data_mode='own'",str(sql))
        self.assertIn("a.account_id)=(r.owner_id,r.data_account_id)",str(sql))
        self.assertNotIn("payload",str(sql))
        conn.exec_driver_sql.assert_called_once_with("SET LOCAL statement_timeout = 850")
        lanes={(x["instrument"],x["kind"]):x for x in report["items"]}
        self.assertEqual(lanes["BN","spot"]["last_day"],"2026-12-14")
        self.assertEqual(lanes["FIN","expired_option"]["last_day"],"2026-12-08")
        self.assertEqual(lanes["FIN","expired_future"]["state"],"not_observed_in_window")
        self.assertFalse(report["coverage_verified"])
        self.assertNotIn("account_id",str(report))
        auth.me.return_value={"role":"trader","uid":owner}
        with self.assertRaisesRegex(Denied,"forbidden"):
            owner_archive_dates(auth,"fixture",owner,today=date(2026,12,15))
        auth.workspaces.workspace.assert_called_once()

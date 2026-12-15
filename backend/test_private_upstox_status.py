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

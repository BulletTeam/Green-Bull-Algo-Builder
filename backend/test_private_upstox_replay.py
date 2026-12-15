from datetime import datetime
import unittest
from gb_backend.database.private_upstox_replay import merge_status, enforce_scope

D=lambda d: datetime.fromisoformat(d)
A=D("2026-12-14T08:00:00+00:00")
B=D("2026-12-15T08:00:00+00:00")
old = dict(state="stored",attempted_at=A,last_success_at=A)
new = dict(state="provider_unavailable",attempted_at=B,last_success_at=None)
class Validation(unittest.TestCase):
    def test_order_independent(self):
        for pair in [(old,new),(new,old)]:
            self.assertEqual(merge_status(*pair),dict(new,last_success_at=A))
    def test_bad_receipt(self):
        with self.assertRaises(ValueError):
            merge_status(old,dict(old,state="provider_empty"))
        with self.assertRaises(ValueError):
            merge_status(None,dict(old,last_success_at=B))
    def test_scope(self):
        with self.assertRaises(ValueError):
            enforce_scope(dict(owner_id="one",account_id="two"),"one","three")

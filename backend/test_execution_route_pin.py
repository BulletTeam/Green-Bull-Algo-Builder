import unittest
from uuid import uuid4

from routing_preferences import parse, pin_run_route, public, resolve_probe_route


class RoutePinTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.run,self.strategy,self.primary,self.backup,self.execution=(uuid4() for _ in range(6))
        self.saved=parse(dict(data_mode="own",data_account_id=str(self.primary),backup_account_id=str(self.backup),
                              execution_account_id=str(self.execution),revision=4))
        self.accounts={self.primary:"upstox",self.backup:"dhan",self.execution:"kotak"}

    def pin(self,**changes):
        cfg=dict(owner=self.owner,run=self.run,mode="live",strategy=self.strategy,strategy_revision="a"*64,
                 saved=self.saved,revision=4,role="primary",owned_accounts=self.accounts)
        return pin_run_route(**dict(cfg,**changes))

    def test_identity_includes_each_independent_account_and_run(self):
        a=self.pin()
        self.assertEqual((a.data_account,a.backup_account,a.execution_account),
                         (self.primary,self.backup,self.execution))
        self.assertEqual(a.source_account,self.primary)
        self.assertEqual(a.digest,self.pin().digest)
        self.assertNotEqual(a.digest,self.pin(run=uuid4()).digest)
        self.assertNotEqual(a.digest,self.pin(mode="paper").digest)
        self.assertNotEqual(a.digest,self.pin(role="backup").digest)
        self.assertEqual(self.pin(role="backup").execution_account,a.execution_account)
        self.assertFalse(a.describe()["live_orders_enabled"])

    def test_missing_changed_or_unowned_never_falls_back(self):
        for cases in (dict(revision=True), dict(revision=5),dict(owned_accounts={self.primary:"upstox"}),
                      dict(role="primary",expected_source=self.backup),dict(role="fallback")):
            with self.subTest(cases=cases), self.assertRaises(ValueError):
                self.pin(**cases)
        overridden=self.pin(override=dict(data_account_id=str(self.backup),backup_account_id=str(self.primary),
                                          execution_account_id=str(self.execution)))
        self.assertEqual(overridden.source_account,self.backup)
        self.assertEqual(self.saved["data_account_id"],self.primary)
        self.assertNotEqual(overridden.digest,self.pin().digest)

    def test_public_allowlist_and_saved_row_validation(self):
        self.assertNotIn("access_token",public(dict(self.saved,access_token="fixture")))
        with self.assertRaisesRegex(ValueError,"stale_or_missing"):
            resolve_probe_route(dict(self.saved,revision=1),True)
        with self.assertRaises(ValueError):
            resolve_probe_route(dict(self.saved,data_account_id=None),4)

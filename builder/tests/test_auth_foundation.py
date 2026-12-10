import runpy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

core = runpy.run_path(str(Path(__file__).resolve().parents[1] / "src_py" / "97a_store_core.py"))

class AuthTests(unittest.TestCase):
    def test_password(self):
        password = "test-password-123"
        a = core["auth_hash_password"](password)
        b = core["auth_hash_password"](password)
        self.assertNotEqual(a, b)
        self.assertTrue(core["auth_verify_password"](password, a))
        self.assertFalse(core["auth_verify_password"]("wrong", a))
        self.assertFalse(core["auth_verify_password"](password, "invalid"))

    def test_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "auth.db")
            store = core["AuthSessionStore"](path)
            with patch("time.time", return_value=100):
                token = store.issue("alice", ttl=10)
                self.assertEqual(store.resolve(token), "alice")
                from contextlib import closing
                with closing(sqlite3.connect(path)) as db:
                    self.assertNotEqual(db.execute("SELECT digest FROM auth_sessions").fetchone()[0], token)
            with patch("time.time", return_value=110):
                self.assertIsNone(store.resolve(token))
                token = store.issue("alice")
                store.revoke(token)
                self.assertIsNone(store.resolve(token))

    def test_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = core["AuthAccountStore"](str(Path(tmp) / "auth.db"))
            store.provision("alice", "test-password-123")
            self.assertIsNone(store.login("alice", "wrong"))
            self.assertIsNone(store.login("unknown", "test-password-123"))
            token = store.login("alice", "test-password-123")
            self.assertEqual(store.sessions.resolve(token), "alice")
            store.logout(token)
            self.assertIsNone(store.sessions.resolve(token))

    def test_session_owner_and_expiry_are_explicit(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/"auth.db")
            store=core["AuthSessionStore"](path)
            with patch("time.time",return_value=200):
                for owner,ttl in (("   ",30),("alice",True),("alice",0),("alice",86401),("x"*129,30)):
                    with self.subTest(owner=owner[:15],ttl=ttl),self.assertRaises(ValueError):
                        store.issue(owner,ttl)
                alice=store.issue("alice",30)
                bob=store.issue("bob",30)
                self.assertEqual((store.resolve(alice),store.resolve(bob)),("alice","bob"))
                store.revoke_user("alice")
                self.assertIsNone(store.resolve(alice))
                self.assertEqual(store.resolve(bob),"bob")
                with closing(sqlite3.connect(path)) as db,db:
                    db.execute("UPDATE auth_sessions SET user_id=? WHERE digest=?",(" ",core["auth_session_digest"](bob)))
                self.assertIsNone(store.resolve(bob))

    def test_account_labels_cannot_create_ambiguous_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            account=core["AuthAccountStore"](str(Path(tmp)/"auth.db"))
            for uid in (" ","alice\n"," alice","alice\x00"):
                self.assertIsNone(account.authenticate(uid,"fixture-password"))
                with self.assertRaises(ValueError):account.provision(uid,"fixture-password")
            alice="alice"
            account.provision(alice,"fixture-password")
            token=account.login(alice,"fixture-password")
            self.assertEqual(account.sessions.resolve(token),alice)
            self.assertIsNone(account.login("Alice","fixture-password"))

if __name__ == "__main__":
    unittest.main()

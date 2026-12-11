"""Owner recovery proof: a paired session, not the reference, authorizes rotation."""
from contextlib import nullcontext
import json
from pathlib import Path
import secrets
import stat
from tempfile import TemporaryDirectory
from time import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from desk_auth import Denied
from pg_identity import PgIdentity
from gb_backend.security import owner_access as access


class OwnerAccessTests(unittest.TestCase):
    def test_reference_is_scoped_and_not_a_session_credential(self):
        a = secrets.token_urlsafe(32)
        b = secrets.token_urlsafe(32)
        self.assertRegex(access.pairing_ref(a), r"^[0-9a-f]{16}$")
        self.assertNotEqual(access.pairing_ref(a), access.pairing_ref(b))
        with self.assertRaises(Denied):
            access.pairing_ref(access.pairing_ref(a))

    def test_no_controlled_grant_means_no_access(self):
        with patch.object(access, "grant", return_value=None):
            with self.assertRaisesRegex(Denied, "not_found"):
                access.status(None, "no-session", None)
            with self.assertRaisesRegex(Denied, "not_found"):
                access.replace_login(None, "no-session", None, "unused")

    def test_grant_needs_root_owned_private_file_and_usable_deadline(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "grant"
            f = {"before":"owner","after":"gb_admin","expires":1010,"ref":None}
            path.write_text(json.dumps(f))
            path.chmod(0o640)
            actual = path.stat()
            with patch.object(access.os, "fstat", return_value=SimpleNamespace(
                    st_size=actual.st_size, st_mode=stat.S_IFREG|0o640, st_uid=0)):
                self.assertEqual(access.grant(path,lambda:1000), access.Grant(**f))
                self.assertIsNone(access.grant(path,lambda:1020))
                self.assertIsNone(access.grant(path,lambda:-900))
                link = path.with_name("link")
                link.symlink_to(path)
                self.assertIsNone(access.grant(link,lambda:1000))
            with patch.object(access.os, "fstat", return_value=SimpleNamespace(
                    st_size=actual.st_size, st_mode=stat.S_IFREG|0o660, st_uid=0)):
                self.assertIsNone(access.grant(path,lambda:1000))

    def test_only_exact_profile_and_paired_browser_can_set_password(self):
        token=secrets.token_urlsafe(32)
        alt=secrets.token_urlsafe(32)
        rule=access.Grant("owner","gb_admin",int(time())+100,access.pairing_ref(token))
        auth=SimpleNamespace(identity=SimpleNamespace(transaction=lambda:nullcontext(object())),
                             principal=lambda _c,_t:{"uid":"example","role":"owner","username":"owner"})
        with patch.object(access,"grant",return_value=rule):
            self.assertTrue(access.status(auth,token,"example")["ready"])
            self.assertFalse(access.status(auth,alt,"example")["ready"])
            with self.assertRaisesRegex(Denied,"not_found"):
                access.status(auth,token,"other-profile")
            with self.assertRaisesRegex(Denied,"forbidden"):
                access.replace_login(auth,alt,"example","a valid test password")


def exercise_postgres_owner_access(pools):
    """Disposable CI owner: match browser, keep UUID, revoke sessions, prove fresh login."""
    from sqlalchemy import text
    auth=PgIdentity(pools["identity"],pools["workspace"])
    with pools["identity"].transaction() as c:
        c.execute(text("DELETE FROM gb_identity.attempts"))
    original="ci-fixture-password-123"
    new="candidate-owner-fixture-8492"
    first=auth.login("owner",original,"owner-access-fixture")
    second=auth.login("owner",original,"owner-access-fixture")
    principal=auth.me(first)
    uid=principal["uid"]
    fresh_until=int(time())+300
    pending=access.Grant("owner","owner_access_fixture",fresh_until,None)
    with patch.object(access,"grant",return_value=pending):
        assert not access.status(auth,first,uid)["ready"]
        assert access.status(auth,first,uid)["reference"]!=access.status(auth,second,uid)["reference"]
    ready=access.Grant("owner","owner_access_fixture",fresh_until,access.pairing_ref(first))
    with patch.object(access,"grant",return_value=ready):
        assert access.status(auth,first,uid)["ready"] and not access.status(auth,second,uid)["ready"]
        with unittest.TestCase().assertRaisesRegex(Denied,"forbidden"):
            access.replace_login(auth,second,uid,new)
        fresh,receipt=access.replace_login(auth,first,uid,new)
        assert receipt=={"uid":uid,"role":"owner","username":"owner_access_fixture"}
        assert auth.me(fresh)==receipt
        for stale in (first,second):
            with unittest.TestCase().assertRaises(Denied):
                auth.me(stale)
    with unittest.TestCase().assertRaisesRegex(Denied,"invalid_credentials"):
        auth.login("owner",original,"owner-access-fixture")
    new_login=auth.login("owner_access_fixture",new,"owner-access-fixture")
    assert auth.me(new_login)==receipt
    return_grant=access.Grant("owner_access_fixture","owner",fresh_until,access.pairing_ref(new_login))
    with patch.object(access,"grant",return_value=return_grant):
        _, restored=access.replace_login(auth,new_login,uid,original)
    assert restored==principal
    print("OWNER ACCESS PASS: two browser sessions, scoped authorization, same UUID, old sessions revoked, new password login",flush=True)

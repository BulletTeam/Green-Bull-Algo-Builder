import unittest
from datetime import datetime, timedelta, timezone
from groww_session_cache import GrowwSessionCache


class Tests(unittest.TestCase):
    def test_restart_scope_and_deadline(self):
        now = [datetime(2026, 12, 2, 15, tzinfo=timezone.utc)]
        def runtime():
            return GrowwSessionCache(b"x"*32, lambda: now[0])
        exp = (now[0] + timedelta(hours=2)).isoformat()
        blob = runtime().encode("a", "acct", b"r", "fixture-issued", exp)
        self.assertNotIn(b"fixture-issued", blob)
        self.assertEqual(runtime().read("a", "acct", b"r", blob).access, "fixture-issued")
        for scope in (("b","acct",b"r"), ("a","other",b"r"), ("a","acct",b"changed")):
            self.assertIsNone(runtime().read(*scope, blob))
        self.assertIsNone(runtime().read("a", "acct", b"r", blob[:-1]))
        now[0] += timedelta(hours=2)
        self.assertIsNone(runtime().read("a", "acct", b"r", blob))

    def test_no_expiry_or_session(self):
        cache = GrowwSessionCache(b"x"*32)
        self.assertIsNone(cache.encode("a","acct",b"r","fixture-issued",None))
        self.assertIsNone(cache.read("a","acct",b"r",None))


    def test_invalid_cached_token_and_forged_deadline_not_reused(self):
        from credential_vault import seal
        now=datetime(2026,12,2,15,tzinfo=timezone.utc)
        cache=GrowwSessionCache(b"x"*32,lambda:now)
        expiry=(now+timedelta(hours=1)).isoformat()
        self.assertIsNone(cache.encode("a","acct",b"r","bad\nheader",expiry))
        for access,end in (("bad\nheader",expiry),("valid",(now+timedelta(days=3)).isoformat())):
            blob=seal(cache.key,cache.scope("a","acct",b"r"),
                      {"access":access,"verified":now.isoformat(),"expires":end})
            self.assertIsNone(cache.read("a","acct",b"r",blob))


    def test_authenticated_but_malformed_payload_and_clock_rollback(self):
        from credential_vault import seal
        from dataclasses import FrozenInstanceError
        now=[datetime(2026,12,2,15,tzinfo=timezone.utc)]
        cache=GrowwSessionCache(b"x"*32,lambda:now[0])
        expires=(now[0]+timedelta(hours=1)).isoformat()
        scope=cache.scope("a","acct",b"revision")
        payload={"access":"fixture-issued","verified":now[0].isoformat(),"expires":expires}
        for bad in (dict(payload,extra="unknown"),dict(payload,access="bad token"),
                    dict(payload,verified="2026-12-02T15:00:00"),dict(payload,expires="2026-12-02T16:00:00")):
            self.assertIsNone(cache.read("a","acct",b"revision",seal(cache.key,scope,bad)))
        blob=cache.encode("a","acct",b"revision","fixture-issued",expires)
        entry=cache.read("a","acct",b"revision",blob)
        self.assertNotIn("fixture-issued",repr(entry))
        with self.assertRaises(FrozenInstanceError):entry.access="replacement"
        now[0]-=timedelta(seconds=1)
        self.assertIsNone(cache.read("a","acct",b"revision",blob))

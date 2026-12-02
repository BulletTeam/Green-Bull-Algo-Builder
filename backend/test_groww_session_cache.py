import unittest
from datetime import datetime,timedelta,timezone
from groww_session_cache import GrowwSessionCache

class Tests(unittest.TestCase):
    def test_owner_revision_expiry_and_encrypted_storage(self):
        now=[datetime(2026,12,2,15,0,tzinfo=timezone.utc)]
        cache=GrowwSessionCache(b"x"*32,lambda:now[0])
        exp=(now[0]+timedelta(hours=2)).isoformat()
        self.assertTrue(cache.record("a","acct",b"revision","fixture-issued",exp))
        self.assertEqual(cache.access("a","acct",b"revision"),"fixture-issued")
        self.assertNotIn(b"fixture-issued",cache.items[("a","acct")][1])
        self.assertIsNone(cache.access("b","acct",b"revision"))
        self.assertIsNone(cache.access("a","acct",b"new"))
        now[0]+=timedelta(hours=2)
        self.assertIsNone(cache.access("a","acct",b"revision"))
    def test_unknown_expiry_and_explicit_discard(self):
        now=datetime(2026,12,2,15,0,tzinfo=timezone.utc)
        cache=GrowwSessionCache(b"x"*32,lambda:now)
        self.assertFalse(cache.record("a","acct",b"r","fixture-issued",None))
        self.assertTrue(cache.record("a","acct",b"r","fixture-issued",(now+timedelta(hours=1)).isoformat()))
        cache.discard(owner="a")
        self.assertIsNone(cache.status("a","acct",b"r"))

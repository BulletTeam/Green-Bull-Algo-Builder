import unittest
from datetime import datetime,timedelta,timezone
from broker_session_policy import IST,groww_deadline,Validity,SessionValidity

class Tests(unittest.TestCase):
    def test_daily_cutoff_and_earlier_expiry(self):
        now=datetime(2026,12,2,20,0,tzinfo=IST)
        cutoff=datetime(2026,12,3,6,0,tzinfo=IST)
        self.assertEqual(groww_deadline(now,"2026-12-04T12:00:00+05:30"),cutoff)
        self.assertEqual(groww_deadline(now,"2026-12-02T21:00:00"),now+timedelta(hours=1))
    def test_epoch_deadlines(self):
        now = datetime(2026, 12, 2, 20, tzinfo=IST)
        expiry = now + timedelta(hours=1)
        seconds = int(expiry.timestamp())
        self.assertEqual(groww_deadline(now, seconds), expiry)
        self.assertEqual(groww_deadline(now, seconds * 1000 + 123),
                         expiry + timedelta(milliseconds=123))
        self.assertEqual(groww_deadline(now, seconds + 86400),
                         now.replace(hour=6) + timedelta(days=1))
        for invalid in (True, 3600, seconds * 10, seconds * 100, seconds * 1000000,
                        int(now.timestamp()), float(seconds)):
            self.assertIsNone(groww_deadline(now, invalid))

    def test_before_six_and_expired_unknown(self):
        now=datetime(2026,12,3,5,0,tzinfo=IST)
        self.assertEqual(groww_deadline(now,"2026-12-04T00:00:00+05:30"),now+timedelta(hours=1))
        for value in (None,0,"unknown","2026-12-03T04:59:59+05:30"):
            self.assertIsNone(groww_deadline(now,value))
    def test_owner_revision_expiry_and_disconnect(self):
        now=datetime(2026,12,2,10,0,tzinfo=timezone.utc)
        v=Validity("owner-a","acct","groww","revision-a",now,now+timedelta(hours=1))
        r=SessionValidity()
        r.record(v,now)
        self.assertEqual(r.get("owner-a","acct","groww","revision-a",now),v)
        self.assertIsNone(r.get("owner-b","acct","groww","revision-a",now))
        self.assertIsNone(r.get("owner-a","acct","groww","revision-b",now))
        self.assertIsNone(r.get("owner-a","acct","kotak","revision-a",now))
        self.assertIsNone(r.get("owner-a","acct","groww","revision-a",v.expires_at))
        r.record(v,now);r.discard("owner-a","acct")
        self.assertIsNone(r.get("owner-a","acct","groww","revision-a",now))
    def test_capacity_never_silently_evicts_active_status(self):
        now=datetime(2026,12,2,10,0,tzinfo=timezone.utc)
        r=SessionValidity(1)
        r.record(Validity("a","acct","groww","r",now,now+timedelta(hours=1)),now)
        with self.assertRaises(ValueError):
            r.record(Validity("b","acct","kotak","r",now,now+timedelta(hours=1)),now)


    def test_native_validity_and_stale_renewal_cannot_overwrite_new_evidence(self):
        now=datetime(2026,12,2,10,tzinfo=timezone.utc)
        for provider in ("dhan","upstox","groww","kotak"):
            r=SessionValidity()
            active=Validity("owner","account",provider,"revision",now,now+timedelta(hours=1))
            r.record(active,now)
            older=Validity("owner","account",provider,"old",now-timedelta(seconds=1),now+timedelta(hours=2))
            with self.assertRaisesRegex(ValueError,"stale validity"):
                r.record(older,now)
            self.assertEqual(r.get("owner","account",provider,"revision",now),active)
            self.assertIsNone(r.get("owner","account",provider,"old",now))
            with self.assertRaises(ValueError):r.get("owner","account",provider,"revision",now.replace(tzinfo=None))
            self.assertIsNone(r.get("owner","account",provider,"revision",active.expires_at))


    def test_daily_cache_restart_and_expiry_never_extend_session(self):
        from groww_session_cache import GrowwSessionCache
        now=[datetime(2026,12,3,5,59,59,tzinfo=IST)]
        def cache():return GrowwSessionCache(b"x"*32,lambda:now[0])
        blob=cache().encode("owner","account",b"revision","fixture-issued",
                            "2026-12-04T08:00:00+05:30")
        issued=cache().read("owner","account",b"revision",blob)
        self.assertEqual(issued.expires_at,now[0]+timedelta(seconds=1))
        self.assertNotIn("fixture-issued",repr(issued))
        self.assertIsNone(cache().read("owner","account",b"new-revision",blob))
        now[0]+=timedelta(seconds=1)
        self.assertIsNone(cache().read("owner","account",b"revision",blob))

    def test_kotak_owner_denial_does_not_invalidate_or_extend_lease(self):
        from kotak_sessions import KotakSessions,TTL,COOLDOWN
        from desk_auth import Denied
        from uuid import uuid4
        owner,other,account=uuid4(),uuid4(),uuid4()
        now=[0];s=KotakSessions(lambda:now[0])
        token="a"*43
        s.put(token,account,owner,b"revision","https://fixture",{"Auth":"fixture"},auto=True)
        now[0]=COOLDOWN
        with self.assertRaises(Denied):s.take(token,account,other,b"revision")
        entry=s.take(token,account,owner,b"revision")
        self.assertEqual(entry.expires,TTL)
        now[0]=TTL
        self.assertFalse(s.valid(token,account,entry))
        self.assertTrue(s.claim_expired_auto(owner,account,b"revision"))
        self.assertFalse(s.claim_expired_auto(owner,account,b"revision"))

import unittest
import uuid
from desk_auth import Denied
from kotak_sessions import KotakSessions,TTL,COOLDOWN,CAPACITY,RENEW_GRACE

class Tests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.s=KotakSessions(lambda:self.now)
        self.token="a"*43
        self.account=uuid.uuid4()
        self.owner=uuid.uuid4()
        self.envelope=b"fixture-envelope"
    def put(self,auto=False):
        self.s.put(self.token,self.account,self.owner,self.envelope,"https://fixture",{"Auth":"fixture"},auto=auto)
    def take(self):
        return self.s.take(self.token,self.account,self.owner,self.envelope)
    def test_cooldown_and_absolute_expiry(self):
        self.put()
        with self.assertRaisesRegex(Denied,"rate_limited"):self.take()
        self.now=COOLDOWN
        entry=self.take()
        self.assertTrue(self.s.valid(self.token,self.account,entry))
        self.now=TTL
        self.assertFalse(self.s.valid(self.token,self.account,entry))
        with self.assertRaisesRegex(Denied,"kotak_session_required"):self.take()
    def test_session_isolation_and_rotation(self):
        self.put()
        self.now=COOLDOWN
        with self.assertRaisesRegex(Denied,"kotak_session_required"):
            self.s.take("b"*43,self.account,self.owner,self.envelope)
        with self.assertRaisesRegex(Denied,"kotak_session_required"):
            self.s.take(self.token,self.account,self.owner,b"changed")
        with self.assertRaisesRegex(Denied,"kotak_session_required"):self.take()
    def test_discard_and_capacity(self):
        self.put()
        self.s.discard(owner=self.owner)
        self.assertFalse(self.s.entries)
        for _ in range(CAPACITY+2):
            self.s.put(self.token,uuid.uuid4(),self.owner,self.envelope,"https://fixture",{})
        self.assertEqual(len(self.s.entries),CAPACITY)
        self.s.discard(token=self.token)
        self.assertFalse(self.s.entries)
    def test_auto_survives_normal_logout_and_isolated(self):
        self.put(auto=True)
        self.s.discard(token=self.token)
        self.assertEqual(self.s.auto_remaining(self.owner,self.account,self.envelope),TTL)
        other=uuid.uuid4()
        self.assertIsNone(self.s.auto_remaining(other,self.account,self.envelope))
        self.now=COOLDOWN
        with self.assertRaisesRegex(Denied,"kotak_session_required"):
            self.s.take("b"*43,self.account,other,self.envelope)
        entry=self.s.take("b"*43,self.account,self.owner,self.envelope)
        self.assertTrue(self.s.valid("b"*43,self.account,entry))
        self.s.discard(owner=self.owner)
        self.assertFalse(self.s.valid("b"*43,self.account,entry))
    def test_auto_rotation_expiry_and_disconnect(self):
        self.put(auto=True)
        self.assertIsNone(self.s.auto_remaining(self.owner,self.account,b"changed"))
        self.assertIsNone(self.s.auto_remaining(self.owner,self.account,self.envelope))
        self.put(auto=True)
        self.s.discard(owner=self.owner,account=self.account)
        self.assertIsNone(self.s.auto_remaining(self.owner,self.account,self.envelope))
        self.put(auto=True)
        self.now=TTL
        self.assertIsNone(self.s.auto_remaining(self.owner,self.account,self.envelope))

    def test_verified_account_proof_is_bounded_by_owner_envelope_and_expiry(self):
        self.put(auto=True)
        self.assertEqual(self.s.auto_status(self.owner,self.account,self.envelope),(TTL,False))
        self.s.put(self.token,self.account,self.owner,self.envelope,"https://fixture",
                   {"Auth":"fixture"},auto=True,account_verified=True)
        self.assertEqual(self.s.auto_status(self.owner,self.account,self.envelope),(TTL,True))
        self.assertIsNone(self.s.auto_status(uuid.uuid4(),self.account,self.envelope))
        self.assertIsNone(self.s.auto_status(self.owner,uuid.uuid4(),self.envelope))
        self.now=COOLDOWN
        self.assertIs(self.take().account_verified,True)
        self.assertIsNone(self.s.auto_status(self.owner,self.account,b"changed"))
        self.assertIsNone(self.s.auto_status(self.owner,self.account,self.envelope))
        self.s.put(self.token,self.account,self.owner,self.envelope,"https://fixture",
                   {"Auth":"fixture"},auto=True,account_verified=True)
        self.now+=TTL
        self.assertIsNone(self.s.auto_status(self.owner,self.account,self.envelope))

    def test_expired_auto_claim_once_without_session_material(self):
        self.put(auto=True)
        self.now=TTL
        with self.assertRaisesRegex(Denied,"kotak_session_required"):self.take()
        self.assertFalse(self.s.entries)
        self.assertNotIn("fixture",repr(self.s.expired_auto))
        self.assertTrue(self.s.claim_expired_auto(self.owner,self.account,self.envelope))
        self.assertFalse(self.s.claim_expired_auto(self.owner,self.account,self.envelope))

    def test_worker_requires_verified_auto_and_shares_cooldown(self):
        self.s.put(self.token,self.account,self.owner,self.envelope,"https://fixture",
                   {"Auth":"fixture"},account_verified=True)
        self.now=COOLDOWN
        with self.assertRaisesRegex(Denied,"kotak_session_required"):
            self.s.borrow_verified_worker(self.owner,self.account,self.envelope)
        self.put(auto=True)
        self.now+=COOLDOWN
        with self.assertRaisesRegex(Denied,"kotak_session_required"):
            self.s.borrow_verified_worker(self.owner,self.account,self.envelope)
        self.s.put(self.token,self.account,self.owner,self.envelope,"https://fixture",
                   {"Auth":"fixture"},auto=True,account_verified=True)
        with self.assertRaisesRegex(Denied,"rate_limited"):
            self.s.borrow_verified_worker(self.owner,self.account,self.envelope)
        self.now+=COOLDOWN
        lease=self.s.borrow_verified_worker(self.owner,self.account,self.envelope)
        self.assertTrue(self.s.verified_worker_valid(self.owner,self.account,self.envelope,lease))
        self.assertNotIn("fixture",repr(lease))
        with self.assertRaises(TypeError):lease.headers["Auth"]="mutated"
        with self.assertRaisesRegex(Denied,"rate_limited"):
            self.s.take("b"*43,self.account,self.owner,self.envelope)

    def test_worker_lease_is_fenced_by_profile_replacement_and_expiry(self):
        def put_verified():
            self.s.put(self.token,self.account,self.owner,self.envelope,"https://fixture",
                       {"Auth":"fixture"},auto=True,account_verified=True)
        put_verified()
        self.s.discard(token=self.token)
        self.now=COOLDOWN
        lease=self.s.borrow_verified_worker(self.owner,self.account,self.envelope)
        self.assertFalse(self.s.verified_worker_valid(self.owner,self.account,b"changed",lease))
        self.assertFalse(self.s.verified_worker_valid(uuid.uuid4(),self.account,self.envelope,lease))
        put_verified()
        self.assertFalse(self.s.verified_worker_valid(self.owner,self.account,self.envelope,lease))
        self.now+=COOLDOWN
        renewed=self.s.borrow_verified_worker(self.owner,self.account,self.envelope)
        self.now+=TTL
        self.assertFalse(self.s.verified_worker_valid(self.owner,self.account,self.envelope,renewed))

    def test_no_renewal_after_explicit_revocation_manual_or_grace(self):
        for kind in ("manual","stop","rotation","grace"):
            with self.subTest(kind=kind):
                self.s=KotakSessions(lambda:self.now)
                self.now=0
                self.put(auto=kind!="manual")
                self.now=TTL
                if kind=="stop":self.s.discard(owner=self.owner,account=self.account)
                if kind=="rotation":
                    self.assertFalse(self.s.claim_expired_auto(self.owner,self.account,b"changed"))
                if kind=="grace":self.now+=RENEW_GRACE
                self.assertFalse(self.s.claim_expired_auto(self.owner,self.account,self.envelope))

    def test_expiry_marker_survives_normal_logout_but_not_logout_all(self):
        self.put(auto=True)
        self.now=TTL
        self.s.discard(token=self.token)
        self.assertTrue(self.s.claim_expired_auto(self.owner,self.account,self.envelope))
        self.now=0
        self.put(auto=True)
        self.now=TTL
        self.s.discard(owner=self.owner)
        self.assertFalse(self.s.claim_expired_auto(self.owner,self.account,self.envelope))


    def test_unauthorized_take_does_not_revoke_owner_or_mutate_headers(self):
        self.put()
        self.now=COOLDOWN
        with self.assertRaisesRegex(Denied,"kotak_session_required"):
            self.s.take(self.token,self.account,uuid.uuid4(),self.envelope)
        entry=self.take()
        entry.headers["Auth"]="changed"
        self.now+=COOLDOWN
        fresh=self.take()
        self.assertEqual(fresh.headers["Auth"],"fixture")
        self.assertTrue(self.s.valid(self.token,self.account,entry))
        self.s.discard(owner=self.owner)
        self.assertFalse(self.s.valid(self.token,self.account,entry))


    def test_concurrent_refresh_leases_and_rotation_are_isolated(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        self.put(auto=True)
        self.now=COOLDOWN
        barrier=Barrier(4)
        def acquire(_):
            barrier.wait()
            try:return self.take()
            except Denied as exc:return exc.code
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(acquire,range(4)))
        entries=[x for x in results if not isinstance(x,str)]
        self.assertEqual(len(entries),1)
        self.assertEqual(results.count("rate_limited"),3)
        lease=entries[0]
        lease.headers["Auth"]="mutated"
        self.now+=COOLDOWN
        self.assertEqual(self.take().headers["Auth"],"fixture")
        self.s.put(self.token,self.account,self.owner,b"rotated","https://fixture",
                   {"Auth":"new-fixture"},auto=True)
        self.assertFalse(self.s.valid(self.token,self.account,lease))
        self.assertEqual(self.s.auto_remaining(self.owner,self.account,b"rotated"),TTL)
        self.s.discard(owner=self.owner)
        self.assertFalse(self.s.claim_expired_auto(self.owner,self.account,b"rotated"))

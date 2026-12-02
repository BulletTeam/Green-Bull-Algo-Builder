import unittest
import uuid
from desk_auth import Denied
from kotak_sessions import KotakSessions,TTL,COOLDOWN,CAPACITY

class Tests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.s=KotakSessions(lambda:self.now)
        self.token="a"*43
        self.account=uuid.uuid4()
        self.owner=uuid.uuid4()
        self.envelope=b"fixture-envelope"
    def put(self):
        self.s.put(self.token,self.account,self.owner,self.envelope,"https://fixture",{"Auth":"fixture"})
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

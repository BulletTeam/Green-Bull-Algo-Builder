import unittest
from dataclasses import replace
from threading import Event
from time import monotonic_ns
from uuid import uuid4
from dedicated_feed_worker import DedicatedFeedRegistry, FeedKey, FeedError
from feed_failover import Source, select_observation


class Tests(unittest.TestCase):
    def setUp(self):
        self.r=DedicatedFeedRegistry();self.addCleanup(self.r.close)
        owner=uuid4()
        self.a=Source(owner,uuid4(),'kotak','a'*64,'nse_cm','1')
        self.b=Source(owner,uuid4(),'groww','b'*64,'nse_cm','2')

    def start(self,s,price):
        ready=Event()
        def runner(ctx):
            g=ctx.connected()
            ctx.publish(g,[dict(segment=s.segment,token=s.token,ltp=price,execution_eligible=False)],monotonic_ns())
            ready.set();ctx.cancel.wait(5)
        self.r.start(FeedKey(s.owner,s.account,s.provider),s.revision,runner)
        self.assertTrue(ready.wait(2))

    def select(self,a=None,b=None):
        return select_observation(self.r,a or self.a,b or self.b,60000)

    def test_primary_backup_unavailable(self):
        self.start(self.a,'100');self.start(self.b,'200')
        self.assertEqual(self.select()['role'],'primary')
        self.r.stop(FeedKey(self.a.owner,self.a.account,self.a.provider),self.a.revision)
        row=self.select();self.assertEqual((row['role'],row['tick']['ltp']),('backup','200'))
        self.assertFalse(row['execution_eligible']);self.assertFalse(row['continuity_verified'])
        self.r.stop(FeedKey(self.b.owner,self.b.account,self.b.provider),self.b.revision)
        self.assertEqual(self.select()['role'],'unavailable')

    def test_no_cross_owner(self):
        with self.assertRaises(ValueError):self.select(b=replace(self.b,owner=uuid4()))

    def test_revision_mismatch_denies_fallback(self):
        self.start(self.a,'100');self.start(self.b,'200')
        with self.assertRaises(FeedError):self.select(a=replace(self.a,revision='c'*64))

    def test_missing_mapping_does_not_guess_token(self):
        self.start(self.a,'100')
        self.assertEqual(self.select(a=replace(self.a,token='99'))['role'],'unavailable')

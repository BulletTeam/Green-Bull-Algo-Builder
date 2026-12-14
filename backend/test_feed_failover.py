import unittest
from dataclasses import replace
from threading import Event
from time import monotonic_ns
from uuid import uuid4
from dedicated_feed_worker import DedicatedFeedRegistry, FeedKey, FeedError
from feed_failover import Source, select_observation, select_sources, allocate_subscriptions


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

    def test_backup_must_have_distinct_account_and_equivalent_segment(self):
        for backup in (replace(self.b,account=self.a.account),replace(self.b,segment='bse_cm')):
            with self.subTest(backup=backup),self.assertRaises(ValueError):
                self.select(b=backup)
        for age in (True,0,60001):
            with self.assertRaises(ValueError):select_observation(self.r,self.a,None,age)

    def test_malformed_primary_provenance_never_falls_through(self):
        from unittest.mock import Mock
        row=dict(segment=self.a.segment,token=self.a.token,execution_eligible=False,
                 feed_generation=1,local_receipt_age_ms=1)
        for patch in (dict(token='999'),dict(execution_eligible=True),
                      dict(feed_generation=None),dict(feed_generation=True),dict(feed_generation=0),
                      dict(local_receipt_age_ms=float('nan')),
                      dict(local_receipt_age_ms=501)):
            registry=Mock();registry.latest.return_value=dict(row,**patch)
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                select_observation(registry,self.a,self.b,500)
            registry.latest.assert_called_once()

    def test_backup_receives_its_own_mapping_and_freshness_budget(self):
        from unittest.mock import Mock, call

        backup_tick=dict(segment=self.b.segment,token=self.b.token,ltp='200',
                         local_receipt_age_ms=500,feed_generation=3,execution_eligible=False)
        primary_call=call(FeedKey(self.a.owner,self.a.account,self.a.provider),self.a.revision,
                          self.a.segment,self.a.token,500)
        backup_call=call(FeedKey(self.b.owner,self.b.account,self.b.provider),self.b.revision,
                         self.b.segment,self.b.token,500)
        # No current primary observation: use a separately mapped backup,
        # not the primary token, account, credential revision or cache age.
        registry=Mock()
        registry.latest.side_effect=[None,backup_tick]
        result=select_observation(registry,self.a,self.b,500)
        self.assertEqual(registry.latest.call_args_list,[primary_call,backup_call])
        self.assertEqual((result['role'],result['provider'],result['tick']['ltp']),('backup','groww','200'))
        self.assertIs(result['continuity_verified'],False)
        self.assertIs(result['execution_eligible'],False)

        for changes in (dict(token=self.a.token),dict(local_receipt_age_ms=501),
                        dict(feed_generation=0),dict(execution_eligible=True)):
            with self.subTest(changes=changes):
                registry.reset_mock()
                registry.latest.side_effect=[None,dict(backup_tick,**changes)]
                with self.assertRaisesRegex(ValueError,'observation provenance'):
                    select_observation(registry,self.a,self.b,500)
                self.assertEqual(registry.latest.call_args_list,[primary_call,backup_call])


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.owner=uuid4()
        self.keys=[FeedKey(self.owner,uuid4(),p) for p in ('kotak','upstox','groww')]
        self.ids=[uuid4() for _ in range(4)]
    def source(self,n,i,segment='nse_cm'):
        k=self.keys[n]
        token=('NSE_EQ|'+str(i) if k.provider=='upstox' else str(i))
        return Source(k.owner,k.account,k.provider,str(n+1)*64,segment,token)

    def test_three_broker_capacity_and_priority_with_reallocation(self):
        a,b,c,d=self.ids
        mappings={a:(self.source(0,1),self.source(1,1)),
                  b:(self.source(0,2),),
                  c:(self.source(1,3),self.source(2,3)),
                  d:(self.source(0,4),)}
        caps=dict.fromkeys(self.keys,1)
        p=allocate_subscriptions(self.owner,mappings,caps,priority=[a,b])
        self.assertEqual(set(p['assignments']),{a,b,c})
        self.assertEqual(p['unassigned'],(d,))
        self.assertEqual(p['usage'],caps)
        self.assertEqual(p['assignments'][a].provider,'upstox')
        self.assertFalse(p['coverage_verified'])
        self.assertFalse(p['execution_eligible'])
        caps[self.keys[0]]=0
        p=allocate_subscriptions(self.owner,mappings,caps,priority=[a,b])
        self.assertEqual(set(p['assignments']),{a,c})
        self.assertEqual(set(p['unassigned']),{b,d})

    def test_large_universe_never_exceeds_capacity_or_duplicates(self):
        ids=[uuid4() for _ in range(2648)]
        mappings={i:tuple(self.source(n,j) for n in range(3)) for j,i in enumerate(ids)}
        caps=dict(zip(self.keys,(1200,1000,448)))
        p=allocate_subscriptions(self.owner,mappings,caps)
        self.assertEqual(len(p['assignments']),2648)
        self.assertEqual(p['usage'],caps)
        self.assertEqual(p['unassigned'],())

    def test_unmapped_and_ambiguous_or_cross_owner_fail_closed(self):
        a,b,*_=self.ids
        caps=dict.fromkeys(self.keys,1)
        src=self.source(0,1)
        p=allocate_subscriptions(self.owner,{a:()},caps)
        self.assertEqual(p['unassigned'],(a,))
        for m in ({a:(src,),b:(src,)},{a:(replace(src,owner=uuid4()),)},
                  {a:(src,),b:(replace(src,revision='f'*64,token='3'),)}):
            with self.assertRaises(ValueError):allocate_subscriptions(self.owner,m,caps)
        with self.assertRaises(ValueError):allocate_subscriptions(self.owner,{a:(src,)},{self.keys[0]:True})
        with self.assertRaises(ValueError):replace(self.source(1,1),token='BSE_EQ|1')

    def test_third_provider_selected_only_after_both_unavailable(self):
        from unittest.mock import Mock
        sources=tuple(self.source(n,1) for n in range(3))
        r=Mock()
        r.latest.side_effect=[None,None,dict(segment='nse_cm',token='1',ltp='100',execution_eligible=False,
                                             local_receipt_age_ms=1,feed_generation=1)]
        result=select_sources(r,sources)
        self.assertEqual(result['provider'],'groww')
        self.assertFalse(result['execution_eligible'])
        self.assertEqual(r.latest.call_count,3)

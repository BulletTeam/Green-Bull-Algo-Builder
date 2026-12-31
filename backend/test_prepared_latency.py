"""Bounded fixed-label measured process telemetry, not device latency."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event
from time import monotonic,sleep
from unittest import TestCase
from gb_backend.ai.prepared_math import PreparedMath,PreparedBusy,PUBLIC_METHODS,LATENCY_SAMPLES,background_preparation


class PreparedLatencyTests(TestCase):
    def test_fixed_domain_only_bounded_samples_and_parity(self):
        cache=PreparedMath(max_entries=4)
        method='daily-metrics-v1'
        cold=cache.get(method,['public observed source'],lambda:{'result':7})
        for _ in range(LATENCY_SAMPLES+17):
            self.assertEqual(cache.get(method,['public observed source'],lambda:self.fail('cache recomputed')),cold)
        # Arbitrary private labels and source data may never enter telemetry.
        cache.get('PRIVATE_OWNER_LABEL',{'private':'PRIVATE_SOURCE_VALUE'},lambda:{'private':'PRIVATE_RESULT'})
        summary=cache.stats();self.assertEqual(set(summary['domains']),set(PUBLIC_METHODS))
        d=summary['domains'][method]
        self.assertEqual(d['requests'],LATENCY_SAMPLES+18)
        self.assertEqual(d['warm_hits'],LATENCY_SAMPLES+17);self.assertEqual(d['cold_leaders'],1)
        self.assertEqual(d['warm']['samples'],LATENCY_SAMPLES);self.assertEqual(d['cold']['samples'],1)
        self.assertEqual(d['admission']['samples'],1);self.assertEqual(d['joined_latency']['samples'],0)
        self.assertIsNone(d['joined_latency']['p50_ms'])
        for kind in ('warm','cold','admission'):
            p=d[kind];self.assertTrue(0<=p['p50_ms']<=p['p95_ms']<=p['p99_ms'])
        raw=json.dumps(summary)
        for value in ('PRIVATE_OWNER_LABEL','PRIVATE_SOURCE_VALUE','PRIVATE_RESULT','public observed source'):
            self.assertNotIn(value,raw)

    def test_join_queue_rejection_deferral_errors_are_separate(self):
        cache=PreparedMath(max_inflight=1,max_pending=1,wait_seconds=1)
        method='chart-sma-v1';other='scan-configurable-indicator-v1';entered=Event();release=Event()
        def blocked():entered.set();self.assertTrue(release.wait(3));return 41
        with ThreadPoolExecutor(max_workers=2) as ex:
            leader=ex.submit(cache.get,method,[1],blocked)
            try:
                self.assertTrue(entered.wait(2))
                follower=ex.submit(cache.get,method,[1],lambda:self.fail('duplicate calculation'))
                deadline=monotonic()+1
                while not cache.stats()['pending'] and monotonic()<deadline:sleep(.001)
                self.assertEqual(cache.stats()['pending'],1)
                with self.assertRaises(PreparedBusy):cache.get(other,[2],lambda:self.fail('queue over-admitted'))
                with background_preparation(),self.assertRaises(PreparedBusy):cache.get(other,[3],lambda:self.fail('background over-admitted'))
            finally:release.set()
            self.assertEqual(leader.result(3),41);self.assertEqual(follower.result(3),41)
        with self.assertRaises(ValueError):cache.get(other,[4],lambda:(_ for _ in ()).throw(ValueError('fixture')))
        d=cache.stats()['domains'];self.assertEqual(d[method]['cold_leaders'],1);self.assertEqual(d[method]['joined'],1)
        self.assertEqual(d[method]['joined_latency']['samples'],1);self.assertEqual(d[other]['rejected'],1)
        self.assertEqual(d[other]['deferred'],1);self.assertEqual(d[other]['errors'],1)
        self.assertEqual(d[other]['admission']['samples'],3)
        self.assertEqual(cache.stats()['running'],0)

from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest import TestCase
from unittest.mock import patch

from gb_backend.ai.instrument_research import summarize,chart_sma_series
from gb_backend.ai.research_risk import risk_metrics
from gb_backend.ai.prepared_math import PreparedMath,public_disk_key,public_math_fingerprint,background_preparation
from gb_backend.ai.prepared_public_store import PublicPreparedStore
from gb_backend.ai.workspace_research import analyze
from gb_backend.ai.research_evidence import canonical
from gb_backend.database.pg_market import MarketMixin


def bars(n=60):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),open=str(100+i),high=str(102+i),low=str(99+i),close=str(101+i),volume='1000',fetched_at='2025-03-04T18:00:00+05:30',price_basis='unadjusted') for i in range(n)]


class PublicPreparedStoreTests(TestCase):
    def test_restart_correction_exact_parity_and_private_bypass(self):
        rows=bars();expected={**summarize(rows),**risk_metrics(rows)}
        with TemporaryDirectory() as d:
            store=PublicPreparedStore(Path(d)/'prepared');first=PreparedMath();first.set_public_store(store)
            # Each cold request fingerprints its complete authorized input once.
            with patch.object(first,'key',wraps=first.key) as fingerprint:
                self.assertEqual(first.public_daily('daily-metrics-v1',rows),expected)
                self.assertEqual(first.public_daily('chart-sma-v1',rows),chart_sma_series(rows))
                self.assertEqual(fingerprint.call_count,2)
                self.assertEqual([call.args[0] for call in fingerprint.call_args_list],['daily-metrics-v1','chart-sma-v1'])
            self.assertEqual(first.stats()['durable_writes'],2)
            self.assertEqual(first.stats()['domains']['daily-metrics-v1']['durable_writes'],1)
            self.assertEqual(first.stats()['domains']['chart-sma-v1']['durable_writes'],1)
            # Generic private calls, even if their names look similar, cannot enter disk.
            first.get('private-portfolio-v1',{'owner':'PRIVATE'},lambda:{'secret':'NEVER_PERSIST'})
            self.assertEqual(len(list(store.directory.iterdir())),2)
            with patch('gb_backend.ai.instrument_research.summarize',side_effect=AssertionError('unexpected recompute')):
                second=PreparedMath();second.set_public_store(PublicPreparedStore(store.directory))
                with patch.object(second,'key',wraps=second.key) as fingerprint:
                    self.assertEqual(second.public_daily('daily-metrics-v1',rows),expected)
                    self.assertEqual(fingerprint.call_count,1)
                self.assertEqual(second.stats()['durable_hits'],1)
                self.assertEqual(second.stats()['domains']['daily-metrics-v1']['durable_hits'],1)
                self.assertEqual(second.stats()['domains']['chart-sma-v1']['durable_hits'],0)
            changed=deepcopy(rows);changed[-1]['close']='160.5';changed[-1]['fetched_at']='2025-03-05T18:00:00+05:30'
            correction=second.public_daily('daily-metrics-v1',changed)
            self.assertEqual(correction,{**summarize(changed),**risk_metrics(changed)})
            self.assertNotEqual(correction,expected)
            self.assertEqual(second.stats()['durable_hits'],1)
            for p in store.directory.iterdir():
                self.assertNotIn('PRIVATE',p.read_text());self.assertNotIn('NEVER_PERSIST',p.read_text());self.assertNotIn('fetched_at',p.read_text())

    def test_implementation_fingerprint_prevents_old_durable_hit(self):
        rows=bars();self.assertEqual(len(public_math_fingerprint()),32)
        with TemporaryDirectory() as d:
            store=PublicPreparedStore(Path(d)/'prepared')
            first=PreparedMath();first.set_public_store(store)
            expected=first.public_daily('daily-metrics-v1',rows)
            source_key,_=first.key('daily-metrics-v1',rows);old=public_disk_key(source_key)
            self.assertIsNotNone(store.get('daily-metrics-v1',old))
            with patch('gb_backend.ai.prepared_math.public_math_fingerprint',return_value=b'X'*32):
                new=public_disk_key(source_key);self.assertNotEqual(new,old)
                fresh=PreparedMath();fresh.set_public_store(store)
                self.assertEqual(fresh.public_daily('daily-metrics-v1',rows),expected)
                self.assertEqual(fresh.stats()['durable_hits'],0)
                self.assertEqual(fresh.stats()['durable_writes'],1)
                self.assertIsNotNone(store.get('daily-metrics-v1',new))
            with patch('gb_backend.ai.prepared_math.public_math_fingerprint',return_value=None):
                no_source=PreparedMath();no_source.set_public_store(store)
                self.assertFalse(no_source.stats()['durable_enabled'])
                self.assertEqual(no_source.public_daily('daily-metrics-v1',rows),expected)

    def test_corruption_expiry_size_symlink_and_process_recovery(self):
        rows=bars();clock=[int(time())]
        with TemporaryDirectory() as d:
            directory=Path(d)/'prepared';store=PublicPreparedStore(directory,max_entries=2,ttl_seconds=3,clock=lambda:clock[0])
            first=PreparedMath();first.set_public_store(store)
            expected=first.public_daily('daily-metrics-v1',rows)
            source_key,_=PreparedMath.key('daily-metrics-v1',rows);key=public_disk_key(source_key);entry=directory/(key.hex()+'.json')
            entry.write_bytes(b'corrupt');self.assertIsNone(store.get('daily-metrics-v1',key))
            other=PreparedMath();other.set_public_store(store)
            self.assertEqual(other.public_daily('daily-metrics-v1',rows),expected)
            self.assertEqual(other.stats()['durable_hits'],0)
            before=other.stats()
            def fail(outcome,apply):apply();raise RuntimeError('failed journal')
            with self.assertRaises(RuntimeError):other.invalidate_idle(fail)
            self.assertEqual(other.stats(),before)
            other.invalidate_idle(lambda outcome,apply:apply())
            self.assertFalse(other.stats()['durable_enabled'])
            self.assertEqual(other.public_daily('daily-metrics-v1',rows),expected)
            self.assertEqual(other.stats()['durable_hits'],0)
            self.assertIsNotNone(store.get('daily-metrics-v1',key)) # process recovery never deletes disk
            clock[0]+=4
            self.assertIsNone(store.get('daily-metrics-v1',key))
            for i in range(3):
                current=bars(20+i);cache=PreparedMath();cache.set_public_store(store)
                cache.public_daily('chart-sma-v1',current)
            self.assertLessEqual(len(list(directory.iterdir())),2)
            self.assertTrue(all(p.stat().st_size<=store.MAX_ENTRY and p.stat().st_mode&0o077==0 for p in directory.iterdir()))
            bad=directory/('f'*64+'.json');bad.symlink_to('/dev/null')
            self.assertIsNone(store.get('daily-metrics-v1',bytes.fromhex('f'*64)))
            self.assertFalse(store.put('daily-metrics-v1',key,expected))
            self.assertTrue(bad.is_symlink())

    def test_financial_revision_reuses_exact_observation_dependency_and_report_parity(self):
        data=dict(bars=bars(),source='stored_yahoo_daily',symbol='FIXTURE',exchange='NSE',instrument={'id':'fixture','isin':'fixture'},status='stored_history',facts=[])
        today=date(2026,1,1);cache=PreparedMath()
        def prepared_metrics(rows):return cache.public_daily('daily-metrics-v1',rows)
        with patch('gb_backend.ai.prepared_math.PUBLIC_MATH',cache),patch('gb_backend.ai.prepared_math.prepared_daily_metrics',prepared_metrics):
            cold=MarketMixin._prepare_workspace_report(data,'daily',60,today)
            direct=analyze(data,'daily',60,today=today)
            self.assertEqual(cold,{**direct,'evidence_sha256':canonical(direct)[1]})
            warm=MarketMixin._prepare_workspace_report(data,'daily',60,today)
            self.assertEqual(warm,cold)
            before=cache.stats()
            data['facts']=[{'dataset':'info','metric':'pe','value':'12'}]
            revised=MarketMixin._prepare_workspace_report(data,'daily',60,today)
            direct=analyze(data,'daily',60,today=today)
            self.assertEqual(revised,{**direct,'evidence_sha256':canonical(direct)[1]})
            self.assertNotEqual(revised['evidence_sha256'],cold['evidence_sha256'])
            after=cache.stats()
            self.assertEqual(after['hit'],before['hit']+1) # unchanged bar dependency
            self.assertEqual(after['miss'],before['miss']+1) # full report changes only
            data['bars'][-1]['close']='160.5'
            corrected=MarketMixin._prepare_workspace_report(data,'daily',60,today)
            self.assertNotEqual(corrected['evidence_sha256'],revised['evidence_sha256'])
            self.assertEqual(cache.stats()['miss'],after['miss']+2) # changed bars and report

    def test_cached_source_is_not_capability_and_late_revocation_fails_closed(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from desk_auth import Denied
        from unittest.mock import Mock
        fixture=SimpleNamespace(identity=SimpleNamespace(transaction=lambda:nullcontext(None)))
        fixture.principal=Mock(side_effect=[{'uid':'alice'},Denied('authentication_required')])
        fixture._stored_instrument_research=Mock(return_value={'metrics':{'sma20':'100.0000'}})
        with self.assertRaises(Denied):MarketMixin.instrument_research(fixture,'fixture-token',{'symbol':'FIXTURE','exchange':'NSE'})
        self.assertEqual(fixture.principal.call_count,2)
        fixture._stored_instrument_research.assert_called_once()
        fixture.principal=Mock(side_effect=Denied('authentication_required'))
        fixture._stored_instrument_research.reset_mock()
        with self.assertRaises(Denied):MarketMixin.instrument_research(fixture,'fixture-token',{'symbol':'FIXTURE','exchange':'NSE'})
        fixture._stored_instrument_research.assert_not_called()

    def test_reviewed_action_owner_gate_survives_cache_and_role_change(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from desk_auth import Denied
        from unittest.mock import Mock
        fixture=SimpleNamespace(identity=SimpleNamespace(transaction=lambda:nullcontext(None)))
        fixture.principal=Mock(side_effect=[{'uid':'alice','role':'owner'},{'uid':'alice','role':'trader'}])
        fixture._stored_instrument_research=Mock(return_value={'metrics':{'sma20':'100.0000'},'reviewed_actions':[]})
        with self.assertRaises(Denied):MarketMixin.instrument_research(fixture,'fixture-token',{'symbol':'FIXTURE','exchange':'NSE'},include_reviewed_actions=True)
        self.assertTrue(fixture._stored_instrument_research.call_args.kwargs['include_reviewed_actions'])
        fixture.principal=Mock(return_value={'uid':'alice','role':'trader'})
        fixture._stored_instrument_research.reset_mock()
        with self.assertRaises(Denied):MarketMixin.instrument_research(fixture,'fixture-token',{'symbol':'FIXTURE','exchange':'NSE'},include_reviewed_actions=True)
        fixture._stored_instrument_research.assert_not_called()

    def test_background_public_sweep_preserves_foreground_restart_cache_and_promotes_exact_warm_result(self):
        method='daily-metrics-v1'
        foreground=[bars(21),bars(22)]
        backgrounds=[bars(23),bars(24),bars(25),bars(26)]
        expected=[{**summarize(rows),**risk_metrics(rows)} for rows in foreground+backgrounds]
        with TemporaryDirectory() as d:
            store=PublicPreparedStore(Path(d)/'prepared',max_entries=2)
            first=PreparedMath();first.set_public_store(store)
            for rows,value in zip(foreground,expected):self.assertEqual(first.public_daily(method,rows),value)
            files={p.name:p.read_bytes() for p in store.directory.iterdir()}
            self.assertEqual(len(files),2);self.assertEqual(first.stats()['durable_writes'],2)
            # This is the same preparation context and canonical numerical
            # callback used when the research monitor sweeps the catalog.
            with background_preparation():
                for rows,value in zip(backgrounds,expected[2:]):
                    self.assertEqual(first.public_daily(method,rows),value)
            self.assertEqual({p.name:p.read_bytes() for p in store.directory.iterdir()},files)
            self.assertEqual(first.stats()['durable_writes'],2)
            self.assertEqual(first.stats()['domains'][method]['durable_writes'],2)
            restarted=PreparedMath();restarted.set_public_store(store)
            with patch('gb_backend.ai.instrument_research.summarize',side_effect=AssertionError('foreground restart recomputed')):
                # Read-only background lookup of an existing durable value
                # remains a real hit, never another write.
                with background_preparation():
                    self.assertEqual(restarted.public_daily(method,foreground[0]),expected[0])
                self.assertEqual(restarted.public_daily(method,foreground[1]),expected[1])
            self.assertEqual(restarted.stats()['durable_hits'],2)
            self.assertEqual(restarted.stats()['durable_writes'],0)
            self.assertEqual({p.name:p.read_bytes() for p in store.directory.iterdir()},files)
            # Explicit foreground access to an exact warmed canonical
            # background result promotes it once, without recomputation.
            with patch('gb_backend.ai.instrument_research.summarize',side_effect=AssertionError('warm promotion recomputed')):
                self.assertEqual(first.public_daily(method,backgrounds[-1]),expected[-1])
                self.assertEqual(first.public_daily(method,backgrounds[-1]),expected[-1])
            self.assertEqual(first.stats()['durable_writes'],3)
            key,_=PreparedMath.key(method,backgrounds[-1])
            self.assertEqual(store.get(method,public_disk_key(key)),expected[-1])
            self.assertEqual(len(list(store.directory.iterdir())),2)

    def test_foreground_follower_promotes_background_canonical_flight_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from time import monotonic,sleep
        method='daily-metrics-v1';rows=bars(30);expected={**summarize(rows),**risk_metrics(rows)}
        entered,release=Event(),Event()
        def blocked(data):
            entered.set()
            if not release.wait(5):raise RuntimeError('fixture blocked')
            return summarize(data)
        with TemporaryDirectory() as d:
            store=PublicPreparedStore(Path(d)/'prepared')
            cache=PreparedMath(wait_seconds=5);cache.set_public_store(store)
            def background():
                with background_preparation():return cache.public_daily(method,rows)
            with patch('gb_backend.ai.instrument_research.summarize',side_effect=blocked),ThreadPoolExecutor(max_workers=2) as pool:
                leader=pool.submit(background)
                try:
                    self.assertTrue(entered.wait(2))
                    follower=pool.submit(cache.public_daily,method,rows)
                    deadline=monotonic()+2
                    while cache.stats()['joined']!=1 and monotonic()<deadline:sleep(.01)
                    self.assertEqual(cache.stats()['joined'],1)
                finally:release.set()
                self.assertEqual(leader.result(timeout=5),expected)
                self.assertEqual(follower.result(timeout=5),expected)
            self.assertEqual(cache.stats()['durable_writes'],1)
            self.assertEqual(cache.stats()['domains'][method]['durable_writes'],1)
            key,_=PreparedMath.key(method,rows)
            self.assertEqual(store.get(method,public_disk_key(key)),expected)

    def test_generic_cache_result_never_gains_durable_authority_from_public_warm_hit(self):
        method='daily-metrics-v1';rows=bars(32)
        # Even a shape-compatible generic cached value is not evidence that
        # the canonical public numerical callback actually produced it.
        expected={**summarize(rows),**risk_metrics(rows)}
        with TemporaryDirectory() as d:
            store=PublicPreparedStore(Path(d)/'prepared')
            cache=PreparedMath();cache.set_public_store(store)
            self.assertEqual(cache.get(method,rows,lambda:expected),expected)
            self.assertEqual(cache.public_daily(method,rows),expected)
            self.assertEqual(cache.stats()['durable_writes'],0)
            self.assertEqual(list(store.directory.iterdir()),[])

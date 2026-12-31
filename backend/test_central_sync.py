import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import central_sync as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.path = self.home / 'state.json'
    def tearDown(self): self.tmp.cleanup()
    def plan(self, env=None): return m.plan(self.home, env or {}, dt.date(2026,12,1))
    def test_guardian_gap_operator_requires_both_opt_ins_and_preserves_pause(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        identity=Mock(service='identity');market=Mock()
        connection=Mock();identity.transaction.return_value=nullcontext(connection)
        connection.execute.return_value.scalar_one_or_none.return_value=False
        identity_factory=Mock(return_value=identity);market_factory=Mock(return_value=market)
        repair=Mock(return_value=dict(state='idle',requested=0,recovered=0,pending=0))
        def invoke():return m.guardian_gap_repair_once(self.home,10**9,identity_factory=identity_factory,pool_factory=market_factory,repair=repair)
        with patch.object(m,'live_recovery_enabled',return_value=False):
            self.assertEqual(invoke()['state'],'paused')
            identity_factory.assert_not_called()
        with patch.object(m,'live_recovery_enabled',return_value=True),patch.object(m,'ingestion_guard',return_value='paused'):
            self.assertEqual(invoke()['state'],'paused')
            identity_factory.assert_not_called()
        with patch.object(m,'live_recovery_enabled',return_value=True),patch.object(m,'ingestion_guard',return_value=None):
            self.assertEqual(invoke()['state'],'paused')
            market_factory.assert_not_called();repair.assert_not_called()
            connection.execute.return_value.scalar_one_or_none.return_value=True
            self.assertEqual(invoke()['state'],'idle')
            market_factory.assert_called_once();repair.assert_called_once()
            market.dispose.assert_called_once()
        self.assertEqual(identity.dispose.call_count,2)

    def test_no_token(self):
        self.assertEqual([j[0] for j in self.plan()], ['universe','equity_prices','equity_fundamentals','shareholding','normalize'])
    def test_both(self):
        (self.home/'upstox_token.txt').touch(); (self.home/'gb_gaps.db').touch()
        names = [j[0] for j in self.plan({'DHAN_ACCESS_TOKEN':'fake'})]
        self.assertLess(names.index('manifest'), names.index('dhan'))
        self.assertLess(names.index('upstox_spot'), names.index('upstox_options'))
        self.assertLess(names.index('audit'), names.index('queue'))
    def test_upstox_backfill_reruns_every_fifteen_minutes_only_with_archive(self):
        (self.home/'upstox_token.txt').touch()
        slow={j[0]:j[2] for j in self.plan()}
        self.assertEqual([slow[k] for k in ('upstox_spot','upstox_futures','upstox_options')],[86400]*3)
        (self.home/'.pg_archive_sync.enabled').touch()
        fast={j[0]:j[2] for j in self.plan()}
        self.assertEqual([fast[k] for k in ('upstox_spot','upstox_futures','upstox_options')],[900]*3)
    def test_private_token(self):
        p=self.home/'dhan_access_token.txt'; p.write_text('fake'); p.chmod(0o644)
        self.assertNotIn('DHAN_ACCESS_TOKEN',m.environment(self.home,{}))
        p.chmod(0o600); self.assertEqual(m.environment(self.home,{})['DHAN_ACCESS_TOKEN'],'fake')
    def test_token_symlink_and_oversized_file_not_read(self):
        target=self.home/'target';target.write_text('fixture');target.chmod(0o600)
        token=self.home/'dhan_access_token.txt';token.symlink_to(target)
        self.assertNotIn('DHAN_ACCESS_TOKEN',m.environment(self.home,{}))
        token.unlink();token.write_text('x'*8193);token.chmod(0o600)
        self.assertNotIn('DHAN_ACCESS_TOKEN',m.environment(self.home,{}))

    def test_journal_atomic_write_and_symlink_refusal(self):
        target=self.home/'target';target.write_text('untouched')
        self.path.symlink_to(target)
        with self.assertRaises(PermissionError):m.save(self.path,{})
        self.assertEqual(target.read_text(),'untouched')
        self.path.unlink()
        m.save(self.path,{'universe':dict(at=100,status='failed')})
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        self.assertEqual(json.loads(self.path.read_text())['universe']['status'],'failed')

    def test_journal_failure_keeps_previous_scheduler_state(self):
        state={}
        with patch.object(m,'save',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):
                m.cycle(self.plan(),state,self.path,lambda *a:'exited_zero',lambda:100000)
        self.assertEqual(state,{})
        m.cycle(self.plan(),state,self.path,lambda *a:'unknown',lambda:100000)
        self.assertEqual(state['universe']['status'],'failed')

    def test_dependencies(self):
        state={}; calls=[]
        def run(args,timeout):
            calls.append(args[0]); return 'failed' if args[0]=='equity_ingest.py' else 'exited_zero'
        m.cycle(self.plan(),state,self.path,run,lambda:100000)
        self.assertEqual(calls,['equity_ingest.py','normalize_data.py'])
        self.assertEqual(json.loads(self.path.read_text()),state)
    def test_retry(self):
        job=self.plan()[0]; state={'universe':{'at':1000,'status':'failed'}}
        self.assertFalse(m.eligible(job,state,1899)); self.assertTrue(m.eligible(job,state,1900))
    def test_success_interval(self):
        job=self.plan()[0]; state={'universe':{'at':1000,'status':'exited_zero'}}
        self.assertFalse(m.eligible(job,state,87399)); self.assertTrue(m.eligible(job,state,87400))
    def test_storage_stop(self):
        state={}; m.cycle(self.plan(),state,self.path,lambda *a:'low_storage',lambda:100000)
        self.assertEqual(list(state),['universe'])
    def test_bounded_cycle_caps_child_and_preserves_pending_jobs(self):
        tick = [100.0]
        state = {}
        calls = []
        def run(args, timeout):
            calls.append((args[0], timeout))
            tick[0] += 20 if len(calls) == 1 else timeout
            return "exited_zero" if len(calls) == 1 else "timeout"
        jobs = [(name, [name], 3600, limit, None)
                for name, limit in (("first", 45), ("slow", 1800), ("pending", 10))]
        m.cycle(jobs, state, self.path, run, clock=lambda: 100_000,
                deadline=180.0, monotonic=lambda: tick[0])
        self.assertEqual(calls, [("first", 45), ("slow", 45.0)])
        self.assertEqual({name: row["status"] for name, row in state.items()},
                         {"first": "exited_zero", "slow": "timeout"})
        self.assertEqual(json.loads(self.path.read_text()), state)
        self.assertFalse(m.source_health(self.home, env={})["coverage_verified"])

    def test_bounded_one_shot_cli_exits_zero_without_entering_loop(self):
        (self.home / ".central_sync.pause").touch()
        cmd = [sys.executable, m.__file__]
        env = {**os.environ, "GB_HOME": str(self.home)}
        result = subprocess.run(cmd + ["sync", "--max-runtime-seconds", "60"],
                                env=env, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.home / "central_sync_state.json").exists())
        invalid = subprocess.run(cmd + ["loop", "--max-runtime-seconds", "60"],
                                 env=env, capture_output=True, text=True, timeout=5)
        self.assertEqual(invalid.returncode, 2, invalid.stderr)
        self.assertIn("requires sync", invalid.stderr)

    def test_real_subprocess(self):
        self.assertEqual(m.guarded(['-c','pass'],self.home,{},0,5,.01),'exited_zero')
        self.assertEqual(m.guarded(['-c','raise SystemExit(2)'],self.home,{},0,5,.01),'failed')
    def test_timeout(self):
        self.assertEqual(m.guarded(['-c','import time; time.sleep(10)'],self.home,{},0,.05,.01),'timeout')
    def test_guard(self):
        with patch.object(m.subprocess,'Popen') as popen:
            self.assertEqual(m.guarded([],self.home,{},10**18,5),'low_storage'); popen.assert_not_called()



class SourceHealthTests(unittest.TestCase):
    def test_existing_journal_states_and_no_secret_reads(self):
        import datetime as dt
        import tempfile
        from pathlib import Path
        import json
        import central_sync as sync
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);now=dt.datetime(2026,12,6,10,tzinfo=sync.IST)
            (home/'central_sync_state.json').write_text(json.dumps({
                'universe':{'at':int(now.timestamp())-20,'status':'exited_zero'},
                'equity_prices':{'at':int(now.timestamp())-1000,'status':'failed'},
                'secret_unknown':{'at':int(now.timestamp()),'status':'secret'}}))
            (home/'central_sync_state.json').chmod(0o600)
            r=sync.source_health(home,now=now,env={})
            jobs={x['job']:x for x in r['jobs']}
            self.assertEqual(r['journal_state'],'stored')
            self.assertEqual(jobs['universe']['state'],'recent_attempt')
            self.assertEqual(jobs['equity_prices']['state'],'due_or_retry')
            self.assertEqual(jobs['dhan']['state'],'not_configured')
            self.assertNotIn('secret_unknown',jobs)
            self.assertFalse(r['coverage_verified'])
            (home/'.central_sync.pause').touch()
            self.assertTrue(sync.source_health(home,now=now,env={})['paused'])
            (home/'central_sync_state.json').write_text('bad')
            self.assertEqual(sync.source_health(home,now=now,env={})['journal_state'],'unavailable')



class LiveRecoveryWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.home=Path(self.tmp.name)
        self.marker=self.home/'.live_market_capture.enabled'
        self.token=self.home/'upstox_token.txt'
        self.token.write_text('fixture');self.token.chmod(0o600)
    def tearDown(self):self.tmp.cleanup()
    def enable(self):
        self.marker.write_text(json.dumps(dict(version=1,provider='upstox',shared_market_data_authorized=True)))
        self.marker.chmod(0o600)

    def test_disabled_and_private_opt_in(self):
        self.assertFalse(m.live_recovery_enabled(self.home))
        self.enable()
        self.assertTrue(m.live_recovery_enabled(self.home))
        self.marker.chmod(0o644)
        self.assertFalse(m.live_recovery_enabled(self.home))
        self.enable()
        self.token.chmod(0o644)
        self.assertFalse(m.live_recovery_enabled(self.home))

    def test_rate_limit_global_wait_and_journal(self):
        from threading import Event
        from unittest.mock import Mock
        self.enable()
        pool=Mock()
        repair=Mock(return_value=dict(state='rate_limited',requested=2,recovered=0,pending=2))
        wait=Mock(return_value=True)
        with patch.object(m,'ingestion_guard',return_value=None):
            m.live_recovery_worker(self.home,5_000_000_000,Event(),pool_factory=lambda:pool,repair=repair,wait=wait,clock=lambda:100)
        repair.assert_called_once()
        wait.assert_called_once_with(60)
        pool.dispose.assert_called_once()
        state=m.live_recovery_status(self.home,100)
        self.assertEqual(state['state'],'rate_limited')
        self.assertEqual(state['pending'],2)
        self.assertEqual(m.live_recovery_status(self.home,300)['state'],'stale')

    def test_pause_storage_prevents_pool_and_request(self):
        from threading import Event
        from unittest.mock import Mock
        self.enable()
        factory=Mock();repair=Mock();wait=Mock(return_value=True)
        with patch.object(m,'ingestion_guard',return_value='low_storage'):
            m.live_recovery_worker(self.home,5_000_000_000,Event(),pool_factory=factory,repair=repair,wait=wait,clock=lambda:100)
        factory.assert_not_called();repair.assert_not_called()
        self.assertEqual(m.live_recovery_status(self.home,100)['state'],'low_storage')

    def test_owner_pause_blocks_live_repair_before_pool(self):
        from threading import Event
        from unittest.mock import Mock
        self.enable()
        (self.home/'.central_sync.pause').touch()
        factory=Mock();repair=Mock()
        with patch.object(m,'ingestion_guard',return_value=None):
            m.live_recovery_worker(self.home,5_000_000_000,Event(),pool_factory=factory,
                                   repair=repair,wait=lambda _:True,clock=lambda:100)
        factory.assert_not_called();repair.assert_not_called()
        self.assertEqual(m.live_recovery_status(self.home,100)['state'],'paused')

    def test_pause_during_live_repair_reaches_guard(self):
        from threading import Event
        from unittest.mock import Mock
        self.enable()
        pool=Mock()
        def repair(pool,*,guard):
            (self.home/'.central_sync.pause').touch()
            return dict(state=guard(),requested=1,recovered=0,pending=1)
        with patch.object(m,'ingestion_guard',return_value=None):
            m.live_recovery_worker(self.home,5_000_000_000,Event(),pool_factory=lambda:pool,
                                   repair=repair,wait=lambda _:True,clock=lambda:100)
        self.assertEqual(m.live_recovery_status(self.home,100)['state'],'paused')
        pool.dispose.assert_called_once()

    def test_supervisor_observes_opt_in_without_bulk_cycle(self):
        from threading import Event
        stop=Event()
        def wait(seconds):
            self.assertEqual(seconds,3)
            self.enable()
            return False
        def worker(home,reserve,event):
            self.assertEqual(home,self.home)
            self.assertIs(event,stop)
            stop.set()
        with patch.object(stop,'wait',side_effect=wait),patch.object(m,'live_recovery_worker',side_effect=worker) as run:
            m.supervise_live_recovery(self.home,5_000_000_000,stop)
        run.assert_called_once_with(self.home,5_000_000_000,stop)

    def test_normal_capture_and_recovery_alternate_with_separate_receipts(self):
        from threading import Event
        from unittest.mock import Mock
        self.enable()
        pool=Mock()
        capture=Mock(return_value=('cursor',dict(state='captured',observed=3,stored=2)))
        repair=Mock(return_value=dict(state='idle',requested=0,recovered=0,pending=0))
        wait=Mock(side_effect=[False,True])
        with patch.object(m,'ingestion_guard',return_value=None):
            m.live_recovery_worker(self.home,5_000_000_000,Event(),pool_factory=lambda:pool,
                                   repair=repair,capture=capture,wait=wait,clock=lambda:100)
        capture.assert_called_once()
        repair.assert_called_once()
        self.assertEqual(m.live_capture_status(self.home,100)['stored'],2)
        self.assertEqual(m.live_recovery_status(self.home,100)['state'],'idle')
        self.assertEqual(m.live_capture_status(self.home,300)['state'],'stale')

    def test_no_marker_no_provider(self):
        from threading import Event
        from unittest.mock import Mock
        factory=Mock();repair=Mock()
        m.live_recovery_worker(self.home,5_000_000_000,Event(),pool_factory=factory,repair=repair)
        factory.assert_not_called();repair.assert_not_called()

if __name__=='__main__': unittest.main()

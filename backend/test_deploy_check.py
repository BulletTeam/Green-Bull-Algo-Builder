import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import deploy_check as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.home=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_missing_no_creation(self):
        self.assertEqual(set(m.integrity(self.home).values()),{'not_initialized'})
        self.assertEqual(list(self.home.iterdir()),[])
    def test_integrity(self):
        p=self.home/'gb.db'
        with sqlite3.connect(p) as c: c.execute('create table t(x)')
        c.close()
        self.assertEqual(m.integrity(self.home)['gb.db'],'ok')
        p.write_text('bad')
        self.assertEqual(m.integrity(self.home)['gb.db'],'unavailable')
    def test_token_permissions(self):
        p=self.home/'token'; p.write_text('fake'); p.chmod(0o644)
        with self.assertRaises(ValueError): m.private_token(self.home,'token')
        p.chmod(0o600); self.assertEqual(m.private_token(self.home,'token'),'fake')
    def test_token_env(self):
        with patch.dict(os.environ,{'DHAN_ACCESS_TOKEN':'fake'}):
            self.assertEqual(m.private_token(self.home,'missing','DHAN_ACCESS_TOKEN'),'fake')
    def test_dhan_probe(self):
        r=Mock(); r.post.return_value.status_code=200
        stamp=int(dt.datetime(2026,11,30,0,0,tzinfo=m.ZoneInfo('Asia/Kolkata')).timestamp())
        r.post.return_value.json.return_value=dict(timestamp=[stamp],open=[10],high=[12],low=[9],close=[11],volume=[0])
        self.assertEqual(m.dhan_probe(r,'fake','2026-11-24','2026-12-01'),'ok:1')
        self.assertFalse(r.post.call_args.kwargs['allow_redirects'])
    def test_upstox_probe(self):
        r=Mock(); r.get.return_value.status_code=200
        r.get.return_value.json.return_value={'data':{'candles':[['2026-11-30T00:00:00+05:30',10,12,9,11,0]]}}
        self.assertEqual(m.upstox_probe(r,'fake','2026-11-24','2026-12-01'),'ok:1')
        r.get.return_value.json.return_value={'data':{'candles':[['2026-11-30',10,8,9,11,0]]}}
        self.assertEqual(m.upstox_probe(r,'fake','2026-11-24','2026-12-01'),'invalid_response')
    def test_auth_failure(self):
        r=Mock(); r.post.return_value.status_code=401
        self.assertEqual(m.dhan_probe(r,'fake','2026-11-24','2026-12-01'),'http_401')
    def test_secrets_not_in_errors(self):
        for file in ('dhan_access_token.txt','upstox_token.txt'):
            p=self.home/file; p.write_text('fake-secret'); p.chmod(0o600)
        r=Mock(); r.post.side_effect=RuntimeError('fake-secret'); r.get.side_effect=RuntimeError('fake-secret')
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(m.live(self.home,r,dt.date(2026,12,1)),{'dhan':'error:RuntimeError','upstox':'error:RuntimeError'})


    def test_deploy_probe_is_opt_in_and_cannot_certify_failed_broker(self):
        import contextlib
        import io
        import hashlib
        db=self.home/"gb.db"
        with sqlite3.connect(db) as connection:
            connection.execute("CREATE TABLE fixture(id INTEGER)")
            connection.execute("INSERT INTO fixture VALUES(1)")
        connection.close()
        before=hashlib.sha256(db.read_bytes()).hexdigest()
        with patch.object(m,"HOME",self.home),patch.object(m.shutil,"disk_usage",
                return_value=Mock(free=m.RESERVE)),patch.object(m.importlib,"import_module"), \
                patch.object(m,"live",return_value={"dhan":"http_401","upstox":"ok:1"}) as live, \
                contextlib.redirect_stdout(io.StringIO()):
            with patch("sys.argv",["deploy_check.py"]):
                self.assertEqual(m.main(),0)
            live.assert_not_called()
            with patch("sys.argv",["deploy_check.py","--live"]):
                self.assertEqual(m.main(),1)
            live.assert_called_once()
        self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(),before)

    def test_fault_injection_database_disk_and_guardian_heartbeat(self):
        from gb_backend.reliability.guardian import db_probe,disk_probe,ingestion_guard
        from gb_backend.reliability.heartbeat import inspect_heartbeat,write_heartbeat
        pool=Mock()
        pool.transaction.side_effect=RuntimeError("private database failure")
        self.assertEqual(db_probe(pool),{"state":"critical",
            "evidence":{"kind":"select_1","reason":"query_unavailable"}})
        self.assertEqual(db_probe(None)["state"],"unavailable")
        with patch("shutil.disk_usage",return_value=(10**10,10**10-100,100)):
            self.assertEqual(disk_probe(self.home)["state"],"critical")
        self.assertEqual(ingestion_guard(self.home,free=lambda:100),"low_storage")
        with patch("shutil.disk_usage",side_effect=OSError("private path")):
            self.assertEqual(disk_probe(self.home)["state"],"unavailable")
            self.assertEqual(ingestion_guard(self.home),"low_storage")
        write_heartbeat(self.home,interval=30,phase="journal_unavailable")
        heartbeat=inspect_heartbeat(self.home)
        self.assertEqual(heartbeat["state"],"degraded")
        self.assertNotIn("private",str(heartbeat))

    def test_supervisor_death_does_not_restart_or_mutate_trading_peer(self):
        import contextlib
        import io
        import local_start
        watcher,service=Mock(),Mock()
        watcher.poll.return_value=2
        service.poll.side_effect=[None,7,7]
        with patch("local_start.subprocess.Popen",side_effect=[watcher,service]) as launch, \
                patch("local_start.time.sleep"),contextlib.redirect_stderr(io.StringIO()) as out:
            status=local_start.supervise([(["fixture-service"],".")],
                observer_spec=(["fixture-watchdog"],"."))
        self.assertEqual(status,7)
        self.assertIn("monitoring unavailable",out.getvalue())
        self.assertEqual(launch.call_count,2)
        service.terminate.assert_not_called()
        service.kill.assert_not_called()

if __name__=='__main__': unittest.main()

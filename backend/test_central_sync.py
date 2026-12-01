import datetime as dt
import json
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
    def test_no_token(self):
        self.assertEqual([j[0] for j in self.plan()], ['universe','equity_prices','equity_fundamentals','shareholding','normalize'])
    def test_both(self):
        (self.home/'upstox_token.txt').touch(); (self.home/'gb_gaps.db').touch()
        names = [j[0] for j in self.plan({'DHAN_ACCESS_TOKEN':'fake'})]
        self.assertLess(names.index('manifest'), names.index('dhan'))
        self.assertLess(names.index('upstox_spot'), names.index('upstox_options'))
        self.assertLess(names.index('audit'), names.index('queue'))
    def test_private_token(self):
        p=self.home/'dhan_access_token.txt'; p.write_text('fake'); p.chmod(0o644)
        self.assertNotIn('DHAN_ACCESS_TOKEN',m.environment(self.home,{}))
        p.chmod(0o600); self.assertEqual(m.environment(self.home,{})['DHAN_ACCESS_TOKEN'],'fake')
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
    def test_real_subprocess(self):
        self.assertEqual(m.guarded(['-c','pass'],self.home,{},0,5,.01),'exited_zero')
        self.assertEqual(m.guarded(['-c','raise SystemExit(2)'],self.home,{},0,5,.01),'failed')
    def test_timeout(self):
        self.assertEqual(m.guarded(['-c','import time; time.sleep(10)'],self.home,{},0,.05,.01),'timeout')
    def test_guard(self):
        with patch.object(m.subprocess,'Popen') as popen:
            self.assertEqual(m.guarded([],self.home,{},10**18,5),'low_storage'); popen.assert_not_called()

if __name__=='__main__': unittest.main()

import tempfile
import unittest
from unittest.mock import Mock,patch
from pathlib import Path
import central_sync as m

class PauseTests(unittest.TestCase):
    def test_pause_between_jobs(self):
        with tempfile.TemporaryDirectory() as d:
            state={}; path=Path(d)/'state.json'; calls=[]
            jobs=[('a',['a'],1,10,None),('b',['b'],1,10,None)]
            def run(args,timeout):
                calls.append(args[0]); return 'exited_zero'
            m.cycle(jobs,state,path,run,lambda:100000,paused=lambda:bool(calls))
            self.assertEqual(calls,['a']); self.assertEqual(list(state),['a'])
            m.cycle(jobs,state,path,run,lambda:100000,paused=lambda:False)
            self.assertEqual(calls,['a','b'])

    def test_running_worker_pause_and_immediate_resume(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);flag=home/'.central_sync.pause';path=home/'state.json'
            jobs=[('a',['a'],86400,10,None),('b',['b'],86400,10,None)]
            proc=Mock();proc.poll.return_value=None;proc.pid=123
            with patch.object(m.subprocess,'Popen',return_value=proc),patch.object(m.os,'killpg') as kill,patch.object(m.time,'sleep',side_effect=lambda _:flag.touch()):
                state={};m.cycle(jobs,state,path,lambda a,t:m.guarded(a,home,{},10**9,t),clock=lambda:100000)
                self.assertEqual(state,{'a':{'at':100000,'status':'paused'}})
                kill.assert_called_once_with(123,m.signal.SIGINT)
            flag.unlink();calls=[]
            m.cycle(jobs,state,path,lambda a,t:calls.append(a[0]) or 'exited_zero',clock=lambda:100001)
            self.assertEqual(calls,['a','b'])

    def test_postgres_storage_unavailable_stops_before_spawn(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);(home/'.pg_archive_sync.enabled').touch()
            with patch.object(m.subprocess,'Popen') as popen:
                self.assertEqual(m.guarded(['a'],home,{'GB_PG_DATA':str(home/'unavailable')},10**9,5),'low_storage')
                popen.assert_not_called()

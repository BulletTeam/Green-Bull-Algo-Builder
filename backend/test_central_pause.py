import tempfile
import unittest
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

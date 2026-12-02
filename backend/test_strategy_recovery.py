import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from strategy_recovery import StrategyRecovery, RecoveryError

REV = 'a' * 64


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = self.tmp.name
        self.owner, self.run, self.strategy = uuid4(), uuid4(), uuid4()

    def test_crash_and_explicit_recovery(self):
        script = '''import os,sys
from uuid import UUID
from strategy_recovery import StrategyRecovery
s=StrategyRecovery(sys.argv[1]); o,r,t=map(UUID,sys.argv[2:])
s.create(o,r,t,'a'*64); lease=s.claim(o,r,'a'*64,expected_version=0)
s.checkpoint(o,r,lease,47); os._exit(23)
'''
        p = subprocess.run([sys.executable, '-c', script, self.path, str(self.owner), str(self.run), str(self.strategy)],
                           cwd=Path(__file__).resolve().parent, timeout=5)
        self.assertEqual(p.returncode,23)
        with StrategyRecovery(self.path) as s:
            row=s.status(self.owner,self.run)
            self.assertEqual((row['state'],row['cursor']),('recovery_required',47))
            self.assertFalse(row['live_orders_enabled'])
            with self.assertRaises(RecoveryError):s.claim(self.owner,self.run,REV,expected_version=row['version'])
            with self.assertRaises(RecoveryError):s.claim(self.owner,self.run,'b'*64,recover=True,expected_version=row['version'])
            lease=s.claim(self.owner,self.run,REV,recover=True,expected_version=row['version'])
            self.assertEqual(s.checkpoint(self.owner,self.run,lease,48)['cursor'],48)
            s.finish(self.owner,self.run,lease)
        with StrategyRecovery(self.path) as s:
            self.assertEqual(s.status(self.owner,self.run)['state'],'finished')

    def test_single_supervisor(self):
        with StrategyRecovery(self.path):
            with self.assertRaisesRegex(RecoveryError,'already active'):StrategyRecovery(self.path)
        with StrategyRecovery(self.path):pass

    def test_scope_and_stale_lease(self):
        other=uuid4()
        with StrategyRecovery(self.path) as s:
            s.create(self.owner,self.run,self.strategy,REV)
            lease=s.claim(self.owner,self.run,REV,expected_version=0)
            self.assertIsNone(s.status(other,self.run))
            with self.assertRaises(RecoveryError):s.checkpoint(other,self.run,lease,1)
        with StrategyRecovery(self.path) as s:
            row=s.status(self.owner,self.run)
            new=s.claim(self.owner,self.run,REV,recover=True,expected_version=row['version'])
            with self.assertRaises(RecoveryError):s.checkpoint(self.owner,self.run,lease,1)
            s.checkpoint(self.owner,self.run,new,3)
            with self.assertRaises(RecoveryError):s.checkpoint(self.owner,self.run,new,2)

    def test_version_and_terminal_stop(self):
        with StrategyRecovery(self.path) as s:
            s.create(self.owner,self.run,self.strategy,REV)
            with self.assertRaises(RecoveryError):s.claim(self.owner,self.run,REV,expected_version=1)
            lease=s.claim(self.owner,self.run,REV,expected_version=0)
            with self.assertRaises(RecoveryError):s.claim(self.owner,self.run,REV,expected_version=0)
            s.finish(self.owner,self.run,lease,stopped=True)
        with StrategyRecovery(self.path) as s:
            row=s.status(self.owner,self.run)
            self.assertEqual(row['state'],'stopped')
            with self.assertRaises(RecoveryError):s.claim(self.owner,self.run,REV,recover=True,expected_version=row['version'])

    def test_private_storage_and_validation(self):
        with StrategyRecovery(self.path) as s:
            with self.assertRaises(ValueError):s.create(self.owner,self.run,self.strategy,'not a digest')
            s.create(self.owner,self.run,self.strategy,REV)
            lease=s.claim(self.owner,self.run,REV,expected_version=0)
            with self.assertRaises(ValueError):s.checkpoint(self.owner,self.run,lease,True)
        self.assertEqual(os.stat(Path(self.path)/'strategy.db').st_mode&0o777,0o600)
        public=Path(self.path)/'public';public.mkdir();public.chmod(0o755)
        with self.assertRaises(PermissionError):StrategyRecovery(public)

if __name__=='__main__':unittest.main()

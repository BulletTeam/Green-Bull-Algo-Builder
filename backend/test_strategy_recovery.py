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

    def test_replayed_checkpoint_is_idempotent_and_version_fenced(self):
        with StrategyRecovery(self.path) as s:
            first=s.create(self.owner,self.run,self.strategy,REV)
            self.assertEqual(s.create(self.owner,self.run,self.strategy,REV),first)
            with self.assertRaisesRegex(RecoveryError,"identity conflict"):
                s.create(self.owner,self.run,uuid4(),REV)
            lease=s.claim(self.owner,self.run,REV,expected_version=0)
            row=s.checkpoint(self.owner,self.run,lease,3,expected_version=1)
            self.assertEqual(s.checkpoint(self.owner,self.run,lease,3),row)
            with self.assertRaisesRegex(RecoveryError,"checkpoint denied"):
                s.checkpoint(self.owner,self.run,lease,4,expected_version=1)
            self.assertEqual(s.status(self.owner,self.run),row)

    def test_recovery_plan_requires_matching_healthy_paper_evidence_then_cas(self):
        with StrategyRecovery(self.path) as s:
            s.create(self.owner,self.run,self.strategy,REV)
            lease=s.claim(self.owner,self.run,REV,expected_version=0)
            s.checkpoint(self.owner,self.run,lease,7)
        with StrategyRecovery(self.path) as s:
            row=s.status(self.owner,self.run)
            proof=dict(owner=str(self.owner),run_id=str(self.run),revision=REV,cursor=7,
                       version=row["version"],mode="paper",dependencies_healthy=True,
                       checkpoint_verified=True,pending_execution=False,failure_count=1)
            for changed in (dict(proof,cursor=8),dict(proof,owner=str(uuid4())),
                            dict(proof,pending_execution=True),dict(proof,failure_count=3),
                            dict(proof,mode="live")):
                self.assertFalse(s.recovery_plan(self.owner,self.run,changed)["eligible"])
                with self.assertRaises(RecoveryError):
                    s.resume_verified(self.owner,self.run,changed)
                self.assertEqual(s.status(self.owner,self.run),row)
            self.assertTrue(s.recovery_plan(self.owner,self.run,proof)["eligible"])
            lease=s.resume_verified(self.owner,self.run,proof)
            self.assertFalse(s.recovery_plan(self.owner,self.run,proof)["eligible"])
            self.assertEqual(s.checkpoint(self.owner,self.run,lease,8)["cursor"],8)

    def test_private_storage_and_validation(self):
        with StrategyRecovery(self.path) as s:
            with self.assertRaises(ValueError):s.create(self.owner,self.run,self.strategy,'not a digest')
            s.create(self.owner,self.run,self.strategy,REV)
            lease=s.claim(self.owner,self.run,REV,expected_version=0)
            with self.assertRaises(ValueError):s.checkpoint(self.owner,self.run,lease,True)
        self.assertEqual(os.stat(Path(self.path)/'strategy.db').st_mode&0o777,0o600)
        public=Path(self.path)/'public';public.mkdir();public.chmod(0o755)
        with self.assertRaises(PermissionError):StrategyRecovery(public)


    def test_recovery_version_conflict_preserves_other_owner_and_run(self):
        other,other_run=uuid4(),uuid4()
        with StrategyRecovery(self.path) as s:
            s.create(self.owner,self.run,self.strategy,REV)
            s.create(other,other_run,self.strategy,REV)
            lease=s.claim(self.owner,self.run,REV,expected_version=0)
            other_lease=s.claim(other,other_run,REV,expected_version=0)
            s.checkpoint(self.owner,self.run,lease,47)
            s.checkpoint(other,other_run,other_lease,21)
        with StrategyRecovery(self.path) as s:
            a=s.status(self.owner,self.run);b=s.status(other,other_run)
            self.assertEqual((a["cursor"],b["cursor"]),(47,21))
            self.assertEqual((a["state"],b["state"]),("recovery_required","recovery_required"))
            for owner,run,version in ((self.owner,self.run,a["version"]-1),(other,self.run,a["version"])):
                with self.assertRaises(RecoveryError):s.claim(owner,run,REV,recover=True,expected_version=version)
            self.assertEqual(s.status(self.owner,self.run),a)
            self.assertEqual(s.status(other,other_run),b)
            fresh=s.claim(self.owner,self.run,REV,recover=True,expected_version=a["version"])
            with self.assertRaises(RecoveryError):s.finish(self.owner,self.run,lease,stopped=True)
            s.finish(self.owner,self.run,fresh,stopped=True)
            self.assertEqual(s.status(other,other_run),b)
            self.assertFalse(s.status(self.owner,self.run)["live_orders_enabled"])

if __name__=='__main__':unittest.main()

import json
import os
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

import private_upstox_auto as auto


class AutoScheduleTests(unittest.TestCase):
    def test_checked_phases_are_bounded_and_never_claim_full(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            calls=[]
            def run(args,timeout):
                calls.append((args,timeout))
                return auto.safe_receipt(b'{"state":"batch_finished","stored_rows":2,"token":"forbidden"}',0)
            r=auto.cycle(UUID(int=1),root,root,root/"state",root,runner=run)
            self.assertEqual(r["phases"]["stock_daily"]["counts"],{"stored_rows":2})
            self.assertFalse(r["coverage_verified"])
            self.assertEqual(len(calls),2)
            self.assertTrue(all(0<timeout<=150 for _,timeout in calls))
            self.assertTrue(calls[0][0][1].endswith("private_upstox_auto_spot.py"))
            self.assertTrue(calls[1][0][1].endswith("auto_private_upstox_equity.py"))
            stock=Path(calls[1][0][calls[1][0].index("--state-directory")+1])
            self.assertEqual(stock,root/"state"/"stock-daily")
            self.assertTrue(stock.is_dir())
            self.assertEqual(stock.stat().st_mode&0o777,0o700)
            p=root/"state"/"last-cycle.json"
            self.assertEqual(p.stat().st_mode & 0o777,0o600)
            self.assertNotIn("forbidden",p.read_text())

    def test_unsafe_stock_state_does_not_launch_stock_phase_or_follow_symlink(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            state=auto.secure_directory(root/"state")
            target=auto.secure_directory(root/"elsewhere")
            (state/"stock-daily").symlink_to(target,target_is_directory=True)
            calls=[]
            r=auto.cycle(UUID(int=1),root,root,state,root,
                         runner=lambda argv,_timeout:calls.append(argv) or dict(state="no_eligible_gap"))
            self.assertEqual(r["phases"]["stock_daily"]["state"],"phase_state_directory_unavailable")
            self.assertEqual(len(calls),1)
            self.assertTrue(calls[0][1].endswith("private_upstox_auto_spot.py"))
            self.assertEqual(list(target.iterdir()),[])

    def test_admin_pause_prevents_any_child_work(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            (root/".central_sync.pause").touch()
            r=auto.cycle(UUID(int=1),root,root,root/"state",root,
                         runner=lambda *_: self.fail("paused phase launched"))
            self.assertEqual(r["state"],"paused")
            self.assertFalse(r["phases"])

    def test_concurrent_scheduler_runs_do_not_launch_a_second_copy(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            state=auto.secure_directory(root/"state")
            fd=os.open(state/"cycle.lock",os.O_CREAT|os.O_RDWR,0o600)
            try:
                auto.fcntl.flock(fd,auto.fcntl.LOCK_EX)
                r=auto.cycle(UUID(int=1),root,root,state,root,
                             runner=lambda *_: self.fail("overlapping phase launched"))
                self.assertEqual(r["state"],"already_running")
            finally:
                os.close(fd)

    def test_receipts_redact_arbitrary_fields_and_malformed_data(self):
        self.assertEqual(auto.safe_receipt(b"not json",1)["state"],"phase_receipt_invalid")
        self.assertEqual(auto.safe_receipt(b"x"*8193,0)["state"],"phase_receipt_invalid")
        r=auto.safe_receipt(json.dumps({"state":"an-arbitrary-provider-secret","stored_rows":True}).encode(),1)
        self.assertEqual(r,dict(state="phase_receipt_unrecognized",exit_code=1,counts={}))


if __name__ == "__main__":
    unittest.main()

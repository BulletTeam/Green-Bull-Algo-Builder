import os
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, patch
from gb_backend.reliability import scheduler_control as ctl
from gb_backend.database.pg_market import MarketMixin
from desk_auth import Denied


class SchedulerControlTests(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)
        self.env={"GB_HOME":str(self.home),"GB_ADMIN_SYNC_CONTROL":"on"}

    def test_host_opt_in_and_pause_resume_preserve_archive_marker(self):
        with patch.object(ctl,"_storage",return_value=None),patch.object(ctl.subprocess,"Popen") as spawn:
            self.assertEqual(ctl.control("pause",{"GB_HOME":str(self.home)})["state"],"host_control_disabled")
            self.assertFalse((self.home/ctl.PAUSE).exists())
            (self.home/".pg_archive_sync.pause").touch()
            self.assertEqual(ctl.control("pause",self.env)["state"],"pause_requested")
            self.assertTrue(ctl.status(self.env)["pause_requested"])
            self.assertEqual(ctl.control("resume",self.env)["state"],"resumed_no_worker")
            self.assertFalse((self.home/ctl.PAUSE).exists())
            self.assertTrue((self.home/".pg_archive_sync.pause").exists())
            spawn.assert_not_called()

    def test_start_inherits_exact_lease_and_never_duplicates(self):
        inherited=[]
        def fake_spawn(argv,**kwargs):
            fd=kwargs["pass_fds"][0]
            self.assertEqual(argv[-2:],["--inherited-lock-fd",str(fd)])
            self.assertTrue(ctl.status(self.env)["running"])
            inherited.append(os.dup(fd))
            return Mock()
        with patch.object(ctl,"_storage",return_value=None),patch.object(ctl.subprocess,"Popen",side_effect=fake_spawn) as spawn,patch.object(ctl.threading,"Thread"):
            try:
                self.assertEqual(ctl.control("start",self.env)["state"],"start_requested")
                self.assertEqual(ctl.control("start",self.env)["state"],"already_running")
                self.assertEqual(spawn.call_count,1)
            finally:
                for fd in inherited:os.close(fd)
        self.assertFalse(ctl.status(self.env)["running"])

    def test_low_disk_and_unsafe_flags_never_launch(self):
        with patch.object(ctl,"_storage",return_value="low_storage"),patch.object(ctl.subprocess,"Popen") as spawn:
            self.assertEqual(ctl.control("start",self.env)["state"],"low_storage")
            target=self.home/"unrelated";target.write_text("fixture")
            (self.home/ctl.PAUSE).symlink_to(target)
            with self.assertRaises(ValueError):ctl.control("resume",self.env)
            self.assertEqual(target.read_text(),"fixture")
            self.assertEqual(ctl.status(self.env)["state"],"unavailable")
            spawn.assert_not_called()

    def test_only_current_owner_can_control_scheduler(self):
        auth=MarketMixin()
        auth.identity=Mock(transaction=lambda:nullcontext(object()))
        auth.audit=Mock()
        owner={"role":"owner","uid":"fixture"}
        with patch.object(ctl,"control",return_value={"state":"pause_requested","live_orders_enabled":False}) as effect:
            auth.principal=Mock(return_value={"role":"trader"})
            with self.assertRaises(Denied):auth.market_scheduler_control("token",{"action":"pause"})
            auth.principal=Mock(side_effect=[owner,{"role":"researcher"}])
            with self.assertRaises(Denied):auth.market_scheduler_control("token",{"action":"pause"})
            effect.assert_not_called()
            auth.principal=Mock(return_value=owner)
            self.assertEqual(auth.market_scheduler_control("token",{"action":"pause"})["state"],"pause_requested")
            effect.assert_called_once_with("pause")

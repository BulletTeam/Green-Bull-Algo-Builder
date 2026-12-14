import datetime as dt
import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
import central_sync as sync

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'84g_data_center.py'
if not SOURCE.exists(): SOURCE=ROOT.parent/'builder/src_py/84g_data_center.py'
spec=importlib.util.spec_from_file_location('dc_reference',SOURCE)
dc=importlib.util.module_from_spec(spec); spec.loader.exec_module(dc)

class Tests(unittest.TestCase):
    def test_opt_in_scheduler(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); day=dt.date(2026,12,1)
            self.assertNotIn('exchange_reports',[j[0] for j in sync.plan(home,{},day)])
            (home/'exchange_sync.enabled').touch()
            job=next(j for j in sync.plan(home,{},day) if j[0]=='exchange_reports')
            self.assertEqual(job[1],['exchange_sync.py','sync','--from','2026-11-01','--to','2026-12-01','--limit','20'])
    def test_dashboard_reference_counts(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            with sqlite3.connect(home/'gb_exchange.db') as c:
                c.executescript("create table eod(x); insert into eod values(1); create table delivery(x); insert into delivery values(1),(2); create table report_jobs(status); insert into report_jobs values('stored');")
            c.close()
            with sqlite3.connect(home/'gb_actions.db') as c:
                c.executescript('create table action_events(x); insert into action_events values(1);')
            c.close()
            r=dc.dc_summary(home)
            self.assertEqual([r['metrics'][k] for k in ('exchange_eod_rows','delivery_rows','corporate_action_events')],[1,2,1])
            self.assertEqual(r['groups']['exchange_jobs'],{'stored':1})


class ReferenceAdminBoundaryTests(unittest.TestCase):
    def test_non_owner_never_reads_central_reference_data(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch
        from gb_backend.database.pg_market import MarketMixin
        from desk_auth import Denied
        auth=MarketMixin()
        auth.identity=Mock(transaction=lambda:nullcontext(object()))
        auth.market_reader=Mock()
        operations=(('market_reference_status','overview',()),('market_inspection','inspect',({},)),('market_action_search','action_search',({},)))
        for role in ('trader','researcher','team_lead'):
            auth.principal=Mock(return_value={'role':role})
            for method,reader,args in operations:
                with self.subTest(role=role,method=method), patch('gb_backend.database.market_inspector.'+reader) as read:
                    with self.assertRaisesRegex(Denied,'forbidden'):getattr(auth,method)('fixture',*args)
                    read.assert_not_called()

    def test_role_is_rechecked_before_returning_central_evidence(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch
        from gb_backend.database.pg_market import MarketMixin
        from desk_auth import Denied
        auth=MarketMixin()
        auth.identity=Mock(transaction=lambda:nullcontext(object()))
        auth.market_reader=Mock()
        operations=(('market_reference_status','overview',()),('market_inspection','inspect',({},)),('market_action_search','action_search',({},)))
        for method,reader,args in operations:
            auth.principal=Mock(side_effect=[{'role':'owner'},{'role':'researcher'}])
            with self.subTest(method=method), patch('gb_backend.database.market_inspector.'+reader,return_value={'private':'fixture'}) as read:
                with self.assertRaisesRegex(Denied,'forbidden'):getattr(auth,method)('fixture',*args)
                read.assert_called_once_with(auth.market_reader,*args)
        auth.principal=Mock(return_value={'role':'owner'})
        with patch('gb_backend.database.market_inspector.overview',return_value={'state':'fixture'}) as read:
            self.assertEqual(auth.market_reference_status('fixture'),{'state':'fixture'})
            read.assert_called_once_with(auth.market_reader)

if __name__=='__main__': unittest.main()


class SchedulerControlTests(unittest.TestCase):
    def test_pause_and_resume_reuse_the_canonical_scheduler_lease(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from gb_backend.database.market_inspector import scheduler_control,scheduler_status
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            retained=[]
            def launch(args,**kwargs):
                self.assertEqual(Path(args[1]).name,"central_sync.py")
                self.assertEqual(args[2:],["loop"])
                self.assertEqual(kwargs["env"]["GB_HOME"],str(home))
                retained.append(os.dup(kwargs["pass_fds"][0]))
                return Mock()
            try:
                with patch("gb_backend.database.market_inspector.shutil.disk_usage",
                           return_value=SimpleNamespace(free=9_000_000_000)),patch(
                           "gb_backend.database.market_inspector.subprocess.Popen",side_effect=launch) as start:
                    self.assertEqual(scheduler_status(home)["state"],"idle")
                    self.assertEqual(scheduler_control(home,"start")["result"],"start_requested")
                    self.assertEqual(scheduler_status(home)["state"],"starting")
                    self.assertEqual(scheduler_control(home,"start")["result"],"already_requested")
                    self.assertEqual(scheduler_control(home,"pause")["result"],"pause_requested")
                    self.assertEqual(scheduler_status(home)["state"],"paused")
                    with self.assertRaisesRegex(ValueError,"resume_required"):
                        scheduler_control(home,"start")
                    self.assertEqual(scheduler_control(home,"resume")["result"],"resume_requested")
                    self.assertFalse((home/".central_sync.pause").exists())
                    start.assert_called_once()
            finally:
                for fd in retained:os.close(fd)
            self.assertEqual(scheduler_status(home)["state"],"idle")

    def test_failed_resume_keeps_pause_and_never_bypasses_archive_guard(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from gb_backend.database.market_inspector import scheduler_control,scheduler_status
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            flag=home/".central_sync.pause"
            scheduler_control(home,"pause")
            (home/".pg_archive_sync.enabled").touch(mode=0o600)
            (home/".pg_archive_sync.pause").touch(mode=0o600)
            with patch("gb_backend.database.market_inspector.subprocess.Popen") as start:
                with self.assertRaisesRegex(ValueError,"archive_paused"):
                    scheduler_control(home,"resume")
                self.assertTrue(flag.exists())
                self.assertTrue(scheduler_status(home)["archive_paused"])
                (home/".pg_archive_sync.pause").unlink()
                with patch("gb_backend.database.market_inspector.shutil.disk_usage",
                           return_value=SimpleNamespace(free=1_000_000_000)), self.assertRaisesRegex(ValueError,"low_storage"):
                    scheduler_control(home,"resume")
                start.assert_not_called()
            (home/".pg_archive_sync.enabled").unlink()
            with patch("gb_backend.database.market_inspector.shutil.disk_usage",
                       return_value=SimpleNamespace(free=9_000_000_000)),patch(
                       "gb_backend.database.market_inspector.subprocess.Popen",side_effect=OSError("internal detail")):
                with self.assertRaisesRegex(ValueError,"scheduler_start_unavailable"):
                    scheduler_control(home,"resume")
                self.assertTrue(flag.exists())

    def test_pause_acceptance_survives_an_unavailable_follow_up_observation(self):
        from unittest.mock import patch
        from gb_backend.database.market_inspector import scheduler_control
        with tempfile.TemporaryDirectory() as tmp, patch(
                "gb_backend.database.market_inspector._observed_sync_status",
                side_effect=[{"state":"idle"},OSError("observation lost")]):
            result=scheduler_control(Path(tmp),"pause")
            self.assertTrue((Path(tmp)/".central_sync.pause").is_file())
            self.assertEqual(result["result"],"pause_requested")
            self.assertEqual(result["status"]["state"],"unavailable")

    def test_symlink_sentinel_fails_closed_and_cannot_be_removed_or_written(self):
        from unittest.mock import patch
        from gb_backend.database.market_inspector import scheduler_control,scheduler_status
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            foreign=home/"outside-control"
            foreign.write_text("untouched")
            (home/".central_sync.pause").symlink_to(foreign)
            self.assertEqual(scheduler_status(home)["state"],"unavailable")
            with patch("gb_backend.database.market_inspector.subprocess.Popen") as start:
                for action in ("start","pause","resume"):
                    with self.assertRaisesRegex(ValueError,"scheduler_state_unavailable"):
                        scheduler_control(home,action)
                start.assert_not_called()
            self.assertEqual(foreign.read_text(),"untouched")


class SchedulerAuditBoundaryTests(unittest.TestCase):
    def test_unavailable_durable_intent_never_calls_controller(self):
        from contextlib import nullcontext
        from unittest.mock import Mock,patch
        from uuid import uuid4
        from sqlalchemy.exc import OperationalError
        from gb_backend.database.pg_market import MarketMixin
        from desk_auth import Denied
        auth=MarketMixin()
        auth.mutate=lambda:nullcontext(object())
        auth.principal=Mock(return_value={"role":"owner","uid":uuid4()})
        auth.audit=Mock(side_effect=OperationalError("fixture",None,RuntimeError("offline")))
        with patch("gb_backend.database.market_inspector.scheduler_control") as control:
            with self.assertRaises(Denied) as denied:
                auth.data_scheduler_control("fixture",{"action":"start"})
            self.assertEqual(denied.exception.code,"scheduler_audit_unavailable")
            control.assert_not_called()

    def test_outcome_failure_preserves_the_actual_host_result(self):
        from contextlib import nullcontext
        from unittest.mock import Mock,patch
        from uuid import uuid4
        from sqlalchemy.exc import OperationalError
        from gb_backend.database.pg_market import MarketMixin
        auth=MarketMixin()
        auth.mutate=lambda:nullcontext(object())
        auth.principal=Mock(return_value={"role":"owner","uid":uuid4()})
        auth.audit=Mock(side_effect=[None,OperationalError("fixture",None,RuntimeError("offline"))])
        result={"result":"start_requested","status":{"state":"starting"}}
        with patch("gb_backend.database.market_inspector.scheduler_control",return_value=result) as control:
            response=auth.data_scheduler_control("fixture",{"action":"start"})
        self.assertEqual(response["result"],"start_requested")
        self.assertEqual(response["audit_state"],"request_recorded_outcome_unavailable")
        control.assert_called_once_with(None,"start")
        self.assertEqual(auth.audit.call_args_list[0].args[3],response["request_id"]+":start")

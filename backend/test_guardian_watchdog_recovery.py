from unittest import TestCase
from unittest.mock import Mock, patch
from gb_backend.reliability.watchdog import supervise

class WatchdogRecoveryTests(TestCase):
    def test_stale_child_is_restarted_within_budget(self):
        child=Mock(pid=123);child.poll.return_value=None
        clean=Mock();clean.poll.return_value=0;clean.returncode=0
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
        times=iter(range(0,1000,15))
        # Bound the old implementation too: stop if the simulated loop never repairs.
        checks=[False]*30+[True]
        stop.is_set.side_effect=lambda: checks.pop(0) if checks else True
        with patch("subprocess.Popen",side_effect=[child,clean]) as launch, patch("time.monotonic",side_effect=lambda:next(times)), patch("gb_backend.reliability.watchdog.inspect_heartbeat",return_value={"state":"stale"}) as inspect:
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture"),0)
        self.assertEqual(launch.call_count,2)
        child.terminate.assert_called_once();clean.terminate.assert_not_called()
        inspect.assert_called_with("fixture",expected_pid=123,require_lock=True)

    def test_launch_failure_uses_bounded_budget(self):
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
        with patch("subprocess.Popen",side_effect=OSError("fixture secret")) as launch:
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop),1)
        self.assertEqual(launch.call_count,2)

    def test_retry_settings_fail_closed(self):
        with patch("subprocess.Popen") as launch:
            for delay in (-1,121,True,1.5):
                with self.assertRaises(ValueError):supervise(["guardian"],wait_seconds=delay)
        launch.assert_not_called()

    def test_stop_while_permission_waits_never_launches_again(self):
        from threading import Event
        for suppress in (False,True):
            with self.subTest(suppress=suppress):
                stop=Event()
                failed=Mock(returncode=1);failed.poll.return_value=1
                second=Mock();second.poll.return_value=None
                def permitted(begin):
                    # Stop arrives after entering the permission callback,
                    # immediately before the actual launch boundary.
                    stop.set()
                    try:return begin()
                    except Exception:
                        if suppress:return None
                        raise
                with patch("subprocess.Popen",side_effect=[failed,second]) as launch:
                    self.assertEqual(supervise(["guardian"],restart_budget=1,wait_seconds=0,
                                               stop=stop,restart=permitted),0)
                self.assertEqual(launch.call_count,1)
                second.terminate.assert_not_called()

    def test_stop_before_guarded_launch_rolls_back_unstarted_restart_receipt(self):
        from contextlib import contextmanager
        from threading import Event
        from types import SimpleNamespace
        from gb_backend.reliability.playbooks import with_durable_permission
        stop=Event();committed=[];rolled_back=[]
        failed=Mock(returncode=1);failed.poll.return_value=1
        unstarted=Mock();unstarted.poll.return_value=None
        @contextmanager
        def transaction():
            staged=[]
            def execute(statement,params):
                sql=str(statement)
                if "SELECT p.enabled" in sql:
                    return SimpleNamespace(scalar_one_or_none=lambda:True)
                self.assertIn("restart_started",sql)
                staged.append("restart_started")
                # Cancellation after reserving the receipt but before begin().
                stop.set()
            try:yield SimpleNamespace(execute=execute)
            except Exception:
                rolled_back.extend(staged);raise
            else:committed.extend(staged)
        pool=SimpleNamespace(transaction=transaction)
        def permitted(begin):
            return with_durable_permission(pool,"restart_worker",begin,record_restart=True)
        with patch("subprocess.Popen",side_effect=[failed,unstarted]) as launch:
            self.assertEqual(supervise(["guardian"],restart_budget=1,wait_seconds=0,
                                       stop=stop,restart=permitted),0)
        self.assertEqual(launch.call_count,1)
        self.assertEqual(committed,[])
        self.assertEqual(rolled_back,["restart_started"])

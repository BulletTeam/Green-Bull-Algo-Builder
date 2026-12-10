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

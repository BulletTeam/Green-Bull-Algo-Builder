"""Guardian-only watchdog recovery and private heartbeat boundary regressions."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from gb_backend.reliability.heartbeat import NAME,inspect_heartbeat,write_heartbeat
from gb_backend.reliability.watchdog import supervise


class GuardianRecoveryTests(TestCase):
    def test_duplicate_and_malformed_heartbeat_not_certified(self):
        with TemporaryDirectory() as d:
            write_heartbeat(d,interval=30,phase="journal_ok",pid=123)
            path=Path(d)/NAME
            data=json.loads(path.read_text())
            self.assertEqual(inspect_heartbeat(d,expected_pid=123)["state"],"observed")
            path.write_text(path.read_text().replace('"version": 1','"version": 1, "version": 1'))
            self.assertEqual(inspect_heartbeat(d)["state"],"unavailable")
            for change in (dict(stamp=True),dict(monotonic=-1),dict(version=True)):
                path.write_text(json.dumps(dict(data,**change)))
                self.assertEqual(inspect_heartbeat(d)["state"],"unavailable")
            with self.assertRaises(ValueError):
                write_heartbeat(d,interval=30,phase="journal_ok",pid=True)

    def test_stale_owned_child_restarted_within_budget(self):
        stuck=Mock(pid=123);stuck.poll.return_value=None
        clean=Mock(pid=124,returncode=0);clean.poll.return_value=0
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
        with patch("subprocess.Popen",side_effect=[stuck,clean]) as launch,patch(
            "gb_backend.reliability.watchdog.inspect_heartbeat",return_value=dict(state="stale",pid=123)):
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="/fixture"),0)
        self.assertEqual(launch.call_count,2)
        stuck.terminate.assert_called_once()
        stuck.wait.assert_called_once_with(timeout=10)
        clean.terminate.assert_not_called()

    def test_degraded_or_other_pid_does_not_trigger_recovery(self):
        for status in (dict(state="degraded",pid=123),dict(state="stale",pid=999),dict(state="unavailable")):
            child=Mock(pid=123,returncode=0)
            child.poll.side_effect=[None]*31+[0,0]
            stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
            with patch("subprocess.Popen",return_value=child) as launch,patch(
                "gb_backend.reliability.watchdog.inspect_heartbeat",return_value=status):
                self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="/fixture"),0)
            launch.assert_called_once()
            child.terminate.assert_not_called()

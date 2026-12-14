import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from gb_backend.reliability.heartbeat import NAME, inspect_heartbeat, write_heartbeat

class HeartbeatEvidenceTests(TestCase):
    def test_successful_cycle_stale_before_failure_backoff(self):
        with TemporaryDirectory() as directory:
            for phase, expected in (("sampling", "stale"), ("journal_ok", "stale"), ("journal_unavailable", "degraded")):
                write_heartbeat(directory, interval=30, phase=phase)
                data = json.loads((Path(directory) / NAME).read_text())
                result = inspect_heartbeat(directory, now=data["stamp"]+151, monotonic_now=data["monotonic"]+151)
                self.assertEqual(result["state"], expected)

    def test_malformed_and_extra_evidence_is_not_observed(self):
        with TemporaryDirectory() as directory:
            write_heartbeat(directory, interval=30, phase="journal_ok")
            path = Path(directory) / NAME
            data = json.loads(path.read_text())
            for invalid in ({**data, "version": True}, {**data, "token": "fixture-secret"}, {**data, "stamp": True}):
                path.write_text(json.dumps(invalid))
                result = inspect_heartbeat(directory, now=data["stamp"], monotonic_now=data["monotonic"])
                self.assertEqual(result, {"state":"unavailable", "reason":"heartbeat_missing_or_invalid"})
            path.write_text(json.dumps(data)[:-1] + ',"pid":123}')
            self.assertEqual(inspect_heartbeat(directory)["state"], "unavailable")

    def test_invalid_writer_does_not_replace_good_evidence(self):
        with TemporaryDirectory() as directory:
            write_heartbeat(directory, interval=30, phase="journal_ok")
            path = Path(directory) / NAME
            original = path.read_bytes()
            for pid in (False, 0, -1, "123"):
                with self.assertRaises(ValueError):
                    write_heartbeat(directory, interval=30, phase="sampling", pid=pid)
                self.assertEqual(path.read_bytes(), original)

    def test_lock_must_be_private_regular_file(self):
        with TemporaryDirectory() as directory:
            write_heartbeat(directory, interval=30, phase="journal_ok")
            lock = Path(directory) / "guardian-observer.lock"
            lock.mkdir()
            self.assertEqual(inspect_heartbeat(directory, require_lock=True)["state"], "unavailable")
            lock.rmdir()
            lock.touch(mode=0o644)
            lock.chmod(0o644)
            self.assertEqual(inspect_heartbeat(directory, require_lock=True)["state"], "unavailable")
            lock.chmod(0o600)
            self.assertEqual(inspect_heartbeat(directory, require_lock=True)["state"], "stopped")

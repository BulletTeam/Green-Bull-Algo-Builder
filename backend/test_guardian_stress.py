from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from gb_backend.reliability.guardian import memory_probe,tcp_probe,load_probe
from gb_backend.reliability.stress import evaluate,evaluate_snapshot,replay,policy

BASE=int(datetime(2026,12,4,9,15,tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()*1000)

def bar(i,opening=100,closing=100):
    return dict(start_ms=BASE+i*60000,open=str(opening),close=str(closing),
                high=str(max(opening,closing)),low=str(min(opening,closing)),
                source="fixture",segment="nse_cm",token="1")

class StressTests(TestCase):
    def test_directions_threshold_and_gap(self):
        self.assertEqual(evaluate([bar(0,100,98)])["state"],"critical")
        self.assertEqual(evaluate([bar(0,100,98)])["direction"],"down")
        self.assertEqual(evaluate([bar(0,100,101)])["state"],"warning")
        self.assertEqual(evaluate([bar(0,100,101)])["direction"],"up")
        self.assertEqual(evaluate([bar(0)])["state"],"normal")
        r=evaluate([bar(0),bar(1),bar(3),bar(4),bar(5)])
        self.assertEqual(r["windows"][1]["state"],"unavailable")
        self.assertFalse(r["coverage_verified"])
        self.assertFalse(r["execution_eligible"])
    def test_five_minute_and_invalid_data(self):
        rows=[bar(i,100-i*.4,100-(i+1)*.4) for i in range(5)]
        self.assertEqual(evaluate(rows)["minutes"],5)
        self.assertEqual(evaluate(rows)["state"],"critical")
        self.assertEqual(evaluate([bar(0,0,0)])["state"],"unavailable")
        self.assertEqual(evaluate([bar(-1)])["state"],"unavailable")
        with self.assertRaises(ValueError):policy("1.5","0.75")
        with self.assertRaises(ValueError):policy("NaN","2")
    def test_scope_freshness_and_replay(self):
        s=dict(state="receiving",interval_seconds=60,chart=dict(current=bar(0,100,98),
            closed=[],generation=1,execution_eligible=False))
        self.assertEqual(evaluate_snapshot(s)["state"],"critical")
        self.assertEqual(evaluate_snapshot({**s,"state":"connecting"})["state"],"unavailable")
        self.assertEqual(evaluate_snapshot({**s,"chart":None})["state"],"unavailable")
        s["chart"]["closed"]=[{**bar(-1),"token":"2"}]
        self.assertEqual(evaluate_snapshot(s)["reason"],"observation_identity_changed")
        result=replay([bar(0,100,98),bar(1,98,99)])
        self.assertEqual(result["counts"]["critical"],1)
        self.assertFalse(result["live"])
        self.assertFalse(result["execution_eligible"])

class HostProbeTests(TestCase):
    def test_memory_read_and_missing(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"meminfo"
            path.write_text("MemTotal: 1000000 kB\nMemAvailable: 20000 kB\n")
            self.assertEqual(memory_probe(path)["state"],"critical")
            path.write_text("MemTotal: 1000000 kB\nMemAvailable: 500000 kB\n")
            self.assertEqual(memory_probe(path)["state"],"healthy")
            self.assertEqual(memory_probe(path.with_name("missing"))["state"],"unavailable")
    def test_listener_failure_redaction_and_load(self):
        with patch("socket.create_connection",side_effect=OSError("private detail")):
            self.assertEqual(tcp_probe(8000)["evidence"]["reason"],"unreachable")
        with patch("os.getloadavg",return_value=(20,0,0)),patch("os.cpu_count",return_value=2):
            self.assertEqual(load_probe()["state"],"warning")

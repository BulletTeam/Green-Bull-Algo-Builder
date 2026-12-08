"""Guardian observation regressions; no real listeners, brokers or external services."""
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from gb_backend.reliability import guardian as g


class GuardianSampleTests(TestCase):
    def test_http_requires_literal_boolean_and_unique_fields(self):
        with patch("http.client.HTTPConnection") as connection:
            response=connection.return_value.getresponse.return_value
            response.status=200
            for raw in (b'{"ok":1}',b'{"ok":false,"ok":true}',b'{"ok":true,"extra":0}',b'[]'):
                response.read.return_value=raw
                self.assertEqual(g.market_http_probe()["state"],"critical")
            response.read.return_value=b'{"ok":true}'
            self.assertIn(g.market_http_probe()["state"],("healthy","warning"))

    def test_resource_thresholds_use_unrounded_values(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"meminfo"
            path.write_text("MemTotal: 100000 kB\nMemAvailable: 2999 kB\n")
            self.assertEqual(g.memory_probe(path)["state"],"critical")
            for body in ("MemTotal: 1000 MB\nMemAvailable: 20 kB\n",
                         "MemTotal: 1000 kB\nMemTotal: 1000 kB\nMemAvailable: 20 kB\n"):
                path.write_text(body)
                self.assertEqual(g.memory_probe(path)["state"],"unavailable")
        with patch("shutil.disk_usage",return_value=(10**11,0,1999999999)):
            self.assertEqual(g.disk_probe(".")["state"],"critical")
        with patch("shutil.disk_usage",return_value=(100,0,101)):
            self.assertEqual(g.disk_probe(".")["state"],"unavailable")
        with patch("os.getloadavg",return_value=(4.001,0,0)),patch("os.cpu_count",return_value=2):
            self.assertEqual(g.load_probe()["state"],"warning")
        with patch("os.getloadavg",return_value=(float("nan"),0,0)):
            self.assertEqual(g.load_probe()["state"],"unavailable")

    def test_cycle_uses_one_timestamp_and_validates_before_transaction(self):
        stamp=datetime(2025,1,2,3,45,tzinfo=timezone.utc)
        calls=[]
        class Identity:
            @contextmanager
            def transaction(self):
                yield self
            def execute(self,stmt,params=None):
                calls.append((str(stmt),params))
                return SimpleNamespace(scalar_one=lambda:stamp)
        samples={name:g.result("healthy",kind="fixture") for name in g.CHECKS}
        g.record_cycle(Identity(),samples)
        history=[p for sql,p in calls if "INSERT INTO gb_identity.guardian_samples" in sql]
        health=[p for sql,p in calls if "INSERT INTO gb_identity.guardian_health" in sql]
        self.assertEqual(len(history),len(g.CHECKS))
        self.assertEqual(len(health),len(g.CHECKS))
        self.assertTrue(all(p["sampled"]==stamp for p in history+health))
        calls.clear()
        samples[g.CHECKS[-1]]=g.result("healthy",bad=float("nan"))
        with self.assertRaises(ValueError):g.record_cycle(Identity(),samples)
        self.assertEqual(calls,[])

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

class HeartbeatWatchdogTests(TestCase):
    def test_private_heartbeat_and_staleness(self):
        import json
        import os
        from gb_backend.reliability.heartbeat import NAME,write_heartbeat,inspect_heartbeat
        with TemporaryDirectory() as d:
            write_heartbeat(d,interval=30,phase="journal_unavailable")
            self.assertEqual(inspect_heartbeat(d)["state"],"degraded")
            self.assertEqual(inspect_heartbeat(d,expected_pid=os.getpid()+1)["reason"],"different_process")
            p=Path(d)/NAME
            data=json.loads(p.read_text())
            self.assertEqual(inspect_heartbeat(d,now=data["stamp"]+400,monotonic_now=data["monotonic"]+400)["state"],"stale")
            p.unlink();p.symlink_to("/etc/passwd")
            self.assertEqual(inspect_heartbeat(d)["state"],"unavailable")
    def test_bounded_restart_of_only_owned_guardian(self):
        from unittest.mock import Mock
        from gb_backend.reliability.watchdog import supervise
        failed=Mock();failed.poll.return_value=3;failed.returncode=3
        clean=Mock();clean.poll.return_value=0;clean.returncode=0
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
        with patch("subprocess.Popen",side_effect=[failed,clean]) as launch:
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop),0)
            self.assertEqual(launch.call_count,2)
            failed.wait.assert_called_once();clean.wait.assert_called_once()
            failed.terminate.assert_not_called();clean.terminate.assert_not_called()
        with patch("subprocess.Popen",return_value=failed) as launch:
            self.assertEqual(supervise(["guardian"],restart_budget=0,stop=stop),1)
            launch.assert_called_once()
    def test_market_http_liveness_requires_expected_response(self):
        from gb_backend.reliability.guardian import market_http_probe
        with patch("http.client.HTTPConnection") as conn:
            response=conn.return_value.getresponse.return_value
            response.status=200;response.read.return_value=b'{"ok":true}'
            self.assertIn(market_http_probe()["state"],("healthy","warning"))
            response.read.return_value=b'{"unrelated":true}'
            self.assertEqual(market_http_probe()["state"],"critical")
            conn.return_value.request.assert_called_with("GET","/health",headers={"Connection":"close"})


class IdentityReadBoundariesTests(TestCase):
    def test_guardian_invalid_interval_is_explicitly_stale(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock
        from gb_backend.database.pg_identity import PgIdentity
        auth=object.__new__(PgIdentity)
        auth.identity=SimpleNamespace(transaction=lambda:nullcontext(object()))
        auth.principal=lambda c,t:{"role":"owner"}
        def query(c,statement,**params):
            r=Mock()
            data=[dict(check_id="disk",state="healthy",evidence={"interval_seconds":None},
                       age_seconds=1,sampled_at=datetime(2026,12,4))] if "FROM gb_identity.guardian_health" in statement else []
            r.mappings.return_value.all.return_value=data
            r.scalar_one.return_value=0
            return r
        with patch("gb_backend.database.pg_identity.query",side_effect=query):
            status=auth.guardian_status("fixture")
        self.assertEqual(status["supervisor_state"],"stale")
        self.assertEqual(status["checks"][0]["evidence_state"],"invalid_interval")
        self.assertFalse(status["recovery_authority"])

    def test_notification_body_is_exact_without_owner_overrides(self):
        from gb_backend.database.pg_identity import PgIdentity
        auth=object.__new__(PgIdentity)
        for body in (None,{},{"before":"bad\nmarker"},{"before":None,"owner_id":"synthetic"}):
            with self.subTest(body=body),self.assertRaises(ValueError):
                auth.notification_list("fixture",body)
        for body in (None,{},{"event_id":"bad\nmarker","read":True},
                     {"event_id":"ok","read":True,"owner_id":"synthetic"}):
            with self.subTest(body=body),self.assertRaises(ValueError):
                auth.notification_mark("fixture",body)

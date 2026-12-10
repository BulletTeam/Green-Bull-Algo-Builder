import contextlib
import io
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import local_start


class LocalStartTests(unittest.TestCase):
    @patch("local_start.subprocess.call", return_value=0)
    def test_market_loopback(self, call):
        self.assertEqual(local_start.main(["market"]), 0)
        call.assert_called_once_with([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"], cwd=local_start.ROOT / "backend")

    @patch("local_start.subprocess.call", return_value=7)
    def test_builder_separate_port_and_default_light_mode(self, call):
        self.assertEqual(local_start.main(["builder", "--db", "data with spaces"]), 7)
        cmd = call.call_args.args[0]
        self.assertEqual(cmd[2:6], ["--host", "127.0.0.1", "--port", "8001"])
        self.assertEqual(cmd[7], str(Path("data with spaces").resolve()))
        self.assertIn("--market-only", cmd)
        self.assertEqual(call.call_args.kwargs["cwd"], local_start.ROOT / "builder")

    @patch("local_start.subprocess.call", return_value=0)
    def test_full_builder_explicit_and_date_bounds(self, call):
        local_start.main(["builder", "--full-builder", "--inst", "BN", "--from", "2026-01-01", "--to", "2026-02-01"])
        cmd = call.call_args.args[0]
        self.assertNotIn("--market-only", cmd)
        self.assertEqual(cmd[-6:], ["--inst", "BN", "--from", "2026-01-01", "--to", "2026-02-01"])

    @patch("local_start.subprocess.call")
    def test_reject_incompatible_options(self, call):
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in (["market", "--full-builder"], ["builder", "--host", "0.0.0.0"], ["market", "--port", "8001"]):
                with self.assertRaises(SystemExit):
                    local_start.main(argv)
        call.assert_not_called()


    @patch("local_start.supervise", return_value=0)
    def test_both_preserves_ports_and_light_mode(self, supervise):
        self.assertEqual(local_start.main(["both", "--inst", "BN"]), 0)
        (market, market_dir), (builder, builder_dir) = supervise.call_args.args[0]
        self.assertEqual(market[-2:], ["--port", "8000"])
        self.assertEqual(builder[4:6], ["--port", "8001"])
        self.assertIn("--market-only", builder)
        self.assertEqual(market_dir, local_start.ROOT / "backend")
        self.assertEqual(builder_dir, local_start.ROOT / "builder")

    @patch("local_start.subprocess.Popen")
    def test_peer_exit_stops_only_owned_running_child(self, popen):
        exited = Mock()
        exited.poll.return_value = 3
        running = Mock()
        running.poll.return_value = None
        popen.side_effect = [exited, running]
        self.assertEqual(local_start.supervise([(["one"], "."), (["two"], ".")]), 3)
        exited.terminate.assert_not_called()
        running.terminate.assert_called_once()
        running.wait.assert_called_once_with(timeout=5)

    @patch("local_start.subprocess.Popen")
    def test_second_start_failure_cleans_up_first(self, popen):
        first = Mock()
        first.poll.return_value = None
        popen.side_effect = [first, OSError("fixture")]
        with self.assertRaises(OSError):
            local_start.supervise([(["one"], "."), (["two"], ".")])
        first.terminate.assert_called_once()
        first.wait.assert_called_once_with(timeout=5)

    @patch("local_start.subprocess.Popen")
    def test_timeout_escalates_only_owned_child(self, popen):
        first, second = Mock(), Mock()
        first.poll.return_value = 0
        second.poll.return_value = None
        second.wait.side_effect = [subprocess.TimeoutExpired("fixture", 5), 0]
        popen.side_effect = [first, second]
        self.assertEqual(local_start.supervise([(["one"], "."), (["two"], ".")]), 1)
        first.kill.assert_not_called()
        second.kill.assert_called_once()


    @patch("local_start.subprocess.Popen")
    def test_stuck_owned_child_prevents_replacement(self,popen):
        child=Mock()
        child.poll.return_value=7
        child.wait.side_effect=subprocess.TimeoutExpired("private fixture",5)
        popen.return_value=child
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(local_start.supervise([(["fixture"],".")],restart_attempts=2),1)
        self.assertEqual([c.kwargs["timeout"] for c in child.wait.call_args_list],[5,2])
        self.assertIn("cannot confirm child shutdown",err.getvalue())
        self.assertNotIn("private fixture",err.getvalue())
        child.kill.assert_called_once()
        popen.assert_called_once()

    @patch("local_start.time.sleep")
    @patch("local_start.subprocess.Popen")
    def test_bounded_restart_reaps_pair_before_relaunch(self, popen, sleep):
        first, peer, restarted, last = [Mock() for _ in range(4)]
        first.poll.return_value=3
        peer.poll.return_value=None
        restarted.poll.return_value=7
        last.poll.return_value=None
        children=iter([first,peer,restarted,last])
        def launch(*args,**kwargs):
            child=next(children)
            if child is restarted:
                first.wait.assert_called_once_with(timeout=5)
                peer.wait.assert_called_once_with(timeout=5)
            return child
        popen.side_effect=launch
        self.assertEqual(local_start.supervise([(["one"],"."),(["two"],".")],restart_attempts=1),7)
        self.assertEqual(popen.call_count,4)
        peer.terminate.assert_called_once()
        last.terminate.assert_called_once()
        self.assertEqual(sleep.call_count,10)

    @patch("local_start.subprocess.Popen")
    def test_clean_exit_does_not_restart(self,popen):
        child=Mock()
        child.poll.return_value=0
        popen.return_value=child
        self.assertEqual(local_start.supervise([(["one"],".")],restart_attempts=5),1)
        popen.assert_called_once()

    @patch("local_start.time.sleep")
    @patch("local_start.subprocess.Popen")
    def test_interrupt_backoff_does_not_restart(self,popen,sleep):
        child=Mock()
        child.poll.return_value=2
        popen.return_value=child
        sleep.side_effect=KeyboardInterrupt
        self.assertEqual(local_start.supervise([(["one"],".")],restart_attempts=2),130)
        popen.assert_called_once()
        child.wait.assert_called_once_with(timeout=5)

    @patch("local_start.time.sleep")
    @patch("local_start.subprocess.Popen")
    @patch("local_start.signal.signal")
    def test_sigterm_backoff_does_not_restart(self,signal,popen,sleep):
        child=Mock()
        child.poll.return_value=2
        popen.return_value=child
        def terminate(_):
            signal.call_args_list[0].args[1](15,None)
        sleep.side_effect=terminate
        self.assertEqual(local_start.supervise([(["one"],".")],restart_attempts=2),130)
        popen.assert_called_once()

    @patch("local_start.supervise",return_value=0)
    def test_restart_cli_is_explicit(self,supervise):
        self.assertEqual(local_start.main(["both","--restart-attempts","3"]),0)
        self.assertEqual(supervise.call_args.kwargs,{"restart_attempts":3})
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            local_start.main(["market","--restart-attempts","1"])

    @patch("local_start.supervise", return_value=0)
    def test_app_launch_uses_actual_desk_validation_and_fixed_origins(self, supervise):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cert, key = root / "cert.pem", root / "key.pem"
            cert.write_text("fixture")
            key.write_text("fixture")
            key.chmod(0o600)
            argv = ["app", "--cert", str(cert), "--key", str(key),
                    "--runtime-dir", str(root), "--pg-port", "5434"]
            self.assertEqual(local_start.main(argv), 0)
            market, builder, desk = supervise.call_args.args[0]
            self.assertEqual(market[0][-2:], ["--port", "8000"])
            self.assertEqual(builder[0][4:6], ["--port", "8001"])
            self.assertIn("pg_identity_api:app_factory", desk[0])
            self.assertEqual(desk[2]["GB_AUTH_ORIGIN"], "https://127.0.0.1:8443")
            self.assertEqual(desk[2]["GB_PG_PORT"], "5434")
            self.assertEqual(desk[2]["GB_RUNTIME_DIR"], str(root))
            self.assertIn("--no-proxy-headers", desk[0])
            supervise.reset_mock()
            key.chmod(0o644)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                local_start.main(argv)
            supervise.assert_not_called()

    @patch("local_start.subprocess.Popen")
    def test_supervised_desk_receives_its_environment(self, popen):
        market, builder, desk = [Mock() for _ in range(3)]
        market.poll.return_value = None
        builder.poll.return_value = None
        desk.poll.return_value = 7
        popen.side_effect = [market, builder, desk]
        env = {"GB_AUTH_ORIGIN": "https://127.0.0.1:8443"}
        self.assertEqual(local_start.supervise([(["market"], "."), (["builder"], "."),
                                                (["desk"], ".", env)]), 7)
        self.assertEqual(popen.call_args.kwargs, {"cwd": ".", "env": env})
        market.terminate.assert_called_once()
        builder.terminate.assert_called_once()

    @patch("local_start.supervise")
    def test_app_requires_tls_and_other_modes_reject_desk_options(self, supervise):
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in (["app"], ["both", "--cert", "cert.pem"]):
                with self.assertRaises(SystemExit):
                    local_start.main(argv)
        supervise.assert_not_called()


    @patch("local_start.subprocess.Popen")
    def test_guardian_watchdog_failure_does_not_restart_services(self,popen):
        observer,service=Mock(),Mock()
        observer.poll.return_value=2
        service.poll.return_value=7
        popen.side_effect=[observer,service]
        with contextlib.redirect_stderr(io.StringIO()) as err:
            result=local_start.supervise([(["service"],".")],restart_attempts=0,
                                          observer_spec=(["watchdog"],"."))
        self.assertEqual(result,7)
        self.assertIn("monitoring unavailable",err.getvalue())
        observer.wait.assert_called_once_with()
        service.terminate.assert_not_called()
        self.assertEqual(popen.call_count,2)

    @patch("local_start.subprocess.Popen")
    def test_guardian_launch_failure_explicit_and_service_still_reaped(self,popen):
        service=Mock();service.poll.return_value=4
        popen.side_effect=[OSError("private detail"),service]
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(local_start.supervise([(["service"],".")],
                observer_spec=(["watchdog"],".")),4)
        self.assertIn("monitoring not active",err.getvalue())
        self.assertNotIn("private detail",err.getvalue())
        service.wait.assert_called_once_with(timeout=5)

    @patch("local_start.supervise",return_value=0)
    def test_guardian_cli_uses_validated_desk_runtime(self,supervise):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);cert=root/"cert.pem";key=root/"key.pem"
            cert.write_text("fixture");key.write_text("fixture");key.chmod(0o600)
            argv=["app","--cert",str(cert),"--key",str(key),"--runtime-dir",str(root),
                  "--pg-port","5434","--guardian","--guardian-interval","45",
                  "--guardian-restart-budget","0"]
            self.assertEqual(local_start.main(argv),0)
            observer,cwd=supervise.call_args.kwargs["observer_spec"]
            self.assertEqual(observer,[sys.executable,"-m","gb_backend.reliability.watchdog","supervise",
                "--runtime-dir",str(root),"--pg-port","5434","--desk-port","8443",
                "--interval","45","--restart-budget","0"])
            self.assertEqual(cwd,local_start.ROOT/"backend")
        for args in (["both","--guardian"],["app","--guardian-interval","45"]):
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                local_start.main(args)


    @patch("local_start.subprocess.Popen")
    def test_observer_survives_bounded_service_restart(self,popen):
        watcher,first,second=Mock(),Mock(),Mock()
        watcher.poll.return_value=None
        first.poll.return_value=5
        second.poll.return_value=7
        popen.side_effect=[watcher,first,second]
        with patch("local_start.time.sleep"):
            code=local_start.supervise([(["service"],".")],restart_attempts=1,
                                        observer_spec=(["watchdog"],"."))
        self.assertEqual(code,7)
        self.assertEqual(popen.call_count,3)
        self.assertEqual([x.args[0] for x in popen.call_args_list],
                         [["watchdog"],["service"],["service"]])
        first.wait.assert_called_once_with(timeout=5)
        second.wait.assert_called_once_with(timeout=5)
        watcher.terminate.assert_called_once()
        watcher.wait.assert_called_once_with(timeout=15)

    @patch("local_start.subprocess.Popen")
    def test_no_services_cannot_start_orphan_observer(self,popen):
        with self.assertRaises(ValueError):
            local_start.supervise([],observer_spec=(["watchdog"],"."))
        popen.assert_not_called()

if __name__ == "__main__":
    unittest.main()

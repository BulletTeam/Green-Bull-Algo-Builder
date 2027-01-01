from unittest import TestCase
from unittest.mock import Mock, patch
from gb_backend.reliability.watchdog import supervise

class WatchdogRecoveryTests(TestCase):
    def test_stale_child_is_restarted_within_budget(self):
        child=Mock(pid=123,returncode=-15);child.poll.side_effect=lambda:-15 if child.terminate.called else None
        clean=Mock();clean.poll.return_value=0;clean.returncode=0
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
        times=iter(range(0,1000,15))
        # Bound the old implementation too: stop if the simulated loop never repairs.
        checks=[False]*30+[True]
        stop.is_set.side_effect=lambda: checks.pop(0) if checks else True
        with patch("subprocess.Popen",side_effect=[child,clean]) as launch, patch("time.monotonic",side_effect=lambda:next(times)), patch("gb_backend.reliability.watchdog.inspect_heartbeat",return_value={"state":"stale","pid":123}) as inspect:
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",restart=lambda begin:begin(),interrupt=lambda begin:begin()),0)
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

    @staticmethod
    def _live_child_until_clean_exit():
        # No real child and no intentional stop: the existing child exits
        # spontaneously after the observation period. A forbidden TERM must
        # therefore never be hidden by legitimate shutdown cleanup.
        waits=[0]
        child=Mock(pid=123,returncode=0)
        child.poll.side_effect=lambda:0 if waits[0]>=25 else None
        stop=Mock();stop.is_set.return_value=False
        def wait(_seconds):waits[0]+=1;return False
        stop.wait.side_effect=wait
        times=iter(range(0,3000,15))
        return child,stop,times

    def test_live_child_not_interrupted_without_current_permission_or_budget(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from gb_backend.reliability.playbooks import with_durable_permission
        for enabled,budget in ((False,1),(None,1),(True,0)):
            with self.subTest(enabled=enabled,budget=budget):
                child,stop,times=self._live_child_until_clean_exit()
                queries=[]
                @contextmanager
                def transaction():
                    def execute(statement,params):
                        queries.append(str(statement))
                        self.assertIn("FOR SHARE OF p,u",str(statement))
                        self.assertIn("u.active",str(statement))
                        self.assertEqual(params,{"p":"restart_worker"})
                        return SimpleNamespace(scalar_one_or_none=lambda:enabled)
                    yield SimpleNamespace(execute=execute)
                pool=SimpleNamespace(transaction=transaction)
                restart=Mock(side_effect=AssertionError("unexpected replacement"))
                interrupt=Mock(side_effect=lambda begin:with_durable_permission(pool,"restart_worker",begin))
                with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                        "gb_backend.reliability.watchdog.inspect_heartbeat",return_value={"state":"stale","pid":123}):
                    self.assertEqual(supervise(["guardian"],restart_budget=budget,stop=stop,directory="fixture",
                        restart=restart,interrupt=interrupt),0)
                self.assertEqual(launch.call_count,1)
                self.assertEqual(interrupt.call_count,1 if budget else 0)
                self.assertEqual(len(queries),1 if budget else 0)
                child.terminate.assert_not_called();child.kill.assert_not_called();restart.assert_not_called()

    def test_missing_or_failed_permission_preserves_live_child(self):
        for interrupt in (None,Mock(side_effect=RuntimeError("private-fixture"))):
            child,stop,times=self._live_child_until_clean_exit()
            with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                    "gb_backend.reliability.watchdog.inspect_heartbeat",return_value={"state":"stale","pid":123}),patch("builtins.print") as log:
                self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",
                    restart=Mock(return_value=None),interrupt=interrupt),0)
            self.assertEqual(launch.call_count,1)
            child.terminate.assert_not_called();child.kill.assert_not_called()
            self.assertIn("guardian_interrupt_blocked",str(log.call_args_list))
            self.assertNotIn("private-fixture",str(log.call_args_list))
            if interrupt is not None:interrupt.assert_called_once()

    def test_heartbeat_recovers_while_permission_waits_never_terminate(self):
        child,stop,times=self._live_child_until_clean_exit()
        healthy=[False]
        def permitted(begin):
            healthy[0]=True
            return begin()
        with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                "gb_backend.reliability.watchdog.inspect_heartbeat",side_effect=lambda *_a,**_kw:{"state":"observed" if healthy[0] else "stale","pid":123}):
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",restart=Mock(return_value=None),interrupt=permitted),0)
        self.assertTrue(healthy[0])
        self.assertEqual(launch.call_count,1)
        child.terminate.assert_not_called();child.kill.assert_not_called()

    def test_authorized_termination_attempt_is_bounded_and_replacement_rechecks_policy(self):
        child,stop,times=self._live_child_until_clean_exit()
        # Ignores TERM until spontaneous exit. Do not force kill or repeat.
        restart=Mock(return_value=None)
        interrupt=Mock(side_effect=lambda begin:begin())
        with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                "gb_backend.reliability.watchdog.inspect_heartbeat",return_value={"state":"stale","pid":123}),patch("builtins.print") as log:
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",
                restart=restart,interrupt=interrupt),1)
        self.assertEqual(launch.call_count,1)
        interrupt.assert_called_once();restart.assert_called_once()
        child.terminate.assert_called_once();child.kill.assert_not_called()
        self.assertIn("guardian_interrupt_unresolved",str(log.call_args_list))
        self.assertIn("guardian_restart_blocked",str(log.call_args_list))

    def test_uncertain_termination_never_reissued_after_healthy_then_stale(self):
        child,stop,times=self._live_child_until_clean_exit()
        waits=[0]
        child.poll.side_effect=lambda:0 if waits[0]>=26 else None
        def wait(_):waits[0]+=1;return False
        stop.wait.side_effect=wait
        child.terminate.side_effect=TimeoutError("private uncertain termination")
        interrupt=Mock(side_effect=lambda begin:begin())
        restart=Mock(return_value=None)
        def heartbeat(*_args,**_kwargs):
            return {"state":"observed" if 10<=waits[0]<=13 else "stale","pid":123}
        with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                "gb_backend.reliability.watchdog.inspect_heartbeat",side_effect=heartbeat),patch("builtins.print") as log:
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",
                restart=restart,interrupt=interrupt),0)
        # An observed heartbeat is not a receipt for an earlier TERM.
        launch.assert_called_once()
        interrupt.assert_called_once()
        child.terminate.assert_called_once()
        child.kill.assert_not_called();restart.assert_not_called()
        events=str(log.call_args_list)
        self.assertIn("guardian_interrupt_unresolved",events)
        self.assertIn("termination_outcome_unknown",events)
        self.assertNotIn("guardian_interrupt_blocked",events)
        self.assertNotIn("private uncertain termination",events)

    def test_guarded_callback_cannot_repeat_uncertain_termination(self):
        child,stop,times=self._live_child_until_clean_exit()
        child.terminate.side_effect=TimeoutError("private uncertain termination")
        def gated_twice(begin):
            try:begin()
            except TimeoutError:pass
            return begin()
        interrupt=Mock(side_effect=gated_twice)
        restart=Mock(return_value=None)
        with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                "gb_backend.reliability.watchdog.inspect_heartbeat",return_value={"state":"stale","pid":123}):
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",
                restart=restart,interrupt=interrupt),0)
        launch.assert_called_once();interrupt.assert_called_once()
        child.terminate.assert_called_once();child.kill.assert_not_called();restart.assert_not_called()

    def test_permission_decline_before_termination_can_requalify_after_health_recovery(self):
        child,stop,times=self._live_child_until_clean_exit()
        waits=[0]
        child.poll.side_effect=lambda:0 if waits[0]>=26 else None
        def wait(_):waits[0]+=1;return False
        stop.wait.side_effect=wait
        calls=[]
        def permit(begin):
            calls.append(True)
            # First denial never enters the side-effect boundary.
            if len(calls)==1:return None
            return begin()
        def heartbeat(*_args,**_kwargs):
            return {"state":"observed" if 10<=waits[0]<=13 else "stale","pid":123}
        restart=Mock(return_value=None)
        with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                "gb_backend.reliability.watchdog.inspect_heartbeat",side_effect=heartbeat):
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",
                restart=restart,interrupt=permit),1)
        launch.assert_called_once()
        self.assertEqual(calls,[True,True])
        child.terminate.assert_called_once();child.kill.assert_not_called();restart.assert_called_once()

    def test_intentional_stop_still_cleans_up_owned_child(self):
        from threading import Event
        import subprocess
        stop=Event();child=Mock(pid=123);child.poll.return_value=None
        def wait(*args,**kwargs):
            if kwargs.get("timeout")==10:raise subprocess.TimeoutExpired("fixture",10)
        child.wait.side_effect=wait
        real_wait=stop.wait
        def stop_now(_seconds):
            stop.set()
            return real_wait(0)
        with patch.object(stop,"wait",side_effect=stop_now),patch("subprocess.Popen",return_value=child) as launch:
            self.assertEqual(supervise(["guardian"],stop=stop),0)
        launch.assert_called_once();child.terminate.assert_called_once();child.kill.assert_called_once()

    def test_interruption_without_guarded_replacement_callback_never_terminates(self):
        child,stop,times=self._live_child_until_clean_exit()
        interrupt=Mock(side_effect=lambda begin:begin())
        with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                "gb_backend.reliability.watchdog.inspect_heartbeat",return_value={"state":"stale","pid":123}):
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",interrupt=interrupt),0)
        self.assertEqual(launch.call_count,1)
        interrupt.assert_not_called()
        child.terminate.assert_not_called();child.kill.assert_not_called()

    def test_cli_registers_independent_durable_interruption_and_replacement_gates(self):
        from pathlib import Path
        import fcntl,pg_provision,credential_vault,pg_runtime
        from gb_backend.reliability import watchdog
        pool=Mock()
        launched=[]
        def simulated_supervise(command,**kwargs):
            # Inspect actual CLI wiring without launching or signalling anything.
            self.assertIn("gb_backend.reliability.guardian",command)
            self.assertEqual(kwargs["restart_budget"],2)
            begin=Mock(return_value=True)
            self.assertTrue(kwargs["interrupt"](begin))
            self.assertTrue(kwargs["restart"](begin))
            begin.assert_called()
            launched.append(True)
            return 0
        with patch.object(watchdog,"private_dir",return_value=Path("/tmp/fixture-not-opened")),patch("os.open",return_value=101),patch("os.close"),patch(
                "fcntl.flock"),patch("signal.signal"),patch("pg_provision.credentials",return_value={"identity":"fixture-password"}),patch(
                "credential_vault.LocalVault"),patch("pg_runtime.RuntimePool",return_value=pool),patch.object(watchdog,"supervise",side_effect=simulated_supervise),patch(
                "gb_backend.reliability.playbooks.with_durable_permission",side_effect=lambda _pool,_name,begin,**_kw:begin()) as allowed,patch("subprocess.Popen") as popen:
            self.assertEqual(watchdog.main(["supervise","--restart-budget","2"]),0)
        self.assertEqual(launched,[True]);popen.assert_not_called()
        self.assertEqual([(call.args[0],call.args[1],call.kwargs) for call in allowed.call_args_list],
            [(pool,"restart_worker",{"record_restart":False}),(pool,"restart_worker",{"record_restart":True})])
        pool.dispose.assert_called_once()

    def test_unqualified_heartbeat_never_enters_interrupt_gate(self):
        for heartbeat in ({"state":"unavailable","reason":"different_process"},
                          {"state":"stale","pid":124},{"state":"stale","pid":True},
                          {"state":"stopped","reason":"observer_lock_not_held"},None):
            with self.subTest(heartbeat=heartbeat):
                child,stop,times=self._live_child_until_clean_exit()
                interrupt=Mock(side_effect=lambda begin:begin())
                restart=Mock(side_effect=lambda begin:begin())
                with patch("subprocess.Popen",return_value=child) as launch,patch("time.monotonic",side_effect=lambda:next(times)),patch(
                        "gb_backend.reliability.watchdog.inspect_heartbeat",return_value=heartbeat),patch("builtins.print") as log:
                    self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop,directory="fixture",
                        restart=restart,interrupt=interrupt),0)
                self.assertEqual(launch.call_count,1)
                interrupt.assert_not_called();restart.assert_not_called()
                child.terminate.assert_not_called();child.kill.assert_not_called()
                self.assertIn("heartbeat_unverified",str(log.call_args_list))

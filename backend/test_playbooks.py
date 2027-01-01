import unittest
from gb_backend.reliability import playbooks as pb


def ctx(**kw):
    base = dict(dependencies={"db": True}, data_integrity_ok=True, owner="u1",
                lease_owner="u1", lease_expires_at=1000.0)
    base.update(kw)
    return base


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


def book(name="restart_worker", calls=None, healthy=True, **kw):
    calls = calls if calls is not None else []
    return pb.Playbook(name, lambda t, c: calls.append(("act", t)),
                       health=lambda t, c: healthy, **kw)


class PlaybookTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.r = pb.PlaybookRunner(clock=self.clock)

    def test_only_approved_names_register(self):
        with self.assertRaises(ValueError):
            book("place_order")
        with self.assertRaises(ValueError):
            pb.Playbook("restart_worker", "x", health=lambda *a: True)

    def test_recovers_and_audits_without_exception_text(self):
        self.r.register(book())
        out = self.r.run("restart_worker", "w1", ctx())
        self.assertEqual((out["outcome"], out["attempts"]), ("recovered", 1))
        self.assertEqual(self.r.audit[-1]["outcome"], "recovered")

    def test_precheck_failure_isolates_without_acting(self):
        calls = []
        self.r.register(book(calls=calls))
        for bad, tag in [(ctx(dependencies={"db": False}), "dependency_down:db"),
                         (ctx(data_integrity_ok=None), "data_integrity_unverified"),
                         (ctx(lease_owner="u2"), "ownership_mismatch"),
                         (ctx(lease_expires_at=50.0), "lease_invalid"),
                         (ctx(expected_checkpoint_version=3, checkpoint_version=2),
                          "checkpoint_version_mismatch")]:
            out = self.r.run("restart_worker", "w1", bad)
            self.assertEqual(out["outcome"], "isolated")
            self.assertIn(tag, out["failed"])
        self.assertEqual(calls, [])

    def test_missing_inputs_are_failures_not_passes(self):
        self.r.register(book())
        out = self.r.run("restart_worker", "w1", {})
        self.assertEqual(out["outcome"], "isolated")
        self.assertIn("dependencies_unknown", out["failed"])

    def test_nonfinite_or_non_numeric_recovery_timing_is_rejected(self):
        invalid=(float("nan"),float("inf"),float("-inf"),True,"1",None,10**1000)
        for value in invalid:
            with self.subTest(backoff=type(value).__name__):
                with self.assertRaises(ValueError):
                    book(backoff=(value,))
            with self.subTest(cooldown=type(value).__name__):
                with self.assertRaises(ValueError):
                    book(breaker_cooldown=value)
        for bad in (None,False,"123"):
            with self.subTest(backoff=bad), self.assertRaises(ValueError):
                book(backoff=bad)
        self.assertEqual(book(backoff=iter((0,1.5))).backoff,(0,1.5))
        self.assertEqual(book(breaker_cooldown=300).breaker_cooldown,300.0)

    def test_retry_budget_is_bounded_with_backoff(self):
        sleeps, calls = [], []
        r = pb.PlaybookRunner(clock=self.clock, sleep=sleeps.append)
        r.register(book(calls=calls, healthy=False, retry_budget=2, backoff=(1, 2)))
        out = r.run("restart_worker", "w1", ctx())
        self.assertEqual((out["outcome"], out["attempts"]), ("escalated", 3))
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [1, 2])

    def test_retry_rechecks_lease_after_backoff_before_second_action(self):
        calls = []
        def sleep(delay):
            self.clock.t += delay
        r = pb.PlaybookRunner(clock=self.clock, sleep=sleep)
        r.register(book(calls=calls, healthy=False, retry_budget=2, backoff=(2,)))
        out = r.run("restart_worker", "w1", ctx(lease_expires_at=101.0))
        self.assertEqual((out["outcome"], out["attempts"]), ("isolated", 1))
        self.assertIn("lease_invalid", out["failed"])
        self.assertEqual(calls, [("act", "w1")])
        self.assertEqual(r.audit[-1]["outcome"], "isolated")

    def test_retry_rechecks_owner_and_checkpoint_after_backoff(self):
        calls = []
        context = ctx(expected_checkpoint_version=3, checkpoint_version=3)
        def sleep(_):
            context.update(lease_owner="u2", checkpoint_version=4)
        r = pb.PlaybookRunner(clock=self.clock, sleep=sleep)
        r.register(book(calls=calls, healthy=False, retry_budget=2))
        out = r.run("restart_worker", "w1", context)
        self.assertEqual((out["outcome"], out["attempts"]), ("isolated", 1))
        self.assertIn("ownership_mismatch", out["failed"])
        self.assertIn("checkpoint_version_mismatch", out["failed"])
        self.assertEqual(calls, [("act", "w1")])

    def test_admin_disable_during_backoff_fences_retry(self):
        calls = []
        def sleep(_):
            r.set_disabled("restart_worker", True, "admin")
        r = pb.PlaybookRunner(clock=self.clock, sleep=sleep)
        r.register(book(calls=calls, healthy=False, retry_budget=2))
        out = r.run("restart_worker", "w1", ctx())
        self.assertEqual((out["outcome"], out["attempts"]), ("disabled", 1))
        self.assertEqual(calls, [("act", "w1")])
        self.assertEqual(r.audit[-1]["outcome"], "disabled")

    def test_nonfinite_lease_never_authorizes_action(self):
        calls = []
        self.r.register(book(calls=calls))
        for expiry in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(expiry=expiry):
                out = self.r.run("restart_worker", "w1", ctx(lease_expires_at=expiry))
                self.assertEqual((out["outcome"], out["attempts"]), ("isolated", 0))
                self.assertIn("lease_invalid", out["failed"])
        self.assertEqual(calls, [])
        self.clock.t = float("nan")
        out = self.r.run("restart_worker", "w1", ctx())
        self.assertEqual((out["outcome"], out["attempts"]), ("isolated", 0))
        self.assertEqual(calls, [])

    def test_rollback_does_not_act_under_expired_lease(self):
        acts, rolls = [], []
        def health(*_):
            self.clock.t = 102.0
            return False
        self.r.register(pb.Playbook("invalidate_cache", lambda *args: acts.append(args),
                                    health=health, rollback=lambda *args: rolls.append(args),
                                    retry_budget=2))
        out = self.r.run("invalidate_cache", "cache", ctx(lease_expires_at=101.0))
        self.assertEqual((out["outcome"], out["attempts"]), ("isolated", 1))
        self.assertIn("lease_invalid", out["failed"])
        self.assertEqual(len(acts), 1)
        self.assertEqual(rolls, [])

    def test_action_exception_never_leaks_message(self):
        def boom(t, c):
            raise RuntimeError("secret-token-123")
        self.r.register(pb.Playbook("reconnect_feed", boom, health=lambda *a: True, retry_budget=0))
        out = self.r.run("reconnect_feed", "f", ctx())
        self.assertEqual(out["outcome"], "escalated")
        self.assertNotIn("secret", repr(out) + repr(self.r.audit))

    def test_rollback_runs_for_reversible_change(self):
        rolled = []
        self.r.register(book("invalidate_cache", healthy=False, retry_budget=0,
                             rollback=lambda t, c: rolled.append(t)))
        out = self.r.run("invalidate_cache", "c1", ctx())
        self.assertEqual(out["outcome"], "rolled_back")
        self.assertEqual(rolled, ["c1"])

    def test_failed_rollback_escalates(self):
        def bad(t, c):
            raise OSError("x")
        self.r.register(book("invalidate_cache", healthy=False, retry_budget=3, rollback=bad))
        out = self.r.run("invalidate_cache", "c1", ctx())
        self.assertEqual(out["outcome"], "escalated")
        self.assertEqual(out["attempts"], 1)

    def test_reconcile_failure_blocks_recovered(self):
        self.r.register(pb.Playbook("recover_checkpoint", lambda t, c: None,
                                    health=lambda *a: True, reconcile=lambda *a: False,
                                    retry_budget=0))
        out = self.r.run("recover_checkpoint", "run1", ctx())
        self.assertEqual(out["outcome"], "escalated")
        self.assertIn("reconciliation_failed", out["failed"])

    def test_ambiguous_action_never_retries_or_rolls_back_and_fences_same_target(self):
        for name in pb.APPROVED:
            with self.subTest(playbook=name):
                calls, sleeps = [], []
                r = pb.PlaybookRunner(clock=self.clock, sleep=sleeps.append)
                def action(target, context):
                    calls.append(("action", target))
                    context["effect"] = target
                    if target == "ambiguous":
                        raise TimeoutError("private action receipt")
                r.register(pb.Playbook(name, action,
                    health=lambda target, context: calls.append(("health", target)) or True,
                    rollback=lambda target, context: calls.append(("rollback", target)),
                    retry_budget=3, breaker_failures=1, breaker_cooldown=10))
                context = ctx()
                out = r.run(name, "ambiguous", context)
                self.assertEqual((out["outcome"], out["attempts"], out["phase"]),
                                 ("escalated", 1, "action"))
                self.assertIs(out["reconciliation_required"], True)
                self.assertEqual(out["failed"], ["action_raised", "TimeoutError"])
                self.assertEqual(context["effect"], "ambiguous")
                self.assertEqual(calls, [("action", "ambiguous")])
                self.assertEqual(sleeps, [])
                self.assertEqual(r._fail[name], 1)
                self.assertEqual(pb.to_admin_notice(r.audit[-1])["severity"], "critical")
                self.assertNotIn("private action receipt", repr(out) + repr(r.audit))
                self.assertEqual(r.run(name, "ambiguous", ctx())["outcome"], "circuit_open")
                self.clock.t += 11
                r.set_disabled(name, True, "fixture-owner")
                self.assertEqual(r.run(name, "ambiguous", ctx())["outcome"], "disabled")
                r.set_disabled(name, False, "fixture-owner")
                out = r.run(name, "ambiguous", ctx())
                self.assertEqual((out["outcome"], out["attempts"], out["failed"]),
                                 ("escalated", 0, ["previous_outcome_unresolved"]))
                self.assertEqual(calls, [("action", "ambiguous")])
                self.assertEqual(r.run(name, "independent", ctx())["outcome"], "recovered")
                self.assertEqual(r.run(name, "ambiguous", ctx())["attempts"], 0)
                self.assertEqual(calls, [("action", "ambiguous"),
                                         ("action", "independent"), ("health", "independent")])

    def test_postcheck_exception_does_not_repeat_or_compensate_completed_action(self):
        for probe in ("health", "reconcile"):
            with self.subTest(probe=probe):
                calls, sleeps = [], []
                r = pb.PlaybookRunner(clock=self.clock, sleep=sleeps.append)
                def action(*_):
                    calls.append("action")
                def health(*_):
                    calls.append("health")
                    if probe == "health":
                        raise OSError("private health")
                    return True
                def reconcile(*_):
                    calls.append("reconcile")
                    raise OSError("private reconciliation")
                r.register(pb.Playbook("recover_checkpoint", action, health=health,
                    reconcile=reconcile, rollback=lambda *_: calls.append("rollback"),
                    retry_budget=3))
                out = r.run("recover_checkpoint", "run", ctx())
                self.assertEqual((out["outcome"], out["attempts"], out["phase"]),
                                 ("escalated", 1, "post"))
                self.assertEqual(out["failed"], ["post_raised", "OSError"])
                self.assertIs(out["reconciliation_required"], True)
                expected = ["action", "health"] + (["reconcile"] if probe == "reconcile" else [])
                self.assertEqual(calls, expected)
                self.assertEqual(sleeps, [])
                self.assertEqual(r.run("recover_checkpoint", "run", ctx())["attempts"], 0)
                self.assertEqual(calls, expected)
                self.assertNotIn("private", repr(out) + repr(r.audit))

    def test_rollback_exception_fences_future_action_even_after_other_target_recovers(self):
        calls = []
        def action(target, context):
            calls.append(("action", target))
        def rollback(target, context):
            calls.append(("rollback", target))
            raise TimeoutError("private rollback")
        self.r.register(pb.Playbook("invalidate_cache", action,
            health=lambda target, context: target != "ambiguous",
            rollback=rollback, retry_budget=3))
        out = self.r.run("invalidate_cache", "ambiguous", ctx())
        self.assertEqual((out["outcome"], out["attempts"], out["phase"]),
                         ("escalated", 1, "rollback"))
        self.assertEqual(out["failed"], ["rollback_raised", "TimeoutError"])
        self.assertIs(out["reconciliation_required"], True)
        self.assertEqual(calls, [("action", "ambiguous"), ("rollback", "ambiguous")])
        self.assertEqual(self.r.run("invalidate_cache", "independent", ctx())["outcome"], "recovered")
        self.assertEqual(self.r.run("invalidate_cache", "ambiguous", ctx())["attempts"], 0)
        self.assertEqual(calls, [("action", "ambiguous"), ("rollback", "ambiguous"),
                                 ("action", "independent")])

    def test_uncertainty_capacity_never_evicts_unresolved_target(self):
        from unittest.mock import patch
        calls = []
        def action(target, context):
            calls.append(target)
            raise RuntimeError("unknown receipt")
        self.r.register(pb.Playbook("reconnect_feed", action, health=lambda *_: True,
                                    breaker_failures=10))
        self.r.register(book("invalidate_cache"))
        with patch.object(pb, "MAX_UNRESOLVED", 1):
            for target in ("first", "second"):
                self.assertEqual(self.r.run("reconnect_feed", target, ctx())["attempts"], 1)
            for target in ("first", "second", "third"):
                self.assertEqual(self.r.run("reconnect_feed", target, ctx())["attempts"], 0)
        self.assertEqual(calls, ["first", "second"])
        self.assertEqual(self.r.run("invalidate_cache", "independent", ctx())["outcome"], "recovered")

    def test_uncertainty_overflow_fences_inflight_retry_or_compensation(self):
        from unittest.mock import patch
        calls = []
        def action(target, context):
            calls.append(("action", target))
            if target == "inner":
                raise TimeoutError("unknown receipt")
            self.assertEqual(self.r.run("reconnect_feed", "inner", ctx())["attempts"], 1)
        self.r.register(pb.Playbook("reconnect_feed", action, health=lambda *_: False,
            rollback=lambda target, context: calls.append(("rollback", target)),
            retry_budget=2))
        with patch.object(pb, "MAX_UNRESOLVED", 0):
            out = self.r.run("reconnect_feed", "outer", ctx())
        self.assertEqual((out["outcome"], out["attempts"], out["phase"]),
                         ("escalated", 1, "rollback_pre"))
        self.assertIs(out["reconciliation_required"], True)
        self.assertEqual(calls, [("action", "outer"), ("action", "inner")])

    def test_circuit_breaker_opens_then_closes_after_cooldown(self):
        calls = []
        self.r.register(book(calls=calls, healthy=False, retry_budget=0,
                             breaker_failures=2, breaker_cooldown=60))
        self.r.run("restart_worker", "w", ctx())
        out = self.r.run("restart_worker", "w", ctx())
        self.assertEqual(out["outcome"], "escalated")
        n = len(calls)
        self.assertEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "circuit_open")
        self.assertEqual(len(calls), n)
        self.clock.t += 61
        self.assertEqual(self.r.run("restart_worker", "w", ctx(lease_expires_at=2000.0))["outcome"],
                         "escalated")
        self.assertGreater(len(calls), n)

    def test_success_resets_failure_counter(self):
        state = {"ok": False}
        self.r.register(pb.Playbook("restart_worker", lambda t, c: None,
                                    health=lambda *a: state["ok"], retry_budget=0,
                                    breaker_failures=2))
        self.r.run("restart_worker", "w", ctx())
        state["ok"] = True
        self.assertEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "recovered")
        state["ok"] = False
        self.assertEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "escalated")
        self.assertNotEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "recovered")

    def test_same_target_lock_rejects_concurrent_run(self):
        inner = {}
        def act(t, c):
            inner["r"] = self.r.run("restart_worker", t, ctx())
        self.r.register(pb.Playbook("restart_worker", act, health=lambda *a: True))
        self.assertEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "recovered")
        self.assertEqual(inner["r"]["outcome"], "busy")
        self.assertEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "recovered")

    def test_admin_disable_blocks_and_is_audited(self):
        calls = []
        self.r.register(book(calls=calls))
        self.r.set_disabled("restart_worker", True, "admin1")
        self.assertEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "disabled")
        self.assertEqual(calls, [])
        self.assertEqual(self.r.audit[0]["actor"], "admin1")
        self.r.set_disabled("restart_worker", False, "admin1")
        self.assertEqual(self.r.run("restart_worker", "w", ctx())["outcome"], "recovered")
        with self.assertRaises(KeyError):
            self.r.set_disabled("nope", True, "a")

    def test_unregistered_run_and_audit_bound(self):
        with self.assertRaises(KeyError):
            self.r.run("restart_worker", "w", ctx())
        self.r.register(book())
        for i in range(pb.MAX_AUDIT + 20):
            self.r.run("restart_worker", f"w{i}", ctx())
        self.assertEqual(len(self.r.audit), pb.MAX_AUDIT)


if __name__ == "__main__":
    unittest.main()

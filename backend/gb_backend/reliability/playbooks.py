"""Approved, bounded, deterministic self-healing playbooks (GB-16-06, GB-16-07).

This module is a registry plus a runner. It owns NO side effect: every action,
health probe and rollback is injected by the caller, and only the fixed
playbook names below can be registered. It has no order, strategy-edit or
credential authority. A playbook run is: lock -> circuit breaker -> pre-checks
-> action (retry budget, deterministic backoff) -> post-checks -> rollback of
safe reversible changes or isolate/escalate. Raw exception messages are never
stored, only the exception class name. A callback that raises leaves its
outcome unknown: the runner must not repeat or compensate it without external
reconciliation. The in-process uncertainty fence is not durable evidence or
an authorization to recover a real service.
"""
import math
import threading

APPROVED = ("restart_worker", "reconnect_feed", "retry_idempotent_job",
            "resume_missing_data_fetch", "invalidate_cache", "recover_checkpoint")
OUTCOMES = ("recovered", "rolled_back", "escalated", "isolated", "disabled",
            "circuit_open", "busy")
MAX_AUDIT = 500
MAX_UNRESOLVED = MAX_AUDIT


def with_durable_permission(pool, name, begin, *, record_restart=False):
    """Start an approved action only while the enable decision and its current owner are locked.

    Do not turn a failed permission read into a retry. The callback should only
    begin the bounded action; it must never wait for the child to finish.
    """
    from sqlalchemy import text

    if name not in APPROVED:
        raise ValueError("playbook not approved")
    if record_restart and name != "restart_worker":
        raise ValueError("not a Guardian watchdog action")
    entered = False
    try:
        with pool.transaction() as conn:
            enabled = conn.execute(text("""SELECT p.enabled FROM gb_identity.guardian_playbook_policy p
                JOIN gb_identity.users u ON u.uid=p.updated_by
                WHERE p.playbook=:p AND u.active AND u.role='owner'
                FOR SHARE OF p,u"""),dict(p=name)).scalar_one_or_none()
            if enabled is not True:
                return None
            if record_restart:
                from uuid import uuid4
                conn.execute(text("""INSERT INTO gb_identity.guardian_actions
                    (event_id,action,playbook) VALUES(:id,'restart_started',:p)"""),dict(id=uuid4(),p=name))
            # The transaction rolls back the attempted journal entry if the
            # process cannot start. A cleanup/commit error must not hide a child we already started.
            result = begin()
            entered = True
            return result
    except Exception:
        if entered:
            return result
        return None


from contextlib import contextmanager


@contextmanager
def missing_data_permission(pool):
    """Only persisted, current owner approval for the fixed shared minute lane."""
    from sqlalchemy import text
    if pool.service!="identity":raise ValueError("identity role required")
    with pool.transaction() as c:
        enabled=c.execute(text("""SELECT p.enabled FROM gb_identity.guardian_playbook_policy p
            JOIN gb_identity.users u ON u.uid=p.updated_by
            WHERE p.playbook='resume_missing_data_fetch' AND u.active AND u.role='owner'
            FOR SHARE OF p,u""")).scalar_one_or_none()
        yield enabled is True


class Playbook:
    def __init__(self, name, action, *, health, reconcile=None, rollback=None,
                 retry_budget=2, backoff=(1.0, 2.0, 4.0), breaker_failures=3,
                 breaker_cooldown=300.0):
        if name not in APPROVED:
            raise ValueError("playbook not approved")
        if not callable(action) or not callable(health):
            raise ValueError("action and health must be callable")
        if rollback is not None and not callable(rollback):
            raise ValueError("rollback must be callable")
        if reconcile is not None and not callable(reconcile):
            raise ValueError("reconcile must be callable")
        if type(retry_budget) is not int or not 0 <= retry_budget <= 5:
            raise ValueError("retry budget must be an integer 0..5")
        if type(breaker_failures) is not int or breaker_failures < 1:
            raise ValueError("invalid breaker threshold")
        # Materialize once so a valid one-shot iterable cannot silently lose
        # every retry delay during validation. Reject invalid timing before
        # calling a recovery action or the injected sleep implementation.
        if isinstance(backoff, (str, bytes)):
            raise ValueError("invalid backoff or cooldown")
        try:
            backoff = tuple(backoff)
        except TypeError:
            raise ValueError("invalid backoff or cooldown") from None
        if (not _timing_number(breaker_cooldown) or breaker_cooldown <= 0
                or any(not _timing_number(b) or b < 0 for b in backoff)):
            raise ValueError("invalid backoff or cooldown")
        self.name, self.action, self.health = name, action, health
        self.reconcile, self.rollback = reconcile, rollback
        self.retry_budget, self.backoff = retry_budget, tuple(backoff)
        self.breaker_failures, self.breaker_cooldown = breaker_failures, float(breaker_cooldown)


def _timing_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _finite_number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def invariant_failures(ctx, now):
    """Explicit pre/post recovery invariants. A missing input is a failure, never a pass."""
    bad = []
    deps = ctx.get("dependencies")
    if not isinstance(deps, dict) or not deps:
        bad.append("dependencies_unknown")
    else:
        bad += [f"dependency_down:{k}" for k, ok in sorted(deps.items()) if ok is not True]
    if ctx.get("data_integrity_ok") is not True:
        bad.append("data_integrity_unverified")
    if not ctx.get("owner") or ctx.get("owner") != ctx.get("lease_owner"):
        bad.append("ownership_mismatch")
    exp = ctx.get("lease_expires_at")
    if not _finite_number(exp) or not _finite_number(now) or exp <= now:
        bad.append("lease_invalid")
    if "expected_checkpoint_version" in ctx and \
            ctx.get("checkpoint_version") != ctx["expected_checkpoint_version"]:
        bad.append("checkpoint_version_mismatch")
    return bad


class PlaybookRunner:
    def __init__(self, *, clock, sleep=None):
        self._books, self._disabled = {}, set()
        self._fail, self._open_until = {}, {}
        self._locks, self._guard = set(), threading.Lock()
        self._unresolved, self._unresolved_overflow = set(), set()
        self._clock, self._sleep = clock, sleep
        self.audit = []

    def register(self, book):
        if not isinstance(book, Playbook):
            raise ValueError("not a playbook")
        self._books[book.name] = book

    def set_disabled(self, name, disabled, actor):
        """Admin control; every change is audited. Unknown names are rejected."""
        if name not in self._books:
            raise KeyError("unknown playbook")
        (self._disabled.add if disabled else self._disabled.discard)(name)
        self._record(name, None, "disabled" if disabled else "enabled", actor=str(actor), attempts=0)

    def _record(self, name, target, outcome, **detail):
        self.audit.append(dict(playbook=name, target=target, outcome=outcome,
                               at=self._clock(), **detail))
        del self.audit[:-MAX_AUDIT]

    def _finish(self, name, target, outcome, **detail):
        self._record(name, target, outcome, **detail)
        return dict(outcome=outcome, **detail)

    def run(self, name, target, ctx):
        book = self._books.get(name)
        if book is None:
            raise KeyError("playbook not registered")
        if name in self._disabled:
            return self._finish(name, target, "disabled", attempts=0)
        now = self._clock()
        if self._open_until.get(name, 0) > now:
            return self._finish(name, target, "circuit_open", attempts=0)
        key = (name, target)
        with self._guard:
            unresolved = key in self._unresolved or name in self._unresolved_overflow
            if not unresolved:
                if key in self._locks:
                    return dict(outcome="busy", attempts=0)
                self._locks.add(key)
        if unresolved:
            return self._finish(name, target, "escalated", attempts=0,
                                failed=["previous_outcome_unresolved"],
                                phase="uncertainty_pre", reconciliation_required=True)
        try:
            return self._run_locked(book, target, ctx)
        finally:
            with self._guard:
                self._locks.discard(key)

    def _before_action(self, book, target, ctx, attempts, phase):
        # Backoff, failed health checks and another actor can invalidate the
        # previous permission or lease. Recheck at each side-effect boundary.
        with self._guard:
            unresolved = ((book.name, target) in self._unresolved
                          or book.name in self._unresolved_overflow)
        if unresolved:
            return self._finish(book.name, target, "escalated", attempts=attempts,
                                failed=["previous_outcome_unresolved"],
                                phase=phase, reconciliation_required=True)
        if book.name in self._disabled:
            return self._finish(book.name, target, "disabled", attempts=attempts, phase=phase)
        pre = invariant_failures(ctx, self._clock())
        if pre:
            return self._finish(book.name, target, "isolated", attempts=attempts,
                                failed=pre, phase=phase)
        return None

    def _note_failure(self, book):
        self._fail[book.name] = self._fail.get(book.name, 0) + 1
        if self._fail[book.name] >= book.breaker_failures:
            self._open_until[book.name] = self._clock() + book.breaker_cooldown

    def _uncertain(self, book, target, attempts, phase, exc):
        # An exception establishes no outcome for the injected side effect or
        # its verification. A blind retry or compensation may duplicate it.
        # Keep the quarantine even across breaker cooldown/disable toggles.
        with self._guard:
            if len(self._unresolved) < MAX_UNRESOLVED:
                self._unresolved.add((book.name, target))
            else:
                # No silent eviction of unresolved effects. On capacity
                # exhaustion fence this playbook, not unrelated playbooks.
                self._unresolved_overflow.add(book.name)
        self._note_failure(book)
        return self._finish(book.name, target, "escalated", attempts=attempts,
                            failed=[phase + "_raised", type(exc).__name__],
                            phase=phase, reconciliation_required=True)

    def _run_locked(self, book, target, ctx):
        attempts, last = 0, None
        while attempts <= book.retry_budget:
            if attempts:
                delay = book.backoff[min(attempts - 1, len(book.backoff) - 1)] if book.backoff else 0
                if self._sleep:
                    self._sleep(delay)
            blocked = self._before_action(book, target, ctx, attempts,
                                          "retry_pre" if attempts else "pre")
            if blocked is not None:
                return blocked
            attempts += 1
            try:
                book.action(target, ctx)
            except Exception as exc:
                return self._uncertain(book, target, attempts, "action", exc)
            try:
                post = self._post(book, target, ctx)
            except Exception as exc:
                return self._uncertain(book, target, attempts, "post", exc)
            if not post:
                self._fail[book.name] = 0
                return self._finish(book.name, target, "recovered", attempts=attempts)
            last = post
            if book.rollback is not None:
                blocked = self._before_action(book, target, ctx, attempts, "rollback_pre")
                if blocked is not None:
                    return blocked
                try:
                    book.rollback(target, ctx)
                except Exception as exc:
                    return self._uncertain(book, target, attempts, "rollback", exc)
        self._note_failure(book)
        outcome = "rolled_back" if book.rollback is not None else "escalated"
        if book.rollback is not None and self._fail[book.name] >= book.breaker_failures:
            outcome = "escalated"
        return self._finish(book.name, target, outcome, attempts=attempts, failed=last, phase="post")

    def _post(self, book, target, ctx):
        failed = []
        if book.health(target, ctx) is not True:
            failed.append("health_check_failed")
        if book.reconcile is not None and book.reconcile(target, ctx) is not True:
            failed.append("reconciliation_failed")
        return failed + invariant_failures(ctx, self._clock())


_NOTICE_SEVERITY = {"escalated": "critical", "isolated": "warning", "circuit_open": "warning",
                    "rolled_back": "warning", "disabled": "info", "recovered": "info"}


def to_admin_notice(entry):
    """Redacted, deterministic admin notice (category 'system') for one audit entry.

    Only the playbook name, outcome and attempt count are used: never targets,
    exception text, evidence or credentials. event_id is stable per (playbook,
    outcome, audit time) so a re-delivered entry cannot create a duplicate notice.
    Returns None for outcomes that need no admin attention ('busy').
    """
    outcome = entry.get("outcome")
    if outcome not in _NOTICE_SEVERITY:
        return None
    name = entry["playbook"]
    if name not in APPROVED:
        raise ValueError("playbook not approved")
    attempts = entry.get("attempts", 0)
    return dict(event_id="playbook:%s:%s:%d" % (name, outcome, int(entry["at"])),
                category="system", severity=_NOTICE_SEVERITY[outcome],
                execution_mode="informational",
                message="Recovery %s: %s (%d attempt%s)" % (outcome.replace("_", " "), name.replace("_", " "),
                                                         attempts, "" if attempts == 1 else "s"))

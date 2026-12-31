"""Fixed diagnostic observer recovery orchestration.

No provider read, subscription, arbitrary command, run mutation or service
restart. Only the existing stopped-by-failure (not intentionally closed)
StressObserver can receive one durable claim for its process generation.
"""
from datetime import datetime
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from .stress import StressObserver

OUTCOMES=("started","failed","fenced","start_uncertain")


class IdentityStressRestartJournal:
    """Append-only fixed schema, no caller-supplied target or SQL identifier."""
    @staticmethod
    def claim(c,generation,actor,policy_version):
        return c.execute(text("""INSERT INTO gb_identity.guardian_stress_restart(generation,actor,policy_version)
            VALUES(:g,:u,:v) ON CONFLICT DO NOTHING RETURNING generation"""),
            dict(g=generation,u=actor,v=policy_version)).scalar()==generation

    @staticmethod
    def pending(c,generation,actor,policy_version):
        return c.execute(text("""SELECT r.generation FROM gb_identity.guardian_stress_restart r
            WHERE r.generation=:g AND r.actor=:u AND r.policy_version=:v
              AND NOT EXISTS(SELECT 1 FROM gb_identity.guardian_stress_restart_result f WHERE f.generation=r.generation)"""),dict(g=generation,u=actor,v=policy_version)).scalar()==generation

    @staticmethod
    def finish(c,generation,outcome):
        if outcome not in OUTCOMES:raise ValueError("invalid observer recovery outcome")
        return c.execute(text("""INSERT INTO gb_identity.guardian_stress_restart_result(generation,outcome)
            VALUES(:g,:o) ON CONFLICT DO NOTHING RETURNING generation"""),
            dict(g=generation,o=outcome)).scalar()==generation


def _scope(authorize,c):
    actor,version=authorize(c)
    if not isinstance(actor,UUID) or not isinstance(version,datetime) or version.utcoffset() is None:
        raise Denied("forbidden")
    return actor,version


def _response(outcome,audit):
    return dict(playbook="restart_worker",target="desk_diagnostic_stress_observer",
                outcome=outcome,audit_state=audit,recovery_authority=False,
                execution_eligible=False,live_orders_enabled=False)


def recover_failed_stress_observer(identity,observer,authorize,current,*,journal=None):
    """Commit the exact claim first, then revalidate policy/session and launch.

    The authorize callback acquires the canonical identity + policy locks.
    In an uncertain outcome the process attempt stays consumed; never retry.
    A start outcome is not proof that the observer is receiving healthy data.
    """
    if not isinstance(observer,StressObserver):raise Denied("stress_observer_not_configured")
    if not callable(authorize) or not callable(current):raise ValueError("invalid observer authorization")
    journal=IdentityStressRestartJournal() if journal is None else journal
    with identity.transaction() as c:
        actor,version=_scope(authorize,c)
        if not current():raise Denied("stress_observer_not_configured")
        generation=observer.restart_generation
        # If the commit is uncertain, token never leaves this transaction and
        # the observer's local budget remains consumed without a launch.
        token=observer.claim_dead_restart(lambda g:journal.claim(c,g,actor,version))
    outcome="fenced";authorization_changed=False
    try:
        with identity.transaction() as c:
            if not journal.pending(c,generation,actor,version):
                observer.cancel_dead_restart(token)
                return _response("fenced","outcome_unavailable")
            try:still_authorized=_scope(authorize,c)==(actor,version)
            except Denied:still_authorized=False
            if not still_authorized:
                authorization_changed=True
                observer.cancel_dead_restart(token)
            elif not current():
                observer.cancel_dead_restart(token)
            else:
                outcome=observer.launch_dead_restart(token)
            if not journal.finish(c,generation,outcome):
                raise RuntimeError("observer recovery outcome unavailable")
    except Exception:
        observer.cancel_dead_restart(token)
        # May include a transaction failure after a thread start. Do not
        # infer a successful journal or retry the consumed generation.
        return _response(outcome,"outcome_unavailable")
    if authorization_changed:raise Denied("forbidden")
    return _response(outcome,"recorded")

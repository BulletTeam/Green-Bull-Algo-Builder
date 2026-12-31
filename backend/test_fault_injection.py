"""Fault-injection acceptance (GB-16-13): safe actions, bounded retries, no order
duplication, permissions and admin-visible outcomes. Fixture/offline only."""
import io
import json
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from gb_backend.execution.order_intents import reduce_execution_transition
from gb_backend.reliability import guardian, heartbeat, playbooks as pb, watchdog
from gb_backend.reliability.stress import evaluate


def ctx(**kw):
    base = dict(dependencies={"db": True}, data_integrity_ok=True, owner="u1",
                lease_owner="u1", lease_expires_at=10_000.0)
    base.update(kw)
    return base


def runner(**kw):
    return pb.PlaybookRunner(clock=lambda: 100.0, **kw)


def order(state="accepted", qty=0):
    intent = SimpleNamespace(quantity=10, side="buy", limit_price="100")
    return dict(state=state, filled_quantity=qty, filled_notional=0, intent=intent, version=1)


def ev(kind, quantity=None, price=None):
    return SimpleNamespace(kind=kind, quantity=quantity, price=price)


class FaultInjection(unittest.TestCase):
    def test_crashed_worker_restarts_are_bounded(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = watchdog.supervise([sys.executable, "-c", "import sys; sys.exit(3)"],
                                      restart_budget=2, wait_seconds=0, stop=Event())
        events = [json.loads(l) for l in out.getvalue().splitlines() if l.startswith("{")]
        self.assertEqual(code, 1)
        self.assertEqual(sum(e["event"] == "guardian_restart" for e in events), 2)

    def test_watchdog_rechecks_durable_policy_before_starting_replacement(self):
        class MissingPolicy:
            def transaction(self):
                raise RuntimeError("database unavailable")
        def blocked(begin):
            return pb.with_durable_permission(MissingPolicy(),"restart_worker",begin)
        out = io.StringIO()
        with redirect_stdout(out), patch.object(watchdog.subprocess,"Popen",wraps=watchdog.subprocess.Popen) as start:
            code = watchdog.supervise([sys.executable, "-c", "import sys; sys.exit(3)"],
                                      restart_budget=3, wait_seconds=0, stop=Event(),restart=blocked)
        self.assertEqual(code,1)
        self.assertEqual(start.call_count,1)
        self.assertIn("guardian_restart_blocked",out.getvalue())

    def test_clean_exit_is_not_restarted(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = watchdog.supervise([sys.executable, "-c", "pass"], restart_budget=3,
                                      wait_seconds=0, stop=Event())
        self.assertEqual(code, 0)
        self.assertNotIn("guardian_restart", out.getvalue())

    def test_database_outage_is_critical_without_raw_error(self):
        class Pool:
            def transaction(self):
                raise RuntimeError("password=hunter2")
        r = guardian.db_probe(Pool())
        self.assertEqual(r["state"], "critical")
        self.assertNotIn("hunter2", json.dumps(r))
        self.assertEqual(guardian.db_probe(None)["state"], "unavailable")

    def test_disk_pressure_is_critical(self):
        with patch.object(guardian.shutil, "disk_usage", return_value=(100 * 1024**3, 0, 100 * 1024**2)):
            self.assertEqual(guardian.disk_probe("/")["state"], "critical")
        with patch.object(guardian.shutil, "disk_usage", side_effect=OSError):
            self.assertEqual(guardian.disk_probe("/")["state"], "unavailable")

    def test_stale_feed_gap_is_never_execution_eligible(self):
        def bar(i):
            return dict(start_ms=1_800_000_000_000 + i * 60000, open="100", close="100",
                        high="100", low="100", source="fixture", segment="nse_cm", token="1")
        r = evaluate([bar(0), bar(1), bar(5)])
        self.assertFalse(r["coverage_verified"])
        self.assertFalse(r["execution_eligible"])

    def test_supervisor_death_heartbeat_goes_stale_then_missing(self):
        with TemporaryDirectory() as d:
            self.assertEqual(heartbeat.inspect_heartbeat(Path(d) / "none")["state"], "unavailable")
            heartbeat.write_heartbeat(Path(d), interval=15, phase="sampling")
            live = heartbeat.inspect_heartbeat(Path(d))
            self.assertEqual(live["state"], "observed")
            dead = heartbeat.inspect_heartbeat(Path(d), now=time.time() + 3600,
                                               monotonic_now=time.monotonic() + 3600)
            self.assertEqual(dead["state"], "stale")

    def test_duplicate_fill_event_cannot_duplicate_order_effect(self):
        done = reduce_execution_transition(order(), ev("fill", 10, "100"))
        self.assertEqual((done["state"], done["filled_quantity"]), ("filled", 10))
        with self.assertRaises(ValueError):
            reduce_execution_transition(done, ev("fill", 10, "100"))

    def test_unknown_order_after_timeout_needs_reconciliation(self):
        unknown = reduce_execution_transition(order(), ev("unknown"))
        self.assertEqual(unknown["state"], "unknown")
        with self.assertRaises(ValueError):          # a blind fill on an unknown order
            reduce_execution_transition(unknown, ev("fill", 10, "100"))
        with self.assertRaises(ValueError):          # overfill during reconciliation
            reduce_execution_transition(unknown, ev("reconcile_fill", 11, "100"))
        ok = reduce_execution_transition(unknown, ev("confirm_open"))
        self.assertEqual(ok["state"], "accepted")

    def test_no_playbook_can_touch_orders_or_strategies(self):
        for name in pb.APPROVED:
            for bad in ("order", "strategy_edit", "credential", "live"):
                self.assertNotIn(bad, name)
        with self.assertRaises(ValueError):
            pb.Playbook("place_order", lambda t, c: None, health=lambda *a: True)

    def test_all_approved_generic_recovery_names_are_fenced_and_reconciled(self):
        # These are injected, side-effect-free actions, not registered
        # production service ports. Exercise the same guard for every name.
        self.assertEqual(set(pb.APPROVED), {"restart_worker", "reconnect_feed",
            "retry_idempotent_job", "resume_missing_data_fetch", "invalidate_cache",
            "recover_checkpoint"})
        for name in pb.APPROVED:
            with self.subTest(playbook=name):
                calls=[]
                r=runner()
                def action(target, context):
                    calls.append(("action", target))
                    context["healthy"]=True
                def health(target, context):
                    calls.append(("health", target))
                    return context.get("healthy") is True
                def reconcile(target, context):
                    calls.append(("reconcile", target))
                    return context["checkpoint_version"]==2
                r.register(pb.Playbook(name, action, health=health, reconcile=reconcile))
                valid=dict(expected_checkpoint_version=2,checkpoint_version=2)
                invalid=(
                    ({"dependencies":{"db":False}},"dependency_down:db"),
                    ({"lease_owner":"other"},"ownership_mismatch"),
                    ({"checkpoint_version":3},"checkpoint_version_mismatch"),
                    ({"data_integrity_ok":False},"data_integrity_unverified"),
                    ({"lease_expires_at":99},"lease_invalid"),
                )
                for patch_context, reason in invalid:
                    with self.subTest(reason=reason):
                        result=r.run(name,"fixture",ctx(**{**valid,**patch_context}))
                        self.assertEqual((result["outcome"],result["attempts"]),("isolated",0))
                        self.assertIn(reason,result["failed"])
                        self.assertEqual(calls,[])
                r.set_disabled(name,True,"fixture-admin")
                self.assertEqual(r.run(name,"fixture",ctx(**valid))["outcome"],"disabled")
                self.assertEqual(calls,[])
                r.set_disabled(name,False,"fixture-admin")
                result=r.run(name,"fixture",ctx(**valid))
                self.assertEqual((result["outcome"],result["attempts"]),("recovered",1))
                self.assertEqual(calls,[("action","fixture"),("health","fixture"),("reconcile","fixture")])

    def test_all_approved_generic_recovery_names_rollback_on_failed_reconciliation(self):
        # No real cache/service/feed/checkpoint is touched; each action changes
        # only an in-memory fixture and is rolled back on reconciliation failure.
        for name in pb.APPROVED:
            with self.subTest(playbook=name):
                calls=[]
                context=ctx(value="original",expected_checkpoint_version=2,checkpoint_version=2)
                def action(target, c):
                    calls.append("action")
                    c["value"]="changed"
                def health(target, c):
                    calls.append("health")
                    return c["value"]=="changed"
                def reconcile(target, c):
                    calls.append("reconcile")
                    return False
                def rollback(target, c):
                    calls.append("rollback")
                    c["value"]="original"
                r=runner()
                r.register(pb.Playbook(name,action,health=health,reconcile=reconcile,
                                       rollback=rollback,retry_budget=0))
                result=r.run(name,"fixture",context)
                self.assertEqual((result["outcome"],result["attempts"]),("rolled_back",1))
                self.assertIn("reconciliation_failed",result["failed"])
                self.assertEqual(calls,["action","health","reconcile","rollback"])
                self.assertEqual(context["value"],"original")

    def test_token_expiry_and_broker_timeout_bounded_then_escalated(self):
        calls = []
        r = runner()
        r.register(pb.Playbook("reconnect_feed", lambda t, c: calls.append(t),
                               health=lambda *a: False, retry_budget=2))
        out = r.run("reconnect_feed", "feed1", ctx())
        self.assertEqual((out["outcome"], out["attempts"], len(calls)), ("escalated", 3, 3))

    def test_blocked_scheduler_expired_lease_is_isolated_not_forced(self):
        calls = []
        r = runner()
        r.register(pb.Playbook("retry_idempotent_job", lambda t, c: calls.append(t),
                               health=lambda *a: True))
        out = r.run("retry_idempotent_job", "job1", ctx(lease_expires_at=50.0))
        self.assertEqual(out["outcome"], "isolated")
        self.assertIn("lease_invalid", out["failed"])
        self.assertEqual(calls, [])

    def test_failed_recovery_is_visible_to_admin_audit(self):
        r = runner()
        r.register(pb.Playbook("restart_worker", lambda t, c: None, health=lambda *a: False,
                               retry_budget=0))
        r.run("restart_worker", "w1", ctx())
        last = r.audit[-1]
        self.assertEqual((last["playbook"], last["target"], last["outcome"]),
                         ("restart_worker", "w1", "escalated"))

    def test_failed_recovery_becomes_critical_redacted_admin_notice(self):
        r = runner()
        def boom(t, c):
            raise RuntimeError("token=abc123")
        r.register(pb.Playbook("reconnect_feed", boom, health=lambda *a: True, retry_budget=0))
        r.run("reconnect_feed", "feed-secret-target", ctx())
        n = pb.to_admin_notice(r.audit[-1])
        self.assertEqual((n["category"], n["severity"], n["execution_mode"]), ("system", "critical", "informational"))
        self.assertNotIn("abc123", repr(n))
        self.assertNotIn("secret", repr(n))
        self.assertLessEqual(len(n["message"]), 256)
        self.assertEqual(n, pb.to_admin_notice(r.audit[-1]))          # deterministic id: no duplicates

    def test_busy_and_unapproved_entries(self):
        self.assertIsNone(pb.to_admin_notice(dict(playbook="restart_worker", outcome="busy", at=1)))
        with self.assertRaises(ValueError):
            pb.to_admin_notice(dict(playbook="place_order", outcome="escalated", at=1))

    def test_admin_can_disable_playbook_and_change_is_audited(self):
        r = runner()
        calls = []
        r.register(pb.Playbook("invalidate_cache", lambda t, c: calls.append(t), health=lambda *a: True))
        r.set_disabled("invalidate_cache", True, "owner1")
        self.assertEqual(r.run("invalidate_cache", "c", ctx())["outcome"], "disabled")
        self.assertEqual(calls, [])
        self.assertEqual(r.audit[0]["actor"], "owner1")

    def test_duplicate_concurrent_recovery_of_same_target_rejected(self):
        inner = {}
        r = runner()

        def act(t, c):
            inner["second"] = r.run("recover_checkpoint", t, ctx())
        r.register(pb.Playbook("recover_checkpoint", act, health=lambda *a: True))
        self.assertEqual(r.run("recover_checkpoint", "run1", ctx())["outcome"], "recovered")
        self.assertEqual(inner["second"]["outcome"], "busy")



def exercise_guardian_notice_recovery(pools,directory):
    """Real migrated PostgreSQL and the actual observer delivery entry point."""
    from uuid import uuid4
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from starlette.testclient import TestClient
    from broker_vault import load_key
    from desk_identity_api import create_app
    from pg_identity import PgIdentity

    identity,workspace=pools["identity"],pools["workspace"]
    auth=PgIdentity(identity,workspace,pools["account"],load_key(directory),pools["reader"])
    origin="https://desk.example"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,
                    headers={"Origin":origin}) as browser:
        login=browser.post("/api/auth/login",json={"username":"owner","password":"ci-fixture-password-123"})
        assert login.status_code==200,login.text
        from uuid import UUID
        owner=UUID(login.json()["uid"])
        def toggle(on):
            r=browser.post("/api/admin/guardian/playbook-policy",
                           json={"playbook":"retry_idempotent_job","enabled":on})
            assert r.status_code==200,r.text
        def seed():
            incident=uuid4()
            with identity.transaction() as c:
                c.execute(text("""INSERT INTO gb_identity.guardian_health(check_id,state,evidence)
                    VALUES('load','healthy','{}') ON CONFLICT DO NOTHING"""))
                c.execute(text("""INSERT INTO gb_identity.guardian_incidents
                    (incident_id,check_id,severity,evidence,resolved_at,resolved_delivery)
                    VALUES(:i,'load','warning','{}',clock_timestamp(),true)"""),dict(i=incident))
            return incident
        def audit(incident):
            with identity.transaction() as c:
                if c.execute(text("SELECT to_regclass('gb_identity.guardian_notice_recovery')")).scalar() is None:
                    return []
                return c.execute(text("""SELECT a.phase,b.outcome FROM gb_identity.guardian_notice_recovery a
                    LEFT JOIN gb_identity.guardian_notice_recovery_result b ON b.run_id=a.run_id
                    WHERE a.incident_id=:i"""),dict(i=incident)).all()
        def notice(incident):
            with workspace.workspace(owner) as c:
                return c.execute(text("""SELECT count(*) FROM gb_private.notifications
                    WHERE event_id=:e"""),dict(e="guardian:"+str(incident)+":opened")).scalar_one()
        def simulate(when):
            from contextlib import contextmanager
            seen=[]
            # Only the isolated synthetic incident is pending at each check.
            # Fail the real workspace boundary, not a private handler stub.
            @contextmanager
            def scoped_workspace(uid):
                assert uid==owner
                seen.append("opened")
                if when=="always":raise RuntimeError("fixture transient sink unavailable")
                with workspace.workspace(uid) as conn:yield conn
                # Scope committed; the observer's identity receipt has not run.
                if when=="after_once" and len(seen)==1:
                    raise RuntimeError("fixture identity receipt interrupted")
            return seen,SimpleNamespace(workspace=scoped_workspace)
        guardian.deliver_notices(identity,workspace)

        disabled=seed()
        seen,faulty=simulate("always")
        try:guardian.deliver_notices(identity,faulty)
        except RuntimeError:pass
        else:raise AssertionError("Disabled recovery swallowed the original failure")
        assert seen==["opened"] and audit(disabled)==[] and notice(disabled)==0
        guardian.deliver_notices(identity,workspace)

        # An enabled bit without active-owner provenance cannot claim the
        # one-time retry for a failed ordinary receipt. These are isolated
        # fixture rows, never operator policy changes in production.
        for author in (None,"alice"):
            with identity.transaction() as c:
                c.execute(text("""UPDATE gb_identity.guardian_playbook_policy SET enabled=true,
                    updated_by=(SELECT uid FROM gb_identity.users WHERE username=:n)
                    WHERE playbook='retry_idempotent_job'"""),dict(n=author))
            no_permission=seed()
            seen,faulty=simulate("always")
            try:guardian.deliver_notices(identity,faulty)
            except RuntimeError as exc:assert str(exc)=="fixture transient sink unavailable"
            else:raise AssertionError("Unqualified policy granted automatic retry")
            assert seen==["opened"] and audit(no_permission)==[] and notice(no_permission)==0
            guardian.deliver_notices(identity,workspace)
        with identity.transaction() as c:
            c.execute(text("""UPDATE gb_identity.guardian_playbook_policy SET enabled=false,updated_by=NULL
                WHERE playbook='retry_idempotent_job'"""))

        toggle(True)
        enabled=seed()
        seen,faulty=simulate("after_once")
        guardian.deliver_notices(identity,faulty)
        guardian.deliver_notices(identity,workspace)
        assert seen==["opened","opened"] and audit(enabled)==[("opened","recovered")]
        assert notice(enabled)==1
        response=browser.get("/api/admin/guardian")
        assert response.status_code==200,response.text
        state=response.json()
        assert next(row for row in state["playbooks"] if row["playbook"]=="retry_idempotent_job")[
            "runtime"]=="guardian_notice_journal"
        history=[r["action"] for r in state["action_history"] if r["incident_id"]==str(enabled)]
        assert history==["notice_retry_recovered","notice_retry_started"],history

        exhausted=seed()
        seen,faulty=simulate("always")
        for _ in range(2):
            try:guardian.deliver_notices(identity,faulty)
            except RuntimeError:pass
            else:raise AssertionError("Failed retry claimed recovery")
        assert seen==["opened","opened","opened"] and audit(exhausted)==[("opened","failed")]
        assert notice(exhausted)==0
        guardian.deliver_notices(identity,workspace)

        superseded=seed()
        with identity.transaction() as c:
            version,resolved=c.execute(text("""SELECT last_seen,resolved_at
                FROM gb_identity.guardian_incidents WHERE incident_id=:i"""),dict(i=superseded)).one()
        from datetime import timedelta
        assert not guardian._retry_incident_notice(identity,workspace,owner,superseded,"opened",
                                                   version-timedelta(seconds=1),resolved)
        assert audit(superseded)==[] and notice(superseded)==0
        permission=guardian._recovery_permission
        probes=[]
        def changed(c):
            value=permission(c)
            probes.append(value)
            return value if len(probes)==1 else value+timedelta(microseconds=1)
        with patch.object(guardian,"_recovery_permission",side_effect=changed):
            assert not guardian._retry_incident_notice(identity,workspace,owner,superseded,"opened",version,resolved)
        assert audit(superseded)==[("opened","superseded")] and notice(superseded)==0
        toggle(False)
        guardian.deliver_notices(identity,workspace)

        # Two independently scoped critical receipts on the disposable DB.
        # An immutable conflicting existing event must stay pending/unmodified
        # without starving a later independent critical incident. No retry
        # opt-in means that neither collision can claim a recovery action.
        first,second=uuid4(),uuid4()
        with identity.transaction() as c:
            for incident,minutes in ((first,2),(second,1)):
                c.execute(text("""INSERT INTO gb_identity.guardian_incidents
                    (incident_id,check_id,severity,evidence,first_seen,resolved_at,
                     opened_delivery,resolved_delivery,critical_seen)
                    VALUES(:i,'load','critical','{}',
                           clock_timestamp()-make_interval(mins=>:m),clock_timestamp(),
                           true,true,true)"""),dict(i=incident,m=minutes))
        first_event="guardian:"+str(first)+":critical"
        second_event="guardian:"+str(second)+":critical"
        with workspace.workspace(owner) as c:
            c.execute(text("""INSERT INTO gb_private.notifications
                (owner_id,event_id,category,severity,execution_mode,message)
                VALUES(:u,:e,'system','critical','informational','Conflicting synthetic fixture')"""),
                dict(u=owner,e=first_event))
        for _ in range(2):
            try:guardian.deliver_notices(identity,workspace)
            except RuntimeError as exc:assert str(exc)=="notice_reconciliation_failed"
            else:raise AssertionError("Conflicting immutable notice must stay pending")
            with identity.transaction() as c:
                delivered=dict(c.execute(text("""SELECT incident_id,critical_delivery
                    FROM gb_identity.guardian_incidents WHERE incident_id IN (:a,:b)"""),
                    dict(a=first,b=second)).all())
                assert delivered=={first:False,second:True},delivered
            with workspace.workspace(owner) as c:
                messages=dict(c.execute(text("""SELECT event_id,message FROM gb_private.notifications
                    WHERE event_id IN (:a,:b)"""),dict(a=first_event,b=second_event)).all())
                assert messages=={first_event:"Conflicting synthetic fixture",
                                  second_event:"System observation: load critical"},messages
            assert audit(first)==[] and audit(second)==[]
        print("GUARDIAN NOTICE ISOLATION PG PASS: immutable conflict remains pending; later scoped critical receipt delivered exactly once; no recovery opt-in",flush=True)

        # Same pending conflict, now with one explicitly opted-in retry. The
        # initial local conflict is real PostgreSQL; the next sink failure is
        # injected at the workspace boundary. A global outage on that retry
        # must not be mistaken for another local conflict/fan-out permit.
        third=uuid4()
        with identity.transaction() as c:
            c.execute(text("""INSERT INTO gb_identity.guardian_incidents
                (incident_id,check_id,severity,evidence,resolved_at,
                 opened_delivery,resolved_delivery,critical_seen)
                VALUES(:i,'load','critical','{}',clock_timestamp(),true,true,true)"""),dict(i=third))
        from contextlib import contextmanager
        attempted=[]
        @contextmanager
        def retry_outage(uid):
            assert uid==owner
            attempted.append(uid)
            if len(attempted)==2:raise RuntimeError("private synthetic retry failure")
            with workspace.workspace(uid) as c:yield c
        toggle(True)
        retry_error=None
        try:guardian.deliver_notices(identity,SimpleNamespace(workspace=retry_outage))
        except RuntimeError as exc:retry_error=exc
        else:raise AssertionError("Retry outage must remain a failure")
        assert len(attempted)==2,attempted
        assert str(retry_error)=="notice_retry_unavailable",str(retry_error)
        assert "private synthetic" not in str(retry_error) and retry_error.__suppress_context__
        with identity.transaction() as c:
            delivered=dict(c.execute(text("""SELECT incident_id,critical_delivery
                FROM gb_identity.guardian_incidents WHERE incident_id IN (:a,:b)"""),
                dict(a=first,b=third)).all())
            assert delivered=={first:False,third:False},delivered
        assert audit(first)==[("critical","failed")] and audit(third)==[]
        toggle(False)
        print("GUARDIAN NOTICE RETRY OUTAGE PG PASS: scoped failed retry audited once, global error redacted, later receipt untouched",flush=True)

        # A full page of old immutable conflicts must not hide a later valid
        # incident indefinitely. Keep all synthetic conflict receipts intact.
        rotation_ids=[uuid4() for _ in range(17)]
        with identity.transaction() as c:
            for i,incident in enumerate(rotation_ids):
                c.execute(text("""INSERT INTO gb_identity.guardian_incidents
                    (incident_id,check_id,severity,evidence,first_seen,resolved_at,
                     opened_delivery,resolved_delivery,critical_seen)
                    VALUES(:i,'load','critical','{}',
                           clock_timestamp()-make_interval(mins=>:m),clock_timestamp(),
                           true,true,true)"""),dict(i=incident,m=120-i))
        conflict_events=["guardian:"+str(incident)+":critical" for incident in rotation_ids[:-1]]
        valid_event="guardian:"+str(rotation_ids[-1])+":critical"
        with workspace.workspace(owner) as c:
            for event in conflict_events:
                c.execute(text("""INSERT INTO gb_private.notifications
                    (owner_id,event_id,category,severity,execution_mode,message)
                    VALUES(:u,:e,'system','critical','informational','Rotation conflict fixture')"""),dict(u=owner,e=event))
        rotation_cursor={}
        def rotation_conflict():
            try:guardian.deliver_notices(identity,workspace,rotation_cursor)
            except RuntimeError as exc:assert str(exc)=="notice_reconciliation_failed",str(exc)
            else:raise AssertionError("Immutable conflicting receipts were not reported")
        rotation_conflict()
        assert rotation_cursor["after"][2]==rotation_ids[-2]
        with workspace.workspace(owner) as c:
            assert c.execute(text("SELECT count(*) FROM gb_private.notifications WHERE event_id=:e"),dict(e=valid_event)).scalar_one()==0
        with identity.transaction() as c:
            assert c.execute(text("""SELECT critical_delivery FROM gb_identity.guardian_incidents
                WHERE incident_id=:i"""),dict(i=rotation_ids[-1])).scalar_one() is False
        # A shared sink outage must stop the selected batch and preserve the
        # scan hint so recovery can retry the exact same page.
        @contextmanager
        def rotation_outage(uid):
            assert uid==owner
            raise RuntimeError("rotation sink outage")
            yield
        prior_cursor=rotation_cursor.copy()
        try:guardian.deliver_notices(identity,SimpleNamespace(workspace=rotation_outage),rotation_cursor)
        except RuntimeError as exc:assert str(exc)=="rotation sink outage"
        else:raise AssertionError("Global outage masked")
        assert rotation_cursor==prior_cursor
        rotation_conflict()
        with identity.transaction() as c:
            for incident in rotation_ids:
                assert c.execute(text("""SELECT critical_delivery FROM gb_identity.guardian_incidents
                    WHERE incident_id=:i"""),dict(i=incident)).scalar_one() is (incident==rotation_ids[-1])
        assert all(audit(incident)==[] for incident in rotation_ids)
        with workspace.workspace(owner) as c:
            for event in conflict_events:
                assert c.execute(text("SELECT message FROM gb_private.notifications WHERE event_id=:e"),dict(e=event)).scalar_one()=="Rotation conflict fixture"
            assert c.execute(text("SELECT message FROM gb_private.notifications WHERE event_id=:e"),dict(e=valid_event)).scalar_one()=="System observation: load critical"
        print("GUARDIAN INCIDENT ROTATION PG PASS: sixteen pending immutable conflicts, next exact notice and outage cursor fence",flush=True)

        for table in ("guardian_notice_recovery","guardian_notice_recovery_result"):
            try:
                with identity.transaction() as c:c.execute(text("DELETE FROM gb_identity."+table))
            except DBAPIError as exc:assert exc.orig.sqlstate=="42501"
            else:raise AssertionError("Recovery audit was mutable")
        # Recovery outcomes themselves are durable private notifications, not
        # claims that an unverified restart/reconnect/checkpoint is healthy.
        # Seed more than one bounded page in the disposable DB and exercise
        # crash after workspace commit, replay, older scan and other-owner RLS.
        from contextlib import contextmanager
        ids=[uuid4() for _ in range(20)]
        with identity.transaction() as c:
            trader=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice' AND active")).scalar_one()
            for i,event in enumerate(ids):
                c.execute(text("""INSERT INTO gb_identity.guardian_actions(event_id,actor,action,playbook,created_at)
                    VALUES(:id,:owner,'cache_busy','invalidate_cache',clock_timestamp()-interval '1 day'+make_interval(secs=>:i))"""),dict(id=event,owner=owner,i=i))
        @contextmanager
        def committed_then_failed(uid):
            assert uid==owner
            with workspace.workspace(uid) as c:yield c
            raise RuntimeError("fixture delivery interrupted after commit")
        try:guardian.deliver_recovery_notices(identity,SimpleNamespace(workspace=committed_then_failed))
        except RuntimeError:pass
        else:raise AssertionError("simulated delivery failure was swallowed")
        def delivered(uid):
            with workspace.workspace(uid) as c:
                return dict(c.execute(text("""SELECT event_id,message FROM gb_private.notifications
                    WHERE event_id LIKE 'guardian:recovery:%' AND category='system' AND execution_mode='informational' AND run_id IS NULL""")).all())
        checkpoint=delivered(owner)
        assert len(checkpoint)==1
        cursor=guardian.deliver_recovery_notices(identity,workspace)
        first=delivered(owner)
        assert len([event for event in ids if 'guardian:recovery:action:'+str(event) in first])<len(ids)
        for _ in range(8):cursor=guardian.deliver_recovery_notices(identity,workspace,cursor)
        all_notices=delivered(owner)
        assert all('guardian:recovery:action:'+str(event) in all_notices for event in ids)
        assert all_notices['guardian:recovery:action:'+str(ids[0])]=="Public cache recovery skipped: computation still active."
        assert any('not yet verified' in msg for msg in all_notices.values())
        assert any('incident notice retry recorded success' in msg for msg in all_notices.values())
        assert any('incident notice retry failed' in msg for msg in all_notices.values())
        assert not delivered(trader)
        # Restarts reset the scan cursor; receipt IDs and unread/read state stay.
        guardian.deliver_recovery_notices(identity,workspace)
        assert delivered(owner)==all_notices
        print("GUARDIAN RECOVERY NOTICES PG PASS: redacted start/claim vs outcome, bounded older scan, replay dedup, owner RLS",flush=True)
    exercise_guardian_periodic_receipts(pools)
    print("GUARDIAN NOTICE RECOVERY PG PASS: durable opt-in, owner scope, before/after version, idempotence and one audited retry",flush=True)


def exercise_guardian_periodic_receipts(pools):
    """Real PostgreSQL: immutable conflicts cannot falsely certify delivery."""
    from datetime import timedelta
    from uuid import uuid4
    from sqlalchemy import text
    identity,workspace=pools["identity"],pools["workspace"]
    with identity.transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one()
        trader=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice'")).scalar_one()
        day=c.execute(text("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date")).scalar_one()
        older,other=day-timedelta(days=7),day-timedelta(days=6)
        for d in (older,other):
            c.execute(text("""INSERT INTO gb_identity.guardian_daily_reports(report_day,evidence)
                VALUES(:d,jsonb_build_object('samples',jsonb_build_object('warning',1),'scope','observed_5_minute_buckets_not_uptime'))"""),dict(d=d))
        first,second=uuid4(),uuid4()
        for incident,check in ((first,"market_port"),(second,"builder_port")):
            c.execute(text("""INSERT INTO gb_identity.guardian_health(check_id,state,evidence)
                VALUES(:check,'critical',jsonb_build_object('interval_seconds',30)) ON CONFLICT DO NOTHING"""),dict(check=check))
            c.execute(text("""INSERT INTO gb_identity.guardian_incidents
                (incident_id,check_id,severity,evidence,first_seen,opened_delivery,critical_seen,critical_delivery)
                VALUES(:id,:check,'critical',jsonb_build_object('interval_seconds',30),clock_timestamp()-interval '20 minutes',true,true,true)"""),
                dict(id=incident,check=check))
    daily_bad="guardian:daily:"+str(older);daily_good="guardian:daily:"+str(other)
    reminder_bad="guardian:"+str(first)+":reminder:"+str(day)
    reminder_good="guardian:"+str(second)+":reminder:"+str(day)
    expected_daily="Daily reliability "+str(other)+": warning 1 observed buckets; not uptime."
    expected_reminder="Unacknowledged critical incident: builder_port"
    insert=text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
        VALUES(:u,:id,'system',:severity,'informational',:m)""")
    with workspace.workspace(owner) as c:
        for eid,severity,message in ((daily_bad,"info","Conflicting fixture daily summary"),
                                     (daily_good,"info",expected_daily),
                                     (reminder_bad,"critical","Conflicting fixture reminder")):
            c.execute(insert,dict(u=owner,id=eid,severity=severity,m=message))
    with workspace.workspace(trader) as c:
        c.execute(insert,dict(u=trader,id=reminder_good,severity="critical",m="Foreign fixture event"))
    for _ in range(2):
        guardian.deliver_periodic(identity,workspace)
        with identity.transaction() as c:
            reports=dict(c.execute(text("SELECT report_day,delivered FROM gb_identity.guardian_daily_reports WHERE report_day IN (:a,:b)"),
                dict(a=older,b=other)).all())
            reminders=dict(c.execute(text("SELECT incident_id,last_reminder_day FROM gb_identity.guardian_incidents WHERE incident_id IN (:a,:b)"),
                dict(a=first,b=second)).all())
            assert reports=={older:False,other:True},reports
            assert reminders=={first:None,second:day},reminders
        for uid,expected in ((owner,{daily_bad:"Conflicting fixture daily summary",daily_good:expected_daily,
                                     reminder_bad:"Conflicting fixture reminder",reminder_good:expected_reminder}),
                             (trader,{reminder_good:"Foreign fixture event"})):
            with workspace.workspace(uid) as c:
                notices=dict(c.execute(text("SELECT event_id,message FROM gb_private.notifications WHERE event_id IN (:a,:b,:c,:d)"),
                    dict(a=daily_bad,b=daily_good,c=reminder_bad,d=reminder_good)).all())
            assert notices==expected,notices
    # More than one entire pending page of immutable conflicts must not
    # starve a later summary. Each sweep remains fixed and bounded.
    blocked_days=[day-timedelta(days=n) for n in (13,12,11,10)]
    later=day-timedelta(days=5)
    with identity.transaction() as c:
        for d in (*blocked_days,later):
            c.execute(text("""INSERT INTO gb_identity.guardian_daily_reports(report_day,evidence)
                VALUES(:d,jsonb_build_object('samples',jsonb_build_object('warning',1),'scope','observed_5_minute_buckets_not_uptime'))"""),dict(d=d))
    with workspace.workspace(owner) as c:
        for d in blocked_days:
            c.execute(insert,dict(u=owner,id="guardian:daily:"+str(d),severity="info",m="Conflicting fixture summary"))
    cursor=guardian.deliver_periodic(identity,workspace,{})
    assert cursor["reports"]==blocked_days[-1],cursor
    with identity.transaction() as c:
        assert not c.execute(text("SELECT delivered FROM gb_identity.guardian_daily_reports WHERE report_day=:d"),dict(d=later)).scalar_one()
    guardian.deliver_periodic(identity,workspace,cursor)
    with identity.transaction() as c:
        assert c.execute(text("SELECT delivered FROM gb_identity.guardian_daily_reports WHERE report_day=:d"),dict(d=later)).scalar_one()
        assert c.execute(text("SELECT count(*) FROM gb_identity.guardian_daily_reports WHERE report_day<:d AND NOT delivered"),dict(d=other)).scalar_one()==5
    # Avoid leaving artificial open critical incidents in the later
    # runtime integration fixtures; the notices themselves stay immutable.
    with identity.transaction() as c:
        c.execute(text("""UPDATE gb_identity.guardian_incidents
            SET resolved_at=clock_timestamp(),resolved_delivery=true WHERE incident_id IN (:a,:b)"""),dict(a=first,b=second))
    print("GUARDIAN PERIODIC NOTICE RECEIPTS PG PASS: immutable conflicting summary/reminder remain pending, exact replay verified, bounded rotation and later receipt delivered, owner RLS",flush=True)

if __name__ == "__main__":
    unittest.main()

"""Real disposable-PG owner diagnostic observer recovery; no provider I/O."""
from unittest.mock import patch
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient

from gb_backend.database.pg_identity import PgIdentity
from gb_backend.reliability.stress import StressObserver
from gb_backend.reliability.stress_observer_recovery import IdentityStressRestartJournal
from gb_backend.reliability.guardian import deliver_recovery_notices
from gb_backend.web.desk_identity_api import create_app

ORIGIN="https://desk.example"
ROUTE="/api/admin/guardian/restart-stress-observer"
PW="ci-fixture-password-123"


def dead_observer(auth):
    # Only the fixture simulates an unexpected thread exit. Actual recovery
    # uses the original configured alert-only loop; the registry is empty.
    observer=StressObserver(auth,warning="0.8",critical="1.8",interval=2)
    with patch.object(observer,"_loop",return_value=None):observer.start();observer.thread.join()
    assert not observer.thread.is_alive() and not observer.stop.is_set()
    auth.stress_observer=observer
    return observer


def exercise_stress_observer_recovery(pools,directory):
    identity=pools["identity"];workspace=pools["workspace"]
    # A second actual identity connection permits a policy revocation after
    # the claim commit and before launch, even in CI pool_size=1.
    import os
    from pg_runtime import RuntimePool
    from pg_provision import credentials
    from credential_vault import LocalVault
    port=int(os.environ.get("GB_PG_PORT","5433"))
    separate=RuntimePool("identity",credentials(LocalVault(directory),port)["identity"],port=port,pool_size=1)

    auth=PgIdentity(identity,workspace,market_reader=pools["reader"])
    app=create_app(None,ORIGIN,auth=auth)
    def client():return TestClient(app,base_url=ORIGIN,headers={"Origin":ORIGIN})
    with identity.transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one()
        trader=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice' AND active")).scalar_one()
        original=dict(c.execute(text("""SELECT enabled,updated_by,updated_at FROM gb_identity.guardian_playbook_policy
            WHERE playbook='restart_worker'""")).mappings().one())
    def toggle(value,pool=identity):
        with pool.transaction() as c:
            c.execute(text("""UPDATE gb_identity.guardian_playbook_policy
                SET enabled=:v,updated_by=:u,updated_at=clock_timestamp() WHERE playbook='restart_worker'"""),
                dict(v=value,u=owner))
    def audited(generation,pool=identity):
        with pool.transaction() as c:
            return c.execute(text("""SELECT r.actor,f.outcome FROM gb_identity.guardian_stress_restart r
                LEFT JOIN gb_identity.guardian_stress_restart_result f USING(generation)
                WHERE r.generation=:g"""),dict(g=generation)).one_or_none()
    observers=[]
    # Explicit empty registry and forbid any provider/account read from the
    # real recovered loop; a failure must never invent a subscription.
    assert not auth.chart_sessions.sessions
    with patch.object(auth,"_chart_account",side_effect=AssertionError("no provider/account read")) as account_read:
        try:
            toggle(False)
            observer=dead_observer(auth);observers.append(observer)
            with client() as c:
                assert c.post(ROUTE,json={}).status_code==401
                assert c.post("/api/auth/login",json=dict(username="owner",password=PW)).status_code==200
                assert c.post(ROUTE,json={}).status_code==403
                assert audited(observer.restart_generation) is None
                assert not observer.thread.is_alive()
                toggle(True)
                # Flag alone is not authorization: a stale or foreign
                # policy update cannot authorize this owner's recovery.
                with identity.transaction() as db:
                    db.execute(text("UPDATE gb_identity.guardian_playbook_policy SET updated_by=:u WHERE playbook='restart_worker'"),dict(u=trader))
                assert c.post(ROUTE,json={}).status_code==403
                assert audited(observer.restart_generation) is None
                assert not observer.thread.is_alive()
                toggle(True)
                assert c.post(ROUTE,json={"worker":"arbitrary"}).status_code==400
                assert c.post(ROUTE,json={},headers={"Origin":"https://other.example"}).status_code==403
                assert c.post(ROUTE,json={},headers={"X-GB-Principal":str(trader)}).status_code==409
                assert audited(observer.restart_generation) is None
                result=c.post(ROUTE,json={})
                assert result.status_code==200,result.text
                assert result.json()==dict(playbook="restart_worker",target="desk_diagnostic_stress_observer",
                    outcome="started",audit_state="recorded",recovery_authority=False,execution_eligible=False,live_orders_enabled=False)
                assert observer.thread.is_alive() and audited(observer.restart_generation)==(owner,"started")
                assert c.post(ROUTE,json={}).status_code==400
                state=c.get("/api/admin/guardian").json()
                assert state["domain_workers"]["stress_observer"]["restart_attempted"] is True
                assert not state["domain_workers"]["stress_observer"]["restart_available"]
                actions=[row["action"] for row in state["action_history"]]
                assert "stress_restart_claimed" in actions and "stress_restart_started" in actions
                assert {row["actor"] for row in state["action_history"] if row["action"].startswith("stress_restart_")}=={"owner"}
                assert str(observer.restart_generation) not in str(state)
                observer.close()

                second=dead_observer(auth);observers.append(second)
                original_pending=IdentityStressRestartJournal.pending
                def revoke_after_commit(conn,generation,actor,version):
                    assert audited(generation,separate)==(owner,None)
                    pending=original_pending(conn,generation,actor,version)
                    toggle(False,separate);return pending
                with patch.object(IdentityStressRestartJournal,"pending",side_effect=revoke_after_commit):
                    assert c.post(ROUTE,json={}).status_code==403
                assert audited(second.restart_generation)==(owner,"fenced")
                assert not second.thread.is_alive() and second.recovery_status()["restart_attempted"]
                toggle(True)
                second.close()
                third=dead_observer(auth);observers.append(third)
                third.close()
                assert c.post(ROUTE,json={}).status_code==400
                assert audited(third.restart_generation) is None
                fourth=dead_observer(auth);observers.append(fourth)
                # Result-write failure after real start: report that launch
                # was observed but durable outcome is uncertain; never retry.
                with patch.object(IdentityStressRestartJournal,"finish",return_value=False):
                    uncertain=c.post(ROUTE,json={})
                assert uncertain.status_code==200,uncertain.text
                assert uncertain.json()["outcome"]=="started" and uncertain.json()["audit_state"]=="outcome_unavailable"
                assert fourth.thread.is_alive() and audited(fourth.restart_generation)==(owner,None)
                assert c.post(ROUTE,json={}).status_code==400
                fourth.close()
            with client() as c:
                assert c.post("/api/auth/login",json=dict(username="alice",password=PW)).status_code==200
                assert c.post(ROUTE,json={}).status_code==403
            for table in ("guardian_stress_restart","guardian_stress_restart_result"):
                try:
                    with identity.transaction() as c:c.execute(text("DELETE FROM gb_identity."+table))
                except DBAPIError as exc:assert exc.orig.sqlstate=="42501"
                else:raise AssertionError("stress restart journal was mutable")
            def notices(uid):
                with workspace.workspace(uid) as c:
                    return dict(c.execute(text("""SELECT event_id,message FROM gb_private.notifications
                        WHERE event_id LIKE 'guardian:recovery:stress_%' AND category='system' AND execution_mode='informational'""")).all())
            for _ in range(3):deliver_recovery_notices(identity,workspace)
            messages=notices(owner)
            assert any("thread restart started; health not yet verified" in x for x in messages.values())
            assert any("restart fenced" in x for x in messages.values())
            assert "guardian:recovery:stress_claim:"+str(fourth.restart_generation) in messages
            assert "guardian:recovery:stress_result:"+str(fourth.restart_generation) not in messages
            assert not notices(trader)
            deliver_recovery_notices(identity,workspace)
            assert notices(owner)==messages
            account_read.assert_not_called()
        finally:
            for observer in observers:observer.close()
            with identity.transaction() as c:
                c.execute(text("""UPDATE gb_identity.guardian_playbook_policy SET enabled=:enabled,updated_by=:updated_by,updated_at=:updated_at
                    WHERE playbook='restart_worker'"""),original)
            auth.chart_sessions.close();separate.dispose()
    print("GUARDIAN STRESS OBSERVER RESTART PG PASS: actual fixed diagnostic thread, default closed owner policy, one durable claim/outcome, late revoke and stop fenced, uncertain result no retry, append-only and redacted notices, no provider or trading",flush=True)


def exercise_stress_observer_recovery_browser(pools,directory,root):
    """Normal owner Settings action: disabled policy, explicit restart, no live."""
    import socket,subprocess,threading,time,uvicorn
    from playwright.sync_api import sync_playwright,expect
    from broker_vault import load_key
    from pg_workspace_browser import _open_quant_page
    identity=pools["identity"]
    auth=PgIdentity(identity,pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    observer=dead_observer(auth)
    with identity.transaction() as c:
        original=dict(c.execute(text("""SELECT enabled,updated_by,updated_at FROM gb_identity.guardian_playbook_policy
            WHERE playbook='restart_worker'""")).mappings().one())
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one()
    def toggle(value):
        with identity.transaction() as c:
            c.execute(text("""UPDATE gb_identity.guardian_playbook_policy SET enabled=:v,updated_by=:u,updated_at=clock_timestamp()
                WHERE playbook='restart_worker'"""),dict(v=value,u=owner))
    cert=root/"stress-restart-cert.pem";key=root/"stress-restart-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1","-addext",
        "subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];origin=f"https://127.0.0.1:{port}"
    server=uvicorn.Server(uvicorn.Config(create_app(None,origin,auth=auth,quant_test_build=True),host="127.0.0.1",port=port,
        ssl_certfile=str(cert),ssl_keyfile=str(key),log_level="error",access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        toggle(False)
        with patch.object(auth,"_chart_account",side_effect=AssertionError("no account/provider read")) as no_provider,sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                for user in ("owner","alice"):
                    with browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True) as ctx:
                        p=ctx.new_page();errors=[];requests=[]
                        p.on("pageerror",lambda exc:errors.append(str(exc)));p.on("request",lambda req:requests.append(req.url))
                        p.goto(origin+"/quant-lab")
                        form=p.locator("#login");form.get_by_label("Username").fill(user);form.get_by_label("Password").fill(PW)
                        form.get_by_role("button",name="Sign in",exact=True).click()
                        expect(p.locator("#dinfo")).to_contain_text(user,timeout=15000)
                        _open_quant_page(p,"Settings")
                        admin=p.locator("#quantAdmin")
                        if user=="owner":
                            expect(admin).to_be_visible()
                            with p.expect_response(lambda r:r.url.endswith("/api/admin/guardian")):
                                admin.locator(":scope > summary").click()
                            checks=p.locator("#quantAdminChecks")
                            expect(checks).to_contain_text("Desk diagnostic stress observer · thread unavailable")
                            expect(checks).to_contain_text("Restart policy disabled. No recovery authority.")
                            action=checks.get_by_role("button",name="Restart failed diagnostic stress observer")
                            expect(action).to_have_count(0)
                            assert not observer.thread.is_alive()
                            assert not [u for u in requests if u.endswith(ROUTE)]
                            toggle(True)
                            with p.expect_response(lambda r:r.url.endswith("/api/admin/guardian")):
                                p.locator("#quantAdminRefresh").click()
                            expect(action).to_be_enabled()
                            with p.expect_response(lambda r:r.url.endswith(ROUTE)) as pending:
                                action.click()
                            assert pending.value.ok and pending.value.json()["audit_state"]=="recorded",pending.value.text()
                            assert pending.value.request.header_value("x-gb-principal")==str(owner)
                            expect(checks).to_contain_text("Thread restart started; health not verified.")
                            expect(action).to_be_disabled()
                            assert observer.thread.is_alive()
                            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        else:
                            expect(admin).to_be_hidden()
                            assert not [u for u in requests if u.endswith(ROUTE)]
                        assert not errors,errors
                        assert not [u for u in requests if u.endswith(("/trading/start","/trading/live-start","/trading/paper/stop","/trading/reconcile"))]
            finally:browser.close()
            no_provider.assert_not_called()
    finally:
        server.should_exit=True;thread.join(10);sock.close();observer.close();auth.chart_sessions.close()
        with identity.transaction() as c:
            c.execute(text("""UPDATE gb_identity.guardian_playbook_policy SET enabled=:enabled,updated_by=:updated_by,updated_at=:updated_at
                WHERE playbook='restart_worker'"""),original)
    print("GUARDIAN STRESS OBSERVER RESTART MOBILE BROWSER PASS: disabled policy no button, owner explicit actual diagnostic restart/health-not-verified, nonowner hidden, no provider or execution",flush=True)


def exercise_stress_observer_upgrade(engine, predecessor):
    """Actual rollback-only prior schema -> reviewed head; no invented recovery."""
    from uuid import uuid4
    from alembic.migration import MigrationContext
    from pg_migrate import migrate, HEADS
    actor,event=uuid4(),uuid4()
    with engine.connect() as c:
        tx=c.begin()
        try:
            assert MigrationContext.configure(c).get_current_revision()==predecessor
            assert c.execute(text("SELECT to_regclass('gb_identity.guardian_stress_restart')")).scalar() is None
            c.execute(text("""INSERT INTO gb_identity.users
                (uid,username,password_hash,password_salt,password_iterations,role)
                VALUES(:u,'ci_stress_restart_upgrade',:z,:z,600000,'owner')"""),dict(u=actor,z=bytes(32)))
            c.execute(text("""UPDATE gb_identity.guardian_playbook_policy SET enabled=true,updated_by=:u,
                updated_at=clock_timestamp() WHERE playbook='restart_worker'"""),dict(u=actor))
            c.execute(text("""INSERT INTO gb_identity.guardian_actions(event_id,actor,action,playbook)
                VALUES(:e,:u,'enable','restart_worker')"""),dict(e=event,u=actor))
            policy_sql=text("SELECT * FROM gb_identity.guardian_playbook_policy ORDER BY playbook")
            history_sql=text("SELECT * FROM gb_identity.guardian_actions WHERE event_id=:e")
            policy_before=c.execute(policy_sql).all(); history_before=c.execute(history_sql,dict(e=event)).one()
            assert migrate(c,"core")==HEADS['core']
            assert c.execute(policy_sql).all()==policy_before
            assert c.execute(history_sql,dict(e=event)).one()==history_before
            c.execute(text("SET LOCAL ROLE gb_identity_runtime"))
            assert c.execute(text("SELECT count(*) FROM gb_identity.guardian_stress_restart")).scalar_one()==0
            assert c.execute(text("SELECT count(*) FROM gb_identity.guardian_stress_restart_result")).scalar_one()==0
            c.execute(text("RESET ROLE"))
        finally:
            tx.rollback()
    print("GUARDIAN STRESS JOURNAL PG UPGRADE PASS: preexisting policy/action exact; no invented recovery receipt",flush=True)

"""Real PostgreSQL and HTTPS TestClient, no real broker access."""
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient
from desk_identity_api import create_app
from pg_identity import PgIdentity
from broker_vault import init_key,load_key,decrypt_token

def exercise_setup_receipt(auth,reader,post,alice,bob,client):
    """Check the private saved revision through HTTP against synthetic spot input."""
    from datetime import date
    from unittest.mock import patch
    from gb_backend.ai.research_evidence import canonical

    day=date(2025,10,1)
    minute0=(day-date(1970,1,1)).days*1440
    rows=[dict(minute=minute0+m,open="101",high="102",low="100",close="101",
               volume="9007199254740993") for m in range(555,930)]
    library="/api/workspace/strategies"
    path="/api/workspace/scans/strategy-setup"
    saved=post(alice,library+"/save",{"name":"Setup receipt fixture","instrument":"N50",
        "settings":{"general":{"tf":5,"fresh":False,"win_from":"09:20","win_to":"09:30"},"ind":{},
                    "cases":[{"name":"Observed volume","entry":[
                        {"l":"volume","op":"above","r":"number","num":1}]}]}})
    body={k:saved[k] for k in ("strategy_id","snapshot_hash")}
    body.update(start=day.isoformat(),end=day.isoformat())
    with patch.object(auth,"market_reader",reader),patch(
            "gb_backend.database.pg_index_minutes.setup_scan_minutes",return_value=rows) as minutes:
        with client() as anonymous:
            post(anonymous,path,body,401)
        post(bob,path,body,404)
        post(alice,path,{**body,"snapshot_hash":"0"*64},404)
        minutes.assert_not_called()
        result=post(alice,path,body)
        minutes.assert_called_once_with(reader,"N50",day,day)
        assert all(result[k]==v for k,v in body.items())
        assert not result["execution_eligible"] and not result["live"] and not result["contract_mapping_verified"]
        assert canonical({k:v for k,v in result.items() if k!="evidence_sha256"})[1]==result["evidence_sha256"]
        evidence,=result["days"]
        assert evidence["nominal_grid_complete"] and evidence["minute_count"]==375
        assert evidence["observation_sha256"]==canonical(rows)[1]
        case,=evidence["cases"]
        assert (case["state"],case["matches"],case["unknown_bars"],case["samples"])==("unknown",0,3,[]),case
        post(alice,library+"/archive",{"strategy_id":saved["strategy_id"],"visibility_revision":1})
        post(alice,path,body,404)
        minutes.assert_called_once()
    print("PRIVATE SETUP RECEIPT PASS: exact revision and input digest, owner scope, unknown volume, no execution",flush=True)

def exercise_paired_setup_receipt(auth,reader,ingest,post,alice,bob,client):
    """Actual two-index PG minute reads + owner revision HTTP; no provider calls."""
    from datetime import date
    from unittest.mock import patch
    from gb_backend.ai.research_evidence import canonical
    from gb_backend.strategy.setup_scan import engine_module
    day=date(2023,10,4); base=(day-date(1970,1,1)).days*1440
    args=[]
    for instrument in ("N50","BN"):
        for minute in range(555,930):
            if instrument=="BN" and minute==562:continue
            px=101 if instrument=="N50" else 90 if minute<560 else 95 if minute<565 else 110
            args.append(dict(inst=instrument,m=base+minute,o=px,h=px+1,l=px-1,c=px,v=2))
    with ingest.transaction() as c:
        c.execute(text("""INSERT INTO gb_market.index_minute_bars
          (instrument,source,minute,open,high,low,close,volume)
          VALUES(:inst,'legacy_gb_spot',:m,:o,:h,:l,:c,:v)"""),args)
    engine=engine_module();settings=engine.default_settings()
    settings["general"].update(tf=5,fresh=False,secondary_index="BN",win_from="09:20",win_to="09:30")
    settings["cases"][0]["entry"]=[engine.slot("close","above","ref_close")]
    library="/api/workspace/strategies";path="/api/workspace/scans/strategy-setup"
    saved=post(alice,library+"/save",dict(name="Paired index fixture",instrument="N50",settings=settings))
    assert saved["research_only"] and saved["secondary_index"]=="BN"
    body={k:saved[k] for k in ("strategy_id","snapshot_hash")}
    assert saved in alice.get(library).json()["items"]
    request=dict(body,start=day.isoformat(),end=day.isoformat())
    with patch.object(auth,"market_reader",reader):
        with client() as anonymous:
            post(anonymous,path,request,401)
        post(bob,path,request,404)
        post(alice,path,{**request,"snapshot_hash":"0"*64},404)
        result=post(alice,path,request)
        assert result["scope"]=="paired_index_entry_condition_research"
        assert result["secondary_source"]["instrument"]=="BN"
        assert not result["execution_eligible"] and not result["live"]
        assert canonical({k:v for k,v in result.items() if k!="evidence_sha256"})[1]==result["evidence_sha256"]
        witness,=result["days"]; case,=witness["cases"]
        assert (case["matches"],case["unknown_bars"],case["window_bars"])==(1,1,3),case
        sample,=case["samples"]
        assert sample["closed_at"]=="2023-10-04T09:20:00+05:30"
        assert sample["secondary_bar"]["ref_close"]=="90.0"
        assert witness["secondary_evidence"]["missing_minutes"]==1
        assert post(alice,path,request)==result
        coverage=post(alice,"/api/workspace/backtest/coverage",body)
        assert (coverage["state"],coverage["reason"])==("unavailable","secondary_index_research_only")
        assert not any(x["strategy_id"]==saved["strategy_id"] for x in alice.get("/api/workspace/trading/templates").json()["items"])
        # Owner-scoped selection is blocked before a route or checkpoint exists.
        from gb_backend.strategy.pg_paper_start import selected_template
        from desk_auth import Denied
        from uuid import UUID
        owner=UUID(alice.get("/api/auth/me").json()["uid"])
        with auth.workspaces.workspace(owner) as c:
            try:selected_template(c,owner,body["strategy_id"],body["strategy_id"],body["snapshot_hash"])
            except Denied as e:assert str(e)=="secondary_index_research_only",str(e)
            else:raise AssertionError("research-only saved revision executable")
        post(alice,library+"/archive",dict(strategy_id=saved["strategy_id"],visibility_revision=saved["visibility_revision"]))
        post(alice,path,request,404)
    print("PAIRED INDEX PG PASS: exact primary + secondary, missing bucket unknown, immutable owner receipt, Backtest/Paper/Live denied",flush=True)


def exercise_paired_workspace(pools,directory):
    """Run after other market fixtures; the append-only archive rows persist."""
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory))
    origin="https://desk.example"
    app=create_app(None,origin,auth=auth)
    def client():return TestClient(app,base_url=origin,headers={"Origin":origin})
    def post(c,path,data,status=200):
        r=c.post(path,json=data);assert r.status_code==status,(path,r.status_code,r.text)
        return r.json()
    with client() as a,client() as b:
        for c,name in ((a,"alice"),(b,"bob")):
            assert c.post("/api/auth/login",json={"username":name,"password":"ci-fixture-password-123"}).status_code==200
        exercise_paired_setup_receipt(auth,pools["reader"],pools["ingest"],post,a,b,client)


def exercise_broker_self_enrollment(pools,key):
    """Workspace's real DB roles and broker proof adapter stub only."""
    from uuid import UUID
    from unittest.mock import patch
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],key,market_reader=pools["reader"])
    origin="https://desk.example"
    route="/api/workspace/brokers/enroll"
    brokers="/api/workspace/brokers"
    test_app=create_app(None,origin,auth=auth,quant_test_build=True)
    plain_app=create_app(None,origin,auth=auth)
    body={"provider":"upstox","subject":"SELFPROOFFIXTURE","access_token":"test-fixture-not-real",
          "totp_secret":"","mobile":"","mpin":""}
    def client(app=test_app):
        return TestClient(app,base_url=origin,headers={"Origin":origin})
    def login(c,name):
        r=c.post("/api/auth/login",json={"username":name,"password":"ci-fixture-password-123"})
        assert r.status_code==200,r.status_code
        return r.json()["uid"]
    proof_path="gb_backend.workspace.accounts._prove_broker_owner"
    with client() as a,client() as b,client() as anon,client(plain_app) as off:
        alice,bob=login(a,"alice"),login(b,"bob")
        assert anon.post(route,json=body,headers={"X-GB-Principal":alice}).status_code==401
        off_uid=login(off,"alice")
        assert off.post(route,json=body,headers={"X-GB-Principal":off_uid}).status_code==404
        before=b.get(brokers).json()["items"]
        assert a.post(route,json=body).status_code==409
        assert a.post(route,json={**body,"owner_id":bob},headers={"X-GB-Principal":alice}).status_code==400
        assert a.post(route,json=body,headers={"X-GB-Principal":bob}).status_code==409
        with patch(proof_path,return_value=True) as proof:
            r=a.post(route,json=body,headers={"X-GB-Principal":alice})
            assert r.status_code==201,r.status_code
            proof.assert_called_once_with("upstox","SELFPROOFFIXTURE",body)
            linked=r.json()
            assert linked["account_verified"] and linked["configured"]
            assert not linked["live_orders_enabled"] and not linked["execution_eligible"]
            assert body["access_token"] not in r.text
            duplicate=b.post(route,json=body,headers={"X-GB-Principal":bob})
            assert duplicate.status_code==400 and duplicate.json()=={"error":"broker_enrollment_unavailable"}
            repeat=a.post(route,json=body,headers={"X-GB-Principal":alice})
            assert repeat.status_code==429
        own=a.get(brokers).json()
        assert own["self_enrollment_available"] is True
        assert sum(x["id"]==linked["id"] and x["configured"] for x in own["items"])==1
        assert b.get(brokers).json()["items"]==before
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            account=UUID(linked["id"])
            secret=c.execute(text("SELECT envelope FROM gb_private.broker_credentials WHERE account_id=:i"),{"i":account}).scalar_one()
            assert body["access_token"].encode() not in secret
            assert decrypt_token(key,u,account,"upstox",secret)==body["access_token"]
            try:
                with c.begin_nested():
                    c.execute(text("SELECT gb_private.register_verified_broker(:u,:i,'upstox','FORBIDDEN',:secret)"),
                          {"u":u,"i":account,"secret":secret})
                raise AssertionError("Workspace must not get the account writer")
            except DBAPIError as denied:assert denied.orig.sqlstate=="42501"
    print("BROKER SELF ENROLLMENT PASS: explicit provider proof, one atomic binding, encrypted credentials and cross-account denial",flush=True)


def exercise_workspace(pools,directory,quota_admin,quota_race_pool):
    init_key(directory)
    key=load_key(directory)
    try:init_key(directory);raise AssertionError("key overwritten")
    except FileExistsError:pass
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],key)
    origin="https://desk.example"
    app=create_app(None,origin,auth=auth)
    def client():return TestClient(app,base_url=origin,headers={"Origin":origin})
    with client() as a,client() as b,client() as o:
        for c,name in ((a,"alice"),(b,"bob"),(o,"owner")):
            r=c.post("/api/auth/login",json={"username":name,"password":"ci-fixture-password-123"})
            assert r.status_code==200,r.text
        def post(c,path,data,status=200):
            r=c.post(path,json=data);assert r.status_code==status,(path,r.status_code,r.text)
            return r.json()

        # Real authenticated metadata-only grants and explicit category data publication.
        from uuid import UUID
        shares="/api/workspace/profile-sharing"
        assert a.get(shares).json()=={"enabled":False,"reader_state":"ready","categories":["profile","portfolio","watchlist","strategies","runs"],"items":[],"next":None}
        with client() as anonymous:assert anonymous.get(shares).status_code==401
        post(a,shares+"/search",{"prefix":"bob"},403)
        post(a,shares+"/toggle",{"enabled":"yes"},400)
        post(a,shares+"/toggle",{"enabled":True})
        matches=post(a,shares+"/search",{"prefix":"bob"})["items"]
        assert len(matches)==1 and matches[0]["username"]=="bob"
        bob_id=matches[0]["recipient_id"]
        alice_id=a.get("/api/auth/me").json()["uid"]
        post(a,shares+"/grant",{"recipient_id":bob_id,"categories":["credentials"]},400)
        post(a,shares+"/grant",{"recipient_id":alice_id,"categories":["profile"]},403)
        post(a,shares+"/grant",{"recipient_id":bob_id,"categories":["profile"],"owner_id":alice_id},400)
        body={"recipient_id":bob_id,"categories":["profile","portfolio"]}
        grants=post(a,shares+"/grant",body)["grant_ids"]
        assert len(set(grants))==2 and post(a,shares+"/grant",body)["grant_ids"]==grants
        listed=a.get(shares).json()
        assert listed["enabled"] and listed["reader_state"]=="ready"
        assert {x["category"] for x in listed["items"]}=={"profile","portfolio"}
        assert all(x["username"]=="bob" for x in listed["items"])
        assert b.get(shares).json()["items"]==[]
        assert o.get(shares).json()["items"]==[]
        post(b,shares+"/revoke",{"grant_id":grants[0]},404)
        post(o,shares+"/revoke",{"grant_id":grants[0]},404)
        with pools["workspace"].workspace(UUID(bob_id)) as w:
            assert w.execute(text("SELECT gb_private.profile_share_allowed(:owner,'profile')"),{"owner":UUID(alice_id)}).scalar_one() is False
            assert w.execute(text("SELECT gb_private.profile_share_allowed(:owner,'runs')"),{"owner":UUID(alice_id)}).scalar_one() is False
        read={"grant_id":grants[0],"offset":0}
        publish={"grant_id":grants[0],"consent_version":1}
        post(b,shares+"/read",read,404)
        assert post(b,shares+"/incoming",{"after":None})["items"]==[]
        assert all(not x["data_published"] for x in a.get(shares).json()["items"])
        post(b,shares+"/publish",publish,404)
        post(o,shares+"/publish",publish,404)
        post(a,shares+"/publish",dict(publish,consent_version=True),400)
        post(a,shares+"/publish",dict(publish,consent_version=2),400)
        assert post(a,shares+"/publish",publish)["published"] is True
        with pools["workspace"].workspace(UUID(bob_id)) as w:
            assert w.execute(text("SELECT gb_private.profile_share_allowed(:owner,'profile')"),{"owner":UUID(alice_id)}).scalar_one() is True
        incoming=post(b,shares+"/incoming",{"after":None})
        assert incoming["items"]==[{"grant_id":grants[0],"username":"alice","category":"profile"}]
        assert post(b,shares+"/read",read)=={"username":"alice","category":"profile","items":[{"username":"alice"}],"next":None}
        post(o,shares+"/read",read,404)
        post(a,shares+"/read",read,404)
        post(b,shares+"/read",dict(read,offset=True),400)
        post(b,shares+"/read",dict(read,owner_id=alice_id),400)
        holding=post(a,"/api/workspace/holdings/save",{"symbol":"SHARETEST","exchange":"NSE","quantity":"3","average_price":"1"})
        holding_read={"grant_id":grants[1],"offset":0}
        post(b,shares+"/read",holding_read,404)
        post(a,shares+"/publish",{"grant_id":grants[1],"consent_version":1})
        assert post(b,shares+"/read",holding_read)["items"]==[
            {"symbol":"SHARETEST","exchange":"NSE","quantity":"3.000000","average_price":"1.000000"}]
        assert b.get("/api/workspace/holdings").json()["items"]==[]
        post(a,"/api/workspace/holdings/delete",{"id":holding["id"],"revision":1})
        more_grants=post(a,shares+"/grant",{"recipient_id":bob_id,"categories":["watchlist","strategies","runs"]})["grant_ids"]
        allowed_fields={
            "watchlist":{"symbol","exchange"}, "strategies":{"name","instrument","created_at"},
            "runs":{"instrument","mode","status","updated_at"},
        }
        for grant,kind in zip(more_grants,allowed_fields):
            post(a,shares+"/publish",{"grant_id":grant,"consent_version":1})
            view=post(b,shares+"/read",{"grant_id":grant,"offset":0})
            assert view["category"]==kind and all(set(row)==allowed_fields[kind] for row in view["items"])
            post(a,shares+"/revoke",{"grant_id":grant})
        post(o,"/api/admin/deactivate",{"username":"alice"})
        post(b,shares+"/read",read,404)
        assert post(b,shares+"/incoming",{"after":None})["items"]==[]
        post(o,"/api/admin/reactivate",{"username":"alice"})
        post(a,"/api/auth/login",{"username":"alice","password":"ci-fixture-password-123"})

        post(a,shares+"/revoke",{"grant_id":grants[0]})
        post(b,shares+"/read",read,404)
        assert len(a.get(shares).json()["items"])==1
        post(a,shares+"/toggle",{"enabled":False})
        assert a.get(shares).json()["items"]==[]
        post(b,shares+"/read",holding_read,404)
        assert post(b,shares+"/incoming",{"after":None})["items"]==[]
        with pools["workspace"].workspace(UUID(bob_id)) as w:
            assert w.execute(text("SELECT gb_private.profile_share_allowed(:owner,'portfolio')"),{"owner":UUID(alice_id)}).scalar_one() is False
        assert "Profile sharing permissions" in a.get("/").text
        # Real PostgreSQL incident lifecycle and private, idempotent delivery.
        # Health samples below are explicit fault-injection fixtures, not host measurements.
        from gb_backend.reliability.guardian import CHECKS,record_cycle,deliver_notices
        guardian="/api/admin/guardian"
        assert a.get(guardian).status_code==403
        with client() as anonymous:assert anonymous.get(guardian).status_code==401
        bundle="/api/workspace/charts/stress-bundle"
        post(a,bundle,{},403)
        with client() as anonymous:post(anonymous,bundle,{},401)
        post(o,bundle,{"snapshots":[]},400)
        assert o.post(bundle,json={},headers={"Origin":"https://other.example"}).status_code==403
        stress=post(o,bundle,{})
        assert not stress["execution_eligible"] and not stress["live_orders_enabled"]
        assert stress["declared_count"]==0 and all(v=="unavailable" for v in stress["coverage"].values())
        print("OWNER CHART STRESS BUNDLE PASS: verified session scope only, unavailable no-data coverage, owner and CSRF guards",flush=True)
        healthy={k:dict(state="healthy",evidence={"interval_seconds":30}) for k in CHECKS}
        record_cycle(pools["identity"],healthy)
        assert o.get(guardian).json()["supervisor_state"]=="observed"
        # Existing process health hooks, fixed aggregate output only. No
        # worker cycle or real provider reads are invoked by the owner GET.
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        reconciliation=SimpleNamespace(thread=None,health=Mock(return_value=dict(state="idle",phase="paper",cycle_age_seconds=None,
            last_outcome="idle",failures=0,raw="fixture-secret")))
        research=SimpleNamespace(snapshot=Mock(return_value=dict(state="running",source="canonical_stored_market",live=False,execution_eligible=False,
            last_cycle=None,completed_sweeps=1,retained=2,deferred=0,counters=dict(checked=2,failed=0),items=["fixture-secret"])))
        with patch.object(auth,"reconciliation_monitor",reconciliation,create=True),patch.object(auth,"research_monitor",research,create=True):
            assert a.get(guardian).status_code==403
            reconciliation.health.assert_not_called();research.snapshot.assert_not_called()
            health=o.get(guardian)
            assert 'fixture-secret' not in health.text
            domains=health.json()["domain_workers"]
            assert domains["scope"]=="desk_process_only" and not domains["execution_eligible"]
            assert domains["reconciliation"]["phase"]=="paper" and domains["stored_research"]["checked"]==2
            reconciliation.health.assert_called_once_with();research.snapshot.assert_called_once_with([])
        print("GUARDIAN DESK DOMAIN HEALTH PASS: owner scoped existing process snapshots, aggregate redaction, no execution authority",flush=True)
        # Actual Guardian HTTP entrypoint, synthetic monotonic heartbeat
        # only. No stress cycle, provider or service is started by inspection.
        from gb_backend.reliability.stress import StressObserver
        from gb_backend.reliability.stress_health import StressHeartbeat
        stress_clock=[100]
        stress_observer=StressObserver(auth)
        stress_observer._heartbeat=StressHeartbeat(stress_observer.interval,clock=lambda:stress_clock[0])
        stress_observer._heartbeat.launched()
        assert stress_observer._heartbeat.begin()
        stress_observer.thread=Mock();stress_observer.thread.is_alive.return_value=True
        with patch.object(auth,"stress_observer",stress_observer,create=True), \
             patch.object(stress_observer,"cycle",side_effect=AssertionError("probe started private stress cycle")) as cycle:
            assert a.get(guardian).status_code==403
            stress_clock[0]+=2
            processing=o.get(guardian)
            assert processing.status_code==200,processing.text
            raw=processing.json()["domain_workers"]
            assert raw["scope"]=="desk_process_only" and raw["execution_eligible"] is False
            assert raw["stress_observer"]["state"]=="processing" and raw["stress_observer"]["cycle_age_seconds"]==2
            stress_clock[0]+=stress_observer._heartbeat.stall_after
            stalled=o.get(guardian).json()["domain_workers"]["stress_observer"]
            assert stalled["state"]=="stalled" and stalled["phase"]=="observation"
            assert stalled["cycle_age_seconds"]==stress_observer._heartbeat.stall_after+2
            stress_observer._heartbeat.finish("partial")
            idle=o.get(guardian).json()["domain_workers"]["stress_observer"]
            assert idle["state"]=="idle" and idle["last_outcome"]=="partial" and idle["failures"]==1
            stress_clock[0]+=stress_observer._heartbeat.stall_after
            assert o.get(guardian).json()["domain_workers"]["stress_observer"]["state"]=="stalled"
            cycle.assert_not_called()
            assert "private stress cycle" not in str(stalled)
        print("GUARDIAN STRESS OBSERVER HEALTH PG PASS: alive worker processing/stalled/idle and missed cycle, monotonic evidence, owner-only read-only diagnostics",flush=True)
        # Owner-facing actual chart receipt diagnostics. No chart worker is
        # launched, stopped, queried for data or reconnected by this GET.
        from uuid import uuid4
        from dedicated_feed_worker import FeedKey
        from gb_backend.market_data.chart_sessions import ChartSessions
        chart_engine=Mock()
        chart_registry=ChartSessions(chart_engine)
        receipt_keys=[FeedKey(uuid4(),uuid4(),"groww") for _ in range(5)]
        for receipt_key in receipt_keys:
            chart_registry.sessions[receipt_key]=("a"*64,("NSE","CASH","PRIVATE-TOKEN"),60,"bounded_diagnostic")
        ages=[2000,2000.01,None,0,0]
        chart_registry.revoked.add(receipt_keys[4])
        statuses={key:dict(state="receiving",worker_alive=i!=3,local_receipt_age_ms=age,
                           secret="PRIVATE-STATUS") for i,(key,age) in enumerate(zip(receipt_keys,ages))}
        chart_engine.status.side_effect=lambda key,revision: statuses[key]
        with patch.object(auth,"chart_sessions",chart_registry):
            assert a.get(guardian).status_code==403
            chart_engine.status.assert_not_called()
            receipt_response=o.get(guardian)
            assert receipt_response.status_code==200,receipt_response.text
            domains=receipt_response.json()["domain_workers"]
            receipt=domains["chart_workers"]
            assert domains["execution_eligible"] is False
            assert (receipt["receiving"],receipt["receiving_receipt_fresh"],receipt["receiving_receipt_stale"],
                    receipt["receiving_receipt_unavailable"],receipt["unavailable"],receipt["revoked"])==(3,1,1,1,1,1)
            assert receipt["worker_alive"]==3 and receipt["sessions"]==5
            assert "PRIVATE-TOKEN" not in receipt_response.text and "PRIVATE-STATUS" not in receipt_response.text and str(receipt_keys[0].account) not in receipt_response.text
            assert chart_engine.status.call_count==4
            for method in (chart_engine.start_groww,chart_engine.stop,chart_engine.chart_snapshot):
                method.assert_not_called()
        print("GUARDIAN CHART RECEIPT HEALTH PG PASS: local only age subcounts, exact partition, owner-only redacted diagnostic, no feed calls",flush=True)
        warning={**healthy,"disk":dict(state="warning",evidence={"free_bytes":512000000,"interval_seconds":30})}
        record_cycle(pools["identity"],warning)
        deliver_notices(pools["identity"],pools["workspace"])
        incident=next(x for x in o.get(guardian).json()["incidents"] if x["check_id"]=="disk" and not x["resolved_at"])
        incident_id=incident["incident_id"]
        post(a,guardian+"/acknowledge",{"incident_id":incident_id},403)
        first=post(o,guardian+"/acknowledge",{"incident_id":incident_id})
        assert post(o,guardian+"/acknowledge",{"incident_id":incident_id})==first
        for path,body in (
            ("assign",{"incident_id":incident_id,"username":"alice"}),
            ("resolve",{"incident_id":incident_id}),
            ("playbook-policy",{"playbook":"restart_worker","enabled":True}),
        ):
            post(a,guardian+"/"+path,body,403)
            with client() as anonymous:post(anonymous,guardian+"/"+path,body,401)
        post(o,guardian+"/assign",{"incident_id":incident_id,"username":"missing"},404)
        assignment=post(o,guardian+"/assign",{"incident_id":incident_id,"username":"alice"})
        assert post(o,guardian+"/assign",{"incident_id":incident_id,"username":"alice"})==assignment
        assert post(o,guardian+"/assign",{"incident_id":incident_id,"username":None})["assigned_username"] is None
        assert post(o,guardian+"/assign",{"incident_id":incident_id,"username":"alice"})==assignment
        closure=post(o,guardian+"/resolve",{"incident_id":incident_id})
        assert post(o,guardian+"/resolve",{"incident_id":incident_id})==closure
        record=next(x for x in o.get(guardian).json()["incidents"] if x["incident_id"]==incident_id)
        assert not record["resolved_at"] and record["workflow_resolved_at"]
        assert record["assigned_username"]=="alice"
        assert o.post(guardian+"/resolve",json={"incident_id":incident_id},headers={"Origin":"https://other.example"}).status_code==403
        from gb_backend.reliability.playbooks import with_durable_permission
        pool=pools["identity"]
        assert with_durable_permission(pool,"restart_worker",lambda:"started") is None
        # A flag without current active-owner provenance is not durable permission.
        # Use only disposable fixture rows, then restore the default state before
        # normal owner HTTPS enable/disable and action audit assertions.
        for author in (None,"alice"):
            with pool.transaction() as c:
                c.execute(text("""UPDATE gb_identity.guardian_playbook_policy SET enabled=true,
                    updated_by=(SELECT uid FROM gb_identity.users WHERE username=:n)
                    WHERE playbook='restart_worker'"""),dict(n=author))
            launches=[]
            assert with_durable_permission(pool,"restart_worker",lambda:launches.append(True),record_restart=True) is None
            assert not launches
        with pool.transaction() as c:
            c.execute(text("UPDATE gb_identity.guardian_playbook_policy SET enabled=false,updated_by=NULL "
                           "WHERE playbook='restart_worker'"))
        controls=guardian+"/playbook-policy"
        def stale_guardian_policy(playbook,author,client):
            # Only disposable fixture rows. Simulate enabled boolean without
            # a current owner receipt; UI and recovery gates must abstain.
            with pool.transaction() as conn:
                conn.execute(text("""UPDATE gb_identity.guardian_playbook_policy
                    SET enabled=true,updated_by=(SELECT uid FROM gb_identity.users WHERE username=:n)
                    WHERE playbook=:p"""),dict(n=author,p=playbook))
            policy=next(x for x in client.get(guardian).json()["playbooks"] if x["playbook"]==playbook)
            assert policy["enabled"] is False,policy
        post(o,controls,{"playbook":"start_orders","enabled":True},400)
        post(o,controls,{"playbook":"restart_worker","enabled":"true"},400)
        assert post(o,controls,{"playbook":"restart_worker","enabled":True})["enabled"]
        assert with_durable_permission(pool,"restart_worker",lambda:"started",record_restart=True)=="started"
        post(o,controls,{"playbook":"restart_worker","enabled":False})
        assert with_durable_permission(pool,"restart_worker",lambda:"started") is None
        audit=o.get(guardian).json()["action_history"]
        assert [x["action"] for x in reversed(audit)]==["acknowledge","assign","assign","assign","resolve","enable","restart_started","disable"]
        assert all(x["actor"]==("Guardian watchdog" if x["action"]=="restart_started" else "owner") for x in audit)
        # Exercise the actual owner-only fixed idle-public-cache action.
        from gb_backend.ai.prepared_math import PUBLIC_MATH
        cache_action=guardian+"/invalidate-public-cache"
        PUBLIC_MATH.get("guardian-ci",[1],lambda:1)
        post(a,cache_action,{},403)
        with client() as anonymous:post(anonymous,cache_action,{},401)
        post(o,cache_action,{},403) # default disabled
        assert PUBLIC_MATH.get("guardian-ci",[1],lambda:2)==1
        for invalid_author in (None,"alice"):
            stale_guardian_policy("invalidate_cache",invalid_author,o)
            post(o,cache_action,{},403)
            assert PUBLIC_MATH.get("guardian-ci",[1],lambda:2)==1
        post(o,controls,{"playbook":"invalidate_cache","enabled":True})
        assert next(x for x in o.get(guardian).json()["playbooks"] if x["playbook"]=="invalidate_cache")["enabled"]
        approval_count=sum(x["action"]=="enable" and x["playbook"]=="invalidate_cache"
                           for x in o.get(guardian).json()["action_history"])
        post(o,controls,{"playbook":"invalidate_cache","enabled":True})
        assert sum(x["action"]=="enable" and x["playbook"]=="invalidate_cache"
                   for x in o.get(guardian).json()["action_history"])==approval_count
        post(o,cache_action,{"target":"private"},400)
        assert o.post(cache_action,json={},headers={"Origin":"https://other.example"}).status_code==403
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        entered=Event();release=Event()
        def held_compute():
            entered.set()
            assert release.wait(5)
            return 3
        with ThreadPoolExecutor(max_workers=1) as executor:
            held=executor.submit(PUBLIC_MATH.get,"guardian-inflight",[],held_compute)
            assert entered.wait(1)
            try:
                assert post(o,cache_action,{})["outcome"]=="busy"
                assert PUBLIC_MATH.get("guardian-ci",[1],lambda:2)==1
            finally:release.set()
            assert held.result(timeout=5)==3
        assert any(x["action"]=="cache_busy" for x in o.get(guardian).json()["action_history"])
        assert post(o,cache_action,{})["outcome"]=="recovered"
        assert PUBLIC_MATH.get("guardian-ci",[1],lambda:2)==2
        assert any(x["action"]=="cache_recovered" and x["actor"]=="owner" for x in o.get(guardian).json()["action_history"])
        post(o,controls,{"playbook":"invalidate_cache","enabled":False})
        post(o,cache_action,{},403)
        print("GUARDIAN PUBLIC CACHE RECOVERY PASS: owner and exact policy author, stale enable denied, explicit reapproval and idempotence, scope, audit, default closed",flush=True)
        try:
            with pool.transaction() as conn:conn.execute(text("DELETE FROM gb_identity.guardian_actions"))
        except DBAPIError as exc:assert exc.orig.sqlstate=="42501"
        else:raise AssertionError("Guardian audit journal was mutable")
        critical={**healthy,"disk":dict(state="critical",evidence={"free_bytes":1000000,"interval_seconds":30})}
        record_cycle(pools["identity"],critical)
        record_cycle(pools["identity"],critical)
        record_cycle(pools["identity"],healthy)
        deliver_notices(pools["identity"],pools["workspace"])
        deliver_notices(pools["identity"],pools["workspace"])
        updated=next(x for x in o.get(guardian).json()["incidents"] if x["incident_id"]==incident_id)
        assert updated["resolved_at"] and updated["critical_seen"] and updated["critical_delivery"]
        assert updated["occurrences"]==3 and updated["acknowledged_at"]
        assert updated["evidence_state"]=="observed" and updated["evidence"]["free_bytes"]==1000000
        assert updated["root_cause"]=="unverified" and updated["diagnostic_scope"]=="recorded_probe_symptom"
        # A historical bad/legacy journal payload cannot escape the owner
        # endpoint through incident details after the current probe recovered.
        with pools["identity"].transaction() as c:
            c.execute(text("UPDATE gb_identity.guardian_incidents SET evidence=CAST(:bad AS jsonb) WHERE incident_id=:i"),dict(i=incident_id,bad='{"raw_exception":"fixture-secret"}'))
        redacted_response=o.get(guardian)
        assert 'fixture-secret' not in redacted_response.text
        redacted=next(x for x in redacted_response.json()["incidents"] if x["incident_id"]==incident_id)
        assert redacted["evidence"]=={} and redacted["evidence_state"]=="invalid_evidence"
        with pools["identity"].transaction() as c:
            c.execute(text("UPDATE gb_identity.guardian_incidents SET evidence=CAST(:valid AS jsonb) WHERE incident_id=:i"),dict(i=incident_id,valid='{"free_bytes":1000000,"interval_seconds":30}'))
        assert 'guardianIncidentEvidence' in o.get('/desk.js').text
        print("GUARDIAN INCIDENT EVIDENCE PASS: recovered historical symptom retained, root cause unverified, malformed legacy value redacted",flush=True)
        notices="/api/workspace/notifications/list"
        owner_events=[x for x in post(o,notices,{"before":None})["items"] if x["category"]=="system" and incident_id in x["event_id"]]
        assert len(owner_events)==3 and {x["severity"] for x in owner_events}=={"warning","critical","info"}
        assert not any(x["category"]=="system" for x in post(a,notices,{"before":None})["items"])
        assert o.get(guardian).json()["pending_delivery"]==0
        with pools["identity"].transaction() as c:
            c.execute(text("UPDATE gb_identity.guardian_health SET sampled_at=clock_timestamp()-interval '10 minutes'"))
        assert o.get(guardian).json()["supervisor_state"]=="stale"
        record_cycle(pools["identity"],healthy)
        assert o.get(guardian).json()["supervisor_state"]=="observed"
        from gb_backend.reliability.guardian import record_daily_report,deliver_periodic
        # Historical synthetic telemetry only, no changes to actual trading data.
        with pools["identity"].transaction() as c:
            c.execute(text("""INSERT INTO gb_identity.guardian_samples(check_id,bucket,state,evidence)
                VALUES('disk',((clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date-1)::timestamp AT TIME ZONE 'Asia/Kolkata',
                'warning',jsonb_build_object('free_pct',4)) ON CONFLICT DO NOTHING"""))
            c.execute(text("""INSERT INTO gb_identity.guardian_samples(check_id,bucket,state,evidence)
                VALUES('memory',clock_timestamp()-interval '8 days','healthy','{}'::jsonb)"""))
        record_daily_report(pools["identity"]);record_daily_report(pools["identity"])
        deliver_periodic(pools["identity"],pools["workspace"]);deliver_periodic(pools["identity"],pools["workspace"])
        status=o.get(guardian).json()
        assert len(status["daily_reports"])==1 and status["daily_reports"][0]["delivered"]
        assert status["daily_reports"][0]["evidence"]["samples"]=={"warning":1}
        with pools["identity"].transaction() as c:
            assert c.execute(text("SELECT count(*) FROM gb_identity.guardian_samples WHERE bucket<clock_timestamp()-interval '7 days'")).scalar_one()==0
        memory_fault={**healthy,"memory":dict(state="critical",evidence={"available_pct":2,"interval_seconds":30})}
        record_cycle(pools["identity"],memory_fault)
        with pools["identity"].transaction() as c:
            c.execute(text("UPDATE gb_identity.guardian_incidents SET first_seen=clock_timestamp()-interval '20 minutes' WHERE check_id='memory' AND resolved_at IS NULL"))
        deliver_periodic(pools["identity"],pools["workspace"]);deliver_periodic(pools["identity"],pools["workspace"])
        items=post(o,notices,{"before":None})["items"]
        assert sum(x["event_id"].startswith("guardian:daily:") for x in items)==1
        assert sum("Unacknowledged critical incident: memory"==x["message"] for x in items)==1
        record_cycle(pools["identity"],healthy)
        deliver_notices(pools["identity"],pools["workspace"])
        library="/api/workspace/strategies"
        settings={"general":{"tf":1,"capital":12345},"ind":{"ema":20},"cases":[{"name":"A","legs":[{"action":"BUY","lots":2}]}]}
        body={"name":"Shared fixture","instrument":"N50","settings":settings}
        original=post(a,library+"/save",body)
        assert len(original["code"])==24 and original["code"].isdigit() and not original["is_public"]
        assert a.get(library).json()["items"]==[original] and b.get(library).json()["items"]==[]
        review_path=library+"/review"
        review_body={"strategy_id":original["strategy_id"],"snapshot_hash":original["snapshot_hash"]}
        post(b,review_path,review_body,404)
        post(a,review_path,{**review_body,"snapshot_hash":"0"*64},404)
        post(a,review_path,{**review_body,"settings":settings},400)
        reviewed=post(a,review_path,review_body)
        assert reviewed["source"]=="shared_builder_normalization" and reviewed["timeframe"]==1
        assert reviewed["cases"][0]["legs"][0]["lots"]==1
        assert reviewed["cases"][0]["normalization_notes"]
        assert not reviewed["backtest_performed"] and not reviewed["execution_eligible"] and not reviewed["live_orders_enabled"]
        exercise_setup_receipt(auth,pools["reader"],post,a,b,client)
        from test_paged_backtest_quota_pg import exercise_paged_quota
        exercise_paged_quota(auth,a,b,quota_admin,quota_race_pool)
        from test_long_backtest_jobs_pg import exercise_long_backtest_jobs
        exercise_long_backtest_jobs(auth,a,b,quota_admin,quota_race_pool)
        from test_completed_backtest_pg import exercise_completed_backtest
        exercise_completed_backtest(auth,pools["reader"],post,a,b,client)
        from test_paged_backtest_pg import exercise_paged_backtest
        exercise_paged_backtest(auth,a,b)
        # Actual authenticated HTTP and owner RLS, with no market reader in
        # this workspace fixture. The simulation may not start without it.
        backtest_path="/api/workspace/backtest/saved"
        coverage_path="/api/workspace/backtest/coverage"
        history={**review_body,"days":1,"coverage_token":"a"*64}
        with client() as anonymous:
            post(anonymous,coverage_path,review_body,401)
            post(anonymous,backtest_path,history,401)
        post(b,coverage_path,review_body,404)
        post(b,backtest_path,history,404)
        post(a,backtest_path,{**history,"snapshot_hash":"0"*64},404)
        post(a,backtest_path,{**history,"settings":settings},400)
        post(a,backtest_path,{**history,"instrument":"BN"},400)
        assert post(a,coverage_path,review_body,400)["error"]=="market_service_unavailable"
        auth.market_reader=pools["reader"]
        try:
            post(a,backtest_path,{**history,"option_archive":None},400)
            post(a,backtest_path,{**history,"spot_source":"upstox_spot"},400)
            missing=post(a,coverage_path,review_body)
            assert missing["state"]=="unavailable" and missing["max_days"] is None
            assert missing["through_date"] is None and missing["coverage_token"] is None
            assert post(a,backtest_path,history,400)["error"]=="archive_coverage_unavailable"
        finally:
            auth.market_reader=None
        assert a.get(library).json()["items"]==[original]
        post(b,library+"/import",{"code":original["code"]},404)
        post(a,library+"/save",{**body,"settings":{**settings,"general":{"access_token":"fixture-secret"}}},400)
        post(a,library+"/save",{**body,"owner_id":"fake"},400)
        change={"strategy_id":original["strategy_id"],"is_public":True,"visibility_revision":1}
        post(b,library+"/visibility",change,404)
        published=post(a,library+"/visibility",change)
        assert published["is_public"] and published["visibility_revision"]==2
        post(a,library+"/visibility",change,404)
        with client() as anonymous:
            post(anonymous,library+"/import",{"code":original["code"]},401)
        copied=post(b,library+"/import",{"code":original["code"]})
        assert copied["code"]!=original["code"] and copied["strategy_id"]!=original["strategy_id"]
        assert copied["snapshot_hash"]==original["snapshot_hash"] and not copied["is_public"]
        post(b,library+"/export",{"strategy_id":original["strategy_id"]},404)
        assert post(b,library+"/export",{"strategy_id":copied["strategy_id"]})["settings"]==settings
        assert b.get(library).json()["items"]==[copied]
        from pg_paper_start import selected_template
        with auth.workspace(b.cookies["__Host-gb_session"]) as (c,owner):
            selected=selected_template(c,owner,copied["source_id"],copied["strategy_id"],copied["snapshot_hash"])
            assert selected["settings"]==settings
            try:
                selected_template(c,owner,original["source_id"],original["strategy_id"],original["snapshot_hash"])
                raise AssertionError("Public strategy was runnable without import")
            except Exception as exc:
                from desk_auth import Denied
                assert isinstance(exc,Denied)
        assert not post(a,library+"/visibility",{**change,"is_public":False,"visibility_revision":2})["is_public"]
        post(o,library+"/import",{"code":original["code"]},404)
        assert b.get(library).json()["items"]==[copied]
        with auth.workspace(b.cookies["__Host-gb_session"]) as (c,owner):
            assert c.execute(text("SELECT count(*) FROM gb_private.strategy_library WHERE code=:code"),{"code":original["code"]}).scalar_one()==0
        # Public archive revokes future imports, not independently saved copies.
        retired=post(a,library+"/save",{**body,"name":"ARCHIVE-FIXTURE"})
        pub=post(a,library+"/visibility",{"strategy_id":retired["strategy_id"],"visibility_revision":1,"is_public":True})
        arch={"strategy_id":retired["strategy_id"],"visibility_revision":2}
        post(b,library+"/archive",arch,404)
        post(a,library+"/archive",{**arch,"visibility_revision":1},404)
        removed=post(a,library+"/archive",arch)
        assert removed["archived"] and not removed["is_public"] and removed["visibility_revision"]==3
        post(a,library+"/archive",arch,404)
        post(b,library+"/import",{"code":pub["code"]},404)
        post(a,library+"/export",{"strategy_id":retired["strategy_id"]},404)
        post(a,library+"/visibility",{**arch,"visibility_revision":3,"is_public":True},404)
        assert retired["strategy_id"] not in [x["strategy_id"] for x in a.get(library).json()["items"]]
        assert retired["strategy_id"] not in [x["strategy_id"] for x in a.get("/api/workspace/trading/templates").json()["items"]]
        post(a,"/api/workspace/trading/start",{"strategy_id":retired["strategy_id"],"source_id":retired["source_id"],"snapshot_hash":retired["snapshot_hash"],"route":{}},404)
        from gb_backend.strategy.pg_strategy_library import lock_active_revision
        from uuid import UUID
        from desk_auth import Denied
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
            assert c.execute(text("SELECT settings FROM gb_private.strategy_library WHERE strategy_id=:s"),
                {"s":UUID(retired["strategy_id"])}).scalar_one()==settings
            try:lock_active_revision(c,owner,UUID(retired["strategy_id"]),retired["snapshot_hash"])
            except Denied:pass
            else:raise AssertionError("Archived revision passed final checkpoint lock")
            try:
                with c.begin_nested():
                    c.execute(text("UPDATE gb_private.strategy_library SET archived_at=NULL WHERE strategy_id=:s"),
                        {"s":UUID(retired["strategy_id"])})
                raise AssertionError("Archived revision could be reactivated")
            except DBAPIError:pass
        assert b.get(library).json()["items"]==[copied]
        h={"symbol":"TEST","exchange":"NSE","quantity":"2.5","average_price":"100.125"}
        path="/api/workspace/holdings/save"
        saved=post(a,path,h)
        assert post(a,path,{**h,"quantity":"NaN"},400)["error"]
        post(a,path,{**h,"owner_id":"fake"},400)
        post(b,path,{**h,"id":saved["id"],"revision":1},400)
        post(a,path,{**h,"id":saved["id"],"revision":1,"quantity":"3"})
        post(a,path,{**h,"id":saved["id"],"revision":1},400)
        assert a.get("/api/workspace/holdings").json()["items"][0]["quantity"]=="3.000000"
        assert b.get("/api/workspace/holdings").json()["items"]==[]
        assert o.get("/api/workspace/holdings").json()["items"]==[]
        post(b,"/api/workspace/holdings/delete",{"id":saved["id"],"revision":2},400)
        w={"symbol":"TEST","exchange":"NSE"}
        x=post(a,"/api/workspace/watchlist/add",w)
        assert x==post(a,"/api/workspace/watchlist/add",w)
        assert o.get("/api/workspace/watchlist").json()=={"items":[]}
        post(b,"/api/workspace/watchlist/delete",x,404)
        assign="/api/admin/brokers/assign"
        payload={"username":"alice","provider":"upstox","account":"FIXTURE123"}
        post(a,assign,payload,403)
        account=post(o,assign,payload)
        assert account["verified"] is False
        post(o,assign,{**payload,"username":"bob"},400)
        mid=account["id"]
        sharing="/api/admin/data-sharing"
        assert a.get(sharing).status_code==403
        assert b.get(sharing).status_code==403
        assert o.get(sharing).json()=={"provider":"groww","requested":False,"revision":0,"active":False,"live_orders_enabled":False}
        post(a,sharing,{"requested":True,"revision":0},403)
        with client() as anonymous:
            assert anonymous.get(sharing).status_code==401
            post(anonymous,sharing,{"requested":True,"revision":0},401)
        enabled=post(o,sharing,{"requested":True,"revision":0})
        assert enabled["requested"] and enabled["revision"]==1 and not enabled["active"]
        post(o,sharing,{"requested":False,"revision":0},400)
        post(o,sharing,{"requested":"true","revision":1},400)
        post(o,sharing,{"requested":True,"revision":1,"active":True},400)
        assert o.get(sharing).json()==enabled
        assert not post(o,sharing,{"requested":False,"revision":1})["requested"]
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            try:
                with c.begin_nested():c.execute(text("SELECT * FROM gb_identity.central_data_sharing"))
                raise AssertionError("workspace read admin settings")
            except DBAPIError:pass
        routing="/api/workspace/routing"
        assert a.get(routing).json()["revision"]==0
        preference=dict(data_mode="own",data_account_id=mid,backup_account_id=None,execution_account_id=mid,revision=0)
        with client() as anonymous:post(anonymous,routing,preference,401)
        post(b,routing,preference,404)
        post(o,routing,preference,404)
        saved=post(a,routing,preference)
        assert saved["revision"]==1 and saved["routing_active"] is False
        assert saved["execution_account_id"]==mid
        post(a,routing,preference,400)
        central={**preference,"data_mode":"central_groww","data_account_id":None,"revision":1}
        saved=post(a,routing,central)
        assert saved["revision"]==2 and saved["execution_account_id"]==mid
        assert saved["central_provider"]=="groww" and not saved["central_feed_enabled"]
        assert a.get(routing).json()==saved
        assert b.get(routing).json()["revision"]==0 and o.get(routing).json()["revision"]==0
        post(a,routing,{**central,"revision":2,"owner_id":"fake"},400)
        with auth.workspace(b.cookies["__Host-gb_session"]) as (c,u):
            assert c.execute(text("SELECT count(*) FROM gb_private.routing_preferences")).scalar_one()==0
        preview_path = "/api/workspace/orders/preview"
        preview = dict(account_id=mid, symbol="TEST", exchange="NSE", side="buy",
                       quantity=3, limit_price="100.125")
        result = post(a, preview_path, preview)
        assert result["mode"] == "preview" and result["gross_value"] == "300.375"
        assert result["live_orders_enabled"] is False
        assert post(a, preview_path, preview) == result
        post(b, preview_path, preview, 404)
        post(o, preview_path, preview, 404)
        post(a, preview_path, dict(preview, live=True), 400)
        post(a, preview_path, dict(preview, quantity=True), 400)
        with client() as anonymous:
            post(anonymous, preview_path, preview, 401)
        protection={"stop_loss":"095.500","target1":"110.25","target2":"120.250000",
                    "trail_distance":"4.000","break_even_trigger":"105"}
        payload=dict(preview,asset_kind="cash",protection=protection)
        normalized=dict(protection,stop_loss="95.5",target2="120.25",trail_distance="4")
        assert post(a,preview_path,payload)==dict(result,protection_preview=normalized)
        optional_fields=dict.fromkeys(protection)
        assert post(a,preview_path,dict(preview,protection=optional_fields))["protection_preview"]==optional_fields
        assert post(a,preview_path,dict(preview,asset_kind="cash"))==result
        sell=dict(payload,side="sell",protection={"stop_loss":"104","target1":"95","target2":"90",
                    "trail_distance":None,"break_even_trigger":"98"})
        assert post(a,preview_path,sell)["protection_preview"]==sell["protection"]
        post(b,preview_path,payload,404)
        with client() as anonymous:post(anonymous,preview_path,payload,401)
        assert post(a,preview_path,dict(payload,asset_kind="options"),400)["error"]=="unsupported_asset_kind"
        assert post(a,preview_path,dict(payload,asset_kind=None),400)["error"]=="unsupported_asset_kind"
        post(a,preview_path,dict(payload,execution_mode="live"),400)
        for invalid in (None,list(protection),{"stop_loss":"95"},dict(protection,risk_override=True),
                        dict(protection,stop_loss="100.125"),dict(protection,target1="99"),
                        dict(protection,target2="109"),dict(protection,target1=None),
                        dict(protection,trail_distance="100.125"),dict(protection,break_even_trigger="90"),
                        dict(protection,stop_loss="NaN"),dict(protection,target1="1e20"),
                        dict(protection,target1=110.25),dict(protection,target1=True)):
            assert post(a,preview_path,dict(payload,protection=invalid),400)["error"]=="invalid_protection"
        assert post(a,preview_path,dict(sell,protection=dict(sell["protection"],stop_loss="99")),400)["error"]=="invalid_protection"
        assert post(a,preview_path,dict(sell,protection=dict(sell["protection"],target2="96")),400)["error"]=="invalid_protection"
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            for table in ("order_intents","order_execution_events","execution_safety"):
                assert c.execute(text("SELECT count(*) FROM gb_private."+table)).scalar_one()==0
        assert result["safety"]["policy_blockers"]==["risk_limits_unconfigured"]
        limits="/api/workspace/safety/limits"
        latch="/api/workspace/safety/latch"
        policy={"id":mid,"max_quantity":3,"max_gross":"301"}
        post(b,limits,policy,404)
        post(o,latch,{"id":mid},404)
        post(a,limits,{**policy,"max_quantity":True},400)
        post(a,limits,{**policy,"max_gross":"NaN"},400)
        assert post(a,limits,policy)["max_quantity"]==3
        assert post(a,preview_path,preview)["safety"]["configured_limits_pass"]
        assert not post(a,preview_path,preview)["safety"]["execution_eligible"]
        # Old user-facing alerts cannot become entry authorization evidence.
        # The stress policy is read from real owner-scoped rows, not UI input.
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            c.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,
                severity,execution_mode,message) VALUES(:u,'stress:fixture:other-account',
                'market','critical','informational','diagnostic only')"""),dict(u=u))
        diagnostic=post(a,preview_path,preview)
        assert diagnostic["safety"]["configured_limits_pass"]
        assert diagnostic["stress"]["state"]=="unavailable"
        auth.save_stress_policy(a.cookies["__Host-gb_session"],{"id":mid,"mode":"block_new_orders","authorized":True})
        protected=post(a,preview_path,preview)
        assert protected["safety"]["policy_blockers"]==["stress_evidence_unavailable"]
        assert protected["stress"]["state"]=="unavailable" and not protected["live_orders_enabled"]
        auth.save_stress_policy(a.cookies["__Host-gb_session"],{"id":mid,"mode":"alert_only","authorized":False})
        assert post(a,preview_path,preview)["safety"]["configured_limits_pass"]

        assert post(a,preview_path,{**preview,"quantity":4})["safety"]["policy_blockers"]==["quantity_limit_exceeded","gross_limit_exceeded"]
        assert post(a,latch,{"id":mid})["emergency_latched"]
        assert post(a,limits,{**policy,"max_quantity":10})["emergency_latched"]
        assert post(a,preview_path,preview)["safety"]["policy_blockers"]==["emergency_latched"]
        assert b.get("/api/workspace/safety").json()["items"]==[]
        assert o.get("/api/workspace/safety").json()["items"]==[]
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            try:
                with c.begin_nested():
                    c.execute(text("UPDATE gb_private.execution_safety SET emergency_latched=false"))
                raise AssertionError("runtime cleared emergency latch")
            except DBAPIError:pass
        assert a.get("/api/workspace/safety").json()["items"][0]["emergency_latched"]
        from uuid import uuid4
        intent_path="/api/workspace/orders/intents"
        intent={**preview,"request_id":str(uuid4())}
        post(a,intent_path,dict(intent,protection=protection),400)
        post(a,intent_path,dict(intent,asset_kind="cash"),400)
        post(b,intent_path,intent,404)
        with client() as anonymous:post(anonymous,intent_path,intent,401)
        first=post(a,intent_path,intent)
        assert first["state"]=="recorded_not_sent" and not first["execution_eligible"]
        assert first["safety_at_record"]["policy_blockers"]==["emergency_latched"]
        assert first==post(a,intent_path,{**intent,"limit_price":"100.125000"})
        assert post(a,intent_path,{**intent,"quantity":4},400)["error"]=="idempotency_conflict"
        assert a.get(intent_path).json()["items"]==[first]
        assert b.get(intent_path).json()["items"]==[]
        assert o.get(intent_path).json()["items"]==[]
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            for sql in ("UPDATE gb_private.order_intents SET quantity=1","DELETE FROM gb_private.order_intents"):
                try:
                    with c.begin_nested():c.execute(text(sql))
                    raise AssertionError("runtime modified immutable intent")
                except DBAPIError:pass
        assert a.get(intent_path).json()["items"]==[first]
        from pg_order_lifecycle import begin_paper_intent,record_paper_event,read_paper_intent
        from desk_auth import Denied
        from priority_order_worker import SimulationEvent
        from dataclasses import replace
        from uuid import UUID
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            denied=begin_paper_intent(c,u,UUID(intent["request_id"]))
            assert denied["state"]=="blocked" and denied["reason"]=="emergency_latched"
        with auth.workspace(b.cookies["__Host-gb_session"]) as (c,u):
            assert c.execute(text("SELECT count(*) FROM gb_private.order_execution_events")).scalar_one()==0
        token="ci-fake-token-not-real"
        secret={"id":mid,"access_token":token}
        post(b,"/api/workspace/brokers/token",secret,404)
        post(o,"/api/workspace/brokers/token",secret,404)
        assert post(a,"/api/workspace/brokers/token",secret)=={"configured":True,"verified":False,"live_orders_enabled":False}
        status=a.get("/api/workspace/brokers")
        assert token not in status.text and status.json()["items"][0]["configured"]
        assert o.get("/api/workspace/brokers").json()["items"]==[]
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,u):
            envelope=c.execute(text("SELECT envelope FROM gb_private.broker_credentials")).scalar_one()
            assert token.encode() not in envelope
            assert decrypt_token(key,u,mid,"upstox",envelope)==token
            try:decrypt_token(key,u,mid,"dhan",envelope);raise AssertionError("wrong scope accepted")
            except ValueError:pass
        try:
            with pools["account"].transaction() as c:c.execute(text("SELECT * FROM gb_private.broker_credentials"))
            raise AssertionError("admin pool accessed secrets")
        except DBAPIError:pass
        try:
            with pools["account"].transaction() as c:c.execute(text("UPDATE gb_private.broker_accounts SET verified_at=now()"))
            raise AssertionError("admin marked account verified")
        except DBAPIError:pass
        post(b,"/api/workspace/brokers/clear",{"id":mid},404)
        post(a,"/api/workspace/brokers/clear",{"id":mid})
        report_path="/api/workspace/brokers/portfolio"
        report_selection={"account_ids":[mid]}
        blocked=post(b,report_path,report_selection,404)
        assert blocked=={"error":"not_found"}
        snapshot=post(a,report_path,report_selection)
        assert snapshot["live_orders_enabled"] is False and snapshot["execution_eligible"] is False
        assert snapshot["accounts"][0]["reason"]=="credentials_missing"
        assert snapshot["accounts"][0]["reports"] is None and not snapshot["complete"]

        assert not a.get("/api/workspace/brokers").json()["items"][0]["configured"]
        assert a.get("/api/order/place").status_code==404
        assert "Manual holdings" in a.get("/").text
        # Real PostgreSQL owner scope, mocked broker transport only.
        from unittest.mock import patch
        from kotak_readonly import NeoError
        from desk_identity_api import COOKIE
        ka=post(o,assign,{"username":"owner","provider":"kotak","account":"KOTAKFIXTURE"})["id"]
        post(o,limits,{"id":ka,"max_quantity":10,"max_gross":"1000"})
        synthetic=post(o,intent_path,{**preview,"account_id":ka,"request_id":str(uuid4())})
        rid=UUID(synthetic["request_id"])
        with auth.workspace(o.cookies[COOKIE]) as (c,u):
            accepted=begin_paper_intent(c,u,rid)
            assert accepted["state"]=="simulated_accepted" and accepted["version"]==0
            event=SimulationEvent(u,UUID(ka),rid,uuid4(),0,"fill",1,"99.50")
            partial=record_paper_event(c,u,event)
            assert partial["state"]=="simulated_partially_filled" and partial["filled_notional"]=="99.50"
        # New transaction/worker reads durable evidence, not local memory.
        with auth.workspace(o.cookies[COOKIE]) as (c,u):
            assert read_paper_intent(c,u,rid)==partial
            assert begin_paper_intent(c,u,rid)==partial
            assert record_paper_event(c,u,event)==partial
            for bad in (replace(event,quantity=2),replace(event,event_id=uuid4()),
                        replace(event,event_id=uuid4(),expected_version=1,quantity=3)):
                try:record_paper_event(c,u,bad);raise AssertionError("invalid lifecycle event")
                except ValueError:pass
            unknown=record_paper_event(c,u,SimulationEvent(u,UUID(ka),rid,uuid4(),1,"unknown"))
            assert unknown["state"]=="simulated_unknown"
            cancelled=record_paper_event(c,u,SimulationEvent(u,UUID(ka),rid,uuid4(),2,"confirm_cancelled"))
            assert cancelled["filled_quantity"]==1 and cancelled["remaining_quantity"]==2
            assert cancelled["state"]=="simulated_cancelled" and not cancelled["live_orders_enabled"]
            assert c.execute(text("SELECT count(*) FROM gb_private.order_execution_events WHERE request_id=:r"),{"r":rid}).scalar_one()==4
            for sql in ("DELETE FROM gb_private.order_execution_events","UPDATE gb_private.order_execution_events SET version=0"):
                try:
                    with c.begin_nested():c.execute(text(sql))
                    raise AssertionError("execution event mutation allowed")
                except DBAPIError:pass
        with auth.workspace(a.cookies[COOKIE]) as (c,u):
            try:read_paper_intent(c,u,rid);raise AssertionError("cross-owner ledger read")
            except Denied:pass
        post(o,"/api/workspace/brokers/token",{"id":ka,"access_token":"kotak-fixture-only"})
        kp="/api/workspace/kotak/snapshot"
        body={"id":ka,"mobile":"9000000000","mpin":"654321","totp":"123456"}
        def report():
            return {"provider":"kotak","complete":False,"observed_at":"2026-12-02T13:00:00+00:00",
                    "atomic_snapshot":False,"account_independently_verified":False,"live_orders_enabled":False,
                    "reports":{"holdings":{"ok":True,"data":[{"symbol":"TEST"}]*201}}}
        with patch("pg_workspace.kotak_fetch_once",side_effect=lambda *args:report()) as fetch:
            post(a,kp,body,404)
            post(b,kp,body,404)
            post(o,kp,{**body,"ucc":"FORGED"},400)
            post(o,kp,{**body,"totp":"bad"},400)
            with client() as anonymous:post(anonymous,kp,body,401)
            fetch.assert_not_called()
            r=post(o,kp,body)
            assert r["account_id"]==ka
            assert r["portfolio_totals"]["holding_market_value"]["value"] is None
            assert r["reports"]["holdings"]["count"]==201 and len(r["reports"]["holdings"]["data"])==200
            assert r["reports"]["holdings"]["truncated"] and not r["live_orders_enabled"]
            fetch.assert_called_once_with("kotak-fixture-only","+919000000000","KOTAKFIXTURE","123456","654321")
            assert "kotak-fixture-only" not in str(r)
        with patch("pg_workspace.kotak_fetch_once",side_effect=NeoError("authentication_denied")):
            assert post(o,kp,body,400)["error"]=="kotak_authentication_denied"
        start="/api/workspace/kotak/start"
        refresh="/api/workspace/kotak/refresh"
        stop="/api/workspace/kotak/stop"
        kotak_seconds=[0]
        auth.kotak_sessions.clock=lambda:kotak_seconds[0]
        with patch("pg_workspace.kotak_open_read_session",side_effect=lambda *args:("https://cis.kotaksecurities.com",{"Auth":"synthetic-session"},report())) as opened:
            post(a,start,body,404)
            assert post(o,start,body)["refresh_available"]
            opened.assert_called_once()
        with patch("pg_workspace.kotak_refresh_read_session",side_effect=lambda *args:report()) as fetch:
            post(a,refresh,{"id":ka},404)
            post(o,refresh,{"id":ka},429)
            kotak_seconds[0]=31
            r=post(o,refresh,{"id":ka})
            assert r["refresh_available"] and "synthetic-session" not in str(r)
            fetch.assert_called_once()
            assert post(o,stop,{"id":ka})["ok"]
            post(o,refresh,{"id":ka},400)
        def replaced(*args):
            auth.clear_broker_token(o.cookies[COOKIE],{"id":ka})
            return report()
        with patch("pg_workspace.kotak_fetch_once",side_effect=replaced):
            assert post(o,kp,body,400)["error"]=="stale_or_missing"
        assert not o.get("/api/workspace/brokers").json()["items"][0]["configured"]
        print("KOTAK DESK HTTP PASS: scoped token, UCC binding, redaction, partial results, stale credential denial",flush=True)
        ga=post(o,assign,{"username":"owner","provider":"groww","account":"GROWWFIXTURE"})["id"]
        post(o,assign,{"username":"alice","provider":"groww","account":"GROWWFIXTURE"},400)
        post(o,assign,{"username":"alice","provider":"groww","account":"INVALID-ID"},400)
        # Explicit owner-created, observation-only Live run. No provider traffic.
        from uuid import UUID,uuid4
        from gb_backend.execution.pg_order_lifecycle import register_live_observation_run
        diag_account=post(o,assign,{"username":"alice","provider":"groww","account":"DIAGFIXTURE"})["id"]
        diag_run=uuid4()
        diag_route={"data_mode":"own","data_account_id":diag_account,"backup_account_id":None,
                    "execution_account_id":diag_account,"revision":1,"source_role":"primary",
                    "scope":"temporary_override","providers":{"data_account_id":"groww","execution_account_id":"groww"},
                    "live_orders_enabled":False}
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
            register_live_observation_run(c,owner,diag_run,strategy_id=UUID(original["strategy_id"]),
                strategy_revision=original["snapshot_hash"],dataset_digest="d"*64,instrument="N50",
                name="PRIVATE DIAGNOSTIC NAME",route=diag_route,session_day="2026-12-03")
        # Notifications are derived transactionally from actual checkpoint writes,
        # not generated by browser fixtures or exposed across owners.
        notices="/api/workspace/notifications/list"
        mark="/api/workspace/notifications/mark"
        own=post(a,notices,{"before":None})
        item=next(x for x in own["items"] if x["run_id"]==str(diag_run))
        assert item["category"]=="strategy" and item["execution_mode"]=="live"
        assert item["severity"]=="warning" and item["read_at"] is None
        assert "PRIVATE DIAGNOSTIC NAME" not in str(own) and diag_account not in str(own)
        assert not any(x["event_id"]==item["event_id"] for x in post(b,notices,{"before":None})["items"])
        post(b,mark,{"event_id":item["event_id"],"read":True},404)
        post(b,notices,{"before":item["event_id"]},404)
        post(a,mark,{"event_id":item["event_id"],"read":1},400)
        post(a,mark,{"event_id":item["event_id"],"read":True,"owner_id":"forged"},400)
        with client() as anonymous:
            post(anonymous,notices,{"before":None},401)
        read=post(a,mark,{"event_id":item["event_id"],"read":True})
        assert read["read_at"] and post(a,mark,{"event_id":item["event_id"],"read":True})==read
        assert post(a,notices,{"before":None})["unread"]==own["unread"]-1
        assert post(a,mark,{"event_id":item["event_id"],"read":False})["read_at"] is None
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
            c.execute(text("UPDATE gb_private.strategy_runs SET status=status WHERE owner_id=:u AND run_id=:r"),{"u":owner,"r":diag_run})
        assert sum(x["run_id"]==str(diag_run) for x in post(a,notices,{"before":None})["items"])==1
        # Read the Execution Report through authenticated HTTPS and real PG/RLS.
        # These are fixture observations through ledger writers, never a transport.
        from gb_backend.execution.pg_order_lifecycle import (stage_live_order_attempt,
            bind_observed_order,record_observed_order)
        from gb_backend.execution.live_dispatch import record_dispatch_outcome
        from groww_readonly import execution_binding
        attempt,leg,claim=uuid4(),uuid4(),uuid4()
        terms=dict(reference="GBTIMINGFIXTURE",symbol="NIFTYTIMING",exchange="NSE",segment="FNO",
                   product="MIS",side="buy",quantity=2,limit_price="101",session_day="2026-12-03")
        terms_bound=execution_binding(dict(terms,order_id="TIMINGFIXTUREORDER"))
        catalog={"NSE-NIFTY":dict(exchange="NSE",segment="CASH",exchange_token="1",
            trading_symbol="NIFTY",groww_symbol="NSE-NIFTY",instrument_type="INDEX"),
            "NSE-NIFTYTIMING":dict(exchange="NSE",segment="FNO",exchange_token="2",
            trading_symbol="NIFTYTIMING",groww_symbol="NSE-NIFTYTIMING",instrument_type="CE",
            underlying_symbol_raw="NIFTY",underlying_exchange_token_raw="1",expiry_date_raw="2026-12-10",
            strike_price_raw="25000",lot_size_raw="1",tick_size_raw="0.05")}
        broker_fill_stamp="2026-12-03T09:30:00.070+05:30"
        ob_stamp="2026-12-03T09:30:00.210+05:30"
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
            stage_live_order_attempt(c,owner,diag_run,attempt,leg,0,terms,catalog)
            c.execute(text("""INSERT INTO gb_private.broker_dispatch_claims(owner_id,attempt_id,claim_id,claimed_at)
                SELECT owner_id,attempt_id,:claim,recorded_at+interval '7 milliseconds'
                FROM gb_private.broker_run_attempts WHERE owner_id=:u AND attempt_id=:a"""),
                {"claim":claim,"u":owner,"a":attempt})
            from datetime import datetime
            record_dispatch_outcome(c,owner,attempt,claim,dict(reference=terms["reference"],
                order_id=terms_bound["order_id"],broker_status="OPEN",state="awaiting_reconciliation",
                confirmed_fill=False,execution_eligible=False),transport=dict(
                    adapter_started_at=datetime.fromisoformat("2026-12-03T09:30:00.001+05:30"),
                    adapter_returned_at=datetime.fromisoformat("2026-12-03T09:30:00.033+05:30"),
                    adapter_elapsed_us=32000))
            bind_observed_order(c,owner,UUID(diag_account),attempt,terms_bound)
            record_observed_order(c,owner,attempt,UUID(diag_account),dict(
                source="groww_order_trade_observation",account_ucc_matched=True,account_id=diag_account,
                order_binding=terms_bound,order_id=terms_bound["order_id"],reference=terms["reference"],
                broker_status="OPEN",state="partially_filled",quantity=2,filled_quantity=1,
                remaining_quantity=1,filled_notional="99",fills=[dict(fill_id="TIMINGFILL",
                exchange_trade_id="TIMINGTRADE",exchange_order_id="TIMINGEXCHANGE",quantity=1,price="99",
                timestamp=broker_fill_stamp)],observed_at=ob_stamp,atomic_snapshot=False,
                execution_eligible=False,live_orders_enabled=False))
        report_path="/api/workspace/labs/execution-quality"
        payload={"run_id":str(diag_run),"reference_prices":{}}
        timing_result=post(a,report_path,payload)
        timing,=timing_result["timing_receipt"]["attempts"]
        assert timing["gb_reservation_to_claim_ms"]==7
        assert timing["provider_first_confirmed_fill_at"].startswith("2026-12-03T09:30:00.070")
        assert timing["gb_latest_fetch_completed_at"].startswith("2026-12-03T09:30:00.210")
        assert timing["confirmed_fill_quantity"]==1 and timing["confirmed_fill_vwap"]=="99"
        assert timing["broker_accepted_at"] is None and timing["market_wait_ms"] is None
        assert timing["transport_roundtrip_ms"]=="32.000"
        assert timing["largest_measured_segment"]=="broker_adapter_roundtrip"
        assert timing["submitted_limit_price"]=="101"
        assert timing["comparable_decision_quote"] is None and timing["measured_slippage"] is None
        assert timing["measured_slippage_state"]=="decision_quote_not_persisted"
        assert timing_result["signed_slippage"] is None and timing_result["execution_eligible"] is False
        assert diag_account not in str(timing_result) and terms_bound["order_id"] not in str(timing_result)
        post(b,report_path,payload,404)
        with client() as anonymous:post(anonymous,report_path,payload,401)
        print("EXECUTION REPORT PASS: authorized PostgreSQL ledger clocks, confirmed provider fill, no guessed latency or slippage",flush=True)
        assert timing["lifecycle"]["phase"]=="entry" and timing["lifecycle"]["transport_state"]=="acknowledged"
        assert timing["lifecycle"]["broker_state"]=="partially_filled" and timing["lifecycle"]["provider_remaining_quantity"]==1
        assert timing["lifecycle"]["computation_inputs_state"]=="not_recorded"
        # Separate disposable fixture: neither unknown dispatch nor a confirmed
        # rejection identifies a timeout or a specific broker rejection reason.
        from gb_backend.execution.pg_order_lifecycle import read_live_run_state,record_live_review_checkpoint
        errors_run,rejected,unknown=uuid4(),uuid4(),uuid4()
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
            register_live_observation_run(c,owner,errors_run,strategy_id=UUID(original["strategy_id"]),
                strategy_revision=original["snapshot_hash"],dataset_digest="e"*64,instrument="N50",
                name="Execution report fail-closed fixtures",route=diag_route,session_day="2026-12-03")
            reject_terms=dict(terms,reference="GBREJECTEDFIXTURE")
            reject_bound=execution_binding(dict(reject_terms,order_id="BROKERFIXTUREREJECTED"))
            stage_live_order_attempt(c,owner,errors_run,rejected,uuid4(),0,reject_terms,catalog)
            bind_observed_order(c,owner,UUID(diag_account),rejected,reject_bound)
            record_observed_order(c,owner,rejected,UUID(diag_account),dict(
                source="groww_order_trade_observation",account_ucc_matched=True,account_id=diag_account,
                order_binding=reject_bound,order_id=reject_bound["order_id"],reference=reject_terms["reference"],
                broker_status="REJECTED",state="rejected",quantity=2,filled_quantity=0,remaining_quantity=2,
                filled_notional="0",fills=[],observed_at=ob_stamp,atomic_snapshot=False,
                execution_eligible=False,live_orders_enabled=False))
            unknown_terms=dict(terms,reference="GBUNKNOWNFIXTURE")
            stage_live_order_attempt(c,owner,errors_run,unknown,uuid4(),0,unknown_terms,catalog)
            unknown_claim=uuid4()
            c.execute(text("""INSERT INTO gb_private.broker_dispatch_claims(owner_id,attempt_id,claim_id,claimed_at)
                SELECT owner_id,attempt_id,:claim,recorded_at FROM gb_private.broker_run_attempts
                WHERE owner_id=:u AND attempt_id=:a"""),{"u":owner,"a":unknown,"claim":unknown_claim})
            record_dispatch_outcome(c,owner,unknown,unknown_claim,None)
            evidence=read_live_run_state(c,owner,errors_run)
            assert record_live_review_checkpoint(c,owner,errors_run,evidence,dict(run_id=str(errors_run),
                account_id=diag_account,session_day="2026-12-03",reviewed_at=ob_stamp,state="pending_reconciliation",
                candidates=[],execution_eligible=False,live_orders_enabled=False))
        error_payload={"run_id":str(errors_run),"reference_prices":{}}
        failure=post(a,report_path,error_payload)["timing_receipt"]
        by_id={x["attempt_id"]:x["lifecycle"] for x in failure["attempts"]}
        assert by_id[str(rejected)]["broker_state"]=="rejected" and by_id[str(rejected)]["broker_reason_state"]=="not_recorded"
        assert by_id[str(unknown)]["transport_state"]=="outcome_unknown" and by_id[str(unknown)]["broker_state"]=="not_observed"
        assert failure["decision_review"]["decision_code"]=="pending_reconciliation"
        assert failure["decision_review"]["condition_results_state"]=="not_recorded"
        assert "BROKERFIXTUREREJECTED" not in str(failure) and diag_account not in str(failure)
        post(b,report_path,error_payload,404)
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
            stage_live_order_attempt(c,owner,errors_run,uuid4(),uuid4(),0,dict(terms,reference="GBUNCLAIMEDFIXTURE"),catalog)
        changed=post(a,report_path,error_payload)["timing_receipt"]["decision_review"]
        assert changed["state"]=="evidence_changed" and changed["decision_code"] is None
        print("EXECUTION REPORT LIFECYCLE PASS: broker rejection vs unknown dispatch, separate fenced review, no guessed reasons",flush=True)
        shares="/api/workspace/run-shares"
        post(b,shares+"/create",{"run_id":str(diag_run),"recipient":"alice"},404)
        grant=post(a,shares+"/create",{"run_id":str(diag_run),"recipient":"bob"})
        assert len(grant["code"])==32 and grant["permission"]=="read_only"
        ref={"share_id":grant["share_id"]}
        post(b,shares+"/read",ref,404)
        post(o,shares+"/import",{"code":grant["code"]},404)
        assert post(b,shares+"/import",{"code":grant["code"]})["share_id"]==grant["share_id"]
        assert len(b.get(shares).json()["incoming"])==1
        private=post(b,shares+"/read",ref)
        assert private["strategy"] is None and private["permission"]=="read_only"
        assert "timing_receipt" not in private
        post(b,report_path,payload,404)  # chart share cannot grant private timing receipt
        assert private["execution_eligible"] is False and private["signals"]["state"]=="unavailable"
        assert "PRIVATE DIAGNOSTIC NAME" not in str(private) and diag_account not in str(private)
        assert private["feed"]["bars"]==[]
        from gb_backend.market_data.observation_candles import ObservationCandles
        from unittest.mock import patch as diagnostic_patch
        stamp=1796260500000
        candle=ObservationCandles("groww","nse_cm","26000",60)
        observation={"source":"groww","segment":"nse_cm","token":"26000",
                     "broker_time_ms":stamp,"ltp":"24001.125","execution_eligible":False}
        candle.push(observation)
        closed=candle.push({**observation,"broker_time_ms":stamp+60000,"ltp":"24002.25"})
        cached={"state":"receiving","chart":{"closed":[closed],"current":candle.snapshot()}}
        with diagnostic_patch.object(auth,"_run_observation_scope",return_value=("fixture","revision")), \
             diagnostic_patch.object(auth.chart_sessions,"snapshot",return_value=cached) as snapshot:
            denied_feed=post(b,shares+"/read",ref)["feed"]
            assert denied_feed["state"]=="receiving" and not denied_feed["bars"] and denied_feed["current"] is None
            auth.diagnostic_feed_sharing_authorized=True
            try:
                allowed_feed=post(b,shares+"/read",ref)["feed"]
                assert allowed_feed["bars"][0]["close"]=="24001.125"
                assert allowed_feed["current"]["close"]=="24002.25"
                assert allowed_feed["bars"][0]["continuity_verified"] is False
                assert "26000" not in str(allowed_feed) and snapshot.call_count==2
            finally:auth.diagnostic_feed_sharing_authorized=False
        post(b,shares+"/revoke",ref,404)
        post(b,"/api/workspace/trading/chart",{"run_id":str(diag_run)},404)
        post(b,"/api/workspace/trading/stop",{"run_id":str(diag_run)},404)
        paper_stop="/api/workspace/trading/paper/stop"
        def observation_checkpoint():
            with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
                return tuple(c.execute(text("""SELECT execution_mode,status,version,stop_requested
                    FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r"""),
                    {"u":owner,"r":diag_run}).one())
        before=observation_checkpoint()
        assert before[0]=="live"
        # This observation-only fixture already has stop_requested=true.
        # The Paper-only endpoint must leave every checkpoint field intact.
        post(a,paper_stop,{"run_id":str(diag_run)},404)
        post(b,paper_stop,{"run_id":str(diag_run)},404)
        assert observation_checkpoint()==before
        post(a,library+"/visibility",{**change,"visibility_revision":3})
        assert post(b,shares+"/read",ref)["strategy"]["settings"]==settings
        post(a,library+"/visibility",{**change,"visibility_revision":4,"is_public":False})
        assert post(b,shares+"/read",ref)["strategy"] is None
        assert post(a,shares+"/revoke",ref)["revoked"]
        post(b,shares+"/read",ref,404)
        post(b,shares+"/import",{"code":grant["code"]},404)
        assert b.get(shares).json()["incoming"]==[]
        # A previously imported, now-expired grant must also fail closed. Seed
        # historical timestamps under the usual owner/recipient RLS roles;
        # never change the runtime clock or wait for a real expiry.
        from hashlib import sha256
        expired_id=uuid4()
        expired_code="12345678901234567890123456789012"
        expired_ref={"share_id":str(expired_id)}
        with auth.workspace(a.cookies["__Host-gb_session"]) as (c,owner):
            c.execute(text("""INSERT INTO gb_private.run_diagnostic_shares
                (share_id,owner_id,run_id,recipient_id,code_digest,created_at,expires_at)
                VALUES(:s,:u,:r,:v,:h,statement_timestamp()-interval '2 hours',
                    statement_timestamp()-interval '1 hour')"""),
                {"s":expired_id,"u":owner,"r":diag_run,"v":UUID(bob_id),
                 "h":sha256(expired_code.encode("ascii")).digest()})
        # Import history can exist from before expiry without reviving a grant.
        with auth.workspace(b.cookies["__Host-gb_session"]) as (c,viewer):
            c.execute(text("""INSERT INTO gb_private.run_diagnostic_imports
                (share_id,recipient_id,imported_at)
                VALUES(:s,:u,statement_timestamp()-interval '90 minutes')"""),
                {"s":expired_id,"u":viewer})
        assert a.get(shares).json()["outgoing"]==[]
        assert b.get(shares).json()["incoming"]==[]
        post(b,shares+"/import",{"code":expired_code},404)
        post(b,shares+"/read",expired_ref,404)
        post(o,shares+"/read",expired_ref,404)
        post(b,shares+"/revoke",expired_ref,404)
        print("RUN SHARE EXPIRY PASS: imported expired grant hidden and denied, foreign recipient denied",flush=True)
        with auth.workspace(b.cookies["__Host-gb_session"]) as (c,owner):
            assert c.execute(text("SELECT count(*) FROM gb_private.strategy_runs WHERE run_id=:r"),{"r":diag_run}).scalar_one()==0
        gp="/api/workspace/groww/snapshot"
        post(o,gp,{"id":ga},404)
        post(o,"/api/workspace/brokers/token",{"id":ga,"access_token":"groww-fixture-only"})
        def groww_report():
            return {"provider":"groww","account_ucc_matched":True,"complete":False,
                    "execution_eligible":False,"live_orders_enabled":False,"atomic_snapshot":False,
                    "reports":{"holdings":{"ok":True,"complete":True,"data":[{"symbol":"TEST"}]*201}}}
        with patch("pg_workspace.groww_fetch_once",side_effect=lambda *args:groww_report()) as fetch:
            post(a,gp,{"id":ga},404)
            post(b,gp,{"id":ga},404)
            post(o,gp,{"id":ka},404)
            post(o,gp,{"id":ga,"ucc":"FORGED"},400)
            post(o,gp,{"id":ga,"valuation_exchange":"MCX"},400)
            post(a,gp,{"id":ga,"valuation_exchange":"NSE"},404)
            with client() as anonymous:post(anonymous,gp,{"id":ga},401)
            fetch.assert_not_called()
            r=post(o,gp,{"id":ga})
            assert r["account_id"]==ga
            assert r["portfolio_totals"]["holding_cost"]["value"] is None
            assert r["portfolio_totals"]["account_total_pnl"] is None
            fetch.assert_called_once_with("groww-fixture-only","GROWWFIXTURE")
            assert r["reports"]["holdings"]["count"]==201 and r["reports"]["holdings"]["truncated"]
            assert len(r["reports"]["holdings"]["data"])==200 and not r["execution_eligible"]
            assert "groww-fixture-only" not in str(r)
        def full_report():
            return {**groww_report(),"reports":{
                "holdings":{"ok":True,"complete":True,"data":[{"isin":"FIXTURE"+str(i),"quantity":2,"average_price":"1.25"} for i in range(201)]},
                "positions_cash":{"ok":True,"complete":True,"data":[{"symbol":"TEST","exchange":"NSE","product":"CNC","realised_pnl":"-2.5"}]},
                "positions_fno":{"ok":False,"applicable":False}}}
        with patch("pg_workspace.groww_fetch_once",side_effect=lambda *args:full_report()):
            r=post(o,gp,{"id":ga})
            assert r["reports"]["holdings"]["truncated"] and len(r["reports"]["holdings"]["data"])==200
            assert r["portfolio_totals"]["holding_cost"]=={"state":"reported","value":"502.50","rows":201}
            assert r["portfolio_totals"]["realised_cash"]["value"]=="-2.5"
            assert r["portfolio_totals"]["realised_fno"]["state"]=="not_applicable"
        with patch("pg_workspace.groww_fetch_once",side_effect=lambda *args,**kw:full_report()) as fetch:
            r=post(o,gp,{"id":ga,"valuation_exchange":"BSE"})
            fetch.assert_called_once_with("groww-fixture-only","GROWWFIXTURE",valuation_exchange="BSE")
            assert r["account_id"]==ga
        with patch("pg_workspace.groww_fetch_once",side_effect=NeoError("account_mismatch")):
            assert post(o,gp,{"id":ga},400)["error"]=="groww_account_mismatch"
        def changed(*args):
            auth.clear_broker_token(o.cookies[COOKIE],{"id":ga})
            return groww_report()
        with patch("pg_workspace.groww_fetch_once",side_effect=changed):
            assert post(o,gp,{"id":ga},400)["error"]=="stale_or_missing"
        # Encrypted automatic profiles and per-account activation; real database/HTTP.
        profile_path="/api/workspace/brokers/profile"
        connect="/api/workspace/brokers/connect"
        seed="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        gprofile={"id":ga,"access_token":"groww-fixture-key","totp_secret":seed,"mobile":"","mpin":"","auto_connect":True}
        kprofile={"id":ka,"access_token":"kotak-fixture-key","totp_secret":seed,"mobile":"9000000000","mpin":"654321","auto_connect":True}
        post(a,profile_path,gprofile,404)
        post(o,profile_path,{**gprofile,"auto_connect":False},400)
        post(o,profile_path,{**gprofile,"totp_secret":"bad"},400)
        assert post(o,profile_path,gprofile)["auto_connect"]
        assert post(o,profile_path,kprofile)["auto_connect"]
        from broker_vault import decrypt_profile
        with auth.workspace(o.cookies[COOKIE]) as (c,u):
            from uuid import UUID
            rows=c.execute(text("SELECT account_id,envelope FROM gb_private.broker_credentials")).all()
            assert len(rows)==2
            for aid,envelope in rows:
                assert seed.encode() not in envelope and b"654321" not in envelope
                p="groww" if aid==UUID(ga) else "kotak"
                assert decrypt_profile(key,u,aid,p,envelope)["totp_secret"]==seed
        from datetime import datetime,timedelta,timezone
        groww_time=datetime(2026,12,2,15,0,tzinfo=timezone.utc)
        auth.groww_sessions.clock=lambda:groww_time
        expiry=(groww_time+timedelta(hours=2)).isoformat()
        with patch("pg_workspace.groww_saved_fetch_once",side_effect=lambda *args:({**groww_report(),"complete":True},"synthetic-issued-token",expiry)) as saved:
            post(a,connect,{"id":ga},404)
            post(b,connect,{"id":ga},404)
            with client() as anonymous:post(anonymous,connect,{"id":ga},401)
            saved.assert_not_called()
            r=post(o,connect,{"id":ga})
            assert r["status"]=="connected_read_only" and r["account_verified"] and not r["execution_eligible"]
            assert seed not in str(r) and "groww-fixture-key" not in str(r)
            assert saved.call_args.args[1]=="GROWWFIXTURE"
            retained=post(o,connect,{"id":ga})
            assert retained["status"]=="session_retained" and retained["account_verified"]
            assert "synthetic-issued-token" not in str(retained)
            saved.assert_called_once()
        # Research depth: real RLS and saved session, explicitly mocked provider catalog/book.
        depth_url="/api/workspace/labs/options/depth"
        depth_request=dict(account_id=ga,underlying="NIFTY",expiry="2026-12-31",option_type="CE",strike="26000",exchange_token="2",side="BUY",quantity=50)
        spot=dict(exchange="NSE",segment="CASH",exchange_token="1",trading_symbol="NIFTY",instrument_type="INDEX",groww_symbol="NSE-NIFTY")
        def listed(kind,tok):return dict(exchange="NSE",segment="FNO",exchange_token=tok,trading_symbol="FIXTURE-"+kind,instrument_type=kind,groww_symbol="NSE-"+kind,underlying_symbol_raw="NIFTY",underlying_exchange_token_raw="1",expiry_date_raw="2026-12-31",strike_price_raw="26000",lot_size_raw="65",tick_size_raw="0.05")
        depth_catalog=dict(spot=spot,ce=listed("CE","2"),pe=listed("PE","3"))
        stamp=int(groww_time.timestamp()*1000)
        depth_fixture=dict(source="groww_sdk_market_depth",exchange="NSE",segment="FNO",exchange_token="2",broker_time_ms=stamp-100,received_time_ms=stamp,bid="100.00",ask="100.20",bid_quantity=100,ask_quantity=50)
        with patch("groww_instruments.download",return_value=b"fixture") as download,patch("groww_instruments.parse",return_value=(depth_catalog,None)),patch("groww_chart_transport.read_execution_depth",return_value=depth_fixture) as fetch:
            post(a,depth_url,depth_request,404);post(b,depth_url,depth_request,404)
            download.assert_not_called();fetch.assert_not_called()
            result=post(o,depth_url,depth_request)
            assert result["state"]=="observed_top_book" and result["account_id"]==ga and not result["execution_eligible"]
            assert result["covered_by_displayed_top"] and result["executed_order_flow"] is None
            assert fetch.call_args.args[:2]==("synthetic-issued-token","GROWWFIXTURE")
            assert "synthetic-issued-token" not in str(result)
            post(o,depth_url,{**depth_request,"exchange_token":"3"},400)
            fetch.assert_called_once()
            assert post(o,depth_url,{**depth_request,"quantity":51})["estimated_top_price"] is None
            fetch.return_value={**depth_fixture,"broker_time_ms":stamp-3000}
            post(o,depth_url,depth_request,400)
        # Authenticated chart routes; synthetic SDK callback only, real owner/session checks.
        import time
        chart_start="/api/workspace/charts/groww/start"
        market_start="/api/workspace/charts/groww/market-start"
        chart_read="/api/workspace/charts/groww/snapshot"
        chart_stop="/api/workspace/charts/groww/stop"
        chart_updates="/api/workspace/charts/groww/updates"
        chart_body=dict(id=ga,exchange="NSE",segment="CASH",exchange_token="2885",interval_seconds=60)
        class ChartFeed:
            def subscribe_ltp(self,instruments,on_data_received):
                self.cb=on_data_received
            def get_ltp(self):return self.data
            def emit(self,stamp,price):
                self.data={"ltp":{"NSE":{"CASH":{"2885":{"tsInMillis":stamp,"ltp":price}}}}}
                self.cb(None)
        def chart_factory_fixture(*args,**kwargs):
            assert args==("synthetic-issued-token","GROWWFIXTURE")
            assert kwargs["seconds"]==120
            def open_feed(inbox):
                feed=ChartFeed()
                inbox.subscribe(feed)
                now=time.time_ns()//1000000
                feed.emit(now-1100,100);feed.emit(now,101)
                return lambda:None
            return open_feed
        with patch("pg_workspace.chart_factory",side_effect=chart_factory_fixture) as factory:
            post(a,chart_start,chart_body,404)
            post(a,chart_read,{"id":ga},404)
            post(b,chart_stop,{"id":ga},404)
            with client() as anonymous:post(anonymous,chart_start,chart_body,401)
            post(o,chart_start,{**chart_body,'interval_seconds':1},400)
            post(a,market_start,chart_body,404)
            with client() as anonymous:post(anonymous,market_start,chart_body,401)
            assert post(o,market_start,chart_body,400)["error"]=="outside_nominal_market_window"
            factory.assert_not_called()
            assert post(o,chart_start,chart_body)["started"]
            assert not post(o,chart_start,chart_body)["started"]
            deadline=time.monotonic()+1.5
            snapshot=post(o,chart_read,{"id":ga})
            while not snapshot["chart"] and time.monotonic()<deadline:
                time.sleep(.01);snapshot=post(o,chart_read,{"id":ga})
            assert snapshot["chart"]["current"]["close"]=="101"
            assert snapshot["interval_seconds"]==60 and snapshot["chart"]["current"]["interval_ms"]==60000
            assert not snapshot["execution_eligible"] and "synthetic-issued-token" not in str(snapshot)
            # Real account, role, session and HTTPS checks, with an exact frozen
            # in-memory chart feed fixture rather than a live broker call.
            from datetime import datetime,timezone
            ai_url="/api/workspace/research/chart"
            midnight=(int(time.time())//86400)*86400000-19800000
            first=midnight+555*60000
            selected=[dict(source="groww_sdk_snapshot",segment="nse_cm",token="2885",
                           interval_ms=60000,start_ms=first+i*60000,open=str(100+i),
                           high=str(102+i),low=str(99+i),close=str(101+i),volume=None,
                           execution_eligible=False) for i in range(72)]
            anchor=selected[-1]["start_ms"]
            stamp=anchor+61000
            fixture_chart=dict(snapshot["chart"],generation=2,closed=selected,
                  current=dict(selected[-1],start_ms=anchor+60000,close="9999"),
                  last_observed_second=dict(selected[-1],last_observed_ms=stamp))
            body=dict(source="groww_chart",instrument={"account_id":ga,"exchange":"NSE","segment":"CASH","exchange_token":"2885"},
                      generation=2,anchor_ms=anchor,window=20,timeframe_seconds=180)
            with patch.object(auth.chart_sessions,"snapshot",return_value={**snapshot,"chart":fixture_chart}) as ai_snapshot,                     patch.object(auth.groww_sessions,"clock",return_value=datetime.fromtimestamp((stamp+100)/1000,timezone.utc)):
                post(a,ai_url,body,404)
                with client() as anonymous:post(anonymous,ai_url,body,401)
                post(o,ai_url,dict(body,owner_id="forged"),400)
                ai_snapshot.assert_not_called()
                catalog_url=ai_url+"/indicators"
                with client() as anonymous:
                    assert anonymous.get(catalog_url).status_code==401
                catalog=o.get(catalog_url)
                assert catalog.status_code==200,catalog.text
                ids={i["id"] for i in catalog.json()["indicators"]}
                assert {"sma","vwap","pivots","cpr","smc"}<=ids
                research=post(o,ai_url,body)
                assert "studies" not in research
                requested=[dict(id="sma",params=dict(period=2,source="close")),dict(id="sma",params=dict(period=200)),
                           dict(id="vwap"),dict(id="pivots"),dict(id="cpr")]
                studies=post(o,ai_url,dict(body,studies=requested))["studies"]
                assert studies["timestamps_ms"]==[i["start_ms"] for i in research["bars"]]
                assert studies["indicators"][0]["series"]["value"][-1]==170.5
                assert all(item["state"]=="unavailable" for item in studies["indicators"][1:])
                assert all(value is None for value in studies["indicators"][1]["series"]["value"])
                assert post(o,ai_url,dict(body,studies=requested,generation=1))["studies"]["timestamps_ms"]==[]
                post(o,ai_url,dict(body,studies=[dict(id="sma",params=dict(color="red"))]),400)
                post(o,ai_url,dict(body,studies=None),400)
                post(o,ai_url,dict(body,studies=requested,candles=selected[:1]),400)
                post(o,ai_url,dict(body,studies=requested,candles=selected),413)
                post(a,ai_url,dict(body,studies=requested),404)
                key_ai,_=ai_snapshot.call_args.args
                assert key_ai.account==UUID(ga) and key_ai.provider=="groww"
                assert research["quality"]["bars_used"]==20 and research["quality"]["source_age_ms"]==100
                assert research["engines"]["volume"]["state"]=="unavailable"
                assert not research["execution_eligible"] and not research["live_orders_enabled"]
                assert research["bars"][-1]["close"]=="172" and all(x["close"]!="9999" for x in research["bars"])
                assert research["signal"]["state"]=="observed_condition" and research["signal"]["authority"]=="read_only"
                revised=post(o,ai_url,dict(body,timeframe_seconds=60))
                assert revised["engines"]["technical"]["metrics"]["sma20"]!=research["engines"]["technical"]["metrics"]["sma20"]
                assert post(o,ai_url,dict(body,generation=1))["quality"]["reason"]=="chart_generation_changed"
                assert post(o,ai_url,dict(body,anchor_ms=anchor-60000))["quality"]["reason"]=="chart_anchor_changed"
                assert post(o,ai_url,dict(body,instrument=dict(body["instrument"],exchange_token="2886")))["quality"]["reason"]=="different_chart_scope"
                fixture_chart["last_observed_second"]["last_observed_ms"]=stamp-2100
                assert post(o,ai_url,body)["state"]=="stale"
            print("LIVE CHART RESEARCH HTTPS PG PASS: saved-account RLS, exact closed candle timeframe, stale/no fallback and separate signal",flush=True)

            stress_path="/api/workspace/charts/stress"
            post(a,stress_path,{"id":ga},404)
            post(o,stress_path,{"id":ga,"owner_id":"forged"},400)
            stress=post(o,stress_path,{"id":ga})
            assert stress["policy"]=="alert_only" and not stress["execution_eligible"]
            assert not stress["live_orders_enabled"] and stress["source_scope"]=="existing_chart_diagnostic"
            with client() as anonymous:post(anonymous,stress_path,{"id":ga},401)
            import json
            post(a,chart_updates,{"id":ga},404)
            with client() as anonymous:post(anonymous,chart_updates,{"id":ga},401)
            post(o,chart_updates,{"id":ga,"owner_id":"bad"},400)
            # Real DB authorization and session pinning, controlled in-memory
            # observation revisions to test the delta wire protocol.
            original_reader=auth.groww_chart_stream_reader
            def fixture_reader(token,body):
                read=original_reader(token,body)
                first=read()
                assert first["chart"] is not None
                second={**first,"chart":{**first["chart"],"current":{**first["chart"]["current"],"close":"102"}}}
                sequence=iter((first,second))
                return lambda:next(sequence,second)
            with patch.object(auth,"groww_chart_stream_reader",side_effect=fixture_reader) as authorized:
                streamed=o.post(chart_updates,json={"id":ga})
                assert streamed.status_code==200,streamed.text
                assert streamed.headers["content-type"].startswith("application/x-ndjson")
                frames=[json.loads(line) for line in streamed.text.splitlines()]
                assert [frame["kind"] for frame in frames]==["snapshot","current","end"],frames
                assert frames[1]["chart"]["current"]["close"]=="102" and "closed" not in frames[1]["chart"]
                assert "synthetic-issued-token" not in streamed.text
                authorized.assert_called_once()
            post(o,"/api/auth/logout",{})
            post(o,chart_updates,{"id":ga},401)
            post(o,chart_read,{"id":ga},401)
            post(o,"/api/auth/login",{"username":"owner","password":"ci-fixture-password-123"})
            assert post(o,chart_read,{"id":ga})["state"]=="receiving"
            deadline=time.monotonic()+2
            while not post(o,chart_stop,{"id":ga})["stopped"] and time.monotonic()<deadline:time.sleep(.01)
            assert post(o,chart_read,{"id":ga})["chart"] is None
            # Fixed Guardian reconnect uses a failed bounded diagnostic only,
            # with actual PostgreSQL owner/policy guards and fake transport.
            reconnect="/api/workspace/charts/guardian-reconnect"
            controls="/api/admin/guardian/playbook-policy"
            original_deadline=time.monotonic()+30
            def failed_fixture(*args,**kwargs):
                assert args==("synthetic-issued-token","GROWWFIXTURE")
                def fail(_):raise RuntimeError("fixture feed failed")
                fail.recovery_deadline=original_deadline
                return fail
            with patch("pg_workspace.chart_factory",side_effect=failed_fixture) as failed_factory:
                assert post(o,chart_start,chart_body)["started"]
                deadline=time.monotonic()+2
                observed=post(o,chart_read,{"id":ga})
                while observed["state"]!="failed" and time.monotonic()<deadline:
                    time.sleep(.01);observed=post(o,chart_read,{"id":ga})
                assert observed["state"]=="failed"
                post(o,reconnect,{"id":ga},403);post(a,reconnect,{"id":ga},403)
                with client() as anonymous:post(anonymous,reconnect,{"id":ga},401)
                post(o,reconnect,{"id":ga,"exchange_token":"forged"},400)
                for invalid_author in (None,"alice"):
                    stale_guardian_policy("reconnect_feed",invalid_author,o)
                    post(o,reconnect,{"id":ga},403)
                assert failed_factory.call_count==1
            post(o,controls,{"playbook":"reconnect_feed","enabled":True})
            def reconnect_fixture(*args,**kwargs):
                assert kwargs["absolute_deadline"]==original_deadline
                assert 5<=kwargs["seconds"]<=30
                factory=chart_factory_fixture(*args,seconds=120)
                factory.recovery_deadline=original_deadline
                return factory
            with patch("pg_workspace.chart_factory",side_effect=reconnect_fixture) as recovered_factory:
                assert o.post(reconnect,json={"id":ga},headers={"Origin":"https://other.example"}).status_code==403
                recovered=post(o,reconnect,{"id":ga})
                assert recovered["started"] and recovered["max_session_seconds"]<=30 and not recovered["live_orders_enabled"]
                post(o,reconnect,{"id":ga},400)
                recovered_factory.assert_called_once()
            assert any(x["action"]=="reconnect_started" and x["actor"]=="owner" for x in o.get("/api/admin/guardian").json()["action_history"])
            deadline=time.monotonic()+2
            while not post(o,chart_stop,{"id":ga})["stopped"] and time.monotonic()<deadline:time.sleep(.01)
            post(o,reconnect,{"id":ga},400) # explicit stop cannot be resurrected
            post(o,controls,{"playbook":"reconnect_feed","enabled":False})
            print("GUARDIAN BOUNDED CHART RECONNECT PASS: real owner and current-author policy, stale enables denied, exact original deadline, one attempt, explicit stop fenced",flush=True)
            assert post(o,chart_start,chart_body)["started"]
            post(o,"/api/auth/logout-all",{})
            post(o,"/api/auth/login",{"username":"owner","password":"ci-fixture-password-123"})
            assert post(o,chart_read,{"id":ga})["chart"] is None
            assert post(o,chart_start,chart_body,400)["error"]=="connect_saved_broker_first"
            with auth.workspace(o.cookies[COOKIE]) as (c, owner):
                assert c.execute(text("SELECT groww_session FROM gb_private.broker_credentials WHERE account_id=:i"),
                                 {"i": ga}).scalar_one() is None
        with patch("pg_workspace.totp_code",return_value="012345"),patch("pg_workspace.kotak_open_read_session",side_effect=lambda *args:("https://cis.kotaksecurities.com",{"Auth":"synthetic-session"},{**report(),"complete":True})) as opened:
            post(a,connect,{"id":ka},404)
            r=post(o,connect,{"id":ka})
            assert r["status"]=="connected_read_only" and not r["account_verified"] and r["refresh_available"]
            opened.assert_called_once_with("kotak-fixture-key","+919000000000","KOTAKFIXTURE","012345","654321")
            assert seed not in str(r) and "654321" not in str(r)
            retained=post(o,connect,{"id":ka})
            assert retained["status"]=="session_retained" and retained["remaining_seconds"]==900
            assert not retained["account_verified"] and not retained["execution_eligible"]
            assert "synthetic-session" not in str(retained)
            post(o,"/api/auth/logout",{})
            post(o,connect,{"id":ka},401)
            post(o,"/api/auth/login",{"username":"owner","password":"ci-fixture-password-123"})
            retained=post(o,connect,{"id":ka})
            assert retained["status"]=="session_retained" and retained["refresh_available"]
            opened.assert_called_once()
            with patch("pg_workspace.kotak_refresh_read_session",side_effect=lambda *args:{**report(),"complete":True}) as fetch:
                post(o,refresh,{"id":ka},429)
                kotak_seconds[0]+=31
                assert post(o,refresh,{"id":ka})["refresh_available"]
                fetch.assert_called_once()
            assert post(o,stop,{"id":ka})["ok"]
            post(o,refresh,{"id":ka},400)
            assert post(o,connect,{"id":ka})["status"]=="connected_read_only"
            assert opened.call_count==2
            kotak_seconds[0]+=900
            post(a,refresh,{"id":ka},404)
            assert opened.call_count==2
            renewed=post(o,refresh,{"id":ka})
            assert renewed["session_renewed"] is True and renewed["refresh_available"]
            assert opened.call_count==3
            post(o,refresh,{"id":ka},429)
            assert opened.call_count==3
            kotak_seconds[0]+=900
            assert post(o,stop,{"id":ka})["ok"]
            post(o,refresh,{"id":ka},400)
            assert opened.call_count==3
            assert post(o,connect,{"id":ka})["status"]=="connected_read_only"
            assert opened.call_count==4
            kotak_seconds[0]+=1020
            post(o,refresh,{"id":ka},400)
            assert opened.call_count==4
            assert post(o,connect,{"id":ka})["status"]=="connected_read_only"
            assert opened.call_count==5
            post(o,"/api/auth/logout-all",{})
            post(o,"/api/auth/login",{"username":"owner","password":"ci-fixture-password-123"})
            assert post(o,connect,{"id":ka})["status"]=="connected_read_only"
            assert opened.call_count==6
        # Groww survives a new runtime; Kotak must establish a new read session.
        groww_time=datetime(2026,12,3,4,0,tzinfo=timezone.utc)
        fresh = PgIdentity(pools["identity"], pools["workspace"], pools["account"], load_key(directory))
        fresh.groww_sessions.clock = lambda: groww_time
        fresh_app = create_app(None, origin, auth=fresh)
        from contextlib import ExitStack
        with ExitStack() as stack:
            new = stack.enter_context(TestClient(fresh_app, base_url=origin, headers={"Origin": origin}))
            new.cookies.update(o.cookies)
            groww = stack.enter_context(patch("pg_workspace.groww_saved_fetch_once", return_value=(
                {**groww_report(), "complete": True}, "synthetic-issued-token",
                int((groww_time + timedelta(hours=2)).timestamp()) * 1000)))
            kotak = stack.enter_context(patch("pg_workspace.kotak_open_read_session", return_value=(
                "https://cis.kotaksecurities.com", {"Auth": "synthetic-session"}, {**report(), "complete": True})))
            assert post(o, connect, {"id": ga})["status"] == "connected_read_only"
            for account_id in (ga, ka):
                assert post(o, connect, {"id": account_id})["status"] == "session_retained"
                expected = "session_retained" if account_id == ga else "connected_read_only"
                assert post(new, connect, {"id": account_id})["status"] == expected
            post(new, "/api/auth/logout", {})
            post(new, "/api/auth/login", {"username": "owner", "password": "ci-fixture-password-123"})
            for account_id in (ga, ka):
                assert post(new, connect, {"id": account_id})["status"] == "session_retained"
            groww.assert_called_once()
            assert groww.call_args.args[2] is None
            with fresh.workspace(new.cookies[COOKIE]) as (c, owner):
                blob = c.execute(text("SELECT groww_session FROM gb_private.broker_credentials WHERE account_id=:i"),
                                 {"i": ga}).scalar_one()
                assert blob and b"synthetic-issued-token" not in bytes(blob)
            assert post(new, gp, {"id": ga})["account_ucc_matched"]
            assert groww.call_args.args[2] == "synthetic-issued-token"
            def market_factory_fixture(*args,**kwargs):
                assert kwargs["seconds"]==7200
                return chart_factory_fixture(*args,seconds=120)
            with patch("pg_workspace.market_chart_factory",side_effect=market_factory_fixture) as market_factory:
                started=post(new,market_start,chart_body)
                assert started["started"] and started["mode"]=="market_window_observation"
                assert started["max_session_seconds"]==7200 and not started["execution_eligible"]
                assert post(new,chart_read,{"id":ga})["mode"]=="market_window_observation"
                with patch("pg_workspace.chart_factory",side_effect=chart_factory_fixture):
                    post(new,chart_start,chart_body,400)
                market_factory.assert_called_once()
                deadline=time.monotonic()+2
                while not post(new,chart_stop,{"id":ga})["stopped"] and time.monotonic()<deadline:time.sleep(.01)
                assert post(new,chart_read,{"id":ga})["chart"] is None
            probe_path="/api/workspace/paper/feed-probe"
            route=post(new,routing,{"data_mode":"own","data_account_id":ga,"backup_account_id":None,
                "execution_account_id":ka,"revision":0})
            probe_body=dict(id=ga,routing_revision=route["revision"],exchange="NSE",
                spot_symbol="NIFTY",spot_token="26000",min_dte=0)
            with patch("pg_workspace.groww_paper_probe_once",return_value={
                "provider":"groww","mode":"read_only_paper_probe","spot_ready":True,"option_ready":True}) as probe:
                with client() as anonymous:post(anonymous,probe_path,probe_body,401)
                post(a,probe_path,probe_body,400)
                post(new,probe_path,{**probe_body,"routing_revision":route["revision"]+1},400)
                post(new,probe_path,{**probe_body,"id":ka},400)
                probe.assert_not_called()
                checked=post(new,probe_path,probe_body)
                assert checked["data_account_id"]==ga and checked["spot_ready"]
                assert checked["route_binding"]["execution_account_id"]==ka
                assert checked["route_binding"]["providers"]=={"data_account_id":"groww","execution_account_id":"kotak"}
                assert not checked["paper_ready"] and not checked["execution_eligible"] and not checked["live_orders_enabled"]
                assert "synthetic-issued-token" not in str(checked)
                from unittest.mock import ANY
                probe.assert_called_once_with("synthetic-issued-token","GROWWFIXTURE","NSE","NIFTY","26000",groww_time,0,
                                              credential_reader=ANY)
                assert probe.call_args.kwargs["credential_reader"]()==("synthetic-issued-token","GROWWFIXTURE")
                alternate=post(new,routing,{"data_mode":"own","data_account_id":ka,"backup_account_id":ga,
                    "execution_account_id":ga,"revision":route["revision"]})
                blocked=post(new,probe_path,{**probe_body,"id":ka,"routing_revision":alternate["revision"]},400)
                assert blocked["error"]=="paper_feed_probe_unsupported"
                probe.assert_called_once()
                # Backup is checked only by an explicit selection. Execution remains unchanged.
                body2={**probe_body,"routing_revision":alternate["revision"],"source_role":"backup"}
                check=post(new,probe_path,body2)
                assert check["route_binding"]["source_role"]=="backup"
                assert check["route_binding"]["execution_account_id"]==ga
                override={"data_account_id":ga,"backup_account_id":ka,"execution_account_id":ka}
                body3={**probe_body,"routing_revision":alternate["revision"],"route_override":override}
                check=post(new,probe_path,body3)
                assert check["route_binding"]["scope"]=="temporary_override"
                assert check["route_binding"]["execution_account_id"]==ka
                assert new.get(routing).json()==alternate
                count=probe.call_count
                post(new,probe_path,{**body3,"route_override":{**override,"execution_account_id":mid}},404)
                post(new,probe_path,{**body3,"route_override":{**override,"backup_account_id":ga}},400)
                post(new,probe_path,{**body3,"source_role":"automatic"},400)
                assert probe.call_count==count
                def changed_route(*args,**kwargs):
                    post(new,routing,{**override,"data_mode":"own","revision":alternate["revision"]})
                    return {"spot_ready":True}
                probe.side_effect=changed_route
                assert post(new,probe_path,body3,400)["error"]=="stale_or_missing"
            # The actual GrowwPaperFeed consumed by the Builder now accepts
            # PostgreSQL-bound credentials, without using local profile files.
            # Mock only public catalog and broker transport, not the vault/owner DB.
            from test_groww_builder_feed import catalog,Session
            from groww_paper_candles import EPOCH,bounds
            from desk_auth import Denied
            current=new.get(routing).json()
            worker_body={"id":ga,"routing_revision":current["revision"]}
            try:
                fresh.bind_paper_worker_feed(a.cookies[COOKIE],worker_body)
                raise AssertionError("cross-owner worker binding")
            except Denied:pass
            binding,feed=fresh.bind_paper_worker_feed(new.cookies[COOKIE],worker_body)
            assert binding["execution_account_id"]==ka and not binding["live_orders_enabled"]
            assert "synthetic-issued-token" not in str(binding)
            feed.catalog_loader=catalog;feed.session_factory=Session;feed.pause=lambda _:None
            minute=int((datetime(2026,12,3,9,17)-EPOCH).total_seconds()/60)
            feed.set_minute(minute);feed.contracts("NSE_INDEX|Nifty 50")
            def candles(session,token,**kw):
                assert token=="synthetic-issued-token"
                lo,hi=bounds(kw["now"])
                first=int((lo-EPOCH).total_seconds()/60)
                count=int((hi-lo).total_seconds()/60)
                return {"rows":[(first+i,24000,24001,23999,24000,10) for i in range(count)],"missing_minutes":0}
            # Launch the actual existing Builder supervisor with the same real
            # PostgreSQL authority. Only broker transport and clock are fixtures.
            import sys
            from pathlib import Path
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
            import algo_builder as gb
            from uuid import uuid4
            D=gb.Data()
            previous=minute//1440-1
            D.t=gb.np.arange(previous*1440+555,previous*1440+930,dtype="int64")
            D.o=D.h=D.l=D.c=gb.np.full(len(D.t),24000.0)
            D.v=gb.np.full(len(D.t),10.0)
            D._bars,D._cache={},{}
            D.opt,D.exp_lot,D.exp_range,D.strikes={}, {}, {}, {}
            D.expiries=[]
            gb._spot_finish(D,lambda *args:None,view=True)
            D.base=1
            strategy_id=str(uuid4())
            settings={"general":{"tf":1,"sqoff":"09:17","capital":110000},"ind":{},"cases":[]}
            # Explicit template selection, not a resumed historical session.
            source_id=uuid4()
            import json
            snapshot={"records":{"strategies":[{"strategy_id":strategy_id,"name":"CHART-FIXTURE",
                 "inst":"N50","deleted_at":None,"settings_json":json.dumps(settings)}]}}
            with fresh.workspace(new.cookies[COOKIE]) as (c,owner):
                c.execute(text("""INSERT INTO gb_private.legacy_imports(source_id,legacy_user,owner_id,snapshot_hash,payload)
                    VALUES(:s,'ci-paper',:u,:h,'{}'::jsonb)"""),{"s":source_id,"u":owner,"h":"a"*64})
                c.execute(text("""INSERT INTO gb_private.legacy_history(source_id,legacy_user,owner_id,category,snapshot_hash,payload)
                    VALUES(:s,'ci-paper',:u,'app_history',:h,CAST(:p AS jsonb))"""),
                    {"s":source_id,"u":owner,"h":"b"*64,"p":json.dumps(snapshot)})
            start_path="/api/workspace/trading/start"
            start_body={"source_id":str(source_id),"strategy_id":strategy_id,"snapshot_hash":"b"*64,"route":worker_body}
            assert not a.get("/api/workspace/trading/templates").json()["items"] or all(
                t["source_id"]!=str(source_id) for t in a.get("/api/workspace/trading/templates").json()["items"])
            post(a,start_path,start_body,404)
            post(new,start_path,{**start_body,"snapshot_hash":"c"*64},404)
            post(new,start_path,{**start_body,"execution_mode":"live"},400)
            post(new,start_path,start_body,404)
            archive_body={k:v for k,v in start_body.items() if k!="route"}
            post(a,"/api/workspace/strategies/adopt",archive_body,404)
            adopted=post(new,"/api/workspace/strategies/adopt",archive_body)
            assert post(new,"/api/workspace/strategies/adopt",archive_body)==adopted
            # Desk saves each revision as its own immutable strategy ID. The
            # later B snapshot must never replace A, even under the same owner.
            latest_settings={**settings,"general":{**settings["general"],"capital":220000}}
            latest=post(new,"/api/workspace/strategies/save",{"name":"CHART-FIXTURE B","instrument":"N50","settings":latest_settings})
            assert latest["snapshot_hash"]!=adopted["snapshot_hash"]
            assert new.get("/api/workspace/strategies").json()["items"][0]["strategy_id"]==latest["strategy_id"]
            start_body={k:adopted[k] for k in ("source_id","strategy_id","snapshot_hash")}
            start_body["route"]=worker_body
            before_invalid=new.get("/api/workspace/trading/runs").json()["items"]
            post(new,start_path,{**start_body,"snapshot_hash":latest["snapshot_hash"]},404)
            post(new,start_path,{**start_body,"source_id":latest["strategy_id"]},404)
            post(new,start_path,{k:v for k,v in start_body.items() if k!="snapshot_hash"},400)
            post(a,start_path,start_body,404)
            assert new.get("/api/workspace/trading/runs").json()["items"]==before_invalid
            post(new,start_path,start_body,400)
            assert not new.get("/api/workspace/trading/templates").json()["warmup_configured"]
            from test_live_http_disabled_pg import exercise_disabled_live_http
            exercise_disabled_live_http(fresh,new,start_body,alice_id,origin)
            with patch("groww_builder_feed.verify_account",return_value="synthetic-issued-token"), \
                 patch("groww_builder_feed._fetch_verified",side_effect=candles):
                # Use a fixture transport explicitly on the authenticated feed.
                original_bind=fresh._bind_paper_worker
                def fixture_bind(*args,**kw):
                    owner,route,actual=original_bind(*args,**kw)
                    actual.catalog_loader=catalog
                    actual.session_factory=Session
                    actual.pause=lambda _:None
                    # Different synthetic scenarios reuse the same test clock.
                    actual.minute_cache=None
                    return owner,route,actual
                from uuid import uuid5
                expected_strategy=adopted['strategy_id']
                # Archive after the initial selection but before checkpoint
                # insertion. The second transactional gate must reject it.
                raced=post(new,"/api/workspace/strategies/save",{"name":"ARCHIVE-RACE","instrument":"N50","settings":settings})
                raced_body={k:raced[k] for k in ("source_id","strategy_id","snapshot_hash")}
                raced_body["route"]=worker_body
                def archive_during_warmup(inst):
                    with fresh.workspace(new.cookies[COOKIE]) as (c,owner):
                        from gb_backend.strategy.pg_strategy_library import archive
                        archive(c,owner,raced["strategy_id"],1)
                    return gb,D
                actual_start=fresh.start_bound_paper_run
                fresh.paper_warmup=archive_during_warmup
                before_runs=new.get("/api/workspace/trading/runs").json()["items"]
                def race_start(*args,**kwargs):
                    return actual_start(*args,**kwargs,band=0,clock=lambda:(minute,59),sleeper=lambda _:None)
                with patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind), \
                     patch.object(fresh,"start_bound_paper_run",side_effect=race_start):
                    post(new,start_path,raced_body,404)
                assert new.get("/api/workspace/trading/runs").json()["items"]==before_runs
                fresh.paper_warmup=lambda inst:(gb,D)
                preflight="/api/workspace/trading/paper/preflight"
                template={k:start_body[k] for k in ("source_id","strategy_id","snapshot_hash")}
                post(a,preflight,template,404)
                preview=post(new,preflight,template)
                assert preview["route"]==worker_body
                assert preview["strategy_id"]==template["strategy_id"] and preview["snapshot_hash"]==template["snapshot_hash"]
                assert preview["execution_mode"]=="paper" and preview["feed_sampled"] is False
                assert preview["execution_eligible"] is False and preview["live_orders_enabled"] is False
                assert new.get("/api/workspace/trading/runs").json()["items"]==before_runs
                def timed_start(*args,**kwargs):
                    return actual_start(*args,**kwargs,band=0,clock=lambda:(minute,59),sleeper=lambda _:None)
                with patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind), \
                     patch.object(fresh,"start_bound_paper_run",side_effect=timed_start):
                    started=post(new,start_path,start_body)
                del fresh.paper_warmup
                matches=[s for (u,r),s in gb.REPLAY_SLOTS.items() if r==started["run_id"]]
                assert len(matches)==1
                matches[0]["thread"].join(10)
                assert not matches[0]["thread"].is_alive()
                saved=fresh.bound_paper_run(new.cookies[COOKIE],started["run_id"])
                assert saved["checkpoint_status"]=="done",saved
                assert saved["snapshot"]["now"]==minute and saved["snapshot"]["execution_mode"]=="paper"
                assert saved["snapshot"]["saved_strategy_revision"]==adopted["snapshot_hash"]
                assert saved["snapshot"]["settings"]["general"]["capital"]==110000
                assert matches[0]["sess"]["settings"]["general"]["capital"]==110000
                assert saved["snapshot"]["strategy_id"]==expected_strategy and saved["version"]>=2
                print("PAPER REVISION PASS: Desk selected A after B, actual worker and persisted receipt A, wrong/foreign/missing/ambiguous revision denied before run",flush=True)
                post(new,"/api/workspace/strategies/archive",{"strategy_id":latest["strategy_id"],"visibility_revision":latest["visibility_revision"]})
                assert saved["snapshot"]["feed_binding"]["route"]["execution_account_id"]==ka
                assert "synthetic-issued-token" not in str(saved) and not saved["live_orders_enabled"]
                runs="/api/workspace/trading/runs"
                cp="/api/workspace/trading/chart"
                assert any(x["run_id"]==started["run_id"] for x in new.get(runs).json()["items"])
                chart=post(new,cp,{"run_id":started["run_id"]})
                assert chart["run_id"]==started["run_id"] and chart["execution_mode"]=="paper"
                assert chart["instrument"]=="N50" and chart["route_binding"]["execution_account_id"]==ka
                assert len(chart["bars"])==2 and chart["bars"][0]["close"]==24000
                assert saved["snapshot"]["chart_spot"]["exchange_token"]=="26000"
                run_stream="/api/workspace/trading/stream/"
                rb={"run_id":started["run_id"]}
                def run_factory(*args,**kwargs):
                    assert args==("synthetic-issued-token","GROWWFIXTURE")
                    def open_feed(inbox):
                        class ExactFeed:
                            def subscribe_ltp(self,instruments,on_data_received):
                                assert instruments==[{"exchange":"NSE","segment":"CASH","exchange_token":"26000"}]
                                self.callback=on_data_received
                            def get_ltp(self):return self.data
                        f=ExactFeed();inbox.subscribe(f)
                        stamp=time.time_ns()//1000000
                        f.data={"ltp":{"NSE":{"CASH":{"26000":{"tsInMillis":stamp,"ltp":24001}}}}}
                        f.callback(None)
                        return lambda:None
                    return open_feed
                with patch("pg_workspace.market_chart_factory",side_effect=run_factory) as factory:
                    post(a,run_stream+"start",rb,404)
                    post(a,run_stream+"read",rb,404)
                    post(new,run_stream+"start",{**rb,"exchange_token":"2885"},400)
                    factory.assert_not_called()
                    assert post(new,run_stream+"start",rb)["started"]
                    deadline=time.monotonic()+1.5
                    observed=post(new,run_stream+"read",rb)
                    while not observed["chart"] and time.monotonic()<deadline:
                        time.sleep(.01);observed=post(new,run_stream+"read",rb)
                    assert observed["mode"]=="strategy_run_observation" and observed["run_id"]==rb["run_id"]
                    assert observed["chart"]["current"]["interval_ms"]==60000
                    assert observed["chart"]["last_observed_second"]["interval_ms"]==1000
                    assert observed["chart"]["current"]["close"]=="24001"
                    assert observed["data_account_id"]==ga and not observed["execution_eligible"]
                    stress=observed["stress_review"]
                    assert stress["reason"]=="unverified_execution_route" and stress["authority"]=="read_only"
                    assert stress["execution_account_id"]==ka and not stress["blockers"]
                    fresh.save_stress_policy(new.cookies[COOKIE],{"id":ka,"mode":"block_new_orders","authorized":True})
                    protected=post(new,run_stream+"read",rb)["stress_review"]
                    assert protected["blockers"]==["stress_evidence_unavailable"]
                    fresh.save_stress_policy(new.cookies[COOKIE],{"id":ka,"mode":"alert_only","authorized":False})

                    assert post(new,chart_read,{"id":ga})["chart"] is None
                    post(a,run_stream+"stop",rb,404)
                    deadline=time.monotonic()+2
                    while not post(new,run_stream+"stop",rb)["stopped"] and time.monotonic()<deadline:time.sleep(.01)
                    assert post(new,run_stream+"read",rb)["chart"] is None
                assert chart["markers"]==[] and chart["source"]=="checkpoint_completed_spot"
                assert not chart["live_orders_enabled"] and "synthetic-issued-token" not in str(chart)
                alice_runs=a.get(runs).json()["items"]
                assert {x["run_id"] for x in alice_runs}=={str(diag_run),str(errors_run)}
                assert all(x["execution_mode"]=="live" for x in alice_runs)
                post(a,cp,{"run_id":started["run_id"]},404)
                post(new,cp,{"run_id":started["run_id"],"owner_id":"forged"},400)
                try:
                    fresh.bound_paper_run(a.cookies[COOKIE],started["run_id"])
                    raise AssertionError("cross-owner checkpoint read")
                except Denied:pass
                # Start four independently checkpointed Paper workers under the
                # same owner. Stop one without affecting the other three.
                from threading import Event
                concurrent=[]
                try:
                    with patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind):
                        for index in range(4):
                            arrived,finish=Event(),Event()
                            def wait(_a,arrived=arrived,finish=finish):
                                arrived.set();finish.wait(60)
                            result=fresh.start_bound_paper_run(new.cookies[COOKIE],worker_body,
                                engine=gb,dataset=D,instrument="N50",strategy_id=adopted["strategy_id"],snapshot_hash=adopted["snapshot_hash"],
                                name="CONCURRENT-"+str(index),band=0,clock=lambda:(minute-3,59),sleeper=wait)
                            ident=result["run_id"]
                            lane=next(s for (u,r),s in gb.REPLAY_SLOTS.items() if r==ident)
                            concurrent.append((ident,finish,lane))
                            assert arrived.wait(5)
                        capacity=new.get(runs).json()["paper_capacity"]
                        assert capacity==dict(active=4,limit=4,available=0),capacity
                        # Check real SQL round-robin selection without
                        # disturbing worker heartbeats: the timestamp edits
                        # remain inside an explicitly rolled-back savepoint.
                        from gb_backend.strategy.pg_paper_checkpoints import next_expired_paper_run
                        from datetime import date,timedelta
                        from uuid import UUID
                        with fresh.workspace(new.cookies[COOKIE]) as (c,owner):
                            save=c.begin_nested()
                            try:
                                day=date(1970,1,1)+timedelta(days=(minute-3)//1440)
                                ids=sorted(UUID(x[0]) for x in concurrent)
                                for ident in ids:
                                    c.execute(text("UPDATE gb_private.strategy_runs SET updated_at=clock_timestamp()-interval '4 minutes' WHERE owner_id=:u AND run_id=:r"),{"u":owner,"r":ident})
                                chosen=None
                                for expected in ids+[ids[0]]:
                                    item=next_expired_paper_run(c,owner,day,chosen)
                                    assert item["run_id"]==expected,item
                                    chosen=item["run_id"]
                                assert next_expired_paper_run(c,owner,day+timedelta(days=1)) is None
                            finally:save.rollback()
                        try:fresh.start_bound_paper_run(new.cookies[COOKIE],worker_body,
                            engine=gb,dataset=D,instrument="N50",strategy_id=adopted["strategy_id"],snapshot_hash=adopted["snapshot_hash"],
                            name="OVER-CAP",band=0,clock=lambda:(minute-3,59))
                        except ValueError:pass
                        else:raise AssertionError("fifth Paper worker accepted")
                    ident,finish,lane=concurrent[0]
                    path="/api/workspace/trading/paper/stop"
                    post(a,path,{"run_id":ident},404)
                    stop_receipt=post(new,path,{"run_id":ident})
                    assert stop_receipt["execution_mode"]=="paper" and stop_receipt["live_orders_enabled"] is False
                    assert stop_receipt["stop_requested"] is True and stop_receipt["worker_acknowledged"] is False
                    finish.set();lane["thread"].join(10)
                    assert fresh.bound_paper_run(new.cookies[COOKIE],ident)["checkpoint_status"]=="stopped"
                    assert all(x[2]["thread"].is_alive() for x in concurrent[1:])
                    assert new.get(runs).json()["paper_capacity"]["available"]==1
                finally:
                    for ident,finish,lane in concurrent:
                        post(new,"/api/workspace/trading/stop",{"run_id":ident})
                        finish.set();lane["thread"].join(10)
                assert new.get(runs).json()["paper_capacity"]["active"]==0
                # Exercise a real second supervisor run waiting for market open.
                # The stop request is persisted via HTTP and observed by the worker.
                from threading import Event
                waiting,release=Event(),Event()
                def wait_before_open(_):
                    waiting.set()
                    release.wait(10)
                with patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind):
                    stopped=fresh.start_bound_paper_run(new.cookies[COOKIE],worker_body,
                        engine=gb,dataset=D,instrument="N50",strategy_id=adopted["strategy_id"],snapshot_hash=adopted["snapshot_hash"],
                        name="STOP-FIXTURE",band=0,clock=lambda:(minute-3,59),sleeper=wait_before_open)
                sid=stopped["run_id"]
                stop_path="/api/workspace/trading/stop"
                slot=next(s for (u,r),s in gb.REPLAY_SLOTS.items() if r==sid)
                try:
                    assert waiting.wait(5)
                    # Simulate process shutdown without finalizing the durable run.
                    recover_path="/api/workspace/trading/recover"
                    interrupt_path="/api/workspace/trading/interrupt"
                    initial=fresh.bound_paper_run(new.cookies[COOKIE],sid)
                    body={"run_id":sid,"version":initial["version"]}
                    post(new,recover_path,body,400)
                    post(new,interrupt_path,body,400)
                    slot.update(shutdown=True,stop=True)
                    release.set();slot["thread"].join(10)
                    assert not slot["thread"].is_alive()
                    with fresh.workspace(new.cookies[COOKIE]) as (c,owner):
                        c.execute(text("UPDATE gb_private.strategy_runs SET updated_at=clock_timestamp()-interval '4 minutes' WHERE run_id=:r"),{"r":sid})
                    assert next(x for x in new.get(runs).json()["items"] if x["run_id"]==sid)["recovery_candidate"]
                    post(a,recover_path,body,404)
                    post(a,interrupt_path,body,404)
                    post(new,recover_path,{**body,"version":body["version"]+1},400)
                    waiting.clear();release.clear()
                    fresh.paper_warmup=lambda inst:(gb,D)
                    from gb_backend.strategy.pg_paper_checkpoints import next_expired_paper_run
                    from gb_backend.execution.live_reconciliation import LiveReconciliation
                    from groww_paper_candles import IST
                    from datetime import datetime,date,timedelta
                    from uuid import UUID
                    with fresh.workspace(new.cookies[COOKIE]) as (c,owner):
                        day=date(1970,1,1)+timedelta(days=minute//1440)
                        assert next_expired_paper_run(c,owner,day)==dict(run_id=UUID(sid),version=body["version"])
                        assert next_expired_paper_run(c,owner,day+timedelta(days=1)) is None
                    from gb_backend.workspace.trading import GrowwPaperFeed as OriginalFeed
                    def fixture_feed(*args,**kw):
                        actual=OriginalFeed(*args,**kw)
                        actual.catalog_loader=catalog
                        actual.session_factory=Session
                        actual.pause=lambda _:None
                        actual.minute_cache=None
                        return actual
                    actual_recover=fresh.recover_saved_paper_run
                    def timed_recover(*args):
                        return actual_recover(*args,clock=lambda:(minute-3,59),sleeper=wait_before_open)
                    supervisor=LiveReconciliation(fresh,reconcile_live=False,recover_paper=True,
                        owner_page=lambda after:[owner] if after is None else [],
                        clock=lambda:datetime.combine(day,datetime.min.time(),tzinfo=IST))
                    with patch("gb_backend.workspace.trading.GrowwPaperFeed",side_effect=fixture_feed), \
                         patch.object(fresh,"recover_saved_paper_run",side_effect=timed_recover):
                        assert supervisor.paper_cycle()=="recovered"
                        assert waiting.wait(5)
                        post(new,recover_path,body,400)
                        post(new,interrupt_path,body,400)
                        assert supervisor.paper_cycle()=="idle"
                    del fresh.paper_warmup
                    assert fresh.bound_paper_run(new.cookies[COOKIE],sid)["version"]==body["version"]+1
                    assert not next(x for x in new.get(runs).json()["items"] if x["run_id"]==sid)["recovery_candidate"]
                    post(a,stop_path,{"run_id":sid},404)
                    post(new,stop_path,{"run_id":sid,"owner_id":"forged"},400)
                    requested=post(new,stop_path,{"run_id":sid})
                    assert requested["stop_requested"] and not requested["worker_acknowledged"]
                    assert post(new,stop_path,{"run_id":sid})==requested
                    assert fresh.bound_paper_run(new.cookies[COOKIE],sid)["checkpoint_status"]=="running"
                finally:
                    release.set()
                    slot["thread"].join(10)
                assert not slot["thread"].is_alive()
                final=fresh.bound_paper_run(new.cookies[COOKIE],sid)
                assert final["checkpoint_status"]=="stopped" and final["stop_requested"]
                assert final["snapshot"]["today"]==[] and final["snapshot"]["closed"]==[]
                assert post(new,stop_path,{"run_id":sid})["worker_acknowledged"]
                # Explicit Guardian checkpoint operation is separate from the
                # just-proven regular automatic supervisor recovery above.
                # Use a second orphan, actual CAS/worker, entirely fake feed.
                guarded_path="/api/workspace/trading/guardian-recover"
                guardian_controls="/api/admin/guardian/playbook-policy"
                waiting.clear();release.clear()
                with patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind):
                    guardian_run=fresh.start_bound_paper_run(new.cookies[COOKIE],worker_body,
                        engine=gb,dataset=D,instrument="N50",strategy_id=adopted["strategy_id"],snapshot_hash=adopted["snapshot_hash"],
                        name="GUARDIAN-CHECKPOINT-FIXTURE",band=0,clock=lambda:(minute-3,59),sleeper=wait_before_open)
                gid=guardian_run["run_id"]
                gslot=next(s for (u,r),s in gb.REPLAY_SLOTS.items() if r==gid)
                try:
                    assert waiting.wait(5)
                    orphan=fresh.bound_paper_run(new.cookies[COOKIE],gid)
                    gbody={"run_id":gid,"version":orphan["version"]}
                    gslot.update(shutdown=True,stop=True)
                    release.set();gslot["thread"].join(10)
                    assert not gslot["thread"].is_alive()
                    with fresh.workspace(new.cookies[COOKIE]) as (c,owner):
                        c.execute(text("UPDATE gb_private.strategy_runs SET updated_at=clock_timestamp()-interval '4 minutes' WHERE run_id=:r"),{"r":gid})
                    with patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind) as binder:
                        post(new,guarded_path,gbody,403) # default disabled
                        post(a,guarded_path,gbody,403)
                        post(new,guarded_path,{**gbody,"owner_id":"forged"},400)
                        for invalid_author in (None,"alice"):
                            stale_guardian_policy("recover_checkpoint",invalid_author,new)
                            post(new,guarded_path,gbody,403)
                        binder.assert_not_called()
                    post(new,guardian_controls,{"playbook":"recover_checkpoint","enabled":True})
                    fresh.paper_warmup=lambda inst:(gb,D)
                    actual_guard=fresh.guardian_recover_checkpoint
                    def timed_guard(*args):
                        return actual_guard(*args,clock=lambda:(minute-3,59),sleeper=wait_before_open)
                    def disable_mid_bind(*args,**kwargs):
                        fresh.guardian_playbook_policy(new.cookies[COOKIE],{"playbook":"recover_checkpoint","enabled":False})
                        return fixture_bind(*args,**kwargs)
                    with patch.object(fresh,"guardian_recover_checkpoint",side_effect=timed_guard),                          patch.object(fresh,"_bind_paper_worker",side_effect=disable_mid_bind):
                        post(new,guarded_path,gbody,403)
                    assert fresh.bound_paper_run(new.cookies[COOKIE],gid)["version"]==gbody["version"]
                    post(new,guardian_controls,{"playbook":"recover_checkpoint","enabled":True})
                    waiting.clear();release.clear()
                    with patch.object(fresh,"guardian_recover_checkpoint",side_effect=timed_guard),                          patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind) as binder:
                        post(new,guarded_path,{**gbody,"version":gbody["version"]+1},400)
                        binder.assert_not_called()
                        recovered=post(new,guarded_path,gbody)
                        assert recovered["run_id"]==gid and recovered["execution_mode"]=="paper" and not recovered["live_orders_enabled"]
                        assert waiting.wait(5)
                        post(new,guarded_path,gbody,400) # old version cannot launch duplicate
                    assert fresh.bound_paper_run(new.cookies[COOKIE],gid)["version"]==gbody["version"]+1
                    audit=new.get("/api/admin/guardian").json()["action_history"]
                    assert len([x for x in audit if x["action"]=="checkpoint_claimed"])==1
                    assert gid not in str([x for x in audit if x["action"]=="checkpoint_claimed"])
                    post(new,guardian_controls,{"playbook":"recover_checkpoint","enabled":False})
                    post(new,stop_path,{"run_id":gid})
                finally:
                    release.set();gslot["thread"].join(10)
                    if hasattr(fresh,"paper_warmup"):del fresh.paper_warmup
                assert not gslot["thread"].is_alive()
                assert fresh.bound_paper_run(new.cookies[COOKIE],gid)["checkpoint_status"]=="stopped"
                print("GUARDIAN PAPER CHECKPOINT CLAIM PASS: separate explicit owner scope, default closed, late disable fenced, exact CAS, duplicate denied, redacted audit",flush=True)
                # Existing evaluator and supervisor; synthetic completed-minute
                # provider transport, real PostgreSQL execution journal.
                live_settings={"general":{"tf":1,"sqoff":"09:19","win_from":"09:15",
                    "win_to":"09:18","max_trades":1,"lots":1},"cases":[{"name":"Time",
                    "trigger":"time","entry_time":"09:16","entry":[],"exit":[],"time_stop":1,
                    "sl":{"mode":"none"},"tp":{"mode":"none"}}]}
                def execution_candles(session,token,**kw):
                    result=candles(session,token,**kw)
                    if kw["segment"]=="FNO":
                        result["rows"]=[(r[0],100,101,99,100,1000) for r in result["rows"]]
                    return result
                def launch_execution(name,settings=None):
                    item=post(new,library+"/save",dict(name=name,instrument="N50",settings={"ind":{},**(settings or live_settings)}))
                    tick=[minute-2]
                    def advance(_):tick[0]+=1
                    with patch.object(fresh,"_bind_paper_worker",side_effect=fixture_bind), \
                         patch("groww_builder_feed._fetch_verified",side_effect=execution_candles):
                        started=fresh.start_bound_paper_run(new.cookies[COOKIE],worker_body,
                            engine=gb,dataset=D,instrument="N50",strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],
                            name=name,band=0,clock=lambda:(tick[0],59),sleeper=advance)
                        thread=next(s["thread"] for (u,r),s in gb.REPLAY_SLOTS.items() if r==started["run_id"])
                        thread.join(10)
                        assert not thread.is_alive()
                    post(new,library+"/archive",{"strategy_id":item["strategy_id"],"visibility_revision":1})
                    run=fresh.bound_paper_run(new.cookies[COOKIE],started["run_id"])
                    assert run["snapshot"]["saved_strategy_revision"]==item["snapshot_hash"]
                    return run
                post(new,limits,{"id":ka,"max_quantity":130,"max_gross":"100000"})
                executed=launch_execution("EXECUTION-FIXTURE")
                es=executed["snapshot"]
                assert executed["checkpoint_status"]=="done",executed
                assert len(es["closed"])==1 and es["execution_evidence"]["committed_orders"]==2,executed
                with fresh.workspace(new.cookies[COOKIE]) as (c,u):
                    events=c.execute(text("""SELECT i.side,i.quantity,i.contract_identity,i.model_event,e.state
                        FROM gb_private.order_intents i JOIN gb_private.order_execution_events e
                        USING(owner_id,request_id) WHERE i.strategy_run_id=:r AND e.version=1
                        ORDER BY i.model_event->>'phase'"""),{"r":UUID(es["id"])}).mappings().all()
                    assert len(events)==2 and [e["side"] for e in events]==["buy","sell"]
                    assert all(e["quantity"]==65 and e["contract_identity"]["exchange_token"]=="100"
                        and e["state"]["state"]=="simulated_filled" for e in events)
                basket_settings={**live_settings,"cases":[{**live_settings["cases"][0],
                    "name":"CE-PE","legs":[{"action":"SELL","opt":typ,"strike":{"mode":"offset","off":0},
                                           "sl":{"mode":"none"},"tp":{"mode":"none"}}
                                          for typ in ("CE","PE")]}]}
                basket=launch_execution("BASKET-FIXTURE",basket_settings)
                bs=basket["snapshot"]
                assert basket["checkpoint_status"]=="done",basket
                assert len(bs["closed"])==1 and bs["closed"][0]["basket"],basket
                assert bs["execution_evidence"]["committed_orders"]==4,basket
                with fresh.workspace(new.cookies[COOKIE]) as (c,u):
                    records=c.execute(text("""SELECT i.contract_identity,i.side,e.state
                        FROM gb_private.order_intents i JOIN gb_private.order_execution_events e
                        USING(owner_id,request_id) WHERE i.strategy_run_id=:r AND e.version=1"""),
                        {"r":UUID(bs["id"])}).mappings().all()
                    assert len(records)==4
                    assert {(r["contract_identity"]["option_type"],r["side"]) for r in records}=={
                        ("CE","sell"),("PE","sell"),("CE","buy"),("PE","buy")}
                basket_chart=post(new,"/api/workspace/trading/chart",{"run_id":bs["id"]})
                assert len(basket_chart["markers"])==4,basket_chart
                assert basket_chart["execution_evidence"]["open_legs"]==[]
                post(new,limits,{"id":ka,"max_quantity":1,"max_gross":"100000"})
                blocked=launch_execution("RISK-FIXTURE",basket_settings)
                assert blocked["checkpoint_status"]=="interrupted",blocked
                assert not blocked["snapshot"]["today"] and not blocked["snapshot"]["closed"]
                with fresh.workspace(new.cookies[COOKIE]) as (c,u):
                    assert c.execute(text("SELECT count(*) FROM gb_private.order_intents WHERE strategy_run_id=:r"),
                        {"r":UUID(blocked["snapshot"]["id"])}).scalar_one()==0
                post(new,limits,{"id":ka,"max_quantity":10,"max_gross":"1000"})
            # This suite deliberately performs many logins. Give this new
            # regression its own quota in the disposable CI database, as the
            # runtime runner does between suites. Never change production limits.
            import hashlib
            with fresh.identity.transaction() as c:
                for name in (b"user:owner",b"source:testclient"):
                    c.execute(text("DELETE FROM gb_identity.attempts WHERE key=:k"),
                              {"k":hashlib.sha256(name).hexdigest()})
            # Authenticate a separate browser, not a copy of new's session cookie.
            old_cookie=new.cookies[COOKIE]
            post(o,"/api/auth/login",{"username":"owner","password":"ci-fixture-password-123"})
            assert o.cookies[COOKIE]!=old_cookie
            with patch("groww_builder_feed.verify_account",return_value="synthetic-issued-token") as verify, \
                 patch("groww_builder_feed._fetch_verified",side_effect=candles) as candle:
                # The browser token can expire/revoke without killing the
                # server-owned data credential. Explicit logout-all differs.
                post(new,"/api/auth/logout",{})
                assert new.get(routing).status_code==401
                assert len(feed.spot_today("NSE_INDEX|Nifty 50")[1])==2
                assert len(feed.option_today("NSE-FIXTURE-CE")[1])==2
                assert verify.call_count==1 and candle.call_count==2
                # The independently authenticated browser remains authorized
                # after ordinary logout in new, and can revoke all sessions.
                assert o.get(routing).status_code==200
                post(o,"/api/auth/logout-all",{})
                try:feed.option_today("NSE-FIXTURE-PE");raise AssertionError("revoked worker read")
                except ValueError as exc:assert "binding invalidated" in str(exc)
                assert candle.call_count==2
                post(new,"/api/auth/login",{"username":"owner","password":"ci-fixture-password-123"})
                # A later sign-in must not revive the revoked old feed.
                assert not feed.has_token()
            kotak.assert_called_once()
            o.cookies.update(new.cookies)
        post(o,"/api/workspace/brokers/clear",{"id":ga})
        post(o,"/api/workspace/brokers/clear",{"id":ka})
        post(o,connect,{"id":ga},404)
        post(o,connect,{"id":ka},404)
        assert "Groww · Read-only portfolio fetch" in o.get("/").text
        print("GROWW DESK HTTP PASS: assignment, scoped vault, account mismatch, bounded results and revoked credential rejection",flush=True)
    with pools["workspace"]._engine.begin() as c:
        for t in ("manual_holdings","watch_items","broker_credentials"):
            assert c.execute(text("SELECT count(*) FROM gb_private."+t)).scalar_one()==0
        # Controls use a separate private fixture directory and the real owner
        # session; only the process creation and storage facts are simulated.
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        scheduler="/api/admin/data-center/scheduler"
        with TemporaryDirectory() as storage, patch("central_sync.HOME",Path(storage)), patch(
                "gb_backend.database.market_inspector._run_scheduler",return_value=True) as start, patch(
                "gb_backend.database.market_inspector.shutil",SimpleNamespace(
                    disk_usage=lambda _:SimpleNamespace(free=9_000_000_000))):
            with client() as anonymous:
                assert anonymous.get(scheduler).status_code==401
                post(anonymous,scheduler,{"action":"start"},401)
            for other in (a,b):
                assert other.get(scheduler).status_code==403
                post(other,scheduler,{"action":"pause"},403)
            assert o.post(scheduler,headers={"Origin":"https://external.example"},json={"action":"start"}).status_code==403
            assert o.get(scheduler).json()["state"]=="idle"
            post(o,scheduler,{"action":"start","argv":["unexpected"]},400)
            post(o,scheduler,{"action":"not-approved"},400)
            start.assert_not_called()
            began=post(o,scheduler,{"action":"start"})
            assert began["result"]=="start_requested" and began["audit_state"]=="recorded"
            paused=post(o,scheduler,{"action":"pause"})
            assert paused["status"]["state"]=="paused"
            assert post(o,scheduler,{"action":"start"},400)["error"]=="resume_required"
            resumed=post(o,scheduler,{"action":"resume"})
            assert resumed["status"]["paused"] is False
            assert start.call_count==2
            with pools["identity"].transaction() as c:
                entries=c.execute(text("SELECT action,target FROM gb_identity.audit WHERE action LIKE 'central_scheduler_%'")).all()
            assert len(entries)==8
            for result,action,outcome in ((began,"start","start_requested"),(paused,"pause","pause_requested"),
                                          (resumed,"resume","start_requested")):
                assert ("central_scheduler_request",result["request_id"]+":"+action) in entries
                assert ("central_scheduler_result",result["request_id"]+":"+outcome) in entries
            assert any(act=="central_scheduler_result" and value.endswith(":resume_required") for act,value in entries)
    exercise_broker_self_enrollment(pools,key)
    print("WORKSPACE VAULT PASS: manual holdings CRUD, optimistic revision, watchlist, owner assignment, duplicate denial, encrypted scoped token, no live routes",flush=True)

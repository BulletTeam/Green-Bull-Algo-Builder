"""Explicit saved revision batch, isolated actual PG owner/source scope."""
from sqlalchemy import text
from starlette.testclient import TestClient
from pg_setup_source_ci import SECOND
from pg_mapped_setup_ci import mapped_binding,mapped_settings,EQUITY
from gb_backend.database.pg_index_minutes import EPOCH,SOURCE,apply_plan,report
from gb_backend.ai.scan_receipts import seal_page
from pg_identity import PgIdentity
from desk_identity_api import create_app
from pg_disposable_fixture_identity import sign_in_fresh_project_fixture


def batch_settings(limit):
    return dict(general=dict(tf=5,fresh=False,win_from="09:20",win_to="09:30"),ind={},
                cases=[dict(entry=[dict(l="close",op="above",r="number",num=limit)])])


def exercise_setup_batch(pools):
    label=SECOND.isoformat();minute0=(SECOND-EPOCH).days*1440
    plan=dict(version=1,source=SOURCE,instrument="BN",first=label,last=label,rows=[
        dict(minute=minute0+m,open="200",high="201",low="199",close="200",volume=10) for m in range(555,930)])
    assert apply_plan(pools["ingest"],plan,report(plan)["sha256"])["state"]=="imported"
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    origin="https://desk.example";route="/api/workspace/scans/strategy-setup/batch"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        def save(name,instrument,settings):
            r=c.post("/api/workspace/strategies/save",json=dict(name=name,instrument=instrument,settings=settings))
            assert r.status_code==200,r.text
            return r.json()
        def ref(item,**extra):
            return dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],**extra)
        def archive(item):
            assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        sign_in_fresh_project_fixture(c,"setup_batch_other","ci-fixture-password-123")
        foreign=save("Foreign batch revision","N50",batch_settings(1))
        assert c.post("/api/auth/logout",json={}).status_code==200
        sign_in_fresh_project_fixture(c,"setup_batch_owner","ci-fixture-password-123")
        a=save("Batch fixture N50","N50",batch_settings(150))
        b=save("Batch fixture BN","BN",batch_settings(250))
        missing=save("Batch fixture SEN","SEN",batch_settings(1))
        mapped=save("Batch fixture mapped","MAPPED",mapped_settings(mapped_binding(EQUITY)))
        body=dict(start=label,end=label,items=[ref(a,spot_source="upstox_spot"),ref(b,spot_source="legacy_gb_spot"),
            ref(missing,spot_source="legacy_gb_spot"),ref(foreign),ref(mapped)])
        response=c.post(route,json=body);assert response.status_code==200,response.text
        r=response.json();assert r==seal_page(r) and not r["execution_eligible"]
        assert r["selected_revisions"]==5 and r["receipt_available_revisions"]==3 and r["unavailable_revisions"]==2
        assert r["case_condition_occurrences"]==3 and r["case_days_with_unknown_evidence"]>=1
        first,second,third,other,denied=r["rows"]
        assert first["receipt"]["instrument"]=="N50" and first["receipt"]["source"]=="upstox_spot" and first["case_condition_occurrences"]==3
        assert second["receipt"]["instrument"]=="BN" and second["receipt"]["source"]=="legacy_gb_spot" and second["case_condition_occurrences"]==0
        assert third["receipt"]["days"][0]["cases"][0]["state"]=="missing_or_incomplete_nominal_session"
        assert other["receipt"] is None and denied["receipt"] is None
        assert other["reason"]==denied["reason"]=="revision_or_source_scope_unavailable"
        assert c.post(route,json=dict(body,items=[ref(a),ref(a)])).status_code==400
        for item in (a,b,missing,mapped):archive(item)
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json=dict(username="setup_batch_other",password="ci-fixture-password-123")).status_code==200
        archive(foreign)
        assert c.post("/api/auth/logout",json={}).status_code==200
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    print("EXACT SAVED SETUP BATCH PG PASS: distinct N50/BN/SEN bindings, explicit sources, raw match/unknown, foreign and mapped owner deny",flush=True)

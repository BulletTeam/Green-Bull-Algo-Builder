"""Exact owner setup replay package; changed retained archive must fail closed."""
from datetime import date
from hashlib import sha256
import json
from sqlalchemy import text
from starlette.testclient import TestClient
from gb_backend.database.pg_index_minutes import apply_plan,report,EPOCH,SOURCE
from gb_backend.strategy.setup_reproduction import reproduce
from pg_setup_source_ci import FIRST,SECOND,THIRD
from pg_mapped_setup_ci import mapped_binding,mapped_settings,EQUITY
from pg_identity import PgIdentity
from desk_identity_api import create_app

DAY=date(2023,2,6)


def exercise_setup_reproduction(pools):
    label=DAY.isoformat();minute0=(DAY-EPOCH).days*1440
    plan=dict(version=1,source=SOURCE,instrument="N50",first=label,last=label,rows=[
        dict(minute=minute0+m,open="310",high="311",low="309",close="310",volume=10) for m in range(555,930)])
    partial=dict(plan,rows=plan["rows"][:-1])
    assert apply_plan(pools["ingest"],partial,report(partial)["sha256"])["state"]=="imported"
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    origin="https://desk.example";route="/api/workspace/scans/strategy-setup";export=route+"/export"
    def export_result(c,request,receipt):
        response=c.post(export,json=dict(request,expected_evidence_sha256=receipt["evidence_sha256"]))
        assert response.status_code==200,response.text
        result=response.json();raw=result["export_json"]
        assert result["file_sha256"]==sha256(raw.encode()).hexdigest()
        assert result["byte_count"]==len(raw.encode())
        assert reproduce(raw)["receipt"]==receipt
        return json.loads(raw)
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        saved=c.post("/api/workspace/strategies/save",json=dict(name="Reproducible exact setup fixture",instrument="N50",
          settings=dict(general=dict(tf=5,fresh=False,win_from="09:20",win_to="09:30"),ind={},
                        cases=[dict(entry=[dict(l="close",op="above",r="number",num=300)])])))
        assert saved.status_code==200,saved.text;item=saved.json()
        request=dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start=label,end=label)
        old=c.post(route,json=request);assert old.status_code==200,old.text;old=old.json()
        assert old["days"][0]["cases"][0]["state"]=="missing_or_incomplete_nominal_session"
        previous=export_result(c,request,old)
        assert len(previous["input_snapshot"]["spot_rows"])==374
        assert "code" not in previous["strategy_revision"] and "owner_id" not in previous["strategy_revision"]
        assert apply_plan(pools["ingest"],plan,report(plan)["sha256"])["state"]=="imported"
        stale=c.post(export,json=dict(request,expected_evidence_sha256=old["evidence_sha256"]))
        assert stale.status_code==400 and stale.json()["error"]=="setup_research_evidence_changed",stale.text
        current=c.post(route,json=request);assert current.status_code==200,current.text;current=current.json()
        assert current["days"][0]["cases"][0]["matches"]==3
        newer=export_result(c,request,current)
        assert len(newer["input_snapshot"]["spot_rows"])==375 and newer["input_snapshot_sha256"]!=previous["input_snapshot_sha256"]
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json=dict(username="bob",password="ci-fixture-password-123")).status_code==200
        assert c.post(export,json=dict(request,expected_evidence_sha256=current["evidence_sha256"])).status_code==404
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json=dict(username="owner",password="ci-fixture-password-123")).status_code==200
        saved=c.post("/api/workspace/strategies/save",json=dict(name="Exact mapped setup export fixture",instrument="MAPPED",settings=mapped_settings(mapped_binding(EQUITY))))
        assert saved.status_code==200,saved.text;item=saved.json()
        request=dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start=SECOND.isoformat(),end=SECOND.isoformat())
        mapped=c.post(route,json=request);assert mapped.status_code==200,mapped.text
        package=export_result(c,request,mapped.json())
        assert package["input_snapshot"]["kind"]=="mapped"
        assert len(package["input_snapshot"]["archive"]["rows"])==375
        assert package["evaluated_receipt"]["mapped_identity"]["source_key"]==mapped_binding(EQUITY)["series_id"]
        assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    print("SETUP REPRODUCTION PG PASS: exact raw package offline replay, changed retained input refusal, owner and private mapped scope",flush=True)

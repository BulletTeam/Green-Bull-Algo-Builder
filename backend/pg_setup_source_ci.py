"""Explicit retained source research fixture: isolated PostgreSQL only."""
from datetime import date,datetime,timedelta
from starlette.testclient import TestClient
from sqlalchemy import text
from gb_backend.database.pg_index_minutes import SOURCE,UPSTOX_SOURCE,EPOCH,apply_plan,report,provider_plan,IST
from gb_backend.database.reference_plans import session_row,report as reference_report
from gb_backend.database.reference_store import apply_reference
from gb_backend.ai.scan_receipts import seal_page
from desk_identity_api import create_app
from pg_identity import PgIdentity

FIRST=date(2023,2,1)
SECOND=FIRST+timedelta(days=1)
THIRD=SECOND+timedelta(days=1)
from test_derivative_archive import URL


def exercise_setup_source(pools):
    ingest=pools["ingest"]
    calendar=dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",
        scope=dict(first=FIRST.isoformat(),last=SECOND.isoformat()),observations=[
            session_row("NSE_EQ",d.isoformat(),"open",URL,[("09:15","15:30",URL)]) for d in (FIRST,SECOND)])
    apply_reference(ingest,calendar,reference_report(calendar)["sha256"])
    legacy=dict(version=1,source=SOURCE,instrument="N50",first=FIRST.isoformat(),last=THIRD.isoformat(),rows=[
        dict(minute=(d-EPOCH).days*1440+m,open="100",high="101",low="99",close="100",volume=10)
        for d in (FIRST,SECOND,THIRD) for m in range(555,930)])
    assert apply_plan(ingest,legacy,report(legacy)["sha256"])["state"]=="imported"
    candles=[]
    for d,price in ((FIRST,200),(SECOND,300)):
        midnight=datetime.combine(d,datetime.min.time(),tzinfo=IST)
        candles.extend([(midnight+timedelta(minutes=m)).isoformat(),price,price+1,price-1,price,10] for m in range(555,930))
    provider=provider_plan("N50",FIRST.isoformat(),SECOND.isoformat(),candles)
    accepted=apply_plan(ingest,provider,report(provider)["sha256"])
    assert accepted["state"]=="imported" and accepted["observations"]==750
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    origin="https://desk.example";route="/api/workspace/scans/strategy-setup"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        saved=c.post("/api/workspace/strategies/save",json=dict(name="Exact source local fixture",instrument="N50",
            settings=dict(general=dict(tf=5,fresh=False,win_from="09:20",win_to="09:30"),ind={},
                          cases=[dict(entry=[dict(l="close",op="above",r="number",num=150)])])))
        assert saved.status_code==200,saved.text
        item=saved.json();request=dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start=SECOND.isoformat(),end=SECOND.isoformat())
        old=c.post(route,json=request);assert old.status_code==200,old.text
        explicit=c.post(route,json=dict(request,spot_source=SOURCE));assert explicit.json()==old.json()
        up=c.post(route,json=dict(request,spot_source=UPSTOX_SOURCE));assert up.status_code==200,up.text
        a,b=old.json(),up.json()
        assert a["source"]==SOURCE and b["source"]==UPSTOX_SOURCE and seal_page(a)==a and seal_page(b)==b
        assert a["days"][0]["cases"][0]["matches"]==0 and b["days"][0]["cases"][0]["matches"]==3
        assert a["days"][0]["observation_sha256"]!=b["days"][0]["observation_sha256"]
        assert b["days"][0]["cases"][0]["samples"][0]["close"]=="300.0"
        context=c.post(route,json=dict(request,spot_source=UPSTOX_SOURCE,context_start=FIRST.isoformat()))
        assert context.status_code==200,context.text
        assert context.json()["source"]==UPSTOX_SOURCE and context.json()["context_seed_day"]==FIRST.isoformat()
        missing=c.post(route,json=dict(request,spot_source=UPSTOX_SOURCE,start=THIRD.isoformat(),end=THIRD.isoformat()))
        assert missing.status_code==200 and missing.json()["days"][0]["cases"][0]["state"]=="missing_or_incomplete_nominal_session",missing.text
        assert c.post(route,json=dict(request,spot_source="latest")).status_code==400
        assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    print("RETAINED SETUP SOURCE PASS: same dates different stored archives, exact source/hashes and no fallback",flush=True)

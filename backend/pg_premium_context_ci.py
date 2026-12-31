"""Disposable exact premium context contract + calendar regression."""
import sqlite3
from datetime import date,timedelta
from decimal import Decimal
from starlette.testclient import TestClient
from sqlalchemy import text
from gb_backend.database.reference_plans import session_row,report as reference_report
from gb_backend.database.reference_store import apply_reference
from gb_backend.database.derivative_plans import read_page,report
from gb_backend.database.derivative_store import apply_plan
from gb_backend.database.pg_index_minutes import EPOCH
from gb_backend.ai.scan_receipts import seal_page
from test_derivative_archive import OPT_SCHEMA,URL
from pg_setup_source_ci import FIRST,SECOND,THIRD
from pg_identity import PgIdentity
from desk_identity_api import create_app


def exercise_premium_context(pools,root):
    ingest=pools["ingest"]
    calendar=dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",
        scope=dict(first=FIRST.isoformat(),last=SECOND.isoformat()),observations=[
            session_row("NSE_FNO",d.isoformat(),"open",URL,[("09:15","15:30",URL)]) for d in (FIRST,SECOND)])
    apply_reference(ingest,calendar,reference_report(calendar)["sha256"])
    path=root/"premium-context-fixture.db"
    expiry=THIRD.isoformat()
    with sqlite3.connect(path) as c:
        for ddl in OPT_SCHEMA:c.execute(ddl)
        c.execute("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",
                  (1,"NSE_FO|91123|03-02-2023","N50",expiry,26000,"CE",1,65,"FIXTURE EXACT PREMIUM"))
        rows=[(1,(day-EPOCH).days*1440+m,price*100,(price+1)*100,(price-1)*100,price*100,10,20)
              for day,price in ((FIRST,25),(SECOND,35)) for m in range(555,930)]
        c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",rows)
        c.execute("INSERT INTO ostate VALUES(1,1,?,?)",(len(rows),"2023-02-04T10:00:00"))
    cursor=None;count=0
    while True:
        plan,cursor=read_page(path,"upstox_option",FIRST.isoformat(),SECOND.isoformat(),cursor,2000)
        if plan is None:break
        assert apply_plan(ingest,plan,report(plan)["sha256"])["state"]=="imported"
        count+=len(plan["observations"])
        if cursor is None:break
    assert count==750
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    origin="https://desk.example";route="/api/workspace/scans/strategy-setup"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        settings=dict(general=dict(chart="prem",tf=5,fresh=False,win_from="09:20",win_to="09:30"),ind={},
            cases=[dict(exp="selected",expiry_date=expiry,strike=dict(mode="fixed",fixed=26000),
               entry=[dict(l="close",op="above",r="pdh"),dict(l="rsi",op="above",r="number",num=50)])])
        response=c.post("/api/workspace/strategies/save",json=dict(name="Exact premium context fixture",instrument="N50",settings=settings))
        assert response.status_code==200,response.text
        item=response.json();request=dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start=SECOND.isoformat(),end=SECOND.isoformat())
        old=c.post(route,json=request);assert old.status_code==200,old.text
        assert old.json()["days"][0]["cases"][0]["state"]=="condition_source_or_operator_unavailable"
        result=c.post(route,json=dict(request,context_start=FIRST.isoformat(),spot_source="legacy_gb_spot"));assert result.status_code==200,result.text
        receipt=result.json();case=receipt["days"][0]["cases"][0]
        assert receipt==seal_page(receipt) and receipt["price_source"]=="upstox_option"
        assert receipt["premium_contract"]["expiry"]==expiry and Decimal(receipt["premium_contract"]["strike"])==Decimal("26000")
        assert case["state"]=="premium_condition_matches" and case["matches"]==3
        assert case["samples"][0]["retained_contract_close"]["series_id"]==receipt["premium_contract"]["series_id"]
        assert case["samples"][0]["close"]=="35.0"
        assert case["samples"][0]["conditions"][0]["right"]=="26.0"
        assert receipt["associated_spot_observations"]==750 and not receipt["execution_eligible"]
        assert all(x["calendar_status"]=="open" and x["calendar_segment"]=="NSE_FNO" for x in receipt["context_days"])
        assert c.post(route,json=dict(request,context_start=FIRST.isoformat(),snapshot_hash="0"*64)).status_code==404
        unknown=c.post(route,json=dict(request,context_start=FIRST.isoformat(),start=THIRD.isoformat(),end=THIRD.isoformat()))
        assert unknown.status_code==200 and unknown.json()["days"][0]["cases"][0]["state"]=="reviewed_derivative_session_unavailable",unknown.text
        # Archived-only source never widens expiry or silently switches strike.
        assert c.post(route,json=dict(request,context_start=FIRST.isoformat(),end=(THIRD+timedelta(days=1)).isoformat())).status_code==400
        assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    print("PREMIUM RETAINED CONTEXT PASS: exact contract, reviewed FNO minute seed, canonical conditions, no execution",flush=True)

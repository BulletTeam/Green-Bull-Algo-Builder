"""Known saved eligibility exclusion, raw matches preserved on disposable PG."""
from starlette.testclient import TestClient
from sqlalchemy import text
from pg_setup_source_ci import FIRST,SECOND,THIRD
from gb_backend.ai.scan_receipts import seal_page
from pg_identity import PgIdentity
from desk_identity_api import create_app


def exercise_setup_eligibility(pools):
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    origin="https://desk.example";route="/api/workspace/scans/strategy-setup"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        settings=dict(general=dict(tf=5,fresh=False,win_from="09:20",win_to="09:30",gap_max=5,max_dte=0,ivp_min=10),ind={},
            cases=[dict(exp="selected",expiry_date=THIRD.isoformat(),strike=dict(mode="fixed",fixed=26000),
                        entry=[dict(l="close",op="above",r="number",num=150)])])
        response=c.post("/api/workspace/strategies/save",json=dict(name="Known eligibility fixture",instrument="N50",settings=settings))
        assert response.status_code==200,response.text
        item=response.json();request=dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],
            start=SECOND.isoformat(),end=SECOND.isoformat(),spot_source="upstox_spot")
        default=c.post(route,json=request);assert default.status_code==200,default.text
        assert default.json()["days"][0]["cases"][0]["eligibility"]["spot_gap_filter"]["state"]=="unknown"
        result=c.post(route,json=dict(request,context_start=FIRST.isoformat()))
        assert result.status_code==200,result.text
        receipt=result.json();case=receipt["days"][0]["cases"][0];gate=case["eligibility"]
        assert receipt==seal_page(receipt) and case["matches"]==3 and not receipt["execution_eligible"]
        assert gate["known_filter_rejection"] and gate["state"]=="known_filter_rejection"
        assert gate["selected_expiry_date_filters"][0]["reason"]=="selected_expiry_above_saved_max_dte"
        assert gate["spot_gap_filter"]["state"]=="known_rejection" and float(gate["spot_gap_filter"]["observed_gap_pct"])==50
        assert gate["iv_percentile_filter"]["state"]=="unknown" and gate["base_expiry_selection"]["state"]=="unknown"
        assert not gate["full_setup_verified"]
        assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    print("SETUP ELIGIBILITY PASS: known saved maximum DTE and exact 50% spot gap rejection, raw occurrences unchanged",flush=True)

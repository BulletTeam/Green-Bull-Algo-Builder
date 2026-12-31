"""Disposable PostgreSQL, historical reader and owner-scoped blind score fixture."""
from datetime import date, timedelta

from starlette.testclient import TestClient

from desk_identity_api import create_app
from pg_identity import PgIdentity
from gb_backend.database import pg_market as market


def exercise_blind_calibration(pools):
    # A separate, expressly synthetic instrument. Recorded acquisition
    # timestamps are fixture evidence only, not real source market data.
    ins=market.instrument("INEBL1N01001","BLINDCALFIXTURE")
    start=date(2024,5,1);cutoff=start+timedelta(days=59)
    first=cutoff+timedelta(days=1);later=cutoff+timedelta(days=2)
    values=[(start+timedelta(days=i),100+i) for i in range(60)]+[(first,158),(later,200)]
    observations=[]
    for day,price in values:
        observations.append(market.daily_observation(ins,day.isoformat(),price,price,price,price,50,
                            day.isoformat()+"T14:00:00+05:30",price,0,0,"auto_adjust_false",None))
    # A later-acquired correction to the training endpoint is in the same
    # retained archive, but must not leak into cutoff model or score baseline.
    observations.append(market.daily_observation(ins,cutoff.isoformat(),999,999,999,999,50,
                        later.isoformat()+"T14:00:00+05:30",999,0,0,"auto_adjust_false",None))
    plan=dict(version=1,kind="daily",instruments=[ins],start=start.isoformat(),
              end=later.isoformat(),observations=observations)
    assert market.apply_plan(pools["ingest"],plan,market.report(plan)["sha256"])["state"]=="imported"
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    origin="https://desk.example";base="/api/workspace/gb-ai"
    audit_route="/api/admin/gb-ai/blind-research"
    context={"exchange":"NSE","symbol":"BLINDCALFIXTURE"}
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as client:
        assert client.post(base+"/blind-lock",json={"context":context,"through_day":cutoff.isoformat()}).status_code==401
        assert client.post("/api/auth/login",json={"username":"owner","password":"ci-fixture-password-123"}).status_code==200
        before=client.post(audit_route,json={"before":None}).json()["calibration"]
        locked=client.post(base+"/blind-lock",json={"context":context,"through_day":cutoff.isoformat()})
        assert locked.status_code==200,locked.text
        lock=locked.json();model=lock["blind_calibration"]
        assert model["state"]=="ready" and model["training_count"]==59
        assert model["classification"]=="higher" and model["training_last"]==cutoff.isoformat()
        assert str(lock["evidence"][0]["value"]).startswith("159")
        body=dict(receipt_id=lock["receipt_id"],through_day=first.isoformat())
        scored=client.post(base+"/blind-reveal",json=body);assert scored.status_code==200,scored.text
        score=scored.json()["blind_calibration"]
        assert score["state"]=="scored" and score["actual_direction"]=="lower" and not score["correct"]
        assert score["test_day"]==first.isoformat() and score["baseline_sha256"]==lock["evidence_sha256"]
        assert not score["point_in_time_verified"] and not score["execution_eligible"]
        repeat=client.post(base+"/blind-reveal",json=dict(body,through_day=later.isoformat()))
        assert repeat.status_code==200,repeat.text
        assert repeat.json()["as_of"]==later.isoformat() and repeat.json()["blind_calibration"]==score
        # Distinct locks of the exact same instrument/cutoff cannot inflate
        # reliability counts even when repeated at another reveal horizon.
        second=client.post(base+"/blind-lock",json={"context":context,"through_day":cutoff.isoformat()}).json()
        assert second["blind_calibration"]["training_sha256"]==model["training_sha256"]
        again=client.post(base+"/blind-reveal",json={"receipt_id":second["receipt_id"],"through_day":later.isoformat()})
        assert again.status_code==200 and again.json()["blind_calibration"]["sample_key"]==score["sample_key"]
        after=client.post(audit_route,json={"before":None}).json()["calibration"]
        assert after["unique_samples"]==before["unique_samples"]+1
        assert after["scored"]==before["scored"]+1
        assert after["repeated_samples_excluded"]==before["repeated_samples_excluded"]+1
        assert client.post("/api/auth/logout",json={}).status_code==200
        assert client.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        assert client.post(base+"/blind-reveal",json=body).status_code==404
        assert client.post(audit_route,json={"before":None}).status_code==403
        assert client.post("/api/auth/logout",json={}).status_code==200
    print("BLIND FROZEN CALIBRATION PASS: retained acquisition cutoff, heldout first observation, duplicate horizon/cutoff dedup and owner isolation",flush=True)

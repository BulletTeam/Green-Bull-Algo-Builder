"""Disposable central Dhan mapped saved revision owner ACL and exact archive witness."""
from datetime import datetime,timedelta
from starlette.testclient import TestClient
from sqlalchemy import text
from pg_setup_source_ci import SECOND
from test_derivative_archive import dhan_spec
import dhan_ingest
from gb_backend.database.derivative_plans import read_page,report
from gb_backend.database.derivative_store import apply_plan
from gb_backend.ai.scan_receipts import seal_page
from pg_identity import PgIdentity
from desk_identity_api import create_app

EQUITY=("EQUITY","NSE_EQ","991",1)
FUTURE=("FUTSTK","NSE_FNO","992",5)
MISSING=("EQUITY","NSE_EQ","993",1)


def mapped_binding(spec):
    kind,segment,security,interval=spec
    key,_,_=dhan_spec("intraday",instrument=kind,exchangeSegment=segment,securityId=security,interval=str(interval),oi=kind.startswith("FUT"))
    return dict(source="dhan_intraday",instrument=kind,segment=segment,security_id=security,interval=interval,series_id=key)


def mapped_settings(binding):
    return dict(general=dict(tf=5,fresh=False,win_from="09:20",win_to="09:30",mapped_series=binding),ind={},
                cases=[dict(entry=[dict(l="close",op="above",r="number",num=100)])])


def exercise_mapped_setup(pools,root):
    path=root/"mapped-setup-dhan-fixture.db";label=SECOND.isoformat()
    begin=int(datetime.fromisoformat(label+"T09:15:00+05:30").timestamp())
    with dhan_ingest.connect(path) as c:
        for kind,segment,security,interval in (EQUITY,FUTURE):
            key,endpoint,raw=dhan_spec("intraday",instrument=kind,exchangeSegment=segment,securityId=security,interval=str(interval),oi=kind.startswith("FUT"))
            c.execute("INSERT INTO series VALUES(?,?,?)",(key,endpoint,raw))
            price=120 if kind=="EQUITY" else 220
            rows=[(key,begin+i*60,price,price+1,price-1,price,10,None,20 if kind.startswith("FUT") else None,None,None,begin+i*60+3600) for i in range(0,375,interval)]
            c.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",rows)
            c.execute("INSERT INTO jobs(series_id,start,end,status,attempts,rows) VALUES(?,?,?,?,?,?)",
                      (key,label,(SECOND+timedelta(days=1)).isoformat(),"received",1,len(rows)))
    def import_all():
        cursor=None
        while True:
            plan,cursor=read_page(path,"dhan",label,label,cursor,2000)
            if plan is None:break
            state=apply_plan(pools["ingest"],plan,report(plan)["sha256"])["state"]
            assert state in ("imported","already_imported")
            if cursor is None:break
    import_all()
    with dhan_ingest.connect(path) as c:
        assert c.execute("UPDATE bars SET c=125,h=126,fetched_at=fetched_at+60 WHERE series_id=? AND ts=?",
                  (mapped_binding(EQUITY)["series_id"],begin+4*60)).rowcount==1
    import_all()
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    origin="https://desk.example";route="/api/workspace/scans/strategy-setup"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        saved=c.post("/api/workspace/strategies/save",json=dict(name="Ordinary trader mapped fixture",instrument="MAPPED",settings=mapped_settings(mapped_binding(EQUITY))))
        assert saved.status_code==200,saved.text
        trader=saved.json();foreign=dict(strategy_id=trader["strategy_id"],snapshot_hash=trader["snapshot_hash"],start=label,end=label)
        assert c.post(route,json=foreign).status_code==403
        assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=trader["strategy_id"],visibility_revision=trader["visibility_revision"])).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json=dict(username="owner",password="ci-fixture-password-123")).status_code==200
        assert c.post(route,json=foreign).status_code==404
        for spec,expected in ((EQUITY,125),(FUTURE,220),(MISSING,None)):
            binding=mapped_binding(spec)
            saved=c.post("/api/workspace/strategies/save",json=dict(name="Owner mapped fixture "+binding["security_id"],instrument="MAPPED",settings=mapped_settings(binding)))
            assert saved.status_code==200,saved.text
            item=saved.json();request=dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start=label,end=label)
            response=c.post(route,json=request);assert response.status_code==200,response.text
            receipt=response.json();case=receipt["days"][0]["cases"][0]
            assert receipt==seal_page(receipt) and receipt["mapped_binding"]==binding and not receipt["execution_eligible"]
            if expected is None:
                assert case["state"]=="exact_mapped_archive_unavailable" and receipt["mapped_identity"] is None
            else:
                assert case["state"]=="spot_condition_matches" and case["matches"]==3,case
                sample=case["samples"][0]
                assert float(sample["retained_mapped_close"]["close"])==expected
                assert sample["retained_mapped_close"]["source_key"]==binding["series_id"]
                assert sample["retained_mapped_close"]["source_acquired_at"] is not None
                assert receipt["days"][0]["source_candle_count"]==375//binding["interval"]
            assert c.post(route,json=dict(request,spot_source="legacy_gb_spot")).status_code==400
            assert c.post(route,json=dict(request,snapshot_hash="0"*64)).status_code==404
            assert c.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    print("MAPPED CENTRAL SETUP PG PASS: exact owner equity and 5m future, retained revision source, unavailable and trader deny",flush=True)

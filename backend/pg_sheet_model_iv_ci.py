"""Disposable central archive import → exact saved model IV → owner sheet witness."""
import sqlite3,datetime as dt,json
from uuid import uuid4
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from desk_identity_api import create_app
from gb_backend.ai.derivative_research import _engine
from gb_backend.ai.sheet_model_iv import IST
from gb_backend.ai.research_evidence import canonical
from gb_backend.database import derivative_plans as plans,derivative_store as store,pg_index_minutes as spot_store
from store import OPT_SCHEMA

DAY="2024-06-03";EXPIRY="2024-07-04";STRIKE=100;UNDERLYING="FINNIFTY"

def seed_model_iv(pools,root):
    path=root/"sheet-iv-spot-fixture.db";day=dt.date.fromisoformat(DAY);base=(day-plans.EPOCH).days*1440
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE bars(instr text,t integer,o real,h real,l real,c real,v integer,PRIMARY KEY(instr,t))")
        c.execute("INSERT INTO bars VALUES(?,?,?,?,?,?,?)",("FIN",base+556,100,100,100,100,10))
    plan=spot_store.read_plan(path,"FIN",DAY,DAY);assert spot_store.apply_plan(pools["ingest"],plan,spot_store.report(plan)["sha256"])["state"]=="imported"
    close=dt.datetime.combine(day,dt.time(9,17),IST)
    expiry=dt.datetime.combine(dt.date.fromisoformat(EXPIRY),dt.time(15,30),IST)
    years=(expiry-close).total_seconds()/(365*86400)
    premium_cents=round(float(_engine().bs_price(100,100,years,.2,"CE",r=.06))*100)
    path=root/"sheet-iv-option-fixture.db"
    with sqlite3.connect(path) as c:
        for ddl in OPT_SCHEMA:c.execute(ddl)
        c.execute("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",(1,"NSE_FO|991001|04-07-2024","FIN",EXPIRY,STRIKE,"CE",1,25,"FINNIFTY IV FIXTURE"))
        c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",[(1,base+m,premium_cents,premium_cents,premium_cents,premium_cents,50,100) for m in (555,556)])
        c.execute("INSERT INTO ostate VALUES(1,1,2,'2024-06-04T10:00:00')")
    plan,_=plans.read_page(path,"upstox_option",DAY,DAY);assert store.apply_plan(pools["ingest"],plan,plans.report(plan)["sha256"])["state"]=="imported"
    return plan["identity"]["series_id"]

def save_model_iv_source(client,series):
    endpoint="/api/workspace/labs/options/history/snapshot"
    args=dict(underlying=UNDERLYING,expiry=EXPIRY,contracts=[series],day=DAY,expected_sha256=None)
    p=client.post(endpoint,json=args);assert p.is_success,p.text
    r=p.json();saved=client.post(endpoint,json=dict(args,expected_sha256=r["evidence_sha256"]));assert saved.is_success,saved.text
    return saved.json(),r["report"]

def exercise_sheet_model_iv(pools,root):
    series=seed_model_iv(pools,root)
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    origin="https://desk.example";pw="ci-fixture-password-123";endpoint="/api/workspace/labs/sheet/model-iv";sheet="/api/workspace/labs/sheet/snapshot"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="owner",password=pw)).is_success
        saved,archive=save_model_iv_source(c,series)
        body=dict(report_id=saved["report_id"],series_id=series,close_ms=archive["timeline"][-1],rate_pct="6",expiry_cutoff_ist="15:30",expected_sha256=None)
        out=c.post(endpoint,json=body);assert out.is_success,out.text
        preview=out.json();report=json.loads(preview["canonical_json"])
        assert preview["saved"] is None and report["provider_reported"] is False
        assert abs(float(report["implied_volatility_pct"])-20)<.15,report
        assert report["source_receipt"]["evidence_sha256"]==saved["evidence_sha256"]
        assert c.post(endpoint,json=dict(body,close_ms=archive["timeline"][0])).status_code==400
        assert c.post(endpoint,json=dict(body,expected_sha256="0"*64)).status_code==400
        result=c.post(endpoint,json=dict(body,expected_sha256=preview["evidence_sha256"]));assert result.is_success,result.text
        result=result.json();rid=result["saved"]["report_id"]
        assert c.post(endpoint,json=dict(body,expected_sha256=preview["evidence_sha256"])).json()==result
        formula='=GB.IV("'+rid+'")';req=dict(kind="options",members=[],cells={"A1":formula,"A2":"=A1*2"},report_ids=[rid])
        calculated=c.post(sheet,json=req);assert calculated.is_success,calculated.text
        cells=calculated.json();assert cells["cells"]["A1"]["value"]==report["implied_volatility_pct"]
        assert cells["lineage"]["A2"][0]["source_report_sha256"]==saved["evidence_sha256"]
        project,lab,panel=[str(uuid4()) for _ in range(3)]
        named=dict(project_id=project,name="Exact fixture model IV",revision=0,layout=dict(active=lab,labs=[dict(id=lab,name="Model IV",kind="options",members=[],strategy=None,panels=[dict(id=panel,tool="sheet",wide=False,note="",cells=req["cells"],sheet_pins=[rid])])]))
        res=c.post("/api/workspace/labs/projects/save",json=named);assert res.is_success,res.text
        # Actual same-Lab graph must preserve the modeled IV exact source
        # lineage through a separate sheet, not re-run latest market data.
        cross=str(uuid4());graph_lab=dict(named["layout"]["labs"][0])
        graph_lab["panels"]=[*graph_lab["panels"],dict(id=cross,tool="sheet",wide=False,note="",cells={"A1":'=GB.CELL("'+panel+'","A2")'})]
        graph=c.post("/api/workspace/labs/sheet/graph",json=dict(lab=graph_lab));assert graph.is_success,graph.text
        graph=graph.json();second=next(x["result"] for x in graph["sheets"] if x["sheet"]["sheet_id"]==cross)
        assert second["cells"]["A1"]["value"]==cells["cells"]["A2"]["value"]
        assert second["lineage"]["A1"][0]["source_report_sha256"]==saved["evidence_sha256"]
        assert graph["evidence_sha256"]==canonical({k:v for k,v in graph.items() if k!="evidence_sha256"})[1]
        # Both existing export paths must accept actual modeled IV lineage.
        import base64,io,zipfile
        single=c.post("/api/workspace/labs/sheet/xlsx/export",json=req);assert single.is_success,single.text
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(single.json()["workbook"]))) as workbook:
            assert result["evidence_sha256"] in workbook.read("xl/worksheets/sheet3.xml").decode()
        graph_xlsx=c.post("/api/workspace/labs/sheet/graph/xlsx",json=dict(lab=graph_lab,expected_sha256=graph["evidence_sha256"]))
        assert graph_xlsx.is_success,graph_xlsx.text
        assert graph_xlsx.json()["evidence_sha256"]==graph["evidence_sha256"]
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(graph_xlsx.json()["workbook"]))) as workbook:
            assert result["evidence_sha256"] in workbook.read("xl/worksheets/sheet7.xml").decode()
        reopened=c.post("/api/workspace/labs/projects/read",json=dict(project_id=project));assert reopened.is_success,reopened.text
        p=reopened.json()["layout"]["labs"][0]["panels"][0];assert c.post(sheet,json=dict(req,cells=p["cells"],report_ids=p["sheet_pins"])).json()==cells
        c.post("/api/auth/logout",json={});assert c.post("/api/auth/login",json=dict(username="alice",password=pw)).is_success
        assert c.post(endpoint,json=body).status_code==404
        assert c.post(sheet,json=req).status_code==404
    print("MODELED IV SHEET PG PASS: actual retained central source import, exact matched close, explicit assumptions and model-only 20% fixture, immutable pin/reopen/transitive lineage and foreign denial",flush=True)
    return series

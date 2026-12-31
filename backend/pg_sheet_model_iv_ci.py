"""Disposable central archive import → exact saved model IV → owner sheet witness."""
import datetime as dt,json
from uuid import uuid4
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from desk_identity_api import create_app
from gb_backend.ai.derivative_research import _engine
from gb_backend.ai.sheet_model_iv import IST
from gb_backend.ai.research_evidence import canonical
from pg_disposable_fixture_identity import sign_in_fresh_project_fixture
from gb_backend.database import derivative_plans as plans,derivative_store as store,pg_index_minutes as spot_store

DAY="2024-06-03";EXPIRY="2024-07-04";STRIKE=100;UNDERLYING="FINNIFTY"

def seed_model_iv(pools,root):
    # Disposable synthetic fixture directly exercises the normalized PG ingest boundary.
    # No new SQLite file or provider request; no actual source claim.
    day=dt.date.fromisoformat(DAY);base=(day-plans.EPOCH).days*1440
    spot_plan=dict(version=1,source=spot_store.SOURCE,instrument="FIN",first=DAY,last=DAY,
        rows=spot_store.normalize_rows([(base+556,100,100,100,100,10)],base,base+1440))
    assert spot_store.apply_plan(pools["ingest"],spot_plan,spot_store.report(spot_plan)["sha256"])["state"]=="imported"
    close=dt.datetime.combine(day,dt.time(9,17),IST)
    expiry=dt.datetime.combine(dt.date.fromisoformat(EXPIRY),dt.time(15,30),IST)
    years=(expiry-close).total_seconds()/(365*86400)
    premium_cents=round(float(_engine().bs_price(100,100,years,.2,"CE",r=.06))*100)
    identity=plans.upstox_option_identity("NSE_FO|991001|04-07-2024","FIN",EXPIRY,STRIKE,"CE",1,25,"FINNIFTY IV FIXTURE")
    plan=dict(version=1,archive="upstox_option",identity=identity,scope=dict(first=DAY,last=DAY,after=None,source_native_key=1,limit=plans.MAX_PAGE,
        legacy_downloader_state=dict(downloader_done=True,downloader_reported_rows=2,coverage_verified=False)),
        observations=[plans.option_row((base+m,premium_cents,premium_cents,premium_cents,premium_cents,50,100),identity) for m in (555,556)],jobs=[])
    assert store.apply_plan(pools["ingest"],plan,plans.verify_plan(plan)["sha256"])["state"]=="imported"
    return identity["series_id"]

def save_model_iv_source(client,series):
    endpoint="/api/workspace/labs/options/history/snapshot"
    args=dict(underlying=UNDERLYING,expiry=EXPIRY,contracts=[series],day=DAY,expected_sha256=None)
    p=client.post(endpoint,json=args);assert p.is_success,p.text
    r=p.json();saved=client.post(endpoint,json=dict(args,expected_sha256=r["evidence_sha256"]));assert saved.is_success,saved.text
    return saved.json(),r["report"]

def create_model_iv_package_project(c,name,source,model):
    """Exact selected linked sheet project, including a private citation to omit."""
    project,lab,first,linked,note,hidden=[str(uuid4()) for _ in range(6)]
    rid=model["report_id"]
    panels=[dict(id=first,tool="sheet",wide=False,note="",sheet_name="Pinned exact model",cells={"A1":'=GB.IV("'+rid+'")',"A2":"=A1*2"},sheet_pins=[rid]),
            dict(id=linked,tool="sheet",wide=False,note="",sheet_name="Linked exact model",cells={"A1":'=GB.CELL("'+first+'","A2")'}),
            dict(id=note,tool="notes",wide=False,note="Selected model question",notebook=dict(title="Selected model notes",tags=[],hypothesis="",decision="",tasks=[],reports=[],
                citations=[dict(kind="research_snapshot",report_id=source["report_id"],evidence_sha256=source["evidence_sha256"],created_at=source["created_at"])])),
            dict(id=hidden,tool="notes",wide=False,note="HIDDEN model private sentinel",collapsed=True)]
    layout=dict(active=lab,labs=[dict(id=lab,name="Exact model package Lab",kind="options",members=[],strategy=None,panels=panels)])
    saved=c.post("/api/workspace/labs/projects/save",json=dict(project_id=project,revision=0,name=name,layout=layout))
    assert saved.is_success,saved.text
    revision=c.post("/api/workspace/labs/projects/revision",json=dict(project_id=project,revision=1))
    assert revision.is_success,revision.text
    request=dict(project_id=project,revision=1,project_sha256=revision.json()["evidence_sha256"],
                 selections=[dict(lab_id=lab,panel_id=x) for x in (first,linked,note)],expected_sha256=None)
    return request,dict(first=first,linked=linked,note=note,hidden=hidden)


def exercise_model_iv_package(c,source,model,pw):
    endpoint="/api/workspace/labs/projects/package"
    scope,ids=create_model_iv_package_project(c,"Modeled IV selected package API",source,model)
    before=c.get("/api/workspace/research/library").json()
    preview=c.post(endpoint,json=scope);assert preview.is_success,preview.text
    packet=preview.json();raw=packet["canonical_json"];report=json.loads(raw)
    assert packet["saved"] is None and c.get("/api/workspace/research/library").json()==before
    alias="MODEL_IV_SHA256:"+model["evidence_sha256"]
    assert model["report_id"] not in raw and source["report_id"] not in raw and "HIDDEN model private sentinel" not in raw
    assert canonical(report)[1]==packet["evidence_sha256"]
    pin=report["source_reports"][0];assert pin["source_ref"]==alias and "report_id" not in pin
    assert pin["projection_sha256"]==canonical(pin["report"])[1]
    projected=pin["report"];upstream=projected["source_receipt"]
    assert upstream["evidence_sha256"]==source["evidence_sha256"] and "option_row" not in upstream and "spot_row" not in upstream
    assert "report_id" not in upstream and "bars" not in projected
    assert abs(float(projected["implied_volatility_pct"])-20)<.15 and projected["provider_reported"] is False
    selected={a["panel_id"]:a for a in report["artifacts"]}
    assert selected[ids["first"]]["sheet"]["cells"]["A1"]=='=GB.IV("'+alias+'")'
    assert selected[ids["first"]]["model_source_refs"]==[alias] and selected[ids["first"]]["report_ids"]==[]
    assert "citations" not in selected[ids["note"]]["notebook"]
    for selection in ([x for x in scope["selections"] if x["panel_id"]==ids["linked"]],
                      [dict(lab_id=scope["selections"][0]["lab_id"],panel_id=ids["hidden"])]):
        assert c.post(endpoint,json=dict(scope,selections=selection)).status_code==400
    assert c.post(endpoint,json=dict(scope,expected_sha256="0"*64)).status_code==400
    saved=c.post(endpoint,json=dict(scope,expected_sha256=packet["evidence_sha256"]));assert saved.is_success,saved.text
    saved=saved.json();assert saved["canonical_json"]==raw
    package_id=saved["saved"]["report_id"]
    assert c.post(endpoint,json=dict(scope,expected_sha256=packet["evidence_sha256"])).json()==saved
    grant=c.post("/api/workspace/research/shares/create",json=dict(report_id=package_id,recipient="bob"));assert grant.is_success,grant.text
    share=grant.json()["share_id"]
    def login(name):
        c.post("/api/auth/logout",json={})
        assert c.post("/api/auth/login",json=dict(username=name,password=pw)).is_success
    login("alice")
    assert c.post(endpoint,json=scope).status_code==404
    assert c.post("/api/workspace/research/shares/read",json=dict(share_id=share)).status_code==404
    login("bob")
    shared=c.post("/api/workspace/research/shares/read",json=dict(share_id=share));assert shared.is_success,shared.text
    assert shared.json()["report"]==report and shared.json()["evidence_sha256"]==packet["evidence_sha256"]
    for private in (model["report_id"],source["report_id"],package_id):
        assert c.post("/api/workspace/research/read",json=dict(report_id=private)).status_code==404
    login("model_iv_api")
    assert c.post("/api/workspace/research/shares/revoke",json=dict(share_id=share)).is_success
    login("bob");assert c.post("/api/workspace/research/shares/read",json=dict(share_id=share)).status_code==404
    login("model_iv_api")
    print("MODELED IV SELECTED PACKAGE PG PASS: exact linked sheet and private alias, source row hashes only, no private UUID/raw rows/citations, preview/save/share/revoke and foreign denial",flush=True)


def exercise_sheet_model_iv(pools,root):
    series=seed_model_iv(pools,root)
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    origin="https://desk.example";pw="ci-fixture-password-123";endpoint="/api/workspace/labs/sheet/model-iv";sheet="/api/workspace/labs/sheet/snapshot"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        sign_in_fresh_project_fixture(c,"model_iv_api",pw)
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
        exercise_model_iv_package(c,saved,dict(result["saved"],evidence_sha256=result["evidence_sha256"]),pw)
        c.post("/api/auth/logout",json={});assert c.post("/api/auth/login",json=dict(username="alice",password=pw)).is_success
        assert c.post(endpoint,json=body).status_code==404
        assert c.post(sheet,json=req).status_code==404
    print("MODELED IV SHEET PG PASS: synthetic normalized PostgreSQL ingest, exact matched close, explicit assumptions and model-only 20% fixture, immutable pin/reopen/transitive lineage and foreign denial",flush=True)
    return series

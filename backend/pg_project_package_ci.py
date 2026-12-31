"""Disposable PG exact revision selected evidence and recipient ACL witness."""
from datetime import date,timedelta
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from desk_identity_api import create_app
from gb_backend.database import pg_market as market
from gb_backend.ai.research_evidence import canonical
from uuid import uuid4
from pg_disposable_fixture_identity import sign_in_fresh_project_fixture
import json

def seed_package(pools):
    start=date(2024,6,1);ins=market.instrument("INEPKG010011","PKGFIXTURE")
    observations=[]
    for i in range(20):
        day=(start+timedelta(days=i)).isoformat();p=100+i
        observations.append(market.daily_observation(ins,day,p,p,p,p,50,day+"T18:00:00+05:30",p,0,0,"auto_adjust_false",None))
    plan=dict(version=1,kind="daily",instruments=[ins],start=start.isoformat(),end=(start+timedelta(days=19)).isoformat(),observations=observations)
    assert market.apply_plan(pools["ingest"],plan,market.report(plan)["sha256"])["state"]=="imported"

def create_package_project(c,name):
    choose=dict(exchange="NSE",symbol="PKGFIXTURE",timeframe="daily",window=20)
    observed=c.post("/api/workspace/research",json=choose);assert observed.is_success,observed.text
    saved=c.post("/api/workspace/research/save",json=dict(selection=choose,evidence_sha256=observed.json()["evidence_sha256"]));assert saved.is_success,saved.text
    pin=saved.json()
    project,lab,note,sheet,hidden,other=[str(uuid4()) for _ in range(6)]
    report=observed.json()
    snapshot=dict(kind="research_snapshot",report_id=pin["report_id"],evidence_sha256=pin["evidence_sha256"],created_at=pin["created_at"])
    exact_range=dict(snapshot,kind="research_range",first=report["bars"][0]["day"],last=report["bars"][-1]["day"])
    private=c.post("/api/workspace/research/read",json=dict(report_id=pin["report_id"]));assert private.is_success
    instrument=private.json()["report"]["instrument"]["id"]
    draw_endpoint="/api/workspace/charts/drawings/save"
    first_drawings=[dict(kind="horizontal",anchors=[dict(time_ms=1717200000000,price=789123)])]
    second_drawings=[dict(kind="horizontal",anchors=[dict(time_ms=1717200000000,price=654321)])]
    first=c.post(draw_endpoint,json=dict(instrument_id=instrument,revision=0,drawings=first_drawings));assert first.is_success,first.text
    refs=c.get("/api/workspace/labs/citations/chart-drawings");assert refs.is_success,refs.text
    drawing=next(r for r in refs.json()["items"] if r["instrument_id"]==instrument and r["revision"]==first.json()["revision"])
    second=c.post(draw_endpoint,json=dict(instrument_id=instrument,revision=first.json()["revision"],drawings=second_drawings));assert second.is_success,second.text
    assert second.json()["revision"]>drawing["revision"]
    panels=[dict(id=note,tool="notes",wide=False,note="PKG visible chosen note",notebook=dict(title="PKG visible chosen note",tags=[],hypothesis="",decision="",tasks=[],reports=[],citations=[snapshot,exact_range,drawing])),
            dict(id=sheet,tool="sheet",wide=False,note="",sheet_name="PKG chosen sheet",cells={"A1":"15"},sheet_pins=[pin["report_id"]]),
            dict(id=hidden,tool="notes",wide=False,note="PKG hidden sentinel",collapsed=True),
            dict(id=other,tool="notes",wide=False,note="PKG other unselected sentinel")]
    layout=dict(active=lab,labs=[dict(id=lab,name="Package Lab",kind="stock",members=[dict(exchange="NSE",symbol="PKGFIXTURE",weight="1")],strategy=None,panels=panels)])
    request=dict(project_id=project,revision=0,name=name,layout=layout)
    result=c.post("/api/workspace/labs/projects/save",json=request);assert result.is_success,result.text
    revision=c.post("/api/workspace/labs/projects/revision",json=dict(project_id=project,revision=1));assert revision.is_success,revision.text
    body=dict(project_id=project,revision=1,project_sha256=revision.json()["evidence_sha256"],selections=[dict(lab_id=lab,panel_id=x) for x in (note,sheet)],expected_sha256=None)
    return request,body,pin,hidden

def exercise_project_package(pools):
    seed_package(pools)
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    origin="https://desk.example";pw="ci-fixture-password-123";endpoint="/api/workspace/labs/projects/package"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        def login(name):
            c.post("/api/auth/logout",json={})
            result=c.post("/api/auth/login",json=dict(username=name,password=pw));assert result.is_success,result.text
        sign_in_fresh_project_fixture(c,"package_api",pw)
        project,body,pin,hidden=create_package_project(c,"Selected package owner fixture")
        before=c.get("/api/workspace/research/library").json()
        preview=c.post(endpoint,json=body);assert preview.is_success,preview.text
        preview=preview.json();report=json.loads(preview["canonical_json"])
        assert preview["saved"] is None and c.get("/api/workspace/research/library").json()==before
        assert len(report["artifacts"])==2 and report["source_reports"][0]["evidence_sha256"]==pin["evidence_sha256"]
        assert "PKG hidden sentinel" not in preview["canonical_json"] and "PKG other unselected sentinel" not in preview["canonical_json"]
        assert canonical(report)[1]==preview["evidence_sha256"]
        assert c.post(endpoint,json=dict(body,expected_sha256="0"*64)).status_code==400
        assert c.post(endpoint,json=dict(body,selections=[dict(lab_id=project["layout"]["active"],panel_id=hidden)])).status_code==400
        # Separate note-only selected citation summary. Selecting the note
        # by itself still never implicitly includes its typed private refs.
        lab=project["layout"]["labs"][0];note,sheet,*_=lab["panels"]
        assert "citation_summaries" not in next(a for a in report["artifacts"] if a["tool"]=="notes")
        note_scope=dict(body,selections=[dict(lab_id=lab["id"],panel_id=note["id"])])
        no_cite=c.post(endpoint,json=note_scope);assert no_cite.is_success,no_cite.text
        assert c.post(endpoint,json=dict(note_scope,citation_selections=[])).json()==no_cite.json()
        assert json.loads(no_cite.json()["canonical_json"])["source_reports"]==[]
        ref=note["notebook"]["citations"][1]
        selected=dict(lab_id=lab["id"],panel_id=note["id"],index=1,ref_sha256=canonical(ref)[1])
        cite_scope=dict(note_scope,citation_selections=[selected])
        private_source=c.post("/api/workspace/research/read",json=dict(report_id=pin["report_id"]));assert private_source.is_success
        instrument=private_source.json()["report"]["instrument"]["id"]
        cite_preview=c.post(endpoint,json=cite_scope);assert cite_preview.is_success,cite_preview.text
        cite_preview=cite_preview.json();cite_raw=cite_preview["canonical_json"];cite_report=json.loads(cite_raw)
        assert cite_preview["citation_selections"]==[selected] and cite_report["citation_selections"]==[selected]
        assert cite_report["source_reports"]==[] and cite_report["artifacts"][0]["report_ids"]==[]
        summary=cite_report["artifacts"][0]["citation_summaries"][0]
        assert summary["ref_sha256"]==selected["ref_sha256"] and summary["projection_sha256"]==canonical(summary["summary"])[1]
        assert summary["summary"]["first_observed_day"]==ref["first"] and summary["summary"]["last_observed_day"]==ref["last"]
        assert summary["summary"]["source_evidence_sha256"]==pin["evidence_sha256"] and summary["summary"]["source_report_complete"] is False
        assert "bars" not in summary["summary"] and "report_id" not in summary["summary"] and "instrument_id" not in summary["summary"]
        assert pin["report_id"] not in cite_raw and instrument not in cite_raw
        assert c.post(endpoint,json=dict(cite_scope,expected_sha256="0"*64)).status_code==400
        assert c.post(endpoint,json=dict(cite_scope,citation_selections=[dict(selected,ref_sha256="0"*64)])).status_code==400
        assert c.post(endpoint,json=dict(cite_scope,citation_selections=[dict(selected,index=7)])).status_code==400
        assert c.post(endpoint,json=dict(cite_scope,citation_selections=[selected,selected])).status_code==400
        assert c.post(endpoint,json=dict(cite_scope,selections=body["selections"])).status_code==400
        assert c.post(endpoint,json=dict(cite_scope,selections=[dict(lab_id=lab["id"],panel_id=sheet["id"])] )).status_code==400
        assert c.post(endpoint,json=dict(cite_scope,selections=[dict(lab_id=lab["id"],panel_id=hidden)],citation_selections=[dict(selected,panel_id=hidden)])).status_code==400
        cite_saved=c.post(endpoint,json=dict(cite_scope,expected_sha256=cite_preview["evidence_sha256"]));assert cite_saved.is_success,cite_saved.text
        citation_package=cite_saved.json()["saved"]["report_id"]
        assert cite_saved.json()["canonical_json"]==cite_raw
        cite_grant=c.post("/api/workspace/research/shares/create",json=dict(report_id=citation_package,recipient="bob"));assert cite_grant.is_success,cite_grant.text
        cite_share=cite_grant.json()["share_id"]
        login("alice")
        assert c.post(endpoint,json=cite_scope).status_code==404 and c.post("/api/workspace/research/shares/read",json=dict(share_id=cite_share)).status_code==404
        login("bob")
        received=c.post("/api/workspace/research/shares/read",json=dict(share_id=cite_share));assert received.is_success,received.text
        assert received.json()["report"]==cite_report and received.json()["evidence_sha256"]==cite_preview["evidence_sha256"]
        for private in (pin["report_id"],citation_package):
            assert c.post("/api/workspace/research/read",json=dict(report_id=private)).status_code==404
        login("package_api")
        assert c.post("/api/workspace/research/shares/revoke",json=dict(share_id=cite_share)).is_success
        login("bob");assert c.post("/api/workspace/research/shares/read",json=dict(share_id=cite_share)).status_code==404
        login("package_api")
        print("EXPLICIT NOTEBOOK CITATION PACKAGE PG PASS: default absent, exact selected range metadata, no private IDs/rows, stale/hidden/foreign/collision denial, exact recipient read and revoke",flush=True)
        # Historical drawing metadata is independently opted in and never replaced by current drawings.
        chart_ref=note["notebook"]["citations"][2]
        chart_selected=dict(lab_id=lab["id"],panel_id=note["id"],index=2,ref_sha256=canonical(chart_ref)[1])
        chart_scope=dict(note_scope,citation_selections=[chart_selected])
        chart_preview=c.post(endpoint,json=chart_scope);assert chart_preview.is_success,chart_preview.text
        chart_preview=chart_preview.json();chart_raw=chart_preview["canonical_json"];chart_report=json.loads(chart_raw)
        chart_summary=chart_report["artifacts"][0]["citation_summaries"][0]["summary"]
        assert chart_summary["revision"]==chart_ref["revision"] and chart_summary["source_evidence_sha256"]==chart_ref["evidence_sha256"]
        assert chart_summary["source_created_at"]==chart_ref["created_at"] and chart_report["source_reports"]==[]
        assert chart_ref["instrument_id"] not in chart_raw and "789123" not in chart_raw and "654321" not in chart_raw and "anchors" not in chart_raw
        assert c.post(endpoint,json=dict(chart_scope,citation_selections=[dict(chart_selected,ref_sha256="0"*64)])).status_code==400
        assert c.post(endpoint,json=dict(chart_scope,selections=[dict(lab_id=lab["id"],panel_id=hidden)],citation_selections=[dict(chart_selected,panel_id=hidden)])).status_code==400
        chart_saved=c.post(endpoint,json=dict(chart_scope,expected_sha256=chart_preview["evidence_sha256"]));assert chart_saved.is_success,chart_saved.text
        chart_id=chart_saved.json()["saved"]["report_id"]
        chart_grant=c.post("/api/workspace/research/shares/create",json=dict(report_id=chart_id,recipient="bob"));assert chart_grant.is_success,chart_grant.text
        chart_share=chart_grant.json()["share_id"]
        login("alice");assert c.post(endpoint,json=chart_scope).status_code==404
        login("bob")
        chart_received=c.post("/api/workspace/research/shares/read",json=dict(share_id=chart_share));assert chart_received.is_success,chart_received.text
        assert chart_received.json()["report"]==chart_report and chart_received.json()["evidence_sha256"]==chart_preview["evidence_sha256"]
        assert c.post("/api/workspace/labs/citations/chart-drawing",json={k:v for k,v in chart_ref.items() if k!="kind"}).status_code==404
        login("package_api");assert c.post("/api/workspace/research/shares/revoke",json=dict(share_id=chart_share)).is_success
        login("bob");assert c.post("/api/workspace/research/shares/read",json=dict(share_id=chart_share)).status_code==404
        login("package_api")
        print("EXPLICIT HISTORICAL CHART CITATION PACKAGE PG PASS: retained prior revision, metadata only, stale/hidden/foreign denied, recipient read/revoke",flush=True)
        later=c.post("/api/workspace/labs/projects/save",json=dict(project,revision=1,name="New current package fixture"));assert later.is_success,later.text
        assert c.post(endpoint,json=body).json()==preview
        assert c.post(endpoint,json=dict(body,revision=2)).status_code==400
        saved=c.post(endpoint,json=dict(body,expected_sha256=preview["evidence_sha256"]));assert saved.is_success,saved.text
        saved=saved.json();rid=saved["saved"]["report_id"]
        assert c.post(endpoint,json=dict(body,expected_sha256=preview["evidence_sha256"])).json()==saved
        exact=c.post("/api/workspace/research/read",json=dict(report_id=rid));assert exact.is_success
        assert exact.json()["canonical_json"]==preview["canonical_json"]
        grant=c.post("/api/workspace/research/shares/create",json=dict(report_id=rid,recipient="bob"));assert grant.is_success,grant.text
        grant=grant.json();share=grant["share_id"]
        login("alice")
        assert c.post(endpoint,json=body).status_code==404
        assert c.post("/api/workspace/research/shares/read",json=dict(share_id=share)).status_code==404
        assert c.post("/api/workspace/research/shares/create",json=dict(report_id=rid,recipient="bob")).status_code==404
        login("bob")
        shared=c.post("/api/workspace/research/shares/read",json=dict(share_id=share));assert shared.is_success,shared.text
        shared=shared.json();assert shared["report"]==report and shared["evidence_sha256"]==preview["evidence_sha256"] and shared["permission"]=="read_only"
        assert c.post("/api/workspace/research/read",json=dict(report_id=rid)).status_code==404
        assert c.post("/api/workspace/research/shares/revoke",json=dict(share_id=share)).status_code==404
        login("package_api")
        revoked=c.post("/api/workspace/research/shares/revoke",json=dict(share_id=share));assert revoked.is_success
        login("bob");assert c.post("/api/workspace/research/shares/read",json=dict(share_id=share)).status_code==404
    print("SELECTED PROJECT PACKAGE PG PASS: exact historical revision, selected notes/sheet and pinned source, private idempotence, stale hash, foreign read and revoke",flush=True)

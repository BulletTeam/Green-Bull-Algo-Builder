"""Selected visible revision package: exact evidence and fail-closed disclosure."""
from copy import deepcopy
from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.project_package import build_package,validate_scope
from gb_backend.ai.research_evidence import canonical

def fixture():
    project,lab,note,sheet,hidden,other,pin=[str(uuid4()) for _ in range(7)]
    member=dict(exchange="NSE",symbol="PKGFIXTURE",weight="1")
    panels=[dict(id=note,tool="notes",wide=False,note="ONLY SELECTED NOTES"),
            dict(id=sheet,tool="sheet",wide=False,note="",cells={"A1":"15"},sheet_pins=[pin]),
            dict(id=hidden,tool="notes",wide=False,note="HIDDEN PRIVATE DATA",collapsed=True),
            dict(id=other,tool="notes",wide=False,note="UNSELECTED PRIVATE DATA")]
    layout=dict(active=lab,labs=[dict(id=lab,name="Package Lab",kind="stock",members=[member],strategy=None,panels=panels)])
    p=dict(project_id=project,revision=2,name="Package fixture",saved_at="2026-01-01T10:00:00+00:00",layout=layout,live=False,execution_eligible=False)
    p=dict(p,evidence_sha256=canonical(p)[1],current=False)
    body=dict(project_id=project,revision=2,project_sha256=p["evidence_sha256"],
              selections=[dict(lab_id=lab,panel_id=x) for x in (sheet,note)],expected_sha256=None)
    r=dict(exchange="NSE",symbol="PKGFIXTURE",timeframe="daily",bars=[dict(day="2025-01-01",close="15")],live=False,execution_eligible=False)
    receipt=dict(private=True,report_id=pin,evidence_sha256=canonical(r)[1],created_at="2026-01-01T10:00:00+00:00",report=r)
    return p,body,receipt

def resign(p,body):
    p["evidence_sha256"]=canonical({k:v for k,v in p.items() if k not in ("current","evidence_sha256")})[1]
    body["project_sha256"]=p["evidence_sha256"]

class SelectedPackageTest(TestCase):
    def test_selected_and_exact_source_only_deterministic(self):
        p,body,r=fixture()
        result,raw,digest=build_package(body,p,lambda _:r)
        self.assertEqual(len(result["artifacts"]),2)
        self.assertEqual(result["source_reports"][0]["report"],r["report"])
        self.assertEqual(result["source_reports"][0]["evidence_sha256"],r["evidence_sha256"])
        self.assertEqual(result["source_reports"][0]["projection_sha256"],canonical(result["source_reports"][0]["report"])[1])
        self.assertFalse(result["source_reports"][0]["source_report_complete"])
        self.assertIn("ONLY SELECTED",raw)
        for excluded in ("HIDDEN PRIVATE DATA","UNSELECTED PRIVATE DATA",p["layout"]["labs"][0]["panels"][2]["id"],p["layout"]["labs"][0]["panels"][3]["id"]):
            self.assertNotIn(excluded,raw)
        self.assertEqual(build_package(dict(body,selections=list(reversed(body["selections"]))),p,lambda _:r),(result,raw,digest))
        self.assertFalse(result["complete_project"]);self.assertFalse(result["execution_eligible"])
    def test_hidden_foreign_duplicate_stale_and_tampered_rejected(self):
        p,body,r=fixture()
        hidden=p["layout"]["labs"][0]["panels"][2]["id"]
        for change in (dict(selections=[dict(lab_id=p["layout"]["active"],panel_id=hidden)]),dict(project_sha256="0"*64),
                       dict(selections=body["selections"]*2),dict(project_id=str(uuid4())),dict(revision=1)):
            with self.subTest(change=change),self.assertRaises(ValueError):build_package(dict(body,**change),p,lambda _:r)
        for bad in (dict(r,private=False),dict(r,evidence_sha256="0"*64),dict(r,report_id=str(uuid4()))):
            with self.assertRaises(ValueError):build_package(body,p,lambda _:bad)
        with self.assertRaises(PermissionError):build_package(body,p,lambda _:(_ for _ in ()).throw(PermissionError("foreign")))
    def test_selected_credentials_and_missing_link_rejected(self):
        p,body,r=fixture();p["layout"]["labs"][0]["panels"][0]["note"]="password=secret-placeholder"
        resign(p,body)
        with self.assertRaisesRegex(ValueError,"credential-like"):build_package(body,p,lambda _:r)
        p,body,r=fixture();p["layout"]["labs"][0]["panels"][1]["cells"]={"A1":'=GB.CELL("'+str(uuid4())+'","A1")'}
        resign(p,body)
        with self.assertRaisesRegex(ValueError,"unselected panel"):build_package(body,p,lambda _:r)
        p["layout"]["labs"][0]["panels"][1]["cells"]={"A1":'=GB . CELL("'+str(uuid4())+'","A1")'}
        resign(p,body)
        with self.assertRaisesRegex(ValueError,"unselected panel"):build_package(body,p,lambda _:r)
        p["layout"]["labs"][0]["panels"][1]["cells"]={"A1":'=GB.PRICE("GB.CELL")'}
        resign(p,body)
        self.assertEqual(len(build_package(body,p,lambda _:r)[0]["artifacts"]),2)
    def test_source_projection_omits_unknown_nested_private_fields(self):
        p,body,r=fixture()
        r["report"]["opaque_private_extension"]={"owner_id":"private-owner","access_token":"DO_NOT_COPY"}
        r["report"]["bars"][0]["opaque_private_row"]={"attachment_id":"DO_NOT_COPY"}
        r["report"]["account_id"]="DO_NOT_COPY"
        r["evidence_sha256"]=canonical(r["report"])[1]
        result,raw,_=build_package(body,p,lambda _:r)
        source=result["source_reports"][0]
        self.assertNotIn("DO_NOT_COPY",raw)
        self.assertEqual(source["evidence_sha256"],r["evidence_sha256"])
        self.assertNotEqual(source["projection_sha256"],source["evidence_sha256"])
        self.assertEqual(source["projection_sha256"],canonical(source["report"])[1])
        self.assertFalse(source["source_report_complete"])
    def test_unsupported_nested_private_report_rejected(self):
        p,body,r=fixture()
        for update in (dict(snapshot_kind="selected_lab_project_package_v1"),dict(live=True),dict(execution_eligible=True)):
            rr=deepcopy(r);rr["report"].update(update);rr["evidence_sha256"]=canonical(rr["report"])[1]
            with self.assertRaises(ValueError):build_package(body,p,lambda _:rr)


class ModeledIvSelectedPackageTest(TestCase):
    def fixture(self):
        from test_sheet_model_iv import fixture as source_fixture
        from gb_backend.ai.sheet_model_iv import prepare
        source,scope=source_fixture()
        source["created_at"]="2026-01-01T10:00:00+00:00"
        report=prepare(source,scope);rid=str(uuid4())
        modeled=dict(private=True,report_id=rid,evidence_sha256=canonical(report)[1],
                     created_at=source["created_at"],report=report)
        project,lab,first,second,note,hidden=[str(uuid4()) for _ in range(6)]
        citation=dict(kind="research_snapshot",report_id=source["report_id"],evidence_sha256=source["evidence_sha256"],created_at=source["created_at"])
        panels=[dict(id=first,tool="sheet",wide=False,note="",sheet_name="Pinned model",cells={"A1":'=GB.IV("'+rid+'")',"A2":"=A1*2"},sheet_pins=[rid]),
                dict(id=second,tool="sheet",wide=False,note="",sheet_name="Linked result",cells={"A1":'=GB.CELL("'+first+'","A2")'}),
                dict(id=note,tool="notes",wide=False,note="Public selected authored note",notebook=dict(title="Model question",tags=[],hypothesis="",decision="",tasks=[],reports=[],citations=[citation])),
                dict(id=hidden,tool="notes",wide=False,note="HIDDEN MODEL NOTE",collapsed=True)]
        layout=dict(active=lab,labs=[dict(id=lab,name="Model evidence",kind="options",members=[],strategy=None,panels=panels)])
        project=dict(project_id=project,revision=1,name="Modeled IV package fixture",saved_at=source["created_at"],layout=layout,live=False,execution_eligible=False)
        project.update(evidence_sha256=canonical(project)[1],current=True)
        body=dict(project_id=project["project_id"],revision=1,project_sha256=project["evidence_sha256"],
                  selections=[dict(lab_id=lab,panel_id=x) for x in (first,second,note)],expected_sha256=None)
        return project,body,modeled,source

    def test_model_projection_alias_and_exact_linked_selection(self):
        p,body,model,source=self.fixture();receipts={r["report_id"]:r for r in (model,source)}
        result,raw,digest=build_package(body,p,receipts.__getitem__)
        alias="MODEL_IV_SHA256:"+model["evidence_sha256"]
        pin=result["source_reports"][0]
        self.assertEqual(pin["source_ref"],alias)
        self.assertNotIn("report_id",pin);self.assertFalse(pin["source_report_complete"])
        self.assertEqual(pin["evidence_sha256"],model["evidence_sha256"])
        self.assertEqual(pin["projection_sha256"],canonical(pin["report"])[1])
        self.assertEqual(pin["report"]["source_receipt"]["evidence_sha256"],source["evidence_sha256"])
        self.assertEqual(pin["report"]["implied_volatility_pct"],model["report"]["implied_volatility_pct"])
        self.assertFalse(pin["report"]["provider_reported"])
        self.assertFalse(pin["report"]["point_in_time_verified"])
        self.assertNotIn("option_row",pin["report"]["source_receipt"]);self.assertNotIn("spot_row",pin["report"]["source_receipt"])
        self.assertNotIn("report_id",pin["report"]["source_receipt"]);self.assertNotIn("bars",pin["report"])
        self.assertNotIn(model["report_id"],raw);self.assertNotIn(source["report_id"],raw)
        self.assertNotIn("HIDDEN MODEL NOTE",raw);self.assertNotIn("citations",next(a["notebook"] for a in result["artifacts"] if a["tool"]=="notes"))
        sheet=next(a for a in result["artifacts"] if a.get("sheet",{}).get("sheet_name")=="Pinned model")
        self.assertEqual(sheet["report_ids"],[]);self.assertEqual(sheet["model_source_refs"],[alias])
        self.assertEqual(sheet["sheet"]["cells"]["A1"],'=GB.IV("'+alias+'")')
        self.assertEqual(sheet["sheet"]["formula_mode"],"package_local_display_only")
        self.assertEqual(build_package(dict(body,selections=list(reversed(body["selections"]))),p,receipts.__getitem__),(result,raw,digest))

    def test_owner_scope_tamper_hidden_missing_and_no_implicit_disclosure(self):
        p,body,model,source=self.fixture();receipts={r["report_id"]:r for r in (model,source)}
        lab=p["layout"]["labs"][0];first,linked,note,hidden=lab["panels"]
        for selections in ([dict(lab_id=lab["id"],panel_id=linked["id"])],
                           [dict(lab_id=lab["id"],panel_id=hidden["id"])]):
            with self.assertRaises(ValueError):build_package(dict(body,selections=selections),p,receipts.__getitem__)
        for update in (dict(private=False),dict(evidence_sha256="0"*64),dict(report_id=str(uuid4()))):
            bad=dict(receipts);bad[source["report_id"]]=dict(source,**update)
            with self.assertRaises(ValueError):build_package(body,p,bad.__getitem__)
        with self.assertRaises(KeyError):build_package(body,p,{model["report_id"]:model}.__getitem__)
        bad=deepcopy(model);bad["report"]["source_receipt"]["option_row"]["close"]="999"
        bad["report"]["source_receipt"]["option_row_sha256"]=canonical(bad["report"]["source_receipt"]["option_row"])[1]
        bad["evidence_sha256"]=canonical(bad["report"])[1]
        with self.assertRaises(ValueError):build_package(body,p,{model["report_id"]:bad,source["report_id"]:source}.__getitem__)
        for mutate in (lambda sheet,note:sheet["cells"].update(A1="123"),
                       lambda sheet,note:sheet["sheet_pins"].append(source["report_id"]),
                       lambda sheet,note:note.update(note="Private alias "+source["report_id"]),
                       lambda sheet,note:sheet["cells"].update(A3='=GB.PRICE("'+model["report_id"]+'")'),
                       lambda sheet,note:note["notebook"]["reports"].append(model["report_id"])):
            modified=deepcopy(p);new_scope=deepcopy(body);panels=modified["layout"]["labs"][0]["panels"]
            mutate(panels[0],panels[2]);resign(modified,new_scope)
            with self.assertRaises(ValueError):build_package(new_scope,modified,receipts.__getitem__)


class ExplicitNotebookCitationSummaryTest(TestCase):
    def fixture(self):
        from test_scan_result_snapshot import ScanResultSnapshotTests
        from gb_backend.ai.research_artifacts import retained_scan_matches
        p,body,source=fixture();lab=p["layout"]["labs"][0];note,sheet,hidden,_=lab["panels"]
        instrument=str(uuid4())
        source["report"].update(source="stored_yahoo_daily",as_of="2025-01-01",instrument=dict(id=instrument))
        source["evidence_sha256"]=canonical(source["report"])[1]
        snapshot=dict(kind="research_snapshot",report_id=source["report_id"],evidence_sha256=source["evidence_sha256"],created_at=source["created_at"])
        daily=dict(snapshot,kind="research_range",first="2025-01-01",last="2025-01-01")
        scan_fixture=ScanResultSnapshotTests();scan_fixture.setUp()
        scan=scan_fixture.receipt([scan_fixture.ids[0],scan_fixture.ids[1]])
        scan["created_at"]=source["created_at"]
        match=retained_scan_matches(scan)[0]["ref"]
        strategy=dict(kind="strategy_revision",strategy_id=str(uuid4()),snapshot_hash="a"*64)
        note["notebook"]=dict(title="Evidence note",tags=[],hypothesis="",decision="",tasks=[],reports=[],citations=[snapshot,daily,match,strategy])
        body["selections"]=[dict(lab_id=lab["id"],panel_id=note["id"])]
        resign(p,body)
        receipts={x["report_id"]:x for x in (source,scan)}
        choices=[dict(lab_id=lab["id"],panel_id=note["id"],index=i,ref_sha256=canonical(ref)[1]) for i,ref in enumerate(note["notebook"]["citations"])]
        return p,body,receipts,choices,instrument

    def test_explicit_summary_exact_hash_and_legacy_empty_unchanged(self):
        p,body,receipts,choices,instrument=self.fixture();load=receipts.__getitem__
        legacy=build_package(body,p,lambda _:self.fail("default citation read"))
        self.assertEqual(build_package(dict(body,citation_selections=[]),p,lambda _:self.fail("empty citation read")),legacy)
        self.assertNotIn("citation_selections",legacy[0]);self.assertNotIn("citation_summaries",legacy[0]["artifacts"][0])
        selected=[choices[1],choices[2]]
        result,raw,digest=build_package(dict(body,citation_selections=selected),p,load)
        self.assertEqual(result["citation_selections"],selected);self.assertEqual(result["source_reports"],[])
        self.assertEqual(result["artifacts"][0]["report_ids"],[])
        self.assertNotIn("citations",result["artifacts"][0]["notebook"])
        summaries=result["artifacts"][0]["citation_summaries"]
        self.assertEqual([x["index"] for x in summaries],[1,2])
        for chosen,summary in zip(selected,summaries):
            self.assertEqual(summary["ref_sha256"],chosen["ref_sha256"])
            self.assertEqual(summary["projection_sha256"],canonical(summary["summary"])[1])
            for k in ("report_id","instrument_id","bars","row","conditions","close","volume"):
                self.assertNotIn(k,summary["summary"])
        self.assertEqual(summaries[0]["summary"]["first_observed_day"],"2025-01-01")
        self.assertEqual(summaries[1]["summary"]["state"],"match")
        ref=p["layout"]["labs"][0]["panels"][0]["notebook"]["citations"][2]
        self.assertEqual(summaries[1]["summary"]["scan_row_sha256"],ref["row_sha256"])
        for private in [*receipts,instrument,ref["instrument_id"]]:
            self.assertNotIn(private,raw)
        self.assertEqual(build_package(dict(body,citation_selections=list(reversed(selected))),p,load),(result,raw,digest))
        snap=build_package(dict(body,citation_selections=[choices[0]]),p,load)[0]
        self.assertEqual(snap["artifacts"][0]["citation_summaries"][0]["summary"]["kind"],"research_snapshot")

    def test_hidden_foreign_stale_collision_and_unsupported_denied(self):
        p,body,receipts,choices,instrument=self.fixture();load=receipts.__getitem__
        lab=p["layout"]["labs"][0];note,sheet,hidden,_=lab["panels"];selection=choices[0]
        for selected in ([dict(selection,ref_sha256="0"*64)],[dict(selection,index=7)],[selection,selection],
                         [dict(selection,index=True)],[choices[3]]):
            with self.assertRaises(ValueError):build_package(dict(body,citation_selections=selected),p,load)
        for selected_panel in (sheet,hidden):
            modified=dict(body,selections=[dict(lab_id=lab["id"],panel_id=selected_panel["id"])],
                          citation_selections=[dict(selection,panel_id=selected_panel["id"])])
            with self.assertRaises(ValueError):build_package(modified,p,load)
        with self.assertRaises(ValueError):build_package(dict(body,selections=[dict(lab_id=lab["id"],panel_id=sheet["id"])],citation_selections=[selection]),p,load)
        with self.assertRaises(ValueError):build_package(dict(body,selections=[*body["selections"],dict(lab_id=lab["id"],panel_id=sheet["id"])],citation_selections=[selection]),p,load)
        rid=note["notebook"]["citations"][0]["report_id"];source=receipts[rid]
        for bad in (dict(source,private=False),dict(source,evidence_sha256="0"*64),dict(source,created_at="2026-02-01T00:00:00Z"),dict(source,report_id=str(uuid4()))):
            with self.assertRaises(ValueError):build_package(dict(body,citation_selections=[selection]),p,dict(receipts,**{rid:bad}).__getitem__)
        with self.assertRaises(KeyError):build_package(dict(body,citation_selections=[selection]),p,{}.__getitem__)
        for private in (rid,instrument):
            changed=deepcopy(p);scope=deepcopy(body);changed["layout"]["labs"][0]["panels"][0]["note"]="Private identity "+private
            resign(changed,scope)
            with self.assertRaises(ValueError):build_package(dict(scope,citation_selections=[selection]),changed,load)
        # A re-signed row with different matched identity cannot satisfy the
        # exact immutable citation even if the caller supplies a new digest.
        changed=deepcopy(p);scope=deepcopy(body);ref=changed["layout"]["labs"][0]["panels"][0]["notebook"]["citations"][2]
        ref["row_sha256"]="0"*64;resign(changed,scope)
        with self.assertRaises(ValueError):build_package(dict(scope,citation_selections=[dict(choices[2],ref_sha256=canonical(ref)[1])]),changed,load)


class HistoricalChartCitationSummaryTest(TestCase):
    def test_exact_metadata_and_fail_closed(self):
        p,body,_=fixture();lab=p["layout"]["labs"][0];note=lab["panels"][0]
        iid=str(uuid4());stamp="2026-01-01T10:00:00+00:00"
        drawings=[dict(kind="horizontal",anchors=[dict(time_ms=1767261600000,price=789123)])]
        payload=dict(instrument_id=iid,revision=1,created_at=stamp,drawings=drawings)
        ref=dict(kind="chart_drawing_revision",instrument_id=iid,revision=1,created_at=stamp,evidence_sha256=canonical(payload)[1])
        receipt=dict(ref=ref,drawings=drawings,private=True,execution_eligible=False)
        note["notebook"]=dict(title="Historical drawing",tags=[],hypothesis="",decision="",tasks=[],reports=[],citations=[ref])
        body["selections"]=[dict(lab_id=lab["id"],panel_id=note["id"])]
        resign(p,body)
        choice=dict(lab_id=lab["id"],panel_id=note["id"],index=0,ref_sha256=canonical(ref)[1])
        scope=dict(body,citation_selections=[choice])
        def none(_):self.fail("unexpected market source lookup")
        legacy=build_package(body,p,none,load_chart=none)
        self.assertEqual(build_package(dict(body,citation_selections=[]),p,none,load_chart=none),legacy)
        report,raw,_=build_package(scope,p,none,load_chart=lambda exact:receipt if exact==ref else None)
        summary=report["artifacts"][0]["citation_summaries"][0]["summary"]
        self.assertEqual(summary["source_evidence_sha256"],ref["evidence_sha256"])
        self.assertEqual(summary["revision"],1);self.assertEqual(summary["source_created_at"],stamp)
        self.assertNotIn(iid,raw);self.assertNotIn("789123",raw);self.assertNotIn("anchors",raw)
        self.assertEqual(report["source_reports"],[])
        for bad in (None,dict(receipt,private=False),dict(receipt,execution_eligible=True),
                    dict(receipt,ref=dict(ref,revision=2)),dict(receipt,drawings=[])):
            with self.assertRaises(ValueError):build_package(scope,p,none,load_chart=lambda _:bad)
        with self.assertRaises(ValueError):build_package(scope,p,none)
        note["note"]="Forbidden identity "+iid;resign(p,body)
        with self.assertRaisesRegex(ValueError,"private citation identity"):
            build_package(dict(body,citation_selections=[choice]),p,none,load_chart=lambda _:receipt)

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

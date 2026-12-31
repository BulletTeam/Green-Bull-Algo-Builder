"""Actual selected project package normal 390px Quant UI, disposable owners only."""
import socket,subprocess,threading,time,json,hashlib
import uvicorn
from starlette.testclient import TestClient
from playwright.sync_api import sync_playwright,expect
from broker_vault import load_key
from pg_identity import PgIdentity
from desk_identity_api import create_app
from pg_project_package_ci import create_package_project
from pg_disposable_fixture_identity import sign_in_fresh_project_fixture

def exercise_project_package_browser(pools,directory,root,*,chromium_executable=None):
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    tmp_origin="https://desk.example";pw="ci-fixture-password-123";name="Selected package phone fixture"
    with TestClient(create_app(None,tmp_origin,auth=auth),base_url=tmp_origin,headers={"Origin":tmp_origin}) as test:
        sign_in_fresh_project_fixture(test,"package_phone",pw)
        project,scope,pin,_=create_package_project(test,name)
    cert=root/"project-package-cert.pem";key=root/"project-package-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1",
                    "-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];origin=f"https://127.0.0.1:{port}"
    server=uvicorn.Server(uvicorn.Config(create_app(None,origin,auth=auth,quant_test_build=True),host="127.0.0.1",port=port,
        ssl_certfile=str(cert),ssl_keyfile=str(key),log_level="error",access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        with sync_playwright() as playwright:
            opts={"headless":True}
            if chromium_executable is not None:opts["executable_path"]=chromium_executable
            browser=playwright.chromium.launch(**opts)
            ctx=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True,accept_downloads=True)
            try:
                p=ctx.new_page();errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin+"/quant-lab")
                expect(p.locator("#auth")).to_be_visible()
                p.locator("#login").get_by_label("Username").fill("package_phone");p.locator("#login").get_by_label("Password").fill(pw)
                p.locator("#login").get_by_role("button",name="Sign in",exact=True).click()
                expect(p.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
                from pg_workspace_browser import _open_quant_page
                _open_quant_page(p,"Labs")
                p.locator("#dockListProjects").click()
                expect(p.locator("#dockProjects")).to_contain_text(name)
                p.locator("#dockProjects").select_option(project["project_id"])
                p.locator("#dockOpenProject").click()
                expect(p.locator("#dockProjectName")).to_have_value(name)
                p.locator("#dockLoadRevisions").click()
                expect(p.locator("#dockRevisions")).to_have_value("1")
                p.locator("#dockPreparePackage").click()
                choices=p.locator("#dockPackageChoices")
                expect(choices.get_by_role("checkbox")).to_have_count(3)
                expect(choices).not_to_contain_text("PKG hidden sentinel")
                expect(p.locator("#dockPackagePreview")).to_be_disabled()
                choices.get_by_label("PKG visible chosen note",exact=False).check()
                # The parent note checkbox must not opt into its citations.
                cite=choices.get_by_label("Redacted research range citation 2",exact=False)
                expect(cite).to_be_visible();expect(cite).not_to_be_checked()
                cite.check()
                with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/package")) as summary_preview:
                    p.locator("#dockPackagePreview").click()
                assert summary_preview.value.ok,summary_preview.value.text()
                summary_packet=summary_preview.value.json();summary_raw=summary_packet["canonical_json"];summary_report=json.loads(summary_raw)
                assert len(summary_report["citation_selections"])==1 and summary_report["source_reports"]==[]
                assert summary_report["citation_selections"][0]["index"]==1
                assert summary_report["artifacts"][0]["citation_summaries"][0]["summary"]["kind"]=="research_range"
                assert "bars" not in summary_report["artifacts"][0]["citation_summaries"][0]["summary"]
                assert pin["report_id"] not in summary_raw
                expect(p.locator("#dockPackageStatus")).to_contain_text("Preview only")
                expect(p.locator("#dockPackageReview")).to_contain_text("first_observed_day")
                expect(p.locator("#dockPackageReview")).not_to_contain_text(pin["report_id"])
                cite.uncheck();expect(p.locator("#dockPackageSave")).to_be_disabled()
                expect(p.locator("#dockPackageDownload")).to_be_disabled()
                # Parent deselection clears child authorization, even if checked.
                cite.check();choices.get_by_label("PKG visible chosen note",exact=False).uncheck()
                choices.get_by_label("PKG visible chosen note",exact=False).check();expect(cite).not_to_be_checked()
                print("ACTUAL MOBILE EXPLICIT NOTEBOOK CITATION PACKAGE PASS: opt-in only, exact redacted selected range, private ID/rows absent, child/parent invalidation",flush=True)
                chart=choices.get_by_label("Redacted historical chart revision citation 3",exact=False)
                expect(chart).to_be_visible();expect(chart).not_to_be_checked()
                chart.check()
                with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/package")) as chart_preview:
                    p.locator("#dockPackagePreview").click()
                assert chart_preview.value.ok,chart_preview.value.text()
                chart_raw=chart_preview.value.json()["canonical_json"];chart_report=json.loads(chart_raw)
                chart_ref=project["layout"]["labs"][0]["panels"][0]["notebook"]["citations"][2]
                chart_summary=chart_report["artifacts"][0]["citation_summaries"][0]["summary"]
                assert chart_summary["source_evidence_sha256"]==chart_ref["evidence_sha256"] and chart_summary["revision"]==chart_ref["revision"]
                assert chart_ref["instrument_id"] not in chart_raw and "anchors" not in chart_raw and "789123" not in chart_raw
                expect(p.locator("#dockPackageStatus")).to_contain_text("Preview only")
                chart.uncheck();expect(p.locator("#dockPackageSave")).to_be_disabled()
                print("ACTUAL MOBILE HISTORICAL CHART CITATION PACKAGE PASS: explicit prior revision metadata only; private UUID/points absent",flush=True)
                choices.get_by_label("PKG chosen sheet",exact=False).check()
                with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/package")) as selected:
                    p.locator("#dockPackagePreview").click()
                assert selected.value.ok,selected.value.text()
                r=selected.value.json()
                assert "citation_selections" not in json.loads(r["canonical_json"])
                expect(p.locator("#dockPackageStatus")).to_contain_text("Preview only")
                expect(p.locator("#dockPackageReview")).to_contain_text("PKG visible chosen note")
                expect(p.locator("#dockPackageReview")).not_to_contain_text("PKG other unselected sentinel")
                expect(p.locator("#dockPackageReview")).not_to_contain_text("PKG hidden sentinel")
                expect(p.locator("#dockPackageReview")).to_contain_text(pin["evidence_sha256"])
                with p.expect_download() as downloaded:p.locator("#dockPackageDownload").click()
                data=json.loads(downloaded.value.path().read_text())
                assert data["canonical_json"]==r["canonical_json"]
                assert hashlib.sha256(data["canonical_json"].encode()).hexdigest()==r["evidence_sha256"]
                # Changing any selection invalidates the exact reviewed packet.
                choices.get_by_label("PKG chosen sheet",exact=False).uncheck()
                expect(p.locator("#dockPackageSave")).to_be_disabled()
                choices.get_by_label("PKG chosen sheet",exact=False).check()
                p.locator("#dockPackagePreview").click()
                expect(p.locator("#dockPackageStatus")).to_contain_text(r["evidence_sha256"])
                p.once("dialog",lambda d:d.accept())
                with p.expect_response(lambda x:x.url.endswith("/api/workspace/labs/projects/package")) as saved:
                    p.locator("#dockPackageSave").click()
                assert saved.value.ok,saved.value.text()
                assert saved.value.json()["canonical_json"]==r["canonical_json"]
                expect(p.locator("#dockPackageStatus")).to_contain_text("Saved privately")
                _open_quant_page(p,"Analysis")
                p.locator("#labLibraryRefresh").click()
                row=p.locator("#labLibrary article").filter(has_text="Selected project: "+name)
                expect(row).to_have_count(1)
                row.get_by_role("button",name="View saved evidence",exact=True).click()
                expect(p.locator("#labDetailBody")).to_contain_text("Immutable selected project package")
                expect(p.locator("#labDetailBody")).to_contain_text(r["evidence_sha256"])
                assert not errors,errors
                print("ACTUAL MOBILE SELECTED PROJECT PACKAGE PASS: explicit visible selection, exact preview/download, stale invalidation, private save and Research Library reopen",flush=True)
            finally:ctx.close();browser.close()
    finally:server.should_exit=True;thread.join(15);sock.close()

"""Normal phone Quant spreadsheet exact modeled IV acceptance on disposable PG."""
import socket,subprocess,threading,time,json,hashlib
import uvicorn
from starlette.testclient import TestClient
from playwright.sync_api import sync_playwright,expect
from broker_vault import load_key
from pg_identity import PgIdentity
from desk_identity_api import create_app
from pg_sheet_model_iv_ci import save_model_iv_source,create_model_iv_package_project
from pg_disposable_fixture_identity import sign_in_fresh_project_fixture

def exercise_sheet_model_iv_browser(pools,directory,root,series,*,chromium_executable=None):
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    tmp_origin="https://desk.example";pw="ci-fixture-password-123"
    with TestClient(create_app(None,tmp_origin,auth=auth),base_url=tmp_origin,headers={"Origin":tmp_origin}) as test:
        assert test.post("/api/auth/login",json={"username":"alice","password":pw}).status_code==200
        source,archive=save_model_iv_source(test,series)
    name="Selected model IV phone fixture"
    with TestClient(create_app(None,tmp_origin,auth=auth),base_url=tmp_origin,headers={"Origin":tmp_origin}) as test:
        sign_in_fresh_project_fixture(test,"model_iv_package_phone",pw)
        package_source,package_archive=save_model_iv_source(test,series)
        scope=dict(report_id=package_source["report_id"],series_id=series,close_ms=package_archive["timeline"][-1],rate_pct="6",expiry_cutoff_ist="15:30",expected_sha256=None)
        endpoint="/api/workspace/labs/sheet/model-iv"
        preview=test.post(endpoint,json=scope);assert preview.is_success,preview.text
        saved=test.post(endpoint,json=dict(scope,expected_sha256=preview.json()["evidence_sha256"]));assert saved.is_success,saved.text
        model=dict(saved.json()["saved"],evidence_sha256=saved.json()["evidence_sha256"])
        package,_=create_model_iv_package_project(test,name,package_source,model)
    cert=root/"sheet-model-iv-cert.pem";key=root/"sheet-model-iv-key.pem"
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
            ctx=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
            try:
                p=ctx.new_page();errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin+"/quant-lab");expect(p.locator("#auth")).to_be_visible()
                p.locator("#login").get_by_label("Username").fill("alice");p.locator("#login").get_by_label("Password").fill(pw)
                p.locator("#login").get_by_role("button",name="Sign in",exact=True).click()
                expect(p.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
                from pg_workspace_browser import _open_quant_page
                _open_quant_page(p,"Labs")
                for _ in range(4):
                    close=p.get_by_role("button",name="Close Lab",exact=True)
                    if not close.count():break
                    p.once("dialog",lambda d:d.accept());close.click()
                p.locator("#dockKind").select_option("options");p.locator("#dockNew").click()
                p.locator("#dockTools").get_by_role("button",name="Research Spreadsheet",exact=True).click()
                panel=p.locator("#dockCanvas .dock-panel").filter(has_text="Research Spreadsheet")
                panel.get_by_role("button",name="Load saved option archive snapshots",exact=True).click()
                src=panel.get_by_label("Saved option replay source",exact=True)
                expect(src).to_contain_text("FINNIFTY")
                src.select_option(source["report_id"])
                c=panel.get_by_label("Exact retained option contract",exact=True)
                expect(c.locator("option")).to_have_count(2);c.select_option(series)
                m=panel.get_by_label("Exact matched close minute",exact=True)
                expect(m.locator("option")).to_have_count(2)
                m.select_option(str(archive["timeline"][-1]))
                panel.get_by_label("Explicit risk-free rate (%)",exact=True).fill("6")
                panel.get_by_label("Assumed expiry cutoff (IST HH:MM)",exact=True).fill("15:30")
                endpoint="/api/workspace/labs/sheet/model-iv"
                with p.expect_response(lambda r:r.url.endswith(endpoint)) as preview:
                    panel.get_by_role("button",name="Preview modeled IV",exact=True).click()
                assert preview.value.ok,preview.value.text()
                packet=preview.value.json();value=json.loads(packet["canonical_json"])["implied_volatility_pct"]
                assert abs(float(value)-20)<.15
                expect(panel).to_contain_text("not provider IV")
                p.once("dialog",lambda d:d.accept())
                with p.expect_response(lambda r:r.url.endswith(endpoint)) as saved:
                    panel.get_by_role("button",name="Pin modeled IV and insert formula",exact=True).click()
                assert saved.value.ok,saved.value.text()
                rid=saved.value.json()["saved"]["report_id"]
                expect(panel.get_by_label("Cell A1",exact=True)).to_have_value('=GB.IV("'+rid+'")')
                panel.get_by_label("Cell A2",exact=True).fill("=A1*2")
                with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/sheet/snapshot")) as calculated:
                    panel.get_by_role("button",name="Calculate sheet",exact=True).click()
                assert calculated.value.ok,calculated.value.text()
                actual=calculated.value.json()
                assert actual["cells"]["A1"]["value"]==value and actual["lineage"]["A2"][0]["source_report_sha256"]==source["evidence_sha256"]
                assert not errors,errors
                print("ACTUAL MOBILE MODELED IV SHEET PASS: selected exact private retained source/contract/minute, visible rate and nominal cutoff, canonical preview+pin, safe formula and dependent lineage",flush=True)
                package_phone=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True,accept_downloads=True)
                try:
                    q=package_phone.new_page();package_errors=[];q.on("pageerror",lambda ex:package_errors.append(str(ex)))
                    q.goto(origin+"/quant-lab");expect(q.locator("#auth")).to_be_visible()
                    q.locator("#login").get_by_label("Username").fill("model_iv_package_phone")
                    q.locator("#login").get_by_label("Password").fill(pw)
                    q.locator("#login").get_by_role("button",name="Sign in",exact=True).click()
                    expect(q.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
                    _open_quant_page(q,"Labs")
                    q.locator("#dockListProjects").click();expect(q.locator("#dockProjects")).to_contain_text(name)
                    q.locator("#dockProjects").select_option(package["project_id"])
                    q.locator("#dockOpenProject").click();expect(q.locator("#dockProjectName")).to_have_value(name)
                    q.locator("#dockLoadRevisions").click();expect(q.locator("#dockRevisions")).to_have_value("1")
                    q.locator("#dockPreparePackage").click();choices=q.locator("#dockPackageChoices")
                    expect(choices.get_by_role("checkbox")).to_have_count(3)
                    expect(choices).not_to_contain_text("HIDDEN model private sentinel")
                    linked=choices.get_by_label("Linked exact model",exact=False);linked.check()
                    with q.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/package")) as missing:
                        q.locator("#dockPackagePreview").click()
                    assert missing.value.status==400,missing.value.text()
                    expect(q.locator("#dockPackageSave")).to_be_disabled()
                    pinned=choices.get_by_label("Pinned exact model",exact=False);pinned.check()
                    choices.get_by_label("Selected model notes",exact=False).check()
                    with q.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/package")) as previewed:
                        q.locator("#dockPackagePreview").click()
                    assert previewed.value.ok,previewed.value.text()
                    packet=previewed.value.json();raw=packet["canonical_json"];projection=json.loads(raw)
                    alias="MODEL_IV_SHA256:"+model["evidence_sha256"]
                    expect(q.locator("#dockPackageStatus")).to_contain_text("Preview only")
                    expect(q.locator("#dockPackageReview")).to_contain_text(alias)
                    expect(q.locator("#dockPackageReview")).to_contain_text("display-only")
                    expect(q.locator("#dockPackageReview")).not_to_contain_text(model["report_id"])
                    expect(q.locator("#dockPackageReview")).not_to_contain_text(package_source["report_id"])
                    assert len(projection["source_reports"])==1 and projection["source_reports"][0]["source_ref"]==alias
                    assert "option_row" not in projection["source_reports"][0]["report"]["source_receipt"]
                    assert "spot_row" not in projection["source_reports"][0]["report"]["source_receipt"]
                    with q.expect_download() as downloaded:q.locator("#dockPackageDownload").click()
                    data=json.loads(downloaded.value.path().read_text())
                    assert data["canonical_json"]==raw and hashlib.sha256(raw.encode()).hexdigest()==packet["evidence_sha256"]
                    pinned.uncheck();expect(q.locator("#dockPackageSave")).to_be_disabled()
                    pinned.check();q.locator("#dockPackagePreview").click()
                    expect(q.locator("#dockPackageStatus")).to_contain_text(packet["evidence_sha256"])
                    q.once("dialog",lambda d:d.accept())
                    with q.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/package")) as stored:
                        q.locator("#dockPackageSave").click()
                    assert stored.value.ok,stored.value.text()
                    assert stored.value.json()["canonical_json"]==raw
                    expect(q.locator("#dockPackageStatus")).to_contain_text("Saved privately")
                    _open_quant_page(q,"Analysis");q.locator("#labLibraryRefresh").click()
                    row=q.locator("#labLibrary article").filter(has_text="Selected project: "+name)
                    expect(row).to_have_count(1);row.get_by_role("button",name="View saved evidence",exact=True).click()
                    expect(q.locator("#labDetailBody")).to_contain_text(packet["evidence_sha256"])
                    assert not package_errors,package_errors
                    print("ACTUAL MOBILE MODELED IV PACKAGE PASS: explicit linked sheets, display-only alias, no private UUID/raw source/citation, exact preview/download/private save and reopen",flush=True)
                finally:package_phone.close()
            finally:ctx.close();browser.close()
    finally:server.should_exit=True;thread.join(15);sock.close()

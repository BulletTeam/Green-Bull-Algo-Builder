"""Actual owner-scoped literal workbook preview/selected append/reopen mobile fixture."""
import base64,hashlib,json,socket,subprocess,threading,time
import uvicorn
from sqlalchemy import text
from starlette.testclient import TestClient
from playwright.sync_api import sync_playwright,expect
from broker_vault import load_key
from pg_identity import PgIdentity
from desk_identity_api import create_app
from test_visible_workbook_import import _write_workbook,mutate

USER="workbook_preview_ci"
PW="ci-fixture-password-123"

def exercise_visible_workbook_browser(pools,directory,root,*,chromium_executable=None):
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    owner=auth.login("owner",PW,"disposable-sheet-workbook-fixture")
    auth.signup(USER,PW,auth.invite(owner,USER,"researcher"))
    workbook=_write_workbook(["Alpha imported","Unselected private","বাংলা sheet"],
        [[["101.25","literal note"]],[["DO NOT APPEND"]],[["20",None,"-3"]]])
    raw=base64.b64decode(workbook);source_hash=hashlib.sha256(raw).hexdigest()
    hidden=mutate(workbook,"xl/worksheets/sheet2.xml",lambda x:x.replace(b'<row r="1">',b'<row r="1" hidden="1">'))
    tmp_origin="https://desk.example";endpoint="/api/workspace/labs/sheet/xlsx/preview-workbook"
    with TestClient(create_app(None,tmp_origin,auth=auth),base_url=tmp_origin,headers={"Origin":tmp_origin}) as test:
        assert test.post(endpoint,json=dict(workbook=workbook)).status_code==401
        assert test.post("/api/auth/login",json=dict(username=USER,password=PW)).is_success
        before=test.get("/api/workspace/labs/projects").json()
        result=test.post(endpoint,json=dict(workbook=workbook));assert result.is_success,result.text
        packet=result.json();preview=json.loads(packet["canonical_json"])
        assert hashlib.sha256(packet["canonical_json"].encode()).hexdigest()==packet["evidence_sha256"]
        assert preview["source_sha256"]==source_hash and len(preview["sheets"])==3
        assert test.get("/api/workspace/labs/projects").json()==before
        assert test.post(endpoint,json=dict(workbook=hidden)).status_code==400
    cert=root/"visible-workbook-cert.pem";key=root/"visible-workbook-key.pem"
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
            def fresh():
                ctx=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
                p=ctx.new_page()
                p.goto(origin+"/quant-lab");expect(p.locator("#auth")).to_be_visible()
                p.locator("#login").get_by_label("Username").fill(USER);p.locator("#login").get_by_label("Password").fill(PW)
                p.locator("#login").get_by_role("button",name="Sign in",exact=True).click()
                expect(p.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
                from pg_workspace_browser import _open_quant_page
                _open_quant_page(p,"Labs")
                return ctx,p
            try:
                ctx,p=fresh();errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
                p.locator("#dockKind").select_option("stock");p.locator("#dockNew").click()
                p.locator("#dockTools").get_by_role("button",name="Research Spreadsheet",exact=True).click()
                existing=p.locator("#dockCanvas .dock-panel")
                existing.get_by_label("Cell A1",exact=True).fill("KEEP existing")
                existing.get_by_label("Sheet name",exact=True).fill("Existing sheet")
                existing.get_by_label("Sheet name",exact=True).press("Tab")
                p.get_by_text("Import visible workbook as new sheets",exact=True).click()
                detail=p.locator("#dockSelection details").filter(has_text="Import visible workbook as new sheets")
                file=detail.get_by_label("Visible literal multi-sheet XLSX",exact=True)
                button=detail.get_by_role("button",name="Preview visible XLSX sheets",exact=True)
                append=detail.get_by_role("button",name="Append selected literal sheets",exact=True)
                file.set_input_files(dict(name="hidden.xlsx",mimeType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",buffer=base64.b64decode(hidden)))
                with p.expect_response(lambda r:r.url.endswith(endpoint)) as rejected:button.click()
                assert rejected.value.status==400;expect(append).to_be_disabled();expect(p.locator("#dockCanvas .dock-panel")).to_have_count(1)
                file.set_input_files(dict(name="visible.xlsx",mimeType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",buffer=raw))
                with p.expect_response(lambda r:r.url.endswith(endpoint)) as received:button.click()
                assert received.value.ok,received.value.text()
                expect(detail).to_contain_text(source_hash)
                expect(detail.get_by_role("checkbox")).to_have_count(3)
                expect(append).to_be_disabled()
                expect(detail).to_contain_text("DO NOT APPEND")
                detail.get_by_role("checkbox",name="Alpha imported · 2 literal cells",exact=True).check()
                detail.get_by_role("checkbox",name="বাংলা sheet · 2 literal cells",exact=True).check()
                p.once("dialog",lambda d:d.accept());append.click()
                expect(p.locator("#dockStatus")).to_contain_text("Appended 2 selected literal sheets")
                expect(p.locator("#dockCanvas .dock-panel")).to_have_count(3)
                names=p.locator("#dockCanvas").get_by_label("Sheet name",exact=True).evaluate_all("(xs)=>xs.map(x=>x.value)")
                assert names==["Existing sheet","Alpha imported","বাংলা sheet"],names
                assert not any("Unselected" in x for x in names)
                assert p.locator("#dockCanvas").get_by_label("Cell A1",exact=True).evaluate_all("(xs)=>xs.map(x=>x.value)")==["KEEP existing","101.25","20"]
                p.locator("#dockProjectName").fill("Visible workbook acceptance")
                with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/save")) as saved:p.locator("#dockSaveAs").click()
                assert saved.value.ok,saved.value.text();pid=saved.value.json()["project_id"]
                expect(p.locator("#dockProjectStatus")).to_contain_text("Saved project Visible workbook acceptance")
                ctx.close()
                ctx,p=fresh();p.on("pageerror",lambda e:errors.append(str(e)))
                p.locator("#dockListProjects").click();expect(p.locator("#dockProjects")).to_contain_text("Visible workbook acceptance")
                p.locator("#dockProjects").select_option(pid);p.locator("#dockOpenProject").click()
                expect(p.locator("#dockProjectName")).to_have_value("Visible workbook acceptance")
                expect(p.locator("#dockCanvas .dock-panel")).to_have_count(3)
                assert p.locator("#dockCanvas").get_by_label("Sheet name",exact=True).evaluate_all("(xs)=>xs.map(x=>x.value)")==names
                assert p.locator("#dockCanvas").get_by_label("Cell A1",exact=True).evaluate_all("(xs)=>xs.map(x=>x.value)")==["KEEP existing","101.25","20"]
                assert p.locator("#dockCanvas").get_by_label("Cell C1",exact=True).evaluate_all("(xs)=>xs.map(x=>x.value)")==["","","-3"]
                assert not errors,errors
                print("ACTUAL MOBILE VISIBLE WORKBOOK PASS: unauthenticated/malicious reject, exact preview, explicit two-of-three append/no overwrite, literal values, private fresh-session reopen",flush=True)
                ctx.close()
            finally:browser.close()
    finally:server.should_exit=True;thread.join(15);sock.close()

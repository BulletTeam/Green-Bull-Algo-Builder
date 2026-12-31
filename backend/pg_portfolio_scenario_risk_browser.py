"""Actual mobile portfolio scenario UI against disposable local TLS/PG."""
import socket,subprocess,threading,time
import uvicorn
from starlette.testclient import TestClient
from playwright.sync_api import sync_playwright,expect
from broker_vault import load_key
from pg_identity import PgIdentity
from desk_identity_api import create_app
from pg_portfolio_scenario_risk_ci import save_risk_sources

def exercise_portfolio_scenario_risk_browser(pools,directory,root,*,chromium_executable=None):
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    tmp_origin="https://desk.example";pw="ci-fixture-password-123"
    with TestClient(create_app(None,tmp_origin,auth=auth),base_url=tmp_origin,headers={"Origin":tmp_origin}) as test:
        assert test.post("/api/auth/login",json={"username":"alice","password":pw}).status_code==200
        refs=save_risk_sources(test)
    cert=root/"portfolio-scenario-cert.pem";key=root/"portfolio-scenario-key.pem"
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
                p.goto(origin+"/quant-lab")
                expect(p.locator("#auth")).to_be_visible()
                p.locator("#login").get_by_label("Username").fill("alice");p.locator("#login").get_by_label("Password").fill(pw)
                p.locator("#login").get_by_role("button",name="Sign in",exact=True).click()
                expect(p.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
                from pg_workspace_browser import _open_quant_page
                _open_quant_page(p,"Labs")
                # Earlier CI browser fixtures can leave a saved local layout.
                # Replace no persisted project; just close local draft tabs.
                for _ in range(4):
                    close=p.get_by_role("button",name="Close Lab",exact=True)
                    if not close.count():break
                    p.once("dialog",lambda d:d.accept());close.click()
                p.locator("#dockKind").select_option("portfolio");p.locator("#dockNew").click()
                for symbol in ("PFRISKA","PFRISKB"):
                    p.get_by_label("Catalog symbol prefix",exact=True).fill(symbol)
                    p.get_by_role("button",name="Find instruments",exact=True).click()
                    p.get_by_role("button",name="Add "+symbol,exact=True).click()
                p.locator("#dockTools").get_by_role("button",name="What-if Comparison",exact=True).click()
                panel=p.locator("#dockCanvas .dock-panel").filter(has_text="What-if Comparison")
                panel.get_by_label("Risk interval first day",exact=True).fill("2024-06-01")
                panel.get_by_label("Risk interval last day",exact=True).fill("2024-06-21")
                panel.get_by_label("Correlation stress toward +1 (%)",exact=True).fill("100")
                panel.get_by_label("Optional pre-shock rebalance cost (bps)",exact=True).fill("20")
                for ref,weight,shock in zip(refs,("75","25"),("-10","10")):
                    key="NSE:"+ref["symbol"]
                    block=panel.locator("h5").filter(has_text=key).locator("..")
                    with p.expect_response(lambda r:r.url.endswith("/api/workspace/research/library")) as listed:
                        block.get_by_role("button",name="Load saved research snapshots",exact=True).click()
                    assert listed.value.ok
                    block.get_by_label("Saved research snapshot",exact=True).select_option(ref["report_id"])
                    with p.expect_response(lambda r:r.url.endswith("/api/workspace/research/read")) as selected:
                        block.get_by_role("button",name="Pin risk report "+key,exact=True).click()
                    assert selected.value.ok
                    expect(block).to_contain_text(ref["report_sha256"])
                    panel.get_by_label("Hypothetical weight "+key,exact=True).fill(weight)
                    panel.get_by_label("Shock override "+key+" (%)",exact=True).fill(shock)
                panel.get_by_label("Scenario branch name",exact=True).fill("Pinned risk browser")
                panel.get_by_role("button",name="Add scenario branch",exact=True).click()
                with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/scenario/board")) as result:
                    panel.get_by_role("button",name="Compare saved branches",exact=True).click()
                assert result.value.ok,result.value.text()
                actual=result.value.json()["branches"][0]["result"]
                assert actual["after_return_pct"]==-5.05
                expect(panel).to_contain_text("Exact common-interval portfolio risk")
                expect(panel).to_contain_text("Hypothetical pre-shock rebalance")
                expect(panel).to_contain_text("25.00000000")
                expect(panel).to_contain_text("0.05000000")
                expect(panel).to_contain_text("observed_common_intervals")
                assert not errors,errors
                print("ACTUAL MOBILE PINNED PORTFOLIO SCENARIO PASS: risk sources, common observed intervals, 25% turnover, 5 bps cost, net -5.05%",flush=True)
            finally:ctx.close();browser.close()
    finally:server.should_exit=True;thread.join(15);sock.close()

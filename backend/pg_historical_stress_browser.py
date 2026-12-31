"""Real HTTPS/PG mobile browser acceptance over synthetic retained index rows."""
import socket
import subprocess
import threading
import time

import uvicorn
from playwright.sync_api import expect,sync_playwright

from gb_backend.database.pg_identity import PgIdentity
from gb_backend.security.broker_vault import load_key
from gb_backend.web.desk_identity_api import create_app
from pg_workspace_browser import _open_quant_page


def exercise_historical_stress_browser(pools,directory,root):
    cert=root/"historical-stress-cert.pem"; key=root/"historical-stress-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1",
        "-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],
        check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    origin=f"https://127.0.0.1:{port}"
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    app=create_app(None,origin,auth=auth,quant_test_build=True)
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,ssl_certfile=str(cert),
                             ssl_keyfile=str(key),log_level="error",access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                with browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},
                                         is_mobile=True,has_touch=True) as ctx:
                    p=ctx.new_page();errors=[]
                    p.on("pageerror",lambda exc:errors.append(str(exc)))
                    p.goto(origin+"/quant-lab")
                    fresh=p.locator("#login")
                    fresh.get_by_label("Username").fill("alice")
                    fresh.get_by_label("Password").fill("ci-fixture-password-123")
                    fresh.get_by_role("button",name="Sign in",exact=True).click()
                    expect(p.locator("#dinfo")).to_contain_text("alice",timeout=15000)
                    _open_quant_page(p,"Chart")
                    form=p.locator("#quantHistoricalStressForm")
                    expect(form).to_be_visible()
                    form.locator("[name=instrument]").select_option("SEN")
                    form.locator("[name=day]").fill("2024-03-18")
                    endpoint=origin+"/api/workspace/charts/stress-replay"
                    with p.expect_response(lambda r:r.url==endpoint) as pending:
                        form.get_by_role("button",name="Replay archived stress").click()
                    a=pending.value.json()
                    assert pending.value.ok and a["observed_minutes"]==374 and a["missing_minutes"]==1
                    assert pending.value.request.header_value("x-gb-principal")==ctx.request.get(origin+"/api/auth/me").json()["uid"]
                    expect(p.locator("#quantHistoricalStressStatus")).to_contain_text("stored with gaps")
                    result=p.locator("#quantHistoricalStressResult")
                    expect(result).to_contain_text("Stored 374 · Expected 375 · Missing 1")
                    expect(result).to_contain_text(a["evidence_sha256"])
                    expect(result).to_contain_text("false-positive rate are not measured")
                    form.locator("[name=source]").select_option("upstox_spot")
                    expect(result).to_be_empty()
                    with p.expect_response(lambda r:r.url==endpoint) as pending:
                        form.get_by_role("button",name="Replay archived stress").click()
                    b=pending.value.json()
                    assert pending.value.ok and b["observed_minutes"]==375 and b["missing_minutes"]==0
                    expect(result).to_contain_text("Stored 375 · Expected 375 · Missing 0")
                    expect(result).to_contain_text(b["evidence_sha256"])
                    assert a["evidence_sha256"]!=b["evidence_sha256"] and not b["execution_eligible"]
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    _open_quant_page(p,"Home")
                    expect(result).to_be_empty()
                    assert not errors,errors
            finally:browser.close()
    finally:
        server.should_exit=True;thread.join(10);sock.close();auth.chart_sessions.close()
    print("HISTORICAL STRESS MOBILE BROWSER PASS: normal authenticated chart, exact archive source/date, missing grid, source switch, session-bound result, no trade",flush=True)

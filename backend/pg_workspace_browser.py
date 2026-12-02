"""Actual TLS browser UI against disposable real PG18; synthetic credentials only."""
import socket
import subprocess
import threading
import time
import uvicorn
from playwright.sync_api import sync_playwright,expect
from broker_vault import load_key
from pg_identity import PgIdentity
from desk_identity_api import create_app

def exercise_browser(pools,directory,root):
    cert=root/"ci-cert.pem";key=root/"ci-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    sock=socket.socket()
    sock.bind(("127.0.0.1",0))
    port=sock.getsockname()[1]
    origin="https://127.0.0.1:"+str(port)
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    app=create_app(None,origin,auth=auth)
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,ssl_certfile=str(cert),ssl_keyfile=str(key),log_level="error",access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True)
    thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started,"TLS fixture failed to start"
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            ctx=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
            page=ctx.new_page()
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(origin)
            def login(name):
                page.locator('#login [name=username]').fill(name)
                page.locator('#login [name=password]').fill("ci-fixture-password-123")
                page.locator('#login button').click()
                expect(page.locator("#principal")).to_contain_text(name,timeout=15000)
            def logout():
                page.locator("#logout").click()
                expect(page.locator("#auth")).to_be_visible(timeout=10000)
                expect(page.locator("#workspace")).to_be_hidden()
            login("alice")
            expect(page.locator("#holdings")).to_contain_text("TEST",timeout=15000)
            expect(page.locator("#admin")).to_be_hidden()
            page.locator('#holding [name=symbol]').fill("BROWSER")
            page.locator('#holding [name=quantity]').fill("5")
            page.locator('#holding [name=average_price]').fill("12.5")
            page.locator('#holding button').click()
            expect(page.locator("#holdings")).to_contain_text("BROWSER",timeout=15000)
            row=page.locator("#holdings article").filter(has_text="BROWSER")
            row.get_by_role("button",name="Edit").click()
            page.locator('#holding [name=quantity]').fill("6")
            page.locator('#holding button').click()
            expect(row).to_contain_text("6.000000",timeout=15000)
            page.locator('#watch [name=symbol]').fill("BROWSER")
            page.locator('#watch button').click()
            expect(page.locator("#watchlist")).to_contain_text("BROWSER")
            # Real authenticated preview endpoint, no real instrument/order or broker call.
            page.locator("#watchlist").get_by_role("button",name="NSE BROWSER",exact=True).click()
            expect(page.locator("#instrumentHome")).to_be_visible()
            expect(page.locator("#instrumentTitle")).to_have_text("BROWSER")
            expect(page.locator("#instrumentHolding")).to_contain_text("6.000000")
            expect(page.locator("#instrumentHome")).to_contain_text("mapping not verified")
            page.locator("#instrumentBuy").click()
            expect(page.locator("#ticketTitle")).to_have_text("Buy · BROWSER")
            page.locator("#ticketAccount").select_option(index=1)
            page.locator("#ticketQuantity").fill("4")
            page.locator("#ticketPrice").fill("12.5")
            page.locator("#ticketPreview").click()
            expect(page.locator("#ticketResult")).to_contain_text("Illustrative gross value ₹50")
            expect(page.locator("#ticketResult")).to_contain_text("live_routing_disabled")
            expect(page.locator("#ticketResult")).to_contain_text("Not sent to broker")
            page.locator("#ticketPrice").fill("13")
            expect(page.locator("#ticketResult")).to_be_empty()
            page.locator("#ticketBack").click()
            page.locator("#instrumentExpand").click()
            expect(page.locator("#instrumentAdvanced")).to_be_visible()
            expect(page.locator("#advancedChartMount #chartDiagnostic")).to_have_count(1)
            page.locator("#advancedSell").click()
            expect(page.locator("#ticketTitle")).to_have_text("Sell · BROWSER")
            expect(page.locator("#ticketQuantity")).to_have_value("")
            page.locator("#ticketAccount").select_option(index=1)
            page.locator("#ticketQuantity").fill("2")
            page.locator("#ticketPrice").fill("12")
            page.locator("#ticketPreview").click()
            expect(page.locator("#ticketResult")).to_contain_text("Illustrative gross value ₹24")
            page.locator("#ticketBack").click()
            expect(page.locator("#instrumentAdvanced")).to_be_visible()
            page.locator("#advancedBack").click()
            page.locator("#instrumentBack").click()
            expect(page.locator("#chartOriginalMount #chartDiagnostic")).to_have_count(1)
            expect(page.locator("#orderTicket")).to_be_hidden()
            page.locator('#watch [name=symbol]').fill("FIXTUREA")
            page.locator('#watch button').click()
            page.locator("#watchlist").get_by_role("button",name="NSE FIXTUREA",exact=True).click()
            expect(page.locator("#researchStatus")).to_contain_text("2 stored daily observations")
            expect(page.locator("#researchPrice")).to_contain_text("105")
            expect(page.locator("#researchDetails")).to_contain_text("INE000A01001")
            expect(page.locator("#researchMini svg")).to_have_count(1)
            expect(page.locator("#researchCrosshair")).to_contain_text("2026-01-06")
            expect(page.locator("#researchCrosshair")).to_contain_text("Volume Unavailable")
            expect(page.locator("#researchAIStatus")).to_contain_text("AI not connected")
            expect(page.locator("#researchMetrics")).to_contain_text("SMA 20")
            expect(page.locator("#researchRiskMetrics")).to_contain_text("ATR 14")
            expect(page.locator("#researchRiskMetrics")).to_contain_text("Sample max drawdown %")
            assert page.locator("#researchAI").bounding_box()["y"] > page.locator(".instrument-mini").bounding_box()["y"]
            page.set_viewport_size({"width":1440,"height":900})
            expect(page.locator("#instrumentHome")).to_have_css("display","grid")
            assert page.locator("#researchAI").bounding_box()["x"] > page.locator(".instrument-mini").bounding_box()["x"]
            assert page.locator("#researchTechnical").bounding_box()["x"] > page.locator("#researchAI").bounding_box()["x"]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width":390,"height":844})
            page.locator("#instrumentBack").click()
            expect(page.locator("#researchMini svg")).to_have_count(0)
            expect(page.locator("#brokerToken")).to_be_visible()
            fake="browser-fixture-token-not-real"
            page.locator('#brokerToken [name=access_token]').fill(fake)
            page.locator('#brokerToken button').click()
            expect(page.locator("#brokers")).to_contain_text("Token stored")
            expect(page.locator('#brokerToken [name=access_token]')).to_have_value("")
            assert fake not in page.locator("body").inner_text()
            page.once("dialog",lambda d:d.accept())
            page.locator("#brokers").get_by_role("button",name="Remove token").click()
            expect(page.locator("#brokers")).to_contain_text("No token")
            page.locator("#holdings").get_by_role("button",name="NSE BROWSER",exact=True).click()
            page.locator("#instrumentSell").click()
            expect(page.locator("#orderTicket")).to_be_visible()
            logout()
            expect(page.locator("#orderTicket")).to_be_hidden()
            expect(page.locator("#ticketTitle")).to_be_empty()
            expect(page.locator("#ticketAccount option")).to_have_count(0)
            login("bob")
            expect(page.locator("#brokers")).to_have_text("No assigned account",timeout=15000)
            assert "BROWSER" not in page.locator("#holdings").inner_text()
            assert "BROWSER" not in page.locator("#watchlist").inner_text()
            expect(page.locator("#admin")).to_be_hidden()
            logout()
            login("owner")
            expect(page.locator("#admin")).to_be_visible(timeout=15000)
            expect(page.locator("#chartForm")).to_be_hidden()
            assert page.locator("#chartInterval option").evaluate_all("(opts)=>opts.map(o=>o.value)")==["60","300","900","3600"]
            # Synthetic renderer fixture, never passed off as broker observations.
            page.evaluate("""()=>{const host=document.createElement('div');host.id='chartFixture';document.body.append(host);
              const c=new DeskCandleChart(host);const t=1796200020000;
              const bars=Array.from({length:100},(_,i)=>({start_ms:t+i*60000,open:String(100+i),high:String(105+i),low:String(98+i),close:String(102+i)}));
              c.update({instrument:['NSE','CASH','2885'],interval_seconds:60,chart:{generation:1,closed:bars.slice(0,-1),current:bars.at(-1)}});}""")
            expect(page.locator("#chartFixture [data-candle]")).to_have_count(60)
            page.locator("#chartFixture").get_by_role("button",name="+",exact=True).click()
            expect(page.locator("#chartFixture [data-candle]")).to_have_count(46)
            page.locator("#chartFixture").get_by_role("button",name="←",exact=True).click()
            expect(page.locator("#chartFixture [data-candle]")).to_have_count(46)
            page.evaluate("document.getElementById('chartFixture').remove()")
            expect(page.locator("#chartStatus")).to_have_text("No configured Groww account",timeout=15000)
            expect(page.locator("#centralSharingForm")).to_be_visible(timeout=15000)
            expect(page.locator("#centralSharingStatus")).to_contain_text("Inactive",timeout=15000)
            expect(page.locator("#users")).to_contain_text("alice")
            expect(page.locator("#marketStatus")).to_contain_text("Stored observations: 2",timeout=15000)
            expect(page.locator("#marketStatus")).to_contain_text("Not live")
            assert "BROWSER" not in page.locator("#holdings").inner_text()
            assert not errors,errors
            logout()
            ctx.close();browser.close()
        print("PRIVATE DESK HTTPS BROWSER PASS: sign-in/out, manual holding create/edit, watchlist, write-only token, account isolation, admin panel",flush=True)
    finally:
        server.should_exit=True
        thread.join(timeout=10)
        sock.close()

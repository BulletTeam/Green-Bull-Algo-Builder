"""Actual current phone popup + owner Admin on a disposable test server."""
from datetime import date,timedelta
from uuid import uuid4
from urllib.parse import urlsplit
from playwright.sync_api import expect


def exercise_blind_principal_browser(browser,origin,fixture_password):
    parsed=urlsplit(origin)
    assert parsed.scheme=="https" and parsed.hostname=="127.0.0.1"
    cutoff=(date(2024,5,1)+timedelta(days=59)).isoformat()
    later=(date(2024,5,1)+timedelta(days=60)).isoformat()
    ctx=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    try:
        p=ctx.new_page();errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
        p.goto(origin+"/quant-lab");expect(p.locator("#auth")).to_be_visible()
        p.locator("#login").get_by_label("Username").fill("owner");p.locator("#login").get_by_label("Password").fill(fixture_password)
        p.locator("#login").get_by_role("button",name="Sign in",exact=True).click();expect(p.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
        from pg_workspace_browser import _open_quant_page
        _open_quant_page(p,"AI")
        p.get_by_role("button",name="Open GB AI chat",exact=True).click()
        home=p.locator("#gbPhoneBlind");expect(home).to_be_visible();home.locator("summary").click()
        home.locator("#gbPhoneBlindInstrument").fill("NSE:BLINDCALFIXTURE");home.locator("#gbPhoneBlindCutoff").fill(cutoff)
        base="/api/workspace/gb-ai"
        # Stale principal (with valid current session cookie) must not write another owner's receipt.
        forged=p.request.post(origin+base+"/blind-lock",data={"context":{"exchange":"NSE","symbol":"BLINDCALFIXTURE"},"through_day":cutoff},
            headers={"Origin":origin,"X-GB-Principal":str(uuid4())})
        assert forged.status==409,forged.text()
        with p.expect_response(lambda r:r.url.endswith(base+"/blind-lock")) as locked:
            home.locator("#gbPhoneBlindLock").click()
        assert locked.value.ok,locked.value.text();lock=locked.value.json()
        expect(home.locator("#gbPhoneBlindBaseline")).to_contain_text(lock["evidence_sha256"])
        expect(home.locator("#gbPhoneBlindBaseline")).to_contain_text("stored close 159")
        expect(home.locator("#gbPhoneBlindDay")).to_be_enabled()
        for endpoint, payload in ((base+"/blind-reveal",{"receipt_id":lock["receipt_id"],"through_day":later}),
                                  (base+"/blind-forget",{}),("/api/admin/gb-ai/blind-research",{"before":None})):
            stale=p.request.post(origin+endpoint,data=payload,headers={"Origin":origin,"X-GB-Principal":str(uuid4())})
            assert stale.status==409 and stale.json()=={"error":"profile_session_changed"},stale.text()

        home.locator("#gbPhoneBlindDay").fill(later)
        with p.expect_response(lambda r:r.url.endswith(base+"/blind-reveal")) as revealed:
            home.locator("#gbPhoneBlindReveal").click()
        assert revealed.value.ok,revealed.value.text();r=revealed.value.json()
        assert r["receipt_id"]==lock["receipt_id"] and r["baseline_sha256"]==lock["evidence_sha256"]
        expect(home.locator("#gbPhoneBlindResult")).to_contain_text("158")
        expect(home.locator("#gbPhoneBlindResult")).to_contain_text("lower")
        expect(home.locator("#gbPhoneBlindResult")).to_contain_text("not an executable quote or forecast")
        p.locator("#gbClose").click()
        _open_quant_page(p,"Settings")
        admin=p.locator("#quantAdmin");expect(admin).to_be_visible();admin.locator(":scope > summary").click()
        audit=admin.locator("#quantBlindAudit");expect(audit).to_be_visible()
        with p.expect_response(lambda r:r.url.endswith("/api/admin/gb-ai/blind-research")) as inspected:
            audit.locator("#quantBlindAuditLoad").click()
        assert inspected.value.ok,inspected.value.text()
        expect(audit.locator("#quantBlindAuditMetrics")).to_contain_text("distinct heldout samples")
        expect(audit.locator("#quantBlindAuditRows")).to_contain_text(lock["evidence_sha256"])
        expect(home.locator("#gbPhoneBlindBaseline")).to_have_text("")
        # Independent other owner: blind Home is available, owner Admin and foreign reveal are denied.
        foreign=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        try:
            q=foreign.new_page();q.on("pageerror",lambda e:errors.append(str(e)))
            q.goto(origin+"/quant-lab");expect(q.locator("#auth")).to_be_visible()
            q.locator("#login").get_by_label("Username").fill("alice");q.locator("#login").get_by_label("Password").fill(fixture_password)
            q.locator("#login").get_by_role("button",name="Sign in",exact=True).click();expect(q.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
            _open_quant_page(q,"AI");q.get_by_role("button",name="Open GB AI chat",exact=True).click();expect(q.locator("#gbPhoneBlind")).to_be_visible()
            response=q.request.post(origin+base+"/blind-reveal",data={"receipt_id":lock["receipt_id"],"through_day":later},headers={"Origin":origin})
            assert response.status==404,response.text()
            response=q.request.post(origin+"/api/admin/gb-ai/blind-research",data={"before":None},headers={"Origin":origin})
            assert response.status==403,response.text()
            q.locator("#gbClose").click();_open_quant_page(q,"Settings");expect(q.locator("#quantAdmin")).not_to_be_visible()
        finally:foreign.close()
        assert not errors,errors
        print("ACTUAL MOBILE BLIND RESEARCH PASS: private frozen source, explicit later reveal, owner audit/calibration, stale principal and foreign denial",flush=True)

    finally:ctx.close()

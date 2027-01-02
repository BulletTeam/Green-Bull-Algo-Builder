import re
"""Actual TLS browser UI against disposable real PG18; synthetic credentials only."""
import socket
import subprocess
import threading
import time
import uuid
import uvicorn
from playwright.sync_api import sync_playwright,expect
from broker_vault import load_key
from pg_identity import PgIdentity
from desk_identity_api import create_app

def _notification_preferences(page):
    """Use real Desk routes, authenticated cookies and PostgreSQL storage."""
    page.locator("#notificationLink").click()
    pane=page.locator("#noticePrefs")
    expect(pane).to_be_visible(timeout=15000)
    # The details element can stay expanded across a same-tab account switch.
    # Reopen it so this check reads server state for the current account.
    summary=pane.locator("summary")
    if pane.evaluate("(details)=>details.open"):
        summary.click()
    with page.expect_response(
        lambda r:r.url.endswith("/api/workspace/notifications/preferences")
        and r.request.method=="GET",timeout=15000
    ) as pending:
        summary.click()
    response=pending.value
    assert response.ok,response.status
    prefs=response.json()
    assert prefs["critical_always_delivered"] is True
    assert prefs["channels"]["android_background"]=="requires_permission_and_signed_in_session"
    expect(pane.locator("#noticeCategories")).to_contain_text("Critical notices are always delivered")
    expect(pane.locator("#noticeCategories")).to_contain_text("requires permission and signed in session")
    return pane,prefs


def _open_quant_page(page,nav_id):
    """Navigate through the actual responsive drawer or fixed sidebar."""
    if page.evaluate("matchMedia('(max-width:899px)').matches"):
        menu=page.locator("#menubtn")
        expect(menu).to_be_visible()
        if not page.locator("#drawer").is_visible():
            menu.click()
    page.locator("#quantNav"+nav_id).click()


def _assert_quant_broker_slots(page,registry):
    """Inspect the actual responsive Profile, using only its server registry."""
    cards=page.locator("#quantBrokerRows [data-broker-slot]")
    expect(cards).to_have_count(6)
    assert [slot["provider"] for slot in registry["slots"]]==["dhan","upstox","kotak","groww",None,None]
    for slot in registry["slots"]:
        card=page.locator(f'#quantBrokerRows [data-broker-slot="{slot["slot"]}"]')
        expect(card).to_be_visible()
        expect(card.locator("h4")).to_have_text(f'Slot {slot["slot"]} · {slot["display_name"]}')
        accounts=[item for item in registry["items"] if item["provider"]==slot["provider"]]
        if slot["reserved"]:
            expect(card).to_contain_text("Reserved for future broker integration")
            expect(card.locator("button")).to_have_count(0)
        elif not accounts:
            expect(card).to_contain_text("No saved account for this slot")
            expect(card.locator("button")).to_have_count(0)
        else:
            expect(card.locator("article")).to_have_count(len(accounts))
            expect(card.get_by_role("button",name="Verify read-only connection")).to_have_count(
                sum(item["configured"] is True for item in accounts))
            # The profile masks each stored broker identity; full identifiers
            # do not appear in the slot text even in the authorized owner view.
            for item in accounts:
                if len(item["account"])>4:
                    assert item["account"] not in card.inner_text()
    legacy=[item for item in registry["items"] if item["provider"] not in
            {slot["provider"] for slot in registry["slots"]}]
    unsupported=page.locator("#quantBrokerRows [data-broker-legacy]")
    expect(unsupported).to_have_count(1 if legacy else 0)
    if legacy:
        expect(unsupported).to_contain_text("Unsupported providers")
        expect(unsupported.locator("article")).to_have_count(len(legacy))
        expect(unsupported.locator("button")).to_have_count(0)
    for name in ("data_account_id","backup_account_id","execution_account_id"):
        expect(page.locator(f'#quantRouteForm select[name="{name}"] option')).to_have_count(1+len(registry["items"]))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _quant_scanner(browser, origin, alice, bob):
    # Exercise the actual opt-in HTTPS route and canonical PostgreSQL session.
    url=origin+"/quant-lab"
    alice_uid=alice.request.get(origin+"/api/auth/me").json()["uid"]
    bob_uid=bob.request.get(origin+"/api/auth/me").json()["uid"]
    cookies=alice.cookies()
    path="/api/workspace/scans"
    with browser.new_context(ignore_https_errors=True) as anonymous:
        p=anonymous.new_page()
        response=p.goto(url)
        assert response.ok and response.header_value("x-robots-tag")=="noindex, nofollow"
        assert response.header_value("x-frame-options")=="DENY"
        expect(p.locator("#quantBuildMark")).to_contain_text("BROWSER TEST BUILD")
        expect(p.locator("#t-home")).to_contain_text("সাইন ইন দরকার")
        expect(p.locator("#quantNav")).to_be_hidden()
        expect(p.locator("#gbQuickBar")).to_be_hidden()
        assert anonymous.request.get(origin+path+"/library").status==401
        expect(p.locator("#t-quant-labs")).to_be_hidden()
        expect(p.locator("#t-quant-analysis")).to_be_hidden()
        assert anonymous.request.get(origin+"/api/workspace/labs/layout").status==401
        expect(p.locator("#auth")).to_be_visible()
        fresh=p.locator("#login")
        fresh.get_by_label("Username").fill("alice")
        fresh.get_by_label("Password").fill("ci-fixture-password-123")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/quant-lab/preload" and
            r.request.post_data_json.get("surface")=="portfolio",timeout=15000) as prepared:
            with p.expect_response(lambda r:r.url==origin+"/api/auth/login") as signed:
                fresh.get_by_role("button",name="Sign in",exact=True).click()
        assert prepared.value.ok and prepared.value.json()["outcome"]=="ready",prepared.value.text()
        warm_data=prepared.value.json()["data"]
        assert signed.value.ok,signed.value.status
        assert signed.value.json()["uid"]==alice_uid
        cookies_fresh=anonymous.cookies(origin)
        assert len(cookies_fresh)==1 and cookies_fresh[0]["httpOnly"] and cookies_fresh[0]["secure"]
        assert cookies_fresh[0]["sameSite"]=="Strict" and cookies_fresh[0]["path"]=="/"
        expect(p.locator("#auth")).to_be_hidden()
        expect(fresh.get_by_label("Password")).to_have_value("")
        expect(p.locator("#t-home")).to_contain_text("ওয়াচলিস্ট")
        expect(p.locator("#dinfo")).to_contain_text("alice")
        # First portfolio navigation consumes the real owner-bound prewarm;
        # manual refresh deliberately uses both canonical cold endpoints.
        paths=[]
        p.on("request",lambda r:paths.append(r.url))
        _open_quant_page(p,"Portfolio")
        expect(p.locator("#portfolioStatus")).to_contain_text("Not broker verified")
        warm_view=tuple(p.locator("#"+id).inner_text() for id in ("portfolioStatus","holdings","watchlist"))
        assert origin+"/api/workspace/holdings" not in paths and origin+"/api/workspace/watchlist" not in paths,paths
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/holdings") as cold_h:
            with p.expect_response(lambda r:r.url==origin+"/api/workspace/watchlist") as cold_w:
                p.locator("#portfolioRefresh").click()
        assert cold_h.value.json()==warm_data["holdings"]
        assert cold_w.value.json()==warm_data["watchlist"]
        expect(p.locator("#portfolioRefresh")).to_be_enabled()
        assert tuple(p.locator("#"+id).inner_text() for id in ("portfolioStatus","holdings","watchlist"))==warm_view
        print("QUANT PORTFOLIO PREWARM PASS: actual owner-bound one-use response matches cold API and rendered rows",flush=True)
        _open_quant_page(p,"Scan")
        expect(p.locator("#t-scan")).to_be_visible()
        with p.expect_response(lambda r:r.url==origin+"/api/auth/logout") as signed_out:
            p.locator("#quantSignOut").click()
        assert signed_out.value.ok,signed_out.value.status
        assert anonymous.request.get(origin+path+"/library").status==401
        expect(p.locator("#auth")).to_be_visible()
        expect(p.locator("#quantNav")).to_be_hidden()
        expect(p.locator("#gbQuickBar")).to_be_hidden()
        expect(p.locator("#quantNoticeBell")).to_be_hidden()
        expect(p.locator("#quantUnreadBadge")).to_have_text("?")
        expect(p.locator("#t-scan")).to_be_hidden()
        assert p.url==url

    p=alice.new_page()
    errors=[]; requests=[]
    p.on("pageerror",lambda e:errors.append(str(e)))
    p.on("request",lambda r:requests.append(r.url))
    p.on("dialog",lambda d:d.accept())
    try:
        p.goto(url)
        expect(p.locator("#t-home")).to_contain_text("ওয়াচলিস্ট")
        expect(p.locator("#t-scan")).to_be_hidden()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/routing") as route:
            _open_quant_page(p,"Profile")
        assert route.value.ok and route.value.request.header_value("x-gb-principal")==alice_uid
        assert route.value.json()["live_orders_enabled"] is False
        assert bob.request.get(origin+"/api/workspace/routing",headers={"X-GB-Principal":alice_uid}).status==409
        expect(p.locator("#quantProfileName")).to_have_text("alice")
        expect(p.locator("#quantBrokerStatus")).to_contain_text("Status only")
        registry=alice.request.get(origin+"/api/workspace/brokers",headers={"X-GB-Principal":alice_uid})
        assert registry.ok
        _assert_quant_broker_slots(p,registry.json())
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/gb-ai/popup-settings") as prefs:
            _open_quant_page(p,"Settings")
        assert prefs.value.ok and prefs.value.request.header_value("x-gb-principal")==alice_uid
        expect(p.locator("#gbPopupSettingsStatus")).to_contain_text("Saved preferences")
        # Alice is a trader in this shared test database, never the owner.
        expect(p.locator("#quantAdmin")).to_be_hidden()
        assert alice.request.get(origin+"/api/admin/guardian",headers={"X-GB-Principal":alice_uid}).status==403
        with browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},
                                 is_mobile=True,has_touch=True) as ops:
            login=ops.request.post(origin+"/api/auth/login",headers={"Origin":origin},
                                   data={"username":"owner","password":"ci-fixture-password-123"})
            assert login.ok and login.json()["role"]=="owner",login.status
            op=ops.new_page()
            op.goto(url)
            expect(op.locator("#t-home")).to_contain_text("ওয়াচলিস্ট")
            expect(op.locator("#menubtn")).to_be_visible()
            expect(op.locator("#quantNav")).to_be_hidden()
            expect(op.locator("#bnav")).to_be_visible()
            expect(op.locator("#gbQuickTabs > button")).to_have_count(5)
            menu=op.locator("#menubtn")
            menu.click()
            expect(menu).to_have_attribute("aria-expanded","true")
            expect(op.locator("#drawer #quantMenuClose")).to_be_focused()
            expect(op.locator("#drawer #quantNav button")).to_have_count(18)
            expect(op.locator("#quantNavInstrument")).to_have_count(0)
            expect(op.locator("#quantNavHome")).to_have_attribute("aria-current","page")
            assert op.locator("#quantNav").get_by_text("Admin",exact=True).count()==0
            op.keyboard.press("Escape")
            expect(op.locator("#drawer")).to_be_hidden()
            expect(menu).to_be_focused()
            op.locator("#bnav .menu").click()
            op.locator("#drawer #quantNavResults").click()
            expect(op.locator("#drawer")).to_be_hidden()
            expect(op.locator("#t-res")).to_be_visible()
            expect(op.locator("#gbQuickContext")).to_have_text("Backtest Results")
            op.locator("#gbQuickTabs").get_by_role("button",name="Strategy Builder",exact=True).click()
            expect(op.locator("#t-quant-builder")).to_be_visible()
            expect(op.locator("#gbQuickContext")).to_have_text("Strategy Builder")
            assert op.evaluate("document.documentElement.scrollWidth <= innerWidth")
            profile_requests=[]
            def note_profile_request(request):profile_requests.append(request.url)
            op.on("request",note_profile_request)
            with op.expect_response(lambda r:r.url==origin+"/api/workspace/brokers") as profile:
                _open_quant_page(op,"Profile")
            assert profile.value.ok and profile.value.request.header_value("x-gb-principal")==login.json()["uid"]
            expect(op.locator("#quantBrokerStatus")).to_contain_text("Status only")
            _assert_quant_broker_slots(op,profile.value.json())
            assert not any(path.endswith(("/brokers/connect","/brokers/enroll","/brokers/upstox/begin"))
                           for path in profile_requests)
            op.remove_listener("request",note_profile_request)
            print("QUANT MOBILE PROFILE SIX BROKER SLOTS PASS: actual owner-scoped registry, "
                  "reserved/empty states, masked accounts, no automatic verification, 390px",flush=True)
            menu.click()
            op.locator("#drawer #quantNavSettings").click()
            expect(op.locator("#drawer")).to_be_hidden()
            expect(op.locator("#quantAdmin")).to_be_visible()
            assert op.locator("#quantAdmin").evaluate("(d)=>d.closest('#t-settings')!==null")
            with op.expect_response(lambda r:r.url==origin+"/api/admin/guardian") as health:
                op.locator("#quantAdmin > summary").click()
            assert health.value.ok and health.value.request.header_value("x-gb-principal")==login.json()["uid"]
            expect(op.locator("#quantAdminStatus")).to_contain_text("Observer:")
            expect(op.locator("#quantAdminScore")).to_contain_text("This signed-in account only.")
            expect(op.locator("#quantAdminScore")).to_contain_text("not AI prediction accuracy")
            owner_score=ops.request.get(origin+"/api/workspace/gb-ai/scorecard",headers={"X-GB-Principal":login.json()["uid"]})
            assert owner_score.ok and owner_score.json()["scope"]=="latest_100_saved"
            assert ops.request.get(origin+"/api/workspace/gb-ai/scorecard",headers={"X-GB-Principal":alice_uid}).status==409
            with op.expect_response(lambda r:r.url==origin+"/api/admin/users") as members:
                op.locator("#quantTab-users").click()
            assert members.value.ok and members.value.request.header_value("x-gb-principal")==login.json()["uid"]
            expect(op.locator("#quantAdminUsers")).to_contain_text("alice")
            expect(op.locator("#quantAdminScore")).to_be_empty()
            expect(op.locator("#quantInviteForm")).to_be_visible()
            archive_path=origin+"/api/admin/data-center/archive-dates"
            with op.expect_response(lambda r:r.url==archive_path) as archive:
                op.locator("#quantTab-data").click()
            assert archive.value.ok and archive.value.request.header_value("x-gb-principal")==login.json()["uid"]
            receipt=archive.value.json()
            assert receipt["live"] is False and receipt["coverage_verified"] is False
            assert {row["key"] for row in receipt["items"]} >= {"stock_daily","stock_minute","futures_exact","futures_proxy"}
            panel=op.locator("#quantAdmin-data")
            grid=panel.get_by_role("table",name="Index spot")
            expect(grid.get_by_role("columnheader",name="My Upstox")).to_be_visible()
            expect(grid.get_by_role("row",name="Bank Nifty",exact=False)).to_be_visible()
            expect(grid.get_by_text("Not linked",exact=True)).to_have_count(4)
            expect(panel.locator("#quantAdminIntake")).to_have_text("Not linked")
            expect(panel.get_by_role("button",name="Refresh archive dates and scheduler")).to_be_enabled()
            panel.get_by_role("button",name="Options",exact=True).click()
            expect(panel.get_by_role("table",name="Expired option premium").get_by_role(
                "row",name="All indices",exact=False)).to_be_visible()
            panel.get_by_role("button",name="Futures",exact=True).click()
            expect(panel.get_by_role("table",name="Futures archive").get_by_role(
                "row",name="Volume proxy",exact=False)).to_be_visible()
            old_viewport=op.viewport_size
            op.set_viewport_size({"width":320,"height":740})
            panel.get_by_role("button",name="Stocks",exact=True).click()
            expect(panel.get_by_role("table",name="Stock archive").get_by_role(
                "row",name="1-minute",exact=False)).to_be_visible()
            assert panel.evaluate("(el)=>el.scrollWidth<=el.clientWidth")
            assert op.evaluate("document.documentElement.scrollWidth <= innerWidth")
            op.set_viewport_size(old_viewport)
            assert alice.request.get(archive_path,headers={"X-GB-Principal":alice_uid}).status==403
            assert ops.request.get(archive_path,headers={"X-GB-Principal":alice_uid}).status==409
            expect(op.locator("#quantAdminUsers")).to_be_empty()
            assert alice.request.get(origin+"/api/admin/users",headers={"X-GB-Principal":alice_uid}).status==403
            assert alice.request.get(origin+"/api/admin/data-center",headers={"X-GB-Principal":alice_uid}).status==403
            assert alice.request.post(origin+"/api/admin/data-center/scheduler",headers={"Origin":origin,"X-GB-Principal":alice_uid},
                data={"action":"pause"}).status==403
            assert ops.request.get(origin+"/api/admin/data-center",headers={"X-GB-Principal":alice_uid}).status==409
            import json,zipfile
            from pg_mapped_setup_ci import mapped_binding,mapped_settings,EQUITY
            from gb_backend.ai.scan_receipts import seal_page
            saved_mapped=ops.request.post(origin+"/api/workspace/strategies/save",headers={"Origin":origin,"X-GB-Principal":login.json()["uid"]},
                data=dict(name="Owner browser mapped fixture",instrument="MAPPED",settings=mapped_settings(mapped_binding(EQUITY))))
            assert saved_mapped.ok,saved_mapped.text()
            mapped_item=saved_mapped.json()
            _open_quant_page(op,"Scan")
            op.locator("#setupScanRefresh").click()
            expect(op.locator("#setupScanStrategy")).to_contain_text("Owner browser mapped fixture")
            op.locator("#setupScanStrategy").select_option(mapped_item["strategy_id"])
            expect(op.locator("#setupScanMappedHint")).to_be_visible()
            expect(op.locator("#setupScanSource")).to_be_disabled()
            expect(op.locator("#setupScanContextStart")).to_be_disabled()
            op.locator("#setupScanStart").fill("2023-02-02")
            op.locator("#setupScanEnd").fill("2023-02-02")
            op.locator("#setupScanRun").click()
            expect(op.locator("#setupScanResults")).to_contain_text("Exact retained Dhan EQUITY")
            expect(op.locator("#setupScanResults")).to_contain_text("spot condition matches")
            expect(op.locator("#setupScanResults")).to_contain_text("Exact mapped source close")
            with op.expect_download() as mapped_download:op.locator("#setupScanExport").click()
            with open(mapped_download.value.path(),encoding="utf-8") as stream:mapped_receipt=json.load(stream)
            assert mapped_receipt==seal_page(mapped_receipt)
            assert mapped_receipt["scope"]=="mapped_saved_entry_conditions"
            assert float(mapped_receipt["days"][0]["cases"][0]["samples"][0]["retained_mapped_close"]["close"])==125
            with op.expect_download() as mapped_xlsx:op.locator("#setupScanExcel").click()
            with zipfile.ZipFile(mapped_xlsx.value.path()) as archive:
                assert mapped_receipt["mapped_identity"]["series_id"].encode() in archive.read("xl/worksheets/sheet2.xml")
            assert ops.request.post(origin+"/api/workspace/strategies/archive",headers={"Origin":origin,"X-GB-Principal":login.json()["uid"]},
                data=dict(strategy_id=mapped_item["strategy_id"],visibility_revision=mapped_item["visibility_revision"])).ok
            _open_quant_page(op,"Alerts")
            op.locator("#quantNoticePrefs summary").click()
            expect(op.locator("#quantNoticePrefStatus")).to_contain_text("Saved preferences")
            expect(op.locator("#quantAnnounceForm")).to_be_visible()
            op.locator("#quantAnnounceForm").get_by_label("Announcement message").fill("Quant fixture announcement")
            op.once("dialog",lambda d:d.accept())
            with op.expect_response(lambda r:r.url==origin+"/api/admin/announcements/create") as published:
                op.locator("#quantAnnounceForm").get_by_role("button",name="Publish announcement").click()
            assert published.value.ok and published.value.request.header_value("x-gb-principal")==login.json()["uid"]
            msg=op.locator("#quantAnnouncements article").filter(has_text="Quant fixture announcement")
            expect(msg).to_be_visible()
            assert any(x["id"]==published.value.json()["id"] for x in alice.request.get(origin+"/api/announcements").json()["items"])
            assert alice.request.post(origin+"/api/admin/announcements/withdraw",headers={"Origin":origin,"X-GB-Principal":alice_uid},data={"announcement_id":published.value.json()["id"]}).status==403
            op.once("dialog",lambda d:d.accept())
            with op.expect_response(lambda r:r.url==origin+"/api/admin/announcements/withdraw") as withdrawn:
                msg.get_by_role("button",name="Withdraw announcement").click()
            assert withdrawn.value.ok and withdrawn.value.json()["withdrawn"] is True
            expect(msg).to_have_count(0)
        _open_quant_page(p,"Portfolio")
        expect(p.locator("#portfolioStatus")).to_contain_text("manual holdings")
        ticker="AAQPORTVIEW"
        watch=p.locator("#watch")
        watch.get_by_label("Symbol").fill(ticker)
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/watchlist/add") as added:
            watch.get_by_role("button",name="Add symbol",exact=True).click()
        assert added.value.ok and added.value.request.header_value("x-gb-principal")==alice_uid
        wid=added.value.json()["id"]
        expect(p.locator("#watchlist")).to_contain_text(ticker)
        assert all(v["id"]!=wid for v in bob.request.get(origin+"/api/workspace/watchlist").json()["items"])
        original_viewport=p.viewport_size
        p.set_viewport_size({"width":1280,"height":844})
        expect(p.locator("#side #quantNav")).to_be_visible()
        expect(p.locator("#side #quantNav button")).to_have_count(18)
        expect(p.locator("#bnav")).to_be_hidden()
        assert p.locator("#side").bounding_box()["x"] < p.locator("main").bounding_box()["x"]
        expect(p.locator("#side")).to_have_css("top",str(p.locator("header.top").evaluate(
            "(node) => node.offsetHeight+12"))+"px")
        p.set_viewport_size(original_viewport)
        expect(p.locator("#menubtn")).to_be_visible()
        expect(p.locator("#quantNav")).to_be_hidden()
        market_path=origin+"/api/workspace/quant-lab/market-intelligence"
        journal_path=origin+"/api/workspace/gb-ai/journal"
        # Market Intelligence intentionally reads only frozen owner-scoped
        # analysis evidence. Index quotes and equity breadth now live on Dashboard.
        with p.expect_response(lambda r:r.url==journal_path and r.request.method=="GET") as viewed_market:
            _open_quant_page(p,"Market")
        assert viewed_market.value.ok and viewed_market.value.request.header_value("x-gb-principal")==alice_uid
        journal=viewed_market.value.json()
        assert journal["execution_eligible"] is False
        assert isinstance(journal["items"],list) and isinstance(journal["truncated"],bool)
        expect(p.locator("#t-intel")).to_be_visible()
        expect(p.locator("#quantMarketStatus")).to_contain_text(f"{len(journal['items'])} recorded rule observations")
        expect(p.locator("#quantMarketStatus")).to_contain_text("Not live")
        if journal["items"]:
            expect(p.locator("#quantMarketOutput")).to_contain_text(journal["items"][0]["symbol"])
            expect(p.locator("#quantMarketOutput")).to_contain_text("Confidence: not calibrated")
        else:
            expect(p.locator("#quantMarketOutput")).to_contain_text("No recorded GB AI rule observations")
            expect(p.locator("#quantMarketOutput")).to_contain_text("No current signal is inferred")
        expect(p.locator("#quantMarketOutput")).not_to_contain_text("NSE equity breadth")
        assert bob.request.get(journal_path,headers={"X-GB-Principal":alice_uid}).status==409
        assert bob.request.get(market_path,headers={"X-GB-Principal":alice_uid}).status==409
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/quant-lab/startup") as renewed, \
             p.expect_response(lambda r:r.url==market_path and r.request.method=="GET") as dashboard_market:
            _open_quant_page(p,"Home")
        assert renewed.value.ok and any(x["symbol"]==ticker for x in renewed.value.json()["home"]["watchlist"]["items"])
        assert dashboard_market.value.ok and dashboard_market.value.request.header_value("x-gb-principal")==alice_uid
        assert dashboard_market.value.json()["execution_eligible"] is False
        expect(p.locator("#t-home")).to_contain_text(ticker)
        expect(p.locator("#t-home")).to_contain_text("NIFTY 50")
        expect(p.locator("#t-home")).to_contain_text("NSE breadth · archived closes")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/watchlist") as revisited:
            _open_quant_page(p,"Portfolio")
        assert revisited.value.ok,revisited.value.text()
        expect(p.locator("#watchlist")).not_to_have_attribute("aria-busy","true")
        row=p.locator("#watchlist article").filter(has_text=ticker)
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/watchlist/delete") as removed_watch:
            row.get_by_role("button",name="Remove",exact=True).click()
        assert removed_watch.value.ok,removed_watch.value.text()
        expect(p.locator("#watchlist")).not_to_contain_text(ticker)
        ph={"Origin":origin,"X-GB-Principal":alice_uid}
        save=alice.request.post(origin+"/api/workspace/holdings/save",headers=ph,
                                data={"exchange":"NSE","symbol":"FIXTUREB","quantity":"2","average_price":"101"})
        assert save.ok,save.text()
        holding=save.json()
        try:
            _open_quant_page(p,"PortfolioAnalytics")
            expect(p.locator("#t-pfa")).to_be_visible()
            option=p.locator("#quantPfaHoldings").get_by_label("NSE:FIXTUREB",exact=True)
            expect(option).to_be_visible()
            for cb in p.locator("#quantPfaHoldings").get_by_role("checkbox").all():
                cb.uncheck()
            option.check()
            p.locator("#quantPfaBenchmark").fill("fixtureb")
            import_path=origin+"/api/workspace/labs/portfolio/import"
            analysis_path=origin+"/api/workspace/labs/data"
            with p.expect_response(lambda r:r.url==import_path) as imported, p.expect_response(lambda r:r.url==analysis_path) as lab:
                p.locator("#quantPfaRun").click()
            assert imported.value.ok and lab.value.ok,(imported.value.text(),lab.value.status)
            assert imported.value.request.post_data_json=={"holding_ids":[holding["id"]]}
            assert all(r.request.header_value("x-gb-principal")==alice_uid for r in (imported.value,lab.value))
            assert lab.value.request.post_data_json["benchmark"]=={"exchange":"NSE","symbol":"FIXTUREB"}
            book=lab.value.json()["position_book"]
            assert book["state"]=="available" and book["common_days"]>10 and book["live"] is False
            assert book["valuation"]["rows"][0]["quantity"]=="2"
            assert book["benchmark"]["excess_return_pp"]=="0.0000"
            expect(p.locator("#quantPfaResult")).to_contain_text("Fixed-quantity historical performance")
            expect(p.locator("#quantPfaResult")).to_contain_text("Quantity basket vs benchmark NSE:FIXTUREB")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            denied=bob.request.post(import_path,headers={"Origin":origin,"X-GB-Principal":bob_uid},
                                    data={"holding_ids":[holding["id"]]})
            assert denied.status==404,denied.text()
        finally:
            remove=alice.request.post(origin+"/api/workspace/holdings/delete",headers=ph,data=holding)
            assert remove.ok,remove.text()
        _open_quant_page(p,"Scan")
        expect(p.locator("#t-pfa")).to_be_hidden()
        expect(p.locator("#quantPfaResult")).to_be_empty()
        expect(p.locator("#t-scan")).to_be_visible()
        expect(p.locator("#t-home")).to_be_hidden()
        p.locator("#scanSymbols").fill("FIXTUREB")
        p.locator("#scanState").select_option("all")
        with p.expect_response(lambda r:r.url==origin+path+"/run") as run:
            p.locator("#scanRun").click()
        r=run.value
        assert r.ok,r.text()
        data=r.json()
        assert r.request.header_value("x-gb-principal")==alice_uid
        assert data["live"] is False and data["execution_eligible"] is False
        assert [row["symbol"] for row in data["items"]]==["FIXTUREB"],data
        expect(p.locator("#scanResults")).to_contain_text("FIXTUREB")
        p.locator("#scanResults").get_by_role("button",name="Conditions",exact=True).click()
        expect(p.locator("#labDetail")).to_contain_text("FIXTUREB")
        p.locator("#labDetailClose").click()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/instrument/research") as instrument:
            p.locator("#scanResults").get_by_role("button",name="FIXTUREB",exact=True).click()
        receipt=instrument.value
        assert receipt.ok,receipt.text()
        body=receipt.json()
        assert receipt.request.header_value("x-gb-principal")==alice_uid
        assert (body["exchange"],body["symbol"],body["source"])==("NSE","FIXTUREB","stored_yahoo_daily")
        assert body["bars"] and body["live"] is False and body["execution_eligible"] is False
        expect(p.locator("#quantInstrumentData")).to_contain_text("₹"+str(body["bars"][-1]["close"]))
        p.locator("#quantChartOpen").click()
        expect(p.locator("#quantChartPlot svg")).to_be_visible()
        expect(p.locator("#quantChartStatus")).to_contain_text("NSE · FIXTUREB")
        # Same pure Desk image engine, on normal phone chart entry. Image bytes
        # stay inside the tab; only explicit matching sends exact ticker scope.
        from base64 import b64decode
        png=p.evaluate("""() => {
            const c=document.createElement('canvas'); c.width=380;c.height=225;
            const ctx=c.getContext('2d');ctx.fillStyle='#101820';ctx.fillRect(0,0,c.width,c.height);
            const ys=[118,112,94,82,97,101,112,104,79,65,75,90,97,82,71,48,62,77,85,66];
            for(let i=0;i<ys.length;i++){const x=24+16*i,y=ys[i];ctx.fillStyle=i%3?'#089981':'#f23645';ctx.fillRect(x,y,1,26);ctx.fillRect(x-3,y+5,7,14);}
            return c.toDataURL('image/png').split(',')[1];
        }""")
        p.locator("#gbLauncher").click()
        p.locator("#gbPhoneVision summary").click()
        expect(p.locator("#gbPhoneVisionScope")).to_contain_text("NSE:FIXTUREB")
        count_before=sum(x.endswith("/api/workspace/instrument/research") for x in requests)
        p.locator("#gbPhoneVisionFile").set_input_files({"name":"raw-candle-fixture.png","mimeType":"image/png","buffer":b64decode(png)})
        p.locator("#gbPhoneVisionScan").click()
        expect(p.locator("#gbPhoneVisionResult")).to_contain_text("Recent visible swings rise")
        expect(p.locator("#gbPhoneVisionResult")).to_contain_text("stored market-data match are unverified")
        expect(p.locator("#gbPhoneVisionResult canvas")).to_have_count(1)
        assert sum(x.endswith("/api/workspace/instrument/research") for x in requests)==count_before
        p.locator("#gbPhoneVisionLast").fill(body["bars"][-1]["day"])
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/instrument/research") as compared:
            p.locator("#gbPhoneVisionMatch").click()
        assert compared.value.ok and compared.value.request.header_value("x-gb-principal")==alice_uid
        assert compared.value.request.post_data_json=={"exchange":"NSE","symbol":"FIXTUREB"}
        expect(p.locator("#gbPhoneVisionMarket")).to_contain_text("No indicators shown.")
        p.locator("#gbClose").click()
        expect(p.locator("#gbPhoneVisionFile")).to_have_value("")
        expect(p.locator("#gbPhoneVisionResult")).to_be_empty()
        print("QUANT PHONE CHART VISION PASS: exact shared local geometry, no upload; explicit current equity scope; unverified basis/mismatch denied; close clears image",flush=True)

        advanced=p.locator("#quantAdvancedResearchCard")
        research_requests=[]
        def track_chart_research(req):
            if '/api/workspace/labs/equation' in req.url or '/api/workspace/labs/options/history/' in req.url:research_requests.append(req.url)
        p.on("request",track_chart_research)
        advanced.get_by_role("button",name="Open chart research",exact=True).click()
        expect(advanced).to_contain_text("Selected NSE:FIXTUREB")
        assert not research_requests,"opening chart research implicitly requested data"
        with p.expect_response(lambda r:r.url.endswith('/api/workspace/labs/equation')) as one:
            advanced.get_by_role("button",name="Calculate market equation",exact=True).click()
        assert one.value.ok and one.value.json()["instruments"]==["NSE:FIXTUREB"]
        expect(advanced.get_by_role("img",name="Exact-date derived price series",exact=True)).to_be_visible()
        advanced.get_by_label("Chart comparison symbol",exact=True).fill("FIXTUREA")
        advanced.get_by_role("button",name="Find chart comparison members",exact=True).click()
        advanced.get_by_role("button",name="Add chart member FIXTUREA",exact=True).click()
        with p.expect_response(lambda r:r.url.endswith('/api/workspace/labs/equation')) as pair:
            advanced.get_by_role("button",name="Calculate market equation",exact=True).click()
        assert pair.value.ok and pair.value.json()["instruments"]==["NSE:FIXTUREB","NSE:FIXTUREA"]
        assert pair.value.json()["common_days"]==0
        expect(advanced).to_contain_text("No paired values available")
        expect(advanced.get_by_role("img",name="Exact-date derived price series",exact=True)).to_have_count(0)
        # Central PG fixture has an exact paired BANKNIFTY archive; no provider transport.
        advanced.get_by_label("Chart research view",exact=True).select_option("straddle_chart")
        advanced.get_by_label("Historical data source",exact=True).select_option("archive")
        advanced.get_by_label("Underlying",exact=True).select_option("BANKNIFTY")
        advanced.get_by_label("Expiry year",exact=True).fill("2026")
        advanced.get_by_label("Expiry month",exact=True).fill("11")
        advanced.get_by_role("button",name="Load historical expiries",exact=True).click()
        advanced.get_by_label("Listed expiry",exact=True).select_option("2026-11-27")
        advanced.get_by_label("Strike prefix",exact=True).fill("24000")
        advanced.get_by_role("button",name="Load listed contracts",exact=True).click()
        advanced.get_by_label("BANKNIFTY 24000 CE",exact=True).check()
        advanced.get_by_label("BANKNIFTY 24000 PE",exact=True).check()
        advanced.get_by_label("Historical session",exact=True).fill("2026-11-26")
        advanced.get_by_label("Fixed assumed IV %",exact=True).fill("20")
        advanced.get_by_label("Assumed rate %",exact=True).fill("5")
        with p.expect_response(lambda r:r.url.endswith('/api/workspace/labs/options/history/read')) as straddle:
            advanced.get_by_role("button",name="Read completed historical session",exact=True).click()
        assert straddle.value.ok,straddle.value.text()
        result=straddle.value.json();assert result["archive_source"] and result["account_id"] is None and result["execution_eligible"] is False
        assert result["report"]["straddles"][0]["points"][0]["observed_straddle"]=="180.00000000"
        expect(advanced.get_by_role("img",name="Exact same-minute straddle",exact=True)).to_be_visible()
        expect(advanced.get_by_role("img",name="Synthetic signed option-price difference",exact=True)).to_be_visible()
        expect(advanced).to_contain_text("spot_unavailable")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        advanced.get_by_role("button",name="Close chart research",exact=True).click()
        expect(advanced.locator('[data-chart-research-host]')).to_be_empty()
        p.remove_listener("request",track_chart_research)
        print("ADVANCED QUANT CHART RESEARCH PASS: canonical stored close series, unavailable common-date pair, central archive exact straddle/synthetic chart and no implicit requests")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        p.locator("#gbQuickTabs").get_by_role("button",name="FIXTUREB",exact=True).click()
        expect(p.locator("#quantInstrumentTitle")).to_have_text("FIXTUREB")
        finance_path=origin+"/api/workspace/labs/financial-history"
        with p.expect_response(lambda r:r.url==finance_path) as finance:
            p.locator("#quantFundOpen").click()
        assert finance.value.ok,finance.value.text()
        evidence=finance.value.json()
        assert finance.value.request.header_value("x-gb-principal")==alice_uid
        assert finance.value.request.post_data_json=={"member":{"exchange":"NSE","symbol":"FIXTUREB","weight":"1"}}
        assert evidence["snapshot_atomic"] is True and evidence["live"] is False and evidence["execution_eligible"] is False
        expect(p.locator("#t-fund")).to_be_visible()
        expect(p.locator("#quantFundStatus")).to_contain_text("NSE FIXTUREB")
        expect(p.locator("#quantFundEvidence")).to_contain_text(evidence["evidence_sha256"])
        if not evidence["report"]["events"]:
            expect(p.locator("#quantFundEvidence")).to_contain_text("No stored financial or shareholding facts")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/catalog") and
                               r.request.post_data_json=={"prefix":"FIXT","exchange":"NSE"}) as suggestions:
            p.locator("#quantFundSymbol").fill("fixt")
        assert suggestions.value.ok and suggestions.value.request.header_value("x-gb-principal")==alice_uid
        archived_match=next(item for item in suggestions.value.json()["items"] if item["symbol"]=="FIXTUREB")
        assert archived_match["active"] is False
        p.get_by_role("option",name=re.compile(r"FIXTUREB.*Archive")).click()
        expect(p.locator("#quantFundSymbol")).to_have_value("FIXTUREB")
        p.locator("#gbQuickTabs").get_by_role("button",name="FIXTUREB",exact=True).click()
        expect(p.locator("#t-fund")).to_be_hidden()
        _open_quant_page(p,"AI")
        expect(p.locator("#t-sai")).to_be_visible()
        p.get_by_role("button",name="Open GB AI chat",exact=True).click()
        expect(p.locator("#gbPanel")).to_be_visible()
        assert p.locator("#gbPanel").evaluate("(d)=>d.closest('#t-quant-builder')===null")
        p.locator("#gbCommand").fill("research NSE:FIXTUREB")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/gb-ai/command") as native_chat:
            p.locator("#gbSubmit").click()
        assert native_chat.value.ok and native_chat.value.request.header_value("x-gb-principal")==alice_uid
        assert native_chat.value.request.post_data_json=={"command":"research NSE:FIXTUREB","context":None}
        assert native_chat.value.json()["execution_eligible"] is False
        expect(p.locator("#gbResult")).to_contain_text("NSE:FIXTUREB")
        expect(p.locator("#gbResult")).to_contain_text("stored_yahoo_daily")
        expect(p.locator("#gbResearchCommands")).to_be_visible()
        for task,route,heading,field in (
            ("backtest","command","Fixed-rule historical replay","validation"),
            ("walkforward","command","Chronological walk-forward","walkforward"),
            ("levels","query","Confirmed historical swing levels","levels_analysis"),
            ("gaps","query","Historical opening gap fills","gap_analysis"),
        ):
            p.locator("#gbCommand").fill(task+" NSE:FIXTUREB")
            with p.expect_response(lambda r:r.url==origin+"/api/workspace/gb-ai/"+route) as answer:
                p.locator("#gbSubmit").click()
            assert answer.value.ok,answer.value.text()
            assert answer.value.request.header_value("x-gb-principal")==alice_uid
            assert answer.value.request.post_data_json=={"command":task+" NSE:FIXTUREB","context":None}
            payload=answer.value.json()
            assert payload["task"]==task and payload["live"] is False and payload["execution_eligible"] is False
            assert field in payload and payload["instrument"]=={"exchange":"NSE","symbol":"FIXTUREB"}
            expect(p.locator("#gbResult")).to_contain_text(heading)
            if task in ("backtest","walkforward"):
                expect(p.locator("#gbResult")).to_contain_text("Not the saved Builder strategy")
                if payload[field]["status"]=="insufficient_history":
                    expect(p.locator("#gbResult")).to_contain_text("No performance estimated")
        assert bob.request.post(origin+"/api/workspace/gb-ai/query",headers={"X-GB-Principal":alice_uid},
                    data={"command":"levels NSE:FIXTUREB","context":None}).status==409
        before=len([u for u in requests if "/api/workspace/gb-ai/" in u])
        p.locator("#gbCommand").fill("place order NSE:FIXTUREB")
        p.locator("#gbSubmit").click()
        expect(p.locator("#gbResult")).to_be_empty()
        expect(p.locator("#gbPanel")).to_contain_text("No order or settings change")
        assert len([u for u in requests if "/api/workspace/gb-ai/" in u])==before
        print("QUANT GB AI COMMAND PARITY PASS: fixed-rule replay, walk-forward, levels, gaps from actual canonical stored evidence; unsupported order no request; foreign principal denied",flush=True)
        p.locator("#gbCommand").fill("structure NSE:FIXTUREB")
        p.get_by_label("Save this research answer summary privately",exact=True).check()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/gb-ai/query") as remembered:
            p.locator("#gbSubmit").click()
        assert remembered.value.ok,remembered.value.text()
        turn=remembered.value.request.post_data_json["remember_turn"]
        assert remembered.value.json()["memory"]=={"state":"saved","turn_id":turn}
        expect(p.locator("#gbResult")).to_contain_text("Saved to your private GB AI history")
        expect(p.get_by_label("Save this research answer summary privately",exact=True)).not_to_be_checked()
        p.locator("#gbClose").click()
        p.get_by_role("button",name="Open GB AI chat",exact=True).click()
        p.locator("#gbPrivateHistory summary").click()
        p.locator("#gbPrivateHistoryLoad").click()
        expect(p.locator("#gbPrivateHistoryRows")).to_contain_text("structure NSE:FIXTUREB")
        assert bob.request.post(origin+"/api/workspace/gb-ai/history",headers={"Origin":origin,"X-GB-Principal":alice_uid},data={"before":None}).status==409
        bob_history=bob.request.post(origin+"/api/workspace/gb-ai/history",headers={"Origin":origin,"X-GB-Principal":bob_uid},data={"before":None})
        assert bob_history.ok and turn not in [v["turn_id"] for v in bob_history.json()["items"]]
        # Hold the actual deletion request, close and reopen the chat before allowing it
        # through. Same owner must not re-save or forget again during the pending delete.
        delayed_forget=[]
        forget_pattern="**/api/workspace/gb-ai/forget"
        p.route(forget_pattern,lambda route:delayed_forget.append(route))
        p.once("dialog",lambda d:d.accept())
        with p.expect_request(lambda r:r.url==origin+"/api/workspace/gb-ai/forget"):
            p.locator("#gbPrivateHistoryForget").click()
        assert len(delayed_forget)==1
        p.locator("#gbClose").click();p.get_by_role("button",name="Open GB AI chat",exact=True).click()
        p.locator("#gbPrivateHistory summary").click()
        p.locator("#gbCommand").fill("risk NSE:FIXTUREB")
        expect(p.get_by_label("Save this research answer summary privately",exact=True)).to_be_disabled()
        expect(p.locator("#gbPrivateHistoryForget")).to_be_disabled()
        expect(p.locator("#gbPrivateHistoryLoad")).to_be_disabled()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/gb-ai/forget") as forgotten:
            delayed_forget[0].continue_()
        p.unroute(forget_pattern)
        assert forgotten.value.ok and forgotten.value.json()["state"]=="forgotten"
        expect(p.locator("#gbPrivateHistoryLoad")).to_be_enabled()
        p.locator("#gbPrivateHistoryLoad").click()
        expect(p.locator("#gbPrivateHistoryStatus")).to_have_text("No saved answers.")
        print("QUANT PRIVATE AI MEMORY PASS: explicit exact command consent, receipt, close/reopen, foreign owner denial, confirmed forget",flush=True)
        p.locator("#gbCommand").fill("research NSE:FIXTUREB")
        model=p.get_by_label("Highlight verified evidence with local model",exact=True)
        expect(model).not_to_be_checked()
        model.check()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/gb-ai/query") as explained:
            p.locator("#gbSubmit").click()
        assert explained.value.ok,explained.value.text()
        assert explained.value.request.post_data_json=={"command":"research NSE:FIXTUREB","context":None,"explain":True}
        # Disposable CI deliberately configures no local model transport.
        assert explained.value.json()["model_review"]=={"state":"not_configured","items":[]}
        expect(p.locator("#gbResult")).to_contain_text("Local model not configured.")
        expect(model).not_to_be_checked()
        p.locator("#gbCommand").fill("risk NSE:FIXTUREB")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/gb-ai/command") as deterministic:
            p.locator("#gbSubmit").click()
        assert deterministic.value.ok and "explain" not in deterministic.value.request.post_data_json
        print("QUANT OPTIONAL LOCAL MODEL REVIEW PASS: exact explicit request, not configured disclosed, next deterministic command sends no model request",flush=True)
        p.locator("#gbChatMove").press("ArrowLeft")
        assert p.locator("#gbPanel").evaluate("(d)=>d.style.left.endsWith('px')")
        p.locator("#gbClose").click()
        expect(p.locator("#gbPanel")).to_be_hidden()
        # Global Stock Universe is present while viewing any app surface.
        p.get_by_role("combobox",name="Search Stock Universe").fill("FIXT")
        p.get_by_role("option",name=re.compile(r"FIXTUREB")).click()
        expect(p.locator("#quantInstrumentTitle")).to_have_text("FIXTUREB")
        research_path=origin+"/api/workspace/research"
        for control,frame in (("#quantSwingOpen","daily"),("#quantLongOpen","weekly")):
            with p.expect_response(lambda r:r.url==research_path) as report:
                p.locator(control).click()
            assert report.value.ok,report.value.text()
            data=report.value.json()
            assert report.value.request.header_value("x-gb-principal")==alice_uid
            assert report.value.request.post_data_json["timeframe"]==frame
            assert (data["symbol"],data["exchange"],data["timeframe"])==("FIXTUREB","NSE",frame)
            assert data["execution_eligible"] is False and data["live"] is False
            expect(p.locator("#t-quant-analysis")).to_be_visible()
            expect(p.locator("#labStatus")).to_contain_text("NSE FIXTUREB")
            expect(p.locator("#labPanels")).to_contain_text("Master Research Fusion")
            expect(p.locator("#labTimeframe")).to_have_value(frame)
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if frame=="daily":
                xray_path=origin+"/api/workspace/research/xray"
                xray_calls=[]
                def track_xray(req):
                    if req.url==xray_path:xray_calls.append(req.url)
                p.on("request",track_xray)
                p.get_by_label("X-Ray observation",exact=True).select_option("0")
                assert not xray_calls,"selecting a candle caused an implicit request"
                with p.expect_response(lambda r:r.url==xray_path) as xray_reply:
                    p.locator("#labXray").get_by_role("button",name="Read selected prefix metrics",exact=True).click()
                assert xray_reply.value.ok,xray_reply.value.text()
                assert xray_reply.value.request.header_value("x-gb-principal")==alice_uid
                xray_witness=xray_reply.value.json();assert xray_witness["source_report_sha256"]==data["evidence_sha256"] and xray_witness["prefix_observations"]==1
                expect(p.locator("#labXray")).to_contain_text("Selected prefix metrics")
                expect(p.locator("#labXray")).to_contain_text("Session-dependent studies unavailable")
                p.get_by_label("X-Ray observation",exact=True).select_option(str(len(data["bars"])-1))
                expect(p.locator("#labXray [data-xray-prefix]")).to_be_empty()
                assert len(xray_calls)==1
                p.remove_listener("request",track_xray)
                print("QUANT MARKET X-RAY PREFIX PASS: explicit existing chart observation, exact source/digest/principal and stale view cleared",flush=True)
            p.locator("#gbQuickTabs").get_by_role("button",name="FIXTUREB",exact=True).click()
        _open_quant_page(p,"Labs")
        expect(p.locator("#t-quant-labs")).to_be_visible()
        expect(p.locator("#t-quant-analysis")).to_be_hidden()
        p.locator("#dockKind").select_option("portfolio")
        p.locator("#dockNew").click()
        expect(p.locator("#dockSelection")).to_contain_text("Add to Portfolio")
        p.get_by_label("Catalog symbol prefix",exact=True).fill("FIXTUREB")
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/labs/catalog")) as lookup:
            p.get_by_role("button",name="Find instruments",exact=True).click()
        assert lookup.value.ok,lookup.value.text()
        assert lookup.value.request.header_value("x-gb-principal")==alice_uid
        p.get_by_role("button",name="Add FIXTUREB",exact=True).click()
        p.locator("#dockCommandOpen").click()
        p.locator("#dockCommandSearch").fill("Portfolio Allocation")
        p.locator("#dockCommandResults").get_by_role("button",name="Add Portfolio Allocation",exact=True).click()
        expect(p.locator("#dockCommandPalette")).to_be_hidden()
        expect(p.locator("#dockCanvas")).to_contain_text("100.0000")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        from quant_copilot_browser import exercise_quant_copilot
        exercise_quant_copilot(p,origin,alice_uid,"FIXTUREB")
        # Same owner retained the Desk citation fixture earlier; read it from
        # normal Quant notebook, not a second backtest or a broker request.
        p.locator("#dockTools").get_by_role("button",name="Research Notepad",exact=True).click()
        p.get_by_role("button",name="Load citation strategies",exact=True).click()
        pick=p.get_by_label("Citation saved strategy revision",exact=True)
        option=pick.locator("option").filter(has_text="BROWSER STRATEGY")
        expect(option).to_have_count(1)
        pick.select_option(value=option.get_attribute("value"))
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/backtest/reports") as runs:
            p.get_by_role("button",name="Load citation completed runs",exact=True).click()
        assert runs.value.ok and runs.value.request.header_value("x-gb-principal")==alice_uid
        retained=runs.value.json()["items"][0]
        p.get_by_label("Citation completed run",exact=True).select_option(retained["run_id"])
        p.get_by_role("button",name="Link completed run citation",exact=True).click()
        expect(p.get_by_text("Completed historical run "+retained["run_id"],exact=False)).to_be_visible()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/backtest/report") as opened:
            p.get_by_role("button",name="Inspect citation 1",exact=True).click()
        assert opened.value.ok and opened.value.request.header_value("x-gb-principal")==alice_uid
        expect(p.get_by_text("Retained historical simulation",exact=False)).to_be_visible()
        print("QUANT COMPLETED RUN CITATION PASS: normal notebook read exact existing retained report without recomputation",flush=True)
        # Native Quant drawer and same authenticated request path must support
        # the new historical identities, not only the legacy Desk notebook.
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/labs/citations/chart-drawings") as chart_history:
            p.get_by_role("button",name="Load citation chart revisions",exact=True).click()
        assert chart_history.value.ok and chart_history.value.request.header_value("x-gb-principal")==alice_uid
        chart_ref=next(x for x in chart_history.value.json()["items"] if x["revision"]==1)
        chart_value=chart_ref["instrument_id"]+"|"+str(chart_ref["revision"])+"|"+chart_ref["evidence_sha256"]
        p.get_by_label("Citation chart drawing revision",exact=True).select_option(chart_value)
        p.get_by_role("button",name="Link chart revision citation",exact=True).click()
        expect(p.get_by_text("Chart drawing revision "+chart_ref["instrument_id"],exact=False)).to_be_visible()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/labs/citations/chart-drawing") as inspected_chart:
            p.get_by_role("button",name="Inspect citation 2",exact=True).click()
        assert inspected_chart.value.ok and inspected_chart.value.request.header_value("x-gb-principal")==alice_uid
        expect(p.get_by_text("Historical drawing annotations",exact=False)).to_be_visible()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/research/library") as datasets:
            p.get_by_role("button",name="Load citation retained scan datasets",exact=True).click()
        assert datasets.value.ok
        dataset=next(x for x in datasets.value.json()["items"] if x["timeframe"]=="scan_result")
        p.get_by_label("Citation retained scan dataset",exact=True).select_option(dataset["report_id"])
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/labs/citations/scan-matches") as selected_matches:
            p.get_by_role("button",name="Load citation retained matches",exact=True).click()
        assert selected_matches.value.ok and selected_matches.value.request.header_value("x-gb-principal")==alice_uid
        matched=selected_matches.value.json()["items"][0]["ref"]
        p.get_by_label("Citation retained scan match",exact=True).select_option(matched["instrument_id"]+"|"+matched["row_sha256"])
        p.get_by_role("button",name="Link retained scan match citation",exact=True).click()
        expect(p.get_by_text("Retained scan match "+matched["instrument_id"],exact=False)).to_be_visible()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/labs/citations/scan-match") as inspected_match:
            p.get_by_role("button",name="Inspect citation 3",exact=True).click()
        assert inspected_match.value.ok and inspected_match.value.request.header_value("x-gb-principal")==alice_uid
        expect(p.get_by_text("Retained exact scan match",exact=False)).to_be_visible()
        print("QUANT HISTORICAL NOTEBOOK CITATIONS PASS: actual chart revision and exact retained scan matching row via native mobile request path",flush=True)
        from pinned_chart_range_browser import exercise_pinned_chart_range_browser
        exercise_pinned_chart_range_browser(p,origin)
        from option_archive_browser import exercise_option_archive_browser
        exercise_option_archive_browser(p,origin,_open_quant_page)
        from option_term_browser import exercise_option_term_browser
        exercise_option_term_browser(p,origin)
        _open_quant_page(p,"Builder")
        expect(p.locator("#builderPrincipal")).to_contain_text("alice")
        label="Quant Lab native Editor"
        p.locator("#builderName").fill(label)
        p.locator("#builderInstrument").select_option("BN")
        quick_backtest=p.locator("#quantBuilderBacktest")
        expect(quick_backtest).to_be_visible()
        # An incomplete number must not silently save its last valid setting.
        numeric=p.locator('#t-build input[data-gb-draft-number="true"]:visible').first
        prior=numeric.input_value()
        numeric.fill("")
        quick_backtest.click()
        expect(p.locator("#status")).to_contain_text("Finish the invalid numeric input")
        expect(p.locator("#builderSavedActions details")).to_have_count(0)
        numeric.fill(prior)
        # The current shared Builder exposes an explicit hedge action and numbered copy controls.
        p.locator("#t-build").get_by_role("button",name="Add hedge leg (multi-leg draft)",exact=True).click()
        expect(p.locator("#t-build").get_by_role("button",name="Copy leg 2",exact=True)).to_be_visible()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/strategies/save") as save_strategy, \
             p.expect_response(lambda r:r.url.endswith("/api/workspace/backtest/coverage")) as quick_coverage:
            quick_backtest.click()
        assert save_strategy.value.ok,save_strategy.value.text()
        saved_strategy=save_strategy.value.json()
        assert save_strategy.value.request.header_value("x-gb-principal")==alice_uid
        assert not saved_strategy["is_public"] and saved_strategy["instrument"]=="BN"
        label=label+" Copy 1"
        assert saved_strategy["name"]==label
        expect(p.locator("#status")).to_contain_text("Private Backtest copy saved")
        assert quick_coverage.value.ok,quick_coverage.value.text()
        assert quick_coverage.value.request.header_value("x-gb-principal")==alice_uid
        assert quick_coverage.value.request.post_data_json=={
            "strategy_id":saved_strategy["strategy_id"],"snapshot_hash":saved_strategy["snapshot_hash"],
            "archive_source":"existing_archive"}
        assert quick_coverage.value.json()["archive_source"]=="existing_archive"
        expect(p.locator("#builderSavedActions details[open]")).to_be_visible()
        _open_quant_page(p,"Library")
        expect(quick_backtest).to_be_hidden()
        entry=p.locator("#libraryItems article").filter(has_text=label)
        expect(entry).to_contain_text("Private")
        entry.get_by_role("link",name="Open in Strategy Builder",exact=True).click()
        expect(p.locator("#t-quant-builder")).to_be_visible()
        expect(p.locator("#builderName")).to_have_value(label)
        assert p.url==url
        _open_quant_page(p,"Library")

        with p.expect_response(lambda r:r.url.endswith("/api/workspace/backtest/coverage")) as coverage:
            entry.get_by_role("button",name="Open in Backtest Results",exact=True).click()
        assert coverage.value.ok,coverage.value.text()
        bound=coverage.value.json()
        assert coverage.value.request.header_value("x-gb-principal")==alice_uid
        assert (bound["strategy_id"],bound["snapshot_hash"])==(saved_strategy["strategy_id"],saved_strategy["snapshot_hash"])
        assert bound["archive_source"]=="existing_archive"
        assert bound["execution_eligible"] is False and bound["live_orders_enabled"] is False
        expect(p.locator("#t-res")).to_be_visible()
        expect(p.locator("#quantResultsStatus")).to_contain_text(saved_strategy["snapshot_hash"])
        expect(p.locator("#t-quant-builder")).to_be_hidden()
        if bound["state"]!="verified":
            expect(p.locator("#quantResultsReport")).to_contain_text("Available trading days: unavailable")
            expect(p.locator("#quantResultsReport").get_by_role("button",name="Run historical backtest")).to_be_disabled()
        _open_quant_page(p,"Library")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/trading/templates") as templates:
            entry.get_by_role("button",name="Select for Paper / Live",exact=True).click()
        assert templates.value.ok and templates.value.request.header_value("x-gb-principal")==alice_uid
        expected=[v for v in templates.value.json()["items"] if v["strategy_id"]==saved_strategy["strategy_id"]]
        assert len(expected)==1 and expected[0]["snapshot_hash"]==saved_strategy["snapshot_hash"]
        expect(p.locator("#t-paper")).to_be_visible()
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/strategies/review") as review:
            p.locator("#quantRunReview").click()
        assert review.value.ok,review.value.text()
        assert review.value.request.post_data_json=={"strategy_id":saved_strategy["strategy_id"],"snapshot_hash":saved_strategy["snapshot_hash"]}
        assert review.value.json()["execution_eligible"] is False
        expect(p.locator("#quantRunReviewDetail")).to_contain_text("2 legs")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/trading/runs") as rec:
            p.locator("#quantRunMode").select_option("live")
        assert rec.value.ok and rec.value.json()["live_orders_enabled"] is False
        expect(p.locator("#quantRunStatus")).to_contain_text("saved live checkpoints")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/quant-lab/startup") as archive:
            _open_quant_page(p,"Data")
        assert archive.value.ok and archive.value.json()["manual_download_required"] is False
        expect(p.locator("#quantDataOverview")).to_contain_text("NIFTY 50")
        archived_choice=p.locator("#quantArchiveRevision").locator("option").filter(has_text=saved_strategy["snapshot_hash"][:8])
        expect(archived_choice).to_have_count(1)
        p.locator("#quantArchiveRevision").select_option(archived_choice.get_attribute("value"))
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/backtest/coverage") as verified:
            p.locator("#quantArchiveForm").get_by_role("button",name="Check data availability",exact=True).click()
        assert verified.value.ok,verified.value.text()
        assert verified.value.request.header_value("x-gb-principal")==alice_uid
        assert verified.value.json()["snapshot_hash"]==saved_strategy["snapshot_hash"]
        expect(p.locator("#quantArchiveResult")).to_contain_text("Coverage only")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        inbox_path=origin+"/api/workspace/notifications/"
        expect(p.locator("#quantNoticeBell")).to_be_visible()
        with p.expect_response(lambda r:r.url==inbox_path+"list") as inbox:
            p.locator("#quantNoticeBell").click()
        assert inbox.value.ok and inbox.value.request.header_value("x-gb-principal")==alice_uid
        expect(p.locator("#t-alerts")).to_be_visible()
        notice=inbox.value.json()
        expect(p.locator("#quantNoticeBell")).to_have_attribute("aria-label","Alerts · "+str(notice["unread"])+" unread notifications")
        expect(p.locator("#quantNavAlerts")).to_have_attribute("aria-label","Alerts · "+str(notice["unread"])+" unread notifications")
        assert p.locator("#quantUnreadBadge").inner_text()==(str(notice["unread"]) if notice["unread"]<=99 else "99+")
        if notice["items"]:
            item=notice["items"][0]
            saved_notice=p.locator("#quantNoticeRows article").first
            expect(saved_notice).to_contain_text(item["message"])
            should_read=item["read_at"] is None
            with p.expect_response(lambda r:r.url==inbox_path+"list") as after_mark:
                with p.expect_response(lambda r:r.url==inbox_path+"mark") as mark_notice:
                    saved_notice.get_by_role("button",name="Mark read" if should_read else "Mark unread",exact=True).click()
            refreshed=after_mark.value.json()["unread"]
            expect(p.locator("#quantNoticeBell")).to_have_attribute("aria-label","Alerts · "+str(refreshed)+" unread notifications")
            assert mark_notice.value.ok,mark_notice.value.text()
            assert mark_notice.value.json()["event_id"]==item["event_id"]
            assert bool(mark_notice.value.json()["read_at"]) is should_read
            assert bob.request.post(inbox_path+"mark",headers={"Origin":origin,"X-GB-Principal":alice_uid},
                data={"event_id":item["event_id"],"read":True}).status==409
        else:
            expect(p.locator("#quantNoticeStatus")).to_have_text("No recorded notifications")
        print("QUANT GLOBAL UNREAD PASS: normal header shortcut, owner-bound exact count and mark refresh; signed-out badge cleared",flush=True)
        # Explicit configure path on the real 390px Quant Alerts page.
        config=p.locator("#quantConfiguredAlerts")
        config.get_by_text("Configure retained market alerts",exact=True).click()
        expect(p.locator("#quantConfiguredAlertStatus")).to_contain_text("stored alert rule(s)")
        config.locator("[name=name]").fill("Phone explicit close rule")
        config.locator("[name=symbol]").fill("FIXTUREB")
        config.locator("[name=field]").select_option("rsi")
        expect(config.locator("[name=period]")).to_have_value("14")
        config.locator("[name=field]").select_option("close")
        config.locator("[name=threshold]").fill("100")
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/alerts/create")) as configured:
            config.get_by_role("button",name="Save and enable rule",exact=True).click()
        assert configured.value.request.post_data_json==dict(name="Phone explicit close rule",exchange="NSE",
            symbol="FIXTUREB",field="close",operator="gt",threshold="100",params={}),configured.value.request.post_data_json
        assert configured.value.ok,(configured.value.text(),configured.value.request.post_data_json)
        assert configured.value.request.header_value("x-gb-principal")==alice_uid
        created=configured.value.json()
        assert created["criteria"]["filters"]=={"left":{"field":"close","offset":0},"op":"gt","right":{"number":"100"}}
        item=config.locator("article").filter(has_text="Phone explicit close rule")
        expect(item).to_contain_text("Enabled")
        assert not any(x["scan_id"]==created["scan_id"] for x in bob.request.get(origin+"/api/workspace/alerts/rules").json()["items"])
        wrong_principal={"Origin":origin,"X-GB-Principal":alice_uid}
        assert bob.request.get(origin+"/api/workspace/alerts/rules",headers=wrong_principal).status==409
        assert bob.request.post(origin+"/api/workspace/alerts/create",headers=wrong_principal,
            data=configured.value.request.post_data_json).status==409
        assert not any(x["name"]==created["name"] for x in bob.request.get(origin+"/api/workspace/alerts/rules").json()["items"])
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/scans/alerts/set")) as off:
            item.get_by_role("button",name="Disable rule",exact=True).click()
        assert off.value.ok and off.value.json()["enabled"] is False
        expect(item).to_contain_text("Disabled")
        _open_quant_page(p,"Settings");_open_quant_page(p,"Alerts")
        config.get_by_text("Configure retained market alerts",exact=True).click();expect(item).to_contain_text("Disabled")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert alice.request.post(origin+"/api/workspace/scans/archive",headers={"Origin":origin},
            data={"scan_id":created["scan_id"]}).ok
        # Weekly is explicit, not a renamed daily alert.
        config.locator("[name=name]").fill("Phone explicit weekly rule")
        config.locator("[name=symbol]").fill("PERIODFIXTURE")
        config.locator("[name=exchange]").select_option("BSE")
        config.locator("[name=timeframe]").select_option("weekly")
        config.locator("[name=threshold]").fill("100")
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/alerts/create")) as weekly:
            config.get_by_role("button",name="Save and enable rule",exact=True).click()
        assert weekly.value.request.post_data_json==dict(name="Phone explicit weekly rule",exchange="BSE",
            symbol="PERIODFIXTURE",field="close",operator="gt",threshold="100",params={},timeframe="weekly")
        assert weekly.value.ok,weekly.value.text()
        chosen=weekly.value.json();assert chosen["criteria"]["timeframe"]=="weekly" and chosen["enabled"]
        week_item=config.locator("article").filter(has_text="Phone explicit weekly rule")
        expect(week_item).to_contain_text("weekly")
        assert bob.request.post(origin+"/api/workspace/alerts/create",headers=wrong_principal,
            data=weekly.value.request.post_data_json).status==409
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/scans/alerts/set")) as off_week:
            week_item.get_by_role("button",name="Disable rule",exact=True).click()
        assert off_week.value.ok and not off_week.value.json()["enabled"]
        expect(week_item).to_contain_text("Disabled")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert alice.request.post(origin+"/api/workspace/scans/archive",headers={"Origin":origin},
            data={"scan_id":chosen["scan_id"]}).ok
        # Minute rule is deliberately price/volume only; the UI disables all
        # unsupported indicators before saving, including on timeframe switch.
        config.locator("[name=name]").fill("Phone explicit minute rule")
        config.locator("[name=symbol]").fill("FIXTUREB")
        config.locator("[name=field]").select_option("rsi")
        config.locator("[name=timeframe]").select_option("intraday")
        expect(config.locator("[name=field]")).to_have_value("close")
        assert config.locator('[name=field] option[value=rsi]').is_disabled()
        config.locator("[name=threshold]").fill("100")
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/alerts/create")) as minute:
            config.get_by_role("button",name="Save and enable rule",exact=True).click()
        assert minute.value.request.post_data_json==dict(name="Phone explicit minute rule",exchange="NSE",
            symbol="FIXTUREB",field="close",operator="gt",threshold="100",params={},timeframe="intraday")
        assert minute.value.ok,minute.value.text()
        chosen=minute.value.json();assert chosen["criteria"]["timeframe"]=="intraday" and chosen["enabled"]
        minute_item=config.locator("article").filter(has_text="Phone explicit minute rule")
        expect(minute_item).to_contain_text("intraday")
        assert bob.request.post(origin+"/api/workspace/alerts/create",headers=wrong_principal,
            data=minute.value.request.post_data_json).status==409
        with p.expect_response(lambda r:r.url.endswith("/api/workspace/scans/alerts/set")) as off_minute:
            minute_item.get_by_role("button",name="Disable rule",exact=True).click()
        assert off_minute.value.ok and not off_minute.value.json()["enabled"]
        expect(minute_item).to_contain_text("Disabled")
        _open_quant_page(p,"Scan")
        library_minute=p.locator("#scanLibrary article").filter(has_text="Phone explicit minute rule")
        expect(library_minute).to_contain_text("manage in Alerts Center")
        expect(library_minute.get_by_role("button",name="Load saved scan",exact=True)).to_have_count(0)
        expect(library_minute.get_by_role("button",name="Duplicate scan",exact=True)).to_have_count(0)
        _open_quant_page(p,"Alerts")
        config.get_by_text("Configure retained market alerts",exact=True).click()
        expect(minute_item).to_contain_text("Disabled")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert alice.request.post(origin+"/api/workspace/scans/archive",headers={"Origin":origin},
            data={"scan_id":chosen["scan_id"]}).ok
        print("CONFIGURED INTRADAY EQUITY ALERT MOBILE PASS: exact price/volume only, explicit timeframe and symbol, owner-bound create and toggle",flush=True)
        config.get_by_text("Configure retained market alerts",exact=True).click()
        print("CONFIGURED WEEKLY ALERT MOBILE PASS: explicit weekly timeframe and symbol, owner-bound create and toggle",flush=True)
        print("CONFIGURED DAILY ALERT MOBILE PASS: create, exact private condition, toggle, reopen and foreign denial",flush=True)
        p.locator("#quantNoticePrefs summary").click()
        expect(p.locator("#quantNoticePrefStatus")).to_contain_text("Saved preferences")
        expect(p.locator("#quantAnnounceForm")).to_be_hidden()
        expect(p.locator("#quantNoticeCategories")).to_contain_text("Critical notices are always delivered")
        pref=p.get_by_label("Noncritical market notices",exact=True)
        initial=pref.is_checked()
        with p.expect_response(lambda r:r.url==inbox_path+"preferences/save") as saved_pref:
            pref.set_checked(not initial)
        assert saved_pref.value.ok and saved_pref.value.request.header_value("x-gb-principal")==alice_uid
        expect(p.locator("#quantNoticePrefStatus")).to_contain_text("Saved preferences")
        expect(pref).to_be_checked(checked=not initial)
        assert bob.request.post(inbox_path+"preferences/save",headers={"Origin":origin,"X-GB-Principal":alice_uid},
            data={"category":"market","enabled":initial}).status==409
        p.locator("#quantQuietStart").fill("22:00");p.locator("#quantQuietEnd").fill("06:00")
        with p.expect_response(lambda r:r.url==inbox_path+"quiet-hours/save") as quiet:
            p.locator("#quantQuietSave").click()
        assert quiet.value.ok and quiet.value.json()["quiet_hours"]=={"start_minute":1320,"end_minute":360,"tz":"Asia/Kolkata"}
        expect(p.locator("#quantNoticePrefStatus")).to_contain_text("Saved preferences")
        _open_quant_page(p,"Settings");_open_quant_page(p,"Alerts");p.locator("#quantNoticePrefs summary").click()
        expect(p.locator("#quantQuietStart")).to_have_value("22:00")
        expect(p.locator("#quantQuietEnd")).to_have_value("06:00")
        expect(pref).to_be_checked(checked=not initial)
        p.locator("#quantQuietClear").click()
        expect(p.locator("#quantQuietStart")).to_have_value("")
        p.get_by_label("Noncritical market notices",exact=True).set_checked(initial)
        expect(p.locator("#quantNoticePrefStatus")).to_contain_text("Saved preferences")
        print("QUANT NOTIFICATION PREFERENCES PASS: canonical saved category and IST quiet hours reopen; critical unchanged; owner announcement authorized and withdrawn, other account denied",flush=True)
        expect(p.locator("#quantPaperControls")).to_be_hidden()
        assert not [r for r in requests if r.endswith(("/trading/live-start","/trading/start","/trading/reconcile","/trading/paper/stop"))]
        _open_quant_page(p,"Builder")
        p.locator("#builderName").fill("Local draft edit")
        p.locator("#builderLibrary").select_option(saved_strategy["strategy_id"])
        p.get_by_role("button",name="Load into Builder",exact=True).click()
        expect(p.locator("#builderName")).to_have_value(label)
        p.locator("#builderName").fill("Keep my current Builder draft")
        with p.expect_response(lambda r:r.url==origin+"/api/workspace/strategies/export") as copied:
            p.locator("#builderCopyLegs").click()
        assert copied.value.ok and copied.value.request.header_value("x-gb-principal")==alice_uid
        assert copied.value.json()["snapshot_hash"]==saved_strategy["snapshot_hash"]
        expect(p.locator("#status")).to_contain_text("পৃথক rule group যোগ হয়েছে")
        expect(p.locator("#builderName")).to_have_value("Keep my current Builder draft")
        expect(p.locator("#builderInstrument")).to_have_value("BN")
        expect(p.locator("#t-build summary").filter(has_text="Library · Case")).to_have_count(1)
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert all(row["strategy_id"]!=saved_strategy["strategy_id"] for row in
                   bob.request.get(origin+"/api/workspace/strategies").json()["items"])
        archived_strategy=alice.request.post(origin+"/api/workspace/strategies/archive",headers={"Origin":origin},
            data={"strategy_id":saved_strategy["strategy_id"],"visibility_revision":saved_strategy["visibility_revision"]})
        assert archived_strategy.ok,archived_strategy.text()
        _open_quant_page(p,"Home")
        _open_quant_page(p,"Scan")
        expect(p.locator("#scanSymbols")).to_have_value("FIXTUREB")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        name="Quant Lab private scan"
        p.locator("#scanName").fill(name)
        with p.expect_response(lambda r:r.url==origin+path+"/save") as save:
            p.locator("#scanSave").click()
        assert save.value.ok,save.value.text()
        saved=save.value.json()
        row=p.locator("#scanLibrary article").filter(has_text=name)
        expect(row).to_contain_text(name)
        row.get_by_role("button",name="Load saved scan",exact=True).click()
        expect(p.locator("#scanStatus")).to_contain_text("Loaded immutable")
        expect(row.get_by_role("button",name="Enable daily match alert")).to_be_visible()
        p.once("dialog",lambda d:d.accept())
        with p.expect_response(lambda r:r.url==origin+path+"/alerts/set") as enabled:
            row.get_by_role("button",name="Enable daily match alert").click()
        assert enabled.value.ok,enabled.value.text()
        assert enabled.value.json()["scan_id"]==saved["scan_id"] and enabled.value.json()["digest"]==saved["digest"]
        expect(row.get_by_role("button",name="Disable daily match alert")).to_be_visible()
        assert not any(x["scan_id"]==saved["scan_id"] for x in bob.request.get(origin+path+"/alerts").json()["items"])
        with p.expect_response(lambda r:r.url==origin+path+"/alerts/set") as disabled:
            row.get_by_role("button",name="Disable daily match alert").click()
        assert disabled.value.ok and disabled.value.json()["enabled"] is False
        expect(row.get_by_role("button",name="Enable daily match alert")).to_be_visible()
        print("SAVED SCAN ALERT MOBILE CONTROL PASS: exact private saved revision enable/disable",flush=True)
        assert not any(x["scan_id"]==saved["scan_id"] for x in
                       bob.request.get(origin+path+"/library").json()["items"])
        from saved_scan_dock_browser import exercise_saved_scan_dock_browser
        exercise_saved_scan_dock_browser(p,origin,saved)
        # Returning to Scan normally starts library + alert refresh. Await the
        # old owner's settled visible controls before intentionally replacing
        # the cookie; otherwise that in-flight GET legitimately clears the page
        # before this deliberate stale WRITE acceptance can exercise its fence.
        expect(p.locator("#t-scan")).to_be_visible()
        expect(p.locator("#scanLibraryRefresh")).to_be_enabled()
        expect(row).to_contain_text(name)
        expect(p.locator("#scanName")).to_be_visible()
        p.locator("#scanName").fill("Must not be saved under the changed session")
        # A changed session cannot save another account's already-rendered draft.
        alice.add_cookies(bob.cookies())
        assert alice.request.get(origin+"/api/auth/me").json()["uid"]==bob_uid
        stale=alice.request.get(origin+"/api/workspace/labs/layout",headers={"X-GB-Principal":alice_uid})
        assert stale.status==409 and stale.json()["error"]=="profile_session_changed"

        with p.expect_response(lambda r:r.url==origin+path+"/save") as denied:
            p.locator("#scanSave").click()
        assert denied.value.status==409,denied.value.text()
        expect(p.locator("#t-scan")).to_be_hidden()
        expect(p.locator("#t-home")).to_contain_text("সাইন ইন দরকার")
        expect(p.locator("#scanLibrary")).to_be_empty()
        expect(p.locator("#labSymbol")).to_have_value("")
        expect(p.locator("#labPanels")).to_be_empty()
        expect(p.locator("#dockSelection")).to_be_empty()
        expect(p.locator("#builderName")).to_have_value("")
        expect(p.locator("#quantResultsReport")).to_be_empty()
        expect(p.locator("#libraryItems")).to_be_empty()
        assert all(x["name"]!="Must not be saved under the changed session" for x in
                   bob.request.get(origin+path+"/library").json()["items"])
        assert not errors,errors
        assert not [r for r in requests if not r.startswith(origin+"/") or "/api/mkt/" in r],requests
    finally:
        alice.add_cookies(cookies)
        p.close()
    archived=alice.request.post(origin+path+"/archive",headers={"Origin":origin},data={"scan_id":saved["scan_id"]})
    assert archived.ok,archived.text()
    print("QUANT LAB WORKSPACE BROWSER PASS: fresh canonical sign-in/sign-out plus stored Scanner, Instrument, Chart, Swing and Long-term evidence, Portfolio Lab, Builder and archive Results share one session; stale account denied",flush=True)


def _signed_in_strategy_builder(browser, origin):
    """Drive the same origin and two genuine account sessions on real PG."""
    with browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},
                             is_mobile=True,has_touch=True) as context, \
         browser.new_context(ignore_https_errors=True) as other:
        page=context.new_page()
        errors=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.on("dialog",lambda dialog:dialog.accept())
        page.goto(origin+"/strategy-builder")
        expect(page.locator("#status")).to_contain_text("Workspace-এ ফিরে সাইন ইন করো।")
        expect(page.locator("#builderEditor")).to_be_hidden()
        startup_url=origin+"/api/workspace/quant-lab/startup"
        assert context.request.get(startup_url).status==401
        for who, ctx in (("alice",context),("bob",other)):
            login=ctx.request.post(origin+"/api/auth/login",headers={"Origin":origin},
                                   data={"username":who,"password":"ci-fixture-password-123"})
            assert login.ok,login.text()
            if who=="alice":
                added=ctx.request.post(origin+"/api/workspace/watchlist/add",headers={"Origin":origin},
                                       data={"symbol":"GBHOMEQATEST","exchange":"NSE"})
                assert added.ok,added.text()
                home_watch_id=added.json()["id"]
            startup=ctx.request.get(startup_url)
            assert startup.ok,startup.text()
            ready=startup.json()
            assert ready["product"]=="Green Bull The Quant Analysis Lab"
            assert ready["session"]["username"]==who
            assert [row["instrument"] for row in ready["spot"]]==["BN","FIN","N50","SEN"]
            assert all(row["coverage_verified"] is False and row["live"] is False
                       and len(row["recent_observations"])<=24 for row in ready["spot"])
            assert ready["home"]["market_session"]=="unverified"
            watch=ready["home"]["watchlist"]
            assert watch["state"]=="available"
            assert ({"symbol":"GBHOMEQATEST","exchange":"NSE"} in watch["items"])==(who=="alice")
            assert all(set(item)=={"symbol","exchange"} for item in watch["items"])
            assert ready["execution_eligible"] is False
        _quant_scanner(browser,origin,context,other)
        from quant_route_scroll_browser import exercise_quant_route_scroll
        exercise_quant_route_scroll(browser,origin,_open_quant_page)
        removed=context.request.post(origin+"/api/workspace/watchlist/delete",headers={"Origin":origin},
                                     data={"id":home_watch_id})
        assert removed.ok,removed.text()
        page.goto(origin)
        launcher=page.locator("#gbLauncher")
        expect(launcher).to_be_visible()
        before_scroll=page.evaluate("window.scrollY")
        launcher.click()
        chat=page.get_by_role("dialog",name="GB AI")
        expect(chat).to_be_visible()
        assert page.evaluate("window.scrollY")==before_scroll
        header=page.locator("#gbChatTitle").bounding_box()
        first=chat.bounding_box()
        assert header and first and first["y"]>30
        # Real Chromium touch input exercises capture, movement and release.
        cdp=context.new_cdp_session(page)
        x,y=header["x"]+20,header["y"]+header["height"]/2
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y}]})
        cdp.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":x,"y":y-36}]})
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        page.wait_for_function("(y)=>document.querySelector('#gbPanel').getBoundingClientRect().y<y-12",arg=first["y"])
        moved=chat.bounding_box()
        assert 0<=moved["x"] and 0<=moved["y"] and moved["x"]+moved["width"]<=390
        chat.get_by_role("button",name="Help",exact=True).click()
        expect(page.locator("#gbChatThread li")).to_have_count(2)
        expect(page.locator("#gbChatThread .gb-chat-user")).to_contain_text("Hey GB help")
        expect(page.locator("#gbChatThread .gb-chat-assistant")).to_contain_text("read-only")
        chat.get_by_role("button",name="Close GB AI").click()
        expect(chat).to_be_hidden()
        expect(launcher).to_be_focused()
        launcher.click()
        expect(page.locator("#gbChatThread li")).to_have_count(2)
        chat.get_by_role("button",name="Move GB AI chat with arrow keys").press("ArrowUp")
        after=chat.bounding_box()
        assert after["y"]<=moved["y"] and after["y"]>=0
        chat.get_by_role("button",name="Move GB AI chat with arrow keys").press("Escape")
        expect(chat).to_be_hidden()
        bob_page=other.new_page()
        bob_page.goto(origin)
        bob_page.locator("#gbLauncher").click()
        expect(bob_page.locator("#gbChatThread li")).to_have_count(0)
        bob_page.close()
        quiet_url=origin+"/api/workspace/notifications/quiet-hours/save"
        quiet=context.request.get(origin+"/api/workspace/notifications/preferences").json()["quiet_hours"]
        quiet_response=context.request.post(quiet_url,headers={"Origin":origin},
                                            data={"start_minute":None,"end_minute":None})
        assert quiet_response.ok,quiet_response.text()
        settings=page.locator("#deskSettings > summary")
        settings.click()
        gb_settings=page.locator("#gbAISettings")
        gb_settings.locator("summary").click()
        recognize=gb_settings.get_by_label("Use the current instrument or chart as context")
        expect(recognize).to_be_enabled()
        expect(recognize).not_to_be_checked()
        recognize.check()
        gb_settings.get_by_role("button",name="Save GB AI settings").click()
        expect(gb_settings.locator("#gbPopupSettingsStatus")).to_have_text("Saved for this account.")
        endpoint=origin+"/api/workspace/gb-ai/popup-settings"
        headers={"Origin":origin}
        assert context.request.post(endpoint,headers=headers,data={}).json()["settings"]["screen_context"] is True
        assert other.request.post(endpoint,headers=headers,data={}).json()["settings"]["screen_context"] is False
        settings.click()

        # Explicit fresh private notice fixtures. These exercise the popup,
        # not real broker alerts or real orders.
        from datetime import datetime, timezone
        timestamp=datetime.now(timezone.utc).isoformat()
        def fixture_notice(severity,category,message):
            return dict(event_id=str(uuid.uuid4()),severity=severity,category=category,message=message,
                        recorded_at=timestamp,read_at=None,execution_mode=None,run_id=None)
        notices=[fixture_notice("critical","system","Popup fixture · urgent"),
                 fixture_notice("warning","market","Popup fixture · market"),
                 fixture_notice("warning","market","Popup fixture · open chat")]
        pattern="**/api/workspace/notifications/list"
        page.route(pattern,lambda route:route.fulfill(json=dict(items=notices,unread=len(notices),next=None)))
        page.locator("#notificationRefresh").click()
        preview=page.locator("#gbAlertPreview")
        expect(preview).to_contain_text("Popup fixture · urgent")
        preview.click()
        page.get_by_role("button",name="See analysis",exact=True).click()
        expect(chat).to_be_visible()
        expect(page.locator("#gbResult")).to_contain_text("Popup fixture · urgent")
        chat.get_by_role("button",name="Close GB AI").click()
        expect(preview).to_contain_text("Popup fixture · market")
        preview.click()
        page.get_by_role("button",name="Ignore",exact=True).click()
        expect(preview).to_contain_text("Popup fixture · open chat")
        preview.click()
        page.get_by_role("button",name="Open chat",exact=True).click()
        expect(chat).to_be_visible()
        expect(page.locator("#gbAlertPreview")).to_be_hidden()
        expect(page.locator("#gbResult")).to_be_empty()
        chat.get_by_role("button",name="Close GB AI").click()
        page.unroute(pattern)
        if quiet:
            restored=context.request.post(quiet_url,headers=headers,
                                          data={key:quiet[key] for key in ("start_minute","end_minute")})
            assert restored.ok,restored.text()
        page.get_by_role("link",name="Strategy Builder",exact=True).click()
        expect(page.locator("#builderPrincipal")).to_contain_text("alice")
        page.locator("#builderName").fill("Browser test · unsaved revision")
        page.locator("#gbLauncher").click()
        draft_chat=page.get_by_role("dialog",name="GB AI")
        prompt=draft_chat.locator("#gbCommand")
        prompt.fill("আমার স্ট্র্যাটেজি টা চেক করো ,")
        prompt.press("Enter")
        expect(draft_chat.locator("#gbContext")).to_contain_text("Browser test · unsaved revision")
        expect(draft_chat.locator(".gb-chat-assistant").last).to_contain_text("1টি leg")
        expect(draft_chat.locator("#gbResult")).to_contain_text("ব্যাকটেস্ট, সেভ বা অর্ডার নয়")
        prompt.fill("backtest রিপোর্ট টা anyalisis করে স্ট্র্যাটেজি টা টিউন করো")
        prompt.press("Enter")
        expect(draft_chat.locator(".gb-chat-assistant").last).to_contain_text("মেলানো ব্যাকটেস্ট রিপোর্ট সামনে নেই")
        draft_chat.get_by_role("button",name="Close GB AI").click()
        expect(draft_chat).to_be_hidden()
        page.locator("#builderName").fill("Browser test · two-leg")
        page.locator("#builderInstrument").select_option("BN")
        page.get_by_role("button",name="Add hedge leg (multi-leg draft)",exact=True).click()
        expect(page.locator("#t-build").get_by_role("button",name="Copy leg 2",exact=True)).to_be_visible()
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/strategies/save")) as saved_request:
            page.get_by_role("button",name="Save to Secure Library").click()
        result=saved_request.value
        assert result.ok,result.text()
        saved=result.json()
        assert saved["is_public"] is False and saved["instrument"]=="BN"
        body={"strategy_id":saved["strategy_id"]}
        other_library=other.request.get(origin+"/api/workspace/strategies").json()
        assert all(row["strategy_id"]!=body["strategy_id"] for row in other_library["items"])
        assert other.request.post(origin+"/api/workspace/strategies/export",headers={"Origin":origin},data=body).status==404
        # A same-browser account switch may not save the previous account's draft.
        foreign=other.request.post(origin+"/api/workspace/strategies/save",headers={"Origin":origin},
                                   data=result.request.post_data_json)
        assert foreign.status==401,foreign.text()
        page.locator("#builderName").fill("Uncommitted edit")
        page.locator("#builderLibrary").select_option(saved["strategy_id"])
        page.get_by_role("button",name="Load into Builder").click()
        expect(page.locator("#builderName")).to_have_value("Browser test · two-leg")
        page.goto(origin)
        page.locator('#deskNavigation a[href="#deskLibrary"]').click()
        entry=page.locator("#libraryItems article").filter(has_text="Browser test · two-leg")
        link=entry.get_by_role("link",name="Open in Strategy Builder",exact=True)
        expect(link).to_be_visible()
        direct=link.get_attribute("href")
        assert direct==f"/strategy-builder#revision={saved['strategy_id']}&snapshot={saved['snapshot_hash']}"
        link.click()
        expect(page.locator("#builderName")).to_have_value("Browser test · two-leg")
        expect(page.locator("#t-build").get_by_role("button",name="Copy leg 2",exact=True)).to_be_visible()
        stranger=other.new_page()
        seen=[]
        stranger.on("request",lambda req:seen.append(req.url))
        stranger.goto(origin+direct)
        expect(stranger.locator("#status")).to_contain_text("বর্তমান Strategy Library-তে পাওয়া যায়নি")
        expect(stranger.locator("#builderName")).to_have_value("")
        assert not any(url.endswith("/api/workspace/strategies/export") for url in seen)
        stranger.close()
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/backtest/coverage")) as checked:
            page.get_by_text("Backtest saved revision",exact=True).click()
        assert checked.value.ok,checked.value.text()
        assert checked.value.json()["snapshot_hash"]==saved["snapshot_hash"]
        page.get_by_role("button",name="Payoff & Risk",exact=True).click()
        date=page.get_by_label("Historical observation date")
        date.fill("2002-01-02")
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/backtest/payoff")) as payoff:
            page.get_by_role("button",name="Calculate from archive",exact=True).click()
        assert payoff.value.ok,payoff.value.text()
        report=payoff.value.json()
        assert report["state"]=="unavailable" and report["preview"] is None
        assert report["snapshot_hash"]==saved["snapshot_hash"] and not report["execution_eligible"]
        assert page.evaluate("localStorage.getItem('ab_S2')===null")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors,errors
    print("SIGNED-IN STRATEGY BUILDER PASS: same-origin editor, two legs, private save/reload, principal isolation",flush=True)


def _workspace_chart_modes(browser,origin):
    from uuid import uuid4

    def project(ctx,name,symbol="FIXTUREB"):
        lab=str(uuid4())
        panels=[dict(id=str(uuid4()),tool=tool,wide=False,note="")
                for tool in ("chart","chart","notes")]
        layout=dict(active=lab,labs=[dict(id=lab,name="Chart settings fixture",kind="stock",
                    members=[dict(exchange="NSE",symbol=symbol,weight="1")],strategy=None,panels=panels)])
        response=post(ctx,"save",dict(project_id=str(uuid4()),revision=0,name=name,layout=layout))
        assert response.ok,response.text()
        return response.json()

    def post(ctx,action,body):
        return ctx.request.post(origin+"/api/workspace/labs/projects/"+action,
                                headers={"Origin":origin},data=body)

    def login(ctx,name):
        res=ctx.request.post(origin+"/api/auth/login",headers={"Origin":origin},
                              data={"username":name,"password":"ci-fixture-password-123"})
        assert res.ok,res.text()

    def reopen(page,p):
        page.get_by_role("link",name="Research Workspace",exact=True).click()
        page.locator("#dockListProjects").click()
        expect(page.locator("#dockProjects option[value='"+p["project_id"]+"']")).to_have_count(1)
        page.locator("#dockProjects").select_option(p["project_id"])
        page.locator("#dockOpenProject").click()
        expect(page.locator("#dockProjectStatus")).to_contain_text("Opened project "+p["name"])

    with browser.new_context(ignore_https_errors=True,viewport={"width":1380,"height":900}) as alice, \
         browser.new_context(ignore_https_errors=True) as bob:
        login(alice,"alice");login(bob,"bob")
        a=project(alice,"Chart setup A");b=project(alice,"Chart setup B")
        other=project(bob,"Chart setup A")
        first=post(alice,"read",{"project_id":a["project_id"]}).json()
        wanted=dict(mode="linked",crosshair=True,timeframe=True)
        assert not post(bob,"chart-preferences",dict(project_id=a["project_id"],**wanted)).ok
        assert not post(bob,"read",{"project_id":a["project_id"]}).ok
        assert not post(alice,"chart-preferences",dict(project_id=a["project_id"],mode="linked",
                                                        crosshair="true",timeframe=False)).ok
        page=alice.new_page()
        page.on("dialog",lambda dialog:dialog.accept())
        page.goto(origin);reopen(page,a)
        mode=page.get_by_role("combobox",name="Chart mode",exact=True)
        follow=page.get_by_label("Sync timeframe",exact=True)
        cursor=page.get_by_label("Sync crosshair",exact=True)
        status=page.locator("#dockChartPrefsStatus")
        charts=page.locator("#dockCanvas .gb-chart-plot")
        frames=page.get_by_label("Chart timeframe",exact=True)
        linked=charts.nth(1).locator("[data-linked-cursor]")
        note=page.get_by_label("Research note",exact=True)
        expect(charts).to_have_count(2)
        expect(charts.nth(0).locator("[data-candle]").last).to_be_visible()
        expect(mode).to_have_value("independent")
        expect(cursor).to_be_disabled()
        candles=charts.nth(0).locator("[data-candle]")
        before_zoom=candles.count()
        charts.nth(0).locator("..").get_by_role("button",name="+",exact=True).click()
        zoomed=candles.count()
        assert 0<zoomed<before_zoom
        frames.nth(1).select_option("weekly")
        expect(frames.nth(0)).to_have_value("daily")
        # This stock fixture has observations but no full reviewed calendar
        # or explicit price basis. Weekly must remain unavailable, not synthetic.
        expect(charts.nth(1).locator("[data-candle]")).to_have_count(0)
        expect(page.locator("#dockCanvas").get_by_text("no eligible completed weeks")).to_be_visible()
        note.fill("Unsaved private chart notes")
        mode.select_option("linked")
        expect(mode).to_be_enabled();expect(status).to_contain_text("layout unchanged")
        follow.check();expect(follow).to_be_enabled()
        frames.nth(0).select_option("weekly")
        expect(frames.nth(1)).to_have_value("weekly")
        expect(charts.nth(0).locator("[data-candle]")).to_have_count(0)
        frames.nth(0).select_option("daily")
        expect(frames.nth(1)).to_have_value("daily")
        # Move within one real observed candle in the rendered SVG, then verify
        # no cursor arrives before the separate cursor control is enabled.
        def move():
            charts.nth(0).locator("[data-candle]").last.evaluate("""c=>{const r=c.getBoundingClientRect();
              c.closest(".gb-chart-plot").dispatchEvent(new PointerEvent("pointermove",
                {clientX:r.x+r.width/2,clientY:c.closest("svg").getBoundingClientRect().y+100}));}""")
        move();expect(linked).to_have_count(0)
        cursor.check();expect(cursor).to_be_enabled()
        move();expect(linked).to_have_count(1)
        charts.nth(0).dispatch_event("pointerleave")
        expect(linked).to_have_count(0)
        follow.uncheck();expect(follow).to_be_enabled()
        expect(frames.nth(0)).to_have_value("daily")
        expect(frames.nth(1)).to_have_value("weekly")
        expect(cursor).to_be_checked()
        expect(candles).to_have_count(zoomed)
        expect(note).to_have_value("Unsaved private chart notes")
        saved=post(alice,"read",{"project_id":a["project_id"]}).json()
        assert saved["chart_preferences"]==dict(wanted,timeframe=False),saved
        assert all(saved[k]==first[k] for k in ("layout","revision","name"))
        assert len(post(alice,"history",{"project_id":a["project_id"]}).json()["items"])==1
        reopen(page,b)
        expect(mode).to_have_value("independent");expect(cursor).not_to_be_checked()
        reopen(page,a)
        expect(mode).to_have_value("linked");expect(cursor).to_be_checked();expect(follow).not_to_be_checked()
        expect(note).to_be_empty()
        second=alice.new_page();second.goto(origin);reopen(second,a)
        expect(second.get_by_role("combobox",name="Chart mode",exact=True)).to_have_value("linked")
        stranger=bob.new_page();stranger.goto(origin);reopen(stranger,other)
        expect(stranger.get_by_role("combobox",name="Chart mode",exact=True)).to_have_value("independent")
        expect(stranger.get_by_label("Sync crosshair",exact=True)).not_to_be_checked()
        # Deliver a successful but superseded project preference receipt after
        # logging out in this same document. It must not populate signed-out DOM.
        pending=[]
        path="**/api/workspace/labs/projects/chart-preferences"
        page.route(path,lambda route:pending.append(route))
        cursor.uncheck()
        expect(status).to_have_text("Saving chart preferences…")
        deadline=time.monotonic()+5
        while not pending and time.monotonic()<deadline:page.wait_for_timeout(20)
        assert len(pending)==1
        receipt=post(alice,"chart-preferences",pending[0].request.post_data_json)
        assert receipt.ok
        page.locator("#logout").click()
        expect(page.locator("#auth")).to_be_visible()
        with page.expect_response(lambda r:r.url.endswith("/projects/chart-preferences")):
            pending[0].fulfill(json=receipt.json())
        expect(page.locator("#dockChartControls")).to_be_hidden()
        expect(status).to_be_empty()
        expect(page.locator("#dockChartMode")).to_have_value("independent")
        page.unroute(path)
        print("WORKSPACE CHART LINK PASS: observed candles, independent controls/zoom, project and owner isolation, stale receipt fence")


def exercise_candle_geometry(browser):
    """Actual local Chromium; no feed, network, order, or simulated raw price."""
    from gb_backend.web.desk_chart_view import CHART_CSS, CHART_JS
    context=browser.new_context(viewport={"width":390,"height":844},device_scale_factor=2,
                                is_mobile=True,has_touch=True,reduced_motion="no-preference")
    try:
        page=context.new_page()
        network=[]
        page.on("request",lambda request:network.append(request.url))
        page.route("**/*",lambda route:route.abort())
        page.set_content('<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1"><style>'
                         +CHART_CSS+'</style><div id="geometry"></div>')
        page.add_script_tag(content=CHART_JS)
        evidence=page.evaluate(r"""async()=>{
          const host=document.querySelector('#geometry'), minute=60000;
          const start=Date.UTC(2026,11,1,3,45), stamp=start+90*minute;
          const ck=(ok,why)=>{if(!ok)throw Error(why)};
          const nextFrame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
          const wait=t=>new Promise(resolve=>setTimeout(resolve,t));
          const closed=Array.from({length:90},(_,i)=>({start_ms:start+i*minute,open:100+i*.5,high:150,low:90,close:110+i*.4}));
          const fixture=(close, opts={})=>({state:'receiving',mode:'market_window_observation',
            instrument:['NSE','CASH',opts.token||'fixture-a'],interval_seconds:60,execution_eligible:false,
            chart:{generation:1,execution_eligible:false,closed,current:{start_ms:opts.time||stamp,
              open:118,high:126,low:116,close}},...opts.extra});
          const chart=new DeskCandleChart(host);chart.enableMinuteTimeframes(60);
          let fullRenders=0;const paintTimes=[];
          const draw=chart.render.bind(chart),paint=chart.paintLiveGeometry.bind(chart);
          chart.render=()=>{fullRenders++;return draw();};
          chart.paintLiveGeometry=(...args)=>{
            const moving=!!chart.liveMotion,start=performance.now(),result=paint(...args);
            if(moving)paintTimes.push(performance.now()-start);
            return result;
          };
          const body=()=>Number(chart.liveGeometry.body.getAttribute('y'));
          const raw=n=>chart.bars.at(-1).c===n&&chart.info.textContent.includes('C '+n+'.00')&&chart.liveGeometry.priceLabel.textContent===n+'.00';
          chart.update(fixture(120));await nextFrame();await nextFrame();await wait(135);
          ck(raw(120),'initial receipt/labels not exact');
          const initialY=body(), oldFull=fullRenders;
          const oldHistorical=chart.plot.querySelector('[data-candle]:not([data-candle="'+stamp+'"])');
          const oldX=oldHistorical.getAttribute('x'),oldY=oldHistorical.getAttribute('y');
          chart.update(fixture(125));
          ck(raw(125),'latest OHLC/axis badge not exact immediately');
          ck(body()===initialY&&chart.liveMotion,'current candle jumped instead of easing');
          const duration=chart.liveMotion.duration,to125=chart.liveGeometry.project(125),to121=chart.liveGeometry.project(121);
          ck(duration>=32&&duration<=120,'motion deadline unbounded');
          let intermediate=null;
          for(let i=0;i<10;i++){
           await nextFrame();const y=body();
           if(y<to121-.2&&y>to125+.25){intermediate=y;break;}
          }
          ck(intermediate!==null,'no intermediate on-screen position');
          ck(fullRenders-oldFull<=1,'whole chart re-rendered for animation frames');
          ck(oldHistorical.getAttribute('x')===oldX&&oldHistorical.getAttribute('y')===oldY,'historical geometry changed');
          chart.update(fixture(121));
          ck(raw(121),'retarget held stale numeric price');
          ck(body()===intermediate,'retarget jumped from previously painted position');
          let previous=intermediate;
          for(let i=0;i<15&&chart.liveMotion;i++){
           await nextFrame();const value=body();
           ck(value>=previous-.02&&value<=to121+.02,'retarget overshot/reversed');
           previous=value;
          }
          ck(Math.abs(body()-to121)<.03&&!chart.liveMotion,'finished away from exact latest position');
          // Cadence adapts but repeated snapshots never enqueue a new target.
          for(let i=0;i<10;i++)chart.update(fixture(121.1+i*.1));
          const burst=chart.liveMotion.duration;
          ck(burst>=32&&burst<duration,'fast observations did not shorten the bounded easing');
          const active=chart.liveMotion;
          chart.update(fixture(122));
          ck(chart.liveMotion===active,'identical snapshot started a new transition');
          chart.zoom(1.2);ck(!chart.liveMotion,'zoom left pending motion');
          chart.update(fixture(124));ck(chart.liveMotion,'second update did not animate');
          chart.pan(10);ck(!chart.liveMotion&&!chart.liveGeometry,'historical pan retained active current overlay');
          chart.update(fixture(125));
          ck(!chart.liveMotion&&chart.info.textContent.includes('C 125.00'),'panning held stale latest text');
          chart.pan(-10000);chart.update(fixture(123));ck(chart.liveMotion,'return to latest lost animation');
          chart.setTimeframe(300);ck(!chart.liveMotion,'timeframe change retained animation');
          chart.setTimeframe(60);chart.update(fixture(124));ck(chart.liveMotion,'reopened interval lost animation');
          chart.update(fixture(124,{time:stamp+minute}));ck(!chart.liveMotion,'new bar animated from another bar');
          chart.update(fixture(121,{token:'fixture-b'}));ck(!chart.liveMotion&&chart.instrument[2]==='fixture-b','instrument inherited motion');
          chart.update(fixture(124,{token:'fixture-b'}));ck(chart.liveMotion,'new source failed to animate');
          Object.defineProperty(document,'hidden',{configurable:true,value:true});
          document.dispatchEvent(new Event('visibilitychange'));
          ck(!chart.liveMotion&&raw(124),'hidden page kept animation/raw labels stale');
          delete document.hidden;
          chart.update(fixture(123,{token:'fixture-b'}));ck(chart.liveMotion,'visible page did not resume');
          chart.update(fixture(122,{token:'fixture-b',extra:{state:'stopped'}}));
          ck(!chart.liveMotion&&!chart.liveGeometry,'stopped source kept motion');
          chart.update(fixture(121,{token:'fixture-b'}));chart.update(fixture(124,{token:'fixture-b'}));ck(chart.liveMotion,'dispose setup');
          await wait(2);chart.dispose();ck(!chart.liveMotion&&!chart.liveMotionFrame&&!host.children.length,'disposal leaked motion/DOM');
          const stored=new DeskCandleChart(host);
          stored.updateStoredMinutes({exchange:'INDEX',timeframe:'intraday',symbol:'fixture',source:'local_fixture',
             live:false,execution_eligible:false,chart_minutes:closed});
          stored.startReplay();stored.moveReplay(2);
          ck(stored.replayAt===2&&!stored.liveMotion&&!stored.liveGeometry,'stored replay animated a candle');
          stored.dispose();
          const sorted=paintTimes.sort((a,b)=>a-b);
          return {observedFrames:sorted.length,firstDurationMs:duration,rapidDurationMs:burst,
                   currentGeometryCpuMsP95:sorted[Math.ceil(sorted.length*.95)-1]};
        }""")
        page.evaluate(r"""()=>{
          const host=document.querySelector('#geometry'),t=Date.UTC(2026,11,1,3,45);
          window.volumeProfileChart=new DeskCandleChart(host,{displayStyles:true});
          volumeProfileChart.updateStoredMinutes({exchange:'INDEX',symbol:'fixture',source:'local_fixture',
            timeframe:'intraday',live:false,execution_eligible:false,chart_minutes:[
              {start_ms:t,open:10,high:12,low:9,close:11,volume:'9007199254740993'},
              {start_ms:t+60000,open:11,high:13,low:8,close:10,volume:'200'},
              {start_ms:t+120000,open:11,high:13,low:8,close:12,volume:null}]});
        }""")
        profile=page.get_by_role("button",name="Candle-close volume profile")
        profile.click()
        bins=page.locator("[data-volume-profile-bin]")
        expect(bins).to_have_count(2)
        assert sum(int(v) for v in bins.evaluate_all("els=>els.map(e=>e.dataset.reportedVolume)"))==9007199254741193
        expect(page.get_by_text("2 of 3 visible candles report volume",exact=False)).to_be_visible()
        expect(page.get_by_text("not traded-price volume",exact=False)).to_be_visible()
        page.get_by_role("button",name="Replay stored history").click()
        expect(page.get_by_text("1 of 1 visible candles report volume",exact=False)).to_be_visible()
        expect(bins).to_have_count(1)
        assert bins.first.get_attribute("data-reported-volume")=="9007199254740993"
        profile.click()
        expect(bins).to_have_count(0)
        page.evaluate("()=>{volumeProfileChart.dispose();delete window.volumeProfileChart;}")
        print("CHART VOLUME PROFILE PASS: exact visible reported totals, missing marker, replay prefix, user toggle on 390px browser")
        page.emulate_media(reduced_motion="reduce")
        gpu_active=page.evaluate(r"""()=>{
          const host=document.querySelector('#geometry'),chart=new DeskCandleChart(host),t=Date.UTC(2026,11,1,3,45);
          const update=close=>chart.update({state:'receiving',mode:'bounded_diagnostic',instrument:['NSE','CASH','fixture'],
            execution_eligible:false,interval_seconds:60,chart:{generation:1,execution_eligible:false,closed:[],
            current:{start_ms:t,open:120,high:130,low:110,close}}});
          update(120);update(125);
          if(chart.liveMotion||chart.liveMotionFrame||chart.bars[0].c!==125||
             Number(chart.liveGeometry.body.getAttribute('y'))!==chart.liveGeometry.project(125))
            throw Error('Reduced-motion chart did not snap to exact geometry');
          chart.toggleGPU();
          const gpu=Boolean(chart.gpu&&!chart.gpu.canvas.hidden);
          if(!chart.liveGeometry.body.isConnected||chart.plot.querySelectorAll('[data-candle="'+t+'"]').length!==1)
            throw Error('GPU/fallback did not retain exactly one current overlay');
          chart.dispose();
          return gpu;
        }""")
        assert not network, network
        print("CHART CURRENT GEOMETRY PASS: exact O/H/L/C, interruption, adaptive cadence, unchanged historical nodes, cleanup; "
              +str(dict(evidence,webglActive=gpu_active)),flush=True)
    finally:
        context.close()


def exercise_indicator_controls(browser,origin):
    """390 px real Desk renderer; intercept the authorized transport with test-only data."""
    context=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},
                                is_mobile=True,has_touch=True)
    try:
        page=context.new_page()
        captured=[];pending=[];errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        catalog=dict(max_bars=1500,max_selections=12,indicators=[
            dict(id="cpr",label="Central pivot range",group="Session levels",pane="price",
                 params={},series=["top","pivot","bottom"],requires=["previous_complete_session"]),
            dict(id="rsi",label="Relative strength index",group="Momentum",pane="rsi",
                 params=dict(period=dict(default=14,type="integer",min=2,max=250)),
                 series=["value"],requires=[]),
        ])
        page.route("**/api/workspace/research/chart/indicators",lambda route:route.fulfill(json=catalog))
        start=1796096700000//60000*60000
        def exact_reply(route):
            body=route.request.post_data_json;captured.append(body)
            if body["generation"]==2:
                pending.append(route);return
            idict=body["instrument"];assert idict["run_id"] in ("fixture-one","fixture-two"),body
            stamp=[start,start+60000,start+120000]
            numbers={"cpr":dict(top=[104,None,106],pivot=[103,None,105],bottom=[102,None,104]),
                     "rsi":dict(value=[48,None,61])}
            r=[dict(id=item["id"],params=item["params"],state="observed",reason=None,
                    series=numbers[item["id"]]) for item in body["studies"]]
            encoded={key:value for key,value in body.items() if key!="studies"}
            if body["generation"]==3:encoded["instrument"]={**idict,"run_id":"foreign"}
            route.fulfill(json=dict(**encoded,state="observed",execution_eligible=False,live_orders_enabled=False,
                                    studies=dict(timestamps_ms=stamp,indicators=r)))
        page.route("**/api/workspace/research/chart",exact_reply)
        page.goto(origin)
        page.evaluate(r"""stamp=>{
          const host=document.createElement('div');host.id='studyChartFixture';document.body.prepend(host);
          const row=(m,o,h,l,c)=>({start_ms:stamp+m*60000,open:o,high:h,low:l,close:c,volume:'5'});
          const chart=new DeskCandleChart(host,{liveRunTimeframes:true});
          window.studyChart=chart;
          window.studyFixture={mode:'strategy_run_observation',state:'receiving',instrument:['NSE','CASH','FIXTURE'],
             execution_mode:'live',execution_eligible:false,live_orders_enabled:false,run_checkpoint:true,run_id:'fixture-one',
             data_account_id:'fixture-data',execution_account_id:'fixture-execution',interval_seconds:60,
             marker_source:'groww_order_trade_observation',
             markers:[{kind:'entry',time_ms:stamp+1000,contract_label:'Verified fill fixture',quantity:2,premium:'24.5',
                       source:'groww_order_trade_observation'}],
             chart:{generation:1,execution_eligible:false,closed:[row(0,100,105,98,102),row(1,101,108,100,104),row(2,103,109,101,105)],
                    current:row(3,104,109,102,107)}};
          chart.update(studyFixture);
        }""",start)
        host=page.locator("#studyChartFixture")
        raw=page.evaluate("JSON.stringify(studyChart.bars)")
        expect(host.locator("[data-actual-marker] title")).to_contain_text("Premium ₹24.5")
        host.locator(".gb-chart-indicators summary").click()
        search=host.get_by_role("searchbox",name="Search indicators")
        choose=host.get_by_role("combobox",name="Choose indicator")
        search.fill("pivot")
        choose.select_option("cpr")
        host.get_by_role("button",name="Add indicator").click()
        expect(host.locator(".gb-chart-plot [data-chart-indicator='cpr']")).to_have_count(6)
        expect(host.locator(".gb-chart-plot polyline[data-chart-indicator='cpr']")).to_have_count(0)
        search.fill("strength")
        choose.select_option("rsi")
        host.get_by_role("button",name="Add indicator").click()
        expect(host.locator(".gb-indicator-panes [data-chart-indicator='rsi']")).to_have_count(2)
        expect(host.locator(".gb-chart-plot [data-chart-indicator='rsi']")).to_have_count(0)
        assert captured[-1]["studies"]==[{"id":"cpr","params":{}},{"id":"rsi","params":{"period":14}}]
        period=host.get_by_role("spinbutton",name="Relative strength index period")
        with page.expect_request(lambda r:r.url.endswith("/research/chart") and
                any(item["id"]=="rsi" and item["params"].get("period")==9 for item in r.post_data_json["studies"])):
            period.fill("9");period.press("Tab")
        expect(host.locator(".gb-indicator-panes [data-chart-indicator='rsi']")).to_have_count(2)
        assert captured[-1]["studies"][-1]["params"]=={"period":9},captured[-1]
        period.fill("999");period.press("Tab")
        expect(period).to_have_value("9")
        old_count=len(captured)
        color=host.get_by_label("Central pivot range pivot color",exact=True)
        color.evaluate("e=>{e.value='#ff9900';e.dispatchEvent(new Event('input',{bubbles:true}));}")
        width=host.get_by_role("spinbutton",name="Central pivot range pivot thickness")
        width.fill("4");width.press("Tab")
        expect(host.locator("[data-indicator-series=pivot][stroke='#ff9900'][stroke-width='4']")).to_have_count(2)
        assert len(captured)==old_count
        assert page.evaluate("JSON.stringify(studyChart.bars)")==raw
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        show=host.get_by_role("checkbox",name="Show Relative strength index")
        show.uncheck()
        expect(host.locator(".gb-indicator-panes")).to_be_hidden()
        show.check()
        expect(host.locator(".gb-indicator-panes [data-chart-indicator='rsi']")).to_have_count(2)
        # A data-account replacement invalidates immediately even when the route
        # request's run, generation, timeframe and observed candles are unchanged.
        with page.expect_request(lambda r:r.url.endswith("/research/chart") and r.post_data_json["generation"]==1):
            assert page.evaluate(r"""()=>{
              const r=structuredClone(studyFixture);r.data_account_id='different-fixture-data';
              studyChart.update(r);return studyChart.svg.querySelectorAll('[data-chart-indicator]').length===0;
            }""")
        expect(host.locator(".gb-indicator-panes [data-chart-indicator='rsi']")).to_have_count(2)
        with page.expect_request(lambda r:r.url.endswith("/research/chart") and r.post_data_json["generation"]==2):
            page.evaluate(r"""()=>{
              const r=structuredClone(studyFixture);r.chart.generation=2;r.run_id='fixture-two';studyChart.update(r);
            }""")
        expect(host.locator("[data-chart-indicator]")).to_have_count(0)
        page.evaluate(r"""()=>{
          const r=structuredClone(studyFixture);r.chart.generation=3;r.run_id='fixture-two';studyChart.update(r);
        }""")
        expect(host.locator(".gb-chart-indicators [role=status]")).to_contain_text("no fallback")
        expect(host.locator("[data-chart-indicator]")).to_have_count(0)
        with page.expect_request(lambda r:r.url.endswith("/research/chart") and r.post_data_json["timeframe_seconds"]==300):
            host.get_by_role("combobox",name="Live run chart timeframe").select_option("300")
        expect(host.locator("[data-chart-indicator]")).to_have_count(0)
        for route in pending:
            try:route.abort()
            except Exception:pass   # already aborted by the real selection fence
        page.evaluate("studyChart.clearData()")
        expect(host.locator("[data-chart-indicator]")).to_have_count(0)
        calendar_requests=[]
        def calendar_reply(route):
            body=route.request.post_data_json;calendar_requests.append(body)
            response={key:value for key,value in body.items() if key!="studies"}
            assert body["exchange"]=="NSE" and body["symbol"]=="FIXTURE" and body["view"]=="lab",body
            assert body["window"]==120 and body["timeframe"] in ("daily","weekly","monthly"),body
            if body["evidence_sha256"]=="d"*64:
                route.fulfill(json=dict(**response,state="stale",live=False,execution_eligible=False,studies=None))
                return
            dates={"daily":[1704067200000,1704153600000],"weekly":[1704067200000,1704672000000],
                   "monthly":[1704067200000,1706745600000]}
            timestamps=dates[body["timeframe"]].copy()
            if body["evidence_sha256"]=="e"*64:timestamps[1]+=86400000  # not a plotted period start
            rows=[dict(id=x["id"],params=x["params"],state="unavailable" if x["id"]=="cpr" else "observed",
                       reason="requires_intraday_session" if x["id"]=="cpr" else None,
                       series={key:[None,None] for key in ("top","pivot","bottom")} if x["id"]=="cpr" else {"value":[42,51]})
                  for x in body["studies"]]
            route.fulfill(json=dict(**response,state="observed",live=False,execution_eligible=False,
                                    studies=dict(timestamps_ms=timestamps,indicators=rows)))
        page.route("**/api/workspace/research/chart/calendar-studies",calendar_reply)
        page.evaluate(r"""()=>{
          const row=(day,start,end)=>({day,period_start:start,period_end:end,coverage_state:'complete_reviewed_sessions',
            open:'100',high:'110',low:'95',close:'107',volume:'42'});
          window.closedCalendar={exchange:'NSE',symbol:'FIXTURE',live:false,execution_eligible:false,instrument:{id:'equity-fixture'},
            chart_receipts:{daily:'a'.repeat(64),weekly:'b'.repeat(64),monthly:'c'.repeat(64)},
            bars:[row('2024-01-01'),row('2024-01-02')],
            chart_weeks:[row('2024-01-05','2024-01-01','2024-01-08'),row('2024-01-12','2024-01-08','2024-01-15')],
            chart_months:[row('2024-01-31','2024-01-01','2024-02-01'),row('2024-02-29','2024-02-01','2024-03-01')]};
          studyChart.updateStored(closedCalendar,'monthly');
        }""")
        expect(host.locator(".gb-chart-indicators [role=status]")).to_contain_text("stored-period indicators")
        expect(host.locator(".gb-indicator-panes [data-chart-indicator='rsi']")).to_have_count(1)
        expect(host.locator("[data-chart-indicator='cpr']")).to_have_count(0)
        assert page.evaluate("studyChart.bars[1].periodFinish")=="2024-03-01"
        assert page.evaluate("""()=>{
          studyChart.updateStored(closedCalendar,'weekly');
          return !studyChart.indicatorResponse&&!studyChart.indicatorPanes.querySelector('[data-chart-indicator]');
        }""")
        expect(host.locator(".gb-indicator-panes [data-chart-indicator='rsi']")).to_have_count(1)
        page.evaluate("studyChart.updateStored(closedCalendar,'daily')")
        expect(host.locator(".gb-chart-indicators [role=status]")).to_contain_text("stored-period indicators")
        assert [(r["timeframe"],r["evidence_sha256"][0]) for r in calendar_requests]==[
            ("monthly","c"),("weekly","b"),("daily","a")]
        page.evaluate("""()=>{closedCalendar.chart_receipts.daily='d'.repeat(64);studyChart.updateStored(closedCalendar,'daily');}""")
        expect(host.locator(".gb-chart-indicators [role=status]")).to_contain_text("revision changed")
        expect(host.locator("[data-chart-indicator]")).to_have_count(0)
        page.evaluate("""()=>{closedCalendar.chart_receipts.daily='e'.repeat(64);studyChart.updateStored(closedCalendar,'daily');}""")
        expect(host.locator(".gb-chart-indicators [role=status]")).to_contain_text("no fallback")
        expect(host.locator("[data-chart-indicator]")).to_have_count(0)
        page.evaluate("""()=>{delete closedCalendar.chart_receipts.daily;studyChart.updateStored(closedCalendar,'daily');}""")
        expect(host.get_by_role("button",name="Refresh values")).to_be_disabled()
        assert len(calendar_requests)==5
        page.evaluate("studyChart.dispose()")
        expect(host.locator(".gb-chart-indicators")).to_have_count(0)
        assert not errors,errors
        print("CHART INDICATORS BROWSER PASS: catalogue, settings, style, panes, stale cancellation and exact raw chart",flush=True)
    finally:
        context.close()


def exercise_browser(pools,directory,root):
    cert=root/"ci-cert.pem";key=root/"ci-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    sock=socket.socket()
    sock.bind(("127.0.0.1",0))
    port=sock.getsockname()[1]
    origin="https://127.0.0.1:"+str(port)
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    assert "/quant-lab" not in {route.path for route in create_app(None,origin,auth=auth).routes}
    app=create_app(None,origin,auth=auth,quant_test_build=True)
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,ssl_certfile=str(cert),ssl_keyfile=str(key),log_level="error",access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True)
    thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started,"TLS fixture failed to start"
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            exercise_candle_geometry(browser)
            exercise_indicator_controls(browser,origin)
            _workspace_chart_modes(browser,origin)
            ctx=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
            page=ctx.new_page()
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(origin)
            expect(page.locator(".desk-brand h1")).to_have_text("Green Bull Private Desk")
            expect(page.locator("#login")).to_be_visible()
            expect(page.locator("#signup")).to_be_hidden()
            registration=page.locator("#deskRegistration summary")
            registration.focus()
            registration.press("Enter")
            expect(page.locator("#signup")).to_be_visible()
            registration.press("Enter")
            expect(page.locator("#signup")).to_be_hidden()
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
            # The login handler awaits the initial authenticated workspace load.
            # Do not replace routing state while that load can still overwrite it.
            expect(page.locator("#login button")).to_be_enabled(timeout=15000)
            expect(page.locator("#connectBrokers")).to_be_enabled(timeout=15000)
            expect(page.locator("#holdings")).to_contain_text("TEST",timeout=15000)
            expect(page.locator("#admin")).to_be_hidden()
            expect(page.locator("#deskAdminOpen")).to_be_hidden()
            settings=page.locator("#deskSettings > summary")
            settings.click()
            expect(page.locator("#deskSettings[open]")).to_have_count(1)
            expect(page.locator("#deskAdminOpen")).to_be_hidden()
            expect(page.locator("#admin")).to_be_hidden()
            settings.click()
            # Real session and PostgreSQL account registry; no provider network in CI.
            records=page.evaluate("async()=> (await api('/api/workspace/brokers')).items")
            account=next(i for i in records if i["provider"]=="upstox" and i["account"]=="FIXTURE123")
            reports_seen=[]
            portfolio_path="**/api/workspace/brokers/portfolio"
            inventory_path="**/api/workspace/brokers"
            def configured_for_modeled_report(route):
                origin_response=route.fetch()
                content=origin_response.json()
                for item in content["items"]:
                    if item["id"]==account["id"]:item["configured"]=True
                route.fulfill(response=origin_response,json=content)
            inject_wrong_account=False
            def broker_report_fixture(route):
                reports_seen.append(route.request.post_data_json)
                assert route.request.post_data_json=={"account_ids":[account["id"]]}
                observed=dict(account_id=account["id"] if not inject_wrong_account else "foreign-account",
                    provider="upstox",state="partial",observed_at="2026-12-10T09:30:00+05:30",
                    execution_eligible=False,live_orders_enabled=False,account_identity_verified=True,
                    reports={"holdings":{"state":"reported","data":[{"symbol":"TESTFILL"}],"count":1},
                             "orders":{"state":"unavailable","data":None,"count":None}})
                route.fulfill(json=dict(source="selected_broker_observations",accounts=[observed],
                    atomic_snapshot=False,complete=False,execution_eligible=False,live_orders_enabled=False))
            page.route(inventory_path,configured_for_modeled_report)
            page.route(portfolio_path,broker_report_fixture)
            page.evaluate("()=>operational()")
            page.get_by_role("link",name="Broker reports",exact=True).click()
            combined=page.get_by_role("region",name="Combined read-only broker reports")
            fetch_reports=combined.get_by_role("button",name="Fetch selected broker reports")
            expect(fetch_reports).to_be_disabled()
            expect(combined.get_by_role("checkbox",name="DIAGFIXTURE",exact=False)).to_be_disabled()
            expect(combined.get_by_text("Reserved",exact=False)).to_have_count(2)
            combined.get_by_role("checkbox",name="FIXTURE123",exact=True).check()
            expect(fetch_reports).to_be_enabled()
            assert not reports_seen,"selection alone contacted a broker"
            fetch_reports.click()
            expect(combined.locator("#combinedBrokerStatus")).to_contain_text("Some reports are incomplete")
            expect(combined).to_contain_text("Orders · Unavailable")
            combined.get_by_text("Holdings · Reported",exact=False).click()
            expect(combined.get_by_label("Holdings observations")).to_contain_text("TESTFILL")
            inject_wrong_account=True
            fetch_reports.click()
            expect(combined.locator("#combinedBrokerStatus")).to_contain_text("Unverified broker report response")
            expect(combined.locator("#combinedBrokerOutput")).to_be_empty()
            page.unroute(portfolio_path,broker_report_fixture)
            page.unroute(inventory_path,configured_for_modeled_report)
            page.evaluate("()=>operational()")
            # Actual owner/recipient UI, independent browser sessions and disposable PG.
            page.get_by_role("link",name="Brokers & security",exact=True).click()
            share=page.locator("#profileSharing")
            share.get_by_role("button",name="Enable sharing permissions").click()
            share.locator("#profileSharePrefix").fill("bob")
            share.get_by_role("button",name="Search recipients").click()
            share.get_by_label("Profile",exact=True).check()
            page.once("dialog",lambda d:d.accept())
            share.get_by_role("button",name="Save permissions",exact=True).click()
            expect(share.locator("#profileShareItems")).to_contain_text("bob · profile · permission only")
            browser_bob=browser.new_context(ignore_https_errors=True)
            try:
                recipient=browser_bob.new_page()
                recipient.goto(origin)
                recipient.locator('#login [name=username]').fill("bob")
                recipient.locator('#login [name=password]').fill("ci-fixture-password-123")
                recipient.locator('#login button').click()
                expect(recipient.locator("#principal")).to_contain_text("bob")
                recipient.get_by_role("link",name="Brokers & security",exact=True).click()
                inbox=recipient.locator("#profileSharing")
                inbox.get_by_role("button",name="Load shared categories",exact=True).click()
                expect(inbox.locator("#profileShareIncomingStatus")).to_have_text("No more shared categories.")
                page.once("dialog",lambda d:d.accept())
                share.get_by_role("button",name="Publish profile",exact=True).click()
                expect(share.locator("#profileShareItems")).to_contain_text("bob · profile · data published")
                inbox.get_by_role("button",name="Load shared categories",exact=True).click()
                inbox.get_by_role("button",name="View profile",exact=True).click()
                expect(inbox.locator("#profileShareReadItems")).to_contain_text("alice · profile · Read only")
                page.once("dialog",lambda d:d.accept())
                share.get_by_role("button",name="Revoke",exact=True).click()
                expect(share.locator("#profileShareItems")).to_contain_text("No active permissions.")
                inbox.get_by_role("button",name="View profile",exact=True).click()
                expect(inbox.locator("#profileShareReadItems")).to_contain_text("Access may have been revoked")
                page.once("dialog",lambda d:d.accept())
                share.get_by_role("button",name="Disable & revoke all permissions").click()
                expect(share.locator("#profileShareStatus")).to_contain_text("Sharing disabled")
            finally:
                browser_bob.close()
            print("PROFILE SHARING HTTPS BROWSER PASS: explicit publication, private default and recipient revocation",flush=True)
            # Real authenticated page: existing functional panels are grouped,
            # navigation targets stay unique, and mobile does not overflow.
            expect(page.locator("#deskQuick")).to_be_visible()
            assert 4<=page.locator("#deskQuickActions button").count()<=5
            page.get_by_role("link",name="Strategy Library",exact=True).click()
            expect(page.locator("#deskQuickContext")).to_have_text("Strategy Library")
            expect(page.locator("#deskQuickActions button")).to_have_count(5)
            page.get_by_role("button",name="Quick: Trading",exact=True).click()
            expect(page.locator("#deskQuickContext")).to_have_text("Trading")
            expect(page.locator("#deskQuickActions button")).to_have_count(5)
            # The static, authorized order controls are ready without a preview,
            # submission, speculative broker call, or selection-changing request.
            observed_order_requests=[]
            def watch_order_request(request):
                if request.method=="POST" and ("/api/workspace/orders/" in request.url or
                                               "/api/workspace/trading/live-start" in request.url):
                    observed_order_requests.append(request.url)
            page.on("request",watch_order_request)
            page.locator("#quickLiveTicket").click()
            popup=page.get_by_role("dialog",name="Order setup")
            expect(popup).to_be_visible()
            expect(popup.locator('#ticketAccount')).to_contain_text('FIXTURE123')
            popup.locator("#ticketSymbol").fill("BROWSER")
            popup.locator("#ticketSide").select_option("buy")
            popup.locator("#ticketQuantity").fill("2")
            popup.locator("#ticketPrice").fill("12.5")
            popup.locator("#ticketStopLoss").fill("12")
            popup.locator("#ticketTarget1").fill("13")
            popup.locator("#ticketTarget2").fill("14")
            popup.locator("#ticketTrail").fill("0.25")
            popup.locator("#ticketBreakEven").fill("12.75")
            assert not observed_order_requests,"incomplete draft contacted an order endpoint"
            with page.expect_request(lambda r:r.url.endswith("/api/workspace/orders/preview")) as preview_request:
                popup.locator("#ticketExchange").select_option("NSE")
            assert preview_request.value.post_data_json["protection"]==dict(stop_loss="12",
                target1="13",target2="14",trail_distance="0.25",break_even_trigger="12.75")
            expect(popup.locator("#ticketResult")).to_contain_text("Reviewed settings (not placed)")
            expect(popup.locator("#ticketResult")).to_contain_text("Target 2 ₹14")
            popup.locator("#ticketPreview").click()
            assert len(observed_order_requests)==1,"fresh identical preview did not reuse its receipt"
            with page.expect_request(lambda r:r.url.endswith("/api/workspace/orders/preview")) as changed_preview:
                popup.locator("#ticketTarget2").fill("15")
            assert changed_preview.value.post_data_json["protection"]["target2"]=="15"
            expect(popup.locator("#ticketResult")).to_contain_text("Target 2 ₹15")
            popup.locator("#ticketKind").select_option("future")
            expect(popup.locator("#ticketResult")).to_contain_text("Cash fallback is blocked")
            expect(popup.locator("#ticketPreview")).to_be_disabled()
            page.keyboard.press("Escape")
            expect(popup).to_be_hidden()
            expect(page.locator("#deskQuickContext")).to_have_text("Trading")
            assert len(observed_order_requests)==2 and all(r.endswith("/orders/preview") for r in observed_order_requests)
            page.remove_listener("request",watch_order_request)
            expect(page.locator('#deskNavigation a[href^="#"]')).to_have_count(11)
            expect(page.locator('#deskNavigation a[href="/strategy-builder"]')).to_have_count(1)
            expect(page.locator("#deskPanels > .desk-panel")).to_have_count(11)
            assert page.evaluate("Array.from(document.querySelectorAll('#deskNavigation a')).filter(a=>a.hash&&a.pathname===location.pathname).every(a=>document.querySelectorAll(a.getAttribute('href')).length===1)")
            assert page.evaluate("document.getElementById('brokerProfile').closest('.desk-panel').id")=="deskBrokers"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            # The earlier real PostgreSQL workspace probe committed Alice's
            # observation-only Live checkpoint, so the inbox must contain it.
            notice=page.locator("#notificationItems article").filter(has_text="Strategy checkpoint: interrupted").first
            expect(notice).to_be_visible(timeout=15000)
            expect(notice).to_contain_text("Live")
            expect(notice).not_to_contain_text("PRIVATE DIAGNOSTIC NAME")
            notice.get_by_role("button",name="Mark read",exact=True).click()
            expect(notice.get_by_role("button",name="Mark unread",exact=True)).to_be_visible()
            page.locator("#notificationRefresh").click()
            expect(page.locator("#notificationRefresh")).to_be_enabled()
            expect(notice.get_by_role("button",name="Mark unread",exact=True)).to_be_visible()
            notice.get_by_role("button",name="Mark unread",exact=True).click()
            expect(notice.get_by_role("button",name="Mark read",exact=True)).to_be_visible()
            pane,alice_defaults=_notification_preferences(page)
            assert alice_defaults["quiet_hours"] is None
            market_pref=pane.get_by_role("checkbox",name="market")
            expect(market_pref).to_be_checked()
            market_pref.uncheck()
            expect(pane.locator("#noticePrefStatus")).to_have_text("Saved market")
            pane.locator("#quietStart").fill("22:15")
            pane.locator("#quietEnd").fill("06:30")
            pane.get_by_role("button",name="Save quiet hours").click()
            expect(pane.locator("#noticePrefStatus")).to_contain_text("critical notices still arrive")
            _,alice_saved=_notification_preferences(page)
            assert alice_saved["quiet_hours"]==dict(start_minute=1335,end_minute=390,tz="Asia/Kolkata")
            expect(market_pref).not_to_be_checked()
            expect(pane.locator("#quietStart")).to_have_value("22:15")
            expect(pane.locator("#quietEnd")).to_have_value("06:30")
            expect(pane.locator("#announceForm")).to_be_hidden()
            # A hidden button is not an authorization boundary.
            assert page.evaluate("""async()=> {
                try {
                    await api('/api/admin/announcements/create',
                              {message:'UNAUTHORIZED BROWSER FIXTURE',severity:'info',expires_hours:1});
                    return false;
                } catch(x) { return x.message==='forbidden'; }
            }""")
            notice.get_by_role("button",name="View related run").click()
            expect(page.locator("#tradingMode")).to_have_value("live")
            expect(page.locator("#tradingRuns")).to_contain_text("PRIVATE DIAGNOSTIC NAME")
            page.locator("#tradingMode").select_option("paper")
            page.get_by_role("link",name="Strategy Library",exact=True).click()
            expect(page.locator("#libraryItems")).to_contain_text("Shared fixture")
            # Two actual browser origins; the local sender has no access to
            # authenticated cookies or the HTTPS save API. A staged draft is
            # not stored until the recipient explicitly reviews and saves.
            import json
            configuration={"general":{"tf":1,"capital":1000},"ind":{},"cases":[]}
            draft=json.dumps({"name":"BROWSER STRATEGY","instrument":"N50","settings":configuration})
            sender=ctx.new_page()
            sender.route("http://127.0.0.1:8001/**",lambda route:route.fulfill(status=200,content_type="text/html",body="<html><title>Local draft fixture</title></html>"))
            sender.goto("http://127.0.0.1:8001/")
            with sender.expect_popup() as popup:
                sender.evaluate("(origin)=>{window.desk=window.open(origin+'/','_blank')}",origin)
            review=popup.value
            expect(review.locator("#principal")).to_contain_text("alice",timeout=15000)
            sender.evaluate("""({origin,draft})=>window.desk.postMessage({type:'gb-library-draft',nonce:'a'.repeat(32),raw:draft},origin)""",{"origin":origin,"draft":draft})
            expect(review.locator("#libraryName")).to_have_value("BROWSER STRATEGY")
            assert json.loads(review.locator("#librarySettings").input_value())==configuration
            expect(review.locator("#libraryItems")).not_to_contain_text("BROWSER STRATEGY")
            # Replayed handoff cannot overwrite an existing reviewed draft.
            sender.evaluate("""({origin,draft})=>window.desk.postMessage({type:'gb-library-draft',nonce:'b'.repeat(32),raw:draft},origin)""",{"origin":origin,"draft":draft.replace("BROWSER STRATEGY","UNWANTED DRAFT")})
            expect(review.locator("#libraryName")).to_have_value("BROWSER STRATEGY")
            review.once("dialog",lambda d:d.accept())
            review.locator("#librarySave button").first.click()
            expect(review.locator("#libraryItems")).to_contain_text("BROWSER STRATEGY")
            review.close();sender.close()
            page.locator("#libraryRefresh").click()
            strategy=page.locator("#libraryItems article").filter(has_text="BROWSER STRATEGY")
            expect(strategy).to_contain_text("Private")
            code=strategy.locator("p").first.inner_text().split(": ")[1]
            assert len(code)==24 and code.isdigit()
            page.once("dialog",lambda d:d.accept())
            strategy.get_by_role("button",name="Make public").click()
            expect(strategy).to_contain_text("Public")
            expect(page.locator("#tradingTemplate")).to_contain_text("BROWSER STRATEGY")
            # Browser-only result fixture; actual owner/RLS and engine tests are
            # in pg_workspace_ci and test_builder_history. Never contact a broker.
            saved=page.evaluate("async()=> (await api('/api/workspace/strategies')).items.find(s=>s.name==='BROWSER STRATEGY')")
            requests_backtest=[]
            coverage_requests=[]
            def historical_fixture(route):
                body=route.request.post_data_json
                requests_backtest.append(body)
                route.fulfill(json=dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                    run_id=body["run_id"],instrument="N50",archive_source="existing_archive",backtest_performed=True,
                    execution_eligible=False,live_orders_enabled=False,dataset=dict(spot_rows=375,option_rows=750,
                                 scope=dict(spot_source="legacy_gb_spot",option_archive="upstox_option")),
                    result=dict(stats=dict(all=dict(n=1,net=40,win=100,dd=0)),meta=dict(days=1,skipped={}),
                        trades=[dict(date="2026-11-26",**{"in":"09:30","out":"10:00"},side="BUY CE",qty=65,net=40,
                                     liquidity=dict(state="unknown"))]),limitations=["Historical only"]))
            def covered_fixture(route):
                body=route.request.post_data_json
                archive=body["archive_source"]
                assert body==dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                                 archive_source=archive)
                assert archive in {"existing_archive","private_upstox"}
                identity=dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                              instrument="N50",archive_source=archive,execution_eligible=False,live_orders_enabled=False)
                coverage_requests.append(archive)
                if len(coverage_requests)==1:
                    assert archive=="existing_archive"
                    route.fulfill(status=429,json={"error":"rate_limited"})
                elif archive=="private_upstox":
                    route.fulfill(json=dict(**identity,state="unavailable",reason="no_complete_exact_option_archive_in_checked_window",
                                            checked_first="2026-10-28",checked_last="2026-11-27"))
                else:
                    route.fulfill(json=dict(**identity,state="verified",through_date="2026-11-27",max_days=2,
                                            spot_source="legacy_gb_spot",coverage_token="b"*64))
            page.route("**/api/workspace/backtest/saved",historical_fixture)
            page.route("**/api/workspace/backtest/coverage",covered_fixture)
            strategy.get_by_text("Backtest saved revision",exact=True).click()
            duration=strategy.get_by_label("Trading days",exact=True)
            submit=strategy.get_by_role("button",name="Run historical backtest")
            retry=strategy.get_by_role("button",name="Check archive availability",exact=True)
            expect(strategy).to_contain_text("Backtest service is busy. Retry the archive check.")
            expect(submit).to_be_disabled()
            expect(retry).to_be_enabled()
            assert coverage_requests==["existing_archive"]
            retry.click()
            expect(duration).to_have_attribute("max","2")
            assert coverage_requests==["existing_archive","existing_archive"]
            expect(strategy).to_contain_text("Available: 2 trading days through 2026-11-27")
            expect(strategy.get_by_label("Stored spot source")).to_have_count(0)
            expect(strategy.get_by_label("First historical date")).to_have_count(0)
            archive_source=strategy.get_by_label("Backtest data source",exact=True)
            expect(archive_source).to_have_value("existing_archive")
            archive_source.select_option("private_upstox")
            expect(strategy).to_contain_text("No complete archived contract evidence")
            expect(strategy).to_contain_text("Checked archive window: 2026-10-28 → 2026-11-27.")
            expect(retry).to_be_enabled()
            expect(submit).to_be_disabled()
            assert not requests_backtest
            archive_source.select_option("existing_archive")
            expect(strategy).to_contain_text("Available: 2 trading days through 2026-11-27")
            expect(duration).to_have_attribute("max","2")
            assert coverage_requests==["existing_archive","existing_archive","private_upstox","existing_archive"]
            duration.fill("3")
            expect(submit).to_be_disabled()
            assert not requests_backtest
            duration.fill("2")
            expect(submit).to_be_enabled()
            submit.click()
            expect(strategy).to_contain_text("Historical simulation · not a live certification")
            expect(strategy).to_contain_text("Trades 1 · Net ₹40")
            expect(strategy).to_contain_text("unknown")
            assert len(requests_backtest)==1
            request=dict(requests_backtest[0])
            run_id=request.pop("run_id")
            assert str(uuid.UUID(run_id))==run_id and uuid.UUID(run_id).version==4
            expect(strategy).to_contain_text("Automatically saved run "+run_id)
            assert request==dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                archive_source="existing_archive",days=2,coverage_token="b"*64)
            expect(strategy).to_contain_text("Legacy GB stored index")
            expect(strategy).to_contain_text("Upstox exact archived options")
            print("SAVED BACKTEST COVERAGE RETRY MOBILE PASS: explicit busy recovery, exact unavailable reason/window, no duplicate check or run",flush=True)
            # Synthetic retained private-source receipts exercise actual Library
            # history reopen and recorded detail. No private archive is read.
            private_history_ids=[str(uuid.uuid4()),str(uuid.uuid4())]
            private_history_reads=[]
            def fixture_saved_history(route):
                assert route.request.post_data_json==dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"])
                route.fulfill(json=dict(items=[dict(run_id=rid,created_at="Fixture",stats=dict(net=40)) for rid in private_history_ids]))
            def fixture_saved_report(route):
                rid=route.request.post_data_json["run_id"]
                assert rid in private_history_ids
                private_history_reads.append(rid)
                source="private_legacy" if rid==private_history_ids[0] else "private_upstox"
                route.fulfill(json=dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                    run_id=rid,instrument="N50",archive_source=source,backtest_performed=True,
                    execution_eligible=False,live_orders_enabled=False,dataset=dict(spot_rows=375,option_rows=750,
                                 scope=dict(spot_source="owner_private_upstox",option_archive="upstox_option")),
                    result=dict(stats=dict(all=dict(n=1,net=40,win=100,dd=0)),meta=dict(days=1,skipped={}),
                        trades=[dict(date="2026-11-26",**{"in":"09:30","out":"10:00"},side="BUY CE",qty=65,net=40,
                                     liquidity=dict(state="unknown"))]),limitations=["Historical only"]))
            page.route("**/api/workspace/backtest/reports",fixture_saved_history)
            page.route("**/api/workspace/backtest/report",fixture_saved_report)
            strategy.get_by_role("button",name="Saved completed backtest reports",exact=True).click()
            for rid,options in zip(private_history_ids,("Personal legacy archived options","Personal Upstox exact archived options")):
                strategy.get_by_role("button",name="Fixture · Net ₹40 · "+rid,exact=True).click()
                provenance="Personal Upstox stored index · "+options
                expect(strategy.get_by_text("Stored sources: "+provenance,exact=True)).to_be_visible()
                strategy.get_by_text("Trade 1 · recorded details",exact=True).click()
                expect(strategy.get_by_text("Retained report source: "+provenance+".",exact=False)).to_be_visible()
            assert private_history_reads==private_history_ids and len(requests_backtest)==1
            page.unroute("**/api/workspace/backtest/reports",fixture_saved_history)
            page.unroute("**/api/workspace/backtest/report",fixture_saved_report)
            print("SAVED BACKTEST RETAINED SOURCE PROVENANCE MOBILE PASS: private legacy/Upstox history and recorded details, no rerun",flush=True)
            page.unroute("**/api/workspace/backtest/saved")
            page.unroute("**/api/workspace/backtest/coverage")
            strategy.get_by_role("button",name="Select for Paper / Live").click()
            assert page.evaluate("location.hash")=="#deskPaper"
            expect(page.locator("#tradingTemplate option:checked")).to_contain_text("BROWSER STRATEGY")
            expect(page.locator("#tradingMode")).to_have_value("paper")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("link",name="Data routing",exact=True).click()
            assert page.evaluate("location.hash")=="#deskRouting"
            page.set_viewport_size({"width":1366,"height":768})
            assert page.evaluate("getComputedStyle(document.getElementById('deskPanels')).gridTemplateColumns.split(' ').length")==2
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width":390,"height":844})
            # Synthetic UI-only routing fixture: exercise rendering and the exact
            # selected account/revision body without contacting a real broker.
            page.evaluate("""()=>renderPaperFeed([{id:'fixture-upstox',provider:'upstox',account:'UPSTOX',configured:true}],{data_mode:'own',data_account_id:'fixture-upstox',execution_account_id:'fixture-upstox',revision:9})""")
            expect(page.locator("#paperFeedForm")).to_be_hidden()
            expect(page.locator("#paperFeedSource")).to_contain_text("Feed check unsupported")
            page.evaluate("""()=>renderPaperFeed([{id:'fixture-groww',provider:'groww',account:'GROWW',configured:true},{id:'fixture-kotak',provider:'kotak',account:'KOTAK',configured:true}],{data_mode:'own',data_account_id:'fixture-groww',backup_account_id:null,execution_account_id:'fixture-kotak',revision:10})""")
            expect(page.locator("#paperFeedForm")).to_be_visible()
            requests=[]
            def paper_fixture(route):
                requests.append(route.request.post_data_json)
                body=route.request.post_data_json
                selected=body.get("route_override",{"data_account_id":"fixture-groww","backup_account_id":None,"execution_account_id":"fixture-kotak"})
                route.fulfill(json={"data_account_id":"fixture-groww","routing_revision":10,
                    "route_binding":{**selected,"source_role":body.get("source_role","primary")},
                    "spot_ready":True,"option_ready":False,"expiry":"2026-12-10","options":[],
                    "paper_ready":False,"execution_eligible":False,"live_orders_enabled":False})
            page.route("**/api/workspace/paper/feed-probe",paper_fixture)
            page.locator("#paperFeedSymbol").fill("NIFTY")
            page.locator("#paperFeedToken").fill("26000")
            page.locator("#paperFeedForm button").click()
            expect(page.locator("#paperFeedResult")).to_contain_text("Spot sample: Available")
            expect(page.locator("#paperFeedResult")).to_contain_text("Option sample: Missing or incomplete")
            expect(page.locator("#paperFeedResult")).to_contain_text("strategy not started")
            assert requests==[{"id":"fixture-groww","routing_revision":10,"exchange":"NSE",
                              "spot_symbol":"NIFTY","spot_token":"26000","min_dte":0}]
            page.locator("#paperFeedToken").fill("26001")
            expect(page.locator("#paperFeedResult")).to_be_empty()
            page.locator("#paperRouteMode").select_option("override")
            page.locator("#paperRoutePrimary").select_option("fixture-kotak")
            page.locator("#paperRouteBackup").select_option("fixture-groww")
            page.locator("#paperRouteRole").select_option("backup")
            expect(page.locator("#paperFeedSource")).to_contain_text("Execution: kotak")
            page.locator("#paperFeedForm button").click()
            expect(page.locator("#paperFeedResult")).to_contain_text("Checked backup data")
            assert requests[-1]["source_role"]=="backup" and requests[-1]["id"]=="fixture-groww"
            assert requests[-1]["route_override"]=={"data_account_id":"fixture-kotak","backup_account_id":"fixture-groww","execution_account_id":"fixture-kotak"}
            page.unroute("**/api/workspace/paper/feed-probe")
            page.evaluate("clearPaperFeed()")
            expect(page.locator("#paperFeedForm")).to_be_hidden()
            page.locator('#holding [name=symbol]').fill("BROWSER")
            page.locator('#holding [name=quantity]').fill("5")
            page.locator('#holding [name=average_price]').fill("12.5")
            page.locator("#holdingSave").click()
            expect(page.locator("#holdings")).to_contain_text("BROWSER",timeout=15000)
            row=page.locator("#holdings article").filter(has_text="BROWSER")
            row.get_by_role("button",name="Edit").click()
            expect(page.locator("#holdingSave")).to_have_text("Update holding")
            page.locator("#holdingCancel").click()
            expect(page.locator("#holdingSave")).to_have_text("Save holding")
            expect(page.locator('#holding [name=id]')).to_have_value("")
            expect(page.locator('#holding [name=revision]')).to_have_value("")
            row.get_by_role("button",name="Edit").click()
            # Wait for initial authenticated load (including broker connection attempts)
            # before measuring requests caused by portfolio writes.
            expect(page.locator("#connectBrokers")).to_be_enabled()
            # Real save/refresh must not request unrelated broker/chart/routing APIs.
            portfolio_requests=[]
            def track_portfolio(request):
                if "/api/workspace/" in request.url:
                    portfolio_requests.append(request.url.split("/api/workspace/")[1])
            page.on("request",track_portfolio)
            page.locator('#holding [name=quantity]').fill("6")
            page.locator("#holdingSave").click()
            expect(row).to_contain_text("6.000000",timeout=15000)
            expect(page.locator('#holding [name=id]')).to_have_value("")
            expect(page.locator('#holding [name=revision]')).to_have_value("")
            expect(page.locator("#portfolioStatus")).to_contain_text("Not broker verified")
            page.locator('#watch [name=symbol]').fill("BROWSER")
            page.locator('#watch button').click()
            expect(page.locator("#watchlist")).to_contain_text("BROWSER")
            expect(page.locator("#portfolioStatus")).to_contain_text("Not broker verified")
            page.remove_listener("request",track_portfolio)
            assert set(portfolio_requests)<={"holdings/save","holdings","watchlist","watchlist/add"},portfolio_requests
            assert "holdings/save" in portfolio_requests and "watchlist/add" in portfolio_requests
            def portfolio_error(route):
                route.fulfill(status=503,json={"error":"fixture_unavailable"})
            page.route("**/api/workspace/holdings",portfolio_error)
            page.locator("#portfolioRefresh").click()
            expect(page.locator("#portfolioStatus")).to_contain_text("Portfolio unavailable")
            expect(page.locator("#holdings")).to_be_empty()
            expect(page.locator("#portfolioValuation")).to_be_empty()
            expect(page.locator("#holdingCancel")).to_be_hidden()
            page.unroute("**/api/workspace/holdings",portfolio_error)
            page.locator("#portfolioRefresh").click()
            expect(page.locator("#holdings")).to_contain_text("BROWSER")
            # Exercise actual owner-scoped removal for both record types.
            page.locator('#holding [name=symbol]').fill("DELETEFIX")
            page.locator('#holding [name=quantity]').fill("1")
            page.locator('#holding [name=average_price]').fill("10")
            page.locator("#holdingSave").click()
            expect(page.locator("#holdings")).to_contain_text("DELETEFIX")
            page.locator('#watch [name=symbol]').fill("DELETEFIX")
            page.locator('#watch button').click()
            expect(page.locator("#watchlist")).to_contain_text("DELETEFIX")
            page.once("dialog",lambda d:d.accept())
            page.locator("#holdings article").filter(has_text="DELETEFIX").get_by_role("button",name="Remove").click()
            expect(page.locator("#holdings")).not_to_contain_text("DELETEFIX")
            page.once("dialog",lambda d:d.accept())
            page.locator("#watchlist article").filter(has_text="DELETEFIX").get_by_role("button",name="Remove").click()
            expect(page.locator("#watchlist")).not_to_contain_text("DELETEFIX")
            expect(page.locator("#portfolioStatus")).to_contain_text("Not broker verified")
            expect(page.locator("#portfolioValuationNote")).to_contain_text("Not broker verified or live P&L")
            expect(page.locator("#portfolioValuation")).to_contain_text("Unavailable")
            # Real authenticated preview endpoint, no real instrument/order or broker call.
            # Real read-only authenticated intent warmup, one-shot reuse, refresh bypass.
            warm_link=page.locator("#watchlist").get_by_role("button",name="NSE BROWSER",exact=True)
            warm_requests=[]
            def track_warm(request):
                if request.url.endswith("/api/workspace/instrument/research"):
                    warm_requests.append(request.post_data_json)
            page.on("request",track_warm)
            with page.expect_response(lambda response:response.url.endswith("/api/workspace/instrument/research") and response.ok):
                warm_link.dispatch_event("focus")
            assert warm_requests==[{"symbol":"BROWSER","exchange":"NSE"}],warm_requests
            warm_link.click()
            expect(page.locator("#instrumentHome")).to_be_visible()
            expect(page.locator("#researchStatus")).to_contain_text("stored daily observations")
            assert len(warm_requests)==1,warm_requests
            with page.expect_response(lambda response:response.url.endswith("/api/workspace/instrument/research") and response.ok):
                page.locator("#researchRefresh").click()
            expect(page.locator("#researchStatus")).to_contain_text("stored daily observations")
            assert len(warm_requests)==2,warm_requests
            page.remove_listener("request",track_warm)
            expect(page.locator("#instrumentTitle")).to_have_text("BROWSER")
            page.locator("#researchDNA").click()
            expect(page.locator("#researchDNAResult")).to_contain_text("Historical Instrument DNA")
            page.locator("#researchPeer").fill("FIXTUREB")
            page.locator("#researchCompareForm button").click()
            expect(page.locator("#researchPeerResult")).to_contain_text("matched pairs")
            for width in (390,1366):
                page.set_viewport_size({"width":width,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                for selector in ("#instrumentBuy","#instrumentSell"):
                    target=page.locator(selector)
                    target.scroll_into_view_if_needed()
                    assert target.evaluate("(b)=>{const r=b.getBoundingClientRect();return b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));}"),(width,selector)
            page.set_viewport_size({"width":390,"height":844})
            expect(page.locator("#instrumentHolding")).to_contain_text("6.000000")
            expect(page.locator("#instrumentHome")).to_contain_text("mapping not verified")
            page.locator("#instrumentBuy").click()
            expect(page.locator("#ticketTitle")).to_have_text("Buy · BROWSER")
            page.locator("#ticketAccount").select_option(label="upstox · FIXTURE123")
            page.locator("#ticketQuantity").fill("4")
            page.locator("#ticketPrice").fill("12.5")
            page.locator("#ticketPreview").click()
            expect(page.locator("#ticketResult")).to_contain_text("Illustrative gross value ₹50")
            expect(page.locator("#ticketResult")).to_contain_text("live_routing_disabled")
            expect(page.locator("#ticketResult")).to_contain_text("Not sent to broker")
            page.locator("#ticketPrice").fill("13")
            expect(page.locator("#ticketResult")).to_be_empty()
            page.locator("#ticketBack").click()
            expect(page.locator("#deskQuickContext")).to_have_text("Instrument")
            page.get_by_role("button",name="Quick: Advanced Chart",exact=True).click()
            expect(page.locator("#instrumentAdvanced")).to_be_visible()
            expect(page.locator("#deskQuickContext")).to_have_text("Advanced Chart")
            expect(page.locator("#deskQuickActions button")).to_have_count(5)
            page.get_by_role("button",name="Quick: GB AI",exact=True).click()
            expect(page.locator("#gbContext")).to_contain_text("BROWSER")
            expect(page.locator("#deskQuickContext")).to_have_text("GB AI")
            page.get_by_role("button",name="Quick: Advanced Chart",exact=True).click()
            expect(page.locator("#gbPanel")).to_be_hidden()
            expect(page.locator("#instrumentAdvanced")).to_be_visible()
            expect(page.locator("#advancedChartMount #chartDiagnostic")).to_have_count(1)
            page.locator("#advancedSell").click()
            expect(page.locator("#ticketTitle")).to_have_text("Sell · BROWSER")
            expect(page.locator("#ticketQuantity")).to_have_value("")
            page.locator("#ticketAccount").select_option(label="upstox · FIXTURE123")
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
            # The advanced chart uses the preloaded exact catalog data and
            # persisted layout; no second historical query on opening.
            expect(page.locator("#storedDrawingStatus")).to_contain_text("Saved drawings loaded")
            page.evaluate("""()=>{window.storedFetchCount=0;window.storedOriginalFetch=window.fetch;
              window.fetch=(...args)=>{if(String(args[0]).includes('/instrument/research'))window.storedFetchCount++;return window.storedOriginalFetch(...args);};}""")
            page.locator("#instrumentExpand").click()
            expect(page.locator("#storedAdvancedPanel")).to_be_visible()
            expect(page.locator("#storedChart [data-candle]")).to_have_count(2)
            assert page.evaluate("window.storedFetchCount")==0
            advance_research=page.locator("#deskAdvancedResearchCard")
            advance_research.get_by_role("button",name="Open chart research",exact=True).click()
            expect(advance_research).to_contain_text("Selected NSE:FIXTUREA")
            advance_research.get_by_label("Chart research view",exact=True).select_option("price_equation")
            with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/equation')) as derived:
                advance_research.get_by_role("button",name="Calculate market equation",exact=True).click()
            assert derived.value.ok and derived.value.json()["rows"][-1]["value"]=="105.00000000"
            expect(advance_research.get_by_role("img",name="Exact-date derived price series",exact=True)).to_be_visible()
            expect(page.locator("#storedChart [data-candle]")).to_have_count(2)
            advance_research.get_by_role("button",name="Close chart research",exact=True).click()
            expect(advance_research.locator('[data-chart-research-host]')).to_be_empty()
            print("ADVANCED DESK CHART RESEARCH PASS: canonical signed close equation beside unchanged observed candles")
            page.evaluate("window.fetch=window.storedOriginalFetch")
            page.locator("#storedClear").click()
            page.locator("#storedHorizontal").click()
            page.locator("#storedChart .gb-chart-plot").click(position={"x":100,"y":100})
            assert page.evaluate("storedRenderer.drawings.length")==1
            expect(page.locator("#storedChart .gb-chart-measurements")).to_contain_text("Horizontal price:")
            anchor=page.evaluate("storedRenderer.drawings[0].anchors[0]")
            page.locator("#storedTrend").click()
            page.locator("#storedChart .gb-chart-plot").click(position={"x":100,"y":150})
            page.locator("#storedChart .gb-chart-plot").click(position={"x":160,"y":100})
            expect(page.locator("#storedChart .gb-chart-measurements")).to_contain_text("slope price/day")
            assert page.evaluate("storedRenderer.drawings.length")==2
            page.locator("#storedSave").click()
            expect(page.locator("#storedDrawingStatus")).to_contain_text("Drawings saved")
            page.locator("#storedGPU").click()
            assert page.evaluate("storedRenderer.gpuWanted ? !!storedRenderer.gpu : storedRenderer.svg.querySelectorAll('[data-candle]').length===2")
            if page.evaluate("storedRenderer.gpuWanted"):page.locator("#storedGPU").click()
            page.locator("#advancedBack").click()
            page.locator("#researchRefresh").click()
            expect(page.locator("#storedDrawingStatus")).to_contain_text("Saved drawings loaded")
            page.locator("#instrumentExpand").click()
            assert page.evaluate("storedRenderer.drawings[0].anchors[0]")==anchor
            expect(page.locator("#storedChart .gb-chart-measurements")).to_contain_text("slope price/day")
            page.locator("#advancedBack").click()
            expect(page.locator("#researchAIStatus")).to_contain_text("AI not connected")
            expect(page.locator("#researchAI")).to_contain_text("GB AI")
            page.locator("#gbResearchOpen").click()
            expect(page.locator("#gbPanel")).to_be_visible()
            expect(page.locator("#gbContext")).to_contain_text("NSE FIXTUREA")
            from base64 import b64decode
            png=page.evaluate("""() => {
                const c=document.createElement('canvas'); c.width=380;c.height=225;
                const ctx=c.getContext('2d');
                ctx.fillStyle='#101820';ctx.fillRect(0,0,c.width,c.height);
                const ys=[118,112,94,82,97,101,112,104,79,65,75,90,97,82,71,48,62,77,85,66];
                for(let i=0;i<ys.length;i++){
                    const x=24+16*i,y=ys[i];ctx.fillStyle=i%3?'#089981':'#f23645';
                    ctx.fillRect(x,y,1,26);ctx.fillRect(x-3,y+5,7,14);
                }
                return c.toDataURL('image/png').split(',')[1];
            }""")
            page.locator("#gbVision summary").click()
            page.locator("#gbVisionFile").set_input_files({"name":"raw-candle-fixture.png","mimeType":"image/png","buffer":b64decode(png)})
            page.locator("#gbVisionScan").click()
            expect(page.locator("#gbVisionResult")).to_contain_text("Recent visible swings rise")
            expect(page.locator("#gbVisionResult")).to_contain_text("stored market-data match are unverified")
            expect(page.locator("#gbVisionResult canvas")).to_have_count(1)
            page.locator("#gbClose").click()
            expect(page.locator("#gbVisionResult")).to_be_empty()
            page.locator("#gbResearchOpen").click()
            expect(page.locator("#gbVisionFile")).to_have_value("")
            page.locator("#gbBlind summary").click()
            expect(page.locator("#gbBlindReveal")).to_be_disabled()
            page.locator("#gbBlindCutoff").fill("2026-01-06")
            with page.expect_request(lambda r:r.url.endswith("/api/workspace/gb-ai/blind-lock")) as locked:
                page.locator("#gbBlindLock").click()
            assert locked.value.post_data_json["through_day"]=="2026-01-06"
            expect(page.locator("#gbBlindBaseline")).to_contain_text("Later data not fetched")
            expect(page.locator("#gbBlindResult")).to_be_empty()
            expect(page.locator("#gbBlindOwner")).to_be_hidden()
            assert page.evaluate("""async()=>{const r=await fetch('/api/admin/gb-ai/blind-research',
               {method:'POST',headers:{'Content-Type':'application/json'},body:'{"before":null}'});
               return r.status===403;}""")
            page.locator("#gbBlindThrough").fill("2026-01-07")
            page.locator("#gbBlindReveal").click()
            expect(page.locator("#gbBlindResult")).to_contain_text("No new observation after the cutoff")
            page.locator("#gbCommand").fill("Hey GB risk")
            page.locator("#gbSubmit").click()
            expect(page.locator("#gbResult")).to_contain_text("Historical observations only")
            expect(page.locator("#gbResult")).to_contain_text("2026-01-06")
            expect(page.locator("#gbResult")).to_contain_text("Sample max drawdown")
            page.locator("#gbHistory summary").click()
            page.locator("#gbHistoryLoad").click()
            expect(page.locator("#gbHistoryStatus")).to_have_text("No saved answers.")
            page.locator("#gbRemember").check()
            page.locator("#gbSubmit").click()
            expect(page.locator("#gbResult")).to_contain_text("Saved to your private history.")
            expect(page.locator("#gbRemember")).not_to_be_checked()
            page.locator("#gbHistoryLoad").click()
            expect(page.locator("#gbHistoryList")).to_contain_text("Hey GB risk")
            assert page.evaluate("async()=>{const h=await api('/api/workspace/gb-ai/history',{before:null});"
                                 "return h.items.length===1 && !!h.items[0].context_id && h.items[0].source==='deterministic';}")
            with browser.new_context(ignore_https_errors=True) as other:
                foreign=other.request.post(origin+"/api/auth/login",headers={"Origin":origin},
                    data={"username":"bob","password":"ci-fixture-password-123"})
                assert foreign.ok
                result=other.request.post(origin+"/api/workspace/gb-ai/history",headers={"Origin":origin},
                    data={"before":None})
                assert result.ok and result.json()["items"]==[]
                assert other.request.post(origin+"/api/workspace/gb-ai/forget",headers={"Origin":origin},
                    data={}).json()["deleted"]==0
            page.locator("#gbHistoryLoad").click()
            expect(page.locator("#gbHistoryList")).to_contain_text("Hey GB risk")
            page.locator("#gbHistoryForget").click()
            expect(page.locator("#gbHistoryList")).to_contain_text("Hey GB risk")
            page.locator("#gbHistoryForget").click()
            expect(page.locator("#gbHistoryStatus")).to_have_text("Saved answers removed.")
            page.locator("#gbHistoryLoad").click()
            expect(page.locator("#gbHistoryStatus")).to_have_text("No saved answers.")
            page.locator("#gbClose").click()
            expect(page.locator("#gbPanel")).to_be_hidden()
            page.locator("#gbBacktestOpen").click()
            expect(page.locator("#gbValidation")).to_be_visible()
            expect(page.locator("#gbValidationResult")).to_contain_text("Insufficient history")
            expect(page.locator("#gbResult")).to_contain_text("Quant X-Ray")
            expect(page.locator("#gbResult")).to_contain_text("Downside deviation")
            expect(page.locator("#gbResult")).to_contain_text("Unavailable")
            page.locator("#gbWalkforward").click()
            expect(page.locator("#gbValidationResult")).to_contain_text("Chronological walk-forward")
            expect(page.locator("#gbValidationResult")).to_contain_text("at least 146 observations required")
            expect(page.locator("#gbValidationResult")).to_contain_text("Monte Carlo")
            expect(page.locator("#gbValidationResult")).to_contain_text("Unavailable until walk-forward history is sufficient")
            page.locator("#gbRegime").click()
            expect(page.locator("#gbResult")).to_contain_text("Instrument Regime")
            expect(page.locator("#gbResult")).to_contain_text("Historical Data Quality Audit")
            expect(page.locator("#gbResult")).to_contain_text("minimum 120 observations")
            expect(page.locator("#gbResult")).to_contain_text("Review flags present")
            page.locator("#gbStructure").click()
            expect(page.locator("#gbResult")).to_contain_text("Liquidity & Mean Reversion")
            expect(page.locator("#gbResult")).to_contain_text("Fitted half-life")
            expect(page.locator("#gbResult")).to_contain_text("Unavailable")
            page.locator("#gbLevels").click()
            expect(page.locator("#gbResult")).to_contain_text("Confirmed historical swing levels")
            expect(page.locator("#gbResult")).to_contain_text("No confirmed swing levels")
            page.locator("#gbGaps").click()
            expect(page.locator("#gbResult")).to_contain_text("Historical opening gap fills")
            expect(page.locator("#gbResult")).to_contain_text("insufficient evidence for a fill rate")
            page.locator("#gbLoadJournal").click()
            expect(page.locator("#gbJournalResult")).to_contain_text("FIXTUREB")
            page.locator("#gbThroughDay").fill("2000-01-01")
            page.locator("#gbResearch").click()
            expect(page.locator("#gbResult")).to_contain_text("Stored observations through 2000-01-01")
            expect(page.locator("#gbSaveAnalysis")).to_be_disabled()
            page.locator("#gbThroughDay").fill("")
            expect(page.locator("#gbScorecardResult")).to_contain_text("Pending outcomes")
            expect(page.locator("#gbScorecardResult")).to_contain_text("Active profitability %")
            expect(page.locator("#gbScorecardResult")).to_contain_text("Unavailable")
            page.locator("#gbAutoScore").check()
            expect(page.locator("#gbScorecardResult")).to_contain_text("Pending outcomes")
            assert page.evaluate("gbScoreTimer !== null")
            page.locator("#gbAutoScore").uncheck()
            assert page.evaluate("gbScoreTimer === null")
            page.locator("#gbJournalResult").get_by_role("button",name="Evaluate outcome").click()
            expect(page.locator("#gbJournalResult")).to_contain_text("awaiting observations")
            page.locator("#gbAutoScore").check()
            expect(page.locator("#gbScorecardResult")).to_contain_text("Pending outcomes")
            page.locator("#gbClose").click()
            assert page.evaluate("gbScoreTimer === null")
            expect(page.locator("#gbAutoScore")).not_to_be_checked()
            expect(page.locator("#gbValidation")).to_be_hidden()
            expect(page.locator("#gbValidationResult")).to_be_empty()
            expect(page.locator("#gbScorecardResult")).to_be_empty()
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
            page.get_by_role("link",name="Research Workspace",exact=True).click()
            # Restore the earlier PG probe layout, if present; retain its revision.
            page.locator("#dockLoad").click()
            expect(page.locator("#dockLoad")).to_be_enabled()
            dock_tabs=page.locator("#dockTabs button")
            # A restored probe may contain multiple labs. Close each locally,
            # without saving over the existing database revision.
            for remaining in range(dock_tabs.count(),0,-1):
                page.once("dialog",lambda dialog:dialog.accept())
                page.get_by_role("button",name="Close Lab",exact=True).click()
                expect(dock_tabs).to_have_count(remaining-1)
            # Modular Workspace starts blank; each tab owns its own selection.
            page.locator("#dockKind").select_option("portfolio")
            page.locator("#dockNew").click()
            expect(page.locator("#dockCanvas .dock-panel")).to_have_count(0)
            expect(page.locator("#dockSelection")).to_contain_text("Add to Portfolio")
            page.get_by_label("Catalog symbol prefix",exact=True).fill("FIXTUREB")
            page.get_by_role("button",name="Find instruments",exact=True).click()
            page.get_by_role("button",name="Add FIXTUREB",exact=True).click()
            page.keyboard.press("Alt+k")
            expect(page.locator("#dockCommandPalette")).to_be_visible()
            page.locator("#dockCommandSearch").fill("Portfolio Allocation")
            page.locator("#dockCommandSearch").press("ArrowDown")
            expect(page.locator("#dockCommandResults").get_by_role("button",name="Add Portfolio Allocation",exact=True)).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.locator("#dockCommandPalette")).to_be_hidden()
            expect(page.locator("#dockCanvas .dock-panel")).to_have_count(1)
            print("WORKSPACE COMMAND PALETTE PASS: actual 390px Quant and Desk with touch/click and keyboard focus",flush=True)
            page.get_by_label("Add tool at slot",exact=True).select_option("0")
            page.locator("#dockTools").get_by_role("button",name="Portfolio Performance",exact=True).click()
            expect(page.locator("#dockCanvas .dock-panel").first).to_contain_text("Portfolio Performance")
            page.get_by_label("Add tool at slot",exact=True).select_option("end")
            page.locator("#dockTools").get_by_role("button",name="Research Notepad",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("100.0000")
            expect(page.locator("#dockCanvas")).to_contain_text("Common observation dates: 120")
            page.get_by_label("Benchmark symbol prefix",exact=True).fill("FIXTUREB")
            page.get_by_role("button",name="Find benchmark",exact=True).click()
            page.get_by_role("button",name="Use benchmark FIXTUREB",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Benchmark comparison · NSE:FIXTUREB")
            expect(page.locator("#dockCanvas")).to_contain_text("Tracking error per interval (%)")
            page.get_by_role("button",name="Enable quantity research",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Complete all selected research quantities")
            page.get_by_label("NSE:FIXTUREB research quantity",exact=True).fill("2")
            page.get_by_label("NSE:FIXTUREB entry price (INR)",exact=True).fill("100")
            page.get_by_label("NSE:FIXTUREB assumed sector",exact=True).fill("Finance")
            page.get_by_role("button",name="Apply position NSE:FIXTUREB",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Fixed-quantity allocation")
            expect(page.locator("#dockCanvas")).to_contain_text("730.0000")
            page.get_by_label("Research cash (INR)",exact=True).fill("100")
            page.get_by_label("Research cash (INR)",exact=True).press("Tab")
            expect(page.locator("#dockCanvas")).to_contain_text("830.0000")
            page.get_by_label("Position scenario name",exact=True).fill("Stress fixture")
            page.get_by_label("NSE:FIXTUREB price shock (%)",exact=True).fill("-10")
            page.get_by_label("Position scenario cost (INR)",exact=True).fill("5")
            page.get_by_role("button",name="Save position scenario",exact=True).click()
            expect(page.locator("#dockSelection")).to_contain_text("Stress fixture")
            page.get_by_label("Research note",exact=True).fill("browser private research")
            page.get_by_label("Notebook title",exact=True).fill("Research journal")
            # Actual owner-scoped citation sources. Retain a synthetic completed report through the
            # canonical persistence service; this is a citation test, not a simulated-order claim.
            from gb_backend.strategy.pg_backtest_reports import retain as retain_citation_run
            from gb_backend.strategy.pg_strategy_library import export_owned as citation_strategy
            citation_owner=uuid.UUID(page.request.get(origin+"/api/auth/me").json()["uid"])
            citation_run=uuid.uuid4()
            with auth.workspaces.workspace(citation_owner) as connection:
                source_strategy=citation_strategy(connection,citation_owner,saved["strategy_id"])
                retain_citation_run(connection,citation_owner,citation_run,"f"*64,source_strategy,
                    dict(backtest_performed=True,execution_eligible=False,live_orders_enabled=False,strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],result=dict(stats=dict(all=dict(trades=1))),test_scope="citation_only_fixture"),{})
            citation_scan=page.evaluate("""async()=>api('/api/workspace/scans/save',{name:'Browser citation scan',criteria:{exchange:'NSE',as_of:null,filters:{group:'all',children:[{left:{field:'close',offset:0},op:'gt',right:{number:'100'}}]}}})""")
            citation_report=page.evaluate("""async()=>{const x=(await api('/api/workspace/research/library')).items.find(x=>x.timeframe==='daily');return api('/api/workspace/research/read',{report_id:x.report_id});}""")
            page.get_by_role("button",name="Load citation research snapshots",exact=True).click()
            page.get_by_label("Citation saved research snapshot",exact=True).select_option(citation_report["report_id"])
            page.get_by_role("button",name="Link exact research citation",exact=True).click()
            expect(page.get_by_text("Saved research snapshot · "+citation_report["report_id"],exact=False)).to_be_visible()
            page.get_by_label("Citation first observed day",exact=True).fill(citation_report["report"]["bars"][0]["day"])
            page.get_by_label("Citation last observed day",exact=True).fill(citation_report["report"]["bars"][-1]["day"])
            page.get_by_role("button",name="Link exact research citation",exact=True).click()
            expect(page.get_by_text("Stored daily range ",exact=False)).to_be_visible()
            page.get_by_role("button",name="Load citation strategies",exact=True).click()
            page.get_by_label("Citation saved strategy revision",exact=True).select_option(saved["strategy_id"]+"|"+saved["snapshot_hash"])
            page.get_by_role("button",name="Link strategy citation",exact=True).click()
            expect(page.get_by_text("Strategy revision "+saved["strategy_id"],exact=False)).to_be_visible()
            page.get_by_role("button",name="Inspect citation 3",exact=True).click()
            expect(page.get_by_text("Read-only saved identity",exact=False)).to_contain_text("0 case(s) · execution not evaluated")
            page.get_by_role("button",name="Load citation completed runs",exact=True).click()
            page.get_by_label("Citation completed run",exact=True).select_option(str(citation_run))
            page.get_by_role("button",name="Link completed run citation",exact=True).click()
            expect(page.get_by_text("Completed historical run "+str(citation_run),exact=False)).to_be_visible()
            page.get_by_role("button",name="Load citation saved scans",exact=True).click()
            page.get_by_label("Citation saved scan definition",exact=True).select_option(citation_scan["scan_id"])
            page.get_by_role("button",name="Link saved scan definition citation",exact=True).click()
            expect(page.get_by_text("Saved scan definition (not match) "+citation_scan["scan_id"],exact=False)).to_be_visible()
            # Actual Notebook UI cites retained historical drawings and a selected
            # match. The second drawing revision does not replace the older one.
            refs=page.evaluate("""async()=>{
                const instrument_id=(await api('/api/workspace/instrument/research',{symbol:'FIXTUREB',exchange:'NSE'})).instrument.id;
                const route='/api/workspace/charts/drawings/';
                const cur=await api(route+'read',{instrument_id});
                const saved=await api(route+'save',{instrument_id,revision:cur.revision,
                    drawings:[{kind:'horizontal',anchors:[{time_ms:1767225600000,price:123}]}]});
                const after=await api(route+'save',{instrument_id,revision:saved.revision,drawings:[]});
                return {instrument_id,revision:saved.revision,after:after.revision};
            }""")
            assert refs["after"]==refs["revision"]+1
            page.get_by_role("button",name="Load citation chart revisions",exact=True).click()
            charts=page.get_by_label("Citation chart drawing revision",exact=True)
            chart=charts.locator("option").filter(has_text=refs["instrument_id"]+" · revision "+str(refs["revision"])+" ·")
            expect(chart).to_have_count(1)
            charts.select_option(value=chart.get_attribute("value"))
            page.get_by_role("button",name="Link chart revision citation",exact=True).click()
            expect(page.get_by_text("Chart drawing revision "+refs["instrument_id"],exact=False)).to_be_visible()
            retained=page.evaluate("""async scan=>{
                const args={criteria:null,scan_id:scan,after:null},page=await api('/api/workspace/scans/run',args);
                const match=page.items.find(x=>x.state==='match'&&x.symbol==='FIXTUREB');
                if(!match)throw Error('Expected stored fixture match');
                const saved=await api('/api/workspace/scans/snapshot',{...args,expected_page_sha256:page.evidence_sha256,selected_ids:[match.instrument_id]});
                return {...saved,selected_instrument_id:match.instrument_id};
            }""",citation_scan["scan_id"])
            page.get_by_role("button",name="Load citation retained scan datasets",exact=True).click()
            page.get_by_label("Citation retained scan dataset",exact=True).select_option(retained["report_id"])
            page.get_by_role("button",name="Load citation retained matches",exact=True).click()
            matches=page.get_by_label("Citation retained scan match",exact=True)
            exact=matches.locator("option").filter(has_text="NSE:FIXTUREB")
            expect(exact).to_have_count(1)
            matches.select_option(value=exact.get_attribute("value"))
            page.get_by_role("button",name="Link retained scan match citation",exact=True).click()
            expect(page.get_by_text("Retained scan match "+retained["selected_instrument_id"],exact=False)).to_be_visible()
            page.get_by_label("Research hypothesis",exact=True).fill("Compare evidence")
            page.get_by_role("button",name="Add heading",exact=True).click()
            page.get_by_label("Heading 1",exact=True).fill("Evidence notes")
            page.get_by_role("button",name="Add paragraph",exact=True).click()
            page.get_by_label("Paragraph 2",exact=True).fill("<script>literal only</script>")
            page.get_by_role("button",name="Add table",exact=True).click()
            page.get_by_label("Table 3 row 1 column 1",exact=True).fill("Risk")
            page.get_by_label("Table 3 row 2 column 1",exact=True).fill("=1+2")
            page.get_by_label("Checklist item",exact=True).fill("Verify source")
            page.get_by_role("button",name="Add checklist item",exact=True).click()
            page.get_by_label("Verify source",exact=True).check()
            page.locator("#dockTools").get_by_role("button",name="Research Spreadsheet",exact=True).click()
            page.get_by_role("button",name="Insert selected symbols in A column",exact=True).click()
            expect(page.get_by_label("Cell A1",exact=True)).to_have_value("NSE:FIXTUREB")
            page.get_by_label("Cell B1",exact=True).fill("=GB.PRICE(A1)")
            page.get_by_label("Cell C1",exact=True).fill("=B1*2")
            page.get_by_role("button",name="Calculate sheet",exact=True).click()
            expect(page.get_by_label("Cell B1",exact=True).locator("..").locator("output")).to_contain_text("365")
            expect(page.get_by_label("Cell C1",exact=True).locator("..").locator("output")).to_contain_text("730")
            page.get_by_label("Cell F12",exact=True).fill("=C1+1")
            page.get_by_role("button",name="Calculate sheet",exact=True).click()
            expect(page.get_by_label("Cell F12",exact=True).locator("..").locator("output")).to_contain_text("731")
            page.locator("#dockTools").get_by_role("button",name="Portfolio Stress Scenarios",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Isolated member")
            expect(page.locator("#dockCanvas")).to_contain_text("Saved custom branches")
            expect(page.locator("#dockCanvas")).to_contain_text("-78.0000")
            page.get_by_label("Assumed capital (INR)",exact=True).fill("100000")
            page.get_by_label("Invested capital (%)",exact=True).fill("50")
            page.get_by_role("button",name="Calculate capital stress",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("90000.00")
            perf=page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Portfolio Performance",exact=True))
            perf.get_by_role("button",name="Pin selection",exact=True).click()
            expect(perf.locator(".dock-context")).to_contain_text("Pinned selection")
            perf.get_by_role("button",name="Edit independent selection",exact=True).click()
            perf.get_by_label("Include NSE:FIXTUREB in tool",exact=True).uncheck()
            perf.get_by_role("button",name="Apply independent selection",exact=True).click()
            expect(perf).to_contain_text("Add instruments")
            page.locator("#dockUndo").click()
            expect(perf).to_contain_text("Common observation dates: 120")
            page.locator("#dockRedo").click()
            expect(perf).to_contain_text("Add instruments")
            page.locator("#dockUndo").click()
            expect(perf).to_contain_text("Common observation dates: 120")
            page.locator("#dockTools").get_by_role("button",name="Portfolio Performance",exact=True).click()
            copies=page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Portfolio Performance",exact=True))
            expect(copies).to_have_count(2)
            expect(copies.last).to_contain_text("Common observation dates: 120")
            page.get_by_role("button",name="Remove FIXTUREB",exact=True).click()
            expect(copies.first).to_contain_text("Common observation dates: 120")
            expect(copies.last).to_contain_text("Add instruments")
            expect(copies.first).to_contain_text("Fixed-quantity historical performance")
            copies.last.get_by_role("button",name="Close",exact=True).click()
            expect(perf).to_contain_text("Common observation dates: 120")
            expect(page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Portfolio Allocation",exact=True))).to_contain_text("Add instruments")
            page.get_by_label("Catalog symbol prefix",exact=True).fill("FIXTUREB")
            page.get_by_role("button",name="Find instruments",exact=True).click()
            page.get_by_role("button",name="Add FIXTUREB",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Complete all selected research quantities")
            page.get_by_label("NSE:FIXTUREB research quantity",exact=True).fill("3")
            page.get_by_label("NSE:FIXTUREB entry price (INR)",exact=True).fill("100")
            page.get_by_label("NSE:FIXTUREB assumed sector",exact=True).fill("Finance")
            page.get_by_role("button",name="Apply position NSE:FIXTUREB",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("1195.0000")
            perf.get_by_role("button",name="Collapse",exact=True).click()
            expect(perf.locator(".dock-body")).to_be_hidden()
            perf.get_by_role("button",name="Expand",exact=True).click()
            expect(perf).to_contain_text("Common observation dates: 120")
            perf.get_by_role("button",name="Focus",exact=True).click()
            expect(page.locator("#dockCanvas .dock-panel")).to_have_count(1)
            perf.get_by_role("button",name="Exit focus",exact=True).click()
            expect(page.locator("#dockCanvas .dock-panel")).to_have_count(5)
            perf.get_by_role("button",name="Follow Lab",exact=True).click()
            perf.get_by_role("button",name="↓",exact=True).click()
            expect(page.locator("#dockCanvas .dock-panel").nth(1)).to_contain_text("Portfolio Performance")
            perf.get_by_role("button",name="↑",exact=True).click()
            expect(page.locator("#dockCanvas .dock-panel").first).to_contain_text("Portfolio Performance")
            page.locator("#dockTools").get_by_role("button",name="Portfolio Correlation",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Matched return correlation heatmap")
            page.locator("#dockTools").get_by_role("button",name="Relative Strength Matrix",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("60 matched observations")
            page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Relative Strength Matrix",exact=True)).get_by_role("button",name="Close",exact=True).click()
            page.locator("#dockTools").get_by_role("button",name="Market Microscope",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("OHLC anatomy")
            canvas=page.locator("#dockCanvas .dock-panel")
            initial_panel_count=canvas.count()
            page.locator("#gbLauncher").click()
            page.locator("#gbCopilot summary").click()
            page.locator("#gbCopilotList").click()
            page.locator("#gbCopilotTool").select_option(label="Market Microscope · 1")
            page.locator("#gbCopilotMember").select_option("NSE:FIXTUREB")
            with page.expect_request(lambda r:r.url.endswith("/api/workspace/labs/evidence") and
                                     len(r.post_data_json["members"])==1) as receipt_request:
                page.locator("#gbCopilotRead").click()
            assert receipt_request.value.post_data_json["members"][0]["symbol"]=="FIXTUREB"
            expect(page.locator("#gbCopilotResult")).to_contain_text("Evidence SHA-256")
            expect(page.locator("#gbCopilotResult")).not_to_contain_text("FIXTUREA")
            expect(canvas).to_have_count(initial_panel_count)
            page.get_by_role("button",name="Apply new research note",exact=True).click()
            expect(canvas).to_have_count(initial_panel_count+1)
            new_note=canvas.last
            assert "NSE:FIXTUREB" in new_note.get_by_label("Research note",exact=True).input_value()
            assert "Evidence SHA-256" in new_note.get_by_label("Research note",exact=True).input_value()
            page.locator("#gbClose").click()
            expect(page.locator("#gbCopilotResult")).to_be_empty()
            new_note.get_by_role("button",name="Close",exact=True).click()
            expect(canvas).to_have_count(initial_panel_count)
            def copilot_review():
                page.locator("#gbLauncher").click()
                page.locator("#gbCopilot summary").click()
                page.locator("#gbCopilotList").click()
                page.locator("#gbCopilotTool").select_option(label="Market Microscope · 1")
                page.locator("#gbCopilotMember").select_option("NSE:FIXTUREB")
                page.locator("#gbCopilotRead").click()
                expect(page.locator("#gbCopilotResult")).to_contain_text("Evidence SHA-256")
                expect(canvas).to_have_count(initial_panel_count)
            copilot_review()
            page.get_by_role("button",name="Apply pinned chart",exact=True).click()
            expect(canvas).to_have_count(initial_panel_count+1)
            page.locator("#gbClose").click()
            expect(canvas.last.locator(".dock-context")).to_contain_text("Pinned selection · NSE:FIXTUREB")
            canvas.last.get_by_role("button",name="Close",exact=True).click()
            copilot_review()
            page.get_by_role("button",name="Apply formula tool",exact=True).click()
            expect(canvas).to_have_count(initial_panel_count+1)
            page.locator("#gbClose").click()
            formula_sheet=canvas.last
            expect(formula_sheet.get_by_label("Cell C3",exact=True)).to_have_value("=(B3/B2-1)*100")
            assert len(formula_sheet.get_by_label("Cell D1",exact=True).input_value())==64
            from decimal import Decimal as CopilotDecimal
            before=CopilotDecimal(formula_sheet.get_by_label("Cell B2",exact=True).input_value())
            after=CopilotDecimal(formula_sheet.get_by_label("Cell B3",exact=True).input_value())
            formula_sheet.get_by_role("button",name="Calculate sheet",exact=True).click()
            output=formula_sheet.get_by_label("Cell C3",exact=True).locator("..").locator("output")
            expect(output).not_to_be_empty()
            assert abs(CopilotDecimal(output.inner_text())-(after/before-1)*100)<CopilotDecimal('0.0001')
            # Regression: previous non-note proposals could not save because note fields violated layout schema.
            page.locator("#dockSave").click()
            expect(page.locator("#dockStatus")).to_contain_text("Saved revision")
            page.once("dialog",lambda dialog:dialog.accept())
            page.locator("#dockLoad").click()
            expect(page.locator("#dockStatus")).to_contain_text("Restored revision")
            expect(canvas.last.get_by_label("Cell C3",exact=True)).to_have_value("=(B3/B2-1)*100")
            canvas.last.get_by_role("button",name="Close",exact=True).click()
            copilot_review()
            apply_scenario=page.get_by_role("button",name="Apply What-if tool",exact=True)
            expect(apply_scenario).to_be_disabled()
            page.get_by_label("Copilot hypothetical price shock (%)",exact=True).fill("-12")
            expect(apply_scenario).to_be_enabled()
            apply_scenario.click()
            expect(canvas).to_have_count(initial_panel_count+1)
            page.locator("#gbClose").click()
            expect(canvas.last).to_contain_text("Reviewed hypothetical shock")
            canvas.last.get_by_role("button",name="Compare saved branches",exact=True).click()
            expect(canvas.last).to_contain_text("Hypothetical results only")
            expect(canvas.last).to_contain_text("-12")
            canvas.last.get_by_role("button",name="Close",exact=True).click()
            print("GB AI COPILOT PROPOSALS PASS: no unreviewed changes; exact-source formula saved/reopened, pinned chart, explicit user shock hypothetical only")
            page.locator("#dockTools").get_by_role("button",name="What-if Comparison",exact=True).click()
            page.get_by_label("Spot shock (%)",exact=True).fill("-10")
            page.get_by_role("button",name="Compare what-if scenario",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Scenario return (%)")
            page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("What-if Comparison",exact=True)).get_by_role("button",name="Close",exact=True).click()
            page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Market Microscope",exact=True)).get_by_role("button",name="Close",exact=True).click()
            page.locator("#dockTools").get_by_role("button",name="Historical Observation Replay",exact=True).click()
            page.get_by_role("button",name="Next observation",exact=True).click()
            replay=page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Historical Observation Replay",exact=True))
            expect(replay).to_contain_text("Historical observation replay")
            expect(replay).to_contain_text("Observation 2 /")
            replay.get_by_role("button",name="Play observations",exact=True).click()
            expect(replay.get_by_role("button",name="Pause observations",exact=True)).to_be_visible()
            expect(replay).not_to_contain_text("Observation 2 /")
            replay.get_by_role("button",name="Pause observations",exact=True).click()
            expect(replay.get_by_role("button",name="Play observations",exact=True)).to_be_visible()
            expect(replay.get_by_role("button",name="Export replay checkpoint",exact=True)).to_be_enabled()
            page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Historical Observation Replay",exact=True)).get_by_role("button",name="Close",exact=True).click()

            page.locator("#dockKind").select_option("stock")
            page.locator("#dockNew").click()
            expect(page.locator("#dockCanvas .dock-panel")).to_have_count(0)
            expect(page.locator("#dockSelection")).not_to_contain_text("FIXTUREB")
            page.set_viewport_size({"width":1366,"height":844})
            page.locator("#dockTools").get_by_role("button",name="Research Notepad",exact=True).drag_to(page.locator("#dockCanvas .dock-drop"))
            expect(page.locator("#dockCanvas .dock-panel")).to_have_count(1)
            page.locator("#dockCanvas .dock-panel").get_by_role("button",name="Close",exact=True).click()
            expect(page.locator("#dockCanvas .dock-panel")).to_have_count(0)
            page.get_by_label("Linked group name",exact=True).fill("Study")
            page.get_by_role("button",name="Capture linked group",exact=True).click()
            page.locator("#dockTools").get_by_role("button",name="Fundamental & Financial Engine",exact=True).click()
            group=page.get_by_role("combobox",name="Linked group for Fundamental & Financial Engine",exact=True)
            expect(group).to_be_visible()
            group.select_option(label="Study")
            expect(page.locator("#dockCanvas .dock-context")).to_contain_text("Linked group")
            page.get_by_role("button",name="Remove group Study",exact=True).click()
            expect(page.locator("#dockCanvas .dock-context")).to_contain_text("Pinned selection")
            page.locator("#dockCanvas .dock-panel").get_by_role("button",name="Close",exact=True).click()
            page.set_viewport_size({"width":390,"height":844})
            page.locator("#dockTabs").get_by_role("button",name="Portfolio Lab 1",exact=True).click()
            expect(page.get_by_label("Research note",exact=True)).to_have_value("browser private research")
            page.locator("#dockCanvas .dock-panel").first.get_by_role("button",name="Widen",exact=True).click()
            expect(page.locator("#dockCanvas .dock-wide")).to_have_count(1)
            page.locator("#dockCanvas .dock-panel").first.locator("select[aria-label^='Panel height']").select_option("tall")
            expect(page.locator("#dockCanvas .dock-size-tall")).to_have_count(1)
            page.locator("#dockSave").click()
            expect(page.locator("#dockStatus")).to_contain_text("Saved revision")
            note_file=b"bounded research witness"
            page.get_by_label("Notebook attachment file",exact=True).set_input_files({"name":"browser-note.txt","mimeType":"text/plain","buffer":note_file})
            page.get_by_role("button",name="Upload selected attachment",exact=True).click()
            expect(page.get_by_role("button",name="Download browser-note.txt",exact=True)).to_be_visible()
            with page.expect_download() as note_download:
                page.get_by_role("button",name="Download browser-note.txt",exact=True).click()
            with open(note_download.value.path(),"rb") as stream:assert stream.read()==note_file
            page.once("dialog",lambda dialog:dialog.accept())
            page.locator("#dockLoad").click()
            expect(page.locator("#dockStatus")).to_contain_text("Restored revision")
            expect(page.locator("#dockSelection")).to_contain_text("Selected NSE:FIXTUREB")
            expect(page.get_by_label("NSE:FIXTUREB research quantity",exact=True)).to_have_value("3")
            expect(page.get_by_label("Research cash (INR)",exact=True)).to_have_value("100")
            allocation=page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Portfolio Allocation",exact=True))
            expect(allocation).to_contain_text("1195.0000")
            allocation.get_by_text("Position book evidence and limitations",exact=True).click()
            with page.expect_download() as book_json:
                allocation.get_by_role("button",name="Export quantity research JSON",exact=True).click()
            with open(book_json.value.path(),encoding="utf-8") as stream:
                book_receipt=json.load(stream)
            from gb_backend.ai.scan_receipts import seal_page
            assert book_receipt==seal_page(book_receipt) and not book_receipt["execution_eligible"]
            assert book_receipt["valuation"]["total_value"]=="1195.0000"
            import zipfile
            import xml.etree.ElementTree as book_et
            with page.expect_download() as book_excel:
                allocation.get_by_role("button",name="Export quantity research Excel",exact=True).click()
            with zipfile.ZipFile(book_excel.value.path()) as archive:
                assert archive.testzip() is None
                book_ns={"s":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                sheets=book_et.fromstring(archive.read("xl/workbook.xml")).findall(".//s:sheet",book_ns)
                assert len(sheets)==13
                assert book_receipt["evidence_sha256"].encode() in archive.read("xl/worksheets/sheet1.xml")
                assert all(not book_et.fromstring(archive.read(f"xl/worksheets/sheet{i}.xml")).findall(".//s:f",book_ns) for i in range(1,14))
            expect(page.locator("#dockCanvas .dock-size-tall")).to_have_count(1)
            expect(page.get_by_label("Research note",exact=True)).to_have_value("browser private research")
            expect(page.get_by_label("Cell B1",exact=True)).to_have_value("=GB.PRICE(A1)")
            expect(page.get_by_label("Cell F12",exact=True)).to_have_value("=C1+1")
            expect(page.get_by_label("Notebook title",exact=True)).to_have_value("Research journal")
            expect(page.get_by_label("Verify source",exact=True)).to_be_checked()
            expect(page.get_by_label("Heading 1",exact=True)).to_have_value("Evidence notes")
            for i,expected_citation in enumerate(("Immutable saved source","Stored daily range ·","Read-only saved identity","Retained historical simulation","Saved criteria only","Historical drawing annotations","Retained exact scan match"),1):
                page.get_by_role("button",name="Inspect citation "+str(i),exact=True).click()
                expect(page.get_by_text(expected_citation,exact=False)).to_be_visible()
            expect(page.get_by_text("Historical drawing annotations",exact=False)).to_contain_text("1767225600000 @ 123")
            expect(page.get_by_text("Retained exact scan match",exact=False)).to_contain_text("NSE:FIXTUREB")
            print("NOTEBOOK TYPED CITATIONS PASS: actual owner snapshot/range, exact revision, retained run, historical chart and exact stored match links reopen and inspect via user controls; no new run")
            expect(page.get_by_label("Paragraph 2",exact=True)).to_have_value("<script>literal only</script>")
            expect(page.get_by_label("Table 3 row 1 column 1",exact=True)).to_have_value("Risk")
            expect(page.get_by_label("Table 3 row 2 column 1",exact=True)).to_have_value("=1+2")
            page.get_by_role("button",name="Refresh attachments",exact=True).click()
            expect(page.get_by_role("button",name="Download browser-note.txt",exact=True)).to_be_visible()
            page.once("dialog",lambda dialog:dialog.accept())
            page.get_by_role("button",name="Delete browser-note.txt",exact=True).click()
            expect(page.get_by_role("button",name="Download browser-note.txt",exact=True)).to_have_count(0)
            print("NOTEBOOK STRUCTURED ATTACHMENT PASS: literal blocks/table reopen and owner-scoped exact bytes upload, download, refresh, delete via actual UI")
            page.locator("#dockProjectName").fill("Browser research project")
            page.get_by_label("Project tags",exact=True).fill("Research, Risk")
            page.get_by_label("Favorite project",exact=True).check()
            page.get_by_label("Checkpoint name (next manual save)",exact=True).fill("First research checkpoint")
            page.locator("#dockSaveAs").click()
            expect(page.locator("#dockProjectStatus")).to_contain_text("Saved project Browser research project")
            page.locator("#dockListProjects").click()
            expect(page.locator("#dockProjectStatus")).to_contain_text("saved projects")
            page.get_by_label("Search saved projects",exact=True).fill("nonmatching")
            expect(page.locator("#dockProjects option")).to_have_count(0)
            page.get_by_label("Search saved projects",exact=True).fill("Risk")
            page.get_by_label("Favorites only",exact=True).check()
            page.locator("#dockProjects").select_option(label="★ Browser research project · revision 1 · Research, Risk")
            page.once("dialog",lambda dialog:dialog.accept())
            page.locator("#dockOpenProject").click()
            expect(page.locator("#dockProjectStatus")).to_contain_text("Opened project Browser research project")
            page.locator("#dockProjectName").fill("Browser research revised")
            page.locator("#dockUpdateProject").click()
            expect(page.locator("#dockProjectStatus")).to_contain_text("revision 2")
            page.locator("#dockLoadRevisions").click()
            expect(page.locator("#dockRevisionStatus")).to_contain_text("2 saved revisions")
            expect(page.locator("#dockRevisions option[value='1']")).to_contain_text("First research checkpoint")
            page.locator("#dockRevisions").select_option("1")
            page.once("dialog",lambda dialog:dialog.accept())
            page.locator("#dockRestoreRevision").click()
            expect(page.locator("#dockRevisionStatus")).to_contain_text("Restored locally")
            expect(page.locator("#dockProjectName")).to_have_value("Browser research project")
            expect(page.get_by_label("Research note",exact=True)).to_have_value("browser private research")
            expect(page.get_by_label("Project tags",exact=True)).to_have_value("Research, Risk")
            expect(page.get_by_label("Favorite project",exact=True)).to_be_checked()
            autosave=page.get_by_label("Autosave this named project",exact=True)
            expect(autosave).not_to_be_checked()
            autosave.check()
            page.get_by_label("Research note",exact=True).fill("autosave witness")
            expect(page.locator("#dockAutoStatus")).to_contain_text("Autosaved revision 3",timeout=22000)
            written=page.evaluate("async()=>await api('/api/workspace/labs/projects/read',{project_id:dockProject.project_id})")
            assert written["revision"]==3 and any(p["note"]=="autosave witness" for l in written["layout"]["labs"] for p in l["panels"])
            # A concurrent owner edit advances the version; old local revision cannot overwrite it.
            newer=page.evaluate("async()=>{const r=await api('/api/workspace/labs/projects/read',{project_id:dockProject.project_id});return api('/api/workspace/labs/projects/save',{project_id:r.project_id,name:r.name,revision:r.revision,layout:r.layout});}")
            assert newer["revision"]==4
            page.get_by_label("Research note",exact=True).fill("local conflict witness")
            expect(page.locator("#dockAutoStatus")).to_contain_text("Autosave stopped",timeout=22000)
            expect(autosave).not_to_be_checked()
            expect(page.get_by_label("Research note",exact=True)).to_have_value("local conflict witness")
            assert page.evaluate("async()=> (await api('/api/workspace/labs/projects/read',{project_id:dockProject.project_id})).revision")==4
            # Save a distinct project explicitly; autosave must never become silently rearmed.
            page.locator("#dockProjectName").fill("Independent project")
            page.get_by_label("Favorite project",exact=True).uncheck()
            page.get_by_label("Project tags",exact=True).fill("Independent")
            page.locator("#dockSaveAs").click()
            expect(page.locator("#dockProjectStatus")).to_contain_text("Saved project Independent project · revision 1")
            expect(autosave).not_to_be_checked()
            page.get_by_label("Favorites only",exact=True).uncheck()
            page.get_by_label("Search saved projects",exact=True).fill("")
            expect(page.locator("#dockProjects option").filter(has_text="Independent project")).to_have_count(1)
            print("PROJECT MANAGEMENT PASS: owner revisioned metadata/checkpoint/search, explicit opt-in autosave, conflict leaves local edits, independent project scope")
            # Public metadata is an explicitly injected fixture; model endpoint is real.
            catalog_fixture={"underlying":"NIFTY","exchange":"NSE","expiry":"2026-12-31","expiries":["2026-12-31"],
                "contracts":[{"expiry":"2026-12-31","strike":"26000","option_type":"CE","lot_size":65,"exchange_token":"2","tick_size":"0.05","groww_symbol":"TEST-CE"}],
                "next":None,"source":"groww_public_csv","acquired_at":"2026-12-01T00:00:00Z","master_date_verified":False,"quotes_available":False,"execution_eligible":False}
            catalog_url="**/api/workspace/labs/options/catalog"
            page.route(catalog_url,lambda route:route.fulfill(status=200,json=catalog_fixture))
            page.locator("#dockKind").select_option("options")
            page.locator("#dockNew").click()
            page.get_by_label("Assumed spot",exact=True).fill("26000")
            page.get_by_label("Valuation date",exact=True).fill("2026-12-01")
            page.get_by_label("Assumed rate (%)",exact=True).fill("7")
            page.get_by_role("button",name="Load listed contracts",exact=True).click()
            page.get_by_role("button",name="26000 CE · lot 65",exact=True).click()
            page.get_by_label("Assumed entry premium",exact=True).fill("100")
            page.get_by_label("Assumed IV (%)",exact=True).fill("20")
            page.get_by_role("button",name="Add selected contract",exact=True).click()
            expect(page.locator("#dockSelection")).to_contain_text("65 units")
            page.locator("#dockTools").get_by_role("button",name="Option Payoff & Scenario",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Hypothetical model only")
            expect(page.locator("#dockCanvas .dock-curve")).to_be_visible()
            page.locator("#dockTools").get_by_role("button",name="Combined & Leg Greeks",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Signed quantity total")
            expect(page.locator("#dockCanvas")).to_contain_text("Rho / rate point")
            page.locator("#dockTools").get_by_role("button",name="Option Model Premium",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Inverse model spot")
            expect(page.locator("#dockCanvas")).to_contain_text("Assumed entry minus intrinsic")
            page.locator("#dockTools").get_by_role("button",name="IV Sensitivity",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("IV shift (percentage points)")
            page.locator("#dockTools").get_by_role("button",name="Time Decay Scenarios",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Elapsed calendar days")
            page.locator("#dockTools").get_by_role("button",name="Selected Option Exposure",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Signed CE units")
            page.locator("#dockTools").get_by_role("button",name="Straddle & Model Parity",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("requires one unambiguous selected CE and PE")
            page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Straddle & Model Parity",exact=True)).get_by_role("button",name="Close",exact=True).click()
            page.locator("#dockTools").get_by_role("button",name="Forward Curve, IV Term & Skew",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Observed forward")
            page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Forward Curve, IV Term & Skew",exact=True)).get_by_role("button",name="Close",exact=True).click()
            page.locator("#dockTools").get_by_role("button",name="Strike & Expiry Intelligence",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("Moneyness")
            page.locator("#dockTools").get_by_role("button",name="Order Flow & Market Impact",exact=True).click()
            expect(page.locator("#dockCanvas")).to_contain_text("No verified depth read")
            for title in ("Order Flow & Market Impact","Strike & Expiry Intelligence"):
                page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text(title,exact=True)).get_by_role("button",name="Close",exact=True).click()
            page.get_by_role("button",name="Enable option risk terms",exact=True).click()
            page.get_by_label("Risk leg 1 role",exact=True).select_option("primary")
            page.get_by_label("Risk leg 1 assumed lot size",exact=True).fill("65")
            page.get_by_label("Risk leg 1 entry cost INR",exact=True).fill("20")
            page.get_by_label("Risk leg 1 exit cost INR",exact=True).fill("10")
            page.get_by_role("button",name="Apply risk leg 1",exact=True).click()
            page.locator("#dockTools").get_by_role("button",name="Option Expiry Risk & Break-even",exact=True).click()
            risk_panel=page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Option Expiry Risk & Break-even",exact=True))
            expect(risk_panel).to_contain_text("6530.000000")
            expect(risk_panel).to_contain_text("Unbounded")
            expect(risk_panel).to_contain_text("26100.461538")
            page.locator("#dockTools").get_by_role("button",name="Option Sensitivity Matrix",exact=True).click()
            sensitivity=page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Option Sensitivity Matrix",exact=True))
            expect(sensitivity).to_contain_text("Spot × IV sensitivity")
            expect(sensitivity.locator(".dock-risk-matrix tbody tr")).to_have_count(5)
            sensitivity.get_by_role("button",name=re.compile(r"IV 0 pp, spot 0 percent:")).click()
            expect(sensitivity.locator(".dock-risk-detail")).to_contain_text("change from baseline 0.000000")
            page.get_by_label("Option scenario name",exact=True).fill("Vol shock")
            page.get_by_label("Scenario leg 1 IV shift (pp)",exact=True).fill("5")
            page.get_by_role("button",name="Save option scenario",exact=True).click()
            expect(sensitivity).to_contain_text("Vol shock")
            page.get_by_label("Grid elapsed days",exact=True).fill("31")
            page.get_by_role("button",name="Apply sensitivity grid",exact=True).click()
            expect(sensitivity.locator(".dock-risk-matrix")).to_contain_text("Unavailable")
            page.get_by_label("Grid elapsed days",exact=True).fill("0")
            page.get_by_role("button",name="Apply sensitivity grid",exact=True).click()
            expect(sensitivity.locator(".dock-risk-matrix tbody tr")).to_have_count(5)
            risk_panel.get_by_role("button",name="Pin selection",exact=True).click()
            page.get_by_label("Risk leg 1 entry cost INR",exact=True).fill("40")
            page.get_by_role("button",name="Apply risk leg 1",exact=True).click()
            expect(risk_panel).to_contain_text("6530.000000")
            expect(sensitivity).to_contain_text("50.000000")
            risk_panel.get_by_text("Risk evidence and limitations",exact=True).click()
            with page.expect_download() as risk_download:
                risk_panel.get_by_role("button",name="Export option risk JSON",exact=True).click()
            with open(risk_download.value.path(),encoding="utf-8") as stream:
                risk_receipt=json.load(stream)
            assert risk_receipt==seal_page(risk_receipt)
            assert risk_receipt["total_assumed_cost"]=="30.000000"
            with page.expect_download() as risk_excel:
                risk_panel.get_by_role("button",name="Export option risk Excel",exact=True).click()
            with zipfile.ZipFile(risk_excel.value.path()) as archive:
                assert archive.testzip() is None
                assert len(book_et.fromstring(archive.read("xl/workbook.xml")).findall(".//s:sheet",book_ns))==10
                assert risk_receipt["evidence_sha256"].encode() in archive.read("xl/worksheets/sheet1.xml")
                assert all(not book_et.fromstring(archive.read(f"xl/worksheets/sheet{i}.xml")).findall(".//s:f",book_ns) for i in range(1,11))
            page.unroute(catalog_url)
            page.locator("#dockTabs").get_by_role("button",name="Portfolio Lab 1",exact=True).click()
            expect(page.get_by_label("Cell B1",exact=True)).to_have_value("=GB.PRICE(A1)")
            page.locator("#scanRun").click()
            expect(page.locator("#scanStatus")).to_contain_text("scanned")
            expect(page.locator("#scanResults")).to_contain_text("FIXTUREB")
            expect(page.get_by_role("button",name="Reverse Market Search",exact=True)).to_be_visible()
            row=page.locator("#scanResults tbody tr").filter(has_text="FIXTUREB")
            row.get_by_role("button",name="Add match to active Lab",exact=True).click()
            expect(page.locator("#scanStatus")).to_contain_text("Instrument already selected")
            operand=page.locator("#scanFilters").get_by_role("combobox",name="Left operand",exact=True).first
            expect(operand).to_be_visible()
            operand.select_option("expression")
            expect(page.locator("#scanFilters").get_by_role("combobox",name="Arithmetic operator",exact=True)).to_have_value("add")
            page.locator("#scanFilters").get_by_role("button",name="Clone",exact=True).first.click()
            page.locator("#scanFilters").get_by_role("button",name="Disable condition",exact=True).last.click()
            page.locator("#scanTags").fill("Momentum, Swing")
            page.locator("#scanColumns").get_by_label("Volume",exact=True).uncheck()
            page.locator("#scanFilters").get_by_role("button",name="Add group",exact=True).first.click()
            expect(page.locator("#scanFilters .scan-group")).to_have_count(2)
            page.locator("#scanName").fill("Browser daily scan")
            page.locator("#scanSave").click()
            expect(page.locator("#scanStatus")).to_contain_text("Saved immutable scan")
            expect(page.locator("#scanLibrary")).to_contain_text("Browser daily scan")
            page.locator("#scanLibrary").get_by_role("button",name="Load saved scan").first.click()
            expect(page.locator("#scanFilters .scan-group")).to_have_count(2)
            expect(page.locator("#scanTags")).to_have_value("Momentum, Swing")
            expect(page.locator("#scanColumns").get_by_label("Volume",exact=True)).not_to_be_checked()
            expect(page.locator("#scanFilters").get_by_role("button",name="Enable condition",exact=True)).to_have_count(1)
            page.locator("#scanRun").click()
            expect(page.locator("#scanStatus")).to_contain_text("scanned")
            page.locator("#scanResults").get_by_role("button",name="Conditions",exact=True).first.click()
            expect(page.locator("#labDetail")).to_be_visible()
            expect(page.locator("#labDetailBody")).to_contain_text("Observation input SHA-256")
            expect(page.locator("#labDetailBody")).to_contain_text("Left expression")
            expect(page.locator("#labDetailBody")).to_contain_text("(close [0] + 0)")
            expect(page.locator("#labDetailBody")).to_contain_text("Disabled")
            page.locator("#labDetailClose").click()
            page.locator("#scanState").select_option("all")
            expect(page.locator("#scanCSV")).to_be_enabled()
            expect(page.locator("#scanXLSX")).to_be_enabled()
            import zipfile
            import xml.etree.ElementTree as ET
            with page.expect_download() as workbook:
                page.locator("#scanXLSX").click()
            with zipfile.ZipFile(workbook.value.path()) as archive:
                assert archive.testzip() is None
                ns={"s":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                assert [x.attrib["name"] for x in ET.fromstring(archive.read("xl/workbook.xml")).findall(".//s:sheet",ns)]==["Results","Conditions","Provenance"]
                for i in range(1,4):
                    root=ET.fromstring(archive.read(f"xl/worksheets/sheet{i}.xml"))
                    assert root.findall(".//s:c",ns) and not root.findall(".//s:f",ns)
                assert b"Page evidence SHA256" in archive.read("xl/worksheets/sheet3.xml")
                assert b"Observation SHA256" in archive.read("xl/worksheets/sheet1.xml")
            with page.expect_download() as evidence:
                page.locator("#scanEvidence").click()
            import json
            with open(evidence.value.path(),encoding="utf-8") as stream:
                receipt=json.load(stream)
            from gb_backend.ai.scan_receipts import seal_page
            assert receipt==seal_page(receipt)
            assert all(len(row["observation_sha256"])==64 for row in receipt["items"])
            page.locator("#scanSymbols").fill("FIXTUREB")
            page.locator("#scanTimeframe").select_option("weekly")
            page.locator("#scanRun").click()
            expect(page.locator("#scanStatus")).to_contain_text("weekly")
            page.locator("#scanTimeframe").select_option("daily")
            page.locator("#scanBehavior").select_option("momentum")
            page.locator("#scanBehaviorDraft").click()
            expect(page.locator("#scanStatus")).to_contain_text("no scan run yet")
            page.locator("#scanFilters").get_by_role("combobox",name="Left operand",exact=True).select_option("indicator:adx")
            page.get_by_label("period (adx)",exact=True).fill("7")
            page.get_by_label("smooth (adx)",exact=True).fill("9")
            page.locator("#scanRun").click()
            expect(page.locator("#scanStatus")).to_contain_text("scanned")
            page.locator("#scanReset").click()
            page.locator("#scanHistoryStart").fill("2025-09-29")
            page.locator("#scanHistoryEnd").fill("2025-10-08")
            page.locator("#scanHistoryRun").click()
            expect(page.locator("#scanHistorySummary")).to_contain_text("2025-10-01")
            page.locator("#scanHistoryDay").select_option("2025-09-30")
            expect(page.locator("#scanStatus")).to_contain_text("Historical cutoff 2025-09-30")
            expect(page.locator("#scanHistorySummary")).to_contain_text("Matched older observation")
            expect(page.locator("#scanHistorySummary")).to_contain_text("New observation match")
            page.locator("#scanHistorySummary").get_by_role("button",name="2025-10-01",exact=False).click()
            expect(page.locator("#scanHistoryDay")).to_have_value("2025-10-01")
            expect(page.locator("#scanHistoryEvidence")).to_be_enabled()
            page.locator("#scanHistoryNextDates").click()
            expect(page.locator("#scanHistorySummary")).to_contain_text("2025-10-08")
            expect(page.locator("#scanHistoryDay")).to_have_value("2025-10-06")
            expect(page.locator("#scanHistoryNextDates")).to_be_disabled()
            page.locator("#scanHistoryEnd").fill("2025-10-09")
            expect(page.locator("#scanHistorySummary")).to_be_empty()
            expect(page.locator("#scanResults")).to_be_empty()
            expect(page.locator("#scanCSV")).to_be_disabled()
            expect(page.locator("#scanXLSX")).to_be_disabled()
            expect(page.locator("#scanHistoryEvidence")).to_be_disabled()
            setup_item=page.evaluate("""async()=>api('/api/workspace/strategies/save',{
              name:'Browser setup scan fixture',instrument:'FIN',
              settings:{general:{tf:5},ind:{},cases:[{name:'Spot case',entry:[{l:'close',op:'above',r:'number',num:100}]}]}})""")
            page.locator("#setupScanRefresh").click()
            expect(page.locator("#setupScanStrategy")).to_contain_text("Browser setup scan fixture")
            page.locator("#setupScanStrategy").select_option(setup_item["strategy_id"])
            page.locator("#setupScanStart").fill("2025-10-01")
            page.locator("#setupScanEnd").fill("2025-10-01")
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanStatus")).to_contain_text("Full strategy setup remains unknown")
            expect(page.locator("#setupScanResults")).to_contain_text("missing or incomplete nominal session")
            expect(page.locator("#setupScanResults")).to_contain_text(setup_item["snapshot_hash"])
            with page.expect_download() as setup_download:
                page.locator("#setupScanExport").click()
            with open(setup_download.value.path(),encoding="utf-8") as stream:
                setup_receipt=json.load(stream)
            assert setup_receipt==seal_page(setup_receipt) and not setup_receipt["execution_eligible"]
            assert setup_receipt["cases"][0]["entry_conditions"][0]["num"]=="100.0"
            expect(page.locator("#setupScanResults")).to_contain_text("Supported sources for this revision")
            with page.expect_download() as setup_xlsx:
                page.locator("#setupScanExcel").click()
            with zipfile.ZipFile(setup_xlsx.value.path()) as archive:
                assert archive.testzip() is None
                assert [x.attrib["name"] for x in ET.fromstring(archive.read("xl/workbook.xml")).findall(".//s:sheet",ns)]==["Daily evidence","Occurrences","Saved rules","Provenance"]
                assert setup_receipt["evidence_sha256"].encode() in archive.read("xl/worksheets/sheet4.xml")
                assert all(not ET.fromstring(archive.read(f"xl/worksheets/sheet{i}.xml")).findall(".//s:f",ns) for i in range(1,5))
            page.locator("#setupScanEnd").fill("2025-10-02")
            expect(page.locator("#setupScanResults")).to_be_empty()
            expect(page.locator("#setupScanExport")).to_be_disabled()
            expect(page.locator("#setupScanExcel")).to_be_disabled()
            page.evaluate("""async item=>api('/api/workspace/strategies/archive',{
              strategy_id:item.strategy_id,visibility_revision:item.visibility_revision})""",setup_item)
            context_item=page.evaluate("""async()=>api('/api/workspace/strategies/save',{
              name:'Browser retained context fixture',instrument:'N50',
              settings:{general:{tf:5,fresh:false,win_from:'09:20',win_to:'09:30'},ind:{},
                cases:[{name:'Previous close known',entry:[{l:'pdc',op:'above',r:'number',num:23000}]}]}})""")
            page.locator("#setupScanRefresh").click()
            expect(page.locator("#setupScanStrategy")).to_contain_text("Browser retained context fixture")
            page.locator("#setupScanStrategy").select_option(context_item["strategy_id"])
            page.locator("#setupScanStart").fill("2026-11-27")
            page.locator("#setupScanEnd").fill("2026-11-27")
            page.locator("#setupScanContextStart").fill("2026-11-26")
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanStatus")).to_contain_text("Full strategy setup remains unknown")
            # The earlier reference fixture deliberately marks Nov27 closed,
            # despite retained legacy rows. The product must refuse context.
            expect(page.locator("#setupScanResults")).to_contain_text("reviewed calendar conflict or nonregular session")
            # Separate complete contiguous sessions with no reviewed conflict.
            page.locator("#setupScanStart").fill("2026-12-01")
            page.locator("#setupScanEnd").fill("2026-12-01")
            page.locator("#setupScanContextStart").fill("2026-11-30")
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanStatus")).to_contain_text("Full strategy setup remains unknown")
            expect(page.locator("#setupScanResults")).to_contain_text("actual seed 2026-11-30")
            expect(page.locator("#setupScanResults")).to_contain_text("spot condition matches")
            with page.expect_download() as context_download:
                page.locator("#setupScanExport").click()
            with open(context_download.value.path(),encoding="utf-8") as stream:
                context_receipt=json.load(stream)
            assert context_receipt==seal_page(context_receipt) and context_receipt["snapshot_hash"]==context_item["snapshot_hash"]
            assert len(context_receipt["context_days"])==2 and context_receipt["days"][0]["cases"][0]["matches"]==3
            assert context_receipt["days"][0]["cases"][0]["samples"][0]["conditions"][0]["left"]=="24000.0"
            with page.expect_download() as context_xlsx:
                page.locator("#setupScanExcel").click()
            with zipfile.ZipFile(context_xlsx.value.path()) as archive:
                assert archive.testzip() is None and context_receipt["context_archive_sha256"].encode() in archive.read("xl/worksheets/sheet4.xml")
                assert [x.attrib["name"] for x in ET.fromstring(archive.read("xl/workbook.xml")).findall(".//s:sheet",ns)][-1]=="Retained context"
            page.locator("#setupScanContextStart").fill("2026-11-29")
            expect(page.locator("#setupScanExport")).to_be_disabled()
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanResults")).to_contain_text("prior context gap")
            page.evaluate("""async item=>api('/api/workspace/strategies/archive',{
              strategy_id:item.strategy_id,visibility_revision:item.visibility_revision})""",context_item)
            source_item=page.evaluate("""async()=>api('/api/workspace/strategies/save',{
              name:'Browser explicit retained source',instrument:'N50',
              settings:{general:{tf:5,fresh:false,win_from:'09:20',win_to:'09:30'},ind:{},
                cases:[{name:'Selected source',entry:[{l:'close',op:'above',r:'number',num:150}]}]}})""")
            page.locator("#setupScanRefresh").click()
            expect(page.locator("#setupScanStrategy")).to_contain_text("Browser explicit retained source")
            page.locator("#setupScanStrategy").select_option(source_item["strategy_id"])
            page.locator("#setupScanStart").fill("2023-02-02")
            page.locator("#setupScanEnd").fill("2023-02-02")
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanResults")).to_contain_text("no observed spot match")
            page.locator("#setupScanSource").select_option("upstox_spot")
            expect(page.locator("#setupScanExport")).to_be_disabled()
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanResults")).to_contain_text("spot condition matches")
            expect(page.locator("#setupScanResults")).to_contain_text("retained upstox_spot")
            with page.expect_download() as source_download:page.locator("#setupScanExport").click()
            with open(source_download.value.path(),encoding="utf-8") as stream:source_receipt=json.load(stream)
            assert source_receipt==seal_page(source_receipt) and source_receipt["source"]=="upstox_spot"
            assert source_receipt["days"][0]["cases"][0]["samples"][0]["close"]=="300.0"
            page.evaluate("""async item=>api('/api/workspace/strategies/archive',{
              strategy_id:item.strategy_id,visibility_revision:item.visibility_revision})""",source_item)
            premium_item=page.evaluate("""async()=>api('/api/workspace/strategies/save',{
              name:'Browser exact premium context',instrument:'N50',
              settings:{general:{chart:'prem',tf:5,fresh:false,win_from:'09:20',win_to:'09:30'},ind:{},
                cases:[{name:'Premium conditions',exp:'selected',expiry_date:'2023-02-03',strike:{mode:'fixed',fixed:26000},
                  entry:[{l:'close',op:'above',r:'pdh'},{l:'rsi',op:'above',r:'number',num:50}]}]}})""")
            page.locator("#setupScanRefresh").click()
            expect(page.locator("#setupScanStrategy")).to_contain_text("Browser exact premium context")
            page.locator("#setupScanStrategy").select_option(premium_item["strategy_id"])
            page.locator("#setupScanStart").fill("2023-02-02")
            page.locator("#setupScanEnd").fill("2023-02-02")
            page.locator("#setupScanContextStart").fill("2023-02-01")
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanResults")).to_contain_text("premium condition matches")
            expect(page.locator("#setupScanResults")).to_contain_text("Retained premium price source upstox_option")
            expect(page.locator("#setupScanResults")).to_contain_text("Exact retained premium close")
            with page.expect_download() as premium_download:page.locator("#setupScanExport").click()
            with open(premium_download.value.path(),encoding="utf-8") as stream:premium_receipt=json.load(stream)
            assert premium_receipt==seal_page(premium_receipt) and premium_receipt["price_source"]=="upstox_option"
            assert premium_receipt["days"][0]["cases"][0]["samples"][0]["close"]=="35.0"
            with page.expect_download() as premium_xlsx:page.locator("#setupScanExcel").click()
            with zipfile.ZipFile(premium_xlsx.value.path()) as archive:
                assert premium_receipt["premium_contract"]["series_id"].encode() in archive.read("xl/worksheets/sheet2.xml")
            page.evaluate("""async item=>api('/api/workspace/strategies/archive',{
              strategy_id:item.strategy_id,visibility_revision:item.visibility_revision})""",premium_item)
            gate_item=page.evaluate("""async()=>api('/api/workspace/strategies/save',{
              name:'Browser independently rejected setup',instrument:'N50',
              settings:{general:{tf:5,fresh:false,win_from:'09:20',win_to:'09:30',gap_max:5,max_dte:0,ivp_min:10},ind:{},
                cases:[{name:'Raw matches only',exp:'selected',expiry_date:'2023-02-03',strike:{mode:'fixed',fixed:26000},
                  entry:[{l:'close',op:'above',r:'number',num:150}]}]}})""")
            page.locator("#setupScanRefresh").click()
            expect(page.locator("#setupScanStrategy")).to_contain_text("Browser independently rejected setup")
            page.locator("#setupScanStrategy").select_option(gate_item["strategy_id"])
            page.locator("#setupScanSource").select_option("upstox_spot")
            page.locator("#setupScanStart").fill("2023-02-02")
            page.locator("#setupScanEnd").fill("2023-02-02")
            page.locator("#setupScanContextStart").fill("2023-02-01")
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanResults")).to_contain_text("Known filter rejection — condition occurrences remain")
            expect(page.locator("#setupScanResults")).to_contain_text("spot condition matches")
            expect(page.locator("#setupScanResults")).to_contain_text("selected_expiry_above_saved_max_dte")
            with page.expect_download() as gate_download:page.locator("#setupScanExport").click()
            with open(gate_download.value.path(),encoding="utf-8") as stream:gate_receipt=json.load(stream)
            assert gate_receipt==seal_page(gate_receipt)
            assert gate_receipt["days"][0]["cases"][0]["matches"]==3
            assert gate_receipt["days"][0]["cases"][0]["eligibility"]["known_filter_rejection"]
            with page.expect_download() as gate_xlsx:page.locator("#setupScanExcel").click()
            with zipfile.ZipFile(gate_xlsx.value.path()) as archive:
                assert b"known_filter_rejection" in archive.read("xl/worksheets/sheet1.xml")
            page.evaluate("""async item=>api('/api/workspace/strategies/archive',{
              strategy_id:item.strategy_id,visibility_revision:item.visibility_revision})""",gate_item)
            replay_item=page.evaluate("""async()=>api('/api/workspace/strategies/save',{
              name:'Browser setup reproducible package',instrument:'N50',
              settings:{general:{tf:5,fresh:false,win_from:'09:20',win_to:'09:30'},ind:{},
                cases:[{name:'Exact raw inputs',entry:[{l:'close',op:'above',r:'number',num:300}]}]}})""")
            page.locator("#setupScanRefresh").click()
            expect(page.locator("#setupScanStrategy")).to_contain_text("Browser setup reproducible package")
            page.locator("#setupScanStrategy").select_option(replay_item["strategy_id"])
            page.locator("#setupScanStart").fill("2023-02-06")
            page.locator("#setupScanEnd").fill("2023-02-06")
            page.locator("#setupScanRun").click()
            expect(page.locator("#setupScanResults")).to_contain_text("spot condition matches")
            with page.expect_download() as replay_download:page.locator("#setupScanPackage").click()
            with open(replay_download.value.path(),encoding="utf-8") as stream:raw_package=stream.read()
            from gb_backend.strategy.setup_reproduction import reproduce
            replay_result=reproduce(raw_package)
            assert replay_result["receipt"]["snapshot_hash"]==replay_item["snapshot_hash"]
            assert replay_result["receipt"]["days"][0]["cases"][0]["matches"]==3
            from hashlib import sha256 as package_digest
            expect(page.locator("#setupScanStatus")).to_contain_text(package_digest(raw_package.encode()).hexdigest())
            page.evaluate("""async item=>api('/api/workspace/strategies/archive',{
              strategy_id:item.strategy_id,visibility_revision:item.visibility_revision})""",replay_item)
            page.locator("#labSymbol").fill("FIXTUREB")
            page.locator("#labForm button").click()
            expect(page.locator("#labStatus")).to_contain_text("120 observations")
            expect(page.locator("#labPanels > details")).to_have_count(6)
            expect(page.locator("#labChart svg")).to_have_count(1)
            trend=page.locator("#labPanels > details").filter(has=page.get_by_text("Technical & Trend Genesis",exact=True))
            trend.get_by_text("Technical & Trend Genesis",exact=True).click()
            expect(trend).to_contain_text("thirty indicator channels")
            expect(trend).to_contain_text("Source history SHA-256")
            trend.get_by_text("Current indicator trajectory",exact=True).click()
            expect(trend).to_contain_text("relative_volume20_prior")
            expect(trend).to_contain_text("macd_histogram")
            expect(trend).to_contain_text("Observed trend origins and early continuation")
            expect(page.locator("#labPanels")).to_contain_text("Participation by observed close direction")
            expect(page.locator("#labPanels")).to_contain_text("Observation lag")
            expect(page.locator("#labPanels")).to_contain_text("Independent engine")
            expect(page.locator("#labXray")).to_contain_text("Evidence SHA-256")
            expect(page.locator("#labEvidenceViews")).to_contain_text("Chronological probability reliability")
            expect(page.locator("#labEvidenceViews")).to_contain_text("Brier")
            page.get_by_label("X-Ray observation",exact=True).select_option("0")
            expect(page.locator("#labXray")).to_contain_text("No prior observation available")
            with page.expect_response(lambda r:r.url==origin+"/api/workspace/research/xray") as selected_prefix:
                page.locator("#labXray").get_by_role("button",name="Read selected prefix metrics",exact=True).click()
            assert selected_prefix.value.ok,selected_prefix.value.text()
            xray_context=selected_prefix.value.json();assert xray_context["prefix_observations"]==1 and len(xray_context["metrics"])==30
            assert next(m for m in xray_context["metrics"] if m["key"]=="sma20")["value"] is None
            expect(page.locator("#labXray")).to_contain_text("Prefix SHA-256")
            expect(page.locator("#labXray")).to_contain_text("Session-dependent studies unavailable")
            page.locator("#labChart svg").focus()
            page.keyboard.press("End")
            expect(page.get_by_label("X-Ray observation",exact=True)).to_have_value("119")
            expect(page.locator("#labXray")).to_contain_text("Source acquired")
            page.locator("#labXray").get_by_role("button",name="Open gap:",exact=False).click()
            expect(page.locator("#labDetailBody")).to_contain_text("previous close")
            page.locator("#labDetailClose").click()
            page.get_by_text("Fundamental & Financial",exact=True).click()
            expect(page.locator("#labPanels")).to_contain_text("12.5")
            expect(page.locator("#labPanels")).to_contain_text("Reported history and reporting-period comparisons")
            expect(page.locator("#labPanels")).to_contain_text("Valuation metric")
            expect(page.locator("#labEvidence")).to_be_visible()
            expect(page.locator("#labEvidenceViews")).to_contain_text("Historical Instrument DNA")
            page.locator("#labEvidenceViews").get_by_role("button",name="Open gap:",exact=False).click()
            expect(page.locator("#labDetail")).to_be_visible()
            expect(page.locator("#labDetailBody")).to_contain_text("previous close")
            page.locator("#labDetailClose").click()
            expect(page.locator("#labDetail")).to_be_hidden()
            page.locator("#labSave").click()
            expect(page.locator("#labEvidenceStatus")).to_contain_text("Immutable snapshot saved")
            expect(page.locator("#labExport")).to_be_enabled()
            expect(page.locator("#labLibrary")).to_contain_text("FIXTUREB")
            report=page.locator("#labLibrary article").filter(has_text="FIXTUREB").first
            report.get_by_label("Research recipient FIXTUREB",exact=True).fill("bob")
            page.once("dialog",lambda dialog:dialog.accept())
            report.get_by_role("button",name="Share saved evidence",exact=True).click()
            expect(page.locator("#labLibraryStatus")).to_contain_text("Shared read-only with bob")
            expect(page.locator("#labShares")).to_contain_text("outgoing")
            page.once("dialog",lambda dialog:dialog.accept())
            page.locator("#labShares").get_by_role("button",name="Revoke research share",exact=True).first.click()
            expect(page.locator("#labSharesStatus")).to_contain_text("0 active read-only research shares")
            # The existing immutable SEN snapshot was saved through actual
            # authenticated PostgreSQL by exercise_immutable_index_snapshot.
            # Replay the latest two-row fixture on the normal 390px Library.
            replay_item=page.locator("#labLibrary article").filter(has_text="INDEX SEN · intraday").first
            expect(replay_item.get_by_role("button",name="Replay retained minutes",exact=True)).to_be_visible()
            replay_requests=[]
            def capture_replay_request(request):
                if "/api/workspace/research" in request.url:replay_requests.append(request.url)
            page.on("request",capture_replay_request)
            try:
                with page.expect_response(lambda r:r.url.endswith("/api/workspace/research/read")) as opened:
                    replay_item.get_by_role("button",name="Replay retained minutes",exact=True).click()
                assert opened.value.ok,opened.value.text()
                receipt=opened.value.json()
                exact=receipt["report"]
                assert exact["snapshot_kind"]=="index_archive_snapshot_v1" and len(exact["chart_minutes"])==2
                expect(page.locator("#indexArchiveReplay")).to_be_visible()
                expect(page.locator("#indexArchiveReplayScope")).to_contain_text(receipt["evidence_sha256"])
                expect(page.locator("#indexArchiveReplayScope")).to_contain_text(exact["source_snapshot_sha256"])
                expect(page.locator("#indexReplayCursor")).to_contain_text("1/2 retained rows")
                expect(page.locator("#indexReplayChart [data-candle]").first).to_be_visible()
                expect(page.locator("#indexReplayTable tbody tr")).to_have_count(1)
                expect(page.locator("#indexReplayTimeline tbody tr")).to_have_count(1)
                assert page.evaluate("indexReplayState.chart.bars.length===1 && indexReplayState.chart.researchInput===null")
                page.locator("#indexReplayPin").click()
                page.locator("#indexReplayNext").click()
                expect(page.locator("#indexReplayCursor")).to_contain_text("2/2 retained rows")
                expect(page.locator("#indexReplayTable tbody tr")).to_have_count(2)
                expect(page.locator("#indexReplayTimeline tbody tr")).to_have_count(2)
                assert page.evaluate("indexReplayState.chart.bars.length===2 && indexReplayState.chart.researchInput===null")
                assert page.evaluate("indexReplayState.chart.bars.map(b=>b.t)")==[r["start_ms"] for r in exact["chart_minutes"]]
                page.locator("#indexReplayPin").click()
                page.locator("#indexReplayPrev").click()
                expect(page.locator("#indexReplayPins")).to_contain_text("Later than cursor; hidden")
                page.locator("#indexReplayNext").click()
                with page.expect_download() as checkpoint_download:
                    page.locator("#indexReplayExport").click()
                checkpoint_path=checkpoint_download.value.path()
                with open(checkpoint_path,encoding="utf-8") as stream:
                    checkpoint=json.load(stream)["checkpoint"]
                assert checkpoint["report_id"]==receipt["report_id"] and checkpoint["evidence_sha256"]==receipt["evidence_sha256"]
                assert checkpoint["source_snapshot_sha256"]==exact["source_snapshot_sha256"]
                assert checkpoint["pins"]==[r["close_ms"] for r in exact["chart_minutes"]]
                assert "rows" not in checkpoint and not checkpoint["point_in_time_verified"] and not checkpoint["execution_eligible"]
                page.locator("#indexReplayClose").click()
                expect(page.locator("#indexArchiveReplay")).to_be_hidden()
                assert page.evaluate("indexReplayState===null")
                with page.expect_response(lambda r:r.url.endswith("/api/workspace/research/read")) as reopened:
                    page.locator("#indexReplayImport").set_input_files(checkpoint_path)
                assert reopened.value.ok and reopened.value.json()==receipt
                expect(page.locator("#indexReplayCursor")).to_contain_text("2/2 retained rows")
                expect(page.locator("#indexReplayPins tbody tr")).to_have_count(2)
                assert page.evaluate("indexReplayState.chart.researchInput===null")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.locator("#indexReplayClose").click()
                expect(page.locator("#indexArchiveReplay")).to_be_hidden()
                assert replay_requests==[origin+"/api/workspace/research/read"]*2,replay_requests
            finally:page.remove_listener("request",capture_replay_request)
            print("INDEX RETAINED REPLAY BROWSER PASS: owner immutable snapshot, common observed close, prefix-only views, checkpoint reopen, no latest source",flush=True)
            page.locator("#labLeft").fill("FIXTUREA")
            page.locator("#labRight").fill("FIXTUREB")
            page.locator("#labCompareForm button").click()
            expect(page.locator("#labCompareStatus")).to_contain_text("matched pairs")
            expect(page.locator("#labCompareResults")).to_contain_text("Separate stored snapshots")
            for width in (390,1366):
                page.set_viewport_size({"width":width,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.set_viewport_size({"width":390,"height":844})
            page.locator("#labTimeframe").select_option("weekly")
            expect(page.locator("#labPanels")).to_be_empty()
            page.locator("#labWindow").select_option("20")
            page.locator("#labForm button").click()
            expect(page.locator("#labStatus")).to_contain_text("weekly · 0 observations")
            page.locator("#labExchange").select_option("INDEX")
            page.locator("#labSymbol").fill("N50")
            page.locator("#labForm button").click()
            expect(page.locator("#labStatus")).to_contain_text("stored minutes")
            expect(page.locator("#labPanels")).to_contain_text("09:15")
            expect(page.locator("#labPanels")).to_contain_text("Historical price stress replay")
            expect(page.locator("#labChart [data-candle]").first).to_be_visible()
            page.evaluate("window.indexSvg=labStoredRenderer.svg")
            page.locator("#labChart").get_by_role("combobox",name="Stored chart timeframe").select_option("300")
            assert page.evaluate("labStoredRenderer.step===300000&&labStoredRenderer.svg===window.indexSvg")
            # Authenticate and exercise the real chart's opt-in, exact timeframe and stale-response boundary.
            # This instrument data is from the disposable DB; the analysis HTTP receipt is controlled here.
            page.evaluate("""()=>{const old=window.fetch;const pending=[];window.chartResearchProof={old,pending};
             window.fetch=(url,options)=>url==='/api/workspace/research/chart'?new Promise(resolve=>{
              pending.push({body:JSON.parse(options.body),signal:options.signal,resolve});
             }):old(url,options);}""")
            chart = page.locator("#labChart")
            toggle = chart.get_by_role("button",name="GB AI research",exact=True)
            assert not page.evaluate("window.chartResearchProof.pending.length")
            toggle.click()
            page.wait_for_function("() => window.chartResearchProof.pending.length===1")
            page.evaluate("""()=>{const p=window.chartResearchProof.pending[0],b=p.body;
             if(b.source!=='index_archive'||b.instrument.symbol!=='N50'||b.timeframe_seconds!==300||b.window!==20||
               b.generation!==null||b.anchor_ms!==labStoredRenderer.bars.at(-1).lastMinute)throw Error('wrong chart research scope');
            }""")
            chart.get_by_role("combobox",name="Stored chart timeframe").select_option("900")
            page.wait_for_function("() => window.chartResearchProof.pending.length===2")
            page.evaluate("""()=>{const [a,b]=window.chartResearchProof.pending;
             if(!a.signal.aborted||b.body.timeframe_seconds!==900)throw Error('old timeframe not fenced');
             const reply=(p,condition)=>p.resolve(new Response(JSON.stringify({...p.body,state:'observed',execution_eligible:false,
              live_orders_enabled:false,quality:{bars_used:20,requested_bars:20,missing_volume_bars:2,calendar_verified:true},
              engines:{technical:{state:'observed',rs_index:55},fundamentals:{state:'not_applicable',reason:'requires_other_evidence'}},
              signal:{state:'observed_condition',authority:'read_only',condition,basis:'exact_closed_candles',candle_ms:labStoredRenderer.bars.at(-1).t}})));
             reply(b,'inside_prior_range');reply(a,'above_prior_range');
            }""")
            expect(chart.locator(".gb-chart-layers summary")).to_contain_text("15m · closed inside prior range")
            expect(chart.locator("[data-ai-reading]")).to_have_count(1)
            expect(chart.locator("[data-builder-signal], [data-actual-marker]")).to_have_count(0)
            chart.locator(".gb-chart-layers summary").click()
            expect(chart.locator(".gb-chart-layers")).to_contain_text("20/20 exact candles")
            expect(chart.locator(".gb-chart-layers")).to_contain_text("Fundamentals · not applicable")
            toggle.click()
            expect(chart.locator("[data-ai-reading]")).to_have_count(0)
            expect(chart.locator(".gb-chart-layers")).to_be_hidden()
            toggle.click()
            page.wait_for_function("() => window.chartResearchProof.pending.length===3")
            chart.get_by_role("button",name="Replay stored history").click()
            assert page.evaluate("window.chartResearchProof.pending[2].signal.aborted")
            expect(chart.locator(".gb-chart-layers")).to_be_hidden()
            page.evaluate("()=>{window.fetch=window.chartResearchProof.old;delete window.chartResearchProof;}")
            page.locator("#labExchange").select_option("NSE")
            page.locator("#labSymbol").fill("UNKNOWN")
            page.locator("#labForm button").click()
            expect(page.locator("#labStatus")).to_contain_text("catalog unavailable")
            expect(page.locator("#labChart")).to_be_empty()
            expect(page.locator("#brokerToken")).to_be_visible()
            fake="browser-fixture-token-not-real"
            page.locator("#brokerSelect").select_option(label="upstox · FIXTURE123")
            page.locator('#brokerToken [name=access_token]').fill(fake)
            page.locator('#brokerToken button').click()
            expect(page.locator("#brokers")).to_contain_text("Token stored")
            expect(page.locator('#brokerToken [name=access_token]')).to_have_value("")
            assert fake not in page.locator("body").inner_text()
            page.once("dialog",lambda d:d.accept())
            page.locator("#brokers article").filter(has_text="FIXTURE123").get_by_role("button",name="Remove token").click()
            expect(page.locator("#brokers")).to_contain_text("No token")
            page.locator("#tradingMode").select_option("live")
            live=page.locator("#tradingRuns article").filter(has_text="PRIVATE DIAGNOSTIC NAME")
            expect(live).to_be_visible()
            live.get_by_role("button",name="Execution Report",exact=True).click()
            timing=live.get_by_role("region",name="Live execution report")
            expect(timing).to_contain_text("Latest strategy review")
            expect(timing).to_contain_text("Run-level evidence, not linked to an order attempt.")
            expect(timing).to_contain_text("No strategy review recorded.")
            expect(timing).to_contain_text("Condition results and calculation inputs: not recorded in this report.")
            timing.get_by_text("Entry and exit attempts",exact=True).click()
            for label in ("Entry","Transport acknowledged","Broker partially filled","2 / 1 / 1"):
                expect(timing.get_by_role("cell",name=label,exact=True)).to_be_visible()
            expect(timing).to_contain_text("Transport failure cause, broker reason and per-attempt rule calculations: not recorded")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect(timing).to_contain_text("Where did the delay happen?")
            expect(timing).to_contain_text("32.000 ms")
            expect(timing).to_contain_text("Largest measured span: broker API + network + SDK")
            expect(timing).to_contain_text("GB reserve → claim 7 ms")
            expect(timing).to_contain_text("This does not identify an unmeasured root cause")
            expect(timing).to_contain_text("Unavailable: no stored decision quote")
            expect(timing).to_contain_text("NIFTYTIMING")
            expect(timing).to_contain_text("2026-12-03T04:00:00.070Z")
            live.get_by_role("button",name="Hide execution report",exact=True).click()
            expect(timing).to_be_hidden()
            # Presentation-only fixture for uncommon states, separate from the
            # authenticated PostgreSQL partial-fill receipt above.
            page.evaluate(r"""()=>{
              const host=document.createElement('section');host.id='executionPresentationFixture';
              document.querySelector('#tradingRuns').append(host);
              const scope='latest_run_review_not_attempt';
              const review=(classification,decision_code)=>({scope,state:'recorded',classification,decision_code,candidate_count:0});
              const attempts=[
                {symbol:'UNKNOWN',lifecycle:{phase:'entry',transport_state:'outcome_unknown',broker_state:'not_observed',requested_quantity:2}},
                {symbol:'REJECTED',lifecycle:{phase:'exit',transport_state:'acknowledged',broker_state:'rejected',
                  requested_quantity:2,provider_filled_quantity:0,provider_remaining_quantity:2,
                  target_tag:'T2',target_plan_quantity:3,target_source:'recorded_reservation'}}];
              dockExecutionDecisionReview(host,review('no_entry_candidate','awaiting_entry_signal'));
              dockExecutionDecisionReview(host,review('blocked','condition_source_requires_warmup'));
              dockExecutionDecisionReview(host,{scope,state:'evidence_changed',classification:'blocked',decision_code:'must_not_surface'});
              dockExecutionAttemptEvidence(host,attempts);
            }""")
            fixture=page.locator("#executionPresentationFixture")
            expect(fixture).to_contain_text("No entry candidate recorded; this does not show which conditions passed or failed")
            expect(fixture).to_contain_text("Blocked: condition source requires warmup")
            expect(fixture).to_contain_text("Run evidence changed after the last review.")
            expect(fixture).not_to_contain_text("must not surface")
            fixture.get_by_text("Entry and exit attempts",exact=True).click()
            for symbol,labels in (("UNKNOWN",("Transport outcome unknown","Broker state not observed")),
                                  ("REJECTED",("Transport acknowledged","Broker rejected","2 / 0 / 2","T2 · plan 3 units"))):
                row=fixture.get_by_role("row").filter(has_text=symbol)
                for label in labels:expect(row.get_by_role("cell",name=label,exact=True)).to_be_visible()
            expect(fixture.get_by_role("row").filter(has_text="UNKNOWN")).not_to_contain_text("Broker rejected")
            page.evaluate("document.getElementById('executionPresentationFixture').remove()")
            def share_dialog(d):
                if d.type=="prompt":d.accept("bob")
                else:d.accept()
            page.on("dialog",share_dialog)
            live.get_by_role("button",name="Share run").click()
            expect(page.locator("#runShareStatus")).to_contain_text("Run code for bob")
            run_code=page.locator("#runShareStatus span").first.inner_text().split(": ")[1]
            assert len(run_code)==32 and run_code.isdigit()
            page.remove_listener("dialog",share_dialog)
            page.locator("#holdings").get_by_role("button",name="NSE BROWSER",exact=True).click()
            page.locator("#instrumentSell").click()
            expect(page.locator("#orderTicket")).to_be_visible()
            # Session cancellation closes and clears a modal even when normal
            # pointer access to the underlying page is correctly inert.
            page.evaluate("()=>$('logout').click()")
            expect(page.locator("#auth")).to_be_visible(timeout=10000)
            expect(page.locator("#orderTicket")).to_be_hidden()
            expect(page.locator("#ticketTitle")).to_be_empty()
            expect(page.locator("#ticketAccount option")).to_have_count(0)
            expect(page.locator("#gbPanel")).to_be_hidden()
            expect(page.locator("#gbResult")).to_be_empty()
            expect(page.locator("#deskQuick")).to_be_hidden()
            expect(page.locator("#deskQuickActions button")).to_have_count(0)
            login("bob")
            expect(page.locator("#brokers")).to_have_text("No assigned account",timeout=15000)
            pane,bob_prefs=_notification_preferences(page)
            assert bob_prefs["quiet_hours"] is None
            expect(pane.get_by_role("checkbox",name="market")).to_be_checked()
            expect(pane.locator("#quietStart")).to_have_value("")
            expect(pane.locator("#quietEnd")).to_have_value("")
            expect(pane.locator("#announceForm")).to_be_hidden()
            expect(page.locator("#notificationItems")).not_to_contain_text("Strategy checkpoint: interrupted")
            assert "BROWSER" not in page.locator("#holdings").inner_text()
            assert "BROWSER" not in page.locator("#watchlist").inner_text()
            expect(page.locator("#holdingSave")).to_be_enabled()
            expect(page.locator("#holdingCancel")).to_be_hidden()
            expect(page.locator("#holdings")).not_to_have_attribute("aria-busy","true")
            expect(page.locator("#admin")).to_be_hidden()
            expect(page.locator("#runShareStatus")).not_to_contain_text(run_code)
            page.locator("#runDiagnostics summary").click()
            page.locator("#runShareCode").fill(run_code)
            page.locator("#runShareImport button").click()
            expect(page.locator("#runShareDetail")).to_contain_text("Read-only run")
            expect(page.locator("#runShareDetail")).to_contain_text("Strategy settings private")
            expect(page.locator("#runShareDetail button")).to_have_count(1)
            assert "PRIVATE DIAGNOSTIC NAME" not in page.locator("#runShareDetail").inner_text()
            expect(page.locator("#libraryItems")).not_to_contain_text("BROWSER STRATEGY")
            page.locator("#libraryCode").fill(code)
            page.locator("#libraryImport button").click()
            imported=page.locator("#libraryItems article").filter(has_text="BROWSER STRATEGY")
            expect(imported).to_contain_text("Private")
            assert code not in imported.inner_text()
            imported.get_by_role("button",name="Load settings").click()
            expect(page.locator("#libraryName")).to_have_value("BROWSER STRATEGY")
            assert json.loads(page.locator("#librarySettings").input_value())==configuration
            expect(page.locator("#tradingTemplate")).to_contain_text("BROWSER STRATEGY")
            page.once("dialog",lambda d:d.accept())
            imported.get_by_role("button",name="Archive strategy").click()
            expect(imported).to_have_count(0)
            expect(page.locator("#tradingTemplate")).not_to_contain_text("BROWSER STRATEGY")
            expect(page.locator("#libraryStatus")).to_contain_text("Strategy archived")
            logout()
            expect(page.locator("#librarySettings")).to_have_value("")
            expect(page.locator("#libraryItems")).to_be_empty()
            expect(page.locator("#runShareDetail")).to_be_empty()
            expect(page.locator("#runShareCode")).to_have_value("")
            admin_reads=[]
            page.on("request", lambda request: admin_reads.append(request.url)
                    if "/api/admin/" in request.url else None)
            login("owner")
            expect(page.locator("#login button")).to_be_enabled(timeout=15000)
            expect(page.locator("#workspace h2").first).to_have_text("Trading workspace")
            expect(page.locator("#deskNavigation a").first).to_have_text("Trading")
            expect(page.locator('#deskNavigation a[href^="#"]')).to_have_count(11)
            expect(page.locator('#deskNavigation a[href="/strategy-builder"]')).to_have_count(1)
            expect(page.locator("#deskNavigation #deskAdminOpen")).to_have_count(0)
            expect(page.locator("#admin")).to_be_hidden()
            expect(page.locator("#deskAdminOpen")).to_be_hidden()
            expect(page.locator("#deskSettings[open]")).to_have_count(0)
            assert not admin_reads, admin_reads
            settings.click()
            expect(page.locator("#admin")).to_be_hidden()
            expect(page.locator("#deskSettings #deskAdminOpen")).to_be_visible()
            assert not admin_reads, admin_reads
            # The earlier offline acceptance checks real stale detection and
            # then records these synthetic healthy probes. Long preceding
            # browser scenarios can legitimately age them beyond the product
            # freshness window; inject a new synthetic observation now via
            # the normal recorder, not a relaxed product clock or predicate.
            from gb_backend.reliability.guardian import CHECKS,record_cycle
            record_cycle(pools["identity"],{k:dict(state="healthy",evidence={"interval_seconds":30}) for k in CHECKS})
            page.locator("#deskAdminOpen").click()
            expect(page.locator("#deskSettings #admin")).to_be_visible()
            page.locator("#deskAdminClose").click()
            expect(page.locator("#admin")).to_be_hidden()
            expect(page.locator("#deskAdminOpen")).to_be_focused()
            page.locator("#deskAdminOpen").click()
            expect(page.locator("#admin")).to_be_visible()
            settings.click()
            expect(page.locator("#admin")).to_have_attribute("hidden","")
            settings.click()
            expect(page.locator("#admin")).to_be_hidden()
            page.locator("#deskAdminOpen").click()
            expect(page.locator("#admin")).to_be_visible()
            audit=page.evaluate("async()=>await api('/api/admin/gb-ai/blind-research',{before:null})")
            assert audit["state"]=="owner_audit" and audit["items"]==[]
            locked=page.evaluate("""async()=>await api('/api/workspace/gb-ai/blind-lock',
                {context:{exchange:'NSE',symbol:'FIXTUREA'},through_day:'2026-01-06'})""")
            assert locked["as_of"]=="2026-01-06" and len(locked["evidence_sha256"])==64
            revealed=page.evaluate("""async id=>{try{await api('/api/workspace/gb-ai/blind-reveal',
                {receipt_id:id,through_day:'2026-01-07'});return 'unexpected_result';}
                catch(e){return e.message;}}""",locked["receipt_id"])
            assert revealed=="no_new_blind_observation"
            page.locator("#gbBlindAudit").click()
            expect(page.locator("#gbBlindAuditRows")).to_contain_text(locked["evidence_sha256"])
            audit=page.evaluate("async()=>await api('/api/admin/gb-ai/blind-research',{before:null})")
            assert len(audit['items'])==1 and audit['items'][0]['event']=='blind_lock'
            assert audit['items'][0]['summary']['digest']==locked["evidence_sha256"]
            expect(page.locator("#guardianStatus")).to_contain_text("Observer: observed")
            expect(page.locator("#guardianChecks article")).to_have_count(9)
            expect(page.locator("#guardianChecks")).to_contain_text("Prepared research math")
            expect(page.locator("#guardianHistory article")).to_have_count(3)
            expect(page.locator("#guardianReports")).to_contain_text("Delivered")
            expect(page.locator("#guardianIncidents")).to_contain_text("Recovered")
            expect(page.locator("#guardianIncidents")).to_contain_text("Acknowledged")
            expect(page.locator("#guardianIncidents")).to_contain_text("Assigned to alice")
            expect(page.locator("#guardianIncidents")).to_contain_text("Admin workflow closed")
            expect(page.locator("#guardianActions")).to_contain_text("owner · resolve")
            page.get_by_role("button",name="Enable restart worker",exact=True).click()
            expect(page.get_by_role("button",name="Disable restart worker",exact=True)).to_be_visible()
            page.get_by_role("button",name="Disable restart worker",exact=True).click()
            expect(page.get_by_role("button",name="Enable restart worker",exact=True)).to_be_visible()

            expect(page.locator("#notificationItems")).to_contain_text("System observation: disk critical")
            pane,owner_prefs=_notification_preferences(page)
            assert owner_prefs["quiet_hours"] is None
            form=pane.locator("#announceForm")
            expect(form).to_be_visible()
            announcement="DISPOSABLE CI NOTIFICATION RECEIPT"
            form.locator("[name=message]").fill(announcement)
            form.locator("[name=severity]").select_option("warning")
            form.locator("[name=hours]").fill("1")
            form.get_by_role("button",name="Publish announcement").click()
            published=pane.locator("#announcementItems article").filter(has_text=announcement)
            expect(published).to_contain_text("WARNING")
            published.get_by_role("button",name="Withdraw").click()
            expect(published).to_have_count(0)
            expect(pane.locator("#announcementItems")).not_to_contain_text("UNAUTHORIZED BROWSER FIXTURE")
            page.get_by_role("link",name="Trading",exact=True).click()
            expect(page.locator("#tradingTemplate option")).to_have_count(2)
            expect(page.locator("#tradingStartStatus")).to_contain_text("warm-up source not configured")
            expect(page.locator("#tradingStart")).to_be_disabled()
            # Match every persisted owner Paper run from the authenticated API,
            # including the extra independently recovered Guardian fixture.
            # Never hide, duplicate, or blindly count an obsolete fixture set.
            paper_rows=page.evaluate("""async()=>{const r=await fetch('/api/workspace/trading/runs',{credentials:'same-origin',cache:'no-store'});
                if(!r.ok)throw Error('Unable to read owner Paper runs');return (await r.json()).items.filter(x=>x.execution_mode==='paper');}""")
            guarded=[r for r in paper_rows if r["name"]=="GUARDIAN-CHECKPOINT-FIXTURE"]
            assert len(guarded)==1 and guarded[0]["status"]=="stopped"
            expect(page.locator("#tradingRuns").get_by_role("button",name="Show Trades on Chart")).to_have_count(len(paper_rows))
            visible_ids=page.locator("#tradingRuns article[data-run-id]").evaluate_all("rows=>rows.map(x=>x.dataset.runId)")
            assert sorted(visible_ids)==sorted(r["run_id"] for r in paper_rows)
            expect(page.locator('#tradingRuns article[data-run-id="'+guarded[0]["run_id"]+'"]')).to_contain_text("stopped")
            expect(page.locator("#tradingStatus")).to_contain_text("0 / 4 active Paper checkpoints")
            for index in range(4):
                expect(page.locator("#tradingRuns article").filter(has_text="CONCURRENT-"+str(index))).to_contain_text("stopped")
            expect(page.locator("#tradingRuns article").filter(has_text="BASKET-FIXTURE")).to_contain_text("done")
            expect(page.locator("#tradingRuns article").filter(has_text="EXECUTION-FIXTURE")).to_contain_text("done")
            expect(page.locator("#tradingRuns article").filter(has_text="RISK-FIXTURE")).to_contain_text("interrupted")
            expect(page.locator("#tradingRuns article").filter(has_text="STOP-FIXTURE")).to_contain_text("stopped")
            expect(page.locator("#tradingRuns").get_by_role("button",name="Stop strategy")).to_have_count(0)
            page.locator("#tradingRuns article").filter(has_text="CHART-FIXTURE").get_by_role("button",name="Show Trades on Chart").click()
            expect(page.locator("#instrumentAdvanced")).to_be_visible()
            expect(page.locator("#advancedRunStatus")).to_contain_text("Paper model")
            expect(page.locator("#advancedRunChart [data-candle]")).to_have_count(2)
            expect(page.locator("#advancedTradeActions")).to_be_hidden()
            expect(page.locator("#advancedRunMarkers")).to_contain_text("No saved trade markers")
            # Inject only modeled fills; the signed-in run, route and candles
            # still come from the PostgreSQL integration fixture.
            def open_payoff_fixture(route):
                response=route.fetch()
                data=response.json()
                from datetime import date,timedelta
                expiry=(date(1970,1,1)+timedelta(days=data["observed_minute"]//1440+7)).isoformat()
                data["observed_minute"]=data["bars"][-1]["start_ms"]//60000+331
                data["execution_evidence"]={"source":"paper_model_ledger","committed_orders":2,
                    "open_legs":[dict(act="BUY",opt="CE",strike=24000,expiry=expiry,
                                      lot_size=65,qty=65,premium=100.5)]}
                data["marker_source"]="paper_model_ledger"
                data["markers"]=[dict(kind="entry",time_ms=data["bars"][-1]["start_ms"],
                    source="paper_model_ledger",quantity=65,premium=100.5,contract_label="FIXTURE CE")]
                route.fulfill(response=response,json=data)
            page.route("**/api/workspace/trading/chart",open_payoff_fixture)
            page.locator("#advancedRunRefresh").click()
            expect(page.locator("#advancedRunChart [data-candle]")).to_have_count(2)
            expect(page.locator("#advancedRunChart [data-model-marker]")).to_have_count(1)
            expect(page.locator("#advancedRunChart [data-actual-marker]")).to_have_count(0)
            expect(page.locator("#advancedRunMarkers")).to_contain_text("Open Paper position payoff")
            expect(page.locator("#advancedRunMarkers canvas")).to_have_count(2)
            expect(page.locator("#advancedRunMarkers")).to_contain_text("1 / 65")
            page.unroute("**/api/workspace/trading/chart",open_payoff_fixture)
            page.locator("#advancedBack").click()
            expect(page.locator("#advancedRunChart")).to_be_empty()
            expect(page.locator("#chartStatus")).to_have_text("No configured Groww account")
            assert page.evaluate("""() => {
              const snapshot={state:'receiving',execution_eligible:false,instrument:['NSE','CASH','1'],
                interval_seconds:60,mode:'diagnostic',chart:{generation:1,execution_eligible:false,closed:[]}};
              const good=chartFrameResult({kind:'snapshot',result:snapshot},null);
              const patched=chartFrameResult({kind:'current',chart:{generation:1,execution_eligible:false}},good);
              if(patched.chart.closed!==good.chart.closed)return false;
              try {
                chartFrameResult({kind:'snapshot',result:{...good,instrument:['NSE','CASH','2']}},good);
                return false;
              } catch(error) { return error.message==='Chart identity changed'; }
            }"""), "Chart scope must not switch inside an existing authorized read"
            page.locator("#tradingMode").select_option("live")
            # A loading status also says Live is disabled. Wait for the fresh
            # templates and run list before selecting a route for the fixture.
            expect(page.locator("#tradingStatus")).to_contain_text("read-only observations")
            expect(page.locator("#tradingRefresh")).to_be_enabled()
            expect(page.locator("#tradingRuns")).to_be_empty()
            expect(page.locator("#tradingStartPanel")).to_be_visible()
            expect(page.locator("#paperFeedCheck")).to_be_visible()
            expect(page.locator("#tradingTemplate option")).to_have_count(2)
            expect(page.locator("#tradingStart")).to_be_disabled()
            expect(page.locator("#tradingStart")).to_contain_text("Start Live strategy")
            # Actual run endpoint and PostgreSQL scope are tested separately;
            # this is only a synthetic renderer fixture for the Live view.
            fixture_run="00000000-0000-4000-8000-000000000001"
            fixture_data="00000000-0000-4000-8000-000000000002"
            fixture_execution="00000000-0000-4000-8000-000000000003"
            def live_runs_fixture(route):
                route.fulfill(json={"items":[dict(run_id=fixture_run,instrument="N50",
                    name="ACTUAL-RENDERER-FIXTURE",execution_mode="live",status="interrupted",
                    version=1,stop_requested=True,recovery_candidate=False)],"truncated":False,
                    "live_orders_enabled":False})
            fixture_attempt="00000000-0000-4000-8000-000000000004"
            pending=[fixture_attempt]
            def live_reconcile_fixture(route):
                assert route.request.post_data_json=={"run_id":fixture_run,"attempt_id":fixture_attempt}
                pending.clear()
                route.fulfill(json=dict(run_id=fixture_run,attempt_id=fixture_attempt,
                    state="open",pending_bindings=[],execution_mode="live",
                    source="live_run_broker_evidence",execution_eligible=False,live_orders_enabled=False))
            chart_observe_phase=[False]
            def live_chart_fixture(route):
                assert route.request.post_data_json=={"run_id":fixture_run}
                attempt=dict(binding_id=fixture_attempt,event_index=1,requested_quantity=2,
                    state="unobserved",filled_quantity=None,unfilled_requested_quantity=None,
                    filled_notional=None,average_fill_price=None,observation_version=None,terminal=False)
                if not pending:
                    attempt.update(state="cancelled",filled_quantity=1,unfilled_requested_quantity=1,
                        filled_notional="110",average_fill_price="110",observation_version=1,terminal=True)
                route.fulfill(json=dict(run_id=fixture_run,instrument="N50",execution_mode="live",
                    checkpoint_status="interrupted",version=1,live_orders_enabled=False,bars=[],
                    observation_only=chart_observe_phase[0],
                    chart_spot_available=not chart_observe_phase[0],
                    chart_spot=None if chart_observe_phase[0] else dict(exchange="NSE",segment="CASH",exchange_token="26000"),
                    route_binding=dict(source_role="primary",data_account_id=fixture_data,
                                       execution_account_id=fixture_execution,providers={"data_account_id":"groww"}),
                    execution_evidence=dict(source="live_run_broker_evidence",run_id=fixture_run,
                        account_id=fixture_execution,execution_mode="live",live_orders_enabled=False,
                        session_day="2026-12-03",recorded_attempts=2,pending_bindings=pending,state="awaiting_reconciliation" if pending else "open",realized_gross="0" if pending else "11",
                        legs=[dict(contract=dict(symbol="NIFTYTEST"),entry_quantity=2,
                                   remaining_quantity=2 if pending else 1,
                                   state="awaiting_reconciliation" if pending else "open",
                                   exit_attempts=[attempt])]),
                    markers=[dict(id="actual-fixture",kind="entry",time_ms=1796272200000,
                                  contract_label="BUY NIFTYTEST",quantity=2,premium="99",
                                  source="groww_order_trade_observation")],markers_truncated=False))
            page.route("**/api/workspace/trading/runs",live_runs_fixture)
            page.route("**/api/workspace/trading/chart",live_chart_fixture)
            observe=page.get_by_role("button",name="Observe strategy (read-only)",exact=True)
            expect(observe).to_be_visible()
            expect(observe).to_be_disabled()
            observe_calls=[]
            trading_requests=[]
            def record_trading_request(req):
                if req.method=="POST" and "/api/workspace/trading/" in req.url:
                    trading_requests.append(req.url.split("/api/workspace/trading/")[-1])
            def observe_fixture(route):
                observe_calls.append(route.request.post_data_json)
                route.fulfill(json=dict(run_id=fixture_run,execution_mode="live",observation_only=True,
                                        execution_eligible=False,live_orders_enabled=False))
            page.on("request",record_trading_request)
            page.route("**/api/workspace/trading/observe",observe_fixture)
            scoped=page.evaluate("""id=>{const t=tradingTemplates.find(t=>t.instrument==='N50');
              if(!t)throw Error('No fixture strategy');
              $('tradingTemplate').value=String(tradingTemplates.indexOf(t)+1);
              paperFeedSelection={id,routing_revision:1};updateTradingStart();
              return {source_id:t.source_id,strategy_id:t.strategy_id,snapshot_hash:t.snapshot_hash,
               route:paperFeedSelection,confirm_observation:true};}""",fixture_data)
            expect(observe).to_be_enabled()
            expect(page.locator("#tradingStart")).to_be_disabled()
            assert not observe_calls and not trading_requests
            readiness=page.get_by_role("button",name="Check Live readiness",exact=True)
            expect(readiness).to_be_enabled()
            readiness_calls=[]
            def readiness_fixture(route):
                request=route.request.post_data_json
                readiness_calls.append(request)
                route.fulfill(json=dict(strategy_id=request["strategy_id"],snapshot_hash=request["snapshot_hash"],
                    state="blocked",blockers=["live_mutations_disabled","live_execution_provider_unsupported"],
                    broker_sampled=False,live_orders_enabled=False,execution_eligible=False))
            page.route("**/api/workspace/trading/live-preflight",readiness_fixture)
            readiness.click()
            expect(page.locator("#tradingLiveReadinessStatus")).to_contain_text("no active certified dispatch adapter")
            expect(page.locator("#tradingStart")).to_be_disabled()
            assert readiness_calls==[{k:v for k,v in scoped.items() if k!="confirm_observation"}]
            assert trading_requests==["live-preflight"],trading_requests
            trading_requests.clear()
            page.unroute("**/api/workspace/trading/live-preflight",readiness_fixture)
            chart_observe_phase[0]=True
            observe.click()
            expect(page.locator("#advancedRunStatus")).to_contain_text("Observe only")
            expect(page.locator("#runStreamStart")).to_be_enabled()
            assert observe_calls==[scoped]
            assert trading_requests==["observe","chart"],trading_requests
            assert page.locator("#advancedRunChart [data-candle]").count()==0
            def chart_observe_stream(route):
                assert route.request.post_data_json=={"run_id":fixture_run}
                base=dict(run_id=fixture_run,data_account_id=fixture_data,live_orders_enabled=False,execution_eligible=False)
                if route.request.url.endswith("/start"):
                    route.fulfill(json=dict(base,started=True,instrument=["NSE","CASH","26000"],interval_seconds=60))
                else:
                    minute=1796272200000
                    route.fulfill(json=dict(base,state="stopped",execution_mode="live",execution_account_id=fixture_execution,
                        marker_source="groww_order_trade_observation",markers=[],run_checkpoint=True,interval_seconds=60,
                        instrument=["NSE","CASH","26000"],chart=dict(generation=1,current=None,
                            closed=[dict(start_ms=minute,open=25,high=26,low=24,close=26)])))
            page.route("**/api/workspace/trading/stream/*",chart_observe_stream)
            page.locator("#runStreamStart").click()
            expect(page.locator("#runStreamChart [data-candle]")).to_have_count(1)
            assert trading_requests==["observe","chart","stream/start","stream/read"],trading_requests
            page.unroute("**/api/workspace/trading/stream/*",chart_observe_stream)
            chart_observe_phase[0]=False
            page.remove_listener("request",record_trading_request)
            page.unroute("**/api/workspace/trading/observe",observe_fixture)
            page.locator("#advancedBack").click()
            page.evaluate("()=>{paperFeedSelection=null;$('tradingTemplate').value='';updateTradingStart();}")
            page.locator("#tradingRefresh").click()
            expect(page.locator("#tradingRuns")).to_contain_text("ACTUAL-RENDERER-FIXTURE")
            page.locator("#tradingRuns").get_by_role("button",name="Show Trades on Chart").click()
            expect(page.locator("#advancedRunStatus")).to_contain_text("Live run")
            expect(page.locator("#advancedRunStatus")).to_contain_text(fixture_execution)
            expect(page.locator("#advancedRunMarkers")).to_contain_text("Actual fill premium ₹99")
            expect(page.locator("#advancedRunMarkers")).to_contain_text("Remaining 2")
            exit_evidence=page.get_by_role("list",name="Exit attempts for NIFTYTEST")
            expect(exit_evidence).to_contain_text("Awaiting broker observation")
            expect(exit_evidence).to_contain_text("Filled Unknown")
            expect(exit_evidence.locator("progress")).to_have_count(0)
            expect(page.locator("#advancedRunChart")).to_contain_text("overlay exact run fills")
            expect(page.locator("#runStreamPanel")).to_be_visible()
            marker_ms=1796272200000
            candle_ms=marker_ms//60000*60000
            def live_history_fixture(route):
                assert route.request.post_data_json=={"run_id":fixture_run}
                route.fulfill(json=dict(run_id=fixture_run,data_account_id=fixture_data,
                    execution_account_id=fixture_execution,execution_mode="live",session_day="2026-12-03",
                    live_orders_enabled=False,source="groww_completed_minute_history",
                    marker_source="groww_order_trade_observation",run_checkpoint=True,
                    instrument=["NSE","CASH","26000"],interval_seconds=60,
                    continuity_verified=False,expected_minutes=375,missing_minutes=374,matched_markers=1,
                    builder_signals=dict(state="observed",source="builder_closed_bar_review",execution_eligible=False,
                        events=[dict(kind="entry_rule",time_ms=candle_ms,bar_close_ms=candle_ms+60000,
                            interval_seconds=60,case_index=0)]),
                    exit_review=dict(source="confirmed_run_exit_review",run_id=fixture_run,account_id=fixture_execution,
                        session_day="2026-12-03",reviewed_at="2026-12-03T10:05:00+05:30",state="exit_signal_review",
                        execution_eligible=False,live_orders_enabled=False,reason="T1",historical_trigger=True,
                        condition_evidence="completed_session_bars",
                        candidates=[dict(leg_id="call",symbol="NIFTYTEST",side="sell",quantity=1,target_tag="T1",target_quantity=1)]),
                    basket_valuation=dict(source="groww_completed_minute_history",state="marked",run_id=fixture_run,account_id=fixture_execution,
                        fees_included=False,anchor_ms=candle_ms+60000,gross="22",realized="0",unrealized="22",
                        legs=[dict(leg_id="call",symbol="NIFTYTEST",quantity=2,close="110",unrealized="22")]),
                    payoff_basis=dict(source="confirmed_run_fill_basis",run_id=fixture_run,account_id=fixture_execution,
                        session_day="2026-12-03",fees_included=False,execution_eligible=False,live_orders_enabled=False,
                        state="scenario_available",spot=24001,anchor_ms=candle_ms+60000,assumed_iv_pct=20,assumed_rate=.07,
                        legs=[dict(leg_id="call",act="BUY",opt="CE",strike="25000",expiry="2026-12-10",qty=2,lot_size=65,premium="99",T_days=7)]),
                    chart=dict(generation="history",closed=[dict(start_ms=candle_ms,open=24000,high=24002,low=23999,close=24001)],current=None),
                    markers=[dict(kind="entry",time_ms=candle_ms+12000,source="groww_order_trade_observation",
                                  contract_label="BUY NIFTYTEST",quantity=2,premium="99")]))
            page.route("**/api/workspace/trading/history",live_history_fixture)
            page.get_by_role("button",name="Load session history").click()
            expect(page.locator("#advancedRunChart")).to_contain_text("Missing 374")
            expect(page.locator("#advancedRunChart [data-actual-marker]")).to_have_count(1)
            expect(page.locator("#advancedRunChart [data-model-marker]")).to_have_count(0)
            history_chart=page.locator("#advancedRunChart")
            expect(history_chart.locator("[data-builder-signal] title")).to_contain_text("Builder entry rule")
            history_chart.get_by_role("combobox",name="Live run chart timeframe").select_option("300")
            expect(history_chart.locator("[data-builder-signal]")).to_have_count(0)
            expect(history_chart.locator("[data-actual-marker]")).to_have_count(1)
            history_chart.get_by_role("combobox",name="Live run chart timeframe").select_option("60")
            expect(history_chart.locator("[data-builder-signal]")).to_have_count(1)
            expect(page.locator("#advancedRunChart")).to_contain_text("Actual-fill position payoff")
            expect(page.locator("#advancedRunChart")).to_contain_text("Confirmed-fill exit review")
            expect(page.locator("#advancedRunChart")).to_contain_text("Condition evidence: complete same-session bars")
            expect(page.get_by_role("list",name="Reviewed residual exits")).to_contain_text("SELL NIFTYTEST")
            expect(page.locator("#advancedRunChart")).to_contain_text("1 of 1 legs use IV implied by the option close")
            expect(page.locator(".basket-totals dd").first).to_have_text("₹22")
            expect(page.get_by_role("list",name="Open P&L by contract")).to_contain_text("NIFTYTEST")
            expect(page.locator("#advancedRunChart canvas")).to_have_count(2)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Run payoff expands mobile page width"
            for width in (360,390,1366):
                page.set_viewport_size({"width":width,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator(".basket-track i").evaluate("e=>e.style.width")=="50%"
            page.emulate_media(reduced_motion="reduce")
            assert page.locator(".basket-track i").evaluate("e=>getComputedStyle(e).animationName")=="none"
            page.emulate_media(reduced_motion="no-preference")
            page.set_viewport_size({"width":390,"height":844})
            page.unroute("**/api/workspace/trading/history",live_history_fixture)
            def live_stream_fixture(route):
                action=route.request.url.rsplit("/",1)[-1]
                assert route.request.post_data_json=={"run_id":fixture_run}
                result=dict(run_id=fixture_run,data_account_id=fixture_data,live_orders_enabled=False)
                if action=="start":result.update(started=True)
                elif action=="stop":result.update(stopped=True)
                else:result.update(state="stopped",execution_mode="live",execution_account_id=fixture_execution,
                    marker_source="groww_order_trade_observation",run_checkpoint=True,
                    instrument=["NSE","CASH","26000"],interval_seconds=60,
                    chart=dict(generation=1,closed=[dict(start_ms=candle_ms,open=24000,high=24002,low=23999,close=24001)],current=None),
                    markers=[dict(kind="entry",time_ms=marker_ms+12000,source="groww_order_trade_observation",
                                  contract_label="BUY NIFTYTEST",quantity=2,premium="99"),
                             dict(kind="entry",time_ms=marker_ms,source="paper_model",quantity=9,premium=100)])
                # The authenticated live UI must fail closed on a simulated marker.
                route.fulfill(json=result)
            def valid_live_stream(route):
                action=route.request.url.rsplit("/",1)[-1]
                result=dict(run_id=fixture_run,data_account_id=fixture_data,live_orders_enabled=False)
                if action=="start":result.update(started=True)
                elif action=="stop":result.update(stopped=True)
                else:result.update(state="stopped",execution_mode="live",execution_account_id=fixture_execution,
                    marker_source="groww_order_trade_observation",run_checkpoint=True,
                    instrument=["NSE","CASH","26000"],interval_seconds=60,
                    chart=dict(generation=1,closed=[dict(start_ms=candle_ms,open=24000,high=24002,low=23999,close=24001)],current=None),
                    markers=[dict(kind="entry",time_ms=candle_ms+12000,source="groww_order_trade_observation",
                                  contract_label="BUY NIFTYTEST",quantity=2,premium="99")])
                route.fulfill(json=result)
            page.route("**/api/workspace/trading/stream/*",live_stream_fixture)
            page.locator("#runStreamStart").click()
            expect(page.locator("#runStreamStatus")).to_contain_text("Unexpected actual run stream scope")
            page.unroute("**/api/workspace/trading/stream/*",live_stream_fixture)
            page.route("**/api/workspace/trading/stream/*",valid_live_stream)
            page.locator("#runStreamStart").click()
            expect(page.locator("#runStreamChart [data-actual-marker]")).to_have_count(1)
            expect(page.locator("#runStreamChart [data-model-marker]")).to_have_count(0)
            expect(page.locator("#runStreamChart [data-actual-marker] title")).to_contain_text("Actual broker fill")
            run_chart = page.locator("#runStreamChart")
            style=run_chart.get_by_role("combobox",name="Chart style")
            expect(style).to_be_visible()
            assert style.evaluate("(s)=>Array.from(s.options).map(x=>x.text)")==[
                "Candlestick","Line","OHLC Bar","Heikin-Ashi"]
            expect(style).to_have_value("candlestick")
            raw_chart_info=run_chart.locator(".gb-chart-info").inner_text()
            for mode,shape in (("line","[data-close-line]"),("ohlc","[data-ohlc-bar]"),
                               ("heikin_ashi","[data-heikin-ashi]"),("candlestick","[data-candle]")):
                style.select_option(mode)
                expect(run_chart.locator(shape)).to_have_count(1)
                expect(run_chart.locator(".gb-chart-info")).to_have_text(raw_chart_info)
                expect(run_chart.locator("[data-actual-marker] title")).to_contain_text("Premium ₹99")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if mode=="heikin_ashi":
                    expect(run_chart.locator(".gb-chart-style-caption")).to_contain_text("Derived drawing only")
                    expect(run_chart.locator("[data-candle]")).to_have_count(0)
                else:expect(run_chart.locator(".gb-chart-style-caption")).to_be_hidden()
            expect(run_chart.locator(".gb-chart-layers")).to_contain_text("Builder strategy signals · unavailable")
            expect(run_chart.locator("[data-builder-signal]")).to_have_count(0)
            run_chart.get_by_role("button",name="Fills / model markers").click()
            expect(run_chart.locator("[data-actual-marker]")).to_have_count(0)
            run_chart.get_by_role("button",name="Fills / model markers").click()
            expect(run_chart.locator("[data-actual-marker]")).to_have_count(1)
            page.unroute("**/api/workspace/trading/stream/*",valid_live_stream)
            expect(page.locator("#advancedTradeActions")).to_be_hidden()
            page.route("**/api/workspace/trading/reconcile",live_reconcile_fixture)
            page.get_by_role("button",name="Reconcile selected order").click()
            expect(page.locator("#advancedRunMarkers")).to_contain_text("Pending reconciliation: 0")
            expect(page.locator("#advancedRunMarkers")).to_contain_text("Remaining 1")
            expect(exit_evidence).to_contain_text("Cancelled")
            expect(exit_evidence).to_contain_text("Requested 2 · Filled 1 · Unfilled 1")
            expect(exit_evidence).to_contain_text("Average fill ₹110")
            expect(exit_evidence).to_contain_text("Unfilled portion is no longer working.")
            assert exit_evidence.locator("progress").evaluate("e=>[e.value,e.max]")==[1,2]
            page.evaluate("""()=>{const host=document.createElement('div');host.id='targetEvidenceFixture';
              document.body.append(host);
              appendExitEvidence(host,{contract:{symbol:'TARGET-FIX'},exit_attempts:[{
                binding_id:'fixture-target',event_index:1,state:'filled',requested_quantity:1,
                filled_quantity:1,unfilled_requested_quantity:0,filled_notional:'110',average_fill_price:'110',
                observation_version:1,terminal:true,target_tag:'T1',target_quantity:1}],
                target_progress:{T1:{planned_quantity:1,confirmed_filled_quantity:1,
                  remaining_quantity:0,pending:false,complete:true}}});}""")
            expect(page.locator("#targetEvidenceFixture")).to_contain_text("Designated T1 · Confirmed 1/1")
            expect(page.locator("#targetEvidenceFixture")).to_contain_text("Exit 1 · Designated T1")
            page.evaluate("()=>document.getElementById('targetEvidenceFixture').remove()")
            for width in (360,390,1366):
                page.set_viewport_size({"width":width,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width":390,"height":844})
            expect(page.get_by_role("button",name="Reconcile selected order")).to_have_count(0)
            page.unroute("**/api/workspace/trading/reconcile",live_reconcile_fixture)
            page.locator("#advancedBack").click()
            page.unroute("**/api/workspace/trading/runs",live_runs_fixture)
            page.unroute("**/api/workspace/trading/chart",live_chart_fixture)
            page.locator("#tradingMode").select_option("paper")
            expect(page.locator("#chartForm")).to_be_hidden()
            assert page.locator("#chartInterval option").evaluate_all("(opts)=>opts.map(o=>o.value)")==["60","180","300","900","1800","3600"]
            # Synthetic broker renderer evidence: never contact an actual account.
            page.evaluate("""()=>{const sel=$('growwSelect');sel.append(new Option('GROWW-FIXTURE','g-fixture'));sel.value='g-fixture';
             const r={provider:'groww',account_id:'g-fixture',account_ucc_matched:true,observed_at:'fixture',complete:false,
              portfolio_totals:{holding_cost:{state:'reported',value:'200',rows:1},realised_cash:{state:'reported',value:'-10',rows:1},realised_fno:{state:'unavailable',value:null}},
              holdings_valuation:{exchange:'NSE',state:'complete_recent_quotes',covered:1,total:1,observed_at:'fixture',market_value:'250',unrealized_difference:'50',items:[{symbol:'HOLD-FIX',isin:'INE000A01001',state:'recent_at_snapshot',ltp:'125',broker_time:'fixture'}]},
              reports:{holdings:{ok:true,data:[{symbol:'HOLD-FIX',quantity:2,average_price:'100'}]},margin:{ok:true,data:{clear_cash:'1200'}},
              positions_cash:{ok:true,data:[{symbol:'CASH-FIX',quantity:1,realised_pnl:'-10'}]},positions_fno:{ok:false,error:'fixture_missing'}}};
             if(!renderBrokerPortfolio('groww',r,'g-fixture'))throw Error('fixture rejected');}""")
            expect(page.locator("#portfolioGroww")).to_contain_text("UCC matched")
            expect(page.locator("#portfolioGroww")).to_contain_text("₹1200")
            expect(page.locator("#portfolioGroww")).to_contain_text("₹200")
            expect(page.locator("#portfolioGroww")).to_contain_text("₹-10")
            expect(page.locator("#portfolioGroww")).to_contain_text("Reported F&O realised P&L")
            expect(page.locator("#portfolioGroww")).to_contain_text("Holding value: ₹250")
            expect(page.locator("#portfolioGroww")).to_contain_text("Illustrative unrealized difference: ₹50")
            page.locator("#portfolioGroww summary").filter(has_text="Individual quote evidence").click()
            expect(page.locator("#portfolioGroww")).to_contain_text("INE000A01001")
            expect(page.locator("#portfolioGroww")).to_contain_text("Partial report")
            expect(page.locator("#portfolioGroww")).to_contain_text("F&O positions · Unavailable")
            page.locator("#portfolioGroww summary").filter(has_text="Cash positions").click()
            expect(page.locator("#portfolioGroww")).to_contain_text("realised pnl: -10")
            page.evaluate("""()=>{if(renderBrokerPortfolio('groww',{provider:'groww',account_id:'wrong'},'g-fixture'))throw Error('cross-account report accepted');}""")
            expect(page.locator("#portfolioGroww")).not_to_contain_text("₹1200")
            page.evaluate("""()=>{const sel=$('kotakSelect');sel.append(new Option('KOTAK-FIXTURE','k-fixture'));sel.value='k-fixture';
             renderKotak({provider:'kotak',account_id:'k-fixture',observed_at:'fixture',complete:false,reports:{
              holdings:{ok:true,count:1,data:[{symbol:'K-FIX',quantity:1,market_value:'210'}]},limits:{ok:true,data:{Net:'500'}}}});}""")
            expect(page.locator("#portfolioKotak")).to_contain_text("Account identity not independently verified")
            expect(page.locator("#portfolioKotak")).to_contain_text("₹500")
            page.evaluate("clearKotakReport();clearGroww()")
            expect(page.locator("#portfolioKotak")).not_to_contain_text("₹500")
            # Exercise the actual read-only status renderer with synthetic renewal evidence.
            page.evaluate("""()=>renderKotak({complete:true,observed_at:'fixture',session_renewed:true,reports:{holdings:{ok:false},limits:{ok:false},positions:{ok:false},orders:{ok:false},trades:{ok:false}}})""")
            expect(page.locator("#kotakResult")).to_contain_text("Saved read-only session renewed")
            page.evaluate("""()=>renderKotak({complete:false,observed_at:'fixture',session_renewed:false,reports:{}})""")
            expect(page.locator("#kotakResult")).not_to_contain_text("Saved read-only session renewed")
            page.evaluate("document.getElementById('kotakResult').replaceChildren()")
            # Synthetic renderer fixture, never passed off as broker observations.
            page.evaluate("""()=>{const host=document.createElement('div');host.id='chartFixture';document.body.append(host);
              const c=new DeskCandleChart(host);const t=1796200020000;
              const bars=Array.from({length:100},(_,i)=>({start_ms:t+i*60000,open:String(100+i),high:String(105+i),low:String(98+i),close:String(102+i)}));
              host.fixtureChart=c;host.fixtureBars=bars;
              c.update({instrument:['NSE','CASH','2885'],interval_seconds:60,chart:{generation:1,closed:bars.slice(0,-1),current:bars.at(-1)}});}""")
            expect(page.locator("#chartFixture [data-candle]")).to_have_count(60)
            page.evaluate("""()=>{const host=$('chartFixture'),c=host.fixtureChart,bars=host.fixtureBars;
              host.fixtureSvg=c.svg;host.fixtureCandle=c.svg.querySelector('[data-candle="'+bars.at(-1).start_ms+'"]');
              const result=close=>({instrument:['NSE','CASH','2885'],interval_seconds:60,chart:{generation:1,closed:bars.slice(0,-1),current:{...bars.at(-1),close:String(close)}}});
              c.lastPaint=performance.now();c.update(result(200));const pending=c.paintTimer;
              c.update(result(203));if(pending===null||c.paintTimer!==pending)throw Error('observation paint not coalesced');
              if(!c.info.textContent.includes('C 201.00'))throw Error('paint occurred before throttle window');}""")
            expect(page.locator("#chartFixture .gb-chart-info")).to_contain_text("C 203.00")
            page.evaluate("""()=>{const host=$('chartFixture'),c=host.fixtureChart,bars=host.fixtureBars;
              if(c.svg!==host.fixtureSvg||c.svg.querySelector('[data-candle="'+bars.at(-1).start_ms+'"]')!==host.fixtureCandle)throw Error('chart or candle recreated');
              c.lastPaint=performance.now();c.update({instrument:['NSE','CASH','2885'],interval_seconds:60,chart:{generation:1,closed:bars.slice(0,-1),current:bars.at(-1)}});
              c.update({instrument:['NSE','CASH','2885'],interval_seconds:60,chart:null});
              if(c.paintTimer!==null||c.svg.querySelector('[data-candle]')||!c.info.textContent.includes('No recent observation'))throw Error('stale chart after invalid snapshot');
              c.update({instrument:['NSE','CASH','2885'],interval_seconds:60,chart:{generation:2,closed:bars.slice(0,-1),current:bars.at(-1)}});
              if(c.svg!==host.fixtureSvg||c.svg.querySelectorAll('[data-candle]').length!==60)throw Error('generation recovery did not paint immediately');}""")
            page.locator("#chartFixture").get_by_role("button",name="+",exact=True).click()
            expect(page.locator("#chartFixture [data-candle]")).to_have_count(46)
            page.locator("#chartFixture").get_by_role("button",name="←",exact=True).click()
            expect(page.locator("#chartFixture [data-candle]")).to_have_count(46)
            page.evaluate("""()=>{const c=$('chartFixture').fixtureChart,t=Date.UTC(2026,11,4,3,45);
              c.updateStoredMinutes({exchange:'INDEX',symbol:'N50',source:'fixture',timeframe:'intraday',live:false,execution_eligible:false,chart_minutes:[
                {start_ms:t,open:'100',high:'102',low:'99',close:'101',volume:'9007199254740993',session_start_ms:t,session_end_ms:t+120000,calendar_known:true},
                {start_ms:t+60000,open:'101',high:'105',low:'100',close:'104',volume:'2',session_start_ms:t,session_end_ms:t+120000,calendar_known:true},
                {start_ms:t+600000,open:'110',high:'112',low:'109',close:'111',volume:null,session_start_ms:t+600000,session_end_ms:t+720000,calendar_known:true}]});
              c.setTimeframe(300);if(c.bars.length!==2||c.bars[0].v!=='9007199254740995'||!c.bars[0].coverageComplete||c.bars[1].coverageComplete||c.bars[1].v!==null)throw Error('split-session volume or coverage');
              c.startReplay();if(c.bars.length!==1||c.bars[0].c!==101)throw Error('replay leaked future candle');
              c.moveReplay(1);if(c.bars[0].c!==104)throw Error('replay prefix missing');
              c.endReplay();if(c.bars.length!==2)throw Error('replay restore');
              c.setDrawings([{kind:'horizontal',anchors:[{time_ms:t,price:100}]}],{record:true});
              c.undoDrawing();if(c.drawings.length!==0)throw Error('undo failed');c.redoDrawing();if(c.drawings.length!==1)throw Error('redo failed');
            }""")
            with page.expect_download() as chart_png:
                page.locator("#chartFixture").get_by_role("button",name="Save chart PNG",exact=True).click()
            with open(chart_png.value.path(),"rb") as stream:
                assert stream.read(8)==bytes([137,80,78,71,13,10,26,10])
            page.evaluate("()=>{const h=$('chartFixture');h.fixtureChart.dispose();h.remove();}")
            # Exercise the actual local timeframe selector and shared renderer.
            page.evaluate("""()=>{const t=Date.UTC(2026,11,4,3,45),row=(minute,o,h,l,c)=>({start_ms:t+minute*60000,open:String(o),high:String(h),low:String(l),close:String(c)});
              const closed=[row(0,100,109,99,105),row(1,105,111,103,108),row(4,108,110,97,101)],current=row(10,101,104,100,103);
              const result={instrument:['NSE','CASH','2885'],interval_seconds:60,state:'receiving',chart:{generation:4,closed,current}};
              const before=window.fetch;let requests=0;window.fetch=(...args)=>{requests++;return before(...args);};
              try{
                $('chartInterval').value='60';drawChart(result);
                const c=chartRenderer,svg=c.svg;
                const change=value=>{$('chartInterval').value=String(value);$('chartInterval').dispatchEvent(new Event('change'));};
                change(300);
                if(c.bars.length!==2||c.bars[0].t!==t||c.bars[0].o!==100||c.bars[0].h!==111||c.bars[0].l!==97||c.bars[0].c!==101||c.bars[1].t!==t+600000)throw Error('incorrect OHLC or fabricated gap');
                change(3600);
                if(c.bars.length!==1||c.bars[0].t!==t||c.bars[0].c!==103)throw Error('nominal session alignment');
                change(180);if(c.bars.length!==3)throw Error('3 minute aggregation');
                change(1800);if(c.bars.length!==1)throw Error('30 minute aggregation');
                change(900);if(c.bars.length!==1)throw Error('15 minute aggregation');
                change(60);if(c.bars.length!==4||c.svg!==svg||requests!==0)throw Error('warm switch rebuilt chart or requested data');
                change(300);drawChart({...result,chart:{...result.chart,current:{...current,close:'104'}}});
                if(c.bars.at(-1).c!==104)throw Error('current minute revision was not aggregated');
                drawChart({...result,chart:null});if(c.masterMinutes!==null||c.setTimeframe(60)||c.bars.length)throw Error('stale cache retained');
                drawChart({...result,chart:{generation:5,closed:[],current}});if(c.masterMinutes.length!==1||c.bars.length!==1)throw Error('generation mix');
                drawChart({...result,interval_seconds:300,chart:{generation:6,closed:[],current}});
                if(c.masterMinutes!==null||c.setTimeframe(60))throw Error('legacy session invented minute data');
              }finally{window.fetch=before;clearChart();$('chartInterval').value='60';}
            }""")
            expect(page.locator("#chartStatus")).to_have_text("No configured Groww account",timeout=15000)
            expect(page.locator("#centralSharingForm")).to_be_visible(timeout=15000)
            expect(page.locator("#centralSharingStatus")).to_contain_text("Inactive",timeout=15000)
            expect(page.locator("#users")).to_contain_text("alice")
            expect(page.locator("#marketStatus")).to_contain_text("Stored observations: 268",timeout=15000)
            expect(page.locator("#marketStatus")).to_contain_text("Not live")
            expect(page.locator("#marketReferenceStatus")).to_contain_text("Reviewed reference archives")
            expect(page.locator("#marketReferenceStatus")).to_contain_text("Source scheduler health")
            expect(page.locator("#marketReferenceStatus")).to_contain_text("Recent archive synchronization receipts")
            # Retain only a fixture scheduler lock. The owner entry point
            # still uses the real HTTPS session, action API and pause gate.
            import fcntl as scheduler_fcntl
            from pathlib import Path as SchedulerPath
            from tempfile import TemporaryDirectory as SchedulerDirectory
            from types import SimpleNamespace as SchedulerNamespace
            from unittest.mock import patch as scheduler_patch
            with SchedulerDirectory() as scheduler_dir:
                fixture_home=SchedulerPath(scheduler_dir)
                with (fixture_home/".central_sync.lock").open("w") as fixture_lock:
                    def fake_scheduler(home):
                        assert home==fixture_home
                        scheduler_fcntl.flock(fixture_lock,scheduler_fcntl.LOCK_EX|scheduler_fcntl.LOCK_NB)
                        return True
                    with scheduler_patch("central_sync.HOME",fixture_home), scheduler_patch(
                            "gb_backend.database.market_inspector._run_scheduler",side_effect=fake_scheduler) as fixture_start, scheduler_patch(
                            "gb_backend.database.market_inspector.shutil",SchedulerNamespace(disk_usage=lambda _:SchedulerNamespace(free=9_000_000_000))):
                        page.get_by_role("button",name="Check scheduler state",exact=True).click()
                        expect(page.locator("#marketSchedulerStatus")).to_contain_text("Idle")
                        expect(page.get_by_role("button",name="Pause synchronization",exact=True)).to_be_disabled()
                        page.once("dialog",lambda dialog:dialog.accept())
                        page.get_by_role("button",name="Start synchronization",exact=True).click()
                        expect(page.locator("#marketSchedulerStatus")).to_contain_text("Start requested")
                        page.get_by_role("button",name="Pause synchronization",exact=True).click()
                        expect(page.locator("#marketSchedulerStatus")).to_contain_text("Pause requested")
                        assert (fixture_home/".central_sync.pause").is_file()
                        page.once("dialog",lambda dialog:dialog.accept())
                        page.get_by_role("button",name="Resume synchronization",exact=True).click()
                        expect(page.locator("#marketSchedulerStatus")).to_contain_text("Resume requested")
                        assert not (fixture_home/".central_sync.pause").exists()
                        fixture_start.assert_called_once_with(fixture_home)

            page.locator("#marketInspectFirst").fill("2026-11-26")
            page.locator("#marketInspectLast").fill("2026-11-28")
            page.locator("#marketInspectForm").get_by_label("NIFTY 50",exact=True).check()
            page.locator("#marketInspectForm").get_by_label("BANK NIFTY",exact=True).check()
            page.get_by_role("button",name="Inspect selected data",exact=True).click()
            expect(page.locator("#marketInspectResult")).to_contain_text("grid_observed")
            expect(page.locator("#marketInspectResult")).to_contain_text("09:15–09:16")
            expect(page.locator("#marketInspectResult")).to_contain_text("calendar_unknown")
            expect(page.locator("#marketInspectResult")).to_contain_text("unexpected_observation")
            with page.expect_download() as market_export:
                page.locator("#marketInspectResult").get_by_role("button",name="Export exact JSON evidence",exact=True).click()
            import json as market_json
            from gb_backend.database.reference_plans import digest as market_digest
            with open(market_export.value.path(),encoding="utf-8") as stream:
                receipt=market_json.load(stream)
            assert receipt["evidence_sha256"]==market_digest({k:v for k,v in receipt.items() if k!="evidence_sha256"})
            page.locator("#marketInspectIndexSource").select_option("upstox_spot")
            page.locator("#marketInspectFirst").fill("2025-10-21")
            page.locator("#marketInspectLast").fill("2025-10-21")
            page.get_by_role("button",name="Inspect selected data",exact=True).click()
            expect(page.locator("#marketInspectResult")).to_contain_text("upstox_spot")
            expect(page.locator("#marketInspectResult")).to_contain_text("provider_empty")
            expect(page.locator("#marketInspectResult")).to_contain_text("13:45–14:45")
            expect(page.locator("#marketInspectResult")).to_contain_text("grid_observed")
            page.locator("#marketInspectIndexSource").select_option("legacy_gb_spot")
            page.locator("#marketInspectForm").get_by_label("NIFTY 50",exact=True).uncheck()
            page.locator("#marketInspectForm").get_by_label("BANK NIFTY",exact=True).uncheck()
            page.locator("#marketInspectIsins").fill("INE000A01001")
            page.locator("#marketInspectFirst").fill("2026-01-05")
            page.locator("#marketInspectLast").fill("2026-01-06")
            page.get_by_role("button",name="Inspect selected data",exact=True).click()
            expect(page.locator("#marketInspectResult")).to_contain_text("Provider adjusted close")
            expect(page.locator("#marketInspectResult")).to_contain_text("104.00000000")
            expect(page.locator("#marketInspectResult")).to_contain_text("Source OHLC basis")
            page.locator("#marketActionSymbol").fill("FIXTUREA")
            page.locator("#marketActionFirst").fill("2026-01-01")
            page.locator("#marketActionLast").fill("2026-01-10")
            page.get_by_role("button",name="Search archived actions",exact=True).click()
            expect(page.locator("#marketActionResult")).to_contain_text("Dividend")
            expect(page.locator("#marketActionResult")).to_contain_text("historical ISIN and adjustment factors are not inferred")
            page.get_by_role("button",name="Refresh derivative archive coverage",exact=True).click()
            expect(page.locator("#derivativeOverview")).to_contain_text("continuous_future_proxy")
            page.locator("#derivativeSource").select_option("upstox_option")
            page.get_by_role("button",name="Search derivative archive",exact=True).click()
            page.get_by_role("button",name="Inspect N50 2026-11-27 26000.00000000 CE",exact=True).click()
            expect(page.locator("#derivativeIdentity")).to_contain_text("Archive identity retained")
            expect(page.locator("#derivativeAsOf")).to_be_disabled()
            page.locator("#derivativeFirst").fill("2026-11-26")
            page.locator("#derivativeLast").fill("2026-11-27")
            page.get_by_role("button",name="Inspect derivative observations",exact=True).click()
            expect(page.locator("#derivativeReadStatus")).to_have_text("Loaded 500 stored bar observations")
            expect(page.locator("#derivativeBars")).to_contain_text("9007199254740993")
            expect(page.locator("#derivativeBars")).to_contain_text("legacy zero ambiguous")
            expect(page.locator("#derivativeSummary")).to_contain_text("502 observations")
            expect(page.locator("#derivativeSummary")).to_contain_text("nominal_grid_difference")
            with page.expect_download() as derivative_download:
                page.locator("#derivativeBars").get_by_role("button",name="Export exact JSON evidence",exact=True).click()
            with open(derivative_download.value.path(),encoding="utf-8") as stream:
                derivative_page=market_json.load(stream)
            assert derivative_page["evidence_sha256"]==market_digest({k:v for k,v in derivative_page.items() if k!="evidence_sha256"})
            page.locator("#derivativeBars").get_by_text("Import batch receipts for these rows",exact=True).click()
            page.locator("#derivativeBars").get_by_role("button",name="Read receipt "+derivative_page["items"][0]["batch_digest"][:16],exact=True).click()
            expect(page.locator("#derivativeReceipt")).to_contain_text("row attempts")
            with page.expect_download() as derivative_xlsx:
                page.get_by_role("button",name="Export derivative summary Excel",exact=True).click()
            import zipfile as derivative_zip
            with derivative_zip.ZipFile(derivative_xlsx.value.path()) as archive:
                assert archive.testzip() is None
                assert "xl/worksheets/sheet7.xml" in archive.namelist()
            page.get_by_role("button",name="Next derivative bar page",exact=True).click()
            expect(page.locator("#derivativeReadStatus")).to_have_text("Loaded 2 stored bar observations")
            expect(page.locator("#derivativeBarsNext")).to_be_hidden()
            page.locator("#derivativeSource").select_option("upstox_future_proxy")
            expect(page.locator("#derivativeSelected")).to_be_hidden()
            page.get_by_role("button",name="Search derivative archive",exact=True).click()
            page.get_by_role("button",name="Inspect N50 nearest-month volume/OI proxy",exact=True).click()
            expect(page.locator("#derivativeIdentity")).to_contain_text("exact expiry and OHLC are not available")
            if hasattr(auth,"workspace_chart_research"):
                # Real signed-in API, account record, vault and production renderer.
                # Only the in-memory observation cache and its clock are fixture data.
                from datetime import datetime,timezone
                browser_scope=page.evaluate("""async()=>{const b=(await api('/api/workspace/brokers')).items
                 .find(x=>x.provider==='groww'&&x.account==='GROWWFIXTURE');
                 await api('/api/workspace/brokers/token',{id:b.id,access_token:'browser-locally-seeded-observation-only'});
                 await operational();return b.id;}""")
                page.get_by_role("link",name="Charts",exact=True).click()
                assert page.locator("#chartAccount").input_value()==browser_scope
                first=int(datetime(2026,12,3,3,45,tzinfo=timezone.utc).timestamp()*1000)
                def live_bar(i,price):
                    return dict(source="groww_sdk_snapshot",segment="nse_cm",token="2885",interval_ms=60000,
                                start_ms=first+i*60000,open=str(price),high=str(price+2),low=str(price-1),
                                close=str(price+1),volume=None,execution_eligible=False)
                live_rows=[live_bar(i,100+i) for i in range(72)]
                stamp=live_rows[-1]["start_ms"]+61000
                observation=dict(mode="market_window_observation",state="receiving",execution_eligible=False,
                    instrument=["NSE","CASH","2885"],interval_seconds=60,
                    chart=dict(generation=29,closed=live_rows,current=live_bar(72,800),
                        last_observed_second=dict(live_bar(72,800),last_observed_ms=stamp),
                        execution_eligible=False))
                from unittest.mock import patch as chart_patch
                with chart_patch.object(auth.chart_sessions,"snapshot",return_value=observation) as captured, chart_patch.object(
                    auth.groww_sessions,"clock",return_value=datetime.fromtimestamp((stamp+100)/1000,timezone.utc)):
                    page.evaluate("""async id=>drawChart(await api('/api/workspace/charts/groww/snapshot',{id}))""",browser_scope)
                    live_chart=page.locator("#chartView")
                    live_research=live_chart.get_by_role("button",name="GB AI research",exact=True)
                    captured.assert_called_once()
                    with page.expect_response(lambda r:r.url.endswith("/api/workspace/research/chart")) as pending:
                        live_research.click()
                    one=pending.value.json()
                    assert pending.value.ok and one["timeframe_seconds"]==60 and one["generation"]==29
                    assert one["instrument"]["account_id"]==browser_scope and one["bars"][-1]["close"]=="172"
                    assert all(row["close"]!="801" for row in one["bars"]) and not one["execution_eligible"]
                    expect(live_chart.locator(".gb-chart-layers summary")).to_contain_text("1m · closed above SMA20")
                    expect(live_chart.locator("[data-ai-reading]")).to_have_count(1)
                    with page.expect_response(lambda r:r.url.endswith("/api/workspace/research/chart")) as pending:
                        page.locator("#chartInterval").select_option("180")
                    three=pending.value.json()
                    assert pending.value.ok and three["timeframe_seconds"]==180 and three["anchor_ms"]==one["anchor_ms"]
                    assert one["engines"]["technical"]["metrics"]["sma20"]!=three["engines"]["technical"]["metrics"]["sma20"]
                    assert three["engines"]["volume"]["state"]=="unavailable"
                    expect(live_chart.locator(".gb-chart-layers summary")).to_contain_text("3m · closed above SMA20")
                    expect(live_chart.locator("[data-ai-reading]")).to_have_count(1)
                    assert not live_chart.locator("[data-builder-signal], [data-actual-marker]").count()
                    page.evaluate("()=>clearChart()")
                    expect(live_chart).to_be_empty()
                page.evaluate("id=>api('/api/workspace/brokers/clear',{id})",browser_scope)
                print("LIVE CHART AI BROWSER PASS: actual TLS account and exact 1m/3m API, forming candle excluded, no Builder/fill conflation",flush=True)
            assert "BROWSER" not in page.locator("#holdings").inner_text()
            assert not errors,errors
            logout()
            ctx.close()
            _signed_in_strategy_builder(browser,origin)
            # The independent completed-backtest suite creates fresh signed-in
            # contexts for its Desk, Quant and basket scenarios. Do not charge
            # it for prior browser assertions' successful fixture logins.
            from pg_ci_login_fixture import reset_completed_backtest_fixture_quota
            reset_completed_backtest_fixture_quota(pools["identity"],origin)
            from pg_completed_backtest_browser import exercise_completed_backtest_browser
            exercise_completed_backtest_browser(browser,origin)
            # Independent disposable login quota after earlier browser cases.
            from sqlalchemy import text
            with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
            from pg_sheet_graph_browser import exercise_sheet_graph_browser
            exercise_sheet_graph_browser(browser,origin)
            browser.close()
        print("PRIVATE DESK HTTPS BROWSER PASS: sign-in/out, manual holding create/edit, watchlist, write-only token, account isolation, admin panel",flush=True)
    finally:
        server.should_exit=True
        thread.join(timeout=10)
        sock.close()


def exercise_calendar_browser(pools,directory,root):
    """Serve actual reviewed PostgreSQL candles to the authenticated APK Desk UI."""
    cert=root/"calendar-browser-cert.pem";key=root/"calendar-browser-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1",
                    "-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],
                   check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    origin=f"https://127.0.0.1:{port}"
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    server=uvicorn.Server(uvicorn.Config(create_app(None,origin,auth=auth),host="127.0.0.1",port=port,
                           ssl_certfile=str(cert),ssl_keyfile=str(key),log_level="error",access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            with browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True) as ctx:
                page=ctx.new_page();errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
                page.goto(origin)
                page.locator('#login [name=username]').fill("alice")
                page.locator('#login [name=password]').fill("ci-fixture-password-123")
                page.locator('#login button').click()
                expect(page.locator("#principal")).to_contain_text("alice",timeout=15000)
                page.get_by_role("link",name="Research Workspace",exact=True).click()
                page.locator("#labExchange").select_option("BSE")
                page.locator("#labSymbol").fill("PERIODFIXTURE")
                page.locator("#labTimeframe").select_option("monthly")
                page.locator("#labWindow").select_option("20")
                with page.expect_response(lambda r:r.url.endswith("/api/workspace/research")) as pending:
                    page.locator("#labForm button").click()
                data=pending.value.json()
                assert pending.value.ok and data["timeframe"]=="monthly" and [b["period_start"] for b in data["bars"]]==["2024-02-01"]
                endpoint=origin+"/api/workspace/research/chart/calendar-studies"
                req=dict(symbol=data["symbol"],exchange=data["exchange"],timeframe=data["timeframe"],
                         window=data["window"],evidence_sha256=data["evidence_sha256"],
                         studies=[dict(id="sma",params={"period":2}),dict(id="volume"),dict(id="cpr")])
                study_response=ctx.request.post(endpoint,headers={"Origin":origin},data=req)
                assert study_response.ok,study_response.text()
                study=study_response.json()
                assert study["state"]=="observed" and study["studies"]["timestamps_ms"]==[1706745600000]
                sma, volume, cpr=study["studies"]["indicators"]
                assert sma["series"]["value"]==[None] and sma["reason"]=="insufficient_closed_candles"
                observation=data["bars"][0]["volume"]
                assert volume["series"]["value"]==[None if observation is None else float(observation)]
                assert cpr["reason"]=="requires_reviewed_intraday_sessions"
                stale=ctx.request.post(endpoint,headers={"Origin":origin},data=dict(req,evidence_sha256="1"*64))
                assert stale.ok and stale.json()["state"]=="stale" and stale.json()["studies"]["timestamps_ms"]==[]
                forged=ctx.request.post(endpoint,headers={"Origin":origin},data=dict(req,bars=data["bars"]))
                assert forged.status==400
                synthetic_month=ctx.request.post(endpoint,headers={"Origin":origin},data=dict(req,timeframe=2592000))
                assert synthetic_month.status==400
                expect(page.locator("#labChart [data-research-period]")).to_have_count(1)
                expect(page.locator("#labCursor")).to_contain_text("2024-02-01 to 2024-03-01 (exclusive)")
                lab,panel=str(uuid.uuid4()),str(uuid.uuid4())
                layout=dict(active=lab,labs=[dict(id=lab,name="Reviewed chart fixture",kind="stock",
                    members=[dict(exchange="BSE",symbol="PERIODFIXTURE",weight="1")],strategy=None,
                    panels=[dict(id=panel,tool="chart",wide=False,note="")])])
                draft=ctx.request.post(origin+"/api/workspace/labs/projects/save",
                    headers={"Origin":origin},data=dict(project_id=str(uuid.uuid4()),revision=0,name="Reviewed chart",layout=layout))
                assert draft.ok,draft.text()
                page.locator("#dockListProjects").click()
                page.locator("#dockProjects").select_option(draft.json()["project_id"])
                page.locator("#dockOpenProject").click()
                lab_receipt=ctx.request.post(origin+"/api/workspace/labs/data",headers={"Origin":origin},
                    data=dict(kind="stock",members=[dict(exchange="BSE",symbol="PERIODFIXTURE",weight="1")],strategy=None))
                assert lab_receipt.ok,lab_receipt.text()
                lab_row=lab_receipt.json()["results"][0]
                assert set(lab_row["chart_receipts"])=={"daily","weekly","monthly"}
                lab_study=ctx.request.post(endpoint,headers={"Origin":origin},data=dict(req,view="lab",window=120,
                    evidence_sha256=lab_row["chart_receipts"]["monthly"]))
                assert lab_study.ok and lab_study.json()["studies"]["timestamps_ms"]==[1706745600000],lab_study.text()
                frame=page.get_by_role("combobox",name="Chart timeframe",exact=True)
                frame.select_option("monthly")
                month=page.locator("#dockCanvas [data-candle][data-period-start='2024-02-01']")
                expect(month).to_have_attribute("data-period-end","2024-03-01")
                expect(page.locator("#dockCanvas [data-candle]")).to_have_count(1)
                expect(page.locator("#dockCanvas .gb-chart-info")).to_contain_text("reviewed completed month")
                assert page.evaluate("""() => {
                  const make=(a,b,open)=>({period_start:a,period_end:b,day:a,coverage_state:'complete_reviewed_sessions',
                   open,high:open+2,low:open-1,close:open+1,volume:null});
                  const raw=[make('2024-01-01','2024-02-01',10),make('2024-02-01','2024-03-01',20),make('2024-04-01','2024-05-01',30)];
                  const bars=deskStoredPeriodRows(raw,'monthly');
                  const ha=deskHeikinAshiDrawing(bars,null),ordinal=bars.map(b=>deskMonthOrdinal(b.t));
                  const istDay=deskIsoDay(new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date()));
                  const current=deskMonthOrdinal(istDay),date=n=>new Date(deskMonthTime(n)).toISOString().slice(0,10);
                  return !deskStoredPeriodRows([make(date(current),date(current+1),30)],'monthly')&&bars[1].periodEnd-bars[1].t===29*86400000&&deskAdjacent(bars[0],bars[1],null)&&
                   !deskAdjacent(bars[1],bars[2],null)&&ha[1].o!==20.5&&ha[2].o===30.5&&
                   ordinal[1]-ordinal[0]===1&&ordinal[2]-ordinal[1]===2&&
                   !deskStoredPeriodRows([make('2024-02-01','2024-03-02',20)],'monthly');
                }""")
                page.locator("#labExchange").select_option("INDEX")
                page.locator("#labSymbol").fill("SEN")
                page.locator("#labTimeframe").select_option("monthly")
                page.locator("#labForm button").click()
                expect(page.locator("#labCursor")).to_contain_text("No verified completed periods")
                expect(page.locator("#labChart [data-candle]")).to_have_count(0)
                assert not errors,errors
            browser.close()
        print("CALENDAR DESK HTTPS PASS: authenticated reviewed March boundary, no partial period, explicit source absence, month ordinal gaps and HA reset",flush=True)
    finally:
        server.should_exit=True;thread.join(15);sock.close()

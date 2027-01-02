"""Actual TLS, browser UI -> engine -> PostgreSQL -> fresh Library receipt.

Only deterministic synthetic history is supplied by the fixture. The API
routes, strategy save, engine, persisted reports, chart and downloads are
not mocked. No provider network, live credentials or execution is permitted.
"""
import json
import re
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import expect


def exercise_completed_backtest_browser(browser, origin, *, password="ci-fixture-password-123", quant=None, basket=False):
    """Called by the existing disposable PG browser CI, never production."""
    if quant is None:
        # Both supported entry points must remain readable on a narrow viewport.
        for shell in (True, False):
            exercise_completed_backtest_browser(browser, origin, password=password, quant=shell)
        exercise_completed_backtest_browser(browser, origin, password=password, quant=True, basket=True)
        return
    if not origin.startswith("https://127.0.0.1:"):
        raise ValueError("loopback TLS fixture required")
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "builder"))
    import algo_builder as engine
    from gb_backend.database import builder_history as history, private_upstox_backtest
    from gb_backend.database.derivative_plans import wall_timestamp

    day, expiry = "2025-10-01", "2025-10-02"
    # Keep the single-leg scenarios and the original 1695 basket outcome.
    # A second chronological basket day has independent exit prices, P/L,
    # date-scoped candles and chart keys; a duplicated report cannot pass.
    dates = ["2025-09-30", day] if basket else [day]
    basket_exits = [(108, 90), (110, 88)]
    contracts = [dict(series_id="a"*64, expiry=expiry, option_type="CE",
                      strike="24000", lot_size=65)]
    if basket:
        contracts.append(dict(series_id="b"*64, expiry="2025-10-09", option_type="PE",
                              strike="24000", lot_size=50))
    spot, options = [], []
    for index, session in enumerate(dates):
        minute = engine.day_int(session) * 1440 + 555
        ts, _ = wall_timestamp(minute)
        spot.extend(dict(minute=minute+i, open="24000", high="24002", low="23998",
                         close="24001", volume=100) for i in range(375))
        for i in range(375):
            px = (100 if i < 10 else 105 if i < 20 else basket_exits[index][0]) if basket else (100 if i < 20 else 102)
            options.append(dict(series_id="a"*64, ts=ts+i*60, trade_day=session,
                open=str(px), high=str(px+1), low=str(px-1), close=str(px),
                volume=1000, oi=1000, volume_zero_ambiguous=False, oi_zero_ambiguous=False))
        if basket:
            for i in range(375):
                px=100 if i<10 else 93 if i<20 else basket_exits[index][1]
                options.append(dict(series_id="b"*64,ts=ts+i*60,trade_day=session,
                    open=str(px),high=str(px+1),low=str(px-1),close=str(px),
                    volume=1000,oi=1000,volume_zero_ambiguous=False,oi_zero_ambiguous=False))
    scope = dict(instrument="N50", first=dates[0], last=dates[-1], spot_source="legacy_gb_spot",
                 option_archive="upstox_option")
    data, receipt = history._dataset_receipt(scope, spot, contracts, options,
                                             reviewed_open_dates=dates)
    expected_net=3620 if basket else 130
    expected_trades=len(dates)
    expected_levels=[
        dict(raw_entry=100,initial_sl=90,target=120,partial_targets=[dict(price=105,lots=1,tag="T1")]),
        dict(raw_entry=100,initial_sl=111,target=75,partial_targets=[dict(price=93,lots=1,tag="T1")]),
    ]
    reads = []
    unavailable = False

    def availability(_pool, saved, **_kw):
        coverage = dict(strategy_id=saved["strategy_id"], snapshot_hash=saved["snapshot_hash"],
                    instrument=saved["instrument"], state="unavailable" if unavailable else "verified",
                    reason="missing_archived_spot_minutes" if unavailable else None,
                    max_days=None if unavailable else len(dates),
                    covered_dates=[] if unavailable else list(reversed(dates)),
                    through_date=None if unavailable else dates[-1],
                    coverage_token=None if unavailable else "c"*64,
                    spot_source="legacy_gb_spot", dataset_sha256=receipt["dataset_sha256"],
                    execution_eligible=False, live_orders_enabled=False)
        # The browser fixture supplies synthetic coverage, but the Run's
        # private candidate must come from the actual shared engine.
        if not unavailable and _kw.get("full_window_request") == (len(dates), coverage["coverage_token"]):
            coverage["_full_window_candidate"]=history.run_saved_backtest(_pool,saved,
                dict(instrument="N50",first=dates[0],last=dates[-1]),capture_report=True)
        return coverage

    def synthetic_history(*_a, **_kw):
        if unavailable:
            raise AssertionError("Reopening a retained report must not load archive inputs or rerun")
        assert _a[1] == dict(instrument="N50", first=dates[0], last=dates[-1]), _a[1]
        assert [_a[2].isoformat(), _a[3].isoformat()] == [dates[0], dates[-1]]
        reads.append(True)
        return data, receipt

    external = []
    def context():
        ctx = browser.new_context(ignore_https_errors=True, viewport={"width":390, "height":844},
                                  is_mobile=True, has_touch=True, accept_downloads=True)
        def safe_route(route):
            if route.request.url.startswith(origin + "/"):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()
        ctx.route("**/*", safe_route)
        return ctx

    def login(page):
        page.goto(origin + ("/quant-lab" if quant else "/"))
        expect(page.locator("#login")).to_be_visible()
        page.locator("#login [name=username]").fill("owner")
        page.locator("#login [name=password]").fill(password)
        page.locator("#login button").click()
        if quant:
            expect(page.locator("#auth")).to_be_hidden(timeout=15000)
            expect(page.locator("#dinfo")).to_contain_text("owner")
        else:
            expect(page.locator("#principal")).to_contain_text("owner", timeout=15000)
            expect(page.locator("#login button")).to_be_enabled(timeout=15000)

    def nav(page, destination):
        if quant:
            if not page.locator("#drawer").is_visible():
                page.locator("#menubtn").click()
            page.locator("#quantNav" + destination).click()
        elif destination == "Builder":
            page.get_by_role("link", name="Strategy Builder", exact=True).click()
        elif destination == "Library":
            page.locator('#deskNavigation a[href="#deskLibrary"]').click()

    def control(panel, label, value, select=False):
        field = panel.locator("label").filter(has=panel.page.get_by_text(label, exact=True)).locator("input,select")
        assert field.count() == 1, label
        if select:
            field.select_option(value)
        else:
            field.fill(value)

    def check_markers(page, chart):
        case=chart["case_evidence"]
        assert case["state"]=="exact_case_index"
        expect(page.get_by_text("Recorded strategy case #"+str(case["case_index"]+1)+" · "+case["case_name"],exact=True)).to_be_visible()
        expected = sorted((scope, m["k"], str(m["t"]), m["p"])
                          for scope in ("spot", "prem") for m in chart["marks"][scope]
                          if any(m["t"] == b["t"] for b in chart[scope]))
        markers = page.locator("[data-backtest-marker]")
        expect(markers).to_have_count(len(expected))
        got = sorted((m[0], m[1], m[2], float(m[3])) for m in markers.evaluate_all(
            """(nodes)=>nodes.map(n=>[n.dataset.backtestScope,n.dataset.backtestMarker,
                                      n.dataset.backtestTime,n.dataset.backtestPrice])"""))
        assert got == expected, (got, expected)
        from datetime import datetime,timezone
        wall=lambda t:datetime.fromtimestamp(t,timezone.utc).strftime("%H:%M")
        for m in chart["marks"]["spot"]:
            assert m["reference"] in ("signal_close","entry_context_close","exit_context_close")
            label={"signal_close":"Spot signal close","entry_context_close":"Spot entry context close","exit_context_close":"Spot exit context close"}[m["reference"]]
            title=label+" · source "+wall(m["t"])+"–"+wall(m["source_end"])+" IST · premium "+("entry" if m["k"]=="in" else "exit")+" "+wall(m["event_t"])+" IST · ₹"+(str(int(m["p"])) if m["p"]==int(m["p"]) else str(m["p"]))
            expect(page.locator('[data-backtest-scope="spot"][data-backtest-marker="'+m["k"]+'"]')).to_have_attribute("aria-label",title)
        # Do not classify retained historical simulation as actual Paper/Live
        # fills, and never silently snap a mark to a different timestamp.
        assert not page.locator("[data-actual-marker]").count()
        # The identical renderer also refuses an off-grid timestamp and an
        # invalid marker. An entry above the close remains at its own price;
        # coincident partial/exit marks retain separate exact identities.
        diagnostic = page.evaluate("""()=>{
            const host=document.createElement('div'),cursor=document.createElement('p');
            const bars=[{day:'09:15',t:1759310100,open:100,high:100,low:99,close:100},
                        {day:'09:16',t:1759310160,open:102,high:102,low:101,close:102}];
            renderResearchCloseChart(bars,host,cursor,'intraday',null,{scope:'prem',marks:[
                {k:'in',t:1759310100,p:105.25},{k:'part',t:1759310160,p:101.5},
                {k:'out',t:1759310160,p:101.5},{k:'out',t:1759310130,p:99},
                {k:'unknown',t:1759310160,p:100}
            ]});
            return {attributes:[...host.querySelectorAll('[data-backtest-marker]')].map(n=>
                        [n.dataset.backtestMarker,n.dataset.backtestTime,n.dataset.backtestPrice]),
                    text:host.textContent, actual:host.querySelectorAll('[data-actual-marker]').length};
        }""")
        assert diagnostic["attributes"] == [["in","1759310100","105.25"],
                   ["part","1759310160","101.5"],["out","1759310160","101.5"]], diagnostic
        assert "Not plotted: exact recorded bar unavailable" in diagnostic["text"]
        assert "1 invalid retained marker(s) not plotted." in diagnostic["text"] and not diagnostic["actual"]
        source_diagnostic=page.evaluate("""()=>{
            const host=document.createElement('div'),cursor=document.createElement('p'),t=1759310100;
            const bars=[{day:'09:15',t,open:100,high:100,low:99,close:100},
                        {day:'09:16',t:t+60,open:102,high:102,low:101,close:102}];
            renderResearchCloseChart(bars,host,cursor,'intraday',null,{scope:'spot',spot_reference_evidence:{entry:'signal_close',exit:'unavailable'},marks:[
                {k:'in',t,p:100,reference:'signal_close',source_end:t+60,event_t:t+120},
                {k:'out',t:t+60,p:99},
                {k:'out',t:t+120,p:104,reference:'exit_context_close',source_end:t+180,event_t:t+120}
            ]});
            return {labels:[...host.querySelectorAll('[data-backtest-marker]')].map(n=>n.getAttribute('aria-label')),text:host.textContent};
        }""")
        assert len(source_diagnostic["labels"])==1 and "Spot signal close" in source_diagnostic["labels"][0]
        assert "1 invalid retained marker(s) not plotted." in source_diagnostic["text"]
        assert "Not plotted: exact recorded bar unavailable" in source_diagnostic["text"]

    def check_trade_table(panel, report):
        # Real rendered text on a 390px touch viewport, not just DOM values.
        # The private Desk formerly squeezed Date/Qty/P&L into separate characters.
        table=panel.locator("table").filter(
            has=panel.page.get_by_role("columnheader",name="Contract",exact=True))
        expect(table).to_have_count(1)
        headers=["Date","Entry","Exit","Contract","Qty","Net ₹","Liquidity"]
        expect(table.locator("th")).to_have_text(headers)
        trade=report["result"]["trades"][0]
        value=lambda v: "Unavailable" if v is None else format(v,"g") if isinstance(v,float) else str(v)
        expected=[value(trade.get(k)) for k in ("date","in","out","side","qty","net")]
        expected.append("Per-leg evidence" if trade.get("basket") else value((trade.get("liquidity") or {}).get("state")))
        expect(table.locator("tbody tr").first.locator("td")).to_have_text(expected)
        metrics=table.evaluate("""table=>{
          const cells=[...table.querySelectorAll('th,td')].map(c=>{
            const range=document.createRange();range.selectNodeContents(c);
            return {text:c.textContent,lines:[...new Set([...range.getClientRects()].map(r=>Math.round(r.y)))].length};
          });
          const scroll=table.parentElement;
          return {cells,bodyOverflow:document.documentElement.scrollWidth-innerWidth,
            scrollWidth:scroll.scrollWidth,clientWidth:scroll.clientWidth};
        }""")
        assert all(c["lines"]==1 for c in metrics["cells"]),("saved_report_cell_wrapped",metrics)
        assert metrics["bodyOverflow"]<=1 and metrics["scrollWidth"]>metrics["clientWidth"],metrics
        scroll=table.locator("..")
        expect(scroll).to_have_attribute("role","region")
        expect(scroll).to_have_attribute("aria-label","Recorded trades")
        expect(scroll).to_have_attribute("tabindex","0")
        scroll.evaluate("el=>{el.scrollIntoView({block:'center'});el.scrollLeft=0;}")
        scroll.focus()
        expect(scroll).to_be_focused()
        for _ in range(3):
            panel.page.keyboard.press("ArrowRight")
        panel.page.wait_for_function("el=>el.scrollLeft>0",arg=scroll.element_handle(),timeout=5000)
        expect(table.locator("tbody tr").first.locator("td")).to_have_text(expected)
        print("SAVED REPORT TABLE PASS: "+("/quant-lab" if quant else "Private Desk")+
              " 390px exact unwrapped cells, focusable horizontal scroll, no document overflow",flush=True)

    def chart_button(leg=0, trade=0):
        return "Trade "+str(trade+1)+(" · Leg "+str(leg+1) if basket else "")+" · Saved chart"

    def check_session_chart(chart,trade,leg):
        session_open=(engine.day_int(dates[trade])*1440+555)*60
        assert chart["open"]==session_open
        for kind in ("spot","prem"):
            stamps=[bar["t"] for bar in chart[kind]]
            assert stamps and stamps==sorted(set(stamps)),kind
            assert all(session_open<=stamp<session_open+375*60 for stamp in stamps),kind
            assert all(session_open<=mark["t"]<session_open+375*60 for mark in chart["marks"][kind]),kind
        assert [item["date"] for item in chart["ctx"]]==dates[:trade+1]
        assert chart["ctx"][-1]["today"] is True
        assert chart["prem"][-1]["c"]==basket_exits[trade][leg]

    def open_basket_chart(panel,page,run_id,trade,leg):
        with page.expect_response(lambda r: r.url.endswith("/api/workspace/backtest/report/chart")) as opened:
            panel.get_by_role("button",name=chart_button(leg,trade),exact=True).click()
        response=opened.value
        assert response.ok,response.text()
        assert response.request.post_data_json==dict(run_id=run_id,trade_index=trade,leg_index=leg)
        chart=response.json()
        check_session_chart(chart,trade,leg)
        expect(panel.get_by_text("Recorded historical chart · simulated trade",exact=True)).to_be_visible()
        check_leg_levels(panel,chart,leg)
        check_markers(page,chart)
        return chart

    def check_leg_levels(panel,chart,leg):
        plan=expected_levels[leg]
        assert chart["level_evidence"]=="recorded_basket_initial_plan"
        assert {v["name"]:v["v"] for v in chart["lines"]}=={
            "এন্ট্রি":plan["raw_entry"],"SL":plan["initial_sl"],
            "টার্গেট":plan["target"],"T1":plan["partial_targets"][0]["price"]}
        table=panel.get_by_role("region",name="Recorded basket leg initial levels",exact=True).locator("table")
        expect(table).to_have_count(1)
        expect(table.locator("tbody tr")).to_have_text([
            "Entry reference"+str(plan["raw_entry"]),"Initial SL"+str(plan["initial_sl"]),
            "Target"+str(plan["target"]),"T1"+str(plan["partial_targets"][0]["price"])])
        expect(panel.get_by_text("Selected leg · recorded initial modeled plan.",exact=False)).to_be_visible()

    label = "Completed report browser fixture " + uuid4().hex[:8]
    errors = []
    with patch.object(history, "saved_backtest_availability", side_effect=availability), \
         patch.object(history, "_automatic_history", side_effect=synthetic_history), \
         patch.object(private_upstox_backtest, "route", return_value=None):
        with context() as ctx:
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            login(page)
            nav(page, "Builder")
            expect(page.locator("#builderEditor")).to_be_visible()
            page.locator("#builderName").fill(label)
            page.locator("#builderInstrument").select_option("N50")
            general = page.locator("#t-build details").filter(has=page.get_by_text("① সাধারণ সেটিংস", exact=True))
            control(general, "চার্ট টাইমফ্রেম", "1", select=True)
            control(general, "এন্ট্রি শুরু (HH:MM)", "09:20")
            control(general, "স্কয়ার-অফ", "09:35")
            control(general, "দিনে সর্বোচ্চ ট্রেড", "1")
            costs = page.locator("#t-build details").filter(has=page.get_by_text("② খরচ (বাস্তব করুন)", exact=True))
            costs.locator("summary").click()
            for field in ("ব্রোকারেজ ₹/অর্ডার", "স্লিপেজ (প্রিমিয়াম পয়েন্ট/সাইড)",
                          "চার্জ % (বিক্রয় টার্নওভারে, আনুমানিক)"):
                control(costs, field, "0")
            case = page.locator("#t-build details.case").first
            if not case.evaluate("(element)=>element.open"):
                case.locator("summary").first.click()
            control(case, "এন্ট্রি ট্রিগার", "time", select=True)
            if basket:
                # Parent BUY case has intentionally different SL/TP. Two
                # actual per-leg plans must survive the saved revision.
                control(case,"Stop Loss","pts",select=True)
                control(case,"SL মান","40")
                control(case,"Target","pts",select=True)
                control(case,"টার্গেট মান","60")
                case.get_by_role("button",name="Add hedge leg (multi-leg draft)",exact=True).click()
                for i,role,kind,stop,target,part in ((1,"hedge","CE",10,20,5),(2,"main","PE",11,25,7)):
                    leg=case.locator("div.ind").filter(has=page.get_by_text(re.compile("^লেগ "+str(i)+":")))
                    control(leg,"ভূমিকা",role,select=True)
                    control(leg,"অপশন",kind,select=True)
                    if i==2: control(leg,"এক্সপায়ারি","next",select=True)
                    control(leg,"লট ×","2")
                    control(leg,"SL pts",str(stop))
                    control(leg,"TP pts",str(target))
                    leg.get_by_text("চালু: Target ছুঁলে কিছু লট বেচে SL সরান",exact=True).click()
                    control(leg,"টার্গেটের একক","pts",select=True)
                    control(leg,"Target 1 মান",str(part))
            else:
                control(case, "Stop Loss", "none", select=True)
                control(case, "Target", "none", select=True)
            page.once("dialog", lambda d: d.accept())
            with page.expect_response(lambda r: r.url.endswith("/api/workspace/strategies/save")) as saved:
                page.get_by_role("button", name="Save to Secure Library", exact=True).click()
            assert saved.value.ok, saved.value.text()
            identity = saved.value.json()
            settings = saved.value.request.post_data_json["settings"]
            original=None
            if quant and not basket:
                # Edit an existing saved revision without manually saving.
                # One Backtest click must make a separate private revision,
                # never change the original, and open this exact copy's form.
                original,original_settings=identity,settings
                control(case,"Case নাম","Edited Backtest copy")
                with page.expect_response(lambda r:r.url.endswith("/api/workspace/strategies/save")) as copied:
                    page.locator("#quantBuilderBacktest").click()
                assert copied.value.ok,copied.value.text()
                identity=copied.value.json()
                settings=copied.value.request.post_data_json["settings"]
                assert identity["strategy_id"]!=original["strategy_id"]
                assert identity["snapshot_hash"]!=original["snapshot_hash"] and not identity["is_public"]
                assert settings["cases"][0]["name"]=="Edited Backtest copy"
                assert identity["name"]==label+" Copy 1"
                label=identity["name"]
                principal=copied.value.request.header_value("x-gb-principal")
                old=page.request.post(origin+"/api/workspace/strategies/export",
                    headers={"Origin":origin,"X-GB-Principal":principal},data={"strategy_id":original["strategy_id"]})
                assert old.ok,old.text()
                assert old.json()["snapshot_hash"]==original["snapshot_hash"]
                assert old.json()["settings"]==original_settings and old.json()["is_public"] is False
                expect(page.locator("#status")).to_contain_text("Private Backtest copy saved")
            elif quant:
                page.locator("#quantBuilderBacktest").click()
            else:
                page.get_by_text("Backtest saved revision", exact=True).click()
            run = page.get_by_role("button", name="Run historical backtest", exact=True)
            expect(run).to_be_enabled(timeout=15000)
            if basket:
                page.get_by_label("Trading days",exact=True).fill(str(len(dates)))
                expect(page.get_by_text("Selected archive date window: "+dates[0]+" → "+dates[-1]+" · 2 listed sessions (IST).",exact=True)).to_be_visible()
            expect(run).to_be_enabled()
            with page.expect_response(lambda r: r.url.endswith("/api/workspace/backtest/saved")) as completed:
                run.click()
            assert completed.value.ok, completed.value.text()
            report = completed.value.json()
            run_id = report["run_id"]
            assert report["backtest_performed"] is True
            assert (report["strategy_id"], report["snapshot_hash"]) == (identity["strategy_id"], identity["snapshot_hash"])
            assert report["input_snapshot"] == settings and report["dataset"]["dataset_sha256"] == receipt["dataset_sha256"]
            assert report["result"]["stats"]["all"]["net"] == expected_net
            trades=report["result"]["trades"]
            assert [trade["date"] for trade in trades]==dates
            assert report["dataset"]["reviewed_open_dates"]==dates
            assert report["result"]["meta"]["days"]==len(dates)
            if basket:
                assert completed.value.request.post_data_json["days"]==len(dates)
                for index,trade in enumerate(trades):
                    legs=trade["legs"]
                    buy_exit,sell_exit=basket_exits[index]
                    buy_pnl,sell_pnl=[(845,850),(975,950)][index]
                    assert [l["chart_levels"] for l in legs]==expected_levels
                    assert [(l["act"],l["opt"],l["qty"],l["lot_size"],l["pnl"]) for l in legs]==[("BUY","CE",130,65,buy_pnl),("SELL","PE",100,50,sell_pnl)],legs
                    assert [l["expiry"] for l in legs]==["2025-10-02","2025-10-09"]
                    assert trade["qty"]==230 and trade["net"]==buy_pnl+sell_pnl
                    assert [(e["kind"],e["why"],e["time"],e["quantity"],e["price"]) for l in legs for e in l["exit_details"]]==[
                        ("exit","T1","09:25",65,105),("exit",legs[0]["why"],"09:35",65,buy_exit),
                        ("exit","T1","09:25",50,93),("exit",legs[1]["why"],"09:35",50,sell_exit)],legs
                assert report["result"]["stats"]["all"]["dd"]==0
            assert len(trades)==expected_trades
            assert report["live_orders_enabled"] is False and report["execution_eligible"] is False
            expect(page.get_by_text("Automatically saved run " + run_id, exact=False)).to_be_visible()
            expect(page.get_by_text("Trades "+str(expected_trades)+" · Net ₹"+str(expected_net), exact=False)).to_be_visible()
            with page.expect_response(lambda r: r.url.endswith("/api/workspace/backtest/report/chart")) as chart_response:
                page.get_by_role("button", name=chart_button(), exact=True).click()
            assert chart_response.value.ok, chart_response.value.text()
            chart = chart_response.value.json()
            assert chart["spot"] and chart["prem"] and chart["marks"]["prem"]
            expect(page.get_by_text("Recorded historical chart · simulated trade", exact=True)).to_be_visible()
            check_markers(page, chart)
            charts={(0,0):chart}
            if basket:
                check_leg_levels(page,chart,0)
                check_session_chart(chart,0,0)
                for i,j in ((0,1),(1,0),(1,1)):
                    charts[(i,j)]=open_basket_chart(page,page,run_id,i,j)
            if original is not None:
                # Fixture-only cleanup of the original after its exact
                # unchanged revision and the copied report were proven.
                archived=page.request.post(origin+"/api/workspace/strategies/archive",
                    headers={"Origin":origin,"X-GB-Principal":principal},data={
                    "strategy_id":original["strategy_id"],"visibility_revision":original["visibility_revision"]})
                assert archived.ok,archived.text()
                print("BUILDER DRAFT BACKTEST COPY PG PASS: exact original unchanged, private new revision, real shared report and chart",flush=True)

        # A new, empty context signs in normally. A disappeared archive must
        # not prevent the retained report and exact historical chart opening.
        unavailable = True
        with context() as ctx, patch.object(engine, "backtest", side_effect=AssertionError("Unexpected rerun")):
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            login(page)
            nav(page, "Library")
            entry = page.locator("#libraryItems article").filter(has_text=label)
            expect(entry).to_be_visible()
            if quant:
                entry.get_by_role("button", name="Open in Backtest Results", exact=True).click()
                panel = page.locator("#quantResultsReport")
            else:
                entry.get_by_text("Backtest saved revision", exact=True).click()
                panel = entry
            expect(panel).to_contain_text("Available trading days: unavailable.")
            expect(panel.get_by_role("button", name="Run historical backtest")).to_be_disabled()
            with page.expect_response(lambda r: r.url.endswith("/api/workspace/backtest/reports")) as history_list:
                panel.get_by_role("button", name="Saved completed backtest reports").click()
            assert history_list.value.ok and any(item["run_id"] == run_id for item in history_list.value.json()["items"])
            with page.expect_response(lambda r: r.url.endswith("/api/workspace/backtest/report")) as reopened:
                panel.get_by_role("button", name=run_id, exact=False).click()
            assert reopened.value.ok and reopened.value.json() == report
            expect(panel.get_by_text("Trades "+str(expected_trades)+" · Net ₹"+str(expected_net), exact=False)).to_be_visible()
            check_trade_table(panel, report)
            if basket:
                trade_rows=panel.get_by_role("region",name="Recorded trades",exact=True).locator("tbody tr")
                expect(trade_rows).to_have_count(2)
                for i,t in enumerate(report["result"]["trades"]):
                    expect(trade_rows.nth(i).locator("td")).to_have_text([
                        t["date"],t["in"],t["out"],t["side"],str(t["qty"]),format(t["net"],"g"),"Per-leg evidence"])
            # Reopened full receipt contains exact modeled trade details, never
            # an invented order/fill. No additional report request or rerun.
            detail=panel.locator("details").filter(has=page.get_by_text("Trade 1 · recorded details",exact=True)).last
            expect(detail).to_have_count(1)
            detail.locator("summary").first.click()
            trade=report["result"]["trades"][0]
            value=lambda v: "Unavailable" if v is None else format(v,"g") if isinstance(v,float) else str(v)
            def check_fields(host,region,record,pairs):
                table=host.get_by_role("region",name=region,exact=True)
                for field,key in pairs:
                    expect(table.get_by_role("row").filter(has=page.get_by_role("cell",name=field,exact=True)).locator("td").last).to_have_text(value(record.get(key)))
            def check_events(host,prefix,record):
                check_fields(host,prefix+" entry liquidity",record.get("liquidity",{}),
                    (("Prior completed candle time (IST)","candle_time"),("Provider-reported volume","volume"),("Provider-reported OI","oi")))
                events=record["exit_details"]
                assert events
                event_table=host.get_by_role("region",name=prefix+" exit events",exact=True)
                expect(event_table.locator("tbody tr")).to_have_count(len(events))
                for i,event in enumerate(events):
                    expected=[value(event.get(k)) for k in ("kind","time","lots","quantity","price","why")]
                    expected.extend(value((event.get("liquidity") or {}).get(k)) for k in ("candle_time","volume","oi","volume_unit","state"))
                    expect(event_table.locator("tbody tr").nth(i).locator("td")).to_have_text(expected)
                # The full detail column count is large; allow deliberate
                # scrolling, not squeezed prices or page-breaking overflow.
                assert event_table.evaluate("el=>el.scrollWidth>el.clientWidth&&document.documentElement.scrollWidth<=innerWidth+1")
            if basket:
                check_fields(detail,"Recorded trade 1 model fields",trade,(("Retained basket quantity","qty"),("Net ₹","net")))
                for i,leg in enumerate(trade["legs"]):
                    host=detail.locator(":scope > details").nth(i);host.locator("summary").first.click()
                    prefix="Recorded trade 1 leg "+str(i+1)
                    check_fields(host,prefix+" model fields",leg,(("Action","act"),("Option type","opt"),("Role","role"),
                        ("Entry time (IST)","in"),("Exit time (IST)","out"),("Entry modeled premium ₹","entry"),
                        ("Average modeled exit premium ₹","exit_avg"),("Lots","lots"),("Model lot size","lot_size"),("Quantity","qty"),("Gross modeled leg P/L ₹","pnl")))
                    check_events(host,prefix,leg)
                    host.locator("summary").first.click()
            else:
                check_fields(detail,"Recorded trade 1 model fields",trade,(("Entry modeled premium ₹","entry"),("Exit modeled average premium ₹","exit"),
                              ("Entry time (IST)","in"),("Exit time (IST)","out"),("Quantity","qty")))
                check_events(detail,"Recorded trade 1",trade)
            expect(detail).to_contain_text("no broker orders or fills")
            # Rendering an intentionally incomplete old summary does not assert
            # a quantity or event; retained basket fields remain separate.
            from gb_backend.web.desk.client import BACKTEST_JS
            from gb_backend.web.desk.research import LAB_TABLE_JS
            # The production renderer sits in a private Desk closure. Run its
            # exact helper and table implementation in this detached DOM probe.
            helpers=BACKTEST_JS[BACKTEST_JS.index("function savedBacktestTable"):BACKTEST_JS.index("function savedBacktestPanel")]
            diagnostic=page.evaluate("""()=>{
                function node(tag,text){const e=document.createElement(tag);e.textContent=text;return e;}
                """+LAB_TABLE_JS+helpers+"""
                const sources={spot:'fixture',options:'fixture'};
                const legacy=savedTradeDetail({side:'Legacy',net:12,legs:[{q:1,t:'09:22',px:10,why:'partial'}]},0,sources);
                const basket=savedTradeDetail({basket:true,legs:[{act:'BUY',opt:'CE',strike:24000,qty:65,entry:100,
                    liquidity:{volume:'9007199254740993',oi:9007199254740992,volume_unit:'provider_reported'}}]},0,sources);
                return [legacy.textContent,basket.textContent];
            }""")
            assert "Exact exit-event list unavailable" in diagnostic[0]
            assert "Unavailable" in diagnostic[0] and "09:22" in diagnostic[0]
            assert "9007199254740993" in diagnostic[1] and "Unavailable in browser numeric projection" in diagnostic[1]
            assert "no event reconstructed" in diagnostic[1]
            detail.locator("summary").first.click()
            print("SAVED TRADE DETAIL PASS: fresh Library exact price/time/quantity, prior liquidity and exit events; legacy and basket guarded",flush=True)
            with page.expect_response(lambda r: r.url.endswith("/api/workspace/backtest/report/chart")) as reopened_chart:
                panel.get_by_role("button", name=chart_button(), exact=True).click()
            assert reopened_chart.value.ok and reopened_chart.value.json() == chart
            expect(panel.get_by_text("Recorded historical chart · simulated trade", exact=True)).to_be_visible()
            check_markers(page, chart)
            if basket:
                check_leg_levels(panel,chart,0)
                check_session_chart(chart,0,0)
                for (i,j), expected in charts.items():
                    if (i,j)!=(0,0):
                        assert open_basket_chart(panel,page,run_id,i,j)==expected,(i,j)
                # The last selected chart is the second trade's second leg,
                # not the first chart or a newly recomputed archive.
                with page.expect_download() as downloaded:
                    panel.get_by_role("button",name="Download exact saved chart JSON",exact=True).click()
                assert json.loads(Path(downloaded.value.path()).read_text())==charts[(1,1)]
                assert open_basket_chart(panel,page,run_id,0,0)==chart
            for button, expected in (("Download full saved report JSON", report),
                                     ("Download exact saved chart JSON", chart)):
                with page.expect_download() as downloaded:
                    panel.get_by_role("button", name=button, exact=True).click()
                assert json.loads(Path(downloaded.value.path()).read_text()) == expected
            assert len(reads) == 1 and not external and not errors, (reads, external, errors)
            # Do not leave a new active row in the existing CI Library.
            if quant:
                nav(page, "Library")
                entry = page.locator("#libraryItems article").filter(has_text=label)
            page.once("dialog", lambda d: d.accept())
            with page.expect_response(lambda r: r.url.endswith("/api/workspace/strategies/archive")) as archived:
                entry.get_by_role("button", name="Archive strategy", exact=True).click()
            assert archived.value.ok, archived.value.text()
    print("COMPLETED BACKTEST BROWSER PASS: "+("/quant-lab" if quant else "/strategy-builder")+" 390px touch Builder -> actual engine ("+str(expected_trades)+" trade(s), net "+str(expected_net)+") -> "
          "auto-saved real PG run -> archive-unavailable fresh Library session -> identical report, chart and JSON downloads; "
          "exact spot/premium historical markers, unmatched/invalid marks not plotted, one archive read, no rerun, no external requests", flush=True)

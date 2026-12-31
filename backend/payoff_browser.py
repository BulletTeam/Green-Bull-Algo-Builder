from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    for w in (390,1280):
        page=browser.new_page(viewport={'width':w,'height':850})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_content('<body></body>')
        # Match the generated Builder's concatenated execution order. Loading
        # individual scripts lets the engine's install microtask run too early.
        names=['00_core','10_build','20_jobs','30_results','33_chart_engine','34_tradechart','50_sell_lab']
        page.add_script_tag(content='\n'.join(Path('builder/ui/js/'+name+'.js').read_text(encoding='utf-8') for name in names))
        assert page.evaluate("typeof GBChartEngine.pane === 'function'")
        page.evaluate("""() => { META={info:{inst:'NIFTY'}}; S={cases:[{name:'Call and put',on:true}]};window.expiries=['2026-12-08','2026-12-15'];api=async()=>({instrument:'NIFTY',expiries,default_expiry:expiries[0],as_of_ist:'test'});return openPayoff(0);}""")
        sel=page.get_by_label('Current expiry',exact=True)
        assert sel.input_value()=='2026-12-08'
        sel.select_option('2026-12-15');page.get_by_text('Refresh catalog').click()
        assert sel.input_value()=='2026-12-15'
        page.evaluate("() => { expiries.pop(); }");page.get_by_text('Refresh catalog').click()
        assert sel.input_value()==''
        # Corrupted master response cannot be treated as selectable dates.
        page.evaluate("() => { expiries=['2026-12-08','2026-02-30','2026-12-08']; }")
        page.get_by_text('Refresh catalog').click()
        assert sel.is_disabled() and sel.input_value()==''
        assert page.get_by_text('Current catalog unavailable; no historical expiry substituted.').is_visible()
        assert page.evaluate("""() => {
          const model={source:'historical_dataset',date:'2026-12-03',time:'09:20',expiry:'2026-12-10',
            legs:[{act:'BUY',opt:'CE',ex:'2026-12-17',qty:65,premium:100}]};
          return payoffPreviewMatches(model,'2026-12-03','2026-12-10') &&
            !payoffPreviewMatches({...model,source:'live_quote'},'2026-12-03','2026-12-10') &&
            !payoffPreviewMatches(model,'2026-12-03','2026-12-17') &&
            singleLegRepresentable({exp:'next',lots:1,role:'main'}) &&
            singleLegRepresentable({exp:'selected',expiry_date:'2026-12-24',lots:1,role:'main'}) &&
            !singleLegRepresentable({exp:'selected',lots:1,role:'main'}) &&
            !singleLegRepresentable({exp:'selected',expiry_date:'2026-02-30',lots:1,role:'main'}) &&
            !singleLegRepresentable({exp:'near',lots:2,role:'main'}) &&
            !singleLegRepresentable({exp:'selected',expiry_date:'2026-12-24',lots:1,role:'hedge'}) &&
            singleLegRepresentable({exp:'near',lots:1,role:'main'});
        }""")
        page.get_by_text('বন্ধ',exact=False).click()
        page.evaluate("""() => {const leg={act:'BUY',opt:'CE',strike:100,in:'09:30',out:'14:30',expiry:'2026-12-10',qty:10,lots:1,entry:4,exit:6,pnl:20}; LAST={trades:[{basket:true,side:'basket',date:'2026-12-03',in:leg.in,out:leg.out,spot:100,legs:[leg],expiry:leg.expiry,net:20}]};return openChart(0);}""")
        page.get_by_text('Entry payoff ·').click()
        page.wait_for_function("document.querySelector('details canvas')?.width>300")
        page.locator('details input').first.focus()
        page.keyboard.press('ArrowRight')
        assert page.get_by_text('বর্তমান LTP অনুপলব্ধ',exact=False).is_visible()
        replay=page.evaluate("""() => {
            const trade=LAST.trades[0], before=JSON.stringify(trade);
            const later={...trade.legs[0],act:'SELL',opt:'PE',in:'11:00',qty:100,entry:99};
            const hedge={...trade.legs[0],act:'SELL',opt:'PE',strike:95,expiry:'2026-12-17',qty:5,entry:2};
            const snapshot=recordedEntryPayoff({...trade,legs:[...trade.legs,hedge,later]});
            const result=payoffCalc(snapshot,{spot:0,iv:0,day:0});
            return {legs:snapshot.legs.map(l=>[l.act,l.opt,l.qty,l.premium]),
                mixed:result.mixed,pop:result.pop,now:result.now,
                unchanged:JSON.stringify(trade)===before,
                missing:recordedEntryPayoff({...trade,spot:null})===null};
        }""")
        assert replay==dict(legs=[['BUY','CE',10,4],['SELL','PE',5,2]],mixed=True,
                            pop=None,now=None,unchanged=True,missing=True),replay
        assert not errors,errors
        page.close()
        print(w,'desktop/mobile payoff flow PASS')
    browser.close()


# Real Chromium condition row controls at phone and desktop widths. The
# temporary HTTPS origin is entirely fulfilled by Playwright, not a server.
def formula_browser_acceptance():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        for w in (390,1280):
            page=browser.new_page(viewport={"width":w,"height":850})
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("https://formula-fixture.test/**",lambda route:route.fulfill(
                content_type="text/html",body='<div id="t-build"></div><p id="status"></p>'))
            page.goto("https://formula-fixture.test/")
            page.add_script_tag(content="\n".join(Path("builder/ui/js/"+name+".js").read_text(encoding="utf-8")
                                                  for name in ("00_core","10_build")))
            page.evaluate("""() => {
              META={sources:[['close','Close','Price'],['open','Open','Price'],
                     ['ma1','MA 1','MA'],['number','Number','Value']],
                    ops:[['above','Is Above']]};
              S={general:{tf:5},cases:[{name:'Fixture',entry:[{on:true,join:'AND',
                l:'close',op:'above',r:'number',ls:0,rs:0,num:0,mul:1}],exit:[]}]};
              renderBuild=()=>document.getElementById('t-build').replaceChildren(
                condRow('cases.0.entry',S.cases[0].entry,0,'Fixture','Entry'));
              renderBuild();
            }""")
            page.get_by_text("Custom arithmetic formulas",exact=True).click()
            left=page.get_by_label("Fixture Entry#1 left formula",exact=True)
            left.fill("(close-open)/open*100")
            left.blur()
            right=page.get_by_label("Fixture Entry#1 right formula",exact=True)
            right.fill("ma1 * 1.01")
            right.blur()
            witness=page.evaluate("""() => {
              const draft=JSON.parse(localStorage.getItem('ab_S2')),slot=draft.cases[0].entry[0];
              let guarded=false;try{mirrorCase(draft.cases[0]);}catch(e){guarded=true;}
              return {left:slot.left_formula,right:slot.right_formula,legacy:slot.r,
                      pinned:conditionSourcesUsed().has('ma1'),guarded};
            }""")
            assert witness==dict(left="(close-open)/open*100",right="ma1 * 1.01",
                                 legacy="number",pinned=True,guarded=True),witness
            assert page.get_by_label("Fixture Entry#1 right formula",exact=True).is_visible()
            assert not errors,errors
            page.close()
            print(w,"desktop/mobile custom formula rule controls PASS")
        browser.close()


formula_browser_acceptance()


# The real private mapped report producer supplies the browser fixture. The
# exported file is then independently replayed from its rows after the
# temporary archive database has been removed.
def mapped_report_browser_acceptance(kind="FUTSTK",width=390):
    import json
    from test_mapped_strategy_session import MappedSessionTests,engine as mapped_engine
    from gb_backend.strategy.mapped_model import reproduce
    fixture=MappedSessionTests()
    fixture.setUp()
    try:
        key=fixture.seed(kind,"NSE_FNO")
        fixture.settings["general"].update(tf=5,lots=1,sqoff="09:30",brokerage=0,slip=0,charges_pct=0)
        fixture.settings["cases"][0].update(trigger="time",entry_time="09:20",exit=[])
        fixture.db.execute("UPDATE bars SET o=110,h=111,l=109,c=110 WHERE series_id=? AND ts=?",
                           (key,fixture.start+15*60))
        if kind=="OPTSTK":
            fixture.make_integer_volume_archive()
            fixture.db.execute("UPDATE bars SET volume=? WHERE series_id=? AND ts=?", (2**53+1,key,fixture.start+4*60))
            fixture.db.execute("UPDATE bars SET volume=0 WHERE series_id=? AND ts=?", (key,fixture.start+14*60))
        else:
            fixture.db.execute("UPDATE bars SET volume=? WHERE series_id=? AND ts=?",
                               (0 if kind=="FUTSTK" else 2,key,fixture.start+4*60))
            fixture.db.execute("UPDATE bars SET volume=? WHERE series_id=? AND ts=?",
                               (.5 if kind=="FUTSTK" else None,key,fixture.start+14*60))
        fixture.db.execute("UPDATE bars SET volume=999999 WHERE series_id=? AND ts=?", (key,fixture.start+5*60))
        fixture.db.execute("UPDATE bars SET volume=9007199254740992 WHERE series_id=? AND ts=?", (key,fixture.start))
        fixture.db.commit()
        response=fixture.model(kind,"NSE_FNO",65)
        settings=json.loads(json.dumps(fixture.settings))
    finally:
        fixture.doCleanups()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":width,"height":850},accept_downloads=True)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.route("https://mapped-report-fixture.test/**",lambda route:route.fulfill(
            content_type="text/html",body='<div id="t-build"></div><p id="status"></p>'))
        page.goto("https://mapped-report-fixture.test/")
        page.add_script_tag(content="\n".join(Path("builder/ui/js/"+name+".js").read_text(encoding="utf-8")
                                              for name in ("00_core","10_build")))
        page.evaluate("""({settings,response})=>{
          S=settings;
          api=async(path,body)=>{window.lastMappedRequest={path,body};return response;};
          document.getElementById('t-build').append(mappedSessionPanel());
        }""",dict(settings=settings,response=response))
        page.get_by_text("Historical instrument rule review",exact=True).click()
        page.get_by_label("Instrument",exact=True).select_option(kind)
        page.get_by_label("Dhan security ID",exact=True).fill("13")
        page.get_by_label("Source candle interval",exact=True).select_option("1")
        page.get_by_label("Historical date (IST)",exact=True).fill("2025-01-02")
        page.get_by_label("Assumed units per lot",exact=True).fill("65")
        page.get_by_text("Run historical price scenario",exact=True).click()
        report=page.get_by_role("region",name="Mapped historical scenario report")
        assert report.get_by_text("Gross 650.00 · costs 0.00 · net 650.00",exact=True).is_visible()
        if kind.startswith("OPT"):
            assert report.get_by_text("Historical option premium model only · model_INR",exact=True).is_visible()
            assert report.get_by_role("img",name="Observed premium close chart with modeled entry and exit markers").is_visible()
            assert report.get_by_role("img",name="Gross linear hypothetical exit premium P/L over observed session range").is_visible()
            assert report.get_by_text("Gross-only hypothetical exit premium P/L · NOT expiry payoff",exact=False).is_visible()
        else:
            assert report.get_by_role("img",name="Observed close chart with modeled entry and exit markers").is_visible()
            assert report.get_by_role("img",name="Gross linear hypothetical payoff over observed session price range").is_visible()
        report.locator("details").filter(has_text="Entry liquidity:").first.locator("summary").click()
        count={"FUTSTK":"0","OPTIDX":"2","OPTSTK":"9007199254740993"}[kind]
        assert report.get_by_text("Previous completed 09:19 IST · Volume "+count,exact=False).is_visible()
        assert report.get_by_text("Previous completed 09:29 IST · Volume "+("0" if kind=="OPTSTK" else "unavailable"),exact=False).is_visible()
        assert page.evaluate("lastMappedRequest.body.model_units")==65
        assert page.evaluate("lastMappedRequest.body.instrument")==kind
        with page.expect_download() as download_info:
            report.get_by_text("Download reproducible model JSON",exact=True).click()
        download=download_info.value
        assert download.suggested_filename=="gb-mapped-model-"+response["model"]["receipt_sha256"][:12]+".json"
        downloaded=json.loads(Path(download.path()).read_text())
        assert downloaded==response["model"]
        assert downloaded["source_snapshot"]["rows"][0][5]==9007199254740992.0
        assert type(downloaded["source_snapshot"]["rows"][0][5]) is (int if kind=="OPTSTK" else float)
        if kind=="OPTSTK":
            assert downloaded["source_snapshot"]["rows"][4][5]==2**53+1
            assert type(downloaded["source_snapshot"]["rows"][4][5]) is int
            assert downloaded["trades"][0]["entry_liquidity_evidence"]["volume_exact"]=="9007199254740993"
        assert Path(download.path()).read_text()==response["model_export"]
        assert reproduce(mapped_engine,downloaded)==downloaded
        assert not errors,errors
        page.close();browser.close()
        print(width,kind,"mapped historical model chart/payoff + downloadable exact independent reproduction PASS")


mapped_report_browser_acceptance()
mapped_report_browser_acceptance("OPTIDX",390)
mapped_report_browser_acceptance("OPTSTK",1280)


from paired_index_browser import run as paired_index_browser_acceptance
paired_index_browser_acceptance()


def mapped_session_set_browser_acceptance(width):
    import json
    from test_mapped_completed_sessions import MappedCompletedSessionsTests,engine as mapped_engine
    from gb_backend.strategy.mapped_model import reproduce
    fixture=MappedCompletedSessionsTests()
    fixture.setUp()
    try:
        first,second=fixture.first,fixture.second
        response=fixture.run_set([second,first])
        missing=fixture.run_set([first,"2025-01-06"])
        settings=json.loads(json.dumps(fixture.f.settings))
    finally:
        fixture.doCleanups()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":width,"height":850},accept_downloads=True)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.route("https://mapped-sessions-fixture.test/**",lambda route:route.fulfill(
            content_type="text/html",body='<div id="t-build"></div><p id="status"></p>'))
        page.goto("https://mapped-sessions-fixture.test/")
        page.add_script_tag(content="\n".join(Path("builder/ui/js/"+name+".js").read_text(encoding="utf-8")
                                              for name in ("00_core","10_build")))
        page.evaluate("""({settings,response,missing})=>{
          S=settings;
          api=async(path,body)=>{window.lastMappedRequest={path,body};return body.days.includes('2025-01-06')?missing:response;};
          document.getElementById('t-build').append(mappedSessionPanel());
        }""",dict(settings=settings,response=response,missing=missing))
        page.get_by_text("Historical instrument rule review",exact=True).click()
        page.get_by_label("Instrument",exact=True).select_option("OPTIDX")
        page.get_by_label("Dhan security ID",exact=True).fill("13")
        page.get_by_label("Source candle interval",exact=True).select_option("1")
        page.get_by_label("Historical date (IST)",exact=True).fill(first)
        page.get_by_label("Additional completed dates",exact=True).fill(second)
        page.get_by_label("Assumed units per lot",exact=True).fill("65")
        page.get_by_text("Run historical price scenario",exact=True).click()
        report=page.get_by_role("region",name="Mapped historical session set report")
        assert report.get_by_text("Selected 2 dates · 2 modeled trades",exact=True).is_visible()
        assert report.get_by_text("Gross 325.00 · costs 0.00 · net 325.00",exact=True).is_visible()
        assert report.get_by_text("Selected-session closed-trade drawdown 325.00",exact=True).is_visible()
        assert report.get_by_role("img",name="Selected-session modeled cumulative net curve").is_visible()
        assert page.evaluate("lastMappedRequest.body.days")==[first,second]
        assert page.evaluate("!('day' in lastMappedRequest.body)")
        report.get_by_label("Inspect completed modeled session",exact=True).select_option("1")
        day=report.get_by_role("region",name="Mapped historical scenario report")
        assert day.get_by_text("Gross -325.00 · costs 0.00 · net -325.00",exact=True).is_visible()
        assert day.get_by_role("img",name="Observed premium close chart with modeled entry and exit markers").is_visible()
        assert not day.get_by_text("Download reproducible model JSON",exact=True).count()
        with page.expect_download() as download_info:
            report.get_by_text("Download exact selected-session model JSON",exact=True).click()
        download=Path(download_info.value.path()).read_text()
        assert download==response["model_export"]
        assert reproduce(mapped_engine,json.loads(download))==response["model"]
        page.get_by_label("Additional completed dates",exact=True).fill("2025-01-06")
        page.get_by_text("Run historical price scenario",exact=True).click()
        assert page.get_by_text("No aggregate model generated: requested sessions unavailable",exact=True).is_visible()
        assert page.get_by_text("2025-01-06 · 0 candles · missing session",exact=True).is_visible()
        assert not report.count()
        assert not errors,errors
        page.close();browser.close()
        print(width,"selected completed mapped sessions aggregate + per-session chart + exact export/replay PASS")


mapped_session_set_browser_acceptance(390)
mapped_session_set_browser_acceptance(1280)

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

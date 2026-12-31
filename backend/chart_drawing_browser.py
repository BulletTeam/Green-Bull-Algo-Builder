"""Real phone-sized stored chart drawing acceptance, disposable server only."""
from urllib.parse import urlsplit
from playwright.sync_api import expect


def exercise_chart_drawing_browser(browser,origin,fixture_password):
    parsed=urlsplit(origin);assert parsed.scheme=='https' and parsed.hostname=='127.0.0.1'
    def session(owner):
        ctx=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
        p=ctx.new_page();p.goto(origin+'/quant-lab');expect(p.locator('#auth')).to_be_visible()
        p.locator('#login').get_by_label('Username').fill(owner);p.locator('#login').get_by_label('Password').fill(fixture_password)
        p.locator('#login').get_by_role('button',name='Sign in',exact=True).click();expect(p.locator('#t-home')).to_contain_text('ওয়াচলিস্ট',timeout=10000)
        return ctx,p
    def open_chart(p,add=False):
        from pg_workspace_browser import _open_quant_page
        _open_quant_page(p,"Portfolio")
        expect(p.locator("#portfolioStatus")).to_contain_text("manual holdings")
        if add:
            p.locator('#watch [name=symbol]').fill('DRAWFIXTURE')
            with p.expect_response(lambda r:r.url.endswith('/api/workspace/watchlist/add')) as added:
                p.locator('#watch button').click()
            assert added.value.ok,added.value.text()
            expect(p.locator('#watchlist')).to_contain_text('DRAWFIXTURE')
        p.locator('#watchlist').get_by_role('button',name='DRAWFIXTURE',exact=False).first.click()
        expect(p.locator('#quantInstrumentStatus')).to_contain_text('stored daily observations')
        p.locator('#quantChartOpen').click();expect(p.locator('#quantMathDrawings')).to_be_visible()
        expect(p.locator('#quantDrawStatus')).to_contain_text('Saved drawings loaded')
        expect(p.locator('#quantChartPlot .gb-chart-plot')).to_be_visible()
    ctx,p=session('alice');errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
    try:
        open_chart(p,True)
        observed=p.evaluate('JSON.stringify(quantInstrumentChart.bars)')
        plot=p.locator('#quantChartPlot .gb-chart-plot');chart=p.locator('#quantChartPlot')
        p.locator('#quantDrawClear').click()
        for ident,kind,points in (
            ('quantDrawHorizontal','horizontal',[(100,100)]),('quantDrawTrend','trendline',[(90,145),(155,105)]),
            ('quantDrawVertical','vertical',[(100,160)]),('quantDrawRange','range',[(95,100),(170,155)]),
            ('quantDrawRectangle','rectangle',[(90,160),(180,100)]),('quantDrawFib','fibonacci',[(90,155),(170,92)]),
            ('quantDrawChannel','channel',[(95,180),(173,120),(126,95)])):
            p.locator('#'+ident).click()
            for x,y in points:plot.click(position={'x':x,'y':y})
            expect(p.locator('#quantDrawStatus')).to_contain_text('Drawing anchored locally')
            assert p.evaluate('quantInstrumentChart.drawings.at(-1).kind')==kind
            shape=chart.locator(f'[data-drawing-kind="{kind}"]').first
            expect(shape).to_be_attached();expect(chart.locator('svg').first).to_be_visible()
            assert shape.evaluate("e=>e.getAttribute('stroke')&&Array.from(e.attributes).filter(a=>['x1','x2','y1','y2','x','y','width','height'].includes(a.name)).every(a=>Number.isFinite(Number(a.value)))")
        assert p.evaluate('quantInstrumentChart.drawings.length')==7
        expect(chart.locator('[data-drawing-kind="channel"]')).to_have_count(2)
        expect(chart.locator('[data-drawing-kind="fibonacci"]')).to_have_count(7)
        for text in ('Vertical timestamp:', 'Price/date range','Rectangle zone','Fibonacci retracement','Parallel channel','boundary touches'):
            expect(chart.locator('.gb-chart-measurements')).to_contain_text(text)
        drawings=p.evaluate('structuredClone(quantInstrumentChart.drawings)')
        math=p.evaluate('quantInstrumentChart.drawings.map(d=>deskDrawingMath(d,quantInstrumentChart.bars))')
        a,b=drawings[5]['anchors'];levels=math[5]['levels'];assert abs(levels[3]['price']-(a['price']+b['price'])/2)<1e-8
        a,b,c=drawings[6]['anchors'];assert abs(math[6]['width']-abs(c['price']-(a['price']+(b['price']-a['price'])/(b['time_ms']-a['time_ms'])*(c['time_ms']-a['time_ms']))))<1e-8
        assert p.evaluate('JSON.stringify(quantInstrumentChart.bars)')==observed
        chart.get_by_role('button',name='Undo drawing',exact=True).click();assert p.evaluate('quantInstrumentChart.drawings.length')==6
        chart.get_by_role('button',name='Redo drawing',exact=True).click();assert p.evaluate('structuredClone(quantInstrumentChart.drawings)')==drawings
        with p.expect_response(lambda r:r.url.endswith('/api/workspace/charts/drawings/save')) as saved:
            p.locator('#quantDrawSave').click()
        assert saved.value.ok,saved.value.text();receipt=saved.value.json();assert receipt['drawings']==drawings
        expect(p.locator('#quantDrawStatus')).to_contain_text('Drawings saved')
        scope={'instrument_id':receipt['instrument_id']};uid=p.request.get(origin+'/api/auth/me').json()['uid']
        headers={'Origin':origin,'X-GB-Principal':uid};route=origin+'/api/workspace/charts/drawings/save'
        for malformed in [dict(kind='brush',anchors=[drawings[0]['anchors'][0]]),dict(kind='channel',anchors=drawings[6]['anchors'][:2])]:
            response=p.request.post(route,headers=headers,data={**scope,'revision':receipt['revision'],'drawings':[malformed]})
            assert response.status==400,response.text()
        stale=p.request.post(route,headers=headers,data={**scope,'revision':receipt['revision']-1,'drawings':[]});assert stale.status==400,stale.text()
        stale_headers={**headers,'X-GB-Principal':'00000000-0000-0000-0000-000000000001'}
        assert p.request.post(origin+'/api/workspace/charts/drawings/read',headers=stale_headers,data=scope).status==409
        assert p.request.post(route,headers=stale_headers,data={**scope,'revision':receipt['revision'],'drawings':[]}).status==409
        assert not errors,errors
    finally:ctx.close()
    fresh,p=session('alice')
    try:
        open_chart(p);assert p.evaluate('structuredClone(quantInstrumentChart.drawings)')==drawings
        assert p.evaluate('quantInstrumentChart.drawings.map(d=>deskDrawingMath(d,quantInstrumentChart.bars))')==math
        expect(p.locator('#quantChartPlot [data-drawing-kind="fibonacci"]')).to_have_count(7)
    finally:fresh.close()
    other,p=session('bob')
    try:
        uid=p.request.get(origin+'/api/auth/me').json()['uid'];headers={'Origin':origin,'X-GB-Principal':uid}
        response=p.request.post(origin+'/api/workspace/charts/drawings/read',headers=headers,data=scope)
        assert response.ok and response.json()=={**scope,'revision':0,'drawings':[]},response.text()
    finally:other.close()
    print('ACTUAL MOBILE MATH DRAWINGS PASS: 7 kinds, canonical anchors and measurement, raw bars unchanged, undo/redo, owner PG save/fresh reopen, malformed/stale/foreign fenced',flush=True)

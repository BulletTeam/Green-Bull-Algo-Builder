"""Actual HTTPS/PG saved chart selection -> Workbench -> pinned sheet."""
from decimal import Decimal
from playwright.sync_api import expect


def exercise_pinned_chart_range_browser(page,origin):
    def add(name):
        page.locator('#dockTools').get_by_role('button',name=name,exact=True).click()
        return page.locator('#dockCanvas article').filter(has=page.get_by_text(name,exact=True))
    sheet=add('Research Spreadsheet');work=add('Cross-tool Data Workbench')
    work.get_by_role('button',name='Load saved research snapshots',exact=True).first.click()
    picker=work.get_by_label('Saved research snapshot',exact=True).first
    options=picker.locator('option').filter(has_text='NSE:FIXTUREB')
    expect(options.first).to_be_attached();rid=options.first.get_attribute('value');picker.select_option(rid)
    scope=work.locator('section').filter(has=page.get_by_text('Map a saved chart selection',exact=True))
    def tamper(route):
        response=route.fetch();body=response.json();body['evidence_sha256']='0'*64
        route.fulfill(response=response,json=body)
    endpoint=origin+'/api/workspace/research/read'
    page.route(endpoint,tamper)
    scope.get_by_role('button',name='Load exact saved chart range',exact=True).click()
    expect(scope).to_contain_text('Saved chart scope or digest mismatch')
    expect(scope.get_by_role('button',name='Use exact chart range',exact=True)).to_be_disabled()
    page.unroute(endpoint,tamper)
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/research/read')) as received:
        scope.get_by_role('button',name='Load exact saved chart range',exact=True).click()
    assert received.value.ok,received.value.text()
    saved=received.value.json();bars=saved['report']['bars'];assert len(bars)>=13 and saved['private']
    expect(scope.get_by_role('img',name='Exact saved report chart selection')).to_be_visible()
    first=scope.get_by_label('Chart range first observed row',exact=True);last=scope.get_by_label('Chart range last observed row',exact=True)
    first.focus();first.press('Home');last.focus();last.press('End')
    expect(scope.get_by_role('button',name='Use exact chart range',exact=True)).to_be_disabled()
    last.press('Home');last.press('ArrowRight');last.press('ArrowRight')
    expect(last).to_have_attribute('aria-valuetext',bars[2]['day'])
    scope.get_by_role('button',name='Use exact chart range',exact=True).click()
    expect(work.get_by_label('Dataset first observation',exact=True)).to_have_value(bars[0]['day'])
    expect(work.get_by_label('Dataset last observation',exact=True)).to_have_value(bars[2]['day'])
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/dataset')) as response:
        work.get_by_role('button',name='Preview saved dataset',exact=True).click()
    assert response.value.ok,response.value.text()
    result=response.value.json();assert result['report_id']==rid and result['evidence_sha256']==saved['evidence_sha256'] and result['rows']==bars[:3]
    # Changing visual selection invalidates old preview; no stale map.
    last.press('ArrowRight')
    work.get_by_role('button',name='Map dataset to sheet',exact=True).click()
    expect(work).to_contain_text('Choose sheet and preview data')
    scope.get_by_role('button',name='Use exact chart range',exact=True).click()
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/dataset')) as response:
        work.get_by_role('button',name='Preview saved dataset',exact=True).click()
    assert response.value.ok,response.value.text();r=response.value.json();assert r['rows']==bars[:4] and r['evidence_sha256']==saved['evidence_sha256']
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/snapshot')) as mapped:
        work.get_by_role('button',name='Map dataset to sheet',exact=True).click()
    assert mapped.value.ok,mapped.value.text();assert mapped.value.request.post_data_json['report_ids']==[rid]
    expect(sheet.get_by_label('Cell B1',exact=True)).to_have_value(bars[0]['day'])
    expect(sheet.get_by_label('Cell B4',exact=True)).to_have_value(bars[3]['day'])
    expect(sheet.get_by_label('Cell C1',exact=True)).to_have_value('=GB.CLOSEAT(A1,B1)')
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/snapshot')) as calculated:
        sheet.get_by_role('button',name='Calculate sheet',exact=True).click()
    assert calculated.value.ok,calculated.value.text()
    expect(sheet.get_by_label('Cell C1',exact=True).locator('..').locator('output')).not_to_have_text('Unavailable')
    assert Decimal(sheet.get_by_label('Cell C1',exact=True).locator('..').locator('output').inner_text())==Decimal(bars[0]['close'])
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    print('PINNED SAVED CHART RANGE BROWSER PASS: actual immutable report/hash, selected observed dates, stale map invalidation, exact sheet values and owner receipt',flush=True)

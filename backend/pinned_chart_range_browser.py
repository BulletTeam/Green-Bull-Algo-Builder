"""Actual HTTPS/PG saved chart selection -> Workbench -> pinned sheet."""
from decimal import Decimal
from playwright.sync_api import expect


def exercise_pinned_chart_range_browser(page,origin):
    def add(name):
        page.locator('#dockTools').get_by_role('button',name=name,exact=True).click()
        return page.locator('#dockCanvas article').filter(has=page.get_by_text(name,exact=True))
    sheet=add('Research Spreadsheet');terminal_id=sheet.get_attribute('data-panel')
    sheet=page.locator(f'#dockCanvas [data-panel="{terminal_id}"]');work=add('Cross-tool Data Workbench')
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
    # Re-preview the already mapped source, then highlight explicitly without
    # replacing any destination cells or saving/mutating either artifact.
    work.get_by_role('button',name='Load saved research snapshots',exact=True).first.click()
    picker=work.get_by_label('Saved research snapshot',exact=True).first
    expect(picker.locator('option').filter(has_text='NSE:FIXTUREB').first).to_be_attached()
    picker.select_option(rid)
    work.get_by_label('Dataset first observation',exact=True).fill(bars[0]['day'])
    work.get_by_label('Dataset last observation',exact=True).fill(bars[3]['day'])
    work.get_by_role('button',name='Preview saved dataset',exact=True).click()
    highlight=work.get_by_role('button',name='Highlight mapped '+bars[0]['day'],exact=True)
    expect(highlight).to_be_visible()
    keep=sheet.get_by_label('Cell B1',exact=True).input_value()
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/snapshot')) as checked:
        highlight.click()
    assert checked.value.ok,checked.value.text()
    assert checked.value.request.post_data_json['report_ids']==[rid]
    expect(sheet.locator('.dock-linked-target-cell')).to_have_count(4)
    expect(work.locator('.dock-linked-source-row')).to_have_count(1)
    expect(highlight).to_have_attribute('aria-current','true')
    expect(sheet.get_by_label('Cell B1',exact=True)).to_have_value(keep)
    assert sheet.locator('.dock-linked-target-cell').first.get_attribute('data-linked-evidence')==saved['evidence_sha256']
    sheet.get_by_label('Cell B1',exact=True).fill('2020-01-01')
    expect(sheet.locator('.dock-linked-target-cell')).to_have_count(0)
    expect(work.locator('.dock-linked-source-row')).to_have_count(0)
    highlight.click()
    expect(work).to_contain_text('No exact visible mapped row')
    expect(sheet.get_by_label('Cell B1',exact=True)).to_have_value('2020-01-01')
    sheet.get_by_label('Cell B1',exact=True).fill(keep)
    print('PINNED MAPPED DAILY HIGHLIGHT PASS: exact source digest and row, four visible destination cells, unchanged source/sheet, edit invalidates',flush=True)

    # Existing disposable PG suite saved one selected FIXTUREB scan snapshot.
    # Map it to a separate worksheet so daily source and destination stay intact.
    page.locator('#dockTools').get_by_role('button',name='Research Spreadsheet',exact=True).click()
    scan_sheet=page.locator('#dockCanvas article').filter(has=page.get_by_text('Research Spreadsheet',exact=True)).last
    scan_id=scan_sheet.get_attribute('data-panel')
    work.get_by_role('button',name='Load selected scan datasets',exact=True).click()
    source=work.get_by_label('Saved selected scan dataset',exact=True)
    option=source.locator('option').nth(1);expect(option).to_be_attached()
    scan_rid=option.get_attribute('value')
    source.select_option(scan_rid)
    work.get_by_label('Destination scan sheet',exact=True).select_option(scan_id)
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/dataset/scan')) as selected:
        work.get_by_role('button',name='Preview exact scan mapping',exact=True).click()
    assert selected.value.ok,selected.value.text()
    scan_map=selected.value.json();assert scan_map['cells']['A1']=='NSE:FIXTUREB'
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/snapshot')) as mapped_scan:
        work.get_by_role('button',name='Map pinned scan rows to sheet',exact=True).click()
    assert mapped_scan.value.ok,mapped_scan.value.text()
    expect(scan_sheet.get_by_label('Cell A1',exact=True)).to_have_value('NSE:FIXTUREB')
    work.get_by_role('button',name='Load selected scan datasets',exact=True).click()
    source=work.get_by_label('Saved selected scan dataset',exact=True)
    expect(source.locator('option').nth(1)).to_be_attached()
    source.select_option(scan_rid)
    work.get_by_label('Destination scan sheet',exact=True).select_option(scan_id)
    work.get_by_role('button',name='Preview exact scan mapping',exact=True).click()
    highlight_scan=work.get_by_role('button',name='Highlight mapped FIXTUREB',exact=True);expect(highlight_scan).to_be_visible()
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/snapshot')) as checked_scan:
        highlight_scan.click()
    assert checked_scan.value.ok,checked_scan.value.text()
    expect(scan_sheet.locator('.dock-linked-target-cell')).to_have_count(6)
    assert scan_sheet.locator('.dock-linked-target-cell').first.get_attribute('data-linked-evidence')==scan_map['evidence_sha256']
    expect(work.locator('.dock-linked-source-row')).to_have_count(1)
    scan_sheet.get_by_label('Cell C1',exact=True).fill('1')
    expect(scan_sheet.locator('.dock-linked-target-cell')).to_have_count(0)
    highlight_scan.click();expect(work).to_contain_text('No exact visible mapped row')
    expect(scan_sheet.get_by_label('Cell C1',exact=True)).to_have_value('1')
    scan_sheet.get_by_label('Cell C1',exact=True).fill(scan_map['cells']['C1'])
    print('PINNED MAPPED SCAN HIGHLIGHT PASS: exact selected row/hash and six unchanged literal cells; edit clears and prevents stale highlighting',flush=True)

    # Actual captured graph Workbench row highlights both exact linked cells;
    # terminal data is the same owner-pinned daily receipt, never latest.
    page.locator('#dockTools').get_by_role('button',name='Research Spreadsheet',exact=True).click()
    linked=page.locator('#dockCanvas article').filter(has=page.get_by_text('Research Spreadsheet',exact=True)).last
    linked_id=linked.get_attribute('data-panel')
    formula=f'=GB.CELL("{terminal_id}","C1")'
    linked.get_by_label('Cell A1',exact=True).fill(formula)
    page.locator('#dockRefresh').click()
    linked=page.locator(f'#dockCanvas [data-panel="{linked_id}"]')
    sheet=page.locator(f'#dockCanvas [data-panel="{terminal_id}"]')
    scope=work.locator('section').filter(has=page.get_by_text('Linked Sheet typed range → Workbench chart',exact=True))
    scope.get_by_label('Linked source target sheet',exact=True).select_option(linked_id)
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/graph')) as captured:
        scope.get_by_role('button',name='Capture exact linked Sheet series chart',exact=True).click()
    assert captured.value.ok,captured.value.text()
    expect(scope.get_by_role('img',name='Linked Sheet Stored close (INR) — exact selected cells')).to_be_visible()
    show=scope.get_by_role('button',name='Highlight exact linked A1',exact=True)
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/graph')) as rechecked:
        show.click()
    assert rechecked.value.ok and rechecked.value.json()['evidence_sha256']==captured.value.json()['evidence_sha256']
    expect(show).to_have_attribute('aria-current','true')
    expect(sheet.locator('.dock-linked-target-cell')).to_have_count(1)
    expect(linked.locator('.dock-linked-target-cell')).to_have_count(1)
    expect(scope.locator('.dock-linked-source-row')).to_have_count(1)
    mark=show.get_attribute('data-linked-evidence')
    assert mark and len(mark)==64
    assert sheet.locator('.dock-linked-target-cell').get_attribute('data-linked-evidence')==mark
    assert linked.locator('.dock-linked-target-cell').get_attribute('data-linked-evidence')==mark
    expect(linked.get_by_label('Cell A1',exact=True)).to_have_value(formula)
    expect(sheet.get_by_label('Cell C1',exact=True)).to_have_value('=GB.CLOSEAT(A1,B1)')
    from pg_workspace_browser import _open_quant_page
    _open_quant_page(page,"Home")
    expect(page.locator('#t-quant-labs')).to_be_hidden()
    expect(page.locator('#dockCanvas .dock-linked-target-cell')).to_have_count(0)
    expect(page.locator('#dockCanvas .dock-linked-source-row')).to_have_count(0)
    _open_quant_page(page,"Labs")
    expect(page.locator('#t-quant-labs')).to_be_visible()
    show.click();expect(show).to_have_attribute('aria-current','true')
    # Actual captured typed Graph range -> grouped Workbench pivot. Group
    # action is local on exact immutable capture, not a new market source.
    grouped=scope.get_by_role('button',name='Group selected captured typed rows',exact=True)
    grouped.click()
    grouped_chart=scope.get_by_role('img',name='Captured typed pivot — Arithmetic mean close (INR)',exact=True)
    expect(grouped_chart).to_be_visible()
    expect(scope).to_contain_text('1 captured rows · 1 groups · INR')
    expect(scope).to_contain_text('Grouped pivot SHA-256')
    expect(scope).to_contain_text('Arithmetic mean close (INR)')
    linked.get_by_label('Cell A1',exact=True).fill('1')
    expect(grouped_chart).to_have_count(0)
    expect(grouped).to_be_disabled()
    expect(scope).to_contain_text('Captured range changed; capture again before grouping.')
    print('CAPTURED TYPED PIVOT BROWSER PASS: exact graph source, grouped INR chart and stale invalidation',flush=True)
    expect(page.locator('#dockCanvas .dock-linked-target-cell')).to_have_count(0)
    expect(scope.locator('.dock-linked-source-row')).to_have_count(0)
    show.click();expect(scope).to_contain_text('Captured range changed; capture again before highlighting')
    expect(linked.get_by_label('Cell A1',exact=True)).to_have_value('1')
    print('LINKED TYPED WORKBENCH HIGHLIGHT PASS: actual immutable owner graph, exact visible source and target, unchanged formulas, edit clears',flush=True)

    # Actual complete grouped pivot -> empty Sheet via canonical transform and
    # snapshot evaluator. All selected rows stay represented, never truncated.
    page.locator('#dockTools').get_by_role('button',name='Research Spreadsheet',exact=True).click()
    pivot_sheet=page.locator('#dockCanvas article').filter(has=page.get_by_text('Research Spreadsheet',exact=True)).last
    pivot_id=pivot_sheet.get_attribute('data-panel')
    pivot_sheet=page.locator(f'#dockCanvas [data-panel="{pivot_id}"]')
    transform=work.locator('section').filter(has=page.get_by_text('Pinned dataset filter & pivot',exact=True))
    transform.get_by_role('button',name='Load saved research snapshots',exact=True).click()
    transform.get_by_label('Saved research snapshot',exact=True).select_option(rid)
    transform.get_by_label('Transform first observation',exact=True).fill(bars[0]['day'])
    transform.get_by_label('Transform last observation',exact=True).fill(bars[2]['day'])
    transform.get_by_label('Pivot group',exact=True).select_option('all')
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/dataset/transform')) as transformed:
        transform.get_by_role('button',name='Transform saved dataset',exact=True).click()
    assert transformed.value.ok,transformed.value.text()
    receipt=transformed.value.json();group=receipt['pivot'][0]
    assert group['observations']==3 and group['source_days']==[x['day'] for x in bars[:3]]
    pivot=work.locator('section').filter(has=page.get_by_text('Complete pivot group → formula-backed Sheet',exact=True)).last
    pivot.get_by_label('Complete pivot group',exact=True).select_option('all')
    pivot.get_by_label('Destination pivot sheet',exact=True).select_option(pivot_id)
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/sheet/snapshot')) as mapped:
        pivot.get_by_role('button',name='Map complete pivot group into empty sheet',exact=True).click()
    assert mapped.value.ok,mapped.value.text()
    checked=mapped.value.json();assert mapped.value.request.post_data_json['report_ids']==[rid]
    assert Decimal(checked['cells']['B12']['value']).quantize(Decimal('.00000001'))==Decimal(group['values']['close_mean'])
    assert {r['day'] for r in checked['lineage']['B12']}==set(group['source_days'])
    assert all(r['report_id']==rid and r['evidence_sha256']==saved['evidence_sha256'] for r in checked['lineage']['B12'])
    expect(pivot_sheet.get_by_label('Cell B12',exact=True)).to_have_value('=AVG(B5,B6,B7)')
    expect(pivot_sheet.get_by_label('Cell D2',exact=True)).to_have_value('sha256:'+group['input_rows_sha256'])
    expect(pivot_sheet.get_by_label('Cell F1',exact=True)).to_have_value('sha256:'+receipt['evidence_sha256'])
    expect(sheet.get_by_label('Cell C1',exact=True)).to_have_value('=GB.CLOSEAT(A1,B1)')
    print('COMPLETE PIVOT SHEET BROWSER PASS: selected full group, exact owner transform, Sheet aggregate and transitive pinned lineage',flush=True)

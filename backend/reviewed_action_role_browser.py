"""Targeted actual HTTPS PG role acceptance for Market Event Replay."""
from playwright.sync_api import expect
from pg_workspace_browser import _open_quant_page


def exercise_reviewed_action_role_browser(browser,origin):
    for username in ('alice','owner'):
        context=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
        page=context.new_page()
        try:
            page.goto(origin+'/quant-lab')
            login=page.locator('#login');login.get_by_label('Username').fill(username);login.get_by_label('Password').fill('ci-fixture-password-123')
            with page.expect_response(lambda r:r.url.endswith('/api/auth/login')) as signed:
                login.get_by_role('button',name='Sign in',exact=True).click()
            assert signed.value.ok,signed.value.text();expect(page.locator('#auth')).to_be_hidden()
            _open_quant_page(page,'Labs');page.locator('#dockKind').select_option('stock');page.locator('#dockNew').click()
            page.get_by_label('Catalog symbol prefix',exact=True).fill('FIXTUREA')
            page.get_by_role('button',name='Find instruments',exact=True).click()
            page.get_by_role('button',name='Add FIXTUREA',exact=True).click()
            page.locator('#dockTools').get_by_role('button',name='Market Event Replay',exact=True).click()
            panel=page.locator('#dockCanvas article').filter(has=page.get_by_text('Market Event Replay',exact=True))
            with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/financial-history')) as result:
                panel.get_by_role('button',name='Read reported financial history',exact=True).click()
            assert result.value.ok,result.value.text();archive=result.value.json()['action_history']
            if username=='alice':
                assert archive['status']=='owner_scope_required' and not archive['events']
                expect(panel).to_contain_text('Owner-only reviewed archive; unavailable to this workspace role.')
            else:
                assert archive['status']=='available' and archive['events'][0]['ex_day']=='2026-01-05'
                expect(panel.get_by_label('Reviewed corporate action event',exact=True)).to_be_visible()
                expect(panel).to_contain_text('Exact event payload SHA-256 '+archive['events'][0]['event_digest'])
                expect(panel).to_contain_text('2026-01-06')
                assert not archive['identity_verified'] and not archive['point_in_time_verified']
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        finally:context.close()
    print('REVIEWED ACTION ROLE BROWSER PASS: real owner exact archive event and trader explicit unavailable; strict raw close scope',flush=True)

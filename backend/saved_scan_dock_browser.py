"""Actual authenticated normal Quant Lab saved scan dock acceptance."""
from playwright.sync_api import expect
from pg_workspace_browser import _open_quant_page


def exercise_saved_scan_dock_browser(page,origin,saved):
    _open_quant_page(page,'Labs')
    pages=[]
    def track(request):
        if request.url.endswith('/api/workspace/scans/run'):pages.append(request.post_data_json)
    page.on('request',track)
    try:
        page.locator('#dockKind').select_option('stock');page.locator('#dockNew').click()
        page.locator('#dockTools').get_by_role('button',name='Saved Advanced Scan / Reverse Search',exact=True).click()
        panel=page.locator('#dockCanvas article').filter(has=page.get_by_text('Saved Advanced Scan / Reverse Search',exact=True))
        expect(panel).to_contain_text('independent of Lab master selection')
        expect(panel.get_by_role('button',name='Run pinned saved scan',exact=True)).to_be_disabled()
        panel.get_by_role('button',name='Load my saved scan revisions',exact=True).click()
        panel.get_by_label('Docked saved scan revision',exact=True).select_option(saved['scan_id'])
        expect(panel).to_contain_text(saved['digest']);assert not pages
        with page.expect_response(lambda r:r.url.endswith('/api/workspace/scans/run')) as response:
            panel.get_by_role('button',name='Run pinned saved scan',exact=True).click()
        assert response.value.ok,response.value.text()
        result=response.value.json();assert response.value.request.post_data_json==dict(scan_id=saved['scan_id'],criteria=None,after=None)
        assert result['criteria']==saved['criteria'] and not result['execution_eligible']
        expect(panel).to_contain_text('Exact saved scan page verified.')
        expect(panel).to_contain_text(result['criteria_sha256']);expect(panel).to_contain_text(result['evidence_sha256'])
        expect(panel).to_contain_text('NSE:FIXTUREB')
        assert len(pages)==1
        page.locator('#dockProjectName').fill('Quant pinned scan fixture project')
        with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/projects/save')) as persisted:
            page.locator('#dockSaveAs').click()
        assert persisted.value.ok,persisted.value.text()
        body=persisted.value.request.post_data_json;ref=body['layout']['labs'][-1]['panels'][0]['saved_scan_ref']
        assert ref==dict(scan_id=saved['scan_id'],digest=saved['digest'])
        pid=persisted.value.json()['project_id']
        page.locator('#dockListProjects').click();page.locator('#dockProjects').select_option(pid)
        with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/projects/read')) as restored:
            page.locator('#dockOpenProject').click()
        assert restored.value.ok,restored.value.text()
        expect(page.locator('#dockProjectStatus')).to_contain_text('Opened project Quant pinned scan fixture project')
        expect(panel).to_contain_text(saved['digest'])
        expect(panel.get_by_role('button',name='Run pinned saved scan',exact=True)).to_be_disabled();assert len(pages)==1
        panel.get_by_role('button',name='Load my saved scan revisions',exact=True).click()
        expect(panel.get_by_label('Docked saved scan revision',exact=True)).to_have_value(saved['scan_id'])
        assert len(pages)==1
        with page.expect_response(lambda r:r.url.endswith('/api/workspace/scans/run')) as reopened:
            panel.get_by_role('button',name='Run pinned saved scan',exact=True).click()
        assert reopened.value.ok and reopened.value.json()['criteria_sha256']==result['criteria_sha256']
        expect(panel).to_contain_text('Exact saved scan page verified.')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        print('DOCKED SAVED SCAN BROWSER PASS: explicit owner source, no auto-run, same criteria/hash, private project reopen and ordinary mobile controls',flush=True)
    finally:page.remove_listener('request',track)
    _open_quant_page(page,'Scan')

"""Real Chromium controls + explicit synthetic archived-close API fixture.

Actual owner-authenticated PostgreSQL route is separately covered by
pg_derivative_ci. No external service is contacted here.
"""
import os
from playwright.sync_api import sync_playwright,expect
from lab_artifacts_browser import HTML,Fixture
from test_market_workbench import bundle,DAY,EXP
from gb_backend.ai.derivative_research import historical_research
from gb_backend.ai.research_evidence import canonical


class HistoricalFixture(Fixture):
    def api(self,path,b):
        base='/api/workspace/labs/options/history/'
        if not path.startswith(base):return super().api(path,b)
        if b.get('account_id') is not None:return dict(error='central fixture only')
        common=dict(account_id=None,underlying=b['underlying'],archive_source=True,live=False,execution_eligible=False)
        if path.endswith('/expiries'):r=dict(common,year=b['year'],month=b['month'],expiries=[EXP])
        elif path.endswith('/contracts'):
            ct=bundle()['items'][0]['contract'];r=dict(common,expiry=EXP,prefix=b['prefix'],after=b['after'],next=None,contracts=[dict(ct,label='Fixture CE')])
        else:
            data=bundle();data['items']=data['items'][:1];report=historical_research(data,b['assumptions'])
            r=dict(common,report=report,central_read_at='fixture',acquired_at=None)
        r['evidence_sha256']=canonical(r)[1];return r


def run():
    with sync_playwright() as pw:
        binary=os.environ.get('GB_CHROMIUM')
        browser=pw.chromium.launch(headless=True,**({'executable_path':binary} if binary else {}))
        page=browser.new_page(viewport=dict(width=390,height=844));errs=[]
        page.on('pageerror',lambda e:errs.append(str(e)));page.expose_function('fixtureApi',HistoricalFixture().api)
        page.set_content(HTML);page.locator('#dockKind').select_option('options');page.locator('#dockNew').click()
        page.locator('#dockTools').get_by_role('button',name='Historical LTP Accuracy Replay',exact=True).click()
        panel=page.locator('#dockCanvas article').filter(has=page.get_by_text('Historical LTP Accuracy Replay',exact=True))
        panel.get_by_label('Historical data source').select_option('archive')
        panel.get_by_label('Expiry year',exact=True).fill('2025');panel.get_by_label('Expiry month',exact=True).fill('1')
        panel.get_by_role('button',name='Load historical expiries',exact=True).click();panel.get_by_label('Listed expiry').select_option(EXP)
        panel.get_by_label('Strike prefix',exact=True).fill('100');panel.get_by_role('button',name='Load listed contracts',exact=True).click()
        panel.get_by_role('checkbox',name='Fixture CE',exact=True).check()
        panel.get_by_label('Historical session',exact=True).fill(DAY);panel.get_by_label('Fixed assumed IV %',exact=True).fill('20');panel.get_by_label('Assumed rate %',exact=True).fill('5')
        panel.get_by_role('button',name='Read completed historical session',exact=True).click()
        detail=panel.get_by_text('Historical premium decomposition · NSE-NIFTY-09Jan25-100-CE',exact=True)
        expect(detail).to_be_visible();detail.click()
        expect(panel).to_contain_text('Eligible consecutive pairs 1 · skipped gaps 1 · unmatched spot 0')
        expect(panel).to_contain_text('Unexplained change')
        expect(panel).to_contain_text('not a causal volatility estimate')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth') and not errs,errs
        browser.close();print('HISTORICAL PREMIUM ATTRIBUTION BROWSER PASS (explicit archived-close fixture, real controls and component table)')

if __name__=='__main__':run()

"""Real Workspace controls with explicit synthetic fixture API responses."""
import os
from playwright.sync_api import sync_playwright,expect
from lab_artifacts_browser import HTML,Fixture,BARS,ID
from test_market_workbench import bundle,DAY,EXP,CE,PE
from gb_backend.ai.market_workbench import price_equation,financial_history,transaction_cost,seal
from gb_backend.ai.derivative_research import historical_research
from gb_backend.web.desk import lab_dock, styles

class MarketFixture(Fixture):
    def api(self,path,b):
        if path.endswith('/equation'):return price_equation([dict(exchange=x['exchange'],symbol=x['symbol'],source='fixture',bars=BARS) for x in b['members']],b['assumptions'])
        if path.endswith('/financial-history'):
            fact=dict(dataset='info',metric='pe',value='12.5',source='fixture',observed_at='2025-01-05T12:00:00+05:30',published_day=None,period='2024-12-31',version='a'*64,unit='ratio')
            cutoff=b.get('through_day'); rows=[x for x in BARS if not cutoff or x['day']<=cutoff]
            from gb_backend.ai.reviewed_action_replay import reviewed_action_replay,unavailable
            from test_reviewed_action_replay import observation
            archive=unavailable('owner_scope_required')
            if getattr(self,'owner_action_fixture',False):
                archive=reviewed_action_replay(rows,dict(status='available',observations=[observation()],window_first=rows[0]['day'],window_last=rows[-1]['day'],cutoff='2025-02-01T00:00:00Z',truncated=False))
            return seal(dict(report=financial_history(rows,[fact] if not cutoff or cutoff>='2025-01-05' else []),action_history=archive,truncated=[],through_day=cutoff))
        if path.endswith('/cost'):return transaction_cost(b['assumptions'])
        if path.endswith('/brokers'):return dict(items=[dict(provider='groww',configured=True,account='fixture',id=ID)])
        if path.endswith('/history/expiries'):
            r=seal(dict(b,expiries=[EXP]))
            if getattr(self,'bad_catalog',False):r['account_id']='other-account'
            return r
        if path.endswith('/history/contracts'):return seal(dict(b,contracts=[x['contract'] for x in bundle()['items']],next=None))
        if path.endswith('/history/read'):
            assert b['contracts']==[CE,PE] and b['account_id']==ID
            return seal(dict(account_id=ID,acquired_at='2025-02-01T00:00:00Z',report=historical_research(bundle(),b['assumptions'])))
        return super().api(path,b)

def run():
    with sync_playwright() as pw:
        binary=os.environ.get('GB_CHROMIUM');browser=pw.chromium.launch(headless=True,**({'executable_path':binary,'args':['--no-sandbox']} if binary else {}))
        page=browser.new_page(viewport=dict(width=390,height=844),has_touch=True)
        page.set_content(HTML.replace(lab_dock.CSS,styles.CSS,1))
        control=page.locator('#dockNew')
        assert control.bounding_box()['height']>=44, 'Dock action lacks a 44px touch target'
        page.locator('#dockKind').focus()
        page.keyboard.press('Tab')
        expect(control).to_be_focused()
        expect(control).to_have_css('outline-color','rgb(165, 237, 185)')
        expect(control).to_have_css('outline-width','2px')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.emulate_media(reduced_motion='reduce')
        expect(control).to_have_css('transition-property','none')
        expect(control).to_have_css('animation-name','none')
        page.emulate_media(reduced_motion='no-preference')
        expect(control).to_have_css('transition-property','background-color, border-color, box-shadow')
        page.set_viewport_size(dict(width=1200,height=844))
        assert len(page.locator('.dock-shell').evaluate("(el)=>getComputedStyle(el).gridTemplateColumns.split(' ')"))==2
        page.set_viewport_size(dict(width=390,height=844))
        assert len(page.locator('.dock-shell').evaluate("(el)=>getComputedStyle(el).gridTemplateColumns.split(' ')"))==1
        page.close()
        page=browser.new_page(viewport=dict(width=390,height=844),has_touch=True);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        fixture=MarketFixture();page.expose_function('fixtureApi',fixture.api);page.set_content(HTML)
        page.locator('#dockKind').select_option('portfolio');page.locator('#dockNew').click();page.get_by_role('button',name='Find instruments',exact=True).click();page.get_by_role('button',name='Add FIXTURE',exact=True).click()
        page.evaluate("""() => {
          const original=window.fixtureApi;
          window.fixtureApi=(path,body)=>path.endsWith('/labs/save')
            ? new Promise(resolve=>{window.releaseDockSave=()=>resolve(original(path,body));})
            : original(path,body);
        }""")
        page.locator('#dockSave').click()
        expect(page.locator('#dockLoad')).to_be_disabled()
        expect(page.locator('#dockSaveAs')).to_be_disabled()
        page.evaluate("window.releaseDockSave()")
        expect(page.locator('#dockStatus')).to_contain_text('Saved revision')
        expect(page.locator('#dockLoad')).to_be_enabled()
        def add(name):
            page.locator('#dockTools').get_by_role('button',name=name,exact=True).click();return page.locator('#dockCanvas .dock-panel').filter(has=page.get_by_text(name,exact=True))
        eq=add('Market Equation Workbench');eq.get_by_role('button',name='Calculate market equation').click();expect(eq).to_contain_text('112.00000000');expect(eq.locator('svg')).to_be_visible()
        eq.get_by_label('Coefficient NSE:FIXTURE').fill('2');expect(eq).not_to_contain_text('112.00000000');eq.get_by_role('button',name='Calculate market equation').click();expect(eq).to_contain_text('224.00000000')
        val=add('Earnings & Valuation Bands');val.get_by_role('button',name='Read reported financial history').click();expect(val).to_contain_text('12.5');expect(val.locator('svg')).to_be_visible();val.get_by_label('Completed IST day (optional)').fill('2025-01-04');val.get_by_role('button',name='Read reported financial history').click();expect(val).to_contain_text('Evidence cutoff: 2025-01-04');expect(val).not_to_contain_text('12.5')
        event=add('Market Event Replay');event.get_by_role('button',name='Read reported financial history').click();expect(event).to_contain_text('acquisition · 2025-01-05');expect(event.locator('svg')).to_be_visible()
        expect(event).to_contain_text('Owner-only reviewed archive; unavailable to this workspace role.')
        fixture.owner_action_fixture=True;event.get_by_role('button',name='Read reported financial history').click()
        expect(event.get_by_label('Reviewed corporate action event',exact=True)).to_be_visible()
        expect(event).to_contain_text('Exact event payload SHA-256 '+'a'*64)
        expect(event).to_contain_text('corporate-action adjustment, causation and point-in-time certification are not inferred')
        fixture.owner_action_fixture=False
        cost=add('Transaction Cost & Execution Quality');
        for label,value in [('Units','2'),('Assumed reference price','10'),('Assumed fill price','11'),('Brokerage per fill','1'),('Sell turnover charge %','0'),('Additional cost','0')]:cost.get_by_label(label,exact=True).fill(value)
        cost.get_by_role('button',name='Calculate hypothetical cost').click();expect(cost).to_contain_text('3.00000000')
        page.locator('#dockKind').select_option('options');page.locator('#dockNew').click();h=add('Historical LTP Accuracy Replay');h.get_by_role('button',name='Load authorized history accounts').click();h.get_by_label('Authorized Groww account').select_option(ID);h.get_by_label('Expiry year').fill('2025');h.get_by_label('Expiry month').fill('1');h.get_by_role('button',name='Load historical expiries').click();h.get_by_label('Listed expiry').select_option(EXP);h.get_by_role('button',name='Load listed contracts').click();h.get_by_label(CE,exact=True).check();h.get_by_label(PE,exact=True).check();h.get_by_label('Historical session').fill(DAY);h.get_by_label('Fixed assumed IV %').fill('20');h.get_by_label('Assumed rate %').fill('5');h.get_by_role('button',name='Read completed historical session').click();expect(h).to_contain_text('Observed versus modeled premium');expect(h.locator('svg')).to_have_count(2)
        def read_options(panel):
            panel.get_by_role('button',name='Load authorized history accounts').click();panel.get_by_label('Authorized Groww account').select_option(ID)
            panel.get_by_label('Expiry year').fill('2025');panel.get_by_label('Expiry month').fill('1');panel.get_by_role('button',name='Load historical expiries').click();panel.get_by_label('Listed expiry').select_option(EXP)
            panel.get_by_role('button',name='Load listed contracts').click();panel.get_by_label(CE,exact=True).check();panel.get_by_label(PE,exact=True).check();panel.get_by_label('Historical session').fill(DAY);panel.get_by_label('Fixed assumed IV %').fill('20');panel.get_by_label('Assumed rate %').fill('5');panel.get_by_role('button',name='Read completed historical session').click()
        straddle=add('Options Straddle & Synthetic Chart');read_options(straddle);expect(straddle).to_contain_text('Option pairs 3 · spot-matched 2');expect(straddle).to_contain_text('spot_unavailable');expect(straddle.locator('svg')).to_have_count(2)
        parity=add('Straddle & Model Parity');read_options(parity);expect(parity).to_contain_text('Option pairs without spot');expect(parity).to_contain_text('Descriptive parity residual (not executable)');expect(parity.locator('svg')).to_have_count(2)
        curve=parity.get_by_text('Historical selected-strike IV skew and parity-implied forward',exact=True)
        expect(curve).to_be_visible();curve.click()
        expect(parity).to_contain_text('Parity-implied forward')
        expect(parity).to_contain_text('no observed forward quote or multi-expiry term structure')
        exposure=add('Selected Option Exposure');read_options(exposure);expect(exposure).to_contain_text('Observed contract OI');expect(exposure).to_contain_text('Call volume');expect(exposure.locator('svg')).to_have_count(1)
        fixture.bad_catalog=True
        exposure.get_by_role('button',name='Load historical expiries').click()
        expect(exposure).to_contain_text('Historical expiry scope mismatch')
        expect(exposure.get_by_label('Listed expiry').locator('option')).to_have_count(1)
        fixture.bad_catalog=False
        exposure.get_by_role('button',name='Load historical expiries').click()
        expect(exposure.get_by_label('Listed expiry').locator('option')).to_have_count(2)
        assert not errors,errors;browser.close();print('MARKET WORKBENCH BROWSER PASS (fixture API)')
if __name__=='__main__':
    run()
    from option_attribution_browser import run as run_attribution
    run_attribution()

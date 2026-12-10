"""Focused Chromium regression using explicit synthetic API fixtures and real dock scripts.
Real PostgreSQL owner authorization is covered by pg_market_ci.py/pg_workspace_browser.py.
"""
import os
from playwright.sync_api import sync_playwright, expect
from gb_backend.ai.lab_layout import validate
from gb_backend.ai.research_artifacts import dataset, pinned_results, literal_csv, board
from gb_backend.ai.research_evidence import evidence,canonical
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk import lab_dock
from gb_backend.web.desk_chart_view import CHART_JS

ID='12345678-1234-4234-8234-123456789abc'
BARS=[dict(day=f'2025-01-{i:02}',open='100',high='130',low='90',close=str(100+i),volume='25',fetched_at='2025-02-01T00:00:00Z') for i in range(1,13)]
REPORT_SOURCE=dict(exchange='NSE',symbol='FIXTURE',timeframe='daily',bars=BARS,as_of=BARS[-1]['day'],live=False,execution_eligible=False)
REPORT=dict(report_id=ID,evidence_sha256=canonical(REPORT_SOURCE)[1],report=REPORT_SOURCE)
ITEM_REPORT=evidence(BARS,[])
ITEM=dict(exchange='NSE',symbol='FIXTURE',source='fixture',status='ok',evidence_sha256=canonical(ITEM_REPORT)[1],report=ITEM_REPORT)
HTML='<html><head><meta name="viewport" content="width=device-width, initial-scale=1"><style>'+lab_dock.CSS+'</style></head><body>'+lab_dock.HTML+'''<script>
const $=id=>document.getElementById(id);let epoch=1;
// about:blank fixture only; production uses browser secure-context UUIDs.
if(!crypto.randomUUID){let seq=1;crypto.randomUUID=()=>"12345678-1234-4234-8234-"+String(seq++).padStart(12,"0");}
function node(tag,text){const e=document.createElement(tag);e.textContent=text??'';return e;}
function labTable(host,headers,rows){const t=node('table','');const head=t.createTHead().insertRow();for(const h of headers)head.append(node('th',h));const b=t.createTBody();for(const row of rows){const tr=b.insertRow();for(const x of row)tr.append(node('td',x??'Unavailable'));}host.append(t);}
async function api(path,args,signal){const r=await fixtureApi(path,args??null);if(r.error)throw Error(r.error);return r;}
'''+CHART_JS+'\n'+lab_dock.JS+'</script></body></html>'

class Fixture:
    saved=None
    def api(self,path,b):
        try:
            if path=='/api/workspace/research/library':r=dict(items=[dict(report_id=ID,exchange='NSE',symbol='FIXTURE',timeframe='daily',as_of=BARS[-1]['day'])])
            elif path.endswith('/layout'):r=self.saved or dict(revision=0,layout=None)
            elif path.endswith('/catalog'):r=dict(items=[dict(exchange='NSE',symbol='FIXTURE')])
            elif path.endswith('/research/read'):r=REPORT if b['report_id']==ID else None
            elif path.endswith('/sheet/snapshot'):
                if b['report_ids']!=[ID]:raise ValueError('unknown report')
                r=dict(evaluate_sheet(b['cells'],pinned_results(b['members'],[REPORT])),snapshot_mode=True)
            elif path.endswith('/sheet/import'):r=dict(cells=literal_csv(b['csv']))
            elif path.endswith('/sheet'):r=evaluate_sheet(b['cells'],pinned_results(b['members'],[REPORT]))
            elif path.endswith('/dataset'):
                r=dataset(REPORT,b['start'],b['end']) if b['report_id']==ID else None
                if r and getattr(self,'mismatched_dataset',False):r['report_id']='stale-fixture'
            elif path.endswith('/scenario/board'):r=board(b['kind'],b['members'],b['draft'],b['branches'])
            elif path.endswith('/data'):r=dict(kind=b['kind'],results=[dict(symbol='FIXTURE',bars=BARS)] if b['members'] else [],live=False,execution_eligible=False)
            elif path.endswith('/evidence'):r=dict(items=[ITEM] if b['members'] else [],live=False,execution_eligible=False)
            elif path.endswith('/save'):r=self.saved=dict(revision=b['revision']+1,layout=validate(b['layout']))
            else:r=None
            return r if r is not None else dict(error='not found')
        except ValueError as e:return dict(error=str(e))


def run():
    fixture=Fixture()
    with sync_playwright() as pw:
        binary=os.environ.get('GB_CHROMIUM')
        browser=pw.chromium.launch(headless=True,**({'executable_path':binary,'args':['--no-sandbox']} if binary else {}))
        page=browser.new_page(viewport=dict(width=390,height=844),has_touch=True);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.expose_function("fixtureApi",fixture.api);page.set_content(HTML);page.locator('#dockKind').select_option('portfolio');page.locator('#dockNew').click()
        page.get_by_role('button',name='Find instruments',exact=True).click();page.get_by_role('button',name='Add FIXTURE',exact=True).click()
        def add(name):
            page.locator('#dockTools').get_by_role('button',name=name,exact=True).click()
            return page.locator('#dockCanvas .dock-panel').filter(has=page.get_by_text(name,exact=True))
        note=add('Research Notepad');note.get_by_label('Notebook title',exact=True).fill('Journal');note.get_by_label('Checklist item',exact=True).fill('Verify');note.get_by_role('button',name='Add checklist item',exact=True).click();note.get_by_label('Verify',exact=True).check()
        note.get_by_role('button',name='Load saved research snapshots',exact=True).click();note.get_by_label('Saved research snapshot',exact=True).select_option(ID);note.get_by_role('button',name='Link saved evidence',exact=True).click();expect(note).to_contain_text('Saved evidence '+ID)
        sheet=add('Research Spreadsheet');sheet.get_by_label('CSV literal values',exact=True).fill('1,2');sheet.get_by_role('button',name='Import CSV values',exact=True).click();expect(sheet.get_by_label('Cell A1',exact=True)).to_have_value('1')
        sheet.get_by_label('Cell F12',exact=True).fill('=SUM(A1:B1)');sheet.get_by_role('button',name='Calculate sheet',exact=True).click();expect(sheet.get_by_label('Cell F12',exact=True).locator('..').locator('output')).to_have_text('3')
        work=add('Cross-tool Data Workbench');work.get_by_role('button',name='Load saved research snapshots',exact=True).click();work.get_by_label('Saved research snapshot',exact=True).select_option(ID);work.get_by_label('Dataset first observation',exact=True).fill('2025-01-01');work.get_by_label('Dataset last observation',exact=True).fill('2025-01-02');fixture.mismatched_dataset=True
        work.get_by_role('button',name='Preview saved dataset',exact=True).click();expect(work).to_contain_text('Dataset evidence scope mismatch')
        expect(sheet.get_by_label('Cell A1',exact=True)).to_have_value('1')
        fixture.mismatched_dataset=False
        work.get_by_role('button',name='Preview saved dataset',exact=True).click();expect(work).to_contain_text('Saved evidence '+REPORT['evidence_sha256'])
        page.once('dialog',lambda d:d.accept());work.get_by_role('button',name='Map dataset to sheet',exact=True).click();expect(sheet.get_by_label('Cell C1',exact=True)).to_have_value('=GB.CLOSEAT(A1,B1)');sheet.get_by_role('button',name='Calculate sheet',exact=True).click();expect(sheet.get_by_label('Cell C1',exact=True).locator('..').locator('output')).to_have_text('101')
        scenario=add('What-if Comparison');scenario.get_by_label('Scenario branch name',exact=True).fill('Stress');scenario.get_by_label('Shock override NSE:FIXTURE (%)',exact=True).fill('-10');scenario.get_by_role('button',name='Add scenario branch',exact=True).click();scenario.get_by_role('button',name='Compare saved branches',exact=True).click();expect(scenario).to_contain_text('-10.000000')
        page.locator('#dockSave').click();expect(page.locator('#dockStatus')).to_contain_text('Saved revision');page.once('dialog',lambda d:d.accept());page.locator('#dockLoad').click();expect(page.locator('#dockStatus')).to_contain_text('Restored revision');expect(note.get_by_label('Notebook title',exact=True)).to_have_value('Journal');expect(note.get_by_label('Verify',exact=True)).to_be_checked();expect(sheet.get_by_label('Cell C1',exact=True)).to_have_value('=GB.CLOSEAT(A1,B1)');expect(scenario).to_contain_text('Stress')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Mobile overflow'
        page.set_viewport_size(dict(width=1366,height=844));assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert not errors,errors;browser.close();print('WORKSPACE ARTIFACT BROWSER PASS (explicit API fixtures, real controls, mobile and desktop)')

if __name__=='__main__':run()

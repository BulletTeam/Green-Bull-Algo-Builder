"""GB-03-24 named ranges, validation, display and non-mutating sheet views."""
import base64
from copy import deepcopy
import io
import json
import subprocess
import unittest
from uuid import uuid4
import zipfile

from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.research_sheet_settings import validate_settings
from gb_backend.ai.research_workbook import export_workbook, import_workbook
from gb_backend.ai.lab_layout import validate
from gb_backend.web.desk.lab_tools import JS


class ResearchSheetSettingsTests(unittest.TestCase):
    def test_named_range_exact_dependencies_and_display(self):
        cells={'A1':'1','A2':'2','A3':'3','B1':'=SUM(R_TOTAL)',
               'B2':'=AVG(R_TOTAL)','B3':'=B2/10','B4':'=SUM(R_UNKNOWN)',
               'A4':'wrong','B5':'=SUM(R_VALIDATED)'}
        settings={'named_ranges':{'R_TOTAL':['A1','A3'],'R_VALIDATED':['A1','A4']},
                  'formats':{'B3':{'kind':'percent','decimals':1}},
                  'validation':{'A4':{'kind':'number','min':'0'}}}
        orig=deepcopy(cells)
        result=evaluate_sheet(cells,[],settings)
        self.assertEqual(result['cells']['B1']['value'],'6')
        self.assertEqual(result['dependencies']['B1'],['A1','A2','A3'])
        self.assertEqual(result['cells']['B3'],{'value':'0.2','error':None,'display':'20.0%'})
        self.assertEqual(result['cells']['B4']['error'],'NAME')
        self.assertEqual(result['cells']['A4']['error'],'VALIDATION')
        self.assertEqual(result['cells']['B5']['error'],'VALIDATION')
        self.assertEqual(cells,orig)
        self.assertFalse(result['live']);self.assertFalse(result['execution_eligible'])

    def test_filter_sort_chart_keep_exact_source_cells_and_gaps(self):
        cells={'A1':'tag','A2':'tag','A3':'other','A4':'tag','B1':'10','B2':'2','B3':'99',
               'C1':'=B1*2','C2':'=B2*2','C4':'=1/0'}
        settings={'view':{'filter_column':'A','contains':'TAG','sort_column':'B',
                          'direction':'asc','chart_column':'C'}}
        result=evaluate_sheet(cells,[],settings)
        self.assertEqual(result['view']['rows'],[2,1,4])
        self.assertEqual(result['view']['chart']['points'],[
            {'row':2,'cell':'C2','value':'4'},{'row':1,'cell':'C1','value':'20'},
            {'row':4,'cell':'C4','value':None}])
        self.assertEqual(result['cells']['B3']['value'],'99')
        self.assertEqual(result['cells']['C4']['error'],'DIV0')
        self.assertEqual(result['dependencies']['C1'],['B1'])

    def test_layout_roundtrip_and_inert_export(self):
        layout_id,panel_id=str(uuid4()),str(uuid4())
        settings={'named_ranges':{'R_TOTAL':['A1','A3']},'formats':{'B1':{'kind':'number','decimals':2}},
                  'validation':{'A2':{'kind':'nonempty'}},'view':{'chart_column':'A'}}
        cells={'A1':'1','A2':'2','B1':'=SUM(R_TOTAL)'}
        layout=dict(active=layout_id,labs=[dict(id=layout_id,name='Lab',kind='stock',
            members=[dict(exchange='NSE',symbol='ABC',weight='1')],strategy=None,
            panels=[dict(id=panel_id,tool='sheet',wide=False,note='',cells=cells,sheet_settings=settings)])])
        reopened=json.loads(json.dumps(validate(layout)))['labs'][0]['panels'][0]
        calculated=evaluate_sheet(reopened['cells'],[],reopened['sheet_settings'])
        self.assertEqual(calculated['cells']['B1']['display'],'3.00')
        archive=export_workbook(reopened['cells'],calculated)
        imported=import_workbook(archive)
        self.assertEqual(imported['B1'],'3')
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive))) as z:
            evidence=z.read('xl/worksheets/sheet3.xml').decode()
            self.assertIn('R_TOTAL',evidence);self.assertIn('Sheet setting',evidence)
            self.assertNotIn('<f>',z.read('xl/worksheets/sheet2.xml').decode())
        self.assertEqual(reopened['sheet_settings'],settings)

    def test_invalid_settings_and_nonempty_validation(self):
        bad=[{'named_ranges':{'A1':['A1','A2']}},{'named_ranges':{'R_A':['A1','Z1']}},
             {'formats':{'A1':{'kind':'arbitrary','decimals':2}}},
             {'formats':{'A1':{'kind':'number','decimals':True}}},
             {'validation':{'A1':{'kind':'number','min':'3','max':'2'}}},
             {'validation':{'A1':{'kind':'text','min':'1'}}},
             {'view':{'sort_column':'A'}},{'view':{'chart_column':'Z'}},
             {'external_macro':'x'}]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):validate_settings(value)
        result=evaluate_sheet({'B1':'=A1+1'},[],{'validation':{'A1':{'kind':'nonempty'}}})
        self.assertEqual(result['cells']['A1']['error'],'VALIDATION')
        self.assertEqual(result['cells']['B1']['error'],'VALIDATION')
        self.assertEqual(evaluate_sheet({'A1':'NSE:ABC','B1':'=GB.IV(A1)'},[])['cells']['B1']['error'],'UNAVAILABLE')

    def test_relative_fill_js_and_no_out_of_bounds_mutation(self):
        code=r"""
const assert=require('node:assert/strict');
const cells={A1:'1',B1:'=A1+SUM(R_VALUES)',A2:'2',A3:'3'};
let r=sheetRelativeFill(cells,'B1','B3');
assert.equal(r.B2,'=A2+SUM(R_VALUES)');assert.equal(r.B3,'=A3+SUM(R_VALUES)');
assert(!('B2' in cells));assert.throws(()=>sheetRelativeFill(cells,'B1','A1'),/outside/);
assert.throws(()=>sheetRelativeFill(cells,'A1','A3'),/formula/);
for(const raw of ['=GB.PRICE("A1")',"=GB.PRICE('A1')",'=A1+','=SUM(A1:Z1)','=GB.PRICE(A1,A2)']){
 const original={A1:'1',B1:raw};assert.throws(()=>sheetRelativeFill(original,'B1','B3'),/syntax|range|arity/);
 assert.deepEqual(original,{A1:'1',B1:raw});
}
assert.equal(sheetRelativeFill({B1:'=SUM(A1:A2)*2'},'B1','B2').B2,'=SUM(A2:A3)*2');
"""
        subprocess.run(['node','-e',JS+code],check=True,timeout=15)

    def test_normal_sheet_controls_submit_settings_and_render_real_result(self):
        cells={'A1':'1','A2':'2','A3':'3','B1':'=SUM(R_VALUES)'}
        settings={'named_ranges':{'R_VALUES':['A1','A3']},'formats':{'B1':{'kind':'number','decimals':2}},
                  'view':{'sort_column':'A','direction':'desc','chart_column':'A'}}
        response=evaluate_sheet(cells,[],settings)
        fixture=r"""
const assert=require('node:assert/strict');
class E{constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.value='';this.style={};this.isConnected=true;this.attrs={};}
 append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}setAttribute(k,v){this.attrs[k]=v;}checkValidity(){return true;}
 createTHead(){let e=new E('thead');this.append(e);return e;}createTBody(){let e=new E('tbody');this.append(e);return e;}
 insertRow(){let e=new E('tr');this.append(e);return e;}insertCell(){let e=new E('td');this.append(e);return e;}}
const node=(tag,text)=>new E(tag,text),Option=class extends E{constructor(t,v){super('option',t);this.value=v;}};
const tables=[],calls=[];let epoch=1,edits=0;
const dockTouch=()=>edits++,dockButton=(label,onclick)=>Object.assign(new E('button',label),{onclick}),dockSheetArtifacts=()=>{};
const labTable=(h,head,rows)=>tables.push({head,rows}),confirm=()=>true;
const all=e=>[e,...e.children.flatMap(all)], findLabel=(h,text)=>all(h).find(e=>e.tag==='label'&&e.textContent===text).children[0],
 button=(h,text)=>all(h).find(e=>e.tag==='button'&&e.textContent===text);
const response=JSON.parse(process.argv[1]);let returned=response;
const api=async(path,args)=>{calls.push({path,args});return returned;};
"""
        checks=r"""
(async()=>{
const host=new E('main'),p={cells:{A1:'1',A2:'2',A3:'3',B1:'=SUM(R_VALUES)'}},l={kind:'stock',members:[]};
dockSheet(host,p,l);
button(host,'Save named range').onclick();
findLabel(host,'Format or validate cell').value='B1';button(host,'Save display format').onclick();
findLabel(host,'Sort numeric column').value='A';findLabel(host,'Sort direction').value='desc';findLabel(host,'Chart numeric column').value='A';
button(host,'Save filter sort and chart view').onclick();
assert.deepEqual(p.sheet_settings,response.sheet_settings);
assert.equal(edits,3);
await button(host,'Calculate sheet').onclick();
assert.deepEqual(calls[0].args.sheet_settings,p.sheet_settings);
assert(tables.some(t=>t.head[0]==='Original row'&&t.rows[0][0]===3));
assert(all(host).some(e=>e.tag==='output'&&e.textContent==='6.00'));
returned=structuredClone(response);returned.sheet_settings.formats.B1.decimals=4;
await button(host,'Calculate sheet').onclick();
assert(all(host).some(e=>e.textContent==='Sheet settings evidence mismatch'));
assert(!all(host).some(e=>e.tag==='output'&&e.textContent==='6.00'));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(['node','-e',fixture+JS+checks,json.dumps(response)],check=True,timeout=15)

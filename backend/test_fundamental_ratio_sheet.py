"""Actual canonical Fundamental Engine projection through local typed Sheet copy."""
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless
import json
from gb_backend.ai.workspace_research import analyze
from gb_backend.ai.research_engine_views import project
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_engine_views import JS as engine_js
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_tools import JS as tools_js
from gb_backend.web.desk.lab_dock import JS as dock_js
from test_workspace_research import history,TODAY

HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
if(!globalThis.crypto)globalThis.crypto=crypto;
let epoch=1,dockMutation=1,paused=0,changes=0;
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.value='';this.attrs={};this.disabled=false;this.min='';this.max='';this.style={};this.classList={add(){}};}
 append(...values){for(const el of values){el.parent=this;this.children.push(el);if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
 replaceChildren(...values){for(const el of this.children)el.parent=null;this.children=[];this.value='';this.append(...values);}
 setAttribute(k,v){this.attrs[k]=String(v);}
 get isConnected(){return !!this.parent?.isConnected;}
 getClientRects(){return this.isConnected?[{}]:[];}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
 checkValidity(){const n=Number(this.value);return this.value!==''&&Number.isSafeInteger(n)&&n>=Number(this.min)&&n<=Number(this.max);}
}
class Option extends El{constructor(text,value){super('option',text);this.value=value;}}
const node=(tag,text)=>new El(tag,text),document={hidden:false,createElementNS:(ns,tag)=>new El(tag,'')};
const dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const dockField=(text,type,value,attrs={})=>{const label=node('label',text),input=node('input');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
const dockChoice=(text,choices,value)=>{const label=node('label',text),select=node('select');for(const [key,name] of choices)select.append(new Option(name,key));select.value=value;label.append(select);return [label,select];};
const labTable=(h,headers,rows)=>h.append(node('table',JSON.stringify([headers,rows])));

const source={id:'source',tool:'fundamental_engine'},empty={id:'empty',tool:'sheet',cells:{}},filled={id:'filled',tool:'sheet',cells:{A1:'keep'}},
 foreign={id:'foreign',tool:'sheet',cells:{},context:{kind:'stock',members:[{exchange:'NSE',symbol:'OTHER'}]}};
const l={kind:'stock',members:[{exchange:'NSE',symbol:'TEST'}],engine_scope:{timeframe:'daily',window:20},panels:[source,empty,filled,foreign]},
 dockCurrent=()=>l,dockPanelContext=(p,l)=>p.context||{kind:l.kind,members:l.members,engine_scope:l.engine_scope};
const dockStopAutosave=()=>{paused++;},dockChange=()=>{changes++;dockMutation++;};
El.prototype.closest=function(){return {dataset:{panel:'source'}};};
function mount(){
 const host=node('div');host.parent=root;dockEngineView(host,'fundamental_engine',fixture.receipt);
 const button=name=>host.all().find(x=>x.tag==='button'&&x.textContent===name);
 return {host,pick:host.all().find(x=>x.tag==='select'&&x.parent.textContent==='Research instrument'),
  rows:host.all().filter(x=>x.type==='checkbox'),
  dest:host.all().find(x=>x.attrs['aria-label']==='Destination Fundamental ratio Sheet'),
  map:button('Copy selected Fundamental ratios into empty Sheet'),verify:button('Verify selected Fundamental ratio Sheet copy')};
}
function choose(ui,indices,target){for(const [i,row] of ui.rows.entries()){row.checked=indices.includes(i+1);row.onchange();}ui.dest.value=target.id;ui.dest.onchange();}
'''
CHECKS=r'''
(async()=>{
 const receipt=fixture.receipt,item=receipt.items[0],ctx=dockPanelContext(source,l),indices=[1,2,4];
 const q=await dockRatioProject(receipt,item,ctx,indices,()=>true),cells=dockRatioPlan(q);
 assert.equal(q.source_evidence_sha256,item.source_evidence_sha256);assert.equal(q.projection_sha256,item.evidence_sha256);
 assert.equal(cells.B5,item.financial.ratios[0].value);assert.equal(cells.B6,item.financial.ratios[1].value);
 assert.equal(cells.B7,'Unavailable');assert.equal(cells.C7,'Unavailable');assert.equal(cells.E7,'missing_or_incompatible_facts');
 assert.equal(cells.F5,'sha256:'+await dockSheetReturnDigest(item.financial.ratios[0]));
 assert.equal(cells.C10,'No source snapshot pin');assert(Object.values(cells).every(x=>!x.startsWith('=')));
 assert(!JSON.stringify(cells).includes('PRIVATE_FACT')&&!JSON.stringify(cells).includes('123456789999'));
 await assert.rejects(()=>dockRatioProject(receipt,item,ctx,[1,3],()=>true));
 await assert.rejects(()=>dockRatioProject(receipt,item,ctx,[1,5],()=>true));
 await assert.rejects(()=>dockRatioProject(receipt,item,ctx,[1,1],()=>true));
 await assert.rejects(()=>dockRatioProject(receipt,{...item},ctx,indices,()=>true));
 await assert.rejects(()=>dockRatioProject(receipt,item,{...ctx,members:foreign.context.members},indices,()=>true));
 const bad=structuredClone(receipt);bad.items[0].financial.ratios[0].value='999';
 await assert.rejects(()=>dockRatioProject(bad,bad.items[0],ctx,indices,()=>true));
 const ui=mount();assert(ui.rows.length===8&&ui.dest&&ui.map&&ui.verify);
 assert(!ui.dest.children.some(x=>x.value===foreign.id));
 choose(ui,[1,3],empty);assert(ui.map.disabled);choose(ui,[1,5],empty);assert(ui.map.disabled);
 choose(ui,indices,filled);assert(ui.map.disabled);choose(ui,indices,empty);assert(!ui.map.disabled&&ui.verify.disabled);
 await ui.map.onclick();assert.deepEqual(empty.cells,cells);assert(!Object.hasOwn(empty,'sheet_pins'));assert.equal(paused,1);assert.equal(changes,1);
 assert.equal(filled.cells.A1,'keep');
 let v=mount();choose(v,indices,empty);assert(v.map.disabled&&!v.verify.disabled);await v.verify.onclick();
 assert(v.host.all().some(x=>x.textContent.includes('Exact local Fundamental ratio copy verified')));
 empty.cells.B5='500';await v.verify.onclick();assert.equal(empty.cells.B5,'500');assert(v.host.all().some(x=>x.textContent.includes('differ; nothing replaced')));
 empty.cells={...cells};empty.sheet_pins=['fake'];await v.verify.onclick();assert.deepEqual(empty.sheet_pins,['fake']);
 delete empty.sheet_pins;empty.sheet_settings={arbitrary:true};await v.verify.onclick();assert.deepEqual(empty.sheet_settings,{arbitrary:true});
 const fresh={id:'fresh',tool:'sheet',cells:{}};l.panels.push(fresh);v=mount();choose(v,indices,fresh);const pending=v.map.onclick();
 fresh.cells.A1='race edit';dockMutation++;await pending;assert.equal(fresh.cells.A1,'race edit');assert.equal(changes,1);
 v=mount();choose(v,indices,fresh);fresh.cells={};epoch++;await v.map.onclick();assert.deepEqual(fresh.cells,{});
 console.log('FUNDAMENTAL RATIO SHEET PASS: exact source projection, derived values only, no aggregates/pins, missing abstention and stale-owner fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

class FundamentalRatioSheetTests(TestCase):
    def fixture(self):
        source=history(25)
        def f(dataset,metric,value,period="2025-01-01",provider="yahoo"):
            return dict(dataset=dataset,metric=metric,value=value,unit="INR",period=period,
                published_day=None,observed_at="2025-01-01T18:00:00+05:30",source=provider)
        source["facts"]=[
            f("income_stmt","Net Income","0"),f("income_stmt","Total Revenue","123456789999"),
            f("income_stmt","Operating Income","50000000000"),
            f("balance_sheet","Total Debt","30"),f("balance_sheet","Stockholders Equity","100"),
            f("cashflow","Free Cash Flow","5"),f("cashflow","Operating Cash Flow","20",provider="PRIVATE_FACT"),
            f("quarterly_income_stmt","Total Revenue","100"),f("quarterly_income_stmt","Net Income","1"),
        ]
        report=analyze(source,"daily",20,today=TODAY)
        report["evidence_sha256"]=canonical(report)[1]
        item=project(report)
        self.assertEqual(Decimal(item["financial"]["ratios"][0]["value"]),Decimal(0))
        self.assertIsNone(item["financial"]["ratios"][3]["value"])
        return dict(receipt=dict(kind="stock",scope=dict(timeframe="daily",window=20),items=[item],live=False,execution_eligible=False))

    def test_existing_fundamental_panel_wires_context_bound_copy(self):
        self.assertIn("dockEngineView(host,p.tool,data.engines)",dock_js)
        self.assertIn("dockFundamentalRatioTransfer(out,lab,panel,receipt,r);",engine_js)

    @skipUnless(which("node"),"Node needed for actual Fundamental renderer")
    def test_actual_projection_and_same_instrument_sheet(self):
        f=self.fixture()
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        js="const fixture="+json.dumps(f,ensure_ascii=False)+";"+HARNESS+canonical_source+return_js+engine_js
        proc=run(["node","-"],input=js+CHECKS,text=True,capture_output=True,timeout=40)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        self.assertIn("FUNDAMENTAL RATIO SHEET PASS",proc.stdout)
        wire=r"""
(async()=>{
 const receipt=fixture.receipt,ctx=dockPanelContext(source,l);
 console.log(JSON.stringify(dockRatioPlan(await dockRatioProject(receipt,receipt.items[0],ctx,[1,2,4],()=>true))));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        actual=run(["node","-"],input=js+wire,text=True,capture_output=True,timeout=40)
        self.assertEqual(actual.returncode,0,actual.stdout+actual.stderr)
        cells=json.loads(actual.stdout)
        result=evaluate_sheet(cells,[])
        for i,row in enumerate(f["receipt"]["items"][0]["financial"]["ratios"][:2],5):
            self.assertEqual(Decimal(result["cells"][f"B{i}"]["value"]),Decimal(row["value"]))
        self.assertEqual(cells["B7"],"Unavailable")
        self.assertEqual(cells["B3"],"%")
        self.assertFalse(result["lineage"])

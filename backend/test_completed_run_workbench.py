"""Exact renderer-only typed retained Backtest segment, no new API or database."""
from hashlib import sha256
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless
from uuid import uuid4
import json

from gb_backend.ai.lab_layout import tool_registry
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_completed_run_workbench import JS
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_tools import JS as tools_js
from gb_backend.web.desk.lab_market_workbench import JS as chart_js
from gb_backend.web.desk.lab_dock import JS as dock_js

HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
if(!globalThis.crypto)globalThis.crypto=crypto;
let epoch=1,dockMutation=1,calls=[],active=true,reply=fixture.report,paused=0,changes=0;
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.attrs={};this.value='';this.disabled=false;this.min='';this.max='';this.style={};this.classList={add(){}};}
 append(...values){for(const el of values){this.children.push(el);el.parent=this;if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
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
const dockChoice=(text,choices,value)=>{const label=node('label',text),select=node('select','');for(const [key,name] of choices)select.append(new Option(name,key));select.value=value;label.append(select);return [label,select];};
const dockField=(text,type,value,attrs={})=>{const label=node('label',text),input=node('input','');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
const labTable=(h,headers,rows)=>h.append(node('table',JSON.stringify([headers,rows])));
const identity={strategy_id:fixture.report.strategy_id,snapshot_hash:fixture.report.snapshot_hash};
const p={id:fixture.panel,tool:'workbench'},empty={id:'empty',tool:'sheet',cells:{}},foreign={id:'foreign',tool:'sheet',cells:{},context:{kind:'options',strategy:{...identity,snapshot_hash:'0'.repeat(64)}}},filled={id:'filled',tool:'sheet',cells:{A1:'keep'}};
const lab={kind:'options',strategy:structuredClone(identity),panels:[p,empty,foreign,filled]},dockCurrent=()=>active?lab:null,dockPanelContext=(p,l)=>p.context||l;
function dockStopAutosave(){paused++;}function dockChange(){changes++;dockMutation++;}
async function api(path,body){
 calls.push({path,body});
 if(path==='/api/workspace/backtest/reports'){assert.deepEqual(body,identity);return {items:[{run_id:fixture.report.run_id,created_at:'2025-02-01T00:00:00Z'}],truncated:false};}
 assert.equal(path,'/api/workspace/backtest/report');assert.deepEqual(body,{run_id:fixture.report.run_id});return await response();
}
let response=()=>reply;
function mount(){const host=node('div');host.parent=root;dockBacktestTradeWorkbench(host,p,lab);
 const button=text=>host.all().find(x=>x.tag==='button'&&x.textContent===text),field=text=>host.all().find(x=>x.tag==='label'&&x.textContent===text).children[0];
 return {host,load:button('Load completed reports for selected revision'),open:button('Open exact retained completed run'),
  map:button('Map selected retained trades to Workbench'),run:host.all().find(x=>x.attrs['aria-label']==='Retained completed Workbench run'),
  first:field('First retained trade number'),last:field('Last retained trade number')};
}
'''
CHECKS=r'''
(async()=>{
 const r=fixture.report,w=await dockRunWitness(r,identity,r.run_id),projected=await dockRunTradeProjection(r,w,identity,r.run_id,2,5,()=>true);
 assert.deepEqual(projected.rows.map(x=>x.trade_index),[1,2,3,4]);assert.deepEqual(projected.rows.map(x=>x.modeled_net_inr),['-10.25',null,null,'0.00']);
 assert.deepEqual(projected.rows.map(x=>x.known_closed_subtotal_inr),['-10.25',null,null,'-10.25']);
 assert.equal(projected.known_closed_count,2);assert.equal(projected.excluded_open_count,1);assert.equal(projected.unavailable_count,1);
 assert.equal(projected.known_closed_selected_net_inr,'-10.25');assert.equal(projected.source.loaded_archive_sha256,r.result.report.archive.dataset_sha256);
 assert.equal(projected.source.revision_sha256,r.snapshot_hash);assert(projected.rows.every(x=>dockRunSHA(x.captured_trade_row_sha256)));
 assert.equal(projected.rows[0].captured_trade_row_sha256,await dockRunRawDigest(replayCanonicalJSON(r.result.trades[1])));
 assert.equal(projected.source.captured_response_sha256,await dockRunRawDigest(replayCanonicalJSON(r)));
 assert(!JSON.stringify(projected).includes('PRIVATE_RAW_TRADE_PAYLOAD'));
 await assert.rejects(()=>dockRunTradeProjection(r,w,identity,r.run_id,0,5,()=>true));
 await assert.rejects(()=>dockRunTradeProjection(r,w,identity,r.run_id,1,6,()=>true));
 const altered=structuredClone(r);altered.result.trades[1].net=-100;
 await assert.rejects(()=>dockRunTradeProjection(altered,w,identity,r.run_id,2,5,()=>true));
 await assert.rejects(()=>dockRunWitness(r,{...identity,strategy_id:fixture.panel},r.run_id));
 await assert.rejects(()=>dockRunWitness(r,identity,fixture.panel));
 const invalid=structuredClone(r);invalid.input_snapshot_canonical_json+=' ';
 await assert.rejects(()=>dockRunWitness(invalid,identity,r.run_id));
 const old=structuredClone(r);delete old.result.report.archive.dataset_sha256;await assert.rejects(()=>dockRunWitness(old,identity,r.run_id));
 const bad=structuredClone(r);bad.result.trades[1].net=10.001;const bw=await dockRunWitness(bad,identity,r.run_id);
 await assert.rejects(()=>dockRunTradeProjection(bad,bw,identity,r.run_id,2,2,()=>true));
 const none=await dockRunTradeProjection(r,w,identity,r.run_id,3,4,()=>true);assert.equal(none.known_closed_selected_net_inr,null);
 let ui=mount();assert.equal(calls.length,0);assert(ui.open.disabled&&ui.map.disabled);
 await ui.load.onclick();assert.deepEqual(calls.map(x=>x.path),['/api/workspace/backtest/reports']);
 ui.run.value=r.run_id;ui.run.onchange();await ui.open.onclick();assert.equal(calls.length,2);
 ui.first.value='2';ui.last.value='5';ui.first.oninput();await ui.map.onclick();
 assert.equal(calls.length,2);assert(ui.host.all().some(x=>x.attrs['aria-label']==='Selected retained Backtest trades — modeled INR'));
 assert(ui.host.all().some(x=>x.tag==='table'&&x.textContent.includes('-10.25')&&x.textContent.includes('open_model_mark_excluded')));
 assert(ui.host.all().some(x=>x.textContent.includes('not server signature')));
 assert(!ui.host.all().some(x=>x.textContent.includes('PRIVATE_RAW_TRADE_PAYLOAD')||x.tag==='button'&&/export|download/i.test(x.textContent)));
 ui.first.value='3';ui.last.value='4';ui.first.oninput();await ui.map.onclick();
 assert(!ui.host.all().some(x=>x.tag==='svg'));assert(ui.host.all().some(x=>x.textContent.includes('No known closed modeled net')));
 dockTypedPivotInvalidateAll();assert(ui.map.disabled);assert(!ui.host.all().some(x=>x.tag==='table'));
 // In-flight owner read cannot render after source edit or epoch change.
 ui=mount();await ui.load.onclick();ui.run.value=r.run_id;ui.run.onchange();
 let finish,started;const waiting=new Promise(resolve=>{started=resolve});
 response=()=>new Promise(resolve=>{finish=()=>resolve(r);started();});
 const pending=ui.open.onclick();await waiting;dockMutation++;epoch++;dockTypedPivotInvalidateAll();finish();await pending;assert(ui.map.disabled);
 assert(!ui.host.all().some(x=>x.tag==='table'||x.tag==='svg'));
 // Explicit local copy into a blank same-revision Sheet, then re-open the
 // same retained range to verify every literal/formula and source digest.
 response=()=>reply;
 async function capturedUI(){
  const u=mount();await u.load.onclick();u.run.value=r.run_id;u.run.onchange();await u.open.onclick();
  u.first.value='2';u.last.value='5';u.first.oninput();await u.map.onclick();
  return {u,dest:u.host.all().find(x=>x.attrs['aria-label']==='Destination completed trade Sheet'),
   copy:u.host.all().find(x=>x.tag==='button'&&x.textContent==='Copy selected modeled trades into empty Sheet'),
   verify:u.host.all().find(x=>x.tag==='button'&&x.textContent==='Verify selected modeled trade Sheet copy')};
 }
 let sheet=await capturedUI();assert(sheet.dest&&sheet.copy&&sheet.verify);
 assert(!sheet.dest.children.some(x=>x.value===foreign.id));
 sheet.dest.value=filled.id;sheet.dest.onchange();assert(sheet.copy.disabled);
 sheet.dest.value=empty.id;sheet.dest.onchange();assert(!sheet.copy.disabled&&sheet.verify.disabled);
 const expected=dockRunTradeSheetPlan(projected),nCalls=calls.length;
 await sheet.copy.onclick();assert.equal(calls.length,nCalls);assert.deepEqual(empty.cells,expected.cells);assert.equal(paused,1);assert.equal(changes,1);
 assert(!Object.hasOwn(empty,'sheet_pins'));assert.equal(filled.cells.A1,'keep');
 assert.equal(empty.cells.D5,'-10.25');assert.equal(empty.cells.D6,'Unavailable');assert.equal(empty.cells.D7,'Unavailable');assert.equal(empty.cells.D8,'0.00');
 assert.equal(empty.cells.F11,'=SUM(D5,D8)');assert.equal(empty.cells.F2,'sha256:'+projected.evidence_sha256);
 assert(!JSON.stringify(empty.cells).includes('PRIVATE_RAW_TRADE_PAYLOAD'));
 sheet=await capturedUI();sheet.dest.value=empty.id;sheet.dest.onchange();assert(sheet.copy.disabled&&!sheet.verify.disabled);
 const verifyCalls=calls.length;await sheet.verify.onclick();assert.equal(calls.length,verifyCalls);assert.equal(changes,1);
 assert(sheet.u.host.all().some(x=>x.textContent.includes('Exact local copy verified')));
 empty.cells.D5='99.99';await sheet.verify.onclick();assert.equal(empty.cells.D5,'99.99');
 assert(sheet.u.host.all().some(x=>x.textContent.includes('Copied cells, settings or source markers differ')));
 empty.cells={...expected.cells,A6:'different'};await sheet.verify.onclick();assert.equal(changes,1);
 empty.cells={...expected.cells};empty.sheet_pins=['fake'];await sheet.verify.onclick();assert.deepEqual(empty.sheet_pins,['fake']);delete empty.sheet_pins;
 const fresh={id:'fresh',tool:'sheet',cells:{}};lab.panels.push(fresh);sheet=await capturedUI();sheet.dest.value=fresh.id;sheet.dest.onchange();
 const copying=sheet.copy.onclick();fresh.cells.A1='race edit';dockMutation++;await copying;assert.equal(fresh.cells.A1,'race edit');assert.equal(changes,1);
 console.log('OWNER COMPLETED RUN TYPED WORKBENCH PASS: selected original indices, exact retained cents, open/missing, immutable witnesses, local Sheet copy/reverify, no rerun/export and stale scope');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

class CompletedRunWorkbenchTests(TestCase):
    def fixture(self):
        settings=dict(general=dict(tf=1,slip=0.0),ind={},cases=[])
        raw=json.dumps(settings,sort_keys=True,separators=(",",":"))
        revision=sha256(raw.encode()).hexdigest()
        strategy,run_id,panel=[str(uuid4()) for _ in range(3)]
        trades=[]
        for i,(opened,net) in enumerate(((False,130),(False,-10.25),(True,999),(False,None),(False,0))):
            trades.append(dict(date=f"2025-01-0{i+1}",**{"in":"09:20","out":"09:35"},open=opened,rem=1 if opened else 0,net=net,
                               private_trade_detail="PRIVATE_RAW_TRADE_PAYLOAD"))
        report=dict(run_id=run_id,strategy_id=strategy,snapshot_hash=revision,instrument="N50",backtest_performed=True,coverage_verified=False,
                    execution_eligible=False,live_orders_enabled=False,input_snapshot=settings,input_snapshot_canonical_json=raw,
                    dataset=dict(state="stored_history",dataset_sha256="b"*64,scope=dict(instrument="N50")),
                    result=dict(trades=trades,report=dict(schema_version=1,engine_sha256="e"*64,settings=settings,
                        settings_canonical_json=raw,settings_sha256=revision,archive=dict(instrument="N50",base_minutes=1,dataset_sha256="a"*64),
                        coverage_certified=False,live_certified=False)))
        return dict(report=report,panel=panel)

    def test_existing_options_workbench_mount_is_direct(self):
        self.assertEqual(tool_registry()["workbench"]["kinds"],["stock","portfolio","options"])
        self.assertIn("else if(p.tool==='workbench'&&l.kind==='options')dockBacktestTradeWorkbench(body,p,l);",dock_js)
        self.assertIn("&&!(p.tool==='workbench'&&l.kind==='options')",dock_js)
        self.assertIn("function dockBacktestTradeWorkbench(",dock_js)

    @skipUnless(which("node"),"Node needed for actual Workbench renderer")
    def test_actual_owner_run_selected_trade_range_renderer(self):
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        numeric_chart=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        script="const fixture="+json.dumps(self.fixture(),ensure_ascii=False)+";"+HARNESS+canonical_source+numeric_chart+return_js+JS+CHECKS
        result=run(["node","-"],input=script,text=True,capture_output=True,timeout=40)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("OWNER COMPLETED RUN TYPED WORKBENCH PASS",result.stdout)

    @skipUnless(which("node"),"Node needed for exact copied Sheet planning")
    def test_actual_copied_trade_formulas_use_only_local_typed_cents(self):
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        script="const fixture="+json.dumps(self.fixture(),ensure_ascii=False)+";"+HARNESS+canonical_source+return_js+JS+r"""
(async()=>{
 const r=fixture.report,w=await dockRunWitness(r,identity,r.run_id);
 const result=await dockRunTradeProjection(r,w,identity,r.run_id,2,5,()=>true);
 console.log(JSON.stringify(dockRunTradeSheetPlan(result).cells));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        proc=run(["node","-"],input=script,text=True,capture_output=True,timeout=20)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        cells=json.loads(proc.stdout)
        self.assertTrue(all("GB." not in v for v in cells.values()))
        result=evaluate_sheet(cells,[])
        self.assertEqual(Decimal(result["cells"]["E5"]["value"]),Decimal("-10.25"))
        self.assertEqual(result["cells"]["E6"]["value"],"Unavailable")
        self.assertEqual(result["cells"]["E7"]["value"],"Unavailable")
        self.assertEqual(Decimal(result["cells"]["E8"]["value"]),Decimal("-10.25"))
        self.assertEqual(Decimal(result["cells"]["F11"]["value"]),Decimal("-10.25"))
        self.assertFalse(result["lineage"])
        self.assertEqual(cells["C12"],"No research snapshot pin")

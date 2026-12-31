"""Exact renderer-only typed retained Backtest segment, no new API or database."""
from hashlib import sha256
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless
from uuid import uuid4
import json

from gb_backend.ai.lab_layout import tool_registry
from gb_backend.web.desk.lab_completed_run_workbench import JS
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_tools import JS as tools_js
from gb_backend.web.desk.lab_market_workbench import JS as chart_js
from gb_backend.web.desk.lab_dock import JS as dock_js

HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
if(!globalThis.crypto)globalThis.crypto=crypto;
let epoch=1,dockMutation=1,calls=[],active=true,reply=fixture.report;
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.attrs={};this.value='';this.disabled=false;this.min='';this.max='';this.style={};this.classList={add(){}};}
 append(...values){for(const el of values){this.children.push(el);el.parent=this;if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
 replaceChildren(...values){for(const el of this.children)el.parent=null;this.children=[];this.value='';this.append(...values);}
 setAttribute(k,v){this.attrs[k]=String(v);}
 get isConnected(){return !!this.parent?.isConnected;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
 checkValidity(){const n=Number(this.value);return this.value!==''&&Number.isSafeInteger(n)&&n>=Number(this.min)&&n<=Number(this.max);}
}
class Option extends El{constructor(text,value){super('option',text);this.value=value;}}
const node=(tag,text)=>new El(tag,text),document={createElementNS:(ns,tag)=>new El(tag,'')};
const dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const dockChoice=(text,choices,value)=>{const label=node('label',text),select=node('select','');for(const [key,name] of choices)select.append(new Option(name,key));select.value=value;label.append(select);return [label,select];};
const dockField=(text,type,value,attrs={})=>{const label=node('label',text),input=node('input','');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
const labTable=(h,headers,rows)=>h.append(node('table',JSON.stringify([headers,rows])));
const identity={strategy_id:fixture.report.strategy_id,snapshot_hash:fixture.report.snapshot_hash};
const p={id:fixture.panel,tool:'workbench'},lab={kind:'options',strategy:structuredClone(identity),panels:[p]},dockCurrent=()=>active?lab:null,dockPanelContext=()=>lab;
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
 console.log('OWNER COMPLETED RUN TYPED WORKBENCH PASS: selected original indices, exact retained cents, open/missing, immutable witnesses, no rerun/export and stale scope');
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

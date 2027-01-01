"""Exact retained model IV reports/evaluator through actual Workbench chart."""
from copy import deepcopy
from datetime import date,datetime,time
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
from uuid import uuid4
import json
import test_option_archive_snapshot as fixtures
from gb_backend.ai.option_archive_snapshot import prepare as archive_prepare
from gb_backend.ai.sheet_model_iv import prepare as model_prepare, pinned_value, IST
from gb_backend.ai.derivative_research import _engine
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_model_iv_workbench import JS as iv_js
from gb_backend.web.desk.lab_dataset_transform import JS as transform_js
from gb_backend.web.desk.lab_tools import JS as tools_js
from gb_backend.web.desk.lab_market_workbench import JS as chart_js
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_sheet_measure_workbench import JS as measure_js
from gb_backend.web.desk.lab_typed_series_pivot import JS as pivot_js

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


const calls=[],sheet={id:'1b111111-1111-4111-8111-111111111111',tool:'sheet',cells:{...fixture.cells},sheet_pins:[...fixture.ids]};
const ctx={kind:'options',members:[],draft:{underlying:'NIFTY'},strategy:null},l={...ctx,panels:[sheet]};
const dockCurrent=()=>l,dockPanelContext=(p,l)=>ctx;
let hold=false,resume=null;
const api=async(path,body)=>{
 calls.push([path,body]);
 if(path.endsWith('/sheet/snapshot'))return fixture.checked;
 if(path.endsWith('/research/read'))return hold?new Promise(r=>{resume=()=>r(fixture.records[body.report_id]);}):fixture.records[body.report_id];
 throw Error(path);
};
function mount(){
 const host=node('div');host.parent=root;dockPinnedModelIvWorkbench(host,l);
 const field=name=>host.all().find(x=>x.tag==='label'&&x.textContent===name).children[0],button=name=>host.all().find(x=>x.tag==='button'&&x.textContent===name);
 return {host,pick:host.all().find(x=>x.attrs['aria-label']==='Pinned modeled IV Sheet'),col:field('Model IV formula column'),
  first:field('First modeled IV Sheet row'),last:field('Last modeled IV Sheet row'),capture:button('Capture exact pinned model-IV chart')};
}
function choose(ui,last='4'){ui.pick.value=sheet.id;ui.pick.onchange();ui.last.value=last;ui.last.oninput();}
'''
CHECKS=r'''
(async()=>{
 const spec=dockIvSeriesSpec(sheet,ctx,l,'A',1,4),read=async id=>fixture.records[id],p=await dockIvSeriesProject(spec,fixture.checked,read,()=>true);
 assert.equal(p.unit,'model_IV_percent');assert.equal(p.known_count,3);assert.equal(p.rows[2].value,null);assert.equal(p.unavailable_count,1);
 assert.equal(p.scope.source_report_sha256,fixture.sourceSHA);assert.equal(p.scope.risk_free_rate_pct,'6');assert.equal(p.scope.underlying,'NIFTY');
 assert.equal(p.rows[0].value,fixture.checked.cells.A1.value);assert.equal(p.rows[0].option_row_sha256,fixture.checked.lineage.A1[0].option_row_sha256);
 assert.equal(p.rows[0].source_acquired_at,null);assert.equal(p.provider_reported,false);
 assert(!JSON.stringify(p).includes('9007199254740993')&&!JSON.stringify(p).includes('PRIVATE_CONTRACT_MARKER'));
 const bad=structuredClone(fixture.checked);bad.lineage.A1[0].source_report_sha256='0'.repeat(64);
 await assert.rejects(()=>dockIvSeriesProject(spec,bad,read,()=>true));
 const bad2=structuredClone(fixture.checked);bad2.cells.A3={value:'0',error:null};
 await assert.rejects(()=>dockIvSeriesProject(spec,bad2,read,()=>true));
 const other=structuredClone(fixture.records[fixture.ids[0]]);other.canonical_json=other.canonical_json.replace('NIFTY','OTHER');
 await assert.rejects(()=>dockIvSeriesRead(other,fixture.ids[0],()=>true));
 assert.throws(()=>dockIvSeriesSpec({...sheet,cells:{...sheet.cells,A2:sheet.cells.A1}},ctx,l,'A',1,4));
 assert.throws(()=>dockIvSeriesSpec({...sheet,cells:{...sheet.cells,A2:'=A1*2'}},ctx,l,'A',1,4));
 await assert.rejects(()=>dockIvSeriesProject({...spec,underlying:'OTHER'},fixture.checked,read,()=>true));
 // Change rate in a genuinely separately prepared model receipt, not a fake hash.
 const mixed={...spec,rows:[spec.rows[0],{...spec.rows[1],id:fixture.mixedId,formula:'=GB.IV("'+fixture.mixedId+'")'}],
  body:{...spec.body,report_ids:[...spec.body.report_ids,fixture.mixedId]}};
 const mixedReply={...fixture.checked,report_ids:mixed.body.report_ids,cells:{...fixture.checked.cells,A2:fixture.mixedChecked.cells.A2},lineage:{...fixture.checked.lineage,A2:fixture.mixedChecked.lineage.A2}};
 await assert.rejects(()=>dockIvSeriesProject(mixed,mixedReply,read,()=>true));
 const now=mount();choose(now);await now.capture.onclick();
 assert(now.host.all().some(x=>x.tag==='svg'&&x.attrs['aria-label'].includes('exact retained minutes')));
 assert.equal(now.host.all().filter(x=>x.tag==='polyline').length,1);
 assert.equal(now.host.all().filter(x=>x.tag==='circle').length,1);
 const table=now.host.all().find(x=>x.tag==='table');assert(table.textContent.includes('Unavailable'));
 assert(!table.textContent.includes('9007199254740993')&&!table.textContent.includes('PRIVATE_CONTRACT_MARKER'));
 assert.equal(calls.filter(([path])=>path.endsWith('/research/read')).length,4);
 assert.deepEqual(sheet.cells,fixture.cells);assert.deepEqual(sheet.sheet_pins,fixture.ids);assert.equal(changes,0);
 const u=mount();choose(u);u.first.value='3';u.first.oninput();u.last.value='3';u.last.oninput();await u.capture.onclick();
 assert(!u.host.all().some(x=>x.tag==='svg'));assert(u.host.all().some(x=>x.textContent.includes('chart withheld')));
 for(const view of dockTypedPivotViews)view.clear();assert(!now.host.all().some(x=>x.tag==='svg'));
 const pending=mount();choose(pending);hold=true;const running=pending.capture.onclick();
 await Promise.resolve();await Promise.resolve();await Promise.resolve();
 sheet.cells.A1='EDIT';dockMutation++;if(resume)resume();await running;
 assert.equal(sheet.cells.A1,'EDIT');assert(!pending.host.all().some(x=>x.tag==='svg'));assert.equal(changes,0);
 console.log('PINNED MODEL IV SERIES PASS: exact canonical model receipts, gap-aware chart, unavailable, typed lineage and stale-owner fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

class ModelIvSeriesTests(TestCase):
    def fixture(self):
        f=fixtures.OptionArchiveSnapshotTests()
        f.setUp()
        bundle=deepcopy(f.bundle)
        bundle["expiry"]="2025-02-02"
        for item in bundle["items"]:
            item["contract"]["expiry"]=bundle["expiry"]
            item["sample"].update(expected_minutes=6,missing_minutes=6-len(item["sample"]["rows"]))
        ce=bundle["items"][0]
        ce["contract"]["label"]="PRIVATE_CONTRACT_MARKER"
        minutes=[f.base+i for i in (1,2,3,5)]
        bundle["spot"].update(rows=[(m,"100","100","100","100",None) for m in minutes],expected_minutes=6,missing_minutes=2)
        ce["sample"].update(rows=[(m,"1","1","1","1",9007199254740993,20) for m in minutes],expected_minutes=6,missing_minutes=2,
            source_evidence={str(m):dict(batch_digest="a"*64,observed_at=None,revision_epoch=0) for m in minutes})
        initial=archive_prepare(bundle)
        for i,row in enumerate(initial["series"][0]["points"]):
            close=datetime.fromtimestamp(row["close_ms"]/1000,IST)
            years=(datetime.combine(date.fromisoformat(bundle["expiry"]),time(15,30),IST)-close).total_seconds()/(365*86400)
            price="1000" if i==2 else format(float(_engine().bs_price(100,100,years,.2+i*.01,"CE",r=.06)),".8f")
            m=minutes[i]
            ce["sample"]["rows"][i]=(m,price,price,price,price,9007199254740993,20)
        source=archive_prepare(bundle)
        raw,sourceSHA=canonical(source)
        source_id=str(uuid4())
        source_receipt=dict(private=True,report_id=source_id,evidence_sha256=sourceSHA,report=source)
        reports={}
        def one(i,rate="6"):
            r=model_prepare(source_receipt,dict(report_id=source_id,series_id=source["series"][0]["contract"]["series_id"],
                close_ms=source["series"][0]["points"][i]["close_ms"],rate_pct=rate,expiry_cutoff_ist="15:30",expected_sha256=None))
            rid=str(uuid4());raw,digest=canonical(r)
            reports[rid]=dict(private=True,report_id=rid,evidence_sha256=digest,canonical_json=raw,report=r)
            return rid
        ids=[one(i) for i in range(4)]
        self.assertEqual([reports[i]["report"]["implied_volatility_pct"] is None for i in ids],[False,False,True,False])
        mixedId=one(1,"7")
        cells={f"A{i+1}":'=GB.IV("'+rid+'")' for i,rid in enumerate(ids)}
        def checked(c,ids):
            return dict(evaluate_sheet(c,[pinned_value(reports[i]) for i in ids]),snapshot_mode=True,report_ids=ids)
        return dict(records=reports,ids=ids,cells=cells,checked=checked(cells,ids),sourceSHA=sourceSHA,mixedId=mixedId,
            mixedChecked=checked({"A2":'=GB.IV("'+mixedId+'")'},[mixedId]))

    def test_existing_workbench_wires_model_iv(self):
        self.assertIn("dockPinnedModelIvWorkbench(host,l);",transform_js)

    @skipUnless(which("node"),"Node required for actual model IV Workbench chart")
    def test_exact_model_receipts_and_chronological_chart(self):
        f=self.fixture()
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        digest_source=return_js[return_js.index("const dockSheetReturnSHA="):return_js.index("function dockSheetReturnSpec(")]+return_js[return_js.index("async function dockSheetReturnDigest("):return_js.index("function dockSheetReturnProject(")]
        raw_hash=measure_js[measure_js.index("async function dockSheetMeasureRawHash("):measure_js.index("function dockSheetMeasureLossless(")]
        renderer=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        script="const fixture="+json.dumps(f,ensure_ascii=False)+";"+HARNESS+canonical_source+digest_source+raw_hash+renderer+pivot_js+iv_js+CHECKS
        proc=run(["node","-"],input=script,text=True,capture_output=True,timeout=40)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        self.assertIn("PINNED MODEL IV SERIES PASS",proc.stdout)

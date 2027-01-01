"""Actual owner-pinned model IV through same-Lab graph and linked Workbench chart."""
from copy import deepcopy
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
from uuid import UUID
import json
import test_model_iv_series as models
from gb_backend.ai.research_sheet_graph import graph_scope,evaluate_graph
from gb_backend.ai.sheet_model_iv import pinned_value
from gb_backend.web.desk.lab_linked_iv_workbench import JS as linked_iv_js
from gb_backend.web.desk.lab_model_iv_workbench import JS as iv_js
from gb_backend.web.desk.lab_dataset_transform import JS as transform_js
from gb_backend.web.desk.lab_linked_sheet_series_workbench import JS as linked_series_js
from gb_backend.web.desk.lab_sheet_graph import JS as graph_js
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



const l=structuredClone(fixture.lab),target=fixture.target,terminal=fixture.terminal,middle=fixture.middle,calls=[];
let hold=false,resume=null;
const dockCurrent=()=>l,dockPanelContext=(p,l)=>p.context?{kind:l.kind,...p.context}:{kind:l.kind,members:l.members,strategy:l.strategy,draft:{underlying:'NIFTY'}};
const api=async(path,body)=>{
 calls.push([path,body]);
 if(path.endsWith('/sheet/graph'))return fixture.packet;
 if(path.endsWith('/research/read'))return hold?new Promise(r=>{resume=()=>r(fixture.records[body.report_id]);}):fixture.records[body.report_id];
 throw Error(path);
};
function mount(){
 const host=node('div');host.parent=root;dockLinkedModelIvWorkbench(host,l);
 const field=name=>host.all().find(x=>x.tag==='label'&&x.textContent===name).children[0],button=name=>host.all().find(x=>x.tag==='button'&&x.textContent===name);
 return {host,pick:host.all().find(x=>x.attrs['aria-label']==='Linked model IV target Sheet'),col:field('Linked model IV formula column'),
  first:field('First linked model IV Sheet row'),last:field('Last linked model IV Sheet row'),capture:button('Capture exact linked model-IV chart')};
}
function choose(ui,first='1',last='4'){ui.pick.value=target;ui.pick.onchange();ui.col.value='C';ui.col.onchange();ui.first.value=first;ui.first.oninput();ui.last.value=last;ui.last.oninput();}
'''
CHECKS=r'''
(async()=>{
 const packet=fixture.packet,draft=dockGraphInput(l),gHash=await dockGraphDigest(draft),read=async id=>fixture.records[id];
 await dockGraphMatch(packet,draft,target);
 const spec=dockLinkedIvSpec(packet,target,l,'C',1,4),p=await dockLinkedIvProject(spec,packet,gHash,read,()=>true);
 assert.equal(p.unit,'model_IV_percent');assert.equal(p.known_count,3);assert.equal(p.unavailable_count,1);
 assert.equal(p.rows[2].value,null);assert.equal(p.rows[0].path.length,3);assert.deepEqual(p.rows[0].path.map(x=>x.sheet_id),[target,middle,terminal]);
 assert.equal(p.graph_evidence_sha256,packet.evidence_sha256);assert.equal(p.input_sha256,gHash);
 assert.equal(p.scope.source_report_sha256,fixture.sourceSHA);
 assert(!JSON.stringify(p).includes('9007199254740993')&&!JSON.stringify(p).includes('PRIVATE_CONTRACT_MARKER'));
 const by=(q,id)=>q.sheets.find(x=>x.sheet.sheet_id===id);
 const bad=structuredClone(packet);by(bad,middle).result.lineage.B1[0].source_report_sha256='0'.repeat(64);
 await assert.rejects(()=>dockGraphMatch(bad,draft,target));assert.throws(()=>dockLinkedIvSpec(bad,target,l,'C',1,4));
 const bad2=structuredClone(packet);by(bad2,terminal).sheet.source_pins[0].evidence_sha256='a'.repeat(64);
 assert.throws(()=>dockLinkedIvSpec(bad2,target,l,'C',1,4));
 const wrong=structuredClone(l);wrong.panels.find(x=>x.id===terminal).context={members:[],strategy:{strategy_id:terminal,snapshot_hash:'f'.repeat(64)}};
 assert.throws(()=>dockLinkedIvSpec(packet,target,wrong,'C',1,4));
 assert.throws(()=>dockLinkedIvSpec(fixture.cyclePacket,target,fixture.cycleLab,'C',1,4));
 const mixedSpec=dockLinkedIvSpec(fixture.mixedPacket,target,fixture.mixedLab,'C',1,4);
 await assert.rejects(()=>dockLinkedIvProject(mixedSpec,fixture.mixedPacket,gHash,read,()=>true));
 const orderSpec=dockLinkedIvSpec(fixture.orderPacket,target,fixture.orderLab,'C',1,4);
 await assert.rejects(()=>dockLinkedIvProject(orderSpec,fixture.orderPacket,gHash,read,()=>true));
 const ui=mount();choose(ui);await ui.capture.onclick();
 assert(ui.host.all().some(x=>x.tag==='svg'&&x.attrs['aria-label'].includes('exact retained minutes')));
 assert.equal(ui.host.all().filter(x=>x.tag==='polyline').length,1);assert.equal(ui.host.all().filter(x=>x.tag==='circle').length,1);
 assert(ui.host.all().some(x=>x.tag==='table'&&x.textContent.includes('Linked Sheet / cell / input / context SHA-256 path')));
 assert(ui.host.all().some(x=>x.tag==='table'&&x.textContent.includes('Unavailable')));
 assert(!JSON.stringify(ui.host.all().filter(x=>x.tag==='table').map(x=>x.textContent)).includes('PRIVATE_CONTRACT_MARKER'));
 assert.equal(calls.filter(([path])=>path.endsWith('/research/read')).length,4);
 assert.deepEqual(l,fixture.lab);assert.equal(changes,0);
 const unknown=mount();choose(unknown,'3','3');await unknown.capture.onclick();assert(!unknown.host.all().some(x=>x.tag==='svg'));
 assert(unknown.host.all().some(x=>x.textContent.includes('chart withheld')));
 for(const view of dockTypedPivotViews)view.clear();assert(!ui.host.all().some(x=>x.tag==='svg'));
 const pending=mount();choose(pending);hold=true;const running=pending.capture.onclick();
 // The graph and manifest SHA validations are async WebCrypto operations.
 // Wait only for the explicitly intercepted selected-read request.
 for(let i=0;!resume&&i<200;i++)await new Promise(r=>setTimeout(r,1));
 assert(resume,'selected read started');l.panels.find(x=>x.id===middle).cells.B1='EDIT';dockMutation++;resume();await running;
 assert.equal(l.panels.find(x=>x.id===middle).cells.B1,'EDIT');assert(!pending.host.all().some(x=>x.tag==='svg'));assert.equal(changes,0);
 console.log('LINKED MODEL IV GRAPH PASS: actual graph and model pins, pure path, transitive lineage, gap chart and stale fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

class LinkedModelIvTests(TestCase):
    def fixture(self):
        f=models.ModelIvSeriesTests().fixture()
        lab_id,terminal,middle,target=[str(UUID(int=n)) for n in (100,101,102,103)]
        def link(i,cell):return f'=GB.CELL("{i}","{cell}")'
        def panel(i,name,cells,pins=()):
            return dict(id=i,tool="sheet",wide=False,note="",sheet_name=name,cells=cells,sheet_pins=list(pins),sheet_settings={})
        lab=dict(id=lab_id,name="Linked model IV",kind="options",members=[],strategy=None,panels=[
            panel(terminal,"Terminal",f["cells"],f["ids"]),
            panel(middle,"Intermediate",{f"B{i}":link(terminal,f"A{i}") for i in range(1,5)}),
            panel(target,"Target",{f"C{i}":link(middle,f"B{i}") for i in range(1,5)})])
        def exact(draft):
            checked,sheets=graph_scope(draft)
            sources={s["sheet_id"]:dict(results=[pinned_value(f["records"][rid]) for rid in s["report_ids"]],
                literal_lineage=None,pins=[dict(report_id=rid,evidence_sha256=f["records"][rid]["evidence_sha256"]) for rid in s["report_ids"]]) for s in sheets}
            return evaluate_graph(checked["id"],sheets,sources)
        packet=exact(lab)
        mixedLab=deepcopy(lab)
        mixedLab["panels"][0]["cells"]["A2"]='=GB.IV("'+f["mixedId"]+'")'
        mixedLab["panels"][0]["sheet_pins"].append(f["mixedId"])
        orderLab=deepcopy(lab)
        orderLab["panels"][0]["cells"]["A1"],orderLab["panels"][0]["cells"]["A2"]=orderLab["panels"][0]["cells"]["A2"],orderLab["panels"][0]["cells"]["A1"]
        cycleLab=deepcopy(lab);cycleLab["panels"][2]["cells"]["C1"]=link(target,"C1")
        self.assertEqual(next(x for x in packet["sheets"] if x["sheet"]["sheet_id"]==target)["result"]["cells"]["C3"]["error"],"UNAVAILABLE")
        return dict(lab=lab,packet=packet,target=target,terminal=terminal,middle=middle,records=f["records"],sourceSHA=f["sourceSHA"],
            mixedLab=mixedLab,mixedPacket=exact(mixedLab),orderLab=orderLab,orderPacket=exact(orderLab),cycleLab=cycleLab,cyclePacket=exact(cycleLab))

    def test_existing_workbench_wires_linked_model_iv(self):
        self.assertIn("dockLinkedModelIvWorkbench(host,l);",transform_js)

    @skipUnless(which("node"),"Node required for actual linked model IV Workbench")
    def test_actual_graph_pin_and_gap_chart(self):
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        digest_source=return_js[return_js.index("const dockSheetReturnSHA="):return_js.index("function dockSheetReturnSpec(")]+return_js[return_js.index("async function dockSheetReturnDigest("):return_js.index("function dockSheetReturnProject(")]
        raw_hash=measure_js[measure_js.index("async function dockSheetMeasureRawHash("):measure_js.index("function dockSheetMeasureLossless(")]
        renderer=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        script="const fixture="+json.dumps(self.fixture(),ensure_ascii=False)+";"+HARNESS+canonical_source+digest_source+raw_hash+renderer+graph_js+linked_series_js+pivot_js+iv_js+linked_iv_js+CHECKS
        proc=run(["node","-"],input=script,text=True,capture_output=True,timeout=40)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        self.assertIn("LINKED MODEL IV GRAPH PASS",proc.stdout)

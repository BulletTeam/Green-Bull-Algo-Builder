"""Exact immutable selected scan Sheet cross-section through actual Workbench renderer."""
from copy import deepcopy
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless
import json
import test_scan_result_snapshot as fixtures
from gb_backend.ai.scan_receipts import seal_page
from gb_backend.ai.scan_result_snapshot import mapping, unchanged_literal_lineage
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_scan_dataset import JS as scan_js
from gb_backend.web.desk.lab_linked_highlights import JS as highlight_js
from gb_backend.web.desk.lab_tools import JS as tools_js
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_dataset_transform import JS as transform_js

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
const node=(tag,text)=>new El(tag,text),document={hidden:false,querySelectorAll:()=>[],createElementNS:(ns,tag)=>new El(tag,'')};
const dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const dockField=(text,type,value,attrs={})=>{const label=node('label',text),input=node('input');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
const dockChoice=(text,choices,value)=>{const label=node('label',text),select=node('select');for(const [key,name] of choices)select.append(new Option(name,key));select.value=value;label.append(select);return [label,select];};
const labTable=(h,headers,rows)=>h.append(node('table',JSON.stringify([headers,rows])));


const calls=[],l={kind:'portfolio',members:fixture.members,panels:[]},sheet={id:'sheet',tool:'sheet',cells:{...fixture.mapped.cells},sheet_pins:[fixture.mapped.report_id]};
l.panels.push(sheet);
const dockCurrent=()=>l,dockPanelContext=(p,l)=>({kind:l.kind,members:l.members}),dockTypedPivotViews=new Set();
const dockChange=()=>{changes++;dockMutation++;},confirm=()=>true;
let hold=false,resume=null;
const api=async(path,body)=>{
 calls.push([path,body]);
 if(path.endsWith('/library'))return {private:true,items:[{report_id:fixture.mapped.report_id,digest:fixture.mapped.evidence_sha256,exchange:'NSE',timeframe:'scan_result',as_of:'2025-01-03'}]};
 if(path.endsWith('/dataset/scan'))return fixture.mapped;
 if(path.endsWith('/sheet/snapshot'))return hold?new Promise(r=>{resume=r;}):fixture.checked;
 throw Error(path);
};
function mount(){
 const host=node('div');host.parent=root;dockScanDatasetTransfer(host,l);
 const field=name=>host.all().find(x=>x.attrs['aria-label']===name),button=name=>host.all().find(x=>x.tag==='button'&&x.textContent===name);
 return {host,field,button};
}
async function preview(ui){
 await ui.button('Load selected scan datasets').onclick();ui.field('Saved selected scan dataset').value=fixture.mapped.report_id;
 ui.field('Destination scan sheet').value=sheet.id;ui.field('Destination scan sheet').onchange();await ui.button('Preview exact scan mapping').onclick();
 return {m:ui.field('Scan cross-section measure'),a:ui.field('First original scan row'),b:ui.field('Last original scan row'),capture:ui.button('Capture exact pinned scan cross-section')};
}
'''
CHECKS=r'''
(async()=>{
 const r=fixture.mapped,ctx=dockPanelContext(sheet,l);
 const d=await dockScanCrossCapture(r,sheet,ctx,fixture.checked,'D',1,3,()=>true);
 assert.equal(d.observed_day,'2025-01-01');assert.equal(d.unit,'percent');assert.equal(d.known_count,2);
 assert.equal(d.rows[0].value,'0.0000');assert.equal(d.rows[1].value,'-2.5000');assert.equal(d.rows[2].value,null);
 assert.equal(d.rows[0].fields.change_pct.cell,'D1');assert.equal(d.rows[0].scan_row_sha256,r.lineage.D1[0].scan_row_sha256);
 assert.equal(d.rows[0].observation_sha256,r.rows[0].observation_sha256);
 const v=await dockScanCrossCapture(r,sheet,ctx,fixture.checked,'E',1,3,()=>true);
 assert.equal(v.rows[0].value,'9007199254740993');assert.equal(v.rows[1].value,null);
 const unknown=await dockScanCrossCapture(r,sheet,ctx,fixture.checked,'E',2,3,()=>true);
 assert.equal(unknown.observed_day,null);assert.equal(unknown.known_count,0);const nochart=node('div');dockScanCrossChart(nochart,unknown);
 assert(!nochart.all().some(x=>x.tag==='svg'));assert(nochart.all().some(x=>x.textContent.includes('no chart or synthetic zero')));
 const wrong=structuredClone(fixture.checked);wrong.lineage.D1[0].observation_sha256='0'.repeat(64);
 await assert.rejects(()=>dockScanCrossCapture(r,sheet,ctx,wrong,'D',1,3,()=>true));
 const invalid=structuredClone(fixture.checked);invalid.cells.E1.value='9007199254740992';
 await assert.rejects(()=>dockScanCrossCapture(r,sheet,ctx,invalid,'E',1,1,()=>true));
 const edited={...sheet,cells:{...sheet.cells,A1:'NSE:OTHER'}};
 await assert.rejects(()=>dockScanCrossCapture(r,edited,ctx,fixture.checked,'D',1,3,()=>true));
 await assert.rejects(()=>dockScanCrossCapture(r,sheet,{...ctx,members:ctx.members.slice(1)},fixture.checked,'D',1,3,()=>true));
 await assert.rejects(()=>dockScanCrossCapture(r,{...sheet,sheet_pins:[r.report_id,'other']},ctx,fixture.checked,'D',1,3,()=>true));
 await assert.rejects(()=>dockScanCrossCapture(fixture.mixed,{...sheet,cells:fixture.mixed.cells,sheet_pins:[fixture.mixed.report_id]},ctx,fixture.mixedChecked,'D',1,3,()=>true));
 const ui=mount(),controls=await preview(ui);assert(controls.capture);
 controls.m.value='D';controls.m.onchange();await controls.capture.onclick();
 assert(ui.host.all().some(x=>x.tag==='svg'&&x.attrs['aria-label'].includes('cross-section')));
 assert.equal(ui.host.all().filter(x=>x.tag==='rect').length,1);assert.equal(ui.host.all().filter(x=>x.tag==='circle').length,1);
 assert(ui.host.all().some(x=>x.tag==='title'&&x.textContent.includes('-2.5000 percent')));
 assert(!calls.some(([path])=>path.endsWith('/save')));assert.equal(changes,0);
 assert.deepEqual(sheet.cells,r.cells);assert.deepEqual(sheet.sheet_pins,[r.report_id]);
 controls.m.value='E';controls.m.onchange();await controls.capture.onclick();
 assert(ui.host.all().some(x=>x.tag==='title'&&x.textContent.includes('9007199254740993')));
 for(const capture of dockTypedPivotViews)capture.clear();
 assert(!ui.host.all().some(x=>x.tag==='svg'));assert(controls.capture.disabled);
 const ui2=mount(),c2=await preview(ui2);c2.m.value='D';c2.m.onchange();
 hold=true;const pending=c2.capture.onclick();sheet.cells.D1='999';dockMutation++;resume(fixture.checked);await pending;
 assert.equal(sheet.cells.D1,'999');assert(!ui2.host.all().some(x=>x.tag==='svg'));assert.equal(changes,0);
 console.log('PINNED SCAN CROSS SECTION PASS: actual mapped/evaluated cells, lossless single-unit chart, null separation, row/day/owner fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

class ScanCrossSectionTests(TestCase):
    def fixture(self):
        f=fixtures.ScanResultSnapshotTests()
        f.setUp()
        f.page["items"][0]["change_pct"]="0.0000"
        f.page["items"][1]["change_pct"]="-2.5000"
        f.page=seal_page(f.page)
        def exact():
            r=f.receipt(f.ids)
            mapped=mapping(r,f.members)
            checked=dict(evaluate_sheet(mapped["cells"],[],literal_lineage=unchanged_literal_lineage(mapped,mapped["cells"])),
                         snapshot_mode=True,report_ids=[mapped["report_id"]])
            return mapped,checked
        mapped,checked=exact()
        f.page["items"][1]["day"]="2025-01-02"
        f.page["items"][1]["fetched_at"]="2025-01-02T18:00:00Z"
        f.page=seal_page(f.page)
        mixed,mixedChecked=exact()
        return dict(mapped=mapped,checked=checked,mixed=mixed,mixedChecked=mixedChecked,members=f.members)

    def test_exact_existing_workbench_entrypoint(self):
        self.assertIn("dockScanDatasetTransfer(host,l)",transform_js)
        self.assertIn("dockScanCrossView(out,l,dest,r,()=>preview===r);",scan_js)

    @skipUnless(which("node"),"Node needed for actual scan Workbench renderer")
    def test_exact_mapped_snapshot_and_typed_cross_section(self):
        f=self.fixture()
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        digest_source=return_js[return_js.index("async function dockSheetReturnDigest("):return_js.index("function dockSheetReturnProject(")]
        script="const fixture="+json.dumps(f,ensure_ascii=False)+";"+HARNESS+canonical_source+digest_source+highlight_js+scan_js+CHECKS
        proc=run(["node","-"],input=script,text=True,capture_output=True,timeout=40)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        self.assertIn("PINNED SCAN CROSS SECTION PASS",proc.stdout)

"""Exact complete pivot transfer through canonical transform and Sheet evaluator."""
from copy import deepcopy
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless
from uuid import uuid4
import json

from gb_backend.ai.dataset_transform import transform
from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_pivot_sheet import JS
from gb_backend.web.desk.lab_transform_sheet import JS as transform_sheet_js
from gb_backend.web.desk.lab_dataset_transform import JS as workbench_js
from gb_backend.web.desk.lab_tools import JS as tools_js

CANONICAL=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
let epoch=1,dockMutation=1,changes=0,paused=0,active=true,requests=[],answer;
const member={exchange:'NSE',symbol:'ABC',weight:'1'};
const empty={id:'empty',tool:'sheet',cells:{},sheet_pins:[]},filled={id:'filled',tool:'sheet',cells:{A1:'keep'},sheet_pins:[]};
const other={id:'other',tool:'sheet',cells:{},sheet_pins:[],context:{kind:'stock',members:[{exchange:'NSE',symbol:'XYZ',weight:'1'}]}};
const lab={id:'lab',kind:'stock',members:[member],panels:[empty,filled,other]};
const dockCurrent=()=>lab,dockPanelContext=(p,l)=>p.context||l;
function dockStopAutosave(){paused++;}function dockChange(){changes++;dockMutation++;}
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.value='';this.attrs={};this.disabled=false;}
 append(...v){for(const el of v){this.children.push(el);el.parent=this;if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
 setAttribute(k,v){this.attrs[k]=v;}
 get isConnected(){return !!this.parent?.isConnected;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
}
class Option extends El{constructor(text,value){super('option',text);this.value=value;}}
const node=(tag,text)=>new El(tag,text),dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const host=()=>{const x=node('div');x.parent=root;return x;};
async function api(path,body){requests.push({path,body});return await answer(path,body);}
function widgets(h){return {dest:h.all().find(x=>x.attrs['aria-label']==='Destination pivot sheet'),group:h.all().find(x=>x.attrs['aria-label']==='Complete pivot group'),map:h.all().find(x=>x.tag==='button'&&x.textContent==='Map complete pivot group into empty sheet'),status:h.all().find(x=>x.attrs.role==='status')};}
function mount(r){const h=host();dockPivotSheetTransfer(h,lab,r,()=>active);return widgets(h);}
'''
CHECKS=r'''
(async()=>{
 const r=fixture.result,key=r.pivot[0].group,plan=dockPivotSheetPlan(r,key);
 assert.deepEqual(plan.cells,fixture.cells);
 assert.equal(await dockPivotDigest(plan.rows),r.pivot[0].input_rows_sha256);
 assert.equal(plan.cells.C6,'Unavailable');assert.equal(plan.cells.E12,'=SUM(C5,C7)');
 assert.equal(plan.cells.B12,'=AVG(B5,B6,B7)');assert.equal(plan.cells.F12,'=COUNT(B5:B7)');
 dockPivotSheetChecked(fixture.checked,plan,r,undefined);
 const bad=structuredClone(fixture.checked);bad.lineage.B12.pop();assert.throws(()=>dockPivotSheetChecked(bad,plan,r,undefined));
 const badUnit=structuredClone(fixture.checked);badUnit.lineage.E12[0].unit='INR';assert.throws(()=>dockPivotSheetChecked(badUnit,plan,r,undefined));
 const badValue=structuredClone(fixture.checked);badValue.cells.E12.value='9007199254740992';assert.throws(()=>dockPivotSheetChecked(badValue,plan,r,undefined));
 const unknown=dockPivotSheetPlan(fixture.unknown,fixture.unknown.pivot[0].group);
 assert.equal(unknown.cells.E12,'Unavailable');assert.equal(unknown.cells.C5,'Unavailable');
 dockPivotSheetChecked(fixture.unknown_checked,unknown,fixture.unknown,undefined);
 assert.throws(()=>dockPivotSheetPlan(fixture.oversize,fixture.oversize.pivot[0].group));
 const subset=structuredClone(r);subset.pivot[0].source_days.pop();assert.throws(()=>dockPivotSheetPlan(subset,key));
 const w=mount(r);assert(w.map.disabled);assert(!w.dest.children.some(x=>x.value==='filled'));
 w.group.value=key;w.group.onchange();w.dest.value='other';w.dest.onchange();assert(w.map.disabled);
 w.dest.value='empty';w.dest.onchange();assert(!w.map.disabled);
 answer=(path,body)=>path.endsWith('/transform')?r:fixture.checked;
 await w.map.onclick();assert.deepEqual(requests.map(x=>x.path),['/api/workspace/labs/dataset/transform','/api/workspace/labs/sheet/snapshot']);
 assert.deepEqual(empty.cells,plan.cells);assert.deepEqual(empty.sheet_pins,[r.report_id]);assert.equal(filled.cells.A1,'keep');assert.equal(paused,1);assert.equal(changes,1);
 assert.deepEqual(requests[1].body.report_ids,[r.report_id]);
 // Changed owner response cannot reach snapshot or overwrite local sheet.
 empty.cells={};empty.sheet_pins=[];dockMutation++;const w2=mount(r);w2.group.value=key;w2.dest.value='empty';w2.dest.onchange();
 answer=(path,body)=>({...r,evidence_sha256:'0'.repeat(64)});await w2.map.onclick();
 assert.equal(requests.length,3);assert.deepEqual(empty.cells,{});
 answer=(path,body)=>path.endsWith('/transform')?r:badUnit;await w2.map.onclick();assert.equal(requests.length,5);assert.deepEqual(empty.cells,{});
 let finish,start;const waiting=new Promise(resolve=>{start=resolve});
 answer=(path,body)=>path.endsWith('/transform')?r:new Promise(resolve=>{finish=()=>resolve(fixture.checked);start();});
 const pending=w2.map.onclick();await waiting;empty.cells.A1='new edit';dockMutation++;finish();await pending;
 assert.equal(empty.cells.A1,'new edit');assert.deepEqual(empty.sheet_pins,[]);assert.equal(changes,1);
 console.log('COMPLETE PIVOT SHEET PASS: actual transform group, exact Decimal aggregate, transitive owner lineage, unknown and stale fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

class CompletePivotSheetTests(TestCase):
    def make_fixture(self,volume_state="all",large=False):
        vals=[("100","9007199254740993"),("120",None),("110","0"),("130","20")]
        if large: vals=[("100","1")]*7
        bars=[dict(day=f"2025-01-{i:02d}",open=close,high=close,low=close,close=close,
                   volume=int(volume) if volume is not None else None,fetched_at="2025-02-01T00:00:00Z")
              for i,(close,volume) in enumerate(vals,1)]
        report=dict(exchange="NSE",symbol="ABC",source="stored_yahoo_daily",timeframe="daily",bars=bars,as_of=bars[-1]["day"],live=False,execution_eligible=False)
        receipt=dict(report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report,private=True)
        scope=dict(report_id=receipt["report_id"],report_sha256=receipt["evidence_sha256"],exchange="NSE",symbol="ABC",
                   start=bars[0]["day"],end=bars[-1]["day"],min_close=None,max_close="120",volume_state=volume_state,
                   group_by="month",metrics=["close_mean","close_min","close_max","known_volume_sum"])
        return receipt,transform(receipt,scope)

    def mapped(self,receipt,result):
        argument="const receipt="+json.dumps(result,ensure_ascii=False)+";"
        mapped=run(["node","-"],input=argument+CANONICAL+transform_sheet_js+JS+
                   "console.log(JSON.stringify(dockPivotSheetPlan(receipt,receipt.pivot[0].group).cells));",
                   text=True,capture_output=True,timeout=20)
        self.assertEqual(mapped.returncode,0,mapped.stderr)
        cells=json.loads(mapped.stdout)
        members=[dict(exchange="NSE",symbol="ABC",weight="1")]
        checked=dict(evaluate_sheet(cells,pinned_results(members,[receipt])),snapshot_mode=True)
        return cells,checked

    def test_workbench_user_entry(self):
        self.assertIn("dockPivotSheetTransfer(out,l,result,alive);",workbench_js)
        self.assertIn("function dockPivotSheetTransfer(",workbench_js)

    @skipUnless(which("node"),"Node needed for real pivot transfer witness")
    def test_actual_pivot_formula_lineage_and_ui(self):
        receipt,result=self.make_fixture()
        cells,checked=self.mapped(receipt,result)
        self.assertEqual(Decimal(checked["cells"]["B12"]["value"]),Decimal("110"))
        self.assertEqual(checked["cells"]["E12"]["value"],"9007199254740993")
        self.assertEqual({x["day"] for x in checked["lineage"]["B12"]},set(result["pivot"][0]["source_days"]))
        self.assertEqual({x["day"] for x in checked["lineage"]["E12"]},{"2025-01-01","2025-01-03"})
        self.assertEqual(checked["cells"]["C6"]["value"],"Unavailable")
        unknown_receipt,unknown=self.make_fixture("unknown")
        _,unknown_checked=self.mapped(unknown_receipt,unknown)
        _,oversize=self.make_fixture(large=True)
        fixture=dict(result=result,cells=cells,checked=checked,unknown=unknown,unknown_checked=unknown_checked,oversize=oversize)
        script="const fixture="+json.dumps(fixture,ensure_ascii=False)+";"+HARNESS+CANONICAL+transform_sheet_js+JS+CHECKS
        output=run(["node","-"],input=script,text=True,capture_output=True,timeout=40)
        self.assertEqual(output.returncode,0,output.stdout+output.stderr)
        self.assertIn("COMPLETE PIVOT SHEET PASS",output.stdout)

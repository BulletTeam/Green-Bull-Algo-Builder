"""Exact transform mapping: real endpoint formulas, provenance and stale fences."""
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless
from decimal import Decimal
from uuid import uuid4
from gb_backend.ai.dataset_transform import transform
from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet import evaluate_sheet
import json

from gb_backend.web.desk.lab_transform_sheet import JS

HARNESS = r'''
const assert=require('node:assert/strict');
const crypto=require('node:crypto').webcrypto;
const replayCanonicalJSON=value=>JSON.stringify(value);
let epoch=1,dockMutation=1,changes=0,paused=0,active=true,requests=[],answer;
const report_id='12345678-1234-1234-1234-123456789abc',sourceHash='a'.repeat(64);
const member={exchange:'NSE',symbol:'RELIANCE',weight:'1'};
const empty={id:'empty',tool:'sheet',cells:{},sheet_pins:[]};
const filled={id:'filled',tool:'sheet',cells:{A1:'protected'},sheet_pins:[]};
const other={id:'other',tool:'sheet',cells:{},sheet_pins:[],context:{kind:'stock',members:[{exchange:'NSE',symbol:'OTHER',weight:'1'}]}};
const lab={id:'lab',kind:'stock',members:[member],panels:[empty,filled,other]};
const dockCurrent=()=>lab,dockPanelContext=(p,l)=>p.context||l;
function dockStopAutosave(){paused++;}
function dockChange(){changes++;dockMutation++;}
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.value='';this.attrs={};this.disabled=false;this.min='';this.max='';}
 append(...v){for(const el of v){this.children.push(el);el.parent=this;if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
 setAttribute(k,v){this.attrs[k]=v;}
 get isConnected(){return !!this.parent?.isConnected;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
 checkValidity(){const n=Number(this.value);return this.value!==''&&Number.isSafeInteger(n)&&n>=Number(this.min)&&n<=Number(this.max);}
}
class Option extends El{constructor(text,value){super('option',text);this.value=value;}}
const node=(tag,text)=>new El(tag,text);
const dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const dockField=(text,type,value,attrs)=>{const label=node('label',text),input=node('input','');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
function host(){const x=node('div');x.parent=root;return x;}
async function api(path,body){requests.push({path,body});return await answer(path,body);}
const validSnapshot=body=>{
 const lineage={},cells={};
 for(const [k,value] of Object.entries(body.cells)){
  if(value.startsWith('=')){
   const n=k.slice(1),dayText=body.cells['A'+n],priorText=body.cells['C'+n],idx=Number(dayText.slice(-2));
   cells[k]={value:row(idx).change_from_previous_observed_pct,error:null};
   lineage[k]=[dayText,priorText].map(day=>({day,report_id,evidence_sha256:sourceHash,exchange:'NSE',symbol:'RELIANCE',field:'CLOSEAT',unit:'INR',
    fetched_at:day+'T17:01:00+05:30'}));
  }else cells[k]={value,error:null};
 }
 return {snapshot_mode:true,live:false,execution_eligible:false,cells,lineage,...(body.sheet_settings===undefined?{}:{sheet_settings:body.sheet_settings})};
};
answer=(path,body)=>validSnapshot(body);
function day(i){return '2025-01-'+String(i).padStart(2,'0');}
const rowHash=i=>String(i).padStart(64,'0');
function row(i){
 return {day:day(i),close:i<3?'100.00':'80.00',volume:null,fetched_at:day(i)+'T17:01:00+05:30',
 change_from_previous_observed_pct:i===1?null:i===3?'-20.00000000':'0.00000000',
 preceding_day:i===1?null:day(i-1),preceding_row_sha256:i===1?null:rowHash(i-1),source_row_sha256:rowHash(i)};
}
async function sealed(n=12){
 const r={version:'daily_pinned_transform_v1',report_id,source_evidence_sha256:sourceHash,exchange:'NSE',symbol:'RELIANCE',
 source:'stored_yahoo_daily',scope:{report_id,report_sha256:sourceHash,exchange:'NSE',symbol:'RELIANCE',start:day(1),end:day(12)},
 selected_observations:n,rows:Array.from({length:n},(_,i)=>row(i+1)),live:false,execution_eligible:false,point_in_time_verified:false};
 r.evidence_sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(r))))).map(x=>x.toString(16).padStart(2,'0')).join('');
 return r;
}
function widgets(h){
 return {dest:h.all().find(x=>x.attrs['aria-label']==='Destination transform sheet'),
   first:h.all().find(x=>x.tag==='label'&&x.textContent==='First transformed row').children[0],
   last:h.all().find(x=>x.tag==='label'&&x.textContent==='Last transformed row').children[0],
   map:h.all().find(x=>x.tag==='button'&&x.textContent.startsWith('Map selected')),status:h.all().find(x=>x.attrs.role==='status')};
}
'''
CASES = r'''
(async()=>{
 const r=await sealed(),cells=dockTransformSheetCells(r,1,9);
 assert.equal(Object.keys(cells).length,72);
 assert.equal(cells.B1,'sha256:'+r.evidence_sha256);
 assert.equal(cells.D1,'sha256:'+sourceHash);
 assert.equal(cells.B2,report_id);
 assert.equal(cells.B4,'Unavailable');assert.equal(cells.C4,'Unavailable');assert.equal(cells.F4,'Unavailable');
 assert.equal(cells.B5,'=(GB.CLOSEAT(F1,A5)/GB.CLOSEAT(F1,C5)-1)*100');assert.equal(cells.B6,'=(GB.CLOSEAT(F1,A6)/GB.CLOSEAT(F1,C6)-1)*100');
 assert.equal(dockTransformSheetRounded('0.123456785'),'0.12345678');assert.equal(dockTransformSheetRounded('-0.123456795'),'-0.12345680');
 assert.equal(cells.E5,'sha256:'+rowHash(2));assert.equal(cells.F5,'sha256:'+rowHash(1));
 assert.equal(cells.D5,'2025-01-02T17:01:00+05:30');
 assert.throws(()=>dockTransformSheetCells(r,1,10));
 assert.throws(()=>dockTransformSheetCells(r,0,1));
 assert.throws(()=>dockTransformSheetCells(r,12,13));
 const bad=structuredClone(r);bad.rows[1].preceding_row_sha256=null;
 assert.throws(()=>dockTransformSheetCells(bad,1,2));
 const conflict=structuredClone(r);conflict.rows[1].preceding_row_sha256=rowHash(3);
 assert.throws(()=>dockTransformSheetCells(conflict,1,2));
 const duplicate=structuredClone(r);duplicate.rows[1].source_row_sha256=rowHash(1);
 assert.throws(()=>dockTransformSheetCells(duplicate,1,2));
 const badDate=structuredClone(r);badDate.rows[1].day='2025-02-30';
 assert.throws(()=>dockTransformSheetCells(badDate,1,2));
 const badCount=structuredClone(r);badCount.rows[0].change_from_previous_observed_pct='=1+1';
 assert.throws(()=>dockTransformSheetCells(badCount,1,2));
 dockTransformSheetChecked(validSnapshot({cells}),cells,undefined,r,1,9);
 const forged=validSnapshot({cells});forged.cells.B5.value='1.00000000';
 assert.throws(()=>dockTransformSheetChecked(forged,cells,undefined,r,1,9));
 const wrongPin=validSnapshot({cells});wrongPin.lineage.B5[1].evidence_sha256='0'.repeat(64);
 assert.throws(()=>dockTransformSheetChecked(wrongPin,cells,undefined,r,1,9));

 const h=host();dockTransformSheetTransfer(h,lab,r,()=>active);let w=widgets(h);
 assert.equal(w.map.disabled,true);
 assert(!w.dest.children.some(o=>o.value==='filled'));
 w.dest.value='other';w.dest.onchange();assert.equal(w.map.disabled,true);
 w.dest.value='empty';w.dest.onchange();assert.equal(w.map.disabled,false);
 w.last.value='2';w.last.onchange();await w.map.onclick();
 assert.equal(requests.length,1);
 assert.equal(requests[0].path,'/api/workspace/labs/sheet/snapshot');
 assert.deepEqual(requests[0].body,{kind:'stock',members:[member],cells:dockTransformSheetCells(r,1,2),report_ids:[report_id]});
 assert.deepEqual(empty.cells,requests[0].body.cells);assert.deepEqual(empty.sheet_pins,[report_id]);
 assert.equal(filled.cells.A1,'protected');assert.equal(changes,1);assert.equal(paused,1);
 await w.map.onclick();assert.equal(requests.length,1);

 // Mutating a canonical result after receipt verification cannot reach snapshot.
 empty.cells={};empty.sheet_pins=[];dockMutation++;
 const h2=host();dockTransformSheetTransfer(h2,lab,r,()=>active);w=widgets(h2);
 w.dest.value='empty';w.dest.onchange();r.rows[1].change_from_previous_observed_pct='1.00000000';
 await w.map.onclick();assert.equal(requests.length,1);assert.equal(Object.keys(empty.cells).length,0);
 r.rows[1].change_from_previous_observed_pct='0.00000000';

 // Snapshot response mismatch must not alter any local sheet or pin.
 answer=(path,body)=>({...validSnapshot(body),execution_eligible:true});
 await w.map.onclick();assert.equal(requests.length,2);assert.equal(Object.keys(empty.cells).length,0);
 assert.equal(paused,1);answer=(path,body)=>validSnapshot(body);

 // Destination mutation while the snapshot is in flight fences the response.
 let finish,pendingReady;const waiting=new Promise(resolve=>{pendingReady=resolve;});
 answer=(path,body)=>new Promise(resolve=>{finish=()=>resolve(validSnapshot(body));pendingReady();});
 const pending=w.map.onclick();await waiting;
 empty.cells={A1:'new local edit'};dockMutation++;finish();await pending;
 assert.equal(empty.cells.A1,'new local edit');assert.deepEqual(empty.sheet_pins,[]);assert.equal(changes,1);assert.equal(paused,1);

 // Source scope lost: old mapping cannot make a request.
 active=false;const before=requests.length;await w.map.onclick();assert.equal(requests.length,before);
 console.log('exact transform formula mapping, predecessor report lineage, empty destination and stale scope PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class TransformSheetTests(TestCase):
    def test_normal_transform_renderer_wires_mapping(self):
        from gb_backend.web.desk.lab_dataset_transform import JS as rendered
        self.assertIn('dockTransformSheetTransfer(out,l,result,alive);',rendered)
        self.assertIn('if(digest!==result.evidence_sha256)',rendered)

    @skipUnless(which("node"), "Node needed for transform mapping UI regression")
    def test_exact_formula_mapping_and_stale_scope(self):
        result=run(["node","-e",HARNESS+JS+CASES],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("PASS",result.stdout)

    @skipUnless(which("node"), "Node needed for exact formula wire witness")
    def test_actual_selected_formula_endpoint_lineage(self):
        # A filtered observation lies between the selected rows. The formula
        # must still use its actual retained predecessor, not the last selected
        # row, and both source rows remain pinned to immutable evidence.
        days=[("2025-01-01","100"),("2025-01-02","120"),("2025-01-03","110"),("2025-01-04","130")]
        raw=[dict(day=day,close=close,open=close,high=close,low=close,volume="20",
                  fetched_at="2025-02-01T00:00:00Z") for day,close in days]
        report=dict(exchange="NSE",symbol="ABC",source="stored_yahoo_daily",timeframe="daily",
                    bars=raw,as_of=raw[-1]["day"],live=False,execution_eligible=False)
        receipt=dict(report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report,private=True)
        scope=dict(report_id=receipt["report_id"],report_sha256=receipt["evidence_sha256"],exchange="NSE",symbol="ABC",
                   start=days[0][0],end=days[-1][0],min_close="105",max_close="115",volume_state="all",
                   group_by="all",metrics=["change_mean_pct"])
        result=transform(receipt,scope)
        self.assertEqual(len(result["rows"]),1)
        self.assertEqual(result["rows"][0]["preceding_day"],days[1][0])
        argument="const receipt="+json.dumps(result,ensure_ascii=False)+";"
        mapped=run(["node","-"],input=argument+JS+"console.log(JSON.stringify(dockTransformSheetCells(receipt,1,1)));",
                   text=True,capture_output=True,timeout=20)
        self.assertEqual(mapped.returncode,0,mapped.stderr)
        cells=json.loads(mapped.stdout)
        self.assertIn("GB.CLOSEAT",cells["B4"])
        members=[dict(exchange="NSE",symbol="ABC",weight="1")]
        reply=dict(evaluate_sheet(cells,pinned_results(members,[receipt])),snapshot_mode=True)
        actual=reply["cells"]["B4"]
        self.assertIsNone(actual["error"])
        self.assertEqual(Decimal(actual["value"]).quantize(Decimal(".00000001")),Decimal(result["rows"][0]["change_from_previous_observed_pct"]))
        refs=reply["lineage"]["B4"]
        self.assertEqual({x["day"] for x in refs},{days[1][0],days[2][0]})
        self.assertTrue(all(x["report_id"]==receipt["report_id"] and x["evidence_sha256"]==receipt["evidence_sha256"] for x in refs))
        check="const reply="+json.dumps(reply,ensure_ascii=False)+";const cells="+json.dumps(cells,ensure_ascii=False)+";"
        verified=run(["node","-"],input=argument+check+JS+"dockTransformSheetChecked(reply,cells,undefined,receipt,1,1);",
                     text=True,capture_output=True,timeout=20)
        self.assertEqual(verified.returncode,0,verified.stderr)

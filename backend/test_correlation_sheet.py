"""Exact selected two-report correlation → normal research Sheet formula path."""
from datetime import date,timedelta
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
from uuid import uuid4
import json

from gb_backend.ai.dataset_correlation import compare
from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_dataset_correlation import JS
from gb_backend.web.desk.lab_tools import JS as tools_js


HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
let epoch=1,dockMutation=1,changes=0,paused=0,calls=[],response,active=true;
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.value='';this.attrs={};this.disabled=false;this.min='';this.max='';}
 append(...values){for(const el of values){this.children.push(el);el.parent=this;if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
 replaceChildren(...values){for(const el of this.children)el.parent=null;this.children=[];this.value='';this.append(...values);}
 setAttribute(k,v){this.attrs[k]=v;}
 get isConnected(){return !!this.parent?.isConnected;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
 checkValidity(){const n=Number(this.value);return this.value!==''&&Number.isInteger(n)&&n>=Number(this.min)&&n<=Number(this.max);}
}
class Option extends El{constructor(text,value){super('option',text);this.value=value;}}
const node=(tag,text)=>new El(tag,text);
const dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const dockField=(text,type,value,attrs={})=>{const label=node('label',text),input=node('input','');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
const labTable=(host,headers,rows)=>host.append(node('table',JSON.stringify([headers,rows])));
const dockNumericChart=()=>{};
const dockDownload=()=>{};
const empty={id:'empty',tool:'sheet',cells:{},sheet_pins:[]};
const filled={id:'filled',tool:'sheet',cells:{A1:'protected'},sheet_pins:[]};
const mismatch={id:'mismatch',tool:'sheet',cells:{},sheet_pins:[],context:{kind:'portfolio',members:[fixture.members[0]]}};
const lab={kind:'portfolio',members:fixture.members,panels:[empty,filled,mismatch]};
const dockCurrent=()=>active?lab:null,dockPanelContext=(p,l)=>p.context||l;
function dockStopAutosave(){paused++;}
function dockChange(){changes++;dockMutation++;}
async function api(path,body){
 calls.push({path,body});
 if(path.endsWith('/library'))return {private:true,items:fixture.items};
 if(path.endsWith('/correlation'))return fixture.receipt;
 assert.equal(path,'/api/workspace/labs/sheet/snapshot');
 assert.deepEqual(body,{kind:lab.kind,members:fixture.members,...fixture.mapping});
 return await response();
}
response=()=>fixture.reply;
const button=(h,text)=>h.all().find(x=>x.tag==='button'&&x.textContent===text);
const select=(h,label)=>h.all().find(x=>x.attrs['aria-label']===label);
const field=(h,label)=>h.all().find(x=>x.tag==='label'&&x.textContent===label).children[0];
async function open(){
 const host=node('div');host.parent=root;dockPinnedDatasetCorrelation(host,lab);
 await button(host,'Load exact correlation snapshots').onclick();
 select(host,'Left saved daily snapshot').value=fixture.receipt.left.report_id;
 select(host,'Right saved daily snapshot').value=fixture.receipt.right.report_id;
 field(host,'Matched return range start').value=fixture.receipt.scope.start;
 field(host,'Matched return range end').value=fixture.receipt.scope.end;
 await button(host,'Compare exact pinned returns').onclick();
 const dest=select(host,'Destination matched-return sheet');
 const first=field(host,'First matched interval'),last=field(host,'Last matched interval');
 const map=button(host,'Map matched intervals into empty sheet locally');
 assert(dest&&map);first.value='2';last.value='4';first.onchange();last.onchange();
 return {host,dest,first,last,map};
}
'''
CASES=r'''
(async()=>{
 assert.deepEqual(dockCorrSheetRows(fixture.receipt,2,4),fixture.mapping);
 assert.throws(()=>dockCorrSheetRows(fixture.receipt,1,11));
 const broken=structuredClone(fixture.receipt);broken.result.observations[1].left_endpoints[0].day='2025-02-01';
 assert.throws(()=>dockCorrSheetRows(broken,2,4));
 assert.equal(dockCorrSheetRounded('0.100005'),'0.1000');
 assert.equal(dockCorrSheetRounded('1.00015'),'1.0002');
 assert.equal(dockCorrSheetRounded('-1.00015'),'-1.0002');
 assert.equal(dockCorrSheetRounded('-0.00000'),'0.0000');
 dockCorrSheetChecked(fixture.reply,fixture.mapping,fixture.receipt,2,4);
 const forged=structuredClone(fixture.reply);forged.lineage.E3[0].report_id=fixture.receipt.right.report_id;
 assert.throws(()=>dockCorrSheetChecked(forged,fixture.mapping,fixture.receipt,2,4));
 const wrong=structuredClone(fixture.reply);wrong.cells.E3.value='9999';
 assert.throws(()=>dockCorrSheetChecked(wrong,fixture.mapping,fixture.receipt,2,4));
 let w=await open();assert(w.map.disabled);
 assert(!w.dest.children.some(o=>o.value==='filled'));
 w.dest.value='mismatch';w.dest.onchange();assert(w.map.disabled);
 w.dest.value='empty';w.dest.onchange();assert(!w.map.disabled);
 await w.map.onclick();
 assert.deepEqual(empty.cells,fixture.mapping.cells);
 assert.deepEqual(empty.sheet_pins,fixture.mapping.report_ids);
 assert.equal(filled.cells.A1,'protected');assert.equal(changes,1);assert.equal(paused,1);
 assert.equal(calls.filter(c=>c.path.endsWith('/snapshot')).length,1);
 // Changed source range invalidates the old result and controls immediately.
 field(w.host,'Matched return range end').oninput();
 await w.map.onclick();assert.equal(calls.filter(c=>c.path.endsWith('/snapshot')).length,1);
 empty.cells={};empty.sheet_pins=[];dockMutation++;
 w=await open();w.dest.value='empty';w.dest.onchange();
 const old=fixture.receipt.result.observations[1].left_pct;
 fixture.receipt.result.observations[1].left_pct='9.0000';
 await w.map.onclick();assert.equal(calls.filter(c=>c.path.endsWith('/snapshot')).length,1);
 assert.deepEqual(empty.cells,{});fixture.receipt.result.observations[1].left_pct=old;
 response=()=>forged;
 await w.map.onclick();assert.deepEqual(empty.cells,{});assert.equal(changes,1);
 response=()=>fixture.reply;
 let finish,started;const waiting=new Promise(resolve=>{started=resolve});
 response=()=>new Promise(resolve=>{finish=()=>resolve(fixture.reply);started()});
 const pending=w.map.onclick();await waiting;
 empty.cells={A1:'new local edit'};dockMutation++;finish();await pending;
 assert.deepEqual(empty.cells,{A1:'new local edit'});assert.deepEqual(empty.sheet_pins,[]);
 assert.equal(changes,1);assert.equal(paused,1);
 console.log('MATCHED RETURN SHEET TRANSFER PASS: both pinned report endpoints, calculated formulas, empty destination, stale and tamper refusal');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class CorrelationSheetTests(TestCase):
    def fixture(self):
        def receipt(symbol,prices,skip=()):
            rows=[]
            for i,p in enumerate(prices):
                if i in skip:continue
                day=(date(2025,1,1)+timedelta(days=i)).isoformat()
                rows.append(dict(day=day,close=str(p),open=str(p),high=str(p),low=str(p),
                                 volume="100",fetched_at="2025-02-01T00:00:00Z"))
            report=dict(exchange="NSE",symbol=symbol,source="stored_yahoo_daily",timeframe="daily",bars=rows,
                        as_of=rows[-1]["day"],instrument=dict(id=str(uuid4()),isin="INE000A01001" if symbol=="ABC" else "INE000B01002"),
                        live=False,execution_eligible=False)
            return dict(private=True,report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report)
        left=receipt("ABC",[100+i*i for i in range(20)])
        right=receipt("XYZ",[200+2*i*i for i in range(20)],skip={5})
        def ref(r):
            return dict(report_id=r["report_id"],report_sha256=r["evidence_sha256"],exchange="NSE",symbol=r["report"]["symbol"])
        result=compare(left,right,dict(left=ref(left),right=ref(right),start="2025-01-01",end="2025-01-20"))
        members=[dict(exchange="NSE",symbol=x,weight="1") for x in ("ABC","XYZ")]
        rows=result["result"]["observations"]
        cells=dict(A1="Matched receipt SHA-256",B1="sha256:"+result["evidence_sha256"],C1="Method",
                   D1="Matched observed close return (%)",E1="Selected intervals",F1=f"2–4 of {len(rows)}",
                   A2="Left instrument",B2="Right instrument",C2="Start observation",D2="End observation",
                   E2="Left return (%)",F2="Right return (%)")
        for n,row in enumerate(rows[1:4],3):
            cells.update({f"A{n}":"NSE:ABC",f"B{n}":"NSE:XYZ",f"C{n}":row["start"],f"D{n}":row["end"],
                          f"E{n}":f"=(GB.CLOSEAT(A{n},D{n})/GB.CLOSEAT(A{n},C{n})-1)*100",
                          f"F{n}":f"=(GB.CLOSEAT(B{n},D{n})/GB.CLOSEAT(B{n},C{n})-1)*100"})
        mapping=dict(cells=cells,report_ids=[left["report_id"],right["report_id"]])
        # Real existing pinned Sheet engine evaluates formulas; no mock return
        # math or invented endpoint lineage in the following browser harness.
        reply=dict(evaluate_sheet(cells,pinned_results(members,[left,right])),snapshot_mode=True)
        for n,row in enumerate(rows[1:4],3):
            for side,col,source in [("left","E",left),("right","F",right)]:
                cell=reply["cells"][f"{col}{n}"]
                self.assertIsNone(cell["error"])
                self.assertEqual(Decimal(cell["value"]).quantize(Decimal(".0001")),Decimal(row[f"{side}_pct"]))
                refs=reply["lineage"][f"{col}{n}"]
                self.assertEqual({x["day"] for x in refs},{row["start"],row["end"]})
                self.assertTrue(all(x["report_id"]==source["report_id"] and x["evidence_sha256"]==source["evidence_sha256"] for x in refs))
        with self.assertRaises(ValueError):pinned_results(members[:1],[left,right])
        items=[dict(report_id=x["report_id"],digest=x["evidence_sha256"],exchange="NSE",symbol=x["report"]["symbol"],
                    timeframe="daily",as_of=x["report"]["as_of"]) for x in (left,right)]
        return dict(receipt=result,mapping=mapping,reply=reply,members=members,items=items)

    def test_actual_pinned_decimal_formula_and_lineage(self):
        self.fixture()

    @skipUnless(which("node"),"Node needed for Workbench UI regression")
    def test_normal_workbench_renderer_maps_exact_selected_intervals(self):
        fixture=self.fixture()
        source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        script="const fixture="+json.dumps(fixture,ensure_ascii=False)+";"+HARNESS+source+JS+CASES
        result=run(["node","-"],input=script,text=True,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("MATCHED RETURN SHEET TRANSFER PASS",result.stdout)

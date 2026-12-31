"""Actual pinned Sheet Decimal evaluator → normal Workbench SVG and table."""
from datetime import date,timedelta
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
from uuid import uuid4
import json

from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_sheet_return_workbench import JS
from gb_backend.web.desk.lab_dataset_transform import JS as transform_js
from gb_backend.web.desk.lab_market_workbench import JS as chart_js
from gb_backend.web.desk.lab_tools import JS as tools_js


HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
let epoch=1,dockMutation=1,calls=[],response,active=true;
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.value='';this.attrs={};this.disabled=false;this.min='';this.max='';this.style={};this.classList={add(){}};}
 append(...values){for(const el of values){this.children.push(el);el.parent=this;if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
 replaceChildren(...values){for(const el of this.children)el.parent=null;this.children=[];this.value='';this.append(...values);}
 setAttribute(k,v){this.attrs[k]=String(v);}
 get isConnected(){return !!this.parent?.isConnected;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
 checkValidity(){const n=Number(this.value);return this.value!==''&&Number.isInteger(n)&&n>=Number(this.min)&&n<=Number(this.max);}
}
class Option extends El{constructor(text,value){super('option',text);this.value=value;}}
const node=(tag,text)=>new El(tag,text);
const document={createElementNS:(ns,tag)=>new El(tag,'')};
const dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const dockField=(text,type,value,attrs={})=>{const label=node('label',text),input=node('input','');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
const dockChoice=(text,choices,value)=>{const label=node('label',text),select=node('select','');for(const [key,name] of choices)select.append(new Option(name,key));select.value=value;label.append(select);return [label,select];};
const labTable=(host,headers,rows)=>host.append(node('table',JSON.stringify([headers,rows])));
const source=structuredClone(fixture.sheet),wrong={...structuredClone(fixture.sheet),id:fixture.wrong_id,context:{kind:'portfolio',members:[fixture.body.members[1]]}};
const lab={kind:'portfolio',members:fixture.body.members,panels:[source,wrong]};
const dockCurrent=()=>active?lab:null,dockPanelContext=(p,l)=>p.context||l;
async function api(path,body){
 calls.push({path,body});
 assert.equal(path,'/api/workspace/labs/sheet/snapshot');
 assert.deepEqual(body,fixture.body);
 return await response();
}
response=()=>fixture.reply;
const button=(h,text)=>h.all().find(x=>x.tag==='button'&&x.textContent===text);
const select=(h,label)=>h.all().find(x=>x.attrs['aria-label']===label);
const field=(h,label)=>h.all().find(x=>x.tag==='label'&&x.textContent===label).children[0];
function open(){
 const host=node('div');host.parent=root;
 dockPinnedSheetReturnWorkbench(host,lab);
 const pick=select(host,'Pinned source return sheet');
 const first=field(host,'First return sheet row'),last=field(host,'Last return sheet row');
 const col=field(host,'Return formula column');
 const capture=button(host,'Capture exact pinned Sheet return chart');
 assert(pick&&capture);pick.value=source.id;first.value='3';last.value='4';col.value='E';pick.onchange();
 return {host,pick,first,last,col,capture};
}
'''
CHECKS=r'''
(async()=>{
 const spec=dockSheetReturnSpec(source,lab,lab,'E',3,4);
 assert.deepEqual(spec.body,fixture.body);
 const inputSHA=await dockSheetReturnDigest(spec.body);assert.equal(inputSHA,fixture.input_sha);
 const projection=dockSheetReturnProject(spec,fixture.reply,source.id,inputSHA);
 assert.equal(projection.report_id,fixture.left_id);
 assert.equal(projection.unit,'percent');assert.equal(projection.rows[0].value,fixture.reply.cells.E3.value);
 assert.deepEqual(projection.rows.map(x=>x.cell),['E3','E4']);
 const digest=await dockSheetReturnDigest(projection),grouped=await dockTypedPivotProject(projection,digest,1,2,'month','mean',()=>true);
 assert.equal(grouped.groups[0].values.mean,'10.00000000');assert.equal(grouped.groups[0].members.length,2);
 assert.equal(grouped.groups[0].members[0].refs.length,2);assert.equal(grouped.source_series_sha256,digest);
 assert.deepEqual(grouped.groups[0].members.map(x=>x.cell),['E3','E4']);
 assert.equal(dockTypedPivotAggregate(['-0.000000015'],'percent').mean,'-0.00000002');
 assert.equal(dockTypedPivotAggregate(['0.000000005'],'percent').mean,'0.00000000');
 const wrongUnit=structuredClone(projection);wrongUnit.rows[0].unit='INR';
 await assert.rejects(()=>dockTypedPivotProject(wrongUnit,digest,1,2,'month','mean',()=>true));
 await assert.rejects(()=>dockTypedPivotProject(projection,'0'.repeat(64),1,2,'month','mean',()=>true));
 assert.throws(()=>dockSheetReturnSpec(source,lab,lab,'A',3,4)); // literal
 assert.throws(()=>dockSheetReturnSpec(wrong,wrong.context,lab,'E',3,4)); // foreign scope
 const ambiguous=structuredClone(source);ambiguous.cells.A4='NSE:XYZ';
 assert.throws(()=>dockSheetReturnSpec(ambiguous,lab,lab,'E',3,4)); // mixed instruments
 const crossed=structuredClone(source);crossed.cells.F1='=GB.CELL("a","A1")';
 assert.throws(()=>dockSheetReturnSpec(crossed,lab,lab,'E',3,4));
 const forged=structuredClone(fixture.reply);forged.lineage.E3[0].report_id=fixture.right_id;
 assert.throws(()=>dockSheetReturnProject(spec,forged,source.id,inputSHA));
 const unknown=structuredClone(fixture.reply);unknown.cells.E3={value:null,error:'UNAVAILABLE'};
 assert.throws(()=>dockSheetReturnProject(spec,unknown,source.id,inputSHA));
 let w=open();await w.capture.onclick();
 assert.equal(calls.length,1);assert.deepEqual(source,fixture.sheet);
 const svg=w.host.all().find(x=>x.tag==='svg');assert(svg);
 assert.equal(svg.attrs['aria-label'],'Pinned Sheet endpoint return (%) — exact selected cells');
 assert(svg.all().some(x=>x.tag==='polyline'||x.tag==='circle'));
 assert(w.host.all().some(x=>x.tag==='table'&&x.textContent.includes(fixture.reply.cells.E3.value)&&x.textContent.includes(fixture.left_id)));
 assert(w.host.all().some(x=>x.textContent.includes(fixture.input_sha)));
 const pivot=w.host.all().find(x=>x.tag==='button'&&x.textContent==='Group selected captured typed rows');assert(pivot);await pivot.onclick();
 assert(w.host.all().some(x=>x.attrs['aria-label']==='Captured typed pivot — Arithmetic mean endpoint return (%)'));
 assert(w.host.all().some(x=>x.tag==='table'&&x.textContent.includes('10.00000000')&&x.textContent.includes('E4')));assert.equal(calls.length,1);
 // Changing explicit range clears the immutable copy immediately.
 w.last.value='3';w.last.oninput();assert(!w.host.all().some(x=>x.tag==='svg'));
 // Wrong owner context cannot even call snapshot.
 w=open();w.pick.value=wrong.id;w.pick.onchange();await w.capture.onclick();
 assert.equal(calls.length,1);assert(!w.host.all().some(x=>x.tag==='svg'));
 // Wrong pin / unavailable response cannot show a purported result.
 w=open();response=()=>forged;await w.capture.onclick();assert.equal(calls.length,2);assert(!w.host.all().some(x=>x.tag==='svg'));
 response=()=>unknown;await w.capture.onclick();assert.equal(calls.length,3);assert(!w.host.all().some(x=>x.tag==='svg'));
 // Edit the source while snapshot is in flight: old result cannot render.
 let finish,started;const waiting=new Promise(resolve=>{started=resolve});
 response=()=>new Promise(resolve=>{finish=()=>resolve(fixture.reply);started()});
 const pending=w.capture.onclick();await waiting;source.cells.A3='NSE:XYZ';dockMutation++;finish();await pending;
 assert(!w.host.all().some(x=>x.tag==='svg'));assert.equal(calls.length,4);
 console.log('PINNED SHEET RETURN WORKBENCH PASS: actual typed Decimal series, real SVG chart and table, owner/source/units/stale fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class PinnedSheetReturnWorkbenchTests(TestCase):
    def fixture(self):
        def receipt(symbol,prices):
            rows=[]
            for i,value in enumerate(prices):
                day=(date(2025,1,1)+timedelta(days=i)).isoformat()
                rows.append(dict(day=day,close=str(value),open=str(value),high=str(value),low=str(value),volume="100",
                                 fetched_at="2025-02-01T00:00:00Z"))
            report=dict(exchange="NSE",symbol=symbol,timeframe="daily",source="stored_yahoo_daily",bars=rows,
                        as_of=rows[-1]["day"],live=False,execution_eligible=False)
            return dict(report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report,private=True)
        left,right=receipt("ABC",[100,110,121]),receipt("XYZ",[200,220,260])
        members=[dict(exchange="NSE",symbol=s,weight="1") for s in ("ABC","XYZ")]
        cells={}
        for i in (3,4):
            cells.update({f"A{i}":"NSE:ABC",f"B{i}":"NSE:XYZ",f"C{i}":f"2025-01-0{i-2}",f"D{i}":f"2025-01-0{i-1}",
                          f"E{i}":f"=(GB.CLOSEAT(A{i},D{i})/GB.CLOSEAT(A{i},C{i})-1)*100",
                          f"F{i}":f"=(GB.CLOSEAT(B{i},D{i})/GB.CLOSEAT(B{i},C{i})-1)*100"})
        body=dict(kind="portfolio",members=members,cells=cells,report_ids=[left["report_id"],right["report_id"]])
        sheet=dict(id=str(uuid4()),sheet_name="Matched return inputs",tool="sheet",cells=cells,sheet_pins=body["report_ids"])
        reply=dict(evaluate_sheet(cells,pinned_results(members,[left,right])),snapshot_mode=True)
        for i in (3,4):
            self.assertIsNone(reply["cells"][f"E{i}"]["error"])
            self.assertEqual(Decimal(reply["cells"][f"E{i}"]["value"]),Decimal(10))
            self.assertEqual({r["report_id"] for r in reply["lineage"][f"E{i}"]},{left["report_id"]})
            self.assertEqual({r["day"] for r in reply["lineage"][f"E{i}"]},{cells[f"C{i}"],cells[f"D{i}"]})
        return dict(body=body,sheet=sheet,reply=reply,left_id=left["report_id"],right_id=right["report_id"],
                    wrong_id=str(uuid4()),input_sha=canonical(body)[1])

    def test_normal_workbench_mounts_typed_series_capture(self):
        self.assertIn("dockPinnedSheetReturnWorkbench(host,l);",transform_js)
        self.assertIn("function dockPinnedSheetReturnWorkbench(",transform_js)

    @skipUnless(which("node"),"Node needed for actual chart witness")
    def test_actual_sheet_endpoint_formula_to_workbench_svg(self):
        fixture=self.fixture()
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        # Actual production chart renderer and numeric/axis guards; only its DOM fixture is local.
        numeric_chart=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        script="const fixture="+json.dumps(fixture,ensure_ascii=False)+";"+HARNESS+canonical_source+numeric_chart+JS+CHECKS
        r=run(["node","-"],input=script,text=True,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("PINNED SHEET RETURN WORKBENCH PASS",r.stdout)

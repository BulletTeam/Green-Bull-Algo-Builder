"""Actual pinned Sheet close/count evaluator → typed Workbench chart."""
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
from uuid import uuid4
import json

from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_sheet_measure_workbench import JS
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_dataset_transform import JS as transform_js
from gb_backend.web.desk.lab_market_workbench import JS as chart_js
from gb_backend.web.desk.lab_tools import JS as tools_js


HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
let epoch=1,dockMutation=1,calls=[],response,sourceResponse,active=true;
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
 if(path==='/api/workspace/labs/sheet/snapshot'){
  assert.deepEqual(body,fixture.body);return await response();
 }
 assert.equal(path,'/api/workspace/research/read');
 assert(Object.hasOwn(fixture.records,body.report_id));return await sourceResponse(body.report_id);
}
response=()=>fixture.reply;sourceResponse=id=>fixture.records[id];
const button=(h,text)=>h.all().find(x=>x.tag==='button'&&x.textContent===text);
const select=(h,label)=>h.all().find(x=>x.attrs['aria-label']===label);
const field=(h,label)=>h.all().find(x=>x.tag==='label'&&x.textContent===label).children[0];
function open(modeName='volume',range=[1,4]){
 const host=node('div');host.parent=root;dockPinnedSheetMeasureWorkbench(host,lab);
 const pick=select(host,'Pinned source close or volume sheet'),mode=field(host,'Pinned measure type'),
  col=field(host,'Pinned measure formula column'),first=field(host,'First measure sheet row'),
  last=field(host,'Last measure sheet row'),capture=button(host,'Capture exact pinned Sheet measure chart');
 assert(pick&&capture);pick.value=source.id;mode.value=modeName;col.value=modeName==='volume'?'D':'C';first.value=String(range[0]);last.value=String(range[1]);pick.onchange();
 return {host,pick,mode,col,first,last,capture};
}
'''
CHECKS=r'''
(async()=>{
 // Numeric lexemes are preserved without touching digits embedded in an
 // escaped string. No use of Number on the original unsafe integer.
 const lossless=dockSheetMeasureLossless('{"memo":"escaped \\"volume\\":123","volume":9007199254740993,"price":1e-7,"nil":null}');
 assert.equal(lossless.volume,'9007199254740993');assert.equal(lossless.price,'1e-7');
 assert.equal(lossless.memo,'escaped "volume":123');assert.equal(lossless.nil,null);
 assert.equal(dockMeasureExactDecimal('1e-7',true),'0.0000001');
 assert.equal(dockMeasureExactDecimal('001.2300'),'1.23');
 const spec=dockSheetMeasureSpec(source,lab,lab,'volume','D',1,4);
 assert.deepEqual(spec.body,fixture.body);assert.equal(await dockSheetReturnDigest(spec.body),fixture.input_sha);
 assert.throws(()=>dockSheetMeasureSpec(source,lab,lab,'close','D',1,4)); // mixed units
 assert.throws(()=>dockSheetMeasureSpec(wrong,wrong.context,lab,'volume','D',1,4)); // foreign selection
 const duplicate=structuredClone(source);duplicate.cells.B3=duplicate.cells.B2;
 assert.throws(()=>dockSheetMeasureSpec(duplicate,lab,lab,'volume','D',1,4));
 const witness=dockSheetMeasureCheckReply(spec,fixture.reply);
 const exactSource=await dockSheetMeasureReadSource(spec,witness,()=>true);
 assert.equal(exactSource.rows.get('2025-01-01').value,'9007199254740993');
 assert.equal(exactSource.rows.get('2025-01-02').value,null);assert(!exactSource.rows.has('2025-01-03'));
 const projection=dockSheetMeasureProject(spec,fixture.reply,exactSource,source.id,fixture.input_sha);
 assert.deepEqual(projection.rows.map(x=>x.value),['9007199254740993',null,null,'0']);
 assert.deepEqual(projection.rows.map(x=>x.state),['observed','reported_volume_null','observation_absent_in_pinned_report','observed']);
 assert.equal(projection.rows[1].source.witness,'pinned_row_without_measure');assert.equal(projection.rows[2].source.fetched_at,null);
 const digest=await dockSheetReturnDigest(projection);
 const all=await dockTypedPivotProject(projection,digest,1,4,'all','sum',()=>true),segment=await dockTypedPivotProject(projection,digest,2,4,'all','sum',()=>true);
 assert.equal(all.groups[0].values.sum,'9007199254740993');assert.equal(segment.groups[0].values.sum,'0');
 assert.deepEqual([segment.groups[0].known_count,segment.groups[0].absent_observations,segment.groups[0].unreported_measures],[1,1,1]);
 assert.deepEqual(segment.groups[0].members.map(x=>x.cell),['D2','D3','D4']);
 const unknownGroup=await dockTypedPivotProject(projection,digest,2,3,'month','sum',()=>true);assert.equal(unknownGroup.groups[0].values.sum,null);
 assert.equal(await dockTypedPivotProject(projection,digest,1,4,'all','sum',()=>false),null);
 await assert.rejects(()=>dockTypedPivotProject(projection,digest,1,4,'all','mean',()=>true));
 const rounded=structuredClone(fixture.reply);rounded.cells.D1.value='9007199254740992';
 assert.throws(()=>dockSheetMeasureProject(spec,rounded,exactSource,source.id,fixture.input_sha)); // reject rounded unsafe value
 const forged=structuredClone(fixture.reply);forged.lineage.D1[0].unit='INR';
 assert.throws(()=>dockSheetMeasureCheckReply(spec,forged));
 const extraPin=structuredClone(fixture.reply);extraPin.report_ids.reverse();assert.throws(()=>dockSheetMeasureCheckReply(spec,extraPin));

 calls=[];let w=open();await w.capture.onclick();
 assert.deepEqual(calls.map(x=>x.path),['/api/workspace/labs/sheet/snapshot','/api/workspace/research/read']);
 assert.equal(calls[1].body.report_id,fixture.left_id);assert.deepEqual(source,fixture.sheet);
 const svg=w.host.all().find(x=>x.tag==='svg');assert(svg);assert.equal(svg.attrs['aria-label'],'Pinned Sheet Reported volume (count) — exact selected dates');
 assert(svg.all().some(x=>x.tag==='circle'));
 const table=w.host.all().find(x=>x.tag==='table');
 assert(table.textContent.includes('9007199254740993')&&table.textContent.includes('reported_volume_null')&&table.textContent.includes('observation_absent_in_pinned_report'));
 assert(!w.host.all().some(x=>x.textContent.includes('escaped memo raw content')));
 const pivot=w.host.all().find(x=>x.tag==='button'&&x.textContent==='Group selected captured typed rows');assert(pivot);await pivot.onclick();
 assert(w.host.all().some(x=>x.attrs['aria-label']==='Captured typed pivot — Known reported volume sum (count)'));assert.equal(calls.length,2);
 assert(w.host.all().some(x=>x.tag==='table'&&x.textContent.includes('9007199254740993')&&x.textContent.includes('D4')));
 w.mode.value='close';w.mode.onchange();assert(!w.host.all().some(x=>x.tag==='svg'));

 w=open('close');await w.capture.onclick();
 const closeSvg=w.host.all().find(x=>x.tag==='svg');assert(closeSvg);
 assert.equal(closeSvg.attrs['aria-label'],'Pinned Sheet Stored close (INR) — exact selected dates');
 assert(w.host.all().some(x=>x.tag==='table'&&x.textContent.includes('observation_absent_in_pinned_report')));
 const closePivot=w.host.all().find(x=>x.tag==='button'&&x.textContent==='Group selected captured typed rows');await closePivot.onclick();
 assert(w.host.all().some(x=>x.attrs['aria-label']==='Captured typed pivot — Arithmetic mean close (INR)'));

 // All selected values unknown: both explicitly pinned owner reports can be
 // read to establish the unique exact daily source. No chart is fabricated.
 calls=[];w=open('volume',[2,3]);await w.capture.onclick();
 assert.deepEqual(calls.map(x=>x.path),['/api/workspace/labs/sheet/snapshot','/api/workspace/research/read','/api/workspace/research/read']);
 assert(!w.host.all().some(x=>x.tag==='svg'));
 assert(w.host.all().some(x=>x.textContent.includes('No selected measure values are available')));
 assert(w.host.all().some(x=>x.tag==='table'&&x.textContent.includes('reported_volume_null')));
 await w.host.all().find(x=>x.tag==='button'&&x.textContent==='Group selected captured typed rows').onclick();
 assert(!w.host.all().some(x=>x.tag==='svg'));assert(w.host.all().some(x=>x.textContent.includes('No known selected values; aggregate and chart unavailable.')));

 // Foreign selected panel context never reaches snapshot.
 calls=[];w=open();w.pick.value=wrong.id;w.pick.onchange();await w.capture.onclick();assert.equal(calls.length,0);
 // Source digest tamper or rounded calculated value cannot show a chart.
 w=open();sourceResponse=id=>({...fixture.records[id],canonical_json:fixture.records[id].canonical_json+' '});
 await w.capture.onclick();assert(!w.host.all().some(x=>x.tag==='svg'));
 sourceResponse=id=>fixture.records[id];response=()=>rounded;
 await w.capture.onclick();assert(!w.host.all().some(x=>x.tag==='svg'));
 response=()=>fixture.reply;
 // Edit while the exact private source witness is in flight; old result never renders.
 let finish,started;const waiting=new Promise(resolve=>{started=resolve});
 sourceResponse=id=>new Promise(resolve=>{finish=()=>resolve(fixture.records[id]);started()});
 const pending=w.capture.onclick();await waiting;source.cells.A1='NSE:XYZ';dockMutation++;finish();await pending;
 assert(!w.host.all().some(x=>x.tag==='svg'));
 console.log('PINNED SHEET MEASURE WORKBENCH PASS: exact unsafe count and INR, explicit null/absent, real SVG, private source digest and stale fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class PinnedSheetMeasureWorkbenchTests(TestCase):
    def fixture(self):
        def receipt(symbol,observations):
            rows=[dict(day=day,close=close,open=close,high=close,low=close,volume=volume,
                       fetched_at="2025-02-01T00:00:00Z") for day,close,volume in observations]
            report=dict(exchange="NSE",symbol=symbol,timeframe="daily",source="stored_yahoo_daily",bars=rows,
                as_of=rows[-1]["day"],live=False,execution_eligible=False,note="escaped memo raw content")
            raw,digest=canonical(report)
            return dict(report_id=str(uuid4()),evidence_sha256=digest,canonical_json=raw,report=report,private=True)
        left=receipt("ABC",[("2025-01-01","100.25",9007199254740993),("2025-01-02","110.125",None),
                      ("2025-01-04","0.0000001",0)])
        right=receipt("XYZ",[("2025-01-01","200",100),("2025-01-04","205",200)])
        members=[dict(exchange="NSE",symbol=s,weight="1") for s in ("ABC","XYZ")]
        cells={}
        for i in range(1,5):
            cells.update({f"A{i}":"NSE:ABC",f"B{i}":f"2025-01-0{i}",f"C{i}":f"=GB.CLOSEAT(A{i},B{i})",
                          f"D{i}":f"=GB.VOLUMEAT(A{i},B{i})"})
        body=dict(kind="portfolio",members=members,cells=cells,report_ids=[left["report_id"],right["report_id"]])
        sheet=dict(id=str(uuid4()),sheet_name="Pinned exact measurements",tool="sheet",cells=cells,sheet_pins=body["report_ids"])
        reply=dict(evaluate_sheet(cells,pinned_results(members,[left,right])),snapshot_mode=True,report_ids=body["report_ids"])
        self.assertEqual(reply["cells"]["D1"],dict(value="9007199254740993",error=None))
        self.assertEqual(reply["cells"]["D4"],dict(value="0",error=None))
        for name in ("C3","D2","D3"):self.assertEqual(reply["cells"][name],dict(value=None,error="UNAVAILABLE"))
        self.assertEqual(Decimal(reply["cells"]["C4"]["value"]),Decimal("0.0000001"))
        return dict(body=body,sheet=sheet,reply=reply,left_id=left["report_id"],wrong_id=str(uuid4()),
                    input_sha=canonical(body)[1],records={x["report_id"]:x for x in (left,right)})

    def test_normal_workbench_mounts_typed_measure_capture(self):
        self.assertIn("dockPinnedSheetMeasureWorkbench(host,l);",transform_js)
        self.assertIn("function dockPinnedSheetMeasureWorkbench(",transform_js)

    @skipUnless(which("node"),"Node needed for actual chart witness")
    def test_actual_pinned_exact_measures_svg_and_abstention(self):
        fixture=self.fixture()
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        numeric_chart=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        script="const fixture="+json.dumps(fixture,ensure_ascii=False)+";"+HARNESS+canonical_source+numeric_chart+return_js+JS+CHECKS
        r=run(["node","-"],input=script,text=True,capture_output=True,timeout=35)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("PINNED SHEET MEASURE WORKBENCH PASS",r.stdout)

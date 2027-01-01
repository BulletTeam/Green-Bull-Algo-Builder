"""Shared calculated columns across five actual captured typed source kinds."""
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
import json
import test_pinned_sheet_measure_workbench as measures
import test_pinned_sheet_return_workbench as returns
import test_linked_sheet_series_workbench as linked
import test_model_iv_series as iv
import test_linked_model_iv as linked_iv
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.sheet_model_iv import pinned_value
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_sheet_measure_workbench import JS as measure_js
from gb_backend.web.desk.lab_linked_sheet_series_workbench import JS as linked_js
from gb_backend.web.desk.lab_sheet_graph import JS as graph_js
from gb_backend.web.desk.lab_model_iv_workbench import JS as iv_js
from gb_backend.web.desk.lab_linked_iv_workbench import JS as linked_iv_js
from gb_backend.web.desk.lab_typed_series_pivot import JS as pivot_js
from gb_backend.web.desk.lab_tools import JS as tools_js
from gb_backend.web.desk.lab_market_workbench import JS as chart_js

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



const calls=[];let records={},active=true;
const api=async(path,body)=>{calls.push([path,body]);assert.equal(path,'/api/workspace/research/read');assert(Object.hasOwn(records,body.report_id));return records[body.report_id];};
const dockPanelContext=(p,l)=>p.context?{kind:l.kind,...p.context}:{kind:l.kind,members:l.members,strategy:l.strategy??null,...(l.kind==='options'?{draft:{underlying:'NIFTY'}}:{})};
function measure(f,mode){
 records=f.records;
 const lab={kind:'portfolio',members:f.body.members},spec=dockSheetMeasureSpec(f.sheet,lab,lab,mode,mode==='volume'?'D':'C',1,Object.keys(f.sheet.cells).some(x=>x==='D5')?5:4);
 return (async()=>{const witness=dockSheetMeasureCheckReply(spec,f.reply),source=await dockSheetMeasureReadSource(spec,witness,()=>true);
 return dockSheetMeasureProject(spec,f.reply,source,f.sheet.id,await dockSheetReturnDigest(spec.body));})();
}
function mount(p,digest){
 const host=node('div');host.parent=root;dockTypedCalcView(host,p,digest,()=>active);
 const field=name=>host.all().find(x=>x.tag==='label'&&x.textContent===name).children[0],button=name=>host.all().find(x=>x.tag==='button'&&x.textContent===name);
 return {host,first:field('First calculated source row'),last:field('Last calculated source row'),op:field('Typed calculated operation'),filter:field('Calculated result filter'),button:button('Calculate selected typed column')};
}
'''
CHECKS=r'''
(async()=>{
 const close=await measure(fixture.measure,'close'),volume=await measure(fixture.measure,'volume');
 const ret=fixture.returns,retLab={kind:'portfolio',members:ret.body.members},retSpec=dockSheetReturnSpec(ret.sheet,retLab,retLab,'E',3,4),
  returns=dockSheetReturnProject(retSpec,ret.reply,ret.sheet.id,await dockSheetReturnDigest(retSpec.body));
 const d=fixture.linked,dl=d.draft;await dockGraphMatch(d.packet,dockGraphInput(dl),d.target);records={[d.source.report_id]:d.source};
 const ls=dockLinkedSeriesSpec(d.packet,d.target,dl,'close','B',1,4),ss=await dockLinkedSeriesRead(ls,()=>true),
  linked=dockLinkedSeriesProject(ls,ss,d.packet,await dockGraphDigest(dockGraphInput(dl)));
 const m=fixture.iv,ivSheet={id:'11111111-1111-4111-8111-111111111111',tool:'sheet',cells:m.cells,sheet_pins:m.ids},ctx={kind:'options',members:[],draft:{underlying:'NIFTY'}},
  ivSpec=dockIvSeriesSpec(ivSheet,ctx,ctx,'A',1,4),iv=await dockIvSeriesProject(ivSpec,m.checked,async id=>m.records[id],()=>true);
 const g=fixture.linkedIv;await dockGraphMatch(g.packet,dockGraphInput(g.lab),g.target);
 const gs=dockLinkedIvSpec(g.packet,g.target,g.lab,'C',1,4),linkedIv=await dockLinkedIvProject(gs,g.packet,await dockGraphDigest(dockGraphInput(g.lab)),async id=>g.records[id],()=>true);
 const digest=async p=>p.evidence_sha256??await dockSheetReturnDigest(p),cd=await digest(close),vd=await digest(volume),rd=await digest(returns),ld=await digest(linked);
 let noNewReads=calls.length;
 const calc=(p,d,op='difference',filter='all',first=1,last=p.rows.length)=>dockTypedCalcProject(p,d,first,last,op,filter,()=>true);
 const c=await calc(close,cd);assert.equal(c.unit,'INR_delta');assert.equal(c.rows[0].reason,'first_selected_row_has_no_prior');
 assert.equal(c.rows[1].value,'9.875');assert.equal(c.rows[2].value,null);assert.equal(c.rows[3].reason,'unavailable_selected_operand');
 assert.equal(c.rows[1].prior.captured_row_sha256,await dockSheetReturnDigest(close.rows[0]));
 assert.equal(c.rows[1].current.captured_row_sha256,await dockSheetReturnDigest(close.rows[1]));
 assert.equal(c.rows[1].current.refs[0].evidence_sha256,close.report_sha256);
 const v=await calc(volume,vd);assert.equal(v.rows[1].value,'-1');assert.equal(v.rows[3].value,null);assert.equal(v.rows[4].value,'100');assert.equal(v.unit,'reported_volume_delta');
 const ratio=await calc(volume,vd,'ratio');assert.equal(ratio.rows[1].value,'1.00000000');assert.equal(ratio.rows[4].reason,'prior_not_positive');assert.equal(ratio.rows[4].value,null);
 assert.equal(ratio.unit,'dimensionless_ratio');
 const filtered=await calc(volume,vd,'difference','negative');assert.deepEqual(filtered.visible_indices,[2]);assert.equal(filtered.rows.length,5);
 const selected=await calc(volume,vd,'difference','all',2,2);assert.equal(selected.rows[0].reason,'first_selected_row_has_no_prior');
 const r=await calc(returns,rd);assert.equal(r.unit,'percentage_points');assert.equal(r.rows[1].value,'0');
 await assert.rejects(()=>calc(returns,rd,'ratio'));
 const graph=await calc(linked,ld);assert.equal(graph.rows[1].current.path.length,3);assert.equal(graph.source_graph_sha256,d.packet.evidence_sha256);
 assert.equal(graph.rows[1].value,'10');assert.equal(graph.rows[3].value,null);
 const lrs=dockLinkedSeriesSpec(d.packet,d.target,dl,'return','C',1,2),lrSource=await dockLinkedSeriesRead(lrs,()=>true),lr=dockLinkedSeriesProject(lrs,lrSource,d.packet,await dockGraphDigest(dockGraphInput(dl))),lrCalc=await calc(lr,await digest(lr));
 assert.equal(lrCalc.rows[1].gap,2);assert.equal(lrCalc.rows[1].value,'0');assert.equal(lrCalc.rows[1].gap_unit,'calendar_days');noNewReads=calls.length;
 for(const p of [iv,linkedIv]){
  const x=await calc(p,await digest(p));assert.equal(x.unit,'model_IV_percentage_points');assert.equal(x.rows[1].reason,null);
  assert.equal(x.rows[2].reason,'unavailable_selected_operand');assert.equal(x.rows[3].value,null);
  assert.equal(x.rows[1].current.refs[0].source_report_sha256,p.scope.source_report_sha256);
  await assert.rejects(()=>calc(p,p.evidence_sha256,'ratio'));
  const gap={...structuredClone(p),rows:[p.rows[0],p.rows[3]]};
  // A selected source range cannot be reindexed/forged to bridge removed cells.
  delete gap.evidence_sha256;gap.evidence_sha256=await dockSheetReturnDigest(gap);
  await assert.rejects(()=>calc(gap,gap.evidence_sha256));
 }
 const gapSheet={...ivSheet,cells:fixture.ivGap.cells,sheet_pins:fixture.ivGap.ids},gapSpec=dockIvSeriesSpec(gapSheet,ctx,ctx,'A',1,2),gapIv=await dockIvSeriesProject(gapSpec,fixture.ivGap.checked,async id=>m.records[id],()=>true),gapCalc=await calc(gapIv,gapIv.evidence_sha256);
 assert.equal(gapCalc.rows[1].reason,'retained_minute_gap');assert.equal(gapCalc.rows[1].value,null);assert(gapCalc.rows[1].gap>1);
 assert.equal(dockCalcRatio('1','512'),'0.00195312');assert.equal(dockCalcRatio('3','512'),'0.00585938');assert.equal(dockCalcRatio('1','0'),null);
 assert(!JSON.stringify(c).includes('escaped memo raw content'));
 assert(!JSON.stringify(graph).includes('raw archive memo hidden'));
 await assert.rejects(()=>calc(close,'0'.repeat(64)));
 assert.equal(calls.length,noNewReads);
 const ui=mount(volume,vd);ui.filter.value='negative';ui.filter.onchange();await ui.button.onclick();
 assert(ui.host.all().some(x=>x.tag==='svg'));assert(ui.host.all().some(x=>x.tag==='table'&&x.textContent.includes('"-1"')));
 const before=ui.host.all().filter(x=>x.tag==='table').length;assert(before>=2);active=false;await ui.button.onclick();
 assert(!ui.host.all().some(x=>x.tag==='svg'));assert(ui.button.disabled);assert.equal(calls.length,noNewReads);
 console.log('TYPED CALCULATED COLUMNS PASS: actual captures, exact arithmetic, selected prior, typed lineage, filters, unavailable and stale fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''

class TypedCalculatedColumnsTests(TestCase):
    def fixture(self):
        m=measures.PinnedSheetMeasureWorkbenchTests().fixture()
        left=m["records"][m["left_id"]]
        report=left["report"];report["bars"][1]["volume"]=9007199254740992
        report["bars"].append(dict(day="2025-01-05",close="1",open="1",high="1",low="1",volume=100,fetched_at="2025-02-01T00:00:00Z"))
        report["as_of"]="2025-01-05"
        left["canonical_json"],left["evidence_sha256"]=canonical(report)
        m["sheet"]["cells"].update(A5="NSE:ABC",B5="2025-01-05",C5="=GB.CLOSEAT(A5,B5)",D5="=GB.VOLUMEAT(A5,B5)")
        m["body"]["cells"]=m["sheet"]["cells"]
        m["reply"]=dict(evaluate_sheet(m["body"]["cells"],pinned_results(m["body"]["members"],list(m["records"].values()))),
            snapshot_mode=True,report_ids=m["body"]["report_ids"])
        ivf=iv.ModelIvSeriesTests().fixture()
        ids=[ivf['ids'][0],ivf['ids'][3]]
        cells={f'A{i+1}':'=GB.IV("'+rid+'")' for i,rid in enumerate(ids)}
        ivGap=dict(ids=ids,cells=cells,checked=dict(evaluate_sheet(cells,[pinned_value(ivf['records'][rid]) for rid in ids]),snapshot_mode=True,report_ids=ids))
        return dict(measure=m,returns=returns.PinnedSheetReturnWorkbenchTests().fixture(),linked=linked.LinkedSheetSeriesWorkbenchTests().fixture(),
            iv=ivf,ivGap=ivGap,linkedIv=linked_iv.LinkedModelIvTests().fixture())

    def test_existing_captures_mount_shared_calculated_columns(self):
        self.assertIn("dockTypedCalcView(host,p,digest,capturedCurrent);",pivot_js)
        self.assertIn("dockTypedCalcView(out,result,result.evidence_sha256,current);",iv_js)
        self.assertIn("dockTypedCalcView(out,result,result.evidence_sha256,current);",linked_iv_js)

    @skipUnless(which("node"),"Node required for actual shared typed calculated columns")
    def test_five_actual_captured_sources_and_calculated_column(self):
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        renderer=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        script="const fixture="+json.dumps(self.fixture(),ensure_ascii=False)+";"+HARNESS+canonical_source+renderer+graph_js+return_js+measure_js+linked_js+iv_js+linked_iv_js+CHECKS
        proc=run(["node","-"],input=script,text=True,capture_output=True,timeout=50)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        self.assertIn("TYPED CALCULATED COLUMNS PASS",proc.stdout)

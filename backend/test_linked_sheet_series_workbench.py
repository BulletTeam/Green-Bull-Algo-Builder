"""Real bounded Sheet graph links and pinned source → actual Workbench SVG."""
from copy import deepcopy
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
from uuid import uuid4
import json

from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_sheet_graph import graph_scope,evaluate_graph
from gb_backend.web.desk.lab_linked_sheet_series_workbench import JS
from gb_backend.web.desk.lab_sheet_graph import JS as graph_js
from gb_backend.web.desk.lab_linked_highlights import JS as highlight_js
from gb_backend.web.desk.lab_dock import JS as dock_js
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_sheet_measure_workbench import JS as measure_js
from gb_backend.web.desk.lab_dataset_transform import JS as transform_js
from gb_backend.web.desk.lab_market_workbench import JS as chart_js
from gb_backend.web.desk.lab_tools import JS as tools_js


HARNESS=r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
if(!globalThis.crypto)globalThis.crypto=crypto;
let epoch=1,dockMutation=1,calls=[],graphResponse,sourceResponse,active=true;
const root={isConnected:true};
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.parent=null;this.value='';this.attrs={};this.disabled=false;this.min='';this.max='';this.style={};this.dataset={};this.hidden=false;const classes=new Set();this.classList={add(...names){names.forEach(n=>classes.add(n));},remove(...names){names.forEach(n=>classes.delete(n));},contains(n){return classes.has(n);}};}
 append(...values){for(const el of values){this.children.push(el);el.parent=this;if(this.tag==='select'&&this.children.length===1)this.value=el.value;}}
 replaceChildren(...values){for(const el of this.children)el.parent=null;this.children=[];this.value='';this.append(...values);}
 setAttribute(k,v){this.attrs[k]=String(v);}
 removeAttribute(k){delete this.attrs[k];if(k==='data-linked-evidence')delete this.dataset.linkedEvidence;}
 matches(tag){return this.tag===tag;}
 getClientRects(){return this.isConnected&&!this.hidden?[{}]:[];}
 closest(tag){return this.tag===tag?this:this.parent?.closest?.(tag);}
 querySelector(s){return this.all().find(el=>el.tag==='input'&&s==='input[aria-label="'+el.attrs['aria-label']+'"]');}
 querySelectorAll(s){return s==='tbody tr'?this.all().filter(el=>el.tag==='tr'):[];}
 get isConnected(){return !!this.parent?.isConnected;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
 checkValidity(){const n=Number(this.value);return this.value!==''&&Number.isInteger(n)&&n>=Number(this.min)&&n<=Number(this.max);}
}
class Option extends El{constructor(text,value){super('option',text);this.value=value;}}
const node=(tag,text)=>new El(tag,text);
const sheetPanels=[],hosts=[];
const document={createElementNS:(ns,tag)=>new El(tag,''),querySelectorAll(s){
 if(s==='#dockCanvas [data-panel]')return sheetPanels;
 return [...sheetPanels,...hosts].flatMap(h=>h.all()).filter(el=>['dock-linked-source-row','dock-linked-target-cell','dock-linked-source-button'].some(k=>el.classList.contains(k)));
}};
globalThis.document=document;
const dockButton=(text,fn)=>{const b=node('button',text);b.onclick=fn;return b;};
const dockField=(text,type,value,attrs={})=>{const label=node('label',text),input=node('input','');input.value=value;Object.assign(input,attrs);label.append(input);return [label,input];};
const dockChoice=(text,choices,value)=>{const label=node('label',text),select=node('select','');for(const [key,name] of choices)select.append(new Option(name,key));select.value=value;label.append(select);return [label,select];};
const labTable=(host,headers,rows)=>{const table=node('table',JSON.stringify([headers,rows]));for(const values of rows)table.append(node('tr',JSON.stringify(values)));host.append(table);};
const lab=structuredClone(fixture.draft),dockCurrent=()=>active?lab:null;
for(const p of lab.panels){
 const el=node('section');el.dataset.panel=p.id;el.parent=root;sheetPanels.push(el);
 for(const [k,v] of Object.entries(p.cells)){const td=node('td'),input=node('input');input.value=v;input.setAttribute('aria-label','Cell '+k);td.append(input);el.append(td);}
}
const marked=()=>document.querySelectorAll('marked');
const sheetInput=(id,k)=>sheetPanels.find(p=>p.dataset.panel===id).querySelector('input[aria-label="Cell '+k+'"]');
async function api(path,body){
 calls.push({path,body});
 if(path==='/api/workspace/labs/sheet/graph'){assert.deepEqual(body,{lab:fixture.draft});return await graphResponse();}
 assert.equal(path,'/api/workspace/research/read');assert.equal(body.report_id,fixture.source.report_id);return await sourceResponse();
}
graphResponse=()=>fixture.packet;sourceResponse=()=>fixture.source;
const button=(h,text)=>h.all().find(x=>x.tag==='button'&&x.textContent===text);
const select=(h,label)=>h.all().find(x=>x.attrs['aria-label']===label);
const field=(h,label)=>h.all().find(x=>x.tag==='label'&&x.textContent===label).children[0];
function open(modeName='volume',range=[1,4]){
 const host=node('div');host.parent=root;hosts.push(host);dockLinkedSheetSeriesWorkbench(host,lab);
 const pick=select(host,'Linked source target sheet'),mode=field(host,'Linked series type'),col=field(host,'Linked series target column'),
  first=field(host,'First linked series row'),last=field(host,'Last linked series row'),capture=button(host,'Capture exact linked Sheet series chart');
 assert(pick&&capture);pick.value=fixture.target;mode.value=modeName;col.value=modeName==='volume'?'A':modeName==='close'?'B':'C';
 first.value=String(range[0]);last.value=String(range[1]);pick.onchange();return {host,pick,mode,col,first,last,capture};
}
'''
CHECKS=r'''
(async()=>{
 const draft=dockGraphInput(lab);assert.deepEqual(draft,fixture.draft);
 await dockGraphMatch(fixture.packet,draft,fixture.target);
 const inputSHA=await dockGraphDigest(draft);
 const spec=dockLinkedSeriesSpec(fixture.packet,fixture.target,lab,'volume','A',1,4);
 assert(spec.rows.every(row=>row.path.length===3));
 assert.deepEqual(spec.rows[0].path.map(x=>x.sheet_id),[fixture.target,fixture.middle,fixture.terminal]);
 assert.equal(spec.rows[0].terminal_formula,'=GB.VOLUMEAT(A1,B1)');
 assert.throws(()=>dockLinkedSeriesSpec(fixture.packet,fixture.target,lab,'return','A',1,4));
 assert.throws(()=>dockLinkedSeriesSpec(fixture.packet,fixture.terminal,lab,'volume','D',1,4)); // not a pure linked target
 await dockGraphMatch(fixture.cycle_packet,fixture.cycle_draft,fixture.target);
 assert.throws(()=>dockLinkedSeriesSpec(fixture.cycle_packet,fixture.target,fixture.cycle_draft,'volume','A',1,1));
 await dockGraphMatch(fixture.foreign_packet,fixture.foreign_draft,fixture.target);
 assert.throws(()=>dockLinkedSeriesSpec(fixture.foreign_packet,fixture.target,fixture.foreign_draft,'volume','A',1,4));
 const source=await dockLinkedSeriesRead(spec,()=>true),projection=dockLinkedSeriesProject(spec,source,fixture.packet,inputSHA);
 assert.deepEqual(projection.rows.map(x=>x.value),['9007199254740993',null,null,'0']);
 assert.deepEqual(projection.rows.map(x=>x.state),['observed','reported_volume_null','observation_absent_in_pinned_report','observed']);
 assert.equal(projection.graph_evidence_sha256,fixture.packet.evidence_sha256);
 const digest=await dockSheetReturnDigest(projection),grouped=await dockTypedPivotProject(projection,digest,1,4,'month','sum',()=>true);
 assert.equal(grouped.groups[0].values.sum,'9007199254740993');assert.equal(grouped.source_graph_sha256,fixture.packet.evidence_sha256);
 assert.equal(grouped.groups[0].members[0].path.length,3);assert.equal(grouped.groups[0].members[0].path[2].sheet_id,fixture.terminal);
 const swapped=structuredClone(projection);swapped.rows[0].sources[0].report_id=fixture.target;
 await assert.rejects(()=>dockTypedPivotProject(swapped,digest,1,4,'month','sum',()=>true));
 const forged=structuredClone(fixture.packet);forged.sheets.find(x=>x.sheet.sheet_id===fixture.target).result.cells.A1.value='9007199254740992';
 await assert.rejects(()=>dockGraphMatch(forged,draft,fixture.target));
 assert.throws(()=>dockLinkedSeriesSpec(forged,fixture.target,lab,'volume','A',1,4));
 const wrongEdge=structuredClone(fixture.packet);wrongEdge.sheets.find(x=>x.sheet.sheet_id===fixture.target).references.A1[0].cell='A2';
 assert.throws(()=>dockLinkedSeriesSpec(wrongEdge,fixture.target,lab,'volume','A',1,4));

 calls=[];let w=open();await w.capture.onclick();
 assert.deepEqual(calls.map(x=>x.path),['/api/workspace/labs/sheet/graph','/api/workspace/research/read']);
 const svg=w.host.all().find(x=>x.tag==='svg');assert(svg);
 assert.equal(svg.attrs['aria-label'],'Linked Sheet Reported volume (count) — exact selected cells');
 assert(svg.all().some(x=>x.tag==='circle'));
 const table=w.host.all().find(x=>x.tag==='table');
 assert(table.textContent.includes('9007199254740993')&&table.textContent.includes('reported_volume_null')&&table.textContent.includes('observation_absent_in_pinned_report'));
 assert([fixture.target,fixture.middle,fixture.terminal].every(id=>table.textContent.includes(id)));
 assert(!w.host.all().some(x=>x.textContent.includes('raw archive memo hidden')));
 const pivot=button(w.host,'Group selected captured typed rows');assert(pivot);await pivot.onclick();assert.equal(calls.length,2);
 assert(w.host.all().some(x=>x.attrs['aria-label']==='Captured typed pivot — Known reported volume sum (count)'));
 assert(w.host.all().some(x=>x.tag==='table'&&x.textContent.includes(fixture.terminal)&&x.textContent.includes('9007199254740993')));
 dockTypedPivotInvalidateAll();assert(pivot.disabled);assert(!w.host.all().some(x=>x.attrs['aria-label']==='Captured typed pivot — Known reported volume sum (count)'));
 const highlight=button(w.host,'Highlight exact linked A1');
 assert(highlight&&!button(w.host,'Highlight exact linked A2')&&!button(w.host,'Highlight exact linked A3'));
 const before=JSON.stringify(lab);
 calls=[];await highlight.onclick();
 assert.deepEqual(calls.map(x=>x.path),['/api/workspace/labs/sheet/graph','/api/workspace/research/read']);
 assert.equal(marked().length,5);
 for(const [id,k] of [[fixture.target,'A1'],[fixture.middle,'A1'],[fixture.terminal,'D1']])assert(sheetInput(id,k).closest('td').classList.contains('dock-linked-target-cell'));
 assert.equal(highlight.attrs['aria-current'],'true');assert.equal(JSON.stringify(lab),before);
 // Hidden, changed and forged path must never partially mark.
 sheetInput(fixture.middle,'A1').hidden=true;await highlight.onclick();assert.equal(marked().length,0);
 sheetInput(fixture.middle,'A1').hidden=false;sourceResponse=()=>({...fixture.source,canonical_json:fixture.source.canonical_json+' '});
 await highlight.onclick();assert.equal(marked().length,0);sourceResponse=()=>fixture.source;
 graphResponse=()=>forged;await highlight.onclick();assert.equal(marked().length,0);graphResponse=()=>fixture.packet;
 await highlight.onclick();assert.equal(marked().length,5);
 w.mode.value='close';w.mode.onchange();assert.equal(marked().length,0);assert(!w.host.all().some(x=>x.tag==='svg'));
 w=open('close');await w.capture.onclick();assert(w.host.all().some(x=>x.attrs['aria-label']==='Linked Sheet Stored close (INR) — exact selected cells'));
 w=open('return',[1,2]);await w.capture.onclick();
 const returnSvg=w.host.all().find(x=>x.attrs['aria-label']==='Linked Sheet Endpoint return (%) — exact selected cells');assert(returnSvg);
 assert(w.host.all().some(x=>x.tag==='table'&&x.textContent.includes('percent')));
 w=open('volume',[2,3]);await w.capture.onclick();assert(!w.host.all().some(x=>x.tag==='svg'));
 assert(w.host.all().some(x=>x.textContent.includes('No selected measure values are available')));
 // Tampered graph/source, then stale request cannot show a chart.
 w=open();graphResponse=()=>forged;await w.capture.onclick();assert(!w.host.all().some(x=>x.tag==='svg'));
 graphResponse=()=>fixture.packet;sourceResponse=()=>({...fixture.source,canonical_json:fixture.source.canonical_json+' '});
 await w.capture.onclick();assert(!w.host.all().some(x=>x.tag==='svg'));
 sourceResponse=()=>fixture.source;
 let finish,started;const waiting=new Promise(resolve=>{started=resolve});
 graphResponse=()=>new Promise(resolve=>{finish=()=>resolve(fixture.packet);started()});
 const pending=w.capture.onclick();await waiting;lab.panels.find(x=>x.id===fixture.terminal).cells.A1='NSE:XYZ';
 dockMutation++;finish();await pending;assert(!w.host.all().some(x=>x.tag==='svg'));
 console.log('LINKED SHEET SERIES WORKBENCH PASS: actual graph with pure two-hop links, exact unsafe count, typed measures/return, real SVG and owner/stale fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class LinkedSheetSeriesWorkbenchTests(TestCase):
    def fixture(self):
        observations=[("2025-01-01","100",9007199254740993),("2025-01-02","110",None),("2025-01-04","121",0)]
        bars=[dict(day=day,open=close,high=close,low=close,close=close,volume=volume,
                   fetched_at="2025-02-01T00:00:00Z") for day,close,volume in observations]
        report=dict(exchange="NSE",symbol="ABC",timeframe="daily",source="stored_yahoo_daily",bars=bars,
                    as_of=bars[-1]["day"],live=False,execution_eligible=False,note="raw archive memo hidden")
        raw,digest=canonical(report)
        receipt=dict(report_id=str(uuid4()),evidence_sha256=digest,canonical_json=raw,report=report,private=True)
        members=[dict(exchange="NSE",symbol=s,weight="1") for s in ("ABC","XYZ")]
        terminal,middle,target=[str(uuid4()) for _ in range(3)]
        cells={}
        for i in range(1,5):
            cells.update({f"A{i}":"NSE:ABC",f"B{i}":f"2025-01-0{i}",f"C{i}":f"=GB.CLOSEAT(A{i},B{i})",
                          f"D{i}":f"=GB.VOLUMEAT(A{i},B{i})"})
        cells["E2"]="=(GB.CLOSEAT(A2,B2)/GB.CLOSEAT(A1,B1)-1)*100"
        cells["E4"]="=(GB.CLOSEAT(A4,B4)/GB.CLOSEAT(A2,B2)-1)*100"
        def link(sheet,cell):return f'=GB.CELL("{sheet}","{cell}")'
        m={f"{dest}{i}":link(terminal,f"{src}{i}") for dest,src in (("A","D"),("B","C")) for i in range(1,5)}
        m.update(C1=link(terminal,"E2"),C2=link(terminal,"E4"))
        t={k:link(middle,k) for k in m}
        def panel(id,name,contents,pins):
            return dict(id=id,tool="sheet",wide=False,note="",cells=contents,sheet_name=name,sheet_settings={},sheet_pins=pins)
        draft=dict(id=str(uuid4()),name="Exact linked series",kind="portfolio",members=members,strategy=None,
            panels=[panel(terminal,"Terminal",cells,[receipt["report_id"]]),panel(middle,"Middle",m,[]),panel(target,"Target",t,[])])
        def graph(value):
            checked,sheets=graph_scope(value)
            sources={}
            for sheet in sheets:
                owner_receipts=[receipt] if sheet["sheet_id"]==terminal else []
                sources[sheet["sheet_id"]]=dict(results=pinned_results(sheet["members"],owner_receipts) if owner_receipts else [],
                    literal_lineage=None,pins=[dict(report_id=receipt["report_id"],evidence_sha256=digest)] if owner_receipts else [])
            return evaluate_graph(checked["id"],sheets,sources)
        packet=graph(draft)
        actual=next(x["result"] for x in packet["sheets"] if x["sheet"]["sheet_id"]==target)
        self.assertEqual(actual["cells"]["A1"],dict(value="9007199254740993",error=None))
        self.assertEqual(actual["cells"]["A4"],dict(value="0",error=None))
        for name in ("A2","A3","B3"):self.assertEqual(actual["cells"][name],dict(value=None,error="UNAVAILABLE"))
        for name in ("C1","C2"):self.assertEqual(Decimal(actual["cells"][name]["value"]),Decimal(10))
        self.assertEqual({x["report_id"] for x in actual["lineage"]["A1"]},{receipt["report_id"]})
        cycle=deepcopy(draft);cycle["panels"][1]["cells"]["A1"]=link(target,"A1")
        foreign=deepcopy(draft);foreign["panels"][2]["context"]=dict(members=[members[1]],strategy=None)
        return dict(draft=draft,packet=packet,source=receipt,target=target,middle=middle,terminal=terminal,
                    cycle_draft=cycle,cycle_packet=graph(cycle),foreign_draft=foreign,foreign_packet=graph(foreign))

    def test_normal_workbench_mounts_linked_series_capture(self):
        self.assertIn("dockLinkedSheetSeriesWorkbench(host,l);",transform_js)
        self.assertIn("function dockLinkedSheetSeriesWorkbench(",transform_js)
        self.assertIn('function dockDispose(){dockClearLinkedHighlight();',dock_js)
        self.assertIn('function dockTouch(){dockClearLinkedHighlight();',dock_js)
        self.assertIn('function dockChange(){dockClearLinkedHighlight();',dock_js)

    @skipUnless(which("node"),"Node needed for actual graph chart witness")
    def test_actual_graph_typed_terminal_and_svg(self):
        fixture=self.fixture()
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        numeric_chart=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        script="const fixture="+json.dumps(fixture,ensure_ascii=False)+";"+HARNESS+canonical_source+numeric_chart+graph_js+return_js+measure_js+highlight_js+JS+CHECKS
        result=run(["node","-"],input=script,text=True,capture_output=True,timeout=40)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("LINKED SHEET SERIES WORKBENCH PASS",result.stdout)

"""Actual canonical model sensitivity receipt through copied local typed Sheet."""
from copy import deepcopy
from decimal import Decimal
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless
import json

from gb_backend.ai.option_risk_analysis import analyze
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.option_risk_view import JS as risk_js
from gb_backend.web.desk.lab_sheet_return_workbench import JS as return_js
from gb_backend.web.desk.lab_tools import JS as tools_js
from gb_backend.web.desk.lab_dock import JS as dock_js
from test_option_risk_terms import leg,draft,terms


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
const source={id:'source',tool:'option_sensitivity'},empty={id:'empty',tool:'sheet',cells:{}},filled={id:'filled',tool:'sheet',cells:{A1:'keep'}};
const different={...fixture.terms,grid:{...fixture.terms.grid,elapsed_days:1}},
 foreign={id:'foreign',tool:'sheet',cells:{},context:{kind:'options',draft:fixture.draft,risk_terms:different,strategy:null}};
const l={kind:'options',draft:fixture.draft,risk_terms:fixture.terms,strategy:null,panels:[source,empty,filled,foreign]},
 dockCurrent=()=>l,dockPanelContext=(p,l)=>p.context||l;
const dockStopAutosave=()=>{paused++;},dockChange=()=>{changes++;dockMutation++;};
function mount(){
 const host=node('div');host.parent=root;dockRiskFill(host,'option_sensitivity',fixture.receipt,source,l);
 const field=name=>host.all().find(x=>x.tag==='label'&&x.textContent===name).children[0],button=name=>host.all().find(x=>x.tag==='button'&&x.textContent===name);
 return {host,iv:host.all().find(x=>x.attrs['aria-label']==='Sensitivity IV row'),
  dest:host.all().find(x=>x.attrs['aria-label']==='Destination sensitivity Sheet'),a:field('First original sensitivity spot index'),b:field('Last original sensitivity spot index'),
  map:button('Copy selected sensitivity cells into empty Sheet'),verify:button('Verify selected sensitivity Sheet copy')};
}
'''
CHECKS=r'''
(async()=>{
 const r=fixture.receipt,ctx=dockRiskCopyScope(l);
 const selected=await dockRiskCopyProject(r,ctx,1,1,3,()=>true),cells=dockRiskCopyPlan(selected);
 assert.equal(selected.model_input_sha256,r.input_sha256);assert.equal(selected.model_receipt_sha256,r.evidence_sha256);
 assert.equal(cells.C6,r.baseline.net_pnl);assert.equal(cells.D6,'0.000000');
 assert.equal(cells.F6,'sha256:'+await dockSheetReturnDigest({iv_shift_pp:0,cell:r.grid.rows[1].cells[1]}));
 assert(Object.values(cells).every(x=>!x.startsWith('=')));
 assert(!JSON.stringify(cells).includes('PRIVATE_TOKEN')&&!JSON.stringify(cells).includes('12345678999'));
 const unknown=dockRiskCopyPlan(await dockRiskCopyProject(r,ctx,0,1,3,()=>true));
 assert.deepEqual([unknown.C5,unknown.C6,unknown.C7],['Unavailable','Unavailable','Unavailable']);assert.equal(unknown.E5,'iv_outside_model_bounds');assert.equal(unknown.F11,'0 / 3');
 await assert.rejects(()=>dockRiskCopyProject({...r,evidence_sha256:'0'.repeat(64)},ctx,1,1,3,()=>true));
 await assert.rejects(()=>dockRiskCopyProject(r,ctx,0,1,7,()=>true));
 await assert.rejects(()=>dockRiskCopyProject(r,dockRiskCopyScope(foreign.context),1,1,3,()=>true));
 const tampered=structuredClone(r);tampered.grid.rows[0].cells[0].net_pnl='0.000000';await assert.rejects(()=>dockRiskCopyProject(tampered,ctx,0,1,3,()=>true));
 let ui=mount();assert(ui.iv&&ui.dest&&ui.map&&ui.verify);assert(!ui.dest.children.some(x=>x.value===foreign.id));
 ui.iv.value='1';ui.iv.onchange();ui.dest.value=filled.id;ui.dest.onchange();assert(ui.map.disabled);
 ui.dest.value=empty.id;ui.dest.onchange();assert(!ui.map.disabled&&ui.verify.disabled);
 await ui.map.onclick();assert.deepEqual(empty.cells,cells);assert(!Object.hasOwn(empty,'sheet_pins'));assert.equal(changes,1);assert.equal(paused,1);assert.equal(filled.cells.A1,'keep');
 ui=mount();ui.iv.value='1';ui.iv.onchange();ui.dest.value=empty.id;ui.dest.onchange();assert(ui.map.disabled&&!ui.verify.disabled);
 await ui.verify.onclick();assert(ui.host.all().some(x=>x.textContent.includes('Exact local model sensitivity copy verified')));
 empty.cells.C5='100';await ui.verify.onclick();assert.equal(empty.cells.C5,'100');assert(ui.host.all().some(x=>x.textContent.includes('differ; nothing replaced')));
 empty.cells={...cells};empty.sheet_pins=['fake'];await ui.verify.onclick();assert.deepEqual(empty.sheet_pins,['fake']);delete empty.sheet_pins;
 const fresh={id:'fresh',tool:'sheet',cells:{}};l.panels.push(fresh);ui=mount();ui.iv.value='1';ui.iv.onchange();ui.dest.value=fresh.id;ui.dest.onchange();
 const copying=ui.map.onclick();fresh.cells.A1='race edit';dockMutation++;await copying;assert.equal(fresh.cells.A1,'race edit');assert.equal(changes,1);
 console.log('MODEL SENSITIVITY SHEET PASS: actual canonical model, exact receipt and selected cells, nonadditive alternatives, unknowns, no pin, same draft and stale fences');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class ModelSensitivitySheetTests(TestCase):
    def fixture(self):
        d=draft(leg(exchange_token="12345678999"),leg(strike="105",entry="2",side="SELL",exchange_token="124"))
        t=terms(d)
        t["legs"][0].update(role="primary",entry_cost="2.50",exit_cost="1")
        t["legs"][1].update(role="hedge",entry_cost="1.50",exit_cost="2")
        t["grid"].update(spot_min_pct=-10,spot_max_pct=10,spot_step_pct=10,iv_shifts_pp=[-25,0,5])
        r=analyze(d,t)
        self.assertEqual(r["grid"]["unknown_cells"],3)
        return dict(draft=d,terms=t,receipt=r)

    def test_existing_risk_panel_wires_context_bound_copy(self):
        self.assertIn("dockRiskFill(host,p.tool,data.risk,p,l);",dock_js)
        self.assertIn("if(p&&l)dockRiskGridTransfer(host,l,p,r);",risk_js)

    @skipUnless(which("node"),"Node needed for actual sensitivity renderer")
    def test_actual_model_receipt_and_same_draft_local_copy(self):
        f=self.fixture()
        canonical_source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        script="const fixture="+json.dumps(f,ensure_ascii=False)+";"+HARNESS+canonical_source+return_js+risk_js+CHECKS
        proc=run(["node","-"],input=script,text=True,capture_output=True,timeout=40)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        self.assertIn("MODEL SENSITIVITY SHEET PASS",proc.stdout)

        wire="const fixture="+json.dumps(f,ensure_ascii=False)+";"+HARNESS+canonical_source+return_js+risk_js+r"""
(async()=>{
 const r=fixture.receipt,ctx=dockRiskCopyScope(l),p=await dockRiskCopyProject(r,ctx,1,1,3,()=>true);
 console.log(JSON.stringify(dockRiskCopyPlan(p)));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        actual=run(["node","-"],input=wire,text=True,capture_output=True,timeout=40)
        self.assertEqual(actual.returncode,0,actual.stdout+actual.stderr)
        cells=json.loads(actual.stdout)
        self.assertTrue(all(not v.startswith("=") for v in cells.values()))
        result=evaluate_sheet(cells,[])
        for i,row in enumerate(f["receipt"]["grid"]["rows"][1]["cells"],5):
            self.assertEqual(Decimal(result["cells"][f"C{i}"]["value"]),Decimal(row["net_pnl"]))
            self.assertEqual(Decimal(result["cells"][f"D{i}"]["value"]),Decimal(row["change_from_baseline"]))
        self.assertFalse(result["lineage"])
        self.assertEqual(cells["C12"],"No source snapshot pin")

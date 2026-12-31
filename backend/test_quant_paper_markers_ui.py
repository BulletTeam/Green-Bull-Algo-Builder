"""Stored Paper ledger markers must be exact projections, never invented fills."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest


class PaperLedgerMarkerUI(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_exact_projected_stored_synthetic_markers(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        js=next(ast.literal_eval(n.value) for n in ast.parse(src).body if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id=='PAPER_REVIEW_JS' for t in n.targets))
        fixture=r"""
const assert=require('node:assert/strict');
const nodes=new Map();
function el(text=''){return {value:'',textContent:text,hidden:false,disabled:false,children:[],
 replaceChildren(...x){this.children=x;this.value=x[0]?.value??'';this.textContent='';},append(...x){this.children.push(...x);},
 setAttribute(){},createTHead(){const n=el();this.append(n);return n;},createTBody(){const n=el();this.append(n);return n;},
 insertRow(){const n=el();this.append(n);return n;},insertCell(){const n=el();this.append(n);return n;}};}
const document={getElementById:id=>{if(!nodes.has(id))nodes.set(id,el());return nodes.get(id);}};
const $=id=>document.getElementById(id),h=(t,a,text)=>el(text);
const Option=class{constructor(text,value){this.text=text;this.value=value;}};
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const run={run_id:id(1),strategy_id:id(7),instrument:'BN',execution_mode:'paper',name:'Saved Paper run',status:'running',version:7,updated_at:'2026-12-31T10:00:00+05:30'};
const now=29938158;
const fill=(n,minute,kind='entry')=>({id:id(n),minute,kind,source:'paper_model_ledger',contract_label:'N50 CE',quantity:30,premium:101.25});
const project=f=>({id:f.id,kind:f.kind,time_ms:f.minute*60000-19800000,contract_label:f.contract_label,quantity:f.quantity,premium:f.premium,source:f.source});
const chart=()=>{
 const fills=[fill(2,now-1,'partial'),fill(3,now-2)];
 return {...run,markers_simulated:true,live_orders_enabled:false,execution_eligible:false,checkpoint_status:'running',
  bars:[],observed_minute:now,marker_source:'paper_model_ledger',markers_truncated:false,
  markers:fills.map(project).sort((a,b)=>a.time_ms-b.time_ms),
  execution_evidence:{source:'paper_model_ledger',synthetic_only:true,live_orders_enabled:false,
   committed_markers:fills,committed_orders:fills.length}};
};
let receipt=chart(),calls=[];
const quantSession={account:()=> 'owner',async request(path,body){
 calls.push([path,body]);if(path.endsWith('/runs'))return {items:[run],live_orders_enabled:false};
 if(path.endsWith('/templates'))return {items:[],live_orders_enabled:false,warmup_configured:false};
 if(path.endsWith('/chart')&&body.run_id===run.run_id)return receipt;
 throw Error('Unexpected operation '+path);
}};
const settle=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
const allText=n=>String(n?.textContent??'')+' '+(n?.children??[]).map(allText).join(' ');
const open=()=>$('quantRunList').children[0].children.find(n=>n.textContent==='View stored checkpoint');
const status=$('quantRunEvidenceStatus'),marks=$('quantRunMarks');
"""
        test=r"""
(async()=>{
 quantPaper.bind('owner');quantPaper.show('paper');await settle();
 const show=async r=>{receipt=r;open().onclick();await settle();};
 await show(chart());assert.match(status.textContent,/Paper checkpoint 7/);assert.match(allText(marks),/101.25/);
 const invalid=[
  r=>r.markers[0].premium=900,
  r=>r.markers[0].quantity=300,
  r=>r.markers[1]=({...r.markers[0]}),
  r=>r.markers[0].source='kotak_order_trade_observation',
  r=>r.execution_evidence.committed_orders=3,
  r=>r.markers_truncated=true,
  r=>{r.execution_evidence.committed_markers[0].minute=now;r.markers[1]=project(r.execution_evidence.committed_markers[0]);},
  r=>{r.execution_evidence.committed_markers[1].id=r.execution_evidence.committed_markers[0].id;r.markers[0]=project(r.execution_evidence.committed_markers[1]);}
 ];
 for(const edit of invalid){
  const r=chart();edit(r);await show(r);
  assert.match(status.textContent,/Stored run unavailable/);assert.doesNotMatch(allText(marks),/101.25|900|N50 CE/);
 }
 const empty=chart();empty.markers=[];empty.execution_evidence.committed_markers=[];empty.execution_evidence.committed_orders=0;
 await show(empty);assert.match(status.textContent,/Paper checkpoint 7/);assert.match(allText(marks),/No saved simulated markers/);
 const legacy=chart();legacy.marker_source='legacy_model_snapshot';legacy.markers=legacy.markers.map(m=>({...m,source:'paper_model'}));delete legacy.execution_evidence;
 await show(legacy);assert.match(status.textContent,/Paper checkpoint 7/);
 assert.ok(calls.every(([p])=>p.endsWith('/runs')||p.endsWith('/templates')||p.endsWith('/chart')));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        done=subprocess.run(['node'],input=fixture+'\n'+js+'\n'+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)

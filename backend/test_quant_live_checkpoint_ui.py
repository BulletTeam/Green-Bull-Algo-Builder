"""Live checkpoint displays only exact verified stored provider fills."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest


class QuantLiveCheckpointUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node required')
    def test_provider_scoped_actual_fill_evidence(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        script=next(ast.literal_eval(n.value) for n in ast.parse(src).body if isinstance(n,ast.Assign)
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
const run={run_id:id(1),instrument:'BN',execution_mode:'live',name:'Saved run',status:'running',version:7,updated_at:'2026-12-28T10:00:00+05:30'};
const fill=(provider)=>({binding_id:id(4),fill_id:'fill-1',exchange_trade_id:'trade-1',timestamp:'2026-12-28T10:01:00+05:30',
 quantity:30,premium:'101.25',side:'buy',kind:'entry',contract:{symbol:'BANKNIFTY-CE'},source:provider+'_order_trade_observation'});
const chart=(provider,withFill=true)=>{
 const f=fill(provider),markers=withFill?[{id:f.binding_id+':'+f.fill_id,kind:f.kind,time_ms:Date.parse(f.timestamp),
  contract_label:'BUY '+f.contract.symbol,quantity:f.quantity,premium:f.premium,source:f.source}]:[];
 return {...run,markers_simulated:false,live_orders_enabled:false,execution_eligible:false,checkpoint_status:'running',
  data_account_id:id(2),execution_account_id:id(3),route_binding:{execution_account_id:id(3),data_account_id:id(2),
   source_role:'primary',revision:3,providers:{execution_account_id:provider,data_account_id:'groww'}},markers,markers_truncated:false,
  execution_evidence:{source:'live_run_broker_evidence',run_id:run.run_id,account_id:id(3),execution_mode:'live',
   execution_provider:provider,state:withFill?'open':'awaiting_reconciliation',live_orders_enabled:false,execution_eligible:false,markers:withFill?[f]:[]}};
};
let receipt=chart('kotak'),calls=[],hold=false,pending=null,owner='owner';
const quantSession={account:()=>owner,async request(path,body){
 calls.push([path,body]);if(path.endsWith('/runs'))return {items:[run],live_orders_enabled:false};
 if(path.endsWith('/templates'))return {items:[],live_orders_enabled:false,warmup_configured:false};
 if(path.endsWith('/chart')){assert.deepEqual(body,{run_id:run.run_id});if(hold)return new Promise(resolve=>pending=resolve);return receipt;}
 throw Error('Unexpected request '+path);
}};
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const allText=n=>String(n?.textContent??'')+' '+(n?.children??[]).map(allText).join(' ');
"""
        test=r"""
(async()=>{
 quantPaper.bind(owner);$('quantRunMode').value='live';quantPaper.show('paper');await settle();
 const open=$('quantRunList').children[0].children.find(n=>n.textContent==='View stored checkpoint');
 const status=$('quantRunEvidenceStatus'),marks=$('quantRunMarks'),show=async r=>{receipt=r;open.onclick();await settle();};
 await show(chart('kotak'));assert.match(status.textContent,/Kotak.*Existing evidence only/i);assert.match(allText(marks),/101.25/);
 await show(chart('groww'));assert.match(status.textContent,/Groww.*Existing evidence only/i);assert.match(allText(marks),/BANKNIFTY-CE/);
 await show(chart('kotak',false));assert.match(status.textContent,/awaiting_reconciliation/);assert.match(allText(marks),/No confirmed actual fills/);
 const bad=[];
 let r=chart('kotak');r.route_binding.providers.execution_account_id='groww';bad.push(r);
 r=chart('kotak');r.execution_evidence.account_id=id(9);bad.push(r);
 r=chart('kotak');r.route_binding.execution_account_id=id(9);bad.push(r);
 r=chart('kotak');r.route_binding.data_account_id=id(9);bad.push(r);
 r=chart('kotak');r.execution_evidence.execution_provider='';bad.push(r);
 r=chart('unknown');bad.push(r);
 r=chart('unknown',false);bad.push(r);
 r=chart('kotak',false);delete r.execution_evidence.execution_provider;bad.push(r);
 r=chart('kotak');r.route_binding.revision=0;bad.push(r);
 r=chart('kotak');r.execution_evidence.execution_eligible=true;bad.push(r);
 r=chart('kotak');r.markers_truncated=true;bad.push(r);
 r=chart('kotak');r.execution_evidence.markers[0].timestamp='2026-12-28T10:01:00';bad.push(r);
 r=chart('kotak');r.execution_evidence.markers.push({...r.execution_evidence.markers[0]});r.markers.push({...r.markers[0]});bad.push(r);
 r=chart('kotak');delete r.execution_evidence.execution_provider;bad.push(r);
 r=chart('kotak');r.markers[0].source='groww_order_trade_observation';bad.push(r);
 r=chart('kotak');r.execution_evidence.markers[0].source='groww_order_trade_observation';bad.push(r);
 r=chart('kotak');r.execution_evidence.markers=[];bad.push(r); // ACK or no recorded fill cannot produce marker.
 r=chart('kotak');r.markers[0].quantity=31;bad.push(r);
 r=chart('kotak');r.markers[0].premium='102';bad.push(r);
 r=chart('kotak');r.markers[0].id='ack-only';bad.push(r);
 r=chart('kotak');r.version=6;bad.push(r);
 for(const invalid of bad){await show(invalid);assert.match(status.textContent,/unavailable/i);assert.doesNotMatch(allText(marks),/101.25|BANKNIFTY-CE/);}
 hold=true;open.onclick();await settle();assert.ok(pending);owner='new owner';quantPaper.bind(owner);pending(chart('kotak'));await settle();
 assert.equal($('quantRunEvidence').hidden,true);assert.doesNotMatch(allText(marks),/101.25/);
 assert.ok(calls.every(([p])=>p.endsWith('/runs')||p.endsWith('/templates')||p.endsWith('/chart')));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run=subprocess.run(['node'],input=fixture+'\n'+script+'\n'+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)

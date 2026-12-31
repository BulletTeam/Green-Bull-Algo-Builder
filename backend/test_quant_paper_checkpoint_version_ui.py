"""Stored Paper run panel must not regress below the selected list version."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest


class PaperCheckpointVersionUI(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_only_current_or_newer_version_can_present_model_totals(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        js=next(ast.literal_eval(n.value) for n in ast.parse(src).body if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id=='PAPER_REVIEW_JS' for t in n.targets))
        fixture=r"""
const assert=require('node:assert/strict');
const nodes=new Map();
function el(text=''){return {value:'',textContent:text,hidden:false,disabled:false,children:[],
 replaceChildren(...x){this.children=x;this.value=x[0]?.value??'';this.textContent='';},append(...x){this.children.push(...x);},
 setAttribute(){}};}
const document={getElementById:id=>{if(!nodes.has(id))nodes.set(id,el());return nodes.get(id);}};
const $=id=>document.getElementById(id),h=(t,a,text)=>el(text);
const Option=class{constructor(text,value){this.text=text;this.value=value;}};
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
let run={run_id:id(1),strategy_id:id(7),instrument:'BN',execution_mode:'paper',name:'Saved Paper run',status:'running',version:7,updated_at:'2026-12-31T10:00:00+05:30'};
const chart=version=>({...run,version,markers_simulated:true,live_orders_enabled:false,execution_eligible:false,
 checkpoint_status:'running',bars:[],markers:[],observed_minute:29938158,marker_source:'legacy_model_snapshot',
 paper_receipt:{source:'persisted_paper_model',synthetic_only:true,execution_eligible:false,live_orders_enabled:false,
 state:'retained_model_summary',strategy_id:run.strategy_id,saved_strategy_revision:'a'.repeat(64),engine_settings_sha256:'b'.repeat(64),
 observed_minute:29938158,closed_trade_pnl:0,open_trade_mtm:0,total_pnl:0,closed_count:0,open_count:0,cases:[],open_trades:[]}});
let receipt=chart(7),calls=[];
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
 for(const v of [7,8]){
  await show(chart(v));assert.match(status.textContent,new RegExp('Paper checkpoint '+v));
  assert.match(allText(marks),/Total model P&L/);
 }
 for(const v of [6,'8',7.5,null,undefined]){
  await show(chart(v));assert.match(status.textContent,/Stored run unavailable/);
  assert.doesNotMatch(allText(marks),/Total model P&L/);
 }
 run={...run,version:0};quantPaper.show('paper');await settle();
 await show(chart(8));assert.match(status.textContent,/Stored run unavailable/);
 assert.doesNotMatch(allText(marks),/Total model P&L/);
 assert.ok(calls.every(([p])=>p.endsWith('/runs')||p.endsWith('/templates')||p.endsWith('/chart')));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        done=subprocess.run(['node'],input=fixture+'\n'+js+'\n'+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)

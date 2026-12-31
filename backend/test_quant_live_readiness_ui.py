"""Integrated saved strategy Live readiness and exact assigned safety status."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest


class QuantLiveReadinessUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_library_revision_risk_gaps_unknown_latch_and_no_mutations(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        scripts={t.id:ast.literal_eval(n.value) for n in ast.parse(src).body if isinstance(n,ast.Assign)
                 for t in n.targets if isinstance(t,ast.Name) and t.id in ('PAPER_REVIEW_JS','SAFETY_SETTINGS_JS')}
        fixture=r"""
const assert=require('node:assert/strict');
const nodes=new Map(),calls=[];
function el(text=''){return {value:'',textContent:text,hidden:false,disabled:false,children:[],
 replaceChildren(...x){this.children=x;this.value=x[0]?.value??'';this.textContent='';},
 append(...x){this.children.push(...x);},scrollIntoView(){this.scrolled=true;},focus(){this.focused=true;}};}
const document={getElementById:id=>{if(!nodes.has(id))nodes.set(id,el());return nodes.get(id);}};
const $=id=>document.getElementById(id),h=(t,a,text)=>el(text);
const Option=class{constructor(text,value){this.text=text;this.value=value;}};
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0'),hash='a'.repeat(64);
const item={strategy_id:id(1),source_id:id(1),snapshot_hash:hash,instrument:'BN',name:'Saved BN'};
const route={routing_active:false,central_feed_enabled:false,live_orders_enabled:false,data_mode:'own',revision:3,
 data_account_id:id(2),backup_account_id:null,execution_account_id:id(3)};
const keys=['max_quantity','max_gross','max_account_gross','max_daily_loss','daily_cost_reserve','max_spread_bps'];
$('quantSafetyForm').elements=Object.fromEntries(keys.map(k=>[k,el()]));
let pendingPreflight=null,hold=false,owner='owner',bad=false,configuration=false,policy={id:id(3),...Object.fromEntries(keys.map(k=>[k,null])),emergency_latched:false,live_orders_enabled:false};
const receipt={strategy_id:item.strategy_id,snapshot_hash:hash,state:'blocked',blockers:['live_mutations_disabled','account_risk_limits_unconfigured'],
 live_orders_enabled:false,execution_eligible:false,broker_sampled:false};
const quantSession={account:()=>owner,async request(path,body){
 calls.push([path,body]);
 if(path.endsWith('/runs'))return {items:[],live_orders_enabled:false,paper_capacity:{available:1,active:0,limit:1}};
 if(path.endsWith('/templates'))return {items:[item],live_orders_enabled:false,warmup_configured:true};
 if(path.endsWith('/review'))return {...body,instrument:'BN',cases:[],execution_eligible:false,backtest_performed:false,live_orders_enabled:false,timeframe:1,signal_chart:'spot'};
 if(path.endsWith('/routing'))return {...route};
 if(path.endsWith('/safety'))return {items:[policy],live_orders_enabled:false};
 if(path.endsWith('/brokers'))return {items:[{id:id(3),provider:'kotak',account:'fixture',live_orders_enabled:false}]};
 if(path.endsWith('/live-preflight')){
  assert.deepEqual(body,{source_id:item.source_id,strategy_id:item.strategy_id,snapshot_hash:hash,route:{id:id(2),routing_revision:3}});
  if(hold)return new Promise(resolve=>pendingPreflight=resolve);
  return bad?{...receipt,snapshot_hash:'b'.repeat(64)}:configuration?{...receipt,state:'configuration_ready',blockers:[]}:receipt;
 }
 throw Error('Unexpected request '+path);
}};
const settle=()=>new Promise(resolve=>setImmediate(resolve));
"""
        test=r"""
(async()=>{
 quantSafety.bind(owner);quantSafety.show('paper');quantPaper.bind(owner);quantPaper.fromLibrary(item);await settle();
 const mode=$('quantRunMode'),pick=$('quantRunTemplate'),review=$('quantRunReview');
 assert.equal(pick.value,'1');
 mode.value='live';mode.onchange();await settle();assert.equal(pick.value,'1','exact Library selection must survive mode switch');
 await review.onclick();
 const check=$('quantLivePrepare'),status=$('quantLiveStatus'),risk=$('quantLiveRisk'),settings=$('quantLiveSettings');
 assert.equal(check.disabled,false);await check.onclick();
 assert.match(status.textContent,/blocked/i);assert.match(status.textContent,/risk limits/i);
 assert.match(risk.textContent,/6.*missing/i);assert.match(risk.textContent,/latch.*unknown/i);
 receipt.blockers=['one_case_required','fixed_size_required'];await check.onclick();
 assert.match(status.textContent,/exactly one enabled strategy case/i);
 assert.match(status.textContent,/fixed sizing/i);
 receipt.blockers=['live_mutations_disabled','account_risk_limits_unconfigured'];
 assert.equal(settings.disabled,false);settings.onclick();
 assert.equal($('quantSafetyAccount').value,id(3));assert.equal($('quantSafetyCard').scrolled,true);
 assert.equal($('quantSafetyForm').elements.max_quantity.value,'');
 bad=true;await check.onclick();assert.match(status.textContent,/unavailable/i);assert.match(risk.textContent,/unknown/i);
 assert.equal(settings.disabled,true);
 bad=false;policy={...policy,emergency_latched:true};await check.onclick();
 assert.match(risk.textContent,/latched/i);
 configuration=true;await check.onclick();assert.match(status.textContent,/blocked/i);
 policy={...policy,emergency_latched:false};await check.onclick();assert.match(status.textContent,/blocked/i);
 policy={...policy,...Object.fromEntries(keys.map(k=>[k,k==='max_quantity'?10:'100']))};await check.onclick();
 assert.match(status.textContent,/blocked/i);assert.match(risk.textContent,/inconsistent/i);
 policy={...policy,daily_cost_reserve:'20'};await check.onclick();
 assert.match(status.textContent,/Configuration receipt passed.*not Live approval/);
 assert.equal($('quantPaperStart').disabled,true);
 hold=true;const slow=check.onclick();await settle();assert.ok(pendingPreflight);
 mode.value='paper';mode.onchange();await settle();pendingPreflight(receipt);await slow;
 assert.equal(status.textContent,'');assert.equal(settings.disabled,true);
 assert.ok(calls.every(([p])=>!p.endsWith('/start')&&!p.endsWith('/live-start')&&!p.endsWith('/limits')&&!p.endsWith('/latch')));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        done=subprocess.run(['node'],input=fixture+'\n'+scripts['PAPER_REVIEW_JS']+'\n'+scripts['SAFETY_SETTINGS_JS']+'\n'+test,
                            text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)
        allowlist=src.split('const postOperations=new Set([',1)[1].split(']);',1)[0]
        self.assertIn("'trading/live-preflight'",allowlist)
        self.assertNotIn("'trading/live-start'",allowlist)

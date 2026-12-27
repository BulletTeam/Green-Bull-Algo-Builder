"""Integrated Advanced Order Settings uses only exact user-owned saved policies."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest


class QuantOrderSafetyUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact settings form")
    def test_existing_limits_prefill_and_verified_save_can_be_edited_again(self):
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
        doc,_=quant_lab_preview_document()
        page=doc.split('id="t-paper"',1)[1].split('id="t-pre"',1)[0]
        self.assertTrue('id="quantSafetyForm"' in page,"Integrated Paper/Live lacks Advanced Order Settings form")
        src=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        allowlist=src.split('const postOperations=new Set([',1)[1].split(']);',1)[0]
        self.assertIn("'safety/limits'",allowlist)
        self.assertNotIn("'safety/latch'",allowlist)
        self.assertNotIn("'trading/live-start'",allowlist)
        js=next(ast.literal_eval(n.value) for n in ast.parse(src).body
                if isinstance(n,ast.Assign) and any(getattr(t,'id',None)=='SAFETY_SETTINGS_JS' for t in n.targets))
        fixture=r"""
const assert=require('node:assert/strict');
const nodes=new Map(),calls=[],confirmations=[];
function el(){return {value:'',textContent:'',hidden:false,disabled:false,children:[],replaceChildren(...x){this.children=x;this.value=x[0]?.value??'';},append(...x){this.children.push(...x);}};}
const document={getElementById:id=>{if(!nodes.has(id))nodes.set(id,el());return nodes.get(id);}};
const $=id=>document.getElementById(id);
const keys=['max_quantity','max_gross','max_account_gross','max_daily_loss','daily_cost_reserve','max_spread_bps'];
$('quantSafetyForm').elements=Object.fromEntries(keys.map(k=>[k,el()]));
const Option=class{constructor(label,value){this.label=label;this.value=value;}};
const id='00000000-0000-0000-0000-000000000001',other='00000000-0000-0000-0000-000000000002';
let owner='owner',allow=true,mutateBefore=false,badReply=false,badReadback=false,afterPost=false;
let policy={id,max_quantity:5,max_gross:'1000.000000',max_account_gross:'2000',max_daily_loss:'300',daily_cost_reserve:'20',max_spread_bps:'50',
 emergency_latched:true,live_orders_enabled:false};
const empty={id:other,max_quantity:null,max_gross:null,max_account_gross:null,max_daily_loss:null,daily_cost_reserve:null,max_spread_bps:null,
 emergency_latched:false,live_orders_enabled:false};
const quantSession={account:()=>owner,async request(path,body){
 calls.push({path,body});
 if(path==='/api/workspace/brokers')return {items:[{id,provider:'kotak',account:'fixture-one',live_orders_enabled:false},{id:other,provider:'upstox',account:'fixture-two',live_orders_enabled:false}]};
 if(path==='/api/workspace/safety'){
  if(mutateBefore){policy={...policy,max_gross:'9999'};mutateBefore=false;}
  if(afterPost&&badReadback){policy={...policy,max_gross:'7777'};badReadback=false;}
  afterPost=false;return {items:[{...policy},empty],live_orders_enabled:false};
 }
 if(path==='/api/workspace/safety/limits'){
  assert.equal(body.id,id);policy={...policy,...body,max_gross:body.max_gross+'.000000'};
  const {id:unused,...reply}=policy;afterPost=true;
  if(badReply){badReply=false;return {...reply,live_orders_enabled:true};}return reply;
 }
 throw Error('Unexpected request '+path);
}};
const confirm=text=>{confirmations.push(text);return allow;};
const settle=()=>new Promise(resolve=>setImmediate(resolve));
"""
        test=r"""
(async()=>{
 const pick=$('quantSafetyAccount'),form=$('quantSafetyForm'),fields=form.elements,status=$('quantSafetyStatus'),edit=$('quantSafetyFields');
 quantSafety.bind('owner');quantSafety.show('paper');await settle();
 assert.equal(pick.children.length,3);assert.equal(pick.value,'');assert.equal(edit.disabled,true);
 pick.value=id;pick.onchange();assert.equal(fields.max_quantity.value,'5');assert.equal(fields.max_gross.value,'1000.000000');
 assert.equal(fields.max_daily_loss.value,'300');assert.match(status.textContent,/latch/i);
 const submit=()=>form.onsubmit({preventDefault(){}});
 fields.max_quantity.value='6';fields.max_gross.value='1200';
 await submit();assert.equal(policy.max_quantity,6);assert.equal(fields.max_quantity.value,'6');assert.equal(edit.disabled,false);
 assert.match(status.textContent,/saved.*verified/i);assert.equal(confirmations.length,1);assert.equal(policy.emergency_latched,true);
 fields.max_quantity.value='7';fields.max_gross.value='1300';await submit();assert.equal(policy.max_quantity,7);assert.equal(edit.disabled,false);
 const writes=()=>calls.filter(x=>x.path.endsWith('/limits')).length;
 fields.max_spread_bps.value='';await submit();assert.equal(writes(),2);assert.match(status.textContent,/all four/i);
 fields.max_spread_bps.value='50';fields.max_gross.value='1400';mutateBefore=true;await submit();assert.equal(writes(),2);assert.match(status.textContent,/changed|refresh/i);
 $('quantSafetyRefresh').onclick();await settle();assert.equal(fields.max_gross.value,'9999');assert.equal(edit.disabled,false);
 allow=false;fields.max_gross.value='1500';await submit();assert.equal(writes(),2);assert.match(status.textContent,/cancel/i);
 allow=true;badReply=true;fields.max_gross.value='1600';await submit();assert.equal(writes(),3);
 assert.match(status.textContent,/not confirmed/i);assert.equal(edit.disabled,true);
 $('quantSafetyRefresh').onclick();await settle();assert.equal(fields.max_gross.value,'1600.000000');
 badReadback=true;fields.max_gross.value='1700';await submit();assert.equal(writes(),4);
 assert.match(status.textContent,/not confirmed/i);assert.equal(edit.disabled,true);
 $('quantSafetyRefresh').onclick();await settle();assert.equal(fields.max_gross.value,'7777');
 pick.value=other;pick.onchange();assert.equal(fields.max_quantity.value,'');assert.equal(fields.max_account_gross.value,'');assert.match(status.textContent,/unset|no saved/i);
 owner='other';quantSafety.bind('other');assert.equal(edit.disabled,true);assert.equal(fields.max_gross.value,'');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(["node"],input=fixture+"\n"+js+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

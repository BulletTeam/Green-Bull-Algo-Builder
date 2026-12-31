"""All six normal mobile Profile slots and explicit scoped read-only verification."""
from pathlib import Path
import shutil
import subprocess
import unittest

class QuantBrokerAllSlotsUI(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_each_active_slot_verifies_only_its_selected_account(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        start=src.index(' function verification(account,line,button,n){')
        js=src[start:src.index(' function applyPrefs(',start)]
        fixture=r"""
const assert=require('node:assert/strict');
const elements=new Map();function node(tag,text=''){return {tag,textContent:text,children:[],attrs:{},hidden:false,disabled:false,isConnected:true,setAttribute(k,v){this.attrs[k]=String(v)},append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x}}}
const $=id=>{if(!elements.has(id))elements.set(id,node('div'));return elements.get(id)};
const providers=['dhan','upstox','kotak','groww'],supported=new Set(providers),accountId=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0'),names=['Dhan','Upstox','Kotak Neo','Groww','Reserved 1','Reserved 2'];
const slots=[...providers,null,null].map((provider,i)=>({slot:i+1,provider,display_name:names[i],reserved:provider===null}));
const items=providers.map((provider,i)=>({id:id(i+1),provider,configured:true,account:'PRIVATE'+(i+1)+'ABCD',live_orders_enabled:false}));
const routeFields=['data_account_id','backup_account_id','execution_account_id'],routing={elements:Object.fromEntries(routeFields.map(k=>[k,node('select')]))};
const Option=class{constructor(text,value){this.text=text;this.value=value}};
const masked=x=>x.provider+' · •••• '+x.account.slice(-4);
let profileRev=0,enrollWait=null,profileAccounts=new Map(),brokerWait=null,routeLoads=0,calls=[],enrollFields={},enrollHost={},activeProfile=true;
const session={uid:'owner-fixture',role:'owner'},profileActive=()=>activeProfile,document={hidden:false};
const clearRoute=()=>{brokerWait?.abort();brokerWait=null;profileAccounts.clear();for(const k of routeFields)routing.elements[k].replaceChildren()};
const clearEnrollment=()=>{enrollHost.hidden=true;enrollFields.disabled=true};
const enrollMode=()=>{},loadRoute=async()=>{routeLoads++};
let accepted=true,report={slots,items,self_enrollment_available:true},response=null,pending=null;
const confirm=()=>accepted;
async function api(path,body,signal){calls.push({path,body,signal});if(path==='/api/workspace/brokers')return report;if(path==='/api/workspace/brokers/upstox-intake-status')return {state:'not_run'};if(path==='/api/workspace/brokers/connect')return pending?pending.promise:response;throw Error('unexpected route '+path)}
const flush=async()=>{for(let i=0;i<10;i++)await Promise.resolve()};
function all(n,fn){return [...(fn(n)?[n]:[]),...n.children.flatMap(x=>x?.children?all(x,fn):[])]}

"""
        test=r"""
(async()=>{
 await brokers();await flush();
 const out=$('quantBrokerRows');assert.equal(out.children.length,6);assert.equal(routeLoads,1);assert.equal(calls.filter(c=>c.path.endsWith('/connect')).length,0);
 assert.deepEqual(out.children.map(x=>x.attrs['data-broker-slot']),['1','2','3','4','5','6']);
 for(let i=0;i<6;i++)assert.ok(all(out.children[i],x=>x.textContent.includes(names[i])).length);
 assert.equal(all(out,x=>/PRIVATE/.test(x.textContent)).length,0);
 for(let i=0;i<4;i++){
  let btn=all(out.children[i],x=>x.tag==='button')[0],line=all(out.children[i],x=>x.attrs.role==='status')[0];
  const account=items[i];response={id:account.id,provider:account.provider,account_verified:true,execution_eligible:false,live_orders_enabled:false,status:'connected_read_only'};
  btn.onclick();await flush();assert.equal(line.textContent,'Broker identity verified for read-only use.');assert.equal(btn.disabled,false);assert.deepEqual(calls.at(-1).body,{id:account.id});
  response={...response,provider:'other'};btn.onclick();await flush();assert.equal(line.textContent,'Broker connection could not be verified.');
  response={...response,provider:account.provider,live_orders_enabled:true};btn.onclick();await flush();assert.equal(line.textContent,'Broker connection could not be verified.');
  response={...response,live_orders_enabled:false,account_verified:false,status:'partial_or_unavailable'};btn.onclick();await flush();assert.equal(line.textContent,'Broker identity or session not fully verified.');
 }
 for(let i=4;i<6;i++)assert.equal(all(out.children[i],x=>x.tag==='button').length,0);
 assert.equal(profileAccounts.size,4);
 const btn=all(out.children[0],x=>x.tag==='button')[0];let line=all(out.children[0],x=>x.attrs.role==='status')[0];const count=calls.length;accepted=false;btn.onclick();await flush();assert.equal(calls.length,count);accepted=true;
 let resolve;pending={promise:new Promise(r=>{resolve=r})};btn.onclick();await flush();const captured=calls.at(-1).signal;await brokers();assert.equal(captured.aborted,true);resolve({id:items[0].id,provider:'dhan',account_verified:true,execution_eligible:false,live_orders_enabled:false,status:'connected_read_only'});await flush();assert.equal(line.textContent,'Checking saved connection…');const resetLine=all(out.children[0],x=>x.attrs.role==='status')[0];assert.equal(resetLine.textContent,'Configuration saved · not verified here');
 assert.ok(calls.every(c=>['/api/workspace/brokers','/api/workspace/brokers/upstox-intake-status','/api/workspace/brokers/connect'].includes(c.path)));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(['node'],input=fixture+'\n'+js+'\n'+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

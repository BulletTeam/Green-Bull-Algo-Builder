"""Normal Quant Lab Profile refresh, owner-scoped six-slot registry fixture."""
from pathlib import Path
import shutil
import subprocess
import unittest


class QuantBrokerSlotsUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_actual_profile_refresh_groups_authoritative_slots_without_connecting(self):
        source=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        start=source.index(" async function brokers(){")
        helper=source.find(" function brokerSlotGroups(")
        if helper!=-1:start=helper
        script=source[start:source.index(" function applyPrefs(",start)]
        fixture=r"""
const assert=require('node:assert/strict');
function node(tag,text=''){return {tag,textContent:text,children:[],attrs:{},hidden:false,disabled:false,
 setAttribute(k,v){this.attrs[k]=String(v);},append(...x){this.children.push(...x);},
 replaceChildren(...x){this.children=x;},isConnected:true};}
const elements=new Map(),$=id=>{if(!elements.has(id))elements.set(id,node('div'));return elements.get(id);};
const profileActive=()=>true,session={uid:'own',role:'trader'};
const supported=new Set(['dhan','upstox','kotak','groww']),accountId=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
let profileRev=0,enrollWait=null,profileAccounts=new Map(),routeLoads=0,verified=[],calls=[],enrollFields={},enrollHost={};
const routeFields=['data_account_id','backup_account_id','execution_account_id'],routing={elements:Object.fromEntries(routeFields.map(k=>[k,node('select')]))};
const Option=class{constructor(text,value){this.text=text;this.value=value;}};
const masked=x=>x.provider+' •••• '+x.account.slice(-4);
const clearRoute=()=>{profileAccounts.clear();for(const k of routeFields)routing.elements[k].replaceChildren();};
const clearEnrollment=()=>{enrollHost.hidden=true;enrollFields.disabled=true;};
const enrollMode=()=>{},loadRoute=async()=>{routeLoads++;};
const verification=(x,line,button,n)=>verified.push([x.id,n]);
const slots=['dhan','upstox','kotak','groww',null,null].map((provider,i)=>({slot:i+1,provider,
 display_name:['Dhan','Upstox','Kotak Neo','Groww','Reserved 1','Reserved 2'][i],reserved:provider===null}));
const make=(n,provider,configured)=>({id:id(n),provider,configured,account:'PRIVATE'+n+'XYZ123',live_orders_enabled:false});
const items=[make(1,'kotak',true),make(2,'dhan',false),make(3,'kotak',false)];
let report={slots,items,self_enrollment_available:true};
const api=async(path)=>{calls.push(path);assert.equal(path,'/api/workspace/brokers');return report;};
function all(n,fn){return [ ...(fn(n)?[n]:[]),...n.children.flatMap(x=>x?.children?all(x,fn):[])];}
"""
        test=r"""
(async()=>{
 await brokers();
 const out=$('quantBrokerRows'),status=$('quantBrokerStatus');
 assert.equal(out.children.length,6,'normal Profile refresh must display six server slots even if not all enrolled');
 assert.deepEqual(out.children.map(x=>x.attrs['data-broker-slot']),['1','2','3','4','5','6']);
 for(let i=0;i<6;i++)assert.ok(all(out.children[i],x=>x.textContent.includes(slots[i].display_name)).length);
 assert.equal(all(out.children[0],x=>x.tag==='button').length,0);
 const checks=all(out.children[2],x=>x.tag==='button');assert.equal(checks.length,1);
 for(const i of [1,3])assert.ok(all(out.children[i],x=>/no saved account/i.test(x.textContent)).length);
 for(const i of [4,5]){
   assert.ok(all(out.children[i],x=>/reserved/i.test(x.textContent)).length);
   assert.equal(all(out.children[i],x=>x.tag==='button').length,0);
 }
 assert.ok(all(out,x=>/PRIVATE/.test(x.textContent)).length===0,'no full broker account identifiers');
 assert.equal(verified.length,0,'no automatic provider verification');
 checks[0].onclick();assert.deepEqual(verified,[[id(1),profileRev]]);
 assert.deepEqual([...profileAccounts.keys()].sort(),items.map(x=>x.id).sort());
 assert.equal(routeLoads,1);
 for(const k of routeFields)assert.equal(routing.elements[k].children.length,3);
 assert.match(status.textContent,/Status only/);
 for(const bad of [
  {...report,slots:slots.slice(0,5)},
  {...report,slots:slots.map((x,i)=>i===1?{...x,provider:'dhan'}:x)},
  {...report,slots:slots.map((x,i)=>i===4?{...x,reserved:false}:x)},
  {...report,items:[make(4,'unknown',true)]}
 ]){
   report=bad;await brokers();
   assert.equal(out.children.length,0);assert.equal(profileAccounts.size,0);
   assert.match(status.textContent,/unavailable/i);assert.equal(enrollFields.disabled,true);
 }
 assert.equal(routeLoads,1);
 // Existing assigned legacy account stays owner-visible and route-readable
 // without being mistaken for an active/reserved slot or a verify action.
 report={slots,items:[make(5,'angel',true)],self_enrollment_available:true};await brokers();
 assert.equal(out.children.filter(x=>x.attrs['data-broker-slot']).length,6);
 const legacy=out.children.find(x=>x.attrs['data-broker-legacy']==='true');
 assert.ok(legacy);assert.ok(all(legacy,x=>/Unsupported provider/.test(x.textContent)).length);
 assert.equal(all(legacy,x=>x.tag==='button').length,0);
 assert.deepEqual([...profileAccounts.keys()],[id(5)]);
 for(const k of routeFields)assert.match(routing.elements[k].children[0].text,/Unsupported/);
 assert.equal(routeLoads,2);assert.ok(calls.every(p=>p==='/api/workspace/brokers'));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        result=subprocess.run(["node"],input=fixture+script+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

import shutil
import subprocess
from pathlib import Path
from unittest import TestCase,skipUnless

class BuilderShellStateTests(TestCase):
    @skipUnless(shutil.which("node"),"JavaScript runtime required")
    def test_universe_single_flight_scope_and_explicit_notification_read(self):
        source=Path(__file__).resolve().parent.parent/"builder/ui/js/76_shell.js"
        script=r"""
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const nodes=new Map(),calls=[],idle=[];function el(id){if(!nodes.has(id))nodes.set(id,{hidden:true,children:[],setAttribute(){},replaceChildren(...x){this.children=x},append(...x){this.children.push(...x)}});return nodes.get(id);}
let resolveUniverse,universeCalls=0;
const c={META:{},UNI_CACHE:null,PROF:{active:'a'},window:{},$:el,AbortController,setTimeout,clearTimeout,
 navigator:{onLine:true,connection:{saveData:false}},document:{hidden:false},innerWidth:500,innerHeight:700,
 requestIdleCallback:cb=>{idle.push(cb);return idle.length;},
 h:(tag,attrs,...children)=>({tag,attrs,children}),gbUIState:(state,detail)=>({state,detail}),gbFailureState:()=> 'error',
 api:async(path,body)=>{calls.push({path,body});return {items:[],unread:0}}};
vm.createContext(c);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);
c.gbReadStoredCatalog=()=>{universeCalls++;return new Promise(r=>resolveUniverse=r)};
(async()=>{
 const a=c.gbShellUniverse(),b=c.gbShellUniverse();assert.equal(a,b);await Promise.resolve();assert.equal(universeCalls,1);
 resolveUniverse({items:[{sym:'TCS'},{sym:'TCS'}]});assert.deepEqual(Array.from(await a),['TCS']);assert.deepEqual(Array.from(await c.gbShellUniverse()),['TCS']);
 c.META={};const fresh=c.gbShellUniverse();await Promise.resolve();assert.equal(universeCalls,2);resolveUniverse({items:[{sym:'INFY'}]});assert.deepEqual(Array.from(await fresh),['INFY']);
 assert.equal(Object.isFrozen(c.UNI_CACHE),true);
 c.META={};const old=c.gbShellUniverse();await Promise.resolve();const stale=resolveUniverse;
 c.PROF.active='b';const newScope=c.gbShellUniverse();await Promise.resolve();const next=resolveUniverse;
 stale({items:[{sym:'OLD_ONLY'}]});await assert.rejects(old,/stale_revision/);
 next({items:[{sym:'NEW_ONLY'}]});assert.deepEqual(Array.from(await newScope),['NEW_ONLY']);
 vm.runInContext('gbUniverseCache.expires=Date.now()-1',c);c.gbSyncUniverseScope();assert.equal(c.UNI_CACHE,null);
 const control={isConnected:true,getClientRects:()=>[{}],getBoundingClientRect:()=>({left:1,top:1,right:40,bottom:40,width:39,height:39})};
 c.navigator.connection.saveData=true;c.gbQueueCatalogWarm('mchart',control);assert.equal(idle.length,0);
 c.navigator.connection.saveData=false;c.gbQueueCatalogWarm('pf',control);assert.equal(idle.length,0);
 c.gbQueueCatalogWarm('mchart',control);c.gbQueueCatalogWarm('fund',control);assert.equal(idle.length,1);
 idle.shift()();await Promise.resolve();resolveUniverse({items:new Array(10001).fill({sym:'TOO_MANY'})});
 await assert.rejects(c.gbShellUniverse(),/market_service_unavailable/);assert.equal(c.UNI_CACHE,null);

 c.toggleBell();await c.pollBell();assert.ok(calls.every(x=>x.path==='/api/alerts/events?limit=8'));assert.equal(el('#bellpn').hidden,false);
 c.PROF.active='c';assert.equal(c.gbBellCurrent().unread,null);assert.equal(c.gbBellCurrent().state,'unavailable');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-e",script,str(source)],check=True,timeout=15)

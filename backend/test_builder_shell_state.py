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
const nodes=new Map(),calls=[];function el(id){if(!nodes.has(id))nodes.set(id,{hidden:true,children:[],setAttribute(){},replaceChildren(...x){this.children=x},append(...x){this.children.push(...x)}});return nodes.get(id);}
let resolveUniverse,universeCalls=0;
const c={META:{},UNI_CACHE:null,PROF:{active:'a'},window:{},$:el,
 h:(tag,attrs,...children)=>({tag,attrs,children}),gbUIState:(state,detail)=>({state,detail}),gbFailureState:()=> 'error',
 mk:()=>{universeCalls++;return new Promise(r=>resolveUniverse=r)},api:async(path,body)=>{calls.push({path,body});return {items:[],unread:0}}};
vm.createContext(c);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);
(async()=>{
 const a=c.gbShellUniverse(),b=c.gbShellUniverse();assert.equal(a,b);await Promise.resolve();assert.equal(universeCalls,1);
 resolveUniverse({items:[{sym:'TCS'},{sym:'TCS'}]});assert.deepEqual(Array.from(await a),['TCS']);assert.deepEqual(Array.from(await c.gbShellUniverse()),['TCS']);
 c.META={};const fresh=c.gbShellUniverse();await Promise.resolve();assert.equal(universeCalls,2);resolveUniverse({items:[{sym:'INFY'}]});assert.deepEqual(Array.from(await fresh),['INFY']);
 c.toggleBell();await c.pollBell();assert.ok(calls.every(x=>x.path==='/api/alerts/events?limit=8'));assert.equal(el('#bellpn').hidden,false);
 c.PROF.active='b';assert.equal(c.gbBellCurrent().unread,null);assert.equal(c.gbBellCurrent().state,'unavailable');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-e",script,str(source)],check=True,timeout=15)

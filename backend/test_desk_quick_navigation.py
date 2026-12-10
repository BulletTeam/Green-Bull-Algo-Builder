import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.quick_nav import JS

class DeskQuickNavigationTests(TestCase):
    @skipUnless(shutil.which("node"),"JavaScript runtime required")
    def test_role_changes_and_context_fence_shortcuts(self):
        script=r"""
const assert=require('node:assert/strict'),vm=require('node:vm');
const elements=new Map();
function el(id){if(!elements.has(id))elements.set(id,{id,hidden:false,isConnected:true,dataset:{},children:[],classList:{contains:()=>false},
 append(b){this.children.push(b)},replaceChildren(){this.children.forEach(b=>b.isConnected=false);this.children=[]},
 setAttribute(){},getClientRects(){return this.hidden?[]:[{}]},getBoundingClientRect(){return {top:0,bottom:20}},
 addEventListener(){},scrollIntoView(){}});return elements.get(id)}
const context={epoch:1,instrumentSelection:null,$:el,node:()=>({isConnected:true,dataset:{},setAttribute(){}}),
 window:{addEventListener(){}},requestAnimationFrame:()=>1,MutationObserver:class{observe(){}},
 openGB(){},resetGB(){},showInstrumentPage(){},backToWorkspace(){}};
el('admin').hidden=true;vm.createContext(context);vm.runInContext(process.argv[1],context);
const targets=()=>el('deskQuickActions').children.map(x=>x.dataset.quickTarget);
context.deskQuickRender('deskBrokers');assert.equal(targets().length,5);assert.ok(!targets().includes('admin'));
el('admin').hidden=false;context.deskQuickRender('deskBrokers');assert.equal(targets().length,5);assert.ok(targets().includes('admin'));
const stale=el('deskQuickActions').children.find(b=>b.dataset.quickTarget==='admin');
el('admin').hidden=true;context.deskQuickRender('deskBrokers');assert.ok(!targets().includes('admin'));assert.equal(stale.isConnected,false);
context.deskQuickRender('gbPanel');assert.ok(!targets().includes('instrumentAdvanced'));
context.instrumentSelection={id:'fixture'};context.deskQuickRender('gbPanel');assert.ok(targets().includes('instrumentAdvanced'));
el('workspace').hidden=true;context.deskQuickRender('gbPanel');assert.equal(targets().length,0);assert.equal(el('deskQuick').hidden,true);
"""
        subprocess.run(["node","-e",script,JS],check=True,timeout=15)

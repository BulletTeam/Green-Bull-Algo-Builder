import shutil
import subprocess
from pathlib import Path
from unittest import TestCase,skipUnless

class BuilderUIStateTests(TestCase):
    @skipUnless(shutil.which("node"),"JavaScript runtime required")
    def test_explicit_states_and_text_only_evidence(self):
        source=Path(__file__).resolve().parent.parent/"builder/ui/js/00_core.js"
        script=r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const context={};vm.createContext(context);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),context);
context.h=(tag,attrs,...children)=>({tag,attrs,children,append(...x){this.children.push(...x)}});
for(const state of ['loading','empty','stale','unauthorized','partial','error','unavailable']){
 const node=context.gbUIState(state,'fixture');
 assert.equal(node.attrs['data-state'],state);
 assert.equal(node.attrs['aria-busy'],state==='loading'?'true':'false');
}
const unavailable=context.gbUIState('unknown','',{source:'<unsafe>',evidence:'fixture'});
assert.equal(unavailable.attrs['data-state'],'unavailable');
assert.equal(unavailable.children[1].children[0],'Source: <unsafe>');
assert.equal(unavailable.children[1].attrs.html,undefined);
assert.equal(context.gbFailureState({status:403}),'unauthorized');
assert.equal(context.gbFailureState({code:'stale_revision'}),'stale');
assert.equal(context.gbFailureState({status:503}),'unavailable');
assert.equal(context.gbFailureState(new Error('network failed')),'error');
let retried=0;const error=context.gbUIState('error','',{retry:()=>retried++});
error.children.at(-1).attrs.on.click();assert.equal(retried,1);
"""
        subprocess.run(["node","-e",script,str(source)],check=True,timeout=15)

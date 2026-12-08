"""Execute the real workspace handlers against deterministic delayed UI responses."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.lab_dock import JS as DOCK
from gb_backend.web.desk.lab_tools import JS as TOOLS


def between(source,start,end):
    return source[source.index(start):source.index(end,source.index(start))]


@skipUnless(shutil.which("node"),"Node unavailable")
class WorkspacePersistenceTests(TestCase):
    def run_js(self,source):
        result=subprocess.run(["node","-"],input=source,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_workspace_save_excludes_restore_and_project_writes_during_rerender(self):
        busy=between(DOCK,"const dockPersistenceBusy=", "\n")
        controls=between(DOCK,"function dockProjectControls()","async function dockListProjects()")
        handlers=between(DOCK,"$('dockSave').onclick=async()=>","function dockResetRevisions()")
        self.run_js("""
const assert=require('node:assert/strict');
let epoch=1,dockPersist=0,dockMutation=0,dockVersion=2,dockLayoutBusy=false,dockProjectBusy=false;
let dockState={active:'a',labs:[]},dockProject={project_id:'p'},calls=0,finish;
const elements=new Map();
const $=id=>{if(!elements.has(id))elements.set(id,{disabled:false,value:'p',textContent:''});return elements.get(id);};
function dockRevisionControls(){}
function api(path,body){calls++;assert.equal(path,'/api/workspace/labs/save');assert.equal(body.revision,2);return new Promise(resolve=>finish=resolve);}
""" + busy + "\n" + controls + handlers + """
(async()=>{
 dockProjectControls();
 const pending=$('dockSave').onclick();
 assert.equal(calls,1);
 dockMutation++;dockProjectControls();
 for(const id of ['dockSave','dockLoad','dockSaveAs','dockUpdateProject','dockOpenProject'])
  assert.equal($(id).disabled,true,id);
 await $('dockSave').onclick();await $('dockLoad').onclick();
 assert.equal(calls,1);
 finish({revision:3});await pending;
 assert.equal(dockVersion,3);
 assert.match($('dockStatus').textContent,/local edits not saved/);
 assert.equal($('dockSave').disabled,false);
 dockProjectBusy=true;dockProjectControls();
 await $('dockSave').onclick();assert.equal(calls,1);
})().catch(error=>{console.error(error);process.exitCode=1;});
""")

    def test_model_commit_cannot_apply_superseded_or_execution_eligible_response(self):
        handler=between(TOOLS,"function dockOptionMaster(host,l)","function dockModelCurve(")
        self.run_js("""
const assert=require('node:assert/strict');
let epoch=1,dockSelectionRequest=0,dockModelCache=null,finish,changes=0;
const fields={},buttons={};
function node(tag,text){return {textContent:text,isConnected:true,children:[],append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;},setAttribute(){}};}
function dockField(label,type,value){const field=node('input','');field.value=String(value);fields[label]=field;return [node('label',label),field];}
function dockChoice(label,choices,value){return dockField(label,'select',value);}
function dockButton(label,fn){buttons[label]=fn;return node('button',label);}
function dockChange(){changes++;}
function api(path,body){assert.equal(path,'/api/workspace/labs/options/model');return new Promise(resolve=>finish=resolve);}
""" + handler + """
(async()=>{
 const original={underlying:'NIFTY',spot:'26000',valuation_day:'2026-12-01',rate_pct:'7',legs:[]};
 const l={draft:structuredClone(original)};
 dockOptionMaster(node('div',''),l);
 const apply=buttons['Apply model assumptions'];
 let pending=apply();
 fields['Assumed spot'].value='26100';fields['Assumed spot'].oninput();
 finish({model_only:true,execution_eligible:false,quotes_available:false});await pending;
 assert.deepEqual(l.draft,original);assert.equal(changes,0);assert.equal(dockModelCache,null);
 pending=apply();finish({model_only:true,execution_eligible:true,quotes_available:false});await pending;
 assert.deepEqual(l.draft,original);assert.equal(changes,0);
 pending=apply();finish({model_only:true,execution_eligible:false,quotes_available:false});await pending;
 assert.equal(l.draft.spot,'26100');assert.equal(changes,1);
})().catch(error=>{console.error(error);process.exitCode=1;});
""")

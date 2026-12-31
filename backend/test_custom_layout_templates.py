"""Exact revision layout-only template UI logic; no provider or storage calls."""
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless

from gb_backend.web.desk.lab_shape_templates import JS

HARNESS = r'''
const assert=require('node:assert/strict');
const elements=new Map();
function $(id){if(!elements.has(id))elements.set(id,{value:'',textContent:'',disabled:false,options:[],
 replaceChildren(...items){this.options=items;this.value=items[0]?.value||'';}});return elements.get(id);}
class Option{constructor(text,value){this.text=text;this.value=value;}}
const DOCK_TOOLS={notes:['Note',['stock','options']],chart:['Chart',['stock']],sheet:['Sheet',['stock']]};
let epoch=1,dockMutation=0,dockFocus='keep',dockProject={project_id:'own-project',revision:3},dockRevisionProject='own-project';
let dockProjectItems=[{project_id:'own-project',revision:3},{project_id:'second-project',revision:4}];
let dockState={active:'target',project_meta:{tags:['preserve']},labs:[{id:'target',kind:'stock',members:[{symbol:'TARGET'}],
 strategy:'TARGET-STRATEGY',panels:[{id:'old',tool:'notes',wide:false,note:'TARGET-NOTE'}],groups:[{id:'target-group'}]}]};
const dockCurrent=()=>dockState.labs.find(l=>l.id===dockState.active);
const requests=[];let saved=0,changes=0,sequence=0,answer;
const dockPersistenceBusy=()=>false;
const dockId=()=> 'fresh-'+(++sequence);
function dockStopAutosave(){saved++;}
function dockChange(){dockMutation++;changes++;}
async function api(path,body){requests.push({path,body});return await answer(body);}
$('dockProjects').value='own-project';$('dockRevisions').value='2';
const sourceLayout={active:'source-lab',labs:[{id:'source-lab',kind:'stock',name:'SOURCE-LAB-NAME',
 members:[{symbol:'PRIVATE-SYMBOL'}],strategy:'PRIVATE-STRATEGY',panels:[
 {id:'private-id',tool:'notes',wide:true,collapsed:true,height:'tall',note:'PRIVATE-NOTE',notebook:{title:'PRIVATE-NOTEBOOK'}},
 {id:'private-sheet',tool:'sheet',wide:false,note:'',cells:{A1:'PRIVATE-CELL'},sheet_pins:['PRIVATE-PIN'],context:{members:['PRIVATE-CONTEXT']}}]},
 {id:'different',kind:'options',panels:[{id:'different-note',tool:'notes',wide:false,note:'OTHER'}]}],
 project_meta:{tags:['PRIVATE-TAG']}};
const reply=body=>({project_id:body.project_id,revision:body.revision,layout:sourceLayout});
answer=reply;
'''
CASES = r'''
(async()=>{
 dockShapeControls();
 assert.equal($('dockShapeLatest').disabled,false);
 await dockShapeRead('latest');
 assert.deepEqual(requests[0],{path:'/api/workspace/labs/projects/revision',body:{project_id:'own-project',revision:3}});
 assert.equal($('dockShapeApply').disabled,false);
 const preview=JSON.stringify(dockShapePreview);
 assert(!preview.includes('PRIVATE')&&!preview.includes('private-id')&&!preview.includes('SOURCE-LAB-NAME'));
 assert.equal(dockShapePreview.choices.length,1);
 assert.deepEqual(dockShapePreview.choices[0].panels,[{tool:'notes',wide:true,collapsed:true,height:'tall'},{tool:'sheet',wide:false}]);
 const old=dockCurrent().panels[0],members=dockCurrent().members,meta=dockState.project_meta;
 dockShapeApply();
 assert.equal(saved,1);assert.equal(changes,1);
 assert.equal(dockCurrent().panels[0],old);assert.equal(dockCurrent().members,members);assert.equal(dockState.project_meta,meta);
 assert.equal(dockCurrent().strategy,'TARGET-STRATEGY');
 assert.deepEqual(dockCurrent().panels.slice(1),[
  {id:'fresh-1',tool:'notes',wide:true,collapsed:true,height:'tall',note:''},
  {id:'fresh-2',tool:'sheet',wide:false,note:''}]);
 assert.equal(requests.length,1);assert.equal(dockShapePreview,null);
 assert.equal(sourceLayout.labs[0].panels[0].note,'PRIVATE-NOTE');

 // Archived revision is requested explicitly rather than the listed latest revision.
 await dockShapeRead('revision');
 assert.deepEqual(requests.at(-1).body,{project_id:'own-project',revision:2});
 assert(dockShapePreview);
 $('dockRevisions').value='3';
 dockShapeApply();
 assert.equal(changes,1);assert.equal(dockShapePreview,null);

 // Mismatched owner-project/revision receipts do not create any preview.
 answer=body=>({...reply(body),project_id:'foreign-project'});
 await dockShapeRead('latest');assert.equal(dockShapePreview,null);
 assert.match($('dockShapeStatus').textContent,/scope mismatch/);
 answer=body=>({...reply(body),revision:body.revision+1});
 await dockShapeRead('latest');assert.equal(dockShapePreview,null);
 answer=reply;

 // Mutated workspace during async preview cannot inherit the old response.
 let finish;answer=body=>new Promise(resolve=>{finish=()=>resolve(reply(body));});
 const pending=dockShapeRead('latest');dockMutation++;finish();await pending;
 assert.equal(dockShapePreview,null);assert.match($('dockShapeStatus').textContent,/nothing copied/);
 assert.equal(changes,1);answer=reply;

 // A source selection change during the request is also fenced.
 answer=body=>new Promise(resolve=>{finish=()=>resolve(reply(body));});
 const stale=dockShapeRead('latest');$('dockProjects').value='second-project';finish();await stale;
 assert.equal(dockShapePreview,null);answer=reply;
 $('dockProjects').value='own-project';

 // Capacity and invalid tool/geometry rules reject all rather than copying a subset.
 while(dockCurrent().panels.length<7)dockCurrent().panels.push({id:'extra-'+dockCurrent().panels.length,tool:'notes',wide:false,note:''});
 dockMutation++;
 await dockShapeRead('latest');assert.equal($('dockShapeApply').disabled,true);
 dockShapeApply();assert.equal(dockCurrent().panels.length,7);assert.equal(changes,1);
 assert.throws(()=>dockShapeChoices({labs:[{kind:'stock',panels:[{tool:'__proto__',wide:true}]}]},'stock',DOCK_TOOLS),/Invalid template panel/);
 assert.throws(()=>dockShapeChoices({labs:[{kind:'stock',panels:[{tool:'notes',wide:true,height:'malformed'}]}]},'stock',DOCK_TOOLS),/Invalid template panel/);
 const existing=[{id:'existing'}];const shape=[{tool:'notes',wide:false}];
 assert.throws(()=>dockShapeNewPanels(existing,shape,'stock',DOCK_TOOLS,()=> 'existing',[]),/identity collision/);
 assert.equal(existing.length,1);
 dockShapeReset();assert.equal($('dockShapeApply').disabled,true);assert.equal($('dockShapeDescription').textContent,'');
 console.log('exact template shape, preservation, scope fences and bounds PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class CustomLayoutTemplateTests(TestCase):
    @skipUnless(which("node"), "Node is required for UI logic regression")
    def test_exact_revision_shape_and_scope(self):
        result=run(["node","-e",HARNESS+JS+CASES],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("PASS",result.stdout)

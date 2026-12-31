"""Actual Builder quick Backtest private-copy selection and receipt fencing."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class BuilderPrivateBacktestCopyTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for actual Builder handler test")
    def test_explicit_private_backtest_copy_keeps_original_and_draft(self):
        source = Path(__file__).parent / "gb_backend/web/desk/routes.py"
        tree = ast.parse(source.read_text())
        scripts = {target.id: ast.literal_eval(item.value) for item in tree.body
                   if isinstance(item, ast.Assign) for target in item.targets
                   if isinstance(target, ast.Name) and target.id in ("_BUILDER_APP", "_QUANT_BUILDER_HOST")}
        editor = scripts["_BUILDER_APP"]
        start = editor.index("function backtestCopySettingsEqual")
        end = editor.index("async function loadSavedRevision", start)
        host = scripts["_QUANT_BUILDER_HOST"]
        begin = host.index("function showBacktestCopyOffer")
        end_host = host.index("let resultRevision=", begin)
        handlers = editor[start:end] + "\nfunction bindQuick(){\n" + host[begin:end_host] + "\n}\n"
        scenario = r"""
const assert=require('node:assert/strict');
const originalId='11111111-1111-4111-8111-111111111111',copyId='22222222-2222-4222-8222-222222222222';
const hash='a'.repeat(64),copyHash='b'.repeat(64);
let S,user,epoch,scopeRevision,builderScope,managedBuilder=true,gbChatPage,editor,items,busy,dirty,savedRevision;
let label,instrument,library,copyLegs,panel,quickBacktest,toast,confirmAnswer,confirmations,requests,records,mode,gate,checkGate,checks,opened,offer,cancelOffer,offerListener;
const actions={querySelector:tag=>tag==='details'?panel:null,
 addEventListener:(type,listener)=>{assert.equal(type,'gb-private-backtest-copy-offer');offerListener=listener;},
 dispatchEvent:event=>{assert.equal(event.type,'gb-private-backtest-copy-offer');offerListener();},
 replaceChildren:(...children)=>{panel=null;offer=children.find(x=>x.text==='Create private Backtest copy')||null;cancelOffer=children.find(x=>x.text==='Cancel')||null;},
 contains:node=>node===offer||node===cancelOffer,scrollIntoView(){}};
const document={querySelectorAll:()=>[]};
function h(tag,props,text){return {tag,text,onclick:props?.on?.click,focus(){}};}
function node(tag,text){return h(tag,{},text);}
const original={strategy_id:originalId,source_id:originalId,snapshot_hash:hash,name:'Original',instrument:'BN',is_public:false,
 settings:{general:{capital:100},ind:{},cases:[{entry:[{l:'old'}],exit:[]}]}};
const clone=x=>JSON.parse(JSON.stringify(x));
const initial=()=>({general:{capital:200,tf:1},ind:{},cases:[{entry:[{l:'new'}],exit:[]}]});
function setup(){
 S=initial();user={uid:'owner',username:'Alice'};epoch=1;scopeRevision=2;builderScope='owner';gbChatPage='quant-builder';
 editor={hidden:false};items=new Map([[originalId,clone(original)]]);busy=false;dirty=true;savedRevision=null;
 label={value:'Original',focus(){}};instrument={value:'BN'};library={value:originalId};copyLegs={disabled:false};
 panel=null;offer=null;cancelOffer=null;offerListener=null;quickBacktest={};toast='';confirmAnswer=true;confirmations=[];requests=[];records=new Map([[originalId,clone(original)]]);
 mode='ok';gate=null;checkGate=null;checks=0;opened=0;
 bindQuick();
}
function toastMsg(t){toast=t;}
function confirm(t){confirmations.push(t);return confirmAnswer;}
function setBuilderBusy(value){busy=value;}
function conditionGroupSummary(){return {error:false};}
async function check(){checks++;if(checkGate){const pending=checkGate;checkGate=null;await pending.promise;}return user;}
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {resolve,promise};};
function showSavedActions(r){
 savedRevision=r;offer=null;cancelOffer=null;
 let state=false;
 panel={get open(){return state;},set open(value){if(value&&!state)opened++;state=value;},
 querySelector:()=>({focus(){}}),scrollIntoView(){}};
}
async function refreshLibrary(){items=new Map(records);}
async function api(path,body){
 requests.push({path,body:clone(body)});
 if(path==='/api/workspace/strategies/save'){
  assert.equal(body.principal_uid,'owner');
  assert.ok(!Object.hasOwn(body,'strategy_id'),'create-only endpoint must not receive original strategy ID');
  if(gate){const pending=gate;gate=null;await pending.promise;}
  if(mode==='ambiguous')throw Error('Save response lost');
  const r={strategy_id:copyId,source_id:copyId,snapshot_hash:copyHash,name:body.name,instrument:body.instrument,is_public:false};
  records.set(copyId,{...r,settings:clone(body.settings)});
  if(mode==='original')return {...r,strategy_id:originalId,source_id:originalId};
  if(mode==='badHash')return {...r,snapshot_hash:'INVALID'};
  if(mode==='public')return {...r,is_public:true};
  return r;
 }
 if(path==='/api/workspace/strategies/export'){
  assert.deepEqual(body,{strategy_id:copyId});
  const r=clone(records.get(copyId));
  if(mode==='badSettings')r.settings.general.capital=999;
  if(mode==='badRevision')r.snapshot_hash='c'.repeat(64);
  if(mode==='badSource')r.source_id=originalId;
  // PostgreSQL JSONB key ordering is not the working draft insertion order.
  r.settings={cases:r.settings.cases,ind:r.settings.ind,general:r.settings.general};
  if(mode==='staleExport'&&gate){const pending=gate;gate=null;await pending.promise;}
  return r;
 }
 throw Error('Unexpected API call: '+path);
}
const flush=async()=>{for(let i=0;i<8;i++)await Promise.resolve();};
function paths(){return requests.map(x=>x.path);}
function chooseCopy(){quickBacktest.onclick();assert.ok(offer,'explicit private copy offer missing');return offer.onclick();}
function noOriginalMutation(){assert.deepEqual(records.get(originalId),original);}
(async()=>{
 setup();quickBacktest.onclick();
 assert.equal(requests.length,0);assert.equal(opened,0);assert.equal(confirmations.length,0);
 assert.ok(offer);assert.match(toast,/ড্রাফটটা সেভ করো/);
 cancelOffer.onclick();assert.equal(offer,null);assert.match(toast,/No Backtest copy created/);
 assert.equal(requests.length,0);
 setup();confirmAnswer=false;await chooseCopy();
 assert.equal(requests.length,0);assert.equal(opened,0);assert.match(toast,/No Backtest copy created/);
 assert.match(confirmations[0],/original saved strategy and the current draft are unchanged/);
 setup();const working=clone(S);quickBacktest.onclick();const button=offer;
 const first=button.onclick(),duplicate=button.onclick();
 await Promise.all([first,duplicate]);
 assert.deepEqual(paths(),['/api/workspace/strategies/save','/api/workspace/strategies/export']);
 assert.equal(confirmations.length,1);assert.equal(opened,1);assert.equal(dirty,false);
 assert.equal(savedRevision.strategy_id,copyId);assert.equal(savedRevision.snapshot_hash,copyHash);
 assert.deepEqual(S,working);assert.equal(label.value,'Original');noOriginalMutation();
 assert.deepEqual(records.get(copyId).settings,working);assert.equal(records.get(copyId).name,'Original · Backtest copy');
 assert.equal(records.get(copyId).is_public,false);
 await quickBacktest.onclick();assert.equal(requests.length,2);assert.equal(opened,1);
 for(const bad of ['original','badHash','public','badSettings','badRevision','badSource']){
  setup();mode=bad;await chooseCopy();
  assert.equal(opened,0);assert.equal(dirty,true);assert.equal(savedRevision,null);noOriginalMutation();
  assert.match(toast,/Check Library before retrying/);
  assert.equal(requests.length,['original','badHash','public'].includes(bad)?1:2);
 }
 setup();mode='ambiguous';await chooseCopy();
 assert.equal(opened,0);assert.equal(requests.length,1);assert.match(toast,/copy may already be saved/);noOriginalMutation();
 setup();checkGate=deferred();const before=checkGate,preflight=chooseCopy();scopeRevision++;
 before.resolve();await preflight;assert.equal(requests.length,0);assert.equal(opened,0);
 setup();gate=deferred();const saveWait=gate,draftChanged=chooseCopy();await flush();
 assert.equal(requests.length,1);S.general.capital=300;saveWait.resolve();await draftChanged;
 assert.equal(requests.length,1);assert.equal(opened,0);assert.equal(dirty,true);noOriginalMutation();
 setup();mode='staleExport';
 // Gate export by creating a gate after the save starts (save itself resolves immediately).
 const exportWait=deferred();
 const stale=chooseCopy();
 await Promise.resolve(); // check() resumes and starts save
 gate=exportWait;
 await flush();assert.equal(requests.length,2);
 const beforeChecks=checks;scopeRevision++;builderScope='other';user={uid:'other',username:'Other'};
 exportWait.resolve();await stale;
 assert.equal(opened,0);assert.equal(savedRevision,null);assert.equal(checks,beforeChecks);noOriginalMutation();
 setup();await sendToSecureLibrary();
 assert.equal(records.get(copyId).name,'Original');assert.deepEqual(paths(),['/api/workspace/strategies/save']);
 assert.equal(opened,0);noOriginalMutation();
 console.log('Private Backtest copy exact save/export, original immutability, cancellation and stale intent PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handlers + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

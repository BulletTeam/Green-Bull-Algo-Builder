"""Phone blind research controls: deterministic local fake receipts only."""
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless

from gb_backend.web.desk.phone_blind import JS
from gb_backend.web.desk_gb_ai import PROMPT_JS

HARNESS = r'''
const assert=require('node:assert/strict');
const elements=new Map();
const gbChatEl=id=>{if(!elements.has(id))elements.set(id,{hidden:false,open:false,value:'',textContent:'',disabled:false});return elements.get(id);};
let managedBuilder=true,owner='owner-a',epoch=2,scopeRevision=3;
const gbChatOwner=()=>owner,gbChatPanel=gbChatEl('gbPanel');
const requests=[];let answer;
async function api(path,body){requests.push({path,body});return await answer(path,body);}
const LOCK='2025-01-02',REVEAL='2025-01-06';
const member={exchange:'NSE',symbol:'RELIANCE'},receipt='12345678-1234-1234-1234-123456789abc';
const baselineDigest='a'.repeat(64),laterDigest='b'.repeat(64);
const baseClose='9007199254740993.000000000000000001',laterClose='9007199254740993.000000000000000002';
function reply(day,extra={}){
 return {task:'research',brand:'GB AI',mode:'deterministic_read_only',model_connected:false,voice_enabled:false,
 live:false,execution_eligible:false,instrument:member,through_day:day,as_of:day,source:'stored_yahoo_daily',
 receipt_id:receipt,evidence_sha256:day===LOCK?baselineDigest:laterDigest,
 evidence:[{label:'Stored close',value:day===LOCK?baseClose:laterClose}],
 rule_analysis:{as_of:day,signal:'cash'},...extra};
}
const validAnswer=(path,body)=>path.endsWith('blind-lock')?
 reply(body.through_day,{blind_calibration:{version:'blind_prior_signed_return_frequency_v1',cutoff:LOCK,
 baseline_sha256:baselineDigest,training_count:20,state:'ready'}}):
 reply(body.through_day,{baseline_sha256:baselineDigest});
answer=validAnswer;
'''
CASES = r'''
(async()=>{
 assert.equal(gbPhoneBlindCompleted('2025-02-30'),false);
 assert.equal(gbPhoneBlindCompleted(gbPhoneBlindToday()),false);
 assert.equal(gbPhoneBlindCompleted('2025-01-02'),true);
 assert.equal(gbPhoneBlindWindow(LOCK,'2025-04-02'),true);
 assert.equal(gbPhoneBlindWindow(LOCK,'2025-04-03'),false);
 assert.equal(gbPhoneBlindWindow(LOCK,LOCK),false);
 assert.deepEqual(gbPhoneBlindMember('nse:reliance'),member);
 assert.equal(gbPhoneBlindMember('RELIANCE'),null);
 assert.equal(gbPhoneBlindMember('NSE:RELIANCE?'),null);
 const b=gbPhoneBlindEvidence(reply(LOCK),member,LOCK);
 assert.equal(gbPhoneBlindRevealEvidence(reply(REVEAL,{baseline_sha256:baselineDigest}),b,REVEAL).direction,'higher');
 for(const bad of [
  {live:true},{execution_eligible:true},{instrument:{exchange:'BSE',symbol:'RELIANCE'}},
  {as_of:'2025-01-03'},{through_day:'2025-01-03'},{receipt_id:'not-a-receipt'},
  {evidence_sha256:'missing'},{evidence:[{label:'Stored close',value:'0'}]},
  {evidence:[{label:'Stored close',value:'1'},{label:'Stored close',value:'1'}]},
  {rule_analysis:{signal:'long',as_of:'2025-01-03'}}]){
   assert.throws(()=>gbPhoneBlindEvidence(reply(LOCK,bad),member,LOCK));
 }
 for(const bad of [{baseline_sha256:'c'.repeat(64)},{source:'other_source'},
  {receipt_id:'12345678-1234-1234-1234-123456789abd'},{as_of:LOCK}]){
   assert.throws(()=>gbPhoneBlindRevealEvidence(reply(REVEAL,{baseline_sha256:baselineDigest,...bad}),b,REVEAL));
 }

 gbWirePhoneBlind();gbPhoneBlindRefresh();
 assert.equal(gbChatEl('gbPhoneBlindLock').disabled,true);
 assert.equal(requests.length,0);
 gbChatEl('gbPhoneBlind').open=true;gbChatEl('gbPhoneBlind').ontoggle();
 gbChatEl('gbPhoneBlindInstrument').value='NSE:RELIANCE';gbChatEl('gbPhoneBlindInstrument').oninput();
 gbChatEl('gbPhoneBlindCutoff').value=LOCK;gbChatEl('gbPhoneBlindCutoff').oninput();
 assert.equal(gbChatEl('gbPhoneBlindLock').disabled,false);
 let finish;answer=(path,body)=>new Promise(resolve=>{finish=()=>resolve(validAnswer(path,body));});
 const locking=gbPhoneBlindLock();await gbPhoneBlindLock();assert.equal(requests.length,1);
 assert.deepEqual(requests[0],{path:'/api/workspace/gb-ai/blind-lock',body:{context:member,through_day:LOCK}});
 assert.equal(gbChatEl('gbPhoneBlindDay').disabled,true);
 finish();await locking;
 assert.match(gbChatEl('gbPhoneBlindBaseline').textContent,/Later data not requested/);
 assert.match(gbChatEl('gbPhoneBlindBaseline').textContent,/Historical calibration ready/);
 assert.equal(gbChatEl('gbPhoneBlindResult').textContent,'');
 assert.equal(requests.length,1);answer=validAnswer;
 gbChatEl('gbPhoneBlindDay').value=REVEAL;gbChatEl('gbPhoneBlindDay').oninput();
 assert.equal(gbChatEl('gbPhoneBlindReveal').disabled,false);
 answer=(path,body)=>reply(body.through_day,{baseline_sha256:'f'.repeat(64)});
 await gbPhoneBlindReveal();
 assert.match(gbChatEl('gbPhoneBlindResult').textContent,/did not match/);
 answer=validAnswer;await gbPhoneBlindReveal();
 assert.deepEqual(requests.at(-1),{path:'/api/workspace/gb-ai/blind-reveal',body:{receipt_id:receipt,through_day:REVEAL}});
 assert.match(gbChatEl('gbPhoneBlindResult').textContent,/higher than locked/);

 // Account binding invalidates already displayed receipts, not just requests.
 owner='owner-b';scopeRevision++;gbPhoneBlindRefresh();
 assert.equal(gbPhoneBlindReceipt,null);assert.equal(gbChatEl('gbPhoneBlindBaseline').textContent,'');
 assert.equal(gbChatEl('gbPhoneBlindReveal').disabled,true);
 const before=requests.length;await gbPhoneBlindReveal();assert.equal(requests.length,before);

 // Edited instrument while in-flight invalidates the completion.
 answer=(path,body)=>new Promise(resolve=>{finish=()=>resolve(validAnswer(path,body));});
 const pending=gbPhoneBlindLock();
 gbChatEl('gbPhoneBlindInstrument').value='NSE:INFY';gbChatEl('gbPhoneBlindInstrument').oninput();
 finish();await pending;
 assert.equal(gbPhoneBlindReceipt,null);assert.equal(gbChatEl('gbPhoneBlindBaseline').textContent,'');
 assert.equal(gbPhoneBlindPending.size,0);

 // Popup reset while a request is running invalidates result and input state.
 gbChatEl('gbPhoneBlindInstrument').value='NSE:RELIANCE';
 gbChatEl('gbPhoneBlindInstrument').oninput();
 const closing=gbPhoneBlindLock();
 gbPhoneBlindReset();finish();await closing;
 assert.equal(gbPhoneBlindReceipt,null);assert.equal(gbChatEl('gbPhoneBlindBaseline').textContent,'');
 assert.equal(gbPhoneBlindPending.size,0);
 assert.equal(gbChatEl('gbPhoneBlindLock').disabled,true);
 managedBuilder=false;gbPhoneBlindRefresh();
 assert.equal(gbChatEl('gbPhoneBlind').hidden,true);
 assert(requests.every(x=>['/api/workspace/gb-ai/blind-lock','/api/workspace/gb-ai/blind-reveal'].includes(x.path)));
 console.log('phone blind exact receipts, explicit sequence, precision and stale scope PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class PhoneBlindResearchTests(TestCase):
    def test_phone_popup_wires_blind_controls(self):
        from gb_backend.web.desk.routes import BUILDER_CHAT_HTML, _BUILDER_GB_AI_JS
        self.assertIn('id="gbPhoneBlindLock"',BUILDER_CHAT_HTML)
        self.assertIn('gbWirePhoneBlind();',_BUILDER_GB_AI_JS)
        self.assertIn('gbPhoneBlindReset();',_BUILDER_GB_AI_JS)

    @skipUnless(which("node"), "Node needed for phone UI logic")
    def test_exact_receipt_scope_and_explicit_sequence(self):
        result=run(["node","-e",HARNESS+PROMPT_JS+JS+CASES],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("PASS",result.stdout)

"""Existing owner Admin blind audit: fake receipts, no external API or DB."""
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless

from gb_backend.web.desk.quant_blind_audit import JS

HARNESS = r'''
const assert=require('node:assert/strict');
const baseMetrics={version:'blind_prior_signed_return_frequency_v1',point_in_time_verified:false,
 unique_samples:3,scored:2,abstained:1,repeated_samples_excluded:1,accuracy_pct:'50.00000000',
 mean_multiclass_brier:'0.50000000',by_regime:[{regime:'trend',scored:2,errors:1,abstained:1}],
 calibration:[{confidence_lower_pct:60,confidence_upper_pct:70,count:2,mean_confidence_pct:'65.00000000',observed_accuracy_pct:'50.00000000'}]};
const uuid=i=>'00000000-0000-0000-0000-'+String(i).padStart(12,'0');
const item=i=>({receipt_id:uuid(i),event:'blind_lock',recorded_at:'2026-01-02T10:00:00.'+String(i).padStart(6,'0')+'+00:00',
 summary:{context:{exchange:'NSE',symbol:'RELIANCE'},observation_day:'2025-01-02',digest:'a'.repeat(64),
          calibration_model:{training_observations:['PRIVATE-TRAINING']},unrelated:'PRIVATE-CONTENT'}});
const position=x=>({created_at:x.recorded_at,turn_id:x.receipt_id});
const page=(items,next=null,calibration=baseMetrics)=>({state:'owner_audit',execution_eligible:false,items,next,calibration});
const elements=new Map();
function $(id){if(!elements.has(id))elements.set(id,{textContent:'',children:[],disabled:false,
 append(...v){this.children.push(...v);},replaceChildren(...v){this.children=v;}});return elements.get(id);}
const node=(tag,text)=>({tag,text});
let owner='owner-a',isOwner=false,reply;
const active=()=>isOwner,account=()=>owner,requests=[];
async function request(path,body,signal){requests.push({path,body,signal});return await reply(path,body);}
'''
CASES = r'''
(async()=>{
 const metrics=quantBlindMetrics(baseMetrics);
 assert.equal(metrics.scored,2);
 assert.equal(metrics.accuracy,'50.00000000');
 const one=quantBlindAuditPage(page([item(9)]),null,new Set());
 assert.equal(one.rows[0].instrument,'NSE:RELIANCE');
 assert(!JSON.stringify(one.rows).includes('PRIVATE')&&!JSON.stringify(one.rows).includes(uuid(9)));
 assert(quantBlindBefore(position(item(8)),position(item(9))));
 assert(!quantBlindBefore(position(item(9)),position(item(8))));
 assert.equal(quantBlindTimestamp('2026-02-30T10:00:00+00:00'),null);
 assert.throws(()=>quantBlindAuditPage({...page([item(9)]),execution_eligible:true},null,new Set()));
 assert.throws(()=>quantBlindAuditPage(page([item(9),item(9)]),null,new Set()));
 assert.throws(()=>quantBlindAuditPage(page([item(8),item(9)]),null,new Set()));
 assert.throws(()=>quantBlindAuditPage(page([item(9)],position(item(9))),null,new Set()));
 assert.throws(()=>quantBlindAuditPage(page([item(9)]),position(item(8)),new Set()));
 assert.throws(()=>quantBlindAuditPage(page([item(9)]),null,new Set([uuid(9)])));
 const invalid={...item(9),summary:{...item(9).summary,context:{exchange:'NSE',symbol:'<script>'}}};
 assert.throws(()=>quantBlindAuditPage(page([invalid]),null,new Set()));
 for(const bad of [
  {scored:3},{point_in_time_verified:true},{mean_multiclass_brier:'3.00000000'},
  {by_regime:[{regime:'trend',scored:2,errors:0,abstained:1}]},
  {calibration:[{...baseMetrics.calibration[0],observed_accuracy_pct:'100.00000000'}]},
  {calibration:[{...baseMetrics.calibration[0],confidence_upper_pct:80}]}
 ])assert.throws(()=>quantBlindMetrics({...baseMetrics,...bad}));

 const audit=quantBlindAudit($,node,request,active,account);
 await $('quantBlindAuditLoad').onclick();assert.equal(requests.length,0);
 isOwner=true;const first=Array.from({length:15},(_,i)=>item(30-i)),cursor=position(first.at(-1));
 reply=()=>page(first,cursor);await $('quantBlindAuditLoad').onclick();
 assert.deepEqual(requests[0].body,{before:null});
 assert.equal(requests[0].path,'/api/admin/gb-ai/blind-research');
 assert.equal($('quantBlindAuditRows').children.length,15);
 assert.equal($('quantBlindAuditOlder').disabled,false);
 assert(!JSON.stringify($('quantBlindAuditRows').children).includes('PRIVATE'));
 assert(!JSON.stringify($('quantBlindAuditRows').children).includes(uuid(30)));

 reply=()=>page([item(16)]);await $('quantBlindAuditOlder').onclick();
 assert.deepEqual(requests.at(-1).body,{before:cursor});
 assert.equal($('quantBlindAuditRows').children.length,15);
 assert.match($('quantBlindAuditStatus').textContent,/unavailable/);

 reply=()=>page([item(15),item(14)]);await $('quantBlindAuditOlder').onclick();
 assert.equal($('quantBlindAuditRows').children.length,17);
 assert.equal($('quantBlindAuditOlder').disabled,true);
 assert.equal($('quantBlindAuditStatus').textContent,'17 private evidence receipt(s) loaded.');

 // Scope change during read clears private output and ignores late results.
 let finish;reply=()=>new Promise(resolve=>{finish=()=>resolve(page([item(9)]));});
 const pending=$('quantBlindAuditLoad').onclick();owner='owner-b';isOwner=false;finish();await pending;
 assert.equal($('quantBlindAuditRows').children.length,0);
 assert.equal($('quantBlindAuditMetrics').children.length,0);
 assert.equal($('quantBlindAuditStatus').textContent,'');
 const before=requests.length;await $('quantBlindAuditLoad').onclick();assert.equal(requests.length,before);

 // Tab/reset aborts in-flight requests and refuses stale completions.
 isOwner=true;reply=()=>new Promise(resolve=>{finish=()=>resolve(page([item(5)]));});
 const late=$('quantBlindAuditLoad').onclick();const signal=requests.at(-1).signal;
 audit.reset();assert.equal(signal.aborted,true);finish();await late;assert.equal($('quantBlindAuditRows').children.length,0);
 console.log('owner blind audit redaction, exact cursor/metrics, stale role and abort PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''


class PhoneBlindAdminTests(TestCase):
    def test_existing_settings_admin_wiring(self):
        from gb_backend.web.desk.quant_lab_shell import ACCOUNT_JS, SETTINGS_HTML, SCAN_BRIDGE_JS
        self.assertIn('id="quantBlindAudit"',SETTINGS_HTML)
        self.assertIn("adminActive()&&adminTab==='health'&&quantSession.isOwner()",ACCOUNT_JS)
        self.assertIn("blindAudit.reset();",ACCOUNT_JS)
        owner=SCAN_BRIDGE_JS.split("const ownerAdmin=role==='owner'")[1].split("const announcementRead=")[0]
        self.assertIn("'/api/admin/gb-ai/blind-research'",owner)

    @skipUnless(which("node"), "Node needed for audit UI regression")
    def test_redacted_exact_paging_and_owner_authorization(self):
        result=run(["node","-e",HARNESS+JS+CASES],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("PASS",result.stdout)

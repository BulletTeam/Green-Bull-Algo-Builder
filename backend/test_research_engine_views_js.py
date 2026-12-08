"""Pure JavaScript evidence-state and report-scope regressions."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.lab_engine_views import JS


@skipUnless(shutil.which("node"),"Node unavailable")
class ResearchEngineViewTests(TestCase):
    def run_js(self,body):
        result=subprocess.run(["node","-"],input=JS+"\n"+body,text=True,
                              capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_monitor_freshness_is_server_scoped(self):
        self.run_js("""
const assert=require('node:assert/strict');
const monitor={state:'running',current_day:'2026-12-08'};
const item={state:'checked',checked_day:'2026-12-08',result:{source_day:'2026-12-07'}};
assert.equal(monitorEvidenceState(monitor,item),'checked');
assert.equal(monitorEvidenceState(monitor,{...item,checked_day:'2026-12-07'}),'stale');
assert.equal(monitorEvidenceState(monitor,{...item,state:'stale'}),'stale');
assert.equal(monitorEvidenceState({...monitor,state:'stopped'},item),'historical_monitor_not_running');
assert.equal(monitorEvidenceState({...monitor,current_day:null},item),'stale');
assert.equal(monitorEvidenceState(monitor,{...item,result:null}),'unavailable');
assert.equal(monitorEvidenceState(monitor,null),'not_checked');
""")

    def test_projection_scope_and_flags_are_required(self):
        self.run_js("""
const assert=require('node:assert/strict');
const receipt={live:false,execution_eligible:false,scope:{timeframe:'daily',window:20}};
const item={live:false,execution_eligible:false,timeframe:'daily',window:20,observations:20,
 as_of:'2026-12-07',source_evidence_sha256:'a'.repeat(64)};
assert.equal(engineItemMatchesScope(receipt,item),true);
for(const changed of [{live:true},{execution_eligible:true},{window:60},{timeframe:'weekly'},
 {observations:21},{observations:0},{as_of:null},{source_evidence_sha256:'bad'}])
 assert.equal(engineItemMatchesScope(receipt,{...item,...changed}),false);
assert.equal(engineItemMatchesScope({...receipt,live:true},item),false);
assert.equal(engineItemMatchesScope(receipt,{...item,observations:0,as_of:null}),true);
""")

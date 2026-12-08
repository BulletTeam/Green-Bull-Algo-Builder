"""Admin data inspector response scope checks in the actual browser JavaScript."""
import shutil
import subprocess
from unittest import TestCase, skipUnless
from gb_backend.web.desk.market_inspector_view import JS


@skipUnless(shutil.which("node"),"Node unavailable")
class MarketInspectorScopeTests(TestCase):
    def test_exact_inspection_and_action_scope(self):
        start=JS.index("function marketEvidenceSafe(")
        end=JS.index("function marketInspectRender(",start)
        body=JS[start:end]+"""
const assert=require('node:assert/strict');
const safety={live:false,execution_eligible:false,evidence_sha256:'a'.repeat(64)};
const query={first:'2025-01-01',last:'2025-01-02',isins:['INE2','INE1'],indices:['N50'],index_source:'archive'};
const items=[{kind:'equity',identity:{exchange:'NSE',isin:'INE1'}},
 {kind:'equity',identity:{exchange:'NSE',isin:'INE2'}},
 {kind:'index_minute',identity:{instrument:'N50',source:'archive'}}];
const report={...safety,scope:{...query,isins:['INE1','INE2']},items};
assert.equal(marketInspectMatches(report,query),true);
for(const patch of [{execution_eligible:true},{scope:{...query,index_source:'other'}},
 {items:[items[0],items[0],items[2]]},{items:items.slice(1)},{evidence_sha256:'bad'},
 {items:[items[0],items[1],{...items[2],identity:{instrument:'N50',source:'other'}}]}])
 assert.equal(marketInspectMatches({...report,...patch},query),false);
const aq={symbol:'ABC',first:query.first,last:query.last,after:null};
const row={symbol:'ABC',ex_day:query.first,report_digest:'b'.repeat(64),event_digest:'c'.repeat(64)};
const ar={...safety,...aq,identity_verified:false,items:[row],next:null};
assert.equal(marketActionMatches(ar,aq),true);
for(const patch of [{identity_verified:true},{items:[{...row,symbol:'XYZ'}]},
 {items:[{...row,ex_day:'2025-01-03'}]},{items:[row,row]},{next:[row.report_digest,row.event_digest]}])
 assert.equal(marketActionMatches({...ar,...patch},aq),false);
const after=[row.report_digest,row.event_digest];
assert.equal(marketActionMatches({...ar,after}, {...aq,after}),false);
"""
        result=subprocess.run(["node","-"],input=body,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

"""Actual chart-client NDJSON state reducer, exercised in Node."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.client import JS


@skipUnless(shutil.which("node"),"Node unavailable")
class ChartClientScopeTests(TestCase):
    def test_snapshot_and_delta_identity(self):
        start=JS.index("function chartFrameResult(")
        end=JS.index("async function readChart(",start)
        body=JS[start:end]+"""
const assert=require('node:assert/strict');
const initial={state:'receiving',mode:'bounded_diagnostic',execution_eligible:false,
 instrument:['NSE','CASH','1'],interval_seconds:60,
 chart:{generation:1,execution_eligible:false,closed:[{start_ms:1}],current:{close:'100'}}};
const r=chartFrameResult({kind:'snapshot',result:initial},null);
assert.equal(r,initial);
const delta={generation:1,execution_eligible:false,current:{close:'101'}};
const next=chartFrameResult({kind:'current',chart:delta},r);
assert.equal(next.chart.current.close,'101');
assert.equal(next.chart.closed,r.chart.closed);
assert.equal(r.chart.current.close,'100');
for(const patch of [{execution_eligible:true},{generation:2},{closed:[]}])
 assert.throws(()=>chartFrameResult({kind:'current',chart:{...delta,...patch}},r));
for(const patch of [{instrument:['NSE','CASH','2']},{mode:'strategy_run_observation'},
 {interval_seconds:300},{execution_eligible:true},{state:'unknown'}])
 assert.throws(()=>chartFrameResult({kind:'snapshot',result:{...initial,...patch}},r));
assert.equal(chartFrameResult({kind:'snapshot',result:{...initial,chart:{...initial.chart,generation:2}}},r).chart.generation,2);
assert.equal(chartFrameResult({kind:'snapshot',result:{state:'inactive',chart:null,execution_eligible:false}},r).chart,null);
assert.throws(()=>chartFrameResult({kind:'error'},r));
"""
        result=subprocess.run(["node","-"],input=body,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

"""Mobile owner Health shares bounded process-local diagnostics without extra calls."""
from pathlib import Path
import shutil
import subprocess
import unittest
from gb_backend.web.desk.prepared_latency_view import JS

class QuantGuardianPreparedLatencyUI(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_same_owner_receipt_uses_shared_latency_view_without_private_fields(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        self.assertIn('from .prepared_latency_view import JS as PREPARED_LATENCY_JS',src)
        self.assertIn('""" + PREPARED_LATENCY_JS + NOTICE_LINE_JS + r"""',src)
        js=src[src.index(' async function health(){'):src.index(" $('quantBrokerRefresh').onclick=brokers;")]
        fixture=r"""
const assert=require('node:assert/strict');
const nodes=new Map();
function node(tag,text=''){
 return {tag,textContent:text,children:[],disabled:false,
  get childElementCount(){return this.children.length;},
  append(...xs){this.children.push(...xs);},replaceChildren(...xs){this.children=xs;this.textContent='';}};
}
const $=id=>{if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id);};
const q={active:()=>true,signal:{fixture:true}},ticket=kind=>{if(kind!=='health')throw Error('Unexpected ticket');return q;};
let outcomes=0;const savedOutcomes=async scope=>{if(scope!==q)throw Error('Unexpected outcome scope');outcomes++;};
const receipt={supervisor_state:'degraded',pending_delivery:0,incidents:[],daily_reports:[],checks:[
 {check_id:'market_port',state:'healthy',stale:true,age_seconds:360,sampled_at:'2026-12-31T12:00:00Z',evidence:{latency_ms:40}},
 {check_id:'memory',state:'warning',stale:false,age_seconds:5,sampled_at:'2026-12-31T12:05:55Z',evidence:{}},
 {check_id:'disk',state:'healthy',sampled_at:'2026-12-31T12:00:00Z',evidence:{}},
 {check_id:'load',state:'healthy',stale:'false',age_seconds:-4,evidence:{}}
]};
const missing={samples:0,p50_ms:null,p95_ms:null,p99_ms:null};
receipt.prepared_math={hit:1,domains:{
 'daily-metrics-v1':{requests:2,warm_hits:1,cold_leaders:1,joined:0,cold:{samples:1,p50_ms:2,p95_ms:2,p99_ms:2},
 warm:missing,joined_latency:missing,admission:missing},
 'PRIVATE_LABEL':{requests:1,secret:'PRIVATE_VALUE'}}};
const calls=[];
async function api(path,body,signal){
 if(signal!==q.signal||body!==undefined)throw Error('Unexpected request scope');
 calls.push(path);if(path==='/api/admin/guardian')return receipt;
 if(path==='/api/admin/quant-lab/preload')return null;
 throw Error('Unexpected endpoint');
}

"""
        test=r"""
(async()=>{
 await health();
 const report=JSON.stringify($('quantAdminReports'));
 assert.match(report,/Prepared research math · this process/);
 assert.match(report,/Daily summary\/risk/);
 assert.match(report,/Cold n=1 p50 2 ms/);
 assert.match(report,/Warm n=0 p50 — ms/);
 assert.match(report,/Joined n=0 p50 — ms/);
 assert.match(report,/Admission\/queue n=0 p50 — ms/);
 assert.match(report,/No durable history or latency guarantee/);
 assert.match(report,/Full chart and page rendering time is not measured here/);
 assert.doesNotMatch(report,/PRIVATE_LABEL|PRIVATE_VALUE/);
 assert.equal(calls.join(','),'/api/admin/guardian,/api/admin/quant-lab/preload');
 for(const invalid of [undefined,[],false,'malformed']){
  receipt.prepared_math=invalid;calls.length=0;
  await health();
  assert.doesNotMatch(JSON.stringify($('quantAdminReports')),/Prepared research math/);
  assert.equal(calls.join(','),'/api/admin/guardian,/api/admin/quant-lab/preload');
  assert.equal($('quantAdminRefresh').disabled,false);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(['node'],input=JS+'\n'+fixture+'\n'+js+'\n'+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

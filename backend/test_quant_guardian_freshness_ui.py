"""Mobile Quant System Health must not label stale healthy probes as current."""
from pathlib import Path
import shutil
import subprocess
import unittest


class QuantGuardianFreshnessUI(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_owner_health_keeps_stale_and_unverified_freshness_visible(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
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
 const rows=$('quantAdminChecks').children.map(x=>x.textContent);
 assert.match(rows[1],/market port · Stale sample · last state healthy.*360s old · 40 ms check latency/);
 assert.match(rows[2],/memory · warning.*5s old/);
 assert.doesNotMatch(rows[2],/Stale|unavailable/);
 assert.match(rows[3],/disk · Freshness unavailable · last state healthy/);
 assert.match(rows[4],/load · Freshness unavailable · last state healthy/);
 assert.doesNotMatch(rows[4],/-4s old/);
 assert.equal(outcomes,1);assert.equal(calls.join(','),'/api/admin/guardian,/api/admin/quant-lab/preload');
 assert.equal($('quantAdminRefresh').disabled,false);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(['node'],input=fixture+'\n'+js+'\n'+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

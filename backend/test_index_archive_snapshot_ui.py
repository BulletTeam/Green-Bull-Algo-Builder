"""Typed retained index archive snapshot Save/Export UI contract; fixture only."""
import subprocess
import unittest
from gb_backend.web.desk.research import ANALYSIS_JS


class IndexArchiveSnapshotUI(unittest.TestCase):
    def test_archive_receipt_bound_save_and_exact_export(self):
        source = ANALYSIS_JS
        renderer = source[source.index("function renderIndexArchiveEvidence("):
                          source.index("function renderLab(")]
        handlers = source[source.index("const labReceiptId="):
                          source.index("async function refreshResearchLibrary(")]
        self.assertIn("renderIndexArchiveEvidence(r);", source)
        fixture = r"""
const assert=require('node:assert/strict'),{createHash}=require('node:crypto');
const fields=new Map(),$=id=>{if(!fields.has(id))fields.set(id,{replaceChildren(){},append(){},textContent:''});return fields.get(id);};
let epoch=1,labRequest=1,labReport=null,labSaved=null;
const researchViewActive=()=>true;
const node=(tag,text)=>({tag,text});
const evidenceSection=()=>({append(){}});
const labTable=()=>{};
const calls=[],downloads=[];
let fixtureReceipt=null;
async function api(path,body){
 calls.push({path,body});
 if(path.endsWith('/save'))return {report_id:fixtureReceipt.report_id,evidence_sha256:fixtureReceipt.evidence_sha256,created_at:fixtureReceipt.created_at};
 if(path.endsWith('/read'))return structuredClone(fixtureReceipt);
 throw Error(path);
}
const refreshResearchLibrary=()=>{};
const exportResearch=r=>downloads.push(r);
const canonical=r=>JSON.stringify(r);
const hash=s=>createHash('sha256').update(s).digest('hex');
const close=1796355960000;
const typed={
 exchange:'INDEX',symbol:'N50',timeframe:'intraday',window:5,source:'legacy_gb_spot',
 snapshot_kind:'index_archive_snapshot_v1',snapshot_saveable:true,point_in_time_verified:false,
 live:false,execution_eligible:false,as_of:new Date(close).toISOString(),source_snapshot_sha256:'a'.repeat(64),
 chart_minutes:[{start_ms:close-60000,close_ms:close,open:'100',high:'104',low:'99',close:'103'}],
 bars:[{open:'100',high:'104',low:'99',close:'103'}],
 source_scope:{exchange:'INDEX',symbol:'N50',source:'legacy_gb_spot',interval_seconds:60,window_days:5,
  retained_chart_only:true,source_acquisition_available:false,observation_basis:'completed_minute_close_retrospective',
  retained_chart_observations:1,archive_observations:1,scope_first_day:'2026-12-04',scope_last_day:'2026-12-04',
  last_observed_close_ms:close,first_observed_close_ms:close}
};
const bytes=canonical(typed),digest=hash(bytes);
const report={...typed,evidence_sha256:digest};
fixtureReceipt={report_id:'11111111-2222-3333-4444-555555555555',created_at:'2026-12-07T12:00:00Z',
 evidence_sha256:digest,private:true,canonical_json:bytes};
"""
        checks = r"""
(async()=>{
 for(const bad of [
  {...report,snapshot_saveable:false}, {...report,snapshot_kind:'other'},
  {...report,live:true}, {...report,execution_eligible:true},
  {...report,point_in_time_verified:true}, {...report,evidence_sha256:'invalid'},
  {...report,source_snapshot_sha256:'invalid'}, {...report,as_of:'2026-12-08T12:00:00Z'},
  {...report,chart_minutes:[]}, {...report,bars:[]},
  {...report,source_scope:{...report.source_scope,source_acquisition_available:true}},
  {...report,source_scope:{...report.source_scope,last_observed_close_ms:0}}
 ]){
   renderIndexArchiveEvidence(bad);
   assert.equal(labReport,null); assert.equal($('labSave').disabled,true);
   await $('labSave').onclick();
 }
 assert.equal(calls.length,0);
 renderIndexArchiveEvidence(report);assert.equal($('labEvidence').hidden,false);
 assert.equal($('labSave').disabled,false);assert.match($('labEvidenceStatus').textContent,new RegExp(digest));
 await $('labSave').onclick();
 assert.deepEqual(calls[0],{path:'/api/workspace/research/save',body:{selection:{symbol:'N50',exchange:'INDEX',timeframe:'intraday',window:5},evidence_sha256:digest}});
 assert.equal($('labExport').disabled,false);
 await $('labExport').onclick();assert.equal(downloads.length,1);assert.equal(downloads[0].canonical_json,bytes);
 fixtureReceipt.canonical_json=JSON.stringify({...typed,as_of:'tampered'});
 await $('labExport').onclick();assert.equal(downloads.length,1);
 assert.match($('labEvidenceStatus').textContent,/digest mismatch/);
 renderIndexArchiveEvidence({...report,snapshot_saveable:false});
 assert.equal($('labSave').disabled,true);assert.equal($('labExport').disabled,true);
 assert.equal(labReport,null);assert.equal(labSaved,null);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        result = subprocess.run(
            ["node"], input=fixture + renderer + handlers + checks,
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

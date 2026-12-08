"""Screener page evidence checks executed in Node, not simulated UI success."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.research import JS


@skipUnless(shutil.which("node"),"Node unavailable")
class ScanPageScopeTests(TestCase):
    def test_page_and_historical_cutoff_scope(self):
        start=JS.index("function scanPageMatches(")
        end=JS.index("async function runScan(",start)
        body=JS[start:end]+"""
const assert=require('node:assert/strict');
const criteria={exchange:'NSE',as_of:null,timeframe:'daily',symbols:['ABC']};
const request={criteria,scan_id:null},digest='a'.repeat(64);
const item={instrument_id:'00000000-0000-0000-0000-000000000001',exchange:'NSE',symbol:'ABC',state:'match',conditions:[],day:'2025-01-01',observation_sha256:digest};
const page={criteria,criteria_sha256:digest,evidence_sha256:digest,live:false,execution_eligible:false,
 items:[item],scanned:1,counts:{match:1,no_match:0,unknown:0},next:null,missing_catalog_symbols:[]};
assert.equal(scanPageMatches(page,request),true);
for(const patch of [{live:true},{scanned:2},{counts:{match:0,no_match:1,unknown:0}},
 {items:[{...item,exchange:'BSE'}]},{criteria:{...criteria,timeframe:'weekly'}},{evidence_sha256:'bad'},
 {next:item.instrument_id},{items:[item,item]}])
 assert.equal(scanPageMatches({...page,...patch},request),false);
assert.equal(scanPageMatches(page,request,item.instrument_id),false);
const day={...page,cutoff_day:'2025-01-01',criteria:{...criteria,as_of:'2025-01-01'},coverage:{},transition_counts:{}};
const history={...page,days:[day],window_start:'2025-01-01',window_end:'2025-01-01',range_end:'2025-01-01',next_start:null};
assert.equal(scanHistoryMatches(history,request,null,'2025-01-01','2025-01-01'),true);
assert.equal(scanHistoryMatches({...history,days:[{...day,items:[{...item,day:'2025-01-02'}]}]},request,null,'2025-01-01','2025-01-01'),false);
assert.equal(scanHistoryMatches({...history,next_start:'2025-01-02'},request,null,'2025-01-01','2025-01-01'),false);
"""
        result=subprocess.run(["node","-"],input=body,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

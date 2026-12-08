"""Saved setup evidence UI scope regressions."""
import shutil
import subprocess
from unittest import TestCase, skipUnless
from gb_backend.web.desk.setup_scan_view import JS


@skipUnless(shutil.which("node"), "Node unavailable")
class SetupScanViewTests(TestCase):
    def test_reject_unsafe_or_mismatched_receipts(self):
        start=JS.index("function setupScanReceiptMatches(")
        end=JS.index("function renderSetupScan(",start)
        body=JS[start:end]+"""
const assert=require('node:assert/strict');
const item={strategy_id:'id',snapshot_hash:'a'.repeat(64),instrument:'FIN'};
const start='2025-10-01',end='2025-10-02';
const report={...item,start,end,scope:'spot_entry_condition_only',execution_eligible:false,live:false,
 contract_mapping_verified:false,calendar_verified:false,provider_verified:false,acquisition_cutoff_verified:false,
 evidence_sha256:'b'.repeat(64),cases:[{case_index:0}],limitations:[],supported_sources:[],
 days:[{day:start,observation_sha256:'c'.repeat(64),cases:[{case_index:0,full_setup_state:'unknown_contract_and_execution_evidence',samples:[]}]}]};
assert.equal(setupScanReceiptMatches(report,item,start,end),true);
for(const patch of [{live:true},{calendar_verified:true},{evidence_sha256:'bad'},{snapshot_hash:'d'.repeat(64)},
 {days:[{...report.days[0],day:'2025-10-03'}]},{days:[report.days[0],report.days[0]]},
 {days:[{...report.days[0],cases:[{...report.days[0].cases[0],full_setup_state:'matched'}]}]}])
 assert.equal(setupScanReceiptMatches({...report,...patch},item,start,end),false);
"""
        result=subprocess.run(["node","-"],input=body,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

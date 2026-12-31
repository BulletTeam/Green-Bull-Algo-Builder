"""Regression for the real saved-setup receipt gate before rendering/export."""
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(shutil.which("node"), "Node required")
class SetupScanUICompleteness(TestCase):
    def test_complete_calendar_cases_counts_samples(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/setup_scan_view.py").read_text()
        actual = src[src.index("function setupScanReceiptMatches("):src.index("function renderSetupScan(")]
        actual += src[src.index("function setupBatchReceiptMatches("):src.index("$('setupBatchRun').onclick")]
        checks = r"""
const assert=require('node:assert/strict');
const fixture={
 strategy_id:"fixture",snapshot_hash:"a".repeat(64),instrument:"N50",start:"2025-10-01",end:"2025-10-03",
 source:"legacy_gb_spot",scope:"spot_entry_condition_only",execution_eligible:false,live:false,contract_mapping_verified:false,calendar_verified:false,
 provider_verified:false,acquisition_cutoff_verified:false,evidence_sha256:"b".repeat(64),timeframe_minutes:5,
 limitations:[],supported_sources:["close"],cases:[{case_index:0,name:"Case1"},{case_index:1,name:"Case2"}],days:[]
};
const d="2025-10-01",complete={case_index:0,full_setup_state:"unknown_contract_and_execution_evidence",
 state:"spot_condition_matches",matches:3,unknown_bars:0,window_bars:3,
 samples:[20,25,30].map(m=>({closed_at:d+"T09:"+m+":00+05:30",conditions:[]})),samples_truncated:false};
const unavailable=i=>({case_index:i,full_setup_state:"unknown_contract_and_execution_evidence",
 state:"missing_or_incomplete_nominal_session",matches:0,unknown_bars:null,window_bars:null,samples:[],samples_truncated:false});
fixture.days=[{day:d,observation_sha256:"c".repeat(64),minute_count:375,nominal_grid_complete:true,cases:[complete,unavailable(1)]},
 ...["2025-10-02","2025-10-03"].map(day=>({day,observation_sha256:"c".repeat(64),minute_count:0,nominal_grid_complete:false,cases:[unavailable(0),unavailable(1)]}))];
const tests=[
 ["explicit unknown calendar rows are retained",r=>{},true],
 ["missing source identity",r=>delete r.source,false],
 ["different archive source",r=>r.source="upstox_spot",false],
 ["omit first date",r=>r.days.shift(),false],
 ["omit interior date",r=>r.days.splice(1,1),false],
 ["omit last date",r=>r.days.pop(),false],
 ["omit every day",r=>r.days=[],false],
 ["omit configured case",r=>r.days[1].cases.pop(),false],
 ["omit every case from one day",r=>r.days[1].cases=[],false],
 ["empty case definitions",r=>{r.cases=[];r.days.forEach(d=>d.cases=[])},false],
 ["duplicate case",r=>r.days[0].cases[1]=r.days[0].cases[0],false],
 ["additional case",r=>r.days[0].cases.push(unavailable(2)),false],
 ["case definition hole",r=>{r.cases[1].case_index=2;r.days.forEach(d=>d.cases[1].case_index=2)},false],
 ["wrong day",r=>r.days[1].day="2025-10-04",false],
 ["missing observed count",r=>delete r.days[0].minute_count,false],
 ["complete contradicts count",r=>r.days[0].minute_count=374,false],
 ["unknown only null",r=>r.days[0].cases[0].unknown_bars=null,false],
 ["unsafe matches",r=>r.days[0].cases[0].matches=9007199254740992,false],
 ["omit observed sample",r=>r.days[0].cases[0].samples.pop(),false],
 ["false truncation",r=>r.days[0].cases[0].samples_truncated=true,false],
 ["duplicate clock",r=>r.days[0].cases[0].samples[1].closed_at=r.days[0].cases[0].samples[0].closed_at,false],
 ["wrong-day sample",r=>r.days[0].cases[0].samples[1].closed_at="2025-10-02T09:25:00+05:30",false],
 ["valid first ten sample cap",r=>{const c=r.days[0].cases[0];c.matches=12;c.window_bars=12;c.samples_truncated=true;
 c.samples=Array.from({length:10},(_,i)=>({closed_at:d+"T10:"+String(i*5).padStart(2,'0')+":00+05:30",conditions:[]}));},true]
];
for(const [name,mutate,expected] of tests){
 const receipt=structuredClone(fixture);mutate(receipt);
 assert.equal(setupScanReceiptMatches(receipt,fixture,fixture.start,fixture.end),expected,name);
}
const body={start:fixture.start,end:fixture.end,items:[{strategy_id:fixture.strategy_id,snapshot_hash:fixture.snapshot_hash,spot_source:'legacy_gb_spot'}]};
const batch={scope:'explicit_saved_setup_revision_batch',start:body.start,end:body.end,live:false,execution_eligible:false,
 selected_revisions:1,receipt_available_revisions:1,unavailable_revisions:0,evidence_sha256:'f'.repeat(64),limitations:[],
 case_condition_occurrences:3,case_days_with_unknown_evidence:5,unknown_bars_observed:0,
 rows:[{request:{...body.items[0],start:body.start,end:body.end},state:'receipt_available',reason:null,receipt:fixture,
 case_condition_occurrences:3,case_days_with_unknown_evidence:5,unknown_bars_observed:0}]};
assert.equal(setupBatchReceiptMatches(batch,body,[fixture]),true);
for(const change of [r=>r.rows[0].receipt.days.pop(),r=>r.rows[0].receipt.instrument='BN',r=>r.rows[0].case_condition_occurrences=4,
 r=>r.case_days_with_unknown_evidence=0,r=>r.rows[0].receipt.source='upstox_spot',r=>r.rows[0].receipt.execution_eligible=true]){
 const damaged=structuredClone(batch);change(damaged);assert.equal(setupBatchReceiptMatches(damaged,body,[fixture]),false);
}

"""
        run = subprocess.run(["node","-"], input=actual+checks, text=True, capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)

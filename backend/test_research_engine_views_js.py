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

    def test_cycle_and_risk_panels_show_observed_sample_not_forecast(self):
        self.run_js("""
const assert=require('node:assert/strict');
const tables=[],texts=[];
function node(tag,text){return {tag,text,append(...nodes){texts.push(...nodes.map(n=>n.text));}};}
function labTable(host,columns,rows){tables.push({columns,rows});}
const host=node('div','');
renderCycleEvidence(host,{seasonality:[],periodicity:[],interval_durations:[{calendar_days:3,count:5}]});
assert.deepEqual(tables.at(-1).rows,[[3,5]]);
renderRegimeEvidence(host,{risk:{current_drawdown_pct:'3.0000',current_underwater_observations:2,
 longest_underwater_observations:4,lower_tail_observations:1,return_observations:20,lower_tail_5pct_mean_return_pct:'-20.0000'}});
const details={append(...nodes){texts.push(...nodes.map(n=>n.text));}};
const original=node;
// Exercise the actual lazy details renderer via an instrumented DOM shim.
function simulateNode(tag,text){
 const el=original(tag,text);
 if(tag==='details')Object.defineProperty(el,'ontoggle',{set(fn){el.open=true;fn();}});
 return el;
}
node=simulateNode;
renderRegimeEvidence(host,{risk:{current_drawdown_pct:'3.0000',current_underwater_observations:2,
 longest_underwater_observations:4,lower_tail_observations:1,return_observations:20,lower_tail_5pct_mean_return_pct:'-20.0000'}});
assert.ok(tables.at(-1).rows.some(x=>x[0]==='Tail sample'&&x[1]===1));
assert.ok(texts.some(x=>typeof x==='string'&&x.includes('not forecast VaR')));
""")

    def test_ambiguous_statement_values_are_not_displayed_as_selected_facts(self):
        self.run_js("""
const assert=require('node:assert/strict');
const tables=[];
function node(tag,text){return {tag,text,append(){}};}
function labTable(host,columns,rows){tables.push({columns,rows});}
renderFundamentalEvidence(node('div',''),{coverage:{},period_changes:[{
 dataset:'income_stmt',metric:'Total Revenue',current:{period:'2025-03-31',value:'125',unit:'INR'},
 prior:{period:'2024-03-31',value:'100'},current_candidates:2,prior_candidates:1,
 absolute_change:null,change_pct:null,reason:'ambiguous_period_revision_or_source'}],
 valuation_bands:[],valuations:[],recent_events:[],history_fact_count:3,history_source_truncated:[],report_truncated:[]});
const row=tables[1].rows[0];
assert.deepEqual(row.slice(4,9),[null,null,null,null,null]);
assert.match(row[9],/Ambiguous revisions/);
""")

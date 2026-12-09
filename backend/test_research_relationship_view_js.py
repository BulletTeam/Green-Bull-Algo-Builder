"""Execute actual relationship and sweep renderers against read-only receipts."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.research import JS as RESEARCH
from gb_backend.web.desk.lab_engine_views import JS as ENGINE


@skipUnless(shutil.which("node"),"Node unavailable")
class ResearchRelationshipViewTests(TestCase):
    def run_js(self,source,body):
        shim="""
const assert=require('node:assert/strict');
const tables=[],texts=[];
function node(tag,text){
 const el={tag,text,append(...children){texts.push(...children.map(c=>c.text));}};
 if(tag==='details')Object.defineProperty(el,'ontoggle',{set(fn){el.open=true;fn();}});
 return el;
}
function labTable(host,columns,rows){tables.push({columns,rows});}
"""
        result=subprocess.run(["node","-"],input=shim+"\n"+source+"\n"+body,
                              text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_relationship_fit_keeps_window_scope_and_unavailable_values(self):
        start=RESEARCH.index("function renderRelationship(")
        end=RESEARCH.index("function renderEvidence(",start)
        self.run_js(RESEARCH[start:end],"""
const fit={pairs:30,correlation:'0.9000',slope_left_on_right:'1.2000',intercept_pp:'0.1000',
 r_squared:'0.8100',residual_std_pp:'0.2000',same_direction_pairs:24,state:'descriptive_fit'};
renderRelationship(node('div',''),{method:'Historical matched data',lags:[],relative_strength:[],observations:[],
 matched_fit:fit,trailing_fits:[{...fit,window:20,pairs:20,start:'2026-01-01',end:'2026-01-30'},
 {window:60,start:null,end:null,pairs:0,correlation:null,slope_left_on_right:null,intercept_pp:null,
  r_squared:null,residual_std_pp:null,same_direction_pairs:null,state:'insufficient_pairs'}]});
const table=tables.find(t=>t.columns.includes('Slope'));
assert.equal(table.rows.length,3);
assert.deepEqual(table.rows[1].slice(0,4),['20 contiguous intervals','2026-01-01','2026-01-30',20]);
assert.deepEqual(table.rows[2].slice(0,6),['60 contiguous intervals',null,null,0,null,null]);
assert.equal(table.rows[2].at(-1),'insufficient_pairs');
""")

    def test_monitor_distinguishes_partial_and_completed_sweep(self):
        self.run_js(ENGINE,"""
const current={checked:2,recomputed:1,unchanged:1,failed:0,evicted:0};
const last={checked:3,recomputed:2,unchanged:0,failed:1,evicted:0};
renderResearchMonitor(node('div',''),{state:'running',current_day:'2026-12-08',completed_sweeps:1,
 counters:{checked:5},items:[],current_sweep:{day:'2026-12-08',in_progress:true,counters:current},
 last_completed_sweep:{day:'2026-12-07',state:'complete_with_failures',counters:last}},
 {instrument:{id:'fixture'}});
const table=tables.find(t=>t.columns.includes('Evicted'));
assert.deepEqual(table.rows[0],['Current sweep','2026-12-08','partial',2,1,1,0,0]);
assert.deepEqual(table.rows[1],['Last completed sweep','2026-12-07','complete_with_failures',3,2,0,1,0]);
assert.ok(texts.some(t=>typeof t==='string'&&t.includes('failed instruments')));
""")

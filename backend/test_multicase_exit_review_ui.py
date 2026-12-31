"""Actual existing confirmed-fill review view: grouped reasons, no orders."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from gb_backend.web.desk.multicase_coordination_view import JS as COORDINATION_JS


def _script():
    src=(Path(__file__).parent/"gb_backend/web/desk_instrument_view.py").read_text()
    start=src.index("function appendConfirmedRunReview(")
    return COORDINATION_JS+src[start:src.index("function appendActualRunPayoff(",start)]


FIXTURE=r"""
const assert=require('node:assert/strict');
function node(tag,text=''){return {tag,textContent:text,children:[],attrs:{},
 append(...x){this.children.push(...x);},setAttribute(k,v){this.attrs[k]=v;}};}
const allText=n=>String(n?.textContent??'')+' '+(n?.children??[]).map(allText).join(' ');
"""


def exercise_multicase_exit_review_payload(history):
    """Real disposable-PG projected review through existing view renderer."""
    script="const history="+json.dumps(history,allow_nan=False)+";\n"+FIXTURE+_script()+r"""
const host=node('div');appendConfirmedRunReview(host,history);
const text=allText(host);
assert.match(text,/Observation only/i);
for(const c of history.exit_review.case_reviews){
 assert.ok(text.includes('Case '+(c.case_index+1)),text);
 if(c.reason)assert.ok(text.includes(c.reason),text);
}
assert.doesNotMatch(text,/Reviewed residual exits/i);
assert.match(text,/Global coordination.*observation only/i);
"""
    result=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
    if result.returncode!=0:raise AssertionError(result.stderr)


class MulticaseExitReviewUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_readonly_case_reason_render_and_malformed_group_denial(self):
        test=r"""
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0'),revision='a'.repeat(64);
const common={strategy_id:id(7),strategy_revision:revision,execution_eligible:false,live_orders_enabled:false,candidates:[]};
const history=()=>({run_id:id(1),execution_account_id:id(2),session_day:'2026-12-09',strategy_revision:revision,
 exit_review:{source:'confirmed_run_exit_review',run_id:id(1),account_id:id(2),session_day:'2026-12-09',
  state:'multicase_observation_review',multicase_observation_only:true,strategy_revision:revision,
  candidates:[],execution_eligible:false,live_orders_enabled:false,case_reviews:[
   {...common,case_index:0,state:'observed_case_exit_signal',reason:'Basket TP',trigger_minute:29946797},
   {...common,case_index:2,state:'pending_reconciliation'}]}});
const host=node('div');appendConfirmedRunReview(host,history());
let text=allText(host);
assert.match(text,/Observation only/i);assert.match(text,/Case 1.*Basket TP/i);
assert.match(text,/Case 3.*pending reconciliation/i);
assert.doesNotMatch(text,/Reviewed residual exits/i);
const bad=[];
let h=history();h.strategy_revision='b'.repeat(64);bad.push(h);
h=history();h.exit_review.case_reviews[1].strategy_revision='b'.repeat(64);bad.push(h);
h=history();h.exit_review.case_reviews[1].case_index=0;bad.push(h);
h=history();h.exit_review.case_reviews[1].candidates=[{side:'buy',quantity:1}];bad.push(h);
h=history();h.exit_review.candidates=[{side:'buy',quantity:1}];bad.push(h);
h=history();h.exit_review.case_reviews[0].trigger_minute='29946797';bad.push(h);
h=history();h.exit_review.case_reviews[0].execution_eligible=true;bad.push(h);
h=history();delete h.exit_review.multicase_observation_only;bad.push(h);
for(const b of bad){const card=node('div');assert.throws(()=>appendConfirmedRunReview(card,b),Error);
 assert.equal(card.children.length,0,'invalid group must not display partial review evidence');}
// Existing single-case response retains its original reviewed-residual display.
h=history();delete h.exit_review.multicase_observation_only;delete h.exit_review.case_reviews;
h.exit_review.state='exit_signal_review';h.exit_review.candidates=[{side:'sell',symbol:'BANK-CE',quantity:10}];
const legacy=node('div');appendConfirmedRunReview(legacy,h);
assert.match(allText(legacy),/SELL BANK-CE.*10 units/);
"""
        result=subprocess.run(["node"],input=FIXTURE+_script()+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

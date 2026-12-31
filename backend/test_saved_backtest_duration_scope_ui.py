"""Saved Backtest result and Advisor evidence remain bound to requested duration."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestDurationScopeUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for saved Backtest UI checks")
    def test_duration_changes_clear_results_and_reject_pending_receipts(self):
        source = Path(__file__).parent / "gb_backend/web/desk/client.py"
        tree = ast.parse(source.read_text())
        handler = next(ast.literal_eval(item.value) for item in tree.body
                       if isinstance(item, ast.Assign) and
                       any(getattr(target, "id", None) == "BACKTEST_JS" for target in item.targets))
        scenario = r"""
const assert=require('node:assert/strict');
let epoch=7, evidence=null;
function node(tag,text){
 return {tag,_text:text,children:[],value:'',validity:{valid:true},disabled:false,isConnected:true,
  get textContent(){return this._text;},set textContent(text){this._text=text;this.children=[];},
  append(...items){this.children.push(...items);},replaceChildren(...items){this._text='';this.children=[...items];},
  setAttribute(k,v){this[k]=v;},contains(item){return this.children.includes(item);}};
}
function labTable(){}
const id={strategy_id:'known',snapshot_hash:'f'.repeat(64),instrument:'BN'};
const requests=[],pending=[];
function api(path,scope){
 requests.push({path,scope});
 if(path.endsWith('/coverage'))return Promise.resolve({...id,archive_end:scope.archive_end,archive_source:scope.archive_source,
  state:'verified',max_days:5,coverage_token:'a'.repeat(64),through_date:'2026-11-23',
  execution_eligible:false,live_orders_enabled:false});
 return new Promise((resolve,reject)=>pending.push({resolve,reject,scope}));
}
function receipt(scope){
 return {...id,run_id:scope.run_id,archive_source:scope.archive_source,backtest_performed:true,
  execution_eligible:false,live_orders_enabled:false,dataset:{scope:{},spot_rows:12,option_rows:20},
  result:{trades:[],stats:{all:{n:0,net:0,win:0,dd:0}},meta:{days:scope.days}}};
}
function gbAcceptVisibleBacktest(identity,r,panel){evidence={identity,panel,days:r.result.meta.days};}
function gbForgetVisibleBacktest(panel){if(evidence?.panel===panel)evidence=null;}
const row=node('div',''),panel=savedBacktestPanel(id,row);row.append(panel);panel.open=true;
const form=panel.children[1],days=form.children[4].children[0],run=form.children[5],output=panel.children[2];
const archive=form.children[0].children[0],cutoff=form.children[1].children[0];
const submit=()=>form.onsubmit({preventDefault(){}});
const flush=()=>new Promise(setImmediate);
(async()=>{
 panel.ontoggle();await flush();
 assert.equal(days.disabled,false);
 assert.equal(days.value,'1');
 const first=submit();await flush();
 assert.equal(pending[0].scope.days,1);
 const lockedDuringPending=days.disabled;
 pending[0].resolve(receipt(pending[0].scope));await first;
 assert.equal(evidence?.days,1);
 assert.ok(output.children.length);
 days.oninput();
 assert.equal(evidence?.days,1,'unchanged duration must preserve its report');
 assert.ok(output.children.length);
 // A selection edit must not continue representing an earlier report.
 days.value='2';days.oninput();
 const completedOldResultVisible=output.children.length!==0;
 const completedOldAdvisorVisible=evidence!==null;
 const second=submit();await flush();
 assert.equal(pending[1].scope.days,2);
 // An event arriving through a programmatic/restored control change should
 // still invalidate the pending scope even if the native input is disabled.
 days.value='3';days.oninput();
 const coverageCount=requests.filter(r=>r.path.endsWith('/coverage')).length;
 panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();await flush();
 const recheckedWhileBusy=requests.filter(r=>r.path.endsWith('/coverage')).length!==coverageCount;
 pending[1].resolve(receipt(pending[1].scope));await second;
 const stalePendingRendered=output.children.length!==0;
 const staleAdvisorVisible=evidence!==null;
 assert.equal(days.disabled,false,'duration unlocked when run settles');
 assert.equal(run.disabled,false,'new verified duration can be submitted');
 const third=submit();await flush();
 assert.equal(pending[2].scope.days,3);
 pending[2].resolve(receipt(pending[2].scope));await third;
 assert.equal(evidence?.days,3);
 assert.ok(output.children.length);
 const fourth=submit();await flush();pending[3].reject(Error('fixture timeout'));await fourth;
 assert.equal(days.disabled,false,'failed run releases duration control');
 assert.equal(run.disabled,false,'failed run permits retry');
 assert.match(output.textContent,/fixture timeout/);
 const fifth=submit();await flush();pending[4].resolve(receipt(pending[4].scope));await fifth;
 assert.equal(evidence?.days,3);
 days.value='0';days.oninput();
 assert.equal(run.disabled,true,'invalid duration cannot run');
 assert.equal(evidence===null,true,'invalid input must not represent prior report');
 assert.equal(output.children.length,0);
 days.value='3';days.oninput();assert.equal(run.disabled,false);
 const sixth=submit();await flush();
 days.value='4';days.oninput();days.value='3';days.oninput();
 pending[5].resolve(receipt(pending[5].scope));await sixth;
 assert.equal(evidence===null,true,'away-and-back edits must invalidate pending receipt');
 assert.equal(output.children.length,0);
 const seventh=submit();await flush();
 pending[6].resolve(receipt(pending[6].scope));await seventh;
 assert.equal(evidence?.days,3,'fresh request after round-trip succeeds');
 archive.value='private_legacy';archive.onchange();await flush();
 assert.equal(evidence===null,true,'source change still clears prior Advisor evidence');
 assert.equal(output.children.length,0);
 assert.equal(days.value,'1');
 const eighth=submit();await flush();
 assert.equal(pending[7].scope.archive_source,'private_legacy');
 pending[7].resolve({...receipt(pending[7].scope),snapshot_hash:'e'.repeat(64)});await eighth;
 assert.equal(evidence===null,true,'wrong saved revision cannot become Advisor evidence');
 assert.match(output.textContent,/Invalid historical result scope/);
 cutoff.value='2022-03-04';cutoff.onchange();await flush();
 assert.equal(output.children.length,0);
 assert.equal(output.textContent,'');
 assert.equal(run.disabled,false);
 const ninth=submit();await flush();assert.equal(pending[8].scope.archive_end,'2022-03-04');
 pending[8].resolve(receipt(pending[8].scope));await ninth;
 assert.equal(evidence?.days,1);
 assert.deepEqual({lockedDuringPending,completedOldResultVisible,completedOldAdvisorVisible,recheckedWhileBusy,
  stalePendingRendered,staleAdvisorVisible},{lockedDuringPending:true,completedOldResultVisible:false,
  completedOldAdvisorVisible:false,recheckedWhileBusy:false,stalePendingRendered:false,staleAdvisorVisible:false});
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

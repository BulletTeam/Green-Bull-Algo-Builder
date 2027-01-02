"""Client-only exact date capability regression; no production or fake data."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class LongBacktestRangeUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for Backtest UI checks")
    def test_authoritative_range_limit_and_exact_submission(self):
        path = Path(__file__).parent / "gb_backend/web/desk/long_backtest_client.py"
        tree = ast.parse(path.read_text())
        handler = next(ast.literal_eval(item.value) for item in tree.body
                       if isinstance(item, ast.Assign) and
                       any(getattr(target, "id", None) == "JS" for target in item.targets))
        setup = r"""
const assert=require('node:assert/strict');
const GB_LONG_BACKTEST_UI_ENABLED=true;
const document={hidden:false};
let epoch=7,serverLimit=732,serverAvailable=true,deferCapability=false;
const requests=[],pending=[],capabilityPending=[];
function node(tag,text){
 return {tag,textContent:text,children:[],value:'',validity:{valid:true},isConnected:true,
  disabled:false,open:false,min:'',max:'',get firstElementChild(){return this.children[0];},
  append(...items){this.children.push(...items);},replaceChildren(...items){this.children=[...items];},
  setAttribute(k,v){this[k]=v;},getClientRects(){return [1];}};
}
function savedBacktestPanel(){const panel=node('details','');panel.append(node('summary','Legacy'));return panel;}
const identity={strategy_id:'known',snapshot_hash:'f'.repeat(64),instrument:'BN'};
function api(path,body){
 requests.push({path,body});
 if(path.endsWith('/capability')){const capability={available:serverAvailable,max_calendar_days:serverLimit,
  latest_completed_day:'2026-12-31',saved_first:'2024-10-01',saved_last:'2026-12-31',
  source:'existing_archive',execution_eligible:false,live_orders_enabled:false};
  return deferCapability?new Promise(resolve=>capabilityPending.push(()=>resolve(capability))):Promise.resolve(capability);}
 if(path.endsWith('/list'))return Promise.resolve({items:[],next:null});
 return new Promise((resolve,reject)=>pending.push({resolve,reject,body}));
}
function start(window=null){const panel=savedBacktestPanel(identity,null,null,window);panel.open=true;panel.ontoggle();return panel;}
const flush=()=>new Promise(setImmediate);
"""
        scenario = r"""
(async()=>{
 const panel=start({first:'2024-10-01',last:'2026-12-31'});await flush();
 const form=panel.children[1].children[0],first=form.children[0].children[0],last=form.children[1].children[0],hint=form.children[2],run=form.children[3];
 assert.equal(first.value,'2024-10-01');assert.equal(last.value,'2026-12-31');last.onchange();
 assert.equal(run.disabled,true,'732 admitted dates must not silently accept 822');
 assert.match(hint.textContent,/822 inclusive calendar dates/);
 assert.match(hint.textContent,/no dates will be trimmed/);
 assert.equal(first.value,'2024-10-01');assert.equal(last.value,'2026-12-31');
 await form.onsubmit({preventDefault(){}});assert.equal(pending.length,0);
 await panel.gbStartExactDraftBacktest({first:'2024-10-01',last:'2026-12-31'});
 assert.equal(pending.length,0,'explicit Builder action cannot bypass 732 admission');
 // Simulate a new strictly larger capability only after server admission.
 serverLimit=822;panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();await flush();
 assert.equal(run.disabled,false,'exact 822-day input admitted by verified capability');
 const submit=form.onsubmit({preventDefault(){}});await flush();assert.equal(pending.length,1);
 assert.equal(pending[0].body.first,'2024-10-01');assert.equal(pending[0].body.last,'2026-12-31');
 assert.equal(pending[0].body.strategy_id,'known');
 assert.equal(first.disabled,true);assert.equal(last.disabled,true);
 last.onchange();await form.onsubmit({preventDefault(){}});assert.equal(pending.length,1,'no duplicate during submission');
 pending[0].reject(Error('worker_unavailable'));await submit;
 // Capability never authorizes a date outside its saved strategy bounds.
 first.value='2024-09-30';last.value='2026-12-30';first.onchange();assert.equal(run.disabled,true);
 first.value='2024-10-01';last.value='2026-12-31';first.onchange();
 // Reopening after readiness withdraws must deny submission even if the old dates remain.
 serverAvailable=false;serverLimit=null;panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();await flush();
 assert.equal(run.disabled,true);
 serverAvailable=true;serverLimit='822';panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();await flush();
 assert.equal(run.disabled,true,'invalid capability cannot authorize');
 serverLimit=823;panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();await flush();
 assert.equal(run.disabled,true,'unreviewed wider capability cannot authorize');
 // A late earlier ready reply cannot re-enable a now-withdrawn capability.
 deferCapability=true;serverLimit=822;panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();await flush();
 serverAvailable=false;serverLimit=null;panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();await flush();
 capabilityPending[1]();await flush();assert.equal(run.disabled,true);
 capabilityPending[0]();await flush();assert.equal(run.disabled,true,'stale ready response ignored');
 // Opening the exact draft dates is still read-only. One actual Builder
 // Backtest click (and a double-click during capability check) queues once.
 deferCapability=false;serverAvailable=true;serverLimit=822;
 const exact={first:'2024-10-01',last:'2026-12-31'},draft=start(exact);await flush();
 assert.equal(pending.length,1,'ordinary panel open did not queue');
 const draftForm=draft.children[1].children[0],draftFirst=draftForm.children[0].children[0];
 deferCapability=true;
 const one=draft.gbStartExactDraftBacktest(exact),two=draft.gbStartExactDraftBacktest(exact);
 assert.equal(one,two);await draftForm.onsubmit({preventDefault(){}});assert.equal(pending.length,1);
 capabilityPending.at(-1)();await flush();assert.equal(pending.length,2);
 const submitted=pending.at(-1),b=submitted.body;
 assert.equal(b.first,exact.first);assert.equal(b.last,exact.last);assert.equal(b.strategy_id,'known');
 submitted.resolve({...b,instrument:'BN',state:'succeeded',phase:'completed',result_available:false,execution_eligible:false,live_orders_enabled:false});
 assert.equal(await one,true);assert.equal(await two,true);
 assert.equal(await draft.gbStartExactDraftBacktest(exact),true);assert.equal(pending.length,2,'same retained run did not queue a second job');
 // Editing the date or leaving the panel while admission is still
 // pending must never turn the prior explicit intent into a new job.
 deferCapability=false;const editing=start(exact);await flush();
 deferCapability=true;const edited=editing.gbStartExactDraftBacktest(exact);
 const editingFirst=editing.children[1].children[0].children[0].children[0];
 editingFirst.value='2024-10-02';editingFirst.onchange();capabilityPending.at(-1)();
 assert.equal(await edited,false);assert.equal(pending.length,2);
 deferCapability=false;const closing=start(exact);await flush();
 deferCapability=true;const stale=closing.gbStartExactDraftBacktest(exact);
 closing.open=false;closing.ontoggle();capabilityPending.at(-1)();
 assert.equal(await stale,false);assert.equal(pending.length,2);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=setup + handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)

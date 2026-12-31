"""Actual saved Backtest archive retry and exact unavailable diagnostics."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestCoverageRetryUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for saved Backtest UI checks")
    def test_manual_retry_releases_busy_and_preserves_exact_scope(self):
        source = Path(__file__).parent / "gb_backend/web/desk/client.py"
        tree = ast.parse(source.read_text())
        handler = next(ast.literal_eval(item.value) for item in tree.body
                       if isinstance(item, ast.Assign) and
                       any(getattr(target, "id", None) == "BACKTEST_JS" for target in item.targets))
        scenario = r"""
const assert=require('node:assert/strict');
let epoch=9;
function node(tag,text){
 return {tag,_text:text,children:[],value:'',validity:{valid:true},disabled:false,isConnected:true,
  get textContent(){return this._text;},set textContent(text){this._text=text;this.children=[];},
  append(...items){this.children.push(...items);},replaceChildren(...items){this._text='';this.children=[...items];},
  setAttribute(k,v){this[k]=v;},contains(item){return this.children.includes(item);}};
}
const requests=[],id={strategy_id:'known',snapshot_hash:'f'.repeat(64),instrument:'BN'};
const identity=scope=>({...id,archive_source:scope.archive_source,archive_end:scope.archive_end,
  execution_eligible:false,live_orders_enabled:false});
const verified=scope=>({...identity(scope),state:'verified',max_days:2,coverage_token:'a'.repeat(64),through_date:'2026-11-23'});
function api(path,scope){return new Promise((resolve,reject)=>requests.push({path,scope,resolve,reject}));}
const row=node('div',''),panel=savedBacktestPanel(id,row);row.append(panel);panel.open=true;
const form=panel.children[1],archive=form.children[0].children[0],cutoff=form.children[1].children[0],
  line=form.children[3],days=form.children[4].children[0],run=form.children[5],
  retry=form.children.find(x=>x.tag==='button'&&x.textContent==='Check archive availability');
const flush=async()=>{for(let i=0;i<6;i++)await Promise.resolve();};
(async()=>{
 assert.ok(retry,'open Backtest must expose manual archive check');
 panel.ontoggle();assert.equal(requests.length,1);assert.equal(retry.disabled,true);assert.equal(run.disabled,true);
 // Even repeated clicks and close/reopen of exact same selection cannot
 // duplicate an in-flight check. A different explicit scope can supersede.
 retry.onclick();panel.open=false;panel.ontoggle();panel.open=true;panel.ontoggle();
 assert.equal(requests.length,1);
 requests[0].reject(Error('rate_limited'));await flush();
 assert.equal(retry.disabled,false);assert.equal(run.disabled,true);assert.equal(days.disabled,true);
 assert.match(line.textContent,/Backtest service is busy/);
 retry.onclick();assert.equal(requests.length,2);assert.equal(retry.disabled,true);
 retry.onclick();assert.equal(requests.length,2);
 const noArchive={...identity(requests[1].scope),state:'unavailable',
  reason:'no_complete_exact_option_archive_in_checked_window',checked_first:'2026-10-25',checked_last:'2026-11-23'};
 requests[1].resolve(noArchive);await flush();
 assert.match(line.textContent,/No complete archived contract evidence/);
 assert.match(line.textContent,/2026-10-25 → 2026-11-23/);
 assert.equal(retry.disabled,false);assert.equal(run.disabled,true);
 retry.onclick();const stale=requests[2];assert.equal(retry.disabled,true);
 cutoff.value='2026-11-20';cutoff.onchange();const next=requests[3];
 assert.equal(next.scope.archive_end,'2026-11-20');assert.equal(retry.disabled,true);
 stale.resolve(noArchive);await flush();
 assert.equal(retry.disabled,true);assert.equal(run.disabled,true);
 assert.match(line.textContent,/Checking stored trading sessions/);
 next.resolve(verified(next.scope));await flush();
 assert.equal(retry.disabled,false);assert.equal(run.disabled,false);assert.equal(days.disabled,false);
 assert.match(line.textContent,/Available: 2 trading days/);
 // Invalid date is local and never triggers another API check.
 cutoff.validity.valid=false;cutoff.value='invalid';cutoff.onchange();
 assert.equal(run.disabled,true);assert.equal(retry.disabled,false);
 retry.onclick();assert.equal(requests.length,4);assert.match(line.textContent,/valid archive cutoff/);
 cutoff.validity.valid=true;cutoff.value='2026-11-20';cutoff.onchange();
 requests[4].resolve(verified(requests[4].scope));await flush();
 assert.equal(run.disabled,false);
 const currentRun=form.onsubmit({preventDefault(){}});
 const runReq=requests[5];assert.ok(runReq.path.endsWith('/saved'));
 assert.equal(retry.disabled,true);retry.onclick();assert.equal(requests.length,6);
 runReq.resolve({...identity(runReq.scope),backtest_performed:false,result:null,dataset:{scope:{},gaps:[]}});
 await currentRun;
 assert.equal(retry.disabled,false);assert.equal(run.disabled,false);
 assert.equal(requests.filter(x=>x.path.endsWith('/saved')).length,1);
 console.log('Backtest manual archive check reason/date, no duplicate and scope guards PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

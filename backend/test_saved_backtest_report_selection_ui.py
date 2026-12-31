"""The visible saved Backtest report follows the latest explicit selection."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestReportSelectionUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for saved Backtest UI checks")
    def test_history_and_explicit_run_response_order(self):
        source = Path(__file__).parent / "gb_backend/web/desk/client.py"
        tree = ast.parse(source.read_text())
        handler = next(ast.literal_eval(item.value) for item in tree.body
                       if isinstance(item, ast.Assign) and
                       any(getattr(target, "id", None) == "BACKTEST_JS" for target in item.targets))
        scenario = r"""
const assert=require('node:assert/strict');
let epoch=7,evidence=null;
function node(tag,text){
 return {tag,_text:text,children:[],value:'',validity:{valid:true},disabled:false,isConnected:true,
  get textContent(){return this._text;},set textContent(text){this._text=text;this.children=[];},
  append(...items){this.children.push(...items);},replaceChildren(...items){this._text='';this.children=[...items];},
  setAttribute(k,v){this[k]=v;},contains(item){return this===item||this.children.some(c=>c===item||c?.contains?.(item));}};
}
function labTable(){}
const id={strategy_id:'recorded-identity',snapshot_hash:'f'.repeat(64),instrument:'BN'};
const requests=[];
function api(path,scope){
 if(path.endsWith('/coverage'))return Promise.resolve({...id,archive_end:scope.archive_end,archive_source:scope.archive_source,
  state:'verified',max_days:5,coverage_token:'a'.repeat(64),through_date:'2026-11-23',
  execution_eligible:false,live_orders_enabled:false});
 return new Promise((resolve,reject)=>requests.push({path,scope,resolve,reject}));
}
function receipt(run,scope={}){
 return {...id,run_id:run,archive_source:scope.archive_source||'existing_archive',backtest_performed:true,
  execution_eligible:false,live_orders_enabled:false,dataset:{scope:{},spot_rows:12,option_rows:20},
  result:{trades:[],stats:{all:{n:0,net:0,win:0,dd:0}},meta:{days:scope.days||1}}};
}
function list(ids){return {items:ids.map(run_id=>({run_id,created_at:'fixture',stats:{net:0}}))};}
function gbAcceptVisibleBacktest(identity,r,panel){evidence={identity,panel,run:r.run_id};}
function gbForgetVisibleBacktest(panel){if(evidence?.panel===panel)evidence=null;}
const row=node('div',''),panel=savedBacktestPanel(id,row);row.append(panel);panel.open=true;
const form=panel.children[1],days=form.children[4].children[0],run=form.children[5],output=panel.children[2];
const showHistory=panel.children[3].children[0],history=panel.children[3].children[1];
const submit=()=>form.onsubmit({preventDefault(){}});
const last=()=>requests.at(-1),flush=async()=>{for(let i=0;i<5;i++)await Promise.resolve();};
const open=id=>history.children.find(b=>b.textContent?.endsWith(' · '+id));
const assertRun=runId=>{assert.equal(evidence?.run,runId);assert.ok(output.children.some(c=>c.textContent?.startsWith('Automatically saved run '+runId)));};
(async()=>{
 panel.ontoggle();await flush();assert.equal(run.disabled,false);
 // The second history refresh owns the list even if the earlier refresh
 // fails or returns later from the server.
 const listA=showHistory.onclick(),oldList=last(),listB=showHistory.onclick(),newList=last();
 newList.resolve(list(['A','B']));await listB;
 oldList.resolve(list(['old']));await listA;
 assert.ok(open('A'));assert.ok(open('B'));assert.equal(open('old'),undefined);
 const oldFailure=showHistory.onclick(),oldFailReq=last(),newRefresh=showHistory.onclick(),newReq=last();
 newReq.resolve(list(['A','B']));await newRefresh;
 oldFailReq.reject(Error('old list failure'));await oldFailure;
 assert.ok(open('A'));assert.ok(open('B'));
 // Selection B wins despite a delayed A result or error.
 const a=open('A').onclick(),reqA=last(),b=open('B').onclick(),reqB=last();
 reqB.resolve(receipt('B'));await b;assertRun('B');
 reqA.resolve(receipt('A'));await a;assertRun('B');
 const a2=open('A').onclick(),reqA2=last(),b2=open('B').onclick(),reqB2=last();
 reqB2.resolve(receipt('B'));await b2;reqA2.reject(Error('old report timeout'));await a2;assertRun('B');
 // A newer explicit run beats an earlier historical read.
 const historical=open('A').onclick(),historicalReq=last(),fresh=submit(),freshReq=last();
 assert.ok(freshReq.path.endsWith('/saved'));
 freshReq.resolve(receipt('Fresh',freshReq.scope));await fresh;assertRun('Fresh');
 historicalReq.resolve(receipt('A'));await historical;assertRun('Fresh');
 // An explicitly selected historical report can win while a previous
 // execution completes; completion must not erase newer evidence.
 const pending=submit(),pendingReq=last(),latest=open('B').onclick(),latestReq=last();
 latestReq.resolve(receipt('B'));await latest;assertRun('B');
 pendingReq.resolve(receipt('Other',pendingReq.scope));await pending;assertRun('B');assert.equal(run.disabled,false);
 const failureRun=submit(),failureReq=last(),latestAfter=open('A').onclick(),latestAfterReq=last();
 latestAfterReq.resolve(receipt('A'));await latestAfter;failureReq.reject(Error('old run timeout'));await failureRun;assertRun('A');
 // Changes to verified scope invalidate pending historical reads as well.
 const stale=open('B').onclick(),staleReq=last();
 days.value='2';days.oninput();
 staleReq.resolve(receipt('B'));await stale;assert.equal(evidence,null);assert.equal(output.children.length,0);
 // Wrong receipt remains rejected and no previously selected report is
 // exposed as current Advisor evidence.
 const wrong=open('A').onclick(),wrongReq=last();
 wrongReq.resolve(receipt('B'));await wrong;
 assert.equal(evidence,null);assert.match(output.textContent,/Saved run ID mismatch/);
 console.log('Saved backtest history selection and explicit request race PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

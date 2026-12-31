"""Explicit session-local comparison of immutable saved Backtest reports."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestPinnedComparisonUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for saved Backtest UI checks")
    def test_exact_same_revision_pinned_comparison(self):
        source = Path(__file__).parent / "gb_backend/web/desk/client.py"
        tree = ast.parse(source.read_text())
        handler = next(ast.literal_eval(item.value) for item in tree.body
                       if isinstance(item, ast.Assign) and
                       any(getattr(target, "id", None) == "BACKTEST_JS" for target in item.targets))
        scenario = r"""
const assert=require('node:assert/strict');
let epoch=7,evidence=null,uuidCounter=0;
const crypto={randomUUID:()=> '00000000-0000-4000-8000-'+String(++uuidCounter).padStart(12,'0')};
function node(tag,text){
 return {tag,_text:text,children:[],value:'',validity:{valid:true},disabled:false,isConnected:true,
  get textContent(){return this._text;},set textContent(text){this._text=text;this.children=[];},
  append(...items){this.children.push(...items);},replaceChildren(...items){this._text='';this.children=[...items];},
  classList:{add(){}},get lastElementChild(){return this.children.at(-1);},
  setAttribute(k,v){this[k]=v;},contains(item){return this===item||this.children.some(c=>c===item||c?.contains?.(item));}};
}
function labTable(host,headers,rows){
 const table=node('table','');table.headers=headers;table.rows=rows;host.append(table);
}
const id={strategy_id:'recorded-identity',snapshot_hash:'f'.repeat(64),instrument:'BN'};
const requests=[];
function api(path,scope){
 if(path.endsWith('/coverage'))return Promise.resolve({...id,archive_end:scope.archive_end,archive_source:scope.archive_source,
  state:'verified',max_days:5,coverage_token:'a'.repeat(64),through_date:'2026-11-23',
  execution_eligible:false,live_orders_enabled:false});
 return new Promise((resolve,reject)=>requests.push({path,scope,resolve,reject}));
}
function receipt(run,scope={}){
 return {...id,run_id:scope.run_id||run,archive_source:scope.archive_source||'existing_archive',backtest_performed:true,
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
 const ids=[1,2,3,4,5].map(n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0'));
 function walk(n){return [n,...n.children.flatMap(walk)];}
 function byText(text,root=output){return walk(root).find(n=>n.textContent===text);}
 function table(){return walk(output).find(n=>n['aria-label']==='Retained completed reports comparison');}
 function report(run,net=0){
  const r=receipt(run);
  r.dataset={dataset_sha256:'a'.repeat(64),scope:{instrument:'BN',first:'2026-01-01',last:'2026-01-02',spot_source:'upstox_spot',option_archive:'upstox_option'},spot_rows:750,option_rows:750};
  r.result={trades:[{date:'2026-01-01',net:net},{date:'2026-01-02',net:0}],
   stats:{all:{n:2,wins:net>0?1:0,losses:net<0?1:0,flat:net===0?2:1,gross:net+2,costs:2,net,dd:net<0?net:0,drawdown_basis:'trade_list_cumulative_pnl',pf:99,win:100}},
   meta:{from:'2026-01-01',to:'2026-01-02',days:2},report:{settings_sha256:'b'.repeat(64),archive:{dataset_sha256:'c'.repeat(64)}}};
  return r;
 }
 async function refreshHistory(){
  const action=showHistory.onclick();last().resolve(list(ids));await action;
 }
 async function reopen(run,r){
  const action=open(run).onclick(),req=last();req.resolve(r);await action;
  assertRun(run);
 }
 function values(field){return table().rows.find(row=>row[0]===field).slice(1);}
 const pin=()=>byText('Pin this completed report for comparison').onclick();
 const clear=byText('Clear pinned Backtest report',panel);
 assert.ok(clear,'No retained report comparison control exists');
 const status=()=>walk(panel).find(n=>n.textContent?.startsWith('Pinned completed run ')||n.textContent==='No completed report pinned for comparison.').textContent;
 await refreshHistory();
 const first=report(ids[0],0);await reopen(ids[0],first);
 assert.equal(table(),undefined);const before=requests.length;
 assert.ok(clear.disabled);pin();assert.equal(requests.length,before);assert.equal(clear.disabled,false);
 assert.match(status(),new RegExp(ids[0]));
 assert.ok(byText('Pinned current completed report. Open another saved report for comparison.'));
 // The pin copied primitive evidence; an accidental caller mutation does not
 // alter its immutable displayed values.
 first.result.stats.all.net=999;
 await reopen(ids[1],report(ids[1],-7));
 assert.ok(byText('Recorded scope matches across the retained fields.'));
 assert.deepEqual(values('Run ID'),[ids[0],ids[1]]);
 assert.deepEqual(values('Net ₹'),['0','-7']);
 assert.deepEqual(values('Recorded drawdown ₹'),['0','-7']);
 assert.deepEqual(values('Winning / losing / flat trades'),['0 / 0 / 2','0 / 1 / 1']);
 assert.deepEqual(values('Model settings hash'),['b'.repeat(64),'b'.repeat(64)]);
 assert.ok(!table().rows.some(r=>/Profit factor|Win %|Delta/i.test(r[0])));
 const changed=report(ids[2],5);changed.archive_source='private_legacy';
 changed.dataset.scope.spot_source='owner_private_upstox';changed.dataset.scope.last='2026-01-03';
 changed.dataset.dataset_sha256='d'.repeat(64);
 await reopen(ids[2],changed);assert.ok(byText('Recorded scope differs across the retained fields.'));
 assert.deepEqual(values('Archive source'),['Upstox stored index · Upstox exact archived options','Personal Upstox stored index · Personal legacy archived options']);
 const unknown=report(ids[3],0);delete unknown.result.report;delete unknown.dataset.dataset_sha256;delete unknown.result.stats.all.dd;
 await reopen(ids[3],unknown);assert.ok(byText('Recorded scope unknown: one or more required fields were not retained.'));
 assert.deepEqual(values('Model archive hash'),['c'.repeat(64),'Unavailable']);
 assert.deepEqual(values('Recorded drawdown ₹'),['0','Unavailable']);
 clear.onclick();assert.equal(table(),undefined);assert.ok(clear.disabled);
 assert.equal(status(),'No completed report pinned for comparison.');
 await reopen(ids[1],report(ids[1],-7));assert.equal(table(),undefined);
 pin();const foreignAction=open(ids[2]).onclick(),foreign=report(ids[2],123);
 foreign.strategy_id='other-owner-revision';last().resolve(foreign);await foreignAction;
 assert.equal(table(),undefined);assert.match(output.textContent,/Invalid historical result scope/);
 clear.onclick();assert.ok(clear.disabled);
 await reopen(ids[1],report(ids[1],-7));
 // Ignore a button from a replaced report; it must never provide a new pin.
 const oldPin=byText('Pin this completed report for comparison');
 await reopen(ids[2],changed);oldPin.onclick();assert.ok(clear.disabled);
 pin();assert.match(status(),new RegExp(ids[2]));
 panel.open=false;panel.ontoggle();assert.ok(clear.disabled);
 assert.equal(status(),'No completed report pinned for comparison.');
 panel.open=true;panel.ontoggle();await flush();
 await reopen(ids[4],report(ids[4],12));pin();assert.equal(clear.disabled,false);
 const stalePin=byText('Pin this completed report for comparison');epoch++;
 stalePin.onclick();assert.ok(clear.disabled);assert.equal(status(),'No completed report pinned for comparison.');
 // A new panel/report selection in the changed epoch cannot read the old pin.
 await refreshHistory();await reopen(ids[1],report(ids[1],-7));assert.equal(table(),undefined);
 pin();row.isConnected=false;byText('Pin this completed report for comparison').onclick();assert.ok(clear.disabled);
 assert.ok(requests.every(r=>r.path.endsWith('/reports')||r.path.endsWith('/report')),'comparison must not request any source or new run');
 console.log('Saved Backtest same-revision pinned comparison PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

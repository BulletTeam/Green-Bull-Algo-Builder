"""One saved Results Advisor UI: explicit read-only action and receipt fences."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node required")
class SavedAdvisorUITests(unittest.TestCase):
    def test_explicit_case_scope_and_stale_receipt(self):
        source = Path(__file__).parent / "gb_backend/web/desk/client.py"
        tree = ast.parse(source.read_text())
        handler = next(ast.literal_eval(item.value) for item in tree.body
                       if isinstance(item, ast.Assign) and
                       any(getattr(target, "id", None) == "BACKTEST_JS" for target in item.targets))
        scenario = r"""
const assert=require('node:assert/strict');
let epoch=3,visible=true,duration=2,coverage={coverage_token:'a'.repeat(64)},available=true;
function node(tag,text){
 return {tag,_text:text,children:[],value:'',open:false,disabled:false,classList:{add(){}},
  get textContent(){return this._text+this.children.map(c=>c.textContent??'').join(' ');},
  set textContent(text){this._text=text;this.children=[];},
  append(...items){this.children.push(...items);},replaceChildren(...items){this._text='';this.children=[...items];},
  setAttribute(k,v){this[k]=v;},get lastElementChild(){return this.children.at(-1);}};
}
function Option(text,value){return {textContent:text,value};}
function labTable(host,labels,rows){const t=node('table',JSON.stringify({labels,rows}));host.append(t);}
const id={strategy_id:'fixture-revision',snapshot_hash:'f'.repeat(64),instrument:'BN'};
const requests=[],pending=[];
function api(path,body){
 requests.push({path,body});
 if(path.endsWith('/review'))return Promise.resolve({...id,execution_eligible:false,live_orders_enabled:false,
  cases:[{case_index:0,enabled:false,trigger:'time',legs:[{}]},{case_index:2,enabled:true,trigger:'cond',legs:[{},{}]}]});
 if(path.endsWith('/advisor'))return new Promise(resolve=>pending.push({resolve,body}));
 throw Error('Unexpected route');
}
const scope={current:()=>visible,usable:()=>available,selection:()=>({strategy_id:id.strategy_id,snapshot_hash:id.snapshot_hash,archive_source:'existing_archive',archive_end:'2025-10-31'}),
 days:()=>duration,coverage:()=>coverage,backtestBusy:()=>false,updateBacktest(){}};
const advisor=savedAdvisorPanel(id,scope),root=advisor.root,load=root.children[2],choice=root.children[3].children[0],run=root.children[4],result=root.children[5];
const stats={n:60,net:3000,dd:10,pf:2},pack={all:stats,train:{...stats,n:40},test:{...stats,n:20}};
function receipt(body){
 return {...id,archive_source:body.archive_source,archive_end:body.archive_end,days:body.days,case_index:body.case_index,
  state:'completed',execution_eligible:false,live_orders_enabled:false,dataset:{dataset_sha256:'b'.repeat(64)},
  advisor:{engine:'GB-QAI v4',assistant:{name:'GB AI',llm_used:false},execution_eligible:false,analysis_scope:{case_index:body.case_index},base:pack,
   profiles:['safe','bal','agg'].map(key=>({key,pack,changes:[{label:'TP',from:10,to:20}]})),
   promotion_gate:{status:'SANDBOX',message:'Historical proof only',execution_eligible:false,checks:[{rule:'Held out',ok:false,value:'Unavailable'}]}}};
}
(async()=>{
 assert.equal(requests.length,0);root.open=true;root.ontoggle();assert.equal(requests.length,0);
 assert.equal(run.disabled,true);await load.onclick();
 assert.equal(requests.length,1);assert.equal(requests[0].path,'/api/workspace/strategies/review');
 assert.equal(choice.children.length,2);assert.equal(choice.children[1].value,'2');assert.equal(run.disabled,true);
 choice.value='2';choice.onchange();assert.equal(run.disabled,false);
 const first=run.onclick();assert.equal(requests.length,2);
 assert.deepEqual(pending[0].body,{strategy_id:id.strategy_id,snapshot_hash:id.snapshot_hash,archive_source:'existing_archive',archive_end:'2025-10-31',days:2,coverage_token:'a'.repeat(64),case_index:2});
 assert.equal(advisor.activeJob(),true);duration=3;advisor.clear();duration=2;advisor.clear();
 pending[0].resolve(receipt(pending[0].body));await first;assert.equal(result.children.length,0);
 const second=run.onclick();pending[1].resolve({...receipt(pending[1].body),snapshot_hash:'e'.repeat(64)});await second;
 assert.match(result.textContent,/Invalid Advisor research receipt/);
 const third=run.onclick();pending[2].resolve(receipt(pending[2].body));await third;
 assert.match(result.textContent,/3000/);assert.match(result.textContent,/TRAIN/);assert.match(result.textContent,/proposed changes, not applied/);
 assert.match(result.textContent,/SANDBOX/);assert.match(result.textContent,/no local\/external LLM used/);
 const fourth=run.onclick();visible=false;advisor.clear();pending[3].resolve(receipt(pending[3].body));await fourth;
 assert.equal(result.children.length,0);visible=true;advisor.refresh();
 const fifth=run.onclick();pending[4].resolve({...receipt(pending[4].body),state:'unavailable',reason:'advisor_insufficient_total_trades',advisor:null,sample:{total_trades:2,min_total_trades:40,min_train_trades:25,PRIVATE_VALUE:1}});await fifth;
 assert.match(result.textContent,/advisor insufficient total trades/);assert.match(result.textContent,/total trades: 2/);
 assert.ok(result.textContent.includes('min total trades: 40')&&!result.textContent.includes('PRIVATE_VALUE'));
 assert.ok(requests.every(r=>['/api/workspace/strategies/review','/api/workspace/backtest/advisor'].includes(r.path)));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                             capture_output=True, timeout=15)
        self.assertEqual(run.returncode, 0, run.stderr)

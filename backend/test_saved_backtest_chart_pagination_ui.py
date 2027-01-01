"""Exact retained Backtest chart page identity and deferred response isolation."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestChartPaginationTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for actual Quant Results handler")
    def test_page_change_rejects_deferred_chart_and_stale_buttons(self):
        root = Path(__file__).parent / "gb_backend/web/desk"
        def script(path, key):
            tree = ast.parse(path.read_text())
            return next(ast.literal_eval(item.value) for item in tree.body if isinstance(item, ast.Assign)
                        and any(getattr(target, "id", None) == key for target in item.targets))
        backtest = script(root / "client.py", "BACKTEST_JS")
        host = script(root / "routes.py", "_QUANT_BUILDER_HOST")
        scenario = r"""

const assert=require('node:assert/strict');
function node(tag,text=''){
 return {tag,_text:text,children:[],value:'',validity:{valid:true},disabled:false,isConnected:true,hidden:false,
  get textContent(){return this._text;},set textContent(t){this._text=t;this.children=[];},
  get lastElementChild(){return this.children.at(-1);},classList:{add(){}},
  append(...items){this.children.push(...items);},replaceChildren(...items){this._text='';this.children=[...items];},
  setAttribute(k,v){this[k]=v;},contains(item){return this===item||this.children.some(c=>c===item||c?.contains?.(item));},
  focus(){},scrollIntoView(){}};
}
function labTable(host,headers,rows){const table=node('table');table.headers=headers;table.rows=rows;host.append(table);}
const elements=new Map(['quantResultsChoice','quantResultsReport','quantResultsStatus','quantBuilderBacktest','quantResultsRefresh','quantCopilotOpen'].map(id=>[id,node('div')]));
const document={getElementById:id=>elements.get(id),querySelectorAll:()=>[]};
function Option(label,value){return {label,value};}
const choice=elements.get('quantResultsChoice'),results=elements.get('quantResultsReport');
let epoch=1,scopeRevision=0,builderScope=null,managedViewer=null,user=null,gbChatPage='res',items=new Map(),gbBacktestEvidence=null;
let busy=false,savedRevision=null,dirty=false;const managedBuilder=true,editor={hidden:false};
const names={BN:'Bank Nifty',N50:'Nifty 50'},actions={querySelector:()=>null},label={focus(){}},library={value:''},copyLegs={disabled:false};
function gbCloseBuilderChat(){}function gbOpenBuilderChat(){}function gbChatContextLabel(){}
const gbChatPanel={hidden:true};
function toastMsg(){}function clear(){epoch++;user=null;items.clear();editor.hidden=true;}
async function boot(){}async function refreshLibrary(){}async function loadSavedRevision(){}
function gbAcceptVisibleBacktest(identity,r,panel){gbBacktestEvidence={identity,run:r.run_id,panel};}
function gbForgetVisibleBacktest(panel){if(gbBacktestEvidence?.panel===panel)gbBacktestEvidence=null;}
const requests=[];
function api(path,scope){
 if(path.endsWith('/coverage'))return Promise.resolve({...scope,instrument:items.get(scope.strategy_id)?.instrument||'BN',
  state:'verified',max_days:1,through_date:'2026-01-02',coverage_token:'f'.repeat(64),execution_eligible:false,live_orders_enabled:false});
 return new Promise((resolve,reject)=>requests.push({path,scope,resolve,reject}));
}
const rowA={strategy_id:'11111111-1111-4111-8111-111111111111',snapshot_hash:'a'.repeat(64),name:'Alpha',instrument:'BN'};
const rowB={strategy_id:'22222222-2222-4222-8222-222222222222',snapshot_hash:'b'.repeat(64),name:'Beta',instrument:'N50'};
const runA='33333333-3333-4333-8333-333333333333',runB='44444444-4444-4444-8444-444444444444';
function report(row,run,net){
 return {strategy_id:row.strategy_id,snapshot_hash:row.snapshot_hash,instrument:row.instrument,run_id:run,
  archive_source:'existing_archive',backtest_performed:true,execution_eligible:false,live_orders_enabled:false,
  dataset:{dataset_sha256:'c'.repeat(64),scope:{instrument:row.instrument,first:'2026-01-01',last:'2026-01-02',spot_source:'upstox_spot',option_archive:'upstox_option'}},
  result:{trades:[{date:'2026-01-01',net}],stats:{all:{n:1,wins:net>0?1:0,losses:net<0?1:0,flat:net===0?1:0,gross:net+2,costs:2,net,dd:Math.min(0,net),drawdown_basis:'trade_list_cumulative_pnl'}},
   meta:{from:'2026-01-01',to:'2026-01-02',days:2},report:{settings_sha256:row.snapshot_hash,archive:{dataset_sha256:'d'.repeat(64)}}}};
}
const flush=async()=>{for(let i=0;i<6;i++)await Promise.resolve();};
function walk(n){return [n,...n.children.flatMap(walk)];}
function byText(root,t){return walk(root).find(n=>n.textContent===t);}
function byPrefix(root,t){return walk(root).find(n=>n.textContent?.startsWith(t));}
function table(root){return walk(root).find(n=>n['aria-label']==='Retained cross-revision completed reports comparison');}
function cmpValue(root,key){return table(root).rows.find(r=>r[0]===key).slice(1);}
function installOwner(uid,role='owner'){
 quantBuilder.bind({uid,username:uid,role});user={uid,username:uid,role};editor.hidden=false;gbChatPage='res';
 items=new Map([[rowA.strategy_id,rowA],[rowB.strategy_id,rowB]]);
}
async function select(row){
 choice.value=row.strategy_id;choice.onchange();
 const panel=results.children[0];assert.ok(panel?.open);panel.ontoggle();await flush();return panel;
}
async function reopen(panel,row,run,r=report(row,run,0)){
 const history=byText(panel,'Saved completed backtest reports'),list=history.onclick();
 requests.at(-1).resolve({items:[{run_id:run,created_at:'fixture',stats:{net:0}}]});await list;
 const button=walk(panel).find(n=>n.tag==='button'&&n.textContent?.endsWith(' · '+run));
 const action=button.onclick();requests.at(-1).resolve(r);await action;
 assert.equal(gbBacktestEvidence?.run,run);
}
const pin=panel=>byText(panel,'Pin for cross-revision comparison');
const status=panel=>walk(panel).find(n=>n.textContent?.startsWith('Cross-revision pin: ')||n.textContent==='No cross-revision report pinned.').textContent;
(async()=>{
 installOwner('alice');
 const panel=await select(rowA),receipt=report(rowA,runA,0);
 receipt.result.trades=Array.from({length:26},(_,i)=>({date:'2026-01-01',in:'09:'+String(i).padStart(2,'0'),out:'10:00',side:'CE '+(100+i),qty:1,net:0}));
 receipt.result.trades[25]={...receipt.result.trades[25],basket:true,legs:[{act:'BUY',opt:'CE',strike:125,qty:1},{act:'SELL',opt:'PE',strike:120,qty:1}]};
 receipt.result.stats.all.n=26;
 await reopen(panel,rowA,runA,receipt);
 const old=byText(panel,'Trade 1 · Saved chart'),next=byText(panel,'Next trades');assert.ok(old&&next);
 const first=old.onclick(),deferred=requests.at(-1);
 assert.equal(deferred.scope.trade_index,0);
 next.onclick();
 assert.ok(byText(panel,'26–26 / 26'));
 deferred.resolve({spot:[],prem:[]});await first;
 assert.equal(byText(panel,'Recorded historical chart · simulated trade'),undefined,'Stale chart response after page change');
 const n=requests.length;await old.onclick();next.onclick();assert.equal(requests.length,n);assert.ok(byText(panel,'26–26 / 26'));
 const leg2=byText(panel,'Trade 26 · Leg 2 · Saved chart');assert.ok(leg2);
 const second=leg2.onclick(),fresh=requests.at(-1);
 assert.equal(fresh.scope.trade_index,25);assert.equal(fresh.scope.leg_index,1);
 fresh.resolve({spot:[],prem:[]});await second;
 assert.ok(byText(panel,'Recorded trade #26 · 2026-01-01 · 09:25 · CE 125 · Leg 2'));
 assert.ok(byText(panel,'Recorded historical chart · simulated trade'));
 byText(panel,'Previous trades').onclick();
 assert.equal(byText(panel,'Recorded historical chart · simulated trade'),undefined);
 const n2=requests.length;await leg2.onclick();assert.equal(requests.length,n2);
 const retry=byText(panel,'Trade 1 · Saved chart').onclick(),late=requests.at(-1);
 const page2=byText(panel,'Next trades');page2.onclick();late.reject(Error('late chart error'));await retry;
 assert.equal(byPrefix(panel,'late chart error'),undefined);
 const third=byText(panel,'Trade 26 · Leg 1 · Saved chart').onclick(),ownerLate=requests.at(-1);
 installOwner('bob');ownerLate.resolve({spot:[],prem:[]});await third;
 assert.equal(byText(panel,'Recorded historical chart · simulated trade'),undefined);
 console.log('Retained Backtest chart pagination and selected leg identity PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        # Evaluate the exact existing managed host with the actual saved report
        # renderer; the fixture controls only the already user-selected receipts.
        entry = scenario.index("(async()=>{")
        js = backtest + "\n" + scenario[:entry] + "\nconst quantBuilder=(()=>{\n" + host + "\n})();\n" + scenario[entry:]
        completed = subprocess.run(["node", "-"], input=js, text=True, capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

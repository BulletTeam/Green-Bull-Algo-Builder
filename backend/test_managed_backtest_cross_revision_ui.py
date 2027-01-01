"""Actual managed Quant Results cross-revision comparison of retained reports."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class ManagedBacktestCrossRevisionComparisonTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for actual Quant Results handler")
    def test_managed_owner_bound_two_retained_report_reopens(self):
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
 const a=await select(rowA),first=report(rowA,runA,0);
 await reopen(a,rowA,runA,first);
 assert.ok(pin(a),'Managed Results must offer cross-revision pin');
 const before=requests.length,staleButton=pin(a);staleButton.onclick();
 assert.equal(requests.length,before);assert.match(status(a),/Alpha/);
 assert.equal(table(a),undefined);
 first.result.stats.all.net=999; // local immutable primitive pin must not change
 const b=await select(rowB);assert.match(status(b),/Alpha/);
 const beforeStale=requests.length;staleButton.onclick();assert.equal(requests.length,beforeStale);
 await reopen(b,rowB,runB,report(rowB,runB,-7));
 assert.ok(byText(b,'Recorded cross-revision comparison'));
 assert.ok(byText(b,'Recorded scope differs across the retained fields.'));
 assert.deepEqual(cmpValue(b,'Strategy name'),['Alpha','Beta']);
 assert.deepEqual(cmpValue(b,'Strategy ID'),[rowA.strategy_id,rowB.strategy_id]);
 assert.deepEqual(cmpValue(b,'Instrument'),['BN','N50']);
 assert.deepEqual(cmpValue(b,'Net ₹'),['0','-7']);
 assert.ok(!table(b).rows.some(r=>/Profit factor|Win %|Delta/i.test(r[0])));
 byText(b,'Clear cross-revision Backtest pin').onclick();
 assert.equal(table(b),undefined);assert.equal(status(b),'No cross-revision report pinned.');
 staleButton.onclick();assert.equal(status(b),'No cross-revision report pinned.');
 pin(b).onclick();assert.match(status(b),/Beta/);
 quantBuilder.show('home');assert.equal(status(b),'No cross-revision report pinned.');
 gbChatPage='res';const a2=await select(rowA);await reopen(a2,rowA,runA);assert.equal(table(a2),undefined);
 pin(a2).onclick();quantBuilder.suspend();assert.equal(status(a2),'No cross-revision report pinned.');
 installOwner('alice');const b2=await select(rowB);await reopen(b2,rowB,runB);assert.equal(table(b2),undefined);
 pin(b2).onclick();const previousOwnerButton=pin(b2);
 installOwner('bob');const a3=await select(rowA);await reopen(a3,rowA,runA);assert.equal(table(a3),undefined);
 previousOwnerButton.onclick();assert.equal(status(a3),'No cross-revision report pinned.');
 pin(a3).onclick();epoch++;pin(a3).onclick();assert.equal(status(a3),'No cross-revision report pinned.');
 const b3=await select(rowB);await reopen(b3,rowB,runB);pin(b3).onclick();
 quantBuilder.bind({uid:'bob',username:'bob',role:'researcher'});user.role='researcher';
 assert.equal(status(b3),'No cross-revision report pinned.');pin(b3).onclick();assert.equal(status(b3),'No cross-revision report pinned.');
 const a4=await select(rowA);await reopen(a4,rowA,runA);pin(a4).onclick();items.delete(rowA.strategy_id);
 const b4=await select(rowB);await reopen(b4,rowB,runB);assert.equal(status(b4),'No cross-revision report pinned.');
 // A private Desk panel has no managed principal binding and no cross-revision capability.
 items.set(rowA.strategy_id,rowA);const standalone=node('div'),privatePanel=savedBacktestPanel(rowA,standalone);
 standalone.append(privatePanel);privatePanel.open=true;await reopen(privatePanel,rowA,runA);
 assert.equal(pin(privatePanel),undefined);assert.ok(byText(privatePanel,'Pin this completed report for comparison'));
 assert.ok(requests.every(r=>r.path.endsWith('/reports')||r.path.endsWith('/report')),'no extra report/source/run request');
 console.log('Managed same-owner cross-revision retained Backtest comparison PASS');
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

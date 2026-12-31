"""Retained Backtest analytics render only immutable recorded observations."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestRetainedAnalyticsUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for saved Backtest UI checks")
    def test_exact_retained_analytics_reopen(self):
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
const document={createElementNS:(_,tag)=>node(tag,'')};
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
 function walk(n){return [n,...n.children.flatMap(walk)];}
 function byText(text){return walk(output).find(n=>n.textContent===text);}
 function titled(label){return walk(output).find(n=>n['aria-label']===label);}
 function expand(title){
  const summary=byText(title);assert.ok(summary,title);
  const detail=walk(output).find(n=>n.tag==='details'&&n.children.includes(summary));
  assert.ok(detail,title);detail.open=true;detail.ontoggle();return detail;
 }
 function valid(run){
  const r=receipt(run),days=['2026-01-01','2026-01-02','2026-02-02'];
  r.result.trades=days.map((date,i)=>({date,in:'09:30',out:'10:00',side:'BUY CE',qty:30,net:[0,-7,5][i]}));
  r.result.stats.all={n:3,net:-2,win:33.333,dd:-7};
  r.result.equity=[0,-7,-2];
  r.result.monthly=[{k:'2026-01',n:2,gross:-5,costs:2,net:-7},{k:'2026-02',n:1,gross:7,costs:2,net:5}];
  r.result.yearly=[{k:'2026',n:3,gross:2,costs:4,net:-2}];
  r.result.an={adv:{sample_scope:{eligible_days:3,traded_days:3,zero_trade_days:0,exchange_calendar_certified:false,equity_basis:'daily_net_model_pnl'},
    sync:{dates:days,eq:[0,-7,-2],dd:[0,-7,-2],spot:[0,null,-5],benchmark_observed:2,benchmark_base_date:days[0]},
    top_dd:[{from:days[0],trough:days[1],to:null,dd:-7,days:2}],
    heat_slot:[{dow:'বৃহ',slot:'09:15',net:0},{dow:'শুক্র',slot:'09:15',net:-7}],
    heat_month:[{y:'2026',m:1,net:-7},{y:'2026',m:2,net:5}]}};
  return r;
 }
 const historyRequest=showHistory.onclick();last().resolve(list(['valid','invalid','legacy','zero','page','benchmark']));await historyRequest;
 async function reopen(run,r){
  const action=open(run).onclick(),req=last();req.resolve(r);await action;assertRun(run);
  assert.ok(byText('Recorded Backtest analytics'));
 }
 const exact=valid('valid'),original=JSON.stringify(exact);
 await reopen('valid',exact);
 assert.equal(titled('Months retained results'),undefined,'analytics should mount only when opened');
 const periods=expand('Recorded monthly / yearly P&L');
 assert.deepEqual(titled('Months retained results').rows,[['2026-01','2','-5','2','-7'],['2026-02','1','7','2','5']]);
 assert.deepEqual(titled('Years retained results').rows,[['2026','3','2','4','-2']]);
 const countBefore=walk(periods).filter(n=>n.tag==='table').length;periods.open=false;periods.ontoggle();periods.open=true;periods.ontoggle();
 assert.equal(walk(periods).filter(n=>n.tag==='table').length,countBefore);
 expand('Recorded equity / drawdown chart');
 assert.deepEqual(titled('Retained sampled equity and drawdown').rows,[['2026-01-01','0','0','0'],['2026-01-02','-7','-7','Unavailable'],['2026-02-02','-2','-2','-5']]);
 const equityPlot=titled('Recorded cumulative model P&L (₹)');
 assert.ok(equityPlot);assert.deepEqual(equityPlot.children.map(n=>n.tag),['polyline','circle','circle']);
 assert.ok(titled('Recorded drawdown (₹)'));
 expand('Recorded drawdown episodes');
 assert.deepEqual(titled('Retained top drawdown episodes').rows,[['2026-01-01','2026-01-02','Not recovered in retained window','-7','2']]);
 expand('Recorded time / month P&L buckets');
 assert.deepEqual(titled('Retained entry time P&L buckets').rows,[['Thu','09:15','0'],['Fri','09:15','-7']]);
 assert.deepEqual(titled('Retained monthly P&L buckets').rows,[['2026','1','-7'],['2026','2','5']]);
 expand('Recorded per-trade cumulative P/L');
 assert.deepEqual(titled('Retained per-trade cumulative P/L').rows,[['1','2026-01-01','0'],['2','2026-01-02','-7'],['3','2026-02-02','-2']]);
 assert.deepEqual(titled('Recorded trades').headers,['Date','Entry','Exit','Contract','Qty','Net ₹','Liquidity']);
 assert.equal(JSON.stringify(exact),original,'rendering mutated immutable receipt');
 const broken=valid('invalid');
 broken.result.monthly[1].k='2026-01';delete broken.result.yearly;
 broken.result.an.adv.sync.dates[1]=broken.result.an.adv.sync.dates[0];
 delete broken.result.an.adv.top_dd[0].to;broken.result.an.adv.heat_slot[0].net=null;
 broken.result.an.adv.heat_month[1].net='5';broken.result.equity[1]=null;
 await reopen('invalid',broken);
 for(const title of ['Recorded monthly / yearly P&L','Recorded equity / drawdown chart','Recorded per-trade cumulative P/L','Recorded drawdown episodes','Recorded time / month P&L buckets'])expand(title);
 for(const label of ['Months retained results','Years retained results','Retained sampled equity and drawdown','Retained top drawdown episodes','Retained entry time P&L buckets','Retained monthly P&L buckets'])assert.equal(titled(label),undefined);
 assert.ok(byText('Months unavailable in this retained report.'));
 assert.ok(byText('Sampled equity and drawdown unavailable in this retained report.'));
 assert.ok(byText('Per-trade cumulative P/L unavailable in this retained report.'));assert.equal(titled('Retained per-trade cumulative P/L'),undefined);
 const legacy=receipt('legacy');legacy.result.trades=[{date:'2026-01-01'}];
 await reopen('legacy',legacy);expand('Recorded monthly / yearly P&L');expand('Recorded equity / drawdown chart');
 assert.ok(byText('Years unavailable in this retained report.'));
 expand('Recorded per-trade cumulative P/L');assert.ok(byText('Per-trade cumulative P/L unavailable in this retained report.'));
 const zero=receipt('zero');zero.result.monthly=[];zero.result.yearly=[];zero.result.equity=[];
 await reopen('zero',zero);expand('Recorded monthly / yearly P&L');
 assert.ok(byText('No recorded traded months.'));assert.ok(byText('No recorded traded years.'));
 const pages=valid('page');pages.result.trades=Array.from({length:26},(_,i)=>({date:'2026-01-01',net:1,side:'BUY CE'}));
 pages.result.equity=Array.from({length:26},(_,i)=>i+1);
 await reopen('page',pages);expand('Recorded per-trade cumulative P/L');assert.equal(titled('Retained per-trade cumulative P/L').rows.length,25);
 byText('Next equity rows').onclick();assert.equal(titled('Retained per-trade cumulative P/L').rows.length,1);
 assert.deepEqual(titled('Retained per-trade cumulative P/L').rows[0],['26','2026-01-01','26']);
 assert.equal(titled('Recorded trades').rows.length,25);
 const benchmark=valid('benchmark');benchmark.result.an.adv.sync.benchmark_base_date=null;
 await reopen('benchmark',benchmark);expand('Recorded equity / drawdown chart');
 assert.ok(byText('Recorded spot benchmark unavailable; no substitute.'));
 assert.deepEqual(titled('Retained sampled equity and drawdown').rows.map(row=>row[3]),['Unavailable','Unavailable','Unavailable']);
 assert.deepEqual(titled('Recorded cumulative model P&L (₹)').children.map(n=>n.tag),['polyline']);
 assert.ok(requests.every(r=>r.path.endsWith('/reports')||r.path.endsWith('/report')),'rendering must not rerun or fetch source data');
 console.log('Retained Backtest analytics read-only exact reopen PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

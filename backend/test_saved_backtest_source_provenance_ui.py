"""Retained Backtest archive labels are bound to explicit receipt provenance."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestSourceProvenanceUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for saved Backtest UI checks")
    def test_saved_report_and_trade_provenance(self):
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
 const historyRequest=showHistory.onclick();last().resolve(list(['L','U','C','X','I','M','P']));await historyRequest;
 const trade={date:'2026-11-26',in:'09:30',out:'10:00',side:'BUY CE',qty:65,net:40};
 const expected=[
 ['L','private_legacy','owner_private_upstox','upstox_option','Personal Upstox stored index','Personal legacy archived options'],
 ['U','private_upstox','owner_private_upstox','upstox_option','Personal Upstox stored index','Personal Upstox exact archived options'],
 ['C','existing_archive','legacy_gb_spot','upstox_option','Legacy GB stored index','Upstox exact archived options'],
 ['X','private_legacy','legacy_gb_spot','upstox_option','Unavailable','Unavailable'],
 ['I',undefined,'owner_private_upstox','upstox_option','Unavailable','Unavailable'],
 ['M','private_upstox','owner_private_upstox','unknown','Unavailable','Unavailable'],
 ['P','existing_archive','toString','upstox_option','Unavailable','Unavailable']];
 function lines(n){return [n.textContent,...n.children.flatMap(lines)];}
 for(const [runId,source,spot,option,spotLabel,optionLabel] of expected){
  const action=open(runId).onclick(),req=last(),r=receipt(runId);
  if(source===undefined)delete r.archive_source;else r.archive_source=source;
  r.dataset.scope={spot_source:spot,option_archive:option};r.result.trades=[trade];
  req.resolve(r);await action;assertRun(runId);
  const label=spotLabel+' · '+optionLabel,visible=lines(output);
  assert.ok(visible.includes('Stored sources: '+label),visible.join(' | '));
  assert.ok(visible.some(v=>typeof v==='string'&&v.includes('Retained report source: '+label+'.')),visible.join(' | '));
 }
 assert.ok(requests.every(r=>r.path.endsWith('/reports')||r.path.endsWith('/report')));
 console.log('Saved Backtest retained source provenance PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

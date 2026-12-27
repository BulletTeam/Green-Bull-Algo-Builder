"""Shared Desk Strategy Library export/review binds exact immutable revision."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest


class StrategyLibraryUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for Desk UI checks")
    def test_export_rejects_wrong_scope_and_stale_draft(self):
        path = Path(__file__).parent / "gb_backend/web/desk/client.py"
        src = next(ast.literal_eval(n.value) for n in ast.parse(path.read_text()).body
                   if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "STRATEGY_LIBRARY_JS" for t in n.targets))
        fixture = r"""
const assert=require('node:assert/strict');
let epoch=1;const nodes=new Map(),pending=[];
function node(tag,text=''){return {tag,textContent:text,value:'',children:[],isConnected:true,
 append(...x){this.children.push(...x);},replaceChildren(...x){for(const c of this.children)c.isConnected=false;this.children=x;this.textContent='';},
 reset(){},closest(){return {open:false};},focus(){}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id);};
const api=(path,payload)=>new Promise(resolve=>pending.push({path,payload,resolve}));
const resetSetupScan=()=>{},selectSavedTradingRevision=()=>{},labTable=()=>{};
let delayedRefresh=null,releaseRefresh=null;
const refreshTradingRuns=async()=>{if(delayedRefresh){renderStrategyLibrary({items:delayedRefresh},[],opts);await new Promise(resolve=>releaseRefresh=resolve);}};
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const row=(n,instrument)=>({strategy_id:id(n),source_id:id(n),snapshot_hash:String(n).repeat(64),name:'S'+n,instrument,code:String(n),is_public:false,visibility_revision:1});
const one=row(1,'BN'),two=row(2,'N50');
const opts={openBuilder(){},openResults(){}};
const exportOf=r=>({...r,settings:{general:{},ind:{},cases:[]}});
function button(i,text){return $('libraryItems').children[i].children.find(x=>x.textContent===text);}
function next(path){const p=pending.shift();assert.ok(p);assert.ok(p.path.endsWith(path));return p;}
"""
        test = r"""
(async()=>{
 renderStrategyLibrary({items:[one,two]},[],opts);
 $('libraryName').value='owner draft';
 let action=button(0,'Load settings').onclick(),p=next('/export');p.resolve(exportOf(two));await action;
 assert.equal($('libraryName').value,'owner draft');assert.match($('libraryStatus').textContent,/scope|revision/i);
 action=button(0,'Load settings').onclick();p=next('/export');p.resolve(exportOf(one));await action;
 assert.equal($('libraryName').value,'S1');assert.equal($('libraryInstrument').value,'BN');
 // Latest explicit selection wins, even if the old network response arrives last.
 const a=button(0,'Load settings').onclick(),pa=next('/export');
 const b=button(1,'Load settings').onclick(),pb=next('/export');pb.resolve(exportOf(two));await b;
 pa.resolve(exportOf(one));await a;assert.equal($('libraryName').value,'S2');
 // A user editing the private draft while an export is pending keeps their changes.
 action=button(0,'Load settings').onclick();p=next('/export');
 $('librarySettings').value='owner edited draft';p.resolve(exportOf(one));await action;
 assert.equal($('librarySettings').value,'owner edited draft');
 // Old detached rows cannot override a refreshed library view.
 action=button(0,'Load settings').onclick();p=next('/export');
 renderStrategyLibrary({items:[two]},[],opts);p.resolve(exportOf(one));await action;
 assert.equal($('librarySettings').value,'owner edited draft');
 const review=button(0,'Review normalized strategy'),detail=$('libraryItems').children[0].children.find(x=>x.tag==='div');
 const receipt={...two,cases:[],limitations:[],timeframe:1,signal_chart:'spot',execution_eligible:false,
  backtest_performed:false,live_orders_enabled:false,normalized_only:true};
 action=review.onclick();p=next('/review');p.resolve({...receipt,instrument:'BN'});await action;
 assert.match(detail.textContent,/Invalid review scope/);
 action=review.onclick();p=next('/review');p.resolve({...receipt,live_orders_enabled:true});await action;
 assert.match(detail.textContent,/Invalid review scope/);
 action=review.onclick();p=next('/review');p.resolve(receipt);await action;
 assert.match(detail.children[0].textContent,/Shared Builder normalization/);
 // Import renders its new Library rows before another asynchronous run-share read finishes.
 // The visible Load button must remain disabled until the mutation's completion.
 delayedRefresh=[one,two];const previous=button(0,'Load settings');
 const mutation=libraryMutation('import',{code:'fixture'},null);p=next('/import');
 p.resolve({code:'fixture'});await new Promise(resolve=>setImmediate(resolve));
 assert.equal(typeof releaseRefresh,'function');
 const imported=button(0,'Load settings');assert.equal(imported.disabled,true,'new row must disable while import refresh awaits run shares');
 assert.equal(previous.disabled,true,'old row must disable during import');
 await imported.onclick();assert.equal(pending.length,0);
 releaseRefresh();await mutation;assert.equal(imported.disabled,false);
 action=imported.onclick();p=next('/export');p.resolve(exportOf(one));await action;
 assert.equal($('libraryName').value,'S1');assert.equal($('libraryInstrument').value,'BN');
 // Principal change during any pending export keeps the new owner's draft private.
 action=imported.onclick();p=next('/export');epoch++;clearStrategyLibrary();
 $('libraryName').value='new owner draft';p.resolve(exportOf(one));await action;
 assert.equal($('libraryName').value,'new owner draft');
 assert.equal(pending.length,0);

})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        completed = subprocess.run(["node"], input=fixture+"\n"+src+"\n"+test,
                                   capture_output=True, text=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)

"""Chart strategy sidebar binds owner, exact selected index and saved revision."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ChartSavedStrategiesUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact Chart UI")
    def test_matching_strategy_sidebar_and_exact_navigation(self):
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
        rendered, _ = quant_lab_preview_document()
        chart = rendered.split('id="t-mchart"',1)[1].split('</section>',1)[0]
        self.assertIn('id="quantChartStrategies"',chart)
        self.assertIn('id="quantChartStrategyItems"',chart)
        self.assertIn('saved revisions only',chart)
        src = (Path(__file__).parent / "gb_backend/web/desk/quant_lab_shell.py").read_text()
        src = src[src.index("let quantChartStrategyRevision="):src.index("function openQuantChart(")]
        fixture = r"""
const assert=require('node:assert/strict');
const nodes=new Map(),requests=[],results=[],builder=[],pages=[];
function node(tag,attrs={},text=''){return {tag,attrs,textContent:text,children:[],isConnected:true,
 append(...x){this.children.push(...x);},replaceChildren(...x){for(const c of this.children)c.isConnected=false;this.children=x;}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id);};
const h=(tag,attrs,...children)=>{const e=node(tag,attrs);e.children=children;return e;};
let owner='owner-a',quantChartRequest=1,gbQuantPage='mchart',quantSelectedInstrument={exchange:'INDEX',symbol:'BN'};
const quantSession={account:()=>owner,request(path){return new Promise(resolve=>requests.push({path,resolve}));}};
const quantBuilder={openSavedInResults:r=>results.push(r),openSavedInBuilder:r=>builder.push(r)};
const showQuantPage=(...args)=>{pages.push(args);gbQuantPage=args[0];};
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0'),hash='a'.repeat(64);
const row=(n,instrument='BN')=>({strategy_id:id(n),source_id:id(n),snapshot_hash:hash,name:'S'+n,instrument});
const list=$('#quantChartStrategyItems'),status=$('#quantChartStrategyStatus');
const reply=()=>{const p=requests.shift();assert.equal(p.path,'/api/workspace/strategies');return p;};
function buttons(article){return article.children.filter(c=>c?.tag==='button');}
"""
        test = r"""
(async()=>{
 let action=loadQuantChartStrategies(),p=reply();
 p.resolve({items:[row(1),row(2,'N50'),{...row(3),source_id:id(9)},row(4),row(4),row(5),null],truncated:false});await action;
 assert.equal(list.children.length,2);assert.match(status.textContent,/2 matching saved revisions/);
 const first=list.children[0],second=list.children[1];
 buttons(first)[0].attrs.on.click();assert.equal(results[0].strategy_id,id(1));assert.equal(results[0].snapshot_hash,hash);
 assert.deepEqual(pages[0],['res',false,true]);gbQuantPage='mchart';
 buttons(second)[1].attrs.on.click();assert.equal(builder[0].strategy_id,id(5));assert.equal(builder[0].instrument,'BN');
 gbQuantPage='mchart';action=loadQuantChartStrategies();p=reply();
 quantSelectedInstrument={exchange:'INDEX',symbol:'N50'};quantChartRequest++;
 const current=loadQuantChartStrategies(),p2=reply();p.resolve({items:[row(1)],truncated:false});await action;
 assert.equal(list.children.length,0);
 p2.resolve({items:[row(1),row(2,'N50')],truncated:true});await current;
 assert.equal(list.children.length,1);assert.match(status.textContent,/List limited/);
 buttons(first)[0].attrs.on.click();assert.equal(results.length,1);
 action=loadQuantChartStrategies();p=reply();owner='owner-b';p.resolve({items:[row(2,'N50')],truncated:false});await action;
 assert.equal(list.children.length,0);
 quantSelectedInstrument={exchange:'NSE',symbol:'TCS'};
 await loadQuantChartStrategies();assert.equal(requests.length,0);assert.match(status.textContent,/index/i);
 quantSelectedInstrument={exchange:'INDEX',symbol:'FIN'};action=loadQuantChartStrategies();p=reply();
 p.resolve({items:Array.from({length:101},(_,i)=>row(i,'FIN')),truncated:false});await action;
 assert.equal(list.children.length,0);assert.match(status.textContent,/unavailable/i);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(["node"], input=fixture+"\n"+src+"\n"+test,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

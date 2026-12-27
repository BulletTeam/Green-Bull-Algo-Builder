import shutil
import subprocess
from pathlib import Path
from unittest import TestCase,skipUnless

class BuilderRouteStateTests(TestCase):
    @skipUnless(shutil.which("node"),"JavaScript runtime required")
    def test_aliases_stale_failure_and_frozen_backtest_route(self):
        source=Path(__file__).resolve().parent.parent/"builder/ui/js/75_tabs.js"
        script=r"""
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const elements=new Map(),events={},jobs=[],renders=[];
function el(id){if(!elements.has(id))elements.set(id,{id,hidden:false,childNodes:[],dataset:{},style:{},
 classList:{toggle(){}},setAttribute(k,v){this[k]=v},removeAttribute(k){delete this[k]},querySelectorAll(){return []},
 replaceChildren(...nodes){this.childNodes=nodes},append(...nodes){this.childNodes.push(...nodes)},addEventListener(k,v){this[k]=v}});return elements.get(id)}
// This VM loads only 75_tabs.js: model the initialized core globals and the
// real selector's null result when no invalid Builder field exists.
let invalidDraftField=null;
const select=s=>s==='#t-build input[data-gb-draft-number][aria-invalid="true"]'?invalidDraftField:el(s);
const c={META:{info:{name:'fixture'}},S:{general:{capital:100}},LAST:null,LASTRUN:null,GBAI:{},
 GB_DRAFT_RECOVERY:null,GB_DRAFT_RECOVERY_BLOCKED:'Resolve browser draft recovery',GB_DRAFT_RUN_INVALID:'Finish invalid numeric input',
 document:{querySelector:select,getElementById:el,querySelectorAll:()=>[],createElement:el,documentElement:{style:{setProperty(){}}}},
 $:select,window:{addEventListener(k,v){events[k]=v},scrollTo(){}},location:{hash:''},
 gbBindCatalogWarm(){},gbWarmVisibleCatalog(){},GB_CATALOG_TABS:new Set(),
 h:(...x)=>x,gbUIState:(state,detail)=>({state,detail}),gbFailureState:()=> 'error',shellClose(){},
 renderBuild(){renders.push('build')},renderPresets(){},renderBacktestComparison(){},drawEq(){},SCAT_REDRAW:null,setTimeout:()=>0,
 renderResults(r){c.LAST=r;renders.push('result')},runJob:p=>new Promise(resolve=>jobs.push({p,resolve}))};
const names=['renderHome','renderScanner','renderStock','renderMChart','renderIntel','renderScreenAI','renderFund','renderPortAna','renderPortfolioAnalytics','renderPaperPage','renderData','renderAlerts','renderProfilePage','renderSettings'];
for(const name of names)c.window[name]=()=>{};
vm.createContext(c);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);
(async()=>{
 assert.equal(c.gbResolveTab('tune'),'res');assert.equal(c.gbResolveTab('unknown'),'home');
 let reject;c.window.renderScanner=()=>new Promise((_,r)=>reject=r);
 c.showTab('scan');c.showTab('build');reject(new Error('late'));await Promise.resolve();await Promise.resolve();
 assert.equal(vm.runInContext('CUR_TAB',c),'build');
 assert.notEqual(el('#t-build').childNodes.at(-1)?.state,'error');
 c.GB_DRAFT_RECOVERY={raw:'damaged'};await el('#run').click();
 assert.equal(jobs.length,0);assert.equal(el('#status').textContent,c.GB_DRAFT_RECOVERY_BLOCKED);
 c.GB_DRAFT_RECOVERY=null;let focused=false,reported=false;
 invalidDraftField={focus(){focused=true},reportValidity(){reported=true}};
 await el('#run').click();assert.equal(jobs.length,0);assert.equal(el('#status').textContent,c.GB_DRAFT_RUN_INVALID);
 assert.ok(focused&&reported);invalidDraftField=null;
 const run=el('#run').click();assert.equal(jobs.length,1);c.S.general.capital=999;c.showTab('profile');
 jobs[0].resolve({fixture:true});await run;
 assert.equal(jobs[0].p.settings.general.capital,100);assert.equal(vm.runInContext('CUR_TAB',c),'profile');
 assert.equal(JSON.parse(c.LASTRUN).general.capital,100);
 assert.equal(renders.filter(x=>x==='result').length,0);
 c.showTab('res');assert.equal(renders.filter(x=>x==='result').length,1);
 assert.equal(c.S.general.capital,999);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-e",script,str(source)],check=True,timeout=15)

'use strict';
// Actual completed result renderer and existing Vault save API client. All
// responses and strategies are synthetic, no real network or database writes.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean))}
function element(tag,attrs={},...kids){const n={tag,attrs,children:[],listeners:attrs.on||{},style:{},value:attrs.value||'',disabled:!!attrs.disabled,textContent:'',
  append(...xs){this.children.push(...xs.flat(9).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},set innerHTML(v){this.children=[];},get innerHTML(){return '';},
  addEventListener(k,fn){this.listeners[k]=fn;},querySelectorAll(){return[];},setAttribute(k,v){this.attrs[k]=v;}};n.append(...kids);return n;}
const draft={general:{tf:5},ind:{},cases:[{name:'Recorded run'}]};
const edited={general:{tf:15},ind:{},cases:[{name:'Current draft'}]};
const all={n:1,net:12.4,pf:2,win:100,dd:1.2,dd_pct:0.1,exp:12.4,rec:5,pm:100,nm:1,costs:1,gross:13.4,wins:1,losses:0,avg_w:12,avg_l:0,avg_r:null,best:12,worst:12,mcw:1,mcl:0,hold:20,dd_len:0};
const run={stats:{all},meta:{from:'2026-12-01',to:'2026-12-03',days:3,skipped:{}},an:{},yearly:[],monthly:[],trades:[]};
const root=element('div'),status=element('div'),calls=[],alerts=[];
const storage=new Map();
const ctx=vm.createContext({META:{vault:{items:[{id:'original',name:'Original'}],folders:['F']}},S:edited,LAST:null,CUR_TAB:'res',
  h:element,$:s=>s==='#t-res'?root:status,F:(label,node)=>element('label',{},label,node),alert:v=>alerts.push(v),
  localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
  renderPresets(){},tabifyResults(){},SCAT_REDRAW:null,drawEq(){},dlCsv(){},setTimeout(){},console});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../builder/ui/js/20_jobs.js'),'utf8'),ctx);
vm.runInContext(fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/30_results.js'),'utf8'),ctx);
// Exact finite/capped/unbounded state is shared by overview, persisted summary and regime table.
const ratioFixtures=[
  {k:'Explicit finite 99',n:2,pf:99,profit_factor_state:'finite',win:50,net:98,exp:49,expected:'99.00',saved:99},
  {k:'Explicit unbounded',n:1,pf:99,profit_factor_state:'unbounded',win:100,net:100,exp:100,expected:'∞ (no losses)',saved:null},
  {k:'Explicit capped',n:2,pf:99,profit_factor_state:'capped',win:50,net:120,exp:60,expected:'99+ (display cap)',saved:null},
  {k:'Legacy cap',n:3,pf:99,win:100,net:99,exp:33,expected:'Unavailable',saved:null},
  {k:'Legacy finite',n:3,pf:2.25,win:67,net:75,exp:25,expected:'2.25',saved:2.25},
  {k:'No sample',n:0,pf:99,profit_factor_state:'no_trades',win:0,net:0,exp:0,expected:'–',saved:null},
];
ctx.ratioFixtures=ratioFixtures;ctx.ratioMeta=run.meta;
for(const [i,r] of ratioFixtures.entries()){
  assert.equal(vm.runInContext(`statsRatio(ratioFixtures[${i}],'pf')`,ctx),r.expected,r.k+' display');
  assert.equal(vm.runInContext(`backtestVaultSummary({stats:{all:{...ratioFixtures[${i}],dd:0}},meta:ratioMeta}).pf`,ctx),r.saved,r.k+' saved');
}
vm.runInContext(fs.readFileSync(path.join(__dirname,'../builder/ui/js/32_analytics.js'),'utf8'),ctx);
ctx.regimeRoot=element('div');ctx.regimeData={ann_pct:0,ann_net:0,daily_win:0,heat_slot:[],heat_month:[],regime:{volatility:ratioFixtures}};
vm.runInContext('drawAdv(regimeRoot,regimeData)',ctx);
const regimeTable=find(ctx.regimeRoot,n=>String(n.attrs.html).includes('Legacy cap'));
assert.ok(regimeTable,'real regime table rendered');
for(const r of ratioFixtures){
  const tr=regimeTable.attrs.html.split('</tr>').find(x=>x.includes('<td>'+r.k+'</td>'));
  assert.ok(tr?.includes('<td>'+r.expected+'</td>'),r.k+' regime display: '+tr);
}

ctx.run=run;ctx.draft=draft;
vm.runInContext('LASTRUN=JSON.stringify(draft);VLT.active="original";renderResults(run)',ctx);
ctx.respond=async(url,body)=>{calls.push({url,body});return {id:'new-copy-'+calls.length,folders:['F'],items:[{id:'original',name:'Original'},{id:'new-copy-'+calls.length,name:body.name,folder:body.folder}]}};
vm.runInContext('api=respond',ctx);
function card(){
  const name=find(root,n=>n.attrs['aria-label']==='Backtest strategy name')||find(root,n=>n.tag==='input'&&String(n.attrs.placeholder).includes('BB Breakout'));
  const button=find(root,n=>n.attrs['aria-label']==='Save completed backtest')||find(root,n=>n.tag==='button'&&n.children.includes('সেভ'));
  const note=find(root,n=>n.attrs['aria-label']==='Backtest strategy note');
  assert.ok(name&&button,'rendered result includes explicit save action');return {name,button,note};
}
(async()=>{
  let ui=card();ui.name.value='Run copy';if(ui.note)ui.note.value='note';await ui.button.listeners.click();
  assert.equal(calls.length,1);assert.equal(calls[0].url,'/api/vault/save');
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0].body.settings)),draft,'save must use completed run settings, not later Builder edits');
  assert.equal(calls[0].body.summary.net,12);assert.equal(calls[0].body.summary.n,1);
  assert.equal(vm.runInContext('VLT.active',ctx),'original','saving result must not change active edited draft identity');
  assert.equal(ctx.S,edited);
  // Stale card from an older result must not issue a save.
  const before=calls.length;
  ctx.run2={...run};vm.runInContext('LAST=run2;LASTRUN=JSON.stringify({general:{tf:1}})',ctx);
  await ui.button.listeners.click();assert.equal(calls.length,before);
  // Completed zero-trade runs are still saveable and not falsely assigned PF.
  ctx.empty={...run,stats:{all:{...all,n:0,net:0,dd:0,win:0,pf:99,profit_factor_state:'no_trades'}}};
  vm.runInContext('LASTRUN=JSON.stringify(draft);renderResults(empty)',ctx);
  ui=card();ui.name.value='Zero trade copy';await ui.button.listeners.click();
  assert.equal(calls.length,before+1);assert.equal(calls.at(-1).body.summary.n,0);assert.equal(calls.at(-1).body.summary.net,0);assert.equal(calls.at(-1).body.summary.pf,null);
  // A missing snapshot must fail closed, not save current S by mistake.
  vm.runInContext('LASTRUN=null;renderResults(run)',ctx);ui=card();ui.name.value='No snapshot';
  await ui.button.listeners.click();assert.equal(calls.length,before+1);
  // Rapid click while POST unresolved does not make another copy.
  vm.runInContext('LASTRUN=JSON.stringify(draft);renderResults(run)',ctx);
  ui=card();ui.name.value='Pending copy';
  let resolve;ctx.respond=(url,body)=>{calls.push({url,body});return new Promise(r=>resolve=r);};vm.runInContext('api=respond',ctx);
  const count=calls.length,first=ui.button.listeners.click();await ui.button.listeners.click();
  assert.equal(calls.length,count+1);assert.equal(ui.button.disabled,true);
  // A concurrent refresh must not be replaced by the old save response.
  const newerVault={folders:['F'],items:[{id:'original',name:'Original'},{id:'newer',name:'Newer'}]};
  ctx.META.vault=newerVault;
  resolve({id:'pending-new',folders:['F'],items:[{id:'pending-new',name:'Pending copy',folder:'F'}]});await first;
  assert.equal(ctx.META.vault,newerVault);assert.equal(vm.runInContext('VLT.active',ctx),'original');assert.equal(ctx.S,edited);
  // Mismatched receipt (original ID) must be uncertain and not retry.
  vm.runInContext('renderResults(run)',ctx);ui=card();ui.name.value='Wrong receipt';
  ctx.respond=async(url,body)=>{calls.push({url,body});return {id:'original',folders:['F'],items:[{id:'original',name:body.name,folder:'F'}]};};vm.runInContext('api=respond',ctx);
  const mismatch=calls.length;await ui.button.listeners.click();await ui.button.listeners.click();
  assert.equal(calls.length,mismatch+1);assert.equal(ui.button.disabled,true);assert.equal(ctx.META.vault,newerVault);
  assert.match(find(root,n=>n.attrs['aria-live']==='polite').textContent,/Save not confirmed/);
  // Existing Vault has no operation token; loss of response blocks another POST.
  vm.runInContext('renderResults(run)',ctx);ui=card();ui.name.value='Ambiguous response';
  ctx.respond=async(url,body)=>{calls.push({url,body});throw Error('network lost after possible commit');};vm.runInContext('api=respond',ctx);
  const lost=calls.length;await ui.button.listeners.click();await ui.button.listeners.click();
  assert.equal(calls.length,lost+1);assert.equal(ui.button.disabled,true);
  assert.match(find(root,n=>n.attrs['aria-live']==='polite').textContent,/Check Strategy Library/);
  console.log('Completed backtest save identity, original draft, stale/zero-trade result, double-click, stale list, receipt mismatch and ambiguous failure PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

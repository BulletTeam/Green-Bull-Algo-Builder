'use strict';
// Actual Strategy Library portfolio renderer; synthetic saved strategies and
// modeled result, with a mocked existing runJob callback. No server I/O.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/45_library.js'),'utf8');
function h(tag,attrs={},...kids){
  return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},value:String(attrs.value??''),checked:!!attrs.checked,disabled:!!attrs.disabled,
    open:!!attrs.open,style:{},textContent:'',isConnected:true,validity:{},get valueAsNumber(){return this.value.trim()?Number(this.value):NaN;},
    append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
    addEventListener(k,fn){this.listeners[k]=fn;},setAttribute(k,v){this.attrs[k]=v;}};
}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const root=h('div'),calls=[],alerts=[];
const items=[{id:'a',name:'Alpha',updated:'2026-12-01'},{id:'b',name:'Beta',updated:'2026-12-02'},{id:'c',name:'Gamma',updated:'2026-12-03'}];
const META={info:{inst:'BN',name:'Bank Nifty'},vault:{items}};
const days=['2026-12-01','2026-12-02','2026-12-03','2026-12-04','2026-12-07'];
function receipt(req){
 const names=req.settings.items.map(x=>x.name),weights=req.settings.items.map(x=>x.weight);
 return {days,names,rows:names.map((name,i)=>({name,w:weights[i],n:2,net:i?10:20,dd:i?-5:0,sharpe:0.5,calmar:1})),
  series:[[4,8,12,16,20],[1,3,1,7,10]],equity:[5,11,13,23,30],corr:[[0,0],[0,1]],
  combined:{n:4,net:30,dd:0,sharpe:0.5,calmar:0,pf:99,sum_dd:-5,dd_benefit_pct:100},note:'Modeled weighted P&L'};
}
let respond=async p=>receipt(p);
const ctx=vm.createContext({META,CUR_TAB:'pre',h,F:(l,n)=>h('label',{},l,n),$:(s)=>h('span'),inr:v=>'₹'+v,cls:()=>'',f2:v=>String(v),pn:v=>String(v),
  tbl:(head,rows)=>h('table',{},head,rows),localStorage:{getItem:()=>null,setItem(){}},setTimeout(){},alert:t=>alerts.push(t),
  runJob:async p=>{calls.push(JSON.parse(JSON.stringify(p)));return respond(p);},redraw:()=>{root.children=[];vm.runInContext('renderPortfolio(root)',ctx);},root});
vm.runInContext(source,ctx);vm.runInContext('renderPresets=redraw;renderPortfolio(root)',ctx);
const control=(name)=>find(root,n=>n.attrs['aria-label']===name);
const set=(name,v,type='input')=>{const n=control(name);assert.ok(n,'rendered '+name);n.value=String(v);n.listeners[type]({target:n});return n;};
const check=(name,on)=>{const n=control(name);assert.ok(n,'rendered '+name);n.checked=on;n.listeners.change({target:n});};
const run=()=>control('Run portfolio backtest').listeners.click();
(async()=>{
  // The legacy controls have no accessible labels; exercise their actual
  // original handlers too so the baseline fails on the weight bug itself.
  if(!control('Portfolio weight Alpha')){
    const all=(n,p)=>n&&typeof n==='object'?[...(p(n)?[n]:[]),...n.children.flatMap(x=>all(x,p))]:[];
    const boxes=all(root,n=>n.tag==='input'&&n.attrs.type==='checkbox');
    for(const cb of boxes.slice(0,2)){cb.checked=true;cb.listeners.change({target:cb});}
    const w=all(root,n=>n.tag==='input'&&n.attrs.type==='number')[0];w.value='';w.listeners.change({target:w});
    const oldRun=find(root,n=>n.tag==='button'&&text(n).includes('পোর্টফোলিও'));await oldRun.listeners.click();
    assert.equal(calls.length,0,'blank selected weight must not become one');
  }
  assert.ok(control('Portfolio weight Alpha'),'actual portfolio comparison exposes an accessible weight input');
  check('Select Alpha for portfolio',true);check('Select Beta for portfolio',true);
  set('Portfolio weight Alpha','');await run();assert.equal(calls.length,0,'blank selected weight must not become one');
  set('Portfolio weight Alpha','1.5');set('Portfolio from date','2026-12-01');set('Portfolio to date','2026-12-07');await run();
  assert.equal(calls.length,1);assert.equal(calls[0].settings.items[0].weight,1.5);assert.equal(calls[0].settings.from,'2026-12-01');
  const context=find(root,n=>n.attrs.id==='gbPortfolioResultContext');assert.ok(context,'completed comparison has submitted context');
  assert.match(text(context),/Alpha.*1\.5/);assert.match(text(context),/2026-12-01.*2026-12-07/);
  assert.match(text(context),/matches current selection/i);
  assert.match(text(context),/5 distinct dates \(not complete session coverage\)/);
  assert.equal(control('Portfolio from date').value,'2026-12-01','dates survive result redraw');
  set('Portfolio weight Alpha','2');assert.match(text(context),/previous portfolio result/i);assert.match(text(context),/Alpha.*1\.5/,'prior result retains submitted weight');
  const corr=find(root,n=>n.attrs['aria-label']==='Daily P&L correlation matrix');
  assert.ok(corr);assert.match(text(corr),/Unavailable/,'zero-variation daily P&L cannot be labelled zero correlation');
  assert.match(text(root),/revision.*not.*verified/i);
  // Rejected response must not replace the previously matched result.
  respond=async p=>{const r=receipt(p);r.rows[0].w=99;return r;};await run();
  assert.equal(calls.length,2);assert.match(text(root),/response.*not matched/i);assert.match(text(find(root,n=>n.attrs.id==='gbPortfolioResultContext')),/Alpha.*1\.5/);
  // Edits during a pending run remain current controls; the completed response
  // must carry its submitted weight and dates, not the later input values.
  let resolve;respond=p=>new Promise(r=>resolve=()=>r(receipt(p)));
  const pending=run();assert.equal(calls.length,3);await run();assert.equal(calls.length,3,'duplicate click does not start a second portfolio run');
  set('Portfolio weight Alpha','3');set('Portfolio to date','2026-12-04');resolve();await pending;
  let prior=find(root,n=>n.attrs.id==='gbPortfolioResultContext');
  assert.match(text(prior),/previous portfolio result/i);assert.match(text(prior),/Alpha.*× 2/);
  assert.match(text(prior),/2026-12-07/);assert.equal(control('Portfolio to date').value,'2026-12-04');
  // Returned series must match the observed row/combined totals.
  respond=async p=>{const r=receipt(p);r.days=r.days.map((d,i)=>i===4?'2026-12-08':d);return r;};
  await run();assert.match(text(root),/response.*not matched/i);
  set('Portfolio from date','2026-12-10');const n=calls.length;await run();assert.equal(calls.length,n,'reversed dates never submit');
  set('Portfolio from date','2026-12-01');set('Portfolio to date','2026-12-07');respond=async p=>{const r=receipt(p);r.equity[4]=100;return r;};
  await run();assert.match(text(root),/response.*not matched/i);
  // Mutating the visible Library metadata or workspace does not label old result current.
  META.info.inst='N50';ctx.redraw();prior=find(root,n=>n.attrs.id==='gbPortfolioResultContext');assert.match(text(prior),/previous portfolio result/i);
  assert.match(text(prior),/Bank Nifty/);
  // A real dataset load replaces META with a new workspace object. Unlike
  // edited controls in the same workspace, these results must not follow it.
  ctx.META={info:{inst:'FIN',name:'Fin Nifty'},vault:{items:items.map(x=>({...x}))}};ctx.redraw();
  const completedResultCrossedScope=!!find(root,n=>n.attrs.id==='gbPortfolioResultContext');
  const completedChartCrossedScope=!!find(root,n=>n.tag==='canvas');
  check('Select Alpha for portfolio',true);check('Select Beta for portfolio',true);
  set('Portfolio weight Alpha','1');set('Portfolio weight Beta','1');
  set('Portfolio from date','2026-12-01');set('Portfolio to date','2026-12-07');
  let finishOld;respond=p=>new Promise(r=>finishOld=()=>r(receipt(p)));
  const nBeforeScopeRun=calls.length,oldRun=run();assert.equal(calls.length,nBeforeScopeRun+1);
  ctx.META={info:{inst:'SEN',name:'Sensex'},vault:{items:items.map(x=>({...x}))}};ctx.redraw();
  finishOld();await oldRun;
  const lateContext=find(root,n=>n.attrs.id==='gbPortfolioResultContext');
  const lateResultCrossedScope=!!lateContext,lateChartCrossedScope=!!find(root,n=>n.tag==='canvas');
  assert.deepEqual({completedResultCrossedScope,lateResultCrossedScope,completedChartCrossedScope,lateChartCrossedScope},
    {completedResultCrossedScope:false,lateResultCrossedScope:false,completedChartCrossedScope:false,lateChartCrossedScope:false},
    'completed results and late responses belong only to their submitted workspace');
  assert.doesNotMatch(text(root),/Portfolio result completed|Submitted workspace: Fin Nifty|Combined portfolio result/);
  // A new explicit run in the new workspace must remain possible after the old
  // request settles; retaining the global busy flag indefinitely is not a fix.
  check('Select Alpha for portfolio',true);check('Select Beta for portfolio',true);
  set('Portfolio weight Alpha','1');set('Portfolio weight Beta','1');
  set('Portfolio from date','2026-12-01');set('Portfolio to date','2026-12-07');
  respond=async p=>receipt(p);await run();
  assert.equal(calls.length,nBeforeScopeRun+2);
  const fresh=find(root,n=>n.attrs.id==='gbPortfolioResultContext');
  assert.match(text(fresh),/Submitted workspace: Sensex/);
  assert.match(text(fresh),/matches current selection/i);
  // A thrown request in the same scope may retain the earlier valid result.
  respond=async()=>{throw Error('fixture request failure');};await run();
  assert.match(text(root),/Portfolio run failed; previous result retained/);
  assert.match(text(find(root,n=>n.attrs.id==='gbPortfolioResultContext')),/Submitted workspace: Sensex/);
  // Switching away and back before completion must not revive the original
  // generation, even if an old workspace object is reused.
  const sensexScope=ctx.META;
  let finishRoundTrip;respond=p=>new Promise(r=>finishRoundTrip=()=>r(receipt(p)));
  const roundTrip=run();
  ctx.META={info:{inst:'BN',name:'Bank Nifty'},vault:{items:items.map(x=>({...x}))}};ctx.redraw();
  ctx.META=sensexScope;ctx.redraw();finishRoundTrip();await roundTrip;
  assert.equal(find(root,n=>n.attrs.id==='gbPortfolioResultContext'),undefined,'old generation cannot return after a round trip');
  assert.equal(find(root,n=>n.tag==='canvas'),undefined,'stale chart cannot return after a round trip');
  assert.doesNotMatch(text(root),/Portfolio result completed|Submitted workspace: Sensex/);
  respond=async p=>receipt(p);await run();
  assert.match(text(find(root,n=>n.attrs.id==='gbPortfolioResultContext')),/Submitted workspace: Sensex/);
  console.log('Portfolio submitted scope, date retention, weight validation, stale/mismatched result and undefined correlation PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

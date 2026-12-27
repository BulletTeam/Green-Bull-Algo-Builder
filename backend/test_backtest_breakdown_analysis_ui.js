'use strict';
// Actual Backtest Results breakdown renderer on synthetic recorded group rows.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/30_results.js'),'utf8');
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:{},append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},addEventListener(k,f){this.listeners[k]=f;},querySelectorAll(){return[];},set innerHTML(v){this.children=[];}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?n.children.map(text).join(' '):String(n);}
const ctx=vm.createContext({h});vm.runInContext(source,ctx);
const mk=(k,n,net,dd=-20)=>({k,n,net,dd,win:50,pf:2,exp:net/n,rr:1,profit_factor_state:'finite',payoff_ratio_state:'finite'});
const normal=[mk('09:15-09:45',6,120.5,-30),mk('10:00-10:30',4,-50.25,-50)];
function render(kind,rows=normal,count=10,net=rows.reduce((sum,r)=>sum+(Number.isFinite(r.net)?r.net:0),0)){
  const root=h('div');ctx.root=root;ctx.kind=kind;ctx.rows=rows;ctx.count=count;ctx.net=net;
  vm.runInContext("grpTable(root,'Historical grouping',rows,kind,count,net)",ctx);
  return root;
}
const entry=render('entry_time');
const analysis=n=>find(n,e=>e.attrs.class==='gb-breakdown-analysis');
assert.ok(analysis(entry),'actual group table contains its own evidence-specific analysis');
const value=text(analysis(entry));assert.match(value,/09:15-09:45/);assert.match(value,/120\.50/);assert.match(value,/6 of 10/);
assert.match(value,/10:00-10:30/);assert.match(value,/50\.25/);assert.match(value,/entry window/i);
const why=render('exit_reason',[mk('Target',6,120.5),mk('Stop Loss',4,-50.25)]);
assert.match(text(analysis(why)),/most common exit/i);assert.match(text(analysis(why)),/Stop Loss/);assert.doesNotMatch(text(analysis(why)),/entry window/i);
const byCase=render('case',[mk('<img src=x onerror=alert(1)>',6,120.5,-30),mk('Case B',4,-50.25,-50)]);
assert.match(text(byCase),/<img src=x onerror=alert\(1\)>/,'case name appears as plain text');
assert.ok(!find(byCase,e=>typeof e.attrs.html==='string'&&e.attrs.html.includes('onerror=')),'user-defined label never enters raw HTML');
assert.match(text(analysis(byCase)),/Case B.*50\.00/);assert.match(text(analysis(byCase)),/trade-list drawdown/i);
const byDte=render('dte',[mk('0 DTE',2,-100),mk('2 DTE',8,-160)]);
assert.match(text(analysis(byDte)),/2 DTE/);assert.match(text(analysis(byDte)),/20\.00/);assert.match(text(analysis(byDte)),/net per trade/i);
assert.doesNotMatch(text(analysis(byDte)),/profitable strategy|guarantee/i);
const incomplete=render('entry_time',[normal[0]],10);
assert.match(text(analysis(incomplete)),/6 of 10/);assert.match(text(analysis(incomplete)),/incomplete/i);assert.doesNotMatch(text(analysis(incomplete)),/highest observed net/i);
const missing=render('entry_time',[normal[0],{...normal[1],net:null}],10);
assert.match(text(missing),/Unavailable/);assert.match(text(analysis(missing)),/incomplete/i);assert.doesNotMatch(text(analysis(missing)),/highest observed net/i);
const tied=render('weekday',[mk('Monday',5,-10),mk('Tuesday',5,-10)]);
assert.match(text(analysis(tied)),/tied/i);assert.doesNotMatch(text(analysis(tied)),/profitable/i);
const period=render('month',[mk('2026-01',2,100),mk('2026-02',3,0),mk('2026-03',5,-50)]);
assert.match(text(analysis(period)),/1 positive.*1 negative.*1 flat/);assert.match(text(analysis(period)),/coverage/i);
assert.match(text(analysis(render('type',[],10))),/unavailable/i);
const wrongNet=render('case',normal,10,999);
assert.match(text(analysis(wrongNet)),/does not reconcile/);assert.doesNotMatch(text(analysis(wrongNet)),/highest observed net/i);
const old=render('case',[{...normal[0],pf:99,profit_factor_state:null,rr:0,payoff_ratio_state:null}],6);
assert.match(text(old),/Unavailable/);assert.doesNotMatch(text(old),/99\.00/);
const duplicate=render('weekday',[mk('Monday',5,10),mk('Monday',5,10)]);
assert.match(text(analysis(duplicate)),/incomplete/i);assert.doesNotMatch(text(analysis(duplicate)),/highest observed net/i);
assert.match(text(analysis(render('weekday',[mk('Monday',10,5)]))),/Only one observed group/);
const rounded=render('weekday',[mk('Monday',5,1.001),mk('Tuesday',5,1.002)]);
assert.match(text(analysis(rounded)),/below displayed currency precision/);
// The actual full Backtest Results entrypoint includes all ten distinct analysis cards.
const root=h('div'),all={...mk('All',10,70.25,-50),dd_pct:1,nm:1,pm:50,exp:7.025,rec:1.405,costs:1,gross:71.25,wins:5,losses:5,avg_w:20,avg_l:-10,avg_r:null,best:50,worst:-30,mcw:2,mcl:2,hold:10,dd_len:2};
const traits={by_slot:['09:15-09:45','10:00-10:30'],by_dow:['Thursday','Monday'],by_reason:['Target','Stop Loss'],by_case:['Case A','Case B'],
  by_type:['CE','PE'],by_dte:['0 DTE','2 DTE'],by_hold:['10-19 min','20-39 min'],by_prem:['<100','100-250']};
const an=Object.fromEntries(Object.entries(traits).map(([k,labels])=>[k,[mk(labels[0],6,120.5,-30),mk(labels[1],4,-50.25,-50)]]));
const result={stats:{all},meta:{from:'2026-01-01',to:'2026-03-01',days:3,skipped:{}},an,
  yearly:[mk('2026',10,70.25)],monthly:[mk('2026-01',6,120.5),mk('2026-02',4,-50.25)],
  trades:Array.from({length:10},(_,i)=>({date:i<6?'2026-01-01':'2026-02-02',side:i<6?'BUY CE 100':'BUY PE 100',in:i<6?'09:30':'10:15',out:i<6?'09:45':'10:45',entry:i<6?90:150,exit:100,net:i<6?120.5/6:-50.25/4,reason:i<6?'Target':'Stop Loss'}))};
Object.assign(ctx,{$:()=>root,F:(l,n)=>h('label',{},l,n),META:{vault:{items:[],folders:[]}},VLT:{folder:'all'},LAST:null,LASTRUN:'{}',CUR_TAB:'res',tabifyResults(){},dlCsv(){},renderFixture:result});
vm.runInContext('renderResults(renderFixture)',ctx);
const cards=root.children.filter(n=>n?.attrs?.class==='gb-breakdown-analysis');
assert.equal(cards.length,10);assert.equal(new Set(cards.map(n=>n.attrs['aria-label'])).size,10);
assert.ok(cards.every(n=>n.attrs['data-result-panel']==='bk'),'all table analysis cards stay in Breakdown panel');
console.log('Backtest ten per-table evidence cards, distinct review context, safe labels, ties, incomplete data and periods PASS');

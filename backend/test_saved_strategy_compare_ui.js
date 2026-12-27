'use strict';
// Actual Strategy Library/Portfolio panel, saved-summary comparison only.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/45_library.js'),'utf8');
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},value:String(attrs.value??''),checked:!!attrs.checked,disabled:!!attrs.disabled,
  open:!!attrs.open,textContent:'',validity:{},style:{},append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
  addEventListener(k,fn){this.listeners[k]=fn;},setAttribute(k,v){this.attrs[k]=v;}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const items=[
  {id:'a',name:'Alpha',folder:'Research',updated:'2026-12-01',summary:{n:0,net:0,pf:99,win:0,dd:0,from:'2026-11-01',to:'2026-12-01'}},
  {id:'b',name:'Beta <img src=x onerror=alert(1)>',folder:'Research',updated:'2026-12-02',summary:{n:5,net:-50.25,pf:.4,win:20,dd:-55,from:'2026-10-01',to:'2026-12-01'}},
  {id:'c',name:'Gamma',folder:'Other',updated:'2026-12-03',summary:null}
];
const root=h('div'),calls=[],META={info:{inst:'BN'},vault:{items}};
const ctx=vm.createContext({META,CUR_TAB:'pre',h,F:(l,n)=>h('label',{},l,n),$:(s)=>h('span'),inr:v=>'₹'+v,cls:()=>'',f2:v=>String(v),
  localStorage:{getItem:()=>null,setItem(){}},setTimeout(){},runJob:async p=>{calls.push(p);throw Error('No re-run allowed');},
  redraw:()=>{root.children=[];vm.runInContext('renderPortfolio(root)',ctx);},root});
vm.runInContext(source,ctx);vm.runInContext('renderPresets=redraw;renderPortfolio(root)',ctx);
function control(label){return find(root,n=>n.attrs['aria-label']===label);}
function check(name,on){const n=control('Select '+name+' for portfolio');assert.ok(n);n.checked=on;n.listeners.change({target:n});}
function compare(){const n=control('Compare saved strategies');assert.ok(n,'actual Strategy Library exposes comparison alongside Portfolio Backtest');n.listeners.click();}
function panel(){return find(root,n=>n.attrs.id==='gbSavedStrategyComparison');}
check('Alpha',true);check(items[1].name,true);compare();
assert.ok(panel());assert.match(text(panel()),/Saved strategy summaries/);assert.match(text(panel()),/Different reported backtest periods/i);
assert.match(text(panel()),/no strategy was re-run/i);assert.equal(calls.length,0);
assert.match(text(panel()),/Alpha/);assert.match(text(panel()),/Beta <img src=x onerror=alert\(1\)>/);
assert.ok(!find(panel(),n=>typeof n.attrs.html==='string'&&n.attrs.html.includes('onerror=')),'saved name stays text');
const metricRow=label=>find(panel(),n=>n.tag==='tr'&&n.children.some(x=>x.tag==='th'&&text(x).trim()===label));
assert.match(text(metricRow('Trades')),/0\s+5/,'zero completed trades remains known');
assert.match(text(metricRow('Net P&L')),/₹0\.00.*50\.25/);
assert.match(text(metricRow('Profit factor')),/Unavailable.*0\.40/,'legacy 99 cap not measured profit factor');
assert.match(text(metricRow('Win rate')),/Unavailable.*20\.0%/,'no-trade win rate undefined');
check(items[1].name,false);check('Gamma',true);assert.match(text(panel()),/Previous comparison/i);assert.match(text(panel()),/Beta/);
compare();assert.match(text(panel()),/Gamma/);assert.match(text(panel()),/1 of 2.*summaries/i);assert.match(text(panel()),/range unavailable/i);
assert.equal(calls.length,0);
items[0].summary.net=20;ctx.redraw();assert.match(text(panel()),/Previous comparison/i);assert.match(text(metricRow('Net P&L')),/₹0\.00/,'previous snapshot not rewritten by later Library edit');
items.pop();ctx.redraw();assert.equal(panel(),undefined,'deleted or unavailable strategy comparison is not retained on screen');
assert.match(text(root),/Earlier comparison is no longer available/);
check(items[1].name,true);items[1].summary.from='2026-11-01';
vm.runInContext('PORT.w.a=null',ctx);compare();
assert.match(text(panel()),/Same reported dates; exact dataset, costs and saved revision parity are not verified/);
assert.match(text(metricRow('Net P&L')),/₹20\.00/,'explicit compare refreshes updated summary independently of portfolio weight');
check(items[1].name,false);compare();assert.match(text(root),/Select at least two/);assert.match(text(panel()),/Previous comparison/i);
check(items[1].name,true);compare();ctx.META={info:{inst:'N50'},vault:{items}};ctx.redraw();
assert.equal(panel(),undefined,'prior context comparison is not exposed across changed workspace object');
assert.equal(calls.length,0);
console.log('Saved Strategy Library comparison, no re-run, period and missing evidence, safe metrics, snapshot scope PASS');

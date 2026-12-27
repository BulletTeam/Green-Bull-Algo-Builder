'use strict';
// Actual completed Results renderer; verify bounded trade DOM, original global
// replay numbers and date filtering. Synthetic historical rows only.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/30_results.js'),'utf8');
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},textContent:'',value:String(attrs.value??''),disabled:!!attrs.disabled,style:{},dataset:{i:attrs['data-i']},
  append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},set innerHTML(v){this.children=[];},get innerHTML(){return ''},addEventListener(k,v){this.listeners[k]=v;},querySelectorAll(){return[];}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function all(n,p){return n&&typeof n==='object'?[...(p(n)?[n]:[]),...n.children.flatMap(x=>all(x,p))]:[];}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const n=1005,day1='2026-12-03',day2='2026-12-04';
const trades=Array.from({length:n},(_,i)=>({date:i%2?day2:day1,side:i===0?'BUY <img src=x onerror=alert(1)>':'BUY CE',in:'09:30',out:'10:00',entry:10,exit:11,net:1.25,reason:'Target',legs:null}));
const stats={n,net:n*1.25,pf:99,win:100,dd:0,dd_pct:0,exp:1.25,rec:0,pm:100,nm:1,costs:0,gross:n*1.25,wins:n,losses:0,avg_w:1.25,avg_l:0,avg_r:null,best:1.25,worst:1.25,mcw:n,mcl:0,hold:30,dd_len:0};
const result={trades,stats:{all:stats},meta:{from:day1,to:day2,days:2,skipped:{}},an:{},yearly:[],monthly:[]};
const root=h('main'),calls=[],exportCalls=[];
const ctx=vm.createContext({LAST:result,LASTRUN:'{"general":{},"ind":{},"cases":[]}',META:{info:{inst:'BN'},vault:{folders:[],items:[]}},VLT:{folder:'all'},CUR_TAB:'res',h,F:(l,n)=>h('label',{},l,n),$:s=>s==='#t-res'?root:null,openChart:i=>calls.push(i),tabifyResults(){},dlCsv:(r,d)=>exportCalls.push([r,d]),alert(){}});
vm.runInContext(source,ctx);ctx.result=result;vm.runInContext('renderResults(result)',ctx);
const byLabel=l=>find(root,n=>n.attrs['aria-label']===l);
const rows=()=>all(root,n=>n.tag==='tr'&&n.attrs['data-i']!=null);
const legacy=find(root,n=>typeof n.attrs.html==='string'&&n.attrs.html.includes('data-i="0"'));
assert.ok((legacy?legacy.attrs.html.match(/data-i="/g).length:rows().length)<=100,'large result must not create all trade rows at once');
const table=byLabel('Backtest trade results table'),next=byLabel('Next trades page'),prev=byLabel('Previous trades page'),day=byLabel('Trade date');
assert.ok(table&&next&&prev&&day);assert.equal(rows().length,100);assert.match(text(root),/Showing 1–100 of 1005 trades/);assert.ok(prev.disabled);
assert.equal(rows()[0].attrs['data-i'],'0');assert.equal(rows()[99].attrs['data-i'],'99');assert.match(text(rows()[0]),/BUY <img src=x onerror=alert\(1\)>/);
assert.ok(!find(table,n=>typeof n.attrs.html==='string'&&n.attrs.html.includes('onerror=')),'trade text never interpolates HTML');
assert.match(text(rows()[0]),/1.25/,'small P&L remains visible at paise precision');
next.listeners.click();assert.equal(rows()[0].attrs['data-i'],'100');assert.match(text(root),/Showing 101–200 of 1005 trades/);
table.listeners.click({target:{closest:()=>rows()[0]}});assert.deepEqual(calls,[100]);
day.value=day2;day.listeners.change();assert.equal(rows()[0].attrs['data-i'],'1');assert.match(text(root),/Showing 1–100 of 502 trades/);assert.ok(prev.disabled);
next.listeners.click();assert.equal(rows()[0].attrs['data-i'],'201');assert.equal(rows()[0].attrs.tabindex,0);
table.listeners.keydown({key:'Enter',target:{closest:()=>rows()[0]},preventDefault(){}});assert.deepEqual(calls,[100,201]);
byLabel('Download date-filtered trades CSV').listeners.click();assert.equal(exportCalls[0][0],result);assert.equal(exportCalls[0][1],day2,'export covers selected date not merely current 100-row page');
for(let i=0;i<4;i++)next.listeners.click();assert.equal(rows().length,2);assert.ok(next.disabled);assert.match(text(root),/Showing 501–502 of 502 trades/);
day.value=day1;day.listeners.change();assert.equal(rows()[0].attrs['data-i'],'0');assert.match(text(root),/Showing 1–100 of 503 trades/);
ctx.LAST={...result};next.listeners.click();assert.deepEqual(calls,[100,201]);assert.match(text(root),/no longer selected/i);
console.log('Bounded Backtest trade paging, global replay indices, date scope, paise precision, safe DOM and stale guards PASS');

'use strict';
// Actual Results CSV controls and export function; mock browser download only.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const results=fs.readFileSync(path.join(__dirname,'../builder/ui/js/30_results.js'),'utf8'),chart=fs.readFileSync(path.join(__dirname,'../builder/ui/js/34_tradechart.js'),'utf8');
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},textContent:'',value:String(attrs.value??''),style:{},
  append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},set innerHTML(v){this.children=[];},get innerHTML(){return ''},addEventListener(k,v){this.listeners[k]=v;},querySelectorAll(){return[];},click(){if(tag==='a')downloads.push(attrs);},remove(){}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const date1='2026-12-03',date2='2026-12-04';
const trade=(date,reason,net)=>({date,side:'BUY CE',in:'09:30',out:'10:00',entry:10,exit:15,net,reason,legs:null});
const all={n:3,net:10,pf:2,win:66.7,dd:-5,dd_pct:-.01,exp:3.33,rec:2,pm:100,nm:1,costs:0,gross:10,wins:2,losses:1,avg_w:7.5,avg_l:-5,avg_r:null,best:10,worst:-5,mcw:2,mcl:1,hold:30,dd_len:1};
const result={trades:[trade(date1,'Target',10),{...trade(date2,'=HYPERLINK("x")',-5),custom:'  +cmd',note:'comma, quote " and newline\nnext',extra:{v:2}},trade(date1,'Stop',5)],stats:{all},meta:{from:date1,to:date2,days:2,skipped:{}},an:{},yearly:[],monthly:[],report:{schema_version:1,settings_sha256:'a'.repeat(64),archive:{dataset_sha256:'b'.repeat(64)},settings:{general:{},ind:{},cases:[]}}};
const root=h('main'),body=h('body'),downloads=[],blobs=[],revoked=[];
const ctx=vm.createContext({h,LAST:result,LASTRUN:'{"general":{},"ind":{},"cases":[]}',META:{info:{inst:'BN'},vault:{items:[],folders:[]}},VLT:{folder:'all'},CUR_TAB:'res',
  document:{body},$:s=>s==='#t-res'?root:null,F:(l,n)=>h('label',{},l,n),tabifyResults(){},alert(){},Blob:class{constructor(parts,opts){blobs.push({text:parts.join(''),type:opts.type});}},
  URL:{createObjectURL:()=> 'blob:test',revokeObjectURL:value=>revoked.push(value)},setTimeout:fn=>fn()});
vm.runInContext(results,ctx);vm.runInContext(chart,ctx);ctx.result=result;
vm.runInContext('renderResults(result)',ctx);
const byLabel=l=>find(root,n=>n.attrs['aria-label']===l);
const day=byLabel('Trade date');day.value=date2;day.listeners.change();
const oldOrNew=byLabel('Download date-filtered trades CSV')||find(root,n=>n.tag==='button'&&text(n).includes('CSV'));
oldOrNew.listeners.click();
assert.equal(blobs.length,1);const exported=blobs[0].text;
assert.doesNotMatch(exported,new RegExp(date1),'selected date export must not include hidden other-date trades');
assert.match(exported,/2026-12-04/);assert.match(exported,/"2",/,'preserve original replay number rather than renumber filtered rows');
assert.match(exported,/"'=?HYPERLINK\(""x""\)"/);assert.match(exported,/"'  \+cmd"/);assert.match(exported,/"-5"/,'negative numeric value remains numeric');
assert.match(exported,/comma, quote "" and newline\nnext/);assert.match(exported,/\{""v"":2\}/);
assert.match(downloads[0].download,/aaaaaaaaaaaa-bbbbbbbbbbbb-2026-12-04.*\.csv$/);assert.deepEqual(revoked,['blob:test']);
day.value='2026-12-05';oldOrNew.listeners.click();assert.equal(downloads.length,1);assert.match(text(root),/No trade rows/);day.value=date2;
const allButton=byLabel('Download all result trades CSV');assert.ok(allButton);allButton.listeners.click();
assert.match(blobs[1].text,/2026-12-03/);assert.match(blobs[1].text,/2026-12-04/);assert.match(downloads[1].download,/all-trades\.csv$/);
assert.equal(result.trades[1].reason,'=HYPERLINK("x")','export never mutates original result');
ctx.LAST={...result,trades:[trade('2026-12-06','New result',0)]};oldOrNew.listeners.click();allButton.listeners.click();assert.equal(downloads.length,2,'stale controls cannot export a different result');
assert.match(text(root),/no longer selected/i);
console.log('Backtest current result and date-filtered CSV export, replay identity, formula protection, quoting and URL cleanup PASS');

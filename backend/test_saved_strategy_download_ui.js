'use strict';
// Actual Strategy Library renderer and saved record read contract. Mocked API,
// downloads and timers only; no actual strategy fetch or user data on disk.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/45_library.js'),'utf8');
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},value:String(attrs.value??''),checked:!!attrs.checked,disabled:!!attrs.disabled,textContent:'',scrollLeft:0,style:{},
  append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
  addEventListener(k,fn){this.listeners[k]=fn;},setAttribute(k,v){this.attrs[k]=v;},
  querySelector(s){return find(this,n=>s.startsWith('.')&&String(n.attrs.class||'').split(' ').includes(s.slice(1)));},
  querySelectorAll(){return [];},contains(n){return !!find(this,x=>x===n);},
  set innerHTML(v){this.children=[];},get innerHTML(){return '';},set className(v){this.attrs.class=v;},get className(){return this.attrs.class||'';},
  click(){if(tag==='a')downloads.push(attrs);},remove(){this.removed=true;}};}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const root=h('div'),calls=[],pending=[],downloads=[],blobs=[],revoked=[],popups=[];
let popupDenied=false,printDenied=false;
function openPrintWindow(url,target){
  assert.equal(url,'about:blank');assert.equal(target,'_blank');
  if(popupDenied)return null;
  const doc={head:h('head'),body:h('body'),documentElement:h('html'),createElement:tag=>h(tag)};
  const popup={document:doc,opener:{},printed:0,focus(){},print(){if(printDenied)throw Error('print unavailable');this.printed++;},close(){this.closed=true;}};
  popups.push(popup);return popup;
}
const items=[{id:'abc_1',name:'CE <script>test</script>',folder:'Research',note:'No external sharing',updated:'2026-12-17T14:30:00',summary:{n:3,net:25.5,pf:2,win:66.7,dd:-10,from:'2026-11-01',to:'2026-12-01'}}];
const savedSettings={general:{tf:5,from:'2026-11-01',to:'2026-12-01'},ind:{ema:[5,10]},cases:[{name:'Saved CE',entry:[{src:'ema'}],exit:[{text:'<img src=x onerror=alert(1)>'}]}]};
const currentDraft={general:{tf:15},ind:{},cases:[{name:'Different unsaved draft'}]};
const META={info:{inst:'BN'},vault:{folders:['Research'],items,trash:0},presets:{builtin:{}}},VLT={folder:'all',q:'',sort:'upd',active:null,trashItems:[]};
const ctx=vm.createContext({META,VLT,S:currentDraft,CUR_TAB:'pre',h,$:()=>root,F:(l,n)=>h('label',{},l,n),inr:v=>'₹'+v,updateActive(){},saveStrategy(){},setActive(){throw Error('No active-strategy change permitted');},persist(){throw Error('No draft write permitted');},fixSettings(){throw Error('No normalization permitted');},localStorage:{getItem:()=>null,setItem(){}},
  api:(url,body)=>{calls.push({url,body});return new Promise(resolve=>pending.push(resolve));},
  window:{open:openPrintWindow},document:{body:{append(){}}},Blob:class{constructor(parts,options){this.text=parts.join('');this.type=options.type;blobs.push(this);}},URL:{createObjectURL:()=> 'blob:strategy',revokeObjectURL:u=>revoked.push(u)},setTimeout:fn=>fn()});
vm.runInContext(source,ctx);vm.runInContext('renderPortfolio=()=>{};renderPresets()',ctx);
const byLabel=l=>find(root,n=>n.attrs['aria-label']===l);
const record=()=>({...items[0],settings:savedSettings});
const preview=()=>byLabel('Saved strategy details');
async function show(response=record()){
  const button=byLabel('Show strategy '+items[0].name);assert.ok(button,'Library needs read-only saved strategy view');
  const p=button.listeners.click();pending.shift()(response);await p;
}
(async()=>{
  const old=find(root,n=>n.tag==='button'&&text(n).includes('Export ('));
  assert.ok(old);old.listeners.click();assert.match(find(root,n=>n.tag==='textarea').value,/Different unsaved draft/,'legacy export is current draft, not selected saved strategy');
  await show();assert.deepEqual(calls.map(c=>[c.url,c.body.id]),[['/api/vault/get','abc_1']]);
  assert.ok(preview());assert.match(text(preview()),/CE <script>test<\/script>/);assert.match(text(preview()),/Saved CE/);assert.doesNotMatch(text(preview()),/Different unsaved draft/);assert.match(text(preview()),/2026-12-17T14:30:00/);assert.match(text(preview()),/25.5/);
  assert.ok(!find(preview(),n=>typeof n.attrs.html==='string'&&n.attrs.html.includes('onerror=')));
  byLabel('Download saved strategy settings JSON').listeners.click();
  assert.equal(blobs[0].type,'application/json');assert.deepEqual(JSON.parse(blobs[0].text),savedSettings,'exact import-compatible raw saved settings');
  assert.match(downloads[0].download,/abc_1\.json$/);assert.equal(downloads[0].download.includes('<'),false);assert.deepEqual(revoked,['blob:strategy']);
  assert.equal(ctx.S,currentDraft);assert.equal(VLT.active,null);
  const print=byLabel('Print or save saved strategy as PDF');assert.ok(print,'saved strategy print/PDF action missing');
  popupDenied=true;print.listeners.click();assert.equal(popups.length,0);assert.match(text(preview()),/print window.*blocked/i);
  popupDenied=false;print.listeners.click();assert.equal(popups.length,1);
  const report=popups[0];assert.equal(report.printed,1);assert.equal(report.opener,null);
  assert.match(text(report.document.body),/CE <script>test<\/script>/);assert.match(text(report.document.body),/2026-12-17T14:30:00/);assert.match(text(report.document.body),/25.50 INR/);
  assert.match(text(report.document.body),/not.*complete backtest result/i);assert.doesNotMatch(text(report.document.body),/Different unsaved draft/);
  const pre=find(report.document.body,n=>n.tag==='pre');assert.deepEqual(JSON.parse(pre.textContent),savedSettings);
  assert.ok(!find(report.document.body,n=>['script','img','iframe','a','link'].includes(n.tag)));
  assert.match(text(report.document.head),/@page/);assert.match(text(report.document.head),/white-space:pre-wrap/);
  assert.match(text(preview()),/Save as PDF/);assert.equal(calls.length,1,'print uses exact already loaded receipt without fetching again');
  printDenied=true;print.listeners.click();assert.equal(popups.length,2);assert.ok(popups[1].closed);
  assert.match(text(preview()),/Unable to open print dialog/);printDenied=false;
  assert.ok(byLabel('Download saved strategy settings JSON'),'failed print leaves download available');
  byLabel('Close saved strategy details').listeners.click();await show({...record(),updated:'2026-12-18'});
  assert.match(text(preview()),/receipt.*does not match/i);assert.equal(byLabel('Download saved strategy settings JSON'),undefined);
  byLabel('Close saved strategy details').listeners.click();
  let button=byLabel('Show strategy '+items[0].name),p=button.listeners.click();
  ctx.CUR_TAB='build';pending.shift()(record());await p;assert.equal(byLabel('Download saved strategy settings JSON'),undefined);
  ctx.CUR_TAB='pre';vm.runInContext('renderPresets()',ctx);await show({...record(),id:'wrong'});
  assert.equal(byLabel('Download saved strategy settings JSON'),undefined);
  await show({...record(),settings:{general:{},cases:[]}});assert.equal(byLabel('Download saved strategy settings JSON'),undefined);
  let one=byLabel('Show strategy '+items[0].name).listeners.click(),two=byLabel('Show strategy '+items[0].name).listeners.click();
  const oldResolve=pending.shift(),newResolve=pending.shift();
  newResolve(record());await two;oldResolve({...record(),settings:{...savedSettings,cases:[{name:'Stale response'}]}});await one;
  assert.match(text(preview()),/Saved CE/);assert.doesNotMatch(text(preview()),/Stale response/);
  const search=byLabel('Search strategies');search.value='no match';search.listeners.input();assert.equal(preview(),undefined);
  search.value='';search.listeners.input();await show();
  const staleDownload=byLabel('Download saved strategy settings JSON'),stalePrint=byLabel('Print or save saved strategy as PDF');
  META.vault={...META.vault,items:[{...items[0],updated:'changed'}]};stalePrint.listeners.click();assert.equal(popups.length,2);staleDownload.listeners.click();assert.equal(downloads.length,1);
  assert.match(text(preview()),/no longer current/i);
  console.log('Saved strategy exact read-only details, importable JSON download, isolated printable snapshot, stale/mismatched receipt guard PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

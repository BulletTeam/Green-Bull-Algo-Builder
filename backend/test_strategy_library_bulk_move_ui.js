'use strict';
// Actual Library card/selection renderer, existing per-strategy move contract
// mocked in memory. No actual API/database/remote mutation.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/45_library.js'),'utf8');
function find(node,p){return node&&typeof node==='object'&&(p(node)?node:node.children.map(x=>find(x,p)).find(Boolean));}
function all(node,p){return node&&typeof node==='object'?[...(p(node)?[node]:[]),...node.children.flatMap(x=>all(x,p))]:[];}
function h(tag,attrs={},...kids){
  const n={tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},value:String(attrs.value??''),checked:!!attrs.checked,disabled:!!attrs.disabled,textContent:'',
    scrollLeft:0,style:{},append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
    addEventListener(k,fn){this.listeners[k]=fn;},setAttribute(k,v){this.attrs[k]=v;},querySelector(s){return find(this,e=>s.startsWith('.')&&String(e.attrs.class||'').split(' ').includes(s.slice(1)));},
    querySelectorAll(){return all(this,x=>['button','input','select','textarea'].includes(x.tag));},set innerHTML(v){this.children=[];},get innerHTML(){return '';},
    set className(v){this.attrs.class=v;},get className(){return this.attrs.class||'';}};
  return n;
}
const root=h('div'),calls=[],confirms=[],clone=x=>JSON.parse(JSON.stringify(x));
function records(){return ['Alpha','Beta','Gamma'].map((name,i)=>({id:String(i+1),name,folder:'A',pinned:false,summary:null}));}
let server={folders:['A','B','C'],items:records(),trash:0},approve=true,failId=null,badReceiptId=null,concurrentId=null,concurrentList=null;
const META={vault:clone(server),presets:{builtin:{}},info:{inst:'BN'}},VLT={folder:'A',q:'',sort:'upd',active:null,trashItems:[]};
const ctx=vm.createContext({h,$:()=>root,META,VLT,S:{general:{}},CUR_TAB:'pre',F:(l,n)=>h('label',{},l,n),
  saveStrategy(){},updateActive(){},setActive(){},inr:v=>'₹'+v,localStorage:{getItem:()=>null,setItem(){}},
  prompt(){throw Error('unexpected folder prompt');},alert(){},confirm:t=>{confirms.push(t);return approve;},
  api:async(path,body)=>{calls.push({path,body:clone(body)});
    if(path==='/api/vault/list')return clone(server);
    assert.equal(path,'/api/vault/move');const row=server.items.find(x=>x.id===body.id);assert.ok(row&&server.folders.includes(body.folder));
    row.folder=body.folder;if(body.id===failId)throw Error('response lost after possible move');
    const response=clone(server);
    if(body.id===badReceiptId)response.items.find(x=>x.id===body.id).folder='C';
    if(body.id===concurrentId){concurrentList=clone(server);concurrentList.items.push({id:'4',name:'Other',folder:'A'});META.vault=concurrentList;}
    return response;}});
vm.runInContext(source,ctx);vm.runInContext('renderPortfolio=()=>{};renderPresets()',ctx);
const get=label=>find(root,n=>n.attrs['aria-label']===label);
function click(label){const x=get(label);assert.ok(x,'rendered '+label);return x.listeners.click();}
function check(name,on){const x=get('Select strategy '+name);assert.ok(x);x.checked=on;x.listeners.change({target:x});}
function selectFolder(folder){const x=get('Move destination folder');assert.ok(x);x.value=folder;x.listeners.change({target:x});}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
function status(){return text(find(root,n=>n.attrs.id==='gbLibrarySelectionStatus'));}
(async()=>{
  assert.ok(get('Select strategies'),'actual Library card list exposes selection mode');
  // Single-card Move must enter the exact same verified selection flow without
  // free-text prompts, automatic mutation or a second unguarded write path.
  const oldOrNew=get('Move strategy Alpha')||find(root,n=>n.tag==='button'&&text(n).includes('সরান'));
  assert.ok(oldOrNew);await oldOrNew.listeners.click();assert.equal(calls.length,0);
  assert.match(status(),/1 selected/);assert.ok(get('Select strategy Alpha').checked);
  assert.equal(get('Select strategy Beta').checked,false);
  selectFolder('B');approve=false;await click('Move selected strategies');assert.equal(calls.length,0);
  approve=true;click('Select strategies');
  click('Select strategies');check('Alpha',true);check('Beta',true);
  const search=get('Search strategies');search.value='Alpha';search.listeners.input();assert.match(status(),/1 selected/,'hidden rows are not silently retained in move selection');
  search.value='';search.listeners.input();assert.match(status(),/1 selected/);
  selectFolder('A');await click('Move selected strategies');assert.equal(calls.length,0,'already in destination does not cause a redundant move');
  selectFolder('INVALID');await click('Move selected strategies');assert.equal(calls.length,0,'unknown folder cannot be sent');
  selectFolder('B');approve=false;await click('Move selected strategies');assert.equal(calls.length,0,'cancelled explicit confirmation has no mutation');
  approve=true;await click('Move selected strategies');assert.deepEqual(calls,[{path:'/api/vault/move',body:{id:'1',folder:'B'}}]);
  assert.equal(META.vault.items.find(x=>x.id==='1').folder,'B');assert.match(status(),/1 confirmed moved/i);
  assert.match(confirms.at(-1),/Alpha.*B/s);
  // Multiple moves: second response lost after possible commit. No automatic retry,
  // no third request; retain only verified response in displayed list until refresh.
  server={folders:['A','B','C'],items:records(),trash:0};META.vault=clone(server);vm.runInContext('renderPresets()',ctx);
  click('Select all visible strategies');VLT.folder='C';vm.runInContext('renderPresets()',ctx);assert.match(status(),/0 selected/);
  VLT.folder='A';vm.runInContext('renderPresets()',ctx);assert.match(status(),/0 selected/,'folder change never carries hidden selection');
  click('Select all visible strategies');selectFolder('B');failId='2';const before=calls.length;await click('Move selected strategies');
  assert.deepEqual(calls.slice(before).map(x=>x.body.id),['1','2']);assert.match(status(),/1 confirmed moved/i);assert.match(status(),/unconfirmed/i);assert.match(status(),/1 not attempted/i);
  assert.equal(META.vault.items.find(x=>x.id==='2').folder,'A','lost response not accepted as moved');
  const blocked=calls.length;await click('Move selected strategies');assert.equal(calls.length,blocked,'ambiguous batch cannot retry before refresh');
  await click('Refresh Library after move');assert.equal(calls.at(-1).path,'/api/vault/list');
  assert.equal(META.vault.items.find(x=>x.id==='2').folder,'B','readback reconciles previously ambiguous move');
  assert.match(status(),/1 selected/,'only remaining visible strategy selected after refresh');
  failId=null;selectFolder('B');await click('Move selected strategies');assert.equal(calls.at(-1).body.id,'3');
  assert.equal(META.vault.items.filter(x=>x.folder==='B').length,3);
  server={folders:['A','B','C'],items:records(),trash:0};META.vault=clone(server);vm.runInContext('renderPresets()',ctx);
  click('Select all visible strategies');selectFolder('B');badReceiptId='1';const bad=calls.length;await click('Move selected strategies');
  assert.equal(calls.length,bad+1);assert.match(status(),/0 confirmed moved/i);assert.match(status(),/2 not attempted/i);
  assert.equal(META.vault.items[0].folder,'A','mismatched response list is not applied');
  badReceiptId=null;await click('Refresh Library after move');
  click('Select all visible strategies');selectFolder('B');concurrentId='2';const race=calls.length;await click('Move selected strategies');
  assert.equal(calls.length,race+1);assert.equal(META.vault,concurrentList,'newer Library state is never overwritten by move response');
  assert.match(status(),/unconfirmed/i);
  click('Select strategies');const direct=find(root,n=>n.tag==='button'&&String(n.attrs['aria-label']||'').startsWith('Move strategy '));
  assert.ok(direct&&direct.disabled,'individual move also blocked until ambiguous response is reconciled');
  const directBefore=calls.length;await direct.listeners.click();assert.equal(calls.length,directBefore);
  assert.ok(get('Refresh Library after move'),'refresh remains accessible outside selection mode');
  // After refresh, a single-card move response may be lost after commit, and
  // cannot trigger another write until authoritative readback.
  concurrentId=null;await click('Refresh Library after move');
  await click('Move strategy Gamma');selectFolder('C');failId='3';
  const singleBefore=calls.length;await click('Move selected strategies');
  assert.equal(calls.length,singleBefore+1);assert.deepEqual(calls.at(-1),{path:'/api/vault/move',body:{id:'3',folder:'C'}});
  assert.match(status(),/0 confirmed moved/i);assert.match(status(),/unconfirmed/i);
  await click('Move selected strategies');assert.equal(calls.length,singleBefore+1);
  await click('Refresh Library after move');assert.equal(META.vault.items.find(x=>x.id==='3').folder,'C');
  assert.match(status(),/0 selected/);
  console.log('Library single-card and visible selection, explicit folder move, cancelled action, partial response and refresh reconciliation PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

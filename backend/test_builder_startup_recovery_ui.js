'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const core=fs.readFileSync(path.join(__dirname,'../builder/ui/js/00_core.js'),'utf8');
const init=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/99_init.js'),'utf8');
const defaults={general:{tf:5,lots:1},ind:{rsi:{len:14}},cases:[{name:'Default',entry:[{src:'close'}],exit:[]}]};
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8),textContent:'',listeners:attrs.on||{},append(...xs){this.children.push(...xs);},replaceChildren(...xs){this.children=xs;},click(){if(tag==='a')this.clicked=true;},remove(){},setAttribute(){}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
async function boot(raw,{unavailable=false,blocked=false,backup=null,pointerBlocked=false}={}){
 const storage=new Map(),writes=[],tabs=[],downloads=[],nodes={dinfo:h('div'),status:h('span'),'t-home':h('main'),gbDraftRecovery:h('section')};
 storage.set('gb_active_id','old-strategy');if(raw!==null)storage.set('ab_S2',raw);if(backup!==null)storage.set('ab_S2_recovery',backup);
 const ctx=vm.createContext({document:{querySelector:s=>nodes[s.slice(1)],body:{append(){}},hidden:false},window:{addEventListener(){}},location:{hash:'#build'},
   localStorage:{getItem:k=>{if(unavailable)throw Error('storage denied');return storage.get(k)??null;},setItem:(k,v)=>{if(blocked)throw Error('quota');writes.push([k,v]);storage.set(k,v);},removeItem:k=>{if(pointerBlocked)throw Error('pointer denied');storage.delete(k);}},
   sessionStorage:{getItem:()=>null,setItem(){}},performance:{now:()=>1,mark(){}},setTimeout(){},clearTimeout(){},setInterval(){},requestAnimationFrame(){},
   buildShell(){},homeRequest:async()=>({info:{base:5},defaults,case:defaults.cases[0],slot:{src:'close'}}),setHeader(){},loadProf:()=>Promise.resolve(),showTab:t=>tabs.push(t),loadTicker(){},pollBell(){},gbWarmVisibleCatalog(){},gbCatalogUnlock:null,VLT:{active:'old-strategy'},setActive(id){ctx.VLT.active=id;},hStub:h,
   Blob:class{constructor(parts){downloads.push(parts.join(''));}},URL:{createObjectURL:()=> 'blob:raw',revokeObjectURL(){}}});
 vm.runInContext(core,ctx);vm.runInContext('h=hStub;',ctx);vm.runInContext(init,ctx);
 for(let i=0;i<8;i++)await Promise.resolve();
 return {ctx,storage,writes,tabs,downloads,nodes};
}
const bad='{"general":{"tf":5},"ind":{},"cases":{"malformed":true}}';
const rawBackup='older damaged draft';
const button=(r,label)=>find(r.nodes.gbDraftRecovery,n=>n.attrs['aria-label']===label);
(async()=>{
 let r=await boot(bad);
 assert.deepEqual(r.tabs,['build'],'malformed local draft must not block entire startup');
 assert.equal(r.storage.get('ab_S2'),bad);assert.deepEqual(r.writes,[]);
 assert.match(text(r.nodes.gbDraftRecovery),/could not restore.*original/i);
 assert.equal(r.ctx.VLT.active,null,'fallback must not target original saved strategy');
 vm.runInContext('S.general.lots=9; persist()',r.ctx);assert.equal(r.storage.get('ab_S2'),bad,'editing fallback cannot overwrite original');
 button(r,'Download original browser draft').listeners.click();assert.deepEqual(r.downloads,[bad]);
 button(r,'Start new local draft').listeners.click();assert.equal(r.storage.get('ab_S2_recovery'),bad);assert.equal(JSON.parse(r.storage.get('ab_S2')).general.lots,9);assert.equal(r.storage.has('gb_active_id'),false);assert.match(text(r.nodes.gbDraftRecovery),/original.*backup/i);
 r=await boot('invalid JSON',{blocked:true});assert.deepEqual(r.tabs,['build']);button(r,'Start new local draft').listeners.click();assert.equal(r.storage.get('ab_S2'),'invalid JSON');assert.match(text(r.nodes.gbDraftRecovery),/could not preserve/i);
 r=await boot(bad,{pointerBlocked:true});button(r,'Start new local draft').listeners.click();assert.equal(r.storage.get('ab_S2'),bad);assert.equal(r.storage.get('ab_S2_recovery'),bad);assert.match(text(r.nodes.gbDraftRecovery),/could not preserve/i);
 r=await boot(bad,{backup:rawBackup});button(r,'Start new local draft').listeners.click();assert.equal(r.storage.get('ab_S2'),bad);assert.equal(r.storage.get('ab_S2_recovery'),rawBackup);
 r=await boot(null,{unavailable:true});assert.deepEqual(r.tabs,['build']);assert.match(text(r.nodes.gbDraftRecovery),/storage unavailable/i);assert.equal(button(r,'Start new local draft'),undefined);
 r=await boot(JSON.stringify({general:{tf:5,lots:8},ind:{},cases:[{name:'Kept',entry:[],exit:[]}]}),{backup:bad});assert.deepEqual(r.tabs,['build']);assert.equal(vm.runInContext('S.general.lots',r.ctx),8);assert.equal(r.ctx.VLT.active,'old-strategy');assert.match(text(r.nodes.gbDraftRecovery),/previous.*backup/i);assert.deepEqual(r.writes,[]);button(r,'Download previous damaged draft backup').listeners.click();assert.deepEqual(r.downloads,[bad]);
 r=await boot('{"general":0,"ind":{},"cases":[]}');assert.deepEqual(r.tabs,['build']);assert.match(text(r.nodes.gbDraftRecovery),/could not restore/i);
 console.log('Malformed browser draft startup recovery, explicit backup/readback, original bytes and healthy restore PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

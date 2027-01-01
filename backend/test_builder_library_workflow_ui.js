'use strict';
// Actual Builder field, Run/job, result save, Strategy Library and navigation
// handlers; synthetic Vault/job transport only. No real DB or provider.
// This is an offline acceptance matrix, not full owner E2E certification.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const js=name=>fs.readFileSync(path.join(__dirname,'../builder/ui/js',name),'utf8');
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function all(n,p){return n&&typeof n==='object'?[...(p(n)?[n]:[]),...n.children.flatMap(x=>all(x,p))]:[];}
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},value:String(attrs.value??''),checked:!!attrs.checked,disabled:!!attrs.disabled,hidden:false,textContent:'',style:{},scrollLeft:0,validity:{},dataset:{},classList:{toggle(){}},
  get valueAsNumber(){return this.value.trim()===''?NaN:Number(this.value);},get childNodes(){return this.children;},
  append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
  addEventListener(k,f){this.listeners[k]=f;},setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},setCustomValidity(){},focus(){},reportValidity(){},
  querySelector(s){return find(this,n=>s.startsWith('.')&&String(n.attrs.class||'').split(' ').includes(s.slice(1)));},
  querySelectorAll(s){return s==='button,input,select,textarea'?all(this,n=>['button','input','select','textarea'].includes(n.tag)):[];},contains(n){return !!find(this,x=>x===n);},
  set innerHTML(v){this.children=[];},get innerHTML(){return ''},set className(v){this.attrs.class=v;},get className(){return this.attrs.class||'';}};}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const clone=x=>JSON.parse(JSON.stringify(x)),storage=new Map(),calls=[],jobs=[],alerts=[];
const defaults={general:{tf:5,lots:1,from:'2026-12-01',to:'2026-12-03'},ind:{},cases:[{name:'Run case',entry:[],exit:[]}]};
const server=[{id:'original',name:'Working',folder:'Research',note:'',updated:'2026-12-01',summary:null,settings:clone(defaults)}];
const list=()=>({folders:['General','Research'],items:server.map(({settings,...r})=>clone(r)),trash:0});
const nodes={'t-build':h('section'),'t-res':h('section'),'t-pre':h('section'),'t-home':h('section'),run:h('button'),status:h('div'),prog:h('div')};
const select=s=>s==='#t-build input[data-gb-draft-number][aria-invalid="true"]'?find(nodes['t-build'],n=>n.attrs['aria-invalid']==='true'):nodes[s.slice(1)]||null;
let ctx,approve=true,getOverride=null,getWait=null,automatic=false;
const completed=new Map();
const transport=async(url,body)=>{
 calls.push({url,body:body===undefined?undefined:clone(body)});
 if(url==='/api/start'){assert.equal(body.kind,'run');jobs.push(clone(body.settings));return {id:String(jobs.length)};}
 if(url.startsWith('/api/job?id=')){const jid=url.split('=').at(-1),run=jobs[Number(jid)-1],net=run.general.lots*12.4;const result={stats:{all:{n:1,net,pf:99,profit_factor_state:'unbounded',win:100,dd:0,dd_pct:0,exp:net,rec:0,pm:100,nm:1,costs:1,gross:net+1,wins:1,losses:0,avg_w:net,avg_l:0,avg_r:null,best:net,worst:net,mcw:1,mcl:0,hold:20,dd_len:0}},meta:{from:run.general.from,to:run.general.to,days:3,skipped:{}},an:{},yearly:[],monthly:[],trades:[{date:run.general.from,side:'BUY CE',in:'09:30',out:'10:00',entry:10,exit:15,net,reason:'Target'}]};
  if(automatic){
   const run_id='run-'+jid, id='auto-'+jid, hash='a'.repeat(64);
   if(!completed.has(run_id)){
    result.report={schema_version:1,settings_sha256:hash,settings:clone(run),archive:{dataset_sha256:'b'.repeat(64)}};
    result.saved_run={run_id,strategy_id:id,snapshot_hash:hash};
    completed.set(run_id,{run_id,snapshot_hash:hash,settings:clone(run),result:clone(result)});
    server.push({id,run_id,name:'Auto '+jid,folder:'Research',note:'',updated:'2026-12-28',summary:{n:1,net,dd:0},settings:clone(run)});
   }
   return {status:'done',progress:1,secs:.1,result:clone(completed.get(run_id).result)};
  }
  return {status:'done',progress:1,secs:.1,result};
 }
 if(url==='/api/vault/list')return list();
 if(url==='/api/vault/run')return clone(completed.get(body.run_id));
 if(url==='/api/vault/get'){const row=server.find(x=>x.id===body.id);if(getWait)return getWait;return getOverride|| (row?clone(row):{error:'missing'});}
 if(url==='/api/vault/save'){const id='saved-'+server.length;server.push({id,name:body.name,folder:body.folder,note:body.note,updated:'2026-12-27T20:00:0'+server.length,summary:clone(body.summary),settings:clone(body.settings)});return {id,...list()};}
 throw Error('Unexpected API '+url);
};
const doc={querySelector:select,querySelectorAll:()=>[],getElementById:id=>nodes[id]||null};
ctx=vm.createContext({document:doc,window:{addEventListener(){},scrollTo(){}},location:{hash:'#build'},localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
  hStub:h,fixtureMeta:{info:{inst:'BN',mode:'db'},defaults:clone(defaults),case:clone(defaults.cases[0]),slot:{src:'close'},vault:list(),datasets:[],presets:{builtin:{}}},initial:clone(defaults),transport,
  setTimeout:fn=>{fn();return 1;},alert:m=>alerts.push(m),confirm:()=>approve,gbCatalogUnlock:null,GB_CATALOG_TABS:new Set(),gbWarmVisibleCatalog(){},shellClose(){},tabifyResults(){},drawEq(){},SCAT_REDRAW:null,dlCsv(){},console});
vm.runInContext(js('00_core.js'),ctx);vm.runInContext('h=hStub; META=fixtureMeta; S=initial;',ctx);
for(const name of ['20_jobs.js','30_results.js','45_library.js','40_tune.js','75_tabs.js'])vm.runInContext(js(name),ctx);
vm.runInContext('api=transport; renderPortfolio=()=>{}; renderBuild=()=>{};',ctx);
// Exercise the actual numeric Builder field inside the page adapter rather than
// requiring unrelated chart, shell and all indicator DOM dependencies.
ctx.drawBuild=()=>{nodes['t-build'].replaceChildren(vm.runInContext("numCtl('general.lots','Lots',1)",ctx));};
vm.runInContext('renderBuild=drawBuild; showTab("build")',ctx);
const byLabel=(root,label)=>find(root,n=>n.attrs['aria-label']===label),cnt=url=>calls.filter(c=>c.url===url).length;
const setLots=lots=>{const f=find(nodes['t-build'],n=>n.attrs['data-gb-draft-number']);assert.ok(f);f.value=String(lots);f.listeners.input();};
const currentDraft=()=>vm.runInContext('JSON.stringify(S)',ctx);
const currentResult=()=>vm.runInContext('LAST',ctx);
const page=()=>vm.runInContext('CUR_TAB',ctx);
async function manualSave(name,folder){const n=byLabel(nodes['t-res'],'Backtest strategy name'),f=byLabel(nodes['t-res'],'Backtest strategy folder');assert.ok(n&&f);if(name!==undefined)n.value=name;if(folder!==undefined)f.value=folder;await byLabel(nodes['t-res'],'Save completed backtest').listeners.click();}
(async()=>{
 setLots(2);assert.equal(JSON.parse(storage.get('ab_S2')).general.lots,2);
 await nodes.run.listeners.click();assert.equal(page(),'res');assert.equal(jobs[0].general.lots,2);assert.equal(currentResult().stats.all.net,24.8);
 assert.equal(cnt('/api/vault/save'),0,'legacy server response does not advertise a durable saved run');
 const first=currentResult();await manualSave('Run One','Research');
 assert.equal(cnt('/api/vault/save'),1);const saved=clone(server[1]);assert.equal(saved.settings.general.lots,2);assert.equal(saved.folder,'Research');assert.equal(saved.summary.n,1);assert.equal('result' in saved,false,'legacy endpoint persists only settings/summary');
 vm.runInContext('showTab("pre")',ctx);assert.match(text(nodes['t-pre']),/Run One/);
 vm.runInContext('showTab("res")',ctx);assert.equal(currentResult(),first,'same browser session keeps current in-memory result');
 // Simulate loss of the transient result, retaining only actual Vault record.
 vm.runInContext('LAST=null; LASTRUN=null; showTab("pre")',ctx);nodes['t-res'].replaceChildren();
 const show=byLabel(nodes['t-pre'],'Show strategy Run One');await show.listeners.click();assert.match(text(nodes['t-pre']),/Saved strategy: Run One/);assert.equal(currentResult(),null,'legacy summary-only strategy does not invent a report');
 const copy=byLabel(nodes['t-pre'],'Copy and edit strategy Run One');assert.ok(copy,'Library must expose new editable draft without marking saved original active');
 const beforeCopy=currentDraft(),beforeRaw=storage.get('ab_S2'),beforeGet=cnt('/api/vault/get');
 approve=false;await copy.listeners.click();assert.equal(cnt('/api/vault/get'),beforeGet);assert.equal(currentDraft(),beforeCopy);approve=true;
 getOverride={...saved,id:'wrong'};await copy.listeners.click();assert.equal(currentDraft(),beforeCopy);assert.equal(storage.get('ab_S2'),beforeRaw);assert.match(text(nodes['t-pre']),/receipt does not match/);getOverride=null;
 let resolve;getWait=new Promise(r=>resolve=r);
 const pending=copy.listeners.click();await copy.listeners.click();assert.equal(cnt('/api/vault/get'),beforeGet+2,'pending copy click cannot issue duplicate GET');
 vm.runInContext('S.general.lots=7;persist()',ctx);resolve(clone(saved));await pending;getWait=null;
 assert.equal(JSON.parse(currentDraft()).general.lots,7);assert.match(text(nodes['t-pre']),/draft or Library changed/);
 vm.runInContext('setActive("original")',ctx);assert.equal(storage.get('gb_active_id'),'original');
 await copy.listeners.click();assert.equal(page(),'build');assert.equal(JSON.parse(currentDraft()).general.lots,2);assert.equal(vm.runInContext('VLT.active',ctx),null);assert.equal(storage.get('gb_active_id'),undefined);
 assert.equal(cnt('/api/vault/save'),1,'Copy & Edit is draft-only, no DB write');
 setLots(3);assert.equal(server[1].settings.general.lots,2);
 await nodes.run.listeners.click();assert.equal(page(),'res');assert.equal(jobs[1].general.lots,3);assert.equal(currentResult().stats.all.net,37.2);
 assert.equal(cnt('/api/vault/save'),1,'legacy server still supports explicit fallback save');
 const name=byLabel(nodes['t-res'],'Backtest strategy name'),folder=byLabel(nodes['t-res'],'Backtest strategy folder');
 assert.equal(name.value,'Run One Copy 1');assert.equal(folder.value,'Research');
 await manualSave();assert.equal(server.length,3);assert.equal(server[2].name,'Run One Copy 1');assert.equal(server[2].folder,'Research');assert.equal(server[2].settings.general.lots,3);
 assert.deepEqual(server[1],saved,'original saved strategy byte-for-byte unchanged in transport fixture');
 assert.equal(cnt('/api/vault/update'),0);
 // Replacing the working draft (not simply editing it) cannot inherit the
 // copied source metadata for a later, unrelated run.
 vm.runInContext('S=fixSettings(META.defaults); persist(); showTab("build")',ctx);
 await nodes.run.listeners.click();assert.equal(byLabel(nodes['t-res'],'Backtest strategy name').value,'');
 assert.equal(cnt('/api/vault/save'),2);
 // Fresh-server completion is saved by the worker before the job receipt.
 automatic=true;
 vm.runInContext('showTab("build")',ctx);setLots(4);
 const saves=cnt('/api/vault/save');
 await nodes.run.listeners.click();assert.equal(page(),'res');
 const durable=clone(currentResult()),rid=durable.saved_run.run_id;
 assert.ok(completed.has(rid));assert.equal(cnt('/api/vault/save'),saves,'no manual save needed');
 assert.match(text(nodes['t-res']),/Automatically saved completed run/);
 const savedName=server.find(x=>x.run_id===rid).name;
 const started=cnt('/api/start');
 // Erase in-memory result and settings to emulate a fresh browser session.
 vm.runInContext('LAST=null; LASTRUN=null; showTab("pre")',ctx);nodes['t-res'].replaceChildren();
 await byLabel(nodes['t-pre'],'Show strategy '+savedName).listeners.click();
 const opener=byLabel(nodes['t-pre'],'Open saved backtest report');assert.ok(opener,'server-declared report has explicit reopen control');
 await opener.listeners.click();
 assert.equal(page(),'res');assert.deepEqual(clone(currentResult()),durable);
 assert.equal(cnt('/api/start'),started,'reopen must not rerun');
 assert.deepEqual(JSON.parse(vm.runInContext('LASTRUN',ctx)),completed.get(rid).settings);
 vm.runInContext('showTab("build")',ctx);setLots(5);await nodes.run.listeners.click();
 assert.notEqual(currentResult().saved_run.run_id,rid);assert.deepEqual(completed.get(rid).result,durable);
 // Load edits the selected saved record, unlike Copy & Edit. It must
 // reject a wrong/stale receipt before replacing the draft or active ID.
 vm.runInContext('setActive("original"); showTab("pre")',ctx);
 const loadButton=()=>{
   const card=find(nodes['t-pre'],n=>String(n.attrs.class||'').split(' ').includes('gb-library-card')&&byLabel(n,'Show strategy Run One'));
   assert.ok(card);
   return byLabel(card,'Load strategy Run One')||find(card,n=>n.tag==='button'&&text(n).trim()==='লোড');
 };
 const oldDraft=currentDraft(),oldRaw=storage.get('ab_S2'),oldActive=storage.get('gb_active_id');
 const beforeLoad=cnt('/api/vault/get');
 getOverride={...saved,id:'foreign',settings:{...saved.settings,general:{...saved.settings.general,lots:99}}};
 await loadButton().listeners.click();getOverride=null;
 assert.equal(currentDraft(),oldDraft,'mismatched saved load must not replace draft');
 assert.equal(storage.get('ab_S2'),oldRaw);
 assert.equal(storage.get('gb_active_id'),oldActive);
 assert.equal(vm.runInContext('VLT.active',ctx),'original');
 assert.equal(page(),'pre');
 assert.match(text(nodes['t-pre']),/receipt does not match/);
 getOverride={...saved,updated:'different-revision'};
 await loadButton().listeners.click();getOverride=null;
 assert.equal(currentDraft(),oldDraft);assert.equal(storage.get('gb_active_id'),oldActive);
 assert.equal(cnt('/api/vault/get'),beforeLoad+2);
 approve=false;await loadButton().listeners.click();approve=true;
 assert.equal(cnt('/api/vault/get'),beforeLoad+2,'cancelled load makes no request');
 let releaseLoad;getWait=new Promise(resolve=>releaseLoad=resolve);
 const load=loadButton(),loading=load.listeners.click();await load.listeners.click();
 assert.equal(cnt('/api/vault/get'),beforeLoad+3,'pending load cannot issue duplicate GET');
 vm.runInContext('S.general.lots=11;persist()',ctx);
 const editedDraft=currentDraft();
 releaseLoad(clone(saved));await loading;getWait=null;
 assert.equal(currentDraft(),editedDraft,'late saved load cannot overwrite new edits');
 assert.equal(vm.runInContext('VLT.active',ctx),'original');
 assert.match(text(nodes['t-pre']),/draft or Library changed/);

 // A failed draft persistence must not attach the newly selected active
 // record. The old draft stays in memory and storage; no server update.
 const storedDraft=storage.get('ab_S2'),originalSet=ctx.localStorage.setItem;
 ctx.localStorage.setItem=(k,v)=>{if(k==='ab_S2')throw Error('draft write unavailable');originalSet(k,v);};
 await loadButton().listeners.click();ctx.localStorage.setItem=originalSet;
 assert.equal(currentDraft(),editedDraft);
 assert.equal(storage.get('ab_S2'),storedDraft);
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(storage.get('gb_active_id'),undefined);
 assert.match(text(nodes['t-pre']),/Load not confirmed/);

 // If draft persistence works but the active-pointer write fails, the
 // new draft is available without any authority to update a saved record.
 ctx.localStorage.setItem=(k,v)=>{if(k==='gb_active_id')throw Error('pointer write unavailable');originalSet(k,v);};
 await loadButton().listeners.click();ctx.localStorage.setItem=originalSet;
 assert.equal(page(),'build');assert.equal(JSON.parse(currentDraft()).general.lots,2);
 assert.equal(storage.get('ab_S2'),currentDraft());
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(storage.get('gb_active_id'),undefined);
 assert.match(nodes.status.textContent,/detached draft/);
 assert.equal(await vm.runInContext('updateActive()',ctx),false);
 // A concurrent draft change after our pointer write must not leave
 // our pointer persisted and bind that unrelated draft after a reload.
 const foreignDraft=JSON.stringify({...defaults,general:{...defaults.general,lots:77}});
 vm.runInContext('showTab("pre")',ctx);
 ctx.localStorage.setItem=(k,v)=>{originalSet(k,v);if(k==='gb_active_id')originalSet('ab_S2',foreignDraft);};
 await loadButton().listeners.click();ctx.localStorage.setItem=originalSet;
 assert.equal(page(),'build');assert.equal(storage.get('ab_S2'),foreignDraft);
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(storage.get('gb_active_id'),undefined,'unconfirmed pointer written by this Load must be cleared');
 assert.equal(await vm.runInContext('updateActive()',ctx),false);

 // Another window's distinct active identity is not ours to clear.
 vm.runInContext('showTab("pre")',ctx);
 ctx.localStorage.setItem=(k,v)=>{originalSet(k,v);if(k==='gb_active_id'){originalSet('ab_S2',foreignDraft);originalSet('gb_active_id','other-window');}};
 await loadButton().listeners.click();ctx.localStorage.setItem=originalSet;
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(storage.get('gb_active_id'),'other-window');
 assert.equal(storage.get('ab_S2'),foreignDraft);
 storage.delete('gb_active_id');

 // A transient readback error after writing our pointer must also clean it.
 vm.runInContext('showTab("pre")',ctx);
 const originalGet=ctx.localStorage.getItem;let failReadback=false;
 ctx.localStorage.setItem=(k,v)=>{originalSet(k,v);if(k==='gb_active_id')failReadback=true;};
 ctx.localStorage.getItem=k=>{if(k==='ab_S2'&&failReadback){failReadback=false;throw Error('readback unavailable');}return originalGet(k);};
 await loadButton().listeners.click();
 ctx.localStorage.setItem=originalSet;ctx.localStorage.getItem=originalGet;
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(storage.get('gb_active_id'),undefined);

 // If browser storage refuses cleanup, disable Update and tell the user
 // not to reload until the persisted identity can be resolved.
 vm.runInContext('showTab("pre")',ctx);
 const originalRemove=ctx.localStorage.removeItem;
 ctx.localStorage.setItem=(k,v)=>{originalSet(k,v);if(k==='gb_active_id')originalSet('ab_S2',foreignDraft);};
 ctx.localStorage.removeItem=k=>{if(k==='gb_active_id'&&storage.get(k)===saved.id)throw Error('remove unavailable');originalRemove(k);};
 await loadButton().listeners.click();
 ctx.localStorage.setItem=originalSet;ctx.localStorage.removeItem=originalRemove;
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(await vm.runInContext('updateActive()',ctx),false);
 assert.match(nodes.status.textContent,/active identity could not be cleared or verified.*resolve storage before reloading/);
 storage.delete('gb_active_id');
 vm.runInContext('showTab("pre")',ctx);
 await loadButton().listeners.click();
 assert.equal(page(),'build');assert.equal(JSON.parse(currentDraft()).general.lots,2);
 assert.equal(storage.get('ab_S2'),currentDraft());
 assert.equal(vm.runInContext('VLT.active',ctx),saved.id);
 assert.equal(storage.get('gb_active_id'),saved.id);
 assert.equal(cnt('/api/vault/update'),0,'load never updates the saved strategy');
 assert.deepEqual(server[1],saved,'source saved strategy unchanged by load');
 // JSON import is always a detached working draft. A saved Library
 // record selected before import can never become its Update target.
 vm.runInContext('showTab("pre")',ctx);
 const imported=clone(defaults);imported.general.lots=19;
 const fillImport=value=>{
   const input=find(nodes['t-pre'],n=>n.tag==='textarea');
   assert.ok(input);input.value=value;
   const action=byLabel(nodes['t-pre'],'Import settings as new draft')||
     find(nodes['t-pre'],n=>n.tag==='button'&&text(n).trim()==='Import');
   assert.ok(action);action.listeners.click();
 };
 fillImport(JSON.stringify(imported));
 assert.equal(page(),'build');assert.equal(JSON.parse(currentDraft()).general.lots,19);
 assert.equal(storage.get('ab_S2'),currentDraft());
 assert.equal(vm.runInContext('VLT.active',ctx),null,'imported draft cannot inherit an active saved strategy');
 assert.equal(storage.get('gb_active_id'),undefined);
 assert.equal(await vm.runInContext('updateActive()',ctx),false);
 assert.deepEqual(server[1],saved);
 vm.runInContext('setActive("original");showTab("pre")',ctx);
 const preImport=currentDraft(),preImportRaw=storage.get('ab_S2');
 for(const invalid of ['{','null','[]','{"general":3}','{"cases":[null]}']){
   fillImport(invalid);
   assert.equal(page(),'pre');assert.equal(currentDraft(),preImport);
   assert.equal(storage.get('ab_S2'),preImportRaw);
   assert.equal(storage.get('gb_active_id'),'original');
 }
 approve=false;fillImport(JSON.stringify(defaults));approve=true;
 assert.equal(currentDraft(),preImport);assert.equal(storage.get('gb_active_id'),'original');

 // Recovery protects the damaged original and temporary draft, even when
 // the pasted JSON itself is valid.
 storage.set('ab_S2','damaged-original');
 vm.runInContext('GB_DRAFT_RECOVERY={raw:"damaged-original"}',ctx);
 fillImport(JSON.stringify(defaults));
 assert.equal(currentDraft(),preImport);assert.equal(storage.get('ab_S2'),'damaged-original');
 assert.equal(storage.get('gb_active_id'),'original');
 assert.match(text(nodes['t-pre']),/Resolve browser draft recovery/);
 vm.runInContext('GB_DRAFT_RECOVERY=null',ctx);storage.set('ab_S2',preImportRaw);

 // If the confirmation opens while another window changed draft storage,
 // the Import must not overwrite the newer persisted draft.
 const originalConfirm=ctx.confirm;
 ctx.confirm=()=>{storage.set('ab_S2',foreignDraft);return true;};
 fillImport(JSON.stringify(defaults));ctx.confirm=originalConfirm;
 assert.equal(currentDraft(),preImport);assert.equal(storage.get('ab_S2'),foreignDraft);
 assert.equal(storage.get('gb_active_id'),'original');
 storage.set('ab_S2',preImportRaw);

 // Failed identity removal must leave both original draft and identity.
 ctx.localStorage.removeItem=k=>{if(k==='gb_active_id')throw Error('cannot detach');originalRemove(k);};
 fillImport(JSON.stringify(defaults));ctx.localStorage.removeItem=originalRemove;
 assert.equal(currentDraft(),preImport);assert.equal(storage.get('ab_S2'),preImportRaw);
 assert.equal(storage.get('gb_active_id'),'original');assert.equal(vm.runInContext('VLT.active',ctx),'original');
 // Failed draft write after a successful detachment does not replace the
 // in-memory working draft, and no saved record can be accidentally updated.
 ctx.localStorage.setItem=(k,v)=>{if(k==='ab_S2')throw Error('write unavailable');originalSet(k,v);};
 fillImport(JSON.stringify(defaults));ctx.localStorage.setItem=originalSet;
 assert.equal(currentDraft(),preImport);assert.equal(storage.get('ab_S2'),preImportRaw);
 assert.equal(storage.get('gb_active_id'),undefined);
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(await vm.runInContext('updateActive()',ctx),false);
 // A distinct pointer selected during browser persistence is not ours to
 // clear. Do not publish the import in memory or attach that identity.
 ctx.localStorage.setItem=(k,v)=>{originalSet(k,v);if(k==='ab_S2')originalSet('gb_active_id','other-window');};
 fillImport(JSON.stringify(defaults));ctx.localStorage.setItem=originalSet;
 assert.equal(page(),'pre');assert.equal(currentDraft(),preImport);
 assert.equal(vm.runInContext('VLT.active',ctx),null);
 assert.equal(storage.get('gb_active_id'),'other-window');
 assert.match(text(nodes['t-pre']),/Import not confirmed.*resolve browser draft storage before retrying or reloading/);
 storage.delete('gb_active_id');storage.set('ab_S2',preImportRaw);
 fillImport(JSON.stringify(defaults));
 assert.equal(page(),'build');assert.equal(JSON.parse(currentDraft()).general.lots,1);
 assert.equal(storage.get('ab_S2'),currentDraft());assert.equal(storage.get('gb_active_id'),undefined);
 assert.equal(cnt('/api/vault/update'),0);
 assert.deepEqual(server[1],saved);
 console.log('Offline acceptance: legacy summary-only fallback + automatic durable receipt, exact report reopen without rerun, distinct runs and unchanged original settings PASS.');
})().catch(e=>{console.error(e);process.exitCode=1});

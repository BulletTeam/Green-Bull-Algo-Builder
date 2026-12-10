/* ---------- গ্লোবাল শেল: সাইডবার, ড্রয়ার, নিচের নেভ, সার্চ, বেল, ফুলস্ক্রিন ---------- */
const BNAV = ['home', 'scan', 'sai', 'pf'];            // নিচের নেভ (মাঝে বুল = GB AI); বাকিটা "Menu" ড্রয়ারে
function navBtn(p,cls){
  const button=h('button',{'data-tab':p[0],type:'button',class:cls||'','aria-label':p[1],
    on:{click:()=>showTab(p[0])}},h('span',{html:ic(p[3]),'aria-hidden':'true'}),h('span',{},p[1]));
  gbBindCatalogWarm(button,p[0]);return button;
}
let gbShellBound=false,gbDrawerFocus=null;
function buildShell() {
  const side = $('#side'), dr = $('#drawer .dpn'); side.innerHTML = ''; dr.innerHTML = '';
  const available=PAGES.filter(p=>document.getElementById('t-'+p[0]));
  const groups=[...new Set(available.map(p=>p[2]))];
  const fill = box => groups.forEach(g => { box.append(h('div', {class: 'ngrp'}, g)); available.filter(p => p[2] === g).forEach(p => box.append(navBtn(p, 'ni'))); });
  fill(side);
  side.append(h('div', {class: 'pro'}, h('b', {html: ic('shield') + ' Local Workspace'}), h('span', {}, 'Local workspace · feature and broker availability depend on verified runtime evidence'), h('button', {class: 'btn p', on: {click: () => showTab('profile')}}, 'Profile খুলুন')));
  dr.append(h('div', {class: 'dhead'}, h('b', {}, 'Green Bull'), h('button', {class: 'ibtn', id: 'dclose', type:'button', 'aria-label':'Close menu', html: ic('close')})));
  fill(dr);
  dr.append(h('button',{class:'ni',on:{click:()=>{shellClose();openAppPanel();}}},'Install app / Live status'));
  side.append(h('button',{class:'ni',on:{click:openAppPanel}},'Install app / Live status'));
  const bn = $('#bnav'); bn.innerHTML = '';
  const mk_ = id => navBtn(PAGES.find(p => p[0] === id));
  bn.append(mk_('home'), mk_('scan'));
  const bull = h('button', {'data-tab': 'sai', class: 'bull', 'aria-label': 'GB AI', on: {click: () => openOmniAI()}}); bull.innerHTML = '<svg viewBox="0 0 64 64"><use href="#bull"/></svg>'; bn.append(bull);
  bn.append(mk_('pf'));
  const mb = h('button', {class:'menu',type:'button','aria-label':'Menu','aria-controls':'drawer','aria-expanded':'false',on:{click:shellOpen}}); mb.innerHTML = ic('menu') + '<span>Menu</span>'; bn.append(mb);
  $('#menubtn').innerHTML=ic('menu');$('#menubtn').setAttribute('aria-controls','drawer');$('#menubtn').setAttribute('aria-expanded','false');if(!gbShellBound)$('#bellbtn').insertAdjacentHTML('afterbegin',ic('bell')); $('#fsbtn').innerHTML = ic('expand'); $('.gsi').innerHTML = ic('search');
  $('#menubtn').onclick = shellOpen; $('#drawer .dbg').onclick = shellClose; const dc = $('#dclose'); if (dc) dc.onclick = shellClose;
  $('#fsbtn').onclick = () => { try { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); } catch (e) {} };
  $('#bellbtn').onclick = toggleBell;
  if(!gbShellBound){
    gbShellBound=true;
    document.addEventListener('keydown',e=>{
      const drawer=$('#drawer');
      if(e.key==='Tab'&&drawer&&!drawer.hidden){
        const targets=[...drawer.querySelectorAll('button:not([disabled])')];
        if(targets.length){
          const index=targets.indexOf(document.activeElement);
          if(index<0||(!e.shiftKey&&index===targets.length-1)||(e.shiftKey&&index===0)){
            e.preventDefault();targets[e.shiftKey?targets.length-1:0].focus();
          }
        }
      }
      if(e.key==='/'&&drawer.hidden&&!/INPUT|TEXTAREA|SELECT/.test((document.activeElement||{}).tagName||'')){e.preventDefault();$('#gs').focus();}
      if(e.key==='Escape'){shellClose();closeOmniAI();gbCloseSearch();}
    });
    initSearch();mountOmniAI();
  }
}
function shellOpen(){
  const d=$('#drawer');if(!d||!d.hidden)return;
  gbDrawerFocus=document.activeElement;d.hidden=false;
  const panel=$('#drawer .dpn');if(panel){panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','true');panel.setAttribute('aria-label','Navigation menu');}
  for(const button of [$('#menubtn'),$('#bnav .menu')])if(button)button.setAttribute('aria-expanded','true');
  $('#dclose')?.focus();gbWarmVisibleCatalog('#drawer');
}
function shellClose(){
  const d=$('#drawer'),wasOpen=d&&!d.hidden;
  if(d)d.hidden=true;
  for(const button of [$('#menubtn'),$('#bnav .menu')])if(button)button.setAttribute('aria-expanded','false');
  if(wasOpen&&gbDrawerFocus?.isConnected)gbDrawerFocus.focus();gbDrawerFocus=null;
  const bell=$('#bellpn');if(bell)bell.hidden=true;
  gbCloseSearch();
}
/* Share one small, short-lived stored catalog across search and route entry.
   No private account, broker, strategy, quote or execution route is warmed. */
const GB_CATALOG_TABS=new Set(['stock','mchart','fund']);
const GB_CATALOG_ROWS=10000,GB_CATALOG_BYTES=1024*1024,GB_CATALOG_TTL=45000;
let gbSearchGeneration=0,gbUniverseCache=null,gbCatalogScope=null,gbCatalogWarm=null,gbCatalogRetryAt=0,gbCatalogUnlock=null;
function gbCloseSearch(){
  gbSearchGeneration++;const box=$('#gsr'),input=$('#gs');
  if(box){box.hidden=true;box.replaceChildren();}if(input)input.setAttribute('aria-expanded','false');
}
function gbCatalogProfile(){return typeof PROF!=='undefined'&&typeof PROF?.active==='string'?PROF.active:null;}
function gbSyncUniverseScope(){
  const profile=gbCatalogProfile(),meta=META;
  if(!gbCatalogScope||gbCatalogScope.profile!==profile||gbCatalogScope.meta!==meta){
    if(gbUniverseCache?.controller)gbUniverseCache.controller.abort();
    gbUniverseCache=null;UNI_CACHE=null;gbCatalogRetryAt=0;gbCatalogScope={profile,meta};
  }
  if(gbUniverseCache&&!gbUniverseCache.pending&&Date.now()>=gbUniverseCache.expires){
    gbUniverseCache=null;UNI_CACHE=null;
  }
  return gbCatalogScope;
}
async function gbReadStoredCatalog(signal){
  const r=await fetch('/api/mkt/universe',{method:'GET',mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',signal});
  if(!r.ok){const error=new Error('market_service_unavailable');error.status=r.status;throw error;}
  if(!r.body||Number(r.headers.get('Content-Length')||0)>GB_CATALOG_BYTES)throw new Error('catalog_response_exceeds_budget');
  const reader=r.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true}),parts=[];
  let bytes=0,complete=false;
  try{
    for(;;){
      const {value,done}=await reader.read();
      if(done){complete=true;break;}
      bytes+=value.byteLength;
      if(bytes>GB_CATALOG_BYTES)throw new Error('catalog_response_exceeds_budget');
      parts.push(decoder.decode(value,{stream:true}));
    }
    parts.push(decoder.decode());
    return JSON.parse(parts.join(''));
  }finally{
    if(!complete)reader.cancel().catch(()=>{});
    reader.releaseLock();
  }
}
function gbShellUniverse(){
  const scope=gbSyncUniverseScope();
  if(!scope.meta)return Promise.reject(new Error('market_service_unavailable'));
  if(gbUniverseCache?.pending)return gbUniverseCache.pending;
  if(gbUniverseCache?.symbols)return Promise.resolve(gbUniverseCache.symbols);
  const controller=new AbortController(),entry={scope,controller,expires:0,symbols:null,pending:null};
  gbUniverseCache=entry;
  const timeout=setTimeout(()=>controller.abort(),4000);
  entry.pending=Promise.resolve().then(()=>gbReadStoredCatalog(controller.signal)).then(r=>{
    if(gbSyncUniverseScope()!==scope||gbUniverseCache!==entry||controller.signal.aborted)throw new Error('stale_revision');
    if(r?.error||!Array.isArray(r?.items)||r.items.length>GB_CATALOG_ROWS)throw new Error('market_service_unavailable');
    const symbols=[];
    for(const row of r.items){
      if(typeof row?.sym!=='string'||!row.sym.trim()||row.sym.length>40)throw new Error('market_service_unavailable');
      symbols.push(row.sym);
    }
    entry.symbols=Object.freeze([...new Set(symbols)]);entry.expires=Date.now()+GB_CATALOG_TTL;
    UNI_CACHE=entry.symbols;return entry.symbols;
  }).catch(e=>{
    if(gbUniverseCache===entry){gbUniverseCache=null;UNI_CACHE=null;}
    throw e;
  }).finally(()=>{clearTimeout(timeout);entry.pending=null;entry.controller=null;});
  return entry.pending;
}
function gbCatalogVisible(control){
  if(!control?.isConnected||!control.getClientRects().length)return false;
  const box=control.getBoundingClientRect();
  return box.width>0&&box.height>0&&box.bottom>0&&box.right>0&&box.top<innerHeight&&box.left<innerWidth;
}
function gbCatalogNetworkAllowed(){
  const network=navigator.connection;
  return navigator.onLine!==false&&!network?.saveData&&!['slow-2g','2g'].includes(network?.effectiveType);
}
function gbQueueCatalogWarm(target,control){
  if(!GB_CATALOG_TABS.has(target)||!gbCatalogVisible(control)||document.hidden||!gbCatalogNetworkAllowed())return;
  const scope=gbSyncUniverseScope();
  if(!scope.meta||!scope.profile||gbUniverseCache||gbCatalogWarm||Date.now()<gbCatalogRetryAt)return;
  const run=()=>{
    gbCatalogWarm=null;
    if(document.hidden||!gbCatalogVisible(control)||gbSyncUniverseScope()!==scope||!gbCatalogNetworkAllowed())return;
    gbShellUniverse().catch(()=>{if(gbCatalogScope===scope)gbCatalogRetryAt=Date.now()+5000;});
  };
  // Only one speculative job can be queued; it never competes with an
  // existing catalog request. A click consumes the same single flight.
  gbCatalogWarm=typeof requestIdleCallback==='function'?requestIdleCallback(run,{timeout:250}):setTimeout(run,60);
}
function gbBindCatalogWarm(control,target){
  if(!GB_CATALOG_TABS.has(target))return;
  const warm=()=>gbQueueCatalogWarm(target,control);
  control.addEventListener('pointerenter',warm,{passive:true});control.addEventListener('focus',warm);
}
function gbWarmVisibleCatalog(selector='#gbQuickTabs'){
  for(const control of document.querySelectorAll(selector+' button')){
    const id=control.dataset.quickTab||control.dataset.tab;
    if(GB_CATALOG_TABS.has(id)&&gbCatalogVisible(control)){gbQueueCatalogWarm(id,control);return;}
  }
}
function initSearch(){
  const gs=$('#gs'),box=$('#gsr');
  gs.setAttribute('aria-controls','gsr');gs.setAttribute('aria-expanded','false');
  box.setAttribute('aria-label','Search results');
  gs.addEventListener('input',async()=>{
    const q=gs.value.trim().toLowerCase().slice(0,64),gen=++gbSearchGeneration;
    box.replaceChildren();if(!q){gbCloseSearch();return;}
    box.hidden=false;gs.setAttribute('aria-expanded','true');
    const pages=PAGES.filter(p=>gbTabAvailable(p)&&p[1].toLowerCase().includes(q)).slice(0,4);
    let scope=null;
    const current=()=>gen===gbSearchGeneration&&(!scope||gbSyncUniverseScope()===scope)&&gs.value.trim().toLowerCase().slice(0,64)===q&&!box.hidden;
    pages.forEach(p=>box.append(h('button',{type:'button',on:{click:()=>{if(!current())return;gs.value='';gbCloseSearch();showTab(p[0]);}}},
      h('span',{html:ic(p[3])}),p[1],h('small',{},'পেজ'))));
    const evidence=h('div',{});box.append(evidence);evidence.append(gbUIState('loading','Reading stored instrument catalog'));
    try{
      if(gbCatalogUnlock)await gbCatalogUnlock;
      if(!current())return;scope=gbSyncUniverseScope();
      const symbols=await gbShellUniverse();if(!current())return;
      const matched=symbols.filter(s=>s.toLowerCase().includes(q)).slice(0,6);evidence.replaceChildren();
      for(const s of matched)evidence.append(h('button',{type:'button',on:{click:()=>{if(!current())return;gs.value='';gbCloseSearch();openMChart(s);}}},
        h('span',{html:ic('stock')}),s,h('small',{},'স্টক · stored catalog')));
      if(!pages.length&&!matched.length)evidence.append(gbUIState('empty','No matching page or stored symbol',{source:'NSE instrument catalog'}));
    }catch(e){if(current())evidence.replaceChildren(gbUIState(gbFailureState(e),'Instrument search unavailable; page matches remain',{source:'Stored instrument catalog'}));}
  });
  document.addEventListener('click',e=>{if(!e.target.closest('.gsearch'))gbCloseSearch();if(!e.target.closest('#bellpn')&&!e.target.closest('#bellbtn'))$('#bellpn').hidden=true;});
}
/* Notifications: explicit read state, no implicit acknowledgement on opening. */
let gbBellState={scope:null,state:'unavailable',items:[],unread:null,at:null},gbBellRequest=null;
function gbBellScope(){return typeof PROF!=='undefined'&&PROF?PROF.active||null:null;}
function gbBellCurrent(){
  const scope=gbBellScope();
  if(gbBellState.scope!==scope){gbBellState={scope,state:'unavailable',items:[],unread:null,at:null};window.BELL=[];}
  return gbBellState;
}
function gbBellBadge(){
  const state=gbBellCurrent(),badge=$('#bellc');if(!badge)return;
  badge.hidden=state.unread===null||state.unread===0;
  badge.textContent=state.unread===null?'':state.unread>9?'9+':String(state.unread);
  badge.title=state.state==='stale'?'Last observed unread count · stale':'Observed unread count';
}
async function pollBell(){
  const state=gbBellCurrent(),scope=state.scope;
  if(gbBellRequest&&gbBellRequest.scope===scope)return gbBellRequest.pending;
  const request={scope,pending:null};gbBellRequest=request;
  request.pending=(async()=>{
    try{
      const r=await api('/api/alerts/events?limit=8');
      if(r?.error)throw new Error(r.error);
      if(!Array.isArray(r?.items)||r.items.length>8||!Number.isInteger(r.unread)||r.unread<0)throw new Error('Invalid notification response');
      if(gbBellRequest!==request||gbBellScope()!==scope)return;
      gbBellState={scope,state:'observed',items:r.items,unread:r.unread,at:Date.now()};window.BELL=r.items;
    }catch(e){if(gbBellRequest===request&&gbBellScope()===scope)gbBellState={...state,state:state.at===null?gbFailureState(e):'stale'};}
    finally{if(gbBellRequest===request){gbBellRequest=null;gbBellBadge();if(!$('#bellpn').hidden)gbRenderBell();}}
  })();
  return request.pending;
}
function gbRenderBell(){
  const pn=$('#bellpn'),state=gbBellCurrent();
  pn.replaceChildren(h('div',{class:'bph'},h('b',{},'নোটিফিকেশন'),h('button',{type:'button',class:'lnk',on:{click:()=>showTab('alerts')}},'সব দেখুন →')));
  if(state.state!=='observed'){
    pn.append(gbUIState(state.state,state.state==='stale'?'Showing last observed notifications':'Notification data not verified',{source:'Local notification journal',retry:()=>pollBell()}));
  }
  for(const e of state.items){
    const severity=['critical','warning','info'].includes(e.severity)?e.severity:'info';
    pn.append(h('div',{class:'bpi '+severity},h('i',{class:'sdot '+({critical:'r',warning:'y'}[severity]||'g')}),
      h('div',{},h('b',{},e.title||'Notification'),h('small',{},e.body||''),h('small',{},String(e.ts||'').replace('T',' ').slice(0,16)))));
  }
  if(state.state==='observed'&&!state.items.length)pn.append(gbUIState('empty','কোনো নোটিফিকেশন নেই।',{source:'Local notification journal'}));
  if(state.state==='observed'&&state.unread>0)pn.append(h('button',{type:'button',class:'btn',on:{click:async e=>{
    const scope=state.scope,button=e.currentTarget;if(gbBellScope()!==scope)return;button.disabled=true;
    try{const r=await api('/api/alerts/ack',{all:true});if(r?.error)throw new Error(r.error);if(gbBellScope()===scope)await pollBell();}
    catch(err){if(gbBellScope()===scope)pn.append(gbUIState(gbFailureState(err),'Read acknowledgement not confirmed'));}
    finally{button.disabled=false;}
  }}},'Mark all read'));
}
function toggleBell(){
  const pn=$('#bellpn');if(!pn.hidden){pn.hidden=true;return;}
  pn.hidden=false;gbRenderBell();pollBell();
}

/* ---------- পেজ রেজিস্ট্রি + ট্যাব বদল ---------- */
const PAGES = [
  // id, নাম, গ্রুপ, আইকন, রেন্ডার-ফাংশন, Run-বার লুকাবে?
  ['home', 'Dashboard', 'Market', 'home', 'renderHome', 1],
  ['scan', 'Market Scanner', 'Market', 'scan', 'renderScanner', 1],
  ['stock', 'Stock Analysis', 'Market', 'stock', 'renderStock', 1],
  ['mchart', 'Advanced Charts', 'Market', 'chart', 'renderMChart', 1],
  ['intel', 'Market Intelligence', 'Market', 'globe', 'renderIntel', 1],
  ['sai', 'GB AI', 'Market', 'ai', 'renderScreenAI', 1],
  ['fund', 'Fundamental Research', 'Market', 'fund', 'renderFund', 1],
  ['pf', 'Portfolio', 'Portfolio', 'wallet', 'renderPortAna', 1],
  ['pfa', 'Portfolio Analytics', 'Portfolio', 'analytics', 'renderPortfolioAnalytics', 1],
  ['build', 'Algo Builder', 'Strategy', 'build', null, 0],
  ['res', 'Backtest Results', 'Strategy', 'flask', null, 0],
  ['paper', 'Paper Trading', 'Strategy', 'paper', 'renderPaperPage', 1],
  ['pre', 'Strategy Library', 'Strategy', 'library', null, 1],
  ['data', 'Data Manager', 'System', 'data', 'renderData', 1],
  ['alerts', 'Alerts Center', 'System', 'bell', 'renderAlerts', 1],
  ['profile', 'Profile', 'System', 'user', 'renderProfilePage', 1],
  ['settings', 'Settings', 'System', 'gear', 'renderSettings', 1],
];
let CUR_TAB = 'home',GB_TAB_GENERATION=0,GB_PENDING_RESULT=null;
// Contextual shortcuts: navigation only, never Run, order, or state mutation.
const QUICK_TABS = Object.freeze({
  home:['scan','mchart','stock','pf','build'],
  scan:['stock','mchart','fund','build','alerts'],
  stock:['mchart','fund','scan','pf','sai'],
  mchart:['stock','scan','intel','build','sai'],
  intel:['scan','mchart','stock','fund','sai'],
  sai:['stock','mchart','fund','scan','build'],
  fund:['stock','mchart','pf','scan','sai'],
  pf:['pfa','stock','mchart','alerts','scan'],
  pfa:['pf','stock','fund','mchart','sai'],
  build:['res','pre','mchart','paper','scan'],
  res:['build','pre','mchart','paper','data'],
  ai:['build','res','pre','scan','mchart'],
  paper:['build','res','pre','mchart','alerts'],
  pre:['build','res','paper','mchart','scan'],
  data:['scan','build','res','mchart','settings'],
  alerts:['scan','mchart','paper','pf','settings'],
  profile:['settings','pf','alerts','home'],
  settings:['profile','pf','alerts','home']
});
function gbResolveTab(t){
  if(t==='tune')return 'res';
  if(t==='ai')return 'sai';
  return PAGES.some(p=>p[0]===t)?t:'home';
}
function gbTabAvailable(pg){
  return !!pg&&!!document.getElementById('t-'+pg[0])&&
    (META||['profile','settings'].includes(pg[0]))&&
    (['build','res','pre'].includes(pg[0])||typeof window[pg[4]]==='function');
}
function renderQuickTabs(t){
  const nav=document.getElementById('gbQuickTabs');
  if(!nav)return;
  const pg=PAGES.find(p=>p[0]===t);
  document.getElementById('gbQuickContext').textContent=pg?pg[1]:'Quick navigation';
  nav.replaceChildren();
  for(const id of new Set(QUICK_TABS[t]||[])){
    const target=PAGES.find(p=>p[0]===id);
    if(id===t||!gbTabAvailable(target))continue;
    const b=document.createElement('button');b.type='button';
    b.dataset.quickTab=id;b.textContent=target[1];b.title='Open '+target[1];b.setAttribute('aria-label','Open '+target[1]);
    gbBindCatalogWarm(b,id);b.addEventListener('click',()=>showTab(id));nav.append(b);
  }
  nav.scrollLeft=0;

}

const PGHEAD = {
  build: ['Algo Builder', 'স্ট্র্যাটেজির লজিক, এন্ট্রি/এক্সিট শর্ত, অপশন লেগ ও রিস্ক নিয়ম এক জায়গায় সাজান', 'build'],
  res: ['Backtest Results', 'ইকুইটি কার্ভ, ড্রডাউন, ট্রেড-বিশ্লেষণ ও স্ট্র্যাটেজি স্বাস্থ্য-পরীক্ষা', 'flask'],
  sai: ['GB AI', 'প্রশ্নোত্তর, স্ট্র্যাটেজি যাচাই ও অর্ডার-প্রস্তাব — একটিই সহকারী', 'ai'],
  paper: ['Paper Trading', 'ভার্চুয়াল ট্রেডিং — আসল ব্রোকার-অর্ডার কখনও যায় না', 'paper'],
  pre: ['Strategy Library', 'আপনার সংরক্ষিত ও বিল্ট-ইন স্ট্র্যাটেজি', 'library'],
  data: ['Data Manager', 'ডেটাসেট, কভারেজ ও গুণমান', 'data'],
};
function pgHead(t) {
  const e = $('#pghead'), d = PGHEAD[t]; if (!e) return;
  if (!d) { e.hidden = true; return; }
  e.hidden = false; e.innerHTML = ''; e.append(h('span', {class: 'pgic', html: (typeof ic === 'function' ? ic(d[2]) : '')}), h('div', {}, h('h2', {}, d[0]), h('p', {}, d[1])));
}
function showTab(t) {
  if(t==='ai'&&typeof GBAI!=='undefined')GBAI.sub='advisor';
  t=gbResolveTab(t);
  const pg=PAGES.find(p=>p[0]===t),gen=++GB_TAB_GENERATION,previous=CUR_TAB;
  CUR_TAB=t;
  document.querySelectorAll('[data-tab]').forEach(b=>{
    const active=b.dataset.tab===t;b.classList.toggle('on',active);
    if(active)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  });
  PAGES.forEach(p=>{const el=$('#t-'+p[0]);if(el){el.hidden=p[0]!==t;if(el.hidden)el.removeAttribute('aria-busy');}});
  const bar=document.querySelector('.bar');if(bar)bar.style.display=pg[5]?'none':'';
  if(previous!==t&&['home','mchart','stock'].includes(previous)){
    const el=$('#t-'+previous);
    if(el){el.querySelectorAll('.lcard').forEach(c=>{if(c.stop)c.stop();});el.innerHTML='';}
  }
  const root=$('#t-'+t);
  const current=()=>CUR_TAB===t&&GB_TAB_GENERATION===gen;
  const finish=()=>{if(current()&&root)root.removeAttribute('aria-busy');};
  const fail=e=>{if(!current()||!root)return;root.removeAttribute('aria-busy');
    root.replaceChildren(gbUIState(gbFailureState(e),'Page failed: '+(e?.message||'unknown error'),{retry:()=>showTab(t)}));};
  try {
    if(!META&&!['profile','settings'].includes(t)){
      if(root)root.replaceChildren(gbUIState('unavailable','Startup metadata unavailable — reload',{retry:()=>location.reload()}));
    }else if(!gbTabAvailable(pg))throw new Error('Page renderer not available');
    else{
      let task;
      if(root){root.setAttribute('aria-busy','true');
        if(!root.childNodes.length&&t!=='res')root.append(gbUIState('loading','Loading selected workspace'));}
      if(t==='build')renderBuild();
      else if(t==='pre')renderPresets();
      else if(t==='res'){
        if(GB_PENDING_RESULT){
          const pending=GB_PENDING_RESULT;GB_PENDING_RESULT=null;
          if(pending.meta===META&&pending.result===LAST)renderResults(pending.result);
        }
        if(root&&!LAST&&!root.childNodes.length)root.append(gbUIState('empty','Run a backtest to view historical results'));
        renderBacktestComparison();drawEq();setTimeout(()=>{if(current())(SCAT_REDRAW||(()=>0))();},0);
      }
      else if(GB_CATALOG_TABS.has(t)){
        task=Promise.resolve(gbCatalogUnlock).then(()=>{
          if(!current())return;
          const enter=(scope,retry)=>gbShellUniverse().then(
            ()=>{if(current()&&gbSyncUniverseScope()===scope)return window[pg[4]]();},
            err=>{
              if(!current())return;
              const next=gbSyncUniverseScope();
              if(retry&&next!==scope)return enter(next,false);
              throw err;
            });
          return enter(gbSyncUniverseScope(),true);
        });
      }else task=window[pg[4]]();
      Promise.resolve(task).then(finish,fail);
    }
  }catch(e){fail(e);}
  pgHead(t);renderQuickTabs(t);shellClose();gbWarmVisibleCatalog();
  if(previous!==t)window.scrollTo({top:0,left:0,behavior:'instant'});
  try{if(location.hash!=='#'+t)location.hash=t;}catch(e){}
}
window.addEventListener('hashchange',()=>{
  const raw=location.hash.slice(1)||'home',target=gbResolveTab(raw);
  if(!META)return;
  if(CUR_TAB!==target||raw!==target)showTab(raw);
});
$('#run').addEventListener('click',async()=>{
  if(S?.general?.secondary_index){const status=$('#status');if(status)status.textContent='Secondary-index rules are historical saved setup research only. Save to Secure Library and open Screener → Saved Strategy Historical Entry Conditions.';return;}
  if(GB_DRAFT_RECOVERY){const status=$('#status');if(status)status.textContent=GB_DRAFT_RECOVERY_BLOCKED;return;}
  const invalid=$('#t-build input[data-gb-draft-number][aria-invalid="true"]');
  if(invalid){
    const status=$('#status');if(status)status.textContent=GB_DRAFT_RUN_INVALID;
    if(!$('#t-build')?.hidden){invalid.focus();invalid.reportValidity();}
    return;
  }
  const draft=JSON.parse(JSON.stringify(S)),meta=META,gen=GB_TAB_GENERATION;
  const copyOrigin=typeof VLT!=='undefined'&&VLT.copyOrigin&&VLT.copyDraft===S?JSON.parse(JSON.stringify(VLT.copyOrigin)):null;
  const result=await runJob({kind:'run',settings:draft,save_folder:copyOrigin?.folder||(typeof VLT!=='undefined'&&VLT.folder!=='all'&&VLT.folder!=='__trash'?VLT.folder:null)},'ব্যাকটেস্ট');
  if(!result)return;
  if(meta!==META){const status=$('#status');if(status)status.textContent='Backtest result not applied: dataset changed';return;}
  LASTRUN=JSON.stringify(result.saved_run&&result.report?.settings?result.report.settings:draft);
  if(result.saved_run){
    // The durable completion is server-owned; refreshing the list is not a save.
    try{
      const library=await api('/api/vault/list',{});
      if(meta===META&&Array.isArray(library.items)&&Array.isArray(library.folders))META.vault=library;
    }catch(_){$('#status').textContent='Completed run saved; refresh Strategy Library to view it.';}
    if(meta!==META)return;
  }
  if(typeof LASTCOPYORIGIN!=='undefined')LASTCOPYORIGIN=copyOrigin;
  if(gen===GB_TAB_GENERATION){
    renderResults(result);showTab('res');
  }else{
    // Keep the completed historical result without taking the user away from
    // their chosen route or substituting edits made after the job was sent.
    LAST=result;GB_PENDING_RESULT={meta,result};
    if(CUR_TAB==='res')showTab('res');
  }
});
window.addEventListener('resize', () => { if (!$('#t-res').hidden) { drawEq(); if (SCAT_REDRAW) SCAT_REDRAW(); } });

// Keep desktop fixed navigation below the real sticky header, including wrap/font changes.
const gbStickyHeader=document.querySelector('header.top');
function gbSyncHeaderHeight(){if(gbStickyHeader)document.documentElement.style.setProperty('--gb-header-height',gbStickyHeader.offsetHeight+'px');}
if(gbStickyHeader&&typeof ResizeObserver==='function')new ResizeObserver(gbSyncHeaderHeight).observe(gbStickyHeader);
window.addEventListener('resize',gbSyncHeaderHeight);gbSyncHeaderHeight();

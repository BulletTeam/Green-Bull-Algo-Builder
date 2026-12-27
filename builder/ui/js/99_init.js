const GB_PERF = {marks: {}, budgetMs: {shell: 800, meta: 3000, firstTab: 4000}, over: []};
function perfMark(name) {
  const t = Math.round(performance.now()); GB_PERF.marks[name] = t;
  try { performance.mark('gb:' + name); } catch (e) {}
  const b = GB_PERF.budgetMs[name]; if (b && t > b) GB_PERF.over.push(name + ':' + t + '>' + b);
}
function perfReport() {
  // Startup timings only (no user, symbol or account data); kept per browser session, bounded to 20 runs.
  try {
    const k = 'gb_perf_runs', runs = JSON.parse(sessionStorage.getItem(k) || '[]');
    runs.push({at: Date.now(), marks: GB_PERF.marks, over: GB_PERF.over}); sessionStorage.setItem(k, JSON.stringify(runs.slice(-20)));
  } catch (e) {}
}
// A damaged local draft must not blank the whole terminal or be silently
// overwritten by an unrelated default draft. Preserve its exact original text.
function gbDraftCompatible(value,template){
  if(template==null)return true;
  if(Array.isArray(template))return Array.isArray(value)&&(!template.length||value.every(v=>gbDraftCompatible(v,template[0])));
  if(typeof template==='object'){
    if(!value||typeof value!=='object'||Array.isArray(value))return false;
    return Object.keys(value).every(k=>!['__proto__','prototype','constructor'].includes(k)&&
      (!Object.prototype.hasOwnProperty.call(template,k)||gbDraftCompatible(value[k],template[k])));
  }
  return typeof value===typeof template&&(typeof value!=='number'||Number.isFinite(value));
}
function gbReadBrowserDraft(){
  const fallback=()=>fixSettings(META.defaults);
  let raw;
  try{raw=localStorage.getItem('ab_S2');}
  catch(_){GB_DRAFT_RECOVERY={raw:null};return fallback();}
  if(raw===null)return fallback();
  try{
    const saved=JSON.parse(raw);
    if(!gbDraftCompatible(saved,META.defaults)||
      (saved.cases!==undefined&&(!Array.isArray(saved.cases)||saved.cases.some(c=>!gbDraftCompatible(c,META.case)||
        ['entry','exit'].some(k=>c[k]!==undefined&&(!Array.isArray(c[k])||c[k].some(v=>!gbDraftCompatible(v,META.slot))))))))throw Error('Invalid saved draft shape');
    return fixSettings(saved);
  }catch(_){GB_DRAFT_RECOVERY={raw};return fallback();}
}
function gbShowDraftRecovery(message=''){
  const root=$('#gbDraftRecovery');if(!root)return;
  root.replaceChildren();root.hidden=true;
  const raw=GB_DRAFT_RECOVERY?.raw;
  let backup=null;try{backup=localStorage.getItem('ab_S2_recovery');}catch(_){}
  const download=(label,text)=>h('button',{type:'button',class:'btn s','aria-label':label,on:{click:()=>{
    let url,link;
    try{
      url=URL.createObjectURL(new Blob([text],{type:'text/plain'}));
      link=h('a',{href:url,download:'gb-browser-draft-recovery.txt'});
      document.body.append(link);link.click();
    }catch(_){gbShowDraftRecovery('Recovery download failed; the retained draft has not been removed.');}
    finally{if(link)link.remove();if(url)setTimeout(()=>URL.revokeObjectURL(url),1000);}
  }}},label);
  if(GB_DRAFT_RECOVERY){
    root.hidden=false;
    root.append(h('strong',{},raw===null?'Browser storage unavailable':'Could not restore original browser draft'),
      h('p',{},raw===null?'The temporary default draft is not being saved. Reopen when your browser storage is available.':
        'The original saved text remains untouched. Temporary defaults and edits are not autosaved; resolve recovery before running this draft.'));
    if(raw!==null){
      root.append(download('Download original browser draft',raw),
        h('button',{type:'button',class:'btn p','aria-label':'Start new local draft',on:{click:()=>{
          try{
            if(!GB_DRAFT_RECOVERY||GB_DRAFT_RECOVERY.raw!==raw||localStorage.getItem('ab_S2')!==raw)throw Error('Original changed');
            const previous=localStorage.getItem('ab_S2_recovery');
            if(previous!==null&&previous!==raw)throw Error('Earlier backup exists');
            if(previous===null)localStorage.setItem('ab_S2_recovery',raw);
            if(localStorage.getItem('ab_S2_recovery')!==raw)throw Error('Backup unconfirmed');
            const candidate=JSON.stringify(S);
            if(!gbDraftCompatible(S,META.defaults))throw Error('Invalid temporary draft');
            // A new draft must never inherit a stale saved-strategy pointer.
            localStorage.removeItem('gb_active_id');
            if(localStorage.getItem('gb_active_id')!==null)throw Error('Old active strategy still retained');
            VLT.active=null;
            localStorage.setItem('ab_S2',candidate);
            if(localStorage.getItem('ab_S2')!==candidate)throw Error('New draft unconfirmed');
            GB_DRAFT_RECOVERY=null;setActive(null);gbShowDraftRecovery('New local draft saved. Original damaged draft retained as a separate backup.');
          }catch(_){gbShowDraftRecovery('Could not preserve the original and confirm a new draft. No destructive overwrite is permitted without a verified backup.');}
        }}},'Start new local draft (retain original backup)'));
    }
  }
  if(backup!==null){
    root.hidden=false;
    root.append(h('p',{},'Previous damaged browser draft backup retained.'),
      download('Download previous damaged draft backup',backup));
  }
  if(message){root.hidden=false;root.append(h('p',{role:'status'},message));}
}
(async function init() {
  buildShell(); perfMark('shell');
  try {
    META = await homeRequest('/api/meta',undefined,20000); perfMark('meta');
    const i = META.info; setBase(i.base || 5);
    setHeader(i);
    S=gbReadBrowserDraft();
    if(GB_DRAFT_RECOVERY)VLT.active=null;
    gbShowDraftRecovery();
    if (S.general.tf % (i.base || 5)) S.general.tf = i.base || 5;
    const profileReady=loadProf();
    // A slow profile read must not hold an explicitly selected local page
    // forever. The catalog still fences any profile change at response time.
    gbCatalogUnlock=new Promise(resolve=>{
      const timer=setTimeout(resolve,1500);
      const settled=()=>{clearTimeout(timer);resolve();};
      profileReady.then(settled,settled);
    });
    showTab((location.hash || '').slice(1) || 'home'); perfMark('firstTab');
    requestAnimationFrame(() => setTimeout(perfReport, 0));
    gbCatalogUnlock.then(()=>{gbCatalogUnlock=null;});
    profileReady.then(()=>gbWarmVisibleCatalog(),()=>{});
    loadTicker(); pollBell();
    setInterval(()=>{if(!document.hidden)loadTicker();},30000);
    setInterval(()=>{if(!document.hidden)pollBell();},60000);
  } catch (e) {
    $('#dinfo').replaceChildren(h('span',{class:'pl'},'Startup error: '+e.message));
    const root=$('#t-home'); if(root){root.hidden=false;root.replaceChildren(h('div',{class:'note'},'Startup failed: '+e.message),h('button',{class:'btn',on:{click:()=>location.reload()}},'Retry startup'));}
  }
})();

window.addEventListener('load', () => setTimeout(() => { const sp = document.getElementById('splash'); if (sp) { sp.classList.add('out'); setTimeout(() => sp.remove(), 700); } }, 900));

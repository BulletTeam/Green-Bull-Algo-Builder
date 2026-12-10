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
(async function init() {
  buildShell(); perfMark('shell');
  try {
    META = await homeRequest('/api/meta',undefined,20000); perfMark('meta');
    const i = META.info; setBase(i.base || 5);
    setHeader(i);
    let saved = null; try { saved = JSON.parse(localStorage.getItem('ab_S2')); } catch (e) {}
    S = fixSettings(saved || META.defaults);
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

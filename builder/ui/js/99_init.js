(async function init() {
  buildShell();
  try {
    META = await homeRequest('/api/meta',undefined,20000);
    const i = META.info; setBase(i.base || 5);
    setHeader(i);
    let saved = null; try { saved = JSON.parse(localStorage.getItem('ab_S2')); } catch (e) {}
    S = fixSettings(saved || META.defaults);
    if (S.general.tf % (i.base || 5)) S.general.tf = i.base || 5;
    showTab((location.hash || '').slice(1) || 'home');
    loadProf(); loadTicker(); pollBell();
    setInterval(()=>{if(!document.hidden)loadTicker();},30000);
    setInterval(()=>{if(!document.hidden)pollBell();},60000);
  } catch (e) {
    $('#dinfo').replaceChildren(h('span',{class:'pl'},'Startup error: '+e.message));
    const root=$('#t-home'); if(root){root.hidden=false;root.replaceChildren(h('div',{class:'note'},'Startup failed: '+e.message),h('button',{class:'btn',on:{click:()=>location.reload()}},'Retry startup'));}
  }
})();

window.addEventListener('load', () => setTimeout(() => { const sp = document.getElementById('splash'); if (sp) { sp.classList.add('out'); setTimeout(() => sp.remove(), 700); } }, 900));

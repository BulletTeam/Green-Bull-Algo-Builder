/* ---------- পেজ রেজিস্ট্রি + ট্যাব বদল ---------- */
const PAGES = [
  // id, নাম, গ্রুপ, আইকন, রেন্ডার-ফাংশন, Run-বার লুকাবে?
  ['home', 'Dashboard', 'Market', 'home', 'renderHome', 1],
  ['scan', 'Market Scanner', 'Market', 'scan', 'renderScanner', 1],
  ['stock', 'Stock Analysis', 'Market', 'stock', 'renderStock', 1],
  ['mchart', 'Advanced Charts', 'Market', 'chart', 'renderMChart', 1],
  ['intel', 'Market Intelligence', 'Market', 'globe', 'renderIntel', 1],
  ['sai', 'Screen AI', 'Market', 'ai', 'renderScreenAI', 1],
  ['fund', 'Fundamental Research', 'Market', 'fund', 'renderFund', 1],
  ['pf', 'Portfolio', 'Portfolio', 'wallet', 'renderPortAna', 1],
  ['pfa', 'Portfolio Analytics', 'Portfolio', 'analytics', 'renderPortfolioAnalytics', 1],
  ['build', 'Algo Builder', 'Strategy', 'build', null, 0],
  ['res', 'Backtest Results', 'Strategy', 'flask', null, 0],
  ['tune', 'Strategy Optimizer', 'Strategy', 'tune', null, 0],
  ['ai', 'AI Advisor', 'Strategy', 'bulb', 'renderAI', 1],
  ['paper', 'Paper Trading', 'Strategy', 'paper', 'renderPaperPage', 1],
  ['pre', 'Strategy Library', 'Strategy', 'library', null, 1],
  ['data', 'Data Manager', 'System', 'data', 'renderData', 1],
  ['alerts', 'Alerts Center', 'System', 'bell', 'renderAlerts', 1],
  ['profile', 'Profile', 'System', 'user', 'renderProfilePage', 1],
  ['settings', 'Settings', 'System', 'gear', 'renderSettings', 1],
];
let CUR_TAB = 'home';
// Contextual shortcuts: navigation only, never Run, order, or state mutation.
const QUICK_TABS = Object.freeze({
  home:['scan','mchart','stock','pf','build'],
  scan:['stock','mchart','fund','build','alerts'],
  stock:['mchart','fund','scan','pf','sai'],
  mchart:['stock','scan','intel','build','sai'],
  intel:['scan','mchart','stock','fund','sai'],
  sai:['stock','mchart','fund','scan','ai'],
  fund:['stock','mchart','pf','scan','sai'],
  pf:['pfa','stock','mchart','alerts','scan'],
  pfa:['pf','stock','fund','mchart','sai'],
  build:['res','pre','mchart','paper','scan'],
  res:['build','pre','mchart','paper','data'],
  tune:['build','res','pre','mchart'],
  ai:['build','res','pre','scan','mchart'],
  paper:['build','res','pre','mchart','alerts'],
  pre:['build','res','paper','mchart','scan'],
  data:['scan','build','res','mchart','settings'],
  alerts:['scan','mchart','paper','pf','settings'],
  profile:['settings','pf','alerts','data'],
  settings:['profile','data','alerts','home']
});
function renderQuickTabs(t){
  const nav=document.getElementById('gbQuickTabs');
  if(!nav)return;
  const pg=PAGES.find(p=>p[0]===t);
  document.getElementById('gbQuickContext').textContent=pg?pg[1]:'Quick navigation';
  nav.replaceChildren();
  for(const id of QUICK_TABS[t]||[]){
    const target=PAGES.find(p=>p[0]===id);
    if(!target||!document.getElementById('t-'+id))continue;
    const b=document.createElement('button');b.type='button';
    b.dataset.quickTab=id;b.textContent=target[1];b.title='Open '+target[1];
    b.addEventListener('click',()=>showTab(id));nav.append(b);
  }
  nav.scrollLeft=0;
  const bar=document.getElementById('gbQuickBar'),head=document.querySelector('header.top');
  if(bar&&head&&!bar.dataset.measured){
    const measure=()=>bar.style.top=Math.ceil(head.getBoundingClientRect().height)+'px';
    bar.dataset.measured='1';measure();
    if(typeof ResizeObserver==='function')new ResizeObserver(measure).observe(head);
    window.addEventListener('resize',measure);
  }
}

const PGHEAD = {
  build: ['Algo Builder', 'স্ট্র্যাটেজির লজিক, এন্ট্রি/এক্সিট শর্ত, অপশন লেগ ও রিস্ক নিয়ম এক জায়গায় সাজান', 'build'],
  res: ['Backtest Results', 'ইকুইটি কার্ভ, ড্রডাউন, ট্রেড-বিশ্লেষণ ও স্ট্র্যাটেজি স্বাস্থ্য-পরীক্ষা', 'flask'],
  tune: ['Strategy Optimizer', 'প্যারামিটার সুইপ, স্ক্যাটার ও Walk-Forward — সেরা প্রোফাইল খুঁজুন', 'tune'],
  ai: ['AI Advisor', 'ট্রেন-ডেটায় নির্বাচন, টেস্ট-ডেটায় যাচাই — লিকেজ ছাড়া', 'bulb'],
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
  const pg = PAGES.find(p => p[0] === t) || PAGES[0]; t = pg[0]; CUR_TAB = t;
  document.querySelectorAll('[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  PAGES.forEach(p => { const el = $('#t-' + p[0]); if (el) el.hidden = p[0] !== t; });
  { const bar = document.querySelector('.bar'); if (bar) bar.style.display = pg[5] ? 'none' : ''; }
  // চার্ট-স্ট্রিম/টাইমার থাকা পেজ ছাড়ার সময় খালি করা হয় (স্ট্রিম বন্ধ হয়)
  ['home', 'mchart', 'stock'].forEach(k => { if (k !== t) { const e = $('#t-' + k); if (e){e.querySelectorAll('.lcard').forEach(c=>{if(c.stop)c.stop();});e.innerHTML='';} } });
  const fail=e=>{if(CUR_TAB!==t)return;const root=$('#t-'+t);if(root)root.replaceChildren(h('div',{class:'note'},'Page failed: '+e.message),h('button',{class:'btn',on:{click:()=>showTab(t)}},'Retry'));};
  try {
    if(!META && !['profile','settings'].includes(t))throw new Error('Startup metadata unavailable — reload');
    let task;
    if(t==='build'||t==='tune')renderBuild();
    else if(t==='pre')renderPresets();
    else if(t==='res'){drawEq();setTimeout(()=>(SCAT_REDRAW||(()=>0))(),0);}
    else if(pg[4] && typeof window[pg[4]]==='function')task=window[pg[4]]();
    else throw new Error('Page renderer not available');
    Promise.resolve(task).catch(fail);
  } catch(e){fail(e);}
  pgHead(t);
  renderQuickTabs(t);
  shellClose();
  window.scrollTo(0, 0);
  try { location.hash = t; } catch (e) {}
}
window.addEventListener('hashchange',()=>{const t=location.hash.slice(1)||'home';if(META&&CUR_TAB!==t)showTab(t);});
$('#run').addEventListener('click', async () => {
  const res = await runJob({kind: 'run', settings: S}, 'ব্যাকটেস্ট');
  if (res) { LASTRUN = JSON.stringify(S); renderResults(res); showTab('res'); }
});
window.addEventListener('resize', () => { if (!$('#t-res').hidden) { drawEq(); if (SCAT_REDRAW) SCAT_REDRAW(); } });

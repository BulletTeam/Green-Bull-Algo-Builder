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
function showTab(t) {
  const pg = PAGES.find(p => p[0] === t) || PAGES[0]; t = pg[0]; CUR_TAB = t;
  document.querySelectorAll('[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  PAGES.forEach(p => { const el = $('#t-' + p[0]); if (el) el.hidden = p[0] !== t; });
  { const bar = document.querySelector('.bar'); if (bar) bar.style.display = pg[5] ? 'none' : ''; }
  // চার্ট-স্ট্রিম/টাইমার থাকা পেজ ছাড়ার সময় খালি করা হয় (স্ট্রিম বন্ধ হয়)
  ['home', 'mchart', 'stock'].forEach(k => { if (k !== t) { const e = $('#t-' + k); if (e) e.innerHTML = ''; } });
  if (t === 'res') { drawEq(); setTimeout(() => (SCAT_REDRAW || (() => 0))(), 0); }
  if (t === 'paper') { renderPaper(); paperPoll(); }
  else if (pg[4] && typeof window[pg[4]] === 'function') window[pg[4]]();
  shellClose();
  window.scrollTo(0, 0);
  try { location.hash = t; } catch (e) {}
}
$('#run').addEventListener('click', async () => {
  const res = await runJob({kind: 'run', settings: S}, 'ব্যাকটেস্ট');
  if (res) { LASTRUN = JSON.stringify(S); renderResults(res); showTab('res'); }
});
window.addEventListener('resize', () => { if (!$('#t-res').hidden) { drawEq(); if (SCAT_REDRAW) SCAT_REDRAW(); } });

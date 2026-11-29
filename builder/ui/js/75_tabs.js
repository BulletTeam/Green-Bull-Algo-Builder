/* ---------- ট্যাব ---------- */
function showTab(t) {
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  for (const k of ['home', 'build', 'res', 'tune', 'ai', 'paper', 'pre', 'data', 'scan', 'mchart', 'intel', 'fund', 'pf', 'sai']) $('#t-' + k).hidden = k !== t;
  { const bar = document.querySelector('.bar'); if (bar) bar.style.display = (['home', 'ai', 'pre', 'data', 'paper', 'scan', 'mchart', 'intel', 'fund', 'pf', 'sai'].includes(t)) ? 'none' : ''; }
  if (t === 'res') drawEq();
  if (t === 'res') setTimeout(() => (SCAT_REDRAW || (() => 0))(), 0);
  if (t !== 'home') { const hm_ = $('#t-home'); if (hm_) hm_.innerHTML = ''; }   // চার্ট-স্ট্রিম বন্ধ হয়
  if (t === 'home') renderHome();
  if (t === 'data') renderData();
  if (t === 'scan') renderScanner();
  if (t === 'mchart') renderMChart();
  if (t === 'intel') renderIntel();
  if (t === 'fund') renderFund();
  if (t === 'pf') renderPortAna();
  if (t === 'sai') renderScreenAI();
  { const mb = $('#morebtn'); if (mb) mb.classList.toggle('on', document.querySelector('nav button.x.on') != null); const mo = $('#more'); if (mo) mo.hidden = true; }
  if (t === 'ai') renderAI();
  if (t === 'paper') { renderPaper(); paperPoll(); }
  window.scrollTo(0, 0);
}
document.querySelectorAll('nav button[data-tab]').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));
$('#morebtn').addEventListener('click', () => { const mo = $('#more'), bx = mo.querySelector('.mbox'); bx.innerHTML = '';
  document.querySelectorAll('nav button.x').forEach(b => { const c = b.cloneNode(true); c.classList.remove('x', 'on'); c.addEventListener('click', () => showTab(b.dataset.tab)); bx.append(c); });
  mo.hidden = !mo.hidden; });
$('#more').addEventListener('click', e => { if (e.target.id === 'more') e.target.hidden = true; });
$('#run').addEventListener('click', async () => {
  const res = await runJob({kind: 'run', settings: S}, 'ব্যাকটেস্ট');
  if (res) { LASTRUN = JSON.stringify(S); renderResults(res); showTab('res'); }
});
window.addEventListener('resize', () => { if (!$('#t-res').hidden) { drawEq(); if (SCAT_REDRAW) SCAT_REDRAW(); } });




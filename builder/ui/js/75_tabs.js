/* ---------- ট্যাব ---------- */
function showTab(t) {
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  for (const k of ['home', 'build', 'res', 'tune', 'ai', 'paper', 'pre', 'data']) $('#t-' + k).hidden = k !== t;
  { const bar = document.querySelector('.bar'); if (bar) bar.style.display = (t === 'home' || t === 'ai' || t === 'pre' || t === 'data' || t === 'paper') ? 'none' : ''; }
  if (t === 'res') drawEq();
  if (t === 'res') setTimeout(() => (SCAT_REDRAW || (() => 0))(), 0);
  if (t !== 'home') { const hm_ = $('#t-home'); if (hm_) hm_.innerHTML = ''; }   // চার্ট-স্ট্রিম বন্ধ হয়
  if (t === 'home') renderHome();
  if (t === 'data') renderData();
  if (t === 'ai') renderAI();
  if (t === 'paper') { renderPaper(); paperPoll(); }
  window.scrollTo(0, 0);
}
document.querySelectorAll('nav button').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));
$('#run').addEventListener('click', async () => {
  const res = await runJob({kind: 'run', settings: S}, 'ব্যাকটেস্ট');
  if (res) { LASTRUN = JSON.stringify(S); renderResults(res); showTab('res'); }
});
window.addEventListener('resize', () => { if (!$('#t-res').hidden) { drawEq(); if (SCAT_REDRAW) SCAT_REDRAW(); } });




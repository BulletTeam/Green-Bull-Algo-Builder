(async function init() {
  buildShell(); pollBell(); setInterval(pollBell, 30000);
  try {
    META = await api('/api/meta');
    const i = META.info; setBase(i.base || 5);
    setHeader(i);
    let saved = null; try { saved = JSON.parse(localStorage.getItem('ab_S2')); } catch (e) {}
    S = fixSettings(saved || META.defaults);
    if (S.general.tf % (i.base || 5)) S.general.tf = i.base || 5;
    renderBuild(); renderPresets(); loadProf(); loadTicker(); setInterval(loadTicker, 20000); showTab((location.hash || '').slice(1) || 'home');
  } catch (e) {
    $('#dinfo').innerHTML = '<span class="pl" style="color:#ff8a8a">ত্রুটি: ' + e.message + '</span>';
  }
})();

window.addEventListener('load', () => setTimeout(() => { const sp = document.getElementById('splash'); if (sp) { sp.classList.add('out'); setTimeout(() => sp.remove(), 700); } }, 900));

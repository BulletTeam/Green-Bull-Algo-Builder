/* ---------- জব রানার ---------- */
async function api(path, body) {
  const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : undefined);
  return r.json();
}
function INAME() { return (META && META.info && META.info.name) || 'BankNifty'; }
function setHeader(i) {
  $('#dinfo').innerHTML = [(i.name || 'BankNifty'), i.spot_from + ' → ' + i.spot_to, i.spot_days + ' দিন', i.expiries.length + ' এক্সপায়ারি', i.contracts + ' কন্ট্র্যাক্ট', (i.base || 5) + ' মিনিট'].concat(i.vol_days == null ? [] : [i.vol_days > 0 ? 'ভলিউম ✓ ' + i.vol_days + ' দিন' : 'ভলিউম ✗']).map(x => '<span class="pl">' + x + '</span>').join('');
}
async function loadDS(inst, from, to, status, workspace) {
  const say = t => { if (status) status.textContent = t; };
  say('লোড হচ্ছে… (১-২ মিনিট লাগতে পারে, অপেক্ষা করুন)');
  try {
    const r = await api('/api/load', {inst, from: from || '', to: to || '', workspace});
    if (r.error) throw new Error(r.error);
    META = await api('/api/meta');
    const ni = META.info; setBase(ni.base || 5); setHeader(ni);
    if (S.general.tf % (ni.base || 5)) S.general.tf = (5 % (ni.base || 5) === 0) ? 5 : (ni.base || 5);
    S.general.from = ''; S.general.to = '';
    LAST=null; LASTRUN=null; LASTCOPYORIGIN=null;
    $('#t-res').replaceChildren(h('div',{class:'note'},'Dataset changed · Run a new backtest'));
    persist(); if(CUR_TAB==='build')renderBuild(); if (!$('#t-data').hidden) renderData();
    if (r.info && r.info.warn) alert(r.info.warn);
    return true;
  } catch (e) { say('ত্রুটি: ' + e.message); alert('ডেটা লোড হয়নি: ' + e.message); return false; }
}
const BACKTEST_JOB_IDS=new WeakMap();
let BUSY = false;
let LASTRUN = null, LASTCOPYORIGIN = null;
let VLT = {folder: 'all', q: '', sort: 'upd', active: null, trash: false, trashItems: []};
try { VLT.active = localStorage.getItem('gb_active_id') || null; } catch (e) {}
function setActive(id) { VLT.copyOrigin=null; VLT.copyDraft=null; VLT.active = id; try { if (id) localStorage.setItem('gb_active_id', id); else localStorage.removeItem('gb_active_id'); } catch (e) {} }
function vsummary() {
  if (LAST && LASTRUN === JSON.stringify(S)) { const a = LAST.stats.all; return {n: a.n, net: Math.round(a.net), pf: +a.pf.toFixed(2), win: +a.win.toFixed(1), dd: Math.round(a.dd), from: LAST.meta.from, to: LAST.meta.to}; }
  return null;
}
async function saveStrategy(name, note, folder) {
  name = (name || '').trim();
  if (!name) { alert('স্ট্র্যাটেজির নাম দিন'); return false; }
  const r = await api('/api/vault/save', {name, note: (note || '').trim(), settings: JSON.parse(JSON.stringify(S)), summary: vsummary(), folder: folder || (VLT.folder !== 'all' && VLT.folder !== '__trash' ? VLT.folder : null)});
  if (r.error) { alert(r.error); return false; }
  META.vault = r; setActive(r.id); renderPresets();
  $('#status').textContent = '✓ ভল্টে সেভ হয়েছে: ' + name;
  return true;
}
async function updateActive() {
  if (!VLT.active) return false;
  const r = await api('/api/vault/update', {id: VLT.active, settings: JSON.parse(JSON.stringify(S)), summary: vsummary()});
  if (r.error) { alert(r.error); return false; }
  META.vault = r; renderPresets(); $('#status').textContent = '✓ আপডেট হয়েছে (একই স্ট্র্যাটেজি)'; return true;
}
async function runJob(payload, label) {
  if (BUSY) return null;
  if(META?.info?.market_only){alert('Data Manager → Datasets: choose Backtest workspace and a date range'); DMS.tab='ds';showTab('data');return null;}
  BUSY = true; $('#run').disabled = true;
  const st = $('#status'), pg = $('#prog');
  st.textContent = label + ' চলছে…'; pg.style.width = '2%';
  try {
    const s = await api('/api/start', payload);
    if (s.error) throw new Error(s.error);
    for (;;) {
      await new Promise(r => setTimeout(r, 500));
      const j = await api('/api/job?id=' + s.id);
      pg.style.width = Math.max(2, (j.progress || 0) * 100) + '%';
      st.textContent = label + ' ' + Math.round((j.progress || 0) * 100) + '%';
      if (j.status === 'done') { st.textContent = 'শেষ (' + (j.secs || 0).toFixed(1) + ' সেকেন্ড)'; if(payload.kind==='run'&&j.result?.report)BACKTEST_JOB_IDS.set(j.result,s.id);return j.result; }
      if (j.status === 'error') throw new Error(j.error);
    }
  } catch (e) {
    st.textContent = 'ত্রুটি: ' + e.message;
    alert('ত্রুটি: ' + e.message);
    return null;
  } finally {
    BUSY = false; $('#run').disabled = false;
    setTimeout(() => { pg.style.width = '0'; }, 600);
  }
}


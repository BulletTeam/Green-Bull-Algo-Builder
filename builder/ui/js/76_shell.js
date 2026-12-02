/* ---------- গ্লোবাল শেল: সাইডবার, ড্রয়ার, নিচের নেভ, সার্চ, বেল, ফুলস্ক্রিন ---------- */
const BNAV = ['home', 'scan', 'sai', 'pf'];            // নিচের নেভ (মাঝে বুল = Screen AI); বাকিটা "Menu" ড্রয়ারে
function navBtn(p, cls) { const b = h('button', {'data-tab': p[0], class: cls || '', on: {click: () => showTab(p[0])}}); b.innerHTML = ic(p[3]) + '<span>' + p[1] + '</span>'; return b; }
function buildShell() {
  const side = $('#side'), dr = $('#drawer .dpn'); side.innerHTML = ''; dr.innerHTML = '';
  const groups = [...new Set(PAGES.map(p => p[2]))];
  const fill = box => groups.forEach(g => { box.append(h('div', {class: 'ngrp'}, g)); PAGES.filter(p => p[2] === g).forEach(p => box.append(navBtn(p, 'ni'))); });
  fill(side);
  side.append(h('div', {class: 'pro'}, h('b', {html: ic('shield') + ' Local Workspace'}), h('span', {}, 'সব ফিচার চালু · ডেটা আপনার ডিভাইসে'), h('button', {class: 'btn p', on: {click: () => showTab('profile')}}, 'Profile খুলুন')));
  dr.append(h('div', {class: 'dhead'}, h('b', {}, 'Green Bull'), h('button', {class: 'ibtn', id: 'dclose', html: ic('close')})));
  fill(dr);
  dr.append(h('button',{class:'ni',on:{click:()=>{shellClose();openAppPanel();}}},'Install app / Live status'));
  side.append(h('button',{class:'ni',on:{click:openAppPanel}},'Install app / Live status'));
  const bn = $('#bnav'); bn.innerHTML = '';
  const mk_ = id => navBtn(PAGES.find(p => p[0] === id));
  bn.append(mk_('home'), mk_('scan'));
  const bull = h('button', {'data-tab': 'sai', class: 'bull', 'aria-label': 'Omni-AI', on: {click: () => openOmniAI()}}); bull.innerHTML = '<svg viewBox="0 0 64 64"><use href="#bull"/></svg>'; bn.append(bull);
  bn.append(mk_('pf'));
  const mb = h('button', {class: 'menu', on: {click: shellOpen}}); mb.innerHTML = ic('menu') + '<span>Menu</span>'; bn.append(mb);
  $('#menubtn').innerHTML = ic('menu'); $('#bellbtn').insertAdjacentHTML('afterbegin', ic('bell')); $('#fsbtn').innerHTML = ic('expand'); $('.gsi').innerHTML = ic('search');
  $('#menubtn').onclick = shellOpen; $('#drawer .dbg').onclick = shellClose; const dc = $('#dclose'); if (dc) dc.onclick = shellClose;
  $('#fsbtn').onclick = () => { try { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); } catch (e) {} };
  $('#bellbtn').onclick = toggleBell;
  document.addEventListener('keydown', e => { if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '')) { e.preventDefault(); $('#gs').focus(); } if (e.key === 'Escape') { shellClose(); closeOmniAI(); $('#gsr').hidden = true; } });
  initSearch(); mountOmniAI();
}
function shellOpen() { $('#drawer').hidden = false; }
function shellClose() { const d = $('#drawer'); if (d) d.hidden = true; const b = $('#bellpn'); if (b) b.hidden = true; }
/* সার্চ: পেজের নাম + ইউনিভার্সের স্টক */
function initSearch() {
  const gs = $('#gs'), box = $('#gsr');
  gs.addEventListener('input', async () => {
    const q = gs.value.trim().toLowerCase(); box.innerHTML = ''; if (!q) { box.hidden = true; return; }
    if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
    const pg = PAGES.filter(p => p[1].toLowerCase().includes(q)).slice(0, 4), st = (UNI_CACHE || []).filter(s => s.toLowerCase().includes(q)).slice(0, 6);
    pg.forEach(p => box.append(h('button', {on: {click: () => { showTab(p[0]); gs.value = ''; box.hidden = true; }}}, h('span', {html: ic(p[3])}), p[1], h('small', {}, 'পেজ'))));
    st.forEach(s => box.append(h('button', {on: {click: () => { openMChart(s); gs.value = ''; box.hidden = true; }}}, h('span', {html: ic('stock')}), s, h('small', {}, 'স্টক · চার্ট'))));
    if (!pg.length && !st.length) box.append(h('div', {class: 'note', style: 'padding:8px 12px'}, 'কিছু মেলেনি'));
    box.hidden = false;
  });
  document.addEventListener('click', e => { if (!e.target.closest('.gsearch')) box.hidden = true; if (!e.target.closest('#bellpn') && !e.target.closest('#bellbtn')) $('#bellpn').hidden = true; });
}
/* বেল: অ্যালার্ট ইভেন্ট (ব্যাকএন্ডে /api/alerts/events) */
async function pollBell() {
  try { const r = await api('/api/alerts/events?limit=8'); const c = $('#bellc'); if (!c) return; c.hidden = !r.unread; c.textContent = r.unread > 9 ? '9+' : r.unread; window.BELL = r.items || []; } catch (e) {}
}
function toggleBell() {
  const pn = $('#bellpn'); if (!pn.hidden) { pn.hidden = true; return; } pn.innerHTML = ''; pn.append(h('div', {class: 'bph'}, h('b', {}, 'নোটিফিকেশন'), h('button', {class: 'lnk', on: {click: () => showTab('alerts')}}, 'সব দেখুন →')));
  (window.BELL || []).forEach(e => pn.append(h('div', {class: 'bpi ' + (e.severity || 'info')}, h('i', {class: 'sdot ' + ({critical: 'r', warning: 'y'}[e.severity] || 'g')}), h('div', {}, h('b', {}, e.title), h('small', {}, e.body || ''), h('small', {}, (e.ts || '').replace('T', ' ').slice(0, 16))))));
  if (!(window.BELL || []).length) pn.append(h('div', {class: 'note', style: 'padding:12px'}, 'কোনো নোটিফিকেশন নেই।'));
  pn.hidden = false; api('/api/alerts/ack', {all: true}).then(pollBell);
}

/* ---------- প্রিসেট ---------- */

// Explicit one-way transfer. No Desk cookies, credentials or private data ever
// cross back to this unauthenticated local Builder origin.
function builderLibraryDraft(name=''){
  if(S?.general?.mapped_series) throw Error('Save this instrument-bound strategy in the private Builder Vault.');
  if(!S||!META?.info||!['N50','BN','SEN','FIN'].includes(META.info.inst))
    throw Error('Select an instrument and load the Builder first.');
  const active=(META.vault?.items||[]).find(x=>x.id===VLT.active);
  const draft={name:(String(name||active?.name||'Builder strategy').trim()).slice(0,100),
    instrument:META.info.inst,settings:{general:S.general,ind:S.ind,cases:S.cases}};
  const raw=JSON.stringify(draft);
  if(new TextEncoder().encode(raw).length>132000)throw Error('Strategy exceeds the secure import size limit.');
  return raw;
}
let secureLibraryTransfer=null;
function sendToSecureLibrary(name=''){
  let raw;
  try{raw=builderLibraryDraft(name);}catch(e){alert(e.message);return;}
  if(location.origin!=='http://127.0.0.1:8001'){
    alert('Open the local Builder at http://127.0.0.1:8001 for secure Library transfer.');return;
  }
  if(!confirm('Send this configuration to the HTTPS Desk for review? It will not start a run or save automatically.'))return;
  const origin='https://127.0.0.1:8443';
  const target=window.open(origin+'/','_blank');
  if(!target){alert('Open Secure Private Desk in the app, or allow the browser popup.');return;}
  if(secureLibraryTransfer)secureLibraryTransfer();
  const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
  const until=Date.now()+120000;
  let timer=null;
  const stop=()=>{clearInterval(timer);window.removeEventListener('message',reply);if(secureLibraryTransfer===stop)secureLibraryTransfer=null;raw='';};
  const reply=e=>{
    if(e.origin!==origin||e.source!==target||e.data?.type!=='gb-library-draft-result'||e.data.nonce!==nonce)return;
    if(e.data.status==='authentication_required')return;
    const status=e.data.status;stop();
    $('#status').textContent=status==='staged'?'Review and save the strategy in Secure Private Desk.':'Secure Desk did not accept the draft; review any existing draft and retry.';
  };
  const send=()=>{
    if(target.closed||Date.now()>=until){stop();return;}
    target.postMessage({type:'gb-library-draft',nonce,raw},origin);
  };
  secureLibraryTransfer=stop;
  window.addEventListener('message',reply);
  timer=setInterval(send,1000);send();
  $('#status').textContent='Secure Desk opened. Sign in there, review the strategy, then Save private strategy.';
}

/* ---------- 📊 পোর্টফোলিও: একাধিক স্ট্র্যাটেজি একসাথে + কোরিলেশন ---------- */
let PORT = {sel: {}, w: {}, res: null, sellOn: false};
function renderPortfolio(root) {
  const vitems = ((META.vault || {}).items || []);
  const box = h('details', {class: 'card'}), b = h('div', {class: 'body'});
  box.append(h('summary', {style: 'padding:11px 12px;font-weight:600;display:block'}, '📊 পোর্টফোলিও ব্যাকটেস্ট (একাধিক স্ট্র্যাটেজি একসাথে)'));
  if (vitems.length < 1) b.append(h('div', {class: 'note'}, 'আগে কমপক্ষে ২টি স্ট্র্যাটেজি ভল্টে সেভ করুন।'));
  vitems.forEach(it => {
    const n = it.id;
    const cb = h('input', {type: 'checkbox'}); cb.checked = !!PORT.sel[n]; cb.addEventListener('change', () => PORT.sel[n] = cb.checked);
    const w = h('input', {type: 'number', value: PORT.w[n] || 1, min: 0.1, step: 0.5, style: 'width:62px'}); w.addEventListener('change', () => PORT.w[n] = parseFloat(w.value) || 1);
    b.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px;align-items:center'}, cb, h('span', {style: 'flex:1'}, it.name), h('span', {class: 'note', style: 'margin:0'}, 'ওজন ×'), w));
  });
  const fa = h('input', {type: 'date'}), fb = h('input', {type: 'date'});
  b.append(F('শুরু (ঐচ্ছিক)', fa), F('শেষ (ঐচ্ছিক)', fb), h('button', {class: 'btn p', on: {click: async () => {
    const items = vitems.filter(it => PORT.sel[it.id]).map(it => ({id: it.id, name: it.name, type: 'buy', weight: PORT.w[it.id] || 1}));
    if (items.length < 2) { alert('কমপক্ষে ২টি বাছুন'); return; }
    const r = await runJob({kind: 'portfolio', settings: {items, from: fa.value, to: fb.value}}, 'পোর্টফোলিও'); if (r) { PORT.res = r; renderPresets(); }
  }}}, '▶ পোর্টফোলিও চালান'));
  box.append(b); root.append(box);
  const R = PORT.res; if (!R) return;
  const C = R.combined;
  root.append(h('h3', {}, 'যৌথ ফল'));
  root.append(h('div', {class: 'kpis'}, kpiBox('যৌথ নেট', inr(C.net), cls(C.net)), kpiBox('যৌথ Max DD', inr(C.dd), 'neg'), kpiBox('Sharpe', f2(C.sharpe)), kpiBox('Calmar', f2(C.calmar)),
    kpiBox('DD সাশ্রয় (একা-একা যোগফলের তুলনায়)', C.dd_benefit_pct.toFixed(0) + '%'), kpiBox('ট্রেড / PF', C.n + ' / ' + f2(C.pf))));
  root.append(tbl(['স্ট্র্যাটেজি', 'ওজন', 'ট্রেড', 'নেট ₹', 'Max DD', 'Sharpe', 'Calmar'], R.rows.map(x => [x.name, x.w, x.n, pn(x.net), inr(x.dd), f2(x.sharpe), f2(x.calmar)])));
  root.append(h('h3', {}, 'যৌথ ইকুইটি বনাম প্রতিটি স্ট্র্যাটেজি'));
  const cv = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); root.append(cv);
  setTimeout(() => {
    const W = cv.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    const all = [R.equity].concat(R.series), mn = Math.min(0, ...all.map(a => Math.min(...a))), mx = Math.max(0, ...all.map(a => Math.max(...a))), n = R.equity.length, Lm = 6, Rm = 50, Tm = 8, Bm = 14;
    const X = i => Lm + (W - Lm - Rm) * i / Math.max(n - 1, 1), Y = v => Tm + (H - Tm - Bm) * (1 - (v - mn) / Math.max(mx - mn, 1));
    g.strokeStyle = '#1c2431'; g.fillStyle = '#7d889b'; g.font = '10px sans-serif';
    for (let k = 0; k <= 3; k++) { const v = mn + (mx - mn) * k / 3; g.beginPath(); g.moveTo(Lm, Y(v)); g.lineTo(W - Rm, Y(v)); g.stroke(); g.fillText(Math.round(v / 1000) + 'k', W - Rm + 4, Y(v) + 3); }
    const cols = ['#f1c40f', '#c678dd', '#56b6c2', '#e5894f', '#98c379', '#e06c9f'];
    R.series.forEach((a, k) => { g.strokeStyle = cols[k % 6]; g.globalAlpha = .75; g.lineWidth = 1.2; g.beginPath(); a.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); });
    g.globalAlpha = 1; g.strokeStyle = '#26c281'; g.lineWidth = 2.4; g.beginPath(); R.equity.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
  }, 0);
  root.append(h('div', {class: 'note', html: 'মোটা সবুজ = যৌথ; বাকিগুলো একেকটি স্ট্র্যাটেজি। ' + R.names.map((nm, k) => '<span style="color:' + ['#f1c40f', '#c678dd', '#56b6c2', '#e5894f', '#98c379', '#e06c9f'][k % 6] + '">■</span> ' + nm.replace(/</g, '&lt;')).join('  ')}));
  root.append(h('h3', {}, '🔗 কোরিলেশন ম্যাট্রিক্স (দৈনিক P&L)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + R.names.map((_, i) => '<th>S' + (i + 1) + '</th>').join('') + '</tr>' + R.corr.map((row, i) => '<tr><th style="text-align:left">S' + (i + 1) + ' ' + R.names[i].slice(0, 16).replace(/</g, '&lt;') + '</th>' + row.map((v, j) => '<td style="text-align:center;background:' + (i === j ? 'rgba(125,136,155,.25)' : v >= 0 ? 'rgba(255,93,93,' + (Math.abs(v) * .7).toFixed(2) + ')' : 'rgba(38,194,129,' + (Math.abs(v) * .7).toFixed(2) + ')') + '">' + v.toFixed(2) + '</td>').join('') + '</tr>').join('') + '</table>'}));
  root.append(h('div', {class: 'note'}, 'সবুজ/শূন্যের কাছাকাছি = কম কোরিলেশন (ভালো, একে অপরের ড্রডাউন ঢাকে); লাল = একসাথে হারে। ' + R.note));
}
function kpiBox(l, v, c) { return h('div', {class: 'kpi ' + (c === 'neg' ? 'bad' : c === 'pos' ? 'good' : '')}, h('small', {}, l), h('b', {class: c || ''}, v)); }
function renderPresets() {
  const root = $('#t-pre'); root.innerHTML = '';
  const V = META.vault || {folders: [], items: [], trash: 0, dir: ''};
  const act = V.items.find(x => x.id === VLT.active);
  if (VLT.active && !act) setActive(null);
  /* --- Smart Save --- */
  const nm = h('input', {type: 'text', placeholder: 'স্ট্র্যাটেজির নাম'}), nt = h('input', {type: 'text', placeholder: 'নোট (ঐচ্ছিক)'});
  const fsel = h('select', {}, ...V.folders.map(f => h('option', {value: f}, f)));
  if (act) fsel.value = act.folder;
  const sb = h('div', {class: 'body', style: 'padding-top:12px'});
  if (act) sb.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, '📌 লোড করা আছে: ', h('b', {}, act.name)), h('button', {class: 'btn p', on: {click: updateActive}}, '🔄 আপডেট করুন'));
  sb.append(F(act ? 'নতুন কপি হিসেবে সেভ (নাম)' : 'বর্তমান সেটিং সেভ করুন', nm), F('নোট', nt), F('ফোল্ডার', fsel),
    h('button', {class: 'btn ' + (act ? 's' : 'p'), style: 'align-self:flex-end', on: {click: () => saveStrategy(nm.value, nt.value, fsel.value)}}, act ? '💾 নতুন কপি সেভ' : '💾 সেভ'));
  sb.append(h('button',{class:'btn g',disabled:!!S.general.mapped_series,on:{click:()=>sendToSecureLibrary(nm.value)}},'Save to Secure Library'));
  root.append(h('div', {class: 'card'}, sb));
  /* --- পোর্টফোলিও --- */
  renderPortfolio(root);
  /* --- ফোল্ডার চিপ বার --- */
  const chips = h('div', {style: 'display:flex;gap:6px;overflow-x:auto;padding:4px 2px 8px;-webkit-overflow-scrolling:touch'});
  const chip = (label, key, extra) => h('button', {class: 'btn s' + (VLT.folder === key ? ' p' : ''), style: 'white-space:nowrap;flex:0 0 auto;padding:5px 11px', on: {click: async () => { VLT.folder = key; if (key === '__trash') { const r = await api('/api/vault/trash_list', {}); VLT.trashItems = r.items || []; } renderPresets(); }}}, label);
  chips.append(chip('সব (' + V.items.length + ')', 'all'));
  V.folders.forEach(f => chips.append(chip(f + ' (' + V.items.filter(x => x.folder === f).length + ')', f)));
  chips.append(h('button', {class: 'btn s', style: 'white-space:nowrap;flex:0 0 auto;padding:5px 11px', on: {click: async () => { const n = prompt('নতুন ফোল্ডারের নাম'); if (!n) return; const r = await api('/api/vault/folder_create', {name: n}); if (r.error) { alert(r.error); return; } META.vault = r; renderPresets(); }}}, '＋ ফোল্ডার'));
  chips.append(chip('🗑 ট্র্যাশ (' + V.trash + ')', '__trash'));
  root.append(chips);
  if (VLT.folder !== 'all' && VLT.folder !== '__trash' && VLT.folder !== 'সাধারণ') {
    root.append(h('div', {style: 'display:flex;gap:6px;margin-bottom:6px'},
      h('button', {class: 'btn s', on: {click: async () => { const n = prompt('ফোল্ডারের নতুন নাম', VLT.folder); if (!n || n === VLT.folder) return; const r = await api('/api/vault/folder_rename', {old: VLT.folder, new: n}); if (r.error) { alert(r.error); return; } VLT.folder = n; META.vault = r; renderPresets(); }}}, '✎ নাম বদলান'),
      h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + VLT.folder + '" ফোল্ডার মুছবেন? ভেতরের স্ট্র্যাটেজি মুছবে না — "সাধারণ"-এ সরে যাবে।')) return; const r = await api('/api/vault/folder_delete', {name: VLT.folder}); if (r.error) { alert(r.error); return; } VLT.folder = 'all'; META.vault = r; renderPresets(); }}}, '✕ ফোল্ডার মুছুন')));
  }
  /* --- সার্চ + সর্ট --- */
  const q = h('input', {type: 'text', placeholder: '🔍 খুঁজুন…', value: VLT.q}); const so = h('select', {}, h('option', {value: 'upd'}, 'সাম্প্রতিক আপডেট'), h('option', {value: 'net'}, 'সর্বোচ্চ নেট'), h('option', {value: 'pf'}, 'সর্বোচ্চ PF')); so.value = VLT.sort;
  q.addEventListener('input', () => { VLT.q = q.value; drawList(); }); so.addEventListener('change', () => { VLT.sort = so.value; drawList(); });
  root.append(h('div', {style: 'display:flex;gap:8px;margin-bottom:8px'}, q, so));
  const box = h('div'); root.append(box);
  function drawList() {
    box.innerHTML = '';
    const trash = VLT.folder === '__trash';
    let items = trash ? VLT.trashItems : V.items.filter(x => VLT.folder === 'all' || x.folder === VLT.folder);
    const qq = VLT.q.trim().toLowerCase(); if (qq) items = items.filter(x => (x.name + ' ' + (x.note || '')).toLowerCase().includes(qq));
    const key = {upd: x => x.updated || '', net: x => (x.summary && x.summary.net) || -1e12, pf: x => (x.summary && x.summary.pf) || -1e12}[VLT.sort];
    items = items.slice().sort((a, b) => (b.pinned - a.pinned) || (key(a) < key(b) ? 1 : key(a) > key(b) ? -1 : 0));
    if (!items.length) box.append(h('div', {class: 'note'}, trash ? 'ট্র্যাশ ফাঁকা।' : 'এই ফোল্ডারে কিছু নেই।'));
    items.forEach(it => {
      const sm = it.summary;
      const card = h('div', {class: 'card', style: 'margin-bottom:8px;' + (it.id === VLT.active ? 'border-color:#26c281' : '')});
      const b = h('div', {class: 'body'});
      b.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px;align-items:center'},
        trash ? h('span', {}, '🗑') : h('button', {class: 'btn s', style: 'padding:2px 8px;color:' + (it.pinned ? '#f5c542' : '#7d889b'), on: {click: async () => { const r = await api('/api/vault/pin', {id: it.id, on: !it.pinned}); META.vault = r; renderPresets(); }}}, it.pinned ? '★' : '☆'),
        h('b', {style: 'flex:1'}, it.name), h('span', {class: 'pill'}, it.folder)));
      b.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, sm ? 'ট্রেড ' + sm.n + ' | নেট ' + inr(sm.net) + ' | PF ' + sm.pf + ' | Win ' + sm.win + '% | DD ' + inr(sm.dd) : 'ব্যাকটেস্ট সারাংশ নেই (সেভের আগে Run দিন)', it.note ? ' — ' + it.note : ''));
      const row = h('div', {style: 'flex:1 1 100%;display:flex;gap:6px;flex-wrap:wrap'});
      if (trash) {
        row.append(h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/vault/restore', {id: it.id}); META.vault = r; const t = await api('/api/vault/trash_list', {}); VLT.trashItems = t.items || []; renderPresets(); }}}, '↩ ফিরিয়ে আনুন'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + it.name + '" স্থায়ীভাবে মুছবেন? আর ফেরানো যাবে না।')) return; await api('/api/vault/purge', {id: it.id}); const r = await api('/api/vault/list', {}); META.vault = r; const t = await api('/api/vault/trash_list', {}); VLT.trashItems = t.items || []; renderPresets(); }}}, '✕ স্থায়ী মুছুন'));
      } else {
        row.append(h('button', {class: 'btn p s', on: {click: async () => { const r = await api('/api/vault/get', {id: it.id}); if (r.error) { alert(r.error); return; } S = fixSettings(r.settings); persist(); setActive(it.id); renderBuild(); showTab('build'); $('#status').textContent = '✓ লোড: ' + it.name; }}}, 'লোড'),
          h('button', {class: 'btn s', on: {click: async () => { const f = prompt('কোন ফোল্ডারে সরাবেন?\n' + V.folders.join(' | '), it.folder); if (!f || f === it.folder) return; const r = await api('/api/vault/move', {id: it.id, folder: f}); if (r.error) { alert(r.error); return; } META.vault = r; renderPresets(); }}}, '📁 সরান'),
          h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/vault/duplicate', {id: it.id}); META.vault = r; renderPresets(); }}}, '⎘ কপি'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + it.name + '" ট্র্যাশে পাঠাবেন? (পরে ফিরিয়ে আনা যাবে)')) return; const r = await api('/api/vault/delete', {id: it.id}); if (it.id === VLT.active) setActive(null); META.vault = r; renderPresets(); }}}, '🗑 মুছুন'));
      }
      b.append(row); card.append(b); box.append(card);
    });
  }
  drawList();
  root.append(h('div', {class: 'note'}, '📂 ভল্ট ফোল্ডার (ব্যাকআপ নিতে এটা কপি করুন): ', h('code', {}, V.dir || META.vault_dir || ''), ' — কোড আপডেট/git pull-এ এটা মোছে না।'));
  /* --- নমুনা টেমপ্লেট --- */
  const tb = h('div', {class: 'card'}, h('summary', {style: 'padding:11px 12px;font-weight:600;display:block'}, 'নমুনা টেমপ্লেট (শুধু উদাহরণ, নিজের মতো বদলান)')), tbd = h('div', {class: 'body'});
  Object.keys(META.presets.builtin).forEach(k => tbd.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:6px;align-items:center'}, h('span', {style: 'flex:1'}, k), h('button', {class: 'btn s', on: {click: () => { S = fixSettings(META.presets.builtin[k]); persist(); setActive(null); renderBuild(); showTab('build'); }}}, 'লোড'))));
  tb.append(tbd); root.append(tb);
  const ta = h('textarea', {rows: 6, placeholder: 'এখানে JSON পেস্ট করে Import করুন', style: 'font-family:monospace;font-size:11px'});
  root.append(h('div', {class: 'card'}, h('div', {class: 'body', style: 'padding-top:12px'}, ta,
    h('button', {class: 'btn s', on: {click: () => { ta.value = JSON.stringify(S, null, 1); }}}, 'Export (বর্তমান সেটিং)'),
    h('button', {class: 'btn s', on: {click: () => { try { S = fixSettings(JSON.parse(ta.value)); persist(); renderBuild(); showTab('build'); } catch (e) { alert('JSON ঠিক নেই: ' + e.message); } }}}, 'Import'),
    h('button', {class: 'btn d s', on: {click: () => { if (confirm('সব সেটিং ডিফল্টে ফেরাবেন?')) { S = fixSettings(META.defaults); persist(); setActive(null); renderBuild(); showTab('build'); } }}}, 'ডিফল্টে ফেরান'))));
}



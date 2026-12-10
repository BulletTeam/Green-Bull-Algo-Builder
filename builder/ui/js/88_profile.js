/* ---------- প্রোফাইল হাব ---------- */
let PROF = null, PD = null;
const BROKERS = {
  upstox: ['Upstox', [['client_id', 'Client ID'], ['api_key', 'API Key', 1], ['api_secret', 'API Secret', 1], ['access_token', 'Access Token (দৈনিক)', 1]]],
  flattrade: ['Flattrade', [['user_id', 'User ID'], ['api_key', 'API Key', 1], ['api_secret', 'API Secret', 1], ['token', 'Token', 1]]],
  kotak: ['Kotak Neo', [['consumer_key', 'Consumer Key', 1], ['mobile', 'Mobile'], ['ucc', 'UCC'], ['token', 'Token', 1]]],
  dhan: ['Dhan', [['client_id', 'Client ID'], ['access_token', 'Access Token', 1]]],
  zerodha: ['Zerodha', [['api_key', 'API Key', 1], ['api_secret', 'API Secret', 1], ['access_token', 'Access Token', 1]]],
  angel: ['Angel One', [['client_id', 'Client ID'], ['api_key', 'API Key', 1], ['totp_secret', 'TOTP Secret', 1], ['token', 'Token', 1]]]
};
async function loadProf() { try { PROF = await api('/api/profile/get'); } catch (e) { PROF = null; } renderAvatar(); return PROF; }
function statusItems() {
  const P = PROF && PROF.profile; if (!P) return [];
  const b = P.brokers.upstox || {}, a = P.alerts, l = P.llm;
  const tk = b.has_access_token ? (P.upstox_token_status === 'today' ? 'g' : 'y') : 'o';
  return [['Upstox', tk], ['Telegram', a.telegram.on && a.telegram.has_token && a.telegram.chat_id ? 'g' : 'o'],
    ['WhatsApp', a.whatsapp.on && a.whatsapp.has_apikey && a.whatsapp.phone ? 'g' : 'o'], ['AI Key', l.has_gemini_key || l.has_anthropic_key ? 'g' : 'o']];
}
function profStrip() {
  const d = h('div', {class: 'pstrip'});
  const fill = () => { d.innerHTML = ''; statusItems().forEach(([n, c]) => d.append(h('span', {class: 'it'}, h('span', {class: 'dot ' + (c === 'o' ? '' : c)}), n)));
    d.append(h('button', {class: 'btn s', on: {click: openProfile}}, '⚙ প্রোফাইল')); };
  fill(); if (!PROF) loadProf().then(fill);
  return d;
}
function renderAvatar() {
  const el = $('#avatar'); if (!el) return;
  const u = PROF && PROF.user, it = statusItems();
  el.querySelector('.av').textContent = ((u && u.name) || '?').trim().charAt(0).toUpperCase();
  el.querySelector('.nm').textContent = (u && u.name) || 'প্রোফাইল';
  el.querySelector('.dot').className = 'dot ' + (it.length ? (it[0][1] === 'g' ? 'g' : it[0][1] === 'y' ? 'y' : 'r') : '');
}
function pfield(obj, key, label, secret) {
  const inp = h('input', {type: secret ? 'password' : 'text', value: secret ? (obj['has_' + key] ? '••••' : '') : (obj[key] == null ? '' : obj[key]), autocomplete: 'off', placeholder: secret && obj['has_' + key] ? '(সেভ করা আছে — বদলাতে নতুনটা লিখুন)' : ''});
  inp.addEventListener('focus', () => { if (String(inp.value).includes('••••')) inp.select(); });
  inp.addEventListener('input', () => { obj[key] = inp.value; });
  const row = h('div', {class: 'row2'}, inp);
  if (secret) row.append(h('button', {class: 'btn s eye', type: 'button', on: {click: () => { inp.type = inp.type === 'password' ? 'text' : 'password'; }}}, '👁'));
  return F(label, row);
}
function pnum(obj, key, label) { const i = h('input', {type: 'number', step: 'any', value: obj[key]}); i.addEventListener('input', () => obj[key] = parseFloat(i.value) || 0); return F(label, i); }
function pchk(obj, key, label) { const i = h('input', {type: 'checkbox', checked: !!obj[key]}); i.addEventListener('change', () => obj[key] = i.checked); return h('label', {class: 'f', style: 'flex-direction:row;align-items:center;gap:8px'}, i, h('span', {}, label)); }
async function saveProf(quiet) {
  const P = PD.profile;
  const r = await api('/api/profile/save', {user: PD.user, prefs: P.prefs, brokers: P.brokers, alerts: P.alerts, llm: P.llm});
  if (r.error) { alert('সেভ ব্যর্থ: ' + r.error); return false; }
  PROF = r; PD = JSON.parse(JSON.stringify(r)); renderAvatar(); if (!quiet) toastMsg('✓ প্রোফাইল সেভ হয়েছে'); return true;
}
function toastMsg(t) { const d = h('div', {style: 'position:fixed;left:50%;bottom:80px;transform:translateX(-50%);background:#12301f;border:1px solid var(--ac);color:#d6f5a3;padding:8px 14px;border-radius:10px;z-index:1000;font-size:13px'}, t); document.body.append(d); setTimeout(() => d.remove(), 2200); }
async function openProfile() {
  await loadProf(); if (!PROF) { alert('প্রোফাইল ডেটা লোড হয়নি — সার্ভার চালু আছে তো?'); return; }
  PD = JSON.parse(JSON.stringify(PROF));
  let ov = $('#profOv'); if (ov) ov.remove();
  ov = h('div', {class: 'pov', id: 'profOv'}); document.body.append(ov);
  const close = () => { ov.remove(); renderAvatar(); const t = document.querySelector('nav button.on, nav button.active'); if (t) showTab(t.dataset.tab); };
  const draw = () => {
    ov.innerHTML = ''; const P = PD.profile, inn = h('div', {class: 'pin'}); ov.append(inn);
    const sw = h('select', {}); PROF.users.forEach(u => sw.append(h('option', {value: u.user_id, selected: u.user_id === PROF.active}, u.name + ' (' + u.user_id + ')')));
    sw.addEventListener('change', async () => { await api('/api/profile/switch', {user_id: sw.value}); await loadProf(); PD = JSON.parse(JSON.stringify(PROF)); draw(); });
    inn.append(h('div', {class: 'ptop'}, sw,
      h('button', {class: 'btn s', on: {click: async () => { const n = prompt('নতুন প্রোফাইলের নাম:'); if (!n) return; const r = await api('/api/profile/create', {name: n}); if (r.error) return alert(r.error); await loadProf(); PD = JSON.parse(JSON.stringify(PROF)); draw(); }}}, '＋ নতুন প্রোফাইল'),
      h('button', {class: 'btn s', on: {click: close}}, '✕')));
    const sec = (title, open, ...k) => { const d = h('details', {class: 'card', open}, h('summary', {}, title), h('div', {class: 'pb'}, ...k)); return d; };
    // ১) ইউজার ও ডিফল্ট
    inn.append(sec('👤 ইউজার ও ডিফল্ট', true, pfield(PD.user, 'name', 'নাম'), pfield(PD.user, 'phone', 'ফোন'), pfield(PD.user, 'email', 'ইমেইল'),
      pnum(P.prefs, 'default_capital', 'ডিফল্ট ক্যাপিটাল ₹'), pnum(P.prefs, 'default_lots', 'ডিফল্ট লট'), pnum(P.prefs, 'daily_kill_switch', '⛔ দৈনিক Kill-Switch লস ₹ (0 = বন্ধ)'),
      pnum(P.prefs, 'feed_fail_stop', 'ফিড টানা ব্যর্থ হলে বন্ধ (বার)'), pnum(P.prefs, 'default_brokerage', 'ডিফল্ট ব্রোকারেজ ₹/অর্ডার'), pnum(P.prefs, 'default_slip', 'ডিফল্ট স্লিপেজ (পয়েন্ট)'), pnum(P.prefs, 'default_charges_pct', 'ডিফল্ট চার্জ %')));
    // ২) ব্রোকার হাব
    const bsel = h('select', {}); const visible = ['dhan','upstox','kotak','groww']; visible.forEach(k => bsel.append(h('option', {value: k, selected: P.brokers.active === k}, BROKERS[k][0] + (k === 'upstox' ? '' : ' (শুধু সংরক্ষণ)'))));
    bsel.addEventListener('change', () => P.brokers.active = bsel.value);
    const st = {today: '🟢 আজকের টোকেন', old: '🟡 পুরনো টোকেন — আজ নতুন দিন', missing: '🔴 টোকেন নেই'}[PD.profile.upstox_token_status];
    const bo = h('div', {class: 'note', style: 'margin:0'}, '');
    const bcards = visible.map(k => { const [nm, fl] = BROKERS[k]; const b = P.brokers[k];
      if (!b) return h('div',{class:'card'},nm+' — profile unavailable');
      return h('details', {class: 'card', open: k === 'upstox'}, h('summary', {}, nm + (k === 'upstox' ? '  —  ' + st : '') + (b.updated_at ? '' : '')), h('div', {class: 'pb'}, fl.map(f => pfield(b, f[0], f[1], f[2])),
        b.updated_at ? h('div', {class: 'guide'}, 'টোকেন সর্বশেষ বদল: ' + b.updated_at.replace('T', ' ')) : null)); });
    inn.append(sec('🏦 ব্রোকার হাব', false, F('Saved data preference (not live activation)', bsel), bcards,
      h('div',{class:'card'},'Slot 5 · Reserved — unavailable'),h('div',{class:'card'},'Slot 6 · Reserved — unavailable'),
      h('button', {class: 'btn s', on: {click: async () => { if (!await saveProf(true)) return; bo.textContent = 'টেস্ট চলছে…'; try { const r = await api('/api/profile/test-broker', {inst: (META.info.inst || 'N50')}); bo.innerHTML = (r.checks || []).map(c => (c.ok ? '✅ ' : '❌ ') + c.name + ' — ' + String(c.detail).replace(/</g, '&lt;')).join('<br>'); } catch (e) { bo.textContent = String(e); } }}}, '🔌 ব্রোকার টেস্ট'), bo,
      h('div', {class: 'guide'}, 'Upstox টোকেন সেভ করলে আপনার upstox_token.txt-ও আপডেট হয়, তাই downloader.py/options.py আগের মতোই চলে।')));
    // Sharing requires server-side recipient/category authorization. Never save a local grant.
    inn.append(sec('Profile sharing', false,h('div',{class:'note',role:'status'},'Sharing unavailable in local Builder. No recipient has been granted access here. Use the authenticated desk when sharing is enabled.')));
    // ৩) অ্যালার্ট
    const A = P.alerts, ao = h('div', {class: 'note', style: 'margin:0'});
    const tst = ch => h('button', {class: 'btn s', on: {click: async () => { if (!await saveProf(true)) return; ao.textContent = 'পাঠানো হচ্ছে…'; const r = await api('/api/profile/test-alert', {channel: ch}); ao.textContent = r.msg || r.error || ''; }}}, '📨 ' + ch + ' টেস্ট');
    const EV = {entry_exit: 'এন্ট্রি / এক্সিট', partial: 'আংশিক বুকিং', kill_switch: '⛔ Kill-Switch', feed_error: '⚠️ ফিড ত্রুটি', eod_summary: '📊 দিনশেষ সারাংশ'};
    inn.append(sec('🔔 অ্যালার্ট সেন্টার', false,
      h('b', {}, 'Telegram'), pchk(A.telegram, 'on', 'চালু'), pfield(A.telegram, 'token', 'Bot Token', 1), pfield(A.telegram, 'chat_id', 'Chat ID'), tst('telegram'),
      h('div', {class: 'guide'}, '১) Telegram-এ @BotFather → /newbot → Token কপি। ২) নিজের বটকে একটা মেসেজ দিন। ৩) @userinfobot থেকে Chat ID নিন।'),
      h('b', {}, 'WhatsApp (CallMeBot)'), pchk(A.whatsapp, 'on', 'চালু'), pfield(A.whatsapp, 'phone', 'ফোন (+91…)'), pfield(A.whatsapp, 'apikey', 'CallMeBot API Key', 1), tst('whatsapp'),
      h('div', {class: 'guide'}, 'CallMeBot-এর নম্বরে WhatsApp-এ "I allow callmebot to send me messages" পাঠালে API Key উত্তরে আসে।'),
      h('b', {}, 'কোন ঘটনায় অ্যালার্ট'), Object.keys(EV).map(k => pchk(A.events, k, EV[k])), ao));
    // ৪) AI
    const L = P.llm, ps = h('select', {}); [['auto', 'Auto (Key দেখে)'], ['gemini', 'Gemini'], ['anthropic', 'Anthropic']].forEach(([v, t]) => ps.append(h('option', {value: v, selected: L.provider === v}, t)));
    ps.addEventListener('change', () => L.provider = ps.value);
    inn.append(sec('🤖 AI / LLM', false, F('প্রোভাইডার', ps), pfield(L, 'gemini_key', 'Gemini API Key (AIza…)', 1), pfield(L, 'anthropic_key', 'Anthropic API Key (sk-ant-…)', 1), pfield(L, 'model', 'মডেল (ফাঁকা = ডিফল্ট)'),
      h('div', {class: 'guide'}, 'Key এখানে একবার দিলেই AI ট্যাবে আর দিতে হবে না। LLM শুধু আইডিয়া → Case ও ব্যাখ্যা দেয়; গণিত করে আমাদের ইঞ্জিন।')));
    // ৪.৫) পোর্টফোলিও ও ওয়াচলিস্ট
    const hl = h('div', {class: 'guide'}, 'লোড হচ্ছে…'), wl = h('div', {class: 'guide'}, 'লোড হচ্ছে…');
    const HF = {symbol: '', qty: '', avg_price: '', target: '', sl: '', thesis: ''};
    const refreshPW = async () => {
      const hr = await api('/api/portfolio/list', {}), wr = await api('/api/watchlist/list', {});
      hl.innerHTML = ''; (hr.items || []).forEach(x => { const inv = x.qty * x.avg_price;
        hl.append(h('div', {class: 'row2', style: 'justify-content:space-between;border-bottom:1px solid var(--line);padding:4px 0'}, h('span', {}, h('b', {}, x.symbol), ' · ' + x.qty + ' × ₹' + x.avg_price + (x.target ? ' · 🎯' + x.target : '') + (x.sl ? ' · 🛑' + x.sl : '') + '  (₹' + Math.round(inv).toLocaleString('en-IN') + ')'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm(x.symbol + ' মুছবেন?')) return; await api('/api/portfolio/delete', {holding_id: x.holding_id}); refreshPW(); }}}, '✕'))); });
      if (!(hr.items || []).length) hl.textContent = 'কোনো হোল্ডিং নেই।';
      wl.innerHTML = ''; (wr.items || []).forEach(x => wl.append(h('div', {class: 'row2', style: 'justify-content:space-between;border-bottom:1px solid var(--line);padding:4px 0'},
        h('span', {}, h('b', {}, x.name), ' · ' + x.symbols.map(q => q.symbol || q).join(', ')),
        h('button', {class: 'btn d s', on: {click: async () => { if (!confirm(x.name + ' মুছবেন?')) return; await api('/api/watchlist/delete', {list_id: x.list_id}); refreshPW(); }}}, '✕'))));
      if (!(wr.items || []).length) wl.textContent = 'কোনো ওয়াচলিস্ট নেই।';
    };
    const hf = {}; ['symbol:সিম্বল (যেমন TCS)', 'qty:পরিমাণ', 'avg_price:গড় দাম ₹', 'target:টার্গেট ₹', 'sl:স্টপলস ₹'].forEach(kv => { const [k, l] = kv.split(':'); hf[k] = h('input', {type: k === 'symbol' ? 'text' : 'number', step: 'any', placeholder: l, style: 'flex:1 1 90px;min-width:80px'}); });
    const wn = h('input', {type: 'text', placeholder: 'ওয়াচলিস্টের নাম'}), ws = h('textarea', {rows: 2, placeholder: 'সিম্বল, কমা দিয়ে: TCS, INFY, RELIANCE'});
    inn.append(sec('📂 পোর্টফোলিও ও ওয়াচলিস্ট', false, h('b', {}, 'হোল্ডিং'), hl,
      h('div', {class: 'row2', style: 'flex-wrap:wrap'}, Object.values(hf)),
      h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/portfolio/save', Object.fromEntries(Object.entries(hf).map(([k, e]) => [k, e.value]))); if (r.error) return alert(r.error); Object.values(hf).forEach(e => e.value = ''); refreshPW(); }}}, '＋ হোল্ডিং যোগ'),
      h('b', {}, 'ওয়াচলিস্ট'), wl, wn, ws,
      h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/watchlist/save', {name: wn.value, symbols: ws.value}); if (r.error) return alert(r.error); wn.value = ws.value = ''; refreshPW(); }}}, '＋ ওয়াচলিস্ট সেভ')));
    refreshPW();
    // ৫) ব্যাকআপ
    const dbi = PD.db, inc = h('input', {type: 'checkbox'}), ro = h('div', {class: 'note', style: 'margin:0'});
    const fi = h('input', {type: 'file', accept: '.json', style: 'display:none'});
    fi.addEventListener('change', async () => { const f = fi.files[0]; if (!f) return; try { const b = JSON.parse(await f.text()); const r = await api('/api/profile/restore', {bundle: b, mode: 'merge'}); ro.textContent = r.error ? '⚠ ' + r.error : '✓ ইমপোর্ট: ' + JSON.stringify(r.imported); await loadProf(); } catch (e) { ro.textContent = '⚠ ' + e.message; } });
    inn.append(sec('💾 ডেটা ও ব্যাকআপ', false,
      h('div', {class: 'guide'}, 'ইঞ্জিন: ' + dbi.engine + ' · স্কিমা v' + dbi.schema_ver + '\nফাইল: ' + dbi.path + '\nস্ট্র্যাটেজি ' + dbi.counts.strategies + ' · ট্র্যাশ ' + dbi.counts.trash + ' · হোল্ডিং ' + dbi.counts.holdings + ' · ওয়াচলিস্ট ' + dbi.counts.watchlists + ' · সেশন ' + dbi.counts.sessions, ),
      h('label', {class: 'f', style: 'flex-direction:row;align-items:center;gap:8px'}, inc, h('span', {}, 'ব্যাকআপে API Key/Token রাখুন (ফাইলটা তখন গোপন রাখতে হবে)')),
      h('button', {class: 'btn s', on: {click: async () => { const r = await fetch('/api/profile/backup?include_secrets=' + (inc.checked ? 1 : 0)); const b = await r.blob(); const a = h('a', {href: URL.createObjectURL(b), download: 'greenbull_backup_' + new Date().toISOString().slice(0, 10) + '.json'}); document.body.append(a); a.click(); a.remove(); }}}, '⬇ ব্যাকআপ ডাউনলোড'),
      h('button', {class: 'btn s', on: {click: () => fi.click()}}, '⬆ ব্যাকআপ থেকে রিস্টোর (মার্জ)'), fi, ro));
    ov.append(h('div', {class: 'psave'}, h('button', {class: 'btn g', on: {click: () => saveProf(false)}}, '💾 প্রোফাইল সেভ করুন')));
  };
  draw();
}
$('#avatar').addEventListener('click', openProfile);


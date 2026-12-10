/* ---------- Alerts Center ---------- */
const AL = {tab: 'active', rules: null, ev: null, kind: '', draft: null, meta: null};
const AL_DESC = (r) => { const c = r.cond || {}; const m = {price: () => 'দাম ' + (c.op || '>') + ' ' + c.value, rsi: () => 'RSI(' + (c.n || 14) + ') ' + (c.op || '>') + ' ' + c.value, ema_cross: () => 'EMA' + (c.fast || 20) + '/' + (c.slow || 50) + (c.dir === 'down' ? ' নিচে-ক্রস' : ' উপরে-ক্রস'),
  macd: () => 'MACD ' + (c.dir === 'bear' ? 'বেয়ারিশ' : 'বুলিশ') + ' ক্রস', breakout: () => (c.lookback || 20) + '-দিনের ' + (c.dir === 'down' ? 'লো ব্রেকডাউন' : 'হাই ব্রেকআউট'), volume: () => 'ভলিউম > ' + (c.mult || 2) + '× গড়',
  portfolio: () => 'পোর্টফোলিও ' + (c.metric === 'day_pct' ? 'আজকের %' : 'P&L %') + ' ' + (c.op || '<') + ' ' + c.value, sl_target: () => 'হোল্ডিংয়ের SL / টার্গেট ছোঁয়া'}; return (m[r.kind] || (() => r.kind))(); };
const AL_STATUS = {watching: ['পর্যবেক্ষণে', 'ok'], paused_demo: ['DEMO ডেটা — পজ', 'warn'], error: ['মূল্যায়ন সম্ভব নয়', 'bad'], new: ['নতুন — অপেক্ষা', 'info']};
async function alLoad() { const [r, e] = await Promise.all([api('/api/alerts/rules'), api('/api/alerts/events?limit=300')]); AL.rules = r.items; AL.meta = r; AL.ev = e; }
async function renderAlerts() {
  const root = $('#t-alerts'); root.innerHTML = '';
  const body = h('div', {}); root.append(body);
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const draw = async (reload) => {
    if (reload || !AL.rules) { try { await alLoad(); } catch (e) { body.innerHTML = ''; body.append(emptyBox('warn', 'অ্যালার্ট স্টোর লোড হয়নি', String(e))); return; } }
    const R = AL.rules, E = AL.ev.items, fired = E.filter(x => x.rule_id), demo = R.some(r => r.status === 'paused_demo');
    body.innerHTML = '';
    body.append(ptitle('Alerts Center', 'নিয়ম-ভিত্তিক অ্যালার্ট · দৈনিক ডেটায় মূল্যায়ন · প্রতি ২ মিনিটে', h('button', {class: 'btn p', on: {click: () => { AL.tab = 'new'; AL.draft = null; draw(); }}}, h('span', {html: ic('plus')}), ' নতুন অ্যালার্ট'),
      h('button', {class: 'btn', on: {click: async () => { await api('/api/alerts/run', {}); draw(true); }}}, h('span', {html: ic('refresh')}), ' এখনই চেক')));
    body.append(h('div', {class: 'sg'}, kpi('bell', 'সক্রিয় নিয়ম', R.filter(r => r.enabled).length + ' / ' + R.length), kpi('bolt', 'ট্রিগার হয়েছে', fired.length + ' বার', fired[0] ? tsFmt(fired[0].ts) : 'এখনও নয়', 'p'),
      kpi('warn', 'অপঠিত', AL.ev.unread, '', 'y'), kpi('plug', 'ডেটা উৎস', AL.meta.source.pref.toUpperCase(), AL.meta.last_run ? 'শেষ চেক ' + tsFmt(AL.meta.last_run) : 'চেক হয়নি', 'b')));
    if (demo) body.append(h('div', {class: 'card', style: 'padding:10px 14px;border-color:#f4c03e66;margin-bottom:12px'}, h('span', {html: ic('warn')}), ' বাজার-ডেটার আসল উৎস পাওয়া যাচ্ছে না (DEMO ডেটা)। নকল দামে ভুল অ্যালার্ট এড়াতে এই নিয়মগুলো পজ আছে — ইন্টারনেট/Yahoo চালু হলে নিজে থেকে সক্রিয় হবে।'));
    body.append(tabs([['active', 'সক্রিয় (' + R.length + ')'], ['trig', 'ট্রিগার্ড (' + fired.length + ')'], ['new', 'অ্যালার্ট বিল্ডার'], ['hist', 'ইতিহাস (' + E.length + ')'], ['pref', 'নোটিফিকেশন'], ['rel', 'Reliability']], AL.tab, k => { AL.tab = k; draw(); }));
    const box = h('div', {}); body.append(box);
    if (AL.tab === 'active') {
      if (!R.length) box.append(emptyBox('bell', 'কোনো অ্যালার্ট নিয়ম নেই', '"নতুন অ্যালার্ট" দিয়ে দাম, RSI, EMA/MACD ক্রস, ব্রেকআউট, ভলিউম স্পাইক, পোর্টফোলিও বা SL/টার্গেট নিয়ম বানান।'));
      else box.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['নিয়ম', 'শর্ত', 'TF', 'তীব্রতা', 'অবস্থা', 'শেষ ট্রিগার', ''].map(x => h('th', {}, x)))),
        h('tbody', {}, R.map(r => { const st = AL_STATUS[r.status] || AL_STATUS.new; return h('tr', {}, h('td', {}, h('b', {}, r.name || AL.meta.kinds[r.kind]), h('small', {}, (r.symbol || 'পোর্টফোলিও') + ' · ' + AL.meta.kinds[r.kind])), h('td', {}, AL_DESC(r)), h('td', {}, r.tf === 'W' ? 'সাপ্তাহিক' : 'দৈনিক'),
          h('td', {}, sevBadge(r.severity)), h('td', {}, r.enabled ? badge(st[0], st[1]) : badge('বন্ধ', 'off'), r.once ? h('small', {}, 'একবারই') : null, r.notify ? h('small', {}, 'Telegram/WhatsApp ✓') : null), h('td', {}, tsFmt(r.last_fired) || '—'),
          h('td', {style: 'white-space:nowrap'}, toggle(!!r.enabled, async v => { await api('/api/alerts/toggle', {id: r.id, enabled: v}); draw(true); }), ' ', h('button', {class: 'ibtn', title: 'সম্পাদনা', html: ic('gear'), on: {click: () => { AL.draft = JSON.parse(JSON.stringify(r)); AL.tab = 'new'; draw(); }}}), ' ',
            h('button', {class: 'ibtn', title: 'মুছুন', html: ic('trash'), on: {click: async () => { if (confirm('মুছবেন?')) { await api('/api/alerts/delete', {id: r.id}); draw(true); } }}}))); })))));
    }
    if (AL.tab === 'trig') box.append(evTable(fired));
    if (AL.tab === 'hist') {
      const ks = ['', ...Object.keys(AL.meta.kinds)];
      box.append(h('div', {class: 'frow'}, selOpt(ks.map(k => [k, k ? AL.meta.kinds[k] : 'সব ধরন']), AL.kind, v => { AL.kind = v; draw(); }), h('button', {class: 'btn danger', on: {click: async () => { if (confirm('সব ইতিহাস মুছবেন?')) { await api('/api/alerts/clear', {}); draw(true); } }}}, 'ইতিহাস মুছুন')), evTable(E.filter(x => !AL.kind || x.kind === AL.kind)));
    }
    if (AL.tab === 'new') box.append(alBuilder(draw));
    if (AL.tab === 'rel') await renderReliabilityCentre(box);
    if (AL.tab === 'pref') {
      await loadProf(); const A = PROF && PROF.profile.alerts;
      box.append(h('div', {class: 'grid2'}, panel('চ্যানেল', h('div', {class: 'kv'}, h('span', {}, 'Telegram'), h('span', {}, A && A.telegram.on && A.telegram.has_token ? badge('সংযুক্ত', 'ok') : badge('বন্ধ', 'off')), h('span', {}, 'WhatsApp'), h('span', {}, A && A.whatsapp.on && A.whatsapp.has_apikey ? badge('সংযুক্ত', 'ok') : badge('বন্ধ', 'off')), h('span', {}, 'অ্যাপ-ভেতরে (বেল)'), h('span', {}, badge('সবসময় চালু', 'ok'))),
        h('div', {style: 'margin-top:12px'}, h('button', {class: 'btn', on: {click: () => { SET.sec = 'notif'; showTab('settings'); }}}, 'Settings → Notifications'))),
        panel('মূল্যায়ক', h('div', {class: 'kv'}, h('span', {}, 'শেষ চেক'), h('span', {}, tsFmt(AL.meta.last_run) || '—'), h('span', {}, 'ডেটা উৎস'), h('span', {}, AL.meta.source.pref), h('span', {}, 'শেষ ত্রুটি'), h('span', {}, AL.meta.last_err || 'নেই')),
          h('div', {class: 'note'}, 'অ্যালার্ট শুধু বন্ধ-দামের (দৈনিক/সাপ্তাহিক) ডেটায় চলে — ইন্ট্রাডে টিক-ভিত্তিক নয়। শর্ত false→true হওয়ার মুহূর্তে একবার ফায়ার করে।'))));
    }
  };
  draw(true);
}
function evTable(items) {
  if (!items.length) return emptyBox('bell', 'কিছু নেই', 'ট্রিগার হলে এখানে সময়সহ দেখা যাবে।');
  return h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['সময়', 'ধরন', 'তীব্রতা', 'বিবরণ'].map(x => h('th', {}, x)))), h('tbody', {}, items.map(e => h('tr', {}, h('td', {}, tsFmt(e.ts)), h('td', {}, AL.meta.kinds[e.kind] || e.kind), h('td', {}, sevBadge(e.severity)), h('td', {style: 'white-space:normal'}, h('b', {}, e.title), e.body ? h('small', {}, e.body) : null))))));
}
function alBuilder(redraw) {
  const d = AL.draft = AL.draft || {kind: 'price', symbol: 'RELIANCE', tf: 'D', cond: {op: '>', value: ''}, severity: 'info', enabled: 1, notify: 0, once: 0, name: ''};
  const form = h('div', {class: 'card', style: 'padding:14px'}), set = (o, k, v) => { o[k] = v; };
  const defs = {price: {op: '>', value: ''}, rsi: {op: '>', value: 70, n: 14}, ema_cross: {fast: 20, slow: 50, dir: 'up'}, macd: {dir: 'bull'}, breakout: {lookback: 20, dir: 'up'}, volume: {mult: 2}, portfolio: {metric: 'pnl_pct', op: '<', value: -5}, sl_target: {}};
  const num = (o, k) => h('input', {type: 'number', step: 'any', value: o[k] == null ? '' : o[k], on: {input: e => o[k] = e.target.value === '' ? '' : +e.target.value}});
  const paint = () => {
    form.innerHTML = ''; const c = d.cond, k = d.kind, g = h('div', {class: 'grid3'});
    g.append(fld('ধরন', selOpt(Object.keys(defs).map(x => [x, AL.meta.kinds[x]]), k, v => { d.kind = v; d.cond = JSON.parse(JSON.stringify(defs[v])); paint(); })));
    if (k !== 'portfolio') g.append(fld(k === 'sl_target' ? 'সিম্বল (ফাঁকা = সব হোল্ডিং)' : 'স্টক', selOpt((k === 'sl_target' ? [''] : []).concat(UNI_CACHE || ['RELIANCE']), d.symbol, v => d.symbol = v)));
    if (!['portfolio', 'sl_target'].includes(k)) g.append(fld('টাইমফ্রেম', selOpt([['D', 'দৈনিক'], ['W', 'সাপ্তাহিক']], d.tf, v => d.tf = v)));
    const ops = [['>', '> বড়'], ['<', '< ছোট']];
    if (k === 'price') g.append(fld('শর্ত', selOpt(ops, c.op, v => c.op = v)), fld('দাম ₹', num(c, 'value')));
    if (k === 'rsi') g.append(fld('শর্ত', selOpt(ops, c.op, v => c.op = v)), fld('RSI মান', num(c, 'value')), fld('পিরিয়ড', num(c, 'n')));
    if (k === 'ema_cross') g.append(fld('দ্রুত EMA', num(c, 'fast')), fld('ধীর EMA', num(c, 'slow')), fld('দিক', selOpt([['up', 'উপরে-ক্রস (বুলিশ)'], ['down', 'নিচে-ক্রস (বেয়ারিশ)']], c.dir, v => c.dir = v)));
    if (k === 'macd') g.append(fld('দিক', selOpt([['bull', 'বুলিশ ক্রস'], ['bear', 'বেয়ারিশ ক্রস']], c.dir, v => c.dir = v)));
    if (k === 'breakout') g.append(fld('লুকব্যাক (বার)', num(c, 'lookback')), fld('দিক', selOpt([['up', 'ব্রেকআউট (হাই ভাঙা)'], ['down', 'ব্রেকডাউন (লো ভাঙা)']], c.dir, v => c.dir = v)));
    if (k === 'volume') g.append(fld('গড়ের কত গুণ', num(c, 'mult')));
    if (k === 'portfolio') g.append(fld('মেট্রিক', selOpt([['pnl_pct', 'মোট P&L %'], ['day_pct', 'আজকের পরিবর্তন %']], c.metric, v => c.metric = v)), fld('শর্ত', selOpt(ops, c.op, v => c.op = v)), fld('মান %', num(c, 'value')));
    if (k === 'sl_target') g.append(h('div', {class: 'note'}, 'Portfolio-তে যে হোল্ডিংয়ে SL বা টার্গেট দেওয়া আছে, দাম সেটা ছুঁলে ট্রিগার হবে।'));
    form.append(g, h('div', {class: 'grid3', style: 'margin-top:10px'}, fld('নাম (ঐচ্ছিক)', h('input', {value: d.name || '', on: {input: e => d.name = e.target.value}})), fld('তীব্রতা', selOpt([['info', 'Info'], ['warning', 'Warning'], ['critical', 'Critical']], d.severity, v => d.severity = v))),
      h('div', {class: 'frow', style: 'margin-top:10px'}, h('label', {class: 'pill-s'}, toggle(!!d.notify, v => d.notify = v ? 1 : 0), ' Telegram/WhatsApp-এও পাঠান'), h('label', {class: 'pill-s'}, toggle(!!d.once, v => d.once = v ? 1 : 0), ' একবার ট্রিগার হলে বন্ধ')),
      h('div', {class: 'frow', style: 'margin-top:12px'}, h('button', {class: 'btn p', on: {click: async () => { const r = await api('/api/alerts/save', d); if (r.error) return alert(r.error); AL.draft = null; AL.tab = 'active'; toastMsg('অ্যালার্ট সেভ হয়েছে'); redraw(true); }}}, 'সেভ করুন'), h('button', {class: 'btn ghost', on: {click: () => { AL.draft = null; AL.tab = 'active'; redraw(); }}}, 'বাতিল')));
  };
  paint(); return form;
}

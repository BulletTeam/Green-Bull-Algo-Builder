/* ---------- Data Manager ওয়ার্কস্পেস (৬ ট্যাব) ---------- */
const DMS = {tab: 'ds'};
const DMT = [['dc', 'Data Center', 'data'], ['ds', 'Datasets', 'data'], ['qa', 'Quality', 'shield'], ['pv', 'Providers', 'globe'], ['st', 'Storage', 'wallet'], ['io', 'Import / Export', 'paper'], ['lg', 'Logs & Symbols', 'bell']];
const dmApi = (p, b) => api('/api/dm/' + p, b);
const fmtB = n => n > 1e9 ? (n / 1e9).toFixed(2) + ' GB' : n > 1e6 ? (n / 1e6).toFixed(1) + ' MB' : (n / 1e3).toFixed(0) + ' KB';
async function renderData() {
  const root = $('#t-data'); root.innerHTML = ''; if (!META) return;
  const body = h('div', {});
  root.append(h('div', {class: 'seg'}, DMT.map(([k, l, i]) => h('button', {class: DMS.tab === k ? 'on' : '', html: ic(i) + '<span>' + l + '</span>', on: {click: () => { DMS.tab = k; renderData(); }}}))), body);
  try {
    if (DMS.tab === 'dc') { await dcRender(body); return; }
    if (DMS.tab === 'ds') { const box = h('div', {}); body.append(box); renderDataDatasets(box); return; }
    if (DMS.tab === 'qa') {
      const r = await dmApi('health'); if (!r.loaded) return body.append(emptyState('ডেটা লোড নেই', 'Datasets ট্যাবে ডেটা লোড করুন'));
      const sc = r.score; const chk = (l, v, ok, hint) => h('div', {class: 'chk ' + (ok ? 'ok' : 'bad')}, h('span', {html: ic(ok ? 'shield' : 'bell')}), h('div', {}, h('b', {}, l), h('small', {}, hint)), h('em', {}, v));
      body.append(h('div', {class: 'hgrid'}, h('div', {class: 'card', style: 'padding:12px;text-align:center'}, gauge(sc, 'Data quality'), h('div', {class: 'note'}, r.candles.toLocaleString() + ' ক্যান্ডেল · ' + r.days + ' দিন · ' + r.from + ' → ' + r.to + ' · ' + r.base_tf + ' মিনিট')),
        h('div', {}, chk('ডুপ্লিকেট টাইমস্ট্যাম্প', r.duplicates, r.duplicates === 0, 'একই সময়ে একাধিক ক্যান্ডেল'), chk('মিসিং ক্যান্ডেল (আনুমানিক)', r.missing_candles, r.missing_candles === 0, r.gap_events + ' টি ফাঁক (দিনের ভেতরে)'),
          chk('অবৈধ OHLC', r.invalid_ohlc, r.invalid_ohlc === 0, 'High<Low, ০/ঋণাত্মক দাম, বডি বাইরে'), chk('৫%+ লাফ', r.jumps_5pct, r.jumps_5pct === 0, 'এক ক্যান্ডেলে অস্বাভাবিক চাল — স্প্লিট/ভুল ডেটা হতে পারে'), chk('উইকএন্ড দিন', r.weekend_days, r.weekend_days === 0, 'শনি/রবি'), chk('ভলিউম', r.has_volume ? 'আছে' : 'নেই', r.has_volume, 'VWAP/ভলিউম-শর্তে লাগে'))),
        r.short_days.length ? h('div', {}, h('div', {class: 'h2'}, 'ক্যান্ডেল-কম দিন'), h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['তারিখ', 'আছে', 'প্রত্যাশিত'].map(x => h('th', {}, x)))), h('tbody', {}, r.short_days.map(d => h('tr', {}, h('td', {}, d.day), h('td', {}, d.n), h('td', {}, d.exp))))))) : null);
    }
    if (DMS.tab === 'pv') {
      const r = await dmApi('providers'); const stC = {active: 'g', idle: 'n', down: 'r', token: 'y', none: 'n', fallback: 'y'}, stT = {active: 'সক্রিয়', idle: 'অপেক্ষায়', down: 'ত্রুটি', token: 'টোকেন আছে', none: 'সংযুক্ত নয়', fallback: 'ফলব্যাক'};
      body.append(h('div', {class: 'note'}, 'মোড: ' + (r.mode || '—') + ' · স্টোর: ' + r.store + ' · ক্যাশ এন্ট্রি: ' + r.cache_entries), r.items.map(p => h('div', {class: 'card prov'}, h('div', {}, h('b', {}, p.name), h('small', {}, p.detail)), h('span', {class: 'badge ' + stC[p.state]}, (p.live ? '' : '') + stT[p.state]))),
        h('div', {class: 'frow'}, h('label', {}, 'পছন্দের মার্কেট-ডেটা উৎস', h('select', {on: {change: async e => { await mk('source', {pref: e.target.value}); renderData(); }}}, ['yahoo', 'demo'].map(v => h('option', {value: v, selected: v === r.pref}, v)))),
          h('button', {class: 'btn', on: {click: async () => { const x = await api('/api/live/test', {inst: (META.info || {}).inst || 'N50'}); alert(JSON.stringify(x, null, 1).slice(0, 700)); }}}, 'Upstox কানেকশন টেস্ট')),
        h('div', {class: 'note'}, 'LIVE ব্যাজ শুধু তখনই — যখন আসল ফিড সক্রিয়। এখানে কোনো উৎস চালু না হলে স্ট্যাটাসে "সংযুক্ত নয়" দেখাবে, নকল LIVE নয়।'));
    }
    if (DMS.tab === 'st') {
      const r = await dmApi('storage'), tot = r.total_bytes || 1;
      body.append(h('div', {class: 'kpirow'}, h('div', {class: 'kpi'}, h('small', {}, 'মোট ডেটা-ফাইল'), h('b', {}, fmtB(r.total_bytes))), r.disk ? h('div', {class: 'kpi'}, h('small', {}, 'ডিস্কে ফাঁকা'), h('b', {}, fmtB(r.disk.free))) : null),
        h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['ফাইল', 'ফোল্ডার', 'সাইজ', ''].map(x => h('th', {}, x)))), h('tbody', {}, r.files.sort((a, b) => b.bytes - a.bytes).map(f => h('tr', {}, h('td', {}, f.name), h('td', {}, f.dir), h('td', {}, fmtB(f.bytes)), h('td', {style: 'width:30%'}, h('div', {class: 'bar2'}, h('i', {style: 'width:' + Math.max(2, f.bytes / tot * 100) + '%'})))))))));
    }
    if (DMS.tab === 'io') {
      const out = h('div', {}), fi = h('input', {type: 'file', accept: '.csv,text/csv', on: {change: async e => { const f = e.target.files[0]; if (!f) return; out.innerHTML = ''; const txt = await f.text(); const r = await dmApi('validate', {text: txt});
        out.append(h('div', {class: 'card', style: 'padding:12px'}, h('b', {}, r.ok ? 'ফাইল ঠিক আছে' : 'সমস্যা পাওয়া গেছে'), h('div', {class: 'note'}, r.error || (r.rows + ' সারি · ' + r.first + ' → ' + r.last + ' · ডুপ্লিকেট ' + r.duplicates + ' · অবৈধ OHLC ' + r.invalid_ohlc + ' · পার্স-ব্যর্থ ' + r.unparsable + ' · ক্রমভঙ্গ ' + r.out_of_order + (r.has_volume ? '' : ' · ভলিউম নেই'))))); }}});
      body.append(h('div', {class: 'h2'}, 'CSV যাচাই (আপলোড হয় না — শুধু পরীক্ষা)'), h('div', {class: 'card', style: 'padding:12px'}, h('div', {class: 'note'}, 'প্রত্যাশিত কলাম: datetime, open, high, low, close[, volume]। লোডের আগে সমস্যা ধরতে এটা চালান।'), fi), out,
        h('div', {class: 'h2'}, 'এক্সপোর্ট'), h('div', {class: 'card', style: 'padding:12px'}, h('div', {class: 'note'}, 'বর্তমানে লোড-করা স্পট ক্যান্ডেল CSV হিসেবে নামান।'), h('a', {class: 'btn p', href: '/api/dm/export.csv', download: 'spot_export.csv'}, 'স্পট CSV ডাউনলোড')),
        h('div', {class: 'note'}, 'ডেটা আমদানি (লোড) বর্তমানে --spot/--db স্টার্ট-আর্গুমেন্ট বা Datasets ট্যাবের আপডেটার দিয়ে হয়; ব্রাউজার-আপলোড থেকে সরাসরি রিপ্লেস করা হয় না — নিরাপত্তার জন্য।'));
    }
    if (DMS.tab === 'lg') {
      const l = await dmApi('logs'), u = await mk('universe');
      body.append(h('div', {class: 'h2'}, 'রিফ্রেশ / আপডেট লগ'), h('pre', {class: 'logbox'}, (l.update.length ? l.update.join('\n') : 'এখনও কোনো আপডেট চালানো হয়নি') + '\n\n[মার্কেট-ডেটা শেষ ত্রুটি]\n' + (Object.keys(l.market).length ? JSON.stringify(l.market, null, 1) : 'কোনো ত্রুটি নেই')),
        h('div', {class: 'h2'}, 'সিম্বল ইউনিভার্স (' + u.items.length + ')'), h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Symbol', 'সেক্টর', 'Yahoo টিকার', 'এক্সচেঞ্জ'].map(x => h('th', {}, x)))), h('tbody', {}, u.items.map(x => h('tr', {}, h('td', {}, h('b', {}, x.sym)), h('td', {}, x.sector), h('td', {}, x.sym.replace('&', '%26') + '.NS'), h('td', {}, 'NSE')))))));
    }
  } catch (e) { body.append(emptyState('ডেটা পাওয়া যায়নি', String(e))); }
}

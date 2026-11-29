/* ---------- Portfolio + Analytics (হোল্ডিং আসে Profile Hub-এর Portfolio থেকে) ---------- */
const PF = {tab: 'ov'};
async function renderPortAna() {
  const root = $('#t-pf'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; body.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '💼 Portfolio'), h('button', {class: 'btn', on: {click: () => openProfile && openProfile()}}, '＋ হোল্ডিং যোগ')),
      tabs([['ov', 'Overview'], ['hold', 'Holdings'], ['alloc', 'Allocation'], ['ana', 'Analytics']], PF.tab, k => { PF.tab = k; draw(); }));
    const box = h('div', {}, h('div', {class: 'note'}, 'লোড হচ্ছে…')); body.append(box);
    try {
      const r = await mk('portfolio'); box.innerHTML = '';
      if (r.empty) { box.append(h('div', {class: 'card', style: 'padding:14px'}, h('b', {}, 'কোনো হোল্ডিং নেই'), h('div', {class: 'note'}, 'প্রোফাইল (👤) → Portfolio থেকে স্টক, পরিমাণ ও গড় দাম যোগ করুন।'))); return; }
      box.append(demoBadge(r.demo) || '');
      const tile = (ic, l, v, sub, c) => h('div', {class: 'st ' + (c || '')}, h('span', {class: 'ic'}, ic), h('div', {}, h('small', {}, l), h('b', {}, v), h('i', {class: sub && sub[0] === '-' ? 'dn' : 'up'}, sub || '')));
      if (PF.tab === 'ov') box.append(h('div', {class: 'sg'}, tile('💼', 'Portfolio Value', inr(r.value), 'বিনিয়োগ ' + inr(r.cost)), tile('📈', 'মোট P&L', inr(r.pnl), pctTxt(r.pnl_pct), 'p'), tile('☀', 'আজকের P&L', inr(r.day), '', 'y'), tile('🛡', 'Max Drawdown', r.maxdd.toFixed(1) + '%', '১ বছর', 'r')),
        h('div', {class: 'h2'}, 'ভ্যালু কার্ভ'), h('div', {class: 'card', style: 'padding:10px'}, (() => { const cv = h('canvas', {class: 'spark'}); setTimeout(() => spark(cv, r.curve.map(v => v - r.curve[0]), '#2cff7d'), 30); return cv; })(), h('div', {class: 'note', style: 'margin:4px 0 0'}, r.curve_note)));
      if (PF.tab === 'hold') box.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['স্টক', 'পরিমাণ', 'গড়', 'দাম', 'P&L', 'ওজন'].map(x => h('th', {}, x)))), h('tbody', {}, r.holdings.map(x => h('tr', {on: {click: () => openMChart(x.sym)}}, h('td', {}, h('b', {}, x.sym), h('small', {}, x.sector)), h('td', {}, x.qty), h('td', {}, fmtP(x.avg)), h('td', {}, fmtP(x.ltp)), h('td', {class: pctCls(x.pnl)}, inr(x.pnl), h('small', {}, pctTxt(x.pnl_pct))), h('td', {}, x.weight.toFixed(1) + '%')))))));
      if (PF.tab === 'alloc') { const dn = donut(r.alloc.map(a => ({v: a.value})), 170); box.append(h('div', {class: 'card', style: 'padding:12px;display:flex;gap:14px;align-items:center;flex-wrap:wrap'}, dn.cv, h('div', {style: 'flex:1;min-width:150px'}, r.alloc.map((a, k) => h('div', {class: 'rowl'}, h('span', {style: 'color:' + dn.cols[k % 8]}, '● ' + a.name), h('span', {}, a.pct.toFixed(1) + '%')))))); }
      if (PF.tab === 'ana') box.append(h('div', {class: 'sg'}, tile('📊', 'CAGR (আনুমানিক)', r.cagr.toFixed(1) + '%', '১ বছরের ডেটা'), tile('⚖', 'Sharpe', r.sharpe.toFixed(2), 'rf=0', 'p'), tile('🛡', 'Max DD', r.maxdd.toFixed(1) + '%', '', 'r'), tile('🏆', 'জেতা দিন', r.win_days.toFixed(0) + '%', '', 'y')),
        h('div', {class: 'note'}, 'Alpha/বেঞ্চমার্ক তুলনা এখনও নেই — আসল ট্রেড-ইতিহাস ও বেঞ্চমার্ক সিরিজ ছাড়া সৎভাবে দেখানো যায় না। মেট্রিক্স বর্তমান হোল্ডিং পেছনে ১ বছর ধরে রাখার অনুমানে।'));
    } catch (e) { box.innerHTML = ''; box.append(h('div', {class: 'note'}, 'ত্রুটি: ' + e)); }
  };
  draw();
}

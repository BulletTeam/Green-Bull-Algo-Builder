/* ---------- হোম / ড্যাশবোর্ড + টিকার ---------- */
async function loadTicker() {
  try { const r = await api('/api/ticker'); const box = $('#tick'); if (!box) return; box.innerHTML = '';
    let g = {}; try { const gr = await mk('global'); if (!gr.demo) gr.items.forEach(z => g[z.sym] = z); } catch (e) {}
    const gm = {N50: '^NSEI', BN: '^NSEBANK', SEN: '^BSESN'};
    (r.items || []).forEach(x => { const z = x.ltp == null ? g[gm[x.key || x.sym || '']] : null; if (z) { x.ltp = z.ltp; x.pct = z.pct; x.chg = z.ltp * z.pct / 100; x.src = 'web'; } });
    (r.items || []).forEach(x => box.append(h('div', {class: 'tk'}, h('small', {}, x.name),
      x.ltp == null ? h('b', {style: 'color:var(--mut)'}, '—') : h('b', {}, fmtP(x.ltp), h('i', {class: x.chg >= 0 ? 'up' : 'dn'}, (x.chg >= 0 ? '▲ ' : '▼ ') + (x.pct >= 0 ? '+' : '') + x.pct.toFixed(2) + '%'), h('u', {}, x.src === 'live' ? 'LIVE' : x.src === 'web' ? 'WEB' : 'DB')))));
  } catch (e) {}
}
function spark(cv, ys, col) {
  const W = cv.clientWidth || 300, H = cv.clientHeight || 92, dpr = window.devicePixelRatio || 1; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H); if (!ys || ys.length < 2) return;
  const mn = Math.min(0, ...ys), mx = Math.max(0, ...ys), Y = v => 6 + (mx - v) / ((mx - mn) || 1) * (H - 12), X = i => i / (ys.length - 1) * (W - 2) + 1;
  const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, col + '66'); gr.addColorStop(1, col + '00');
  g.beginPath(); ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.lineTo(W, Y(0)); g.lineTo(0, Y(0)); g.closePath(); g.fillStyle = gr; g.fill();
  g.beginPath(); ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.strokeStyle = col; g.lineWidth = 2; g.shadowColor = col; g.shadowBlur = 8; g.stroke();
}
function renderHome() {
  const root = $('#t-home'); root.innerHTML = '';
  const A = LAST && LAST.stats && LAST.stats.all && LAST.stats.all.n ? LAST.stats.all : null;
  root.append(ptitle('Dashboard', 'বাজার, পোর্টফোলিও ও অ্যালগো — এক নজরে', h('button', {class: 'btn', on: {click: () => renderHome()}}, h('span', {html: ic('refresh')}), ' রিফ্রেশ')));
  root.append(h('div', {class: 'herobn'}));
  const idx = h('div', {class: 'idx'}), g = h('div', {class: 'dgrid'}); root.append(idx, h('div', {style: 'height:12px'}), g);
  const cell = (cls, ...k) => { const d = h('div', {class: cls}, ...k); g.append(d); return d; }, skel = () => h('div', {class: 'skel', style: 'height:80px'});
  const sg = h('div', {class: 'sg c12', style: 'grid-column:1/-1'}); cell('c12', sg);
  const pv = {v: '—', sub: 'হোল্ডিং নেই', day: '—', dsub: ''};
  const kp = () => { sg.innerHTML = ''; sg.append(kpi('wallet', 'Portfolio Value', pv.v, pv.sub), kpi('pulse', 'আজকের P&L', pv.day, pv.dsub, 'p'), kpi('trophy', 'Win Rate (শেষ রান)', A ? A.win.toFixed(1) + '%' : '—', A ? A.n + ' ট্রেড' : 'Run দিলে দেখা যাবে', 'y'), kpi('shield', 'Max Drawdown', A ? A.dd_pct.toFixed(1) + '%' : '—', A ? inr(A.dd) : 'Run দিলে দেখা যাবে', 'r')); };
  kp();
  const chartC = cell('c8', h('div', {class: 'h2'}, 'লাইভ চার্ট'), liveChartCard({open: true}));
  const heat = cell('c4', h('div', {class: 'h2'}, 'মার্কেট হিটম্যাপ'), skel());
  const gain = cell('c4', h('div', {class: 'h2'}, 'Top Gainers'), skel()), lose = cell('c4', h('div', {class: 'h2'}, 'Top Losers'), skel());
  const perf = cell('c4', h('div', {class: 'h2'}, 'Strategy Performance'));
  const ai = h('div', {class: 'card aibox'}, h('div', {class: 'airow'}, h('div', {class: 'aiart'}), h('div', {class: 'aitx'}, h('div', {class: 'h2', style: 'margin:0 0 6px'}, 'Green Bull AI Assistant'), h('div', {class: 'skel'}))));
  cell('c8', ai); const aitx = ai.querySelector('.aitx');
  const side = cell('c4'); side.append(h('div', {class: 'h2'}, 'Quick Actions'), h('div', {class: 'qa'},
    h('button', {on: {click: () => showTab('scan')}}, h('span', {html: ic('scan', 22)}), 'Scan Market'), h('button', {on: {click: () => { showTab('build'); setTimeout(() => $('#run').click(), 80); }}}, h('span', {html: ic('bolt', 22)}), 'Run Backtest'),
    h('button', {on: {click: () => showTab('build')}}, h('span', {html: ic('build', 22)}), 'Create Strategy'), h('button', {on: {click: () => showTab('mchart')}}, h('span', {html: ic('chart', 22)}), 'Open Chart')));
  const vol = cell('c4', h('div', {class: 'h2'}, 'হাই-ভলিউম স্টক'), skel()), sig = cell('c4', h('div', {class: 'h2'}, 'সাম্প্রতিক সিগন্যাল'), skel()), wl = cell('c4', h('div', {class: 'h2'}, 'ওয়াচলিস্ট'), skel());
  const algo = cell('c4', h('div', {class: 'h2'}, 'অ্যালগো স্ট্যাটাস'), skel()), evs = cell('c4', h('div', {class: 'h2'}, 'অ্যালার্ট ও ইভেন্ট'), skel());
  const eq = h('canvas', {class: 'spark'}); perf.append(h('div', {class: 'card', style: 'padding:10px 12px'}, eq, h('div', {class: 'note', style: 'margin:4px 0 0'}, A ? 'শেষ রানের ইকুইটি কার্ভ · Sharpe ' + (LAST.an && LAST.an.sharpe != null ? Number(LAST.an.sharpe).toFixed(2) : '—') : 'এখনও কোনো রান নেই — Algo Builder-এ ▶ Run দিন।')));
  setTimeout(() => { if (LAST && LAST.equity) spark(eq, LAST.equity, '#39ff8a'); }, 30);
  const body = (el, ...k) => { while (el.children.length > 1) el.lastChild.remove(); el.append(...k); };
  const rows = (items, f) => h('div', {class: 'card list2', style: 'padding:6px 12px'}, items.length ? items.map(f) : emptyBox('grid', 'কিছু নেই'));
  mk('global').then(r => { const pick = ['^NSEI', '^BSESN', '^NSEBANK', '^INDIAVIX']; idx.innerHTML = '';
    pick.forEach(k => { const x = r.items.find(z => z.sym === k); if (!x) return; const cv = miniSpark(x.spark); cv.style.width = '100%'; idx.append(h('div', {class: 'card icard'}, h('small', {}, x.name), h('b', {}, x.ltp == null ? '—' : fmtP(x.ltp)), h('i', {class: pctCls(x.pct)}, pctTxt(x.pct)), cv)); }); }).catch(() => {});
  mk('scan', {}).then(r => {
    const d = demoBadge(r.demo, r.errors && r.errors[0]); if (d) root.querySelector('.ptitle h2').after(d);
    body(heat, h('div', {class: 'card', style: 'padding:10px'}, heatmap(r.sectors), h('div', {class: 'frow', style: 'margin-top:8px'}, h('span', {class: 'pill-s'}, h('i', {class: 'sdot g'}), r.breadth.adv + ' বাড়তি'), h('span', {class: 'pill-s'}, h('i', {class: 'sdot r'}), r.breadth.dec + ' কমতি'), h('span', {class: 'pill-s'}, r.breadth.buy + ' BUY / ' + r.breadth.sell + ' SELL'))));
    const gl_ = (x, c) => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {class: c}, pctTxt(x.pct)));
    body(gain, h('div', {class: 'card list2', style: 'padding:6px 12px'}, r.gainers.map(x => gl_(x, 'up')))); body(lose, h('div', {class: 'card list2', style: 'padding:6px 12px'}, r.losers.map(x => gl_(x, 'dn'))));
    const hv = r.rows.filter(x => x.vol_ratio).sort((a, b) => b.vol_ratio - a.vol_ratio).slice(0, 5);
    body(vol, rows(hv, x => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {}, h('small', {style: 'color:var(--mut)'}, (x.vol / 1e5).toFixed(1) + 'L '), h('b', {class: x.vol_ratio > 1.5 ? 'up' : ''}, x.vol_ratio.toFixed(1) + '×')))));
    const sg_ = r.rows.filter(x => x.signal === 'BUY' || x.signal === 'SELL').sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct)).slice(0, 6);
    body(sig, rows(sg_, x => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {}, sigPill(x.signal)))));
    aitx.append(h('ul', {}, r.insight.map(t => h('li', {}, t))), h('div', {class: 'frow', style: 'margin-top:10px'}, h('button', {class: 'btn p', on: {click: () => { SAI.mode = 'ask'; showTab('sai'); }}}, h('span', {html: ic('ai')}), ' Screen AI-তে জিজ্ঞেস করুন')), h('div', {class: 'note', style: 'margin:6px 0 0'}, 'গণনা-করা সূচক থেকে নিয়ম-ভিত্তিক সারাংশ; বিনিয়োগ পরামর্শ নয়।'));
    { const q = h('input', {placeholder: 'Ask anything about markets, strategies or analysis…'}), go = () => { if (q.value.trim()) { SAI.mode = 'ask'; SAI.log = SAI.log || []; showTab('sai'); setTimeout(() => { const i2 = $('#t-sai input[placeholder]'); if (i2) { i2.value = q.value; i2.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter'})); } }, 700); } };
      q.addEventListener('keydown', e => { if (e.key === 'Enter') go(); }); aitx.append(h('div', {class: 'aibar'}, q, h('button', {on: {click: go}, 'aria-label': 'Send'}, h('span', {html: ic('send') || '➤'})))); }
    ai.querySelector('.skel') && ai.querySelector('.skel').remove();
    api('/api/watchlist/list', {}).then(w => { const q = {}; r.rows.forEach(x => q[x.sym] = x); const syms = [...new Set((w.items || []).flatMap(l => l.symbols.map(s => (s.symbol || s).toUpperCase())))].slice(0, 8);
      body(wl, syms.length ? rows(syms, s => { const x = q[s]; return h('div', {class: 'rowl', on: {click: () => openMChart(s)}}, h('span', {}, s), x ? h('span', {}, h('small', {style: 'color:var(--mut)'}, fmtP(x.ltp) + ' '), h('b', {class: pctCls(x.pct)}, pctTxt(x.pct))) : h('small', {style: 'color:var(--mut)'}, 'ইউনিভার্সের বাইরে')); }) : h('div', {class: 'card'}, emptyBox('star', 'ওয়াচলিস্ট খালি', 'Settings/Profile → Portfolio ও Watchlist থেকে যোগ করুন।'))); }).catch(() => {});
  }).catch(e => { [heat, gain, lose, vol, sig].forEach(el => body(el, h('div', {class: 'card'}, emptyBox('warn', 'ডেটা আসেনি', String(e))))); });
  mk('portfolio').then(r => { if (r.empty) { kp(); return; } pv.v = inr(r.value); pv.sub = pctTxt(r.pnl_pct) + ' মোট' + (r.demo ? ' · DEMO' : ''); pv.day = inr(r.day); pv.dsub = r.demo ? 'DEMO ডেটা' : ''; kp(); }).catch(() => {});
  Promise.all([api('/api/vault/list', {}), api('/api/paper/status'), api('/api/alerts/events?limit=6'), api('/api/alerts/rules')]).then(([v, p, e, ar]) => {
    const live = p && p.status && p.status !== 'idle';
    body(algo, h('div', {class: 'card', style: 'padding:10px 12px'}, h('div', {class: 'kv'}, h('span', {}, 'পেপার/লাইভ সেশন'), h('span', {}, live ? badge(String(p.status).toUpperCase(), 'ok') : badge('নিষ্ক্রিয়', 'off')), h('span', {}, 'সংরক্ষিত স্ট্র্যাটেজি'), h('span', {}, (v.items || []).length), h('span', {}, 'অ্যালার্ট নিয়ম (সক্রিয়)'), h('span', {}, ar.items.filter(r => r.enabled).length)),
      (v.items || []).slice(0, 3).map(it => h('div', {class: 'rowl'}, h('span', {}, (it.pinned ? '★ ' : '') + it.name), h('small', {style: 'color:var(--mut)'}, it.folder)))));
    body(evs, h('div', {class: 'card', style: 'padding:4px 12px'}, e.items.length ? e.items.map(x => h('div', {class: 'ev'}, h('i', {class: 'sdot ' + ({critical: 'r', warning: 'y'}[x.severity] || 'g')}), h('div', {}, x.title.slice(0, 80), h('small', {}, tsFmt(x.ts))))) : emptyBox('bell', 'কোনো সাম্প্রতিক অ্যালার্ট নেই'), h('div', {class: 'note'}, 'অর্থনৈতিক ইভেন্ট ক্যালেন্ডারের কোনো ডেটা-উৎস নেই; এখানে শুধু আপনার অ্যালার্ট/অ্যালগো ইভেন্ট আসে।')));
  }).catch(() => {});
}

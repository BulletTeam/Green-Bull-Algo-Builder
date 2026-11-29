/* ---------- হোম / ড্যাশবোর্ড + টিকার ---------- */
async function loadTicker() {
  try { const r = await api('/api/ticker'); const box = $('#tick'); if (!box) return; box.innerHTML = '';
    (r.items || []).forEach(x => box.append(h('div', {class: 'tk'}, h('small', {}, x.name),
      x.ltp == null ? h('b', {style: 'color:var(--mut)'}, '—') : h('b', {}, fmtP(x.ltp), h('i', {class: x.chg >= 0 ? 'up' : 'dn'}, (x.chg >= 0 ? '▲ ' : '▼ ') + (x.pct >= 0 ? '+' : '') + x.pct.toFixed(2) + '%'), x.src === 'live' ? h('u', {}, 'LIVE') : h('u', {}, 'DB')))));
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
  const A = LAST && LAST.stats && LAST.stats.all && LAST.stats.all.n ? LAST.stats.all : null, none = 'Run দিলে দেখা যাবে';
  const tile = (c, ic, l, v, sub, cc) => h('div', {class: 'st ' + c}, h('span', {class: 'ic'}, ic), h('div', {}, h('small', {}, l), h('b', {class: cc || ''}, v), h('i', {style: 'color:var(--mut)'}, sub || '')));
  root.append(h('div', {class: 'sg'},
    tile('', '📈', 'নেট P&L (শেষ রান)', A ? inr(A.net) : '—', A ? A.n + ' ট্রেড' : none, A ? cls(A.net) : ''),
    tile('p', '🎯', 'Profit Factor', A ? f2(A.pf) : '—', A ? 'RR ' + f2(A.rr) : none),
    tile('y', '🏆', 'Win Rate', A ? A.win.toFixed(1) + '%' : '—', A ? 'গড় লাভ ÷ গড় লস' : none),
    tile('r', '🛡', 'Max Drawdown', A ? A.dd_pct.toFixed(1) + '%' : '—', A ? inr(A.dd) : none, A ? 'neg' : '')));
  const left = h('div', {}, h('div', {class: 'h2'}, '📈 লাইভ চার্ট'), liveChartCard({open: true}));
  const right = h('div', {});
  const eq = h('canvas', {class: 'spark'});
  right.append(h('div', {class: 'h2'}, '⚡ Quick Actions'), h('div', {class: 'qa'},
    h('button', {on: {click: () => { showTab('build'); setTimeout(() => $('#run').click(), 80); }}}, h('span', {}, '▶'), 'Run Backtest'),
    h('button', {on: {click: () => showTab('build')}}, h('span', {}, '🧩'), 'Create Strategy'),
    h('button', {on: {click: () => showTab('paper')}}, h('span', {}, '📄'), 'Paper / Live'),
    h('button', {on: {click: () => showTab('ai')}}, h('span', {}, '🤖'), 'AI Advisor')),
    h('div', {class: 'h2'}, '📊 Strategy Performance'), h('div', {class: 'card', style: 'padding:10px 12px'}, eq,
      h('div', {class: 'note', style: 'margin:4px 0 0'}, A ? 'শেষ রানের ইকুইটি কার্ভ · Sharpe ' + (LAST.an && LAST.an.sharpe != null ? Number(LAST.an.sharpe).toFixed(2) : '—') : 'এখনও কোনো রান নেই — Strategy ট্যাবে ▶ Run দিন।')));
  const rec = h('div', {class: 'card', style: 'padding:6px 12px'}, h('div', {class: 'note'}, 'লোড হচ্ছে…'));
  right.append(h('div', {class: 'h2'}, '🗂 সাম্প্রতিক স্ট্র্যাটেজি'), rec);
  root.append(h('div', {class: 'hgrid'}, left, right));
  setTimeout(() => { if (LAST && LAST.equity) spark(eq, LAST.equity, '#2cff7d'); }, 30);
  Promise.all([api('/api/vault/list', {}), api('/api/paper/list')]).then(([v, p]) => { rec.innerHTML = '';
    (v.items || []).slice(0, 4).forEach(it => rec.append(h('div', {class: 'rowl'}, h('span', {}, (it.pinned ? '📌 ' : '') + it.name), h('span', {style: 'color:var(--mut)'}, it.folder))));
    (p.list || []).slice(0, 3).forEach(x => rec.append(h('div', {class: 'rowl'}, h('span', {}, '📄 ' + (x.name || x.id)), h('span', {class: x.net >= 0 ? 'pos' : 'neg'}, inr(x.net || 0)))));
    if (!rec.children.length) rec.append(h('div', {class: 'note'}, 'এখনও কিছু সেভ নেই।'));
  }).catch(() => {});
}


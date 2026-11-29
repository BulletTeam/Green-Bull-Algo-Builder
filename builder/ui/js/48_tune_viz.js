/* ---------- Optimize: 2D Heatmap ও 1D স্টেবিলিটি কার্ভ ---------- */
let HMM = 'net';
const HM_METRICS = {net: ['নেট ₹', r => r.all.net], pf: ['Profit Factor', r => r.all.pf], rec: ['Recovery', r => r.all.rec], dd: ['Max DD (কম লস = ভালো)', r => r.all.dd], win: ['Win %', r => r.all.win], test: ['TEST নেট ₹', r => r.test.net]};
function hmColor(t) { t = Math.max(0, Math.min(1, t)); const a = t < .5 ? [214, 69, 65] : [241, 196, 15], b = t < .5 ? [241, 196, 15] : [38, 194, 129], k = t < .5 ? t * 2 : (t - .5) * 2; return 'rgb(' + a.map((x, i) => Math.round(x + (b[i] - x) * k)).join(',') + ')'; }
function drawSweepViz(box, R) {
  if (R.paths.length > 2) return;
  const wrap = h('div'); box.append(h('h3', {}, R.paths.length === 2 ? '🟩 2D Parameter Heatmap' : '📈 স্টেবিলিটি কার্ভ (প্ল্যাটো খুঁজুন)'), wrap);
  const sel = h('select', {on: {change: e => { HMM = e.target.value; draw(); }}}, ...Object.entries(HM_METRICS).map(([k, v]) => h('option', {value: k}, v[0]))); sel.value = HMM;
  wrap.append(F('মেট্রিক', sel)); const area = h('div'); wrap.append(area);
  function draw() {
    area.innerHTML = ''; const f = HM_METRICS[HMM][1], rows = R.rows.filter(r => r.all.n >= 1);
    if (!rows.length) return;
    if (R.paths.length === 2) {
      const xs = [...new Set(rows.map(r => r.vals[0]))].sort((a, b) => a - b), ys = [...new Set(rows.map(r => r.vals[1]))].sort((a, b) => a - b), m = {};
      rows.forEach(r => m[r.vals[0] + '|' + r.vals[1]] = r);
      const vs = rows.map(f), mn = Math.min(...vs), mx = Math.max(...vs);
      let html = '<table style="border-collapse:separate;border-spacing:2px"><tr><th>' + R.labels[1].replace(/\[.*?\]/, '') + ' ↓ / ' + R.labels[0].replace(/\[.*?\]/, '') + ' →</th>' + xs.map(x => '<th>' + x + '</th>').join('') + '</tr>';
      ys.forEach(y => { html += '<tr><th>' + y + '</th>' + xs.map(x => { const r = m[x + '|' + y]; if (!r) return '<td></td>'; const v = f(r); return '<td data-k="' + x + '|' + y + '" style="background:' + hmColor((v - mn) / Math.max(mx - mn, 1e-9)) + ';color:#06140c;text-align:center;font-weight:600;cursor:pointer;padding:6px 3px;border-radius:5px;font-size:11px">' + (Math.abs(v) >= 1000 ? Math.round(v / 1000) + 'k' : (Math.abs(v) < 10 ? v.toFixed(2) : Math.round(v))) + '</td>'; }).join('') + '</tr>'; });
      const t = h('div', {class: 'scroll', html: html + '</table>'}); const det = h('div');
      t.addEventListener('click', e => { const td = e.target.closest('td[data-k]'); if (!td) return; const r = m[td.dataset.k]; det.innerHTML = '';
        det.append(tbl(['', 'সব', 'Train', 'Test'], [['ট্রেড', r.all.n, r.train.n, r.test.n], ['নেট', pn(r.all.net), pn(r.train.net), pn(r.test.net)], ['PF', f2(r.all.pf), f2(r.train.pf), f2(r.test.pf)], ['Win%', r.all.win.toFixed(0), r.train.win.toFixed(0), r.test.win.toFixed(0)], ['DD', inr(r.all.dd), inr(r.train.dd), inr(r.test.dd)]]));
        det.append(h('button', {class: 'btn p', on: {click: () => { R.paths.forEach((p, i) => setp(p, r.vals[i])); renderBuild(); showTab('build'); $('#status').textContent = 'সেটিং লাগানো হয়েছে, ▶ Run চাপুন'; }}}, '✔ এই সেটিং প্রয়োগ (' + r.vals.join(', ') + ')')); });
      area.append(t, det, h('div', {class: 'note'}, 'লাল = খারাপ, সবুজ = ভালো। একক উজ্জ্বল সবুজ ঘর (চারপাশে লাল) = স্পাইক, ওভারফিটের ঝুঁকি; পাশাপাশি অনেক সবুজ ঘরের চওড়া এলাকা = টেকসই প্ল্যাটো — তার মাঝখান থেকে বাছুন।'));
    } else {
      const cv = h('canvas', {style: 'width:100%;height:200px;background:#10151d;border-radius:10px'}); area.append(cv, h('div', {class: 'note'}, 'সবুজ = মেট্রিক; হলুদ ড্যাশ = ৩-বিন্দু গড় (স্মুথ); নীল রেখা = এখনকার মান। মসৃণ উঁচু এলাকা চাই, একক চূড়া নয়।'));
      const rs = rows.slice().sort((a, b) => a.vals[0] - b.vals[0]), v = rs.map(f), sm = v.map((_, i) => { const a = v.slice(Math.max(0, i - 1), i + 2); return a.reduce((x, y) => x + y, 0) / a.length; });
      setTimeout(() => {
        const W = cv.clientWidth || 340, H = 200, dpr = Math.min(window.devicePixelRatio || 1, 2); cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
        const mn = Math.min(...v, ...sm), mx = Math.max(...v, ...sm), x0 = rs[0].vals[0], x1 = rs[rs.length - 1].vals[0], L = 34, R_ = 8, T = 10, B = 20;
        const X = a => L + (W - L - R_) * (rs.length === 1 ? .5 : (a - x0) / Math.max(x1 - x0, 1e-9)), Y = a => T + (H - T - B) * (1 - (a - mn) / Math.max(mx - mn, 1e-9));
        g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'right'; g.fillText(Math.abs(mx) < 10 ? mx.toFixed(2) : Math.round(mx), L - 3, T + 6); g.fillText(Math.abs(mn) < 10 ? mn.toFixed(2) : Math.round(mn), L - 3, H - B);
        g.textAlign = 'center'; rs.forEach((r, i) => { if (rs.length < 14 || i % 2 === 0) g.fillText(r.vals[0], X(r.vals[0]), H - 6); });
        const cur = getp(R.paths[0]); if (isFinite(cur)) { g.strokeStyle = '#4f9cff'; g.beginPath(); g.moveTo(X(cur), T); g.lineTo(X(cur), H - B); g.stroke(); }
        const ln = (arr, col, dash) => { g.strokeStyle = col; g.setLineDash(dash); g.lineWidth = 2; g.beginPath(); arr.forEach((a, i) => i ? g.lineTo(X(rs[i].vals[0]), Y(a)) : g.moveTo(X(rs[i].vals[0]), Y(a))); g.stroke(); g.setLineDash([]); };
        ln(sm, '#f1c40f', [5, 3]); ln(v, '#26c281', []); g.fillStyle = '#26c281'; rs.forEach((r, i) => { g.beginPath(); g.arc(X(r.vals[0]), Y(v[i]), 3, 0, 7); g.fill(); });
      }, 0);
    }
  }
  draw();
}


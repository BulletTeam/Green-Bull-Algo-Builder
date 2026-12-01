/* ---------- মার্কেট স্ক্রিনের সাধারণ সরঞ্জাম ---------- */
const mk = (p, b) => api('/api/mkt/' + p, b || {});
const demoBadge = (d, err) => d ? h('span', {class: 'demo', title: err || 'আসল সোর্স থেকে ডেটা আসেনি'}, 'DEMO ডেটা') : null;
const pctCls = v => v > 0 ? 'up' : v < 0 ? 'dn' : '';
const pctTxt = v => typeof v !== 'number' || !Number.isFinite(v) ? '—' : (v >= 0 ? '+' : '') + v.toFixed(2) + '%';
const sigPill = s => h('span', {class: 'sig ' + (s || '').toLowerCase()}, s === 'NEUTRAL' ? 'HOLD' : s);
function tabs(items, cur, on) {
  const box = h('div', {class: 'seg'});
  items.forEach(([k, l]) => box.append(h('button', {class: k === cur ? 'on' : '', on: {click: () => on(k)}}, l)));
  return box;
}
function miniSpark(arr, col) {
  const cv = h('canvas', {class: 'msp', width: 90, height: 26});
  setTimeout(() => { const g = cv.getContext('2d'); if (!arr || arr.length < 2) return; const mn = Math.min(...arr), mx = Math.max(...arr);
    g.strokeStyle = col || (arr[arr.length - 1] >= arr[0] ? '#2cff7d' : '#ff5a67'); g.lineWidth = 1.6; g.beginPath();
    arr.forEach((v, i) => { const x = i / (arr.length - 1) * 88 + 1, y = 24 - (v - mn) / ((mx - mn) || 1) * 22; i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.stroke(); }, 0);
  return cv;
}
/* সেক্টর হিটম্যাপ */
function heatmap(sectors) {
  const mx = Math.max(1, ...sectors.map(s => Math.abs(s.pct)));
  return h('div', {class: 'heat'}, sectors.map(s => { const a = Math.min(1, Math.abs(s.pct) / mx), c = s.pct >= 0 ? '31,255,114' : '255,90,103';
    return h('div', {style: 'background:rgba(' + c + ',' + (0.12 + a * 0.5).toFixed(2) + ');border-color:rgba(' + c + ',.45)'}, h('b', {}, s.name), h('i', {class: pctCls(s.pct)}, pctTxt(s.pct))); }));
}
function donut(items, size) {
  size = size || 150; const cv = h('canvas', {width: size, height: size, style: 'width:' + size + 'px;height:' + size + 'px'}), cols = ['#2cff7d', '#7a5cff', '#f5c542', '#ff5a67', '#34c3ff', '#ff8a3d', '#c3dccf', '#00d4b4'];
  setTimeout(() => { const g = cv.getContext('2d'), tot = items.reduce((a, x) => a + x.v, 0) || 1; let a0 = -Math.PI / 2;
    items.forEach((x, i) => { const a1 = a0 + x.v / tot * Math.PI * 2; g.beginPath(); g.arc(size / 2, size / 2, size / 2 - 6, a0, a1); g.lineWidth = 16; g.strokeStyle = cols[i % cols.length]; g.stroke(); a0 = a1; }); }, 0);
  return {cv, cols};
}
function gauge(val, label) {   // 0-100
  const cv = h('canvas', {width: 170, height: 100, style: 'width:170px;height:100px'});
  setTimeout(() => { const g = cv.getContext('2d'); g.lineWidth = 12; g.lineCap = 'round'; g.strokeStyle = '#1b2a22'; g.beginPath(); g.arc(85, 90, 66, Math.PI, 2 * Math.PI); g.stroke();
    g.strokeStyle = val > 66 ? '#2cff7d' : val > 33 ? '#f5c542' : '#ff5a67'; g.shadowColor = g.strokeStyle; g.shadowBlur = 8; g.beginPath(); g.arc(85, 90, 66, Math.PI, Math.PI + val / 100 * Math.PI); g.stroke();
    g.shadowBlur = 0; g.fillStyle = '#e7fff0'; g.font = '700 22px sans-serif'; g.textAlign = 'center'; g.fillText(Math.round(val), 85, 82); g.font = '11px sans-serif'; g.fillStyle = '#9db7a9'; g.fillText(label || '', 85, 98); }, 0);
  return cv;
}
function mhead(title, demo, err, extra) { return h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, title), demoBadge(demo, err), extra || null); }
/* ---------- ডিজাইন-সিস্টেম কম্পোনেন্ট ---------- */
const ptitle = (t, sub, ...act) => h('div', {class: 'ptitle'}, h('div', {}, h('h2', {}, t), sub ? h('p', {}, sub) : null), h('div', {class: 'frow', style: 'margin:0'}, act));
const badge = (t, c) => h('span', {class: 'badge ' + (c || 'off')}, t);
const toggle = (on, fn) => { const e = h('span', {class: 'tgl' + (on ? ' on' : ''), role: 'switch', on: {click: () => { e.classList.toggle('on'); fn(e.classList.contains('on')); }}}); return e; };
const emptyBox = (icon, msg, sub) => h('div', {class: 'empty'}, h('span', {html: ic(icon)}), h('div', {}, msg), sub ? h('small', {}, sub) : null);
const panel = (title, ...k) => h('div', {class: 'card', style: 'padding:12px 14px'}, title ? h('div', {class: 'h2', style: 'margin:0 0 10px'}, title) : null, ...k);
const kpi = (icon, label, val, sub, cls) => h('div', {class: 'st ' + (cls || '')}, h('span', {class: 'ic', html: ic(icon, 24)}), h('div', {}, h('small', {}, label), h('b', {}, val), sub ? h('i', {style: 'color:var(--mut)'}, sub) : null));
const fld = (label, el) => h('label', {class: 'f'}, h('span', {}, label), el);
const selOpt = (opts, cur, fn) => h('select', {on: {change: e => fn(e.target.value)}}, opts.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return h('option', {value: v, selected: String(v) === String(cur)}, l); }));
const sevBadge = s => badge({critical: 'CRITICAL', warning: 'WARNING', info: 'INFO'}[s] || 'INFO', {critical: 'bad', warning: 'warn', info: 'info'}[s] || 'info');
const tsFmt = t => (t || '').replace('T', ' ').slice(0, 16);

/* ---------- 🧩 Option Selling Lab (Sensibull-ধাঁচ) ---------- */
let SELLP = null, SELLW = {spot: 0, iv: 0, day: 0};
function jN(x) { const t = 1 / (1 + 0.2316419 * Math.abs(x)), p = t * (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429)))), c = 1 - Math.exp(-x * x / 2) / Math.sqrt(2 * Math.PI) * p; return x >= 0 ? c : 1 - c; }
function jP(S, K, T, s, typ, r) {
  if (T <= 1e-6) return Math.max(typ === 'CE' ? S - K : K - S, 0);
  const q = s * Math.sqrt(T), d1 = (Math.log(S / K) + (r + s * s / 2) * T) / q, d2 = d1 - q;
  return typ === 'CE' ? S * jN(d1) - K * Math.exp(-r * T) * jN(d2) : K * Math.exp(-r * T) * jN(-d2) - S * jN(-d1);
}
function jG(S, K, T, s, typ, r) {
  T = Math.max(T, 1e-6); const q = s * Math.sqrt(T), d1 = (Math.log(S / K) + (r + s * s / 2) * T) / q, d2 = d1 - q, pdf = Math.exp(-d1 * d1 / 2) / Math.sqrt(2 * Math.PI);
  const delta = typ === 'CE' ? jN(d1) : jN(d1) - 1, vega = S * pdf * Math.sqrt(T) / 100;
  let th = -S * pdf * s / (2 * Math.sqrt(T)); th += typ === 'CE' ? -r * K * Math.exp(-r * T) * jN(d2) : r * K * Math.exp(-r * T) * jN(-d2);
  return {delta, vega, theta: th / 365};
}
function payoffCalc(P, w) {
  const sg = l => l.act === 'BUY' ? 1 : -1, S0 = P.spot, Tt = Math.max(P.T_days - w.day, 0) / 365, iv0 = P.atm_iv / 100;
  const mixed = !!P.mixed_expiry || P.legs.some(l=>l.ex!==P.expiry);
  const knots = [...new Set([0,...P.legs.map(l=>l.strike)])].sort((a,b)=>a-b);
  const expiryPnl = S => P.legs.reduce((a,l)=>a+sg(l)*l.qty*(Math.max(l.opt==='CE'?S-l.strike:l.strike-S,0)-l.premium),0);
  const tail = P.legs.filter(l=>l.opt==='CE').reduce((a,l)=>a+sg(l)*l.qty,0);
  const lo = Math.max(0,Math.min(S0*0.82,knots[1]*0.98)), hi = Math.max(S0*1.18,knots[knots.length-1]*1.02), N = 260, xs = [], ex = [], t0 = [];
  for (let i = 0; i <= N; i++) {
    const S = lo + (hi - lo) * i / N; xs.push(S); let a = 0, b = 0;
    P.legs.forEach(l => {
      const iv = Math.max(((l.iv || P.atm_iv) / 100) * (1 + w.iv / 100), 0.02), q = l.qty * sg(l), intr = Math.max(l.opt === 'CE' ? S - l.strike : l.strike - S, 0);
      const horizonT = Math.max(l.T_days - P.T_days, 0) / 365;
      a += q * ((mixed && horizonT>1e-6 ? jP(S,l.strike,horizonT,iv,l.opt,P.rf) : intr) - l.premium);
      const Tl = Math.max((l.T_days - w.day), 0) / 365; b += q * (jP(S, l.strike, Tl, iv, l.opt, P.rf) - l.premium);
    });
    ex.push(a); t0.push(b);
  }
  const ys = knots.map(expiryPnl);
  const mx = mixed ? null : Math.max(...ys), mn = mixed ? null : Math.min(...ys);
  const roots = [];
  if (!mixed) {
    for(let i=0;i<knots.length;i++){
      if(Math.abs(ys[i])<1e-8)roots.push(knots[i]);
      if(i>0&&ys[i-1]*ys[i]<0)roots.push(knots[i-1]+(knots[i]-knots[i-1])*(-ys[i-1])/(ys[i]-ys[i-1]));
    }
    if(tail&&ys[ys.length-1]*tail<0)roots.push(knots[knots.length-1]-ys[ys.length-1]/tail);
  }
  const be=[...new Set(roots)];
  // POP: লগ-নরমাল (শূন্য ড্রিফট) ও বর্তমান IV
  const sd = iv0 * Math.sqrt(P.T_days / 365); let pop = 0, tot = 0;
  for (let i = 0; i <= N; i++) { const z = (Math.log(xs[i] / S0) + sd * sd / 2) / sd, wt = Math.exp(-z * z / 2) / xs[i]; tot += wt; if (ex[i] > 0) pop += wt; }
  const Sx = S0 * (1 + w.spot / 100); let nd = 0, nt = 0, nv = 0, ng = 0;
  P.legs.forEach(l => { const iv = Math.max(((l.iv || P.atm_iv) / 100) * (1 + w.iv / 100), 0.02), g = jG(Sx, l.strike, Math.max(l.T_days - w.day, 0) / 365, iv, l.opt, P.rf), q = l.qty * sg(l); nd += g.delta * q; nt += g.theta * q; nv += g.vega * q; });
  let now = 0; P.legs.forEach(l => { const iv = Math.max(((l.iv || P.atm_iv) / 100) * (1 + w.iv / 100), 0.02), q = l.qty * sg(l); now += q * (jP(Sx, l.strike, Math.max(l.T_days - w.day, 0) / 365, iv, l.opt, P.rf) - l.premium); });
  return {xs, ex, t0, mx, mn, mixed, unlimLoss: !mixed&&tail<0, unlimProfit: !mixed&&tail>0, be, pop: mixed||!tot?null:100*pop/tot, sd, nd, nt, nv, now, Sx};
}
function drawPayoff(box = $('#sell_pay'), P = SELLP, scenario = SELLW) {
  if (!box || !P) return;
  box.innerHTML = '';
  box.append(h('h3', {}, '📉 Payoff — ' + P.date + ' এন্ট্রি, এক্সপায়ারি ' + P.expiry + ' (' + P.T_days.toFixed(2) + ' দিন বাকি)'));
  box.append(tbl(['লেগ', 'Expiry', 'স্ট্রাইক', 'লট/Qty', 'প্রিমিয়াম', 'IV%', 'Δ', 'Θ/দিন', 'ν'], P.legs.map(l => [l.act + ' ' + l.opt + (l.role === 'hedge' ? ' (হেজ)' : ''), l.ex, l.strike, l.lots + ' / ' + l.qty, '₹' + l.premium, l.iv == null ? '–' : l.iv, l.delta, l.theta, l.vega])));
  const cv = h('canvas', {style: 'width:100%;height:260px;background:#10151d;border-radius:10px;touch-action:none'}); box.append(cv);
  const out = h('div'); const mk = (lb, key, mn, mx, st) => { const i = h('input', {type: 'range', min: mn, max: mx, step: st, value: scenario[key], style: 'width:100%'}); const sp = h('span', {}, scenario[key]); i.addEventListener('input', () => { scenario[key] = parseFloat(i.value); sp.textContent = scenario[key]; redraw(); }); return h('label', {class: 'f', style: 'flex:1 1 100%'}, h('span', {}, lb + ': ', sp), i); };
  box.append(h('div', {class: 'card'}, h('div', {class: 'body'}, mk('স্পট পরিবর্তন %', 'spot', -5, 5, 0.1), mk('IV পরিবর্তন % (আপেক্ষিক)', 'iv', -20, 20, 1), mk('দিন এগোনো (DTE ক্ষয়)', 'day', 0, Math.max(0, Math.floor(P.T_days)), 0.25))));
  box.append(out);
  function redraw() {
    const C = payoffCalc(P, scenario), W = cv.clientWidth || 340, H = 260, dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    const L = 8, R = 8, Tp = 10, B = 22, all = C.ex.concat(C.t0), mn = Math.min(...all, 0), mx = Math.max(...all, 0), x0 = C.xs[0], x1 = C.xs[C.xs.length - 1];
    const X = v => L + (W - L - R) * (v - x0) / (x1 - x0), Y = v => Tp + (H - Tp - B) * (1 - (v - mn) / Math.max(mx - mn, 1));
    g.fillStyle = 'rgba(86,182,194,.10)'; g.fillRect(X(P.spot - 2 * C.sd * P.spot), Tp, X(P.spot + 2 * C.sd * P.spot) - X(P.spot - 2 * C.sd * P.spot), H - Tp - B);
    g.fillStyle = 'rgba(86,182,194,.16)'; g.fillRect(X(P.spot - C.sd * P.spot), Tp, X(P.spot + C.sd * P.spot) - X(P.spot - C.sd * P.spot), H - Tp - B);
    g.strokeStyle = '#2f4a3b'; g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center';
    for (let k = 0; k <= 4; k++) { const v = x0 + (x1 - x0) * k / 4; g.fillText(Math.round(v), X(v), H - 8); }
    g.textAlign = 'left'; g.fillText(Math.round(mx).toLocaleString('en-IN'), L + 2, Tp + 8); g.fillText(Math.round(mn).toLocaleString('en-IN'), L + 2, H - B - 3);
    const line = (arr, col, dash, w) => { g.strokeStyle = col; g.lineWidth = w; g.setLineDash(dash); g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(C.xs[i]), Y(v)) : g.moveTo(X(C.xs[i]), Y(v))); g.stroke(); g.setLineDash([]); };
    line(C.ex, '#26c281', [], 2); line(C.t0, '#f1c40f', [5, 3], 2);
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(P.spot), Tp); g.lineTo(X(P.spot), H - B); g.stroke(); g.setLineDash([]);
    g.strokeStyle = '#ff9f43'; g.beginPath(); g.moveTo(X(C.Sx), Tp); g.lineTo(X(C.Sx), H - B); g.stroke();
    out.innerHTML = '';
    const fm = v => inr(v), lim = (v, un) => v==null?'Not defined for mixed expiry':un?'অসীম':fm(v);
    out.append(tbl(['পে-অফ সারাংশ', ''], [
      ['সর্বোচ্চ লাভ (এক্সপায়ারি)', lim(C.mx, C.unlimProfit)], ['সর্বোচ্চ লস (এক্সপায়ারি)', lim(C.mn, C.unlimLoss)],
      ['ব্রেকইভেন', C.be.length ? C.be.map(v => Math.round(v)).join(' / ') : '–'], ['লাভের সম্ভাবনা (POP, IV-ভিত্তিক)', C.pop==null?'Unavailable':C.pop.toFixed(0) + '%'],
      ['±1SD / ±2SD রেঞ্জ', Math.round(P.spot * (1 - C.sd)) + '–' + Math.round(P.spot * (1 + C.sd)) + ' / ' + Math.round(P.spot * (1 - 2 * C.sd)) + '–' + Math.round(P.spot * (1 + 2 * C.sd))],
      ['এখনকার (T+0) P&L এই স্লাইডারে', pn(C.now)], ['Net Δ (qty)', C.nd.toFixed(1)], ['Net Θ প্রতিদিন', pn(C.nt)], ['Net ν প্রতি ১ vol-pt', pn(C.nv)], ['আনুমানিক মার্জিন', P.margin==null?'Unavailable':inr(P.margin)]]));
    out.append(h('div', {class: 'note'}, (C.mixed?'Green = selected expiry horizon; later legs retain modeled time value. Global extrema, breakeven, POP and margin are not certified for mixed expiries. ':'Green = same-expiry intrinsic payoff; ')+'Yellow = scenario MTM (Black-Scholes). Before trading costs; fixed hypothetical quantity, not realized returns. IV/POP are model assumptions; missing IV uses a proxy.'));
  }
  setTimeout(redraw, 0);
  /* Greeks কার্ভ (স্পট বনাম Net Δ / Net Θ) ও IV স্কিউ */
  const gb = h('div'); box.append(gb);
  const gcv = h('canvas', {style: 'width:100%;height:200px;background:#10151d;border-radius:10px'});
  gb.append(h('h3', {}, '📐 Greeks কার্ভ — স্পট বনাম Net Δ (সবুজ) ও Net Θ/দিন (হলুদ)'), gcv);
  setTimeout(() => {
    const W = gcv.clientWidth || 340, H = 200, dpr = Math.min(window.devicePixelRatio || 1, 2); gcv.width = W * dpr; gcv.height = H * dpr; const g = gcv.getContext('2d'); g.scale(dpr, dpr);
    const sg = l => l.act === 'BUY' ? 1 : -1, lo = P.spot * 0.9, hi = P.spot * 1.1, N = 120, xs = [], dl = [], th = [];
    for (let i = 0; i <= N; i++) { const S = lo + (hi - lo) * i / N; let a = 0, b = 0; P.legs.forEach(l => { const iv = Math.max((l.iv || P.atm_iv) / 100, 0.02), gg = jG(S, l.strike, Math.max(l.T_days, 0.01) / 365, iv, l.opt, P.rf), q = l.qty * sg(l); a += gg.delta * q; b += gg.theta * q; }); xs.push(S); dl.push(a); th.push(b); }
    const L = 6, Rr = 6, Tp = 8, B = 20, X = v => L + (W - L - Rr) * (v - lo) / (hi - lo);
    const sc = (arr, y0, y1) => { const mn = Math.min(...arr, 0), mx = Math.max(...arr, 0), rg = Math.max(mx - mn, 1e-9); return v => y0 + (y1 - y0) * (1 - (v - mn) / rg); };
    const Yd = sc(dl, Tp, H - B), Yt = sc(th, Tp, H - B);
    g.strokeStyle = '#2f4a3b'; g.beginPath(); g.moveTo(L, Yd(0)); g.lineTo(W - Rr, Yd(0)); g.stroke();
    const ln = (arr, Y, col) => { g.strokeStyle = col; g.lineWidth = 2; g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(xs[i]), Y(v)) : g.moveTo(X(xs[i]), Y(v))); g.stroke(); };
    ln(dl, Yd, '#26c281'); ln(th, Yt, '#f1c40f');
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(P.spot), Tp); g.lineTo(X(P.spot), H - B); g.stroke(); g.setLineDash([]);
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center'; for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4; g.fillText(Math.round(v), X(v), H - 6); }
  }, 0);
  if(P.recordedEntry)return;
  const sk = h('div'); box.append(sk);
  box.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('button', {class: 'btn s', on: {click: async () => {
    const r = await api('/api/sell/chain', {date: P.date, time: P.time || '09:20'}); sk.innerHTML = '';
    if(!r.error&&r.expiry!==P.expiry){sk.textContent='IV skew unavailable for the selected expiry; no other expiry substituted.';return;}
    if (r.error) { sk.append(h('div', {class: 'warn'}, r.error)); return; }
    sk.append(h('h3', {}, '📈 IV স্কিউ — ' + r.time + ' · স্পট ' + Math.round(r.spot) + ' · এক্সপায়ারি ' + r.expiry));
    const c2 = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); sk.append(c2);
    const W = c2.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); c2.width = W * dpr; c2.height = H * dpr; const g = c2.getContext('2d'); g.scale(dpr, dpr);
    const rows = r.rows.filter(x => x.iv != null), ks = rows.map(x => x.strike), k0 = Math.min(...ks), k1 = Math.max(...ks), iv0 = Math.min(...rows.map(x => x.iv)), iv1 = Math.max(...rows.map(x => x.iv));
    const X = v => 36 + (W - 44) * (v - k0) / Math.max(k1 - k0, 1), Y = v => 10 + (H - 32) * (1 - (v - iv0) / Math.max(iv1 - iv0, 0.01));
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'right'; [iv0, (iv0 + iv1) / 2, iv1].forEach(v => g.fillText(v.toFixed(1) + '%', 32, Y(v) + 3));
    g.textAlign = 'center'; for (let k = 0; k <= 4; k++) { const v = k0 + (k1 - k0) * k / 4; g.fillText(Math.round(v), X(v), H - 6); }
    [['CE', '#26c281'], ['PE', '#ff5d5d']].forEach(([t, col]) => { g.strokeStyle = col; g.lineWidth = 2; g.beginPath(); let f = true; rows.filter(x => x.opt === t).forEach(x => { f ? g.moveTo(X(x.strike), Y(x.iv)) : g.lineTo(X(x.strike), Y(x.iv)); f = false; }); g.stroke(); g.fillStyle = col; g.textAlign = 'left'; g.fillText(t, t === 'CE' ? 44 : 70, 14); });
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(r.spot), 8); g.lineTo(X(r.spot), H - 20); g.stroke(); g.setLineDash([]);
    sk.append(h('div', {class: 'note'}, 'স্ট্রাইকওয়ার্ক Black-Scholes IV (সবুজ CE, লাল PE; ড্যাশ = স্পট)। ডেটাবেসে OI নেই বলে Strike-wise OI চার্ট সম্ভব নয়।'));
  }}}, '📈 IV স্কিউ দেখুন'))));
}

/* ---------- উন্নত অ্যানালিটিক্স ও চার্ট ---------- */
function heatCell(v, mx) {
  const a = Math.min(1, Math.abs(v) / (mx || 1)) * 0.75;
  return '<td style="background:' + (v >= 0 ? 'rgba(38,194,129,' : 'rgba(255,93,93,') + a.toFixed(2) + ');text-align:center;font-size:10.5px;padding:3px 2px">' + (v === 0 ? '' : (Math.abs(v) >= 1000 ? (v / 1000).toFixed(1) + 'k' : Math.round(v))) + '</td>';
}
let SCAT_REDRAW = null;
function drawAdv(root, V) {
  root.append(h('h3', {}, '📐 রিস্ক-অ্যাডজাস্টেড মেট্রিক্স'));
  root.append(tbl(['মেট্রিক', 'মান', 'মানে'], [
    ['Sharpe (দৈনিক P&L, ×√252)', f2(V.sharpe), '১+ ভালো, ২+ খুব ভালো'],
    ['Sortino', f2(V.sortino), 'শুধু লসের ওঠানামা ধরে'],
    ['Calmar (বার্ষিক নেট ÷ Max DD)', f2(V.calmar), '১+ গ্রহণযোগ্য'],
    ['SQN', f2(V.sqn), '২+ ভালো, ৩+ খুব ভালো (১০০+ ট্রেডে অর্থপূর্ণ)'],
    ['E-ratio (গড় MFE ÷ গড় MAE)', f2(V.eratio), '১-এর বেশি = এন্ট্রিতে সামান্য ধার আছে'],
    ['বার্ষিক নেট (আনুমানিক)', pn(V.ann_net) + ' (' + V.ann_pct.toFixed(0) + '% মূলধনের)', V.days + ' ট্রেডিং-দিনের ভিত্তিতে'],
    ['সবচেয়ে লম্বা আন্ডারওয়াটার', V.uw_max + ' দিন', 'এখন: ' + V.uw_now + ' দিন'],
    ['গড় বিনিয়োগ প্রতি ট্রেড (প্রিমিয়াম)', inr(V.avg_deployed), 'বিনিয়োগের ওপর ROI: ' + V.roi_deployed.toFixed(1) + '%'],
    ['লাভজনক দিন (ট্রেড হওয়া দিনের)', V.daily_win.toFixed(0) + '%', '']]));
  const R = V.regime || {}, keys = Object.keys(R);
  if (keys.length) {
    root.append(h('h3', {}, '🌦 মার্কেট রেজিম অনুযায়ী (সিগন্যালের সময়ের মান)'));
    keys.forEach(k => root.append(tbl(['রেজিম', 'ট্রেড', 'Win%', 'নেট ₹', 'PF', 'গড়/ট্রেড'], R[k].map(r => [r.k, r.n, r.win.toFixed(0) + '%', pn(r.net), f2(r.pf), pn(r.exp)]))));
    root.append(h('div', {class: 'note'}, 'কোন রেজিমে নেট ঋণাত্মক হলে সেখানে এন্ট্রি ফিল্টার (যেমন ADX শর্ত) যোগ করার কথা ভাবুন — AI v2-র ফিল্টার মাইনিং এটা যাচাই করে দেখে।'));
  }
  if (V.sync) {
    root.append(h('h3', {}, '📈 ইকুইটি + আন্ডারওয়াটার DD + স্পট বেঞ্চমার্ক'));
    const c3 = h('canvas', {style: 'width:100%;height:260px;background:#10151d;border-radius:10px'}); root.append(c3);
    root.append(h('div', {class: 'note'}, 'সবুজ = আপনার ইকুইটি; ধূসর = স্পট ইনডেক্স (একই মূলধনে বাই-অ্যান্ড-হোল্ড); নিচের লাল অংশ = ডড্রডাউন (শিখর থেকে কত নিচে)।'));
    setTimeout(() => {
      const W = c3.clientWidth || 340, H = 260, dpr = Math.min(window.devicePixelRatio || 1, 2); c3.width = W * dpr; c3.height = H * dpr; const g = c3.getContext('2d'); g.scale(dpr, dpr);
      const Y1 = V.sync, n = Y1.eq.length, L = 8, R = 8, top = 8, split = H * 0.68, bot = H - 14;
      const a1 = Y1.eq.concat(Y1.spot, [0]), mx = Math.max(...a1), mn = Math.min(...a1), dm = Math.min(...Y1.dd, -1);
      const X = i => L + (W - L - R) * i / Math.max(n - 1, 1), Ya = v => top + (split - top - 6) * (1 - (v - mn) / Math.max(mx - mn, 1)), Yb = v => split + 8 + (bot - split - 8) * (v / dm);
      g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(L, Ya(0)); g.lineTo(W - R, Ya(0)); g.stroke();
      const ln = (arr, col, f, w) => { g.strokeStyle = col; g.lineWidth = w; g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(i), f(v)) : g.moveTo(X(i), f(v))); g.stroke(); };
      ln(Y1.spot, '#8b96a8', Ya, 1.2); ln(Y1.eq, '#26c281', Ya, 2);
      g.fillStyle = 'rgba(255,93,93,.35)'; g.beginPath(); g.moveTo(X(0), Yb(0)); Y1.dd.forEach((v, i) => g.lineTo(X(i), Yb(v))); g.lineTo(X(n - 1), Yb(0)); g.closePath(); g.fill();
      g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'left'; g.fillText(Y1.dates[0], L, H - 2); g.textAlign = 'right'; g.fillText(Y1.dates[n - 1], W - R, H - 2);
      g.textAlign = 'left'; g.fillText(Math.round(mx).toLocaleString('en-IN'), L + 2, top + 8); g.fillText(Math.round(dm).toLocaleString('en-IN'), L + 2, bot - 2);
    }, 0);
  }
  if (V.top_dd && V.top_dd.length) {
    root.append(h('h3', {}, '🕳 টপ-৫ ড্রডাউন পিরিয়ড ও স্থবিরতা'));
    root.append(tbl(['শুরু', 'তলা', 'পুনরুদ্ধার', 'DD ₹', 'দিন'], V.top_dd.map(d => [d.from, d.trough, d.to || 'এখনও হয়নি', pn(d.dd), d.days])));
    root.append(h('div', {class: 'note'}, 'ইকুইটি নতুন শিখর না ছুঁয়ে সর্বোচ্চ ' + V.stagnation_days + ' ক্যালেন্ডার দিন কেটেছে — এই ধৈর্য আপনার আছে কি না আগে ভেবে নিন।'));
  }
  if (V.eratio_decay && V.eratio_decay.length) {
    root.append(h('h3', {}, '⏱ টাইম-ডিকে E-Ratio (এন্ট্রির পর গড় MFE ÷ MAE)'));
    root.append(tbl(['এন্ট্রির পর', 'ট্রেড', 'গড় MFE %', 'গড় MAE %', 'E-ratio'], V.eratio_decay.map(e => [e.min + ' মিনিট', e.n, e.mfe.toFixed(1), e.mae.toFixed(1), '<b>' + e.ratio.toFixed(2) + '</b>'])));
    root.append(h('div', {class: 'note'}, 'প্রিমিয়ামের শতাংশে। ১-এর বেশি এবং সময়ের সাথে বাড়লে এন্ট্রি-সিগন্যালে সত্যিকারের এজ আছে; কোন মিনিটে ratio সর্বোচ্চ সেটাই আদর্শ টাইম-স্টপের ইঙ্গিত।'));
  }
  /* MAE/MFE স্ক্যাটার */
  root.append(h('h3', {}, '🎯 MAE বনাম MFE (প্রতি ট্রেড)'));
  const cv = h('canvas', {style: 'width:100%;height:230px;background:#10151d;border-radius:10px'});
  root.append(cv);
  root.append(h('div', {class: 'note'}, 'অনুভূমিক = সর্বোচ্চ উল্টো যাওয়া (MAE %), উল্লম্ব = সর্বোচ্চ ফেভারে যাওয়া (MFE %)। সবুজ = জেতা, লাল = হারা। লাল বিন্দু বাঁ-নিচে জমলে SL আরও টাইট করা যায়; সবুজ ডানে ছড়ালে SL ঢিলে রাখা দরকার।'));
  const draw = () => {
    if (!cv.isConnected || !cv.clientWidth) return;
    const W = cv.clientWidth || 340, H = 230, dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    let slv = null, tpv = null;
    try { const cs = (JSON.parse(LASTRUN || JSON.stringify(S)).cases || []).filter(c => c.on); const c = cs[0]; if (c && !(c.legs && c.legs.length > 1)) { if (c.sl && c.sl.mode === 'pct') slv = +c.sl.val; if (c.tp && c.tp.mode === 'pct') tpv = +c.tp.val; } } catch (e) {}
    const P = V.scatter, mx = Math.max(10, slv || 0, ...P.map(p => p[0])) * 1.05, my = Math.max(10, tpv || 0, ...P.map(p => p[1])) * 1.05, L = 34, B = 20;
    g.strokeStyle = '#1c2431'; g.fillStyle = '#7d889b'; g.font = '10px sans-serif';
    for (let i = 0; i <= 4; i++) {
      const x = L + (W - L - 6) * i / 4, y = 6 + (H - B - 6) * (1 - i / 4);
      g.beginPath(); g.moveTo(x, 6); g.lineTo(x, H - B); g.stroke(); g.beginPath(); g.moveTo(L, y); g.lineTo(W - 6, y); g.stroke();
      g.textAlign = 'center'; g.fillText((mx * i / 4).toFixed(0), x, H - 6); g.textAlign = 'right'; g.fillText((my * i / 4).toFixed(0), L - 3, y + 3);
    }
    const XX = v => L + v / mx * (W - L - 6), YY = v => 6 + (H - B - 6) * (1 - v / my);
    P.forEach(p => { g.fillStyle = p[2] ? 'rgba(38,194,129,.55)' : 'rgba(255,93,93,.55)'; g.beginPath(); g.arc(XX(p[0]), YY(p[1]), 2.6, 0, 6.3); g.fill(); });
    g.setLineDash([5, 3]); g.lineWidth = 1.3; g.font = 'bold 10px sans-serif';
    if (slv) { g.strokeStyle = '#ff5d5d'; g.beginPath(); g.moveTo(XX(slv), 6); g.lineTo(XX(slv), H - B); g.stroke(); g.fillStyle = '#ff5d5d'; g.textAlign = 'left'; g.fillText('SL ' + slv + '%', XX(slv) + 3, 16); }
    if (tpv) { g.strokeStyle = '#26c281'; g.beginPath(); g.moveTo(L, YY(tpv)); g.lineTo(W - 6, YY(tpv)); g.stroke(); g.fillStyle = '#26c281'; g.textAlign = 'right'; g.fillText('TP ' + tpv + '%', W - 8, YY(tpv) - 3); }
    g.setLineDash([]);
  };
  SCAT_REDRAW = draw; setTimeout(draw, 0);
  /* হিটম্যাপ: দিন × সময় */
  const slots = [...new Set(V.heat_slot.map(x => x.slot))].sort(), dows = ['সোম', 'মঙ্গল', 'বুধ', 'বৃহ', 'শুক্র'];
  const hm = {}; let m1 = 1; V.heat_slot.forEach(x => { hm[x.dow + x.slot] = x.net; m1 = Math.max(m1, Math.abs(x.net)); });
  root.append(h('h3', {}, '🔥 হিটম্যাপ: সময়-স্লট × সপ্তাহের দিন (নেট ₹)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + dows.map(d => '<th>' + d + '</th>').join('') + '</tr>' + slots.map(sl => '<tr><th>' + sl + '</th>' + dows.map(d => heatCell(hm[d + sl] || 0, m1)).join('') + '</tr>').join('') + '</table>'}));
  /* হিটম্যাপ: বছর × মাস */
  const ys = [...new Set(V.heat_month.map(x => x.y))], hmm = {}; let m2 = 1; V.heat_month.forEach(x => { hmm[x.y + '-' + x.m] = x.net; m2 = Math.max(m2, Math.abs(x.net)); });
  const MN = ['জানু', 'ফেব্রু', 'মার্চ', 'এপ্রি', 'মে', 'জুন', 'জুলা', 'আগ', 'সেপ্টে', 'অক্টো', 'নভে', 'ডিসে'];
  root.append(h('h3', {}, '📅 মাসিক হিটম্যাপ (নেট ₹)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + MN.map(m => '<th>' + m + '</th>').join('') + '</tr>' + ys.map(y => '<tr><th>' + y + '</th>' + MN.map((m, i) => hmm[y + '-' + (i + 1)] == null ? '<td></td>' : heatCell(hmm[y + '-' + (i + 1)], m2)).join('') + '</tr>').join('') + '</table>'}));
  /* স্ট্রেস টেস্ট */
  const box = h('div');
  root.append(h('h3', {}, '🧪 স্লিপেজ / খরচ স্ট্রেস টেস্ট'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('button', {class: 'btn p', on: {click: async () => {
    const r = await runJob({kind: 'stress', settings: S}, 'স্ট্রেস টেস্ট');
    if (r) { box.innerHTML = ''; box.append(tbl(['পরিস্থিতি', 'ট্রেড', 'নেট ₹', 'PF', 'Win%', 'Max DD'], r.rows.map(x => [x.k, x.n, pn(x.net), f2(x.pf), x.win.toFixed(0) + '%', inr(x.dd)]))); box.append(h('div', {class: 'note'}, 'স্লিপেজ ×৩-এও নেট ধনাত্মক থাকলে স্ট্র্যাটেজি বাস্তবে (খারাপ ফিলে) টিকবে বলে আশা করা যায়; ×২-এই ঋণাত্মক হলে এজ খুব পাতলা।')); }
  }}}, '▶ স্ট্রেস টেস্ট চালান'), h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'আসল ইঞ্জিনে ৬ বার চালায় (স্লিপেজ ২×/৩×, ব্রোকারেজ ১.৫×, +১/+২ ক্যান্ডেল দেরিতে এন্ট্রি)।'))));
  root.append(box);
}

function hbars(root, labels, vals, title) {
  const mx = Math.max(1, ...vals.map(Math.abs));
  root.append(h('div', {class: 'note', style: 'margin-bottom:2px'}, title));
  root.append(h('div', {style: 'background:#10151d;border-radius:10px;padding:8px 10px', html: labels.map((l, i) => {
    const w = Math.abs(vals[i]) / mx * 46, pos = vals[i] >= 0;
    return '<div style="font-size:11px;color:#9aa6b8;margin-top:5px">' + String(l).replace(/</g, '&lt;') + ' <b style="color:' + (pos ? '#ff5d5d' : '#26c281') + '">' + (vals[i] >= 0 ? '+' : '−') + '₹' + Math.abs(Math.round(vals[i])).toLocaleString('en-IN') + '</b></div>' +
      '<div style="position:relative;height:9px"><div style="position:absolute;left:50%;top:0;bottom:0;width:1px;background:#4d5a70"></div><div style="position:absolute;top:1px;height:7px;border-radius:3px;background:' + (pos ? '#ff5d5d' : '#26c281') + ';' + (pos ? 'left:50%;' : 'right:50%;') + 'width:' + w.toFixed(1) + '%"></div></div>';
  }).join('')}));
}

function drawHealth(root, A) {
  const H = A.health, col = H.score >= 75 ? '#26c281' : H.score >= 60 ? '#f1c40f' : H.score >= 45 ? '#e5894f' : '#ff5d5d';
  root.append(h('h3', {}, '🏥 Quant Health Scorecard (Balanced সাজেশনের)'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html:
    '<div style="display:flex;align-items:center;gap:14px"><div style="font-size:38px;font-weight:700;color:' + col + '">' + H.score + '</div><div><b>গ্রেড ' + H.grade + '</b> / ১০০<div class="note" style="margin:0">ঐতিহাসিক বিশ্লেষণ; লাইভ লাভের নিশ্চয়তা নয়</div></div></div>' +
    H.parts.map(p => '<div style="margin-top:7px;font-size:11.5px">' + p.k + ' <span style="color:#8b96a8">(ওজন ' + p.w + '%)</span> <b>' + p.v + '</b><div style="height:6px;border-radius:3px;background:#1c2431"><div style="height:6px;border-radius:3px;width:' + p.v + '%;background:' + (p.v >= 70 ? '#26c281' : p.v >= 45 ? '#f1c40f' : '#ff5d5d') + '"></div></div></div>').join('')}))));
}
function drawAI2(root, A) {
  const sg = v => (v > 0 ? '+' : '') + inr(v).replace('₹', '₹');
  const pc = v => '<span class="' + (v >= 0 ? 'pos' : 'neg') + '">' + (v >= 0 ? '+' : '−') + '₹' + Math.abs(Math.round(v)).toLocaleString('en-IN') + '</span>';
  const V = A.validation, lv = {pass: '✅ টেকসই', keep: '👌 বদল দরকার নেই', warn: '⚠️ সতর্কতা', fail: '❌ যাচাইয়ে টেকেনি'}[V.level] || V.level;
  root.append(h('h3', {}, '🔬 Advisor v3 — ' + A.case + ' (' + A.n_base + ' ট্রেড, ' + A.K + ' সময়-ভাগ, ' + A.runs + ' রান, ' + A.secs.toFixed(0) + 's)'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: '<b>' + lv + '</b><br>' + V.msgs.map(m => '• ' + m).join('<br>')}))));
  const row = (n, x) => [n, x.all.n, pc(x.all.net), x.all.pf.toFixed(2), pc(x.train.net), pc(x.test.net), (x.seg_pos * 100).toFixed(0) + '%'];
  const fmtV = v => v === null || v === undefined ? 'নেই' : Array.isArray(v) ? (v[0] === 'rr' ? 'RR ' + v[1] : v[0] === 'pct' ? 'ট্রেইল ' + v[1] + '% (চালু ' + v[2] + '%)' : v[0] === 'step' ? 'স্টেপ ' + v[1] + '% → ' + v[2] + '%' : v.join(', ')) : (typeof v === 'boolean' ? (v ? 'চালু' : 'বন্ধ') : String(v));
  if (A.health) drawHealth(root, A);
  if (A.diagnosis) { root.append(h('h3', {}, '🩺 Quant Doctor — বর্তমান সেটিংয়ের ডায়াগনসিস'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: A.diagnosis.map(d => '<div style="margin:7px 0"><b>' + ({good: '🟢', warn: '🟡', bad: '🔴'}[d.flag]) + ' ' + d.k + ':</b> ' + d.val + '<div class="note" style="margin:2px 0 0">' + d.txt + '</div></div>').join('')})))); }
  root.append(h('h3', {}, 'আগে বনাম পরে'));
  root.append(tbl(['', 'ট্রেড', 'নেট', 'PF', 'TRAIN', 'TEST', 'লাভজনক সময়-ভাগ'], [row('বর্তমান', A.base)].concat((A.profiles || []).map(p => row(p.label, p.pack)))));
  if (A.leakage_note) root.append(h('div', {class: 'note'}, '🔒 ' + A.leakage_note));
  if (A.profiles) { root.append(h('h3', {}, '৩ প্রোফাইল (Pareto)'));
    A.profiles.forEach(p => { root.append(h('div', {class: 'card'}, h('div', {class: 'body'},
      h('div', {style: 'flex:1 1 100%', html: '<b>' + p.label + '</b><br><span class="note">TRAIN ' + pc(p.pack.train.net) + ' · TEST ' + pc(p.pack.test.net) + ' · PF ' + p.pack.all.pf.toFixed(2) + ' · Max DD ₹' + Math.abs(Math.round(p.pack.all.dd)).toLocaleString('en-IN') + '</span>' +
        (p.changes.length ? '<table style="margin-top:6px"><tr><th>প্যারামিটার</th><th>এখন</th><th>সাজেশন</th></tr>' + p.changes.map(c => '<tr><td>' + c.label + '</td><td>' + fmtV(c.from) + '</td><td><b>' + fmtV(c.to) + '</b></td></tr>').join('') + '</table>' : '<div class="note">কোনো পরিবর্তন নেই</div>')}),
      p.changes.length ? h('button', {class: 'btn ' + (p.key === 'bal' ? 'p' : 's'), on: {click: () => { if (!confirm(p.label + ' Strategy ট্যাবে বসানো হবে। এগিয়ে যাবেন?')) return; p.apply.forEach(x => setp(x.path, x.value)); renderBuild(); showTab('build'); $('#status').textContent = '✓ ' + p.label + ' প্রয়োগ হয়েছে — Run দিয়ে দেখুন'; }}}, '✔ এটা প্রয়োগ করুন') : h('span'))));
    }); }
  if (A.perturb && A.perturb.runs) { const P = A.perturb, vd = {rock: '🪨 Rock-Solid', ok: '🟡 মোটামুটি স্থিতিশীল', fragile: '⚠️ ভঙ্গুর / ওভারফিট সন্দেহ'}[P.verdict];
    root.append(h('h3', {}, '🧪 Parameter Perturbation Acid Test (Balanced)'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: '<b>' + vd + '</b><br>' + P.params + 'টি সংখ্যা ±১০–১৫% নেড়ে ' + P.runs + ' বার চালানো: <b>' + P.profitable_pct.toFixed(0) + '%</b> রান লাভে, <b>' + P.keep50_pct.toFixed(0) + '%</b> রানে মূল নেটের অর্ধেকের বেশি টিকেছে। মধ্যম ' + pn(P.median) + ', সবচেয়ে খারাপ ' + pn(P.worst) + '।'})))); }
  if (A.ablation.length) {
    root.append(h('h3', {}, 'রুল অ্যাব্লেশন — শর্তটি বন্ধ করলে কী হয়'));
    root.append(tbl(['শর্ত', 'ট্রেড', 'নেট Δ', 'TRAIN Δ', 'TEST Δ', 'PF'], A.ablation.map(a => [a.rule, a.n, pc(a.d_net), pc(a.d_train), pc(a.d_test), a.pf.toFixed(2)])));
    hbars(root, A.ablation.map(a => a.rule), A.ablation.map(a => a.d_net), 'শর্ত বন্ধ করলে নেট বদল (বাঁয়ে = শর্তটি লাভ বাড়াচ্ছে, ডানে = ক্ষতিকর)');
    root.append(h('div', {class: 'note'}, 'Δ ঋণাত্মক = শর্তটি লাভ বাড়াচ্ছে (রাখুন); Δ ধনাত্মক = শর্ত বন্ধ করলে ভালো হতো (শর্তটি ক্ষতিকর/অকেজো হতে পারে)।'));
  }
  if (A.ablation_exit && A.ablation_exit.length) {
    root.append(h('h3', {}, 'এক্সিট-রুল অ্যাব্লেশন — সিগন্যাল-এক্সিট বন্ধ করে শুধু SL/TP/ট্রেইল রাখলে'));
    root.append(tbl(['এক্সিট শর্ত', 'ট্রেড', 'নেট Δ', 'TRAIN Δ', 'TEST Δ', 'PF (আগে→পরে)', 'রায়'], A.ablation_exit.map(a => [a.rule, a.n, pc(a.d_net), pc(a.d_train), pc(a.d_test), a.pf_base.toFixed(2) + ' → ' + a.pf.toFixed(2), a.pick ? '✔ বন্ধ রাখা ভালো (TRAIN-এ)' : 'রাখুন'])));
  }
  if (A.filters.length) {
    root.append(h('h3', {}, 'ফিল্টার মাইনিং (আসল ইঞ্জিনে যাচাই)'));
    root.append(tbl(['অতিরিক্ত শর্ত', 'ট্রেড', 'TRAIN Δ', 'TEST Δ', 'রায়'], A.filters.map(f => [f.rule, f.n, pc(f.d_train), pc(f.d_test), f.chosen ? '✔ নির্বাচিত' : (f.ok ? '✓ ভালো' : '✗')])));
  }
  if (A.curves) {
    root.append(h('h3', {}, '📊 বর্তমান বনাম সাজেশন — ইকুইটি (সময় অনুযায়ী)'));
    const c1 = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); root.append(c1);
    root.append(h('div', {class: 'note'}, 'ধূসর = বর্তমান সেটিং, সবুজ = সাজেশন (এক্সিট + ফিল্টার)। হলুদ খাড়া রেখার ডানদিক = TEST (বাছাইয়ে অদেখা অংশ) — সবুজ রেখা ডানদিকেও ওপরে থাকলেই ভরসা।'));
    setTimeout(() => {
      const C = A.curves, W = c1.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); c1.width = W * dpr; c1.height = H * dpr; const g = c1.getContext('2d'); g.scale(dpr, dpr);
      const n = C.dates.length, all = C.base.concat(C.final, [0]), mx = Math.max(...all), mn = Math.min(...all), L = 8, R = 8, T = 8, B = 16;
      const X = i => L + (W - L - R) * i / Math.max(n - 1, 1), Y = v => T + (H - T - B) * (1 - (v - mn) / Math.max(mx - mn, 1));
      g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
      const ln = (arr, col, w) => { g.strokeStyle = col; g.lineWidth = w; g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); };
      ln(C.base, '#8b96a8', 1.5); ln(C.final, '#26c281', 2.2);
      if (C.split) { const k = C.dates.findIndex(d => d >= C.split); if (k > 0) { g.strokeStyle = '#f1c40f'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(X(k), T); g.lineTo(X(k), H - B); g.stroke(); g.setLineDash([]); } }
      g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'left'; g.fillText(C.dates[0], L, H - 3); g.textAlign = 'right'; g.fillText(C.dates[n - 1], W - R, H - 3);
    }, 0);
  }
  if (A.mc && A.mc.final) {
    const M = A.mc.final, Mb = A.mc.base;
    root.append(h('h3', {}, '🌫 Monte Carlo ফ্যান (সাজেশন, ' + M.n + ' ট্রেডের ক্রম ওলট-পালট × ৫০০)'));
    const c2 = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); root.append(c2);
    setTimeout(() => {
      const W = c2.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); c2.width = W * dpr; c2.height = H * dpr; const g = c2.getContext('2d'); g.scale(dpr, dpr);
      const n = M.p50.length, all = M.p5.concat(M.p95, [0]), mx = Math.max(...all), mn = Math.min(...all), L = 8, R = 8, T = 8, B = 8;
      const X = i => L + (W - L - R) * i / Math.max(n - 1, 1), Y = v => T + (H - T - B) * (1 - (v - mn) / Math.max(mx - mn, 1));
      const band = (a, b, col) => { g.fillStyle = col; g.beginPath(); a.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); for (let i = n - 1; i >= 0; i--) g.lineTo(X(i), Y(b[i])); g.closePath(); g.fill(); };
      band(M.p95, M.p5, 'rgba(38,194,129,.16)'); band(M.p75, M.p25, 'rgba(38,194,129,.30)');
      g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
      g.strokeStyle = '#26c281'; g.lineWidth = 2; g.beginPath(); M.p50.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
      g.strokeStyle = '#ff5d5d'; g.lineWidth = 1; g.setLineDash([3, 3]); g.beginPath(); M.p5.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); g.setLineDash([]);
    }, 0);
    root.append(tbl(['', 'বর্তমান', 'সাজেশন'], [['শেষে নেট — খারাপ ৫% (P5)', pn(Mb ? Mb.end_p5 : 0), pn(M.end_p5)], ['শেষে নেট — মধ্যম (P50)', pn(Mb ? Mb.end_p50 : 0), pn(M.end_p50)], ['শেষে নেট — ভালো ৫% (P95)', pn(Mb ? Mb.end_p95 : 0), pn(M.end_p95)],
      ['Max DD — মধ্যম', inr(Mb ? Mb.dd_p50 : 0), inr(M.dd_p50)], ['Max DD — খারাপ ৫%', inr(Mb ? Mb.dd_p95 : 0), inr(M.dd_p95)], ['লাভে শেষ হওয়ার সম্ভাবনা', (Mb ? Mb.p_profit.toFixed(0) : '–') + '%', M.p_profit.toFixed(0) + '%'], ['মূলধনের ৫০% হারানোর সম্ভাবনা', (Mb ? Mb.p_ruin.toFixed(1) : '–') + '%', M.p_ruin.toFixed(1) + '%']]));
    root.append(h('div', {class: 'note'}, 'সবুজ ছায়া: ৫০% ও ৯০% সম্ভাব্য পরিসর; লাল ড্যাশ = খারাপ ৫% পথ। এটা ঐতিহাসিক ট্রেড থেকে নমুনা নেওয়া, ভবিষ্যৎ-নিশ্চয়তা নয়।'));
  }
  if (A.ablation && A.ablation.length) {
    root.append(h('h3', {}, '📊 Rule Ablation বার চার্ট (শর্ত বন্ধ করলে নেট কত বদলায়)'));
    const mxA = Math.max(...A.ablation.map(a => Math.abs(a.d_net)), 1);
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: A.ablation.map(a => '<div style="margin:5px 0"><div style="font-size:11.5px">' + a.rule + ' <b class="' + (a.d_net <= 0 ? 'pos' : 'neg') + '">' + (a.d_net <= 0 ? 'কাজের শর্ত' : 'ক্ষতিকর হতে পারে') + '</b></div><div style="height:12px;border-radius:6px;background:#1a2230;position:relative"><div style="position:absolute;top:0;height:12px;border-radius:6px;width:' + (Math.abs(a.d_net) / mxA * 48) + '%;' + (a.d_net >= 0 ? 'left:50%;background:#ff5d5d' : 'right:50%;background:#26c281') + '"></div></div></div>').join('')}))));
  }
  if (A.ind_search && A.ind_search.length) {
    root.append(h('h3', {}, 'ইন্ডিকেটর ও থ্রেশহোল্ড সার্চ'));
    root.append(tbl(['প্যারামিটার', 'এখন', 'চেষ্টা', 'TRAIN Δ', 'TEST Δ', 'রায়'], A.ind_search.map(r => [r.param.replace('cases.', 'কেস.').replace('.entry.', '.শর্ত.'), r.from, r.to, pc(r.d_train), pc(r.d_test), r.chosen ? '✔ নির্বাচিত' : (r.ok ? (r.plateau === false ? '✗ স্পাইক (প্ল্যাটো নেই)' : '✓') : '✗')])));
    root.append(h('div', {class: 'note'}, 'প্রতিটি মান আসল ইঞ্জিনে চলেছে; নির্বাচনের আগে দুই পাশের প্রতিবেশী মানও ≥৮৫% স্কোর রাখতে হয় — একক চূড়া (স্পাইক) বাদ।'));
  }
  const W = A.wfo;
  root.append(h('h3', {}, 'রোলিং Walk-Forward (অদেখা সময়ে পরীক্ষা)'));
  root.append(tbl(['ট্রেন', 'টেস্ট', 'OOS নেট (টিউন)', 'OOS নেট (বর্তমান)', 'ট্রেড'], W.windows.map(w => [w.train, w.test, pc(w.net_oos), pc(w.net_base), w.n_oos])));
  root.append(h('div', {class: 'note', html: 'মোট OOS: <b>' + pc(W.oos.net) + '</b> (PF ' + W.oos.pf.toFixed(2) + ') বনাম বর্তমান <b>' + pc(W.base.net) + '</b> | WFE ' + (W.wfe * 100).toFixed(0) + '%'}));
  (A.warnings || []).forEach(w => root.append(h('div', {class: 'note'}, '⚠ ' + w)));
}

let AIR2 = null;
let AIR = null, AIOPT = {mode: 'full', case: 0, reqs: []};
function renderAI() {
  const root = $('#t-ai'); root.innerHTML = '';
  root.append(h('div', {class: 'h2'}, '🧠 AI Advisor'));
  root.append(h('div', {class: 'note'}, 'আপনার বর্তমান স্ট্র্যাটেজি নিয়ে একে একে SL, টার্গেট, ট্রেইলিং, ব্রেকইভেন, T1/T2, স্ট্রাইক, টাইম-স্টপ, এন্ট্রি-সময় ও ট্রেড-সংখ্যার প্রতিটি মান আসল ব্যাকটেস্ট ইঞ্জিনে চালিয়ে মাপে (খরচ, স্লিপেজ, ট্রেইল সব ধরে)। বাছাই হয় শুধু TRAIN অংশে; TEST অংশ আলাদা রেখে যাচাই হয়। এটা কোনো ভবিষ্যদ্বাণী নয় — পুরনো ডেটায় কোন সেটিং বেশি স্থিতিশীল ছিল তার গাণিতিক সাজেশন।'));
  const on = S.cases.map((c, i) => [i, c.name, c.on]).filter(x => x[2]);
  if (!on.length) { root.append(h('div', {class: 'note'}, 'কোনো Case চালু নেই।')); return; }
  if (!on.some(x => x[0] === AIOPT.case)) AIOPT.case = on[0][0];
  advV4Card(root);
  const cs = h('select'); on.forEach(([i, n]) => cs.append(h('option', {value: i}, n))); cs.value = AIOPT.case; cs.addEventListener('change', () => AIOPT.case = parseInt(cs.value));
  const ms = h('select', {}, h('option', {value: 'quick'}, 'দ্রুত (SL, টার্গেট, ট্রেইল, স্ট্রাইক)'), h('option', {value: 'full'}, 'পূর্ণ (T1/T2, সময়, ট্রেড-সংখ্যা সহ)'));
  ms.value = AIOPT.mode; ms.addEventListener('change', () => AIOPT.mode = ms.value);
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, F('কোন Case', cs), F('মোড', ms),
    h('button', {class: 'btn g', style: 'align-self:flex-end', on: {click: async () => {
      const r = await runJob({kind: 'advise', settings: S, opts: {mode: AIOPT.mode, case: AIOPT.case, req: AIOPT.reqs.map(x => x.text).join('\n')}}, 'AI বিশ্লেষণ');
      if (r) { AIR = r; renderAI(); }
    }}}, '🧠 বিশ্লেষণ চালান'),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'সময় লাগে: প্রায় ৪০–১৭০টি পূর্ণ ব্যাকটেস্ট। ফোনে কয়েক মিনিট হতে পারে; ডেটা বেশি হলে আগে Data ট্যাবে তারিখ-সীমা ছোট করুন।'))));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'},
    h('button', {class: 'btn p', on: {click: async () => {
      const r = await runJob({kind: 'advise2', settings: S, opts: {case: AIOPT.case}}, 'AI v2 গভীর বিশ্লেষণ');
      if (r) { AIR2 = r; renderAI(); }
    }}}, '🔬 গভীর বিশ্লেষণ (Advisor v3)'),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'রুল অ্যাব্লেশন (কোন এন্ট্রি-শর্ত আসলে কাজ করছে), ফিল্টার মাইনিং, স্মার্ট সার্চ ও রোলিং Walk-Forward। কমপক্ষে ~৫০ ট্রেড দরকার।'))));
  if (AIR2) drawAI2(root, AIR2);
  /* ---- LLM কো-পাইলট (ঐচ্ছিক) ---- */
  const lk = {value: ''}, lm = {value: ''};   /* Key/মডেল এখন প্রোফাইল হাব থেকে */
  const prov = profStrip();
  const li = h('textarea', {rows: 2, placeholder: 'আইডিয়া লিখুন, বা চার্ট দেখতে লিখুন: /chart BN 5 — যেমন: "১৫ মিনিটের ORB ব্রেকআউটে ADX ২০-র ওপরে হলে CE কিনব"', style: 'width:100%;flex:1 1 100%;background:#0b130f;color:inherit;border:1px solid var(--line);border-radius:10px;padding:8px;font:inherit'});
  const lo = h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'});
  root.append(h('div', {class: 'h2'}, '🤖 LLM কো-পাইলট (ঐচ্ছিক)'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, prov, li,
    h('button', {class: 'btn p', on: {click: async () => { lo.textContent = 'ভাবছে…'; const cc = chartCmd(li.value); if (cc) { lo.textContent = ''; lo.after(cc); return; } const r = await api('/api/copilot', {mode: 'idea', text: li.value, key: lk.value.trim(), model: lm.value.trim()}); if (r.error) { lo.textContent = '⚠ ' + r.error; return; } S.cases.push(r.case); persist(); renderBuild(); lo.textContent = '✓ নতুন Case যোগ হয়েছে: ' + r.case.name + ' — Strategy ট্যাবে দেখে নিন, তারপর Run দিন।'; }}}, '💡 আইডিয়া → Case'),
    h('button', {class: 'btn s', on: {click: async () => { if (!AIR2 && !AIR) { lo.textContent = 'আগে অ্যাডভাইজার চালান।'; return; } lo.textContent = 'ব্যাখ্যা তৈরি হচ্ছে…'; const A = AIR2 || AIR; const pl = AIR2 ? {validation: A.validation, base: A.base, final: A.final, wfo: A.wfo, changes: A.changes, ablation: A.ablation} : {validation: A.validation, changes: A.changes}; const r = await api('/api/copilot', {mode: 'explain', payload: pl, key: lk.value.trim(), model: lm.value.trim()}); lo.textContent = r.error ? '⚠ ' + r.error : r.text; lo.style.whiteSpace = 'pre-wrap'; }}}, '🗣 ফলাফল ব্যাখ্যা'),
    lo, h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'LLM কোনো গণিত করে না — শুধু আইডিয়াকে Case-এ রূপ দেয় (আমাদের ইঞ্জিন যাচাই করে) ও ফলাফল বোঝায়। Key ইন্টারনেটের মাধ্যমে Anthropic-এ যায়; না দিলে পুরো সিস্টেম আগের মতোই অফলাইনে চলে।'))));
  /* ---- অনুরোধ বাক্স ---- */
  const ta = h('textarea', {rows: 2, placeholder: 'যেমন: ড্রডাউন ৩০% কমাও  |  লাভ বাড়াও  |  ট্রেইল চাই না  |  স্ট্রাইক বদলিও না', style: 'width:100%;flex:1 1 100%;background:#0b130f;color:inherit;border:1px solid var(--line);border-radius:10px;padding:8px;font:inherit'});
  const send = async txt => {
    txt = (txt || '').trim(); if (!txt) return;
    AIOPT.reqs.push({text: txt});
    const r = await runJob({kind: 'advise', settings: S, opts: {mode: AIOPT.mode, case: AIOPT.case, last: txt, req: AIOPT.reqs.map(x => x.text).join('\n')}}, 'AI অনুরোধ');
    if (!r) { AIOPT.reqs.pop(); return; }
    const g = r.goal_rep || {};
    AIOPT.reqs[AIOPT.reqs.length - 1].sum = {dd: g.dd_change_train, ddt: g.dd_change_test, net: g.net_change_train, nett: g.net_change_test, ok: g.target_met};
    AIR = r; renderAI();
  };
  const chips = ['ড্রডাউন একটু কমাও', 'ড্রডাউন ৩০% কমাও', 'লাভ বাড়াও', 'win rate বাড়াও', 'ট্রেইল চাই না', 'স্ট্রাইক বদলিও না', 'ITM চাই না', 'ট্রেড সংখ্যা কমিও না'].map(c => h('button', {class: 'btn s', style: 'padding:4px 9px;font-size:11.5px', on: {click: () => { ta.value = (ta.value ? ta.value + ', ' : '') + c; }}}, c));
  root.append(h('div', {class: 'h2'}, '💬 অ্যাডভাইজারকে বলুন'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, ta, h('div', {style: 'display:flex;flex-wrap:wrap;gap:5px;flex:1 1 100%'}, chips),
    h('button', {class: 'btn g', on: {click: () => { const t = ta.value; ta.value = ''; send(t); }}}, '➤ পাঠান ও সাজেশন আপডেট নিন'),
    AIOPT.reqs.length ? h('button', {class: 'btn s', on: {click: () => { AIOPT.reqs = []; AIR = null; renderAI(); }}}, '✕ সব অনুরোধ মুছুন') : null,
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'আপনার লেখা কীওয়ার্ড-নিয়ম দিয়ে বোঝা হয় (বাংলা/English), তারপর আসল ব্যাকটেস্ট আবার চালিয়ে লক্ষ্য অনুযায়ী সাজেশন বদলায় — এটা ChatGPT-ধাঁচের স্বাধীন AI নয়, তাই সহজ ছোট বাক্যে লিখুন। অনুরোধগুলো জমা হয়ে একসাথে কাজ করে; একবারে একাধিক লেখা যায় (কমা দিয়ে)। যা বুঝিনি তা নিচে দেখাবে।'))));
  if (AIOPT.reqs.length) {
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: AIOPT.reqs.map((q, i) => '<div style="margin:3px 0">🗣 <b>' + (i + 1) + '.</b> ' + q.text.replace(/</g, '&lt;') + (q.sum ? ' <span class="pill">TRAIN DD ' + (q.sum.dd > 0 ? '+' : '') + (q.sum.dd || 0).toFixed(0) + '%' + (q.sum.ddt != null ? ' | TEST DD ' + (q.sum.ddt > 0 ? '+' : '') + q.sum.ddt.toFixed(0) + '%' : '') + '</span>' : '') + '</div>').join('')}))));
  }
  const A = AIR; if (!A) return;
  if (A.req && (A.req.understood.length || A.req.ignored.length)) {
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {class: 'note', style: 'flex:1 1 100%;margin:0', html:
      (A.req.understood.length ? '<b>আমি যা বুঝেছি:</b><br>' + A.req.understood.map(x => '✓ ' + x).join('<br>') : '') +
      (A.req.ignored.length ? '<br><b style="color:#f5c542">যা বুঝিনি (বাদ দিয়েছি):</b><br>' + A.req.ignored.map(x => '? ' + x.replace(/</g, '&lt;')).join('<br>') : '')}))));
  }
  const GR = A.goal_rep;
  if (GR) {
    const sg = v => v == null ? '–' : (v > 0 ? '+' : '') + v.toFixed(0) + '%';
    const cdd = v => v == null ? '–' : '<span class="' + (v <= 0 ? 'pos' : 'neg') + '">' + sg(v) + '</span>';
    const cnt = v => v == null ? '–' : '<span class="' + (v >= 0 ? 'pos' : 'neg') + '">' + sg(v) + '</span>';
    root.append(h('h3', {}, 'আপনার অনুরোধের ফল (এখনকার সেটিংসের তুলনায়)'));
    root.append(tbl(['', 'TRAIN', 'TEST (যাচাই)'], [
      ['ড্রডাউন বদল (− মানে কমেছে, ভালো)', cdd(GR.dd_change_train), cdd(GR.dd_change_test)],
      ['নেট লাভ বদল', cnt(GR.net_change_train), cnt(GR.net_change_test)]]));
    root.append(h('div', {class: 'note'}, 'Win%: ' + GR.win_from.toFixed(0) + '% → ' + GR.win_to.toFixed(0) + '% | PF: ' + f2(GR.pf_from) + ' → ' + f2(GR.pf_to) + ' | ট্রেড: ' + GR.trades_from + ' → ' + GR.trades_to + (GR.target != null ? ' | লক্ষ্য ড্রডাউন ' + inr(GR.target) + (GR.target_met ? ' ✓ পূরণ' : ' ✗ পূরণ হয়নি') : '')));
  }
  const V = A.validation, col = {pass: '#26c281', keep: '#8fb7ff', warn: '#f5c542', fail: '#ff5d5d'}[V.level] || '#8b96a8';
  const ttl = {pass: '✅ সাজেশন যাচাইয়ে টিকেছে', keep: 'ℹ️ বর্তমান সেটিং-ই ভালো', warn: '⚠️ সতর্কতাসহ সাজেশন', fail: '❌ যাচাইয়ে টেকেনি'}[V.level];
  root.append(h('div', {class: 'card', style: 'border-color:' + col}, h('div', {class: 'body'},
    h('div', {style: 'flex:1 1 100%'}, h('b', {style: 'color:' + col}, ttl), h('span', {class: 'pill'}, A.case)),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0', html: V.msgs.map(m => '• ' + m).join('<br>')}),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, A.runs + 'টি রান, ' + A.secs.toFixed(0) + ' সেকেন্ড' + (A.split_date ? ' | TRAIN/TEST ভাগ: ' + A.split_date : '')))));
  const rowsC = [];
  [['TRAIN', 'train'], ['TEST (যাচাই)', 'test'], ['সব', 'all']].forEach(([t, k]) => {
    rowsC.push(['<b>' + t + '</b> এখন', A.base[k].n, pn(A.base[k].net), f2(A.base[k].pf), inr(A.base[k].dd), A.base[k].win.toFixed(0) + '%']);
    rowsC.push(['<b>' + t + '</b> সাজেশন', A.final[k].n, pn(A.final[k].net), f2(A.final[k].pf), inr(A.final[k].dd), A.final[k].win.toFixed(0) + '%']);
  });
  root.append(h('h3', {}, 'আগে বনাম পরে'));
  root.append(tbl(['', 'ট্রেড', 'নেট ₹', 'PF', 'সর্বোচ্চ DD', 'Win%'], rowsC));
  if (A.changes.length) {
    root.append(h('h3', {}, 'সাজেশন'));
    root.append(tbl(['প্যারামিটার', 'এখন', 'সাজেশন', 'TRAIN Δ', 'TEST Δ', 'স্থিতিশীলতা'],
      A.changes.map(c => [c.label, c.from, '<b>' + c.to + '</b>', pn(c.d_train), (c.test_ok ? '✓ ' : '✗ ') + pn(c.d_test), c.plateau])));
    const bt = h('button', {class: 'btn p', on: {click: () => {
      if (!confirm('সাজেশনগুলো Strategy ট্যাবের সেটিংসে বসানো হবে (পরে আবার বদলানো যাবে)। এগিয়ে যাবেন?')) return;
      A.apply.forEach(x => setp(x.path, x.value));
      renderBuild(); showTab('build'); $('#status').textContent = '✓ সাজেশন প্রয়োগ হয়েছে — এখন Run দিয়ে আসল ফল দেখুন';
    }}}, '✔ সব সাজেশন প্রয়োগ করুন');
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, bt, h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'প্রয়োগের পর Run দিন; ফল এই পাতার সাথে মিলবে। ✗ চিহ্নিত পরিবর্তনগুলো TEST-এ উল্টো ফল দিয়েছে — চাইলে Strategy ট্যাবে সেগুলো আগের মানে ফিরিয়ে দিন।'))));
  }
  if (A.tg) {
    const T = A.tg;
    root.append(h('h3', {}, 'T1 / T2 আংশিক বুকিং (' + T.lots_used + ' লটে মাপা)'));
    if (!T.changes.length) root.append(h('div', {class: 'note'}, 'আংশিক বুকিং চালু করলে উন্নতি পাওয়া যায়নি, বা এখনকার সেটিং-ই ভালো।'));
    else {
      root.append(h('div', {class: 'note', html: T.changes.map(x => '• ' + x).join('<br>') + '<br>TRAIN Δ ' + inr(T.d_train) + ' | TEST Δ ' + inr(T.d_test) + (T.d_test < 0 ? '<br><b style="color:#f5c542">⚠ TEST-এ উল্টো ফল — সতর্ক থাকুন</b>' : '')}));
      if (T.settings) root.append(h('button', {class: 'btn s', on: {click: () => {
        if (!confirm('T1/T2 সেটিং বসবে এবং লট ' + T.lots_used + ' করা হবে (T1/T2 ভাগ করতে ২+ লট লাগে)। চালাবেন?')) return;
        S.cases[A.case_idx].tg = T.settings; S.general.lots = T.lots_used; persist(); renderBuild(); showTab('build');
      }}}, 'T1/T2 প্রয়োগ করুন'));
    }
  }
  const M = A.mc.final, B = A.mc.base;
  if (M) {
    root.append(h('h3', {}, 'ঝুঁকি ও নির্ভরযোগ্যতা (সাজেশনের সব ট্রেড, ' + M.N + 'বার বুটস্ট্র্যাপ)'));
    root.append(tbl(['পরিমাপ', 'সাজেশন', 'এখনকার'], [
      ['ট্রেডপ্রতি গড় নেট ₹', inr(M.exp), B ? inr(B.exp) : '–'],
      ['৯৫% আস্থা-সীমা (ট্রেডপ্রতি)', inr(M.exp_lo) + ' … ' + inr(M.exp_hi), B ? inr(B.exp_lo) + ' … ' + inr(B.exp_hi) : '–'],
      ['গড় নেট > ০ হওয়ার সম্ভাবনা', M.p_pos.toFixed(0) + '%', B ? B.p_pos.toFixed(0) + '%' : '–'],
      ['t-স্ট্যাট (≥ ২ ভালো)', f2(M.t), B ? f2(B.t) : '–'],
      ['সম্ভাব্য সর্বোচ্চ DD (মধ্যম)', inr(M.dd_p50), B ? inr(B.dd_p50) : '–'],
      ['সম্ভাব্য সর্বোচ্চ DD (খারাপ ৫%)', inr(M.dd_p95), B ? inr(B.dd_p95) : '–'],
      ['DD ২০%-এর মধ্যে রাখতে মূলধন ≈', inr(M.cap20), B ? inr(B.cap20) : '–']]));
    root.append(h('div', {class: 'note'}, 'ট্রেডের ক্রম এলোমেলো করে বহুবার সাজিয়ে দেখা: ব্যাকটেস্টে যে ড্রডাউন এসেছে সেটা ভাগ্যে কম ছিল; বাস্তবে "খারাপ ৫%" মানের কাছাকাছি ড্রডাউনের জন্য তৈরি থাকুন।'));
  }
  const D = A.diag;
  if (D.mae_w) {
    root.append(h('h3', {}, 'প্রমাণ (SL / টার্গেট নির্বাচনের পেছনের সংখ্যা)'));
    root.append(h('div', {class: 'note', html: 'জেতা ট্রেডের ৯০% MAE = <b>' + D.mae_w[2].toFixed(1) + '%</b> → এর চেয়ে কড়া SL রাখলে ১০%-এর বেশি জেতা ট্রেড কেটে যায়।<br>জেতা ট্রেডে শিখর থেকে লাভ ফেরত যাওয়ার মধ্যম ≈ <b>' + (D.give_med || 0).toFixed(1) + '%</b> → ট্রেইলের দূরত্বের সূত্র।'}));
    const rk = Object.entries(D.reach);
    if (rk.length) root.append(tbl(['প্রিমিয়াম ছুঁয়েছে'].concat(rk.map(([k]) => '+' + k + '%')), [['ট্রেডের %'].concat(rk.map(([, v]) => v.toFixed(0) + '%'))]));
    root.append(h('div', {class: 'note'}, 'এটি পথ-ক্রম ছাড়া (SL আগে লেগেছে কি না ধরা নেই) — T1 কোথায় রাখবেন তার মোটামুটি ধারণা; চূড়ান্ত মান ওপরের আসল-রান টেবিল থেকে।'));
  }
  const bad = D.buckets.filter(b => b.t <= -1.5), good = D.buckets.filter(b => b.t >= 2);
  if (bad.length || good.length) {
    root.append(h('h3', {}, 'যেসব ভাগ উল্লেখযোগ্য ভালো/খারাপ (অন্তত ২০ ট্রেড, t-স্ট্যাট দিয়ে)'));
    root.append(tbl(['ভাগ', 'মান', 'ট্রেড', 'গড় ₹', 'নেট ₹', 't'], bad.concat(good).map(b => [b.g, b.k, b.n, pn(b.avg), pn(b.net), f2(b.t)])));
    root.append(h('div', {class: 'note'}, 'শুধু তথ্য: এগুলো নিজে থেকে প্রয়োগ হয় না। অনেক ভাগ একসাথে দেখলে কিছু "উল্লেখযোগ্য" দেখানো কাকতালীয় হতে পারে, তাই ফিল্টার বসালে আবার যাচাই করুন।'));
  }
  root.append(h('h3', {}, 'ধাপে ধাপে বিস্তারিত (প্রতিটি মান আসল ইঞ্জিনে চালানো)'));
  A.stages.forEach(st => {
    const rws = st.rows.map(r => [(r.pick ? '⭐ ' : '') + (r.cur ? '(এখন) ' : '') + r.v, r.tr.n, pn(r.tr.net), f2(r.tr.pf), inr(r.tr.dd), r.sc == null ? '–' : f2(r.sc), r.te.n, pn(r.te.net), f2(r.te.pf)]);
    root.append(h('details', {class: 'card'}, h('summary', {}, st.label + (st.picked ? ' → ' + st.rows.find(r => r.pick).v : ' (বদল নেই)')),
      h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%'}, tbl(['মান', 'TRAIN ট্রেড', 'নেট', 'PF', 'DD', 'স্কোর', 'TEST ট্রেড', 'নেট', 'PF'], rws, '320px')),
        h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, (st.note ? st.note + ' | ' : '') + (st.picked ? 'স্থিতিশীলতা: ' + st.plateau : 'বর্তমান মান থেকে স্পষ্ট উন্নতি নেই।')))));
  });
  root.append(h('div', {class: 'note'}, A.score_note));
  root.append(h('h3', {}, 'সতর্কতা'));
  root.append(h('div', {class: 'note', html: A.warnings.map(m => '• ' + m).join('<br>') + '<br>• <i>এটি শিক্ষামূলক তথ্য, আর্থিক পরামর্শ নয়।</i>'}));
}



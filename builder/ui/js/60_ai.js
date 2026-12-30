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
  const V = A.validation || {level:'warn',msgs:['যাচাইয়ের তথ্য পাওয়া যায়নি।']}, lv = {pass: '✅ টেকসই', keep: '👌 বদল দরকার নেই', warn: '⚠️ সতর্কতা', fail: '❌ যাচাইয়ে টেকেনি'}[V.level] || V.level;
  root.append(h('h3', {}, '🔬 GB AI · Strategy Research — ' + A.case + ' (' + A.n_base + ' ট্রেড, ' + A.K + ' সময়-ভাগ, ' + A.runs + ' রান, ' + A.secs.toFixed(0) + 's)'));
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

// Strategy research and contextual help use the existing GB AI surface.
let AIOPT={case:0};

function gbAIContextSeed(ctx) {
  const sym=String(ctx && ctx.symbol || '').toUpperCase();
  return /^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(sym)
    ? sym+' এর সংরক্ষিত বাজার ডেটা দিয়ে বিশ্লেষণ করো'
    : 'এই কাজের জন্য GB AI কীভাবে সাহায্য করতে পারে?';
}

function gbAIChartPayload(file,Reader=FileReader) {
  const max=1536*1024;
  if (!file || !Number.isInteger(file.size) || file.size<1 || file.size>max
      || !(file.type==='image/png' || (!file.type && /\.png$/i.test(file.name || '')))) {
    return Promise.reject(new Error('শুধু PNG চার্ট ছবি দিন (সর্বোচ্চ ১.৫ MiB)।'));
  }
  return new Promise((resolve,reject)=>{
    const reader=new Reader();
    reader.onerror=()=>reject(new Error('চার্ট ছবিটি পড়া যায়নি।'));
    reader.onabort=reader.onerror;
    reader.onload=()=>{
      const match=/^data:image\/png;base64,([A-Za-z0-9+/=]+)$/i.exec(String(reader.result || ''));
      if (!match || match[1].length>Math.ceil(max/3)*4) {
        reject(new Error('চার্ট ছবির ফরম্যাট অবৈধ।'));return;
      }
      resolve({chart_image:{mime:'image/png',data:match[1]},allow_llm:false,remember:false});
    };
    reader.readAsDataURL(file);
  });
}

function renderAI(host) {
  const root=host || $('#t-sai');
  root.innerHTML='';
  const report=h('div',{class:'note',role:'status','aria-live':'polite',style:'flex:1 1 100%;white-space:pre-wrap'});
  // The explanation is another view of the exact selected Advisor evidence.
  // Clear it when the user edits the research constraints, without disturbing
  // unrelated chat/image feedback or resetting the focused input.
  const invalidateExplanation=()=>{
    if(report.dataset.advisorExplanation==='true'){
      report.textContent='Settings changed. Run Strategy Research again.';
      delete report.dataset.advisorExplanation;
    }
  };
  const enabled=(S.cases || []).map((c,i)=>[i,c.name,c.on]).filter(c=>c[2]);
  if (enabled.length) {
    if (!enabled.some(c=>c[0]===AIOPT.case)) AIOPT.case=enabled[0][0];
    advV4Card(root,invalidateExplanation);
  } else {
    root.append(h('div',{class:'note'},'বিশ্লেষণের জন্য Algo Builder-এ অন্তত একটি Case চালু করুন।'));
  }
  const li=h('textarea',{rows:2,placeholder:'এই কাজ বা স্ট্র্যাটেজি নিয়ে প্রশ্ন লিখুন…',
    'aria-label':'GB AI প্রশ্ন',style:'width:100%;flex:1 1 100%;background:#0b130f;color:inherit;border:1px solid var(--line);border-radius:10px;padding:8px;font:inherit'});
  let generation=0;
  const picker=h('input',{type:'file',accept:'image/png,.png','aria-label':'চার্টের PNG ছবি',
    on:{change:async ()=>{
      const file=picker.files && picker.files[0];
      if (!file) return;
      const request=++generation;
      delete report.dataset.advisorExplanation;
      const current=()=>report.isConnected && request===generation;
      picker.value='';
      report.textContent='চার্ট ছবি যাচাই হচ্ছে…';
      try {
        const payload=await gbAIChartPayload(file);
        if (!current()) return;
        const answer=await api('/api/ai/chat',payload);
        if (!current()) return;
        const chart=answer && answer.quant_xray && answer.quant_xray.chart_vision;
        report.textContent=answer && !answer.error && chart && chart.status==='image_received_unmatched'
          ? (answer.summary_bn || 'ছবি গ্রহণ হয়েছে; মেলা বাজার ডেটা যাচাই হয়নি।')
          : 'চার্ট যাচাই সম্পূর্ণ হয়নি। বৈধ PNG দিয়ে আবার চেষ্টা করুন।';
      } catch (e) {
        if (current()) report.textContent=String(e && e.message || 'চার্ট ছবিটি পড়া যায়নি।');
      }
    }}});
  const ask=()=>{
    ++generation;
    const query=li.value && li.value.trim() || gbAIContextSeed(collectAIContext());
    const localChart=typeof chartCmd==='function' && query.startsWith('/chart') ? chartCmd(query) : null;
    if (localChart) {delete report.dataset.advisorExplanation;report.textContent='';report.after(localChart);return;}
    openOmniAI(query);
  };
  const explain=()=>{
    ++generation;
    delete report.dataset.advisorExplanation;
    const A=AIV4.res;
    if (!A || AIV4.busy) {report.textContent='আগে Strategy Research চালান।';return;}
    if (!advisorCurrent()) {
      report.textContent='Settings changed. Run Strategy Research again.';
      return;
    }
    report.dataset.advisorExplanation='true';
    const gate=A.promotion_gate || {};
    const checks=(Array.isArray(gate.failed)?gate.failed:[]).filter(x=>x && x.rule);
    const steps=A.recommended_plan && A.recommended_plan.steps || [];
    report.textContent=[gate.message || 'যাচাইয়ের রায় অনুপলব্ধ।',
       ...checks.map(x=>x.rule+' · '+(x.value == null?'অনুপলব্ধ':x.value)),
       ...(Array.isArray(steps)?steps:[])].join('\n');
  };
  root.append(h('div',{class:'h2'},'GB AI'),h('div',{class:'card'},h('div',{class:'body'},li,
    h('button',{class:'btn p',on:{click:ask}},'GB AI-কে জিজ্ঞাসা করুন'),
    h('button',{class:'btn s',on:{click:explain}},'যাচাইয়ের ফল বুঝুন'),
    h('label',{},'পরিষ্কার চার্টের PNG ছবি দিন ',picker),report,
    h('div',{class:'note',style:'flex:1 1 100%'},'ছবি এই সেশনেই পরীক্ষা হয়, চ্যাটে সেভ বা LLM-এ পাঠানো হয় না। মেলা বাজার ডেটা ছাড়া ইন্ডিকেটর দেখানো হয় না।'))));
}

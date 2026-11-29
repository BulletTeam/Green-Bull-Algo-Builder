/* ---------- টিউনিং ---------- */
function rangeVals(from, to, step) {
  const out = []; if (!(step > 0)) return [from];
  for (let v = from, n = 0; v <= to + 1e-9 && n < 80; v += step, n++) out.push(Math.round(v * 1e6) / 1e6);
  return out;
}
function renderTune() {
  const root = $('#t-tune'); root.innerHTML = '';
  if (META.datasets && META.info.mode === 'db') {
    const ds = META.datasets.filter(d => d.contracts > 0);
    const boxes = ds.map(d => { const c = h('input', {type: 'checkbox', value: d.inst}); c.checked = true; return [c, h('label', {style: 'display:flex;gap:6px;align-items:center;margin-right:12px'}, c, d.name)]; });
    const res = h('div', {id: 'multiRes'});
    const btn = h('button', {class: 'btn g'}, '🌐 সব ইনডেক্সে চালান');
    btn.addEventListener('click', async () => {
      const insts = boxes.filter(([c]) => c.checked).map(([c]) => c.value);
      if (!insts.length) { alert('অন্তত একটা ইনডেক্স বাছুন'); return; }
      const r = await runJob({kind: 'multi', settings: S, insts, from: S.general.from, to: S.general.to}, 'মাল্টি-ইনডেক্স');
      if (r) renderMulti(res, r);
    });
    root.append(h('div', {class: 'h2'}, 'একই স্ট্র্যাটেজি, সব ইনডেক্সে'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'display:flex;flex-wrap:wrap;flex:1 1 100%'}, boxes.map(b => b[1])), btn,
      h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'প্রতিটি ইনডেক্সের ডেটা পালা করে লোড হয়ে ব্যাকটেস্ট চলে, তাই সময় লাগে। সেটিংস ট্যাবের বর্তমান সেটিংসই ব্যবহার হয়। অপশন ডেটা নেই এমন ইনডেক্স তালিকায় আসে না।'))));
    root.append(res);
  }
  if (!SW.length) return;
  const opts = SW.map((s, i) => [i, s.label]);
  const pick = (key, none) => {
    const T = TUNE[key], s = h('select');
    if (none) s.append(h('option', {value: -1}, '— নেই —'));
    opts.forEach(([v, t]) => s.append(h('option', {value: v}, t)));
    s.value = T.i; if (T.i >= SW.length) { T.i = none ? -1 : 0; s.value = T.i; }
    s.addEventListener('change', () => { T.i = parseInt(s.value); const cur = T.i >= 0 ? getp(SW[T.i].path) : 0; if (T.i >= 0) { T.from = cur; T.to = cur * 2 || 10; T.step = Math.max(cur / 2, 1) || 1; } renderTune(); });
    const num = (k, l) => { const i = h('input', {type: 'number', step: 'any', value: T[k]}); i.addEventListener('change', () => T[k] = parseFloat(i.value) || 0); return F(l, i); };
    return h('div', {class: 'body'}, F(none ? 'দ্বিতীয় প্যারামিটার' : 'প্যারামিটার', s), T.i >= 0 ? [num('from', 'শুরু'), num('to', 'শেষ'), num('step', 'ধাপ')] : null,
      T.i >= 0 ? h('div', {class: 'note', style: 'flex:1 1 100%'}, 'এখনকার মান: ' + getp(SW[T.i].path) + ' | মান: ' + rangeVals(T.from, T.to, T.step).join(', ')) : null);
  };
  root.append(h('div', {class: 'note'}, 'এখন সেটিংস ট্যাবে যা আছে সেটাই বেস। এক বা দুটি সংখ্যা বেছে রেঞ্জ দিন, সব কম্বিনেশন ব্যাকটেস্ট হবে (সর্বোচ্চ ১৫০)। ফলাফল পুরো ডেটার ওপর, ✓ চিহ্নিত আর আশপাশের মানও ভালো এমন সেটিং বাছুন।'));
  root.append(h('div', {class: 'card'}, pick('a', false)));
  root.append(h('div', {class: 'card'}, pick('b', true)));
  const mt = h('input', {type: 'number', value: TUNE.min}); mt.addEventListener('change', () => TUNE.min = parseInt(mt.value) || 0);
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, F('ন্যূনতম ট্রেড (সব)', mt),
    h('button', {class: 'btn g', style: 'align-self:flex-end', on: {click: doSweep}}, '🎛 টিউনিং চালান'))));
  root.append(h('div', {id: 'sweepRes'}));
}
function renderMulti(box, r) {
  const rows = r.rows.map(x => x.note ? '<tr><td>' + x.name + '</td><td colspan="7" class="note">' + x.note + '</td></tr>'
    : '<tr><td>' + x.name + '</td><td>' + x.n + '</td><td class="' + cls(x.net) + '">' + inr(x.net) + '</td><td>' + x.pf.toFixed(2) + '</td><td>' + x.win.toFixed(0) + '%</td><td>' + inr(x.dd) + '</td><td>' + x.rec.toFixed(2) + '</td><td>' + x.pm.toFixed(0) + '%</td></tr>').join('');
  box.innerHTML = '<div class="card"><div class="body"><div class="scroll"><table><tr><th>ইনডেক্স</th><th>ট্রেড</th><th>নেট</th><th>PF</th><th>Win</th><th>DD</th><th>Recov.</th><th>লাভের মাস</th></tr>' + rows + '</table></div></div></div>';
}
async function doSweep() {
  const params = [];
  for (const k of ['a', 'b']) {
    const T = TUNE[k]; if (T.i < 0) continue;
    const vals = rangeVals(T.from, T.to, T.step);
    params.push({path: SW[T.i].path, label: SW[T.i].label, values: vals});
  }
  if (!params.length) return;
  const res = await runJob({kind: 'sweep', settings: S, params}, 'টিউনিং');
  if (res) { LASTSWEEP = res; renderSweep(); }
}
let LASTSWEEP = null;
function renderSweep() {
  const box = $('#sweepRes'); if (!box || !LASTSWEEP) return;
  const R = LASTSWEEP, sorters = {net: r => r.all.net, pf: r => r.all.pf, dd: r => r.all.dd, exp: r => r.all.exp, pm: r => r.all.pm, rec: r => r.all.rec, rr: r => r.all.rr};
  if (!(TUNE.sort in sorters)) TUNE.sort = 'net';
  let rows = R.rows.filter(r => r.all.n >= TUNE.min);
  rows = rows.slice().sort((a, b) => sorters[TUNE.sort](b) - sorters[TUNE.sort](a));
  const sel = h('select', {on: {change: e => { TUNE.sort = e.target.value; renderSweep(); }}});
  [['net', 'সবচেয়ে বেশি নেট'], ['pf', 'সবচেয়ে ভালো PF'], ['rec', 'Recovery (নেট ÷ DD)'], ['dd', 'সবচেয়ে কম Drawdown'], ['pm', 'বেশি লাভজনক মাস %'], ['exp', 'গড় ট্রেড'], ['rr', 'RR']].forEach(([v, t]) => sel.append(h('option', {value: v}, t)));
  sel.value = TUNE.sort;
  box.innerHTML = '';
  box.append(h('h3', {}, 'ফল (' + rows.length + '/' + R.rows.length + ')'), F('সাজান', sel));
  if (!rows.length) { box.append(h('div', {class: 'note'}, 'ন্যূনতম ট্রেড শর্তে কিছু মেলেনি।')); return; }
  const head = R.labels.map(l => '<th>' + l.replace(/\[.*?\]/, '') + '</th>').join('');
  const body = rows.slice(0, 80).map(r => {
    const ok = r.all.net > 0 && r.all.pf >= 1.2 && r.all.pm >= 50;
    const id = R.rows.indexOf(r);
    return '<tr>' + r.vals.map(v => '<td>' + v + '</td>').join('') + '<td>' + r.all.n + '</td><td class="' + cls(r.all.net) + '">' + Math.round(r.all.net) + '</td><td>' + r.all.pf.toFixed(2) + '</td><td>' + r.all.win.toFixed(0) + '%</td><td>' + Math.round(r.all.dd) + '</td><td>' + r.all.rr.toFixed(2) + '</td><td>' + r.all.pm.toFixed(0) + '%</td><td>' + (ok ? '✓' : '') + '</td><td><button class="btn s" data-a="' + id + '">লাগান</button></td></tr>';
  }).join('');
  const t = h('div', {class: 'scroll', html: '<table><tr>' + head + '<th>ট্রেড</th><th>নেট ₹</th><th>PF</th><th>Win%</th><th>DD ₹</th><th>RR</th><th>মাস+</th><th>✓</th><th></th></tr>' + body + '</table>'});
  t.addEventListener('click', e => {
    const b = e.target.closest('button[data-a]'); if (!b) return;
    const r = R.rows[parseInt(b.dataset.a)];
    R.paths.forEach((p, i) => setp(p, r.vals[i]));
    renderBuild(); showTab('build'); $('#status').textContent = 'সেটিং লাগানো হয়েছে, ▶ Run চাপুন';
  });
  drawSweepViz(box, R);
  box.append(t, h('div', {class: 'note'}, '✓ = নেট লাভ, PF ≥ ১.২ এবং অন্তত অর্ধেক মাস লাভে। সবচেয়ে ভালো একটা সংখ্যার দিকে না তাকিয়ে এমন মান বাছুন যার আশেপাশের মানগুলোও ভালো, তাতে ভাগ্যের ওপর নির্ভরতা কমে।'));
}


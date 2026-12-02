function renderDataDatasets(root) {
  root.innerHTML = '';
  if (!META) return;
  const i = META.info;
  if (META.datasets) {
    const ds = META.datasets;
    const sel = h('select', {}, ...ds.map(d => h('option', {value: d.inst, selected: d.inst === i.inst}, d.name + ' — স্পট ' + d.spot_from + ' → ' + d.spot_to + (d.contracts ? ' | অপশন ' + d.done + '/' + d.contracts + ' কন্ট্র্যাক্ট' : ' | অপশন নেই'))));
    const f0 = h('input', {type: 'date', value: i.from || ''}), f1 = h('input', {type: 'date', value: i.to || ''});
    const msg = h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'ইনডেক্স ও সময় বেছে "লোড করুন" চাপুন। তারিখ ফাঁকা = সব ডেটা (লোড হতে কয়েক মিনিট লাগতে পারে, বেশি মেমোরি লাগে)। দরকারে তারিখ সীমা দিন।');
    const workspace=i.mobile_runtime?h('select',{},h('option',{value:'market',selected:i.market_only},'Market only (release options)'),h('option',{value:'backtest',selected:!i.market_only},'Bounded backtest')):null;
    if(workspace)msg.textContent='Mobile runtime: choose market or backtest, explicit dates (max 31 calendar days; max 10 lakh option candles). No raw data is deleted.';
    const btn = h('button', {class: 'btn s'}, '⬇ লোড করুন');
    btn.addEventListener('click', async () => { btn.disabled = true; const ok = await loadDS(sel.value, f0.value, f1.value, msg,workspace?.value); if (!ok) btn.disabled = false; });
    root.append(h('div', {class: 'h2'}, 'ডেটাসেট বেছে নিন'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, F('ইনডেক্স', sel), F('শুরু (ঐচ্ছিক)', f0), F('শেষ (ঐচ্ছিক)', f1), workspace?F('Workspace',workspace):null, btn, msg)));
  }
  if (i.mode === 'db') {
    const log = h('pre', {class: 'note', style: 'flex:1 1 100%;max-height:220px;overflow:auto;font-size:11px;white-space:pre-wrap;margin:0'}, 'আপডেটে স্পট, ফিউচার ভলিউম ও অপশনের নতুন অংশ নামে। প্রথমবার বা বেশি দিন বাকি থাকলে সময় লাগে। চলার সময় এই পাতা খোলা রাখুন।');
    const ub = h('button', {class: 'btn g'}, '🔄 ডেটা আপডেট');
    const poll = async () => {
      if (!document.body.contains(log)) return;
      const s = await api('/api/update/status');
      if (s.log && s.log.length) { log.textContent = s.log.join('\n'); log.scrollTop = log.scrollHeight; }
      if (s.running) { ub.disabled = true; setTimeout(poll, 3000); }
      else { ub.disabled = false; if (s.log && s.log.length) log.textContent += '\n\n✔ শেষ। নতুন ডেটা দেখতে ওপরের "লোড করুন" চাপুন।'; }
    };
    ub.addEventListener('click', async () => { const r = await api('/api/update', {}); if (r.error) { alert(r.error); return; } poll(); });
    poll();
    root.append(h('div', {class: 'h2'}, 'ডেটা আপডেট'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, ub, log)));
  }
  root.append(h('div', {class: 'h2'}, 'লোড করা ডেটা'));
  root.append(h('div', {class: 'kpis'},
    [['স্পট রেঞ্জ', i.spot_from + ' → ' + i.spot_to], ['ট্রেডিং দিন', i.spot_days], ['এক্সপায়ারি', i.expiries.length], ['কন্ট্র্যাক্ট', i.contracts]]
      .map(([k, v]) => h('div', {class: 'kpi'}, h('small', {}, k), h('b', {}, String(v))))));
  const rows = i.expiries.map(e => '<tr><td>' + e.expiry + '</td><td>' + (e.lot || '–') + '</td><td>' + e.from + ' → ' + e.to + '</td><td>' + e.ce + '/' + e.pe + '</td></tr>').join('');
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {class: 'scroll', style: 'flex:1 1 100%', html: '<table><thead><tr><th>এক্সপায়ারি</th><th>লট</th><th>রেঞ্জ</th><th>CE/PE স্ট্রাইক</th></tr></thead><tbody>' + rows + '</tbody></table>'}))));
  root.append(h('div', {class: 'h2'}, 'পরিকল্পিত (এখনো তৈরি হয়নি)'));
  [['অটো ডেটা ডাউনলোডার', 'স্পট, ফিউচার, প্রিমিয়াম ও স্টকের ডেটা এক জায়গা থেকে আপডেট'],
   ['স্টক স্ক্যানার', 'Nifty 50 থেকে স্টক বেছে স্ট্র্যাটেজি লাগানো; যেদিন যে স্টকে সেটআপ আগে রেডি হয়, সেখানে এন্ট্রি'],
   ['লাইভ / পেপার সিগন্যাল', 'রোজকার সিগন্যাল ও পেপার ট্রেড ট্র্যাক']]
    .forEach(([t, d]) => root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%'}, h('b', {}, t), h('span', {class: 'pill soon'}, 'শীঘ্রই')), h('div', {class: 'note', style: 'flex:1 1 100%'}, d)))));
}





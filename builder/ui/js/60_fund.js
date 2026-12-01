/* ---------- Fundamental Research ---------- */
const FD = {sym: 'RELIANCE'};
async function renderFund() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const root = $('#t-fund'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; const sel = h('select', {on: {change: e => { FD.sym = e.target.value; draw(); }}}, UNI_LIST().map(s => h('option', {value: s, selected: s === FD.sym}, s)));
    const box = h('div', {}, h('div', {class: 'note'}, 'লোড হচ্ছে…')); body.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '📚 Fundamental Research'), sel), box);
    try {
      const r = await mk('fund', {sym: FD.sym}), i = r.info || {}, cr = v => v == null ? '—' : (v / 1e7).toLocaleString('en-IN', {maximumFractionDigits: 0}) + ' Cr', pc = v => v == null ? '—' : (v * 100).toFixed(1) + '%', n2 = v => v == null ? '—' : Number(v).toFixed(2);
      box.innerHTML = ''; const t = (ic, l, v, c) => h('div', {class: 'st ' + (c || '')}, h('span', {class: 'ic'}, ic), h('div', {}, h('small', {}, l), h('b', {}, v)));
      const hold = i.inst_pct != null ? [{n: 'প্রাতিষ্ঠানিক', v: i.inst_pct}, {n: 'ইনসাইডার', v: i.insider_pct || 0}, {n: 'অন্যান্য', v: Math.max(0, 1 - i.inst_pct - (i.insider_pct || 0))}] : null;
      const dn = hold ? donut(hold.map(x => ({v: x.v}))) : null;
      box.append(demoBadge(r.demo, r.error) || '', h('div', {class: 'card', style: 'padding:12px'}, h('b', {}, i.name || FD.sym), h('span', {class: 'chip'}, i.sector || '—'), h('div', {class: 'note', style: 'margin-top:6px'}, i.summary ? i.summary.slice(0, 380) + (i.summary.length > 380 ? '…' : '') : 'বিবরণ নেই')),
        h('div', {class: 'sg'}, t('🏢', 'মার্কেট ক্যাপ', cr(i.mcap)), t('💰', 'রেভিনিউ', cr(i.revenue), 'p'), t('📈', 'রেভিনিউ গ্রোথ', pc(i.rev_g), 'y'), t('🧾', 'প্রফিট মার্জিন', pc(i.margin)), t('🎯', 'ROE', pc(i.roe), 'p'), t('⚖', 'Debt/Equity', n2(i.de), 'r')),
        h('div', {class: 'hgrid'}, h('div', {class: 'card tbl'}, h('table', {}, h('tbody', {}, [['P/E', n2(i.pe)], ['P/B', n2(i.pb)], ['EPS', n2(i.eps)], ['ডিভিডেন্ড ইল্ড', pc(i.div_y)], ['৫২-সপ্তাহ হাই', n2(i.hi52)], ['৫২-সপ্তাহ লো', n2(i.lo52)]].map(([a, b]) => h('tr', {}, h('td', {}, a), h('td', {style: 'text-align:right'}, b)))))),
          h('div', {class: 'card', style: 'padding:10px;display:flex;gap:12px;align-items:center'}, dn ? [dn.cv, h('div', {}, hold.map((x, k) => h('div', {class: 'rowl'}, h('span', {style: 'color:' + dn.cols[k]}, '● ' + x.n), h('span', {}, (x.v * 100).toFixed(1) + '%'))))] : h('div', {class: 'note'}, 'শেয়ারহোল্ডিং তথ্য নেই'))),
        h('div', {class: 'note'}, 'Balance Sheet / P&L / Peer তুলনার জন্য ধারাবাহিক বিনামূল্যের উৎস নেই; এখানে শুধু Yahoo-র সারাংশ সূচক দেখানো হচ্ছে (কুকি/ক্রাম্ব পদ্ধতি — ভাঙতে পারে)।'));
      box.append(aiPlanWidget(FD.sym));
    } catch (e) { box.innerHTML = ''; box.append(h('div', {class: 'note'}, 'ত্রুটি: ' + e)); }
  };
  draw();
}

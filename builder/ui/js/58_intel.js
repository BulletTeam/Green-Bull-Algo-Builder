/* ---------- Market Intelligence: গ্লোবাল ইনডেক্স, সেক্টর ব্রেডথ, নিউজ ---------- */
const MI = {tab: 'glob', q: 'Indian stock market'};
async function renderIntel() {
  const root = $('#t-intel'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; body.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '🌐 Market Intelligence')),
      tabs([['glob', 'Global Markets'], ['sec', 'Sectors'], ['news', 'News'], ['flow', 'FII/DII & Economics']], MI.tab, k => { MI.tab = k; draw(); }));
    const box = h('div', {}, h('div', {class: 'note'}, 'লোড হচ্ছে…')); body.append(box);
    try {
      if (MI.tab === 'glob') { const r = await mk('global'); box.innerHTML = ''; box.append(demoBadge(r.demo) || '',
        h('div', {class: 'gi'}, r.items.map(x => h('div', {class: 'card gcard'}, h('small', {}, x.name), h('b', {}, x.ltp == null ? '—' : fmtP(x.ltp)), h('i', {class: pctCls(x.pct)}, pctTxt(x.pct)), miniSpark(x.spark)))),
        h('div', {class: 'note'}, 'দৈনিক বন্ধ-দাম (Yahoo Finance)। বিলম্বিত হতে পারে।')); }
      else if (MI.tab === 'sec') { const r = await mk('scan', {}); box.innerHTML = ''; const tot = r.breadth.adv + r.breadth.dec || 1;
        box.append(demoBadge(r.demo) || '', h('div', {class: 'hgrid'}, h('div', {}, h('div', {class: 'h2'}, 'সেক্টর পারফরম্যান্স (গড় %)'), heatmap(r.sectors)),
          h('div', {}, h('div', {class: 'h2'}, 'মার্কেট ব্রেডথ'), h('div', {class: 'card', style: 'padding:10px;text-align:center'}, gauge(r.breadth.adv / tot * 100, 'বাড়তি স্টক %'), h('div', {class: 'note'}, r.breadth.adv + ' বাড়তি · ' + r.breadth.dec + ' কমতি (NIFTY-50 ইউনিভার্স)')))));
      } else if (MI.tab === 'news') { const r = await mk('news', {q: MI.q}); box.innerHTML = '';
        box.append(h('div', {class: 'frow'}, h('input', {value: MI.q, style: 'flex:1', on: {change: e => MI.q = e.target.value}}), h('button', {class: 'btn', on: {click: draw}}, 'খুঁজুন')), demoBadge(r.demo, r.error) || '',
          h('div', {class: 'card', style: 'padding:4px 12px'}, r.items.map(n => h('div', {class: 'news'}, n.url ? h('a', {href: n.url, target: '_blank', rel: 'noopener'}, n.title) : h('span', {}, n.title), h('small', {}, [n.src, n.time].filter(Boolean).join(' · '))))));
      } else { box.innerHTML = ''; box.append(h('div', {class: 'card', style: 'padding:12px'}, h('b', {}, 'FII/DII ফ্লো ও অর্থনৈতিক ক্যালেন্ডার'),
        h('div', {class: 'note'}, 'এই দুটির জন্য কোনো নির্ভরযোগ্য বিনামূল্যের API নেই (NSE সরাসরি স্ক্র্যাপিং ব্লক করে ও ভাঙনপ্রবণ)। নকল সংখ্যা দেখানো হবে না। উৎস যোগ করতে চাইলে Python-এ register_mdata() অ্যাডাপ্টার দিয়ে জুড়ে দেওয়া যায় — ARCHITECTURE.md দেখুন।'))); }
    } catch (e) { box.innerHTML = ''; box.append(h('div', {class: 'note'}, 'ত্রুটি: ' + e)); }
  };
  draw();
}

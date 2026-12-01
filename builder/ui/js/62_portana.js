/* ---------- Portfolio + Analytics (হোল্ডিং আসে Profile Hub-এর Portfolio থেকে) ---------- */
const PF = {tab: 'ov'};
async function renderPortAna() {
  const root = $('#t-pf'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; body.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '💼 Portfolio'), h('button', {class: 'btn', on: {click: () => openProfile && openProfile()}}, '＋ হোল্ডিং যোগ')),
      tabs([['ov', 'Overview'], ['hold', 'Holdings'], ['alloc', 'Allocation']], PF.tab, k => { PF.tab = k; draw(); }));
    const box = h('div', {}, h('div', {class: 'note'}, 'লোড হচ্ছে…')); body.append(box);
    try {
      const r = await homeRequest('/api/mkt/portfolio', {}); box.innerHTML = '';
      if (!r.empty && (r.demo || !Number.isFinite(r.value) || !Number.isFinite(r.day))) throw new Error('Verified portfolio valuation unavailable');
      if (r.empty) { box.append(h('div', {class: 'card', style: 'padding:14px'}, h('b', {}, 'কোনো হোল্ডিং নেই'), h('div', {class: 'note'}, 'প্রোফাইল (👤) → Portfolio থেকে স্টক, পরিমাণ ও গড় দাম যোগ করুন।'))); return; }
      box.append(demoBadge(r.demo) || '');
      if (PF.tab === 'ov') box.append(aiPortShield());
      const tile = (ic, l, v, sub, c) => h('div', {class: 'st ' + (c || '')}, h('span', {class: 'ic'}, ic), h('div', {}, h('small', {}, l), h('b', {}, v), h('i', {class: sub && sub[0] === '-' ? 'dn' : 'up'}, sub || '')));
      if (PF.tab === 'ov') box.append(h('div', {class: 'sg'}, tile('💼', 'Portfolio Value', inr(r.value), 'বিনিয়োগ ' + inr(r.cost)), tile('📈', 'মোট P&L', inr(r.pnl), pctTxt(r.pnl_pct), 'p'), tile('☀', 'Last stored session P&L', inr(r.day), '', 'y'), tile('🛡', 'Max Drawdown', r.maxdd.toFixed(1) + '%', '১ বছর', 'r')),
        h('div', {class: 'h2'}, 'ভ্যালু কার্ভ'), h('div', {class: 'card', style: 'padding:10px'}, (() => { const cv = h('canvas', {class: 'spark'}); setTimeout(() => spark(cv, r.curve.map(v => v - r.curve[0]), '#2cff7d'), 30); return cv; })(), h('div', {class: 'note', style: 'margin:4px 0 0'}, r.curve_note)));
      if (PF.tab === 'hold') box.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['স্টক', 'পরিমাণ', 'গড়', 'দাম', 'P&L', 'ওজন'].map(x => h('th', {}, x)))), h('tbody', {}, r.holdings.map(x => h('tr', {on: {click: () => openMChart(x.sym)}}, h('td', {}, h('b', {}, x.sym), h('small', {}, x.sector)), h('td', {}, x.qty), h('td', {}, fmtP(x.avg)), h('td', {}, fmtP(x.ltp)), h('td', {class: pctCls(x.pnl)}, inr(x.pnl), h('small', {}, pctTxt(x.pnl_pct))), h('td', {}, x.weight.toFixed(1) + '%')))))));
      if (PF.tab === 'alloc') { const dn = donut(r.alloc.map(a => ({v: a.value})), 170); box.append(h('div', {class: 'card', style: 'padding:12px;display:flex;gap:14px;align-items:center;flex-wrap:wrap'}, dn.cv, h('div', {style: 'flex:1;min-width:150px'}, r.alloc.map((a, k) => h('div', {class: 'rowl'}, h('span', {style: 'color:' + dn.cols[k % 8]}, '● ' + a.name), h('span', {}, a.pct.toFixed(1) + '%')))))); }
    } catch (e) { box.innerHTML = ''; box.append(h('div', {class: 'note'}, 'ত্রুটি: ' + e)); }
  };
  draw();
}

/* ---------- Portfolio Analytics (আলাদা পেজ): ঝুঁকি, এক্সপোজার, অ্যাট্রিবিউশন, বেঞ্চমার্ক ---------- */
async function renderPortfolioAnalytics() {
  const root = $('#t-pfa'); root.innerHTML = ''; root.append(ptitle('Portfolio Analytics', 'ঝুঁকি, এক্সপোজার, অবদান ও বেঞ্চমার্ক (বর্তমান হোল্ডিং × ১ বছরের দৈনিক ডেটা)')); const box = h('div', {}, h('div', {class: 'skel', style: 'height:160px'})); root.append(box);
  let r; try { r = await homeRequest('/api/mkt/portfolio', {}); } catch (e) { box.innerHTML = ''; box.append(emptyBox('warn', 'ডেটা আসেনি', String(e))); return; }
  box.innerHTML = ''; if (r.empty) { box.append(emptyBox('wallet', 'কোনো হোল্ডিং নেই', 'Portfolio পেজ থেকে হোল্ডিং যোগ করুন।')); return; }
  if (r.demo || !Array.isArray(r.holdings) || !Number.isFinite(r.value)) {box.append(emptyBox('warn','Portfolio data unavailable','Verified stored prices required'));return;}
  const b = r.bench, top3 = r.holdings.slice(0, 3).reduce((a, x) => a + x.weight, 0), hhi = r.holdings.reduce((a, x) => a + (x.weight / 100) ** 2, 0);
  box.append(demoBadge(r.demo) || '', h('div', {class: 'sg'}, kpi('analytics', 'CAGR (আনুমানিক)', r.cagr.toFixed(1) + '%', '১ বছর'), kpi('scale', 'Sharpe', r.sharpe.toFixed(2), 'rf = 0', 'p'), kpi('shield', 'Max Drawdown', r.maxdd.toFixed(1) + '%', 'ভোলাটিলিটি ' + r.vol_ann.toFixed(0) + '%', 'r'), kpi('trophy', 'জেতা দিন', r.win_days.toFixed(0) + '%', '', 'y')));
  const cv = h('canvas', {class: 'spark', style: 'height:150px'});
  setTimeout(() => { const g = cv.getContext('2d'), W = cv.clientWidth, H = 150, dpr = window.devicePixelRatio || 1; cv.width = W * dpr; cv.height = H * dpr; g.scale(dpr, dpr);
    const A = r.curve, B = b ? b.curve : null, all = A.concat(B || []), mn = Math.min(...all), mx = Math.max(...all), Y = v => H - 10 - (v - mn) / ((mx - mn) || 1) * (H - 20), X = (i, n) => i / (n - 1) * (W - 4) + 2;
    [[A, '#39ff8a', 2.2], [B, '#9fb3a8', 1.5]].forEach(([s_, col, w]) => { if (!s_) return; g.strokeStyle = col; g.lineWidth = w; g.beginPath(); s_.forEach((v, i) => i ? g.lineTo(X(i, s_.length), Y(v)) : g.moveTo(X(i, s_.length), Y(v))); g.stroke(); }); }, 30);
  box.append(h('div', {class: 'hgrid'}, panel('পোর্টফোলিও বনাম NIFTY 50 (একই শুরু-মানে)', cv, h('div', {class: 'frow'}, h('span', {class: 'pill-s'}, h('i', {class: 'sdot g'}), 'পোর্টফোলিও ' + pctTxt(r.total_ret_1y)), b ? h('span', {class: 'pill-s'}, h('i', {class: 'sdot'}), 'NIFTY ' + pctTxt(b.ret_pct)) : null, b && b.demo ? badge('বেঞ্চমার্ক DEMO', 'warn') : null), h('div', {class: 'note'}, r.curve_note)),
    panel('বেঞ্চমার্ক মেট্রিক্স', b ? h('div', {class: 'kv'}, h('span', {}, 'Beta'), h('span', {}, b.beta.toFixed(2)), h('span', {}, 'Alpha (বার্ষিক)'), h('span', {class: b.alpha >= 0 ? 'up' : 'dn'}, pctTxt(b.alpha)), h('span', {}, 'কোরিলেশন'), h('span', {}, b.corr.toFixed(2))) : emptyBox('globe', 'বেঞ্চমার্ক ডেটা নেই'), h('div', {class: 'note'}, 'Alpha = (গড় দৈনিক রিটার্ন − Beta × বাজার) × ২৫২; ছোট নমুনায় অনির্ভরযোগ্য হতে পারে।'))));
  const mxp = Math.max(...r.holdings.map(x => Math.abs(x.pnl)), 1);
  box.append(h('div', {class: 'grid2'}, panel('সেক্টর এক্সপোজার', r.alloc.map(a => h('div', {class: 'bar2'}, h('span', {}, a.name), h('div', {class: 'bt'}, h('i', {style: 'width:' + a.pct + '%'})), h('b', {}, a.pct.toFixed(1) + '%'))), h('div', {class: 'kv', style: 'margin-top:10px'}, h('span', {}, 'শীর্ষ ৩ স্টকের ওজন'), h('span', {class: top3 > 60 ? 'dn' : ''}, top3.toFixed(0) + '%'), h('span', {}, 'কনসেন্ট্রেশন (HHI)'), h('span', {}, hhi.toFixed(2)))),
    panel('P&L অবদান (অ্যাট্রিবিউশন)', r.holdings.slice().sort((a, b_) => b_.pnl - a.pnl).map(x => h('div', {class: 'bar2'}, h('span', {}, x.sym), h('div', {class: 'bt'}, h('i', {class: x.pnl < 0 ? 'neg' : '', style: 'width:' + Math.abs(x.pnl) / mxp * 100 + '%'})), h('b', {class: pctCls(x.pnl)}, inr(x.pnl))))))); 
}

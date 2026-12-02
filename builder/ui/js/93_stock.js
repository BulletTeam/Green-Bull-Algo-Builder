/* ---------- Stock Analysis: টেকনিক্যাল + SMC + ফান্ডামেন্টাল + খবর এক ওয়ার্কস্পেসে ---------- */
const SK = {sym: 'RELIANCE', tab: 'tech'};
async function renderStock() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const root = $('#t-stock'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  let requestId=0;
  const draw = async () => {
    const id=++requestId, sym=SK.sym;
    body.innerHTML = ''; const sel = selOpt(UNI_LIST(), sym, v => { SK.sym = v; draw(); });
    body.append(ptitle('Stock Analysis', 'টেকনিক্যাল · SMC · ফান্ডামেন্টাল · খবর', sel, h('button', {class: 'btn', on: {click: () => openMChart(SK.sym)}}, h('span', {html: ic('chart')}), ' ফুল চার্ট'), h('button', {class: 'btn', on: {click: () => { AL.draft = {kind: 'price', symbol: SK.sym, tf: 'D', cond: {op: '>', value: ''}, severity: 'info', enabled: 1, notify: 0, once: 0, name: ''}; AL.tab = 'new'; showTab('alerts'); }}}, h('span', {html: ic('bell')}), ' অ্যালার্ট')));
    const box = h('div', {}, h('div', {class: 'skel', style: 'height:220px'})); body.append(box);
    let D; try {
      D=await homeRequest('/api/mkt/chart',{sym,lang:LP.lang},20000);
      if(D.demo||!Array.isArray(D.candles)||D.candles.length<2||!D.stats)throw new Error('Verified daily history unavailable');
    } catch(e){if(id===requestId&&body.isConnected)box.replaceChildren(emptyBox('warn','ডেটা আসেনি',e.message),h('button',{class:'btn',on:{click:draw}},'Retry'));return;}
    if(id!==requestId||!body.isConnected||CUR_TAB!=='stock')return;
    box.replaceChildren(h('div',{class:'note'},'Stored daily data · '+(D.asof||'Unknown date')+' · '+(D.source||'Unknown source')));
    const st = D.stats, c = D.candles, prev = c[c.length - 2].c, last = c[c.length - 1].c, pr = v => v == null ? '—' : (v >= 0 ? '+' : '') + v.toFixed(1) + '%';
    box.append(h('div', {class: 'card shead'}, h('div', {}, h('div', {class: 'frow', style: 'margin:0'}, h('b', {style: 'font-size:20px'}, SK.sym), badge(D.sector, 'info'), demoBadge(D.demo, D.error)), h('div', {class: 'ltp'}, h('b', {}, fmtP(last)), h('i', {class: pctCls(last - prev)}, pctTxt((last / prev - 1) * 100)))),
      h('div', {class: 'sig-big'}, sigPill(D.diag.signal), h('small', {}, 'EMA+RSI+MACD সিগন্যাল')),
      h('div', {class: 'rng'}, h('small', {}, '৫২-সপ্তাহ'), h('div', {class: 'rbar'}, h('i', {style: 'left:' + Math.max(0, Math.min(100, (last - st.lo52) / (st.hi52 - st.lo52 || 1) * 100)) + '%'})), h('div', {class: 'rlab'}, h('span', {}, fmtP(st.lo52)), h('span', {}, fmtP(st.hi52))))));
    box.append(h('div', {class: 'sg'}, kpi('pulse', '১ মাস', pr(st.r1m), '৩ মাস ' + pr(st.r3m), st.r1m >= 0 ? '' : 'r'), kpi('bolt', 'ATR (14)', fmtP(st.atr), st.atr_pct.toFixed(1) + '% দামের', 'p'), kpi('stock', 'ভলিউম', (st.avg_vol / 1e5).toFixed(1) + 'L', st.vol_ratio ? 'আজ ' + st.vol_ratio.toFixed(1) + '× গড়' : '', 'y'), kpi('scale', 'বার্ষিক ভোলাটিলিটি', st.vol_ann.toFixed(0) + '%', '১২০ দিন', 'b')));
    box.append(tabs([['tech', 'Technical'], ['smc', 'SMC & Levels'], ['fund', 'Fundamentals'], ['news', 'News']], SK.tab, k => { SK.tab = k; draw(); }));
    box.append(aiPlanWidget(SK.sym));
    const pane = h('div', {}); box.append(pane);
    if (SK.tab === 'tech') { const cv = h('canvas', {style: 'width:100%;display:block'}), dg = D.diag, L = dg.labels;
      pane.append(h('div', {class: 'hgrid'}, h('div', {class: 'card', style: 'padding:6px'}, cv), h('div', {class: 'card diag'}, h('div', {class: 'dh'}, h('b', {}, L.say), sigPill(dg.signal)), h('ul', {}, dg.say.map(x => h('li', {}, x))), h('b', {class: 'up'}, '✔ ' + L.good), h('ul', {}, dg.good.length ? dg.good.map(x => h('li', {}, x)) : h('li', {}, '—')), h('b', {class: 'dn'}, '✕ ' + L.bad), h('ul', {}, dg.bad.length ? dg.bad.map(x => h('li', {}, x)) : h('li', {}, '—')))));
      setTimeout(() => drawMChart(cv, D, null), 0); }
    if (SK.tab === 'smc') { const z = D.smc, row = (t, a, b, c_) => h('tr', {}, h('td', {}, t), h('td', {class: 'num'}, a), h('td', {class: 'num'}, b), h('td', {}, c_ || ''));
      pane.append(h('div', {class: 'grid2'}, panel('সাপোর্ট / রেজিস্ট্যান্স (৫-বার সুইং)', h('div', {class: 'tbl'}, h('table', {}, h('tbody', {}, z.resistance.slice().reverse().map(x => row('রেজিস্ট্যান্স', fmtP(x.p), ((x.p / last - 1) * 100).toFixed(1) + '%')), row('বর্তমান', fmtP(last), '', badge('LTP', 'info')), z.support.map(x => row('সাপোর্ট', fmtP(x.p), ((x.p / last - 1) * 100).toFixed(1) + '%')))))),
        panel('Fair Value Gap (অপূর্ণ)', z.fvg.length ? h('div', {class: 'tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['দিক', 'নিচ', 'উপর', 'গ্যাপ %'].map(x => h('th', {}, x)))), h('tbody', {}, z.fvg.slice().reverse().map(f => h('tr', {}, h('td', {}, badge(f.dir === 'bull' ? 'BULL' : 'BEAR', f.dir === 'bull' ? 'ok' : 'bad')), h('td', {class: 'num'}, fmtP(f.lo)), h('td', {class: 'num'}, fmtP(f.hi)), h('td', {class: 'num'}, ((f.hi / f.lo - 1) * 100).toFixed(2) + '%')))))) : emptyBox('grid', 'কোনো অপূর্ণ FVG নেই')),
        h('div', {class: 'note'}, 'FVG = ৩-কান্ডেলের ইমব্যালান্স (বন্ধ-দামে কখনো পূরণ হয়নি)। লিকুইডিটি-সুইপ/অর্ডার-ব্লক ডিটেকশন এই দৈনিক ডেটা-লেয়ারে এখনও যোগ হয়নি।')));
    }
    if (SK.tab === 'fund') { const r = await mk('fund', {sym: SK.sym}), i = r.info || {}, cr = v => v == null ? '—' : (v / 1e7).toLocaleString('en-IN', {maximumFractionDigits: 0}) + ' Cr', pc = v => v == null ? '—' : (v * 100).toFixed(1) + '%', n2 = v => v == null ? '—' : Number(v).toFixed(2);
      pane.append(demoBadge(r.demo, r.error) || '', h('div', {class: 'sg'}, kpi('building', 'মার্কেট ক্যাপ', cr(i.mcap)), kpi('coin', 'P/E', n2(i.pe), 'P/B ' + n2(i.pb), 'p'), kpi('target', 'ROE', pc(i.roe), 'মার্জিন ' + pc(i.margin), 'y'), kpi('scale', 'Debt/Equity', n2(i.de), 'গ্রোথ ' + pc(i.rev_g), 'r')), h('div', {class: 'note'}, i.summary ? i.summary.slice(0, 420) : '')); }
    if (SK.tab === 'news') { const r = await mk('news', {q: SK.sym + ' share NSE'}); pane.append(demoBadge(r.demo, r.error) || '', h('div', {class: 'card', style: 'padding:4px 12px'}, r.items.length ? r.items.map(n => h('div', {class: 'news'}, n.url ? h('a', {href: n.url, target: '_blank', rel: 'noopener'}, n.title) : h('span', {}, n.title), h('small', {}, [n.src, n.time].filter(Boolean).join(' · ')))) : emptyBox('news', 'খবর পাওয়া যায়নি'))); }
  };
  return draw();
}

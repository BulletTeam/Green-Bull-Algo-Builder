/* ---------- হোম / ড্যাশবোর্ড + টিকার ---------- */
async function homeRequest(path, body, timeout=60000) {
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), timeout);
  try {
    const opt = {cache:'no-store', signal:ctl.signal};
    if (body !== undefined) Object.assign(opt, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    const r = await fetch(path, opt), data = await r.json();
    if (!r.ok || !data || data.error || data.ok === false) throw new Error(data && data.error || 'HTTP ' + r.status);
    return data;
  } catch(e) {
    if (e.name === 'AbortError') throw new Error('Data request timed out — retry');
    throw e;
  } finally {clearTimeout(timer);}
}
function homePortfolio(r) {
  if (!r || r.error || r.ok === false || r.demo) return {v:'—',day:'—',sub:r && r.demo ? 'DEMO blocked' : 'Portfolio price unavailable',dsub:'No verified valuation'};
  if (r.empty) return {v:'—',day:'—',sub:'No holdings',dsub:'No positions to value'};
  const ok = n => typeof n === 'number' && Number.isFinite(n);
  return {v:ok(r.value)?inr(r.value):'—',day:ok(r.day)?inr(r.day):'—',
    sub:ok(r.value)?(ok(r.pnl_pct)?pctTxt(r.pnl_pct)+' total · ':'')+'Last stored close':'Portfolio price unavailable',
    dsub:ok(r.day)?'Last stored session · not live':'No verified session P&L'};
}
const HOME_INDEX_SYMBOLS={N50:'^NSEI',SEN:'^BSESN',BN:'^NSEBANK',FIN:'^FINNIFTY'};
function homeQuoteDate(value, minute=false){
  if(typeof value!=='string'||!(minute?/^\d{4}-\d{2}-\d{2} (?:[01]\d|2[0-3]):[0-5]\d$/:/^\d{4}-\d{2}-\d{2}$/).test(value))return false;
  const day=value.slice(0,10), time=Date.parse(day+'T00:00:00Z');
  return Number.isFinite(time)&&new Date(time).toISOString().slice(0,10)===day;
}
function homeTickerQuote(row){
  const source=row.source||row.src;
  return row.stale===false&&row.demo!==true&&(source==='upstox'||source==='db')&&homeQuoteDate(row.asof,true)
    &&Number.isFinite(row.ltp)&&row.ltp>0
    ?{sym:HOME_INDEX_SYMBOLS[row.sym],ltp:row.ltp,pct:Number.isFinite(row.pct)?row.pct:null,
      source,asof:row.asof,state:'observed_ticker'}:null;
}
function homeIndexEvidence(tickerItems,dailyItems){
  const index=new Map();
  for(const row of Array.isArray(dailyItems)?dailyItems:[]){
    if(!row||!['^NSEI','^BSESN','^NSEBANK','^INDIAVIX'].includes(row.sym))continue;
    if(row.demo===true||row.state==='demo_blocked'){
      index.set(row.sym,{sym:row.sym,state:'demo_blocked',ltp:null});continue;
    }
    const hasSource=['db','web'].includes(row.source), dated=homeQuoteDate(row.asof);
    if(row.state==='observed'&&hasSource&&dated&&Number.isFinite(row.ltp)&&row.ltp>0)
      index.set(row.sym,{sym:row.sym,state:'observed_daily',ltp:row.ltp,pct:Number.isFinite(row.pct)?row.pct:null,
        asof:row.asof,source:row.source,spark:Array.isArray(row.spark)&&row.spark.every(Number.isFinite)?row.spark:[]});
    else if(row.state==='stale'&&hasSource&&dated)
      index.set(row.sym,{sym:row.sym,state:'stale',asof:row.asof,source:row.source,ltp:null});
  }
  for(const row of Array.isArray(tickerItems)?tickerItems:[]){
    const sym=row&&HOME_INDEX_SYMBOLS[row.sym];
    if(!sym)continue;
    const current=homeTickerQuote(row);
    if(current)index.set(sym,current);
    else if(!index.has(sym)&&row.stale===true&&homeQuoteDate(row.asof,true)&&['db','upstox'].includes(row.source||row.src))
      index.set(sym,{sym,state:'stale',asof:row.asof,source:row.source||row.src,ltp:null});
  }
  return index;
}
let tickerPending=null, globalIndexPending=null;
function globalIndexRequest(){
  if(!globalIndexPending)globalIndexPending=homeRequest('/api/mkt/global',undefined,15000).finally(()=>{globalIndexPending=null;});
  return globalIndexPending;
}
function tickerRequest() {
  if (!tickerPending) tickerPending=homeRequest('/api/ticker',undefined,15000).finally(()=>{tickerPending=null;});
  return tickerPending;
}
async function loadTicker() {
  if(document.hidden)return;
  const box=$('#tick'); if(!box)return;
  try {
    const r=await tickerRequest(); box.replaceChildren();
    (r.items||[]).forEach(x=>{
      const quote=homeTickerQuote(x);
      box.append(h('div',{class:'tk',title:quote?quote.asof+' IST':''},h('small',{},x.name),
        quote?h('b',{},fmtP(quote.ltp),Number.isFinite(quote.pct)?h('i',{class:pctCls(quote.pct)},pctTxt(quote.pct)):null,
          h('u',{},quote.source==='upstox'?'UPSTOX':'DB')):h('b',{},x.stale===true?'Stale':'—')));
    });
  } catch(e){if(!box.children.length)box.append(h('div',{class:'tk'},'Ticker unavailable'));}
}
function spark(cv, ys, col) {
  const W = cv.clientWidth || 300, H = cv.clientHeight || 92, dpr = window.devicePixelRatio || 1; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H); if (!ys || ys.length < 2) return;
  const mn = Math.min(0, ...ys), mx = Math.max(0, ...ys), Y = v => 6 + (mx - v) / ((mx - mn) || 1) * (H - 12), X = i => i / (ys.length - 1) * (W - 2) + 1;
  const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, col + '66'); gr.addColorStop(1, col + '00');
  g.beginPath(); ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.lineTo(W, Y(0)); g.lineTo(0, Y(0)); g.closePath(); g.fillStyle = gr; g.fill();
  g.beginPath(); ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.strokeStyle = col; g.lineWidth = 2; g.shadowColor = col; g.shadowBlur = 8; g.stroke();
}
function renderHome() {
  const root = $('#t-home'); root.innerHTML = '';
  const A = LAST && LAST.stats && LAST.stats.all && LAST.stats.all.n ? LAST.stats.all : null;
  root.append(ptitle('Dashboard', 'বাজার, পোর্টফোলিও ও অ্যালগো — এক নজরে', h('button', {class: 'btn', on: {click: () => renderHome()}}, h('span', {html: ic('refresh')}), ' রিফ্রেশ')));
  if(META && META.info && META.info.market_only)root.append(h('div',{class:'note'},'MARKET ONLY · Option history not loaded · Load bounded backtest in Data Manager'));
  root.append(h('div', {class: 'herobn'}));
  const idx = h('div', {class: 'idx'}), g = h('div', {class: 'dgrid'}); root.append(idx, h('div', {style: 'height:12px'}), g);
  const cell = (cls, ...k) => { const d = h('div', {class: cls}, ...k); g.append(d); return d; }, skel = () => h('div', {class: 'skel', style: 'height:80px'});
  const sg = h('div', {class: 'sg c12', style: 'grid-column:1/-1'}); cell('c12', sg);
  const pv = {v: '—', sub: 'Loading portfolio…', day: '—', dsub: 'Checking stored prices…'};
  const kp = () => { sg.innerHTML = ''; sg.append(kpi('wallet', 'Portfolio Value', pv.v, pv.sub), kpi('pulse', 'Session P&L', pv.day, pv.dsub, 'p'), kpi('trophy', 'Win Rate (শেষ রান)', A && Number.isFinite(A.win) ? A.win.toFixed(1) + '%' : '—', A ? A.n + ' ট্রেড' : 'Run দিলে দেখা যাবে', 'y'), kpi('shield', 'Max Drawdown', A && Number.isFinite(A.dd_pct) ? A.dd_pct.toFixed(1) + '%' : '—', A ? inr(A.dd) : 'Run দিলে দেখা যাবে', 'r')); };
  kp();
  const chartC = cell('c8', h('div', {class: 'h2'}, 'লাইভ চার্ট'), liveChartCard({open: true, renderer: 'canvas', signals: false}));
  const heat = cell('c4', h('div', {class: 'h2'}, 'মার্কেট হিটম্যাপ'), skel());
  const gain = cell('c4', h('div', {class: 'h2'}, 'Top Gainers'), skel()), lose = cell('c4', h('div', {class: 'h2'}, 'Top Losers'), skel());
  const perf = cell('c4', h('div', {class: 'h2'}, 'Strategy Performance'));
  const ai = h('div', {class: 'card aibox'}, h('div', {class: 'airow'}, h('div', {class: 'aiart'}), h('div', {class: 'aitx'}, h('div', {class: 'h2', style: 'margin:0 0 6px'}, 'Green Bull AI Assistant'), h('div', {class: 'skel'}))));
  cell('c8', ai); const aitx = ai.querySelector('.aitx');
  const side = cell('c4'); side.append(h('div', {class: 'h2'}, 'Quick Actions'), h('div', {class: 'qa'},
    h('button', {on: {click: () => showTab('scan')}}, h('span', {html: ic('scan', 22)}), 'Scan Market'), h('button', {on: {click: () => { showTab('build'); setTimeout(() => $('#run').click(), 80); }}}, h('span', {html: ic('bolt', 22)}), 'Run Backtest'),
    h('button', {on: {click: () => showTab('build')}}, h('span', {html: ic('build', 22)}), 'Create Strategy'), h('button', {on: {click: () => showTab('mchart')}}, h('span', {html: ic('chart', 22)}), 'Open Chart')));
  const vol = cell('c4', h('div', {class: 'h2'}, 'হাই-ভলিউম স্টক'), skel()), sig = cell('c4', h('div', {class: 'h2'}, 'সাম্প্রতিক সিগন্যাল'), skel()), wl = cell('c4', h('div', {class: 'h2'}, 'ওয়াচলিস্ট'), skel());
  const algo = cell('c4', h('div', {class: 'h2'}, 'অ্যালগো স্ট্যাটাস'), skel()), evs = cell('c4', h('div', {class: 'h2'}, 'অ্যালার্ট ও ইভেন্ট'), skel());
  const eq = h('canvas', {class: 'spark'}); perf.append(h('div', {class: 'card', style: 'padding:10px 12px'}, eq, h('div', {class: 'note', style: 'margin:4px 0 0'}, A ? 'শেষ রানের ইকুইটি কার্ভ · Sharpe ' + (LAST.an && LAST.an.sharpe != null ? Number(LAST.an.sharpe).toFixed(2) : '—') : 'এখনও কোনো রান নেই — Algo Builder-এ ▶ Run দিন।')));
  setTimeout(() => { if (LAST && LAST.equity) spark(eq, LAST.equity, '#39ff8a'); }, 30);
  const body = (el, ...k) => { while (el.children.length > 1) el.lastChild.remove(); el.append(...k); };
  const rows = (items, f) => h('div', {class: 'card list2', style: 'padding:6px 12px'}, items.length ? items.map(f) : emptyBox('grid', 'কিছু নেই'));
  const indexNames = {'^NSEI':'NIFTY 50','^BSESN':'SENSEX','^NSEBANK':'BANK NIFTY','^INDIAVIX':'India VIX'};
  const drawIndices = (index, message) => {
    if(!idx.isConnected)return;
    idx.replaceChildren();
    Object.entries(indexNames).forEach(([key,name]) => {
      const x=index.get(key), valid=x&&Number.isFinite(x.ltp);
      const cv=valid&&x.spark&&x.spark.length>1?miniSpark(x.spark):null;
      if(cv)cv.style.width='100%';
      const origin=x&&(x.source==='db'?'Stored DB':x.source==='web'?'Daily web':x.source==='upstox'?'Upstox observation':null);
      const detail=origin&&x.asof?origin+' · '+x.asof+(x.asof.length>10?' IST':''):message;
      const label=x&&x.state==='stale'?'Stale observation':x&&x.state==='demo_blocked'?'Demo blocked':'Price unavailable';
      idx.append(h('div',{class:'card icard'},h('small',{},name),h('b',{},valid?fmtP(x.ltp):'—'),
        h('i',{class:valid&&Number.isFinite(x.pct)?pctCls(x.pct):''},valid?(Number.isFinite(x.pct)?pctTxt(x.pct):'Change unavailable'):label),
        h('small',{},detail),cv));
    });
  };
  drawIndices(new Map(),'Loading prices…');
  tickerRequest().catch(()=>({items:[]})).then(ticker=>{
    const index=homeIndexEvidence(ticker.items,[]);
    drawIndices(index,'Checking daily history…');
    if(!idx.isConnected||Object.keys(indexNames).every(sym=>Number.isFinite(index.get(sym)?.ltp)))return;
    return globalIndexRequest().then(daily=>drawIndices(homeIndexEvidence(ticker.items,daily.items),'No verified price observation'))
      .catch(()=>drawIndices(index,'Daily price unavailable'));
  });
  idx.after(h('div',{class:'note'},'Observation dates do not verify whether the market is open.'));
  const coverage=h('div',{class:'note dashboard-coverage'},'Checking local market data…');
  idx.after(coverage);
  const goData=()=>{DMS.tab='dc';showTab('data');};
  homeRequest('/api/data-center/status', undefined, 20000).then(r=>{
    const m=r.metrics||{}, f=n=>Number.isFinite(n)?n.toLocaleString('en-IN'):'unavailable';
    coverage.replaceChildren('Local equity coverage: '+f(m.stocks_with_prices)+' / '+f(m.active_stocks)+' · Daily candles: '+f(m.equity_candles)+' · '+(r.running?'Sync running':'Sync idle')+' ',
      h('button',{class:'btn s',on:{click:goData}},'Data Center'));
  }).catch(()=>coverage.replaceChildren('Data coverage could not be verified. ',h('button',{class:'btn s',on:{click:goData}},'Data Center')));
  homeRequest('/api/mkt/scan', {}).then(r => {
    if (!r.total || r.demo || !Array.isArray(r.rows)) throw new Error((r.errors||[])[0] || 'No verified local stock history — open Data Center');
    const d = demoBadge(r.demo, r.errors && r.errors[0]); if (d) root.querySelector('.ptitle h2').after(d);
    body(heat, h('div', {class: 'card', style: 'padding:10px'}, heatmap(r.sectors), h('div', {class: 'frow', style: 'margin-top:8px'}, h('span', {class: 'pill-s'}, h('i', {class: 'sdot g'}), r.breadth.adv + ' বাড়তি'), h('span', {class: 'pill-s'}, h('i', {class: 'sdot r'}), r.breadth.dec + ' কমতি'), h('span', {class: 'pill-s'}, r.breadth.buy + ' BUY / ' + r.breadth.sell + ' SELL')), h('div',{class:'note'},'Stored daily analysis · '+r.total+' / '+(r.universe_total??'—')+' covered')));
    const gl_ = (x, c) => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {class: c}, pctTxt(x.pct)));
    body(gain, h('div', {class: 'card list2', style: 'padding:6px 12px'}, r.gainers.map(x => gl_(x, 'up')))); body(lose, h('div', {class: 'card list2', style: 'padding:6px 12px'}, r.losers.map(x => gl_(x, 'dn'))));
    const hv = r.rows.filter(x => x.vol_ratio).sort((a, b) => b.vol_ratio - a.vol_ratio).slice(0, 5);
    body(vol, rows(hv, x => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {}, h('small', {style: 'color:var(--mut)'}, (x.vol / 1e5).toFixed(1) + 'L '), h('b', {class: x.vol_ratio > 1.5 ? 'up' : ''}, x.vol_ratio.toFixed(1) + '×')))));
    const sg_ = r.rows.filter(x => x.signal === 'BUY' || x.signal === 'SELL').sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct)).slice(0, 6);
    body(sig, rows(sg_, x => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {}, sigPill(x.signal)))));
    aitx.append(h('ul', {}, r.insight.map(t => h('li', {}, t))), h('div', {class: 'frow', style: 'margin-top:10px'}, h('button', {class: 'btn p', on: {click: () => { SAI.mode = 'ask'; showTab('sai'); }}}, h('span', {html: ic('ai')}), ' Screen AI-তে জিজ্ঞেস করুন')), h('div', {class: 'note', style: 'margin:6px 0 0'}, 'গণনা-করা সূচক থেকে নিয়ম-ভিত্তিক সারাংশ; বিনিয়োগ পরামর্শ নয়।'));
    { const q = h('input', {placeholder: 'Ask anything about markets, strategies or analysis…'}), go = () => { if (q.value.trim()) { const t = q.value.trim(); q.value = ''; GBAI.sub = 'chat'; showTab('sai'); omniAsk(t); } };
      q.addEventListener('keydown', e => { if (e.key === 'Enter') go(); }); aitx.append(h('div', {class: 'aibar'}, q, h('button', {on: {click: go}, 'aria-label': 'Send'}, h('span', {html: ic('send') || '➤'})))); }
    ai.querySelector('.skel') && ai.querySelector('.skel').remove();
    homeRequest('/api/watchlist/list', {}).then(w => { const q = {}; r.rows.forEach(x => q[x.sym] = x); const syms = [...new Set((w.items || []).flatMap(l => l.symbols.map(s => (s.symbol || s).toUpperCase())))].slice(0, 8);
      body(wl, syms.length ? rows(syms, s => { const x = q[s]; return h('div', {class: 'rowl', on: {click: () => openMChart(s)}}, h('span', {}, s), x ? h('span', {}, h('small', {style: 'color:var(--mut)'}, fmtP(x.ltp) + ' '), h('b', {class: pctCls(x.pct)}, pctTxt(x.pct))) : h('small', {style: 'color:var(--mut)'}, 'ইউনিভার্সের বাইরে')); }) : h('div', {class: 'card'}, emptyBox('star', 'ওয়াচলিস্ট খালি', 'Settings/Profile → Portfolio ও Watchlist থেকে যোগ করুন।'))); }).catch(()=>body(wl,h('div',{class:'card'},emptyBox('warn','Watchlist unavailable','Refresh to retry'))));
  }).catch(e => { [heat,gain,lose,vol,sig].forEach(el=>body(el,h('div',{class:'card'},emptyBox('warn','Data unavailable',String(e)))));
    const sk=ai.querySelector('.skel'); if(sk) sk.remove();
    aitx.append(h('div',{class:'note'},'Market analysis unavailable: '+e.message),h('button',{class:'btn',on:{click:()=>showTab('sai')}},'Open AI'));
    body(wl,h('div',{class:'card'},emptyBox('warn','Watchlist quotes unavailable','Market history required')));
  });
  homeRequest('/api/mkt/portfolio', {}).then(r=>{Object.assign(pv,homePortfolio(r));kp();}).catch(e=>{Object.assign(pv,homePortfolio(null),{sub:e.message});kp();});
  Promise.all([homeRequest('/api/vault/list', {}), homeRequest('/api/paper/status'), homeRequest('/api/alerts/events?limit=6'), homeRequest('/api/alerts/rules')]).then(([v, p, e, ar]) => {
    const live = p && p.status && p.status !== 'idle';
    body(algo, h('div', {class: 'card', style: 'padding:10px 12px'}, h('div', {class: 'kv'}, h('span', {}, 'পেপার/লাইভ সেশন'), h('span', {}, live ? badge(String(p.status).toUpperCase(), 'ok') : badge('নিষ্ক্রিয়', 'off')), h('span', {}, 'সংরক্ষিত স্ট্র্যাটেজি'), h('span', {}, (v.items || []).length), h('span', {}, 'অ্যালার্ট নিয়ম (সক্রিয়)'), h('span', {}, ar.items.filter(r => r.enabled).length)),
      (v.items || []).slice(0, 3).map(it => h('div', {class: 'rowl'}, h('span', {}, (it.pinned ? '★ ' : '') + it.name), h('small', {style: 'color:var(--mut)'}, it.folder)))));
    body(evs, h('div', {class: 'card', style: 'padding:4px 12px'}, e.items.length ? e.items.map(x => h('div', {class: 'ev'}, h('i', {class: 'sdot ' + ({critical: 'r', warning: 'y'}[x.severity] || 'g')}), h('div', {}, x.title.slice(0, 80), h('small', {}, tsFmt(x.ts))))) : emptyBox('bell', 'কোনো সাম্প্রতিক অ্যালার্ট নেই'), h('div', {class: 'note'}, 'অর্থনৈতিক ইভেন্ট ক্যালেন্ডারের কোনো ডেটা-উৎস নেই; এখানে শুধু আপনার অ্যালার্ট/অ্যালগো ইভেন্ট আসে।')));
  }).catch(e => { [algo,evs].forEach(el=>body(el,h('div',{class:'card'},emptyBox('warn','Status unavailable',e.message)))); });
}

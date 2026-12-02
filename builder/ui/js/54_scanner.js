/* ---------- Market Scanner ---------- */
const SC = {tab: 'pre', sector: 'All', signal: 'ALL', rsi_min: '', rsi_max: '', adx_min: '', above_ema: 0, q: '', data: null, sort: 'pct', dir: -1};
const SC_TABS = [['pre', 'Predefined'], ['cus', 'Custom'], ['ai', 'AI'], ['sec', 'Sector']];
const SC_PRE = {pre: [['সব', {signal: 'ALL'}], ['BUY সিগন্যাল', {signal: 'BUY'}], ['SELL সিগন্যাল', {signal: 'SELL'}], ['ওভারসোল্ড (RSI<30)', {signal: 'ALL', rsi_max: 30}], ['ওভারবট (RSI>70)', {signal: 'ALL', rsi_min: 70}], ['শক্তিশালী ট্রেন্ড (ADX>25)', {signal: 'ALL', adx_min: 25}]]};
async function renderScanner() {
  const root = $('#t-scan'); root.innerHTML = '';
  const body = h('div', {}); root.append(body);
  let generation=0, failure=null, page=0;
  const PAGE_SIZE=25;
  const draw = () => {
    body.innerHTML = '';
    const d = SC.data;
    body.append(mhead('🔎 Market Scanner', d && d.demo, d && d.errors && d.errors[0]));
    body.append(tabs(SC_TABS, SC.tab, k => { SC.tab = k; draw(); }));
    const fl = h('div', {class: 'card fl'});
    const inp = (l, k, w) => h('label', {}, l, h('input', {value: SC[k], style: 'width:' + (w || 60) + 'px', on: {change: e => SC[k] = e.target.value}}));
    if (SC.tab === 'pre') {
      fl.append(h('div', {class: 'chips'}, SC_PRE.pre.map(([l, p]) => h('button', {class: 'chipb', on: {click: () => { Object.assign(SC, {signal: 'ALL', rsi_min: '', rsi_max: '', adx_min: ''}, p); run(); }}}, l))));
    } else if (SC.tab === 'cus') {
      fl.append(h('div', {class: 'frow'}, inp('RSI ≥', 'rsi_min'), inp('RSI ≤', 'rsi_max'), inp('ADX ≥', 'adx_min'),
        h('label', {}, 'দাম EMA-র উপরে', h('select', {on: {change: e => SC.above_ema = +e.target.value}}, [[0, 'যেকোনো'], [20, 'EMA20'], [50, 'EMA50']].map(([v, l]) => h('option', {value: v, selected: v == SC.above_ema}, l)))),
        h('label', {}, 'সিগন্যাল', h('select', {on: {change: e => SC.signal = e.target.value}}, ['ALL', 'BUY', 'SELL', 'NEUTRAL'].map(v => h('option', {value: v, selected: v === SC.signal}, v)))),
        h('button', {class: 'btn', on: {click: run}}, 'স্ক্যান')));
    } else if (SC.tab === 'ai') {
      fl.append(h('div', {class: 'note'}, 'বাজারের নিয়ম-ভিত্তিক সারাংশ (গণনা-করা সংখ্যা থেকে):'), h('ul', {class: 'ins'}, ((d && d.insight) || []).map(x => h('li', {}, x))),
        h('button', {class: 'btn', on: {click: () => openOmniAI()}}, 'Omni-AI-তে জিজ্ঞাসা করুন'));
    } else {
      fl.append(h('div', {class: 'chips'}, ['All'].concat(d ? d.sectors.map(s => s.name) : []).map(s => h('button', {class: 'chipb' + (SC.sector === s ? ' on' : ''), on: {click: () => { SC.sector = s; run(); }}}, s))));
    }
    body.append(fl);
    if (failure) {body.append(emptyBox('warn','Scanner request failed',failure),h('button',{class:'btn',on:{click:run}},'Retry'));return;}
    if (!d) { body.append(h('div', {class: 'note'}, 'Loading stored stock prices…')); return; }
    body.append(h('div',{class:'note'},'Scanned '+d.total+' · Eligible '+(d.eligible_symbols??'—')+' / '+(d.universe_total??'—')+' · History '+(d.history_symbols??'—')+' · '+(d.asof||'No verified date')+' · '+(d.elapsed_ms??'—')+' ms · '+(d.cached?'Cached':'Computed')+' · Stored daily'));
    if (d.demo || !d.total && !d.eligible_symbols) {
      body.append(emptyBox('warn','No verified scanner data',(d.errors||[])[0]||'Recent daily history required'),h('button',{class:'btn',on:{click:run}},'Retry'));return;
    }
    body.append(h('div', {class: 'sg'},
      h('div', {class: 'st'}, h('div', {}, h('small', {}, 'বাড়তি / কমতি'), h('b', {}, d.breadth.adv + ' / ' + d.breadth.dec))),
      h('div', {class: 'st'}, h('div', {}, h('small', {}, 'BUY / SELL'), h('b', {}, d.breadth.buy + ' / ' + d.breadth.sell)))));
    const cols = [['sym', 'স্টক'], ['ltp', 'দাম'], ['pct', '%'], ['rsi', 'RSI'], ['adx', 'ADX'], ['signal', 'সিগন্যাল'], ['trend', 'ট্রেন্ড']];
    const rows = d.rows.slice().sort((a, b) => { const x = a[SC.sort], y = b[SC.sort]; return (x > y ? 1 : x < y ? -1 : 0) * SC.dir; });
    const pages=Math.max(1,Math.ceil(rows.length/PAGE_SIZE)); page=Math.min(page,pages-1);
    const visible=rows.slice(page*PAGE_SIZE,(page+1)*PAGE_SIZE);
    body.append(h('div',{class:'frow'},h('small',{class:'note'},(rows.length? page*PAGE_SIZE+1:0)+'–'+Math.min((page+1)*PAGE_SIZE,rows.length)+' / '+rows.length+' stocks'),h('button',{class:'btn s',disabled:page===0,on:{click:()=>{page--;draw();}}},'Previous'),h('button',{class:'btn s',disabled:page+1>=pages,on:{click:()=>{page++;draw();}}},'Next')));
    body.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, cols.concat([['spark', '30d']]).map(([k, l]) => h('th', {on: {click: () => { SC.dir = SC.sort === k ? -SC.dir : -1; SC.sort = k; page=0;draw(); }}}, l + (SC.sort === k ? (SC.dir < 0 ? ' ▼' : ' ▲') : ''))))),
      h('tbody', {}, visible.map(r => h('tr', {on: {click: () => openMChart(r.sym)}}, h('td', {}, h('b', {}, r.sym), h('small', {}, r.sector+' · '+(r.asof||'date unavailable'))), h('td', {}, fmtP(r.ltp)), h('td', {class: pctCls(r.pct)}, pctTxt(r.pct)),
        h('td', {}, r.rsi == null ? '—' : r.rsi.toFixed(0)), h('td', {}, r.adx == null ? '—' : r.adx.toFixed(0)), h('td', {}, sigPill(r.signal)), h('td', {class: r.trend === 'UP' ? 'up' : 'dn'}, r.trend === 'UP' ? '▲' : '▼'), h('td', {}, miniSpark(r.spark))))))),
      rows.length ? null : h('div', {class: 'note', style: 'padding:10px'}, 'শর্তে কোনো স্টক মেলেনি।'));
    body.append(h('div', {class: 'hgrid'},
      h('div', {}, h('div', {class: 'h2'}, '🟩 সেক্টর হিটম্যাপ'), heatmap(d.sectors)),
      h('div', {}, h('div', {class: 'h2'}, '🚀 টপ গেইনার / লুজার'), h('div', {class: 'card', style: 'padding:6px 12px'},
        d.gainers.map(r => h('div', {class: 'rowl', on: {click: () => openMChart(r.sym)}}, h('span', {}, r.sym), h('span', {class: 'up'}, pctTxt(r.pct)))),
        h('hr', {style: 'border:0;border-top:1px solid #1fff7222;margin:4px 0'}),
        d.losers.map(r => h('div', {class: 'rowl', on: {click: () => openMChart(r.sym)}}, h('span', {}, r.sym), h('span', {class: 'dn'}, pctTxt(r.pct))))))));
    body.append(aiScanCard(rows.map(r => r.sym)));
    body.append(h('div', {class: 'note'}, 'সিগন্যাল নিয়ম: BUY = EMA20>EMA50 ও RSI>50 ও MACD হিস্টো>0; SELL = তিনটিই উল্টো; নইলে HOLD। দৈনিক বন্ধ-দামে গণনা। এটি বিনিয়োগ পরামর্শ নয়।'));
  };
  const run = async () => {
    const gen=++generation; SC.data=null; failure=null; page=0; draw();
    try {
      const d=await homeRequest('/api/mkt/scan',{sector:SC.sector,signal:SC.signal,rsi_min:SC.rsi_min,rsi_max:SC.rsi_max,adx_min:SC.adx_min,above_ema:SC.above_ema,q:SC.q});
      if(!Array.isArray(d.rows)||!d.breadth) throw new Error('Invalid scanner response');
      if(gen!==generation||!body.isConnected)return;
      SC.data=d;
    } catch(e) {if(gen!==generation||!body.isConnected)return;failure=e.message;}
    draw();
  };
  draw(); run();
}

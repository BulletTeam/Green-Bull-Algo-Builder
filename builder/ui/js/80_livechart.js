/* ---------- লাইভ চার্ট (SSE + TradingView Lightweight Charts v4.2.3, CDN; ব্যর্থ হলে canvas ফলব্যাক) ---------- */
const LW_URLS = ['https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js',
                 'https://cdnjs.cloudflare.com/ajax/libs/lightweight-charts/4.2.3/lightweight-charts.standalone.production.js'];
let LW_P = null;
function loadLW() {
  if (window.LightweightCharts) return Promise.resolve(true);
  if (LW_P) return LW_P;
  LW_P = new Promise(res => {
    let i = 0;
    const next = () => { if (i >= LW_URLS.length) { res(false); return; }
      const sc = document.createElement('script'); sc.src = LW_URLS[i++]; sc.crossOrigin = 'anonymous';
      sc.onload = () => res(!!window.LightweightCharts); sc.onerror = () => { sc.remove(); next(); }; document.head.append(sc); };
    next(); setTimeout(() => res(!!window.LightweightCharts), 12000);
  });
  return LW_P;
}
function fmtP(x) { return typeof x !== 'number' || !Number.isFinite(x) ? '—' : x.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
/* অভিন্ন চার্ট-র‍্যাপার: LW বা canvas — দুটোর ইন্টারফেস একই */
const okNum = v => typeof v === 'number' && isFinite(v);
const okBar = b => b && okNum(b.time) && okNum(b.open) && okNum(b.high) && okNum(b.low) && okNum(b.close) && b.low > 0 && b.high >= Math.max(b.open,b.close,b.low) && b.low <= Math.min(b.open,b.close);
function makeChartWrap(el, lw) {
  const BARS = new Map(), IND = new Map(); let MK = [];
  const sorted = () => [...BARS.values()].sort((a, b) => a.time - b.time);
  if (lw) {
    const chart = LightweightCharts.createChart(el, {
      layout: {background: {type: 'solid', color: 'transparent'}, textColor: '#9fb7aa', fontSize: 11},
      grid: {vertLines: {color: 'rgba(46,226,125,0.06)'}, horzLines: {color: 'rgba(46,226,125,0.08)'}},
      crosshair: {mode: 1, vertLine: {color: '#2ee27d66', labelBackgroundColor: '#13a352'}, horzLine: {color: '#2ee27d66', labelBackgroundColor: '#13a352'}},
      rightPriceScale: {borderColor: '#1b2c23'}, timeScale: {borderColor: '#1b2c23', timeVisible: true, secondsVisible: false, rightOffset: 4},
      handleScroll: true, handleScale: true, width: el.clientWidth, height: el.clientHeight});
    const cs = chart.addCandlestickSeries({upColor: '#2ee27d', downColor: '#ff5a67', borderUpColor: '#2ee27d', borderDownColor: '#ff5a67', wickUpColor: '#2ee27d', wickDownColor: '#ff5a67'});
    const lines = new Map(); let last = 0;
    let fitted = false, lastW = 0;
    const refit = () => { if (el.clientWidth > 40 && el.clientHeight > 40) { try { chart.applyOptions({width: el.clientWidth, height: el.clientHeight}); chart.timeScale().fitContent(); fitted = true; } catch (e) {} } };
    const ro = new ResizeObserver(() => { const w = el.clientWidth; try { chart.applyOptions({width: w, height: el.clientHeight}); } catch (e) {} if (!fitted || (lastW < 40 && w >= 40)) refit(); lastW = w; }); ro.observe(el);
    const line = (id, color) => { if (!lines.has(id)) lines.set(id, chart.addLineSeries({color, lineWidth: id.startsWith('st_') ? 2 : 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false})); return lines.get(id); };
    const api_ = {
      kind: 'lw',
      setData(bars) { BARS.clear(); bars.filter(okBar).forEach(b => BARS.set(b.time, b)); cs.setData(sorted()); last = bars.length ? bars[bars.length - 1].time : 0; fitted = false; refit(); setTimeout(refit, 250); setTimeout(refit, 1200); },
      update(bars) { let dirty = false; bars.filter(okBar).forEach(b => { BARS.set(b.time, b); if (b.time >= last) { try { cs.update(b); last = b.time; } catch (e) { dirty = true; } } else dirty = true; });
        if (dirty) { cs.setData(sorted()); lines.forEach((s, id) => s.setData(indArr(id))); } },
      setInd(id, color, data) { IND.set(id, new Map(data.filter(d => okNum(d.value)).map(d => [d.time, d.value]))); line(id, color).setData(indArr(id)); },
      updInd(id, color, pts) { const m = IND.get(id) || new Map(); IND.set(id, m); const s = line(id, color); let dirty = false;
        pts.forEach(p => { if (!okNum(p.value)) m.delete(p.time); else m.set(p.time, p.value); try { s.update(p.value == null ? {time: p.time} : p); } catch (e) { dirty = true; } }); if (dirty) s.setData(indArr(id)); },
      setMarkers(mk) { MK = mk; cs.setMarkers([...mk].sort((a, b) => a.time - b.time)); },
      addMarkers(mk) { MK = MK.concat(mk); cs.setMarkers([...MK].sort((a, b) => a.time - b.time)); },
      probe() { const b = sorted(); if (!b.length) return true; const lb = b[b.length - 1], y = cs.priceToCoordinate(lb.close), x = chart.timeScale().timeToCoordinate(lb.time); return y != null && isFinite(y) && x != null && isFinite(x) && x >= 0 && x <= el.clientWidth + 4 && y >= 0 && y <= el.clientHeight; },
      dump() { return {bars: sorted(), ind: new Map([...IND].map(([k, m]) => [k, [...m.entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value}))])), mk: MK}; },
      destroy() { try { ro.disconnect(); chart.remove(); } catch (e) {} }
    };
    const indArr = id => [...(IND.get(id) || new Map()).entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value}));
    return api_;
  }
  /* canvas ফলব্যাক — CDN না এলেও চার্ট দেখায় */
  const cv = document.createElement('canvas'); el.append(cv); let view = 90, off = 0;
  const draw = () => {
    const dpr = window.devicePixelRatio || 1, W = el.clientWidth, H = el.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
    const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
    const all = sorted(); if (!all.length || W < 90 || H < 50) return;
    off = Math.min(Math.max(0,off),Math.max(0,all.length-1));
    const end = all.length - off, bars = all.slice(Math.max(0, end - view), end), PW = 68, cw = (W - PW) / Math.max(bars.length, 1);
    let lo = Math.min(...bars.map(b => b.low)), hi = Math.max(...bars.map(b => b.high)); const pad = (hi - lo) * .06 || 1; lo -= pad; hi += pad;
    const y = v => 6 + (hi - v) / (hi - lo) * (H - 28), t0 = bars[0].time, idx = new Map(bars.map((b, i) => [b.time, i]));
    g.strokeStyle = 'rgba(46,226,125,.08)'; g.fillStyle = '#7f948a'; g.font = '10px sans-serif';
    for (let k = 0; k <= 5; k++) { const v = lo + (hi - lo) * k / 5, yy = y(v); g.beginPath(); g.moveTo(0, yy); g.lineTo(W - PW, yy); g.stroke(); g.fillText(v.toFixed(1), W - PW + 4, yy + 3); }
    bars.forEach((b, i) => { const x = i * cw + cw / 2, up = b.close >= b.open; g.strokeStyle = g.fillStyle = up ? '#2ee27d' : '#ff5a67';
      g.beginPath(); g.moveTo(x, y(b.high)); g.lineTo(x, y(b.low)); g.stroke(); const yo = y(b.open), yc = y(b.close); g.fillRect(x - cw * .35, Math.min(yo, yc), cw * .7, Math.max(1, Math.abs(yo - yc))); });
    IND.forEach((m, id) => { g.strokeStyle = id === 'st_up' ? '#2ee27d' : id === 'st_dn' ? '#ff5a67' : (LINE_COL[id] || '#f5c542'); g.beginPath(); let st = false;
      bars.forEach((b, i) => { const v = m.get(b.time); if (v == null) { st = false; return; } const x = i * cw + cw / 2; if (!st) { g.moveTo(x, y(v)); st = true; } else g.lineTo(x, y(v)); }); g.stroke(); });
    MK.forEach(m => { const i = idx.get(m.time); if (i == null) return; const x = i * cw + cw / 2, b = bars[i]; g.fillStyle = m.color;
      if (m.shape === 'arrowUp') { const yy = y(b.low) + 4; g.beginPath(); g.moveTo(x, yy); g.lineTo(x - 5, yy + 9); g.lineTo(x + 5, yy + 9); g.fill(); }
      else if (m.shape === 'arrowDown') { const yy = y(b.high) - 4; g.beginPath(); g.moveTo(x, yy); g.lineTo(x - 5, yy - 9); g.lineTo(x + 5, yy - 9); g.fill(); }
      else { g.beginPath(); g.arc(x, y((b.high + b.low) / 2), 3, 0, 7); g.fill(); } });
    g.fillStyle = '#7f948a'; const fm = t => { const d = new Date(t * 1000); return String(d.getUTCDate()).padStart(2,'0')+'/'+String(d.getUTCMonth()+1).padStart(2,'0')+' '+String(d.getUTCHours()).padStart(2,'0')+':'+String(d.getUTCMinutes()).padStart(2,'0'); };
    [0, .5, 1].forEach(f => { const b = bars[Math.min(bars.length - 1, Math.floor(f * (bars.length - 1)))]; g.fillText(fm(b.time), Math.max(0, f * (W - PW) - 12), H - 4); });
  };
  const LINE_COL = {}; let dr = 0; const sched = () => { cancelAnimationFrame(dr); dr = requestAnimationFrame(draw); };
  let px = null; cv.addEventListener('pointerdown', e => { px = e.clientX; }); cv.addEventListener('pointerup', () => { px = null; });
  cv.addEventListener('pointermove', e => { if (px == null) return; const dx = e.clientX - px; if (Math.abs(dx) > 6) { off = Math.max(0, off + (dx > 0 ? 1 : -1) * Math.ceil(Math.abs(dx) / 12)); px = e.clientX; sched(); } });
  cv.addEventListener('wheel', e => { e.preventDefault(); view = Math.max(20, Math.min(400, view + (e.deltaY > 0 ? 10 : -10))); sched(); }, {passive: false});
  const ro = new ResizeObserver(sched); ro.observe(el);
  return {kind: 'canvas',
    setData(bars) { BARS.clear(); off=0; bars.filter(okBar).forEach(b => BARS.set(b.time, b)); sched(); }, update(bars) { bars.filter(okBar).forEach(b => BARS.set(b.time, b)); sched(); },
    setInd(id, color, data) { LINE_COL[id] = color; IND.set(id, new Map(data.map(d => [d.time, d.value]))); sched(); },
    updInd(id, color, pts) { LINE_COL[id] = color; const m = IND.get(id) || new Map(); IND.set(id, m); pts.forEach(p => p.value == null ? m.delete(p.time) : m.set(p.time, p.value)); sched(); },
    setMarkers(mk) { MK = mk; sched(); }, addMarkers(mk) { MK = MK.concat(mk); sched(); }, destroy() { ro.disconnect(); cv.remove(); }};
}
function liveChartCard(o) {
  const bs = (META && META.info && META.info.base) || 5, tfs = [...new Set([1, 3, 5, 10, 15, 30, 60].filter(x => x % bs === 0).concat([bs, bs * 2]))].sort((a, b) => a - b);
  o = Object.assign({symbol: (META && META.info && META.info.inst) || 'BN', tf: tfs.find(x => x >= 5) || bs, feed: 'auto', days: 5, open: true}, o || {});
  const ST = {es: null, chart: null, hist: null, prevClose: null, gen: 0};
  const bSym = h('span', {class: 'lbadge'}, o.symbol), bTf = h('span', {class: 'lbadge'}, o.tf + 'm'), bFeed = h('span', {class: 'lbadge'}, '…');
  const ltp = h('span', {class: 'lltp'}, '—'), chg = h('span', {class: 'lchg'}, '');
  const sum = h('summary', {}, h('span', {html: ic('chart', 16)}), bSym, bTf, bFeed, h('span', {style: 'font-size:10px;color:var(--mut)'}, 'IST'), ltp, chg);
  const box = h('div', {class: 'lbox'}), stat = h('div', {class: 'lstat'}, ''), empty = h('div',{class:'chart-empty'},'Loading candles…');
  const asof = h('div',{class:'note chart-asof'},'Awaiting price timestamp');
  let lastMeta=null;
  const selS = h('select', {}, ['BN', 'N50', 'FIN', 'SEN'].map(x => h('option', {value: x, selected: x === o.symbol}, x)));
  const selT = h('select', {}, tfs.map(x => h('option', {value: x, selected: x === +o.tf}, x + ' মিনিট')));
  const selF = h('select', {}, [['auto', 'Auto'], ['upstox', 'Upstox লাইভ'], ['replay', 'রিপ্লে (ডেমো)'], ['db', 'শুধু ডেটাবেস']].map(([v, t]) => h('option', {value: v, selected: v === o.feed}, t)));
  const ovs = {ema20: ['EMA 20', true], ema50: ['EMA 50', true], st: ['Supertrend', true]};
  const ovc = Object.entries(ovs).map(([k, [t, on]]) => { const c = h('input', {type: 'checkbox', checked: on}); c.dataset.k = k; c.addEventListener('change', start); return h('label', {}, c, t); });
  const ctl = h('div', {class: 'lctl'}, selS, selT, selF, ovc, h('button', {class: 'btn s', on: {click: start}}, '↻'));
  const card = h('details', {class: 'lcard', open: o.open}, sum, h('div', {class: 'lbody'}, ctl, box, asof, stat));
  const setStat = (t, on) => { stat.innerHTML = ''; stat.append(h('span', {class: 'lst-dot' + (on ? ' on' : '')}), t || ''); };
  const stop = () => { ST.gen++; if (ST.es) { ST.es.close(); ST.es = null; } };
  const showLtp = (v, pc) => { ltp.textContent = fmtP(v); chg.textContent=''; if (Number.isFinite(pc) && pc>0 && Number.isFinite(v)) { const d = v - pc, p = d / pc * 100; chg.textContent = (d >= 0 ? '▲ ' : '▼ ') + Math.abs(d).toFixed(2) + ' (' + (d >= 0 ? '+' : '') + p.toFixed(2) + '%)'; chg.className = 'lchg ' + (d >= 0 ? 'up' : 'dn'); } };
  async function start() {
    stop(); const gen = ST.gen;
    if (ST.chart) { ST.chart.destroy(); ST.chart = null; } box.replaceChildren();
    lastMeta=null; bFeed.textContent='LOADING'; showLtp(null,null); asof.textContent='Awaiting price timestamp';
    empty.textContent='Loading candles…'; empty.hidden=false; box.append(empty);
    setStat('চার্ট লোড হচ্ছে…', false);
    const lw = o.renderer === 'canvas' ? false : await loadLW(); if (gen !== ST.gen || !card.isConnected) return;
    try { ST.chart = makeChartWrap(box, lw); } catch(e) {box.replaceChildren(empty);ST.chart=makeChartWrap(box,false);}
    box.append(empty);
    let cfg = ''; if(o.signals!==false){try { cfg = (await api('/api/chart/cfg', {settings: S})).cfg; } catch (e) {}}
    if(gen!==ST.gen || !card.isConnected || !card.open)return;
    const ov = ['ema:20', 'ema:50', 'st:10:3'].filter((x, i) => ovc[i].querySelector('input').checked).join(',');
    const url = '/api/chart/stream?symbol=' + selS.value + '&tf=' + selT.value + '&feed=' + selF.value + '&days=' + o.days + '&ov=' + encodeURIComponent(ov) + (cfg ? '&cfg=' + cfg : '') + (o.signals===false?'&signals=0':'');
    bSym.textContent = selS.value; bTf.textContent = selT.value + 'm';
    const es = new EventSource(url); ST.es = es; const cols = {};
    const showMeta = d => {lastMeta=d; bFeed.textContent=d.source==='replay'?'REPLAY':d.source==='upstox'?'UPSTOX':'DB';
      asof.textContent=(d.asof?'As of '+d.asof+' IST':'No verified candle timestamp')+' · '+(d.market_status||'Market status unavailable')+(d.stale?' · STALE':'');};
    const failChart = msg => {setStat(msg,false); if(!lastMeta){empty.hidden=false;empty.textContent=msg; bFeed.textContent='UNAVAILABLE';}};
    es.addEventListener('history', e => { if (gen !== ST.gen) return; const d = JSON.parse(e.data); ST.prevClose = d.prev_close;
      showMeta(d); bTf.textContent = d.tf + 'm';
      const bars=(d.bars||[]).filter(okBar); ST.chart.setData(bars); (d.ind||[]).forEach(i=>{cols[i.id]=i.color;ST.chart.setInd(i.id,i.color,i.data||[]);});
      empty.hidden=bars.length>0; empty.textContent=d.note||'No verified candles — select DB or open Data Center'; showLtp(bars.length?bars[bars.length-1].close:null,d.prev_close);
      if (ST.chart.kind === 'lw') setTimeout(() => { if (gen !== ST.gen || !ST.chart || ST.chart.kind !== 'lw') return; let ok = true; try { ok = ST.chart.probe(); } catch (e) { ok = false; }
        if (!ok) { const dm = ST.chart.dump(); ST.chart.destroy(); box.innerHTML = ''; ST.chart = makeChartWrap(box, false); ST.chart.setData(dm.bars); dm.ind.forEach((v, k) => ST.chart.setInd(k, cols[k] || '#2ee27d', v)); if (dm.mk.length) ST.chart.setMarkers(dm.mk); setStat('LW চার্ট আঁকতে পারেনি — ইন-বিল্ট চার্টে দেখানো হচ্ছে', true); } }, 700);
      setStat(d.note || (bars.length ? bars.length+' verified-format candles · '+(d.feed==='upstox'?'Upstox polling':'Stored history') : 'No verified candles'), bars.length>0 && !d.stale);
      if(d.feed==='db' && o.signals===false){es.close(); if(ST.es===es)ST.es=null;} });
    es.addEventListener('bar', e => { if (gen !== ST.gen) return; const d = JSON.parse(e.data), bars=(d.bars||[]).filter(okBar); if(!bars.length)return; ST.chart.update(bars); (d.ind||[]).forEach(i => { cols[i.id] = i.color; ST.chart.updInd(i.id, i.color, i.points||[]); }); empty.hidden=true;showMeta(d);showLtp(d.ltp, d.prev_close || ST.prevClose);setStat(d.stale?'Last available candle is stale':'Candles received',!d.stale); });
    es.addEventListener('signals', e => { if (gen !== ST.gen) return; const d = JSON.parse(e.data); d.append ? ST.chart.addMarkers(d.markers) : ST.chart.setMarkers(d.markers); });
    es.addEventListener('status', e => { if (gen !== ST.gen) return; const msg=JSON.parse(e.data).msg; if(msg)failChart(msg); });
    es.onerror = () => { if (gen === ST.gen) failChart('Chart connection interrupted — retry / select DB'); };
  }
  const watch = setInterval(() => { if (!card.isConnected) { stop(); if (ST.chart) { ST.chart.destroy(); ST.chart = null; } clearInterval(watch); } }, 3000);
  card.addEventListener('toggle', () => { if (card.open && !ST.es && !ST.chart) start(); else if(!card.open){stop();if(ST.chart){ST.chart.destroy();ST.chart=null;}} });
  selS.addEventListener('change', start); selT.addEventListener('change', start); selF.addEventListener('change', start);
  card.start = start; card.stop = () => {stop();if(ST.chart){ST.chart.destroy();ST.chart=null;}}; if (o.open) setTimeout(()=>{if(!ST.es && !ST.chart)start();}, 50);
  return card;
}
function chartCmd(text) {
  const m = String(text || '').trim().match(/^\/?(?:chart|চার্ট)\s*([A-Za-z0-9]+)?\s*(\d+)?\s*(?:m|মি)?/i); if (!m) return null;
  const sym = (m[1] || '').toUpperCase(), a = {BANKNIFTY: 'BN', NIFTY: 'N50', NIFTY50: 'N50', FINNIFTY: 'FIN', SENSEX: 'SEN'}[sym] || sym;
  return liveChartCard({symbol: ['BN', 'N50', 'FIN', 'SEN'].includes(a) ? a : undefined, tf: m[2] ? +m[2] : 5});
}



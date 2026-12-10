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
const okBar = b => b && Number.isSafeInteger(b.time) && okNum(b.open) && okNum(b.high) && okNum(b.low) && okNum(b.close) && b.low > 0 && b.high >= Math.max(b.open,b.close,b.low) && b.low <= Math.min(b.open,b.close);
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
      screenshot:()=>chart.takeScreenshot(),
      dump() { return {bars: sorted(), ind: new Map([...IND].map(([k, m]) => [k, [...m.entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value}))])), mk: MK}; },
      destroy() { try { ro.disconnect(); chart.remove(); } catch (e) {} }
    };
    const indArr = id => [...(IND.get(id) || new Map()).entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value}));
    return api_;
  }
  /* canvas ফলব্যাক — CDN না এলেও চার্ট দেখায় */
  const cv = document.createElement('canvas');cv.setAttribute('role','img');cv.setAttribute('aria-label','Market history chart');el.append(cv); let view = 90, off = 0;
  const draw = () => {
    const dpr = Math.min(window.devicePixelRatio || 1,2), W = el.clientWidth, H = el.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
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
  const LINE_COL={};let dr=0;const sched=()=>{if(!dr)dr=requestAnimationFrame(()=>{dr=0;draw();});};
  let px = null; cv.addEventListener('pointerdown', e => { px = e.clientX; }); cv.addEventListener('pointerup', () => { px = null; });
  cv.addEventListener('pointermove', e => { if (px == null) return; const dx = e.clientX - px; if (Math.abs(dx) > 6) { off = Math.max(0, off + (dx > 0 ? 1 : -1) * Math.ceil(Math.abs(dx) / 12)); px = e.clientX; sched(); } });
  cv.addEventListener('wheel', e => { e.preventDefault(); view = Math.max(20, Math.min(400, view + (e.deltaY > 0 ? 10 : -10))); sched(); }, {passive: false});
  const ro = new ResizeObserver(sched); ro.observe(el);
  return {kind: 'canvas',
    setData(bars) { BARS.clear(); off=0; bars.filter(okBar).forEach(b => BARS.set(b.time, b)); sched(); }, update(bars) { bars.filter(okBar).forEach(b => BARS.set(b.time, b)); sched(); },
    setInd(id, color, data) { LINE_COL[id] = color; IND.set(id, new Map(data.map(d => [d.time, d.value]))); sched(); },
    updInd(id, color, pts) { LINE_COL[id] = color; const m = IND.get(id) || new Map(); IND.set(id, m); pts.forEach(p => p.value == null ? m.delete(p.time) : m.set(p.time, p.value)); sched(); },
    setMarkers(mk) { MK = mk; sched(); }, addMarkers(mk) { MK = MK.concat(mk); sched(); }, screenshot:()=>cv,destroy() { ro.disconnect(); cancelAnimationFrame(dr);cv.remove(); }};
}
function legacyChartSnapshot(d,symbol,tf) {
  if(!d||d.symbol!==symbol||d.tf!==tf||d.feed!=='db'||d.source!=='db'||d.tz!=='IST'||
     typeof d.stale!=='boolean'||!Array.isArray(d.bars)||d.bars.length>30000)return null;
  const maxBar=4102444800,retained=d.bars.slice(-4096);
  if(d.bars.some((b,i)=>!okBar(b)||b.time<=0||b.time>maxBar||(i&&b.time<=d.bars[i-1].time)))return null;
  const stamp=retained.length?new Date(retained.at(-1).time*1000).toISOString().slice(0,16).replace('T',' '):null;
  if(stamp!==d.asof)return null;
  const times=new Set(retained.map(b=>b.time)),ids=new Set();
  const indicators=(Array.isArray(d.ind)?d.ind:[]).slice(0,16).flatMap(i=>{
    if(!i||!/^([a-z][a-z0-9_]{0,20})$/.test(i.id)||ids.has(i.id)||!Array.isArray(i.data))return [];
    ids.add(i.id);
    const points=new Map();
    for(const p of i.data.slice(-4096))if(p&&times.has(p.time)&&Number.isFinite(p.value))points.set(p.time,p);
    return [{id:i.id,color:/^#[a-f0-9]{6}$/i.test(i.color)?i.color:'#2ee27d',
             data:[...points.values()].sort((a,b)=>a.time-b.time)}];
  });
  return {bars:retained,indicators,asof:stamp,stale:d.stale,
    prevClose:Number.isFinite(d.prev_close)&&d.prev_close>0?d.prev_close:null,
    marketStatus:typeof d.market_status==='string'?d.market_status.slice(0,90):'Market status unavailable'};
}
function liveChartCard(options) {
  const symbols=['BN','N50','FIN','SEN'],scope=META?.info,bs=Number.isSafeInteger(scope?.base)&&scope.base>0?scope.base:5;
  const tfs=[...new Set([bs,bs*2,...[1,3,5,10,15,30,60].filter(x=>x%bs===0)])].sort((a,b)=>a-b);
  const o=options||{},chosen=symbols.includes(o.symbol)?o.symbol:symbols.includes(scope?.inst)?scope.inst:'BN';
  const tf=tfs.includes(+o.tf)?+o.tf:tfs.find(x=>x>=5)||bs,days=Number.isSafeInteger(o.days)?Math.max(1,Math.min(30,o.days)):5;
  const ST={es:null,chart:null,gen:0,sel:null,points:0,series:new Map(),cache:new Map(),perf:[],timer:null,watch:null};
  const bSym=h('span',{class:'lbadge'},chosen),bTf=h('span',{class:'lbadge'},tf+'m'),
        bFeed=h('span',{class:'lbadge'},'STORED'),ltp=h('span',{class:'lltp'},'—'),chg=h('span',{class:'lchg'},'');
  const box=h('div',{class:'lbox'}),stat=h('div',{class:'lstat',role:'status'}),empty=h('div',{class:'chart-empty'},'Loading candles…');
  const asof=h('div',{class:'note chart-asof'},'Awaiting price timestamp'),perf=h('small',{class:'note'});
  const selS=h('select',{'aria-label':'Chart instrument'},symbols.map(s=>h('option',{value:s,selected:s===chosen},s)));
  const selT=h('select',{'aria-label':'Chart timeframe'},tfs.map(x=>h('option',{value:x,selected:x===tf},x+' মিনিট')));
  const overlays=[['ema:20','EMA 20'],['ema:50','EMA 50'],['st:10:3','Supertrend']].map(([id,label])=>{
    const input=h('input',{type:'checkbox',checked:true,on:{change:()=>start()}});
    return {id,input,control:h('label',{},input,label)};
  });
  const full=h('button',{class:'btn s','aria-label':'Fullscreen chart',on:{click:async()=>{
    try{
      if(document.fullscreenElement===card)await document.exitFullscreen();
      else if(card.requestFullscreen)await card.requestFullscreen();
      else setStat('এই ডিভাইসে fullscreen অনুপলব্ধ।');
    }catch(_){setStat('Fullscreen অনুপলব্ধ।');}
  }}},'⤢');
  const capture=h('button',{class:'btn s','aria-label':'Download chart screenshot',disabled:true,on:{click:()=>{
    if(!ST.sel||!ST.points)return;
    try{
      const canvas=ST.chart?.screenshot?.()||box.querySelector('canvas');
      if(!canvas)throw Error();
      const link=h('a',{download:'GB-'+ST.sel.symbol+'-'+ST.sel.tf+'m-stored.png',href:canvas.toDataURL('image/png')});
      link.click();
    }catch(_){setStat('চার্টের ছবি অনুপলব্ধ।');}
  }}},'Save PNG');
  const ctl=h('div',{class:'lctl'},selS,selT,overlays.map(i=>i.control),
    h('button',{class:'btn s','aria-label':'Refresh chart history',on:{click:()=>start(true)}},'↻'),full,capture);
  const card=h('details',{class:'lcard',open:o.open!==false},
    h('summary',{},h('span',{html:ic('chart',16)}),bSym,bTf,bFeed,h('span',{},'IST'),ltp,chg),
    h('div',{class:'lbody'},ctl,box,asof,stat,perf,h('p',{class:'note'},
      'Stored market history · Live feed, account-scoped fills, drawings and OI/IV/Greeks are in the authenticated Trading workspace when available.')));
  const setStat=(t,on=false)=>stat.replaceChildren(h('span',{class:'lst-dot'+(on?' on':'')}),t);
  const terminate=()=>{ST.es?.close();ST.es=null;clearTimeout(ST.timer);ST.timer=null;};
  const live=(gen)=>gen===ST.gen&&card.open&&card.isConnected;
  function showLtp(v,pc) {
    ltp.textContent=fmtP(v);chg.textContent='';
    if(Number.isFinite(v)&&pc>0){const p=(v/pc-1)*100,d=v-pc;chg.textContent=(d>=0?'+':'')+d.toFixed(2)+' ('+p.toFixed(2)+'%)';chg.className='lchg '+(d>=0?'up':'dn');}
  }
  function draw(data,gen,cached=false) {
    const received=performance.now();
    if(!ST.chart)ST.chart=makeChartWrap(box,o.renderer!=='canvas'&&!!window.LightweightCharts);
    box.append(empty);
    ST.chart.setData(data.bars);ST.points=data.bars.length;
    const next=new Map(data.indicators.map(i=>[i.id,i.color]));
    for(const [id,color] of ST.series)if(!next.has(id))ST.chart.setInd(id,color,[]);
    for(const x of data.indicators)ST.chart.setInd(x.id,x.color,x.data);
    ST.chart.setMarkers([]);ST.series=next;
    capture.disabled=!ST.points;empty.hidden=!!ST.points;empty.textContent='No verified stored candles.';
    const last=data.bars.at(-1);
    bFeed.textContent=data.stale?'STALE':'DB';showLtp(last?.close,data.prevClose);
    asof.textContent=(data.asof?'As of '+data.asof+' IST':'No verified candle timestamp')+' · '+data.marketStatus;
    setStat(ST.points?ST.points+' stored candles'+(cached?' · warm snapshot':''):'No verified candles',!!ST.points&&!data.stale);
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
      if(!live(gen))return;
      ST.perf.push(performance.now()-received);if(ST.perf.length>32)ST.perf.shift();
      const sorted=[...ST.perf].sort((a,b)=>a-b),ms=p=>Math.round(sorted[Math.ceil(sorted.length*p)-1]);
      perf.textContent='Browser display delay p50/p95/p99: '+[.5,.95,.99].map(ms).join(' / ')+' ms · not feed latency';
    }));
  }
  function finish(gen,message){
    if(!live(gen))return;
    terminate();ST.points=0;capture.disabled=true;empty.hidden=false;empty.textContent=message;
    bFeed.textContent='UNAVAILABLE';setStat(message);
  }
  function start(force=false){
    const gen=++ST.gen;
    terminate();if(!live(gen))return;
    const symbol=selS.value,tf=Number(selT.value),ov=overlays.filter(i=>i.input.checked).map(i=>i.id).join(',');
    const key=[symbol,tf,days,ov].join('|');
    ST.sel={symbol,tf};bSym.textContent=symbol;bTf.textContent=tf+'m';
    if(META?.info!==scope){ST.cache.clear();ST.chart?.setData([]);box.append(empty);finish(gen,'Dataset changed; reopen this chart.');return;}
    const cached=ST.cache.get(key);
    if(force!==true&&cached&&performance.now()-cached.received<60000){draw(cached.data,gen,true);return;}
    ST.chart?.setData([]);ST.chart?.setMarkers([]);ST.points=0;capture.disabled=true;
    box.append(empty);empty.hidden=false;empty.textContent='Loading stored candles…';showLtp(null,null);
    bFeed.textContent='LOADING';asof.textContent='Awaiting price timestamp';setStat('Reading stored candles…');
    // The legacy stream has no account/run identity on signal events. Only
    // request a finite DB snapshot and do not subscribe to those messages.
    const url='/api/chart/stream?'+new URLSearchParams({symbol,tf,feed:'db',days,ov,signals:'0'});
    let es;
    try{es=new EventSource(url);}catch(_){finish(gen,'Stored history unavailable.');return;}
    ST.es=es;ST.timer=setTimeout(()=>finish(gen,'Stored history timed out; refresh to retry.'),15000);
    es.addEventListener('history',event=>{
      if(!live(gen)||ST.es!==es)return;
      let data;try{data=legacyChartSnapshot(JSON.parse(event.data),symbol,tf);}catch(_){}
      if(!data){finish(gen,'Snapshot rejected: candle identity or time does not match.');return;}
      terminate();
      if(data.bars.length){
        ST.cache.delete(key);ST.cache.set(key,{data,received:performance.now()});
        while(ST.cache.size>8)ST.cache.delete(ST.cache.keys().next().value);
      }
      draw(data,gen);
    });
    es.onerror=()=>{if(ST.es===es)finish(gen,'Stored history connection interrupted; refresh to retry.');};
  }
  const stop=()=>{ST.gen++;terminate();if(ST.chart){ST.chart.destroy();ST.chart=null;}ST.points=0;ST.series.clear();capture.disabled=true;};
  ST.watch=setInterval(()=>{if(!card.isConnected){stop();ST.cache.clear();clearInterval(ST.watch);}},3000);
  card.addEventListener('toggle',()=>{if(card.open){if(!ST.es&&!ST.chart)start();}else stop();});
  selS.addEventListener('change',start);selT.addEventListener('change',start);
  card.start=start;card.stop=stop;if(o.open!==false)setTimeout(()=>{if(!ST.es&&!ST.chart)start();},50);
  return card;
}
function chartCmd(text) {
  const m = String(text || '').trim().match(/^\/?(?:chart|চার্ট)\s*([A-Za-z0-9]+)?\s*(\d+)?\s*(?:m|মি)?/i); if (!m) return null;
  const sym = (m[1] || '').toUpperCase(), a = {BANKNIFTY: 'BN', NIFTY: 'N50', NIFTY50: 'N50', FINNIFTY: 'FIN', SENSEX: 'SEN'}[sym] || sym;
  return liveChartCard({symbol: ['BN', 'N50', 'FIN', 'SEN'].includes(a) ? a : undefined, tf: m[2] ? +m[2] : 5});
}



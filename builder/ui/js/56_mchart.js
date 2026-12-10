/* ---------- Advanced Charts: ক্যানভাস মাল্টি-পেন (দাম + RSI + MACD), ইন্ডিকেটর টগল, ডায়াগনসিস ---------- */
const MC = {sym: 'RELIANCE', lang: 'bn', on: {ema20: true, ema50: true, sma50: false, bb: false, rsi: true, macd: true, adx: false}, data: null, cmp: null, cmpSym: '', cmpMode: 'rebased', selection: 0};
function openMChart(sym) { MC.sym=String(sym).trim().toUpperCase(); MC.selection++; MC.data=null; showTab('mchart'); }
const MCH_SERIES=['ema20','ema50','sma50','bb_u','bb_l','rsi','macd','sig','hist','adx'];
function dailyChartEvidence(raw,symbol){
  const unavailable=()=>{throw new Error('Verified daily candles unavailable for '+symbol);};
  if(!raw || raw.sym!==symbol || raw.demo!==false || raw.error ||
     !['yahoo_local','index_db'].includes(raw.source) || !Array.isArray(raw.candles) ||
     raw.candles.length<2 || raw.candles.length>1000)unavailable();
  const date=t=>new Date(Math.floor(t/86400)*86400000).toISOString().slice(0,10);
  for(let i=0;i<raw.candles.length;i++){
    const c=raw.candles[i],previous=raw.candles[i-1];
    if(!c||!Number.isSafeInteger(c.t)||c.t<0||c.t>4102444800||
      (previous&&Math.floor(c.t/86400)<=Math.floor(previous.t/86400))||
      ![c.o,c.h,c.l,c.c].every(x=>Number.isFinite(x)&&x>0)||
      c.h<Math.max(c.o,c.c)||c.l>Math.min(c.o,c.c))unavailable();
  }
  if(date(raw.candles.at(-1).t)!==raw.asof)unavailable();
  const ind=Object.fromEntries(MCH_SERIES.map(key=>{
    const values=raw.ind?.[key];
    return [key,Array.isArray(values)&&values.length===raw.candles.length?values.map(v=>Number.isFinite(v)?v:null):[]];
  }));
  const goodText=xs=>Array.isArray(xs)?xs.filter(x=>typeof x==='string').slice(0,15):[];
  const dg=raw.diag||{};
  return {...raw,ind,diag:{labels:dg.labels||{},signal:dg.signal,say:goodText(dg.say),good:goodText(dg.good),bad:goodText(dg.bad)}};
}
function dailyChartComparison(data,other){
  // Exact timestamp match only: no nearest-day substitution or forward-fill.
  const quotes=new Map(other.candles.map(c=>[c.t,c.c]));
  const matches=data.candles.map(c=>quotes.get(c.t));
  if(matches.some(v=>!Number.isFinite(v)))throw new Error('Verified dates do not align; no candles were filled.');
  const first=data.candles[0].c/matches[0];
  const overlay=matches.map(v=>v*first),ratio=matches.map((v,i)=>data.candles[i].c/v);
  if([...overlay,...ratio].some(x=>!Number.isFinite(x)||x<=0))throw new Error('Comparison scale unavailable.');
  return {overlay,ratio,source:other.source,asof:other.asof,symbol:other.sym};
}
function drawMChart(cv, D, C) {
  const W=Math.max(220,cv.clientWidth||340),showRatio=C&&MC.cmpMode==='ratio',
    panes=['p',...(showRatio?['ratio']:[]),...['rsi','macd','adx'].filter(x=>MC.on[x]&&D.ind[x].some(Number.isFinite))],
    Ht=250+(panes.length-1)*90,dpr=Math.min(window.devicePixelRatio||1,2);
  cv.width = W * dpr; cv.height = Ht * dpr; cv.style.height = Ht + 'px'; const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, Ht);
  const cs = D.candles, n = cs.length, pw = W - 52, bw = Math.max(1, pw / n * 0.7), X = i => 4 + (i + 0.5) * pw / n;
  const lines = (arr, Y, col, w) => { g.strokeStyle = col; g.lineWidth = w || 1.4; g.beginPath(); let s = false; arr.forEach((v, i) => { if (v == null) { s = false; return; } s ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v)); s = true; }); g.stroke(); };
  let top = 4;
  panes.forEach(p => {
    const ph = p === 'p' ? 236 : 82, y0 = top, y1 = top + ph - 14;
    let vals = [];
    if (p === 'p') { vals = cs.flatMap(c => [c.h, c.l]); if (MC.on.bb) vals = vals.concat(D.ind.bb_u.filter(v => v != null), D.ind.bb_l.filter(v => v != null)); if(C&&!showRatio) vals=vals.concat(C.overlay); }
    else if(p==='ratio')vals=C.ratio;
    else if (p === 'rsi') vals = [0, 100]; else if (p === 'macd') vals = D.ind.macd.concat(D.ind.sig, D.ind.hist).filter(v => v != null).concat([0]); else vals = D.ind.adx.filter(v => v != null).concat([0, 40]);
    let mn = Math.min(...vals), mx = Math.max(...vals); if (mx === mn) mx = mn + 1; const Y = v => y1 - (v - mn) / (mx - mn) * (y1 - y0);
    g.strokeStyle = '#1fff7216'; g.lineWidth = 1; g.fillStyle = '#6f857b'; g.font = '10px sans-serif'; g.textAlign = 'left';
    for (let k = 0; k <= 4; k++) { const v = mn + (mx - mn) * k / 4, y = Y(v); g.beginPath(); g.moveTo(0, y); g.lineTo(pw + 6, y); g.stroke(); g.fillText(p === 'p' ? fmtP(v).replace(/\.\d+$/, '') : v.toFixed(p==='ratio'?3:p==='macd'?1:0), pw + 8, y + 3); }
    if (p === 'p') {
      cs.forEach((c, i) => { const up = c.c >= c.o, col = up ? '#2cff7d' : '#ff5a67'; g.strokeStyle = g.fillStyle = col; g.beginPath(); g.moveTo(X(i), Y(c.h)); g.lineTo(X(i), Y(c.l)); g.stroke(); const yo = Y(c.o), yc = Y(c.c); g.fillRect(X(i) - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yo - yc))); });
      if (MC.on.ema20) lines(D.ind.ema20, Y, '#f5c542'); if (MC.on.ema50) lines(D.ind.ema50, Y, '#34c3ff'); if (MC.on.sma50) lines(D.ind.sma50, Y, '#c78bff');
      if (MC.on.bb) { lines(D.ind.bb_u, Y, '#7a5cffaa', 1); lines(D.ind.bb_l, Y, '#7a5cffaa', 1); }
      if(C&&!showRatio){g.setLineDash([4,3]);lines(C.overlay,Y,'#ffffffaa',1.4);g.setLineDash([]);}
    } else if(p==='ratio'){lines(C.ratio,Y,'#8fffc2',1.5);g.fillStyle='#abd4bd';g.fillText('Daily close ratio · '+D.sym+' / '+C.symbol,4,y0+10);
    } else if (p === 'rsi') { g.fillStyle = '#ff5a6711'; g.fillRect(0, Y(100), pw + 6, Y(70) - Y(100)); g.fillStyle = '#2cff7d11'; g.fillRect(0, Y(30), pw + 6, Y(0) - Y(30)); lines(D.ind.rsi, Y, '#c78bff'); g.fillStyle = '#9db7a9'; g.fillText('RSI 14', 4, y0 + 10); }
    else if (p === 'macd') { D.ind.hist.forEach((v, i) => { if (v == null) return; g.fillStyle = v >= 0 ? '#2cff7d99' : '#ff5a6799'; g.fillRect(X(i) - bw / 2, Math.min(Y(0), Y(v)), bw, Math.max(1, Math.abs(Y(v) - Y(0)))); }); lines(D.ind.macd, Y, '#34c3ff'); lines(D.ind.sig, Y, '#f5c542'); g.fillStyle = '#9db7a9'; g.fillText('MACD 12/26/9', 4, y0 + 10); }
    else { lines(D.ind.adx, Y, '#ff8a3d'); g.strokeStyle = '#ffffff33'; g.beginPath(); g.moveTo(0, Y(25)); g.lineTo(pw + 6, Y(25)); g.stroke(); g.fillStyle = '#9db7a9'; g.fillText('ADX 14 (25 = ট্রেন্ড-সীমা)', 4, y0 + 10); }
    top += ph;
  });
}
async function renderMChart() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  if(CUR_TAB!=='mchart')return;
  const root=$('#t-mchart');root.replaceChildren();
  const head=h('div',{}),cvw=h('div',{class:'card',style:'padding:6px'}),diag=h('div',{role:'status'});
  const cv=h('canvas',{style:'width:100%;display:block',role:'img','aria-label':'Historical daily chart'});cvw.append(cv);
  let requestId=0,renderFrame=0,compareNote='';
  const load=async()=>{
    const id=++requestId,sym=MC.sym,cmp=MC.cmpSym,lang=MC.lang,selection=MC.selection;
    const active=()=>id===requestId&&selection===MC.selection&&head.isConnected&&CUR_TAB==='mchart';
    MC.data=null;MC.cmp=null;compareNote='';paint();
    let d;
    try{d=dailyChartEvidence(await homeRequest('/api/mkt/chart',{sym,lang},20000),sym);}
    catch(_){d={error:'Verified daily history unavailable for '+sym,candles:[]};}
    if(!active())return;
    MC.data=d;paint();
    if(!cmp||!d.candles.length)return;
    if(cmp===sym){compareNote='Select a different symbol for comparison.';paint();return;}
    try{
      const raw=await homeRequest('/api/mkt/chart',{sym:cmp,lang},20000);
      if(!active())return;
      MC.cmp=dailyChartComparison(d,dailyChartEvidence(raw,cmp));
    }catch(e){if(!active())return;compareNote='Comparison unavailable: '+e.message;}
    paint();
  };
  const paint = () => {
    const D=MC.data, focused=head.contains(document.activeElement)?document.activeElement.getAttribute('aria-label'):null; head.replaceChildren();
    const sel = h('select', {'aria-label':'Daily chart symbol',on: {change: e => { MC.sym = e.target.value; load(); }}}, UNI_LIST().map(s => h('option', {value: s, selected: s === MC.sym}, s)));
    const cmp = h('select', {'aria-label':'Comparison symbol',on: {change: e => { MC.cmpSym = e.target.value; load(); }}}, h('option', {value: ''}, 'Compare…'), UNI_LIST().map(s => h('option', {value: s, selected: s === MC.cmpSym}, s)));
    const mode=h('select',{'aria-label':'Comparison display',disabled:!MC.cmpSym,
      on:{change:e=>{MC.cmpMode=e.target.value;paint();}}},
      h('option',{value:'rebased',selected:MC.cmpMode==='rebased'},'Rebased overlay'),
      h('option',{value:'ratio',selected:MC.cmpMode==='ratio'},'Daily close ratio'));
    const last = D && D.candles.length ? D.candles[D.candles.length - 1] : null, prev = D && D.candles.length > 1 ? D.candles[D.candles.length - 2] : null;
    head.append(mhead('📈 Advanced Chart', D && D.demo, D && D.error), h('div', {class: 'frow'}, sel, cmp, mode,h('div', {class: 'seg'}, [['bn', 'বাংলা'], ['en', 'EN'], ['hi', 'हिन्दी']].map(([k, l]) => h('button', {class: MC.lang === k ? 'on' : '', on: {click: () => { MC.lang = k; load(); }}}, l)))),
      last ? h('div', {class: 'ltp'}, h('b', {}, fmtP(last.c)), h('i', {class: pctCls(last.c - prev.c)}, pctTxt((last.c / prev.c - 1) * 100)), h('small', {}, ' ' + MC.sym + ' · দৈনিক')) : null,
      h('div', {class: 'chips'}, [['ema20', 'EMA 20'], ['ema50', 'EMA 50'], ['sma50', 'SMA 50'], ['bb', 'Bollinger'], ['rsi', 'RSI'], ['macd', 'MACD'], ['adx', 'ADX']].map(([k, l]) => h('button', {class: 'chipb' + (MC.on[k] ? ' on' : ''), on: {click: () => { MC.on[k] = !MC.on[k]; paint(); }}}, l))));
    if(focused){const input=[sel,cmp,mode].find(e=>e.getAttribute('aria-label')===focused);input?.focus({preventScroll:true});}
    diag.replaceChildren();
    cancelAnimationFrame(renderFrame);
    if(!D)diag.append(h('div',{class:'note'},'Loading daily history…'));
    if(D?.candles.length)diag.append(h('div',{class:'note'},
      D.sym+' · '+D.source+' · '+D.asof+' · '+D.candles.length+' daily candles · Not live'));
    if(MC.cmp)diag.append(h('div',{class:'note'},MC.cmp.symbol+' · '+MC.cmp.source+' · '+MC.cmp.asof+
      (MC.cmpMode==='ratio'?' · Historical close ratio, not tradable P&L':' · Normalized to the first matched close')));
    if(compareNote)diag.append(h('div',{class:'note'},compareNote));
    if(D&&D.error)diag.append(emptyBox('warn','Chart data unavailable',D.error));
    if (D && D.candles.length) { const dg = D.diag, L = dg.labels || {};
      diag.append(h('div', {class: 'card diag'}, h('div', {class: 'dh'}, h('b', {}, L.say || ''), dg.signal?sigPill(dg.signal):null), h('ul', {}, dg.say.map(x => h('li', {}, x))),
        h('div', {class: 'dg'}, h('div', {}, h('b', {class: 'up'}, '✔ ' + (L.good || '')), h('ul', {}, dg.good.length ? dg.good.map(x => h('li', {}, x)) : h('li', {}, '—'))), h('div', {}, h('b', {class: 'dn'}, '✕ ' + (L.bad || '')), h('ul', {}, dg.bad.length ? dg.bad.map(x => h('li', {}, x)) : h('li', {}, '—')))),
        h('div', {class: 'note', style: 'margin:4px 0 0'}, 'নিয়ম-ভিত্তিক ব্যাখ্যা; বিনিয়োগ পরামর্শ নয়।')));
      diag.append(h('div',{class:'note'},'OI, IV, Greeks and straddle pricing are unavailable from this daily history source.'));
      if(typeof aiChartResearch==='function')diag.append(aiChartResearch(D,()=>CUR_TAB==='mchart'&&MC.data===D));
      renderFrame=requestAnimationFrame(()=>{if(cv.isConnected&&CUR_TAB==='mchart'&&MC.data===D)drawMChart(cv,D,MC.cmp);});
    } else { const c2=cv.getContext('2d');c2.setTransform(1,0,0,1,0,0);c2.clearRect(0,0,cv.width,cv.height); }
  };
  root.append(head, cvw, diag);
  if(MC.resize)window.removeEventListener('resize',MC.resize);
  MC.resize=()=>{if(cv.isConnected&&CUR_TAB==='mchart'&&MC.data?.candles?.length)drawMChart(cv,MC.data,MC.cmp);};
  window.addEventListener('resize',MC.resize);paint();return load();
}
let UNI_CACHE = null;
function UNI_LIST() { if (UNI_CACHE) return UNI_CACHE; return ['RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK', 'SBIN', 'ITC', 'LT']; }

/* ---------- 🧩 Option Selling Lab (Sensibull-ধাঁচ) ---------- */
let SELLP = null, SELLW = {spot: 0, iv: 0, day: 0};
function jN(x) { const t = 1 / (1 + 0.2316419 * Math.abs(x)), p = t * (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429)))), c = 1 - Math.exp(-x * x / 2) / Math.sqrt(2 * Math.PI) * p; return x >= 0 ? c : 1 - c; }
function jP(S, K, T, s, typ, r) {
  if (T <= 1e-6) return Math.max(typ === 'CE' ? S - K : K - S, 0);
  const q = s * Math.sqrt(T), d1 = (Math.log(S / K) + (r + s * s / 2) * T) / q, d2 = d1 - q;
  return typ === 'CE' ? S * jN(d1) - K * Math.exp(-r * T) * jN(d2) : K * Math.exp(-r * T) * jN(-d2) - S * jN(-d1);
}
function jG(S, K, T, s, typ, r) {
  T = Math.max(T, 1e-6); const q = s * Math.sqrt(T), d1 = (Math.log(S / K) + (r + s * s / 2) * T) / q, d2 = d1 - q, pdf = Math.exp(-d1 * d1 / 2) / Math.sqrt(2 * Math.PI);
  const delta = typ === 'CE' ? jN(d1) : jN(d1) - 1, vega = S * pdf * Math.sqrt(T) / 100;
  let th = -S * pdf * s / (2 * Math.sqrt(T)); th += typ === 'CE' ? -r * K * Math.exp(-r * T) * jN(d2) : r * K * Math.exp(-r * T) * jN(-d2);
  return {delta, vega, theta: th / 365};
}
// Exact piecewise-linear terminal payoff. Probability uses the full
// lognormal distribution, not a renormalized sample inside the chart viewport.
function payoffCalc(P, w) {
  const finite = (v) => typeof v === 'number' && Number.isFinite(v);
  if(!P || !finite(P.spot) || P.spot<=0 || !finite(P.T_days) || P.T_days<0 ||
     !finite(P.rf) || Math.abs(P.rf)>1 || P.spot>1e12 || P.T_days>3650 || !Array.isArray(P.legs) || !P.legs.length || P.legs.length>64 ||
     !w || ![w.spot,w.iv,w.day].every(finite) || w.spot<=-100 || w.iv<=-100 || w.day<0)
    throw Error('Invalid payoff scenario');
  for(const l of P.legs){
    if(!['BUY','SELL'].includes(l.act)||!['CE','PE'].includes(l.opt)||
       !finite(l.strike)||l.strike<=0||l.strike>1e12||!Number.isSafeInteger(l.qty)||l.qty<=0||l.qty>1e9||
       !finite(l.premium)||l.premium<0||l.premium>1e12||!finite(l.T_days)||l.T_days<0||l.T_days>3650)
      throw Error('Invalid payoff leg');
  }
  const sg=l=>l.act==='BUY'?1:-1, S0=P.spot;
  const iv0=finite(P.atm_iv)&&P.atm_iv>0?P.atm_iv/100:null;
  const modelIV=l=>finite(l.iv)&&l.iv>0?l.iv/100:iv0;
  const vol=l=>{const basis=modelIV(l),scaled=basis===null?null:basis*(1+w.iv/100);return Number.isFinite(scaled)&&scaled>0&&scaled<=10?scaled:null;};
  const mixed=!!P.mixed_expiry||P.legs.some(l=>l.ex!==P.expiry);
  const horizon=Math.min(...P.legs.map(l=>l.T_days),P.T_days);
  const intrinsic=(l,S)=>Math.max(l.opt==='CE'?S-l.strike:l.strike-S,0);
  const expiryPnl=S=>P.legs.reduce((a,l)=>a+sg(l)*l.qty*(intrinsic(l,S)-l.premium),0);
  const tail=P.legs.filter(l=>l.opt==='CE').reduce((a,l)=>a+sg(l)*l.qty,0);
  const knots=[...new Set([0,...P.legs.map(l=>l.strike)])].sort((a,b)=>a-b);
  const ys=knots.map(expiryPnl);
  const mx=mixed?null:Math.max(...ys), mn=mixed?null:Math.min(...ys);
  const roots=[], flat=[];
  if(!mixed){
    for(let i=0;i<knots.length;i++){
      if(Math.abs(ys[i])<1e-8)roots.push(knots[i]);
      if(i>0){
        if(Math.abs(ys[i-1])<1e-8&&Math.abs(ys[i])<1e-8)flat.push([knots[i-1],knots[i]]);
        else if(ys[i-1]*ys[i]<0)roots.push(knots[i-1]+(knots[i]-knots[i-1])*(-ys[i-1])/(ys[i]-ys[i-1]));
      }
    }
    if(tail&&ys[ys.length-1]*tail<0)roots.push(knots[knots.length-1]-ys[ys.length-1]/tail);
    if(!tail&&Math.abs(ys[ys.length-1])<1e-8)flat.push([knots[knots.length-1],null]);
  }
  const be=[...new Set(roots)].sort((a,b)=>a-b);
  const lo=Math.max(0,Math.min(S0*.82,knots[1]*.98,...be));
  const hi=Math.max(S0*1.18,knots[knots.length-1]*1.02,...be.map(v=>v*1.02));
  const N=260,xs=[],ex=[],t0=[];
  const mark=(l,S,T)=>{
    if(T<=0)return intrinsic(l,S);
    const iv=vol(l);
    if(iv===null)return null;
    if(S===0)return l.opt==='CE'?0:l.strike*Math.exp(-P.rf*T);
    return jP(S,l.strike,T,iv,l.opt,P.rf);
  };
  const value=(S,day)=>{
    let total=0;
    for(const l of P.legs){
      const price=mark(l,S,Math.max(l.T_days-day,0)/365);
      if(price===null)return null;
      total+=sg(l)*l.qty*(price-l.premium);
    }
    return total;
  };
  for(let i=0;i<=N;i++){
    const S=lo+(hi-lo)*i/N;xs.push(S);
    ex.push(mixed?value(S,horizon):expiryPnl(S));
    t0.push(value(S,w.day));
  }
  const sd=iv0===null?null:iv0*Math.sqrt(horizon/365);
  // Zero-drift terminal lognormal; include both tails and exclude flat
  // zero-P&L regions. This is a model probability, not a trading forecast.
  let pop=null;
  if(!mixed&&sd!==null){
    if(sd===0)pop=expiryPnl(S0)>0?100:0;
    else{
      const cdf=x=>x<=0?0:x===Infinity?1:jN((Math.log(x/S0)+sd*sd/2)/sd);
      const edges=[...new Set([...knots,...be])].sort((a,b)=>a-b);
      edges.push(Infinity);
      let probability=0;
      for(let i=1;i<edges.length;i++){
        const a=edges[i-1],b=edges[i],mid=b===Infinity?a+Math.max(S0,1):(a+b)/2;
        if(expiryPnl(mid)>0)probability+=Math.max(0,cdf(b)-cdf(a));
      }
      pop=100*Math.min(1,Math.max(0,probability));
    }
  }
  const Sx=S0*(1+w.spot/100);
  let nd=0,nt=0,nv=0,greeks=true;
  for(const l of P.legs){
    const T=(l.T_days-w.day)/365,iv=vol(l),q=l.qty*sg(l);
    if(T<=0||iv===null){greeks=false;break;}
    const g=jG(Sx,l.strike,T,iv,l.opt,P.rf);
    nd+=g.delta*q;nt+=g.theta*q;nv+=g.vega*q;
  }
  return {xs,ex,t0,mx,mn,mixed,unlimLoss:!mixed&&tail<0,unlimProfit:!mixed&&tail>0,
    be,flat,pop,sd,nd:greeks?nd:null,nt:greeks?nt:null,nv:greeks?nv:null,now:value(Sx,w.day),Sx};
}
// The historical chain endpoint may snap to a different stored minute or
// expiry. Scope both and never label these observations as live LTP or fills.
function payoffChainSnapshot(P, raw, time) {
  if (!raw || raw.expiry!==P.expiry) return {error:'Archive premium unavailable for the selected expiry; no other expiry substituted.'};
  if (raw.time!==time) return {error:'No archive premium at the selected minute; no other observation substituted.'};
  if (!Array.isArray(raw.rows)||raw.rows.length>1000||!Number.isFinite(raw.spot)||raw.spot<=0)
    return {error:'Archive chain response is unavailable or invalid.'};
  const value=(n)=>typeof n==='number'&&Number.isFinite(n);
  const key=(side,strike)=>side+':'+strike;
  const by=new Map(),ambiguous=new Set();
  for(const row of raw.rows){
    if(!row||!['CE','PE'].includes(row.opt)||!value(row.strike)||row.strike<=0)continue;
    const k=key(row.opt,row.strike);
    if(by.has(k)){ambiguous.add(k);continue;}
    by.set(k,{opt:row.opt,strike:row.strike,price:value(row.price)&&row.price>0?row.price:null,
      iv:value(row.iv)&&row.iv>0?row.iv:null});
  }
  const rows=[...by.entries()].filter(([k])=>!ambiguous.has(k)).map(([,row])=>row)
    .sort((a,b)=>a.strike-b.strike||a.opt.localeCompare(b.opt));
  const legs=P.legs.map(l=>({label:l.act+' '+l.opt+' '+l.strike,
    price:l.ex===P.expiry&&!ambiguous.has(key(l.opt,l.strike))?by.get(key(l.opt,l.strike))?.price??null:null}));
  return {mode:'archived_minute',live:false,expiry:raw.expiry,time:raw.time,spot:raw.spot,legs,rows};
}
function drawPayoff(box = $('#sell_pay'), P = SELLP, scenario = SELLW) {
  if (!box || !P) return;
  box.innerHTML = '';
  try { payoffCalc(P,scenario); }
  catch (err) { box.append(h('p',{class:'warn',role:'alert'},err.message)); return; }
  box.append(h('h3', {}, '📉 Payoff — ' + P.date + ' এন্ট্রি, এক্সপায়ারি ' + P.expiry + ' (' + P.T_days.toFixed(2) + ' দিন বাকি)'));
  box.append(tbl(['লেগ', 'Expiry', 'স্ট্রাইক', 'লট/Qty', 'প্রিমিয়াম', 'IV%', 'Δ', 'Θ/দিন', 'ν'], P.legs.map(l => [l.act + ' ' + l.opt + (l.role === 'hedge' ? ' (হেজ)' : ''), l.ex, l.strike, l.lots + ' / ' + l.qty, '₹' + l.premium, l.iv == null ? '–' : l.iv, l.delta, l.theta, l.vega])));
  const cv = h('canvas', {style: 'width:100%;height:260px;background:#10151d;border-radius:10px;touch-action:none'}); box.append(cv);
  const out = h('div'); const mk = (lb, key, mn, mx, st) => { const i = h('input', {type: 'range', min: mn, max: mx, step: st, value: scenario[key], style: 'width:100%'}); const sp = h('span', {}, scenario[key]); i.addEventListener('input', () => { scenario[key] = parseFloat(i.value); sp.textContent = scenario[key]; redraw(); }); return h('label', {class: 'f', style: 'flex:1 1 100%'}, h('span', {}, lb + ': ', sp), i); };
  box.append(h('div', {class: 'card'}, h('div', {class: 'body'}, mk('স্পট পরিবর্তন %', 'spot', -5, 5, 0.1), mk('IV পরিবর্তন % (আপেক্ষিক)', 'iv', -20, 20, 1), mk('দিন এগোনো (DTE ক্ষয়)', 'day', 0, Math.max(0, Math.floor(P.T_days)), 0.25))));
  box.append(out);
  function redraw() {
    const C = payoffCalc(P, scenario), W = cv.clientWidth || 340, H = 260, dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    const L = 8, R = 8, Tp = 10, B = 22, all = C.ex.concat(C.t0).filter(Number.isFinite), mn = Math.min(...all, 0), mx = Math.max(...all, 0), x0 = C.xs[0], x1 = C.xs[C.xs.length - 1];
    const X = v => L + (W - L - R) * (v - x0) / (x1 - x0), Y = v => Tp + (H - Tp - B) * (1 - (v - mn) / Math.max(mx - mn, 1));
    if(C.sd!==null){g.fillStyle = 'rgba(86,182,194,.10)'; g.fillRect(X(P.spot - 2 * C.sd * P.spot), Tp, X(P.spot + 2 * C.sd * P.spot) - X(P.spot - 2 * C.sd * P.spot), H - Tp - B);
    g.fillStyle = 'rgba(86,182,194,.16)'; g.fillRect(X(P.spot - C.sd * P.spot), Tp, X(P.spot + C.sd * P.spot) - X(P.spot - C.sd * P.spot), H - Tp - B);}
    g.strokeStyle = '#2f4a3b'; g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center';
    for (let k = 0; k <= 4; k++) { const v = x0 + (x1 - x0) * k / 4; g.fillText(Math.round(v), X(v), H - 8); }
    g.textAlign = 'left'; g.fillText(Math.round(mx).toLocaleString('en-IN'), L + 2, Tp + 8); g.fillText(Math.round(mn).toLocaleString('en-IN'), L + 2, H - B - 3);
    const line = (arr, col, dash, w) => { g.strokeStyle = col; g.lineWidth = w; g.setLineDash(dash); g.beginPath(); let started=false;arr.forEach((v,i)=>{if(v===null){started=false;return;}if(started)g.lineTo(X(C.xs[i]),Y(v));else{g.moveTo(X(C.xs[i]),Y(v));started=true;}}); g.stroke(); g.setLineDash([]); };
    line(C.ex, '#26c281', [], 2); line(C.t0, '#f1c40f', [5, 3], 2);
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(P.spot), Tp); g.lineTo(X(P.spot), H - B); g.stroke(); g.setLineDash([]);
    g.strokeStyle = '#ff9f43'; g.beginPath(); g.moveTo(X(C.Sx), Tp); g.lineTo(X(C.Sx), H - B); g.stroke();
    out.innerHTML = '';
    const fm = v => inr(v), lim = (v, un) => v==null?'Not defined for mixed expiry':un?'অসীম':fm(v);
    out.append(tbl(['পে-অফ সারাংশ', ''], [
      ['সর্বোচ্চ লাভ (এক্সপায়ারি)', lim(C.mx, C.unlimProfit)], ['সর্বোচ্চ লস (এক্সপায়ারি)', lim(C.mn, C.unlimLoss)],
      ['ব্রেকইভেন', (C.be.length||C.flat.length)?[...C.be.map(v=>Math.round(v)),...C.flat.map(([a,b])=>Math.round(a)+'–'+(b===null?'∞':Math.round(b)))].join(' / '):'–'], ['লাভের সম্ভাবনা (POP, IV-ভিত্তিক)', C.pop==null?'Unavailable':C.pop.toFixed(0) + '%'],
      ['±1SD / ±2SD রেঞ্জ', C.sd===null?'Unavailable':Math.round(P.spot * (1 - C.sd)) + '–' + Math.round(P.spot * (1 + C.sd)) + ' / ' + Math.round(P.spot * (1 - 2 * C.sd)) + '–' + Math.round(P.spot * (1 + 2 * C.sd))],
      ['এখনকার (T+0) P&L এই স্লাইডারে', C.now===null?'Unavailable':pn(C.now)], ['Net Δ (qty)', C.nd===null?'Unavailable':C.nd.toFixed(1)], ['Net Θ প্রতিদিন', C.nt===null?'Unavailable':pn(C.nt)], ['Net ν প্রতি ১ vol-pt', C.nv===null?'Unavailable':pn(C.nv)], ['আনুমানিক মার্জিন', P.margin==null?'Unavailable':inr(P.margin)]]));
    out.append(h('div', {class: 'note'}, (C.mixed?'Green = selected expiry horizon; later legs retain modeled time value. Global extrema, breakeven, POP and margin are not certified for mixed expiries. ':'Green = same-expiry intrinsic payoff; ')+'Yellow = scenario MTM (Black-Scholes). Before trading costs; fixed hypothetical quantity, not realized returns. POP uses the full zero-drift lognormal model, including tails. Missing leg IV uses the labeled scenario proxy when available; otherwise modeled marks are unavailable.'));
  }
  setTimeout(redraw, 0);
  /* Greeks কার্ভ (স্পট বনাম Net Δ / Net Θ) ও IV স্কিউ */
  const gb = h('div'); box.append(gb);
  const gcv = h('canvas', {style: 'width:100%;height:200px;background:#10151d;border-radius:10px'});
  gb.append(h('h3', {}, '📐 Greeks কার্ভ — স্পট বনাম Net Δ (সবুজ) ও Net Θ/দিন (হলুদ)'), gcv);
  setTimeout(() => {
    if(P.legs.some(l=>!(Number.isFinite(l.iv)&&l.iv>0)&&!(Number.isFinite(P.atm_iv)&&P.atm_iv>0))){gb.append(h('p',{class:'note'},'Greeks unavailable: no volatility input.'));return;}
    if(P.legs.some(l=>l.T_days<=0)){gb.append(h('p',{class:'note'},'Greeks unavailable at expiry.'));return;}
    const W = gcv.clientWidth || 340, H = 200, dpr = Math.min(window.devicePixelRatio || 1, 2); gcv.width = W * dpr; gcv.height = H * dpr; const g = gcv.getContext('2d'); g.scale(dpr, dpr);
    const sg = l => l.act === 'BUY' ? 1 : -1, lo = P.spot * 0.9, hi = P.spot * 1.1, N = 120, xs = [], dl = [], th = [];
    for (let i = 0; i <= N; i++) { const S = lo + (hi - lo) * i / N; let a = 0, b = 0; P.legs.forEach(l => { const iv = ((l.iv>0?l.iv:P.atm_iv)/100), gg = jG(S, l.strike, Math.max(l.T_days, 0.01) / 365, iv, l.opt, P.rf), q = l.qty * sg(l); a += gg.delta * q; b += gg.theta * q; }); xs.push(S); dl.push(a); th.push(b); }
    const L = 6, Rr = 6, Tp = 8, B = 20, X = v => L + (W - L - Rr) * (v - lo) / (hi - lo);
    const sc = (arr, y0, y1) => { const mn = Math.min(...arr, 0), mx = Math.max(...arr, 0), rg = Math.max(mx - mn, 1e-9); return v => y0 + (y1 - y0) * (1 - (v - mn) / rg); };
    const Yd = sc(dl, Tp, H - B), Yt = sc(th, Tp, H - B);
    g.strokeStyle = '#2f4a3b'; g.beginPath(); g.moveTo(L, Yd(0)); g.lineTo(W - Rr, Yd(0)); g.stroke();
    const ln = (arr, Y, col) => { g.strokeStyle = col; g.lineWidth = 2; g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(xs[i]), Y(v)) : g.moveTo(X(xs[i]), Y(v))); g.stroke(); };
    ln(dl, Yd, '#26c281'); ln(th, Yt, '#f1c40f');
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(P.spot), Tp); g.lineTo(X(P.spot), H - B); g.stroke(); g.setLineDash([]);
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center'; for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4; g.fillText(Math.round(v), X(v), H - 6); }
  }, 0);
  if(P.recordedEntry)return;
  const sk = h('div',{role:'status','aria-live':'polite'}); box.append(sk);
  let archiveRevision=0;
  box.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('button', {class: 'btn s', on: {click: async () => {
    const revision=++archiveRevision,time=P.time||'09:20';
    const active=()=>archiveRevision===revision&&box.contains(sk);
    sk.textContent='Reading stored archive premiums…';
    let raw;
    try { raw=await api('/api/sell/chain',{date:P.date,time}); }
    catch(e){if(active())sk.textContent='Archive chain unavailable: '+e.message;return;}
    if(!active())return;
    sk.replaceChildren();
    const r=raw?.error?{error:raw.error}:payoffChainSnapshot(P,raw,time);
    if (r.error) { sk.append(h('p', {class: 'warn'}, r.error)); return; }
    sk.append(h('p', {class:'note'}, 'Stored archive premium at '+P.date+' '+r.time+' IST. Live LTP is not available.'),
      tbl(['Selected leg','Stored premium'],r.legs.map(l=>[l.label,l.price===null?'Unavailable':inr(l.price)])));
    sk.append(h('h3', {}, '📈 IV স্কিউ — ' + r.time + ' · স্পট ' + Math.round(r.spot) + ' · এক্সপায়ারি ' + r.expiry));
    const c2 = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); sk.append(c2);
    const W = c2.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); c2.width = W * dpr; c2.height = H * dpr; const g = c2.getContext('2d'); g.scale(dpr, dpr);
    const rows = r.rows.filter(x => x.iv != null), ks = rows.map(x => x.strike), k0 = Math.min(...ks), k1 = Math.max(...ks), iv0 = Math.min(...rows.map(x => x.iv)), iv1 = Math.max(...rows.map(x => x.iv));
    if(!rows.length){sk.append(h('p',{class:'note'},'No valid implied volatility observations.'));return;}
    const X = v => 36 + (W - 44) * (v - k0) / Math.max(k1 - k0, 1), Y = v => 10 + (H - 32) * (1 - (v - iv0) / Math.max(iv1 - iv0, 0.01));
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'right'; [iv0, (iv0 + iv1) / 2, iv1].forEach(v => g.fillText(v.toFixed(1) + '%', 32, Y(v) + 3));
    g.textAlign = 'center'; for (let k = 0; k <= 4; k++) { const v = k0 + (k1 - k0) * k / 4; g.fillText(Math.round(v), X(v), H - 6); }
    [['CE', '#26c281'], ['PE', '#ff5d5d']].forEach(([t, col]) => { g.strokeStyle = col; g.lineWidth = 2; g.beginPath(); let f = true; rows.filter(x => x.opt === t).forEach(x => { f ? g.moveTo(X(x.strike), Y(x.iv)) : g.lineTo(X(x.strike), Y(x.iv)); f = false; }); g.stroke(); g.fillStyle = col; g.textAlign = 'left'; g.fillText(t, t === 'CE' ? 44 : 70, 14); });
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(r.spot), 8); g.lineTo(X(r.spot), H - 20); g.stroke(); g.setLineDash([]);
    sk.append(h('div', {class: 'note'}, 'স্ট্রাইকওয়ার্ক Black-Scholes IV (সবুজ CE, লাল PE; ড্যাশ = স্পট)। ডেটাবেসে OI নেই বলে Strike-wise OI চার্ট সম্ভব নয়।'));
  }}}, '📈 Archive premiums / IV skew'))));
}

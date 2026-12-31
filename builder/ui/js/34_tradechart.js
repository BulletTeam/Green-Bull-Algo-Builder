/* ---------- একটি ট্রেডের চার্ট (স্পট + প্রিমিয়াম) ---------- */
const COLS = ['#f1c40f', '#c678dd', '#56b6c2', '#e5894f', '#98c379', '#e06c9f'];
function hmOf(t) { const d = new Date(t * 1000); return String(d.getUTCHours()).padStart(2, '0') + ':' + String(d.getUTCMinutes()).padStart(2, '0'); }
/* ---------- চার্ট (নতুন): পিঞ্চ-জুম, ক্রসহেয়ার, সিঙ্ক ---------- */
let CH = {i: 0, revision: 0};
const CHS = {view: 'both', displayMinutes:0, hide: {}, vol: true, fvg: true, ctx: false, ruler: false};
const CU = '#26c281', CD = '#ff5d5d';
function fnum(x, rg) { if (x == null || !isFinite(x)) return '–'; return x.toFixed(rg > 80 ? 0 : rg > 6 ? 1 : 2); }
function niceStep(span) { for (const s of [300, 600, 900, 1800, 3600, 7200]) if (span / s <= 6.5) return s; return 7200; }
function setupCv(cv, W, H) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  cv._w = W; cv._h = H; cv._dpr = dpr; cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
  cv.style.width = W + 'px'; cv.style.height = H + 'px';
}
function pill(g, txt, x, y, bg, fg, align) {
  g.font = 'bold 10px sans-serif'; const w = g.measureText(txt).width + 8;
  const x1 = align === 'center' ? x - w / 2 : align === 'right' ? x - w : x;
  g.fillStyle = bg; g.beginPath(); (g.roundRect ? g.roundRect(x1, y - 8, w, 16, 4) : g.rect(x1, y - 8, w, 16)); g.fill();
  g.fillStyle = fg || '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(txt, x1 + w / 2, y + 0.5);
}
// Separate overlapping labels without relocating the actual price line or
// event marker. All badges use a fixed pixel font and stay inside the plot.
function drawTradeCallouts(g,items,left,right,top,bottom){
  const ordered=items.slice().sort((a,b)=>a.priority-b.priority),height=16,gap=2;
  const clamp=(n,a,b)=>Math.min(Math.max(n,a),b);
  function layout(lower){
    const placed=[];let skipped=0;
    for(const item of ordered){
      g.font='bold 10px sans-serif';
      const price=fnum(item.price,.1);let name=String(item.name).slice(0,48),text=name+' '+price,w=g.measureText(text).width+8;
      if(w>right-left){
        name=name.slice(0,40);
        while(name.length&&g.measureText(name+'… '+price).width+8>right-left)name=name.slice(0,-1);
        text=(name?name+'… ':'')+price;w=g.measureText(text).width+8;
      }
      if(w>right-left||lower-top<height){skipped++;continue;}
      const x=clamp(item.preferX,left+w/2,right-w/2),y0=clamp(item.preferY,top+height/2,lower-height/2);
      let position=null;
      for(let i=0;i<=Math.ceil((lower-top)/(height+gap))*2;i++){
        const shift=i?Math.ceil(i/2)*(height+gap)*(i%2?1:-1):0;
        const y=clamp(y0+shift,top+height/2,lower-height/2);
        const box={x:x-w/2,y:y-height/2,w,h:height};
        if(placed.some(p=>box.x<p.x+p.w+gap&&box.x+box.w+gap>p.x&&box.y<p.y+p.h+gap&&box.y+box.h+gap>p.y))continue;
        position={...box,cx:x,cy:y,item,text};break;
      }
      if(position)placed.push(position);else skipped++;
    }
    return {placed,skipped};
  }
  let result=layout(bottom);if(result.skipped)result=layout(bottom-16);
  for(const p of result.placed){
    const m=p.item,tx=clamp(m.x,p.x,p.x+p.w),ty=clamp(m.y,p.y,p.y+p.h);
    if(Math.abs(tx-m.x)+Math.abs(ty-m.y)>1){
      g.strokeStyle=m.color;g.lineWidth=1;g.setLineDash([]);g.beginPath();g.moveTo(m.x,m.y);g.lineTo(tx,ty);g.stroke();
    }
    pill(g,p.text,p.cx,p.cy,m.color,'#0b0f14','center');
  }
  if(result.skipped){
    g.fillStyle='#8b96a8';g.font='10px sans-serif';g.textAlign='right';g.textBaseline='middle';
    g.fillText('+'+result.skipped+' labels · Zoom in',right,bottom-7);
  }
}
// Display-only OHLC aggregation from complete, exactly aligned source bars.
// Missing, duplicate, off-grid or incomplete buckets are not forward-filled.
function aggregateReplayBars(bars,sourceStep,targetStep,open,end){
  const expected=Math.floor((end-open)/targetStep),ratio=targetStep/sourceStep,buckets=new Map();
  if(!Number.isInteger(ratio)||ratio<1||!Number.isInteger(expected)||expected<0)return {bars:[],expected:0};
  for(const b of bars){
    if(!b||!Number.isSafeInteger(b.t)||b.t<open||b.t>=end)continue;
    const k=Math.floor((b.t-open)/targetStep);if(k>=expected)continue;
    if(!buckets.has(k))buckets.set(k,[]);buckets.get(k).push(b);
  }
  const output=[];
  for(let k=0;k<expected;k++){
    const rows=buckets.get(k),start=open+k*targetStep;
    if(!rows||rows.length!==ratio||rows.some((b,i)=>b.t!==start+i*sourceStep||
       ![b.o,b.h,b.l,b.c].every(v=>Number.isFinite(v)&&v>=0)||b.h<Math.max(b.o,b.c)||b.l>Math.min(b.o,b.c)))continue;
    output.push({t:start,o:rows[0].o,h:Math.max(...rows.map(b=>b.h)),l:Math.min(...rows.map(b=>b.l)),c:rows[rows.length-1].c});
  }
  return {bars:output,expected};
}
function drawPane(cv, o, R) {
  const dpr = cv._dpr, W = cv._w, H = cv._h, g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const padR = 52, padT = 24, padB = o.last ? 20 : 6, x0 = 2, a = R.a, b = R.b;
  const X = t => x0 + (t - a) / (b - a) * (W - padR - x0);
  const vis = t => t >= a - 900 && t <= b + 900;
  const barVisible=t=>t+o.step>=a-900&&t<=b+900;
  const markStep=o.markStep||o.step;
  const visibleMark=m=>Number.isFinite(m?.t)&&Number.isFinite(m?.p)&&m.t+markStep/2>=a&&m.t+markStep/2<=b;
  const tradeLabels=[];
  const callout=(name,price,x,y,preferX,preferY,color,priority)=>tradeLabels.push({name,price,x,y,preferX,preferY,color,priority});
  let vals = [];
  (o.bars || []).forEach(k => { if (barVisible(k.t)) vals.push(k.h, k.l); });
  (o.lines || []).forEach(L => { if (!L.hide) L.data.forEach(p => { if (vis(p.t)) vals.push(p.v); }); });
  (o.steps || []).forEach(L => L.pts.forEach(p => { if (vis(p.t)) vals.push(p.v); })); (o.hl || []).forEach(v => vals.push(v)); (o.hlines || []).forEach(L => vals.push(L.v));
  (o.hist || []).forEach(k => { if (vis(k.t) && volumeCount(k.v)) vals.push(k.v, 0); });
  (o.marks||[]).filter(visibleMark).forEach(m=>vals.push(m.p));
  vals=vals.filter(Number.isFinite);
  g.fillStyle = '#10151d'; g.fillRect(0, 0, W, H);
  if (!vals.length) { g.fillStyle = '#8b96a8'; g.font = '11px sans-serif'; g.fillText(o.title + ' — এই অংশে ডেটা নেই', 8, 14); return; }
  let mn = Math.min(...vals), mx = Math.max(...vals); if (mx === mn) { mx += 1; mn -= 1; }
  const rg = mx - mn, pd = rg * 0.07; mn -= pd; mx += pd;
  const Y = v => padT + (H - padT - padB) * (1 - (v - mn) / (mx - mn));
  cv._inv = y => mn + (mx - mn) * (1 - (y - padT) / (H - padT - padB));
  const dec = (mx - mn);
  g.font = '10px sans-serif'; g.textBaseline = 'middle';
  for (let k = 0; k <= 4; k++) {
    const v = mn + (mx - mn) * k / 4, y = Y(v);
    g.strokeStyle = '#1c2431'; g.lineWidth = 1; g.beginPath(); g.moveTo(x0, y); g.lineTo(W - padR, y); g.stroke();
    g.fillStyle = '#7d889b'; g.textAlign = 'left'; g.fillText(fnum(v, dec), W - padR + 5, y);
  }
  const ts = niceStep(b - a);
  for (let t = Math.ceil(a / ts) * ts; t <= b; t += ts) {
    const x = X(t); g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(x, padT); g.lineTo(x, H - padB); g.stroke();
    if (o.last) { g.fillStyle = '#7d889b'; g.textAlign = 'center'; g.fillText(hmOf(t), x, H - 8); }
  }
  // ট্রেডের সময়কাল ও SL/টার্গেট জোন
  if (o.zone) {
    const xa = X(o.zone.a), xb = X(o.zone.b);
    g.fillStyle = o.zone.color; g.fillRect(xa, padT, Math.max(xb - xa, 1), H - padT - padB);
    (o.bands || []).forEach(bd => { g.fillStyle = bd.color; const y1 = Y(bd.v1), y2 = Y(bd.v2); g.fillRect(xa, Math.min(y1, y2), Math.max(xb - xa, 1), Math.abs(y2 - y1)); });
  }
  (o.hl || []).forEach(v => { g.strokeStyle = '#4d5a70'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(x0, Y(v)); g.lineTo(W - padR, Y(v)); g.stroke(); g.setLineDash([]); g.fillStyle = '#7d889b'; g.textAlign = 'left'; g.fillText(v, W - padR + 5, Y(v) - 8); });
  // BB ব্যান্ড ফিল
  const up = (o.lines || []).find(L => L.name === 'BB Upper' && !L.hide), lo = (o.lines || []).find(L => L.name === 'BB Lower' && !L.hide);
  if (up && lo && up.data.length === lo.data.length) {
    g.fillStyle = 'rgba(86,182,194,.09)'; g.beginPath();
    up.data.forEach((p, i) => { const x = X(p.t + o.lstep / 2); i ? g.lineTo(x, Y(p.v)) : g.moveTo(x, Y(p.v)); });
    for (let i = lo.data.length - 1; i >= 0; i--) g.lineTo(X(lo.data[i].t + o.lstep / 2), Y(lo.data[i].v));
    g.closePath(); g.fill();
  }
  // FVG বক্স ও ভলিউম হিস্টোগ্রাম
  (o.boxes || []).forEach(bx => { const xa = X(bx.a), xb = X(bx.b + markStep), y1 = Y(bx.hi), y2 = Y(bx.lo); g.fillStyle = bx.k === 'bull' ? 'rgba(38,194,129,.14)' : 'rgba(255,93,93,.14)'; g.fillRect(xa, y1, Math.max(xb - xa, 2), Math.max(y2 - y1, 1)); g.fillStyle = bx.k === 'bull' ? '#26c281' : '#ff5d5d'; g.font = '9px sans-serif'; g.textAlign = 'left'; g.fillText('FVG', xa + 2, y1 + 8); });
  (o.hist || []).forEach(k => { if (!vis(k.t) || !volumeCount(k.v)) return; const w = Math.max(1, (X(k.t + o.step) - X(k.t)) * 0.7), xc = X(k.t + o.step / 2); g.fillStyle = k.up ? 'rgba(38,194,129,.7)' : 'rgba(255,93,93,.7)'; g.fillRect(xc - w / 2, Y(k.v), w, Math.max(1, Y(0) - Y(k.v))); });
  // ক্যান্ডেল
  (o.bars || []).forEach(k => {
    if(!barVisible(k.t))return;
    const upc=k.c>=k.o,col=upc?CU:CD,xc=X(k.t+o.step/2),w=Math.max(1,(X(k.t+o.step)-X(k.t))*.7);
    g.strokeStyle=col;g.fillStyle=col;g.lineWidth=1;
    if(xc>=x0&&xc<=W-padR){g.beginPath();g.moveTo(xc,Y(k.h));g.lineTo(xc,Y(k.l));g.stroke();}
    const left=Math.max(x0,xc-w/2),right=Math.min(W-padR,xc+w/2);
    if(right>left){const y1=Y(Math.max(k.o,k.c)),y2=Y(Math.min(k.o,k.c));g.fillRect(left,y1,right-left,Math.max(1,y2-y1));}
  });
  // ইন্ডিকেটর লাইন
  (o.lines || []).forEach((L, i) => {
    if (L.hide) return;
    g.strokeStyle = L.color || COLS[i % COLS.length]; g.lineWidth = 1.6; g.lineJoin = 'round'; g.beginPath(); let first = true, last = null;
    L.data.forEach(p => { const x = X(p.t + o.lstep / 2), y = Y(p.v); if (first || (last !== null && p.t - last > o.lstep * 3)) g.moveTo(x, y); else g.lineTo(x, y); first = false; last = p.t; }); g.stroke();
  });
  // এন্ট্রি / SL / টার্গেট লেভেল
  (o.hlines || []).forEach(L => {
    if(!Number.isFinite(L.v))return;
    const y=Y(L.v);
    g.strokeStyle=L.color;g.setLineDash([6,3]);g.lineWidth=1.1;g.beginPath();g.moveTo(x0,y);g.lineTo(W-padR,y);g.stroke();g.setLineDash([]);
    const name=({'এন্ট্রি':'Entry level','Entry':'Entry level','টার্গেট':'Target'})[L.name]||(typeof L.name==='string'&&L.name?L.name:'Level');
    callout(name,L.v,x0,y,x0+4,y-9,L.color,0);
  });
  if (R.ruler && R.ruler.id === cv._id && R.ruler.a) {
    const A = R.ruler.a, Bp = R.ruler.b || null, xa = X(A.t), ya = Y(A.p);
    g.fillStyle = '#f5c542'; g.beginPath(); g.arc(xa, ya, 4, 0, 6.3); g.fill();
    if (Bp) {
      const xb = X(Bp.t), yb = Y(Bp.p), dp = Bp.p - A.p, pc_ = A.p ? dp / A.p * 100 : 0, nb = Math.round((Bp.t - A.t) / o.step);
      g.strokeStyle = '#f5c542'; g.lineWidth = 1.5; g.setLineDash([5, 3]); g.beginPath(); g.moveTo(xa, ya); g.lineTo(xb, yb); g.stroke(); g.setLineDash([]);
      g.beginPath(); g.arc(xb, yb, 4, 0, 6.3); g.fill();
      pill(g, (dp >= 0 ? '+' : '') + fnum(dp, 100) + ' (' + (pc_ >= 0 ? '+' : '') + pc_.toFixed(2) + '%) · ' + nb + ' বার', Math.min(Math.max((xa + xb) / 2, 70), W - padR - 70), Math.min(ya, yb) - 14, '#f5c542', '#0b0f14', 'center');
    }
  }
  // ট্রেইলিং / ব্রেকইভেন SL-এর সিঁড়ি-রেখা
  (o.steps || []).forEach(L => {
    if (L.pts.length < 2) return;
    g.strokeStyle = L.color; g.lineWidth = 1.6; g.setLineDash([2, 2]); g.beginPath();
    L.pts.forEach((p, i) => { const x = X(p.t + markStep / 2), y = Y(p.v); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke(); g.setLineDash([]);
    const q=L.pts[L.pts.length-1];
    if(visibleMark({t:q.t,p:q.v})){const x=X(q.t+markStep/2),y=Y(q.v);callout('Trail SL',q.v,x,y,x,y+14,L.color,2);}
  });
  // এন্ট্রি → এক্সিট সংযোগ ও মার্কার
  const mi = (o.marks || []).find(m => m.k === 'in'), mo = (o.marks || []).find(m => m.k === 'out');
  if (mi && mo && !mi.reference && !mo.reference) { g.strokeStyle = mo.win ? CU : CD; g.setLineDash([3, 3]); g.lineWidth = 1.4; g.beginPath(); g.moveTo(X(mi.t + markStep / 2), Y(mi.p)); g.lineTo(X(mo.t + markStep / 2), Y(mo.p)); g.stroke(); g.setLineDash([]); }
  (o.marks || []).filter(visibleMark).forEach(m => {
    if(m.k==='mark'){
      const x=X(m.t+markStep/2),y=Y(m.p);
      g.fillStyle='#c3b6ff';g.beginPath();g.arc(x,y,4,0,Math.PI*2);g.fill();
      callout(m.reference?'Spot mark context':'MTM',m.p,x,y,x,y-16,'#c3b6ff',1);
      return;
    }
    if (m.k === 'part') { const px_ = X(m.t + markStep / 2), py_ = Y(m.p); g.fillStyle = '#f5c542'; g.beginPath(); g.moveTo(px_, py_ - 6); g.lineTo(px_ + 6, py_); g.lineTo(px_, py_ + 6); g.lineTo(px_ - 6, py_); g.closePath(); g.fill();
      const why=typeof m.why==='string'&&m.why.length<=18?m.why:'Partial';
      const quantity=Number.isSafeInteger(m.q)&&m.q>0?' ×'+m.q:' · qty unavailable';
      callout(why+quantity,m.p,px_,py_,px_,py_-20,'#f5c542',3);return;}
    const x = X(m.t + markStep / 2), y = Y(m.p), inn = m.k === 'in', col = inn ? '#4f9cff' : (m.win ? CU : CD);
    g.fillStyle = col; g.beginPath();
    if (inn) { g.moveTo(x, y + 3); g.lineTo(x - 6, y + 13); g.lineTo(x + 6, y + 13); } else { g.moveTo(x, y - 3); g.lineTo(x - 6, y - 13); g.lineTo(x + 6, y - 13); }
    g.closePath(); g.fill();
    callout(m.reference?(m.reference==='signal_close'?'Spot signal close':m.reference==='legacy_context'?'Legacy spot context':inn?'Spot entry context':'Spot exit context'):(inn?'Entry':'Exit'),m.p,x,y,x,inn?y+25:y-25,col,1);
  });
  // শিরোনাম + লেজেন্ড (ট্যাপ করলে লুকায়/দেখায়)
  g.textAlign = 'left'; g.textBaseline = 'alphabetic'; let lx = 6; o._leg = [];
  g.font = 'bold 11px sans-serif'; g.fillStyle = '#e8ebf0'; g.fillText(o.title, lx, 14); lx += g.measureText(o.title).width + 10; g.font = '10px sans-serif';
  (o.lines || []).forEach((L, i) => {
    const col = L.color || COLS[i % COLS.length], t = '● ' + L.name, w = g.measureText(t).width;
    if (L.name) { g.fillStyle = L.hide ? '#4d5a70' : col; g.fillText(t, lx, 14); o._leg.push({n: L.name, a: lx - 3, b: lx + w + 3}); lx += w + 10; }
  });
  // ক্রসহেয়ার
  if (R.cx != null) {
    const x = X(R.cx);
    if (x >= x0 && x <= W - padR) {
      g.strokeStyle = '#9aa7bb'; g.lineWidth = 1; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(x, padT); g.lineTo(x, H - padB); g.stroke();
      if (R.cy != null && R.cid === o.id) {
        g.beginPath(); g.moveTo(x0, R.cy); g.lineTo(W - padR, R.cy); g.stroke();
        const v = mn + (mx - mn) * (1 - (R.cy - padT) / (H - padT - padB));
        g.setLineDash([]); pill(g, fnum(v, dec), W - padR + 1, R.cy, '#3a4658', '#fff', 'left');
      }
      g.setLineDash([]);
      if (o.last) pill(g, hmOf(R.cx), x, H - 9, '#3a4658', '#fff', 'center');
    }
  }
  drawTradeCallouts(g,tradeLabels,x0+2,W-padR-2,padT+1,H-padB-1);
  g.setLineDash([]);
}
function stepSL(d, mIn, mOut) {
  const sl = d.marks && d.marks.slh; if (!mIn || !mOut || !sl || !sl.length || d.marks.sl0 == null) return [];
  const pts = [{t: mIn.t, v: d.marks.sl0}]; let cur = d.marks.sl0;
  sl.forEach(x => { pts.push({t: x.t, v: cur}); pts.push({t: x.t, v: x.p}); cur = x.p; });
  pts.push({t: mOut.t, v: cur});
  return [{color: '#e5894f', pts}];
}
// Retained spot references identify source candle starts, not premium
// execution times. Validate the distinct event anchor and exact source bar.
function recordedSpotChartMarks(d){
  const step=d.tf*60,end=d.open+375*60;
  const spotList=d.marks?.spot||[];
  return spotList.flatMap(m=>{
    if(spotList.filter(x=>x.k===m.k).length!==1)return [];
    const candle=d.spot.find(b=>b.t===m.t),events=d.marks.prem.filter(p=>p.k===m.k);
    if(!candle||m.p!==candle.c||events.length!==1||!['in','out'].includes(m.k))return [];
    const event=events[0].t,sourceEnd=Math.min(m.t+step,end);
    if(m.reference===undefined){
      // Old stored context lacks proof of the actual signal/complete source.
      // Preserve its exact retained candle only, never relabel as a fill.
      if(m.k==='in'&&m.t<=event||m.k==='out'&&m.t<=event&&event<sourceEnd)
        return [{...m,reference:'legacy_context',event_t:event,source_end:sourceEnd}];
      return [];
    }
    if(m.event_t!==event||m.source_end!==sourceEnd)return [];
    if(m.k==='in'&&['signal_close','entry_context_close'].includes(m.reference)&&sourceEnd<=event||
        m.k==='out'&&m.reference==='exit_context_close'&&m.t<=event&&event<sourceEnd)return [{...m}];
    return [];
  });
}
function recordedEntryPayoff(trade) {
  const isoDay = value => typeof value==='string' && /^\d{4}-\d{2}-\d{2}$/.test(value) ? Date.parse(value+'T00:00:00Z') : NaN;
  const observed = isoDay(trade.date);
  if(!Number.isFinite(observed) || !Number.isFinite(trade.spot) || trade.spot<=0 ||
     !/^([01]\d|2[0-3]):[0-5]\d$/.test(trade.in)) return null;
  const [hour,minute]=trade.in.split(':').map(Number);
  const source=trade.basket ? trade.legs : [{
    act:String(trade.side).split(' ')[0], opt:trade.option_type, strike:trade.option_strike,
    expiry:trade.expiry, qty:trade.qty, lots:trade.lots, entry:trade.entry, in:trade.in
  }];
  if(!Array.isArray(source) || !source.length || source.some(l=>!l || !l.in))return null;
  const legs=[];
  for(const l of source){
    if(l.in!==trade.in)continue; // Adjustments and re-entries occur after this snapshot.
    const days=(isoDay(l.expiry)-observed)/86400000+(930-hour*60-minute)/1440;
    if(!Number.isFinite(days)||days<0 || !['BUY','SELL'].includes(l.act) || !['CE','PE'].includes(l.opt)
       || !Number.isFinite(l.strike)||l.strike<=0 || !Number.isSafeInteger(l.qty)||l.qty<=0
       || !Number.isFinite(l.entry)||l.entry<0)return null;
    legs.push({act:l.act,opt:l.opt,strike:l.strike,ex:l.expiry,T_days:days,role:l.role,
      qty:l.qty,lots:Number.isSafeInteger(l.lots)?l.lots:'–',premium:l.entry,iv:null,delta:'–',theta:'–',vega:'–'});
  }
  if(!legs.length)return null;
  const first=legs.reduce((a,b)=>a.T_days<=b.T_days?a:b);
  return {recordedEntry:true,date:trade.date,time:trade.in,spot:trade.spot,legs,expiry:first.ex,
    T_days:first.T_days,atm_iv:null,rf:0.07,margin:trade.margin??null};
}
// Builder timestamps use exchange-session day/minute coordinates (no browser timezone conversion).
function retainedChartCase(chart,trade,runSettings){
  try{
    const cases=JSON.parse(runSettings)?.cases;
    if(!Array.isArray(cases)||typeof trade.case!=='string')return null;
    const matches=cases.map((c,i)=>c?.name===trade.case?i:-1).filter(i=>i>=0);
    const hasIndex=trade.case_index!==undefined&&trade.case_index!==null;
    const index=hasIndex?trade.case_index:matches.length===1?matches[0]:-1;
    if(!Number.isSafeInteger(index)||!matches.includes(index)||cases[index].on!==true)return null;
    const evidence=chart.case_evidence;
    // Older retained chart payloads had only a case name. With duplicates
    // even a later trade index cannot prove which case's chart was retained.
    if(evidence==null)return matches.length===1?{state:'legacy_unique_name'}:null;
    return evidence.case_name===trade.case&&evidence.case_index===index&&
      evidence.state===(hasIndex?'exact_case_index':'unique_legacy_name')?evidence:null;
  }catch(_){return null;}
}
function tradeChartIdentity(t){
  const ymd=x=>typeof x==='string' && /^\d{4}-\d{2}-\d{2}$/.test(x) && Number.isFinite(Date.parse(x+'T00:00:00Z')) &&
    new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
  const clock=x=>typeof x==='string' && /^([01]\d|2[0-3]):[0-5]\d$/.test(x);
  return ymd(t.date)&&ymd(t.expiry)&&t.expiry>=t.date&&typeof t.side==='string'&&
    /^(BUY|SELL) (CE|PE) \d+(\.\d+)?$/.test(t.side)&&clock(t.in)&&clock(t.out)&&
    t.out>=t.in&&[t.entry,t.exit].every(x=>Number.isFinite(x)&&x>=0);
}
function tradeChartEvidence(d,t){
  if(!d||d.error||!Number.isInteger(d.base)||!Number.isInteger(d.tf)||
     d.base<1||d.tf<d.base||d.tf>375||d.tf%d.base!==0)return false;
  const epoch=Date.parse(t.date+'T00:00:00Z')/1000;
  if(!Number.isSafeInteger(d.open)||d.open<epoch||d.open>epoch+86400-375*60)return false;
  const bars=(xs,step)=>Array.isArray(xs)&&xs.length<=375&&xs.every((b,i)=>
    b&&Number.isSafeInteger(b.t)&&b.t>=d.open&&b.t<d.open+375*60&&(!i||b.t-xs[i-1].t>=step*60)&&
    [b.o,b.h,b.l,b.c].every(x=>Number.isFinite(x)&&x>=0)&&b.h>=Math.max(b.o,b.c)&&b.l<=Math.min(b.o,b.c));
  const markers=(xs)=>Array.isArray(xs)&&xs.length<=375&&xs.every(m=>m&&['in','out','part'].includes(m.k)&&
    Number.isSafeInteger(m.t)&&m.t>=d.open&&m.t<d.open+375*60&&Number.isFinite(m.p)&&m.p>=0);
  if(!bars(d.spot,d.tf)||!d.spot.length||!bars(d.prem,d.base)||!markers(d.marks?.prem)||!markers(d.marks?.spot))return false;
  const ts=clock=>{const [h,m]=clock.split(':').map(Number);return epoch+(60*h+m)*60;};
  return [['in',t.in,t.entry],['out',t.out,t.exit]].every(([kind,time,price])=>{
    const matching=d.marks.prem.filter(m=>m.k===kind);
    return matching.length===1&&matching[0].t===ts(time)&&matching[0].p===price;
  });
}
function retainedBasketLevelLines(chart,receipt){
  if(chart?.level_evidence!=='recorded_basket_initial_plan'||!receipt||!Array.isArray(receipt.partial_targets)||!Array.isArray(chart.lines))return null;
  const expected=[['এন্ট্রি',receipt.raw_entry],...(receipt.initial_sl==null?[]:[['SL',receipt.initial_sl]]),
    ...(receipt.target==null?[]:[['টার্গেট',receipt.target]]),
    ...receipt.partial_targets.map(t=>[t?.tag,t?.price])];
  if(expected.some(([name,v])=>!['এন্ট্রি','SL','টার্গেট','T1','T2'].includes(name)||!Number.isFinite(v)||v<=0)||
      new Set(expected.map(x=>x[0])).size!==expected.length||
      chart.lines.length!==expected.length||!chart.lines.every((l,i)=>l&&l.name===expected[i][0]&&l.v===expected[i][1]))return null;
  return chart.lines;
}
async function openChart(i, legIndex=0, focusLeg=false) {
  const result=LAST, runSettings=LASTRUN, marketContext=META?.info;
  if(!Array.isArray(result?.trades)||!result.trades.length||!Number.isInteger(i))return;
  i=Math.max(0,Math.min(result.trades.length-1,i)); CH.i=i;
  const revision=++CH.revision;
  let ov = $('#chOv'); if (!ov) { ov = h('div', {id: 'chOv', style: 'position:fixed;inset:0;background:#0b0f14;z-index:30;overflow:auto;-webkit-overflow-scrolling:touch'}); document.body.append(ov); }
  if(ov._rs){window.removeEventListener('resize',ov._rs);ov._rs=null;}
  ov.innerHTML = ''; ov.hidden = false;
  const T=result.trades[i], N=result.trades.length;
  let staleShown=false;
  const navigate=(next,leg=0,focus=false)=>{
    if(CH.revision!==revision||ov.hidden)return;
    if(LAST!==result||LASTRUN!==runSettings||META?.info!==marketContext){
      if(!staleShown){staleShown=true;ov.append(h('div',{class:'warn',role:'status'},'Backtest or dataset changed. Close the replay and open the current result.'));}
      return;
    }
    if(!Number.isSafeInteger(next)||next<0||next>=N||!Number.isSafeInteger(leg)||leg<0)return;
    return openChart(next,leg,focus);
  };
  ov.setAttribute('role','region');
  ov.setAttribute('aria-label','Backtest trade replay');
  const nav = h('div', {style: 'position:sticky;top:0;z-index:6;background:#0b0f14ee;border-bottom:1px solid #2a3445;padding:8px 10px;display:flex;gap:6px;align-items:center'},
    h('button', {class:'btn s',disabled:i===0,'aria-label':'Previous trade',on:{click:()=>navigate(i-1)}},'◀'),
    h('div', {style: 'flex:1;text-align:center;line-height:1.2'}, h('b', {}, 'ট্রেড #' + (i + 1) + ' / ' + N), h('div', {style: 'font-size:11px;color:#8b96a8'}, T.date + ' (' + T.dow + ') · ' + T.case)),
    h('button', {class:'btn s',disabled:i===N-1,'aria-label':'Next trade',on:{click:()=>navigate(i+1)}},'▶'),
    h('button', {class: 'btn s', 'aria-label':'Toggle fullscreen', on: {click: () => { const e = ov; if (document.fullscreenElement) document.exitFullscreen(); else if (e.requestFullscreen) e.requestFullscreen().catch(() => {}); }}}, '⤢'),
    h('button', {class: 'btn s d', 'aria-label':'Close trade chart',on: {click: () => { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); CH.revision++; ov.hidden=true; if(ov._rs){window.removeEventListener('resize',ov._rs);ov._rs=null;} }}}, '✕'));
  ov.append(nav);
  const pc = T.net>0 ? '#26c281' : '#ff5d5d';
  ov.append(h('div', {style: 'margin:8px 10px;padding:10px 12px;border:1px solid #2a3445;border-left:4px solid ' + pc + ';border-radius:10px;background:#131922'},
    h('div', {style: 'display:flex;justify-content:space-between;align-items:baseline;gap:8px'},
      h('span', {style: 'font-weight:600'}, T.side), h('b', {style: 'font-size:20px;color:' + pc}, inr(T.net))),
    h('div', {style: 'font-size:12px;color:#8b96a8;margin-top:4px'}, 'এক্সপায়ারি ' + T.expiry + ' · DTE ' + T.dte),
    h('div', {style: 'display:flex;flex-wrap:wrap;gap:6px;margin-top:8px'},
      [['ইন', T.in + ' @ ' + T.entry], ['আউট', T.out + ' @ ' + T.exit], ['কারণ', T.reason], ['হোল্ড', T.hold + ' মি'], ['MAE', Number.isFinite(T.mae)&&T.mae>=0&&Number.isFinite(T.entry)&&T.entry>0?T.mae+'%':'Unavailable'], ['MFE', Number.isFinite(T.mfe)&&T.mfe>=0&&Number.isFinite(T.entry)&&T.entry>0?T.mfe+'%':'Unavailable'], ['R', T.r == null ? '–' : T.r]]
        .map(([k, v]) => h('span', {style: 'font-size:11px;background:#1b2330;border:1px solid #2a3445;border-radius:6px;padding:2px 7px'}, k + ' ', h('b', {}, String(v))))),
    (T.legs && !T.basket) ? h('div', {style: 'margin-top:8px;font-size:11px;color:#8b96a8'}, 'আংশিক বুকিং: ', T.legs.map(l => h('span', {style: 'display:inline-block;margin:2px 6px 0 0;background:#1b2330;border:1px solid #2a3445;border-radius:6px;padding:2px 7px;color:#e8ebf0'}, l.why + ' ×' + l.q + ' লট @ ' + l.px + ' (' + l.t + ')'))) : null));
  ov.append(h('section',{id:'tradeLiquidityDetails',style:'margin:8px 10px'},h('h3',{},'Trade Details · Entry / Exit liquidity & quantity'),
    tradeLiquidityDetails(T),h('div',{class:'note'},'Previous completed minute only. Volume/OI are provider-reported, not order-book depth. Stored lot differs from model lot when marked; no execution verification. MTM rows are not actual exits.')));
  const entryPayoff=recordedEntryPayoff(T);
  if(entryPayoff){
    const plot=h('div');
    const details=h('details',{class:'card'},h('summary',{},'Entry payoff · '+T.in+' IST'),
      h('div',{class:'note'},'বর্তমান LTP অনুপলব্ধ · Recorded backtest entry fills. No verified IV was stored, so scenario MTM is unavailable. Later trades and fees excluded.'),plot);
    details.addEventListener('toggle',()=>{
      if(details.open && !plot.childNodes.length)drawPayoff(plot,entryPayoff,{spot:0,iv:0,day:0});
    });
    ov.append(details);
  } else {
    ov.append(h('div',{class:'note'},'Entry payoff unavailable for this saved result.'));
  }
  let selected=T;
  if (T.basket) {
    const headers=['Leg','Strike','Expiry','Lots × size','Qty','Prev vol','OI','Liquidity','IN','OUT','Entry','Exit','P&L','Reason'];
    const legs=Array.isArray(T.legs)?T.legs:[];
    const table=h('table',{},h('thead',{},h('tr',{},headers.map(x=>h('th',{},x)))),
      h('tbody',{},legs.map(l=>h('tr',{},[
        l.act+' '+l.opt+(l.role==='hedge'?' (হেজ)':''),l.strike,l.expiry,liqLots(l),liqNum(l.qty),
        liqVol(l.liquidity),liqNum(l.liquidity?.oi),liqText(l.liquidity),l.in,l.out,l.entry,l.exit,liqNum(l.pnl),l.why
      ].map(x=>h('td',{},String(x??'–')))))));
    ov.append(h('div',{class:'scroll',style:'margin:8px 10px'},table),
      h('div',{class:'note'},'মার্জিন ≈ '+inr(T.margin)+' · ROM '+(T.rom==null?'–':T.rom+'%')+
        ' · MTM '+inr(T.mtm_low)+' / '+inr(T.mtm_peak)));
    if (Array.isArray(T.events)&&T.events.length)ov.append(h('div',{class:'note'},'ঘটনা: '+T.events.join(' · ')));
    const pick=h('select',{'aria-label':'Backtest basket leg',on:{change:e=>{
      if(!/^[0-9]+$/.test(String(e.target.value)))return;
      const j=Number(e.target.value);if(Number.isSafeInteger(j)&&j>=0&&j<legs.length)return navigate(i,j,true);
    }}},
      legs.map((l,j)=>h('option',{value:j,selected:j===legIndex},(j+1)+'. '+l.act+' '+l.opt+' '+l.strike+' · '+l.expiry)));
    ov.append(h('label',{style:'display:block;margin:8px 10px'},'Basket leg · ',pick));
    if(focusLeg)pick.focus({preventScroll:true});
    const l=legs[legIndex];
    selected=l && {date:T.date,case:T.case,side:[l.act,l.opt,l.strike].join(' '),expiry:l.expiry,
      in:l.in,out:l.out,entry:l.entry,exit:l.exit,qty:l.qty,slh:l.slh,sl0:l.sl0,exit_is_mark:l.exit_is_mark===true,chart_levels:l.chart_levels,
      legs:Array.isArray(l.exit_details)?l.exit_details.filter(x=>x&&typeof x.time==='string'&&
        Number.isFinite(x.price)&&Number.isSafeInteger(x.lots)&&x.lots>0)
        .map(x=>({t:x.time,px:x.price,q:x.lots,why:x.why})):[]};
  }
  const loading = h('div', {class: 'note', role:'status', style: 'margin:10px'}, 'চার্ট লোড হচ্ছে...'); ov.append(loading);
  const fail=msg=>{ov.append(h('div',{class:'warn',role:'status',style:'margin:10px'},msg));};
  if(!selected || typeof runSettings!=='string' || !tradeChartIdentity(selected)){
    loading.remove(); fail('Recorded backtest settings or complete leg evidence unavailable.'); return;
  }
  let d;
  const readChart=api;
  {
    // Direct, unsaved chart requests carry the actual model source receipt.
    // Stored chart reads remain exactly owner/run/leg-scoped.
    const api=(path,payload)=>readChart(path,path==='/api/chart'?{...payload,
      ib:selected.ib,spot:selected.spot,spot_context_only:T.basket===true}:payload);
  try {
    d=result.saved_run?await api('/api/vault/run_chart',{run_id:result.saved_run.run_id,trade_index:i,leg_index:T.basket?legIndex:0}):await api('/api/chart',{settings:JSON.parse(runSettings),date:selected.date,side:selected.side,case_index:T.case_index,
      expiry:selected.expiry,in:selected.in,out:selected.out,entry:selected.entry,exit:selected.exit,
      case:selected.case,legs:selected.legs,slh:selected.slh,sl0:selected.sl0,basket_leg:T.basket===true,chart_levels:selected.chart_levels});
  } catch (_) {d=null;}
  }
  if(ov.hidden||CH.revision!==revision)return;
  loading.remove();
  if(LAST!==result||LASTRUN!==runSettings||META?.info!==marketContext){
    fail('Backtest or dataset changed. Open a trade from the current result.'); return;
  }
  if(!tradeChartEvidence(d,selected)){
    fail('Chart unavailable: historical candles or recorded markers could not be matched.'); return;
  }
  const chartCase=retainedChartCase(d,T,runSettings);
  if(!chartCase){
    // Preserve independent recorded candles and trade markers. A newer
    // basket initial-plan receipt is independent of case-conditioned lines.
    d={...d,overlays:[],panes:[],pov:[],ppan:[],
      lines:T.basket&&d.level_evidence==='recorded_basket_initial_plan'?d.lines:[]};
    ov.append(h('div',{class:'note',id:'gbTradechartCaseEvidence',role:'status'},
      'Case-conditioned indicators and levels unavailable: retained case identity is ambiguous or unmatched. Recorded candles and trade markers are unchanged.'));
  }else ov.append(h('div',{class:'note',id:'gbTradechartCaseEvidence',role:'status'},
    chartCase.state==='exact_case_index'?'Recorded strategy case #'+(chartCase.case_index+1)+' · '+chartCase.case_name:
      'Legacy case name unique in the recorded settings; no exact case-index chart receipt.'));
  const t0=d.open, t1=t0+375*60, full=t1-t0, base=d.base*60, tfs=d.tf*60;
  const win=(T.basket ? T.legs[legIndex].pnl : T.net)>0;
  // Do not pin any marker to a substitute candle when that minute is missing.
  const observed=(bars,step,m)=>bars.some(b=>m.t>=b.t&&m.t<b.t+step);
  const validPrem=d.marks.prem.filter(m=>observed(d.prem,base,m)).map(m=>({...m}));
  const validSpot=recordedSpotChartMarks(d);
  const spotNote=validSpot.map(m=>{
    const label=m.reference==='signal_close'?'Spot signal close':m.reference==='legacy_context'?'Legacy recorded spot context (completion not verified)':
      m.k==='in'?'Spot entry context close':'Spot exit context close';
    return label+' · source '+hmOf(m.t)+'–'+hmOf(m.source_end)+' IST · premium '+(m.k==='in'?'entry ':'exit ')+hmOf(m.event_t)+' IST';
  }).join(' · ');
  ov.append(h('div',{class:'note',id:'gbTradechartSpotReference',role:'status'},(spotNote?spotNote+' · ':'')+
    (2-validSpot.length)+' spot reference(s) unavailable; no substitute candle. Spot references are not fills.'));
  const withheld=d.marks.prem.length-validPrem.length;
  const mIn=validPrem.find(m=>m.k==='in'),mOut=validPrem.find(m=>m.k==='out');
  if(selected.exit_is_mark===true){for(const xs of [validPrem,validSpot])for(const m of xs)if(m.k==='out')m.k='mark';}
  ov.append(h('div',{class:'note'},'Historical backtest · simulated trade marks, not broker fills'+
    (withheld?' · '+withheld+' premium marker(s) unavailable at missing candle times':'')));
  const R = {a:t0,b:t1,cx:null,cy:null,cid:null,rangeMode:'full'};
  const displayChoices=[...new Set([d.tf,3,5,10,15,20,25,30,45,60,75,90,120,125])]
    .filter(n=>n>=d.tf&&n%d.tf===0&&n%d.base===0&&!(n===d.tf&&n===d.base)).sort((a,b)=>a-b);
  if(!displayChoices.includes(CHS.displayMinutes))CHS.displayMinutes=0;
  const displayCache=new Map();
  const displayFor=minutes=>{
    if(displayCache.has(minutes))return displayCache.get(minutes);
    const spotStep=minutes?minutes*60:tfs,premStep=minutes?minutes*60:base;
    const s=minutes?aggregateReplayBars(d.spot,tfs,spotStep,t0,t1):{bars:d.spot};
    const p=minutes?aggregateReplayBars(d.prem,base,premStep,t0,t1):{bars:d.prem};
    const spotMarks=minutes?validSpot.filter(m=>observed(s.bars,spotStep,m)):validSpot;
    const premMarks=minutes?validPrem.filter(m=>observed(p.bars,premStep,m)):validPrem;
    const result={minutes,spot:s.bars,prem:p.bars,spotStep,premStep,spotExpected:s.expected,premExpected:p.expected,spotMarks,premMarks};
    displayCache.set(minutes,result);return result;
  };
  let display=displayFor(CHS.displayMinutes),rangeSelect=null;
  const volume=chartVolumeEvidence(d);
  const zone = mIn && mOut && selected.exit_is_mark!==true ? {a: mIn.t, b: mOut.t + base, color: win ? 'rgba(38,194,129,.07)' : 'rgba(255,93,93,.07)'} : null;
  const recordedLegLevels=T.basket?retainedBasketLevelLines(d,selected.chart_levels):null;
  const legLevels=T.basket?recordedLegLevels||[]:d.lines||[];
  if(T.basket)ov.append(h('div',{class:'note',id:'gbTradechartLegLevels',role:'status'},
    recordedLegLevels?'Selected leg · recorded initial modeled plan (entry, SL, targets). Trailing level history not retained.':
      'Selected leg initial levels unavailable in the retained report; parent-case levels are not substituted.'));
  const lv = nm => legLevels.find(l => l.name === nm);
  const bands = [];
  if (lv('এন্ট্রি') && lv('SL')) bands.push({v1: lv('এন্ট্রি').v, v2: lv('SL').v, color: 'rgba(255,93,93,.10)'});
  if (lv('এন্ট্রি') && lv('টার্গেট')) bands.push({v1: lv('এন্ট্রি').v, v2: lv('টার্গেট').v, color: 'rgba(38,194,129,.10)'});
  const ctl = h('div', {style: 'display:flex;gap:6px;flex-wrap:wrap;margin:0 10px 8px'});
  ov.append(ctl);
  const displayEvidence=h('div',{id:'gbTradechartDisplayEvidence',class:'note',role:'status',style:'margin:0 10px 8px'});
  ov.append(displayEvidence);
  const updateDisplayEvidence=()=>{
    const recorded='Indicators and event anchors retain recorded '+d.tf+'m signal / '+d.base+'m premium source intervals.';
    if(!display.minutes){displayEvidence.textContent='Recorded candles · Spot '+d.tf+'m / Premium '+d.base+'m. '+recorded;return;}
    const withheld=validSpot.length+validPrem.length-display.spotMarks.length-display.premMarks.length;
    displayEvidence.textContent=display.minutes+'m display only · Spot '+display.spot.length+'/'+display.spotExpected+
      ' complete intervals · Premium '+display.prem.length+'/'+display.premExpected+' complete intervals. Missing or partial intervals are not filled.'+
      ((t1-t0)%display.premStep?' Short closing interval omitted.':'')+(withheld?' '+withheld+' marker(s) omitted across incomplete display intervals.':'')+' '+recorded;
  };
  const ctxBox = h('div', {style: 'margin:0 10px 8px'}); ov.append(ctxBox);
  const drawCtxBox = () => { ctxBox.innerHTML = ''; if (!CHS.ctx || !d.ctx) return; const cv = h('canvas', {style: 'display:block;border-radius:8px'}); ctxBox.append(h('div', {style: 'font-size:11px;color:#8b96a8;margin-bottom:3px'}, 'মাল্টি-ডে প্রেক্ষাপট (আগের দিনগুলো + আজ, ' + d.tf + 'm বার; PDH/PDL ও গ্যাপ)'), cv); drawCtx(cv, d); };
  const infoTime = h('span',{class:'gb-tradechart-inspector-time'},'Select a candle');
  const info = h('div',{class:'gb-tradechart-inspector-body',tabindex:0},'Tap for crosshair details. Drag horizontally to pan; scroll vertically to move between panes. Pinch to zoom, double-tap to fit the day. Tap an indicator name to hide/show it.');
  const inspector = h('aside',{id:'gbTradeCrosshairDetails',class:'gb-tradechart-inspector','aria-label':'Crosshair details'},
    h('div',{class:'gb-tradechart-inspector-head'},h('b',{},'Crosshair details'),infoTime),info);
  const box = h('div', {class:'gb-tradechart-plot',style:'touch-action:pan-y;user-select:none;-webkit-user-select:none'});
  ov.append(h('div',{class:'gb-tradechart-layout'},inspector,box));
  let panes = []; const paneCanvases=new Map();
  const mk = (id, h_, o) => { const cv = h('canvas', {'aria-label':id==='spot'?'Historical spot chart':id==='prem'?'Historical option premium chart':id,style: 'display:block;border-bottom:1px solid #1c2431;touch-action:pan-y'}); cv._id = id; cv._H = h_; cv._o = o; return cv; };
  const lines = (arr, tag) => (arr || []).map(x => ({name: x.name, data: x.data, hide: !!CHS.hide[tag + x.name], tag}));
  function build() {
    const children=[];panes=[];
    const v=CHS.view,single=v!=='both',Hm=single?330:250,list=[];
    updateDisplayEvidence();
    if(v!=='prem'&&display.spot.length){
      list.push(['spot',Hm,{title:'Index Spot '+display.spotStep/60+'m',bars:display.spot,step:display.spotStep,markStep:tfs,lstep:tfs,lines:lines(d.overlays,'s:'),zone,boxes:CHS.fvg?d.fvg:[],hlines:[
        d.pdh!=null?{v:d.pdh,name:'PDH',color:'#8b96a8'}:null,d.pdl!=null?{v:d.pdl,name:'PDL',color:'#8b96a8'}:null].filter(Boolean),marks:display.spotMarks.map(m=>Object.assign({win},m))}]);
      if(CHS.vol){
        children.push(h('div',{class:'note',id:'gbTradechartVolumeEvidence',role:'status'},'Recorded chart-input volume '+d.tf+'m · Positive '+volume.positive+' · Zero '+volume.zero+' · Unknown '+volume.unknown+' · RVOL '+rvolTxt(d,volume)+' (last recorded / prior same-session bars). Model-input volume can be a futures proxy; not order-book depth.'+(d.volume_evidence_version===1?'':' Legacy retained volume: original count completeness is not verified.')));
        if(volume.positive+volume.zero)list.push(['vol',90,{title:'Volume '+d.tf+'m (RVOL: '+rvolTxt(d,volume)+')',step:tfs,lstep:tfs,hist:volume.bars,zone}]);
      }
      (d.panes||[]).forEach((p,k)=>list.push(['sp'+k,110,{title:p.name+' · '+d.tf+'m source',step:tfs,lstep:tfs,lines:[{name:'',data:p.data,color:'#56b6c2'}],hl:p.hl,zone}]));
    }else if(v!=='prem')children.push(h('div',{class:'warn'},'No complete Index Spot display candles at the selected interval.'));
    if(v!=='spot'&&display.prem.length){
      list.push(['prem',Hm,{title:'Option Premium '+display.premStep/60+'m · '+selected.side.replace(/^BUY |^SELL /,'')+' · '+selected.expiry,bars:display.prem,step:display.premStep,markStep:base,lstep:tfs,lines:lines(d.pov,'p:'),hlines:legLevels,steps:stepSL(d,mIn,mOut),zone,bands,marks:display.premMarks.map(m=>Object.assign({win},m))}]);
      (d.ppan||[]).forEach((p,k)=>list.push(['pp'+k,110,{title:p.name+' · Premium '+d.tf+'m source',step:tfs,lstep:tfs,lines:[{name:'',data:p.data,color:'#56b6c2'}],hl:p.hl,zone}]));
    }else if(v!=='spot')children.push(h('div',{class:'warn'},'No complete Option Premium display candles at the selected interval.'));
    list.forEach(([id,H_,o],k)=>{o.id=id;o.last=k===list.length-1;const cv=paneCanvases.get(id)||mk(id,H_,o);cv._H=H_;cv._o=o;paneCanvases.set(id,cv);children.push(cv);panes.push(cv);});
    box.replaceChildren(...children);resize();
  }
  function resize() { const W = Math.max(box.clientWidth, 200); panes.forEach(cv => setupCv(cv, W, cv._H)); redraw(); }
  let raf = 0;
  function redraw() { if (raf) return; raf = requestAnimationFrame(() => { raf=0;if(ov.hidden||revision!==CH.revision)return;panes.forEach(cv => drawPane(cv, cv._o, R)); }); }
  const plotW = () => (panes[0] ? panes[0]._w : 300) - 52 - 2;
  const tAt = x => R.a + (x - 2) / plotW() * (R.b - R.a);
  function setRange(a,b,mode='custom') {
    const minS = Math.max(base * 6, 1080); let span = Math.min(Math.max(b - a, minS), full);
    const c = (a + b) / 2; a = c - span / 2; b = c + span / 2;
    if (a < t0) { b += t0 - a; a = t0; } if (b > t1) { a -= b - t1; b = t1; }
    R.a=Math.max(a,t0);R.b=Math.min(b,t1);R.rangeMode=R.a===t0&&R.b===t1?'full':mode;
    if(rangeSelect)rangeSelect.value=R.rangeMode;redraw();
  }
  const fitDay = () => setRange(t0,t1,'full');
  const fitTrade = () => { if (mIn && mOut) setRange(mIn.t-40*60,mOut.t+40*60,'trade'); };
  const zoom = k => { const c = (R.a + R.b) / 2, s = (R.b - R.a) * k / 2; setRange(c - s, c + s); };
  const pan = k => { const s = (R.b - R.a) * k; setRange(R.a + s, R.b + s); };
  const chip = (txt, fn, on) => h('button', {class: 'btn s', style: on ? 'background:#4f9cff;border-color:#4f9cff;color:#fff' : '', on: {click: fn}}, txt);
  function drawCtl() {
    ctl.innerHTML='';
    const view=h('select',{'aria-label':'Chart view',on:{change:e=>{if(!['both','spot','prem'].includes(e.target.value))return;CHS.view=e.target.value;build();}}},
      h('option',{value:'both'},'Both'),h('option',{value:'spot'},'Index Spot'),h('option',{value:'prem'},'Option Premium'));view.value=CHS.view;
    const tf=h('select',{'aria-label':'Display timeframe',on:{change:e=>{
      const n=Number(e.target.value);if(n!==0&&!displayChoices.includes(n))return;
      CHS.displayMinutes=n;display=displayFor(n);R.ruler=null;build();
      if(R.cx!=null)showInfo(R.cx);else{infoTime.textContent='Select a candle';info.replaceChildren('Select a candle to view displayed OHLC and recorded indicators.');}
    }}},h('option',{value:'0'},'Recorded intervals'),displayChoices.map(n=>h('option',{value:n},n+'m display')));tf.value=String(display.minutes);
    rangeSelect=h('select',{'aria-label':'Trade range',on:{change:e=>{if(e.target.value==='full')fitDay();else if(e.target.value==='trade')fitTrade();}}},
      h('option',{value:'full'},'Full session'),h('option',{value:'trade',disabled:!mIn||!mOut},'Focus trade'),h('option',{value:'custom',disabled:true},'Custom range'));rangeSelect.value=R.rangeMode;
    const field=(name,input)=>h('label',{},h('span',{},name),input);
    ctl.append(h('div',{class:'gb-tradechart-primary-controls'},field('View',view),field('Timeframe',tf),field('Trade range',rangeSelect)));
    ctl.append(chip('＋',()=>zoom(.6)),chip('－',()=>zoom(1.6)),chip('⟵',()=>pan(-.3)),chip('⟶',()=>pan(.3)),
      chip('Ruler',()=>{CHS.ruler=!CHS.ruler;R.ruler=null;drawCtl();redraw();},CHS.ruler),
      chip('Volume',()=>{CHS.vol=!CHS.vol;drawCtl();build();},CHS.vol),
      chip('FVG',()=>{CHS.fvg=!CHS.fvg;drawCtl();build();},CHS.fvg),
      chip('3 days',()=>{CHS.ctx=!CHS.ctx;drawCtl();drawCtxBox();},CHS.ctx));
  }
  const find = (arr, t, step) => arr.find(k => t >= k.t && t < k.t + step);
  function showInfo(t) {
    const a=find(display.spot,t,display.spotStep),b=find(display.prem,t,display.premStep);
    const row=(name,value,kind='')=>h('div',{class:'gb-tradechart-detail-row'},
      h('span',{},name),h('span',{class:kind},value));
    const prices=(title,candle)=>{
      const label=h('b',{class:'gb-tradechart-detail-title'},title);
      if(!candle)return h('section',{},label,h('div',{class:'gb-tradechart-unavailable'},'Unavailable at this time'));
      return h('section',{},label,
        row('Open',String(candle.o)),row('High',String(candle.h)),
        row('Low',String(candle.l)),row('Close',String(candle.c),candle.c>=candle.o?'gb-tradechart-up':'gb-tradechart-down'));
    };
    const indicators=(title,series)=>{
      const items=series.filter(L=>L&&typeof L.name==='string'&&L.name.trim());
      if(!items.length)return null;
      return h('section',{},h('b',{class:'gb-tradechart-detail-title'},title),items.map(L=>{
        const point=Array.isArray(L.data)?L.data.find(q=>q&&Number.isFinite(q.t)&&t>=q.t&&t<q.t+tfs):null;
        return row(L.name,Number.isFinite(point?.v)?point.v.toFixed(2):'Unavailable',
          Number.isFinite(point?.v)?'':'gb-tradechart-unavailable');
      }));
    };
    infoTime.textContent=hmOf(t)+' IST';
    const recordedVolume=find(volume.bars,t,tfs);
    info.replaceChildren(prices('Index Spot',a),prices('Option Premium',b),
      h('section',{},h('b',{class:'gb-tradechart-detail-title'},'Recorded chart-input volume '+d.tf+'m'),
        row('Volume',volumeCount(recordedVolume?.v)?String(recordedVolume.v):'Unavailable',volumeCount(recordedVolume?.v)?'':'gb-tradechart-unavailable')),
      ...[indicators('Spot indicators',[...(d.overlays||[]),...(d.panes||[])]),
          indicators('Premium indicators',[...(d.pov||[]),...(d.ppan||[])])].filter(Boolean));
  }
  // টাচ/মাউস
  const P = new Map(); let pinch = null, tapAt = 0, gesture = null;
  const local = e => { for (const cv of panes) { const r = cv.getBoundingClientRect(); if (e.clientY >= r.top && e.clientY <= r.bottom) return {cv, x: e.clientX - r.left, y: e.clientY - r.top}; } const r = panes[0].getBoundingClientRect(); return {cv: panes[0], x: e.clientX - r.left, y: 0}; };
  function cross(e) {
    const L = local(e), t = tAt(L.x), snapped = t0 + Math.floor((t - t0) / base) * base + base / 2;
    if (t < t0 || t >= t1 || t >= R.b || t < R.a) return;
    R.cx = snapped; R.cy = L.y; R.cid = L.cv._id; showInfo(snapped); redraw();
  }
  box.addEventListener('pointerdown', e => {
    if (!panes.length || (e.pointerType === 'mouse' && e.button !== 0)) return;
    P.set(e.pointerId, {x: e.clientX, y: e.clientY});
    try { box.setPointerCapture(e.pointerId); } catch (_) {}
    if (P.size === 1) {
      gesture = {mode:'pending',x:e.clientX,y:e.clientY,a:R.a,b:R.b};
      cross(e);
    } else {
      // A multi-touch sequence is never a tap, even when the fingers hardly move
      // or one finger leaves earlier. A third finger cancels the pinch geometry.
      tapAt = 0; R.cx = null;
      if (P.size === 2 && gesture.mode !== 'multi' && gesture.mode !== 'cancel') {
        const [p,q] = [...P.values()], r = box.getBoundingClientRect();
        pinch = {d:Math.hypot(p.x-q.x,p.y-q.y)||1,a:R.a,b:R.b,m:(p.x+q.x)/2-r.left};
        gesture.mode = 'multi';
      } else { pinch = null; gesture.mode = 'cancel'; }
      redraw();
    }
  });
  box.addEventListener('pointermove', e => {
    if (!panes.length) return;
    const prev = P.get(e.pointerId);
    if (!prev) { if (!P.size && e.pointerType === 'mouse') cross(e); return; }
    P.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if (P.size === 2 && pinch) {
      const [p,q] = [...P.values()], r = box.getBoundingClientRect(), dist = Math.hypot(p.x-q.x,p.y-q.y)||1, mid=(p.x+q.x)/2-r.left;
      const span=(pinch.b-pinch.a)*pinch.d/dist, tc=pinch.a+(pinch.m-2)/plotW()*(pinch.b-pinch.a), f=(mid-2)/plotW();
      setRange(tc-f*span,tc-f*span+span); return;
    }
    if (P.size !== 1 || !gesture || gesture.mode === 'multi' || gesture.mode === 'cancel') return;
    const dx=e.clientX-gesture.x, dy=e.clientY-gesture.y;
    if (gesture.mode === 'pending' && Math.abs(dx)+Math.abs(dy)>=8) {
      gesture.mode = e.pointerType !== 'mouse' && Math.abs(dy)>Math.abs(dx) ? 'scroll' : 'pan';
      tapAt=0;
    }
    if (gesture.mode === 'pan') {
      const shift=-dx/plotW()*(gesture.b-gesture.a);
      R.cx=null; setRange(gesture.a+shift,gesture.b+shift);
    } else if (gesture.mode === 'pending') cross(e);
  });
  const up = e => {
    if (!P.delete(e.pointerId)) return;
    if (P.size < 2) pinch=null;
    if (P.size) return;
    const was=gesture; gesture=null;
    if (!was || was.mode !== 'pending' || Math.abs(e.clientX-was.x)+Math.abs(e.clientY-was.y)>=8 || !panes.length) { tapAt=0; return; }
    const L = local(e), o = L.cv._o;
    if (L.y < 22 && o._leg) { const hit = o._leg.find(z => L.x >= z.a && L.x <= z.b); if (hit) { const key = (o.id.startsWith('p') && o.id !== 'prem' ? 'p:' : (o.id === 'prem' ? 'p:' : 's:')) + hit.n; CHS.hide[key] = !CHS.hide[key]; tapAt=0; build(); return; } }
    if (CHS.ruler && L.cv._inv) {
      const tt = t0 + Math.floor((tAt(L.x) - t0) / L.cv._o.step) * L.cv._o.step, pt = {t: tt, p: L.cv._inv(L.y)};
      if (!R.ruler || R.ruler.id !== L.cv._id || R.ruler.b) R.ruler = {id: L.cv._id, a: pt, b: null}; else R.ruler.b = pt;
      tapAt=0; redraw(); return;
    }
    const now = Date.now(); if (tapAt && now - tapAt < 320) { fitDay(); tapAt = 0; } else tapAt = now;
  };
  const cancel = e => {
    if (!P.delete(e.pointerId)) return;
    pinch=null; tapAt=0; R.cx=null;
    if (gesture) gesture.mode='cancel';
    if (!P.size) gesture=null;
    redraw();
  };
  box.addEventListener('pointerup', up);
  box.addEventListener('pointercancel', cancel);
  box.addEventListener('lostpointercapture', cancel);
  box.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') { R.cx = null; redraw(); } });
  box.addEventListener('wheel', e => { e.preventDefault(); if(!panes.length)return; const L = local(e), t = tAt(L.x), k = e.deltaY > 0 ? 1.18 : 0.85, f = (L.x - 2) / plotW(); const span = (R.b - R.a) * k; setRange(t - f * span, t - f * span + span); }, {passive: false});
  ov._rs && window.removeEventListener('resize', ov._rs); ov._rs = () => resize(); window.addEventListener('resize', ov._rs);
  drawCtl(); build(); drawCtxBox();
  ov.append(h('div', {class: 'note', style: 'margin:0 10px 24px'}, 'Premium Entry = modeled entry (blue); Premium Exit = modeled exit (green/red). Spot references are contextual, not spot fills. MTM is a mark, not an exit. Price-level labels identify the entry level, initial SL, targets and Trail SL; displaced badges connect to their exact recorded anchors. Indicators are those used by this case.'));
}
function volumeCount(v){return Number.isSafeInteger(v)&&v>=0;}
function chartVolumeEvidence(d){
  const points=new Map(), duplicates=new Set();
  for(const p of Array.isArray(d.vol)?d.vol:[]){
    if(!p||!Number.isSafeInteger(p.t))continue;
    if(points.has(p.t))duplicates.add(p.t);
    points.set(p.t,p);
  }
  let positive=0,zero=0,unknown=0;
  const bars=(Array.isArray(d.spot)?d.spot:[]).map(b=>{
    const p=points.get(b.t),v=p&&!duplicates.has(b.t)&&volumeCount(p.v)?p.v:null;
    if(v===null)unknown++;else if(v===0)zero++;else positive++;
    return {t:b.t,v,up:b.c>=b.o};
  });
  return {bars,positive,zero,unknown};
}
function rvolTxt(d,evidence=chartVolumeEvidence(d)){
  const {bars,unknown}=evidence,n=bars.length,step=d.tf*60;
  if(n<6||unknown||!Number.isSafeInteger(step)||step<=0||
      !Number.isSafeInteger(d.open)||bars.some((b,i)=>b.t!==d.open+i*step))return 'Unavailable';
  const avg=bars.slice(0,-1).reduce((a,b)=>a+b.v/(n-1),0);
  const ratio=avg>0?bars[n-1].v/avg:NaN;
  return Number.isFinite(ratio)?ratio.toFixed(2)+'×':'Unavailable';
}
function drawCtx(cv, d) {
  const W = Math.max(cv.parentNode.clientWidth - 20, 220), H = 190, dpr = Math.min(window.devicePixelRatio || 1, 2);
  cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + 'px'; cv.style.height = H + 'px'; const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = '#10151d'; g.fillRect(0, 0, W, H);
  const all = []; d.ctx.forEach(c => c.bars.forEach(b => all.push(b))); if (!all.length) return;
  let mx = Math.max(...all.map(b => b[1])), mn = Math.min(...all.map(b => b[2])); const pd = (mx - mn) * 0.06; mx += pd; mn -= pd;
  const n = all.length, L = 4, R_ = 52, bw = (W - L - R_) / n, Y = v => 8 + (H - 22) * (1 - (v - mn) / (mx - mn));
  let k = 0;
  d.ctx.forEach((c, ci) => {
    c.bars.forEach(b => { const x = L + (k + 0.5) * bw, up = b[3] >= b[0]; g.strokeStyle = g.fillStyle = up ? CU : CD; g.beginPath(); g.moveTo(x, Y(b[1])); g.lineTo(x, Y(b[2])); g.stroke(); g.fillRect(x - Math.max(bw * 0.35, 0.5), Y(Math.max(b[0], b[3])), Math.max(bw * 0.7, 1), Math.max(1, Math.abs(Y(b[0]) - Y(b[3])))); k++; });
    if (ci > 0) { const x = L + (k - c.bars.length) * bw; g.strokeStyle = '#2a3445'; g.beginPath(); g.moveTo(x, 4); g.lineTo(x, H - 14); g.stroke();
      const pv = d.ctx[ci - 1].bars, gap = c.bars[0][0] - pv[pv.length - 1][3]; g.fillStyle = gap >= 0 ? CU : CD; g.font = '10px sans-serif'; g.textAlign = 'left'; g.fillText('গ্যাপ ' + (gap >= 0 ? '+' : '') + gap.toFixed(0), x + 3, 12); }
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center'; g.fillText(c.date.slice(5), L + (k - c.bars.length / 2) * bw, H - 4);
  });
  [[d.pdh, 'PDH'], [d.pdl, 'PDL']].forEach(([v, nm]) => { if (v == null) return; g.strokeStyle = '#8b96a8'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(L, Y(v)); g.lineTo(W - R_, Y(v)); g.stroke(); g.setLineDash([]); g.fillStyle = '#8b96a8'; g.textAlign = 'left'; g.fillText(nm + ' ' + v.toFixed(0), W - R_ + 3, Y(v) + 3); });
}
function rgba(hex, a) { const n = parseInt(hex.slice(1), 16); return 'rgba(' + (n >> 16) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')'; }
function drawLine(id, arr, color, fill) {
  const cv = $('#' + id); if (!cv || !arr || !arr.length) return;
  const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  if (!W) return;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr);
  const e = [0].concat(arr), mn = Math.min(...e, 0), mx = Math.max(...e, 0), padL = 8, padR = 8, padT = 16, padB = 14;
  const X = i => padL + (W - padL - padR) * i / Math.max(e.length - 1, 1), Y = v => H - padB - (H - padT - padB) * (v - mn) / Math.max(mx - mn, 1);
  g.font = '10px sans-serif'; g.textBaseline = 'middle';
  for (let k = 0; k <= 3; k++) {
    const v = mn + (mx - mn) * k / 3, y = Y(v);
    g.strokeStyle = '#16251d'; g.lineWidth = 1; g.beginPath(); g.moveTo(padL, y); g.lineTo(W - padR, y); g.stroke();
    g.fillStyle = '#5d7268'; g.textAlign = 'left'; g.fillText(Math.round(v).toLocaleString('en-IN'), padL + 2, y - 7);
  }
  g.strokeStyle = '#2f4a3b'; g.setLineDash([4, 4]); g.beginPath(); g.moveTo(padL, Y(0)); g.lineTo(W - padR, Y(0)); g.stroke(); g.setLineDash([]);
  const up = e[e.length - 1] >= 0, lc = id === 'eq' ? (up ? '#2ee27d' : '#ff5a67') : color;
  const grd = g.createLinearGradient(0, padT, 0, H - padB); grd.addColorStop(0, rgba(lc, id === 'eq' ? .30 : .26)); grd.addColorStop(1, rgba(lc, 0));
  g.beginPath(); e.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v)));
  g.lineTo(X(e.length - 1), Y(0)); g.lineTo(X(0), Y(0)); g.closePath(); g.fillStyle = grd; g.fill();
  g.strokeStyle = lc; g.lineWidth = 2; g.lineJoin = 'round'; g.shadowColor = lc; g.shadowBlur = 8; g.beginPath();
  e.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); g.shadowBlur = 0;
  const lx = X(e.length - 1), ly = Y(e[e.length - 1]), lab = Math.round(e[e.length - 1]).toLocaleString('en-IN'), w = g.measureText(lab).width + 12;
  g.fillStyle = lc; g.beginPath(); g.arc(lx, ly, 3.5, 0, 7); g.fill();
  g.fillStyle = lc; g.beginPath(); (g.roundRect ? g.roundRect(Math.min(lx - w, W - padR - w), Math.max(ly - 22, 2), w, 16, 5) : g.rect(Math.min(lx - w, W - padR - w), Math.max(ly - 22, 2), w, 16)); g.fill();
  g.fillStyle = '#04140a'; g.textAlign = 'center'; g.font = 'bold 10px sans-serif'; g.fillText(lab, Math.min(lx - w, W - padR - w) + w / 2, Math.max(ly - 22, 2) + 8.5);
}
function drawEq() {
  if (!LAST) return;
  drawLine('eq', LAST.equity, '#2ee27d');
  drawLine('ddc', (LAST.an || {}).dd, '#ff6161', 'rgba(255,97,97,.18)');
}
function backtestCsvCell(value){
  let text=csvVal('',value);
  // Quoting alone does not prevent spreadsheet formula interpretation. Protect
  // leading formula/control text; actual negative numbers stay numeric.
  if(typeof value==='string'&&(/^[\s\u0000-\u001f]*[=+\-@]/.test(text)||/^[\t\r\n]/.test(text)))text="'"+text;
  return '"'+text.replace(/"/g,'""')+'"';
}
function dlCsv(result,date,status) {
  const say=message=>{if(status)status.textContent=message;};
  if(LAST!==result||!Array.isArray(result?.trades)){say('This result is no longer selected. Open the current completed result.');return;}
  if(result.trades.some(trade=>!trade||typeof trade!=='object'||Array.isArray(trade))){say('Trade export unavailable: invalid result row.');return;}
  const selected=result.trades.map((trade,index)=>({trade,index})).filter(({trade})=>!date||trade.date===date);
  if(!selected.length){say('No trade rows are available in this export scope.');return;}
  let url,link;
  try{
    const cols=Array.from(new Set(selected.flatMap(({trade})=>Object.keys(trade))));
    let number='gb_trade_number';while(cols.includes(number))number+='_';
    const csv=[backtestCsvCell(number)+','+cols.map(backtestCsvCell).join(','),
      ...selected.map(({trade,index})=>[backtestCsvCell(index+1),...cols.map(c=>backtestCsvCell(trade[c]))].join(','))].join('\r\n');
    const validHash=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
    const id=validHash(result.report?.settings_sha256)&&validHash(result.report?.archive?.dataset_sha256)?
      result.report.settings_sha256.slice(0,12)+'-'+result.report.archive.dataset_sha256.slice(0,12):'legacy-result';
    const scope=date&&/^\d{4}-\d{2}-\d{2}$/.test(date)?date:'all-trades';
    url=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'}));
    link=h('a',{href:url,download:'gb-backtest-'+id+'-'+scope+'.csv'});
    document.body.append(link);link.click();
    say('Download requested: '+selected.length+' '+(date?'selected-date':'all-result')+' trade rows. Original replay trade numbers retained.');
  }catch(_){say('Trade CSV download failed. The completed result is unchanged.');}
  finally{if(link)link.remove();if(url)setTimeout(()=>URL.revokeObjectURL(url),1000);}
}


/* ---------- Omni-AI: সবপাতার জন্য একক সহকারী (ড্রয়ার) + পূর্ণ-পর্দার Screen AI ---------- */
function gbScreenVisionHeader(bytes){
 const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
 const limit=(width,height,type)=>{
  if(width<128||height<96||width>4096||height>4096||width*height>8388608)throw Error('Unsupported screenshot dimensions');
  return {width,height,type};
 };
 const png=[137,80,78,71,13,10,26,10];
 if(bytes.length>=29&&png.every((b,i)=>bytes[i]===b)&&view.getUint32(8)===13&&view.getUint32(12)===0x49484452)
  return limit(view.getUint32(16),view.getUint32(20),'image/png');
 if(bytes.length>=4&&view.getUint16(0)===0xffd8){
  // Read a bounded header, not EXIF or image metadata. The decoder independently verifies it.
  for(let offset=2;offset+4<=bytes.length;){
   if(bytes[offset++]!==255)break;
   while(offset<bytes.length&&bytes[offset]===255)offset++;
   if(offset+3>bytes.length)break;
   const marker=bytes[offset++],length=view.getUint16(offset);
   if(marker===0xda||marker===0xd9||length<2||offset+length>bytes.length)break;
   if([0xc0,0xc1,0xc2].includes(marker)&&length>=8)
    return limit(view.getUint16(offset+5),view.getUint16(offset+3),'image/jpeg');
   offset+=length;
  }
 }
 throw Error('Choose a readable PNG or JPEG screenshot');
}
function gbScreenVisionGeometry(width,height,rgba){
 // Detect pixel components, not OHLC. Geometry is never treated as verified market data.
 if(!Number.isInteger(width)||!Number.isInteger(height)||width<100||height<60||width>960||height>680||
    !(rgba instanceof Uint8ClampedArray)||rgba.length!==width*height*4)throw Error('Unsupported image dimensions');
 const unreadable=(reason)=>({state:'unreadable',reason,marketDataMatched:false,live:false,executionEligible:false});
 const mask=new Int8Array(width*height),queue=new Int32Array(mask.length);
 let colored=0;
 for(let i=0,j=0;i<mask.length;i++,j+=4){
  const r=rgba[j],g=rgba[j+1],b=rgba[j+2],a=rgba[j+3];
  if(a<200)continue;
  if(g>=75&&g-r>=30&&g-b>=-12)mask[i]=1;
  else if(r>=85&&r-g>=35&&r-b>=20)mask[i]=-1;
  if(mask[i])colored++;
 }
 if(colored<48||colored>mask.length*.22)return unreadable('Clear red and green candles were not detected');
 const pieces=[];
 for(let i=0;i<mask.length;i++){
  const color=mask[i];if(!color)continue;
  let end=0,left=width,right=-1,high=height,low=-1;
  const add=(j)=>{if(mask[j]===color){mask[j]=0;queue[end++]=j;}};
  add(i);
  for(let start=0;start<end;start++){
   const j=queue[start],x=j%width,y=(j-x)/width;
   if(x<left)left=x;if(x>right)right=x;if(y<high)high=y;if(y>low)low=y;
   if(x>0)add(j-1);if(x+1<width)add(j+1);
   if(y>0)add(j-width);if(y+1<height)add(j+width);
  }
  const span=right-left+1,tall=low-high+1;
  if(end>=30&&(span>Math.max(18,width*.08)||tall>height*.85))
   return unreadable('Colored markup, another pane, or a non-candlestick plot was detected');
  if(end<7||span<2||tall<4||span>Math.max(16,width*.05)||left===0||right+1===width||high===0||low+1===height)continue;
  const rows=new Uint16Array(tall);
  for(let p=0;p<end;p++)rows[Math.floor(queue[p]/width)-high]++;
  const body=[];
  for(let y=0;y<tall;y++)if(rows[y]>=Math.max(2,Math.ceil(span*.6)))body.push(y+high);
  if(body.length<2||body.at(-1)-body[0]+1!==body.length)continue;
  const upper=body[0],lower=body.at(-1);
  pieces.push({x:(left+right)/2,width:span,highY:high,lowY:low,openY:color>0?lower:upper,closeY:color>0?upper:lower,direction:color>0?'up':'down'});
  if(pieces.length>150)return unreadable('Too many candidate candle shapes; crop to one chart');
 }
 pieces.sort((a,b)=>a.x-b.x);
 const median=(xs)=>[...xs].sort((a,b)=>a-b)[Math.floor(xs.length/2)];
 const spacing=median(pieces.slice(1).map((v,i)=>v.x-pieces[i].x)),bodyWidth=median(pieces.map(v=>v.width));
 if(pieces.length<12||pieces.length>120||spacing<3||spacing<bodyWidth+1||
    !pieces.some(p=>p.direction==='up')||!pieces.some(p=>p.direction==='down')||
    pieces.slice(1).some((v,i)=>Math.abs(v.x-pieces[i].x-spacing)>Math.max(2,spacing*.22))||
    pieces.some(v=>Math.abs(v.width-bodyWidth)>Math.max(2,bodyWidth*.46)))
  return unreadable('One uninterrupted, evenly spaced candle sequence is required');
 const peaks=[],troughs=[];
 for(let i=1;i<pieces.length-1;i++){
  const p=pieces[i],a=pieces[i-1],b=pieces[i+1];
  if(p.highY+1<Math.min(a.highY,b.highY))peaks.push({x:p.x,y:p.highY,kind:'high'});
  if(p.lowY-1>Math.max(a.lowY,b.lowY))troughs.push({x:p.x,y:p.lowY,kind:'low'});
 }
 const drift=(v)=>v.length<2?0:v.at(-2).y-v.at(-1).y;
 const a=drift(peaks),b=drift(troughs),structure=a>2&&b>2?'rising_swings':a< -2&&b< -2?'falling_swings':'mixed_or_insufficient';
 return {state:'image_structure_only',candles:pieces,pivots:[...peaks,...troughs].sort((a,b)=>a.x-b.x),
  structure,marketDataMatched:false,instrument:null,interval:null,priceLevels:null,indicators:null,live:false,executionEligible:false};
}
function gbScreenChartMatch(candles, report, symbol, lastDay) {
  const day = t => new Date(t * 1000).toISOString().slice(0, 10);
  const validDate = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(lastDay) && Number.isFinite(Date.parse(lastDay)) &&
    new Date(Date.parse(lastDay)).toISOString().slice(0, 10) === lastDay;
  if (!validDate || !Array.isArray(candles) || candles.length < 12 || candles.length > 120 ||
    !report || report.error || report.demo !== false || report.source !== 'yahoo_local' ||
    report.sym !== symbol || !Array.isArray(report.candles) || report.candles.length > 500) {
    throw Error('নির্বাচিত স্টকের সংরক্ষিত দৈনিক ডেটা যাচাই হয়নি।');
  }
  if (report.candles.some((b,i,a)=>!Number.isSafeInteger(b?.t)||b.t<946684800||b.t>4102444800||(i&&a[i-1].t>=b.t)) ||
      !report.candles.length || report.asof !== day(report.candles.at(-1).t)) {
    throw Error('সংরক্ষিত দিনের তথ্য মেলেনি।');
  }
  const idx = report.candles.findIndex(b => day(b.t) === lastDay);
  if (idx < candles.length-1) throw Error('নির্বাচিত দিনে যথেষ্ট সংরক্ষিত ক্যান্ডেল নেই।');
  const bars = report.candles.slice(idx + 1 - candles.length, idx + 1);
  const real = [], pixels = [];
  bars.forEach(({o,h,l,c},i)=>{
    const p = candles[i], y = [p?.openY,p?.highY,p?.lowY,p?.closeY];
    if (![o,h,l,c].every(v=>Number.isFinite(v)&&v>0) || h<Math.max(o,c) || l>Math.min(o,c) ||
        o===c || !y.every(Number.isFinite) || (c>o?'up':'down')!==p.direction)
      throw Error('ক্যান্ডেলের দিক বা দামের পরিসর মেলেনি।');
    real.push(o,h,l,c); pixels.push(...y);
  });
  const min = Math.min(...real), span = Math.max(...real)-min;
  if (span<=0 || Math.max(...pixels)-Math.min(...pixels)<36) throw Error('তুলনার জন্য যথেষ্ট দামের পরিবর্তন নেই।');
  const x = real.map(v=>(v-min)/span), mean = a=>a.reduce((n,v)=>n+v,0)/a.length;
  const xm=mean(x),ym=mean(pixels);
  const slope=x.reduce((n,v,i)=>n+(v-xm)*(pixels[i]-ym),0)/x.reduce((n,v)=>n+(v-xm)**2,0);
  const err=x.map((v,i)=>Math.abs(pixels[i]-ym-slope*(v-xm)));
  if (!Number.isFinite(slope) || slope>=0 || Math.max(...err)>2.5 || Math.sqrt(mean(err.map(v=>v*v)))>1.05)
    throw Error('ছবির ক্যান্ডেল সংরক্ষিত দামের সঙ্গে মেলেনি।');
  return {first:day(bars[0].t),last:lastDay,count:bars.length,source:report.source,
    sma20:bars.length>=20?mean(bars.slice(-20).map(b=>b.c)):null,executionEligible:false};
}
function gbScreenChartVision() {
  const box = h('details', {class:'card'}, h('summary',{},'Chart Vision'));
  const image = h('input',{type:'file',accept:'image/png,image/jpeg','aria-label':'ক্যান্ডেল স্ক্রিনশট'});
  const symbol = h('input',{type:'text',maxLength:40,'aria-label':'NSE স্টক সিম্বল',placeholder:'NSE স্টক সিম্বল'});
  const last = h('input',{type:'date','aria-label':'শেষ দৃশ্যমান দৈনিক ক্যান্ডেল'});
  const out = h('div',{role:'status','aria-live':'polite'});
  const market = h('div',{role:'status','aria-live':'polite'});
  const match = h('button',{type:'button',class:'btn',disabled:true},'সংরক্ষিত দৈনিক ডেটার সঙ্গে মেলান');
  let candidate=null, version=0, request=0;
  const reset = () => { request++; market.replaceChildren(); match.disabled=!candidate||!symbol.value.trim()||!last.value; };
  symbol.oninput=last.oninput=reset;
  image.onchange=async()=>{
    const rev=++version,file=image.files?.[0];
    candidate=null;out.replaceChildren();reset();
    if(!file)return;
    image.value='';
    const active=()=>rev===version&&box.isConnected&&CUR_TAB==='sai'&&GBAI.sub==='chat';
    let bitmap;
    out.textContent='ছবির ক্যান্ডেল এই ডিভাইসেই পড়া হচ্ছে…';
    try {
      if (!file.size || file.size>5*1024*1024) throw Error('সর্বোচ্চ ৫ MiB-এর পরিষ্কার PNG বা JPEG ছবি দিন।');
      const header=gbScreenVisionHeader(new Uint8Array(await file.slice(0,65536).arrayBuffer()));
      if(!active())return;
      bitmap=await createImageBitmap(file,{imageOrientation:'none'});
      if(!active())return;
      if(bitmap.width!==header.width||bitmap.height!==header.height)throw Error('ছবির মাত্রা মিলছে না।');
      const s=Math.min(1,960/bitmap.width,680/bitmap.height);
      const canvas=h('canvas',{role:'img','aria-label':'স্ক্রিনশটের চিহ্নিত উঁচু ও নিচু বিন্দু',style:'max-width:100%;height:auto'});
      canvas.width=Math.floor(bitmap.width*s); canvas.height=Math.floor(bitmap.height*s);
      const ctx=canvas.getContext('2d',{willReadFrequently:true});
      ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
      const v=gbScreenVisionGeometry(canvas.width,canvas.height,ctx.getImageData(0,0,canvas.width,canvas.height).data);
      if(v.state!=='image_structure_only'){out.textContent=v.reason+'। ইন্ডিকেটর দেখানো হয়নি।';return;}
      candidate=v.candles;
      const labels={rising_swings:'উঠতি সুইং',falling_swings:'নামতি সুইং',mixed_or_insufficient:'সুইংয়ের দিক স্পষ্ট নয়'};
      out.replaceChildren(h('p',{},labels[v.structure]+' · '+v.candles.length+'টি দৃশ্যমান ক্যান্ডেল'),
        canvas,h('p',{},'হলুদ: লোকাল হাই। নীল: লোকাল লো। এই চিহ্নগুলো ছবির, দামের স্তর নয়।'));
      for(const p of v.pivots) {
        ctx.beginPath();ctx.strokeStyle=p.kind==='high'?'#ffd36e':'#80ddff';ctx.lineWidth=2;
        ctx.arc(p.x,p.y,4,0,Math.PI*2);ctx.stroke();
      }
      reset();
    } catch(e) { if(active()) out.textContent='ছবি পড়া যায়নি। '+(e.message||'পরিষ্কার একটি চার্ট দিন।'); }
    finally { if(bitmap)bitmap.close(); }
  };
  match.onclick=async()=>{
    const candles=candidate,key=symbol.value.trim().toUpperCase(),day=last.value,req=++request;
    if(!candles||!/^[A-Z][A-Z0-9&.-]{0,39}$/.test(key)||!day){market.textContent='একটি NSE স্টক এবং শেষ ক্যান্ডেলের তারিখ দিন।';return;}
    const active=()=>req===request&&candidate===candles&&box.isConnected&&CUR_TAB==='sai'&&GBAI.sub==='chat';
    match.disabled=true;market.textContent='সংরক্ষিত দৈনিক ক্যান্ডেল যাচাই হচ্ছে…';
    try {
      // Symbol is restricted to NSE equity. The existing market chart path is DB-first for this shape.
      // No pixels, private settings, account info or model key are sent.
      const report=await api('/api/mkt/chart',{sym:key,lang:'bn'});
      if (!active())return;
      const result=gbScreenChartMatch(candles,report,key,day);
      market.textContent=key+' · '+result.first+' থেকে '+result.last+' · '+result.count+
        'টি সংরক্ষিত দৈনিক ক্যান্ডেলের সঙ্গে ছবির আকার মিলেছে। SMA 20: '+
        (result.sma20===null?'যথেষ্ট মেলা ক্যান্ডেল নেই':result.sma20.toFixed(4))+
        '। ছবির পরিচয় বা লাইভ দাম যাচাই নয়; কোনো অর্ডার যায়নি।';
    } catch(e) {if(active())market.textContent=(e.message||'মেলা ডেটা পাওয়া যায়নি।')+' ইন্ডিকেটর দেখানো হয়নি।';}
    finally {if(active())match.disabled=false;}
  };
  box.append(h('div',{class:'body',style:'display:grid;gap:8px'},
    h('p',{},'একটি পরিষ্কার লাল-সবুজ ক্যান্ডেল চার্ট দিন, কোনো আঁকা রেখা বা ইন্ডিকেটর ছাড়া। ছবি এই ট্যাবেই থাকে।'),
    image,out,symbol,last,match,market));
  return box;
}

const GBAI = {sub: 'chat'};
const OMNI = {log: [], busy: false, open: false, prefill: ''};
const OMNI_VERDICT = {BUY_NOW: ['এন্ট্রি-যোগ্য', 'up'], SELL_NOW: ['বিক্রয়-কাঠামো', 'up'], BUY_ON_PULLBACK: ['পুলব্যাকে এন্ট্রি', 'warn'], HOLD: ['হোল্ড', 'neu'], TRAIL: ['ট্রেইল-SL', 'info'], BOOK_PARTIAL: ['আংশিক বুক', 'info'],
  EXIT: ['প্রস্থান', 'dn'], AVOID: ['এড়িয়ে চলুন', 'dn'], NO_TRADE: ['ট্রেড নয়', 'neu'], GUIDE: ['নির্দেশিকা', 'neu'], AUDIT: ['নিরীক্ষা', 'info']};
const OMNI_CHIPS = {
  home: ['বাজারের বর্তমান অবস্থা', 'এই পাতায় কী কী আছে'], scan: ['শীর্ষ স্কোরের স্টক কোনগুলো', 'স্ক্যানার কীভাবে ব্যবহার করব'], stock: ['এই স্টকের সুইং প্ল্যান', 'এই স্টকের দীর্ঘমেয়াদি প্ল্যান'],
  mchart: ['এই স্টকের প্ল্যান', 'চার্টে ইন্ডিকেটর কীভাবে যোগ করব'], intel: ['এই পাতার তথ্য কীভাবে পড়ব'], fund: ['এই স্টকের মূল্যায়ন ও প্ল্যান'],
  pf: ['পোর্টফোলিওর ঝুঁকি যাচাই', 'কোন হোল্ডিংয়ে SL নেই'], pfa: ['পোর্টফোলিও রিব্যালান্স প্রস্তাব', 'ঝুঁকি-অবদান ব্যাখ্যা করো'],
  build: ['আয়রন কন্ডর বানাও', 'ড্রডাউন ৮% এর মধ্যে রাখো'], res: ['এই ব্যাকটেস্টের দুর্বলতা', 'Risk Lab কীভাবে পড়ব'], tune: ['অপটিমাইজার কীভাবে চালাব'], ai: ['Promotion Gate কীভাবে কাজ করে', 'আয়রন কন্ডর বানাও'],
  paper: ['আমার ট্রেডিং-আচরণ যাচাই', 'টিল্ট বলতে কী বোঝায়'], pre: ['লাইব্রেরি থেকে স্ট্র্যাটেজি কীভাবে লোড করব'], data: ['ডেমো থেকে লাইভ ডেটায় কীভাবে যাব'], alerts: ['অ্যালার্ট কীভাবে সেট করব'],
  profile: ['LLM Key কোথায় দেব'], settings: ['সেটিংসে কী কী বদলানো যায়'], sai: ['আমার ট্রেডিং-আচরণ যাচাই', 'পোর্টফোলিওর ঝুঁকি যাচাই']};
function collectAIContext() {
  const c = {active_tab: (CUR_TAB === 'sai' && GBAI.sub === 'advisor') ? 'ai' : CUR_TAB, lang: (typeof LP !== 'undefined' && LP.lang) || 'bn'};
  try { if (CUR_TAB === 'stock') c.symbol = SK.sym; else if (CUR_TAB === 'mchart') c.symbol = MC.sym; else if (CUR_TAB === 'fund' && typeof FD !== 'undefined' && FD.sym) c.symbol = FD.sym; } catch (e) {}
  try { c.instrument_type = (META && META.info && META.info.name) ? 'FNO' : ''; c.instrument = INAME(); } catch (e) {}
  try { c.settings_snapshot = {cases: (S.cases || []).map(x => ({name: x.name, action: x.action, opt: x.opt, legs: (x.legs || []).length}))}; } catch (e) {}
  if (CUR_TAB === 'sai' && GBAI.sub === 'advisor') {
    const evidence=gbAdvisorContext(); if(evidence)c.advisor=evidence;
  }
  try { if (LAST && LAST.stats && LAST.stats.all) { const a = LAST.stats.all; c.last_backtest = {n: a.n, net: a.net, dd: a.dd, dd_pct: a.dd_pct, pf: a.pf, win: a.win}; } } catch (e) {}
  return c;
}
function omniHighlight(sel) {
  if (!sel) return; setTimeout(() => { try { const e = document.querySelector(sel); if (e) { e.scrollIntoView({block: 'center', behavior: 'smooth'}); e.classList.add('aihl'); setTimeout(() => e.classList.remove('aihl'), 3200); } } catch (x) {} }, 350);
}
function omniDo(a) {
  try {
    if (a.type === 'navigate') { closeOmniAI(); if (a.sub) GBAI.sub = a.sub; showTab(a.tab); omniHighlight(a.highlight); }
    else if (a.type === 'open_stock') { closeOmniAI(); SK.sym = a.sym; showTab('stock'); }
    else if (a.type === 'propose_order') { orderConfirm(a.order); }
    else if (a.type === 'apply_settings') { (a.patches || []).forEach(p => setp(p.path, p.value)); persist(); renderBuild(); toastMsg('সেটিং প্রয়োগ হয়েছে (' + a.patches.length + ' পরিবর্তন)'); }
    else if (a.type === 'load_case') { S.cases.push(a.case); persist(); renderBuild(); closeOmniAI(); showTab('build'); toastMsg('Case লোড হয়েছে: ' + (a.case.name || '')); }
    else if (a.type === 'run_job') {
      closeOmniAI();
      if (a.kind === 'run') { showTab('build'); $('#run').click(); }
      else if (a.kind === 'advise_v4') { GBAI.sub = 'advisor'; showTab('sai'); if (typeof runAdviseV4 === 'function') runAdviseV4(); }
      else if (a.kind === 'stress') showTab('res');
      else if (a.kind === 'portfolio') showTab('pf');
    }
  } catch (e) { toastMsg('অ্যাকশন সম্পন্ন করা যায়নি: ' + e); }
}
/* অর্ডার-প্রস্তাব: AI শুধু প্রস্তাব দেয়। ব্যবহারকারী এখানে নিশ্চিত করলে বিদ্যমান পেপার-অর্ডার API চলে (রিস্ক-গার্ড, ডেমো-ব্লক ও idempotency সহ)। */
function orderConfirm(o) {
  const old = $('#omord'); if (old) old.remove();
  const rid = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : 'ai' + Date.now() + Math.random().toString(16).slice(2);
  let busy = false;
  const row = (k, v) => h('tr', {}, h('td', {}, k), h('td', {}, v == null || v === '' ? '—' : v));
  const close = () => { const e = $('#omord'); if (e) e.remove(); };
  const go = h('button', {class: 'btn p ' + o.side.toLowerCase(), on: {click: async () => {
    if (busy) return; busy = true; go.disabled = true; go.textContent = 'পাঠানো হচ্ছে…';
    try {
      const body = {sym: o.sym, side: o.side, qty: o.qty, otype: o.otype, product: o.product, price: o.price, trigger: o.trigger, sl: o.sl, target: o.target, note: 'GB AI প্রস্তাব, ব্যবহারকারী-নিশ্চিত', request_id: rid};
      const r = await pmApi('order', body);
      if (!r.ok || !r.order) throw new Error(r.error || 'অর্ডার গৃহীত হয়নি');
      toastMsg(o.side + ' ' + o.sym + ' · ' + r.order.status + ' (সিমুলেটেড)'); close();
      if (CUR_TAB === 'paper' && typeof renderPaperPage === 'function') renderPaperPage();
    } catch (e) { toastMsg(String(e.message || e)); busy = false; go.disabled = false; go.textContent = 'নিশ্চিত করুন — পেপার অর্ডার'; }
  }}}, 'নিশ্চিত করুন — পেপার অর্ডার');
  const m = h('div', {id: 'omord', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'অর্ডার নিশ্চিতকরণ'}, h('div', {class: 'obg', on: {click: close}}),
    h('div', {class: 'opn2'}, h('b', {}, 'অর্ডার নিশ্চিতকরণ — পেপার (সিমুলেটেড)'),
      h('table', {class: 'xray'}, h('tbody', {}, row('সিম্বল', o.sym), row('দিক', o.side), row('পরিমাণ', o.qty), row('ধরন', o.otype + (o.price ? ' @ ₹' + fmtN(o.price) : '')), row('প্রোডাক্ট', o.product), row('স্টপ-লস', o.sl ? '₹' + fmtN(o.sl) : null), row('টার্গেট', o.target ? '₹' + fmtN(o.target) : null), row('রেফারেন্স দাম', o.reference_ltp ? '₹' + fmtN(o.reference_ltp) + ' (সংরক্ষিত ক্লোজ)' : null))),
      (o.warnings || []).map(w => h('div', {class: 'obanner warn'}, w)),
      h('div', {class: 'note'}, 'এটি সিমুলেটেড পেপার-অর্ডার; আসল ব্রোকারে কিছু যায় না। রিস্ক-গার্ড বা ডেমো-ডেটা বাধা দিলে অর্ডার প্রত্যাখ্যাত হবে।'),
      h('div', {class: 'oacts'}, go, h('button', {class: 'btn', on: {click: close}}, 'বাতিল'))));
  document.body.append(m);
}
function fmtN(v) { return v == null ? '—' : (typeof v === 'number' ? v.toLocaleString('en-IN', {maximumFractionDigits: 2}) : String(v)); }
function planGrid(ep) {
  const cell = (k, v, cls) => h('div', {class: 'pcell ' + (cls || '')}, h('small', {}, k), h('b', {}, v == null || v === '' ? '—' : (typeof v === 'number' ? '₹' + fmtN(v) : String(v))));
  const g = h('div', {class: 'plangrid'});
  g.append(cell('এন্ট্রি', ep.entry), cell('স্টপ-লস', ep.sl, 'dn'), cell('টার্গেট ১', ep.t1, 'up'), cell('টার্গেট ২', ep.t2, 'up'), cell('চূড়ান্ত টার্গেট', ep.tg, 'up'),
    cell('ব্রেকইভেন-ট্রিগার', ep.be_trigger), cell('ট্রেইল', ep.trail_level != null ? ep.trail_level : ep.trail_rule), cell('টাইম-স্টপ', ep.time_stop));
  const q = ep.lots != null ? ep.lots + ' লট' : (ep.qty != null ? ep.qty + ' শেয়ার' : null);
  g.append(cell('সাইজ', q), cell('ঝুঁকির পরিমাণ', ep.risk_amount), cell('R:R (T1 / T2)', ep.rr_t1 != null ? ep.rr_t1 + ' / ' + ep.rr_t2 : null));
  const wrap = h('div', {class: 'planbox'}, g);
  const ls = (t, a) => a && a.length ? h('div', {class: 'plist'}, h('b', {}, t), h('ul', {}, a.map(x => h('li', {}, x)))) : null;
  [ls('হোল্ড-শর্ত', ep.hold_conditions), ls('প্রস্থানের ট্রিগার', ep.exit_triggers), ls('টীকা', ep.notes)].forEach(x => x && wrap.append(x));
  if (ep.be_rule || ep.trail_rule || ep.tg_rule) wrap.append(h('div', {class: 'note'}, [ep.be_rule, ep.trail_rule && 'ট্রেইল: ' + ep.trail_rule, ep.tg_rule].filter(Boolean).join(' · ')));
  if (ep.disclaimer) wrap.append(h('div', {class: 'note dis'}, ep.disclaimer));
  return wrap;
}
function xrayTable(x) {
  const rows = [];
  const walk = (o, p, d) => { Object.keys(o || {}).forEach(k => { const v = o[k], key = p ? p + ' › ' + k : k;
    if (v && typeof v === 'object' && !Array.isArray(v) && d < 3) walk(v, key, d + 1);
    else if (Array.isArray(v)) rows.push([key, v.length && typeof v[0] === 'object' ? v.length + ' এন্ট্রি' : v.join(', ')]);
    else if (v != null && v !== '') rows.push([key, typeof v === 'number' ? fmtN(v) : String(v)]); }); };
  walk(x, '', 0);
  return h('table', {class: 'xray'}, h('tbody', {}, rows.slice(0, 90).map(r => h('tr', {}, h('td', {}, r[0]), h('td', {}, r[1])))));
}
function renderAIMessage(r) {
  const box = h('div', {class: 'omsg'});
  if (r.error) { box.append(h('div', {class: 'obanner dn'}, 'ত্রুটি: ' + r.error)); return box; }
  if (r.demo_blocked) {
    box.append(h('div', {class: 'obanner dn'}, h('b', {}, 'ডেমো ডেটা — বিশ্লেষণ স্থগিত'), h('p', {}, r.summary_bn || ''), h('button', {class: 'btn', on: {click: () => { closeOmniAI(); showTab('data'); }}}, 'Data Manager খুলুন')));
    return box;
  }
  const vv = OMNI_VERDICT[r.verdict] || [r.verdict || '', 'neu'];
  box.append(h('div', {class: 'ohead'}, r.verdict ? h('span', {class: 'vpill ' + vv[1]}, vv[0]) : null, h('span', {class: 'olens'}, (r.lenses || [r.lens]).join(' · ').replace(/_/g, ' '))));
  box.append(h('p', {class: 'osum'}, r.summary_bn || ''));
  if (r.behavioral_note) box.append(h('div', {class: 'obanner warn'}, h('b', {}, 'আচরণগত শিল্ড'), h('p', {}, r.behavioral_note)));
  if (r.execution_plan) {
    const plans = r.execution_plans || {}, ks = Object.keys(plans).filter(k => plans[k]);
    if (ks.length > 1) {
      const host = h('div', {}), draw = k => { host.innerHTML = ''; host.append(planGrid(plans[k])); };
      box.append(tabs(ks.map(k => [k, k === 'swing' ? 'সুইং' : 'দীর্ঘমেয়াদি']), ks[0], draw), host); draw(ks[0]);
    } else box.append(planGrid(r.execution_plan));
  }
  if ((r.memory_recall || []).length) box.append(h('div', {class: 'mchips'}, h('small', {}, 'স্মৃতি: '), r.memory_recall.map(m => h('span', {class: 'mchip', title: m.text}, (m.symbol || m.kind) + (m.regime_tag ? ' · ' + m.regime_tag : '')))));
  if (r.quant_xray && Object.keys(r.quant_xray).length) {
    const d = h('details', {class: 'xr'}, h('summary', {}, 'Quant X-Ray'), xrayTable(r.quant_xray)); box.append(d);
  }
  if ((r.ui_actions || []).length) box.append(h('div', {class: 'oacts'}, r.ui_actions.map(a => h('button', {class: 'btn', on: {click: () => omniDo(a)}}, a.label || a.type))));
  box.append(h('div', {class: 'omet'}, r.llm_used ? 'ভাষা: LLM-মার্জিত · সংখ্যা: গণনা-ইঞ্জিন' : 'নিয়ম-ভিত্তিক গণনা'));
  return box;
}
async function omniAsk(q, allowPublicModel=false) {
  if (OMNI.busy || !q) return;
  OMNI.busy = true; OMNI.log.push({w:'u',t:q}); omniPaint();
  try {
    const r = await gbAIChatRequest(q, collectAIContext(), {allowPublicModel});
    OMNI.log.push({w:'a',r:r && typeof r==='object'?r:{error:'GB AI উত্তর পাওয়া যায়নি।'}});
  } catch (e) { OMNI.log.push({w:'a',r:{error:'GB AI-এর উত্তর পাওয়া যায়নি। আবার চেষ্টা করুন।'}}); }
  finally {OMNI.busy=false; omniPaint();}
}
function omniPaint() {
  document.querySelectorAll('.omni-log').forEach(box => {
    box.innerHTML = '';
    if (!OMNI.log.length) box.append(h('div', {class: 'note'}, 'প্রশ্ন লিখুন: স্টক/F&O প্ল্যান, পোর্টফোলিও যাচাই, স্ট্র্যাটেজি গঠন বা অ্যাপ ব্যবহার। সংখ্যা সবসময় গণনা-ইঞ্জিনের; ডেমো ডেটায় কোনো রায় দেওয়া হয় না।'));
    OMNI.log.forEach(m => box.append(m.w === 'u' ? h('div', {class: 'msg u'}, m.t) : renderAIMessage(m.r)));
    if (OMNI.busy) box.append(h('div', {class: 'msg a'}, 'বিশ্লেষণ চলছে…'));
    box.scrollTop = box.scrollHeight;
  });
  document.querySelectorAll('.omni-chips').forEach(c => { c.innerHTML = ''; (OMNI_CHIPS[CUR_TAB] || OMNI_CHIPS.home).forEach(t => c.append(h('button', {class: 'chipb', on: {click: () => omniAsk(t)}}, t))); });
}
function omniBody() {
  const model = h('input',{type:'checkbox','aria-label':'এই উত্তরে পাবলিক তথ্যের জন্য LLM ব্যবহার করুন'});
  const submit = () => {
    if(OMNI.busy||!inp.value.trim())return;
    const q=inp.value.trim(),allow=model.checked;
    inp.value='';model.checked=false;omniAsk(q,allow);
  };
  const inp = h('input', {class:'omni-in',maxLength:2000,placeholder:'প্রশ্ন লিখুন…',value:OMNI.prefill,
    on:{keydown:e=>{if(e.key==='Enter'&&!e.isComposing)submit();}}});
  OMNI.prefill = '';
  const send = h('button',{class:'btn p','aria-label':'পাঠান',html:ic('send'),on:{click:submit}});
  return h('div',{class:'omni-wrap'},h('div',{class:'omni-log chat'}),h('div',{class:'omni-chips chips'}),
    h('div',{class:'frow omni-input'},inp,send),h('label',{},model,' শুধু এই উত্তরে পাবলিক বাজারের তথ্য বোঝাতে LLM'));

}
function mountOmniAI() {
  if ($('#omni')) return;
  const dr = h('aside', {id: 'omni', hidden: true, 'aria-label': 'GB AI'},
    h('div', {class: 'obg', on: {click: closeOmniAI}}),
    h('div', {class: 'opn'},
      h('div', {class: 'ohd'}, h('span', {class: 'obull', html: '<svg viewBox="0 0 64 64"><use href="#bull"/></svg>'}), h('div', {}, h('b', {}, 'GB AI'), h('small', {id: 'octx'}, '')),
        h('button', {class: 'ibtn', title: 'পূর্ণ পর্দা', 'aria-label': 'পূর্ণ পর্দা', html: ic('expand'), on: {click: () => { closeOmniAI(); showTab('sai'); }}}),
        h('button', {class: 'ibtn', title: 'বন্ধ', 'aria-label': 'বন্ধ', html: ic('close'), on: {click: closeOmniAI}})),
      omniBody()));
  document.body.append(dr);
}
function openOmniAI(prefill) {
  mountOmniAI(); OMNI.open = true; if (prefill) { const i = document.querySelector('#omni .omni-in'); if (i) i.value = prefill; }
  const d = $('#omni'); d.hidden = false; const c = $('#octx'); if (c) { const pg = PAGES.find(p => p[0] === CUR_TAB); c.textContent = 'প্রসঙ্গ: ' + (pg ? pg[1] : '') + (collectAIContext().symbol ? ' · ' + collectAIContext().symbol : ''); }
  omniPaint(); setTimeout(() => { const i = d.querySelector('.omni-in'); if (i) i.focus(); }, 60);
}
function closeOmniAI() { const d = $('#omni'); if (d) d.hidden = true; OMNI.open = false; }
/* পূর্ণ-পর্দা পেজ (sai) — একই কথোপকথন-অবস্থা */
function renderScreenAI() {
  const root = $('#t-sai'); root.innerHTML = '';
  const bar = tabs([['chat', 'সহকারী'], ['advisor', 'স্ট্র্যাটেজি অ্যাডভাইজার']], GBAI.sub, k => { GBAI.sub = k; renderScreenAI(); });
  root.append(bar);
  if (GBAI.sub === 'advisor') { const host = h('div', {}); root.append(host); renderAI(host); return; }
  root.append(h('div', {class: 'aihero'}, h('div', {class: 'aiart'}), h('div', {}, h('h3', {}, 'GB AI'), h('p', {}, 'ইকুইটি ও F&O প্ল্যান, পোর্টফোলিও, স্ট্র্যাটেজি যাচাই, অ্যাপ-নির্দেশিকা এবং (আপনার নির্দেশে) পেপার-অর্ডার প্রস্তাব — একই জায়গায়'))), h('div', {class: 'card', style: 'padding:10px'}, omniBody()), gbScreenChartVision());
  omniPaint();
}

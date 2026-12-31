/* ---------- আংশিক প্রফিট বুকিং (T1/T2) ---------- */
function lotPlan(L, tg) {
  if (L < 2) return null;
  let left = L - 1; const parts = [];
  const spec = [['T1', tg.t1.qty]].concat(tg.t2.on ? [['T2', tg.t2.qty]] : []);
  spec.forEach(([tag, q]) => { if (left <= 0) return; const n = Math.max(1, Math.min(Math.floor(L * q / 100 + 0.4999), left)); parts.push([tag, n]); left -= n; });
  return {parts, runner: L - parts.reduce((a, x) => a + x[1], 0)};
}
function tgBlock(c, p, L=S.general.lots) {
  const tg = c.tg, box = h('div', {class: 'tgbox'});
  box.append(h('div', {class: 'tgh'}, '🎯 আংশিক প্রফিট বুকিং (Scale-out)'));
  box.append(FC('চালু: Target ছুঁলে কিছু লট বেচে SL সরান', chkCtl(p + '.tg.on', () => renderBuild())));
  if (!tg.on) { box.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'যেমন ২ লটে T1-এ ১ লট বেচে SL এন্ট্রিতে আনলে ঝুঁকিহীন রানার বাকি থাকে। লট কমপক্ষে ২ লাগবে।')); return [box]; }
  box.append(F('টার্গেটের একক', selCtl(p + '.tg.unit', [['pct', '% প্রিমিয়াম'], ['pts', 'পয়েন্ট ₹'], ['rr', 'RR × SL']], () => renderBuild())));
  box.append(F('Target 1 মান', numCtl(p + '.tg.t1.val', c.name + ' T1', 1)), F('T1-এ কত % লট বেচবেন', numCtl(p + '.tg.t1.qty', c.name + ' T1 লট%', 5)));
  box.append(F('T1 ছুঁলে SL কোথায় যাবে?', selCtl(p + '.tg.a1.mode', [['none', 'সরবে না'], ['be', 'এন্ট্রিতে (ব্রেকইভেন)'], ['lock', 'এন্ট্রির ওপরে লাভ লক']], () => renderBuild())));
  if (tg.a1.mode === 'lock') box.append(F('লক লাভ % (এন্ট্রির)', numCtl(p + '.tg.a1.val', c.name + ' লক%', 1)));
  box.append(FC('Target 2-ও ব্যবহার করুন', chkCtl(p + '.tg.t2.on', () => renderBuild())));
  if (tg.t2.on) {
    box.append(F('Target 2 মান (T1-এর চেয়ে বড়)', numCtl(p + '.tg.t2.val', c.name + ' T2', 1)), F('T2-তে কত % লট বেচবেন', numCtl(p + '.tg.t2.qty', c.name + ' T2 লট%', 5)));
    box.append(F('T2 ছুঁলে SL কোথায় যাবে?', selCtl(p + '.tg.a2.mode', [['none', 'সরবে না'], ['t1', 'T1-এর দামে'], ['be', 'এন্ট্রিতে']])));
  }
  const plan = lotPlan(L, tg), lp = h('div', {class: 'lotplan'});
  if (!plan) lp.append(h('div', {class: 'warn', style: 'flex:1 1 100%;margin:0'}, 'এখন লট ' + L + ' — ভাগ করা যায় না, তাই বুকিং কাজ করবে না। "লট সংখ্যা" কমপক্ষে ২ দিন।'));
  else {
    lp.append('লট ' + L + ' →');
    plan.parts.forEach(([tag, n]) => lp.append(h('span', {class: 'lp ' + tag.toLowerCase()}, tag + ': ' + n + ' লট')));
    lp.append(h('span', {class: 'lp rn'}, 'রানার: ' + plan.runner + ' লট'));
    lp.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:2px 0 0'}, 'রানার বাকি লট শেষ টার্গেট / SL / ট্রেইলিং / সিগন্যাল এক্সিট / টাইম স্টপে বেরোয়। প্রতিটি আংশিক বিক্রিতে ব্রোকারেজ আলাদা ধরা হয়। লট পূর্ণসংখ্যায় ভাগ হয়, তাই % আনুমানিক।'));
  }
  box.append(lp);
  return [box];
}

/* ---------- বিল্ড ট্যাব ---------- */
const OPEN = (() => { try { return JSON.parse(sessionStorage.getItem('ab_open') || '{}'); } catch (e) { return {}; } })();
function dtl(key, def, ...kids) {
  const e = h('details', {class: key.startsWith('case') ? 'card case' : 'card', open: key in OPEN ? OPEN[key] : def}, ...kids);
  e.addEventListener('toggle', () => { OPEN[key] = e.open; try { sessionStorage.setItem('ab_open', JSON.stringify(OPEN)); } catch (_) {} });
  return e;
}
// The historical subject is independent of the active options workspace.
const mappedDraft = {asset:'EQUITY', segment:'NSE_EQ', security_id:'', interval:'15', day:'',extra_dates:''};
function mappedScenarioLine(points,marks,label){
  const canvas=h('canvas',{width:640,height:185,role:'img','aria-label':label,style:'display:block;width:100%;max-width:640px;height:auto'});
  const ctx=canvas.getContext?.('2d');
  const series=[...points,...marks].filter(p=>Number.isFinite(p.x)&&Number.isFinite(p.y));
  if(!ctx||!points.length||!series.length)return canvas;
  const xs=series.map(p=>p.x),ys=series.map(p=>p.y);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const px=x=>55+(x-x0)/(x1-x0||1)*570,py=y=>160-(y-y0)/(y1-y0||1)*145;
  ctx.fillStyle='#111c2b';ctx.fillRect(0,0,640,185);ctx.strokeStyle='#526174';ctx.lineWidth=1;
  for(const y of [y0,y1]){ctx.beginPath();ctx.moveTo(55,py(y));ctx.lineTo(625,py(y));ctx.stroke();}
  ctx.fillStyle='#e2e8f0';ctx.font='11px sans-serif';ctx.fillText(y1.toFixed(2),4,15);ctx.fillText(y0.toFixed(2),4,160);
  if(y0<0&&y1>0){ctx.beginPath();ctx.moveTo(55,py(0));ctx.lineTo(625,py(0));ctx.stroke();}
  ctx.beginPath();ctx.strokeStyle='#69b5f5';ctx.lineWidth=2;
  points.forEach((p,i)=>{if(i===0)ctx.moveTo(px(p.x),py(p.y));else ctx.lineTo(px(p.x),py(p.y));});
  ctx.stroke();
  if(points.length===1){ctx.fillStyle="#69b5f5";ctx.beginPath();ctx.arc(px(points[0].x),py(points[0].y),3,0,Math.PI*2);ctx.fill();}
  for(const p of marks){ctx.fillStyle=p.kind==='model_entry'?'#6ee7a7':'#fbbf24';ctx.beginPath();ctx.arc(px(p.x),py(p.y),4,0,Math.PI*2);ctx.fill();}
  return canvas;
}
function mappedExportMatches(m,text){
  let exported;
  try{exported=typeof text==='string'&&JSON.parse(text);}catch{return false;}
  const equal=(a,b)=>{
    if(a===b)return true;
    if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
    const keys=Object.keys(a);
    return keys.length===Object.keys(b).length&&keys.every(k=>Object.hasOwn(b,k)&&equal(a[k],b[k]));
  };
  return !!exported&&equal(exported,m);
}
function mappedScenarioReceiptMatches(m,r,units,embedded=false){
  const hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
  const b=m?.source_snapshot?.binding,code=m?.component_sha256;
  const premium=['OPTIDX','OPTSTK'].includes(b?.instrument);
  const codeNames=['engine','mapped_model','mapped_session','setup_sources','setup_evidence'];
  const codeValid=!!code&&codeNames.every(k=>code[k]===null||hash(code[k]));
  const reproducible=codeValid&&codeNames.every(k=>hash(code[k]));
  if(!embedded&&!mappedExportMatches(m,r.model_export))return false;
  return !!(m&&codeValid&&m.engine_sha256===code.engine&&m.model_code_sha256===code.mapped_model&&m.reproduction_eligible===reproducible&&m.schema_version===1&&m.scope==='historical_price_scenario'&&m.execution_eligible===false&&
    m.day===r.day&&m.units_per_lot===units&&hash(m.receipt_sha256)&&hash(m.source_sha256)&&
    (premium?(m.price_basis==='exact_mapped_option_premium'&&m.expiry_payoff_available===false&&m.broker_contract_metadata_verified===false):(m.price_basis===undefined||m.price_basis==='exact_mapped_ohlc'))&&
    b&&r.binding&&['source','instrument','segment','security_id','interval','series_id'].every(k=>b[k]===r.binding[k])&&
    Array.isArray(m.source_snapshot.rows)&&m.source_snapshot.rows.length===r.bars&&
    Array.isArray(m.trades)&&Array.isArray(m.chart?.candles)&&m.chart.candles.length===r.bars&&
    Array.isArray(m.chart.markers)&&Array.isArray(m.chart.equity)&&Array.isArray(m.chart.payoffs)&&
    Number.isFinite(m.chart.drawdown)&&m.input_snapshot?.general?.mapped_series?.series_id===b.series_id);
}
function mappedLiquidityLabel(m, evidence, state){
  if(m.liquidity_basis!=='previous_completed_source_minute')return 'Legacy liquidity '+state+' (previous completed minute not verified)';
  if(!evidence||evidence.basis!==m.liquidity_basis||evidence.state!==state||
    !Number.isSafeInteger(evidence.expected_minute))return 'Previous completed minute unavailable';
  const hm=minute=>String(Math.floor((minute%1440)/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0');
  const known=['observed_positive','observed_zero'].includes(state)&&evidence.source_minute===evidence.expected_minute&&
    typeof evidence.volume_exact==='string'&&/^(0|[1-9][0-9]*)$/.test(evidence.volume_exact)&&
    (state==='observed_zero'?evidence.volume_exact==='0':evidence.volume_exact!=='0');
  if(!known)return 'Previous completed '+hm(evidence.expected_minute)+' IST · Volume unavailable';
  return 'Previous completed '+hm(evidence.source_minute)+' IST · Volume '+evidence.volume_exact+' · '+(state==='observed_zero'?'Observed zero':'Observed positive');
}
function mappedScenarioReport(m,exportJson){
  const premium=m.price_basis==='exact_mapped_option_premium';
  const host=h('section',{class:'card','aria-label':'Mapped historical scenario report',style:'overflow-wrap:anywhere'},
    h('b',{},(premium?'Historical option premium model only':'Historical model only')+' · '+m.currency),
    h('div',{},'Gross '+m.gross.toFixed(2)+' · costs '+m.costs.toFixed(2)+' · net '+m.net.toFixed(2)),
    h('div',{},'Closed-trade drawdown '+m.chart.drawdown.toFixed(2)+' ('+m.currency+')'),
    h('div',{},'Assumed units/lot '+m.units_per_lot+' · source SHA-256 '+m.source_sha256),
    h('div',{},'Receipt SHA-256 '+m.receipt_sha256),
    h('div',{class:'note'},'Engine SHA-256 '+(m.engine_sha256||'Unavailable')+' · model code SHA-256 '+(m.model_code_sha256||'Unavailable')),
    h('div',{class:'note'},m.reproduction_eligible?'Exact code component identities retained for replay.':'Exact reproduction unavailable: one or more code identities are missing.'));
  const marks=m.chart.markers.map(p=>({x:p.minute,y:p.price,kind:p.kind}));
  if(premium)host.append(h('p',{class:'note'},'Exact selected option security '+m.source_snapshot.binding.security_id+' · observed premiums only. Underlying spot, strike, expiry, CE/PE and broker lot metadata are unverified.'));
  host.append(h('p',{class:'note'},(premium?'Observed premium close chart':'Observed close chart')+' · green entry / amber exit markers are modeled, not actual orders.'),
    mappedScenarioLine(m.chart.candles.map(p=>({x:p.minute,y:p.close})),marks,premium?'Observed premium close chart with modeled entry and exit markers':'Observed close chart with modeled entry and exit markers'));
  for(const t of m.trades){
    const details=h('details',{},h('summary',{},t.side+' '+t.quantity+' · '+t.entry+' @ '+t.entry_price+' → '+t.exit+' @ '+t.exit_price+' · net '+t.net.toFixed(2)+' · '+t.reason),
      h('p',{},'Entry liquidity: '+mappedLiquidityLabel(m,t.entry_liquidity_evidence,t.entry_liquidity)+' · gross '+t.gross.toFixed(2)+' · costs '+t.costs.toFixed(2)));
    for(const e of t.exits)details.append(h('div',{},'Modeled exit · '+e.quantity+' @ '+e.price+' · '+mappedLiquidityLabel(m,e.liquidity_evidence,e.liquidity)));
    host.append(details);
  }
  if(m.chart.equity.length){
    host.append(h('p',{class:'note'},'Closed-trade cumulative modeled net'),
      mappedScenarioLine([{x:-1,y:0},...m.chart.equity.map(p=>({x:p.trade_index,y:p.net}))],[],'Closed-trade modeled net curve'));
  }
  if(m.chart.payoffs.length){
    const payoff=h('div',{}),picker=h('select',{'aria-label':'Modeled trade payoff'},...m.chart.payoffs.map((p,i)=>
      h('option',{value:i},'Trade '+(p.trade_index+1)+' · '+m.trades[p.trade_index].side)));
    const show=()=>{
      const p=m.chart.payoffs[Number(picker.value)]||m.chart.payoffs[0];
      const values=p.points.map(v=>v.gross);
      payoff.replaceChildren(h('p',{},(premium?'Gross-only hypothetical exit premium P/L · NOT expiry payoff':'Gross-only modeled payoff')+' · initial position · observed price range '+p.observed_low+'–'+p.observed_high),
        h('div',{},'Gross break-even '+p.break_even_gross+' · range '+Math.min(...values).toFixed(2)+' to '+Math.max(...values).toFixed(2)),
        mappedScenarioLine(p.points.map(v=>({x:v.price,y:v.gross})),[],premium?'Gross linear hypothetical exit premium P/L over observed session range':'Gross linear hypothetical payoff over observed session price range'));
    };
    picker.onchange=show;show();host.append(F('Modeled trade payoff',picker),payoff);
  }else host.append(h('p',{class:'note'},'No modeled entry; payoff unavailable. Observed source chart remains available.'));
  for(const limit of m.limitations)host.append(h('div',{class:'note'},limit));
  host.append(h('details',{},h('summary',{},'Recorded model input snapshot'),h('pre',{style:'white-space:pre-wrap;overflow-wrap:anywhere;max-height:360px;overflow:auto'},JSON.stringify(m.input_snapshot,null,2))));
  if(typeof exportJson==='string')host.append(h('button',{type:'button',class:'btn s',on:{click:()=>{
      const url=URL.createObjectURL(new Blob([exportJson],{type:'application/json'}));
      const link=h('a',{href:url,download:'gb-mapped-model-'+m.receipt_sha256.slice(0,12)+'.json'});
      try{document.body.append(link);link.click();}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
    }}},m.reproduction_eligible?'Download reproducible model JSON':'Download model evidence JSON'),
    h('p',{class:'note'},'Export includes exact stored source rows, consumed settings and report evidence. This private model is not a saved Strategy Library backtest or an execution authorization.'));
  else host.append(h('p',{class:'note'},'This exact daily receipt is embedded in the whole selected-session export; no browser-reconstructed child export.'));
  return host;
}
function mappedSessionSetReceiptMatches(m,r,units,days){
  const hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
  const same=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((x,i)=>x===b[i]);
  const b=m?.source_binding, keys=['source','instrument','segment','security_id','interval','series_id'];
  if(!m||m.schema_version!==1||m.scope!=='independent_historical_session_set'||m.execution_eligible!==false||
      m.daily_context_reset!==true||m.calendar_coverage_certified!==false||m.expiry_payoff_available!==false||
      m.broker_contract_metadata_verified!==false||m.units_per_lot!==units||!hash(m.receipt_sha256)||!hash(m.source_set_sha256)||
      !same(m.dates,days)||!same(r.days,days)||!b||!r.binding||!keys.every(k=>b[k]===r.binding[k])||
      !Array.isArray(m.sessions)||m.sessions.length!==days.length||!Array.isArray(m.session_summary)||
      m.session_summary.length!==days.length||!Array.isArray(m.chart?.equity)||!Number.isFinite(m.chart.drawdown)||
      ![m.gross,m.costs,m.net].every(Number.isFinite)||!mappedExportMatches(m,r.model_export))return false;
  let total=0;
  for(let i=0;i<days.length;i++){
    const day=m.sessions[i],summary=m.session_summary[i];
    if(!mappedScenarioReceiptMatches(day,{day:days[i],bars:375,binding:r.binding},units,true)||
        day.currency!==m.currency||day.price_basis!==m.price_basis||day.engine_sha256!==m.engine_sha256||
        day.model_code_sha256!==m.model_code_sha256||
        !summary||summary.day!==days[i]||summary.receipt_sha256!==day.receipt_sha256||
        summary.bars!==375||summary.trades!==day.trades.length||summary.net!==day.net||
        summary.gross!==day.gross||summary.costs!==day.costs||summary.drawdown!==day.chart.drawdown)return false;
    total+=day.trades.length;
  }
  return m.trade_count===total&&m.chart.equity.length===total&&
    m.reproduction_eligible===m.sessions.every(x=>x.reproduction_eligible===true);
}
function mappedSessionSetReport(m,exportJson){
  const host=h('section',{class:'card','aria-label':'Mapped historical session set report',style:'overflow-wrap:anywhere'},
    h('b',{},'Independent completed historical sessions · '+m.currency),
    h('div',{},'Selected '+m.dates.length+' dates · '+m.trade_count+' modeled trades'),
    h('div',{},'Gross '+m.gross.toFixed(2)+' · costs '+m.costs.toFixed(2)+' · net '+m.net.toFixed(2)),
    h('div',{},'Selected-session closed-trade drawdown '+m.chart.drawdown.toFixed(2)),
    h('p',{class:'note'},'Daily context, assumed quantity and entry limits reset. No continuous-trading-calendar inference, broker orders or actual fills.'));
  m.session_summary.forEach(s=>host.append(h('div',{},s.day+' IST · '+s.trades+' trades · net '+s.net.toFixed(2)+' · day drawdown '+s.drawdown.toFixed(2))));
  if(m.chart.equity.length)host.append(h('p',{class:'note'},'Selected-session cumulative closed modeled net'),
      mappedScenarioLine([{x:-1,y:0},...m.chart.equity.map(p=>({x:p.trade_index,y:p.net}))],[],'Selected-session modeled cumulative net curve'));
  const picker=h('select',{'aria-label':'Inspect completed modeled session'},...m.dates.map((d,i)=>h('option',{value:i},d)));
  const detail=h('div',{});
  const show=()=>detail.replaceChildren(mappedScenarioReport(m.sessions[Number(picker.value)]||m.sessions[0],null));
  picker.onchange=show;show();host.append(F('Inspect completed modeled session',picker),detail);
  m.limitations.forEach(v=>host.append(h('p',{class:'note'},v)));
  host.append(h('button',{type:'button',class:'btn s',on:{click:()=>{
    const url=URL.createObjectURL(new Blob([exportJson],{type:'application/json'}));
    const link=h('a',{href:url,download:'gb-mapped-session-set-'+m.receipt_sha256.slice(0,12)+'.json'});
    try{document.body.append(link);link.click();}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  }}},'Download exact selected-session model JSON'),h('p',{class:'note'},'Whole export retains exact embedded daily inputs, source rows and receipts for independent reproduction.'));
  return host;
}
function mappedSessionPanel() {
  const segments = {EQUITY:['NSE_EQ','BSE_EQ'], INDEX:['IDX_I'], FUTIDX:['NSE_FNO','BSE_FNO'],
    FUTSTK:['NSE_FNO','BSE_FNO'], OPTIDX:['NSE_FNO','BSE_FNO'], OPTSTK:['NSE_FNO','BSE_FNO']};
  const labels = {EQUITY:'Equity', INDEX:'Index', FUTIDX:'Index future', FUTSTK:'Stock future',
    OPTIDX:'Index option', OPTSTK:'Stock option'};
  const binding = S.general.mapped_series;
  if (binding) Object.assign(mappedDraft,{asset:binding.instrument,segment:binding.segment,
    security_id:binding.security_id,interval:String(binding.interval)});
  const output = h('div',{class:'note',role:'status',style:'flex:1 1 100%'});
  const subject = h('select',{'aria-label':'Instrument',disabled:!!binding}, ...Object.entries(labels).map(([k,v]) =>
    h('option',{value:k,selected:mappedDraft.asset===k},v)));
  const exchange = h('select',{'aria-label':'Segment',disabled:!!binding});
  function exchanges() {
    exchange.replaceChildren(...segments[subject.value].map(k =>
      h('option',{value:k,selected:k===mappedDraft.segment},k)));
    mappedDraft.segment = exchange.value;
  }
  exchanges();
  const security = h('input',{type:'text',disabled:!!binding,inputmode:'numeric',maxlength:20,value:mappedDraft.security_id});
  const date = h('input',{type:'date',value:mappedDraft.day});
  const extra=h('textarea',{'aria-label':'Additional completed dates',value:mappedDraft.extra_dates,placeholder:'Optional: YYYY-MM-DD, YYYY-MM-DD',rows:2,maxlength:110});
  extra.value=mappedDraft.extra_dates;
  const interval = h('select',{'aria-label':'Source candle interval',disabled:!!binding}, ...[1,5,15,25].map(n =>
    h('option',{value:n,selected:String(n)===mappedDraft.interval},n+' min')));
  subject.onchange = () => { mappedDraft.asset=subject.value; exchanges(); };
  let revision = 0;
  const button = h('button',{class:'btn g',type:'button'},'Review draft conditions');
  const units=h('input',{type:'number',min:1,max:100000,step:1,placeholder:'1 for equity/index', 'aria-label':'Assumed units per lot'});
  const model=h('button',{class:'btn g',type:'button'},'Run historical price scenario');
  const body = h('div',{class:'body'},F('Instrument',subject),F('Segment',exchange),
    F('Dhan security ID',security),F('Source candle interval',interval),F('Historical date (IST)',date),
    button,F('Assumed units per lot (not broker lot metadata)',units),F('Additional completed dates (model only)',extra),model,output,h('div',{class:'note'},'Review counts signal observations. Optional historical price scenario uses 1–10 explicitly selected completed 1-minute equity/index/future or exact mapped option premium sessions, one enabled single-leg case, explicit quantity assumption, independent daily context reset and modeled fills only. Option scenario does not infer expiry payoff, strike or broker contract metadata.'));
  if (binding) body.append(h('button',{type:'button',class:'btn s',on:{click:()=>{
    delete S.general.mapped_series; setActive(null); persist(); renderBuild();
  }}},'Detach instrument from draft'));
  body.addEventListener('input', event => {
    // Report-local session/payoff selectors inspect retained output; only
    // changes to scenario inputs invalidate the producer receipt.
    if(![subject,exchange,security,date,extra,interval,units].includes(event.target))return;
    Object.assign(mappedDraft,{security_id:security.value,day:date.value,extra_dates:extra.value,interval:interval.value,segment:exchange.value});
    revision++; output.replaceChildren(); button.disabled=model.disabled=false;
  });
  const requestScenario = async (runModel) => {
    if (!/^[0-9]{1,20}$/.test(security.value) || !date.value) {
      output.textContent='Enter a security ID and historical date.'; return;
    }
    if (runModel && (!/^[0-9]+$/.test(units.value) || Number(units.value)<1 || Number(units.value)>100000)) { output.textContent='Enter explicit whole assumed units per lot.'; return; }
    const chosen=runModel&&extra.value.trim()?[date.value,...extra.value.trim().split(/[,;\s]+/)]:null;
    if(chosen&&(chosen.length>10||new Set(chosen).size!==chosen.length||chosen.some(x=>!/^\d{4}-\d{2}-\d{2}$/.test(x)))){
      output.textContent='Choose up to 10 distinct completed dates (YYYY-MM-DD).';return;
    }
    if(chosen)chosen.sort();
    const version=++revision, snapshot=JSON.stringify(S);
    button.disabled=model.disabled=true; output.textContent=chosen?'Reading selected completed sessions…':'Reading historical session…';
    try {
      const r=await api('/api/strategy/mapped-session',{instrument:subject.value,segment:exchange.value,
        security_id:security.value,interval:Number(interval.value),...(chosen?{days:chosen}:{day:date.value}),settings:JSON.parse(snapshot),...(runModel?{model_units:Number(units.value)}:{})});
      if (version!==revision) return;
      if (snapshot!==JSON.stringify(S)) { output.textContent='Draft changed. Review again.'; return; }
      if (r.error) throw new Error(r.error);
      if(chosen){
        if(r.state!=='reviewed_session_set'){
          output.replaceChildren(h('p',{},'No aggregate model generated: '+String(r.state).replaceAll('_',' ')),
            ...(r.sessions||[]).map(x=>h('p',{},x.day+' · '+x.bars+' candles · '+String(x.state).replaceAll('_',' '))),
            ...(r.unavailable_day?[h('p',{},r.unavailable_day+' · '+(r.reason||'Model unavailable'))]:[]));
          return;
        }
        if(r.instrument!==subject.value||r.segment!==exchange.value||r.security_id!==security.value||
            r.interval!==Number(interval.value)||r.execution_eligible!==false||
            !mappedSessionSetReceiptMatches(r.model,r,Number(units.value),chosen))throw Error('Historical session set receipt does not match the request.');
        output.replaceChildren(h('b',{},r.instrument+' · '+r.segment+' '+r.security_id+' · exact selected dates'),
            mappedSessionSetReport(r.model,r.model_export));
        if(!binding)output.append(h('button',{type:'button',class:'btn g',on:{click:()=>{
          if(snapshot!==JSON.stringify(S)){output.textContent='Draft changed. Review again.';return;}
          S.general.mapped_series=r.binding;setActive(null);persist();renderBuild();
        }}},'Bind this instrument to draft'));
        return;
      }
      if (r.state!=='reviewed') { output.textContent=r.state.replaceAll('_',' '); return; }
      if(r.instrument!==subject.value||r.segment!==exchange.value||r.security_id!==security.value||
         r.day!==date.value||r.interval!==Number(interval.value)||r.execution_eligible!==false||
         (runModel && !mappedScenarioReceiptMatches(r.model,r,Number(units.value)))) throw Error('Historical scenario receipt does not match the request.');
      output.replaceChildren(h('b',{},r.instrument+' · '+r.segment+' '+r.security_id+' · '+r.day+' IST'),
        h('div',{},r.bars+' historical candles · Dhan · '+r.interval+' min'));
      if (runModel) output.append(mappedScenarioReport(r.model,r.model_export));
      if (!binding) output.append(h('button',{type:'button',class:'btn g',on:{click:()=>{
        if (snapshot!==JSON.stringify(S)) { output.textContent='Draft changed. Review again.'; return; }
        S.general.mapped_series=r.binding; setActive(null); persist(); renderBuild();
      }}},'Bind this instrument to draft'));
      if (!r.cases.length) output.append(h('div',{},'No enabled cases.'));
      for (const c of r.cases) {
        output.append(h('b',{},c.name));
        for (const part of ['entry','exit']) {
          const state=c[part+'_state'];
          output.append(h('div',{},part+' · '+(state==='evaluated' ?
            c[part+'_matches']+' matches / '+c[part+'_unknown']+' unknown' : state.replaceAll('_',' '))));
          if (c[part+'_times']?.length) output.append(h('div',{},c[part+'_times'].join(', ')));
        }
      }
    } catch (err) { if (version===revision) output.textContent=err.message; }
    finally { if (version===revision) button.disabled=model.disabled=false; }
  };
  button.onclick=()=>requestScenario(false); model.onclick=()=>requestScenario(true);
  const title = binding ? 'Bound instrument · '+binding.instrument+' · '+binding.segment+' '+binding.security_id :
    'Historical instrument rule review';
  return dtl('mapped-session', !!binding, h('summary',{},title), body);
}
function pairedIndexPanel(){
  const codes=['N50','BN','FIN','SEN'],primary=META?.info?.inst,selected=S.general.secondary_index||'';
  const mapped=!!S.general.mapped_series,enabled=codes.includes(primary)&&!mapped;
  const choices=codes.filter(x=>x!==primary&&enabled);
  if(selected&&!choices.includes(selected))choices.push(selected);
  const control=h('select',{'aria-label':'Pinned secondary index (historical research only)',disabled:!enabled&&!selected},
    h('option',{value:'',selected:!selected},'None'),
    ...choices.map(x=>h('option',{value:x,selected:x===selected,disabled:x===primary||!enabled},x+(x===primary||!enabled?' (unavailable)':''))));
  control.onchange=()=>{
    const next=control.value;
    if(next&&!codes.includes(next)||next&&(next===primary||!enabled)){
      control.value=selected;return;
    }
    if(next)S.general.secondary_index=next;else delete S.general.secondary_index;
    setActive(null);persist();renderBuild();
  };
  return h('div',{class:'card'},h('div',{class:'body'},
    F('Pinned secondary index (historical research only)',control),
    h('div',{class:'note'},'Primary '+(codes.includes(primary)?primary:'unavailable')+' · exact legacy index-minute source. Use ref_open / ref_high / ref_low / ref_close / ref_volume in saved spot rules or formulas.'),
    h('div',{class:'note'},'Save to Secure Library, then Screener → Saved Strategy Historical Entry Conditions. Both index sessions are read in one historical snapshot; missing minutes remain unknown. Standard Backtest, Paper and Live are unavailable for a secondary binding.')));
}
function renderBuild() {
  SW = [];
  const root = $('#t-build');
  root.innerHTML = '';
  const G = (k, l, st) => F(l, numCtl('general.' + k, l, st));

  root.append(h('div', {class: 'card'}, h('div', {class: 'body'},
    h('b', {}, 'Strategy Workspace'),
    S.general.mapped_series ? h('button',{class:'btn p',on:{click:()=>showTab('pre')}},'Save in private Builder Vault') :
      h('button',{class:'btn p',on:{click:()=>sendToSecureLibrary()}},'Save to Secure Library'),
    h('button', {id:'strategy_payoff', class:'btn g', disabled:!S.cases.length || !!S.general.mapped_series, on:{click:()=>openPayoff(Math.max(0,S.cases.findIndex(c=>c.on)))}}, 'Payoff & Risk'),
    h('div', {class:'note', style:'flex:1 1 100%'}, 'Single BUY/SELL বা multi-leg case বেছে hypothetical payoff দেখুন। Historical preview; live expiry/quote নয়।'))));
  if (document.body.dataset.privateBuilder) root.append(mappedSessionPanel());
  root.append(pairedIndexPanel());
  root.append(dtl('gen', true, h('summary', {}, '① সাধারণ সেটিংস'),
    h('div', {class: 'body'},
      META.datasets ? F('ইনডেক্স (কোন ডেটায় ব্যাকটেস্ট)', h('select', {on: {change: async ev => { ev.target.disabled = true; const ok = await loadDS(ev.target.value); if (!ok) renderBuild(); }}}, ...META.datasets.map(d => h('option', {value: d.inst, selected: d.inst === META.info.inst}, d.name + (d.contracts ? '' : ' (অপশন নেই)'))))) : null,
      F('সিগন্যাল কোন চার্টে?', selCtl('general.chart', [['spot', 'স্পট (' + INAME() + ' ইনডেক্স)'], ['prem', 'প্রিমিয়াম (অপশনের নিজের চার্ট)']], () => renderBuild())),
      F('চার্ট টাইমফ্রেম', selCtl('general.tf', CTFS, null, true)),
      F('লট সংখ্যা', numCtl('general.lots', 'লট সংখ্যা', 1)),
      F('সাইজিং মোড', selCtl('general.size_mode', [['fixed', 'ফিক্সড লট'], ['compound', 'কম্পাউন্ডিং (মূলধন বাড়লে লট বাড়ে)'], ['risk', 'মূলধনের % ঝুঁকি (SL ধরে লট)']])),
      F('ঝুঁকি % প্রতি ট্রেড (risk মোডে)', numCtl('general.risk_pct', 'ঝুঁকি %', 0.25)),
      F('সর্বোচ্চ লট (কম্পাউন্ড/risk মোডে)', numCtl('general.max_lots', 'সর্বোচ্চ লট', 1)),
      F('মূলধন ₹ (DD% এর জন্য)', numCtl('general.capital', 'মূলধন', 1000, true)),
      F('ডেটা শুরু (YYYY-MM-DD)', txtCtl('general.from', 'খালি = সব')),
      F('ডেটা শেষ', txtCtl('general.to', 'খালি = সব')),
      F('Train/Test ভাগ (ঐচ্ছিক)', selCtl('general.split', [[0,'বন্ধ — পুরো ডেটায় ফাইনাল'],[50,'50 / 50'],[60,'60 / 40'],[70,'70 / 30'],[80,'80 / 20']], null, true)),
      F('এন্ট্রি শুরু (HH:MM)', txtCtl('general.win_from')),
      F('এন্ট্রি শেষ', txtCtl('general.win_to')),
      F('স্কয়ার-অফ', txtCtl('general.sqoff')),
      G('max_trades', 'দিনে সর্বোচ্চ ট্রেড', 1),
      G('day_loss', 'বন্ধ ট্রেডের দৈনিক লস · নতুন কেস/ট্রেড শুরু সীমা ₹ (0=বন্ধ)', 100),
      G('day_profit', 'বন্ধ ট্রেডের দৈনিক প্রফিট · নতুন কেস/ট্রেড শুরু সীমা ₹ (0=বন্ধ)', 100),
      h('div',{class:'note',style:'grid-column:1/-1'},'মডেলের বন্ধ ট্রেডের নেট সীমা ছুঁলে পরের মিনিটের নতুন কেস/ট্রেড শুরু বন্ধ। চলমান বাস্কেটের নিজস্ব এক্সিট, রোল ও রি-এন্ট্রি নিয়ম চলবে। এটি নতুন লেগ-এক্সপোজার, MTM বা বাস্তব অ্যাকাউন্টের কিল সুইচ নয়। একই মিনিটের অদেখা ক্রম অনুমান করা হয় না।'),
      G('min_dte', 'এক্সপায়ারি কত দিন দূরে (min DTE)', 1),
      G('max_dte', 'সর্বোচ্চ DTE (এর বেশি দূরে ট্রেড নয়)', 1),
      F('ট্রেডের বার', dowCtl()),
      G('ivp_min', 'IV Percentile ন্যূনতম (0=বন্ধ)', 5),
      G('ivp_max', 'IV Percentile সর্বোচ্চ (100=বন্ধ)', 5),
      G('gap_max', 'সর্বোচ্চ গ্যাপ % (0=বন্ধ)', 0.1),
      G('margin_naked', 'নেকেড সেলিং মার্জিন ₹/লট (ROI-র হিসাবে)', 5000),
      G('margin_hedged', 'হেজড সেলিং মার্জিন ₹/লট', 5000),
      FC('এক্সপায়ারির দিন ট্রেড নয়', chkCtl('general.skip_expiry_day')),
      FC('নতুন সিগন্যাল লাগবে (শর্ত false→true হলে তবেই এন্ট্রি)', chkCtl('general.fresh')),
      FC('একই বারে SL ও টার্গেট দুটোই ছুঁলে SL ধরা (রক্ষণশীল)', chkCtl('general.sl_first')))));

  root.append(dtl('cost', false, h('summary', {}, '② খরচ (বাস্তব করুন)'),
    h('div', {class: 'body'},
      G('brokerage', 'ব্রোকারেজ ₹/অর্ডার', 1),
      G('slip', 'স্লিপেজ (প্রিমিয়াম পয়েন্ট/সাইড)', 0.1),
      G('charges_pct', 'চার্জ % (বিক্রয় টার্নওভারে, আনুমানিক)', 0.01),
      h('div', {class: 'note', style: 'flex:1 1 100%'}, 'চার্জ % = STT + এক্সচেঞ্জ + GST ইত্যাদির আনুমানিক যোগফল। নিজের ব্রোকারের চার্জ দেখে ঠিক করুন।'))));

  root.append(conditionSourcePicker());
  const I = (k, l, parts) => h('div', {class: 'ind'}, h('b', {}, l), ...parts);
  const ip = (k, f, l, st) => F(l, numCtl('ind.' + k + '.' + f, l + ' [' + k.toUpperCase() + ']', st));
  const itf = k => F('TF', selCtl('ind.' + k + '.tf', TFS, null, true));
  const ind = h('div', {class: 'body'});
  for (const k of ['ma1', 'ma2', 'ma3'])
    ind.append(I(k, 'Moving Average ' + k.slice(2), [F('টাইপ', selCtl('ind.' + k + '.type', MATYPES)), ip(k, 'len', 'Length', 1), itf(k), F('Source', selCtl('ind.' + k + '.src', PSRC))]));
  ind.append(I('rsi', 'RSI', [ip('rsi', 'len', 'Length', 1), itf('rsi'), F('Source', selCtl('ind.rsi.src', PSRC))]));
  ind.append(I('adx', 'ADX / DI', [ip('adx', 'len', 'DI Length', 1), ip('adx', 'smooth', 'Smoothing', 1), itf('adx')]));
  ind.append(I('atr', 'ATR', [ip('atr', 'len', 'Length', 1), itf('atr')]));
  for (const k of ['st1', 'st2'])
    ind.append(I(k, 'Supertrend ' + k.slice(2), [ip(k, 'len', 'Length', 1), ip(k, 'mult', 'Multiplier', 0.5), itf(k)]));
  ind.append(I('macd', 'MACD', [ip('macd', 'fast', 'Fast', 1), ip('macd', 'slow', 'Slow', 1), ip('macd', 'sig', 'Signal', 1), itf('macd')]));
  ind.append(I('bb', 'Bollinger Band', [ip('bb', 'len', 'Length', 1), ip('bb', 'mult', 'Multiplier', 0.1), itf('bb'), F('Source', selCtl('ind.bb.src', PSRC))]));
  ind.append(I('misc', 'অন্যান্য', [ip('orb', 'mins', 'ORB সময় (মিনিট)', 5), ip('vol', 'len', 'Volume SMA Length', 1), ip('don', 'n', 'Highest/Lowest N', 1)]));
  ind.append(h('div', {class: 'note', style: 'flex:1 1 100%'}, 'উচ্চ TF (যেমন 60m EMA) শুধু সম্পূর্ণ হওয়া বার ধরে, তাই লাইভের চেয়ে একটু পিছিয়ে থাকে (রিপেইন্ট নেই)। ইনডেক্সে ভলিউম না থাকলে VWAP = টাইপিক্যাল প্রাইসের গড়।'));
  root.append(dtl('ind', false, h('summary', {}, '③ ইন্ডিকেটর প্যারামিটার'), ind));

  S.cases.forEach((c, ci) => root.append(caseCard(ci)));
  root.append(h('button', {class: 'btn', style: 'width:100%', on: {click: () => {
    S.cases.push(merge(META.case, {name: 'Case ' + (S.cases.length + 1)})); persist(); renderBuild(); }}}, '＋ নতুন Case যোগ করুন'));

}

// This is a palette for the condition editor, not an engine setting.
// Price operands and existing rule sources are always available. An explicitly
// selected indicator remains available across reload in this local browser.
const GB_BASIC_CONDITION_SOURCES=new Set(['close','open','high','low','hl2','hlc3','ohlc4','number']);
let gbExplicitConditionSources=new Set(),gbConditionSourceQuery='';
try{
  const saved=JSON.parse(localStorage.getItem('gb_builder_condition_sources')||'[]');
  if(Array.isArray(saved))gbExplicitConditionSources=new Set(saved.filter(x=>typeof x==='string'));
}catch(_){}
function conditionSourceCatalog(){
  const rows=Array.isArray(META?.sources)?META.sources:[];
  const seen=new Set(),used=conditionSourcesUsed();
  return rows.filter(row=>{
    if(Array.isArray(row)&&typeof row[0]==='string'&&row[0].startsWith('ref_')&&
       !S?.general?.secondary_index&&!used.has(row[0]))return false;
    if(!Array.isArray(row)||typeof row[0]!=='string'||typeof row[1]!=='string'||typeof row[2]!=='string'||seen.has(row[0]))return false;
    seen.add(row[0]);return true;
  });
}
function conditionSourcesUsed(){
  const used=new Set();
  for(const c of Array.isArray(S?.cases)?S.cases:[]){
    // Disabled rules may be enabled again; their operands must not disappear.
    for(const part of ['entry','exit'])for(const r of Array.isArray(c?.[part])?c[part]:[]){
      for(const k of ['l','r'])if(typeof r?.[k]==='string')used.add(r[k]);
      // Formula inputs are text only; this token scan pins known display
      // sources. Server grammar remains the sole validation authority.
      for(const k of ['left_formula','right_formula'])if(typeof r?.[k]==='string')
        for(const name of r[k].match(/[A-Za-z_][A-Za-z0-9_]*/g)||[])used.add(name);
    }
  }
  return used;
}
function fillConditionSourceSelect(s,path,noNumber,catalog=conditionSourceCatalog(),used=conditionSourcesUsed()){
  const current=getp(path),groups=new Map();
  s.replaceChildren();
  for(const [id,label,group] of catalog){
    if((noNumber&&id==='number')||(!GB_BASIC_CONDITION_SOURCES.has(id)&&!used.has(id)&&!gbExplicitConditionSources.has(id)&&id!==current))continue;
    if(!groups.has(group)){const opt=h('optgroup',{label:group});groups.set(group,opt);s.append(opt);}
    groups.get(group).append(h('option',{value:id},label));
  }
  // An imported unknown source stays explicitly unavailable. No nearest
  // indicator or default operand is substituted or written into the draft.
  if(typeof current==='string'&&(!catalog.some(([id])=>id===current)||(noNumber&&current==='number'))){
    s.append(h('option',{value:current,disabled:true},'Unavailable source: '+current));
  }
  s.value=typeof current==='string'?current:'';
}
function srcSel(path,noNumber){
  const s=h('select',{'data-gb-condition-source':'true','aria-label':noNumber?'Left condition source':'Right condition source'});
  s._gbConditionPath=path;s._gbConditionNoNumber=noNumber;
  fillConditionSourceSelect(s,path,noNumber);return s;
}
function refreshConditionSourceSelects(){
  const catalog=conditionSourceCatalog(),used=conditionSourcesUsed();
  for(const s of document.querySelectorAll('#t-build select[data-gb-condition-source]')){
    fillConditionSourceSelect(s,s._gbConditionPath,s._gbConditionNoNumber,catalog,used);
  }
}
function conditionSourcePicker(){
  const search=h('input',{type:'search',value:gbConditionSourceQuery,placeholder:'Find indicators','aria-label':'Find condition indicators'}),
    summary=h('div',{class:'note',role:'status'}),choices=h('div',{class:'gb-condition-source-choices'}),
    note=h('div',{class:'note',role:'status'});
  const pane=h('div',{class:'body',id:'gbConditionSourcePicker'},F('Find condition indicators',search),summary,choices,note,
    h('div',{class:'note',style:'flex:1 1 100%'},'Condition menus show price fields, selected indicators and indicators already used in any draft rule. Remove or change a rule before hiding its source. Selection changes menus only; strategy rules and indicator calculations stay unchanged.'));
  const count=()=>{
    const used=conditionSourcesUsed(),catalog=conditionSourceCatalog().filter(([id])=>!GB_BASIC_CONDITION_SOURCES.has(id));
    const n=catalog.filter(([id])=>used.has(id)||gbExplicitConditionSources.has(id)).length;
    summary.textContent=n+' / '+catalog.length+' condition indicators available';
  };
  const paint=()=>{
    const used=conditionSourcesUsed(),query=gbConditionSourceQuery.trim().toLowerCase(),groups=new Map();
    choices.replaceChildren();
    for(const [id,label,group] of conditionSourceCatalog()){
      if(GB_BASIC_CONDITION_SOURCES.has(id)||(query&&!(label+' '+id+' '+group).toLowerCase().includes(query)))continue;
      if(!groups.has(group)){
        const field=h('fieldset',{},h('legend',{},group));groups.set(group,field);choices.append(field);
      }
      const inUse=used.has(id),cb=h('input',{type:'checkbox','data-gb-condition-choice':id,checked:inUse||gbExplicitConditionSources.has(id),disabled:inUse});
      cb.addEventListener('change',()=>{
        if(conditionSourcesUsed().has(id)){cb.checked=true;return;}
        if(cb.checked)gbExplicitConditionSources.add(id);else gbExplicitConditionSources.delete(id);
        try{
          localStorage.setItem('gb_builder_condition_sources',JSON.stringify([...gbExplicitConditionSources]));
          note.textContent='';
        }catch(_){note.textContent='Selection updated for this page, but the browser could not save the preference.';}
        refreshConditionSourceSelects();count();
      });
      groups.get(group).append(h('label',{},cb,h('span',{},label,inUse?' · Used in rule':'')));
    }
    if(!groups.size)choices.append(h('div',{class:'note'},'No matching indicators'));
    count();
  };
  pane._gbPaint=paint;
  search.addEventListener('input',()=>{gbConditionSourceQuery=search.value;paint();});
  paint();
  return dtl('condition-source-picker',false,h('summary',{},'Choose condition indicators'),pane);
}
function refreshConditionSources(){
  refreshConditionSourceSelects();
  document.querySelector('#gbConditionSourcePicker')?._gbPaint?.();
}

function conditionGroupSummary(list) {
  let depth=0, expression='', count=0;
  for(let i=0;i<list.length;i++){
    const sl=list[i],a=sl.group_open??0,b=sl.group_close??0;
    if(!Number.isInteger(a)||!Number.isInteger(b)||a<0||b<0||a>8||b>8)return {error:'Invalid parentheses count'};
    if(!sl.on){if(a||b)return {error:'Clear parentheses on disabled rule '+(i+1)};continue;}
    if(count++)expression+=' '+sl.join+' ';
    depth+=a;
    if(depth>8)return {error:'Maximum group depth is eight'};
    expression+='('.repeat(a)+'#'+(i+1)+')'.repeat(b);
    depth-=b;
    if(depth<0)return {error:'Unmatched closing parenthesis on rule '+(i+1)};
  }
  if(depth)return {error:'Unclosed condition group'};
  return {expression:expression||'No enabled conditions'};
}

function condRow(cpath, list, i, cname, part) {
  const p = cpath + '.' + i, sl = list[i];
  const tag = cname + ' ' + part + '#' + (i + 1);
  const row = h('div', {class: 'cond' + (sl.on ? '' : ' off')});
  const on = chkCtl(p + '.on', () => renderBuild());
  const join = selCtl(p + '.join', [['AND', 'AND'], ['OR', 'OR']], () => renderBuild()); join.className = 'jn';
  if (!list.slice(0,i).some(r=>r.on)) join.style.visibility='hidden';
  const L = srcSel(p + '.l', true); L.addEventListener('change', () => { setp(p + '.l', L.value); refreshConditionSources(); });
  const op = selCtl(p + '.op', META.ops, () => renderBuild());
  const noR = (sl.op === 'rising' || sl.op === 'falling');
  const isNum = sl.r === 'number';
  const rightFormula=typeof sl.right_formula==='string'&&!!sl.right_formula.trim();
  const R = srcSel(p + '.r', false); R.addEventListener('change', () => { setp(p + '.r', R.value); renderBuild(); });
  const mini = (label, ctl) => h('label', {class: 'f mini'}, h('span', {}, label), ctl);
  const ls = numCtl(p + '.ls', tag + ' বাম shift', 1); ls.min = 0;
  const r3 = h('div', {class: 'r1'}, mini('বাম shift (বার আগে)', ls));
  if (!noR) {
    if (!isNum||rightFormula) { const rs = numCtl(p + '.rs', tag + ' ডান shift', 1); rs.min = 0; r3.append(mini('ডান shift', rs)); }
    if(!rightFormula) r3.append(mini(isNum ? 'সংখ্যা' : 'গুণক ×', isNum ? numCtl(p + '.num', tag + ' সংখ্যা', 'any') : numCtl(p + '.mul', tag + ' গুণক', 0.05)));
  }
  const bracket=(key,mark)=>{
    const ctl=h('select',{'aria-label':tag+' '+key});
    for(let n=0;n<=8;n++)ctl.append(h('option',{value:n},n?mark.repeat(n):'None'));
    ctl.value=String(sl[key]??0);
    ctl.addEventListener('change',()=>{setp(p+'.'+key,Number(ctl.value));renderBuild();});
    return ctl;
  };
  r3.append(h('button', {class: 'btn d s', on: {click: () => { list.splice(i, 1); persist(); renderBuild(); }}}, '✕'));
  const formulaCtl=(side,placeholder)=>{
    const ctl=txtCtl(p+'.'+side+'_formula',placeholder);
    ctl.maxLength=200;ctl.setAttribute('aria-label',tag+' '+side+' formula');
    ctl.addEventListener('change',()=>{refreshConditionSources();renderBuild();});
    return ctl;
  };
  const formulas=h('details',{},h('summary',{},'Custom arithmetic formulas'),
    h('div',{class:'note'},'Optional formula replaces the selected operand (and right multiplier/number). Shift applies to each source. Use source IDs (close, open, ma1, volume), numbers, + - * / and parentheses. Unsupported syntax or unknown source is rejected.'));
  formulas.open=!!(sl.left_formula||sl.right_formula);
  formulas.append(h('details',{},h('summary',{},'Available formula source IDs'),
    h('div',{class:'note'},conditionSourceCatalog().map(x=>x[0]).filter(id=>id!=='number').join(' · '))));
  formulas.append(h('div',{class:'r1'},mini('Left formula',formulaCtl('left','(close - open) / open * 100'))));
  if(!noR)formulas.append(h('div',{class:'r1'},mini('Right formula',formulaCtl('right','ma1 * 1.01'))));
  row.append(h('div',{class:'r1'},on,join,L),h('div',{class:'r1'},op,noR?null:R),r3,
    h('div',{class:'r1'},mini('Open group (',bracket('group_open','(')),mini('Close group )',bracket('group_close',')'))),formulas);
  return row;
}

function condBlock(ci, part, title, hint) {
  const c = S.cases[ci], list = c[part], cpath = 'cases.' + ci + '.' + part;
  const wrap = h('div', {style: 'flex:1 1 100%;display:flex;flex-direction:column;gap:6px'});
  wrap.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, title), h('span', {}, hint)));
  const grouped=conditionGroupSummary(list);
  wrap.append(h('div',{class:grouped.error?'warn':'note',role:'status'},grouped.error||('Rule order: '+grouped.expression+' · explicit groups; ungrouped joins evaluate left to right.')));
  list.forEach((_,i)=>wrap.append(condRow(cpath,list,i,c.name,part==='entry'?'Entry':'Exit')));
  wrap.append(h('button', {class: 'btn s', style: 'align-self:flex-start', on: {click: () => {
    list.push(merge(META.slot, {join: part === 'exit' ? 'OR' : 'AND'})); persist(); renderBuild(); }}}, '＋ শর্ত যোগ'));
  return wrap;
}


const MIR_SWAP = {orbh: 'orbl', orbl: 'orbh', donhi: 'donlo', donlo: 'donhi', bbup: 'bblow', bblow: 'bbup', pdh: 'pdl', pdl: 'pdh', swh: 'swl', swl: 'swh', fvgb: 'fvgs', fvgs: 'fvgb', r1: 's1', s1: 'r1', r2: 's2', s2: 'r2', r3: 's3', s3: 'r3', cprt: 'cprb', cprb: 'cprt'};
const MIR_OP = {cross_above: 'cross_below', cross_below: 'cross_above', above: 'below', below: 'above', rising: 'falling', falling: 'rising'};
const MIR_NEUTRAL = new Set(['adx', 'atr', 'volume', 'volsma', 'bbw', 'rng', 'body', 'bodyp', 'bodyatr', 'uw', 'lw', 'uwp', 'lwp', 'minsopen', 'cprw', 'orbr', 'gap', 'insb', 'nr7', 'rvol', 'number']);
function caseHasFormula(c){
  return ['entry','exit'].some(part=>(c[part]||[]).some(s=>s.left_formula||s.right_formula||String(s.l).startsWith('ref_')||String(s.r).startsWith('ref_')));
}
function mirrorCase(c) {
  if(caseHasFormula(c))throw Error('Custom formulas and secondary-index conditions must be mirrored explicitly by the user.');
  const m = JSON.parse(JSON.stringify(c));
  m.opt = c.opt === 'CE' ? 'PE' : 'CE'; m.name = c.name + ' → ' + m.opt + ' মিরর';
  const fl = s => {
    if (MIR_NEUTRAL.has(s.l)) return;
    s.op = MIR_OP[s.op] || s.op;
    if (MIR_SWAP[s.l]) s.l = MIR_SWAP[s.l];
    if (MIR_SWAP[s.r]) s.r = MIR_SWAP[s.r];
    if (s.l === 'rsi' && s.r === 'number') s.num = Math.round((100 - s.num) * 100) / 100;
    if ((s.l === 'cdir' || s.l === 'bos' || s.l === 'choch') && s.r === 'number') s.num = -s.num;
  };
  (m.entry || []).forEach(fl); (m.exit || []).forEach(fl);
  if (m.legs) m.legs.forEach(l => { l.opt = l.opt === 'CE' ? 'PE' : 'CE'; });
  return m;
}


/* ---------- Tier-1: ট্রেডের বার (Mon-Fri) ---------- */
function dowCtl() {
  const wrap = h('div', {style: 'display:flex;gap:6px;flex-wrap:wrap'});
  ['সোম', 'মঙ্গল', 'বুধ', 'বৃহ', 'শুক্র'].forEach((n, i) => {
    const cb = h('input', {type: 'checkbox'}); cb.checked = (S.general.dows || [0, 1, 2, 3, 4]).includes(i);
    cb.addEventListener('change', () => { const cur = new Set(S.general.dows || [0, 1, 2, 3, 4]); cb.checked ? cur.add(i) : cur.delete(i); S.general.dows = [...cur].sort(); persist(); });
    wrap.append(h('label', {style: 'font-size:12px;display:flex;align-items:center;gap:3px'}, cb, n));
  });
  return wrap;
}

/* ---------- Tier-2/3: টেমপ্লেট, লেগ, বাস্কেট ---------- */
const isMulti = c => !!(c.legs && c.legs.length > 1);
const JJ = x => JSON.parse(JSON.stringify(x));
function legFromCaseJS(c) {
  const st = JJ(c.strike); if (st.delta == null) st.delta = 0.25;
  const prior=Array.isArray(c.legs)&&c.legs.length===1?c.legs[0]:{};
  const exp=c.exp||prior.exp||'near';
  return {action: c.action, opt: c.opt, role: 'main', exp, ...(exp==='selected'?{expiry_date:c.expiry_date||prior.expiry_date}:{}), lots: 1, strike: st, sl: JJ(c.sl), tp: JJ(c.tp), trail: JJ(c.trail), be: JJ(c.be), tg: JJ(c.tg)};
}
function applyTemplate(ci, key) {
  const T = META.case_templates[key]; if (!T) return;
  const c = S.cases[ci];
  c.name = T.name; c.trigger = T.trigger; c.basket = JJ(T.basket); if (T.entry_time) c.entry_time = T.entry_time;
  if (T.legs.length === 1) {
    const l = T.legs[0]; c.legs = null; delete c.exp; delete c.expiry_date; c.action = l.action; c.opt = l.opt; c.strike = JJ(l.strike); c.sl = JJ(l.sl); c.tp = JJ(l.tp); c.trail = JJ(l.trail); c.be = JJ(l.be);
  } else { c.legs = JJ(T.legs); c.action = c.legs[0].action; c.opt = c.legs[0].opt; }
  persist(); renderBuild(); $('#status').textContent = '✓ টেমপ্লেট বসেছে: ' + T.name + ' — এবার Run দিন';
}
function singleLegRepresentable(l) {
  // Single leg supports exact expiry, but not a hedge role or extra leg multiplier.
  return !!l && ['near','next','selected'].includes(l.exp) && (l.exp!=='selected'||payoffDay(l.expiry_date)) && Number(l.lots)===1 && l.role==='main';
}
function backToSingle(c) {
  const l = c.legs[0];
  if (!singleLegRepresentable(l)) {
    toastMsg('একক লেগে ফেরার আগে লট ×১, মূল ভূমিকা এবং বৈধ নির্বাচিত এক্সপায়ারি দিন।');
    return false;
  }
  c.action = l.action; c.opt = l.opt; c.strike = JJ(l.strike); c.sl = JJ(l.sl); c.tp = JJ(l.tp); c.trail = JJ(l.trail); c.be = JJ(l.be); c.tg = JJ(l.tg || c.tg); c.exp=l.exp; if(l.exp==='selected')c.expiry_date=l.expiry_date;else delete c.expiry_date; c.legs = null;
  return true;
}
// Draft-only copy: preserve every selected leg field, never silently flip
// BUY/SELL, role, expiry, quantity, strike or risk settings as Add hedge does.
function copyLegInputReady(root){
  if(!root.isConnected)return false;
  const invalid=root.querySelector('input[data-gb-draft-number][aria-invalid="true"]');
  if(!invalid)return true;
  const status=$('#status');if(status)status.textContent='Finish the invalid numeric input before copying this leg.';
  invalid.focus();invalid.reportValidity();return false;
}
function finishLegCopy(message){
  const saved=persist();renderBuild();
  const status=$('#status');if(saved&&status)status.textContent=message;
}
function expiryControls(path,item,rerender) {
  const mode=selCtl(path+'.exp',[['near','কাছের'],['next','পরের'],['selected','Selected date']],rerender);
  if(!item.exp)mode.value='near';
  const controls=[F('এক্সপায়ারি',mode)];
  if(item.exp==='selected')controls.push(F('Selected expiry (YYYY-MM-DD)',txtCtl(path+'.expiry_date','YYYY-MM-DD')));
  return controls;
}
function legCard(ci, k) {
  const c = S.cases[ci], lg = c.legs[k], p = 'cases.' + ci + '.legs.' + k;
  const rb = () => renderBuild();
  const box = h('div', {class: 'ind'}, h('b', {}, 'লেগ ' + (k + 1) + ': ' + lg.action + ' ' + lg.opt + (lg.role === 'hedge' ? ' (হেজ)' : '')));
  box.append(F('Action', selCtl(p + '.action', [['BUY', 'BUY'], ['SELL', 'SELL']], rb)), F('অপশন', selCtl(p + '.opt', [['CE', 'CE'], ['PE', 'PE']], rb)),
    F('ভূমিকা', selCtl(p + '.role', [['main', 'মূল (main)'], ['hedge', 'হেজ']], rb)), ...expiryControls(p,lg,rb),
    F('লট ×', numCtl(p + '.lots', 'লেগ লট', 1)),
    F('স্ট্রাইক বাছাই', selCtl(p + '.strike.mode', [['offset', 'ATM / ITM / OTM'], ['fixed', 'Fixed strike'], ['prem', 'প্রিমিয়াম কাছাকাছি'], ['delta', 'ডেল্টা কাছাকাছি']], rb)));
  if (lg.strike.mode === 'offset') box.append(F('স্ট্রাইক', selCtl(p + '.strike.off', OFFS, null, true)));
  else if (lg.strike.mode === 'fixed') box.append(F('Fixed strike', numCtl(p + '.strike.fixed', 'Exact strike', 'any')));
  else if (lg.strike.mode === 'prem') box.append(F('প্রিমিয়াম ≈ ₹', numCtl(p + '.strike.prem', 'লেগ প্রিমিয়াম', 5)));
  else box.append(F('|ডেল্টা| ≈', numCtl(p + '.strike.delta', 'লেগ ডেল্টা', 0.05)));
  if (lg.strike.mode === 'prem' || lg.strike.mode === 'delta') {
    const range = h('input', {type:'number', min:0, max:45, step:1, value:lg.strike.search_steps ?? 45, 'aria-label':'ATM strike search steps'});
    range.addEventListener('change', () => {
      const n = Number(range.value);
      if (!range.value.trim() || !Number.isInteger(n) || n<0 || n>45) {
        range.value = lg.strike.search_steps ?? 45; return;
      }
      setp(p + '.strike.search_steps', n);
    });
    box.append(F('ATM search ± strikes', range), h('div', {class:'note'}, 'Same search range in Backtest and Paper. Paper needs complete candles for the window; its total 24-contract budget is not silently widened or truncated.'));
  }
  box.append(F('Stop Loss', selCtl(p + '.sl.mode', [['none', 'নেই'], ['pct', '%'],['pts','Points']], rb)));
  if (lg.sl.mode !== 'none') box.append(F('SL '+lg.sl.mode, numCtl(p + '.sl.val', 'লেগ SL', 1)));
  box.append(F('Target', selCtl(p + '.tp.mode', [['none', 'নেই'], ['pct', '%'],['pts','Points'],['rr','Risk reward × SL']], rb)));
  if (lg.tp.mode !== 'none') box.append(F('TP '+lg.tp.mode+(lg.action==='SELL'&&lg.tp.mode==='pct'?' (সর্বোচ্চ ৯৫)':''), numCtl(p + '.tp.val', 'লেগ TP', 1)));
  box.append(F('Trailing SL', selCtl(p + '.trail.mode', [['none', 'নেই'], ['pct', 'পিক থেকে % পিছনে'],['step','Step trailing']], rb)));
  if (lg.trail.mode === 'pct') box.append(F('দূরত্ব %', numCtl(p + '.trail.val', 'লেগ Trail %', 1)), F('শুরু লাভ ≥ %', numCtl(p + '.trail.act', 'লেগ Trail শুরু', 1)));
  if (lg.trail.mode === 'step') box.append(F('Step unit',selCtl(p+'.trail.unit',[['pct','%'],['pts','Points']],rb)),
      F('Favourable move X',numCtl(p+'.trail.trig','লেগ Trail X',1)),
      F('SL shift Y (≤ X)',numCtl(p+'.trail.move','লেগ Trail Y',1)));
  box.append(FC('Breakeven', chkCtl(p + '.be.on', rb)));
  if (lg.be.on) box.append(F('BE ট্রিগার %', numCtl(p + '.be.val', 'লেগ BE', 1)));
  box.append(...tgBlock({...lg,name:c.name+' leg '+(k+1)},p,Number(S.general.lots)*Number(lg.lots)));
  box.append(h('button',{class:'btn s',type:'button','aria-label':'Copy leg '+(k+1),on:{click:()=>{
    if(S.cases[ci]!==c||!Array.isArray(c.legs)||c.legs[k]!==lg||!copyLegInputReady(box))return;
    c.legs.splice(k+1,0,JJ(lg));
    finishLegCopy('Leg '+(k+1)+' copied to leg '+(k+2)+'. Review both legs before running.');
  }}},'Copy leg'));
  box.append(h('button', {class: 'btn d s', on: {click: () => {
    if (c.legs.length===2 && !singleLegRepresentable(c.legs[1-k])) {
      toastMsg('অবশিষ্ট লেগের পরের এক্সপায়ারি, লট বা হেজ একক-লেগে রাখা যায় না। আগে লেগের সেটিং বদলান।');
      return;
    }
    c.legs.splice(k,1);
    if (c.legs.length===1) backToSingle(c);
    persist();renderBuild();
  }}}, '🗑 লেগ মুছুন'));
  return box;
}
function payoffDay(value) {
  if (typeof value!=='string' || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value)) return false;
  const ms=Date.parse(value);
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0,10)===value;
}
function payoffPreviewMatches(r, day, expiry) {
  return !!r && r.source==='historical_dataset' && r.date===day &&
    payoffDay(day) && payoffDay(r.expiry) && r.expiry>=day &&
    (!r.base_expiry || (payoffDay(r.base_expiry)&&r.base_expiry>=day&&r.base_expiry<=r.expiry)) &&
    (!expiry || (r.base_expiry||r.expiry)===expiry) &&
    typeof r.time==='string' && /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(r.time) &&
    Array.isArray(r.legs) && r.legs.length>0 && r.legs.every(l=>l &&
      (l.act==='BUY'||l.act==='SELL') && (l.opt==='CE'||l.opt==='PE') &&
      payoffDay(l.ex) && l.ex>=r.expiry && Number.isSafeInteger(l.qty) && l.qty>0 &&
      Number.isFinite(l.premium) && l.premium>0);
}
function payoffCatalogExpiries(r, instrument) {
  if (!r || r.error || r.instrument!==instrument || !Array.isArray(r.expiries) ||
      !r.expiries.length || r.expiries.length>120 || !r.expiries.every(payoffDay) ||
      new Set(r.expiries).size!==r.expiries.length) return null;
  const dates=[...r.expiries].sort();
  return dates[0]===r.default_expiry ? dates : null;
}
async function openPayoff(ci) {
  let ov = $('#payoff_ov'); if (ov) ov.remove();
  if (!S?.cases?.length || !META?.info) return;
  if (S.general?.mapped_series) {
    toastMsg('এই mapped research series-এর জন্য যাচাইকৃত option payoff নেই।');
    return;
  }
  const info = META.info, settings = JSON.parse(JSON.stringify(S));
  ov = h('div', {id:'payoff_ov', style:'position:fixed;inset:0;z-index:60;background:#0b0f14;overflow:auto;padding:10px'});
  const cs = h('select', {'aria-label':'Payoff case'}, ...settings.cases.map((c,k)=>h('option',{value:String(k)},c.name+(c.on?'':' (disabled case)'))));
  cs.value=String(ci);
  const pd=h('input',{type:'date',value:info.spot_to||'',min:info.spot_from||'',max:info.spot_to||'','aria-label':'Historical observation date'});
  const ep=h('select', {'aria-label':'Historical expiry'});
  const box=h('div',{id:'sell_pay'}), notice=h('div',{class:'note',role:'status','aria-live':'polite'});
  const goBtn=h('button',{class:'btn p s'},'Calculate');
  let busy=false;
  const choices=()=>{
    ep.innerHTML='';
    ep.append(h('option',{value:''},'Auto — nearest eligible historical expiry'));
    const day=pd.value;
    (info.expiries||[]).filter(e=>payoffDay(day)&&payoffDay(e?.expiry)&&payoffDay(e.from)&&payoffDay(e.to)&&e.expiry>=day&&e.from<=day&&e.to>=day)
      .sort((a,b)=>a.expiry.localeCompare(b.expiry)).forEach(e=>ep.append(h('option',{value:e.expiry},e.expiry)));
    ep.value='';
    box.innerHTML='';
    notice.textContent='Historical dataset coverage only; current exchange expiry is not verified. Cases are separate hypothetical entries, not simultaneous fills. Auto respects minimum DTE.';
  };
  const go=async()=>{
    if(busy||!ov.isConnected||META.info!==info)return;
    if(!payoffDay(pd.value)){notice.textContent='Select a historical observation date';return;}
    const day=pd.value,expiry=ep.value,caseIndex=Number(cs.value);
    busy=true; [cs,pd,ep,goBtn].forEach(x=>x.disabled=true);
    box.textContent='Calculating…';
    try{
      const r=await runJob({kind:'sellprev',settings,opts:{case:caseIndex,date:day,expiry:expiry||null}},'Payoff');
      if(!ov.isConnected)return;
      if(!r||META.info!==info){box.textContent='Preview unavailable; no current or historical quote was substituted.';return;}
      if(day!==pd.value||expiry!==ep.value||caseIndex!==Number(cs.value)||!payoffPreviewMatches(r,day,expiry)){
        box.textContent='Historical preview evidence is invalid or does not match the selected case/date/expiry.';
        return;
      }
      notice.textContent='Historical '+r.date+' '+r.time+' IST · Selected expiry '+r.expiry+' · Hypothetical open-position payoff before costs; not actual fills.'+
        (r.size_mode&&r.size_mode!=='fixed'?' · '+r.size_mode+' sizing at configured starting capital: '+r.basket_units+' basket units.':
          r.size_mode==='fixed'&&settings.general.size_mode!=='fixed'?' · Single-leg preview uses configured lots, not simulated dynamic trade size.':'');
      SELLP=r; SELLW={spot:0,iv:0,day:0}; drawPayoff();
    }catch(_){if(ov.isConnected)box.textContent='Historical preview unavailable; no quote was substituted.';}
    finally{busy=false;[cs,pd,ep,goBtn].forEach(x=>x.disabled=false);}
  };
  pd.addEventListener('change',choices);
  cs.addEventListener('change',()=>{box.innerHTML='';notice.textContent='Case changed — Calculate to refresh.';});
  ep.addEventListener('change',()=>{box.innerHTML='';notice.textContent='Expiry changed — Calculate to refresh.';});
  goBtn.addEventListener('click',go);
  ov.append(h('div',{style:'display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px'},
    h('b',{},'Strategy Payoff & Risk — '+(info.name||info.inst||'')),F('Case',cs),F('Observation date',pd),F('Expiry override',ep),goBtn,
    h('button',{class:'btn d s',on:{click:()=>ov.remove()}},'✕ বন্ধ')),notice,box);
  const currentSource=h('select',{'aria-label':'Current expiry catalog'},
    h('option',{value:''},'Select current expiry source'),
    h('option',{value:'groww_public_csv'},'Groww public instrument catalog'));
  const currentExpiry=h('select',{'aria-label':'Current expiry',disabled:true},h('option',{value:''},'Unavailable'));
  const currentStatus=h('div',{class:'note'},'Current listed expiry is separate from the historical payoff scenario. Select a source to load.');
  let currentRev=0, manualExpiry='';
  let catalogStatus='';
  currentExpiry.addEventListener('change',()=>{
    manualExpiry=currentExpiry.value;
    if(manualExpiry)currentStatus.textContent=catalogStatus;
  });
  const loadCurrent=async()=>{
    const rev=++currentRev, source=currentSource.value;
    currentExpiry.innerHTML='';currentExpiry.disabled=true;
    if(!source){currentStatus.textContent='No current catalog selected.';return;}
    currentStatus.textContent='Fetching current listed expiries…';
    try{
      const r=await api('/api/payoff/current-expiries',{source,instrument:info.inst});
      if(rev!==currentRev||!ov.isConnected||META.info!==info)return;
      const dates=payoffCatalogExpiries(r,info.inst);
      if(!dates){
        currentStatus.textContent='Current catalog unavailable; no historical expiry substituted.';return;
      }
      dates.forEach(e=>currentExpiry.append(h('option',{value:e},e)));
      catalogStatus='Listed expiry from Groww public catalog · '+r.as_of_ist+' · nominal 15:30 IST cutoff; master freshness and exchange calendar not independently verified. Live premiums are not loaded. Current selection does not change historical settings.';
      currentExpiry.disabled=false;
      if(manualExpiry && !dates.includes(manualExpiry)){
        currentExpiry.prepend(h('option',{value:''},'Choose a listed expiry'));
        currentExpiry.value='';
        currentStatus.textContent='Previously selected expiry '+manualExpiry+' is no longer listed. Choose another expiry.';
        return;
      }
      currentExpiry.value=manualExpiry||r.default_expiry;
      currentStatus.textContent=catalogStatus;
    }catch(_){
      if(rev===currentRev&&ov.isConnected)currentStatus.textContent='Current catalog unavailable; no historical expiry substituted.';
    }
  };
  currentSource.addEventListener('change',()=>{manualExpiry='';try{sessionStorage.setItem('gb_payoff_catalog',currentSource.value);}catch(_){}loadCurrent();});
  currentSource.value='groww_public_csv';
  try {
    const saved=sessionStorage.getItem('gb_payoff_catalog');
    if(saved==='')currentSource.value='';
  } catch(_){}
  const currentPanel=h('div',{class:'card'},h('div',{class:'body'},h('b',{},'Current Market Expiry'),F('Catalog source',currentSource),F('Current listed expiry',currentExpiry),h('button',{class:'btn s',on:{click:loadCurrent}},'Refresh catalog'),currentStatus));
  ov.insertBefore(currentPanel,notice);
  document.body.append(ov); choices(); go(); if(currentSource.value)loadCurrent();
}

function caseCard(ci) {
  const c = S.cases[ci], p = 'cases.' + ci;
  const body = h('div', {class: 'body'});
  body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:7px;flex-wrap:wrap'},
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, JSON.parse(JSON.stringify(c))); S.cases[ci + 1].name += ' copy'; persist(); renderBuild(); $('#status').textContent = '✓ Case কপি হয়েছে (নিচে)'; }}}, '⎘ হুবহু কপি'),
    h('button', {class: 'btn s', disabled:caseHasFormula(c),title:caseHasFormula(c)?'Custom formulas and secondary rules require manual mirroring':'',on: {click: () => { S.cases.splice(ci + 1, 0, mirrorCase(c)); persist(); renderBuild(); $('#status').textContent = '✓ ' + (c.opt === 'CE' ? 'PE' : 'CE') + ' মিরর তৈরি — শর্তগুলো চোখে দেখে নিন'; }}}, '🔁 ' + (c.opt === 'CE' ? 'PE' : 'CE') + ' মিরর কপি')),
    F('Case নাম', txtCtl(p + '.name')),
    FC('চালু', chkCtl(p + '.on')),
    F('⚡ Quick Template', (() => { const sl = h('select', {}, h('option', {value: ''}, '— বেছে নিন —'), ...Object.keys(META.case_templates).map(k => h('option', {value: k}, META.case_templates[k].name))); sl.addEventListener('change', () => { if (sl.value && confirm('এই Case-এর ট্রিগার/বাস্কেট/লেগ টেমপ্লেট দিয়ে বদলাবে। চালিয়ে যাবেন?')) applyTemplate(ci, sl.value); else sl.value = ''; }); return sl; })()),
    F('এন্ট্রি ট্রিগার', selCtl(p + '.trigger', [['cond', 'ইন্ডিকেটর শর্ত'], ['time', 'নির্দিষ্ট সময়'], ['both', 'সময়ের পর + শর্ত']], () => renderBuild())),
    h('div',{style:'flex:1 1 100%;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px'},
      c.trigger==='cond' ? F('এন্ট্রি শুরু (HH:MM)',txtCtl(p+'.entry_start',S.general.win_from)) : F('এন্ট্রি শুরু (HH:MM)',txtCtl(p+'.entry_time')),
      F('এন্ট্রি শেষ (HH:MM)',txtCtl(p+'.entry_end',c.trigger==='time'?S.general.sqoff:S.general.win_to))),
    h('div',{class:'note',style:'flex:1 1 100%'},'শেষ সময় পর্যন্ত নতুন এন্ট্রি। খালি রাখলে আগের global/trigger নিয়ম। SL, Target ও Square-off চলবে।'),
    ...(isMulti(c) ? [] : [
      F('Action', selCtl(p + '.action', [['BUY', 'BUY (কেনা)'], ['SELL', 'SELL (বিক্রি)']], () => renderBuild())),
      F('অপশন', selCtl(p + '.opt', [['CE', 'CE'], ['PE', 'PE']])),
      ...expiryControls(p,c,()=>renderBuild()),
      F('স্ট্রাইক বাছাই', selCtl(p + '.strike.mode', [['offset', 'ATM / ITM / OTM'], ['fixed', 'Fixed strike'], ['prem', 'প্রিমিয়াম কাছাকাছি'], ...(S.general.chart==='prem'?[]:[['delta','ডেল্টা কাছাকাছি']])], () => renderBuild()))])
  );
  if (isMulti(c)) {
    body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'লেগ (' + c.legs.length + 'টি)'), h('span', {})));
    c.legs.forEach((lg, k) => body.append(legCard(ci, k)));
    body.append(h('div',{class:'note',style:'flex:1 1 100%'},'Copy leg duplicates the selected draft leg exactly. If left unchanged, the duplicate can increase modeled exposure; review before backtesting.'));
    body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:7px;flex-wrap:wrap'},
      h('button', {class: 'btn s', on: {click: () => { c.legs.push(Object.assign(JJ(c.legs[c.legs.length - 1]), {role: 'hedge', action: 'BUY'})); persist(); renderBuild(); }}}, 'Add hedge leg'),
      h('button', {class: 'btn s', on: {click: () => { if (confirm('শুধু প্রথম লেগ রেখে একক-লেগে ফিরবেন?') && backToSingle(c)) { persist(); renderBuild(); } }}}, '◀ একক-লেগে ফিরুন')));
    body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'বাস্কেট নিয়ম (সব লেগ একসাথে)'), h('span', {})));
    body.append(F('বাস্কেট MTM SL ₹/লট (0=বন্ধ)', numCtl(p + '.basket.mtm_sl', c.name + ' বাস্কেট SL', 100)), F('বাস্কেট MTM টার্গেট ₹/লট (0=বন্ধ)', numCtl(p + '.basket.mtm_tp', c.name + ' বাস্কেট TP', 100)),
      F('মূল লেগ SL হলে', selCtl(p + '.basket.on_leg_sl', [['none', 'কিছু নয়'], ['cost', 'বাকি মূল লেগের SL = কস্ট'], ['exit_all', 'সব লেগ স্কোয়ার-অফ']])),
      F('রি-এন্ট্রি (বার, 0=বন্ধ)', numCtl(p + '.basket.reentry', c.name + ' রি-এন্ট্রি', 1)),
      F('Re-entry mode',selCtl(p+'.basket.reentry_mode',[['asap','Next observed open'],['recost','Original entry cost']])),
      F('Basket profit lock trigger ₹/unit',numCtl(p+'.basket.lock_at',c.name+' Lock trigger',100)),
      F('Basket locked profit ₹/unit',numCtl(p+'.basket.lock_to',c.name+' Locked profit',100)),
      F('Basket trailing profit step ₹/unit',numCtl(p+'.basket.trail_step',c.name+' Profit step',100)),
      F('Basket lock increment ₹/unit',numCtl(p+'.basket.trail_lock',c.name+' Lock increment',100)),
      FC('Auto strike roll',chkCtl(p+'.basket.adjust')),
      F('Roll premium ratio',numCtl(p+'.basket.adj_ratio',c.name+' Roll ratio',0.1)),
      F('Roll net delta threshold (0=off)',numCtl(p+'.basket.adj_delta',c.name+' Roll delta',0.05)),
      F('Maximum rolls',numCtl(p+'.basket.adj_max',c.name+' Max rolls',1)),
      FC('Auto protective hedge at entry',chkCtl(p+'.basket.auto_hedge')),
      F('Hedge target premium ₹',numCtl(p+'.basket.hedge_prem',c.name+' Hedge premium',1)),
      F('Adjustment ATM search ± strikes',numCtl(p+'.basket.adjust_search_steps',c.name+' Adjustment window',1)),
      F('টাইম স্টপ (মিনিট, 0=বন্ধ)', numCtl(p + '.time_stop', c.name + ' টাইম স্টপ', 5)),
      h('div', {class: 'note', style: 'flex:1 1 100%'}, 'মাল্টি-লেগে লেগ-লেভেল SL (%/points), TP (%/points/RR), trailing (%/step), BE ও T1/T2 চলে; partial booking ও re-entry একসঙ্গে চলে; re-entry-তে নতুন entry price থেকে target ও stop আবার শুরু হয়। Auto roll: completed candle signal, next observed open, remaining whole quantity; auto hedge: entry-time same-expiry protective wing. Paper requires complete selected candidate windows within 24-contract budget; no fallback if hedge unavailable। Fixed: সাধারণ লট × লেগ লট। Compound: পূর্বের closed case P&L অনুযায়ী basket units। Risk: basket SL আবশ্যক; budget-এর মধ্যে পূর্ণ basket units, max-lots সীমা। এটি portfolio-level risk limit নয়; gap ও fees-এ loss বেশি হতে পারে। Authenticated Paper: supported intraday baskets only; broker Live remains disabled.'));
  } else {
    if (c.strike.mode === 'offset') body.append(F('স্ট্রাইক', selCtl(p + '.strike.off', OFFS, null, true)));
    else if(c.strike.mode==='fixed') body.append(F('Fixed strike',numCtl(p+'.strike.fixed',c.name+' Exact strike','any')));
    else if(c.strike.mode==='delta') body.append(F('|ডেল্টা| ≈',numCtl(p+'.strike.delta',c.name+' Delta',0.05)));
    else body.append(F('প্রিমিয়াম ≈ ₹', numCtl(p + '.strike.prem', c.name + ' প্রিমিয়াম লক্ষ্য', 10)));
    if (S.general.chart!=='prem' && ['prem','delta'].includes(c.strike.mode)) {
      const range=h('input',{type:'number',min:0,max:45,step:1,value:c.strike.search_steps??45,'aria-label':'Single leg ATM strike search steps'});
      range.addEventListener('change',()=>{const n=Number(range.value);if(!range.value.trim()||!Number.isInteger(n)||n<0||n>45){range.value=c.strike.search_steps??45;return;}setp(p+'.strike.search_steps',n);});
      body.append(F('ATM search ± strikes',range),h('div',{class:'note'},'Spot-signal Backtest and bound Paper use this window. Paper requires complete data within its shared 24-contract budget.'));
    }
    if (c.strike.mode === 'prem' && S.general.chart === 'prem') body.append(F('প্রিমিয়াম সীমা ± % (সিগন্যালের সময়)', numCtl(p + '.strike.band', c.name + ' ব্যান্ড', 5)));
    body.append(h('div',{style:'display:flex;flex-wrap:wrap;gap:7px;flex:1 1 100%'},
      h('button',{class:'btn s',type:'button','aria-label':'Copy single leg',on:{click:()=>{
        if(S.cases[ci]!==c||isMulti(c)||!copyLegInputReady(body))return;
        // Don't flatten an imported one-leg representation whose expiry,
        // role or quantity cannot be represented by this single-leg form.
        if(Array.isArray(c.legs)&&c.legs.length===1&&!singleLegRepresentable(c.legs[0])){
          toastMsg('This imported leg has special expiry, role or quantity settings. Review it in a multi-leg draft before copying.');return;
        }
        const first=legFromCaseJS(c);c.legs=[first,JJ(first)];
        finishLegCopy('Copied the current leg into a two-leg draft. Review both legs before running.');
      }}},'Copy leg (multi-leg draft)'),
      h('button',{class:'btn s',type:'button',on:{click:()=>{c.legs=[legFromCaseJS(c),Object.assign(legFromCaseJS(c),{role:'hedge',action:c.action==='SELL'?'BUY':'SELL'})];persist();renderBuild();}}},'Add hedge leg (multi-leg draft)')),
      h('div',{class:'note',style:'flex:1 1 100%'},'Copy creates an identical second modeled leg; Add hedge creates the existing opposite-action hedge. Review the draft before backtesting.'));
  }
  body.append(h('button', {class: 'btn g s', style: 'align-self:flex-start', on: {click: () => openPayoff(ci)}}, '📊 Payoff ও Greeks দেখুন'));
  body.append(condBlock(ci, 'entry', 'এন্ট্রি শর্ত', 'সিগন্যাল ক্যান্ডেল ক্লোজে, এন্ট্রি পরের বারের ওপেনে'));
  body.append(condBlock(ci, 'exit', 'এক্সিট শর্ত (ঐচ্ছিক)', 'ফাঁকা = শুধু SL/টার্গেট/স্কয়ার-অফ'));
  const pr = '(প্রিমিয়ামের উপর)';
  body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'SL / টার্গেট ' + pr), h('span', {})));
  body.append(...[
    F('Stop Loss', selCtl(p + '.sl.mode', [['none', 'নেই'], ['pct', '% '], ['pts', 'পয়েন্ট']], () => renderBuild())),
    c.sl.mode !== 'none' ? F('SL মান', numCtl(p + '.sl.val', c.name + ' SL মান', 1)) : null,
    F('Target', selCtl(p + '.tp.mode', [['none', 'নেই'], ['pct', '%'], ['pts', 'পয়েন্ট'], ['rr', 'RR (×SL)']], () => renderBuild())),
    c.tp.mode !== 'none' ? F('টার্গেট মান', numCtl(p + '.tp.val', c.name + ' টার্গেট মান', 1)) : null,
    F('Trailing SL', selCtl(p + '.trail.mode', [['none', 'নেই'], ['step', 'স্টেপ: দাম X সরলে SL Y সরবে'], ['pct', 'পিক থেকে % পিছনে']], () => renderBuild())),
    c.trail.mode === 'pct' ? F('পিক থেকে দূরত্ব %', numCtl(p + '.trail.val', c.name + ' Trail %', 1)) : null,
    c.trail.mode === 'pct' ? F('শুরু হবে লাভ ≥ % (0=সাথে সাথে)', numCtl(p + '.trail.act', c.name + ' Trail শুরু %', 1)) : null,
    c.trail.mode === 'step' ? F('একক', selCtl(p + '.trail.unit', [['pct', '% (এন্ট্রি প্রিমিয়ামের)'], ['pts', 'পয়েন্ট (₹)']], () => renderBuild())) : null,
    c.trail.mode === 'step' ? F('দাম এগোলে (X)', numCtl(p + '.trail.trig', c.name + ' Trail X', 1)) : null,
    c.trail.mode === 'step' ? F('SL সরবে (Y)', numCtl(p + '.trail.move', c.name + ' Trail Y', 1)) : null,
    c.trail.mode === 'step' ? h('div', {class: 'note', style: 'flex:1 1 100%'}, 'উদাহরণ X=10, Y=5: প্রিমিয়াম এন্ট্রি থেকে ১০ এগোলে SL ৫ ওপরে ওঠে, ২০ এগোলে ১০ ওপরে… (শুরুর SL থেকে গোনা)। Y ≤ X রাখুন। হিসাব হয় প্রতিটি বারের শেষে, SL পরের বার থেকে কার্যকর।') : null,
    FC('Breakeven (লাভ এত % হলে SL = এন্ট্রি)', chkCtl(p + '.be.on', () => renderBuild())),
    c.be.on ? F('BE ট্রিগার %', numCtl(p + '.be.val', c.name + ' BE %', 1)) : null,
    F('টাইম স্টপ (মিনিট, 0=বন্ধ)', numCtl(p + '.time_stop', c.name + ' টাইম স্টপ', 5))].filter(Boolean));
  if (!isMulti(c)) body.append(...tgBlock(c, p));
  body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px'},
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, JSON.parse(JSON.stringify(c))); S.cases[ci + 1].name += ' copy'; persist(); renderBuild(); }}}, '⎘ কপি'),
    h('button', {class: 'btn d s', on: {click: () => { if (S.cases.length > 1 || confirm('শেষ Case মুছবেন?')) { S.cases.splice(ci, 1); persist(); renderBuild(); } }}}, '🗑 মুছুন')));
  return dtl('case' + ci, ci === 0, h('summary', {}, '④ ' + c.name + ' — ' + c.action + ' ' + c.opt + (c.on ? '' : ' (বন্ধ)')), body);
}


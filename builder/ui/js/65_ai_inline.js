/* ---------- Omni-AI ইনলাইন উইজেট: স্ক্যানার স্কোর, এক্সিকিউশন-প্ল্যান, পোর্টফোলিও শিল্ড, আচরণ-স্ট্রিপ ---------- */
// Results belong to the mounted widget, never to a browser-global portfolio or scanner cache.
const inlineAISymbol=value=>typeof value==='string'&&/^\^?[A-Z0-9][A-Z0-9&._-]{0,31}$/.test(value);
function inlineAIButton(host,out,initial,retry,args,receive) {
  const go=h('button',{class:'btn p',on:{click:async()=>{
    if(go.disabled||!host.isConnected)return;
    go.disabled=true;go.textContent='গণনা চলছে…';out.setAttribute('aria-busy','true');
    out.replaceChildren(h('div',{class:'note'},'বিশ্লেষণ চলছে…'));
    let result;
    try{
      const data=await api('/api/ai/analyze',args);
      result=data&&typeof data==='object'&&!Array.isArray(data)?data:{error:'বিশ্লেষণ অনুপলব্ধ'};
      if(result.error)result={error:'বিশ্লেষণ অনুপলব্ধ। যাচাই করা ডেটা আছে কি না দেখুন।'};
    }catch(_){result={error:'বিশ্লেষণ অনুপলব্ধ। আবার চেষ্টা করুন।'};}
    if(!host.isConnected)return;
    go.disabled=false;go.textContent=retry;out.removeAttribute('aria-busy');receive(result);
  }}},initial);
  return go;
}
function chartResearchEvidence(d,now=Date.now()){
  if(!d||!inlineAISymbol(d.sym)||d.demo!==false||!['yahoo_local','index_db'].includes(d.source)||
     !Array.isArray(d.candles)||d.candles.length>1000||!Number.isFinite(now))return null;
  // The daily endpoint does not assert finality for today's row. Use prior IST session dates only.
  const currentDay=new Date(now+19800000).toISOString().slice(0,10);
  const day=t=>new Date(Math.floor(t/86400)*86400000).toISOString().slice(0,10);
  let last=-1,priorDay='',closed=0;
  for(let i=0;i<d.candles.length;i++){
    const c=d.candles[i];
    if(!c||!Number.isSafeInteger(c.t)||c.t<0||c.t>4102444800||
       ![c.o,c.h,c.l,c.c].every(x=>Number.isFinite(x)&&x>0)||
       c.h<Math.max(c.o,c.c)||c.l>Math.min(c.o,c.c))return null;
    const session=day(c.t);
    if(session<=priorDay||session>currentDay)return null;
    priorDay=session;
    if(session<currentDay){last=i;closed++;}
  }
  if(last<1||priorDay!==d.asof)return null;
  const cur=d.candles[last],prev=d.candles[last-1];
  const chg=100*(cur.c/prev.c-1),range=100*((cur.h-cur.l)/prev.c);
  if(!Number.isFinite(chg)||!Number.isFinite(range))return null;
  const ind=(k,min,max)=>{
    const a=d.ind?.[k],value=Array.isArray(a)&&a.length===d.candles.length?a[last]:null;
    return Number.isFinite(value)&&value>=min&&value<=max?value:null;
  };
  return {symbol:d.sym,asof:day(cur.t),source:d.source,closed,close:cur.c,chg,range,
    rsi:ind('rsi',0,100),ema20:ind('ema20',Number.MIN_VALUE,Number.MAX_VALUE),
    currentExcluded:last!==d.candles.length-1};
}
function aiChartResearch(data,active) {
  const section=h('section',{class:'card','aria-label':'Market X-Ray chart research'});
  const e=chartResearchEvidence(data);
  if(!e){section.append(h('p',{class:'note'},'Market X-Ray: দুইটি যাচাই করা বন্ধ সেশন না থাকায় বিশ্লেষণ অনুপলব্ধ।'));return section;}
  const n=v=>v===null?'অনুপলব্ধ':fmtN(v);
  const details=h('details',{class:'xr'},h('summary',{},'Market X-Ray · '+e.symbol+' · '+e.asof),
    xrayTable({'Source':e.source,'Completed prior sessions':e.closed,'Close':e.close,'Close change (%)':e.chg,
      'Session range / prior close (%)':e.range,'RSI 14':n(e.rsi),'EMA 20':n(e.ema20)}),
    h('p',{class:'note'},'ঐতিহাসিক দৈনিক ডেটা, লাইভ নয়।'+(e.currentExcluded?' আজকের বার বাদ দেওয়া হয়েছে।':'')+
      ' ছবি বা অর্ডার পাঠানো হয় না।'));
  section.append(details,h('button',{class:'btn',on:{click:()=>{
    if(!section.isConnected||!active())return;
    openOmniAI(e.symbol+' এর '+e.asof+' পর্যন্ত দৈনিক চার্ট ব্যাখ্যা করো। উৎস '+e.source+
      '; শেষ ক্লোজ '+e.close+', আগের ক্লোজ থেকে '+e.chg.toFixed(2)+'%। RSI 14 '+n(e.rsi)+
      ', EMA 20 '+n(e.ema20)+'। প্রমাণের সীমা, বিকল্প ব্যাখ্যা ও কোন পর্যবেক্ষণে ধারণা বদলাবে বলো। লাইভ সংকেত বা অর্ডার নয়।');
  }}},'GB AI-তে খসড়া খুলুন'));
  return section;
}
function aiDemoBox(msg) { return h('div', {class: 'obanner dn'}, h('b', {}, 'ডেমো ডেটা — বিশ্লেষণ স্থগিত'), h('p', {}, msg || ''), h('button', {class: 'btn', on: {click: () => showTab('data')}}, 'Data Manager খুলুন')); }
function aiScanCard(syms) {
  const box=h('div',{class:'card',style:'padding:10px'}),out=h('div',{role:'status'});
  const symbols=[...new Set((Array.isArray(syms)?syms:[]).filter(inlineAISymbol))].slice(0,60);
  const allowed=new Set(symbols);
  let result=null;
  const draw = () => {
    out.innerHTML = ''; const r = result; if (!r) return;
    if (r.error) { out.append(h('div', {class: 'note'}, 'ত্রুটি: ' + r.error)); return; }
    if (r.demo_blocked) { out.append(aiDemoBox(r.message)); return; }
    const rows=(Array.isArray(r.rows)?r.rows:[]).filter(x=>x&&allowed.has(x.sym)).slice(0,40);
    if(!rows.length){out.append(h('div',{class:'note'},'নির্বাচিত স্টকের যাচাই করা ফল পাওয়া যায়নি।'));return;}
    out.append(h('div', {class: 'note'}, 'রেজিম: ' + ((r.regime || {}).regime || '—') + ' · স্কোর ০–১০০ (সেক্টর-সাপেক্ষ র‍্যাংকিং; ভবিষ্যৎ রিটার্নের পূর্বাভাস নয়)'),
      h('div', {class: 'scroll'}, h('table', {}, h('thead', {}, h('tr', {}, ['স্টক', 'সুইং স্কোর', 'দীর্ঘমেয়াদি স্কোর', 'রেজিম', ''].map(x => h('th', {}, x)))),
        h('tbody', {}, rows.map(x => h('tr', {}, h('td', {}, h('b', {}, x.sym), h('small', {}, x.sector)), h('td', {class: 'num'}, fmtN(x.swing_score)), h('td', {class: 'num'}, fmtN(x.longterm_score)), h('td', {}, x.regime),
          h('td', {}, h('button', {class: 'btn', on: {click: () => { SK.sym = x.sym; openOmniAI(x.sym + ' সুইং প্ল্যান'); }}}, 'AI Quant Plan'))))))));
  };
  const go=inlineAIButton(box,out,'কোয়ান্ট স্কোর চালান','কোয়ান্ট স্কোর হালনাগাদ',
    {kind:'scan',symbols},r=>{result=r;draw();});
  if(!symbols.length){go.disabled=true;out.append(h('div',{class:'note'},'স্ক্যানের জন্য কোনো স্টক নেই।'));}
  box.append(h('div', {class: 'frow'}, h('b', {}, 'Quant স্কোর (সুইং / দীর্ঘমেয়াদি)'), go), out); draw();
  return box;
}
function aiPlanWidget(sym) {
  const box = h('div', {class: 'card', style: 'padding:10px;margin-top:10px'}), out = h('div',{role:'status'});
  let result=null,horizon='swing';
  if(!inlineAISymbol(sym)){box.append(h('div',{class:'note'},'স্টকের পরিচয় অনুপলব্ধ।'));return box;}
  const draw = () => {
    out.innerHTML = ''; const r=result; if (!r) return;
    if (r.demo_blocked) { out.append(aiDemoBox(r.message)); return; }
    if (!r.ok) { out.append(h('div', {class: 'note'}, r.error || 'বিশ্লেষণ অনুপলব্ধ')); return; }
    const src=r.provenance||{};
    out.append(h('div',{class:'note'},'Source: '+(src.source||'unverified')+' · As of: '+(src.asof||'unknown')+' · Daily bars: '+(src.daily_bars??'—')+' · Benchmark: '+(src.benchmark_asof||'unknown')+' · Fundamentals: '+(src.fundamentals_available?'Available':'Not available')+' · Ranked: '+(src.ranked_symbols??'—')+'/'+(src.requested_symbols??'—')+' · Not live'));
    const hz = horizon, p = (r.plans || {})[hz];
    out.append(tabs([['swing', 'সুইং'], ['longterm', 'দীর্ঘমেয়াদি']], hz, k => { horizon = k; draw(); }));
    if (!p || !p.ok) { out.append(h('div', {class: 'note'}, (p && p.error) || 'এই সময়সীমার প্ল্যান তৈরি হয়নি।')); return; }
    const m = {BUY_NOW: ['এন্ট্রি-যোগ্য', 'up'], BUY_ON_BREAKOUT: ['ব্রেকআউটে এন্ট্রি', 'warn'], BUY_ON_PULLBACK: ['পুলব্যাকে এন্ট্রি', 'warn'], WAIT_BETTER_PRICE: ['ভালো দামের অপেক্ষা', 'warn'], AVOID: ['এড়িয়ে চলুন', 'dn']}[p.verdict] || [p.verdict, 'neu'];
    out.append(h('div', {class: 'ohead'}, h('span', {class: 'vpill ' + m[1]}, m[0]), h('span', {class: 'olens'}, 'রেজিম ' + (((r.regime || {}).regime) || '—'))), planGrid({
      entry: p.entry, sl: p.sl, t1: p.t1, t2: p.t2, tg: p.tg != null ? p.tg : p.tg_ref, tg_rule: p.tg_rule, be_trigger: (p.breakeven || {}).trigger, be_rule: (p.breakeven || {}).rule, trail_rule: (p.trail || {}).rule, trail_level: (p.trail || {}).trail_sl,
      time_stop: p.time_stop_rule, hold_conditions: p.hold_conditions, exit_triggers: p.exit_triggers, qty: (p.sizing || {}).qty, risk_amount: (p.sizing || {}).risk_amount, rr_t1: p.rr_t1, rr_t2: p.rr_t2, notes: p.notes, disclaimer: p.disclaimer}));
  };
  const go=inlineAIButton(box,out,'AI এক্সিকিউশন-প্ল্যান','প্ল্যান হালনাগাদ',
    {kind:'equity',symbol:sym,horizon:'both'},r=>{
      result=r.ok===true&&r.symbol!==sym?{error:'স্টকের পরিচয় মেলেনি।'}:r;draw();
    });
  box.append(h('div', {class: 'frow'}, h('b', {}, sym + ' — এক্সিকিউশন-প্ল্যান'), go, h('button', {class: 'btn', on: {click: () => openOmniAI(sym + ' এর প্ল্যান ব্যাখ্যা করো')}}, 'GB AI')), out); draw();
  return box;
}
function aiPortShield() {
  const box = h('div', {class: 'card', style: 'padding:10px;margin-top:10px'}), out = h('div',{role:'status'});
  let result=null;
  const draw = () => {
    out.innerHTML = ''; const r=result; if (!r) return;
    if (r.error) { out.append(h('div', {class: 'note'}, 'ত্রুটি: ' + r.error)); return; }
    if (r.demo_blocked) { out.append(aiDemoBox(r.message)); return; }
    if (r.empty) { out.append(h('div', {class: 'note'}, r.message)); return; }
    const c = r.concentration || {}, ha = r.holdings_action || {}, kv = (k, v) => h('div', {class: 'pcell'}, h('small', {}, k), h('b', {}, v == null ? '—' : v));
    out.append(h('div', {class: 'plangrid'}, kv('বৃহত্তম স্টক', c.top_stock ? c.top_stock + ' · ' + c.top_stock_pct + '%' : null), kv('বৃহত্তম সেক্টর', c.top_sector ? c.top_sector + ' · ' + c.top_sector_pct + '%' : null), kv('পোর্টফোলিও বিটা', (r.stress || {}).portfolio_beta), kv('SL/টার্গেট অনুপস্থিত', (ha.missing_levels || []).length), kv('নিষ্ক্রিয় মূলধন', (ha.dead_capital || []).length)));
    const rows = (ha.rows || []).filter(x => x.action);
    if (rows.length) out.append(h('div', {class: 'scroll'}, h('table', {}, h('thead', {}, h('tr', {}, ['স্টক', 'সিদ্ধান্ত', 'কারণ'].map(x => h('th', {}, x)))), h('tbody', {}, rows.map(x => h('tr', {}, h('td', {}, h('b', {}, x.sym)), h('td', {}, x.action), h('td', {}, x.reason || '')))))));
    out.append(h('details', {class: 'xr'}, h('summary', {}, 'Quant X-Ray'), xrayTable({risk: r.risk, tail_correlation: r.tail_correlation, stress: r.stress, rebalance: r.rebalance})));
  };
  const go=inlineAIButton(box,out,'AI Portfolio Shield চালান','যাচাই হালনাগাদ',
    {kind:'portfolio'},r=>{result=r;draw();});
  box.append(h('div', {class: 'frow'}, h('b', {}, 'AI Portfolio Shield'), go, h('button', {class: 'btn', on: {click: () => openOmniAI('আমার পোর্টফোলিওর ঝুঁকি যাচাই করো')}}, 'GB AI')), out); draw();
  return box;
}
function aiPsychStrip() {
  const box = h('div', {class: 'card', style: 'padding:8px 12px;margin:8px 0'}, h('small', {class: 'note'}, 'আচরণগত যাচাই লোড হচ্ছে…'));
  api('/api/ai/psychology', {}).then(r => {
    if(!box.isConnected)return;
    box.innerHTML = '';
    if (!r||r.error) { box.append(h('small', {class: 'note'}, 'আচরণগত যাচাই অনুপলব্ধ')); return; }
    const flags = Object.keys(r.detectors || {}).filter(k => r.detectors[k].status === 'flag'), nm = {disposition: 'ডিসপোজিশন ইফেক্ট', revenge: 'রিভেঞ্জ-ট্রেডিং', ruin: 'ঝুঁকি-সীমা', hero_zero: 'হিরো-জিরো', hopping: 'স্ট্র্যাটেজি-হপিং'};
    if (r.status !== 'ok') { box.append(h('div', {class: 'frow'}, h('b', {}, 'আচরণগত স্কোর'), h('span', {class: 'note', style: 'margin:0'}, (r.coaching || [])[0] || 'পর্যাপ্ত ডেটা নেই'))); return; }
    const cls = r.cooldown_active ? 'dn' : flags.length ? 'warn' : 'up';
    box.append(h('div', {class: 'frow'}, h('span', {class: 'vpill ' + cls}, 'আচরণগত স্কোর ' + Math.round(r.behavioral_score) + '/১০০'), h('span', {class: 'note', style: 'margin:0;flex:1'}, (r.cooldown_active ? 'কুলডাউন সক্রিয়। ' : '') + (flags.length ? 'শনাক্ত: ' + flags.map(k => nm[k] || k).join(', ') + '। ' : 'কোনো ফ্ল্যাগ নেই। ') + (r.coaching || [])[0]),
      h('button', {class: 'btn', on: {click: () => openOmniAI('আমার ট্রেডিং-আচরণ যাচাই করো')}}, 'বিস্তারিত')));
  }).catch(_ => { if(!box.isConnected)return; box.innerHTML = ''; box.append(h('small', {class: 'note'}, 'আচরণগত যাচাই অনুপলব্ধ')); });
  return box;
}

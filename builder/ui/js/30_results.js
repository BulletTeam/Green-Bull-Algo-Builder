/* ---------- রেজাল্ট ---------- */
const inr = x => (x < 0 ? '−' : '') + '₹' + Math.abs(Math.round(x)).toLocaleString('en-IN');
const cls = x => x > 0 ? 'pos' : (x < 0 ? 'neg' : '');
const f1 = x => (x == null ? '–' : Number(x).toFixed(1)), f2 = x => (x == null ? '–' : Number(x).toFixed(2));
// Preserve the numerical fields for legacy result consumers, but never display
// a capped sentinel or empty sample as an observed ratio.
const statsRatio = (r, kind) => {
  const state=kind==='pf'?r.profit_factor_state:r.payoff_ratio_state;
  if(state==='unbounded')return '∞ (no losses)';
  if(state==='capped')return '99+ (display cap)';
  if(['undefined','no_trades','unavailable'].includes(state))return '–';
  if(!state&&r.n===0)return '–';
  return f2(r[kind]);
};
const statsSample = (values, count) => count>0?values.map(v=>Number.isFinite(v)?v.toFixed(1)+'%':'–'):values.map(()=> '–');
const ddPeakLabel=I=>I.peak_at_initial_capital?'Initial capital':I.peak_date||'–';
const ddRecoveryLabel=I=>I.state==='no_drawdown'?'No drawdown':I.recovered?(I.rec_date||'Recovered'):'Not yet recovered';
const tbl = (head, rows, mh) => h('div', {class: 'scroll', style: 'max-height:' + (mh || 'none'), html: '<table><tr>' + head.map(x => '<th>' + x + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</table>'});
const legTxt = t => (t.legs && !t.basket) ? t.legs.map(l => l.why.replace('Target', 'TP') + '×' + l.q).join('→') : t.reason;
const liqNum = v => Number.isFinite(v) ? Number(v).toLocaleString('en-IN') : '–';
const liqText = l => !l ? 'Unknown' : (l.state === 'zero_volume' ? 'Zero volume' : l.state === 'volume_observed_depth_unknown' ? 'Depth unknown' : l.state === 'basket_depth_unknown' ? 'Check each leg' : 'Unknown');
const liqLots = t => liqNum(t.lots) + ' × ' + liqNum(t.lot_size) + (t.liquidity?.lot_status === 'mismatch' ? ' (mismatch)' : t.liquidity?.lot_status === 'unknown' ? ' (unverified)' : '');
const liqVol = l => liqNum(l?.volume) + (l?.candle_time && /^\d{2}:\d{2}$/.test(l.candle_time) ? ' @ ' + l.candle_time : '');
// Reporting only. Count a trade once, not once per leg or partial exit.
function tradeEntryVolumeState(t) {
  const isBasket=t.basket || t.liquidity?.state==='basket_depth_unknown';
  const entries=isBasket?(Array.isArray(t.legs)?t.legs.map(l=>l.liquidity):[]):[t.liquidity];
  const states=entries.map(l=>{
    if (!l || !Number.isSafeInteger(l.volume) || l.volume<0) return 'unknown';
    if (l.state==='zero_volume' && l.volume===0) return 'zero';
    if (l.state==='volume_observed_depth_unknown' && l.volume>0) return 'observed';
    return 'unknown';
  });
  if(states.includes('zero')) return 'zero';
  if(states.length && states.every(s=>s==='observed')) return 'observed';
  return 'unknown';
}
function tradeLiquidityCounts(trades) {
  const result={total:trades.length,observed:0,zero:0,unknown:0};
  for(const t of trades) result[tradeEntryVolumeState(t)]++;
  return result;
}
function renderTradeLiquiditySummary(trades,scope='All trade dates') {
  const c=tradeLiquidityCounts(trades);
  const metric=(label,value)=>h('div',{class:'kpi'},h('small',{},label),h('b',{},liqNum(value)));
  return h('section',{'aria-label':'Entry liquidity summary'},
    h('div',{class:'note'},scope+' · Entry liquidity evidence (report only)'),
    h('div',{class:'kpis'},metric('Total trades',c.total),metric('Liquidity activity observed',c.observed),
      metric('Zero traded volume',c.zero),metric('Liquidity data unknown',c.unknown)),
    h('div',{class:'note'},'Positive previous completed-minute option volume is evidence of trading activity, not sufficient executable depth. For baskets: all entry legs must have positive volume; any zero-volume leg counts as zero; otherwise missing evidence counts as unknown. No trades removed; quantity, P&L and strategy rules unchanged.'));
}
const tradeEntryVolumeLabel=t=>({observed:'Volume observed · depth unknown',zero:'Zero volume',unknown:'Unknown'})[tradeEntryVolumeState(t)];
const liqDetailRows = t => {
  const row = (contract, expiry, kind, time, price, lots, size, qty, l) => [
    contract, expiry, kind, time, liqNum(price), liqNum(lots), liqNum(size),
    liqNum(l?.contract_lot_size), liqNum(qty), liqVol(l), liqNum(l?.oi), liqText(l),
    liqNum(l?.estimated_entry_slippage)];
  const rows=[];
  if (t.basket && Array.isArray(t.legs)) {
    for (const l of t.legs) {
      const name=l.act+' '+l.opt+' '+l.strike;
      rows.push(row(name,l.expiry,'Entry',l.in,l.entry,l.lots,l.lot_size,l.qty,l.liquidity));
      if(Array.isArray(l.exit_details)&&l.exit_details.length){
        for(const e of l.exit_details) rows.push(row(name,l.expiry,e.kind==='mark'?'MTM (not exit)':e.why||'Exit',e.time,e.price,e.lots,l.lot_size,e.quantity,e.liquidity));
      } else rows.push(row(name,l.expiry,l.exit_is_mark?'MTM (not exit)':'Exit',l.out,l.exit,l.lots,l.lot_size,l.qty,l.exit_liquidity));
    }
  } else {
    rows.push(row(t.side,t.expiry,'Entry',t.in,t.entry,t.lots,t.lot_size,t.qty,t.liquidity));
    const exits=Array.isArray(t.exit_details)?t.exit_details:[];
    if(exits.length) {
      for(const e of exits) rows.push(row(t.side,t.expiry,e.kind==='mark'?'MTM (not exit)':'Exit',e.time,e.price,e.lots,t.lot_size,e.quantity,e.liquidity));
    } else {
      // Old result: do not attribute entry volume to exit or invent exit quantity.
      rows.push(row(t.side,t.expiry,t.open?'MTM (not exit)':'Exit',t.out,t.exit,null,t.lot_size,null,null));
    }
  }
  return rows;
};
function tradeLiquidityDetails(t) {
  const head=['Contract','Expiry','Event','Time','Premium ₹','Lots','Model lot','Stored lot','Qty','Prev volume','OI','Liquidity','Modeled slip ₹'];
  const table=h('table',{},h('thead',{},h('tr',{},head.map(x=>h('th',{},x)))),
    h('tbody',{},liqDetailRows(t).map(row=>h('tr',{},row.map(x=>h('td',{},String(x??'–')))))));
  return h('div',{class:'scroll',style:'max-width:100%;margin:8px 0'},table);
}
const csvVal = (c, v) => v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v);
const pn = (v, d) => '<span class="' + cls(v) + '">' + (d ? v.toFixed(d) : inr(v)) + '</span>';
function grpTable(root, title, arr, note) {
  if (!arr || !arr.length) return;
  root.append(h('h3', {}, title));
  root.append(tbl(['', 'ট্রেড', 'Win%', 'নেট ₹', 'PF', 'গড় ₹', 'RR', 'DD ₹'],
    arr.map(r => [r.k, r.n, r.win.toFixed(0) + '%', pn(r.net), statsRatio(r,'pf'), pn(r.exp), statsRatio(r,'rr'), inr(r.dd)])));
  if (note) root.append(h('div', {class: 'note'}, note));
}
function backtestReportDocument(result) {
  const r=result?.report;
  if(r?.schema_version!==1 || !/^[a-f0-9]{64}$/.test(r.settings_sha256||'') ||
    !/^[a-f0-9]{64}$/.test(r.archive?.dataset_sha256||'')) return null;
  return {receipt:r,stats:result.stats,analytics:result.an??null,
    equity:result.equity??[],trades:result.trades??[]};
}

function backtestReportCard(result) {
  const p=backtestReportDocument(result);
  if(!p) return h('div',{class:'note'},'এই পুরোনো ফলের রান-রিপোর্ট নেই। নতুন ব্যাকটেস্ট চালালে সেটিং ও ডেটার পরিচয় পাওয়া যাবে।');
  const {receipt:r}=p, a=r.archive, c=a.coverage;
  const status={observed:'বার পাওয়া গেছে',archive_missing:'অপশন আর্কাইভ নেই',
    no_option_rows:'এই সময়ে অপশন বার নেই',not_requested:'অপশন লোড করা হয়নি'};
  const save=()=>{
    const blob=new Blob([JSON.stringify(p,null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob);
    const link=h('a',{href:url,download:'gb-backtest-'+r.settings_sha256.slice(0,12)+'.json'});
    try { document.body.append(link);link.click(); } finally { link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000); }
  };
  return h('section',{class:'card','data-result-panel':'ov','aria-label':'Backtest report'},
    h('h3',{},'ব্যাকটেস্ট রিপোর্ট'),
    h('p',{},'ডেটা: '+(a.instrument||'নাম অনুপলব্ধ')+' · '+a.base_minutes+' মিনিট · '+
      (c?((c.observed_from||'–')+' → '+(c.observed_to||'–')+' · '+(status[c.options]||'অপশন কভারেজ অজানা')):'লোড করা দিনের কভারেজ অজানা')),
    h('p', {class:'note'},'রিপোর্টে ব্যবহৃত সেটিং ও ডেটার SHA-256 আছে। ক্যান্ডেল ফাইল এতে নেই। সম্পূর্ণ এক্সচেঞ্জ কভারেজ বা আসল অর্ডার ফিল যাচাই করা হয়নি।'),
    h('button',{type:'button',class:'btn s',on:{click:save}},'⬇ রান রিপোর্ট JSON'));
}

function historicalBasketMarkers(leg,bars) {
  const exact=new Set(bars.map(b=>b.time));
  const pts=[{minute:leg.entry_minute,label:'Entry',kind:'entry'}];
  if(Array.isArray(leg.exit_details)&&leg.exit_details.length) {
    for(const event of leg.exit_details) pts.push({minute:event.minute,
      label:event.kind==='mark'?'Mark (not exit)':event.why||'Exit',kind:event.kind==='mark'?'mark':'exit'});
  } else {
    pts.push({minute:leg.exit_minute,label:leg.exit_is_mark?'Mark (not exit)':'Exit',
      kind:leg.exit_is_mark?'mark':'exit'});
  }
  return pts.filter(p=>Number.isSafeInteger(p.minute)&&exact.has(p.minute*60)).map(p=>({
    time:p.minute*60,text:p.label,position:p.kind==='entry'?'belowBar':'aboveBar',
    shape:p.kind==='entry'?'arrowUp':p.kind==='exit'?'arrowDown':'circle',
    color:p.kind==='entry'?'#26c281':p.kind==='exit'?'#ff5d5d':'#f5c542'}));
}

async function openBacktestResultChart(result,index) {
  if(LAST!==result || !Number.isSafeInteger(index) || index<0 || index>=result.trades.length) return;
  const trade=result.trades[index], report=backtestReportDocument(result);
  if(!trade.basket || !report || !Array.isArray(trade.legs)||!trade.legs.length) return openChart(index);
  const dialog=h('dialog', {style:'width:min(92vw,820px);max-height:85vh;color:inherit;background:#131922'},
    h('h3',{},'বাস্কেট লেগ রিপ্লে · '+trade.date),
    h('p',{class:'note'},'মার্কার শুধু রেকর্ড করা সময়ের ক্যান্ডেলে দেখায়। ফাঁকা ক্যান্ডেল বা MTM-কে এক্সিট ধরা হয় না।'));
  const legSelect=h('select',{'aria-label':'Replay basket leg'},trade.legs.map((l,i)=>h('option',{value:i},
    [l.act,l.opt,l.strike,l.expiry,l.in].join(' · '))));
  const status=h('div',{class:'note',role:'status'}),area=h('div',{style:'height:300px;min-width:0'});
  dialog.append(legSelect,status,area,h('button',{type:'button',class:'btn s',on:{click:()=>dialog.close()}},'বন্ধ'));
  let chart=null, seq=0;
  const draw=async()=>{
    const request=++seq, l=trade.legs[Number(legSelect.value)];
    if(chart){chart.destroy();chart=null;}
    status.textContent='ক্যান্ডেল লোড হচ্ছে…';
    try {
      const data=await api('/api/chart',{settings:report.receipt.settings,date:trade.date,case:trade.case,
        side:[l.act,l.opt,l.strike].join(' '),expiry:l.expiry,in:l.in,out:l.out,entry:l.entry,exit:l.exit});
      if(request!==seq||!dialog.open || LAST!==result) return;
      const bars=(data?.prem||[]).map(b=>({time:b.t,open:b.o,high:b.h,low:b.l,close:b.c})).filter(okBar);
      if(data?.error||!bars.length) { status.textContent='এই লেগের ক্যান্ডেল পাওয়া যায়নি।';return; }
      const marks=historicalBasketMarkers(l,bars);
      chart=makeChartWrap(area,false);
      chart.setData(bars);chart.setMarkers(marks);
      status.textContent=marks.length?marks.map(m=>m.text).join(' · '):'রেকর্ড করা মার্কারের সময়ের ক্যান্ডেল নেই।';
    } catch(error) {if(request===seq&&dialog.open)status.textContent='লেগের ক্যান্ডেল লোড করা যায়নি।';}
  };
  legSelect.addEventListener('change',draw);
  dialog.addEventListener('close',()=>{seq++;if(chart) chart.destroy();dialog.remove();},{once:true});
  document.body.append(dialog);dialog.showModal();await draw();
}

function renderResults(res) {
  renderResultContent(res);
  try { tabifyResults(); } catch (e) { console.error(e); }
}

function renderResultContent(res) {
  LAST = res;
  const root = $('#t-res'); root.innerHTML = '';
  const A = res.stats.all, T = res.stats.train, E = res.stats.test, M = res.meta, N = res.an || {};
  root.append(backtestReportCard(res));
  if (!A.n) {
    root.append(h('div', {class: 'warn'}, 'কোনো ট্রেড হয়নি। শর্ত কড়া হতে পারে, বা সময়সীমা/ডেটা মেলেনি। ' + JSON.stringify(M.skipped)));
    return;
  }
  const kp = (l, v, c) => h('div', {class: 'kpi ' + (c === 'neg' ? 'bad' : c === 'pos' ? 'good' : '')}, h('small', {}, l), h('b', {class: c || ''}, v));
  root.append(h('div', {class: 'note', style: 'margin-top:0'}, 'ফাইনাল ফল: পুরো ডেটা ' + M.from + ' → ' + M.to + ' (' + M.days + ' দিন), একবারে চালানো।'));
  (M.warn || []).forEach(w => root.append(h('div', {class: 'warn'}, '⚠ ' + w)));
  const sn = h('input', {type: 'text', placeholder: 'নাম (যেমন: BB Breakout v3)'}), sno = h('input', {type: 'text', placeholder: 'নোট (ঐচ্ছিক)'});
  root.append(h('details', {class: 'card'}, h('summary', {}, '💾 এই স্ট্র্যাটেজি সেভ করুন'), h('div', {class: 'body'}, F('নাম', sn), F('নোট', sno),
    h('button', {class: 'btn p', style: 'align-self:flex-end', on: {click: () => saveStrategy(sn.value, sno.value)}}, 'সেভ'),
    h('div', {class: 'note', style: 'flex:1 1 100%'}, 'সব সেটিং আর এই ফলাফলের সারাংশ সেভ হবে। পরে "প্রিসেট" ট্যাব থেকে লোড করবেন।'))));
  const hero = h('div', {class: 'kpi hero ' + (A.net >= 0 ? 'up' : 'dn')}, h('small', {}, 'নেট P&L'), h('b', {class: cls(A.net)}, inr(A.net)),
    h('div', {class: 'hsub'}, [['ট্রেড', A.n], ['Win', A.win.toFixed(1) + '%'], ['PF', statsRatio(A,'pf')], ['Max DD', A.dd_pct.toFixed(1) + '%']].map(([k, v]) => h('span', {}, k + ' ', h('i', {}, String(v))))));
  root.append(h('div', {class: 'kpis'},
    hero, kp('Profit Factor', statsRatio(A,'pf')),
    kp('Win %', A.win.toFixed(1) + '%'), kp('ট্রেড', A.n),
    ...(Number.isInteger(A.flat)?[kp('Win / Loss / Flat', A.wins+' / '+A.losses+' / '+A.flat)]:[]),
    kp('Max Drawdown', inr(A.dd) + ' (' + A.dd_pct.toFixed(1) + '%)', 'neg'), kp('RR (গড় লাভ ÷ গড় লস)', statsRatio(A,'rr')),
    kp('গড় ট্রেড (Expectancy)', inr(A.exp), cls(A.exp)), kp('Recovery (নেট ÷ DD)', f2(A.rec)),
    kp('লাভজনক মাস', A.pm.toFixed(0) + '% (' + A.nm + ' মাসে)'), kp('মোট খরচ', inr(A.costs))));
  if (A.n < 100) root.append(h('div', {class: 'warn'}, 'ট্রেড মাত্র ' + A.n + 'টি। ১০০-র কম ট্রেডের ফলে ভরসা কম, ভাগ্যের প্রভাব বেশি থাকে।'));
  else if (A.pm < 50 && A.net > 0) root.append(h('div', {class: 'warn'}, 'নেট লাভ আছে, কিন্তু অর্ধেকের কম মাস লাভে। লাভ হয়তো কয়েকটা বড় ট্রেডের ওপর নির্ভর করছে।'));
  root.append(h('h3', {}, 'ইকুইটি কার্ভ'));
  root.append(h('canvas', {id: 'eq'}));
  root.append(h('h3', {}, 'ড্রডাউন কার্ভ'));
  root.append(h('div',{class:'note'},'Cumulative trade-list P&L drawdown, starting at initial capital. Not an intraday mark-to-market drawdown; concurrent basket positions and within-trade movements can differ.'));
  root.append(h('canvas', {id: 'ddc'}));
  const row = (n, v) => [n, v];
  root.append(h('h3', {}, 'পুরো পরিসংখ্যান'));
  root.append(tbl(['মেট্রিক', 'মান'], [
    row('মোট ট্রেড / দিনে গড়', A.n + ' / ' + f2((N.days || {}).tpd)),
    row('Gross P&L (খরচের আগে)', pn(A.gross)), row('মোট খরচ', inr(A.costs)), row('নেট P&L', pn(A.net)),
    row('Profit Factor', statsRatio(A,'pf')), row('Win %', A.win.toFixed(1) + '%'),
    row('গড় লাভ', A.wins===0?'–':inr(A.avg_w)), row('গড় লস', A.losses===0?'–':inr(A.avg_l)), row('RR (লাভ ÷ লস)', statsRatio(A,'rr')),
    row('গড় R (SL ঝুঁকির গুণিতক)', A.avg_r == null ? 'SL নেই' : f2(A.avg_r) + 'R'),
    row('Expectancy প্রতি ট্রেড', pn(A.exp)), row('সেরা / খারাপ ট্রেড', inr(A.best) + ' / ' + inr(A.worst)),
    row('টানা জয় / টানা হার (সর্বোচ্চ)', A.mcw + ' / ' + A.mcl),
    row('গড় হোল্ডিং সময়', A.hold.toFixed(0) + ' মিনিট'),
    row('Max Drawdown', inr(A.dd) + ' (' + A.dd_pct.toFixed(1) + '% মূলধনের)'),
    row('সবচেয়ে লম্বা DD (ট্রেড সংখ্যা)', A.dd_len), row('Recovery Factor', f2(A.rec))]));
  const D = N.days, I = N.dd_info;
  if (I) root.append(tbl(['ড্রডাউন ও দিন', ''], [
    ['সবচেয়ে বড় DD', pn(I.max) + ' (' + I.pct.toFixed(1) + '%)'],
    ['শিখর → তলা', ddPeakLabel(I) + ' → ' + (I.trough_date || '–')],
    ['ঘুরে দাঁড়ানো', ddRecoveryLabel(I)],
    ['ওই DD-তে ট্রেড', I.trades_in_dd],
    ['ট্রেড হওয়া দিন / লাভজনক দিন %', D.n + ' / ' + D.win.toFixed(0) + '%'],
    ['সেরা / খারাপ দিন', inr(D.best) + ' / ' + inr(D.worst)],
    ['টানা লস দিন (সর্বোচ্চ)', D.mcl]]));
  if (M.split_date) {
    root.append(h('h3', {}, 'Train / Test যাচাই (ঐচ্ছিক)'));
    root.append(tbl(['', 'Train', 'Test'], [['ট্রেড', T.n, E.n], ['নেট', pn(T.net), pn(E.net)], ['PF', statsRatio(T,'pf'), statsRatio(E,'pf')], ['Win%', T.win.toFixed(0) + '%', E.win.toFixed(0) + '%'], ['DD', inr(T.dd), inr(E.dd)]]));
    root.append(h('div', {class: 'note'}, 'এটা শুধু যাচাইয়ের জন্য। বিভাজন তারিখ: ' + M.split_date + '। বন্ধ করতে সেটিংসে "Train/Test ভাগ" বন্ধ করুন।'));
  }
  grpTable(root, '⏰ টাইমিং: এন্ট্রির সময় (৩০ মিনিটের স্লট)', N.by_slot, 'Observed entry-time distribution only; test any changed entry window separately on unseen data.');
  grpTable(root, 'সপ্তাহের দিন', N.by_dow);
  grpTable(root, 'এক্সিটের কারণ', N.by_reason, 'Observed exits under the selected settings; a different stop must be tested separately.');
  grpTable(root, 'Case অনুযায়ী', N.by_case);
  grpTable(root, 'CE / PE / Basket', N.by_type);
  grpTable(root, 'এক্সপায়ারি থেকে দূরত্ব (DTE)', N.by_dte);
  grpTable(root, 'হোল্ডিং সময়', N.by_hold);
  grpTable(root, 'এন্ট্রির প্রিমিয়াম (₹)', N.by_prem);
  const X = N.exc;
  if (X) {
    root.append(h('h3', {}, 'MAE / MFE · Historical excursion evidence'));
    root.append(h('div', {class: 'note'}, 'MAE/MFE describe modeled adverse/favorable excursion: premium % for single legs, margin-relative % for baskets where available. Mixed bases are not directly comparable; flat trades are separate.'));
    const q = (a,n) => statsSample(a,n);
    root.append(tbl(['', 'মধ্যম', '৭৫%', '৯০%', 'সর্বোচ্চ'], [
      ['জেতা ট্রেডের MAE (' + X.nw + 'টি)'].concat(q(X.mae_w,X.nw)), ['হারা ট্রেডের MAE (' + X.nl + 'টি)'].concat(q(X.mae_l,X.nl))]));
    root.append(h('div', {class: 'note'}, 'These historical percentiles do not establish a safe stop-loss level or predict future results.'));
    root.append(tbl(['', '২৫%', 'মধ্যম', '৭৫%', '৯০%'], [
      ['জেতা ট্রেডের MFE'].concat(q(X.mfe_w,X.nw)), ['হারা ট্রেডের MFE'].concat(q(X.mfe_l,X.nl))]));
    const give=X.nw>0?'Median '+f1(X.give_med)+'%, mean '+f1(X.give_avg)+'%':'No winning-trade sample';
    const touch=X.nl>0?f1(X.l_touch['10'])+'% reached +10%; '+f1(X.l_touch['20'])+'% reached +20%':'No losing-trade sample';
    root.append(h('div',{class:'note'},'Modeled giveback: '+give+'. Losing-trade excursion: '+touch+'.'+(Number.isInteger(X.flat)?' Flat trades excluded: '+X.flat+'.':'')));
    root.append(h('div', {class: 'note'}, 'Descriptive evidence only. Counterfactual SL, target and trailing changes require independent user-directed engine runs and out-of-sample evaluation; no guarantee of execution or profitability.'));
  }
  const sk = Object.entries(M.skipped).filter(([, v]) => v > 0);
  if (sk.length) root.append(h('div', {class: 'note'}, 'বাদ পড়া সিগন্যাল: ' + sk.map(([k, v]) => k + ' ' + v).join(', ')));
  const per = (arr, ttl) => {
    root.append(h('h3', {}, ttl));
    root.append(tbl(['', 'ট্রেড', 'Win%', 'নেট ₹', 'PF', 'DD ₹'], arr.map(r => [r.k, r.n, r.win.toFixed(0) + '%', pn(r.net), statsRatio(r,'pf'), inr(r.dd)]), '360px'));
  };
  if (N.adv && !N.adv.err) drawAdv(root, N.adv);
  per(res.yearly, 'বছর অনুযায়ী'); per(res.monthly, 'মাস অনুযায়ী');
  root.append(h('h3', {}, 'Daily Trade Details · প্রতিদিনের ট্রেড'));
  const summary=h('div',{id:'dailyLiquiditySummary'},renderTradeLiquiditySummary(res.trades));
  root.append(summary);
  const dates=Array.from(new Set(res.trades.map(t=>t.date))).sort();
  const daySelect=h('select',{'aria-label':'Trade date'},h('option',{value:''},'All trade dates'),
    dates.map(d=>h('option',{value:d},d)));
  const countLabel=h('span',{style:'font-size:12px'},res.trades.length+' trades');
  root.append(h('div',{style:'display:flex;flex-wrap:wrap;gap:8px;align-items:center'},daySelect,countLabel));
  const jn = h('input', {type: 'number', inputmode: 'numeric', placeholder: 'ট্রেড নং (১ থেকে ' + res.trades.length + ')', style: 'flex:1'});
  root.append(h('div', {style: 'display:flex;gap:6px;align-items:center'}, jn,
    h('button', {class: 'btn p s', on: {click: () => { const n = parseInt(jn.value); if (n >= 1 && n <= res.trades.length) openBacktestResultChart(res,n - 1); else alert('১ থেকে ' + res.trades.length + ' এর মধ্যে নম্বর দিন'); }}}, '📈 চার্ট দেখুন'),
    h('button', {class: 'btn s', on: {click: dlCsv}}, '⬇ CSV')));
  root.append(h('div', {class: 'note'}, 'যেকোনো ট্রেডের সারিতে ট্যাপ করলে স্পট ও প্রিমিয়াম চার্ট খুলবে। Volume/OI = আগের সম্পূর্ণ option candle-এর provider-reported মান; bid/ask depth অজানা হলে liquidity verified নয়। Lot mismatch বা missing data থাকলে বাস্তব execution অনুমোদিত নয়। P&L এখনও fixed slippage simulation।'));
  const tb = h('div', {class: 'scroll', style: 'margin-top:6px;max-height:520px', html: '<table><tr><th>#</th><th>তারিখ</th><th>ট্রেড</th><th>ইন</th><th>আউট</th><th>এন্ট্রি</th><th>এক্সিট</th><th>Lots × size</th><th>Qty*</th><th>Prev vol</th><th>OI</th><th>Liquidity</th><th>কারণ</th><th>MAE%</th><th>MFE%</th><th>R</th><th>নেট ₹</th></tr>' +
    res.trades.map((t, k) => '<tr data-i="' + k + '" style="cursor:pointer"><td>' + (k + 1) + '</td><td>' + t.date + '</td><td>' + t.side + '</td><td>' + t.in + '</td><td>' + t.out + '</td><td>' + t.entry + '</td><td>' + t.exit + '</td><td>' + liqLots(t) + '</td><td>' + liqNum(t.qty) + '</td><td>' + liqVol(t.liquidity) + '</td><td>' + liqNum(t.liquidity?.oi) + '</td><td>' + tradeEntryVolumeLabel(t) + '</td><td>' + legTxt(t) + '</td><td>' + t.mae + '</td><td>' + t.mfe + '</td><td>' + (t.r == null ? '–' : t.r) + '</td><td class="' + cls(t.net) + '">' + Math.round(t.net) + '</td></tr>').join('') + '</table>'});
  tb.addEventListener('click', e => { const r = e.target.closest('tr[data-i]'); if (r) openChart(parseInt(r.dataset.i)); });
  daySelect.addEventListener('change',()=>{
    let count=0;
    for(const row of tb.querySelectorAll('tr[data-i]')){
      const visible=!daySelect.value||res.trades[Number(row.dataset.i)].date===daySelect.value;
      row.style.display=visible?'':'none';
      if(visible)count++;
    }
    countLabel.textContent=count+' trades';
    summary.replaceChildren(renderTradeLiquiditySummary(res.trades));
    if(daySelect.value) summary.append(renderTradeLiquiditySummary(res.trades.filter(t=>t.date===daySelect.value),'Selected date: '+daySelect.value));
  });
  root.append(tb);
}


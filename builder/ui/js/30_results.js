/* ---------- রেজাল্ট ---------- */
const inr = x => (x < 0 ? '−' : '') + '₹' + Math.abs(Math.round(x)).toLocaleString('en-IN');
const cls = x => x > 0 ? 'pos' : (x < 0 ? 'neg' : '');
const f1 = x => (x == null ? '–' : Number(x).toFixed(1)), f2 = x => (x == null ? '–' : Number(x).toFixed(2));
// Preserve the numerical fields for legacy result consumers, but never display
// a capped sentinel or empty sample as an observed ratio.
// One numeric eligibility rule for report display and new Vault summaries.
const observedStatsRatio = (r, kind) => {
  const state=kind==='pf'?r.profit_factor_state:r.payoff_ratio_state;
  const value=r[kind];
  if(!Number.isSafeInteger(r.n)||r.n<=0||!Number.isFinite(value)||value<0)return null;
  if(state==='finite')return value;
  if(state!=null)return null;
  // In old reports without state, 99 may be a display sentinel, not an
  // observed profit factor. Do not persist or present it as a measurement.
  if(kind==='pf'&&value<99)return value;
  if(kind==='rr'&&r.wins>0&&r.losses>0)return value;
  return null;
};
const statsRatio = (r, kind) => {
  const state=kind==='pf'?r.profit_factor_state:r.payoff_ratio_state;
  if(['undefined','no_trades','unavailable'].includes(state)||r.n===0)return '–';
  if(Number.isSafeInteger(r.n)&&r.n>0){
    if(state==='unbounded')return '∞ (no losses)';
    if(state==='capped')return '99+ (display cap)';
  }
  const measured=observedStatsRatio(r,kind);
  return measured==null?'Unavailable':f2(measured);
};
const statsSample = (values, count) => count>0?values.map(v=>Number.isFinite(v)?v.toFixed(1)+'%':'–'):values.map(()=> '–');
const excursionBasisLabel=b=>b==='basket_model_margin_pct'?'Basket · modeled margin %':'Single leg · entry premium %';
function tradeExcursionKnown(t){
  if(!t||!Number.isFinite(t.mae)||!Number.isFinite(t.mfe)||t.mae<0||t.mfe<0)return false;
  return t.basket?Number.isFinite(t.margin)&&t.margin>0&&Number.isFinite(t.mtm_low)&&Number.isFinite(t.mtm_peak)&&t.mtm_low<=t.mtm_peak:
    Number.isFinite(t.entry)&&t.entry>0;
}
function legacySingleExcursions(trades){return Array.isArray(trades)&&trades.length>0&&trades.every(t=>!t.basket&&tradeExcursionKnown(t));}
function renderExcursionEvidence(root,X,trades){
  if(!X)return;
  root.append(h('h3',{},'MAE / MFE · Historical excursion evidence'));
  root.append(h('div',{class:'note'},'Single-leg premium % and modeled basket margin % have different denominators. Groups are not averaged; unknown observations are excluded and shown separately.'));
  const legacy=!Array.isArray(X.groups);
  const groups=legacy?(legacySingleExcursions(trades)?[{...X,basis:'single_entry_premium_pct',observed:trades.length,give_count:X.nw}]:[]):X.groups;
  if(legacy&&!groups.length){root.append(h('div',{class:'note'},'Legacy mixed-basis or incomplete excursion aggregation is unavailable. Open the original observations or run a new report explicitly.'));return;}
  if(!legacy)root.append(h('div',{class:'note'},'Observed '+X.observed+' / '+X.total+' trades · unknown '+X.unknown+'.'));
  for(const G of groups){
    root.append(h('h4',{},excursionBasisLabel(G.basis)+' · '+G.observed+' observed trades'));
    const q=(a,n)=>statsSample(a,n);
    root.append(tbl(['','মধ্যম','৭৫%','৯০%','সর্বোচ্চ'],[
      ['জেতা ট্রেডের MAE ('+G.nw+'টি)'].concat(q(G.mae_w,G.nw)),['হারা ট্রেডের MAE ('+G.nl+'টি)'].concat(q(G.mae_l,G.nl))]));
    root.append(tbl(['','২৫%','মধ্যম','৭৫%','৯০%'],[
      ['জেতা ট্রেডের MFE'].concat(q(G.mfe_w,G.nw)),['হারা ট্রেডের MFE'].concat(q(G.mfe_l,G.nl))]));
    const give=G.give_count>0&&G.give_med!=null?('Median '+f1(G.give_med)+' pp, mean '+f1(G.give_avg)+' pp ('+G.give_count+' winners)'):'No comparable winning-trade sample';
    const touch=G.nl>0?f1(G.l_touch['10'])+'% reached +10%; '+f1(G.l_touch['20'])+'% reached +20%':'No losing-trade sample';
    root.append(h('div',{class:'note'},'Modeled giveback: '+give+'. Losing-trade excursion: '+touch+'. Flat trades excluded: '+(G.flat??0)+'.'));
  }
  root.append(h('div',{class:'note'},'Descriptive evidence only. Counterfactual SL, target and trailing changes require independent user-directed engine runs and out-of-sample evaluation; no guarantee of execution or profitability.'));
}
const ddPeakLabel=I=>I.peak_at_initial_capital?'Initial capital':I.peak_date||'–';
const ddRecoveryLabel=I=>I.state==='no_drawdown'?'No drawdown':I.recovered?(I.rec_date||'Recovered'):'Not yet recovered';
const tbl = (head, rows, mh) => h('div', {class: 'scroll', style: 'max-height:' + (mh || 'none'), html: '<table><tr>' + head.map(x => '<th>' + x + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</table>'});
const legTxt = t => (Array.isArray(t.legs)&&t.legs.length&&!t.basket) ? t.legs.map(l => (typeof l?.why==='string'?l.why.replace('Target','TP'):'–')+'×'+(l?.q??'–')).join('→') : t.reason;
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
// Breakdown evidence is descriptive only: do not turn incomplete groups,
// unequal samples or a modeled trade-list drawdown into tuning predictions.
const GB_BREAKDOWN_REVIEW=Object.freeze({
  entry_time:'Review candidate entry windows against separate unseen periods; this observed distribution does not establish a better entry rule.',
  weekday:'Compare weekdays using the number of recorded trades and equal date coverage, not weekday order or raw totals alone.',
  exit_reason:'Review the recorded exit reasons and test any alternative stop or target separately; the table does not establish counterfactual exits.',
  case:'Review case-level trade count, net and drawdown together. Case drawdowns are not additive and do not establish portfolio-level risk.',
  type:'Compare CE, PE and basket outcomes at comparable quantity, modeled cost and risk; different structures are not interchangeable.',
  dte:'Review expiry-distance groups on independent dates with comparable samples; do not infer a causal expiry effect.',
  holding:'Review a candidate time-stop separately on unseen trades; realized holding durations are outcomes, not a pre-entry signal.',
  premium:'Compare premium buckets at comparable position sizes and modeled costs; premium alone is not a profitability signal.',
  year:'Check each observed year has comparable date coverage before comparing results; unobserved dates are not assumed complete.',
  month:'Check month-by-month date coverage and sample size before comparing; a partial month is not a full-month performance estimate.'
});
function groupMoney(v){
  return Number.isFinite(v)?(v<0?'−':'')+'₹'+Math.abs(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}):'Unavailable';
}
function groupEvidence(kind,rows,expected,expectedNet){
  const review=GB_BREAKDOWN_REVIEW[kind]||'Review observable sample size and the selected historical scope before testing changes separately.';
  if(!rows.length)return ['Group evidence unavailable. No grouped results were recorded.',review];
  const seen=new Set(),valid=[];
  let invalid=0;
  for(const r of rows){
    if(!r||typeof r.k!=='string'||!r.k.trim()||seen.has(r.k)||!Number.isSafeInteger(r.n)||r.n<=0||!Number.isFinite(r.net)){invalid++;continue;}
    seen.add(r.k);valid.push(r);
  }
  const observed=valid.reduce((n,r)=>n+r.n,0);
  if(invalid||!Number.isSafeInteger(expected)||expected<=0||!Number.isSafeInteger(observed)||observed!==expected){
    const coverage=Number.isSafeInteger(expected)&&expected>=0?observed+' of '+expected+' recorded trades':observed+' recorded trades; expected total unavailable';
    return ['Incomplete group evidence: '+coverage+' in usable rows ('+valid.length+'/'+rows.length+'). Comparisons withheld.',review];
  }
  const netTotal=valid.reduce((sum,r)=>sum+r.net,0),absolute=valid.reduce((sum,r)=>sum+Math.abs(r.net),0);
  const tolerance=Math.max(.000001,Number.EPSILON*absolute*valid.length*4);
  if(!Number.isFinite(expectedNet)||!Number.isFinite(netTotal)||!Number.isFinite(tolerance)||Math.abs(netTotal-expectedNet)>tolerance){
    return ['Group net P&L does not reconcile to the recorded result total. Comparisons withheld.',review];
  }
  const extreme=(metric,highest)=>{
    const value=valid.reduce((v,r)=>highest?Math.max(v,metric(r)):Math.min(v,metric(r)),highest?-Infinity:Infinity);
    return {value,rows:valid.filter(r=>metric(r)===value)};
  };
  const refs=rs=>rs.slice(0,2).map(r=>r.k+' ('+r.n+' of '+expected+' trades)').join(', ')+(rs.length>2?' +'+(rs.length-2)+' more':'')+(rs.length>1?' · tied groups':'');
  const pair=(metric,label)=>{
    if(valid.length===1)return 'Only one observed group: '+refs(valid)+' · '+groupMoney(metric(valid[0]))+' '+label+'. No cross-group comparison.';
    const hi=extreme(metric,true),lo=extreme(metric,false);
    if(hi.value===lo.value)return 'All observed groups tied at '+groupMoney(hi.value)+' '+label+': '+refs(hi.rows)+'.';
    if(groupMoney(hi.value)===groupMoney(lo.value))return 'Observed '+label+' differences are below displayed currency precision; do not rank the rounded values.';
    return 'Highest observed '+label+': '+refs(hi.rows)+' · '+groupMoney(hi.value)+'. Lowest: '+refs(lo.rows)+' · '+groupMoney(lo.value)+'.';
  };
  const most=extreme(r=>r.n,true),lines=[];
  if(kind==='entry_time')lines.push('Most recorded entries: '+refs(most.rows)+'.',pair(r=>r.net,'net'));
  else if(kind==='weekday')lines.push('Most recorded trades by weekday: '+refs(most.rows)+'.',pair(r=>r.net,'net'));
  else if(kind==='exit_reason')lines.push('Most common exit: '+refs(most.rows)+'.',pair(r=>r.net,'net'));
  else if(kind==='case'){
    lines.push(pair(r=>r.net,'net'));
    if(valid.every(r=>Number.isFinite(r.dd)&&r.dd<=0)){
      const worst=extreme(r=>Math.abs(r.dd),true);
      lines.push('Largest observed trade-list drawdown magnitude: '+refs(worst.rows)+' · '+groupMoney(worst.value)+'.');
    }else lines.push('Comparable trade-list drawdown unavailable for one or more cases.');
  }else if(kind==='dte')lines.push(pair(r=>r.net/r.n,'net per trade'), 'Most recorded trades by expiry distance: '+refs(most.rows)+'.');
  else if(kind==='holding')lines.push('Most recorded holding-duration trades: '+refs(most.rows)+'.',pair(r=>r.net/r.n,'net per trade'));
  else if(kind==='premium')lines.push('Most recorded premium-bucket trades: '+refs(most.rows)+'.',pair(r=>r.net/r.n,'net per trade'));
  else if(kind==='year'||kind==='month'){
    const positive=valid.filter(r=>r.net>0).length,negative=valid.filter(r=>r.net<0).length,flat=valid.length-positive-negative;
    lines.push(valid.length+' observed periods: '+positive+' positive, '+negative+' negative, '+flat+' flat.',pair(r=>r.net,'net'));
  }else lines.push('Largest recorded trade-count group: '+refs(most.rows)+'.',pair(r=>r.net,'net'));
  return [...lines,review];
}
function grpTable(root,title,arr,kind,expected,expectedNet){
  const rows=Array.isArray(arr)?arr:[];
  root.append(h('h3',{'data-result-panel':'bk'},title));
  if(rows.length){
    const metric=(v,fmt=String)=>Number.isFinite(v)?fmt(v):'Unavailable';
    const ratio=(r,key)=>{
      const state=key==='pf'?r.profit_factor_state:r.payoff_ratio_state;
      if(['unbounded','capped','undefined','no_trades','unavailable'].includes(state))return statsRatio(r,key);
      if(state==='finite'&&Number.isFinite(r[key])&&r[key]>=0)return statsRatio(r,key);
      // A legacy cap without an explicit state is not a measured ratio.
      if(!state&&key==='pf'&&Number.isFinite(r.pf)&&r.pf>=0&&r.pf<99&&r.n>0)return statsRatio(r,key);
      if(!state&&key==='rr'&&Number.isFinite(r.rr)&&r.rr>=0&&r.wins>0&&r.losses>0)return statsRatio(r,key);
      return 'Unavailable';
    };
    const cell=(value,style)=>h('td',style?{class:style}:{},String(value));
    const headers=['Group','Trades','Win %','Net P&L','PF','Avg net/trade','RR','Trade-list DD'];
    root.append(h('div',{class:'scroll','data-result-panel':'bk',style:'max-height:360px'},h('table',{},
      h('thead',{},h('tr',{},headers.map(x=>h('th',{},x)))),
      h('tbody',{},rows.map(row=>{
        const r=row||{};
        return h('tr',{},cell(typeof r.k==='string'?r.k:'Unavailable'),
          cell(Number.isSafeInteger(r.n)&&r.n>=0?r.n:'Unavailable'),cell(metric(r.win,v=>v>=0&&v<=100?v.toFixed(1)+'%':'Unavailable')),
          cell(groupMoney(r.net),cls(r.net)),cell(ratio(r,'pf')),
          cell(groupMoney(Number.isSafeInteger(r.n)&&r.n>0&&Number.isFinite(r.net)?r.net/r.n:NaN),cls(r.net)),cell(ratio(r,'rr')),cell(groupMoney(r.dd),cls(r.dd)));
      })))));
  }
  const evidence=groupEvidence(kind,rows,expected,expectedNet);
  root.append(h('aside',{class:'gb-breakdown-analysis','data-result-panel':'bk','aria-label':title+' analysis'},
    ...evidence.map((line,i)=>h('div',{class:'note'},h('b',{},i===evidence.length-1?'Review: ':'Observed: '),line))));
}
function backtestReportDocument(result) {
  const r=result?.report;
  if(r?.schema_version!==1 || !/^[a-f0-9]{64}$/.test(r.settings_sha256||'') ||
    !/^[a-f0-9]{64}$/.test(r.archive?.dataset_sha256||'')) return null;
  return {receipt:r,stats:result.stats,analytics:result.an??null,
    equity:result.equity??[],trades:result.trades??[],
    ...(result.saved_run?{saved_run:result.saved_run,complete_result:result,
      chart_archive:"Owner-scoped snapshots in Strategy Library; raw full input archive not embedded."}:{})};
}

// Keep producer number spellings (1.0 vs 1, large exact integers) inside
// both receipt copies. Never synthesize a canonical hash from JS numbers.
function backtestReportJson(document,validateOnly=false){
  const receipt=document.receipt,raw=receipt.settings_canonical_json;
  if(typeof raw!=='string')return validateOnly?null:JSON.stringify(document,null,2);
  const parsed=JSON.parse(raw);
  const equal=(a,b)=>{
    if(a===b)return true;
    if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
    const keys=Object.keys(a);return keys.length===Object.keys(b).length&&keys.every(k=>Object.hasOwn(b,k)&&equal(a[k],b[k]));
  };
  if(!equal(parsed,receipt.settings))throw Error('Recorded input envelope differs');
  if(document.complete_result&&!equal(document.complete_result.report,receipt))throw Error('Recorded report envelope differs');
  if(validateOnly)return null;
  const objectJson=(obj,override)=>'{'+Object.entries(obj).flatMap(([key,v])=>{
    const encoded=Object.hasOwn(override,key)?override[key]:JSON.stringify(v);
    return encoded===undefined?[]:[JSON.stringify(key)+':'+encoded];
  }).join(',')+'}';
  const producerReceipt=objectJson(receipt,{settings:raw});
  const overrides={receipt:producerReceipt};
  if(document.complete_result){
    if(!equal(document.complete_result.report,receipt))throw Error('Recorded report envelope differs');
    overrides.complete_result=objectJson(document.complete_result,{report:producerReceipt});
  }
  return objectJson(document,overrides);
}

function backtestReportCard(result) {
  const p=backtestReportDocument(result);
  if(!p) return h('div',{class:'note'},'এই পুরোনো ফলের রান-রিপোর্ট নেই। নতুন ব্যাকটেস্ট চালালে সেটিং ও ডেটার পরিচয় পাওয়া যাবে।');
  const {receipt:r}=p, a=r.archive, c=a.coverage;
  const status={observed:'বার পাওয়া গেছে',archive_missing:'অপশন আর্কাইভ নেই',
    no_option_rows:'এই সময়ে অপশন বার নেই',not_requested:'অপশন লোড করা হয়নি'};
  const exportStatus=h('p',{class:'note',role:'status','aria-live':'polite'});
  const jobId=typeof BACKTEST_JOB_IDS!=='undefined'?BACKTEST_JOB_IDS.get(result):null;
  const savedCandidate=result.saved_run;
  const saved=typeof savedCandidate?.run_id==='string'&&/^[a-f0-9]{32}$/.test(savedCandidate.run_id)&&
    typeof savedCandidate.strategy_id==='string'&&savedCandidate.strategy_id&&
    savedCandidate.snapshot_hash===r.settings_sha256?savedCandidate.run_id:null;
  const authoritative=!!(saved||jobId);
  const save=async()=>{
    let bytes;
    try{
      if(authoritative){
        backtestReportJson(p,true);
        const path=saved?'/api/vault/run_export':'/api/job/export?id='+encodeURIComponent(jobId);
        const response=await fetch(path,{cache:'no-store',credentials:'same-origin',...(saved?{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify({run_id:saved})}:{})});
        bytes=await response.text();
        const actual=JSON.parse(bytes);
        if(LAST!==result)throw Error('This report is no longer selected');
        if(!response.ok||actual.error||actual.receipt?.settings_sha256!==r.settings_sha256||
           actual.receipt?.archive?.dataset_sha256!==a.dataset_sha256||
           (saved&&(actual.saved_run?.run_id!==saved||actual.saved_run?.snapshot_hash!==result.saved_run.snapshot_hash||
                    actual.saved_run?.strategy_id!==result.saved_run.strategy_id)))throw Error('Exact authoritative report unavailable');
      }else bytes=backtestReportJson(p);
    }catch(e){exportStatus.textContent=e.message+' · download withheld. No backtest rerun.';return;}
    const blob=new Blob([bytes],{type:'application/json'});
    const url=URL.createObjectURL(blob);
    const link=h('a',{href:url,download:'gb-backtest-'+(saved||r.settings_sha256.slice(0,12))+'.json'});
    try{document.body.append(link);link.click();}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  };
  return h('section',{class:'card','data-result-panel':'ov','aria-label':'Backtest report'},
    h('h3',{},'ব্যাকটেস্ট রিপোর্ট'),
    h('p',{},'ডেটা: '+(a.instrument||'নাম অনুপলব্ধ')+' · '+a.base_minutes+' মিনিট · '+
      (c?((c.observed_from||'–')+' → '+(c.observed_to||'–')+' · '+(status[c.options]||'অপশন কভারেজ অজানা')):'লোড করা দিনের কভারেজ অজানা')),
    h('p', {class:'note'},'রিপোর্টে ব্যবহৃত সেটিং ও ডেটার SHA-256 আছে। ক্যান্ডেল ফাইল এতে নেই। সম্পূর্ণ এক্সচেঞ্জ কভারেজ বা আসল অর্ডার ফিল যাচাই করা হয়নি।'),
    h('p',{class:'note'},authoritative?'Download reads the authoritative stored or completed server report, including exact numeric payload. Loaded model precision is not raw provider-count attestation; matching archive and engine are required for replay.':'Display copy only: no authoritative server report reference. Exact input digest is retained when available; browser numeric precision and full result replay are not certified.'),
    h('button',{type:'button',class:'btn s',on:{click:save}},'⬇ রান রিপোর্ট JSON'),exportStatus);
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

// All trade entrypoints use the same advanced replay for both single legs
// and baskets, including the selected-leg controls and source evidence guards.
async function openBacktestResultChart(result,index){
  if(LAST!==result||!Array.isArray(result?.trades)||!Number.isSafeInteger(index)||index<0||index>=result.trades.length)return;
  return openChart(index);
}
function exactReplayIndex(value,oneBased=false){
  const text=String(value??'');
  if(!/^[0-9]+$/.test(text))return null;
  const n=Number(text);return Number.isSafeInteger(n)?n-(oneBased?1:0):null;
}

// Save the exact completed-run input, never the mutable Builder draft.
function backtestVaultSummary(result){
  const a=result?.stats?.all,m=result?.meta;
  if(!a||!m||!Number.isSafeInteger(a.n)||a.n<0||!Number.isFinite(a.net)||!Number.isFinite(a.dd)||
     typeof m.from!=='string'||typeof m.to!=='string')return null;
  const knownPf=observedStatsRatio(a,'pf');
  return {n:a.n,net:Math.round(a.net),pf:knownPf!==null?+knownPf.toFixed(2):null,
    win:a.n>0&&Number.isFinite(a.win)?+a.win.toFixed(1):null,dd:Math.round(a.dd),from:m.from,to:m.to};
}
function completedBacktestSaveCard(result,settingsJson){
  const name=h('input',{type:'text',placeholder:'Strategy name','aria-label':'Backtest strategy name'});
  const note=h('input',{type:'text',placeholder:'Optional note','aria-label':'Backtest strategy note'});
  const folders=Array.isArray(META?.vault?.folders)?META.vault.folders.filter(x=>typeof x==='string'):[];
  const folder=h('select',{'aria-label':'Backtest strategy folder'},folders.map(f=>h('option',{value:f},f)));
  const origin=typeof LASTCOPYORIGIN!=='undefined'?LASTCOPYORIGIN:null;
  if(origin){
    const names=new Set((Array.isArray(META?.vault?.items)?META.vault.items:[]).filter(x=>x.folder===origin.folder).map(x=>x.name));
    let n=1;while(names.has(origin.name+' Copy '+n))n++;
    name.value=origin.name+' Copy '+n;
  }
  folder.value=origin?(folders.includes(origin.folder)?origin.folder:''):(folders.includes(VLT.folder)?VLT.folder:folders[0]||'');
  const status=h('div',{class:'note',role:'status','aria-live':'polite'},'Saves the completed run settings and summary as a new copy. The current Builder draft is unchanged.');
  const button=h('button',{class:'btn p',type:'button','aria-label':'Save completed backtest'},'Save completed run');
  let settings=null;
  try{
    const parsed=JSON.parse(settingsJson);
    if(parsed&&typeof parsed==='object'&&!Array.isArray(parsed)&&parsed.general&&parsed.ind&&Array.isArray(parsed.cases))settings=parsed;
  }catch(_){}
  const summary=backtestVaultSummary(result);
  if(origin)status.textContent='Copy & Edit: save the completed run as a new copy in '+origin.folder+'. Original '+origin.name+' is unchanged. Only settings and summary are saved in this Builder.';
  let pending=false,uncertain=false;
  if(!settings||!summary){button.disabled=true;status.textContent='Completed run settings or summary unavailable. Run a backtest to save its strategy.';}
  button.addEventListener('click',async()=>{
    if(pending||uncertain||!settings||!summary)return;
    if(LAST!==result||LASTRUN!==settingsJson){status.textContent='This result is no longer selected. Open the current completed result.';return;}
    const title=name.value.trim(),selected=folder.value||null,scope=META,priorVault=scope?.vault;
    if(!title){status.textContent='Enter a strategy name.';return;}
    if(origin&&!selected){status.textContent='Select an available destination folder; the original folder is unavailable.';return;}
    if(!scope||!Array.isArray(priorVault?.items)||!Array.isArray(priorVault?.folders)){status.textContent='Strategy Library unavailable. Reopen the result after Library loads.';return;}
    if(selected&&!priorVault.folders.includes(selected)){status.textContent='Folder is no longer available. Reopen the result and select a folder.';return;}
    const priorIds=new Set(priorVault.items.map(x=>x.id));
    if(VLT.active)priorIds.add(VLT.active);
    pending=true;button.disabled=true;status.textContent='Saving completed run…';
    try{
      const r=await api('/api/vault/save',{name:title,note:note.value.trim(),settings,summary,folder:selected});
      const saved=Array.isArray(r?.items)?r.items.filter(x=>x.id===r.id):[];
      if(r?.error||typeof r?.id!=='string'||!r.id||priorIds.has(r.id)||saved.length!==1||
         saved[0].name!==title||(selected&&saved[0].folder!==selected)){
        throw new Error('Save receipt unavailable or mismatched');
      }
      // This existing endpoint lists the Vault after save. If another action
      // changed the scope or list while awaiting the reply, do not overwrite it.
      if(META===scope&&scope.vault===priorVault){META.vault=r;if(CUR_TAB==='pre')renderPresets();}
      status.textContent='Saved completed run as '+title+'. Builder draft unchanged.';
      name.value='';
    }catch(_){
      // The server may have committed before the response was lost. This
      // legacy endpoint has no operation token; never silently retry it.
      uncertain=true;status.textContent='Save not confirmed. Check Strategy Library before attempting another copy.';
    }finally{pending=false;button.disabled=uncertain;}
  });
  return h('details',{class:'card'},h('summary',{},'Save completed backtest strategy'),
    h('div',{class:'body'},F('Name',name),F('Note',note),F('Folder',folder),button,status));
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
  if(res.saved_run){
    root.append(h('div',{class:'note',role:'status'},'Automatically saved completed run · '+res.saved_run.run_id+
      ' · Strategy Library can reopen this exact report without a new backtest.'));
  }else root.append(completedBacktestSaveCard(res,LASTRUN));
  if (!A.n) {
    root.append(h('div', {class: 'warn'}, 'কোনো ট্রেড হয়নি। শর্ত কড়া হতে পারে, বা সময়সীমা/ডেটা মেলেনি। ' + JSON.stringify(M.skipped)));
    return;
  }
  const kp = (l, v, c) => h('div', {class: 'kpi ' + (c === 'neg' ? 'bad' : c === 'pos' ? 'good' : '')}, h('small', {}, l), h('b', {class: c || ''}, v));
  root.append(h('div', {class: 'note', style: 'margin-top:0'}, 'ফাইনাল ফল: পুরো ডেটা ' + M.from + ' → ' + M.to + ' (' + M.days + ' দিন), একবারে চালানো।'));
  (M.warn || []).forEach(w => root.append(h('div', {class: 'warn'}, '⚠ ' + w)));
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
  grpTable(root,'Entry timing · 30-minute slots',N.by_slot,'entry_time',A.n,A.net);
  grpTable(root,'Weekday',N.by_dow,'weekday',A.n,A.net);
  grpTable(root,'Exit reason',N.by_reason,'exit_reason',A.n,A.net);
  grpTable(root,'Case breakdown',N.by_case,'case',A.n,A.net);
  grpTable(root,'CE / PE / Basket',N.by_type,'type',A.n,A.net);
  grpTable(root,'Days to expiry (DTE)',N.by_dte,'dte',A.n,A.net);
  grpTable(root,'Holding duration',N.by_hold,'holding',A.n,A.net);
  grpTable(root,'Entry premium (₹)',N.by_prem,'premium',A.n,A.net);
  renderExcursionEvidence(root,N.exc,res.trades);
  const sk = Object.entries(M.skipped).filter(([, v]) => v > 0);
  if (sk.length) root.append(h('div', {class: 'note'}, 'বাদ পড়া সিগন্যাল: ' + sk.map(([k, v]) => k + ' ' + v).join(', ')));
  if(N.adv&&!N.adv.err)drawAdv(root,N.adv);
  grpTable(root,'Yearly results',res.yearly,'year',A.n,A.net);
  grpTable(root,'Monthly results',res.monthly,'month',A.n,A.net);
  root.append(h('h3', {}, 'Daily Trade Details · প্রতিদিনের ট্রেড'));
  const allLiquidity=renderTradeLiquiditySummary(res.trades);
  const summary=h('div',{id:'dailyLiquiditySummary'},allLiquidity);root.append(summary);
  // Index once, then render at most one compact page. Keep original completed
  // result indices so filtering and pagination cannot pick the wrong chart.
  const indexed=res.trades.map((trade,index)=>({trade,index})),byDate=new Map();
  for(const row of indexed){
    if(!byDate.has(row.trade.date))byDate.set(row.trade.date,[]);
    byDate.get(row.trade.date).push(row);
  }
  const dates=Array.from(byDate.keys()).sort();
  const daySelect=h('select',{'aria-label':'Trade date'},h('option',{value:''},'All trade dates'),
    dates.map(d=>h('option',{value:d},d)));
  const countLabel=h('span',{style:'font-size:12px'},res.trades.length+' trades');
  root.append(h('div',{style:'display:flex;flex-wrap:wrap;gap:8px;align-items:center'},daySelect,countLabel));
  const exportStatus=h('div',{class:'note',role:'status','aria-live':'polite','aria-label':'Trade CSV export status'});
  const jn=h('input',{type:'number',inputmode:'numeric',min:1,max:res.trades.length,step:1,placeholder:'Trade number (1–'+res.trades.length+')','aria-label':'Trade number to replay',style:'flex:1'});
  root.append(h('div',{style:'display:flex;gap:6px;align-items:center'},jn,
    h('button',{class:'btn p s',type:'button','aria-label':'Open advanced trade chart',on:{click:()=>{
      const index=exactReplayIndex(jn.value,true);
      if(index!==null&&index>=0&&index<res.trades.length)return openBacktestResultChart(res,index);
      alert('Enter a whole trade number from 1 to '+res.trades.length+'.');
    }}},'Open trade chart'),
    h('button',{type:'button',class:'btn s','aria-label':'Download date-filtered trades CSV',on:{click:()=>dlCsv(res,daySelect.value,exportStatus)}},'Date-filtered CSV'),
    h('button',{type:'button',class:'btn s','aria-label':'Download all result trades CSV',on:{click:()=>dlCsv(res,'',exportStatus)}},'All trades CSV')));
  root.append(exportStatus,h('p',{class:'note'},'Date-filtered CSV includes every page of the selected date (all dates if no filter); All trades CSV ignores the date filter. Original replay numbers are retained. Formula-like text is protected for spreadsheets; the full run JSON retains raw report values.'));
  root.append(h('div', {class: 'note'}, 'যেকোনো ট্রেডের সারিতে ট্যাপ করলে স্পট ও প্রিমিয়াম চার্ট খুলবে। Volume/OI = আগের সম্পূর্ণ option candle-এর provider-reported মান; bid/ask depth অজানা হলে liquidity verified নয়। Lot mismatch বা missing data থাকলে বাস্তব execution অনুমোদিত নয়। P&L এখনও fixed slippage simulation।'));
  const pageSize=100,thead=h('thead',{},h('tr',{},['#','Date','Trade','In','Out','Entry','Exit','Lots × size','Qty*','Prev vol','OI','Liquidity','Reason','MAE%','MFE%','R','Net ₹'].map(x=>h('th',{scope:'col'},x))));
  const tbody=h('tbody',{}),table=h('table',{'aria-label':'Backtest trade results table'},thead,tbody);
  const tb=h('div',{class:'scroll',style:'margin-top:6px;max-height:520px'},table);
  const pageStatus=h('span',{class:'note',role:'status','aria-live':'polite'});
  const prev=h('button',{type:'button',class:'btn s','aria-label':'Previous trades page',on:{click:()=>changePage(-1)}},'Previous');
  const next=h('button',{type:'button',class:'btn s','aria-label':'Next trades page',on:{click:()=>changePage(1)}},'Next');
  let page=0,visible=indexed;
  const current=()=>LAST===res;
  const stale=()=>{pageStatus.textContent='This result is no longer selected. Reopen the current completed result.';};
  function changePage(delta){
    if(!current()){stale();return;}
    const p=page+delta;if(p<0||p>=Math.ceil(visible.length/pageSize))return;
    page=p;renderPage();
  }
  function renderPage(){
    if(!current()){stale();return;}
    const start=page*pageSize,end=Math.min(start+pageSize,visible.length),total=visible.length;
    const td=(x,attrs)=>h('td',attrs||{},x==null?'–':String(x));
    const rows=visible.slice(start,end).map(({trade:t,index})=>h('tr',{'data-i':String(index),tabindex:0,'aria-label':'Replay trade '+(index+1),style:'cursor:pointer'},
      td(index+1),td(t.date),td(t.side),td(t.in),td(t.out),td(t.entry),td(t.exit),
      td(liqLots(t)),td(liqNum(t.qty)),td(liqVol(t.liquidity)),td(liqNum(t.liquidity?.oi)),
      td(tradeEntryVolumeLabel(t)),td(legTxt(t)),td(tradeExcursionKnown(t)?t.mae:null),td(tradeExcursionKnown(t)?t.mfe:null),td(t.r),
      td(Number.isFinite(t.net)?t.net.toFixed(2):'–',{class:cls(t.net)})));
    if(!rows.length)rows.push(h('tr',{},td('No trades in this selected date',{colspan:17,class:'note'})));
    tbody.replaceChildren(...rows);
    countLabel.textContent=total?'Showing '+(start+1)+'–'+end+' of '+total+' trades':'Showing 0 trades';
    pageStatus.textContent=total?'Page '+(page+1)+' of '+Math.ceil(total/pageSize):'No trades';
    prev.disabled=page<=0;next.disabled=end>=total;tb.scrollTop=0;
  }
  const replayRow=e=>{
    const row=e.target.closest('tr[data-i]'),index=row?exactReplayIndex(row.dataset.i):null;
    if(index!==null)return openBacktestResultChart(res,index);
  };
  table.addEventListener('click',replayRow);
  table.addEventListener('keydown',e=>{
    if(e.key!=='Enter'&&e.key!==' ')return;
    if(!e.target.closest('tr[data-i]'))return;
    e.preventDefault();replayRow(e);
  });
  daySelect.addEventListener('change',()=>{
    if(!current()){stale();return;}
    visible=daySelect.value?byDate.get(daySelect.value)||[]:indexed;page=0;
    summary.replaceChildren(allLiquidity);
    if(daySelect.value)summary.append(renderTradeLiquiditySummary(visible.map(x=>x.trade),'Selected date: '+daySelect.value));
    renderPage();
  });
  root.append(h('div',{class:'gb-trade-pagination'},prev,pageStatus,next),tb);
  renderPage();
}


"""Existing desk browser logic."""
from desk_instrument_view import INSTRUMENT_JS
from desk_gb_ai import AI_JS
from . import research, quick_nav, market_inspector_view, derivative_archive_view, historical_stress_view
from .retained_index_stress_view import JS as RETAINED_INDEX_STRESS_JS
from .prepared_latency_view import JS as PREPARED_LATENCY_JS
from .long_backtest_client import JS as LONG_BACKTEST_JS
BACKTEST_JS=r"""
function downloadBacktestJson(value,name){
 let bytes;
 try{bytes=backtestDownloadBytes(value);}catch(e){return {error:e.message};}
 return saveBacktestBytes(bytes,name);
}
function saveBacktestBytes(bytes,name){
 const url=URL.createObjectURL(new Blob([bytes],{type:'application/json'}));
 const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);
 try{a.click();}finally{a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 return {downloaded:true};
}
async function downloadBacktestServer(path,body,name,verify,current){
 try{
  const response=await fetch(path,{method:'POST',cache:'no-store',credentials:'same-origin',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const bytes=await response.text(),value=JSON.parse(bytes);
  if(!current())return {error:'This saved report is no longer selected'};
  if(!response.ok||value.error||!verify(value))return {error:'Exact authoritative report unavailable'};
  return saveBacktestBytes(bytes,name);
 }catch(e){return {error:e.message};}
}
function backtestDownloadBytes(value,validateOnly=false){
 const receipt=value?.result?.report,modelRaw=receipt?.settings_canonical_json,savedRaw=value?.input_snapshot_canonical_json;
 if(typeof modelRaw!=='string'&&typeof savedRaw!=='string')return validateOnly?null:JSON.stringify(value,null,2);
 const equal=(a,b)=>{
  if(a===b)return true;
  if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
  const keys=Object.keys(a);return keys.length===Object.keys(b).length&&keys.every(k=>Object.hasOwn(b,k)&&equal(a[k],b[k]));
 };
 const objectJson=(obj,override)=>'{'+Object.entries(obj).flatMap(([key,v])=>{
   const encoded=Object.hasOwn(override,key)?override[key]:JSON.stringify(v);
   return encoded===undefined?[]:[JSON.stringify(key)+':'+encoded];
 }).join(',')+'}';
 const overrides={};
 if(typeof modelRaw==='string'&&!equal(JSON.parse(modelRaw),receipt.settings))throw Error('Recorded model input envelope differs');
 if(typeof savedRaw==='string'&&!equal(JSON.parse(savedRaw),value.input_snapshot))throw Error('Saved revision input envelope differs');
 if(validateOnly)return null;
 if(typeof modelRaw==='string')overrides.result=objectJson(value.result,{report:objectJson(receipt,{settings:modelRaw})});
 if(typeof savedRaw==='string')overrides.input_snapshot=savedRaw;
 return objectJson(value,overrides);
}
// The shared evidence table keeps immutable recorded values. Saved report
// tables are labelled keyboard/touch-scroll regions, not clipped cell text.
function savedBacktestTable(panel,label,headers,rows){
 if(!rows.length)return;
 labTable(panel,headers,rows);
 const scroll=panel.lastElementChild;
 if(!scroll)return; // Keep report evidence available if no table was mounted.
 scroll.classList.add('saved-backtest-table');
 scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label',label);
}
// Render retained trade evidence only. In particular, a summary-only
// legacy observation does not acquire a fabricated exit event, quantity,
// source candle or order/fill by reopening the report.
function savedTradeDetail(t,index,archive){
 const detail=node('details',''),prefix='Recorded trade '+(index+1);
 detail.append(node('summary','Trade '+(index+1)+' · recorded details'));
 const shown=v=>v==null?'Unavailable':String(v);
 const count=v=>v==null?'Unavailable':typeof v==='number'?(Number.isSafeInteger(v)&&v>=0?String(v):'Unavailable in browser numeric projection; see exact report export'):
    typeof v==='string'&&/^\d+$/.test(v)?v:'Unavailable';
 const fields=(host,label,items)=>savedBacktestTable(host,label,['Field','Recorded value'],items);
 const liquidity=(l)=>[shown(l?.candle_time),count(l?.volume),count(l?.oi),shown(l?.volume_unit),shown(l?.state)];
 const evidence=(host,label,l)=>fields(host,label,[
   ['Prior completed candle time (IST)',shown(l?.candle_time)],['Provider-reported volume',count(l?.volume)],
   ['Provider-reported OI',count(l?.oi)],['Volume unit',shown(l?.volume_unit)],['Liquidity state',shown(l?.state)],
   ['Stored contract lot size',count(l?.contract_lot_size)],['Lot status',shown(l?.lot_status)]]);
 const exitRows=(host,label,record)=>{
   const events=record.exit_details;
   if(Array.isArray(events)&&events.length){
    savedBacktestTable(host,label,['Kind','Time (IST)','Lots','Quantity','Premium ₹','Reason','Prior candle (IST)','Volume','OI','Volume unit','Liquidity'],
       events.map(e=>[shown(e?.kind),shown(e?.time),count(e?.lots),count(e?.quantity),shown(e?.price),shown(e?.why),...liquidity(e?.liquidity)]));
   }else{
    host.append(node('p','Exact exit-event list unavailable in this retained report; no event reconstructed.'));
    if(record.exit_liquidity)evidence(host,label+' · retained final exit liquidity',record.exit_liquidity);
   }
 };
 detail.append(node('p','Historical modeled observations only; no broker orders or fills. Retained report source: '+archive.spot+' · '+archive.options+'. Liquidity counts are provider-reported, not executable depth.'));
 fields(detail,prefix+' model fields',[
   ['Date (IST)',shown(t.date)],['Case',shown(t.case)],['Contract / basket',shown(t.side)],
   ['Expiry',shown(t.expiry)],['Entry time (IST)',shown(t.in)],['Exit time (IST)',shown(t.out)],
   ...(!t.basket?[['Entry modeled premium ₹',shown(t.entry)],['Exit modeled average premium ₹',shown(t.exit)]]:[]),
   [t.basket?'Basket multiplier':'Lots',count(t.lots)],[t.basket?'Basket reference lot size':'Model lot size',count(t.lot_size)],
   [t.basket?'Retained basket quantity':'Quantity',count(t.qty)],['Quantity basis',shown(t.qty_basis)],
   ['Reason',shown(t.reason)],['Gross ₹',shown(t.gross)],['Costs ₹',shown(t.costs)],['Net ₹',shown(t.net)],
   ['Position state',typeof t.open==='boolean'?(t.open?'Open mark / pending':'Closed modeled position'):'Unavailable']]);
 if(t.basket){
   if(!Array.isArray(t.legs)||!t.legs.length)detail.append(node('p','Retained basket leg details unavailable.'));
   else t.legs.forEach((leg,i)=>{
    const sub=node('details',''),name=prefix+' leg '+(i+1);
    sub.append(node('summary','Leg '+(i+1)+' · '+shown(leg.act)+' '+shown(leg.opt)+' '+shown(leg.strike)));
    fields(sub,name+' model fields',[
      ['Action',shown(leg.act)],['Option type',shown(leg.opt)],['Role',shown(leg.role)],['Strike',shown(leg.strike)],['Expiry',shown(leg.expiry)],
      ['Entry time (IST)',shown(leg.in)],['Exit time (IST)',shown(leg.out)],['Entry modeled premium ₹',shown(leg.entry)],
      ['Last modeled exit premium ₹',shown(leg.exit)],['Average modeled exit premium ₹',shown(leg.exit_avg)],
      ['Lots',count(leg.lots)],['Model lot size',count(leg.lot_size)],['Quantity',count(leg.qty)],
      ['Reason',shown(leg.why)],['Gross modeled leg P/L ₹',shown(leg.pnl)],
      ['Exit is mark',typeof leg.exit_is_mark==='boolean'?(leg.exit_is_mark?'Yes':'No'):'Unavailable']]);
    evidence(sub,name+' entry liquidity',leg.liquidity);exitRows(sub,name+' exit events',leg);
    detail.append(sub);
   });
 }else{
   evidence(detail,prefix+' entry liquidity',t.liquidity);
   exitRows(detail,prefix+' exit events',t);
   // Older reports sometimes retained only partial lot/price/time/reason.
   // These are explicitly legacy summaries, never inferred order quantities.
   if(!Array.isArray(t.exit_details)&&Array.isArray(t.legs)&&t.legs.length)
    savedBacktestTable(detail,prefix+' legacy partial summaries',['Lots','Time (IST)','Premium ₹','Reason'],
     t.legs.map(e=>[count(e?.q),shown(e?.t),shown(e?.px),shown(e?.why)]));
 }
 return detail;
}
// Retained explicit archive choice and stored scope must agree. The private
// legacy replay uses the same option_archive compatibility marker as Upstox;
// that marker alone is not provider provenance.
function retainedBacktestSources(r){
 const d=r?.dataset?.scope,spot=d?.spot_source,options=d?.option_archive;
 const unknown={spot:'Unavailable',options:'Unavailable'};
 if(options!=='upstox_option')return unknown;
 if(r.archive_source==='existing_archive'){
  const label={upstox_spot:'Upstox stored index',legacy_gb_spot:'Legacy GB stored index'};
  return typeof spot==='string'&&Object.hasOwn(label,spot)?{spot:label[spot],options:'Upstox exact archived options'}:unknown;
 }
 if(spot!=='owner_private_upstox')return unknown;
 if(r.archive_source==='private_upstox')return {spot:'Personal Upstox stored index',options:'Personal Upstox exact archived options'};
 if(r.archive_source==='private_legacy')return {spot:'Personal Upstox stored index',options:'Personal legacy archived options'};
 return unknown;
}
// Present only fields retained in the immutable completed report. Validation
// does not rebuild analytics, infer absent observations or run a calculation.
function retainedBacktestAnalytics(result){
 const panel=node('section','');panel.append(node('h4','Recorded Backtest analytics'),
  node('p','These are retained model results only. Missing or inconsistent evidence is unavailable, not zero. No backtest rerun.'));
 const finite=v=>typeof v==='number'&&Number.isFinite(v);
 const count=v=>Number.isSafeInteger(v)&&v>=0;
 const iso=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T00:00:00Z'))&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
 const year=v=>typeof v==='string'&&/^[1-9]\d{3}$/.test(v);
 const month=v=>typeof v==='string'&&/^[1-9]\d{3}-(0[1-9]|1[0-2])$/.test(v);
 const shown=v=>finite(v)?String(v):'Unavailable';
 const unavailable=(host,what)=>host.append(node('p',what+' unavailable in this retained report.'));
 const adv=result.an?.adv,tradeCount=result.trades.length;
 function detail(title,render){
  const host=node('details','');host.append(node('summary',title));let mounted=false;
  host.ontoggle=()=>{if(host.open&&!mounted){mounted=true;render(host);}};
  panel.append(host);
 }
 function period(host,key,label,valid,cap){
  const rows=result[key],seen=new Set();
  if(!Array.isArray(rows)||rows.length>cap||!rows.every((r,i)=>{
     if(!r||!valid(r.k)||seen.has(r.k)||(i>0&&rows[i-1]?.k>=r.k)||!count(r.n)||r.n===0||!finite(r.net))return false;
     seen.add(r.k);return true;
  })||rows.reduce((total,r)=>total+r.n,0)!==tradeCount){unavailable(host,label);return;}
  if(!rows.length){host.append(node('p','No recorded traded '+label.toLowerCase()+'.'));return;}
  savedBacktestTable(host,label+' retained results',['Period','Trades','Gross ₹','Costs ₹','Net ₹'],
   rows.map(r=>[r.k,String(r.n),shown(r.gross),shown(r.costs),shown(r.net)]));
 }
 detail('Recorded monthly / yearly P&L',host=>{
  host.append(node('p','Observed traded periods only; absent periods are not zero-filled.'));
  period(host,'monthly','Months',month,1200);period(host,'yearly','Years',year,100);
 });
 // SVG coordinates are presentation geometry of the retained points, not a
 // numerical replay. Separate null runs; no interpolated or inserted data.
 function lines(host,title,dates,series){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
  svg.setAttribute('viewBox','0 0 640 160');svg.setAttribute('width','100%');
  svg.setAttribute('height','160');svg.setAttribute('role','img');svg.setAttribute('aria-label',title);
  const values=series.flatMap(s=>s.values.filter(finite));
  if(!values.length)return;
  const lo=Math.min(...values),hi=Math.max(...values),scale=Math.max(Math.abs(lo),Math.abs(hi),1);
  const span=hi/scale-lo/scale,start=Date.parse(dates[0]+'T00:00:00Z'),end=Date.parse(dates.at(-1)+'T00:00:00Z');
  const x=d=>end===start?320:20+600*(Date.parse(d+'T00:00:00Z')-start)/(end-start);
  const y=v=>span===0?80:140-120*(v/scale-lo/scale)/span;
  for(const set of series){
   let points=[];
   const draw=()=>{
    if(!points.length)return;
    const shape=document.createElementNS(ns,points.length===1?'circle':'polyline');
    if(points.length===1){shape.setAttribute('cx',String(points[0][0]));shape.setAttribute('cy',String(points[0][1]));shape.setAttribute('r','3');shape.setAttribute('fill',set.color);}
    else{shape.setAttribute('points',points.map(p=>p.join(',')).join(' '));shape.setAttribute('fill','none');shape.setAttribute('stroke',set.color);shape.setAttribute('stroke-width','2');shape.setAttribute('vector-effect','non-scaling-stroke');}
    svg.append(shape);points=[];
   };
   set.values.forEach((v,i)=>{if(finite(v))points.push([x(dates[i]),y(v)]);else draw();});draw();
  }
  host.append(node('h5',title),svg,node('p',dates[0]+' → '+dates.at(-1)+' · retained range ₹'+shown(lo)+' to ₹'+shown(hi)));
 }
 const sync=adv?.sync;
 const validSync=Array.isArray(sync?.dates)&&sync.dates.length>0&&sync.dates.length<=1002&&
  sync.dates.every((d,i)=>iso(d)&&(!i||sync.dates[i-1]<d))&&Array.isArray(sync.eq)&&Array.isArray(sync.dd)&&
  sync.eq.length===sync.dates.length&&sync.dd.length===sync.dates.length&&
  sync.eq.every(finite)&&sync.dd.every(v=>finite(v)&&v<=0);
 detail('Recorded equity / drawdown chart',host=>{
  if(!validSync){unavailable(host,'Sampled equity and drawdown');return;}
  const basis=adv?.sample_scope,knownBasis=basis?.equity_basis==='daily_net_model_pnl'&&
    count(basis.eligible_days)&&basis.eligible_days>=sync.dates.length&&count(basis.traded_days)&&
    count(basis.zero_trade_days)&&basis.traded_days+basis.zero_trade_days===basis.eligible_days&&basis.exchange_calendar_certified===false;
  host.append(node('p',knownBasis?'Daily net model P/L · '+basis.eligible_days+' eligible observed days; exchange coverage not certified. Retained sampled points only.':
    'Retained sampled points; exact observation basis unavailable. No complete calendar or live performance claim.'));
  const spotValid=Array.isArray(sync.spot)&&sync.spot.length===sync.dates.length&&sync.spot.every(v=>v===null||finite(v))&&count(sync.benchmark_observed)&&
    (!knownBasis||sync.benchmark_observed<=basis.eligible_days)&&sync.benchmark_observed>=sync.spot.filter(finite).length&&
    (sync.benchmark_observed===0?sync.benchmark_base_date===null:iso(sync.benchmark_base_date)&&
      sync.benchmark_base_date>=sync.dates[0]&&sync.benchmark_base_date<=sync.dates.at(-1)&&
      sync.spot.every((v,i)=>v===null||sync.dates[i]>=sync.benchmark_base_date));
  const spot=spotValid?sync.spot:null,reference=spot?.some(finite)===true;
  const sets=[{values:sync.eq,color:'#36d6a0'}];
  if(reference){sets.push({values:spot,color:'#9fb7ff'});host.append(node('p','Green: modeled equity · Blue: retained spot benchmark reference. Benchmark base '+sync.benchmark_base_date+'; '+sync.benchmark_observed+' observed source dates before sampling. Gaps remain gaps.'));}
  else host.append(node('p','Recorded spot benchmark unavailable; no substitute.'));
  lines(host,'Recorded cumulative model P&L (₹)',sync.dates,sets);
  lines(host,'Recorded drawdown (₹)',sync.dates,[{values:sync.dd,color:'#f6c758'}]);
  savedBacktestTable(host,'Retained sampled equity and drawdown',['Observed date','Equity ₹','Drawdown ₹','Spot benchmark ₹'],
   sync.dates.map((d,i)=>[d,shown(sync.eq[i]),shown(sync.dd[i]),spot?shown(spot[i]):'Unavailable']));
 });
 detail('Recorded per-trade cumulative P/L',host=>{
  const equity=result.equity;
  if(!Array.isArray(equity)||equity.length!==tradeCount||!equity.every(finite)){unavailable(host,'Per-trade cumulative P/L');return;}
  if(!equity.length){host.append(node('p','No recorded simulated trade points.'));return;}
  const rows=node('div',''),pager=node('div','');host.append(node('p','Cumulative values stored with each modeled trade, not recalculated from browser totals.'),rows,pager);
  let offset=0;
  const paint=()=>{
   rows.replaceChildren();pager.replaceChildren();
   const points=equity.slice(offset,offset+25);
   savedBacktestTable(rows,'Retained per-trade cumulative P/L',['Trade','Recorded date','Cumulative P/L ₹'],
    points.map((v,i)=>[String(offset+i+1),iso(result.trades[offset+i]?.date)?result.trades[offset+i].date:'Unavailable',shown(v)]));
   pager.append(node('span',(offset+1)+'–'+(offset+points.length)+' / '+equity.length));
   for(const [label,delta] of [['Previous equity rows',-25],['Next equity rows',25]]){
    const button=node('button',label);button.type='button';button.disabled=offset+delta<0||offset+delta>=equity.length;
    button.onclick=()=>{if(button.disabled||!pager.contains(button))return;offset+=delta;paint();};pager.append(button);
   }
  };paint();
 });
 detail('Recorded drawdown episodes',host=>{
  const rows=adv?.top_dd;
  if(!Array.isArray(rows)||rows.length>5||rows.some(r=>!r||!iso(r.from)||!iso(r.trough)||r.from>r.trough||
     !(Object.hasOwn(r,'to')&&(r.to===null||iso(r.to)&&r.to>=r.trough))||!finite(r.dd)||r.dd>=0||!count(r.days)||r.days===0)){
    unavailable(host,'Drawdown episodes');return;
  }
  if(!rows.length){host.append(node('p','No drawdown episode recorded in this retained report.'));return;}
  savedBacktestTable(host,'Retained top drawdown episodes',['From','Trough','Recovered','Drawdown ₹','Observed days'],
   rows.map(r=>[r.from,r.trough,r.to===null?'Not recovered in retained window':r.to,shown(r.dd),String(r.days)]));
 });
 detail('Recorded time / month P&L buckets',host=>{
  host.append(node('p','Recorded heatmap buckets only. Unobserved combinations are not filled.'));
  const down={'সোম':'Mon','মঙ্গল':'Tue','বুধ':'Wed','বৃহ':'Thu','শুক্র':'Fri','শনি':'Sat','রবি':'Sun'};
  const slot=adv?.heat_slot,seen=new Set(),slotOK=Array.isArray(slot)&&slot.length<=336&&slot.every(r=>{
   if(!r||typeof r.dow!=='string'||!Object.hasOwn(down,r.dow)||typeof r.slot!=='string'||
      !/^([01]\d|2[0-3]):[0-5]\d$/.test(r.slot)||!finite(r.net))return false;
   const k=r.dow+' '+r.slot;if(seen.has(k))return false;seen.add(k);return true;
  });
  if(slotOK&&slot.length)savedBacktestTable(host,'Retained entry time P&L buckets',['Weekday','Entry slot','Net ₹'],slot.map(r=>[down[r.dow],r.slot,shown(r.net)]));
  else if(slotOK)host.append(node('p','No recorded entry-time buckets.'));
  else unavailable(host,'Entry-time buckets');
  const months=adv?.heat_month,keys=new Set(),monthOK=Array.isArray(months)&&months.length<=1200&&months.every(r=>{
   if(!r||!year(r.y)||!Number.isInteger(r.m)||r.m<1||r.m>12||!finite(r.net))return false;
   const k=r.y+'-'+r.m;if(keys.has(k))return false;keys.add(k);return true;
  });
  if(monthOK&&months.length)savedBacktestTable(host,'Retained monthly P&L buckets',['Year','Month','Net ₹'],months.map(r=>[r.y,String(r.m),shown(r.net)]));
  else if(monthOK)host.append(node('p','No recorded monthly P&L buckets.'));
  else unavailable(host,'Monthly P&L buckets');
 });
 return panel;
}
// Compare user-selected retained completed reports only. Copy primitive
// evidence, not mutable report objects, and never calculate missing metrics.
function retainedBacktestCompareSummary(r){
 const uuid=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(v);
 const hash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)?v:null;
 const finite=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
 const count=v=>Number.isSafeInteger(v)&&v>=0?v:null;
 const day=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T00:00:00Z'))&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
 const range=(a,b)=>day(a)&&day(b)&&a<=b?a+' → '+b:null;
 if(!r||!uuid(r.run_id)||typeof r.strategy_id!=='string'||!r.strategy_id||!hash(r.snapshot_hash)||
    typeof r.instrument!=='string'||!r.instrument||r.backtest_performed!==true||
    r.execution_eligible!==false||r.live_orders_enabled!==false||!Array.isArray(r.result?.trades))return null;
 const a=r.result.stats?.all,meta=r.result.meta,dataset=r.dataset,scope=dataset?.scope,receipt=r.result.report;
 const n=count(a?.n)===r.result.trades.length?count(a.n):null;
 const wins=count(a?.wins),losses=count(a?.losses),flat=count(a?.flat);
 const outcomes=n!==null&&wins!==null&&losses!==null&&flat!==null&&wins+losses+flat===n?
   String(wins)+' / '+String(losses)+' / '+String(flat):null;
 const source=retainedBacktestSources(r);
 return Object.freeze({
  run:r.run_id,strategy:r.strategy_id,revision:r.snapshot_hash,instrument:r.instrument,
  archiveSource:source.spot!=='Unavailable'&&source.options!=='Unavailable'?
   source.spot+' · '+source.options:null,
  archiveWindow:scope?.instrument===r.instrument?range(scope.first,scope.last):null,
  observedWindow:range(meta?.from,meta?.to),observedSessions:count(meta?.days),
  sourceHash:hash(dataset?.dataset_sha256),modelArchiveHash:hash(receipt?.archive?.dataset_sha256),
  modelSettingsHash:hash(receipt?.settings_sha256),
  trades:n,outcomes,gross:finite(a?.gross),costs:finite(a?.costs),net:finite(a?.net),
  drawdown:finite(a?.dd),drawdownBasis:a?.drawdown_basis==='trade_list_cumulative_pnl'?'Trade-list cumulative P/L':null
 });
}
function renderRetainedBacktestComparison(host,pinned,current,crossRevision=false){
 if(!pinned||!current||pinned.run===current.run)return false;
 const sameRevision=pinned.strategy===current.strategy&&pinned.revision===current.revision&&pinned.instrument===current.instrument;
 if(crossRevision?sameRevision:!sameRevision)return false;
 const scopeFields=['archiveSource','archiveWindow','observedWindow','observedSessions','sourceHash','modelArchiveHash','modelSettingsHash','drawdownBasis'];
 const different=pinned.instrument!==current.instrument||scopeFields.some(k=>pinned[k]!==null&&current[k]!==null&&pinned[k]!==current[k]);
 const matching=scopeFields.every(k=>pinned[k]!==null&&current[k]!==null&&pinned[k]===current[k]);
 host.append(node('h5',crossRevision?'Recorded cross-revision comparison':'Recorded completed reports comparison'),
  node('p',different?'Recorded scope differs across the retained fields.':matching?'Recorded scope matches across the retained fields.':'Recorded scope unknown: one or more required fields were not retained.'),
  node('p',crossRevision?'Different saved revisions, side-by-side retained observations only. No normalization, combined portfolio P/L, ranking or live recommendation.':'Side-by-side retained observations for this saved revision only. No normalization, combined portfolio P/L, ranking or live recommendation.'));
 const shown=v=>v===null?'Unavailable':String(v);
 const fields=[['Run ID','run'],...(crossRevision?[['Strategy name','strategyName'],['Strategy ID','strategy']]:[]),['Saved revision hash','revision'],['Instrument','instrument'],
  ['Archive source','archiveSource'],['Archive requested window','archiveWindow'],['Modeled observation window','observedWindow'],
  ['Observed modeled sessions','observedSessions'],['Source dataset receipt hash','sourceHash'],
  ['Model archive hash','modelArchiveHash'],['Model settings hash','modelSettingsHash'],
  ['Trades','trades'],['Winning / losing / flat trades','outcomes'],['Gross ₹','gross'],['Costs ₹','costs'],
  ['Net ₹','net'],['Recorded drawdown ₹','drawdown'],['Recorded drawdown basis','drawdownBasis']];
 savedBacktestTable(host,crossRevision?'Retained cross-revision completed reports comparison':'Retained completed reports comparison',['Field','Pinned report','Current report'],
  fields.map(([label,k])=>[label,shown(pinned[k]),shown(current[k])]));
 return true;
}
function savedBacktestPanel(s,row,crossSession=null){
 const panel=node('details','');panel.append(node('summary','Backtest saved revision'));
 const form=node('form',''),output=node('div','');output.setAttribute('role','status');
 const cutoffLabel=node('label','Archive cutoff (optional)'),cutoff=node('input','');
 cutoff.type='date';cutoff.name='archive_end';cutoff.min='2000-01-01';cutoffLabel.append(cutoff);
 const cutoffHint=node('p','Leave blank for the latest verified archive. This does not change the saved strategy.');
 const archiveLabel=node('label','Backtest data source'),archive=node('select','');
 archive.name='archive_source';archive.setAttribute('aria-label','Backtest data source');
 for(const [value,title] of [['existing_archive','Existing VPS archive'],['private_upstox','Personal Upstox archive'],['private_legacy','Personal legacy option archive']]){
  const o=node('option',title);o.value=value;archive.append(o);
 }
 archive.value='existing_archive';archiveLabel.append(archive);
 const label=node('label','Trading days'),days=node('input','');days.type='number';days.name='days';
 days.min='1';days.step='1';days.inputMode='numeric';days.required=true;days.disabled=true;label.append(days);
 const coverageLine=node('p','Open to check the saved archive coverage.');coverageLine.setAttribute('role','status');
 const run=node('button','Run historical backtest');run.type='submit';run.disabled=true;
 const retry=node('button','Check archive availability');retry.type='button';retry.disabled=false;
 const archiveReasons={
   archive_cutoff_not_completed:'Choose a completed date, before today in IST.',
   archive_cutoff_outside_saved_revision:'This date is outside the saved strategy window.',
   saved_revision_outside_completed_archive_window:'The saved strategy dates do not include a completed archive window.',
   secondary_index_research_only:'Secondary-index rules are historical setup research only. Open Screener → Saved Strategy Historical Entry Conditions.',
   no_reviewed_fully_covered_session:'No fully covered reviewed trading session was verified.',
   exact_option_archive_proof_unavailable:'Exact archived option evidence could not be verified within the bounded reader.',
   saved_strategy_option_scope_unverified:'The saved strategy does not identify supported enabled CE/PE option sides.',
   no_complete_exact_option_archive_in_checked_window:'No complete archived contract evidence for all option sides used by this strategy in the checked window.',
   saved_strategy_archive_fit_unverified:'The saved strategy could not be evaluated against the selected archived inputs.',
   private_upstox_account_unavailable:'The selected personal archive requires a verified own Upstox account.',
   archive_coverage_changed:'The archive changed since its proof. Check availability again.',
   archive_coverage_unavailable:'The archive coverage is no longer verified.',
   market_service_unavailable:'The stored market reader is unavailable.',
   rate_limited:'The Backtest service is busy. Retry the archive check.'
 };
 const archiveReason=(code,fallback)=>typeof code==='string'&&Object.hasOwn(archiveReasons,code)?archiveReasons[code]:fallback;
 const isoArchiveDay=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&
   Number.isFinite(Date.parse(value+'T00:00:00Z'))&&new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
 const checkedArchiveSpan=r=>isoArchiveDay(r.checked_first)&&isoArchiveDay(r.checked_last)&&r.checked_first<=r.checked_last?
   ' Checked archive window: '+r.checked_first+' → '+r.checked_last+'.':'';
 // Current receipts include the exact newest-first eligible suffix. An old
 // receipt may omit it, but an explicitly inconsistent list is never usable.
 const coveredDateMap=(r,planned)=>{
  if(!Object.hasOwn(r,'covered_dates'))return {state:'unavailable'};
  const dates=r.covered_dates;
  if(!Array.isArray(dates)||dates.length!==r.max_days||dates[0]!==r.through_date||
     !dates.every((d,i)=>isoArchiveDay(d)&&(!i||dates[i-1]>d)))return {state:'invalid'};
  const checked=Object.hasOwn(r,'checked_first')||Object.hasOwn(r,'checked_last');
  if(checked&&(!isoArchiveDay(r.checked_first)||!isoArchiveDay(r.checked_last)||r.checked_first>r.checked_last||
     dates.some(d=>d<r.checked_first||d>r.checked_last)))return {state:'invalid'};
  if(planned.archive_end&&(!isoArchiveDay(planned.archive_end)||dates[0]>planned.archive_end||
     checked&&r.checked_last>planned.archive_end))return {state:'invalid'};
  return {state:'verified',dates:dates.slice(),checked:checked?[r.checked_first,r.checked_last]:null};
 };
 const datePreview=node('div',''),dateSelection=node('p',''),dateNote=node('p',''),dateDetails=node('details','');
 datePreview.hidden=true;dateSelection.setAttribute('role','status');datePreview.append(dateNote,dateSelection,dateDetails);
 let eligibleDateMap=null;
 const clearDatePreview=()=>{
  eligibleDateMap=null;datePreview.hidden=true;dateNote.textContent='';dateSelection.textContent='';
  dateDetails.replaceChildren();dateDetails.open=false;dateDetails.hidden=true;
 };

 const identity={strategy_id:s.strategy_id,snapshot_hash:s.snapshot_hash};
 const selected=()=>({...identity,archive_source:archive.value,...(cutoff.value?{archive_end:cutoff.value}:{})});
 let availability=null,busy=false,token=0,durationRevision=0,lastDuration=days.value,coveragePending=null;
 // History-list requests and result-selection intents are separate. A late
 // stored-report read must not replace a newer report or explicit run.
 let historySeq=0,reportSeq=0;
 const attached=()=>row.isConnected&&panel.isConnected&&row.contains(panel);
 let pinned=null,visibleComparison=null;
 const pinStatus=node('p','No completed report pinned for comparison.');
 pinStatus.setAttribute('role','status');
 const clearPin=node('button','Clear pinned Backtest report');clearPin.type='button';clearPin.disabled=true;
 const resetPin=()=>{
  pinned=null;pinStatus.textContent='No completed report pinned for comparison.';clearPin.disabled=true;
  if(visibleComparison)visibleComparison.replaceChildren();
 };
 const checkPin=()=>{
  if(pinned&&(pinned.epoch!==epoch||!attached()||!panel.open))resetPin();
  return pinned;
 };
 clearPin.onclick=()=>{if(attached()&&panel.open)resetPin();};
 // Cross-revision pinning is provided only by the authenticated Quant
 // Results host. Standalone Desk retains its original panel-local pin.
 let visibleCrossComparison=null,crossSummary=null;
 const crossStatus=crossSession?node('p','No cross-revision report pinned.'):null;
 const clearCross=crossSession?node('button','Clear cross-revision Backtest pin'):null;
 if(crossStatus)crossStatus.setAttribute('role','status');
 if(clearCross){clearCross.type='button';clearCross.disabled=true;}
 const refreshCrossComparison=()=>{
  if(!crossSession)return;
  if(visibleCrossComparison)visibleCrossComparison.replaceChildren();
  const prior=crossSession.read(panel);
  if(!prior){
   crossStatus.textContent='No cross-revision report pinned.';clearCross.disabled=true;return;
  }
  crossStatus.textContent='Cross-revision pin: '+(prior.strategyName??'Unavailable')+' · run '+prior.run;
  clearCross.disabled=false;
  if(!visibleCrossComparison||!crossSummary)return;
  const current=crossSession.describe(panel,crossSummary);
  if(!current)return;
  if(prior.strategy===current.strategy&&prior.revision===current.revision&&prior.instrument===current.instrument){
   visibleCrossComparison.append(node('p','Cross-revision baseline pinned. Choose another saved revision, then open a completed report.'));return;
  }
  renderRetainedBacktestComparison(visibleCrossComparison,prior,current,true);
 };
 if(clearCross)clearCross.onclick=()=>{crossSession.clear(panel);refreshCrossComparison();};

 const verified=()=>availability?.state==='verified'&&(availability.archive_end??'')===cutoff.value&&availability.archive_source===archive.value;
 const usable=()=>verified()&&days.validity.valid&&Number.isInteger(Number(days.value))
    &&Number(days.value)>=1&&Number(days.value)<=availability.max_days;
 const renderDatePreview=()=>{
  if(!verified()||!eligibleDateMap){datePreview.hidden=true;return;}
  datePreview.hidden=false;
  if(eligibleDateMap.state!=='verified'){
   dateNote.textContent='Exact eligible session dates unavailable in this receipt; the server still requires the verified count and archive token.';
   dateSelection.textContent='Selected exact date window unavailable.';
   dateDetails.hidden=true;dateDetails.replaceChildren();return;
  }
  const dates=eligibleDateMap.dates,n=Number(days.value),selected=usable()?n:0;
  dateNote.textContent=(eligibleDateMap.checked?'Checked archive window: '+eligibleDateMap.checked[0]+' → '+eligibleDateMap.checked[1]+'. ':
    'Checked archive window unavailable in this receipt. ')+'Only listed sessions are verified; other dates are not classified as missing or closed.';
  dateSelection.textContent=selected?'Selected archive date window: '+dates[selected-1]+' → '+dates[0]+' · '+selected+' listed session'+(selected===1?'':'s')+' (IST).':
    'Choose a valid trading-day count to preview the exact date window.';
  const list=node('ol','');
  dates.forEach((d,i)=>list.append(node('li',d+(i<selected?' · Selected':''))));
  dateDetails.replaceChildren(node('summary','Exact eligible sessions ('+dates.length+') · newest first'),list);
  dateDetails.hidden=false;
 };

 const clearResult=()=>{
  checkPin();reportSeq++;visibleComparison=null;visibleCrossComparison=null;crossSummary=null;output.replaceChildren();
  if(typeof gbForgetVisibleBacktest==='function')gbForgetVisibleBacktest(panel);
 };
 days.oninput=()=>{
  if(days.value!==lastDuration){
   lastDuration=days.value;durationRevision++;clearResult();
  }
  run.disabled=busy||!usable();renderDatePreview();
 };
 let pendingRun=null;
 function renderReport(r){
   const d=r.dataset,archiveLabels=retainedBacktestSources(r);
   if(!d||r.strategy_id!==s.strategy_id||r.snapshot_hash!==s.snapshot_hash||r.instrument!==s.instrument||r.execution_eligible!==false||r.live_orders_enabled!==false)throw Error('Invalid historical result scope');
   if(r.backtest_performed!==true||!r.result||!Array.isArray(r.result.trades))throw Error('Invalid historical result scope');
   if(panel.open&&typeof gbAcceptVisibleBacktest==='function')gbAcceptVisibleBacktest(identity,r,panel);
   const a=r.result.stats?.all||{},meta=r.result.meta||{};
   const shown=v=>v==null?'Unavailable':String(v);
   output.replaceChildren(node('h4','Historical simulation · not a live certification'),
    node('p','Stored sources: '+archiveLabels.spot+' · '+archiveLabels.options),
    node('p','Revision '+s.snapshot_hash.slice(0,12)+' · Spot rows '+shown(d.spot_rows)+' · Option rows '+shown(d.option_rows)),
    node('p','Trades '+shown(a.n)+' · Net ₹'+shown(a.net)+' · Win % '+shown(a.win)+' · Drawdown ₹'+shown(a.dd)),
    node('p','Observed sessions '+shown(meta.days)+' · Coverage not certified · No real orders authorized.'));
   if(meta.skipped&&Object.keys(meta.skipped).length)output.append(node('p','Skipped observations: '+JSON.stringify(meta.skipped)));
   output.append(retainedBacktestAnalytics(r.result));
   const compare=retainedBacktestCompareSummary(r),compareHost=node('div','');
   const selectionEpoch=epoch,selectionSerial=reportSeq;
   visibleComparison=compareHost;
   const selectedNow=()=>selectionEpoch===epoch&&selectionSerial===reportSeq&&attached()&&panel.open&&output.contains(compareHost);
   const refreshComparison=()=>{
    compareHost.replaceChildren();
    const prior=checkPin();
    if(!prior||!compare)return;
    if(prior.summary.run===compare.run){compareHost.append(node('p','Pinned current completed report. Open another saved report for comparison.'));return;}
    if(!renderRetainedBacktestComparison(compareHost,prior.summary,compare))compareHost.append(node('p','Pinned comparison is unavailable for this exact saved revision.'));
   };
   if(compare){
    const pinButton=node('button','Pin this completed report for comparison');pinButton.type='button';
    pinButton.onclick=()=>{
     checkPin();if(!selectedNow()||!output.contains(pinButton))return;
     pinned={epoch:selectionEpoch,summary:compare};
     pinStatus.textContent='Pinned completed run '+compare.run+' · this saved revision only.';clearPin.disabled=false;
     refreshComparison();
    };
    output.append(pinButton);
   }else output.append(node('p','Completed report identity unavailable for comparison.'));
   output.append(compareHost);refreshComparison();
   if(crossSession){
    crossSummary=compare;visibleCrossComparison=node('div','');
    if(compare&&crossSession.describe(panel,compare)){
     const crossButton=node('button','Pin for cross-revision comparison');crossButton.type='button';
     crossButton.onclick=()=>{
      refreshCrossComparison();
      if(!selectedNow()||!output.contains(crossButton))return;
      if(crossSession.pin(panel,compare))refreshCrossComparison();
     };
     output.append(crossButton);
    }
    output.append(visibleCrossComparison);
    crossSession.attach(panel,refreshCrossComparison);refreshCrossComparison();
   }
   if(r.run_id){
    output.append(node('p','Automatically saved run '+r.run_id+' · Reopen from Strategy Library without rerunning.'));
    const download=node('button','Download full saved report JSON');download.type='button';
    const downloadStatus=node('p','');downloadStatus.setAttribute('role','status');
    download.onclick=async()=>{
     if(!attached()||!output.contains(download))return;
     try{backtestDownloadBytes(r,true);}catch(e){downloadStatus.textContent=e.message+' · download withheld.';return;}
     const current=()=>attached()&&output.contains(download),verify=v=>v.run_id===r.run_id&&v.strategy_id===r.strategy_id&&
       v.snapshot_hash===r.snapshot_hash&&v.instrument===r.instrument&&v.execution_eligible===false&&v.live_orders_enabled===false&&
       v.result?.report?.settings_sha256===r.result?.report?.settings_sha256&&
       v.result?.report?.archive?.dataset_sha256===r.result?.report?.archive?.dataset_sha256;
     const answer=await downloadBacktestServer('/api/workspace/backtest/report',{run_id:r.run_id},'gb-backtest-'+r.run_id+'.json',verify,current);
     if(answer?.error&&current())downloadStatus.textContent=answer.error+' · download withheld. No backtest rerun.';
    };
    const snapshot=node('details','');snapshot.append(node('summary','Exact saved input snapshot'),node('pre',typeof r.input_snapshot_canonical_json==='string'?r.input_snapshot_canonical_json:JSON.stringify(r.input_snapshot,null,2)));
    output.append(download,snapshot,downloadStatus);
    output.append(node('p',typeof r.input_snapshot_canonical_json==='string'&&typeof r.result.report?.settings_canonical_json==='string'?'Download reads the authoritative saved report, including exact model/revision JSON and numeric payload. Loaded model precision is not raw provider-count attestation. Matching source archive and engine required for replay.':'Legacy report: authoritative stored bytes remain downloadable, but exact producer input JSON or saved revision hash evidence may be unavailable.'));
   }
   const tradeHost=node('div',''),pager=node('div',''),chartHost=node('div','');let offset=0,chartSeq=0;
   const openChart=async(index,leg)=>{
    const gen=epoch,seq=++chartSeq;chartHost.replaceChildren(node('p','Reading saved chart…'));
    try{
     const chart=await api('/api/workspace/backtest/report/chart',{run_id:r.run_id,trade_index:index,leg_index:leg});
     if(gen!==epoch||seq!==chartSeq||!attached()||!output.contains(chartHost))return;
     if(!Array.isArray(chart.spot)||!Array.isArray(chart.prem)){
      chartHost.replaceChildren(node('p','Saved chart unavailable; no current dataset substituted.'));return;
     }
     chartHost.replaceChildren(node('h4','Recorded historical chart · simulated trade'));
     const selectedTrade=r.result.trades[index], cases=r.result.report?.settings?.cases,e=chart.case_evidence;
     const names=Array.isArray(cases)?cases.map((c,i)=>c?.name===selectedTrade?.case?i:-1).filter(i=>i>=0):[];
     const hasIndex=selectedTrade?.case_index!=null,ci=hasIndex?selectedTrade.case_index:names.length===1?names[0]:-1;
     const identity=Number.isSafeInteger(ci)&&names.includes(ci)&&cases[ci]?.on===true;
     const exact=identity&&e?.state==='exact_case_index'&&hasIndex&&e.case_index===ci&&e.case_name===selectedTrade.case;
     const legacy=identity&&names.length===1&&(e==null||!hasIndex&&e.state==='unique_legacy_name'&&e.case_index===ci&&e.case_name===selectedTrade.case);
     chartHost.append(node('p',exact?'Recorded strategy case #'+(ci+1)+' · '+selectedTrade.case:
      legacy?'Legacy case name unique in recorded settings; no exact case-index chart receipt.':
       'Case identity ambiguous or unmatched; only retained candles and trade markers are shown.'));

     for(const [title,scope,bars] of [['Spot','spot',chart.spot],['Premium','prem',chart.prem]]){
      const plot=node('div',''),cursor=node('p','');chartHost.append(node('h5',title),plot,cursor);
      if(typeof renderResearchCloseChart==='function'){
       renderResearchCloseChart(bars.map(b=>({t:b.t,day:new Date(b.t*1000).toISOString().slice(11,16),
        open:b.o,high:b.h,low:b.l,close:b.c})),plot,cursor,'intraday',null,{scope,marks:chart.marks?.[scope],spot_reference_evidence:chart.marks?.spot_reference_evidence});
      }
      const details=node('details','');details.append(node('summary',title+' recorded OHLC'));
      savedBacktestTable(details,title+' recorded OHLC',['Time coordinate','Open','High','Low','Close'],bars.map(b=>[new Date(b.t*1000).toISOString().slice(11,16),b.o,b.h,b.l,b.c]));chartHost.append(details);
     }
     const trade=r.result.trades[index];
     if(trade?.basket){
      const plan=trade.legs?.[leg]?.chart_levels, names={'এন্ট্রি':'Entry reference','SL':'Initial SL','টার্গেট':'Target','T1':'T1','T2':'T2'};
      const expected=plan&&Array.isArray(plan.partial_targets)?[['এন্ট্রি',plan.raw_entry],
       ...(plan.initial_sl==null?[]:[['SL',plan.initial_sl]]),...(plan.target==null?[]:[['টার্গেট',plan.target]]),
       ...plan.partial_targets.map(t=>[t?.tag,t?.price])]:null;
      const verified=chart.level_evidence==='recorded_basket_initial_plan'&&expected&&Array.isArray(chart.lines)&&
       expected.every(([name,v])=>Object.hasOwn(names,name)&&Number.isFinite(v)&&v>0)&&
       new Set(expected.map(x=>x[0])).size===expected.length&&chart.lines.length===expected.length&&
       chart.lines.every((l,i)=>l&&l.name===expected[i][0]&&l.v===expected[i][1]);
      if(verified){
       chartHost.append(node('p','Selected leg · recorded initial modeled plan. Trailing level history not retained; not broker order evidence.'));
       savedBacktestTable(chartHost,'Recorded basket leg initial levels',['Level','Premium ₹'],expected.map(([name,v])=>[names[name],v]));
      }else chartHost.append(node('p','Selected basket leg initial levels unavailable; parent-case levels are not substituted.'));
     }
     const dl=node('button','Download exact saved chart JSON');dl.type='button';
     dl.onclick=async()=>{
      const current=()=>gen===epoch&&seq===chartSeq&&attached()&&chartHost.contains(dl);
      if(!current())return;
      const verify=v=>Array.isArray(v.spot)&&Array.isArray(v.prem)&&JSON.stringify(v)===JSON.stringify(chart);
      const answer=await downloadBacktestServer('/api/workspace/backtest/report/chart',
       {run_id:r.run_id,trade_index:index,leg_index:leg},'gb-chart-'+r.run_id+'-'+index+'-'+leg+'.json',verify,current);
      if(answer?.error&&current())chartHost.append(node('p',answer.error+' · chart download withheld.'));
     };chartHost.append(dl);
    }catch(e){if(gen===epoch&&seq===chartSeq&&attached())chartHost.replaceChildren(node('p',e.message));}
   };
   const paint=()=>{
    tradeHost.replaceChildren();pager.replaceChildren();
    const rows=r.result.trades.slice(offset,offset+25);
    if(!rows.length){tradeHost.append(node('p','No simulated trades in this window.'));return;}
    savedBacktestTable(tradeHost,'Recorded trades',['Date','Entry','Exit','Contract','Qty','Net ₹','Liquidity'],rows.map(t=>[
      shown(t.date),shown(t.in),shown(t.out),shown(t.side),shown(t.qty),shown(t.net),
      t.basket?'Per-leg evidence':shown(t.liquidity?.state)]));
    for(const t of rows){if(!t.basket||!Array.isArray(t.legs))continue;
     const legs=node('details','');legs.append(node('summary','Basket '+shown(t.date)+' '+shown(t.in)));
     savedBacktestTable(legs,'Recorded basket legs',['Leg','Strike','Expiry','Entry','Exit','Qty','Liquidity'],t.legs.map(k=>[
       [k.act,k.opt].join(' '),shown(k.strike),shown(k.expiry),shown(k.entry),shown(k.exit),shown(k.qty),shown(k.liquidity?.state)]));tradeHost.append(legs);}
    rows.forEach((t,i)=>tradeHost.append(savedTradeDetail(t,offset+i,archiveLabels)));
    if(r.run_id)rows.forEach((t,i)=>{
      const n=t.basket&&Array.isArray(t.legs)?t.legs.length:1;
      for(let leg=0;leg<n;leg++){const index=offset+i,btn=node('button','Trade '+(index+1)+(n>1?' · Leg '+(leg+1):'')+' · Saved chart');btn.type='button';btn.onclick=()=>openChart(index,leg);tradeHost.append(btn);}
    });
    pager.append(node('span',(offset+1)+'–'+(offset+rows.length)+' / '+r.result.trades.length));
    for(const [label,delta] of [['Previous trades',-25],['Next trades',25]]){const btn=node('button',label);btn.type='button';btn.disabled=offset+delta<0||offset+delta>=r.result.trades.length;btn.onclick=()=>{offset+=delta;paint();};pager.append(btn);}
   };
   paint();output.append(tradeHost,pager,chartHost);
   for(const note of r.limitations||[])output.append(node('p',String(note)));
 }
 const history=node('div',''),showHistory=node('button','Saved completed backtest reports');
 showHistory.type='button';history.append(showHistory);
 const historyList=node('div','');history.append(historyList,pinStatus,clearPin);
 if(crossSession)history.append(crossStatus,clearCross);
 const historyFilters=node('details','');historyFilters.hidden=true;historyFilters.append(node('summary','Filter loaded completed reports'));
 const historyInput=(text,type)=>{
  const wrap=node('label',text),entry=node('input','');entry.type=type;entry.setAttribute('aria-label',text);wrap.append(entry);historyFilters.append(wrap);return entry;
 };
 const historyFrom=historyInput('Recorded window from','date'),historyTo=historyInput('Recorded window through','date'),
       historyDays=historyInput('Observed sessions (exact)','number'),historyRun=historyInput('Run ID contains (literal)','search');
 historyDays.min='0';historyDays.step='1';historyDays.inputMode='numeric';historyRun.maxLength=128;
 const historyFilterStatus=node('p','');historyFilterStatus.setAttribute('role','status');
 const clearHistoryFilters=node('button','Clear loaded history filters');clearHistoryFilters.type='button';
 historyFilters.append(clearHistoryFilters,historyFilterStatus);history.append(historyFilters);
 let loadedHistory=null;
 const paintHistory=()=>{
  if(!loadedHistory||!attached()||loadedHistory.epoch!==epoch||loadedHistory.seq!==historySeq)return;
  historyList.replaceChildren();
  const f=historyFrom.value,t=historyTo.value,count=historyDays.value,q=historyRun.value;
  const invalid=[historyFrom,historyTo,historyDays,historyRun].some(x=>!x.validity.valid)||
    f&&!isoArchiveDay(f)||t&&!isoArchiveDay(t)||f&&t&&f>t||
    count!==''&&(!/^\d+$/.test(count)||!Number.isSafeInteger(Number(count)))||q.length>128;
  if(invalid){historyFilterStatus.textContent='Choose valid history filters; no reports selected.';return;}
  const filtered=f||t||count!==''||q;
  const visible=loadedHistory.items.filter(item=>
   (!(f||t)||item.from!==null&&item.to!==null&&(!f||item.to>=f)&&(!t||item.from<=t))&&
   (count===''||item.days!==null&&item.days===Number(count))&&(!q||item.run_id.includes(q)));
  historyFilterStatus.textContent='Showing '+visible.length+' of '+loadedHistory.items.length+' loaded completed reports. Recorded date filters match overlapping windows; unknown filtered fields are excluded. No archive coverage inferred.';
  if(!loadedHistory.items.length)historyList.append(node('p','No completed report stored for this revision. Saved settings remain available.'));
  else if(filtered&&!visible.length)historyList.append(node('p','No loaded completed reports match these filters.'));
  for(const item of visible){
    const open=node('button',item.created_at+' · Net ₹'+(item.net??'Unavailable')+' · '+item.run_id);open.type='button';
    const metadata=node('p','Recorded window '+(item.from!==null?item.from+' → '+item.to:'Unavailable')+
      ' · Observed sessions '+(item.days??'Unavailable'));
    open.onclick=async()=>{
     if(!attached()||!historyList.contains(open)||open.disabled)return;
     clearResult();const g=epoch,request=reportSeq;open.disabled=true;
     const current=()=>g===epoch&&request===reportSeq&&attached();
     output.textContent='Reading exact saved report…';
     try{
      const report=await api('/api/workspace/backtest/report',{run_id:item.run_id});
      if(!current())return;
      if(report.run_id!==item.run_id)throw Error('Saved run ID mismatch');
      renderReport(report);
     }catch(e){if(current()){clearResult();output.textContent='Saved report unavailable: '+e.message;}}
     finally{open.disabled=false;}
    };
    historyList.append(open,metadata);
  }
  if(loadedHistory.truncated)historyList.append(node('p','Showing latest 100 results.'));
 };
 for(const input of [historyFrom,historyTo,historyDays,historyRun])input.oninput=paintHistory;
 clearHistoryFilters.onclick=()=>{
  if(!loadedHistory||!attached())return;
  for(const input of [historyFrom,historyTo,historyDays,historyRun])input.value='';
  paintHistory();
 };
 showHistory.onclick=async()=>{
  if(!attached())return;
  checkPin();const gen=epoch,seq=++historySeq;loadedHistory=null;historyFilters.hidden=true;historyList.replaceChildren(node('p','Reading saved reports…'));
  try{
   const result=await api('/api/workspace/backtest/reports',identity);
   if(gen!==epoch||seq!==historySeq||!attached())return;
   if(!Array.isArray(result.items)||result.items.length>100)throw Error('Invalid report list');
   const seen=new Set(),items=result.items.map(item=>{
    if(!item||typeof item.run_id!=='string'||!item.run_id||seen.has(item.run_id))throw Error('Invalid report list');
    seen.add(item.run_id);
    const meta=item.meta,windowOK=isoArchiveDay(meta?.from)&&isoArchiveDay(meta?.to)&&meta.from<=meta.to;
    return Object.freeze({run_id:item.run_id,created_at:typeof item.created_at==='string'?item.created_at:'Unavailable',
     net:typeof item.stats?.net==='number'&&Number.isFinite(item.stats.net)?item.stats.net:null,
     from:windowOK?meta.from:null,to:windowOK?meta.to:null,
     days:Number.isSafeInteger(meta?.days)&&meta.days>=0?meta.days:null});
   });
   loadedHistory={epoch:gen,seq,items,truncated:result.truncated===true};historyFilters.hidden=false;paintHistory();
  }catch(e){if(gen===epoch&&seq===historySeq&&attached()){loadedHistory=null;historyFilters.hidden=true;historyList.textContent=e.message;}}
 };
 async function check(){
  const planned=selected(),key=JSON.stringify(planned);
  if(coveragePending?.key===key)return; // opening the same panel cannot duplicate an in-flight proof
  const gen=epoch,req=++token;const pending={key};coveragePending=pending;
  availability=null;days.disabled=true;run.disabled=true;retry.disabled=true;clearDatePreview();
  coverageLine.textContent='Checking stored trading sessions…';
  try{
   const r=await api('/api/workspace/backtest/coverage',planned);
   if(gen!==epoch||req!==token||!attached())return;
   if(r.strategy_id!==s.strategy_id||r.snapshot_hash!==s.snapshot_hash||r.instrument!==s.instrument||
      (r.archive_end??'')!==(planned.archive_end??'')||r.archive_source!==planned.archive_source||r.execution_eligible!==false||r.live_orders_enabled!==false)throw Error('Invalid archive coverage response');
   if(r.state!=='verified'||!Number.isInteger(r.max_days)||r.max_days<1||r.max_days>31||
      typeof r.coverage_token!=='string'||!/^[0-9a-f]{64}$/.test(r.coverage_token)||!isoArchiveDay(r.through_date)){
    coverageLine.textContent='Available trading days: unavailable. '+archiveReason(r.reason,
      'The stored archive could not verify this strategy’s window.')+checkedArchiveSpan(r);return;
   }
   const dateMap=coveredDateMap(r,planned);
   if(dateMap.state==='invalid'){
    coverageLine.textContent='Available trading days: unavailable. Archive eligible session date list is inconsistent. Check availability again.';return;
   }
   eligibleDateMap=dateMap;
   availability=r;days.max=String(r.max_days);days.disabled=busy;if(!days.value)days.value='1';
   lastDuration=days.value;
   const source={upstox_spot:'Upstox stored index',legacy_gb_spot:'Legacy GB stored index',owner_private_upstox:'Personal Upstox spot'}[r.spot_source]||'Verified archive';
   coverageLine.textContent='Available: '+r.max_days+' trading day'+(r.max_days===1?'':'s')+
     ' through '+r.through_date+' (IST) · '+source+' · exact archived options. Today is excluded unless archive publication is verified.';
   run.disabled=busy||!usable();renderDatePreview();
  }catch(e){if(gen===epoch&&req===token&&attached())coverageLine.textContent='Available trading days: unavailable. '+archiveReason(e.message,e.message);}
  finally{if(coveragePending===pending)coveragePending=null;if(gen===epoch&&req===token&&attached())retry.disabled=busy;}
 }
 retry.onclick=()=>{
  if(busy||retry.disabled||!attached())return;
  if(!cutoff.validity.valid){++token;coveragePending=null;availability=null;clearDatePreview();days.disabled=true;run.disabled=true;coverageLine.textContent='Choose a valid archive cutoff.';return;}
  return check();
 };
 cutoff.onchange=()=>{
  if(busy)return;
  days.value='';lastDuration=days.value;durationRevision++;clearResult();
  if(cutoff.validity.valid)check();
  else{++token;coveragePending=null;availability=null;clearDatePreview();days.disabled=true;run.disabled=true;retry.disabled=false;coverageLine.textContent='Choose a valid archive cutoff.';}
 };
 archive.onchange=cutoff.onchange;
 panel.ontoggle=()=>{if(panel.open){checkPin();if(crossSession){crossSession.attach(panel,refreshCrossComparison);refreshCrossComparison();}if(!busy)check();}else{resetPin();if(crossSession)refreshCrossComparison();if(typeof gbForgetVisibleBacktest==='function')gbForgetVisibleBacktest(panel);}};
 form.append(archiveLabel,cutoffLabel,cutoffHint,coverageLine,label,run,retry,datePreview);panel.append(form,output,history);
 form.onsubmit=async e=>{
  e.preventDefault();if(busy||!attached())return;
  if(!usable()){
   output.textContent=availability?'Choose between 1 and '+availability.max_days+' verified trading days.':'Archive coverage is unavailable.';
   run.disabled=true;return;
  }
  clearResult();
  const gen=epoch,requestSeq=reportSeq,planned=selected(),requestedDays=Number(days.value),
   requestedToken=availability.coverage_token,durationAtStart=durationRevision;
  const stillSelected=()=>gen===epoch&&requestSeq===reportSeq&&attached();
  const current=()=>stillSelected()&&durationRevision===durationAtStart&&Number(days.value)===requestedDays&&
   cutoff.value===(planned.archive_end??'')&&archive.value===planned.archive_source&&
   availability?.coverage_token===requestedToken;
  busy=true;cutoff.disabled=true;archive.disabled=true;days.disabled=true;run.disabled=true;retry.disabled=true;
  output.textContent='Rechecking archive coverage and running the saved revision…';
  try{
   const request={...planned,days:requestedDays,coverage_token:requestedToken};
   const key=JSON.stringify(request);
   let sent=null;
   if(typeof crypto!=='undefined'&&typeof crypto.randomUUID==='function'){
    if(pendingRun?.key!==key)pendingRun={key,id:crypto.randomUUID()};
    sent=pendingRun;request.run_id=sent.id;
   }
   const r=await api('/api/workspace/backtest/saved',request);
   const matchingScope=!!r&&r.strategy_id===s.strategy_id&&r.snapshot_hash===s.snapshot_hash&&r.instrument===s.instrument&&
      r.archive_source===planned.archive_source&&r.execution_eligible===false&&r.live_orders_enabled===false&&!!r.dataset;
   const noRun=matchingScope&&r.backtest_performed===false&&r.result===null;
   const completed=matchingScope&&r.backtest_performed===true&&Array.isArray(r.result?.trades)&&
      (sent===null||r.run_id===sent.id);
   // A completed/definitively unavailable response can settle its own
   // request even if the user selected a newer visible report. A later
   // explicit Run should get a fresh key; ambiguous responses keep theirs.
   if(sent!==null&&pendingRun===sent&&(noRun||completed))pendingRun=null;
   if(!current()){if(stillSelected())clearResult();return;}
   if(!matchingScope||!noRun&&!completed)throw Error('Invalid historical result scope or run identity');
   const d=r.dataset,spot=d.scope?.spot_source,options=d.scope?.option_archive;
   const labels={upstox_spot:'Upstox stored index',legacy_gb_spot:'Legacy GB stored index',upstox_option:'Upstox exact archived options'};
   if(noRun){
    const reasons={reviewed_calendar_unavailable:'Reviewed exchange calendar unavailable',unsupported_or_conflicting_session:'Session is unsupported or calendars conflict',
     missing_archived_spot_minutes:'Archived index minutes missing',missing_exact_archived_options:'Exact archived options missing',
     same_day_archive_publication_unverified:'Today’s completed archive publication is not verified',
     missing_strategy_expiry_archive:'No verified archived options for this strategy’s expiry on this date'};
    output.replaceChildren(node('h4','Backtest not run: archived inputs unavailable'));
    if(spot)output.append(node('p','Stored spot checked: '+(labels[spot]||spot)));
    for(const gap of d.gaps||[])output.append(node('p',gap.date+' · '+(reasons[gap.reason]||'Required historical evidence unavailable')+
     (gap.missing_minutes?(' · '+gap.missing_minutes+' minutes') : '')));
    if(d.state==='no_reviewed_open_sessions')output.append(node('p','No reviewed open sessions in these dates.'));
    if(d.engine_skips)output.append(node('p','The selected strategy required unavailable archive inputs: '+JSON.stringify(d.engine_skips)));
    if(!d.gaps?.length&&!d.engine_skips&&d.state!=='no_reviewed_open_sessions')output.append(node('p','No verified historical data could be selected for this window.'));
    return;
   }
   renderReport(r);
  }catch(error){if(current()){
   output.textContent='Backtest unavailable: '+error.message;
   if(['archive_coverage_changed','backtest_duration_exceeds_archive','archive_coverage_unavailable'].includes(error.message))await check();
  }else if(stillSelected())clearResult();}
  finally{if(gen===epoch&&attached()){
   busy=false;cutoff.disabled=false;archive.disabled=false;days.disabled=!verified();run.disabled=!usable();retry.disabled=false;
  }}
 };
 return panel;
}
"""
BACKTEST_JS += LONG_BACKTEST_JS

STRATEGY_LIBRARY_JS = r"""
let libraryRevision=0,libraryLoadRevision=0,libraryBusy=false;
const libraryLoadButtons=new Set();
function setLibraryBusy(value){
 libraryBusy=value;
 for(const button of libraryLoadButtons)button.disabled=value;
}
let builderDraftStaged=false;
function clearStrategyLibrary(){
 libraryRevision++;libraryLoadRevision++;libraryLoadButtons.clear();setLibraryBusy(false);builderDraftStaged=false;
 $('libraryImport').reset();$('librarySave').reset();
 $('libraryItems').replaceChildren();$('libraryArchived').replaceChildren();$('libraryStatus').textContent='';
 $('libraryRefresh').disabled=false;
}
async function libraryMutation(path,payload,button){
 if(libraryBusy)return;
 const gen=epoch;libraryLoadRevision++;setLibraryBusy(true);if(button)button.disabled=true;
 try{
  const result=await api('/api/workspace/strategies/'+path,payload);
  if(gen!==epoch)return;
  $('libraryStatus').textContent=path==='archive'?'Strategy archived. Existing runs and history retained.':(path==='visibility'?'Visibility saved':'Saved private strategy')+' · Code '+result.code;
  if(path==='archive'||path==='save'||path==='import')resetSetupScan();
  if(path==='import')$('libraryImport').reset();
  if(path==='save'){$('librarySave').reset();builderDraftStaged=false;}
  await refreshTradingRuns();
 }catch(e){if(gen===epoch)$('libraryStatus').textContent=e.message;}
 finally{if(gen===epoch){setLibraryBusy(false);if(button&&button.isConnected)button.disabled=false;}}
}
function renderStrategyLibrary(result,templates,options={}){
 const items=$('libraryItems'),archive=$('libraryArchived');libraryLoadButtons.clear();items.replaceChildren();archive.replaceChildren();
 if(!result.items.length)items.append(node('p','No saved strategies. Save exported settings or import a public code.'));
 for(const s of result.items){
  const row=node('article',s.name+' · '+s.instrument+' · '+(s.is_public?'Public':'Private'));
  row.append(node('p','Strategy code: '+s.code));
  const copy=node('button','Copy code');copy.type='button';
  copy.onclick=async()=>{try{await navigator.clipboard.writeText(s.code);$('libraryStatus').textContent='Code copied';}catch(e){$('libraryStatus').textContent='Select and copy: '+s.code;}};
  const toggle=node('button',s.is_public?'Make private':'Make public');toggle.type='button';
  toggle.onclick=()=>{if(!confirm(s.is_public?'Prevent new imports of this code?':'Allow other signed-in users to copy this strategy revision?'))return;
   libraryMutation('visibility',{strategy_id:s.strategy_id,is_public:!s.is_public,visibility_revision:s.visibility_revision},toggle);};
  const load=node('button','Load settings');load.type='button';load.disabled=libraryBusy;libraryLoadButtons.add(load);
  load.onclick=async()=>{
   if(libraryBusy||!row.isConnected)return;
   const gen=epoch,seq=++libraryLoadRevision,listRevision=libraryRevision;
   const draftState=()=>JSON.stringify([$('libraryName').value,$('libraryInstrument').value,$('librarySettings').value,builderDraftStaged]);
   const draft=draftState();
   const current=()=>gen===epoch&&seq===libraryLoadRevision&&listRevision===libraryRevision&&row.isConnected&&!libraryBusy;
   load.disabled=true;
   try{
    const v=await api('/api/workspace/strategies/export',{strategy_id:s.strategy_id});
    if(!current()||draftState()!==draft)return;
    if(v?.strategy_id!==s.strategy_id||v.source_id!==s.strategy_id||v.snapshot_hash!==s.snapshot_hash||
      v.instrument!==s.instrument||v.name!==s.name||!v.settings||typeof v.settings.general!=='object'||!v.settings.general||
      Array.isArray(v.settings.general)||typeof v.settings.ind!=='object'||!v.settings.ind||Array.isArray(v.settings.ind)||
      !Array.isArray(v.settings.cases))throw Error('Invalid saved revision export scope');
    builderDraftStaged=false;$('libraryName').value=v.name;$('libraryInstrument').value=v.instrument;
    $('librarySettings').value=JSON.stringify(v.settings,null,2);
    $('librarySave').closest('details').open=true;
    $('libraryStatus').textContent='Saved settings loaded. Copy to Builder or save changes as a new private revision.';
    $('librarySettings').focus();
   }catch(e){if(current()&&draftState()===draft)$('libraryStatus').textContent=e.message;}
   finally{if(gen===epoch&&load.isConnected)load.disabled=libraryBusy;}
  };
  const remove=node('button','Archive strategy');remove.type='button';
  remove.onclick=()=>{if(!confirm('Archive this saved revision? New runs and imports will be blocked. Existing runs and trade history will remain.'))return;
   libraryMutation('archive',{strategy_id:s.strategy_id,visibility_revision:s.visibility_revision},remove);};
  const review=node('button','Review normalized strategy');review.type='button';const detail=node('div','');
  review.onclick=async()=>{
   const gen=epoch;review.disabled=true;detail.textContent='Reviewing saved revision…';
   try{
    const r=await api('/api/workspace/strategies/review',{strategy_id:s.strategy_id,snapshot_hash:s.snapshot_hash});
    if(gen!==epoch||!row.isConnected)return;
    if(r.strategy_id!==s.strategy_id||r.snapshot_hash!==s.snapshot_hash||r.instrument!==s.instrument||
       r.execution_eligible!==false||r.backtest_performed!==false||r.live_orders_enabled!==false||r.normalized_only!==true||
       !Array.isArray(r.cases)||!Array.isArray(r.limitations))throw Error('Invalid review scope');
    detail.replaceChildren(node('p','Shared Builder normalization · '+r.timeframe+'m · '+r.signal_chart+' signals · Not a backtest'));
    for(const c of r.cases){
     const section=node('article','');section.append(node('strong','Case '+(c.case_index+1)+' · '+(c.enabled?'Enabled':'Disabled')+' · '+c.trigger),node('p','Entry '+c.entry_start+' to '+c.entry_end+' · '+c.entry_conditions+' entry / '+c.exit_conditions+' exit conditions'));
     labTable(section,['Side','Option','Expiry','Role','Lots','Strike','SL','TP','Partial'],c.legs.map(l=>[l.action,l.option_type,l.expiry,l.role,l.lots,l.strike_mode,l.stop_mode,l.target_mode,l.partial_targets?'Yes':'No']));
     section.append(node('p','Dynamic adjustment '+(c.dynamic_adjustment?'On':'Off')+' · Re-entry '+c.reentry));for(const note of c.normalization_notes||[])section.append(node('p',note));detail.append(section);
    }
    for(const note of r.limitations)detail.append(node('p',note));
   }catch(e){if(gen===epoch&&row.isConnected)detail.textContent=e.message;}
   finally{if(gen===epoch&&row.isConnected)review.disabled=false;}
  };
  const choose=node('button','Select for Paper / Live');choose.type='button';
  choose.onclick=()=>{if(row.isConnected)selectSavedTradingRevision(s);};
  row.append(copy,toggle,load,review,remove);
  if(options.paper!==false)row.append(choose);
  row.append(detail);
  if(['N50','BN','SEN','FIN'].includes(s.instrument)){
   if(/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(s.strategy_id) &&
      /^[a-f0-9]{64}$/.test(s.snapshot_hash)){
    const edit=node('a','Open in Strategy Builder');
    if(options.openBuilder){
      edit.href='#quantNavBuilder';
      edit.onclick=event=>{event.preventDefault();options.openBuilder(s);};
    }else edit.href='/strategy-builder#'+new URLSearchParams({revision:s.strategy_id,snapshot:s.snapshot_hash});
    row.append(edit);
   }
   if(options.openResults){
    const result=node('button','Open in Backtest Results');result.type='button';
    result.onclick=()=>options.openResults(s);row.append(result);
   }else row.append(savedBacktestPanel(s,row));
  }
  else row.append(node('p','Central index-option backtest unavailable for this instrument.'));
  items.append(row);
 }
 if(result.truncated)items.append(node('p','Showing the latest 100 saved strategies.'));
 const legacy=templates;
 if(legacy.length)archive.append(node('h4','Previously saved archive strategies'));
 for(const s of legacy){
  const row=node('article',s.name+' · '+s.instrument);
  const save=node('button','Save to Library / get code');save.type='button';
  save.onclick=()=>libraryMutation('adopt',{source_id:s.source_id,strategy_id:s.strategy_id,snapshot_hash:s.snapshot_hash},save);
  row.append(save);archive.append(row);
 }
}
$('libraryImport').onsubmit=e=>{
 e.preventDefault();
 libraryMutation('import',{code:$('libraryCode').value.trim()},e.currentTarget.querySelector('button'));
};
$('librarySave').onsubmit=e=>{
 e.preventDefault();let settings;
 try{settings=JSON.parse($('librarySettings').value);}catch(err){$('libraryStatus').textContent='Invalid strategy JSON';return;}
 if(builderDraftStaged&&!confirm('Save this reviewed configuration to '+$('principal').textContent+' as a private strategy?'))return;
 libraryMutation('save',{name:$('libraryName').value,instrument:$('libraryInstrument').value,settings},e.currentTarget.querySelector('button'));
};
$('libraryDiscard').onclick=()=>{if(libraryBusy)return;libraryLoadRevision++;$('librarySave').reset();builderDraftStaged=false;$('libraryStatus').textContent='Draft discarded.';};
$('libraryRefresh').onclick=refreshTradingRuns;
"""

PORTFOLIO_JS=r"""
let portfolioGeneration=0,portfolioMutation=null;
function clearPortfolioValuation(){
 $('portfolioValuation').replaceChildren();$('portfolioValuationNote').textContent='Stored close illustration only · not broker verified or live P&L';
}
function renderPortfolioValuation(v){
 clearPortfolioValuation();
 if(!v)return new Map();
 const box=$('portfolioValuation'),money=x=>x==null?'Unavailable':'₹'+x;
 for(const [label,value] of [['Manual cost',v.invested_cost],['Stored-close value',v.market_value],['Illustrative unrealized difference',v.unrealized_difference]]){
  const card=node('div','');card.className='research-metric';card.append(node('span',label),node('strong',money(value)));box.append(card);
 }
 $('portfolioValuationNote').textContent=v.covered+' / '+v.total+' priced · '+(v.as_of?'Stored close '+v.as_of:'No same-day complete valuation')+' · Not broker verified or live P&L; corporate actions and costs unverified';
 return new Map((v.items||[]).map(x=>[x.id,x]));
}
function resetPortfolioEdit(){
 const f=$('holding');f.reset();f.elements.id.value='';f.elements.revision.value='';$('holdingSave').textContent='Save holding';$('holdingCancel').hidden=true;
}
$('holdingCancel').onclick=()=>{if(!portfolioMutation)resetPortfolioEdit();};
async function portfolioRefresh(warm=false){
 const gen=epoch,rev=++portfolioGeneration,btn=$('portfolioRefresh');
 btn.disabled=true;$('portfolioStatus').textContent='Checking manual records…';clearPortfolioValuation();
 // Keep existing rows visible while the network is pending, but never let a
 // click hit a handler bound to a superseded snapshot.
 for(const id of ['holdings','watchlist']){
  const panel=$(id);panel.setAttribute('aria-busy','true');
  for(const control of panel.querySelectorAll('button'))control.disabled=true;
 }
 try{
  const [h,w]=(warm===true&&typeof portfolioWarmInputs==='function'?await portfolioWarmInputs():null)??await Promise.all([api('/api/workspace/holdings'),api('/api/workspace/watchlist')]);
  if(gen!==epoch||rev!==portfolioGeneration)return;
  // Portfolio is independently refreshed; do not reset chart, broker or routing UI.
  onPortfolioContext?.(h.items);
  for(const id of ['holdings','watchlist'])$(id).replaceChildren();
  function remove(row,path,body){
   const btn=node('button','Remove');
   btn.onclick=async()=>{if(gen!==epoch||rev!==portfolioGeneration||portfolioMutation||!confirm('Remove?'))return;
    await portfolioWrite(path,body,btn,body.id===$('holding').elements.id.value?resetPortfolioEdit:()=>{},'Record removed');};
   row.append(btn);
  }
  const values=renderPortfolioValuation(h.valuation);
  for(const i of h.items){
   const row=node('article','');row.append(instrumentLink(i,gen),document.createTextNode(' · '+i.quantity+' @ ₹'+i.average_price));
   const v=values.get(i.id);
   if(v){const detail=node('p',v.state==='stored_close'?'Stored close '+v.day+' · ₹'+v.close+' · Value ₹'+v.market_value+' · Illustrative difference ₹'+v.unrealized_difference:'Stored close unavailable · '+v.state.replaceAll('_',' '));detail.className='holding-value';row.append(detail);}
   const edit=node('button','Edit');edit.onclick=()=>{if(gen!==epoch||rev!==portfolioGeneration||portfolioMutation)return;
    for(const k of ['id','revision','symbol','exchange','quantity','average_price'])$('holding').elements[k].value=i[k];
    $('holdingSave').textContent='Update holding';$('holdingCancel').hidden=false;$('holding').elements.quantity.focus();};
   row.append(edit);remove(row,'/api/workspace/holdings/delete',{id:i.id,revision:i.revision});$('holdings').append(row);
  }
  for(const i of w.items){const row=node('article','');row.append(instrumentLink(i,gen));remove(row,'/api/workspace/watchlist/delete',{id:i.id});$('watchlist').append(row);}
  if(!h.items.length)$('holdings').textContent='No manual holdings recorded';
  if(!w.items.length)$('watchlist').textContent='Watchlist is empty';
  $('portfolioStatus').textContent=h.items.length+' manual holdings · '+w.items.length+' watchlist symbols'+(h.truncated?' · Showing first 100':'')+' · Not broker verified';
 }catch(e){if(gen===epoch&&rev===portfolioGeneration){
   for(const id of ['holdings','watchlist'])$(id).replaceChildren();
   onPortfolioContext?.([]);
   clearPortfolioValuation();resetPortfolioEdit();
   $('portfolioStatus').textContent='Portfolio unavailable: '+e.message+' · Retry refresh';
 }}finally{if(gen===epoch&&rev===portfolioGeneration){
   btn.disabled=false;for(const id of ['holdings','watchlist'])$(id).removeAttribute('aria-busy');
 }}
}
async function portfolioWrite(path,body,btn,done,message){
 if(portfolioMutation)return;
 const gen=epoch,mutation={};portfolioMutation=mutation;btn.disabled=true;
 try{await api(path,body);if(gen!==epoch)return;done();afterPortfolioChange?.();await portfolioRefresh();if(gen===epoch)msg(message);}
 catch(e){if(gen===epoch){$('portfolioStatus').textContent='Save/remove failed: '+e.message+' · Refresh before retrying';msg(e.message);}}
 finally{if(gen===epoch&&portfolioMutation===mutation){portfolioMutation=null;btn.disabled=false;}}
}
$('portfolioRefresh').onclick=portfolioRefresh;
$('holding').onsubmit=async e=>{e.preventDefault();const b=Object.fromEntries(new FormData($('holding')));if(b.id)b.revision=Number(b.revision);else{delete b.id;delete b.revision;}b.symbol=b.symbol.trim().toUpperCase();await portfolioWrite('/api/workspace/holdings/save',b,$('holdingSave'),resetPortfolioEdit,'Manual holding saved');};
$('watch').onsubmit=async e=>{e.preventDefault();const b=Object.fromEntries(new FormData($('watch')));b.symbol=b.symbol.trim().toUpperCase();await portfolioWrite('/api/workspace/watchlist/add',b,$('watch').querySelector('button'),()=>$('watch').reset(),'Watchlist saved');};
"""

NOTICE_LINE_JS=r"""
function notificationSummary(item,dateText){
 const mode=item.execution_mode==='paper'?'Paper · simulated':item.execution_mode==='live'?'Live · actual evidence / saved run':'Informational · no order action';
 return mode+' · '+item.category+' · '+item.severity+' · '+(item.read_at?'Read':'Unread')+' · '+dateText;
}

function guardianNoticeIdentity(item){
 if(!item||item.category!=='system'||item.execution_mode!=='informational'||item.run_id!==null||
    typeof item.event_id!=='string'||typeof item.message!=='string')return null;
 const m=/^guardian:([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}):(opened|critical|resolved|reminder:\d{4}-\d{2}-\d{2})$/.exec(item.event_id);
 if(!m)return null;
 const phase=m[2].startsWith('reminder:')?'reminder':m[2];
 if(item.severity!==({opened:'warning',critical:'critical',resolved:'info',reminder:'critical'})[phase])return null;
 const checks=['market_port','builder_port','desk_port','identity_db','market_db','disk','memory','load'];
 const check=checks.find(c=>item.message===(phase==='reminder'?'Unacknowledged critical incident: '+c:'System observation: '+c+' '+phase));
 const observed=guardianNoticeTime(item.recorded_at);
 return check&&observed!==null?{incident:m[1],check,phase,recorded:observed}:null;
}
function guardianNoticeTime(value){
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(value))return null;
 const n=Date.parse(value);return Number.isFinite(n)?n:null;
}
function guardianNoticeCurrent(identity,result){
 if(!identity||!Array.isArray(result?.incidents)||result.incidents.length>100)return null;
 const matches=result.incidents.filter(i=>i?.incident_id===identity.incident);
 if(matches.length!==1)return null;
 const i=matches[0],first=guardianNoticeTime(i.first_seen),last=guardianNoticeTime(i.last_seen),resolved=guardianNoticeTime(i.resolved_at),ack=guardianNoticeTime(i.acknowledged_at);
 if(i.check_id!==identity.check||i.diagnostic_scope!=='recorded_probe_symptom'||i.root_cause!=='unverified'||
    !['warning','critical','unavailable'].includes(i.severity)||
    !Number.isSafeInteger(i.occurrences)||i.occurrences<1||first===null||last===null||last<first||first>identity.recorded||
    (i.resolved_at!==null&&(resolved===null||resolved<first))||(i.acknowledged_at!==null&&(ack===null||ack<first)))return null;
 const keys={kind:['tcp_listener','http_liveness','select_1','host_memory','host_load'],
  reason:['unreachable','unexpected_health_response','health_request_unavailable','not_configured','query_unavailable','disk_probe_unavailable','memory_probe_unavailable','load_probe_unavailable','probe_failed']};
 const numeric=['port','latency_ms','free_bytes','total_bytes','free_pct','available_bytes','available_pct','load_1m','logical_cpus','interval_seconds'];
 const evidence=i.evidence_state==='observed'&&i.evidence&&typeof i.evidence==='object'&&!Array.isArray(i.evidence)?Object.entries(i.evidence):[];
 const valid=evidence.length>0&&evidence.every(([k,v])=>Object.hasOwn(keys,k)?keys[k].includes(v):numeric.includes(k)&&typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=1e18&&
   (!['free_pct','available_pct'].includes(k)||v<=100)&&(k!=='interval_seconds'||Number.isInteger(v)&&v>=15&&v<=300));
 return {check:i.check_id,severity:i.severity,first:i.first_seen,last:i.last_seen,occurrences:i.occurrences,
         resolved:i.resolved_at,ack:i.acknowledged_at,evidence:valid?evidence.map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · '):null};
}
function attachGuardianNoticeDetail(row,item,node,read,current){
 const identity=guardianNoticeIdentity(item);
 if(!identity||!current())return;
 const btn=node('button','View recorded incident'),detail=node('p','');btn.type='button';detail.setAttribute('role','status');
 let pending=false;
 btn.onclick=async()=>{
  if(pending||!current()||!row.isConnected)return;
  pending=true;btn.disabled=true;detail.textContent='Reading current recorded incident…';
  const owns=()=>current()&&row.isConnected;
  try{
   const result=await read('/api/admin/guardian');
   if(!owns())return;
   const record=guardianNoticeCurrent(identity,result);
   if(!record){detail.textContent='Exact current recorded incident unavailable in the bounded history. Probe recovery is not established.';return;}
   detail.textContent='Current recorded incident · '+record.check.replaceAll('_',' ')+' · '+record.severity+
     ' · First '+record.first+' · Last '+record.last+' · '+record.occurrences+' observations · '+
     (record.resolved?'Probe recovery recorded '+record.resolved:'No probe recovery recorded')+' · '+
     (record.ack?'Acknowledged '+record.ack:'No acknowledgement recorded')+' · Last probe evidence: '+(record.evidence||'Unavailable')+
     ' · Root cause unverified. No independent current health verification or protective action established. Prior notice is shown separately.';
  }catch(_){if(owns())detail.textContent='Current incident unavailable. Probe recovery is not established.';}
  finally{pending=false;if(owns())btn.disabled=false;}
 };
 row.append(btn,detail);
}
"""

JS="""'use strict';
const $=id=>document.getElementById(id);
let cursor=null, epoch=0, kotakId=null, kotakTimer=null, kotakBusy=false;
let deskOwner=false;
let routingRevision=0,centralSharingRevision=0;
let paperFeedSelection=null,paperFeedGeneration=0,paperFeedBusy=false,paperRouteAccounts=[],paperRouteDefault=null;
function invalidatePaperFeed(){
 paperFeedGeneration++;$('paperFeedResult').replaceChildren();
}
function clearPaperFeed(){
 invalidatePaperFeed();paperFeedSelection=null;updateTradingStart();paperRouteAccounts=[];paperRouteDefault=null;$('paperFeedForm').reset();
 $('paperFeedForm').hidden=true;$('paperRouteControls').hidden=true;$('paperRouteOverride').hidden=true;
 $('paperRouteMode').value='saved';$('paperRouteRole').value='primary';
 for(const id of ['paperRoutePrimary','paperRouteBackup','paperRouteExecution'])$(id).replaceChildren();
 $('paperFeedSource').textContent='Select and save your own primary data account first.';
}
function selectPaperRoute(){
 liveReadinessText.textContent='';invalidatePaperFeed();paperFeedSelection=null;$('paperFeedForm').hidden=true;updateTradingStart();
 const r=paperRouteDefault;if(!r||!r.revision)return;
 const override=$('paperRouteMode').value==='override',role=$('paperRouteRole').value;
 $('paperRouteOverride').hidden=!override;
 const route=override?{data_account_id:$('paperRoutePrimary').value||null,backup_account_id:$('paperRouteBackup').value||null,
                       execution_account_id:$('paperRouteExecution').value||null}:r;
 if((!override&&r.data_mode!=='own')||!route.data_account_id||!route.execution_account_id||
    route.data_account_id===route.backup_account_id){
  $('paperFeedSource').textContent='Select independent assigned data and execution accounts; central feed is inactive.';return;
 }
 const account=paperRouteAccounts.find(a=>a.id===(role==='primary'?route.data_account_id:route.backup_account_id));
 const execution=paperRouteAccounts.find(a=>a.id===route.execution_account_id);
 if(!account||!execution){$('paperFeedSource').textContent='Selected data or execution account unavailable';return;}
 $('paperFeedSource').textContent=role+' · '+account.provider+' · '+account.account+' | Execution: '+execution.provider+' · '+execution.account+' (not contacted)';
 if(account.provider!=='groww'){$('paperFeedSource').textContent+=' · Feed check unsupported';return;}
 if(!account.configured){$('paperFeedSource').textContent+=' · Save and connect your broker profile first';return;}
 paperFeedSelection={id:account.id,routing_revision:r.revision,...(role==='backup'?{source_role:role}:{}),...(override?{route_override:route}:{})};
 $('paperFeedForm').hidden=false;updateTradingStart();
}
function renderPaperFeed(accounts,r){
 clearPaperFeed();if(!r.revision||!accounts.length)return;
 paperRouteAccounts=accounts;paperRouteDefault=r;$('paperRouteControls').hidden=false;
 for(const [id,value] of [['paperRoutePrimary',r.data_account_id],['paperRouteBackup',r.backup_account_id],['paperRouteExecution',r.execution_account_id]]){
  const sel=$(id),empty=node('option',id==='paperRouteBackup'?'None':'Select assigned account');empty.value='';sel.append(empty);
  for(const a of accounts){const o=node('option',a.provider+' · '+a.account);o.value=a.id;sel.append(o);}
  sel.value=value||'';
 }
 selectPaperRoute();
}
for(const id of ['paperRouteMode','paperRouteRole','paperRoutePrimary','paperRouteBackup','paperRouteExecution'])$(id).onchange=selectPaperRoute;
$('paperFeedForm').oninput=invalidatePaperFeed;
$('paperFeedForm').onchange=invalidatePaperFeed;
$('paperFeedForm').onsubmit=async e=>{
 e.preventDefault();
 if(!paperFeedSelection||paperFeedBusy)return;
 invalidatePaperFeed();
 const gen=epoch,rev=paperFeedGeneration,btn=$('paperFeedForm').querySelector('button');
 const body={...paperFeedSelection,exchange:$('paperFeedExchange').value,spot_symbol:$('paperFeedSymbol').value.trim(),
  spot_token:$('paperFeedToken').value.trim(),min_dte:Number($('paperFeedDte').value)};
 paperFeedBusy=true;btn.disabled=true;$('paperFeedResult').textContent='Checking completed candles…';
 try{
  const r=await api('/api/workspace/paper/feed-probe',body);
  if(gen!==epoch||rev!==paperFeedGeneration)return;
  if(r.data_account_id!==body.id||r.routing_revision!==body.routing_revision||r.paper_ready!==false||r.execution_eligible!==false||r.live_orders_enabled!==false)throw Error('Unexpected feed check response');
  const binding=r.route_binding;
  const expected=body.route_override||paperRouteDefault;
  if(!binding||binding.source_role!==(body.source_role||'primary')||binding.execution_account_id!==expected.execution_account_id||
     binding.data_account_id!==expected.data_account_id||binding.backup_account_id!==(expected.backup_account_id||null))throw Error('Unexpected route binding');
  const out=$('paperFeedResult');out.replaceChildren(
    node('p','Checked '+binding.source_role+' data · Execution account unchanged; not contacted'),
    node('p','Spot sample: '+(r.spot_ready?'Available':'Missing or incomplete')),
    node('p','Option sample: '+(r.option_ready?'Available':'Missing or incomplete')),
    node('p','Expiry: '+(r.expiry||'Unavailable')),
    node('p','Read-only sample; strategy not started. Live orders disabled.'));
  for(const o of Array.isArray(r.options)?r.options:[])out.append(node('p',o.option_type+' '+o.strike+' · '+(o.ready?'Available':'Missing or incomplete')+' · Missing minutes: '+o.missing_minutes));
 }catch(err){if(gen===epoch&&rev===paperFeedGeneration)$('paperFeedResult').textContent=err.message;}
 finally{paperFeedBusy=false;btn.disabled=false;}
};
function clearCentralSharing(){centralSharingRevision=0;$('centralSharingForm').reset();$('centralSharingForm').hidden=true;$('centralSharingStatus').textContent='';}
async function centralSharing(){const gen=epoch;try{const r=await api('/api/admin/data-sharing');if(gen!==epoch)return;centralSharingRevision=r.revision;$('centralSharingRequested').value=r.requested?'on':'off';$('centralSharingForm').hidden=false;$('centralSharingStatus').textContent=(r.requested?'Sharing requested':'Sharing off')+' · Inactive (feed not enabled)';}catch(e){if(gen===epoch){clearCentralSharing();$('centralSharingStatus').textContent=e.message;}}}
$('centralSharingForm').onsubmit=async e=>{e.preventDefault();const gen=epoch,btn=$('centralSharingForm').querySelector('button');if($('admin').hidden||!confirm('Save internal sharing preference? No live feed or orders will start.'))return;btn.disabled=true;try{await api('/api/admin/data-sharing',{requested:$('centralSharingRequested').value==='on',revision:centralSharingRevision});if(gen===epoch)await centralSharing();}catch(e){if(gen===epoch)msg(e.message);}finally{btn.disabled=false;}};
function routingMode(){const own=$('routingMode').value==='own';$('routingPrimaryLabel').hidden=!own;$('routingPrimary').required=own;$('routingPrimary').disabled=!own;}
function clearRouting(){clearPaperFeed();routingRevision=0;$('routingForm').reset();$('routingForm').hidden=true;for(const id of ['routingPrimary','routingBackup','routingExecution'])$(id).replaceChildren();$('routingStatus').textContent='';routingMode();}
function renderRouting(accounts,r){
 routingRevision=r.revision;$('routingMode').value=r.data_mode;
 for(const [id,value] of [['routingPrimary',r.data_account_id],['routingBackup',r.backup_account_id],['routingExecution',r.execution_account_id]]){
  const sel=$(id),empty=node('option',id==='routingBackup'?'None':'Select assigned account');empty.value='';sel.replaceChildren(empty);
  for(const a of accounts){const option=node('option',a.provider+' · '+a.account+(a.configured?' · Token stored':' · No token'));option.value=a.id;sel.append(option);}
  sel.value=value||'';
 }
 routingMode();renderPaperFeed(accounts,r);$('routingForm').hidden=!accounts.length;$('routingStatus').textContent=r.revision?'Preferences saved · inactive · live orders disabled':'No saved routing preferences · live orders disabled';
}
function stopKotakUI(){clearTimeout(kotakTimer);kotakTimer=null;kotakId=null;$('kotakAuto').checked=false;$('kotakControls').hidden=true;}
function scheduleKotak(){clearTimeout(kotakTimer);if(kotakId&&$('kotakAuto').checked&&!document.hidden&&!kotakBusy)kotakTimer=setTimeout(refreshKotak,60000);}
document.addEventListener('visibilitychange',scheduleKotak);
async function api(path,body,signal){
 const r=await fetch(path,{cache:'no-store',credentials:'same-origin',signal,...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
 const j=await r.json();if(!r.ok)throw Error(j.error||'Request failed');return j;
}
function msg(t){$('message').textContent=t;}
let growwRevision=0,kotakRevision=0,connectRevision=0,connectItems=[];
function clearBrokerPortfolio(provider){
 const host=$(provider==='groww'?'portfolioGroww':'portfolioKotak');
 host.replaceChildren(node('h4',provider==='groww'?'Groww':'Kotak Neo'),node('p','No current report. Fetch your selected account below.'));
}
function clearKotakReport(){
 kotakRevision++;$('kotakResult').replaceChildren();clearBrokerPortfolio('kotak');
}
function renderBrokerPortfolio(provider,r,id){
 const select=$(provider==='groww'?'growwSelect':'kotakSelect'),host=$(provider==='groww'?'portfolioGroww':'portfolioKotak');
 clearBrokerPortfolio(provider);
 if(!id||r.account_id!==id||select.value!==id||r.provider!==provider)return false;
 const verified=provider==='groww'&&r.account_ucc_matched===true;
 if(provider==='groww'&&!verified)return false;
 const selected=select.selectedOptions[0];
 host.replaceChildren(node('h4',(provider==='groww'?'Groww':'Kotak Neo')+' · '+(selected?selected.textContent:'Assigned account')),
  node('p',(verified?'UCC matched':'Account identity not independently verified')+' · '+(r.observed_at||'Observation time unavailable')),
  node('p',(r.complete?'Requested reports received':'Partial report')+' · Non-atomic broker snapshot · Not live or execution eligible'));
 const reports=r.reports||{};
 const funds=reports[provider==='groww'?'margin':'limits'];
 const fields=provider==='groww'?[['clear_cash','Clear cash'],['net_margin_used','Margin used'],['collateral_available','Collateral available']]:[['Net','Broker net limit'],['MarginUsed','Margin used'],['CollateralValue','Collateral value']];
 const grid=node('div','');grid.className='research-grid';
 for(const [key,label] of fields){
  const card=node('div','');card.className='research-metric';
  const value=funds?.ok?funds.data?.[key]:null;
  card.append(node('span',label),node('strong',value==null?'Unavailable':'₹'+value));grid.append(card);
 }
 const totals=r.portfolio_totals||{};
 for(const [key,label] of (provider==='groww'?[['holding_cost','Reported holding cost'],['realised_cash','Reported cash realised P&L'],['realised_fno','Reported F&O realised P&L']]:[['holding_market_value','Reported holding market value']])){
  const t=totals[key],card=node('div','');card.className='research-metric';
  card.append(node('span',label),node('strong',t?.state==='reported'&&t.value!=null?'₹'+t.value:t?.state==='not_applicable'?'Not applicable':'Unavailable'));
  if(t?.state==='reported')card.append(node('span',t.rows+' report rows'));
  grid.append(card);
 }
 host.append(grid);
 const marks=r.holdings_valuation;
 if(provider==='groww'&&marks){
  const block=node('div','');block.className='broker-portfolio';
  block.append(node('h4','Quote-based holding illustration · '+marks.exchange),
    node('p',marks.covered+' / '+(marks.total??'unknown')+' recent marks · '+marks.state.replaceAll('_',' ')),
    node('p','Observed '+(marks.observed_at||'Unavailable')+' · Non-atomic, not streaming or execution eligible'),
    node('p','Holding value: '+(marks.market_value==null?'Unavailable':'₹'+marks.market_value)),
    node('p','Illustrative unrealized difference: '+(marks.unrealized_difference==null?'Unavailable':'₹'+marks.unrealized_difference)));
  const details=node('details','');details.append(node('summary','Individual quote evidence'));
  for(const m of marks.items||[])details.append(node('p',m.symbol+' · '+m.isin+' · '+m.state.replaceAll('_',' ')+' · '+(m.ltp==null?'Price unavailable':'₹'+m.ltp)+' · '+(m.broker_time||'Timestamp unavailable')));
  block.append(details);host.append(block);
 }
 for(const [key,label,cols] of [
  ['holdings','Holdings',provider==='groww'?['symbol','isin','quantity','average_price']:['symbol','segment','quantity','average_price','market_value']],
  ...(provider==='groww'?[['positions_cash','Cash positions',['symbol','exchange','product','quantity','net_price','realised_pnl']],['positions_fno','F&O positions',['symbol','exchange','product','quantity','net_price','realised_pnl']]]:[['positions','Positions',['symbol','segment','product','quantity']]])]){
  const item=reports[key],details=node('details','');const rows=item?.ok&&Array.isArray(item.data)?item.data:null;
  details.append(node('summary',label+' · '+(rows===null?(item?.applicable===false?'Segment not active':'Unavailable'):(item.count??rows.length)+' reported'+(item.truncated||item.complete===false?' · partial':''))));
  if(rows!==null){
   if(!rows.length)details.append(node('p','No rows reported in this snapshot'));
   for(const row of rows)details.append(node('p',cols.map(k=>k.replaceAll('_',' ')+': '+(row[k]??'Unavailable')).join(' · ')));
  }else details.append(node('p',item?.error||'Report unavailable'));
  host.append(details);
 }
 host.append(node('p',provider==='groww'?'Realised P&L totals cover complete reported position rows per segment, not the full account. Account total/live P&L unavailable; optional quote illustration is separate.':'Market value sums complete reported holding rows, not a verified live valuation. Independently verified account P&L unavailable.'));
 return true;
}
function invalidateConnections(){clearBrokerReport();clearGroww();clearKotakReport();stopKotakUI();connectRevision++;$('brokerConnections').replaceChildren();connectItems=[];$('connectBrokers').hidden=true;$('connectBrokers').disabled=false;}
function profileFields(){const f=$('brokerProfile'),opt=$('profileSelect').selectedOptions[0],k=opt&&opt.dataset.provider==='kotak';$('kotakProfileFields').hidden=!k;for(const name of ['mobile','mpin']){f.elements[name].required=!!k;if(!k)f.elements[name].value='';}}
$('profileSelect').onchange=profileFields;
async function connectSaved(items){
 const gen=epoch,rev=++connectRevision,box=$('brokerConnections'),btn=$('connectBrokers');
 box.replaceChildren();btn.disabled=true;
 try{
  for(const i of items){
   if(gen!==epoch||rev!==connectRevision)return;
   const line=node('article',i.provider+' · '+i.account+' · '+(!i.configured?'Setup required':!['groww','kotak','dhan','upstox'].includes(i.provider)?'Adapter unavailable':'Connecting read-only…'));box.append(line);
   if(!i.configured||!['groww','kotak','dhan','upstox'].includes(i.provider))continue;
   try{
    const r=await api('/api/workspace/brokers/connect',{id:i.id});
    if(gen!==epoch||rev!==connectRevision)return;
    line.textContent=i.provider+' · '+i.account+' · '+(r.status==='session_retained'?(i.provider==='kotak'?'Session retained · local reuse remaining '+r.remaining_seconds+'s':'Session retained · last checked '+r.last_verified_at+' · expiry '+r.expires_at):r.status==='connected_read_only'?'Connected read-only':'Partial or unavailable')+(r.account_verified?' · UCC matched':' · Identity not independently verified');
    if(i.provider==='kotak'&&r.refresh_available&&$('kotakSelect').value===i.id){kotakId=i.id;$('kotakControls').hidden=false;}
   }catch(e){
    if(gen!==epoch||rev!==connectRevision)return;
    if(e.message==='authentication_required'){clear();msg('Session expired; sign in again');return;}
    line.textContent=i.provider+' · '+i.account+' · '+(e.message==='broker_setup_required'?'Automatic login setup required':'Connection failed: '+e.message);
   }
  }
 }finally{if(gen===epoch&&rev===connectRevision)btn.disabled=false;}
}
$('connectBrokers').onclick=()=>connectSaved(connectItems);
function clearGroww(){growwRevision++;$('growwResult').replaceChildren();clearBrokerPortfolio('groww');}

const profileShareBase='/api/workspace/profile-sharing';
const shareCategoryDetails={profile:'username',portfolio:'manual holdings, quantities and average prices',watchlist:'watchlist symbols and exchanges',strategies:'saved strategy names, instruments and creation times',runs:'run instruments, mode, status and update times'};
let profileInboxRequest=0,profileReadRequest=0,profileInboxCursor=null;
function clearProfileInbox(){
 profileInboxRequest++;profileReadRequest++;profileInboxCursor=null;
 $('profileShareIncomingMore').hidden=true;$('profileShareIncoming').disabled=false;
 $('profileShareIncomingStatus').textContent='';$('profileShareIncomingItems').replaceChildren();$('profileShareReadItems').replaceChildren();
}
async function loadProfileInbox(more=false){
 if($('workspace').hidden||more&&!profileInboxCursor)return;
 if(!more)clearProfileInbox();
 const gen=epoch,call=++profileInboxRequest,after=profileInboxCursor;
 $('profileShareIncoming').disabled=true;$('profileShareIncomingMore').disabled=true;
 $('profileShareIncomingStatus').textContent='Loading shared categories…';
 try{
  const r=await api(profileShareBase+'/incoming',{after});
  if(gen!==epoch||call!==profileInboxRequest)return;
  if(!Array.isArray(r.items))throw Error('Invalid shared categories');
  profileInboxCursor=r.next;
  $('profileShareIncomingMore').hidden=!r.next;
  for(const item of r.items){
   if(!Object.hasOwn(shareCategoryDetails,item.category))continue;
   const row=node('article',item.username+' · '+item.category);
   const btn=node('button','View '+item.category);btn.type='button';
   btn.onclick=()=>{if(gen===epoch&&row.isConnected)readProfileShare(item);};
   row.append(btn);$('profileShareIncomingItems').append(row);
  }
  $('profileShareIncomingStatus').textContent=r.items.length?'Choose a shared category to view.':'No more shared categories.';
 }catch(e){if(gen===epoch&&call===profileInboxRequest){clearProfileInbox();$('profileShareIncomingStatus').textContent='Shared categories unavailable: '+e.message;}}
 finally{if(gen===epoch&&call===profileInboxRequest){$('profileShareIncoming').disabled=false;$('profileShareIncomingMore').disabled=false;}}
}
async function readProfileShare(item,offset=0){
 if($('workspace').hidden)return;
 const gen=epoch,call=++profileReadRequest,box=$('profileShareReadItems');
 box.replaceChildren(node('p','Loading shared '+item.category+'…'));
 try{
  const r=await api(profileShareBase+'/read',{grant_id:item.grant_id,offset});
  if(gen!==epoch||call!==profileReadRequest)return;
  if(r.category!==item.category||r.username!==item.username||!Array.isArray(r.items))throw Error('Invalid shared category response');
  box.replaceChildren(node('h5',r.username+' · '+r.category+' · Read only'));
  if(!r.items.length)box.append(node('p','No records in this category.'));
  const fields={profile:['username'],portfolio:['symbol','exchange','quantity','average_price'],watchlist:['symbol','exchange'],strategies:['name','instrument','created_at'],runs:['instrument','mode','status','updated_at']}[r.category];
  for(const entry of r.items){
   const row=node('dl','');
   for(const key of fields)if(typeof entry[key]==='string')row.append(node('dt',key.replaceAll('_',' ')),node('dd',entry[key]));
   box.append(row);
  }
  if(r.next!==null){
   const next=node('button','Next records');next.type='button';next.onclick=()=>{if(gen===epoch&&call===profileReadRequest)readProfileShare(item,r.next);};box.append(next);
  }
 }catch(e){if(gen===epoch&&call===profileReadRequest)box.replaceChildren(node('p','Shared category unavailable. Access may have been revoked.'));}
}
$('profileShareIncoming').onclick=()=>loadProfileInbox();
$('profileShareIncomingMore').onclick=()=>loadProfileInbox(true);
let profileShareRevision=0,profileShareSearchRevision=0,profileShareBusy=false,profileShareReady=false,profileShareEnabled=false,profileShareCursor=null;
function profileShareButtons(){
 $('profileShareToggle').disabled=!profileShareReady||profileShareBusy;
 $('profileShareRefresh').disabled=profileShareBusy;
 $('profileShareSearch').hidden=!profileShareReady||!profileShareEnabled;
 $('profileShareGrant').hidden=!profileShareReady||!profileShareEnabled;
 $('profileShareSearch').querySelector('button').disabled=profileShareBusy;
 $('profileShareGrant').querySelector('button').disabled=profileShareBusy||!$('profileShareRecipient').value;
 $('profileShareMore').hidden=!profileShareCursor;
 $('profileShareMore').disabled=profileShareBusy;
 for(const button of $('profileShareItems').querySelectorAll('button'))button.disabled=profileShareBusy||!profileShareReady;
}
function clearProfileSharing(){
 clearProfileInbox();profileShareRevision++;profileShareSearchRevision++;profileShareBusy=false;profileShareReady=false;profileShareEnabled=false;profileShareCursor=null;
 $('profileShareSearch').reset();$('profileShareGrant').reset();$('profileShareRecipient').replaceChildren();
 $('profileShareItems').replaceChildren();$('profileShareSearchStatus').textContent='';
 $('profileShareStatus').textContent='Checking sharing permission availability…';$('profileShareToggle').textContent='Sharing unavailable';
 profileShareButtons();
}
async function refreshProfileSharing(more=false){
 if(profileShareBusy||$('workspace').hidden||more&&!profileShareCursor)return;
 const gen=epoch,rev=++profileShareRevision;profileShareSearchRevision++;
 profileShareBusy=true;profileShareButtons();
 if(!more){profileShareReady=false;profileShareCursor=null;$('profileShareItems').replaceChildren();$('profileShareRecipient').replaceChildren();$('profileShareSearchStatus').textContent='';}
 try{
  const r=await api(more?profileShareBase+'/list':profileShareBase,more?{after:profileShareCursor}:undefined);
  if(gen!==epoch||rev!==profileShareRevision)return;
  if(typeof r.enabled!=='boolean'||r.reader_state!=='ready'||!Array.isArray(r.items))throw Error('Invalid permissions response');
  profileShareReady=true;profileShareEnabled=r.enabled;profileShareCursor=r.next;
  $('profileShareToggle').textContent=r.enabled?'Disable & revoke all permissions':'Enable sharing permissions';
  $('profileShareStatus').textContent=r.enabled?'Sharing permissions enabled · unpublished categories remain private':'Sharing disabled · no active permissions';
  if(!r.enabled){$('profileShareItems').replaceChildren();profileShareCursor=null;}
  else for(const item of r.items){
   const row=node('article',(item.username||'Recipient unavailable')+' · '+item.category+(item.data_published?' · data published':' · permission only'));
   const btn=node('button','Revoke');btn.type='button';
   // Existing rows remain valid while loading another page of the same session.
   btn.onclick=()=>{if(gen===epoch&&row.isConnected&&profileShareReady&&profileShareEnabled&&confirm('Revoke this category permission?'))profileShareWrite('/revoke',{grant_id:item.grant_id});};
   row.append(btn);
   if(!item.data_published&&item.username&&Object.hasOwn(shareCategoryDetails,item.category)){
    const publish=node('button','Publish '+item.category);publish.type='button';
    publish.onclick=()=>{if(gen===epoch&&row.isConnected&&profileShareReady&&profileShareEnabled&&
     confirm('Allow '+item.username+' to read your '+shareCategoryDetails[item.category]+' until you revoke this permission?'))
      profileShareWrite('/publish',{grant_id:item.grant_id,consent_version:1});};
    row.append(publish);
   }
   $('profileShareItems').append(row);
  }
  if(!more&&r.enabled&&!r.items.length)$('profileShareItems').append(node('p','No active permissions.'));
 }catch(e){if(gen===epoch&&rev===profileShareRevision){profileShareReady=false;profileShareCursor=null;$('profileShareItems').replaceChildren();$('profileShareStatus').textContent='Sharing unavailable: '+e.message;}}
 finally{if(gen===epoch&&rev===profileShareRevision){profileShareBusy=false;profileShareButtons();}}
}
async function profileShareWrite(path,body){
 if(!profileShareReady||profileShareBusy||$('workspace').hidden)return;
 const gen=epoch,rev=++profileShareRevision;profileShareSearchRevision++;profileShareBusy=true;profileShareButtons();
 let error=null;
 try{const r=await api(profileShareBase+path,body);if(r.reader_state!=='ready')throw Error('Invalid permissions response');}
 catch(e){error=e.message;}
 finally{if(gen===epoch&&rev===profileShareRevision){profileShareBusy=false;await refreshProfileSharing();if(gen===epoch&&error)$('profileShareStatus').textContent='Permission change not confirmed: '+error+' · refresh to verify';}}
}
$('profileShareRefresh').onclick=()=>refreshProfileSharing();
$('profileShareMore').onclick=()=>refreshProfileSharing(true);
$('profileShareToggle').onclick=()=>{
 if(!profileShareReady||profileShareBusy)return;
 if(profileShareEnabled&&!confirm('Disable sharing and revoke every active category permission?'))return;
 profileShareWrite('/toggle',{enabled:!profileShareEnabled});
};
$('profileSharePrefix').oninput=()=>{profileShareSearchRevision++;$('profileShareRecipient').replaceChildren();$('profileShareSearchStatus').textContent='Search again';profileShareButtons();};
$('profileShareRecipient').onchange=profileShareButtons;
$('profileShareSearch').onsubmit=async e=>{
 e.preventDefault();if(!profileShareReady||!profileShareEnabled||profileShareBusy)return;
 const gen=epoch,rev=profileShareRevision,search=++profileShareSearchRevision;
 $('profileShareRecipient').replaceChildren();profileShareButtons();$('profileShareSearchStatus').textContent='Searching…';
 try{
  const r=await api(profileShareBase+'/search',{prefix:$('profileSharePrefix').value.trim().toLowerCase()});
  if(gen!==epoch||rev!==profileShareRevision||search!==profileShareSearchRevision)return;
  for(const item of r.items){const option=node('option',item.username);option.value=item.recipient_id;$('profileShareRecipient').append(option);}
  $('profileShareSearchStatus').textContent=r.items.length?'Select a recipient and categories':'No matching active members';
 }catch(e){if(gen===epoch&&rev===profileShareRevision&&search===profileShareSearchRevision)$('profileShareSearchStatus').textContent='Search unavailable: '+e.message;}
 finally{if(gen===epoch&&rev===profileShareRevision&&search===profileShareSearchRevision)profileShareButtons();}
};
$('profileShareGrant').onsubmit=e=>{
 e.preventDefault();if(!profileShareReady||!profileShareEnabled||profileShareBusy)return;
 const recipient_id=$('profileShareRecipient').value,categories=Array.from($('profileShareGrant').querySelectorAll('input[name=category]:checked')).map(x=>x.value);
 if(!recipient_id||!categories.length){$('profileShareSearchStatus').textContent='Choose a recipient and at least one category';return;}
 if(confirm('Record the selected permissions? Data remains private until you separately publish each category.'))profileShareWrite('/grant',{recipient_id,categories});
};

function clear(){ epoch++;deskOwner=false;$('deskAdminOpen').hidden=true;$('deskSettings').open=false;closeDeskAdmin(false);clearProfileSharing();clearDerivativeArchive();clearMarketInspector();$('marketReferenceStatus').replaceChildren();clearGuardian();clearNotifications();clearLab(true);clearTradingRuns();portfolioGeneration++;portfolioMutation=null;clearPortfolioValuation();resetPortfolioEdit();$('holdingSave').disabled=false;$('watch').querySelector('button').disabled=false;for(const id of ['holdings','watchlist'])$(id).removeAttribute('aria-busy');$('portfolioStatus').textContent='Checking manual records…';$('portfolioRefresh').disabled=false;resetInstrumentFlow();clearChart();$('chartForm').reset();$('chartForm').hidden=true;$('chartAccount').replaceChildren();clearCentralSharing();clearRouting();invalidateConnections();$('brokerProfile').reset();$('brokerProfile').hidden=true;$('profileSelect').replaceChildren();clearGroww();$('growwSelect').replaceChildren();$('growwValuationExchange').value='';$('growwFetch').hidden=true;stopKotakUI();for(const id of ['login','signup','invite','holding','watch','brokerToken','assignBroker','kotakFetch','safetyForm'])$(id).reset();for(const id of ['holdings','watchlist','brokers','brokerSelect'])$(id).replaceChildren();$('intentJournal').replaceChildren();$('safety').replaceChildren();$('safetySelect').replaceChildren();$('safetyForm').hidden=true;$('kotakResult').replaceChildren();$('kotakSelect').replaceChildren();$('kotakFetch').hidden=true;$('auth').hidden=false;$('workspace').hidden=true;$('admin').hidden=true;$('users').replaceChildren();$('marketStatus').replaceChildren();$('imports').replaceChildren();$('history').replaceChildren();$('inviteResult').textContent='';$('principal').textContent='';$('next').hidden=true;cursor=null; }
function node(tag,text){const e=document.createElement(tag);e.textContent=text;return e;}
let tradingRevision=0,tradingTemplates=[],tradingWarmup=false,tradingStarting=false,tradingCapacity=null;
""" + BACKTEST_JS + STRATEGY_LIBRARY_JS + """
function selectSavedTradingRevision(s){
 const index=tradingTemplates.findIndex(t=>t.strategy_id===s.strategy_id&&t.snapshot_hash===s.snapshot_hash);
 if(index<0){$('libraryStatus').textContent='This revision is not an eligible trading template.';return;}
 $('tradingTemplate').value=String(index+1);updateTradingStart();
 const link=document.querySelector('#deskNavigation a[href="#deskPaper"]');if(link)link.click();
 $('tradingTemplate').focus();
}
// Receive only a configuration draft; this is never an authentication or
// mutation bridge. The existing owner-scoped save API remains the sole writer.
function stageBuilderDraft(raw){
 if($('workspace').hidden||!$('principal').textContent)return 'authentication_required';
 if(libraryBusy||$('libraryName').value||$('librarySettings').value)return 'busy';
 if(typeof raw!=='string'||new TextEncoder().encode(raw).length>132000)return 'invalid';
 let draft;try{draft=JSON.parse(raw);}catch(e){return 'invalid';}
 if(!draft||Object.keys(draft).sort().join(',')!=='instrument,name,settings'||
    typeof draft.name!=='string'||!draft.name.trim()||draft.name.length>100||
    !['N50','BN','SEN','FIN'].includes(draft.instrument)||
    !draft.settings||Object.keys(draft.settings).sort().join(',')!=='cases,general,ind'||
    !Array.isArray(draft.settings.cases)||draft.settings.cases.length>32||
    !draft.settings.general||typeof draft.settings.general!=='object'||Array.isArray(draft.settings.general)||
    !draft.settings.ind||typeof draft.settings.ind!=='object'||Array.isArray(draft.settings.ind))return 'invalid';
 $('libraryName').value=draft.name;$('libraryInstrument').value=draft.instrument;
 const settings=JSON.stringify(draft.settings);
 if(new TextEncoder().encode(settings).length>131072){$('librarySave').reset();return 'invalid';}
 $('librarySettings').value=settings;builderDraftStaged=true;
 $('librarySave').closest('details').open=true;
 $('libraryStatus').textContent='Builder draft ready for '+$('principal').textContent+'. Review and Save private strategy. Nothing has been saved.';
 $('librarySave').scrollIntoView({block:'start'});$('libraryName').focus();
 return 'staged';
}
window.addEventListener('message',e=>{
 if(e.origin!=='http://127.0.0.1:8001'||!window.opener||e.source!==window.opener||
    e.data?.type!=='gb-library-draft'||typeof e.data.nonce!=='string'||!/^[0-9a-f]{32}$/.test(e.data.nonce))return;
 const status=stageBuilderDraft(e.data.raw);
 e.source.postMessage({type:'gb-library-draft-result',nonce:e.data.nonce,status},e.origin);
});
let tradingLiveAvailable=false,tradingObserving=false;
const liveReadinessButton=node('button','Check Live readiness');
liveReadinessButton.type='button';liveReadinessButton.id='tradingLiveReadiness';liveReadinessButton.hidden=true;
$('tradingStartStatus').after(liveReadinessButton);
const liveReadinessText=node('p','');liveReadinessText.id='tradingLiveReadinessStatus';
liveReadinessText.setAttribute('aria-live','polite');liveReadinessText.hidden=true;liveReadinessButton.after(liveReadinessText);
let liveReadinessBusy=false;
const liveBlockerLabels={
 live_mutations_disabled:'Host live certification / activation is not available.',
 not_found:'Saved strategy or account is unavailable.',
 stale_or_missing:'Routing preferences changed; refresh the selected route.',
 select_own_data_account_first:'Select your own data account.',
 paper_feed_probe_unsupported:'Selected data provider has no active supported feed adapter.',
 connect_saved_broker_first:'Connect the selected data broker in Profile.',
 invalid_route_override:'Select a valid data and execution route.',
 live_execution_provider_unsupported:'Selected execution broker has no active certified dispatch adapter.',
 one_case_required:'Live execution currently supports exactly one enabled strategy case.',
 fixed_size_required:'Live execution currently requires fixed sizing.',
 account_risk_limits_unconfigured:'Configure all account risk limits in Safety.',
 emergency_latched:'Account emergency stop is latched.',
 connect_saved_execution_account_first:'Connect the selected execution account in Profile.',
 strategy_or_route_unavailable:'Saved strategy or route could not be verified.',
 invalid_strategy_or_route:'Invalid strategy or route.'
};
async function checkLiveReadiness(template,route){
 const r=await api('/api/workspace/trading/live-preflight',{source_id:template.source_id,strategy_id:template.strategy_id,snapshot_hash:template.snapshot_hash,route});
 if(r.strategy_id!==template.strategy_id||r.snapshot_hash!==template.snapshot_hash||
    r.live_orders_enabled!==false||r.execution_eligible!==false||r.broker_sampled!==false||
    !Array.isArray(r.blockers)||!r.blockers.every(x=>typeof x==='string')||
    !['blocked','configuration_ready'].includes(r.state)||(r.state==='configuration_ready')!==(!r.blockers.length))
  throw Error('Invalid Live readiness receipt');
 return r;
}
function showLiveReadiness(r){
 liveReadinessText.textContent=r.blockers.length?r.blockers.map(x=>liveBlockerLabels[x]||'Readiness check unavailable').join(' '):
  'Configuration checks passed. Broker market/risk evidence is checked again at execution; no order was sent.';
}
liveReadinessButton.onclick=async()=>{
 const template=tradingTemplates[Number($('tradingTemplate').value)-1],route=paperFeedSelection;
 if(liveReadinessButton.disabled||!template||!route)return;
 const gen=epoch,rev=tradingRevision,routeRev=paperFeedGeneration;
 const current=()=>gen===epoch&&rev===tradingRevision&&routeRev===paperFeedGeneration&&route===paperFeedSelection&&
  $('tradingMode').value==='live'&&tradingTemplates[Number($('tradingTemplate').value)-1]===template;
 liveReadinessBusy=true;updateTradingStart();liveReadinessText.textContent='Checking selected strategy and route…';
 try{const r=await checkLiveReadiness(template,route);if(current())showLiveReadiness(r);}
 catch(e){if(current())liveReadinessText.textContent='Live readiness unavailable: '+e.message;}
 finally{liveReadinessBusy=false;updateTradingStart();}
};

function updateTradingStart(){
 const live=$('tradingMode').value==='live',refreshing=$('tradingRefresh').disabled;
 $('tradingStart').textContent=live?(tradingLiveAvailable?'Start Live strategy':'Start Live strategy (disabled)'):'Start Paper strategy';
 $('tradingStart').disabled=liveReadinessBusy||refreshing||(live&&!tradingLiveAvailable)||tradingStarting||tradingObserving||!tradingWarmup||!paperFeedSelection||!$('tradingTemplate').value||(!live&&tradingCapacity?.available===0);
 liveReadinessButton.hidden=!live;liveReadinessText.hidden=!live;
 liveReadinessButton.disabled=!live||refreshing||liveReadinessBusy||tradingStarting||tradingObserving||!paperFeedSelection||!$('tradingTemplate').value;
 if(!live||!paperFeedSelection||!$('tradingTemplate').value)liveReadinessText.textContent='';
 $('tradingObservePanel').hidden=!live;
 $('tradingObserve').disabled=refreshing||!live||tradingStarting||tradingObserving||!paperFeedSelection||!$('tradingTemplate').value;
}
function clearTradingTemplates(){
 liveReadinessText.textContent='';
 tradingTemplates=[];tradingWarmup=false;tradingStarting=false;tradingCapacity=null;tradingLiveAvailable=false;tradingObserving=false;
 $('tradingObservePanel').hidden=true;$('tradingObserve').disabled=true;$('tradingObserveStatus').textContent='';
 $('tradingTemplate').replaceChildren(new Option('Select strategy',''));
 $('tradingStartStatus').textContent='Select your saved strategy and data route below.';
 $('tradingStart').disabled=true;
}
$('tradingTemplate').onchange=()=>{liveReadinessText.textContent='';updateTradingStart();};
$('tradingStart').onclick=async()=>{
 const template=tradingTemplates[Number($('tradingTemplate').value)-1],route=paperFeedSelection;
 const live=$('tradingMode').value==='live';
 if(!template||!route||$('tradingStart').disabled)return;
 const gen=epoch,rev=tradingRevision,routeRev=paperFeedGeneration;
 const current=()=>gen===epoch&&rev===tradingRevision&&routeRev===paperFeedGeneration&&route===paperFeedSelection&&
   $('tradingMode').value===(live?'live':'paper')&&tradingTemplates[Number($('tradingTemplate').value)-1]===template;
 tradingStarting=true;updateTradingStart();
 try{
  if(live){
   const readiness=await checkLiveReadiness(template,route);
   if(!current())return;
   showLiveReadiness(readiness);
   if(readiness.state!=='configuration_ready')return;
  }
  if(!confirm(live?'Start REAL orders for '+template.name+' on the selected execution account?':'Start a new simulated Paper run for '+template.name+'?')||!current())return;
  const r=await api(live?'/api/workspace/trading/live-start':'/api/workspace/trading/start',{source_id:template.source_id,strategy_id:template.strategy_id,
    snapshot_hash:template.snapshot_hash,route,...(live?{confirm_live:true}:{})});
  if(gen!==epoch)return;
  if(r.execution_mode!==(live?'live':'paper')||r.live_orders_enabled!==live)throw Error('Unexpected run response');
  $('tradingStartStatus').textContent=(live?'Live':'Paper')+' run created: '+r.run_id;
  await refreshTradingRuns();
 }catch(e){if(gen===epoch)$('tradingStartStatus').textContent=e.message;}
 finally{if(gen===epoch){tradingStarting=false;updateTradingStart();}}
};
$('tradingObserve').onclick=async()=>{
 const button=$('tradingObserve'),status=$('tradingObserveStatus');
 const template=tradingTemplates[Number($('tradingTemplate').value)-1],route=paperFeedSelection;
 if(!template||!route||button.disabled||$('tradingMode').value!=='live')return;
 const gen=epoch,rev=tradingRevision,routeRev=paperFeedGeneration;
 const current=()=>gen===epoch&&rev===tradingRevision&&routeRev===paperFeedGeneration&&
  route===paperFeedSelection&&$('tradingMode').value==='live'&&!$('workspace').hidden&&
  tradingTemplates[Number($('tradingTemplate').value)-1]===template;
 tradingObserving=true;updateTradingStart();status.textContent='Opening read-only strategy observation…';
 try{
  const r=await api('/api/workspace/trading/observe',{
   source_id:template.source_id,strategy_id:template.strategy_id,snapshot_hash:template.snapshot_hash,
   route,confirm_observation:true,
  });
  if(!current())return;
  if(typeof r.run_id!=='string'||!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(r.run_id)||
   r.execution_mode!=='live'||r.observation_only!==true||r.execution_eligible!==false||r.live_orders_enabled!==false)
   throw Error('Unexpected read-only observation receipt');
  status.textContent='Read-only observation created. Real orders remain disabled.';
  openRunChart({run_id:r.run_id,instrument:template.instrument,name:template.name,execution_mode:'live',observation_only:true});
 }catch(e){
  const reason={chart_readonly_review_unavailable:'This host has not enabled read-only strategy review.',
   chart_observation_limit:'The read-only observation limit is reached. Check your existing runs.',
   explicit_chart_observation_confirmation_required:'The server did not accept read-only observation confirmation.'};
  if(current())status.textContent=Object.hasOwn(reason,e.message)?reason[e.message]:'Observation unavailable: '+e.message;
 }
 finally{if(gen===epoch){tradingObserving=false;updateTradingStart();}}
};
let diagnosticRevision=0,diagnosticTimer=null,diagnosticShare=null,diagnosticRenderer=null;
function clearRunDiagnostics(){
 diagnosticRevision++;clearTimeout(diagnosticTimer);diagnosticTimer=null;diagnosticShare=null;diagnosticRenderer=null;
 $('runShareImport').reset();$('runShareImport').querySelector('button').disabled=false;$('runShareOutgoing').replaceChildren();$('runShareIncoming').replaceChildren();$('runShareDetail').replaceChildren();
 $('runShareStatus').textContent='';$('runDiagnostics').open=false;
}
async function refreshRunShares(){
 const gen=epoch;
 try{
  const list=await api('/api/workspace/run-shares');if(gen!==epoch)return;
  const outgoing=$('runShareOutgoing'),incoming=$('runShareIncoming');outgoing.replaceChildren();incoming.replaceChildren();
  if(list.outgoing.length)outgoing.append(node('h4','Your active grants'));
  for(const s of list.outgoing){
   const row=node('article','Run '+s.run_id+' · expires '+s.expires_at);
   const revoke=node('button','Revoke access');revoke.type='button';
   revoke.onclick=async()=>{if(gen!==epoch||!confirm('Revoke this diagnostic grant?'))return;revoke.disabled=true;
    try{await api('/api/workspace/run-shares/revoke',{share_id:s.share_id});if(gen===epoch)await refreshRunShares();}
    catch(e){if(gen===epoch)$('runShareStatus').textContent=e.message;}finally{revoke.disabled=false;}};
   row.append(revoke);outgoing.append(row);
  }
  incoming.append(node('h4','Imported read-only runs'));
  for(const s of list.incoming){
   const row=node('article','Run '+s.run_id+' · expires '+s.expires_at);
   const open=node('button','Observe run');open.type='button';open.onclick=()=>openSharedRun(s);
   row.append(open);incoming.append(row);
  }
  if(!list.incoming.length)incoming.append(node('p','No imported run grants'));
  if(diagnosticShare&&!list.incoming.some(s=>s.share_id===diagnosticShare.share_id))closeSharedRun();
 }catch(e){if(gen===epoch)$('runShareStatus').textContent=e.message;}
}
async function createDiagnosticShare(item){
 const recipient=prompt('Developer / support user’s Green Bull username');
 if(!recipient||!confirm('Allow this named user to observe this Live run for up to 24 hours?'))return;
 const gen=epoch;
 try{
  const result=await api('/api/workspace/run-shares/create',{run_id:item.run_id,recipient:recipient.trim()});
  if(gen!==epoch)return;
  $('runDiagnostics').open=true;
  const out=$('runShareStatus');out.replaceChildren(node('span','Run code for '+result.recipient+' (copy now): '+result.code));
  const copy=node('button','Copy run code');copy.type='button';copy.onclick=async()=>{if(gen!==epoch)return;try{await navigator.clipboard.writeText(result.code);}catch(e){out.append(node('span',' · Select and copy the code manually.'));}};
  out.append(copy);await refreshRunShares();
 }catch(e){if(gen===epoch){$('runDiagnostics').open=true;$('runShareStatus').textContent=e.message;}}
}
function closeSharedRun(){
 diagnosticRevision++;clearTimeout(diagnosticTimer);diagnosticTimer=null;diagnosticShare=null;diagnosticRenderer=null;$('runShareDetail').replaceChildren();
}
function openSharedRun(s){
 closeSharedRun();diagnosticShare=s;readSharedRun();
}
async function readSharedRun(){
 const s=diagnosticShare;if(!s||$('workspace').hidden)return;
 const gen=epoch,rev=++diagnosticRevision,host=$('runShareDetail');
 clearTimeout(diagnosticTimer);diagnosticTimer=null;
 try{
  const r=await api('/api/workspace/run-shares/read',{share_id:s.share_id});
  if(gen!==epoch||rev!==diagnosticRevision||diagnosticShare!==s)return;
  if(r.share_id!==s.share_id||r.run_id!==s.run_id||r.permission!=='read_only'||r.execution_eligible!==false)throw Error('Unexpected diagnostic scope');
  const wasOpen=host.querySelector('details')?.open===true;
  host.replaceChildren(node('h3','Read-only run · '+r.instrument+' · '+r.status),
    node('p','Checkpoint '+r.checkpoint_version+' · '+r.updated_at+' · Worker '+r.worker_liveness),
    node('p','Feed: '+r.feed.state+(r.feed.market_data_authorized?' · authorized cached observations':' · raw market data not authorized')),
    node('p','Orders '+r.execution.recorded_attempts+' · Pending '+r.execution.pending_count+' · Gross realized ₹'+r.execution.realized_gross+' · Fees excluded'));
  const close=node('button','Close observation');close.type='button';close.onclick=closeSharedRun;host.append(close);
  const plot=node('div','');host.append(plot);
  if(r.feed.last_observed_second){const s=r.feed.last_observed_second;host.append(node('p','Latest observed second · O/H/L/C '+[s.open,s.high,s.low,s.close].join(' / ')+' · Not verified continuous data'));}
  if(r.feed.bars.length||r.feed.current){
   diagnosticRenderer=new DeskCandleChart(plot);
   diagnosticRenderer.update({instrument:[r.instrument,'Shared run'],interval_seconds:60,run_checkpoint:true,chart:{closed:r.feed.bars,current:r.feed.current,generation:r.share_id},markers:r.markers});
  }else plot.append(node('p','Chart candles unavailable; no data reconstructed.'));
  for(const l of r.execution.legs){
   host.append(node('p',l.contract.trading_symbol+' · '+l.entry_side+' · Entry '+l.entry_quantity+' · Remaining '+l.remaining_quantity+' · '+(l.state||'Observed')));
   for(const a of l.exit_attempts||[])host.append(node('p','Exit attempt '+a.event_index+' · '+a.state+' · Requested '+a.requested_quantity+' · Filled '+(a.filled_quantity??'Unknown')));
  }
  if(r.execution.dispatch_states.length)host.append(node('p','Dispatch states: '+r.execution.dispatch_states.join(' · ')));
  host.append(node('h4','Confirmed trade evidence'));
  for(const m of r.markers)host.append(node('p',new Date(m.time_ms).toISOString()+' · '+m.kind+' · '+m.contract_label+' · Qty '+m.quantity+' · ₹'+m.premium));
  if(!r.markers.length)host.append(node('p','No confirmed fills'));
  host.append(node('p','Strategy signals: '+r.signals.state+' · Confirmed fills are not strategy signals'));
  if(r.strategy){const details=node('details','');details.open=wasOpen;details.append(node('summary','Public strategy · '+r.strategy.name+' · '+r.strategy.code),node('pre',JSON.stringify(r.strategy.settings,null,2)));host.append(details);}
  else host.append(node('p','Strategy settings private or exact public revision unavailable'));
  diagnosticTimer=setTimeout(()=>{if(gen===epoch&&rev===diagnosticRevision)readSharedRun();},5000);
 }catch(e){if(gen===epoch&&rev===diagnosticRevision){closeSharedRun();$('runShareStatus').textContent='Observation unavailable: '+e.message;await refreshRunShares();}}
}
$('runShareImport').onsubmit=async e=>{
 e.preventDefault();const gen=epoch,btn=e.currentTarget.querySelector('button');btn.disabled=true;
 try{const s=await api('/api/workspace/run-shares/import',{code:$('runShareCode').value.trim()});if(gen!==epoch)return;$('runShareImport').reset();await refreshRunShares();if(gen===epoch)openSharedRun(s);}
 catch(error){if(gen===epoch)$('runShareStatus').textContent=error.message;}finally{btn.disabled=false;}
};
$('runShareRefresh').onclick=refreshRunShares;
function clearTradingRuns(){
 tradingRevision++;clearTradingTemplates();clearStrategyLibrary();clearRunDiagnostics();$('tradingStartPanel').hidden=false;$('tradingMode').value='paper';$('paperFeedCheck').hidden=false;$('tradingRuns').replaceChildren();
 $('tradingStatus').textContent='';$('tradingRefresh').disabled=false;
}
async function refreshTradingRuns(){
 const gen=epoch,rev=++tradingRevision,mode=$('tradingMode').value,btn=$('tradingRefresh');
 btn.disabled=true;$('tradingRuns').replaceChildren();$('paperFeedCheck').hidden=false;$('tradingStartPanel').hidden=false;updateTradingStart();
 $('tradingStatus').textContent=mode==='live'?'Live execution disabled. Loading shared strategy setup…':'Loading saved paper runs…';
 try{
  const r=await api('/api/workspace/trading/runs');
  if(gen!==epoch||rev!==tradingRevision)return;
  const [t,library]=await Promise.all([api('/api/workspace/trading/templates'),api('/api/workspace/strategies')]);
  if(gen!==epoch||rev!==tradingRevision)return;
  renderStrategyLibrary(library,t.archived_items||[]);
  await refreshRunShares();if(gen!==epoch||rev!==tradingRevision)return;
  const selected=tradingTemplates[Number($('tradingTemplate').value)-1];
  tradingTemplates=t.items;tradingWarmup=t.warmup_configured===true;tradingCapacity=r.paper_capacity||null;tradingLiveAvailable=t.live_start_available===true;
  $('tradingTemplate').replaceChildren(new Option('Select strategy',''));
  tradingTemplates.forEach((s,j)=>$('tradingTemplate').append(new Option(s.name+' · '+s.instrument+' · '+s.code,String(j+1))));
  const index=selected?tradingTemplates.findIndex(s=>s.source_id===selected.source_id&&s.strategy_id===selected.strategy_id&&s.snapshot_hash===selected.snapshot_hash):-1;
  if(index>=0)$('tradingTemplate').value=String(index+1);
  if(!tradingWarmup)$('tradingStartStatus').textContent='Host one-minute warm-up source not configured.';
  else if(!tradingTemplates.length)$('tradingStartStatus').textContent='No eligible saved strategy templates.';
  else if(mode==='paper'&&tradingCapacity)$('tradingStartStatus').textContent=tradingCapacity.active+' / '+tradingCapacity.limit+' active Paper checkpoints · '+tradingCapacity.available+' slots available';
  updateTradingStart();
  if(mode==='live'){
   $('tradingStatus').textContent=tradingLiveAvailable?'Live execution available. Select the exact account and confirm real orders.':'Live execution disabled. Saved actual-order evidence is read-only.';
   $('tradingStartStatus').textContent=tradingLiveAvailable?'Confirm real orders only after reviewing strategy and execution account.':'Live requires verified broker execution adapter, reconciliation, risk checks and explicit activation approval.';
  }
  const rows=r.items.filter(i=>i.execution_mode===mode);
  for(const i of rows){
   const row=node('article',(i.name||i.run_id)+' · '+i.instrument+' · '+i.status+' · Checkpoint '+i.version);row.dataset.runId=i.run_id;row.tabIndex=-1;
   const open=node('button','Show Trades on Chart');open.type='button';
   open.onclick=()=>{if(gen===epoch&&rev===tradingRevision)openRunChart(i);};row.append(open);
   if(i.execution_mode==='live'){
    const share=node('button','Share run');share.type='button';
    share.onclick=()=>{if(gen===epoch&&rev===tradingRevision)createDiagnosticShare(i);};row.append(share);
    const report=node('section',''),show=node('button','Execution Report');show.type='button';report.hidden=true;
    report.setAttribute('aria-label','Live execution report');show.setAttribute('aria-expanded','false');
    show.onclick=async()=>{
     if(gen!==epoch||rev!==tradingRevision)return;
     report.hidden=!report.hidden;show.setAttribute('aria-expanded',String(!report.hidden));
     show.textContent=report.hidden?'Execution Report':'Hide execution report';
     if(report.hidden)return;
     show.disabled=true;report.replaceChildren(node('p','Loading stored execution evidence…'));
     try{
      const result=await api('/api/workspace/labs/execution-quality',{run_id:i.run_id,reference_prices:{}});
      if(gen!==epoch||rev!==tradingRevision||!row.isConnected)return;
      if(result.run_id!==i.run_id||result.execution_mode!=='live'||result.execution_eligible!==false||!result.timing_receipt)
       throw Error('Stored execution report is unavailable');
      report.replaceChildren();dockExecutionTiming(report,result.timing_receipt);
      if(result.rows.length)labTable(report,['Contract','Provider fill time','Side','Quantity','Fill premium'],
       result.rows.map(x=>[x.contract,new Date(x.time_ms).toISOString(),x.side,x.quantity,x.premium]));
     }catch(e){if(gen===epoch&&rev===tradingRevision&&row.isConnected)report.replaceChildren(node('p','Execution Report unavailable: '+e.message));}
     finally{if(gen===epoch&&rev===tradingRevision&&row.isConnected)show.disabled=false;}
    };
    row.append(show,report);
   }
   if(i.recovery_candidate===true){
    row.append(node('p','Worker heartbeat expired · checkpoint retained. Recover only if the original inputs and minute still match.'));
    for(const [action,label,disabled] of [['recover','Recover saved Paper run',!tradingWarmup||i.stop_requested],
                                           ...(deskOwner?[['guardian-recover','Guardian recovery (requires enabled playbook)',!tradingWarmup||i.stop_requested]]:[]),
                                           ['interrupt','Retain as interrupted',false]]){
     const btn=node('button',label);btn.type='button';btn.disabled=disabled;
     btn.onclick=async()=>{
      if(gen!==epoch||rev!==tradingRevision||!confirm(label+'? No real orders will be sent.'))return;
      btn.disabled=true;
      try{
       const result=await api('/api/workspace/trading/'+action,{run_id:i.run_id,version:i.version});
       if(gen!==epoch||rev!==tradingRevision)return;
       if(result.run_id!==i.run_id||result.live_orders_enabled!==false)throw Error('Unexpected recovery response');
       await refreshTradingRuns();
      }catch(e){if(gen===epoch&&rev===tradingRevision){btn.disabled=false;$('tradingStatus').textContent=e.message;}}
     };row.append(btn);
    }
   }else if(i.status==='running'){
    const stop=node('button',i.stop_requested?'Stop requested':'Stop strategy');stop.type='button';stop.disabled=i.stop_requested===true;
    stop.onclick=async()=>{
     if(gen!==epoch||rev!==tradingRevision||!confirm(i.execution_mode==='live'?'Request Live stop? New entries will be blocked; confirmed exposure must be reconciled and closed.':'Request stop? Saved positions will be retained.'))return;
     stop.disabled=true;
     try{
      const result=await api('/api/workspace/trading/stop',{run_id:i.run_id});
      if(gen!==epoch||rev!==tradingRevision)return;
      if(result.run_id!==i.run_id||result.live_orders_enabled!==false)throw Error('Unexpected stop response');
      await refreshTradingRuns();
     }catch(e){if(gen===epoch&&rev===tradingRevision){stop.disabled=false;$('tradingStatus').textContent=e.message;}}
    };row.append(stop);
   }
   $('tradingRuns').append(row);
  }
  $('tradingStatus').textContent=(rows.length?rows.length+' saved '+mode+' runs':'No saved '+mode+' runs')+(r.truncated?' · list limited':'')+(mode==='live'?(tradingLiveAvailable?' · Live execution available':' · Live execution disabled; read-only observations'):(tradingCapacity?' · '+tradingCapacity.active+' / '+tradingCapacity.limit+' active Paper checkpoints':'')+' · Checkpoint state; expired heartbeat is not proof of process death');
 }catch(e){if(gen===epoch&&rev===tradingRevision)$('tradingStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===tradingRevision){btn.disabled=false;updateTradingStart();}}
}
$('tradingMode').onchange=refreshTradingRuns;$('tradingRefresh').onclick=refreshTradingRuns;
async function users(after=''){
 const gen=epoch;const r=await api('/api/admin/users?after='+encodeURIComponent(after));if(gen!==epoch)return;$('users').replaceChildren();
 for(const u of r.items){const row=node('article',u.username+' · '+u.role+' · '+(u.active?'Active':'Inactive'));if(u.role!=='owner'){const btn=node('button',u.active?'Deactivate':'Reactivate');btn.onclick=async()=>{if(gen!==epoch||!confirm(btn.textContent+' '+u.username+'?'))return;btn.disabled=true;try{await api('/api/admin/'+(u.active?'deactivate':'reactivate'),{username:u.username});if(gen===epoch)await users(after);}catch(e){msg(e.message);}finally{btn.disabled=false;}};row.append(btn);}$('users').append(row);}
 cursor=r.next;$('next').hidden=!cursor;
}
const onPortfolioContext=holdings=>updateInstrumentContext(holdings,instrumentAccounts,instrumentRouting);
const afterPortfolioChange=null;
""" + PORTFOLIO_JS + """
let brokerReportRequest=null;
const brokerReportKinds={holdings:'Holdings',positions:'Positions',orders:'Orders',trades:'Trades',limits:'Margins and limits',margin:'Margin',
 positions_cash:'Cash positions',positions_fno:'F&O positions',orders_cash:'Cash orders',orders_fno:'F&O orders',trades_cash:'Cash trades',trades_fno:'F&O trades'};
const brokerReportStates={reported:'Reported',partial:'Partial',unavailable:'Unavailable',not_applicable:'Not applicable'};
const brokerReportReasons={credentials_missing:'No credential stored',adapter_unavailable:'Adapter unavailable',account_identity_unverified:'Broker did not independently verify identity',
 observation_time_unavailable:'Observation time unavailable',rate_limited:'Broker read limit reached',kotak_session_required:'Start your existing Kotak read-only session',
 broker_vault_unavailable:'Broker vault unavailable',broker_report_unavailable:'Broker report unavailable'};
function clearBrokerReport(){
 if(brokerReportRequest){brokerReportRequest.abort();brokerReportRequest=null;}
 const view=$('combinedBrokerReports');if(view)view.remove();
}
function brokerReportBook(title,book){
 const group=node('details','');const state=brokerReportStates[book.state]||'Unavailable';
 const total=Number.isSafeInteger(book.count)&&book.count>=0?' · '+book.count+' observed rows':'';
 group.append(node('summary',title+' · '+state+total));
 group.addEventListener('toggle',()=>{
  if(!group.open||group.children.length>1)return;
  if(!book.data||typeof book.data!=='object'){group.append(node('p','No usable observations.'));return;}
  const data=Array.isArray(book.data)?book.data.slice(0,200):[book.data];
  if(!data.length){group.append(node('p',book.state==='reported'?'No rows reported.':'No rows available in this partial report.'));return;}
  // Show only normalized account observations, never markup returned by an adapter.
  const pre=node('pre',JSON.stringify(data,null,2));pre.tabIndex=0;pre.setAttribute('aria-label',title+' observations');group.append(pre);
 },false);
 return group;
}
function validBrokerReport(report,ids,choices){
 if(!report||report.source!=='selected_broker_observations'||report.atomic_snapshot!==false||
    report.execution_eligible!==false||report.live_orders_enabled!==false||
    !Array.isArray(report.accounts)||report.accounts.length!==ids.length)return false;
 const pending=new Set(ids);
 return report.accounts.every(account=>account&&pending.delete(account.account_id)&&choices.get(account.account_id)?.provider===account.provider&&
    account.execution_eligible===false&&account.live_orders_enabled===false);
}
function renderBrokerReadViews(registry){
 clearBrokerReport();
 const host=$('deskReports');if(!host)return;
 const panel=node('section','');panel.id='combinedBrokerReports';
 panel.setAttribute('aria-label','Combined read-only broker reports');
 panel.append(node('h4','Combined broker reports'),node('p','Select up to six configured accounts. Reports are fetched on request, not combined as a single balance. No order action.'));
 const slots=registry.slots;
 if(!Array.isArray(slots)||slots.length!==6||slots.some((s,i)=>!s||s.slot!==i+1||
    typeof s.reserved!=='boolean'||typeof s.display_name!=='string'||(!s.reserved&&typeof s.provider!=='string'))){
  panel.append(node('p','Broker registry unavailable. Provider-specific reports below may still work.'));host.querySelector('header').after(panel);return;
 }
 const choices=new Map(), fields=node('fieldset','');fields.append(node('legend','Select broker accounts'));
 for(const slot of slots){
  const accounts=registry.items.filter(i=>i.provider===slot.provider);
  if(slot.reserved){fields.append(node('p',slot.display_name+' · Reserved'));continue;}
  fields.append(node('p',slot.display_name+(accounts.length?'':' · No assigned account')));
  for(const a of accounts){
   const label=node('label',a.account+(a.configured?'':' · No credential stored'));
   const check=node('input','');check.type='checkbox';check.value=a.id;
   check.disabled=!registry.vault_available||a.configured!==true;label.prepend(check);fields.append(label);
   choices.set(a.id,a);
  }
 }
 const button=node('button','Fetch selected broker reports');button.type='button';
 const status=node('p','Select an account to fetch its reports.');status.id='combinedBrokerStatus';status.setAttribute('role','status');
 const output=node('div','');output.id='combinedBrokerOutput';
 const selected=()=>Array.from(fields.querySelectorAll('input:checked'),b=>b.value);
 const update=()=>{
  if(brokerReportRequest){brokerReportRequest.abort();brokerReportRequest=null;}
  output.replaceChildren();const n=selected().length;button.disabled=n===0||n>6;
  status.textContent=!registry.vault_available?'Broker vault unavailable.':n>6?'Choose at most six accounts.':n?n+' selected. Reports are not requested yet.':'Select a configured account.';
 };
 fields.onchange=update;
 button.onclick=async()=>{
  const ids=selected();if(button.disabled||!ids.length||ids.length>6)return;
  const generation=epoch,controller=new AbortController();
  brokerReportRequest=controller;button.disabled=true;output.replaceChildren();status.textContent='Fetching selected read-only reports…';
  try{
   const report=await api('/api/workspace/brokers/portfolio',{account_ids:ids},controller.signal);
   if(generation!==epoch||brokerReportRequest!==controller||!panel.isConnected)return;
   if(!validBrokerReport(report,ids,choices))throw Error('Unverified broker report response');
   status.textContent=report.complete===true?'Reports received; observation times can differ.':'Some reports are incomplete or unavailable. No totals were inferred.';
   for(const account of report.accounts){
    const label=choices.get(account.account_id);
    const row=node('article','');row.append(node('h5',label.provider+' · '+label.account));
    const state=brokerReportStates[account.state]||'Unavailable';
    const timestamp=typeof account.observed_at==='string'?account.observed_at:'Time unavailable';
    row.append(node('p',state+' · '+timestamp+' · '+(account.account_identity_verified===true?'Broker identity verified':'Broker identity unverified')));
    if(account.reason)row.append(node('p',brokerReportReasons[account.reason]||'Report incomplete'));
    for(const [name,title] of Object.entries(brokerReportKinds)){
     if(account.reports&&account.reports[name])row.append(brokerReportBook(title,account.reports[name]));
    }
    output.append(row);
   }
  }catch(e){if(generation===epoch&&brokerReportRequest===controller&&panel.isConnected)status.textContent='Broker reports unavailable: '+e.message;}
  finally{if(brokerReportRequest===controller){brokerReportRequest=null;if(generation===epoch&&panel.isConnected)button.disabled=false;}}
 };
 panel.append(fields,button,status,output);host.querySelector('header').after(panel);update();
}
async function operational(){
 clearGroww();clearKotakReport();
 const generation=epoch;
 const portfolio=portfolioRefresh();
 const [b,s,routing]=await Promise.all([api('/api/workspace/brokers'),api('/api/workspace/safety'),api('/api/workspace/routing')]);
 await portfolio;
 if(generation!==epoch)return;
 for(const id of ['brokers','brokerSelect'])$(id).replaceChildren();
 renderBrokerReadViews(b);
 function action(row,label,path,body){const btn=node('button',label);btn.onclick=async()=>{if(generation!==epoch||!confirm(label+'?'))return;if(path==='/api/workspace/brokers/clear')invalidateConnections();btn.disabled=true;try{await api(path,body);if(generation===epoch)await operational();}catch(e){if(generation===epoch)msg(e.message);}finally{btn.disabled=false;}};row.append(btn);}
 updateInstrumentContext(instrumentHoldings,b.items,routing);
 for(const i of b.items){const row=node('article',i.provider+' · '+i.account+' · '+(i.configured?'Token stored':'No token')+' · Unverified');action(row,'Remove token','/api/workspace/brokers/clear',{id:i.id});$('brokers').append(row);const option=node('option',i.provider+' · '+i.account);option.value=i.id;$('brokerSelect').append(option);}
 renderRouting(b.items,routing);
 chartAccounts(b.items);
 if(!b.items.length)$('brokers').textContent='No assigned account';
 $('brokerToken').hidden=!b.vault_available||!b.items.length;
 const previousProfile=$('profileSelect').value;
 $('profileSelect').replaceChildren();for(const i of b.items.filter(x=>['groww','kotak'].includes(x.provider))){const opt=node('option',i.provider+' · '+i.account);opt.value=i.id;opt.dataset.provider=i.provider;$('profileSelect').append(opt);}
 if(Array.from($('profileSelect').options).some(o=>o.value===previousProfile))$('profileSelect').value=previousProfile;
 profileFields();$('brokerProfile').hidden=!b.vault_available||!$('profileSelect').options.length;
 connectItems=b.items;$('connectBrokers').hidden=!b.vault_available||!b.items.length;
 $('growwSelect').replaceChildren();for(const i of b.items.filter(x=>x.provider==='groww'&&x.configured)){const opt=node('option',i.account);opt.value=i.id;$('growwSelect').append(opt);}
 $('growwFetch').hidden=!b.vault_available||!$('growwSelect').options.length;
 $('safety').replaceChildren();$('safetySelect').replaceChildren();
 for(const i of s.items){
  const a=b.items.find(x=>x.id===i.id);if(!a)continue;
  const option=node('option',a.provider+' · '+a.account);option.value=i.id;$('safetySelect').append(option);
  const row=node('article',a.provider+' · '+a.account+' · '+(i.max_quantity===null?'Limits unset':'Max qty '+i.max_quantity+' · Gross ₹'+i.max_gross)+' · '+(i.emergency_latched?'Emergency latched':'Live disabled'));
  if(i.max_account_gross!=null)row.append(node('p','Account gross ₹'+i.max_account_gross+' · Daily loss ₹'+i.max_daily_loss+' · Cost reserve ₹'+i.daily_cost_reserve+' · Spread '+i.max_spread_bps+' bps'));
  if(!i.emergency_latched)action(row,'Latch emergency (no unlock)','/api/workspace/safety/latch',{id:i.id});
  $('safety').append(row);
 }
 $('safetyForm').hidden=!$('safetySelect').options.length;
 $('kotakSelect').replaceChildren();for(const i of b.items.filter(x=>x.provider==='kotak'&&x.configured)){const opt=node('option',i.account);opt.value=i.id;$('kotakSelect').append(opt);}
 $('kotakFetch').hidden=!b.vault_available||!$('kotakSelect').options.length;
 if($('kotakFetch').hidden|| (kotakId&&!Array.from($('kotakSelect').options).some(o=>o.value===kotakId))){stopKotakUI();$('kotakResult').replaceChildren();}
}
async function intentJournal(){
 const gen=epoch;
 try{const r=await api('/api/workspace/orders/intents');if(gen!==epoch)return;
  $('intentJournal').replaceChildren();
  for(const i of r.items)$('intentJournal').append(node('article',i.created_at+' · '+i.side+' '+i.quantity+' '+i.symbol+' @ ₹'+i.limit_price+' · Recorded, never sent'));
  if(!r.items.length)$('intentJournal').textContent='No recorded intents';
  if(r.truncated)$('intentJournal').append(node('p','Showing latest 100'));
 }catch(e){if(gen===epoch)$('intentJournal').textContent='Journal unavailable: '+e.message;}
}
$('intentRefresh').onclick=intentJournal;
let guardianRev=0,guardianTimer=null;
function clearGuardian(){
 guardianRev++;clearTimeout(guardianTimer);guardianTimer=null;
 for(const id of ['guardianStatus','guardianChecks','guardianDomains','guardianIncidents','guardianHistory','guardianReports','guardianPlaybooks','guardianActions'])$(id).replaceChildren();
 $('guardianRefresh').disabled=false;
}
function scheduleGuardian(){
 clearTimeout(guardianTimer);
 if(!$('admin').hidden&&!document.hidden)guardianTimer=setTimeout(refreshGuardian,30000);
}
const guardianProbeScope={market_port:'Fixed loopback HTTP liveness only',builder_port:'Loopback TCP listener only',desk_port:'Loopback TCP listener only',identity_db:'Identity database SELECT 1 probe only',market_db:'Market database SELECT 1 probe only',disk:'Host filesystem free space',memory:'Host memory availability',load:'Host one-minute load, not CPU utilization'};
function guardianIncidentEvidence(item){
 const evidence=item.evidence_state==='observed'&&item.evidence&&Object.entries(item.evidence).length?
  Object.entries(item.evidence).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · '):'Unavailable or not recorded';
 return node('p','Last incident probe evidence: '+evidence+' · '+(guardianProbeScope[item.check_id]||'Observed probe')+' · Root cause not established');
}
// Resource samples are exact five-minute Guardian buckets, not uptime
// samples. These bounds follow the existing owner endpoint (220 resource
// rows, 7 reports) and Guardian probe evidence contract.
const guardianHistoryStates=['healthy','warning','critical','unavailable'];
const guardianDailyMaxSamples=8*288; // 8 registered checks × 288 IST-day 5-minute slots
function guardianHistoryDay(value){
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
 const t=Date.parse(value+'T00:00:00Z');
 return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===value;
}
function guardianHistoryBucket(value){
 if(typeof value!=='string')return null;
 const m=/^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.0{1,6})?(Z|[+-]\d{2}:\d{2})$/.exec(value);
 if(!m||!guardianHistoryDay(m[1])||Number(m[2])>23||Number(m[3])>59||Number(m[4])>59)return null;
 const t=Date.parse(value);
 return Number.isSafeInteger(t)&&t%300000===0?t:null;
}
function guardianHistoryRows(samples,kind,key,maximum){
 if(!Array.isArray(samples)||samples.length>220||samples.some(r=>!r||!['disk','memory','load'].includes(r.check_id)))return null;
 let previous=null;const rows=[];
 for(const r of samples){
  if(r.check_id!==kind)continue;
  const t=guardianHistoryBucket(r.bucket),e=r.evidence;
  if(t===null||(previous!==null&&t<=previous)||!guardianHistoryStates.includes(r.state)||
     r.evidence_state!=='observed'||!e||typeof e!=='object'||Array.isArray(e))return null;
  previous=t;
  // An unavailable measurement is a gap; it is never a zero or a
  // substitute resource value. Contradictory numeric evidence abstains.
  if(!Object.hasOwn(e,key))continue;
  const value=e[key];
  if(r.state==='unavailable'||typeof value!=='number'||!Number.isFinite(value)||value<0||
     value>(maximum===null?1e18:maximum))return null;
  rows.push({t,value});
 }
 return rows;
}
function guardianHistoryReportText(r,duplicate){
 const day=guardianHistoryDay(r?.report_day)?r.report_day:null;
 const e=r?.evidence,s=e?.samples;
 if(!day||duplicate||r.evidence_state!=='observed'||e?.scope!=='observed_5_minute_buckets_not_uptime'||
    !s||typeof s!=='object'||Array.isArray(s)||typeof r.delivered!=='boolean')
  return (day||'Report day unavailable')+' · Evidence unavailable · Delivery status unavailable';
 const counts=Object.entries(s);
 const total=counts.reduce((n,[,v])=>n+(Number.isSafeInteger(v)&&v>=0?v:0),0);
 if(!counts.length||counts.some(([k,v])=>!guardianHistoryStates.includes(k)||!Number.isSafeInteger(v)||v<0)||
    total<1||total>guardianDailyMaxSamples)
  return day+' · Evidence unavailable · Delivery status unavailable';
 return day+' · '+counts.map(([k,v])=>k+' '+v).join(' · ')+
  ' · '+total+' observed check-buckets; not uptime · '+(r.delivered?'Delivered':'Pending delivery');
}
function renderGuardianHistory(samples,reports){
 const host=$('guardianHistory');host.replaceChildren();$('guardianReports').replaceChildren();
 const configs=[['disk','free_pct','Storage free (%)',100],['memory','available_pct','Available RAM (%)',100],['load','load_1m','System load (1 min)',null]];
 for(const [kind,key,label,maximum] of configs){
  const rows=guardianHistoryRows(samples,kind,key,maximum);
  const panel=node('article','');panel.append(node('strong',label));
  if(rows===null){panel.append(node('p','Resource evidence unavailable'));host.append(panel);continue;}
  if(!rows.length){panel.append(node('p','No measured samples'));host.append(panel);continue;}
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 320 90');svg.setAttribute('width','100%');svg.setAttribute('role','img');svg.setAttribute('aria-label',label+' observed samples');
  const t0=rows[0].t,end=rows.at(-1).t,scale=maximum??Math.max(1,...rows.map(r=>r.value));
  let segment=[],last=null;
  const flush=()=>{if(!segment.length)return;const line=document.createElementNS(svg.namespaceURI,'polyline');line.setAttribute('points',segment.join(' '));line.setAttribute('stroke','currentColor');line.setAttribute('stroke-width','2');line.setAttribute('fill','none');svg.append(line);segment=[];};
  for(const r of rows){const t=r.t,v=r.value;if(last!==null&&t-last!==300000)flush();
   const x=8+304*(t-t0)/Math.max(300000,end-t0),y=82-74*(v/scale);segment.push(x+','+y);
   const dot=document.createElementNS(svg.namespaceURI,'circle');dot.setAttribute('cx',x);dot.setAttribute('cy',y);dot.setAttribute('r','2');dot.setAttribute('fill','currentColor');svg.append(dot);last=t;}
  flush();panel.append(svg,node('p',rows.length+' observed buckets · Latest '+rows.at(-1).value+' · gaps not interpolated'));host.append(panel);
 }
 if(!Array.isArray(reports)||reports.length>7){
  $('guardianReports').append(node('p','Daily report evidence unavailable.'));
 }else if(!reports.length){
  $('guardianReports').append(node('p','No previous-day report recorded.'));
 }else{
  const days=new Map();
  for(const r of reports)if(guardianHistoryDay(r?.report_day))days.set(r.report_day,(days.get(r.report_day)||0)+1);
  for(const r of reports)$('guardianReports').append(node('article',guardianHistoryReportText(r,days.get(r?.report_day)>1)));
 }
}
function renderGuardianDomains(workers){
 const host=$('guardianDomains');host.replaceChildren();
 const labels={reconciliation:'Reconciliation / Paper recovery loop',stored_research:'Stored-market research monitor',stress_observer:'Stress observer thread',chart_workers:'Chart worker registry',paper_warmup:'Paper warm-up configuration'};
 const keys=['state','phase','cycle_age_seconds','last_outcome','failures','last_cycle_age_seconds','completed_sweeps','retained','deferred','checked','failed','sessions','worker_alive','connecting','receiving','receiving_receipt_fresh','receiving_receipt_stale','receiving_receipt_unavailable','stopping','stopped','inactive','revoked','unavailable'];
 for(const [name,label] of Object.entries(labels)){
  const snapshot=workers?.[name]||{state:'not_configured'},panel=node('article','');panel.append(node('strong',label));
  panel.append(node('p',keys.filter(k=>snapshot[k]!==undefined&&snapshot[k]!==null).map(k=>k.replaceAll('_',' ')+': '+snapshot[k]).join(' · ')));
  if(name==='chart_workers')panel.append(node('p','Receiving receipt quality: local process receipt age ≤2 seconds; not an exchange tick, market admission or readiness check.'));
  panel.append(node('p','This Desk process only; no provider, ledger, execution or 24-hour health claim.'));host.append(panel);
 }
}
async function refreshGuardian(){
 if($('admin').hidden||document.hidden)return;
 const gen=epoch,rev=++guardianRev;
 clearTimeout(guardianTimer);$('guardianRefresh').disabled=true;
 try{
  const r=await api('/api/admin/guardian');
  if(gen!==epoch||rev!==guardianRev||$('admin').hidden)return;
  $('guardianStatus').textContent='Observer: '+r.supervisor_state.replaceAll('_',' ')+' · '+r.pending_delivery+' pending incident deliveries · no trade recovery authority';
  if(r.heartbeat)$('guardianStatus').textContent+=' · Local heartbeat: '+r.heartbeat.state+(r.heartbeat.age_seconds===undefined?'':' ('+r.heartbeat.age_seconds+'s old)');
  renderGuardianHistory(r.resource_samples||[],r.daily_reports||[]);renderGuardianDomains(r.domain_workers);
  $('guardianChecks').replaceChildren();$('guardianIncidents').replaceChildren();
  function control(label,path,payload){
   const btn=node('button',label);btn.type='button';btn.onclick=async()=>{
    if(gen!==epoch||rev!==guardianRev||$('admin').hidden)return;
    btn.disabled=true;
    try{await api('/api/admin/guardian/'+path,payload());if(gen===epoch)await refreshGuardian();}
    catch(e){if(gen===epoch&&rev===guardianRev)$('guardianStatus').textContent='Change failed: '+e.message;}
    finally{btn.disabled=false;}
   };
   return btn;
  }
  $('guardianPlaybooks').replaceChildren();
  for(const rule of r.playbooks||[]){
   const article=node('article','');const name=rule.playbook.replaceAll('_',' ');
   article.append(node('strong',name),node('p',(rule.enabled?'Enabled':'Disabled')+
    (({guardian_watchdog:' · isolated Guardian watchdog only',
       guardian_notice_journal:' · one retry of the private incident notice journal only',
       public_math_cache:' · manual recovery of idle public research math cache only',
       guardian_paper_checkpoint:' · optional owner-only guarded recovery from expired Paper checkpoint (choose in Paper page)',
       guardian_gap_repair_operator:' · explicit server operator one-shot current-day Upstox gaps; capture opt-in and storage guard required',
       guardian_bounded_chart:' · optional owner-only one reconnect of failed bounded chart before its original expiry'})[rule.runtime]||
       ' · no production action is registered')));
   article.append(control((rule.enabled?'Disable ':'Enable ')+name,'playbook-policy',()=>({playbook:rule.playbook,enabled:!rule.enabled})));
   if(rule.runtime==='public_math_cache'&&rule.enabled)article.append(control('Invalidate idle public math cache','invalidate-public-cache',()=>({})));
   $('guardianPlaybooks').append(article);
  }
  $('guardianActions').replaceChildren();
  for(const event of r.action_history||[]){
   $('guardianActions').append(node('article',event.created_at+' · '+event.actor+' · '+event.action+' · '+
     (event.playbook||event.incident_id)+(event.assignee?' · assigned to '+event.assignee:'')));
  }
  if(!(r.action_history||[]).length)$('guardianActions').append(node('p','No recorded admin actions.'));
  if(r.prepared_math)$('guardianChecks').append(preparedMathDiagnostics(r.prepared_math,node));
  for(const check of r.checks){
   const a=node('article','');a.append(node('strong',check.check_id.replaceAll('_',' ')),
    node('p',(check.stale?'Stale sample · ':'')+check.state+' · '+check.age_seconds+' seconds old'),
    node('p',guardianProbeScope[check.check_id]||'Observed probe'),
    node('p',Object.entries(check.evidence).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · ')));
   $('guardianChecks').append(a);
  }
  if(!r.checks.length)$('guardianChecks').append(node('p','No observer samples recorded. Start the independent Guardian process.'));
  for(const item of r.incidents){
   const a=node('article','');a.append(node('strong',item.check_id.replaceAll('_',' ')+' · '+item.severity),
    node('p',(item.resolved_at?'Recovered (probe only) '+item.resolved_at:'Open')+' · '+item.occurrences+' samples · First seen '+item.first_seen+' · Last seen '+item.last_seen),
    guardianIncidentEvidence(item),
    node('p',item.acknowledged_at?'Acknowledged '+item.acknowledged_at:'Awaiting acknowledgement'),
    node('p',item.assigned_username?'Assigned to '+item.assigned_username:'Unassigned'),
    node('p',item.workflow_resolved_at?'Admin workflow closed '+item.workflow_resolved_at:'Admin workflow open'));
   if(!item.workflow_resolved_at){
    const label=node('label','Assign to active username ');
    const input=node('input','');input.type='text';input.maxLength=32;input.value=item.assigned_username||'';label.append(input);
    a.append(label,control('Assign incident','assign',()=>({incident_id:item.incident_id,username:input.value.trim()})));
    if(item.assigned_username)a.append(control('Remove assignment','assign',()=>({incident_id:item.incident_id,username:null})));
    a.append(control('Close admin workflow','resolve',()=>({incident_id:item.incident_id})));
   }
   if(!item.acknowledged_at){const btn=node('button','Acknowledge incident');btn.type='button';btn.onclick=async()=>{
    if(gen!==epoch||$('admin').hidden)return;btn.disabled=true;
    try{await api('/api/admin/guardian/acknowledge',{incident_id:item.incident_id});if(gen===epoch)await refreshGuardian();}
    catch(e){if(gen===epoch)$('guardianStatus').textContent=e.message;}
    finally{btn.disabled=false;}
   };a.append(btn);}
   $('guardianIncidents').append(a);
  }
  if(!r.incidents.length)$('guardianIncidents').append(node('p','No recorded incidents.'));
 }catch(e){if(gen===epoch&&rev===guardianRev){for(const id of ['guardianChecks','guardianDomains','guardianIncidents','guardianHistory','guardianReports','guardianPlaybooks','guardianActions'])$(id).replaceChildren();$('guardianStatus').textContent='Observation unavailable: '+e.message;}}
 finally{if(gen===epoch&&rev===guardianRev){$('guardianRefresh').disabled=false;scheduleGuardian();}}
}
$('guardianRefresh').onclick=refreshGuardian;
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearTimeout(guardianTimer);else if(!$('admin').hidden)refreshGuardian();});
async function marketStatus(){
 const gen=epoch;$('marketStatus').textContent='Checking stored data…';
 try{const r=await api('/api/admin/data-center');if(gen!==epoch)return;
 $('marketStatus').replaceChildren(node('p','Registered instruments: '+r.registered_instruments+' · With daily history: '+r.history_instruments),
 node('p','Stored observations: '+r.observations+' · Date range: '+(r.first_day||'Unavailable')+' to '+(r.last_day||'Unavailable')),
 node('p','Instruments on last stored day: '+r.instruments_on_last_day+' · Latest fetch: '+(r.latest_fetch||'Unavailable')),
 node('p',r.note+' · Not live'));
 for(const b of r.batches)$('marketStatus').append(node('article',b.kind+' · '+b.instrument_count+' instruments · '+b.observation_count+' observations · '+b.created_at));
 }catch(e){if(gen===epoch)$('marketStatus').textContent='Data center unavailable: '+e.message;}
}
let marketReferenceRev=0;
async function marketReferenceStatus(){
 const gen=epoch,rev=++marketReferenceRev,host=$('marketReferenceStatus');
 if($('admin').hidden)return;
 refreshSchedulerControls();
 host.textContent='Checking reference archives…';
 try{
  const r=await api('/api/admin/data-center/reference');
  if(gen!==epoch||rev!==marketReferenceRev||$('admin').hidden)return;
  host.replaceChildren();marketOverview(host,r);
 }catch(e){if(gen===epoch&&rev===marketReferenceRev&&!$('admin').hidden)host.textContent='Reference coverage unavailable: '+e.message;}
}
$('marketRefresh').onclick=()=>{marketStatus();marketReferenceStatus();};
""" + NOTICE_LINE_JS + r"""
let notificationRevision=0,notificationTimer=null,notificationCursor=null,notificationBusy=false,notificationHistory=false,notificationWriting=false;
function clearNotifications(){
 notificationRevision++;clearTimeout(notificationTimer);notificationTimer=null;notificationCursor=null;notificationBusy=false;notificationHistory=false;notificationWriting=false;
 $('notificationItems').replaceChildren();$('notificationStatus').textContent='';$('notificationBadge').textContent='0';$('notificationOlder').hidden=true;$('notificationRefresh').disabled=false;
}
function scheduleNotifications(){
 clearTimeout(notificationTimer);
 if(!$('workspace').hidden&&!document.hidden)notificationTimer=setTimeout(()=>loadNotifications(false,notificationHistory),15000);
}
async function openNotificationRun(item,gen){
 if(gen!==epoch||$('workspace').hidden||!item.run_id)return;
 $('tradingMode').value=item.execution_mode;await refreshTradingRuns();
 if(gen!==epoch)return;
 const row=Array.from($('tradingRuns').children).find(r=>r.dataset.runId===item.run_id);
 if(row){row.scrollIntoView({block:'center'});row.focus({preventScroll:true});}
 else $('notificationStatus').textContent='Run no longer available in the authorized Trading view';
}
function renderNotification(item,gen){
 const row=node('article','');row.dataset.notificationId=item.event_id;
 row.append(node('strong',item.message),node('p',notificationSummary(item,new Date(item.recorded_at).toLocaleString())));
 const mark=node('button',item.read_at?'Mark unread':'Mark read');mark.type='button';
 mark.onclick=async()=>{if(gen!==epoch||notificationWriting)return;
  // Invalidate any list response already in flight before committing a change.
  notificationRevision++;notificationBusy=false;notificationWriting=true;clearTimeout(notificationTimer);
  for(const button of $('notificationItems').querySelectorAll('button'))button.disabled=true;
  mark.disabled=true;
  try{
   await api('/api/workspace/notifications/mark',{event_id:item.event_id,read:!item.read_at});
   if(gen===epoch){notificationWriting=false;await loadNotifications();}
  }catch(e){if(gen===epoch){$('notificationStatus').textContent=e.message;notificationWriting=false;notificationBusy=false;$('notificationRefresh').disabled=false;$('notificationOlder').disabled=false;scheduleNotifications();}}
  finally{if(gen===epoch)for(const button of $('notificationItems').querySelectorAll('button'))button.disabled=false;}
 };row.append(mark);
 if(item.run_id){const link=node('button','View related run');link.type='button';link.onclick=()=>openNotificationRun(item,gen);row.append(link);}
 else if(item.category==='order'){const link=node('a','Broker reports');link.href='#deskReports';row.append(link);}
 else if(item.category==='system'){const link=node('a','Reliability Centre');link.href='#guardianPanel';row.append(link);}
 else if(item.category==='market'){const link=node('a','Market chart diagnostics');link.href='#deskCharts';row.append(link);}
 if(deskOwner)attachGuardianNoticeDetail(row,item,node,api,()=>gen===epoch&&deskOwner&&!$('workspace').hidden);
 return row;
}
async function loadNotifications(append=false,badgeOnly=false){
 if($('workspace').hidden||document.hidden||notificationBusy||notificationWriting||(append&&!notificationCursor))return;
 const gen=epoch,rev=++notificationRevision,before=append?notificationCursor:null;
 notificationBusy=true;clearTimeout(notificationTimer);$('notificationRefresh').disabled=true;$('notificationOlder').disabled=true;
 try{
  const result=await api('/api/workspace/notifications/list',{before});
  if(gen!==epoch||rev!==notificationRevision)return;
  if(!Array.isArray(result.items)||!Number.isSafeInteger(result.unread)||result.unread<0)throw Error('Invalid notification response');
  $('notificationBadge').textContent=String(result.unread);
  if(!append)gbPopupSetNotices(result.items,gen);
  if(!badgeOnly){
   if(!append){$('notificationItems').replaceChildren();notificationHistory=false;}
   else notificationHistory=true;
   for(const item of result.items)$('notificationItems').append(renderNotification(item,gen));
   notificationCursor=result.next;$('notificationOlder').hidden=!notificationCursor;
   $('notificationStatus').textContent=result.unread+' unread · '+$('notificationItems').children.length+' shown';
   if(!result.items.length&&!append)$('notificationStatus').textContent='No recorded notifications';
  }
 }catch(e){if(gen===epoch&&rev===notificationRevision){$('notificationBadge').textContent='—';$('notificationStatus').textContent=e.message;}}
 finally{if(gen===epoch&&rev===notificationRevision){notificationBusy=false;$('notificationRefresh').disabled=false;$('notificationOlder').disabled=false;scheduleNotifications();}}
}

const NOTICE_CATS=['strategy','order','system','market'];
function hhmm(min){return String(Math.floor(min/60)).padStart(2,'0')+':'+String(min%60).padStart(2,'0');}
function minutes(v){const m=/^([0-9]{2}):([0-9]{2})$/.exec(v||'');return m?Number(m[1])*60+Number(m[2]):null;}
async function loadNoticePrefs(){
 if($('workspace').hidden)return;const gen=epoch;
 try{
  const p=await api('/api/workspace/notifications/preferences');if(gen!==epoch)return;
  const host=$('noticeCategories');host.replaceChildren();
  for(const row of p.categories){
   const label=node('label',row.category+' ');const box=document.createElement('input');box.type='checkbox';box.checked=row.enabled;
   box.onchange=async()=>{box.disabled=true;try{await api('/api/workspace/notifications/preferences/save',{category:row.category,enabled:box.checked});$('noticePrefStatus').textContent='Saved '+row.category;}catch(e){box.checked=!box.checked;$('noticePrefStatus').textContent=e.message;}finally{box.disabled=false;}};
   label.append(box);host.append(label);
  }
  host.append(node('p','Critical notices are always delivered. Android background: '+p.channels.android_background.replaceAll('_',' ')+' · external channels: '+p.channels.external.replaceAll('_',' ')+'.'));
  gbPopupQuiet=p.quiet_hours;gbPopupRenderAlert();
  $('quietStart').value=p.quiet_hours?hhmm(p.quiet_hours.start_minute):'';$('quietEnd').value=p.quiet_hours?hhmm(p.quiet_hours.end_minute):'';
  const a=await api('/api/announcements');if(gen!==epoch)return;
  $('announcementItems').replaceChildren();
  for(const item of a.items){const row=node('article','');row.append(node('strong',item.severity.toUpperCase()+' · '+item.message),node('p',new Date(item.created_at).toLocaleString()+(item.expires_at?' · until '+new Date(item.expires_at).toLocaleString():'')));
   if(deskOwner){const b=node('button','Withdraw');b.type='button';b.onclick=async()=>{b.disabled=true;try{await api('/api/admin/announcements/withdraw',{announcement_id:item.id});await loadNoticePrefs();}catch(e){$('noticePrefStatus').textContent=e.message;b.disabled=false;}};row.append(b);}
   $('announcementItems').append(row);}
  if(!a.items.length)$('announcementItems').append(node('p','No active announcements.'));
  $('announceForm').hidden=!deskOwner;
  const s=await api('/api/workspace/stress/policies');if(gen!==epoch)return;
  $('stressPolicies').replaceChildren();
  for(const acct of s.items){
   const row=node('article','');row.append(node('strong','Account '+acct.id.slice(0,8)));
   const mode=document.createElement('select');for(const [v,t] of [['alert_only','Alert only (default)'],['block_new_orders','Hold entry review when critical or unavailable']]){const o=document.createElement('option');o.value=v;o.textContent=t;o.selected=acct.mode===v;mode.append(o);}
   const auth=document.createElement('input');auth.type='checkbox';auth.checked=acct.authorized;const al=node('label','Operator authorization ');al.append(auth);
   const save=node('button','Save policy');save.type='button';
   save.onclick=async()=>{save.disabled=true;try{await api('/api/workspace/stress/policies/save',{id:acct.id,mode:mode.value,authorized:auth.checked});$('noticePrefStatus').textContent='Policy saved';}catch(e){$('noticePrefStatus').textContent=e.message;}finally{save.disabled=false;}};
   row.append(mode,al,save);$('stressPolicies').append(row);
  }
  if(!s.items.length)$('stressPolicies').append(node('p','No broker accounts assigned.'));
 }catch(e){if(gen===epoch)$('noticePrefStatus').textContent='Preferences unavailable: '+e.message;}
}
$('noticePrefs').addEventListener('toggle',()=>{if($('noticePrefs').open)loadNoticePrefs();});
$('quietSave').onclick=async()=>{const s=minutes($('quietStart').value),e=minutes($('quietEnd').value);
 if(s===null||e===null||s===e){$('noticePrefStatus').textContent='Enter two different times.';return;}
 try{const r=await api('/api/workspace/notifications/quiet-hours/save',{start_minute:s,end_minute:e});gbPopupQuiet=r.quiet_hours;gbPopupRenderAlert();$('noticePrefStatus').textContent='Quiet hours saved (IST); critical notices still arrive.';}catch(x){$('noticePrefStatus').textContent=x.message;}};
$('quietClear').onclick=async()=>{try{const r=await api('/api/workspace/notifications/quiet-hours/save',{start_minute:null,end_minute:null});gbPopupQuiet=r.quiet_hours;gbPopupRenderAlert();$('quietStart').value='';$('quietEnd').value='';$('noticePrefStatus').textContent='Quiet hours cleared.';}catch(x){$('noticePrefStatus').textContent=x.message;}};
$('announceForm').onsubmit=async ev=>{ev.preventDefault();const f=new FormData($('announceForm')),h=f.get('hours');
 try{await api('/api/admin/announcements/create',{message:String(f.get('message')),severity:String(f.get('severity')),expires_hours:h===''?null:Number(h)});$('announceForm').reset();await loadNoticePrefs();}catch(x){$('noticePrefStatus').textContent=x.message;}};
$('notificationRefresh').onclick=()=>loadNotifications();
$('notificationOlder').onclick=()=>loadNotifications(true);
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearTimeout(notificationTimer);else if(!$('workspace').hidden)loadNotifications(false,notificationHistory);});
async function refresh(){
 clear();const gen=epoch;let me;try{me=await api('/api/auth/me');if(gen!==epoch)return;}catch(e){if(e.message!=='authentication_required')msg(e.message);return;}
 $('auth').hidden=true;$('workspace').hidden=false;$('principal').textContent=me.username+' · '+me.role;
 deskOwner=me.role==='owner';$('deskAdminOpen').hidden=!deskOwner;$('chartStressBundle').hidden=!deskOwner;$('chartGuardianReconnect').hidden=!deskOwner;$('chartGuardianReconnectStatus').textContent='';$('chartStressBundleStatus').textContent='';
 loadNotifications();refreshProfileSharing();gbPopupLoadSettings();
 // Independent authorized reads warm concurrently; never start a run or broker action speculatively.
 const historyRead=api('/api/workspace/history').then(value=>({value}),error=>({error}));
 try{const r=await api('/api/workspace/imports');if(gen!==epoch)return;$('imports').replaceChildren();for(const i of r.items)$('imports').append(node('article',i.holdings+' holdings · '+i.watchlists+' watchlists · '+i.created_at));if(!r.items.length)$('imports').textContent='No imported snapshots';}catch(e){msg(e.message);}
 try{const loaded=await historyRead;if(gen!==epoch)return;if(loaded.error)throw loaded.error;const r=loaded.value;$('history').replaceChildren();for(const i of r.items){const row=node('article',i.category+' · '+i.reconciliation.state+' · '+i.created_at);const btn=node('button','View archived records');const detail=node('pre','');btn.onclick=async()=>{btn.disabled=true;try{const d=await api('/api/workspace/history/snapshot?source_id='+encodeURIComponent(i.source_id)+'&category='+encodeURIComponent(i.category));if(gen===epoch)detail.textContent=JSON.stringify(d.records,null,2);}catch(e){msg(e.message);}finally{btn.disabled=false;}};row.append(btn,detail);$('history').append(row);}if(!r.items.length)$('history').textContent='No imported history';}catch(e){msg(e.message);}
 if(gen!==epoch)return;try{await operational();if(gen===epoch)connectSaved(connectItems).catch(e=>{if(gen===epoch)msg(e.message);});}catch(e){msg(e.message);}
 if(gen===epoch)await intentJournal();
 if(gen===epoch)await refreshTradingRuns();
}
function closeDeskAdmin(focusSettings){
 $('admin').hidden=true;$('deskAdminOpen').setAttribute('aria-expanded','false');
 clearTimeout(guardianTimer);guardianTimer=null;
 if(focusSettings&&deskOwner&&$('deskSettings').open&&!$('workspace').hidden){
  $('deskAdminOpen').focus({preventScroll:true});
  $('deskAdminOpen').scrollIntoView({block:'nearest'});
 }
}
$('deskAdminClose').onclick=()=>closeDeskAdmin(true);
$('deskSettings').addEventListener('toggle',()=>{if(!$('deskSettings').open)closeDeskAdmin(false);});
$('deskAdminOpen').onclick=async()=>{
 if(!deskOwner||$('workspace').hidden||!$('deskSettings').open)return;
 if(!$('admin').hidden){closeDeskAdmin(false);return;}
 const gen=epoch,active=()=>gen===epoch&&deskOwner&&!$('admin').hidden;
 $('admin').hidden=false;$('deskAdminOpen').setAttribute('aria-expanded','true');
 $('deskAdminClose').focus({preventScroll:true});$('admin').scrollIntoView({block:'start'});
 refreshGuardian();
 await centralSharing();if(!active())return;
 try{await users();}catch(e){if(active())msg(e.message);}
 if(active())await marketStatus();
 if(active())await marketReferenceStatus();
};
function form(id,path,done){$(id).onsubmit=async e=>{e.preventDefault();const btn=$(id).querySelector('button');btn.disabled=true;try{const gen=epoch;const r=await api(path,Object.fromEntries(new FormData($(id))));if(gen!==epoch)return;$(id).reset();await done(r);}catch(e){msg(e.message);}finally{btn.disabled=false;}};}
form('login','/api/auth/login',async()=>{msg('Signed in');await refresh();});
form('signup','/api/auth/signup',async()=>msg('Registered. Sign in with your password.'));
form('invite','/api/admin/invites',async r=>{$('inviteResult').textContent=r.invite;msg('Invitation generated. Share privately with intended trader.');});
$('brokerToken').onsubmit=async e=>{e.preventDefault();invalidateConnections();clearGroww();const gen=epoch;const b=Object.fromEntries(new FormData($('brokerToken')));$('brokerToken').elements.access_token.value='';const btn=$('brokerToken').querySelector('button');btn.disabled=true;try{await api('/api/workspace/brokers/token',b);if(gen!==epoch)return;await operational();msg('Token encrypted; connection not verified');}catch(e){msg(e.message);}finally{b.access_token='';btn.disabled=false;}};
$('brokerProfile').onsubmit=async e=>{
 e.preventDefault();invalidateConnections();clearGroww();stopKotakUI();
 const gen=epoch,f=$('brokerProfile'),btn=f.querySelector('button'),b=Object.fromEntries(new FormData(f));
 b.auto_connect=$('profileConsent').checked;f.reset();profileFields();btn.disabled=true;
 try{await api('/api/workspace/brokers/profile',b);if(gen!==epoch)return;await operational();if(gen!==epoch)return;msg('Automatic login profile encrypted');await connectSaved(connectItems);}
 catch(e){if(gen===epoch)msg(e.message);}finally{b.access_token=b.totp_secret=b.mpin=b.mobile='';btn.disabled=false;}
};
function renderKotak(r){
  renderBrokerPortfolio('kotak',r,$('kotakSelect').value);
  $('kotakResult').replaceChildren(node('p',(r.complete?'All five reports received':'Partial fetch')+' · '+r.observed_at+' · Not live; account identity not independently verified.'));
  if(r.session_renewed===true)$('kotakResult').append(node('p','Saved read-only session renewed · local reuse limit unchanged.'));
  if(r.reconciliation){
   const d=r.reconciliation, section=node('article','ORDER & POSITION CONSISTENCY · '+d.state.replaceAll('_',' '));
   section.append(node('p',d.orders_checked+' orders · '+d.trade_rows+' trade rows · '+d.cash_positions_checked+' cash positions compared · '+d.unresolved_orders+' unresolved orders'));
   if(d.missing_reports.length)section.append(node('p','Missing: '+d.missing_reports.join(', ')));
   for(const [k,v] of Object.entries(d.issue_counts))section.append(node('p',k.replaceAll('_',' ')+': '+v));
   section.append(node('p','Not a full reconciliation. Live orders disabled.'));
   $('kotakResult').append(section);
  }
  if(r.market_quotes){
   const q=r.market_quotes, section=node('article','KOTAK INDEX QUOTES · REST snapshot');
   if(!q.ok)section.append(node('p','Unavailable · '+q.error));
   else{
    section.append(node('p','Received '+q.received_at+' · Not streaming or execution eligible'));
    for(const item of q.items)section.append(node('p',item.index+' · '+item.ltp+' · '+item.freshness.replaceAll('_',' ')+' · Broker timestamp '+(item.broker_time||'unknown')));
    if(q.missing.length)section.append(node('p','Missing: '+q.missing.join(', ')));
   }
   $('kotakResult').append(section);
  }
  for(const kind of ['holdings','limits','positions','orders','trades']){
   const item=r.reports[kind], section=node('article',kind.toUpperCase());
   if(!item?.ok)section.append(node('p','Unavailable · '+(item?.error||'not requested')));
   else if(kind==='limits'){for(const key of ['Net','MarginUsed','CollateralValue'])section.append(node('p',key+': '+(item.data[key]??'Unavailable')));}
   else{section.append(node('p',item.count+' records'+(item.truncated?' · Showing first 200':'')));
    for(const row of item.data){
     const fields=kind==='holdings'?['symbol','segment','quantity','average_price','market_value']:kind==='positions'?['symbol','segment','product','quantity']:kind==='orders'?['order_id','symbol','quantity','status']:['order_id','symbol','quantity','filled_quantity'];
     section.append(node('p',fields.map(k=>k.replaceAll('_',' ')+': '+row[k]).join(' · ')));
    }
   }
   $('kotakResult').append(section);
  }

}
function kotakError(e,gen){
 if(gen!==epoch)return;
 clearBrokerPortfolio('kotak');stopKotakUI();
 if(e.message==='authentication_required'){clear();msg('Session expired; sign in again');}
 else $('kotakResult').textContent='Kotak fetch failed: '+e.message+' · Sign in to Kotak again if needed.';
}
async function refreshKotak(){
 if(!kotakId||kotakBusy||document.hidden)return;
 const gen=epoch,id=kotakId,rev=++kotakRevision;kotakBusy=true;clearTimeout(kotakTimer);
 clearBrokerPortfolio('kotak');
 $('kotakRefresh').disabled=true;$('kotakStop').disabled=true;
 try{
  const r=await api('/api/workspace/kotak/refresh',{id});
  if(gen!==epoch||rev!==kotakRevision||id!==kotakId||$('kotakSelect').value!==id)return;
  if(r.account_id!==id)throw Error('Unexpected account report');
  renderKotak(r);
  if(!r.refresh_available)stopKotakUI();
  else if(!r.complete||(r.market_quotes&&(!r.market_quotes.ok||!r.market_quotes.complete)))$('kotakAuto').checked=false;
 }catch(e){if(rev===kotakRevision)kotakError(e,gen);}
 finally{kotakBusy=false;$('kotakRefresh').disabled=false;$('kotakStop').disabled=false;scheduleKotak();}
}
$('kotakRefresh').onclick=refreshKotak;
$('kotakAuto').onchange=scheduleKotak;
$('kotakStop').onclick=async()=>{
 if(!kotakId||kotakBusy)return;
 const gen=epoch,id=kotakId;kotakBusy=true;clearTimeout(kotakTimer);
 try{await api('/api/workspace/kotak/stop',{id});if(gen===epoch){stopKotakUI();clearKotakReport();$('kotakResult').replaceChildren(node('p','Refresh disconnected'));}}
 catch(e){kotakError(e,gen);}finally{kotakBusy=false;}
};
$('growwSelect').onchange=()=>{$('growwValuationExchange').value='';clearGroww();};
$('growwValuationExchange').onchange=clearGroww;
$('growwFetch').onsubmit=async e=>{
 e.preventDefault();const gen=epoch,id=$('growwSelect').value,btn=$('growwFetch').querySelector('button');
 clearGroww();const rev=growwRevision;btn.disabled=true;$('growwResult').textContent='Fetching read-only Groww reports…';
 try{
  const exchange=$('growwValuationExchange').value;
  const r=await api('/api/workspace/groww/snapshot',exchange?{id,valuation_exchange:exchange}:{id});
  if(gen!==epoch||rev!==growwRevision||$('growwSelect').value!==id)return;
  if(!renderBrokerPortfolio('groww',r,id))throw Error('Unexpected or unverified account report');
  $('growwResult').replaceChildren(node('p',(r.complete?'Requested reports received':'Partial reports')+' · '+r.observed_at+' · UCC matched; non-atomic; not execution eligible'));
  if(r.market_quotes){
   const q=r.market_quotes,section=node('article','GROWW INDEX QUOTES · REST snapshots');
   for(const i of q.items)section.append(node('p',i.symbol+' · '+i.ltp+' · '+i.freshness.replaceAll('_',' ')+' · '+(i.broker_time||'Unknown broker timestamp')));
   for(const [sym,error] of Object.entries(q.errors))section.append(node('p',sym+' · Unavailable: '+error));
   section.append(node('p','Not streaming or execution eligible'));
   $('growwResult').append(section);
  }
  for(const [kind,item] of Object.entries(r.reports)){
   const section=node('article',kind.replaceAll('_',' ').toUpperCase());
   if(!item.ok)section.append(node('p',item.applicable===false?'Segment not active':'Unavailable · '+item.error));
   else{
    if(item.complete===false)section.append(node('p','Broker query capped / incomplete'));
    if(Array.isArray(item.data)){
     section.append(node('p',item.count+' records'+(item.truncated?' · showing first 200':'')));
     for(const row of item.data)section.append(node('p',Object.entries(row).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · ')));
    }else section.append(node('pre',JSON.stringify(item.data,null,2)));
   }
   $('growwResult').append(section);
  }
 }catch(e){if(gen===epoch&&rev===growwRevision){
  if(e.message==='authentication_required'){clear();msg('Session expired; sign in again');}
  else $('growwResult').textContent='Groww fetch failed: '+e.message;
 }}finally{btn.disabled=false;}
};
$('kotakSelect').onchange=()=>{stopKotakUI();clearKotakReport();};
$('kotakFetch').onsubmit=async e=>{
 e.preventDefault();if(kotakBusy)return;
 const gen=epoch, f=$('kotakFetch'), btn=f.querySelector('button'),reuse=$('kotakReuse').checked;
 const body=Object.fromEntries(new FormData(f));f.elements.mpin.value='';f.elements.totp.value='';
 stopKotakUI();clearKotakReport();const rev=kotakRevision;kotakBusy=true;btn.disabled=true;$('kotakResult').textContent='Fetching read-only Kotak reports…';
 try{
  const r=await api('/api/workspace/kotak/'+(reuse?'start':'snapshot'),body);
  if(gen!==epoch||rev!==kotakRevision||$('kotakSelect').value!==body.id)return;
  if(r.account_id!==body.id)throw Error('Unexpected account report');
  renderKotak(r);
  if(r.refresh_available){kotakId=body.id;$('kotakControls').hidden=false;}
 }catch(e){if(rev===kotakRevision)kotakError(e,gen);}
 finally{body.mpin='';body.totp='';body.mobile='';kotakBusy=false;btn.disabled=false;}
};
$('routingMode').onchange=()=>{routingMode();clearPaperFeed();};
for(const id of ['routingPrimary','routingBackup','routingExecution'])$(id).onchange=clearPaperFeed;
$('routingForm').onsubmit=async e=>{
 e.preventDefault();const gen=epoch,btn=$('routingForm').querySelector('button');
 if(!confirm('Save these inactive routing preferences? No orders will be sent.'))return;
 const mode=$('routingMode').value;
 const body={data_mode:mode,data_account_id:mode==='own'?$('routingPrimary').value||null:null,
  backup_account_id:$('routingBackup').value||null,execution_account_id:$('routingExecution').value||null,revision:routingRevision};
 btn.disabled=true;
 try{await api('/api/workspace/routing',body);if(gen===epoch){await operational();msg('Routing preferences saved; live orders disabled');}}
 catch(e){if(gen===epoch)msg(e.message);}finally{btn.disabled=false;}
};
$('safetyForm').onsubmit=async e=>{
 e.preventDefault();const gen=epoch,f=$('safetyForm'),btn=f.querySelector('button'),b=Object.fromEntries(new FormData(f));
 b.max_quantity=Number(b.max_quantity);const risk=['max_account_gross','max_daily_loss','daily_cost_reserve','max_spread_bps'];
 if(risk.every(k=>!b[k]))risk.forEach(k=>delete b[k]);else if(risk.some(k=>!b[k])){msg('Enter all four Live risk limits or leave all blank');return;}
 btn.disabled=true;
 try{await api('/api/workspace/safety/limits',b);if(gen===epoch){f.reset();await operational();msg('Preview limits saved; live disabled');}}
 catch(e){if(gen===epoch)msg(e.message);}finally{btn.disabled=false;}
};
form('assignBroker','/api/admin/brokers/assign',async()=>{msg('Account assigned; not verified');await operational();});
$('next').onclick=async()=>{try{if(cursor)await users(cursor);}catch(e){msg(e.message);}};
for(const [id,path] of [['logout','logout'],['logoutAll','logout-all']])$(id).onclick=async()=>{try{epoch++;clearBrokerReport();resetInstrumentFlow();clearChart();$('workspace').hidden=true;$('admin').hidden=true;await api('/api/auth/'+path,{});clear();msg('Signed out');}catch(e){clear();msg('Sign out failed: '+e.message);}};
let chartGeneration=0,chartTimer=null,chartRenderer=null,chartRequest=null,chartWanted=false;
function cancelChartRead(){chartGeneration++;clearTimeout(chartTimer);chartTimer=null;if(chartRequest)chartRequest.abort();chartRequest=null;}
function clearChart(){deskHistoricalStress.clear(true);$('chartStressStatus').textContent='';$('chartStressBundleStatus').textContent='';$('chartStressBundle').hidden=!deskOwner;$('chartGuardianReconnect').hidden=!deskOwner;$('chartGuardianReconnectStatus').textContent='';chartWanted=false;cancelChartRead();chartRenderer?.dispose();chartRenderer=null;$('chartView').replaceChildren();$('chartStatus').textContent=$('chartAccount').options.length?'':'No configured Groww account';}
function chartAccounts(accounts){
 const prior=$('chartAccount').value;clearChart();$('chartAccount').replaceChildren();
 for(const a of accounts.filter(x=>x.provider==='groww'&&x.configured)){const o=node('option',a.account);o.value=a.id;$('chartAccount').append(o);}
 if(Array.from($('chartAccount').options).some(o=>o.value===prior))$('chartAccount').value=prior;
 $('chartForm').hidden=!$('chartAccount').options.length;
 $('chartStatus').textContent=$('chartForm').hidden?'No configured Groww account':'';
}
function drawChart(result){
 const data=result.chart;
 $('chartStatus').textContent='Chart: '+result.state+' · '+(result.mode==='market_window_observation'?'Market window · ':'Diagnostic · ')+(data?'Observed OHLC only; incomplete':'No recent observation');
 if(data&&data.gaps&&data.gaps.count)$('chartStatus').textContent+=' · '+data.gaps.count+' observation gap/reconnect marker(s); not verified missing trades';
 if(!chartRenderer){chartRenderer=new DeskCandleChart($('chartView'));chartRenderer.enableMinuteTimeframes(Number($('chartInterval').value));}
 chartRenderer.update(result);
 if(data&&result.interval_seconds!==60)$('chartStatus').textContent+=' · Existing '+result.interval_seconds/60+'m session; restart for local timeframe switching';
}
function chartFrameResult(frame,previous){
 if(!frame||typeof frame!=='object')throw Error('Invalid chart frame');
 const safeChart=c=>c&&c.execution_eligible===false&&Number.isSafeInteger(c.generation)&&c.generation>=1;
 if(frame.kind==='snapshot'){
  const r=frame.result;
  if(!r||r.execution_eligible!==false||!['connecting','receiving','stopping','stopped','failed','inactive'].includes(r.state))
   throw Error('Invalid chart snapshot');
  if(r.chart!==null&&(!safeChart(r.chart)||!Array.isArray(r.chart.closed)||r.chart.closed.length>2048||
    !Array.isArray(r.instrument)||r.instrument.length!==3||r.instrument.some(x=>typeof x!=='string'||!x)||
    ![60,300,900,3600].includes(r.interval_seconds)))throw Error('Invalid chart scope');
  if(previous?.chart&&r.chart&&(JSON.stringify(r.instrument)!==JSON.stringify(previous.instrument)||
    r.interval_seconds!==previous.interval_seconds||r.mode!==previous.mode||r.chart.generation<previous.chart.generation))throw Error('Chart identity changed');
  return r;
 }
 if(frame.kind==='current'&&previous?.chart&&safeChart(frame.chart)&&
    frame.chart.generation===previous.chart.generation&&!Object.hasOwn(frame.chart,'closed')){
  return {...previous,chart:{...frame.chart,closed:previous.chart.closed}};
 }
 throw Error('Chart stream interrupted');
}
async function readChart(gen=epoch,rev=chartGeneration,id=$('chartAccount').value){
 if(gen!==epoch||rev!==chartGeneration||!id||$('workspace').hidden||document.hidden||chartRequest)return;
 chartWanted=true;clearTimeout(chartTimer);
 const controller=new AbortController();chartRequest=controller;
 const current=()=>gen===epoch&&rev===chartGeneration&&chartRequest===controller&&!document.hidden&&!$('workspace').hidden&&id===$('chartAccount').value;
 const timeout=setTimeout(()=>controller.abort(),2500);
 let result=null,ended=false;
 try{
  const response=await fetch('/api/workspace/charts/groww/updates',{method:'POST',cache:'no-store',
   credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({id}),signal:controller.signal});
  if(!response.ok){const j=await response.json();throw Error(j.error||'Chart stream unavailable');}
  if(!response.body||!response.headers.get('content-type')?.includes('application/x-ndjson'))throw Error('Invalid chart stream');
  const reader=response.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true});
  let pending='';
  try{
   while(current()){
    const {value,done}=await reader.read();
    if(!current())return;
    if(done){pending+=decoder.decode();break;}
    pending+=decoder.decode(value,{stream:true});
    let split;
    while((split=pending.indexOf('\\n'))!==-1){
     const line=pending.slice(0,split);pending=pending.slice(split+1);
     if(line.length>1000000||ended)throw Error('Invalid chart frame');
     const frame=JSON.parse(line);
     if(frame.kind==='end'&&result){ended=true;}
     else{result=chartFrameResult(frame,result);drawChart(result);}
    }
    if(pending.length>1000000)throw Error('Chart frame too large');
   }
  }finally{try{await reader.cancel();}catch(_){}}
  if(!current())return;
  if(!ended||pending)throw Error('Incomplete chart stream');
  if(['connecting','receiving'].includes(result.state))chartTimer=setTimeout(()=>readChart(gen,rev,id),50);
  else chartWanted=false;
 }catch(e){
  if(current()){chartWanted=false;chartRenderer?.clearData();$('chartStressStatus').textContent='';$('chartStatus').textContent=controller.signal.aborted?'Chart stream timed out':e.message;}
 }finally{
  clearTimeout(timeout);if(chartRequest===controller)chartRequest=null;
 }
}
document.addEventListener('visibilitychange',()=>{
 if(!chartWanted)return;
 if(document.hidden){cancelChartRead();chartRenderer?.clearData();$('chartStressStatus').textContent='';$('chartStatus').textContent='Chart paused while hidden';}
 else readChart();
});
$('chartAccount').onchange=clearChart;
 $('chartInterval').onchange=()=>{if(chartRenderer)chartRenderer.setTimeframe(Number($('chartInterval').value));};
$('chartStressCheck').onclick=async()=>{
 const gen=epoch,rev=chartGeneration,id=$('chartAccount').value,btn=$('chartStressCheck');
 if(!id||$('workspace').hidden)return;
 btn.disabled=true;$('chartStressStatus').textContent='Checking current observed price…';
 try{
  const r=await api('/api/workspace/charts/stress',{id});
  if(gen!==epoch||rev!==chartGeneration||id!==$('chartAccount').value)return;
  $('chartStressStatus').textContent=r.state==='unavailable'?'Stress unavailable · '+(r.reason||'insufficient evidence'):
    r.state+' · '+r.direction+' · '+r.return_pct+'% / '+r.minutes+' minute bucket(s) · '+(r.instrument||[]).join(' ')+' · Warning '+r.warning_pct+'% / critical '+r.critical_pct+'%';
  $('chartStressStatus').textContent+=' · '+(r.observer_enabled?'Server observer enabled':'Server observer not enabled')+' · Alert only; incomplete coverage';
 }catch(e){if(gen===epoch&&rev===chartGeneration)$('chartStressStatus').textContent=e.message;}
 finally{btn.disabled=false;}
};
$('chartGuardianReconnect').onclick=async()=>{
 const gen=epoch,id=$('chartAccount').value,btn=$('chartGuardianReconnect');if(!id||!deskOwner||$('workspace').hidden)return;
 btn.disabled=true;
 try{
  const r=await api('/api/workspace/charts/guardian-reconnect',{id});if(gen!==epoch||!deskOwner||id!==$('chartAccount').value)return;
  if(!r.started||r.live_orders_enabled!==false||r.execution_eligible!==false)throw Error('Unexpected reconnect response');
  clearChart();$('chartGuardianReconnectStatus').textContent='Reconnect requested within original window · '+r.max_session_seconds+'s remaining'+
   (r.audit_state==='recorded'?' · Audit recorded':' · Audit outcome unavailable; do not repeat reconnect');readChart();
 }catch(e){if(gen===epoch&&deskOwner&&id===$('chartAccount').value)$('chartGuardianReconnectStatus').textContent=e.message;}
 finally{btn.disabled=false;}
};
$('chartStressBundle').onclick=async()=>{
 const gen=epoch,btn=$('chartStressBundle');if(!deskOwner||$('workspace').hidden)return;
 btn.disabled=true;$('chartStressBundleStatus').textContent='Checking existing chart observations and retained index minutes…';
 try{
  const r=await api('/api/workspace/charts/stress-bundle',{});if(gen!==epoch||!deskOwner)return;
  $('chartStressBundleStatus').textContent=retainedIndexStressText(r);
 }catch(e){if(gen===epoch&&deskOwner)$('chartStressBundleStatus').textContent=e.message;}
 finally{btn.disabled=false;}
};
$('chartRefresh').onclick=()=>{clearChart();readChart();};
$('chartStop').onclick=async()=>{clearChart();const gen=epoch,rev=chartGeneration,id=$('chartAccount').value;if(!id)return;
 try{const r=await api('/api/workspace/charts/groww/stop',{id});if(gen===epoch&&rev===chartGeneration)$('chartStatus').textContent=r.stopped?'Chart stopped':'Chart stopping; refresh to check';}
 catch(e){if(gen===epoch&&rev===chartGeneration)$('chartStatus').textContent=e.message;}
};
$('chartForm').onsubmit=async e=>{e.preventDefault();clearChart();const gen=epoch,rev=chartGeneration,id=$('chartAccount').value,btn=$('chartForm').querySelector('button');
 const market=$('chartDuration').value==='market';
 btn.disabled=true;$('chartStatus').textContent=market?'Starting market-window observation…':'Starting diagnostic…';
 try{await api(market?'/api/workspace/charts/groww/market-start':'/api/workspace/charts/groww/start',{id,exchange:$('chartExchange').value,segment:$('chartSegment').value,exchange_token:$('chartToken').value,interval_seconds:60});if(gen===epoch&&rev===chartGeneration)await readChart(gen,rev,id);}
 catch(e){if(gen===epoch&&rev===chartGeneration)$('chartStatus').textContent=e.message;}
 finally{btn.disabled=false;}
};
""" + INSTRUMENT_JS + research.JS + AI_JS + quick_nav.JS + market_inspector_view.JS + derivative_archive_view.JS + historical_stress_view.JS + RETAINED_INDEX_STRESS_JS + PREPARED_LATENCY_JS + """
const deskHistoricalStress=historicalStressForm("deskHistoricalStress",api,()=>!$('workspace').hidden?String(epoch):null);
refresh().catch(e=>msg(e.message));
"""

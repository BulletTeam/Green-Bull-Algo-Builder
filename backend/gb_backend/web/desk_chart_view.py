"""Self-hosted observed candle chart with opt-in, same-origin research reads."""
CHART_JS = r"""
// One validated minute layer for all existing desk chart consumers. Reviewed
// split-session anchors take precedence. Unknown sessions remain nominal;
// no absent candles, volume, or completeness are inferred.
const DESK_CHART_TIMEFRAMES=[60,180,300,900,1800,3600];
const DESK_DRAW_STYLES=Object.freeze({
 candlestick:'Candlestick',line:'Line',ohlc:'OHLC Bar',heikin_ashi:'Heikin-Ashi',
});
// Presentation-only chart colors. Default dark rendering and directional
// candle colors are unchanged; no source evidence depends on appearance.
const DESK_CHART_PALETTES=Object.freeze({
 dark:Object.freeze({bg:'#131722',text:'#a0a9bd',grid:'#2a2e39',edge:'#394052',cursor:'#8992a5',cursorBadge:'#394052',
  timeText:'#fff',closeLine:'#6aa9ff',sma20:'#e8bd68',sma50:'#72a8f8',drawing:'#e8bd68',entry:'#6aa9ff',
  partial:'#f5c542',exit:'#ef8a9a',builder:'#da9ff0',builderEdge:'#331a44',research:'#8dd9ff',linked:'#73b6ff',
  gpuBackground:Object.freeze([0.0745,.09,.1333,1])}),
 light:Object.freeze({bg:'#f8fafc',text:'#334155',grid:'#dce3eb',edge:'#94a3b8',cursor:'#64748b',cursorBadge:'#334155',
  timeText:'#334155',closeLine:'#0756a6',sma20:'#9a6700',sma50:'#1d4ed8',drawing:'#916400',entry:'#0756a6',
  partial:'#956500',exit:'#b42345',builder:'#7c3aed',builderEdge:'#4c1d95',research:'#0369a1',linked:'#1d4ed8',
  gpuBackground:Object.freeze([248/255,250/255,252/255,1])}),
});
const deskChartPalette=()=>DESK_CHART_PALETTES[(typeof document!=='undefined'&&document.documentElement?.dataset?.quantChartTheme==='light')?'light':'dark'];
// Drawings retain canonical price/UTC millisecond anchors; rendered bars never
// rewrite them into a different timeframe or manufacture missing observations.
const DESK_DRAWING_ANCHORS=Object.freeze({horizontal:1,vertical:1,trendline:2,range:2,rectangle:2,fibonacci:2,channel:3});
const DESK_FIB_RATIOS=[0,.236,.382,.5,.618,.786,1];
const deskDrawingAnchorValid=a=>!!a&&Object.keys(a).sort().join(',')==='price,time_ms'&&
 Number.isSafeInteger(a.time_ms)&&a.time_ms>=946684800000&&a.time_ms<=4102444800000&&
 typeof a.price==='number'&&Number.isFinite(a.price)&&a.price>0&&a.price<1e12;
function deskDrawingValid(d){
 if(!d||Object.keys(d).sort().join(',')!=='anchors,kind'||!Object.hasOwn(DESK_DRAWING_ANCHORS,d.kind)||
    !Array.isArray(d.anchors)||d.anchors.length!==DESK_DRAWING_ANCHORS[d.kind]||!d.anchors.every(deskDrawingAnchorValid))return false;
 const [a,b,c]=d.anchors;
 if(!b)return true;
 if(a.time_ms===b.time_ms||(['fibonacci','rectangle'].includes(d.kind)&&a.price===b.price))return false;
 if(c){const offset=c.price-(a.price+(b.price-a.price)/(b.time_ms-a.time_ms)*(c.time_ms-a.time_ms));if(!Number.isFinite(offset)||offset===0)return false;}
 return true;
}
function deskDrawingMath(d,bars){
 if(!deskDrawingValid(d)||!Array.isArray(bars))return null;
 const [a,b,c]=d.anchors;
 const observed=bars.filter(v=>Number.isFinite(v?.t)&&Number.isFinite(v?.l)&&Number.isFinite(v?.h)&&v.l<=v.h);
 const touches=(rows,level)=>rows.filter(v=>v.l<=level&&v.h>=level).length;
 if(d.kind==='horizontal')return {kind:d.kind,price:a.price,touches:touches(observed,a.price),observed:observed.length};
 if(d.kind==='vertical')return {kind:d.kind,time_ms:a.time_ms};
 const first=Math.min(a.time_ms,b.time_ms),last=Math.max(a.time_ms,b.time_ms),rows=observed.filter(v=>v.t>=first&&v.t<=last);
 const days=(b.time_ms-a.time_ms)/86400000,delta=b.price-a.price,slope=delta/(b.time_ms-a.time_ms);
 const low=Math.min(a.price,b.price),high=Math.max(a.price,b.price),p=t=>a.price+(t-a.time_ms)*slope;
 const base={kind:d.kind,first,last,days,delta,delta_pct:100*delta/a.price,slope_per_day:delta/days,ratio:b.price/a.price,observed:rows.length};
 if(d.kind==='trendline')return {...base,touches:rows.filter(v=>v.l<=p(v.t)&&v.h>=p(v.t)).length};
 if(['range','rectangle'].includes(d.kind))return {...base,low,high,overlap:rows.filter(v=>v.h>=low&&v.l<=high).length,inside:rows.filter(v=>v.l>=low&&v.h<=high).length};
 if(d.kind==='fibonacci')return {...base,levels:DESK_FIB_RATIOS.map(r=>{const value=b.price+(a.price-b.price)*r;return {ratio:r,price:value,touches:touches(rows,value)};})};
 const offset=c.price-p(c.time_ms),lo=t=>p(t)+Math.min(0,offset),hi=t=>p(t)+Math.max(0,offset);
 return {...base,offset,width:Math.abs(offset),inside:rows.filter(v=>v.l>=lo(v.t)&&v.h<=hi(v.t)).length,
  touches:rows.filter(v=>v.l<=p(v.t)&&v.h>=p(v.t)||v.l<=p(v.t)+offset&&v.h>=p(v.t)+offset).length};
}
const deskAdjacent=(prior,bar,step)=>prior&&
 (prior.periodEnd!=null?prior.periodEnd===bar.t:bar.t-prior.t===step)&&
 (!prior.sessionKey||!bar.sessionKey||prior.sessionKey===bar.sessionKey);
const DESK_CALENDAR_FRAMES=Object.freeze([['daily','1D'],['weekly','1W'],['monthly','1M']]);
const deskIsoDay=s=>{
 if(typeof s!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(s))return NaN;
 const t=Date.parse(s+'T00:00:00Z');
 return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===s?t:NaN;
};
const deskMonthOrdinal=t=>new Date(t).getUTCFullYear()*12+new Date(t).getUTCMonth();
const deskMonthTime=n=>Date.UTC(Math.floor(n/12),((n%12)+12)%12,1);
function deskStoredPeriodRows(rows,frame){
 if(!Array.isArray(rows)||rows.length>1000||!DESK_CALENDAR_FRAMES.some(([f])=>f===frame))return null;
 const today=deskIsoDay(new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date()));
 const out=[];let prev=-1;
 for(const b of rows){
  const t=deskIsoDay(b?.period_start),end=deskIsoDay(b?.period_end),day=deskIsoDay(b?.day);
  const exact=frame==='monthly'?deskMonthTime(deskMonthOrdinal(t)+1):t+(frame==='weekly'?DESK_WEEK_MS:DESK_DAY_MS);
  if(![t,end,day,today].every(Number.isFinite)||t<0||t<prev||end!==exact||end>today||day<t||day>=end||
     (frame==='monthly'&&t!==deskMonthTime(deskMonthOrdinal(t)))||(frame==='weekly'&&t!==deskWeekStart(t))||
     b.coverage_state!==(frame==='daily'?'complete_reviewed_minutes':'complete_reviewed_sessions'))return null;
  const decoded=deskDecodeBars([{...b,start_ms:t}],DESK_DAY_MS)?.[0];
  if(!decoded)return null;
  out.push({...decoded,periodEnd:end,periodStart:b.period_start,periodFinish:b.period_end});
  prev=end;
 }
 return out;
}
function deskHeikinAshiDrawing(raw,step){
 // Local picture only. Reset recursion at unobserved gaps or split sessions;
 // never overwrite stored/live evidence, infer a bar, or compute a trade.
 let before=null,prior=null;
 return raw.map(b=>{
  const c=b.o/4+b.h/4+b.l/4+b.c/4;
  const o=deskAdjacent(before,b,step)?prior.o/2+prior.c/2:b.o/2+b.c/2;
  const draw={...b,o,h:Math.max(b.h,o,c),l:Math.min(b.l,o,c),c};
  before=b;prior=draw;return draw;
 });
}
const DESK_AI_CONDITIONS={
 above_prior_range:'closed above prior range',below_prior_range:'closed below prior range',
 inside_prior_range:'closed inside prior range',above_sma20:'closed above SMA20',
 below_sma20:'closed below SMA20',at_sma20:'closed at SMA20',
};
const deskAICondition=signal=>signal?.authority==='read_only'&&signal.basis==='exact_closed_candles'&&
 signal.state==='observed_condition'&&Object.hasOwn(DESK_AI_CONDITIONS,signal.condition)?DESK_AI_CONDITIONS[signal.condition]:null;
const DESK_DAY_MS=86400000,DESK_IST_MS=19800000,DESK_WEEK_MS=7*DESK_DAY_MS;
const DESK_MONDAY_MS=4*DESK_DAY_MS; // 1970-01-05 UTC
const deskWeekStart=t=>t-((t-DESK_MONDAY_MS)%DESK_WEEK_MS+DESK_WEEK_MS)%DESK_WEEK_MS;
function deskSession(b){
 const day=Math.floor((b.t+DESK_IST_MS)/DESK_DAY_MS)*DESK_DAY_MS-DESK_IST_MS;
 if(b.calendarKnown===true&&Number.isSafeInteger(b.sessionStart)&&Number.isSafeInteger(b.sessionEnd)&&
    b.sessionStart%60000===0&&b.sessionEnd%60000===0&&
    day<=b.sessionStart&&b.sessionStart<=b.t&&b.t<b.sessionEnd&&b.sessionEnd<=day+DESK_DAY_MS)
  return {start:b.sessionStart,end:b.sessionEnd,kind:'reviewed'};
 if(b.calendarKnown===true)return {start:b.t,end:b.t+60000,kind:'outside_reviewed_grid'};
 const nominal=day+555*60000;
 return {start:b.t<nominal?day:nominal,end:b.t<nominal?nominal:day+DESK_DAY_MS,kind:'nominal_unknown'};
}
function deskVolume(value){
 if(typeof value!=='number'&&typeof value!=='string')return null;
 if(typeof value==='number'&&!Number.isSafeInteger(value))return null;
 const s=String(value);if(!/^[0-9]{1,19}$/.test(s))return null;
 return BigInt(s).toString();
}
// Candle-close volume distribution, not exchange volume-at-trade-price.
// Attribute whole reported volume to the observed candle close; retain exact
// integer totals and never treat unreported volume as zero. Bounded by viewport.
function deskCloseVolumeProfile(bars){
 // Aggregation can sum up to 1001 validated 19-digit minute volumes.
 const known=bars.filter(b=>typeof b.v==='string'&&/^[0-9]{1,23}$/.test(b.v)),missing=bars.length-known.length;
 if(!known.length)return {bins:[],total:0n,known:0,missing};
 const lo=Math.min(...known.map(b=>b.c)),hi=Math.max(...known.map(b=>b.c));
 const n=lo===hi?1:Math.min(12,Math.max(1,Math.ceil(Math.sqrt(known.length)))),step=(hi-lo)/n;
 const bins=Array.from({length:n},(_,i)=>({lo:lo+i*step,hi:i===n-1?hi:lo+(i+1)*step,volume:0n}));
 let total=0n;
 for(const b of known){const i=step===0?0:Math.min(n-1,Math.floor((b.c-lo)/step)),v=BigInt(b.v);bins[i].volume+=v;total+=v;}
 return {bins,total,known:known.length,missing};
}
function aggregateDeskMinutes(minutes,interval){
 if(!DESK_CHART_TIMEFRAMES.includes(interval))throw Error('Unsupported chart timeframe');
 const step=interval*1000,out=[];
 for(const b of minutes){
  const session=deskSession(b),t=session.start+Math.floor((b.t-session.start)/step)*step,
   end=Math.min(t+step,session.end),last=out.at(-1),key=session.start+':'+session.end+':'+session.kind;
  const value=b.v===undefined?null:b.v;
  if(last&&last.t===t&&last.sessionKey===key){
   last.h=Math.max(last.h,b.h);last.l=Math.min(last.l,b.l);last.c=b.c;last.observed++;
   last.v=last.v===null||value===null?null:(BigInt(last.v)+BigInt(value)).toString();
   last.lastMinute=b.t;
  }else out.push({...b,t,v:value,observed:1,expected:(end-t)/60000,lastMinute:b.t,sessionKey:key,
    calendarState:session.kind,coverageComplete:false});
 }
 for(const b of out)b.coverageComplete=b.calendarState==='reviewed'&&b.observed===b.expected;
 return out;
}
function prepareDeskTimeframes(previous,cache,minutes,sameIdentity){
 const next=new Map();
 let prefix=0;
 if(sameIdentity&&previous?.length&&minutes.length&&minutes[0].t===previous[0].t){
  while(prefix<previous.length&&prefix<minutes.length&&JSON.stringify(previous[prefix])===JSON.stringify(minutes[prefix]))prefix++;
 }
 for(const tf of DESK_CHART_TIMEFRAMES){
  const prior=cache.get(tf);
  if(prefix===minutes.length&&prefix===previous?.length&&prior){next.set(tf,prior);continue;}
  if(prefix>0&&prior){
   // With a corrected session grid the old and new bucket starts can differ.
   // A changed minute cannot join a bucket starting more than tf-1 minutes
   // before it. Preserve only complete groups of rows preceding that bound.
   const firstChanged=Math.min(previous[prefix]?.t??Infinity,minutes[prefix]?.t??Infinity);
   const earliestPossible=firstChanged-(tf*1000-60000);
   const affected=prior.findIndex(b=>b.lastMinute>=earliestPossible);
   const stable=affected<0?prior:prior.slice(0,affected);
   const lastStable=stable.at(-1)?.lastMinute??-Infinity;
   const split=minutes.findIndex(b=>b.t>lastStable);
   next.set(tf,[...stable,...aggregateDeskMinutes(split<0?[]:minutes.slice(split),tf)]);
   continue;
  }
  next.set(tf,aggregateDeskMinutes(minutes,tf));
 }
 return next;
}
const deskSetAttr=(node,name,value)=>{value=String(value);if(node.getAttribute(name)!==value)node.setAttribute(name,value);};
const deskChartPrice=value=>value.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:4});
function deskPrice(value){
 return typeof value==='number'||(typeof value==='string'&&/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(value))
  ?Number(value):NaN;
}
function deskDecodeBars(rows,step,anchor=0){
 if(!Array.isArray(rows)||rows.length>1001||!Number.isSafeInteger(step)||step<=0)return null;
 let previous=-1;
 const out=[];
 for(const b of rows){
  if(!b||typeof b!=='object'||Array.isArray(b))return null;
  const t=typeof b.start_ms==='number'?b.start_ms:typeof b.start_ms==='string'&&/^\d+$/.test(b.start_ms)?Number(b.start_ms):NaN;
  const o=deskPrice(b.open),h=deskPrice(b.high),l=deskPrice(b.low),c=deskPrice(b.close);
  if(![t,o,h,l,c].every(Number.isFinite)||!Number.isSafeInteger(t)||t<0||t>8640000000000000||(t-anchor)%step!==0||
    l<=0||l>Math.min(o,c)||h<Math.max(o,c)||t<=previous)return null;
  previous=t;
  out.push({t,o,h,l,c,v:deskVolume(b.volume),sessionStart:b.session_start_ms??null,
            sessionEnd:b.session_end_ms??null,calendarKnown:b.calendar_known===true});
 }
 return out;
}
function deskRunMarkers(result){
 if(result.run_checkpoint!==true||!Array.isArray(result.markers))return [];
 const mode=result.execution_mode,source=result.marker_source;
 const allowed=mode==='live'&&source==='groww_order_trade_observation'?source:
  mode==='paper'&&source==='paper_model_ledger'?source:
  mode==='paper'&&source==='legacy_model_snapshot'?'paper_model':null;
 if(allowed===null)return [];
 return result.markers.filter(m=>m&&m.source===allowed&&['entry','partial','exit'].includes(m.kind)&&
  Number.isSafeInteger(m.time_ms)&&m.time_ms>=0&&m.time_ms<=8640000000000000&&Number.isSafeInteger(m.quantity)&&m.quantity>0&&
  typeof m.contract_label==='string'&&m.contract_label.trim().length>0&&m.contract_label.length<=100&&
  Number.isFinite(deskPrice(m.premium))&&deskPrice(m.premium)>0).slice(0,400);
}
const DESK_INDICATOR_COLORS=['#6aa9ff','#f7bc54','#77dca1','#f68daf','#c497ff','#69d9df','#ff8d6d'];
const deskStudyId=id=>typeof id==='string'&&/^[a-z][a-z0-9_]{0,38}$/.test(id);
const deskStudyText=(v,n=100)=>typeof v==='string'&&v.length>0&&v.length<=n;
const deskStudyLabel=id=>id.replaceAll('_',' ');
function deskStudyParamValue(def,value){
 if(def.type==='choice')return def.choices.includes(value);
 return Number.isFinite(value)&&(def.type!=='integer'||Number.isSafeInteger(value))&&def.min<=value&&value<=def.max;
}
function deskStudySeriesKind(id,line){
 if(id==='supertrend'&&line==='direction')return 'metadata';
 if(id==='smc'&&['bos','choch','bullish_fvg_pct','bearish_fvg_pct'].includes(line))return 'event';
 if(id==='volume'&&line==='value'||id==='macd'&&line==='histogram')return 'histogram';
 return 'line';
}
function deskReadIndicatorCatalogue(data){
 if(!Number.isSafeInteger(data?.max_bars)||data.max_bars<1||data.max_bars>1500||
    !Number.isSafeInteger(data?.max_selections)||data.max_selections<1||data.max_selections>12||
    !Array.isArray(data?.indicators)||!data.indicators.length||data.indicators.length>30)return null;
 const indicators=new Map();
 for(const row of data.indicators){
  if(!deskStudyId(row?.id)||indicators.has(row.id)||!deskStudyText(row.label)||!deskStudyText(row.group)||
     !['price','rsi','macd','atr','dmi','volume','rvol'].includes(row.pane)||
     !row.params||Array.isArray(row.params)||typeof row.params!=='object'||Object.keys(row.params).length>8||
     !Array.isArray(row.series)||!row.series.length||row.series.length>12||
     new Set(row.series).size!==row.series.length||!row.series.every(deskStudyId)||
     !Array.isArray(row.requires)||row.requires.length>8||!row.requires.every(deskStudyId))return null;
  const params={};
  for(const [name,d] of Object.entries(row.params)){
   if(!deskStudyId(name)||!['integer','number','choice'].includes(d?.type))return null;
   if(d.type==='choice'){
    if(!Array.isArray(d.choices)||!d.choices.length||d.choices.length>20||
      !d.choices.every(v=>deskStudyText(v,48))||new Set(d.choices).size!==d.choices.length)return null;
   }else if(!Number.isFinite(d.min)||!Number.isFinite(d.max)||d.min>d.max)return null;
   if(!deskStudyParamValue(d,d.default))return null;
   params[name]={label:deskStudyLabel(name),type:d.type,default:d.default,
      ...(d.type==='choice'?{choices:[...d.choices]}:{min:d.min,max:d.max})};
  }
  const series=row.series.map(id=>({id,label:deskStudyLabel(id),kind:deskStudySeriesKind(row.id,id)}))
   .filter(meta=>meta.kind!=='metadata');
  if(!series.length)return null;
  indicators.set(row.id,{id:row.id,label:row.label,group:row.group,pane:row.pane,params,series,
   rawSeries:[...row.series],requires:[...row.requires]});
 }
 // The first consumer uses the existing chart research window contract.
 return {maxBars:Math.min(120,data.max_bars),maxSelections:data.max_selections,indicators};
}
function deskReadCalendarStudyReply(reply,request,selected,closed){
 if(!reply||!['symbol','exchange','timeframe','window','evidence_sha256','view'].every(key=>reply[key]===request[key])||
    reply.live!==false||reply.execution_eligible!==false||
    !['observed','stale','unavailable'].includes(reply.state))return null;
 if(reply.state!=='observed')return {timestamps:[],indicators:new Map(),calendarState:reply.state};
 const times=new Set(closed.map(b=>b.t));
 const result=deskReadStudySeries(reply.studies,request.window,selected,t=>times.has(t));
 return result?{...result,calendarState:reply.state}:null;
}
function deskReadStudyReply(reply,request,selected){
 const instrument=reply?.instrument,keys=Object.keys(request.instrument);
 if(reply?.source!==request.source||reply.generation!==request.generation||reply.anchor_ms!==request.anchor_ms||
    reply.window!==request.window||reply.timeframe_seconds!==request.timeframe_seconds||
    reply.execution_eligible!==false||reply.live_orders_enabled!==false||
    !['observed','partial','unavailable'].includes(reply.state)||
    !instrument||typeof instrument!=='object'||Array.isArray(instrument)||
    Object.keys(instrument).length!==keys.length||keys.some(k=>instrument[k]!==request.instrument[k]))return null;
 return deskReadStudySeries(reply.studies,request.window,selected,t=>t<=request.anchor_ms);
}
function deskReadStudySeries(s,window,selected,validTime){
 if(!Array.isArray(s?.timestamps_ms)||s.timestamps_ms.length>window||
    !Array.isArray(s.indicators)||s.indicators.length!==selected.length)return null;
 const timestamps=s.timestamps_ms;
 if(timestamps.some((t,i)=>!Number.isSafeInteger(t)||t<0||!validTime(t)||
    i!==0&&t<=timestamps[i-1]))return null;
 const indicators=new Map();
 for(const row of s.indicators){
  const item=selected.find(item=>item.spec.id===row?.id);
  if(!item||indicators.has(row.id)||!['observed','partial','unavailable'].includes(row.state)||
     !row.params||typeof row.params!=='object'||Array.isArray(row.params)||
     Object.keys(row.params).length!==Object.keys(item.params).length||
     Object.keys(item.params).some(k=>row.params[k]!==item.params[k])||
     !(row.reason===null||row.reason===undefined||deskStudyText(row.reason,150)))return null;
  const series=row.series;
  if(!series||typeof series!=='object'||Array.isArray(series)||Object.keys(series).length!==item.spec.rawSeries.length)return null;
  if(item.spec.rawSeries.some(k=>!Array.isArray(series[k])||series[k].length!==timestamps.length||
     series[k].some(v=>v!==null&&(!Number.isFinite(v)||Math.abs(v)>1e18))))return null;
  // A row advertised as unavailable never supplies plotted points.
  if(row.state==='unavailable'&&Object.values(series).some(trace=>trace.some(v=>v!==null)))return null;
  indicators.set(row.id,{state:row.state,reason:row.reason??null,series});
 }
 return {timestamps,indicators};
}
function drawDeskStudyLine(add,item,line,x,y,step,{eventY,baseline=0,slot=5}={}){
 const {kind,id}=line.meta,{color,width}=line.style,key='study-'+item.spec.id+'-'+id;
 const attrs={'data-chart-indicator':item.spec.id,'data-indicator-series':id,stroke:color,'stroke-width':width};
 if(kind==='event'){
  for(const point of line.points){
   if(point.v===0||!eventY)continue;
   const cx=x(point.t),cy=eventY(point,id),r=3+width/2;
   const el=add('path',{...attrs,d:`M ${cx} ${cy-r} L ${cx+r} ${cy} L ${cx} ${cy+r} L ${cx-r} ${cy} Z`,fill:'none'},
      undefined,key+'-'+point.t);
   const tip=el.firstElementChild||document.createElementNS(el.namespaceURI,'title');
   tip.textContent=item.spec.label+' · '+line.meta.label+' · '+deskChartPrice(point.v)+' · research, not a fill';
   if(!tip.parentNode)el.append(tip);
  }
  return;
 }
 if(kind==='histogram'){
  for(const point of line.points){
   const yy=y(point.v),zero=y(baseline),ww=Math.max(1,Math.min(width*2,slot*.75));
   add('rect',{...attrs,x:x(point.t)-ww/2,y:Math.min(yy,zero),width:ww,
    height:Math.max(1,Math.abs(zero-yy)),fill:color,'stroke-width':0},undefined,key+'-'+point.t);
  }
  return;
 }
 let segment=[];
 const finish=()=>{
  if(!segment.length)return;
  const first=segment[0],firstKey=key+'-'+first.t;
  if(segment.length===1)add('circle',{...attrs,cx:x(first.t),cy:y(first.v),r:Math.max(1,width/2),fill:color},undefined,firstKey);
  else add('polyline',{...attrs,points:segment.map(v=>x(v.t)+','+y(v.v)).join(' '),fill:'none','stroke-linejoin':'round'},undefined,firstKey);
  segment=[];
 };
 for(const point of line.points){if(segment.length&&!deskAdjacent(segment.at(-1).bar,point.bar,step))finish();segment.push(point);}
 finish();
}
class DeskCandleChart {
 constructor(host,{onCursor,liveRunTimeframes=false,displayStyles=false}={}){
  this.host=host;this.onCursor=onCursor;this.linkedTime=null;this.bars=[];this.count=60;this.offset=0;this.hover=null;this.drag=null;this.identity='';this.totalSlots=0;this.slot=1;this.markers=[];
  this.toolbar=document.createElement('div');this.toolbar.className='gb-chart-toolbar';
  this.info=document.createElement('div');this.info.className='gb-chart-info';
  this.plot=document.createElement('div');this.plot.className='gb-chart-plot';this.plot.tabIndex=0;this.plot.setAttribute('aria-label','Candlestick chart. Drag to pan or use zoom buttons.');
  this.measurements=document.createElement('div');this.measurements.className='gb-chart-measurements';this.measurements.setAttribute('aria-label','Mathematical drawing measurements');this.measurements.hidden=true;
  this.layers=document.createElement('div');this.layers.className='gb-chart-layers';this.layers.hidden=true;
  this.builderLayer=document.createElement('div');this.builderLayer.hidden=true;
  this.researchLayer=document.createElement('div');this.researchLayer.hidden=true;
  this.layers.append(this.builderLayer,this.researchLayer);
  this.host.append(this.toolbar,this.info,this.layers,this.plot,this.measurements);
  this.liveRunTimeframes=liveRunTimeframes;this.buildIndicatorControls();
  this.layerVisibility={builder:true,fills:true};this.builderSignals=null;this.runLayerMode=null;
  this.researchEnabled=false;this.researchInput=null;this.researchScope=null;this.researchAbort=null;this.researchTimer=null;
  this.researchResult=null;this.researchState='';this.researchClosed=null;this.researchClosedRevision=null;
  this.onResearchVisibility=()=>{if(document.hidden){this.cancelResearch();this.cancelIndicators();}else{this.refreshResearch();this.refreshIndicators();}};
  document.addEventListener('visibilitychange',this.onResearchVisibility);
  this.onChartThemeChange=()=>{if(!this.disposed)this.render();};
  document.addEventListener('gb-chart-theme-change',this.onChartThemeChange);
  this.svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  this.svg.setAttribute('width','100%');this.svg.setAttribute('height','340');this.svg.setAttribute('role','img');
  this.svg.setAttribute('aria-label','Observed candlestick chart with IST time and INR price axes');
  this.svg.style.display='none';this.plot.append(this.svg);
  this.nodes=new Map();this.paintTimer=null;this.lastPaint=-Infinity;this.signature=null;
  this.masterMinutes=null;this.masterIdentity=null;this.displayInterval=null;this.minuteMode=false;
  this.liveRunTimeframes=liveRunTimeframes;this.markerMinuteTimes=null;
  if(liveRunTimeframes){
   this.enableMinuteTimeframes(60);
   this.runFrame=document.createElement('select');this.runFrame.setAttribute('aria-label','Live run chart timeframe');
   for(const tf of DESK_CHART_TIMEFRAMES)this.runFrame.append(new Option(tf===3600?'1H':tf/60+'m',String(tf)));
   this.runFrame.onchange=()=>this.setTimeframe(Number(this.runFrame.value));this.toolbar.append(this.runFrame);
  }
  this.displayStyle='candlestick';this.displayCache=null;
  // Stored Chart Terminal may choose drawing styles without enabling
  // any live-run state, mapping, or execution evidence.
  if(liveRunTimeframes||displayStyles){
   this.styleSelect=document.createElement('select');
   this.styleSelect.setAttribute('aria-label','Chart style');
   for(const [name,label] of Object.entries(DESK_DRAW_STYLES))this.styleSelect.append(new Option(label,name));
   this.styleSelect.onchange=()=>this.setDisplayStyle(this.styleSelect.value);
   this.styleCaption=document.createElement('output');this.styleCaption.className='gb-chart-style-caption';
   this.styleCaption.setAttribute('aria-live','polite');
   this.toolbar.append(this.styleSelect,this.styleCaption);
  }
  this.timeframeCache=new Map();this.masterSignature=null;this.fullBars=null;
  this.replayAt=null;this.replayTimer=null;this.replaySource=null;this.disposed=false;
  this.inputSignature=null;this.replayChanged=false;
  this.undoStack=[];this.redoStack=[];this.viewFrame=null;this.resizeObserver=null;
  this.renderSamples=[];this.lastSourceRevision=null;
  this.stored=false;this.sma=[];this.drawings=[];this.drawMode=null;this.anchor=null;this.projectAnchor=null;
  this.gpu=null;this.gpuWanted=false;
  // Only the current candle's painted coordinates are animated. Evidence
  // objects, numeric labels, tooltips and all consumers of bars stay exact.
  this.liveMotionSource=null;this.liveGeometry=null;this.liveMotion=null;this.liveMotionFrame=null;
  this.motionMedia=typeof matchMedia==='function'?matchMedia('(prefers-reduced-motion: reduce)'):null;
  this.onMotionVisibility=()=>{if(document.hidden)this.stopLiveMotion();};
  this.onMotionPreference=()=>{if(this.motionMedia?.matches)this.stopLiveMotion();};
  document.addEventListener('visibilitychange',this.onMotionVisibility);
  this.motionMedia?.addEventListener?.('change',this.onMotionPreference);
  this.timeFormat=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',day:'2-digit',month:'short',hourCycle:'h23'});
  for(const [label,action] of [['−',()=>this.zoom(1.3)],['+',()=>this.zoom(.77)],['←',()=>this.pan(10)],['→',()=>this.pan(-10)],['Latest',()=>{this.stopLiveMotion();this.offset=0;this.render();}]]){
   const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=action;this.toolbar.append(b);
  }
  const actionButton=(label,action)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=action;this.toolbar.append(b);return b;};
  this.undoButton=actionButton('Undo drawing',()=>this.undoDrawing());
  this.redoButton=actionButton('Redo drawing',()=>this.redoDrawing());
  this.replayButton=actionButton('Replay stored history',()=>this.replaySource?this.endReplay():this.startReplay());
  this.replayPrev=actionButton('Previous observation',()=>this.moveReplay(-1));
  this.replayNext=actionButton('Next observation',()=>this.moveReplay(1));
  this.replayPlay=actionButton('Play replay',()=>this.toggleReplay());
  this.replaySeek=document.createElement('input');this.replaySeek.type='range';this.replaySeek.min='0';
  this.replaySeek.setAttribute('aria-label','Replay observation');this.replaySeek.oninput=()=>this.seekReplay(Number(this.replaySeek.value));this.toolbar.append(this.replaySeek);
  this.replayLabel=document.createElement('output');this.toolbar.append(this.replayLabel);
  this.expandButton=actionButton('Expand chart',()=>this.expand());
  this.screenshotButton=actionButton('Save chart PNG',()=>this.saveScreenshot());
  this.profileEnabled=false;
  this.profileButton=actionButton('Candle-close volume profile',()=>{this.profileEnabled=!this.profileEnabled;this.render();});
  this.profileButton.setAttribute('aria-pressed','false');
  this.profileStatus=document.createElement('output');this.profileStatus.className='gb-chart-volume-profile-caption';
  this.profileStatus.setAttribute('aria-live','polite');this.toolbar.append(this.profileStatus);

  this.builderToggle=actionButton('Builder signals',()=>{this.layerVisibility.builder=!this.layerVisibility.builder;this.render();});
  this.fillToggle=actionButton('Fills / model markers',()=>{this.layerVisibility.fills=!this.layerVisibility.fills;this.render();});
  this.researchToggle=actionButton('GB AI research',()=>{this.researchEnabled=!this.researchEnabled;if(this.researchEnabled&&this.researchInput&&this.fullBars){
   const index=this.fullBars.findIndex(b=>b.t===this.researchInput.anchor_ms);
   this.researchClosedRevision=this.researchInput.revision=JSON.stringify(this.fullBars.slice(0,index+1));
  }this.refreshResearch();});
  this.builderToggle.hidden=this.fillToggle.hidden=this.researchToggle.hidden=true;
  this.engineDetails=document.createElement('details');
  this.researchSummary=document.createElement('summary');this.engineDetails.append(this.researchSummary);
  this.researchEvidence=document.createElement('div');this.engineDetails.append(this.researchEvidence);
  this.researchLayer.append(this.engineDetails);
  this.plot.addEventListener('wheel',e=>{e.preventDefault();this.zoom(e.deltaY>0?1.2:.83);},{passive:false});
  this.plot.addEventListener('keydown',e=>{if(e.key==='Escape'&&this.host.classList.contains('gb-chart-expanded'))this.expand();});
  if(typeof ResizeObserver==='function'){
   this.resizeObserver=new ResizeObserver(()=>{if(!this.disposed&&this.host.isConnected&&this.bars.length&&this.plot.clientWidth!==this.layoutWidth){this.stopLiveMotion();this.requestViewRender();}});
   this.resizeObserver.observe(this.plot);
  }
  this.updateControls();
  this.plot.addEventListener('pointerdown',e=>{
   if(this.drawMode&&this.projectAnchor){
    const rect=this.plot.getBoundingClientRect(),a=this.projectAnchor(e.clientX-rect.left,e.clientY-rect.top);
    if(!deskDrawingAnchorValid(a)||this.drawings.length>=32){this.onDrawingStatus?.("Invalid price/time anchor or 32-drawing limit.");return;}
    const kind=this.drawMode,needed=DESK_DRAWING_ANCHORS[kind],pending=Array.isArray(this.anchor)?this.anchor:[];
    if(pending.length===1&&a.time_ms===pending[0].time_ms){this.onDrawingStatus?.("Choose a distinct chart timestamp.");return;}
    const anchors=[...pending,a];
    if(anchors.length<needed){this.anchor=anchors;this.onDrawingStatus?.("Anchor "+anchors.length+" of "+needed+" selected.");this.render();return;}
    const drawing={kind,anchors};
    if(!deskDrawingValid(drawing)){this.onDrawingStatus?.("Choose a non-degenerate drawing anchor or parallel boundary.");return;}
    this.rememberDrawing();this.drawings.push(drawing);this.anchor=null;this.drawMode=null;this.onDrawingStatus?.("Drawing anchored locally; save to persist.");
    this.render();return;
   }
   this.stopLiveMotion();this.drag={x:e.clientX,offset:this.offset};this.plot.setPointerCapture(e.pointerId);});
  this.plot.addEventListener('pointermove',e=>{
   const rect=this.plot.getBoundingClientRect();this.hover={x:e.clientX-rect.left,y:e.clientY-rect.top};
   if(this.drag){this.offset=this.drag.offset+Math.round((e.clientX-this.drag.x)/Math.max(1,this.slot||1));this.clamp();}this.requestViewRender();
  });
  for(const event of ['pointerup','pointercancel','lostpointercapture'])this.plot.addEventListener(event,()=>{this.drag=null;});
  this.plot.addEventListener('pointerleave',()=>{if(!this.drag){this.hover=null;this.onCursor?.(null);this.render();}});
  this.plot.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'){e.preventDefault();this.pan(5);}if(e.key==='ArrowRight'){e.preventDefault();this.pan(-5);}});
 }
 setLiveMotionSource(result,data,id,bars){
  const raw=bars.at(-1),previous=this.liveMotionSource;
  const observed=Boolean(result.stored_history!==true&&result.state==='receiving'&&
   result.execution_eligible===false&&data.execution_eligible===false&&data.current&&
   Number.isSafeInteger(data.generation)&&data.generation>=1&&
   ['bounded_diagnostic','market_window_observation','strategy_run_observation'].includes(result.mode)&&
   (result.run_checkpoint!==true||result.execution_mode==='live'));
  if(!observed){
   if(previous)this.stopLiveMotion();
   this.liveMotionSource=null;this.liveGeometry=null;return !!previous;
  }
  const scope=JSON.stringify([id,result.mode,raw.t]),exact=[raw.o,raw.h,raw.l,raw.c];
  if(previous?.scope!==scope){
   this.stopLiveMotion();this.liveGeometry=null;
   this.liveMotionSource={scope,exact,at:performance.now(),cadence:100,revision:0};
   return true;
  }
  if(exact.some((v,i)=>v!==previous.exact[i])){
   const now=performance.now(),interval=Math.max(20,Math.min(240,now-previous.at));
   this.liveMotionSource={scope,exact,at:now,cadence:Math.min(240,previous.cadence*.4+interval*.6),revision:previous.revision+1};
  }
  return false;
 }
 liveMotionKey(bar){
  return this.displayStyle==='candlestick'&&this.liveMotionSource&&bar&&bar.t===this.bars.at(-1)?.t&&
   this.offset===0&&!this.replaySource&&!this.stored
    ?JSON.stringify([this.identity,this.liveMotionSource.scope,bar.t]):null;
 }
 motionCanDraw(){
  return !this.disposed&&this.host?.isConnected&&this.plot?.clientWidth>0&&
   !document.hidden&&!this.motionMedia?.matches&&!this.drag&&typeof requestAnimationFrame==='function';
 }
 paintLiveGeometry(geometry,points){
  geometry.visual=points;
  const [open,high,low,close]=points;
  deskSetAttr(geometry.wick,'y1',high);deskSetAttr(geometry.wick,'y2',low);
  deskSetAttr(geometry.body,'y',Math.min(open,close));
  deskSetAttr(geometry.body,'height',Math.max(1,Math.abs(close-open)));
 }
 stopLiveMotion(){
  if(this.liveMotionFrame!=null){cancelAnimationFrame(this.liveMotionFrame);this.liveMotionFrame=null;}
  this.liveMotion=null;
  const g=this.liveGeometry;if(g?.target&&g.body.isConnected)this.paintLiveGeometry(g,g.target);
 }
 driveLiveMotion(now){
  this.liveMotionFrame=null;
  const motion=this.liveMotion,g=this.liveGeometry;
  if(!motion||!g||g.key!==motion.key)return;
  if(!this.motionCanDraw()||!g.body.isConnected){this.stopLiveMotion();return;}
  const progress=Math.max(0,Math.min(1,(now-motion.start)/motion.duration));
  const eased=progress*(2-progress);
  this.paintLiveGeometry(g,progress===1?g.target:motion.from.map((v,i)=>v+(g.target[i]-v)*eased));
  if(progress<1)this.liveMotionFrame=requestAnimationFrame(t=>this.driveLiveMotion(t));else this.liveMotion=null;
 }
 setLiveGeometryTarget(bar){
  const g=this.liveGeometry,source=this.liveMotionSource;
  if(!g||g.key!==this.liveMotionKey(bar))return;
  const target=[bar.o,bar.h,bar.l,bar.c].map(g.project);
  const moved=target.some((v,i)=>v!==g.target?.[i]);
  if(!moved)return;
  const retarget=source.revision!==g.revision||!!this.liveMotion;
  g.target=target;g.revision=source.revision;
  if(!retarget||!g.visual||!this.motionCanDraw()){
   this.stopLiveMotion();return;
  }
  this.liveMotion={key:g.key,from:g.visual.slice(),start:performance.now(),duration:Math.max(32,Math.min(120,source.cadence*.75))};
  if(this.liveMotionFrame===null)this.liveMotionFrame=requestAnimationFrame(t=>this.driveLiveMotion(t));
 }
 syncExactLiveLabels(bar){
  const g=this.liveGeometry;
  if(!g||g.key!==this.liveMotionKey(bar))return;
  const price=deskChartPrice(bar.c), yy=g.project(bar.c), color=bar.c>=bar.o?'#089981':'#f23645';
  deskSetAttr(g.wick,'stroke',color);deskSetAttr(g.body,'fill',color);
  deskSetAttr(g.priceLine,'y1',yy);deskSetAttr(g.priceLine,'y2',yy);deskSetAttr(g.priceLine,'stroke',color);
  deskSetAttr(g.priceBadge,'y',yy-9);deskSetAttr(g.priceBadge,'fill',color);
  deskSetAttr(g.priceLabel,'y',yy+3);
  if(g.priceLabel.textContent!==price)g.priceLabel.textContent=price;
 }
 publishCurrentLiveBar(){
  if(!this.liveMotionSource)return;
  const bar=this.bars.at(-1);
  if(this.info&&(this.infoAuthority===bar.t||this.infoAuthority===undefined))this.info.textContent=this.exactBarInfo(bar);
  this.syncExactLiveLabels(bar);this.setLiveGeometryTarget(bar);
 }
 exactBarInfo(b){
  return (this.instrument||[]).join(' · ')+' | O '+deskChartPrice(b.o)+'  H '+deskChartPrice(b.h)+'  L '+deskChartPrice(b.l)+'  C '+deskChartPrice(b.c)+(this.stored?' · Stored '+(this.calendarFrame?(this.calendarFrame==='monthly'?'reviewed completed month':this.calendarFrame==='weekly'?'reviewed completed week':'reviewed complete day'):(this.step===DESK_DAY_MS?'daily observations':'minute-derived'))+' OHLC · Not live':' · Observed OHLC')+(this.minuteMode&&this.masterMinutes?' · '+(this.step/60000)+'m · '+(b.coverageComplete?'Reviewed grid observed':'Incomplete / unverified'):'')+(b.v!==null&&b.v!==undefined?' · V '+b.v:'')+(b.periodStart?' · '+b.periodStart+' to '+b.periodFinish+' (exclusive)':'')+(this.replaySource?' · Replay':this.replayChanged?' · Replay ended: stored evidence changed':'');
 }
 setLinkedCursor(time){
  if(this.disposed||this.linkedTime===time)return;
  this.linkedTime=time;this.requestViewRender();
 }
 cancelResearch(){
  clearTimeout(this.researchTimer);this.researchTimer=null;
  if(this.researchResult)this.requestViewRender();
  if(this.svg)delete this.svg.dataset.researchScope;
  this.researchAbort?.abort();this.researchAbort=null;
  this.researchScope=null;this.researchResult=null;this.researchState='';
  this.updateLayerLegend();
 }
 setResearchInput(result,data,bars,step){
  const closed=data.closed.length,archive=result.chart_research_archive,anchor=closed?bars[closed-1].t:null;
  this.researchInput=null;
  if(data.closed!==this.researchClosed){this.researchClosed=data.closed;this.researchClosedRevision=null;}
  if(step!==60000||anchor===null)return;
  let source,instrument,generation;
  if(result.stored_history===true&&archive&&typeof archive.symbol==='string'&&Number.isSafeInteger(archive.days)){
   source='index_archive';instrument={symbol:archive.symbol,days:archive.days};generation=null;
  }else if(result.state==='receiving'&&result.execution_eligible===false&&data.execution_eligible===false&&
   ['bounded_diagnostic','market_window_observation','strategy_run_observation'].includes(result.mode)&&
   Number.isSafeInteger(data.generation)&&data.generation>0&&Array.isArray(result.instrument)&&
   result.instrument.length===3&&result.instrument.every(x=>typeof x==='string'&&x.length>0)){
   const [exchange,segment,exchange_token]=result.instrument;
   if(result.mode==='strategy_run_observation'){
    if(result.run_checkpoint!==true||result.execution_mode!=='live'||typeof result.run_id!=='string'||!result.run_id)return;
    source='strategy_run_chart';instrument={run_id:result.run_id,exchange,segment,exchange_token};
   }else{
    const account=this.host.id==='chartView'?document.getElementById('chartAccount')?.value:null;
    if(typeof account!=='string'||!account)return;
    source='groww_chart';instrument={account_id:account,exchange,segment,exchange_token};
   }
   generation=data.generation;
  }else return;
  this.researchInput={source,instrument,generation,anchor_ms:anchor,
    revision:this.researchEnabled?(this.researchClosedRevision??=JSON.stringify(bars.slice(0,closed))):null};
 }
 refreshResearch(){
  const r=this.researchInput,interval=this.minuteMode?this.displayInterval:this.step/1000;
  if(!this.researchEnabled||!r||this.replaySource||this.disposed||!this.host.isConnected||document.hidden||
     !DESK_CHART_TIMEFRAMES.includes(interval)){
   this.cancelResearch();return;
  }
  const {revision,...input}=r,body={...input,timeframe_seconds:interval,window:20};
  const scope=JSON.stringify([body,revision]);
  if(scope===this.researchScope)return;
  this.cancelResearch();this.researchScope=scope;this.researchState='Checking exact closed candles…';this.updateLayerLegend();
  this.researchTimer=setTimeout(async()=>{
   this.researchTimer=null;const c=new AbortController();this.researchAbort=c;
   const still=()=>!this.disposed&&this.host.isConnected&&!document.hidden&&!this.replaySource&&
    this.researchScope===scope&&this.researchAbort===c;
   const timeout=setTimeout(()=>c.abort(),4500);
   try{
    const response=await fetch('/api/workspace/research/chart',{method:'POST',cache:'no-store',credentials:'same-origin',
     headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:c.signal});
    if(!response.ok)throw Error('Research unavailable');
    const j=await response.json();if(!still())return;
    const matches=Object.keys(body.instrument).every(k=>j.instrument?.[k]===body.instrument[k])&&
     Object.keys(j.instrument||{}).length===Object.keys(body.instrument).length;
    if(!matches||j.source!==body.source||j.generation!==body.generation||j.anchor_ms!==body.anchor_ms||
       j.window!==body.window||j.timeframe_seconds!==body.timeframe_seconds||j.execution_eligible!==false||
       j.live_orders_enabled!==false||!['observed','partial','unavailable','stale'].includes(j.state))
     throw Error('Research response does not match this chart');
    this.researchResult=j;
    this.researchState='';
   }catch{
    if(still()){this.researchResult=null;this.researchState='Unavailable for these exact candles; no fallback.';}
   }finally{clearTimeout(timeout);if(still()){this.researchAbort=null;this.updateLayerLegend();this.requestViewRender();}}
  },160);
 }
 buildIndicatorControls(){
  this.indicatorSettings=new Map();this.indicatorCatalogue=null;this.indicatorCatalogueAbort=null;
  this.indicatorResponse=null;this.indicatorScope=null;this.indicatorAbort=null;this.indicatorTimer=null;
  this.indicatorStatusText='';this.indicatorPaneStamp=null;this.indicatorStyleVersion=0;
  this.indicatorDetails=document.createElement('details');this.indicatorDetails.className='gb-chart-indicators';
  const summary=document.createElement('summary');summary.textContent='Indicators';this.indicatorDetails.append(summary);
  this.indicatorDetails.hidden=true;
  const tools=document.createElement('div');tools.className='gb-indicator-tools';
  this.indicatorSearch=document.createElement('input');this.indicatorSearch.type='search';
  this.indicatorSearch.placeholder='Search indicators';this.indicatorSearch.maxLength=80;
  this.indicatorSearch.setAttribute('aria-label','Search indicators');
  this.indicatorSearch.addEventListener('input',()=>this.listIndicatorChoices());
  this.indicatorChoice=document.createElement('select');this.indicatorChoice.setAttribute('aria-label','Choose indicator');
  this.indicatorAdd=document.createElement('button');this.indicatorAdd.type='button';this.indicatorAdd.textContent='Add indicator';
  this.indicatorAdd.onclick=()=>this.addIndicator(this.indicatorChoice.value);
  this.indicatorChoice.onchange=()=>this.updateIndicatorAdd();
  this.indicatorRefresh=document.createElement('button');this.indicatorRefresh.type='button';
  this.indicatorRefresh.textContent='Refresh values';this.indicatorRefresh.disabled=true;
  this.indicatorRefresh.onclick=()=>{this.cancelIndicators({redraw:false});this.refreshIndicators();};
  tools.append(this.indicatorSearch,this.indicatorChoice,this.indicatorAdd,this.indicatorRefresh);
  this.indicatorState=document.createElement('p');this.indicatorState.setAttribute('role','status');
  this.indicatorRows=document.createElement('div');this.indicatorRows.className='gb-indicator-rows';
  this.indicatorDetails.append(tools,this.indicatorState,this.indicatorRows);
  this.indicatorDetails.addEventListener('toggle',()=>{if(this.indicatorDetails.open)this.fetchIndicatorCatalogue();});
  this.indicatorPanes=document.createElement('div');this.indicatorPanes.className='gb-indicator-panes';this.indicatorPanes.hidden=true;
  this.indicatorDetails.hidden=true;this.host.insertBefore(this.indicatorDetails,this.info);
  this.host.insertBefore(this.indicatorPanes,this.measurements);
  this.listIndicatorChoices();
 }
 async fetchIndicatorCatalogue(){
  if(this.disposed||this.indicatorCatalogue||this.indicatorCatalogueAbort)return;
  const signal=this.indicatorCatalogueAbort=new AbortController();
  const timer=setTimeout(()=>signal.abort(),4500);
  this.indicatorState.textContent='Loading indicator catalogue…';
  try{
   const response=await fetch('/api/workspace/research/chart/indicators',{cache:'no-store',credentials:'same-origin',signal:signal.signal});
   if(!response.ok)throw Error('Catalogue unavailable');
   const catalogue=deskReadIndicatorCatalogue(await response.json());
   if(this.disposed||this.indicatorCatalogueAbort!==signal)return;
   if(!catalogue)throw Error('Invalid indicator catalogue');
   this.indicatorCatalogue=catalogue;this.listIndicatorChoices();this.updateIndicatorStatus();
  }catch{
   if(!this.disposed&&this.indicatorCatalogueAbort===signal)this.indicatorState.textContent='Catalogue unavailable. Close and reopen Indicators to retry.';
  }finally{clearTimeout(timer);if(this.indicatorCatalogueAbort===signal)this.indicatorCatalogueAbort=null;}
 }
 listIndicatorChoices(){
  const picked=this.indicatorChoice.value,q=this.indicatorSearch.value.trim().toLowerCase();
  this.indicatorChoice.replaceChildren(new Option('Choose indicator',''));
  for(const spec of this.indicatorCatalogue?.indicators.values()||[]){
   if(this.indicatorSettings.has(spec.id)||q&&!([spec.id,spec.label,spec.group].join(' ').toLowerCase().includes(q)))continue;
   this.indicatorChoice.append(new Option(spec.label+' · '+spec.group,spec.id));
  }
  if([...this.indicatorChoice.options].some(o=>o.value===picked))this.indicatorChoice.value=picked;
  this.indicatorChoice.disabled=this.indicatorChoice.options.length===1;
  this.updateIndicatorAdd();
 }
 updateIndicatorAdd(){
  const max=this.indicatorCatalogue?.maxSelections??0,limit=max>0&&this.indicatorSettings.size>=max;
  this.indicatorAdd.disabled=!this.indicatorChoice.value||!max||limit;
  this.indicatorAdd.title=limit?'Remove an indicator before adding another. Maximum '+max:'Add the selected indicator';
 }
 addIndicator(id){
  const spec=this.indicatorCatalogue?.indicators.get(id);if(!spec||this.indicatorSettings.has(id)||
    this.indicatorSettings.size>=this.indicatorCatalogue.maxSelections)return false;
  const params=Object.fromEntries(Object.entries(spec.params).map(([id,p])=>[id,p.default]));
  const traces=new Map(spec.series.map((s,i)=>[s.id,{color:DESK_INDICATOR_COLORS[i%DESK_INDICATOR_COLORS.length],width:2}]));
  const item={spec,params,traces,enabled:true,status:null};
  this.indicatorSettings.set(id,item);
  this.mountIndicatorSettings(item);this.listIndicatorChoices();this.refreshIndicators();return true;
 }
 mountIndicatorSettings(item){
  const field=document.createElement('fieldset');field.className='gb-indicator-settings';item.field=field;
  const legend=document.createElement('legend');legend.textContent=item.spec.label;field.append(legend);
  const actions=document.createElement('div');actions.className='gb-indicator-tools';
  const enabled=document.createElement('input');enabled.type='checkbox';enabled.checked=item.enabled;
  enabled.onchange=()=>{item.enabled=enabled.checked;this.refreshIndicators();};
  const label=(text,element)=>{const tag=document.createElement('label');tag.append(text,element);return tag;};
  const remove=document.createElement('button');remove.type='button';remove.textContent='Remove '+item.spec.label;
  remove.onclick=()=>{this.indicatorSettings.delete(item.spec.id);field.remove();this.listIndicatorChoices();this.refreshIndicators();};
  actions.append(label('Show '+item.spec.label,enabled),remove);field.append(actions);
  item.status=document.createElement('p');item.status.className='gb-indicator-trace-status';field.append(item.status);
  if(item.spec.requires.length){
   const required=document.createElement('p');
   required.textContent='Requires '+item.spec.requires.map(deskStudyLabel).join(', ')+'.';
   field.append(required);
  }
  const params=document.createElement('div');params.className='gb-indicator-tools';
  for(const [key,def] of Object.entries(item.spec.params)){
   const control=document.createElement(def.type==='choice'?'select':'input');
   if(def.type==='choice')for(const option of def.choices)control.append(new Option(option,option));
   else{control.type='number';control.min=def.min;control.max=def.max;control.step=def.type==='integer'?1:'any';control.required=true;}
   control.value=item.params[key];
   control.setAttribute('aria-label',item.spec.label+' '+def.label);
   control.onchange=()=>{
    const proposed=def.type==='choice'?control.value:control.valueAsNumber;
    if(!deskStudyParamValue(def,proposed)){control.value=item.params[key];return;}
    if(item.params[key]===proposed)return;
    const params={...item.params,[key]:proposed};
    if(item.spec.id==='macd'&&!(params.fast<params.slow)){
     control.value=item.params[key];item.status.textContent='MACD fast period must be below slow period.';return;
    }
    item.params=params;this.refreshIndicators();
   };
   params.append(label(def.label,control));
  }
  if(params.childNodes.length)field.append(params);
  for(const series of item.spec.series){
   const controls=document.createElement('div');controls.className='gb-indicator-tools';
   const style=item.traces.get(series.id),color=document.createElement('input'),width=document.createElement('input');
   color.type='color';color.value=style.color;width.type='number';width.min=1;width.max=5;width.step=1;width.value=style.width;
   color.setAttribute('aria-label',item.spec.label+' '+series.label+' color');
   width.setAttribute('aria-label',item.spec.label+' '+series.label+' thickness');
   color.oninput=()=>{if(/^#[0-9a-f]{6}$/i.test(color.value)){style.color=color.value;this.indicatorStyleVersion++;this.requestViewRender();}};
   width.onchange=()=>{const n=width.valueAsNumber;if(!Number.isSafeInteger(n)||n<1||n>5){width.value=style.width;return;}
    style.width=n;this.indicatorStyleVersion++;this.requestViewRender();};
   controls.append(label(series.label+' color',color),label(series.label+' thickness',width));
   field.append(controls);
  }
  this.indicatorRows.append(field);
 }
 updateIndicatorStatus(){
  if(!this.indicatorDetails)return;
  const scope=this.calendarStudyInput||this.researchInput;
  this.indicatorDetails.hidden=!this.liveRunTimeframes&&!scope&&!this.indicatorSettings.size;
  this.indicatorRefresh.disabled=!scope||!this.fullBars||!!this.replaySource||
    ![...this.indicatorSettings.values()].some(item=>item.enabled)||this.indicatorTimer!==null||this.indicatorAbort!==null;
  if(this.indicatorCatalogue){
   const message=this.indicatorStatusText||
    (this.calendarStudyInput?'Stored completed periods only · not live':
     this.researchInput?'Observed closed candles only · styles do not affect strategy or fills':
     'Exact closed candles unavailable for indicators in this chart scope.');
   if(this.indicatorState.textContent!==message)this.indicatorState.textContent=message;
  }
  for(const item of this.indicatorSettings.values()){
   const row=this.indicatorResponse?.indicators.get(item.spec.id);
   const text=!item.enabled?'Hidden':row?(row.state+(row.reason?' · '+row.reason.replaceAll('_',' '):'')):
    this.indicatorStatusText||'No exact indicator values for this scope.';
   if(item.status.textContent!==text)item.status.textContent=text;
  }
 }
 cancelIndicators({redraw=true}={}){
  if(!this.indicatorDetails)return;
  clearTimeout(this.indicatorTimer);this.indicatorTimer=null;
  this.indicatorAbort?.abort();this.indicatorAbort=null;this.indicatorScope=null;
  const redrawNeeded=!!this.indicatorResponse;
  this.indicatorResponse=null;this.indicatorStatusText='';
  // Remove stale geometry at cancellation, before any deferred redraw.
  for(const mark of this.svg?.querySelectorAll?.('[data-chart-indicator]')||[])mark.remove();
  this.indicatorPanes.replaceChildren();this.indicatorPanes.hidden=true;this.indicatorPaneStamp=null;
  this.updateIndicatorStatus();
  if(redraw&&redrawNeeded)this.requestViewRender();
 }
 refreshIndicators(){
  if(!this.indicatorDetails)return;
  const calendar=this.calendarStudyInput,r=this.researchInput,interval=this.minuteMode?this.displayInterval:this.step/1000;
  const selected=[...this.indicatorSettings.values()].filter(item=>item.enabled);
  if(!selected.length||(!calendar&&(!r||!DESK_CHART_TIMEFRAMES.includes(interval)))||
      !this.fullBars||this.replaySource||this.disposed||!this.host.isConnected||document.hidden){
   if(this.indicatorScope||this.indicatorResponse)this.cancelIndicators();
   this.updateIndicatorStatus();return;
  }
  const {revision,...input}=r||{},body={...(calendar||{...input,timeframe_seconds:interval,window:this.indicatorCatalogue.maxBars}),
      studies:selected.map(item=>({id:item.spec.id,params:item.params}))};
  const closed=calendar?this.fullBars:this.fullBars.filter(b=>b.t<=body.anchor_ms);
  // A provider revision that changes O/H/L/C at the same anchor is a new scope.
  const scope=JSON.stringify([this.indicatorOrigin,body,closed]);
  if(scope===this.indicatorScope)return;
  this.cancelIndicators({redraw:false});this.indicatorScope=scope;
  this.indicatorStatusText=calendar?'Checking exact stored periods…':'Checking exact closed candles…';this.requestViewRender();
  this.indicatorTimer=setTimeout(async()=>{
   this.indicatorTimer=null;const c=new AbortController();this.indicatorAbort=c;
   const still=()=>!this.disposed&&this.host.isConnected&&!document.hidden&&!this.replaySource&&
    this.indicatorScope===scope&&this.indicatorAbort===c;
   const timeout=setTimeout(()=>c.abort(),4500);
   try{
    const response=await fetch(calendar?'/api/workspace/research/chart/calendar-studies':'/api/workspace/research/chart',{method:'POST',cache:'no-store',credentials:'same-origin',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:c.signal});
    if(!response.ok)throw Error('Unavailable');
    const j=await response.json();if(!still())return;
    this.indicatorResponse=calendar?deskReadCalendarStudyReply(j,body,selected,closed):deskReadStudyReply(j,body,selected);
    if(!this.indicatorResponse)throw Error('Scope mismatch');
    this.indicatorStatusText=this.indicatorResponse.calendarState==='stale'?
     'Stored chart revision changed. Reload the stored chart before using these indicators.':
     this.indicatorResponse.timestamps.length?(calendar?'Exact stored-period indicators · not live':'Exact closed-candle indicators'):
     'No exact indicator values for this scope.';
   }catch{
    if(still()){this.indicatorResponse=null;this.indicatorStatusText='Indicator values unavailable for these exact candles; no fallback.';}
   }finally{clearTimeout(timeout);if(still()){this.indicatorAbort=null;this.updateIndicatorStatus();this.requestViewRender();}}
  },140);
  this.updateIndicatorStatus();
 }
 visibleIndicatorStudies(raw){
  const reply=this.indicatorResponse;if(!reply)return [];
  const byTime=new Map(raw.map(b=>[b.t,b]));
  const out=[];
  for(const item of this.indicatorSettings.values()){
   if(!item.enabled)continue;
   const observed=reply.indicators.get(item.spec.id);if(!observed||!observed.series)continue;
   const lines=item.spec.series.map(meta=>({meta,style:item.traces.get(meta.id),
    points:reply.timestamps.flatMap((t,i)=>{
     const bar=byTime.get(t),v=observed.series[meta.id]?.[i];return bar&&Number.isFinite(v)?[{bar,t,v}]:[];
    })})).filter(line=>line.points.length);
   if(lines.length)out.push({item,lines});
  }
  return out;
 }
 renderIndicatorPanes(studies,{w,left,right,x,start,end,slot}){
  if(!this.indicatorPanes)return;
  const panes=studies.filter(s=>s.item.spec.pane!=='price'),palette=deskChartPalette();
  const stamp=[this.indicatorResponse,this.indicatorStyleVersion,start,end,w,palette];
  if(this.indicatorPaneStamp?.every((v,i)=>v===stamp[i]))return;
  this.indicatorPaneStamp=stamp;this.indicatorPanes.replaceChildren();this.indicatorPanes.hidden=!panes.length;
  for(const {item,lines} of panes){
   const pane=document.createElement('section'),title=document.createElement('h4');
   title.textContent=item.spec.label+' · '+item.spec.pane.replaceAll('_',' ');pane.append(title);
   const svg=document.createElementNS(this.svg.namespaceURI,'svg');
   svg.setAttribute('width','100%');svg.setAttribute('height','112');svg.setAttribute('viewBox','0 0 '+w+' 112');
   svg.setAttribute('role','img');svg.setAttribute('aria-label',title.textContent+' · exact closed candles');
   const add=(tag,attrs,text)=>{
    const element=document.createElementNS(svg.namespaceURI,tag);
    for(const [k,v] of Object.entries(attrs))element.setAttribute(k,v);
    if(text!==undefined)element.textContent=text;
    svg.append(element);return element;
   };
   add('rect',{x:left,y:5,width:right-left,height:96,fill:palette.bg,stroke:palette.edge});
   const values=lines.flatMap(l=>l.points.map(p=>p.v));
   if(lines.some(l=>l.meta.kind==='histogram'))values.push(0);
   const bottom=Math.min(...values),top=Math.max(...values);
   const pad=Math.max((top-bottom)*.08,Math.abs(top)*.0001,.000001);
   const low=bottom-pad,high=top+pad,y=n=>7+(high-n)/(high-low)*91;
   for(const v of new Set([top,bottom]))add('text',{x:right+4,y:y(v)+3,fill:palette.text,'font-size':9},deskChartPrice(v));
   for(const line of lines)drawDeskStudyLine(add,item,line,x,y,this.step,{slot});
   pane.append(svg);this.indicatorPanes.append(pane);
  }
 }
 updateLayerLegend(){
  if(!this.researchToggle)return;
  const toggle=(button,show,pressed)=>{button.hidden=!show;button.setAttribute('aria-pressed',String(pressed));};
  toggle(this.builderToggle,Boolean(this.runLayerMode),this.layerVisibility.builder);
  toggle(this.fillToggle,Boolean(this.runLayerMode),this.layerVisibility.fills);
  toggle(this.researchToggle,Boolean(this.researchInput),this.researchEnabled);
  this.builderLayer.hidden=!this.runLayerMode;
  this.researchLayer.hidden=!this.researchEnabled||!this.researchInput||Boolean(this.replaySource);
  this.layers.hidden=this.builderLayer.hidden&&this.researchLayer.hidden;
  if(this.runLayerMode){
   const receipt=this.exactBuilderSignals(),visible=this.layerVisibility.builder;
   const msg=receipt?receipt.length+' closed-bar rule hit(s); not fills':'unavailable for this run / timeframe';
   this.builderLayer.textContent='◆ Builder strategy signals · '+(visible?msg:'hidden')+' | ● '+(this.runLayerMode==='live'?'Actual broker fills':'Paper model / simulated fills')+' · '+(this.layerVisibility.fills?'execution evidence, not signals':'hidden');
  }
  if(this.researchLayer.hidden){if(this.layerResearchDrawn){this.layerResearchDrawn=null;this.researchEvidence.replaceChildren();this.researchSummary.textContent='';}return;}
  const r=this.researchResult,interval=r?.timeframe_seconds??(this.minuteMode?this.displayInterval:this.step/1000);
  const label='◇ GB AI research (read-only) · '+interval/60+'m · ';
  if(this.layerResearchDrawn?.result===r&&this.layerResearchDrawn.label===label&&this.layerResearchDrawn.state===this.researchState)return;
  this.layerResearchDrawn={result:r,label,state:this.researchState};
  if(!r){this.researchSummary.textContent=label+(this.researchState||'Unavailable');this.researchEvidence.replaceChildren();return;}
  const signal=['observed','partial'].includes(r.state)?deskAICondition(r.signal):null;
  this.researchSummary.textContent=label+(signal||r.state)+' · not a Builder signal or order';
  const q=r.quality||{};
  const row=text=>{const p=document.createElement('p');p.textContent=text;return p;};
  const reason=value=>typeof value==='string'?value.slice(0,160).replaceAll('_',' '):'';
  this.researchEvidence.replaceChildren(row((r.source==='index_archive'?'Stored index minutes':'Observed Groww minutes')+
   ' · Closed minute anchor '+this.timeFormat.format(r.anchor_ms)+' IST · '+(q.bars_used??'—')+'/'+(q.requested_bars??'—')+' exact candles'+
   (q.calendar_verified===true?' · reviewed calendar':' · calendar unverified')+
   (Number.isSafeInteger(q.missing_volume_bars)?' · '+q.missing_volume_bars+' missing volume bars':'')+
   (q.reason?' · '+reason(q.reason):'')));
  if(!['observed','partial'].includes(r.state))return;
  for(const [key,name] of [['technical','Technical'],['structure','Market structure'],['volume','Volume / participation'],
   ['volatility','Volatility'],['fundamentals','Fundamentals'],['cycles','Time / cycles']]){
   const e=r.engines?.[key];if(!e)continue;
   const facts=[...Object.entries(e),...Object.entries(e.metrics||{})].filter(([k,v])=>k!=='state'&&k!=='reason'&&
    (typeof v==='number'&&Number.isFinite(v)||typeof v==='string')).slice(0,8).map(([k,v])=>reason(k)+': '+String(v).slice(0,60));
   this.researchEvidence.append(row(name+' · '+(reason(e.state)||'unavailable')+(e.reason?' · '+reason(e.reason):'')+(facts.length?' · '+facts.join(' · '):'')));
  }
 }
 setBuilderSignals(result,bars,step){
  this.runLayerMode=result.run_checkpoint===true&&['paper','live'].includes(result.execution_mode)?result.execution_mode:null;
  const receipt=result.builder_signals;
  this.builderSignals=null;
  if(this.runLayerMode!=='live'||receipt?.source!=='builder_closed_bar_review'||receipt.state!=='observed'||
   receipt.execution_eligible!==false||!Array.isArray(receipt.events)||!receipt.events.length||receipt.events.length>128)return;
  const closed=new Set(bars.slice(0,result.chart.closed.length).map(b=>b.t));
  const events=receipt.events.filter(e=>e?.kind==='entry_rule'&&DESK_CHART_TIMEFRAMES.includes(e.interval_seconds)&&
   Number.isSafeInteger(e.time_ms)&&Number.isSafeInteger(e.bar_close_ms)&&e.bar_close_ms===e.time_ms+e.interval_seconds*1000&&
   closed.has(e.time_ms)&&closed.has(e.bar_close_ms-step)&&Number.isInteger(e.case_index)&&e.case_index>=0&&e.case_index<40);
  if(events.length===receipt.events.length)this.builderSignals=events;
 }
 exactBuilderSignals(){
  const r=this.builderSignals,tf=this.step/1000;if(!r)return null;
  const events=r.filter(e=>e.interval_seconds===tf&&this.bars.some(b=>b.t===e.time_ms&&
   (!this.masterMinutes||b.lastMinute===e.bar_close_ms-60000&&b.observed===tf/60)));
  return events.length?events:null;
 }
 updateStored(result,timeframe='daily'){
  if(result?.live!==false||result?.execution_eligible!==false){this.clearData();return;}
  const index=result.exchange==='INDEX',equity=['NSE','BSE'].includes(result.exchange),calendar=index||timeframe!=='daily';
  if((index&&(result.timeframe!==timeframe||result.instrument_key!==result.symbol||result.source!=='legacy_gb_spot'||
      !['N50','BN','FIN','SEN'].includes(result.symbol)))||(!index&&(!equity||!result.instrument?.id))){this.clearData();return;}
  const bars=index?result.chart_periods:timeframe==='monthly'?result.chart_months:timeframe==='weekly'?result.chart_weeks:result.bars;
  if(!Array.isArray(bars)||!bars.length){this.clearData();return;}
  const evidence=index?result.evidence_sha256:result.chart_receipts?.[timeframe],window=index?result.window:120;
  const studyInput=DESK_CALENDAR_FRAMES.some(([f])=>f===timeframe)&&[20,60,120].includes(window)&&
     typeof evidence==='string'&&/^[0-9a-f]{64}$/.test(evidence)?
   {symbol:result.symbol,exchange:result.exchange,timeframe,window,evidence_sha256:evidence,...(index?{}:{view:'lab'})}:null;
  this.stored=true;this.minuteMode=false;this.linkedTime=null;
  this.sma=calendar?[]:(result.chart_sma||[]).map(b=>({t:deskIsoDay(b.day),sma20:b.sma20,sma50:b.sma50}));
  this.update({instrument:[result.exchange,result.symbol,...(index?[result.source]:[])],
   interval_seconds:timeframe==='monthly'?null:timeframe==='weekly'?604800:86400,
   stored_history:true,stored_period:calendar?timeframe:null,evidence_sha256:studyInput?.evidence_sha256??result.evidence_sha256,calendar_study_input:studyInput,
   chart:{generation:index?result.symbol+':'+result.source:result.instrument.id,
    closed:calendar?bars:bars.map(b=>({...b,start_ms:deskIsoDay(b.day)})),current:null}});
 }
 updateStoredMinutes(result){
  if(result?.exchange!=='INDEX'||result?.timeframe!=='intraday'||result?.live!==false||
     result?.execution_eligible!==false||!Array.isArray(result.chart_minutes)){this.clearData();return;}
  this.stored=true;this.enableMinuteTimeframes(this.displayInterval||60);this.sma=[];
  this.update({instrument:['INDEX',result.symbol,result.source],interval_seconds:60,stored_history:true,evidence_sha256:result.evidence_sha256,
   chart_research_archive:{symbol:result.symbol,days:result.window},
   chart:{generation:result.symbol+':'+result.source,closed:result.chart_minutes,current:null}});
 }
 setDrawings(drawings,{record=false}={}){
  if(record)this.rememberDrawing();else{this.undoStack=[];this.redoStack=[];}
  this.drawings=structuredClone(drawings);this.anchor=null;this.drawMode=null;this.render();
 }
 rememberDrawing(){
  this.undoStack.push(structuredClone(this.drawings));if(this.undoStack.length>64)this.undoStack.shift();this.redoStack=[];
 }
 undoDrawing(){
  if(!this.undoStack.length)return;this.redoStack.push(structuredClone(this.drawings));
  this.drawings=this.undoStack.pop();this.drawMode=null;this.anchor=null;this.render();
 }
 redoDrawing(){
  if(!this.redoStack.length)return;this.undoStack.push(structuredClone(this.drawings));
  this.drawings=this.redoStack.pop();this.drawMode=null;this.anchor=null;this.render();
 }
 updateControls(){
  if(!this.undoButton)return;
  this.undoButton.hidden=this.redoButton.hidden=!this.stored;
  this.undoButton.disabled=!this.undoStack.length;this.redoButton.disabled=!this.redoStack.length;
  this.replayButton.hidden=!this.stored;this.replayButton.disabled=!this.fullBars?.length&&!this.masterMinutes?.length&&!this.replaySource;
  this.replayButton.textContent=this.replaySource?'Exit replay':'Replay stored history';
  for(const b of [this.replayPrev,this.replayNext,this.replayPlay,this.replaySeek,this.replayLabel])b.hidden=!this.replaySource;
  if(this.replaySource){
   const max=this.replaySource.length-1,i=this.replayAt;
   this.replayPrev.disabled=i===0;this.replayNext.disabled=i===max;
   this.replaySeek.max=String(max);this.replaySeek.value=String(i);
   this.replayPlay.textContent=this.replayTimer===null?'Play replay':'Pause replay';
   this.replayLabel.textContent=(i+1)+' / '+(max+1)+' observed timestamps';
  }
  this.screenshotButton.disabled=!this.bars.length;
  if(this.profileButton){
   this.profileButton.hidden=!this.stored;this.profileButton.disabled=!this.bars.length;
   this.profileButton.setAttribute('aria-pressed',String(this.profileEnabled&&this.stored));
   this.profileStatus.hidden=!this.profileEnabled||!this.stored;
   if(this.profileStatus.hidden||!this.bars.length)this.profileStatus.textContent=this.profileStatus.hidden?'':'No volume observations in this window.';
  }
 }
 requestViewRender(){
  if(this.disposed||this.viewFrame!==null)return;
  this.viewFrame=requestAnimationFrame(()=>{this.viewFrame=null;if(!this.disposed&&this.host.isConnected)this.render();});
 }
 expand(){
  this.stopLiveMotion();
  const active=this.host.classList.toggle('gb-chart-expanded');
  this.expandButton.textContent=active?'Restore chart':'Expand chart';this.plot.focus();this.requestViewRender();
 }
 saveScreenshot(){
  if(!this.bars.length)return;
  // Snapshot the exact visible SVG geometry, even when the interactive
  // candle layer is currently GPU-rendered. No external assets or reads.
  this.stopLiveMotion();const gpu=this.gpuWanted;this.gpuWanted=false;this.render();
  const svg=this.svg.cloneNode(true),box=this.svg.getBoundingClientRect(),width=Math.max(240,Math.round(box.width)),height=340;
  svg.setAttribute('xmlns','http://www.w3.org/2000/svg');svg.setAttribute('width',String(width));svg.setAttribute('height',String(height));
  const url=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml;charset=utf-8'}));
  this.gpuWanted=gpu;this.render();
  const img=new Image(),release=()=>URL.revokeObjectURL(url);
  img.onerror=release;img.onload=()=>{try{
   const canvas=document.createElement('canvas');canvas.width=width;canvas.height=height;
   const ctx=canvas.getContext('2d');if(!ctx)return;
   ctx.drawImage(img,0,0,width,height);
   canvas.toBlob(blob=>{if(!blob||this.disposed)return;const a=document.createElement('a'),href=URL.createObjectURL(blob);
    a.href=href;a.download='greenbull-chart.png';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(href),1000);},'image/png');
  }finally{release();}};img.src=url;
 }
 startReplay(){
  if(!this.stored||this.replaySource)return;
  const rows=this.masterMinutes||this.fullBars;if(!rows?.length)return;
  this.stopLiveMotion();this.replayChanged=false;
  this.replaySource=rows;this.replayAt=0;this.cancelResearch();this.cancelIndicators({redraw:false});this.seekReplay(0);
 }
 seekReplay(index){
  if(!this.replaySource||!Number.isInteger(index)||index<0||index>=this.replaySource.length)return;
  this.replayAt=index;const rows=this.replaySource.slice(0,index+1);
  this.bars=this.minuteMode?aggregateDeskMinutes(rows,this.displayInterval):rows;
  this.offset=0;this.totalSlots=this.slotDistance(this.bars[0].t,this.bars.at(-1).t)+1;
  this.render();
 }
 moveReplay(n){if(this.replaySource)this.seekReplay(Math.max(0,Math.min(this.replaySource.length-1,this.replayAt+n)));}
 toggleReplay(){
  if(!this.replaySource)return;
  if(this.replayTimer!==null){clearInterval(this.replayTimer);this.replayTimer=null;this.updateControls();return;}
  this.replayTimer=setInterval(()=>{
   if(this.disposed||!this.host.isConnected||!this.replaySource||this.replayAt===this.replaySource.length-1){
    clearInterval(this.replayTimer);this.replayTimer=null;this.updateControls();return;
   }this.moveReplay(1);
  },500);this.updateControls();
 }
 endReplay({restore=true}={}){
  if(this.replayTimer!==null){clearInterval(this.replayTimer);this.replayTimer=null;}
  const was=this.replaySource;this.replayAt=null;this.replaySource=null;
  if(was&&restore){if(this.masterMinutes&&this.minuteMode)this.projectMinutes(true);
   else if(this.fullBars){this.bars=this.fullBars;this.offset=0;this.totalSlots=this.slotDistance(this.bars[0].t,this.bars.at(-1).t)+1;this.render();}}
  if(was&&restore){this.refreshResearch();this.refreshIndicators();}
  this.updateControls();
 }
 beginDrawing(kind){if(!this.stored||!Object.hasOwn(DESK_DRAWING_ANCHORS,kind))return;this.drawMode=kind;this.anchor=null;}
 toggleGPU(){this.stopLiveMotion();this.gpuWanted=!this.gpuWanted;this.render();}
 gpuCandles(bars,x,y,w,h,slot){
  if(!this.gpuWanted)return false;
  try{
   if(!this.gpu){
    const canvas=document.createElement('canvas');
    const gl=canvas.getContext('webgl',{alpha:true,antialias:false,failIfMajorPerformanceCaveat:true});
    if(!gl){this.gpuWanted=false;return false;}
    canvas.className='gb-chart-gpu';this.plot.insertBefore(canvas,this.svg);
    this.gpu={canvas,gl};
    canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();canvas.hidden=true;this.gpuWanted=false;this.render();});
   }
   const {canvas,gl}=this.gpu;if(gl.isContextLost())return false;
   const dpr=Math.min(2,Math.max(1,window.devicePixelRatio||1)),ww=Math.round(w*dpr),hh=Math.round(h*dpr);
   if(canvas.width!==ww)canvas.width=ww;if(canvas.height!==hh)canvas.height=hh;
   canvas.hidden=false;gl.viewport(0,0,ww,hh);gl.disable(gl.SCISSOR_TEST);
   gl.clearColor(...deskChartPalette().gpuBackground);gl.clear(gl.COLOR_BUFFER_BIT);gl.enable(gl.SCISSOR_TEST);
   const fill=(a,b,c,d)=>{const left=Math.max(0,Math.round(a*dpr)),right=Math.min(ww,Math.round(c*dpr)),top=Math.max(0,Math.round(b*dpr)),bottom=Math.min(hh,Math.round(d*dpr));if(right>left&&bottom>top){gl.scissor(left,hh-bottom,right-left,bottom-top);gl.clear(gl.COLOR_BUFFER_BIT);}};
   for(const b of bars){const xx=x(b.t),bw=Math.max(1,Math.min(16,slot*.68));
    if(b.c>=b.o)gl.clearColor(.031,.6,.506,1);else gl.clearColor(.949,.212,.271,1);
    fill(xx-.5,y(b.h),xx+.5,Math.max(y(b.h)+1,y(b.l)));
    const top=Math.min(y(b.o),y(b.c));fill(xx-bw/2,top,xx+bw/2,Math.max(top+1,y(b.o),y(b.c)));
   }
   gl.disable(gl.SCISSOR_TEST);return true;
  }catch(_){this.gpuWanted=false;return false;}
 }
 clamp(){this.offset=Math.max(0,Math.min(this.offset,Math.max(0,this.totalSlots-this.count)));}
 zoom(factor){this.stopLiveMotion();this.count=Math.max(8,Math.min(240,Math.round(this.count*factor)));this.clamp();this.render();}
 pan(n){this.stopLiveMotion();this.offset+=n;this.clamp();this.render();}
 scheduleRender(immediate=false){
  if(immediate||performance.now()-this.lastPaint>=100){this.render();return;}
  if(this.paintTimer===null)this.paintTimer=setTimeout(()=>{
   this.paintTimer=null;
   if(this.host.isConnected)this.render();
  },Math.max(0,100-(performance.now()-this.lastPaint)));
 }
 // Only the dedicated read-only diagnostic enables local timeframe switching.
 // Run/ledger marker charts retain their existing exact source interval.
 enableMinuteTimeframes(interval=60){
  if(!DESK_CHART_TIMEFRAMES.includes(interval))throw Error('Unsupported chart timeframe');
  this.minuteMode=true;this.displayInterval=interval;
 }
 setDisplayStyle(style){
  if(!this.styleSelect||!Object.hasOwn(DESK_DRAW_STYLES,style)||this.disposed)return false;
  if(style===this.displayStyle)return true;
  this.stopLiveMotion();this.liveGeometry=null;this.displayCache=null;
  this.displayStyle=style;this.render();return true;
 }
 drawingBars(){
  if(this.displayStyle!=='heikin_ashi')return this.bars;
  const saved=this.displayCache;
  if(saved?.raw===this.bars&&saved.identity===this.identity&&saved.step===this.step)return saved.bars;
  const bars=deskHeikinAshiDrawing(this.bars,this.step);
  this.displayCache={raw:this.bars,identity:this.identity,step:this.step,bars};return bars;
 }
 setTimeframe(interval){
  if(!this.minuteMode||!DESK_CHART_TIMEFRAMES.includes(interval))return false;
  if(interval!==this.displayInterval){this.stopLiveMotion();this.liveGeometry=null;}
  this.displayInterval=interval;
  if(!this.masterMinutes)return false;
  if(this.replaySource){this.step=interval*1000;this.seekReplay(this.replayAt);return true;}
  this.refreshIndicators();this.projectMinutes(true);this.refreshResearch();return true;
 }
 projectMinutes(immediate=false){
  const step=this.displayInterval*1000,bars=this.timeframeCache.get(this.displayInterval)||aggregateDeskMinutes(this.masterMinutes,this.displayInterval);
  const id=JSON.stringify([this.masterIdentity,this.displayInterval]);
  const previousEnd=this.bars.at(-1)?.t-this.offset*(this.step||step);
  if(id!==this.identity){
   const sameSource=this.identity&&this.identity.startsWith('['+JSON.stringify(this.masterIdentity)+',');
   this.offset=sameSource&&this.offset>0&&Number.isFinite(previousEnd)?Math.max(0,Math.round((bars.at(-1).t-previousEnd)/step)):0;
   this.hover=null;
  }else if(this.offset>0&&this.bars.length)this.offset+=Math.max(0,Math.round((bars.at(-1).t-this.bars.at(-1).t)/step));
  const changed=id!==this.identity;this.identity=id;this.step=step;this.bars=bars;
  this.totalSlots=Math.round((bars.at(-1).t-bars[0].t)/step)+1;this.clamp();
  const signature=JSON.stringify([id,bars]);
  if(immediate||signature!==this.signature){this.signature=signature;this.publishCurrentLiveBar();this.scheduleRender(immediate||changed);}
 }
 dispose(){
  if(this.disposed)return;
  this.clearData();this.disposed=true;this.indicatorCatalogueAbort?.abort();this.indicatorCatalogueAbort=null;
  document.removeEventListener('visibilitychange',this.onMotionVisibility);
  document.removeEventListener('visibilitychange',this.onResearchVisibility);
  document.removeEventListener('gb-chart-theme-change',this.onChartThemeChange);
  this.motionMedia?.removeEventListener?.('change',this.onMotionPreference);this.resizeObserver?.disconnect();this.resizeObserver=null;
  this.host.classList.remove('gb-chart-expanded');
  if(this.viewFrame!==null){cancelAnimationFrame(this.viewFrame);this.viewFrame=null;}
  if(this.gpu){const {gl,canvas}=this.gpu;this.gpu=null;canvas.remove();gl.getExtension('WEBGL_lose_context')?.loseContext();}
  for(const el of [this.toolbar,this.info,this.layers,this.plot,this.measurements,this.indicatorDetails,this.indicatorPanes])el?.remove();
 }
 slotDistance(first,last){
  return this.calendarFrame==='monthly'?deskMonthOrdinal(last)-deskMonthOrdinal(first):Math.round((last-first)/this.step);
 }
 clearData(){
  this.calendarFrame=null;this.calendarStudyInput=null;
  this.stopLiveMotion();this.liveGeometry=null;this.liveMotionSource=null;this.displayCache=null;
  this.researchInput=null;this.researchClosed=null;this.researchClosedRevision=null;this.runLayerMode=null;this.builderSignals=null;this.markerMinuteTimes=null;this.indicatorOrigin=null;this.cancelResearch();this.cancelIndicators({redraw:false});
  this.endReplay({restore:false});this.bars=[];this.markers=[];this.projectAnchor=null;this.linkedTime=null;
  this.masterMinutes=null;this.masterIdentity=null;this.masterSignature=null;this.timeframeCache.clear();this.fullBars=null;
  this.signature=null;this.inputSignature=null;this.replayChanged=false;this.identity='';this.render();
 }
 update(result){
  if(this.disposed)return;
  if(!result){this.clearData();return;}
  const data=result.chart,frame=result.stored_history===true&&!data?.current?result.stored_period:null;
  const step=frame==='monthly'?null:Number(result.interval_seconds)*1000;
  if(!data||!Array.isArray(data.closed)||(!data.current&&result.run_checkpoint!==true&&result.stored_history!==true)||
     !(frame||[60000,300000,900000,3600000].includes(step)||(result.stored_history===true&&step===DESK_DAY_MS))){this.clearData();return;}
  const id=JSON.stringify([result.instrument,frame||result.interval_seconds,data.generation,
   result.run_checkpoint===true?[result.run_id,result.execution_mode,result.data_account_id,result.execution_account_id]:null]);
  const oldLast=this.bars.at(-1)?.t;
  const bars=frame?deskStoredPeriodRows(data.closed,frame):deskDecodeBars([...data.closed,...(data.current?[data.current]:[])],step);
  if(!bars?.length){this.clearData();return;}
  const liveBoundary=this.setLiveMotionSource(result,data,id,bars);
  const stored=result.stored_history===true;
  const inputSignature=stored?JSON.stringify([id,bars,this.sma,result.evidence_sha256??null]):null;
  if(stored&&this.replaySource&&inputSignature===this.inputSignature)return;
  this.replayChanged=stored&&(Boolean(this.replaySource)||this.replayChanged&&inputSignature===this.inputSignature);
  this.inputSignature=inputSignature;this.stored=stored;this.calendarFrame=frame;
  if(!stored)this.sma=[];
  this.markers=[];this.endReplay({restore:false});
  this.calendarStudyInput=stored&&!data.current?result.calendar_study_input??null:null;
  this.indicatorOrigin=id;this.setResearchInput(result,data,bars,step);this.setBuilderSignals(result,bars,step);
  if(this.minuteMode&&step===60000&&(result.run_checkpoint!==true||this.liveRunTimeframes&&this.runLayerMode==='live')){
   const signature=JSON.stringify([id,bars]);
   if(signature!==this.masterSignature){
    // Reuse unchanged earlier buckets across current-minute revisions and
    // append-only updates. Rebuild bounded caches after an identity/rollover.
    this.timeframeCache=prepareDeskTimeframes(this.masterMinutes,this.timeframeCache,bars,this.masterIdentity===id);
    this.masterMinutes=bars;this.masterIdentity=id;this.masterSignature=signature;
   }
   const nextMarkers=deskRunMarkers(result),layerSignature=JSON.stringify([nextMarkers,this.builderSignals]);
   const changedLayer=this.layerSignature!==layerSignature;this.layerSignature=layerSignature;this.markers=nextMarkers;
   this.markerMinuteTimes=result.run_checkpoint===true?new Set(bars.map(b=>b.t)):null;
   this.fullBars=bars;this.instrument=result.instrument;this.refreshIndicators();this.projectMinutes(liveBoundary||changedLayer);this.refreshResearch();this.updateLayerLegend();return;
  }
  // An older non-minute diagnostic cannot supply finer candles. Render the
  // actual interval and discard any previously cached master observations.
  this.masterMinutes=null;this.masterIdentity=null;this.masterSignature=null;this.timeframeCache.clear();this.fullBars=bars;
  const changedIdentity=id!==this.identity;
  if(changedIdentity){this.identity=id;this.offset=0;this.hover=null;}
  else if(this.offset>0&&oldLast!==undefined)this.offset+=Math.max(0,frame==='monthly'?deskMonthOrdinal(bars.at(-1).t)-deskMonthOrdinal(oldLast):Math.round((bars.at(-1).t-oldLast)/step));
  this.markers=deskRunMarkers(result);
  this.step=step;this.bars=bars;this.instrument=result.instrument;this.totalSlots=this.slotDistance(bars[0].t,bars.at(-1).t)+1;this.clamp();
  const signature=JSON.stringify([id,bars,this.markers,this.builderSignals,this.inputSignature,this.replayChanged]);
  this.refreshResearch();this.refreshIndicators();
  if(signature!==this.signature||liveBoundary){this.signature=signature;this.publishCurrentLiveBar();this.scheduleRender(changedIdentity||liveBoundary);}
 }
 drawingMeasurements(){
  const rows=[];if(this.stored&&this.bars.length)for(const d of this.drawings){
   const m=deskDrawingMath(d,this.bars);if(!m)continue;
   const f=v=>v.toFixed(4),scope=' · observed candle ranges only';
   if(m.kind==='horizontal')rows.push('Horizontal price: '+f(m.price)+' · touches '+m.touches+'/'+m.observed+scope);
   else if(m.kind==='vertical')rows.push('Vertical timestamp: '+new Date(m.time_ms).toISOString());
   else if(m.kind==='trendline')rows.push('Trendline · Δ price '+f(m.delta)+' · Δ % '+f(m.delta_pct)+' · elapsed days '+f(m.days)+' · slope price/day '+f(m.slope_per_day)+' · ratio '+m.ratio.toFixed(6)+' · touches '+m.touches+'/'+m.observed+scope);
   else if(['range','rectangle'].includes(m.kind))rows.push((m.kind==='range'?'Price/date range':'Rectangle zone')+' · Δ price '+f(m.delta)+' · Δ % '+f(m.delta_pct)+' · elapsed days '+f(m.days)+' · low/high '+f(m.low)+' / '+f(m.high)+' · overlap '+m.overlap+'/'+m.observed+' · full candle inside '+m.inside+scope);
   else if(m.kind==='fibonacci')rows.push('Fibonacci retracement · anchor B toward A · '+m.levels.map(x=>(100*x.ratio).toFixed(1)+'%: '+f(x.price)+' (touches '+x.touches+'/'+m.observed+')').join(' · ')+scope);
   else rows.push('Parallel channel · width '+f(m.width)+' price units · signed offset '+f(m.offset)+' · slope price/day '+f(m.slope_per_day)+' · full candle inside '+m.inside+'/'+m.observed+' · boundary touches '+m.touches+scope);
  }
  const text=rows.join(' | ');if(this.measurements.textContent!==text)this.measurements.textContent=text;this.measurements.hidden=!rows.length;
 }
 render(){
  if(this.disposed)return;
  const renderStart=performance.now(),palette=deskChartPalette();
  this.updateControls();this.updateLayerLegend();this.updateIndicatorStatus();this.drawingMeasurements();
  if(this.runFrame)this.runFrame.hidden=!this.masterMinutes;
  const style=this.displayStyle,derived=style==='heikin_ashi',candlestick=style==='candlestick';
  if(this.styleSelect){
   this.styleSelect.value=style;this.styleSelect.disabled=!this.bars.length;
   const caption=derived?'Derived drawing only · observed OHLC and prices remain exact':'';
   if(this.styleCaption.textContent!==caption)this.styleCaption.textContent=caption;
   this.styleCaption.hidden=!derived||!this.bars.length;
  }
  const title=DESK_DRAW_STYLES[style]+(derived?' (derived drawing; observed OHLC remains exact)':'')+
   ' chart with IST time and INR price axes';
  deskSetAttr(this.svg,'aria-label',title);
  deskSetAttr(this.plot,'aria-label',title+'. Drag to pan or use zoom buttons.');
  if(this.viewFrame!==null){cancelAnimationFrame(this.viewFrame);this.viewFrame=null;}
  if(this.paintTimer!==null){clearTimeout(this.paintTimer);this.paintTimer=null;}
  this.lastPaint=performance.now();
  const svg=this.svg;if(this.gpu)this.gpu.canvas.hidden=true;
  if(!this.bars.length){this.nodes.clear();svg.replaceChildren();svg.style.display='none';this.info.textContent='No recent observation';this.onStoredViewport?.(null);return;}
  svg.style.display='';
  this.layoutWidth=this.plot.clientWidth;
  const w=Math.max(240,Math.floor(this.layoutWidth||320)),h=340,left=8,right=w-74,top=12,bottom=h-28;
  const last=this.bars.at(-1),month=this.calendarFrame==='monthly';
  const endSlot=month?deskMonthOrdinal(last.t)-this.offset:null;
  const startSlot=month?endSlot-this.count+1:null;
  const end=month?deskMonthTime(endSlot):last.t-this.offset*this.step;
  const start=month?deskMonthTime(startSlot):end-(this.count-1)*this.step;
  const tAt=i=>month?deskMonthTime(startSlot+i):start+i*this.step;
  const bars=this.bars.filter(b=>b.t>=start&&b.t<=end),slot=(right-left)/this.count;this.slot=slot;
  this.onStoredViewport?.(this.stored&&!this.minuteMode&&!month&&this.step===DESK_DAY_MS?{startMs:start,endMs:end}:null);
  const price=deskChartPrice;
  const time=t=>this.stored&&(month||this.step>=DESK_DAY_MS)?(month?'Month of ':this.step===DESK_WEEK_MS?'Week of ':'')+new Date(t).toISOString().slice(0,month?7:10):this.timeFormat.format(new Date(t));
  const info=b=>{this.infoAuthority=b.t;this.info.textContent=this.exactBarInfo(b);};
  info(last);
  const viewBox='0 0 '+w+' '+h;if(svg.getAttribute('viewBox')!==viewBox)svg.setAttribute('viewBox',viewBox);
  const used=new Set();let ordinal=0,previous=null;
  const add=(tag,attrs,text,key=null)=>{
   const id=tag+':'+(key===null?'ordinal-'+ordinal++:key);
   let el=this.nodes.get(id);
   if(!el){el=document.createElementNS(svg.namespaceURI,tag);this.nodes.set(id,el);}
   used.add(id);
   for(const k of el.getAttributeNames())if(!Object.prototype.hasOwnProperty.call(attrs,k))el.removeAttribute(k);
   for(const [k,v] of Object.entries(attrs)){const value=String(v);if(el.getAttribute(k)!==value)el.setAttribute(k,value);}
   if(text!==undefined&&el.textContent!==text)el.textContent=text;
   const next=previous?previous.nextSibling:svg.firstChild;
   if(el!==next)svg.insertBefore(el,next);
   previous=el;return el;
  };
  const finish=()=>{for(const [id,el] of this.nodes)if(!used.has(id)){el.remove();this.nodes.delete(id);}};
  const background=add('rect',{width:w,height:h,fill:palette.bg});
  if(!bars.length){if(this.profileStatus&&!this.profileStatus.hidden)this.profileStatus.textContent='No volume observations in this window.';add('text',{x:left+8,y:40,fill:palette.text,'font-size':12},'No observations in this window');finish();return;}
  // Include raw highs/lows in the scale regardless of style; fill/Builder/
  // AI marks and the current-price badge always refer to observed bars.
  const visual=derived?this.drawingBars().filter(b=>b.t>=start&&b.t<=end):bars;
  const limits=derived?[...bars,...visual]:bars;
  const studies=this.visibleIndicatorStudies(bars);
  const priceStudies=studies.filter(s=>s.item.spec.pane==='price'), studyPrices=priceStudies.flatMap(s=>
   s.lines.filter(line=>line.meta.kind!=='event').flatMap(line=>line.points.map(p=>p.v)));
  const low=Math.min(...limits.map(b=>b.l),...studyPrices),high=Math.max(...limits.map(b=>b.h),...studyPrices),pad=Math.max((high-low)*.09,high*.0001,.000001),lo=low-pad,hi=high+pad;
  const x=t=>left+((month?deskMonthOrdinal(t)-startSlot:(t-start)/this.step)+.5)*slot,y=p=>top+(hi-p)/(hi-lo)*(bottom-top);
  const line=(x1,y1,x2,y2,color,dash,key=null,extra={})=>add('line',{x1,y1,x2,y2,stroke:color,'stroke-dasharray':dash||'none',...extra},undefined,key);
  const label=(x,y,s,color=palette.text)=>add('text',{x,y,fill:color,'font-size':10,'font-family':'system-ui,sans-serif'},s);
  for(let i=0;i<=5;i++){const p=hi-i*(hi-lo)/5,yy=y(p);line(left,yy,right,yy,palette.grid);label(right+5,yy+3,price(p));}
  const ticks=w<480?2:4;for(let i=0;i<ticks;i++){const t=tAt(Math.round(i*(this.count-1)/ticks)),xx=x(t);line(xx,top,xx,bottom,palette.grid);label(Math.max(left,xx-16),bottom+15,time(t));}
  line(right,top,right,bottom,palette.edge);line(left,bottom,right,bottom,palette.edge);
  this.projectAnchor=(xx,yy)=>xx>=left&&xx<=right&&yy>=top&&yy<=bottom?{time_ms:month?tAt(Math.floor((xx-left)/slot)):Math.round(start+((xx-left)/slot-.5)*this.step),price:Math.round((hi-(yy-top)/(bottom-top)*(hi-lo))*10000)/10000}:null;
  const liveKey=this.liveMotionKey(last),prior=this.liveGeometry;
  if(prior?.key!==liveKey){this.stopLiveMotion();this.liveGeometry=null;}
  const gpu=candlestick&&this.gpuCandles(liveKey?bars.filter(b=>b.t!==last.t):bars,x,y,w,h,slot);
  if(gpu)background.setAttribute('fill','transparent');else if(this.gpu)this.gpu.canvas.hidden=true;
  let overlay=null;
  if(style==='line'){
   let segment=[];
   const drawSegment=()=>{
    if(!segment.length)return;
    const first=segment[0],key='close-'+first.t,drawing={'data-close-line':first.t,stroke:palette.closeLine,'stroke-width':1.75};
    if(segment.length===1)add('circle',{...drawing,cx:x(first.t),cy:y(first.c),r:1.8,fill:palette.closeLine},undefined,key);
    else add('polyline',{...drawing,points:segment.map(b=>x(b.t)+','+y(b.c)).join(' '),fill:'none',
                         'stroke-linejoin':'round'},undefined,key);
    segment=[];
   };
   for(const b of bars){
    if(segment.length&&!deskAdjacent(segment.at(-1),b,this.step))drawSegment();
    segment.push(b);
   }
   drawSegment();
  }else for(const b of visual){
   const current=liveKey&&b.t===last.t;
   if(gpu&&!current)continue;
   const xx=x(b.t),color=b.c>=b.o?'#089981':'#f23645',bw=Math.max(1,Math.min(16,slot*.68));
   const points=current&&prior?.key===liveKey?prior.visual:[b.o,b.h,b.l,b.c].map(y);
   const [open,high,low,close]=points;
   if(style==='ohlc'){
    const d='M '+xx+' '+high+' V '+low+' M '+(xx-bw/2)+' '+open+' H '+xx+' M '+xx+' '+close+' H '+(xx+bw/2);
    add('path',{'data-ohlc-bar':b.t,...(b.periodStart?{'data-period-start':b.periodStart,'data-period-end':b.periodFinish}:{}),d,stroke:color,'stroke-width':1.35,fill:'none'},undefined,'ohlc-'+b.t);
    continue;
   }
   const wick=line(xx,high,xx,low,color,null,'wick-'+b.t);
   const body=add('rect',{[derived?'data-heikin-ashi':'data-candle']:b.t,...(b.periodStart?{'data-period-start':b.periodStart,'data-period-end':b.periodFinish}:{}),x:xx-bw/2,y:Math.min(open,close),width:bw,height:Math.max(1,Math.abs(close-open)),fill:color},undefined,'candle-'+b.t);
   if(current)overlay={key:liveKey,wick,body,visual:points,target:prior?.key===liveKey?prior.target:points,
     revision:prior?.key===liveKey?prior.revision:this.liveMotionSource.revision,project:p=>Math.max(top,Math.min(bottom,y(p)))};
  }
  if(this.profileEnabled&&this.stored&&this.profileStatus){
   const p=deskCloseVolumeProfile(bars);
   this.profileStatus.textContent=(p.known?p.known+' of '+bars.length+' visible candles report volume · total '+p.total.toString():'Reported volume unavailable')+
    ' · candle-close buckets, not traded-price volume'+(p.missing?' · '+p.missing+' volume missing':'');
   if(p.total>0n){
    const max=p.bins.reduce((m,b)=>b.volume>m?b.volume:m,0n),maxWidth=Math.max(10,Math.min(100,(right-left)*.28));
    for(const [i,b] of p.bins.entries()){
     if(b.volume===0n)continue;
     const bw=maxWidth*Number(b.volume)/Number(max),yy=Math.max(top,Math.min(bottom-2,y(b.hi))),hh=Math.max(2,Math.min(bottom-yy,y(b.lo)-yy));
     add('rect',{'data-volume-profile-bin':i,'data-reported-volume':b.volume,'data-close-low':b.lo,'data-close-high':b.hi,
      x:right-bw,y:yy,width:bw,height:hh,fill:palette.closeLine,opacity:.38,'pointer-events':'none',
      'aria-label':'Observed candle-close bucket '+price(b.lo)+' to '+price(b.hi)+': '+b.volume.toString()},undefined,'volume-profile-'+i);
    }
    label(left+3,top+10,'Close-binned volume (approx.)',palette.text);
   }
  }
  for(const {item,lines} of priceStudies)for(const studyLine of lines)drawDeskStudyLine(add,item,studyLine,x,y,this.step,{slot,
    eventY:(bar,id)=>id.startsWith('bearish')?Math.max(top+6,y(bar.h)-14):Math.min(bottom-6,y(bar.l)+14)});
  this.renderIndicatorPanes(studies,{w,left,right,x,start,end,slot});
  if(this.stored){
   for(const [key,color] of [['sma20',palette.sma20],['sma50',palette.sma50]]){
    const pts=this.sma.filter(b=>b.t>=start&&b.t<=end&&b[key]!=null&&Number.isFinite(Number(b[key]))&&Number(b[key])>=lo&&Number(b[key])<=hi);
    if(pts.length>1)add('polyline',{points:pts.map(b=>x(b.t)+','+y(Number(b[key]))).join(' '),fill:'none',stroke:color,'stroke-width':1.5,'data-indicator':key});
   }
   const segment=(a,b,offset,key,kind)=>{
    const slope=(b.price-a.price)/(b.time_ms-a.time_ms),loT=Math.max(start,Math.min(a.time_ms,b.time_ms)),hiT=Math.min(end,Math.max(a.time_ms,b.time_ms));
    if(hiT<loT)return;
    const p=t=>a.price+offset+(t-a.time_ms)*slope;
    let ta=loT,tb=hiT;
    if(slope!==0){const v1=a.time_ms+(lo-a.price-offset)/slope,v2=a.time_ms+(hi-a.price-offset)/slope;ta=Math.max(ta,Math.min(v1,v2));tb=Math.min(tb,Math.max(v1,v2));}
    if(tb>=ta&&p(ta)>=lo-1e-7&&p(ta)<=hi+1e-7&&p(tb)>=lo-1e-7&&p(tb)<=hi+1e-7)line(x(ta),y(p(ta)),x(tb),y(p(tb)),palette.drawing,null,key,{"data-drawing-kind":kind});
   };
   for(const [i,d] of this.drawings.entries()){
    if(!deskDrawingValid(d))continue;
    const [a,b,c]=d.anchors,key='drawing-'+i;
    if(d.kind==='horizontal'&&a.price>=lo&&a.price<=hi)line(left,y(a.price),right,y(a.price),palette.drawing,'5 3',key,{'data-drawing-kind':d.kind});
    if(d.kind==='vertical'&&a.time_ms>=start&&a.time_ms<=end)line(x(a.time_ms),top,x(a.time_ms),bottom,palette.drawing,'5 3',key,{'data-drawing-kind':d.kind});
    if(d.kind==='trendline')segment(a,b,0,key,d.kind);
    if(d.kind==='channel'){
     const offset=c.price-(a.price+(b.price-a.price)/(b.time_ms-a.time_ms)*(c.time_ms-a.time_ms));
     segment(a,b,0,key+'-base',d.kind);segment(a,b,offset,key+'-parallel',d.kind);
    }
    if(['range','rectangle','fibonacci'].includes(d.kind)){
     const ta=Math.max(start,Math.min(a.time_ms,b.time_ms)),tb=Math.min(end,Math.max(a.time_ms,b.time_ms));
     if(tb<ta)continue;
     if(d.kind==='fibonacci')for(const ratio of DESK_FIB_RATIOS){
      const level=b.price+(a.price-b.price)*ratio;
      if(level>=lo&&level<=hi){line(x(ta),y(level),x(tb),y(level),palette.drawing,'3 2',key+'-fib-'+ratio,{'data-drawing-kind':d.kind,'data-fib-ratio':ratio});label(x(ta)+2,y(level)-2,(100*ratio).toFixed(1)+'% '+level.toFixed(4),palette.drawing);}
     }else{
      const p1=Math.max(lo,Math.min(a.price,b.price)),p2=Math.min(hi,Math.max(a.price,b.price));
      if(p2>=p1)add('rect',{x:x(ta),y:y(p2),width:Math.max(1,x(tb)-x(ta)),height:Math.max(1,y(p1)-y(p2)),fill:palette.drawing,'fill-opacity':.08,stroke:palette.drawing,'stroke-dasharray':d.kind==='range'?'4 2':'none','data-drawing-kind':d.kind},undefined,key);
     }
    }
   }
  }
  for(const m of this.layerVisibility.fills?this.markers:[]){
   const actual=m.source==='groww_order_trade_observation';
   if(actual&&this.markerMinuteTimes&&!this.markerMinuteTimes.has(Math.floor(m.time_ms/60000)*60000))continue;
   const b=bars.find(b=>actual?b.t<=m.time_ms&&m.time_ms<b.t+this.step:b.t===m.time_ms);if(!b)continue;
   const xx=actual?x(b.t)+(m.time_ms-b.t)/this.step*slot-slot/2:x(b.t);
   const color=m.kind==='entry'?palette.entry:m.kind==='partial'?palette.partial:palette.exit;
   const yy=Math.max(top+6,y(b.h)-10);
   const dot=add('circle',{[actual?'data-actual-marker':'data-model-marker']:m.kind,cx:xx,cy:yy,r:4,fill:color,stroke:palette.bg});
   const tip=dot.firstElementChild||document.createElementNS(svg.namespaceURI,'title');const description=(actual?'Actual broker fill ':'Paper model ')+m.kind+' · '+m.contract_label+' · Qty '+m.quantity+' · Premium ₹'+m.premium+(actual?' · '+new Date(m.time_ms).toISOString():'');if(tip.textContent!==description)tip.textContent=description;if(!tip.parentNode)dot.append(tip);
  }
  if(this.layerVisibility.builder)for(const event of this.exactBuilderSignals()||[]){
   const b=bars.find(b=>b.t===event.time_ms);if(!b)continue;
   const xx=x(b.t),yy=Math.min(bottom-8,y(b.l)+11);
   const marker=add('polygon',{points:`${xx},${yy-5} ${xx+5},${yy} ${xx},${yy+5} ${xx-5},${yy}`,fill:palette.builder,stroke:palette.builderEdge,'data-builder-signal':event.kind});
   const tip=marker.firstElementChild||document.createElementNS(svg.namespaceURI,'title');
   const description='Builder entry rule · case '+(event.case_index+1)+' · '+event.interval_seconds/60+'m bar closed '+this.timeFormat.format(event.bar_close_ms)+' IST · not a fill';
   if(tip.textContent!==description)tip.textContent=description;if(!tip.parentNode)marker.append(tip);
  }
  const research=this.researchResult,reading=research?.signal;
  if(this.researchEnabled&&deskAICondition(reading)&&
   ['observed','partial'].includes(research.state)&&Number.isSafeInteger(reading.candle_ms)){
   const b=bars.find(b=>b.t===reading.candle_ms&&(b.lastMinute??b.t)<=research.anchor_ms);
   if(b){
    const xx=x(b.t),yy=Math.min(bottom-8,y(b.l)+23);
    const marker=add('polygon',{points:`${xx},${yy-5} ${xx+5},${yy} ${xx},${yy+5} ${xx-5},${yy}`,fill:'none',stroke:palette.research,
     'stroke-width':1.6,'data-ai-reading':reading.condition});
    const tip=marker.firstElementChild||document.createElementNS(svg.namespaceURI,'title');
    const description='GB AI research · '+deskAICondition(reading)+' · '+research.timeframe_seconds/60+'m · not a Builder signal or order';
    if(tip.textContent!==description)tip.textContent=description;if(!tip.parentNode)marker.append(tip);
    this.svg.dataset.researchScope='current';
   }
  }
  if(last.t<=end&&last.t>=start){
   const yy=y(last.c),color=last.c>=last.o?'#089981':'#f23645';
   const priceLine=line(left,yy,right,yy,color,'4 3'),priceBadge=add('rect',{x:right,y:yy-9,width:w-right,height:18,fill:color}),priceLabel=label(right+4,yy+3,price(last.c),'#fff');
   if(overlay)Object.assign(overlay,{priceLine,priceBadge,priceLabel});
  }
  this.liveGeometry=overlay;
  if(overlay)this.setLiveGeometryTarget(last);
  else this.stopLiveMotion();
  if(this.hover&&this.hover.x>=left&&this.hover.x<right&&this.hover.y>=top&&this.hover.y<=bottom){
   const {x:xx,y:yy}=this.hover;const t=tAt(Math.floor((xx-left)/slot)),b=bars.find(v=>v.t===t);
   this.onCursor?.(b?t:null);line(xx,top,xx,bottom,palette.cursor,'4 4');line(left,yy,right,yy,palette.cursor,'4 4');
   add('rect',{x:right,y:yy-9,width:w-right,height:18,fill:palette.cursorBadge});label(right+4,yy+3,price(hi-(yy-top)/(bottom-top)*(hi-lo)),'#fff');
   label(Math.min(Math.max(left,xx-38),right-78),bottom+25,time(t),palette.timeText);if(b)info(b);else{this.infoAuthority=null;this.info.textContent='No observation · '+time(t);}
  }else{
   if(this.hover)this.onCursor?.(null);
   const t=this.linkedTime===null?null:month?deskMonthTime(deskMonthOrdinal(this.linkedTime)):this.step===DESK_WEEK_MS?deskWeekStart(this.linkedTime):this.linkedTime;
   const b=bars.find(v=>v.t===t);
   if(b&&this.onCursor){const xx=x(b.t);add('line',{x1:xx,x2:xx,y1:top,y2:bottom,stroke:palette.linked,'stroke-dasharray':'4 4','data-linked-cursor':b.t},undefined,'linked-cursor');info(b);}
  }
  finish();
  this.renderSamples.push(performance.now()-renderStart);if(this.renderSamples.length>256)this.renderSamples.shift();
 }
}
"""
RESEARCH_CLOSE_CHART_JS = r"""
function renderResearchCloseChart(bars,host,cursor,timeframe='daily',onSelect=null,recordedTrade=null){
 host.replaceChildren();cursor.textContent='';
 const period=timeframe==='monthly'||timeframe==='weekly';
 if(!bars?.length){host.textContent=period?'No verified completed periods':'No stored price observations';return;}
 const validated=period?deskStoredPeriodRows(bars,timeframe):null;
 if(period&&!validated){host.textContent='No verified completed periods';return;}
 const labelFor=b=>period?b.period_start:b.day;
 const values=bars.map(b=>Number(b.close));
 if(values.some(v=>!Number.isFinite(v)||v<=0))return;
 // Optional, explicit saved-backtest layer only. Builder timestamps are
 // exchange-local wall coordinates; match each retained mark to its own
 // spot/premium bar, never a nearest candle, live fill or inferred price.
 const recorded=recordedTrade&&['spot','prem'].includes(recordedTrade.scope)&&!period?recordedTrade:null;
 const markNames={in:'entry',part:'partial exit',out:'exit'};
 const markList=recorded&&Array.isArray(recorded.marks)?recorded.marks:[];
 const exactTimes=new Map();
 if(recorded)bars.forEach((b,i)=>{if(Number.isSafeInteger(b.t))exactTimes.set(b.t,exactTimes.has(b.t)?null:i);});
 const marks=[];
 let invalid=0;
 for(const m of markList){
  if(!m||!Object.hasOwn(markNames,m.k)||!Number.isSafeInteger(m.t)||m.t<0||m.t>8640000000000||
     typeof m.p!=='number'||!Number.isFinite(m.p)||m.p<=0){invalid++;continue;}
  const index=exactTimes.get(m.t);
  const title=(recorded.scope==='spot'?'Spot signal-associated ':'Simulated premium ')+markNames[m.k]+
    ' · '+new Date(m.t*1000).toISOString().slice(11,16)+' IST · ₹'+String(m.p);
  marks.push({mark:m,index,title});
 }
 const visibleMarks=marks.filter(m=>Number.isInteger(m.index));
 const scaleValues=values.concat(visibleMarks.map(m=>m.mark.p));
 const low=Math.min(...scaleValues),high=Math.max(...scaleValues),pad=Math.max((high-low)*.1,high*.002);
 const lo=low-pad,hi=high+pad,w=340,h=172,left=9,right=274,top=10,bottom=140;
 const x=i=>left+(right-left)*(bars.length===1?.5:i/(bars.length-1)),y=p=>top+(hi-p)/(hi-lo)*(bottom-top);
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 340 172');svg.setAttribute('role','img');svg.setAttribute('aria-label',recorded?'Saved historical '+(recorded.scope==='spot'?'spot signal-associated':'simulated premium')+' chart':'Stored '+timeframe+' close chart');
 const add=(tag,attrs,label)=>{const el=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(label!==undefined)el.textContent=label;svg.append(el);return el;};
 for(let i=0;i<4;i++){const p=hi-(hi-lo)*i/3,yy=y(p);add('line',{x1:left,x2:right,y1:yy,y2:yy,stroke:'#343e50'});add('text',{x:right+4,y:yy+3,fill:'#a8b2c6','font-size':9},p.toFixed(2));}
 let start=0;
 const lineThrough=end=>{
  if(end===start+1)add('circle',{cx:x(start),cy:y(values[start]),r:2,fill:'#21bba0','data-research-period':labelFor(bars[start])});
  else add('polyline',{points:values.slice(start,end).map((v,i)=>x(start+i)+','+y(v)).join(' '),stroke:'#21bba0','stroke-width':2,fill:'none','data-research-period':labelFor(bars[start])});
  start=end;
 };
 for(let i=1;i<bars.length;i++)if(period&&!deskAdjacent(validated[i-1],validated[i],null))lineThrough(i);
 lineThrough(bars.length);
 add('text',{x:left,y:158,fill:'#a8b2c6','font-size':10},labelFor(bars[0]));
 add('text',{x:right-62,y:158,fill:'#a8b2c6','font-size':10},labelFor(bars.at(-1)));
 const vline=add('line',{stroke:'#a8b2c6','stroke-dasharray':'3 3',y1:top,y2:bottom});
 const hline=add('line',{stroke:'#a8b2c6','stroke-dasharray':'3 3',x1:left,x2:right});
 const dot=add('circle',{r:3,fill:'#21bba0',stroke:'#fff'});
 // Historical marks intentionally use their own layer and labels, not
 // the Paper/Live renderer's data-actual-marker or execution semantics.
 for(const {mark,index,title} of visibleMarks){
  const palette=deskChartPalette();
  const marker=add('circle',{cx:x(index),cy:y(mark.p),r:mark.k==='part'?5:4,
    fill:mark.k==='in'?palette.entry:mark.k==='part'?palette.partial:palette.exit,
    stroke:palette.bg,'stroke-width':1.5,'data-backtest-scope':recorded.scope,
    'data-backtest-marker':mark.k,'data-backtest-time':mark.t,'data-backtest-price':mark.p,
    role:'img','aria-label':title});
  const tooltip=document.createElementNS(svg.namespaceURI,'title');tooltip.textContent=title;marker.append(tooltip);
 }
 let selected=bars.length-1;
 function select(i,commit=false){selected=i;const b=bars[i],xx=x(i),yy=y(values[i]);for(const k of ['x1','x2'])vline.setAttribute(k,xx);for(const k of ['y1','y2'])hline.setAttribute(k,yy);dot.setAttribute('cx',xx);dot.setAttribute('cy',yy);cursor.textContent=(period?b.period_start+' to '+b.period_end+' (exclusive)':b.day)+' · O '+b.open+' H '+b.high+' L '+b.low+' C '+b.close+' · Volume '+(b.volume??'Unavailable');if(commit&&onSelect)onSelect(b,i);}
 svg.addEventListener('pointermove',e=>{const rect=svg.getBoundingClientRect(),xx=(e.clientX-rect.left)*w/rect.width;select(Math.max(0,Math.min(bars.length-1,Math.round((xx-left)/(right-left)*(bars.length-1)))));});
 if(onSelect){
  svg.tabIndex=0;svg.setAttribute('aria-label','Stored close chart; click a point or use Left and Right to inspect evidence');
  svg.addEventListener('click',e=>{const rect=svg.getBoundingClientRect(),xx=(e.clientX-rect.left)*w/rect.width;select(Math.max(0,Math.min(bars.length-1,Math.round((xx-left)/(right-left)*(bars.length-1)))),true);});
  svg.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();select(e.key==='Home'?0:e.key==='End'?bars.length-1:Math.max(0,Math.min(bars.length-1,selected+(e.key==='ArrowLeft'?-1:1))),true);});
 }
 host.append(svg);
 if(recorded){
  const description=document.createElement('p');
  description.textContent=(recorded.scope==='spot'?'Stored signal-associated spot marks (not fills)':'Stored simulated premium marks (not broker fills)')+
    ' · Entry / partial exit / exit · '+visibleMarks.length+' of '+markList.length+' plotted.';
  host.append(description);
  if(marks.length){
   const list=document.createElement('ul');list.setAttribute('aria-label','Exact retained historical markers');
   for(const m of marks){
    const item=document.createElement('li');
    item.textContent=m.title+(Number.isInteger(m.index)?'':' · Not plotted: exact recorded bar unavailable');
    list.append(item);
   }
   host.append(list);
  }
  if(invalid){const note=document.createElement('p');note.textContent=invalid+' invalid retained marker(s) not plotted.';host.append(note);}
  if(!markList.length){const note=document.createElement('p');note.textContent='No retained markers for this pane.';host.append(note);}
 }
 select(bars.length-1,Boolean(onSelect));return i=>select(i,true);
}
"""

CHART_CSS = """#chartView{background:#131722;border:1px solid #343b49;border-radius:8px;color:#d1d4dc;overflow:hidden}.gb-chart-toolbar{display:flex;gap:4px;padding:6px;flex-wrap:wrap}.gb-chart-toolbar button,.gb-chart-toolbar select{background:#242936;border:1px solid #394052;color:#d1d4dc;padding:5px 12px;margin:0}.gb-chart-info{font:12px system-ui,sans-serif;min-height:30px;padding:4px 8px;overflow-wrap:anywhere}.gb-chart-plot{touch-action:none;cursor:crosshair;outline-offset:-2px}.gb-chart-plot{position:relative}.gb-chart-plot svg{display:block;position:relative}.gb-chart-gpu{position:absolute;inset:0;width:100%;height:340px;pointer-events:none}.gb-chart-gpu[hidden]{display:none}.gb-chart-toolbar input[type=range]{max-width:150px;min-width:60px}.gb-chart-toolbar output{font-size:11px;align-self:center}.gb-chart-style-caption,.gb-chart-volume-profile-caption{color:#bfd7ee;max-width:100%;overflow-wrap:anywhere}.gb-chart-toolbar select{max-width:100%;min-height:34px}.gb-chart-expanded{position:fixed!important;inset:8px!important;z-index:1000;background:#131722;overflow:auto;padding:8px;box-shadow:0 0 0 100vmax #0009}.gb-chart-expanded .gb-chart-plot{min-width:0}.gb-chart-toolbar [hidden],.gb-chart-layers [hidden]{display:none!important}.gb-chart-layers{font:12px system-ui,sans-serif;padding:4px 8px;overflow-wrap:anywhere}.gb-chart-layers summary{color:#a6d8ff;cursor:pointer}.gb-chart-plot svg:not([data-research-scope]) [data-ai-reading]{display:none}.gb-chart-layers p{margin:4px 0}.gb-chart-indicators{margin:5px 6px 0;border:1px solid #343b49;border-radius:6px;padding:6px 8px;font:12px system-ui,sans-serif;color:#d1d4dc}.gb-chart-indicators summary{cursor:pointer;color:#a6d8ff}.gb-indicator-tools{display:flex;gap:5px 8px;flex-wrap:wrap;align-items:baseline;max-width:100%;margin:4px 0}.gb-indicator-tools label{display:flex;gap:5px;align-items:center;max-width:100%;overflow-wrap:anywhere}.gb-indicator-tools input:not([type=checkbox]),.gb-indicator-tools select,.gb-indicator-tools button{flex-shrink:1;min-height:32px;max-width:100%;box-sizing:border-box;color:#d1d4dc;background:#242936;border:1px solid #394052}.gb-indicator-tools input[type=number]{width:58px}.gb-indicator-tools input[type=color]{width:42px}.gb-indicator-tools select{min-width:0}.gb-indicator-settings{min-inline-size:0;margin:7px 0;padding:5px 6px;border:1px solid #394052}.gb-indicator-trace-status{color:#bfd7ee}.gb-indicator-panes section{border-top:1px solid #394052;margin-top:3px}.gb-indicator-panes h4{font:12px system-ui,sans-serif;color:#bfd7ee;margin:5px 8px 0}.gb-indicator-panes svg{display:block}"""

CHART_CSS += r"""
:root[data-quant-chart-theme=light] :is(#chartView,.gb-chart-expanded,.gb-chart-plot,.gb-chart-toolbar,.gb-chart-info,.gb-chart-layers,.gb-chart-indicators,.gb-indicator-panes){
 color:#334155;background-color:#f8fafc;border-color:#94a3b8
}
:root[data-quant-chart-theme=light] :is(.gb-chart-toolbar,.gb-indicator-tools) :is(button,select,input:not([type=checkbox])){
 color:#334155;background:#fff;border-color:#94a3b8
}
:root[data-quant-chart-theme=light] :is(.gb-chart-style-caption,.gb-chart-volume-profile-caption,.gb-chart-layers summary,.gb-chart-indicators summary,.gb-indicator-trace-status,.gb-indicator-panes h4){
 color:#0756a6
}
:root[data-quant-chart-theme=light] :is(.gb-indicator-panes section,.gb-indicator-settings){border-color:#94a3b8}
"""

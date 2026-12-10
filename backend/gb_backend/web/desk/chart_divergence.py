"""Read-only RSI divergence evidence derived from the exact rendered stored chart."""

JS = r"""
function gbStoredChartRsiDivergence(report, selection, viewport, nowMs=Date.now()){
 const dayMs=86400000,wing=2,period=14,maxBars=1200;
 if(!report||!selection||!viewport||!['NSE','BSE'].includes(selection.exchange)||
    typeof selection.symbol!=='string'||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(selection.symbol)||
    report.exchange!==selection.exchange||report.symbol!==selection.symbol||
    report.source!=='stored_yahoo_daily'||report.status!=='stored_history'||
    report.live!==false||report.execution_eligible!==false||!report.instrument?.id||
    !Array.isArray(report.bars)||report.bars.length<period+2*wing+2||report.bars.length>maxBars||
    !Number.isSafeInteger(viewport.startMs)||!Number.isSafeInteger(viewport.endMs)||
    viewport.startMs>viewport.endMs||!Number.isSafeInteger(nowMs)||nowMs<0)return null;
 // Stored daily candles are shown at UTC midnight; the completed-day
 // cutoff is today's IST calendar date, not the browser's local timezone.
 const todayUTC=Math.floor((nowMs+19800000)/dayMs)*dayMs;
 const positive=v=>{
  if(typeof v!=='number'&&(typeof v!=='string'||!/^[0-9]{1,12}(?:\.[0-9]{1,12})?$/.test(v)))return NaN;
  const n=Number(v);return Number.isFinite(n)&&n>0&&n<1e12?n:NaN;
 };
 const bars=[];
 let gain=0,loss=0;
 for(const row of report.bars){
  if(!row||typeof row.day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(row.day))return null;
  const t=Date.parse(row.day+'T00:00:00Z'),previous=bars.at(-1);
  if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==row.day||t>=todayUTC||
      (previous&&t<=previous.t))return null;
  const [open,high,low,close]=['open','high','low','close'].map(k=>positive(row[k]));
  if(![open,high,low,close].every(Number.isFinite)||low>Math.min(open,close)||high<Math.max(open,close))return null;
  const i=bars.length;
  if(previous){
   const change=close-previous.close,g=Math.max(change,0),l=Math.max(-change,0);
   if(i<=period){gain+=g/period;loss+=l/period;}
   else{gain=((period-1)*gain+g)/period;loss=((period-1)*loss+l)/period;}
  }
  bars.push({t,day:row.day,high,low,close,rsi:i>=period&&gain+loss>0?100*gain/(gain+loss):null,
   split:row.stock_splits!==null&&row.stock_splits!==undefined&&Number(row.stock_splits)!==0});
 }
 const last=bars.at(-1);
 // A popup is for a setup on the current chart, not a stale/panned old segment.
 if(todayUTC-last.t>10*dayMs||last.t>viewport.endMs||last.t<viewport.startMs)return null;
 const n=bars.length,candidates=[];
 for(const [field,side] of [['low','bullish'],['high','bearish']]){
  const pivot=[];
  for(let i=period;i+wing<n;i++){
   const p=bars[i];
   if(p.rsi===null||bars[i-wing].t<viewport.startMs||bars[i+wing].t>viewport.endMs)continue;
   const neighbors=bars.slice(i-wing,i+wing+1).filter(b=>b!==p);
   if(neighbors.every(b=>side==='bullish'?p[field]<b[field]:p[field]>b[field]))pivot.push(i);
  }
  const i=pivot.at(-2),j=pivot.at(-1);
  if(i===undefined||j===undefined||n-1-j>5||j-i>30||bars.slice(i-wing,n).some(b=>b.split))continue;
  const left=bars[i],right=bars[j],r1=Math.round(left.rsi*100)/100,r2=Math.round(right.rsi*100)/100;
  // Strict lower-low / higher-high, and matching rounded RSI at these
  // exact price pivots. A flat/tied oscillator is not a divergence.
  if(side==='bullish'?right.low>=left.low||r2<=r1:right.high<=left.high||r2>=r1)continue;
  candidates.push({direction:side,first:{day:left.day,price:left[field],rsi:r1},
   second:{day:right.day,price:right[field],rsi:r2},confirmedDay:bars[j+wing].day,asOfDay:last.day});
 }
 if(!candidates.length)return null;
 candidates.sort((a,b)=>b.second.day.localeCompare(a.second.day));
 if(candidates[0].second.day===candidates[1]?.second.day)return null;
 return {...candidates[0],symbol:report.symbol,exchange:report.exchange,instrumentId:report.instrument.id,
  source:report.source,timeframe:'daily',indicator:'Wilder RSI 14',live:false,executionEligible:false};
}
"""

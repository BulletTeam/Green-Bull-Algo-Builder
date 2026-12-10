"""Read-only swing scenario from the exact open stored daily equity chart."""

JS = r"""
function gbStoredSwingReview(report,member,viewport,nowMs=Date.now()){
 const dayMs=86400000,today=Math.floor((nowMs+19800000)/dayMs)*dayMs;
 const n=report?.bars?.length;
 if(!member||!viewport||!Number.isSafeInteger(nowMs)||!Number.isSafeInteger(viewport.startMs)||
    !Number.isSafeInteger(viewport.endMs)||report?.exchange!==member.exchange||report?.symbol!==member.symbol||
    report.status!=='stored_history'||report.source!=='stored_yahoo_daily'||report.live!==false||
    report.execution_eligible!==false||!report.instrument?.id||!Number.isInteger(n)||n<50||n>1200)return null;
 const rows=[];
 for(const b of report.bars.slice(-70)){
  if(typeof b.day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(b.day)||Number(b.stock_splits||0)!==0)return null;
  const time=Date.parse(b.day+'T00:00:00Z');
  if(!Number.isFinite(time)||new Date(time).toISOString().slice(0,10)!==b.day||
     time>=today||(rows.length&&time<=rows.at(-1).time))return null;
  const prices=['open','high','low','close'].map(k=>{
   const v=b[k];
   return typeof v==='number'||(typeof v==='string'&&/^\d{1,12}(?:\.\d{1,12})?$/.test(v))?Number(v):NaN;
  });
  if(!prices.every(p=>Number.isFinite(p)&&p>0&&p<1e12)||
     prices[2]>Math.min(prices[0],prices[3])||prices[1]<Math.max(prices[0],prices[3]))return null;
  rows.push({time,day:b.day,open:prices[0],high:prices[1],low:prices[2],close:prices[3]});
 }
 const last=rows.at(-1);
 if(last.time<viewport.startMs||last.time>viewport.endMs||today-last.time>7*dayMs)return null;
 const avg=length=>rows.slice(-length).reduce((sum,b)=>sum+b.close,0)/length;
 const bars=rows.slice(-16);
 const atr=bars.slice(-14).reduce((sum,b,i)=>{const prior=bars[i+1].close;return sum+Math.max(b.high-b.low,Math.abs(b.high-prior),Math.abs(b.low-prior));},0)/14;
 const top=[],bottom=[];
 for(let i=Math.max(2,rows.length-32);i<rows.length-2;i++){
  const b=rows[i],window=rows.slice(i-2,i+3);
  if(window[0].time<viewport.startMs||window.at(-1).time>viewport.endMs)continue;
  if(window.every(x=>x===b||b.high>x.high))top.push(b);
  if(window.every(x=>x===b||b.low<x.low))bottom.push(b);
 }
 const high=top.at(-1),low=bottom.at(-1);
 const sma20=avg(20),sma50=avg(50),available={symbol:member.symbol,exchange:member.exchange,
     timeframe:'1D',day:last.day,close:last.close,sma20,sma50,atr,
     high:high?{day:high.day,price:high.high}:null,low:low?{day:low.day,price:low.low}:null,
     source:report.source,executionEligible:false};
 if(!high||!low||!(atr>0)||high.high<=low.low)return {...available,state:'none'};
 const rising=sma20>sma50&&last.close>sma20&&bottom.length>=2&&low.low>bottom.at(-2).low;
 const falling=sma20<sma50&&last.close<sma20&&top.length>=2&&high.high<top.at(-2).high;
 const up=high.high-last.close,down=last.close-low.low;
 if(rising&&up>=0&&up<=0.8*atr)return {...available,state:'watch_up'};
 if(falling&&down>=0&&down<=0.8*atr)return {...available,state:'watch_down'};
 return {...available,state:'none'};
}
"""

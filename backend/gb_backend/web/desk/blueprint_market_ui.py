"""Green Bull market blueprint visualization for genuine archive candles."""
STYLE = """
.qd-candle-up{--gb-candle:#00d084}.qd-candle-down{--gb-candle:#ff4057}
.qd-candle-wick{stroke:var(--gb-candle);stroke-width:1.25}
.qd-candle-body,.qd-candle-volume{fill:var(--gb-candle)}
.qd-candle-volume{opacity:.4}
.qd-plot .qd-volume-key{fill:#a2b4bf;font:12px ui-monospace,monospace}
"""

SCRIPT = r"""
// Return null for a close-only receipt or an invalid candle. The caller can
// show the separately verified close trace; it must never manufacture OHLC.
function quantArchiveCandles(bars){
 if(!Array.isArray(bars)||bars.length<2||bars.length>24)return null;
 const money=/^\d{1,12}(?:\.\d{1,8})?$/;
 const valueFmt=(n)=>n.toLocaleString('en-IN',{maximumFractionDigits:2});
 const exact=bars.map(p=>{
  if(!validQuantObservation(p)||!['open','high','low','close'].every(key=>
    typeof p[key]==='string'&&money.test(p[key])&&Number(p[key])>0))return null;
  const [o,h,l,c]=['open','high','low','close'].map(key=>Number(p[key]));
  if(h<Math.max(o,c)||l>Math.min(o,c)||h<l)return null;
  const volume=typeof p.volume==='string'&&/^\d{1,16}$/.test(p.volume)?Number(p.volume):null;
  return {o,h,l,c,v:Number.isSafeInteger(volume)&&volume>=0?volume:null,at:p.at};
 });
 if(exact.some(p=>!p)||exact.some((p,i)=>i>0&&
  (p.at.slice(0,10)!==exact[0].at.slice(0,10)||Date.parse(p.at)-Date.parse(exact[i-1].at)!==60000)))return null;
 const volumes=exact.filter(p=>p.v!==null), maxVolume=Math.max(0,...volumes.map(p=>p.v));
 const volumePanel=maxVolume>0;
 const w=660,left=12,right=565,top=13,priceEnd=volumePanel?176:215,bottom=237;
 const lo=Math.min(...exact.map(p=>p.l)),hi=Math.max(...exact.map(p=>p.h));
 const pad=Math.max((hi-lo)*.08,hi*.00002,.01), pmin=lo-pad,pmax=hi+pad;
 const py=(n)=>priceEnd-(n-pmin)/(pmax-pmin)*(priceEnd-top);
 const step=(right-left)/exact.length;
 const boxWidth=Math.min(19,Math.max(3,step*.65));
 function node(tag,attrs={},label){
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attrs))n.setAttribute(key,String(value));
  if(label!==undefined)n.textContent=label;
  return n;
 }
 const chart=node('svg',{viewBox:'0 0 '+w+' 260',class:'qd-plot qd-candles',role:'img',
  'aria-label':'Stored one-minute index candlesticks'+(volumePanel?' and recorded volume':'')});
 for(let i=0;i<5;i++){
  const val=pmin+(pmax-pmin)*i/4, y=py(val);
  chart.append(node('line',{x1:left,x2:right,y1:y,y2:y,class:'qd-gridline'}),
   node('text',{x:576,y:y+4,class:'qd-axis'},valueFmt(val)));
 }
 for(let i=0;i<5;i++){
  const x=left+(right-left)*i/4;
  chart.append(node('line',{x1:x,x2:x,y1:top,y2:priceEnd,class:'qd-gridline'}));
 }
 if(volumePanel)chart.append(
  node('line',{x1:left,x2:right,y1:bottom,y2:bottom,class:'qd-gridline'}),
  node('text',{x:576,y:priceEnd+18,class:'qd-volume-key'},'Volume'));
 exact.forEach((p,i)=>{
  const x=left+step*(i+.5), cy=Math.min(py(p.o),py(p.c)),ch=Math.max(1,Math.abs(py(p.o)-py(p.c)));
  const group=node('g',{class:p.c>=p.o?'qd-candle-up':'qd-candle-down','data-archive-candle':i});
  group.append(node('title',{},p.at.slice(11,16)+' IST · O '+valueFmt(p.o)+' · H '+valueFmt(p.h)+
   ' · L '+valueFmt(p.l)+' · C '+valueFmt(p.c)+(p.v===null?'':' · volume '+valueFmt(p.v))),
   node('line',{x1:x,x2:x,y1:py(p.h),y2:py(p.l),class:'qd-candle-wick','vector-effect':'non-scaling-stroke'}),
   node('rect',{x:x-boxWidth/2,y:cy,width:boxWidth,height:ch,class:'qd-candle-body'}));
  if(volumePanel&&p.v!==null&&p.v>0){
   const height=(p.v/maxVolume)*(bottom-priceEnd-8);
   group.append(node('rect',{x:x-boxWidth/2,y:bottom-height,width:boxWidth,height,class:'qd-candle-volume'}));
  }
  chart.append(group);
 });
 chart.append(node('text',{x:left,y:253,class:'qd-axis'},exact[0].at.slice(11,16)),
  node('text',{x:right,y:253,'text-anchor':'end',class:'qd-axis'},exact.at(-1).at.slice(11,16)+' IST'));
 return chart;
}
"""

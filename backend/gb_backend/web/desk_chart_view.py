"""Self-hosted observed candle chart; no external assets or data requests."""
CHART_JS = r"""
class DeskCandleChart {
 constructor(host){
  this.host=host;this.bars=[];this.count=60;this.offset=0;this.hover=null;this.drag=null;this.identity='';this.totalSlots=0;this.slot=1;this.markers=[];
  this.toolbar=document.createElement('div');this.toolbar.className='gb-chart-toolbar';
  this.info=document.createElement('div');this.info.className='gb-chart-info';
  this.plot=document.createElement('div');this.plot.className='gb-chart-plot';this.plot.tabIndex=0;this.plot.setAttribute('aria-label','Candlestick chart. Drag to pan or use zoom buttons.');
  this.host.append(this.toolbar,this.info,this.plot);
  for(const [label,action] of [['−',()=>this.zoom(1.3)],['+',()=>this.zoom(.77)],['←',()=>this.pan(10)],['→',()=>this.pan(-10)],['Latest',()=>{this.offset=0;this.render();}]]){
   const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=action;this.toolbar.append(b);
  }
  this.plot.addEventListener('wheel',e=>{e.preventDefault();this.zoom(e.deltaY>0?1.2:.83);},{passive:false});
  this.plot.addEventListener('pointerdown',e=>{this.drag={x:e.clientX,offset:this.offset};this.plot.setPointerCapture(e.pointerId);});
  this.plot.addEventListener('pointermove',e=>{
   const rect=this.plot.getBoundingClientRect();this.hover={x:e.clientX-rect.left,y:e.clientY-rect.top};
   if(this.drag){this.offset=this.drag.offset+Math.round((e.clientX-this.drag.x)/Math.max(1,this.slot||1));this.clamp();}this.render();
  });
  for(const event of ['pointerup','pointercancel','lostpointercapture'])this.plot.addEventListener(event,()=>{this.drag=null;});
  this.plot.addEventListener('pointerleave',()=>{if(!this.drag){this.hover=null;this.render();}});
  this.plot.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'){e.preventDefault();this.pan(5);}if(e.key==='ArrowRight'){e.preventDefault();this.pan(-5);}});
 }
 clamp(){this.offset=Math.max(0,Math.min(this.offset,Math.max(0,this.totalSlots-this.count)));}
 zoom(factor){this.count=Math.max(8,Math.min(240,Math.round(this.count*factor)));this.clamp();this.render();}
 pan(n){this.offset+=n;this.clamp();this.render();}
 update(result){
  const data=result.chart,step=Number(result.interval_seconds)*1000;
  this.markers=[];
  if(!data||!Array.isArray(data.closed)||(!data.current&&result.run_checkpoint!==true)||![60000,300000,900000,3600000].includes(step)){this.bars=[];this.render();return;}
  const id=JSON.stringify([result.instrument,result.interval_seconds,data.generation]);
  const oldLast=this.bars.at(-1)?.t;
  const bars=[...data.closed,...(data.current?[data.current]:[])].map(b=>({t:Number(b.start_ms),o:Number(b.open),h:Number(b.high),l:Number(b.low),c:Number(b.close)}));
  if(!bars.length||bars.length>1001||bars.some((b,i)=>!Object.values(b).every(Number.isFinite)||b.t%step!==0||b.l<=0||b.l>Math.min(b.o,b.c)||b.h<Math.max(b.o,b.c)||(i&&b.t<=bars[i-1].t))){this.bars=[];this.render();return;}
  if(id!==this.identity){this.identity=id;this.offset=0;this.hover=null;}
  else if(this.offset>0&&oldLast!==undefined)this.offset+=Math.max(0,Math.round((bars.at(-1).t-oldLast)/step));
  if(result.run_checkpoint===true&&Array.isArray(result.markers)){
   const actual=result.execution_mode==='live'&&result.marker_source==='groww_order_trade_observation';
   this.markers=result.markers.filter(m=>(actual?m.source==='groww_order_trade_observation':['paper_model','paper_model_ledger'].includes(m.source))&&['entry','partial','exit'].includes(m.kind)&&Number.isSafeInteger(m.time_ms)).slice(0,400);
  }
  this.step=step;this.bars=bars;this.instrument=result.instrument;this.totalSlots=Math.round((bars.at(-1).t-bars[0].t)/step)+1;this.clamp();this.render();
 }
 render(){
  this.plot.replaceChildren();this.info.textContent='';if(!this.bars.length){this.info.textContent='No recent observation';return;}
  const w=Math.max(240,Math.floor(this.plot.clientWidth||320)),h=340,left=8,right=w-74,top=12,bottom=h-28;
  const last=this.bars.at(-1),end=last.t-this.offset*this.step,start=end-(this.count-1)*this.step;
  const bars=this.bars.filter(b=>b.t>=start&&b.t<=end),slot=(right-left)/this.count;this.slot=slot;
  const price=v=>v.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:4});
  const time=t=>new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',day:'2-digit',month:'short',hourCycle:'h23'}).format(new Date(t));
  const info=b=>this.info.textContent=(this.instrument||[]).join(' · ')+' | O '+price(b.o)+'  H '+price(b.h)+'  L '+price(b.l)+'  C '+price(b.c)+' · Observed OHLC';
  info(last);
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 '+w+' '+h);svg.setAttribute('width','100%');svg.setAttribute('height',String(h));svg.setAttribute('role','img');svg.setAttribute('aria-label','Observed candlestick chart with IST time and INR price axes');
  const add=(tag,attrs,text)=>{const el=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(text!==undefined)el.textContent=text;svg.append(el);return el;};
  add('rect',{width:w,height:h,fill:'#131722'});
  if(!bars.length){add('text',{x:left+8,y:40,fill:'#a0a9bd','font-size':12},'No observations in this window');this.plot.append(svg);return;}
  const low=Math.min(...bars.map(b=>b.l)),high=Math.max(...bars.map(b=>b.h)),pad=Math.max((high-low)*.09,high*.0001,.000001),lo=low-pad,hi=high+pad;
  const x=t=>left+((t-start)/this.step+.5)*slot,y=p=>top+(hi-p)/(hi-lo)*(bottom-top);
  const line=(x1,y1,x2,y2,color,dash)=>add('line',{x1,y1,x2,y2,stroke:color,'stroke-dasharray':dash||'none'});
  const label=(x,y,s,color='#a0a9bd')=>add('text',{x,y,fill:color,'font-size':10,'font-family':'system-ui,sans-serif'},s);
  for(let i=0;i<=5;i++){const p=hi-i*(hi-lo)/5,yy=y(p);line(left,yy,right,yy,'#2a2e39');label(right+5,yy+3,price(p));}
  const ticks=w<480?2:4;for(let i=0;i<ticks;i++){const t=start+Math.round(i*(this.count-1)/ticks)*this.step,xx=x(t);line(xx,top,xx,bottom,'#2a2e39');label(Math.max(left,xx-16),bottom+15,time(t));}
  line(right,top,right,bottom,'#394052');line(left,bottom,right,bottom,'#394052');
  for(const b of bars){const xx=x(b.t),color=b.c>=b.o?'#089981':'#f23645',bw=Math.max(1,Math.min(16,slot*.68));line(xx,y(b.h),xx,y(b.l),color);add('rect',{'data-candle':b.t,x:xx-bw/2,y:Math.min(y(b.o),y(b.c)),width:bw,height:Math.max(1,Math.abs(y(b.c)-y(b.o))),fill:color});}
  for(const m of this.markers){
   const actual=m.source==='groww_order_trade_observation';
   const b=bars.find(b=>actual?b.t<=m.time_ms&&m.time_ms<b.t+this.step:b.t===m.time_ms);if(!b)continue;
   const xx=actual?x(b.t)+(m.time_ms-b.t)/this.step*slot-slot/2:x(b.t);
   const color=m.kind==='entry'?'#6aa9ff':m.kind==='partial'?'#f5c542':'#ef8a9a';
   const yy=Math.max(top+6,y(b.h)-10);
   const dot=add('circle',{[actual?'data-actual-marker':'data-model-marker']:m.kind,cx:xx,cy:yy,r:4,fill:color,stroke:'#131722'});
   const tip=document.createElementNS(svg.namespaceURI,'title');tip.textContent=(actual?'Actual broker fill ':'Paper model ')+m.kind+' · '+m.contract_label+' · Qty '+m.quantity+' · Premium ₹'+m.premium+(actual?' · '+new Date(m.time_ms).toISOString():'');dot.append(tip);
  }
  if(last.t<=end&&last.t>=start){const yy=y(last.c),color=last.c>=last.o?'#089981':'#f23645';line(left,yy,right,yy,color,'4 3');add('rect',{x:right,y:yy-9,width:w-right,height:18,fill:color});label(right+4,yy+3,price(last.c),'#fff');}
  if(this.hover&&this.hover.x>=left&&this.hover.x<right&&this.hover.y>=top&&this.hover.y<=bottom){
   const {x:xx,y:yy}=this.hover;const t=start+Math.floor((xx-left)/slot)*this.step,b=bars.find(v=>v.t===t);
   line(xx,top,xx,bottom,'#8992a5','4 4');line(left,yy,right,yy,'#8992a5','4 4');
   add('rect',{x:right,y:yy-9,width:w-right,height:18,fill:'#394052'});label(right+4,yy+3,price(hi-(yy-top)/(bottom-top)*(hi-lo)),'#fff');
   label(Math.min(Math.max(left,xx-38),right-78),bottom+25,time(t),'#fff');if(b)info(b);else this.info.textContent='No observation · '+time(t);
  }
  this.plot.append(svg);
 }
}
"""
CHART_CSS = """#chartView{background:#131722;border:1px solid #343b49;border-radius:8px;color:#d1d4dc;overflow:hidden}.gb-chart-toolbar{display:flex;gap:4px;padding:6px;flex-wrap:wrap}.gb-chart-toolbar button{background:#242936;border:1px solid #394052;color:#d1d4dc;padding:5px 12px;margin:0}.gb-chart-info{font:12px system-ui,sans-serif;min-height:30px;padding:4px 8px;overflow-wrap:anywhere}.gb-chart-plot{touch-action:none;cursor:crosshair;outline-offset:-2px}.gb-chart-plot svg{display:block}"""

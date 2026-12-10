"""Self-hosted observed candle chart; no external assets or data requests."""
CHART_JS = r"""
// One validated minute layer for all existing desk chart consumers. Reviewed
// split-session anchors take precedence. Unknown sessions remain nominal;
// no absent candles, volume, or completeness are inferred.
const DESK_CHART_TIMEFRAMES=[60,180,300,900,1800,3600];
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
class DeskCandleChart {
 constructor(host,{onCursor}={}){
  this.host=host;this.onCursor=onCursor;this.linkedTime=null;this.bars=[];this.count=60;this.offset=0;this.hover=null;this.drag=null;this.identity='';this.totalSlots=0;this.slot=1;this.markers=[];
  this.toolbar=document.createElement('div');this.toolbar.className='gb-chart-toolbar';
  this.info=document.createElement('div');this.info.className='gb-chart-info';
  this.plot=document.createElement('div');this.plot.className='gb-chart-plot';this.plot.tabIndex=0;this.plot.setAttribute('aria-label','Candlestick chart. Drag to pan or use zoom buttons.');
  this.measurements=document.createElement('div');this.measurements.className='gb-chart-measurements';this.measurements.setAttribute('aria-label','Mathematical drawing measurements');this.measurements.hidden=true;
  this.host.append(this.toolbar,this.info,this.plot,this.measurements);
  this.svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  this.svg.setAttribute('width','100%');this.svg.setAttribute('height','340');this.svg.setAttribute('role','img');
  this.svg.setAttribute('aria-label','Observed candlestick chart with IST time and INR price axes');
  this.svg.style.display='none';this.plot.append(this.svg);
  this.nodes=new Map();this.paintTimer=null;this.lastPaint=-Infinity;this.signature=null;
  this.masterMinutes=null;this.masterIdentity=null;this.displayInterval=null;this.minuteMode=false;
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
    if(!a||this.drawings.length>=32)return;
    if(this.drawMode==='horizontal'){this.rememberDrawing();this.drawings.push({kind:'horizontal',anchors:[a]});this.drawMode=null;}
    else if(!this.anchor)this.anchor=a;
    else if(a.time_ms!==this.anchor.time_ms){this.rememberDrawing();this.drawings.push({kind:'trendline',anchors:[this.anchor,a]});this.anchor=null;this.drawMode=null;}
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
  return this.liveMotionSource&&bar&&bar.t===this.bars.at(-1)?.t&&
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
  return (this.instrument||[]).join(' · ')+' | O '+deskChartPrice(b.o)+'  H '+deskChartPrice(b.h)+'  L '+deskChartPrice(b.l)+'  C '+deskChartPrice(b.c)+(this.stored?' · Stored '+(this.step===DESK_DAY_MS?'daily':this.step===DESK_WEEK_MS?'completed-week observed (coverage unverified)':'minute-derived')+' OHLC · Not live':' · Observed OHLC')+(this.minuteMode&&this.masterMinutes?' · '+(this.step/60000)+'m · '+(b.coverageComplete?'Reviewed grid observed':'Incomplete / unverified'):'')+(b.v!==null&&b.v!==undefined?' · V '+b.v:'')+(this.replaySource?' · Replay':this.replayChanged?' · Replay ended: stored evidence changed':'');
 }
 setLinkedCursor(time){
  if(this.disposed||this.linkedTime===time)return;
  this.linkedTime=time;this.requestViewRender();
 }
 updateStored(result,timeframe='daily'){
  if(result?.live!==false||result?.execution_eligible!==false||!result.instrument?.id||!Array.isArray(result.bars)){this.clearData();return;}
  this.stored=true;this.minuteMode=false;this.linkedTime=null;
  const weekly=timeframe==='weekly',day=s=>Date.parse(s+'T00:00:00Z');
  const bars=weekly?result.chart_weeks:result.bars;
  if(!Array.isArray(bars)||!bars.length){this.clearData();return;}
  this.sma=weekly?[]:(result.chart_sma||[]).map(b=>({t:day(b.day),sma20:b.sma20,sma50:b.sma50}));
  this.update({instrument:[result.exchange,result.symbol],interval_seconds:weekly?604800:86400,
   stored_history:true,stored_weekly:weekly,evidence_sha256:result.evidence_sha256,
   chart:{generation:result.instrument.id,closed:bars.map(b=>({...b,start_ms:day(weekly?b.week_start:b.day)})),current:null}});
 }
 updateStoredMinutes(result){
  if(result?.exchange!=='INDEX'||result?.timeframe!=='intraday'||result?.live!==false||
     result?.execution_eligible!==false||!Array.isArray(result.chart_minutes)){this.clearData();return;}
  this.stored=true;this.enableMinuteTimeframes(this.displayInterval||60);this.sma=[];
  this.update({instrument:['INDEX',result.symbol,result.source],interval_seconds:60,stored_history:true,evidence_sha256:result.evidence_sha256,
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
  this.replaySource=rows;this.replayAt=0;this.seekReplay(0);
 }
 seekReplay(index){
  if(!this.replaySource||!Number.isInteger(index)||index<0||index>=this.replaySource.length)return;
  this.replayAt=index;const rows=this.replaySource.slice(0,index+1);
  this.bars=this.minuteMode?aggregateDeskMinutes(rows,this.displayInterval):rows;
  this.offset=0;this.totalSlots=Math.round((this.bars.at(-1).t-this.bars[0].t)/this.step)+1;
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
   else if(this.fullBars){this.bars=this.fullBars;this.offset=0;this.totalSlots=Math.round((this.bars.at(-1).t-this.bars[0].t)/this.step)+1;this.render();}}
  this.updateControls();
 }
 beginDrawing(kind){if(!this.stored||!['horizontal','trendline'].includes(kind))return;this.drawMode=kind;this.anchor=null;}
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
   gl.clearColor(0.0745,.09,.1333,1);gl.clear(gl.COLOR_BUFFER_BIT);gl.enable(gl.SCISSOR_TEST);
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
 setTimeframe(interval){
  if(!this.minuteMode||!DESK_CHART_TIMEFRAMES.includes(interval))return false;
  if(interval!==this.displayInterval){this.stopLiveMotion();this.liveGeometry=null;}
  this.displayInterval=interval;
  if(!this.masterMinutes)return false;
  if(this.replaySource){this.step=interval*1000;this.seekReplay(this.replayAt);return true;}
  this.projectMinutes(true);return true;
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
  this.clearData();this.disposed=true;
  document.removeEventListener('visibilitychange',this.onMotionVisibility);
  this.motionMedia?.removeEventListener?.('change',this.onMotionPreference);this.resizeObserver?.disconnect();this.resizeObserver=null;
  this.host.classList.remove('gb-chart-expanded');
  if(this.viewFrame!==null){cancelAnimationFrame(this.viewFrame);this.viewFrame=null;}
  if(this.gpu){const {gl,canvas}=this.gpu;this.gpu=null;canvas.remove();gl.getExtension('WEBGL_lose_context')?.loseContext();}
  for(const el of [this.toolbar,this.info,this.plot,this.measurements])el.remove();
 }
 clearData(){
  this.stopLiveMotion();this.liveGeometry=null;this.liveMotionSource=null;
  this.endReplay({restore:false});this.bars=[];this.markers=[];this.projectAnchor=null;this.linkedTime=null;
  this.masterMinutes=null;this.masterIdentity=null;this.masterSignature=null;this.timeframeCache.clear();this.fullBars=null;
  this.signature=null;this.inputSignature=null;this.replayChanged=false;this.identity='';this.render();
 }
 update(result){
  if(this.disposed)return;
  if(!result){this.clearData();return;}
  const data=result.chart,step=Number(result.interval_seconds)*1000;
  if(!data||!Array.isArray(data.closed)||(!data.current&&result.run_checkpoint!==true&&result.stored_history!==true)||!([60000,300000,900000,3600000].includes(step)||(result.stored_history===true&&(step===DESK_DAY_MS||(result.stored_weekly===true&&step===DESK_WEEK_MS))))){this.clearData();return;}
  const id=JSON.stringify([result.instrument,result.interval_seconds,data.generation,
   result.run_checkpoint===true?[result.run_id,result.execution_mode,result.data_account_id,result.execution_account_id]:null]);
  const oldLast=this.bars.at(-1)?.t;
  const bars=deskDecodeBars([...data.closed,...(data.current?[data.current]:[])],step,step===DESK_WEEK_MS?DESK_MONDAY_MS:0);
  if(!bars?.length){this.clearData();return;}
  const liveBoundary=this.setLiveMotionSource(result,data,id,bars);
  const stored=result.stored_history===true;
  const inputSignature=stored?JSON.stringify([id,bars,this.sma,result.evidence_sha256??null]):null;
  if(stored&&this.replaySource&&inputSignature===this.inputSignature)return;
  this.replayChanged=stored&&(Boolean(this.replaySource)||this.replayChanged&&inputSignature===this.inputSignature);
  this.inputSignature=inputSignature;this.stored=stored;
  if(!stored)this.sma=[];
  this.markers=[];this.endReplay({restore:false});
  if(this.minuteMode&&step===60000&&result.run_checkpoint!==true){
   const signature=JSON.stringify([id,bars]);
   if(signature!==this.masterSignature){
    // Reuse unchanged earlier buckets across current-minute revisions and
    // append-only updates. Rebuild bounded caches after an identity/rollover.
    this.timeframeCache=prepareDeskTimeframes(this.masterMinutes,this.timeframeCache,bars,this.masterIdentity===id);
    this.masterMinutes=bars;this.masterIdentity=id;this.masterSignature=signature;
   }
   this.fullBars=bars;this.instrument=result.instrument;this.projectMinutes(liveBoundary);return;
  }
  // An older non-minute diagnostic cannot supply finer candles. Render the
  // actual interval and discard any previously cached master observations.
  this.masterMinutes=null;this.masterIdentity=null;this.masterSignature=null;this.timeframeCache.clear();this.fullBars=bars;
  const changedIdentity=id!==this.identity;
  if(changedIdentity){this.identity=id;this.offset=0;this.hover=null;}
  else if(this.offset>0&&oldLast!==undefined)this.offset+=Math.max(0,Math.round((bars.at(-1).t-oldLast)/step));
  this.markers=deskRunMarkers(result);
  this.step=step;this.bars=bars;this.instrument=result.instrument;this.totalSlots=Math.round((bars.at(-1).t-bars[0].t)/step)+1;this.clamp();
  const signature=JSON.stringify([id,bars,this.markers,this.inputSignature,this.replayChanged]);
  if(signature!==this.signature||liveBoundary){this.signature=signature;this.publishCurrentLiveBar();this.scheduleRender(changedIdentity||liveBoundary);}
 }
 drawingMeasurements(){
  const rows=[];if(this.stored&&this.bars.length)for(const d of this.drawings){
   const a=d.anchors[0],b=d.anchors[1];if(!a||!Number.isFinite(a.price)||a.price<=0)continue;
   if(d.kind==='horizontal'){rows.push('Horizontal price: '+a.price.toFixed(4));continue;}
   if(d.kind!=='trendline'||!b||!Number.isFinite(b.price)||a.time_ms===b.time_ms)continue;
   const days=(b.time_ms-a.time_ms)/86400000,delta=b.price-a.price;
   rows.push('Trendline · Δ price '+delta.toFixed(4)+' · Δ % '+(100*delta/a.price).toFixed(4)+' · elapsed days '+days.toFixed(4)+' · slope price/day '+(delta/days).toFixed(4)+' · ratio '+(b.price/a.price).toFixed(6));
  }
  const text=rows.join(' | ');if(this.measurements.textContent!==text)this.measurements.textContent=text;this.measurements.hidden=!rows.length;
 }
 render(){
  if(this.disposed)return;
  const renderStart=performance.now();
  this.updateControls();this.drawingMeasurements();
  if(this.viewFrame!==null){cancelAnimationFrame(this.viewFrame);this.viewFrame=null;}
  if(this.paintTimer!==null){clearTimeout(this.paintTimer);this.paintTimer=null;}
  this.lastPaint=performance.now();
  const svg=this.svg;if(this.gpu)this.gpu.canvas.hidden=true;
  if(!this.bars.length){this.nodes.clear();svg.replaceChildren();svg.style.display='none';this.info.textContent='No recent observation';return;}
  svg.style.display='';
  this.layoutWidth=this.plot.clientWidth;
  const w=Math.max(240,Math.floor(this.layoutWidth||320)),h=340,left=8,right=w-74,top=12,bottom=h-28;
  const last=this.bars.at(-1),end=last.t-this.offset*this.step,start=end-(this.count-1)*this.step;
  const bars=this.bars.filter(b=>b.t>=start&&b.t<=end),slot=(right-left)/this.count;this.slot=slot;
  const price=deskChartPrice;
  const time=t=>this.stored&&this.step>=DESK_DAY_MS?(this.step===DESK_WEEK_MS?'Week of ':'')+new Date(t).toISOString().slice(0,10):this.timeFormat.format(new Date(t));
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
  const background=add('rect',{width:w,height:h,fill:'#131722'});
  if(!bars.length){add('text',{x:left+8,y:40,fill:'#a0a9bd','font-size':12},'No observations in this window');finish();return;}
  const low=Math.min(...bars.map(b=>b.l)),high=Math.max(...bars.map(b=>b.h)),pad=Math.max((high-low)*.09,high*.0001,.000001),lo=low-pad,hi=high+pad;
  const x=t=>left+((t-start)/this.step+.5)*slot,y=p=>top+(hi-p)/(hi-lo)*(bottom-top);
  const line=(x1,y1,x2,y2,color,dash,key=null)=>add('line',{x1,y1,x2,y2,stroke:color,'stroke-dasharray':dash||'none'},undefined,key);
  const label=(x,y,s,color='#a0a9bd')=>add('text',{x,y,fill:color,'font-size':10,'font-family':'system-ui,sans-serif'},s);
  for(let i=0;i<=5;i++){const p=hi-i*(hi-lo)/5,yy=y(p);line(left,yy,right,yy,'#2a2e39');label(right+5,yy+3,price(p));}
  const ticks=w<480?2:4;for(let i=0;i<ticks;i++){const t=start+Math.round(i*(this.count-1)/ticks)*this.step,xx=x(t);line(xx,top,xx,bottom,'#2a2e39');label(Math.max(left,xx-16),bottom+15,time(t));}
  line(right,top,right,bottom,'#394052');line(left,bottom,right,bottom,'#394052');
  this.projectAnchor=(xx,yy)=>xx>=left&&xx<=right&&yy>=top&&yy<=bottom?{time_ms:Math.round(start+((xx-left)/slot-.5)*this.step),price:Math.round((hi-(yy-top)/(bottom-top)*(hi-lo))*10000)/10000}:null;
  const liveKey=this.liveMotionKey(last),prior=this.liveGeometry;
  if(prior?.key!==liveKey){this.stopLiveMotion();this.liveGeometry=null;}
  const gpu=this.gpuCandles(liveKey?bars.filter(b=>b.t!==last.t):bars,x,y,w,h,slot);
  if(gpu)background.setAttribute('fill','transparent');else if(this.gpu)this.gpu.canvas.hidden=true;
  let overlay=null;
  for(const b of bars){
   const current=liveKey&&b.t===last.t;
   if(gpu&&!current)continue;
   const xx=x(b.t),color=b.c>=b.o?'#089981':'#f23645',bw=Math.max(1,Math.min(16,slot*.68));
   const points=current&&prior?.key===liveKey?prior.visual:[b.o,b.h,b.l,b.c].map(y);
   const [open,high,low,close]=points;
   const wick=line(xx,high,xx,low,color,null,'wick-'+b.t);
   const body=add('rect',{'data-candle':b.t,x:xx-bw/2,y:Math.min(open,close),width:bw,height:Math.max(1,Math.abs(close-open)),fill:color},undefined,'candle-'+b.t);
   if(current)overlay={key:liveKey,wick,body,visual:points,target:prior?.key===liveKey?prior.target:points,
     revision:prior?.key===liveKey?prior.revision:this.liveMotionSource.revision,project:p=>Math.max(top,Math.min(bottom,y(p)))};
  }
  if(this.stored){
   for(const [key,color] of [['sma20','#e8bd68'],['sma50','#72a8f8']]){
    const pts=this.sma.filter(b=>b.t>=start&&b.t<=end&&b[key]!=null&&Number.isFinite(Number(b[key]))&&Number(b[key])>=lo&&Number(b[key])<=hi);
    if(pts.length>1)add('polyline',{points:pts.map(b=>x(b.t)+','+y(Number(b[key]))).join(' '),fill:'none',stroke:color,'stroke-width':1.5,'data-indicator':key});
   }
   for(const [i,d] of this.drawings.entries()){
    const a=d.anchors[0],b=d.anchors[1];
    if(d.kind==='horizontal'&&a.price>=lo&&a.price<=hi)line(left,y(a.price),right,y(a.price),'#e8bd68','5 3','drawing-'+i);
    if(d.kind==='trendline'&&b){
     const slope=(b.price-a.price)/(b.time_ms-a.time_ms),loT=Math.max(start,Math.min(a.time_ms,b.time_ms)),hiT=Math.min(end,Math.max(a.time_ms,b.time_ms));
     if(hiT>=loT){const p=t=>a.price+(t-a.time_ms)*slope;
      let ta=loT,tb=hiT;
      if(slope!==0){const v1=a.time_ms+(lo-a.price)/slope,v2=a.time_ms+(hi-a.price)/slope;ta=Math.max(ta,Math.min(v1,v2));tb=Math.min(tb,Math.max(v1,v2));}
      if(tb>=ta&&p(ta)>=lo-1e-7&&p(ta)<=hi+1e-7&&p(tb)>=lo-1e-7&&p(tb)<=hi+1e-7)line(x(ta),y(p(ta)),x(tb),y(p(tb)),'#e8bd68',null,'drawing-'+i);
     }
    }
   }
  }
  for(const m of this.markers){
   const actual=m.source==='groww_order_trade_observation';
   const b=bars.find(b=>actual?b.t<=m.time_ms&&m.time_ms<b.t+this.step:b.t===m.time_ms);if(!b)continue;
   const xx=actual?x(b.t)+(m.time_ms-b.t)/this.step*slot-slot/2:x(b.t);
   const color=m.kind==='entry'?'#6aa9ff':m.kind==='partial'?'#f5c542':'#ef8a9a';
   const yy=Math.max(top+6,y(b.h)-10);
   const dot=add('circle',{[actual?'data-actual-marker':'data-model-marker']:m.kind,cx:xx,cy:yy,r:4,fill:color,stroke:'#131722'});
   const tip=dot.firstElementChild||document.createElementNS(svg.namespaceURI,'title');const description=(actual?'Actual broker fill ':'Paper model ')+m.kind+' · '+m.contract_label+' · Qty '+m.quantity+' · Premium ₹'+m.premium+(actual?' · '+new Date(m.time_ms).toISOString():'');if(tip.textContent!==description)tip.textContent=description;if(!tip.parentNode)dot.append(tip);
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
   const {x:xx,y:yy}=this.hover;const t=start+Math.floor((xx-left)/slot)*this.step,b=bars.find(v=>v.t===t);
   this.onCursor?.(b?t:null);line(xx,top,xx,bottom,'#8992a5','4 4');line(left,yy,right,yy,'#8992a5','4 4');
   add('rect',{x:right,y:yy-9,width:w-right,height:18,fill:'#394052'});label(right+4,yy+3,price(hi-(yy-top)/(bottom-top)*(hi-lo)),'#fff');
   label(Math.min(Math.max(left,xx-38),right-78),bottom+25,time(t),'#fff');if(b)info(b);else{this.infoAuthority=null;this.info.textContent='No observation · '+time(t);}
  }else{
   if(this.hover)this.onCursor?.(null);
   const t=this.linkedTime===null?null:this.step===DESK_WEEK_MS?deskWeekStart(this.linkedTime):this.linkedTime;
   const b=bars.find(v=>v.t===t);
   if(b&&this.onCursor){const xx=x(b.t);add('line',{x1:xx,x2:xx,y1:top,y2:bottom,stroke:'#73b6ff','stroke-dasharray':'4 4','data-linked-cursor':b.t},undefined,'linked-cursor');info(b);}
  }
  finish();
  this.renderSamples.push(performance.now()-renderStart);if(this.renderSamples.length>256)this.renderSamples.shift();
 }
}
"""
CHART_CSS = """#chartView{background:#131722;border:1px solid #343b49;border-radius:8px;color:#d1d4dc;overflow:hidden}.gb-chart-toolbar{display:flex;gap:4px;padding:6px;flex-wrap:wrap}.gb-chart-toolbar button{background:#242936;border:1px solid #394052;color:#d1d4dc;padding:5px 12px;margin:0}.gb-chart-info{font:12px system-ui,sans-serif;min-height:30px;padding:4px 8px;overflow-wrap:anywhere}.gb-chart-plot{touch-action:none;cursor:crosshair;outline-offset:-2px}.gb-chart-plot{position:relative}.gb-chart-plot svg{display:block;position:relative}.gb-chart-gpu{position:absolute;inset:0;width:100%;height:340px;pointer-events:none}.gb-chart-gpu[hidden]{display:none}.gb-chart-toolbar input[type=range]{max-width:150px;min-width:60px}.gb-chart-toolbar output{font-size:11px;align-self:center}.gb-chart-expanded{position:fixed!important;inset:8px!important;z-index:1000;background:#131722;overflow:auto;padding:8px;box-shadow:0 0 0 100vmax #0009}.gb-chart-expanded .gb-chart-plot{min-width:0}.gb-chart-toolbar [hidden]{display:none!important}"""

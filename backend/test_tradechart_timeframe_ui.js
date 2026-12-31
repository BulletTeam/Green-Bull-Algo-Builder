'use strict';
// Actual openChart entrypoint; historical candle fixture and recording DOM.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/34_tradechart.js'),'utf8');
const date='2026-12-03',open=Date.parse(date+'T09:15:00Z')/1000;
const trade={date,expiry:'2026-12-10',side:'BUY CE 100',in:'09:30',out:'10:00',entry:10,exit:15,net:5,case:'A'};
const bar=(t,p)=>({t,o:p,h:p+2,l:p-1,c:p+1});
const five=(m,p)=>Array.from({length:5},(_,i)=>bar(open+(m+i)*60,p+i));
const d={open,base:1,tf:1,spot:[...five(15,100),bar(open+20*60,105),...five(45,130)],
  prem:[...five(15,10),bar(open+20*60,12),...five(45,15)],marks:{prem:[{k:'in',t:open+900,p:10},{k:'part',t:open+1200,p:12,q:1,why:'T1'},{k:'out',t:open+2700,p:15}],
  spot:[]},overlays:[{name:'RSI',data:[{t:open+900,v:55}]}],lines:[],panes:[]};
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},style:{},hidden:false,clientWidth:600,value:String(attrs.value??''),textContent:'',
  append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
  set innerHTML(v){this.children=[];},get innerHTML(){return '';},setAttribute(k,v){this.attrs[k]=v;},remove(){},focus(){},
  getBoundingClientRect(){return {left:0,top:0,bottom:250};},setPointerCapture(){},addEventListener(k,f){this.listeners[k]=f;}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const body=h('body'),frames=[],calls=[],rendered=[];
const ctx=vm.createContext({window:{addEventListener(){},removeEventListener(){}},document:{body},$:()=>null,h,LAST:{trades:[trade]},LASTRUN:JSON.stringify({cases:[{name:trade.case,on:true}]}),META:{info:{}},
  api:async(url,payload)=>{calls.push({url,payload});return d;},inr:String,tradeLiquidityDetails:()=>h('div'),
  requestAnimationFrame(fn){frames.push(fn);return frames.length;},capture:(cv,o,R)=>{rendered.push({id:cv._id,o,R:{...R}});}});
vm.runInContext(source,ctx);vm.runInContext('drawPane=(cv,o,R)=>capture(cv,o,R)',ctx);
const flush=()=>{rendered.length=0;while(frames.length)frames.shift()();return rendered.slice();};
(async()=>{
  await vm.runInContext('openChart(0)',ctx);flush();
  const get=label=>find(body,n=>n.attrs['aria-label']===label);
  const tf=get('Display timeframe');assert.ok(tf,'actual trade replay offers display timeframe control');
  const view=get('Chart view'),range=get('Trade range');assert.ok(view&&range,'chart view and trade range selectable alongside timeframe');
  assert.equal(view.value,'both','default Both');assert.equal(tf.value,'0','default exact recorded intervals');
  tf.value='5';tf.listeners.change({target:tf});const p=flush();assert.equal(calls.length,1,'timeframe uses loaded source only, no additional API');
  const spot=p.find(x=>x.id==='spot').o,prem=p.find(x=>x.id==='prem').o;
  assert.equal(spot.step,300);assert.equal(prem.step,300);assert.equal(spot.lstep,60,'indicator timeframe remains recorded');
  assert.deepEqual(JSON.parse(JSON.stringify(spot.bars)),[{t:open+900,o:100,h:106,l:99,c:105},{t:open+2700,o:130,h:136,l:129,c:135}]);
  assert.deepEqual(JSON.parse(JSON.stringify(prem.bars)),[{t:open+900,o:10,h:16,l:9,c:15},{t:open+2700,o:15,h:21,l:14,c:20}]);
  assert.equal(prem.markStep,60,'event anchors preserve original 1m source candle step');
  assert.deepEqual(Array.from(prem.marks,m=>m.k),['in','out'],'marker on incomplete aggregate is not falsely pinned');
  const evidence=find(body,n=>n.attrs.id==='gbTradechartDisplayEvidence');assert.match(text(evidence),/2\/75 complete/);assert.match(text(evidence),/1 marker/);
  assert.match(text(evidence),/recorded 1m/);
  const box=find(body,n=>!!n.listeners.pointerdown);
  box.listeners.pointerdown({pointerId:1,clientX:24,clientY:100,pointerType:'touch',button:0});flush();
  const inspector=get('Crosshair details');assert.match(text(inspector).replace(/\s+/g," "),/Open 100 High 106 Low 99 Close 105/,'crosshair uses the displayed completed OHLC bucket');
  box.listeners.pointerup({pointerId:1,clientX:24,clientY:100});
  range.value='trade';range.listeners.change({target:range});const focused=flush();assert.ok(focused[0].R.b-focused[0].R.a<375*60);
  view.value='prem';view.listeners.change({target:view});assert.deepEqual(flush().map(x=>x.id),['prem']);
  tf.value='15';tf.listeners.change({target:tf});assert.equal(flush().length,0,'no complete 15m candle is never synthesized');
  assert.match(text(evidence),/0\/25 complete/);
  tf.value='0';tf.listeners.change({target:tf});const restored=flush();assert.equal(restored[0].o.bars.length,d.prem.length);assert.equal(calls.length,1,'restoring native preserves original bars and no fetch');
  const aggregate=vm.runInContext('aggregateReplayBars',ctx);
  const valid=five(0,10),duplicate=[...valid.slice(0,4),valid[3]],offgrid=[...valid.slice(0,4),bar(open+241,14)];
  assert.equal(aggregate(duplicate,60,300,open,open+300).bars.length,0,'duplicate missing replacement not accepted');
  assert.equal(aggregate(offgrid,60,300,open,open+300).bars.length,0,'off-grid source never becomes display candle');
  assert.equal(aggregate(valid.slice().reverse(),60,300,open,open+300).bars.length,0,'unordered source is not silently sorted');
  assert.equal(aggregate(valid,60,300,open,open+299).bars.length,0,'short terminal bucket withheld');
  assert.equal(aggregate(valid,60,240,open,open+300).bars.length,1,'only entire aligned bucket accepted');
  const malformed=valid.map(x=>({...x}));malformed[2].h=0;assert.equal(aggregate(malformed,60,300,open,open+300).bars.length,0);
  tf.value='2';tf.listeners.change({target:tf});assert.equal(flush().length,0,'unsupported injected interval does not render');
  assert.equal(calls.length,1);
  console.log('Trade replay display timeframe, exact completed aggregation, original markers/indicators, gap evidence and view/range controls PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

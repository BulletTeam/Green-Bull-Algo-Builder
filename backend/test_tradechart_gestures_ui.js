'use strict';
// Exercise the actual Builder openChart entrypoint with synthetic saved-trade
// evidence and a DOM/canvas event fixture. No network/provider/database access.
const fs=require('node:fs'), path=require('node:path'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../builder/ui/js/34_tradechart.js'),'utf8');
function element(tag, attrs={}, ...children){
  const e={tag,attrs,childNodes:[],listeners:{},style:{},hidden:false,clientWidth:600,
    append(...xs){this.childNodes.push(...xs.flat().filter(x=>x!=null));},
    replaceChildren(...xs){this.childNodes=[];this.append(...xs);},
    setAttribute(k,v){this.attrs[k]=v;},
    getBoundingClientRect(){return {left:0,top:this.top||0,bottom:(this.top||0)+(this._H||250)};},
    addEventListener(k,fn){this.listeners[k]=fn;},
    setPointerCapture(){}, remove(){}, focus(){},
    set innerHTML(v){this.childNodes=[];},
    get innerHTML(){return '';},
  };
  e.append(...children); return e;
}
const date='2026-12-03', open=Date.parse(date+'T09:15:00Z')/1000, end=open+375*60;
const trade={date,expiry:'2026-12-10',side:'BUY CE 100',in:'09:30',out:'10:00',entry:10,exit:15,net:5,case:'A'};
const bar=(t,o)=>({t,o,h:o+1,l:o-1,c:o});
const d={open,base:1,tf:1,spot:[bar(open+900,100.25),bar(open+2700,105)],
  prem:[bar(open+900,10.15),bar(open+2700,15)],marks:{
    prem:[{k:'in',t:open+900,p:10},{k:'out',t:open+2700,p:15}],spot:[]},
  overlays:[{name:'RSI',data:[]}],lines:[],panes:[]};
let now=10000;const fakeDate=class extends Date{static now(){return now;}};
async function fixture(){
  const body=element('body'),frames=[];let snapshot=[];
  const context=vm.createContext({Date:fakeDate,window:{addEventListener(){},removeEventListener(){}},
    document:{body},$:()=>null,h:element,LAST:{trades:[trade]},LASTRUN:JSON.stringify({cases:[{name:trade.case,on:true}]}),META:{info:{}},
    api:async (url)=>{assert.equal(url,'/api/chart');return d;},inr:String,tradeLiquidityDetails:()=>element('div'),
    requestAnimationFrame(fn){frames.push(fn);return frames.length;}, capture:(cv,o,R)=>{
      cv._inv=y=>y; o._leg=[{n:'RSI',a:90,b:130}];snapshot.push({id:cv._id,...R});
    }});
  vm.runInContext(source,context);
  vm.runInContext('drawPane=(cv,o,R)=>capture(cv,o,R)',context);
  await vm.runInContext('openChart(0)',context);
  const ov=body.childNodes[0];
  const findNode=(node,pred)=>node && typeof node==='object' && (pred(node)?node:node.childNodes?.map(x=>findNode(x,pred)).find(Boolean));
  const box=findNode(ov,e=>!!e.listeners?.pointerdown);
  assert.ok(box,'actual openChart renders plot and binds handler');
  function flush(){snapshot=[];while(frames.length)frames.shift()();return snapshot;}
  function send(k,id,x,y=100,pointerType='touch', extra={}){
    now+=20;box.listeners[k]?.({pointerId:id,clientX:x,clientY:y,pointerType,button:0,buttons:1,preventDefault(){},...extra});
  }
  function tap(id,x,y=100){send('pointerdown',id,x,y);send('pointerup',id,x,y);}
  function zoom(){send('wheel',7,300,100,'mouse',{deltaY:-1});return flush()[0];}
  const rendered=flush();assert.equal(rendered.length,2);
  return {send,tap,zoom,flush,hide:()=>vm.runInContext('!!CHS.hide["s:RSI"]',context),
    ruler:()=>vm.runInContext('CHS.ruler=true',context),
    find:pred=>findNode(ov,pred),text:node=>node?.childNodes?.map(x=>typeof x==='object'?nodeText(x):String(x)).join(' ')
  };
  function nodeText(n){return n?.childNodes?.map(x=>typeof x==='object'?nodeText(x):String(x)).join(' ')||'';}
}
(async()=>{
  let f=await fixture();
  const layout=f.find(e=>e.attrs?.class==='gb-tradechart-layout'), inspector=f.find(e=>e.attrs?.id==='gbTradeCrosshairDetails');
  assert.ok(layout && inspector,'actual trade replay exposes a dedicated responsive crosshair inspector');
  assert.equal(inspector.attrs['aria-label'],'Crosshair details');
  const body=f.find(e=>e.attrs?.class==='gb-tradechart-inspector-body');
  assert.ok(body,'inspector contains bounded independently scrollable body');
  f.tap(1,24,100);f.flush();assert.match(f.text(body),/Index Spot/);assert.match(f.text(body),/Option Premium/);
  assert.match(f.text(body),/Open 100.25 High 101.25 Low 99.25 Close 100.25/,'actual spot candle values preserved');
  assert.match(f.text(body),/Open 10.15 High 11.15 Low 9.15 Close 10.15/,'actual premium values preserved independently');
  assert.match(f.text(body),/RSI Unavailable/,'absent indicator point is explicitly unavailable');
  f.tap(2,160,100);f.flush();
  assert.match(f.text(body),/Index Spot Unavailable at this time Option Premium Unavailable at this time/,'candle gap is explicitly labelled, not zero');
  const css=fs.readFileSync(path.join(__dirname,'../builder/ui/css/96_art.css'),'utf8');
  assert.match(css,/\.gb-tradechart-inspector\{[^}]*height:142px[^}]*overflow:hidden/,'mobile inspector height is bounded');
  assert.match(css,/\.gb-tradechart-inspector-body\{[^}]*overflow:auto[^}]*scrollbar-gutter:stable/,'details scroll independently without plot shifting');
  assert.match(css,/grid-template-areas:"plot inspector"/,'desktop inspector is right of chart');
  assert.match(css,/\.gb-tradechart-inspector\{[^}]*position:sticky[^}]*top:64px/,'desktop inspector stays visible while scrolling chart panes');
  assert.equal(inspector,f.find(e=>e.attrs?.id==='gbTradeCrosshairDetails'),'crosshair updates do not replace the inspector shell');
  f=await fixture();
  const start=f.zoom();
  f.send('pointerdown',1,300);f.send('pointermove',1,220);f.send('pointerup',1,220);
  const shifted=f.flush();assert.ok(shifted[0].a>start.a,'one-finger horizontal drag pans the visible time range');
  assert.equal(shifted[0].a,shifted[1].a);assert.equal(shifted[0].b,shifted[1].b,'spot/premium remain synchronized');
  f=await fixture();const before=f.zoom();
  f.send('pointerdown',1,100,14);f.send('pointerdown',2,110,14);f.send('pointerup',2,110,14);f.send('pointerup',1,100,14);f.flush();
  assert.equal(f.hide(),false,'pinch release is never an indicator legend tap');
  f=await fixture();f.zoom();f.send('pointerdown',1,100,14);f.send('pointerdown',2,120,14);
  f.send('pointercancel',2,120,14);f.send('pointerup',1,100,14);f.flush();assert.equal(f.hide(),false,'cancelled pinch is not a tap');
  f=await fixture();f.zoom();f.ruler();
  f.send('pointerdown',1,300);f.send('pointerdown',2,400);f.send('pointerup',2,400);f.send('pointerup',1,300);
  assert.ok(f.flush().every(s=>!s.ruler),'multi-touch cannot create a ruler point');
  f=await fixture();const z=f.zoom();f.send('pointerdown',1,220);f.send('pointerdown',2,380);f.send('pointermove',1,180);f.send('pointermove',2,420);
  f.send('pointerup',2,420);f.send('pointerup',1,180);const pinched=f.flush();assert.ok(pinched[0].b-pinched[0].a<z.b-z.a);
  assert.equal(pinched[0].a,pinched[1].a);assert.equal(pinched[0].b,pinched[1].b);
  f=await fixture();f.zoom();f.tap(1,100,14);f.flush();assert.equal(f.hide(),true,'intentional legend tap still works');
  f=await fixture();f.zoom();f.tap(1,300);f.flush();f.tap(1,300);const full=f.flush();assert.equal(full[0].a,open);assert.equal(full[0].b,end,'genuine double tap resets range');
  f=await fixture();const vertical=f.zoom();f.send('pointerdown',1,300);f.send('pointermove',1,304,170);f.send('pointerup',1,304,170);const v=f.flush();
  assert.equal(v[0].a,vertical.a,'vertical movement does not pan the time axis');assert.equal(v[0].b,vertical.b);
  f=await fixture();f.zoom();f.send('pointerdown',1,100,14);f.send('pointerdown',2,120,14);f.send('lostpointercapture',2,120,14);f.send('pointerup',1,100,14);f.flush();assert.equal(f.hide(),false,'lost capture cancels the whole gesture');
  f=await fixture();f.zoom();f.send('pointerdown',1,100,14);f.send('pointerdown',2,120,14);f.send('pointerdown',3,140,14);f.send('pointerup',3,140,14);f.send('pointerup',2,120,14);f.send('pointerup',1,100,14);f.flush();assert.equal(f.hide(),false,'three-finger release cannot toggle an indicator');
  f=await fixture();const mouse=f.zoom();f.send('pointerdown',1,300,100,'mouse');f.send('pointermove',1,220,100,'mouse');f.send('pointerup',1,220,100,'mouse');
  assert.ok(f.flush()[0].a>mouse.a,'mouse pan preserved');
  console.log('Trade replay gesture regression PASS: pan+sync, pinch, cancellation, ruler, legend, double tap, mouse');
})().catch(e=>{console.error(e);process.exitCode=1;});

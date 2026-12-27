'use strict';
// Actual Backtest result entrypoint and common advanced trade replay. Mocked
// source candles, no real provider/database calls.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const results=fs.readFileSync(path.join(__dirname,'../builder/ui/js/30_results.js'),'utf8'),chart=fs.readFileSync(path.join(__dirname,'../builder/ui/js/34_tradechart.js'),'utf8');
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},style:{},hidden:false,clientWidth:600,value:String(attrs.value??''),childNodes:[],
  append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
  set innerHTML(v){this.children=[];},get innerHTML(){return '';},setAttribute(k,v){this.attrs[k]=v;},addEventListener(k,f){this.listeners[k]=f;},
  remove(){},focus(){this.focused=true;},showModal(){this.open=true;},close(){this.open=false;},querySelectorAll(){return[];},setPointerCapture(){},getBoundingClientRect(){return {left:0,top:0,bottom:250};}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const date='2026-12-03',expiry='2026-12-10';
const leg1={act:'BUY',opt:'CE',strike:100,expiry,in:'09:30',out:'10:00',entry:10,exit:15,pnl:5,qty:10,lots:1,lot_size:10,role:'main'};
const leg2={act:'SELL',opt:'PE',strike:90,expiry,in:'09:30',out:'10:00',entry:8,exit:6,pnl:2,qty:10,lots:1,lot_size:10,role:'hedge'};
const basket={date,expiry,side:'BASKET',basket:true,case:'A',in:leg1.in,out:leg1.out,entry:18,exit:21,net:7,legs:[leg1,leg2],reason:'Target'};
const single={...basket,basket:false,side:'BUY CE 100',entry:10,exit:15,net:5,legs:null};
const all={n:2,net:12,pf:2,win:100,dd:0,dd_pct:0,exp:6,rec:0,pm:100,nm:1,costs:0,gross:12,wins:2,losses:0,avg_w:6,avg_l:0,avg_r:null,best:7,worst:5,mcw:2,mcl:0,hold:30,dd_len:0};
const result={trades:[basket,single],stats:{all},meta:{from:date,to:date,days:1,skipped:{}},an:{},yearly:[],monthly:[],
  report:{schema_version:1,settings_sha256:'a'.repeat(64),archive:{dataset_sha256:'b'.repeat(64)},settings:{general:{},ind:{},cases:[]}}};
const body=h('body'),root=h('main'),calls=[],alerts=[],requests=[];
const ctx=vm.createContext({h,LAST:result,LASTRUN:'{"general":{},"ind":{},"cases":[]}',META:{info:{inst:'BN'},vault:{items:[],folders:[]}},VLT:{folder:'all'},CUR_TAB:'res',document:{body},
  $:s=>s==='#t-res'?root:s==='#chOv'?find(body,n=>n.attrs.id==='chOv'):null,F:(l,n)=>h('label',{},l,n),alert:t=>alerts.push(t),
  openChart:(i)=>calls.push(i),tabifyResults(){},dlCsv(){},api:async(...args)=>{requests.push(args);return {prem:[]};}});
vm.runInContext(results,ctx);ctx.result=result;
(async()=>{
  await vm.runInContext('openBacktestResultChart(result,0)',ctx);
  assert.deepEqual(calls,[0],'basket number replay must use common advanced chart instead of separate premium-only dialog');
  assert.equal(requests.length,0,'wrapper does not make a duplicate chart API request');
  vm.runInContext('renderResults(result)',ctx);
  const jump=find(root,n=>n.attrs['aria-label']==='Trade number to replay'),button=find(root,n=>n.attrs['aria-label']==='Open advanced trade chart');
  const table=find(root,n=>n.attrs['aria-label']==='Backtest trade results table');
  assert.ok(jump&&button&&table);
  jump.value='1.5';button.listeners.click();jump.value='1e0';button.listeners.click();assert.deepEqual(calls,[0],'fractional or exponential trade number not coerced to another replay');
  jump.value='1';button.listeners.click();assert.deepEqual(calls,[0,0]);
  const row={dataset:{i:'0'}};
  table.listeners.click({target:{closest:()=>row}});assert.deepEqual(calls,[0,0,0]);
  let prevented=false;table.listeners.keydown({key:'Enter',target:{closest:()=>row},preventDefault(){prevented=true;}});assert.ok(prevented);assert.deepEqual(calls,[0,0,0,0]);
  assert.equal(find(table,n=>n.attrs['data-i']==='0').attrs.tabindex,0,'trade rows keyboard reachable');
  row.dataset.i='1junk';table.listeners.click({target:{closest:()=>row}});assert.deepEqual(calls,[0,0,0,0]);
  ctx.LAST={...result};row.dataset.i='1';table.listeners.click({target:{closest:()=>row}});jump.value='2';button.listeners.click();assert.deepEqual(calls,[0,0,0,0],'stale table and number input cannot open different current result');
  // Use actual advanced replay renderer to verify basket selection and stale
  // overlay navigation guard with matched historical source data.
  ctx.LAST=result;const open=Date.parse(date+'T09:15:00Z')/1000,frames=[],renders=[];
  ctx.window={addEventListener(){},removeEventListener(){}};
  ctx.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
  ctx.capture=(cv,o)=>renders.push(cv._id);
  ctx.chartApi=async(url,p)=>{requests.push([url,p]);const l=p.side.includes('CE')?leg1:leg2;
    const bar=(t,v)=>({t,o:v,h:v+1,l:v-1,c:v});
    return {open,tf:1,base:1,spot:[bar(open+900,100),bar(open+2700,105)],prem:[bar(open+900,l.entry),bar(open+2700,l.exit)],marks:{prem:[{k:'in',t:open+900,p:l.entry},{k:'out',t:open+2700,p:l.exit}],spot:[]},overlays:[],lines:[],panes:[]};
  };
  vm.runInContext(chart,ctx);vm.runInContext('api=chartApi;drawPane=(cv,o,R)=>capture(cv,o)',ctx);
  await vm.runInContext('openBacktestResultChart(result,0)',ctx);
  while(frames.length)frames.shift()();assert.deepEqual(renders,['spot','prem']);
  assert.equal(requests.at(-1)[1].side,'BUY CE 100');
  let overlay=find(body,n=>n.attrs.id==='chOv'),pick=find(overlay,n=>n.attrs['aria-label']==='Backtest basket leg');
  assert.ok(pick);await pick.listeners.change({target:{value:'1'}});
  assert.equal(requests.at(-1)[1].side,'SELL PE 90');assert.equal(requests.at(-1)[1].entry,8);assert.equal(requests.at(-1)[1].exit,6);
  overlay=find(body,n=>n.attrs.id==='chOv');pick=find(overlay,n=>n.attrs['aria-label']==='Backtest basket leg');
  const next=find(overlay,n=>n.attrs['aria-label']==='Next trade');const count=requests.length;
  await pick.listeners.change({target:{value:''}});await pick.listeners.change({target:{value:'99'}});
  assert.equal(requests.length,count,'invalid basket selector never falls back to first leg or requests a chart');
  ctx.LAST={...result};await pick.listeners.change({target:{value:'0'}});await next.listeners.click();
  assert.equal(requests.length,count,'stale overlay leg/next controls cannot replay different current result');
  assert.match(text(overlay),/Backtest or dataset changed/i);
  console.log('Unified single/basket replay, strict trade number, keyboard row access, exact leg and stale-result guard PASS');
})().catch(e=>{console.error(e);process.exitCode=1});

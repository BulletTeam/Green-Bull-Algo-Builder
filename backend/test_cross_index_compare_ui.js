'use strict';
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/40_tune.js'),'utf8');
function h(tag,attrs={},...kids){return {tag,attrs,children:kids.flat(9).filter(x=>x!=null),listeners:attrs.on||{},value:String(attrs.value??''),checked:false,disabled:false,textContent:'',append(...xs){this.children.push(...xs.flat(9).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},addEventListener(k,fn){this.listeners[k]=fn;}};}
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function text(n){return typeof n==='object'?String(n.textContent||'')+' '+n.children.map(text).join(' '):String(n);}
const root=h('div'),requests=[],pending=[];
let ctx;
const $=(s)=>s==='#t-res'?root:s==='#gbComparison'?find(root,n=>n.attrs.id==='gbComparison'):null;
ctx=vm.createContext({META:{info:{mode:'db',inst:'BN'},datasets:[{inst:'BN',name:'Bank <img src=x onerror=alert(1)>',contracts:4},{inst:'N50',name:'Nifty',contracts:10}]},S:{general:{from:'2025-01-01',to:'2025-12-31'},cases:[{x:1}]},$,h,inr:v=>'₹'+v,cls:()=>'',runJob:p=>{requests.push(p);return new Promise(resolve=>pending.push(resolve));}});
vm.runInContext(source,ctx);
const mount=()=>vm.runInContext('renderBacktestComparison()',ctx);
const input=id=>find(root,n=>n.tag==='input'&&n.value===id);
const run=()=>find(root,n=>n.tag==='button'&&text(n).includes('Compare selected indices')).listeners.click();
const row=(id,n=5)=>({inst:id,name:'<script>bad</script>',n,net:n?10:0,pf:n?99:0,win:n?60:0,dd:0,rec:0,pm:n?40:0,span:'2025-01-02 → 2025-12-30'});
(async()=>{
 mount();input('BN').checked=true;input('N50').checked=true;ctx.GB_DRAFT_RECOVERY={raw:'damaged'};await run();assert.equal(requests.length,0);assert.match(text(root),/Resolve browser draft recovery/);ctx.GB_DRAFT_RECOVERY=null;
 ctx.S.general.from='2025-02-30';await run();assert.equal(requests.length,0);assert.match(text(root),/valid Backtest date range/);
 ctx.S.general.from='2025-01-01';
 let p=run();assert.equal(requests.length,1);assert.deepEqual(Array.from(requests[0].insts),['BN','N50']);
 assert.ok(input('BN').disabled);await run();assert.equal(requests.length,1,'duplicate click cannot submit another job');
 ctx.S.cases[0].x=2;assert.equal(requests[0].settings.cases[0].x,1);
 pending.shift()({rows:[{...row('N50'),pf:null,dd:-20,rec:.5},{...row('BN'),pf:99}]});await p;
 assert.match(text(root),/Submitted draft/i,'results identify frozen submitted draft even when edited during run');
 assert.match(text(root),/2025-01-01.*2025-12-31/);assert.match(text(root),/2025-01-02.*2025-12-30/);
 assert.equal(input('BN').disabled,false);assert.match(text(root),/2 of 2.*reported/i);assert.match(text(root),/Unavailable/);assert.match(text(root),/Bank <img src=x onerror=alert\(1\)>/);
 assert.ok(!find(root,n=>typeof n.attrs.html==='string'&&n.attrs.html.includes('onerror=')||String(n.innerHTML||'').includes('<script>')));
 p=run();pending.shift()({rows:[row('BN',0),{inst:'N50',note:'Historical data unavailable'}]});await p;assert.match(text(root),/1 of 2.*reported/i);assert.match(text(root),/Historical data unavailable/);assert.match(text(root),/0.*₹0/);
 p=run();pending.shift()({rows:[row('BN'),row('BN')]});await p;assert.match(text(root),/receipt.*does not match/i);assert.doesNotMatch(text(root),/₹10/);
 p=run();pending.shift()({rows:[row('BN')]});await p;assert.match(text(root),/receipt.*does not match/i);
 p=run();ctx.META={...ctx.META,info:{mode:'db',inst:'N50'}};pending.shift()({rows:[row('BN'),row('N50')]});await p;assert.doesNotMatch(text(root),/₹10/);assert.match(text(root),/workspace changed/i);
 console.log('Cross-index comparison frozen draft, verified receipt, unavailable ratios, observed spans, safe rendering PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

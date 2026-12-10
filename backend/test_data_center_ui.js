const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = [path.join(__dirname,'47b_data_center.js'),path.join(__dirname,'../builder/ui/js/47b_data_center.js')].find(fs.existsSync);
function node(tag, attrs, ...children) {
  return {tag, attrs, children:children.flat(Infinity), isConnected:true,
    append(...items){this.children.push(...items.flat(Infinity));},replaceChildren(...items){this.children=items.flat(Infinity);}};
}
const root=node('root',{}), calls=[];
Object.defineProperty(root,'innerHTML',{set(){this.children=[];}});
const ctx={META:{},$:()=>root,h:node,ic:()=>'',renderDataDatasets:()=>{},setTimeout:()=>{},fetch:async(url,opts)=>{calls.push([url,opts]);throw Error('legacy central data centre must not fetch');}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(path.dirname(source),'47a_data_manager.js'),'utf8'),ctx);
vm.runInContext(fs.readFileSync(source,'utf8'),ctx);
vm.runInContext("DMS.tab='dc'",ctx);
function find(n,fn){if(!n||typeof n!=='object')return null;if(fn(n))return n;for(const c of n.children||[]){const f=find(c,fn);if(f)return f;}return null;}
(async()=>{
  assert.equal(vm.runInContext("DMT.some(([key])=>key==='dc')",ctx),false);
  await ctx.renderData();
  assert.equal(vm.runInContext('DMS.tab',ctx),'ds');
  assert.equal(calls.length,0);
  assert.ok(!JSON.stringify(root).includes('Data Center'));
  const denied=node('root',{});
  await ctx.dcRender(denied);
  assert.ok(JSON.stringify(denied).includes('authenticated owner'));
  for(const action of ['Start','Pause','Resume','Refresh']){
    assert.equal(find(denied,n=>n.tag==='button'&&n.children.includes(action)),null);
  }
  assert.equal(calls.length,0);
  // Direct rendering is also fail-closed if the authenticated admin view is hidden.
  const inspectorSource=path.join(__dirname,'gb_backend/web/desk/market_inspector_view.py');
  const inspector=fs.readFileSync(inspectorSource,'utf8').split('JS=r"""')[1].split('"""')[0];
  const admin={hidden:true},elements={admin};
  const insCtx={epoch:1,$:id=>elements[id]||(elements[id]={}),node:()=>{throw Error('private evidence rendered outside admin');}};
  vm.createContext(insCtx);vm.runInContext(inspector,insCtx);
  const privateHost=node('root',{});
  insCtx.marketOverview(privateHost,{source_health:{note:'private receipt'}});
  insCtx.marketInspectRender(privateHost,{method:'private evidence'});
  assert.equal(privateHost.children.length,0);
  vm.runInContext(fs.readFileSync(path.join(path.dirname(source),'85_home.js'),'utf8'),ctx);
  const tick=[
    {sym:'N50',ltp:200,pct:1.2,src:'upstox',asof:'2025-01-10 10:15',stale:false},
    {sym:'SEN',ltp:999,pct:9,src:'db',asof:'2024-12-10 12:00',stale:true},
    {sym:'BN',ltp:888,pct:8,src:'db'}
  ];
  const daily=[
    {sym:'^NSEI',ltp:100,state:'observed',source:'db',asof:'2025-01-09',spark:[98,100]},
    {sym:'^BSESN',ltp:300,pct:0.5,state:'observed',source:'db',asof:'2025-01-09',spark:[299,300]},
    {sym:'^NSEBANK',ltp:777,state:'stale',source:'db',asof:'2024-12-11',spark:[700,777]},
    {sym:'^INDIAVIX',ltp:666,state:'observed',source:'web',asof:'2025-01-09',demo:true}
  ];
  const cards=ctx.homeIndexEvidence(tick,daily);
  assert.equal(cards.get('^NSEI').ltp,200);
  assert.equal(cards.get('^NSEI').source,'upstox');
  assert.equal(cards.get('^BSESN').ltp,300);
  assert.equal(cards.get('^BSESN').state,'observed_daily');
  assert.equal(cards.get('^NSEBANK').state,'stale');
  assert.equal(cards.get('^NSEBANK').asof,'2024-12-11');
  assert.equal(cards.get('^NSEBANK').ltp,null);
  assert.equal(cards.get('^INDIAVIX').state,'demo_blocked');
  assert.equal(cards.get('^INDIAVIX').ltp,null);
  assert.equal(ctx.homeIndexEvidence(tick,[]).has('^NSEBANK'),false);
  for(const invalid of ['2025-02-30 10:15','2025-01-10 24:15','date unavailable']){
    const result=ctx.homeIndexEvidence([{...tick[0],asof:invalid}],[]);
    assert.equal(result.has('^NSEI'),false);
  }
  console.log('Dashboard quote evidence: PASS');
  console.log('Data Center UI wiring: PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

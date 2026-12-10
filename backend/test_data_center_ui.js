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
const state={metrics:{active_stocks:10,stocks_with_prices:4},groups:{dhan_jobs:{received:2,error:1}},files:[],stages:{},errors:[],running:false,pause_requested:false,tokens:{dhan:true,upstox:false},free_bytes:12345};
const ctx={META:{},$:()=>root,h:node,ic:()=>'',renderDataDatasets:()=>{},setTimeout:()=>{},fetch:async(url,opts)=>{calls.push([url,opts]);return {ok:true,json:async()=>url.endsWith('status')?state:{ok:true,state:'start_requested'}};}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(path.dirname(source),'47a_data_manager.js'),'utf8'),ctx);
vm.runInContext(fs.readFileSync(source,'utf8'),ctx);
vm.runInContext("DMS.tab='dc'",ctx);
function find(n,fn){if(!n||typeof n!=='object')return null;if(fn(n))return n;for(const c of n.children||[]){const f=find(c,fn);if(f)return f;}return null;}
(async()=>{
  assert.equal(vm.runInContext('DMT[0][0]',ctx),'dc');
  await ctx.renderData();
  assert.equal(calls[0][0],'/api/data-center/status');
  const body=root.children.at(-1);
  assert.ok(JSON.stringify(body).includes('40.0% (any price history)'));
  const button=find(body,n=>n.tag==='button'&&n.children.includes('Start'));
  assert.ok(button);await button.attrs.on.click({currentTarget:button});
  assert.equal(calls[1][0],'/api/data-center/control');
  assert.equal(calls[1][1].method,'POST');assert.deepEqual(JSON.parse(calls[1][1].body),{action:'start'});
  vm.runInContext("DMS.tab='ds'",ctx);await ctx.renderData();assert.equal(calls.length,2);
  // An unauthorized status response must expose neither counts nor mutation controls.
  ctx.fetch=async(url,opts)=>{calls.push([url,opts]);return {ok:false,status:403,json:async()=>({error:'forbidden'})};};
  const denied=node('root',{});
  await ctx.dcRender(denied);
  assert.ok(JSON.stringify(denied).includes('forbidden'));
  assert.equal(find(denied,n=>n.tag==='button'&&n.children.includes('Start')),null);
  assert.equal(find(denied,n=>n.tag==='button'&&n.children.includes('Pause')),null);
  assert.equal(calls.at(-1)[0],'/api/data-center/status');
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
  console.log('Data Center UI wiring: PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

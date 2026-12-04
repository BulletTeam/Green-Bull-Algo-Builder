const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const src=n=>[path.join(__dirname,n),path.join(__dirname,'../builder/ui/js',n)].find(fs.existsSync);
function h(tag,attrs,...children){return {tag,attrs,children:children.flat(Infinity),append(...x){this.children.push(...x.flat(Infinity));}};}
const pane=h('pane',{}),calls=[];
function find(n,fn){if(!n||typeof n!=='object')return null;if(fn(n))return n;for(const c of n.children||[]){const r=find(c,fn);if(r)return r;}return null;}
const ctx={BROKERS:{upstox:['Upstox',[]],angel:['Angel',[]],kotak:['Kotak',[]],dhan:['Dhan',[]]},SET:{sec:'broker'},PROF:{},renderSettings:async()=>{pane.children=[];if(ctx.SET.sec==='broker')ctx.appendBrokerDataSettings(pane);},$:sel=>sel==='#t-settings .setpane'?pane:find(pane,n=>n.attrs?.id===sel.slice(1)),h,panel:(...a)=>h('panel',{},...a),saveProf:async()=>{calls.push('save');return true;},api:async(p,b)=>{calls.push([p,b.broker]);return {status:'saved_for_data_engine'};},confirm:()=>true};
vm.createContext(ctx);
assert.match(fs.readFileSync(src('91_settings.js'),'utf8'),/if \(S_ === 'broker'\) appendBrokerDataSettings\(pane\);/);
for(const name of ['88a_broker_fields.js','91a_broker_data_settings.js'])vm.runInContext(fs.readFileSync(src(name),'utf8'),ctx);
(async()=>{
 assert.ok(ctx.BROKERS.breeze[1].some(x=>x[0]==='session_token'&&x[2]));
 assert.ok(ctx.BROKERS.upstox[1].some(x=>x[0]==='analytics_token'&&x[2]));
 await ctx.renderSettings();
 const dhan=find(pane,n=>n.children?.some(x=>x?.attrs?.id==='bc-result-dhan'));
 const use=find(dhan,n=>n.tag==='button'&&n.children.includes('Save & Use for Data Engine'));
 assert.ok(use); await use.attrs.on.click({currentTarget:use});
 assert.deepEqual(calls,['save',['/api/profile/data-broker-activate','dhan']]);
 assert.equal(ctx.$('#bc-result-dhan').textContent,'saved_for_data_engine');
 const fyers=find(pane,n=>n.children?.some(x=>x?.attrs?.id==='bc-result-fyers'));
 assert.equal(find(fyers,n=>n.tag==='button'),null);
 ctx.SET.sec='general';await ctx.renderSettings();assert.equal(pane.children.length,0);
 console.log('Profile broker UI wiring: PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

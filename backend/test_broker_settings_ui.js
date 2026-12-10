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
const profileSource=fs.readFileSync(src('88_profile.js'),'utf8');
assert.match(profileSource,/const visible = \['dhan','upstox','kotak','groww'\]/);
assert.match(profileSource,/Slot 5 · Reserved/);
assert.match(profileSource,/Slot 6 · Reserved/);
assert.match(profileSource,/No recipient has been granted access here/);
assert.ok(profileSource.includes("value: secret ?"));
assert.match(fs.readFileSync(src('91_settings.js'),'utf8'),/if \(S_ === 'broker'\) appendBrokerDataSettings\(pane\);/);
for(const name of ['88a_broker_fields.js','91a_broker_data_settings.js'])vm.runInContext(fs.readFileSync(src(name),'utf8'),ctx);
(async()=>{
 const slots=JSON.parse(JSON.stringify(ctx.profileBrokerSlots()));
 assert.deepEqual(slots.map(x=>x.provider),['dhan','upstox','kotak','groww',null,null]);
 assert.deepEqual(slots.map(x=>x.slot),[1,2,3,4,5,6]);
 assert.equal(slots.filter(x=>x.reserved).length,2);
 slots[0].provider='wrong';assert.equal(ctx.profileBrokerSlots()[0].provider,'dhan');
 assert.ok(ctx.BROKERS.breeze[1].some(x=>x[0]==='session_token'&&x[2]));
 assert.ok(ctx.BROKERS.upstox[1].some(x=>x[0]==='analytics_token'&&x[2]));
 await ctx.renderSettings();
 const dhan=find(pane,n=>n.children?.some(x=>x?.attrs?.id==='bc-result-dhan'));
 const use=find(dhan,n=>n.tag==='button'&&n.children.includes('Save & Use for Data Engine'));
 assert.ok(use); await use.attrs.on.click({currentTarget:use});
 assert.deepEqual(calls,['save',['/api/profile/data-broker-activate','dhan']]);
 assert.equal(ctx.$('#bc-result-dhan').textContent,'saved_for_data_engine');
 const reserved=find(pane,n=>n.attrs?.['data-slot']===5);
 assert.ok(reserved);assert.equal(find(reserved,n=>n.tag==='button'),null);
 assert.equal(find(pane,n=>n.attrs?.id==='bc-result-fyers'),null);
 assert.ok(ctx.$('#bc-result-groww'));
 // Legacy data-engine settings are separate from the six-slot secure registry.
 // A failed or partial operation must never look like a connected live broker.
 for(const status of ['token_missing','probe_failed','http_401','rate_limited','adapter_pending']){
   ctx.api=async()=>({status});
   await ctx.renderSettings();
   const card=find(pane,n=>n.children?.some(x=>x?.attrs?.id==='bc-result-dhan'));
   const test=find(card,n=>n.tag==='button'&&n.children.includes('Save & Test'));
   await test.attrs.on.click({currentTarget:test});
   assert.equal(ctx.$('#bc-result-dhan').textContent,status);
   assert.equal(test.disabled,false);
 }
 ctx.api=async()=>{throw Error('fixture private transport failure');};
 await ctx.renderSettings();
 const card=find(pane,n=>n.children?.some(x=>x?.attrs?.id==='bc-result-dhan'));
 const test=find(card,n=>n.tag==='button'&&n.children.includes('Save & Test'));
 await test.attrs.on.click({currentTarget:test});
 assert.equal(ctx.$('#bc-result-dhan').textContent,'Broker operation failed');
 assert.equal(test.disabled,false);
 // The secure registry is the backend source of truth, not legacy broker labels.
 const migration=path.join(__dirname,'pg_migrations/core/versions/067_broker_slots.py');
 const registry=fs.readFileSync(migration,'utf8');
 for(const [slot,provider] of [[1,'dhan'],[2,'upstox'],[3,'kotak'],[4,'groww']])
   assert.ok(registry.includes("("+slot+",'"+provider+"'"));
 assert.ok(registry.includes("(5,NULL,'Reserved 1',true),(6,NULL,'Reserved 2',true)"));
 const accounts=fs.readFileSync(path.join(__dirname,'gb_backend/workspace/accounts.py'),'utf8');
 assert.match(accounts,/SELECT slot,provider,display_name,reserved FROM gb_private\.broker_slots ORDER BY slot/);
 assert.match(accounts,/"slots":\[dict\(r\) for r in slots\]/);
 ctx.SET.sec='general';await ctx.renderSettings();assert.equal(pane.children.length,0);
 console.log('Profile broker UI wiring: PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

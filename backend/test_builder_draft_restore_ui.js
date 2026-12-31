'use strict';
// Actual Builder field controls + Run click handler. Storage is an in-memory
// fixture for the existing ab_S2 browser draft, no backend or broker requests.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const core=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/00_core.js'),'utf8');
const tabs=fs.readFileSync(path.join(__dirname,'../builder/ui/js/75_tabs.js'),'utf8');
const saved=new Map(),runs=[],nodes=[];
function element(tag,attrs={},...kids){
  const n={tag,attrs,children:kids,listeners:{},value:String(attrs.value??''),validity:{},hidden:false,style:{},textContent:'',
    get valueAsNumber(){return this.value.trim()===''?NaN:Number(this.value);},
    addEventListener(k,fn){this.listeners[k]=fn;},setAttribute(k,v){this.attrs[k]=String(v);},removeAttribute(k){delete this.attrs[k];},
    reportValidity(){this.reported=true;},focus(){this.focused=true;},setCustomValidity(v){this.customValidity=v;},
    append(...xs){this.children.push(...xs);}};
  nodes.push(n);return n;
}
const run=element('button'),status=element('span'),root=element('main');
const doc={querySelector(s){
  if(s==='#run')return run;if(s==='#status')return status;
  if(s==='#t-build input[data-gb-draft-number][aria-invalid="true"]')return nodes.find(n=>n.attrs['data-gb-draft-number']&&n.attrs['aria-invalid']==='true')||null;
  if(s==='#t-build')return root;return null;
}};
const seed={general:{lots:2,win_from:'09:25',from:''},ind:{},cases:[]};
const ctx=vm.createContext({document:doc,window:{addEventListener(){}},localStorage:{setItem:(k,v)=>saved.set(k,v),getItem:k=>saved.get(k)||null},
  sessionStorage:{},setTimeout(){},create:element,seed,runJob:async p=>{runs.push(JSON.parse(JSON.stringify(p)));return null;}});
vm.runInContext(core,ctx);vm.runInContext('h=create; S=JSON.parse(JSON.stringify(seed))',ctx);
const lot=vm.runInContext("numCtl('general.lots','Lots',1)",ctx);
const time=vm.runInContext("txtCtl('general.win_from')",ctx);
lot.value='7';lot.listeners.input?.({});
time.value='10:15';time.listeners.input?.({});
assert.equal(JSON.parse(saved.get('ab_S2')||'null')?.general.lots,7,'unblurred numeric edit must already persist for reload');
assert.equal(JSON.parse(saved.get('ab_S2')).general.win_from,'10:15','unblurred text edit must already persist for reload');
lot.value='';lot.listeners.input?.({});lot.listeners.change?.({});
assert.equal(JSON.parse(saved.get('ab_S2')).general.lots,7,'invalid blank cannot overwrite a real lot count with zero');
assert.equal(lot.attrs['aria-invalid'],'true');
vm.runInContext(tabs,ctx);
(async()=>{
  vm.runInContext('GB_DRAFT_RECOVERY={raw:"damaged"}',ctx);await run.listeners.click();assert.equal(runs.length,0);assert.match(status.textContent,/Resolve browser draft recovery/);vm.runInContext('GB_DRAFT_RECOVERY=null',ctx);
  await run.listeners.click();assert.equal(runs.length,0,'Run must not submit the previous hidden value while field is invalid');
  assert.match(status.textContent,/numeric input/i);assert.equal(lot.reported,true);
  lot.value='0';lot.listeners.input?.({});assert.equal(JSON.parse(saved.get('ab_S2')).general.lots,0,'explicit numeric zero remains valid');
  assert.notEqual(lot.attrs['aria-invalid'],'true');
  lot.value='1e';lot.validity.badInput=true;lot.listeners.input?.({});assert.equal(JSON.parse(saved.get('ab_S2')).general.lots,0,'incomplete exponent is not coerced');
  lot.value='3';lot.validity.badInput=false;lot.listeners.input?.({});await run.listeners.click();
  assert.equal(runs.length,1);assert.equal(runs[0].settings.general.lots,3);assert.equal(runs[0].settings.general.win_from,'10:15');
  assert.doesNotMatch(status.textContent,/invalid numeric input/i,'warning clears after valid correction');
  lot.value='-1';lot.validity.rangeUnderflow=true;lot.listeners.input?.({});
  assert.equal(JSON.parse(saved.get('ab_S2')).general.lots,3,'declared numeric lower bound is respected');
  lot.validity.rangeUnderflow=false;
  const write=ctx.localStorage.setItem;ctx.localStorage.setItem=()=>{throw Error('quota exceeded');};
  lot.value='8';lot.listeners.input?.({});
  assert.equal(vm.runInContext('S.general.lots',ctx),8,'editing continues in current tab');
  assert.equal(JSON.parse(saved.get('ab_S2')).general.lots,3,'failed storage cannot be claimed saved');
  assert.match(status.textContent,/could not be saved/);
  ctx.localStorage.setItem=write;lot.listeners.change?.({});
  assert.equal(JSON.parse(saved.get('ab_S2')).general.lots,8);assert.match(status.textContent,/saved in this browser/);
  // The same restore helper used by 99_init.js can reload the saved draft.
  const restored=vm.runInContext('META={defaults:seed,case:{entry:[],exit:[]},slot:{}};S=fixSettings(JSON.parse(localStorage.getItem("ab_S2")));S',ctx);
  assert.equal(restored.general.lots,8);assert.equal(restored.general.win_from,'10:15');
  // New strike mode starts without a fixed field. Use the actual core
  // select and number event callbacks (no default zero or hidden ATM).
  vm.runInContext("S.cases=[{strike:{mode:'offset',off:0}}]",ctx);
  const mode=vm.runInContext("selCtl('cases.0.strike.mode',[['offset','ATM'],['fixed','Fixed strike']])",ctx);
  mode.value='fixed';mode.listeners.change();
  assert.equal(JSON.parse(saved.get('ab_S2')).cases[0].strike.mode,'fixed');
  assert.equal(JSON.parse(saved.get('ab_S2')).cases[0].strike.fixed,undefined);
  const exact=vm.runInContext("numCtl('cases.0.strike.fixed','Exact strike','any')",ctx);
  assert.equal(exact.value,'');
  exact.value='24100';exact.listeners.input();
  assert.deepEqual(JSON.parse(saved.get('ab_S2')).cases[0].strike,{mode:'fixed',off:0,fixed:24100});
  console.log('Builder fixed-strike mode change, blank field and exact draft persistence PASS');
  const exp=vm.runInContext("selCtl('cases.0.exp',[['near','Near'],['next','Next'],['selected','Selected date']])",ctx);
  exp.value='selected';exp.listeners.change();
  const date=vm.runInContext("txtCtl('cases.0.expiry_date','YYYY-MM-DD')",ctx);
  assert.equal(date.value,'');
  date.value='2026-12-24';date.listeners.input?.({});
  const selected=JSON.parse(saved.get('ab_S2')).cases[0];
  assert.equal(selected.exp,'selected');assert.equal(selected.expiry_date,'2026-12-24');
  console.log('Builder explicit selected expiry date draft persistence PASS');

  console.log('Builder unblurred draft restore, invalid numeric input gate, explicit zero, current Run snapshot and storage failure PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

'use strict';
// Actual local Builder leg and case card callbacks with synthetic draft only.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/10_build.js'),'utf8');
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function h(tag,attrs={},...kids){
  return {tag,attrs,children:kids.flat(8).filter(x=>x!=null),listeners:attrs.on||{},isConnected:true,
    append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},addEventListener(k,f){this.listeners[k]=f;},
    querySelector(q){return this.invalid||null;},value:String(attrs.value??''),style:{}};
}
const clone=x=>JSON.parse(JSON.stringify(x));
const main={action:'SELL',opt:'PE',role:'main',exp:'next',lots:3,strike:{mode:'offset',off:-2,search_steps:6,delta:.3},
  sl:{mode:'pct',val:8},tp:{mode:'rr',val:2},trail:{mode:'step',trig:12,move:4,unit:'pts'},be:{on:true,val:10},
  tg:{on:true,unit:'pct',t1:{val:15,qty:25},t2:{on:true,val:30,qty:50},a1:{mode:'be',val:0},a2:{mode:'t1',val:0}}};
const hedge={...clone(main),action:'BUY',opt:'CE',role:'hedge',exp:'near',lots:1};
const base={...clone(main),name:'Case A',trigger:'cond',on:true,entry:[],exit:[],basket:{},legs:null};
const c={...clone(base),legs:[clone(main),clone(hedge)]},single=clone(base);
const S={general:{lots:2,chart:'spot',win_from:'09:15',win_to:'15:00',sqoff:'15:20'},cases:[c,single]};
const snapshots=[],renders=[],status={textContent:''},notices=[];
const ctx=vm.createContext({S,META:{case_templates:{}},h,F:(_,v)=>v,FC:(_,v)=>v,selCtl:(p,opts)=>h('select',{path:p,opts}),numCtl:(p)=>h('input',{path:p}),txtCtl:(p)=>h('input',{path:p}),chkCtl:()=>h('input'),OFFS:[],
  sessionStorage:{getItem:()=>null,setItem(){}},$:(sel)=>status,persist:()=>{snapshots.push(clone(S));return true;},render:()=>renders.push(1),toastMsg:t=>notices.push(t),
  stub:()=>h('div'),empty:()=>[],detail:(_,__,...x)=>h('details',{},...x)});
vm.runInContext(source,ctx);vm.runInContext('renderBuild=render;tgBlock=empty;condBlock=stub;dtl=detail',ctx);
function copy(card,label){const button=find(card,n=>n.attrs['aria-label']===label);assert.ok(button,'rendered '+label+' control');return button;}
const card=vm.runInContext('legCard(0,0)',ctx),btn=copy(card,'Copy leg 1');
btn.listeners.click();
assert.equal(c.legs.length,3);assert.deepEqual(clone(c.legs[0]),main);assert.deepEqual(clone(c.legs[1]),main);assert.deepEqual(clone(c.legs[2]),hedge);
assert.notEqual(c.legs[0],c.legs[1]);assert.notEqual(c.legs[0].strike,c.legs[1].strike);assert.notEqual(c.legs[0].tg.t1,c.legs[1].tg.t1);
c.legs[1].tg.t1.val=77;c.legs[1].strike.off=5;assert.equal(c.legs[0].tg.t1.val,15);assert.equal(c.legs[0].strike.off,-2);
assert.equal(snapshots.length,1);assert.equal(snapshots[0].cases[0].legs.length,3);assert.equal(renders.length,1);
card.isConnected=false;btn.listeners.click();assert.equal(c.legs.length,3,'old removed control cannot duplicate another leg');
const invalidCard=vm.runInContext('legCard(0,2)',ctx);const invalid=copy(invalidCard,'Copy leg 3');
invalidCard.invalid={focus(){},reportValidity(){}};invalid.listeners.click();assert.equal(c.legs.length,3,'invalid visible input prevents copying');
const other=vm.runInContext('legCard(0,2)',ctx),otherBtn=copy(other,'Copy leg 3');otherBtn.listeners.click();
assert.equal(c.legs.length,4);assert.deepEqual(clone(c.legs[3]),hedge,'selected hedge is copied without changing action, role, expiry or quantity');
const singleCard=vm.runInContext('caseCard(1)',ctx);copy(singleCard,'Copy single leg').listeners.click();
assert.equal(single.legs.length,2);assert.deepEqual(clone(single.legs[0]),clone(single.legs[1]));
assert.equal(single.legs[0].action,base.action);assert.equal(single.legs[0].opt,base.opt);assert.notEqual(single.legs[0].sl,single.legs[1].sl);
assert.equal(single.legs[0].role,'main');assert.equal(single.legs[1].role,'main');
assert.equal(snapshots.length,3);assert.equal(renders.length,3);
const imported={...clone(base),legs:[clone(main)]};S.cases.push(imported);
const special=vm.runInContext('caseCard(2)',ctx);copy(special,'Copy single leg').listeners.click();
assert.equal(imported.legs.length,1,'imported special one-leg data is not flattened or duplicated');
assert.match(notices.at(-1),/special expiry/);assert.equal(snapshots.length,3);
const replaced=vm.runInContext('legCard(0,0)',ctx),replacedButton=copy(replaced,'Copy leg 1');
S.cases[0]={...c,legs:c.legs.slice()};replacedButton.listeners.click();assert.equal(S.cases[0].legs.length,4,'stale case identity cannot change draft');
ctx.failedPersist=()=>{status.textContent='Draft could not be saved';return false;};vm.runInContext('persist=failedPersist',ctx);
const failed=vm.runInContext('legCard(0,0)',ctx);copy(failed,'Copy leg 1').listeners.click();
assert.equal(S.cases[0].legs.length,5,'in-memory copy survives storage failure');
assert.equal(status.textContent,'Draft could not be saved','storage failure must not be overwritten by false success');
console.log('Selected leg copy, nested independence, stale/invalid control, exact single-leg conversion, imported guard and storage failure PASS');

// Fixed absolute strike is an explicit choice in the normal single and basket cards,
// with a dedicated numeric path; it isn't an offset or premium fallback.
S.cases[0].legs[0].strike={mode:'fixed',fixed:24100};
const fixedLeg=vm.runInContext('legCard(0,0)',ctx);
const fixedLegSel=find(fixedLeg,n=>n.attrs.path==='cases.0.legs.0.strike.mode');
assert.ok(fixedLegSel.attrs.opts.some(([v])=>v==='fixed'));
assert.ok(find(fixedLeg,n=>n.attrs.path==='cases.0.legs.0.strike.fixed'));
const fixedSingle={...clone(base),strike:{mode:'fixed',fixed:23950},legs:null};
S.cases.push(fixedSingle);
const fixedSingleCard=vm.runInContext('caseCard(3)',ctx);
const fixedSingleSel=find(fixedSingleCard,n=>n.attrs.path==='cases.3.strike.mode');
assert.ok(fixedSingleSel.attrs.opts.some(([v])=>v==='fixed'));
assert.ok(find(fixedSingleCard,n=>n.attrs.path==='cases.3.strike.fixed'));
console.log('Absolute fixed-strike controls PASS');

// Exact expiry is persisted strategy data, not merely the payoff preview's date selector.
S.cases[0].legs[0].exp='selected';S.cases[0].legs[0].expiry_date='2026-12-24';
const datedLeg=vm.runInContext('legCard(0,0)',ctx);
assert.ok(find(datedLeg,n=>n.attrs.path==='cases.0.legs.0.exp').attrs.opts.some(([v])=>v==='selected'));
assert.ok(find(datedLeg,n=>n.attrs.path==='cases.0.legs.0.expiry_date'));
fixedSingle.exp='selected';fixedSingle.expiry_date='2026-12-24';
const datedSingle=vm.runInContext('caseCard(3)',ctx);
assert.ok(find(datedSingle,n=>n.attrs.path==='cases.3.expiry_date'));
const copiedDate=vm.runInContext('legFromCaseJS(S.cases[3])',ctx);
assert.equal(copiedDate.exp,'selected');assert.equal(copiedDate.expiry_date,'2026-12-24');
console.log('Explicit selected expiry controls and copied identity PASS');

const matchPreview=vm.runInContext('payoffPreviewMatches',ctx);
const selectedPreview={source:'historical_dataset',date:'2026-12-03',time:'09:16',expiry:'2026-12-24',
  base_expiry:'2026-12-10',legs:[{act:'BUY',opt:'CE',ex:'2026-12-24',qty:10,premium:100}]};
assert.equal(matchPreview(selectedPreview,'2026-12-03','2026-12-10'),true);
assert.equal(matchPreview(selectedPreview,'2026-12-03','2026-12-17'),false);
assert.equal(matchPreview({...selectedPreview,base_expiry:'2026-12-31'},'2026-12-03','2026-12-31'),false);
console.log('Selected payoff actual terminal expiry and base request identity PASS');

const representable=vm.runInContext('singleLegRepresentable',ctx);
assert.equal(representable({exp:'next',lots:1,role:'main'}),true);
assert.equal(representable({exp:'selected',expiry_date:'2026-12-24',lots:1,role:'main'}),true);
assert.equal(representable({exp:'selected',lots:1,role:'main'}),false);
assert.equal(representable({exp:'selected',expiry_date:'2026-02-30',lots:1,role:'main'}),false);
assert.equal(representable({exp:'selected',expiry_date:'2026-12-24',lots:1,role:'hedge'}),false);
const invalidSelected={...clone(base),legs:[{...clone(main),lots:1,role:'main',exp:'selected'}]};
S.cases.push(invalidSelected);
const beforeInvalid=JSON.stringify(invalidSelected);
assert.equal(vm.runInContext('backToSingle(S.cases.at(-1))',ctx),false);
assert.equal(JSON.stringify(invalidSelected),beforeInvalid,'malformed selected date must not erase leg identity');
console.log('Next/selected valid single conversion and malformed date fail-closed PASS');

'use strict';
// Actual Builder condition-source selector and picker, with the real META
// source tuple shape. Only a presentation preference is stored in this fixture.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/10_build.js'),'utf8');
const nodes=[],stored=new Map();
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function h(tag,attrs={},...kids){
  const n={tag,attrs,children:kids.flat(9).filter(x=>x!=null),listeners:attrs.on||{},style:{},value:String(attrs.value??''),checked:!!attrs.checked,disabled:!!attrs.disabled,textContent:'',
    append(...xs){this.children.push(...xs.flat(9).filter(x=>x!=null));},replaceChildren(...xs){this.children=[];this.append(...xs);},
    addEventListener(k,f){this.listeners[k]=f;},set innerHTML(v){this.children=[];},get innerHTML(){return '';},
    setAttribute(k,v){this.attrs[k]=String(v);}};nodes.push(n);return n;
}
const S={cases:[{entry:[{on:true,l:'rsi',r:'number',op:'above'}],exit:[{on:false,l:'adx',r:'close',op:'above'}]}]};
const META={sources:[['close','Close','Price'],['open','Open','Price'],['high','High','Price'],['number','Number','Value'],['rsi','RSI','Indicator'],['adx','ADX','Indicator'],['macd_l','MACD Line','Indicator'],['bbup','BB Upper','Indicator'],['orbh','ORB High','ORB'],['volume','Volume','Volume']]};
const doc={querySelectorAll:()=>nodes.filter(n=>n.tag==='select'&&n.attrs['data-gb-condition-source']),querySelector:s=>nodes.find(n=>s==='#gbConditionSourcePicker'&&n.attrs.id==='gbConditionSourcePicker')||null};
const getp=p=>p.split('.').reduce((o,k)=>o[k],S);
const ctx=vm.createContext({S,META,h,F:(_,v)=>v,getp,document:doc,localStorage:{getItem:k=>stored.get(k)||null,setItem:(k,v)=>stored.set(k,v)},
  sessionStorage:{getItem:()=>null},detail:(_,__,...kids)=>h('details',{},...kids)});
vm.runInContext(source,ctx);vm.runInContext('dtl=detail',ctx);
const options=n=>n.children.flatMap(x=>x.tag==='optgroup'?x.children:x).filter(x=>x.tag==='option').map(x=>x.attrs.value);
const left=vm.runInContext("srcSel('cases.0.entry.0.l',true)",ctx),right=vm.runInContext("srcSel('cases.0.entry.0.r',false)",ctx);
assert.ok(options(left).includes('close')&&options(left).includes('rsi')&&options(left).includes('adx'),'price fields and used indicators must remain available');
assert.ok(!options(left).includes('macd_l')&&!options(left).includes('bbup')&&!options(left).includes('orbh'),'unselected indicators must not clutter actual condition dropdown');
assert.ok(!options(left).includes('number'));assert.ok(options(right).includes('number'));
const picker=vm.runInContext('conditionSourcePicker()',ctx);
const check=id=>find(picker,n=>n.tag==='input'&&n.attrs['data-gb-condition-choice']===id);
assert.ok(check('rsi').disabled&&check('rsi').checked,'existing rule source is pinned in picker');
assert.ok(check('adx').disabled&&check('adx').checked,'disabled rules retain their source identity');
const macd=check('macd_l');macd.checked=true;macd.listeners.change();
assert.ok(options(left).includes('macd_l')&&options(right).includes('macd_l'),'selected indicator appears immediately in both selectors');
assert.ok(!options(left).includes('bbup'));assert.equal(left.value,'rsi');assert.equal(right.value,'number');
assert.deepEqual(JSON.parse(stored.get('gb_builder_condition_sources')),['macd_l']);
const reloaded=vm.createContext({S,META,h,getp,localStorage:{getItem:k=>stored.get(k)||null},sessionStorage:{getItem:()=>null}});
vm.runInContext(source,reloaded);
assert.ok(options(vm.runInContext("srcSel('cases.0.entry.0.l',true)",reloaded)).includes('macd_l'),'selected indicator preference reloads without changing strategy');
check('adx').checked=false;check('adx').listeners.change();assert.equal(check('adx').checked,true,'used source cannot be removed by synthetic change either');
macd.checked=false;macd.listeners.change();assert.ok(!options(left).includes('macd_l'));assert.equal(S.cases[0].entry[0].l,'rsi');
const search=find(picker,n=>n.attrs['aria-label']==='Find condition indicators');search.value='BB Upper';search.listeners.input();
assert.ok(check('bbup'));assert.ok(!check('macd_l'),'picker search only filters chooser, not current rule selections');
assert.ok(options(left).includes('rsi'));
S.cases[0].entry[0].l='bbup';vm.runInContext('refreshConditionSources()',ctx);
assert.equal(left.value,'bbup');assert.ok(options(left).includes('bbup'));assert.ok(!options(left).includes('rsi'),'old source no longer used or selected disappears after rule edit');
assert.ok(check('bbup').checked&&check('bbup').disabled,'new rule source is pinned automatically');
S.cases[0].entry[0].l='legacy_unavailable';
const unknown=vm.runInContext("srcSel('cases.0.entry.0.l',true)",ctx);
assert.equal(unknown.value,'legacy_unavailable');assert.ok(options(unknown).includes('legacy_unavailable'),'unknown existing source remains explicit rather than substituted');
assert.ok(find(unknown,n=>n.tag==='option'&&n.attrs.value==='legacy_unavailable').attrs.disabled);
assert.deepEqual([...stored.keys()],['gb_builder_condition_sources'],'only UI selection preference is stored, no draft mutation');
console.log('Condition source selection, used/disabled preservation, search and unavailable source PASS');

// Exercise the actual Builder rule-row formula controls and actual text control
// setter, not a separate parser or fake persistence action.
const core=fs.readFileSync(path.join(__dirname,'../builder/ui/js/00_core.js'),'utf8');
ctx.setp=(p,v)=>{const keys=p.split('.');let target=S;for(const k of keys.slice(0,-1))target=target[k];target[keys.at(-1)]=v;};
ctx.numCtl=(p)=>h('input',{type:'number','data-path':p,value:getp(p)});
ctx.selCtl=(p)=>h('select',{'data-path':p,value:getp(p)});
ctx.chkCtl=(p)=>h('input',{type:'checkbox','data-path':p,checked:!!getp(p)});
ctx.renderBuild=()=>{};ctx.persist=()=>{};META.ops=[['above','Above']];
vm.runInContext(core.slice(core.indexOf('function txtCtl('),core.indexOf('function chkCtl(')),ctx);
Object.assign(S.cases[0].entry[0],{l:'close',r:'number',ls:0,rs:0,num:0,left_formula:'',right_formula:'bbup * 1.01'});
const row=vm.runInContext("condRow('cases.0.entry',S.cases[0].entry,0,'Case 1','Entry')",ctx);
const leftFormula=find(row,n=>n.attrs['aria-label']==='Case 1 Entry#1 left formula');
const rightFormula=find(row,n=>n.attrs['aria-label']==='Case 1 Entry#1 right formula');
assert.ok(leftFormula&&rightFormula);assert.equal(rightFormula.value,'bbup * 1.01');
assert.ok(find(row,n=>n.attrs['data-path']==='cases.0.entry.0.rs'),'right formula exposes existing right shift even when fallback is number');
leftFormula.value='(close-open)/open*100 + macd_l';leftFormula.listeners.input();leftFormula.listeners.change();
assert.equal(S.cases[0].entry[0].left_formula,'(close-open)/open*100 + macd_l');
assert.ok(vm.runInContext("conditionSourcesUsed().has('macd_l')",ctx),'formula source pins its indicator');
assert.ok(vm.runInContext("caseHasFormula(S.cases[0])",ctx));
assert.throws(()=>vm.runInContext("mirrorCase(S.cases[0])",ctx),/mirrored explicitly/);
console.log('Custom formula input, exact draft persistence, right shift and mirror guard PASS');

// Actual paired-index selector pins a distinct primary/secondary identity;
// reference source visibility follows the binding, and clearing a binding
// never silently rewrites an existing saved operand.
S.general={};META.info={inst:'N50'};
META.sources.push(['ref_close','Secondary close','Paired index research'],['ref_volume','Secondary volume','Paired index research']);
ctx.setActive=()=>{};
assert.ok(!vm.runInContext("conditionSourceCatalog().some(x=>x[0]==='ref_close')",ctx));
const paired=vm.runInContext('pairedIndexPanel()',ctx);
const secondary=find(paired,n=>n.attrs['aria-label']==='Pinned secondary index (historical research only)');
assert.ok(secondary);
assert.ok(!options(secondary).includes('N50'),'primary is not a valid secondary');
secondary.value='BN';secondary.onchange();
assert.equal(S.general.secondary_index,'BN');
assert.ok(vm.runInContext("conditionSourceCatalog().some(x=>x[0]==='ref_close')",ctx));
S.cases[0].entry[0].r='ref_close';
secondary.value='';secondary.onchange();
assert.ok(!Object.hasOwn(S.general,'secondary_index'));
assert.equal(S.cases[0].entry[0].r,'ref_close','clearing binding retains explicitly unresolved operand for user correction');
assert.ok(vm.runInContext("conditionSourceCatalog().some(x=>x[0]==='ref_close')",ctx));
console.log('Pinned distinct secondary index and no silent source rewrite PASS');

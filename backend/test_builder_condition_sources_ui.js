'use strict';
// Actual Builder condition-source selector and picker, with the real META
// source tuple shape. Only a presentation preference is stored in this fixture.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/10_build.js'),'utf8');
const nodes=[],stored=new Map();
function find(n,p){return n&&typeof n==='object'&&(p(n)?n:n.children.map(x=>find(x,p)).find(Boolean));}
function h(tag,attrs={},...kids){
  const n={tag,attrs,children:kids.flat(9).filter(x=>x!=null),listeners:attrs.on||{},value:String(attrs.value??''),checked:!!attrs.checked,disabled:!!attrs.disabled,textContent:'',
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

'use strict';
// Actual local Builder Strategy Library renderer, with synthetic saved metadata.
// No server calls, files, brokerage or persistent strategy mutations.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/45_library.js'),'utf8');
function find(node,predicate){
  if(!node||typeof node!=='object')return null;
  return predicate(node)?node:node.children.map(x=>find(x,predicate)).find(Boolean);
}
function element(tag,attrs={},...kids){
  const e={tag,attrs,children:[],listeners:attrs.on||{},value:attrs.value||'',scrollLeft:0,
    append(...xs){this.children.push(...xs.flat(8).filter(x=>x!=null));},
    replaceChildren(...xs){this.children=[];this.append(...xs);},
    setAttribute(k,v){this.attrs[k]=String(v);},
    addEventListener(k,fn){this.listeners[k]=fn;},
    querySelector(q){return find(this,n=>q.startsWith('.')&&String(n.className||n.attrs.class||'').split(' ').includes(q.slice(1)));},
    set innerHTML(v){this.children=[];},get innerHTML(){return '';},
    set className(v){this.attrs.class=v;},get className(){return this.attrs.class||'';},
  };
  e.append(...kids);return e;
}
function text(n){return typeof n==='object'?n.children.map(text).join(' '):String(n);}
const root=element('main'),saved=new Map(),calls=[];
const items=[
  {id:'pos',name:'STRAT_POSITIVE',folder:'F',pinned:false,summary:{net:250,pf:2,n:1,win:100,dd:0}},
  {id:'zero',name:'STRAT_ZERO',folder:'F',pinned:false,summary:{net:0,pf:0,n:0,win:0,dd:0}},
  {id:'neg',name:'STRAT_NEGATIVE',folder:'F',pinned:false,summary:{net:-50,pf:0.5,n:2,win:0,dd:50}},
  {id:'missing',name:'STRAT_MISSING',folder:'F',pinned:false,summary:null},
  {id:'partial',name:'STRAT_PARTIAL',folder:'F',pinned:false,summary:{net:'42',pf:null,n:0,win:0}},
  {id:'pin',name:'STRAT_PINNED',folder:'F',pinned:true,summary:{net:-250,pf:0,n:1,win:0,dd:250}},
];
const state={folder:'all',q:'',sort:'net',active:null,trashItems:[]};
const ctx=vm.createContext({h:element,$:()=>root,F:(label,node)=>element('label',{},label,node),
  META:{vault:{folders:['F','Other'],items,trash:0},presets:{builtin:{}}},S:{general:{}},VLT:state,
  localStorage:{getItem:k=>saved.get(k)||null,setItem:(k,v)=>saved.set(k,v)},
  inr:v=>'₹'+v,saveStrategy(){},updateActive(){},setActive(){},api:async(...args)=>{calls.push(args);throw Error('Unexpected API');}});
vm.runInContext(source,ctx);vm.runInContext('renderPortfolio=()=>{};renderPresets()',ctx);
let rendered=text(root);
assert.ok(rendered.indexOf('STRAT_PINNED')<rendered.indexOf('STRAT_POSITIVE'),'pinned strategy priority preserved');
assert.ok(rendered.indexOf('STRAT_POSITIVE')<rendered.indexOf('STRAT_ZERO') && rendered.indexOf('STRAT_ZERO')<rendered.indexOf('STRAT_NEGATIVE'),'zero net belongs above negative net, not missing');
assert.ok(rendered.indexOf('STRAT_NEGATIVE')<rendered.indexOf('STRAT_MISSING'),'missing summary always last amongst unpinned strategies');
assert.match(rendered,/STRAT_PARTIAL.*Trades 0 \| Net Unavailable \| PF Unavailable \| Win 0% \| DD Unavailable/,'missing metrics are not zero; zero count/win remain known');
const box=()=>root.querySelector('.gb-library-cards'),grid=()=>find(root,n=>n.attrs['aria-label']==='Grid view'),list=()=>find(root,n=>n.attrs['aria-label']==='List view');
assert.ok(box()&&grid()&&list(),'Library exposes accessible list/grid view controls');
assert.equal(grid().attrs['aria-pressed'],'true');assert.match(box().className,/gb-library-grid/);
list().listeners.click();assert.equal(list().attrs['aria-pressed'],'true');assert.equal(saved.get('gb_library_layout'),'list');assert.equal(grid().attrs['aria-pressed'],'false');assert.doesNotMatch(box().className,/gb-library-grid/);
vm.runInContext('renderPresets()',ctx);assert.equal(list().attrs['aria-pressed'],'true','chosen mode survives Library redraw');
grid().listeners.click();assert.equal(grid().attrs['aria-pressed'],'true');
const tabs=root.querySelector('.gb-library-folders');tabs.scrollLeft=187;vm.runInContext('renderPresets()',ctx);assert.equal(root.querySelector('.gb-library-folders').scrollLeft,187,'folder scroll retained after redraw');
const sort=find(root,n=>n.attrs['aria-label']==='Sort strategies');sort.value='pf';sort.listeners.change();
rendered=text(root);assert.ok(rendered.indexOf('STRAT_ZERO')<rendered.indexOf('STRAT_MISSING'),'zero PF is known, not missing');
const search=find(root,n=>n.attrs['aria-label']==='Search strategies');search.value='STRAT_ZERO';search.listeners.input();
assert.match(text(box()),/STRAT_ZERO/);assert.doesNotMatch(text(box()),/STRAT_NEGATIVE/);
search.value='NO_MATCH';search.listeners.input();assert.match(text(box()),/No matching strategies/);
const css=fs.readFileSync(path.join(__dirname,'../builder/ui/css/96_library.css'),'utf8');
assert.match(css,/\.gb-library-cards\{[^}]*grid-template-columns:minmax\(0,1fr\)/,'one column by default on mobile');
assert.match(css,/@media\(min-width:900px\)\{\s*\.gb-library-grid\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/,'two columns in desktop grid mode');
assert.deepEqual([...saved.keys()],['gb_library_layout'],'only the display preference is retained locally');
assert.deepEqual(calls,[],'view/search/sort toggles do not call API');
console.log('Strategy Library grid/list, scroll, metric sorting and search PASS');

'use strict';
// Real Builder Paper form and selection contract; no provider calls.
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),path=require('path');
const nodes=new Map(),calls=[],alerts=[];
function h(tag,attrs={},...children){return {tag,attrs,children:children.flat(9),value:String(attrs.value??''),disabled:!!attrs.disabled,isConnected:true,
 append(...kids){this.children.push(...kids.flat(9));},replaceChildren(...kids){this.children=kids;},
 addEventListener(k,f){this[k]=f;},set innerHTML(_){this.children=[];}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,h('div'));return nodes.get(id);};
const pick=(node,pred)=>node&&typeof node==='object'&&(pred(node)?node:node.children.map(c=>pick(c,pred)).find(Boolean));
const a='a'.repeat(64),b='b'.repeat(64),id='same-strategy';
const items=[{id,name:'Latest B',paper_revisions:[{name:'B',inst:'N50',snapshot_hash:b},{name:'A',inst:'N50',snapshot_hash:a}]},
 {id:'legacy',name:'summary only'},{id:'bad',paper_revisions:[{name:'X',inst:'N50',snapshot_hash:a},{name:'X',inst:'N50',snapshot_hash:a}]}];
const context=vm.createContext({h,$,F:(_label,node)=>node,META:{info:{inst:'N50',spot_to:'2026-12-30'}},items,
 window:{},PM:{},showTab:t=>calls.push(['nav',t]),alert:x=>alerts.push(x),
 api:async(p,body)=>{calls.push([p,body]);return p==='/api/paper/start'?{id:'fixture'}:{items};},
 clearInterval(){},setInterval(){},console});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../builder/ui/js/70_paper.js'),'utf8'),context);
vm.runInContext("PP.library=items;drawPaperStat=()=>{};paperPoll=()=>{};drawPaperForm();",context);
const form=$('#pp-form');let select=pick(form,n=>n.attrs?.['aria-label']==='Saved strategy revision');
assert.deepEqual(select.children.map(x=>x.value),['',JSON.stringify([id,b]),JSON.stringify([id,a])]);
(async()=>{
 const start=()=>pick(form,n=>n.tag==='button'&&n.children.includes('▶ পেপার শুরু'));
 await start().attrs.on.click({currentTarget:start()});assert.equal(calls.filter(c=>c[0]==='/api/paper/start').length,0);
 select.value=JSON.stringify([id,a]);select.onchange();
 // Reordering/reloading the Library must not convert A to newest B.
 vm.runInContext("PP.library[0].paper_revisions.reverse();drawPaperForm()",context);
 await start().attrs.on.click({currentTarget:start()});
 const request=calls.find(c=>c[0]==='/api/paper/start')[1];
 assert.equal(request.strategy_id,id);assert.equal(request.snapshot_hash,a);assert.ok(!('settings' in request));
 vm.runInContext("paperOpenRevision(paperRevisionOptions(items,'N50').find(r=>r.snapshot_hash==='a'.repeat(64)))",context);
 assert.equal(context.PM.tab,'strat');assert.equal(vm.runInContext('PP.pendingRevision',context),JSON.stringify([id,a]));
 assert.ok(calls.some(c=>c[0]==='nav'&&c[1]==='paper'));
 console.log('Builder Paper exact A selection after B, legacy/ambiguous excluded, no draft payload PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});

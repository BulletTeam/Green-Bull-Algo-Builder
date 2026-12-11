const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const raw=fs.readFileSync(process.argv[2]||require('node:path').join(__dirname,'gb_backend/web/desk/lab_market_workbench.py'),'utf8');
class Element {
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.attrs={};this.classList={add:()=>{}};}
 append(...children){this.children.push(...children);}
 setAttribute(key,value){this.attrs[key]=value;}
}
const document={createElementNS:(_,tag)=>new Element(tag)};
const node=(tag,text)=>new Element(tag,text);
const dockChoice=(label,options,value)=>{
 const pick=node('select','');pick.value=value;pick.options=options;const wrapper=node('label',label);wrapper.append(pick);return [wrapper,pick];
};
const context=vm.createContext({document,node,dockChoice});
for(const [start,end] of [['dockChartNumeric','dockChartAxis'],['dockEvidenceBars','dockEquation']]){
 vm.runInContext(raw.slice(raw.indexOf('function '+start+'('),raw.indexOf('function '+end+'(')),context);
}
let host=node('div','');
context.dockEvidenceBars(host,[['up','5'],['down','-2'],['flat',0],['missing',null]],'Directional data','units');
assert.equal(host.children[1].attrs['aria-label'],'Directional data · units');
const svg=host.children[1], rects=svg.children.filter(i=>i.tag==='rect');
assert.equal(rects.length,3);
assert.equal(rects[1].attrs.fill,'#FF4057');
assert.equal(rects[2].attrs.height,1);
assert.ok(svg.children.some(i=>i.tag==='text'&&i.textContent==='×'));
const field=host.children[2].children[0];field.value='3';field.onchange();
assert.equal(host.children.at(-1).textContent,'missing: Unavailable');
rects[1].onclick();
assert.equal(host.children.at(-1).textContent,'down: -2 units');
host=node('div','');
context.dockReturnFrequency(host,{samples:0,bins:[{lower:null,upper:'0',count:0,frequency_pct:null}]});
assert.ok(host.children.every(i=>i.tag!=='svg'));
host=node('div','');
context.dockReturnFrequency(host,{samples:4,bins:[{lower:null,upper:'0',frequency_pct:'75.0000'},{lower:'0',upper:null,frequency_pct:'25.0000'}]});
assert.equal(host.children.at(-1).textContent,'< 0: 75.0000 %');
assert.equal(host.children[1].children.filter(i=>i.tag==='rect').length,2);
console.log('PASS research evidence bars');

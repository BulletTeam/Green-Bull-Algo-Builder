"""Exercise actual Builder mapped panel event handlers in a bounded DOM harness."""
import subprocess
from pathlib import Path
import unittest


class MappedSessionUI(unittest.TestCase):
    def test_model_button_result_stale_request_and_owner_denial(self):
        path=Path(__file__).resolve().parents[1]/"builder/ui/js/10_build.js"
        raw=path.read_text()
        source=raw[raw.index("const mappedDraft"):raw.index("function renderBuild(")]
        fixture=r"""
const assert=require('node:assert/strict');
class El {
 constructor(tag,opts,...children){this.tag=tag;this.options=opts;this.children=children;this.value=opts.value||'';this.disabled=!!opts.disabled;this.handlers={};this.textContent='';this.onclick=opts.on?.click;
  if(tag==='select')this.value=children.find(c=>c.options.selected)?.value||children[0]?.value||'';}
 replaceChildren(...children){this.children=children;this.textContent='';if(this.tag==='select')this.value=children.find(c=>c.options.selected)?.value||children[0]?.value||'';}
 append(...children){this.children.push(...children)}
 addEventListener(event,callback){this.handlers[event]=callback;}
 get text(){return [this.textContent,...this.children.map(x=>typeof x==='string'?x:x.text)].join(' ');}
}
const h=(tag,opts,...children)=>new El(tag,opts,...children);
const F=(label,control)=>h('label',{},label,control);
const dtl=(key,def,...kids)=>h('details',{},...kids);
const S={general:{tf:5},cases:[{entry:[]}]};
const setActive=()=>{},persist=()=>{},renderBuild=()=>{};
let calls=[],release=null,answer=null;
async function api(path,body){calls.push({path,body});return answer || await new Promise(r=>release=r);}
const panel=()=>mappedSessionPanel();
const fields=p=>p.children[1];
const controls=p=>fields(p).children.flatMap(e=>e.tag==='label'?[e.children[1]]:[e]);
function find(p,label){return controls(p).find(e=>e.children.includes(label)||e.options['aria-label']===label);}
function byTag(p,tag){return controls(p).find(e=>e.tag===tag);}
const resp=(body,overrides={})=>({state:'reviewed',instrument:body.instrument,segment:body.segment,security_id:body.security_id,interval:body.interval,day:body.day,bars:375,execution_eligible:false,cases:[],
  model:{scope:'historical_price_scenario',execution_eligible:false,units_per_lot:body.model_units,currency:'model_INR',gross:650,costs:0,net:650,source_sha256:'a'.repeat(64),
    trades:[{side:'BUY',quantity:65,entry:'09:20',exit:'09:30',entry_price:100,exit_price:110,net:650,reason:'Square-off'}],limitations:['Model only; not a broker fill']},...overrides});
"""
        checks=r"""
(async()=>{
 const p=panel(), c=controls(p), model=find(p,'Run historical price scenario'), body=fields(p);
 const subject=find(p,'Instrument'), exchange=find(p,'Segment'), units=find(p,'Assumed units per lot'), interval=find(p,'Source candle interval');
 const security=c.find(e=>e.options.inputmode==='numeric'),day=c.find(e=>e.options.type==='date'),output=c.find(e=>e.options.role==='status');
 security.value='13';day.value='2025-01-02';subject.value='FUTSTK';subject.onchange();interval.value='1';units.value='65';
 body.handlers.input();
 const pending=model.onclick();assert.equal(calls[0].path,'/api/strategy/mapped-session');
 assert.deepEqual(calls[0].body,{instrument:'FUTSTK',segment:'NSE_FNO',security_id:'13',interval:1,day:'2025-01-02',settings:S,model_units:65});
 release(resp(calls[0].body));await pending;assert.match(output.text,/net 650\.00/);assert.match(output.text,/BUY 65.*09:20.*09:30/);assert.match(output.text,/not a broker fill/);
 const stale=model.onclick();day.value='2025-01-03';body.handlers.input();release(resp(calls.at(-1).body));await stale;
 assert(!output.text.includes('650'));assert.equal(model.disabled,false);
 const staleDraft=model.onclick();S.general.tf=15;release(resp(calls.at(-1).body));await staleDraft;
 assert.equal(output.textContent,'Draft changed. Review again.');
 answer={error:'authentication_required'};await model.onclick();assert.equal(output.textContent,'authentication_required');
 answer=resp({...calls.at(-1).body,day:day.value},{security_id:'99'});await model.onclick();assert.match(output.textContent,/does not match/);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        r=subprocess.run(["node"], input=fixture+source+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)

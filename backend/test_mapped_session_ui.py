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
 click(){downloaded=this.options.download;} remove(){}
 get text(){return [this.textContent,...this.children.map(x=>typeof x==='string'?x:x.text)].join(' ');}
}
let downloaded=null,exportBlob=null;const URL={createObjectURL:b=>{exportBlob=b;return 'blob:fixture'},revokeObjectURL:()=>{}};const document={body:{append:()=>{}}};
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
const resp=(body,overrides={})=>{
 const binding={source:'dhan_intraday',instrument:body.instrument,segment:body.segment,security_id:body.security_id,interval:body.interval,series_id:'b'.repeat(64)};
 const rows=Array.from({length:375},(_,i)=>[i,100,101,99,100,2]);
 const response={state:'reviewed',instrument:body.instrument,segment:body.segment,security_id:body.security_id,interval:body.interval,day:body.day,bars:375,execution_eligible:false,cases:[],binding,
  model:{schema_version:1,day:body.day,scope:'historical_price_scenario',execution_eligible:false,units_per_lot:body.model_units,currency:'model_INR',gross:650,costs:0,net:650,source_sha256:'a'.repeat(64),receipt_sha256:'c'.repeat(64),engine_sha256:'d'.repeat(64),model_code_sha256:'e'.repeat(64),reproduction_eligible:true,component_sha256:{engine:'d'.repeat(64),mapped_model:'e'.repeat(64),mapped_session:'f'.repeat(64),setup_sources:'a'.repeat(64),setup_evidence:'b'.repeat(64)},
    source_snapshot:{binding,rows},input_snapshot:{general:{mapped_series:binding}},
    trades:[{side:'BUY',quantity:65,entry:'09:20',exit:'09:30',entry_price:100,exit_price:110,net:650,gross:650,costs:0,entry_liquidity:'observed_positive',exits:[{quantity:65,price:110,liquidity:'observed_positive'}],reason:'Square-off'}],
    chart:{drawdown:0,candles:rows.map((r,i)=>({minute:i,close:r[4]})),markers:[{minute:5,price:100,kind:'model_entry'},{minute:15,price:110,kind:'model_exit'}],
      equity:[{trade_index:0,net:650}],payoffs:[{trade_index:0,break_even_gross:100,observed_low:99,observed_high:101,points:[{price:99,gross:-65},{price:101,gross:65}]}]},
    limitations:['Model only; not a broker fill']},...overrides};
 response.model.source_snapshot.rows[0][5]=9007199254740992;
 response.model_export=JSON.stringify(response.model).replace('"gross":650','"gross":650.0').replace("9007199254740992","9007199254740993");
 return response;
};
function nested(e,predicate){if(typeof e==='string')return null;return predicate(e)?e:e.children.map(x=>nested(x,predicate)).find(Boolean);}
"""
        checks=r"""
(async()=>{
 const p=panel(), c=controls(p), model=find(p,'Run historical price scenario'), body=fields(p);
 const subject=find(p,'Instrument'), exchange=find(p,'Segment'), units=find(p,'Assumed units per lot'), interval=find(p,'Source candle interval');
 const security=c.find(e=>e.options.inputmode==='numeric'),day=c.find(e=>e.options.type==='date'),output=c.find(e=>e.options.role==='status');
 security.value='13';day.value='2025-01-02';subject.value='FUTSTK';subject.onchange();interval.value='1';units.value='65';
 body.handlers.input({target:security});
 const pending=model.onclick();assert.equal(calls[0].path,'/api/strategy/mapped-session');
 assert.deepEqual(calls[0].body,{instrument:'FUTSTK',segment:'NSE_FNO',security_id:'13',interval:1,day:'2025-01-02',settings:S,model_units:65});
 release(resp(calls[0].body));await pending;assert.match(output.text,/net 650\.00/);assert.match(output.text,/BUY 65.*09:20.*09:30/);assert.match(output.text,/not a broker fill/);
 assert.ok(nested(output,e=>e.options['aria-label']==='Observed close chart with modeled entry and exit markers'));
 assert.match(output.text,/Gross break-even 100.*-65\.00 to 65\.00/);
 const payoffPicker=nested(output,e=>e.options['aria-label']==='Modeled trade payoff');
 body.handlers.input({target:payoffPicker});assert.match(output.text,/net 650\.00/);
 const exportButton=nested(output,e=>e.children.includes('Download reproducible model JSON'));
 exportButton.onclick();assert.equal(downloaded,'gb-mapped-model-cccccccccccc.json');
 assert.match(await exportBlob.text(),/"gross":650\.0/);
 assert.match(await exportBlob.text(),/9007199254740993/);
 const exported=JSON.parse(await exportBlob.text());assert.equal(exported.source_snapshot.rows.length,375);
 assert.equal(exported.receipt_sha256,'c'.repeat(64));assert.equal(exported.chart.payoffs[0].points[0].gross,-65);
 const stale=model.onclick();day.value='2025-01-03';body.handlers.input({target:day});release(resp(calls.at(-1).body));await stale;
 assert(!output.text.includes('650'));assert.equal(model.disabled,false);
 const staleDraft=model.onclick();S.general.tf=15;release(resp(calls.at(-1).body));await staleDraft;
 assert.equal(output.textContent,'Draft changed. Review again.');
 answer=resp({...calls.at(-1).body,day:day.value});answer.model_export=answer.model_export.replace('"net":650','"net":651');
 await model.onclick();assert.match(output.textContent,/does not match/);
 answer=resp({...calls.at(-1).body,day:day.value});delete answer.model_export;
 await model.onclick();assert.match(output.textContent,/does not match/);
 subject.value='OPTIDX';subject.onchange();body.handlers.input({target:subject});
 answer=resp({...calls.at(-1).body,instrument:'OPTIDX',day:day.value});
 await model.onclick();assert.match(output.textContent,/does not match/);
 Object.assign(answer.model,{price_basis:'exact_mapped_option_premium',expiry_payoff_available:false,broker_contract_metadata_verified:false});
 answer.model_export=JSON.stringify(answer.model);
 await model.onclick();assert.match(output.text,/Historical option premium model only/);
 assert.match(output.text,/NOT expiry payoff/);
 answer={error:'authentication_required'};await model.onclick();assert.equal(output.textContent,'authentication_required');
 answer=resp({...calls.at(-1).body,day:day.value},{security_id:'99'});await model.onclick();assert.match(output.textContent,/does not match/);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        r=subprocess.run(["node"], input=fixture+source+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)

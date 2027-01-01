"""Local retained entry-condition dock adapter regression; no real API or DB."""
import subprocess
from shutil import which
from uuid import uuid4
from unittest import TestCase, skipUnless

from gb_backend.ai.lab_layout import tool_registry, validate, strategy_references
from gb_backend.web.desk.lab_saved_setup import JS
from gb_backend.web.desk.setup_scan_view import JS as SCREEN_JS


class DockedSetupTests(TestCase):
    def test_registered_options_tool_inherits_exact_strategy_context(self):
        item=tool_registry()["saved_setup"]
        self.assertEqual(item["kinds"],["options"])
        self.assertEqual(item["context_binding"],"lab_or_override")
        self.assertEqual(item["required_inputs"],["authorized_strategy_revision","explicit_closed_date_range","explicit_retained_spot_archive"])
        self.assertFalse(item["execution_eligible"])
        lab=str(uuid4());panel=str(uuid4());ref=dict(strategy_id=str(uuid4()),snapshot_hash="a"*64)
        layout=validate(dict(active=lab,labs=[dict(id=lab,name="Options",kind="options",members=[],strategy=ref,
            panels=[dict(id=panel,tool="saved_setup",wide=False,note="")])]))
        self.assertEqual(list(strategy_references(layout)),[ref])

    def test_normal_dock_wires_only_manual_setup_tool(self):
        from gb_backend.web.desk.lab_dock import JS as rendered
        self.assertIn("else if(p.tool==='saved_setup')dockSavedSetup(body,p,selected);",rendered)
        self.assertIn("['notes','sheet','saved_scan','saved_setup',...DOCK_DIRECT_TOOLS].includes(p.tool)",rendered)

    @skipUnless(which("node"),"Node required for saved setup UI regression")
    def test_explicit_exact_revision_and_stale_context(self):
        core=SCREEN_JS[SCREEN_JS.index("function setupScanReceiptMatches("):SCREEN_JS.index("function renderSetupScan(")]
        harness=r"""
const assert=require('node:assert/strict');
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.value='';this.isConnected=true;this.disabled=false;this.attrs={};}
 append(...items){this.children.push(...items);}replaceChildren(...items){this.children=items;this.textContent='';}
 setAttribute(k,v){this.attrs[k]=v;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
}
const node=(tag,text)=>new El(tag,text);
const dockButton=(text,fn)=>{const e=node('button',text);e.onclick=fn;return e;};
const dockField=(text,type,value)=>{const label=node('label',text),input=node('input','');input.value=value;label.append(input);return [label,input];};
const calls=[],downloads=[],tables=[];
const dockDownload=(name,data)=>downloads.push(JSON.parse(data));
const labTable=(host,cols,rows)=>tables.push({cols,rows});
let epoch=1,dockMutation=1;
const ref={strategy_id:'12345678-1234-1234-1234-123456789abc',snapshot_hash:'a'.repeat(64)},day='2025-01-02';
const p={id:'saved-panel',tool:'saved_setup',wide:false,collapsed:false};
const lab={kind:'options',strategy:ref,panels:[p],draft:{legs:[{hypothetical:true}]}};
const dockCurrent=()=>lab,dockPanelContext=(panel,l)=>panel.context||l;
const canonicalRule={on:true,join:'AND',group_open:0,group_close:0,l:'close',ls:'0',op:'above',r:'number',rs:'0',num:'90',mul:'1'};
const review={...ref,instrument:'N50',timeframe:5,signal_chart:'spot',source:'shared_builder_normalization',
 normalized_only:true,execution_eligible:false,backtest_performed:false,live_orders_enabled:false,
 cases:[{case_index:0,enabled:true,trigger:'condition',entry_conditions:1,entry_research_conditions:[canonicalRule],legs:[{action:'BUY',option_type:'CE',role:'main',expiry:'near',expiry_date:null,strike_mode:'atm',strike:{mode:'atm'},lots:1}]}]};
const listed={items:[{...ref,instrument:'N50',secondary_index:null}]};
const sample=i=>({closed_at:day+'T09:'+String(20+i*5).padStart(2,'0')+':00+05:30',close:'100.0',condition_state:'spot_condition_true',conditions:[{slot_index:0,left:'100.0',right:'90.0',state:'match'}]});
const receipt={...ref,instrument:'N50',source:'legacy_gb_spot',scope:'spot_entry_condition_only',start:day,end:day,
 live:false,execution_eligible:false,provider_verified:false,calendar_verified:false,contract_mapping_verified:false,
 acquisition_cutoff_verified:false,evidence_sha256:'b'.repeat(64),timeframe_minutes:5,limitations:['No full setup evidence.'],
 supported_sources:['close'],cases:[{case_index:0,name:'Case',enabled:true,trigger:'condition',entry_conditions:[{...canonicalRule}],legs:[{action:'BUY',option_type:'CE',role:'main',expiry:'near',strike_mode:'atm',lots:'1'}]}],
 days:[{day,minute_count:375,nominal_grid_complete:true,observation_sha256:'c'.repeat(64),
 cases:[{case_index:0,state:'spot_condition_matches',matches:3,unknown_bars:0,window_bars:3,
 full_setup_state:'unknown_contract_and_execution_evidence',samples:[sample(0),sample(1),sample(2)],samples_truncated:false}]}]};
let response=receipt,listReply=listed,reviewReply=review,delay=null;
async function api(path,body){
 calls.push([path,body]);
 if(path==='/api/workspace/strategies')return listReply;
 if(path==='/api/workspace/strategies/review')return reviewReply;
 assert.equal(path,'/api/workspace/scans/strategy-setup');return delay?await delay:response;
}
const widgets=panel=>({from:panel.all().find(x=>x.attrs['aria-label']==='Saved setup from date'),
 through:panel.all().find(x=>x.attrs['aria-label']==='Saved setup through date'),
 source:panel.all().find(x=>x.attrs['aria-label']==='Saved setup retained spot archive'),
 context:panel.all().find(x=>x.attrs['aria-label']==='Saved setup context from date'),
 run:panel.all().find(x=>x.textContent==='Check saved entry conditions'),
 save:panel.all().find(x=>x.textContent==='Export exact saved setup evidence')});
"""
        checks=r"""
(async()=>{
 assert.equal(dockSavedSetupCompletedRange('2025-02-30',day),false);
 assert.equal(dockSavedSetupCompletedRange(day,'2025-01-09'),false);
 assert.equal(dockSavedSetupCompletedRange(day,'2025-01-08'),true);
 assert.equal(dockSavedSetupContextRange(day,day,'2024-12-04'),true);
 assert.equal(dockSavedSetupContextRange(day,day,'2024-12-03'),false);
 assert.equal(dockSavedSetupContextRange(day,day,'2025-01-03'),false);
 const item=dockSavedSetupReviewedItem(listed,review,ref);
 assert.equal(dockSavedSetupReceiptValid(receipt,item,review,day,day),true);
 // Exact rule count is not exact saved rule identity. Reject a different
 // strategy rule even when strategy/hash/case/count remain unchanged.
 for(const mutate of [
  row=>row.num='91',row=>row.op='below',row=>row.l='open',row=>row.ls='1',
  row=>row.join='OR',row=>row.group_open=1,row=>row.mul='2',row=>row.left_formula='high+low',
  row=>row.right_formula='close*2',row=>row.num=90,row=>delete row.rs
 ]){
  const forged=structuredClone(receipt);mutate(forged.cases[0].entry_conditions[0]);
  assert.equal(dockSavedSetupReceiptValid(forged,item,review,day,day),false,'changed ordered rule accepted');
 }
 const missingRules=structuredClone(review);delete missingRules.cases[0].entry_research_conditions;
 assert.throws(()=>dockSavedSetupReviewedItem(listed,missingRules,ref));
 assert.equal(dockSavedSetupReceiptValid(receipt,item,missingRules,day,day),false);
 const formulaReview=structuredClone(review),formulaReceipt=structuredClone(receipt);
 const formulaRule={...canonicalRule,left_formula:'close+high',right_formula:'open*2'};
 const disabledRule={...canonicalRule,on:false,num:'80'};
 formulaReview.cases[0].entry_research_conditions=[formulaRule,disabledRule];
 formulaReceipt.cases[0].entry_conditions=[Object.fromEntries(Object.entries(formulaRule).reverse()),{...disabledRule}];
 assert.equal(dockSavedSetupReceiptValid(formulaReceipt,item,formulaReview,day,day),true);
 for(const mutate of [rows=>rows.reverse(),rows=>rows[0].left_formula='open+high',rows=>rows[1].num='81']){
  const altered=structuredClone(formulaReceipt);mutate(altered.cases[0].entry_conditions);
  assert.equal(dockSavedSetupReceiptValid(altered,item,formulaReview,day,day),false,'ordered formula/disabled slot changed');
 }
 assert.equal(dockSavedSetupReceiptValid({...receipt,source:'other'},item,review,day,day),false);
 assert.equal(dockSavedSetupReceiptValid({...receipt,days:[]},item,review,day,day),false);
 assert.equal(dockSavedSetupReceiptValid({...receipt,timeframe_minutes:3},item,review,day,day),false);
 assert.throws(()=>dockSavedSetupReviewedItem({...listed,items:[...listed.items,...listed.items]},review,ref));
 assert.throws(()=>dockSavedSetupReviewedItem(listed,{...review,live_orders_enabled:true},ref));
 const pairItem=dockSavedSetupReviewedItem({items:[{...listed.items[0],secondary_index:'BN'}]},review,ref);
 const pair={...receipt,scope:'paired_index_entry_condition_research',secondary_source:{instrument:'BN',spot_source:'legacy_gb_spot',first:day,last:day,option_archive:null},
 secondary_dataset_sha256:'d'.repeat(64),paired_input_sha256:'e'.repeat(64),
 days:[{...receipt.days[0],secondary_evidence:{observation_sha256:'d'.repeat(64)}}]};
 assert.equal(dockSavedSetupReceiptValid(pair,pairItem,review,day,day),true);
 assert.equal(dockSavedSetupReceiptValid({...pair,secondary_source:{...pair.secondary_source,instrument:'FIN'}},pairItem,review,day,day),false);
 assert.equal(dockSavedSetupReceiptValid(pair,item,review,day,day),false);

 const missing=node('div');dockSavedSetup(missing,p,{draft:lab.draft});assert.equal(calls.length,0);
 const panel=node('div');dockSavedSetup(panel,p,lab);const w=widgets(panel);
 assert.equal(calls.length,0);assert.equal(w.save.disabled,true);
 w.from.value=w.through.value=day;await w.run.onclick();
 assert.deepEqual(calls,[
  ['/api/workspace/strategies',undefined],
  ['/api/workspace/strategies/review',ref],
  ['/api/workspace/scans/strategy-setup',{...ref,start:day,end:day,spot_source:'legacy_gb_spot'}]
 ]);
 assert.equal(w.save.disabled,false);w.save.onclick();assert.deepEqual(downloads[0],receipt);
 assert.equal(tables[0].rows[0][3],3);assert.equal(tables[0].rows[0][6],'Unknown');
 const inspect=panel.all().find(x=>x.textContent===day+' · Case');assert.equal(typeof inspect.onclick,'function');inspect.onclick();
 assert.equal(tables.findLast(t=>t.cols.includes('Left observed')).rows[0][3],'100.0');
 assert.equal(tables.findLast(t=>t.cols.includes('Saved rule')&&t.cols.includes('Enabled')).rows[0][4],'0');
 assert.equal(tables.findLast(t=>t.cols.includes('Saved leg')).rows[0][1],'BUY');
 const qualified=dockSavedSetupCaseWitness(receipt,day,0);assert.equal(qualified.c.matches,3);
 assert.equal(dockSavedSetupCaseWitness(receipt,day,1),null);
 const invalid=structuredClone(receipt);invalid.days[0].cases[0].samples[0].conditions[0].slot_index=8;
 assert.equal(dockSavedSetupCaseWitness(invalid,day,0),null);
 const truncated=structuredClone(receipt);truncated.days[0].cases[0].matches=11;
 assert.equal(dockSavedSetupCaseWitness(truncated,day,0),null);
 const exactReview={...review,cases:[{...review.cases[0],legs:[
  {action:'BUY',option_type:'CE',role:'main',expiry:'selected',expiry_date:'2025-01-03',strike_mode:'fixed',strike:{mode:'fixed',fixed:26000},lots:1},
  {action:'SELL',option_type:'CE',role:'hedge',expiry:'selected',expiry_date:'2025-01-10',strike_mode:'fixed',strike:{mode:'fixed',fixed:26000},lots:1}]}]};
 const contract=structuredClone(receipt);contract.scope='saved_entry_condition_research';contract.option_archive='upstox_option';contract.contract_dataset_sha256='d'.repeat(64);
 contract.cases[0].legs=exactReview.cases[0].legs.map(({action,option_type,role,expiry,strike_mode,lots})=>({action,option_type,role,expiry,strike_mode,lots:String(lots)}));
 contract.days[0].cases[0].contract_evidence=[
  {state:'complete_nominal_contract_session',expiry:'2025-01-03',option_type:'CE',strike:'26000.00000000',series_id:'f'.repeat(64),source_key:'fixture-1',metadata_digest:'d'.repeat(64),observed_minutes:375,observation_sha256:'a'.repeat(64),
   sample_closes:contract.days[0].cases[0].samples.map(x=>({closed_at:x.closed_at,close:'25.0'}))},
  {state:'missing_or_incomplete_contract_session',expiry:'2025-01-10',option_type:'CE',strike:'26000',series_id:'e'.repeat(64),source_key:'fixture-2',metadata_digest:'c'.repeat(64),observed_minutes:374,observation_sha256:'b'.repeat(64)}];
 assert.equal(dockSavedSetupReceiptValid(contract,item,exactReview,day,day),true);
 const witness=dockSavedSetupCaseWitness(contract,day,0);assert.equal(witness.evidence.length,2);
 dockSavedSetupInspect(node('div',''),witness);assert.equal(tables.findLast(t=>t.cols.includes('Archived close')).rows[0][2],'25.0');
 // The same option side and strike can have different expiries: length and hash
 // shape alone must not allow swapped retained identities or absent legs.
 const swapped=structuredClone(contract);swapped.days[0].cases[0].contract_evidence.reverse();
 const missingContract=structuredClone(contract);missingContract.days[0].cases[0].contract_evidence.pop();
 const missingArchive=structuredClone(receipt);missingArchive.cases[0].legs=contract.cases[0].legs;
 const renamed=structuredClone(contract);renamed.cases[0].legs.reverse();
 const inventedClose=structuredClone(contract);inventedClose.days[0].cases[0].contract_evidence[1].sample_closes=contract.days[0].cases[0].contract_evidence[0].sample_closes;
 const missingClose=structuredClone(contract);delete missingClose.days[0].cases[0].contract_evidence[0].sample_closes;
 const badMinute=structuredClone(contract);badMinute.days[0].cases[0].contract_evidence[0].sample_closes[0].closed_at=day+'T09:19:00+05:30';
 for(const forged of [swapped,missingContract,missingArchive,renamed,inventedClose,missingClose,badMinute])
  assert.equal(dockSavedSetupReceiptValid(forged,item,exactReview,day,day),false);
 assert.equal(dockSavedSetupCaseWitness(badMinute,day,0),null);
 const changedRule=structuredClone(receipt);changedRule.cases[0].entry_conditions[0].num='123';
 response=changedRule;const priorDownloads=downloads.length;await w.run.onclick();assert.equal(w.save.disabled,true);w.save.onclick();
 assert.equal(downloads.length,priorDownloads);assert.ok(panel.all().some(x=>x.textContent==='Invalid or changed setup research receipt.'));
 response=receipt;
 // A malformed retained sample has always failed exact Inspect, but the
 // result/JSON export gate must reject it before displaying a raw receipt.
 for(const mutate of [
  s=>s.conditions[0].slot_index=8,
  s=>s.conditions=[],
  s=>s.conditions.push({...s.conditions[0]}),
  s=>s.conditions[0].left=101,
  s=>s.conditions[0].state='bogus'
 ]){
  const forged=structuredClone(receipt);mutate(forged.days[0].cases[0].samples[0]);
  assert.equal(dockSavedSetupCaseWitness(forged,day,0),null);
  assert.equal(dockSavedSetupReceiptValid(forged,item,review,day,day),false,'uninspectable occurrence must not be accepted');
  response=forged;const beforeTables=tables.length;await w.run.onclick();
  assert.equal(w.save.disabled,true);w.save.onclick();assert.equal(downloads.length,priorDownloads);
  assert.equal(tables.length,beforeTables);
  assert.ok(panel.all().some(x=>x.textContent==='Invalid or changed setup research receipt.'));
 }
 response=receipt;
 reviewReply=exactReview;response=contract;await w.run.onclick();assert.equal(w.save.disabled,false);
 response=swapped;await w.run.onclick();assert.equal(w.save.disabled,true);
 reviewReply=review;response=receipt;

 // Explicit retained source and context use canonical existing request, not fallback.
 w.source.value='upstox_spot';w.source.onchange();assert.equal(w.save.disabled,true);
 const staleTables=tables.length;inspect.onclick();assert.equal(tables.length,staleTables);
 await w.run.onclick();assert.equal(w.save.disabled,true); // legacy reply cannot satisfy Upstox
 response={...receipt,source:'upstox_spot'};await w.run.onclick();assert.equal(w.save.disabled,false);
 assert.deepEqual(calls.at(-1),['/api/workspace/scans/strategy-setup',{...ref,start:day,end:day,spot_source:'upstox_spot'}]);
 const seed='2025-01-01',contextReply={...response,scope:'spot_retained_context_entry_conditions',context_start:seed,context_seed_day:seed,context_archive_sha256:'f'.repeat(64),
 context_days:[seed,day].map(d=>({day:d,minute_count:375,state:'complete',calendar_status:'open',calendar_evidence_sha256:'d'.repeat(64),observation_sha256:'e'.repeat(64)})),
 days:[{...receipt.days[0],cases:[{...receipt.days[0].cases[0],eligibility:{state:'known_filter_rejection',known_filter_rejection:true,full_setup_verified:false,execution_eligible:false}}]}]};
 w.context.value=seed;w.context.onchange();assert.equal(w.save.disabled,true);
 response=contextReply;await w.run.onclick();assert.equal(w.save.disabled,false);
 assert.deepEqual(calls.at(-1),['/api/workspace/scans/strategy-setup',{...ref,start:day,end:day,spot_source:'upstox_spot',context_start:seed}]);
 assert.equal(tables.findLast(t=>t.cols.includes('Retained context day')).rows[0][0],seed);
 assert.equal(tables.findLast(t=>t.cols.includes('Independent saved filters (not setup eligibility)')).rows[0][2],'Known filter rejection — condition occurrences remain');
 const premium={...contextReply,scope:'premium_retained_context_entry_conditions',price_source:'upstox_option',option_archive:'upstox_option',contract_dataset_sha256:'d'.repeat(64),premium_contract:{series_id:'e'.repeat(64),metadata_digest:'f'.repeat(64),expiry:'2025-01-03',option_type:'CE',strike:'26000'},
 days:[{...contextReply.days[0],cases:[{...contextReply.days[0].cases[0],state:'premium_condition_matches',samples:contextReply.days[0].cases[0].samples.map(x=>({...x,close:'25',condition_state:'premium_condition_true',retained_contract_close:{series_id:'e'.repeat(64),batch_digest:'a'.repeat(64),close:'25'}}))}]}]};
 response=premium;await w.run.onclick();assert.equal(w.save.disabled,true);
 reviewReply={...exactReview,signal_chart:'prem',cases:[{...exactReview.cases[0],legs:exactReview.cases[0].legs.slice(0,1)}]};
 premium.cases=[{...premium.cases[0],legs:contract.cases[0].legs.slice(0,1)}];
 await w.run.onclick();assert.equal(w.save.disabled,false);
 assert.equal(JSON.parse(tables.findLast(t=>t.cols.includes('Exact retained premium close')).rows[0].at(-1)).close,'25');
 reviewReply=review;response={...contextReply,context_start:'2024-12-31'};await w.run.onclick();assert.equal(w.save.disabled,true);
 listReply={items:[{...listed.items[0],secondary_index:'BN'}]};
 const blocked=calls.length;await w.run.onclick();assert.equal(calls.length,blocked+2);assert.equal(w.save.disabled,true);
 listReply=listed;w.source.value='legacy_gb_spot';w.context.value='';w.context.onchange();response=receipt;
 // Exact revision and readiness mismatch must disable export.
 response={...receipt,snapshot_hash:'0'.repeat(64)};await w.run.onclick();assert.equal(w.save.disabled,true);
 response=receipt;reviewReply={...review,snapshot_hash:'0'.repeat(64)};
 const before=calls.length;await w.run.onclick();assert.equal(calls.length,before+2);assert.equal(w.save.disabled,true);
 reviewReply=review;

 // A changed pinned/master context stops a late response; no hidden rerun.
 let finish,started;
 const begun=new Promise(resolve=>{started=resolve;});
 delay=new Promise(resolve=>{finish=resolve;});
 const oldApi=api;
 api=async(path,body)=>{if(path.endsWith('/strategy-setup'))started();return oldApi(path,body);};
 const pending=w.run.onclick();await begun;
 lab.strategy={...ref,snapshot_hash:'f'.repeat(64)};dockMutation++;panel.isConnected=false;finish(receipt);await pending;
 assert.equal(w.save.disabled,true);assert.equal(downloads.length,1);
 console.log('exact saved setup, canonical receipt scope, no automatic run and stale revision PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(["node","-e",harness+core+JS+checks],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("PASS",result.stdout)

    @skipUnless(which("node"),"Node required for retained sample witness regression")
    def test_existing_witness_accepts_real_scanner_variants(self):
        """Do not reject actual normalized replay evidence to harden export."""
        import json
        from copy import deepcopy
        from unittest.mock import patch
        from gb_backend.strategy import revision_review
        from gb_backend.strategy.setup_scan import scan
        from test_setup_scan import SavedSetupScanTests
        from test_paired_index_setup import PairedIndexSetupTests
        from test_setup_context import RetainedSetupContextTests
        from test_setup_premium_context import ExactPremiumContextTests

        fixtures=[]
        def add(label,f,receipt):
            ref={k:f.saved[k] for k in ("strategy_id","snapshot_hash")}
            with patch.object(revision_review,"export_owned",return_value=f.saved):
                reviewed=revision_review.review(object(),"owner",ref["strategy_id"],ref["snapshot_hash"])
            item={**ref,"instrument":reviewed["instrument"],"secondary_index":f.settings["general"].get("secondary_index")}
            fixtures.append(dict(label=label,ref=ref,review=reviewed,receipt=receipt,item=item))
        def spot(label,mutate=lambda _:None,kwargs=lambda _:{}):
            f=SavedSetupScanTests();f.setUp();mutate(f)
            add(label,f,scan(f.saved,f.rows,f.day,f.day,engine=f.engine,**kwargs(f)))
        spot("session-local spot")
        spot("incomplete day",lambda f:f.rows.pop(0))
        spot("disabled case",lambda f:f.settings["cases"][0].update(on=False))
        spot("time trigger",lambda f:f.settings["cases"][0].update(trigger="time",entry_time="09:20"))
        def unary(f):
            for i,row in enumerate(f.rows):
                v=101+i//5;row.update(open=str(v),high=str(v+1),low=str(v-1),close=str(v))
            f.settings["cases"][0]["entry"]=[f.engine.slot("close","rising","rsi")]
        spot("unary with unused right operand",unary)
        def grouped(f):
            slot=f.engine.slot
            f.settings["cases"][0]["entry"]=[slot("close","above","number",100),
                dict(slot("close","below","number",100,join="OR"),group_open=1),
                dict(slot("high","above","number",200),group_close=1)]
        spot("grouped occurrence with genuine nonmatching rules",grouped)
        spot("formula",lambda f:f.settings["cases"][0].update(entry=[dict(
            f.engine.slot("close","above","number",200),left_formula="(close+high)",right_formula="open*2")]))
        def premium(f):
            f.fixed_selected_case();f.settings["general"]["chart"]="prem"
        spot("exact premium session-local",premium,lambda f:dict(contract_data=f.contract_dataset()))
        def multi(f):
            c=f.fixed_selected_case()
            ce=f.engine.default_leg("BUY","CE");pe=f.engine.default_leg("SELL","PE")
            for leg,strike in ((ce,26000),(pe,25900)):
                leg.update(exp="selected",expiry_date="2025-10-02",strike={"mode":"fixed","fixed":strike})
            c["legs"]=[ce,pe]
        spot("multi-leg with missing contract",multi,lambda f:dict(contract_data=f.contract_dataset()))
        f=PairedIndexSetupTests();f.setUp();add("paired index",f,f.run_scan())
        f=RetainedSetupContextTests();f.setUp();add("spot prefix",f,f.evaluate(f.rows1+f.rows2))
        f=RetainedSetupContextTests();f.setUp();add("spot prefix gap",f,f.evaluate(f.rows1+f.rows3,f.third))
        f=ExactPremiumContextTests();f.setUp();add("premium prefix",f,f.evaluate())
        f=ExactPremiumContextTests();f.setUp();d=deepcopy(f.dataset);d["options"].pop(0);add("premium prefix gap",f,f.evaluate(d))
        core=SCREEN_JS[SCREEN_JS.index("function setupScanReceiptMatches("):SCREEN_JS.index("function renderSetupScan(")]
        checks=r"""
const assert=require("node:assert/strict");
assert.equal(fixtures.length,14);
for(const {label,ref,review,receipt,item} of fixtures){
 const verified=dockSavedSetupReviewedItem({items:[item]},review,ref);
 assert.equal(dockSavedSetupReceiptValid(receipt,verified,review,receipt.start,receipt.end,receipt.source,receipt.context_start||null),true,label);
 for(const day of receipt.days)for(const c of day.cases)
  assert.ok(dockSavedSetupCaseWitness(receipt,day.day,c.case_index),label);
}
"""
        result=subprocess.run(["node","-"],input=core+JS+"\nconst fixtures="+json.dumps(fixtures)+";\n"+checks,capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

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
        self.assertEqual(item["required_inputs"],["authorized_strategy_revision","explicit_closed_date_range","retained_legacy_spot_observations"])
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
const review={...ref,instrument:'N50',timeframe:5,source:'shared_builder_normalization',
 normalized_only:true,execution_eligible:false,backtest_performed:false,live_orders_enabled:false,
 cases:[{case_index:0,enabled:true,trigger:'condition',entry_conditions:1,legs:[{}]}]};
const listed={items:[{...ref,instrument:'N50',secondary_index:null}]};
const sample=i=>({closed_at:day+'T09:'+String(20+i*5).padStart(2,'0')+':00+05:30',close:'100.0',conditions:[]});
const receipt={...ref,instrument:'N50',source:'legacy_gb_spot',scope:'spot_entry_condition_only',start:day,end:day,
 live:false,execution_eligible:false,provider_verified:false,calendar_verified:false,contract_mapping_verified:false,
 acquisition_cutoff_verified:false,evidence_sha256:'b'.repeat(64),timeframe_minutes:5,limitations:['No full setup evidence.'],
 supported_sources:['close'],cases:[{case_index:0,name:'Case',enabled:true,trigger:'condition',entry_conditions:[{on:true}],legs:[{}]}],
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
 run:panel.all().find(x=>x.textContent==='Check saved entry conditions'),
 save:panel.all().find(x=>x.textContent==='Export exact saved setup evidence')});
"""
        checks=r"""
(async()=>{
 assert.equal(dockSavedSetupCompletedRange('2025-02-30',day),false);
 assert.equal(dockSavedSetupCompletedRange(day,'2025-01-09'),false);
 assert.equal(dockSavedSetupCompletedRange(day,'2025-01-08'),true);
 const item=dockSavedSetupReviewedItem(listed,review,ref);
 assert.equal(dockSavedSetupReceiptValid(receipt,item,review,day,day),true);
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
  ['/api/workspace/scans/strategy-setup',{...ref,start:day,end:day}]
 ]);
 assert.equal(w.save.disabled,false);w.save.onclick();assert.deepEqual(downloads[0],receipt);
 assert.equal(tables[0].rows[0][3],3);assert.equal(tables[0].rows[0][6],'Unknown');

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

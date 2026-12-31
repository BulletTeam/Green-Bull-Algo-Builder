import subprocess
from uuid import uuid4
from unittest import TestCase
from gb_backend.ai.lab_layout import tool_registry,validate,strategy_references
from gb_backend.web.desk.lab_saved_setup import JS


class DockedSetupTests(TestCase):
    def test_tool_registry_and_typed_strategy_context(self):
        t=tool_registry()["saved_setup"]
        self.assertEqual(t["kinds"],["options"])
        self.assertFalse(t["execution_eligible"])
        lab=str(uuid4());panel=str(uuid4());ref=dict(strategy_id=str(uuid4()),snapshot_hash="a"*64)
        layout=validate(dict(active=lab,labs=[dict(id=lab,name="Options",kind="options",members=[],strategy=ref,
                        panels=[dict(id=panel,tool="saved_setup",wide=False,note="")])]))
        self.assertEqual(list(strategy_references(layout)),[ref])

    def test_explicit_run_receipt_and_stale_response_fence(self):
        fixture=r"""
const assert=require('node:assert/strict');
class El{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.value='';this.isConnected=true;this.disabled=false;this.attrs={};}
 append(...items){this.children.push(...items);}replaceChildren(...items){this.children=items;this.textContent='';}
 setAttribute(k,v){this.attrs[k]=v;}
}
const node=(tag,text)=>new El(tag,text);
const dockButton=(text,fn)=>{const e=node('button',text);e.onclick=fn;return e;};
const calls=[],downloads=[],tables=[];
const dockDownload=(name,data)=>downloads.push(JSON.parse(data));
const labTable=(host,cols,rows)=>tables.push({cols,rows});
let epoch=1;
const ref={strategy_id:'fixture',snapshot_hash:'a'.repeat(64)},day='2026-11-26';
const review={...ref,instrument:'N50',normalized_only:true,execution_eligible:false};
const receipt={...ref,instrument:'N50',source:'legacy_gb_spot',scope:'spot_entry_condition_only',start:day,end:day,
  live:false,execution_eligible:false,provider_verified:false,calendar_verified:false,contract_mapping_verified:false,acquisition_cutoff_verified:false,evidence_sha256:'b'.repeat(64),
  timeframe_minutes:5,limitations:[],cases:[{case_index:0,name:'Case'}],days:[{day,observation_sha256:'c'.repeat(64),cases:[{case_index:0,state:'spot_condition_matches',matches:3,unknown_bars:0,full_setup_state:'unknown_contract_and_execution_evidence',samples:[]}]}]};
let response=receipt,delay=null;
async function api(path,body){calls.push([path,body]);if(path.endsWith('/review'))return review;if(delay)return await delay;return response;}
function walk(e,pred){if(pred(e))return e;for(const c of e.children){const v=walk(c,pred);if(v)return v;}return null;}
"""
        checks=r"""
(async()=>{
 const host=node('div','');dockSavedSetup(host,{},{});assert.equal(calls.length,0);
 const panel=node('div','');dockSavedSetup(panel,{}, {strategy:ref});assert.equal(calls.length,0);
 const from=walk(panel,e=>e.attrs['aria-label']==='Saved setup from date'),to=walk(panel,e=>e.attrs['aria-label']==='Saved setup through date');
 const run=walk(panel,e=>e.textContent==='Check saved entry conditions'),save=walk(panel,e=>e.textContent==='Export exact saved setup evidence');
 from.value=to.value=day;await run.onclick();assert.equal(calls.length,2);assert.deepEqual(calls[1][1],{...ref,start:day,end:day});
 assert.equal(save.disabled,false);save.onclick();assert.deepEqual(downloads[0],receipt);
 assert.equal(tables[0].rows[0][3],3);
 response={...receipt,snapshot_hash:'0'.repeat(64)};await run.onclick();assert.equal(save.disabled,true);
 response=receipt;let finish;delay=new Promise(resolve=>{finish=resolve;});const pending=run.onclick();await Promise.resolve();await Promise.resolve();
 host.isConnected=false;panel.isConnected=false;finish(receipt);await pending;assert.equal(save.disabled,true);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        r=subprocess.run(["node"],input=fixture+JS+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)

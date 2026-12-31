"""Exercise real saved-scan UI actions with an isolated immutable API fixture."""
import subprocess
import unittest
from gb_backend.web.desk import setup_scan_view
from gb_backend.web.desk.research import SCAN_JS


class SavedScanUI(unittest.TestCase):
    def test_duplicate_saved_revision_and_edited_view_request(self):
        fixture = r"""
const assert=require('node:assert/strict');
const fields=new Map();
class Element{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.value='';this.children=[];this.style={};}
 append(...elements){this.children.push(...elements);}
 replaceChildren(...elements){this.children=elements;}
 setAttribute(){}
 createTHead(){return new Element('thead');}
 createTBody(){return new Element('tbody');}
 insertRow(){return new Element('tr');}
 insertCell(){return new Element('td');}
}
const node=(tag,text)=>new Element(tag,text),$=id=>{if(!fields.has(id))fields.set(id,new Element(id));return fields.get(id);};
const Option=class{constructor(label,value){this.label=label;this.value=value}};
let epoch=1;const scanRowActions=[];const labTable=()=>{};
const originalName='A'.repeat(100);
const criteria={exchange:'NSE',as_of:null,filters:{group:'all',children:[{left:{field:'close',offset:0},op:'gt',right:{number:'100'}}]},view:{tags:['Momentum'],columns:['symbol','state','close','change_pct','volume','day'],sort:'symbol',state:'match'},timeframe:'daily',symbols:['FIXTURE']};
const items=[{name:originalName,scan_id:'original',criteria:structuredClone(criteria),digest:'orig',created_at:'fixture'}],calls=[];
let pendingSave=null,releaseSave=null;
async function api(path,body){
 calls.push({path,body:structuredClone(body)});
 if(path.endsWith('/library'))return {items:structuredClone(items)};
 if(path.endsWith('/save')){
  let existing=items.find(i=>i.name===body.name&&JSON.stringify(i.criteria)===JSON.stringify(body.criteria));
  const result=existing||{...structuredClone(body),scan_id:'copy'+items.length,digest:'fixture'+items.length,created_at:'fixture'};
  if(!existing)items.push(result);
  if(pendingSave)await pendingSave;
  return result;
 }
 if(path.endsWith('/run'))return {live:false,execution_eligible:false,items:[],next:'fixture-next',criteria_sha256:'fixture',scanned:0,counts:{match:0,no_match:0,unknown:0},as_of_cutoff_exclusive:'fixture'};
 if(path.endsWith('/history'))return {live:false,execution_eligible:false,days:[],criteria_sha256:'fixture',window_start:'2026-12-01',window_end:'2026-12-02',range_end:'2026-12-02',method:'fixture',next:null,next_start:null};
 if(path.endsWith('/archive'))return {};
 throw Error(path);
}
const rowButton=(label,index=0)=>$('scanLibrary').children[index].children.find(e=>e.textContent===label);
const latest=path=>calls.filter(c=>c.path.endsWith(path)).at(-1).body;
"""
        checks = r"""
(async()=>{
 await refreshScanLibrary();
 rowButton('Duplicate scan').onclick();
 assert.equal($('scanName').value,'A'.repeat(95)+' copy');
 await $('scanSave').onclick();
 await refreshScanLibrary();
 assert.equal(items.length,2);
 assert.notEqual(items[0].scan_id,items[1].scan_id);
 assert.deepEqual(items[0].criteria,items[1].criteria);
 assert.equal(scanRequest().scan_id,items[1].scan_id);
 rowButton('Duplicate scan').onclick();
 assert.equal($('scanName').value,'A'.repeat(93)+' copy 2');
 rowButton('Load saved scan').onclick();
 assert.equal(scanRequest().scan_id,'original');
 await runScan();
 assert.equal(latest('/run').scan_id,'original');
 $('scanTags').value='Momentum, Swing';
 $('scanSort').value='close';$('scanState').value='all';
 scanColumns=scanColumns.filter(key=>key!=='volume');
 await runScan('fixture-next');
 assert.equal(latest('/run').scan_id,'original');
 assert.equal(latest('/run').after,'fixture-next');
 await runScan();
 assert.equal(latest('/run').scan_id,null);
 assert.deepEqual(latest('/run').criteria.view.tags,['Momentum','Swing']);
 assert.equal(latest('/run').criteria.view.sort,'close');
 assert.equal(latest('/run').criteria.view.state,'all');
 assert(!latest('/run').criteria.view.columns.includes('volume'));
 $('scanHistoryStart').value='2026-12-01';$('scanHistoryEnd').value='2026-12-02';
 await runScanHistory();
 assert.equal(latest('/history').scan_id,null);
 assert.deepEqual(latest('/history').criteria.view.tags,['Momentum','Swing']);
 $('scanName').value='Edited tags revision';
 pendingSave=new Promise(r=>releaseSave=r);
 const save=$('scanSave').onclick();
 $('scanTags').value='Edited during save';releaseSave();await save;pendingSave=null;
 assert.match($('scanStatus').textContent,/current edits are not saved/);
 assert.equal(scanRequest().scan_id,null);
 assert.deepEqual(items[0].criteria,criteria);
 rowButton('Load saved scan').onclick();
 assert.equal(scanRequest().scan_id,'original');
 assert.equal($('scanTags').value,'Momentum');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        source = SCAN_JS.removesuffix(setup_scan_view.JS)
        result = subprocess.run(
            ["node"], input=fixture + source + checks,
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

    def test_exact_contract_receipt_rendering_and_scope_guard(self):
        fixture=r"""
const assert=require('node:assert/strict');
class El{constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.value='';}
 append(...items){this.children.push(...items)}replaceChildren(...items){this.children=items}
}
const fields=new Map(),tables=[];
const node=(tag,text)=>new El(tag,text),$=id=>{if(!fields.has(id))fields.set(id,new El(id));return fields.get(id)};
const Option=class{constructor(label,value){this.label=label;this.value=value}};
const labTable=(host,cols,rows)=>tables.push({cols,rows});
let epoch=1;const day='2025-10-01',hex='a'.repeat(64),item={strategy_id:'exact',snapshot_hash:hex,instrument:'N50',name:'Case'};
const receipt={...item,start:day,end:day,scope:'saved_entry_condition_research',option_archive:'upstox_option',contract_dataset_sha256:hex,
 evidence_sha256:hex,timeframe_minutes:1,live:false,execution_eligible:false,contract_mapping_verified:false,calendar_verified:false,provider_verified:false,acquisition_cutoff_verified:false,
 supported_sources:['close'],limitations:[],cases:[{case_index:0,name:'Case',trigger:'cond',enabled:true,entry_conditions:[],legs:[]}],
 days:[{day,minute_count:375,nominal_grid_complete:true,observation_sha256:hex,cases:[{case_index:0,state:'premium_condition_matches',matches:3,unknown_bars:0,
 full_setup_state:'unknown_contract_and_execution_evidence',samples:[],contract_evidence:[{expiry:'2025-10-02',option_type:'CE',strike:'26000',state:'complete_nominal_contract_session',observed_minutes:375,series_id:hex,observation_sha256:hex}]}]}]};
let response=receipt;
async function api(path){return path==='/api/workspace/strategies'?{items:[item]}:response;}
"""
        checks=r"""
(async()=>{
 await $('setupScanRefresh').onclick();
 $('setupScanStrategy').value=item.strategy_id;$('setupScanStart').value=day;$('setupScanEnd').value=day;
 await $('setupScanRun').onclick();
 assert.equal($('setupScanStatus').textContent,'Entry-condition evidence ready. Full strategy setup remains unknown.');
 const contractTable=tables.find(t=>t.cols.includes('Series ID'));
 assert.equal(contractTable.rows[0][2],'26000');assert.equal(contractTable.rows[0][3],'complete_nominal_contract_session');
 assert.equal(setupScanReceipt.contract_dataset_sha256,hex);
 response={...receipt,contract_dataset_sha256:'invalid'};await $('setupScanRun').onclick();
 assert.equal($('setupScanStatus').textContent,'Invalid setup research receipt');assert.equal(setupScanReceipt,null);
 response={...receipt,execution_eligible:true};await $('setupScanRun').onclick();assert.equal(setupScanReceipt,null);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        result=subprocess.run(["node"],input=fixture+setup_scan_view.JS+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

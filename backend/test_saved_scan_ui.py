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
 append(...elements){if(this.tag==='scanHistoryDay'&&!this.children.length&&elements.length)this.value=elements[0].value;this.children.push(...elements);}
 prepend(...elements){this.children.unshift(...elements);}
 replaceChildren(...elements){this.children=elements;if(this.tag==='scanHistoryDay')this.value='';}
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
const criteria={exchange:'NSE',as_of:null,filters:{group:'all',children:[{left:{field:'close',offset:0},op:'gt',right:{number:'100'}}]},view:{tags:['Momentum'],columns:['symbol','state','close','change_pct','volume','day'],sort:'symbol',state:'match'},timeframe:'daily',symbols:[]};
const items=[{name:originalName,scan_id:'original',criteria:structuredClone(criteria),digest:'orig',created_at:'fixture'}],calls=[];
let pendingSave=null,releaseSave=null,rewriteScope=x=>x,rewriteHistoryPage=x=>x;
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
 if(path.endsWith('/run')){
  const scope=rewriteScope(structuredClone(body.criteria??items.find(x=>x.scan_id===body.scan_id).criteria));
  const n=body.after?50:0,uid=i=>'00000000-0000-0000-0000-'+String(i).padStart(12,'0');
  return {live:false,execution_eligible:false,criteria:scope,timeframe:'daily',source:'stored_yahoo_daily',missing_catalog_symbols:[],
   items:Array.from({length:50},(_,i)=>({symbol:'FIX'+(n+i+1),instrument_id:uid(n+i+1),exchange:'NSE',observation_sha256:'c'.repeat(64),state:'unknown',conditions:[],observations:0,day:null,fetched_at:null})),
   next:body.after?null:uid(50),criteria_sha256:'a'.repeat(64),evidence_sha256:'b'.repeat(64),scanned:50,counts:{match:0,no_match:0,unknown:50},as_of_cutoff_exclusive:'2026-12-23'};
 }
 if(path.endsWith('/history')){
  const scope=rewriteScope(structuredClone(body.criteria??items.find(x=>x.scan_id===body.scan_id).criteria));
  const days=['2026-12-01','2026-12-02'].map((cutoff,i)=>({
   criteria:rewriteHistoryPage({...structuredClone(scope),as_of:cutoff},i),criteria_sha256:'a'.repeat(64),evidence_sha256:'b'.repeat(64),
   live:false,execution_eligible:false,source:'stored_yahoo_daily',timeframe:'daily',as_of_cutoff_exclusive:i?'2026-12-03':'2026-12-02',
   cutoff_day:cutoff,missing_catalog_symbols:[],next:null,scanned:1,counts:{match:0,no_match:0,unknown:1},
   coverage:{observed_on_cutoff:0,older_observation:0,unavailable:1,matched_on_cutoff:0,matched_older:0},
   transition_counts:{new_observation_match:0,continuing_match:0,prior_unknown_match:0,older_match:0,no_match:0,unknown:1},
   items:[{symbol:'FIX1',instrument_id:'00000000-0000-0000-0000-000000000001',exchange:'NSE',observation_sha256:'c'.repeat(64),state:'unknown',conditions:[],observations:0,day:null,fetched_at:null,transition:{state:'unknown',prior_conditions:[]}}]
  }));
  return {live:false,execution_eligible:false,criteria:scope,days,criteria_sha256:'a'.repeat(64),evidence_sha256:'b'.repeat(64),window_start:body.start,window_end:body.end,range_end:body.end,method:'fixture',next:null,next_start:null};
 }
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
 assert.equal($('scanEvidence').disabled,false);
 // The first response may have valid-looking hashes, same date, source and
 // universe but opposite immutable filters. It must not become exportable.
 rewriteScope=x=>{x.filters.children[0].op='lt';return x;};
 await runScan();assert.equal(scanPage,null);assert.equal($('scanEvidence').disabled,true);
 assert.equal($('scanXLSX').disabled,true);assert.match($('scanStatus').textContent,/mismatched receipt/);
 rewriteScope=x=>{x.view.tags=['Different'];return x;};
 await runScan();assert.equal(scanPage,null);assert.equal($('scanCSV').disabled,true);
 // JSON object key order alone is not revision identity.
 const reorder=x=>Array.isArray(x)?x.map(reorder):x&&typeof x==='object'?Object.fromEntries(Object.entries(x).reverse().map(([k,v])=>[k,reorder(v)])):x;
 rewriteScope=reorder;await runScan();assert.equal($('scanEvidence').disabled,false);
 rewriteScope=x=>x;
 $('scanHistoryStart').value='2026-12-01';$('scanHistoryEnd').value='2026-12-02';
 await runScanHistory();assert.equal(latest('/history').scan_id,'original');assert.equal($('scanHistoryEvidence').disabled,false);
 rewriteHistoryPage=(x,i)=>{if(i===1)x.filters.children[0].op='lt';return x;};
 await runScanHistory();assert.equal(scanHistory,null);assert.equal($('scanHistoryEvidence').disabled,true);
 assert.match($('scanHistoryStatus').textContent,/mismatched receipt/);
 rewriteHistoryPage=x=>x;rewriteScope=x=>{x.view.state='all';return x;};
 await runScanHistory();assert.equal(scanHistory,null);assert.equal($('scanHistoryEvidence').disabled,true);
 rewriteScope=x=>x;await runScan();assert.equal($('scanEvidence').disabled,false);
 const retained=scanPage;rewriteScope=x=>{x.filters.children[0].op='lt';return x;};
 await runScan(retained.next);assert.equal(scanPage,retained);assert.match($('scanStatus').textContent,/Next page unavailable/);
 assert.equal($('scanEvidence').disabled,false); // retained exact prior only
 rewriteScope=x=>x;
 $('scanTags').value='Momentum, Swing';
 $('scanSort').value='close';$('scanState').value='all';
 scanColumns=scanColumns.filter(key=>key!=='volume');
 await runScan('00000000-0000-0000-0000-000000000050');
 assert.equal(latest('/run').scan_id,'original');
 assert.equal(latest('/run').after,'00000000-0000-0000-0000-000000000050');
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
 const oldRequest=scanRequest(),expiredLoad=rowButton('Load saved scan');
 epoch++;assert.equal(scanScope(oldRequest),null);clearScan();expiredLoad.onclick();
 assert.equal(scanSaved,null);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        source = SCAN_JS.removesuffix(setup_scan_view.JS)
        result = subprocess.run(
            ["node"], input=fixture + source + checks,
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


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
const receipt={...item,start:day,end:day,source:'legacy_gb_spot',scope:'saved_entry_condition_research',option_archive:'upstox_option',contract_dataset_sha256:hex,
 evidence_sha256:hex,timeframe_minutes:1,live:false,execution_eligible:false,contract_mapping_verified:false,calendar_verified:false,provider_verified:false,acquisition_cutoff_verified:false,
 supported_sources:['close'],limitations:[],cases:[{case_index:0,name:'Case',trigger:'cond',enabled:true,entry_conditions:[],legs:[]}],
 days:[{day,minute_count:375,nominal_grid_complete:true,observation_sha256:hex,cases:[{case_index:0,state:'premium_condition_matches',matches:3,unknown_bars:0,window_bars:3,samples_truncated:false,
 full_setup_state:'unknown_contract_and_execution_evidence',samples:[16,17,18].map(m=>({closed_at:day+'T09:'+m+':00+05:30',
 open:'25.0',high:'26.0',low:'24.0',close:'25.0',condition_state:'premium_condition_true',
 conditions:[{slot_index:0,left:'25.0',right:'20.0',state:'match'}]})),contract_evidence:[{expiry:'2025-10-02',option_type:'CE',strike:'26000',state:'complete_nominal_contract_session',observed_minutes:375,series_id:hex,observation_sha256:hex}]}]}]};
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
 response={...receipt,source:'upstox_spot'};await $('setupScanRun').onclick();assert.equal(setupScanReceipt,null);
 $('setupScanSource').value='upstox_spot';await $('setupScanRun').onclick();assert.equal(setupScanReceipt.source,'upstox_spot');
 $('setupScanSource').value='legacy_gb_spot';
 response={...receipt,contract_dataset_sha256:'invalid'};await $('setupScanRun').onclick();
 assert.equal($('setupScanStatus').textContent,'Invalid setup research receipt');assert.equal(setupScanReceipt,null);
 response={...receipt,execution_eligible:true};await $('setupScanRun').onclick();assert.equal(setupScanReceipt,null);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        result=subprocess.run(["node"],input=fixture+setup_scan_view.JS+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_paired_setups_render_exact_secondary_scope_and_missing_buckets(self):
        fixture=r"""
const assert=require('node:assert/strict');
class El{constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.value='';}
 append(...items){this.children.push(...items)}replaceChildren(...items){this.children=items}
 get text(){return [this.textContent,...this.children.map(x=>typeof x==='string'?x:x.text)].join(' ');}
}
const fields=new Map(),tables=[];
const node=(tag,text)=>new El(tag,text),$=id=>{if(!fields.has(id))fields.set(id,new El(id));return fields.get(id)};
const Option=class{constructor(label,value){this.label=label;this.value=value}};
const labTable=(host,cols,rows)=>tables.push({cols,rows});
let epoch=1;const day='2025-10-01',hex='a'.repeat(64),item={strategy_id:'exact',snapshot_hash:hex,instrument:'N50',secondary_index:'BN',name:'Paired'};
const receipt={...item,start:day,end:day,source:'legacy_gb_spot',scope:'paired_index_entry_condition_research',timeframe_minutes:5,
 secondary_source:{instrument:'BN',spot_source:'legacy_gb_spot',first:day,last:day,option_archive:null},
 paired_input_sha256:hex,secondary_dataset_sha256:'b'.repeat(64),evidence_sha256:hex,live:false,execution_eligible:false,contract_mapping_verified:false,calendar_verified:false,provider_verified:false,acquisition_cutoff_verified:false,
 supported_sources:['close','ref_close'],limitations:[],cases:[{case_index:0,name:'Case',trigger:'cond',enabled:true,entry_conditions:[],legs:[]}],
 days:[{day,minute_count:375,nominal_grid_complete:true,observation_sha256:hex,secondary_evidence:{minute_count:374,missing_minutes:1,complete_chart_buckets:74,aligned_chart_buckets:75,volume_known_buckets:74,observation_sha256:'b'.repeat(64)},
 cases:[{case_index:0,state:'spot_condition_matches',matches:1,unknown_bars:1,window_bars:2,samples_truncated:false,full_setup_state:'unknown_contract_and_execution_evidence',
 samples:[{closed_at:day+'T09:20:00+05:30',open:'101',high:'102',low:'100',close:'101',condition_state:'spot_condition_true',
 conditions:[{slot_index:0,left:'101',right:'90',state:'match'}],secondary_bar:{ref_close:'90.0'}}]}]}]};
let response=receipt;
async function api(path){return path==='/api/workspace/strategies'?{items:[item]}:response;}
"""
        checks=r"""
(async()=>{
 await $('setupScanRefresh').onclick();
 assert.match($('setupScanStrategy').children[1].label,/N50 \+ BN.*historical only/);
 $('setupScanStrategy').value=item.strategy_id;$('setupScanStart').value=day;$('setupScanEnd').value=day;
 await $('setupScanRun').onclick();
 assert.match($('setupScanResults').text,/Pinned secondary index BN/);
 assert.match($('setupScanResults').text,/374 \/ 375.*missing 1.*74 \/ 75/);
 const sampleTable=tables.find(x=>x.cols.includes('Secondary closed bucket'));
 assert.equal(JSON.parse(sampleTable.rows[0].at(-1)).ref_close,'90.0');
 assert.equal(setupScanReceipt.paired_input_sha256,hex);
 response={...receipt,secondary_source:{...receipt.secondary_source,instrument:'FIN'}};await $('setupScanRun').onclick();
 assert.equal($('setupScanStatus').textContent,'Invalid setup research receipt');assert.equal(setupScanReceipt,null);
 response={...receipt,execution_eligible:true};await $('setupScanRun').onclick();assert.equal(setupScanReceipt,null);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        result=subprocess.run(["node"],input=fixture+setup_scan_view.JS+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__ == "__main__":
    unittest.main()

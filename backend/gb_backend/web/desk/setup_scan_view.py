"""Saved-strategy spot-condition research inside the existing Screener."""
HTML = """
<section aria-labelledby="setupScanHeading">
<h4 id="setupScanHeading">Saved Strategy · Historical Entry Conditions</h4>
<p>Read-only research of the exact saved strategy and index archive. Raw OHLC, candle structure, ORB, finite-window MA, Bollinger, Donchian and observed-volume conditions are supported when all necessary inputs exist. Default mode keeps recursive indicators and earlier sessions unknown. Optional retained spot context uses an explicitly bounded complete chronological minute prefix and canonical Builder recursive/previous-session calculations; unknown missing days block context, no unbounded-history parity. Exact selected-expiry/fixed-strike retained option sessions can provide single-contract premium condition evidence and multi-leg archive coverage. Dynamic mapping, exchange certification and full setup eligibility remain unknown; an occurrence is not a trade.</p>
<div class="scan-controls">
<label>Saved strategy revision<select id="setupScanStrategy"><option value="">Select saved strategy</option></select></label>
<button id="setupScanRefresh" type="button">Refresh strategy revisions</button>
<label>From date<input type="date" id="setupScanStart"></label>
<label>Through date<input type="date" id="setupScanEnd"></label>
<label>Retained spot context from (optional; max 30 calendar days through end)<input type="date" id="setupScanContextStart"></label>
<button id="setupScanRun" type="button" disabled>Check saved entry conditions</button>
<button id="setupScanExport" type="button" disabled>Export setup research evidence</button>
<button id="setupScanExcel" type="button" disabled>Export setup research Excel</button>
</div><p id="setupScanStatus" role="status"></p><div id="setupScanResults"></div>
</section>
"""
JS = r"""
let setupScanGeneration=0,setupScanRefreshGeneration=0,setupScanItems=[],setupScanReceipt=null,setupScanBusy=false;
function setupScanControls(){
 $('setupScanRun').disabled=setupScanBusy||!$('setupScanStrategy').value||!$('setupScanStart').value||!$('setupScanEnd').value;
 $('setupScanExport').disabled=!setupScanReceipt;$('setupScanExcel').disabled=!setupScanReceipt;
}
function setupScanInvalidate(){
 setupScanGeneration++;setupScanBusy=false;setupScanReceipt=null;
 $('setupScanResults').replaceChildren();$('setupScanStatus').textContent='';setupScanControls();
}
function resetSetupScan(){
 setupScanRefreshGeneration++;setupScanInvalidate();setupScanItems=[];$('setupScanStrategy').replaceChildren(new Option('Select saved strategy',''));
 $('setupScanStart').value='';$('setupScanEnd').value='';$('setupScanContextStart').value='';$('setupScanRefresh').disabled=false;setupScanControls();
}
for(const id of ['setupScanStrategy','setupScanStart','setupScanEnd','setupScanContextStart'])$(id).onchange=setupScanInvalidate;
$('setupScanRefresh').onclick=async()=>{
 if($('workspace').hidden)return;
 resetSetupScan();const gen=epoch,rev=setupScanRefreshGeneration;
 $('setupScanRefresh').disabled=true;
 try{
  const r=await api('/api/workspace/strategies');
  if(gen!==epoch||rev!==setupScanRefreshGeneration||$('workspace').hidden)return;
  if(!Array.isArray(r.items)||r.items.some(i=>typeof i.strategy_id!=='string'||typeof i.snapshot_hash!=='string'||! /^[a-f0-9]{64}$/.test(i.snapshot_hash)))throw Error('Invalid saved strategy list');
  setupScanItems=r.items;
  for(const item of setupScanItems)$('setupScanStrategy').append(new Option(item.name+' · '+item.instrument+' · '+item.snapshot_hash.slice(0,12),item.strategy_id));
  $('setupScanStatus').textContent=setupScanItems.length+' authorized saved revisions'+(r.truncated?' (bounded list)':'')+'.';
 }catch(e){if(gen===epoch&&rev===setupScanRefreshGeneration&&!$('workspace').hidden)$('setupScanStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===setupScanRefreshGeneration){$('setupScanRefresh').disabled=false;setupScanControls();}}
};
function setupScanReceiptMatches(r,item,start,end,contextStart=null){
 if(!r||r.strategy_id!==item.strategy_id||r.snapshot_hash!==item.snapshot_hash||r.instrument!==item.instrument||r.start!==start||r.end!==end||!(contextStart? r.scope==='spot_retained_context_entry_conditions':['spot_entry_condition_only','saved_entry_condition_research'].includes(r.scope))||r.execution_eligible!==false||r.live!==false)return false;
 if(contextStart&&(r.context_start!==contextStart||! /^[a-f0-9]{64}$/.test(r.context_archive_sha256||'')||!Array.isArray(r.context_days)||r.context_days.length<1||r.context_days.length>30||r.context_days[0].day!==contextStart||r.context_days.at(-1).day!==end||r.context_days.some((d,i)=>! /^[a-f0-9]{64}$/.test(d.observation_sha256||'')||i&&d.day<=r.context_days[i-1].day)))return false;
 if(r.contract_mapping_verified!==false||r.calendar_verified!==false||r.provider_verified!==false||r.acquisition_cutoff_verified!==false||! /^[a-f0-9]{64}$/.test(r.evidence_sha256||''))return false;
 if(r.scope==='saved_entry_condition_research'&&(r.option_archive!=='upstox_option'||! /^[a-f0-9]{64}$/.test(r.contract_dataset_sha256||'')))return false;
 if(!Array.isArray(r.cases)||!Array.isArray(r.days)||!Array.isArray(r.limitations)||!Array.isArray(r.supported_sources))return false;
 const cases=new Set(r.cases.map(c=>c.case_index));
 if(cases.size!==r.cases.length)return false;
 let prior='';
 for(const day of r.days){
  if(typeof day.day!=='string'||day.day<start||day.day>end||day.day<=prior||! /^[a-f0-9]{64}$/.test(day.observation_sha256||'')||!Array.isArray(day.cases))return false;
  const seen=new Set();
  for(const c of day.cases){
   if(!cases.has(c.case_index)||seen.has(c.case_index)||c.full_setup_state!=='unknown_contract_and_execution_evidence'||!Array.isArray(c.samples))return false;
   seen.add(c.case_index);
  }
  prior=day.day;
 }
 return true;
}
function renderSetupScan(r){
 const host=$('setupScanResults');host.replaceChildren(node('p',r.instrument+' · '+r.timeframe_minutes+' minute · exact revision '+r.snapshot_hash),node('p','Receipt SHA-256 '+r.evidence_sha256));
 for(const line of r.limitations)host.append(node('p',line));
 host.append(node('p','Supported sources for this revision: '+r.supported_sources.join(', ')));
 if(r.context_days){host.append(node('p','Retained context start '+r.context_start+' · actual seed '+(r.context_seed_day||'Unavailable')+' · archive SHA-256 '+r.context_archive_sha256));
  labTable(host,['Context day','Stored minutes','Context state','Reviewed calendar','Calendar evidence SHA-256','Observation SHA-256'],r.context_days.map(d=>[d.day,d.minute_count,d.state,d.calendar_status,d.calendar_evidence_sha256,d.observation_sha256]));}
 const cases=new Map(r.cases.map(c=>[c.case_index,c]));
 labTable(host,['Case','Trigger','Enabled','Entry conditions','Leg mapping'],r.cases.map(c=>[c.name,c.trigger,c.enabled?'Yes':'No',JSON.stringify(c.entry_conditions),JSON.stringify(c.legs)]));
 for(const day of r.days){
  const section=node('details','');section.className='research-card';section.open=true;
  section.append(node('summary',day.day+' · '+day.minute_count+' stored minutes'),node('p',day.nominal_grid_complete?'Complete nominal minute grid; exchange calendar unverified.':'Missing or incomplete nominal grid.'),node('p','Input SHA-256 '+day.observation_sha256+(day.context_state?' · '+day.context_state:'')));
  labTable(section,['Case','Entry evidence state','Observed matches','Unknown bars','Full setup'],day.cases.map(c=>[cases.get(c.case_index)?.name,c.state.replaceAll('_',' '),c.matches,c.unknown_bars,'Unknown — contracts and eligibility unverified']));
  for(const c of day.cases)if(c.contract_evidence?.length){
   section.append(node('p',(cases.get(c.case_index)?.name||'Case')+' · retained contract session evidence'));
   labTable(section,['Expiry','Side','Strike','State','Stored minutes','Series ID','Observation SHA-256','Sample closes'],c.contract_evidence.map(e=>[e.expiry,e.option_type,e.strike,e.state,e.observed_minutes,e.series_id,e.observation_sha256,JSON.stringify(e.sample_closes||[])]));
  }
  for(const c of day.cases)if(c.samples.length){
   section.append(node('p',(cases.get(c.case_index)?.name||'Case')+' · sample occurrences'+(c.samples_truncated?' (first 10 only)':'')));
   labTable(section,['Closed at (IST)','Open','High','Low','Close','Condition','Operand evidence'],c.samples.map(x=>[x.closed_at,x.open,x.high,x.low,x.close,x.condition_state,x.conditions.map(v=>'Rule '+(v.slot_index+1)+': '+(v.left??'Unknown')+' / '+(v.right??'Unknown')+' · '+v.state).join('; ')]));
  }
  host.append(section);
 }
}
$('setupScanRun').onclick=async()=>{
 if($('workspace').hidden||setupScanBusy)return;
 const item=setupScanItems.find(i=>i.strategy_id===$('setupScanStrategy').value);
 const start=$('setupScanStart').value,end=$('setupScanEnd').value,contextStart=$('setupScanContextStart').value||null;
 if(!item||!start||!end)return;
 if(start>end){$('setupScanStatus').textContent='Start date must not follow end date.';return;}
 if(contextStart&&contextStart>start){$('setupScanStatus').textContent='Context start must not follow evaluation start.';return;}
 setupScanInvalidate();const gen=epoch,rev=setupScanGeneration;setupScanBusy=true;setupScanControls();
 $('setupScanStatus').textContent='Checking exact saved revision against stored minutes…';
 try{
  const r=await api('/api/workspace/scans/strategy-setup',{strategy_id:item.strategy_id,snapshot_hash:item.snapshot_hash,start,end,...(contextStart?{context_start:contextStart}:{})});
  if(gen!==epoch||rev!==setupScanGeneration||$('workspace').hidden)return;
  if(!setupScanReceiptMatches(r,item,start,end,contextStart))throw Error('Invalid setup research receipt');
  renderSetupScan(r);setupScanReceipt=r;$('setupScanStatus').textContent='Entry-condition evidence ready. Full strategy setup remains unknown.';
 }catch(e){if(gen===epoch&&rev===setupScanGeneration&&!$('workspace').hidden){setupScanReceipt=null;$('setupScanResults').replaceChildren();$('setupScanStatus').textContent=e.message;}}
 finally{if(gen===epoch&&rev===setupScanGeneration){setupScanBusy=false;setupScanControls();}}
};
$('setupScanExport').onclick=()=>{if(setupScanReceipt&&!$('workspace').hidden)scanDownloadBlob('greenbull-setup-research.json',new Blob([JSON.stringify(setupScanReceipt,null,2)],{type:'application/json'}));};
$('setupScanExcel').onclick=()=>{
 const r=setupScanReceipt;if(!r||$('workspace').hidden)return;
 const results=[['Day','Case','Entry state','Matches','Unknown bars','Full setup','Stored minutes','Observation SHA256','Contract evidence']];
 const occurrences=[['Day','Case','Closed IST','Open','High','Low','Close','Condition','Operand evidence']];
 for(const d of r.days)for(const c of d.cases){
  results.push([d.day,c.case_index,c.state,c.matches,c.unknown_bars,c.full_setup_state,d.minute_count,d.observation_sha256,JSON.stringify(c.contract_evidence||[])]);
  for(const x of c.samples)occurrences.push([d.day,c.case_index,x.closed_at,x.open,x.high,x.low,x.close,x.condition_state,JSON.stringify(x.conditions)]);
 }
 const definitions=[['Case','Name','Trigger','Enabled','Entry conditions','Leg mapping'],...r.cases.map(c=>[c.case_index,c.name,c.trigger,c.enabled,JSON.stringify(c.entry_conditions),JSON.stringify(c.legs)])];
 const provenance=[['Field','Value'],['Strategy revision',r.snapshot_hash],['Instrument',r.instrument],['Timeframe minutes',r.timeframe_minutes],['Start',r.start],['End',r.end],['Source',r.source],['Method',r.method],['Evidence SHA256',r.evidence_sha256],['Option archive',r.option_archive||'Unavailable'],['Contract dataset SHA256',r.contract_dataset_sha256||'Unavailable'],['Retained context start',r.context_start||'Not requested'],['Actual context seed',r.context_seed_day||'Unavailable'],['Context archive SHA256',r.context_archive_sha256||'Unavailable'],...r.limitations.map(x=>['Limitation',x])];
 scanDownloadBlob('greenbull-setup-research.xlsx',scanWorkbook([{name:'Daily evidence',rows:results},{name:'Occurrences',rows:occurrences},{name:'Saved rules',rows:definitions},{name:'Provenance',rows:provenance},...(r.context_days?[{name:'Retained context',rows:[['Day','Stored minutes','Context state','Calendar state','Calendar SHA256','Observation SHA256'],...r.context_days.map(d=>[d.day,d.minute_count,d.state,d.calendar_status,d.calendar_evidence_sha256,d.observation_sha256])]}]:[])]));
};
"""

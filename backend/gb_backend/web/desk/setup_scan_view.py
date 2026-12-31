"""Saved-strategy spot-condition research inside the existing Screener."""
HTML = """
<section aria-labelledby="setupScanHeading">
<h4 id="setupScanHeading">Saved Strategy · Historical Entry Conditions</h4>
<p>Read-only research of the exact saved strategy and index archive. Choose one retained spot archive explicitly; missing rows never substitute another archive. Raw OHLC, candle structure, ORB, finite-window MA, Bollinger, Donchian and observed-volume conditions are supported when all necessary inputs exist. Default mode keeps recursive indicators and earlier sessions unknown. Optional retained context uses an explicitly bounded complete chronological minute prefix and canonical Builder recursive/previous-session calculations; unknown missing days block context, no unbounded-history parity. The premium variant requires exactly one enabled saved condition case, one fixed-strike selected-expiry contract and reviewed complete derivative sessions. Exact selected-expiry/fixed-strike retained option sessions can provide single-contract premium condition evidence and multi-leg archive coverage. A separately supported pinned secondary index uses exact closed paired OHLC/volume buckets in default mode; retained context only supports one spot index. Owner-only saved MAPPED equity/future revisions can use their exact centrally retained Dhan source on reviewed complete sessions. Dynamic mapping, exchange certification and full setup eligibility remain unknown; an occurrence is not a trade.</p>
<div class="scan-controls">
<label>Saved strategy revision<select id="setupScanStrategy"><option value="">Select saved strategy</option></select></label>
<button id="setupScanRefresh" type="button">Refresh strategy revisions</button>
<label>Retained spot archive<select id="setupScanSource"><option value="legacy_gb_spot">Legacy GB spot archive</option><option value="upstox_spot">Upstox retained spot archive</option></select></label>
<label>From date<input type="date" id="setupScanStart"></label>
<label>Through date<input type="date" id="setupScanEnd"></label>
<label>Retained context from (optional; max 30 calendar days through end)<input type="date" id="setupScanContextStart"></label>
<button id="setupScanRun" type="button" disabled>Check saved entry conditions</button>
<button id="setupScanExport" type="button" disabled>Export setup research evidence</button>
<button id="setupScanExcel" type="button" disabled>Export setup research Excel</button>
<button id="setupScanPackage" type="button" disabled>Export reproducible setup inputs (bounded)</button>
</div><p id="setupScanMappedHint" hidden>Mapped revision uses its exact retained central Dhan archive (owner only), not the index spot selector or retained context.</p><p id="setupScanStatus" role="status"></p><div id="setupScanResults"></div>
</section>
<section aria-labelledby="setupBatchHeading"><h4 id="setupBatchHeading">Compare exact saved strategy revisions</h4>
<p>Select up to eight authorized immutable revisions below after refreshing the Strategy Library. Each runs independently on its own saved instrument binding and chosen retained source; no rule transfer, automatic universe or execution. Common evaluation range, max 32 total retained calendar days across the batch.</p>
<div id="setupBatchChoices"></div><div class="scan-controls">
<label>Batch from date<input type="date" id="setupBatchStart"></label>
<label>Batch through date<input type="date" id="setupBatchEnd"></label>
<button id="setupBatchRun" type="button" disabled>Check selected saved revisions</button>
<button id="setupBatchExport" type="button" disabled>Export exact batch evidence</button>
</div><p id="setupBatchStatus" role="status"></p><div id="setupBatchResults"></div>
</section>
"""
JS = r"""
let setupScanGeneration=0,setupScanRefreshGeneration=0,setupScanItems=[],setupScanReceipt=null,setupScanBusy=false,setupScanPackageBusy=false;
function setupScanControls(){
 const item=setupScanItems.find(i=>i.strategy_id===$('setupScanStrategy').value),mapped=item?.instrument==='MAPPED';
 $('setupScanSource').disabled=mapped;$('setupScanContextStart').disabled=mapped;$('setupScanMappedHint').hidden=!mapped;if(mapped)$('setupScanContextStart').value='';
 $('setupScanRun').disabled=setupScanBusy||!$('setupScanStrategy').value||!$('setupScanStart').value||!$('setupScanEnd').value;
 $('setupScanExport').disabled=!setupScanReceipt;$('setupScanExcel').disabled=!setupScanReceipt;$('setupScanPackage').disabled=!setupScanReceipt||setupScanPackageBusy;
}
function setupScanInvalidate(){
 setupScanGeneration++;setupScanBusy=false;setupScanPackageBusy=false;setupScanReceipt=null;
 $('setupScanResults').replaceChildren();$('setupScanStatus').textContent='';setupScanControls();
}
function resetSetupScan(){
 setupScanRefreshGeneration++;setupScanInvalidate();setupScanItems=[];resetSetupBatch();$('setupScanStrategy').replaceChildren(new Option('Select saved strategy',''));
 $('setupScanSource').value='legacy_gb_spot';$('setupScanStart').value='';$('setupScanEnd').value='';$('setupScanContextStart').value='';$('setupScanRefresh').disabled=false;setupScanControls();
}
for(const id of ['setupScanStrategy','setupScanSource','setupScanStart','setupScanEnd','setupScanContextStart'])$(id).onchange=setupScanInvalidate;
$('setupScanRefresh').onclick=async()=>{
 if($('workspace').hidden)return;
 resetSetupScan();const gen=epoch,rev=setupScanRefreshGeneration;
 $('setupScanRefresh').disabled=true;
 try{
  const r=await api('/api/workspace/strategies');
  if(gen!==epoch||rev!==setupScanRefreshGeneration||$('workspace').hidden)return;
  if(!Array.isArray(r.items)||r.items.some(i=>typeof i.strategy_id!=='string'||typeof i.snapshot_hash!=='string'||! /^[a-f0-9]{64}$/.test(i.snapshot_hash)))throw Error('Invalid saved strategy list');
  setupScanItems=r.items;renderSetupBatchChoices(r.items);
  for(const item of setupScanItems)$('setupScanStrategy').append(new Option(item.name+' · '+item.instrument+(item.secondary_index?' + '+item.secondary_index+' (historical only)':'')+' · '+item.snapshot_hash.slice(0,12),item.strategy_id));
  $('setupScanStatus').textContent=setupScanItems.length+' authorized saved revisions'+(r.truncated?' (bounded list)':'')+'.';
 }catch(e){if(gen===epoch&&rev===setupScanRefreshGeneration&&!$('workspace').hidden)$('setupScanStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===setupScanRefreshGeneration){$('setupScanRefresh').disabled=false;setupScanControls();}}
};
function setupScanReceiptMatches(r,item,start,end,contextStart=null,source='legacy_gb_spot'){
 const mapped=item.instrument==='MAPPED';
 if(!r||r.strategy_id!==item.strategy_id||r.snapshot_hash!==item.snapshot_hash||r.instrument!==item.instrument||r.source!==source||r.start!==start||r.end!==end||!(mapped?r.scope==='mapped_saved_entry_conditions'&&!contextStart:contextStart? ['spot_retained_context_entry_conditions','premium_retained_context_entry_conditions'].includes(r.scope):['spot_entry_condition_only','saved_entry_condition_research','paired_index_entry_condition_research'].includes(r.scope))||r.execution_eligible!==false||r.live!==false)return false;
 if(mapped&&(!r.mapped_binding||r.mapped_binding.source!=='dhan_intraday'||! /^[a-f0-9]{64}$/.test(r.mapped_binding.series_id||'')||! /^[a-f0-9]{64}$/.test(r.mapped_dataset_sha256||'')||r.mapped_identity&&
   (r.mapped_identity.source_key!==r.mapped_binding.series_id||r.mapped_identity.archive!=='dhan'||r.mapped_identity.segment!==r.mapped_binding.segment||r.mapped_identity.instrument_kind!==r.mapped_binding.instrument||r.mapped_identity.interval_minutes!==r.mapped_binding.interval||! /^[a-f0-9]{64}$/.test(r.mapped_identity.series_id||''))))return false;
 if(contextStart&&(r.context_start!==contextStart||! /^[a-f0-9]{64}$/.test(r.context_archive_sha256||'')||!Array.isArray(r.context_days)||r.context_days.length<1||r.context_days.length>30||r.context_days[0].day!==contextStart||r.context_days.at(-1).day!==end||r.context_days.some((d,i)=>! /^[a-f0-9]{64}$/.test(d.observation_sha256||'')||i&&d.day<=r.context_days[i-1].day)))return false;
 if(r.contract_mapping_verified!==false||r.calendar_verified!==false||r.provider_verified!==false||r.acquisition_cutoff_verified!==false||! /^[a-f0-9]{64}$/.test(r.evidence_sha256||''))return false;
 if(r.scope==='premium_retained_context_entry_conditions'&&(r.price_source!=='upstox_option'||!r.premium_contract||! /^[a-f0-9]{64}$/.test(r.premium_contract.series_id||'')||! /^[a-f0-9]{64}$/.test(r.premium_contract.metadata_digest||'')))return false;
 if((r.scope==='saved_entry_condition_research'||r.option_archive)&&(r.option_archive!=='upstox_option'||! /^[a-f0-9]{64}$/.test(r.contract_dataset_sha256||'')))return false;
 const paired=r.scope==='paired_index_entry_condition_research';
 if(paired!==!!item.secondary_index)return false;
 if(paired&&(r.secondary_source?.instrument!==item.secondary_index||r.secondary_source?.instrument===r.instrument||
   r.secondary_source?.spot_source!=='legacy_gb_spot'||r.secondary_source?.first!==start||r.secondary_source?.last!==end||
   r.secondary_source?.option_archive!==null||! /^[a-f0-9]{64}$/.test(r.secondary_dataset_sha256||'')||
   ! /^[a-f0-9]{64}$/.test(r.paired_input_sha256||'')))return false;
 if(!Array.isArray(r.cases)||!Array.isArray(r.days)||!Array.isArray(r.limitations)||!Array.isArray(r.supported_sources))return false;
 // Exactly one row per requested day and saved case: a missing row is not an empty result.
 const startMs=Date.parse(start+'T00:00:00Z'),endMs=Date.parse(end+'T00:00:00Z'),dayMs=86400000;
 if(!Number.isFinite(startMs)||!Number.isFinite(endMs)||new Date(startMs).toISOString().slice(0,10)!==start||
   new Date(endMs).toISOString().slice(0,10)!==end||endMs<startMs||endMs-startMs>=7*dayMs||
   r.days.length!==(endMs-startMs)/dayMs+1||!r.cases.length)return false;
 const cases=new Set();
 for(const [index,c] of r.cases.entries()){
  if(!c||c.case_index!==index)return false;
  cases.add(c.case_index);
 }
 const tf=r.timeframe_minutes,count=(value,max)=>Number.isSafeInteger(value)&&value>=0&&value<=max;
 const interval=mapped?r.source_interval_minutes:1;
 if(!Number.isSafeInteger(tf)||tf<1||tf>75||375%tf!==0||
   !Number.isSafeInteger(interval)||interval<1||tf%interval!==0||375%interval!==0||
   (mapped&&r.mapped_binding.interval!==interval))return false;
 for(const [index,day] of r.days.entries()){
  if(!day||day.day!==new Date(startMs+index*dayMs).toISOString().slice(0,10)||
     ! /^[a-f0-9]{64}$/.test(day.observation_sha256||'')||!Array.isArray(day.cases)||day.cases.length!==cases.size||
     typeof day.nominal_grid_complete!=='boolean')return false;
  if(mapped){
   if(!count(day.source_candle_count,1440/interval)||(interval===1?day.minute_count!==day.source_candle_count:day.minute_count!==null)||
     (day.nominal_grid_complete&&day.source_candle_count!==375/interval))return false;
  }else if(!count(day.minute_count,1440)||(day.nominal_grid_complete&&day.minute_count!==375))return false;
  if(paired&&(!day.secondary_evidence||! /^[a-f0-9]{64}$/.test(day.secondary_evidence.observation_sha256||'')))return false;
  const seen=new Set();
  for(const c of day.cases){
   if(!c||!cases.has(c.case_index)||seen.has(c.case_index)||c.full_setup_state!=='unknown_contract_and_execution_evidence'||
      typeof c.state!=='string'||!Array.isArray(c.samples)||!count(c.matches,375/tf)||
      c.samples.length!==Math.min(c.matches,10)||c.samples_truncated!==(c.matches>10))return false;
   if(c.window_bars===null||c.unknown_bars===null){
    if(c.window_bars!==null||c.unknown_bars!==null||c.matches!==0)return false;
   }else if(!count(c.window_bars,375/tf)||!count(c.unknown_bars,c.window_bars))return false;
   if(c.eligibility&&(!['case_disabled','known_filter_rejection','full_eligibility_unknown'].includes(c.eligibility.state)||typeof c.eligibility.known_filter_rejection!=='boolean'||(c.eligibility.state==='known_filter_rejection')!==c.eligibility.known_filter_rejection))return false;
   let previousSample='';
   for(const sample of c.samples){
    if(!sample||typeof sample.closed_at!=='string'||!sample.closed_at.startsWith(day.day+'T')||
       sample.closed_at<=previousSample||!Array.isArray(sample.conditions))return false;
    if(r.premium_contract&&(sample.retained_contract_close?.series_id!==r.premium_contract.series_id||! /^[a-f0-9]{64}$/.test(sample.retained_contract_close?.batch_digest||'')||typeof sample.retained_contract_close?.close!=='string'))return false;
    if(mapped&&(!r.mapped_identity||sample.retained_mapped_close?.series_id!==r.mapped_identity.series_id||
      sample.retained_mapped_close?.source_key!==r.mapped_binding.series_id||! /^[a-f0-9]{64}$/.test(sample.retained_mapped_close?.batch_digest||'')))return false;
    previousSample=sample.closed_at;
   }
   seen.add(c.case_index);
  }
 }
 return true;
}
function renderSetupScan(r){
 const host=$('setupScanResults');host.replaceChildren(node('p',r.instrument+' · '+r.timeframe_minutes+' minute · retained '+r.source+' · exact revision '+r.snapshot_hash),node('p','Receipt SHA-256 '+r.evidence_sha256));
 if(r.mapped_binding)host.append(node('p','Exact retained Dhan '+r.mapped_binding.instrument+' · '+r.mapped_binding.segment+' · security ID '+r.mapped_binding.security_id+' · '+r.source_interval_minutes+' minute source'),node('p','Mapped series '+(r.mapped_identity?.series_id||'Unavailable')+' · source key '+r.mapped_binding.series_id+' · dataset SHA-256 '+r.mapped_dataset_sha256));
 if(r.premium_contract)host.append(node('p','Retained premium price source '+r.price_source+' · exact contract '+r.premium_contract.expiry+' '+r.premium_contract.option_type+' '+r.premium_contract.strike+' · series ID '+r.premium_contract.series_id),node('p','Associated spot archive only; no spot prices substituted into premium conditions.'));
 if(r.secondary_source)host.append(node('p','Pinned secondary index '+r.secondary_source.instrument+' · '+r.secondary_source.spot_source),
    node('p','Paired input SHA-256 '+r.paired_input_sha256),node('p','Secondary dataset SHA-256 '+r.secondary_dataset_sha256));
 for(const line of r.limitations)host.append(node('p',line));
 host.append(node('p','Supported sources for this revision: '+r.supported_sources.join(', ')));
 if(r.context_days){host.append(node('p','Retained context start '+r.context_start+' · actual seed '+(r.context_seed_day||'Unavailable')+' · archive SHA-256 '+r.context_archive_sha256));
  labTable(host,['Context day','Stored minutes','Context state','Reviewed calendar','Calendar evidence SHA-256','Observation SHA-256',...(r.premium_contract?['Calendar segment']:[])],r.context_days.map(d=>[d.day,d.minute_count,d.state,d.calendar_status,d.calendar_evidence_sha256,d.observation_sha256,...(r.premium_contract?[d.calendar_segment]:[])]));}
 const cases=new Map(r.cases.map(c=>[c.case_index,c]));
 labTable(host,['Case','Trigger','Enabled','Entry conditions','Leg mapping'],r.cases.map(c=>[c.name,c.trigger,c.enabled?'Yes':'No',JSON.stringify(c.entry_conditions),JSON.stringify(c.legs)]));
 for(const day of r.days){
  const section=node('details','');section.className='research-card';section.open=true;
  section.append(node('summary',day.day+' · '+(r.mapped_binding?day.source_candle_count+' stored '+r.source_interval_minutes+' minute candles':day.minute_count+' stored minutes')),node('p',day.nominal_grid_complete?(r.mapped_binding?'Complete reviewed nominal source-candle grid.':'Complete nominal minute grid; exchange calendar unverified.'):'Missing or incomplete nominal grid.'),node('p','Input SHA-256 '+day.observation_sha256+(day.context_state?' · '+day.context_state:'')));
  if(day.secondary_evidence){
   const e=day.secondary_evidence;
   section.append(node('p','Secondary stored minutes '+e.minute_count+' / 375 · missing '+e.missing_minutes+
     ' · complete chart buckets '+(e.complete_chart_buckets??'Unknown')+' / '+(e.aligned_chart_buckets??'Unknown')+
     ' · volume-known buckets '+(e.volume_known_buckets??'Unknown')),node('p','Secondary observation SHA-256 '+e.observation_sha256));
  }
  labTable(section,['Case','Entry evidence state','Observed matches','Unknown bars','Independent saved filters','Full setup'],day.cases.map(c=>[cases.get(c.case_index)?.name,c.state.replaceAll('_',' '),c.matches,c.unknown_bars,c.eligibility?.state==='known_filter_rejection'?'Known filter rejection — condition occurrences remain':c.eligibility?.state?.replaceAll('_',' ')||'Unknown','Unknown — contracts and eligibility unverified']));
  for(const c of day.cases)if(c.eligibility&&c.eligibility.state!=='case_disabled'){
   const e=c.eligibility;
   section.append(node('p',(cases.get(c.case_index)?.name||'Case')+' · independent saved eligibility evidence (not a trade)'));
   labTable(section,['Leg','Expiry','DTE calendar days','Saved max DTE','Skip expiry day','Date filter state','Reason'],e.selected_expiry_date_filters.map(l=>[l.leg_index+1,l.expiry||l.expiry_role,l.dte_calendar_days??'Unknown',l.max_dte??'Unknown',l.skip_expiry_day??'Unknown',l.state,l.reason]));
   labTable(section,['Filter','State','Evidence'],[['Spot gap',e.spot_gap_filter.state,JSON.stringify(e.spot_gap_filter)],['IV percentile',e.iv_percentile_filter.state,JSON.stringify(e.iv_percentile_filter)],['Base expiry selection',e.base_expiry_selection.state,JSON.stringify(e.base_expiry_selection)]]);
  }
  for(const c of day.cases)if(c.contract_evidence?.length){
   section.append(node('p',(cases.get(c.case_index)?.name||'Case')+' · retained contract session evidence'));
   labTable(section,['Expiry','Side','Strike','State','Stored minutes','Series ID','Observation SHA-256','Sample closes'],c.contract_evidence.map(e=>[e.expiry,e.option_type,e.strike,e.state,e.observed_minutes,e.series_id,e.observation_sha256,JSON.stringify(e.sample_closes||[])]));
  }
  for(const c of day.cases)if(c.samples.length){
   section.append(node('p',(cases.get(c.case_index)?.name||'Case')+' · sample occurrences'+(c.samples_truncated?' (first 10 only)':'')));
   labTable(section,['Closed at (IST)','Open','High','Low','Close','Condition','Operand evidence',...(r.secondary_source?['Secondary closed bucket']:[]),...(r.premium_contract?['Exact retained premium close']:[]),...(r.mapped_binding?['Exact mapped source close']:[])],c.samples.map(x=>[x.closed_at,x.open,x.high,x.low,x.close,x.condition_state,x.conditions.map(v=>'Rule '+(v.slot_index+1)+': '+(v.left??'Unknown')+' / '+(v.right??'Unknown')+' · '+v.state).join('; '),...(r.secondary_source?[JSON.stringify(x.secondary_bar||{})]:[]),...(r.premium_contract?[JSON.stringify(x.retained_contract_close||{})]:[]),...(r.mapped_binding?[JSON.stringify(x.retained_mapped_close||{})]:[])]));
  }
  host.append(section);
 }
}
$('setupScanRun').onclick=async()=>{
 if($('workspace').hidden||setupScanBusy)return;
 const item=setupScanItems.find(i=>i.strategy_id===$('setupScanStrategy').value);
 const mapped=item?.instrument==='MAPPED',start=$('setupScanStart').value,end=$('setupScanEnd').value,contextStart=mapped?null:$('setupScanContextStart').value||null,source=mapped?'dhan_intraday':$('setupScanSource').value;
 if(!item||!start||!end)return;
 if(start>end){$('setupScanStatus').textContent='Start date must not follow end date.';return;}
 if(!mapped&&!['legacy_gb_spot','upstox_spot'].includes(source)){$('setupScanStatus').textContent='Select a retained spot archive.';return;}
 if(source!=='legacy_gb_spot'&&item.secondary_index){$('setupScanStatus').textContent='Paired index research requires the Legacy GB spot archive.';return;}
 if(contextStart&&item.secondary_index){$('setupScanStatus').textContent='Retained context requires a single saved spot index; clear context start for paired index research.';return;}
 if(contextStart&&contextStart>start){$('setupScanStatus').textContent='Context start must not follow evaluation start.';return;}
 setupScanInvalidate();const gen=epoch,rev=setupScanGeneration;setupScanBusy=true;setupScanControls();
 $('setupScanStatus').textContent='Checking exact saved revision against stored minutes…';
 try{
  const r=await api('/api/workspace/scans/strategy-setup',{strategy_id:item.strategy_id,snapshot_hash:item.snapshot_hash,start,end,...(mapped?{}:{spot_source:source}),...(contextStart?{context_start:contextStart}:{})});
  if(gen!==epoch||rev!==setupScanGeneration||$('workspace').hidden)return;
  if(!setupScanReceiptMatches(r,item,start,end,contextStart,source))throw Error('Invalid setup research receipt');
  renderSetupScan(r);setupScanReceipt=r;$('setupScanStatus').textContent='Entry-condition evidence ready. Full strategy setup remains unknown.';
 }catch(e){if(gen===epoch&&rev===setupScanGeneration&&!$('workspace').hidden){setupScanReceipt=null;$('setupScanResults').replaceChildren();$('setupScanStatus').textContent=e.message;}}
 finally{if(gen===epoch&&rev===setupScanGeneration){setupScanBusy=false;setupScanControls();}}
};
$('setupScanExport').onclick=()=>{if(setupScanReceipt&&!$('workspace').hidden)scanDownloadBlob('greenbull-setup-research.json',new Blob([JSON.stringify(setupScanReceipt,null,2)],{type:'application/json'}));};
$('setupScanPackage').onclick=async()=>{
 const r=setupScanReceipt;if(!r||setupScanPackageBusy||$('workspace').hidden)return;
 const generation=setupScanGeneration,gen=epoch;
 const valid=()=>generation===setupScanGeneration&&gen===epoch&&setupScanReceipt===r&&!$('workspace').hidden;
 setupScanPackageBusy=true;setupScanControls();$('setupScanStatus').textContent='Checking exact retained inputs against the displayed evidence SHA-256…';
 try{
  const body={strategy_id:r.strategy_id,snapshot_hash:r.snapshot_hash,start:r.start,end:r.end,expected_evidence_sha256:r.evidence_sha256,
   ...(r.instrument==='MAPPED'?{}:{spot_source:r.source}),...(r.context_start?{context_start:r.context_start}:{})};
  const p=await api('/api/workspace/scans/strategy-setup/export',body);if(!valid())return;
  if(!p||p.method!=='saved_setup_reproduction_v1'||p.evidence_sha256!==r.evidence_sha256||p.execution_eligible!==false||p.live!==false||
     typeof p.export_json!=='string'||! /^[a-f0-9]{64}$/.test(p.file_sha256||'')||! /^[a-f0-9]{64}$/.test(p.package_sha256||''))throw Error('Invalid reproducible package.');
  const bytes=new TextEncoder().encode(p.export_json);
  if(bytes.length!==p.byte_count||bytes.length>4*1024*1024)throw Error('Invalid export byte count.');
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(v=>v.toString(16).padStart(2,'0')).join('');
  if(!valid())return;if(hash!==p.file_sha256)throw Error('Export file checksum differs.');
  scanDownloadBlob('greenbull-setup-reproduction.json',new Blob([p.export_json],{type:'application/json'}));
  $('setupScanStatus').textContent='Exact reproducible input package exported. File SHA-256 '+hash;
 }catch(e){if(valid())$('setupScanStatus').textContent=e.message.includes('setup_reproduction_size_limit')?'Input package exceeds 4 MiB. Choose a shorter historical range and run again.':e.message.includes('setup_research_evidence_changed')?'Retained evidence has changed. No old receipt was substituted; rerun setup research.':e.message;}
 finally{if(valid()){setupScanPackageBusy=false;setupScanControls();}}
};
$('setupScanExcel').onclick=()=>{
 const r=setupScanReceipt;if(!r||$('workspace').hidden)return;
 const results=[['Day','Case','Entry state','Matches','Unknown bars','Full setup','Stored minutes','Observation SHA256','Contract evidence','Secondary alignment','Independent saved eligibility evidence',...(r.mapped_binding?['Mapped source candles','Mapped calendar evidence']:[])]];
 const occurrences=[['Day','Case','Closed IST','Open','High','Low','Close','Condition','Operand evidence','Secondary closed bucket',...(r.premium_contract?['Exact retained premium close']:[]),...(r.mapped_binding?['Exact mapped source close']:[])]];
 for(const d of r.days)for(const c of d.cases){
  results.push([d.day,c.case_index,c.state,c.matches,c.unknown_bars,c.full_setup_state,d.minute_count,d.observation_sha256,JSON.stringify(c.contract_evidence||[]),JSON.stringify(d.secondary_evidence||{}),JSON.stringify(c.eligibility||{}),...(r.mapped_binding?[d.source_candle_count,d.calendar_evidence_sha256]:[])]);
  for(const x of c.samples)occurrences.push([d.day,c.case_index,x.closed_at,x.open,x.high,x.low,x.close,x.condition_state,JSON.stringify(x.conditions),JSON.stringify(x.secondary_bar||{}),...(r.premium_contract?[JSON.stringify(x.retained_contract_close||{})]:[]),...(r.mapped_binding?[JSON.stringify(x.retained_mapped_close||{})]:[])]);
 }
 const definitions=[['Case','Name','Trigger','Enabled','Entry conditions','Leg mapping'],...r.cases.map(c=>[c.case_index,c.name,c.trigger,c.enabled,JSON.stringify(c.entry_conditions),JSON.stringify(c.legs)])];
 const provenance=[['Field','Value'],['Strategy revision',r.snapshot_hash],['Instrument',r.instrument],['Timeframe minutes',r.timeframe_minutes],['Start',r.start],['End',r.end],['Source',r.source],['Method',r.method],['Evidence SHA256',r.evidence_sha256],['Option archive',r.option_archive||'Unavailable'],['Contract dataset SHA256',r.contract_dataset_sha256||'Unavailable'],['Mapped binding',JSON.stringify(r.mapped_binding||{})],['Mapped archive identity',JSON.stringify(r.mapped_identity||{})],['Mapped dataset SHA256',r.mapped_dataset_sha256||'Unavailable'],['Premium contract',JSON.stringify(r.premium_contract||{})],['Premium price source',r.price_source||'Not requested'],['Secondary source',JSON.stringify(r.secondary_source||{})],['Secondary dataset SHA256',r.secondary_dataset_sha256||'Unavailable'],['Paired input SHA256',r.paired_input_sha256||'Unavailable'],['Retained context start',r.context_start||'Not requested'],['Actual context seed',r.context_seed_day||'Unavailable'],['Context archive SHA256',r.context_archive_sha256||'Unavailable'],...r.limitations.map(x=>['Limitation',x])];
 scanDownloadBlob('greenbull-setup-research.xlsx',scanWorkbook([{name:'Daily evidence',rows:results},{name:'Occurrences',rows:occurrences},{name:'Saved rules',rows:definitions},{name:'Provenance',rows:provenance},...(r.context_days?[{name:'Retained context',rows:[['Day','Stored minutes','Context state','Calendar state','Calendar SHA256','Observation SHA256'],...r.context_days.map(d=>[d.day,d.minute_count,d.state,d.calendar_status,d.calendar_evidence_sha256,d.observation_sha256])]}]:[])]));
};
let setupBatchGeneration=0,setupBatchRows=[],setupBatchReceipt=null,setupBatchBusy=false;
function setupBatchControls(){
 const selected=setupBatchRows.filter(x=>x.check.checked).length;
 $('setupBatchRun').disabled=setupBatchBusy||!selected||!$('setupBatchStart').value||!$('setupBatchEnd').value;
 $('setupBatchExport').disabled=!setupBatchReceipt;
}
function setupBatchInvalidate(){
 setupBatchGeneration++;setupBatchBusy=false;setupBatchReceipt=null;$('setupBatchResults').replaceChildren();
 $('setupBatchStatus').textContent='';setupBatchControls();
}
function resetSetupBatch(){
 setupBatchRows=[];$('setupBatchChoices').replaceChildren();$('setupBatchStart').value='';$('setupBatchEnd').value='';setupBatchInvalidate();
}
function renderSetupBatchChoices(items){
 const host=$('setupBatchChoices');setupBatchRows=[];host.replaceChildren();
 for(const item of items){
  const mapped=item.instrument==='MAPPED',paired=!!item.secondary_index;
  const row=node('div',''),check=node('input',''),source=node('select',''),context=node('input','');
  row.className='scan-controls';check.type='checkbox';context.type='date';
  const choose=node('label',item.name+' · '+item.instrument+' · '+item.snapshot_hash.slice(0,12)),label=node('label','Exact retained source'),seed=node('label','Optional retained context start');
  check.setAttribute('aria-label','Select saved revision '+item.name+' '+item.snapshot_hash.slice(0,12));
  if(mapped){source.append(new Option('Exact saved mapped Dhan (owner only)','mapped'));source.disabled=true;}
  else{source.append(new Option('Legacy GB spot','legacy_gb_spot'));if(!paired)source.append(new Option('Upstox retained spot','upstox_spot'));}
  source.value=mapped?'mapped':'legacy_gb_spot';
  context.disabled=mapped||paired;source.setAttribute('aria-label','Retained source for '+item.name);context.setAttribute('aria-label','Retained context start for '+item.name);
  check.onchange=()=>{if(setupBatchRows.filter(x=>x.check.checked).length>8){check.checked=false;setupBatchInvalidate();$('setupBatchStatus').textContent='Choose at most eight revisions.';return;}setupBatchInvalidate();};
  context.onchange=source.onchange=setupBatchInvalidate;choose.prepend(check);label.append(source);seed.append(context);row.append(choose,label,seed);host.append(row);
  setupBatchRows.push({item,check,source,context});
 }
 if(!items.length)host.textContent='No authorized saved revisions.';
 setupBatchInvalidate();
}
$('setupBatchStart').onchange=$('setupBatchEnd').onchange=setupBatchInvalidate;
function setupBatchReceiptMatches(r,body,items){
 const hex=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
 if(!r||r.scope!=='explicit_saved_setup_revision_batch'||r.start!==body.start||r.end!==body.end||r.execution_eligible!==false||r.live!==false||
    r.selected_revisions!==body.items.length||!hex(r.evidence_sha256)||!Array.isArray(r.rows)||r.rows.length!==body.items.length||
    !Array.isArray(r.limitations)||!r.limitations.every(x=>typeof x==='string')||items.length!==body.items.length)return false;
 let available=0,occurrences=0,unknownDays=0,unknownBars=0;
 for(const [i,row] of r.rows.entries()){
  const req={...body.items[i],start:body.start,end:body.end},echo=row?.request,item=items[i];
  if(!echo||Object.keys(echo).length!==Object.keys(req).length||Object.entries(req).some(([k,v])=>echo[k]!==v)||
     item.strategy_id!==req.strategy_id||item.snapshot_hash!==req.snapshot_hash)return false;
  if(row.state==='unavailable'){
   if(row.receipt!==null||typeof row.reason!=='string'||row.case_condition_occurrences!==null||row.case_days_with_unknown_evidence!==null||row.unknown_bars_observed!==null)return false;
   continue;
  }
  const v=row.receipt,source=item.instrument==='MAPPED'?'dhan_intraday':(req.spot_source||'legacy_gb_spot');
  if(row.state!=='receipt_available'||row.reason!==null||!setupScanReceiptMatches(v,item,req.start,req.end,req.context_start||null,source)||req.context_start!==v.context_start)return false;
  const cases=v.days.flatMap(d=>d.cases),count=cases.reduce((a,c)=>a+c.matches,0),
    missing=cases.filter(c=>c.unknown_bars===null||c.unknown_bars>0).length,unknown=cases.reduce((a,c)=>a+(c.unknown_bars||0),0);
  if(row.case_condition_occurrences!==count||row.case_days_with_unknown_evidence!==missing||row.unknown_bars_observed!==unknown)return false;
  occurrences+=count;unknownDays+=missing;unknownBars+=unknown;available++;
 }
 return r.receipt_available_revisions===available&&r.unavailable_revisions===body.items.length-available&&
   r.case_condition_occurrences===occurrences&&r.case_days_with_unknown_evidence===unknownDays&&r.unknown_bars_observed===unknownBars;
}
$('setupBatchRun').onclick=async()=>{
 if(setupBatchBusy||$('workspace').hidden)return;
 const start=$('setupBatchStart').value,end=$('setupBatchEnd').value,selected=setupBatchRows.filter(x=>x.check.checked);
 if(!start||!end||start>end||!selected.length)return;
 const body={start,end,items:selected.map(x=>({strategy_id:x.item.strategy_id,snapshot_hash:x.item.snapshot_hash,
    ...(x.item.instrument==='MAPPED'?{}:{spot_source:x.source.value}),
    ...(!x.context.disabled&&x.context.value?{context_start:x.context.value}:{})}))};
 setupBatchInvalidate();const gen=epoch,request=setupBatchGeneration;setupBatchBusy=true;setupBatchControls();
 const valid=()=>gen===epoch&&request===setupBatchGeneration&&!$('workspace').hidden;
 $('setupBatchStatus').textContent='Checking each exact saved revision independently…';
 try{
  const r=await api('/api/workspace/scans/strategy-setup/batch',body);if(!valid())return;
  if(!setupBatchReceiptMatches(r,body,selected.map(x=>x.item)))throw Error('Invalid or changed saved revision batch receipt.');
  setupBatchReceipt=r;const host=$('setupBatchResults');host.replaceChildren(node('p','Batch receipt SHA-256 '+r.evidence_sha256));
  host.append(node('p',r.receipt_available_revisions+' of '+r.selected_revisions+' exact revision receipts · '+r.unavailable_revisions+' unavailable · '+r.case_condition_occurrences+' raw case occurrences · '+r.case_days_with_unknown_evidence+' case-days with unknown evidence'));
  for(const line of r.limitations)host.append(node('p',line));
  labTable(host,['Saved revision','Instrument','Source','Receipt state','Raw case occurrences','Case-days unknown','Exact receipt SHA-256'],
     r.rows.map((row,i)=>[selected[i].item.name+' · '+row.request.snapshot_hash,row.receipt?.instrument||selected[i].item.instrument,row.receipt?.source||row.request.spot_source||'Exact saved source',
        row.state==='unavailable'?row.reason:row.state,row.case_condition_occurrences,row.case_days_with_unknown_evidence,row.receipt?.evidence_sha256||'Unavailable']));
  for(const [i,row] of r.rows.entries())if(row.receipt){
   const detail=node('details','');detail.append(node('summary',selected[i].item.name+' · exact case/date evidence'));
   const cases=new Map(row.receipt.cases.map(c=>[c.case_index,c.name]));
   labTable(detail,['Day','Case','Condition state','Raw occurrences','Unknown bars','Input SHA-256'],
      row.receipt.days.flatMap(d=>d.cases.map(c=>[d.day,cases.get(c.case_index),c.state,c.matches,c.unknown_bars,d.observation_sha256])));
   host.append(detail);
  }
  $('setupBatchStatus').textContent='Batch condition evidence ready; full setup and execution eligibility remain unknown.';
 }catch(e){if(valid())$('setupBatchStatus').textContent=e.message;}
 finally{if(valid()){setupBatchBusy=false;setupBatchControls();}}
};
$('setupBatchExport').onclick=()=>{if(setupBatchReceipt&&!$('workspace').hidden)scanDownloadBlob('greenbull-saved-setup-batch.json',new Blob([JSON.stringify(setupBatchReceipt,null,2)],{type:'application/json'}));};

"""

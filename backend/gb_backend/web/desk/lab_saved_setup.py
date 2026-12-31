"""Manual Options Lab adapter for existing owner-scoped retained setup research."""
JS = r"""
const dockSavedSetupHash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const dockSavedSetupUUID=x=>typeof x==='string'&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(x);
const dockSavedSetupSame=(a,b)=>!!a&&!!b&&a.strategy_id===b.strategy_id&&a.snapshot_hash===b.snapshot_hash;
const dockSavedSetupIndices=['N50','BN','FIN','SEN'];
function dockSavedSetupCompletedRange(first,last){
 const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
  Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(Date.parse(x+'T00:00:00Z')).toISOString().slice(0,10)===x;
 if(!day(first)||!day(last)||first>last||Date.parse(last+'T00:00:00Z')-Date.parse(first+'T00:00:00Z')>=7*86400000)return false;
 const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(x=>[x.type,x.value]));
 return last<parts.year+'-'+parts.month+'-'+parts.day;
}
const DOCK_SETUP_ARCHIVES=['legacy_gb_spot','upstox_spot'];
function dockSavedSetupContextRange(first,last,context){
 if(!context)return true;
 const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(Date.parse(x+'T00:00:00Z')).toISOString().slice(0,10)===x;
 return day(context)&&context<=first&&Date.parse(last+'T00:00:00Z')-Date.parse(context+'T00:00:00Z')<30*86400000;
}
function dockSavedSetupReviewedItem(list,review,ref){
 const matches=Array.isArray(list?.items)?list.items.filter(x=>dockSavedSetupSame(x,ref)):[];
 if(matches.length!==1||!dockSavedSetupSame(review,ref)||review.normalized_only!==true||
    review.execution_eligible!==false||review.backtest_performed!==false||review.live_orders_enabled!==false||
    review.source!=='shared_builder_normalization'||!dockSavedSetupIndices.includes(review.instrument)||!['spot','prem'].includes(review.signal_chart)||
    matches[0].instrument!==review.instrument||!Number.isSafeInteger(review.timeframe)||review.timeframe<1||review.timeframe>75||375%review.timeframe||
    !Array.isArray(review.cases)||!review.cases.length||
    review.cases.some((c,i)=>!c||c.case_index!==i||typeof c.enabled!=='boolean'||typeof c.trigger!=='string'||
      !Number.isSafeInteger(c.entry_conditions)||c.entry_conditions<0||!Array.isArray(c.legs)))
  throw Error('This exact saved revision is not available for the retained index setup adapter.');
 const item=matches[0],secondary=item.secondary_index==null||item.secondary_index===''?null:item.secondary_index;
 if(secondary!==null&&(!dockSavedSetupIndices.includes(secondary)||secondary===item.instrument))
  throw Error('Unsupported saved secondary index scope');
 return {strategy_id:ref.strategy_id,snapshot_hash:ref.snapshot_hash,instrument:item.instrument,secondary_index:secondary};
}
function dockSavedSetupReceiptValid(r,item,review,first,last,source='legacy_gb_spot',context=null){
 // Shared existing Screener receipt validator; no separate quantity or signal math.
 if(!DOCK_SETUP_ARCHIVES.includes(source)||!dockSavedSetupContextRange(first,last,context)||
    (item.secondary_index!==null&&item.secondary_index!==undefined&&(source!=='legacy_gb_spot'||context))||
    !setupScanReceiptMatches(r,item,first,last,context,source)||r.source!==source||r.timeframe_minutes!==review.timeframe||
    (context&&r.scope!==(review.signal_chart==='prem'?'premium_retained_context_entry_conditions':'spot_retained_context_entry_conditions'))||
    r.cases.length!==review.cases.length||r.limitations.length>16||!r.limitations.every(x=>typeof x==='string'&&x.length<=512)||
    r.supported_sources.length>128||!r.supported_sources.every(x=>typeof x==='string'&&x.length<=80))return false;
 for(const [i,c] of r.cases.entries()){
  const expected=review.cases[i];
  if(typeof c.name!=='string'||c.name.length>100||c.enabled!==expected.enabled||c.trigger!==expected.trigger||
     !Array.isArray(c.entry_conditions)||c.entry_conditions.length>16||c.entry_conditions.some(x=>!x||typeof x.on!=='boolean')||
     c.entry_conditions.filter(x=>x.on).length!==expected.entry_conditions||!Array.isArray(c.legs)||c.legs.length!==expected.legs.length)return false;
 }
 for(const d of r.days)for(const c of d.cases){
  if(c.state.length>100||('contract_evidence' in c&&(!Array.isArray(c.contract_evidence)||c.contract_evidence.length>r.cases[c.case_index].legs.length||
     c.contract_evidence.some(x=>!x||typeof x.state!=='string'||x.state.length>100))))return false;
 }
 return true;
}
function dockSavedSetupRender(output,r){
 const names=new Map(r.cases.map(c=>[c.case_index,c.name]));
 output.replaceChildren(node('p',r.instrument+' · '+r.timeframe_minutes+' minute · '+r.source),
  node('p','Reported evidence SHA-256 '+r.evidence_sha256));
 if(r.secondary_source)output.append(node('p','Pinned secondary index '+r.secondary_source.instrument+' · paired input SHA-256 '+r.paired_input_sha256));
 for(const line of r.limitations)output.append(node('p',line));
 output.append(node('p','Supported retained sources: '+r.supported_sources.join(', ')));
 if(r.premium_contract)output.append(node('p','Retained premium price source '+r.price_source+' · '+r.premium_contract.expiry+' '+r.premium_contract.option_type+' '+r.premium_contract.strike+' · series '+r.premium_contract.series_id+' · associated spot archive only, no substitution.'));
 labTable(output,['Day','Case','Condition state','Observed matches','Unknown bars','Source observation SHA-256','Full setup'],
  r.days.flatMap(d=>d.cases.map(c=>[d.day,names.get(c.case_index),c.state.replaceAll('_',' '),c.matches,c.unknown_bars,d.observation_sha256,'Unknown'])));
 if(r.context_days){
  output.append(node('p','Retained context start '+r.context_start+' · actual seed '+(r.context_seed_day||'Unavailable')+' · archive SHA-256 '+r.context_archive_sha256));
  labTable(output,['Retained context day','Stored minutes','Context state','Reviewed calendar','Calendar evidence SHA-256','Observation SHA-256'],
    r.context_days.map(d=>[d.day,d.minute_count,d.state,d.calendar_status,d.calendar_evidence_sha256,d.observation_sha256]));
 }
 for(const d of r.days){
  if(d.secondary_evidence)output.append(node('p',d.day+' · secondary observation SHA-256 '+d.secondary_evidence.observation_sha256));
  for(const c of d.cases){
   if(c.eligibility&&c.eligibility.state!=='case_disabled')labTable(output,['Day','Case','Independent saved filters (not setup eligibility)','Exact filter evidence'],
    [[d.day,names.get(c.case_index),c.eligibility.known_filter_rejection?'Known filter rejection — condition occurrences remain':c.eligibility.state.replaceAll('_',' '),JSON.stringify(c.eligibility)]]);
   if(c.contract_evidence?.length)labTable(output,['Day','Case','Expiry','Side','Strike','Retained state','Stored minutes','Observation SHA-256'],
    c.contract_evidence.map(e=>[d.day,names.get(c.case_index),e.expiry,e.option_type,e.strike,e.state,e.observed_minutes,e.observation_sha256]));
   if(c.samples.length)labTable(output,['Closed IST','Case','Close','Observed operand evidence',...(r.premium_contract?['Exact retained premium close']:[])],
    c.samples.map(x=>[x.closed_at,names.get(c.case_index),x.close,JSON.stringify(x.conditions),...(r.premium_contract?[JSON.stringify(x.retained_contract_close||{})]:[])]));
  }
 }
}
function dockSavedSetup(host,p,selected){
 const src=selected.strategy,lab=dockCurrent(),mountedEpoch=epoch;
 if(!src){host.append(node('p','Choose an authorized saved strategy revision in the Options Lab master or explicit tool override. Unsaved drafts are not scanned.'));return;}
 const ref={strategy_id:src.strategy_id,snapshot_hash:src.snapshot_hash};
 if(!dockSavedSetupUUID(ref.strategy_id)||!dockSavedSetupHash(ref.snapshot_hash)){
  host.textContent='Saved strategy revision is unavailable.';return;
 }
 const scoped=()=>host.isConnected&&mountedEpoch===epoch&&dockCurrent()===lab&&lab?.kind==='options'&&lab.panels.includes(p)&&!p.collapsed&&
  dockSavedSetupSame(dockPanelContext(p,lab).strategy,ref);
 host.append(node('p','Saved revision '+ref.snapshot_hash+' · Exact retained index evidence (no fallback).'),
  node('p','Historical entry conditions only. Unsaved drafts, full setup eligibility, orders, Backtest, Paper and Live are not evaluated.'));
 const row=node('div','');row.className='dock-controls';
 const [a,from]=dockField('Saved setup from date','date',''),[b,through]=dockField('Saved setup through date','date','');
 const sourceLabel=node('label','Retained spot archive'),source=node('select','');
 source.setAttribute('aria-label','Saved setup retained spot archive');
 for(const [value,label] of [['legacy_gb_spot','Legacy GB spot archive'],['upstox_spot','Upstox retained spot archive']]){
  const option=node('option',label);option.value=value;source.append(option);
 }
 source.value='legacy_gb_spot';sourceLabel.append(source);
 const [contextLabel,context]=dockField('Retained context from (optional)','date','');
 context.setAttribute('aria-label','Saved setup context from date');
 from.setAttribute('aria-label','Saved setup from date');through.setAttribute('aria-label','Saved setup through date');
 const status=node('p','Choose one to seven completed IST calendar days; optional retained context is bounded to 30 calendar days.');status.setAttribute('role','status');const output=node('div','');
 let receipt=null,serial=0,busy=false;
 const save=dockButton('Export exact saved setup evidence',()=>{
  if(scoped()&&receipt&&receipt.start===from.value&&receipt.end===through.value&&receipt.source===source.value&&(receipt.context_start??'')===context.value)dockDownload('greenbull-docked-setup-evidence.json',JSON.stringify(receipt,null,2));
 });save.disabled=true;
 const run=dockButton('Check saved entry conditions',async()=>{
  if(!scoped()||busy)return;
  const first=from.value,last=through.value,archive=source.value,contextStart=context.value||null;
  if(!dockSavedSetupCompletedRange(first,last)||!DOCK_SETUP_ARCHIVES.includes(archive)||!dockSavedSetupContextRange(first,last,contextStart)){status.textContent='Choose a retained archive and one to seven completed IST days. Optional context must start at or before the first day and span at most 30 days through the end.';return;}
  const token=++serial,mutation=dockMutation;
  const valid=()=>scoped()&&token===serial&&mutation===dockMutation&&first===from.value&&last===through.value&&archive===source.value&&contextStart===(context.value||null);
  busy=true;run.disabled=true;receipt=null;save.disabled=true;output.replaceChildren();status.textContent='Verifying the exact saved revision…';
  try{
   // Exact secondary-index metadata comes from the existing owner's Library;
   // do not infer a second index from the returned result itself.
   const [list,review]=await Promise.all([api('/api/workspace/strategies'),api('/api/workspace/strategies/review',ref)]);
   if(!valid())return;
   const item=dockSavedSetupReviewedItem(list,review,ref);
   if(item.secondary_index&&(archive!=='legacy_gb_spot'||contextStart))throw Error('Pinned secondary index requires Legacy GB spot archive with no retained context.');
   status.textContent='Checking stored entry conditions (not a backtest)…';
   const r=await api('/api/workspace/scans/strategy-setup',{...ref,start:first,end:last,spot_source:archive,...(contextStart?{context_start:contextStart}:{})});
   if(!valid())return;
   if(!dockSavedSetupReceiptValid(r,item,review,first,last,archive,contextStart))throw Error('Invalid or changed setup research receipt.');
   dockSavedSetupRender(output,r);receipt=r;save.disabled=false;status.textContent='Historical condition evidence ready; full setup remains unknown.';
  }catch(e){if(valid()){receipt=null;save.disabled=true;output.replaceChildren();status.textContent=e.message;}}
  finally{if(scoped()&&token===serial){busy=false;run.disabled=false;}}
 });
 const invalidate=()=>{serial++;busy=false;run.disabled=false;receipt=null;save.disabled=true;output.replaceChildren();status.textContent='Date, archive or retained context changed; check the saved entry conditions again.';};
 from.onchange=from.oninput=through.onchange=through.oninput=source.onchange=source.oninput=context.onchange=context.oninput=invalidate;
 row.append(sourceLabel,a,b,contextLabel,run,save);host.append(row,status,output);
}
"""

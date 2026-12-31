"""Explicit dock adapter for the existing saved-strategy historical entry search."""
JS=r"""
function dockedSetupReceiptValid(r,ref,review,first,last){
 const hex=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
 if(!r||r.strategy_id!==ref.strategy_id||r.snapshot_hash!==ref.snapshot_hash||r.instrument!==review.instrument||
    r.start!==first||r.end!==last||r.source!=='legacy_gb_spot'||!['spot_entry_condition_only','saved_entry_condition_research','paired_index_entry_condition_research'].includes(r.scope)||
    r.execution_eligible!==false||r.live!==false||r.provider_verified!==false||r.calendar_verified!==false||r.contract_mapping_verified!==false||
    r.acquisition_cutoff_verified!==false||!hex(r.evidence_sha256)||!Array.isArray(r.days)||!Array.isArray(r.cases)||!Array.isArray(r.limitations))return false;
 if(r.option_archive&&(r.option_archive!=='upstox_option'||!hex(r.contract_dataset_sha256)))return false;
 if(r.scope==='paired_index_entry_condition_research'&&(!r.secondary_source||!hex(r.secondary_dataset_sha256)||!hex(r.paired_input_sha256)))return false;
 const cases=new Set(r.cases.map(c=>c.case_index));if(cases.size!==r.cases.length)return false;
 let previous='';
 for(const day of r.days){
  if(typeof day.day!=='string'||day.day<first||day.day>last||day.day<=previous||!hex(day.observation_sha256)||!Array.isArray(day.cases))return false;
  const seen=new Set();
  for(const c of day.cases){if(!cases.has(c.case_index)||seen.has(c.case_index)||c.full_setup_state!=='unknown_contract_and_execution_evidence'||!Array.isArray(c.samples))return false;seen.add(c.case_index);}
  previous=day.day;
 }
 return true;
}
function dockSavedSetup(host,p,selected){
 const src=selected.strategy;
 if(!src){host.append(node('p','Choose an authorized saved strategy revision in the Options Lab master or explicit tool override. Unsaved drafts are not scanned.'));return;}
 const ref={strategy_id:src.strategy_id,snapshot_hash:src.snapshot_hash};
 if(typeof ref.strategy_id!=='string'||! /^[a-f0-9]{64}$/.test(ref.snapshot_hash||'')){host.textContent='Saved strategy revision is unavailable.';return;}
 host.append(node('p','Saved revision '+ref.snapshot_hash+' · Legacy GB retained spot archive (exact, no fallback).'),node('p','Historical entry conditions only. Unsaved drafts, Paper and Live are not used.'));
 const row=node('div','');row.className='dock-controls';
 const from=node('input',''),through=node('input','');from.type=through.type='date';from.setAttribute('aria-label','Saved setup from date');through.setAttribute('aria-label','Saved setup through date');
 const a=node('label','From date'),b=node('label','Through date');a.append(from);b.append(through);
 const status=node('p','Choose one to seven completed calendar days.');status.setAttribute('role','status');const output=node('div','');
 let receipt=null,serial=0,busy=false;
 const save=dockButton('Export exact saved setup evidence',()=>{if(receipt&&host.isConnected)dockDownload('greenbull-docked-setup-evidence.json',JSON.stringify(receipt,null,2));});save.disabled=true;
 const run=dockButton('Check saved entry conditions',async()=>{
  if(!host.isConnected||busy||!from.value||!through.value||from.value>through.value){status.textContent='Choose a valid closed date range.';return;}
  const first=from.value,last=through.value,token=++serial,gen=epoch;busy=true;run.disabled=true;receipt=null;save.disabled=true;output.replaceChildren();status.textContent='Checking exact saved revision…';
  const valid=()=>host.isConnected&&gen===epoch&&token===serial;
  try{
   // Verify the exact authorized configuration before reading selected archive.
   const review=await api('/api/workspace/strategies/review',ref);if(!valid())return;
   if(!review||review.strategy_id!==ref.strategy_id||review.snapshot_hash!==ref.snapshot_hash||review.normalized_only!==true||review.execution_eligible!==false||
      !['N50','BN','FIN','SEN'].includes(review.instrument))throw Error('This exact saved revision is not supported by the retained index setup adapter.');
   status.textContent='Evaluating stored entry conditions (not a backtest)…';
   const r=await api('/api/workspace/scans/strategy-setup',{...ref,start:first,end:last});if(!valid())return;
   if(!dockedSetupReceiptValid(r,ref,review,first,last))throw Error('Invalid or changed setup research receipt.');
   receipt=r;save.disabled=false;status.textContent='Historical condition evidence ready; full setup remains unknown.';
   const names=new Map(r.cases.map(c=>[c.case_index,c.name]));
   output.append(node('p',r.instrument+' · '+r.timeframe_minutes+' minute · '+r.source),node('p','Evidence SHA-256 '+r.evidence_sha256));
   for(const line of r.limitations)output.append(node('p',line));
   labTable(output,['Day','Case','Condition state','Observed matches','Unknown bars','Source observations SHA-256','Full setup'],
    r.days.flatMap(d=>d.cases.map(c=>[d.day,names.get(c.case_index),c.state.replaceAll('_',' '),c.matches,c.unknown_bars,d.observation_sha256,'Unknown'])));
   for(const d of r.days)for(const c of d.cases){
    if(c.eligibility)output.append(node('p',d.day+' · independent saved filters · '+c.eligibility.state.replaceAll('_',' ')));
    if(c.contract_evidence?.length)labTable(output,['Day','Case','Exact retained contract evidence'],[[d.day,names.get(c.case_index),JSON.stringify(c.contract_evidence)]]);
    if(c.samples.length)labTable(output,['Closed IST','Case','Close','Condition operand evidence'],c.samples.map(x=>[x.closed_at,names.get(c.case_index),x.close,JSON.stringify(x.conditions)]));
   }
  }catch(e){if(valid())status.textContent=e.message;}
  finally{if(valid()){busy=false;run.disabled=false;}}
 });
 const invalidate=()=>{serial++;busy=false;run.disabled=false;receipt=null;save.disabled=true;output.replaceChildren();status.textContent='Date range changed; check the saved entry conditions again.';};
 from.onchange=through.onchange=invalidate;row.append(a,b,run,save);host.append(row,status,output);
}
"""

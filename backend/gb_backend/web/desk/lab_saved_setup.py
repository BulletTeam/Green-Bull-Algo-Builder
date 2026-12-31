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
function dockSavedSetupReviewedItem(list,review,ref){
 const matches=Array.isArray(list?.items)?list.items.filter(x=>dockSavedSetupSame(x,ref)):[];
 if(matches.length!==1||!dockSavedSetupSame(review,ref)||review.normalized_only!==true||
    review.execution_eligible!==false||review.backtest_performed!==false||review.live_orders_enabled!==false||
    review.source!=='shared_builder_normalization'||!dockSavedSetupIndices.includes(review.instrument)||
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
function dockSavedSetupReceiptValid(r,item,review,first,last){
 // Shared existing Screener receipt validator; no separate quantity or signal math.
 if(!setupScanReceiptMatches(r,item,first,last)||r.source!=='legacy_gb_spot'||r.timeframe_minutes!==review.timeframe||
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
 labTable(output,['Day','Case','Condition state','Observed matches','Unknown bars','Source observation SHA-256','Full setup'],
  r.days.flatMap(d=>d.cases.map(c=>[d.day,names.get(c.case_index),c.state.replaceAll('_',' '),c.matches,c.unknown_bars,d.observation_sha256,'Unknown'])));
 for(const d of r.days){
  if(d.secondary_evidence)output.append(node('p',d.day+' · secondary observation SHA-256 '+d.secondary_evidence.observation_sha256));
  for(const c of d.cases){
   if(c.contract_evidence?.length)labTable(output,['Day','Case','Expiry','Side','Strike','Retained state','Stored minutes','Observation SHA-256'],
    c.contract_evidence.map(e=>[d.day,names.get(c.case_index),e.expiry,e.option_type,e.strike,e.state,e.observed_minutes,e.observation_sha256]));
   if(c.samples.length)labTable(output,['Closed IST','Case','Close','Observed operand evidence'],
    c.samples.map(x=>[x.closed_at,names.get(c.case_index),x.close,JSON.stringify(x.conditions)]));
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
 from.setAttribute('aria-label','Saved setup from date');through.setAttribute('aria-label','Saved setup through date');
 const status=node('p','Choose one to seven completed IST calendar days.');status.setAttribute('role','status');const output=node('div','');
 let receipt=null,serial=0,busy=false;
 const save=dockButton('Export exact saved setup evidence',()=>{
  if(scoped()&&receipt&&receipt.start===from.value&&receipt.end===through.value)dockDownload('greenbull-docked-setup-evidence.json',JSON.stringify(receipt,null,2));
 });save.disabled=true;
 const run=dockButton('Check saved entry conditions',async()=>{
  if(!scoped()||busy)return;
  const first=from.value,last=through.value;
  if(!dockSavedSetupCompletedRange(first,last)){status.textContent='Choose one to seven completed IST calendar days.';return;}
  const token=++serial,mutation=dockMutation;
  const valid=()=>scoped()&&token===serial&&mutation===dockMutation&&first===from.value&&last===through.value;
  busy=true;run.disabled=true;receipt=null;save.disabled=true;output.replaceChildren();status.textContent='Verifying the exact saved revision…';
  try{
   // Exact secondary-index metadata comes from the existing owner's Library;
   // do not infer a second index from the returned result itself.
   const [list,review]=await Promise.all([api('/api/workspace/strategies'),api('/api/workspace/strategies/review',ref)]);
   if(!valid())return;
   const item=dockSavedSetupReviewedItem(list,review,ref);
   status.textContent='Checking stored entry conditions (not a backtest)…';
   const r=await api('/api/workspace/scans/strategy-setup',{...ref,start:first,end:last});
   if(!valid())return;
   if(!dockSavedSetupReceiptValid(r,item,review,first,last))throw Error('Invalid or changed setup research receipt.');
   dockSavedSetupRender(output,r);receipt=r;save.disabled=false;status.textContent='Historical condition evidence ready; full setup remains unknown.';
  }catch(e){if(valid()){receipt=null;save.disabled=true;output.replaceChildren();status.textContent=e.message;}}
  finally{if(scoped()&&token===serial){busy=false;run.disabled=false;}}
 });
 const invalidate=()=>{serial++;busy=false;run.disabled=false;receipt=null;save.disabled=true;output.replaceChildren();status.textContent='Date range changed; check the saved entry conditions again.';};
 from.onchange=from.oninput=through.onchange=through.oninput=invalidate;
 row.append(a,b,run,save);host.append(row,status,output);
}
"""

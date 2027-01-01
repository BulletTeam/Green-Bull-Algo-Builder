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
      !Number.isSafeInteger(c.entry_conditions)||c.entry_conditions<0||!Array.isArray(c.legs)||
      !Array.isArray(c.entry_research_conditions)||c.entry_research_conditions.length>16||
      c.entry_research_conditions.some(row=>!row||typeof row.on!=='boolean')||
      c.entry_research_conditions.filter(row=>row.on).length!==c.entry_conditions))
  throw Error('This exact saved revision is not available for the retained index setup adapter.');
 const item=matches[0],secondary=item.secondary_index==null||item.secondary_index===''?null:item.secondary_index;
 if(secondary!==null&&(!dockSavedSetupIndices.includes(secondary)||secondary===item.instrument))
  throw Error('Unsupported saved secondary index scope');
 return {strategy_id:ref.strategy_id,snapshot_hash:ref.snapshot_hash,instrument:item.instrument,secondary_index:secondary};
}

const dockSetupDecimal=value=>{
 if(typeof value!=='number'&&typeof value!=='string')return null;
 const text=String(value);
 if(!/^\d+(?:\.\d+)?$/.test(text)||text.length>40)return null;
 const [whole,fraction='']=text.split('.'),a=whole.replace(/^0+(?=\d)/,''),b=fraction.replace(/0+$/,'');
 return b?a+'.'+b:a;
};
const dockSetupDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(Date.parse(x+'T00:00:00Z')).toISOString().slice(0,10)===x;
function dockSetupSameLeg(actual,reviewed){
 const lots=dockSetupDecimal(actual?.lots);
 return !!actual&&!!reviewed&&lots!==null&&lots===dockSetupDecimal(reviewed.lots)&&
  ['action','option_type','role','expiry','strike_mode'].every(k=>typeof actual[k]==='string'&&actual[k]===reviewed[k]);
}
function dockSetupLegEvidence(r,d,c,definition,reviewed=null){
 // Only the session-local option snapshot contains ordered per-leg evidence.
 // A premium context has its own separate single-contract witness.
 const archived=r.option_archive==='upstox_option'&&!r.premium_contract;
 if(!Array.isArray(definition.legs)||!Array.isArray(c.samples))return null;
 const rows='contract_evidence' in c?c.contract_evidence:[];
 if(!Array.isArray(rows))return null;
 if(!archived||!definition.enabled)return rows.length===0?[]:null;
 if(rows.length!==definition.legs.length)return null;
 const states=['expired_before_day','exact_archived_contract_unavailable','complete_nominal_contract_session','missing_or_incomplete_contract_session'];
 for(const [i,row] of rows.entries()){
  const leg=definition.legs[i],expected=reviewed?.[i],fixed=leg?.expiry==='selected'&&leg?.strike_mode==='fixed';
  if(!row||!leg)return null;
  if(!fixed){
   if(row.state!=='exact_selected_expiry_and_fixed_strike_required'||['expiry','option_type','strike','sample_closes','series_id','observed_minutes','observation_sha256','source_key','metadata_digest'].some(k=>k in row))return null;
   continue;
  }
  const strike=dockSetupDecimal(row.strike);
  if(!states.includes(row.state)||row.option_type!==leg.option_type||!dockSetupDay(row.expiry)||strike===null||strike==='0'||
     expected&&(row.expiry!==expected.expiry_date||strike!==dockSetupDecimal(expected.strike?.fixed)))return null;
  if(row.state==='expired_before_day'||row.state==='exact_archived_contract_unavailable'){
   if((row.state==='expired_before_day')!==(row.expiry<d.day)||
      ['sample_closes','series_id','observed_minutes','observation_sha256','source_key','metadata_digest'].some(k=>k in row))return null;
   continue;
  }
  const complete=row.state==='complete_nominal_contract_session';
  if(row.expiry<d.day||!dockSavedSetupHash(row.series_id)||!dockSavedSetupHash(row.observation_sha256)||!dockSavedSetupHash(row.metadata_digest)||
     typeof row.source_key!=='string'||!row.source_key||!Number.isSafeInteger(row.observed_minutes)||row.observed_minutes<0||row.observed_minutes>375||
     complete!==(row.observed_minutes===375))return null;
  if(!complete){if('sample_closes' in row)return null;continue;}
  if('sample_closes' in row){
   if(!Array.isArray(row.sample_closes)||row.sample_closes.length!==c.samples.length||
      row.sample_closes.some((x,j)=>!x||x.closed_at!==c.samples[j].closed_at||typeof x.close!=='string'||dockSetupDecimal(x.close)===null||dockSetupDecimal(x.close)==='0'))return null;
  }else if(c.samples.length)return null;
 }
 return rows;
}
// The review and research receipt serialize the same normalized rule slots.
 // Compare the complete ordered definitions, including disabled slots and
 // explicit grouping/formula operands. Object property order is not a rule.
function dockSetupRuleEqual(a,b){
 if(a===b)return true;
 if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
 if(Array.isArray(a))return a.length===b.length&&a.every((x,i)=>dockSetupRuleEqual(x,b[i]));
 const keys=Object.keys(a);
 return keys.length===Object.keys(b).length&&keys.every(k=>Object.prototype.hasOwnProperty.call(b,k)&&dockSetupRuleEqual(a[k],b[k]));
}
function dockSavedSetupReceiptValid(r,item,review,first,last,source='legacy_gb_spot',context=null){
 // Shared existing Screener receipt validator; no separate quantity or signal math.
 if(!DOCK_SETUP_ARCHIVES.includes(source)||!dockSavedSetupContextRange(first,last,context)||
    (item.secondary_index!==null&&item.secondary_index!==undefined&&(source!=='legacy_gb_spot'||context))||
    !setupScanReceiptMatches(r,item,first,last,context,source)||r.source!==source||r.timeframe_minutes!==review.timeframe||
    (context&&r.scope!==(review.signal_chart==='prem'?'premium_retained_context_entry_conditions':'spot_retained_context_entry_conditions'))||
    r.cases.length!==review.cases.length||r.limitations.length>16||!r.limitations.every(x=>typeof x==='string'&&x.length<=512)||
    r.supported_sources.length>128||!r.supported_sources.every(x=>typeof x==='string'&&x.length<=80))return false;
 // An independently reviewed fixed selected leg requires a retained archive
 // for the session-local request; an omitted option snapshot is not a result.
 const expectedArchive=!context&&review.cases.some(c=>c.enabled&&c.legs.some(l=>l.expiry==='selected'&&l.strike_mode==='fixed'));
 if(expectedArchive!==(r.option_archive==='upstox_option'&&!r.premium_contract))return false;
 for(const [i,c] of r.cases.entries()){
  const expected=review.cases[i];
  if(typeof c.name!=='string'||c.name.length>100||c.enabled!==expected.enabled||c.trigger!==expected.trigger||
     !Array.isArray(c.entry_conditions)||c.entry_conditions.length>16||c.entry_conditions.some(x=>!x||typeof x.on!=='boolean')||
     c.entry_conditions.filter(x=>x.on).length!==expected.entry_conditions||
     !Array.isArray(expected.entry_research_conditions)||!dockSetupRuleEqual(c.entry_conditions,expected.entry_research_conditions)||!Array.isArray(c.legs)||c.legs.length!==expected.legs.length||
     c.legs.some((leg,j)=>!dockSetupSameLeg(leg,expected.legs[j])))return false;
 }
 for(const d of r.days)for(const c of d.cases){
  if(c.state.length>100||dockSetupLegEvidence(r,d,c,r.cases[c.case_index],review.cases[c.case_index].legs)===null||!dockSavedSetupCaseWitness(r,d.day,c.case_index))return false;
 }
 return true;
}
function dockSavedSetupCaseWitness(r,day,index){
 if(!r||!Array.isArray(r.days)||!Array.isArray(r.cases)||!Number.isSafeInteger(index)||index<0)return null;
 const definitions=r.cases.filter(x=>x.case_index===index),days=r.days.filter(x=>x.day===day);
 if(definitions.length!==1||days.length!==1)return null;
 const definition=definitions[0],d=days[0];
 if(!Array.isArray(d.cases)||typeof definition.name!=='string')return null;
 const matches=d.cases.filter(x=>x&&x.case_index===index);
 if(matches.length!==1||!dockSavedSetupHash(r.evidence_sha256)||!dockSavedSetupHash(d.observation_sha256))return null;
 const c=matches[0];
 if(!Array.isArray(c.samples)||!Number.isSafeInteger(c.matches)||c.matches<0||
    c.samples.length!==Math.min(c.matches,10)||c.samples_truncated!==(c.matches>10)||
    !Array.isArray(definition.entry_conditions)||definition.entry_conditions.length>16||definition.entry_conditions.some(x=>!x||typeof x.on!=='boolean')||!Array.isArray(definition.legs))return null;
 const enabled=definition.entry_conditions.map((slot,i)=>slot.on===true?i:null).filter(i=>i!==null);
 let previous='';
 for(const sample of c.samples){
  if(!sample||typeof sample.closed_at!=='string'||!sample.closed_at.startsWith(day+'T')||sample.closed_at<=previous||typeof sample.close!=='string'||
     !Array.isArray(sample.conditions)||sample.conditions.length>16)return null;
  const seen=new Set();
  for(const rule of sample.conditions){
   if(!rule||!Number.isSafeInteger(rule.slot_index)||!enabled.includes(rule.slot_index)||seen.has(rule.slot_index)||
      !['match','no_match','unknown'].includes(rule.state)||
      (rule.left!==null&&typeof rule.left!=='string')||(rule.right!==null&&typeof rule.right!=='string'))return null;
   seen.add(rule.slot_index);
  }
  if(definition.trigger==='time'?seen.size!==0:seen.size!==enabled.length)return null;
  previous=sample.closed_at;
 }
 const evidence=dockSetupLegEvidence(r,d,c,definition);
 if(evidence===null)return null;
 return {r,d,c,definition,evidence};
}
function dockSavedSetupInspect(host,witness){
 const {r,d,c,definition,evidence}=witness;
 host.replaceChildren(node('h4',d.day+' · '+definition.name),node('p','Exact receipt SHA-256 '+r.evidence_sha256+' · observation SHA-256 '+d.observation_sha256),
  node('p',c.state.replaceAll('_',' ')+' · '+c.matches+' observed condition occurrences · '+(c.unknown_bars??'Unknown')+' unknown bars · '+c.samples.length+' retained samples'+(c.samples_truncated?' (first 10 only; additional occurrences not included)':'')+'. Not trades or full setup eligibility.'));
 labTable(host,['Saved rule','Enabled','Join/group','Left expression','Left offset','Operator','Right expression','Right offset','Number/multiplier'],
   definition.entry_conditions.map((slot,i)=>[i+1,slot.on?'Yes':'No',slot.join+' ('+(slot.group_open??0)+' / '+(slot.group_close??0)+')',
   slot.left_formula?JSON.stringify(slot.left_formula):slot.l,slot.ls,slot.op,slot.right_formula?JSON.stringify(slot.right_formula):slot.r,slot.rs,(slot.num??'Unknown')+' / '+(slot.mul??'Unknown')]));
 if(!c.samples.length)host.append(node('p','No retained sample in this case/day. Read the reported state and unknown count; no full occurrence or setup classification.')); 
 else{
  labTable(host,['Closed IST','Close','Condition state'],c.samples.map(x=>[x.closed_at,x.close,x.condition_state]));
  const operands=c.samples.flatMap(x=>x.conditions.map(rule=>[x.closed_at,rule.slot_index+1,definition.entry_conditions[rule.slot_index].op,
    rule.left??'Unknown',['rising','falling'].includes(definition.entry_conditions[rule.slot_index].op)?'Not used':rule.right??'Unknown',rule.state]));
  if(operands.length)labTable(host,['Closed IST','Saved rule','Operator','Left observed','Right observed','Rule state'],operands);
 }
 labTable(host,['Saved leg','Action','Option side','Role','Expiry rule','Strike mode','Lots'],definition.legs.map((leg,i)=>[i+1,leg.action,leg.option_type,leg.role,leg.expiry,leg.strike_mode,leg.lots]));
 for(const [i,leg] of evidence.entries()){
  host.append(node('p','Retained leg '+(i+1)+' · '+leg.state.replaceAll('_',' ')+' · '+(leg.expiry??'Unresolved expiry')+' '+(leg.option_type??'Unresolved side')+' '+(leg.strike??'Unresolved strike')+' · observations '+(leg.observed_minutes??'Unknown')+' · SHA-256 '+(leg.observation_sha256??'Unavailable')));
  if(leg.sample_closes?.length)labTable(host,['Retained leg','Closed IST','Archived close','Series ID'],leg.sample_closes.map(x=>[i+1,x.closed_at,x.close,leg.series_id]));
 }
 if(r.premium_contract&&c.samples.length)labTable(host,['Closed IST','Exact retained premium close','Series ID'],c.samples.map(x=>[x.closed_at,x.retained_contract_close?.close,x.retained_contract_close?.series_id]));
 if(c.eligibility)labTable(host,['Independent saved filter state (not setup eligibility)','Retained filter evidence'],[[c.eligibility.state,JSON.stringify(c.eligibility)]]);
 host.append(node('p','Full setup, dynamic contract mapping, execution and any eligibility beyond these retained observations remain unknown.'));
}
function dockSavedSetupRender(output,r,isCurrent=()=>true){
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
 const detail=node('section',''),caseControls=node('div','');caseControls.className='dock-controls';
 caseControls.setAttribute('aria-label','Inspect exact retained day and saved case');
 output.append(node('h4','Inspect exact retained day and saved case'),caseControls,detail);
 for(const d of r.days)for(const c of d.cases){
  const button=dockButton(d.day+' · '+names.get(c.case_index),()=>{
   if(!isCurrent()||!output.isConnected)return;
   const witness=dockSavedSetupCaseWitness(r,d.day,c.case_index);
   if(!witness){detail.replaceChildren(node('p','Exact case/sample evidence unavailable.'));return;}
   dockSavedSetupInspect(detail,witness);
  });
  caseControls.append(button);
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
   dockSavedSetupRender(output,r,()=>valid()&&receipt===r);receipt=r;save.disabled=false;status.textContent='Historical condition evidence ready; full setup remains unknown.';
  }catch(e){if(valid()){receipt=null;save.disabled=true;output.replaceChildren();status.textContent=e.message;}}
  finally{if(scoped()&&token===serial){busy=false;run.disabled=false;}}
 });
 const invalidate=()=>{serial++;busy=false;run.disabled=false;receipt=null;save.disabled=true;output.replaceChildren();status.textContent='Date, archive or retained context changed; check the saved entry conditions again.';};
 from.onchange=from.oninput=through.onchange=through.oninput=source.onchange=source.oninput=context.onchange=context.oninput=invalidate;
 row.append(sourceLabel,a,b,contextLabel,run,save);host.append(row,status,output);
}
"""

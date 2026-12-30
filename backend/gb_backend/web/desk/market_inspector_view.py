"""Admin data inspector controls rendered on the existing Data Centre."""
HTML="""
<section id="marketInspector" aria-label="Smart Data Inspector">
<section id="marketScheduler" aria-label="Central data scheduler" hidden>
<h4>Central data scheduler</h4>
<p>Start or resume the existing host data scheduler. Pause preserves its progress. No trading order is sent.</p>
<p id="marketSchedulerStatus" role="status"></p>
<button id="marketSchedulerStart" type="button" disabled>Start synchronization</button>
<button id="marketSchedulerPause" type="button" disabled>Pause synchronization</button>
<button id="marketSchedulerResume" type="button" disabled>Resume synchronization</button>
<button id="marketSchedulerRefresh" type="button">Check scheduler state</button>
</section>

<h4>Stored data reconciliation</h4>
<p>Compare exact stored dates against reviewed exchange evidence. Unknown calendars and membership are not missing-data claims.</p>
<form id="marketInspectForm">
<div class="market-inspector-fields">
<label>Inspection first day<input id="marketInspectFirst" type="date" required></label>
<label>Inspection last day<input id="marketInspectLast" type="date" required></label>
<label>Exact NSE ISINs, comma separated<input id="marketInspectIsins" maxlength="224" placeholder="INE..."></label>
</div>
<fieldset><legend>Index minute archives</legend>
<label>Index source<select id="marketInspectIndexSource"><option value="legacy_gb_spot">Legacy archive (provider unknown)</option><option value="upstox_spot">Upstox acquired spot</option></select></label>
<label><input type="checkbox" value="N50" name="index">NIFTY 50</label>
<label><input type="checkbox" value="BN" name="index">BANK NIFTY</label>
<label><input type="checkbox" value="FIN" name="index">FIN NIFTY</label>
<label><input type="checkbox" value="SEN" name="index">SENSEX</label>
</fieldset>
<button type="submit">Inspect selected data</button>
</form>
<p id="marketInspectStatus" role="status"></p><div id="marketInspectResult"></div>
<h4>Corporate action archive</h4>
<p>Exact source symbol and series, not verified historical ISIN mapping. No adjustment factors inferred.</p>
<form id="marketActionForm">
<div class="market-inspector-fields">
<label>Archived symbol<input id="marketActionSymbol" maxlength="40" required></label>
<label>First ex-date<input id="marketActionFirst" type="date" required></label>
<label>Last ex-date<input id="marketActionLast" type="date" required></label>
</div><button type="submit">Search archived actions</button></form>
<p id="marketActionStatus" role="status"></p><div id="marketActionResult"></div>
<button id="marketActionNext" type="button" hidden>Next action page</button>
</section>
"""
CSS="""
#marketInspector{min-width:0;border-top:1px solid #64748b66;margin-top:12px;padding-top:8px}
.market-inspector-fields{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.market-inspector-fields label{display:flex;flex-direction:column;min-width:0}
.market-inspector-fields input{min-width:0;width:100%;box-sizing:border-box}
#marketInspector fieldset{display:flex;flex-wrap:wrap;gap:12px;margin:8px 0}
#marketInspector fieldset input{width:auto}
.market-inspector-table{max-height:25rem;overflow:auto}
.market-inspector-table table{width:100%;border-collapse:collapse;min-width:max-content;font-variant-numeric:tabular-nums}
.market-inspector-table th,.market-inspector-table td{padding:6px;border-bottom:1px solid #64748b44;text-align:left;vertical-align:top}
.market-inspector-table th{position:sticky;top:0;background:#142330;color:#e2e8f0}
.market-inspector-details{margin:8px 0;border-bottom:1px solid #64748b44;padding:6px}
.market-inspector-details summary{cursor:pointer}
.market-inspector-details pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.85em}
@media(max-width:700px){.market-inspector-fields{grid-template-columns:1fr}}
"""
JS=r"""
let marketInspectRevision=0,marketActionRevision=0,marketActionCursor=null,marketActionScope=null;
let schedulerRevision=0,schedulerBusy=false,schedulerStatus=null;
const schedulerButtons={start:'marketSchedulerStart',pause:'marketSchedulerPause',resume:'marketSchedulerResume'};
const schedulerStateText={idle:'Idle',active:'Scheduler lock is held',starting:'Start requested; awaiting the scheduler lock',
 paused:'Pause requested; the current job stops at a guarded checkpoint',unavailable:'Scheduler status unavailable'};
const schedulerResultText={start_requested:'Start requested',already_requested:'Scheduler already started or starting',
 resume_requested:'Resume requested',pause_requested:'Pause requested'};
const schedulerErrors={scheduler_busy:'Another scheduler control request is active',resume_required:'Use Resume to clear the pause',
 low_storage:'Not enough free storage for synchronization',legacy_scheduler_running:'The legacy updater already holds its lock',
 archive_paused:'The archive scheduler is separately paused',scheduler_start_unavailable:'Could not start the scheduler',
 scheduler_state_unavailable:'Host scheduler state unavailable',scheduler_audit_unavailable:'Scheduler audit storage unavailable; no request was applied',forbidden:'This requires an owner session'};
function drawSchedulerStatus(message){
 const ok=schedulerStatus&&Object.hasOwn(schedulerStateText,schedulerStatus.state);
 const controlAllowed=ok&&!schedulerStatus.legacy_running&&!(schedulerStatus.archive_enabled&&schedulerStatus.archive_paused);
 const active=ok&&(schedulerStatus.state==='active'||schedulerStatus.state==='starting');
 const enabled={start:controlAllowed&&schedulerStatus.state==='idle',
  pause:active,resume:controlAllowed&&schedulerStatus.state==='paused'};
 for(const [act,id] of Object.entries(schedulerButtons))$(id).disabled=schedulerBusy||!enabled[act];
 $('marketSchedulerRefresh').disabled=schedulerBusy;
 const label=ok?schedulerStateText[schedulerStatus.state]:'Scheduler status unavailable';
 const details=ok?(schedulerStatus.legacy_running?' · Legacy updater locks synchronization':'')+
  (schedulerStatus.archive_paused?' · Archive scheduler remains separately paused':''):'';
 $('marketSchedulerStatus').textContent=(message?message+' · ':'')+label+details+
  '. Status does not verify feed coverage. Resume takes effect on the scheduler’s next scan.';
}
function resetSchedulerControls(){
 schedulerRevision++;schedulerBusy=false;schedulerStatus=null;
 $('marketScheduler').hidden=true;
 drawSchedulerStatus('');
}
async function refreshSchedulerControls(action=null){
 if($('admin').hidden||schedulerBusy)return;
 if(action&&(!Object.hasOwn(schedulerButtons,action)||$(schedulerButtons[action]).disabled))return;
 if(action&&action!=='pause'&&!confirm('Request '+action+' for owner data synchronization? No trading action.'))return;
 const gen=epoch,revision=++schedulerRevision;
 const isCurrent=()=>gen===epoch&&revision===schedulerRevision&&!$('admin').hidden;
 schedulerBusy=true;
 $('marketScheduler').hidden=false;
 drawSchedulerStatus('Checking host scheduler');
 let message='';
 try{
  const path='/api/admin/data-center/scheduler';
  const result=action?await api(path,{action}):await api(path);
  if(!isCurrent())return;
  schedulerStatus=action?result.status:result;
  if(action){
   message=schedulerResultText[result.result]||'Request received';
   if(result.audit_state==='request_recorded_outcome_unavailable')message+='; audit outcome unavailable, check host status before retrying';
  }
 }catch(e){
  if(!isCurrent())return;
  if(!action)schedulerStatus=null;
  message=Object.hasOwn(schedulerErrors,e.message)?schedulerErrors[e.message]:'Scheduler request unavailable';
 }finally{
  if(isCurrent()){schedulerBusy=false;drawSchedulerStatus(message);}
 }
}
for(const [action,id] of Object.entries(schedulerButtons))$(id).onclick=()=>refreshSchedulerControls(action);
$('marketSchedulerRefresh').onclick=()=>refreshSchedulerControls();
function clearMarketInspector(){
 resetSchedulerControls();
 marketInspectRevision++;marketActionRevision++;marketActionCursor=null;marketActionScope=null;
 for(const id of ['marketInspectForm','marketActionForm']){$(id).reset();$(id).querySelector('button').disabled=false;}
 for(const id of ['marketInspectStatus','marketInspectResult','marketActionStatus','marketActionResult'])$(id).replaceChildren();
 $('marketActionNext').hidden=true;$('marketActionNext').disabled=false;
}
function marketTable(host,columns,rows){
 const wrap=node('div','');wrap.className='market-inspector-table';
 const table=node('table',''),head=node('thead',''),tr=node('tr','');
 for(const col of columns){const th=node('th',col);th.scope='col';tr.append(th);}
 head.append(tr);table.append(head);
 const body=node('tbody','');
 for(const row of rows){const line=node('tr','');for(const val of row)line.append(node('td',val===null||val===undefined?'Unavailable':String(val)));body.append(line);}
 table.append(body);wrap.append(table);host.append(wrap);
}
function marketOverview(host,r){
 if($('admin').hidden)return;
 const h=r.source_health;
 if(h){
  host.append(node('h4','Source scheduler health'),node('p',h.note),
   node('p','Journal '+h.journal_state+' · scheduler '+(h.paused?'Paused':'Not paused')+' · archive '+(h.archive_paused?'Paused':'Not paused')+
    ' · source free bytes '+(h.source_free_bytes??'Unavailable')+' · PostgreSQL free bytes '+(h.postgres_free_bytes??'Unavailable')));
  marketTable(host,['Source job','Configured','State','Last outcome','Last attempt'],h.jobs.map(j=>[j.job,j.configured,j.state,j.outcome,j.last_attempt_at]));
 }
 const recovery=h?.live_recovery;
 if(recovery){
  host.append(node('h4','Intraday gap recovery'),node('p','Recovery worker: '+recovery.state+' · configured '+recovery.configured));
  marketTable(host,['Last batch requested','Recovered','Pending','Last attempt (epoch)'],[[recovery.requested,recovery.recovered,recovery.pending,recovery.at]]);
 }
 const live=r.live_minute_coverage;
 if(live){
  host.append(node('h4','Canonical live minute storage — '+live.trade_day),node('p',live.note));
  marketTable(host,['Segment','Mapped instruments','Provider mappings'],live.mappings.map(x=>[x.segment,x.mapped_instruments,x.provider_mappings]));
  marketTable(host,['Segment','Observed instruments','Provider minutes','Sampled minutes','Latest minute','Latest recorded'],live.observations.map(x=>[x.segment,x.observed_instruments,x.provider_minutes,x.sampled_minutes,x.latest_minute,x.latest_commit]));
  marketTable(host,['Segment','Gap state','Minutes'],live.gaps.map(x=>[x.segment,x.state,x.minutes]));
  if(!live.mappings.length)host.append(node('p','No verified source mappings recorded for this session.'));
 }
 host.append(node('h4','Reviewed reference archives'));
 marketTable(host,['Archive','Batches','Imported row attempts','Latest import'],r.reference_batches.map(x=>[x.kind,x.batches,x.attempted_rows,x.last_import]));
 marketTable(host,['Segment','Status','Reviewed days','First','Last'],r.calendars.map(x=>[x.segment,x.status,x.days,x.first,x.last]));
 marketTable(host,['Latest recorded catalog status','Instruments'],r.latest_catalog_snapshots.map(x=>[x.active?'Active snapshot':'Inactive snapshot',x.instruments]));
 host.append(node('p','Action observations '+r.actions.observations+' · distinct events '+r.actions.distinct_events+' · reports '+r.actions.reports+' · latest acquisition '+(r.actions.latest_fetch??'Unavailable')));
 host.append(node('p','Reviewed local source evidence only. Imported row attempts may include repeated observations; not provider certification.'));
 host.append(node('h4','Recent archive synchronization receipts'));
 for(const x of r.sync_receipts){
  const d=node('details','');d.className='market-inspector-details';
  d.append(node('summary',x.dataset+' · '+x.state+' · '+x.observations+' observations'),
   node('p',x.started_at+' → '+x.finished_at),node('pre',JSON.stringify(x.scope,null,2)),
   node('p','Digest '+(x.source_digest??'Unavailable')+' · '+(x.error_code??'No recorded error')));
  host.append(d);
 }
 if(!r.sync_receipts.length)host.append(node('p','No central archive worker receipts recorded.'));
}
function marketRangeText(ranges){
 if(ranges===null||ranges===undefined)return 'Unavailable';
 const time=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
 return ranges.map(([a,b])=>time(a)+'–'+time(b)).join(', ')||'None';
}
function marketExport(host,name,r){
 if($('admin').hidden)return;
 const gen=epoch;
 const b=node('button','Export exact JSON evidence');b.type='button';
 b.onclick=()=>{
  if(gen!==epoch||$('admin').hidden||!b.isConnected||!host.contains(b))return;
  scanDownloadBlob(name,new Blob([JSON.stringify(r,null,2)],{type:'application/json'}));
 };
 host.append(node('p','Evidence SHA-256 '+r.evidence_sha256),b);
}
function marketInspectRender(host,r){
 if($('admin').hidden)return;
 host.append(node('p',r.method),node('p','Read at '+r.read_at+' · stored only'));
 for(const x of r.items){
  const details=node('details','');details.className='market-inspector-details';details.open=true;
  const i=x.identity;details.append(node('summary',x.kind==='equity'?(i.symbol??'Unknown symbol')+' · '+i.isin:i.instrument+' · '+i.source));
  if(x.state==='catalog_unavailable'){details.append(node('p','Exact stable catalog identity unavailable.'));host.append(details);continue;}
  marketTable(details,['State','Days'],Object.entries(x.counts));
  if(x.kind==='equity'){
   const catalog=x.instrument_catalog;
   if(catalog){
    details.append(node('h4','NSE instrument catalog'),node('p','Stable ID '+i.instrument_id+' · '+(catalog.state==='listed'?'Listed in latest accepted snapshot':catalog.state==='delisted'?'Delisted / absent in accepted snapshot':'Listing evidence unavailable')));
    details.append(node('p','Intervals use observed snapshot dates; absence is not an official exchange delisting notice.'));
    marketTable(details,['Symbol','Observed from','Observed until (exclusive)','Source digest'],catalog.symbol_history.map(h=>[h.symbol,h.valid_from,h.valid_to,h.source_digest]));
    marketTable(details,['Listing observed from','Absent from','Listing evidence','Absence evidence'],catalog.listing_intervals.map(h=>[h.listed_from,h.absent_from,h.evidence_digest_from,h.evidence_digest_to]));
    const m=catalog.exchange_metadata;
    if(m)marketTable(details,['Metadata observed','Series','Exchange listing date','Paid-up value','Market lot','Face value','Source digest'],[[m.observed_at,m.series,m.listing_date,m.paid_up_value,m.market_lot,m.face_value,m.source_digest]]);
   }
   details.append(node('p','Observed days '+x.observed_days+' · missing candidates '+x.missing_candidates+' · unknown-volume days '+x.unknown_volume_days));
   details.append(node('p','Retained daily acquisitions '+(x.retained_daily_acquisition_rows??'unknown')+' · dates with multiple revisions '+(x.multi_revision_days??'unknown')+'. Revisions are retained source acquisitions, not extra dates or duplicate keys.'));
   if(x.latest_acquisition){const a=x.latest_acquisition;details.append(node('p','Latest Yahoo acquisition: '+a.state+' · '+a.finished_at+' · '+a.observations+' observations · '+(a.error_code??'No recorded error')),node('p','Request '+JSON.stringify(a.request)));}
   marketTable(details,['Date','State','Gap type','Calendar','Catalog snapshot','Source OHLC basis','Open','High','Low','Close','Provider adjusted close','Volume','Retained acquisitions','First retained acquisition','Latest acquisition','Request window','Source digest','Repair outcome'],
    x.days.map(d=>[d.day,d.state,d.gap?.kind,d.calendar.status,d.membership?(d.membership.active?'Active':'Inactive'):null,d.observation?.price_basis,d.observation?.open,d.observation?.high,d.observation?.low,d.observation?.close,d.observation?.adjusted_close,d.observation?.volume,d.retained_revisions,d.observation?.first_observed_at,d.observation?.observed_at,d.observation?.acquisition_request?JSON.stringify(d.observation.acquisition_request.request_window):null,d.observation?.acquisition_request?.source_digest,d.repair_attempt?d.repair_attempt.state+' · '+d.repair_attempt.finished_at:null]));
   details.append(node('p','Provider adjusted close is a separate observed field; full adjusted OHLC is not inferred.'));
  }else{
   details.append(node('p','Observed minutes '+x.observed_minutes+' · missing candidates '+x.missing_candidate_minutes+' · unknown-volume minutes '+x.unknown_volume_minutes));
   marketTable(details,['Date','State','Gap type','Expected','Observed','Covered','Missing IST ranges','Extra IST ranges','Unknown volume','Zero volume','Repair outcome'],
    x.days.map(d=>[d.day,d.state,d.gap?.kind,d.expected_minutes,d.observed_minutes,d.covered_minutes,marketRangeText(d.missing_ranges),marketRangeText(d.unexpected_ranges),d.unknown_volume_minutes,d.zero_volume_minutes,d.repair_attempt?d.repair_attempt.state+' · '+d.repair_attempt.finished_at:null]));
  }
  const provenance=node('details','');provenance.append(node('summary','Day-level reference evidence'));
  marketTable(provenance,['Day','Reference source URL','Reviewed at','Source validity','Calendar digest','Membership digest'],
   x.days.map(d=>[d.day,d.calendar.source_url,d.calendar.source_review?.fetched_at,d.calendar.source_review?d.calendar.source_review.valid_from+' – '+d.calendar.source_review.valid_through:null,d.calendar.evidence_digest,d.membership?.evidence_digest]));details.append(provenance);
  provenance.append(node('p','Source validity is the circular scope, not proof that every date in the interval was reviewed or every candle is stored.'));
  host.append(details);
 }
 for(const line of r.limitations)host.append(node('p',line));
 marketExport(host,'greenbull-market-inspection.json',r);
}
$('marketInspectForm').oninput=()=>{marketInspectRevision++;$('marketInspectResult').replaceChildren();$('marketInspectStatus').textContent='Inputs changed; inspect again.';$('marketInspectForm').querySelector('button').disabled=false;};
$('marketInspectForm').onsubmit=async e=>{
 e.preventDefault();if($('admin').hidden)return;
 const gen=epoch,rev=++marketInspectRevision,button=$('marketInspectForm').querySelector('button');
 const isins=$('marketInspectIsins').value.split(',').map(s=>s.trim().toUpperCase()).filter(Boolean);
 const indices=[...$('marketInspectForm').querySelectorAll('input[name=index]:checked')].map(b=>b.value);
 const body={first:$('marketInspectFirst').value,last:$('marketInspectLast').value,isins,indices,index_source:$('marketInspectIndexSource').value};
 $('marketInspectResult').replaceChildren();$('marketInspectStatus').textContent='Reading bounded stored evidence…';button.disabled=true;
 try{
  const r=await api('/api/admin/data-center/inspect',body);
  if(gen!==epoch||rev!==marketInspectRevision||$('admin').hidden)return;
  if(r.live!==false||r.execution_eligible!==false)throw Error('Invalid inspection response');
  marketInspectRender($('marketInspectResult'),r);$('marketInspectStatus').textContent='Inspection loaded · no repair or trade action';
 }catch(err){if(gen===epoch&&rev===marketInspectRevision&&!$('admin').hidden)$('marketInspectStatus').textContent=err.message;}
 finally{if(gen===epoch&&rev===marketInspectRevision)button.disabled=false;}
};
function marketActionReset(){
 marketActionRevision++;marketActionCursor=null;marketActionScope=null;
 $('marketActionNext').hidden=true;$('marketActionNext').disabled=false;
 $('marketActionResult').replaceChildren();$('marketActionForm').querySelector('button').disabled=false;
}
$('marketActionForm').oninput=()=>{marketActionReset();$('marketActionStatus').textContent='Inputs changed; search again.';};
async function marketActionSearch(next=false){
 if($('admin').hidden)return;
 if(!next){marketActionReset();marketActionScope={symbol:$('marketActionSymbol').value.trim().toUpperCase(),first:$('marketActionFirst').value,last:$('marketActionLast').value};}
 if(!marketActionScope||next&&!marketActionCursor)return;
 const gen=epoch,rev=++marketActionRevision,body={...marketActionScope,after:next?marketActionCursor:null};
 const button=$('marketActionForm').querySelector('button');
 button.disabled=true;$('marketActionNext').disabled=true;$('marketActionStatus').textContent='Reading archived actions…';
 try{
  const r=await api('/api/admin/data-center/actions',body);
  if(gen!==epoch||rev!==marketActionRevision||$('admin').hidden)return;
  if(r.live!==false||r.execution_eligible!==false||r.symbol!==body.symbol||r.first!==body.first||r.last!==body.last||JSON.stringify(r.after)!==JSON.stringify(body.after))throw Error('Action scope mismatch');
  const host=$('marketActionResult');host.replaceChildren(node('p',r.method));
  for(const item of r.items){
   const d=node('details','');d.className='market-inspector-details';
   d.append(node('summary',item.symbol+' '+item.series+' · '+item.ex_day+' · '+item.purpose),
    node('p','Record day '+(item.record_day??'Unavailable')+' · '+item.categories.join(', ')),
    node('p','Source '+item.source_url+' · acquired '+item.observed_at),
    node('p','Report '+item.report_digest+' · event '+item.event_digest),node('pre',item.raw_payload));
   host.append(d);
  }
  if(!r.items.length)host.append(node('p','No archived actions in this page; coverage is not certified.'));
  marketExport(host,'greenbull-action-page.json',r);marketActionCursor=r.next;
  $('marketActionNext').hidden=!r.next;$('marketActionStatus').textContent='Read '+r.items.length+' archived observations';
 }catch(err){if(gen===epoch&&rev===marketActionRevision&&!$('admin').hidden)$('marketActionStatus').textContent=err.message;}
 finally{if(gen===epoch&&rev===marketActionRevision){button.disabled=false;$('marketActionNext').disabled=false;}}
}
$('marketActionForm').onsubmit=e=>{e.preventDefault();marketActionSearch();};
$('marketActionNext').onclick=()=>marketActionSearch(true);
"""

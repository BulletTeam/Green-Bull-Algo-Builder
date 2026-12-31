"""Provider archive inspector inside the existing owner Data Centre."""
HTML="""
<section id="derivativeArchive" aria-label="Derivative Archive Inspector">
<h4>Historical derivatives &amp; provider observations</h4>
<p>Archived provider series only. Rolling selectors and futures volume proxies are not listed contracts.</p>
<button type="button" id="derivativeRefresh">Refresh derivative archive coverage</button>
<div id="derivativeOverview" aria-live="polite"></div>
<form id="derivativeCatalogForm">
<div class="market-inspector-fields">
<label>Archive<select id="derivativeSource">
<option value="">All archives</option><option value="dhan">Dhan historical</option>
<option value="upstox_option">Upstox expired options</option>
<option value="upstox_future_proxy">Upstox future volume/OI proxy</option>
</select></label>
<label>Identity kind<select id="derivativeKind">
<option value="">All identities</option><option value="rolling_relative">Rolling relative</option>
<option value="provider_security">Provider security ID</option><option value="expired_option">Archived option key</option>
<option value="continuous_future_proxy">Continuous future proxy</option>
</select></label>
<label>Underlying<select id="derivativeUnderlying">
<option value="">All / unmapped</option><option>N50</option><option>BN</option><option>FIN</option><option>SEN</option>
</select></label>
<label>Instrument kind<select id="derivativeInstrument">
<option value="">All instruments</option><option>OPTIDX</option><option>OPTSTK</option><option>FUTIDX</option>
<option>FUTSTK</option><option>INDEX</option><option>EQUITY</option>
</select></label>
<label>Archived exact expiry<input type="date" id="derivativeExpiry"></label>
<label>Dhan security ID<input id="derivativeSecurity" inputmode="numeric" maxlength="20" placeholder="Exact provider ID"></label>
</div>
<button type="submit">Search derivative archive</button></form>
<p id="derivativeCatalogStatus" role="status"></p><div id="derivativeCatalogResult"></div>
<button type="button" id="derivativeCatalogNext" hidden>Next derivative series page</button>
<div id="derivativeSelected" hidden>
<h4>Selected provider identity</h4><div id="derivativeIdentity"></div>
<form id="derivativeReadForm">
<div class="market-inspector-fields">
<label>Archive first day<input id="derivativeFirst" type="date" required></label>
<label>Archive last day<input id="derivativeLast" type="date" required></label>
<label>Source acquisition cutoff (Dhan only)<input id="derivativeAsOf" maxlength="32" placeholder="2026-11-26T18:00:00+05:30"></label>
</div>
<p>Up to seven completed days. Acquisition cutoffs do not certify a historical central database snapshot.</p>
<button type="submit">Inspect derivative observations</button>
</form>
<p id="derivativeReadStatus" role="status"></p>
<div id="derivativeSummary"></div><div id="derivativeBars"></div>
<button type="button" id="derivativeBarsNext" hidden>Next derivative bar page</button>
<h5>Original import receipt</h5><div id="derivativeReceipt"></div>
</div>
</section>
"""
CSS="""
#derivativeArchive{min-width:0;border-top:1px solid #64748b66;margin-top:12px;padding-top:8px}
#derivativeArchive select{min-width:0;width:100%;box-sizing:border-box}
#derivativeArchive .market-inspector-table td{max-width:360px;overflow-wrap:anywhere}
#derivativeArchive .market-inspector-table td button{white-space:normal;text-align:left}
#derivativeArchive .derivative-identity{overflow-wrap:anywhere}
#derivativeArchive .derivative-series-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:5px 0}
#derivativeArchive .derivative-series-row button{flex:1 1 180px}
#derivativeArchive .derivative-archive-help{color:var(--muted,#a6b9aa);font-size:.85rem}
"""
JS=r"""
const DERIVATIVE_API='/api/admin/data-center/derivatives';
let derivativeOverviewRev=0,derivativeCatalogRev=0,derivativeReadRev=0,derivativeReceiptRev=0;
let derivativeCatalogScope=null,derivativeCatalogCursor=null,derivativeSelection=null,derivativeReadScope=null,derivativeBarCursor=null;
function derivativeResetRead(){
 derivativeReadRev++;derivativeReceiptRev++;derivativeReadScope=null;derivativeBarCursor=null;
 for(const id of ['derivativeReadStatus','derivativeSummary','derivativeBars','derivativeReceipt'])$(id).replaceChildren();
 $('derivativeBarsNext').hidden=true;$('derivativeBarsNext').disabled=false;$('derivativeReadForm').querySelector('button').disabled=false;
}
function derivativeResetSelection(){
 derivativeResetRead();derivativeSelection=null;$('derivativeSelected').hidden=true;$('derivativeIdentity').replaceChildren();$('derivativeReadForm').reset();
}
function derivativeResetCatalog(){
 derivativeCatalogRev++;derivativeCatalogScope=null;derivativeCatalogCursor=null;
 $('derivativeCatalogResult').replaceChildren();$('derivativeCatalogNext').hidden=true;$('derivativeCatalogNext').disabled=false;
 $('derivativeCatalogForm').querySelector('button').disabled=false;derivativeResetSelection();
}
function clearDerivativeArchive(){
 derivativeOverviewRev++;derivativeResetCatalog();
 $('derivativeCatalogForm').reset();$('derivativeCatalogStatus').replaceChildren();
 $('derivativeOverview').replaceChildren();$('derivativeRefresh').disabled=false;
}
function derivativeTime(ts){
 if(ts===null||ts===undefined)return null;
 return new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit',
  hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(new Date(ts*1000))+' IST';
}
function derivativeDate(ts){
 if(ts===null||ts===undefined)return '';
 const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(ts*1000));
 const by=Object.fromEntries(parts.map(p=>[p.type,p.value]));return by.year+'-'+by.month+'-'+by.day;
}
function derivativeLabel(i){
 if(i.identity_kind==='expired_option')return i.underlying+' '+i.expiry+' '+i.strike+' '+i.option_type;
 if(i.identity_kind==='continuous_future_proxy')return i.underlying+' nearest-month volume/OI proxy';
 if(i.identity_kind==='rolling_relative')return i.instrument_kind+' '+i.metadata.security_id+' '+i.metadata.spec.expiryFlag+' '+i.metadata.spec.strike+' '+i.option_type;
 return i.instrument_kind+' '+i.segment+' security '+i.metadata.security_id;
}
function derivativeScopeMatches(a,b){
 return a&&b&&Object.keys(b).every(k=>a[k]===b[k]);
}
function derivativeReadMatches(r,scope){
 return r.scope.series_id===scope.series_id&&r.scope.first===scope.first&&r.scope.last===scope.last&&
   (scope.as_of===null?r.scope.as_of===null:new Date(r.scope.as_of).getTime()===new Date(scope.as_of).getTime());
}
function derivativeSafe(r){
 if(r.live!==false||r.execution_eligible!==false)throw Error('Unexpected archive authority');
}
async function derivativeOverview(){
 if($('admin').hidden)return;
 const gen=epoch,rev=++derivativeOverviewRev,host=$('derivativeOverview'),button=$('derivativeRefresh');
 button.disabled=true;host.textContent='Reading archive summaries…';
 try{
  const r=await api(DERIVATIVE_API);
  if(gen!==epoch||rev!==derivativeOverviewRev||$('admin').hidden)return;
  derivativeSafe(r);host.replaceChildren(node('p',r.note));
  marketTable(host,['Archive','Identity','Instrument','Interval minutes','Series'],r.series.map(x=>[x.archive,x.identity_kind,x.instrument_kind,x.interval_minutes,x.series]));
  marketTable(host,['Archive','Batches','Row attempts','Requested first','Requested last','Latest import'],
   r.batches.map(x=>[x.archive,x.batches,x.row_attempts,x.first_requested,x.last_requested,x.latest_import]));
  const d=node('details','');d.className='market-inspector-details';d.append(node('summary','Recent archive import batches'));
  marketTable(d,['Archive','Series','First','Last','Rows','Digest'],
   r.recent.map(x=>[x.archive,x.series_id,x.first_day,x.last_day,x.observation_count,x.digest]));
  host.append(d);
 }catch(e){if(gen===epoch&&rev===derivativeOverviewRev&&!$('admin').hidden)host.textContent=e.message;}
 finally{if(gen===epoch&&rev===derivativeOverviewRev)button.disabled=false;}
}
$('derivativeRefresh').onclick=derivativeOverview;
$('derivativeCatalogForm').oninput=()=>{
 derivativeResetCatalog();$('derivativeCatalogStatus').textContent='Filters changed; search again.';
};
function derivativeSelect(item){
 derivativeResetRead();derivativeSelection=item;
 $('derivativeSelected').hidden=false;
 const i=item.identity,host=$('derivativeIdentity');host.className='derivative-identity';
 host.replaceChildren(node('strong',derivativeLabel(i)),node('p',i.archive+' · '+i.identity_kind+' · '+i.segment+' · interval '+i.interval_minutes+' · '+i.series_id),
  node('p','First stored timestamp '+(derivativeTime(item.first_ts)??'Unavailable')+' · last '+(derivativeTime(item.last_ts)??'Unavailable')));
 marketTable(host,['Provider key','Archived expiry','Strike','Type','Archived lot','Verified exchange contract'],
  [[i.source_key,i.expiry,i.strike,i.option_type,i.lot_size,'No']]);
 const metadata=node('details','');metadata.append(node('summary','Retained provider metadata'),node('pre',JSON.stringify(i.metadata,null,2)));
 host.append(metadata,node('p',i.identity_kind==='rolling_relative'?'Relative expiry/strike selectors change through time; not a fixed contract.':
  i.identity_kind==='continuous_future_proxy'?'Only retained volume/OI; exact expiry and OHLC are not available.':
  'Archive identity retained, independent current exchange verification unavailable.'));
 $('derivativeFirst').value=derivativeDate(item.last_ts);$('derivativeLast').value=derivativeDate(item.last_ts);
 $('derivativeAsOf').value='';$('derivativeAsOf').disabled=i.archive!=='dhan';
}
async function derivativeSearch(next=false){
 if($('admin').hidden)return;
 if(!next){
  derivativeResetCatalog();
  const val=id=>$(id).value.trim()||null;
  derivativeCatalogScope={archive:val('derivativeSource'),identity_kind:val('derivativeKind'),underlying:val('derivativeUnderlying'),
   instrument_kind:val('derivativeInstrument'),expiry:val('derivativeExpiry'),security_id:val('derivativeSecurity')};
 }
 if(!derivativeCatalogScope||next&&!derivativeCatalogCursor)return;
 const scope={...derivativeCatalogScope,after:next?derivativeCatalogCursor:null},gen=epoch,rev=++derivativeCatalogRev;
 const button=$('derivativeCatalogForm').querySelector('button'),host=$('derivativeCatalogResult');
 button.disabled=true;$('derivativeCatalogNext').disabled=true;$('derivativeCatalogStatus').textContent='Reading archived identities…';
 try{
  const r=await api(DERIVATIVE_API+'/catalog',scope);
  if(gen!==epoch||rev!==derivativeCatalogRev||$('admin').hidden)return;
  derivativeSafe(r);if(!derivativeScopeMatches(r.scope,scope))throw Error('Catalog scope changed');
  host.replaceChildren(node('p',r.note));
  for(const item of r.items){
   const i=item.identity,row=node('div','');row.className='derivative-series-row';
   const b=node('button','Inspect '+derivativeLabel(i));b.type='button';b.onclick=()=>derivativeSelect(item);
   row.append(b,node('span',i.archive+' · '+i.identity_kind+' · '+(derivativeDate(item.last_ts)||'No observations')));
   host.append(row);
  }
  if(!r.items.length)host.append(node('p','No imported identities in this page.'));
  marketExport(host,'greenbull-derivative-catalog.json',r);
  derivativeCatalogCursor=r.next;$('derivativeCatalogNext').hidden=!r.next;
  $('derivativeCatalogStatus').textContent=r.items.length+' stored identities';
 }catch(e){if(gen===epoch&&rev===derivativeCatalogRev&&!$('admin').hidden)$('derivativeCatalogStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===derivativeCatalogRev){button.disabled=false;$('derivativeCatalogNext').disabled=false;}}
}
$('derivativeCatalogForm').onsubmit=e=>{e.preventDefault();derivativeSearch();};
$('derivativeCatalogNext').onclick=()=>derivativeSearch(true);
$('derivativeReadForm').oninput=()=>{derivativeResetRead();$('derivativeReadStatus').textContent='Date or cutoff changed; inspect again.';};
function derivativeRevisionRows(r){
 const header=['Day','Retained rows','Distinct timestamps','Additional revision keys','Duplicate exact keys','Unknown acquisition rows','First acquired','Latest acquired','State'];
 const rows=r.retained_revisions?.days;
 if(!Array.isArray(rows))return [header];
 return [header,...rows.map(d=>[d.day,d.retained_rows,d.distinct_timestamps,d.additional_revision_keys,d.duplicate_exact_keys,d.unknown_acquisition_rows,d.first_acquired_at,d.latest_acquired_at,d.state])];
}
function derivativeSummaryWorkbook(r){
 const q=r.quality,i=r.identity;
 const summary=[['Field','Value'],['Series',i.series_id],['Archive',i.archive],['Identity',i.identity_kind],
  ['Provider key',i.source_key],['First',r.scope.first],['Last',r.scope.last],['Acquisition cutoff',r.scope.as_of],
  ['Evidence SHA-256',r.evidence_sha256],['Execution eligible',r.execution_eligible],...r.limitations.map(x=>['Limitation',x]),...(r.retained_revisions?[['Retained revisions',r.retained_revisions.note]]:[])];
 const prices=[['Day','Observations','Open','High','Low','Close','Observed strike values','IV raw min','IV raw max','Spot min','Spot max']];
 const quantities=[['Day','Known volume observations','Unknown volume','Ambiguous volume zeros','Known volume sum','All-observed volume sum','Known OI observations','Unknown OI','Ambiguous OI zeros','First OI','Last OI']];
 const changes=[['Day','State','Pairs','Missing pairs','Increases','Decreases','Unchanged','Net change units']];
 const events=[['Day','From timestamp','To timestamp','OI before','OI after','Delta']];
 const grids=[['Day','State','Expected minutes','Observed grid minutes','Missing nominal ranges','Extra ranges','Calendar digest']];
 for(const d of q.days){
  prices.push([d.day,d.observations,d.prices.open,d.prices.high,d.prices.low,d.prices.close,d.observed_strikes.join(', '),d.iv_raw_min,d.iv_raw_max,d.spot_min,d.spot_max]);
  quantities.push([d.day,d.volume.known_observations,d.volume.unknown_observations,d.volume.ambiguous_zero_observations,d.volume.observed_known_sum,d.volume.all_observed_sum,d.oi.known_observations,d.oi.unknown_observations,d.oi.ambiguous_zero_observations,d.oi.first_observation,d.oi.last_observation]);
  changes.push([d.day,d.oi_changes.state,d.oi_changes.pairs,d.oi_changes.missing_pairs,d.oi_changes.increases,d.oi_changes.decreases,d.oi_changes.unchanged,d.oi_changes.net_change_units]);
  for(const e of d.oi_changes.events)events.push([d.day,e.from_ts,e.to_ts,e.before,e.after,e.delta]);
  grids.push([d.day,d.grid.state,d.grid.expected_minutes,d.grid.observed_grid_minutes,marketRangeText(d.grid.missing_ranges),marketRangeText(d.grid.extra_ranges),d.grid.calendar?.evidence_digest]);
 }
 const jobs=[['First','End exclusive','Status','Attempts','Reported rows','Snapshot digest','Imported at'],
  ...r.jobs.items.map(x=>[x.first_day,x.end_exclusive,x.status,x.attempts,x.reported_rows,x.snapshot_digest,x.imported_at])];
 return scanWorkbook([{name:'Provenance',rows:summary},{name:'Observed prices',rows:prices},{name:'Volume and OI',rows:quantities},
  {name:'OI changes',rows:changes},{name:'OI pair evidence',rows:events},{name:'Nominal grid',rows:grids},{name:'Source jobs',rows:jobs},
  ...(r.retained_revisions?[{name:'Retained revisions',rows:derivativeRevisionRows(r)}]:[])]);
}
function derivativeExportWorkbook(host,label,name,build){
 const b=node('button',label);b.type='button';b.onclick=()=>scanDownloadBlob(name,build());host.append(b);
}
function derivativeSummaryRender(host,r){
 const q=r.quality;host.replaceChildren(node('h4','Stored observation quality'),node('p',q.note),
  node('p',q.observations+' observations · '+q.observed_days+' observed days · '+q.known_oi_observations+' known OI observations · '+q.same_source_oi_pairs+' comparable OI pairs'));
 if(r.retained_revisions){
  const [headers,...rows]=derivativeRevisionRows(r);
  host.append(node('h5','Retained source revisions by date'),node('p',r.retained_revisions.note));
  marketTable(host,headers,rows);
 }
 const contract=r.future_contract_evidence;
 if(contract&&contract.state!=='not_applicable'){
  host.append(node('h5','Observed futures contract master'),node('p',contract.note||contract.state));
  marketTable(host,['Security ID','Underlying ID','Symbol','Expiry','Observed lot','Acquired at','Master SHA-256'],
   contract.items.map(x=>{const e=x.evidence;return [e.security_id,e.underlying_security_id,e.symbol,e.expiry,e.lot_size,e.source.observed_at,e.source.sha256];}));
 }
 marketTable(host,['Day','Observations','Observed open','High','Low','Close','Raw IV min/max','Observed strike values'],
  q.days.map(d=>[d.day,d.observations,d.prices.open,d.prices.high,d.prices.low,d.prices.close,[d.iv_raw_min,d.iv_raw_max].filter(x=>x!==null).join(' / ')||null,d.observed_strikes.join(', ')||null]));
 marketTable(host,['Day','Known volume sum','All-observed volume sum','Unknown volume','Ambiguous volume zeros','First OI','Last OI','Unknown OI','Ambiguous OI zeros'],
  q.days.map(d=>[d.day,d.volume.observed_known_sum,d.volume.all_observed_sum,d.volume.unknown_observations,d.volume.ambiguous_zero_observations,d.oi.first_observation,d.oi.last_observation,d.oi.unknown_observations,d.oi.ambiguous_zero_observations]));
 marketTable(host,['Day','OI comparison state','Pairs','Missing pairs','Increase','Decrease','Unchanged','Net OI change'],
  q.days.map(d=>[d.day,d.oi_changes.state,d.oi_changes.pairs,d.oi_changes.missing_pairs,d.oi_changes.increases,d.oi_changes.decreases,d.oi_changes.unchanged,d.oi_changes.net_change_units]));
 marketTable(host,['Day','Nominal grid state','Expected minutes','Observed grid minutes','Missing nominal ranges','Extra ranges'],
  q.days.map(d=>[d.day,d.grid.state,d.grid.expected_minutes,d.grid.observed_grid_minutes,marketRangeText(d.grid.missing_ranges),marketRangeText(d.grid.extra_ranges)]));
 for(const d of q.days){
  if(!d.oi_changes.events.length)continue;
  const detail=node('details','');detail.append(node('summary',d.day+' · '+d.oi_changes.events.length+' observed OI changes'));
  // Build large evidence tables only on demand. Full events remain in the export.
  detail.addEventListener('toggle',()=>{
   if(!detail.open||detail.dataset.loaded)return;
   detail.dataset.loaded='1';
   marketTable(detail,['From IST','To IST','Before','After','Delta'],d.oi_changes.events.slice(0,200).map(x=>[derivativeTime(x.from_ts),derivativeTime(x.to_ts),x.before,x.after,x.delta]));
   if(d.oi_changes.events.length>200)detail.append(node('p','First 200 pairs displayed. Export the full pair evidence.'));
  });
  host.append(detail);
 }
 const jobs=node('details','');jobs.append(node('summary','Dhan fetch-window evidence · '+r.jobs.state));
 marketTable(jobs,['First','End exclusive','Status','Attempts','Reported rows','Imported at'],
  r.jobs.items.map(x=>[x.first_day,x.end_exclusive,x.status,x.attempts,x.reported_rows,x.imported_at]));
 if(r.jobs.truncated)jobs.append(node('p','Job evidence is capped at 100 source windows.'));
 host.append(jobs);
 for(const line of r.limitations)host.append(node('p',line));
 marketExport(host,'greenbull-derivative-summary.json',r);
 derivativeExportWorkbook(host,'Export derivative summary Excel','greenbull-derivative-summary.xlsx',()=>derivativeSummaryWorkbook(r));
}
// An OI change is comparable only across adjacent same-session bars of
// this selected archive series. Do not interpolate across absent rows.
function derivativeOiTimeflow(r){
 const minutes=r?.identity?.interval_minutes,items=r?.items;
 if(!Array.isArray(items)||items.length>500)return [];
 const span=Number.isSafeInteger(minutes)&&minutes>0&&minutes<=1440?minutes*60:null;
 const read=x=>{
  if(x?.oi_zero_ambiguous===true)return [null,'legacy_zero_ambiguous'];
  if(x?.oi===null||x?.oi===undefined)return [null,'oi_missing'];
  const raw=typeof x.oi==='string'?x.oi:Number.isSafeInteger(x.oi)?String(x.oi):'';
  if(!/^\d{1,19}$/.test(raw)||BigInt(raw)>9223372036854775807n)return [null,'oi_invalid'];
  return [BigInt(raw),'observed'];
 };
 let previous=null;
 return items.map(x=>{
  const [value,kind]=read(x),ts=x?.ts,day=x?.trade_day;
  const clock=Number.isSafeInteger(ts)&&ts>0&&typeof day==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(day);
  let delta=null,status=kind;
  if(value!==null){
   if(!span||!clock)status='timing_unavailable';
   else if(!previous)status='page_start';
   else if(previous.value===null)status='prior_oi_missing';
   else if(previous.day!==day)status='new_session';
   else if(ts-previous.ts!==span)status='gap_or_revision';
   else {delta=(value-previous.value).toString();status='change_observed';}
  }
  previous=clock?{ts,day,value}:null;
  return {ts,trade_day:day,oi:value?.toString()??null,delta,status};
 });
}
function derivativeOiPlot(host,flow){
 const valid=flow.filter(x=>x.oi!==null);
 if(valid.length<2){host.append(node('p','Not enough verified OI observations to plot.'));return;}
 const lo=valid.reduce((v,x)=>BigInt(x.oi)<v?BigInt(x.oi):v,BigInt(valid[0].oi));
 const hi=valid.reduce((v,x)=>BigInt(x.oi)>v?BigInt(x.oi):v,lo),range=hi-lo||1n;
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 480 112');svg.setAttribute('role','img');
 svg.setAttribute('aria-label','Observed open interest. Gaps break the line. Exact values are in the table.');
 svg.style.cssText='width:100%;max-width:540px;display:block';
 let path='';
 for(const [i,x] of flow.entries()){
  if(x.oi===null)continue;
  const px=(8+i*464/Math.max(1,flow.length-1)).toFixed(2);
  const py=(96-Number((BigInt(x.oi)-lo)*84000n/range)/1000).toFixed(2);
  path+=(x.status==='change_observed'?'L':'M')+px+' '+py+' ';
  const dot=document.createElementNS(svg.namespaceURI,'circle');
  dot.setAttribute('cx',px);dot.setAttribute('cy',py);dot.setAttribute('r','2');dot.setAttribute('fill','#7eddb2');
  svg.append(dot);
 }
 const line=document.createElementNS(svg.namespaceURI,'path');
 line.setAttribute('d',path);line.setAttribute('fill','none');line.setAttribute('stroke','#7eddb2');
 svg.prepend(line);host.append(svg);
}
function derivativeBarsWorkbook(r){
 const fields=['ts','trade_day','observed_at','revision_epoch','open','high','low','close','volume','oi','iv','observed_strike','spot','volume_zero_ambiguous','oi_zero_ambiguous','batch_digest'];
 return scanWorkbook([{name:'Provenance',rows:[['Field','Value'],['Series',r.identity.series_id],['First',r.scope.first],['Last',r.scope.last],
  ['After',r.scope.after],['Next',r.next],['Cutoff',r.scope.as_of],['Evidence SHA-256',r.evidence_sha256],['Limitation',r.note]]},
  {name:'Stored bars',rows:[fields,...r.items.map(x=>fields.map(k=>x[k]))]},
 {name:'OI timeflow',rows:[['Timestamp IST','Trade day','Exact OI','Adjacent OI change','Evidence state'],
  ...derivativeOiTimeflow(r).map(x=>[derivativeTime(x.ts),x.trade_day,x.oi,x.delta,x.status])]}]);
}
async function derivativeReceipt(digest){
 if(!derivativeSelection||$('admin').hidden)return;
 const gen=epoch,rev=++derivativeReceiptRev,host=$('derivativeReceipt'),selected=derivativeSelection.identity.series_id;
 host.textContent='Reading original import receipt…';
 try{
  const r=await api(DERIVATIVE_API+'/receipt',{digest});
  if(gen!==epoch||rev!==derivativeReceiptRev||$('admin').hidden||derivativeSelection?.identity.series_id!==selected)return;
  if(r.digest!==digest||r.series_id!==selected||r.live!==false)throw Error('Receipt scope mismatch');
  host.replaceChildren(node('p',r.archive+' · '+r.first_day+' → '+r.last_day+' · '+r.observation_count+' row attempts'),
   node('p','Imported '+r.imported_at),node('pre',JSON.stringify(r.source_scope,null,2)));
  marketExport(host,'greenbull-derivative-import-receipt.json',r);
 }catch(e){if(gen===epoch&&rev===derivativeReceiptRev&&!$('admin').hidden)host.textContent=e.message;}
}
function derivativeBarsRender(host,r){
 host.replaceChildren(node('h4','Exact stored bar page'),node('p',r.note));
 const quantity=(x,k)=>x[k]===null?null:x[k]+(x[k+'_zero_ambiguous']?' (legacy zero ambiguous)':'');
 marketTable(host,['Timestamp IST','Open','High','Low','Close','Volume','OI','IV raw','Observed strike','Spot','Source acquisition'],
  r.items.map(x=>[derivativeTime(x.ts),x.open,x.high,x.low,x.close,quantity(x,'volume'),quantity(x,'oi'),x.iv,x.observed_strike,x.spot,x.observed_at]));
 if(!r.items.length)host.append(node('p','No stored observations in this page.'));
 const flow=derivativeOiTimeflow(r),changes=node('details','');
 changes.append(node('summary','OI timeflow · archived observations'),
   node('p','Changes are unavailable across missing OI, session gaps and page boundaries. Not a live quote.'));
 derivativeOiPlot(changes,flow);
 marketTable(changes,['Timestamp IST','OI (units)','Change from preceding bar','Evidence state'],
   flow.map(x=>[derivativeTime(x.ts),x.oi,x.delta,x.status]));
 host.append(changes);
 const provenance=node('details','');provenance.append(node('summary','Import batch receipts for these rows'));
 for(const digest of new Set(r.items.map(x=>x.batch_digest))){
  const b=node('button','Read receipt '+digest.slice(0,16));b.type='button';b.onclick=()=>derivativeReceipt(digest);provenance.append(b);
 }
 host.append(provenance);marketExport(host,'greenbull-derivative-bars.json',r);
 derivativeExportWorkbook(host,'Export derivative bar page Excel','greenbull-derivative-bars.xlsx',()=>derivativeBarsWorkbook(r));
}
async function derivativeLoad(next=false){
 if(!derivativeSelection||$('admin').hidden)return;
 if(!next){
  derivativeResetRead();
  derivativeReadScope={series_id:derivativeSelection.identity.series_id,first:$('derivativeFirst').value,
   last:$('derivativeLast').value,as_of:$('derivativeAsOf').value.trim()||null};
 }
 if(!derivativeReadScope||next&&!derivativeBarCursor)return;
 const scope={...derivativeReadScope},after=next?derivativeBarCursor:null,gen=epoch,rev=++derivativeReadRev;
 derivativeReceiptRev++;$('derivativeReceipt').replaceChildren();
 const button=$('derivativeReadForm').querySelector('button');button.disabled=true;$('derivativeBarsNext').disabled=true;
 $('derivativeReadStatus').textContent='Reading exact stored source series…';
 const valid=()=>gen===epoch&&rev===derivativeReadRev&&!$('admin').hidden&&derivativeSelection?.identity.series_id===scope.series_id;
 try{
  if(!next){
   const r=await api(DERIVATIVE_API+'/inspect',scope);if(!valid())return;
   derivativeSafe(r);if(!derivativeReadMatches(r,scope)||r.identity.series_id!==scope.series_id)throw Error('Inspection scope changed');
   derivativeSummaryRender($('derivativeSummary'),r);
  }
  const page=await api(DERIVATIVE_API+'/bars',{...scope,after});if(!valid())return;
  derivativeSafe(page);if(!derivativeReadMatches(page,scope)||page.scope.after!==after||page.identity.series_id!==scope.series_id)throw Error('Bar page scope changed');
  derivativeBarsRender($('derivativeBars'),page);derivativeBarCursor=page.next;
  $('derivativeBarsNext').hidden=page.next===null;$('derivativeReadStatus').textContent='Loaded '+page.items.length+' stored bar observations';
 }catch(e){if(valid())$('derivativeReadStatus').textContent=e.message;}
 finally{if(valid()){button.disabled=false;$('derivativeBarsNext').disabled=false;}}
}
$('derivativeReadForm').onsubmit=e=>{e.preventDefault();derivativeLoad();};
$('derivativeBarsNext').onclick=()=>derivativeLoad(true);
"""

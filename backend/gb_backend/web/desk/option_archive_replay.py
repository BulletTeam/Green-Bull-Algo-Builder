"""Private central option archive snapshot capture and retrospective shared clock."""
CAPTURE_JS=r"""
async function optionSnapshotDigest(value){
 if(!globalThis.crypto?.subtle)throw Error('Secure context required for archive integrity');
 return [...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(value))))].map(x=>x.toString(16).padStart(2,'0')).join('');
}
function dockOptionArchiveCapture(host,request){
 const box=node('section',''),status=node('p','');status.setAttribute('role','status');let preview=null,revision=0;
 const scope={underlying:request.underlying,expiry:request.expiry,day:request.day,contracts:[...request.contracts]};
 const save=dockButton('Save exact retained option snapshot',async()=>{
  const r=preview;if(!r)return;const gen=epoch,req=++revision;save.disabled=true;status.textContent='Rechecking exact central archive before saving…';
  try{const saved=await api('/api/workspace/labs/options/history/snapshot',{...scope,expected_sha256:r.evidence_sha256});
   if(gen!==epoch||req!==revision||!box.isConnected)return;
   if(saved.evidence_sha256!==r.evidence_sha256||saved.live!==false||saved.execution_eligible!==false||!/^[0-9a-f-]{36}$/.test(saved.report_id||''))throw Error('Archive save receipt mismatch');
   preview=null;status.textContent='Private immutable option snapshot saved · '+saved.evidence_sha256+' · Open Private Research Library to replay.';
   if(typeof refreshResearchLibrary==='function')refreshResearchLibrary();
  }catch(e){if(gen===epoch&&req===revision&&box.isConnected){preview=null;status.textContent=e.message+' · Prepare again.';}}
 });
 save.disabled=true;
 const prepare=dockButton('Prepare retained option replay',async()=>{
  const gen=epoch,req=++revision;prepare.disabled=true;save.disabled=true;preview=null;status.textContent='Reading exact retained central observations…';
  try{const r=await api('/api/workspace/labs/options/history/snapshot',{...scope,expected_sha256:null});
   if(gen!==epoch||req!==revision||!box.isConnected)return;
   const a=r.report,s=a?.source_scope;
   if(r.live!==false||r.execution_eligible!==false||a?.snapshot_kind!=='option_archive_snapshot_v1'||a.live!==false||a.execution_eligible!==false||a.point_in_time_verified!==false||
      s.underlying!==scope.underlying||s.expiry!==scope.expiry||s.day!==scope.day||JSON.stringify(s.contract_ids)!==JSON.stringify(scope.contracts)||
      !Array.isArray(a.timeline)||!a.timeline.length||await optionSnapshotDigest(a)!==r.evidence_sha256)throw Error('Archive preview scope or digest mismatch');
   if(gen!==epoch||req!==revision||!box.isConnected)return;
   preview=r;save.disabled=false;status.textContent=a.timeline.length+' of '+s.archive_union_observations+' shared observed minutes retained · '+new Date(s.first_retained_close_ms).toISOString()+' to '+new Date(s.last_retained_close_ms).toISOString()+' · '+s.retention_reason+' · '+a.series.length+' exact contract series · SHA-256 '+r.evidence_sha256;
  }catch(e){if(gen===epoch&&req===revision&&box.isConnected)status.textContent=e.message;}
  finally{if(gen===epoch&&req===revision&&box.isConnected)prepare.disabled=false;}
 });
 box.append(node('p','Central archive only. Prepare, then save the exact retained raw option/spot observations. No account/broker read, model quotes, or point-in-time claim.'),prepare,save,status);host.append(box);
}
"""

HTML="""
<dialog id="optionArchiveReplay" aria-labelledby="optionReplayHeading"><h3 id="optionReplayHeading">Retained option archive replay</h3>
<p id="optionReplayScope"></p><p>All selected contracts, stored spot, OI and exact paired CE/PE views share one observed completed-close clock. No source acquisition chronology, gap filling, model quote, real fill or point-in-time proof.</p>
<div class="dock-controls"><button id="optionReplayPrev" type="button">Previous option close</button><button id="optionReplayNext" type="button">Next option close</button><button id="optionReplayPlay" type="button">Play</button><label>Shared observed close<input id="optionReplaySeek" type="range" min="0" max="0" value="0"></label><button id="optionReplayPin" type="button">Pin close</button><button id="optionReplayExport" type="button">Export option checkpoint</button></div>
<p id="optionReplayCursor" role="status"></p><div id="optionReplayViews"></div><h4>Comparison pins</h4><div id="optionReplayPins"></div><button id="optionReplayClose" type="button">Close replay</button></dialog>
"""
CSS="""
#optionArchiveReplay{width:min(95vw,950px);max-width:95vw;max-height:90vh;overflow:auto;overflow-wrap:anywhere;box-sizing:border-box}
#optionReplayViews .evidence-scroll{max-height:16rem;overflow:auto}#optionReplayViews .dock-curve{width:100%}#optionReplaySeek{max-width:100%}
"""
JS=r"""
const optionReplayHash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const optionReplayMinute=x=>Number.isSafeInteger(x)&&x>=0&&x<=4102444800000&&x%60000===0;
let optionReplayState=null,optionReplayRequest=0,optionReplayTimer=null;
function optionReplayPause(){if(optionReplayTimer!==null)clearInterval(optionReplayTimer);optionReplayTimer=null;$('optionReplayPlay').textContent='Play';}
function optionReplayReset(close=true){
 optionReplayRequest++;optionReplayPause();optionReplayState=null;
 for(const id of ['optionReplayViews','optionReplayPins','optionReplayScope','optionReplayCursor'])$(id)?.replaceChildren();
 const input=$('optionReplayImport');if(input)input.value='';
 if(close&&$('optionArchiveReplay')?.open)$('optionArchiveReplay').close();
}
async function optionReplayValidate(a){
 const s=a?.source_scope,series=a?.series,timeline=a?.timeline,spot=a?.bars,pairs=a?.pairs;
 if(a?.snapshot_kind!=='option_archive_snapshot_v1'||a.exchange!=='OPTION_ARCHIVE'||a.timeframe!=='intraday'||a.source!=='central_upstox_option_archive'||
    a.live!==false||a.execution_eligible!==false||a.point_in_time_verified!==false||!optionReplayHash(a.source_snapshot_sha256)||
    !s||s.underlying!==a.symbol||s.source!==a.source||s.spot_source!=='legacy_gb_spot'||s.interval_seconds!==60||s.source_acquisition_available!==false||
    !Array.isArray(timeline)||!timeline.length||timeline.length>480||s.retained_union_observations!==timeline.length||s.archive_union_observations<timeline.length||s.first_retained_close_ms!==timeline[0]||s.last_retained_close_ms!==timeline.at(-1)||s.retention_policy!=='latest_shared_observed_union_suffix'||!['library_byte_bound','minute_bound','all_observed_minutes'].includes(s.retention_reason)||
    timeline.some((x,i)=>!optionReplayMinute(x)||i>0&&x<=timeline[i-1])||Date.parse(a.as_of)!==timeline.at(-1)||
    !Array.isArray(series)||series.length<1||series.length>4||!Array.isArray(spot)||!Array.isArray(pairs)||
    JSON.stringify(s.contract_ids)!==JSON.stringify(series.map(x=>x.contract.series_id)))throw Error('Invalid retained option replay scope');
 const times=new Set(timeline),union=new Set(),seen=new Set();
 function rowsValid(rows,option){
  if(!Array.isArray(rows)||rows.length>480)return false;
  return rows.every((r,i)=>{
   if(!optionReplayMinute(r.close_ms)||!times.has(r.close_ms)||i&&r.close_ms<=rows[i-1].close_ms||Date.parse(r.close_time)!==r.close_ms||!Number.isSafeInteger(r.minute))return false;
   const prices=['open','high','low','close'].map(k=>typeof r[k]==='string'?Number(r[k]):NaN),[o,h,l,c]=prices;
   if(prices.some(n=>!Number.isFinite(n)||n<0||n>=1e12||!option&&n===0)||l>Math.min(o,c)||h<Math.max(o,c))return false;
   const count=x=>x===null||typeof x==='string'&&/^[0-9]{1,19}$/.test(x)&&BigInt(x)<=9223372036854775807n;
   if(!count(r.volume)||option&&(!count(r.oi)||r.source_acquired_at!==null||!optionReplayHash(r.source_batch_sha256)))return false;
   union.add(r.close_ms);return true;
  });
 }
 if(!rowsValid(spot,false))throw Error('Invalid archived spot rows');
 const spotBy=new Map(spot.map(r=>[r.minute,r.close]));
 for(const x of series){const c=x.contract,sid=c?.series_id;
  if(!optionReplayHash(sid)||seen.has(sid)||c.symbol!==sid||!optionReplayHash(c.metadata_digest)||!['CE','PE'].includes(c.option_type)||c.expiry!==s.expiry||c.identity_certified!==false||
     !rowsValid(x.points,true)||x.coverage.retained_observations!==x.points.length||
     x.points.some(p=>p.spot_close!==(spotBy.get(p.minute)??null)))throw Error('Invalid archived contract rows');seen.add(sid);
 }
 if(union.size!==timeline.length||!series.some(s=>s.points.length))throw Error('Invalid observed union clock');
 for(const pair of pairs){
  const candidates=series.filter(x=>Number(x.contract.strike)===Number(pair.strike));
  const ce=candidates.find(x=>x.contract.option_type==='CE'),pe=candidates.find(x=>x.contract.option_type==='PE');
  if(!ce||!pe||!Array.isArray(pair.points)||pair.points.length>480)throw Error('Invalid option pair scope');
  const calls=new Map(ce.points.map(p=>[p.minute,p])),puts=new Map(pe.points.map(p=>[p.minute,p]));
  if(pair.points.some((p,i)=>!calls.has(p.minute)||!puts.has(p.minute)||p.close_ms!==calls.get(p.minute).close_ms||
   p.close_ms!==puts.get(p.minute).close_ms||p.call_close!==calls.get(p.minute).close||p.put_close!==puts.get(p.minute).close||
   i&&p.close_ms<=pair.points[i-1].close_ms))throw Error('Invalid same-minute option pair');
 }
 if(await optionSnapshotDigest({scope:s,spot,series,pairs})!==a.source_snapshot_sha256)throw Error('Retained option source digest mismatch');
}
function optionReplayCheckpoint(s){
 return {version:1,mode:'greenbull-option-observed-replay-v1',report_id:s.receipt.report_id,evidence_sha256:s.receipt.evidence_sha256,
  source_snapshot_sha256:s.report.source_snapshot_sha256,created_at:s.receipt.created_at,exchange:s.report.exchange,symbol:s.report.symbol,
  timeframe:s.report.timeframe,as_of:s.report.as_of,cursor_close_ms:s.report.timeline[s.cursor],pins:[...s.pins],
  live:false,execution_eligible:false,point_in_time_verified:false};
}
function optionReplayRender(){
 const s=optionReplayState;if(!s)return;if(!s.active()){optionReplayReset();return;}
 const a=s.report,t=a.timeline[s.cursor],stamp=x=>new Date(x).toISOString(),prefix=rows=>rows.filter(x=>x.close_ms<=t);
 $('optionReplaySeek').max=a.timeline.length-1;$('optionReplaySeek').value=s.cursor;$('optionReplaySeek').setAttribute('aria-valuetext',stamp(t));
 $('optionReplayCursor').textContent='Observed close '+stamp(t)+' UTC · '+(s.cursor+1)+'/'+a.timeline.length+' shared retained observations';
 $('optionReplayPrev').disabled=s.cursor===0;$('optionReplayNext').disabled=s.cursor===a.timeline.length-1;$('optionReplayPlay').disabled=s.cursor===a.timeline.length-1;
 $('optionReplayPin').disabled=s.pins.includes(t)||s.pins.length>=12;
 const out=$('optionReplayViews');out.replaceChildren();
 const spot=prefix(a.bars);out.append(node('h4','Stored spot · '+spot.length+' observations'));
 dockNumericChart(out,spot,[['Spot close',r=>r.close]],'Stored spot prefix');
 for(const c of a.series){
  const rows=prefix(c.points);out.append(node('h4',(c.contract.label||c.contract.symbol)+' · '+rows.length+' observations'));
  dockNumericChart(out,rows,[['Observed premium',r=>r.close]],'Exact contract premium prefix');
  dockNumericChart(out,rows,[['Reported OI',r=>r.oi]],'Reported OI prefix');
  labTable(out,['Close','Premium','Matched spot','Volume','OI','Consecutive OI change','Batch SHA-256'],rows.slice(-20).map(r=>[r.close_time,r.close,r.spot_close,r.volume,r.oi,r.oi_delta,r.source_batch_sha256]));
  if(!rows.length)out.append(node('p','No stored observation at or before shared cursor.'));
 }
 for(const pair of a.pairs){const rows=prefix(pair.points);out.append(node('h4','Matched CE/PE strike '+pair.strike+' · '+rows.length+' paired observations'));
  dockNumericChart(out,rows,[['Observed straddle',r=>r.observed_straddle],['Observed CE−PE',r=>r.observed_difference]],'Same-minute paired premium prefix');
  labTable(out,['Close','Call','Put','Straddle','CE−PE','Matched spot'],rows.slice(-20).map(r=>[r.close_time,r.call_close,r.put_close,r.observed_straddle,r.observed_difference,r.spot_close]));
 }
 out.append(node('p','Charts use all prefix observations; tables show the latest 20 prefix rows. Exact full snapshot is available from Library export.'));
 const pins=$('optionReplayPins');pins.replaceChildren();labTable(pins,['Pinned close (UTC)','Spot',...a.series.map(x=>x.contract.label||x.contract.symbol)],
  s.pins.map(p=>[stamp(p),...[a.bars,...a.series.map(x=>x.points)].map(rows=>p>t?'Later than cursor; hidden':rows.find(x=>x.close_ms===p)?.close??'No exact observation')]));
 for(const p of s.pins)pins.append(dockButton('Remove option pin '+stamp(p),()=>{if(optionReplayState===s){s.pins=s.pins.filter(x=>x!==p);optionReplayRender();}}));
}
async function optionReplayOpenItem(item,active,checkpoint=null){
 optionReplayReset();const request=optionReplayRequest,current=()=>request===optionReplayRequest&&active();
 try{
  if(!current())return;const receipt=await api('/api/workspace/research/read',{report_id:item.report_id});if(!current())return;
  const report=await exactLabRead(receipt,item,item);await optionReplayValidate(report);if(!current())return;
  let cursor=0,pins=[];
  if(checkpoint){
   if(checkpoint.source_snapshot_sha256!==report.source_snapshot_sha256||!report.timeline.includes(checkpoint.cursor_close_ms)||checkpoint.pins.some(p=>!report.timeline.includes(p)))throw Error('Option checkpoint source or cursor changed');
   cursor=report.timeline.indexOf(checkpoint.cursor_close_ms);pins=[...checkpoint.pins];
  }
  optionReplayState={receipt,report,cursor,pins,active:current};
  $('optionReplayScope').textContent=report.symbol+' · '+report.source_scope.day+' · expiry '+report.source_scope.expiry+' · '+report.series.length+' exact archived contracts · '+report.timeline.length+' of '+report.source_scope.archive_union_observations+' shared observed minutes retained ('+report.source_scope.retention_reason+') · source '+report.source_snapshot_sha256;
  $('optionArchiveReplay').showModal();optionReplayRender();
 }catch(e){if(current()){$('labLibraryStatus').textContent=e.message;optionReplayReset();}}
}
function optionReplayStep(n){const s=optionReplayState;if(!s)return;s.cursor=Math.max(0,Math.min(s.report.timeline.length-1,s.cursor+n));if(s.cursor===s.report.timeline.length-1)optionReplayPause();optionReplayRender();}
$('optionReplayPrev').onclick=()=>{optionReplayPause();optionReplayStep(-1);};$('optionReplayNext').onclick=()=>{optionReplayPause();optionReplayStep(1);};
$('optionReplayPlay').onclick=()=>{if(optionReplayTimer!==null){optionReplayPause();return;}if(!optionReplayState)return;$('optionReplayPlay').textContent='Pause';optionReplayTimer=setInterval(()=>optionReplayStep(1),700);};
$('optionReplaySeek').oninput=()=>{optionReplayPause();const s=optionReplayState;if(s){s.cursor=Number($('optionReplaySeek').value);optionReplayRender();}};
$('optionReplayPin').onclick=()=>{optionReplayPause();const s=optionReplayState;if(s){const t=s.report.timeline[s.cursor];if(!s.pins.includes(t)&&s.pins.length<12){s.pins.push(t);optionReplayRender();}}};
$('optionReplayClose').onclick=()=>optionReplayReset();
$('optionArchiveReplay').onclose=()=>{if(optionReplayState&&!$('optionArchiveReplay').open)optionReplayReset(false);};
$('optionReplayExport').onclick=async()=>{optionReplayPause();const s=optionReplayState;if(!s||!s.active())return;
 try{const checkpoint=optionReplayCheckpoint(s),checkpoint_sha256=await optionSnapshotDigest(checkpoint);
  if(optionReplayState===s&&s.active()&&replayCanonicalJSON(checkpoint)===replayCanonicalJSON(optionReplayCheckpoint(s)))dockDownload('greenbull-option-replay-'+s.receipt.report_id+'.json',replayCanonicalJSON({checkpoint,checkpoint_sha256}));
 }catch(e){if(optionReplayState===s&&s.active())$('optionReplayCursor').textContent=e.message;}
};
$('optionReplayImport').onchange=async()=>{const file=$('optionReplayImport').files?.[0];if(!file)return;optionReplayReset();const req=optionReplayRequest,gen=epoch,rev=labLibraryRevision,selection=labRequest;
 const active=()=>gen===epoch&&rev===labLibraryRevision&&selection===labRequest&&researchViewActive();const current=()=>req===optionReplayRequest&&active();
 try{if(file.size<1||file.size>16384)throw Error('Option checkpoint size bound');const raw=await file.text();if(!current())return;
  const e=JSON.parse(raw),c=e.checkpoint;
  const keys=['version','mode','report_id','evidence_sha256','source_snapshot_sha256','created_at','exchange','symbol','timeframe','as_of','cursor_close_ms','pins','live','execution_eligible','point_in_time_verified'];
  if(!c||Object.keys(e).length!==2||Object.keys(c).length!==keys.length||!keys.every(k=>Object.hasOwn(c,k))||replayCanonicalJSON(e)!==raw||
    c.version!==1||c.mode!=='greenbull-option-observed-replay-v1'||c.exchange!=='OPTION_ARCHIVE'||c.timeframe!=='intraday'||
    !optionReplayHash(c.evidence_sha256)||!optionReplayHash(c.source_snapshot_sha256)||!optionReplayHash(e.checkpoint_sha256)||
    !optionReplayMinute(c.cursor_close_ms)||!Array.isArray(c.pins)||c.pins.length>12||new Set(c.pins).size!==c.pins.length||c.pins.some(x=>!optionReplayMinute(x))||
    c.live!==false||c.execution_eligible!==false||c.point_in_time_verified!==false||await optionSnapshotDigest(c)!==e.checkpoint_sha256)throw Error('Invalid option replay checkpoint');
  if(current())await optionReplayOpenItem(c,active,c);
 }catch(e){if(current())$('labLibraryStatus').textContent=e.message;}
};
"""

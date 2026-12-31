"""Private-library replay over one exact retained index archive snapshot."""
HTML = """
<dialog id="indexArchiveReplay" aria-labelledby="indexArchiveReplayTitle">
<h3 id="indexArchiveReplayTitle">Retained minute replay</h3>
<p id="indexArchiveReplayScope"></p>
<p>Retrospective completed-minute closes only; source acquisition unavailable. Not point-in-time verified, live, or execution evidence. All three views stop at the same observed close; gaps are never filled.</p>
<div class="dock-controls"><button id="indexReplayPrev" type="button">Previous close</button><label>Observed close<input id="indexReplaySeek" type="range" min="0" max="0" value="0"></label><button id="indexReplayNext" type="button">Next close</button><button id="indexReplayPin" type="button">Pin comparison</button><button id="indexReplayExport" type="button">Export replay checkpoint</button></div>
<p id="indexReplayCursor" role="status"></p>
<div id="indexReplayChart"></div>
<h4>Observed OHLCV prefix</h4><div id="indexReplayTable"></div>
<h4>Evidence timeline prefix</h4><div id="indexReplayTimeline"></div>
<h4>Comparison pins</h4><div id="indexReplayPins"></div>
<button id="indexReplayClose" type="button">Close replay</button></dialog>
"""
CSS = """
#indexArchiveReplay{box-sizing:border-box;width:min(95vw,960px);max-width:95vw;max-height:90vh;overflow:auto;overflow-wrap:anywhere}
#indexReplayChart{min-width:0}#indexReplayChart .gb-chart-toolbar{display:none}
#indexArchiveReplay .evidence-scroll{max-height:16rem;overflow:auto;min-width:0}
#indexReplaySeek{max-width:100%}
"""
JS = r"""
const INDEX_REPLAY_MODE='greenbull-index-observed-replay-v1';
const indexReplayHash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const indexReplayUUID=x=>typeof x==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(x);
const indexReplayDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
const indexReplayMinute=x=>Number.isSafeInteger(x)&&x>=0&&x<=4102444800000&&x%60000===0;
const indexReplayUTC=x=>typeof x==='string'&&/(?:Z|[+]00:00)$/.test(x)&&Number.isFinite(Date.parse(x));
// Saved receipt creation time comes from PostgreSQL timestamptz and may
// legitimately carry the session's explicit offset (e.g. +05:30). Keep the
// exact bytes for receipt/checkpoint identity; observation as_of remains UTC.
const indexReplayReceiptClock=x=>typeof x==='string'&&
 /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.test(x)&&Number.isFinite(Date.parse(x));

const indexReplayKeys=(x,keys)=>!!x&&typeof x==='object'&&!Array.isArray(x)&&
 Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const indexReplaySourceKeys=['exchange','symbol','source','interval_seconds','scope_first_day','scope_last_day','window_days',
 'archive_observations','retained_chart_observations','retained_chart_only','source_acquisition_available','observation_basis',
 'first_observed_close_ms','last_observed_close_ms'];
const indexReplayRowKeys=['start_ms','close_ms','open','high','low','close','volume','calendar_known','calendar_digest','session_start_ms','session_end_ms'];
const indexReplayCheckpointKeys=['version','mode','report_id','evidence_sha256','source_snapshot_sha256','created_at',
 'exchange','symbol','source','timeframe','window','as_of','cursor_close_ms','pins','live','execution_eligible','point_in_time_verified'];
let indexReplayState=null,indexReplayRequest=0;
function indexReplayReset(close=true){
 indexReplayRequest++;indexReplayState?.chart?.dispose();indexReplayState=null;
 for(const id of ['indexReplayChart','indexReplayTable','indexReplayTimeline','indexReplayPins','indexArchiveReplayScope','indexReplayCursor'])$(id)?.replaceChildren();
 const input=$('indexReplayImport');if(input)input.value='';
 const seek=$('indexReplaySeek');if(seek){seek.max=0;seek.value=0;seek.setAttribute('aria-valuetext','');}
 const dialog=$('indexArchiveReplay');if(close&&dialog?.open)dialog.close();
}
async function indexReplayDigest(value){
 if(!globalThis.crypto?.subtle)throw Error('Replay integrity requires a secure context');
 const bytes=new TextEncoder().encode(replayCanonicalJSON(value)),hash=await crypto.subtle.digest('SHA-256',bytes);
 return [...new Uint8Array(hash)].map(n=>n.toString(16).padStart(2,'0')).join('');
}
async function indexReplayValidate(report,receipt){
 const r=report,s=r?.source_scope,rows=r?.chart_minutes,n=rows?.length,first=rows?.[0],last=rows?.at?.(-1);
 if(!receipt||receipt.private!==true||!indexReplayUUID(receipt.report_id)||!indexReplayHash(receipt.evidence_sha256)||
    !indexReplayReceiptClock(receipt.created_at)||r?.snapshot_kind!=='index_archive_snapshot_v1'||r.snapshot_saveable!==true||
    r.exchange!=='INDEX'||r.timeframe!=='intraday'||!['N50','BN','FIN','SEN'].includes(r.symbol)||r.source!=='legacy_gb_spot'||
    ![5,10,20].includes(r.window)||!['point_in_time_verified','live','execution_eligible'].every(k=>r[k]===false)||
    !indexReplayHash(r.source_snapshot_sha256)||!indexReplayUTC(r.as_of)||!Array.isArray(rows)||n<1||n>480||
    !indexReplayKeys(s,indexReplaySourceKeys)||s.exchange!==r.exchange||s.symbol!==r.symbol||s.source!==r.source||
    s.interval_seconds!==60||s.window_days!==r.window||s.retained_chart_only!==true||s.source_acquisition_available!==false||
    s.observation_basis!=='completed_minute_close_retrospective'||!Number.isSafeInteger(s.archive_observations)||
    s.archive_observations<1||s.archive_observations>r.window*1440||n!==Math.min(480,s.archive_observations)||
    s.retained_chart_observations!==n||s.first_observed_close_ms!==first?.close_ms||s.last_observed_close_ms!==last?.close_ms||
    Date.parse(r.as_of)!==last?.close_ms||!indexReplayDay(s.scope_first_day)||!indexReplayDay(s.scope_last_day)||
    (Date.parse(s.scope_last_day)-Date.parse(s.scope_first_day))/86400000!==r.window-1)throw Error('Invalid retained archive replay scope');
 let prior=-1;
 for(const row of rows){
  const t=row?.start_ms,b=row?.session_start_ms,e=row?.session_end_ms,known=row?.calendar_known;
  if(!indexReplayKeys(row,indexReplayRowKeys)||!indexReplayMinute(t)||!indexReplayMinute(row.close_ms)||
     row.close_ms!==t+60000||t<=prior)throw Error('Invalid observed close chronology');
  const day=new Date(t+19800000).toISOString().slice(0,10);
  const prices=['open','high','low','close'].map(k=>typeof row[k]==='string'&&row[k].length<=64&&/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(row[k])?Number(row[k]):NaN);
  const [o,h,l,c]=prices,v=row.volume;
  if(day<s.scope_first_day||day>s.scope_last_day||prices.some(p=>!Number.isFinite(p)||p<=0||p>=1e12)||
     l>Math.min(o,c)||h<Math.max(o,c)||
     v!==null&&(typeof v!=='string'||!/^[0-9]{1,19}$/.test(v)||BigInt(v)>9223372036854775807n)||
     typeof known!=='boolean'||known&&!indexReplayHash(row.calendar_digest)||!known&&row.calendar_digest!==null||
     (b!==null||e!==null)&&(!known||!indexReplayMinute(b)||!indexReplayMinute(e)||!(b<=t&&t<e)))
   throw Error('Invalid retained archive observation');
  prior=t;
 }
 if(await indexReplayDigest({scope:s,rows})!==r.source_snapshot_sha256)throw Error('Retained source snapshot digest mismatch');
 return rows;
}
function indexReplayCheckpoint(state){
 const {report:r,receipt,rows,cursor,pins}=state;
 return {version:1,mode:INDEX_REPLAY_MODE,report_id:receipt.report_id,evidence_sha256:receipt.evidence_sha256,
  source_snapshot_sha256:r.source_snapshot_sha256,created_at:receipt.created_at,exchange:r.exchange,
  symbol:r.symbol,source:r.source,timeframe:r.timeframe,window:r.window,as_of:r.as_of,
  cursor_close_ms:rows[cursor].close_ms,pins:[...pins],point_in_time_verified:false,live:false,execution_eligible:false};
}
function indexReplayValidateCheckpoint(c){
 if(!indexReplayKeys(c,indexReplayCheckpointKeys)||c.version!==1||c.mode!==INDEX_REPLAY_MODE||
    !indexReplayUUID(c.report_id)||!indexReplayHash(c.evidence_sha256)||!indexReplayHash(c.source_snapshot_sha256)||
    !indexReplayReceiptClock(c.created_at)||c.exchange!=='INDEX'||c.timeframe!=='intraday'||!['N50','BN','FIN','SEN'].includes(c.symbol)||
    c.source!=='legacy_gb_spot'||![5,10,20].includes(c.window)||!indexReplayUTC(c.as_of)||
    !indexReplayMinute(c.cursor_close_ms)||!Array.isArray(c.pins)||c.pins.length>12||
    c.pins.some(x=>!indexReplayMinute(x))||new Set(c.pins).size!==c.pins.length||
    !['point_in_time_verified','live','execution_eligible'].every(k=>c[k]===false))throw Error('Invalid retained replay checkpoint');
}
function indexReplayRender(){
 const s=indexReplayState;if(!s)return;
 if(!s.active()){indexReplayReset();return;}
 const prefix=s.rows.slice(0,s.cursor+1),last=prefix.at(-1),r=s.report;
 const stamp=t=>new Date(t).toISOString(),seek=$('indexReplaySeek');
 seek.max=s.rows.length-1;seek.value=s.cursor;seek.setAttribute('aria-valuetext',stamp(last.close_ms));
 $('indexReplayPrev').disabled=s.cursor===0;$('indexReplayNext').disabled=s.cursor===s.rows.length-1;
 $('indexReplayPin').disabled=s.pins.includes(last.close_ms)||s.pins.length>=12;
 $('indexReplayCursor').textContent='Observed close '+stamp(last.close_ms)+' UTC · '+prefix.length+'/'+s.rows.length+' retained rows';
 // Deliberately no chart_research_archive or calendar_study_input: the
 // normal live/latest research and indicator endpoints are not replay inputs.
 s.chart.update({instrument:['INDEX',r.symbol,r.source],interval_seconds:60,stored_history:true,
  evidence_sha256:s.receipt.evidence_sha256,chart:{generation:s.receipt.report_id,closed:prefix,current:null}});
 const table=$('indexReplayTable'),timeline=$('indexReplayTimeline'),pins=$('indexReplayPins');
 table.replaceChildren();timeline.replaceChildren();pins.replaceChildren();
 labTable(table,['Observed close (UTC)','Open','High','Low','Close','Volume'],prefix.map(x=>
  [stamp(x.close_ms),x.open,x.high,x.low,x.close,x.volume]));
 labTable(timeline,['Observed close (UTC)','Elapsed since prior observation (min)','Calendar evidence','Source acquired'],
  prefix.map((x,i)=>[stamp(x.close_ms),i?(x.close_ms-prefix[i-1].close_ms)/60000:null,
     x.calendar_known?x.calendar_digest:null,null]));
 // A later pin remains a timestamp reference while its price is hidden
 // until the common cursor reaches it again.
 labTable(pins,['Pinned observed close (UTC)','Close at pin','State'],s.pins.map(t=>{
  const row=s.rows.find(x=>x.close_ms===t),available=t<=last.close_ms;
  return [stamp(t),available?row.close:null,available?'Observed prefix':'Later than cursor; hidden'];
 }));
 for(const t of s.pins)pins.append(dockButton('Remove pin '+stamp(t),()=>{
  if(indexReplayState!==s)return;s.pins=s.pins.filter(x=>x!==t);indexReplayRender();
 }));
}
async function indexReplayOpenItem(item,active,checkpoint=null){
 indexReplayReset();const request=indexReplayRequest;
 const current=()=>request===indexReplayRequest&&active();
 try{
  if(!current())return;
  const receipt=await api('/api/workspace/research/read',{report_id:item.report_id});
  if(!current())return;
  const report=await exactLabRead(receipt,item,item);
  const rows=await indexReplayValidate(report,receipt);
  if(!current())return;
  let cursor=0,pins=[];
  if(checkpoint){
   if(checkpoint.source_snapshot_sha256!==report.source_snapshot_sha256||checkpoint.source!==report.source)
    throw Error('Saved replay source changed');
   const times=new Set(rows.map(x=>x.close_ms));
   if(!times.has(checkpoint.cursor_close_ms)||checkpoint.pins.some(t=>!times.has(t)))throw Error('Checkpoint cursor outside retained observations');
   cursor=rows.findIndex(x=>x.close_ms===checkpoint.cursor_close_ms);pins=[...checkpoint.pins];
  }
  $('indexArchiveReplayScope').textContent='INDEX '+report.symbol+' · '+report.source+' · '+rows.length+' retained chart minutes from '+
   report.source_scope.archive_observations+' stored archive observations · snapshot '+receipt.evidence_sha256+
   ' · source '+report.source_snapshot_sha256;
  const dialog=$('indexArchiveReplay');if(!dialog.open)dialog.showModal();
  indexReplayState={receipt,report,rows,cursor,pins,chart:new DeskCandleChart($('indexReplayChart')),active:current};
  indexReplayRender();
 }catch(e){if(current()){$('labLibraryStatus').textContent=e.message;indexReplayReset();}}
}
function indexReplayStep(n){
 const s=indexReplayState;if(!s)return;
 s.cursor=Math.min(s.rows.length-1,Math.max(0,s.cursor+n));indexReplayRender();
}
$('indexReplayPrev').onclick=()=>indexReplayStep(-1);
$('indexReplayNext').onclick=()=>indexReplayStep(1);
$('indexReplaySeek').oninput=()=>{const s=indexReplayState,value=Number($('indexReplaySeek').value);
 if(s&&Number.isInteger(value)&&value>=0&&value<s.rows.length){s.cursor=value;indexReplayRender();}};
$('indexReplayPin').onclick=()=>{const s=indexReplayState;if(!s)return;const t=s.rows[s.cursor].close_ms;
 if(!s.pins.includes(t)&&s.pins.length<12){s.pins.push(t);indexReplayRender();}};
$('indexReplayClose').onclick=()=>indexReplayReset();
$('indexArchiveReplay').onclose=()=>{if(indexReplayState&&!$('indexArchiveReplay').open)indexReplayReset(false);};
$('indexReplayExport').onclick=async()=>{
 const s=indexReplayState;if(!s||!s.active())return;
 const checkpoint=indexReplayCheckpoint(s);
 try{
  const checkpoint_sha256=await indexReplayDigest(checkpoint);
  if(indexReplayState!==s||!s.active()||replayCanonicalJSON(checkpoint)!==replayCanonicalJSON(indexReplayCheckpoint(s)))return;
  dockDownload('greenbull-index-replay-'+s.receipt.report_id+'.json',replayCanonicalJSON({checkpoint,checkpoint_sha256}));
 }catch(e){if(indexReplayState===s&&s.active())$('indexReplayCursor').textContent=e.message;}
};
$('indexReplayImport').onchange=async()=>{
 const input=$('indexReplayImport'),file=input.files?.[0];input.value='';if(!file)return;
 indexReplayReset();const request=indexReplayRequest,gen=epoch,rev=labLibraryRevision,selection=labRequest;
 const active=()=>gen===epoch&&rev===labLibraryRevision&&selection===labRequest&&researchViewActive();
 const current=()=>indexReplayRequest===request&&active();
 try{
  if(!Number.isSafeInteger(file.size)||file.size<1||file.size>16384)throw Error('Replay checkpoint file exceeds bound');
  const raw=await file.text();if(!current())return;
  const envelope=JSON.parse(raw);
  if(!indexReplayKeys(envelope,['checkpoint','checkpoint_sha256'])||!indexReplayHash(envelope.checkpoint_sha256)||
     replayCanonicalJSON(envelope)!==raw)throw Error('Invalid canonical replay checkpoint');
  indexReplayValidateCheckpoint(envelope.checkpoint);
  if(await indexReplayDigest(envelope.checkpoint)!==envelope.checkpoint_sha256)throw Error('Replay checkpoint integrity mismatch');
  if(current())await indexReplayOpenItem(envelope.checkpoint,active,envelope.checkpoint);
 }catch(e){if(current())$('labLibraryStatus').textContent=e.message;}
};
"""

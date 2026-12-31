"""Complete selected immutable pivot group into a local formula-backed Sheet."""
JS=r"""
const dockPivotMetrics=[['close_mean','B','AVG','Mean close (INR)'],['close_min','C','MIN','Min close (INR)'],['close_max','D','MAX','Max close (INR)'],['known_volume_sum','E','SUM','Known volume (count)']];
function dockPivotExact(v){
 if(typeof v!=='string'||!/^[-+]?\d{1,80}(?:\.\d{1,128})?$/.test(v))throw Error('Invalid exact pivot Decimal');
 const negative=v.startsWith('-'),[whole,fraction='']=v.replace(/^[-+]/,'').split('.'),a=whole.replace(/^0+(?=\d)/,''),b=fraction.replace(/0+$/,'');
 return (negative&&(a!=='0'||b)?'-':'')+a+(b?'.'+b:'');
}
async function dockPivotDigest(v){
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(v))))).map(x=>x.toString(16).padStart(2,'0')).join('');
}
function dockPivotSheetPlan(r,key){
 const s=r?.scope,active=dockPivotMetrics.filter(([m])=>s?.metrics?.includes(m));
 if(!r||r.version!=='daily_pinned_transform_v1'||r.live!==false||r.execution_eligible!==false||r.point_in_time_verified!==false||
    !dockTransformSheetUUID(r.report_id)||!dockTransformSheetSHA(r.source_evidence_sha256)||!dockTransformSheetSHA(r.evidence_sha256)||
    !s||s.report_id!==r.report_id||s.report_sha256!==r.source_evidence_sha256||s.exchange!==r.exchange||s.symbol!==r.symbol||
    !['NSE','BSE'].includes(r.exchange)||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(r.symbol)||
    !dockTransformSheetDay(s.start)||!dockTransformSheetDay(s.end)||s.start>s.end||!['month','all'].includes(s.group_by)||
    !['all','known','unknown'].includes(s.volume_state)||!Array.isArray(s.metrics)||!active.length||
    active.some(([m])=>r.units?.[m]!== (m==='known_volume_sum'?'stored volume count':'stored price'))||
    !Array.isArray(r.rows)||r.rows.length!==r.selected_observations||!Array.isArray(r.pivot)||
    r.pivot.filter(g=>g.group===key).length!==1)
  throw Error('Choose a complete exact typed pivot group');
 const group=r.pivot.find(g=>g.group===key),rows=r.rows.filter(x=>(s.group_by==='all'?'all':x.day.slice(0,7))===key);
 if(!rows.length||rows.length>6||group.observations!==rows.length||!dockTransformSheetSHA(group.input_rows_sha256)||
    replayCanonicalJSON(group.source_days)!==replayCanonicalJSON(rows.map(x=>x.day)))throw Error('Complete pivot group must contain one to six exact observations; no truncation');
 const cells={A1:'Pinned report',B1:r.report_id,C1:'Report SHA-256',D1:'sha256:'+r.source_evidence_sha256,E1:'Transform SHA-256',F1:'sha256:'+r.evidence_sha256,
  A2:'Pivot group',B2:key,C2:'Group SHA-256',D2:'sha256:'+group.input_rows_sha256,E2:'Filters (close / volume)',F2:'min '+(s.min_close??'none')+' · max '+(s.max_close??'none')+' · '+s.volume_state,
  A3:'Instrument',B3:r.exchange+':'+r.symbol,C3:'Requested range',D3:s.start+' through '+s.end,E3:'Group source counts',F3:'',
  A4:'Observation day',B4:'Stored close (INR)',C4:'Reported volume (count)',D4:'Acquired at',E4:'Source row SHA-256',F4:'Volume state',
  A11:'Aggregate (complete group)',F11:'Observation count',A12:'Exact pinned group',F12:'=COUNT(B5:B'+(4+rows.length)+')'};
 const hashes=new Set(),known=[];let prior=null;
 for(const [i,row] of rows.entries()){
  const n=i+5,close=dockPivotExact(row.close),volume=row.volume===null?null:dockPivotExact(row.volume);
  if(!dockTransformSheetDay(row.day)||row.day<s.start||row.day>s.end||prior!==null&&row.day<=prior||
     close.startsWith('-')||close==='0'||volume!==null&&!/^\d+$/.test(volume)||
     !dockTransformSheetSHA(row.source_row_sha256)||hashes.has(row.source_row_sha256)||
     typeof row.fetched_at!=='string'||! /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(row.fetched_at)||!Number.isFinite(Date.parse(row.fetched_at)))
   throw Error('Invalid pivot observation identity or measure');
  if(volume!==null)known.push(n);prior=row.day;hashes.add(row.source_row_sha256);
  Object.assign(cells,{['A'+n]:row.day,['B'+n]:'=GB.CLOSEAT(B3,A'+n+')',['C'+n]:volume===null?'Unavailable':'=GB.VOLUMEAT(B3,A'+n+')',
   ['D'+n]:row.fetched_at,['E'+n]:'sha256:'+row.source_row_sha256,['F'+n]:volume===null?'Unknown':'Known'});
 }
 if(known.length!==group.known_volume_count||rows.length-known.length!==group.unknown_volume_count)throw Error('Pivot volume availability mismatch');
 cells.F3=rows.length+' selected · '+known.length+' known volume · '+(rows.length-known.length)+' unknown';
 const aggregates={};
 for(const [m,col,fn,label] of dockPivotMetrics){
  cells[col+'11']=label;
  const selected=active.some(x=>x[0]===m),isVolume=m==='known_volume_sum',value=group.values?.[m];
  if(!selected){cells[col+'12']='Not selected';continue;}
  const refs=isVolume?known.map(n=>'C'+n):rows.map((_,i)=>'B'+(i+5));
  if(isVolume&&!refs.length){if(value!==null)throw Error('Unknown volume sum must be unavailable');cells[col+'12']='Unavailable';continue;}
  const exact=dockPivotExact(value);
  if(isVolume&&!/^\d+$/.test(exact))throw Error('Invalid count aggregate');
  cells[col+'12']='='+fn+'('+refs.join(',')+')';
  aggregates[col+'12']={metric:m,expected:value,rows:isVolume?rows.filter(x=>x.volume!==null):rows,field:isVolume?'VOLUMEAT':'CLOSEAT',unit:isVolume?'reported_volume':'INR'};
 }
 if(Object.entries(cells).some(([k,v])=>typeof v!=='string'||v.length>96||/[\x00-\x1f]/.test(v)))throw Error('Pivot metadata exceeds bounded sheet cells');
 return {cells,rows,group,aggregates};
}
function dockPivotSheetChecked(reply,plan,r,settings){
 const {cells,rows,aggregates}=plan;
 if(reply?.snapshot_mode!==true||reply.live!==false||reply.execution_eligible!==false||!reply.cells||!reply.lineage||
    settings!==undefined&&replayCanonicalJSON(reply.sheet_settings??{})!==replayCanonicalJSON(settings))throw Error('Invalid pinned pivot Sheet evaluation');
 function refs(key,expected,field,unit){
  const actual=reply.lineage[key]||[];
  if(!Array.isArray(actual)||actual.length!==expected.length||expected.some(row=>actual.filter(x=>x.day===row.day&&x.fetched_at===row.fetched_at&&
    x.report_id===r.report_id&&x.evidence_sha256===r.source_evidence_sha256&&x.exchange===r.exchange&&x.symbol===r.symbol&&x.field===field&&x.unit===unit).length!==1))
   throw Error('Pivot transitive source lineage mismatch');
 }
 for(const [key,raw] of Object.entries(cells)){
  const value=reply.cells[key];
  if(value?.error!==null||typeof value.value!=='string')throw Error('Pivot Sheet cell unavailable: '+key);
  if(!raw.startsWith('=')&&(value.value!==raw||(reply.lineage[key]||[]).length))throw Error('Pivot Sheet literal or lineage changed');
 }
 for(const [i,row] of rows.entries()){
  const n=i+5,b='B'+n,c='C'+n;
  if(dockPivotExact(reply.cells[b].value)!==dockPivotExact(row.close))throw Error('Pivot close parity mismatch');
  refs(b,[row],'CLOSEAT','INR');
  if(row.volume!==null){
   if(dockPivotExact(reply.cells[c].value)!==dockPivotExact(row.volume))throw Error('Pivot count parity mismatch');
   refs(c,[row],'VOLUMEAT','reported_volume');
  }
 }
 for(const [key,agg] of Object.entries(aggregates)){
  const calc=agg.metric==='close_mean'?dockTransformSheetRounded:dockPivotExact;
  if(calc(reply.cells[key].value)!==calc(agg.expected))throw Error('Pivot aggregate Decimal parity mismatch');
  refs(key,agg.rows,agg.field,agg.unit);
 }
 if(dockPivotExact(reply.cells.F12.value)!==String(rows.length))throw Error('Pivot observation count mismatch');
 refs('F12',rows,'CLOSEAT','INR');
}
function dockPivotSheetTransfer(host,l,r,alive){
 const box=node('section',''),status=node('p',''),group=node('select',''),dest=node('select','');
 status.setAttribute('role','status');group.setAttribute('aria-label','Complete pivot group');dest.setAttribute('aria-label','Destination pivot sheet');
 box.append(node('h4','Complete pivot group → formula-backed Sheet'),node('p','Map one full group of at most six retained observations with selected close aggregates and known-only volume sum. No truncated groups or unknown-volume zero fill.'));
 if(!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l||!Array.isArray(r.pivot)||!r.pivot.length){host.append(box);return;}
 group.append(new Option('Choose full group',''),...r.pivot.map(g=>new Option(g.group+' · '+g.observations+' observations',g.group)));
 dest.append(new Option('Choose empty sheet',''),...l.panels.filter(dockTransformSheetBlank).map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 let rev=0,busy=false;
 const member=context=>context?.members?.some(m=>m.exchange===r.exchange&&m.symbol===r.symbol);
 function target(){const p=l.panels.find(x=>x.id===dest.value&&dockTransformSheetBlank(x));return p&&member(dockPanelContext(p,l))?p:null;}
 function ready(){
  if(busy||!alive()||dockCurrent()!==l||!member(l)||!target())return false;
  try{dockPivotSheetPlan(r,group.value);return true;}catch(_){return false;}
 }
 const map=dockButton('Map complete pivot group into empty sheet',async()=>{
  if(!ready())return;
  const p=target(),key=group.value,gen=epoch,rq=++rev,mutation=dockMutation,context=dockPanelContext(p,l),
   stamp=replayCanonicalJSON([p.cells||{},p.sheet_pins||[],p.sheet_settings??null,context]),settings=p.sheet_settings??undefined;
  const current=()=>gen===epoch&&rq===rev&&mutation===dockMutation&&alive()&&box.isConnected&&dockCurrent()===l&&
    dest.value===p.id&&target()===p&&group.value===key&&replayCanonicalJSON([p.cells||{},p.sheet_pins||[],p.sheet_settings??null,dockPanelContext(p,l)])===stamp;
  busy=true;map.disabled=true;status.textContent='Verifying complete pivot group, exact immutable owner receipt and Sheet aggregate lineage…';
  try{
   const plan=dockPivotSheetPlan(r,key),payload={...r};delete payload.evidence_sha256;
   const hash=await dockPivotDigest(payload),groupHash=await dockPivotDigest(plan.rows);if(!current())return;
   if(hash!==r.evidence_sha256||groupHash!==plan.group.input_rows_sha256)throw Error('Pivot group or transform digest mismatch');
   const fresh=await api('/api/workspace/labs/dataset/transform',r.scope);if(!current())return;
   if(replayCanonicalJSON(fresh)!==replayCanonicalJSON(r))throw Error('Owner transform receipt changed; run transform again');
   const body={kind:l.kind,members:context.members,cells:plan.cells,report_ids:[r.report_id],...(settings!==undefined?{sheet_settings:settings}:{})};
   const checked=await api('/api/workspace/labs/sheet/snapshot',body);if(!current())return;
   dockPivotSheetChecked(checked,plan,r,settings);
   dockStopAutosave('Autosave paused · mapped pivot group requires explicit save');
   p.cells={...plan.cells};p.sheet_pins=[r.report_id];
   const message='Mapped complete '+key+' pivot group · '+plan.rows.length+' observations · exact aggregates · save workspace explicitly.';
   status.textContent=message;dockChange();if(typeof $==='function'){const banner=$('dockStatus');if(banner)banner.textContent=message;}
  }catch(error){if(current())status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)map.disabled=!ready();}
 });
 function change(){rev++;if(!busy){
  try{dockPivotSheetPlan(r,group.value);status.textContent='Choose an empty same-instrument sheet.';}
  catch(e){status.textContent=e.message;}
 }map.disabled=!ready();}
 group.onchange=dest.onchange=change;box.append(group,dest,map,status);host.append(box);change();
}
"""

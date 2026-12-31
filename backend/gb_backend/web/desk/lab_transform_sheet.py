"""Explicit pinned formula mapping of selected calculated transform rows."""
JS = r"""
const dockTransformSheetSHA=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const dockTransformSheetUUID=x=>typeof x==='string'&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(x);
const dockTransformSheetDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
function dockTransformSheetCells(r,first,last){
 const scope=r?.scope;
 if(!r||r.version!=='daily_pinned_transform_v1'||r.live!==false||r.execution_eligible!==false||r.point_in_time_verified!==false||
    !dockTransformSheetUUID(r.report_id)||!dockTransformSheetSHA(r.source_evidence_sha256)||!dockTransformSheetSHA(r.evidence_sha256)||
    !['NSE','BSE'].includes(r.exchange)||typeof r.symbol!=='string'||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(r.symbol)||
    !scope||scope.report_id!==r.report_id||scope.report_sha256!==r.source_evidence_sha256||scope.exchange!==r.exchange||scope.symbol!==r.symbol||
    !dockTransformSheetDay(scope.start)||!dockTransformSheetDay(scope.end)||scope.start>scope.end||
    !Array.isArray(r.rows)||r.rows.length!==r.selected_observations||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||
    first<1||last<first||last>r.rows.length||last-first+1>9)
  throw Error('Choose one to nine exact transformed observations');
 const byDay=new Map(),sourceHashes=new Set();let previousDay=null;
 for(const row of r.rows){
  if(!row||!dockTransformSheetDay(row.day)||row.day<scope.start||row.day>scope.end||previousDay!==null&&row.day<=previousDay||
     !dockTransformSheetSHA(row.source_row_sha256)||sourceHashes.has(row.source_row_sha256))throw Error('Ambiguous transformed row evidence');
  previousDay=row.day;byDay.set(row.day,row.source_row_sha256);sourceHashes.add(row.source_row_sha256);
 }
 const cells={A1:'Transform receipt SHA-256',B1:'sha256:'+r.evidence_sha256,C1:'Source report SHA-256',D1:'sha256:'+r.source_evidence_sha256,
  E1:'Instrument',F1:r.exchange+':'+r.symbol,A2:'Pinned source report',B2:r.report_id,C2:'Selected transformed rows',
  D2:first+'–'+last+' of '+r.rows.length,E2:'Source / method',F2:(typeof r.source==='string'&&/^[a-z0-9_-]{1,40}$/i.test(r.source)?r.source:'Source label unavailable')+' · prior retained close change (%)',
  A3:'Observation day',B3:'Change (%)',C3:'Preceding observation day',D3:'Acquired at',E3:'Source row SHA-256',F3:'Preceding row SHA-256'};
 let prior=null;
 r.rows.slice(first-1,last).forEach((row,i)=>{
  if(!row||!dockTransformSheetDay(row.day)||row.day<scope.start||row.day>scope.end||prior!==null&&row.day<=prior||
     typeof row.fetched_at!=='string'||row.fetched_at.length>64||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(row.fetched_at)||
     !Number.isFinite(Date.parse(row.fetched_at))||!dockTransformSheetSHA(row.source_row_sha256))
   throw Error('Invalid transformed observation identity');
  const unknown=row.change_from_previous_observed_pct===null;
  if(unknown?(row.preceding_day!==null||row.preceding_row_sha256!==null):
    (typeof row.change_from_previous_observed_pct!=='string'||! /^-?\d{1,80}\.\d{8}$/.test(row.change_from_previous_observed_pct)||
     !dockTransformSheetDay(row.preceding_day)||row.preceding_day<scope.start||row.preceding_day>=row.day||!dockTransformSheetSHA(row.preceding_row_sha256)||row.preceding_row_sha256===row.source_row_sha256||
     (byDay.has(row.preceding_day)&&byDay.get(row.preceding_day)!==row.preceding_row_sha256)))
   throw Error('Invalid calculated change or predecessor evidence');
  prior=row.day;const n=i+4;
  Object.assign(cells,{['A'+n]:row.day,['B'+n]:unknown?'Unavailable':'=(GB.CLOSEAT(F1,A'+n+')/GB.CLOSEAT(F1,C'+n+')-1)*100',
   ['C'+n]:unknown?'Unavailable':row.preceding_day,['D'+n]:row.fetched_at,
   ['E'+n]:'sha256:'+row.source_row_sha256,['F'+n]:unknown?'Unavailable':'sha256:'+row.preceding_row_sha256});
 });
 if(Object.keys(cells).length>72||Object.entries(cells).some(([k,v])=>typeof v!=='string'||v.length>96||/[\x00-\x1f]/.test(v)||v.startsWith('=')&&!/^B(?:[4-9]|1[0-2])$/.test(k)))
  throw Error('Invalid literal sheet mapping');
 return cells;
}
function dockTransformSheetBlank(p){
 return !!p&&p.tool==='sheet'&&Object.keys(p.cells||{}).length===0&&(!p.sheet_pins||Array.isArray(p.sheet_pins)&&p.sheet_pins.length===0);
}
// Round the sheet's Decimal output to the transform receipt's eight-place
// display without losing precision through JavaScript's binary Number type.
function dockTransformSheetRounded(x){
 if(typeof x!=='string'||!/^[-+]?\d{1,80}(?:\.\d{1,128})?$/.test(x))throw Error('Invalid calculated change value');
 const negative=x[0]==='-',parts=x.replace(/^[-+]/,'').split('.'),frac=parts[1]||'';
 let magnitude=BigInt(parts[0])*100000000n+BigInt((frac+'00000000').slice(0,8));
 if(frac.length>8){
  const remainder=frac.slice(8),digit=remainder[0];
  if(digit>'5'||digit==='5'&&(/[1-9]/.test(remainder.slice(1))||magnitude%2n!==0n))magnitude++;
 }
 return (negative&&magnitude!==0n?'-':'')+String(magnitude/100000000n)+'.'+String(magnitude%100000000n).padStart(8,'0');
}
function dockTransformSheetChecked(reply,cells,settings,r,first,last){
 if(!reply||reply.snapshot_mode!==true||reply.live!==false||reply.execution_eligible!==false||!reply.cells||
    !reply.lineage||typeof reply.lineage!=='object'||Array.isArray(reply.lineage)||
    Object.entries(cells).some(([k,v])=>reply.cells[k]?.error!==null||typeof reply.cells[k]?.value!=='string'||
     !v.startsWith('=')&&reply.cells[k].value!==v))
  throw Error('Pinned Sheet validation did not match exact mapped cells');
 if(settings!==undefined&&replayCanonicalJSON(reply.sheet_settings??{})!==replayCanonicalJSON(settings))
  throw Error('Destination sheet settings validation did not match');
 for(let i=first-1;i<last;i++){
  const key='B'+(i-first+5),row=r.rows[i],refs=reply.lineage[key];
  if(row.change_from_previous_observed_pct===null){
   if(reply.cells[key].value!=='Unavailable'||refs?.length)throw Error('Unknown change cannot acquire source lineage');
   continue;
  }
  if(dockTransformSheetRounded(reply.cells[key].value)!==dockTransformSheetRounded(row.change_from_previous_observed_pct)||
     !Array.isArray(refs)||refs.length!==2||new Set(refs.map(x=>x.day)).size!==2||
     [row.day,row.preceding_day].some(day=>!refs.some(ref=>ref.day===day&&ref.report_id===r.report_id&&
      ref.evidence_sha256===r.source_evidence_sha256&&ref.symbol===r.symbol&&ref.exchange===r.exchange&&
      ref.field==='CLOSEAT'&&ref.unit==='INR'&&typeof ref.fetched_at==='string'&&Number.isFinite(Date.parse(ref.fetched_at))&&
      (day!==row.day||ref.fetched_at===row.fetched_at))))
   throw Error('Calculated change or exact predecessor lineage does not match');
 }
}
function dockTransformSheetTransfer(host,l,r,live){
 const box=node('section',''),status=node('p',''),dest=node('select','');
 dest.setAttribute('aria-label','Destination transform sheet');status.setAttribute('role','status');
 box.append(node('h4','Selected calculated change rows → formula-backed sheet'),
  node('p','Map up to nine exact rows into an empty sheet in this Lab. The original report is pinned; known changes are formulas with both dated source endpoints and their report lineage. Source row hashes remain visible; missing predecessors stay unavailable.'));
 if(!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l||!r.rows.length){box.append(node('p','Open an unpinned Workbench with selected observations and an empty sheet in this Lab.'));host.append(box);return;}
 const empty=l.panels.filter(dockTransformSheetBlank);
 dest.append(new Option('Choose empty destination sheet',''),...empty.map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [firstLabel,first]=dockField('First transformed row','number','1',{min:'1',max:String(r.rows.length),step:'1'});
 const [lastLabel,last]=dockField('Last transformed row','number',String(Math.min(9,r.rows.length)),{min:'1',max:String(r.rows.length),step:'1'});
 let rev=0,busy=false;
 function selection(){
  if(!first.value||!last.value||!first.checkValidity()||!last.checkValidity())throw Error('Choose a valid row range');
  return [Number(first.value),Number(last.value)];
 }
 function target(){
  const p=l.panels.find(p=>p.id===dest.value&&dockTransformSheetBlank(p));if(!p)return null;
  const context=dockPanelContext(p,l);
  if(!Array.isArray(context?.members)||!context.members.some(m=>m.exchange===r.exchange&&m.symbol===r.symbol))return null;
  return p;
 }
 function ready(){
  if(busy||!live()||dockCurrent()!==l||!Array.isArray(l.members)||!l.members.some(m=>m.exchange===r.exchange&&m.symbol===r.symbol)||!target())return false;
  try{dockTransformSheetCells(r,...selection());return true;}catch(_){return false;}
 }
 const map=dockButton('Map selected rows into empty sheet locally',async()=>{
  if(!ready())return;
  const p=target(),[a,b]=selection(),gen=epoch,req=++rev,mutation=dockMutation,id=p.id,context=dockPanelContext(p,l),
   firstRaw=first.value,lastRaw=last.value,stamp=replayCanonicalJSON(context),old=replayCanonicalJSON([p.cells||{},p.sheet_pins||[],p.sheet_settings??null]);
  const current=()=>gen===epoch&&req===rev&&mutation===dockMutation&&live()&&box.isConnected&&dockCurrent()===l&&
    dest.value===id&&target()===p&&first.value===firstRaw&&last.value===lastRaw&&
    replayCanonicalJSON([p.cells||{},p.sheet_pins||[],p.sheet_settings??null])===old&&replayCanonicalJSON(dockPanelContext(p,l))===stamp;
  busy=true;map.disabled=true;status.textContent='Verifying exact transformed receipt and destination…';
  try{
   const cells=dockTransformSheetCells(r,a,b),payload={...r};delete payload.evidence_sha256;
   const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(payload))))).map(x=>x.toString(16).padStart(2,'0')).join('');
   if(!current())return;
   if(digest!==r.evidence_sha256)throw Error('Transform receipt changed; run transform again');
   const settings=p.sheet_settings??undefined;
   const body={kind:l.kind,members:context.members,cells,report_ids:[r.report_id],...(settings!==undefined?{sheet_settings:settings}:{})};
   const checked=await api('/api/workspace/labs/sheet/snapshot',body);
   if(!current())return;
   dockTransformSheetChecked(checked,cells,settings,r,a,b);
   dockStopAutosave('Autosave paused · mapped rows require explicit save');
   p.cells={...cells};p.sheet_pins=[r.report_id];
   const message='Mapped '+(b-a+1)+' exact formula-backed rows locally · save workspace explicitly.';
   status.textContent=message;dockChange();
   if(typeof $==='function'){const banner=$('dockStatus');if(banner)banner.textContent=message;}
  }catch(e){if(current())status.textContent=e.message;}
  finally{busy=false;if(box.isConnected)map.disabled=!ready();}
 });
 function changed(){rev++;if(!busy)status.textContent='Choose an empty same-instrument sheet and one to nine rows.';map.disabled=!ready();}
 for(const c of [dest,first,last])c.onchange=c.oninput=changed;
 box.append(dest,firstLabel,lastLabel,map,status);host.append(box);changed();
}
"""

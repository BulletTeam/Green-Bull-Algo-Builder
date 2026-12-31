"""Owner-pinned matched intervals mapped to actual formula-backed research Sheet cells."""
JS = r"""
const dockCorrSheetHash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
const dockCorrSheetId=x=>typeof x==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
const dockCorrSheetDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
const dockCorrSheetKey=x=>x?.exchange+':'+x?.symbol;
const dockCorrSheetMember=(ctx,ref)=>Array.isArray(ctx?.members)&&ctx.members.some(m=>dockCorrSheetKey(m)===dockCorrSheetKey(ref));
function dockCorrSheetRows(r,first,last){
 const scope=r?.scope,rows=r?.result?.observations;
 if(!r||r.version!=='pinned_daily_relationship_v1'||r.live!==false||r.execution_eligible!==false||
    r.point_in_time_verified!==false||r.calendar_verified!==false||!dockCorrSheetHash(r.evidence_sha256)||
    !scope||!dockCorrSheetDay(scope.start)||!dockCorrSheetDay(scope.end)||scope.start>scope.end||
    !Array.isArray(rows)||rows.length!==r.result.pairs||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||
    first<1||last<first||last>rows.length||last-first+1>10)throw Error('Choose one to ten matched observation intervals');
 for(const side of ['left','right']){
  const ref=r[side],expected=scope[side];
  if(!ref||!expected||!dockCorrSheetId(ref.report_id)||!dockCorrSheetHash(ref.report_sha256)||
     !/^(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(dockCorrSheetKey(ref))||
     ['report_id','report_sha256','exchange','symbol'].some(k=>ref[k]!==expected[k]))
    throw Error('Pinned relationship source identity mismatch');
 }
 if(r.left.report_id===r.right.report_id||dockCorrSheetKey(r.left)===dockCorrSheetKey(r.right))
  throw Error('Distinct pinned relationship sources required');
 const cells={A1:'Matched receipt SHA-256',B1:'sha256:'+r.evidence_sha256,C1:'Method',D1:'Matched observed close return (%)',
  E1:'Selected intervals',F1:first+'–'+last+' of '+rows.length,
  A2:'Left instrument',B2:'Right instrument',C2:'Start observation',D2:'End observation',E2:'Left return (%)',F2:'Right return (%)'};
 let previousEnd=null;
 for(const [i,row] of rows.entries()){
  if(!row||!dockCorrSheetDay(row.start)||!dockCorrSheetDay(row.end)||row.start<scope.start||
     row.end>scope.end||row.start>=row.end||previousEnd!==null&&row.start<previousEnd)
   throw Error('Invalid matched interval identity');
  previousEnd=row.end;
  for(const side of ['left','right']){
   const endpoints=row[side+'_endpoints'],pct=row[side+'_pct'];
   if(typeof pct!=='string'||!/^[-+]?\d{1,80}\.\d{4}$/.test(pct)||!Array.isArray(endpoints)||endpoints.length!==2||
      endpoints.some((point,j)=>!point||point.day!==(j===0?row.start:row.end)||
       !dockCorrSheetHash(point.source_row_sha256)||typeof point.fetched_at!=='string'||point.fetched_at.length>64||
       !Number.isFinite(Date.parse(point.fetched_at))||
       !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(point.fetched_at))||
      endpoints[0].source_row_sha256===endpoints[1].source_row_sha256)
    throw Error('Invalid pinned return endpoint evidence');
  }
  if(i+1<first||i+1>last)continue;
  const n=i-first+4;
  Object.assign(cells,{['A'+n]:dockCorrSheetKey(r.left),['B'+n]:dockCorrSheetKey(r.right),['C'+n]:row.start,['D'+n]:row.end,
   ['E'+n]:'=(GB.CLOSEAT(A'+n+',D'+n+')/GB.CLOSEAT(A'+n+',C'+n+')-1)*100',
   ['F'+n]:'=(GB.CLOSEAT(B'+n+',D'+n+')/GB.CLOSEAT(B'+n+',C'+n+')-1)*100'});
 }
 return {cells,report_ids:[r.left.report_id,r.right.report_id]};
}
// Decimal rounding using integer arithmetic: match the correlation receipt's
// four-place display without converting a financial value to binary float.
function dockCorrSheetRounded(x){
 if(typeof x!=='string'||!/^[-+]?\d{1,80}(?:\.\d{1,128})?$/.test(x))throw Error('Invalid calculated return value');
 const minus=x[0]==='-',unsigned=x.replace(/^[-+]/,''),[ints,frac='']=unsigned.split('.');
 let n=BigInt(ints)*10000n+BigInt((frac+'0000').slice(0,4));
 if(frac.length>4){
  const discarded=frac.slice(4),first=discarded[0];
  if(first>'5'||first==='5'&&(/[1-9]/.test(discarded.slice(1))||(n%2n!==0n)))n++;
 }
 return (minus&&n!==0n?'-':'')+String(n/10000n)+'.'+String(n%10000n).padStart(4,'0');
}
function dockCorrSheetChecked(reply,mapping,r,first,last,settings){
 if(!reply||reply.snapshot_mode!==true||reply.live!==false||reply.execution_eligible!==false||
    !reply.cells||!reply.lineage||typeof reply.lineage!=='object'||Array.isArray(reply.lineage))
  throw Error('Invalid pinned Sheet validation');
 if(settings!==undefined&&replayCanonicalJSON(reply.sheet_settings??{})!==replayCanonicalJSON(settings))
  throw Error('Destination settings evidence mismatch');
 for(const [key,text] of Object.entries(mapping.cells)){
  const actual=reply.cells[key];
  if(!actual||actual.error!==null||typeof actual.value!=='string')throw Error('Mapped cell unavailable');
  if(!text.startsWith('=')&&actual.value!==text)throw Error('Mapped literal response mismatch');
 }
 for(let i=first-1;i<last;i++){
  const n=i-first+4,row=r.result.observations[i];
  for(const [side,col] of [['left','E'],['right','F']]){
   const key=col+n,source=r[side],refs=reply.lineage[key],expected=row[side+'_endpoints'];
   if(dockCorrSheetRounded(reply.cells[key].value)!==dockCorrSheetRounded(row[side+'_pct'])||
      !Array.isArray(refs)||refs.length!==2||new Set(refs.map(x=>x.day)).size!==2||
      expected.some(point=>!refs.some(ref=>ref.day===point.day&&ref.fetched_at===point.fetched_at&&
       ref.report_id===source.report_id&&ref.evidence_sha256===source.report_sha256&&
       ref.symbol===source.symbol&&ref.exchange===source.exchange&&ref.field==='CLOSEAT'&&ref.unit==='INR')))
    throw Error('Calculated return or endpoint lineage mismatch');
  }
 }
}
function dockCorrSheetBlank(p){
 return !!p&&p.tool==='sheet'&&Object.keys(p.cells||{}).length===0&&(!p.sheet_pins||Array.isArray(p.sheet_pins)&&p.sheet_pins.length===0);
}
function dockCorrelationSheetTransfer(host,l,r,live){
 // Pinned panel context can be a detached effective Lab; only map into the
 // real active authored Lab, never a stale/pinned selection object.
 if(!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l||!r.result.observations.length)return;
 const box=node('section',''),status=node('p',''),dest=node('select','');
 dest.setAttribute('aria-label','Destination matched-return sheet');status.setAttribute('role','status');
 box.append(node('h4','Matched return intervals → formula-backed sheet'),
  node('p','Map up to ten exact intervals into an empty same-Lab sheet. Both immutable reports are pinned; formulas recompute percent returns from the two dated endpoints with report lineage, not the current market. Explicitly save the workspace to retain this selection.'));
 const empty=l.panels.filter(dockCorrSheetBlank);
 dest.append(new Option('Choose empty destination sheet',''),...empty.map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [firstLabel,first]=dockField('First matched interval','number','1',{min:'1',max:String(r.result.observations.length),step:'1'});
 const [lastLabel,last]=dockField('Last matched interval','number',String(Math.min(10,r.result.observations.length)),{min:'1',max:String(r.result.observations.length),step:'1'});
 let busy=false,rev=0;
 function selection(){
  if(!first.value||!last.value||!first.checkValidity()||!last.checkValidity())throw Error('Choose a valid interval range');
  return [Number(first.value),Number(last.value)];
 }
 function target(){
  const p=l.panels.find(x=>x.id===dest.value&&dockCorrSheetBlank(x));
  if(!p)return null;
  const context=dockPanelContext(p,l);
  return dockCorrSheetMember(context,r.left)&&dockCorrSheetMember(context,r.right)?p:null;
 }
 function ready(){
  if(busy||!live()||dockCurrent()!==l||!dockCorrSheetMember(l,r.left)||!dockCorrSheetMember(l,r.right)||!target())return false;
  try{dockCorrSheetRows(r,...selection());return true;}catch(_){return false;}
 }
 const map=dockButton('Map matched intervals into empty sheet locally',async()=>{
  if(!ready())return;
  const p=target(),[a,b]=selection(),gen=epoch,req=++rev,mutation=dockMutation,id=p.id,context=dockPanelContext(p,l),
   firstRaw=first.value,lastRaw=last.value,stamp=replayCanonicalJSON(context),old=replayCanonicalJSON([p.cells||{},p.sheet_pins||[],p.sheet_settings??null]);
  const current=()=>gen===epoch&&req===rev&&mutation===dockMutation&&live()&&box.isConnected&&dockCurrent()===l&&
   dest.value===id&&target()===p&&first.value===firstRaw&&last.value===lastRaw&&
   replayCanonicalJSON([p.cells||{},p.sheet_pins||[],p.sheet_settings??null])===old&&replayCanonicalJSON(dockPanelContext(p,l))===stamp;
  busy=true;map.disabled=true;status.textContent='Verifying both immutable sources and calculated endpoint lineage…';
  try{
   const mapping=dockCorrSheetRows(r,a,b),payload={...r};delete payload.evidence_sha256;
   const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(payload))))].map(x=>x.toString(16).padStart(2,'0')).join('');
   if(!current())return;
   if(digest!==r.evidence_sha256)throw Error('Pinned relationship receipt changed; compare again');
   const settings=p.sheet_settings??undefined;
   const checked=await api('/api/workspace/labs/sheet/snapshot',{kind:l.kind,members:context.members,...mapping,
    ...(settings!==undefined?{sheet_settings:settings}:{})});
   if(!current())return;
   dockCorrSheetChecked(checked,mapping,r,a,b,settings);
   dockStopAutosave('Autosave paused · matched interval mapping requires explicit save');
   p.cells={...mapping.cells};p.sheet_pins=[...mapping.report_ids];
   const msg='Mapped '+(b-a+1)+' matched return intervals with both report pins; save workspace explicitly.';
   status.textContent=msg;dockChange();
   if(typeof $==='function'){const banner=$('dockStatus');if(banner)banner.textContent=msg;}
  }catch(e){if(current())status.textContent=e.message;}
  finally{busy=false;if(box.isConnected)map.disabled=!ready();}
 });
 function changed(){rev++;if(!busy)status.textContent='Choose an empty sheet with both sources and one to ten intervals.';map.disabled=!ready();}
 for(const c of [dest,first,last])c.onchange=c.oninput=changed;
 box.append(dest,firstLabel,lastLabel,map,status);host.append(box);changed();
}
"""

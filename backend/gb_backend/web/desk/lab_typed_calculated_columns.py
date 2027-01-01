"""Shared read-only row-wise calculated columns for exact captured typed series."""
JS=r"""
const dockCalcTypes={INR:{delta:'INR_delta',label:'Difference (INR)',ratio:true},
 reported_volume:{delta:'reported_volume_delta',label:'Difference (signed reported count)',ratio:true},
 percent:{delta:'percentage_points',label:'Endpoint return difference (percentage points)',ratio:false},
 model_IV_percent:{delta:'model_IV_percentage_points',label:'Model IV difference (percentage points)',ratio:false}};
const dockCalcFilters=['all','positive','zero','negative','unavailable'];
function dockCalcModelRows(p){
 const linked=p?.version==='linked_sheet_model_iv_series_v1';
 if(!linked&&p?.version!=='pinned_sheet_model_iv_series_v1'||!dockSheetReturnUUID(p.sheet_id)||!dockSheetReturnSHA(p.input_sha256)||
    linked&&!dockSheetReturnSHA(p.graph_evidence_sha256)||!dockSheetReturnSHA(p.evidence_sha256)||
    p.unit!=='model_IV_percent'||p.provider_reported!==false||p.point_in_time_verified!==false||p.live!==false||p.execution_eligible!==false||
    p.source_acquired_at!==null||!Array.isArray(p.rows)||!p.rows.length||p.rows.length>8||
    p.known_count!==p.rows.filter(x=>x.value!==null).length||p.unavailable_count!==p.rows.filter(x=>x.value===null).length)
  throw Error('Exact captured model-IV series required');
 const s=p.scope;
 if(!s||!dockSheetReturnUUID(s.source_report_id)||!dockSheetReturnSHA(s.source_report_sha256)||!dockSheetReturnSHA(s.archive_scope_sha256)||
    !dockSheetReturnSHA(s.contract_series_id)||!dockSheetReturnSHA(s.contract_sha256)||!dockSheetReturnDay(s.expiry)||!dockSheetReturnDay(s.day)||
    !['CE','PE'].includes(s.option_type)||typeof s.underlying!=='string'||! /^[A-Z][A-Z0-9_]{0,15}$/.test(s.underlying)||
    s.year_basis!==365||s.dividend_yield_assumed_zero!==true||!dockIvSeriesStamp(s.nominal_expiry_cutoff_ist)||
    Number(dockIvSeriesDecimal(s.risk_free_rate_pct))<-10||Number(s.risk_free_rate_pct)>30)
  throw Error('Captured model-IV assumptions or source unavailable');
 let prev=null,col=null,rowStart=null;const ids=new Set();
 const rows=p.rows.map((r,i)=>{
  const m=typeof r.cell==='string'&&/^([A-F])([1-9]|1[0-2])$/.exec(r.cell),known=r.value!==null;
  if(!m||i&&m[1]!==col||i&&Number(m[2])!==rowStart+i||
     !dockSheetReturnUUID(r.report_id)||ids.has(r.report_id)||!dockSheetReturnSHA(r.report_sha256)||
     !dockSheetReturnSHA(r.option_row_sha256)||!dockSheetReturnSHA(r.spot_row_sha256)||!dockSheetReturnSHA(r.cell_source_sha256)||!dockSheetReturnSHA(r.source_batch_sha256)||
     r.source_acquired_at!==null||!Number.isSafeInteger(r.close_ms)||r.close_ms<=0||r.close_ms%60000||
     prev!==null&&r.close_ms<=prev||!dockIvSeriesStamp(r.closed_at)||Date.parse(r.closed_at)!==r.close_ms||r.closed_at.slice(0,10)!==s.day||
     !Number.isSafeInteger(r.remaining_seconds)||r.remaining_seconds!==(Date.parse(s.nominal_expiry_cutoff_ist)-r.close_ms)/1000||
     known&&(r.state!=='model_implied_from_matched_close'||Number(dockIvSeriesDecimal(r.value))<=.5||Number(r.value)>=400)||
     !known&&r.state!=='unavailable_expired_or_model_bounds')throw Error('Captured model-IV row identity or state mismatch');
  if(!i){col=m[1];rowStart=Number(m[2]);}ids.add(r.report_id);prev=r.close_ms;
  const path=linked?r.path:[{sheet_id:p.sheet_id,cell:r.cell,input_sha256:p.input_sha256}];
  if(!Array.isArray(path)||path.length<(linked?2:1)||path.length>33||path[0].sheet_id!==p.sheet_id||path[0].cell!==r.cell||
     path.some(x=>!dockSheetReturnUUID(x.sheet_id)||!/^[A-F](?:[1-9]|1[0-2])$/.test(x.cell)||!dockSheetReturnSHA(x.input_sha256)||
       linked&&!dockSheetReturnSHA(x.context_sha256))||new Set(path.map(x=>x.sheet_id+':'+x.cell)).size!==path.length)
   throw Error('Captured model-IV graph path invalid');
  return {index:i+1,cell:r.cell,day:s.day,closed_at:r.closed_at,close_ms:r.close_ms,start:null,value:r.value,state:r.state,unit:p.unit,path,
   refs:[{report_id:r.report_id,evidence_sha256:r.report_sha256,source_report_id:s.source_report_id,source_report_sha256:s.source_report_sha256,
    source_archive_sha256:s.archive_scope_sha256,contract_series_id:s.contract_series_id,source_batch_sha256:r.source_batch_sha256,
    option_row_sha256:r.option_row_sha256,spot_row_sha256:r.spot_row_sha256,cell_source_sha256:r.cell_source_sha256,source_acquired_at:null,
    assumptions:{rate_pct:s.risk_free_rate_pct,nominal_expiry_cutoff_ist:s.nominal_expiry_cutoff_ist,remaining_seconds:r.remaining_seconds,year_basis:365,dividend_yield_assumed_zero:true}}],original:r};
 });
 return {rows,id:p.sheet_id,input:p.input_sha256,model:true,scope:s};
}
function dockCalcDifference(current,prior){
 const a=dockTypedPivotDecimal(current),b=dockTypedPivotDecimal(prior),scale=Math.max(a.scale,b.scale),
  n=a.n*10n**BigInt(scale-a.scale)-b.n*10n**BigInt(scale-b.scale);
 return dockTypedPivotFormat(n,scale);
}
function dockCalcRatio(current,prior){
 const a=dockTypedPivotDecimal(current),b=dockTypedPivotDecimal(prior);
 if(b.n<=0n)return null;
 const neg=a.n<0n,abs=neg?-a.n:a.n,numer=abs*10n**BigInt(b.scale+8),den=b.n*10n**BigInt(a.scale);
 let q=numer/den;const rem=numer%den;
 if(rem*2n>den||rem*2n===den&&q%2n===1n)q++;
 return dockTypedPivotFormat(neg?-q:q,8,true);
}
function dockCalcKeep(row,filter){
 if(filter==='all')return true;
 if(row.value===null)return filter==='unavailable';
 if(filter==='unavailable')return false;
 const n=dockTypedPivotDecimal(row.value).n;
 return filter==='zero'?n===0n:filter==='positive'?n>0n:n<0n;
}
async function dockTypedCalcProject(p,digest,first,last,operation,filter,current){
 const type=dockCalcTypes[p?.unit];
 if(!type||!dockSheetReturnSHA(digest)||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||
    !['difference','ratio'].includes(operation)||operation==='ratio'&&!type.ratio||!dockCalcFilters.includes(filter))
  throw Error('Choose an allowed typed calculated column and exact selected captured range');
 const isModel=p.unit==='model_IV_percent',checked=isModel?dockCalcModelRows(p):dockTypedPivotRows(p);
 if(last>checked.rows.length)throw Error('Selected calculated range exceeds captured rows');
 const payload=isModel?{...p}:p;if(isModel){delete payload.evidence_sha256;if(p.evidence_sha256!==digest)throw Error('Captured model series digest mismatch');}
 if(await dockSheetReturnDigest(payload)!==digest)throw Error('Captured source series digest mismatch');
 if(!current())return null;
 const members=[];
 for(const row of checked.rows.slice(first-1,last)){
  const {original,...copy}=row,member={...copy,captured_row_sha256:await dockSheetReturnDigest(original)};
  if(!current())return null;members.push(member);
 }
 const rows=[];
 for(const [i,m] of members.entries()){
  const previous=i?members[i-1]:null;
  const gap=previous?(isModel?(m.close_ms-previous.close_ms)/60000:(Date.parse(m.day)-Date.parse(previous.day))/86400000):null;
  let value=null,reason=null;
  if(!previous)reason='first_selected_row_has_no_prior';
  else if(previous.value===null||m.value===null)reason='unavailable_selected_operand';
  else if(isModel&&gap!==1)reason='retained_minute_gap';
  else if(operation==='ratio'){
   value=dockCalcRatio(m.value,previous.value);if(value===null)reason='prior_not_positive';
  }else value=dockCalcDifference(m.value,previous.value);
  const row={index:m.index,cell:m.cell,day:m.day,closed_at:m.closed_at??null,
   axis:isModel?m.close_ms/60000:Date.parse(m.day)/86400000,gap,gap_unit:isModel?'retained_minutes':'calendar_days',
   value,reason,prior:previous,current:m};
  rows.push({...row,derived_row_sha256:await dockSheetReturnDigest(row)});if(!current())return null;
 }
 const pOut={version:'captured_typed_calculated_column_v1',source_series_sha256:digest,source_input_sha256:checked.input,
  source_graph_sha256:p.graph_evidence_sha256??null,sheet_id:checked.id,source_unit:p.unit,
  source_scope:isModel?checked.scope:{instrument:p.instrument,report_id:p.report_id,report_sha256:p.report_sha256},
  operation,unit:operation==='ratio'?'dimensionless_ratio':type.delta,selection:{first,last,filter},selected_count:rows.length,
  known_count:rows.filter(x=>x.value!==null).length,unavailable_count:rows.filter(x=>x.value===null).length,
  rows,visible_indices:rows.filter(x=>dockCalcKeep(x,filter)).map(x=>x.index),
  method:'One explicit calculated column using the immediately prior original row inside this selected retained range. No lookback outside selection or bridge across unavailable operands; model IV requires adjacent retained minutes. Daily gaps are calendar differences, not exchange session coverage. Difference is exact Decimal; ratio is current/prior with positive denominator, rounded half-even to 8 Decimal places. Endpoint return/IV differences are percentage-point changes, not compounded return, provider IV, forecast or quote. Filter changes visibility only.',
  calendar_verified:false,point_in_time_verified:false,live:false,execution_eligible:false};
 return {...pOut,evidence_sha256:await dockSheetReturnDigest(pOut)};
}
function dockCalcRender(host,r){
 const label=r.operation==='ratio'?'Current / prior (dimensionless ratio)':dockCalcTypes[r.source_unit].label,
  visible=r.rows.filter(x=>r.visible_indices.includes(x.index));
 host.append(node('h4',label),node('p',r.method),node('p',r.selected_count+' selected · '+r.known_count+' known · '+r.unavailable_count+' unavailable · '+visible.length+' visible'),
  node('p','Captured source SHA-256 '+r.source_series_sha256+' · input '+r.source_input_sha256+(r.source_graph_sha256?' · graph '+r.source_graph_sha256:'')),
  node('p','Calculated column SHA-256 '+r.evidence_sha256+' · plotting coordinates approximate; exact Decimal values retained.'));
 if(visible.some(row=>row.value!==null))dockNumericChart(host,visible.map(row=>({...row,minute:row.axis,close_time:row.closed_at??row.day})),[[label,row=>row.value]],'Captured typed calculated column — '+label);
 else host.append(node('p','No visible known calculated values; chart withheld.'));
 const member=m=>m?m.cell+' · '+(m.closed_at??m.day)+' · '+(m.value??'Unavailable')+' · '+m.captured_row_sha256:'Not selected';
 labTable(host,['Original row','Current cell / value / row SHA-256','Immediately prior selected cell / value / row SHA-256','Retained gap','Exact calculated value','Unit','State','Result row SHA-256'],
  visible.map(x=>[x.index,member(x.current),member(x.prior),x.gap===null?'Unavailable':x.gap+' '+x.gap_unit,x.value??'Unavailable',r.unit,x.reason??'Calculated',x.derived_row_sha256]));
 for(const row of visible){
  const details=node('details','');details.append(node('summary','Exact source lineage · '+row.cell));
  labTable(details,['Operand','Cell path / input hashes','Exact immutable source references'],
   [row.prior,row.current].flatMap((m,i)=>m?[[i===0?'Prior':'Current',m.path.map(x=>x.sheet_id+' '+x.cell+' '+x.input_sha256+(x.context_sha256?' '+x.context_sha256:'')).join(' → '),
    m.refs.map(ref=>replayCanonicalJSON(ref)).join(' | ')]]:[]));host.append(details);
 }
}
function dockTypedCalcView(host,p,digest,capturedCurrent){
 const type=dockCalcTypes[p?.unit];if(!type)return;
 const box=node('section',''),out=node('div',''),status=node('p','');status.setAttribute('role','status');
 box.append(node('h4','Captured typed range → calculated column'),node('p','Choose a retained-row difference or allowed ratio and explicit range. Missing operands remain unavailable; no source edits.'));
 const [aLabel,a]=dockField('First calculated source row','number','1',{min:'1',max:String(p.rows.length),step:'1'}),
  [bLabel,b]=dockField('Last calculated source row','number',String(p.rows.length),{min:'1',max:String(p.rows.length),step:'1'}),
  [opLabel,op]=dockChoice('Typed calculated operation',[['difference',type.label],...(type.ratio?[['ratio','Current / prior ratio']]:[])],'difference'),
  [filterLabel,filter]=dockChoice('Calculated result filter',[['all','All selected results'],['positive','Positive'],['zero','Zero'],['negative','Negative'],['unavailable','Unavailable']],'all');
 let rev=0,busy=false,retired=false;
 function clear(){rev++;retired=true;out.replaceChildren();status.textContent='Captured source changed; capture again before calculating.';button.disabled=true;}
 function changed(){rev++;out.replaceChildren();if(!retired)status.textContent='Selection changed; calculate again.';}
 const button=dockButton('Calculate selected typed column',async()=>{
  if(busy||retired)return;if(!capturedCurrent()){clear();return;}changed();
  const req=rev,selected=[a.value,b.value,op.value,filter.value],
   current=()=>!retired&&req===rev&&box.isConnected&&capturedCurrent()&&replayCanonicalJSON(selected)===replayCanonicalJSON([a.value,b.value,op.value,filter.value]);
  busy=true;button.disabled=true;status.textContent='Checking exact captured source digest, prior operands and unit…';
  try{
   if(!a.checkValidity()||!b.checkValidity())throw Error('Choose valid selected source row numbers');
   const r=await dockTypedCalcProject(p,digest,Number(a.value),Number(b.value),op.value,filter.value,current);
   if(!r||!current())return;dockCalcRender(out,r);status.textContent=r.selected_count+' selected rows · exact '+r.unit+' calculated column · no source edits.';
  }catch(e){if(current())status.textContent=e.message;}finally{busy=false;if(box.isConnected)button.disabled=retired||!capturedCurrent();}
 });
 a.oninput=b.oninput=op.onchange=filter.onchange=changed;
 box.append(aLabel,bLabel,opLabel,filterLabel,button,status,out);host.append(box);
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);dockTypedPivotViews.add({box,clear});
}
"""

"""Read-only grouped pivot of a captured exact typed Sheet series."""
from .lab_typed_calculated_columns import JS as CALCULATED_COLUMNS_JS
JS=r"""
const dockTypedPivotViews=new Set();
function dockTypedPivotInvalidateAll(){
 for(const view of dockTypedPivotViews){if(view.box.isConnected)view.clear();else dockTypedPivotViews.delete(view);}
}
const dockTypedPivotUnits={INR:[['mean','Arithmetic mean close (INR)'],['min','Minimum close (INR)'],['max','Maximum close (INR)']],
 percent:[['mean','Arithmetic mean endpoint return (%)'],['min','Minimum endpoint return (%)'],['max','Maximum endpoint return (%)']],
 reported_volume:[['sum','Known reported volume sum (count)']]};
function dockTypedPivotDecimal(v){
 if(typeof v!=='string'||! /^[-+]?\d{1,80}(?:\.\d{1,128})?$/.test(v))throw Error('Invalid typed Decimal');
 const [a,b='']=v.replace(/^[-+]/,'').split('.');return {n:BigInt(a+b)*(v.startsWith('-')?-1n:1n),scale:b.length};
}
function dockTypedPivotFormat(n,scale,fixed=false){
 const negative=n<0n,raw=String(negative?-n:n).padStart(scale+1,'0');
 const a=scale?raw.slice(0,-scale):raw,b=scale?raw.slice(-scale):'';
 const tail=fixed?b:b.replace(/0+$/,'');return (negative?'-':'')+a+(tail?'.'+tail:'');
}
function dockTypedPivotAggregate(values,unit){
 if(!values.length)return Object.fromEntries(dockTypedPivotUnits[unit].map(([k])=>[k,null]));
 const decimals=values.map(dockTypedPivotDecimal);
 if(unit==='reported_volume'){
  if(decimals.some(v=>v.scale||v.n<0n))throw Error('Reported volume must be a nonnegative exact count');
  return {sum:String(decimals.reduce((a,v)=>a+v.n,0n))};
 }
 const scale=Math.max(...decimals.map(v=>v.scale)),ns=decimals.map(v=>v.n*10n**BigInt(scale-v.scale));
 if(unit==='INR'&&ns.some(n=>n<=0n))throw Error('Stored close must be positive INR');
 const sum=ns.reduce((a,n)=>a+n,0n),abs=sum<0n?-sum:sum,den=BigInt(ns.length)*10n**BigInt(scale),numer=abs*100000000n;
 let mean=numer/den;const rem=numer%den;
 if(rem*2n>den||rem*2n===den&&mean%2n===1n)mean++;
 return {mean:dockTypedPivotFormat(sum<0n?-mean:mean,8,true),
  min:dockTypedPivotFormat(ns.reduce((a,n)=>n<a?n:a),scale),max:dockTypedPivotFormat(ns.reduce((a,n)=>n>a?n:a),scale)};
}
function dockTypedPivotRows(p){
 const linked=p?.version==='linked_sheet_typed_series_v1',returns=p?.version==='pinned_sheet_return_series_v1',
  measure=p?.version==='pinned_sheet_measure_series_v1',id=linked?p?.target_sheet_id:p?.sheet_id,
  input=linked?p?.graph_input_sha256:p?.source_input_sha256;
 if(!linked&&!returns&&!measure||!dockSheetReturnUUID(id)||!dockSheetReturnSHA(input)||
    linked&&!dockSheetReturnSHA(p.graph_evidence_sha256)||!dockSheetReturnUUID(p.report_id)||!dockSheetReturnSHA(p.report_sha256)||
    typeof p.instrument!=='string'||! /^(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(p.instrument)||
    !Object.hasOwn(dockTypedPivotUnits,p.unit)||p.live!==false||p.execution_eligible!==false||p.point_in_time_verified!==false||p.calendar_verified!==false||
    returns&&p.unit!=='percent'||(linked||measure)&&({close:'INR',volume:'reported_volume',return:'percent'}[p.mode]!==p.unit)||
    measure&&p.mode==='return'||!Array.isArray(p.rows)||p.rows.length<1||p.rows.length>12||
    !/^[A-F]$/.test(p.column)||!Number.isSafeInteger(p.first_row)||!Number.isSafeInteger(p.last_row)||
    p.first_row<1||p.last_row>12||p.last_row-p.first_row+1!==p.rows.length)throw Error('Unsupported captured typed series scope');
 const [exchange,symbol]=p.instrument.split(':'),field=p.unit==='reported_volume'?'VOLUMEAT':'CLOSEAT',refUnit=p.unit==='reported_volume'?'reported_volume':'INR';
 let previous=null;
 const rows=p.rows.map((row,i)=>{
  const day=returns?row.end:row.day,state=returns?'observed':row.state,known=state==='observed',start=p.unit==='percent'?row.start:null;
  if(row.unit!==p.unit||row.cell!==p.column+(p.first_row+i)||!dockSheetReturnDay(day)||previous!==null&&day<=previous||
    p.unit==='percent'&&(!known||!dockSheetReturnDay(start)||start>=day||previous!==null&&start<previous)||
    !known&&!['observation_absent_in_pinned_report','reported_volume_field_absent','reported_volume_null'].includes(state)||
    !known&&(row.value!==null||state!=='observation_absent_in_pinned_report'&&p.unit!=='reported_volume'))
   throw Error('Captured row identity, state or unit mismatch');
  previous=day;
  if(known){
   const n=dockTypedPivotDecimal(row.value);
   if(p.unit==='INR'&&n.n<=0n||p.unit==='reported_volume'&&(n.n<0n||n.scale))throw Error('Captured measure units mismatch');
  }
  const refs=linked?row.sources:returns?row.lineage:[row.source],days=p.unit==='percent'?[start,day]:[day];
  if(!Array.isArray(refs)||refs.length!==days.length||days.some(d=>refs.filter(x=>x&&x.day===d&&x.exchange===exchange&&x.symbol===symbol&&
    x.report_id===p.report_id&&x.evidence_sha256===p.report_sha256&&x.field===field&&x.unit===refUnit&&
    (known||state!=='observation_absent_in_pinned_report'?typeof x.fetched_at==='string'&&
     /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(x.fetched_at)&&Number.isFinite(Date.parse(x.fetched_at)):x.fetched_at===null)).length!==1))
   throw Error('Captured row immutable source lineage mismatch');
  const path=linked?row.path:[{sheet_id:id,cell:row.cell,input_sha256:input}];
  if(!Array.isArray(path)||path.length< (linked?2:1)||path.length>33||path[0].sheet_id!==id||path[0].cell!==row.cell||
    path.some(x=>!dockSheetReturnUUID(x.sheet_id)||!/^[A-F](?:[1-9]|1[0-2])$/.test(x.cell)||!dockSheetReturnSHA(x.input_sha256))||
    new Set(path.map(x=>x.sheet_id+':'+x.cell)).size!==path.length)throw Error('Captured linked cell path invalid');
  return {index:i+1,cell:row.cell,day,start,value:row.value,state,unit:p.unit,path,refs,original:row};
 });
 return {rows,id,input};
}
async function dockTypedPivotProject(p,digest,first,last,groupBy,metric,current){
 if(!dockSheetReturnSHA(digest)||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||
    !['month','all'].includes(groupBy)||!Object.hasOwn(dockTypedPivotUnits,p?.unit)||!dockTypedPivotUnits[p.unit].some(([k])=>k===metric))
  throw Error('Choose valid exact captured interval, group and typed metric');
 const checked=dockTypedPivotRows(p);
 if(last>checked.rows.length)throw Error('Selected interval exceeds exact captured rows');
 if(await dockSheetReturnDigest(p)!==digest)throw Error('Captured source series digest mismatch');
 if(!current())return null;
 const by=new Map(),selected=[];
 for(const row of checked.rows.slice(first-1,last)){
  const {original,...copy}=row,member={...copy,captured_row_sha256:await dockSheetReturnDigest(original)};
  if(!current())return null;
  selected.push(member);const key=groupBy==='all'?'all':row.day.slice(0,7);
  if(!by.has(key))by.set(key,[]);by.get(key).push(member);
 }
 const groups=[];
 for(const [key,members] of by){
  const known=members.filter(x=>x.state==='observed'),missing=members.filter(x=>x.state==='observation_absent_in_pinned_report').length;
  const group={group:key,first_day:members[0].day,last_day:members.at(-1).day,selected_count:members.length,known_count:known.length,
   absent_observations:missing,unreported_measures:members.length-known.length-missing,
   values:dockTypedPivotAggregate(known.map(x=>x.value),p.unit),members};
  groups.push({...group,group_sha256:await dockSheetReturnDigest(group)});if(!current())return null;
 }
 const result={version:'captured_typed_series_pivot_v1',source_series_sha256:digest,source_input_sha256:checked.input,
  source_graph_sha256:p.graph_evidence_sha256??null,sheet_id:checked.id,report_id:p.report_id,report_sha256:p.report_sha256,instrument:p.instrument,
  unit:p.unit,selection:{first,last,group_by:groupBy,chart_metric:metric},selected_count:selected.length,groups,
  method:'Selected captured rows only; group by observation/end month or all. Arithmetic mean rounded to 8 Decimal places, half-even; not compounded, annualized or full-session returns. Known volume sum excludes unavailable counts; no zero filling.',
  calendar_verified:false,point_in_time_verified:false,live:false,execution_eligible:false};
 return {...result,evidence_sha256:await dockSheetReturnDigest(result)};
}
function dockTypedSeriesPivot(host,p,digest,capturedCurrent){
 const box=node('section',''),out=node('div',''),status=node('p','');status.setAttribute('role','status');
 box.append(node('h4','Captured typed range → grouped pivot'),node('p','Select a subset of this exact captured series. Grouped results contain only these cells and their immutable source lineage; no latest prices or source edits.'));
 const [aLabel,a]=dockField('First captured pivot row','number','1',{min:'1',max:String(p.rows.length),step:'1'});
 const [bLabel,b]=dockField('Last captured pivot row','number',String(p.rows.length),{min:'1',max:String(p.rows.length),step:'1'});
 const [groupLabel,group]=dockChoice('Captured pivot group',[['all','All selected rows'],['month','Observed or endpoint month']],'all');
 group.setAttribute('aria-label','Captured pivot group');
 const options=dockTypedPivotUnits[p.unit],[metricLabel,metric]=dockChoice('Captured pivot chart metric',options,options[0][0]);
 metric.setAttribute('aria-label','Captured pivot chart metric');
 let rev=0,busy=false,retired=false;
 function clear(){rev++;retired=true;out.replaceChildren();status.textContent='Captured range changed; capture again before grouping.';button.disabled=true;}
 function changed(){rev++;out.replaceChildren();if(!retired)status.textContent='Selection changed; group again.';}
 const button=dockButton('Group selected captured typed rows',async()=>{
  if(busy||retired)return;
  if(!capturedCurrent()){clear();return;}changed();const request=rev,selection=[a.value,b.value,group.value,metric.value];
  const current=()=>!retired&&request===rev&&box.isConnected&&capturedCurrent()&&replayCanonicalJSON(selection)===replayCanonicalJSON([a.value,b.value,group.value,metric.value]);
  busy=true;button.disabled=true;status.textContent='Checking captured digest and exact selected row lineage…';
  try{
   if(!a.checkValidity()||!b.checkValidity())throw Error('Select valid captured row numbers');
   const result=await dockTypedPivotProject(p,digest,Number(a.value),Number(b.value),group.value,metric.value,current);
   if(!result||!current())return;
   const label=options.find(([k])=>k===metric.value)[1],rows=result.groups;
   status.textContent=result.selected_count+' captured rows · '+rows.length+' groups · '+result.unit+' · snapshot only';
   out.append(node('p',result.method),node('p','Source series '+result.source_series_sha256+' · report '+result.report_id+' · SHA-256 '+result.report_sha256),
    node('p','Input '+result.source_input_sha256+(result.source_graph_sha256?' · graph '+result.source_graph_sha256:'')),
    node('p','Grouped pivot SHA-256 '+result.evidence_sha256+' · chart coordinates approximate; exact Decimal values retained in table.'));
   if(rows.some(g=>g.values[metric.value]!==null))
    dockNumericChart(out,rows.map(g=>({...g,day:g.last_day,minute:Date.parse(g.last_day)/86400000})),[[label,g=>g.values[metric.value]]],'Captured typed pivot — '+label);
   else out.append(node('p','No known selected values; aggregate and chart unavailable.'));
   labTable(out,['Group','First / last selected day','Selected','Known','Absent observation','Unreported measure',...options.map(x=>x[1]),'Group SHA-256','Exact member cells and source lineage'],
    rows.map(g=>[g.group,g.first_day+' / '+g.last_day,g.selected_count,g.known_count,g.absent_observations,g.unreported_measures,
     ...options.map(([k])=>g.values[k]??'Unavailable'),g.group_sha256,g.members.map(m=>m.cell+' '+m.day+' '+m.state+' · '+m.captured_row_sha256+' · '+m.path.map(x=>x.sheet_id+' '+x.cell+' '+x.input_sha256).join(' → ')+' · '+m.refs.map(x=>x.day+' '+x.evidence_sha256+(x.fetched_at?' acquired '+x.fetched_at:' no acquisition')).join(' | ')).join(' ; ')]));
  }catch(error){if(current())status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)button.disabled=retired||!capturedCurrent();}
 });
 a.oninput=b.oninput=group.onchange=metric.onchange=changed;
 box.append(aLabel,bLabel,groupLabel,metricLabel,button,status,out);host.append(box);
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);
 dockTypedPivotViews.add({box,clear});
 dockTypedCalcView(host,p,digest,capturedCurrent);
}
""" + CALCULATED_COLUMNS_JS

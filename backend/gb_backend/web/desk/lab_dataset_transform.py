"""Explicit, read-only grouped/pivot view of a privately stored dataset."""
from .lab_scan_dataset import JS as SCAN_DATASET_JS
from .lab_dataset_correlation import JS as CORRELATION_JS
from .lab_transform_sheet import JS as TRANSFORM_SHEET_JS
from .lab_pivot_sheet import JS as PIVOT_SHEET_JS
from .lab_sheet_return_workbench import JS as SHEET_RETURN_WORKBENCH_JS
from .lab_sheet_measure_workbench import JS as SHEET_MEASURE_WORKBENCH_JS
from .lab_linked_sheet_series_workbench import JS as LINKED_SHEET_SERIES_WORKBENCH_JS
from .lab_model_iv_workbench import JS as MODEL_IV_WORKBENCH_JS
from .lab_linked_iv_workbench import JS as LINKED_IV_WORKBENCH_JS
JS=r"""
function dockDatasetTransform(host,l){
 const box=node('section',''),out=node('div',''),status=node('p','');
 status.setAttribute('role','status');box.append(node('h4','Pinned dataset filter & pivot'),node('p','Analyze an exact owned daily snapshot. No write to the source, no latest-data substitution.'));
 const [startLabel,start]=dockField('Transform first observation','date',''),[endLabel,end]=dockField('Transform last observation','date','');
 const [minLabel,min]=dockField('Minimum close (optional)','number','',{min:'0',step:'any'});
 const [maxLabel,max]=dockField('Maximum close (optional)','number','',{min:'0',step:'any'});
 const [volLabel,vol]=dockChoice('Volume availability',[['all','All'],['known','Known only'],['unknown','Unknown only']],'all');
 const [groupLabel,group]=dockChoice('Pivot group',[['month','Observed month'],['all','All selected rows']],'month');group.setAttribute('aria-label','Pivot group');
 const columns=[['close_mean','Mean close'],['close_min','Minimum close'],['close_max','Maximum close'],['known_volume_sum','Known volume sum'],['change_mean_pct','Mean observed change (%)']];
 const fields=columns.map(([key,label])=>{const c=node('input','');c.type='checkbox';c.checked=true;c.setAttribute('aria-label',label);const h=node('label',label);h.prepend(c);return {key,label,c,h};});
 let rev=0;
 const invalidate=()=>{rev++;out.replaceChildren();status.textContent='Inputs changed; transform again.';};
 const picker=dockReportPicker(box,async(id)=>{
  const gen=epoch,req=++rev,scope={start:start.value,end:end.value,min_close:min.value||null,max_close:max.value||null,volume_state:vol.value,group_by:group.value,metrics:fields.filter(x=>x.c.checked).map(x=>x.key)};
  const alive=()=>gen===epoch&&req===rev&&host.isConnected&&picker.select.value===id;
  out.replaceChildren();status.textContent='Validating exact private snapshot…';
  try{
   if(!scope.start||!scope.end||scope.start>scope.end||!scope.metrics.length||!min.checkValidity()||!max.checkValidity())throw Error('Select valid date range, numeric limits and pivot columns');
   const receipt=await api('/api/workspace/research/read',{report_id:id});if(!alive())return;
   const r=receipt.report,key=r?.exchange+':'+r?.symbol;
   if(receipt.private!==true||receipt.report_id!==id||!/^[0-9a-f]{64}$/.test(receipt.evidence_sha256||'')||r.timeframe!=='daily'||!l.members.some(m=>m.exchange+':'+m.symbol===key))throw Error('Private stored dataset outside selected scope');
   const request={...scope,report_id:id,report_sha256:receipt.evidence_sha256,exchange:r.exchange,symbol:r.symbol};
   const result=await api('/api/workspace/labs/dataset/transform',request);if(!alive())return;
   if(result.report_id!==id||result.source_evidence_sha256!==receipt.evidence_sha256||result.live!==false||result.execution_eligible!==false||result.point_in_time_verified!==false||
      result.exchange!==r.exchange||result.symbol!==r.symbol||replayCanonicalJSON(result.scope)!==replayCanonicalJSON(request)||!Array.isArray(result.rows)||!Array.isArray(result.pivot)||
      result.selected_observations!==result.rows.length||!/^[a-f0-9]{64}$/.test(result.evidence_sha256||''))throw Error('Invalid transform evidence scope');
   const payload={...result};delete payload.evidence_sha256;
   const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(payload))))).map(x=>x.toString(16).padStart(2,'0')).join('');
   if(!alive())return;if(digest!==result.evidence_sha256)throw Error('Transform evidence digest mismatch');
   const names=scope.metrics.map(k=>columns.find(x=>x[0]===k)[1]+' ('+result.units[k]+')');
   status.textContent=result.selected_observations+' of '+result.source_observations+' retained observations selected · source '+result.source_evidence_sha256;
   out.append(node('p',result.method));
   labTable(out,['Group','Rows','Known volume','Unknown volume','Known changes',...names,'Source days','Group receipt'],result.pivot.map(g=>[g.group,g.observations,g.known_volume_count,g.unknown_volume_count,g.known_change_count,...scope.metrics.map(k=>g.values[k]),g.source_days.join(', '),g.input_rows_sha256]));
   if(result.rows.length){
    // The renderer breaks timed series at absent calendar observations.
    // Chart coordinates are a separate view, not part of the sealed receipt.
    dockNumericChart(out,result.rows.map(x=>({...x,minute:Date.parse(x.day+'T00:00:00Z')/86400000})),[['Stored close',x=>x.close]],'Filtered exact stored closes');
    labTable(out,['Date','Close','Volume','Prior-observed change (%)','Prior observation','Acquired','Source row SHA-256'],result.rows.map(x=>[x.day,x.close,x.volume,x.change_from_previous_observed_pct,x.preceding_day,x.fetched_at,x.source_row_sha256]));
   }else out.append(node('p','No retained observations match these explicit filters.'));
   out.append(dockButton('Export exact filter/pivot receipt',()=>{if(alive())dockDownload('greenbull-dataset-transform.json',replayCanonicalJSON(result));}));
   dockTransformSheetTransfer(out,l,result,alive);
   dockPivotSheetTransfer(out,l,result,alive);
  }catch(e){if(alive())status.textContent=e.message;}
 },x=>x.timeframe==='daily'&&l.members.some(m=>m.exchange===x.exchange&&m.symbol===x.symbol));
 picker.select.onchange=invalidate;
 for(const c of [start,end,min,max,vol,group,...fields.map(x=>x.c)])c.oninput=c.onchange=invalidate;
 const controls=node('div','');controls.className='dock-controls';controls.append(startLabel,endLabel,minLabel,maxLabel,volLabel,groupLabel);
 box.append(controls,...fields.map(x=>x.h),dockButton('Transform saved dataset',picker.choose),status,out);host.append(box);
 if(Array.isArray(l.panels))dockScanDatasetTransfer(host,l);
 if(l.members.length>=2)dockPinnedDatasetCorrelation(host,l);
 dockPinnedSheetReturnWorkbench(host,l);
 dockPinnedSheetMeasureWorkbench(host,l);
 dockLinkedSheetSeriesWorkbench(host,l);
 dockPinnedModelIvWorkbench(host,l);
 dockLinkedModelIvWorkbench(host,l);
}
"""
JS+=LINKED_IV_WORKBENCH_JS+MODEL_IV_WORKBENCH_JS+SCAN_DATASET_JS+CORRELATION_JS+TRANSFORM_SHEET_JS+PIVOT_SHEET_JS+SHEET_RETURN_WORKBENCH_JS+SHEET_MEASURE_WORKBENCH_JS+LINKED_SHEET_SERIES_WORKBENCH_JS

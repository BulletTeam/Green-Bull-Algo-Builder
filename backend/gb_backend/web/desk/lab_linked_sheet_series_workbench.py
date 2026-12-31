"""Read-only typed series capture through exact pure same-Lab Sheet graph links."""
JS = r"""
const dockLinkedSeriesLink=/^=GB\.CELL\("([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})","([A-F](?:[1-9]|1[0-2]))"\)$/;
const dockLinkedSeriesMeasure=/^=GB\.(CLOSEAT|VOLUMEAT)\(([A-F](?:[1-9]|1[0-2])),([A-F](?:[1-9]|1[0-2]))\)$/;
const dockLinkedSeriesReturn=/^=\(GB\.CLOSEAT\(([A-F](?:[1-9]|1[0-2])),([A-F](?:[1-9]|1[0-2]))\)\/GB\.CLOSEAT\(([A-F](?:[1-9]|1[0-2])),([A-F](?:[1-9]|1[0-2]))\)-1\)\*100$/;
const dockLinkedSeriesEligible=p=>p?.tool==='sheet'&&dockSheetReturnUUID(p.id)&&Object.values(p.cells||{}).some(v=>typeof v==='string'&&dockLinkedSeriesLink.test(v));
function dockLinkedSeriesTrace(packet,targetId,targetCell){
 const byId=new Map(packet.sheets.map(x=>[x.sheet.sheet_id,x])),seen=new Set(),steps=[];
 let id=targetId,cell=targetCell;
 for(let depth=0;depth<=32;depth++){
  const key=id+':'+cell,entry=byId.get(id);
  if(seen.has(key)||!entry||!dockSheetReturnSHA(entry.input_sha256)||!Object.hasOwn(entry.sheet.cells,cell))
   throw Error('Linked Sheet target absent or cyclic');
  seen.add(key);
  const raw=entry.sheet.cells[cell],result=entry.result?.cells?.[cell],refs=entry.result?.lineage?.[cell]||[];
  if(typeof raw!=='string'||!result||!Array.isArray(refs))throw Error('Linked cell result unavailable');
  steps.push({entry,cell,raw,result,refs});
  const link=dockLinkedSeriesLink.exec(raw),edges=entry.references?.[cell]||[];
  if(!link){
   if(depth===0||edges.length)throw Error('Selected range must contain pure linked cells, not arbitrary graph arithmetic');
   return steps;
  }
  const next=byId.get(link[1]);
  if(!next||!Array.isArray(edges)||edges.length!==1||edges[0].sheet_id!==link[1]||edges[0].cell!==link[2]||
     edges[0].input_sha256!==next.input_sha256)
   throw Error('Linked cell edge does not match the graph receipt');
  id=link[1];cell=link[2];
 }
 throw Error('Linked cell path exceeds the bounded graph depth');
}
function dockLinkedSeriesTerminal(step,mode){
 const {entry,cell,raw}=step,cells=entry.sheet.cells;
 if(mode==='return'){
  const m=dockLinkedSeriesReturn.exec(raw);
  if(!m)throw Error('Linked terminal '+cell+' is not a typed endpoint return formula');
  const key=cells[m[1]],start=cells[m[4]],day=cells[m[2]];
  if(cells[m[3]]!==key||!dockSheetReturnDay(start)||!dockSheetReturnDay(day)||start>=day)
   throw Error('Linked terminal return has invalid or mixed endpoints');
  return {instrument:key,start,day,field:'CLOSEAT',unit:'percent',refUnit:'INR'};
 }
 const type=Object.hasOwn(dockMeasureTypes,mode)?dockMeasureTypes[mode]:null,m=dockLinkedSeriesMeasure.exec(raw);
 if(!type||!m||m[1]!==type.field||!dockSheetReturnDay(cells[m[3]]))
  throw Error('Linked terminal '+cell+' is not the selected typed dated measure');
 return {instrument:cells[m[2]],start:null,day:cells[m[3]],field:type.field,unit:type.unit,refUnit:type.unit};
}
function dockLinkedSeriesRefs(refs){
 return refs.map(x=>replayCanonicalJSON(x)).sort().join('\n');
}
function dockLinkedSeriesSpec(packet,target,l,mode,column,first,last){
 if(!packet||!Array.isArray(packet.sheets)||!dockSheetReturnSHA(packet.evidence_sha256)||
    !['close','volume','return'].includes(mode)||!dockSheetReturnUUID(target)||! /^[A-F]$/.test(column)||
    !Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||last>12)
   throw Error('Select a linked Sheet range and one typed series');
 const rows=[];let instrument=null,previous=null,common=null,witness={id:null,hash:null},unit=null;
 for(let n=first;n<=last;n++){
  const cell=column+n,steps=dockLinkedSeriesTrace(packet,target,cell),terminal=steps.at(-1),typed=dockLinkedSeriesTerminal(terminal,mode),key=typed.instrument;
  if(typeof key!=='string'||! /^(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(key)||
     instrument!==null&&instrument!==key||!dockSheetReturnMember(l,key)||
     steps.some(step=>!dockSheetReturnMember({members:step.entry.sheet.members},key))||
     previous!==null&&(typed.day<=previous||typed.start!==null&&typed.start<previous))
   throw Error('Linked range has foreign, mixed or overlapping instrument/date scope');
  instrument=key;previous=typed.day;unit=typed.unit;
  const pins=terminal.entry.sheet.source_pins;
  if(!Array.isArray(pins)||!pins.length||pins.some(p=>!dockSheetReturnUUID(p.report_id)||!dockSheetReturnSHA(p.evidence_sha256)))
   throw Error('Typed terminal has no exact immutable source pins');
  const pinMap=new Map(pins.map(p=>[p.report_id,p.evidence_sha256]));
  if(pinMap.size!==pins.length)throw Error('Duplicate terminal source pin');
  common=common===null?pinMap:new Map([...common].filter(([id,hash])=>pinMap.get(id)===hash));
  if(!common.size)throw Error('Linked range lacks one common immutable report');
  const terminalResult=terminal.result,refs=terminal.refs;
  if(steps.some(step=>step.result.error!==terminalResult.error||step.result.value!==terminalResult.value||
    dockLinkedSeriesRefs(step.refs)!==dockLinkedSeriesRefs(refs)))
   throw Error('Linked value or source lineage diverged from its terminal cell');
  if(terminalResult.error==='UNAVAILABLE'&&terminalResult.value===null&&refs.length===0){
   if(mode==='return')throw Error('Linked return is unavailable; capture only known endpoint returns');
  }else{
   const days=mode==='return'?[typed.start,typed.day]:[typed.day],parts=key.split(':');
   if(terminalResult.error!==null||typeof terminalResult.value!=='string'||refs.length!==days.length)
    throw Error('Linked terminal result or lineage is unavailable');
   for(const day of days){
    const matches=refs.filter(ref=>ref.day===day);
    if(matches.length!==1)throw Error('Ambiguous terminal endpoint lineage');
    const ref=matches[0];
    if(ref.exchange!==parts[0]||ref.symbol!==parts[1]||ref.field!==typed.field||ref.unit!==typed.refUnit||
       !dockSheetReturnUUID(ref.report_id)||pinMap.get(ref.report_id)!==ref.evidence_sha256||!dockMeasureAcquired(ref.fetched_at)||
       witness.id!==null&&witness.id!==ref.report_id||witness.hash!==null&&witness.hash!==ref.evidence_sha256)
     throw Error('Linked endpoint owner report or unit evidence mismatch');
    witness={id:ref.report_id,hash:ref.evidence_sha256};
   }
  }
  rows.push({cell,formula:steps[0].raw,terminal_formula:terminal.raw,start:typed.start,day:typed.day,value:terminalResult.value,
   error:terminalResult.error,refs:structuredClone(refs),path:steps.map(step=>({sheet_id:step.entry.sheet.sheet_id,cell:step.cell,input_sha256:step.entry.input_sha256}))});
 }
 if(witness.id!==null&&common.get(witness.id)!==witness.hash)throw Error('Linked source is not common to all terminal pins');
 return {instrument,mode,unit,column,first,last,target,rows,witness,pins:[...common].map(([id,hash])=>({report_id:id,evidence_sha256:hash}))};
}
async function dockLinkedSeriesRead(spec,current){
 const reportIDs=spec.pins.map(p=>p.report_id),days=[...new Set(spec.rows.flatMap(row=>row.start?[row.start,row.day]:[row.day]))];
 const source=await dockSheetMeasureReadSource({instrument:spec.instrument,mode:spec.mode==='return'?'close':spec.mode,
  rows:days.map(day=>({day})),body:{report_ids:reportIDs}},spec.witness,current);
 if(!source)return null;
 if(!spec.pins.some(p=>p.report_id===source.id&&p.evidence_sha256===source.hash))throw Error('Linked source raw receipt differs from graph pin');
 return source;
}
function dockLinkedSeriesProject(spec,source,packet,inputSHA){
 if(!source||!dockSheetReturnSHA(inputSHA)||!dockSheetReturnSHA(packet.evidence_sha256)||
    !spec.pins.some(p=>p.report_id===source.id&&p.evidence_sha256===source.hash))throw Error('Linked source or graph digest mismatch');
 const rows=[],[exchange,symbol]=spec.instrument.split(':');
 for(const row of spec.rows){
  const {cell,formula,terminal_formula,day,start,value,error,refs,path}=row;
  const typed={cell,formula,terminal_formula,day,start,path,unit:spec.unit};
  if(spec.mode==='return'){
   if(error!==null||!dockSheetReturnAmount(value))throw Error('Linked return value unavailable');
   const endpoints=[];
   for(const d of [start,day]){
    const found=source.rows.get(d),ref=refs.find(x=>x.day===d);
    if(!found||!found.present||typeof found.value!=='string'||!/[1-9]/.test(dockMeasureExactDecimal(found.value,true))||
       !ref||ref.report_id!==source.id||ref.evidence_sha256!==source.hash||ref.fetched_at!==found.fetched_at)
     throw Error('Linked terminal return source endpoint mismatch');
    endpoints.push({...ref,witness:'exact_graph_terminal_formula'});
   }
   rows.push({...typed,value,state:'observed',sources:endpoints});
   continue;
  }
  const raw=source.rows.get(day);
  const reason=!raw?'observation_absent_in_pinned_report':
   spec.mode==='volume'&&!raw.present?'reported_volume_field_absent':
   spec.mode==='volume'&&raw.value===null?'reported_volume_null':null;
  const sourceRef={report_id:source.id,evidence_sha256:source.hash,exchange,symbol,day,field:spec.mode==='close'?'CLOSEAT':'VOLUMEAT',unit:spec.unit};
  if(reason!==null){
   if(error!=='UNAVAILABLE'||value!==null||refs.length)throw Error('Linked missing source cannot have a known output');
   rows.push({...typed,value:null,state:reason,sources:[{...sourceRef,fetched_at:raw?.fetched_at??null,
    witness:raw?'pinned_row_without_measure':'pinned_report_absence'}]});
   continue;
  }
  if(!raw.present||raw.value===null||error!==null||refs.length!==1||refs[0].report_id!==source.id||
     refs[0].evidence_sha256!==source.hash||refs[0].fetched_at!==raw.fetched_at)
   throw Error('Linked typed measure terminal source mismatch');
  const exact=dockMeasureExactDecimal(value);
  if(spec.mode==='volume'){
   if(!/^\d{1,19}$/.test(value)||BigInt(value)>9223372036854775807n||typeof raw.value!=='string'||! /^\d{1,19}$/.test(raw.value))
    throw Error('Invalid exact linked reported count');
  }else if(!/[1-9]/.test(exact))throw Error('Invalid linked positive close');
  if(typeof raw.value!=='string'||dockMeasureExactDecimal(raw.value,spec.mode==='close')!==exact)
   throw Error('Linked exact stored measure value mismatch');
  rows.push({...typed,value,state:'observed',sources:[{...sourceRef,fetched_at:raw.fetched_at,witness:'exact_graph_terminal_formula'}]});
 }
 return {version:'linked_sheet_typed_series_v1',target_sheet_id:spec.target,graph_evidence_sha256:packet.evidence_sha256,
  graph_input_sha256:inputSHA,report_id:source.id,report_sha256:source.hash,instrument:spec.instrument,mode:spec.mode,unit:spec.unit,
  column:spec.column,first_row:spec.first,last_row:spec.last,rows,method:'Pure same-Lab linked cells traced to exact typed pinned terminal formulas. No arbitrary arithmetic unit inference, latest data, missing-value fill or session-coverage claim.',
  calendar_verified:false,point_in_time_verified:false,live:false,execution_eligible:false};
}

async function dockLinkedSeriesHighlight(out,l,captured,index,digest,button,status,capturedCurrent){
 dockClearLinkedHighlight();
 const request=dockLinkedHighlightRevision,current=()=>request===dockLinkedHighlightRevision&&capturedCurrent()&&out.isConnected&&button.isConnected;
 if(!current()){status.textContent='Captured range changed; capture again before highlighting.';return;}
 status.textContent='Revalidating captured graph and immutable source…';
 try{
  const row=captured.rows[index];
  if(!row||row.state!=='observed')throw Error('Only exact observed graph rows can be highlighted');
  const draft=dockGraphInput(l),inputSHA=await dockGraphDigest(draft);
  if(!current())return;
  if(inputSHA!==captured.graph_input_sha256)throw Error('Captured graph input changed');
  const packet=await api('/api/workspace/labs/sheet/graph',{lab:draft});if(!current())return;
  await dockGraphMatch(packet,draft,captured.target_sheet_id);if(!current())return;
  if(packet.evidence_sha256!==captured.graph_evidence_sha256)throw Error('Captured graph evidence changed');
  const spec=dockLinkedSeriesSpec(packet,captured.target_sheet_id,l,captured.mode,captured.column,captured.first_row,captured.last_row);
  const source=await dockLinkedSeriesRead(spec,current);if(!source||!current())return;
  const fresh=dockLinkedSeriesProject(spec,source,packet,inputSHA),freshDigest=await dockSheetReturnDigest(fresh);
  if(!current())return;
  if(freshDigest!==digest||fresh.report_id!==captured.report_id||fresh.report_sha256!==captured.report_sha256||
    replayCanonicalJSON(fresh.rows[index])!==replayCanonicalJSON(row))throw Error('Captured exact typed row or source changed');
  const steps=dockLinkedSeriesTrace(packet,captured.target_sheet_id,row.cell);
  const panels=Array.from(document.querySelectorAll('#dockCanvas [data-panel]'));
  const cells=steps.map(step=>{
   const id=step.entry.sheet.sheet_id,p=l.panels.find(x=>x.id===id&&x.tool==='sheet'),
    panel=panels.find(el=>el.dataset.panel===id),input=panel?.querySelector('input[aria-label="Cell '+step.cell+'"]');
   if(!p||p.collapsed||p.cells?.[step.cell]!==step.raw||!panel?.getClientRects().length||!input?.getClientRects().length||input.value!==step.raw)
    throw Error('Every exact linked Sheet path cell must be visible and unchanged');
   const td=input.closest('td');if(!td)throw Error('Linked Sheet cell unavailable');return td;
  });
  const sourceRow=out.querySelectorAll('tbody tr')[index];
  if(!sourceRow||!sourceRow.getClientRects().length||!current())throw Error('Captured Workbench row is not visible');
  for(const cell of cells){cell.classList.add('dock-linked-target-cell');cell.dataset.linkedEvidence=digest;}
  sourceRow.classList.add('dock-linked-source-row');sourceRow.dataset.linkedEvidence=digest;
  button.classList.add('dock-linked-source-button');button.setAttribute('aria-current','true');button.dataset.linkedEvidence=digest;
  dockLinkedHighlightStatus=status;status.textContent='Highlighted '+cells.length+' exact linked Sheet cells · series SHA-256 '+digest+' · no edits made.';
 }catch(error){if(current())status.textContent=error.message;}
}
function dockLinkedSheetSeriesWorkbench(host,l){
 if(!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l)return;
 const available=l.panels.filter(dockLinkedSeriesEligible);
 const box=node('section',''),status=node('p',''),out=node('div',''),pick=node('select','');
 pick.setAttribute('aria-label','Linked source target sheet');status.setAttribute('role','status');
 box.append(node('h4','Linked Sheet typed range → Workbench chart'),
  node('p','Capture pure same-Lab linked cells resolved to one typed pinned close, reported-count or endpoint-return series. The path, exact terminal formula and immutable report are visible; arbitrary graph arithmetic is not assigned a unit.'));
 if(!available.length){box.append(node('p','Add exact linked Sheet cell references with typed pinned terminal formulas.'));host.append(box);return;}
 pick.append(new Option('Choose linked Sheet',''),...available.map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [modeLabel,mode]=dockChoice('Linked series type',[['close','Stored close (INR)'],['volume','Reported volume (count)'],['return','Endpoint return (%)']],'close');
 const [colLabel,col]=dockChoice('Linked series target column',[...'ABCDEF'].map(c=>[c,c]),'A');
 const [firstLabel,first]=dockField('First linked series row','number','1',{min:'1',max:'12',step:'1'});
 const [lastLabel,last]=dockField('Last linked series row','number','1',{min:'1',max:'12',step:'1'});
 let rev=0,busy=false;
 const invalidate=()=>{dockClearLinkedHighlight();rev++;out.replaceChildren();status.textContent='Selection changed; capture again.';};
 pick.onchange=mode.onchange=col.onchange=first.oninput=last.oninput=invalidate;
 const capture=dockButton('Capture exact linked Sheet series chart',async()=>{
  if(busy)return;
  invalidate();const gen=epoch,request=rev,mutation=dockMutation,id=pick.value,p=l.panels.find(x=>x.id===id),chosen=[mode.value,col.value,first.value,last.value];
  const visible=()=>gen===epoch&&request===rev&&mutation===dockMutation&&box.isConnected&&dockCurrent()===l&&l.panels.includes(p)&&
   pick.value===id&&mode.value===chosen[0]&&col.value===chosen[1]&&first.value===chosen[2]&&last.value===chosen[3];
  busy=true;capture.disabled=true;status.textContent='Verifying exact linked graph, typed terminal and immutable source…';
  try{
   if(!dockLinkedSeriesEligible(p)||!first.value||!last.value||!first.checkValidity()||!last.checkValidity())throw Error('Choose a linked Sheet and valid row range');
   const a=Number(first.value),b=Number(last.value),draft=dockGraphInput(l),stamp=replayCanonicalJSON(draft);
   const current=()=>visible()&&replayCanonicalJSON(dockGraphInput(l))===stamp;
   const inputSHA=await dockGraphDigest(draft);if(!current())return;
   const packet=await api('/api/workspace/labs/sheet/graph',{lab:draft});if(!current())return;
   await dockGraphMatch(packet,draft,id);if(!current())return;
   const spec=dockLinkedSeriesSpec(packet,id,l,mode.value,col.value,a,b),source=await dockLinkedSeriesRead(spec,current);if(!source||!current())return;
   const projected=dockLinkedSeriesProject(spec,source,packet,inputSHA),digest=await dockSheetReturnDigest(projected);if(!current())return;
   const rows=projected.rows,known=rows.filter(x=>x.state==='observed').length,label=spec.mode==='return'?'Endpoint return (%)':dockMeasureTypes[spec.mode].label;
   status.textContent=known+' exact linked values · '+(rows.length-known)+' unavailable · '+spec.instrument+' · '+label+' · snapshot only';
   out.append(node('p','Graph SHA-256 '+projected.graph_evidence_sha256+' · input '+projected.graph_input_sha256),
    node('p','Source report '+projected.report_id+' · SHA-256 '+projected.report_sha256),node('p',projected.method),
    node('p','Series SHA-256 '+digest+' · plotting coordinates are approximate; table retains exact Decimal text. Edits require capture again.'));
   if(known)dockNumericChart(out,rows.map(row=>({...row,minute:Date.parse(row.day)/86400000})),[[label,row=>row.value]],'Linked Sheet '+label+' — exact selected cells');
   else out.append(node('p','No selected measure values are available; chart withheld.'));
   labTable(out,['Target cell','Terminal formula','From','Through','Exact value','Unit','State','Linked sheet/cell/input hashes','Source evidence'],
    rows.map(row=>[row.cell,row.terminal_formula,row.start??'—',row.day,row.value??'Unavailable',row.unit,row.state,
     row.path.map(x=>x.sheet_id+' '+x.cell+' '+x.input_sha256).join(' → '),
     row.sources.map(ref=>ref.day+' · '+ref.report_id+' · '+ref.evidence_sha256+(ref.fetched_at?' · acquired '+ref.fetched_at:' · no observation acquisition')).join(' | ')]));
   const actions=node('div',''),highlightStatus=node('p','');actions.className='dock-controls';highlightStatus.setAttribute('role','status');
   for(const [i,row] of rows.entries())if(row.state==='observed'){
    const show=dockButton('Highlight exact linked '+row.cell,()=>dockLinkedSeriesHighlight(out,l,projected,i,digest,show,highlightStatus,current));
    actions.append(show);
   }
   out.append(actions,highlightStatus);
   dockTypedSeriesPivot(out,projected,digest,current);
  }catch(error){if(gen===epoch&&request===rev&&mutation===dockMutation&&box.isConnected&&dockCurrent()===l)status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)capture.disabled=false;}
 });
 box.append(pick,modeLabel,colLabel,firstLabel,lastLabel,capture,status,out);host.append(box);
}
"""

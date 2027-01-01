"""Explicit pure linked same-Lab graph model-IV terminal capture."""
JS=r"""
function dockLinkedIvContext(p,l){
 const c=dockPanelContext(p,l);
 if(c?.kind!=='options'||!Array.isArray(c.members)||c.members.length)throw Error('Linked model-IV path must remain in one Options Lab context');
 const underlying=c.draft?.underlying??null;
 if(underlying!==null&&(typeof underlying!=='string'||! /^[A-Z][A-Z0-9_]{0,15}$/.test(underlying)))throw Error('Invalid linked Options underlying');
 return {underlying,strategy:c.strategy??null,context:c};
}
function dockLinkedIvSpec(packet,target,l,col,first,last){
 if(l?.kind!=='options'||!dockSheetReturnUUID(target)||!Array.isArray(packet?.sheets)||!dockSheetReturnSHA(packet.evidence_sha256)||
   packet.lab_id!==l.id||packet.method!=='bounded_same_lab_sheet_graph_v1'||packet.market_inputs!=='owned_immutable_report_pins_only'||
   packet.live!==false||packet.execution_eligible!==false||packet.external_links!==false||
   !/^[A-F]$/.test(col)||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||last>12||last-first+1>8)
  throw Error('Select a pure linked Options model-IV range of one to eight original cells');
 const targetPanel=l.panels.find(p=>p.id===target&&p.tool==='sheet'),targetContext=dockLinkedIvContext(targetPanel,l),ids=new Set(),rows=[];
 const targetStrategy=replayCanonicalJSON(targetContext.strategy);
 for(let n=first;n<=last;n++){
  const cell=col+n,steps=dockLinkedSeriesTrace(packet,target,cell),terminal=steps.at(-1),match=dockIvSeriesFormula.exec(terminal.raw);
  if(!match||ids.has(match[1]))throw Error('Linked terminal must be a distinct exact pinned GB.IV receipt, not arbitrary arithmetic');
  ids.add(match[1]);
  const pins=terminal.entry.sheet.source_pins,reportIds=terminal.entry.sheet.report_ids;
  if(!Array.isArray(pins)||!Array.isArray(reportIds)||pins.length!==reportIds.length||pins.length>8||
     pins.some((pin,i)=>pin.report_id!==reportIds[i]||!dockSheetReturnUUID(pin.report_id)||!dockSheetReturnSHA(pin.evidence_sha256))||
     new Set(reportIds).size!==reportIds.length)throw Error('Exact terminal owner pin manifest unavailable');
  const pin=pins.find(x=>x.report_id===match[1]);if(!pin)throw Error('Linked GB.IV terminal has no exact owner receipt pin');
  const value=terminal.result,refs=terminal.refs;
  if(value.error==='UNAVAILABLE'&&value.value===null){
   if(refs.length)throw Error('Unavailable linked model IV cannot have observed lineage');
  }else if(value.error!==null||typeof value.value!=='string'||refs.length!==1||
     refs[0].field!=='IV'||refs[0].unit!=='model_IV_percent'||refs[0].report_id!==pin.report_id||refs[0].evidence_sha256!==pin.evidence_sha256)
   throw Error('Linked model-IV terminal value or typed owner lineage is unavailable');
  const lineage=dockLinkedSeriesRefs(refs),path=[];
  for(const step of steps){
   const m=step.entry.sheet,p=l.panels.find(x=>x.id===m.sheet_id&&x.tool==='sheet'),ctx=dockLinkedIvContext(p,l);
   if(!p||!Array.isArray(m.members)||m.members.length!==0||p.cells?.[step.cell]!==step.raw||
      replayCanonicalJSON(ctx.strategy)!==targetStrategy||
      targetContext.underlying!==null&&ctx.underlying!==null&&ctx.underlying!==targetContext.underlying||
      step.result.error!==value.error||step.result.value!==value.value||dockLinkedSeriesRefs(step.refs)!==lineage)
    throw Error('Linked Options graph path, context, value or transitive lineage changed');
   path.push({sheet_id:m.sheet_id,cell:step.cell,input_sha256:step.entry.input_sha256,underlying:ctx.underlying,context:ctx.context});
  }
  rows.push({cell,formula:steps[0].raw,terminal_formula:terminal.raw,report_id:pin.report_id,report_sha256:pin.evidence_sha256,
   value:value.value,error:value.error,refs:structuredClone(refs),path});
 }
 return {target,col,first,last,rows,underlying:targetContext.underlying};
}
async function dockLinkedIvProject(spec,packet,inputSHA,read,current){
 if(!dockSheetReturnSHA(inputSHA)||!dockSheetReturnSHA(packet.evidence_sha256))throw Error('Exact graph input and evidence digest required');
 const rows=[];let scope=null,prev=null;
 for(const x of spec.rows){
  if(!current())return null;
  const record=await read(x.report_id);if(!current())return null;
  const r=await dockIvSeriesRead(record,x.report_id,current);if(!r||!current())return null;
  if(r.witness.evidence_sha256!==x.report_sha256||spec.underlying!==null&&r.scope.underlying!==spec.underlying||
     x.path.some(step=>step.underlying!==null&&step.underlying!==r.scope.underlying)||
     scope!==null&&replayCanonicalJSON(scope)!==replayCanonicalJSON(r.scope)||
     prev!==null&&r.witness.close_ms<=prev)
   throw Error('Linked model IV must bind exact terminal pin, one contract/source/rate/cutoff and increasing retained minutes');
  scope=r.scope;prev=r.witness.close_ms;
  if(r.value===null){
   if(x.error!=='UNAVAILABLE'||x.value!==null||x.refs.length)throw Error('Unavailable linked model IV cannot carry a known value');
  }else if(x.error!==null||dockIvSeriesDecimal(x.value)!==dockIvSeriesDecimal(r.value)||x.refs.length!==1||
      replayCanonicalJSON(x.refs[0])!==replayCanonicalJSON(r.witness))throw Error('Exact linked model-IV terminal value or transitive lineage mismatch');
  const path=[];
  for(const step of x.path){
   const context_sha256=await dockSheetReturnDigest(step.context);if(!current())return null;
   path.push({sheet_id:step.sheet_id,cell:step.cell,input_sha256:step.input_sha256,context_sha256});
  }
  const w=r.witness;
  rows.push({cell:x.cell,formula:x.formula,terminal_formula:x.terminal_formula,path,report_id:x.report_id,report_sha256:x.report_sha256,
    close_ms:w.close_ms,closed_at:w.as_of,value:x.value,state:r.state,remaining_seconds:w.assumptions.remaining_seconds,source_batch_sha256:w.source_batch_sha256,
    option_row_sha256:w.option_row_sha256,spot_row_sha256:w.spot_row_sha256,source_acquired_at:null,
    cell_source_sha256:await dockSheetReturnDigest({cell:x.cell,formula:x.formula,terminal_formula:x.terminal_formula,path,
     value:x.value,error:x.error,source:w,graph_evidence_sha256:packet.evidence_sha256})});
  if(!current())return null;
 }
 const p={version:'linked_sheet_model_iv_series_v1',sheet_id:spec.target,input_sha256:inputSHA,graph_evidence_sha256:packet.evidence_sha256,
  scope,rows,unit:'model_IV_percent',column:spec.col,first_row:spec.first,last_row:spec.last,
  known_count:rows.filter(x=>x.value!==null).length,unavailable_count:rows.filter(x=>x.value===null).length,
  method:'Pure same-Lab linked cells traced to exact owner-pinned model IV from matched retained closes, one contract/source and nominal assumptions. No arbitrary unit inference, interpolation, source acquisition chronology, provider IV, quotation, forecast or trade.',
  source_acquired_at:null,provider_reported:false,point_in_time_verified:false,live:false,execution_eligible:false};
 return {...p,evidence_sha256:await dockSheetReturnDigest(p)};
}
function dockLinkedIvRender(host,p){
 dockIvSeriesRender(host,p);
 host.append(node('p','Graph evidence SHA-256 '+p.graph_evidence_sha256+' · exact target/terminal paths; no Sheet or source edits.'));
 labTable(host,['Target cell','Terminal formula','Linked Sheet / cell / input / context SHA-256 path','Model pin SHA-256'],
  p.rows.map(r=>[r.cell,r.terminal_formula,r.path.map(step=>step.sheet_id+' '+step.cell+' '+step.input_sha256+' '+step.context_sha256).join(' → '),r.report_sha256]));
}
function dockLinkedModelIvWorkbench(host,l){
 if(l?.kind!=='options'||!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l)return;
 const box=node('section',''),out=node('div',''),status=node('p',''),pick=node('select','');status.setAttribute('role','status');pick.setAttribute('aria-label','Linked model IV target Sheet');
 const available=l.panels.filter(dockLinkedSeriesEligible);
 box.append(node('h4','Linked Sheet model-IV range → chronological chart'),
  node('p','Pure linked same-Lab cells terminating in distinct exact owner-pinned GB.IV formulas. No arithmetic unit inference, provider IV, quote, forecast or interpolation.'));
 if(!available.length){box.append(node('p','Add pure linked Sheet cells leading to exact pinned modeled IV formulas.'));host.append(box);return;}
 pick.append(new Option('Choose linked modeled-IV target',''),...available.map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [colLabel,col]=dockChoice('Linked model IV formula column',[...'ABCDEF'].map(x=>[x,x]),'A'),
  [firstLabel,first]=dockField('First linked model IV Sheet row','number','1',{min:'1',max:'12',step:'1'}),
  [lastLabel,last]=dockField('Last linked model IV Sheet row','number','1',{min:'1',max:'12',step:'1'});
 let rev=0,busy=false,retired=false;
 function invalidate(){rev++;out.replaceChildren();status.textContent='Selection changed; capture exact linked model-IV range again.';}
 function clear(){retired=true;invalidate();capture.disabled=true;}
 pick.onchange=col.onchange=first.oninput=last.oninput=invalidate;
 const capture=dockButton('Capture exact linked model-IV chart',async()=>{
  if(busy||retired)return;invalidate();
  const gen=epoch,req=rev,mutation=dockMutation,id=pick.value,p=l.panels.find(x=>x.id===id),selection=[id,col.value,first.value,last.value];
  const active=()=>!retired&&gen===epoch&&req===rev&&mutation===dockMutation&&dockCurrent()===l&&box.isConnected&&box.getClientRects().length&&!document.hidden&&
   l.panels.includes(p)&&replayCanonicalJSON(selection)===replayCanonicalJSON([pick.value,col.value,first.value,last.value]);
  busy=true;capture.disabled=true;
  try{
   if(!dockLinkedSeriesEligible(p)||!first.value||!last.value||!first.checkValidity()||!last.checkValidity())throw Error('Choose linked target Sheet and valid range');
   const draft=dockGraphInput(l),stamp=replayCanonicalJSON(draft),
    contexts=()=>replayCanonicalJSON(l.panels.filter(x=>x.tool==='sheet').map(x=>[x.id,dockPanelContext(x,l)])),ctxStamp=contexts();
   const current=()=>active()&&replayCanonicalJSON(dockGraphInput(l))===stamp&&contexts()===ctxStamp;
   if(!current())return;status.textContent='Verifying exact current graph and selected terminal model-IV receipts…';
   const inputSHA=await dockGraphDigest(draft);if(!current())return;
   const packet=await api('/api/workspace/labs/sheet/graph',{lab:draft});if(!current())return;
   await dockGraphMatch(packet,draft,id);if(!current())return;
   const spec=dockLinkedIvSpec(packet,id,l,col.value,Number(first.value),Number(last.value)),
    result=await dockLinkedIvProject(spec,packet,inputSHA,report_id=>api('/api/workspace/research/read',{report_id}),current);
   if(!result||!current())return;dockLinkedIvRender(out,result);
   dockTypedCalcView(out,result,result.evidence_sha256,current);
   status.textContent=result.known_count+' exact linked model-IV values · '+result.unavailable_count+' unavailable · no Sheet or source edits.';
  }catch(e){if(active())status.textContent=e.message;}finally{busy=false;if(box.isConnected&&!retired)capture.disabled=false;}
 });
 box.append(pick,colLabel,firstLabel,lastLabel,capture,status,out);host.append(box);
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);dockTypedPivotViews.add({box,clear});
}
"""

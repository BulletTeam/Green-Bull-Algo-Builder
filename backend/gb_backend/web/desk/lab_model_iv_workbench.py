"""Explicit pinned modeled-IV Sheet range → chronological read-only Workbench chart."""
JS=r"""
const dockIvSeriesFormula=/^=GB\.IV\("([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})"\)$/;
const dockIvSeriesEligible=p=>p?.tool==='sheet'&&dockSheetReturnUUID(p.id)&&Array.isArray(p.sheet_pins)&&p.sheet_pins.length>=1&&p.sheet_pins.length<=8&&
 p.sheet_pins.every(dockSheetReturnUUID)&&new Set(p.sheet_pins).size===p.sheet_pins.length&&Object.values(p.cells||{}).some(x=>typeof x==='string'&&dockIvSeriesFormula.test(x))&&
 !Object.values(p.cells||{}).some(x=>typeof x!=='string'||x.includes('GB.CELL'));
function dockIvSeriesSpec(p,ctx,l,col,first,last){
 if(!dockIvSeriesEligible(p)||l?.kind!=='options'||ctx?.kind!=='options'||!Array.isArray(ctx.members)||ctx.members.length!==0||
    !/^[A-F]$/.test(col)||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||last>12||last-first+1>8)
  throw Error('Select an Options Lab pinned modeled-IV Sheet and one to eight original cells');
 const rows=[],ids=new Set();
 for(let n=first;n<=last;n++){
  const cell=col+n,formula=p.cells[cell],m=typeof formula==='string'&&dockIvSeriesFormula.exec(formula);
  if(!m||!p.sheet_pins.includes(m[1])||ids.has(m[1]))throw Error('Selected cell is not a distinct exact owner pinned GB.IV formula');
  ids.add(m[1]);rows.push({cell,formula,id:m[1]});
 }
 const body={kind:ctx.kind,members:structuredClone(ctx.members),cells:structuredClone(p.cells),report_ids:[...p.sheet_pins]};
 if(p.sheet_settings!==undefined)body.sheet_settings=structuredClone(p.sheet_settings);
 return {sheet_id:p.id,first,last,col,rows,body,underlying:ctx.draft?.underlying??null};
}
function dockIvSeriesDecimal(value){
 if(typeof value!=='string'||! /^-?\d{1,16}(?:\.\d{1,16})?$/.test(value))throw Error('Exact model Decimal required');
 const neg=value.startsWith('-'),[a,b='']=value.replace(/^-/, '').split('.'),whole=a.replace(/^0+(?=\d)/,''),tail=b.replace(/0+$/,'');
 return (neg&&(whole!=='0'||tail)?'-':'')+whole+(tail?'.'+tail:'');
}
function dockIvSeriesStamp(value){
 return typeof value==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00\+05:30$/.test(value)&&dockSheetReturnDay(value.slice(0,10))&&Number.isFinite(Date.parse(value));
}
async function dockIvSeriesRead(record,id,current){
 if(record?.private!==true||record.report_id!==id||!dockSheetReturnSHA(record.evidence_sha256)||
    typeof record.canonical_json!=='string'||record.canonical_json.length>16384)throw Error('Exact owner modeled-IV receipt unavailable');
 const actual=await dockSheetMeasureRawHash(record.canonical_json);if(!current())return null;
 if(actual!==record.evidence_sha256)throw Error('Saved model-IV receipt digest mismatch');
 const r=JSON.parse(record.canonical_json),s=r?.source_receipt,c=s?.contract,a=r?.assumptions;
 if(r?.snapshot_kind!=='option_sheet_model_iv_v1'||r.exchange!=='OPTION_MODEL_IV'||r.timeframe!=='model_iv'||r.unit!=='model_IV_percent'||
    r.provider_reported!==false||r.point_in_time_verified!==false||r.live!==false||r.execution_eligible!==false||
    r.source!=='model_inversion_of_exact_retained_completed_closes'||!Array.isArray(r.bars)||r.bars.length!==0||
    !s||s.source!=='central_upstox_option_archive'||s.source_acquired_at!==null||s.point_in_time_verified!==false||
    !dockSheetReturnUUID(s.report_id)||!dockSheetReturnSHA(s.evidence_sha256)||!dockSheetReturnSHA(s.archive_scope_sha256)||
    !dockSheetReturnSHA(s.option_row_sha256)||!dockSheetReturnSHA(s.spot_row_sha256)||!dockSheetReturnSHA(s.source_batch_sha256)||
    typeof s.underlying!=='string'||! /^[A-Z][A-Z0-9_]{0,15}$/.test(s.underlying)||!dockSheetReturnDay(s.day)||!dockSheetReturnDay(s.expiry)||
    !c||!dockSheetReturnSHA(c.series_id)||c.identity_certified!==false||!['CE','PE'].includes(c.option_type)||c.expiry!==s.expiry||
    Number(dockIvSeriesDecimal(c.strike))<=0||r.symbol!==s.underlying+' '+c.option_type+' '+c.strike+' '+s.expiry||
    !Number.isSafeInteger(s.close_ms)||s.close_ms<=0||s.close_ms%60000||!dockIvSeriesStamp(s.closed_at)||r.as_of!==s.closed_at||
    Date.parse(s.closed_at)!==s.close_ms||s.closed_at.slice(0,10)!==s.day||
    s.option_row?.close_ms!==s.close_ms||s.spot_row?.close_ms!==s.close_ms||s.option_row.close_time!==s.closed_at||s.spot_row.close_time!==s.closed_at||
    s.option_row.minute!==s.spot_row.minute||s.option_row.source_batch_sha256!==s.source_batch_sha256||
    !a||a.year_basis!==365||a.dividend_yield_assumed_zero!==true||!dockIvSeriesStamp(a.nominal_expiry_cutoff_ist)||
    a.nominal_expiry_cutoff_ist.slice(0,10)!==s.expiry||!Number.isSafeInteger(a.remaining_seconds)||
    a.remaining_seconds!==(Date.parse(a.nominal_expiry_cutoff_ist)-s.close_ms)/1000||
    typeof a.year_fraction!=='string'||!Number.isFinite(Number(a.year_fraction))||Number(a.year_fraction)<0||
    Number(dockIvSeriesDecimal(a.risk_free_rate_pct))<-10||Number(a.risk_free_rate_pct)>30)
  throw Error('Model-IV receipt source, minute, contract or assumptions mismatch');
 if(await dockSheetReturnDigest(s.option_row)!==s.option_row_sha256||await dockSheetReturnDigest(s.spot_row)!==s.spot_row_sha256)throw Error('Model-IV retained source row digest mismatch');
 if(!current())return null;
 const value=r.implied_volatility_pct;
 if(value===null){
  if(r.state!=='unavailable_expired_or_model_bounds'||r.repriced_premium!==null)throw Error('Invalid unavailable model-IV state');
 }else if(r.state!=='model_implied_from_matched_close'||Number(dockIvSeriesDecimal(value))<=.5||Number(value)>=400||
    Number(dockIvSeriesDecimal(r.repriced_premium))<=0||a.remaining_seconds<=0)throw Error('Invalid model-implied IV state');
 const contract_sha256=await dockSheetReturnDigest(c);if(!current())return null;
 // These are the exact model assumptions and source identifiers only. Raw
 // spot/option rows and the raw contract object do not leave this verifier.
 const witness={symbol:r.symbol,exchange:'OPTION_MODEL_IV',field:'IV',unit:'model_IV_percent',day:s.day,fetched_at:null,as_of:r.as_of,
  provider_reported:false,report_id:id,evidence_sha256:actual,source_report_id:s.report_id,source_report_sha256:s.evidence_sha256,
  source_archive_sha256:s.archive_scope_sha256,contract_series_id:c.series_id,close_ms:s.close_ms,source_batch_sha256:s.source_batch_sha256,
  source_acquired_at:null,option_row_sha256:s.option_row_sha256,spot_row_sha256:s.spot_row_sha256,assumptions:a};
 const scope={underlying:s.underlying,day:s.day,option_type:c.option_type,strike:dockIvSeriesDecimal(c.strike),expiry:s.expiry,contract_series_id:c.series_id,contract_sha256,
  source_report_id:s.report_id,source_report_sha256:s.evidence_sha256,archive_scope_sha256:s.archive_scope_sha256,
  risk_free_rate_pct:dockIvSeriesDecimal(a.risk_free_rate_pct),nominal_expiry_cutoff_ist:a.nominal_expiry_cutoff_ist,year_basis:a.year_basis,dividend_yield_assumed_zero:true};
 return {value,state:r.state,witness,scope};
}
async function dockIvSeriesProject(spec,reply,read,current){
 if(reply?.snapshot_mode!==true||reply.live!==false||reply.execution_eligible!==false||
    !Array.isArray(reply.report_ids)||reply.report_ids.length!==spec.body.report_ids.length||new Set(reply.report_ids).size!==spec.body.report_ids.length||
    !spec.body.report_ids.every(x=>reply.report_ids.includes(x)))throw Error('Exact current Sheet evaluation receipt required');
 let scope=null,previous=null;const rows=[];
 for(const x of spec.rows){
  if(!current())return null;
  const raw=await read(x.id);if(!current())return null;
  const r=await dockIvSeriesRead(raw,x.id,current);if(!r||!current())return null;
  if((spec.underlying!==null&&r.scope.underlying!==spec.underlying)||
     scope&&replayCanonicalJSON(scope)!==replayCanonicalJSON(r.scope)||
     previous!==null&&r.witness.close_ms<=previous)throw Error('Choose one exact contract, archive source, rate and cutoff in increasing retained minute order');
  scope=r.scope;previous=r.witness.close_ms;
  const v=reply.cells?.[x.cell],refs=reply.lineage?.[x.cell]??[];
  if(!v||!Array.isArray(refs))throw Error('Selected model-IV Sheet cell result unavailable');
  if(r.value===null){
   if(v.error!=='UNAVAILABLE'||v.value!==null||refs.length)throw Error('Unavailable model IV cannot carry a value or observed lineage');
  }else if(v.error!==null||dockIvSeriesDecimal(v.value)!==dockIvSeriesDecimal(r.value)||refs.length!==1||
      replayCanonicalJSON(refs[0])!==replayCanonicalJSON(r.witness))throw Error('Model-IV value or exact evaluator lineage mismatch');
  const w=r.witness;
  rows.push({cell:x.cell,formula:x.formula,report_id:x.id,report_sha256:w.evidence_sha256,close_ms:w.close_ms,closed_at:w.as_of,
   value:r.value===null?null:v.value,state:r.state,remaining_seconds:w.assumptions.remaining_seconds,source_batch_sha256:w.source_batch_sha256,
   option_row_sha256:w.option_row_sha256,spot_row_sha256:w.spot_row_sha256,source_acquired_at:null,
   cell_source_sha256:await dockSheetReturnDigest({cell:x.cell,formula:x.formula,value:v,source:w,unavailable:r.value===null})});
  if(!current())return null;
 }
 const input_sha256=await dockSheetReturnDigest(spec.body);if(!current())return null;
 const p={version:'pinned_sheet_model_iv_series_v1',sheet_id:spec.sheet_id,input_sha256,scope,rows,unit:'model_IV_percent',
  known_count:rows.filter(x=>x.value!==null).length,unavailable_count:rows.filter(x=>x.value===null).length,
  method:'European Black-Scholes model IV from exact matched retained closes at nominal user assumptions. Selected minutes only, no interpolation, no source acquisition chronology, provider IV, quote, forecast or trade.',
  source_acquired_at:null,provider_reported:false,point_in_time_verified:false,live:false,execution_eligible:false};
 return {...p,evidence_sha256:await dockSheetReturnDigest(p)};
}
function dockIvSeriesRender(host,p){
 const s=p.scope,linked=p.version==='linked_sheet_model_iv_series_v1';
 host.append(node('h4',(linked?'Linked':'Pinned')+' Sheet model IV (%) — exact selected completed minutes'),
  node('p',s.underlying+' '+s.option_type+' '+s.strike+' · expiry '+s.expiry+' · contract series '+s.contract_series_id),
  node('p','Assumed rate '+s.risk_free_rate_pct+'% · nominal cutoff '+s.nominal_expiry_cutoff_ist+' · 365-day basis · assumed zero dividend yield'),
  node('p','Source archive report SHA-256 '+s.source_report_sha256+' · scope SHA-256 '+s.archive_scope_sha256),
  node('p',(linked?'Graph':'Sheet')+' input SHA-256 '+p.input_sha256+' · selected series SHA-256 '+p.evidence_sha256),node('p',p.method),
  node('p','Plot coordinates are approximate; the table preserves exact Decimal values.'));
 if(p.known_count)dockNumericChart(host,p.rows.map(r=>({...r,minute:r.close_ms/60000,close_time:r.closed_at})),[['Model IV (%)',x=>x.value]],
  'Model IV percent · exact retained minutes with gaps');
 else host.append(node('p','No selected model-IV values available; chart withheld, no synthetic zero.'));
 labTable(host,['Sheet cell','Exact completed close','Model IV (%)','State','Nominal remaining seconds','Model receipt SHA-256','Source batch SHA-256','Option row SHA-256','Spot row SHA-256','Cell source SHA-256'],
 p.rows.map(r=>[r.cell,r.closed_at,r.value??'Unavailable',r.state,r.remaining_seconds,r.report_sha256,r.source_batch_sha256,r.option_row_sha256,r.spot_row_sha256,r.cell_source_sha256]));
}
function dockPinnedModelIvWorkbench(host,l){
 if(l?.kind!=='options'||!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l)return;
 const box=node('section',''),out=node('div',''),status=node('p',''),pick=node('select','');
 pick.setAttribute('aria-label','Pinned modeled IV Sheet');status.setAttribute('role','status');
 const available=l.panels.filter(dockIvSeriesEligible);
 box.append(node('h4','Pinned model-IV Sheet range → chronological chart'),
  node('p','Read one to eight selected original GB.IV cells from one contract, archive and model-assumption context. No provider observed IV, quote, forecast, interpolation or live action.'));
 if(!available.length){box.append(node('p','Pin exact modeled IV receipts into an Options Sheet first.'));host.append(box);return;}
 pick.append(new Option('Choose pinned modeled-IV Sheet',''),...available.map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [colLabel,col]=dockChoice('Model IV formula column',[...'ABCDEF'].map(x=>[x,x]),'A'),
  [firstLabel,first]=dockField('First modeled IV Sheet row','number','1',{min:'1',max:'12',step:'1'}),
  [lastLabel,last]=dockField('Last modeled IV Sheet row','number','1',{min:'1',max:'12',step:'1'});
 let rev=0,busy=false,retired=false;
 function invalidate(){rev++;out.replaceChildren();status.textContent='Selection changed; capture exact model-IV range again.';}
 function clear(){retired=true;invalidate();capture.disabled=true;}
 pick.onchange=col.onchange=first.oninput=last.oninput=invalidate;
 const capture=dockButton('Capture exact pinned model-IV chart',async()=>{
  if(busy||retired)return;invalidate();
  const gen=epoch,req=rev,mutation=dockMutation,p=l.panels.find(x=>x.id===pick.value),selection=[pick.value,col.value,first.value,last.value];
  const active=()=>!retired&&gen===epoch&&req===rev&&mutation===dockMutation&&dockCurrent()===l&&box.isConnected&&box.getClientRects().length&&!document.hidden&&
    l.panels.includes(p)&&replayCanonicalJSON(selection)===replayCanonicalJSON([pick.value,col.value,first.value,last.value]);
  busy=true;capture.disabled=true;
  try{
   if(!first.value||!last.value||!first.checkValidity()||!last.checkValidity())throw Error('Choose valid model IV row range');
   const ctx=dockPanelContext(p,l),stamp=replayCanonicalJSON(ctx),spec=dockIvSeriesSpec(p,ctx,l,col.value,Number(first.value),Number(last.value)),
    input=replayCanonicalJSON(spec.body),current=()=>{try{return active()&&replayCanonicalJSON(dockPanelContext(p,l))===stamp&&
      replayCanonicalJSON(dockIvSeriesSpec(p,dockPanelContext(p,l),l,col.value,Number(first.value),Number(last.value)).body)===input;}catch(_){return false;}};
   if(!current())return;status.textContent='Verifying exact owner Sheet and selected modeled IV receipts…';
   const reply=await api('/api/workspace/labs/sheet/snapshot',spec.body);if(!current())return;
   const result=await dockIvSeriesProject(spec,reply,id=>api('/api/workspace/research/read',{report_id:id}),current);
   if(!result||!current())return;dockIvSeriesRender(out,result);
   dockTypedCalcView(out,result,result.evidence_sha256,current);
   status.textContent=result.known_count+' exact model-IV values · '+result.unavailable_count+' unavailable · no Sheet or source edits.';
  }catch(e){if(active())status.textContent=e.message;}finally{busy=false;if(box.isConnected&&!retired)capture.disabled=false;}
 });
 box.append(pick,colLabel,firstLabel,lastLabel,capture,status,out);host.append(box);
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);dockTypedPivotViews.add({box,clear});
}
"""

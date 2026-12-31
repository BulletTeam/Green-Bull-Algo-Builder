"""Typed pinned close / reported-volume Sheet columns as read-only Workbench chart."""
JS = r"""
const dockMeasureTypes={close:{field:'CLOSEAT',unit:'INR',label:'Stored close (INR)'},volume:{field:'VOLUMEAT',unit:'reported_volume',label:'Reported volume (count)'}};
const dockMeasureAcquired=x=>typeof x==='string'&&x.length<=64&&Number.isFinite(Date.parse(x))&&
 /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(x);
function dockSheetMeasureSpec(p,context,lab,mode,column,first,last){
 const type=Object.hasOwn(dockMeasureTypes,mode)?dockMeasureTypes[mode]:null;
 if(!type||!dockSheetReturnEligible(p)||!context||!lab||!['stock','portfolio','options'].includes(context.kind)||
    !/^[A-F]$/.test(column)||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||last>12)
  throw Error('Select an ordinary pinned Sheet, a typed measure and exact row range');
 const pattern=/^=GB\.(CLOSEAT|VOLUMEAT)\(([A-F](?:[1-9]|1[0-2])),([A-F](?:[1-9]|1[0-2]))\)$/;
 let instrument=null,previous=null;const rows=[];
 for(let n=first;n<=last;n++){
  const cell=column+n,formula=p.cells[cell],match=typeof formula==='string'?pattern.exec(formula):null;
  if(!match||match[1]!==type.field)throw Error('Cell '+cell+' does not contain the selected typed dated formula; mixed units are not accepted');
  const key=p.cells[match[2]],day=p.cells[match[3]];
  if(typeof key!=='string'||!/^(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(key)||
     !dockSheetReturnMember(context,key)||!dockSheetReturnMember(lab,key)||instrument!==null&&instrument!==key||
     !dockSheetReturnDay(day)||previous!==null&&day<=previous)
   throw Error('Cell '+cell+' has a foreign instrument or invalid/duplicate observation date');
  instrument=key;previous=day;rows.push({cell,formula,day});
 }
 const body={kind:context.kind,members:structuredClone(context.members),cells:structuredClone(p.cells),report_ids:[...p.sheet_pins]};
 if(p.sheet_settings&&Object.keys(p.sheet_settings).length)body.sheet_settings=structuredClone(p.sheet_settings);
 return {instrument,mode,field:type.field,unit:type.unit,label:type.label,column,first,last,rows,body};
}
// Determine the single source witnessed by known Sheet cells; unknown cells
// may not carry lineage. An all-unknown range needs an owner-authorized
// lookup of the explicitly pinned daily report, not an assumed zero.
function dockSheetMeasureCheckReply(spec,reply){
 if(!reply||reply.live!==false||reply.execution_eligible!==false||reply.snapshot_mode!==true||
    replayCanonicalJSON(reply.report_ids)!==replayCanonicalJSON(spec.body.report_ids)||!reply.cells||
    !reply.lineage||typeof reply.lineage!=='object'||Array.isArray(reply.lineage))
  throw Error('Pinned Sheet response scope mismatch');
 if(spec.body.sheet_settings&&replayCanonicalJSON(reply.sheet_settings??{})!==replayCanonicalJSON(spec.body.sheet_settings))
  throw Error('Pinned Sheet settings receipt mismatch');
 const [exchange,symbol]=spec.instrument.split(':');let id=null,hash=null;
 for(const row of spec.rows){
  const result=reply.cells[row.cell],refs=reply.lineage[row.cell];
  if(!result)throw Error('Selected cell absent from pinned Sheet response');
  if(result.error==='UNAVAILABLE'&&result.value===null&&(!refs||Array.isArray(refs)&&refs.length===0))continue;
  if(result.error!==null||typeof result.value!=='string'||!Array.isArray(refs)||refs.length!==1)
   throw Error('Selected cell has an unsupported error or ambiguous lineage');
  const ref=refs[0];
  if(!ref||ref.exchange!==exchange||ref.symbol!==symbol||ref.day!==row.day||ref.field!==spec.field||ref.unit!==spec.unit||
     !dockSheetReturnUUID(ref.report_id)||!spec.body.report_ids.includes(ref.report_id)||!dockSheetReturnSHA(ref.evidence_sha256)||
     !dockMeasureAcquired(ref.fetched_at)||id!==null&&id!==ref.report_id||hash!==null&&hash!==ref.evidence_sha256)
   throw Error('Selected measure has a mixed source, wrong unit or invalid acquisition evidence');
  id=ref.report_id;hash=ref.evidence_sha256;
 }
 return {id,hash};
}
async function dockSheetMeasureRawHash(raw){
 const bytes=new TextEncoder().encode(raw);if(bytes.length>2097152)throw Error('Pinned source receipt exceeds bounded capture size');
 return [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');
}
// The verified canonical receipt may contain an integer above 2^53.
 // Convert only numeric JSON tokens outside string literals into strings
 // before parsing; the token grammar preserves escaped quotes, exponents
 // and exact digits. No floating-point reserialization of the receipt.
function dockSheetMeasureLossless(raw){
 return JSON.parse(raw.replace(/"(?:\\[\s\S]|[^"\\])*"|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/g,t=>t[0]==='"'?t:JSON.stringify(t)));
}
async function dockSheetMeasureReadSource(spec,witness,current){
 const ids=witness.id?[witness.id]:spec.body.report_ids;
 let match=null;
 for(const id of ids){
  if(!current())return null;
  const record=await api('/api/workspace/research/read',{report_id:id});if(!current())return null;
  if(!record||record.private!==true||record.report_id!==id||!dockSheetReturnSHA(record.evidence_sha256)||
     typeof record.canonical_json!=='string'||record.canonical_json.length>2097152)
   throw Error('Private pinned report receipt unavailable or invalid');
  // Hash the canonical bytes and parse exact numeric tokens losslessly.
  // The displayed value remains the server's Decimal result, cross-checked
  // against the immutable source; never plot or store a rounded raw number.
  const actual=await dockSheetMeasureRawHash(record.canonical_json);if(!current())return null;
  if(actual!==record.evidence_sha256||witness.hash!==null&&actual!==witness.hash)
   throw Error('Pinned source receipt digest mismatch');
  const raw=dockSheetMeasureLossless(record.canonical_json);
  if(!raw||raw.timeframe!=='daily'||raw.exchange+':'+raw.symbol!==spec.instrument)continue;
  if(raw.live!==false||raw.execution_eligible!==false||!Array.isArray(raw.bars)||!raw.bars.length||raw.bars.length>10000||match)
   throw Error('Ambiguous or invalid daily pinned report scope');
  const rows=new Map();let previous=null;
  for(const r of raw.bars){
   if(!r||!dockSheetReturnDay(r.day)||previous!==null&&r.day<=previous||!dockMeasureAcquired(r.fetched_at))
    throw Error('Pinned report has invalid observation ordering or acquisition evidence');
   previous=r.day;
   // Retain only necessary selected date metadata, never display raw archive
   // content or send it to other tools. Preserve distinction null vs absent.
   if(!spec.rows.some(x=>x.day===r.day))continue;
   const field=spec.mode==='close'?'close':'volume',present=Object.hasOwn(r,field),value=present?r[field]:undefined;
   rows.set(r.day,{day:r.day,fetched_at:r.fetched_at,present,value});
  }
  if(raw.as_of!==previous)throw Error('Pinned report observation boundary mismatch');
  match={id,hash:actual,rows};
 }
 if(!match||witness.id!==null&&match.id!==witness.id)throw Error('Exact owned daily source for selected instrument unavailable');
 return match;
}
function dockMeasureExactDecimal(text,allowExponent=false){
 const m=typeof text==='string'?/^\+?(\d{1,80})(?:\.(\d{1,128}))?(?:[eE]([+-]?\d{1,3}))?$/.exec(text):null;
 if(!m||m[3]!==undefined&&!allowExponent)throw Error('Invalid exact nonnegative Decimal');
 const exp=Number(m[3]||0);
 if(Math.abs(exp)>128)throw Error('Exact measure exponent outside bounded range');
 const digits=m[1]+(m[2]||''),point=m[1].length+exp;
 let whole,frac;
 if(point<=0){whole='0';frac='0'.repeat(-point)+digits;}
 else if(point>=digits.length){whole=digits+'0'.repeat(point-digits.length);frac='';}
 else{whole=digits.slice(0,point);frac=digits.slice(point);}
 const a=whole.replace(/^0+(?=\d)/,''),b=frac.replace(/0+$/,'');
 if(a.length>80||b.length>128)throw Error('Exact measure outside bounded Decimal range');
 return b?a+'.'+b:a;
}
function dockSheetMeasureProject(spec,reply,source,sheetId,inputSHA){
 const witness=dockSheetMeasureCheckReply(spec,reply);
 if(!source||!dockSheetReturnUUID(source.id)||!spec.body.report_ids.includes(source.id)||!dockSheetReturnSHA(source.hash)||
    witness.id!==null&&source.id!==witness.id||witness.hash!==null&&source.hash!==witness.hash||
    !(source.rows instanceof Map)||!dockSheetReturnUUID(sheetId)||!dockSheetReturnSHA(inputSHA))
  throw Error('Pinned measure source witness mismatch');
 const [exchange,symbol]=spec.instrument.split(':');const rows=[];
 for(const selected of spec.rows){
  const row=source.rows.get(selected.day),cell=reply.cells[selected.cell],refs=reply.lineage[selected.cell]||[];
  const reason=!row?'observation_absent_in_pinned_report':
   spec.mode==='volume'&&!row.present?'reported_volume_field_absent':
   spec.mode==='volume'&&row.value===null?'reported_volume_null':null;
  const ref={report_id:source.id,evidence_sha256:source.hash,exchange,symbol,day:selected.day,field:spec.field,unit:spec.unit};
  if(reason!==null){
   if(cell.error!=='UNAVAILABLE'||cell.value!==null||refs.length)throw Error('Missing source row or count cannot have a known Sheet value');
   rows.push({...selected,value:null,unit:spec.unit,state:reason,source:{...ref,fetched_at:row?.fetched_at??null,witness:row?'pinned_row_without_measure':'pinned_report_absence'}});
   continue;
  }
  if(!row.present||row.value===null||cell.error!==null||refs.length!==1||refs[0].report_id!==source.id||
     refs[0].evidence_sha256!==source.hash||refs[0].fetched_at!==row.fetched_at)throw Error('Exact measure observation lineage mismatch');
  const exact=dockMeasureExactDecimal(cell.value);
  if(spec.mode==='volume'){
   if(!/^\d{1,19}$/.test(cell.value)||BigInt(cell.value)>9223372036854775807n)
    throw Error('Invalid exact reported-volume count');
  }else if(!/[1-9]/.test(exact))throw Error('Invalid positive stored close');
  if(typeof row.value!=='string'||spec.mode==='volume'&&!/^\d{1,19}$/.test(row.value)||
     dockMeasureExactDecimal(row.value,spec.mode==='close')!==exact)
   throw Error('Exact pinned source value mismatch');
  rows.push({...selected,value:cell.value,unit:spec.unit,state:'observed',source:{...ref,fetched_at:row.fetched_at,witness:'exact_sheet_formula'}});
 }
 return {version:'pinned_sheet_measure_series_v1',sheet_id:sheetId,source_input_sha256:inputSHA,report_id:source.id,report_sha256:source.hash,
  instrument:spec.instrument,mode:spec.mode,field:spec.field,unit:spec.unit,column:spec.column,first_row:spec.first,last_row:spec.last,rows,
  method:'Exact selected dated close or reported-count cells from one immutable owned daily report; absent rows and unreported counts remain unavailable. No current data, zero fill or session-coverage inference.',
  calendar_verified:false,point_in_time_verified:false,live:false,execution_eligible:false};
}
function dockPinnedSheetMeasureWorkbench(host,l){
 if(!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l)return;
 const box=node('section',''),out=node('div',''),status=node('p',''),pick=node('select','');
 pick.setAttribute('aria-label','Pinned source close or volume sheet');status.setAttribute('role','status');
 const available=l.panels.filter(dockSheetReturnEligible);
 box.append(node('h4','Pinned Sheet close/volume range → Workbench chart'),
  node('p','Capture one typed dated column as a read-only chart. Close is INR; reported volume is a separate count, never traded quantity or money. Unknown counts and absent observations stay unavailable, not zero.'));
 if(!available.length){box.append(node('p','Add an ordinary pinned Sheet with exact dated close or volume formulas.'));host.append(box);return;}
 pick.append(new Option('Choose pinned Sheet',''),...available.map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [modeLabel,mode]=dockChoice('Pinned measure type',[['close','Stored close (INR)'],['volume','Reported volume (count)']],'close');
 const [colLabel,col]=dockChoice('Pinned measure formula column',[...'ABCDEF'].map(c=>[c,c]),'C');
 const [firstLabel,first]=dockField('First measure sheet row','number','1',{min:'1',max:'12',step:'1'});
 const [lastLabel,last]=dockField('Last measure sheet row','number','1',{min:'1',max:'12',step:'1'});
 let rev=0,busy=false;
 const invalidate=()=>{rev++;out.replaceChildren();status.textContent='Selection changed; capture again.';};
 pick.onchange=mode.onchange=col.onchange=first.oninput=last.oninput=invalidate;
 const capture=dockButton('Capture exact pinned Sheet measure chart',async()=>{
  if(busy)return;
  invalidate();const gen=epoch,request=rev,mutation=dockMutation,p=l.panels.find(x=>x.id===pick.value),sheetId=pick.value;
  const chosen=[mode.value,col.value,first.value,last.value];
  const visible=()=>gen===epoch&&request===rev&&mutation===dockMutation&&box.isConnected&&dockCurrent()===l&&
   pick.value===sheetId&&mode.value===chosen[0]&&col.value===chosen[1]&&first.value===chosen[2]&&last.value===chosen[3]&&l.panels.includes(p);
  busy=true;capture.disabled=true;status.textContent='Verifying pinned measure, immutable source and missing-value evidence…';
  try{
   if(!first.value||!last.value||!first.checkValidity()||!last.checkValidity())throw Error('Select a valid row range');
   const a=Number(first.value),b=Number(last.value),spec=dockSheetMeasureSpec(p,dockPanelContext(p,l),l,mode.value,col.value,a,b),
    stamp=replayCanonicalJSON(spec.body),name=p.sheet_name||('Sheet '+p.id.slice(0,8));
   const current=()=>{
    if(!visible()||(p.sheet_name||('Sheet '+p.id.slice(0,8)))!==name)return false;
    try{return replayCanonicalJSON(dockSheetMeasureSpec(p,dockPanelContext(p,l),l,mode.value,col.value,a,b).body)===stamp;}catch(_){return false;}
   };
   const inputSHA=await dockSheetReturnDigest(spec.body);if(!current())return;
   const reply=await api('/api/workspace/labs/sheet/snapshot',spec.body);if(!current())return;
   const witness=dockSheetMeasureCheckReply(spec,reply),source=await dockSheetMeasureReadSource(spec,witness,current);if(!current()||!source)return;
   const projection=dockSheetMeasureProject(spec,reply,source,p.id,inputSHA),digest=await dockSheetReturnDigest(projection);if(!current())return;
   const rows=projection.rows,known=rows.filter(x=>x.state==='observed').length,chartRows=rows.map(row=>({...row,minute:Date.parse(row.day)/86400000}));
   status.textContent=known+' exact observations · '+(rows.length-known)+' unavailable · '+projection.instrument+' · '+spec.label+' · snapshot only';
   out.append(node('p',name+' · input SHA-256 '+inputSHA),node('p','Source report '+projection.report_id+' · SHA-256 '+projection.report_sha256),
    node('p',projection.method),node('p','Captured series SHA-256 '+digest+' · plotting coordinates are approximate; the table retains exact Decimal text. Source edits require capture again.'));
   if(known)dockNumericChart(out,chartRows,[[spec.label,row=>row.value]],'Pinned Sheet '+spec.label+' — exact selected dates');
   else out.append(node('p','No selected measure values are available; chart withheld.'));
   labTable(out,['Sheet cell','Exact formula','Observed day','Exact value','Unit','State','Source evidence'],
    rows.map(row=>[row.cell,row.formula,row.day,row.value??'Unavailable',row.unit,row.state,
     row.source.witness+' · '+row.source.report_id+' · '+row.source.evidence_sha256+(row.source.fetched_at?' · acquired '+row.source.fetched_at:' · no observation acquisition')]));
   dockTypedSeriesPivot(out,projection,digest,current);
  }catch(error){if(gen===epoch&&request===rev&&mutation===dockMutation&&box.isConnected&&dockCurrent()===l)status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)capture.disabled=false;}
 });
 box.append(pick,modeLabel,colLabel,firstLabel,lastLabel,capture,status,out);host.append(box);
}
"""

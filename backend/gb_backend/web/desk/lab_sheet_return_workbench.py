"""Explicit typed, read-only capture of a pinned Sheet return range in Workbench."""
from .lab_typed_series_pivot import JS as TYPED_PIVOT_JS
JS = r"""
const dockSheetReturnSHA=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const dockSheetReturnUUID=x=>typeof x==='string'&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(x);
const dockSheetReturnDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
const dockSheetReturnAmount=x=>typeof x==='string'&&/^[-+]?\d{1,80}(?:\.\d{1,128})?$/.test(x)&&Number.isFinite(Number(x));
const dockSheetReturnMember=(context,key)=>Array.isArray(context?.members)&&context.members.some(m=>m.exchange+':'+m.symbol===key);
const dockSheetReturnEligible=p=>p?.tool==='sheet'&&dockSheetReturnUUID(p.id)&&Array.isArray(p.sheet_pins)&&
 p.sheet_pins.length>0&&p.sheet_pins.length<=8&&p.sheet_pins.every(dockSheetReturnUUID)&&new Set(p.sheet_pins).size===p.sheet_pins.length&&
 p.cells&&typeof p.cells==='object'&&!Array.isArray(p.cells)&&!Object.values(p.cells).some(v=>typeof v!=='string'||v.includes('GB.CELL'));
function dockSheetReturnSpec(p,context,lab,column,first,last){
 if(!dockSheetReturnEligible(p)||!context||!lab||!['stock','portfolio','options'].includes(context.kind)||
    !/^[A-F]$/.test(column)||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||last>12)
  throw Error('Select a pinned ordinary Sheet and valid cell range');
 // Intentionally narrow typed grammar. Arbitrary Sheet arithmetic can mix
 // currencies, counts and ratios; do not label that output a percent series.
 const formula=/^=\(GB\.CLOSEAT\(([A-F](?:[1-9]|1[0-2])),([A-F](?:[1-9]|1[0-2]))\)\/GB\.CLOSEAT\(([A-F](?:[1-9]|1[0-2])),([A-F](?:[1-9]|1[0-2]))\)-1\)\*100$/;
 let instrument=null,previousEnd=null;const rows=[];
 for(let n=first;n<=last;n++){
  const cell=column+n,expression=p.cells[cell],m=typeof expression==='string'?formula.exec(expression):null;
  if(!m)throw Error('Cell '+cell+' is not a typed pinned close-return formula; select only exact available return rows');
  const [_,symbolEnd,dayEnd,symbolStart,dayStart]=m,end=p.cells[dayEnd],start=p.cells[dayStart],key=p.cells[symbolEnd];
  if(typeof key!=='string'||!/^(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(key)||p.cells[symbolStart]!==key||
     !dockSheetReturnMember(context,key)||!dockSheetReturnMember(lab,key)||instrument!==null&&instrument!==key||
     !dockSheetReturnDay(start)||!dockSheetReturnDay(end)||start>=end||previousEnd!==null&&start<previousEnd)
   throw Error('Cell '+cell+' has a foreign, mixed, overlapping or invalid endpoint');
  instrument=key;previousEnd=end;rows.push({cell,formula:expression,start,end});
 }
 const body={kind:context.kind,members:structuredClone(context.members),cells:structuredClone(p.cells),report_ids:[...p.sheet_pins]};
 if(p.sheet_settings&&Object.keys(p.sheet_settings).length)body.sheet_settings=structuredClone(p.sheet_settings);
 return {instrument,rows,column,first,last,body};
}
async function dockSheetReturnDigest(data){
 return [...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(data))))].map(x=>x.toString(16).padStart(2,'0')).join('');
}
function dockSheetReturnProject(spec,reply,sheetId,inputSHA){
 if(!reply||reply.live!==false||reply.execution_eligible!==false||reply.snapshot_mode!==true||!reply.cells||
    !reply.lineage||typeof reply.lineage!=='object'||Array.isArray(reply.lineage)||
    !dockSheetReturnUUID(sheetId)||!dockSheetReturnSHA(inputSHA))
  throw Error('Pinned Sheet response unavailable or outside research scope');
 if(spec.body.sheet_settings&&replayCanonicalJSON(reply.sheet_settings??{})!==replayCanonicalJSON(spec.body.sheet_settings))
  throw Error('Sheet settings receipt mismatch');
 const [exchange,symbol]=spec.instrument.split(':');
 let sourceId=null,sourceHash=null;const rows=[];
 for(const row of spec.rows){
  const result=reply.cells[row.cell],refs=reply.lineage[row.cell];
  if(!result||result.error!==null||!dockSheetReturnAmount(result.value)||!Array.isArray(refs)||refs.length!==2)
   throw Error('Cell '+row.cell+' is unavailable or lacks both exact source endpoints');
  const lineage=[];
  for(const day of [row.start,row.end]){
   const matches=refs.filter(x=>x?.day===day);
   if(matches.length!==1)throw Error('Ambiguous selected source endpoint '+day);
   const ref=matches[0];
   if(ref.exchange!==exchange||ref.symbol!==symbol||ref.field!=='CLOSEAT'||ref.unit!=='INR'||
      !dockSheetReturnUUID(ref.report_id)||!spec.body.report_ids.includes(ref.report_id)||
      !dockSheetReturnSHA(ref.evidence_sha256)||sourceId!==null&&sourceId!==ref.report_id||
      sourceHash!==null&&sourceHash!==ref.evidence_sha256||
      typeof ref.fetched_at!=='string'||ref.fetched_at.length>64||!Number.isFinite(Date.parse(ref.fetched_at))||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(ref.fetched_at))
    throw Error('Cell '+row.cell+' has mixed report versions, units or acquisition evidence');
   sourceId=ref.report_id;sourceHash=ref.evidence_sha256;
   lineage.push({day,report_id:sourceId,evidence_sha256:sourceHash,exchange,symbol,field:ref.field,unit:ref.unit,fetched_at:ref.fetched_at});
  }
  rows.push({...row,value:result.value,unit:'percent',lineage});
 }
 return {version:'pinned_sheet_return_series_v1',sheet_id:sheetId,source_input_sha256:inputSHA,
  report_id:sourceId,report_sha256:sourceHash,instrument:spec.instrument,column:spec.column,first_row:spec.first,last_row:spec.last,
  rows,unit:'percent',method:'Selected endpoint close ratio minus one, times 100; exact same immutable report. No adjacent-session claim, annualization, latest data or forward filling.',
  calendar_verified:false,point_in_time_verified:false,live:false,execution_eligible:false};
}
function dockPinnedSheetReturnWorkbench(host,l){
 if(!Array.isArray(l.panels)||typeof dockCurrent!=='function'||dockCurrent()!==l)return;
 const box=node('section',''),out=node('div',''),status=node('p',''),pick=node('select','');
 pick.setAttribute('aria-label','Pinned source return sheet');status.setAttribute('role','status');
 const available=l.panels.filter(dockSheetReturnEligible);
 box.append(node('h4','Pinned Sheet return range → Workbench chart'),node('p','Capture an explicit typed percent series from an owned pinned ordinary Sheet. Only same-instrument CLOSEAT endpoint return formulas are accepted; unknown, mixed and graph formulas are unavailable here. The captured chart is a read-only snapshot, not a market candle chart.'));
 if(!available.length){box.append(node('p','Add a pinned ordinary Sheet with exact return formulas in this Lab.'));host.append(box);return;}
 pick.append(new Option('Choose pinned Sheet',''),...available.map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [colLabel,col]=dockChoice('Return formula column',[...'ABCDEF'].map(c=>[c,c]),'E');
 const [firstLabel,first]=dockField('First return sheet row','number','3',{min:'1',max:'12',step:'1'});
 const [lastLabel,last]=dockField('Last return sheet row','number','3',{min:'1',max:'12',step:'1'});
 let rev=0,busy=false;
 const invalidate=()=>{rev++;out.replaceChildren();status.textContent='Selection changed; capture again.';};
 pick.onchange=col.onchange=first.oninput=last.oninput=invalidate;
 const capture=dockButton('Capture exact pinned Sheet return chart',async()=>{
  if(busy)return;
  invalidate();const gen=epoch,request=rev,mutation=dockMutation,p=l.panels.find(x=>x.id===pick.value),sheetId=pick.value;
  const selected=[col.value,first.value,last.value];
  const visible=()=>gen===epoch&&request===rev&&mutation===dockMutation&&box.isConnected&&dockCurrent()===l&&
   pick.value===sheetId&&col.value===selected[0]&&first.value===selected[1]&&last.value===selected[2]&&l.panels.includes(p);
  busy=true;capture.disabled=true;status.textContent='Validating exact pinned source and Sheet endpoint formulas…';
  try{
   if(!first.value||!last.value||!first.checkValidity()||!last.checkValidity())throw Error('Select a valid row range');
   const a=Number(first.value),b=Number(last.value),spec=dockSheetReturnSpec(p,dockPanelContext(p,l),l,col.value,a,b);
   const stamp=replayCanonicalJSON(spec.body),sheetName=p.sheet_name||('Sheet '+p.id.slice(0,8));
   const current=()=>{
    if(!visible()||(p.sheet_name||('Sheet '+p.id.slice(0,8)))!==sheetName)return false;
    try{return replayCanonicalJSON(dockSheetReturnSpec(p,dockPanelContext(p,l),l,col.value,a,b).body)===stamp;}catch(_){return false;}
   };
   const inputSHA=await dockSheetReturnDigest(spec.body);if(!current())return;
   // This endpoint resolves only explicitly pinned immutable owner reports.
   // Never call the current-data Sheet endpoint or send a market order.
   const reply=await api('/api/workspace/labs/sheet/snapshot',spec.body);if(!current())return;
   const projection=dockSheetReturnProject(spec,reply,p.id,inputSHA),digest=await dockSheetReturnDigest(projection);if(!current())return;
   const rows=projection.rows,chartRows=rows.map(row=>({...row,day:row.end,minute:Date.parse(row.end)/86400000}));
   status.textContent=rows.length+' exact returned cells captured · '+projection.instrument+' · percent · snapshot only';
   out.append(node('p',sheetName+' · input SHA-256 '+inputSHA),node('p','Source report '+projection.report_id+' · SHA-256 '+projection.report_sha256),
    node('p',projection.method),node('p','Captured series SHA-256 '+digest+' · chart uses finite plotting coordinates; table retains the exact Decimal values. Source edits require capture again.'));
   dockNumericChart(out,chartRows,[['Selected endpoint return (%)',row=>row.value]],'Pinned Sheet endpoint return (%) — exact selected cells');
   labTable(out,['Sheet cell','Exact formula','From','Through','Return (%)','Unit','Source endpoints and acquisition'],
    rows.map(row=>[row.cell,row.formula,row.start,row.end,row.value,row.unit,row.lineage.map(x=>x.day+' · acquired '+x.fetched_at+' · '+x.report_id+' · '+x.evidence_sha256).join(' | ')]));
   dockTypedSeriesPivot(out,projection,digest,current);
  }catch(error){if(gen===epoch&&request===rev&&mutation===dockMutation&&box.isConnected&&dockCurrent()===l)status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)capture.disabled=false;}
 });
 box.append(pick,colLabel,firstLabel,lastLabel,capture,status,out);host.append(box);
}
"""

JS+=TYPED_PIVOT_JS

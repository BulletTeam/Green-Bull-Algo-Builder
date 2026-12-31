"""Explicit local transfer of a bounded typed Fundamental Engine ratio selection."""
JS=r"""
const dockRatioSHA=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const dockRatioDefs=[
 ['Net margin','income_stmt','Net Income','Total Revenue','%'],
 ['Operating margin','income_stmt','Operating Income','Total Revenue','%'],
 ['Debt / equity','balance_sheet','Total Debt','Stockholders Equity','ratio'],
 ['Free cash flow / operating cash flow','cashflow','Free Cash Flow','Operating Cash Flow','%']
];
const dockRatioDecimal=x=>typeof x==='string'&&/^-?\d{1,32}(?:\.\d{1,32})?$/.test(x);
const dockRatioDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
const dockRatioText=x=>typeof x==='string'&&x.length>0&&x.length<=96&&!/[\x00-\x1f]/.test(x)&&!x.startsWith('=');
function dockRatioRows(item){
 const ratios=item?.financial?.ratios;
 if(!dockRatioSHA(item?.source_evidence_sha256)||!dockRatioSHA(item?.evidence_sha256)||
    !Array.isArray(ratios)||ratios.length!==8)throw Error('Exact Fundamental Engine ratio projection required');
 return ratios.map((r,i)=>{
  const [metric,dataset,numerator,denominator,unit]=dockRatioDefs[i%4],frequency=i<4?'annual':'quarterly',d=(i<4?'':'quarterly_')+dataset;
  if(r?.metric!==metric||r.frequency!==frequency||r.unit!==unit||!Array.isArray(r.evidence)||![0,2].includes(r.evidence.length))
   throw Error('Fundamental ratio identity mismatch');
  if(r.value===null){
   if(r.reason!=='missing_or_incompatible_facts')throw Error('Invalid unavailable ratio state');
   return {ratio_index:i+1,metric,frequency,unit,value:null,reason:r.reason,period:null,source:null};
  }
  const [a,b]=r.evidence;
  if(!dockRatioDecimal(r.value)||r.reason!==null||!dockRatioDay(r.period)||!a||!b||
     a.dataset!==d||b.dataset!==d||a.metric!==numerator||b.metric!==denominator||
     a.period!==r.period||b.period!==r.period||!dockRatioText(a.unit)||a.unit!==b.unit||
     !dockRatioText(a.source)||a.source!==b.source)
   throw Error('Compatible reported ratio provenance unavailable');
  return {ratio_index:i+1,metric,frequency,unit,value:r.value,reason:null,period:r.period,source:a.source};
 });
}
async function dockRatioProject(receipt,item,ctx,indices,current){
 if(!engineReceiptMatchesContext(receipt,ctx)||!receipt.items.includes(item)||
    !dockRatioText(item.exchange)||!dockRatioText(item.symbol)||!dockRatioText(item.source)||
    !Array.isArray(indices)||!indices.length||indices.length>4||indices.some((x,i)=>!Number.isSafeInteger(x)||x<1||x>8||i&&x<=indices[i-1]))
  throw Error('Select one to four distinct original Fundamental ratio rows in exact current context');
 const rows=dockRatioRows(item),selected=indices.map(i=>rows[i-1]),first=selected[0];
 if(selected.some(x=>x.unit!==first.unit||x.frequency!==first.frequency))throw Error('Choose one ratio unit and reporting frequency; no mixed-unit or mixed-period aggregation');
 const payload={...item};delete payload.evidence_sha256;
 if(await dockSheetReturnDigest(payload)!==item.evidence_sha256)throw Error('Fundamental projection digest mismatch');
 if(!current())return null;
 for(const row of selected){
  row.source_row_sha256=await dockSheetReturnDigest(item.financial.ratios[row.ratio_index-1]);if(!current())return null;
 }
 const q={version:'typed_fundamental_ratio_selection_v1',exchange:item.exchange,symbol:item.symbol,stored_source:item.source,
  timeframe:item.timeframe,window:item.window,as_of:item.as_of,source_evidence_sha256:item.source_evidence_sha256,
  projection_sha256:item.evidence_sha256,unit:first.unit,frequency:first.frequency,rows:selected,known_count:selected.filter(x=>x.value!==null).length,
  unavailable_count:selected.filter(x=>x.value===null).length,live:false,execution_eligible:false,
  method:'Derived reported ratios only; no raw financial facts, no aggregate, no observed quote or forecast, no publication-time certification.'};
 return {...q,evidence_sha256:await dockSheetReturnDigest(q)};
}
function dockRatioPlan(r){
 if(r?.version!=='typed_fundamental_ratio_selection_v1'||r.live!==false||r.execution_eligible!==false||
   !dockRatioSHA(r.source_evidence_sha256)||!dockRatioSHA(r.projection_sha256)||!dockRatioSHA(r.evidence_sha256)||
   !['annual','quarterly'].includes(r.frequency)||!['%','ratio'].includes(r.unit)||!Array.isArray(r.rows)||!r.rows.length||r.rows.length>4||
   r.known_count!==r.rows.filter(x=>x.value!==null).length||r.unavailable_count!==r.rows.filter(x=>x.value===null).length)
  throw Error('Exact typed bounded ratio selection required');
 const cells={A1:'Stored source report SHA-256',B1:'sha256:'+r.source_evidence_sha256,C1:'Fundamental projection SHA-256',D1:'sha256:'+r.projection_sha256,
 E1:'Selected ratio SHA-256',F1:'sha256:'+r.evidence_sha256,A2:'Instrument',B2:r.exchange+':'+r.symbol,C2:'Stored source',D2:r.stored_source,
 E2:'Source observation scope',F2:r.timeframe+' '+r.window+' · as of '+(r.as_of??'Unavailable'),A3:'Unit',B3:r.unit,C3:'Reporting frequency',D3:r.frequency,
 E3:'Known / unavailable',F3:r.known_count+' / '+r.unavailable_count,A4:'Ratio',B4:'Exact derived value',C4:'Reporting period',D4:'Compatible fact source',
 E4:'State',F4:'Original ratio row SHA-256',A10:'Derived ratios; no aggregate',B10:'No raw financial facts',C10:'No source snapshot pin',
 D10:'Editable copy; verify again after edits',E10:'No publication-time certification',F10:'No observed quote or forecast'};
 for(const [i,row] of r.rows.entries()){
  const n=i+5;if(!Number.isSafeInteger(row.ratio_index)||row.ratio_index<1||row.ratio_index>8||i&&row.ratio_index<=r.rows[i-1].ratio_index||
   row.unit!==r.unit||row.frequency!==r.frequency||!dockRatioSHA(row.source_row_sha256)||
   (row.value===null?(row.reason!=='missing_or_incompatible_facts'||row.period!==null||row.source!==null):(!dockRatioDecimal(row.value)||row.reason!==null||!dockRatioDay(row.period)||!dockRatioText(row.source))))throw Error('Selected ratio row scope changed');
  Object.assign(cells,{['A'+n]:row.ratio_index+' · '+row.metric,['B'+n]:row.value??'Unavailable',['C'+n]:row.period??'Unavailable',
   ['D'+n]:row.source??'Unavailable',['E'+n]:row.reason??'Compatible reported facts',['F'+n]:'sha256:'+row.source_row_sha256});
 }
 if(Object.keys(cells).length>54||Object.values(cells).some(x=>!dockRatioText(x)))throw Error('Ratio copy exceeds bounded literal Sheet cells');
 return cells;
}
const dockRatioUnpinned=p=>p?.tool==='sheet'&&(!Object.hasOwn(p,'sheet_pins')||Array.isArray(p.sheet_pins)&&!p.sheet_pins.length)&&
 (!Object.hasOwn(p,'sheet_settings')||p.sheet_settings!==null&&typeof p.sheet_settings==='object'&&!Array.isArray(p.sheet_settings)&&!Object.keys(p.sheet_settings).length);
function dockFundamentalRatioTransfer(host,l,source,receipt,item){
 const box=node('section',''),status=node('p',''),dest=node('select','');
 status.setAttribute('role','status');dest.setAttribute('aria-label','Destination Fundamental ratio Sheet');
 box.append(node('h4','Selected Fundamental ratios → typed Sheet copy'),
  node('p','Select one to four original ratio rows in the same unit and reporting frequency. Derived values only; no raw underlying facts, no aggregate or source pin.'));
 let rows,ctx,stamp;
 try{ctx=dockPanelContext(source,l);stamp=replayCanonicalJSON(ctx);if(source?.tool!=='fundamental_engine'||!engineReceiptMatchesContext(receipt,ctx)||!l.members?.some(m=>m.exchange===item.exchange&&m.symbol===item.symbol))throw Error('Current Fundamental panel context required');rows=dockRatioRows(item);}
 catch(e){box.append(node('p',e.message));host.append(box);return;}
 const same=p=>{try{const c=dockPanelContext(p,l);return p?.tool==='sheet'&&c.kind===ctx.kind&&c.members?.length===1&&c.members[0].exchange===item.exchange&&c.members[0].symbol===item.symbol;}catch(_){return false;}};
 const gen=epoch,mutation=dockMutation;
 let rev=0,busy=false,retired=false;
 function active(){if(retired||gen!==epoch||mutation!==dockMutation||dockCurrent()!==l||!l.panels.includes(source)||!box.isConnected||!box.getClientRects().length||document.hidden)return false;
  try{return replayCanonicalJSON(dockPanelContext(source,l))===stamp;}catch(_){return false;}
 }
 const choices=rows.map(row=>{const label=node('label',''),input=node('input','');input.type='checkbox';input.setAttribute('aria-label',row.frequency+' '+row.metric+' '+row.unit);input.onchange=changed;
  label.append(input,node('span',row.frequency+' · '+row.metric+' ('+row.unit+') · '+(row.value??'Unavailable')));box.append(label);return input;});
 dest.append(new Option('Choose same-instrument Sheet',''),...l.panels.filter(same).map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const target=()=>{const p=l.panels.find(x=>x.id===dest.value);return same(p)?p:null;},blank=p=>dockRatioUnpinned(p)&&!Object.keys(p.cells||{}).length;
 const selection=()=>choices.flatMap((c,i)=>c.checked?[i+1]:[]);
 function controls(){const p=target(),s=selection(),first=rows[s[0]-1],valid=s.length>0&&s.length<=4&&s.every(i=>rows[i-1].unit===first.unit&&rows[i-1].frequency===first.frequency),
  ready=!busy&&active()&&!!p&&valid;map.disabled=!ready||!blank(p);verify.disabled=!ready||!Object.keys(p?.cells||{}).length;}
 function changed(){rev++;status.textContent='Choose one ratio unit and frequency, and a same-instrument Sheet.';controls();}
 async function apply(mode){
  const p=target();if(busy||!active()||!p||mode==='map'&&!blank(p)||mode==='verify'&&!Object.keys(p.cells||{}).length)return;
  const q=++rev,s=selection(),targetStamp=replayCanonicalJSON([p.cells||{},p.sheet_pins??null,p.sheet_settings??null,dockPanelContext(p,l)]),
   current=()=>q===rev&&active()&&target()===p&&replayCanonicalJSON(selection())===replayCanonicalJSON(s)&&
    replayCanonicalJSON([p.cells||{},p.sheet_pins??null,p.sheet_settings??null,dockPanelContext(p,l)])===targetStamp;
  busy=true;controls();status.textContent='Checking exact Fundamental projection and ratio selection…';
  try{const r=await dockRatioProject(receipt,item,ctx,s,current);if(!r||!current())return;const cells=dockRatioPlan(r);
   if(mode==='verify'){if(!dockRatioUnpinned(p)||replayCanonicalJSON(p.cells||{})!==replayCanonicalJSON(cells))throw Error('Copied cells, settings or receipt markers differ; nothing replaced.');
    status.textContent='Exact local Fundamental ratio copy verified · selected SHA-256 '+r.evidence_sha256+' · no edits made.';return;}
   if(!blank(p))throw Error('Destination Sheet changed; nothing replaced.');
   dockStopAutosave('Autosave paused · Fundamental ratio copy requires explicit save');p.cells={...cells};
   const message='Copied '+r.rows.length+' exact derived ratios locally · save workspace explicitly.';
   status.textContent=message;dockChange();if(typeof $==='function'){const banner=$('dockStatus');if(banner)banner.textContent=message;}
  }catch(e){if(current())status.textContent=e.message;}finally{busy=false;if(box.isConnected)controls();}
 }
 const map=dockButton('Copy selected Fundamental ratios into empty Sheet',()=>apply('map')),verify=dockButton('Verify selected Fundamental ratio Sheet copy',()=>apply('verify'));
 function clear(){retired=true;rev++;status.textContent='Research selection changed; refresh exact projection before copying.';controls();}
 dest.onchange=changed;box.append(dest,map,verify,status);host.append(box);changed();
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);dockTypedPivotViews.add({box,clear});
}
"""

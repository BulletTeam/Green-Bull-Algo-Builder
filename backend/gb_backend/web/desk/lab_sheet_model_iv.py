"""Explicit retained model-IV sheet source capture; no implicit live data."""
JS=r"""
function dockSheetModelIv(host,p,l,invalidate,inputs,refreshPins){
 const section=node('section',''),status=node('p',''),source=node('select',''),contract=node('select',''),minute=node('select','');
 source.setAttribute('aria-label','Saved option replay source');contract.setAttribute('aria-label','Exact retained option contract');minute.setAttribute('aria-label','Exact matched close minute');
 const [rateLabel,rate]=dockField('Explicit risk-free rate (%)','number','',{min:'-10',max:'30',step:'0.00000001'});
 const [cutoffLabel,cutoff]=dockField('Assumed expiry cutoff (IST HH:MM)','time','',{step:'60'});
 const [targetLabel,target]=dockField('Modeled IV destination cell','text','A1',{maxlength:'3'});
 let library=[],archive=null,preview=null,rev=0,busy=false;
 const show=node('pre','');show.style.whiteSpace='pre-wrap';
 const active=()=>host.isConnected&&!host.closest('[hidden]');
 function clear(){rev++;preview=null;show.textContent='';save.disabled=true;status.textContent='Select exact source, contract, completed minute, rate and nominal expiry cutoff.';}
 function changeSource(){archive=null;contract.replaceChildren(new Option('Select exact contract',''));minute.replaceChildren(new Option('Select exact close',''));clear();}
 const load=dockButton('Load saved option archive snapshots',async()=>{
  if(busy)return;const gen=epoch,req=++rev;busy=true;source.replaceChildren(new Option('Select exact saved option snapshot',''));changeSource();const expected=rev;
  try{const r=await api('/api/workspace/research/library');if(gen!==epoch||expected!==rev||!active())return;
   if(r.private!==true||!Array.isArray(r.items))throw Error('Invalid private source inventory');
   library=r.items.filter(x=>x.exchange==='OPTION_ARCHIVE'&&x.timeframe==='intraday'&&labReceiptId.test(x.report_id??'')&&labReceiptDigest.test(x.digest??''));
   for(const item of library)source.append(new Option(item.symbol+' · '+item.as_of+' · '+item.report_id.slice(0,8),item.report_id));status.textContent=library.length+' owner-pinned retained option snapshots';
  }catch(e){if(gen===epoch&&expected===rev&&active())status.textContent=e.message;}finally{busy=false;}
 });
 source.onchange=async()=>{
  const item=library.find(x=>x.report_id===source.value);changeSource();if(!item)return;
  const gen=epoch,req=rev,current=()=>gen===epoch&&req===rev&&active()&&source.value===item.report_id;
  try{const receipt=await api('/api/workspace/research/read',{report_id:item.report_id});if(!current())return;
   const report=await exactLabRead(receipt,item,item);if(!current())return;
   if(report.snapshot_kind!=='option_archive_snapshot_v1'||report.exchange!=='OPTION_ARCHIVE'||!Array.isArray(report.series)||!Array.isArray(report.timeline))throw Error('Exact retained option snapshot required');
   archive={item,report};for(const series of report.series){const c=series.contract;contract.append(new Option(c.expiry+' · '+c.strike+' '+c.option_type+' · '+c.series_id.slice(0,10),c.series_id));}
   status.textContent='Choose exact contract and matched spot/premium minute.';
  }catch(e){if(current())status.textContent=e.message;}
 };
 contract.onchange=()=>{
  clear();minute.replaceChildren(new Option('Select exact matched close',''));if(!archive)return;
  const series=archive.report.series.find(s=>s.contract.series_id===contract.value),spot=new Map(archive.report.bars.map(row=>[row.close_ms,row]));
  for(const row of series?.points||[]){const matched=spot.get(row.close_ms);if(matched&&matched.minute===row.minute&&matched.close_time===row.close_time)minute.append(new Option(row.close_time+' · option '+row.close+' · spot '+matched.close,String(row.close_ms)));}
 };
 minute.onchange=rate.oninput=cutoff.oninput=target.oninput=clear;
 function selected(){
  const cell=target.value.toUpperCase();
  if(!archive||!contract.value||!minute.value||!rate.value.trim()||!cutoff.value||!inputs[cell]||!rate.checkValidity())throw Error('Choose exact source, matched minute, explicit model assumptions and a destination cell.');
  return {body:{report_id:archive.item.report_id,series_id:contract.value,close_ms:Number(minute.value),rate_pct:rate.value,expiry_cutoff_ist:cutoff.value,expected_sha256:null},cell,sourceHash:archive.item.digest};
 }
 async function check(receipt,scope){
  if(receipt?.private!==true||receipt.live!==false||receipt.execution_eligible!==false||typeof receipt.canonical_json!=='string'||!labReceiptDigest.test(receipt.evidence_sha256??'')||!globalThis.crypto?.subtle)throw Error('Invalid modeled IV receipt');
  const bytes=new TextEncoder().encode(receipt.canonical_json);if(bytes.length>16384)throw Error('Invalid modeled IV receipt bound');
  const sha=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join(''),r=JSON.parse(receipt.canonical_json),e=r.source_receipt;
  if(sha!==receipt.evidence_sha256||r.snapshot_kind!=='option_sheet_model_iv_v1'||r.provider_reported!==false||r.point_in_time_verified!==false||r.live!==false||r.execution_eligible!==false||r.unit!=='model_IV_percent'||
    e?.report_id!==scope.body.report_id||e.evidence_sha256!==scope.sourceHash||e.contract?.series_id!==scope.body.series_id||e.close_ms!==scope.body.close_ms||
    Number(r.assumptions?.risk_free_rate_pct)!==Number(scope.body.rate_pct)||!r.assumptions?.nominal_expiry_cutoff_ist?.includes('T'+scope.body.expiry_cutoff_ist+':00+'))throw Error('Modeled IV scope/digest mismatch');
  return r;
 }
 const run=dockButton('Preview modeled IV',async()=>{
  if(busy)return;
  try{const scope=selected(),gen=epoch,req=++rev;busy=true;preview=null;save.disabled=true;show.textContent='';
   const receipt=await api('/api/workspace/labs/sheet/model-iv',scope.body);if(gen!==epoch||req!==rev||!active())return;
   const report=await check(receipt,scope);if(gen!==epoch||req!==rev||!active())return;
   if(receipt.saved!==null)throw Error('Preview unexpectedly persisted');
   preview={scope,receipt};show.textContent=JSON.stringify(report,null,2);status.textContent='Model IV '+(report.implied_volatility_pct===null?'Unavailable':report.implied_volatility_pct+'%')+' · not provider IV · SHA-256 '+receipt.evidence_sha256;save.disabled=false;
  }catch(e){if(active())status.textContent=e.message;}finally{busy=false;}
 });
 const save=dockButton('Pin modeled IV and insert formula',async()=>{
  if(busy||!preview)return;
  const old=preview,scope=old.scope,gen=epoch,req=++rev,prior=JSON.stringify([p.cells||{},p.sheet_pins||[]]);
  if((p.sheet_pins||[]).length>=8){status.textContent='Sheet already pins eight reports. Remove one first.';return;}
  if(!confirm('Save exact modeled IV evidence privately and insert/replace '+scope.cell+'? It uses the reviewed retained closes and nominal user model assumptions, not provider IV.'))return;
  busy=true;save.disabled=true;const current=()=>gen===epoch&&req===rev&&active()&&preview===old&&prior===JSON.stringify([p.cells||{},p.sheet_pins||[]]);
  try{
   const receipt=await api('/api/workspace/labs/sheet/model-iv',{...scope.body,expected_sha256:old.receipt.evidence_sha256});if(!current())return;
   const report=await check(receipt,scope);if(!current())return;
   const id=receipt.saved?.report_id;if(!labReceiptId.test(id??'')||receipt.canonical_json!==old.receipt.canonical_json||receipt.evidence_sha256!==old.receipt.evidence_sha256)throw Error('Modeled IV save receipt mismatch');
   const formula='=GB.IV("'+id+'")',cells={...(p.cells||{}),[scope.cell]:formula},ids=[...new Set([...(p.sheet_pins||[]),id])];
   const checked=await api('/api/workspace/labs/sheet/snapshot',{kind:l.kind,members:l.members,cells,report_ids:ids,...(p.sheet_settings?{sheet_settings:p.sheet_settings}:{})});if(!current())return;
   const value=checked.cells?.[scope.cell];
   if(checked.live!==false||checked.execution_eligible!==false||checked.snapshot_mode!==true||!checked.report_ids?.includes(id)||!value||
      (report.implied_volatility_pct!==null&&(value.error||Number(value.value)!==Number(report.implied_volatility_pct)))||(report.implied_volatility_pct===null&&value.error!=='UNAVAILABLE'))throw Error('Exact sheet pin verification failed');
   p.cells=cells;p.sheet_pins=ids;inputs[scope.cell].value=formula;invalidate();dockTouch();refreshPins();preview=null;show.textContent='';status.textContent='Exact modeled IV receipt pinned · '+id+' · '+scope.cell+' '+(value.error||value.value+'%');
  }catch(e){if(current())status.textContent=e.message;}finally{busy=false;if(active())save.disabled=!preview;}
 });
 save.disabled=true;
 section.append(node('h4','Pinned modeled IV from exact retained option minutes'),node('p','Model assumption only. No provider IV, current quote, forecast or trade. The chosen minute must have both exact spot and contract closes.'),load,source,contract,minute,rateLabel,cutoffLabel,targetLabel,run,save,status,show);
 host.append(section);changeSource();
}
"""

"""Literal immutable selected scan rows mapped to an explicitly chosen sheet."""
from .lab_scan_cross_section import JS as SCAN_CROSS_JS
JS=r"""
function dockScanDatasetTransfer(host,l){
 const box=node('section',''),source=node('select',''),dest=node('select',''),out=node('div',''),status=node('p','');
 source.setAttribute('aria-label','Saved selected scan dataset');dest.setAttribute('aria-label','Destination scan sheet');status.setAttribute('role','status');
 for(const p of l.panels.filter(p=>p.tool==='sheet'))dest.append(new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id));
 let items=new Map(),preview=null,rev=0,selectedCarry=null,carryVerified=false;
 const carryStatus=node('p','');carryStatus.setAttribute('role','status');
 const getCarry=()=>typeof scanDatasetCarryCurrent==='function'?scanDatasetCarryCurrent():null;
 const clearCarry=marker=>typeof scanDatasetCarryClear==='function'&&scanDatasetCarryClear(marker);
 const invalidate=()=>{dockClearLinkedHighlight();rev++;preview=null;out.replaceChildren();status.textContent='Select and preview exact scan dataset.';};
 const syncCarryStatus=()=>{
  const marker=selectedCarry||getCarry();
  carryStatus.textContent=marker?'Exact carried dataset · '+marker.selected_rows+' rows · report SHA-256 '+marker.digest+' · page SHA-256 '+marker.page_sha256+'. Use the separate Load, Preview and Map controls.':'';
  clearPending.disabled=!marker;
 };
 const clearPending=dockButton('Clear carried scan dataset',()=>{
  const marker=selectedCarry||getCarry();if(!marker)return;
  clearCarry(marker);if(source.value===marker.report_id)source.value='';
  selectedCarry=null;carryVerified=false;invalidate();syncCarryStatus();
 });
 source.onchange=()=>{if(selectedCarry&&source.value!==selectedCarry.report_id){clearCarry(selectedCarry);selectedCarry=null;carryVerified=false;}invalidate();syncCarryStatus();};
 dest.onchange=invalidate;
 syncCarryStatus();
 const load=dockButton('Load selected scan datasets',async()=>{invalidate();selectedCarry=null;carryVerified=false;const gen=epoch,req=rev,carry=getCarry();syncCarryStatus();
  try{const r=await api('/api/workspace/research/library');if(gen!==epoch||req!==rev||!box.isConnected)return;
   if(r.private!==true||!Array.isArray(r.items))throw Error('Invalid private dataset list');
   items=new Map(r.items.filter(x=>x.timeframe==='scan_result'&&/^[a-f0-9]{64}$/.test(x.digest||'')).map(x=>[x.report_id,x]));
   source.replaceChildren(new Option('Choose selected scan dataset',''),...[...items.values()].map(x=>new Option(x.exchange+' · '+x.as_of+' · '+x.digest.slice(0,12),x.report_id)));
   status.textContent=items.size+' private selected scan datasets';
   if(carry){
    // Only this exact saved report can satisfy an explicit handoff.
    // A duplicate, renamed identity or digest prefix is not sufficient.
    if(carry!==getCarry()){syncCarryStatus();status.textContent='Carried dataset changed; load again explicitly.';return;}
    const exact=r.items.filter(x=>x.report_id===carry.report_id);
    if(exact.length!==1||exact[0].timeframe!=='scan_result'||exact[0].digest!==carry.digest||!items.has(carry.report_id)){
     clearCarry(carry);syncCarryStatus();status.textContent='Exact carried dataset unavailable or changed; no substitute selected.';return;
    }
    source.value=carry.report_id;selectedCarry=carry;carryVerified=false;syncCarryStatus();
    status.textContent='Exact carried dataset selected. Choose destination and Preview exact scan mapping separately.';
   }
  }catch(e){if(gen===epoch&&req===rev&&box.isConnected)status.textContent=e.message;}
 });
 const previewButton=dockButton('Preview exact scan mapping',async()=>{
  invalidate();const item=items.get(source.value);if(!item)return;const gen=epoch,req=rev,carry=selectedCarry;
  if(carry&&(carry.ownerEpoch!==epoch||(!carryVerified&&carry!==getCarry()))){selectedCarry=null;carryVerified=false;source.value='';syncCarryStatus();status.textContent='Carried selection changed; load again explicitly.';return;}
  try{const r=await api('/api/workspace/labs/dataset/scan',{kind:l.kind,members:l.members,report_id:item.report_id,report_sha256:item.digest});
   if(gen!==epoch||req!==rev||!box.isConnected)return;
   if(r.report_id!==item.report_id||r.evidence_sha256!==item.digest||r.live!==false||r.execution_eligible!==false||
      !r.cells||!Array.isArray(r.rows)||r.rows.length<1||r.rows.length>12||Object.keys(r.cells).length!==r.rows.length*6||!/^[a-f0-9]{64}$/.test(r.scan_page_sha256||'')||
      (carry&&(carry.ownerEpoch!==epoch||selectedCarry!==carry||r.report_id!==carry.report_id||r.evidence_sha256!==carry.digest||r.scan_page_sha256!==carry.page_sha256||r.rows.length!==carry.selected_rows)))
    throw Error('Invalid exact scan mapping scope');
   preview=r;if(carry){carryVerified=true;clearCarry(carry);syncCarryStatus();}status.textContent='Exact '+r.rows.length+' selected scan rows · page SHA-256 '+r.scan_page_sha256;
   labTable(out,['Instrument','State','Close','Change %','Volume','Observed day'],r.rows.map((_,i)=>[...'ABCDEF'].map(col=>r.cells[col+(i+1)])));
   dockLinkedRowActions(out,r,'scan',(i,button)=>dockHighlightMappedRow(out,l,dest,r,i,'scan',status,button,()=>preview===r));
   dockScanCrossView(out,l,dest,r,()=>preview===r);
  }catch(e){if(gen===epoch&&req===rev&&box.isConnected)status.textContent=e.message;}
 });
 const map=dockButton('Map pinned scan rows to sheet',async()=>{
  const r=preview,p=l.panels.find(x=>x.id===dest.value&&x.tool==='sheet');
  if(!r||!p){status.textContent='Preview saved data and choose a destination sheet in this Lab.';return;}
  if(!confirm('Replace destination cells with exact literal scan values and pin the immutable selected dataset?'))return;
  const gen=epoch,req=++rev,old=JSON.stringify([p.cells||{},p.sheet_pins||[],p.sheet_settings||null]),context=dockPanelContext(p,l),stamp=JSON.stringify(context);
  try{
   const body={kind:l.kind,members:context.members,cells:r.cells,report_ids:[r.report_id]};
   if(p.sheet_settings!==undefined)body.sheet_settings=p.sheet_settings;
   const checked=await api('/api/workspace/labs/sheet/snapshot',body);
   if(gen!==epoch||req!==rev||!box.isConnected||preview!==r||dest.value!==p.id||!l.panels.includes(p)||
      JSON.stringify([p.cells||{},p.sheet_pins||[],p.sheet_settings||null])!==old||JSON.stringify(dockPanelContext(p,l))!==stamp)return;
   if(checked.snapshot_mode!==true||checked.live!==false||checked.execution_eligible!==false||
      Object.keys(r.cells).some(k=>!checked.lineage?.[k]?.some(x=>x.report_id===r.report_id&&x.evidence_sha256===r.evidence_sha256&&x.scan_page_sha256===r.scan_page_sha256)))throw Error('Pinned spreadsheet evidence did not match every literal cell');
   p.cells={...r.cells};p.sheet_pins=[r.report_id];dockChange();
  }catch(e){if(gen===epoch&&req===rev&&box.isConnected)status.textContent=e.message;}
 });
 box.append(node('h4','Selected scan rows → literal sheet'),node('p','Private immutable selected ordinary scan dataset. Every selected instrument must be in this Lab and the destination sheet context. Edited cell values no longer inherit scan lineage.'),carryStatus,clearPending,load,source,dest,previewButton,map,status,out);host.append(box);
}
""" + SCAN_CROSS_JS

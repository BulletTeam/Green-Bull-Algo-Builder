"""Explicit visible multi-sheet literal workbook preview and local append."""
JS=r"""
function dockVisibleWorkbookImport(host,l){
 const box=node('details',''),title=node('summary','Import visible workbook as new sheets'),file=node('input',''),status=node('p',''),results=node('div','');
 file.type='file';file.accept='.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';file.setAttribute('aria-label','Visible literal multi-sheet XLSX');
 status.setAttribute('role','status');box.append(title,node('p','Only bounded visible unstyled numeric/text sheets (1–8, 12 × 6 cells each, maximum 32 KiB). No formulas, macros, hidden rows/columns/sheets, external links or automatic import. Preview and select named sheets to append; existing sheets are never overwritten. Imported values are user-provided literal data, not verified market evidence.'),file);
 let preview=null,request=0,choices=[];
 const active=(gen,req,mutation)=>gen===epoch&&req===request&&mutation===dockMutation&&box.isConnected&&dockCurrent()===l;
 const reset=(message='Choose and preview a literal workbook.')=>{request++;preview=null;choices=[];results.replaceChildren();append.disabled=true;status.textContent=message;};
 const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
 function validCell(v){return typeof v==='string'&&Array.from(v).length<=96&&!/[\u0000-\u001F]/.test(v)&&(!/^\s*[=+\-@]/.test(v)||/^[+-]?[0-9]+(?:\.[0-9]+)?$/.test(v));}
 async function checked(r,sourceHash){
  if(r?.private!==true||r.live!==false||r.execution_eligible!==false||!labReceiptDigest.test(r.evidence_sha256??'')||typeof r.canonical_json!=='string'||!globalThis.crypto?.subtle)throw Error('Invalid private workbook preview');
  const raw=new TextEncoder().encode(r.canonical_json);if(raw.length>196608||await digest(raw)!==r.evidence_sha256)throw Error('Workbook preview digest mismatch');
  const data=JSON.parse(r.canonical_json);
  if(data.format!=='visible_literal_workbook_v1'||data.source_sha256!==sourceHash||data.live!==false||data.execution_eligible!==false||!Array.isArray(data.sheets)||data.sheets.length<1||data.sheets.length>8)throw Error('Workbook source or scope mismatch');
  const names=new Set();
  for(const entry of data.sheets){
   if(typeof entry.name!=='string'||!entry.name.trim()||entry.name!==entry.name.trim()||Array.from(entry.name).length>31||names.has(entry.name.toLocaleLowerCase())||
      !entry.cells||typeof entry.cells!=='object'||Array.isArray(entry.cells)||Object.keys(entry.cells).length!==entry.cell_count||entry.cell_count>72||
      Object.entries(entry.cells).some(([k,v])=>!(/^[A-F](?:[1-9]|1[0-2])$/.test(k)&&validCell(v)))||
      !labReceiptDigest.test(entry.sheet_sha256??'')||await digest(new TextEncoder().encode(replayCanonicalJSON({name:entry.name,cells:entry.cells})))!==entry.sheet_sha256)throw Error('Invalid exact worksheet preview');
   names.add(entry.name.toLocaleLowerCase());
  }
  return data;
 }
 const update=()=>{
  const selected=choices.filter(x=>x.input.checked),slots=8-l.panels.length;
  append.disabled=!preview||!selected.length||selected.length>slots;
  status.textContent=selected.length+' selected · '+slots+' remaining panel slots · existing sheets unchanged.';
 };
 const read=dockButton('Preview visible XLSX sheets',async()=>{
  reset();const chosen=file.files?.[0];if(!chosen||chosen.size>32768||chosen.size===0||!globalThis.crypto?.subtle){status.textContent='Select a visible literal XLSX file of at most 32 KiB; integrity checking is required.';return;}
  const gen=epoch,mutation=dockMutation,req=++request;read.disabled=true;status.textContent='Validating all visible workbook sheets…';
  try{
   const bytes=new Uint8Array(await chosen.arrayBuffer()),hash=await digest(bytes);if(!active(gen,req,mutation))return;
   const workbook=btoa(Array.from(bytes,b=>String.fromCharCode(b)).join(''));
   const r=await api('/api/workspace/labs/sheet/xlsx/preview-workbook',{workbook});if(!active(gen,req,mutation))return;
   const data=await checked(r,hash);if(!active(gen,req,mutation))return;
   preview={data,gen,req,mutation,receipt:r.evidence_sha256};
   for(const entry of data.sheets){
    const item=node('section',''),input=node('input','');input.type='checkbox';input.onchange=update;
    const label=node('label','');label.append(input,document.createTextNode(' '+entry.name+' · '+entry.cell_count+' literal cells'));
    item.append(label,node('p','Worksheet SHA-256 '+entry.sheet_sha256));
    const values=Object.entries(entry.cells).sort(([a],[b])=>Number(a.slice(1))-Number(b.slice(1))||a[0].localeCompare(b[0]));
    if(values.length)labTable(item,['Cell','Literal value'],values);else item.append(node('p','Blank visible sheet'));
    results.append(item);choices.push({input,entry});
   }
   update();status.textContent='Workbook SHA-256 '+data.source_sha256+' · '+data.sheets.length+' visible sheets. Select explicitly before append.';
  }catch(e){if(active(gen,req,mutation))reset(e.message);}
  finally{if(box.isConnected)read.disabled=false;}
 });
 file.onchange=()=>reset();
 const append=dockButton('Append selected literal sheets',()=>{
  const scope=preview;if(!scope||!active(scope.gen,scope.req,scope.mutation)){reset('Lab changed; preview workbook again.');return;}
  const selected=choices.filter(x=>x.input.checked).map(x=>x.entry);
  if(!selected.length||selected.length>8-l.panels.length){status.textContent='Choose sheets within available panel slots.';return;}
  const existing=new Set(l.panels.filter(x=>x.tool==='sheet'&&x.sheet_name).map(x=>x.sheet_name.toLocaleLowerCase()));
  if(selected.some(x=>existing.has(x.name.toLocaleLowerCase()))){status.textContent='A selected sheet has an existing name. Rename the existing sheet or choose different sheets; no overwrite.';return;}
  if(!confirm('Append '+selected.length+' selected visible literal sheets: '+selected.map(x=>x.name).join(', ')+'? Existing sheets stay unchanged. No market data or formulas will be imported.'))return;
  if(!active(scope.gen,scope.req,scope.mutation))return;
  const added=selected.map(x=>({id:dockId(),tool:'sheet',wide:false,note:'',sheet_name:x.name,cells:{...x.cells}}));
  // One explicit local edit; no formula execution or automatic source pins.
  // A pre-existing opt-in project autosave is paused so import cannot silently
  // update a stored revision before the user reviews the appended panels.
  if($('dockProjectAutosave').checked)dockStopAutosave('Autosave paused after literal workbook append · review and save explicitly');
  l.panels.push(...added);dockChange();$('dockStatus').textContent='Appended '+added.length+' selected literal sheets · no overwrite · save explicitly · workbook SHA-256 '+scope.data.source_sha256;
 });
 append.disabled=true;box.append(read,append,status,results);host.append(box);
}
"""

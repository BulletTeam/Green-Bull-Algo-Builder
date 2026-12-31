"""Transient exact source-row highlights for already mapped private Sheet cells."""
JS=r"""
let dockLinkedHighlightRevision=0,dockLinkedHighlightStatus=null;
function dockClearLinkedHighlight(){
 dockLinkedHighlightRevision++;
 if(dockLinkedHighlightStatus?.isConnected)dockLinkedHighlightStatus.textContent='Linked highlight cleared; preview or select exact mapped row again.';
 dockLinkedHighlightStatus=null;
 for(const el of globalThis.document?.querySelectorAll('.dock-linked-source-row,.dock-linked-target-cell,.dock-linked-source-button')||[]){
  el.classList.remove('dock-linked-source-row','dock-linked-target-cell','dock-linked-source-button');el.removeAttribute('data-linked-evidence');
  if(el.matches('button'))el.removeAttribute('aria-current');
 }
}
function dockExactDecimal(value){
 if(typeof value==='number'){if(!Number.isSafeInteger(value))return null;value=String(value);}
 if(typeof value!=='string'||!/^[-+]?[0-9]+(?:\.[0-9]+)?$/.test(value))return null;
 const neg=value.startsWith('-');let [a,b='']=value.replace(/^[-+]/,'').split('.');a=a.replace(/^0+(?=[0-9])/,'');b=b.replace(/0+$/,'');
 return (neg&&(a!=='0'||b)?'-':'')+a+(b?'.'+b:'');
}
function dockHighlightCellKeys(receipt,index,kind){
 if(!Number.isInteger(index)||index<0||index>=receipt.rows.length||index>=12)return [];
 return [...(kind==='scan'?'ABCDEF':'ABCD')].map(col=>col+(index+1));
}
function dockLinkedHighlightMatches(receipt,p,index,kind,checked){
 if(!receipt||!p||!['daily','scan'].includes(kind)||!Array.isArray(receipt.rows)||!p.sheet_pins?.includes(receipt.report_id))return false;
 const keys=dockHighlightCellKeys(receipt,index,kind),row=receipt.rows[index],refs=checked?.lineage;
 if(!keys.length||!refs||checked.snapshot_mode!==true||checked.live!==false||checked.execution_eligible!==false||!checked.report_ids?.includes(receipt.report_id)||
    keys.some(k=>!Object.hasOwn(receipt.cells,k)||p.cells?.[k]!==receipt.cells[k]))return false;
 const matches=ref=>ref?.report_id===receipt.report_id&&ref.evidence_sha256===receipt.evidence_sha256;
 if(kind==='scan'){
  return keys.every(k=>{
   const expected=receipt.lineage?.[k]?.find(matches);if(!expected)return false;
   return checked.cells?.[k]?.error===null&&refs[k]?.some(ref=>matches(ref)&&ref.scan_page_sha256===receipt.scan_page_sha256&&ref.scan_row_sha256===expected.scan_row_sha256&&ref.observation_sha256===row.observation_sha256&&ref.field===expected.field&&ref.unit===expected.unit);
  });
 }
 const [,,close,volume]=keys;
 function exactCell(k,field,expected){
  const result=checked.cells?.[k],exact=dockExactDecimal(expected);
  return exact!==null&&result?.error===null&&dockExactDecimal(result.value)===exact&&refs[k]?.some(ref=>matches(ref)&&ref.field===field&&ref.day===row.day&&ref.fetched_at===row.fetched_at&&ref.symbol===receipt.cells[keys[0]].split(':')[1]&&ref.exchange===receipt.cells[keys[0]].split(':')[0]);
 }
 if(!exactCell(close,'CLOSEAT',row.close))return false;
 // An explicitly unknown volume remains unknown; it is not a zero observation.
 return row.volume===null?checked.cells?.[volume]?.error==='UNAVAILABLE':!!exactCell(volume,'VOLUMEAT',row.volume);
}
function dockLinkedRowActions(host,receipt,kind,choose){
 const actions=node('div','');actions.className='dock-controls';actions.append(node('p','Highlight an already mapped exact row (read-only; no sheet or source edits).'));
 for(const [index,row] of receipt.rows.entries()){
  const button=dockButton('Highlight mapped '+(kind==='scan'?row.symbol:row.day),()=>choose(index,button));
  actions.append(button);
 }
 host.append(actions);
}
async function dockHighlightMappedRow(host,l,dest,receipt,index,kind,status,button,stillSelected){
 dockClearLinkedHighlight();
 const gen=epoch,request=dockLinkedHighlightRevision,id=dest.value,p=l.panels.find(x=>x.id===id&&x.tool==='sheet'),keys=p?dockHighlightCellKeys(receipt,index,kind):[];
 const marker=()=>gen===epoch&&request===dockLinkedHighlightRevision&&host.isConnected&&button.isConnected&&dest.value===id&&stillSelected()&&l.panels.includes(p);
 if(!p||p.collapsed||!keys.length||!p.sheet_pins?.includes(receipt.report_id)||keys.some(k=>p.cells?.[k]!==receipt.cells[k])){
  status.textContent='No exact visible mapped row. Select the original mapped sheet and unchanged cells; no changes made.';return;
 }
 const stamp=JSON.stringify([p.cells,p.sheet_pins,p.sheet_settings||null,dockPanelContext(p,l)]),context=dockPanelContext(p,l);
 const current=()=>marker()&&stamp===JSON.stringify([p.cells,p.sheet_pins,p.sheet_settings||null,dockPanelContext(p,l)]);
 status.textContent='Checking the existing pinned destination evidence…';
 try{
  const body={kind:l.kind,members:context.members,cells:p.cells,report_ids:p.sheet_pins};
  if(p.sheet_settings!==undefined)body.sheet_settings=p.sheet_settings;
  const checked=await api('/api/workspace/labs/sheet/snapshot',body);
  if(!current())return;
  if(!dockLinkedHighlightMatches(receipt,p,index,kind,checked))throw Error('Exact mapped row evidence no longer matches; no highlight or edits.');
  const panel=Array.from(document.querySelectorAll('#dockCanvas [data-panel]')).find(el=>el.dataset.panel===id),inputs=keys.map(k=>panel?.querySelector('input[aria-label="Cell '+k+'"]'));
  if(!panel||!panel.getClientRects().length||inputs.some((el,i)=>!el||el.value!==receipt.cells[keys[i]]||!el.getClientRects().length))throw Error('Mapped destination row is not visible; no highlight or edits.');
  const cells=inputs.map(el=>el.closest('td'));if(cells.some(el=>!el))throw Error('Mapped destination cells unavailable');
  for(const cell of cells){cell.classList.add('dock-linked-target-cell');cell.dataset.linkedEvidence=receipt.evidence_sha256;}
  const sourceRow=host.querySelectorAll('tbody tr')[index];if(sourceRow){sourceRow.classList.add('dock-linked-source-row');sourceRow.dataset.linkedEvidence=receipt.evidence_sha256;}
  button.classList.add('dock-linked-source-button');button.setAttribute('aria-current','true');button.dataset.linkedEvidence=receipt.evidence_sha256;
  dockLinkedHighlightStatus=status;status.textContent='Highlighted exact mapped row '+(index+1)+' · source SHA-256 '+receipt.evidence_sha256+' · no edits made.';
  inputs[0].scrollIntoView({block:'nearest',inline:'nearest'});
 }catch(e){if(current())status.textContent=e.message;}
}
"""

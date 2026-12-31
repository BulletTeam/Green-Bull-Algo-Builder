"""Explicit same-Lab stable sheet reference selection and receipt matching."""
JS = r"""
const dockLinkedSheetViews=new Map();
function dockInvalidateLinkedSheets(){
 for(const [id,view] of dockLinkedSheetViews){
  if(!view.host.isConnected)dockLinkedSheetViews.delete(id);
  else view.invalidate();
 }
}
function dockGraphNeeded(lab){return !!lab?.panels?.some(p=>p.tool==='sheet'&&Object.values(p.cells||{}).some(v=>v.startsWith('=')&&v.includes('GB.CELL')));}
function dockGraphInput(lab){
 const panels=lab.panels.filter(p=>p.tool==='sheet').map(p=>{
  const q={id:p.id,tool:'sheet',wide:!!p.wide,note:'',cells:structuredClone(p.cells||{}),sheet_name:(p.sheet_name||'Sheet').trim(),sheet_settings:structuredClone(p.sheet_settings||{}),sheet_pins:[...(p.sheet_pins||[])]};
  if(p.group_id)q.group_id=p.group_id;else if(p.context)q.context=structuredClone(p.context);return q;
 });
 const out={id:lab.id,name:lab.name,kind:lab.kind,members:structuredClone(lab.members),strategy:structuredClone(lab.strategy??null),panels};
 if(lab.groups?.length)out.groups=structuredClone(lab.groups.filter(g=>panels.some(p=>p.group_id===g.id)));
 return out;
}
async function dockGraphDigest(value){
 if(!globalThis.crypto?.subtle||!globalThis.TextEncoder)throw Error('Workbook receipt hash unavailable');
 const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(value)));
 return Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,'0')).join('');
}
async function dockGraphMatch(packet,draft,target){
 if(!packet||packet.lab_id!==draft.id||packet.live!==false||packet.execution_eligible!==false||packet.external_links!==false||
  packet.method!=='bounded_same_lab_sheet_graph_v1'||packet.market_inputs!=='owned_immutable_report_pins_only'||!Array.isArray(packet.sheets)||packet.sheets.length!==draft.panels.length)
  throw Error('Invalid linked sheet graph scope');
 const raw={...packet};delete raw.evidence_sha256;
 if(await dockGraphDigest(raw)!==packet.evidence_sha256)throw Error('Linked sheet receipt digest mismatch');
 const ids=new Set(),same=(a,b)=>replayCanonicalJSON(a)===replayCanonicalJSON(b);
 for(const entry of packet.sheets){
  const m=entry.sheet,p=draft.panels.find(x=>x.id===m?.sheet_id),group=draft.groups?.find(g=>g.id===p?.group_id);
  const selected=group?.context||p?.context||draft;
  const normalize=members=>members.map(x=>({exchange:x.exchange,symbol:x.symbol,weight:String(x.weight)}));
  if(!p||ids.has(p.id)||m.name!==p.sheet_name||!same(m.members,normalize(selected.members))||!same(m.cells,p.cells)||!same(m.settings,p.sheet_settings)||
   !same(m.report_ids,p.sheet_pins)||!Array.isArray(m.source_pins)||m.source_pins.length!==p.sheet_pins.length||
   m.source_pins.some((r,i)=>r.report_id!==p.sheet_pins[i]||!(/^[0-9a-f]{64}$/).test(r.evidence_sha256||''))||
   await dockGraphDigest(m)!==entry.input_sha256||entry.result?.execution_eligible!==false||entry.result.live!==false)
   throw Error('Linked sheet input identity mismatch');
  ids.add(p.id);
 }
 for(const entry of packet.sheets)for(const refs of Object.values(entry.references||{})){
  if(!Array.isArray(refs)||refs.some(ref=>!packet.sheets.some(s=>s.sheet.sheet_id===ref.sheet_id&&s.input_sha256===ref.input_sha256&&Object.hasOwn(s.sheet.cells,ref.cell))))throw Error('Linked sheet reference evidence mismatch');
 }
 const chosen=packet.sheets.find(s=>s.sheet.sheet_id===target);if(!chosen)throw Error('Requested sheet absent');return chosen;
}
function dockGraphPicker(host,p,lab,inputs,changed,status){
 if(!lab?.panels)return;
 const source=node('select','');source.setAttribute('aria-label','Linked source sheet');
 function loadSources(){const selected=source.value;source.replaceChildren();for(const s of lab.panels.filter(x=>x.tool==='sheet'&&x.id!==p.id))source.append(new Option((s.sheet_name||'Sheet')+' · '+s.id.slice(0,8),s.id));if([...source.options].some(o=>o.value===selected))source.value=selected;}
 loadSources();source.onfocus=loadSources;
 if(!source.options.length){host.append(node('p','Add another sheet in this Lab to link cells.'));return;}
 const [srcLabel,src]=dockField('Linked source cell','text','A1',{maxlength:'3'}),[dstLabel,dst]=dockField('Linked destination cell','text','A1',{maxlength:'3'});
 const sl=node('label','Linked source sheet');sl.append(source);
 host.append(sl,srcLabel,dstLabel,dockButton('Insert exact sheet cell reference',()=>{
  const from=src.value.toUpperCase(),to=dst.value.toUpperCase(),s=lab.panels.find(x=>x.id===source.value&&x.tool==='sheet'&&x.id!==p.id);
  if(!s||!(/^([A-F])(?:[1-9]|1[0-2])$/).test(from)||!inputs[to]){status.textContent='Choose another same-Lab sheet and valid cells';return;}
  if(p.cells[to]&&!confirm('Replace destination cell?'))return;
  p.cells[to]='=GB.CELL("'+s.id+'","'+from+'")';inputs[to].value=p.cells[to];changed();dockTouch();
 }),node('p','References use stable sheet IDs, not names. Linked graph market functions require explicitly pinned immutable reports.'));
}
"""

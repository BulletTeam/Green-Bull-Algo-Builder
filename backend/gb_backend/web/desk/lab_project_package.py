"""Explicit selected-panel package review; private save, no implicit sharing."""
HTML = """
<section id="dockPackagePanel" hidden aria-label="Selected project evidence package"><h4>Selected revision evidence package</h4>
<p>Choose only panels you intend to include. Hidden panels, holdings books, structured private execution/attachment records and attachment bytes are excluded. Selected free text may contain personal content; review it. Included source data is a typed projection with its own SHA, not the entire original report. For selected linked sheets with a modeled IV pin, choose every visible dependency; private model/source IDs and underlying rows are excluded, replaced by a display-only model alias. Notebook citations are excluded by default. Only separately selected research snapshot/range, retained match or historical chart-revision summaries can be included; private source IDs, original observations, rules, drawing points/prices and strategy/run citations stay excluded. Unpinned tools remain configuration only.</p>
<div id="dockPackageChoices"></div><div class="dock-controls"><button id="dockPackagePreview" type="button" disabled>Preview selected package</button><button id="dockPackageDownload" type="button" disabled>Download selected package JSON</button><button id="dockPackageSave" type="button" disabled>Save selected package privately</button><button id="dockPackageClose" type="button">Close package</button></div><p id="dockPackageStatus" role="status"></p><pre id="dockPackageReview"></pre></section>
"""
CSS = """
#dockPackageChoices label{display:block;margin:.4rem 0;overflow-wrap:anywhere}
#dockPackageChoices .package-citations{margin-left:1rem}#dockPackageChoices .package-citations[hidden]{display:none}
#dockPackageReview{white-space:pre-wrap;overflow-wrap:anywhere;max-height:24rem;overflow:auto}
"""
JS = r"""
let dockPackageScope=null,dockPackageReceipt=null,dockPackageRequest=0;
function dockPackageClearReceipt(){dockPackageReceipt=null;$('dockPackageReview').textContent='';$('dockPackageDownload').disabled=true;$('dockPackageSave').disabled=true;}
function dockPackageReset(){dockPackageRequest++;dockPackageScope=null;dockPackageClearReceipt();$('dockPackagePanel').hidden=true;$('dockPackageChoices').replaceChildren();$('dockPackageStatus').textContent='';$('dockPackagePreview').disabled=true;}
function dockPackageCurrent(scope){return scope&&scope===dockPackageScope&&scope.gen===epoch&&scope.id===dockProject?.project_id&&scope.id===dockRevisionProject&&String(scope.revision)===$('dockRevisions').value&&!dockPersistenceBusy()&&!$('dockPackagePanel').hidden&&$('dockPackagePanel').getClientRects().length>0;}
function dockPackageSelected(){return Array.from($('dockPackageChoices').querySelectorAll('input[data-package-panel]:checked'),x=>({lab_id:x.dataset.lab,panel_id:x.dataset.panel})).sort((a,b)=>(a.lab_id+a.panel_id).localeCompare(b.lab_id+b.panel_id));}
function dockPackageCitations(){return Array.from($('dockPackageChoices').querySelectorAll('input[data-package-citation]:checked:not(:disabled)'),x=>({lab_id:x.dataset.lab,panel_id:x.dataset.panel,index:Number(x.dataset.index),ref_sha256:x.dataset.digest})).sort((a,b)=>(a.lab_id+a.panel_id).localeCompare(b.lab_id+b.panel_id)||a.index-b.index);}
function dockPackageChanged(){dockPackageRequest++;dockPackageClearReceipt();const n=dockPackageSelected().length,k=dockPackageCitations().length;$('dockPackagePreview').disabled=!dockPackageCurrent(dockPackageScope)||n<1||n>8||k>8;$('dockPackageStatus').textContent=n>8?'Select at most eight panels':k>8?'Select at most eight explicit citation summaries':n+' selected'+(k?' · '+k+' redacted citation summary selected':'')+' · preview exact content before saving or sharing';}
const dockPackageCitationLabel={research_snapshot:'research snapshot',research_range:'research range',scan_match:'retained scan match',chart_drawing_revision:'historical chart revision'};
async function dockPackageCitationDigest(ref){
 if(!globalThis.crypto?.subtle||!ref||typeof ref!=='object'||Array.isArray(ref)||Object.values(ref).some(x=>!(typeof x==='string'||Number.isSafeInteger(x))))throw Error('Invalid saved citation identity');
 const raw=JSON.stringify(Object.fromEntries(Object.keys(ref).sort().map(k=>[k,ref[k]])));
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(raw))),b=>b.toString(16).padStart(2,'0')).join('');
}
$('dockPackageClose').onclick=dockPackageReset;
$('dockPreparePackage').onclick=async()=>{
 dockPackageReset();if(!dockProject||dockPersistenceBusy()||dockRevisionProject!==dockProject.project_id||!$('dockRevisions').value)return;
 const scope={gen:epoch,id:dockProject.project_id,revision:Number($('dockRevisions').value)},req=++dockPackageRequest;dockPackageScope=scope;$('dockPackagePanel').hidden=false;$('dockPackageStatus').textContent='Reading exact saved revision…';
 try{
  const project=await api('/api/workspace/labs/projects/revision',{project_id:scope.id,revision:scope.revision});if(!dockPackageCurrent(scope)||req!==dockPackageRequest)return;
  if(project.project_id!==scope.id||project.revision!==scope.revision||!labReceiptDigest.test(project.evidence_sha256??'')||project.live!==false||project.execution_eligible!==false||!Array.isArray(project.layout?.labs))throw Error('Invalid saved project scope');
  scope.hash=project.evidence_sha256;
  const fragment=document.createDocumentFragment();
  for(const lab of project.layout.labs)for(const p of lab.panels)if(!p.collapsed){
   const checkbox=node('input','');checkbox.type='checkbox';checkbox.dataset.lab=lab.id;checkbox.dataset.panel=p.id;checkbox.dataset.packagePanel='1';
   const label=node('label','');label.append(checkbox,document.createTextNode(' '+lab.name+' · '+(DOCK_REGISTRY[p.tool]?.title||p.tool)+(p.sheet_name?' · '+p.sheet_name:p.notebook?.title?' · '+p.notebook.title:p.tool==='notes'&&p.note?' · '+p.note.slice(0,90):'')+' · '+p.id.slice(0,8)));fragment.append(label);
   const refs=p.tool==='notes'?(p.notebook?.citations||[]):[],children=node('div','');
   children.className='package-citations';children.hidden=true;
   if(!Array.isArray(refs)||refs.length>8)throw Error('Invalid saved Notebook citations');
   for(let index=0;index<refs.length;index++){
    const ref=refs[index],kind=dockPackageCitationLabel[ref?.kind];if(!kind)continue;
    const digest=await dockPackageCitationDigest(ref);if(!dockPackageCurrent(scope)||req!==dockPackageRequest)return;
    const child=node('input','');child.type='checkbox';child.disabled=true;child.dataset.packageCitation='1';child.dataset.lab=lab.id;child.dataset.panel=p.id;child.dataset.index=String(index);child.dataset.digest=digest;child.onchange=dockPackageChanged;
    const text='Redacted '+kind+' citation '+(index+1)+' · '+(ref.created_at||'saved identity')+' · SHA '+digest.slice(0,12);
    const sub=node('label','');sub.append(child,document.createTextNode(' '+text));children.append(sub);
   }
   checkbox.onchange=()=>{children.hidden=!checkbox.checked;for(const child of children.querySelectorAll('input')){child.disabled=!checkbox.checked;if(!checkbox.checked)child.checked=false;}dockPackageChanged();};
   if(children.childElementCount)fragment.append(children);
  }
  if(!dockPackageCurrent(scope)||req!==dockPackageRequest)return;
  $('dockPackageChoices').append(fragment);dockPackageChanged();
 }catch(e){if(dockPackageCurrent(scope)&&req===dockPackageRequest)$('dockPackageStatus').textContent=e.message;}
};
async function dockPackageValidate(r,scope,selected,citations){
 if(r?.private!==true||r.live!==false||r.execution_eligible!==false||r.project_id!==scope.id||r.revision!==scope.revision||!labReceiptDigest.test(r.evidence_sha256??'')||typeof r.canonical_json!=='string'||!globalThis.crypto?.subtle)throw Error('Invalid selected package receipt');
 const bytes=new TextEncoder().encode(r.canonical_json);if(bytes.length>524288)throw Error('Selected package exceeds bound');
 const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
 const report=JSON.parse(r.canonical_json);
 const pairKey=x=>x.lab_id+':'+x.panel_id, exact=x=>Array.isArray(x)&&JSON.stringify(x.map(pairKey).sort())===JSON.stringify(selected.map(pairKey).sort());
 const citationKey=x=>pairKey(x)+':'+x.index+':'+x.ref_sha256,exactCitations=x=>Array.isArray(x)&&JSON.stringify(x.map(citationKey).sort())===JSON.stringify(citations.map(citationKey).sort());
 const summarized=Array.isArray(report.artifacts)?report.artifacts.flatMap(a=>(a.citation_summaries||[]).map(c=>({lab_id:a.lab_id,panel_id:a.panel_id,index:c.index,ref_sha256:c.ref_sha256}))):null;
 if(digest!==r.evidence_sha256||report.snapshot_kind!=='selected_lab_project_package_v1'||report.project?.project_id!==scope.id||report.project.revision!==scope.revision||report.project.project_sha256!==scope.hash||report.live!==false||report.execution_eligible!==false||report.complete_project!==false||!exact(r.selections)||!exact(report.selections)||!exact(report.artifacts)||!Array.isArray(report.source_reports)||!exactCitations(r.citation_selections??[])||!exactCitations(report.citation_selections??[])||!exactCitations(summarized))throw Error('Selected package scope or digest mismatch');
 return report;
}
async function dockPackageSend(save){
 const scope=dockPackageScope,selected=dockPackageSelected(),citations=dockPackageCitations(),previous=dockPackageReceipt;
 if(!dockPackageCurrent(scope)||!scope.hash||selected.length<1||selected.length>8||citations.length>8||save&&!previous)return;
 if(save&&!confirm('Save this exact selected package privately? It contains the reviewed selected authored text and typed pinned-source projections. Modeled IV aliases are display-only; only separately selected redacted Notebook summaries are included, without private source identities or rows. No sharing will occur. SHA-256 '+previous.evidence_sha256))return;
 const req=++dockPackageRequest,current=()=>dockPackageCurrent(scope)&&req===dockPackageRequest;
 $('dockPackagePreview').disabled=true;$('dockPackageSave').disabled=true;$('dockPackageDownload').disabled=true;
 try{
  const body={project_id:scope.id,revision:scope.revision,project_sha256:scope.hash,selections:selected,expected_sha256:save?previous.evidence_sha256:null};
  if(citations.length)body.citation_selections=citations;
  const r=await api('/api/workspace/labs/projects/package',body);if(!current())return;
  const report=await dockPackageValidate(r,scope,selected,citations);if(!current())return;
  if(save&&(r.evidence_sha256!==previous.evidence_sha256||r.canonical_json!==previous.canonical_json||!labReceiptId.test(r.saved?.report_id??'')||!Number.isFinite(Date.parse(r.saved.created_at))))throw Error('Private package save receipt mismatch');
  if(!save&&r.saved!==null)throw Error('Preview unexpectedly persisted');
  dockPackageReceipt=r;$('dockPackageReview').textContent=JSON.stringify(report,null,2);
  $('dockPackageStatus').textContent=(save?'Saved privately in Research Library · ':'Preview only · ')+report.artifacts.length+' panels · '+report.source_reports.length+' pinned reports'+(citations.length?' · '+citations.length+' redacted citation summaries':'')+' · SHA-256 '+r.evidence_sha256;
  if(save)refreshResearchLibrary();
 }catch(e){if(current()){dockPackageClearReceipt();$('dockPackageStatus').textContent=e.message;}}
 finally{if(current()){$('dockPackagePreview').disabled=false;$('dockPackageSave').disabled=!dockPackageReceipt;$('dockPackageDownload').disabled=!dockPackageReceipt;}}
}
$('dockPackagePreview').onclick=()=>dockPackageSend(false);
$('dockPackageSave').onclick=()=>dockPackageSend(true);
$('dockPackageDownload').onclick=()=>{
 if(!dockPackageCurrent(dockPackageScope)||!dockPackageReceipt)return;
 const r=dockPackageReceipt;dockDownload('greenbull-selected-project-package.json',JSON.stringify({format:'selected_lab_project_package_v1',evidence_sha256:r.evidence_sha256,canonical_json:r.canonical_json},null,2));
};
"""

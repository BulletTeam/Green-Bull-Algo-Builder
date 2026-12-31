"""User-added research docks. Existing data and chart adapters, no execution."""
from . import lab_tools, lab_artifacts, lab_market_workbench, lab_engine_views, portfolio_book_view, option_risk_view, lab_linked_replay, lab_dataset_transform, lab_commands, lab_acquired_replay, lab_project_package, lab_saved_scan, lab_shape_templates, lab_saved_setup
from gb_backend.ai.lab_layout import tool_registry
from .lab_completed_run_workbench import JS as COMPLETED_RUN_WORKBENCH_JS
import json
HTML = """
<section id="labDock" class="research-card" aria-labelledby="dockHeading">
<h3 id="dockHeading">Modular Research Workspace</h3>
<p>Research-only · saved selections are not orders or actual holdings.</p>
<div class="dock-controls"><label>New Lab<select id="dockKind"><option value="stock">Stock Lab</option><option value="portfolio">Portfolio Lab</option><option value="options">Options Lab</option></select></label><button id="dockNew" type="button">New blank Lab</button><button id="dockTemplate" type="button">New starter template</button><button id="dockUndo" type="button" disabled>Undo workspace edit</button><button id="dockRedo" type="button" disabled>Redo workspace edit</button><button id="dockSave" type="button">Save workspace</button><button id="dockLoad" type="button">Restore workspace</button><button id="dockRefresh" type="button">Refresh observations</button></div>
<div class="dock-controls"><label>Project name<input id="dockProjectName" maxlength="60"></label><button id="dockSaveAs" type="button">Save as project</button><button id="dockUpdateProject" type="button" disabled>Update project</button><button id="dockListProjects" type="button">List saved projects</button><label>Saved projects<select id="dockProjects"></select></label><button id="dockOpenProject" type="button" disabled>Open project</button></div><div class="dock-controls"><label>Project tags<input id="dockProjectTags" maxlength="263" placeholder="Comma-separated tags"></label><label><input id="dockProjectFavorite" type="checkbox"> Favorite project</label><label>Checkpoint name (next manual save)<input id="dockProjectCheckpoint" maxlength="60"></label><label><input id="dockProjectAutosave" type="checkbox" disabled> Autosave this named project</label><label>Search saved projects<input id="dockProjectSearch" type="search" maxlength="60"></label><label><input id="dockProjectFavoritesOnly" type="checkbox"> Favorites only</label></div><p id="dockAutoStatus" role="status"></p><p id="dockProjectStatus" role="status"></p><div class="dock-controls"><button id="dockLoadRevisions" type="button" disabled>Project revision history</button><label>Saved revision<select id="dockRevisions" aria-label="Saved project revision"></select></label><button id="dockRestoreRevision" type="button" disabled>Restore revision locally</button><button id="dockExportRevision" type="button" disabled>Export revision JSON</button><button id="dockPreparePackage" type="button" disabled>Prepare selected evidence package</button></div><p id="dockRevisionStatus" role="status"></p>""" + lab_project_package.HTML + """<p id="dockStatus" role="status"></p><p id="dockDataStatus" role="status"></p><div id="dockTabs" class="dock-controls"></div>
<div id="dockSelection"></div>
<fieldset id="dockChartControls" hidden><legend>Workspace charts</legend>
<label>Chart mode<select id="dockChartMode"><option value="independent">Independent</option><option value="linked">Linked</option></select></label>
<label><input id="dockSyncCrosshair" type="checkbox"> Sync crosshair</label>
<label><input id="dockSyncTimeframe" type="checkbox"> Sync timeframe</label>
<p>Linked charts share the time cursor, not the price level.</p><p id="dockChartPrefsStatus" role="status"></p></fieldset>
<div class="dock-controls"><label>Search tools<input id="dockSearch" type="search"></label><label>Add at slot<select id="dockSlot" aria-label="Add tool at slot"></select></label></div>
""" + lab_shape_templates.HTML + lab_commands.HTML + """
<div class="dock-shell"><aside id="dockTools" aria-label="Research toolbox"></aside><div id="dockCanvas" aria-label="Research docks"></div></div>
</section>
"""
CSS = """
.dock-linked-target-cell,.dock-linked-source-row{outline:2px solid #16a34a;outline-offset:-2px}.dock-linked-source-button{outline:2px solid #16a34a;outline-offset:2px}#labDock{min-width:0;overflow-wrap:anywhere}#dockChartControls{min-width:0;margin:6px 0}#dockChartControls label{display:inline-block;margin-inline-end:12px}.dock-controls{display:flex;flex-wrap:wrap;align-items:end;gap:6px;margin:6px 0}.dock-controls label{flex:1 1 8rem;min-width:0}.dock-controls input,.dock-controls select{box-sizing:border-box;width:100%}.dock-shell{display:grid;grid-template-columns:minmax(8rem,1fr) minmax(0,4fr);gap:8px}.dock-shell aside{display:flex;flex-direction:column;gap:5px;min-width:0}.dock-shell aside button{text-align:left}#dockCanvas{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;align-items:start;min-width:0;min-height:10rem}.dock-panel{min-width:0;border:1px solid #64748b;border-radius:8px;padding:8px;overflow:hidden}.dock-wide{grid-column:1/-1}.dock-panel header{display:flex;flex-wrap:wrap;align-items:center;gap:4px}.dock-panel header strong{flex:1 1 6rem}.dock-panel textarea{width:100%;min-height:8rem;box-sizing:border-box}.dock-panel .evidence-scroll{overflow:auto;max-height:20rem}.dock-panel .gb-chart-plot svg{width:100%}.dock-active{outline:2px solid #10b981}.dock-drop{grid-column:1/-1;border:1px dashed #64748b;border-radius:8px;padding:12px}
@media(max-width:700px){.dock-shell{grid-template-columns:1fr}.dock-shell aside{flex-direction:row;flex-wrap:wrap}#dockCanvas{grid-template-columns:1fr}}
"""
JS = r"""
const DOCK_TOOLS=Object.fromEntries(Object.entries(DOCK_REGISTRY).map(([key,r])=>[key,[r.title,r.kinds]]));
const DOCK_EVIDENCE_TOOLS=["microscope","telescope","dna","movement","distribution","timeline","replay","workbench","financial","research_export"];
let dockState=null,dockVersion=0,dockMutation=0,dockRequest=0,dockSelectionRequest=0,dockPersist=0,dockRenderers=[],dockCache=null,dockDataTask=null;
let dockProject=null,dockProjectRequest=0,dockProjectBusy=false,dockLayoutBusy=false,dockFocus=null,dockReadController=null;
let dockProjectItems=[],dockAutoTimer=null,dockAutoLast=0;
function dockStopAutosave(reason=''){clearTimeout(dockAutoTimer);dockAutoTimer=null;$('dockProjectAutosave').checked=false;$('dockAutoStatus').textContent=reason;}
function dockScheduleAutosave(){
 clearTimeout(dockAutoTimer);dockAutoTimer=null;
 if(!$('dockProjectAutosave').checked||!dockProject||!dockState)return;
 const gen=epoch,project=dockProject.project_id;
 $('dockAutoStatus').textContent='Unsaved changes · scheduled autosave';
 dockAutoTimer=setTimeout(()=>{dockAutoTimer=null;if(gen!==epoch||dockProject?.project_id!==project||!$('dockProjectAutosave').checked)return;
  if(dockPersistenceBusy()){dockScheduleAutosave();return;}dockSaveProject(true,true);
 },Math.max(3000,15000-(Date.now()-dockAutoLast)));
}
function dockMetadata(){const tags=$('dockProjectTags').value.split(',').map(x=>x.trim()).filter(Boolean);
 if(tags.length>8||tags.some(x=>x.length>32)||new Set(tags.map(x=>x.toLowerCase())).size!==tags.length)throw Error('Use up to eight distinct tags, 32 characters each');
 return {tags,favorite:$('dockProjectFavorite').checked,checkpoint:''};
}
function dockMetaRestore(){const m=dockState?.project_meta;$('dockProjectTags').value=m?.tags.join(', ')||'';$('dockProjectFavorite').checked=m?.favorite===true;$('dockProjectCheckpoint').value='';}
function dockMetaEdit(){if(!dockState)return;try{dockState.project_meta=dockMetadata();dockTouch();}catch(e){dockStopAutosave(e.message);$('dockProjectStatus').textContent=e.message;}}
function dockProjectListRender(preferred=$('dockProjects').value){const select=$('dockProjects'),search=$('dockProjectSearch').value.trim().toLowerCase(),favorites=$('dockProjectFavoritesOnly').checked;
 select.replaceChildren();for(const item of dockProjectItems){const m=item.project_meta;
  if(favorites&&m?.favorite!==true||search&&![item.name,...(m?.tags||[]),m?.checkpoint||''].join(' ').toLowerCase().includes(search))continue;
  select.append(new Option((m?.favorite?'★ ':'')+item.name+' · revision '+item.revision+(m?.tags?.length?' · '+m.tags.join(', '):''),item.project_id));}
 if([...select.options].some(x=>x.value===preferred))select.value=preferred;dockProjectControls();
}

const dockPersistenceBusy=()=>dockProjectBusy||dockLayoutBusy||dockChartPrefBusy;
const dockChartDefaults=()=>({mode:'independent',crosshair:false,timeframe:false});
let dockChartPrefs=dockChartDefaults(),dockChartPrefBusy=false,dockChartPrefRequest=0,dockChartCursor=null;
const dockCharts=new Map(),dockChartStates=new Map(),dockLinkedFrames=new Map();
const dockChartLinks=setting=>dockChartPrefs.mode==='linked'&&dockChartPrefs[setting];
function dockChartValid(p){return p&&['independent','linked'].includes(p.mode)&&typeof p.crosshair==='boolean'&&typeof p.timeframe==='boolean';}
function dockChartReset(p){
 dockChartPrefRequest++;dockChartPrefBusy=false;dockChartPrefs=dockChartValid(p)?p:dockChartDefaults();
 dockChartStates.clear();dockLinkedFrames.clear();dockChartCursor=null;$('dockChartPrefsStatus').textContent='';
}
function dockChartControls(l){
 $('dockChartControls').hidden=!l?.panels.some(p=>p.tool==='chart');
 $('dockChartMode').value=dockChartPrefs.mode;
 $('dockSyncCrosshair').checked=dockChartPrefs.crosshair;
 $('dockSyncTimeframe').checked=dockChartPrefs.timeframe;
 $('dockChartMode').disabled=dockPersistenceBusy();
 for(const id of ['dockSyncCrosshair','dockSyncTimeframe'])$(id).disabled=dockPersistenceBusy()||dockChartPrefs.mode!=='linked';
}
function dockChartClearCursor(){
 dockChartCursor=null;for(const view of dockCharts.values())view.chart.setLinkedCursor(null);
}
function dockChartCursorFrom(view,time){
 if(dockCharts.get(view.id)!==view||!dockChartLinks('crosshair'))return;
 if(time===null&&dockChartCursor!==view.id)return;
 dockChartCursor=time===null?null:view.id;
 for(const target of dockCharts.values())target.chart.setLinkedCursor(target===view?null:time);
}
function dockChartFrame(view){
 return dockChartLinks('timeframe')?(dockLinkedFrames.get(view.lab)||'daily'):view.state.timeframe;
}
function dockChartApply(){
 dockChartClearCursor();
 for(const view of dockCharts.values())view.show();
}
async function dockChartSave(next){
 const project=dockProject;if(!project)return;
 const gen=epoch,req=++dockChartPrefRequest;
 dockChartPrefBusy=true;dockProjectControls();$('dockChartPrefsStatus').textContent='Saving chart preferences…';
 try{
  const r=await api('/api/workspace/labs/projects/chart-preferences',{project_id:project.project_id,...next});
  if(gen!==epoch||req!==dockChartPrefRequest)return;
  if(r?.project_id!==project.project_id||!dockChartValid(r.chart_preferences)||
     ['mode','crosshair','timeframe'].some(k=>r.chart_preferences[k]!==next[k]))throw Error('Invalid chart preference receipt');
  $('dockChartPrefsStatus').textContent='Chart preferences saved · layout unchanged';
 }catch(e){
  if(gen!==epoch||req!==dockChartPrefRequest)return;
  $('dockChartPrefsStatus').textContent='Chart preferences not saved · '+e.message;
 }finally{
  if(gen===epoch&&req===dockChartPrefRequest){dockChartPrefBusy=false;dockProjectControls();}
 }
}
function dockChartChange(){
 if(dockPersistenceBusy())return;
 const next={mode:$('dockChartMode').value,crosshair:$('dockSyncCrosshair').checked,timeframe:$('dockSyncTimeframe').checked};
 if(!dockChartValid(next))return;
 const was=dockChartLinks('timeframe');dockChartPrefs=next;
 if(!was&&dockChartLinks('timeframe')){
  const first=dockCharts.values().next().value;if(first)dockLinkedFrames.set(first.lab,first.state.timeframe);
 }
 dockChartControls(dockState?dockCurrent():null);dockChartApply();
 if(dockProject)dockChartSave(next);else $('dockChartPrefsStatus').textContent='Local draft · save as a named project to remember chart preferences';
}
for(const id of ['dockChartMode','dockSyncCrosshair','dockSyncTimeframe'])$(id).onchange=dockChartChange;

let dockUndoStack=[],dockRedoStack=[],dockLastState=null;
const DOCK_TEMPLATES={stock:['chart','metrics','relative_strength','notes'],portfolio:['allocation','performance','correlation','stress'],options:['payoff','greeks','premium','scenario']};
function dockHistoryControls(){$('dockUndo').disabled=!dockUndoStack.length;$('dockRedo').disabled=!dockRedoStack.length;}
function dockRemember(){
 if(JSON.stringify(dockState)===JSON.stringify(dockLastState))return;
 dockUndoStack.push(structuredClone(dockLastState));if(dockUndoStack.length>20)dockUndoStack.shift();
 dockRedoStack=[];dockLastState=structuredClone(dockState);dockHistoryControls();
}
function dockResetHistory(){dockUndoStack=[];dockRedoStack=[];dockLastState=structuredClone(dockState);dockHistoryControls();}
function dockHistoryStep(undo){
 const from=undo?dockUndoStack:dockRedoStack,to=undo?dockRedoStack:dockUndoStack;if(!from.length)return;
 to.push(structuredClone(dockState));dockState=from.pop();dockLastState=structuredClone(dockState);
 dockFocus=null;dockMutation++;dockSelectionRequest++;dockMetaRestore();renderDock();dockHistoryControls();dockScheduleAutosave();
}
$('dockUndo').onclick=()=>dockHistoryStep(true);$('dockRedo').onclick=()=>dockHistoryStep(false);
const dockEvidenceCache=new Map();
let dockRevisionRequest=0,dockRevisionProject=null;
const dockId=()=>crypto.randomUUID();
const dockCurrent=()=>dockState.labs.find(l=>l.id===dockState.active);
const dockButton=(label,fn)=>{const b=node('button',label);b.type='button';b.onclick=fn;return b;};
function dockNew(kind,template=false){
 if(!dockState)dockState={active:null,labs:[]};
 if(dockState.labs.length>=4){$('dockStatus').textContent='Maximum four labs';return;}
 const lab={id:dockId(),name:kind[0].toUpperCase()+kind.slice(1)+' Lab '+(dockState.labs.length+1),kind,members:[],strategy:null,panels:[]};
 if(template)lab.panels=DOCK_TEMPLATES[kind].map(tool=>({id:dockId(),tool,wide:false,note:''}));
 dockState.labs.push(lab);dockState.active=lab.id;dockChange();
}
function dockDispose(){dockClearLinkedHighlight();dockTypedPivotInvalidateAll();dockChartClearCursor();for(const view of dockCharts.values())view.remember();dockCharts.clear();for(const c of dockRenderers)c.dispose();dockRenderers=[];dockReadController?.abort();dockReadController=null;}
function clearDock(){
 dockCommandsClose(false);linkedReplayReset();acquiredReplayReset();
 dockStopAutosave();dockShapeReset();dockProjectItems=[];$('dockProjectSearch').value='';$('dockProjectFavoritesOnly').checked=false;dockResetRevisions();dockProjectRequest++;dockProject=null;dockProjectBusy=false;dockLayoutBusy=false;dockFocus=null;dockChartReset();dockChartControls(null);dockEvidenceCache.clear();$('dockProjects').replaceChildren();$('dockProjectName').value='';$('dockProjectStatus').textContent='';$('dockUpdateProject').disabled=true;$('dockOpenProject').disabled=true;$('dockSaveAs').disabled=true;$('dockListProjects').disabled=false;
 dockRequest++;dockSelectionRequest++;dockPersist++;dockMutation++;dockDispose();dockCache=null;dockDataTask=null;dockModelCache=null;dockVersion=0;dockState=null;dockMetaRestore();
 for(const id of ['dockTabs','dockSelection','dockTools','dockCanvas','dockStatus','dockDataStatus'])$(id).replaceChildren();
 $('dockSearch').value='';$('dockSlot').replaceChildren();$('dockKind').value='stock';$('dockSave').disabled=true;$('dockLoad').disabled=false;$('dockRefresh').disabled=true;
 $('dockCanvas').append(node('p','Create a blank Lab or restore your saved workspace.'));dockResetHistory();
}
function dockChange(){dockClearLinkedHighlight();dockMutation++;dockSelectionRequest++;dockRemember();renderDock();dockScheduleAutosave();}
function dockTouch(){dockClearLinkedHighlight();dockTypedPivotInvalidateAll();dockMutation++;dockInvalidateLinkedSheets();dockRemember();dockShapeControls();dockScheduleAutosave();}
function dockContext(l=dockCurrent()){const value={kind:l.kind,members:l.members,strategy:l.strategy};if(l.kind==='portfolio'&&l.benchmark)value.benchmark=l.benchmark;if(l.kind==='portfolio'&&l.book)value.book=l.book;return value;}
function dockPanelContext(p,l){const group=l.groups?.find(g=>g.id===p.group_id);return group?{kind:l.kind,...group.context}:p.context?{kind:l.kind,...p.context}:l;}
function dockCapture(l){const value={members:l.members,strategy:l.strategy};if(l.draft)value.draft=l.draft;if(l.engine_scope)value.engine_scope=l.engine_scope;if(l.benchmark)value.benchmark=l.benchmark;if(l.book)value.book=l.book;if(l.risk_terms)value.risk_terms=l.risk_terms;return structuredClone(value);}
function dockPin(p,l){delete p.group_id;p.context=dockCapture(l);dockChange();}
function dockGroups(host,l){
 const row=node('div','');row.className='dock-controls';
 const name=node('input','');name.maxLength=60;name.setAttribute('aria-label','Linked group name');
 row.append(name,dockButton('Capture linked group',()=>{const n=name.value.trim();if(!n||l.groups?.length>=4||l.groups?.some(g=>g.name.toLowerCase()===n.toLowerCase()))return;(l.groups??=[]).push({id:dockId(),name:n,context:dockCapture(l)});dockChange();}));
 for(const g of l.groups||[]){row.append(node('strong',g.name),dockButton('Update group '+g.name+' from master',()=>{g.context=dockCapture(l);dockChange();}),dockButton('Remove group '+g.name,()=>{for(const p of l.panels)if(p.group_id===g.id){p.context=structuredClone(g.context);delete p.group_id;}l.groups=l.groups.filter(x=>x!==g);dockChange();}));}
 host.append(row);
 if(l.kind!=='options'){const scope=l.engine_scope||{timeframe:'daily',window:120};const [fLabel,f]=dockChoice('Research engine timeframe',DESK_CALENDAR_FRAMES,scope.timeframe),[wLabel,w]=dockChoice('Research engine window',[['20','20'],['60','60'],['120','120']],String(scope.window));f.onchange=w.onchange=()=>{l.engine_scope={timeframe:f.value,window:Number(w.value)};dockChange();};host.append(fLabel,wLabel);}
}
function dockAdd(tool,index){
 const l=dockCurrent();if(!DOCK_TOOLS[tool]?.[1].includes(l.kind)||l.panels.length>=8)return;
 l.panels.splice(index??l.panels.length,0,{id:dockId(),tool,wide:false,note:''});dockChange();
}
function dockMove(id,index){
 const l=dockCurrent(),old=l.panels.findIndex(p=>p.id===id);if(old<0)return;
 const [p]=l.panels.splice(old,1);l.panels.splice(Math.max(0,Math.min(l.panels.length,index)),0,p);dockChange();
}
function dockDrop(e,index){e.preventDefault();const tool=e.dataTransfer.getData('application/x-gb-tool'),id=e.dataTransfer.getData('application/x-gb-panel');if(tool)dockAdd(tool,index);else if(id)dockMove(id,index);}
function dockPalette(){
 const host=$('dockTools');host.replaceChildren();if(!dockState)return;
 const query=$('dockSearch').value.toLowerCase(),l=dockCurrent();
 const slots=$('dockSlot'),old=slots.value;slots.replaceChildren(new Option('End','end'));for(let i=0;i<l.panels.length;i++)slots.append(new Option('Before slot '+(i+1),String(i)));if([...slots.options].some(o=>o.value===old))slots.value=old;
 for(const [tool,[title,kinds]] of Object.entries(DOCK_TOOLS)){
  if(!(title+' '+DOCK_REGISTRY[tool].category).toLowerCase().includes(query))continue;
  const b=dockButton(title,()=>dockAdd(tool,$('dockSlot').value==='end'?undefined:Number($('dockSlot').value)));b.disabled=!kinds.includes(l.kind)||l.panels.length>=8;b.draggable=!b.disabled;b.title=DOCK_REGISTRY[tool].category+' · '+DOCK_REGISTRY[tool].freshness;
  b.ondragstart=e=>{e.dataTransfer.setData('application/x-gb-tool',tool);e.dataTransfer.effectAllowed='copy';};host.append(b);
 }
}
function dockSelector(l){
 const host=$('dockSelection');host.replaceChildren();
 const rename=node('input','');rename.value=l.name;rename.maxLength=60;rename.setAttribute('aria-label','Lab name');
 rename.onchange=()=>{if(rename.value.trim()){l.name=rename.value.trim();dockChange();}else rename.value=l.name;};
 host.append(rename,dockButton('Close Lab',()=>{if(!confirm('Close this research lab and its local notes?'))return;dockState.labs=dockState.labs.filter(x=>x!==l);if(!dockState.labs.length){dockState=null;dockMutation++;dockRemember();renderDock();return;}dockState.active=dockState.labs[0].id;dockChange();}));
 dockGroups(host,l);
 dockVisibleWorkbookImport(host,l);
 if(l.kind==='options'){
  dockOptionMaster(host,l);dockRiskMaster(host,l);
  host.append(node('h4','Select saved strategy revision'),node('p','Configuration review only; no automatic conversion into listed contracts.'));
  if(l.strategy)host.append(node('p','Selected revision '+l.strategy.snapshot_hash.slice(0,12)),dockButton('Remove strategy',()=>{l.strategy=null;dockChange();}));
  const results=node('div','');host.append(dockButton('Load Strategy Library',async()=>{
   const gen=epoch,req=++dockSelectionRequest;results.textContent='Loading strategies…';
   try{const r=await api('/api/workspace/strategies');if(gen!==epoch||req!==dockSelectionRequest||dockCurrent()!==l)return;results.replaceChildren();
    for(const s of r.items)results.append(dockButton(s.name+' · '+s.snapshot_hash.slice(0,10),()=>{l.strategy={strategy_id:s.strategy_id,snapshot_hash:s.snapshot_hash};dockChange();}));
    if(!r.items.length)results.textContent='No saved strategies';
   }catch(e){if(gen===epoch&&req===dockSelectionRequest)results.textContent=e.message;}
  }),results);return;
 }
 host.append(node('h4',l.kind==='portfolio'?'Add to Portfolio':'Add Instrument'),dockButton('Reverse Market Search',()=>deskQuickGo('advancedScreener')));
 if(l.kind==='portfolio'){dockImportHoldings(host,l);dockBenchmark(host,l);}
 const row=node('div','');row.className='dock-controls';
 const ex=node('select','');for(const e of ['NSE','BSE'])ex.append(new Option(e,e));ex.setAttribute('aria-label','Lab exchange');
 const prefix=node('input','');prefix.maxLength=40;prefix.placeholder='Search catalog symbol';prefix.setAttribute('aria-label','Catalog symbol prefix');
 const results=node('div','');results.className='dock-controls';
 const search=async()=>{const gen=epoch,req=++dockSelectionRequest;results.textContent='Searching…';
  try{const r=await api('/api/workspace/labs/catalog',{exchange:ex.value,prefix:prefix.value.trim().toUpperCase()});if(gen!==epoch||req!==dockSelectionRequest||dockCurrent()!==l)return;results.replaceChildren();
   for(const m of r.items){const b=dockButton('Add '+m.symbol,()=>{if(l.members.length>=8||l.members.some(x=>x.exchange===m.exchange&&x.symbol===m.symbol))return;l.members.push({exchange:m.exchange,symbol:m.symbol,weight:'1'});dockChange();});b.disabled=l.members.length>=8||l.members.some(x=>x.exchange===m.exchange&&x.symbol===m.symbol);results.append(b);}
   if(!r.items.length)results.textContent='No catalog matches';
  }catch(e){if(gen===epoch&&req===dockSelectionRequest)results.textContent=e.message;}
 };
 prefix.oninput=ex.onchange=()=>{dockSelectionRequest++;results.replaceChildren();};row.append(ex,prefix,dockButton('Find instruments',search));host.append(row,results);
 for(const m of l.members){const member=node('div','');member.className='dock-controls';member.append(node('strong',m.exchange+' '+m.symbol));
  if(l.kind==='portfolio'){const w=node('input','');w.type='number';w.min='0.01';w.max='100';w.step='0.01';w.value=m.weight;w.setAttribute('aria-label',m.symbol+' relative research weight');w.onchange=()=>{if(w.checkValidity()&&w.value!==''){m.weight=w.value;dockChange();}else w.value=m.weight;};member.append(node('span','Relative weight'),w);}
  member.append(dockButton('Remove '+m.symbol,()=>{l.members=l.members.filter(x=>x!==m);bookPrune(l.book,l.members);dockChange();}));host.append(member);
 }
 if(l.kind==='portfolio')dockPositionBook(host,l);
}
function dockBenchmark(host,l){
 const row=node('div','');row.className='dock-controls';
 const exchange=node('select','');for(const e of ['NSE','BSE'])exchange.append(new Option(e,e));
 exchange.setAttribute('aria-label','Benchmark exchange');
 const symbol=node('input','');symbol.maxLength=40;symbol.placeholder='Benchmark symbol prefix';symbol.setAttribute('aria-label','Benchmark symbol prefix');
 const results=node('div','');results.className='dock-controls';let generation=0;
 const search=dockButton('Find benchmark',async()=>{
  const req=++generation,gen=epoch;results.textContent='Searching benchmark catalog…';
  try{const r=await api('/api/workspace/labs/catalog',{exchange:exchange.value,prefix:symbol.value.trim().toUpperCase()});
   if(gen!==epoch||req!==generation||!results.isConnected||dockCurrent()!==l)return;
   results.replaceChildren();for(const m of r.items)results.append(dockButton('Use benchmark '+m.symbol,()=>{l.benchmark={exchange:m.exchange,symbol:m.symbol};dockChange();}));
   if(!r.items.length)results.textContent='No catalog matches';
  }catch(e){if(gen===epoch&&req===generation&&results.isConnected)results.textContent=e.message;}
 });
 symbol.oninput=exchange.onchange=()=>{generation++;results.replaceChildren();};
 host.append(node('h4','Portfolio benchmark'),node('p',l.benchmark?'Selected '+l.benchmark.exchange+':'+l.benchmark.symbol:'Optional comparison instrument · stored price-only evidence, not a certified index return.'));
 if(l.benchmark)host.append(dockButton('Remove benchmark',()=>{delete l.benchmark;dockChange();}));
 row.append(exchange,symbol,search);host.append(row,results);
}
function dockImportHoldings(host,l){
 const list=node('div',''),status=node('p','Copy selected manual holdings as relative recorded-cost research weights and a fixed-quantity research book. Holdings are not edited or verified broker positions.');let selected=new Set();
 const load=dockButton('Load my manual holdings',async()=>{
  const gen=epoch,req=++dockSelectionRequest;selected=new Set();list.replaceChildren();load.disabled=true;
  try{const r=await api('/api/workspace/holdings');if(gen!==epoch||req!==dockSelectionRequest||!list.isConnected||dockCurrent()!==l)return;
   for(const h of r.items){const box=node('input','');box.type='checkbox';box.setAttribute('aria-label','Import holding '+h.exchange+':'+h.symbol);
    box.onchange=()=>{if(box.checked&&selected.size>=8){box.checked=false;status.textContent='Select at most eight holdings';return;}if(box.checked)selected.add(h.id);else selected.delete(h.id);};
    const label=node('label',h.exchange+':'+h.symbol+' · '+h.quantity+' units at '+h.average_price);label.prepend(box);list.append(label);
   }status.textContent=r.items.length?'Select holdings to copy; cost basis, not current market value.':'No manual holdings available.';
  }catch(e){if(gen===epoch&&req===dockSelectionRequest&&list.isConnected)status.textContent=e.message;}finally{if(list.isConnected)load.disabled=false;}
 });
 const apply=dockButton('Copy selected holdings to Lab',async()=>{
  if(!selected.size){status.textContent='Select holdings first';return;}if(l.members.length&&!confirm('Replace research basket only? Actual holdings will not change.'))return;
  const gen=epoch,req=++dockSelectionRequest,ids=[...selected];apply.disabled=true;
  try{const r=await api('/api/workspace/labs/portfolio/import',{holding_ids:ids});if(gen!==epoch||req!==dockSelectionRequest||!list.isConnected||dockCurrent()!==l)return;
   if(r.execution_eligible!==false||r.source!=='manual_unverified')throw Error('Invalid research import');
   l.members=r.members;l.book=r.book;dockChange();$('dockStatus').textContent='Imported research quantities and recorded-cost weights · '+r.evidence_sha256.slice(0,12);
  }catch(e){if(gen===epoch&&req===dockSelectionRequest&&list.isConnected)status.textContent=e.message;}finally{if(list.isConnected)apply.disabled=false;}
 });
 host.append(load,list,apply,status);
}
function dockEditPanelContext(p,l,panel){
 const old=panel.querySelector('.dock-context-editor');if(old){old.remove();return;}
 const box=node('section','');box.className='dock-context-editor';box.append(node('p','Edit this panel only. The Lab master and other tools are unchanged.'));
 const copy=structuredClone(p.context);
 const choices=node('div','');choices.className='dock-controls';
 if(l.kind!=='options'){
  const pool=new Map([...l.members,...copy.members].map(m=>[m.exchange+':'+m.symbol,m]));
  for(const [key,m] of pool){
   const check=node('input','');check.type='checkbox';check.checked=copy.members.some(x=>x.exchange===m.exchange&&x.symbol===m.symbol);check.setAttribute('aria-label','Include '+key+' in tool');
   const weight=node('input','');weight.type='number';weight.min='0.01';weight.max='100';weight.step='0.01';weight.value=copy.members.find(x=>x.exchange===m.exchange&&x.symbol===m.symbol)?.weight??m.weight;weight.setAttribute('aria-label',key+' tool weight');weight.disabled=l.kind!=='portfolio';
   const label=node('label',key);label.append(check,weight);choices.append(label);
   check.onchange=()=>{copy.members=copy.members.filter(x=>!(x.exchange===m.exchange&&x.symbol===m.symbol));if(check.checked){if(copy.members.length>=8||!weight.checkValidity()||!weight.value){check.checked=false;return;}copy.members.push({...m,weight:weight.value});}};
   weight.onchange=()=>{const selected=copy.members.find(x=>x.exchange===m.exchange&&x.symbol===m.symbol);if(selected&&weight.checkValidity()&&weight.value)selected.weight=weight.value;};
  }
 }else{
  const base=copy.draft??l.draft;
  if(base){const chosen=copy.draft?.legs??[];const legs=base.legs.map((leg,i)=>{const check=node('input','');check.type='checkbox';check.checked=Boolean(chosen[i]);check.setAttribute('aria-label','Include option leg '+(i+1)+' in tool');const label=node('label',leg.expiry+' '+leg.strike+' '+leg.option_type+' '+leg.side);label.append(check);choices.append(label);return {leg,check};});
   box.collect=()=>{const next={...base,legs:legs.filter(x=>x.check.checked).map(x=>x.leg)};if(!riskSameLegs(copy.draft,next))delete copy.risk_terms;copy.draft=next;};}
  if(copy.strategy)choices.append(dockButton('Clear tool strategy reference',()=>{copy.strategy=null;choices.append(node('p','Strategy reference cleared'));}));
 }
 box.append(choices,dockButton('Apply independent selection',()=>{if([...choices.querySelectorAll('input[type=number]')].some(x=>!x.disabled&&!x.checkValidity()))return;box.collect?.();bookPrune(copy.book,copy.members);p.context=copy;dockChange();}),dockButton('Cancel tool selection',()=>box.remove()));panel.insertBefore(box,panel.querySelector('.dock-body'));
}
function dockPanel(p,index,l){
 const panel=node('article','');panel.className='dock-panel'+(p.wide?' dock-wide':'')+(p.height?' dock-size-'+p.height:'');panel.dataset.panel=p.id;
 panel.ondragover=e=>e.preventDefault();panel.ondrop=e=>dockDrop(e,index);
 const header=node('header',''),title=node('strong',DOCK_TOOLS[p.tool][0]);title.draggable=true;title.ondragstart=e=>{e.dataTransfer.setData('application/x-gb-panel',p.id);e.dataTransfer.effectAllowed='move';};
 header.append(title,dockButton('↑',()=>dockMove(p.id,index-1)),dockButton('↓',()=>dockMove(p.id,index+1)),dockButton(p.wide?'Narrow':'Widen',()=>{p.wide=!p.wide;dockChange();}),dockButton('Close',()=>{l.panels=l.panels.filter(x=>x!==p);dockChange();}));
 if(!['notes','saved_scan'].includes(p.tool)){
  header.append(p.context||p.group_id?dockButton('Follow Lab',()=>{delete p.context;delete p.group_id;dockChange();}):dockButton('Pin selection',()=>dockPin(p,l)));
  if(p.context)header.append(dockButton('Replace pinned selection',()=>dockPin(p,l)),dockButton('Edit independent selection',()=>dockEditPanelContext(p,l,panel)));
  if(l.groups?.length){const [groupLabel,group]=dockChoice('Linked group for '+DOCK_TOOLS[p.tool][0],[['','No linked group'],...l.groups.map(g=>[g.id,g.name])],p.group_id||'');group.setAttribute('aria-label','Linked group for '+DOCK_TOOLS[p.tool][0]);group.onchange=()=>{if(group.value){p.group_id=group.value;delete p.context;}else delete p.group_id;dockChange();};header.append(groupLabel);}
 }
 header.append(dockButton(p.collapsed?'Expand':'Collapse',()=>{p.collapsed=!p.collapsed;dockChange();}),dockButton(dockFocus===p.id?'Exit focus':'Focus',()=>{dockFocus=dockFocus===p.id?null:p.id;renderDock();}));
 const [sizeLabel,size]=dockChoice('Panel height '+DOCK_TOOLS[p.tool][0],[['auto','Auto'],['compact','Compact'],['regular','Regular'],['tall','Tall']],p.height||'auto');
 size.setAttribute('aria-label','Panel height '+DOCK_TOOLS[p.tool][0]);size.onchange=()=>{if(size.value==='auto')delete p.height;else p.height=size.value;dockChange();};header.append(sizeLabel);
 const selected=dockPanelContext(p,l);
 const context=node('p',p.tool==='notes'?'Private authored note · explicit evidence links only':p.tool==='saved_scan'?'Explicit saved scan revision · independent of Lab master selection':p.tool==='saved_setup'?(p.group_id?'Linked group · ':p.context?'Pinned selection · ':'Following Lab · ')+(selected.strategy?'Saved strategy revision '+selected.strategy.snapshot_hash.slice(0,12):'No saved strategy selected'):(p.group_id?'Linked group · ':p.context?'Pinned selection · ':'Following Lab · ')+(l.kind==='options'?(selected.draft?.legs.length?selected.draft.underlying+' · '+selected.draft.legs.map(x=>x.expiry+' '+x.strike+' '+x.option_type+' '+x.side+' ×'+x.quantity).join(' · '):(selected.strategy?'Saved strategy revision':'No contracts selected')):(selected.members.map(m=>m.exchange+':'+m.symbol).join(', ')||'No instruments selected')));
 context.className='dock-context';const body=node('div','');body.className='dock-body';panel.append(header,context,body);
 if(p.collapsed){body.hidden=true;return panel;}
 if(p.tool==='notes'){
  dockNotebook(body,p);
 }else if(p.tool==='sheet')dockSheet(body,p,selected,l);
 else if(p.tool==='saved_scan')dockSavedScan(body,p);
 else if(p.tool==='saved_setup')dockSavedSetup(body,p,selected);
 else if(p.tool==='workbench'&&l.kind==='options')dockBacktestTradeWorkbench(body,p,l);
 else if(DOCK_DIRECT_TOOLS.includes(p.tool))dockDirectTool(body,p,selected);
 else body.textContent='Waiting for master context…';
 return panel;
}
function dockFill(data,l,panels=l.panels){
 for(const p of panels){
  if(['notes','sheet','saved_scan','saved_setup'].includes(p.tool)||p.tool==='workbench'&&l.kind==='options')continue;
  const host=$('dockCanvas').querySelector('[data-panel="'+p.id+'"] .dock-body');if(!host)continue;host.replaceChildren();
  if(DOCK_ENGINE_TOOLS.includes(p.tool)){dockEngineView(host,p.tool,data.engines);continue;}
  if(p.tool==='depth'){dockDepth(host,dockPanelContext(p,l));continue;}
  if(DOCK_RISK_TOOLS.includes(p.tool)){dockRiskFill(host,p.tool,data.risk,p,l);continue;}
  if(DOCK_MODEL_TOOLS.includes(p.tool)){dockModelFill(host,p.tool,data.model);if(['parity','exposure'].includes(p.tool))dockHistoricalResearch(host,dockPanelContext(p,l),p.tool,false);continue;}
  if(DOCK_EVIDENCE_TOOLS.includes(p.tool)){dockEvidenceFill(host,p.tool,data.evidence?.items||[],p,l);continue;}
  if(p.tool==='scenario'){dockScenario(host,dockPanelContext(p,l),p);continue;}
  if(p.tool==='strategy'){
   if(!data.review){host.textContent='Select a saved strategy revision.';continue;}
   const r=data.review;host.append(node('p','Normalized configuration only · not a backtest'));
   for(const c of r.cases){host.append(node('p','Case '+(c.case_index+1)+' · '+c.entry_start+' – '+c.entry_end));
    labTable(host,['Action','Option','Expiry','Lots','Strike mode'],c.legs.map(x=>[x.action,x.option_type,x.expiry,x.lots,x.strike_mode]));
    for(const note of c.normalization_notes||[])host.append(node('p',note));}continue;
  }
  const rows=data.results||[];
  if(!rows.length){host.textContent=l.kind==='options'&&p.tool==='chart'?'Stored 1D / 1W / 1M unavailable for this option contract without verified history.':'Add instruments in the master selector.';continue;}
  const provenance=node('details','');provenance.append(node('summary','Selected context evidence'));labTable(provenance,['Instrument','Source','Last observation','Acquired','Evidence state'],rows.map(r=>[r.exchange+':'+r.symbol,r.source,r.bars.at(-1)?.day,r.bars.at(-1)?.fetched_at,r.status]));host.append(provenance);
  if(p.tool==='chart'){
   const scope=JSON.stringify(rows.map(r=>[r.exchange,r.symbol,r.instrument?.id]));
   const key=l.id+':'+p.id;
   let state=dockChartStates.get(key);
   if(!state||state.scope!==scope){state={scope,timeframe:'daily',member:'0',windows:new Map()};dockChartStates.set(key,state);}
   const pick=node('select','');pick.setAttribute('aria-label','Selected basket member');for(const [i,r] of rows.entries())pick.append(new Option(r.exchange+' '+r.symbol,String(i)));pick.value=state.member;
   const [label,frame]=dockChoice('Chart timeframe',DESK_CALENDAR_FRAMES,state.timeframe);
   frame.setAttribute('aria-label','Chart timeframe');
   const plot=node('div',''),info=node('p','');host.append(pick,label,info,plot);
   const view={id:p.id,lab:l.id,state,frame,chart:new DeskCandleChart(plot,{onCursor:time=>dockChartCursorFrom(view,time)})};
   dockCharts.set(p.id,view);dockRenderers.push(view.chart);
   view.remember=()=>{
    if(view.windowKey&&view.chart.bars.length&&!view.chart.replaySource)
     state.windows.set(view.windowKey,{count:view.chart.count,offset:view.chart.offset});
   };
   view.show=()=>{
    const r=rows[Number(pick.value)],timeframe=dockChartFrame(view);frame.value=timeframe;
    const key=[pick.value,timeframe,dockChartLinks('timeframe')].join(':');
    if(key===view.windowKey)return;
    view.remember();view.windowKey=key;
    const period=timeframe==='monthly'?'month':timeframe==='weekly'?'week':null;
    const sample=timeframe==='monthly'?r.chart_months:timeframe==='weekly'?r.chart_weeks:r.bars;
    info.textContent=period?'Completed calendar '+period+'s · reviewed sessions only · Not live':'Stored daily observations · Not live';
    if(period&&!sample?.length)info.textContent+=' · no eligible completed '+period+'s';
    view.chart.updateStored(r,timeframe);
    const saved=state.windows.get(key)??{count:60,offset:0};
    if(view.chart.count!==saved.count||view.chart.offset!==saved.offset){
     view.chart.count=saved.count;view.chart.offset=saved.offset;view.chart.clamp();view.chart.render();
    }
   };
   pick.onchange=()=>{state.member=pick.value;dockChartClearCursor();view.show();};
   frame.onchange=()=>{
    if(!DESK_CALENDAR_FRAMES.some(([key])=>key===frame.value))return;
    if(dockChartLinks('timeframe')){
     dockLinkedFrames.set(l.id,frame.value);dockChartClearCursor();
     for(const target of dockCharts.values())if(target.lab===l.id)target.show();
    }else{state.timeframe=frame.value;dockChartClearCursor();view.show();}
   };
   view.show();
  }else if(p.tool==='metrics'){
   labTable(host,['Symbol','Last close','RSI14','SMA20','Evidence'],rows.map(r=>[r.symbol,r.bars.at(-1)?.close,r.metrics?.rsi14,r.metrics?.sma20,r.status]));
  }else if(p.tool==='table'){
   labTable(host,['Symbol','Day','Close','Volume','Source acquired'],rows.flatMap(r=>r.bars.slice(-20).map(b=>[r.symbol,b.day,b.close,b.volume,b.fetched_at])));
  }else if(p.tool==='allocation'){
   if(data.position_book)host.append(node('p','Relative-weight model (independent of quantity book)'));
   labTable(host,['Instrument','Normalized weight (%)'],data.portfolio.allocation.map(x=>[x.symbol,x.weight_pct]));
  }else if(p.tool==='relative_strength'){
   const pairs=data.extras.correlation,keys=rows.map(r=>r.exchange+':'+r.symbol);
   host.append(node('p','Relative compounded returns (%) on latest contiguous matched intervals; positive = row outperformed column. Missing intervals are not filled.'));
   for(const n of [1,5,20,60]){
    host.append(node('h4',n+' matched observations'));
    const cells=keys.map(a=>[a,...keys.map(b=>{if(a===b)return '—';const pair=pairs.find(x=>[x.left_exchange+':'+x.left,x.right_exchange+':'+x.right].includes(a)&&[x.left_exchange+':'+x.left,x.right_exchange+':'+x.right].includes(b));const v=pair?.relative_strength.find(x=>x.observations===n);if(!v||v.relative_pct===null)return null;return pair.left_exchange+':'+pair.left===a?v.relative_pct:v.reverse_relative_pct;})]);labTable(host,['Instrument',...keys],cells);
   }
  }else if(p.tool==='correlation'){
   if(data.position_book)host.append(node('p','Pairwise relative-weight research model; quantity risk below.'));
   host.append(node('p','Pearson correlation using exact matched daily observation intervals; no forecast.'));
   const pairs=data.extras.correlation;
   labTable(host,['Left','Right','Matched pairs','Correlation'],pairs.map(x=>[x.left_exchange+':'+x.left,x.right_exchange+':'+x.right,x.pairs,x.correlation]));
   dockCorrelationHeatmap(host,rows,pairs);
   const fitted=pairs.filter(x=>x.matched_fit&&Array.isArray(x.trailing_fits));
   if(fitted.length){
    host.append(node('h4','Matched return fit'),node('p','Left return on right, using matched observations only. Trailing windows require contiguous intervals; not a forecast.'));
    labTable(host,['Left','Right','Window','Pairs','From','To','Slope','Intercept (pp)','R²','Fit state'],fitted.flatMap(x=>
     [{...x.matched_fit,window:'All matched'},...x.trailing_fits].map(f=>[x.left_exchange+':'+x.left,x.right_exchange+':'+x.right,
      f.window,f.pairs,f.start??null,f.end??null,f.slope_left_on_right,f.intercept_pp,f.r_squared,f.state.replaceAll('_',' ')])));
   }
   labTable(host,['Left','Right','Observations','From','To','Relative strength (%)'],pairs.flatMap(x=>x.relative_strength.map(y=>[x.left_exchange+':'+x.left,x.right_exchange+':'+x.right,y.observations,y.start,y.end,y.relative_pct])));
   labTable(host,['Left','Right','Lag','Pairs','Correlation'],pairs.flatMap(x=>x.lags.map(y=>[x.left,x.right,y.lag,y.pairs,y.correlation])));
  }else if(p.tool==='concentration'){
   if(data.position_book)host.append(node('p','Relative-weight model (independent of quantity book)'));
   labTable(host,['Measure','Value'],Object.entries(data.extras.concentration));host.append(node('p','Initial weight concentration, not sector exposure.'));
  }else if(p.tool==='stress'){
   if(data.position_book)host.append(node('p','Relative-weight stress model; fixed-quantity shocks below.'));
   labTable(host,['Uniform instantaneous shock (%)','Basket return (%)'],data.extras.scenarios.map(x=>[x.shock_pct,x.basket_return_pct]));host.append(node('p','Hypothetical uniform shock, not a forecast.'));
   labTable(host,['Isolated member','Shock (%)','Basket contribution (%)'],data.extras.isolated_stress.map(x=>[x.exchange+' '+x.symbol,x.shock_pct,x.basket_return_pct]));
   dockCapitalStress(host,data.extras.scenarios.map(x=>({label:'Uniform '+x.shock_pct+'%',pct:Number(x.basket_return_pct)})));
  }else if(p.tool==='performance'){
   if(data.position_book)host.append(node('p','Relative-weight model (independent of quantity book)'));
   const r=data.portfolio;host.append(node('p','Fixed initial weights; no rebalancing. Common observation dates: '+r.common_days),node('p','Observed return (%) '+(r.return_pct??'Unavailable')+' · Drawdown (%) '+(r.drawdown_pct??'Unavailable')));
   labTable(host,['Common date','Research index (base 100)'],r.series.map(x=>[x.day,x.value]));
   const c=data.comparison;if(c){
    host.append(node('h4',c.reference?'Benchmark comparison · '+c.reference.exchange+':'+c.reference.symbol:'Observed interval risk'),node('p',c.method));
    labTable(host,['Measure','Value'],[['Evidence state',c.state],['Common observations',c.common_days],['Aligned basket return (%)',c.return_pct],['Benchmark return (%)',c.benchmark_return_pct],['Excess return (pp)',c.excess_return_pp],['Aligned drawdown (%)',c.drawdown_pct],['Basket interval volatility (%)',c.observed_interval_volatility_pct],['Benchmark interval volatility (%)',c.benchmark_interval_volatility_pct],['Tracking error per interval (%)',c.tracking_error_per_interval_pct]]);
    if(c.reference&&Object.hasOwn(c,'benchmark_max_drawdown_pct')){
     const fit=c.matched_return_fit,active=c.active_return_intervals;
     host.append(node('h4','Matched benchmark risk'),node('p','Observed aligned return intervals, not annualized statistics or a prediction.'));
     labTable(host,['Measure','Value'],[['Benchmark drawdown (%)',c.benchmark_max_drawdown_pct],
      ['Mean active interval return (pp)',c.mean_active_return_pp],['Intervals above benchmark',active?.above??null],
      ['Intervals equal benchmark',active?.equal??null],['Intervals below benchmark',active?.below??null],
      ['Fit sample',fit?.pairs??null],['Correlation',fit?.correlation??null],['Basket-on-reference slope',fit?.slope_left_on_right??null],
      ['Intercept (pp)',fit?.intercept_pp??null],['R²',fit?.r_squared??null],['Residual std (pp)',fit?.residual_std_pp??null],['Fit state',fit?.state??'unavailable']]);
    }
    labTable(host,['Instrument','Observations','First','Last','Evidence'],c.coverage.map(x=>[x.exchange+':'+x.symbol+(x.role?' (benchmark)':''),x.observations,x.first_day,x.last_day,x.status]));
    if(c.reference)labTable(host,['Day','Basket base 100','Benchmark base 100','Difference'],c.series.map(x=>[x.day,x.basket,x.benchmark,x.difference]));
    host.append(node('p','Evidence SHA-256 '+c.evidence_sha256));
   }
  }
  dockBookFill(host,p.tool,data);
 }
}
async function dockRead(force=false){
 const l=dockCurrent(),gen=epoch,req=++dockRequest;
 const panels=l.panels.filter(p=>!p.collapsed&&(!dockFocus||dockFocus===p.id)&&!['notes','sheet','saved_scan','saved_setup',...DOCK_DIRECT_TOOLS].includes(p.tool)&&!(p.tool==='workbench'&&l.kind==='options'));
 if(!panels.length)return;
 const controller=new AbortController();dockReadController=controller;
 const valid=()=>gen===epoch&&req===dockRequest&&!controller.signal.aborted;
 if(force){dockEvidenceCache.clear();dockModelCache=null;}
 const groups=new Map();
 for(const p of panels){
  const selected=dockPanelContext(p,l),context=dockContext(selected),draft=selected.draft??null,scope=selected.engine_scope||{timeframe:'daily',window:120},riskTerms=selected.risk_terms??null,key=JSON.stringify([context,draft,scope,riskTerms]);
  if(!groups.has(key))groups.set(key,{context,draft,scope,riskTerms,panels:[]});groups.get(key).panels.push(p);
 }
 $('dockDataStatus').textContent='Loading selected research context…';
 let errors=0;
 // At most eight groups; serial reads, bounded cache, no hidden panel mounting.
 for(const [key,group] of groups){
  if(!valid())return;
  try{
   const contextKey=JSON.stringify([gen,group.context]),cached=dockEvidenceCache.get(contextKey);
   let data=cached&&performance.now()-cached.at<15000?cached.data:null;
   if(!data){
    data=await api('/api/workspace/labs/data',group.context,controller.signal);
    if(!valid())return;
    if(data.kind!==l.kind||data.live!==false||data.execution_eligible!==false)throw Error('Invalid Lab evidence');
    dockEvidenceCache.delete(contextKey);
    if(dockEvidenceCache.size>=8)dockEvidenceCache.delete(dockEvidenceCache.keys().next().value);
    dockEvidenceCache.set(contextKey,{at:performance.now(),data});
   }
   if(l.kind==='options'&&group.draft&&group.panels.some(p=>DOCK_MODEL_TOOLS.includes(p.tool))){
    const mk=JSON.stringify([gen,group.draft]);
    let model=dockModelCache?.key===mk?dockModelCache.data:null;
    if(!model)model=await api('/api/workspace/labs/options/model',{draft:group.draft},controller.signal);
    if(!valid())return;
    if(model.model_only!==true||model.execution_eligible!==false)throw Error('Invalid model result');
    dockModelCache={key:mk,data:model};data={...data,model};
   }
   if(l.kind==='options'&&group.draft?.legs?.length&&group.panels.some(p=>DOCK_RISK_TOOLS.includes(p.tool))){
    const rk='risk:'+JSON.stringify([group.draft,group.riskTerms]),cached=dockEvidenceCache.get(rk);
    let risk=cached&&performance.now()-cached.at<15000?cached.data:null;
    if(!risk){
     risk=await api('/api/workspace/labs/options/risk',{draft:group.draft,terms:group.riskTerms},controller.signal);
     if(!valid())return;
     if(risk.execution_eligible!==false||risk.model_only!==true||risk.live!==false||risk.draft.underlying!==group.draft.underlying||risk.identities.length!==group.draft.legs.length)throw Error('Invalid option risk receipt');
     if(dockEvidenceCache.size>=8)dockEvidenceCache.delete(dockEvidenceCache.keys().next().value);
     dockEvidenceCache.set(rk,{at:performance.now(),data:risk});
    }
    data={...data,risk};
   }
   if(group.panels.some(p=>DOCK_EVIDENCE_TOOLS.includes(p.tool))){
    const evidenceKey='evidence:'+contextKey,cachedEvidence=dockEvidenceCache.get(evidenceKey);
    let report=cachedEvidence&&performance.now()-cachedEvidence.at<15000?cachedEvidence.data:null;
    if(!report){
     report=await api('/api/workspace/labs/evidence',{kind:l.kind,members:group.context.members},controller.signal);
     if(!valid())return;
     if(report.live!==false||report.execution_eligible!==false)throw Error('Invalid evidence');
     if(dockEvidenceCache.size>=8)dockEvidenceCache.delete(dockEvidenceCache.keys().next().value);
     dockEvidenceCache.set(evidenceKey,{at:performance.now(),data:report});
    }
    data={...data,evidence:report};
   }
   if(group.panels.some(p=>DOCK_ENGINE_TOOLS.includes(p.tool))){
    const ek='engines:'+JSON.stringify([gen,group.context,group.scope]),cached=dockEvidenceCache.get(ek);
    let engines=cached&&performance.now()-cached.at<15000?cached.data:null;
    if(!engines){engines=await api('/api/workspace/labs/engines',{kind:l.kind,members:group.context.members,scope:group.scope},controller.signal);if(!valid())return;if(engines.live!==false||engines.execution_eligible!==false)throw Error('Invalid engine evidence');if(dockEvidenceCache.size>=8)dockEvidenceCache.delete(dockEvidenceCache.keys().next().value);dockEvidenceCache.set(ek,{at:performance.now(),data:engines});}
    data={...data,engines};
   }
   if(valid())dockFill(data,l,group.panels);
  }catch(error){
   if(!valid())return;errors++;
   for(const p of group.panels){const host=$('dockCanvas').querySelector('[data-panel="'+p.id+'"] .dock-body');if(host)host.textContent='Evidence unavailable · '+error.message;}
  }
 }
 if(valid())$('dockDataStatus').textContent=errors?'Some selected contexts unavailable · no live orders':'Stored research evidence · separate source snapshots · no live orders';
}
function renderDock(force=false){
 dockCommandsClose(false);dockRequest++;dockDispose();$('dockDataStatus').textContent='';$('dockTabs').replaceChildren();$('dockSelection').replaceChildren();$('dockCanvas').replaceChildren();
 const livePanels=new Set(dockState?.labs.flatMap(l=>l.panels.filter(p=>p.tool==='chart').map(p=>l.id+':'+p.id))||[]);
 for(const key of dockChartStates.keys())if(!livePanels.has(key))dockChartStates.delete(key);
 for(const key of dockLinkedFrames.keys())if(!dockState?.labs.some(l=>l.id===key))dockLinkedFrames.delete(key);
 dockProjectControls();$('dockRefresh').disabled=!dockState;
 if(!dockState){$('dockTools').replaceChildren();$('dockSlot').replaceChildren();$('dockCanvas').append(node('p','Create a blank Lab or restore your saved workspace.'));return;}
 for(const l of dockState.labs){const b=dockButton(l.name,()=>{dockState.active=l.id;dockChange();});b.className=l.id===dockState.active?'dock-active':'';b.setAttribute('aria-pressed',String(l.id===dockState.active));$('dockTabs').append(b);}
 const l=dockCurrent();if(dockFocus&&!l.panels.some(p=>p.id===dockFocus))dockFocus=null;dockSelector(l);dockPalette();l.panels.forEach((p,i)=>{if(!dockFocus||dockFocus===p.id){const panel=dockPanel(p,i,l);if(dockFocus)panel.classList.add('dock-wide');$('dockCanvas').append(panel);}});
 const drop=node('div','Drop tools here or tap a tool in the Toolbox');drop.className='dock-drop';drop.ondragover=e=>e.preventDefault();drop.ondrop=e=>dockDrop(e,l.panels.length);$('dockCanvas').append(drop);
 dockRead(force);
}
$('dockNew').onclick=()=>dockNew($('dockKind').value);$('dockTemplate').onclick=()=>dockNew($('dockKind').value,true);$('dockSearch').oninput=dockPalette;
$('dockRefresh').onclick=()=>{if(dockState)renderDock(true);};
$('dockSave').onclick=async()=>{
 if(!dockState||dockPersistenceBusy())return;const gen=epoch,req=++dockPersist,mutation=dockMutation;
 dockLayoutBusy=true;dockProjectControls();
 try{const r=await api('/api/workspace/labs/save',{revision:dockVersion,layout:structuredClone(dockState)});if(gen!==epoch||req!==dockPersist)return;if(r?.revision!==dockVersion+1)throw Error('Invalid workspace save receipt');dockVersion=r.revision;$('dockStatus').textContent='Saved revision '+r.revision+(mutation!==dockMutation?' · local edits not saved':'');}
 catch(e){if(gen===epoch&&req===dockPersist)$('dockStatus').textContent=e.message;}
 finally{if(gen===epoch&&req===dockPersist){dockLayoutBusy=false;dockProjectControls();}}
};
$('dockLoad').onclick=async()=>{
 if(dockPersistenceBusy())return;
 if(dockState&&!confirm('Restore saved workspace? Unsaved local changes will be replaced.'))return;
 dockStopAutosave();
 const gen=epoch,req=++dockPersist,mutation=dockMutation;dockLayoutBusy=true;dockProjectControls();
 try{const r=await api('/api/workspace/labs/layout');if(gen!==epoch||req!==dockPersist)return;
  if(mutation!==dockMutation){$('dockStatus').textContent='Workspace changed during restore · local edits retained';return;}
  if(!Number.isSafeInteger(r?.revision)||r.revision<0||(r.revision===0?r.layout!==null:!r.layout||!Array.isArray(r.layout.labs)))throw Error('Invalid workspace restore receipt');
  dockVersion=r.revision;dockState=r.layout;dockProject=null;dockMetaRestore();dockChartReset();dockResetRevisions();dockFocus=null;dockEvidenceCache.clear();dockCache=null;dockDataTask=null;dockModelCache=null;dockChange();dockResetHistory();$('dockStatus').textContent=r.layout?'Restored revision '+r.revision:'No saved workspace';
 }catch(e){if(gen===epoch&&req===dockPersist)$('dockStatus').textContent=e.message;}
 finally{if(gen===epoch&&req===dockPersist){dockLayoutBusy=false;dockProjectControls();}}
};
function dockResetRevisions(){
 dockPackageReset();
 dockRevisionRequest++;dockRevisionProject=null;$('dockRevisions').replaceChildren();$('dockRevisionStatus').textContent='';
 $('dockLoadRevisions').disabled=true;$('dockRestoreRevision').disabled=true;$('dockExportRevision').disabled=true;$('dockPreparePackage').disabled=true;
}
function dockRevisionControls(){
 $('dockLoadRevisions').disabled=!dockProject||dockPersistenceBusy();
 const ready=dockProject&&!dockPersistenceBusy()&&dockRevisionProject===dockProject.project_id&&$('dockRevisions').value;
 $('dockRestoreRevision').disabled=!ready;$('dockExportRevision').disabled=!ready;$('dockPreparePackage').disabled=!ready;dockShapeControls();
}
$('dockRevisions').onchange=()=>{dockPackageReset();dockRevisionControls();};
$('dockLoadRevisions').onclick=async()=>{
 if(!dockProject||dockPersistenceBusy())return;
 dockPackageReset();const gen=epoch,req=++dockRevisionRequest,id=dockProject.project_id;dockRevisionProject=null;$('dockRevisions').replaceChildren();dockRevisionControls();
 try{const r=await api('/api/workspace/labs/projects/history',{project_id:id});if(gen!==epoch||req!==dockRevisionRequest||dockProject?.project_id!==id)return;
  dockRevisionProject=id;for(const x of r.items)$('dockRevisions').append(new Option('Revision '+x.revision+' · '+x.name+(x.project_meta?.checkpoint?' · checkpoint '+x.project_meta.checkpoint:'')+(x.current?' · current':''),String(x.revision)));
  $('dockRevisionStatus').textContent=r.items.length+' saved revisions';
 }catch(e){if(gen===epoch&&req===dockRevisionRequest)$('dockRevisionStatus').textContent=e.message;}finally{if(gen===epoch&&req===dockRevisionRequest)dockRevisionControls();}
};
async function dockUseRevision(restore){
 if(!dockProject||dockPersistenceBusy()||dockRevisionProject!==dockProject.project_id||!$('dockRevisions').value)return;
 if(restore&&!confirm('Replace the local workspace with this revision? Update project explicitly to save as a new revision.'))return;
 if(restore)dockStopAutosave();
 const gen=epoch,req=++dockRevisionRequest,project=dockProject,mutation=dockMutation,revision=Number($('dockRevisions').value);
 dockProjectBusy=true;dockProjectControls();
 try{const r=await api('/api/workspace/labs/projects/revision',{project_id:project.project_id,revision});
  if(gen!==epoch||req!==dockRevisionRequest||dockProject!==project||r.project_id!==project.project_id||r.revision!==revision)return;
  if(restore){if(mutation!==dockMutation)return;dockState=r.layout;dockMetaRestore();$('dockProjectName').value=r.name;dockFocus=null;dockEvidenceCache.clear();dockModelCache=null;dockChange();dockResetHistory();$('dockRevisionStatus').textContent='Restored locally · original history unchanged · Update project to save';}
  else dockDownload('greenbull-project-revision.json',JSON.stringify(r,null,2));
 }catch(e){if(gen===epoch&&req===dockRevisionRequest)$('dockRevisionStatus').textContent=e.message;}
 finally{if(gen===epoch&&req===dockRevisionRequest){dockProjectBusy=false;dockProjectControls();}}
}
$('dockRestoreRevision').onclick=()=>dockUseRevision(true);
$('dockExportRevision').onclick=()=>dockUseRevision(false);
function dockProjectControls(){
 for(const panel of document.querySelectorAll('[data-notebook-attachments]'))panel.dispatchEvent(new Event('dock-attachment-scope'));
 dockChartControls(dockState?dockCurrent():null);
 const busy=dockPersistenceBusy();
 dockRevisionControls();
 $('dockSave').disabled=!dockState||busy;
 $('dockLoad').disabled=busy;
 $('dockSaveAs').disabled=!dockState||busy;
 $('dockUpdateProject').disabled=!dockState||!dockProject||busy;
 $('dockProjectAutosave').disabled=!dockState||!dockProject||busy;
 $('dockListProjects').disabled=busy;
 $('dockOpenProject').disabled=busy||!$('dockProjects').value;
}
async function dockListProjects(){
 if(dockPersistenceBusy())return;
 const gen=epoch,req=++dockProjectRequest;
 dockProjectBusy=true;dockProjectControls();
 try{
  const r=await api('/api/workspace/labs/projects');if(gen!==epoch||req!==dockProjectRequest)return;
  if(!Array.isArray(r.items)||r.items.length>12)throw Error('Invalid project listing');dockProjectItems=r.items;dockProjectListRender();
  $('dockProjectStatus').textContent=r.items.length+' saved projects';
 }catch(e){if(gen===epoch&&req===dockProjectRequest)$('dockProjectStatus').textContent=e.message;}
 finally{if(gen===epoch&&req===dockProjectRequest){dockProjectBusy=false;dockProjectControls();}}
}
async function dockSaveProject(update,auto=false){
 if(!dockState||dockPersistenceBusy()||update&&!dockProject)return;
 const name=$('dockProjectName').value.trim();if(!name){$('dockProjectStatus').textContent='Enter project name';if(auto)dockStopAutosave('Autosave stopped · project name required');return;}
 let meta;try{meta=dockMetadata();}catch(e){$('dockProjectStatus').textContent=e.message;if(auto)dockStopAutosave('Autosave stopped · invalid metadata');return;}
 if(!auto)meta.checkpoint=$('dockProjectCheckpoint').value.trim();
 clearTimeout(dockAutoTimer);dockAutoTimer=null;if(!update)dockStopAutosave();
 const snapshot=structuredClone(dockState);if(snapshot.project_meta||meta.tags.length||meta.favorite||meta.checkpoint)snapshot.project_meta=meta;
 const gen=epoch,req=++dockProjectRequest,mutation=dockMutation,project=update?dockProject:{project_id:dockId(),revision:0};
 const prefs=dockChartPrefs;
 dockProjectBusy=true;dockProjectControls();
 try{
  const r=await api('/api/workspace/labs/projects/save',{...project,name,layout:snapshot});
  if(gen!==epoch||req!==dockProjectRequest)return;
  if(r?.project_id!==project.project_id||r.revision!==project.revision+1)throw Error('Invalid project save receipt');
  dockProject={project_id:r.project_id,revision:r.revision};dockAutoLast=Date.now();dockResetRevisions();
  if(!auto)$('dockProjectCheckpoint').value='';
  if(auto)$('dockAutoStatus').textContent='Autosaved revision '+r.revision;
  $('dockProjectStatus').textContent='Saved project '+r.name+' · revision '+r.revision+(mutation!==dockMutation?' · local edits not saved':'');
  dockProjectItems=[{project_id:r.project_id,name:r.name,revision:r.revision,project_meta:r.layout?.project_meta??null},...dockProjectItems.filter(x=>x.project_id!==r.project_id)];dockProjectListRender(r.project_id);
  if(mutation!==dockMutation)dockScheduleAutosave();
  if(!update)await dockChartSave(prefs);
 }catch(e){if(gen===epoch&&req===dockProjectRequest){$('dockProjectStatus').textContent=e.message;if($('dockProjectAutosave').checked)dockStopAutosave('Autosave stopped · '+e.message+' · local edits retained.');}}
 finally{if(gen===epoch&&req===dockProjectRequest){dockProjectBusy=false;dockProjectControls();}}
}
$('dockProjectName').oninput=()=>{dockClearLinkedHighlight();dockTypedPivotInvalidateAll();dockMutation++;dockScheduleAutosave();};
$('dockProjectTags').onchange=dockMetaEdit;$('dockProjectFavorite').onchange=dockMetaEdit;
$('dockProjectSearch').oninput=()=>dockProjectListRender();$('dockProjectFavoritesOnly').onchange=()=>dockProjectListRender();
$('dockProjectAutosave').onchange=()=>{if($('dockProjectAutosave').checked){$('dockAutoStatus').textContent='Autosave enabled · named project only';}else dockStopAutosave('Autosave off');};
$('dockListProjects').onclick=dockListProjects;
$('dockProjects').onchange=dockProjectControls;
$('dockSaveAs').onclick=()=>dockSaveProject(false);
$('dockUpdateProject').onclick=()=>dockSaveProject(true);
$('dockOpenProject').onclick=async()=>{
 const project_id=$('dockProjects').value;if(!project_id||dockPersistenceBusy())return;
 if(dockState&&!confirm('Open saved project? Unsaved local changes will be replaced.'))return;
 dockStopAutosave();
 const gen=epoch,req=++dockProjectRequest,mutation=dockMutation;dockProjectBusy=true;dockProjectControls();
 try{
  const r=await api('/api/workspace/labs/projects/read',{project_id});
  if(gen!==epoch||req!==dockProjectRequest||mutation!==dockMutation)return;
  if(r?.project_id!==project_id||!Number.isSafeInteger(r.revision)||r.revision<1||!Array.isArray(r.layout?.labs))throw Error('Invalid project restore receipt');
  if(!dockChartValid(r.chart_preferences))throw Error('Invalid chart preference receipt');
  dockProject={project_id:r.project_id,revision:r.revision};dockChartReset(r.chart_preferences);dockResetRevisions();$('dockProjectName').value=r.name;dockState=r.layout;dockMetaRestore();dockFocus=null;dockEvidenceCache.clear();dockModelCache=null;dockChange();dockResetHistory();
  $('dockProjectStatus').textContent='Opened project '+r.name+' · revision '+r.revision;
 }catch(e){if(gen===epoch&&req===dockProjectRequest)$('dockProjectStatus').textContent=e.message;}
 finally{if(gen===epoch&&req===dockProjectRequest){dockProjectBusy=false;dockProjectControls();}}
};
"""
HTML += lab_linked_replay.HTML + lab_acquired_replay.HTML
CSS += lab_project_package.CSS + lab_commands.CSS + lab_linked_replay.CSS + lab_acquired_replay.CSS + lab_tools.CSS + portfolio_book_view.CSS + option_risk_view.CSS + '''\n.dock-panel.dock-size-compact .dock-body{max-height:240px;overflow:auto}.dock-panel.dock-size-regular .dock-body{max-height:420px;overflow:auto}.dock-panel.dock-size-tall .dock-body{max-height:640px;overflow:auto}.dock-panel header select{max-width:100%}.dock-panel header label{min-width:0}#dockSelection label{max-width:100%}\n'''
JS = 'const DOCK_REGISTRY='+json.dumps(tool_registry(),ensure_ascii=True)+';\n'+lab_tools.JS + lab_artifacts.JS + lab_market_workbench.JS + lab_engine_views.JS + portfolio_book_view.JS + option_risk_view.JS + JS + lab_linked_replay.JS + lab_acquired_replay.JS + lab_dataset_transform.JS + COMPLETED_RUN_WORKBENCH_JS + lab_commands.JS + lab_project_package.JS + lab_saved_scan.JS + lab_shape_templates.JS + lab_saved_setup.JS + '\nclearDock();\n'


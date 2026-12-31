"""Read-only reusable layout shapes from exact authorized project revisions."""
HTML = """
<div class="dock-controls" aria-label="Custom layout template">
<button id="dockShapeLatest" type="button" disabled>Preview selected saved project layout</button>
<button id="dockShapeRevision" type="button" disabled>Preview saved revision layout</button>
<label>Template source Lab<select id="dockShapeLab" disabled></select></label>
<button id="dockShapeApply" type="button" disabled>Append template panels locally</button>
</div>
<p id="dockShapeDescription"></p><p id="dockShapeStatus" role="status"></p>
"""
JS = r"""
let dockShapePreview=null,dockShapeRequest=0,dockShapeBusy=false;
function dockShapePanel(p,kind,registry){
 if(!p||typeof p.tool!=='string'||!Object.prototype.hasOwnProperty.call(registry,p.tool)||
    !registry[p.tool][1].includes(kind)||typeof p.wide!=='boolean'||
    ('collapsed' in p&&typeof p.collapsed!=='boolean')||
    ('height' in p&&!['compact','regular','tall'].includes(p.height)))throw Error('Invalid template panel shape');
 const shape={tool:p.tool,wide:p.wide};
 if('collapsed' in p)shape.collapsed=p.collapsed;
 if('height' in p)shape.height=p.height;
 return shape;
}
function dockShapeChoices(layout,kind,registry){
 if(!Array.isArray(layout?.labs)||!layout.labs.length||layout.labs.length>4)throw Error('Invalid template layout');
 const choices=[];
 for(const [slot,l] of layout.labs.entries()){
  if(!l||l.kind!==kind)continue;
  if(!Array.isArray(l.panels)||l.panels.length>8)throw Error('Invalid template panel count');
  if(l.panels.length)choices.push({slot:slot+1,panels:l.panels.map(p=>dockShapePanel(p,kind,registry))});
 }
 return choices;
}
function dockShapeNewPanels(existing,shape,kind,registry,newId,occupied){
 if(!Array.isArray(existing)||!Array.isArray(shape)||!shape.length||existing.length+shape.length>8)throw Error('Template would exceed eight panels; nothing appended');
 const used=new Set([...occupied,...existing.map(p=>p.id)]);
 return shape.map(p=>{
  const clean=dockShapePanel(p,kind,registry),id=newId();
  if(typeof id!=='string'||!id||used.has(id))throw Error('Template panel identity collision; nothing appended');
  used.add(id);return {id,...clean,note:''};
 });
}
function dockShapeSource(mode){
 if(mode==='revision'){
  const rev=Number($('dockRevisions').value);
  return dockProject&&dockRevisionProject===dockProject.project_id&&Number.isSafeInteger(rev)&&rev>0?
   {project_id:dockProject.project_id,revision:rev}:null;
 }
 const id=$('dockProjects').value,item=dockProjectItems.find(x=>x.project_id===id);
 return !!id&&item&&Number.isSafeInteger(item.revision)&&item.revision>0?{project_id:id,revision:item.revision}:null;
}
function dockShapeSameSource(a,b){return !!a&&!!b&&a.project_id===b.project_id&&a.revision===b.revision;}
function dockShapeCurrent(p){
 return !!p&&p.gen===epoch&&p.mutation===dockMutation&&!!dockState&&dockCurrent()?.id===p.target&&
  dockShapeSameSource(p.source,dockShapeSource(p.mode));
}
function dockShapeReset(reason=''){
 dockShapeRequest++;dockShapePreview=null;dockShapeBusy=false;
 for(const key of ['dockShapeLatest','dockShapeRevision','dockShapeLab','dockShapeApply'])$(key).disabled=true;
 $('dockShapeLab').replaceChildren();$('dockShapeDescription').textContent='';$('dockShapeStatus').textContent=reason;
}
function dockShapeSelected(){
 return dockShapePreview?.choices.find(c=>String(c.slot)===$('dockShapeLab').value);
}
function dockShapeControls(){
 if(dockShapePreview&&!dockShapeCurrent(dockShapePreview))dockShapeReset('Template preview expired · select Preview again.');
 const busy=dockPersistenceBusy()||dockShapeBusy,target=dockState?dockCurrent():null,selected=dockShapeSelected();
 $('dockShapeLatest').disabled=busy||!target||!dockShapeSource('latest');
 $('dockShapeRevision').disabled=busy||!target||!dockShapeSource('revision');
 $('dockShapeLab').disabled=busy||!dockShapePreview?.choices.length;
 $('dockShapeApply').disabled=busy||!selected||!target||target.panels.length+selected.panels.length>8;
 $('dockShapeDescription').textContent=selected?
  'Layout only · '+selected.panels.map(p=>DOCK_TOOLS[p.tool][0]+(p.wide?' (wide)':'')+(p.collapsed?' (collapsed)':'')+(p.height?' · '+p.height:'')).join(', ') +
  (target&&target.panels.length+selected.panels.length>8?' · Exceeds eight-panel limit':' · No source content copied.'):
  '';
}
async function dockShapeRead(mode){
 const target=dockState?dockCurrent():null,source=dockShapeSource(mode);
 if(!target||!source||dockPersistenceBusy()||dockShapeBusy)return;
 dockShapeReset('Reading selected project revision shape…');
 const gen=epoch,mutation=dockMutation,req=++dockShapeRequest,id=target.id,kind=target.kind;
 dockShapeBusy=true;dockShapeControls();
 try{
  const r=await api('/api/workspace/labs/projects/revision',source);
  if(gen!==epoch||req!==dockShapeRequest)return;
  if(mutation!==dockMutation||!dockState||dockCurrent()?.id!==id||!dockShapeSameSource(source,dockShapeSource(mode))){
   $('dockShapeStatus').textContent='Template scope changed · nothing copied.';return;
  }
  if(r?.project_id!==source.project_id||r.revision!==source.revision)throw Error('Template revision scope mismatch');
  const choices=dockShapeChoices(r.layout,kind,DOCK_TOOLS);
  if(!choices.length){$('dockShapeStatus').textContent='No non-empty '+kind+' Lab template in this revision.';return;}
  // Retain only explicit shape fields; never retain the source layout,
  // notes, cells, member/strategy settings, IDs or reference values.
  dockShapePreview={gen,mutation,target:id,mode,source,choices};
  $('dockShapeLab').replaceChildren(...choices.map(c=>new Option('Lab '+c.slot+' · '+c.panels.length+' panels',String(c.slot))));
  $('dockShapeStatus').textContent='Exact revision '+source.revision+' layout preview · choose a Lab and append explicitly.';
 }catch(e){if(gen===epoch&&req===dockShapeRequest)$('dockShapeStatus').textContent='Template unavailable · '+e.message;}
 finally{if(gen===epoch&&req===dockShapeRequest){dockShapeBusy=false;dockShapeControls();}}
}
function dockShapeApply(){
 const p=dockShapePreview,selected=dockShapeSelected();
 if(dockPersistenceBusy()||dockShapeBusy||!selected)return;
 if(!dockShapeCurrent(p)){dockShapeReset('Template scope changed · nothing copied.');dockShapeControls();return;}
 const target=dockCurrent();
 try{
  const occupied=dockState.labs.flatMap(l=>[l.id,...l.panels.map(x=>x.id),...(l.groups||[]).map(g=>g.id)]);
  const added=dockShapeNewPanels(target.panels,selected.panels,target.kind,DOCK_TOOLS,dockId,occupied);
  dockStopAutosave('Autosave paused · template edits require explicit save');
  target.panels=[...target.panels,...added];dockFocus=null;dockShapeReset();dockChange();
  $('dockShapeStatus').textContent='Appended '+added.length+' empty template panels locally · original project and content unchanged; save explicitly.';
 }catch(e){$('dockShapeStatus').textContent=e.message;}
 finally{dockShapeControls();}
}
$('dockShapeLatest').onclick=()=>dockShapeRead('latest');
$('dockShapeRevision').onclick=()=>dockShapeRead('revision');
$('dockShapeLab').onchange=dockShapeControls;
$('dockShapeApply').onclick=dockShapeApply;
"""

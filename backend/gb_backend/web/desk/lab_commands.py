"""Accessible command palette for existing authorized research Lab actions."""
HTML = """
<button id="dockCommandOpen" type="button" aria-expanded="false" aria-controls="dockCommandPalette">Workspace commands (Alt+K)</button>
<section id="dockCommandPalette" aria-label="Workspace command palette" hidden>
 <h4>Workspace commands</h4>
 <p>Keyboard: Alt+K opens; arrows choose commands; Enter activates; Escape closes. Ctrl/Command+Z and Shift+Z undo/redo workspace edits outside text fields.</p>
 <label for="dockCommandSearch">Search workspace commands</label>
 <input id="dockCommandSearch" type="search" maxlength="80" autocomplete="off">
 <button id="dockCommandClose" type="button">Close commands</button>
 <p id="dockCommandStatus" role="status" aria-live="polite"></p>
 <div id="dockCommandResults" role="group" aria-label="Available research commands"></div>
</section>
"""
CSS = """
#dockCommandPalette{box-sizing:border-box;border:1px solid #70857b;border-radius:8px;background:#101c18;color:#e5ece8;padding:10px;margin:8px 0;max-width:100%;overflow-wrap:anywhere}
#dockCommandPalette label{display:block;font-weight:600}
#dockCommandSearch{box-sizing:border-box;max-width:100%;width:min(100%,28rem);min-height:44px;color:inherit;background:#17291f}
#dockCommandResults{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,12rem),1fr));gap:6px;max-height:16rem;overflow:auto}
#dockCommandPalette button,#dockCommandOpen{min-height:44px;text-align:left;white-space:normal}
#dockCommandPalette button:focus-visible,#dockCommandSearch:focus-visible,#dockCommandOpen:focus-visible{outline:2px solid #ffb000;outline-offset:2px}
"""
JS = r"""
let dockCommandScope=null,dockCommandObserver=null,dockCommandOpener=null;
function dockCommandVisible(){
 const host=$('labDock');
 return !!host&&host.isConnected&&host.getClientRects().length>0&&
   !!$('dockCommandOpen')&&$('dockCommandOpen').getClientRects().length>0;
}
function dockCommandSnapshot(){
 const lab=dockState?dockCurrent():null;
 return JSON.stringify([epoch,dockMutation,lab?.id??null,lab?.kind??null,dockFocus??null,$('dockKind').value]);
}
function dockCommandsClose(restoreFocus=false){
 dockCommandObserver?.disconnect();dockCommandObserver=null;dockCommandScope=null;
 const opener=dockCommandOpener;dockCommandOpener=null;
 const palette=$('dockCommandPalette');
 if(!palette)return;
 palette.hidden=true;$('dockCommandOpen').setAttribute('aria-expanded','false');
 $('dockCommandSearch').value='';$('dockCommandResults').replaceChildren();
 $('dockCommandStatus').textContent='';
 if(restoreFocus&&opener?.isConnected&&dockCommandVisible())opener.focus();
}
function dockCommandEntries(){
 const lab=dockState?dockCurrent():null,entries=[];
 const click=(id,title,detail)=>{const button=$(id);if(button&&!button.disabled)
  entries.push({title,detail,enabled:()=>!$(id).disabled,run:()=>$(id).click()});};
 click('dockNew','New blank Lab','Create a local research workspace');
 click('dockTemplate','New starter template','Create a local research workspace');
 click('dockUndo','Undo workspace edit','Local research layout history');
 click('dockRedo','Redo workspace edit','Local research layout history');
 if(!lab)return entries;
 click('dockRefresh','Refresh observations','Read authorized research evidence only');
 if(dockFocus)entries.push({title:'Show all panels',detail:'Exit focused research panel',
   enabled:()=>!!dockFocus,run:()=>{dockFocus=null;renderDock();}});
 for(const [index,p] of lab.panels.entries()){
  const id=p.id,title=DOCK_TOOLS[p.tool]?.[0];if(!title)continue;
  entries.push({title:'Focus '+title+' · slot '+(index+1),detail:'Inspect existing panel',enabled:()=>dockCurrent()?.panels.some(x=>x.id===id),
    run:()=>{dockFocus=id;renderDock();}});
 }
 if(lab.panels.length<8){
  // Use exactly the existing server-declared Toolbox registry and kind guard.
  for(const [tool,entry] of Object.entries(DOCK_REGISTRY)){
   if(!entry.kinds.includes(lab.kind))continue;
   entries.push({title:'Add '+entry.title,detail:entry.category+' · '+entry.freshness,
    enabled:()=>!!dockState&&DOCK_TOOLS[tool]?.[1].includes(dockCurrent()?.kind)&&dockCurrent().panels.length<8,
    run:()=>{if(dockFocus)dockFocus=null;dockAdd(tool);}});
  }
 }
 return entries;
}
function dockCommandRender(){
 const host=$('dockCommandResults');host.replaceChildren();
 if(!dockCommandScope||!dockCommandVisible()||dockCommandScope!==dockCommandSnapshot()){
  dockCommandsClose(false);return;
 }
 const query=$('dockCommandSearch').value.trim().toLowerCase().slice(0,80),scope=dockCommandScope;
 const entries=dockCommandEntries().filter(x=>(x.title+' '+x.detail).toLowerCase().includes(query));
 for(const entry of entries){
  const button=dockButton(entry.title,()=>{
   if(!button.isConnected||dockCommandScope!==scope||scope!==dockCommandSnapshot()||
      !dockCommandVisible()||!entry.enabled()){dockCommandsClose(false);return;}
   dockCommandsClose(true);entry.run();
  });
  button.title=entry.detail;host.append(button);
 }
 $('dockCommandStatus').textContent=entries.length?entries.length+' available commands':'No compatible command matches';
}
function dockCommandsOpen(){
 if(!dockCommandVisible())return;
 dockCommandsClose(false);
 dockCommandOpener=$('dockCommandOpen');dockCommandScope=dockCommandSnapshot();
 $('dockCommandPalette').hidden=false;dockCommandOpener.setAttribute('aria-expanded','true');
 if(typeof MutationObserver==='function'){
  dockCommandObserver=new MutationObserver(()=>{
   if(dockCommandScope&&(!dockCommandVisible()||dockCommandScope!==dockCommandSnapshot()))dockCommandsClose(false);
  });
  // Only while open: hiding the active page or revoking session scope closes
  // the palette without leaving hidden research commands actionable.
  dockCommandObserver.observe(document.body,{attributes:true,childList:true,subtree:true,attributeFilter:['hidden','style','class']});
 }
 dockCommandRender();$('dockCommandSearch').focus();
}
$('dockCommandOpen').onclick=()=>dockCommandScope?dockCommandsClose(true):dockCommandsOpen();
$('dockCommandClose').onclick=()=>dockCommandsClose(true);
$('dockCommandSearch').oninput=dockCommandRender;
$('dockCommandPalette').addEventListener('keydown',event=>{
 if(!dockCommandScope)return;
 if(event.key==='Escape'){event.preventDefault();dockCommandsClose(true);return;}
 const buttons=[...$('dockCommandResults').querySelectorAll('button')];
 const current=buttons.indexOf(document.activeElement);
 if(event.key==='ArrowDown'||event.key==='ArrowUp'){
  event.preventDefault();if(!buttons.length)return;
  const direction=event.key==='ArrowDown'?1:-1;
  const next=current<0?(direction>0?0:buttons.length-1):(current+direction+buttons.length)%buttons.length;
  buttons[next].focus();
 }else if(event.key==='Enter'&&event.target===$('dockCommandSearch')&&buttons.length){
  event.preventDefault();buttons[0].click();
 }
});
document.addEventListener('keydown',event=>{
 if(event.defaultPrevented||event.repeat||!dockCommandVisible())return;
 const key=String(event.key).toLowerCase();
 if(event.altKey&&!event.ctrlKey&&!event.metaKey&&key==='k'){
  event.preventDefault();dockCommandsOpen();return;
 }
 if(!event.ctrlKey&&!event.metaKey||event.altKey)return;
 const target=event.target;
 // Preserve native editor undo/redo, including nested editable controls.
 if(target?.isContentEditable||target?.closest?.('input,textarea,select,[contenteditable]'))return;
 if(target!==document.body&&!target?.closest?.('#labDock'))return;
 const id=key==='z'?(event.shiftKey?'dockRedo':'dockUndo'):key==='y'?'dockRedo':null;
 if(id&&!$(id).disabled){event.preventDefault();dockCommandsClose(false);$(id).click();}
});
"""

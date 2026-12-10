"""Context-specific navigation over existing authenticated Desk surfaces."""
HTML = """<nav id="deskQuick" aria-label="Related page shortcuts" hidden><span id="deskQuickContext"></span><div id="deskQuickActions"></div><button id="quickLiveTicket" type="button" hidden>Order setup</button></nav>"""
CSS = """
#deskQuick{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:10px;min-width:0;margin:0 0 10px;padding:8px 10px;border:1px solid #385647;border-radius:9px;background:#101b16;color:#d9efe2;box-shadow:0 6px 16px #0004}
#deskQuickContext{color:#efc06a;font-size:11px;font-weight:700;white-space:nowrap}
#deskQuickActions{display:flex;gap:6px;flex:1;min-width:0;overflow-x:auto;scrollbar-width:thin}
#deskQuickActions button{flex:none;white-space:nowrap;background:#17291f;color:#ddf2e4;border:1px solid #385647;border-radius:6px;font-size:12px;padding:8px 10px;margin:0}
#deskQuickActions button:hover,#deskQuickActions button:focus-visible{outline:1px solid #efc06a;border-color:#efc06a}
#deskPanels>.desk-panel,#instrumentHome,#instrumentAdvanced,#orderTicket,#gbPanel,#admin,#advancedScreener,#labDock{scroll-margin-top:76px}
@media(max-width:700px){#deskQuick{display:block;padding:5px 6px}#deskQuickContext{display:block;margin-bottom:4px}#deskQuickActions button{min-height:40px}#deskPanels>.desk-panel,#instrumentHome,#instrumentAdvanced,#orderTicket,#gbPanel,#admin,#advancedScreener,#labDock{scroll-margin-top:88px}}
"""
JS = r"""
const deskQuickLabels={deskResearch:'Workspace',advancedScreener:'Advanced Screener',deskPortfolio:'Portfolio',deskBrokers:'Brokers & security',deskRouting:'Data routing',deskLibrary:'Strategy Library',deskPaper:'Trading',deskExecution:'Execution & risk',deskCharts:'Charts',deskReports:'Broker reports',deskArchive:'History',deskNotifications:'Notifications',instrumentHome:'Instrument',instrumentAdvanced:'Advanced Chart',orderTicket:'Order preview',gbPanel:'GB AI',admin:'Admin',labDock:'Research Labs'};
const deskQuickMap={
 deskResearch:['advancedScreener','deskCharts','gbPanel','deskLibrary','deskPortfolio'],
 advancedScreener:['deskResearch','deskCharts','deskLibrary','gbPanel','deskPortfolio'],
 labDock:['advancedScreener','deskPortfolio','gbPanel','deskCharts','deskLibrary'],
 deskPortfolio:['labDock','deskReports','deskCharts','gbPanel','deskExecution'],
 deskBrokers:['deskRouting','deskReports','deskPortfolio','admin','deskExecution','deskNotifications'],
 deskRouting:['deskBrokers','deskCharts','deskPaper','deskExecution','deskReports'],
 deskLibrary:['deskPaper','labDock','advancedScreener','deskCharts','gbPanel'],
 deskPaper:['deskLibrary','deskExecution','deskCharts','deskArchive','deskNotifications'],
 deskExecution:['deskPaper','deskReports','deskArchive','deskRouting','deskNotifications'],
 deskCharts:['deskResearch','advancedScreener','gbPanel','deskLibrary','deskPaper'],
 deskReports:['deskPortfolio','deskExecution','deskBrokers','deskArchive','deskNotifications'],
 deskArchive:['deskPaper','deskLibrary','deskReports','deskExecution','deskNotifications'],
 deskNotifications:['deskPaper','deskExecution','deskReports','deskPortfolio','deskArchive'],
 instrumentHome:['instrumentAdvanced','deskResearch','gbPanel','advancedScreener','deskPortfolio'],
 instrumentAdvanced:['instrumentHome','deskResearch','gbPanel','deskPaper','deskLibrary'],
 orderTicket:['instrumentHome','instrumentAdvanced','deskPortfolio','deskExecution','deskPaper'],
 gbPanel:['deskResearch','deskCharts','deskLibrary','deskPortfolio','advancedScreener'],
 admin:['deskBrokers','deskRouting','deskReports','deskNotifications','deskExecution']
};
let deskQuickCurrent=null,deskQuickSignature=null,deskQuickFrame=0,deskQuickPreferred=null;
function deskQuickVisible(id){
 const el=$(id);return !!el&&!el.hidden&&el.getClientRects().length>0;
}
function deskQuickAllowed(id){
 const el=$(id);
 if($('workspace').hidden||!el||!Object.hasOwn(deskQuickLabels,id))return false;
 // The AI and instrument panels can intentionally be hidden before opening.
 // Admin is opt-in for owners; advertise the shortcut only when already open.
 if(id==='gbPanel')return !!$('gbLauncher')&&!$('gbLauncher').hidden;
 if(id==='instrumentHome'||id==='instrumentAdvanced')return !!instrumentSelection;
 return !el.hidden;
}
function deskQuickTargets(id){
 let targets=deskQuickMap[id]||deskQuickMap.deskResearch;
 if(id==='instrumentAdvanced'&&!instrumentSelection)targets=targets.map(x=>x==='instrumentHome'?'deskCharts':x);
 if(id==='gbPanel'&&instrumentSelection)targets=targets.map(x=>x==='deskCharts'?'instrumentAdvanced':x);
 return [...new Set(targets)].filter(x=>x!==id&&deskQuickAllowed(x)).slice(0,5);
}
const deskTicketContexts=new Set(['deskPaper','deskExecution','deskCharts','instrumentAdvanced','instrumentHome']);
$('quickLiveTicket').onclick=()=>{if(deskTicketContexts.has(deskQuickCurrent)&&!$('workspace').hidden)openTicket();};
function deskQuickRender(id){
 $('quickLiveTicket').hidden=$('workspace').hidden||!deskTicketContexts.has(id);
 const actions=$('deskQuickActions');
 if($('workspace').hidden){
  $('deskQuick').hidden=true;actions.replaceChildren();$('deskQuickContext').textContent='';
  deskQuickCurrent=null;deskQuickSignature=null;deskQuickPreferred=null;return;
 }
 const targets=deskQuickTargets(id),signature=[epoch,id,...targets].join('|');
 $('deskQuick').hidden=false;
 if(signature===deskQuickSignature)return;
 const changed=id!==deskQuickCurrent;
 deskQuickCurrent=id;deskQuickSignature=signature;$('deskQuickContext').textContent=deskQuickLabels[id]||'Green Bull';
 actions.replaceChildren();const gen=epoch;
 for(const target of targets){
  const button=node('button',deskQuickLabels[target]);button.type='button';button.dataset.quickTarget=target;
  button.setAttribute('aria-label','Quick: '+deskQuickLabels[target]);
  button.onclick=()=>{if(gen===epoch&&button.isConnected&&deskQuickAllowed(target))deskQuickGo(target);};
  actions.append(button);
 }
 if(changed)actions.scrollLeft=0;
}
function deskQuickGo(id){
 if(!deskQuickAllowed(id))return;
 if(id==='gbPanel'){openGB();deskQuickPreferred=id;deskQuickRender(id);return;}
 if(id==='instrumentHome'||id==='instrumentAdvanced'){
  if(instrumentSelection){resetGB();showInstrumentPage(id);$(id).scrollIntoView({block:'start'});deskQuickPreferred=id;deskQuickRender(id);return;}
  id='deskCharts';
 }
 if(id==='deskResearch'&&instrumentSelection){
  $('researchLabOpen').click();deskQuickPreferred=id;deskQuickRender(id);return;
 }
 if($('workspace').classList.contains('instrument-open'))backToWorkspace();
 else if(!$('gbPanel').hidden)resetGB();
 if(!deskQuickVisible(id))return;
 deskQuickPreferred=id;deskQuickRender(id);
 $(id).scrollIntoView({block:'start'});
}
function deskQuickSync(){
 deskQuickFrame=0;
 if($('workspace').hidden){deskQuickRender(null);return;}
 if(!$('gbPanel').hidden){deskQuickRender('gbPanel');return;}
 for(const id of ['orderTicket','instrumentAdvanced','instrumentHome'])if(deskQuickVisible(id)){deskQuickRender(id);return;}
 const line=$('deskQuick').getBoundingClientRect().bottom+24;
 const candidates=['labDock','advancedScreener',...Array.from($('deskPanels').children).map(x=>x.id),'admin']
  .filter(deskQuickVisible).map(id=>({id,bounds:$(id).getBoundingClientRect()}));
 const active=candidates.filter(({bounds})=>bounds.top<=line&&bounds.bottom>line);
 if(deskQuickPreferred&&active.some(x=>x.id===deskQuickPreferred)){deskQuickRender(deskQuickPreferred);return;}
 if(active.length){deskQuickPreferred=null;deskQuickRender(active[0].id);return;}
 let nearest=null,distance=Infinity;
 for(const candidate of candidates){const d=Math.abs(candidate.bounds.top-line);if(d<distance){nearest=candidate.id;distance=d;}}
 deskQuickRender(nearest||'deskResearch');
}
function deskQuickSchedule(){if(!deskQuickFrame)deskQuickFrame=requestAnimationFrame(deskQuickSync);}
window.addEventListener('scroll',deskQuickSchedule,{passive:true});
window.addEventListener('resize',deskQuickSchedule);
window.addEventListener('hashchange',()=>{const id=location.hash.slice(1);if(Object.hasOwn(deskQuickMap,id))deskQuickPreferred=id;deskQuickSchedule();});
$('deskPanels').addEventListener('focusin',e=>{const el=e.target.closest('#advancedScreener,#labDock,.desk-panel');if(el&&Object.hasOwn(deskQuickMap,el.id)){deskQuickPreferred=el.id;deskQuickRender(el.id);}});
const deskQuickObserver=new MutationObserver(deskQuickSchedule);
for(const id of ['workspace','gbPanel','instrumentHome','instrumentAdvanced','orderTicket','admin'])deskQuickObserver.observe($(id),{attributes:true,attributeFilter:['hidden','class']});
deskQuickSchedule();
"""

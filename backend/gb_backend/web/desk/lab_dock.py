"""User-added research docks. Existing data and chart adapters, no execution."""
from . import lab_tools
HTML = """
<section id="labDock" class="research-card" aria-labelledby="dockHeading">
<h3 id="dockHeading">Modular Research Workspace</h3>
<p>Research-only · saved selections are not orders or actual holdings.</p>
<div class="dock-controls"><label>New Lab<select id="dockKind"><option value="stock">Stock Lab</option><option value="portfolio">Portfolio Lab</option><option value="options">Options Lab</option></select></label><button id="dockNew" type="button">New blank Lab</button><button id="dockSave" type="button">Save workspace</button><button id="dockLoad" type="button">Restore workspace</button><button id="dockRefresh" type="button">Refresh observations</button></div>
<p id="dockStatus" role="status"></p><p id="dockDataStatus" role="status"></p><div id="dockTabs" class="dock-controls"></div>
<div id="dockSelection"></div>
<div class="dock-controls"><label>Search tools<input id="dockSearch" type="search"></label><label>Add at slot<select id="dockSlot" aria-label="Add tool at slot"></select></label></div>
<div class="dock-shell"><aside id="dockTools" aria-label="Research toolbox"></aside><div id="dockCanvas" aria-label="Research docks"></div></div>
</section>
"""
CSS = """
#labDock{min-width:0;overflow-wrap:anywhere}.dock-controls{display:flex;flex-wrap:wrap;align-items:end;gap:6px;margin:6px 0}.dock-controls label{flex:1 1 8rem;min-width:0}.dock-controls input,.dock-controls select{box-sizing:border-box;width:100%}.dock-shell{display:grid;grid-template-columns:minmax(8rem,1fr) minmax(0,4fr);gap:8px}.dock-shell aside{display:flex;flex-direction:column;gap:5px;min-width:0}.dock-shell aside button{text-align:left}#dockCanvas{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;align-items:start;min-width:0;min-height:10rem}.dock-panel{min-width:0;border:1px solid #64748b;border-radius:8px;padding:8px;overflow:hidden}.dock-wide{grid-column:1/-1}.dock-panel header{display:flex;flex-wrap:wrap;align-items:center;gap:4px}.dock-panel header strong{flex:1 1 6rem}.dock-panel textarea{width:100%;min-height:8rem;box-sizing:border-box}.dock-panel .evidence-scroll{overflow:auto;max-height:20rem}.dock-panel .gb-chart-plot svg{width:100%}.dock-active{outline:2px solid #10b981}.dock-drop{grid-column:1/-1;border:1px dashed #64748b;border-radius:8px;padding:12px}
@media(max-width:700px){.dock-shell{grid-template-columns:1fr}.dock-shell aside{flex-direction:row;flex-wrap:wrap}#dockCanvas{grid-template-columns:1fr}}
"""
JS = r"""
const DOCK_TOOLS={chart:['Advanced Chart',['stock','portfolio']],metrics:['Research Metrics',['stock','portfolio']],allocation:['Portfolio Allocation',['portfolio']],performance:['Portfolio Performance',['portfolio']],strategy:['Saved Strategy Configuration',['options']],notes:['Research Notepad',['stock','portfolio','options']],table:['Observation Data Table',['stock','portfolio']],sheet:['Research Spreadsheet',['stock','portfolio','options']],correlation:['Portfolio Correlation',['portfolio']],concentration:['Portfolio Concentration',['portfolio']],stress:['Portfolio Stress Scenarios',['portfolio']],payoff:['Option Payoff & Scenario',['options']],greeks:['Combined & Leg Greeks',['options']],premium:['Option Model Premium',['options']],vol_scenario:['IV Sensitivity',['options']],time_scenario:['Time Decay Scenarios',['options']],exposure:['Selected Option Exposure',['options']],parity:['Straddle & Model Parity',['options']]};
let dockState=null,dockVersion=0,dockMutation=0,dockRequest=0,dockSelectionRequest=0,dockPersist=0,dockRenderers=[],dockCache=null,dockDataTask=null;
const dockId=()=>crypto.randomUUID();
const dockCurrent=()=>dockState.labs.find(l=>l.id===dockState.active);
const dockButton=(label,fn)=>{const b=node('button',label);b.type='button';b.onclick=fn;return b;};
function dockNew(kind){
 if(!dockState)dockState={active:null,labs:[]};
 if(dockState.labs.length>=4){$('dockStatus').textContent='Maximum four labs';return;}
 const lab={id:dockId(),name:kind[0].toUpperCase()+kind.slice(1)+' Lab '+(dockState.labs.length+1),kind,members:[],strategy:null,panels:[]};
 dockState.labs.push(lab);dockState.active=lab.id;dockChange();
}
function dockDispose(){for(const c of dockRenderers)c.dispose();dockRenderers=[];}
function clearDock(){
 dockRequest++;dockSelectionRequest++;dockPersist++;dockMutation++;dockDispose();dockCache=null;dockDataTask=null;dockModelCache=null;dockVersion=0;dockState=null;
 for(const id of ['dockTabs','dockSelection','dockTools','dockCanvas','dockStatus','dockDataStatus'])$(id).replaceChildren();
 $('dockSearch').value='';$('dockSlot').replaceChildren();$('dockKind').value='stock';$('dockSave').disabled=true;$('dockLoad').disabled=false;$('dockRefresh').disabled=true;
 $('dockCanvas').append(node('p','Create a blank Lab or restore your saved workspace.'));
}
function dockChange(){dockMutation++;dockSelectionRequest++;renderDock();}
function dockTouch(){dockMutation++;}
function dockContext(){const l=dockCurrent();return {kind:l.kind,members:l.members,strategy:l.strategy};}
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
  if(!title.toLowerCase().includes(query))continue;
  const b=dockButton(title,()=>dockAdd(tool,$('dockSlot').value==='end'?undefined:Number($('dockSlot').value)));b.disabled=!kinds.includes(l.kind)||l.panels.length>=8;b.draggable=!b.disabled;
  b.ondragstart=e=>{e.dataTransfer.setData('application/x-gb-tool',tool);e.dataTransfer.effectAllowed='copy';};host.append(b);
 }
}
function dockSelector(l){
 const host=$('dockSelection');host.replaceChildren();
 const rename=node('input','');rename.value=l.name;rename.maxLength=60;rename.setAttribute('aria-label','Lab name');
 rename.onchange=()=>{if(rename.value.trim()){l.name=rename.value.trim();dockChange();}else rename.value=l.name;};
 host.append(rename,dockButton('Close Lab',()=>{if(!confirm('Close this research lab and its local notes?'))return;dockState.labs=dockState.labs.filter(x=>x!==l);if(!dockState.labs.length){dockState=null;dockMutation++;renderDock();return;}dockState.active=dockState.labs[0].id;dockChange();}));
 if(l.kind==='options'){
  dockOptionMaster(host,l);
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
 host.append(node('h4',l.kind==='portfolio'?'Add to Portfolio':'Add Instrument'));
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
  member.append(dockButton('Remove '+m.symbol,()=>{l.members=l.members.filter(x=>x!==m);dockChange();}));host.append(member);
 }
}
function dockPanel(p,index,l){
 const panel=node('article','');panel.className='dock-panel'+(p.wide?' dock-wide':'');panel.dataset.panel=p.id;
 panel.ondragover=e=>e.preventDefault();panel.ondrop=e=>dockDrop(e,index);
 const header=node('header',''),title=node('strong',DOCK_TOOLS[p.tool][0]);title.draggable=true;title.ondragstart=e=>{e.dataTransfer.setData('application/x-gb-panel',p.id);e.dataTransfer.effectAllowed='move';};
 header.append(title,dockButton('↑',()=>dockMove(p.id,index-1)),dockButton('↓',()=>dockMove(p.id,index+1)),dockButton(p.wide?'Narrow':'Widen',()=>{p.wide=!p.wide;dockChange();}),dockButton('Close',()=>{l.panels=l.panels.filter(x=>x!==p);dockChange();}));
 const context=node('p',l.kind==='options'?(l.draft?.legs.length?l.draft.underlying+' · '+l.draft.legs.map(x=>x.expiry+' '+x.strike+' '+x.option_type+' '+x.side+' ×'+x.quantity).join(' · '):(l.strategy?'Saved strategy revision':'No contracts selected')):(l.members.map(m=>m.symbol).join(', ')||'No instruments selected'));
 const body=node('div','');body.className='dock-body';panel.append(header,context,body);
 if(p.tool==='notes'){
  const area=node('textarea','');area.maxLength=1000;area.value=p.note;area.setAttribute('aria-label','Research note');area.oninput=()=>{p.note=area.value;dockTouch();};body.append(area,node('p','Private note · save workspace to persist.'));
 }else if(p.tool==='sheet')dockSheet(body,p,l);
 else body.textContent='Waiting for master context…';
 return panel;
}
function dockFill(data,l){
 for(const p of l.panels){
  if(p.tool==='notes'||p.tool==='sheet')continue;
  const host=$('dockCanvas').querySelector('[data-panel="'+p.id+'"] .dock-body');if(!host)continue;host.replaceChildren();
  if(DOCK_MODEL_TOOLS.includes(p.tool)){dockModelFill(host,p.tool,data.model);continue;}
  if(p.tool==='strategy'){
   if(!data.review){host.textContent='Select a saved strategy revision.';continue;}
   const r=data.review;host.append(node('p','Normalized configuration only · not a backtest'));
   for(const c of r.cases){host.append(node('p','Case '+(c.case_index+1)+' · '+c.entry_start+' – '+c.entry_end));
    labTable(host,['Action','Option','Expiry','Lots','Strike mode'],c.legs.map(x=>[x.action,x.option_type,x.expiry,x.lots,x.strike_mode]));
    for(const note of c.normalization_notes||[])host.append(node('p',note));}continue;
  }
  const rows=data.results||[];
  if(!rows.length){host.textContent='Add instruments in the master selector.';continue;}
  if(p.tool==='chart'){
   const pick=node('select','');pick.setAttribute('aria-label','Selected basket member');for(const [i,r] of rows.entries())pick.append(new Option(r.exchange+' '+r.symbol,String(i)));
   const plot=node('div','');host.append(pick,plot);const chart=new DeskCandleChart(plot);dockRenderers.push(chart);const show=()=>chart.updateStored(rows[Number(pick.value)]);pick.onchange=show;show();
  }else if(p.tool==='metrics'){
   labTable(host,['Symbol','Last close','RSI14','SMA20','Evidence'],rows.map(r=>[r.symbol,r.bars.at(-1)?.close,r.metrics?.rsi14,r.metrics?.sma20,r.status]));
  }else if(p.tool==='table'){
   labTable(host,['Symbol','Day','Close','Volume','Source acquired'],rows.flatMap(r=>r.bars.slice(-20).map(b=>[r.symbol,b.day,b.close,b.volume,b.fetched_at])));
  }else if(p.tool==='allocation'){
   labTable(host,['Instrument','Normalized weight (%)'],data.portfolio.allocation.map(x=>[x.symbol,x.weight_pct]));
  }else if(p.tool==='correlation'){
   host.append(node('p','Pearson correlation using exact matched daily observation intervals; no forecast.'));
   const pairs=data.extras.correlation;
   labTable(host,['Left','Right','Matched pairs','Correlation'],pairs.map(x=>[x.left_exchange+':'+x.left,x.right_exchange+':'+x.right,x.pairs,x.correlation]));
   dockCorrelationHeatmap(host,rows,pairs);
   labTable(host,['Left','Right','Observations','From','To','Relative strength (%)'],pairs.flatMap(x=>x.relative_strength.map(y=>[x.left_exchange+':'+x.left,x.right_exchange+':'+x.right,y.observations,y.start,y.end,y.relative_pct])));
   labTable(host,['Left','Right','Lag','Pairs','Correlation'],pairs.flatMap(x=>x.lags.map(y=>[x.left,x.right,y.lag,y.pairs,y.correlation])));
  }else if(p.tool==='concentration'){
   labTable(host,['Measure','Value'],Object.entries(data.extras.concentration));host.append(node('p','Initial weight concentration, not sector exposure.'));
  }else if(p.tool==='stress'){
   labTable(host,['Uniform instantaneous shock (%)','Basket return (%)'],data.extras.scenarios.map(x=>[x.shock_pct,x.basket_return_pct]));host.append(node('p','Hypothetical uniform shock, not a forecast.'));
   labTable(host,['Isolated member','Shock (%)','Basket contribution (%)'],data.extras.isolated_stress.map(x=>[x.exchange+' '+x.symbol,x.shock_pct,x.basket_return_pct]));
   dockCapitalStress(host,data.extras.scenarios.map(x=>({label:'Uniform '+x.shock_pct+'%',pct:Number(x.basket_return_pct)})));
  }else if(p.tool==='performance'){
   const r=data.portfolio;host.append(node('p','Fixed initial weights; no rebalancing. Common observation dates: '+r.common_days),node('p','Observed return (%) '+(r.return_pct??'Unavailable')+' · Drawdown (%) '+(r.drawdown_pct??'Unavailable')));
   labTable(host,['Common date','Research index (base 100)'],r.series.map(x=>[x.day,x.value]));
  }
 }
}
async function dockRead(force=false){
 const l=dockCurrent(),gen=epoch,req=++dockRequest;const context=dockContext(),key=JSON.stringify(context);
 if(!l.panels.some(p=>!['notes','sheet'].includes(p.tool)))return;
 $('dockDataStatus').textContent='Loading selected research context…';
 try{
  if(force){dockCache=null;dockDataTask=null;}
  let data=dockCache?.key===key?dockCache.data:null;
  if(!data){
   if(dockDataTask?.key!==key)dockDataTask={key,promise:api('/api/workspace/labs/data',context)};
   const task=dockDataTask;
   try{data=await task.promise;}finally{if(dockDataTask===task)dockDataTask=null;}
   if(gen!==epoch||req!==dockRequest)return;
   if(data.kind!==l.kind||data.live!==false||data.execution_eligible!==false)throw Error('Invalid Lab evidence');
   dockCache={key,data};
  }
  if(gen!==epoch||req!==dockRequest)return;
  if(l.kind==='options'&&l.draft&&l.panels.some(p=>DOCK_MODEL_TOOLS.includes(p.tool))){
   const mk=JSON.stringify(l.draft);let modeled=!force&&dockModelCache?.key===mk?dockModelCache.data:null;
   if(!modeled)modeled=await api('/api/workspace/labs/options/model',{draft:l.draft});
   if(gen!==epoch||req!==dockRequest)return;
   if(modeled.model_only!==true)throw Error('Invalid model result');dockModelCache={key:mk,data:modeled};data={...data,model:modeled};
  }
  dockFill(data,l);$('dockDataStatus').textContent='Stored research evidence · separate source snapshots · no live orders';
 }catch(e){if(gen===epoch&&req===dockRequest){$('dockDataStatus').textContent=e.message;for(const p of l.panels)if(!['notes','sheet'].includes(p.tool))$('dockCanvas').querySelector('[data-panel="'+p.id+'"] .dock-body').textContent='Evidence unavailable';}}
}
function renderDock(force=false){
 dockRequest++;dockDispose();$('dockDataStatus').textContent='';$('dockTabs').replaceChildren();$('dockSelection').replaceChildren();$('dockCanvas').replaceChildren();
 $('dockSave').disabled=!dockState;$('dockRefresh').disabled=!dockState;
 if(!dockState){$('dockTools').replaceChildren();$('dockSlot').replaceChildren();$('dockCanvas').append(node('p','Create a blank Lab or restore your saved workspace.'));return;}
 for(const l of dockState.labs){const b=dockButton(l.name,()=>{dockState.active=l.id;dockChange();});b.className=l.id===dockState.active?'dock-active':'';b.setAttribute('aria-pressed',String(l.id===dockState.active));$('dockTabs').append(b);}
 const l=dockCurrent();dockSelector(l);dockPalette();l.panels.forEach((p,i)=>$('dockCanvas').append(dockPanel(p,i,l)));
 const drop=node('div','Drop tools here or tap a tool in the Toolbox');drop.className='dock-drop';drop.ondragover=e=>e.preventDefault();drop.ondrop=e=>dockDrop(e,l.panels.length);$('dockCanvas').append(drop);
 dockRead(force);
}
$('dockNew').onclick=()=>dockNew($('dockKind').value);$('dockSearch').oninput=dockPalette;
$('dockRefresh').onclick=()=>{if(dockState)renderDock(true);};
$('dockSave').onclick=async()=>{
 if(!dockState)return;const gen=epoch,req=++dockPersist,mutation=dockMutation;
 $('dockSave').disabled=true;
 try{const r=await api('/api/workspace/labs/save',{revision:dockVersion,layout:structuredClone(dockState)});if(gen!==epoch||req!==dockPersist)return;dockVersion=r.revision;$('dockStatus').textContent='Saved revision '+r.revision+(mutation!==dockMutation?' · local edits not saved':'');}
 catch(e){if(gen===epoch&&req===dockPersist)$('dockStatus').textContent=e.message;}
 finally{if(gen===epoch&&req===dockPersist)$('dockSave').disabled=!dockState;}
};
$('dockLoad').onclick=async()=>{
 if(dockState&&!confirm('Restore saved workspace? Unsaved local changes will be replaced.'))return;
 const gen=epoch,req=++dockPersist,mutation=dockMutation;$('dockLoad').disabled=true;
 try{const r=await api('/api/workspace/labs/layout');if(gen!==epoch||req!==dockPersist||mutation!==dockMutation)return;
  dockVersion=r.revision;dockState=r.layout;dockCache=null;dockDataTask=null;dockModelCache=null;dockChange();$('dockStatus').textContent=r.layout?'Restored revision '+r.revision:'No saved workspace';
 }catch(e){if(gen===epoch&&req===dockPersist)$('dockStatus').textContent=e.message;}
 finally{if(gen===epoch&&req===dockPersist)$('dockLoad').disabled=false;}
};
"""
CSS += lab_tools.CSS
JS = lab_tools.JS + JS + '\nclearDock();\n'


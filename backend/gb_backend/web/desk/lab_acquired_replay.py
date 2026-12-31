"""Distinct common retained acquisition timestamp replay UI."""
HTML="""
<section id="acquiredReplay" class="research-card" aria-labelledby="acquiredReplayHeading">
<h3 id="acquiredReplayHeading">Linked retained acquisition replay</h3>
<p>Choose 2–8 saved chart, table or timeline panels. Only exact known source acquisition timestamps enter this clock. Late-acquired older observations become visible at their actual acquisition instant, sorted by observed date for viewing. Unknown acquisitions are excluded. This is not a complete historical version archive or point-in-time certified market replay.</p>
<div class="dock-controls"><button id="acquiredReplayLoad" type="button">Load project acquisition sources</button><label>Saved acquisition group<select id="acquiredReplayGroup"></select></label><button id="acquiredReplayPrepare" type="button" disabled>Prepare acquisition replay</button></div><div id="acquiredReplaySelection"></div>
<label>Reopen acquisition checkpoint<input id="acquiredReplayImport" type="file" accept=".json,application/json"></label><p id="acquiredReplayStatus" role="status"></p>
<div id="acquiredReplayControls" hidden><div class="dock-controls"><button id="acquiredReplayPrev" type="button">Previous acquisition</button><button id="acquiredReplayNext" type="button">Next acquisition</button><button id="acquiredReplayPlay" type="button">Play</button><label>Common acquisition instant<input id="acquiredReplaySeek" type="range" min="0" max="0" value="0"></label><button id="acquiredReplayPin" type="button">Pin acquisition</button><button id="acquiredReplayExport" type="button">Export acquisition checkpoint</button></div>
<p id="acquiredReplayCursor" role="status"></p><div id="acquiredReplayPanels"></div><h4>Comparison pins</h4><div id="acquiredReplayPins"></div></div>
</section>
"""
CSS="""
#acquiredReplay{min-width:0;overflow-wrap:anywhere}#acquiredReplaySelection{display:grid;gap:5px}
#acquiredReplaySelection select{max-width:100%}#acquiredReplayPanels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
#acquiredReplayPanels .evidence-scroll,#acquiredReplayPins .evidence-scroll{overflow:auto;max-height:18rem}
#acquiredReplayControls[hidden]{display:none}#acquiredReplayPanels .gb-chart-toolbar{display:none}
@media(max-width:700px){#acquiredReplayPanels{grid-template-columns:1fr}}
"""
JS=r"""
const ACQUIRED_TOOLS=new Set(['chart','table','timeline']);
const acquiredInstant=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00$/.test(x)&&Number.isFinite(Date.parse(x));
let acquiredReplayState=null,acquiredReplayRequest=0,acquiredReplayTimer=null,acquiredReplayProject=null,acquiredReplayGroups=[],acquiredReplayReports=[],acquiredReplaySelections=[],acquiredReplayViews=[];
const acquiredReplayActive=(gen,req)=>gen===epoch&&req===acquiredReplayRequest;
const acquiredReplayStatus=s=>{$('acquiredReplayStatus').textContent=s;};
function acquiredReplayPause(){if(acquiredReplayTimer!==null)clearInterval(acquiredReplayTimer);acquiredReplayTimer=null;$('acquiredReplayPlay').textContent='Play';}
function acquiredReplayClear(){
 acquiredReplayPause();for(const v of acquiredReplayViews)v.chart?.dispose();acquiredReplayViews=[];acquiredReplayState=null;
 $('acquiredReplayPanels').replaceChildren();$('acquiredReplayPins').replaceChildren();$('acquiredReplayCursor').textContent='';$('acquiredReplayControls').hidden=true;
}
function acquiredReplayReset(){
 acquiredReplayRequest++;acquiredReplayClear();acquiredReplayProject=null;acquiredReplayGroups=[];acquiredReplayReports=[];acquiredReplaySelections=[];
 $('acquiredReplaySelection').replaceChildren();$('acquiredReplayGroup').replaceChildren();$('acquiredReplayPrepare').disabled=true;$('acquiredReplayImport').value='';
 acquiredReplayStatus('Open an exact saved project revision or import an acquisition checkpoint.');
}
function acquiredReplaySelection(){
 acquiredReplayRequest++;acquiredReplayClear();acquiredReplaySelections=[];
 const host=$('acquiredReplaySelection');host.replaceChildren();
 const current=acquiredReplayGroups[Number($('acquiredReplayGroup').value)];$('acquiredReplayPrepare').disabled=!current;if(!current)return;
 const members=new Set(current.group.context.members.map(m=>m.exchange+':'+m.symbol));
 for(const p of current.lab.panels.filter(p=>p.group_id===current.group.id&&ACQUIRED_TOOLS.has(p.tool))){
  const label=node('label',p.tool+' · '+p.id.slice(0,8)+' '),select=node('select','');select.setAttribute('aria-label','Saved acquisition report for '+p.tool+' '+p.id.slice(0,8));
  select.append(new Option('Not selected',''));
  for(const r of acquiredReplayReports.filter(x=>x.timeframe==='daily'&&members.has(x.exchange+':'+x.symbol)&&linkedReplayHash(x.digest)))
   select.append(new Option(r.exchange+':'+r.symbol+' · '+r.as_of+' · '+r.digest.slice(0,12),r.report_id));
  select.onchange=()=>{acquiredReplayRequest++;acquiredReplayClear();};label.append(select);host.append(label);acquiredReplaySelections.push({panel:p,select});
 }
 if(acquiredReplaySelections.length<2)$('acquiredReplayPrepare').disabled=true;
 acquiredReplayStatus('Choose exact daily reports for at least two chart/table/timeline panels.');
}
async function acquiredReplayLoad(){
 acquiredReplayReset();const project=dockProject;if(!project){acquiredReplayStatus('Open a named project first.');return;}
 const gen=epoch,req=++acquiredReplayRequest;
 try{
  const [p,r]=await Promise.all([api('/api/workspace/labs/projects/revision',{project_id:project.project_id,revision:project.revision}),api('/api/workspace/research/library')]);
  if(!acquiredReplayActive(gen,req))return;
  if(p.project_id!==project.project_id||p.revision!==project.revision||!linkedReplayHash(p.evidence_sha256)||!Array.isArray(p.layout?.labs)||r.private!==true||!Array.isArray(r.items))throw Error('Invalid immutable acquisition source');
  acquiredReplayProject=p;acquiredReplayReports=r.items;
  for(const lab of p.layout.labs.filter(x=>['stock','portfolio'].includes(x.kind)))for(const group of lab.groups||[])
   if(lab.panels.filter(x=>x.group_id===group.id&&ACQUIRED_TOOLS.has(x.tool)).length>=2)acquiredReplayGroups.push({lab,group});
  $('acquiredReplayGroup').replaceChildren(...acquiredReplayGroups.map(({lab,group},i)=>new Option(lab.name+' · '+group.name,String(i))));
  if(!acquiredReplayGroups.length){acquiredReplayStatus('No saved compatible linked group.');return;}
  acquiredReplaySelection();
 }catch(e){if(acquiredReplayActive(gen,req))acquiredReplayStatus(linkedReplayError(e));}
}
function acquiredReplayValidate(r,spec){
 const c=r?.checkpoint,t=r?.timeline,p=r?.panels,counts=r?.prefix_counts;
 if(!c||c.version!==1||c.format!=='greenbull-acquired-linked-replay-v1'||c.mode!=='retained_acquisition_instants'||
    !linkedReplayHash(r.checkpoint_sha256)||!linkedReplayHash(c.project_sha256)||!linkedReplayHash(c.group_context_sha256)||!linkedReplayHash(c.project_layout_sha256)||
    !['point_in_time_verified','live','execution_eligible'].every(k=>r[k]===false&&c[k]===false)||
    !Array.isArray(p)||p.length<2||p.length>8||!Array.isArray(c.panels)||p.length!==c.panels.length||
    !Array.isArray(t)||!t.length||t.length>960||t.some((v,i)=>!acquiredInstant(v)||i>0&&v<=t[i-1])||
    !Array.isArray(counts)||counts.length!==t.length||!t.includes(c.cursor_at)||!Array.isArray(c.pins)||c.pins.length>12||
    new Set(c.pins).size!==c.pins.length||c.pins.some(v=>!t.includes(v)))throw Error('Invalid acquisition replay receipt');
 if(spec&&(!['project_id','project_revision','project_sha256','lab_id','group_id'].every(k=>c[k]===spec[k])||
    spec.panels.length!==p.length||spec.panels.some(a=>!c.panels.some(b=>['panel_id','report_id','report_sha256'].every(k=>a[k]===b[k])))))throw Error('Acquisition scope changed');
 for(let i=0;i<p.length;i++){
  const x=p[i],ref=c.panels[i];
  if(!ACQUIRED_TOOLS.has(x.tool)||!linkedReplayHash(x.known_acquisition_rows_sha256)||!linkedReplayHash(x.report_sha256)||
     Object.keys(ref).some(k=>replayCanonicalJSON(ref[k])!==replayCanonicalJSON(x[k]))||
     !Number.isSafeInteger(x.unknown_acquisition_observations)||x.unknown_acquisition_observations<0||
     !Array.isArray(x.rows)||x.rows.length!==x.known_acquisition_observations||x.rows.length+x.unknown_acquisition_observations>120||
     new Set(x.rows.map(b=>b.day)).size!==x.rows.length||
     x.rows.some((b,j)=>!linkedReplayDay(b.day)||!acquiredInstant(b.available_at)||!t.includes(b.available_at)||
      typeof b.fetched_at!=='string'||!Number.isFinite(Date.parse(b.fetched_at))||Date.parse(b.fetched_at)!==Date.parse(b.available_at)||
      j>0&&(b.available_at<x.rows[j-1].available_at||b.available_at===x.rows[j-1].available_at&&b.day<=x.rows[j-1].day)))throw Error('Invalid acquisition panel');
 }
 if(new Set(p.map(x=>x.panel_id)).size!==p.length||counts.some((a,i)=>!Array.isArray(a)||a.length!==p.length||
    a.some((n,j)=>n!==p[j].rows.filter(x=>x.available_at<=t[i]).length)))throw Error('Invalid common acquisition clock');
 return c;
}
async function acquiredReplayInstall(r,spec,gen,req){
 const c=acquiredReplayValidate(r,spec);
 if(await linkedReplayDigest(c)!==r.checkpoint_sha256)throw Error('Acquisition checkpoint digest mismatch');
 for(const p of r.panels)if(await linkedReplayDigest(p.rows)!==p.known_acquisition_rows_sha256)throw Error('Acquisition rows digest mismatch');
 if(!acquiredReplayActive(gen,req))return;
 acquiredReplayClear();acquiredReplayState={receipt:r,cursor:r.timeline.indexOf(c.cursor_at),pins:[...c.pins]};
 for(const p of r.panels){
  const frame=node('article','');frame.className='dock-panel';frame.append(node('h4',p.tool+' · '+p.exchange+':'+p.symbol),node('p','Exact saved report '+p.report_id+' · '+p.report_sha256));
  const info=node('p',''),body=node('div','');frame.append(info,body);$('acquiredReplayPanels').append(frame);
  acquiredReplayViews.push({info,body,chart:p.tool==='chart'?new DeskCandleChart(body):null});
 }
 $('acquiredReplayControls').hidden=false;acquiredReplayStatus(r.project_name+' · revision '+c.project_revision+' · '+r.group_name+' · retained revisions only, not PIT.');
 acquiredReplayRender();
}
async function acquiredReplayPrepare(){
 const p=acquiredReplayProject,group=acquiredReplayGroups[Number($('acquiredReplayGroup').value)];if(!p||!group)return;
 acquiredReplayClear();const gen=epoch,req=++acquiredReplayRequest;
 const panels=acquiredReplaySelections.filter(x=>x.select.value).map(({panel,select})=>{const r=acquiredReplayReports.find(x=>x.report_id===select.value);return {panel_id:panel.id,report_id:r.report_id,report_sha256:r.digest};});
 if(panels.length<2||panels.length>8){acquiredReplayStatus('Choose two to eight supported panels.');return;}
 const spec={project_id:p.project_id,project_revision:p.revision,project_sha256:p.evidence_sha256,lab_id:group.lab.id,group_id:group.group.id,panels};
 try{const r=await api('/api/workspace/labs/replay/acquired/prepare',spec);if(acquiredReplayActive(gen,req))await acquiredReplayInstall(r,spec,gen,req);}
 catch(e){if(acquiredReplayActive(gen,req)){acquiredReplayClear();acquiredReplayStatus(linkedReplayError(e));}}
}
function acquiredReplayRows(p,n){return p.rows.slice(0,n).sort((a,b)=>a.day.localeCompare(b.day));}
function acquiredReplayRender(){
 const s=acquiredReplayState;if(!s)return;const r=s.receipt,i=s.cursor,t=r.timeline[i],counts=r.prefix_counts[i];
 $('acquiredReplaySeek').max=r.timeline.length-1;$('acquiredReplaySeek').value=i;$('acquiredReplaySeek').setAttribute('aria-valuetext',t);
 $('acquiredReplayCursor').textContent='Common acquisition '+t+' · '+(i+1)+' / '+r.timeline.length;
 $('acquiredReplayPrev').disabled=i===0;$('acquiredReplayNext').disabled=i===r.timeline.length-1;$('acquiredReplayPlay').disabled=i===r.timeline.length-1;
 $('acquiredReplayPin').disabled=s.pins.includes(t)||s.pins.length>=12;
 for(const [j,p] of r.panels.entries()){
  const v=acquiredReplayViews[j],rows=acquiredReplayRows(p,counts[j]),last=rows.at(-1);
  v.info.textContent=(last?rows.length+' known acquired observations · most recent observed day '+last.day:'No known acquisition available at this instant')+' · '+p.unknown_acquisition_observations+' unknown acquisitions excluded';
  if(v.chart){if(last)v.chart.updateStored({exchange:p.exchange,symbol:p.symbol,instrument:p.instrument,bars:rows,live:false,execution_eligible:false},'daily');else v.chart.clearData();}
  else{v.body.replaceChildren();labTable(v.body,p.tool==='table'?['Observed date','Acquired instant','Open','High','Low','Close','Volume']:['Observed date','Acquired instant','Close'],
   rows.map(b=>p.tool==='table'?[b.day,b.available_at,b.open,b.high,b.low,b.close,b.volume]:[b.day,b.available_at,b.close]));}
 }
 const pins=$('acquiredReplayPins');pins.replaceChildren();labTable(pins,['Pinned acquisition',...r.panels.map(p=>p.exchange+':'+p.symbol+' '+p.tool)],s.pins.map(pin=>[pin,...r.panels.map((p,j)=>{
  if(pin>t)return 'Later than cursor; hidden';const n=r.prefix_counts[r.timeline.indexOf(pin)][j],last=acquiredReplayRows(p,n).at(-1);
  return last?last.day+' · close '+last.close:'No known acquisition';
 })]));
 for(const pin of s.pins)pins.append(dockButton('Remove acquisition pin '+pin,()=>{if(acquiredReplayState===s){s.pins=s.pins.filter(x=>x!==pin);acquiredReplayRender();}}));
}
function acquiredReplayStep(n){const s=acquiredReplayState;if(!s)return;s.cursor=Math.max(0,Math.min(s.receipt.timeline.length-1,s.cursor+n));if(s.cursor===s.receipt.timeline.length-1)acquiredReplayPause();acquiredReplayRender();}
$('acquiredReplayLoad').onclick=acquiredReplayLoad;$('acquiredReplayGroup').onchange=acquiredReplaySelection;$('acquiredReplayPrepare').onclick=acquiredReplayPrepare;
$('acquiredReplayPrev').onclick=()=>{acquiredReplayPause();acquiredReplayStep(-1);};$('acquiredReplayNext').onclick=()=>{acquiredReplayPause();acquiredReplayStep(1);};
$('acquiredReplaySeek').oninput=()=>{acquiredReplayPause();if(acquiredReplayState){acquiredReplayState.cursor=Number($('acquiredReplaySeek').value);acquiredReplayRender();}};
$('acquiredReplayPlay').onclick=()=>{if(acquiredReplayTimer!==null){acquiredReplayPause();return;}if(!acquiredReplayState)return;$('acquiredReplayPlay').textContent='Pause';acquiredReplayTimer=setInterval(()=>acquiredReplayStep(1),700);};
$('acquiredReplayPin').onclick=()=>{acquiredReplayPause();const s=acquiredReplayState;if(s){const t=s.receipt.timeline[s.cursor];if(!s.pins.includes(t)&&s.pins.length<12){s.pins.push(t);acquiredReplayRender();}}};
$('acquiredReplayExport').onclick=async()=>{
 acquiredReplayPause();const s=acquiredReplayState;if(!s)return;const gen=epoch,req=acquiredReplayRequest;
 try{const checkpoint={...s.receipt.checkpoint,cursor_at:s.receipt.timeline[s.cursor],pins:[...s.pins]},checkpoint_sha256=await linkedReplayDigest(checkpoint);
  if(!acquiredReplayActive(gen,req)||acquiredReplayState!==s||checkpoint.cursor_at!==s.receipt.timeline[s.cursor]||JSON.stringify(checkpoint.pins)!==JSON.stringify(s.pins))return;
  dockDownload('greenbull-acquisition-replay.json',replayCanonicalJSON({checkpoint,checkpoint_sha256}));
 }catch(e){if(acquiredReplayActive(gen,req))acquiredReplayStatus(e.message);}
};
$('acquiredReplayImport').onchange=async()=>{const file=$('acquiredReplayImport').files?.[0];if(!file)return;acquiredReplayReset();const gen=epoch,req=++acquiredReplayRequest;
 try{if(file.size<1||file.size>16384)throw Error('Acquisition checkpoint file exceeds bound');const raw=await file.text();if(!acquiredReplayActive(gen,req))return;
  const r=await api('/api/workspace/labs/replay/acquired/reopen',{file:raw});if(acquiredReplayActive(gen,req))await acquiredReplayInstall(r,null,gen,req);
 }catch(e){if(acquiredReplayActive(gen,req)){acquiredReplayClear();acquiredReplayStatus(linkedReplayError(e));}}
};
"""

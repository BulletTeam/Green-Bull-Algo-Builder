"""Dedicated immutable historical linked-panel view, not the latest workspace."""
HTML = """
<section id="linkedReplay" class="research-card" aria-labelledby="linkedReplayHeading">
<h3 id="linkedReplayHeading">Linked historical replay</h3>
<p>Open a saved Stock or Portfolio Lab project revision, choose 2–8 linked chart, table, timeline or retained research engine panels and bind each to an owned daily stored research report. Engine views recalculate bounded descriptive prefix metrics; they are not full latest-engine reports. Other tools are unsupported here. Stored observation dates are retrospective, not point-in-time or execution evidence.</p>
<div class="dock-controls"><button id="linkedReplayLoad" type="button">Load opened project revision</button><label>Saved linked group<select id="linkedReplayGroup"></select></label><button id="linkedReplayPrepare" type="button" disabled>Prepare linked replay</button></div>
<div id="linkedReplaySelection"></div>
<div class="dock-controls"><label>Reopen exported checkpoint<input id="linkedReplayImport" type="file" accept=".json,application/json"></label></div>
<p id="linkedReplayStatus" role="status"></p>
<div id="linkedReplayControls" hidden>
<div class="dock-controls"><button id="linkedReplayPrev" type="button">Previous date</button><button id="linkedReplayPlay" type="button">Play</button><button id="linkedReplayNext" type="button">Next date</button><label>Common observed date<input id="linkedReplaySeek" type="range" min="0" max="0" value="0"></label><button id="linkedReplayPin" type="button">Pin comparison</button><button id="linkedReplayExport" type="button">Export linked checkpoint</button></div>
<p id="linkedReplayDate" role="status"></p><div id="linkedReplayPanels"></div><h4>Saved comparison pins</h4><div id="linkedReplayPins"></div></div>
</section>
"""
CSS = """
#linkedReplay{min-width:0;overflow-wrap:anywhere}#linkedReplaySelection{display:grid;gap:6px}#linkedReplaySelection select{max-width:100%}#linkedReplayPanels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}#linkedReplayPanels .evidence-scroll,#linkedReplayPins .evidence-scroll{overflow:auto;max-height:20rem}#linkedReplayControls[hidden]{display:none}#linkedReplayPanels .gb-chart-toolbar{display:none}
@media(max-width:700px){#linkedReplayPanels{grid-template-columns:1fr}}
"""
JS = r"""
const LINKED_REPLAY_ENGINES=new Set(['trend_engine','participation_engine','cycle_engine','regime_engine','fundamental_engine','research_fusion']);
const LINKED_REPLAY_TOOLS=new Set(['chart','table','timeline',...LINKED_REPLAY_ENGINES]);
let linkedReplayState=null,linkedReplayProject=null,linkedReplayGroups=[],linkedReplaySelections=[],linkedReplayReportList=[],linkedReplayRequest=0,linkedReplayTimer=null,linkedReplayViews=[];
const linkedReplayHash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
const linkedReplayDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
const linkedReplayActive=(gen,req)=>gen===epoch&&req===linkedReplayRequest;
const linkedReplayStatus=s=>{$('linkedReplayStatus').textContent=s;};
const linkedReplayError=e=>e.message==='invalid_request'?'Invalid or unsupported replay selection/checkpoint, or frozen sources changed.':e.message==='not_found'?'Exact saved project or report is unavailable to this account.':e.message;
function linkedReplayPause(){
 if(linkedReplayTimer!==null)clearInterval(linkedReplayTimer);
 linkedReplayTimer=null;$('linkedReplayPlay').textContent='Play';
}
function linkedReplayClearOutput(){
 linkedReplayPause();for(const v of linkedReplayViews)v.chart?.dispose();linkedReplayViews=[];linkedReplayState=null;
 $('linkedReplayPanels').replaceChildren();$('linkedReplayPins').replaceChildren();$('linkedReplayControls').hidden=true;
 $('linkedReplayDate').textContent='';
}
function linkedReplayReset(){
 linkedReplayRequest++;linkedReplayClearOutput();linkedReplayProject=null;linkedReplayGroups=[];linkedReplaySelections=[];linkedReplayReportList=[];
 $('linkedReplaySelection').replaceChildren();$('linkedReplayGroup').replaceChildren();$('linkedReplayPrepare').disabled=true;
 $('linkedReplayImport').value='';linkedReplayStatus('Open a named project in the workspace, or import an exported checkpoint.');
}
function linkedReplaySelection(){
 linkedReplayRequest++;linkedReplayClearOutput();const host=$('linkedReplaySelection');host.replaceChildren();linkedReplaySelections=[];
 const selected=linkedReplayGroups[Number($('linkedReplayGroup').value)];$('linkedReplayPrepare').disabled=!selected;
 if(!selected)return;
 const members=new Set(selected.group.context.members.map(m=>m.exchange+':'+m.symbol));
 for(const panel of selected.lab.panels.filter(p=>p.group_id===selected.group.id&&LINKED_REPLAY_TOOLS.has(p.tool))){
  const label=node('label',panel.tool+' · '+panel.id.slice(0,8)+' · '),select=node('select','');select.setAttribute('aria-label','Saved daily report for '+panel.tool+' '+panel.id.slice(0,8));
  select.append(new Option('Not selected',''));
  for(const report of linkedReplayReportList.filter(r=>r.timeframe==='daily'&&members.has(r.exchange+':'+r.symbol)&&linkedReplayHash(r.digest)))
   select.append(new Option(report.exchange+':'+report.symbol+' · '+(report.as_of||'unknown')+' · '+report.digest.slice(0,12),report.report_id));
  select.onchange=()=>{linkedReplayRequest++;linkedReplayClearOutput();};
  label.append(select);host.append(label);linkedReplaySelections.push({panel,select});
 }
 if(linkedReplaySelections.length<2){$('linkedReplayPrepare').disabled=true;linkedReplayStatus('At least two supported panels are required in this saved linked group.');}
 else linkedReplayStatus('Choose a saved daily report for each selected panel.');
}
async function linkedReplayLoadProject(){
 linkedReplayReset();const project=dockProject;
 if(!project){linkedReplayStatus('Open a named project first. Unsaved workspace drafts are not a replay source.');return;}
 const gen=epoch,req=++linkedReplayRequest;
 try{
  const [p,r]=await Promise.all([api('/api/workspace/labs/projects/revision',{project_id:project.project_id,revision:project.revision}),api('/api/workspace/research/library')]);
  if(!linkedReplayActive(gen,req))return;
  if(p.project_id!==project.project_id||p.revision!==project.revision||!linkedReplayHash(p.evidence_sha256)||!Array.isArray(p.layout?.labs)||r.private!==true||!Array.isArray(r.items))throw Error('Invalid saved replay source');
  linkedReplayProject=p;linkedReplayReportList=r.items;
  for(const lab of p.layout.labs.filter(l=>['stock','portfolio'].includes(l.kind)))for(const group of (lab.groups||[]))
   if(lab.panels.filter(x=>x.group_id===group.id&&LINKED_REPLAY_TOOLS.has(x.tool)).length>=2)linkedReplayGroups.push({lab,group});
  $('linkedReplayGroup').replaceChildren(...linkedReplayGroups.map(({lab,group},i)=>new Option(lab.name+' · '+group.name,String(i))));
  if(!linkedReplayGroups.length){linkedReplayStatus('No saved stock/portfolio group with two supported panels.');return;}
  linkedReplaySelection();
 }catch(e){if(linkedReplayActive(gen,req))linkedReplayStatus(linkedReplayError(e));}
}
async function linkedReplayDigest(c){
 if(!globalThis.crypto?.subtle)throw Error('Secure context required to verify replay checkpoint.');
 const bytes=new TextEncoder().encode(replayCanonicalJSON(c)),digest=await crypto.subtle.digest('SHA-256',bytes);
 return [...new Uint8Array(digest)].map(v=>v.toString(16).padStart(2,'0')).join('');
}
function linkedReplayValidate(r,spec){
 const c=r?.checkpoint,t=r?.timeline,p=r?.panels,counts=r?.prefix_counts;
 if(!c||c.version!==1||c.format!=='greenbull-linked-historical-replay-v1'||c.mode!=='retrospective_observed_dates'||
    !linkedReplayHash(r.checkpoint_sha256)||!linkedReplayHash(c.project_sha256)||!linkedReplayHash(c.project_layout_sha256)||!linkedReplayHash(c.group_context_sha256)||
    !['point_in_time_verified','live','execution_eligible'].every(k=>c[k]===false&&r[k]===false)||
    !Array.isArray(p)||p.length<2||p.length>8||!Array.isArray(c.panels)||c.panels.length!==p.length||
    !Array.isArray(t)||!t.length||t.length>960||t.some((d,i)=>!linkedReplayDay(d)||i>0&&d<=t[i-1])||
    !Array.isArray(counts)||counts.length!==t.length||!t.includes(c.cursor_day)||!Array.isArray(c.pins)||c.pins.length>12||
    c.pins.some(d=>!t.includes(d))||new Set(c.pins).size!==c.pins.length)throw Error('Invalid linked replay receipt');
 if(spec&&(!['project_id','project_revision','project_sha256','lab_id','group_id'].every(k=>c[k]===spec[k])||
  spec.panels.length!==p.length||spec.panels.some(a=>!c.panels.some(b=>['panel_id','report_id','report_sha256'].every(k=>a[k]===b[k])))))throw Error('Linked replay scope changed');
 for(let i=0;i<p.length;i++){
  const x=p[i],ref=c.panels[i];
  if(!LINKED_REPLAY_TOOLS.has(x.tool)||!linkedReplayHash(x.panel_layout_sha256)||!linkedReplayHash(x.report_sha256)||
     Object.keys(ref).some(k=>replayCanonicalJSON(ref[k])!==replayCanonicalJSON(x[k]))||
     !Array.isArray(x.rows)||!x.rows.length||x.rows.length>120||x.rows.some((b,j)=>!linkedReplayDay(b.day)||j>0&&b.day<=x.rows[j-1].day||!t.includes(b.day))||
     x.rows.at(-1).day!==x.report_as_of)throw Error('Invalid linked observation panel');
  if(LINKED_REPLAY_ENGINES.has(x.tool)){
   if(!linkedReplayHash(x.engine_frames_sha256)||!Array.isArray(x.engine_frames)||x.engine_frames.length!==x.rows.length||
     x.engine_frames.some((f,j)=>f.day!==x.rows[j].day||f.observations!==j+1||f.point_in_time_verified!==false||
       !linkedReplayHash(f.source_prefix_sha256)||!f.summary||Array.isArray(f.summary)||!Array.isArray(f.tables)||
       f.tables.some(t=>typeof t.name!=='string'||!Array.isArray(t.columns)||!Array.isArray(t.rows)||t.rows.some(row=>!Array.isArray(row)||row.length!==t.columns.length))))
    throw Error('Invalid linked research prefix frames');
  }else if(x.engine_frames!==undefined||x.engine_frames_sha256!==undefined)throw Error('Unexpected research prefix frames');
 }
 if(new Set(p.map(x=>x.panel_id)).size!==p.length||counts.some((row,i)=>!Array.isArray(row)||row.length!==p.length||row.some((n,j)=>n!==p[j].rows.filter(x=>x.day<=t[i]).length)))throw Error('Invalid common replay clock');
 return c;
}
async function linkedReplayInstall(r,spec,gen,req){
 const c=linkedReplayValidate(r,spec);
 if(await linkedReplayDigest(c)!==r.checkpoint_sha256)throw Error('Linked replay checkpoint hash mismatch');
 for(const p of r.panels)if(LINKED_REPLAY_ENGINES.has(p.tool)&&await linkedReplayDigest(p.engine_frames)!==p.engine_frames_sha256)throw Error('Linked engine prefix digest mismatch');
 if(!linkedReplayActive(gen,req))return;
 linkedReplayClearOutput();linkedReplayState={receipt:r,cursor:r.timeline.indexOf(c.cursor_day),pins:[...c.pins]};
 for(const p of r.panels){
  const frame=node('article','');frame.className='dock-panel'+(p.layout.wide?' dock-wide':'')+(p.layout.height?' dock-size-'+p.layout.height:'');frame.append(node('h4',p.tool+' · '+p.exchange+':'+p.symbol),node('p','Exact saved report '+p.report_id+' · '+p.report_sha256+' · '+p.source+' · through '+p.report_as_of));
  const info=node('p',''),content=node('div','');frame.append(info,content);$('linkedReplayPanels').append(frame);
  const chart=p.tool==='chart'?new DeskCandleChart(content):null;linkedReplayViews.push({info,content,chart});
 }
 $('linkedReplayControls').hidden=false;linkedReplayStatus(r.project_name+' · revision '+c.project_revision+' · '+r.lab_name+' / '+r.group_name+' · immutable owned sources; no latest market substitution.');
 linkedReplayRender();
}
async function linkedReplayPrepare(){
 const p=linkedReplayProject,group=linkedReplayGroups[Number($('linkedReplayGroup').value)];if(!p||!group)return;
 linkedReplayClearOutput();const gen=epoch,req=++linkedReplayRequest;
 const panels=linkedReplaySelections.filter(x=>x.select.value).map(({panel,select})=>{
  const report=linkedReplayReportList.find(r=>r.report_id===select.value);return {panel_id:panel.id,report_id:report.report_id,report_sha256:report.digest};
 });
 if(panels.length<2||panels.length>8){linkedReplayStatus('Choose two to eight panels.');return;}
 const spec={project_id:p.project_id,project_revision:p.revision,project_sha256:p.evidence_sha256,lab_id:group.lab.id,group_id:group.group.id,panels};
 try{const r=await api('/api/workspace/labs/replay/prepare',spec);if(linkedReplayActive(gen,req))await linkedReplayInstall(r,spec,gen,req);}
 catch(e){if(linkedReplayActive(gen,req)){linkedReplayClearOutput();linkedReplayStatus(linkedReplayError(e));}}
}
function linkedReplayRender(){
 const s=linkedReplayState;if(!s)return;const r=s.receipt,i=s.cursor,d=r.timeline[i],counts=r.prefix_counts[i];
 const seek=$('linkedReplaySeek');seek.max=r.timeline.length-1;seek.value=i;seek.setAttribute('aria-valuetext',d);
 $('linkedReplayDate').textContent='Common observed date '+d+' · '+(i+1)+' / '+r.timeline.length;
 $('linkedReplayPrev').disabled=i===0;$('linkedReplayNext').disabled=i===r.timeline.length-1;$('linkedReplayPlay').disabled=i===r.timeline.length-1;
 $('linkedReplayPin').disabled=s.pins.includes(d)||s.pins.length>=12;
 for(const [j,p] of r.panels.entries()){
  const v=linkedReplayViews[j],rows=p.rows.slice(0,counts[j]),last=rows.at(-1);
  v.info.textContent=last?rows.length+' observations · last stored '+last.day+' · close '+last.close:'No stored observation at or before common date';
  if(v.chart){if(last)v.chart.updateStored({exchange:p.exchange,symbol:p.symbol,instrument:p.instrument,bars:rows,live:false,execution_eligible:false},'daily');else v.chart.clearData();}
  else{v.content.replaceChildren();if(p.tool==='table')labTable(v.content,['Observed day','Open','High','Low','Close','Volume','Acquired'],rows.map(b=>[b.day,b.open,b.high,b.low,b.close,b.volume,b.fetched_at]));
   else if(LINKED_REPLAY_ENGINES.has(p.tool)){
    const frame=counts[j]?p.engine_frames[counts[j]-1]:null;
    if(frame){v.content.append(node('p','Retained prefix · '+frame.source_prefix_sha256));
     labTable(v.content,['Metric','Observed value'],Object.entries(frame.summary));
     for(const table of frame.tables){v.content.append(node('h5',table.name));labTable(v.content,table.columns,table.rows);}
    }else v.content.append(node('p','No eligible retained prefix'));
   }else labTable(v.content,['Observed day','Acquisition evidence','Close'],rows.map(b=>[b.day,b.fetched_at,b.close]));}
 }
 const box=$('linkedReplayPins');box.replaceChildren();
 labTable(box,['Common date',...r.panels.map(p=>p.exchange+':'+p.symbol+' '+p.tool)],s.pins.map(pin=>[pin,...r.panels.map((p,j)=>{if(pin>d)return 'Later than cursor; hidden';const n=r.prefix_counts[r.timeline.indexOf(pin)][j],b=n&&p.rows[n-1];if(!b)return 'No stored observation';if(LINKED_REPLAY_ENGINES.has(p.tool)){const f=p.engine_frames[n-1];return f.day+' · '+Object.entries(f.summary).slice(0,3).map(([k,v])=>k+': '+(v??'Unavailable')).join(' · ');}return b.day+' · close '+b.close;})]));
 for(const d of s.pins)box.append(dockButton('Remove pin '+d,()=>{if(linkedReplayState===s){s.pins=s.pins.filter(x=>x!==d);linkedReplayRender();}}));
}
function linkedReplayStep(n){const s=linkedReplayState;if(!s)return;s.cursor=Math.min(s.receipt.timeline.length-1,Math.max(0,s.cursor+n));if(s.cursor===s.receipt.timeline.length-1)linkedReplayPause();linkedReplayRender();}
$('linkedReplayLoad').onclick=linkedReplayLoadProject;$('linkedReplayGroup').onchange=linkedReplaySelection;$('linkedReplayPrepare').onclick=linkedReplayPrepare;
$('linkedReplayPrev').onclick=()=>{linkedReplayPause();linkedReplayStep(-1);};$('linkedReplayNext').onclick=()=>{linkedReplayPause();linkedReplayStep(1);};
$('linkedReplaySeek').oninput=()=>{linkedReplayPause();if(linkedReplayState){linkedReplayState.cursor=Number($('linkedReplaySeek').value);linkedReplayRender();}};
$('linkedReplayPlay').onclick=()=>{if(linkedReplayTimer!==null){linkedReplayPause();return;}if(!linkedReplayState)return;$('linkedReplayPlay').textContent='Pause';linkedReplayTimer=setInterval(()=>linkedReplayStep(1),700);};
$('linkedReplayPin').onclick=()=>{linkedReplayPause();const s=linkedReplayState;if(!s)return;const d=s.receipt.timeline[s.cursor];if(!s.pins.includes(d)&&s.pins.length<12){s.pins.push(d);linkedReplayRender();}};
$('linkedReplayExport').onclick=async()=>{
 linkedReplayPause();const s=linkedReplayState;if(!s)return;const gen=epoch,req=linkedReplayRequest;
 try{const checkpoint={...s.receipt.checkpoint,cursor_day:s.receipt.timeline[s.cursor],pins:[...s.pins]},checkpoint_sha256=await linkedReplayDigest(checkpoint);
  if(!linkedReplayActive(gen,req)||linkedReplayState!==s)return;
  const url=URL.createObjectURL(new Blob([replayCanonicalJSON({checkpoint,checkpoint_sha256})],{type:'application/json'})),a=node('a','');a.href=url;a.download='greenbull-linked-replay-'+checkpoint.cursor_day+'.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }catch(e){if(linkedReplayActive(gen,req))linkedReplayStatus(linkedReplayError(e));}
};
$('linkedReplayImport').onchange=async()=>{
 const file=$('linkedReplayImport').files?.[0];if(!file)return;linkedReplayReset();const gen=epoch,req=++linkedReplayRequest;
 try{if(file.size<1||file.size>16384)throw Error('Linked checkpoint file exceeds bound');const raw=await file.text();if(!linkedReplayActive(gen,req))return;
  const r=await api('/api/workspace/labs/replay/reopen',{file:raw});if(linkedReplayActive(gen,req))await linkedReplayInstall(r,null,gen,req);
 }catch(e){if(linkedReplayActive(gen,req)){linkedReplayClearOutput();linkedReplayStatus(linkedReplayError(e));}}
};
"""

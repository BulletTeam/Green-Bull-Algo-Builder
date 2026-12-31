"""Read two exact owner-stored daily datasets, never the current market."""
from .lab_correlation_sheet import JS as CORRELATION_SHEET_JS
JS=r"""
function dockPinnedDatasetCorrelation(host,l){
 const box=node('section',''),out=node('div',''),status=node('p',''),left=node('select',''),right=node('select','');
 status.setAttribute('role','status');left.setAttribute('aria-label','Left saved daily snapshot');right.setAttribute('aria-label','Right saved daily snapshot');
 const [firstLabel,first]=dockField('Matched return range start','date',''),[lastLabel,last]=dockField('Matched return range end','date','');
 let revision=0,items=new Map();
 const invalidate=()=>{revision++;out.replaceChildren();status.textContent='Selection changed; compare again.';};
 left.onchange=right.onchange=first.oninput=last.oninput=invalidate;
 const load=dockButton('Load exact correlation snapshots',async()=>{
  invalidate();const gen=epoch,req=revision;
  try{const r=await api('/api/workspace/research/library');if(gen!==epoch||req!==revision||!box.isConnected)return;
   if(r.private!==true||!Array.isArray(r.items))throw Error('Invalid private snapshot list');
   items=new Map(r.items.filter(x=>x.timeframe==='daily'&&/^[a-f0-9]{64}$/.test(x.digest||'')&&l.members.some(m=>m.exchange===x.exchange&&m.symbol===x.symbol)).map(x=>[x.report_id,x]));
   for(const s of [left,right])s.replaceChildren(new Option('Choose saved daily snapshot',''),...[...items.values()].map(x=>new Option(x.exchange+':'+x.symbol+' · '+x.as_of+' · '+x.digest.slice(0,12),x.report_id)));
   status.textContent=items.size+' authorized daily snapshots in selected Lab.';
  }catch(e){if(gen===epoch&&req===revision&&box.isConnected)status.textContent=e.message;}
 });
 const run=dockButton('Compare exact pinned returns',async()=>{
  const a=items.get(left.value),b=items.get(right.value);invalidate();const gen=epoch,req=revision;
  const alive=()=>gen===epoch&&req===revision&&box.isConnected;
  if(!a||!b||a.exchange===b.exchange&&a.symbol===b.symbol||!first.value||!last.value||first.value>last.value){status.textContent='Select distinct saved instruments and ordered dates.';return;}
  const ref=x=>({report_id:x.report_id,report_sha256:x.digest,exchange:x.exchange,symbol:x.symbol});
  const scope={left:ref(a),right:ref(b),start:first.value,end:last.value};status.textContent='Matching exact retained observation endpoints…';
  try{
   const r=await api('/api/workspace/labs/dataset/correlation',scope);if(!alive())return;
   if(r.version!=='pinned_daily_relationship_v1'||r.live!==false||r.execution_eligible!==false||r.point_in_time_verified!==false||
      replayCanonicalJSON(r.scope)!==replayCanonicalJSON(scope)||!Array.isArray(r.result?.observations)||!/^[a-f0-9]{64}$/.test(r.evidence_sha256||''))
    throw Error('Invalid pinned relationship scope');
   const data={...r};delete data.evidence_sha256;
   const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(data))))].map(x=>x.toString(16).padStart(2,'0')).join('');
   if(!alive())return;if(digest!==r.evidence_sha256)throw Error('Pinned relationship digest mismatch');
   const x=r.result;status.textContent=x.pairs+' exact matched intervals · correlation '+(x.correlation??'Unavailable (insufficient or constant pairs)');
   out.append(node('p',x.method),node('p','Selected source hashes '+r.left.report_sha256+' / '+r.right.report_sha256));
   labTable(out,['Instrument','Selected observations','Stored return intervals','Source window SHA-256'],
    [[a.symbol,r.left.observations,x.left_returns,r.left.selected_rows_sha256],[b.symbol,r.right.observations,x.right_returns,r.right.selected_rows_sha256]]);
   dockNumericChart(out,x.observations.map(o=>({...o,minute:Date.parse(o.end)/86400000,day:o.end})),[[a.symbol+' return %',o=>o.left_pct],[b.symbol+' return %',o=>o.right_pct]],'Exact matched observed return intervals');
   labTable(out,['Interval from','Interval through',a.symbol+' return %',b.symbol+' return %','Left exact endpoints','Right exact endpoints'],
    x.observations.map(o=>[o.start,o.end,o.left_pct,o.right_pct,o.left_endpoints.map(p=>p.day+' '+p.source_row_sha256).join(' | '),o.right_endpoints.map(p=>p.day+' '+p.source_row_sha256).join(' | ')]));
   labTable(out,['Observation lag','Pairs','Correlation'],x.lags.map(o=>[o.lag,o.pairs,o.correlation]));
   out.append(dockButton('Export exact pinned correlation',()=>{if(alive())dockDownload('greenbull-pinned-correlation.json',replayCanonicalJSON(r));}));
   dockCorrelationSheetTransfer(out,l,r,alive);
  }catch(e){if(alive())status.textContent=e.message;}
 });
 box.append(node('h4','Pinned two-dataset relationships'),node('p','Compare exact saved reports from this selected Lab. No latest market lookup, forward fill, extrapolated sessions or causal claim.'),load,left,right,firstLabel,lastLabel,run,status,out);host.append(box);
}
"""

JS+=CORRELATION_SHEET_JS

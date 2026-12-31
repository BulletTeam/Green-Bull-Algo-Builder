"""Explicit owner saved scan source adapter; no duplicated evaluator."""
JS=r"""
function dockSavedScan(host,p){
 const status=node('p',''),details=node('p',''),out=node('div','');status.setAttribute('role','status');
 const select=node('select','');select.setAttribute('aria-label','Docked saved scan revision');select.append(new Option('Load my saved scans',''));
 let refs=new Map(),selected=null,page=null,revision=0,busy=false;
 const digest=async x=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(x))))].map(v=>v.toString(16).padStart(2,'0')).join('');
 const hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
 const id=x=>typeof x==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(x);
 const [filterLabel,filter]=dockChoice('Docked scan result state',[['all','All states'],['match','Matches'],['no_match','No match'],['unknown','Unknown']],'all');
 const active=(gen,req)=>gen===epoch&&req===revision&&host.isConnected;
 function invalidate(){revision++;busy=false;page=null;out.replaceChildren();next.disabled=true;run.disabled=!selected;}
 function renderRef(){details.textContent=p.saved_scan_ref?'Pinned saved scan '+p.saved_scan_ref.scan_id+' · SHA-256 '+p.saved_scan_ref.digest:'No pinned saved scan selected. No automatic run.';}
 function render(){
  out.replaceChildren();if(!page)return;
  const r=page,shown=r.items.filter(x=>filter.value==='all'||filter.value===x.state);
  out.append(node('p','Page: '+r.scanned+' scanned · '+r.counts.match+' matches · '+r.counts.no_match+' no match · '+r.counts.unknown+' unknown · cutoff '+r.as_of_cutoff_exclusive+' exclusive · '+r.timeframe),
    node('p','Criteria SHA-256 '+r.criteria_sha256+' · Page SHA-256 '+r.evidence_sha256+' · '+r.source+' · Separate page snapshot, not historical catalog or whole-market certification.'));
  if(r.missing_catalog_symbols?.length)out.append(node('p','Unknown catalog symbols: '+r.missing_catalog_symbols.join(', ')));
  labTable(out,['Instrument','State','Observed day','Stored close','Volume','Source acquired','Observation input SHA-256'],shown.map(x=>[x.exchange+':'+x.symbol,x.state,x.day,x.close,x.volume,x.fetched_at,x.observation_sha256]));
  for(const x of shown){const detail=node('details','');detail.append(node('summary','Conditions · '+x.exchange+':'+x.symbol+' · '+x.state));
   labTable(detail,['Path','Left value','Operator','Right value','Prior left','Prior right','Result'],x.conditions.map(v=>[v.path.join('.'),v.left,v.op,v.right,v.previous_left,v.previous_right,v.disabled?'Disabled':v.matched===null?'Unknown':v.matched?'Match':'No match']));
   // Reverse-search receipts carry the exact candidate window, including an
   // incomplete window for unknown matches. Expose it rather than implying a
   // numeric distance or a verified exchange session from the overall state.
   const windows=x.conditions.flatMap(v=>Array.isArray(v.pattern_windows)?v.pattern_windows.filter(w=>w&&Array.isArray(w.path)&&
    w.method==='minmax_mean_absolute_distance_v1'&&Number.isSafeInteger(w.requested_observations)&&w.requested_observations>=4&&w.requested_observations<=60&&
    Number.isSafeInteger(w.available_observations)&&w.available_observations>=0&&w.available_observations<=w.requested_observations&&
    hash(w.candidate_sha256)&&w.session_coverage_verified===false).map(w=>[v.path.join('.'),w.path.join('.'),w.method,w.requested_observations,w.available_observations,w.first_day,w.last_day,w.candidate_sha256,'Unverified']):[]);
   if(windows.length){
    detail.append(node('p','Exact retained observation windows; equal observation counts are not verified exchange-session coverage or a prediction.'));
    labTable(detail,['Condition','Operand','Distance method','Query points','Available observations','First observed','Last observed','Candidate input SHA-256','Session coverage'],windows);
   }
   out.append(detail);}
 }
 async function choose(item,gen,req,remember){
  if(!item||await digest({name:item.name,criteria:item.criteria})!==item.digest)throw Error('Saved scan revision digest mismatch');
  const criteriaHash=await digest(item.criteria);
  if(!active(gen,req))return;
  selected={...item,criteriaHash};
  if(remember){p.saved_scan_ref={scan_id:item.scan_id,digest:item.digest};dockTouch();}
  renderRef();run.disabled=false;status.textContent=item.criteria.exchange+' · '+(item.criteria.timeframe||'daily')+' · '+(item.criteria.as_of||'Latest stored as explicitly saved')+(item.criteria.symbols?.length?' · '+item.criteria.symbols.join(', '):' · Catalog scope')+' · Explicitly select Run to scan.';
 }
 const load=dockButton('Load my saved scan revisions',async()=>{
  selected=null;invalidate();const gen=epoch,req=++revision;load.disabled=true;status.textContent='Reading authorized active revisions…';
  try{
   const r=await api('/api/workspace/scans/library');if(!active(gen,req))return;
   if(!Array.isArray(r.items)||r.items.length>100||r.items.some(x=>!id(x.scan_id)||!hash(x.digest)||typeof x.name!=='string'||!x.criteria||!['NSE','BSE'].includes(x.criteria.exchange))||new Set(r.items.map(x=>x.scan_id)).size!==r.items.length)throw Error('Invalid saved scan library');
   refs=new Map(r.items.map(x=>[x.scan_id,x]));select.replaceChildren(new Option('Choose saved scan revision',''));
   for(const x of r.items)select.append(new Option(x.name+' · '+x.criteria.exchange+' · '+(x.criteria.as_of||'Latest stored')+' · '+x.digest.slice(0,12),x.scan_id));
   const pinned=refs.get(p.saved_scan_ref?.scan_id);
   if(p.saved_scan_ref&&(!pinned||pinned.digest!==p.saved_scan_ref.digest)){status.textContent='Pinned scan revision unavailable or archived; explicitly choose another. No fallback.';return;}
   if(pinned){select.value=pinned.scan_id;await choose(pinned,gen,req,false);}
   else status.textContent='Choose an exact saved scan revision.';
  }catch(e){if(active(gen,req))status.textContent=e.message;}
  finally{if(host.isConnected)load.disabled=false;}
 });
 select.onchange=async()=>{
  selected=null;invalidate();const gen=epoch,req=++revision;run.disabled=true;
  try{const item=refs.get(select.value);if(!item){status.textContent='Choose an exact saved scan revision.';return;}await choose(item,gen,req,true);}
  catch(e){if(active(gen,req))status.textContent=e.message;}
 };
 async function scan(after){
  const s=selected;if(!s||busy||!host.isConnected||p.saved_scan_ref?.scan_id!==s.scan_id||p.saved_scan_ref.digest!==s.digest)return;
  const gen=epoch,req=++revision;busy=true;run.disabled=next.disabled=true;page=null;out.replaceChildren();status.textContent='Scanning one exact saved revision catalog page…';
  try{
   const r=await api('/api/workspace/scans/run',{scan_id:s.scan_id,criteria:null,after});if(!active(gen,req))return;
   if(selected!==s||p.saved_scan_ref?.scan_id!==s.scan_id||p.saved_scan_ref.digest!==s.digest||r.live!==false||r.execution_eligible!==false||
      r.criteria_sha256!==s.criteriaHash||replayCanonicalJSON(r.criteria)!==replayCanonicalJSON(s.criteria)||!hash(r.evidence_sha256)||
      !Array.isArray(r.items)||r.items.length>50||r.scanned!==r.items.length||!r.counts||!['match','no_match','unknown'].every(k=>Number.isSafeInteger(r.counts[k])&&r.counts[k]===r.items.filter(x=>x.state===k).length)||
      r.items.some(x=>!id(x.instrument_id)||!hash(x.observation_sha256)||!Array.isArray(x.conditions)||!['match','no_match','unknown'].includes(x.state))||
      !(r.next===null||id(r.next)))throw Error('Saved scan page criteria or evidence scope mismatch');
   const {evidence_sha256,...payload}=r;if(await digest(payload)!==evidence_sha256)throw Error('Saved scan page digest mismatch');
   if(!active(gen,req))return;
   page=r;status.textContent='Exact saved scan page verified. No trading action.';render();next.disabled=r.next===null;
  }catch(e){if(active(gen,req))status.textContent=e.message;}
  finally{if(active(gen,req)){busy=false;run.disabled=false;}}
 }
 const run=dockButton('Run pinned saved scan',()=>scan(null)),next=dockButton('Next pinned scan page',()=>page?.next?scan(page.next):undefined);run.disabled=next.disabled=true;
 const clear=dockButton('Clear pinned scan selection',()=>{selected=null;select.value='';delete p.saved_scan_ref;dockTouch();invalidate();renderRef();status.textContent='Selection cleared.';});
 filter.onchange=render;renderRef();
 host.append(node('p','Read-only exact saved scan, independent of Lab members. New or edited rules, drawn/uploaded patterns and historical scans use the existing Advanced Screener.'),load,select,clear,details,run,next,filterLabel,status,out);
}
"""

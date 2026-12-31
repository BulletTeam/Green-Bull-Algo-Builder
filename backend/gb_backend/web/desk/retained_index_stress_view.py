"""Explicit owner diagnostic UI; no automatic refresh or execution."""
HTML="""<details id="quantRetainedStress" class="card" hidden><summary>Chart and retained index stress</summary>
<p>Existing authorized chart observations and stored Upstox Nifty 50 / Nifty Bank minutes only. No new subscription or protection action.</p>
<button id="quantRetainedStressRead" type="button">Review retained stress evidence</button>
<p id="quantRetainedStressStatus" role="status"></p></details>"""

JS=r"""
function retainedRangeText(x){
 const rr=x.realized_range;
 if(rr===undefined)return 'realized range unavailable';
 if(!rr||rr.execution_eligible!==false||rr.policy!=='diagnostic_only'||
    rr.basis!=='same_reviewed_closed_minute_true_range_pct'||rr.baseline_minutes!==15||rr.threshold_ratio!=='3')
  throw Error('Unexpected realized range scope');
 if(rr.state==='unavailable'){
  const reasons={retained_session_unavailable:'retained session unavailable',incomplete_retained_session:'incomplete retained session',
   insufficient_same_session_minutes:'insufficient same-session minutes',zero_prior_range_baseline:'zero prior range baseline',
   invalid_contiguous_range_evidence:'invalid contiguous range evidence'};
  if(!Object.hasOwn(reasons,rr.reason))throw Error('Unexpected realized range state');
  return 'realized range unavailable: '+reasons[rr.reason];
 }
 if(!['elevated','below_threshold'].includes(rr.state)||
    ![rr.current_range_pct,rr.median_prior_range_pct,rr.range_ratio].every(v=>typeof v==='string'&&/^\d{1,48}\.\d{6}$/.test(v))||
    rr.last_closed_minute_start_ms!==x.last_closed_minute_start_ms)
  throw Error('Unexpected realized range evidence');
 return 'realized range '+rr.state.replaceAll('_',' ')+' '+rr.range_ratio+'x (current '+rr.current_range_pct+
   '% vs median prior 15 minutes '+rr.median_prior_range_pct+'%; 3x threshold, rounded)';
}

function observedBasketBreadthText(x){
 if(!x||!Number.isSafeInteger(x.expected)||!Number.isSafeInteger(x.observed)||
    x.expected<0||x.observed<0||x.observed>x.expected)
  throw Error('Unexpected observed basket breadth');
 if(x.state==='unavailable')
  return 'Observed chart basket breadth unavailable ('+x.observed+'/'+x.expected+')'+
    (x.reason==='misaligned_current_minute_buckets'?' · current minute buckets differ':'');
 if(x.state!=='observed_universe_only'||x.expected<3||x.observed!==x.expected||
    x.basis!=='same_observed_current_minute_close_vs_open'||
    !Number.isSafeInteger(x.bucket_start_ms)||x.bucket_start_ms%60000!==0||
    ![x.rising,x.falling,x.flat].every(n=>Number.isSafeInteger(n)&&n>=0)||
    x.rising+x.falling+x.flat!==x.observed)
  throw Error('Unexpected observed basket breadth scope');
 return 'Observed chart basket breadth '+x.rising+' rising / '+x.falling+' falling / '+x.flat+
  ' flat ('+x.observed+'/'+x.expected+'); same current minute close vs open, '+new Date(x.bucket_start_ms).toISOString()+
  ' UTC · observation only, not exchange-wide breadth';
}

function retainedIndexStressText(r){
 if(r?.live_orders_enabled!==false||r.execution_eligible!==false||r.market_coverage_verified!==false||
    r.retained_index_sources?.live!==false||r.retained_index_sources.read_snapshots_atomic!==false)
  throw Error('Unexpected diagnostic evidence scope');
 const readings=[...(r.instruments||[]),...(r.derivatives||[])].map(x=>x.key+' '+x.state+('return_pct' in x?' '+x.return_pct+'%':''));
 const lanes=[...(r.benchmarks||[]),...(r.sectors||[])];
 if(lanes.length!==2||lanes[0].key!=='N50'||lanes[1].key!=='BN')throw Error('Unexpected retained index scope');
 const texts=lanes.map((x,i)=>{
  if(x.source!=='stored_upstox_provider_final'||x.source_key!==(i===0?'NSE_INDEX|Nifty 50':'NSE_INDEX|Nifty Bank')||
     x.scope!==(i===0?'benchmark':'sector')||x.live!==false||x.execution_eligible!==false||x.live_orders_enabled!==false||
     !['normal','warning','critical','unavailable'].includes(x.state))
   throw Error('Unexpected retained index lane');
  const title=i===0?'Nifty 50 benchmark':'Nifty Bank banking sector';
  return title+' '+x.state+('return_pct' in x?' '+x.return_pct+'%':' · '+(x.reason||'unavailable'))+
    ' · stored closed minutes '+(x.observed_closed_minutes??0)+'/'+(x.expected_closed_minutes??'?')+
    ' · '+(x.closed_age_seconds===undefined?'freshness unavailable':x.closed_age_seconds+'s since close')+
    ' · '+retainedRangeText(x);
 });
 return 'Owner chart observations: '+(readings.join(' · ')||'unavailable')+
    ' · Retained Upstox indices (not live): '+texts.join(' · ')+
    ' · '+observedBasketBreadthText(r.breadth)+
    ' · '+Object.entries(r.coverage||{}).map(([k,v])=>k+' '+v).join(' · ')+
    ' · Banking sector only. Independent stored read snapshots, not market-wide breadth or account risk. Diagnostic only.';
}
function quantRetainedStressController(session){
 const box=document.getElementById('quantRetainedStress'),button=document.getElementById('quantRetainedStressRead'),status=document.getElementById('quantRetainedStressStatus');
 let revision=0,active=false;
 function show(page){
  const enabled=page==='mchart'&&session.isOwner();
  if(enabled===active)return;
  active=enabled;revision++;box.open=false;box.hidden=!enabled;button.disabled=false;status.textContent='';
 }
 button.onclick=async()=>{
  if(!active||!session.isOwner())return;
  const attempt=++revision,account=session.account(),current=()=>active&&revision===attempt&&session.isOwner()&&session.account()===account;
  button.disabled=true;status.textContent='Reading retained stress evidence…';
  try{const result=await session.request('/api/workspace/charts/stress-bundle',{});if(current())status.textContent=retainedIndexStressText(result);}
  catch(e){if(current())status.textContent='Diagnostic unavailable: '+e.message;}
  finally{if(current())button.disabled=false;}
 };
 return {show};
}
"""

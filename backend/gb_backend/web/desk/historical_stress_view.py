"""Shared Desk/Quant read-only archive stress form and safe rendering."""
def html(prefix):
    return f"""<div class="card" role="region" aria-label="Historical price stress replay">
<h3>Historical price stress replay</h3>
<p>One completed IST date and one exact stored index/source. No provider request, current alert or protection action.</p>
<form id="{prefix}Form">
<label>Index <select name="instrument"><option value="N50">Nifty 50</option><option value="BN">Bank Nifty</option><option value="SEN">Sensex</option><option value="FIN">Fin Nifty</option></select></label>
<label>Archive <select name="source"><option value="legacy_gb_spot">Legacy GB stored spot</option><option value="upstox_spot">Stored Upstox spot</option></select></label>
<label>Completed date (IST) <input name="day" type="date" required min="2000-01-01"></label>
<button type="submit">Replay archived stress</button>
</form><p id="{prefix}Status" role="status"></p><div id="{prefix}Result"></div></div>"""


JS=r"""
function historicalThresholdEpisodes(r){
 const e=r?.threshold_episodes;
 const unavailable=()=>({state:'unavailable',summary:'Observed threshold-bucket episodes unavailable.',rows:[]});
 if(!e||e.scope!=='contiguous_primary_threshold_buckets_not_market_events'||
    e.independently_labelled_market_events!==false||e.actual_detection_latency_measured!==false||
    e.live!==false||e.execution_eligible!==false)return unavailable();
 if(e.state==='unavailable')return unavailable();
 const partial=e.state==='observed_partial_grid';
 if((!partial&&e.state!=='observed_complete_grid')||r.expected_minutes!==375||
    (partial?(r.state!=='stored_with_gaps'||!Number.isSafeInteger(r.missing_minutes)||r.missing_minutes<=0):
             (r.state!=='stored_complete_grid'||r.missing_minutes!==0||r.coverage_verified!==true))||
    !Number.isSafeInteger(e.episode_count)||e.episode_count<0||e.episode_count>375||
    !Number.isSafeInteger(e.threshold_bucket_count)||e.threshold_bucket_count<e.episode_count||
    e.threshold_bucket_count>375||e.threshold_bucket_count!==r.event_count||
    e.truncated!==(e.episode_count>50)||!Array.isArray(e.episodes)||
    e.episodes.length!==Math.min(e.episode_count,50))return unavailable();
 const start=Date.parse(r.day+'T09:15:00+05:30'),end=start+375*60000;
 if(!Number.isSafeInteger(start))return unavailable();
 const closure=['below_threshold','missing_bucket','invalid_bucket','direction_changed','noncontiguous_bucket','session_end'];
 // Cross-check the existing bounded tail of primary events where it
 // overlaps this episode summary. Do not invent omitted older buckets.
 if(!Array.isArray(r.events)||r.events.length!==Math.min(r.event_count,50))return unavailable();
 const tail=new Map();let priorEvent=-1;
 for(const v of r.events){
  if(!v||!Number.isSafeInteger(v.last_ms)||v.last_ms%60000!==0||v.last_ms<start||v.last_ms>=end||
     v.last_ms<=priorEvent||!['up','down'].includes(v.direction)||!['warning','critical'].includes(v.state)||
     typeof v.return_pct!=='string'||! /^-?\d{1,48}\.\d{4}$/.test(v.return_pct)||![1,5].includes(v.minutes))
   return unavailable();
  tail.set(v.last_ms,v);priorEvent=v.last_ms;
 }
 const firstVisible=r.events.length?r.events[0].last_ms:null;
 let last=-1,shown=0;const rows=[];
 const stamp=t=>new Date(t).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'});
 for(const x of e.episodes){
  if(!x||!['up','down'].includes(x.direction)||!closure.includes(x.closed_by)||
     ![x.start_ms,x.end_ms,x.peak_bucket_ms].every(t=>Number.isSafeInteger(t)&&t%60000===0&&t>=start&&t<end)||
     x.start_ms<=last||x.end_ms<x.start_ms||x.peak_bucket_ms<x.start_ms||x.peak_bucket_ms>x.end_ms||
     ![x.observed_bucket_count,x.warning_buckets,x.critical_buckets].every(n=>Number.isSafeInteger(n)&&n>=0)||
     x.observed_bucket_count!==(x.end_ms-x.start_ms)/60000+1||
     x.warning_buckets+x.critical_buckets!==x.observed_bucket_count||
     x.peak_state!==(x.critical_buckets?'critical':'warning')||![1,5].includes(x.peak_window_minutes)||
     typeof x.peak_return_pct!=='string'||! /^-?\d{1,48}\.\d{4}$/.test(x.peak_return_pct)||
     (x.direction==='down')!==x.peak_return_pct.startsWith('-')||
     (x.closed_by==='session_end'&&x.end_ms!==end-60000))return unavailable();
  const peak=tail.get(x.peak_bucket_ms);
  if((firstVisible!==null&&x.peak_bucket_ms>=firstVisible&&!peak)||
     (peak&&(peak.direction!==x.direction||peak.state!==x.peak_state||
             peak.return_pct!==x.peak_return_pct||peak.minutes!==x.peak_window_minutes)))return unavailable();
  if(firstVisible!==null&&x.start_ms>=firstVisible){
   const visible=r.events.filter(v=>v.last_ms>=x.start_ms&&v.last_ms<=x.end_ms);
   if(visible.length!==x.observed_bucket_count||
      visible.filter(v=>v.state==='warning').length!==x.warning_buckets||
      visible.filter(v=>v.state==='critical').length!==x.critical_buckets)return unavailable();
  }
  last=x.end_ms;shown+=x.observed_bucket_count;
  rows.push([stamp(x.start_ms),stamp(x.end_ms),x.direction,x.observed_bucket_count,
   x.warning_buckets,x.critical_buckets,x.peak_state,x.peak_return_pct+'% / '+x.peak_window_minutes+'m',
   x.closed_by.replaceAll('_',' ')]);
 }
 if(r.events.some(v=>!e.episodes.some(x=>v.last_ms>=x.start_ms&&v.last_ms<=x.end_ms&&v.direction===x.direction)))return unavailable();
 if((!e.truncated&&shown!==e.threshold_bucket_count)||
    (e.truncated&&e.threshold_bucket_count-shown<e.episode_count-e.episodes.length))return unavailable();
 return {state:e.state,summary:e.episode_count+' observed threshold-bucket runs from '+e.threshold_bucket_count+
  ' primary classified buckets · '+(partial?'partial stored grid':'complete stored grid')+
  ' · Grouped contiguous same-direction buckets only; not independently labelled market events or measured duration/latency.',
  rows,episode_count:e.episode_count};
}
function historicalWindowAgreement(r){
 const unavailable=()=>({state:'unavailable',summary:'Joint 1m / 5m classification unavailable; no agreement inferred.',rows:[]});
 const x=r?.window_agreement,keys=['normal','warning_up','warning_down','critical_up','critical_down','unavailable'];
 const states=['normal','warning','critical','unavailable'],labels=['Normal','Warning ↑','Warning ↓','Critical ↑','Critical ↓','Unavailable'];
 const severity=k=>k.split('_')[0],threshold=k=>['warning','critical'].includes(severity(k));
 const partial=r?.state==='stored_with_gaps';
 if(!x||x.scope!=='same_bucket_one_five_minute_classifications'||
    ![true,false].includes(r?.coverage_verified)||r.coverage_verified===partial||
    !['stored_with_gaps','stored_complete_grid'].includes(r?.state)||
    x.state!==(partial?'observed_partial_grid':'observed_complete_grid')||
    x.independent_market_events!==false||x.execution_eligible!==false||x.live!==false||
    !r.window_counts||!r.primary_counts||r.expected_minutes!==375||x.classified_grid_buckets!==375)return unavailable();
 const count=n=>Number.isSafeInteger(n)&&n>=0&&n<=375;
 const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(a=>Object.hasOwn(v,a));
 const m=x.matrix;
 if(!exact(m,keys)||!keys.every(a=>exact(m[a],keys)&&keys.every(b=>count(m[a][b])))||
    !exact(r.window_counts,['1','5'])||!['1','5'].every(w=>exact(r.window_counts[w],states)&&states.every(k=>count(r.window_counts[w][k])))||
    !exact(r.primary_counts,states)||!states.every(k=>count(r.primary_counts[k]))||!count(r.event_count))return unavailable();
 if(!count(r.missing_minutes)||!count(r.observed_minutes)||r.missing_minutes+r.observed_minutes!==375||
    (r.missing_minutes>0)!==partial||r.window_counts['1'].unavailable!==r.missing_minutes||
    m.unavailable.unavailable!==r.missing_minutes||keys.filter(k=>k!=='unavailable').some(k=>m.unavailable[k]!==0))return unavailable();
 let total=0,union=0,both=0,same=0,opposite=0,only1=0,only5=0,only1Qualified=0,only5Qualified=0,neither=0,gaps=0;
 for(const a of keys)for(const b of keys){
  const n=m[a][b],A=threshold(a),B=threshold(b);total+=n;
  if(A||B)union+=n;
  if(A&&B){both+=n;if(a.split('_')[1]===b.split('_')[1])same+=n;else opposite+=n;}
  else if(A){if(b==='unavailable')only1+=n;else only1Qualified+=n;}
  else if(B){if(a==='unavailable')only5+=n;else only5Qualified+=n;}
  else if(a==='unavailable'||b==='unavailable')gaps+=n;
  else neither+=n;
 }
 if(total!==375||union!==r.event_count||union!==r.primary_counts.warning+r.primary_counts.critical||
    Object.values(r.primary_counts).reduce((a,b)=>a+b,0)!==375||
    both+only1+only5+only1Qualified+only5Qualified+neither+gaps!==375)return unavailable();
 for(const [axis,window] of [[0,'1'],[1,'5']])for(const st of states){
  let margin=0;
  for(const a of keys)for(const b of keys)if(severity([a,b][axis])===st)margin+=m[a][b];
  if(margin!==r.window_counts[window][st])return unavailable();
 }
 return {state:x.state,summary:'Same-bucket threshold windows: '+same+' same direction, '+opposite+' opposing directions; '+
  only1Qualified+' 1m only (5m normal), '+only5Qualified+' 5m only (1m normal); '+
  only1+' 1m threshold / 5m unavailable, '+only5+' 5m threshold / 1m unavailable; '+
  neither+' both normal, '+gaps+' no observed threshold with unavailable window. '+union+
  ' distinct threshold buckets from 375 reviewed grid minutes. Concurrence is not independent market event evidence, accuracy or latency.',
  rows:keys.map((a,i)=>[labels[i],...keys.map(b=>m[a][b])]),headers:['1m ↓ / 5m →',...labels]};
}
function historicalIntradayTimeline(r){
 const unavailable=()=>({state:'unavailable',summary:'Whole-session archived timeline unavailable; missing evidence is not a normal market.',rows:[]});
 const x=r?.intraday_timeline,states=['normal','warning','critical','unavailable'];
 const partial=r?.state==='stored_with_gaps',count=(n,max=375)=>Number.isSafeInteger(n)&&n>=0&&n<=max;
 const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(a=>Object.hasOwn(v,a));
 if(!x||!['stored_with_gaps','stored_complete_grid'].includes(r?.state)||
    x.state!==(partial?'observed_partial_grid':'observed_complete_grid')||
    x.scope!=='reviewed_regular_session_fixed_15_minute_grid'||x.grid_buckets!==375||
    x.live!==false||x.execution_eligible!==false||x.uptime_measured!==false||
    x.detection_latency_measured!==false||x.independent_market_events!==false||
    r.expected_minutes!==375||r.coverage_verified!==!partial||r.calendar_source_reviewed!==true||
    r.calendar_status!=='open'||r.unexpected_minutes!==0||
    !count(r.observed_minutes)||!count(r.missing_minutes)||r.observed_minutes+r.missing_minutes!==375||
    (r.missing_minutes>0)!==partial||!exact(r.primary_counts,states)||!states.every(k=>count(r.primary_counts[k]))||
    !exact(r.window_counts,['1','5'])||!['1','5'].every(w=>exact(r.window_counts[w],states)&&states.every(k=>count(r.window_counts[w][k]))&&
       Object.values(r.window_counts[w]).reduce((a,b)=>a+b,0)===375)||
    !Array.isArray(x.blocks)||x.blocks.length!==25||!count(r.event_count)||
    !Array.isArray(r.events)||r.events.length!==Math.min(r.event_count,50))return unavailable();
 const start=Date.parse(r.day+'T09:15:00+05:30'),end=start+375*60000;
 if(!Number.isSafeInteger(start))return unavailable();
 const stamp=t=>new Date(t).toLocaleTimeString('en-IN',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',hour12:false});
 const sums=Object.fromEntries(states.map(k=>[k,0])),available={'1':0,'5':0},rows=[];
 let observed=0,missing=0,up=0,down=0,last=-1;
 for(const e of r.events){
  if(!e||!Number.isSafeInteger(e.last_ms)||e.last_ms%60000!==0||e.last_ms<start||e.last_ms>=end||e.last_ms<=last||
     !['warning','critical'].includes(e.state)||!['up','down'].includes(e.direction))return unavailable();
  last=e.last_ms;
 }
 for(const [i,b] of x.blocks.entries()){
  const lo=start+i*900000,hi=lo+900000;
  if(!b||b.start_ms!==lo||b.end_exclusive_ms!==hi||b.grid_buckets!==15||
     !count(b.observed_buckets,15)||!count(b.missing_buckets,15)||b.observed_buckets+b.missing_buckets!==15||
     !exact(b.primary_counts,states)||!states.every(k=>count(b.primary_counts[k],15))||
     Object.values(b.primary_counts).reduce((a,v)=>a+v,0)!==15||b.primary_counts.unavailable!==b.missing_buckets||
     !exact(b.threshold_directions,['up','down'])||!['up','down'].every(k=>count(b.threshold_directions[k],15))||
     b.threshold_directions.up+b.threshold_directions.down!==b.primary_counts.warning+b.primary_counts.critical||
     !exact(b.available_window_buckets,['1','5'])||!['1','5'].every(k=>count(b.available_window_buckets[k],15))||
     b.available_window_buckets['1']!==b.observed_buckets||b.available_window_buckets['5']>b.observed_buckets)return unavailable();
  const tail=r.events.filter(e=>e.last_ms>=lo&&e.last_ms<hi);
  const fullyVisible=r.event_count<=50||lo>=r.events[0]?.last_ms;
  for(const k of ['warning','critical']){
   const n=tail.filter(e=>e.state===k).length;if(n>b.primary_counts[k]||(fullyVisible&&n!==b.primary_counts[k]))return unavailable();
  }
  for(const k of ['up','down']){
   const n=tail.filter(e=>e.direction===k).length;if(n>b.threshold_directions[k]||(fullyVisible&&n!==b.threshold_directions[k]))return unavailable();
  }
  for(const k of states)sums[k]+=b.primary_counts[k];
  for(const k of ['1','5'])available[k]+=b.available_window_buckets[k];
  observed+=b.observed_buckets;missing+=b.missing_buckets;
  up+=b.threshold_directions.up;down+=b.threshold_directions.down;
  const label=b.observed_buckets===0?'No stored minutes':b.missing_buckets?'Partial stored block':'Complete stored block';
  rows.push([stamp(lo)+'–'+stamp(hi),label,b.observed_buckets,b.missing_buckets,
   b.primary_counts.normal,b.primary_counts.warning,b.primary_counts.critical,
   b.threshold_directions.up,b.threshold_directions.down,b.available_window_buckets['1'],b.available_window_buckets['5']]);
 }
 if(observed!==r.observed_minutes||missing!==r.missing_minutes||states.some(k=>sums[k]!==r.primary_counts[k])||
    ['1','5'].some(k=>available[k]!==375-r.window_counts[k].unavailable)||up+down!==r.event_count)return unavailable();
 return {state:x.state,summary:'25 fixed 15-minute blocks · '+observed+' stored / '+missing+' missing minutes; '+
   up+' up / '+down+' down primary threshold buckets across the complete reviewed grid. End times exclusive; window availability counts completed observations, not uptime, market events or detection latency.',
   rows,headers:['Block IST (end exclusive)','Stored evidence','Observed','Missing','Normal','Warning','Critical','Up threshold','Down threshold','1m available','5m available']};
}
function historicalStressForm(prefix,request,context){
 const form=document.getElementById(prefix+'Form'),status=document.getElementById(prefix+'Status'),host=document.getElementById(prefix+'Result');
 let revision=0;
 const clear=(reset=false)=>{revision++;host.replaceChildren();status.textContent='';form.querySelector('button').disabled=false;if(reset)form.reset();};
 const append=(tag,value)=>{const n=document.createElement(tag);n.textContent=String(value);host.append(n);return n;};
 const table=(title,headers,rows)=>{
  append('h4',title);const scroll=document.createElement('div');scroll.style.overflowX='auto';scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label',title);
  const t=document.createElement('table');const head=t.createTHead().insertRow(),body=t.createTBody();
  for(const label of headers){const th=document.createElement('th');th.scope='col';th.textContent=label;head.append(th);}
  for(const row of rows){const tr=body.insertRow();for(const value of row)tr.insertCell().textContent=value??'Unavailable';}
  scroll.append(t);host.append(scroll);
 };
 form.onchange=()=>clear();
 form.onsubmit=async e=>{
  e.preventDefault();clear();const scope=Object.fromEntries(new FormData(form)),account=context(),attempt=revision,button=form.querySelector('button');
  if(!account)return;
  const current=()=>attempt===revision&&context()===account;
  button.disabled=true;status.textContent='Reading exact stored archive…';
  try{
   const r=await request('/api/workspace/charts/stress-replay',scope);
   if(!current())return;
   if(r?.historical_only!==true||r.live!==false||r.execution_eligible!==false||
      !['instrument','day','source'].every(k=>r[k]===scope[k]))throw Error('Archive scope could not be verified');
   status.textContent=r.instrument+' · '+r.day+' · '+r.source+' · '+r.state.replaceAll('_',' ')+' · Historical only';
   append('p','Reviewed calendar: '+r.calendar_status+' · source review '+(r.calendar_source_reviewed?'available':'unavailable')+
    ' · Stored '+r.stored_minutes+' · Expected '+(r.expected_minutes??'unknown')+' · Missing '+(r.missing_minutes??'unknown')+
    ' · Unexpected '+(r.unexpected_minutes??'unknown'));
   append('p','Thresholds: warning '+r.warning_pct+'%, critical '+r.critical_pct+'%. Exact selected archive only; no provider verification or market-wide conclusion.');
   const states=['normal','warning','critical','unavailable'];
   if(r.window_counts&&r.primary_counts)table('Minute classifications',['Window',...states],
      [['Primary',...states.map(k=>r.primary_counts[k])],...['1','5'].map(w=>[w+' minute',...states.map(k=>r.window_counts[w][k])])]);
   const stamp=x=>new Date(x).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'});
   const timeline=historicalIntradayTimeline(r);
   append('p',timeline.summary);
   if(timeline.rows.length)table('Whole-session intraday archive timeline',timeline.headers,timeline.rows);
   const agreement=historicalWindowAgreement(r);
   append('p',agreement.summary);
   if(agreement.rows.length)table('Same-minute 1m / 5m window classification matrix',agreement.headers,agreement.rows);
   const episodes=historicalThresholdEpisodes(r);
   append('p',episodes.summary);
   if(episodes.rows.length)table('Observed threshold-bucket runs · latest '+episodes.rows.length+' of '+episodes.episode_count,
     ['First bucket IST','Last bucket IST','Direction','Buckets','Warning','Critical','Peak state','Peak rounded return / window','Ended by'],episodes.rows);
   if(r.event_count)table('Primary observed threshold buckets · latest '+r.events.length+' of '+r.event_count,['Time IST','Direction','Severity','Return %','Minutes'],
      r.events.map(x=>[stamp(x.last_ms),x.direction,x.state,x.return_pct,x.minutes]));
   if(r.diagnostic_event_count)table('Supplemental observed events · latest '+r.diagnostic_events.length+' of '+r.diagnostic_event_count,['Time IST','Kind','Direction','Severity','Return %'],
      r.diagnostic_events.map(x=>[stamp(x.last_ms),x.kind.replaceAll('_',' '),x.direction,x.state,x.return_pct]));
   if(r.calendar_digest)append('p','Reviewed calendar digest: '+r.calendar_digest).style.overflowWrap='anywhere';
   append('p',r.measurement_limits);append('p','Evidence SHA-256: '+r.evidence_sha256).style.overflowWrap='anywhere';
  }catch(error){if(current())status.textContent='Replay unavailable: '+error.message;}
  finally{if(current())button.disabled=false;}
 };
 return {clear};
}
"""

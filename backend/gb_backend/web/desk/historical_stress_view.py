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
   if(r.event_count)table('Primary observed events · latest '+r.events.length+' of '+r.event_count,['Time IST','Direction','Severity','Return %','Minutes'],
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

"""Read-only market workbench panels on the existing Lab and data routes."""
from .option_archive_replay import CAPTURE_JS
from .reviewed_action_replay import JS as REVIEWED_ACTION_JS
JS=r"""
const DOCK_DIRECT_TOOLS=['price_equation','comparative','straddle_chart','historical_options','oi_timeflow','option_levels','valuation_history','event_replay','transaction_cost'];
function dockResearchForm(host){
 const status=node('p','Explicit research inputs required; no order or automatic data request.'),result=node('div','');let rev=0;
 const reset=()=>{rev++;result.replaceChildren();status.textContent='Inputs changed; request fresh evidence.';};
 const field=(name,type,value='',attrs={})=>{const [label,input]=dockField(name,type,value,attrs);host.append(label);input.addEventListener('input',reset);return input;};
 const choice=(name,items,value='')=>{const [label,input]=dockChoice(name,items,value);host.append(label);input.addEventListener('change',reset);return input;};
 const request=(label,path,payload,show)=>{const button=dockButton(label,async()=>{const gen=epoch,req=++rev;button.disabled=true;result.replaceChildren();status.textContent='Reading research evidence…';try{const body=payload();const r=await api(path,body);if(gen!==epoch||req!==rev||!host.isConnected)return;if(r.execution_eligible!==false)throw Error('Unsafe or invalid research response');show(r,result,body);status.textContent=r.method||'Research evidence loaded; not executable.';}catch(e){if(gen===epoch&&req===rev&&host.isConnected)status.textContent='Unavailable · '+(e.message==='historical_report_size_limit'?'History report exceeds safe display size. Select fewer contracts.':e.message);}finally{if(host.isConnected)button.disabled=false;}});host.append(button);return button;};
 return {field,choice,request,reset,status,result,finish:()=>host.append(status,result)};
}
function dockResearchExport(host,r){host.append(node('p','Evidence SHA-256: '+(r.evidence_sha256||'Unavailable')),dockButton('Export research evidence',()=>dockDownload('greenbull-research.json',JSON.stringify(r,null,2))));}
// Shared numeric series renderer. Derived/model series are not market OHLC candles.
function dockChartNumeric(value){
 if(typeof value!=='number'&&(typeof value!=='string'||!/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?$/.test(value)))return null;
 const n=Number(value);return Number.isFinite(n)?n:null;
}
function dockChartAxis(rows){
 const timed=rows.some(r=>r.minute!==null&&r.minute!==undefined);
 if(!timed)return {timed:false,first:0,last:rows.length-1};
 if(!rows.every((r,i)=>Number.isSafeInteger(r.minute)&&(!i||r.minute>rows[i-1].minute)))return null;
 return {timed:true,first:rows[0].minute,last:rows.at(-1).minute};
}
function dockValuationGroups(rows,metric){
 const groups=new Map();
 for(const row of rows.filter(r=>r.metric===metric)){
  const key=JSON.stringify([row.source??null,row.unit??null]);
  if(!groups.has(key))groups.set(key,{source:row.source??null,unit:row.unit??null,rows:[]});
  groups.get(key).rows.push(row);
 }
 return [...groups.values()];
}
function dockNumericChart(host,rows,series,label){
 const ns='http://www.w3.org/2000/svg',colors=['#10b981','#f59e0b','#60a5fa','#f472b6','#a78bfa','#94a3b8','#fb7185','#22d3ee'];
 const valid=v=>dockChartNumeric(v)!==null;
 if(!Array.isArray(rows)||!rows.length){host.append(node('p','No paired values available.'));return;}
 if(rows.length>4096){host.append(node('p','Chart observation limit exceeded.'));return;}
 const axis=dockChartAxis(rows);if(!axis){host.append(node('p','Inconsistent observation time axis; chart unavailable.'));return;}
 const vals=rows.flatMap(r=>series.map(s=>dockChartNumeric(s[1](r))).filter(v=>v!==null));if(!vals.length){host.append(node('p','No paired values available.'));return;}
 const lo=Math.min(...vals),hi=Math.max(...vals),span=hi-lo||1,svg=document.createElementNS(ns,'svg');svg.classList.add('dock-curve');svg.setAttribute('viewBox','0 0 320 160');svg.setAttribute('role','img');svg.setAttribute('aria-label',label);
 const {timed,first,last}=axis;
 const x=i=>42+268*((timed?rows[i].minute:i)-first)/Math.max(1,last-first),y=v=>138-122*(v-lo)/span;
 function elem(tag,attrs,text){const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;svg.append(e);return e;}
 for(const v of [lo,(hi+lo)/2,hi]){elem('line',{x1:42,x2:310,y1:y(v),y2:y(v),stroke:'#64748b','stroke-opacity':'.35'});elem('text',{x:0,y:y(v)+3,fill:'currentColor','font-size':8},Number(v.toPrecision(4)).toString());}
 const legend=node('div','');series.forEach(([name,get],j)=>{const color=colors[j%colors.length];let group=[];const flush=()=>{if(group.length>1)elem('polyline',{points:group.join(' '),fill:'none',stroke:color,'stroke-width':1.6});else if(group.length){const [cx,cy]=group[0].split(',');elem('circle',{cx,cy,r:2,fill:color});}group=[];};rows.forEach((r,i)=>{const v=get(r);if(!valid(v)||i&&timed&&rows[i-1].minute+1!==r.minute)flush();if(valid(v))group.push(x(i)+','+y(dockChartNumeric(v)));});flush();const tag=node('span',name+' · ');tag.style.color=color;legend.append(tag);});
 const selected=node('p',''),[pickLabel,pick]=dockChoice('Inspect observation',rows.map((r,i)=>[String(i),r.close_time||r.day||String(r.spot??i)]),String(rows.length-1));const detail=()=>{const r=rows[Number(pick.value)];selected.textContent=series.map(([k,get])=>k+': '+(get(r)??'Unavailable')).join(' · ');};pick.onchange=detail;detail();host.append(node('p',label),svg,legend,pickLabel,selected);
}
function dockEquation(host,l,tool){
 const members=l.members||[],keys=members.map(m=>m.exchange+':'+m.symbol);if(!keys.length){host.textContent='Select one or more authorized instruments.';return;}
 const f=dockResearchForm(host),mode=f.choice('Expression',[['linear','Signed price equation'],['ratio','Two-price ratio'],['rebased','Compare returns (base 100)']],tool==='comparative'?'rebased':'linear');
 const coeff=keys.map(k=>f.field('Coefficient '+k,'number','1',{step:'any'})),offset=f.field('Offset','number','0',{step:'any'}),solve=f.choice('Solve for price',[['','No inversion'],...keys.map(k=>[k,k])]),target=f.field('Algebraic target','number','',{step:'any'});
 f.request('Calculate market equation','/api/workspace/labs/equation',()=>({kind:l.kind,members,assumptions:{mode:mode.value,coefficients:Object.fromEntries(keys.map((k,i)=>[k,mode.value==='rebased'?'1':coeff[i].value])),offset:mode.value==='linear'?offset.value:'0',solve_for:mode.value==='linear'&&solve.value?solve.value:null,target:mode.value==='linear'&&solve.value?target.value:null}}),(r,out)=>{out.append(node('p',r.method));labTable(out,['Instrument','Stored days','Common days'],r.coverage.map(x=>[x.instrument,x.observations,x.common]));dockNumericChart(out,r.rows,r.mode==='rebased'?keys.map(k=>[k,x=>x.rebased[k]]):[['Derived value',x=>x.value]],'Exact-date derived price series');if(r.inversion)labTable(out,['Required instrument','Observation','Algebraic price','Target'],[[r.inversion.instrument,r.inversion.observation_day,r.inversion.required_price,r.inversion.target]]);labTable(out,['Day','Derived','Source evidence'],r.rows.map(x=>[x.day,x.value,x.evidence.map(e=>e.instrument+' '+e.close+' · '+e.source+' · '+e.fetched_at).join(' | ')]));dockResearchExport(out,r);});f.finish();
}
function dockFinancialHistory(host,l,tool){
 if(!l.members?.length){host.textContent='Select an authorized instrument.';return;}
 const f=dockResearchForm(host),member=f.choice('Financial instrument',l.members.map((m,i)=>[String(i),m.exchange+':'+m.symbol]),'0'),cutoff=f.field('Completed IST day (optional)','date','');
 f.request('Read reported financial history','/api/workspace/labs/financial-history',()=>({member:l.members[Number(member.value)],...(cutoff.value?{through_day:cutoff.value}:{}),...(tool==='event_replay'?{include_reviewed_actions:true}:{})}),(r,out,b)=>{if(r.through_day!==(b.through_day||null))throw Error('Financial cutoff mismatch');const a=r.report;out.append(node('p',a.method),node('p','Evidence cutoff: '+(r.through_day||'Latest stored')+' · separate source snapshots · truncated metrics: '+r.truncated.length));
 if(tool==='valuation_history'){labTable(out,['Ratio','Observations','Comparable','Positive sample','Lower quartile','Median','Upper quartile','Status'],a.bands.map(b=>[b.metric,b.observations,b.comparable_observations,b.positive_observations,b.low,b.median,b.high,b.reason]));for(const b of a.bands){const groups=dockValuationGroups(a.valuations,b.metric);for(const group of groups){const lines=[[b.metric,x=>x.value]];if(groups.length===1&&!b.reason)lines.push(['Lower',()=>b.low],['Median',()=>b.median],['Upper',()=>b.high]);dockNumericChart(out,group.rows,lines,'Reported '+b.metric+' · '+(group.source??'Unknown source')+' · '+(group.unit??'Unknown unit')+' · acquisition observations');}}labTable(out,['Dataset','Period','Reported metric','Value','Unit','Acquired'],a.earnings.flatMap(e=>e.facts.map(v=>[e.dataset,e.period,v.metric,v.value,v.unit,v.observed_at])));}
 else{const [label,pick]=dockChoice('Historical event',a.events.map((e,i)=>[String(i),e.event_day+' · '+e.kind+' · '+e.dataset+' '+e.period]),'0'),view=node('div','');function render(){view.replaceChildren();const e=a.events[Number(pick.value)];if(!e){view.textContent='No verified event date available.';return;}view.append(node('p',e.kind+' · '+e.event_day+' · '+e.status));labTable(view,['Source','Metric','Value','Period','Published','Acquired'],e.references.map(v=>[v.source,v.metric,v.value,v.period,v.published_day,v.observed_at]));labTable(view,['Before date','Before close','Same day close (timing unknown)'],[[e.pre_event?.day,e.pre_event?.close,e.same_day?.close]]);dockNumericChart(view,e.after,[['Return from prior close (%)',x=>x.relative_pct]],'Strictly after event day');labTable(view,['Day','Close','Relative %','Acquired'],e.after.map(x=>[x.day,x.close,x.relative_pct,x.fetched_at]));}pick.onchange=render;out.append(label,view);render();dockReviewedActionReplay(out,r.action_history);}dockResearchExport(out,r);});f.finish();
}
function dockExecutionDecisionReview(out,review){
 const section=node('section','');
 section.append(node('h5','Latest strategy review'),node('p','Run-level evidence, not linked to an order attempt.'));
 const labels={no_entry_candidate:'No entry candidate recorded',no_exit_trigger:'No exit trigger recorded',
  rule_observed:'Builder rule observed',entry_candidate:'Entry candidate observed',exit_candidate:'Exit candidate observed',
  adjustment_candidate:'Adjustment candidate observed',candidate_observed:'Candidate observed',
  reconciliation_required:'Reconciliation required',evidence_unavailable:'Evidence unavailable',flat:'No remaining position',
  unclassified:'Decision recorded; explanation not recorded'};
 let text='No strategy review recorded.';
 if(review?.scope==='latest_run_review_not_attempt'){
  if(review.state==='evidence_changed')text='Run evidence changed after the last review. The old decision does not explain the current run.';
  if(review.state==='recorded'){
   const code=review.decision_code;
   text=review.classification==='blocked'?
     (typeof code==='string'&&/^[a-z][a-z0-9_]{0,79}$/.test(code)?'Blocked: '+code.replaceAll('_',' '):'Block reason not recorded'):
     (Object.hasOwn(labels,review.classification)?labels[review.classification]:'Decision recorded; explanation not recorded');
   if(review.classification==='no_entry_candidate')text+='; this does not show which conditions passed or failed';
   if(Number.isSafeInteger(review.candidate_count)&&review.candidate_count>=0&&review.candidate_count<=32)
    text+=' · Candidates: '+review.candidate_count;
   if(typeof review.reviewed_at==='string'&&review.reviewed_at.length<=64)
    text+=' · Reviewed '+review.reviewed_at;
   text+='.';
  }
 }
 section.append(node('p',text),node('p','Condition results and calculation inputs: not recorded in this report.'));
 out.append(section);
}
function dockExecutionAttemptEvidence(out,attempts){
 const details=node('details','');
 details.append(node('summary','Entry and exit attempts'));
 const transport={acknowledged:'Transport acknowledged',outcome_unknown:'Transport outcome unknown',
  outcome_not_recorded:'Transport outcome not recorded',not_claimed:'Dispatch not claimed'};
 const broker={accepted:'Broker accepted',partially_filled:'Broker partially filled',filled:'Broker filled',
  cancelled:'Broker cancelled',rejected:'Broker rejected',unknown:'Broker state unknown',not_observed:'Broker state not observed'};
 const label=(choices,key,fallback)=>Object.hasOwn(choices,key)?choices[key]:fallback;
 const units=n=>Number.isSafeInteger(n)&&n>=0?String(n):'Not recorded';
 labTable(details,['Contract','Phase','Transport','Broker observation','Units: requested / filled / remaining','Reserved target'],
  attempts.map(x=>{
   const a=x.lifecycle||{},phase=a.phase==='entry'?'Entry':a.phase==='exit'?'Exit':'Not recorded';
   const target=phase==='Exit'&&a.target_source==='recorded_reservation'&&['T1','T2'].includes(a.target_tag)&&
    Number.isSafeInteger(a.target_plan_quantity)&&a.target_plan_quantity>0?
    a.target_tag+' · plan '+a.target_plan_quantity+' units':'Not recorded';
   return [x.symbol,phase,label(transport,a.transport_state,'Transport state not recorded'),
    label(broker,a.broker_state,'Broker state not recorded'),
    [a.requested_quantity,a.provider_filled_quantity,a.provider_remaining_quantity].map(units).join(' / '),target];
  }));
 details.append(node('p','Transport failure cause, broker reason and per-attempt rule calculations: not recorded. An unknown transport outcome is not a broker rejection.'));
 out.append(details);
}
function dockExecutionTiming(out,receipt){
 if(!receipt)return;
 function bindingReview(u){
  const unavailable=()=>out.append(node('p','Distinct binding review partition unavailable; no readiness inferred.'));
  const p=u?.binding_review_partition,ds=['not_claimed','unknown','acknowledged'],
    os=['unobserved','pending_observed','terminal_observed'],cs=['no_receipt','pending_receipt','terminal_receipt'],
    reasonKeys=['unknown_dispatch','unobserved','pending_observed','pending_cancel'],
    cancelKeys=['unknown','acknowledged','filled_confirmed','cancelled_confirmed','rejected_confirmed'];
  const count=n=>Number.isSafeInteger(n)&&n>=0&&n<=512;
  const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===k.length&&k.every(a=>Object.hasOwn(v,a));
  const flags=['account_position_verified','fresh_broker_verification','recovery_authority','retry_authority','execution_eligible','live_orders_enabled'];
  if(!p||!['no_recorded_attempts','retained_run_review_required','retained_terminal_orders_only'].includes(u.state)||
     !flags.every(k=>u[k]===false&&p[k]===false)||p.scope!=='retained_binding_review_reasons_not_recovery_authority'||
     u.complete_run_attempt_partition!==true||!count(u.recorded_attempts)||p.classified_bindings!==u.recorded_attempts||
     ![p.distinct_review_bindings,p.multiple_reason_bindings,p.no_listed_reason_bindings,
       u.unobserved_attempts,u.pending_observed_attempts,u.terminal_observed_attempts,
       u.pending_cancel_receipts,u.transport_unknown_with_terminal_observation].every(count)||
     !exact(u.dispatch_counts,ds)||!ds.every(k=>count(u.dispatch_counts[k]))||
     !exact(u.unobserved_by_dispatch,ds)||!ds.every(k=>count(u.unobserved_by_dispatch[k]))||
     !exact(u.cancel_counts,cancelKeys)||!cancelKeys.every(k=>count(u.cancel_counts[k]))||
     !exact(p.reason_counts,reasonKeys)||!reasonKeys.every(k=>count(p.reason_counts[k]))||
     !exact(p.cells,ds)||!ds.every(d=>exact(p.cells[d],os)&&os.every(o=>exact(p.cells[d][o],cs)&&cs.every(c=>count(p.cells[d][o][c])))))return unavailable();
  const dispatch=Object.fromEntries(ds.map(k=>[k,0])),observation=Object.fromEntries(os.map(k=>[k,0])),
    unseen=Object.fromEntries(ds.map(k=>[k,0])),cancel=Object.fromEntries(cs.map(k=>[k,0])),
    reasons=Object.fromEntries(reasonKeys.map(k=>[k,0])),rows=[];
  let total=0,distinct=0,overlap=0,unknownTerminal=0;
  for(const d of ds)for(const o of os){
   for(const c of cs){
    const n=p.cells[d][o][c];
    if(c==='terminal_receipt'&&o!=='terminal_observed'&&n!==0)return unavailable();
    total+=n;dispatch[d]+=n;observation[o]+=n;cancel[c]+=n;if(o==='unobserved')unseen[d]+=n;
    if(d==='unknown'&&o==='terminal_observed')unknownTerminal+=n;
    const marked=[d==='unknown',o==='unobserved',o==='pending_observed',c==='pending_receipt'];
    reasonKeys.forEach((k,i)=>{if(marked[i])reasons[k]+=n;});
    if(marked.some(Boolean))distinct+=n;if(marked.filter(Boolean).length>1)overlap+=n;
   }
   rows.push([d.replaceAll('_',' '),o.replaceAll('_',' '),...cs.map(c=>p.cells[d][o][c])]);
  }
  if(total!==u.recorded_attempts||distinct!==p.distinct_review_bindings||overlap!==p.multiple_reason_bindings||
     total-distinct!==p.no_listed_reason_bindings||unknownTerminal!==u.transport_unknown_with_terminal_observation||
     ds.some(k=>dispatch[k]!==u.dispatch_counts[k]||unseen[k]!==u.unobserved_by_dispatch[k])||
     reasonKeys.some(k=>reasons[k]!==p.reason_counts[k])||
     observation.unobserved!==u.unobserved_attempts||observation.pending_observed!==u.pending_observed_attempts||
     observation.terminal_observed!==u.terminal_observed_attempts||
     cancel.pending_receipt!==u.pending_cancel_receipts||
     cancel.pending_receipt!==u.cancel_counts.unknown+u.cancel_counts.acknowledged||
     cancel.terminal_receipt!==u.cancel_counts.filled_confirmed+u.cancel_counts.cancelled_confirmed+u.cancel_counts.rejected_confirmed)return unavailable();
  out.append(node('p',distinct+' distinct retained bindings with listed review reasons · '+overlap+
    ' with multiple reasons · '+(total-distinct)+' with none of these reasons. Open legs remain separate; none of these counts establishes account clearance or permission to recover/retry.'),
    node('p','Overlapping reason counts: unknown dispatch '+reasons.unknown_dispatch+' · unobserved '+reasons.unobserved+
      ' · pending observation '+reasons.pending_observed+' · pending cancellation '+reasons.pending_cancel+'.'));
  labTable(out,['Dispatch','Observation','No cancel receipt','Pending cancel receipt','Terminal cancel receipt'],rows);
 }

 out.append(node('h4','Execution Report'),node('p',receipt.method),
   node('p','UI submission, pre-reservation processing, on-wire send and provider acceptance/market wait are unavailable. Adapter timing includes SDK, network and broker/API time together.'));
 dockExecutionDecisionReview(out,receipt.decision_review);
 const u=receipt.run_uncertainty;
 if(u){
  out.append(node('h5','Recovery evidence · retained run only'));
  if(u.state==='unavailable')out.append(node('p','Full retained run uncertainty unavailable.'));
  else out.append(node('p',u.state.replaceAll('_',' ')+' · '+u.recorded_attempts+' attempts · '+u.unobserved_attempts+' unobserved · '+u.pending_observed_attempts+' pending observed · '+u.terminal_observed_attempts+' terminal observed'),
   node('p','Unknown dispatch '+u.dispatch_counts.unknown+' · Unknown dispatch with terminal observation '+u.transport_unknown_with_terminal_observation+' · Pending cancel receipts '+u.pending_cancel_receipts+' · Observed open legs '+u.observed_open_legs));
  bindingReview(u);
  out.append(node('p','No current account-position verification, recovery or retry authority.'));
 }
 if(receipt.confirmed_fill_source_state==='source_mismatch_or_unavailable')out.append(node('p','Confirmed provider fill timing unavailable: retained source mismatch.'));
 if(!receipt.attempts.length){
  const empty=node('p','');empty.append(node('strong','Where did the delay happen? '),node('span','Unavailable: no recorded order attempts.'));out.append(empty);return;
 }
 dockExecutionAttemptEvidence(out,receipt.attempts);
 const seen=x=>x??'Unavailable',ms=x=>x==null?'Unavailable':x+' ms';
 const last=receipt.attempts[0];
 const delayed=node('p','');delayed.append(node('strong','Where did the delay happen? '));
 const names={broker_adapter_roundtrip:'broker API + network + SDK',gb_reservation_to_claim:'GB reservation to claim',tied:'both measured phases tied'};
 const largest=names[last.largest_measured_segment];
 delayed.append(node('span','Latest attempt: GB reserve → claim '+ms(last.gb_reservation_to_claim_ms)+
   ' · Broker adapter roundtrip '+ms(last.transport_roundtrip_ms)+
   (largest?' · Largest measured span: '+largest:' · No comparable recorded spans')+'. This does not identify an unmeasured root cause.'));out.append(delayed);
 labTable(out,['Contract','GB reserved','GB claimed','GB outcome','GB outcome recorded','Provider first confirmed fill','Provider last confirmed fill','Confirmed fill units','Confirmed fill average'],
   receipt.attempts.map(x=>[x.symbol,seen(x.gb_reserved_at),seen(x.gb_dispatch_claimed_at),seen(x.dispatch_outcome),seen(x.gb_outcome_recorded_at),seen(x.provider_first_confirmed_fill_at),seen(x.provider_last_confirmed_fill_at),seen(x.confirmed_fill_quantity),seen(x.confirmed_fill_vwap)]));
 labTable(out,['Contract','Submitted limit (not a quote)','GB reserve to claim','Adapter call started','Adapter reply observed','Adapter elapsed','GB claim to outcome persistence','Measured slippage'],
   receipt.attempts.map(x=>[x.symbol,seen(x.submitted_limit_price),ms(x.gb_reservation_to_claim_ms),seen(x.adapter_call_started_at),seen(x.adapter_call_returned_at),ms(x.transport_roundtrip_ms),ms(x.gb_claim_to_outcome_persisted_ms),'Unavailable: no stored decision quote']));
 if(receipt.truncated)out.append(node('p','Only the newest 40 attempts are shown.'));
}
function dockCost(host){
 const f=dockResearchForm(host),side=f.choice('Direction',[['BUY','Buy'],['SELL','Sell']],'BUY'),quantity=f.field('Units','number','',{min:'1',step:'1'}),ref=f.field('Assumed reference price','number','',{step:'any'}),fill=f.field('Assumed fill price','number','',{step:'any'}),brokerage=f.field('Brokerage per fill','number','',{step:'any'}),charges=f.field('Sell turnover charge %','number','',{step:'any'}),extra=f.field('Additional cost','number','',{step:'any'});
 f.request('Calculate hypothetical cost','/api/workspace/labs/cost',()=>({assumptions:{side:side.value,quantity:Number(quantity.value),reference_price:ref.value,fill_price:fill.value,brokerage:brokerage.value,charges_pct:charges.value,extra_cost:extra.value}}),(r,out)=>{labTable(out,['Measure','Value'],Object.entries(r).filter(([k,v])=>typeof v!=='object'&&!['live','execution_eligible','method','evidence_sha256'].includes(k)));if(r.unknown_components?.length)out.append(node('p','Unknown charge components: '+r.unknown_components.join(', ')));out.append(node('p',r.method));dockResearchExport(out,r);});f.finish();
 const runs=node('select',''),fills=node('select',''),price=node('input',''),status=node('p','No run selected.'),out=node('div','');price.type='number';price.placeholder='User-authored arrival benchmark';price.step='any';let revision=0,refs={};
 const reset=()=>{revision++;refs={};fills.replaceChildren();out.replaceChildren();};runs.onchange=reset;
 const load=dockButton('Load authorized runs',async()=>{const gen=epoch,req=++revision;try{const r=await api('/api/workspace/trading/runs');if(gen!==epoch||req!==revision||!host.isConnected)return;reset();runs.replaceChildren(new Option('Select run',''));for(const x of r.items||r.runs||[])runs.append(new Option((x.execution_mode||'')+' '+x.run_id,x.run_id));}catch(e){status.textContent=e.message;}});
 async function read(){if(!runs.value)return;const gen=epoch,req=++revision;try{const r=await api('/api/workspace/labs/execution-quality',{run_id:runs.value,reference_prices:refs});if(gen!==epoch||req!==revision||!host.isConnected)return;if(r.run_id!==runs.value||r.execution_eligible!==false)throw Error('Invalid run evidence');out.replaceChildren();status.textContent=r.method;fills.replaceChildren(...r.rows.map(x=>new Option(x.contract+' '+x.id,x.id)));labTable(out,['Mode','Source','Turnover','Covered fills','User-benchmark adverse bps','Actual fees'],[[r.execution_mode,r.source,r.gross_turnover,r.benchmarked_fills,r.weighted_slippage_bps,r.actual_fees]]);labTable(out,['Contract',r.execution_mode==='live'?'Provider fill time':'Model fill time','Side','Quantity','Fill premium','User benchmark','Difference vs user benchmark'],r.rows.map(x=>[x.contract,new Date(x.time_ms).toISOString(),x.side,x.quantity,x.premium,x.reference_price,x.slippage]));dockExecutionTiming(out,r.timing_receipt);dockResearchExport(out,r);}catch(e){status.textContent=e.message;}}
 host.append(node('h4','Selected run execution quality'),load,runs,dockButton('Read exact run fills',read),fills,price,dockButton('Apply benchmark',()=>{if(fills.value&&price.value){refs={...refs,[fills.value]:price.value};read();}}),status,out);
}
function dockHistoricalResult(out,r,tool){const a=r.report;if(a.state==='unavailable_size_limit'){out.append(node('p',a.method));return;}out.append(node('p',a.method),node('p',(r.archive_source?'Central read '+r.central_read_at+' · Source acquisition unavailable':'Acquired '+r.acquired_at)+' · '+a.source+' · Spot observations '+a.spot_observations));
 if(a.probability_distribution_evidence){
  const prob=a.probability_distribution_evidence;
  out.append(node('h4','Empirical returns versus observed finite-strike diagnostic'),node('p',prob.method),
   node('p','Empirical observations '+prob.empirical.samples+' · skipped nonconsecutive pairs '+prob.empirical.gap_pairs_skipped+' · '+prob.empirical.method));
  labTable(out,['Empirical return lower %','Upper %','Observed count','Frequency %'],prob.empirical.bins.map(x=>[x.lower,x.upper,x.count,x.frequency_pct]));
  out.append(node('h5','Option-implied finite-strike diagnostic'),node('p',prob.state+(prob.reason?' · '+prob.reason:'')));
  for(const side of prob.sides){
   out.append(node('h5',side.side+' · '+side.state),node('p',(side.reason||'Latest exact common completed close: '+side.close_time)+' · common '+(side.exact_common_spot_minutes??'Unavailable')+' / observed '+(side.option_observed_minutes??'Unavailable')+' minutes'));
   labTable(out,['Left strike','Interior strike','Right strike','Left premium','Interior premium','Right premium','Density / INR','Triangular-weighted mass diagnostic'],side.points.map(x=>[x.left_strike,x.strike,x.right_strike,x.left_premium,x.premium,x.right_premium,x.implied_local_density_per_inr,x.triangular_weighted_mass_diagnostic]));
   if(side.exact_option_rows?.length){out.append(node('p','Exact option source rows · legacy acquisition times remain unavailable. Spot retained row '+side.spot_retained_row_sha256));labTable(out,['Series ID','Premium close','Source batch SHA-256','Retained row SHA-256'],side.exact_option_rows.map(x=>[x.series_id,x.observed_close,x.source_batch_sha256,x.retained_row_sha256]));}
  }
  out.append(node('p','Terminal distribution and unobserved tails unavailable; not an executable price, forecast, or normalized probability.'));
 }
 if(a.assumed_terminal_price_scenario){
  const d=a.assumed_terminal_price_scenario;
  out.append(node('h4','Assumed terminal-price model scenario (not observed probability)'),node('p',d.method),node('p','Explicit assumed IV '+d.iv_pct+'% · rate '+d.rate_pct+'% · '+d.state+(d.reason?' · '+d.reason:'')));
  if(d.state==='assumed_terminal_price_scenario'){
   out.append(node('p','Exact retained spot '+d.anchor_spot+' at '+d.anchor_close_time+' · retained legacy spot (provider certification unavailable) · reviewed expiry cutoff '+d.expiry_cutoff+' · '+d.common_retained_minutes+' common minutes'),
    node('p','Model mean '+d.model_terminal_mean+' · median '+d.model_terminal_median+' · assumed probability above anchor '+d.model_probability_above_anchor_pct+'%'));
   labTable(out,['Assumed return lower %','Upper %','Model probability %'],d.return_bins.map(x=>[x.lower_return_pct,x.upper_return_pct,x.probability_pct]));
   labTable(out,['Model quantile %','Assumed terminal price'],d.terminal_price_quantiles.map(x=>[x.probability_pct,x.terminal_price]));
   out.append(node('p','Model mass '+d.unrounded_model_mass_pct+'% · displayed rounding residual '+d.displayed_rounding_residual_pct+'% · '+d.rounding_note),
    node('p','Spot retained row '+d.spot_retained_row_sha256+' · reviewed expiry calendar '+d.expiry_calendar_sha256+' · no calibration or observed tail inference.'));
   labTable(out,['Exact selected contract series','Source batch SHA-256','Retained row SHA-256'],d.exact_selected_option_rows.map(x=>[x.series_id,x.source_batch_sha256,x.retained_row_sha256]));
  }
 }
 if(a.selected_curve_diagnostics&&['historical_options','parity','straddle_chart'].includes(tool))engineDetails(out,'Historical selected-strike IV skew and parity-implied forward',part=>{
  const c=a.selected_curve_diagnostics;part.append(node('p',c.method),node('p','Single exact expiry '+c.expiry+' · assumed rate '+c.rate_pct+'% · no observed forward quote or multi-expiry term structure.'));
  labTable(part,['Side','Left contract','Right contract','Exact pairs','Known model IV pairs','Latest exact close','Left IV %','Right IV %','Right − left pp'],c.skew.map(x=>[x.side,x.left_contract.label||x.left_contract.symbol,x.right_contract.label||x.right_contract.symbol,x.exact_minute_pairs,x.model_iv_pairs,x.latest?.close_time,x.latest?.left_model_implied_iv_pct,x.latest?.right_model_implied_iv_pct,x.latest?.right_minus_left_iv_pp]));
  labTable(part,['Call','Put','Exact pairs','Valid pre-expiry pairs','Latest exact close','CE−PE close','Parity-implied forward','Spot-carry model','Difference'],c.parity_implied_forward.map(x=>[x.call_contract.label||x.call_contract.symbol,x.put_contract.label||x.put_contract.symbol,x.exact_minute_pairs,x.positive_preexpiry_pairs,x.latest?.close_time,x.latest?.observed_ce_minus_pe,x.latest?.parity_implied_forward,x.latest?.model_spot_carry_forward,x.latest?.implied_minus_spot_carry]));
 });
 if(a.volatility_evidence){
  out.append(node('h4','Historical contract-matched implied volatility'),node('p',a.volatility_evidence.method));
  labTable(out,['Exact contract','Known IV','Unavailable IV','Min IV %','Median IV %','Max IV %','Last IV %'],a.volatility_evidence.contracts.map(x=>[x.contract.label||x.contract.symbol,x.known,x.unavailable,x.minimum_pct,x.median_pct,x.maximum_pct,x.latest_pct]));
  for(const s of a.series)engineDetails(out,'Model-implied IV · '+(s.contract.label||s.contract.symbol),part=>{
   dockNumericChart(part,s.points,[['Model-implied IV %',x=>x.implied_volatility_pct]],'Matched completed candle closes');
   labTable(part,['Close time','Option close','Spot close','Model-implied IV %','State'],s.points.map(x=>[x.close_time,x.observed_close,x.spot_close,x.implied_volatility_pct,x.iv_state]));
  });
 }
 if(a.greeks_evidence){
  const g=a.greeks_evidence;if(g.provider_reported!==false||g.assumptions_basis!=='fixed_user_iv_rate'||g.per_unit!==true||g.live!==false||g.execution_eligible!==false)throw Error('Invalid model Greek scope');
  out.append(node('h4','Fixed-assumption model Greeks'),node('p',g.method));
  labTable(out,['Exact contract','Known model Greeks','Unavailable'],g.contracts.map(x=>[x.contract.label||x.contract.symbol,x.known,x.unavailable]));
  if(g.state!=='unavailable_size_limit')for(const s of a.series)engineDetails(out,'Modeled Greeks · '+(s.contract.label||s.contract.symbol),part=>{
   const names={delta:'Delta',gamma:'Gamma',vega:'Vega',theta:'Theta',rho:'Rho'},[label,pick]=dockChoice('Model Greek measure',Object.entries(names),'delta'),view=node('div','');
   pick.setAttribute('aria-label','Model Greek measure');
   const draw=()=>{view.replaceChildren(node('p',g.units[pick.value]+' · per option unit · fixed user IV/rate'));
    dockNumericChart(view,s.points,[[names[pick.value],x=>x.model_greeks?.[pick.value]??null]],'Fixed-assumption model '+names[pick.value]+' timeflow');
    labTable(view,['Close time','Matched spot','Model '+names[pick.value],'State'],s.points.map(x=>[x.close_time,x.spot_close,x.model_greeks?.[pick.value]??null,x.model_greeks_state]));};
   pick.onchange=draw;part.append(label,view);draw();
  });
 }
 if(tool==='historical_options')for(const s of a.series){const q=s.premium_attribution;if(!q)continue;engineDetails(out,'Historical premium decomposition · '+(s.contract.label||s.contract.symbol),part=>{part.append(node('p',q.method),node('p','Eligible consecutive pairs '+q.eligible_pairs+' · skipped gaps '+q.nonconsecutive_pairs+' · unmatched spot '+q.unmatched_spot_pairs+'. Sums apply only to eligible intervals, not the full session.'));const k=q.component_sums;labTable(part,['Observed change','Modeled spot effect','Modeled time effect','Unexplained change'],[[k.observed_change,k.model_spot_change,k.model_time_change,k.unexplained_change]]);if(q.latest_pair){const x=q.latest_pair;labTable(part,['Prior close','Current close','Prior option','Current option','Prior spot','Current spot','Spot-only reprice','Observed change','Modeled spot effect','Modeled time effect','Unexplained change'],[[x.previous_close_time,x.close_time,x.previous_option,x.option,x.previous_spot,x.spot,x.spot_only_model_close,x.observed_change,x.model_spot_change,x.model_time_change,x.unexplained_change]]);}});}
 if(tool==='oi_timeflow')labTable(out,['Exact contract','Known OI minutes','Missing OI minutes','First OI','Last OI','Consecutive pairs','Sum of consecutive changes'],(a.oi_coverage||[]).map(x=>[x.contract,x.known,x.missing,x.first_oi,x.last_oi,x.consecutive_pairs,x.consecutive_net_change]));
 if(tool==='option_levels'){out.append(node('p','Retrospective selected-strike outcomes; not a reversal probability forecast.'));labTable(out,['Level kind','Observed outcomes','Reversed','Observed fraction (%)'],(a.outcome_summary||[]).map(x=>[x.kind,x.samples,x.reversed,x.observed_fraction_pct]));}
 if(tool==='parity')labTable(out,['Strike','Spot-matched closes','Option pairs without spot','Mean residual','Mean absolute residual','Simultaneous executable quotes'],(a.parity_summary||[]).map(x=>[x.strike,x.matched,x.missing_spot,x.mean_residual,x.mean_absolute_residual,String(x.simultaneous_executable_quotes)]));
 if(tool==='historical_options'||tool==='oi_timeflow'){for(const s of a.series){out.append(node('h4',s.contract.label||s.contract.symbol));labTable(out,['Observations','Missing minutes','OI observations','Paired model values','MAE','RMSE','Bias'],[[s.observations,s.missing_minutes,s.oi_observations,s.accuracy.paired,s.accuracy.mae,s.accuracy.rmse,s.accuracy.mean_error]]);const oi=tool==='oi_timeflow';dockNumericChart(out,s.points,oi?[['Reported OI',x=>x.oi]]:[['Observed candle close',x=>x.observed_close],['Model close',x=>x.model_close]],oi?'Historical OI timeflow':'Observed versus modeled premium');labTable(out,oi?['Close time','OI','OI change','Change %']:['Close time','Observed close','Model close','Spot','Model error'],s.points.map(x=>oi?[x.close_time,x.oi,x.oi_delta,x.oi_change_pct]:[x.close_time,x.observed_close,x.model_close,x.spot_close,x.model_minus_observed]));}}
 else if(tool==='option_levels'){labTable(out,['Close time','Spot','Candidate support (put OI)','Candidate resistance (call OI)'],a.levels.map(x=>[x.close_time,x.spot_close,x.support_candidates.map(y=>y.strike+' ('+y.oi+')').join(', ')||null,x.resistance_candidates.map(y=>y.strike+' ('+y.oi+')').join(', ')||null]));labTable(out,['Prior minute','Kind','Level','Touch close','Next close','Next return %','Reversal observed'],a.reversals.map(x=>[x.source_minute,x.kind,x.level,x.touch_close,x.next_close,x.next_return_pct,String(x.reversed)]));}
 else if(tool==='exposure'){
  out.append(node('p','Reported OI and volume for selected contracts only; not signed positioning or market-wide exposure. Missing values remain unavailable.'));
  for(const p of a.exposure_map?.strikes||[]){out.append(node('h4','Selected strike '+p.strike));dockNumericChart(out,p.points,[['Call OI',x=>x.call_oi],['Put OI',x=>x.put_oi]],'Observed contract OI');labTable(out,['Close time','Call OI','Put OI','Call volume','Put volume'],p.points.map(x=>[x.close_time,x.call_oi,x.put_oi,x.call_volume,x.put_volume]));}
  if(!a.exposure_map?.strikes?.length)out.append(node('p','No selected-contract observations.'));
 }else{for(const p of a.straddles){out.append(node('h4','Matched strike '+p.strike),node('p','Option pairs '+p.matched+' · spot-matched '+p.spot_matched));
  if(tool==='parity'){dockNumericChart(out,p.points,[['Observed CE−PE',x=>x.observed_difference],['Theoretical CE−PE',x=>x.theoretical_difference]],'Exact same-minute matched pair');dockNumericChart(out,p.points,[['Parity residual',x=>x.parity_residual]],'Descriptive parity residual (not executable)');}
  else{dockNumericChart(out,p.points,[['Observed straddle close',x=>x.observed_straddle],['Model straddle close',x=>x.model_straddle]],'Exact same-minute straddle');dockNumericChart(out,p.points,[['Synthetic CE−PE close',x=>x.observed_difference]],'Synthetic signed option-price difference');}
  labTable(out,['Close time','Straddle close','Synthetic CE−PE','Model straddle','Spot','Parity residual','Parity status','Put/call OI'],p.points.map(x=>[x.close_time,x.observed_straddle,x.observed_difference,x.model_straddle,x.spot_close,x.parity_residual,x.parity_state,x.put_call_oi_ratio]));}if(!a.straddles.length)out.append(node('p','No exact paired CE/PE observations.'));}dockResearchExport(out,r);
}
function historicalCatalogMatches(r,b,kind){
 if(!r||r.live!==false||r.execution_eligible!==false||!/^[a-f0-9]{64}$/.test(r.evidence_sha256||'')||
    r.account_id!==b.account_id||r.underlying!==b.underlying||
    (b.account_id===null?r.archive_source!==true:r.archive_source===true))return false;
 if(kind==='expiries'){
  const prefix=String(b.year).padStart(4,'0')+'-'+String(b.month).padStart(2,'0')+'-';
  return r.year===b.year&&r.month===b.month&&Array.isArray(r.expiries)&&r.expiries.length<=62&&
    new Set(r.expiries).size===r.expiries.length&&r.expiries.every(e=>typeof e==='string'&&e.startsWith(prefix)&&/^\d{4}-\d{2}-\d{2}$/.test(e)&&Number.isFinite(Date.parse(e))&&new Date(e).toISOString().slice(0,10)===e);
 }
 if(r.expiry!==b.expiry||r.prefix!==b.prefix||r.after!==b.after||!Array.isArray(r.contracts)||r.contracts.length>100||
    (r.next!==null&&(r.contracts.length!==100||r.next!==b.after+100)))return false;
 const seen=new Set();
 for(const c of r.contracts){
  if(!c||typeof c.symbol!=='string'||!c.symbol||seen.has(c.symbol)||c.expiry!==b.expiry||
     !['CE','PE'].includes(c.option_type)||typeof c.strike!=='string'||!/^\d+(\.\d+)?$/.test(c.strike)||
     !c.strike.startsWith(b.prefix)||!Number.isFinite(Number(c.strike))||Number(c.strike)<=0)return false;
  seen.add(c.symbol);
 }
 return true;
}
function dockHistoricalResearch(host,l,tool,includeModel=true){
 if(includeModel&&l.draft?.legs?.length&&(tool==='parity'||tool==='straddle_chart')){const f=dockResearchForm(host);f.request('Calculate selected model pair','/api/workspace/labs/options/model',()=>({draft:l.draft}),(r,out)=>{if(!r.model_only)throw Error('Invalid model');if(tool==='parity')dockModelFill(out,'parity',r);else{for(const p of r.straddle_curves||[])dockNumericChart(out,p.points,[['Model straddle',x=>x.model],['Common expiry',x=>x.expiry_value]],'Hypothetical same strike '+p.strike+' · '+p.expiry);if(!r.straddle_curves?.length)out.append(node('p','Select one unambiguous CE and PE of the same strike/expiry.'));}});f.finish();}
 const centralOnly=typeof quantSession!=='undefined';
 const f=dockResearchForm(host),source=f.choice('Historical data source',centralOnly?[['archive','Central PostgreSQL option archive']]:[['groww','Authorized Groww history'],['archive','Central PostgreSQL option archive']],centralOnly?'archive':'groww'),account=f.choice('Authorized Groww account',[['','Choose account']]),underlying=f.choice('Underlying',[['NIFTY','NIFTY'],['BANKNIFTY','BANKNIFTY'],['SENSEX','SENSEX'],...(centralOnly?[['FINNIFTY','FINNIFTY']]:[])],l.draft?.underlying||'NIFTY'),year=f.field('Expiry year','number',String(new Date().getFullYear()),{min:'2020',step:'1'}),month=f.field('Expiry month','number',String(new Date().getMonth()+1),{min:'1',max:'12',step:'1'}),expiry=f.choice('Listed expiry',[['','Load expiries']]),prefix=f.field('Strike prefix','text','',{maxlength:'20'}),contracts=node('div',''),day=f.field('Historical session','date'),iv=f.field('Fixed assumed IV %','number','',{step:'any'}),rate=f.field('Assumed rate %','number','',{step:'any'});let rev=0,after=0,selected=new Map();
 source.setAttribute('aria-label','Historical data source');account.setAttribute('aria-label','Authorized Groww account');underlying.setAttribute('aria-label','Underlying');expiry.setAttribute('aria-label','Listed expiry');
 if(centralOnly)account.disabled=true;
 const accountId=()=>source.value==='archive'?null:account.value;
 const baseOptions=[['NIFTY','NIFTY'],['BANKNIFTY','BANKNIFTY'],['SENSEX','SENSEX']];
 function invalidate(){rev++;selected.clear();after=0;contracts.replaceChildren();f.reset();}
 source.addEventListener('change',()=>{const old=underlying.value;account.disabled=source.value==='archive';
   underlying.replaceChildren(...[...baseOptions,...(source.value==='archive'?[['FINNIFTY','FINNIFTY']]:[])].map(([v,l])=>new Option(l,v)));
   if([...underlying.options].some(o=>o.value===old))underlying.value=old;
   invalidate();expiry.replaceChildren(new Option('Load expiries',''));});
 for(const x of [account,underlying,year,month])x.addEventListener('change',()=>{invalidate();expiry.replaceChildren(new Option('Load expiries',''));});expiry.addEventListener('change',invalidate);prefix.addEventListener('input',()=>{rev++;after=0;contracts.replaceChildren();more.textContent='Load listed contracts';});
 async function load(path,body,apply){const gen=epoch,req=++rev;try{const r=await api(path,body);if(gen!==epoch||req!==rev||!host.isConnected)return;apply(r,body);f.status.textContent=source.value==='archive'?'Central archive response loaded.':'Authorized catalog response loaded.';}catch(e){if(gen===epoch&&req===rev&&host.isConnected)f.status.textContent='Unavailable · '+e.message;}}
 if(!centralOnly)host.append(dockButton('Load authorized history accounts',()=>load('/api/workspace/brokers',undefined,r=>{account.replaceChildren(new Option('Choose account',''));for(const x of r.items.filter(x=>x.provider==='groww'&&x.configured))account.append(new Option('Groww '+x.account,x.id));invalidate();})));host.append(dockButton('Load historical expiries',()=>{invalidate();expiry.replaceChildren(new Option('Choose listed expiry',''));load('/api/workspace/labs/options/history/expiries',{account_id:accountId(),underlying:underlying.value,year:Number(year.value),month:Number(month.value)}, (r,b)=>{if(!historicalCatalogMatches(r,b,'expiries'))throw Error('Historical expiry scope mismatch');for(const e of r.expiries)expiry.append(new Option(e,e));});}));
 const more=dockButton('Load listed contracts',()=>{if(after===null)after=0;load('/api/workspace/labs/options/history/contracts',{account_id:accountId(),underlying:underlying.value,expiry:expiry.value,prefix:prefix.value,after},(r,b)=>{if(!historicalCatalogMatches(r,b,'contracts'))throw Error('Historical contract scope mismatch');contracts.replaceChildren();for(const c of r.contracts){const label=node('label',(c.label||c.symbol)+' '),box=node('input','');box.type='checkbox';box.checked=selected.has(c.symbol);box.onchange=()=>{if(box.checked&&selected.size>=4){box.checked=false;return;}if(box.checked)selected.set(c.symbol,c);else selected.delete(c.symbol);f.reset();};label.prepend(box);contracts.append(label);}after=r.next;more.textContent=after===null?'Reload listed contracts':'Next contract page';});});host.append(more,contracts,node('p','Select up to four exact contracts. Lot/tick certification unavailable. Completed sessions only.'));
 f.request('Read completed historical session','/api/workspace/labs/options/history/read',()=>{if(source.value==='groww'&&!account.value||!expiry.value||!day.value||!selected.size||!iv.value||!rate.value)throw Error('Select source, exact contracts, date and assumptions');return {account_id:accountId(),underlying:underlying.value,expiry:expiry.value,contracts:[...selected.keys()],day:day.value,assumptions:{iv_pct:iv.value,rate_pct:rate.value}};},(r,out,b)=>{const a=r?.report,limited=a?.state==='unavailable_size_limit';if(r?.live!==false||r.execution_eligible!==false||!/^[a-f0-9]{64}$/.test(r.evidence_sha256||'')||r.account_id!==b.account_id||a?.underlying!==b.underlying||a?.expiry!==b.expiry||a?.day!==b.day||b.account_id===null&&r.archive_source!==true)throw Error('Historical scope mismatch');const exact=limited?(a.reason==='historical_report_size_limit'&&a.live===false&&a.execution_eligible===false&&Array.isArray(a.contract_symbols)?a.contract_symbols:null):(Array.isArray(a.series)?a.series.map(x=>x.contract.symbol):null);if(!exact||JSON.stringify([...exact].sort())!==JSON.stringify([...b.contracts].sort()))throw Error('Historical scope mismatch');dockHistoricalResult(out,r,tool);if(!limited&&b.account_id===null)dockOptionArchiveCapture(out,b);});f.finish();
}
function dockDirectTool(host,p,l){if(['price_equation','comparative'].includes(p.tool))dockEquation(host,l,p.tool);else if(['valuation_history','event_replay'].includes(p.tool))dockFinancialHistory(host,l,p.tool);else if(p.tool==='transaction_cost')dockCost(host);else dockHistoricalResearch(host,l,p.tool);}
"""
JS+=CAPTURE_JS

JS+=REVIEWED_ACTION_JS

"""Read-only panels for the shared five-engine report."""
JS=r"""
const DOCK_ENGINE_TOOLS=['trend_engine','fundamental_engine','participation_engine','cycle_engine','regime_engine','research_fusion'];
function engineDetails(host,title,render){
 const part=node('details','');part.append(node('summary',title));host.append(part);
 let mounted=false;part.ontoggle=()=>{if(part.open&&!mounted){mounted=true;render(part);}};
 return part;
}
function engineScalars(host,record){
 if(record)labTable(host,['Measure','Value'],Object.entries(record).filter(([k,v])=>v===null||typeof v!=='object'));
}
function genesisTrajectory(host,genesis,rows){
 if(!rows?.length){host.append(node('p','No observed trajectory in this phase.'));return;}
 const [label,pick]=dockChoice('Indicator chart',genesis.channels.map((c,i)=>[String(i),c.name+' · '+c.unit]),'0'),chart=node('div','');
 const draw=()=>{chart.replaceChildren();const c=genesis.channels[Number(pick.value)];if(c)dockNumericChart(chart,rows,[[c.name,x=>x.values[c.name]]],c.name+' · '+c.unit+' · observed sessions');};
 pick.onchange=draw;host.append(label,chart);draw();
 labTable(host,['Channel','Unit',...rows.map(x=>x.day)],genesis.channels.map(c=>[c.name,c.unit,...rows.map(x=>x.values[c.name])]));
 labTable(host,['Observation','Source acquired'],rows.map(x=>[x.day,x.fetched_at]));
}
function renderTrendGenesis(host,g){
 if(!g)return;
 host.append(node('h4','Trend Genesis · thirty indicator channels'),
  node('p',g.history_count+' observations · '+(g.first_day||'Unavailable')+' to '+(g.last_day||'Unavailable')+
   (g.history_capped?' · bounded history cap reached':'')+' · '+g.status.replaceAll('_',' ')),
  node('p',g.method),node('p','Source history SHA-256 '+g.source_history_sha256));
 labTable(host,['Retrospective outcome','Count'],Object.entries(g.event_counts));
 engineDetails(host,'Current indicator trajectory',part=>genesisTrajectory(part,g,g.current_trajectory));
 host.append(node('h4','Observed trend origins and early continuation'));
 if(!g.recent_events.length)host.append(node('p','No qualifying observed breakout in this history.'));
 for(const e of [...g.recent_events].reverse()){
  engineDetails(host,e.onset_day+' · '+e.direction+' · '+e.outcome.state.replaceAll('_',' '),part=>{
   labTable(part,['Prior support','Prior resistance','Outcome date','Directional return (%)','Max favorable (%)','Max adverse (%)'],
    [[e.prior_low,e.prior_high,e.outcome.end_day,e.outcome.directional_return_pct,e.outcome.max_favorable_pct,e.outcome.max_adverse_pct]]);
   part.append(node('h4','Pre-onset'),node('p','Five observations strictly before onset.'));
   genesisTrajectory(part,g,e.pre_onset);
   part.append(node('h4','Early continuation'),node('p',e.early_complete?'Complete observed phase.':'Only the observed part of this phase is available.'));
   genesisTrajectory(part,g,e.early_continuation);
  });
 }
 host.append(node('h4','Same-instrument historical matches'),node('p',g.candidate_count+' comparable phases. Lower distance means closer fixed-scale indicator trajectories, not higher future probability.'));
 const matchTable=(part,items)=>labTable(part,['Phase','Start','End','Direction','Distance','Common channels','Outcome','Outcome date','Directional return (%)'],
  items.map(m=>[m.phase,m.start_day,m.end_day,m.direction,m.distance,m.common_channels,m.outcome,m.outcome_end_day,m.directional_return_pct]));
 if(!g.matches.length)host.append(node('p','Insufficient comparable history with a fully observed earlier outcome.'));
 matchTable(host,g.matches);
 const best=Object.values(g.best_by_outcome||{});
 if(best.length){
  host.append(node('h4','Closest examples by outcome — includes failed and reversed trends'));
  matchTable(host,best);
 }
 const unique=new Map([...g.matches,...best].map(m=>[m.phase+':'+m.start_day,m]));
 for(const m of unique.values())engineDetails(host,m.start_day+' · '+m.phase+' · '+m.outcome,part=>genesisTrajectory(part,g,m.trajectory));
 for(const note of g.limitations||[])host.append(node('p',note));
}
function renderFundamentalEvidence(host,a){
 if(!a)return;
 host.append(node('h4','Reported history and reporting-period comparisons'),node('p',a.method));
 labTable(host,['Dataset','Latest facts','Missing units','Missing publication','Reporting periods','Sources'],
  Object.entries(a.coverage).map(([name,c])=>[name,c.facts,c.missing_unit,c.missing_publication,c.periods.join(', '),c.sources.join(', ')]));
 labTable(host,['Dataset','Metric','Current period','Previous period','Current','Previous','Unit','Absolute change','Change (%)','Status'],
  a.period_changes.map(x=>{const ambiguous=x.reason==='ambiguous_period_revision_or_source';return [x.dataset,x.metric,x.current.period,x.prior.period,ambiguous?null:x.current.value,ambiguous?null:x.prior.value,ambiguous?null:x.current.unit,x.absolute_change,x.change_pct,ambiguous?'Ambiguous revisions / sources ('+x.current_candidates+' / '+x.prior_candidates+')':x.reason??'Compatible reported facts'];}));
 labTable(host,['Valuation metric','Observations','Positive observations','Lower quartile','Median','Upper quartile','Status'],
  a.valuation_bands.map(x=>[x.metric,x.observations,x.positive_observations,x.low,x.median,x.high,x.reason??'Descriptive positive sample']));
 if(a.valuations.length)engineDetails(host,'Reported valuation history',part=>{
  const groups=new Map();
  for(const r of a.valuations){
   const key=JSON.stringify([r.metric,r.source,r.unit]);
   if(!groups.has(key))groups.set(key,[]);
   groups.get(key).push(r);
  }
  const grouped=[...groups.values()],chart=node('div',''),[label,pick]=dockChoice('Valuation series by source and unit',
   grouped.map(([r],i)=>[String(i),[r.metric,r.source,r.unit??'Unspecified unit'].join(' · ')]),'0');
  const draw=()=>{
   chart.replaceChildren();const group=grouped[Number(pick.value)];if(!group)return;
   const ordered=[...group].sort((a,b)=>a.day.localeCompare(b.day));
   if(!group[0].unit||ordered.some((r,i)=>i&&r.day===ordered[i-1].day)){
    chart.append(node('p','Chart unavailable: unspecified units or conflicting same-day observations. See the evidence table.'));return;
   }
   const r=group[0];dockNumericChart(chart,ordered,[[r.metric,x=>x.value]],[r.metric,r.unit,r.source,'acquisition order'].join(' · '));
  };
  pick.onchange=draw;part.append(label,chart);draw();
  labTable(part,['Metric','Acquired day','Reported value','Unit','Source','Revision'],
   a.valuations.map(x=>[x.metric,x.day,x.value,x.unit,x.source,x.version]));
 });
 if(a.recent_events.length)engineDetails(host,'Recent filing and acquisition event paths',part=>{
  part.append(node('p',a.recent_events.length+' of '+a.event_count+' retained retrospective event paths. Acquisition is not necessarily release.'));
  for(const event of a.recent_events){
   const p=engineDetails(part,event.event_day+' · '+event.kind+' · '+event.dataset,body=>{
    labTable(body,['Metric','Value','Unit','Period','Published','Acquired'],event.references.map(f=>[f.metric,f.value,f.unit,f.period,f.published_day,f.observed_at]));
    if(event.pre_event&&event.after.length)dockNumericChart(body,[event.pre_event,...event.after],[['Observed close',x=>x.close]],'Observed close before and after event · not a causal attribution');
    if(event.pre_event)labTable(body,['Prior observation','Close','Acquired'],[[event.pre_event.day,event.pre_event.close,event.pre_event.fetched_at]]);
    labTable(body,['Strictly later observation','Close','Change from prior (%)','Acquired'],event.after.map(x=>[x.day,x.close,x.relative_pct,x.fetched_at]));
    body.append(node('p',event.status));
   });
  }
 });
 host.append(node('p',a.history_fact_count+' retained historical facts · '+a.history_source_truncated.length+' source metric limits · '+a.report_truncated.length+' report metric limits.'));
}
function renderParticipationEvidence(host,v){
 if(!v.direction_groups)return;
 host.append(node('h4','Participation by observed close direction'),node('p',v.direction_method));
 dockEvidenceBars(host,v.direction_groups.map(x=>[x.direction.replace('_',' '),x.volume]),'Reported volume by close direction','reported volume');
 labTable(host,['Close direction','Observations','Known volume','Unknown volume','Reported volume'],v.direction_groups.map(x=>[x.direction,x.observations,x.known,x.missing,x.volume]));
}
function renderCycleEvidence(host,c){
 if(c.method)host.append(node('p',c.method));
 dockEvidenceBars(host,c.seasonality.map(x=>[x.bucket,x.mean_pct]),'Mean open-to-close return by calendar bucket','%');
 dockEvidenceBars(host,c.periodicity.map(x=>[String(x.lag),x.correlation]),'Return correlation by observation lag','Pearson r');
 labTable(host,['Bucket','Samples','Mean (%)','Median (%)','Minimum (%)','Maximum (%)','Std dev (%)','Positive','Zero','Negative','Sample state'],
  c.seasonality.map(x=>[x.bucket,x.count,x.mean_pct,x.median_pct,x.minimum_pct,x.maximum_pct,x.std_pct,x.positive,x.zero,x.negative,x.sample_state]));
 labTable(host,['Observation lag','Pairs','Correlation','State'],c.periodicity.map(x=>[x.lag,x.pairs,x.correlation,x.state]));
 if(Array.isArray(c.interval_durations)){
  host.append(node('h4','Calendar duration of observed return intervals'),
   node('p','Counts describe actual date gaps, not verified missing exchange sessions.'));
  dockEvidenceBars(host,c.interval_durations.map(x=>[String(x.calendar_days),x.count]),'Observed intervals by calendar duration','intervals');
  labTable(host,['Calendar days','Observed intervals'],c.interval_durations.map(x=>[x.calendar_days,x.count]));
 }
}
function renderRegimeEvidence(host,r,returnDistribution){
 if(r.method)host.append(node('p',r.method));
 dockReturnFrequency(host,returnDistribution);
 engineScalars(host,r);if(r.risk)engineDetails(host,'Observed range, bands and drawdown',part=>{
  const risk=r.risk;
  const extended=['current_drawdown_pct','current_underwater_observations','longest_underwater_observations',
   'ulcer_index_pct','downside_deviation_pct','lower_tail_5pct_boundary_return_pct','lower_tail_5pct_mean_return_pct','lower_tail_observations','return_observations'];
  engineScalars(part,Object.fromEntries(Object.entries(risk).filter(([key])=>!extended.includes(key))));
  if(Object.hasOwn(risk,'lower_tail_observations')){
   part.append(node('h4','Historical downside and recovery'),
    node('p','Observed close drawdowns and recovery duration count observations, not trading days. The lower tail is the worst ceil(5% of historical returns), with at least 20 observed intervals. It is not forecast VaR or expected shortfall.'));
   labTable(part,['Measure','Value'],[
    ['Current drawdown (%)',risk.current_drawdown_pct],['Current underwater observations',risk.current_underwater_observations],
    ['Longest underwater observations',risk.longest_underwater_observations],['Ulcer index (%)',risk.ulcer_index_pct],
    ['Downside deviation (%)',risk.downside_deviation_pct],['Lower-tail boundary return (%)',risk.lower_tail_5pct_boundary_return_pct],
    ['Lower-tail mean return (%)',risk.lower_tail_5pct_mean_return_pct],['Tail sample',risk.lower_tail_observations],
    ['Return observations',risk.return_observations]]);
  }
 });
 if(r.distribution)engineDetails(host,'Historical regime distribution',part=>engineScalars(part,r.distribution));
}
function renderFusionEvidence(host,f){
 if(f.method)host.append(node('p',f.method));
 labTable(host,['Independent engine','Evidence state'],Object.entries(f.engine_states||{}));
 if(f.historical_outcomes){
  dockEvidenceBars(host,Object.entries(f.historical_outcomes),'Observed Trend Genesis outcomes','events');
  labTable(host,['Observed Genesis outcome','Count'],Object.entries(f.historical_outcomes));
 }
 const joint=f.joint_observations;
 if(joint)engineDetails(host,'Matched-bar relationships',part=>{
  if(joint.method)part.append(node('p',joint.method));
  engineScalars(part,{version:joint.version,timeframe:joint.timeframe,first_day:joint.first_day,last_day:joint.last_day,
   observations:joint.observations,relative_volume_observations:joint.relative_volume_observations,
   financial_relationship_state:joint.financial_relationship_state});
  dockEvidenceBars(part,joint.relationships.map(r=>[r.left+' / '+r.right,r.correlation]),'Matched-bar correlation by measure pair','Pearson r');
  labTable(part,['Measure A','Measure B','Matched pairs','Pearson r','State'],joint.relationships.map(r=>[r.left,r.right,r.pairs,r.correlation??'Unavailable',r.state]));
  labTable(part,['Calendar bucket','Relative volume','Count','Up','Down','Flat','Mean return %','Mean range %','State'],
   joint.conditions.map(r=>[r.bucket,r.relative_volume_state,r.count,r.positive,r.negative,r.zero,r.mean_return_pct,r.mean_range_pct,r.state]));
 });

}
function monitorEvidenceState(monitor,item){
 if(!monitor||!item)return 'not_checked';
 if(item.state==='unavailable'||!item.result)return 'unavailable';
 if(item.state==='stale'||!monitor.current_day||item.checked_day!==monitor.current_day)return 'stale';
 if(monitor.state!=='running')return 'historical_monitor_not_running';
 return 'checked';
}
function engineItemMatchesScope(receipt,item){
 const scope=receipt?.scope;
 return receipt?.live===false&&receipt.execution_eligible===false&&item?.live===false&&item.execution_eligible===false&&
  ['daily','weekly','monthly'].includes(scope?.timeframe)&&[20,60,120].includes(scope?.window)&&
  item.timeframe===scope.timeframe&&item.window===scope.window&&
  Number.isInteger(item.observations)&&item.observations>=0&&item.observations<=scope.window&&
  ((item.observations===0&&item.as_of===null)||(item.observations>0&&typeof item.as_of==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(item.as_of)))&&
  typeof item.source_evidence_sha256==='string'&&/^[a-f0-9]{64}$/.test(item.source_evidence_sha256);
}
function engineReceiptMatchesContext(receipt,selected){
 if(!selected||receipt?.kind!==selected.kind||!Array.isArray(receipt.items)||!Array.isArray(selected.members))return false;
 const wanted=selected.engine_scope||{timeframe:'daily',window:120};
 if(receipt.scope?.timeframe!==wanted.timeframe||receipt.scope?.window!==wanted.window
    ||receipt.items.length!==selected.members.length||receipt.items.length>8)return false;
 const allowed=new Set(selected.members.map(x=>x.exchange+':'+x.symbol)),seen=new Set();
 for(const item of receipt.items){
  if(!engineItemMatchesScope(receipt,item))return false;
  const key=item.exchange+':'+item.symbol;
  if(!allowed.has(key)||seen.has(key))return false;
  seen.add(key);
 }
 return true;
}
function renderResearchMonitor(host,monitor,r){
 if(!monitor)return;
 const item=(Array.isArray(monitor.items)?monitor.items:[]).find(x=>x.id===r.instrument?.id);
 const evidenceState=monitorEvidenceState(monitor,item);
 const part=engineDetails(host,'Continuous stored-market research · '+evidenceState.replaceAll('_',' '),body=>{
  body.append(node('p','Server-owned stored-data sweep · '+monitor.state+' · no live tick certification · '+monitor.completed_sweeps+' completed sweep(s).'));
  labTable(body,['Measure','Value'],[['Current IST day',monitor.current_day],['Sweep day',monitor.sweep_day],['Last complete sweep day',monitor.last_sweep_day],['Last sweep',monitor.last_sweep],['Last cycle',monitor.last_cycle],['Retained instruments',monitor.retained],['Checked',monitor.counters?.checked],['Recomputed',monitor.counters?.recomputed],['Unchanged',monitor.counters?.unchanged],['Failed',monitor.counters?.failed]]);
  if(monitor.current_sweep){
   const current=monitor.current_sweep,last=monitor.last_completed_sweep;
   body.append(node('h4','Stored research sweep progress'));
   labTable(body,['Scope','IST day','State','Checked','Recomputed','Unchanged','Failed','Evicted'],[
    ['Current sweep',current.day,current.in_progress?'partial':'not in progress',current.counters?.checked,current.counters?.recomputed,current.counters?.unchanged,current.counters?.failed,current.counters?.evicted],
    ['Last completed sweep',last?.day??null,last?.state??'not completed',last?.counters?.checked??null,last?.counters?.recomputed??null,last?.counters?.unchanged??null,last?.counters?.failed??null,last?.counters?.evicted??null]]);
   body.append(node('p','Completed sweep means the catalog cursor reached its end; failed instruments and evicted receipts are counted separately.'));
  }
  if(!item){body.append(node('p','This instrument has not yet been checked in the current process.'));return;}
  if(evidenceState!=='checked')body.append(node('p','Historical or unavailable monitor receipt; do not treat its research values as current.'));
  labTable(body,['Measure','Value'],[['State',evidenceState],['Checked IST day',item.checked_day],['Last checked',item.checked_at],['Source day',item.result?.source_day],['Canonical daily report digest',item.result?.report_sha256],['Genesis state',item.result?.genesis_status],['Nearest historical distance',item.result?.nearest_match?.distance],['Nearest observed outcome',item.result?.nearest_match?.outcome],['Financial status',item.result?.financial_status],['Relative volume',item.result?.participation],['Cycle samples',item.result?.cycle_samples],['Regime',item.result?.regime]]);
  if(item.result?.engine_states)labTable(body,['Engine','State'],Object.entries(item.result.engine_states));
  body.append(node('p','The monitor uses a fixed daily 120-observation report and bounded Genesis history; it does not replace this panel’s selected timeframe or source. Receipts are process-local and may age until the next sweep.'));
 });
}
function dockEngineView(host,tool,receipt){
 const lab=dockCurrent(),panelID=host.closest('[data-panel]')?.dataset.panel;
 const panel=lab?.panels?.find(p=>p.id===panelID);
 const selected=panel?dockPanelContext(panel,lab):null;
 if(!DOCK_ENGINE_TOOLS.includes(tool)||!engineReceiptMatchesContext(receipt,selected)){
  host.append(node('p','Research evidence scope unavailable or inconsistent. Refresh this panel.'));return;
 }
 const items=receipt.items;if(!items.length){host.append(node('p','Select an instrument in this research context.'));return;}
 const [label,pick]=dockChoice('Research instrument',items.map((r,i)=>[String(i),r.exchange+':'+r.symbol]),'0'),out=node('div','');host.append(label,out);
 const render=()=>{const r=items[Number(pick.value)];if(!r)return;out.replaceChildren();
 out.append(node('p',r.timeframe+' · '+r.observations+' observations · as of '+(r.as_of||'Unavailable')+' · acquired '+(r.acquired_at||'Unavailable')),node('p','Source '+r.source+' · '+r.status+' · '+r.source_evidence_sha256));
 renderResearchMonitor(out,receipt.monitor,r);
 if(tool==='trend_engine'){engineScalars(out,r.trend);renderTrendGenesis(out,r.trend.genesis);}
 if(tool==='fundamental_engine'){
  out.append(node('p',r.financial.method));for(const [dataset,facts] of Object.entries(r.financial.groups)){out.append(node('h4',dataset));labTable(out,['Metric','Reported value','Unit','Period','Published','Acquired','Source'],facts.map(f=>[f.metric,f.value,f.unit,f.period,f.published_day,f.observed_at,f.source]));}
  labTable(out,['Ratio','Frequency','Value','Unit','Reason'],r.financial.ratios.map(x=>[x.metric,x.frequency,x.value,x.unit,x.reason]));if(!Object.keys(r.financial.groups).length)out.append(node('p','No reported financial facts available.'));
  renderFundamentalEvidence(out,r.financial.analysis);
 }
 if(tool==='participation_engine'){engineScalars(out,r.volume);labTable(out,['Close-price bin lower','Upper','Observed volume','Known','Missing'],r.volume.profile.map(b=>[b.lower,b.upper,b.volume,b.known,b.missing]));renderParticipationEvidence(out,r.volume);}
 if(tool==='cycle_engine')renderCycleEvidence(out,r.cycle);
 if(tool==='regime_engine')renderRegimeEvidence(out,r.regime,r.return_distribution);
 if(tool==='research_fusion'){engineScalars(out,r.fusion.evidence);engineScalars(out,r.fusion);renderFusionEvidence(out,r.fusion);out.append(node('p','Descriptive research only; missing evidence is not a neutral score.'));}
 out.append(dockButton('Export engine evidence',()=>dockDownload('greenbull-engine-evidence.json',JSON.stringify(r,null,2))));
 };pick.onchange=render;render();
}
"""

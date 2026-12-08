"""Authenticated desk GB AI read-only command interface."""
AI_HTML = """
<section id="gbPanel" hidden>
<div class="gb-ai-header"><h2>GB AI v5</h2><button id="gbClose" type="button" aria-label="Close GB AI">Close</button></div>
<p>Green Bull AI · Hey GB</p><p id="gbContext"></p>
<p>Read-only command assistant. AI model and voice activation are not connected. No microphone access.</p>
<form id="gbForm"><label>Command<input id="gbCommand" maxlength="160" autocomplete="off" required placeholder="Hey GB research"></label><label>History through (IST, optional)<input id="gbThroughDay" type="date"></label><button id="gbSubmit" type="submit">Ask GB</button></form>
<div class="gb-ai-quick"><button type="button" id="gbHelp">Help</button><button type="button" id="gbResearch">Research</button><button type="button" id="gbRisk">Risk</button><button type="button" id="gbBacktest">Backtest</button><button type="button" id="gbWalkforward">Walk-forward</button><button type="button" id="gbRegime">Regime &amp; data audit</button><button type="button" id="gbStructure">Liquidity &amp; mean reversion</button></div>
<article id="gbJournal"><h3>Analysis Journal · Self Evaluation</h3><p>Save a server-calculated historical rule snapshot, then evaluate observations strictly after the capture date. Not an AI forecast.</p><div class="gb-ai-quick"><button type="button" id="gbSaveAnalysis">Save selected instrument analysis</button><button type="button" id="gbLoadJournal">Load journal</button></div><div id="gbJournalResult" role="status"></div><article id="gbScorecard"><h4>Analysis Outcome Scorecard</h4><p>Descriptive evaluation of saved rules, not model prediction accuracy.</p><label><input id="gbAutoScore" type="checkbox"> Auto-refresh scorecard every 60 seconds while this panel is open and the tab is visible</label><p>Reads stored observations only; does not import data or monitor after logout.</p><div id="gbScorecardResult" role="status"></div></article></article><div id="gbResult" role="status" aria-live="polite"></div><article id="gbValidation" hidden><h3>AI Analysis Backtest Lab</h3><div id="gbValidationResult" role="status"></div></article>
</section>
"""
AI_CSS = """
#gbLauncher,#gbResearchOpen{background:#183c32;color:#a5e6cc;border-color:#367762}
#workspace.instrument-open>#gbLauncher{display:inline-block!important}
#gbPanel{background:#121d24;color:#e7f4ea;border:1px solid #367762}
.gb-ai-header{display:flex;align-items:center;justify-content:space-between;gap:12px}.gb-ai-header h2{margin:0;color:#80e2bc}
.gb-ai-quick{display:flex;gap:6px;flex-wrap:wrap}.gb-ai-quick button{font-size:13px}
#gbResult{overflow-wrap:anywhere}#gbResult p{margin:8px 0}#gbResult ul{padding-left:22px}#gbValidation{border:1px solid #367762;border-radius:8px;padding:12px;margin-top:12px}#gbValidationResult{overflow-wrap:anywhere}.gb-replay-scroll{overflow-x:auto;max-width:100%}.gb-replay-scroll table{border-collapse:collapse;width:100%;font-size:12px}.gb-replay-scroll th,.gb-replay-scroll td{padding:7px;text-align:left;border-bottom:1px solid #394052;white-space:nowrap}
"""
AI_JS = r"""
let gbRevision=0,gbJournalRevision=0,gbScoreRequest=0,gbScoreTimer=null;
function journalActive(gen,rev){return gen===epoch&&rev===gbJournalRevision&&!$('gbPanel').hidden&&!$('workspace').hidden;}
function journalEntry(p){return p.exchange+' '+p.symbol+' · '+p.rule.signal+' · evidence '+p.rule.as_of+' · captured '+p.recorded_day;}
function stopScoreTimer(){
 if(gbScoreTimer!==null){clearTimeout(gbScoreTimer);gbScoreTimer=null;}
}
function scheduleScorecard(gen,rev){
 stopScoreTimer();
 if(!journalActive(gen,rev)||!$('gbAutoScore').checked)return;
 gbScoreTimer=setTimeout(()=>{
  gbScoreTimer=null;
  if(!journalActive(gen,rev)||!$('gbAutoScore').checked)return;
  if(document.hidden){scheduleScorecard(gen,rev);return;}
  loadScorecard(gen,rev);
 },60000);
}
async function loadScorecard(gen,rev){
 if(!journalActive(gen,rev))return;
 stopScoreTimer();
 const request=++gbScoreRequest,active=()=>journalActive(gen,rev)&&request===gbScoreRequest;
 const host=$('gbScorecardResult');host.textContent='Evaluating saved outcomes…';
 try{
  const data=await api('/api/workspace/gb-ai/scorecard');
  if(!active())return;
  if(data.execution_eligible!==false||data.point_in_time_verified!==false||data.scope!=='latest_100_saved')throw Error('Invalid scorecard scope');
  host.replaceChildren(node('p','Latest saved entries · '+data.evaluated_at+(data.truncated?' · truncated to 100':'')));
  const grid=node('div','');grid.className='research-grid';
  for(const [label,value] of [['Saved entries',data.counts.saved],['Pending outcomes',data.counts.pending],['Completed outcomes',data.counts.completed],['Active long periods',data.counts.active],['Cash abstentions',data.counts.cash],['Profitable active',data.counts.profitable_active],['Nonprofitable active',data.counts.nonprofitable_active],['Active profitability %',data.active_profit_rate_pct],['Mean rule return %',data.mean_rule_return_pct],['Mean excess return (pp)',data.mean_excess_return_pp]]){
   const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',value??'Unavailable'));grid.append(box);
  }
  host.append(grid);
  for(const warning of data.limitations)host.append(node('p',warning));
 }catch(e){if(active())host.textContent=e.message;}
 finally{if(active())scheduleScorecard(gen,rev);}
}
$('gbAutoScore').onchange=()=>{
 if(!$('gbAutoScore').checked){stopScoreTimer();return;}
 if(journalActive(epoch,gbJournalRevision)&&!document.hidden)loadScorecard(epoch,gbJournalRevision);
 else scheduleScorecard(epoch,gbJournalRevision);
};
async function loadJournal(){
 const gen=epoch,rev=++gbJournalRevision,host=$('gbJournalResult');host.textContent='Loading journal…';
 loadScorecard(gen,rev);
 try{
  const data=await api('/api/workspace/gb-ai/journal');
  if(!journalActive(gen,rev))return;
  if(data.execution_eligible!==false)throw Error('Invalid journal scope');
  host.replaceChildren(node('p',data.items.length+' saved entries'+(data.truncated?' (latest 100)':'')));
  for(const entry of data.items){
   const card=node('article','');card.append(node('p',journalEntry(entry)),node('p','Rule: '+entry.rule.rule+' · '+entry.evidence_count+' evidence observations'));
   const btn=node('button','Evaluate outcome');btn.type='button';btn.onclick=async()=>{
    if(!journalActive(gen,rev))return;
    btn.disabled=true;out.textContent='Checking subsequent observations…';
    try{
     const r=await api('/api/workspace/gb-ai/journal/evaluate',{entry_id:entry.entry_id});
     if(!journalActive(gen,rev))return;
     if(r.execution_eligible!==false||r.entry.entry_id!==entry.entry_id)throw Error('Invalid evaluation scope');
     const v=r.outcome;out.replaceChildren(node('p',v.status.replaceAll('_',' ')+' · '+v.observed_count+'/'+v.required_count+' observations'));
     if(v.metrics)out.append(node('p',v.entry_day+' → '+v.exit_day+' · rule '+v.metrics.rule_return_pct+'% · comparator '+v.metrics.benchmark_return_pct+'%'));
     for(const warning of v.limitations)out.append(node('p',warning));
    }catch(e){if(journalActive(gen,rev))out.textContent=e.message;}
    finally{btn.disabled=false;}
   };
   const out=node('div','');card.append(btn,out);host.append(card);
  }
 }catch(e){if(journalActive(gen,rev))host.textContent=e.message;}
}
$('gbLoadJournal').onclick=()=>{$('gbSaveAnalysis').disabled=!instrumentSelection||!!$('gbThroughDay').value;loadJournal();};
$('gbSaveAnalysis').onclick=async()=>{
 if(!instrumentSelection||$('gbThroughDay').value||$('gbPanel').hidden||$('workspace').hidden)return;
 const gen=epoch,rev=++gbJournalRevision,selection={...instrumentSelection},host=$('gbJournalResult');
 stopScoreTimer();$('gbAutoScore').checked=false;
 $('gbSaveAnalysis').disabled=true;$('gbScorecardResult').replaceChildren();host.textContent='Saving historical evidence…';
 try{
  const p=await api('/api/workspace/gb-ai/journal',selection);
  if(!journalActive(gen,rev))return;
  if(p.execution_eligible!==false||p.symbol!==selection.symbol||p.exchange!==selection.exchange)throw Error('Invalid saved snapshot');
  host.textContent=(p.already_recorded?'First snapshot already saved today: ':'Saved: ')+journalEntry(p);
 }catch(e){if(journalActive(gen,rev))host.textContent=e.message;}
 finally{if(journalActive(gen,rev))$('gbSaveAnalysis').disabled=!instrumentSelection||!!$('gbThroughDay').value;}
};
function clearGBValidation(){$('gbValidation').hidden=true;$('gbValidationResult').replaceChildren();}
function drawGBValidation(v){
 const host=$('gbValidationResult');host.replaceChildren();$('gbValidation').hidden=false;
 if(v.live!==false||v.execution_eligible!==false||v.point_in_time_verified!==false)throw Error('Invalid validation scope');
 host.append(node('p','Fixed rule: '+v.rule),node('p','SMA20 > SMA50 and Kaufman ER14 ≥ 0.30; next observed open to open, '+v.horizon_observations+' observations; illustrative '+v.cost_bps_per_side+' bps per side.'));
 if(v.status==='insufficient_history')host.append(node('p','Insufficient history · at least 81 stored observations required. No performance estimated.'));
 else{
  host.append(node('p','Non-overlapping periods: '+v.sample_count+' · Active long periods: '+v.active_count));
  const metrics=node('div','');metrics.className='research-grid';
  for(const [key,label] of [['strategy_return_pct','Rule net return %'],['benchmark_return_pct','Always-long rolling benchmark %'],['excess_return_pp','Excess return (pp)'],['endpoint_drawdown_pct','Endpoint drawdown %'],['active_win_rate_pct','Active win rate %']]){
   const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',v.metrics[key]??'Unavailable'));metrics.append(box);
  }
  host.append(metrics);
  host.append(node('h4','Transaction cost sensitivity · unchanged signals'));
  for(const s of v.cost_sensitivity)host.append(node('p',s.cost_bps_per_side+' bps/side · Rule '+s.rule_return_pct+'% · Rolling benchmark '+s.benchmark_return_pct+'%'));
  const wrap=node('div','');wrap.className='gb-replay-scroll';const table=node('table',''),head=node('thead',''),hr=node('tr',''),body=node('tbody','');
  const cols=[['signal_day','Signal date'],['entry_day','Entry open'],['exit_day','Exit open'],['signal','Rule'],['efficiency_ratio14','ER14'],['net_return_pct','Rule net %'],['benchmark_return_pct','Benchmark %'],['strategy_index','Rule index'],['benchmark_index','Benchmark index']];
  for(const [,label] of cols)hr.append(node('th',label));head.append(hr);
  for(const p of v.periods){const row=node('tr','');for(const [key] of cols)row.append(node('td',p[key]??'Unavailable'));body.append(row);}
  table.append(head,body);wrap.append(table);host.append(wrap);
 }
 for(const warning of v.limitations)host.append(node('p',warning));
}
function drawGBBootstrap(host,b){
 host.append(node('h4','Monte Carlo · historical block resampling'));
 if(!b){host.append(node('p','Unavailable until walk-forward history is sufficient.'));return;}
 host.append(node('p','Completed test periods: '+b.sample_periods+' · Minimum: '+b.minimum_periods+' · '+b.paths+' scenarios · block length '+b.block_periods+' periods'));
 if(b.status!=='historical_resampling')host.append(node('p','Simulation unavailable: '+b.status.replaceAll('_',' ')));
 else{
  const fields=[['return_p05_pct','Return P5 %'],['return_p50_pct','Return median %'],['return_p95_pct','Return P95 %'],['excess_p05_pp','Excess return P5 (pp)'],['excess_p95_pp','Excess return P95 (pp)'],['drawdown_p95_pct','Endpoint drawdown P95 %'],['loss_path_pct','Historical resampled loss paths %'],['outperform_path_pct','Historical resampled outperforming paths %']];
  const grid=node('div','');grid.className='research-grid';
  for(const [key,label] of fields){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',b.metrics[key]??'Unavailable'));grid.append(box);}
  host.append(grid);
 }
 for(const warning of b.limitations)host.append(node('p',warning));
}
function drawGBWalkforward(v){
 const host=$('gbValidationResult');host.replaceChildren();$('gbValidation').hidden=false;
 if(v.live!==false||v.execution_eligible!==false||v.point_in_time_verified!==false)throw Error('Invalid walk-forward scope');
 host.append(node('h4','Chronological walk-forward'),node('p','Stored observations: '+v.history_count+' / cap '+v.history_cap),
  node('p','ER threshold candidates: '+v.thresholds.join(', ')+' · '+v.train_periods+' training periods · '+v.embargo_periods+' embargo · '+v.test_periods+' test periods per fold · '+v.horizon_observations+' observations/period · '+v.cost_bps_per_side+' illustrative bps per side'));
 if(v.status==='insufficient_history')host.append(node('p','Insufficient history · at least '+v.minimum_history+' observations required. No performance estimated.'));
 else{
  const metrics=node('div','');metrics.className='research-grid';
  for(const [key,label] of [['tested_periods','Test periods'],['active_periods','Active periods'],['net_return_pct','Test-only net return %'],['benchmark_return_pct','Rolling always-long test benchmark %'],['excess_return_pp','Excess return (pp)'],['endpoint_drawdown_pct','Endpoint drawdown %'],['active_win_rate_pct','Active win rate %']]){
   const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',v.metrics[key]??'Unavailable'));metrics.append(box);
  }
  const counts=v.metrics.fold_counts;
  host.append(metrics,node('h4','Test folds versus rolling benchmark'),
   node('p','Ahead: '+counts.ahead+' · Tied: '+counts.tied+' · Behind: '+counts.behind));
  const wrap=node('div','');wrap.className='gb-replay-scroll';const table=node('table',''),head=node('thead',''),hr=node('tr',''),body=node('tbody','');
  const cols=[['train_start','Train signal start'],['train_end','Train exit'],['test_signal_start','Test signal start'],['test_entry_start','Test entry'],['test_end','Test exit'],['threshold','Frozen ER threshold'],['active_periods','Active periods'],['train_return_pct','Train net %'],['test_return_pct','Test net %'],['benchmark_return_pct','Test benchmark %'],['excess_return_pp','Excess (pp)'],['benchmark_comparison','Versus benchmark']];
  for(const [,label] of cols)hr.append(node('th',label));head.append(hr);
  for(const f of v.folds){const row=node('tr','');for(const [key] of cols)row.append(node('td',f[key]??'Unavailable'));body.append(row);}
  table.append(head,body);wrap.append(table);host.append(wrap);
 }
 drawGBBootstrap(host,v.bootstrap);
 for(const warning of v.limitations)host.append(node('p',warning));
}
function resetGB(){
 gbRevision++;gbJournalRevision++;gbScoreRequest++;stopScoreTimer();$('gbAutoScore').checked=false;$('gbScorecardResult').replaceChildren();$('gbJournalResult').replaceChildren();$('gbSaveAnalysis').disabled=true;clearGBValidation();$('gbPanel').hidden=true;$('gbForm').reset();$('gbResult').replaceChildren();$('gbContext').textContent='';$('gbSubmit').disabled=false;
}
function openGB(){
 if($('workspace').hidden)return;
 resetGB();$('gbPanel').hidden=false;
 const c=instrumentSelection;
 $('gbSaveAnalysis').disabled=!c;
 $('gbContext').textContent=c?'Instrument context: '+c.exchange+' '+c.symbol:'Desk context · use an exact exchange:symbol';
 $('gbCommand').value=c?'Hey GB research':'Hey GB';
 $('gbPanel').scrollIntoView({block:'start'});$('gbCommand').focus();
}
$('gbLauncher').onclick=openGB;
$('gbResearchOpen').onclick=openGB;
$('gbBacktestOpen').onclick=()=>{openGB();$('gbCommand').value='Hey GB backtest';$('gbForm').requestSubmit();};
$('gbClose').onclick=resetGB;
for(const [id,cmd] of [['gbHelp','Hey GB help'],['gbResearch','Hey GB research'],['gbRisk','Hey GB risk'],['gbBacktest','Hey GB backtest'],['gbWalkforward','Hey GB walkforward'],['gbRegime','Hey GB regime'],['gbStructure','Hey GB structure']])$(id).onclick=()=>{$('gbCommand').value=cmd;$('gbForm').requestSubmit();};
$('gbThroughDay').oninput=()=>{
 $('gbSaveAnalysis').disabled=!instrumentSelection||!!$('gbThroughDay').value;
 $('gbCommand').oninput();
};
$('gbCommand').oninput=()=>{gbRevision++;clearGBValidation();$('gbResult').replaceChildren();$('gbSubmit').disabled=false;};
$('gbForm').onsubmit=async e=>{
 e.preventDefault();if($('workspace').hidden||$('gbPanel').hidden)return;
 const gen=epoch,rev=++gbRevision,context=instrumentSelection?{...instrumentSelection}:null;
 clearGBValidation();$('gbSubmit').disabled=true;$('gbResult').textContent='Checking stored evidence…';
 try{
  const query={command:$('gbCommand').value,context};
  if($('gbThroughDay').value)query.through_day=$('gbThroughDay').value;
  const r=await api('/api/workspace/gb-ai/command',query);
  if(gen!==epoch||rev!==gbRevision||$('gbPanel').hidden||JSON.stringify(context)!==JSON.stringify(instrumentSelection))return;
  if(r.brand!=='GB AI'||r.mode!=='deterministic_read_only'||r.model_connected!==false||r.voice_enabled!==false||r.live!==false||r.execution_eligible!==false)throw Error('Unexpected command response');
  const result=$('gbResult');result.replaceChildren(node('p',r.message));
  if(r.instrument)result.append(node('p',r.instrument.exchange+' '+r.instrument.symbol));
  if(r.source)result.append(node('p','Source: '+r.source+' · As of: '+(r.as_of||'Unavailable')));
  if(r.through_day)result.append(node('p','Stored observations through '+r.through_day+' (IST). Later revisions excluded.'));
  if(r.fetched_at)result.append(node('p','Fetched: '+r.fetched_at));
  if(r.evidence.length){const list=node('ul','');for(const v of r.evidence)list.append(node('li',v.label+': '+(v.value??'Unavailable')));result.append(list);}
  if(r.rule_analysis)result.append(node('p','Historical rule state (not an order): '+r.rule_analysis.signal+' · ER14 '+r.rule_analysis.efficiency_ratio14+' · '+r.rule_analysis.as_of));
  if(r.quant_features){
   result.append(node('h3','Quant X-Ray · v4-derived features'),node('p','Observation-based historical statistics, not annualized. No statistical significance or trade recommendation implied.'));
   const fields=[['variance_ratio5_60','5-step variance ratio (60 returns)'],['trend90_r2','Log trend R² (90 observations)'],['trend90_log_slope_pct','Log trend slope % per observation (90 observations)'],['true_range_ratio10_50','True range mean ratio 10/50'],['contracting_ranges30','Three consecutive 10-observation ranges contracting'],['downside_deviation60_pct','Downside deviation % (60 returns, zero target)']];
   const grid=node('div','');grid.className='research-grid';
   for(const [key,label] of fields){const box=node('div','');box.className='research-metric';const value=r.quant_features[key];box.append(node('span',label),node('strong',value===true?'Yes':value===false?'No':value??'Unavailable'));grid.append(box);}
   result.append(grid);
  }
  if(r.regime_analysis){
   const v=r.regime_analysis,q=v.quality;
   if(v.scope!=='instrument_only'||v.live!==false||v.execution_eligible!==false)throw Error('Invalid regime scope');
   result.append(node('h3','Instrument Regime · v4-derived'),node('p',v.regime??'Insufficient history · minimum 120 observations'),node('p','Sample: '+q.observations+' / '+v.history_cap+' observations · '+(q.first_day??'Unavailable')+' to '+(q.last_day??'Unavailable')));
   const grid=node('div','');grid.className='research-grid';
   const fields=[['Calendar age (days)',q.calendar_age_days],['Gaps > 7 calendar days',q.gaps_over_7_calendar_days],['Close moves ≥ 20%',q.close_jumps_ge_20_pct],['Missing volume',q.missing_volume],['Zero volume',q.zero_volume]];
   if(v.metrics){const m=v.metrics;fields.push(['MA window (observations)',m.ma_window],['Above MA',m.above_ma?'Yes':'No'],['MA',m.ma],['Shifted SMA50 change %',m.slope50_pct],['20-return log volatility %',m.log_vol20_pct],['Median log volatility %',m.log_vol_median_pct],['70th percentile log volatility %',m.log_vol_p70_pct],['Sample peak drawdown %',m.drawdown_from_sample_peak_pct]);}
   for(const [label,value] of fields){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',value??'Unavailable'));grid.append(box);}
   result.append(node('h4','Historical Data Quality Audit'),node('p',q.review_required?'Review flags present · inspect source before interpreting regime.':'No configured review flags in the available sample; completeness not verified.'),grid);
   for(const warning of v.limitations)result.append(node('p',warning));
  }
  if(r.structure_analysis){
   const v=r.structure_analysis,m=v.metrics;
   if(v.live!==false||v.execution_eligible!==false||!['v5_structure_v1','v5_structure_v2'].includes(v.version)||
      (v.version==='v5_structure_v2'&&(typeof v.observation_sha256!=='string'||! /^[a-f0-9]{64}$/.test(v.observation_sha256))))throw Error('Invalid structure scope');
   result.append(node('h3','Liquidity & Mean Reversion · v4-derived'),node('p','Sample: '+v.observations+' stored observations'));
   if(v.version==='v5_structure_v2')result.append(node('p','Observation SHA-256 '+v.observation_sha256));
   const grid=node('div','');grid.className='research-grid';
   const fields=[['Amihud proxy (×10⁹, 60 returns)',m.amihud60_scaled],['Mean close × volume proxy (60)',m.mean_turnover_proxy60],['Volume mean ratio 5/50',m.volume_ratio5_50],['OU regression beta (60)',m.ou_beta60],['Fitted half-life (observations)',m.ou_half_life_observations],['Log EMA50 deviation',m.ema50_log_deviation],['Centered deviation z-score',m.ema50_deviation_z]];
   for(const [label,value] of fields){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',value??'Unavailable'));grid.append(box);}
   result.append(grid,node('p',v.quality.review_required?'Data quality review flags present.':'Session coverage and corporate actions not verified.'));
   for(const warning of v.limitations)result.append(node('p',warning));
  }
  if(r.validation)drawGBValidation(r.validation);
  if(r.walkforward)drawGBWalkforward(r.walkforward);
  for(const warning of r.limitations||[])result.append(node('p',warning));
  if(r.task==='help'||r.task==='unsupported'){const list=node('ul','');for(const cmd of r.commands)list.append(node('li',cmd));result.append(list);}
 }catch(e){if(gen===epoch&&rev===gbRevision){clearGBValidation();$('gbResult').textContent=e.message;}}
 finally{if(gen===epoch&&rev===gbRevision)$('gbSubmit').disabled=false;}
};
"""

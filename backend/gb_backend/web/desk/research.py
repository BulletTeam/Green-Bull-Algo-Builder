"""The authenticated research panel shares Instrument Home's chart renderer."""
HTML = """
<div class="desk-panel" id="deskResearch" role="region" aria-labelledby="labHeading">
<header class="desk-panel-head"><h3 id="labHeading">Research Workspace</h3></header>
<form id="labForm"><label>Exchange<select id="labExchange"><option>NSE</option><option>BSE</option><option value="INDEX">Index-minute archive</option></select></label>
<label>Catalog symbol<input id="labSymbol" required maxlength="40" autocapitalize="characters"></label>
<label>Timeframe<select id="labTimeframe"><option value="daily">Daily</option><option value="weekly">Completed weeks</option></select></label>
<label>Observations<select id="labWindow"><option>20</option><option>60</option><option selected>120</option></select></label>
<button>Run research</button></form><p id="labIndexHint" hidden>Index archive keys: N50, BN, FIN, SEN. The window covers calendar days ending at the last stored session.</p><p id="labStatus" role="status"></p>
<div id="labChart"></div><output id="labCursor"></output><div id="labPanels"></div>
</div>
"""

CSS = """
#deskResearch{grid-column:1/-1;min-width:0}#labForm{display:flex;align-items:end;flex-wrap:wrap;gap:8px}
#labForm label{flex:1 1 8rem;min-width:0}#labForm input,#labForm select{width:100%;box-sizing:border-box}
#labPanels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,20rem),1fr));gap:8px;align-items:start}
#labPanels details{padding:10px;margin:0;min-width:0;overflow-wrap:anywhere}#labPanels summary{cursor:pointer;font-weight:600}
#labPanels .evidence-scroll{overflow:auto;max-height:22rem}#labPanels table{font-variant-numeric:tabular-nums}
#labPanels th,#labPanels td{padding:5px;text-align:left}#labChart svg{display:block;width:100%;max-height:16rem}#labChart .gb-chart-plot svg{max-height:none}
#labCursor{display:block;margin-bottom:10px}#labStatus{overflow-wrap:anywhere}
"""

JS = """
let labRequest=0,labStoredRenderer=null;
function clearLab(reset=false){
 labRequest++;labStoredRenderer?.dispose();labStoredRenderer=null;
 for(const id of ['labStatus','labChart','labCursor','labPanels'])$(id).replaceChildren();
 if(reset){$('labForm').reset();labSourceControls();}
}
function labPanel(title,note){
 const details=node('details','');details.className='research-card';
 details.append(node('summary',title),node('p',note));$('labPanels').append(details);return details;
}
function labTable(panel,headers,rows){
 if(!rows.length)return;
 const table=node('table',''),head=table.createTHead().insertRow();
 for(const label of headers){const th=node('th',label);th.scope='col';head.append(th);}
 const body=table.createTBody();
 for(const values of rows){
  const row=body.insertRow();
  for(const value of values)row.insertCell().textContent=value??'Unavailable';
 }
 const scroll=node('div','');scroll.className='evidence-scroll';scroll.append(table);panel.append(scroll);
}
function labSourceControls(){
 const index=$('labExchange').value==='INDEX';
 $('labIndexHint').hidden=!index;
 const options=(id,choices)=>$(id).replaceChildren(...choices.map(([label,value])=>new Option(label,value)));
 options('labTimeframe',index?[['1 minute','intraday']]:[['Daily','daily'],['Completed weeks','weekly']]);
 options('labWindow',index?[[5,5],[10,10],[20,20]]:[[20,20],[60,60],[120,120]]);
 $('labWindow').value=index?'5':'120';
}
$('labExchange').onchange=()=>{clearLab();labSourceControls();};
function renderLab(r){
 if(r.timeframe==='intraday'){
  $('labStatus').textContent=[r.symbol,r.source,r.observations+' stored minutes',r.sessions+' observed sessions',
    r.first&&r.first+' to '+r.last+' IST'].filter(Boolean).join(' · ');
  const host=$('labChart');host.replaceChildren();
  const selector=document.createElement('select');selector.setAttribute('aria-label','Stored chart timeframe');
  for(const tf of DESK_CHART_TIMEFRAMES)selector.append(new Option(tf===3600?'1H':tf/60+'m',String(tf)));
  const plot=node('div','');host.append(selector,plot);
  labStoredRenderer=new DeskCandleChart(plot);labStoredRenderer.updateStoredMinutes(r);
  selector.onchange=()=>labStoredRenderer?.setTimeframe(Number(selector.value));
  $('labCursor').textContent='Latest '+(r.chart_minutes?.length||0)+' stored minute observations · source '+r.source+' · no live mapping';
  const time=labPanel('Time & Cycle','Observed one-minute open-to-close returns grouped into half-hour IST buckets. Each observed minute counts once. The candle chart uses up to 480 stored minutes, with local timeframe switching. Calendar completeness and original provider identity are unverified. Multiple comparisons and uneven samples limit inference.');
  time.open=true;
  labTable(time,['Bucket (IST)','Sample','Mean (%)','Minimum (%)','Maximum (%)'],r.buckets.map(b=>[b.start,b.count,b.mean_pct,b.min_pct,b.max_pct]));
  const replay=r.stress_replay;
  if(replay){
   const stress=labPanel('Historical price stress replay','Archive only · observed 1/5 minute bucket returns, nominal session, warning 0.75%, critical 1.50%. Gaps are unavailable for the affected window; source coverage unverified. Not a live alert or protection action.');
   labTable(stress,['Sample classification','Count'],Object.entries(replay.counts));
   labTable(stress,['Time (IST)','Direction','Severity','Observed return (%)','Minute buckets'],replay.events.map(e=>[new Date(e.last_ms).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}),e.direction,e.state,e.return_pct,e.minutes]));
  }
  return;
 }
 const quality=r.quality, id=r.instrument;
 $('labStatus').textContent=[r.exchange+' '+r.symbol,id?.isin??r.status.replaceAll('_',' '),
   r.source.replaceAll('_',' '),r.timeframe,quality.observations+' observations',
   quality.first_day&&quality.first_day+' to '+quality.last_day,
   quality.calendar_age_days!==null&&quality.calendar_age_days+' days since last observation'].filter(x=>x!==null&&x!==false).join(' · ');
 if(!id)return;
 researchChart(r.bars,$('labChart'),$('labCursor'),r.timeframe);
 const t=r.technical;
 const trend=labPanel('Technical & Trend Genesis','Support and resistance use the previous 20 observed lows and highs. The closing price tests that range. SMA uses closing prices and Wilder RSI uses 14 changes. The 90-observation trend fits log closes by least squares.');
 labTable(trend,['Measure','Value'],[
  ['Prior support',t.prior20_low],['Prior resistance',t.prior20_high],['Closing breakout',t.breakout],
  ['5-observation momentum (%)',t.change_5_observations_pct],['SMA 20',t.sma20],['SMA 50',t.sma50],['RSI 14',t.rsi14],
  ['Log trend slope (% per observation)',t.trend90_log_slope_pct],['Log trend R²',t.trend90_r2]]);
 const financial=labPanel('Fundamental & Financial','Latest stored value for each metric and reporting frequency. Period end, acquisition and publication can differ. Provider-native statement units are shown only when known.');
 if(!r.financial.length)financial.append(node('p','No stored financial or ownership facts for this instrument.'));
 labTable(financial,['Dataset','Metric','Value','Unit','Period','Published','Observed','Source','Revision'],r.financial.map(f=>[f.dataset,f.metric,f.value,f.unit,f.period,f.published_day,f.observed_at,f.source,f.version]));
 const v=r.volume,liquidity=labPanel('Volume & Liquidity','Relative volume divides the latest 5-observation mean by the 50-observation mean. The profile assigns each bar’s reported volume to its closing-price bin. Trade-level volume at price, order flow and market depth are unavailable.');
 labTable(liquidity,['Measure','Value'],[['5/50 relative volume',v.volume_ratio5_50],['Mean close × volume (60)',v.mean_turnover_proxy60],
  ['Amihud proxy × 10⁹ (60)',v.amihud60_scaled],['Missing volume',v.missing],['Observed zero volume',v.zero]]);
 labTable(liquidity,['Lower price','Upper price','Known bars','Unknown bars','Observed volume'],v.profile.map(b=>[b.lower,b.upper,b.known,b.missing,b.volume]));
 const time=labPanel('Time & Cycle','Buckets summarize observed open-to-close changes by weekday (daily) or month of the last observation (weekly). Return autocorrelation uses paired observation lags with at least 10 pairs. Gaps, short samples and multiple comparisons limit interpretation. For minute distributions, select the index-minute archive and its exact index key.');
 labTable(time,['Bucket','Sample','Mean change (%)'],r.time.seasonality.map(b=>[b.bucket,b.count,b.mean_pct]));
 labTable(time,['Lag','Pairs','Correlation'],r.time.periodicity.map(b=>[b.lag,b.pairs,b.correlation]));
 const vol=r.volatility,dist=vol.distribution;
 const regime=labPanel('Volatility & Regime','Realized volatility uses the sample deviation of 20 observed returns. Expansion uses the mean true-range ratio over 10 and 50 observations. Regime and rolling log-volatility percentiles require 120 observations. Contract-matched implied volatility is unavailable.');
 labTable(regime,['Measure','Value'],[['Realized volatility per observation (%)',vol.realized20_pct],
  ['Range expansion / contraction (10/50)',vol.range_ratio10_50],['Regime',vol.regime],
  ['Rolling log-volatility median (%)',dist?.log_vol_median_pct],['Rolling log-volatility P70 (%)',dist?.log_vol_p70_pct]]);
 const fusion=labPanel('Master Research Fusion','Independent readings from the selected observations and the latest available financial facts. Sample windows and filing dates differ. Session coverage and corporate actions are unverified.');
 fusion.open=true;
 const e=r.fusion.evidence;
 labTable(fusion,['Evidence','Reading'],[['Closing breakout',e.technical],['Financial facts available',e.financial],
  ['Relative volume (5/50)',e.volume],['Seasonality buckets',e.time],['Realized volatility (%)',e.volatility]]);
 if(r.fusion.price_volume)fusion.append(node('p',r.fusion.price_volume));
 fusion.append(node('p',r.fusion.available+' of 5 readings available · '+r.fusion.seasonal_samples+' seasonality observations.'));
 if(r.fusion.regime)fusion.append(node('p','Historical regime: '+r.fusion.regime));
 if(r.fusion.financial_datasets.length)fusion.append(node('p','Financial coverage: '+r.fusion.financial_datasets.join(', ')));
}
$('labForm').oninput=()=>clearLab();
$('labForm').onsubmit=async event=>{
 event.preventDefault();if($('workspace').hidden)return;
 clearLab();const request=labRequest,gen=epoch;
 const selection={symbol:$('labSymbol').value.trim().toUpperCase(),exchange:$('labExchange').value,timeframe:$('labTimeframe').value,window:Number($('labWindow').value)};
 $('labStatus').textContent='Loading stored research…';
 try{
  const r=await api('/api/workspace/research',selection);
  if(request!==labRequest||gen!==epoch)return;
  if(r.symbol!==selection.symbol||r.exchange!==selection.exchange||r.timeframe!==selection.timeframe||r.window!==selection.window||r.live!==false||r.execution_eligible!==false)throw Error('Invalid research context');
  renderLab(r);
 }catch(error){if(request===labRequest&&gen===epoch){clearLab();$('labStatus').textContent=error.message;}}
};
$('researchLabOpen').onclick=()=>{
 if(!instrumentSelection||$('workspace').hidden)return;
 const {exchange,symbol}=instrumentSelection;backToWorkspace();
 $('labExchange').value=exchange;labSourceControls();$('labSymbol').value=symbol;$('labForm').requestSubmit();
 $('deskResearch').scrollIntoView({block:'start'});$('labSymbol').focus({preventScroll:true});
};
"""

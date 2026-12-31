"""Owner-configured daily, reviewed weekly and retained equity minute rules using the PostgreSQL scan worker."""
HTML=r"""<details class="card" id="quantConfiguredAlerts"><summary>Configure retained market alerts</summary>
<p>Exact owner rules on completed retained equity sessions. Conditions are checked using the shared scanner; no tick alerts, orders, automatic trades or external channel guarantee. Daily rules cover a completed reviewed session. Weekly rules require the preceding complete reviewed week and contiguous qualified history, never the current week. Retained equity 1-minute price/volume rules use only the exact latest provider-final completed minute of the current reviewed day, require a complete elapsed grid, never use tick/live data or index/indicator values, and check on the existing periodic sweep (not every minute). Crosses require adjacent minutes in the same span. At most one positive notice per rule/day or week; disabled rules stop future evaluations.</p>
<form id="quantConfiguredAlertForm"><fieldset disabled><legend>New rule</legend>
<label>Name <input name="name" maxlength="100" required></label>
<label>Exchange <select name="exchange"><option>NSE</option><option>BSE</option></select></label>
<label>Exact symbol <input name="symbol" maxlength="40" required autocomplete="off"></label>
<label>Timeframe <select name="timeframe"><option value="daily">Completed daily session</option><option value="weekly">Completed reviewed week</option><option value="intraday">Retained equity 1-minute price/volume</option></select></label>
<label>Field / indicator <select name="field"><option value="close">Close price</option><option value="open">Open price</option><option value="high">High price</option><option value="low">Low price</option><option value="volume">Observed volume</option><option value="sma20">SMA 20</option><option value="sma50">SMA 50</option><option value="rsi14">RSI 14</option><option value="atr14">ATR 14</option><option value="rsi">RSI (custom period)</option><option value="adx">ADX (custom)</option><option value="macd">MACD line</option><option value="macd_signal">MACD signal</option><option value="macd_hist">MACD histogram</option><option value="bb_upper">Bollinger upper</option><option value="bb_mid">Bollinger mid</option><option value="bb_lower">Bollinger lower</option></select></label>
<div id="quantAlertOperands"></div>
<label>Comparator <select name="operator"><option value="gt">Above</option><option value="gte">At or above</option><option value="lt">Below</option><option value="lte">At or below</option><option value="eq">Equal</option><option value="cross_above">Cross above</option><option value="cross_below">Cross below</option></select></label>
<label>Threshold <input name="threshold" type="number" step="any" required></label>
<button type="submit">Save and enable rule</button></fieldset></form>
<form id="quantPaperAlertForm"><fieldset disabled><legend>Retained Paper model P&amp;L rule</legend><p>Informational threshold on one selected persisted synthetic Paper run. Not a trade, real position, or strategy SL/target event. At most one positive notice per modeled session day; no provider or external delivery.</p>
<label>Name <input name="paper_name" maxlength="100" required></label>
<label>Exact Paper run <select name="run_id" required style="width:100%;max-width:100%"><option value="">No reconciled run selected</option></select></label>
<label>Model total P&amp;L <select name="paper_operator"><option value="lte">At or below (loss threshold)</option><option value="gte">At or above (profit threshold)</option></select></label>
<label>Signed threshold (₹) <input name="paper_threshold" type="number" step="0.01" required></label>
<button type="submit">Save and enable Paper rule</button></fieldset></form>
<button type="button" id="quantConfiguredAlertRefresh">Refresh rules and evidence</button>
<p id="quantConfiguredAlertStatus" role="status"></p><div id="quantConfiguredAlertRows"></div></details>"""
JS=r"""const quantConfiguredAlerts=(()=>{
 const panel=document.getElementById('quantConfiguredAlerts'),form=document.getElementById('quantConfiguredAlertForm');
 const paperForm=document.getElementById('quantPaperAlertForm'),paperFields=paperForm.querySelector('fieldset'),runSelect=paperForm.elements.run_id;
 const fields=form.querySelector('fieldset'),inputs=document.getElementById('quantAlertOperands'),status=document.getElementById('quantConfiguredAlertStatus'),rows=document.getElementById('quantConfiguredAlertRows'),refresh=document.getElementById('quantConfiguredAlertRefresh');
 const api=quantSession.request,hash=/^[a-f0-9]{64}$/,uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const node=(tag,txt)=>{const elm=document.createElement(tag);elm.textContent=txt;return elm;};
 const rsi=[['period',14,2,60]],adx=[...rsi,['smooth',14,2,60]],macd=[['fast',12,2,40],['slow',26,3,80],['signal',9,2,30]],bb=[['period',20,2,60],['width',2,.1,5]];
 let active=false,generation=0,busy=false,controller=null;
 function timeframeFields(){const minute=form.elements.timeframe.value==='intraday',raw=['open','high','low','close','volume'];for(const opt of form.elements.field.options)opt.disabled=minute&&!raw.includes(opt.value);if(form.elements.field.selectedOptions[0]?.disabled)form.elements.field.value='close';paintParams();}
 function paramSpecs(){const name=form.elements.field.value;return name==='rsi'?rsi:name==='adx'?adx:name.startsWith('macd')?macd:name.startsWith('bb_')?bb:[];}
 function paintParams(){
  inputs.replaceChildren();
  for(const [key,val,min,max] of paramSpecs()){
   const label=node('label',key+' '),input=document.createElement('input');input.type='number';input.name=key;input.value=val;input.min=min;input.max=max;input.step=key==='width'?'0.1':'1';input.required=true;label.append(input);inputs.append(label);
  }
 }
 const current=(g,u)=>active&&panel.open&&g===generation&&u===quantSession.account();
 function lock(v){fields.disabled=v;paperFields.disabled=v||runSelect.options.length<=1;refresh.disabled=v;for(const b of rows.querySelectorAll('button'))b.disabled=v;}
 function clear(){generation++;controller?.abort();controller=null;busy=false;rows.replaceChildren();status.textContent='';form.reset();timeframeFields();paperForm.reset();runSelect.replaceChildren(new Option('No reconciled run selected',''));lock(true);}
 function valid(r){return r&&uuid.test(r.scan_id)&&hash.test(r.digest)&&typeof r.name==='string'&&typeof r.enabled==='boolean'&&Number.isSafeInteger(r.revision)&&r.revision>0&&r.criteria&&(Array.isArray(r.criteria.symbols)||(r.criteria.timeframe==='paper_run'&&uuid.test(r.criteria.run_id)&&hash.test(r.criteria.saved_strategy_revision)&&hash.test(r.criteria.engine_settings_sha256)&&hash.test(r.criteria.dataset_sha256)));}
 function receiptView(r,title){
  const section=node('details','');section.append(node('summary',title));
  if(!r){section.append(node('p','No retained evidence yet.'));return section;}
  const known=['match','no_match','unavailable'].includes(r.state)&&hash.test(r.receipt_sha256)&&r.live===false&&r.execution_eligible===false;
  if(!known){section.append(node('p','Unverified receipt shape; refresh required.'));return section;}
  section.append(node('p',r.state+(r.timeframe==='paper_run'?' · model session day ':' · reviewed day ')+(r.observed_day||'unavailable')+(r.observed_minute?' · minute '+r.observed_minute:'')+' · SHA-256 '+r.receipt_sha256));
  const pre=node('pre',JSON.stringify(r,null,2));pre.style.whiteSpace='pre-wrap';pre.style.overflowWrap='anywhere';section.append(pre);return section;
 }
 function render(r,g,u){
  const card=node('article','');card.className='card';card.style.overflowWrap='anywhere';card.append(node('h3',r.name),node('p',(r.enabled?'Enabled':'Disabled')+' · revision '+r.revision+' · '+(r.criteria.timeframe||'daily')+' · '+(r.criteria.timeframe==='paper_run'?'Synthetic Paper run '+r.criteria.run_id:r.criteria.exchange+' '+r.criteria.symbols.join(', '))));
  const definition=node('details','');const condition=node('pre',JSON.stringify(r.criteria.timeframe==='paper_run'?r.criteria:r.criteria.filters,null,2));condition.style.whiteSpace='pre-wrap';condition.style.overflowWrap='anywhere';definition.append(node('summary','Exact stored condition · '+r.digest.slice(0,12)),condition);card.append(definition);
  card.append(receiptView(r.latest,'Latest evaluation'),receiptView(r.positive_receipt,'Newest immutable positive receipt'));
  const toggle=node('button',r.enabled?'Disable rule':'Enable rule');toggle.type='button';toggle.disabled=busy;
  toggle.onclick=()=>{if(!current(g,u)||busy)return;return mutate('/api/workspace/scans/alerts/set',{scan_id:r.scan_id,digest:r.digest,enabled:!r.enabled},result=>{
    if(result.scan_id!==r.scan_id||result.digest!==r.digest||result.enabled===r.enabled)throw Error('Rule change not confirmed.');
  });};
  card.append(toggle);return card;
 }
 async function load(){
  if(!active||!panel.open||busy)return;
  const g=++generation,u=quantSession.account();if(!u)return;
  busy=true;controller=new AbortController();lock(true);status.textContent='Reading exact private alert revisions…';rows.replaceChildren();
  try{const res=await api('/api/workspace/alerts/rules',undefined,controller.signal);if(!current(g,u))return;
   if(res.live!==false||res.execution_eligible!==false||!Array.isArray(res.items)||res.items.length>100||!res.items.every(valid)||new Set(res.items.map(x=>x.scan_id)).size!==res.items.length)throw Error('Unexpected alert scope.');
   for(const r of res.items)rows.append(render(r,g,u));status.textContent=res.items.length+' stored alert rule(s); at most 4 enabled.';
   const previous=runSelect.value;runSelect.replaceChildren(new Option('Select a stored Paper run',''));
   try{const runs=await api('/api/workspace/trading/runs',undefined,controller.signal);if(!current(g,u))return;
     if(runs.live_orders_enabled!==false||!Array.isArray(runs.items)||runs.items.length>100)throw Error('Unexpected run list');
     const paper=runs.items.filter(x=>x.execution_mode==='paper'&&uuid.test(x.run_id)&&uuid.test(x.strategy_id)&&Number.isSafeInteger(x.version)&&x.version>0);
     if(new Set(paper.map(x=>x.run_id)).size!==paper.length)throw Error('Ambiguous run list');
     for(const x of paper)runSelect.append(new Option(String(x.name||'Paper')+' · '+String(x.instrument||'')+' · '+x.run_id,x.run_id));
     if(paper.some(x=>x.run_id===previous))runSelect.value=previous;
   }catch(e){if(current(g,u))runSelect.replaceChildren(new Option('Stored Paper runs unavailable',''));}
  }catch(e){if(current(g,u))status.textContent='Private rules unavailable: '+String(e.message||e);}
  finally{if(current(g,u)){busy=false;controller=null;lock(false);}}
 }
 async function mutate(path,body,check){
  if(!active||!panel.open||busy)return;
  const g=++generation,u=quantSession.account();if(!u)return;
  busy=true;controller=new AbortController();lock(true);status.textContent='Saving exact owner rule…';
  try{const res=await api(path,body,controller.signal);if(!current(g,u))return;check(res);busy=false;controller=null;await load();}
  catch(e){if(current(g,u)){status.textContent='Rule change not confirmed: '+String(e.message||e)+'. Refresh to check.';busy=false;controller=null;lock(false);}}
 }
 form.elements.field.onchange=paintParams;form.elements.timeframe.onchange=timeframeFields;timeframeFields();
 form.onsubmit=e=>{e.preventDefault();const value=k=>form.elements.namedItem(k)?.value??'',params={};for(const [k] of paramSpecs())params[k]=Number(value(k));
  const body={name:value('name').trim(),exchange:value('exchange'),symbol:value('symbol').trim().toUpperCase(),field:value('field'),operator:value('operator'),threshold:value('threshold'),params};
  if(value('timeframe')!=='daily')body.timeframe=value('timeframe');
  if(!body.name||!body.symbol||!body.threshold)return;
  mutate('/api/workspace/alerts/create',body,r=>{if(!valid(r)||r.enabled!==true||r.live!==false||r.execution_eligible!==false)throw Error('Activation not confirmed');form.reset();timeframeFields();});
 };
 paperForm.onsubmit=e=>{e.preventDefault();const value=k=>paperForm.elements.namedItem(k)?.value??'';
  const body={name:value('paper_name').trim(),run_id:value('run_id'),operator:value('paper_operator'),threshold:value('paper_threshold'),timeframe:'paper_run'};
  if(!body.name||!uuid.test(body.run_id)||!body.threshold)return;
  mutate('/api/workspace/alerts/create',body,r=>{if(!valid(r)||r.enabled!==true||r.live!==false||r.execution_eligible!==false||r.criteria.timeframe!=='paper_run'||r.criteria.run_id!==body.run_id)throw Error('Paper rule activation not confirmed');paperForm.reset();});
 };
 refresh.onclick=load;panel.addEventListener('toggle',()=>{if(panel.open&&active)load();else clear();});
 return {show(page){if(page==='alerts'){if(!active){active=true;if(panel.open)load();}}else{active=false;clear();panel.open=false;}}};
})();"""

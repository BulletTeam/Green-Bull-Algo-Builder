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
JS=r"""// Read-only presentation of the two receipts already verified by the server.
// This checks presentation scope and shape; it does not recompute the server
// SHA-256 or assert a fresh/real-time market or Paper worker observation.
function gbRetainedAlertReceipt(rule,receipt,positive=false){
 const hash=/^[a-f0-9]{64}$/,uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const day=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&Number.isFinite(Date.parse(value+'T00:00:00Z'))&&new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
 const stamp=value=>typeof value==='string'&&value.length<=40&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value));
 const scalar=value=>typeof value==='string'&&value.length<=128&&/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(value)&&Number.isFinite(Number(value));
 const same=(a,b)=>{if(a===b)return true;if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;const ak=Object.keys(a).sort(),bk=Object.keys(b).sort();return ak.length===bk.length&&ak.every((k,i)=>k===bk[i]&&same(a[k],b[k]));};
 const cents=v=>typeof v==='string'&&/^-?\d{1,13}\.\d{2}$/.test(v)?BigInt(v.replace('.','')):null;
 const reviewed=(row,segment,key)=>{if(!row||row.segment!==segment||row.trade_day!==key||!day(key)||!hash.test(row.evidence_digest)||!hash.test(row.batch_digest)||!Array.isArray(row.spans))return false;if(row.status==='closed')return row.spans.length===0;if(row.status!=='open'||!row.spans.length)return false;let last=-1;for(const span of row.spans){if(!Array.isArray(span)||span.length!==2||!span.every(Number.isSafeInteger)||span[0]<0||span[1]>1440||span[0]>=span[1]||span[0]<last)return false;last=span[1];}return true;};
 const close=row=>Date.parse(row.trade_day+'T00:00:00+05:30')+row.spans.at(-1)[1]*60000;
 const invalid=()=>({kind:'invalid',lines:['Receipt scope or evidence is inconsistent; refresh required.'],rows:[]});
 if(receipt==null)return {kind:'absent',lines:['No retained evidence yet.'],rows:[]};
 try{
  const c=rule.criteria,r=receipt,frame=c.timeframe||'daily',paper=frame==='paper_run';
  const expected=({daily:'stored_yahoo_daily',weekly:'stored_yahoo_daily',intraday:'stored_upstox_equity_provider_final',paper_run:'persisted_paper_model_ledger'})[frame];
  if(!expected||!uuid.test(rule.scan_id)||!hash.test(rule.digest)||r.scan_id!==rule.scan_id||r.scan_digest!==rule.digest||
     r.source!==expected||(r.timeframe||'daily')!==frame||!hash.test(r.receipt_sha256)||!hash.test(r.criteria_sha256)||
     !stamp(r.checked_at)||r.live!==false||r.execution_eligible!==false||!Array.isArray(r.items)||
     !['match','no_match','unavailable'].includes(r.state)||(positive&&r.state!=='match'))return invalid();
  const source=paper?'Persisted simulated Paper model ledger':frame==='intraday'?'Stored Upstox provider-final equity minutes':'Stored Yahoo daily equity observations';
  const lines=[source,'Checked '+r.checked_at,'Receipt SHA-256 '+r.receipt_sha256],rows=[];
  if(paper){
   if(r.synthetic_only!==true||r.live_orders_enabled!==false||
      !['run_id','strategy_id','saved_strategy_revision','engine_settings_sha256','dataset_sha256'].every(k=>typeof c[k]==='string'&&r[k]===c[k])||
      !uuid.test(c.run_id)||!uuid.test(c.strategy_id)||!hash.test(c.saved_strategy_revision)||!hash.test(c.engine_settings_sha256)||!hash.test(c.dataset_sha256)||
      r.dedup_day!==r.model_day)return invalid();
  }
  if(r.state==='unavailable'){
   if(r.items.length!==0||r.observed_day!=null&&!day(r.observed_day))return invalid();
   lines.push('Unavailable: no matching observation established.');
   if(typeof r.reason==='string'&&r.reason.length<=128)lines.push('Recorded reason: '+r.reason);
   if(r.observed_day)lines.push('Candidate observation day '+r.observed_day+' (not accepted as a match)');
   return {kind:'accepted',state:r.state,sha:r.receipt_sha256,lines,rows,day:r.observed_day,checked:r.checked_at};
  }
  if(!day(r.observed_day))return invalid();
  lines.push((paper?'Model session day ':'Observed session day ')+r.observed_day);
  if(paper){
   if(r.model_day!==r.observed_day||r.dedup_day!==r.model_day||!stamp(r.observed_minute)||!stamp(r.updated_at)||
      Date.parse(r.observed_minute)>Date.parse(r.checked_at)||Date.parse(r.updated_at)>Date.parse(r.checked_at)||
      !Number.isSafeInteger(r.model_minute)||r.model_minute<=0||r.observed_minute.slice(0,10)!==r.model_day||
      !r.observed_minute.endsWith('+05:30')||r.model_minute!==(Date.parse(r.observed_minute)+19800000)/60000||!Number.isSafeInteger(r.version)||r.version<=0||
      !Number.isSafeInteger(r.committed_orders)||r.committed_orders<1||r.committed_orders>1000||
      !hash.test(r.checkpoint_receipt_sha256)||!hash.test(r.ledger_sha256)||r.items.length!==1)return invalid();
   const i=r.items[0],cond=i?.condition,total=cents(i?.model_total_pnl),closed=cents(r.closed_trade_pnl),open=cents(r.open_trade_mtm),threshold=cents(c.threshold);
   if(total===null||closed===null||open===null||threshold===null||closed+open!==total||
      !['gte','lte'].includes(c.operator)||i.state!==r.state||cond?.field!=='model_total_pnl'||cond.operator!==c.operator||
      cond.threshold!==c.threshold||cond.matched!==(r.state==='match')||
      (c.operator==='gte'?total>=threshold:total<=threshold)!==cond.matched)return invalid();
   lines.push('Model observation '+r.observed_minute+' · checkpoint v'+r.version,'Simulated orders '+r.committed_orders+' · not actual execution',
      'Run '+r.run_id,'Saved Library revision '+r.saved_strategy_revision,'Engine input SHA-256 '+r.engine_settings_sha256,
      'Dataset SHA-256 '+r.dataset_sha256,'Checkpoint receipt SHA-256 '+r.checkpoint_receipt_sha256,'Model ledger SHA-256 '+r.ledger_sha256);
   rows.push(['Model total P&L ₹'+i.model_total_pnl,c.operator+' ₹'+c.threshold,'Closed ₹'+r.closed_trade_pnl+' · open MTM ₹'+r.open_trade_mtm]);
  }else{
   if(!Array.isArray(c.symbols)||!c.symbols.length||c.symbols.length>8||new Set(c.symbols).size!==c.symbols.length||
      !['NSE','BSE'].includes(c.exchange)||r.items.length!==c.symbols.length||
      new Set(r.items.map(x=>x?.symbol)).size!==c.symbols.length||new Set(r.items.map(x=>x?.instrument_id)).size!==c.symbols.length)return invalid();
   const calendar=r.calendar,segment=c.exchange+'_EQ';
   if(frame==='daily'){
    if(!reviewed(calendar,segment,r.observed_day)||calendar.status!=='open')return invalid();
    lines.push('Retained completed-session scan · '+c.symbols.length+' exact symbol(s)');
   }else if(frame==='weekly'){
    const rd=calendar?.reviewed_days,n=calendar?.expected_sessions;
    if(!day(r.week_start)||!day(r.week_end_exclusive)||r.dedup_day!==r.week_start||calendar?.week_start!==r.week_start||
       calendar.week_end_exclusive!==r.week_end_exclusive||Date.parse(r.week_end_exclusive)-Date.parse(r.week_start)!==7*86400000||
       !Array.isArray(rd)||rd.length!==7||!Number.isSafeInteger(n)||n<1||n>7||
       rd.some((x,i)=>!reviewed(x,segment,x?.trade_day)||Date.parse(x.trade_day)!==Date.parse(r.week_start)+i*86400000)||
       rd.filter(x=>x.status==='open').length!==n||rd.filter(x=>x.status==='open').at(-1)?.trade_day!==r.observed_day||
       !Number.isSafeInteger(r.verified_periods)||r.verified_periods<1||r.verified_periods>131||!day(r.history_first)||
       r.history_first>r.week_start||!hash.test(calendar.calendar_evidence_sha256)||!hash.test(r.observation_evidence_sha256)||!hash.test(r.input_sha256))return invalid();
    lines.push('Reviewed week '+r.week_start+' to '+r.week_end_exclusive+' (end exclusive)',
      n+' reviewed sessions · '+r.verified_periods+' contiguous qualified week(s)','Calendar evidence SHA-256 '+calendar.calendar_evidence_sha256);
   }else{
    if(!reviewed(calendar,segment,r.observed_day)||calendar.status!=='open'||r.trade_day!==r.observed_day||r.dedup_day!==r.trade_day||
       r.interval_seconds!==60||!stamp(r.observed_minute)||r.observed_minute.slice(0,10)!==r.observed_day||
       !Number.isSafeInteger(r.expected_minutes)||r.expected_minutes<1||r.expected_minutes>1440||
       r.observed_minutes!==r.expected_minutes||!Number.isSafeInteger(r.span_minutes)||r.span_minutes<1||
       r.span_minutes>r.observed_minutes||!hash.test(r.input_sha256))return invalid();
    const midnight=Date.parse(r.trade_day+'T00:00:00+05:30'),cutoff=Date.parse(r.checked_at);let total=0,last=null,lastSpan=0;
    for(const [a,b] of calendar.spans){let observed=0;for(let m=a;m<b;m++)if(midnight+m*60000+65000<=cutoff){observed++;last=midnight+m*60000;}if(observed){total+=observed;lastSpan=observed;}}
    if(total!==r.expected_minutes||lastSpan!==r.span_minutes||last!==Date.parse(r.observed_minute))return invalid();
    lines.push('Last retained completed minute '+r.observed_minute,r.observed_minutes+'/'+r.expected_minutes+' completed minutes · '+r.span_minutes+' in latest reviewed span');
   }
   for(const i of r.items){
    if(!i||!c.symbols.includes(i.symbol)||i.exchange!==c.exchange||i.day!==r.observed_day||
       !uuid.test(i.instrument_id)||!['match','no_match'].includes(i.state)||!stamp(i.fetched_at)||
       Date.parse(i.fetched_at)>Date.parse(r.checked_at)||!hash.test(i.observation_sha256))return invalid();
    if(frame!=='intraday'&&Date.parse(i.fetched_at)<close(frame==='daily'?calendar:calendar.reviewed_days.filter(x=>x.status==='open').at(-1)))return invalid();
    if(frame==='intraday'&&(i.minute_start!==r.observed_minute||Date.parse(i.fetched_at)<Date.parse(r.observed_minute)+60000||
       Date.parse(r.checked_at)<Date.parse(r.observed_minute)+65000||!hash.test(i.source_digest)||!hash.test(i.identity_digest)||!hash.test(i.mapping_digest)))return invalid();
    const summary=[i.exchange+' '+i.symbol+' · '+i.state,'Acquired '+i.fetched_at,'Observation SHA-256 '+i.observation_sha256];
    if(i.conditions!==undefined){
     const f=c.filters,cond=i.conditions?.[0];
     if(!Array.isArray(i.conditions)||i.conditions.length!==1||!cond||!f||!['gt','gte','lt','lte','eq','cross_above','cross_below'].includes(cond.op)||
        cond.op!==f.op||!same(cond.left_operand,f.left)||!same(cond.right_operand,f.right)||
        !scalar(cond.left)||!scalar(cond.right)||cond.matched!==(i.state==='match'))return invalid();
     summary.push('Observed '+cond.left+' '+cond.op+' '+cond.right);
     if(cond.op.startsWith('cross_')){
      if(!scalar(cond.previous_left)||!scalar(cond.previous_right))return invalid();
      summary.push('Previous '+cond.previous_left+' vs '+cond.previous_right);
     }
    }else summary.push('Literal condition values not retained for this scan.');
    rows.push(summary);
   }
   if((r.state==='match')!==r.items.some(x=>x.state==='match'))return invalid();
  }
  return {kind:'accepted',state:r.state,sha:r.receipt_sha256,lines,rows,day:r.observed_day,checked:r.checked_at};
 }catch(_){return invalid();}
}
function gbRetainedAlertComparison(latest,positive){
 if(latest.kind==='invalid'||positive.kind==='invalid')return 'Evidence not comparable; refresh required.';
 if(positive.kind==='absent')return latest.state==='match'?'Matching evaluation has no retained positive receipt; refresh required.':'No immutable positive receipt retained.';
 if(latest.kind==='absent')return 'No current evaluation; prior positive receipt retained separately.';
 if(latest.state==='unavailable')return 'Latest evaluation unavailable. Prior positive is historical evidence, not a current match.';
 if(latest.state==='no_match')return 'Latest evaluation did not match. Prior positive remains retained separately.';
 if(latest.sha===positive.sha)return 'Latest evaluation and immutable positive are the same receipt.';
 return 'Latest evaluation matches; the separately retained positive receipt is not replaced by this evaluation.';
}
const quantConfiguredAlerts=(()=>{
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
 function receiptView(r,view,title){
  const section=node('details','');section.append(node('summary',title));if(view.state)section.append(node('p','State: '+view.state));
  for(const line of view.lines){const p=node('p',line);p.style.overflowWrap='anywhere';section.append(p);}
  for(const row of view.rows){const group=node('div','');group.className='card';for(const line of row){const p=node('p',line);p.style.overflowWrap='anywhere';group.append(p);}section.append(group);}
  if(view.kind!=='accepted')return section;
  const raw=node('details',''),pre=node('pre',JSON.stringify(r,null,2));pre.style.whiteSpace='pre-wrap';pre.style.overflowWrap='anywhere';raw.append(node('summary','Exact server-retained receipt JSON'),pre);section.append(raw);
  return section;
 }
 function render(r,g,u){
  const card=node('article','');card.className='card';card.style.overflowWrap='anywhere';card.append(node('h3',r.name),node('p',(r.enabled?'Enabled':'Disabled')+' · revision '+r.revision+' · '+(r.criteria.timeframe||'daily')+' · '+(r.criteria.timeframe==='paper_run'?'Synthetic Paper run '+r.criteria.run_id:r.criteria.exchange+' '+r.criteria.symbols.join(', '))));
  const definition=node('details','');const condition=node('pre',JSON.stringify(r.criteria.timeframe==='paper_run'?r.criteria:r.criteria.filters,null,2));condition.style.whiteSpace='pre-wrap';condition.style.overflowWrap='anywhere';definition.append(node('summary','Exact stored condition · '+r.digest.slice(0,12)),condition);card.append(definition);
  const latest=gbRetainedAlertReceipt(r,r.latest),positive=gbRetainedAlertReceipt(r,r.positive_receipt,true);
  card.append(node('p',gbRetainedAlertComparison(latest,positive)),receiptView(r.latest,latest,'Latest evaluation'),receiptView(r.positive_receipt,positive,'Newest immutable positive receipt'));
  const toggle=node('button',r.enabled?'Disable rule':'Enable rule');toggle.type='button';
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

"""Research-only dock adapters for option scenarios and spreadsheets."""
CSS = """
.dock-sheet-wrap{overflow:auto;max-height:28rem}.dock-sheet{border-collapse:collapse;width:100%;min-width:22rem}.dock-sheet th,.dock-sheet td{border:1px solid #64748b;padding:3px;vertical-align:top}.dock-sheet input{box-sizing:border-box;min-width:4rem;width:100%}.dock-sheet output{display:block;font-size:.82em;min-height:1.2em;overflow-wrap:anywhere}.dock-option-grid{display:flex;flex-wrap:wrap;gap:6px;align-items:end}.dock-option-grid label{flex:1 1 7rem;min-width:0}.dock-option-grid input,.dock-option-grid select{width:100%;box-sizing:border-box}.dock-curve{display:block;width:100%;max-height:14rem}.dock-model-note{font-size:.88em}
"""
JS = r"""
const DOCK_MODEL_TOOLS=['payoff','greeks','premium','vol_scenario','time_scenario','exposure','parity'];
let dockModelCache=null;
function dockField(label,type,value,options={}){
 const control=node('input','');control.type=type;control.value=value??'';
 for(const [k,v] of Object.entries(options))control.setAttribute(k,v);
 const host=node('label',label);host.append(control);return [host,control];
}
function dockChoice(label,choices,value){
 const s=node('select','');for(const [v,t] of choices)s.append(new Option(t,v));s.value=value;
 const l=node('label',label);l.append(s);return [l,s];
}
function dockOptionMaster(host,l){
 const box=node('section','');box.append(node('h4','Options contract research'),node('p','Catalog identities only. Select a listed CE/PE strike; enter hypothetical entry premium, IV and spot yourself. Actual quotes, costs and fills are not connected. Research does not create orders.'));
 const existing=l.draft;
 const controls=node('div','');controls.className='dock-option-grid';
 const [uLabel,u]=dockChoice('Underlying',[['NIFTY','NIFTY'],['BANKNIFTY','BANKNIFTY'],['SENSEX','SENSEX']],existing?.underlying||'NIFTY');
 u.disabled=!!existing?.legs.length;
 const [spotLabel,spot]=dockField('Assumed spot','number',existing?.spot??'',{min:'0.01',step:'any'});
 const [dateLabel,day]=dockField('Valuation date','date',existing?.valuation_day??'');
 const [rateLabel,rate]=dockField('Assumed rate (%)','number',existing?.rate_pct??'',{step:'any',min:'-10',max:'30'});
 controls.append(uLabel,spotLabel,dateLabel,rateLabel);box.append(controls);
 const status=node('p',''),catalogHost=node('div',''),contractHost=node('div','');status.setAttribute('role','status');
 let catalog=null,selected=null,queryRevision=0,working=false;
 const catControls=node('div','');catControls.className='dock-option-grid';
 const expiry=node('select','');expiry.setAttribute('aria-label','Catalog expiry');
 const [prefixLabel,prefix]=dockField('Strike prefix','text','',{maxlength:'20'});
 let load;
 const request=async(next=null)=>{
  if(working)return;const gen=epoch,rev=++queryRevision,selectionRev=dockSelectionRequest;
  selected=null;contractHost.replaceChildren();catalogHost.textContent='Loading contract metadata…';
  try{
   const selectedExpiry=expiry.value||null;
   const r=await api('/api/workspace/labs/options/catalog',{underlying:u.value,expiry:selectedExpiry,prefix:prefix.value.trim(),after:next??0});
   if(gen!==epoch||selectionRev!==dockSelectionRequest||rev!==queryRevision||!box.isConnected)return;
   if(r.execution_eligible!==false||r.quotes_available!==false||r.underlying!==u.value)throw Error('Invalid catalog scope');
   catalog=r;expiry.replaceChildren();for(const x of r.expiries)expiry.append(new Option(x,x));expiry.value=r.expiry;
   catalogHost.replaceChildren(node('p','Groww public catalog · acquired '+r.acquired_at+' · master freshness and quotes unverified'));
   const list=node('div','');list.className='dock-controls';
   for(const c of r.contracts){const b=dockButton(c.strike+' '+c.option_type+' · lot '+c.lot_size,()=>{selected=c;renderLeg();});list.append(b);}
   catalogHost.append(list);
   if(r.next!==null)catalogHost.append(dockButton('Next contracts',()=>request(r.next)));
   if(!r.contracts.length)catalogHost.append(node('p','No matching contracts'));
  }catch(e){if(gen===epoch&&selectionRev===dockSelectionRequest&&rev===queryRevision&&box.isConnected)catalogHost.textContent=e.message;}
 };
 function invalidateCatalog(){queryRevision++;catalog=null;selected=null;catalogHost.replaceChildren();contractHost.replaceChildren();}
 u.onchange=()=>{expiry.replaceChildren();invalidateCatalog();};expiry.onchange=prefix.oninput=invalidateCatalog;
 load=dockButton('Load listed contracts',()=>request());catControls.append(expiry,prefixLabel,load);box.append(catControls,catalogHost,contractHost,status);
 async function commit(legs){
  if(working||!spot.value||!day.value||rate.value===''){status.textContent='Enter spot, valuation date and rate';return;}
  const draft={underlying:u.value,spot:spot.value,valuation_day:day.value,rate_pct:rate.value,legs};
  const gen=epoch,rev=dockSelectionRequest;working=true;status.textContent='Validating research assumptions…';
  try{
   const r=await api('/api/workspace/labs/options/model',{draft});
   if(gen!==epoch||rev!==dockSelectionRequest||!box.isConnected)return;
   if(r.model_only!==true)throw Error('Invalid model response');
   l.draft=draft;dockModelCache={key:JSON.stringify(draft),data:r};dockChange();
  }catch(e){if(gen===epoch&&rev===dockSelectionRequest&&box.isConnected)status.textContent=e.message;}
  finally{working=false;}
 }
 function renderLeg(){
  contractHost.replaceChildren();const c=selected;if(!c||!catalog)return;
  contractHost.append(node('p',catalog.underlying+' '+c.expiry+' '+c.strike+' '+c.option_type+' · token '+c.exchange_token));
  const row=node('div','');row.className='dock-option-grid';
  const [sideLabel,side]=dockChoice('Side',[['BUY','BUY'],['SELL','SELL']],'BUY');
  const [lotsLabel,lots]=dockField('Research lots','number','1',{min:'1',max:'1000',step:'1'});
  const [entryLabel,entry]=dockField('Assumed entry premium','number','',{min:'0',step:'any'});
  const [ivLabel,iv]=dockField('Assumed IV (%)','number','',{min:'0.01',max:'500',step:'any'});
  row.append(sideLabel,lotsLabel,entryLabel,ivLabel,dockButton('Add selected contract',()=>{
   if(!entry.value||!iv.value||!Number.isSafeInteger(Number(lots.value))||Number(lots.value)<1||Number(lots.value)>1000){status.textContent='Enter premium, IV and valid lots';return;}
   const legs=[...(l.draft?.legs||[])];if(legs.length>=8){status.textContent='Eight research legs maximum';return;}
   legs.push({expiry:c.expiry,option_type:c.option_type,strike:c.strike,quantity:Number(lots.value)*c.lot_size,side:side.value,entry:entry.value,iv_pct:iv.value,exchange_token:c.exchange_token});commit(legs);
  }));contractHost.append(row);
 }
 if(existing){
  box.append(dockButton('Apply model assumptions',()=>commit(existing.legs)),dockButton('Clear option draft',()=>{if(!confirm('Clear this hypothetical option basket?'))return;delete l.draft;dockModelCache=null;dockChange();}));
  for(const [i,c] of existing.legs.entries()){
   const row=node('div','');row.className='dock-controls';
   row.append(node('strong',c.expiry+' '+c.strike+' '+c.option_type+' · '+c.side+' · '+c.quantity+' units'),node('span','Entry '+c.entry+' · IV '+c.iv_pct+'%'),dockButton('Remove leg '+(i+1),()=>commit(existing.legs.filter((_,j)=>i!==j))));box.append(row);
  }
 }
 host.append(box);
}
function dockModelCurve(host,curve){
 if(!curve.length)return;
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 320 150');svg.setAttribute('role','img');svg.setAttribute('aria-label','Hypothetical option model profit and loss');svg.classList.add('dock-curve');
 const vals=curve.flatMap(x=>[x.model_pnl,x.expiry_pnl].filter(v=>v!==null));const lo=Math.min(0,...vals),hi=Math.max(0,...vals),span=Math.max(hi-lo,1);
 const y=v=>138-126*(v-lo)/span,x=i=>12+296*i/Math.max(1,curve.length-1);
 const zero=document.createElementNS(ns,'line');for(const [k,v] of Object.entries({x1:12,x2:308,y1:y(0),y2:y(0),stroke:'#94a3b8','stroke-dasharray':'3 3'}))zero.setAttribute(k,v);svg.append(zero);
 for(const [key,color] of [['model_pnl','#10b981'],['expiry_pnl','#f59e0b']]){
  if(curve.some(r=>r[key]===null))continue;
  const line=document.createElementNS(ns,'polyline');line.setAttribute('points',curve.map((r,i)=>x(i)+','+y(r[key])).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke',color);line.setAttribute('stroke-width','2');svg.append(line);
 }
 host.append(svg,node('p','Green: model date · amber: common expiry (if applicable) · dashed: zero P&L'));
}
function dockCorrelationHeatmap(host,rows,pairs){
 const keys=rows.map(r=>r.exchange+':'+r.symbol),table=node('table',''),head=table.createTHead().insertRow();
 head.append(node('th','Correlation'));for(const k of keys)head.append(node('th',k));
 const body=table.createTBody();
 for(const [i,key] of keys.entries()){
  const tr=body.insertRow();tr.append(node('th',key));
  for(const [j,other] of keys.entries()){
   const pair=pairs.find(p=>[p.left_exchange+':'+p.left,p.right_exchange+':'+p.right].includes(key)&&[p.left_exchange+':'+p.left,p.right_exchange+':'+p.right].includes(other));
   const v=i===j?null:pair?.correlation??null,td=tr.insertCell();
   td.textContent=i===j?'—':v??'Unavailable';
   if(v!==null){const n=Number(v);td.style.backgroundColor=n>=0?'rgba(16,185,129,'+(0.1+0.5*Math.abs(n))+')':'rgba(239,68,68,'+(0.1+0.5*Math.abs(n))+')';}
  }
 }
 const wrap=node('div','');wrap.className='evidence-scroll';wrap.append(table);host.append(node('h4','Matched return correlation heatmap'),wrap);
}
function dockCapitalStress(host,scenarios){
 const box=node('section',''),status=node('p',''),result=node('div','');box.append(node('h4','Capital Stress Test'),node('p','Explicit hypothetical capital and invested fraction. Cash remainder unchanged. Not a margin or liquidation calculation.'));
 const [cl,capital]=dockField('Assumed capital (INR)','number','',{min:'1',max:'100000000000',step:'any'});
 const [al,allocation]=dockField('Invested capital (%)','number','100',{min:'0',max:'100',step:'any'});
 const show=()=>{
  result.replaceChildren();const cap=Number(capital.value),weight=Number(allocation.value)/100;
  if(!capital.value||!allocation.value||!capital.checkValidity()||!allocation.checkValidity()||!Number.isFinite(cap)||!Number.isFinite(weight)){status.textContent='Enter valid capital and invested fraction';return;}
  status.textContent='Hypothetical INR stress; excludes costs, leverage, tax and fills.';
  labTable(result,['Scenario','Capital impact (INR)','Capital after shock (INR)','Capital return (%)'],scenarios.map(x=>{const pct=x.pct*weight,pnl=cap*pct/100;return [x.label,pnl.toFixed(2),(cap+pnl).toFixed(2),pct.toFixed(4)];}));
 };
 capital.oninput=allocation.oninput=()=>{result.replaceChildren();status.textContent='Inputs changed · calculate to refresh';};
 box.append(cl,al,dockButton('Calculate capital stress',show),status,result);host.append(box);
}
function dockModelFill(host,tool,m){
 if(!m||!m.legs.length){host.textContent='Select contracts and apply explicit research assumptions.';return;}
 host.append(node('p','Hypothetical model only. '+m.assumptions));
 if(tool==='payoff'){
  host.append(node('p','Modeled P&L '+m.model_pnl+' · assumed entry cash '+m.net_entry_cash));
  if(!m.same_expiry)host.append(node('p','Mixed expiries: common-expiry payoff unavailable.'));
  dockModelCurve(host,m.curve);labTable(host,['Underlying scenario','Model P&L','Common-expiry P&L'],m.curve.map(r=>[r.spot,r.model_pnl,r.expiry_pnl]));
 }else if(tool==='greeks'){
  host.append(node('p','Assumed net entry cash '+m.net_entry_cash+' · signed model value '+m.signed_model_value+' · modeled basket P&L '+m.model_pnl));
  labTable(host,['Basket Greek','Signed quantity total'],Object.entries(m.greeks));
  labTable(host,['Expiry','Contract','Side','Units','Delta','Gamma','Vega / vol point','Theta / day','Rho / rate point'],m.legs.map(r=>[r.expiry,r.strike+' '+r.option_type,r.side,r.quantity,r.greeks.delta,r.greeks.gamma,r.greeks.vega,r.greeks.theta,r.greeks.rho]));
 }else if(tool==='exposure'){
  host.append(node('p','Selected signed positions only; not exchange open interest or market-wide exposure. Forward assumes zero dividends and the entered financing rate.'));
  labTable(host,['Expiry','Strike','Signed CE units','Signed PE units','Signed model value','Delta','Gamma','Vega','Theta','Rho','Model forward','Nominal DTE'],m.exposure.map(r=>[r.expiry,r.strike,r.ce_units,r.pe_units,r.signed_model_value,r.greeks.delta,r.greeks.gamma,r.greeks.vega,r.greeks.theta,r.greeks.rho,r.model_forward,r.days_to_nominal_expiry]));
 }else if(tool==='parity'){
  host.append(node('p','Matched same-expiry and same-strike CE/PE only. Unit straddle and parity use assumed premiums, not synchronized market quotes. Different IV assumptions can generate nonzero model residual. Not an arbitrage signal.'));
  labTable(host,['Expiry','Strike','Assumed straddle','Model straddle','Theory C−P','Assumed residual','Model residual','Same IV','Status'],m.comparisons.map(r=>[r.expiry,r.strike,r.assumed_straddle,r.model_straddle,r.theoretical_difference,r.assumed_parity_residual,r.model_parity_residual,r.state==='modeled'?String(r.same_iv):null,r.reason??'Hypothetical']));
 }else if(tool==='vol_scenario'){
  labTable(host,['IV shift (percentage points)','Model P&L','Unavailable reason'],m.iv_scenarios.map(r=>[r.shift_pp,r.pnl,r.reason]));
 }else if(tool==='time_scenario'){
  labTable(host,['Elapsed calendar days','Model P&L','Unavailable reason'],m.time_scenarios.map(r=>[r.elapsed_days,r.pnl,r.reason]));
 }else{
  host.append(node('p','Forward LTP model and reverse calculator. Assumed entry premium is the inverse target, not an observed quote. Negative residual may reflect the assumptions or discounted exercise value; not executable arbitrage.'));
  labTable(host,['Expiry','Contract','Side','Units','Assumed entry','Model price','Intrinsic','Model time value','Assumed entry minus intrinsic','Model P&L'],m.legs.map(r=>[r.expiry,r.strike+' '+r.option_type,r.side,r.quantity,r.entry,r.model_price,r.intrinsic,r.model_time_value,r.assumed_entry_minus_intrinsic,r.model_pnl]));
  labTable(host,['Contract','Inverse model spot','Inverse model IV (%)','Spot inverse status','IV inverse status'],m.legs.map(r=>[r.expiry+' '+r.strike+' '+r.option_type,r.inverse_spot.value,r.inverse_iv_pct.value,r.inverse_spot.reason??'Repriced target '+r.inverse_spot.repriced_premium,r.inverse_iv_pct.reason??'Repriced target '+r.inverse_iv_pct.repriced_premium]));
 }
}
function dockSheet(host,p,l){
 p.cells??={};let revision=0,last=null;
 const status=node('p','Editable 8 × 4 research grid. =A1+B1, =SUM(A1:B2), =AVG(A1:B2), =GB.PRICE(A1), =GB.RSI(A1), =GB.SMA20(A1), =GB.VOLUME(A1). Market functions use selected Lab members only; daily stored observations.');
 const wrap=node('div','');wrap.className='dock-sheet-wrap';const table=node('table','');table.className='dock-sheet';
 const head=table.createTHead().insertRow();head.append(node('th',''));for(const col of 'ABCD')head.append(node('th',col));
 const outputs={},inputs={};const body=table.createTBody();
 function invalidate(){revision++;last=null;for(const output of Object.values(outputs))output.textContent='';status.textContent='Edited · calculate to refresh formula results.';}
 for(let i=1;i<=8;i++){
  const tr=body.insertRow();tr.append(node('th',String(i)));
  for(const col of 'ABCD'){
   const key=col+i,td=tr.insertCell(),input=node('input',''),out=node('output','');
   input.maxLength=96;input.value=p.cells[key]||'';input.setAttribute('aria-label','Cell '+key);
   input.oninput=()=>{if(input.value)p.cells[key]=input.value;else delete p.cells[key];invalidate();dockTouch();};
   td.append(input,out);inputs[key]=input;outputs[key]=out;
  }
 }
 wrap.append(table);host.append(status,wrap);
 const calc=dockButton('Calculate sheet',async()=>{
  const gen=epoch,req=++revision;calc.disabled=true;status.textContent='Calculating with current Lab selection…';
  try{const r=await api('/api/workspace/labs/sheet',{kind:l.kind,members:l.members,cells:structuredClone(p.cells)});
   if(gen!==epoch||req!==revision||!host.isConnected)return;
   if(r.execution_eligible!==false||r.live!==false)throw Error('Invalid sheet scope');
   last=r;for(const [key,out] of Object.entries(outputs)){const cell=r.cells[key];out.textContent=cell?(cell.error?'#'+cell.error:cell.value??''):'';}
   status.textContent='Calculated · '+Object.keys(r.evidence).length+' directly sourced cells';
   for(const [key,refs] of Object.entries(r.evidence))outputs[key].title=refs.map(x=>x.exchange+':'+x.symbol+' '+x.field+' '+x.day+' acquired '+x.fetched_at).join('; ');
  }catch(e){if(gen===epoch&&req===revision&&host.isConnected)status.textContent=e.message;}
  finally{if(gen===epoch&&host.isConnected)calc.disabled=false;}
 });
 const insert=dockButton('Insert selected symbols in A column',()=>{
  if(!l.members.length)return;
  if(Object.keys(p.cells).some(k=>k.startsWith('A'))&&!confirm('Replace selected A-column cells?'))return;
  l.members.forEach((m,i)=>{const key='A'+(i+1);p.cells[key]=m.exchange+':'+m.symbol;inputs[key].value=p.cells[key];});invalidate();dockTouch();
 });
 const exportButton=dockButton('Export calculated CSV',()=>{
  if(!last){status.textContent='Calculate the sheet before exporting';return;}
  const quote=v=>{let t=String(v??'');if(t&&('=+-@'.includes(t[0])||[9,13].includes(t.charCodeAt(0)))&&!/^-?[0-9]+([.][0-9]+)?$/.test(t))t="'"+t;return '"'+t.replaceAll('"','""')+'"';};
  const lines=[];for(let i=1;i<=8;i++)lines.push([...('ABCD')].map(c=>{const r=last.cells[c+i];return quote(r?.error?'#'+r.error:r?.value);}).join(','));
  const url=URL.createObjectURL(new Blob([lines.join(String.fromCharCode(13,10))],{type:'text/csv;charset=utf-8'}));try{const a=node('a','');a.href=url;a.download='greenbull-research-sheet.csv';document.body.append(a);a.click();a.remove();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
 });
 host.append(calc,insert,exportButton);
}
"""

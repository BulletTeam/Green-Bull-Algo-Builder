"""Research-only dock adapters for option scenarios and spreadsheets."""
from . import lab_sheet_graph
CSS = """
.dock-sheet-wrap{overflow:auto;max-height:28rem}.dock-sheet{border-collapse:collapse;width:100%;min-width:22rem}.dock-sheet th,.dock-sheet td{border:1px solid #64748b;padding:3px;vertical-align:top}.dock-sheet input{box-sizing:border-box;min-width:4rem;width:100%}.dock-sheet output{display:block;font-size:.82em;min-height:1.2em;overflow-wrap:anywhere}.dock-option-grid{display:flex;flex-wrap:wrap;gap:6px;align-items:end}.dock-option-grid label{flex:1 1 7rem;min-width:0}.dock-option-grid input,.dock-option-grid select{width:100%;box-sizing:border-box}.dock-curve{display:block;width:100%;max-height:14rem}.dock-model-note{font-size:.88em}
"""
JS = r"""
const DOCK_MODEL_TOOLS=['payoff','greeks','premium','vol_scenario','time_scenario','exposure','parity','surface','strikes'];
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
function modelDraftMatches(result,draft){
 if(result?.model_only!==true||result.execution_eligible!==false||result.quotes_available!==false
    ||!Array.isArray(result.legs)||!Array.isArray(draft?.legs)||result.legs.length!==draft.legs.length)return false;
 return result.legs.every((observed,i)=>{
  const expected=draft.legs[i],quantity=Number(expected.quantity);
  return observed&&Number.isSafeInteger(quantity)&&quantity>0&&['BUY','SELL'].includes(expected.side)
    &&observed.expiry===expected.expiry&&observed.option_type===expected.option_type
    &&observed.side===expected.side&&Number(observed.strike)===Number(expected.strike)
    &&(!expected.exchange_token||observed.exchange_token===expected.exchange_token)
    &&observed.signed_units===(expected.side==='BUY'?quantity:-quantity);
 });
}
function sheetEvidenceForGrid(result,outputs){
 if(result?.execution_eligible!==false||result.live!==false||!result.cells||typeof result.cells!=='object'
    ||Array.isArray(result.cells)||Object.keys(result.cells).some(k=>!Object.hasOwn(outputs,k)))throw Error('Invalid sheet scope');
 const refs=result.lineage||result.evidence;
 if(!refs||typeof refs!=='object'||Array.isArray(refs)||Object.entries(refs).some(([k,v])=>
    !Object.hasOwn(outputs,k)||!Array.isArray(v)||v.some(x=>!x||typeof x!=='object'||Array.isArray(x))))throw Error('Invalid sheet evidence');
 return refs;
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
 let catalog=null,selected=null,queryRevision=0,assumptionRevision=0,working=false;
 const assumptionsChanged=()=>{assumptionRevision++;if(working)status.textContent='Assumptions edited · previous model request will not be applied';};
 for(const field of [spot,day,rate])field.oninput=assumptionsChanged;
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
   if(r.expiry_summary?.length)labTable(catalogHost,['Listed expiry','Nominal days','Contracts','Strikes','Paired CE/PE strikes','Min strike','Max strike','Strike gaps'],r.expiry_summary.map(x=>[x.expiry,x.nominal_dte,x.contracts,x.strikes,x.paired_strikes,x.lowest_strike,x.highest_strike,x.strike_gaps.join(', ')]));
   const list=node('div','');list.className='dock-controls';
   for(const c of r.contracts){const b=dockButton(c.strike+' '+c.option_type+' · lot '+c.lot_size,()=>{selected=c;renderLeg();});list.append(b);}
   catalogHost.append(list);
   if(r.next!==null)catalogHost.append(dockButton('Next contracts',()=>request(r.next)));
   if(!r.contracts.length)catalogHost.append(node('p','No matching contracts'));
  }catch(e){if(gen===epoch&&selectionRev===dockSelectionRequest&&rev===queryRevision&&box.isConnected)catalogHost.textContent=e.message;}
 };
 function invalidateCatalog(){queryRevision++;assumptionsChanged();catalog=null;selected=null;catalogHost.replaceChildren();contractHost.replaceChildren();}
 u.onchange=()=>{expiry.replaceChildren();invalidateCatalog();};expiry.onchange=prefix.oninput=invalidateCatalog;
 load=dockButton('Load listed contracts',()=>request());catControls.append(expiry,prefixLabel,load);box.append(catControls,catalogHost,contractHost,status);
 async function commit(legs){
  if(working||!spot.value||!day.value||rate.value===''){status.textContent='Enter spot, valuation date and rate';return;}
  const draft={underlying:u.value,spot:spot.value,valuation_day:day.value,rate_pct:rate.value,legs};
  const gen=epoch,rev=dockSelectionRequest,assumptions=assumptionRevision;working=true;status.textContent='Validating research assumptions…';
  try{
   const r=await api('/api/workspace/labs/options/model',{draft});
   if(gen!==epoch||rev!==dockSelectionRequest||assumptions!==assumptionRevision||!box.isConnected)return;
   if(!modelDraftMatches(r,draft))throw Error('Invalid model response');
   if(!riskSameLegs(l.draft,draft))delete l.risk_terms;
   l.draft=draft;dockModelCache={key:JSON.stringify(draft),data:r};dockChange();
  }catch(e){if(gen===epoch&&rev===dockSelectionRequest&&assumptions===assumptionRevision&&box.isConnected)status.textContent=e.message;}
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
  box.append(dockButton('Apply model assumptions',()=>commit(existing.legs)),dockButton('Clear option draft',()=>{if(!confirm('Clear this hypothetical option basket?'))return;delete l.draft;delete l.risk_terms;dockModelCache=null;dockChange();}));
  for(const [i,c] of existing.legs.entries()){
   const row=node('div','');row.className='dock-controls';
   row.append(node('strong',c.expiry+' '+c.strike+' '+c.option_type+' · '+c.side+' · '+c.quantity+' units'),node('span','Entry '+c.entry+' · IV '+c.iv_pct+'%'),dockButton('Remove leg '+(i+1),()=>commit(existing.legs.filter((_,j)=>i!==j))));box.append(row);
  }
 }
 host.append(box);
}
function dockModelCurve(host,curve){

 dockNumericChart(host,curve,[['Model P&L',r=>r.model_pnl],['Common-expiry P&L',r=>r.expiry_pnl]],'Hypothetical option profit and loss');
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
  const [greekLabel,greek]=dockChoice('Exposure measure',[['delta','Delta'],['gamma','Gamma'],['vega','Vega'],['theta','Theta'],['rho','Rho']],'delta'),plot=node('div','');const render=()=>{plot.replaceChildren();dockNumericChart(plot,m.exposure.map(x=>({...x,day:x.expiry+' '+x.strike})),[['Selected signed '+greek.value,x=>x.greeks[greek.value]]],'Selected exposure by expiry and strike');};greek.onchange=render;host.append(greekLabel,plot);render();
  labTable(host,['Expiry','Strike','Signed CE units','Signed PE units','Signed model value','Delta','Gamma','Vega','Theta','Rho','Model forward','Nominal DTE'],m.exposure.map(r=>[r.expiry,r.strike,r.ce_units,r.pe_units,r.signed_model_value,r.greeks.delta,r.greeks.gamma,r.greeks.vega,r.greeks.theta,r.greeks.rho,r.model_forward,r.days_to_nominal_expiry]));
 }else if(tool==='parity'){
  host.append(node('p','Matched same-expiry and same-strike CE/PE only. Unit straddle and parity use assumed premiums, not synchronized market quotes. Different IV assumptions can generate nonzero model residual. Not an arbitrage signal.'));
  labTable(host,['Expiry','Strike','Assumed straddle','Model straddle','Theory C−P','Assumed residual','Model residual','Same IV','Status'],m.comparisons.map(r=>[r.expiry,r.strike,r.assumed_straddle,r.model_straddle,r.theoretical_difference,r.assumed_parity_residual,r.model_parity_residual,r.state==='modeled'?String(r.same_iv):null,r.reason??'Hypothetical']));
 }else if(tool==='strikes'){
  const s=m.strike_comparison;if(!s){host.append(node('p','Strike evidence unavailable'));return;}
  host.append(node('p',s.method+' · assumed spot '+s.assumed_spot+' · valuation '+s.valuation_day));
  labTable(host,['Leg','Expiry','Nominal DTE','Strike','Side','Token','Moneyness','Strike distance (%)','Assumed entry','Model premium','Intrinsic','Time value','Assumed IV (%)','Observed premium','Observed OI','Signed units','Model P&L'],s.rows.map(x=>[x.leg,x.expiry,x.nominal_dte,x.strike,x.option_type,x.exchange_token,x.moneyness,x.distance_pct,x.assumed_entry,x.model_price,x.intrinsic,x.model_time_value,x.iv_pct,x.observed_premium,x.observed_oi,x.signed_units,x.signed_model_pnl]));
  host.append(dockButton('Export strike comparison',()=>dockDownload('greenbull-strike-comparison.json',JSON.stringify(s,null,2))));
 }else if(tool==='surface'){
  const s=m.surface;if(!s){host.append(node('p','Model surface unavailable'));return;}
  host.append(node('p',s.method+' · valuation '+s.valuation_day));
  labTable(host,['Expiry','Nominal DTE','Model forward','Observed forward'],s.forward_curve.map(x=>[x.expiry,x.days,x.model_forward,x.observed_forward]));
  labTable(host,['Expiry','Strike','Side','Token','Log moneyness','Assumed IV (%)','Inverse assumed IV (%)','Observed IV (%)','Status'],s.points.map(x=>[x.expiry,x.strike,x.option_type,x.exchange_token,x.log_moneyness,x.assumed_iv_pct,x.inverse_assumed_entry_iv_pct,x.observed_iv_pct,x.reason]));
  labTable(host,['Strike','Side','Near expiry','Far expiry','Assumed IV difference (pp)'],s.term.map(x=>[x.strike,x.option_type,x.near_expiry,x.far_expiry,x.assumed_iv_difference_pp]));
  labTable(host,['Expiry','Side','Left strike','Right strike','Assumed IV difference (pp)'],s.skew.map(x=>[x.expiry,x.option_type,x.left_strike,x.right_strike,x.assumed_iv_difference_pp]));
  host.append(dockButton('Export model curve evidence',()=>dockDownload('greenbull-model-surface.json',JSON.stringify(s,null,2))));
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
function dockDepth(host,l){
 const legs=l.draft?.legs||[];
 if(!legs.length){host.textContent='Select listed option contracts first. No verified order flow or market depth available.';return;}
 const status=node('p','No verified depth read. Select an authorized Groww account explicitly; no account fallback, no trading.'),result=node('div','');let revision=0;
 const [legLabel,leg]=dockChoice('Depth contract',legs.map((x,i)=>[String(i),x.expiry+' '+x.strike+' '+x.option_type+' · '+(x.exchange_token||'unmapped')]),'0');
 const [accountLabel,account]=dockChoice('Depth data account',[],''),[sideLabel,side]=dockChoice('Research direction',[['BUY','Buy'],['SELL','Sell']],'BUY'),[quantityLabel,quantity]=dockField('Hypothetical units','number',String(legs[0].quantity),{min:'1',max:'1000000',step:'1'});
 const reset=()=>{revision++;result.replaceChildren();status.textContent='Inputs changed; request fresh observed top book.';};
 leg.onchange=()=>{quantity.value=String(legs[Number(leg.value)].quantity);reset();};account.onchange=side.onchange=quantity.oninput=reset;
 const load=dockButton('Load authorized depth accounts',async()=>{
  const gen=epoch,req=++revision;try{const r=await api('/api/workspace/brokers');if(gen!==epoch||req!==revision||!host.isConnected)return;
   account.replaceChildren(new Option('Choose account',''));for(const x of r.items.filter(x=>x.provider==='groww'&&x.configured))account.append(new Option('Groww '+x.account,x.id));
   status.textContent='Choose an explicitly authorized Groww data account. No quotes fetched.';
  }catch(e){if(gen===epoch&&req===revision&&host.isConnected)status.textContent=e.message;}
 });
 const read=dockButton('Read observed top book',async()=>{
  const selected=legs[Number(leg.value)];if(!account.value||!selected?.exchange_token||!quantity.checkValidity()||!quantity.value){status.textContent='Choose account, mapped contract and valid units.';return;}
  const gen=epoch,req=++revision;read.disabled=true;result.replaceChildren();status.textContent='Reading exact authenticated contract…';
  try{const r=await api('/api/workspace/labs/options/depth',{account_id:account.value,underlying:l.draft.underlying,expiry:selected.expiry,option_type:selected.option_type,strike:selected.strike,exchange_token:selected.exchange_token,side:side.value,quantity:Number(quantity.value)});
   if(gen!==epoch||req!==revision||!host.isConnected)return;
   if(r.execution_eligible!==false||r.state!=='observed_top_book'||r.exchange_token!==selected.exchange_token||r.account_id!==account.value)throw Error('Unverified depth response');
   status.textContent=r.method;labTable(result,['Observed top-book measure','Value'],[['Broker time',new Date(r.broker_time_ms).toISOString()],['Received',new Date(r.received_time_ms).toISOString()],['Source',r.source],['Bid',r.bid],['Ask',r.ask],['Bid units',r.bid_quantity],['Ask units',r.ask_quantity],['Spread (bps)',r.spread_bps],['Displayed imbalance (%)',r.displayed_book_imbalance_pct],['Conditional top price',r.estimated_top_price],['Conditional cost to mid',r.estimated_cost_to_mid],['Executed order flow',null],['Deeper market impact',null]]);
   result.append(node('p','Snapshot only; not a streaming depth view or a fill permit.'));
  }catch(e){if(gen===epoch&&req===revision&&host.isConnected)status.textContent='Observed depth unavailable · '+e.message;}
  finally{if(host.isConnected)read.disabled=false;}
 });host.append(legLabel,load,accountLabel,sideLabel,quantityLabel,read,status,result);
}
function dockDownload(name,data,type='application/json'){
 const url=URL.createObjectURL(new Blob([data],{type}));try{const a=node('a','');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
}
// Only the Notebook reader calls this after matching the server scope, metadata
// and actual bytes to the retained SHA-256. The native bridge independently
// validates these exact fields and the typed Blob before saving a private file.
function dockVerifiedNotebookDownload(m,bytes){
 const url=URL.createObjectURL(new Blob([bytes],{type:m.content_type}));
 const exports=window.gbVerifiedNotebookExports??=new Map();
 exports.set(url,Object.freeze({attachment_id:m.attachment_id,filename:m.filename,
  content_type:m.content_type,size_bytes:m.size_bytes,sha256:m.sha256,download_only:true}));
 try{const a=node('a','');a.href=url;a.download=m.filename;document.body.append(a);a.click();a.remove();}
 finally{setTimeout(()=>{exports.delete(url);URL.revokeObjectURL(url);},10000);}
}
function dockEvidenceFill(host,tool,items,p,l){
 if(!items.length){host.textContent='Select instruments in the master Lab.';return;}
 const [label,pick]=dockChoice('Evidence instrument',items.map((x,i)=>[String(i),x.exchange+':'+x.symbol]),'0'),content=node('div','');pick.setAttribute('aria-label','Evidence instrument');host.append(label,content);
 const render=()=>{
  content.replaceChildren();const item=items[Number(pick.value)],r=item.report;
  content.append(node('p',item.exchange+':'+item.symbol+' · '+item.source+' · '+item.status),node('p','Evidence SHA-256 '+item.evidence_sha256));
  if(tool==='microscope'){labTable(content,['OHLC anatomy','Value'],Object.entries(r.microscope||{}));}
  else if(tool==='telescope'){labTable(content,['Observations','Start','End','Return (%)'],r.telescope.map(x=>[x.observations,x.start,x.end,x.return_pct]));}
  else if(tool==='dna'){labTable(content,['Start','End','Distance (pp)','Returns (%)'],r.dna.matches.map(x=>[x.start,x.end,x.distance_pp,x.returns_pct.join(', ')]));renderDNAValidation(content,r.dna);}
  else if(tool==='movement'){if(r.movement){const m=r.movement;content.append(node('p','Total '+m.total_pct+'% · residual '+m.rounding_residual_pp+' pp'));for(const c of m.components)content.append(dockButton(c.name+': '+c.contribution_pp+' pp',()=>movementDetail(m,c)));}else content.append(node('p','Insufficient observations'));}
  else if(tool==='distribution'){renderDistributionEvidence(content,r.distribution);}
  else if(tool==='financial'){labTable(content,['Metric','Frequency','Period','Value','Reason'],r.financial_ratios.map(x=>[x.metric,x.frequency,x.period,x.value,x.reason??'Matched']));}
  else if(tool==='timeline'){labTable(content,['Date','Close','Volume','Acquired'],r.timeline.map(x=>[x.day,x.close,x.volume,x.fetched_at]));}
  else if(tool==='research_export'){content.append(dockButton('Export selected evidence JSON',()=>dockDownload('greenbull-evidence.json',JSON.stringify(item,null,2))));}
  else if(tool==='replay'){dockReplay(content,item);}
  else if(tool==='workbench'){dockDataset(content,item);dockTransfer(content,l);dockDatasetTransform(content,l);}
  for(const caveat of r.limitations)content.append(node('p',caveat));
  if(!r.timeline.length)content.append(node('p','No stored observations available.'));
 };
 pick.onchange=render;render();
}
function replayCanonicalJSON(value){
 if(Array.isArray(value))return '['+value.map(replayCanonicalJSON).join(',')+']';
 if(value!==null&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+replayCanonicalJSON(value[k])).join(',')+'}';
 return JSON.stringify(value);
}
async function replayCheckpoint(item,index){
 const rows=item?.report?.timeline;
 // This panel consumes the existing daily evidence API. A checkpoint is the
 // selected historical prefix, never a reread of current data or a point-in-
 // time acquisition claim. Bind the source receipt AND instrument metadata.
 if(!Array.isArray(rows)||!rows.length||rows.length>120||!Number.isInteger(index)||index<0||index>=rows.length||
    ![item.exchange,item.symbol,item.source,item.status].every(v=>typeof v==='string'&&v.length>0&&v.length<=128)||
    !/^[a-f0-9]{64}$/.test(item.evidence_sha256||''))throw Error('Invalid replay evidence scope');
 const prefix=rows.slice(0,index+1);
 let previous='';
 for(const row of prefix){
  if(!row||Object.keys(row).sort().join(',')!=='close,day,fetched_at,volume'||
     typeof row.day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(row.day)||row.day<=previous||
     typeof row.close!=='string'||![row.volume,row.fetched_at].every(v=>v===null||typeof v==='string'))
   throw Error('Invalid observed history');
  previous=row.day;
 }
 const payload={version:1,format:'greenbull-research-replay-v1',mode:'historical_observation_replay',
  instrument:{exchange:item.exchange,symbol:item.symbol},source:item.source,source_status:item.status,timeframe:'daily',
  source_evidence_sha256:item.evidence_sha256,observation_index:index,as_of:prefix.at(-1).day,
  data_basis:'latest_stored_revisions',rows:prefix.map(row=>({...row})),point_in_time_verified:false,live:false,execution_eligible:false};
 if(!globalThis.crypto?.subtle||!globalThis.TextEncoder)throw Error('Replay checkpoint hash unavailable in this browser');
 const canonical=replayCanonicalJSON(payload);
 const hash=Array.from(new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256',new TextEncoder().encode(canonical))),b=>b.toString(16).padStart(2,'0')).join('');
 return {...payload,checkpoint_sha256:hash};
}
function dockReplay(host,item){
 const rows=item.report.timeline;
 if(!rows.length)return;
 const [label,slider]=dockField('Observation index','range','0',{min:'0',max:String(rows.length-1),step:'1'}),detail=node('div',''),clock=node('p','');
 slider.setAttribute('aria-label','Observation index');let timer=null;
 const stop=()=>{if(timer!==null){clearInterval(timer);timer=null;}play.textContent='Play observations';};
 const show=()=>{const i=Number(slider.value);detail.replaceChildren();clock.textContent='Observation '+(i+1)+' / '+rows.length+' · '+rows[i].day;labTable(detail,['Observation','Close','Volume','Acquired'],rows.slice(0,i+1).slice(-20).map(x=>[x.day,x.close,x.volume,x.fetched_at]));};
 const step=n=>{slider.value=String(Math.max(0,Math.min(rows.length-1,Number(slider.value)+n)));show();};
 const play=dockButton('Play observations',()=>{if(timer!==null){stop();return;}if(Number(slider.value)===rows.length-1)slider.value='0';show();play.textContent='Pause observations';timer=setInterval(()=>{if(!host.isConnected||!slider.isConnected||Number(slider.value)>=rows.length-1){stop();return;}step(1);},600);});
 dockRenderers.push({dispose:stop});
 slider.oninput=()=>{stop();show();};
 const exportStatus=node('p',''),exportButton=dockButton('Export replay checkpoint',async()=>{
  stop();if(exportButton.disabled)return;
  const gen=epoch,index=Number(slider.value),alive=()=>gen===epoch&&host.isConnected&&slider.isConnected&&exportButton.isConnected;
  exportButton.disabled=true;exportStatus.textContent='Preparing exact observed prefix…';
  try{
   const checkpoint=await replayCheckpoint(item,index);
   if(!alive())return;
   if(index!==Number(slider.value)){exportStatus.textContent='Observation changed; export again.';return;}
   dockDownload('greenbull-replay-checkpoint.json',JSON.stringify(checkpoint,null,2));
   exportStatus.textContent='Historical prefix exported · SHA-256 '+checkpoint.checkpoint_sha256;
  }catch(error){if(alive())exportStatus.textContent=error.message;}
  finally{if(alive())exportButton.disabled=false;}
 });
 exportStatus.setAttribute('role','status');
 host.append(node('p','Historical observation replay; latest stored revisions, not point-in-time or live.'),label,play,dockButton('Previous observation',()=>{stop();step(-1);}),dockButton('Next observation',()=>{stop();step(1);}),clock,exportButton,exportStatus,detail);show();
}
function dockDataset(host,item){
 const [fromLabel,from]=dockField('From observation','date',item.report.timeline[0]?.day??'');
 const [toLabel,to]=dockField('Through observation','date',item.report.timeline.at(-1)?.day??'');
 const [sortLabel,sort]=dockChoice('Sort observations',[['day','Date ascending'],['close','Close descending']],'day');
 const result=node('div','');let selected=[];
 const show=()=>{
  result.replaceChildren();selected=item.report.timeline.filter(x=>(!from.value||x.day>=from.value)&&(!to.value||x.day<=to.value));
  if(sort.value==='close')selected.sort((a,b)=>Number(b.close)-Number(a.close)||a.day.localeCompare(b.day));
  result.append(node('p',selected.length+' selected observations · source '+item.evidence_sha256));
  labTable(result,['Date','Close','Volume','Acquired'],selected.map(x=>[x.day,x.close,x.volume,x.fetched_at]));
 };
 host.append(node('p','Explicit read-only evidence selection, not a write to the market source.'),fromLabel,toLabel,sortLabel,dockButton('Apply data filter',show),dockButton('Export selected dataset',()=>dockDownload('greenbull-dataset.json',JSON.stringify({exchange:item.exchange,symbol:item.symbol,source_evidence_sha256:item.evidence_sha256,rows:selected,live:false},null,2))),result);show();
}
function dockScenario(host,l,p){
 const input=node('div');input.className='dock-option-grid';const result=node('div',''),status=node('p','');let rev=0;
 const fields=[['Spot shock (%)','spot_shift_pct',-90,200],['IV shift (pp)','iv_shift_pp',-100,100],['Elapsed days','elapsed_days',0,365],['Rate shift (pp)','rate_shift_pp',-20,20],['Scenario costs (INR)','cost',0,1000000000]];
 const controls={};for(const [name,key,min,max] of fields){const [label,control]=dockField(name,'number','0',{min:String(min),max:String(max),step:key==='elapsed_days'?'1':'any'});control.disabled=l.kind!=='options'&&key!=='spot_shift_pct';control.oninput=()=>{rev++;result.replaceChildren();status.textContent='Inputs changed; calculate again.';};controls[key]=control;input.append(label);}
 const calculate=dockButton('Compare what-if scenario',async()=>{
  const gen=epoch,req=++rev;result.replaceChildren();
  if(Object.values(controls).some(x=>!x.value||!x.checkValidity())){status.textContent='Invalid scenario input';return;}
  calculate.disabled=true;status.textContent='Calculating explicit scenario…';
  const assumptions=Object.fromEntries(Object.entries(controls).map(([k,v])=>[k,Number(v.value)]));
  try{const r=await api('/api/workspace/labs/scenario',{kind:l.kind,members:l.members,draft:l.draft??null,assumptions});
   if(gen!==epoch||req!==rev||!host.isConnected)return;
   if(r.live!==false||r.execution_eligible!==false)throw Error('Invalid scenario scope');
   status.textContent=r.method;
   if(l.kind==='options'){labTable(result,['Baseline P&L','Scenario P&L','Difference'],[[r.before_pnl,r.after_pnl,r.delta_pnl]]);labTable(result,['Greek','Baseline','Scenario'],Object.keys(r.before_greeks).map(k=>[k,r.before_greeks[k],r.after_greeks[k]]));}
   else labTable(result,['Baseline return (%)','Scenario return (%)','Difference (pp)'],[[r.before_return_pct,r.after_return_pct,r.delta_return_pct]]);
   result.append(dockButton('Export scenario comparison',()=>dockDownload('greenbull-scenario.json',JSON.stringify(r,null,2))));
  }catch(e){if(gen===epoch&&req===rev&&host.isConnected)status.textContent=e.message;}
  finally{if(gen===epoch&&host.isConnected)calculate.disabled=false;}
 });
 host.append(node('p','Independent what-if assumptions; never changes the Lab master or starts a strategy.'),input,calculate,status,result);
 dockBranchBoard(host,l,p,controls);
}
function sheetRelativeFill(cells,source,target){
 const key=/^[A-F](?:[1-9]|1[0-2])$/;
 if(!key.test(source)||!key.test(target)||!cells[source]?.startsWith('='))throw Error('Choose formula source and valid destination');
 const original=cells[source],sx=source.charCodeAt(0),sy=Number(source.slice(1)),tx=target.charCodeAt(0),ty=Number(target.slice(1));
 // Fill is syntax-only, not another evaluator. Tokenize exactly the bounded
 // formula language and reject quoted/escaped literals (unsupported by the
 // canonical Decimal evaluator) rather than rewriting identity-like text.
 const body=original.slice(1),tokens=[],scanner=/\s+|[0-9]+(?:\.[0-9]+)?|R_[A-Z][A-Z0-9_]{0,19}|[A-F](?:1[0-2]|[1-9])\b|GB\.[A-Z0-9]+|[A-Z]+|[()+*\/,:-]/gy;
 let offset=0;while(offset<body.length){
  scanner.lastIndex=offset;const m=scanner.exec(body);
  if(!m)throw Error('Unsupported formula syntax; quoted or escaped literals cannot be filled');
  if(!/^\s+$/.test(m[0]))tokens.push(m[0]);offset=scanner.lastIndex;
 }
 if(tokens.length>180)throw Error('Formula syntax limit');
 const aggregates=new Set(['SUM','AVG','MIN','MAX','COUNT','STDEV','MEDIAN']),marketOne=new Set(['GB.PRICE','GB.RSI','GB.SMA20','GB.VOLUME','GB.IV']),marketTwo=new Set(['GB.CLOSEAT','GB.VOLUMEAT']);
 let at=0;const peek=()=>tokens[at],take=()=>tokens[at++],need=x=>{if(take()!==x)throw Error('Invalid formula syntax');};
 function factor(){
  const token=take();
  if(token==='+'||token==='-'){factor();return;}
  if(token==='('){expr();need(')');return;}
  if(key.test(token||'')||/^[0-9]+(?:\.[0-9]+)?$/.test(token||''))return;
  if(!aggregates.has(token)&&!marketOne.has(token)&&!marketTwo.has(token))throw Error('Invalid formula syntax');
  need('(');
  if(aggregates.has(token)&&/^R_[A-Z][A-Z0-9_]{0,19}$/.test(peek()||'')){take();need(')');return;}
  if(aggregates.has(token)&&key.test(peek()||'')&&tokens[at+1]===':'){
   take();take();if(!key.test(take()||''))throw Error('Invalid formula range');need(')');return;
  }
  let count=1;expr();while(peek()===','){take();expr();count++;}need(')');
  if(count>72||(marketOne.has(token)&&count!==1)||(marketTwo.has(token)&&count!==2))throw Error('Invalid formula arity');
 }
 function term(){factor();while(peek()==='*'||peek()==='/'){take();factor();}}
 function expr(){term();while(peek()==='+'||peek()==='-'){take();term();}}
 expr();if(at!==tokens.length)throw Error('Invalid formula syntax');
 const output={...cells};
 for(let row=Math.min(sy,ty);row<=Math.max(sy,ty);row++)for(let col=Math.min(sx,tx);col<=Math.max(sx,tx);col++){
  const shifted=original.replace(/\b([A-F])(1[0-2]|[1-9])\b/g,(_,letter,n)=>{
   const x=letter.charCodeAt(0)+col-sx,y=Number(n)+row-sy;
   if(x<65||x>70||y<1||y>12)throw Error('Fill would move a cell reference outside the sheet');
   return String.fromCharCode(x)+y;
  });
  if(shifted.length>96)throw Error('Filled formula exceeds cell limit');
  output[String.fromCharCode(col)+row]=shifted;
 }
 return output;
}
function dockSheet(host,p,l,workspace=l){
 p.cells??={};let revision=0,last=null,lastGraph=null,graphPending=false;
 const status=node('p','Editable 12 × 6 research grid. =A1+B1, =SUM(A1:B2), =AVG(A1:B2), =GB.PRICE(A1), =GB.RSI(A1), =GB.SMA20(A1), =GB.VOLUME(A1). Market functions use selected Lab members only; daily stored observations.');
 const wrap=node('div','');wrap.className='dock-sheet-wrap';const table=node('table','');table.className='dock-sheet';
 const head=table.createTHead().insertRow();head.append(node('th',''));for(const col of 'ABCDEF')head.append(node('th',col));
 const outputs={},inputs={};const body=table.createTBody(),viewHost=node('div','');
 function invalidate(){revision++;last=null;lastGraph=null;viewHost.replaceChildren();for(const output of Object.values(outputs)){output.textContent='';output.title='';}status.textContent='Edited · calculate to refresh formula results.';}
 dockLinkedSheetViews.set(p.id,{host,invalidate:()=>{if(lastGraph||graphPending)invalidate();}});
 for(let i=1;i<=12;i++){
  const tr=body.insertRow();tr.append(node('th',String(i)));
  for(const col of 'ABCDEF'){
   const key=col+i,td=tr.insertCell(),input=node('input',''),out=node('output','');
   input.maxLength=96;input.value=p.cells[key]||'';input.setAttribute('aria-label','Cell '+key);
   input.oninput=()=>{if(input.value)p.cells[key]=input.value;else delete p.cells[key];invalidate();dockTouch();};
   td.append(input,out);inputs[key]=input;outputs[key]=out;
  }
 }
 wrap.append(table);host.append(status,wrap);
 const metaHost=node('fieldset',''),summary=node('p','');metaHost.append(node('legend','Sheet settings'));
 const keyPattern=/^[A-F](?:[1-9]|1[0-2])$/;
 const [rangeNameLabel,rangeName]=dockField('Named range (R_NAME)','text','R_VALUES',{maxlength:'22'}),
  [rangeFromLabel,rangeFrom]=dockField('Range from','text','A1',{maxlength:'3'}),
  [rangeToLabel,rangeTo]=dockField('Range through','text','A3',{maxlength:'3'});
 const [cellLabel,cellKey]=dockField('Format or validate cell','text','A1',{maxlength:'3'}),
  [fmtLabel,fmt]=dockChoice('Display format',[['number','Decimal'],['percent','Percent']], 'number'),
  [decLabel,dec]=dockField('Decimal places','number','2',{min:'0',max:'6',step:'1'}),
  [ruleLabel,rule]=dockChoice('Validation',[['number','Number'],['text','Nonempty text'],['nonempty','Nonempty']], 'number'),
  [minLabel,min]=dockField('Optional numeric minimum','text','',{maxlength:'32'}),
  [maxLabel,max]=dockField('Optional numeric maximum','text','',{maxlength:'32'});
 const columns=[['','None'],...[...'ABCDEF'].map(c=>[c,c])],view=p.sheet_settings?.view||{};
 const [filterLabel,filterColumn]=dockChoice('Filter column',columns,view.filter_column||''),
  [containsLabel,contains]=dockField('Filter contains','text',view.contains||'',{maxlength:'64'}),
  [sortLabel,sortColumn]=dockChoice('Sort numeric column',columns,view.sort_column||''),
  [directionLabel,direction]=dockChoice('Sort direction',[['asc','Ascending'],['desc','Descending']],view.direction||'asc'),
  [chartLabel,chartColumn]=dockChoice('Chart numeric column',columns,view.chart_column||'');
 function showMeta(){summary.textContent=JSON.stringify(p.sheet_settings||{});}
 function changeMeta(key,change){
  const settings=structuredClone(p.sheet_settings||{});settings[key]=change;
  p.sheet_settings=settings;invalidate();dockTouch();showMeta();
 }
 function keyed(key,name,value,maxKeys){
  const entries={...(p.sheet_settings?.[key]||{})};
  if(value===null)delete entries[name];else entries[name]=value;
  if(Object.keys(entries).length>maxKeys){status.textContent='Sheet setting limit reached';return;}
  changeMeta(key,entries);
 }
 metaHost.append(rangeNameLabel,rangeFromLabel,rangeToLabel,dockButton('Save named range',()=>{
  const n=rangeName.value.trim().toUpperCase(),a=rangeFrom.value.trim().toUpperCase(),b=rangeTo.value.trim().toUpperCase();
  if(!/^R_[A-Z][A-Z0-9_]{0,19}$/.test(n)||!keyPattern.test(a)||!keyPattern.test(b)){status.textContent='Invalid named range';return;}keyed('named_ranges',n,[a,b],8);
 }),dockButton('Remove named range',()=>keyed('named_ranges',rangeName.value.trim().toUpperCase(),null,8)),
 cellLabel,fmtLabel,decLabel,dockButton('Save display format',()=>{
  const k=cellKey.value.trim().toUpperCase();if(!keyPattern.test(k)||!dec.checkValidity()||dec.value===''){status.textContent='Invalid format';return;}
  keyed('formats',k,{kind:fmt.value,decimals:Number(dec.value)},24);
 }),dockButton('Remove display format',()=>keyed('formats',cellKey.value.trim().toUpperCase(),null,24)),
 ruleLabel,minLabel,maxLabel,dockButton('Save validation',()=>{
  const k=cellKey.value.trim().toUpperCase(),v={kind:rule.value},bounds=/^[+-]?[0-9]+(?:\.[0-9]+)?$/;
  if(!keyPattern.test(k)){status.textContent='Invalid validation cell';return;}
  for(const [name,input] of [['min',min],['max',max]])if(input.value!==''){
   if(rule.value!=='number'||!bounds.test(input.value)||Math.abs(Number(input.value))>1e20){status.textContent='Invalid numeric validation bound';return;}
   v[name]=input.value;
  }
  if('min' in v&&'max' in v&&Number(v.min)>Number(v.max)){status.textContent='Inverted validation bounds';return;}
  keyed('validation',k,v,24);
 }),dockButton('Remove validation',()=>keyed('validation',cellKey.value.trim().toUpperCase(),null,24)),
 filterLabel,containsLabel,sortLabel,directionLabel,chartLabel,dockButton('Save filter sort and chart view',()=>{
  const v={};if(filterColumn.value){v.filter_column=filterColumn.value;v.contains=contains.value;}
  if(sortColumn.value){v.sort_column=sortColumn.value;v.direction=direction.value;}
  if(chartColumn.value)v.chart_column=chartColumn.value;changeMeta('view',v);
 }),summary);showMeta();host.append(metaHost,viewHost);
 const [fillFromLabel,fillFrom]=dockField('Fill formula from','text','A1',{maxlength:'3'}),
  [fillToLabel,fillTo]=dockField('Fill formula through','text','A1',{maxlength:'3'});
 host.append(fillFromLabel,fillToLabel,dockButton('Fill relative formula range',()=>{
  try{const next=sheetRelativeFill(p.cells,fillFrom.value.trim().toUpperCase(),fillTo.value.trim().toUpperCase());
   if(!confirm('Replace the selected formula rectangle?'))return;p.cells=next;
   for(const [k,input] of Object.entries(inputs))input.value=p.cells[k]||'';invalidate();dockTouch();
  }catch(e){status.textContent=e.message;}
 }));
 function renderView(r){
  if(!r.view)return;const rows=r.view.rows;
  if(!Array.isArray(rows)||rows.length>12||new Set(rows).size!==rows.length||rows.some(i=>!Number.isInteger(i)||i<1||i>12))throw Error('Invalid filtered sheet rows');
  labTable(viewHost,['Original row',...'ABCDEF'],rows.map(i=>[i,...[...'ABCDEF'].map(c=>{
   const v=r.cells[c+i];return v?.error?'#'+v.error:v?.display??v?.value??'';
  })]));
  const chart=r.view.chart;if(!chart)return;
  if(typeof chart.column!=='string'||!(/^[A-F]$/).test(chart.column)||!Array.isArray(chart.points)||chart.points.length!==rows.length||
    chart.points.some((point,i)=>point.row!==rows[i]||point.cell!==chart.column+rows[i]||
     (point.value!==null&&(typeof point.value!=='string'||!Number.isFinite(Number(point.value))||r.cells[point.cell]?.value!==point.value))))throw Error('Invalid chart cell evidence');
  viewHost.append(node('h4','Calculated column '+chart.column+' · original row identities'));
  const scale=Math.max(1,...chart.points.map(point=>Math.abs(Number(point.value||0))));
  for(const point of chart.points){
   const item=node('div',''),title=node('span',point.cell+' · '+(point.value??'Unavailable'));item.append(title);
   if(point.value!==null){const bar=node('span','');bar.style.display='inline-block';bar.style.width=(100*Math.abs(Number(point.value))/scale)+'%';bar.style.maxWidth='100%';bar.style.height='6px';bar.style.backgroundColor=Number(point.value)<0?'#ff4057':'#00d084';item.append(bar);}
   viewHost.append(item);
  }
 }
 const calc=dockButton('Calculate sheet',async()=>{
  invalidate();const gen=epoch,req=++revision;calc.disabled=true;status.textContent='Calculating with current Lab selection…';
  try{const args={kind:l.kind,members:l.members,cells:structuredClone(p.cells)};if(p.sheet_settings&&Object.keys(p.sheet_settings).length)args.sheet_settings=structuredClone(p.sheet_settings);
   let r,graph=null,chosen=null;
   if(dockGraphNeeded(workspace)){
    const mutation=dockMutation;graphPending=true;const lab=dockGraphInput(workspace);graph=await api('/api/workspace/labs/sheet/graph',{lab});
    chosen=await dockGraphMatch(graph,lab,p.id);if(mutation!==dockMutation||!host.isConnected)return;r=chosen.result;
   }else r=p.sheet_pins?.length?await api('/api/workspace/labs/sheet/snapshot',{...args,report_ids:p.sheet_pins}):await api('/api/workspace/labs/sheet',args);
   if(gen!==epoch||req!==revision||!host.isConnected)return;
   const same=(a,b)=>a===b||(a!==null&&b!==null&&typeof a==='object'&&typeof b==='object'&&Array.isArray(a)===Array.isArray(b)&&Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&same(a[k],b[k])));
   if(args.sheet_settings&&!same(args.sheet_settings,r.sheet_settings))throw Error('Sheet settings evidence mismatch');
   const refsByCell=sheetEvidenceForGrid(r,outputs);
   const titles=Object.fromEntries(Object.entries(refsByCell).map(([key,refs])=>[key,refs.map(x=>x.exchange+':'+x.symbol+' '+x.field+' '+x.day+' acquired '+x.fetched_at+(x.report_id?' · saved '+x.report_id+' · '+x.evidence_sha256:'')).join('; ')]));
   for(const [key,out] of Object.entries(outputs)){const cell=r.cells[key];out.textContent=cell?(cell.error?'#'+cell.error:cell.display??cell.value??''):'';const links=(chosen?.references?.[key]||[]).map(x=>'Sheet '+x.sheet_id+' '+x.cell+' input '+x.input_sha256);out.title=[titles[key],...links].filter(Boolean).join('; ');}
   renderView(r);last=r;lastGraph=graph;status.textContent=(graph?'Linked pinned workbook '+graph.evidence_sha256.slice(0,12):r.snapshot_mode?'Pinned saved snapshots':'Calculated')+' · '+Object.keys(refsByCell).length+' source-linked cells';
  }catch(e){if(gen===epoch&&req===revision&&host.isConnected)status.textContent=e.message;}
  finally{graphPending=false;if(gen===epoch&&host.isConnected)calc.disabled=false;}
 });
 const insert=dockButton('Insert selected symbols in A column',()=>{
  if(!l.members.length)return;
  if(Object.keys(p.cells).some(k=>k.startsWith('A'))&&!confirm('Replace selected A-column cells?'))return;
  l.members.forEach((m,i)=>{const key='A'+(i+1);p.cells[key]=m.exchange+':'+m.symbol;inputs[key].value=p.cells[key];});invalidate();dockTouch();
 });
 const exportButton=dockButton('Export calculated CSV',()=>{
  if(!last){status.textContent='Calculate the sheet before exporting';return;}
  const quote=v=>{let t=String(v??'');if(t&&('=+-@'.includes(t[0])||[9,13].includes(t.charCodeAt(0)))&&!/^-?[0-9]+([.][0-9]+)?$/.test(t))t="'"+t;return '"'+t.replaceAll('"','""')+'"';};
  const lines=[];for(let i=1;i<=12;i++)lines.push([...('ABCDEF')].map(c=>{const r=last.cells[c+i];return quote(r?.error?'#'+r.error:r?.value);}).join(','));
  const url=URL.createObjectURL(new Blob([lines.join(String.fromCharCode(13,10))],{type:'text/csv;charset=utf-8'}));try{const a=node('a','');a.href=url;a.download='greenbull-research-sheet.csv';document.body.append(a);a.click();a.remove();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
 });
 const xlsx=node('input','');xlsx.type='file';xlsx.accept='.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';xlsx.setAttribute('aria-label','Literal XLSX workbook');
 const importXlsx=dockButton('Import literal XLSX',async()=>{
  const file=xlsx.files?.[0];if(!file||file.size>32768){status.textContent='Select a literal XLSX file of at most 32 KiB';return;}
  if(Object.keys(p.cells).length&&!confirm('Replace sheet cells with literal workbook values?'))return;
  const gen=epoch,req=++revision,previous=JSON.stringify(p.cells);importXlsx.disabled=true;
  try{const bytes=new Uint8Array(await file.arrayBuffer());const workbook=btoa(Array.from(bytes,b=>String.fromCharCode(b)).join(''));
   const r=await api('/api/workspace/labs/sheet/xlsx/import',{workbook});
   if(gen!==epoch||req!==revision||!host.isConnected||previous!==JSON.stringify(p.cells))return;
   if(r.execution_eligible!==false||r.live!==false)throw Error('Invalid workbook scope');
   p.cells=r.cells;delete p.sheet_pins;for(const [key,input] of Object.entries(inputs))input.value=p.cells[key]||'';invalidate();dockTouch();status.textContent='Literal XLSX imported; no formula execution';
  }catch(e){if(gen===epoch&&req===revision&&host.isConnected)status.textContent=e.message;}finally{if(host.isConnected)importXlsx.disabled=false;}
 });
 const exportXlsx=dockButton('Export calculated XLSX',async()=>{
  if(dockGraphNeeded(workspace)){
   if(!lastGraph){status.textContent='Calculate linked workbook before exporting';return;}
   const gen=epoch,req=++revision,mutation=dockMutation,expected=lastGraph.evidence_sha256;exportXlsx.disabled=true;
   try{
    const r=await api('/api/workspace/labs/sheet/graph/xlsx',{lab:dockGraphInput(workspace),expected_sha256:expected});
    if(gen!==epoch||req!==revision||mutation!==dockMutation||!host.isConnected||lastGraph?.evidence_sha256!==expected)return;
    if(r.execution_eligible!==false||r.live!==false||r.evidence_sha256!==expected)throw Error('Linked workbook export receipt mismatch');
    const bytes=Uint8Array.from(atob(r.workbook),ch=>ch.charCodeAt(0));dockDownload('greenbull-linked-workbook.xlsx',bytes,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    status.textContent='Linked workbook XLSX exported · '+expected.slice(0,12)+' · formulas are inert input strings';
   }catch(e){if(gen===epoch&&req===revision&&host.isConnected)status.textContent=e.message;}finally{if(host.isConnected)exportXlsx.disabled=false;}
   return;
  }
  const gen=epoch,req=++revision;exportXlsx.disabled=true;
  try{const body={kind:l.kind,members:l.members,cells:structuredClone(p.cells),report_ids:p.sheet_pins||[]};if(p.sheet_settings)body.sheet_settings=structuredClone(p.sheet_settings);const r=await api('/api/workspace/labs/sheet/xlsx/export',body);
   if(gen!==epoch||req!==revision||!host.isConnected)return;
   if(r.execution_eligible!==false||r.live!==false)throw Error('Invalid workbook scope');
   const bytes=Uint8Array.from(atob(r.workbook),ch=>ch.charCodeAt(0));dockDownload('greenbull-research.xlsx',bytes,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');status.textContent='Workbook exported · '+r.evidence_sha256.slice(0,12);
  }catch(e){if(gen===epoch&&req===revision&&host.isConnected)status.textContent=e.message;}finally{if(host.isConnected)exportXlsx.disabled=false;}
 });
 const exportGraph=dockButton('Export linked workbook JSON',()=>{
  if(!lastGraph){status.textContent='Calculate linked sheets before exporting';return;}
  dockDownload('greenbull-linked-workbook.json',JSON.stringify(lastGraph,null,2));
 });
 host.append(calc,insert,exportButton,xlsx,importXlsx,exportXlsx,exportGraph);dockSheetArtifacts(host,p,l,invalidate,inputs);
 dockGraphPicker(host,p,workspace,inputs,invalidate,status);
}
"""

JS = lab_sheet_graph.JS + JS

"""Existing Options Lab adapters for exact expiry risk and scenario sensitivity."""
from .lab_model_sensitivity_sheet import JS as MODEL_SENSITIVITY_SHEET_JS
CSS = """
.dock-risk-editor{border-top:1px solid #64748b55;padding:8px 0;min-width:0}
.dock-risk-fields{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.dock-risk-fields label{display:flex;flex-direction:column;min-width:0}
.dock-risk-fields input,.dock-risk-fields select{width:100%;box-sizing:border-box;min-width:0}
.dock-risk-leg{padding:8px 0;border-bottom:1px solid #64748b55}
.dock-risk-matrix{overflow:auto;max-height:25rem}
.dock-risk-matrix table{border-collapse:collapse;min-width:max-content;width:100%}
.dock-risk-matrix th,.dock-risk-matrix td{padding:6px;border:1px solid #64748b66;text-align:right;font-variant-numeric:tabular-nums}
.dock-risk-matrix th{position:sticky;top:0;background:var(--panel,#172033);color:#fff}
.dock-risk-matrix button{width:100%;min-height:28px;font-size:.85em}
.dock-risk-detail{padding:8px;border-left:2px solid #60a5fa}
@media(max-width:700px){.dock-risk-fields{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""
JS=r"""
const DOCK_RISK_TOOLS=['option_risk','option_sensitivity'];
function riskLegIdentity(l){
 const strike=String(Number(l.strike));
 return {expiry:l.expiry,option_type:l.option_type,strike,side:l.side,quantity:l.quantity,exchange_token:l.exchange_token};
}
function riskDefault(draft){
 return {legs:draft.legs.map(l=>({identity:riskLegIdentity(l),role:'research',lot_size:null,entry_cost:'0',exit_cost:'0'})),
  branches:[],grid:{spot_min_pct:-20,spot_max_pct:20,spot_step_pct:5,iv_shifts_pp:[-10,-5,0,5,10],elapsed_days:0,rate_shift_pp:'0'}};
}
function riskSameLegs(a,b){
 return JSON.stringify((a?.legs||[]).map(riskLegIdentity))===JSON.stringify((b?.legs||[]).map(riskLegIdentity));
}
function riskDecimal(input,optional=false){
 if(optional&&input.value==='')return null;
 if(input.value===''||!input.checkValidity()||!/^[-]?[0-9]+(?:\.[0-9]+)?$/.test(input.value))throw Error('Invalid '+input.closest('label').textContent);
 return input.value;
}
function riskInteger(input,optional=false){
 if(optional&&input.value==='')return null;
 const v=Number(riskDecimal(input));
 if(!Number.isSafeInteger(v))throw Error('Integer required');
 return v;
}
function riskField(grid,label,value,min,max,step){
 const [wrap,input]=dockField(label,'number',value,{min:String(min),max:String(max),step:String(step)});
 input.setAttribute('aria-label',label);grid.append(wrap);return input;
}
function riskChoice(grid,label,choices,value){
 const [wrap,input]=dockChoice(label,choices,value);
 input.setAttribute('aria-label',label);grid.append(wrap);return input;
}
function riskText(grid,label,value,max=60){
 const [wrap,input]=dockField(label,'text',value,{maxlength:String(max)});
 input.setAttribute('aria-label',label);grid.append(wrap);return input;
}
function dockRiskMaster(host,l){
 if(!l.draft?.legs?.length)return;
 const section=node('section','');section.className='dock-risk-editor';
 section.append(node('h4','Option risk assumptions'),node('p','Exact selected leg identities. Lots and costs are explicit research assumptions, not verified broker terms. These inputs follow the Lab and persist with pinned selections.'));
 if(!l.risk_terms){
  section.append(dockButton('Enable option risk terms',()=>{l.risk_terms=riskDefault(l.draft);dockChange();}));
  host.append(section);return;
 }
 const terms=l.risk_terms,status=node('p','');status.setAttribute('role','status');
 const save=(edit)=>{
  try{edit();dockChange();}catch(e){status.textContent=e.message;}
 };
 section.append(dockButton('Reset option risk terms',()=>{
  if(confirm('Reset roles, cost assumptions, scenario branches and sensitivity grid?')){delete l.risk_terms;dockChange();}
 }));
 for(const [i,t] of terms.legs.entries()){
  const line=node('div','');line.className='dock-risk-leg';
  const l0=l.draft.legs[i],prefix='Risk leg '+(i+1);
  line.append(node('strong',prefix+' · '+l0.expiry+' '+l0.strike+' '+l0.option_type+' · '+l0.side+' ×'+l0.quantity));
  const grid=node('div','');grid.className='dock-risk-fields';
  const role=riskChoice(grid,prefix+' role',[['research','Research'],['primary','Primary'],['hedge','Hedge'],['adjustment','Adjustment']],t.role);
  const lot=riskField(grid,prefix+' assumed lot size',t.lot_size,1,1000000,1);
  const entry=riskField(grid,prefix+' entry cost INR',t.entry_cost,0,1000000000000,.01);
  const exit=riskField(grid,prefix+' exit cost INR',t.exit_cost,0,1000000000000,.01);
  line.append(grid,dockButton('Apply risk leg '+(i+1),()=>save(()=>{
   const size=riskInteger(lot,true);
   if(size!==null&&l0.quantity%size)throw Error('Selected quantity is not a whole number of assumed lots');
   const next={identity:riskLegIdentity(l0),role:role.value,lot_size:size,entry_cost:riskDecimal(entry),exit_cost:riskDecimal(exit)};
   terms.legs[i]=next;
  })));
  section.append(line);
 }
 dockRiskGrid(section,l,save);
 dockRiskBranches(section,l,save);
 section.append(status);host.append(section);
}
function dockRiskGrid(host,l,save){
 const terms=l.risk_terms,g=terms.grid,grid=node('div','');grid.className='dock-risk-fields';
 host.append(node('h4','Sensitivity grid'),node('p','Choose 2–21 spot points and 1–9 IV shifts. IV shifts are percentage points, applied to every selected leg.'));
 const low=riskField(grid,'Grid minimum spot shift (%)',g.spot_min_pct,-90,200,1);
 const high=riskField(grid,'Grid maximum spot shift (%)',g.spot_max_pct,-90,200,1);
 const step=riskField(grid,'Grid spot step (%)',g.spot_step_pct,1,50,1);
 const iv=riskText(grid,'Grid IV shifts (pp)',g.iv_shifts_pp.join(', '),50);
 const elapsed=riskField(grid,'Grid elapsed days',g.elapsed_days,0,365,1);
 const rate=riskField(grid,'Grid rate shift (pp)',g.rate_shift_pp,-20,20,.01);
 host.append(grid,dockButton('Apply sensitivity grid',()=>save(()=>{
  const a=riskInteger(low),b=riskInteger(high),s=riskInteger(step);
  if(b<=a||(b-a)%s||(b-a)/s+1>21)throw Error('Choose 2–21 equally spaced spot points');
  const parts=iv.value.split(',').map(x=>x.trim());
  if(parts.some(x=>!/^[-]?[0-9]+$/.test(x)))throw Error('IV shifts must be comma-separated integers');
  const shifts=parts.map(Number);
  if(!shifts.length||shifts.length>9||shifts.some((x,i)=>x<-100||x>100||i&&x<=shifts[i-1]))throw Error('Use 1–9 unique increasing IV shifts, from -100 to 100');
  terms.grid={spot_min_pct:a,spot_max_pct:b,spot_step_pct:s,iv_shifts_pp:shifts,elapsed_days:riskInteger(elapsed),rate_shift_pp:riskDecimal(rate)};
 })));
}
function dockRiskBranches(host,l,save){
 const terms=l.risk_terms,editor=node('div','');
 host.append(node('h4','Named multi-leg scenarios'),node('p','Each scenario applies an independent spot, elapsed time, rate and per-leg IV change to the same baseline.'));
 const open=(prior=null)=>{
  editor.replaceChildren();if(!prior&&terms.branches.length>=6)return;
  const fields=node('div','');fields.className='dock-risk-fields';
  const name=riskText(fields,'Option scenario name',prior?.name??'');
  const spot=riskField(fields,'Scenario spot shift (%)',prior?.spot_shift_pct??'0',-90,200,.01);
  const time=riskField(fields,'Scenario elapsed days',prior?.elapsed_days??0,0,365,1);
  const rate=riskField(fields,'Scenario rate shift (pp)',prior?.rate_shift_pp??'0',-20,20,.01);
  const iv=l.draft.legs.map((_,i)=>riskField(fields,'Scenario leg '+(i+1)+' IV shift (pp)',prior?.iv_shifts_pp[i]??'0',-100,100,.01));
  editor.append(node('p',prior?'Editing '+prior.name:'New scenario'),fields,
   dockButton('Save option scenario',()=>save(()=>{
    const title=name.value.trim();if(!title||terms.branches.some(b=>b!==prior&&b.name.toLowerCase()===title.toLowerCase()))throw Error('Enter a unique scenario name');
    const next={name:title,spot_shift_pct:riskDecimal(spot),elapsed_days:riskInteger(time),rate_shift_pp:riskDecimal(rate),iv_shifts_pp:iv.map(x=>riskDecimal(x))};
    if(prior)terms.branches=terms.branches.map(b=>b===prior?next:b);else terms.branches.push(next);
   })));
  if(prior)editor.append(dockButton('Cancel scenario edit',()=>open()));
 };
 for(const b of terms.branches){
  const details=node('details','');
  details.append(node('summary',b.name+' · spot '+b.spot_shift_pct+'% · '+b.elapsed_days+' days'),
   node('p','Rate shift '+b.rate_shift_pp+' pp · per-leg IV shifts '+b.iv_shifts_pp.join(', ')),
   dockButton('Edit option scenario '+b.name,()=>open(b)),
   dockButton('Remove option scenario '+b.name,()=>save(()=>{terms.branches=terms.branches.filter(x=>x!==b);})));
  host.append(details);
 }
 host.append(editor);open();
}
function riskLegRows(rows){
 return rows.map(x=>[x.leg_index+1,x.identity.expiry,x.identity.strike+' '+x.identity.option_type,x.identity.side,x.identity.quantity,x.role,x.nominal_dte,x.iv_pct,x.model_premium,x.signed_model_value,x.gross_pnl,x.cost,x.net_pnl]);
}
function riskLegTable(host,rows){
 labTable(host,['Leg','Expiry','Contract','Side','Units','Role','DTE','IV %','Model premium','Signed value','Gross P&L','Cost','Net P&L'],riskLegRows(rows));
}
function riskEnvelope(host,g,spot){
 host.append(node('h4',(g.standalone_only?'Standalone expiry group ':'Combined expiry ')+g.expiry));
 labTable(host,['Metric','Value'],[['Net entry cash INR',g.net_entry_cash],['Assumed round-trip costs INR',g.round_trip_cost],
  ['Maximum profit INR',g.upside_unbounded?'Unbounded':g.maximum_profit],
  ['Maximum loss INR',g.downside_loss_unbounded?'Unbounded':g.maximum_loss],
  ['Minimum P&L INR',g.downside_loss_unbounded?'Unbounded loss':g.minimum_pnl],
  ['Maximum P&L INR',g.upside_unbounded?'Unbounded profit':g.maximum_pnl],
  ['High-spot tail slope',g.tail_slope],['Break-even spots',g.break_even_spots.join(', ')||'None isolated']]);
 if(g.zero_intervals.length)labTable(host,['Zero P&L interval from','Through'],g.zero_intervals.map(x=>[x.from_spot,x.to_spot??'Infinity']));
 const curve=g.vertices.map(x=>({...x}));
 const tail=curve.at(-1),end=Math.max(Number(spot)*1.2,Number(tail.spot)*1.2,Number(tail.spot)+1,...g.break_even_spots.map(Number));
 curve.push({spot:String(end),pnl:String(Number(tail.pnl)+(end-Number(tail.spot))*Number(g.tail_slope))});
 // Actual strike spacing; the shared numeric renderer is observation-index based.
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
 svg.setAttribute('viewBox','0 0 640 230');svg.setAttribute('role','img');svg.setAttribute('aria-label','Terminal payoff by actual underlying price');
 svg.classList.add('dock-curve');
 const vals=curve.map(x=>Number(x.pnl)),lo=Math.min(0,...vals),hi=Math.max(0,...vals),span=hi-lo||1;
 const x=v=>55+560*Number(v)/end,y=v=>195-175*(v-lo)/span;
 const elem=(tag,attrs,text)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;svg.append(e);};
 for(const v of [lo,0,hi]){elem('line',{x1:55,x2:615,y1:y(v),y2:y(v),stroke:'currentColor','stroke-opacity':v===0?.65:.15});elem('text',{x:2,y:y(v)+4,fill:'currentColor','font-size':11},Number(v.toPrecision(4)).toString());}
 elem('polyline',{points:curve.map(r=>x(r.spot)+','+y(Number(r.pnl))).join(' '),fill:'none',stroke:'#10b981','stroke-width':2.5});
 for(const b of g.break_even_spots)elem('circle',{cx:x(b),cy:y(0),r:4,fill:'#f59e0b'});
 elem('text',{x:55,y:218,fill:'currentColor','font-size':11},'0');elem('text',{x:615,y:218,fill:'currentColor','font-size':11,'text-anchor':'end'},end.toFixed(2));
 host.append(svg,node('p','Plot extends to a finite displayed spot. Tail direction and exact risk bounds are reported above.'));
 labTable(host,['From spot','To spot','P&L at start','P&L at end','Slope'],g.segments.map(s=>[s.from_spot,s.to_spot??'Infinity',s.from_pnl,s.to_pnl,s.slope]));
}
function riskSummary(host,r){
 host.append(node('h4','Cost-aware theoretical baseline'),
  node('p','Assumed spot '+r.baseline.spot+' · '+r.baseline.valuation_day+' · model only. Not a live quote.'));
 labTable(host,['Metric','INR'],[['Gross P&L',r.baseline.gross_pnl],['Total assumed round-trip costs',r.total_assumed_cost],['Net theoretical P&L',r.baseline.net_pnl]]);
 riskLegTable(host,r.baseline.legs);
 labTable(host,['Role','Legs','Signed value','Gross P&L','Costs','Net P&L'],r.role_attribution.map(x=>[x.role,x.legs,x.signed_model_value,x.gross_pnl,x.costs,x.net_pnl]));
 labTable(host,['Leg','Contract','Token','Role','Assumed lot size','Assumed lots','Observed premium','Verified'],r.identities.map(x=>[x.leg_index+1,x.expiry+' '+x.strike+' '+x.option_type,x.exchange_token,x.role,x.assumed_lot_size,x.assumed_lots,x.observed_premium,String(x.contract_verified)]));
}
function riskMatrix(host,r){
 const g=r.grid,wrap=node('div','');wrap.className='dock-risk-matrix';
 host.append(node('h4','Spot × IV sensitivity'),node('p',g.method+' · elapsed '+g.elapsed_days+' days · rate shift '+g.rate_shift_pp+' pp'));
 labTable(host,['Known cells','Unknown cells','Sampled minimum INR','Sampled maximum INR'],[[g.known_cells,g.unknown_cells,g.sampled_minimum_net_pnl,g.sampled_maximum_net_pnl]]);
 const table=node('table',''),head=node('thead',''),tr=node('tr','');
 tr.append(node('th','IV pp / Spot %'));for(const s of g.spot_shifts_pct)tr.append(node('th',String(s)));head.append(tr);table.append(head);
 const body=node('tbody',''),detail=node('p','Select a cell to inspect the exact assumptions.');detail.className='dock-risk-detail';detail.setAttribute('role','status');
 for(const row of g.rows){
  const line=node('tr','');line.append(node('th',String(row.iv_shift_pp)));
  for(const cell of row.cells){
   const td=node('td',''),value=cell.net_pnl;
   const b=dockButton(value??'Unavailable',()=>{detail.textContent='Spot shift '+cell.spot_shift_pct+'% · spot '+cell.spot+' · IV shift '+row.iv_shift_pp+' pp · net P&L '+(value??'Unavailable')+' · change from baseline '+(cell.change_from_baseline??'Unavailable')+(cell.reason?' · '+cell.reason:'');});
   b.setAttribute('aria-label','IV '+row.iv_shift_pp+' pp, spot '+cell.spot_shift_pct+' percent: '+(value??'Unavailable'));
   if(value!==null){b.style.borderColor=Number(value)<0?'#f87171':'#10b981';}
   td.append(b);line.append(td);
  }
  body.append(line);
 }
 table.append(body);wrap.append(table);host.append(wrap,detail);
}
function riskBranches(host,r){
 host.append(node('h4','Named scenario comparison'));
 if(!r.branches.length){host.append(node('p','Add named scenarios in the Options master selector.'));return;}
 labTable(host,['Scenario','Spot shift %','Elapsed days','Rate shift pp','Gross P&L','Net P&L','Delta vs baseline','Status'],
  r.branches.map(b=>[b.name,b.spot_shift_pct,b.elapsed_days,b.rate_shift_pp,b.gross_pnl,b.net_pnl,b.change_from_baseline,b.reason??b.state]));
 for(const b of r.branches){
  const details=node('details','');details.append(node('summary',b.name+' · '+(b.net_pnl??'Unavailable')),node('p','IV shifts: '+b.iv_shifts_pp.join(', ')));
  if(b.legs.length)riskLegTable(details,b.legs);else details.append(node('p',b.reason));
  host.append(details);
 }
}
function riskWorkbook(r){
 const provenance=[['Field','Value'],['Underlying',r.draft.underlying],['Spot',r.draft.spot],['Date',r.draft.valuation_day],['Rate %',r.draft.rate_pct],
  ['Input SHA-256',r.input_sha256],['Receipt SHA-256',r.evidence_sha256],['Execution eligible',r.execution_eligible],['Contract verified',r.contract_verified],
  ['Quote available',r.quotes_available],['Assumed costs',r.total_assumed_cost],...r.limitations.map(x=>['Limitation',x])];
 const legs=[['Leg','Expiry','Strike','Type','Side','Units','Token','Role','Assumed lot','Assumed lots','Entry premium','IV %','Entry cost','Exit cost'],
  ...r.identities.map(x=>[x.leg_index+1,x.expiry,x.strike,x.option_type,x.side,x.quantity,x.exchange_token,x.role,x.assumed_lot_size,x.assumed_lots,x.entry_premium,x.iv_pct,x.entry_cost,x.exit_cost])];
 const baseline=[['Leg','Expiry','Contract','Side','Units','Role','DTE','IV %','Model premium','Signed value','Gross P&L','Cost','Net P&L'],...riskLegRows(r.baseline.legs)];
 const envelope=[['Expiry','Standalone','Max profit','Max loss','Profit unbounded','Loss unbounded','Tail slope','Break-even spots','Zero intervals']];
 const segments=[['Expiry','From spot','To spot','From P&L','To P&L','Slope']];
 for(const g of r.expiry.expiry_groups){
  envelope.push([g.expiry,g.standalone_only,g.maximum_profit,g.maximum_loss,g.upside_unbounded,g.downside_loss_unbounded,g.tail_slope,g.break_even_spots.join(', '),JSON.stringify(g.zero_intervals)]);
  for(const s of g.segments)segments.push([g.expiry,s.from_spot,s.to_spot,s.from_pnl,s.to_pnl,s.slope]);
 }
 const roles=[['Role','Legs','Signed value','Gross P&L','Costs','Net P&L'],...r.role_attribution.map(x=>[x.role,x.legs,x.signed_model_value,x.gross_pnl,x.costs,x.net_pnl])];
 const scenarios=[['Name','Spot shift','Elapsed days','Rate shift','IV shifts','Gross P&L','Net P&L','Change','Reason']];
 const details=[['Scenario',...baseline[0]]];
 for(const b of r.branches){scenarios.push([b.name,b.spot_shift_pct,b.elapsed_days,b.rate_shift_pp,b.iv_shifts_pp.join(', '),b.gross_pnl,b.net_pnl,b.change_from_baseline,b.reason]);for(const row of riskLegRows(b.legs))details.push([b.name,...row]);}
 const matrix=[['IV shift / Spot shift',...r.grid.spot_shifts_pct],...r.grid.rows.map(row=>[row.iv_shift_pp,...row.cells.map(c=>c.net_pnl)])];
 const grid=[['IV shift','Spot shift','Spot','Net P&L','Change','Unavailable reason']];
 for(const row of r.grid.rows)for(const c of row.cells)grid.push([row.iv_shift_pp,c.spot_shift_pct,c.spot,c.net_pnl,c.change_from_baseline,c.reason]);
 return scanWorkbook([{name:'Provenance',rows:provenance},{name:'Leg assumptions',rows:legs},{name:'Baseline',rows:baseline},{name:'Role attribution',rows:roles},{name:'Expiry bounds',rows:envelope},{name:'Payoff segments',rows:segments},{name:'Scenarios',rows:scenarios},{name:'Scenario legs',rows:details},{name:'Sensitivity matrix',rows:matrix},{name:'Grid evidence',rows:grid}]);
}
function dockRiskFill(host,tool,r,p=null,l=null){
 if(!r){host.textContent='Select at least one research contract in the Options master selector.';return;}
 riskSummary(host,r);
 if(tool==='option_risk'){
  if(r.expiry.state==='mixed_expiry_unavailable')host.append(node('p','Combined terminal payoff unavailable for mixed expiries; isolated expiry groups below.'));
  for(const g of r.expiry.expiry_groups)riskEnvelope(host,g,r.draft.spot);
 }else{riskMatrix(host,r);riskBranches(host,r);if(p&&l)dockRiskGridTransfer(host,l,p,r);}
 const receipt=node('details','');receipt.append(node('summary','Risk evidence and limitations'));
 for(const line of r.limitations)receipt.append(node('p',line));
 receipt.append(node('p','Input SHA-256 '+r.input_sha256),node('p','Receipt SHA-256 '+r.evidence_sha256),
  dockButton('Export option risk JSON',()=>scanDownloadBlob('greenbull-option-risk.json',new Blob([JSON.stringify(r,null,2)],{type:'application/json'}))),
  dockButton('Export option risk Excel',()=>scanDownloadBlob('greenbull-option-risk.xlsx',riskWorkbook(r))));
 host.append(receipt);
}
"""

JS+=MODEL_SENSITIVITY_SHEET_JS

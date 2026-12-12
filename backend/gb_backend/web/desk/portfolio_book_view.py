"""Position-book master editor and existing portfolio dock render adapters."""
CSS = """
.dock-book{border-top:1px solid #64748b;padding:10px 0;min-width:0}
.dock-book h4{margin:8px 0}
.dock-book-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.dock-book-grid label{min-width:0;display:flex;flex-direction:column}
.dock-book-grid input{width:100%;box-sizing:border-box;min-width:0}
.dock-book-position{border-bottom:1px solid #64748b55;padding:8px 0}
.dock-book-chart{width:100%;height:auto;display:block}
.dock-book-chart text{font-size:12px;fill:currentColor}
.dock-book-chart .gridline{stroke:currentColor;stroke-opacity:.15}
.dock-book-chart .basket{stroke:#10b981;stroke-width:2.5;fill:none}
.dock-book-chart .reference{stroke:#60a5fa;stroke-width:2.5;fill:none}
.dock-book-negative{color:#f87171}
@media(max-width:700px){.dock-book-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""
JS = r"""
function bookKey(member){return member.exchange+':'+member.symbol;}
function bookEmpty(){return {cash:'0',positions:[],scenarios:[]};}
function bookPrune(book,members){
 if(!book)return;
 const keys=new Set(members.map(bookKey));
 book.positions=book.positions.filter(p=>keys.has(p.instrument));
 const positions=new Set(book.positions.map(p=>p.instrument));
 for(const s of book.scenarios)for(const k of Object.keys(s.shocks))if(!positions.has(k))delete s.shocks[k];
}
function bookNumber(label,value,min,max,step){
 const input=node('input','');input.type='number';input.min=min;input.max=max;input.step=step;input.value=value??'';
 input.setAttribute('aria-label',label);
 const wrap=node('label',label);wrap.append(input);return [wrap,input];
}
function bookText(label,value,max){
 const input=node('input','');input.type='text';input.maxLength=max;input.value=value??'';
 input.setAttribute('aria-label',label);
 const wrap=node('label',label);wrap.append(input);return [wrap,input];
}
function bookScaled(value,places){
 if(!Number.isSafeInteger(places)||places<0||places>6||typeof value!=='string'||value.length>32||!/^[-]?[0-9]+(?:\.[0-9]+)?$/.test(value))return null;
 const negative=value.startsWith('-'),[whole,fraction='']=(negative?value.slice(1):value).split('.');
 if(fraction.length>places)return null;
 const magnitude=BigInt(whole)*10n**BigInt(places)+BigInt(fraction.padEnd(places,'0')||'0');
 return negative?-magnitude:magnitude;
}
function bookDecimal(input,optional=false){
 if(optional&&input.value==='')return null;
 const places=(input.step.split('.')[1]||'').length,number=bookScaled(input.value,places),
  lower=bookScaled(input.min,places),upper=bookScaled(input.max,places),step=bookScaled(input.step,places);
 if(number===null||lower===null||upper===null||step===null||step<=0n||number<lower||number>upper||(number-lower)%step!==0n)
  throw Error('Enter a valid decimal for '+input.getAttribute('aria-label'));
 return input.value;
}
function dockPositionBook(host,l){
 const section=node('section','');section.className='dock-book';
 section.append(node('h4','Fixed-quantity research book'),
   node('p','Separate from the relative-weight research model. Set quantities, optional entry cost and assumed sector. No actual holdings are edited.'));
 if(!l.book){
  section.append(dockButton('Enable quantity research',()=>{l.book=bookEmpty();dockChange();}));
  host.append(section);return;
 }
 const book=l.book;
 const status=node('p','');status.setAttribute('role','status');
 const [cashLabel,cash]=bookNumber('Research cash (INR)',book.cash,'0','1000000000000','0.01');
 cash.onchange=()=>{try{book.cash=bookDecimal(cash);dockChange();}catch(e){status.textContent=e.message;cash.value=book.cash;}};
 section.append(cashLabel,dockButton('Disable quantity research',()=>{
  if(confirm('Remove this research position book and its scenarios? Relative weights and actual holdings stay unchanged.')){delete l.book;dockChange();}
 }));
 const positions=new Map(book.positions.map(p=>[p.instrument,p]));
 for(const member of l.members){
  const identity=bookKey(member),p=positions.get(identity);
  const panel=node('div','');panel.className='dock-book-position';
  panel.append(node('strong',identity),node('p',p?'Quantity research configured':'Quantity not defined — complete the book for aggregate valuation'));
  const grid=node('div','');grid.className='dock-book-grid';
  const [qtyLabel,qty]=bookNumber(identity+' research quantity',p?.quantity,'0.000001','99999999999999.999999','0.000001');
  const [costLabel,cost]=bookNumber(identity+' entry price (INR)',p?.entry_price,'0.000001','99999999999999.999999','0.000001');
  const [sectorLabel,sector]=bookText(identity+' assumed sector',p?.sector,60);
  grid.append(qtyLabel,costLabel,sectorLabel);panel.append(grid);
  panel.append(dockButton('Apply position '+identity,()=>{
   try{
    const tag=sector.value.trim();
    if(tag&&!/^[A-Za-z0-9][A-Za-z0-9 &().,_/\-]{0,59}$/.test(tag))throw Error('Invalid sector label');
    const updated={instrument:identity,quantity:bookDecimal(qty),entry_price:bookDecimal(cost,true),sector:tag||null};
    book.positions=book.positions.filter(x=>x.instrument!==identity);book.positions.push(updated);dockChange();
   }catch(e){status.textContent=e.message;}
  }));
  if(p)panel.append(dockButton('Clear position '+identity,()=>{
   book.positions=book.positions.filter(x=>x.instrument!==identity);
   bookPrune(book,l.members);dockChange();
  }));
  section.append(panel);
 }
 if(!l.members.length)section.append(node('p','Add instruments before defining positions.'));
 section.append(status);
 dockBookScenarioEditor(section,l);
 host.append(section);
}
function dockBookScenarioEditor(host,l){
 const book=l.book;
 host.append(node('h4','Position shock scenarios'),
   node('p','Each branch holds selected quantities and cash fixed. Enter price shocks by member and optional cost. No orders or automatic rebalancing.'));
 const forms=node('div','');
 const branchList=node('div','');
 host.append(branchList,forms);
 const openEditor=(prior=null)=>{
  forms.replaceChildren();
  if(!book.positions.length)return;
  const form=node('div','');form.className='dock-book-grid';
  const [nameLabel,name]=bookText('Position scenario name',prior?.name??'',60);
  const [costLabel,cost]=bookNumber('Position scenario cost (INR)',prior?.cost??'0','0','1000000000000','0.01');
  form.append(nameLabel,costLabel);
  const shocks=[];
  for(const p of book.positions){
   const [label,input]=bookNumber(p.instrument+' price shock (%)',prior?.shocks[p.instrument]??'0','-100','200','0.01');
   form.append(label);shocks.push([p.instrument,input]);
  }
  const status=node('p','');status.setAttribute('role','status');
  const save=dockButton('Save position scenario',()=>{
   try{
    const title=name.value.trim();
    if(!title||book.scenarios.some(s=>s!==prior&&s.name.toLowerCase()===title.toLowerCase()))throw Error('Enter a unique scenario name');
    const next={name:title,cost:bookDecimal(cost),shocks:Object.fromEntries(shocks.map(([k,i])=>[k,bookDecimal(i)]))};
    if(prior)book.scenarios=book.scenarios.map(s=>s===prior?next:s);
    else{if(book.scenarios.length>=6)throw Error('Maximum six scenarios');book.scenarios.push(next);}
    dockChange();
   }catch(e){status.textContent=e.message;}
  });
  forms.append(node('p',prior?'Editing '+prior.name:'New independent branch'),form,save,status);
  if(prior)forms.append(dockButton('Cancel scenario edit',()=>openEditor()));
 };
 for(const s of book.scenarios){
  const details=node('details','');
  details.append(node('summary',s.name+' · cost INR '+s.cost));
  labTable(details,['Instrument','Price shock (%)'],book.positions.map(p=>[p.instrument,s.shocks[p.instrument]??'0']));
  details.append(dockButton('Edit scenario '+s.name,()=>openEditor(s)),
   dockButton('Remove scenario '+s.name,()=>{book.scenarios=book.scenarios.filter(x=>x!==s);dockChange();}));
  branchList.append(details);
 }
 if(book.positions.length&&book.scenarios.length<6)openEditor();
}
function bookPlotNumber(value){
 if(typeof value!=='number'&&(typeof value!=='string'||!/^[-+]?[0-9]+(?:\.[0-9]+)?$/.test(value)))return null;
 const number=Number(value);return Number.isFinite(number)?number:null;
}
function bookChart(host,rows,primary,secondary=null,caption=null){
 if(!Array.isArray(rows)||rows.length<2||rows.length>512)return;
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
 svg.setAttribute('viewBox','0 0 640 250');svg.setAttribute('role','img');
 svg.setAttribute('aria-label',caption??(secondary?'Aligned basket and benchmark price return indices':'Fixed-quantity portfolio price index'));
 svg.classList.add('dock-book-chart');
 const series=rows.flatMap(r=>[bookPlotNumber(r[primary]),...(secondary?[bookPlotNumber(r[secondary])]:[])]).filter(v=>v!==null);
 if(!series.length){host.append(node('p','No observed portfolio index values.'));return;}
 const lo=Math.min(...series),hi=Math.max(...series),range=hi-lo||1;
 const x=i=>65+550*i/(rows.length-1),y=v=>205-175*(v-lo)/range;
 const make=(tag,attrs,text)=>{const el=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);if(text!==undefined)el.textContent=text;return el;};
 for(let i=0;i<=4;i++){
  const v=lo+range*i/4,py=y(v);
  svg.append(make('line',{x1:65,y1:py,x2:615,y2:py,class:'gridline'}),make('text',{x:4,y:py+4},v.toFixed(2)));
 }
 const draw=(field,cls)=>{
  let points=[];const flush=()=>{if(points.length>1)svg.append(make('polyline',{points:points.join(' '),class:cls}));
   else if(points.length){const [cx,cy]=points[0].split(',');svg.append(make('circle',{cx,cy,r:2,class:cls}));}points=[];};
  rows.forEach((r,i)=>{const value=bookPlotNumber(r[field]);if(value===null){flush();return;}points.push(x(i)+','+y(value));});flush();
 };
 draw(primary,'basket');if(secondary)draw(secondary,'reference');
 svg.append(make('text',{x:65,y:230},rows[0].day),make('text',{x:615,y:230,'text-anchor':'end'},rows.at(-1).day));
 host.append(svg,node('p',caption??(secondary?'Green: quantity basket · Blue: benchmark · base 100; unavailable values leave gaps':'Green: fixed-quantity price index · base 100; unavailable values leave gaps')));
}
function bookSpeed(host,result,title,chartFirst=false){
 if(result?.state!=='observed'||!['calendar_day','elapsed_minute'].includes(result.basis))return;
 const unit=result.basis==='calendar_day'?'calendar day':'elapsed minute';
 const section=node('section','');section.className='dock-book';
 section.append(node('h4',title),node('p','Basis points per '+unit+' · observed moves only, not a forecast.'));
 const rows=[1,5,20].map(n=>[n,result.windows?.[n]?.return_bps,result.windows?.[n]?.bps_per_unit,
  result.windows?.[n]?.pace_change]);
 const table=()=>labTable(section,['Observed intervals','Move (bps)','Pace per '+unit,'Pace change'],rows);
 if(!chartFirst)table();
 const recent=result.recent_intervals??[];
 if(Array.isArray(recent)&&recent.length<=20){
  const points=recent.map(x=>({day:typeof x.end==='number'?new Date(x.end).toISOString().slice(11,16)+' UTC':x.end,pace:x.bps_per_unit}));
  bookChart(section,points,'pace',null,'Observed pace · basis points per '+unit);
 }
 if(chartFirst)table();
 host.append(section);
}
function bookWorkbook(r){
 const summary=[['Field','Value'],['State',r.state],['Common dates',r.common_days],
  ['Input SHA-256',r.input_sha256],['Receipt SHA-256',r.evidence_sha256],
  ['Live',r.live],['Execution eligible',r.execution_eligible],
  ['Sector classification verified',r.classification_verified],
  ['Calendar verified',r.calendar_verified],['Corporate actions verified',r.corporate_actions_verified],
  ['Atomic snapshot',r.snapshot_atomic],...r.limitations.map(x=>['Limitation',x])];
 const positions=[['Instrument','Quantity','Entry price INR','Assumed sector'],
  ...r.book.positions.map(p=>[p.instrument,p.quantity,p.entry_price,p.sector])];
 positions.push(['Cash INR',r.book.cash]);
 const coverage=[['Instrument','Position defined','Instrument ID','Source','State','Observations','First','Last','Last acquired'],
  ...r.coverage.map(x=>[x.instrument,x.position_defined,x.instrument_id,x.source,x.status,x.observations,x.first_day,x.last_day,x.last_acquired_at])];
 const values=[['Day','Cash INR','Invested INR','Total INR','Cost basis INR','Unrealized P&L INR','Return %','Cash weight %']];
 const allocation=[['Instrument','Quantity','Price INR','Value INR','Cost INR','P&L INR','Return %','Invested weight %','Total weight %']];
 if(r.valuation){
  const v=r.valuation;
  values.push([v.day,v.cash,v.invested_value,v.total_value,v.cost_basis,v.unrealized_pnl,v.unrealized_return_pct,v.cash_weight_pct]);
  for(const x of v.rows)allocation.push([x.instrument,x.quantity,x.price,x.value,x.cost_basis,x.unrealized_pnl,x.unrealized_return_pct,x.invested_weight_pct,x.total_weight_pct]);
 }
 const sectors=[['Sector','Classification','Value INR','Invested weight %','Total weight %']];
 if(r.concentration)for(const x of r.concentration.sectors)sectors.push([x.sector,x.classification,x.value,x.invested_weight_pct,x.total_weight_pct]);
 const perf=[['Day','Value INR','Base 100','Drawdown %']];
 const contribution=[['Instrument','P&L INR','Return contribution pp']];
 const risk=[['Instrument','Variance contribution %']];
 const correlations=[['Left','Right','Intervals','Correlation']];
 if(r.performance){
  for(const x of r.performance.series)perf.push([x.day,x.value,x.index,x.drawdown_pct]);
  for(const x of r.performance.contributions)contribution.push([x.instrument,x.pnl,x.return_contribution_pp]);
  for(const x of r.performance.risk_contributions)risk.push([x.instrument,x.variance_contribution_pct]);
  for(const x of r.performance.pairs)correlations.push([x.left,x.right,x.intervals,x.correlation]);
  for(const key of ['state','intervals','return_pct','drawdown_pct','volatility_pct'])summary.push(['Performance '+key,r.performance[key]]);
 }
 const benchmark=[['Day','Basket','Reference','Difference']];
 if(r.benchmark){
  summary.push(['Benchmark',bookKey(r.benchmark.reference)]);
  for(const key of ['state','observations','common_days','basket_return_pct','benchmark_return_pct','excess_return_pp','tracking_error_pct'])summary.push(['Benchmark '+key,r.benchmark[key]]);
  for(const x of r.benchmark.series)benchmark.push([x.day,x.basket,x.benchmark,x.difference]);
 }
 const scenarios=[['Group','Name','Gross change INR','Cost INR','Net change INR','After total INR','Return %']];
 const shockRows=[['Group','Name','Instrument','Shock %','P&L INR','After value INR']];
 if(r.scenarios)for(const [group,items] of Object.entries(r.scenarios))for(const x of items){
  scenarios.push([group,x.name,x.gross_change,x.cost,x.net_change,x.after_total,x.return_pct]);
  for(const row of x.rows)shockRows.push([group,x.name,row.instrument,row.shock_pct,row.pnl,row.after_value]);
 }
 return scanWorkbook([
  {name:'Provenance',rows:summary},{name:'Research positions',rows:positions},
  {name:'Coverage',rows:coverage},{name:'Valuation',rows:values},
  {name:'Allocation',rows:allocation},{name:'Sector assumptions',rows:sectors},
  {name:'Performance',rows:perf},{name:'Return contributions',rows:contribution},
  {name:'Risk contributions',rows:risk},{name:'Correlations',rows:correlations},
  {name:'Benchmark',rows:benchmark},{name:'Scenarios',rows:scenarios},
  {name:'Scenario details',rows:shockRows}
 ]);
}
function bookReceipt(host,report){
 const details=node('details','');details.append(node('summary','Position book evidence and limitations'));
 labTable(details,['Instrument','Quantity defined','Observed dates','First','Last','Source','Acquired','State'],
  report.coverage.map(c=>[c.instrument,c.position_defined?'Yes':'No',c.observations,c.first_day,c.last_day,c.source,c.last_acquired_at,c.status]));
 for(const text of report.limitations)details.append(node('p',text));
 details.append(node('p','Input SHA-256 '+report.input_sha256),node('p','Receipt SHA-256 '+report.evidence_sha256));
 details.append(dockButton('Export quantity research JSON',()=>{
  scanDownloadBlob('greenbull-position-research.json',new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
 }));
 details.append(dockButton('Export quantity research Excel',()=>scanDownloadBlob('greenbull-position-research.xlsx',bookWorkbook(report))));
 host.append(details);
}
function bookUnavailable(host,r){
 if(r.state==='available')return false;
 host.append(node('p',r.state==='incomplete_positions'?'Complete all selected research quantities to value the entire basket.':'No exact common stored price date. Aggregate metrics unavailable.'));
 bookReceipt(host,r);return true;
}
function bookAllocation(host,r){
 if(bookUnavailable(host,r))return;
 const v=r.valuation;
 host.append(node('h4','Fixed-quantity allocation · '+v.day),
  node('p','Observed common-date valuation (INR), not live account NAV.'));
 labTable(host,['Measure','INR / %'],[['Invested value',v.invested_value],['Cash',v.cash],['Total value',v.total_value],['Known complete cost basis',v.cost_basis],['Unrealized P&L',v.unrealized_pnl],['Unrealized return (%)',v.unrealized_return_pct],['Cash weight (%)',v.cash_weight_pct]]);
 labTable(host,['Instrument','Quantity','Price','Value INR','Cost INR','P&L INR','Return (%)','Invested weight (%)','Total weight (%)'],
  v.rows.map(x=>[x.instrument,x.quantity,x.price,x.value,x.cost_basis,x.unrealized_pnl,x.unrealized_return_pct,x.invested_weight_pct,x.total_weight_pct]));
 bookReceipt(host,r);
}
function bookPerformance(host,r){
 if(bookUnavailable(host,r))return;
 const p=r.performance;
 host.append(node('h4','Fixed-quantity historical performance'),
  node('p','Same hypothetical quantities and cash across every observed date.'));
 labTable(host,['Measure','Value'],[['State',p.state],['Common observations',r.common_days],['Return (%)',p.return_pct],['Maximum drawdown (%)',p.drawdown_pct],['Observed interval volatility (%)',p.volatility_pct],['Intervals',p.intervals]]);
 bookChart(host,p.series,'index');
 bookSpeed(host,p.observed_speed,'Portfolio speed · unchanged quantities');
 labTable(host,['Day','Value INR','Base 100','Drawdown (%)'],p.series.map(x=>[x.day,x.value,x.index,x.drawdown_pct]));
 labTable(host,['Instrument','Historical P&L INR','Contribution (pp)'],p.contributions.map(x=>[x.instrument,x.pnl,x.return_contribution_pp]));
 if(r.benchmark){
  const b=r.benchmark;host.append(node('h4','Quantity basket vs benchmark '+bookKey(b.reference)));
  if(b.state==='unavailable')host.append(node('p','Selected benchmark evidence unavailable; portfolio performance remains independent.'));
  labTable(host,['Measure','Value'],[['State',b.state],['Common days',b.common_days],['Basket return (%)',b.basket_return_pct],['Benchmark return (%)',b.benchmark_return_pct],['Excess return (pp)',b.excess_return_pp],['Tracking error per interval (%)',b.tracking_error_pct]]);
  bookChart(host,b.series,'basket','benchmark');
  labTable(host,['Day','Basket','Benchmark','Difference'],b.series.map(x=>[x.day,x.basket,x.benchmark,x.difference]));
 }
 bookReceipt(host,r);
}
function bookConcentration(host,r){
 if(bookUnavailable(host,r))return;
 const c=r.concentration;
 host.append(node('h4','Quantity exposure and concentration'),
  node('p','Sector groups are user classifications only; missing classifications remain unclassified.'));
 labTable(host,['Measure','Value'],[['Member HHI',c.member_hhi],['Effective members',c.effective_members],['Classified invested weight (%)',c.classified_invested_weight_pct],['Sector HHI incl. unclassified',c.sector_hhi_including_unclassified],['Cash weight (%)',c.cash_weight_pct]]);
 labTable(host,['Assumed sector','Classification','Value INR','Invested weight (%)','Total weight (%)'],
  c.sectors.map(x=>[x.sector??'Unclassified',x.classification,x.value,x.invested_weight_pct,x.total_weight_pct]));
 bookReceipt(host,r);
}
function bookRisk(host,r){
 if(bookUnavailable(host,r))return;
 const p=r.performance;
 host.append(node('h4','Fixed-quantity interval risk'),
  node('p','Variance contribution uses the covariance of each position’s return contribution with total basket return. Negative contribution is possible.'));
 labTable(host,['Instrument','Variance contribution (%)'],p.risk_contributions.map(x=>[x.instrument,x.variance_contribution_pct]));
 labTable(host,['Left','Right','Common intervals','Correlation'],p.pairs.map(x=>[x.left,x.right,x.intervals,x.correlation]));
 bookReceipt(host,r);
}
function bookStress(host,r){
 if(bookUnavailable(host,r))return;
 host.append(node('h4','Quantity research scenarios · '+r.valuation.day),
  node('p','All changes are hypothetical, based on the latest common observed prices; cash remains fixed.'));
 const render=(title,items)=>{
  host.append(node('h4',title));
  labTable(host,['Scenario','Net change INR','Cost INR','After total INR','Return (%)'],
   items.map(x=>[x.name,x.net_change,x.cost,x.after_total,x.return_pct]));
  for(const s of items){
   const d=node('details','');d.append(node('summary',s.name+' · constituent contributions'));
   labTable(d,['Instrument','Shock (%)','P&L INR','After value INR'],s.rows.map(x=>[x.instrument,x.shock_pct,x.pnl,x.after_value]));host.append(d);
  }
 };
 render('Uniform shocks',r.scenarios.uniform);render('Isolated member shocks',r.scenarios.isolated);render('Saved custom branches',r.scenarios.custom);
 bookReceipt(host,r);
}
function dockBookFill(host,tool,data){
 const report=data.position_book;if(!report)return;
 if(report.live!==false||report.execution_eligible!==false||!/^[a-f0-9]{64}$/.test(report.evidence_sha256||'')
    ||!/^[a-f0-9]{64}$/.test(report.input_sha256||'')||!Array.isArray(report.coverage)){
  host.append(node('p','Quantity research evidence scope unavailable.'));return;
 }
 const adapters={allocation:bookAllocation,performance:bookPerformance,concentration:bookConcentration,
                 correlation:bookRisk,stress:bookStress};
 if(adapters[tool]){
  host.append(node('hr',''));
  adapters[tool](host,report);
 }
}
"""

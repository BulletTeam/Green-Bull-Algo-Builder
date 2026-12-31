"""Shared read-only coordination display; no buttons or executable terms."""
JS=r"""
function appendMulticaseCoordination(host,p,revision,observedGroups=null,make=node){
 const card=make('section','');card.className='research-card';
 card.append(make('h3','Global coordination · observation only'));
 if(!p||p.state==='unavailable'){
  card.append(make('p','Coordination evidence unavailable; no account position, risk or execution approval.'));
  host.append(card);return;
 }
 const holds=['global_abort_latched','session_changed','case_model_unpinned','case_observations_incomplete',
  'pending_reconciliation','account_risk_unavailable','multicase_observation_only','active_multicase_coordination_unavailable'];
 const integer=(x,max)=>Number.isSafeInteger(x)&&x>=0&&x<=max;
 const money=x=>{
  if(typeof x!=='string'||!(/^-?\d{1,24}(?:\.\d{1,60})?$/).test(x))throw Error('Invalid coordination premium basis');
  const neg=x.startsWith('-'),[whole,frac='']=(neg?x.slice(1):x).split('.');
  return (neg?-1n:1n)*BigInt(whole+frac.padEnd(60,'0'));
 };
 const quantities=['open_legs','confirmed_long_open_units','confirmed_short_open_units','missing_legs','pending_bindings'];
 const amounts=['confirmed_remaining_premium_basis','confirmed_realized_gross'];
 function checkedGroup(g){
  if(!g||!integer(g.case_index,31)||!integer(g.expected_legs,32)||g.expected_legs<1||!integer(g.observed_legs,32)||
    !integer(g.missing_legs,32)||g.observed_legs+g.missing_legs!==g.expected_legs||!integer(g.open_legs,g.observed_legs)||
    !integer(g.pending_bindings,512)||!integer(g.confirmed_long_open_units,32*999999999)||
    !integer(g.confirmed_short_open_units,32*999999999)||money(g.confirmed_remaining_premium_basis)<0n)
   throw Error('Invalid coordination group');
  money(g.confirmed_realized_gross);
  if(g.state!==(g.missing_legs?'awaiting_observation':g.pending_bindings?'pending_reconciliation':g.open_legs?'observed_open':'observed_flat'))
   throw Error('Unexpected coordination group state');
  if((g.open_legs===0)!==(g.confirmed_long_open_units+g.confirmed_short_open_units===0))
   throw Error('Unexpected coordination unit basis');
 }
 if(p.source!=='durable_multicase_coordination_review'||p.state!=='fenced'||p.complete_account_position!==false||
    p.execution_eligible!==false||p.live_orders_enabled!==false||p.fees_included!==false||!Array.isArray(p.candidates)||p.candidates.length||
    p.account_risk_state!=='unavailable_without_complete_broker_book'||p.basis!=='confirmed_selected_run_average_cost_not_marked_exposure'||
    !(/^[a-f0-9]{64}$/).test(p.evidence_digest??'')||!Array.isArray(p.groups)||p.groups.length>32||p.case_count!==p.groups.length||
    (p.groups.length?p.strategy_revision!==revision||!(/^[a-f0-9]{64}$/).test(revision??''):p.strategy_revision!==null)||
    !Array.isArray(p.global_holds)||new Set(p.global_holds).size!==p.global_holds.length||
    p.global_holds.some(x=>!holds.includes(x))||holds.slice(-3).some(x=>!p.global_holds.includes(x)))
  throw Error('Unexpected coordination scope');
 let last=-1;
 for(const g of p.groups){checkedGroup(g);if(g.case_index<=last)throw Error('Unexpected coordination case order');last=g.case_index;}
 for(const key of quantities)if(!integer(p[key],32*999999999)||p[key]!==p.groups.reduce((a,g)=>a+g[key],0))
  throw Error('Unexpected coordination quantity totals');
 for(const key of amounts)if(money(p[key])!==p.groups.reduce((a,g)=>a+money(g[key]),0n))
  throw Error('Unexpected coordination premium totals');
 const state=!p.case_count||p.missing_legs?'unobserved':p.pending_bindings?'pending_reconciliation':p.open_legs?'observed_open':'observed_groups_flat';
 if(p.group_state!==state||p.global_holds.includes('case_model_unpinned')!==!p.case_count||
    p.global_holds.includes('case_observations_incomplete')!==Boolean(p.missing_legs)||
    p.global_holds.includes('pending_reconciliation')!==Boolean(p.pending_bindings))
  throw Error('Unexpected global coordination state');
 if(observedGroups!==null){
  if(!Array.isArray(observedGroups)||observedGroups.length!==p.groups.length)throw Error('Coordination group count mismatch');
  for(let i=0;i<p.groups.length;i++){
   const g=p.groups[i],raw=observedGroups[i];
   if(!raw||raw.index!==g.case_index||raw.missing!==g.missing_legs||raw.legs.length!==g.observed_legs)
    throw Error('Coordination group membership mismatch');
   let long=0,short=0,open=0,pending=0,cost=0n,realized=0n;
   for(const l of raw.legs){
    if(!['buy','sell'].includes(l.entry_side)||!Array.isArray(l.pending_bindings))throw Error('Coordination leg basis unavailable');
    if(l.entry_side==='buy')long+=l.remaining_quantity;else short+=l.remaining_quantity;
    open+=Number(l.remaining_quantity>0);pending+=l.pending_bindings.length;
    cost+=money(l.remaining_cost);realized+=money(l.realized_gross);
   }
   if(long!==g.confirmed_long_open_units||short!==g.confirmed_short_open_units||open!==g.open_legs||
      pending!==g.pending_bindings||cost!==money(g.confirmed_remaining_premium_basis)||realized!==money(g.confirmed_realized_gross))
    throw Error('Coordination leg totals mismatch');
  }
 }
 card.append(make('p','Grouped state: '+p.group_state.replaceAll('_',' ')),
  make('p','Global holds: '+p.global_holds.map(x=>x.replaceAll('_',' ')).join(' · ')),
  make('p','Confirmed selected-run open units · Long '+p.confirmed_long_open_units+' · Short '+p.confirmed_short_open_units+
   ' · Remaining premium basis ₹'+p.confirmed_remaining_premium_basis+' · Realized gross ₹'+p.confirmed_realized_gross),
  make('p','Average-cost retained fills only; not marked exposure, complete account position, margin, account-wide risk or execution authority. Fees excluded.'));
 for(const g of p.groups)card.append(make('p','Case '+(g.case_index+1)+' · '+g.state.replaceAll('_',' ')+' · Long '+g.confirmed_long_open_units+
  ' · Short '+g.confirmed_short_open_units+' · Premium basis ₹'+g.confirmed_remaining_premium_basis+
  ' · '+g.missing_legs+' missing · '+g.pending_bindings+' pending'));
 host.append(card);
}
"""

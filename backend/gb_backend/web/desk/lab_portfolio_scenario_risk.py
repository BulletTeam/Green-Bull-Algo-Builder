"""Explicit owned immutable source pins and hypothetical portfolio turnover UI."""
JS = r"""
function dockPortfolioRiskInputs(host,l){
 const region=node('section',''),pins={},status=node('p','');
 region.append(node('h4','Pinned portfolio risk and hypothetical rebalancing'),node('p','Choose one exact saved daily report for every selected member, then an explicit interval of at most 61 retained rows per member (60 adjacent returns); exact receipt ≤256 KiB and comparison risk receipts ≤512 KiB. No current-data fallback, annualization or executable market claim.'));
 const [startLabel,start]=dockField('Risk interval first day','date',''),[endLabel,end]=dockField('Risk interval last day','date',''),
  [stressLabel,stress]=dockField('Correlation stress toward +1 (%)','number','',{min:'0',max:'100',step:'any'}),
  [costLabel,cost]=dockField('Optional pre-shock rebalance cost (bps)','number','',{min:'0',max:'1000',step:'any'});
 region.append(startLabel,endLabel,stressLabel,costLabel,status);
 for(const m of l.members){
  const key=m.exchange+':'+m.symbol,box=node('div',''),receipt=node('p','No immutable report selected');box.append(node('h5',key));
  let request=0;
  const picker=dockReportPicker(box,async(id,feedback)=>{
   const gen=epoch,rev=++request;
   try{
    const r=await api('/api/workspace/research/read',{report_id:id});
    if(gen!==epoch||rev!==request||!box.isConnected||picker.select.value!==id)return;
    if(r?.report_id!==id||r.private!==true||r.report?.timeframe!=='daily'||r.report.exchange!==m.exchange||r.report.symbol!==m.symbol||
     !/^[a-f0-9]{64}$/.test(r.evidence_sha256||'')||r.report.live!==false||r.report.execution_eligible!==false)throw Error('Exact saved daily risk report required');
    pins[key]={report_id:id,report_sha256:r.evidence_sha256,exchange:m.exchange,symbol:m.symbol};receipt.textContent='Pinned '+r.evidence_sha256+' · '+r.report.as_of;feedback.textContent='Pinned exact owner report';
   }catch(e){if(gen===epoch&&rev===request&&box.isConnected)feedback.textContent=e.message;}
  },x=>x.exchange===m.exchange&&x.symbol===m.symbol&&x.timeframe==='daily'&&!x.snapshot_kind);
  picker.select.onchange=()=>{request++;delete pins[key];receipt.textContent='Choose and pin selected saved report';};
  box.append(dockButton('Pin risk report '+key,picker.choose),dockButton('Remove risk report '+key,()=>{request++;delete pins[key];receipt.textContent='No immutable report selected';}),receipt);region.append(box);
 }
 host.append(region);
 return ()=>{
  const out={};
  if(Object.keys(pins).length||start.value||end.value||stress.value!==''){
   if(l.members.length<2||Object.keys(pins).length!==l.members.length||!start.value||!end.value||start.value>end.value||
      !stress.checkValidity())throw Error('Pin every member and choose an exact risk interval');
   out.risk_scope={start:start.value,end:end.value,reports:l.members.map(m=>pins[m.exchange+':'+m.symbol]),correlation_stress_pct:Number(stress.value||0)};
  }
  if(cost.value!==''){if(!cost.checkValidity())throw Error('Invalid rebalance cost');out.rebalance_cost_bps=Number(cost.value);}
  return out;
 };
}
async function dockPortfolioScenarioEvidence(out,r,assumptions){
 const requested=assumptions?.portfolio_inputs||{};
 if(!!requested.risk_scope!==!!r.portfolio_risk||Object.hasOwn(requested,"rebalance_cost_bps")!==!!r.rebalance_evidence)throw Error("Portfolio scenario scope mismatch");
 async function verify(e){
  if(!e||e.live!==false||e.execution_eligible!==false||!/^[a-f0-9]{64}$/.test(e.evidence_sha256||''))throw Error('Invalid portfolio scenario evidence');
  const copy={...e};delete copy.evidence_sha256;
  if(!globalThis.crypto?.subtle)throw Error('Portfolio scenario receipt hash unavailable');
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(replayCanonicalJSON(copy)))),x=>x.toString(16).padStart(2,'0')).join('');
  if(hash!==e.evidence_sha256)throw Error('Portfolio scenario receipt digest mismatch');
 }
 if(r.rebalance_evidence){
  const e=r.rebalance_evidence;await verify(e);
  if(Number(e.assumed_one_way_cost_bps)!==Number(requested.rebalance_cost_bps))throw Error('Rebalance assumption mismatch');
  out.append(node('h5','Hypothetical pre-shock rebalance'),node('p',e.method));labTable(out,['One-way turnover %','Assumed cost bps','Return cost pp','Baseline same-shock return %','Target net return %','Difference pp'],[[e.one_way_turnover_pct,e.assumed_one_way_cost_bps,e.assumed_cost_return_pp,e.baseline_same_shock_return_pct,e.target_net_shock_return_pct,e.difference_vs_baseline_pp]]);
 }
 if(r.portfolio_risk){
  const e=r.portfolio_risk;await verify(e);const scope=requested.risk_scope;
  if(e.requested_range?.start!==scope.start||e.requested_range.end!==scope.end||Number(e.correlation_stress_pct)!==Number(scope.correlation_stress_pct)||
   !Array.isArray(e.sources)||e.sources.length!==scope.reports.length||scope.reports.some(ref=>!e.sources.some(src=>src.report_id===ref.report_id&&src.report_sha256===ref.report_sha256&&src.exchange===ref.exchange&&src.symbol===ref.symbol)))throw Error('Exact portfolio source mismatch');
  out.append(node('h5','Exact common-interval portfolio risk'),node('p',e.state+' · common '+e.common_intervals+' intervals · '+e.method));
  labTable(out,['Baseline interval std %','Target interval std %','Stressed target interval std %','Correlation stress %'],[[e.baseline_interval_std_pct,e.target_interval_std_pct,e.stressed_target_interval_std_pct,e.correlation_stress_pct]]);
  labTable(out,['Left','Right','Observed correlation','Covariance %²','Stressed correlation'],e.matrix.map(x=>[x.left,x.right,x.correlation,x.covariance_pct_squared,x.stressed_correlation]));
  labTable(out,['Source','Exact report','Evidence SHA-256','Observed rows'],e.sources.map(x=>[x.exchange+':'+x.symbol,x.report_id,x.report_sha256,x.observations]));
 }
}
"""

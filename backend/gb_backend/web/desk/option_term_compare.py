"""Private Library exact two-to-four expiry model comparison."""
JS=r"""
function optionTermControls(host,items,current){
 const options=items.filter(x=>x.exchange==='OPTION_ARCHIVE'&&x.timeframe==='intraday'&&/^\d{4}-\d{2}-\d{2}$/.test(x.option_expiry||'')&&/^\d{4}-\d{2}-\d{2}$/.test(x.option_day||''));
 if(options.length<2)return;
 const box=node('section',''),status=node('p',''),out=node('div',''),selection=node('fieldset','');status.setAttribute('role','status');selection.append(node('legend','Owned retained expiry snapshots (choose 2–4)'));
 const chosen=new Map();let revision=0,sealed=null,busy=false;
 function field(label,type,attrs={}){const l=node('label',label),x=node('input','');x.type=type;for(const [k,v] of Object.entries(attrs))x.setAttribute(k,v);l.append(x);return [l,x];}
 const [strikeLabel,strike]=field('Term comparison strike','number',{min:'.01',step:'any',max:'10000000'});
 const [rateLabel,rate]=field('Term comparison assumed rate %','number',{min:'-10',max:'30',step:'any'});
 const [expiryLabel,expiry]=field('Use nominal 15:30 IST expiry cutoff (not reviewed exchange time)','checkbox');
 const sideLabel=node('label','Term comparison exact option side'),side=node('select','');side.append(new Option('CE','CE'),new Option('PE','PE'));sideLabel.append(side);
 const exportButton=dockButton('Export exact term comparison',()=>{if(!current()||!box.isConnected||!sealed)return;const url=URL.createObjectURL(new Blob([JSON.stringify(sealed,null,2)],{type:'application/json'}));
  try{const a=node('a','');a.href=url;a.download='greenbull-retained-option-term-'+sealed.evidence_sha256.slice(0,12)+'.json';document.body.append(a);a.click();a.remove();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}});
 exportButton.disabled=true;
 function invalidate(){revision++;sealed=null;out.replaceChildren();exportButton.disabled=true;status.textContent='';busy=false;run.disabled=false;}
 for(const item of options){const label=node('label',item.symbol+' · session '+item.option_day+' · expiry '+item.option_expiry+' · '+item.digest.slice(0,12)+' '),check=node('input','');check.type='checkbox';label.prepend(check);
  check.onchange=()=>{if(check.checked&&chosen.size>=4){check.checked=false;return;}if(check.checked)chosen.set(item.report_id,{report_id:item.report_id,evidence_sha256:item.digest});else chosen.delete(item.report_id);invalidate();};selection.append(label);}
 for(const x of [strike,rate,expiry,side])x.oninput=x.onchange=invalidate;
 const run=dockButton('Compare exact retained expiries',async()=>{
  if(busy||!current()||!box.isConnected)return;
  if(chosen.size<2||!strike.value||!rate.value||!expiry.checked){status.textContent='Choose 2–4 reports, exact strike/side, explicit rate and nominal cutoff.';return;}
  const body={reports:[...chosen.values()],strike:strike.value,side:side.value,rate_pct:rate.value,expiry_cutoff:'15:30'},req=++revision;busy=true;run.disabled=true;sealed=null;out.replaceChildren();exportButton.disabled=true;status.textContent='Comparing pinned archive reports only…';
  const valid=()=>current()&&box.isConnected&&req===revision;
  try{
   const a=await api('/api/workspace/labs/options/history/term',body);if(!valid())return;
   const {evidence_sha256,...payload}=a,expected=new Map(body.reports.map(x=>[x.report_id,x.evidence_sha256]));
   if(a.kind!=='retained_option_term_compare_v1'||a.live!==false||a.execution_eligible!==false||a.point_in_time_verified!==false||a.observed_forward_quote!==false||a.provider_iv!==false||
      a.side!==body.side||Number(a.strike)!==Number(body.strike)||Number(a.rate_pct)!==Number(body.rate_pct)||!Array.isArray(a.rows)||a.rows.length!==expected.size||new Set(a.rows.map(x=>x.report_id)).size!==expected.size||
      a.rows.some(x=>expected.get(x.report_id)!==x.report_sha256||!optionReplayHash(x.source_snapshot_sha256))||!optionReplayHash(evidence_sha256)||await optionSnapshotDigest(payload)!==evidence_sha256)throw Error('Term comparison scope or digest mismatch');
   if(!valid())return;sealed=a;exportButton.disabled=false;
   status.textContent='Exact common retained close '+a.close_time+' · '+a.common_retained_preexpiry_minutes+' shared matched minutes · SHA-256 '+a.evidence_sha256;
   out.append(node('p',a.underlying+' · '+a.day+' · '+a.strike+' '+a.side+' · '+a.expiry_cutoff_assumption),node('p',a.method));
   labTable(out,['Expiry','Exact contract','Completed close','Model-implied IV %','IV state','Spot-carry model','Parity-implied forward','Pair state','Retained / archive union'],a.rows.map(x=>[x.expiry,x.contract.label||x.contract.symbol,x.observed_close,x.model_implied_iv_pct,x.iv_state,x.model_spot_carry_forward,x.parity_implied_forward,x.pair_state,x.retained_union_observations+' / '+x.archive_union_observations]));
   for(const x of a.rows)out.append(node('p',x.expiry+' · Report '+x.report_id+' · SHA-256 '+x.report_sha256+' · Source '+x.source_snapshot_sha256+' · Batch '+x.source_batch_sha256));
  }catch(e){if(valid())status.textContent=e.message;}
  finally{if(valid()){busy=false;run.disabled=false;}}
 });
 box.append(node('h4','Retained multi-expiry option term comparison'),node('p','Only explicit same-session, same-underlying, different-expiry snapshots; same strike/side and latest exact common retained spot/minute. No provider or latest market read.'),selection,strikeLabel,sideLabel,rateLabel,expiryLabel,run,exportButton,status,out);host.append(box);
}
"""

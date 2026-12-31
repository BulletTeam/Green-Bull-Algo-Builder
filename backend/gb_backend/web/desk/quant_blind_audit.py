"""Owner-only phone Settings audit for existing blind research receipts."""
HTML = """
<section id="quantBlindAudit" aria-label="Blind research evidence audit">
<h3>Blind Market Research · owner audit</h3>
<p>This account only · frozen historical first-observed-close evaluations; retrospective evidence, not predictive or trading certification. Raw training data and private note content are not displayed.</p>
<div class="seg"><button class="btn" id="quantBlindAuditLoad" type="button">Load blind research audit</button>
<button class="btn" id="quantBlindAuditOlder" type="button" disabled>Older blind receipts</button></div>
<p id="quantBlindAuditStatus" role="status"></p><div id="quantBlindAuditMetrics"></div><ol id="quantBlindAuditRows"></ol>
</section>
"""
JS = r"""
const quantBlindUUID=x=>typeof x==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
const quantBlindSHA=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const quantBlindDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
function quantBlindTimestamp(x){
 if(typeof x!=='string'||x.length>40)return null;
 const m=x.match(/^(\d{4}-\d{2}-\d{2})T((?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d)(?:\.(\d{1,6}))?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/);
 if(!m||!quantBlindDay(m[1]))return null;
 const ms=Date.parse(m[1]+'T'+m[2]+m[4]);
 return Number.isSafeInteger(ms)?BigInt(ms)*1000n+BigInt((m[3]||'').padEnd(6,'0')):null;
}
function quantBlindBefore(a,b){
 const x=quantBlindTimestamp(a.created_at),y=quantBlindTimestamp(b.created_at);
 return x!==null&&y!==null&&(x<y||(x===y&&a.turn_id<b.turn_id));
}
function quantBlindMetrics(c){
 const count=v=>Number.isSafeInteger(v)&&v>=0&&v<=400, decimal=(v,top)=>typeof v==='string'&&/^\d{1,3}\.\d{8}$/.test(v)&&Number(v)<=top;
 if(!c||c.version!=='blind_prior_signed_return_frequency_v1'||c.point_in_time_verified!==false||
    ![c.unique_samples,c.scored,c.abstained,c.repeated_samples_excluded].every(count)||c.scored+c.abstained!==c.unique_samples||
    c.unique_samples+c.repeated_samples_excluded>400||
    (c.scored?(!decimal(c.accuracy_pct,100)||!decimal(c.mean_multiclass_brier,2)):(c.accuracy_pct!==null||c.mean_multiclass_brier!==null))||
    !Array.isArray(c.by_regime)||c.by_regime.length>20||!Array.isArray(c.calibration)||c.calibration.length>10)
  throw Error('Invalid calibration scope');
 const regimes=new Set(),bins=new Set();let scored=0,abstained=0,errors=0,binCount=0,binHits=0;
 const by_regime=c.by_regime.map(x=>{
  if(!x||typeof x.regime!=='string'||!/^[a-z0-9_-]{1,50}$/i.test(x.regime)||regimes.has(x.regime)||
     ![x.scored,x.errors,x.abstained].every(count)||x.errors>x.scored||!x.scored&&!x.abstained)
   throw Error('Invalid calibration regime');
  regimes.add(x.regime);scored+=x.scored;errors+=x.errors;abstained+=x.abstained;
  return {regime:x.regime,scored:x.scored,errors:x.errors,abstained:x.abstained};
 });
 const calibration=c.calibration.map(x=>{
  if(!x||!Number.isInteger(x.confidence_lower_pct)||x.confidence_lower_pct<0||x.confidence_lower_pct>90||x.confidence_lower_pct%10!==0||
     x.confidence_upper_pct!==x.confidence_lower_pct+10||bins.has(x.confidence_lower_pct)||!count(x.count)||!x.count||
     !decimal(x.mean_confidence_pct,100)||!decimal(x.observed_accuracy_pct,100)||
     Number(x.mean_confidence_pct)<x.confidence_lower_pct-.00000001||Number(x.mean_confidence_pct)>x.confidence_upper_pct+.00000001)
   throw Error('Invalid calibration bucket');
  bins.add(x.confidence_lower_pct);binCount+=x.count;binHits+=Number(x.observed_accuracy_pct)*x.count/100;
  return {lower:x.confidence_lower_pct,upper:x.confidence_upper_pct,count:x.count,mean:x.mean_confidence_pct,accuracy:x.observed_accuracy_pct};
 });
 if(scored!==c.scored||abstained!==c.abstained||binCount!==c.scored||
    (scored&&(Math.abs(Number(c.accuracy_pct)-100*(scored-errors)/scored)>.0000001||Math.abs(binHits-(scored-errors))>.000001)))
  throw Error('Calibration aggregate mismatch');
 return {unique:c.unique_samples,scored,abstained,repeated:c.repeated_samples_excluded,accuracy:c.accuracy_pct,
  brier:c.mean_multiclass_brier,by_regime,calibration};
}
function quantBlindAuditPage(r,before,seen){
 if(!r||r.state!=='owner_audit'||r.execution_eligible!==false||!Array.isArray(r.items)||r.items.length>15||seen.size+r.items.length>400)
  throw Error('Invalid blind audit response');
 const metrics=quantBlindMetrics(r.calibration),ids=new Set(seen),rows=[];let prior=before;
 for(const item of r.items){
  const x=item?.summary,context=x?.context;
  if(!item||!quantBlindUUID(item.receipt_id)||ids.has(item.receipt_id)||
     !['blind_lock','blind_reveal','blind_evaluation'].includes(item.event)||quantBlindTimestamp(item.recorded_at)===null||
     !context||!['NSE','BSE'].includes(context.exchange)||typeof context.symbol!=='string'||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(context.symbol)||
     !quantBlindDay(x.observation_day)||!quantBlindSHA(x.digest))
   throw Error('Invalid blind receipt');
  const position={created_at:item.recorded_at,turn_id:item.receipt_id};
  if(prior&&!quantBlindBefore(position,prior))throw Error('Blind receipt order mismatch');
  prior=position;ids.add(item.receipt_id);
  // Deliberately project only redacted display evidence. No raw model or source rows.
  rows.push({event:item.event,instrument:context.exchange+':'+context.symbol,day:x.observation_day,digest:x.digest,recorded:item.recorded_at});
 }
 const next=r.next;
 if(next!==null&&(!next||typeof next!=='object'||Object.keys(next).sort().join(',')!=='created_at,turn_id'||rows.length!==15||
    next.created_at!==prior?.created_at||next.turn_id!==prior?.turn_id))throw Error('Invalid blind audit cursor');
 return {metrics,rows,ids,next:next===null?null:{created_at:next.created_at,turn_id:next.turn_id}};
}
function quantBlindAudit($,node,request,active,account){
 const load=$('quantBlindAuditLoad'),more=$('quantBlindAuditOlder'),status=$('quantBlindAuditStatus'),host=$('quantBlindAuditMetrics'),rows=$('quantBlindAuditRows');
 let controller=null,revision=0,cursor=null,seen=new Set(),owner=null;
 function reset(){
  controller?.abort();controller=null;revision++;cursor=null;seen=new Set();owner=null;
  status.textContent='';host.replaceChildren();rows.replaceChildren();load.disabled=false;more.disabled=true;
 }
 function paint(c){
  host.replaceChildren(node('p',c.unique+' distinct heldout samples · '+c.scored+' scored · '+c.abstained+' abstained · '+c.repeated+' repeated samples excluded'),
   node('p','Observed accuracy '+(c.accuracy===null?'Unavailable':c.accuracy+'%')+' · mean multiclass Brier '+(c.brier??'Unavailable')));
  if(c.by_regime.length){host.append(node('h4','Observed regime results'));
   for(const x of c.by_regime)host.append(node('p',x.regime+' · '+x.scored+' scored · '+x.errors+' errors · '+x.abstained+' abstained'));}
  if(c.calibration.length){host.append(node('h4','Retrospective confidence bins'));
   for(const x of c.calibration)host.append(node('p',x.lower+'–'+x.upper+'% · '+x.count+' samples · mean confidence '+x.mean+'% · observed accuracy '+x.accuracy+'%'));}
 }
 async function read(older){
  if(!active()||!account()||controller||older&&(!cursor||owner!==account()))return;
  if(!older)reset();
  owner=account();const who=owner,rev=++revision,before=older?cursor:null,c=new AbortController();controller=c;
  const current=()=>active()&&who===account()&&rev===revision&&controller===c;
  load.disabled=true;more.disabled=true;status.textContent='Reading private blind research receipts…';
  try{
   const result=await request('/api/admin/gb-ai/blind-research',{before},c.signal);
   if(!current())return;
   const page=quantBlindAuditPage(result,before,seen);
   // Validate the complete page before any new DOM output.
   paint(page.metrics);
   for(const x of page.rows)rows.append(node('li',x.event.replaceAll('_',' ')+' · '+x.instrument+' · observed '+x.day+' · recorded '+x.recorded+' · SHA-256 '+x.digest));
   seen=page.ids;cursor=page.next;
   status.textContent=seen.size?seen.size+' private evidence receipt(s) loaded.':'No saved blind research receipts.';
  }catch(_){if(current())status.textContent='Blind research audit unavailable · retry explicitly.';}
  finally{
   if(rev===revision&&controller===c){
    if(!active()||who!==account())reset();
    else{controller=null;load.disabled=false;more.disabled=!cursor;}
   }
  }
 }
 load.onclick=()=>read(false);more.onclick=()=>read(true);
 return {reset};
}
"""

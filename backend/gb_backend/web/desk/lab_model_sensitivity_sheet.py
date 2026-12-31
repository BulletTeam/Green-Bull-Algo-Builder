"""Selected exact Options sensitivity cells → local typed same-draft Sheet copy."""
JS=r"""
const dockRiskCopySHA=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
function dockRiskCopyKeys(value,keys){
 return value&&typeof value==='object'&&!Array.isArray(value)&&replayCanonicalJSON(Object.keys(value).sort())===replayCanonicalJSON(keys.split(' ').sort());
}
function dockRiskCopyDecimal(v){
 if(typeof v==='number'&&!Number.isFinite(v))throw Error('Invalid model Decimal');
 const s=typeof v==='number'?String(v):v,m=typeof s==='string'&&/^(-?)(\d{1,32})(?:\.(\d{1,32}))?(?:[eE]([+-]?\d{1,3}))?$/.exec(s);
 if(!m)throw Error('Invalid model Decimal');
 const fractional=m[3]||'',exponent=Number(m[4]||0),scale=fractional.length-exponent;
 if(Math.abs(exponent)>128||scale>128)throw Error('Model Decimal exceeds bounded precision');
 let digits=(m[2]+fractional).replace(/^0+(?=\d)/,'');
 if(!/[1-9]/.test(digits))return '0';
 if(scale<=0)return m[1]+digits+'0'.repeat(-scale);
 digits=digits.padStart(scale+1,'0');
 const tail=digits.slice(-scale).replace(/0+$/,'');return m[1]+digits.slice(0,-scale)+(tail?'.'+tail:'');
}
function dockRiskCopyIdentity(l){
 if(!dockSheetReturnDay(l?.expiry)||!['CE','PE'].includes(l.option_type)||!['BUY','SELL'].includes(l.side)||!Number.isSafeInteger(l.quantity)||l.quantity<1||
    l.exchange_token!==null&&(typeof l.exchange_token!=='string'||! /^\d{1,20}$/.test(l.exchange_token)))throw Error('Invalid exact draft contract identity');
 return {expiry:l.expiry,option_type:l.option_type,strike:dockRiskCopyDecimal(l.strike),side:l.side,quantity:l.quantity,exchange_token:l.exchange_token};
}
function dockRiskCopyDraft(d){
 if(!dockRiskCopyKeys(d,'underlying spot valuation_day rate_pct legs')||! /^[A-Z][A-Z0-9_]{0,15}$/.test(d.underlying)||
    !dockSheetReturnDay(d.valuation_day)||!Array.isArray(d.legs)||d.legs.length<1||d.legs.length>8||
    d.legs.some(l=>!dockRiskCopyKeys(l,'expiry option_type strike quantity side entry iv_pct exchange_token')))
  throw Error('Select an exact Options model draft');
 return {underlying:d.underlying,spot:dockRiskCopyDecimal(d.spot),valuation_day:d.valuation_day,rate_pct:dockRiskCopyDecimal(d.rate_pct),
  legs:d.legs.map(l=>({...dockRiskCopyIdentity(l),entry:dockRiskCopyDecimal(l.entry),iv_pct:dockRiskCopyDecimal(l.iv_pct)}))};
}
function dockRiskCopyTerms(t,d){
 if(t===null||t===undefined)t=riskDefault(d);
 if(!dockRiskCopyKeys(t,'legs branches grid')||!Array.isArray(t.legs)||t.legs.length!==d.legs.length||!Array.isArray(t.branches)||t.branches.length>6||
    !dockRiskCopyKeys(t.grid,'spot_min_pct spot_max_pct spot_step_pct iv_shifts_pp elapsed_days rate_shift_pp'))throw Error('Invalid model terms');
 const legs=t.legs.map((x,i)=>{
  if(!dockRiskCopyKeys(x,'identity role lot_size entry_cost exit_cost')||!dockRiskCopyKeys(x.identity,'expiry option_type strike quantity side exchange_token')||
     !['research','primary','hedge','adjustment'].includes(x.role)||x.lot_size!==null&&(!Number.isSafeInteger(x.lot_size)||x.lot_size<1))
   throw Error('Invalid model leg terms');
  const identity=dockRiskCopyIdentity(x.identity);
  if(replayCanonicalJSON(identity)!==replayCanonicalJSON(dockRiskCopyIdentity(d.legs[i])))throw Error('Model terms do not bind the exact selected leg');
  return {identity,role:x.role,lot_size:x.lot_size,entry_cost:dockRiskCopyDecimal(x.entry_cost),exit_cost:dockRiskCopyDecimal(x.exit_cost)};
 });
 const branches=t.branches.map(x=>{
  if(!dockRiskCopyKeys(x,'name spot_shift_pct elapsed_days rate_shift_pp iv_shifts_pp')||typeof x.name!=='string'||!x.name.trim()||
     !Number.isSafeInteger(x.elapsed_days)||!Array.isArray(x.iv_shifts_pp)||x.iv_shifts_pp.length!==legs.length)throw Error('Invalid model branch scope');
  return {name:x.name.trim(),spot_shift_pct:dockRiskCopyDecimal(x.spot_shift_pct),elapsed_days:x.elapsed_days,
   rate_shift_pp:dockRiskCopyDecimal(x.rate_shift_pp),iv_shifts_pp:x.iv_shifts_pp.map(dockRiskCopyDecimal)};
 });
 const g=t.grid;
 if(![g.spot_min_pct,g.spot_max_pct,g.spot_step_pct,g.elapsed_days].every(Number.isSafeInteger)||g.spot_min_pct<-90||g.spot_max_pct>200||
   g.spot_step_pct<1||g.spot_max_pct<=g.spot_min_pct||(g.spot_max_pct-g.spot_min_pct)%g.spot_step_pct||
   (g.spot_max_pct-g.spot_min_pct)/g.spot_step_pct+1>21||g.elapsed_days<0||g.elapsed_days>365||
   !Array.isArray(g.iv_shifts_pp)||g.iv_shifts_pp.length<1||g.iv_shifts_pp.length>9||
   g.iv_shifts_pp.some((v,i)=>!Number.isSafeInteger(v)||v<-100||v>100||i&&v<=g.iv_shifts_pp[i-1]))
  throw Error('Invalid model sensitivity grid scope');
 return {legs,branches,grid:{...g,rate_shift_pp:dockRiskCopyDecimal(g.rate_shift_pp)}};
}
function dockRiskCopyScope(context){
 if(context?.kind!=='options')throw Error('Options Lab draft required');
 const draft=dockRiskCopyDraft(context.draft),terms=dockRiskCopyTerms(context.risk_terms,draft);
 return {draft,terms,strategy:context.strategy??null};
}
function dockRiskCopyReceiptShape(r,ctx){
 if(r?.model_only!==true||r.live!==false||r.execution_eligible!==false||r.contract_verified!==false||r.quotes_available!==false||r.margin_available!==false||
    !dockRiskCopySHA(r.input_sha256)||!dockRiskCopySHA(r.evidence_sha256))throw Error('Exact theoretical model-only receipt required');
 const draft=dockRiskCopyDraft(r.draft),terms=dockRiskCopyTerms(r.terms,draft);
 if(replayCanonicalJSON([draft,terms])!==replayCanonicalJSON([ctx.draft,ctx.terms]))throw Error('Model receipt differs from current exact draft or terms');
 const g=r.grid,expected=terms.grid,spots=[];for(let x=expected.spot_min_pct;x<=expected.spot_max_pct;x+=expected.spot_step_pct)spots.push(x);
 if(!g||!Array.isArray(g.rows)||g.rows.length!==expected.iv_shifts_pp.length||
    replayCanonicalJSON(g.spot_shifts_pct)!==replayCanonicalJSON(spots)||replayCanonicalJSON(g.iv_shifts_pp)!==replayCanonicalJSON(expected.iv_shifts_pp)||
    g.elapsed_days!==expected.elapsed_days||dockRiskCopyDecimal(g.rate_shift_pp)!==expected.rate_shift_pp||
    r.baseline?.valuation_day!==draft.valuation_day||typeof r.baseline?.spot!=='string'||Number(r.baseline.spot)<=0||! /^\d{1,32}(?:\.\d{1,32})?$/.test(r.baseline.spot))
  throw Error('Sensitivity axes or model baseline differ from exact assumptions');
 let known=0,unknown=0;
 const reasons=['past_first_nominal_expiry','spot_outside_model_bounds','rate_outside_model_bounds','iv_outside_model_bounds','canonical_price_unavailable'];
 for(const [i,row] of g.rows.entries()){
  if(row.iv_shift_pp!==g.iv_shifts_pp[i]||!Array.isArray(row.cells)||row.cells.length!==spots.length)throw Error('Sensitivity matrix row scope changed');
  for(const [j,cell] of row.cells.entries()){
   if(!dockRiskCopyKeys(cell,'spot_shift_pct spot net_pnl change_from_baseline reason')||cell.spot_shift_pct!==spots[j]||
      typeof cell.spot!=='string'||! /^-?\d{1,32}(?:\.\d{1,32})?$/.test(cell.spot)||Number(cell.spot)<=0)throw Error('Invalid sensitivity cell identity');
   if(cell.reason===null){
    if(typeof cell.net_pnl!=='string'||typeof cell.change_from_baseline!=='string'||
       ! /^-?\d{1,32}(?:\.\d{1,32})?$/.test(cell.net_pnl)||! /^-?\d{1,32}(?:\.\d{1,32})?$/.test(cell.change_from_baseline))
     throw Error('Invalid modeled sensitivity INR');
    known++;
   }else{
    if(!reasons.includes(cell.reason)||cell.net_pnl!==null||cell.change_from_baseline!==null)throw Error('Unavailable scenario cannot carry a modeled value');
    unknown++;
   }
  }
 }
 if(known!==g.known_cells||unknown!==g.unknown_cells||
    typeof r.baseline.net_pnl!=='string'||typeof r.total_assumed_cost!=='string'||
    dockRiskCopyDecimal(r.total_assumed_cost).startsWith('-'))throw Error('Sensitivity receipt counts or baseline mismatch');
 dockRiskCopyDecimal(r.baseline.net_pnl);
 return {g,draft,terms};
}
async function dockRiskCopyProject(r,ctx,ivIndex,first,last,current){
 const {g}=dockRiskCopyReceiptShape(r,ctx);
 if(!Number.isSafeInteger(ivIndex)||ivIndex<0||ivIndex>=g.rows.length||!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||
    first<1||last<first||last>g.spot_shifts_pct.length||last-first+1>6)throw Error('Select one IV row and one to six contiguous original spot cells; no truncation');
 const payload={...r};delete payload.evidence_sha256;
 if(await dockSheetReturnDigest([r.draft,r.terms])!==r.input_sha256||await dockSheetReturnDigest(payload)!==r.evidence_sha256)
  throw Error('Exact model input or receipt digest mismatch');
 if(!current())return null;
 const row=g.rows[ivIndex],members=[];
 for(let j=first-1;j<last;j++){
  const cell=row.cells[j],row_sha256=await dockSheetReturnDigest({iv_shift_pp:row.iv_shift_pp,cell});if(!current())return null;
  members.push({original_spot_index:j+1,spot_shift_pct:cell.spot_shift_pct,spot:cell.spot,net_pnl:cell.net_pnl,
   change_from_baseline:cell.change_from_baseline,reason:cell.reason,source_cell_sha256:row_sha256});
 }
 const receipt={version:'typed_option_sensitivity_range_v1',model_input_sha256:r.input_sha256,model_receipt_sha256:r.evidence_sha256,
  underlying:r.draft.underlying,valuation_day:r.draft.valuation_day,assumed_baseline_spot:r.baseline.spot,baseline_net_pnl:r.baseline.net_pnl,
  total_assumed_cost:r.total_assumed_cost,iv_shift_pp:row.iv_shift_pp,elapsed_days:g.elapsed_days,rate_shift_pp:g.rate_shift_pp,
  iv_row_index:ivIndex+1,first_spot_index:first,last_spot_index:last,total_spot_points:g.spot_shifts_pct.length,
  known_count:members.filter(x=>x.net_pnl!==null).length,unavailable_count:members.filter(x=>x.net_pnl===null).length,
  rows:members,units:{spot_shift:'percent',iv_shift:'percentage_points',spot:'INR',net_pnl:'INR',change_from_baseline:'INR'},
  method:'Alternative user-assumed model scenarios, never additive outcomes; no live quote, forecast, margin or order evidence.',
  live:false,execution_eligible:false,model_only:true};
 return {...receipt,evidence_sha256:await dockSheetReturnDigest(receipt)};
}
function dockRiskCopyPlan(r){
 if(r?.version!=='typed_option_sensitivity_range_v1'||r.model_only!==true||r.live!==false||r.execution_eligible!==false||
    !dockRiskCopySHA(r.model_input_sha256)||!dockRiskCopySHA(r.model_receipt_sha256)||!dockRiskCopySHA(r.evidence_sha256)||
    !Array.isArray(r.rows)||!r.rows.length||r.rows.length>6||r.last_spot_index-r.first_spot_index+1!==r.rows.length)
  throw Error('Exact bounded model sensitivity selection required');
 const cells={A1:'Model input SHA-256',B1:'sha256:'+r.model_input_sha256,C1:'Model receipt SHA-256',D1:'sha256:'+r.model_receipt_sha256,
  E1:'Selected model range SHA-256',F1:'sha256:'+r.evidence_sha256,
  A2:'Underlying (model)',B2:r.underlying,C2:'Model valuation day',D2:r.valuation_day,E2:'Assumed baseline spot INR',F2:r.assumed_baseline_spot,
  A3:'IV shift (pp)',B3:String(r.iv_shift_pp),C3:'Elapsed model days',D3:String(r.elapsed_days),E3:'Rate shift (pp)',F3:r.rate_shift_pp,
  A4:'Spot shift (%)',B4:'Assumed spot INR',C4:'Net theoretical P/L INR',D4:'Delta vs baseline INR',E4:'Modeled state / reason',F4:'Source cell SHA-256',
  A11:'Baseline modeled net INR',B11:r.baseline_net_pnl,C11:'Assumed cost INR',D11:r.total_assumed_cost,E11:'Known / unavailable',F11:r.known_count+' / '+r.unavailable_count,
  A12:'Model only; alternatives not additive',B12:'No observed quote or forecast',C12:'No source snapshot pin',D12:'Editable copy; verify again after edits',
  E12:'IV row '+r.iv_row_index+' · spot indices '+r.first_spot_index+'–'+r.last_spot_index+' of '+r.total_spot_points,F12:'No broker order or margin claim'};
 for(const [i,row] of r.rows.entries()){
  const n=i+5;if(row.original_spot_index!==r.first_spot_index+i||!dockRiskCopySHA(row.source_cell_sha256))throw Error('Selected sensitivity row identity mismatch');
  Object.assign(cells,{['A'+n]:String(row.spot_shift_pct),['B'+n]:row.spot,['C'+n]:row.net_pnl??'Unavailable',
   ['D'+n]:row.change_from_baseline??'Unavailable',['E'+n]:row.reason??'Modeled',['F'+n]:'sha256:'+row.source_cell_sha256});
 }
 if(Object.keys(cells).length>72||Object.values(cells).some(v=>typeof v!=='string'||v.length>96||/[\x00-\x1f]/.test(v)||v.startsWith('=')))
  throw Error('Model sensitivity copy exceeds bounded Sheet cells');
 return cells;
}
const dockRiskCopyUnpinned=p=>p?.tool==='sheet'&&(!Object.hasOwn(p,'sheet_pins')||Array.isArray(p.sheet_pins)&&p.sheet_pins.length===0)&&
 (!Object.hasOwn(p,'sheet_settings')||p.sheet_settings!==null&&typeof p.sheet_settings==='object'&&!Array.isArray(p.sheet_settings)&&Object.keys(p.sheet_settings).length===0);
function dockRiskGridTransfer(host,l,source,r){
 const box=node('section',''),status=node('p',''),iv=node('select',''),dest=node('select','');status.setAttribute('role','status');
 iv.setAttribute('aria-label','Sensitivity IV row');dest.setAttribute('aria-label','Destination sensitivity Sheet');
 box.append(node('h4','Selected modeled sensitivity cells → typed Sheet copy'),
  node('p','Select one exact IV row and up to six original spot cells. Alternative modeled outcomes are not additive; no observed quote, forecast or source pin.'));
 let context,stamp;
 try{context=dockRiskCopyScope(dockPanelContext(source,l));stamp=replayCanonicalJSON(context);dockRiskCopyReceiptShape(r,context);}
 catch(e){box.append(node('p',e.message));host.append(box);return;}
 const same=p=>{try{return p?.tool==='sheet'&&replayCanonicalJSON(dockRiskCopyScope(dockPanelContext(p,l)))===stamp;}catch(_){return false;}};
 function active(){
  if(retired||gen!==epoch||mutation!==dockMutation||dockCurrent()!==l||!l.panels.includes(source)||!box.isConnected||!box.getClientRects().length||document.hidden)return false;
  try{return replayCanonicalJSON(dockRiskCopyScope(dockPanelContext(source,l)))===stamp;}catch(_){return false;}
 }
 const gen=epoch,mutation=dockMutation;
 iv.append(...r.grid.iv_shifts_pp.map((x,i)=>new Option(String(x)+' pp',String(i))));
 dest.append(new Option('Choose same-draft Sheet',''),...l.panels.filter(same).map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 const [aLabel,a]=dockField('First original sensitivity spot index','number','1',{min:'1',max:String(r.grid.spot_shifts_pct.length),step:'1'});
 const [bLabel,b]=dockField('Last original sensitivity spot index','number',String(Math.min(6,r.grid.spot_shifts_pct.length)),{min:'1',max:String(r.grid.spot_shifts_pct.length),step:'1'});
 let rev=0,busy=false,retired=false;
 const target=()=>{const p=l.panels.find(x=>x.id===dest.value);return same(p)?p:null;};
 const blank=p=>dockRiskCopyUnpinned(p)&&Object.keys(p.cells||{}).length===0;
 function controls(){
  const p=target(),first=Number(a.value),last=Number(b.value),valid=!!a.value&&!!b.value&&a.checkValidity()&&b.checkValidity()&&first<=last&&last-first+1<=6&&
   Number.isSafeInteger(Number(iv.value))&&iv.value!==''&&Number(iv.value)>=0&&Number(iv.value)<r.grid.rows.length;
  const ready=!busy&&active()&&!!p&&valid;map.disabled=!ready||!blank(p);verify.disabled=!ready||!Object.keys(p.cells||{}).length;
 }
 async function apply(mode){
  const p=target();if(busy||!active()||!p||mode==='map'&&!blank(p)||mode==='verify'&&!Object.keys(p.cells||{}).length)return;
  const q=++rev,selection=[iv.value,a.value,b.value],targetStamp=replayCanonicalJSON([p.cells||{},p.sheet_pins??null,p.sheet_settings??null,dockPanelContext(p,l)]);
  const current=()=>q===rev&&active()&&target()===p&&dest.value===p.id&&
   replayCanonicalJSON(selection)===replayCanonicalJSON([iv.value,a.value,b.value])&&
   replayCanonicalJSON([p.cells||{},p.sheet_pins??null,p.sheet_settings??null,dockPanelContext(p,l)])===targetStamp;
  busy=true;controls();status.textContent='Checking exact selected model receipt and destination copy…';
  try{
   if(!a.value||!b.value||!a.checkValidity()||!b.checkValidity()||!iv.value)throw Error('Choose valid original sensitivity indices');
   const receipt=await dockRiskCopyProject(r,context,Number(iv.value),Number(a.value),Number(b.value),current);
   if(!receipt||!current())return;
   const cells=dockRiskCopyPlan(receipt);
   if(mode==='verify'){
    if(!dockRiskCopyUnpinned(p)||replayCanonicalJSON(p.cells||{})!==replayCanonicalJSON(cells))throw Error('Copied cells, settings or model receipt markers differ; nothing replaced.');
    status.textContent='Exact local model sensitivity copy verified · selected range SHA-256 '+receipt.evidence_sha256+' · no edits made.';return;
   }
   if(!blank(p))throw Error('Destination Sheet changed; nothing replaced.');
   dockStopAutosave('Autosave paused · model sensitivity copy requires explicit save');
   p.cells={...cells};
   const message='Copied '+receipt.rows.length+' exact alternative model scenarios locally · save workspace explicitly.';
   status.textContent=message;dockChange();if(typeof $==='function'){const banner=$('dockStatus');if(banner)banner.textContent=message;}
  }catch(e){if(current())status.textContent=e.message;}
  finally{busy=false;if(box.isConnected)controls();}
 }
 const map=dockButton('Copy selected sensitivity cells into empty Sheet',()=>apply('map')),
  verify=dockButton('Verify selected sensitivity Sheet copy',()=>apply('verify'));
 function changed(){rev++;status.textContent='Choose a same-draft unpinned Sheet and one to six original spot cells.';controls();}
 function clear(){retired=true;rev++;status.textContent='Model selection changed; refresh exact model receipt before copying.';controls();}
 iv.onchange=dest.onchange=a.oninput=b.oninput=changed;
 box.append(iv,aLabel,bLabel,dest,map,verify,status);host.append(box);changed();
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);
 dockTypedPivotViews.add({box,clear});
}
"""

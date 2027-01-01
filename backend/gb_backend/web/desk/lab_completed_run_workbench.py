"""Owner-retained completed run trade table → typed Options Workbench range."""
JS=r"""
const dockRunSHA=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const dockRunUUID=x=>typeof x==='string'&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(x);
const dockRunTime=x=>typeof x==='string'&&/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(x);
async function dockRunRawDigest(raw){
 if(typeof raw!=='string'||raw.length>24*1024*1024)throw Error('Retained receipt exceeds bounded client capture');
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(raw)))).map(x=>x.toString(16).padStart(2,'0')).join('');
}
async function dockRunWitness(r,identity,runId){
 const model=r?.result?.report,archive=model?.archive,dataset=r?.dataset;
 if(!dockRunUUID(runId)||!dockRunUUID(identity?.strategy_id)||!dockRunSHA(identity?.snapshot_hash)||r?.run_id!==runId||r.strategy_id!==identity.strategy_id||
    r.snapshot_hash!==identity.snapshot_hash||r.backtest_performed!==true||r.coverage_verified!==false||r.execution_eligible!==false||r.live_orders_enabled!==false||
    typeof r.instrument!=='string'||! /^[A-Z][A-Z0-9_]{0,15}$/.test(r.instrument)||!dockRunSHA(dataset?.dataset_sha256)||dataset.scope?.instrument!==r.instrument||
    model?.schema_version!==1||model.coverage_certified!==false||model.live_certified!==false||!dockRunSHA(model.engine_sha256)||!dockRunSHA(model.settings_sha256)||
    archive?.instrument!==r.instrument||!dockRunSHA(archive.dataset_sha256)||!Number.isSafeInteger(archive.base_minutes)||archive.base_minutes<1||
    !Array.isArray(r.result?.trades)||r.result.trades.length>100000)
  throw Error('Retained owner run or exact model/archive receipt unavailable');
 const raw=r.input_snapshot_canonical_json,settingsRaw=model.settings_canonical_json;
 if(typeof raw!=='string'||raw.length>4*1024*1024||typeof settingsRaw!=='string'||settingsRaw.length>4*1024*1024||
    await dockRunRawDigest(raw)!==r.snapshot_hash||await dockRunRawDigest(settingsRaw)!==model.settings_sha256||
    replayCanonicalJSON(JSON.parse(raw))!==replayCanonicalJSON(r.input_snapshot)||
    replayCanonicalJSON(JSON.parse(settingsRaw))!==replayCanonicalJSON(model.settings))
  throw Error('Exact saved revision or normalized model settings witness unavailable');
 // This is a client capture fingerprint of the authorized immutable report
 // read, not an issued server signature or original serialized DB bytes.
 const captureSHA=await dockRunRawDigest(replayCanonicalJSON(r));
 return {run_id:runId,strategy_id:r.strategy_id,revision_sha256:r.snapshot_hash,model_settings_sha256:model.settings_sha256,engine_sha256:model.engine_sha256,
  loaded_archive_sha256:archive.dataset_sha256,source_dataset_sha256:dataset.dataset_sha256,instrument:r.instrument,
  base_minutes:archive.base_minutes,captured_response_sha256:captureSHA,total_trades:r.result.trades.length};
}
function dockRunCents(v){
 if(typeof v==='number'&&(!Number.isFinite(v)||Math.abs(v)>1e12))throw Error('Modeled INR exceeds exact retained-cent bounds');
 if(typeof v!=='number'&&typeof v!=='string')throw Error('Invalid retained modeled net');
 const s=String(v);if(!/^[-+]?\d{1,14}(?:\.\d{1,2})?$/.test(s))throw Error('Retained modeled net is not exact two-decimal INR');
 const [whole,frac='']=s.replace(/^[-+]/,'').split('.'),n=BigInt(whole)*100n+BigInt((frac+'00').slice(0,2));
 if(n>9007199254740991n)throw Error('Modeled INR exceeds exact retained-cent bounds');
 return s.startsWith('-')?-n:n;
}
function dockRunINR(cents){
 const negative=cents<0n,n=negative?-cents:cents;return (negative?'-':'')+String(n/100n)+'.'+String(n%100n).padStart(2,'0');
}
async function dockRunTradeProjection(r,w,identity,runId,first,last,current){
 if(!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||last-first+1>100||last>w.total_trades)
  throw Error('Select one to 100 original retained trade rows; no truncation');
 const fresh=await dockRunWitness(r,identity,runId);
 if(!current())return null;
 if(replayCanonicalJSON(fresh)!==replayCanonicalJSON(w))throw Error('Captured owner run changed; reopen the saved report');
 const rows=[];let cumulative=0n,known=0,open=0,missing=0;
 for(let i=first-1;i<last;i++){
  const trade=r.result.trades[i];
  if(!trade||!dockSheetReturnDay(trade.date)||!dockRunTime(trade.in))
   throw Error('Retained trade identity unavailable at original row '+(i+1));
  let state,net=null,subtotal=null;
  if(trade.open===true){state='open_model_mark_excluded';open++;}
  else if(trade.open!==false||trade.rem!==0||trade.exit_evidence_state==='scheduled_exit_unavailable'||!dockRunTime(trade.out)||trade.net===null||trade.net===undefined){
   state='modeled_net_unavailable';missing++;
  }else{
   const cents=dockRunCents(trade.net);cumulative+=cents;known++;
   state='closed_modeled_net';net=dockRunINR(cents);subtotal=dockRunINR(cumulative);
  }
  const row_sha256=await dockRunRawDigest(replayCanonicalJSON(trade));if(!current())return null;
  rows.push({trade_index:i,trade_number:i+1,day:trade.date,entry_time:trade.in,exit_time:dockRunTime(trade.out)?trade.out:null,state,
   modeled_net_inr:net,known_closed_subtotal_inr:subtotal,unit:'INR',captured_trade_row_sha256:row_sha256});
 }
 const result={version:'captured_completed_run_trade_range_v1',source:w,first_trade_number:first,last_trade_number:last,selected_count:rows.length,
  known_closed_count:known,excluded_open_count:open,unavailable_count:missing,
  known_closed_selected_net_inr:known?dockRunINR(cumulative):null,rows,unit:'INR',
  method:'Original retained trade indices only. Closed modeled net INR at retained cent precision, not actual broker fills. Open marks and unavailable closed values are excluded. Cumulative value is the known-selected-closed subtotal, not full strategy P/L.',
  coverage_verified:false,live:false,execution_eligible:false};
 return {...result,evidence_sha256:await dockRunRawDigest(replayCanonicalJSON(result))};
}

function dockRunTradeSheetPlan(r){
 const w=r?.source;
 if(r?.version!=='captured_completed_run_trade_range_v1'||r.live!==false||r.execution_eligible!==false||r.coverage_verified!==false||
    r.unit!=='INR'||!dockRunSHA(r.evidence_sha256)||!w||!dockRunUUID(w.run_id)||!dockRunUUID(w.strategy_id)||
    !['revision_sha256','model_settings_sha256','engine_sha256','loaded_archive_sha256','source_dataset_sha256','captured_response_sha256'].every(k=>dockRunSHA(w[k]))||
    typeof w.instrument!=='string'||! /^[A-Z][A-Z0-9_]{0,15}$/.test(w.instrument)||!Number.isSafeInteger(w.total_trades)||
    !Array.isArray(r.rows)||r.rows.length<1||r.rows.length>6||r.selected_count!==r.rows.length||
    !Number.isSafeInteger(r.first_trade_number)||!Number.isSafeInteger(r.last_trade_number)||r.first_trade_number<1||
    r.last_trade_number-r.first_trade_number+1!==r.rows.length||r.last_trade_number>w.total_trades)
  throw Error('Choose one to six exact contiguous original trade rows; no truncation');
 const cells={A1:'Completed retained run',B1:w.run_id,C1:'Strategy revision SHA-256',D1:'sha256:'+w.revision_sha256,
  E1:'Client captured response SHA-256',F1:'sha256:'+w.captured_response_sha256,
  A2:'Strategy ID',B2:w.strategy_id,C2:'Model settings SHA-256',D2:'sha256:'+w.model_settings_sha256,
  E2:'Selected dataset SHA-256',F2:'sha256:'+r.evidence_sha256,
  A3:'Loaded archive SHA-256',B3:'sha256:'+w.loaded_archive_sha256,C3:'Source dataset SHA-256',D3:'sha256:'+w.source_dataset_sha256,
  E3:'Engine SHA-256',F3:'sha256:'+w.engine_sha256,
  A4:'Original trade #',B4:'Date entry / exit',C4:'Modeled state',D4:'Closed modeled net INR',E4:'Known closed subtotal INR',F4:'Captured trade row SHA-256',
  A11:'Selected original range',B11:r.first_trade_number+'–'+r.last_trade_number+' of '+w.total_trades,
  C11:'Known / open / unavailable',D11:'',E11:'Known closed selected subtotal INR',F11:'',
  A12:'Client-captured owner report · '+w.instrument,B12:'Not server signature',C12:'No research snapshot pin',
  D12:'Editable copy; verify again after edits',E12:'Historical model only',F12:'No broker fill or live claim'};
 let cumulative=0n,known=0,open=0,missing=0;const refs=[];
 for(const [i,row] of r.rows.entries()){
  const n=i+5,expected=r.first_trade_number+i;
  if(row.trade_number!==expected||row.trade_index!==expected-1||row.unit!=='INR'||!dockSheetReturnDay(row.day)||!dockRunTime(row.entry_time)||
    row.exit_time!==null&&!dockRunTime(row.exit_time)||!dockRunSHA(row.captured_trade_row_sha256)||
    !['closed_modeled_net','open_model_mark_excluded','modeled_net_unavailable'].includes(row.state))
   throw Error('Invalid captured modeled trade identity or unit');
  let net='Unavailable',subtotal='Unavailable';
  if(row.state==='closed_modeled_net'){
   if(!row.exit_time||typeof row.modeled_net_inr!=='string'||typeof row.known_closed_subtotal_inr!=='string')
    throw Error('Closed modeled net evidence unavailable');
   const cents=dockRunCents(row.modeled_net_inr);
   if(dockRunINR(cents)!==row.modeled_net_inr)throw Error('Modeled net must be exact retained Decimal cents');
   cumulative+=cents;known++;
   if(dockRunINR(cumulative)!==row.known_closed_subtotal_inr)throw Error('Captured known selected subtotal mismatch');
   refs.push('D'+n);net=row.modeled_net_inr;subtotal='=SUM('+refs.join(',')+')';
  }else{
   if(row.modeled_net_inr!==null||row.known_closed_subtotal_inr!==null)throw Error('Open or unavailable modeled values cannot become zero');
   if(row.state==='open_model_mark_excluded')open++;else missing++;
  }
  Object.assign(cells,{['A'+n]:String(expected),['B'+n]:row.day+' '+row.entry_time+' / '+(row.exit_time??'Unavailable'),
   ['C'+n]:row.state,['D'+n]:net,['E'+n]:subtotal,['F'+n]:'sha256:'+row.captured_trade_row_sha256});
 }
 if(known!==r.known_closed_count||open!==r.excluded_open_count||missing!==r.unavailable_count||
    (known?dockRunINR(cumulative):null)!==r.known_closed_selected_net_inr)
  throw Error('Captured modeled count or exact subtotal mismatch');
 cells.D11=known+' / '+open+' / '+missing;cells.F11=refs.length?'=SUM('+refs.join(',')+')':'Unavailable';
 if(Object.keys(cells).length>72||Object.entries(cells).some(([key,value])=>typeof value!=='string'||value.length>96||/[\x00-\x1f]/.test(value)||
   value.startsWith('=')&&!/^(E[5-9]|E10|F11)$/.test(key)))
  throw Error('Modeled trade copy exceeds bounded Sheet cells');
 return {cells,known_closed:known,open_excluded:open,unavailable:missing,subtotal:known?dockRunINR(cumulative):null};
}
function dockRunTradeSheetUnpinned(p){
 return p?.tool==='sheet'&&(!Object.hasOwn(p,'sheet_pins')||Array.isArray(p.sheet_pins)&&p.sheet_pins.length===0)&&
  (!Object.hasOwn(p,'sheet_settings')||p.sheet_settings!==null&&typeof p.sheet_settings==='object'&&!Array.isArray(p.sheet_settings)&&Object.keys(p.sheet_settings).length===0);
}
function dockRunTradeSheetTransfer(host,l,source,r,capturedCurrent){
 const box=node('section',''),status=node('p',''),dest=node('select','');status.setAttribute('role','status');dest.setAttribute('aria-label','Destination completed trade Sheet');
 box.append(node('h4','Selected modeled trades → typed Sheet copy'),
  node('p','Choose an empty, unpinned Sheet of the same Options strategy revision. This makes an editable local copy of one to six original trades with exact INR cents and known-only subtotal formulas, not a server-pinned source. Verify the copy again after edits.'));
 function matches(context){return context?.kind==='options'&&context.strategy?.strategy_id===r.source.strategy_id&&context.strategy?.snapshot_hash===r.source.revision_sha256;}
 function sameTarget(p){return p?.tool==='sheet'&&matches(dockPanelContext(p,l));}
 function scope(){return box.isConnected&&dockCurrent()===l&&l.kind==='options'&&l.panels.includes(source)&&
   matches(dockPanelContext(source,l))&&capturedCurrent()&&box.getClientRects().length>0&&!document.hidden;}
 dest.append(new Option('Choose same-revision Sheet',''),...l.panels.filter(sameTarget).map(p=>new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id)));
 let rev=0,busy=false;
 function target(){const p=l.panels.find(x=>x.id===dest.value);return sameTarget(p)?p:null;}
 const blank=p=>dockRunTradeSheetUnpinned(p)&&Object.keys(p.cells||{}).length===0;
 function controls(){
  let valid=false;try{dockRunTradeSheetPlan(r);valid=true;}catch(_){}
  const p=target(),ready=!busy&&scope()&&!!p&&valid;
  map.disabled=!ready||!blank(p);verify.disabled=!ready||!Object.keys(p.cells||{}).length;
 }
 async function apply(mode){
  const p=target();if(busy||!scope()||!p||mode==='map'&&!blank(p)||mode==='verify'&&!Object.keys(p.cells||{}).length)return;
  const gen=epoch,mutation=dockMutation,request=++rev,stamp=replayCanonicalJSON([p.cells||{},p.sheet_pins??null,p.sheet_settings??null,dockPanelContext(p,l)]);
  const current=()=>gen===epoch&&mutation===dockMutation&&request===rev&&scope()&&dest.value===p.id&&target()===p&&
    replayCanonicalJSON([p.cells||{},p.sheet_pins??null,p.sheet_settings??null,dockPanelContext(p,l)])===stamp;
  busy=true;controls();status.textContent='Checking exact captured typed trade range and destination copy…';
  try{
   const plan=dockRunTradeSheetPlan(r),payload={...r};delete payload.evidence_sha256;
   const digest=await dockRunRawDigest(replayCanonicalJSON(payload));if(!current())return;
   if(digest!==r.evidence_sha256)throw Error('Captured selected dataset changed; reopen the retained run');
   if(mode==='verify'){
    if(!dockRunTradeSheetUnpinned(p)||replayCanonicalJSON(p.cells||{})!==replayCanonicalJSON(plan.cells))
     throw Error('Copied cells, settings or source markers differ; nothing replaced.');
    status.textContent='Exact local copy verified against this owner-read captured dataset SHA-256 '+digest+' · no edits made.';
    return;
   }
   if(!blank(p))throw Error('Destination Sheet changed; no edits made.');
   dockStopAutosave('Autosave paused · modeled trade copy requires explicit save');
   p.cells={...plan.cells}; // no research report pin, no settings or owner scope changes
   const message='Mapped '+r.rows.length+' exact modeled trade rows locally · save workspace explicitly.';
   status.textContent=message;dockChange();if(typeof $==='function'){const banner=$('dockStatus');if(banner)banner.textContent=message;}
  }catch(error){if(current())status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)controls();}
 }
 const map=dockButton('Copy selected modeled trades into empty Sheet',()=>apply('map')),
  verify=dockButton('Verify selected modeled trade Sheet copy',()=>apply('verify'));
 dest.onchange=()=>{rev++;status.textContent='Choose a blank Sheet to copy, or an existing copy to verify.';controls();};
 box.append(dest,map,verify,status);host.append(box);
 try{dockRunTradeSheetPlan(r);status.textContent='Choose a same-strategy unpinned destination.';}catch(e){status.textContent=e.message;}
 controls();
}

function dockBacktestTradeWorkbench(host,p,l){
 const box=node('section',''),status=node('p',''),out=node('div',''),run=node('select','');status.setAttribute('role','status');run.setAttribute('aria-label','Retained completed Workbench run');
 box.append(node('h4','Completed Backtest trade range → Workbench dataset'),
  node('p','Select an owner-saved completed run of this Options Lab strategy revision. This reads retained historical simulation only; no provider, Backtest rerun, source edits or export.'));
 const selected=()=>dockPanelContext(p,l)?.strategy,scope=selected(),identity=scope?{strategy_id:scope.strategy_id,snapshot_hash:scope.snapshot_hash}:null;
 if(!dockRunUUID(identity?.strategy_id)||!dockRunSHA(identity?.snapshot_hash)){
  box.append(node('p','Select an authorized saved strategy revision in this Options Lab.'));host.append(box);return;
 }
 box.append(node('p','Selected strategy '+identity.strategy_id+' · revision '+identity.snapshot_hash));
 const [firstLabel,first]=dockField('First retained trade number','number','1',{min:'1',max:'1',step:'1'});
 const [lastLabel,last]=dockField('Last retained trade number','number','1',{min:'1',max:'1',step:'1'});
 first.disabled=last.disabled=true;
 let rev=0,busy=false,listed=[],capture=null;
 const active=()=>box.isConnected&&dockCurrent()===l&&l.panels.includes(p)&&!p.collapsed&&
  selected()?.strategy_id===identity.strategy_id&&selected()?.snapshot_hash===identity.snapshot_hash;
 function controls(){open.disabled=busy||!active()||!listed.some(x=>x.run_id===run.value);project.disabled=busy||!active()||!capture||capture.w.total_trades===0;load.disabled=busy||!active();}
 function clearCapture(){rev++;capture=null;out.replaceChildren();first.disabled=last.disabled=true;status.textContent='Open exact retained run again.';controls();}
 function clear(){listed=[];run.replaceChildren(new Option('Choose completed owner run',''));clearCapture();status.textContent='Workbench selection changed; load completed reports again.';}
 const load=dockButton('Load completed reports for selected revision',async()=>{
  if(busy||!active())return;clear();
  const gen=epoch,mutation=dockMutation,request=rev,current=()=>gen===epoch&&mutation===dockMutation&&request===rev&&active();
  busy=true;controls();status.textContent='Reading authorized completed report list…';
  try{
   const r=await api('/api/workspace/backtest/reports',{strategy_id:identity.strategy_id,snapshot_hash:identity.snapshot_hash});
   if(!current())return;
   if(!Array.isArray(r?.items)||r.items.length>100||new Set(r.items.map(x=>x.run_id)).size!==r.items.length||
     r.items.some(x=>!dockRunUUID(x.run_id)||typeof x.created_at!=='string'||!Number.isFinite(Date.parse(x.created_at))))throw Error('Invalid owner report list');
   listed=r.items.map(x=>({run_id:x.run_id,created_at:x.created_at}));
   run.replaceChildren(new Option('Choose completed owner run',''),...listed.map(x=>new Option(x.created_at+' · '+x.run_id,x.run_id)));
   status.textContent=listed.length+' retained completed runs'+(r.truncated?' · latest 100 only':'')+'; choose exact run.';
  }catch(error){if(current())status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)controls();}
 });
 const open=dockButton('Open exact retained completed run',async()=>{
  if(busy||!active()||!listed.some(x=>x.run_id===run.value))return;
  clearCapture();const runId=run.value,gen=epoch,mutation=dockMutation,request=rev,current=()=>gen===epoch&&mutation===dockMutation&&request===rev&&run.value===runId&&active();
  busy=true;controls();status.textContent='Checking immutable run, saved revision and loaded archive witness…';
  try{
   const report=await api('/api/workspace/backtest/report',{run_id:runId});if(!current())return;
   const w=await dockRunWitness(report,identity,runId);if(!current())return;
   capture={report,w,gen,mutation,runId};first.max=last.max=String(Math.max(1,w.total_trades));first.value='1';last.value=String(Math.max(1,Math.min(100,w.total_trades)));first.disabled=last.disabled=!w.total_trades;
   status.textContent=w.total_trades+' original retained trade rows · '+w.instrument+' · choose exact range. Client captured response SHA-256 '+w.captured_response_sha256;
   if(!w.total_trades)out.append(node('p','No retained simulated trades; no dataset fabricated.'));
  }catch(error){if(current())status.textContent=error.message;}
  finally{busy=false;if(box.isConnected)controls();}
 });
 const project=dockButton('Map selected retained trades to Workbench',async()=>{
  if(busy||!active()||!capture)return;
  const saved=capture,a=first.value,b=last.value,request=++rev,
   current=()=>saved===capture&&saved.gen===epoch&&saved.mutation===dockMutation&&request===rev&&run.value===saved.runId&&first.value===a&&last.value===b&&active();
  busy=true;controls();out.replaceChildren();status.textContent='Checking exact selected original trade rows…';
  try{
   if(!current())throw Error('Workbench run selection stale; reopen exact retained run');
   if(!first.checkValidity()||!last.checkValidity())throw Error('Choose valid original trade numbers');
   const result=await dockRunTradeProjection(saved.report,saved.w,identity,saved.runId,Number(a),Number(b),current);
   if(!result||!current())return;
   status.textContent=result.selected_count+' selected · '+result.known_closed_count+' closed modeled net · '+result.excluded_open_count+' open excluded · '+result.unavailable_count+' unavailable';
   out.append(node('p',result.method),
    node('p','Run '+result.source.run_id+' · revision '+result.source.revision_sha256+' · model settings '+result.source.model_settings_sha256),
    node('p','Engine '+result.source.engine_sha256+' · loaded archive '+result.source.loaded_archive_sha256+' · source dataset '+result.source.source_dataset_sha256),
    node('p','Client captured owner-read response SHA-256 '+result.source.captured_response_sha256+' · not server signature. Selected dataset SHA-256 '+result.evidence_sha256),
    node('p','Known closed selected net INR: '+(result.known_closed_selected_net_inr??'Unavailable')+' · chart coordinates approximate; table retains exact cents.'));
   if(result.known_closed_count)dockNumericChart(out,result.rows.map(row=>({...row,minute:row.trade_number,close_time:'Trade '+row.trade_number})),
     [['Closed modeled net (INR)',x=>x.modeled_net_inr],['Known selected closed subtotal (INR)',x=>x.known_closed_subtotal_inr]],'Selected retained Backtest trades — modeled INR');
   else out.append(node('p','No known closed modeled net; chart withheld.'));
   labTable(out,['Original trade number','Date','Entry','Exit','Modeled state','Closed modeled net (INR)','Known selected closed subtotal (INR)','Captured trade row SHA-256'],
    result.rows.map(row=>[row.trade_number,row.day,row.entry_time,row.exit_time??'Unavailable',row.state,row.modeled_net_inr??'Unavailable',row.known_closed_subtotal_inr??'Unavailable',row.captured_trade_row_sha256]));
   dockRunTradeSheetTransfer(out,l,p,result,current);
  }catch(error){if(current())status.textContent=error.message;else if(active()&&capture===saved)status.textContent='Workbench run selection stale; reopen exact retained run';}
  finally{busy=false;if(box.isConnected)controls();}
 });
 run.append(new Option('Choose completed owner run',''));run.onchange=clearCapture;
 first.oninput=last.oninput=()=>{rev++;out.replaceChildren();status.textContent='Range changed; map selected retained trades again.';};
 box.append(load,run,open,firstLabel,lastLabel,project,status,out);host.append(box);controls();
 // Existing dock mutation/disposal registry retires all typed capture views.
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);
 dockTypedPivotViews.add({box,clear});
}
"""

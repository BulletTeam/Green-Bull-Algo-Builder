"""Unified explicit-date long Backtest panel (registered test-only capability)."""
JS=r"""
// The old saved revision panel is not rewritten. When test-only long
// endpoints are absent, callers receive exactly the existing compatibility UI.
if(typeof GB_LONG_BACKTEST_UI_ENABLED!=='undefined'&&GB_LONG_BACKTEST_UI_ENABLED===true){
 const shortSavedBacktestPanel=savedBacktestPanel;
 savedBacktestPanel=function(s,row,crossSession=null,requestedWindow=null){
  const legacy=shortSavedBacktestPanel(s,row,crossSession);
  const panel=node('details','');panel.append(node('summary','Backtest saved revision'));
  const main=node('section',''),form=node('form',''),status=node('p','Preparing Backtest capability…');
  status.setAttribute('role','status');panel.append(main);main.append(form,status);
  const first=node('input',''),last=node('input','');
  first.type=last.type='date';first.required=last.required=true;
  const firstLabel=node('label','Start date'),lastLabel=node('label','End date');
  firstLabel.append(first);lastLabel.append(last);
  const run=node('button','Run Backtest');run.type='submit';run.disabled=true;
  const rangeHint=node('p','Choose exact start/end. Reviewed closed days remain in the requested range; unknown archive gaps block the run.');
  form.append(firstLabel,lastLabel,rangeHint,run);
  const actions=node('div',''),history=node('div',''),resultHost=node('div','');
  const refresh=node('button','Refresh status / history');refresh.type='button';actions.append(refresh);
  main.append(actions,history,resultHost);
  legacy.open=false;legacy.firstElementChild.textContent='Compatibility · legacy short-window Backtest';panel.append(legacy);
  const prefix='/api/workspace/backtest/long/',identity={strategy_id:s.strategy_id,snapshot_hash:s.snapshot_hash};
  const epochAtOpen=epoch;
  let capability=null,capabilityRevision=0,requestSerial=0,timer=null,selected=null,pending=null,listCursor=null,listRevision=0,listBusy=false,submitting=false;
  let capabilityPending=null,draftRequest=null;
  const uuid=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/,hash=/^[0-9a-f]{64}$/;
  const day=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T00:00:00Z'))&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
  const visible=()=>panel.isConnected&&panel.open&&epoch===epochAtOpen&&!document.hidden&&panel.getClientRects().length>0;
  const stop=()=>{if(timer!==null)clearTimeout(timer);timer=null;};
  const current=(serial,id=null)=>visible()&&serial===requestSerial&&(id===null||selected?.run_id===id);
  const exactScope=j=>j&&uuid.test(j.run_id)&&j.strategy_id===identity.strategy_id&&j.snapshot_hash===identity.snapshot_hash&&j.instrument===s.instrument&&
    day(j.first)&&day(j.last)&&j.first<=j.last&&j.execution_eligible===false&&j.live_orders_enabled===false;
  const calendarDays=(a,b)=>day(a)&&day(b)&&a<=b?(Date.parse(b)-Date.parse(a))/86400000+1:null;
  // Builder passes the captured draft window. Preserve it even if the worker
  // cannot admit it; never default to a shorter window or start implicitly.
  if(requestedWindow&&calendarDays(requestedWindow.first,requestedWindow.last)!==null){
   first.value=requestedWindow.first;last.value=requestedWindow.last;
  }
  const valid=()=>capability?.available===true&&calendarDays(first.value,last.value)!==null&&
    calendarDays(first.value,last.value)<=capability.max_calendar_days&&first.validity.valid&&last.validity.valid&&
    (!first.min||first.value>=first.min)&&(!last.max||last.value<=last.max);
  const writeButton=()=>{
   run.disabled=submitting||!!draftRequest||!valid();
   const count=calendarDays(first.value,last.value);
   rangeHint.textContent='Choose exact start/end. Reviewed closed days remain in the requested range; unknown archive gaps block the run.'+
    (capability?.available===true?' Verified worker range limit: '+capability.max_calendar_days+' inclusive calendar dates.':'')+
    (count===null?'':' Selected range: '+count+' inclusive calendar dates.'+(capability?.available===true&&count>capability.max_calendar_days?' Exceeds the current verified worker limit; no dates will be trimmed.':''));
  };
  const reasons={worker_unavailable:'The historical worker is not ready.',capacity_unavailable:'Stored snapshot/report capacity is unavailable.',storage_quota:'Storage admission denied the run.',
    source_authority_unavailable:'Current central archive evidence is unavailable.',full_window_policy_unavailable:'The full-window worker policy is not admitted.',
    source_changed:'Archive evidence changed. Start a new Backtest with the current data.',revision_unavailable:'The saved revision is no longer active.',
    invalid_input:'The exact archive or strategy scope is unavailable.',engine_failed:'The historical evaluation failed.',lease_expired:'The worker was interrupted.',
    attempt_limit:'Retry limit reached.',user_cancelled:'Cancelled by the owner.',long_backtest_admission_unavailable:'The historical job queue is at its storage/capacity limit.'};
  const reason=v=>reasons[v]||'The requested historical operation is unavailable.';
  const stateLabel={queued:'Queued',running:'Running',interrupted:'Interrupted',cancelled:'Cancelled',failed:'Failed',succeeded:'Completed'};
  const phaseLabel={queued:'Waiting for the existing historical worker',preparing_exact_archive:'Preparing and verifying the exact archive',
    evaluating_and_storing:'Evaluating the shared engine and retaining the report',interrupted:'Work interrupted',cancelled:'Cancelled',failed:'Failed',completed:'Completed'};
  const apiCall=(op,body)=>api(prefix+op,body);
  const button=(host,label,fn)=>{const b=node('button',label);b.type='button';b.onclick=fn;host.append(b);return b;};
  function renderStatus(j,serial){
   if(!exactScope(j)||!Object.hasOwn(stateLabel,j.state)||!Object.hasOwn(phaseLabel,j.phase))throw Error('Invalid long Backtest status');
   selected=j;status.textContent=stateLabel[j.state]+' · '+phaseLabel[j.phase]+' · '+j.first+' → '+j.last+
     (j.reason?' · '+reason(j.reason):'')+(j.changed_at?' · Updated '+j.changed_at:'');
   resultHost.replaceChildren(node('p','Run '+j.run_id+' · Historical simulation only; no order execution.'));
   if(j.state==='queued'||j.state==='running')button(resultHost,'Cancel Backtest',async()=>{
    try{const next=await apiCall('cancel',{run_id:j.run_id});if(current(serial,j.run_id)){stop();renderStatus(next,serial);}}
    catch(e){if(current(serial,j.run_id))status.textContent=reason(e.message);}
   });
   if(j.retry_available===true)button(resultHost,'Retry this run',async()=>{
    try{const next=await apiCall('retry',{run_id:j.run_id});if(current(serial,j.run_id))renderStatus(next,serial);}
    catch(e){if(current(serial,j.run_id))status.textContent=reason(e.message);}
   });
   if(j.state==='succeeded'&&j.result_available===true){stop();openSummary(j,serial);return;}
   if(j.state==='queued'||j.state==='running'){
    stop();timer=setTimeout(()=>{if(current(serial,j.run_id))poll(j.run_id,serial);},2000);
   }
  }
  async function poll(id,serial){
   try{const j=await apiCall('status',{run_id:id});if(current(serial,id))renderStatus(j,serial);}
   catch(e){if(current(serial,id)){stop();status.textContent='Status unavailable. Refresh to check the retained run.';}}
  }
  function select(j){stop();requestSerial++;const serial=requestSerial;selected=j;renderStatus(j,serial);}
  async function list(before=null){
   if(!visible()||listBusy)return;listBusy=true;const rev=++listRevision;
   if(before===null)history.replaceChildren(node('h4','Retained long Backtests'));
   try{
    const r=await apiCall('list',{...identity,before});
    if(!visible()||rev!==listRevision)return;
    if(!Array.isArray(r.items)||r.items.length>30)throw Error('Invalid retained job list');
    if(!r.items.length&&before===null)history.append(node('p','No long Backtest run stored for this revision.'));
    for(const j of r.items){
     if(!exactScope(j)||!Object.hasOwn(stateLabel,j.state))throw Error('Invalid retained job identity');
     button(history,j.first+' → '+j.last+' · '+stateLabel[j.state],()=>select(j));
    }
    if(r.next!==null){if(!uuid.test(r.next)||r.next!==r.items.at(-1)?.run_id||r.next===before)throw Error('Invalid history cursor');
      const older=button(history,'Older runs',()=>{older.remove();list(r.next);});}
   }catch(e){if(visible()&&rev===listRevision)history.append(node('p','History unavailable. Refresh to retry.'));}
   finally{listBusy=false;}
  }
  function init(){
   if(capabilityPending)return capabilityPending;
   const task=loadCapability();capabilityPending=task;
   task.finally(()=>{if(capabilityPending===task)capabilityPending=null;});
   return task;
  }
  async function loadCapability(){
   const revision=++capabilityRevision;capability=null;writeButton();
   try{
    const r=await apiCall('capability',identity);
    if(!visible()||revision!==capabilityRevision)return;
    if(!r||typeof r.available!=='boolean'||!(r.available===false&&r.max_calendar_days===null||
       Number.isSafeInteger(r.max_calendar_days)&&r.max_calendar_days>=1&&r.max_calendar_days<=822)||!day(r.latest_completed_day)||
       (r.saved_first!=null&&!day(r.saved_first))||(r.saved_last!=null&&!day(r.saved_last))||
       (r.saved_first&&r.saved_last&&r.saved_first>r.saved_last)||
       r.source!=='existing_archive'||r.execution_eligible!==false||r.live_orders_enabled!==false)
      throw Error('Invalid long Backtest capability');
    capability=r;last.max=r.saved_last&&day(r.saved_last)&&r.saved_last<r.latest_completed_day?r.saved_last:r.latest_completed_day;
    first.max=last.max;first.min=last.min=day(r.saved_first)?r.saved_first:'';
    status.textContent=r.available?'Ready to queue exact archive verification. Coverage is not certified until the run completes.':
      'Long Backtest unavailable: '+reason(r.reason);
    writeButton();list();
   }catch(e){if(visible()&&revision===capabilityRevision){capability=null;writeButton();status.textContent='Long Backtest unavailable. Refresh to check worker readiness.';}}
  }
  const sameDates=scope=>scope&&scope.first===first.value&&scope.last===last.value;
  first.onchange=last.onchange=()=>{
   if(pending&&!sameDates(pending))pending=null;
   if(draftRequest&&!sameDates(draftRequest))draftRequest=null;
   writeButton();
  };
  async function submitExact(){
   if(submitting||!valid()||!visible()||pending&&!sameDates(pending))return false;
   if(!pending)pending={...identity,first:first.value,last:last.value,run_id:crypto.randomUUID()};
   const b=pending,serial=++requestSerial;stop();submitting=true;first.disabled=last.disabled=true;writeButton();status.textContent='Submitting exact historical request…';
   try{
    const j=await apiCall('start',b);
    if(!current(serial))return;
    if(!exactScope(j)||j.run_id!==b.run_id||j.first!==b.first||j.last!==b.last)throw Error('Invalid submitted run');
    pending=null;select(j);list();return true;
   }catch(e){if(current(serial))status.textContent=reason(e.message)+' Retry with the same dates to check the same run ID.';}
   finally{submitting=false;first.disabled=last.disabled=false;if(visible())writeButton();}
   return false;
  }
  form.onsubmit=e=>{e.preventDefault();if(!draftRequest)return submitExact();};
  // Only the explicit Builder Backtest handler invokes this operation.
  // A normal Library/Results panel open or restored draft is read-only.
  panel.gbStartExactDraftBacktest=scope=>{
   if(!visible()||!requestedWindow||scope?.first!==requestedWindow.first||scope?.last!==requestedWindow.last||
      calendarDays(scope.first,scope.last)===null)return Promise.resolve(false);
   if(draftRequest)return draftRequest.promise;
   if(submitting||pending&&(pending.first!==scope.first||pending.last!==scope.last))return Promise.resolve(false);
   first.value=scope.first;last.value=scope.last;
   // A double-click or reopening the same retained run never creates a
   // second copy/job. A new explicit form Run remains available.
   if(!pending&&sameDates(selected)&&['queued','running','succeeded'].includes(selected.state)){
    stop();renderStatus(selected,requestSerial);return Promise.resolve(true);
   }
   const request={first:scope.first,last:scope.last};draftRequest=request;writeButton();
   const task=(async()=>{
    await init();
    if(draftRequest!==request||!sameDates(request)||!visible()||!valid())return false;
    return submitExact();
   })();
   request.promise=task.finally(()=>{if(draftRequest===request)draftRequest=null;if(visible())writeButton();});
   return request.promise;
  };
  refresh.onclick=()=>{if(!visible())return;init();if(selected){stop();poll(selected.run_id,requestSerial);}};
  panel.ontoggle=()=>{
   if(panel.open){if(!draftRequest&&!capability)init();}
   else{stop();requestSerial++;listRevision++;capabilityRevision++;capability=null;capabilityPending=null;draftRequest=null;writeButton();}
  };
  writeButton();

  const scopedResult=(r,j)=>r&&r.run_id===j.run_id&&r.strategy_id===j.strategy_id&&r.snapshot_hash===j.snapshot_hash&&r.storage_format==='paged_v1'&&hash.test(r.report_sha256);
  const int=v=>Number.isSafeInteger(v)&&v>=0;
  async function exportExact(op,body,j,serial,name,verify){
   if(!current(serial,j.run_id))return;
   try{
    const principal=quantSession.account();if(!principal)throw Error('Session changed');
    const r=await fetch(prefix+op,{method:'POST',credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',
      headers:{'X-GB-Principal':principal,'Content-Type':'application/json'},body:JSON.stringify(body)});
    const raw=await r.text(),v=JSON.parse(raw);
    if(!current(serial,j.run_id)||quantSession.account()!==principal)return;
    if(!r.ok||!verify(v)||new TextEncoder().encode(raw).byteLength>5*1024*1024)throw Error('Exact export unavailable');
    saveBacktestBytes(raw,name);
   }catch(e){if(current(serial,j.run_id))status.textContent='Export unavailable. No partial file downloaded.';}
  }
  async function openSummary(j,serial){
   try{
    const b={run_id:j.run_id},r=await apiCall('summary',b);if(!current(serial,j.run_id))return;
    if(!scopedResult(r,j)||r.paging_available!==true||!r.summary||r.summary.backtest_performed!==true||
       r.summary.execution_eligible!==false||r.summary.live_orders_enabled!==false||!r.summary.result||
       Object.hasOwn(r.summary.result,'trades')||!hash.test(r.summary_sha256)||!int(r.report_bytes)||r.report_bytes>16*1024*1024||
       !int(r.summary_bytes)||r.summary_bytes>4000000||!int(r.trade_count)||!int(r.trade_page_count)||!int(r.chart_count))
      throw Error('Invalid retained long summary');
    const result=r.summary.result,d=r.summary.dataset,summary=r.summary,a=result.stats?.all||{};
    if(!d?.scope||d.scope.first!==j.first||d.scope.last!==j.last||d.scope.instrument!==j.instrument)
      throw Error('Retained date window mismatch');
    resultHost.replaceChildren(node('h4','Completed historical Backtest'),node('p','Run '+j.run_id),node('p',j.first+' → '+j.last+' · '+r.trade_count+' retained trades'),
     node('p','Net ₹'+String(a.net??'Unavailable')+' · Win % '+String(a.win??'Unavailable')+' · Drawdown ₹'+String(a.dd??'Unavailable')),
     node('p','Reviewed open sessions '+String(d.reviewed_open_dates?.length??'Unavailable')+' · Stored archive, no broker fills'));
    button(resultHost,'Download exact summary JSON',()=>exportExact('summary',b,j,serial,'gb-long-summary-'+j.run_id+'.json',
      v=>scopedResult(v,j)&&v.report_sha256===r.report_sha256&&v.summary_sha256===r.summary_sha256));
    for(const [key,label] of [['monthly','Monthly P&L'],['yearly','Yearly P&L']]){
     const rows=result[key];
     if(Array.isArray(rows)&&rows.length<=calendarDays(j.first,j.last)&&rows.every(x=>x&&typeof x.k==='string'&&int(x.n))&&rows.reduce((n,x)=>n+x.n,0)===r.trade_count)
      savedBacktestTable(resultHost,label,['Period','Trades','Net ₹'],rows.map(x=>[x.k,x.n,x.net??'Unavailable']));
    }
    const pageHost=node('div',''),pager=node('div',''),chartHost=node('div','');resultHost.append(pageHost,pager,chartHost);
    let pageSerial=0,chartSerial=0;
    const chartRequest=async(index,leg)=>{
     const seq=++chartSerial;chartHost.replaceChildren(node('p','Reading exact stored chart…'));
     try{
      const body={run_id:j.run_id,trade_index:index,leg_index:leg},chart=await apiCall('chart',body);
      if(!current(serial,j.run_id)||seq!==chartSerial)return;
      if(!Array.isArray(chart.spot)||!Array.isArray(chart.prem))throw Error('Stored chart unavailable');
      chartHost.replaceChildren(node('h4','Trade '+(index+1)+' · Leg '+(leg+1)+' retained chart'));
      for(const [name,scope,bars] of [['Spot','spot',chart.spot],['Premium','prem',chart.prem]]){
       const plot=node('div',''),cursor=node('p','');chartHost.append(node('h5',name),plot,cursor);
       if(typeof renderResearchCloseChart==='function')renderResearchCloseChart(bars.map(v=>({t:v.t,day:new Date(v.t*1000).toISOString().slice(11,16),open:v.o,high:v.h,low:v.l,close:v.c})),
         plot,cursor,'intraday',null,{scope,marks:chart.marks?.[scope],spot_reference_evidence:chart.marks?.spot_reference_evidence});
      }
      button(chartHost,'Download exact chart JSON',()=>exportExact('chart',body,j,serial,'gb-long-chart-'+j.run_id+'-'+index+'-'+leg+'.json',
        v=>Array.isArray(v.spot)&&Array.isArray(v.prem)&&JSON.stringify(v)===JSON.stringify(chart)));
     }catch(e){if(current(serial,j.run_id)&&seq===chartSerial)chartHost.replaceChildren(node('p','Stored chart unavailable. No current data substituted.'));}
    };
    const pageRequest=async ordinal=>{
     const seq=++pageSerial;++chartSerial;pageHost.replaceChildren(node('p','Reading retained trade page…'));pager.replaceChildren();chartHost.replaceChildren();
     try{
      const body={run_id:j.run_id,page_ordinal:ordinal},p=await apiCall('trade-page',body);
      if(!current(serial,j.run_id)||seq!==pageSerial)return;
      if(!scopedResult(p,j)||p.report_sha256!==r.report_sha256||p.trade_count!==r.trade_count||p.trade_page_count!==r.trade_page_count||
         !p.page||p.page.ordinal!==ordinal||!int(p.page.first_trade)||!hash.test(p.page.raw_sha256)||!hash.test(p.page.compressed_sha256)||
         !int(p.page.raw_bytes)||p.page.raw_bytes>4*1024*1024||!Array.isArray(p.trades)||!p.trades.length||p.page.trade_count!==p.trades.length||
         p.page.first_trade+p.trades.length>r.trade_count)throw Error('Retained trade page mismatch');
      pageHost.replaceChildren();
      for(const [i,t] of p.trades.entries()){
       const index=p.page.first_trade+i;pageHost.append(savedTradeDetail(t,index,retainedBacktestSources(summary)));
       const n=t.basket&&Array.isArray(t.legs)?t.legs.length:1;
       for(let leg=0;leg<n;leg++)button(pageHost,'Trade '+(index+1)+' · Leg '+(leg+1)+' · Chart',()=>chartRequest(index,leg));
      }
      pager.append(node('span','Page '+(ordinal+1)+' / '+r.trade_page_count+' · Trades '+(p.page.first_trade+1)+'–'+(p.page.first_trade+p.trades.length)));
      const prev=button(pager,'Previous page',()=>pageRequest(ordinal-1));prev.disabled=ordinal===0;
      const next=button(pager,'Next page',()=>pageRequest(ordinal+1));next.disabled=ordinal+1>=r.trade_page_count;
      button(pager,'Download exact trade page JSON',()=>exportExact('trade-page',body,j,serial,'gb-long-trades-'+j.run_id+'-'+ordinal+'.json',
        v=>scopedResult(v,j)&&v.report_sha256===r.report_sha256&&v.page?.raw_sha256===p.page.raw_sha256));
     }catch(e){if(current(serial,j.run_id)&&seq===pageSerial)pageHost.replaceChildren(node('p','Retained trade page unavailable.'));}
    };
    if(r.trade_page_count)pageRequest(0);else pageHost.append(node('p','No simulated trades in this exact range.'));
   }catch(e){if(current(serial,j.run_id))resultHost.replaceChildren(node('p','Retained Backtest summary unavailable.'));}
  }
  return panel;
 };
}
"""

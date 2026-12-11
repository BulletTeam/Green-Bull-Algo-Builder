"""Read-only broker snapshot within Quant Lab Portfolio."""
HTML = """<div id="qbpSourceSwitch" role="group" aria-label="Portfolio data source">
<button id="qbpBrokerTab" class="btn" type="button" aria-controls="quantBrokerPortfolio" aria-pressed="true">Broker holdings</button>
<button id="qbpManualTab" class="btn" type="button" aria-controls="quantManualPortfolio" aria-pressed="false">Manual &amp; Watchlist</button></div>
<section id="quantBrokerPortfolio" class="qbp" aria-labelledby="qbpTitle">
<div class="qbp-head"><div><span class="qbp-kicker">CAPITAL / BROKER SNAPSHOT</span>
<h3 id="qbpTitle">Broker Holdings</h3></div>
<button id="qbpFetch" type="button" class="btn p" disabled>Refresh broker data</button></div>
<label id="qbpChoice" hidden>Broker account <select id="qbpAccounts" aria-label="Broker account"></select></label>
<p id="qbpStatus" role="status">Checking saved broker accounts…</p><p class="qbp-mode">Account snapshots · read-only. No positions are copied into manual holdings.</p>
<div id="qbpOutput"></div>
</section>"""

STYLE = """
#qbpSourceSwitch{display:flex;gap:.45rem;flex-wrap:wrap;margin:.6rem 0 .3rem}
#qbpSourceSwitch .btn{min-height:44px;margin:0;border-radius:7px;flex:0 1 auto}
#qbpSourceSwitch .btn[aria-pressed=true]{background:#18382e;border-color:#3b9670;color:#bbf4d5}
:is(#quantBrokerPortfolio,#quantManualPortfolio)[hidden]{display:none!important}
#quantBrokerPortfolio .qbp-mode{font-size:.78rem;color:#aab9bf;margin:.35rem 0 .7rem}
.qbp-account{border-top:1px solid #33464e;margin-block:.75rem 0;padding-top:.55rem}
.qbp-account h4{margin:.15rem 0;font-size:1rem}
#quantBrokerPortfolio{padding:1rem;margin:.65rem 0 1rem;border:1px solid #2a383d;border-radius:12px;background:#10171b;min-width:0;color:#edf3f6}
#quantBrokerPortfolio [hidden]{display:none!important}
#quantBrokerPortfolio .qbp-head{display:flex;align-items:center;justify-content:space-between;gap:.7rem;flex-wrap:wrap;margin-bottom:.65rem}
#quantBrokerPortfolio .qbp-kicker{color:#8acdaf;font-size:.68rem;letter-spacing:.1em;font-weight:750}
#quantBrokerPortfolio h3{margin:.16rem 0;font-size:1.16rem}
#quantBrokerPortfolio :is(button,select){min-height:44px}
#quantBrokerPortfolio label{display:grid;gap:.33rem}
#quantBrokerPortfolio select{width:min(100%,21rem);min-width:0;font-size:1rem}
#qbpStatus,#qbpOutput p{margin:.4rem 0;color:#aab9bf;font-size:.87rem;line-height:1.44}
#qbpOutput details{margin-top:.4rem;padding:.65rem;border:1px solid #304147;border-radius:8px}
#qbpOutput summary{cursor:pointer;line-height:1.5}
#qbpOutput .qbp-table-wrap{overflow:auto;max-width:100%;margin-top:.45rem}
#qbpOutput table{border-collapse:collapse;width:100%;font-size:.83rem;text-align:left}
#qbpOutput :is(td,th){padding:.42rem;border-bottom:1px solid #304147;max-width:18rem;overflow-wrap:anywhere}
"""

SCRIPT = r"""
const quantBrokerPortfolio=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t);
 const choice=$('qbpChoice'),select=$('qbpAccounts'),fetchButton=$('qbpFetch'),status=$('qbpStatus'),out=$('qbpOutput');
 const prices={symbol:'Symbol',tradingsymbol:'Symbol',trading_symbol:'Symbol',segment:'Segment',exchange:'Exchange',
  product:'Product',quantity:'Quantity',qty:'Quantity',available_quantity:'Available quantity',net_quantity:'Net quantity',
  average_price:'Avg. price',avg_price:'Avg. price',market_value:'Market value',ltp:'LTP',pnl:'P&L',realised_pnl:'Realised P&L',
  unrealised_pnl:'Unrealised P&L',status:'Status',side:'Side',price:'Price',filled_quantity:'Filled quantity',
  filled_price:'Fill price',available_margin:'Available margin',used_margin:'Used margin',available_cash:'Available cash',Net:'Net funds',MarginUsed:'Margin used',CollateralValue:'Collateral value',
  cash:'Cash',margin:'Margin',margin_used:'Margin used',total_margin:'Total margin',net:'Net'};
 const FIELDS={
  holdings:['symbol','tradingsymbol','trading_symbol','exchange','segment','quantity','qty','available_quantity','average_price','avg_price','ltp','market_value','pnl'],
  positions:['symbol','tradingsymbol','trading_symbol','exchange','segment','product','quantity','qty','net_quantity','average_price','avg_price','ltp','pnl','realised_pnl','unrealised_pnl'],
  orders:['symbol','tradingsymbol','trading_symbol','exchange','segment','side','quantity','qty','filled_quantity','price','status'],
  trades:['symbol','tradingsymbol','trading_symbol','exchange','segment','side','quantity','qty','filled_quantity','price','filled_price'],
  limits:['available_margin','used_margin','available_cash','cash','margin','margin_used','total_margin','net','Net','MarginUsed','CollateralValue'],
 };
 const books={holdings:'Holdings',positions:'Positions',orders:'Orders',trades:'Trades',limits:'Funds / limits',margin:'Funds / margin',
  positions_cash:'Cash positions',positions_fno:'F&O positions',orders_cash:'Cash orders',orders_fno:'F&O orders',
  trades_cash:'Cash trades',trades_fno:'F&O trades'};
 const states={reported:'Reported',partial:'Partial',unavailable:'Unavailable',not_applicable:'Not applicable'};
 const providers={kotak:'Kotak Neo',upstox:'Upstox',dhan:'Dhan',groww:'Groww'};
 const reasons={rate_limited:'The broker is limiting reads. Wait briefly and try again.',
  kotak_session_required:'Kotak session is unavailable. Verify the read-only connection in Profile, then try again.',
  broker_vault_unavailable:'Broker vault unavailable.', credentials_missing:'No verified configuration is saved.',
  account_identity_unverified:'The provider did not verify this account. Data may be partial.',
  observation_time_unavailable:'No verified observation time is available.',adapter_unavailable:'No adapter for this provider.'};
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 let owner=null,controller=null,accounts=new Map(),view='broker',canRead=false,surface=null,retry=null;
 let selected='',cached=null,lastAttempt=0;
 const broker=$('quantBrokerPortfolio'),manual=$('quantManualPortfolio'),
       brokerTab=$('qbpBrokerTab'),manualTab=$('qbpManualTab');
 const freshness=75000,minGap=35000,analyticsStatus=$('quantPfaBrokerStatus');
 function showStatus(value){status.textContent=value;if(surface==='pfa')analyticsStatus.textContent=value;}
 function displayView(next){
  view=next;broker.hidden=next!=='broker';manual.hidden=next!=='manual';
  brokerTab.setAttribute('aria-pressed',String(next==='broker'));
  manualTab.setAttribute('aria-pressed',String(next==='manual'));
 }
 const isVisible=()=>surface!==null&&!document.hidden&&!$('t-'+surface).hidden;
 const canRender=()=>surface==='pfa'||view==='broker';
 const active=(principal,req)=>owner===principal&&controller===req&&!req.signal.aborted&&isVisible();
 const display=v=>typeof v==='number'&&Number.isFinite(v)?String(v):
  typeof v==='string'&&v.length>0&&v.length<=96&&!/[\x00-\x1F\x7F]/.test(v)?v:null;
 function stop(){controller?.abort();controller=null;clearTimeout(retry);retry=null;accounts.clear();canRead=false;select.replaceChildren();choice.hidden=true;fetchButton.disabled=true;out.replaceChildren();status.textContent='Checking saved broker accounts…';}
 function targetIds(){return select.value&&surface!=='pfa'?[select.value]:[...accounts.keys()].slice(0,6);}
 function renderBook(name,title,book){
  const details=node('details','');const kind=Object.hasOwn(states,book?.state)?book.state:'unavailable';
  const count=Number.isSafeInteger(book?.count)&&book.count>=0&&(kind==='reported'||kind==='partial')?' · '+book.count+' observed':'';
  details.append(node('summary',title+' · '+states[kind]+count));
  details.open=name==='holdings';
  if(kind==='unavailable'||kind==='not_applicable'){details.append(node('p',states[kind]+'.'));return details;}
  const fields=FIELDS[name==='margin'?'limits':name.split('_')[0]];
  const rows=Array.isArray(book.data)?book.data.slice(0,200):book.data&&typeof book.data==='object'?[book.data]:[];
  const columns=fields.filter(k=>rows.some(r=>r&&typeof r==='object'&&Object.hasOwn(r,k)&&display(r[k])!==null));
  if(!columns.length){
   details.append(node('p',kind==='reported'&&Array.isArray(book.data)&&book.data.length===0?'No rows reported.':'No usable fields in this report.'));
   return details;
  }
  const table=node('table',''),head=node('thead',''),hr=node('tr',''),body=node('tbody',''),wrap=node('div','');
  for(const k of columns){const th=node('th',prices[k]);th.scope='col';hr.append(th);}
  head.append(hr);
  for(const row of rows){
   const tr=node('tr','');
   for(const k of columns)tr.append(node('td',row&&Object.hasOwn(row,k)?display(row[k])??'—':'—'));
   body.append(tr);
  }
  table.append(head,body);wrap.className='qbp-table-wrap';wrap.append(table);details.append(wrap);
  return details;
 }
 function renderReport(report,ids){
  const entries=report?.accounts;
  if(report?.source!=='selected_broker_observations'||report.atomic_snapshot!==false||
   report.execution_eligible!==false||report.live_orders_enabled!==false||
   !Array.isArray(entries)||entries.length!==ids.length||entries.some((x,i)=>
    !x||x.account_id!==ids[i]||x.provider!==accounts.get(ids[i])?.provider||
    x.execution_eligible!==false||x.live_orders_enabled!==false||!Object.hasOwn(states,x.state)))
   throw Error('invalid_broker_report');
  out.replaceChildren();
  const renderable=entries.filter(x=>x.account_identity_verified===true&&x.state!=='unavailable');
  status.textContent=report.complete===true&&renderable.length===entries.length?'Broker snapshot received.':
   renderable.length?'Partial snapshot. Unavailable values are not counted as zero.':
   'No verified broker holdings received. See account status below.';
  if(surface==='pfa')analyticsStatus.textContent=renderable.length?renderable.length+' verified broker account snapshots.':'No verified broker holdings received.';
  for(const entry of entries){
   const account=accounts.get(entry.account_id),verified=entry.account_identity_verified===true;
   const at=typeof entry.observed_at==='string'&&entry.observed_at.length<=40&&Number.isFinite(Date.parse(entry.observed_at))?entry.observed_at:null;
   const body=node('article','');body.className='qbp-account';
   body.append(node('h4',account.label),node('p',(verified?'Identity verified':'Identity unverified')+(at?' · '+at:'')));
   if(verified&&entry.state!=='unavailable')quantBrokerAnalytics.observe(owner,account,entry);
   else quantBrokerAnalytics.forget(owner,entry.account_id);
   if(entry.state==='unavailable')body.append(node('p',Object.hasOwn(reasons,entry.reason)?reasons[entry.reason]:'This broker did not return a usable report.'));
   else if(!verified)body.append(node('p','Broker values withheld until the account identity is verified.'));
   else if(entry.reports&&typeof entry.reports==='object')for(const [name,title] of Object.entries(books)){
    if(Object.hasOwn(entry.reports,name))body.append(renderBook(name,title,entry.reports[name]));
   }
   out.append(body);
  }
 }
 function renderCache(){
  const ids=targetIds();
  if(!cached||Date.now()-cached.at>=freshness||!ids.length||ids.some(id=>!cached.ids.includes(id)))return false;
  try{
   const parts=ids.map(id=>cached.report.accounts.find(a=>a.account_id===id));
   renderReport({...cached.report,accounts:parts,complete:parts.every(a=>a?.complete===true)},ids);
   return true;
  }catch(_){cached=null;return false;}
 }
 async function fetchReports(force=false,allowRetry=true){
  const ids=targetIds();
  if(!canRead||!owner||!ids.length||ids.some(id=>!accounts.has(id))||controller||!canRender()||!isVisible())return;
  if(!force&&renderCache())return;
  if(Date.now()-lastAttempt<minGap){
   if(!renderCache()){
    showStatus('A broker read was just requested. Waiting for the next allowed read…');
    if(allowRetry&&retry===null)retry=setTimeout(()=>{retry=null;void fetchReports(false,false);},
     Math.max(50,minGap-(Date.now()-lastAttempt)+50));
   }
   return;
  }
  const principal=owner,r=new AbortController();controller=r;lastAttempt=Date.now();
  fetchButton.disabled=true;
  showStatus('Reading holdings and other reports from your connected brokers…');
  try{
   const report=await quantSession.request('/api/workspace/brokers/portfolio',{account_ids:ids},r.signal);
   if(!active(principal,r)||targetIds().join()!==ids.join()||!canRender())return;
   renderReport(report,ids);
   if(report.accounts.some(x=>x.account_identity_verified===true&&x.state!=='unavailable'))cached={at:Date.now(),ids,report};
   else{
    cached=null;
    if(allowRetry&&report.accounts.every(x=>x.reason==='rate_limited')){
     showStatus('Broker requested a short pause. Retrying once…');
     retry=setTimeout(()=>{retry=null;void fetchReports(false,false);},minGap+50);
    }
   }
  }catch(_){
   if(active(principal,r)){out.replaceChildren();for(const id of ids)quantBrokerAnalytics.forget(owner,id);showStatus('Broker reports unavailable. No balances were inferred.');}
  }finally{
   if(controller===r){controller=null;fetchButton.disabled=!canRead||!targetIds().length;}
  }
 }
 async function inventory(){
  stop();if(!owner||!isVisible())return;
  const principal=owner,r=new AbortController();controller=r;
  try{
   const list=await quantSession.request('/api/workspace/brokers',undefined,r.signal);
   if(!active(principal,r))return;
   if(!Array.isArray(list?.items)||list.items.length>100)throw Error('broker_inventory');
   for(const a of list.items){
    if(!a||!uuid.test(a.id??'')||!Object.hasOwn(providers,a.provider)||a.configured!==true||a.live_orders_enabled!==false||accounts.has(a.id))continue;
    const last=typeof a.account==='string'?a.account.slice(-4):'';
    const label=providers[a.provider]+(/^[A-Za-z0-9]{4}$/.test(last)?' · •••• '+last:'');
    accounts.set(a.id,{provider:a.provider,label});
    const opt=node('option',label);opt.value=a.id;select.append(opt);
   }
   if(accounts.size>1&&accounts.size<=6){
    const all=node('option','All connected brokers');all.value='';select.prepend(all);
   }
   if(accounts.has(selected)||accounts.size>1&&accounts.size<=6)select.value=selected;
   else selected=select.value;
   choice.hidden=accounts.size===0;
   canRead=accounts.size>0&&list.vault_available===true;
   fetchButton.disabled=!canRead;
   if(!accounts.size){
    displayView('manual');cached=null;
   }
   status.textContent=list.vault_available!==true?'Broker vault unavailable.':accounts.size?
    'The latest account snapshot opens here automatically.':'No broker account configured. Connect your account in Profile.';
   if(surface==='pfa')analyticsStatus.textContent=status.textContent;
   for(const id of cached?.ids??[])if(!accounts.has(id))quantBrokerAnalytics.forget(owner,id);
  }catch(_){if(active(principal,r))showStatus('Saved broker accounts are unavailable.');}
  finally{if(controller===r)controller=null;}
  if(owner!==principal)return;
  if(!r.signal.aborted&&canRender()&&canRead)void fetchReports();
 }
 select.onchange=()=>{
  controller?.abort();controller=null;selected=select.value;out.replaceChildren();
  fetchButton.disabled=!canRead||!targetIds().length;
  if(!renderCache()){
   status.textContent='Switching broker account…';
   void fetchReports();
  }
 };
 fetchButton.onclick=()=>void fetchReports(true);
 $('quantPfaBrokerRefresh').onclick=()=>{if(!canRead&&!controller)void inventory();else void fetchReports(true);};
 brokerTab.onclick=()=>{displayView('broker');if(!canRead){if(!controller)void inventory();}
  else if(!renderCache())void fetchReports();};
 manualTab.onclick=()=>{displayView('manual');controller?.abort();controller=null;
  clearTimeout(retry);retry=null;out.replaceChildren();};
 document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
 return {
  bind(uid){if(uid!==owner||!uid){stop();owner=uid;selected='';cached=null;lastAttempt=0;displayView('broker');}},
  show(page){surface=page==='pf'||page==='pfa'?page:null;if(surface)void inventory();else stop();}
 };
})();
"""

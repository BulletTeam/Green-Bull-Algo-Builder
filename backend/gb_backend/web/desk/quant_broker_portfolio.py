"""Read-only broker snapshot within Quant Lab Portfolio."""
HTML = """<section id="quantBrokerPortfolio" class="qbp" aria-labelledby="qbpTitle">
<div class="qbp-head"><div><span class="qbp-kicker">CAPITAL / BROKER SNAPSHOT</span>
<h3 id="qbpTitle">Broker Portfolio</h3></div>
<button id="qbpFetch" type="button" class="btn p" disabled>Fetch broker reports</button></div>
<label id="qbpChoice" hidden>Broker account <select id="qbpAccounts" aria-label="Broker account"></select></label>
<p id="qbpStatus" role="status">Checking saved broker accounts…</p>
<div id="qbpOutput"></div>
</section>"""

STYLE = """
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
 let owner=null,controller=null,accounts=new Map();
 const active=(principal,req)=>owner===principal&&controller===req&&!req.signal.aborted&&!document.hidden&&!$('t-pf').hidden;
 const display=v=>typeof v==='number'&&Number.isFinite(v)?String(v):
  typeof v==='string'&&v.length>0&&v.length<=96&&!/[\x00-\x1F\x7F]/.test(v)?v:null;
 function stop(){controller?.abort();controller=null;accounts.clear();select.replaceChildren();choice.hidden=true;fetchButton.disabled=true;out.replaceChildren();status.textContent='Checking saved broker accounts…';}
 function renderBook(name,title,book){
  const details=node('details','');const kind=Object.hasOwn(states,book?.state)?book.state:'unavailable';
  const count=Number.isSafeInteger(book?.count)&&book.count>=0&&(kind==='reported'||kind==='partial')?' · '+book.count+' observed':'';
  details.append(node('summary',title+' · '+states[kind]+count));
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
 async function inventory(){
  stop();if(!owner||$('t-pf').hidden)return;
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
   choice.hidden=accounts.size===0;
   fetchButton.disabled=!accounts.size||list.vault_available!==true;
   status.textContent=list.vault_available!==true?'Broker vault unavailable.':accounts.size?
    'Select an account to fetch read-only holdings, positions, orders and funds.':'No broker account configured. Connect your account in Profile.';
  }catch(_){if(active(principal,r))status.textContent='Saved broker accounts are unavailable.';}
  finally{if(controller===r)controller=null;}
 }
 select.onchange=()=>{
  controller?.abort();controller=null;out.replaceChildren();
  fetchButton.disabled=!accounts.has(select.value);status.textContent='Press Fetch broker reports to view this account.';
 };
 fetchButton.onclick=async()=>{
  const id=select.value,account=accounts.get(id);
  if(fetchButton.disabled||!owner||!account||controller)return;
  const principal=owner,r=new AbortController();controller=r;
  fetchButton.disabled=true;out.replaceChildren();status.textContent='Fetching read-only broker reports…';
  try{
   const report=await quantSession.request('/api/workspace/brokers/portfolio',{account_ids:[id]},r.signal);
   if(!active(principal,r)||select.value!==id)return;
   const entry=report?.accounts?.[0];
   if(report?.source!=='selected_broker_observations'||report.atomic_snapshot!==false||
    report.execution_eligible!==false||report.live_orders_enabled!==false||!Array.isArray(report.accounts)||report.accounts.length!==1||
    entry?.account_id!==id||entry.provider!==account.provider||entry.execution_eligible!==false||entry.live_orders_enabled!==false||
    !Object.hasOwn(states,entry.state))throw Error('invalid_broker_report');
   const verified=entry.account_identity_verified===true;
   const at=typeof entry.observed_at==='string'&&entry.observed_at.length<=40&&Number.isFinite(Date.parse(entry.observed_at))?entry.observed_at:null;
   status.textContent=entry.state==='unavailable'?
    (Object.hasOwn(reasons,entry.reason)?reasons[entry.reason]:'Broker reports unavailable. No balances were inferred.'):
    (entry.state==='reported'&&report.complete===true&&verified?'Snapshot received.':'Partial snapshot. No balances were inferred.');
   const who=node('p',account.label+' · '+(verified?'Identity verified':'Identity unverified')+(at?' · '+at:''));
   out.append(who);
   if(!verified&&entry.state!=='unavailable')out.append(node('p','Broker values withheld until the account identity is verified.'));
   if(verified&&entry.reports&&typeof entry.reports==='object')for(const [name,title] of Object.entries(books)){
    if(Object.hasOwn(entry.reports,name))out.append(renderBook(name,title,entry.reports[name]));
   }
  }catch(_){if(active(principal,r))status.textContent='Broker reports unavailable. No balances were inferred.';}
  finally{if(controller===r){controller=null;if(owner===principal)fetchButton.disabled=!accounts.has(select.value);}}
 };
 document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
 return {bind(uid){if(uid!==owner||!uid){stop();owner=uid;}},show(page){if(page==='pf')void inventory();else stop();}};
})();
"""

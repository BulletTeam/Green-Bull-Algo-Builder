"""Read-only broker snapshot within Quant Lab Portfolio."""
HTML = """<header class="qbp-hero">
<div class="qbp-brand"><span class="qbp-kicker">GREEN BULL &nbsp;/&nbsp; CAPITAL</span>
<h2>Portfolio</h2><p>Custody, positions and broker balances</p></div>
<button id="qbpAnalysisLink" class="btn qbp-analysis" type="button">Portfolio Analytics <span aria-hidden="true">↗︎</span></button>
</header>
<div id="qbpSourceSwitch" role="group" aria-label="Portfolio data source">
<button id="qbpBrokerTab" class="btn" type="button" aria-controls="quantBrokerPortfolio" aria-pressed="true">Broker book</button>
<button id="qbpManualTab" class="btn" type="button" aria-controls="quantManualPortfolio" aria-pressed="false">Manual &amp; Watchlist</button></div>
<section id="quantBrokerPortfolio" class="qbp" aria-labelledby="qbpTitle">
<div class="qbp-head"><h3 id="qbpTitle">Account snapshots</h3>
<div class="qbp-actions"><label id="qbpChoice" hidden><span class="qbp-visually-hidden">Broker account</span>
<select id="qbpAccounts" aria-label="Broker account"></select></label>
<button id="qbpFetch" type="button" class="btn qbp-refresh" disabled><span aria-hidden="true">↻</span> Refresh broker data</button></div></div>
<div class="qbp-statusline"><span class="qbp-dot" aria-hidden="true"></span><p id="qbpStatus" role="status">Checking saved broker accounts…</p><span class="qbp-safe">READ ONLY</span></div>
<div id="qbpOutput"></div><button id="qbpConnectLink" class="btn" type="button" hidden>Open broker connections</button>
</section>"""

STYLE = """
#t-pf{--cap-bg:#0c1218;--cap-deep:#090f15;--cap-panel:#111a23;--cap-border:#263642;--cap-muted:#a4b5c4;--cap-ink:#edf4fa;--cap-green:#5de8b2;min-width:0;color:var(--cap-ink)}
#t-pf .qbp-hero{position:relative;isolation:isolate;display:flex;justify-content:space-between;align-items:center;gap:1rem;padding:.7rem 1rem;margin:.1rem 0 .46rem;background:linear-gradient(100deg,#121c24 10%,#0f2023);border:1px solid #30424a;border-radius:13px;overflow:hidden}
#t-pf .qbp-hero::after{position:absolute;z-index:-1;inset:auto 0 0 0;height:2px;content:"";background:linear-gradient(90deg,#54cf9f,#29474d 67%,transparent)}
#t-pf .qbp-hero h2{font-size:clamp(1.43rem,2.4vw,2rem);line-height:1.12;letter-spacing:-.035em;margin:.24rem 0}
#t-pf .qbp-hero p{color:#b9cbd6;margin:.4rem 0 0;font-size:.89rem}
#t-pf .qbp-kicker{color:#8ed7c3;font:650 .69rem/1.2 system-ui,sans-serif;letter-spacing:.14em}
#t-pf .qbp-analysis{background:#102324;border-color:#3f6760;color:#cbf2e5;min-height:44px;white-space:nowrap;margin:0}
#t-pf .qbp-analysis span{margin-left:.25rem;color:var(--cap-green)}
#t-pf #quantPortfolioNotice:empty{display:none}
#qbpSourceSwitch{display:flex;gap:.35rem;flex-wrap:wrap;margin:.35rem 0 .48rem}
#t-pf #qbpSourceSwitch .btn{min-height:44px;margin:0;border-radius:7px;background:#101a21;border-color:var(--cap-border);color:var(--cap-muted)}
#t-pf #qbpSourceSwitch .btn[aria-pressed=true]{background:#14362e;border-color:#399374;color:#c8f8e6}
:is(#quantBrokerPortfolio,#quantManualPortfolio)[hidden],#quantBrokerPortfolio [hidden]{display:none!important}
#quantBrokerPortfolio{min-width:0;color:var(--cap-ink)}
#quantBrokerPortfolio :is(button,select){min-height:44px}
#quantBrokerPortfolio .qbp-head{display:flex;align-items:center;justify-content:space-between;gap:.8rem;flex-wrap:wrap;margin:0 0 .4rem}
#quantBrokerPortfolio .qbp-head h3{margin:0;font-size:1.25rem;line-height:1.15}
#quantBrokerPortfolio .qbp-actions{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap}
#quantBrokerPortfolio .qbp-actions :is(select,.btn){margin:0;background:#142029;border:1px solid #364957;color:#e0edf4;max-width:100%;border-radius:8px}
#quantBrokerPortfolio .qbp-actions .btn span{color:var(--cap-green)}
#quantBrokerPortfolio .qbp-statusline{display:flex;align-items:center;gap:.55rem;margin:0 0 .5rem;padding:.32rem .62rem;border:1px solid var(--cap-border);border-radius:8px;background:var(--cap-deep);min-height:2.55rem}
#qbpStatus{color:#b3c4cf;font-size:.79rem;line-height:1.35;margin:0;flex:1}
#quantBrokerPortfolio .qbp-dot{width:6px;height:6px;border-radius:50%;background:#66ccb2;flex:none}
#quantBrokerPortfolio .qbp-safe{color:#9ab6c6;font:650 .62rem/1.3 system-ui;letter-spacing:.09em;white-space:nowrap}
#quantBrokerPortfolio .qbp-visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
#qbpOutput{display:grid;gap:.85rem;min-width:0}
#qbpOutput .qbp-account{min-width:0;background:var(--cap-bg);border:1px solid var(--cap-border);border-radius:11px;overflow:hidden}
#qbpOutput .qbp-account-head{display:flex;align-items:center;gap:.55rem;padding:.53rem .75rem;border-bottom:1px solid var(--cap-border);background:#14202a}
#qbpOutput .qbp-id-icon{display:grid;place-items:center;width:2.2rem;height:2.2rem;flex:none;border-radius:7px;border:1px solid #345260;background:#203640;color:#abdbc8;font:720 .8rem system-ui}
#qbpOutput .qbp-account-id{flex:1;min-width:0}
#qbpOutput h4{font-size:.99rem;line-height:1.22;margin:0;color:var(--cap-ink);overflow-wrap:anywhere}
#qbpOutput .qbp-account-head time{display:block;color:var(--cap-muted);font-size:.72rem;margin-top:.25rem}
#qbpOutput .qbp-badge{flex:none;padding:.22rem .43rem;border-radius:5px;border:1px solid #5b492f;background:#2a2119;color:#ffce85;white-space:nowrap;font-size:.69rem}
#qbpOutput .qbp-badge.good{border-color:#315a4d;background:#15312a;color:#98e5c5}
#qbpOutput .qbp-metrics{display:grid;grid-template-columns:1.35fr 1fr 1fr 1fr;background:var(--cap-border);gap:1px;border-bottom:1px solid var(--cap-border)}
#qbpOutput .qbp-metric{background:#111a23;padding:.64rem .75rem;min-width:0}
#qbpOutput .qbp-metric:first-child{background:linear-gradient(115deg,#142a2e,#14202a)}
#qbpOutput .qbp-metric span{display:block;color:#b0c1ce;font-size:.75rem}
#qbpOutput .qbp-metric strong{display:block;color:#f4f8fa;font-size:clamp(1.02rem,1.9vw,1.5rem);font-variant-numeric:tabular-nums;line-height:1.17;margin:.35rem 0 .27rem;overflow-wrap:anywhere}
#qbpOutput .qbp-metric:first-child strong{color:var(--cap-green)}
#qbpOutput .qbp-metric small{display:block;color:#9cabb7;font-size:.68rem;line-height:1.3}
#qbpOutput .qbp-books{display:flex;gap:.22rem;align-items:stretch;overflow-x:auto;padding:.4rem .65rem;border-bottom:1px solid var(--cap-border);scrollbar-width:thin}
#qbpOutput .qbp-books button{flex:none;background:transparent;border:1px solid transparent;border-radius:6px;color:#b7c7d3;padding:.34rem .66rem;font:600 .8rem system-ui;cursor:pointer}
#qbpOutput .qbp-books button[aria-pressed=true]{color:#c0f6de;border-color:#38594e;background:#1a322d}
#qbpOutput .qbp-report{min-width:0}
#qbpOutput .qbp-report-title{display:flex;justify-content:space-between;align-items:center;gap:.55rem;padding:.35rem .66rem;font-size:.83rem;color:#d6e8f3;background:#101922;font-weight:650}
#qbpOutput .qbp-report-title > span:nth-child(2){color:var(--cap-muted);font-size:.72rem;font-weight:500;text-align:right}
#qbpOutput .qbp-table-wrap{overflow:auto;max-width:100%}
#qbpOutput table{border-collapse:collapse;width:100%;font-size:.82rem;text-align:left;font-variant-numeric:tabular-nums}
#qbpOutput :is(td,th){padding:.32rem .62rem;border-bottom:1px solid #233240;white-space:nowrap;line-height:1.28}
#qbpOutput th{background:#0e171f;color:#a8bfce;font-size:.72rem;font-weight:650}
#qbpOutput :is(th,td).qbp-num{text-align:right}
#qbpOutput tbody tr:nth-child(even){background:#101a22}
#qbpOutput tbody tr:hover{background:#182b34}
#qbpOutput tbody tr:last-child td{border-bottom:0}
#qbpOutput .qbp-instrument{min-height:32px;background:none;border:0;padding:0;color:#aee8db;text-align:left;font:inherit;cursor:pointer;text-decoration:underline;text-underline-offset:.19em}
#qbpOutput td:first-child{color:#ebf8ff;font-weight:650}
#qbpOutput :is(.qbp-positive,.qbp-negative){font-weight:650}
#qbpOutput .qbp-positive{color:#6fe8ba}#qbpOutput .qbp-negative{color:#ff9099}
#qbpOutput .qbp-empty{margin:0;padding:.8rem 1rem;color:#aabac6;font-size:.82rem;line-height:1.45}
#qbpOutput .qbp-workgrid{display:grid;grid-template-columns:minmax(0,1fr) minmax(15rem,26%);min-width:0}
#qbpOutput .qbp-ledger,#qbpOutput .qbp-sidebar{min-width:0}
#qbpOutput .qbp-sidebar{border-left:1px solid var(--cap-border);background:#101a23}
#qbpOutput .qbp-side-box{border-bottom:1px solid var(--cap-border);padding:.64rem .74rem}
#qbpOutput .qbp-side-title{display:block;margin:0 0 .49rem;font-size:.76rem;color:#d2e7ee;font-weight:700}
#qbpOutput .qbp-side-rows{margin:0}
#qbpOutput .qbp-side-row{display:flex;justify-content:space-between;align-items:baseline;gap:.55rem;padding:.32rem 0;border-top:1px solid #283b48;color:#a6bac9;font-size:.73rem}
#qbpOutput .qbp-side-row dd{margin:0;flex:none;max-width:60%;color:#dfeef4;font-variant-numeric:tabular-nums;text-align:right}
#qbpOutput .qbp-side-row .good{color:#8adbbd}#qbpOutput .qbp-side-row .partial{color:#f1c27d}
#qbpOutput .qbp-side-note{display:block;color:#9eb2c0;font-size:.68rem;line-height:1.35}
#qbpOutput .qbp-searchline{display:flex;align-items:center;justify-content:space-between;gap:.6rem;justify-self:end;padding:0;min-width:0}
#qbpOutput .qbp-report-title:has(.qbp-searchline){display:grid;grid-template-columns:auto minmax(0,1fr) auto}
#qbpOutput .qbp-report-title:has(.qbp-searchline) > span:nth-child(2){text-align:left}
#qbpOutput .qbp-searchline input{min-width:0;width:12rem;max-width:100%;min-height:35px;font:inherit;font-size:.77rem;padding:.32rem .5rem;color:var(--cap-ink);background:#0b141b;border:1px solid #3a515e;border-radius:6px}
#qbpOutput .qbp-searchline output{font-size:.72rem;color:#a7b9c6;text-align:right;font-variant-numeric:tabular-nums}
#qbpOutput th button{border:0;background:none;color:inherit;padding:0;font:inherit;min-height:30px;cursor:pointer}
#qbpOutput th button:hover{color:#b5f2db}#qbpOutput th[aria-sort] button{color:#9de9ca}
#qbpOutput .qbp-table-wrap{max-height:28rem}
#qbpOutput th{position:sticky;top:0;z-index:1}
@media(max-width:1000px){#qbpOutput .qbp-workgrid{grid-template-columns:minmax(0,1fr) minmax(12rem,27%)}}
@media(max-width:680px), (max-width:1100px) and (hover:none){
 #qbpOutput .qbp-workgrid{display:block}
 #qbpOutput .qbp-sidebar{border-left:0;border-top:1px solid var(--cap-border);display:grid;grid-template-columns:1fr 1fr}
 #qbpOutput .qbp-side-box:last-child{border-left:1px solid var(--cap-border)}
 #qbpOutput .qbp-side-box{padding:.58rem .6rem}
 #qbpOutput .qbp-side-row{font-size:.68rem}
 #qbpOutput .qbp-searchline input{min-height:44px;width:100%}
 #qbpOutput .qbp-report-title:has(.qbp-searchline){grid-template-columns:auto minmax(0,1fr);gap:.35rem}
 #qbpOutput .qbp-report-title:has(.qbp-searchline) > span:nth-child(2),#qbpOutput .qbp-searchline output{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 #qbpOutput .qbp-searchline{width:100%}
 #qbpOutput .qbp-instrument{min-height:44px}
 #qbpOutput thead th:first-child{z-index:2}

 #t-pf .qbp-hero{padding:.72rem .68rem;gap:.4rem;align-items:center}
 #t-pf .qbp-hero h2{margin:.14rem 0}
 #t-pf #qbpSourceSwitch{margin:.45rem 0 .55rem}
 #quantBrokerPortfolio .qbp-head h3{font-size:.95rem}
 #quantBrokerPortfolio .qbp-statusline{margin-bottom:.5rem}
 #t-pf .qbp-hero p{display:none}
 #t-pf .qbp-analysis{font-size:.72rem;padding-inline:.4rem;white-space:nowrap;font-size:.67rem}
 #quantBrokerPortfolio .qbp-head{display:block}
 #quantBrokerPortfolio .qbp-head h3{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 #quantBrokerPortfolio .qbp-actions{display:grid;grid-template-columns:minmax(0,1fr) auto}
 #quantBrokerPortfolio .qbp-actions label select{width:100%}
 #quantBrokerPortfolio .qbp-actions .btn{padding-inline:.45rem;font-size:.75rem}
 #qbpOutput .qbp-account-head{padding:.63rem .65rem}
 #qbpOutput .qbp-metrics{grid-template-columns:1fr 1fr}
 #qbpOutput .qbp-metric{padding:.42rem .59rem}
 #qbpOutput .qbp-metric small{line-height:1.22}
 #qbpOutput .qbp-books{padding:.3rem .36rem}
 #qbpOutput .qbp-report-title{padding:.63rem .65rem}
 #qbpOutput :is(td,th){padding:.58rem .6rem}
 #qbpOutput :is(td,th):first-child{position:sticky;left:0;background:#14212b;box-shadow:1px 0 #253b49}
}
"""

SCRIPT = r"""
const quantBrokerPortfolio=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t);
 const choice=$('qbpChoice'),connect=$('qbpConnectLink'),select=$('qbpAccounts'),fetchButton=$('qbpFetch'),status=$('qbpStatus'),out=$('qbpOutput');
 const prices={symbol:'Symbol',tradingsymbol:'Symbol',trading_symbol:'Symbol',segment:'Segment',exchange:'Exchange',
  product:'Product',quantity:'Quantity',qty:'Quantity',available_quantity:'Available quantity',net_quantity:'Net quantity',day_buy_quantity:'Day buys',day_sell_quantity:'Day sells',payin_amount:'Pay-in',
  average_price:'Avg. price',avg_price:'Avg. price',market_value:'Market value',ltp:'LTP',pnl:'P&L',realised_pnl:'Realised P&L',
  unrealised_pnl:'Unrealised P&L',status:'Status',side:'Side',price:'Price',filled_quantity:'Filled quantity',
  filled_price:'Fill price',available_margin:'Available margin',used_margin:'Used margin',available_cash:'Available cash',Net:'Net funds',MarginUsed:'Margin used',CollateralValue:'Collateral value',
  cash:'Cash',margin:'Margin',margin_used:'Margin used',total_margin:'Total margin',net:'Net'};
 const FIELDS={
  holdings:['symbol','tradingsymbol','trading_symbol','quantity','qty','market_value','average_price','avg_price','ltp','pnl','segment','exchange','available_quantity'],
  positions:['symbol','tradingsymbol','trading_symbol','exchange','segment','product','quantity','qty','net_quantity','average_price','avg_price','ltp','pnl','realised_pnl','unrealised_pnl','day_buy_quantity','day_sell_quantity'],
  orders:['symbol','tradingsymbol','trading_symbol','exchange','segment','side','quantity','qty','filled_quantity','price','status'],
  trades:['symbol','tradingsymbol','trading_symbol','exchange','segment','side','quantity','qty','filled_quantity','price','filled_price'],
  limits:['available_margin','used_margin','available_cash','cash','margin','margin_used','total_margin','net','Net','MarginUsed','CollateralValue','payin_amount'],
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
  observation_time_unavailable:'No verified observation time is available.',no_saved_snapshot:'No verified report is saved. Choose Refresh broker data.',adapter_unavailable:'No adapter for this provider.'};
 const currency=new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'});
 const quantity=new Intl.NumberFormat('en-IN',{maximumFractionDigits:8});
 const datefmt=new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'});
 const shortProvider={kotak:'KN',upstox:'UP',dhan:'DH',groww:'GW'};
 const panels={holdings:'Holdings',positions:'Positions',orders:'Orders',trades:'Trades',funds:'Funds'};
 const textFields=new Set(['symbol','tradingsymbol','trading_symbol','exchange','segment','product','status','side']);
 const quantityFields=new Set(['quantity','qty','available_quantity','net_quantity','filled_quantity','day_buy_quantity','day_sell_quantity']);
 const cashFields=new Set(['pnl','realised_pnl','unrealised_pnl','market_value','average_price','avg_price','ltp','price','filled_price','Net','MarginUsed','CollateralValue','available_cash','available_margin','used_margin','cash','margin','margin_used','total_margin','net','payin_amount']);
 function amount(value){
  if(typeof value!=='number'&&(typeof value!=='string'||!/^[-+]?\d{1,16}(?:\.\d{1,8})?$/.test(value)))return null;
  const n=Number(value);
  return Number.isFinite(n)&&Math.abs(n)<=Number.MAX_SAFE_INTEGER?n:null;
 }
 const bookCount=book=>book?.state==='reported'&&book.complete===true&&Array.isArray(book.data)&&
  book.count===book.data.length&&book.data.length<=200?book.count:null;
 function element(tag,label='',className=''){const n=node(tag,label);if(className)n.className=className;return n;}
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 let owner=null,controller=null,accounts=new Map(),view='broker',canRead=false,surface=null,inventoryLoaded=false,rendered=null;
 let selected='',cached=null,lastAttempt=0;const bookView=new Map();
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
 function stop(){controller?.abort();controller=null;inventoryLoaded=false;rendered=null;accounts.clear();canRead=false;connect.hidden=true;select.replaceChildren();choice.hidden=true;fetchButton.disabled=true;out.replaceChildren();status.textContent='Checking saved broker accounts…';}
 function targetIds(){return select.value&&surface!=='pfa'?[select.value]:[...accounts.keys()].slice(0,6);}
 function computeColumns(fields,rows){
  return fields.filter(k=>rows.some(r=>r&&typeof r==='object'&&Object.hasOwn(r,k)&&
   (textFields.has(k)?display(r[k])!==null:amount(r[k])!==null)));
 }
 function holdingsInstrument(row,key,visible){
  if(!['symbol','tradingsymbol','trading_symbol'].includes(key)||!visible)return null;
  const market=String(row.exchange??row.segment??'').toUpperCase(),
   exchange=market==='NSE'||market==='NSE_CM'?'NSE':market==='BSE'||market==='BSE_CM'?'BSE':null,
   item={exchange,symbol:visible};
  if(!quantValidInstrument(item))return null;
  const button=element('button',visible,'qbp-instrument');button.type='button';
  button.onclick=()=>{if(owner&&surface==='pf'&&view==='broker'&&isVisible())void openQuantInstrument(item);};
  return button;
 }
 function brokerTable(rows,columns,title,holdings=false,controls=null){
  const table=node('table',''),head=node('thead',''),hr=node('tr',''),body=node('tbody',''),wrap=element('div','','qbp-table-wrap');
  const panel=element('div'),filter=element('input'),label=element('output'),tools=element('div','','qbp-searchline'),headers=new Map();
  const identifiers=['symbol','tradingsymbol','trading_symbol','exchange','segment'];
  const searchable=holdings&&columns.some(key=>identifiers.includes(key));
  let orderKey=null,orderDir=1;
  table.setAttribute('aria-label',title);wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label',title+' table');
  for(const k of columns){
   const th=element('th','',textFields.has(k)?'':'qbp-num');th.scope='col';headers.set(k,th);
   if(holdings){
    const sort=node('button',prices[k]);sort.type='button';sort.setAttribute('aria-label','Sort by '+prices[k]);
    sort.onclick=()=>{orderDir=orderKey===k?-orderDir:(textFields.has(k)?1:-1);orderKey=k;paint();};
    th.append(sort);
   }else th.textContent=prices[k];
   hr.append(th);
  }
  head.append(hr);table.append(head,body);wrap.append(table);
  if(searchable){
   filter.type='search';filter.placeholder='Find symbol or market';filter.maxLength=64;
   filter.setAttribute('aria-label','Find holdings');filter.oninput=()=>paint();tools.append(filter,label);(controls??panel).append(tools);
  }
  panel.append(wrap);
  function paint(){
   const needle=filter.value.trim().toUpperCase();
   const filtered=needle?rows.filter(r=>r&&identifiers.some(key=>(display(r[key])??'').toUpperCase().includes(needle))):rows;
   const normalized=(r,k)=>textFields.has(k)?display(r?.[k]):amount(r?.[k]);
   const view=orderKey?[...filtered].sort((a,b)=>{
    const x=normalized(a,orderKey),y=normalized(b,orderKey);
    if(x===null||y===null)return x===null?(y===null?0:1):-1;
    return orderDir*(typeof x==='string'?x.localeCompare(y,'en-IN'):x-y);
   }):filtered;
   for(const [key,th] of headers){
    if(key===orderKey)th.setAttribute('aria-sort',orderDir===1?'ascending':'descending');else th.removeAttribute('aria-sort');
    if(holdings)th.firstElementChild.textContent=prices[key]+(key===orderKey?(orderDir===1?' ↑':' ↓'):'');
   }
   label.textContent=filtered.length+' of '+rows.length+' rows';
   body.replaceChildren();
   if(!view.length){const tr=node('tr',''),none=node('td','No holdings match the filter.');none.colSpan=columns.length;tr.append(none);body.append(tr);}
   for(const row of view){
    const tr=node('tr','');
    for(const k of columns){
     const value=row&&Object.hasOwn(row,k)?row[k]:null,n=amount(value),signed=['pnl','realised_pnl','unrealised_pnl'].includes(k);
     const text=textFields.has(k)?display(value):
      n===null?null:cashFields.has(k)?(signed&&n>0?'+':'')+currency.format(n):quantityFields.has(k)?quantity.format(n):null;
     const td=element('td',text??'—',textFields.has(k)?'':'qbp-num');
     const instrument=holdings?holdingsInstrument(row,k,text):null;
     if(instrument)td.replaceChildren(instrument);
     if(signed&&n)td.classList.add(n>0?'qbp-positive':'qbp-negative');tr.append(td);
    }
    body.append(tr);
   }
  }
  paint();return panel;
 }
 function panelNames(name){
  return Object.keys(books).filter(k=>name==='funds'?k==='limits'||k==='margin':k===name||k.startsWith(name+'_'));
 }
 function sideSection(title){
  const section=element('section','','qbp-side-box'),rows=element('dl','','qbp-side-rows');
  section.append(element('h5',title,'qbp-side-title'),rows);return {section,rows};
 }
 function sideRow(rows,name,value,tone=''){
  const row=element('div','','qbp-side-row');row.append(node('dt',name),element('dd',value,tone));rows.append(row);
 }
 function evidenceRail(reports,entry){
  const rail=element('aside','','qbp-sidebar');rail.setAttribute('aria-label','Account report coverage and balances');
  const coverage=sideSection('Snapshot coverage'),balances=sideSection('Reported balances');
  for(const [name,title] of Object.entries(panels)){
   const parts=panelNames(name).filter(k=>Object.hasOwn(reports,k)).map(k=>reports[k]);
   const relevant=parts.filter(b=>b?.state!=='not_applicable');
   const good=relevant.length>0&&relevant.every(b=>b?.state==='reported'&&b.complete===true);
   const partial=relevant.some(b=>b?.state==='reported'||b?.state==='partial')&&!good;
   const counts=relevant.map(bookCount);
   const count=good&&counts.every(n=>n!==null)?counts.reduce((x,y)=>x+y,0):null;
   sideRow(coverage.rows,title,good?(count===null?'Reported':quantity.format(count)+' reported'):
    partial?'Partial':parts.length&&!relevant.length?'N/A':'Unavailable',good?'good':partial?'partial':'');
  }
  const limits=reports.limits?.state==='reported'&&reports.limits.complete===true?reports.limits.data:null;
  const funding=entry.provider==='kotak'&&limits?[['MarginUsed','Margin used'],['CollateralValue','Collateral']].filter(([key])=>amount(limits[key])!==null):[];
  for(const [key,title] of funding)sideRow(balances.rows,title,currency.format(amount(limits[key])));
  balances.section.append(element('p',funding.length?'Broker balances from this snapshot. Not added to holdings.':
   'No comparable balances reported. See Funds for source-specific fields.','qbp-side-note'));
  rail.append(coverage.section,balances.section);return rail;
 }
 function renderBook(name,title,book){
  const box=element('section','','qbp-report'),kind=Object.hasOwn(states,book?.state)?book.state:'unavailable';
  const count=Number.isSafeInteger(book?.count)&&book.count>=0&&(kind==='reported'||kind==='partial')?' · '+book.count+' observed':'';
  const head=element('div','','qbp-report-title');
  head.append(node('span',title+' · '+states[kind]),node('span',count?count.slice(3):''));box.append(head);
  if(kind==='unavailable'||kind==='not_applicable'){
   box.append(element('p',kind==='unavailable'?'This report was not returned by the broker.':'This report does not apply to this account.','qbp-empty'));return box;
  }
  const fields=FIELDS[name==='margin'?'limits':name.split('_')[0]];
  const rows=Array.isArray(book.data)?book.data.slice(0,200):book.data&&typeof book.data==='object'?[book.data]:[];
  const columns=computeColumns(fields,rows);
  if(columns.length)box.append(brokerTable(rows,columns,title,name==='holdings',head));
  else box.append(element('p',kind==='reported'&&Array.isArray(book.data)&&book.data.length===0?'No rows reported.':'No usable fields in this report.','qbp-empty'));
  return box;
 }
 function metric(label,value,description){
  const box=element('div','','qbp-metric');box.append(node('span',label),node('strong',value),node('small',description));return box;
 }
 function accountView(account,entry){
  const verified=entry.account_identity_verified===true, body=element('article','','qbp-account'),
   header=element('header','','qbp-account-head'),id=element('div','','qbp-account-id');
  id.append(node('h4',account.label));
  const at=typeof entry.observed_at==='string'&&entry.observed_at.length<=40?new Date(entry.observed_at):null;
  if(verified&&at&&Number.isFinite(at.getTime())){
   const time=node('time',datefmt.format(at)+' IST');time.dateTime=at.toISOString();id.append(time);
  }else if(verified)id.append(element('small','Snapshot time unavailable','qbp-empty'));
  const ready=verified&&entry.state!=='unavailable', good=ready&&entry.complete===true;
  header.append(element('div',shortProvider[entry.provider],'qbp-id-icon'),id,
   element('span',good?'Verified':ready?'Partial':'Unavailable','qbp-badge'+(good?' good':'')));body.append(header);
  if(!ready){
   body.append(element('p',entry.state==='unavailable'?(Object.hasOwn(reasons,entry.reason)?reasons[entry.reason]:'This broker did not return a usable report.'):
    'Broker values withheld until the account identity is verified.','qbp-empty'));return body;
  }
  const reports=entry.reports??{}, marks=quantBrokerAnalytics.project(account,entry), holdings=bookCount(reports.holdings),
   positions=bookCount(reports.positions), funds=entry.provider==='kotak'&&reports.limits?.state==='reported'&&reports.limits.complete===true?amount(reports.limits.data?.Net):null;
  const grid=element('div','','qbp-metrics');
  grid.append(metric('Holdings value',marks?.state==='available'?currency.format(marks.total):holdings===0?currency.format(0):'—',
   holdings===0?'Broker reported no holdings':marks?.state==='available'?'Broker marks · excludes cash & positions':'Complete broker marks unavailable'),
   metric('Holdings',holdings===null?'—':quantity.format(holdings),'Reported instruments'),
   metric('Positions',positions===null?'—':quantity.format(positions),'Reported position rows'),
   metric('Net funds',funds===null?'—':currency.format(funds),funds===null?'Comparable net funds unavailable':'As reported by broker'));
  body.append(grid);
  const nav=element('div','','qbp-books'),results=element('div');
  nav.setAttribute('role','group');nav.setAttribute('aria-label',account.label+' reports');
  const selectedBook=bookView.get(entry.account_id)??'holdings';
  function update(name){
   bookView.set(entry.account_id,name);
   for(const btn of nav.children)btn.setAttribute('aria-pressed',String(btn.dataset.book===name));
   results.replaceChildren();
   const keys=panelNames(name);
   for(const key of keys)if(Object.hasOwn(reports,key))results.append(renderBook(key,books[key],reports[key]));
   if(!results.hasChildNodes())results.append(renderBook(name,panels[name],null));
  }
  for(const [key,label] of Object.entries(panels)){
   const button=node('button',label);button.type='button';button.dataset.book=key;button.onclick=()=>update(key);nav.append(button);
  }
  const work=element('div','','qbp-workgrid'),ledger=element('div','','qbp-ledger');
  ledger.append(nav,results);work.append(ledger,evidenceRail(reports,entry));body.append(work);
  update(selectedBook);return body;
 }
 function validateReport(report,ids){
  const entries=report?.accounts;
  if(report?.source!=='selected_broker_observations'||report.atomic_snapshot!==false||
   report.execution_eligible!==false||report.live_orders_enabled!==false||
   !Array.isArray(entries)||entries.length!==ids.length||entries.some((x,i)=>
    !x||x.account_id!==ids[i]||x.provider!==accounts.get(ids[i])?.provider||
    x.execution_eligible!==false||x.live_orders_enabled!==false||!Object.hasOwn(states,x.state)))
   throw Error('invalid_broker_report');
  return entries;
 }
 function renderReport(report,ids){
  const entries=validateReport(report,ids);
  const renderable=entries.filter(x=>x.account_identity_verified===true&&x.state!=='unavailable');
  status.textContent=report.complete===true&&renderable.length===entries.length?'Broker snapshot received.':
   renderable.length?'Partial snapshot. Unavailable values are not counted as zero.':
   'No verified broker holdings received. See account status below.';
  connect.hidden=renderable.length>0;
  if(surface==='pfa')analyticsStatus.textContent=renderable.length?renderable.length+' verified broker account snapshots.':'No verified broker holdings received.';
  const cards=[];
  for(const entry of entries){
   const account=accounts.get(entry.account_id);
   if(entry.account_identity_verified===true&&entry.state!=='unavailable')quantBrokerAnalytics.observe(owner,account,entry);
   else quantBrokerAnalytics.forget(owner,entry.account_id);
   if(surface==='pf')cards.push(accountView(account,entry));
  }
  if(surface==='pf')out.replaceChildren(...cards);
 }
 function renderCache(){
  const ids=targetIds(),age=Date.now()-(cached?.at??0),key=ids.join();
  if(!cached||!ids.length||ids.some(id=>!cached.ids.includes(id)))return false;
  try{
   if(surface!=='pf'||rendered?.receipt!==cached||rendered.key!==key||!out.hasChildNodes()){
    const parts=ids.map(id=>cached.report.accounts.find(a=>a.account_id===id));
    renderReport({...cached.report,accounts:parts,complete:parts.every(a=>a?.complete===true)},ids);
    if(surface==='pf')rendered={receipt:cached,key};
   }
   if(cached.saved||age>=freshness)showStatus('Last saved broker snapshot · not live. Refresh to check for changes.');
   return true;
  }catch(_){cached=null;rendered=null;return false;}
 }
 function rememberSuccess(report,ids){
  const good=x=>x?.account_identity_verified===true&&x.state!=='unavailable';
  const merged=new Map((cached?.report.accounts??[]).filter(x=>accounts.has(x.account_id)).map(x=>[x.account_id,x]));
  for(const entry of report.accounts){
   const old=merged.get(entry.account_id);
   if(!old||good(entry)&&(!good(old)||!Number.isFinite(Date.parse(old.observed_at))||
      Date.parse(entry.observed_at)>=Date.parse(old.observed_at)))merged.set(entry.account_id,entry);
  }
  const keys=[...merged.keys()],entries=[...merged.values()];
  if(!entries.some(good))return false;
  cached={at:Date.now(),ids:keys,saved:entries.some(x=>!ids.includes(x.account_id)||!report.accounts.includes(x)),
   report:{...report,accounts:entries,complete:entries.every(x=>x.complete===true)}};
  return true;
 }
 async function fetchReports(force=false){
  const ids=targetIds();
  if(!force||!canRead||!owner||!ids.length||ids.some(id=>!accounts.has(id))||controller||!canRender()||!isVisible())return;
  if(Date.now()-lastAttempt<minGap){
   if(!out.hasChildNodes()||surface==='pfa')renderCache();
   showStatus('Broker read cooldown. Refresh manually after a short wait.');
   return;
  }
  const principal=owner,r=new AbortController();controller=r;lastAttempt=Date.now();
  fetchButton.disabled=true;
  const visibleSnapshot=renderCache(true);
  showStatus(visibleSnapshot?'Showing the last saved snapshot while the broker refreshes…':'Reading holdings and other reports from your connected brokers…');
  try{
   const report=await quantSession.request('/api/workspace/brokers/portfolio',{account_ids:ids},r.signal);
   if(!active(principal,r)||!canRender())return;
   const sameSelection=targetIds().join()===ids.join();
   const limited=report?.source==='selected_broker_observations'&&report.execution_eligible===false&&report.live_orders_enabled===false&&
    report.atomic_snapshot===false&&Array.isArray(report.accounts)&&report.accounts.length===ids.length&&
    report.accounts.every((x,i)=>x?.account_id===ids[i]&&x.provider===accounts.get(ids[i])?.provider&&
     x.execution_eligible===false&&x.live_orders_enabled===false&&x.state==='unavailable'&&x.reason==='rate_limited');
   if(limited&&renderCache(true)){
    showStatus('Broker is limiting reads. Showing the last verified snapshot.');return;
   }
   validateReport(report,ids);
   const accepted=rememberSuccess(report,ids);
   if(surface==='pfa'&&report.accounts.some(x=>x.account_identity_verified===true&&x.state!=='unavailable'))
    void quantPortfolioAnalytics.refreshBrokerSpeed();
   if(!sameSelection){
    if(!accepted||!renderCache(true))showStatus('No verified report is saved for this selection.');
    return;
   }
   if(accepted&&renderCache(true)){
    if(limited)showStatus('Broker is limiting reads. Showing the last saved snapshot.');
    else if(!report.accounts.some(x=>x.account_identity_verified===true&&x.state!=='unavailable'))
     showStatus('Broker report unavailable. Showing the last saved snapshot.');
    return;
   }
   renderReport(report,ids);cached=null;rendered=null;
   if(limited){connect.hidden=true;showStatus('Broker is limiting reads. Refresh manually after a short wait.');}
  }catch(_){
   if(active(principal,r)){
    if(renderCache(true))showStatus('Broker read unavailable. Showing the last verified snapshot, not live balances.');
    else{out.replaceChildren();rendered=null;for(const id of ids)quantBrokerAnalytics.forget(owner,id);showStatus('Broker reports unavailable. No balances were inferred.');}
   }
  }finally{
   if(controller===r){controller=null;fetchButton.disabled=!canRead||!targetIds().length;}
  }
 }
 async function inventory(){
  stop();if(!owner||!isVisible())return;
  const principal=owner,r=new AbortController();controller=r;
  try{
   const warm=quantWarm.take('portfolio');
   let list=warm;
   if(!list){
    try{list=await quantSession.request('/api/workspace/quant-lab/portfolio-preview',undefined,r.signal);}
    catch(_){
     if(!active(principal,r))return;
     list=await quantSession.request('/api/workspace/brokers',undefined,r.signal);
    }
   }
   if(!active(principal,r))return;
   if(!Array.isArray(list?.items)||list.items.length>100)throw Error('broker_inventory');
   inventoryLoaded=true;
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
   if(!accounts.size)cached=null;
   connect.hidden=canRead;
   status.textContent=list.vault_available!==true?'Broker vault unavailable.':accounts.size?
    'The latest account snapshot opens here automatically.':'No broker account configured. Connect your account in Profile.';
   if(surface==='pfa')analyticsStatus.textContent=status.textContent;
   for(const id of cached?.ids??[])if(!accounts.has(id))quantBrokerAnalytics.forget(owner,id);
   if(!cached&&Array.isArray(list.saved_reports)){
    const prior=new Map(list.saved_reports.filter(x=>x&&accounts.has(x.account_id)&&
     x.provider===accounts.get(x.account_id).provider&&x.account_identity_verified===true&&x.live_orders_enabled===false&&
     x.execution_eligible===false&&['reported','partial'].includes(x.state)&&Number.isFinite(Date.parse(x.observed_at))).map(x=>[x.account_id,x]));
    const ids=[...accounts.keys()].slice(0,6);
    if(ids.some(id=>prior.has(id))){
     const saved=ids.map(id=>prior.get(id)??{account_id:id,provider:accounts.get(id).provider,state:'unavailable',
       reason:'no_saved_snapshot',execution_eligible:false,live_orders_enabled:false});
     cached={at:Date.now(),ids,saved:true,report:{source:'selected_broker_observations',atomic_snapshot:false,
       execution_eligible:false,live_orders_enabled:false,accounts:saved,complete:saved.every(x=>x.complete===true)}};
    }
   }
   if(!renderCache(true)&&accounts.size&&canRead)showStatus('No verified report is saved. Choose Refresh broker data.');

  }catch(_){if(active(principal,r)){connect.hidden=false;showStatus('Saved broker accounts are unavailable.');}}
  finally{if(controller===r)controller=null;}
  if(owner!==principal)return;

 }
 select.onchange=()=>{
  selected=select.value;out.replaceChildren();
  fetchButton.disabled=!!controller||!canRead||!targetIds().length;
  if(!renderCache(true)){
   status.textContent=controller?'A requested broker refresh is still running.':'No verified report is saved for this account. Choose Refresh broker data.';
  }
 };
 connect.onclick=()=>showQuantPage('profile');
 $('qbpAnalysisLink').onclick=()=>showQuantPage('pfa');
 fetchButton.onclick=()=>void fetchReports(true);
 $('quantPfaBrokerRefresh').onclick=()=>{if(!canRead&&!controller)void inventory();else void fetchReports(true);};
 brokerTab.onclick=()=>{if(view==='broker')return;displayView('broker');if(!canRead){if(!controller)void inventory();}
  else if(!renderCache(true))showStatus('No verified report is saved. Choose Refresh broker data.');};
 manualTab.onclick=()=>{if(view==='manual')return;displayView('manual');controller?.abort();controller=null;void quantPortfolio.loadManual();};
 return {
  manualOpen:()=>view==='manual',
  bind(uid){if(uid!==owner||!uid){stop();owner=uid;selected='';cached=null;lastAttempt=0;bookView.clear();displayView('broker');}},
  invalidate(){const prior=cached;stop();cached=null;for(const id of prior?.ids??[])quantBrokerAnalytics.forget(owner,id);},
  show(page){
   const next=page==='pf'||page==='pfa'?page:null;if(next===surface)return;
   controller?.abort();controller=null;
   surface=next;
   if(!surface||!canRender())return;
   fetchButton.disabled=!canRead||!targetIds().length;
   if(!inventoryLoaded)void inventory();
   else if(!renderCache(true)&&canRead)showStatus('No verified report is saved. Choose Refresh broker data.');
  },
  pause(){
   const unfinished=!!controller;controller?.abort();controller=null;
   fetchButton.disabled=!canRead||!targetIds().length;return unfinished;
  },
  resume(unfinished){
   if(!owner||!isVisible()||!canRender())return;
   if(surface==='pfa'||cached&&(cached.saved||Date.now()-cached.at>=freshness))renderCache(true);
   if(!unfinished)return; // a screenshot is not a refresh request
   if(cached&&surface==='pf'&&out.hasChildNodes()){
    showStatus('Showing the last verified snapshot. Refresh to check for changes.');return;
   }
   if(!canRead)void inventory();
   else fetchButton.disabled=!targetIds().length;
   if(canRead)showStatus('Broker read interrupted. Refresh when ready.');
  }
 };
})();
"""

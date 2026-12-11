"""Per-account current allocation analytics from already authorized broker reads."""

STYLE = """
#quantBrokerAnalytics{margin:.75rem 0 1rem;border-top:1px solid #304147;padding:.7rem 0}
#quantBrokerAnalytics :is(h3,h4,p){margin:.32rem 0}
#quantBrokerAnalytics article{padding:.55rem 0;border-bottom:1px solid #304147}
#quantBrokerAnalytics .qba-chart{list-style:none;margin:.6rem 0;padding:0}
#quantBrokerAnalytics .qba-chart li{display:grid;grid-template-columns:minmax(4rem,1fr) minmax(3rem,3fr) max-content;align-items:center;gap:.55rem;padding:.2rem 0;font-variant-numeric:tabular-nums}
#quantBrokerAnalytics .qba-chart li span:first-child{overflow-wrap:anywhere}
#quantBrokerAnalytics meter{width:100%;accent-color:#00d084}
"""

SCRIPT = r"""
const quantBrokerAnalytics=(()=>{
 const providers={kotak:'Kotak Neo',upstox:'Upstox',dhan:'Dhan',groww:'Groww'};
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const strictSymbol=/^[a-z0-9][a-z0-9&._ -]{0,63}$/i;
 const timestamp=/^\d{4}-\d{2}-\d{2}T\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/;
 const funds=new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'});
 const current=new Map();
 let principal=null,page=null,host=null;
 const element=(tag,label='')=>{const el=document.createElement(tag);el.textContent=label;return el;};
 function amount(value){
  if(typeof value!=='number'&&(typeof value!=='string'||!/^\d{1,16}(?:\.\d{1,8})?$/.test(value)))return null;
  const n=Number(value);
  return Number.isFinite(n)&&n>=0&&n<=Number.MAX_SAFE_INTEGER?n:null;
 }
 function project(account,entry){
  const id=entry?.account_id;
  if(!uuid.test(id??'')||account?.provider!==entry.provider||!Object.hasOwn(providers,entry.provider)
    ||entry.source!==entry.provider+'_account_observation'||entry.account_identity_verified!==true
    ||entry.execution_eligible!==false||entry.live_orders_enabled!==false
    ||!['reported','partial'].includes(entry.state)||!timestamp.test(entry.observed_at??'')
    ||!Number.isFinite(Date.parse(entry.observed_at)))return null;
  const label=typeof account.label==='string'&&/^[A-Za-z ]{3,30}(?: · •••• [A-Za-z0-9]{4})?$/.test(account.label)?
    account.label:providers[entry.provider];
  const result={label,at:entry.observed_at,state:'unavailable',rows:[]};
  const book=entry.reports?.holdings;
  if(book?.state!=='reported'||book.complete!==true||!Array.isArray(book.data)||book.count!==book.data.length||book.data.length>200)return result;
  if(!book.data.length)return {...result,state:'empty'};
  // Kotak explicitly maps mktValue from the holdings response. Other active
  // adapters here do not attach comparable broker marks to this receipt.
  if(entry.provider!=='kotak')return result;
  const seen=new Set();let total=0;
  for(const row of book.data){
   const symbol=row?.symbol,segment=row?.segment,mark=amount(row?.market_value);
   if(typeof symbol!=='string'||!strictSymbol.test(symbol)||typeof segment!=='string'||
      !/^[a-zA-Z0-9_-]{1,32}$/.test(segment)||mark===null)return result;
   const key=segment.toUpperCase()+':'+symbol.toUpperCase();
   if(seen.has(key))return result;
   seen.add(key);total+=mark;
   result.rows.push({symbol,segment,mark});
  }
  if(!Number.isSafeInteger(Math.round(total*100))||total<=0)return {...result,rows:[]};
  return {...result,total,state:'available',rows:result.rows.sort((a,b)=>b.mark-a.mark)};
 }
 function paint(){
  if(page!=='pfa')return;
  const root=document.getElementById('t-pfa');
  if(!root)return;
  if(!host?.isConnected){
   host=element('section');host.id='quantBrokerAnalytics';host.setAttribute('aria-label','Broker holdings analytics');
   const form=document.getElementById('quantPfaForm');
   if(!form)return;
   form.before(host);
  }
  host.replaceChildren(element('h3','Current broker holdings allocation'),
   element('p','Each account is separate. Snapshot only: not live prices, account equity, actual historical performance or P&L.'));
  if(!current.size)host.append(element('p','No verified broker holdings to chart yet. Reports are read automatically; use Refresh broker snapshots to retry.'));
  for(const view of current.values()){
   const article=element('article'),at=element('time',view.at);
   at.dateTime=view.at;article.append(element('h4',view.label),at);
   if(view.state!=='available'){
    article.append(element('p',view.state==='empty'?'No holdings reported.':'Allocation unavailable: complete broker-marked holdings required.'));
    host.append(article);continue;
   }
   article.append(element('p','Broker-marked holdings value: '+funds.format(view.total)+' · excludes cash and positions.'));
   const list=element('ol');list.className='qba-chart';
   for(const row of view.rows){
    const fraction=100*row.mark/view.total;
    const li=element('li'),meter=element('meter'),label=row.symbol+' · '+row.segment;
    meter.min=0;meter.max=100;meter.value=fraction;meter.setAttribute('aria-label',label+' holdings weight');
    li.append(element('span',label),meter,element('span',fraction.toFixed(2)+'%'));
    list.append(li);
   }
   article.append(list);host.append(article);
  }
 }
 function clear(){current.clear();host?.replaceChildren();}
 // Quant Lab keeps this projection behind its session curtain on pause.
 // bind(null) clears it if the session cannot be matched.
 return {
  project,
  bind(owner){if(!owner||principal!==owner){principal=owner;clear();paint();}},
  show(value){page=value;if(page!=='pfa'){host?.remove();host=null;}else paint();},
  forget(owner,id){if(owner===principal&&current.delete(id))paint();},
  observe(owner,account,entry){
   if(!owner||owner!==principal||document.hidden)return false;
   const id=entry?.account_id,view=project(account,entry);
   if(!view){if(current.delete(id))paint();return false;}
   const prior=current.get(id);
   if(prior&&Date.parse(prior.at)>Date.parse(view.at))return false;
   current.delete(id);current.set(id,view);
   if(current.size>6)current.delete(current.keys().next().value);
   paint();return true;
  },
 };
})();
"""

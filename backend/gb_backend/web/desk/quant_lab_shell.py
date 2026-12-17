"""Original Termux shell for the explicitly gated HTTPS browser test.

Keep the existing brand and styles, and substitute a same-origin boot script.
The test entry point never mounts the legacy Termux HTTP backend or weakens
canonical signed-in workspace authorization.
"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import base64
import json

from .backtest_details import BACKTEST_DETAIL_CSS
from ..desk_chart_view import CHART_CSS, CHART_JS, RESEARCH_CLOSE_CHART_JS
from ..desk_gb_ai import AI_CSS, GB_POPUP_PREVIEW_HTML
from .chart_divergence import JS as DIVERGENCE_JS
from .quant_terminal_theme import CSS as QUANT_TERMINAL_CSS
from .quant_market_backdrop import CSS as QUANT_WALL_CSS, backdrop_html
from .client import NOTICE_LINE_JS, PORTFOLIO_JS, STRATEGY_LIBRARY_JS
from .markup import (
    DESK_AUTH_HTML, GB_POPUP_SETTINGS_FIELDS, PORTFOLIO_HEADER, PORTFOLIO_MANUAL, STRATEGY_LIBRARY_HTML,
)
from .routes import BUILDER_CHAT_HTML, BUILDER_CONTENT, BUILDER_CSS, builder_javascript
from .research import (
    ANALYSIS_JS, CSS as RESEARCH_CSS, DETAIL_HTML, INSTRUMENT_ANALYSIS_HTML,
    SCAN_HTML, SCAN_JS, WORKSPACE_HTML,
)

_ROOT = Path(__file__).resolve().parents[4] / "builder" / "ui"

# Only the established local helper code; no legacy init, catalog or workers.
_HOME_LIBRARIES = ("00_core.js", "01_icons.js", "52_mkt_common.js")
HOME_JS = r"""
const GB_HOME_INDEX_NAMES=Object.freeze({N50:'NIFTY 50',BN:'BANK NIFTY',SEN:'SENSEX',FIN:'FIN NIFTY'});
function validQuantObservation(last){
 return last&&typeof last.close==='string'&&/^\d{1,12}(?:\.\d{1,12})?$/.test(last.close)&&
  Number.isFinite(Number(last.close))&&Number(last.close)>0&&typeof last.at==='string'&&
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00\+05:30$/.test(last.at)&&Number.isFinite(Date.parse(last.at));
}
function quantSpotRows(spot){
 if(!Array.isArray(spot)||spot.length!==4)throw new Error('Invalid index receipt count.');
 const rows=new Map();
 for(const x of spot){
  if(!x||!Object.hasOwn(GB_HOME_INDEX_NAMES,x.instrument)||rows.has(x.instrument)||
     x.source!=='upstox_spot'||x.live!==false||x.coverage_verified!==false||
     !['stored','unavailable'].includes(x.state))throw new Error('Invalid Quant Lab observation source');
  const last=x.last_observation;
  if(x.state==='stored'){
   if(!validQuantObservation(last))throw new Error('Invalid Quant Lab observation');
  }else if(last!==null)throw new Error('Unavailable market input cannot carry a price');
  rows.set(x.instrument,last);
 }
 return rows;
}
function quantHomeSnapshot(result){
 const user=result?.session, watch=result?.home?.watchlist;
 if(result?.product!=='Green Bull The Quant Analysis Lab'||result.execution_eligible!==false||
    !user||typeof user.uid!=='string'||!user.uid||typeof user.username!=='string'||
    !['owner','trader','researcher','team_lead'].includes(user.role)||result.home?.market_session!=='unverified')
   throw new Error('Invalid Quant Lab startup evidence');
 const rows=quantSpotRows(result.spot);
 if(!watch||!['available','unavailable'].includes(watch.state)||!Array.isArray(watch.items)||
    watch.items.length>8||(watch.state==='unavailable'&&watch.items.length))throw new Error('Invalid watchlist snapshot');
 for(const i of watch.items){
  if(!i||!['NSE','BSE'].includes(i.exchange)||typeof i.symbol!=='string'||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(i.symbol))
   throw new Error('Invalid watchlist instrument');
 }
 return {uid:user.uid,username:user.username,role:user.role,rows,watch};
}
function quantHomeMarketReceipt(r,id){
 if(!r||r.live!==false||r.execution_eligible!==false||r.snapshot_atomic!==false)throw Error('Unexpected market evidence scope');
 const snapshots=quantSpotRows(r.spot), last=snapshots.get(id);
 const trace=r.spot.find(x=>x.instrument===id)?.recent_observations;
 if(!Array.isArray(trace)||trace.length>24||(!last&&trace.length)||
    (last&&(trace.at(-1)?.at!==last.at||trace.at(-1)?.close!==last.close))||
    trace.some((x,i)=>!validQuantObservation(x)||(i&&trace[i-1].at>=x.at)))throw Error('Invalid stored observation sequence');
 const kept=[];
 if(last){
  let next=Date.parse(last.at)+60000;
  for(const x of [...trace].reverse()){
   const at=Date.parse(x.at);
   if(x.at.slice(0,10)!==last.at.slice(0,10)||next-at!==60000)break;
   next=at;kept.unshift(x);
  }
 }
 const b=r.breadth, iso=/^\d{4}-\d{2}-\d{2}$/;
 if(!b||!['calendar_unavailable','catalog_unavailable','scope_exceeds_limit','no_matching_closes','observed_sample'].includes(b.state))
  throw Error('Unexpected breadth receipt');
 if(['no_matching_closes','observed_sample'].includes(b.state)){
  const count=[b.catalog_count,b.matched,b.missing,b.advancing,b.declining,b.unchanged];
  if(!iso.test(b.prior??'')||!iso.test(b.day??'')||b.prior>=b.day||
     !count.every(x=>Number.isInteger(x)&&x>=0&&x<=5000)||!b.catalog_count||
     b.matched+b.missing!==b.catalog_count||b.advancing+b.declining+b.unchanged!==b.matched||
     (b.state==='observed_sample')!==(b.matched>0))throw Error('Invalid breadth arithmetic');
 }
 return {trace:kept,breadth:b};
}
function quantHomeClosePlot(trace){
 const values=trace.map(x=>Number(x.close)), lo=Math.min(...values), hi=Math.max(...values);
 const ns='http://www.w3.org/2000/svg', svg=document.createElementNS(ns,'svg');
 const make=(tag,props)=>{const el=document.createElementNS(ns,tag);
  for(const [key,value] of Object.entries(props))el.setAttribute(key,String(value));
  svg.append(el);return el;};
 svg.setAttribute('viewBox','0 0 720 260');svg.setAttribute('role','img');
 svg.setAttribute('aria-label','Contiguous observed index closing prices');
 for(const y of [18,78,138,198,242])make('line',{x1:8,x2:712,y1:y,y2:y,class:'quant-home-gridline'});
 const points=values.map((v,i)=>[8+i*704/(values.length-1),hi===lo?130:242-(v-lo)*224/(hi-lo)].join(','));
 make('polyline',{points:points.join(' '),fill:'none',class:'quant-home-trace'});
 return h('div',{class:'quant-home-chart-wrap'},svg,
  h('small',{},'Observed low '+lo.toLocaleString('en-IN')+' · high '+hi.toLocaleString('en-IN')));
}
function renderQuantHome(root,snapshot,generation){
 const strip=h('div',{class:'quant-home-strip'}), picks=new Map();
 const chartStatus=h('p',{class:'muted',role:'status'},'Reading stored index observations…');
 const plot=h('div',{class:'quant-home-plot'});
 const breadth=h('div',{class:'list2'},h('p',{class:'muted'},'Reading reviewed closes…'));
 let selected='N50', receipt=null;
 function draw(){
  for(const [id,button] of picks)button.setAttribute('aria-pressed',String(id===selected));
  if(!receipt)return;
  const {trace,breadth:b}=quantHomeMarketReceipt(receipt,selected);
  plot.replaceChildren();
  if(trace.length>1){
   plot.append(quantHomeClosePlot(trace));
   chartStatus.textContent=GB_HOME_INDEX_NAMES[selected]+' · '+trace.length+
    ' contiguous stored one-minute closes · '+trace[0].at.slice(0,16).replace('T',' ')+' → '+
    trace.at(-1).at.slice(11,16)+' IST · Not live';
  }else chartStatus.textContent=GB_HOME_INDEX_NAMES[selected]+' · No chartable contiguous stored closes.';
  if(b.state==='observed_sample'){
   breadth.replaceChildren(h('p',{class:'muted'},b.prior+' → '+b.day+' IST · '+b.matched+' of '+b.catalog_count+
    ' matched NSE symbols; '+b.missing+' missing a close.'),
    ...[['Advancing',b.advancing],['Declining',b.declining],['Unchanged',b.unchanged]].map(([label,n])=>
      h('div',{class:'rowl'},h('span',{},label),h('b',{},String(n)))));
  }else breadth.replaceChildren(h('p',{class:'muted'},'No comparable reviewed equity-close sample is available.'));
 }
 for(const [id,name] of Object.entries(GB_HOME_INDEX_NAMES)){
  const x=snapshot.rows.get(id);
  const pick=h('button',{class:'quant-home-index',type:'button','aria-pressed':String(id===selected),
     on:{click:()=>{if(generation===gbHomeGeneration){selected=id;draw();}}}},
    h('small',{},name),h('b',{},x?Number(x.close).toLocaleString('en-IN',{maximumFractionDigits:4}):'—'),
    h('small',{},x?x.at.slice(0,16).replace('T',' ')+' IST':'Archive unavailable'));
  picks.set(id,pick);strip.append(pick);
 }
 const mine=panel('ওয়াচলিস্ট',
   snapshot.watch.state==='unavailable'?emptyBox('warn','ওয়াচলিস্ট পড়া যায়নি'):
   snapshot.watch.items.length?h('div',{class:'list2'},snapshot.watch.items.map(i=>h('div',{class:'rowl'},
       h('button',{class:'btn s',type:'button',on:{click:()=>{
        if(generation===gbHomeGeneration&&root.contains(plot))openQuantInstrument(i);
       }}},i.symbol),h('small',{},i.exchange)))):emptyBox('star','ওয়াচলিস্ট খালি'));
 const chart=h('section',{class:'card'},h('h3',{},'Stored index chart'),chartStatus,plot,h('button',{type:'button',class:'btn',
   on:{click:()=>{if(generation===gbHomeGeneration&&root.contains(plot))openQuantInstrument({exchange:'INDEX',symbol:selected});}}
   },'Open instrument'));
 root.replaceChildren(ptitle('Market Overview','সেভ করা বাজারের ডেটা · লাইভ কোট নয়'),strip,
  h('div',{class:'quant-home-grid'},chart,
   h('div',{class:'quant-home-side'},panel('NSE breadth · archived closes',breadth),mine)));
 gbHomeMarketRequest?.abort();
 const token=new AbortController();
 gbHomeMarketRequest=token;
 const active=()=>generation===gbHomeGeneration&&token===gbHomeMarketRequest&&root.contains(plot);
 fetch('/api/workspace/quant-lab/market-intelligence',
  {method:'GET',credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',
   signal:token.signal,headers:{'X-GB-Principal':snapshot.uid}})
 .then(async response=>{
  if(!active())return;
  if(response.status===401){clearQuantSession();return;}
  if(response.status===409){
   const conflict=await response.json();
   if(active()&&conflict?.error==='profile_session_changed')clearQuantSession('অ্যাকাউন্ট বদলেছে। আবার সাইন ইন করো।');
   throw Error('Market account changed');
  }
  if(!response.ok)throw Error('Market archive unavailable');
  const result=await response.json();
  if(!active())return;
  for(const id of Object.keys(GB_HOME_INDEX_NAMES))quantHomeMarketReceipt(result,id);
  receipt=result;draw();
 }).catch(()=>{if(active()){
  chartStatus.textContent='Stored index chart unavailable.';
  breadth.replaceChildren(h('p',{class:'muted'},'Reviewed breadth unavailable.'));
 }});
}
let gbHomeGeneration=0,quantHomeDirty=false,gbHomeMarketRequest=null;
async function bootQuantHome(expected=null){
 const root=$('#t-home'), price=$('#tick'), status=$('#dinfo');
 if(!root)return;
 const generation=++gbHomeGeneration;
 gbHomeMarketRequest?.abort();gbHomeMarketRequest=null;
 // Never render the previous account's page while a session is being checked.
 root.replaceChildren(ptitle('Dashboard','VPS-এর ডেটা যাচাই চলছে…'));
 if(price)price.replaceChildren();
 if(status)status.textContent='Checking session…';
 try{
  const response=await fetch('/api/workspace/quant-lab/startup',
   {method:'GET',credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error'});
  if(generation!==gbHomeGeneration)return;
  if(response.status===401){clearQuantSession();return;}
  if(!response.ok)throw new Error('Stored dashboard unavailable');
  const snapshot=quantHomeSnapshot(await response.json());
  if(generation!==gbHomeGeneration)return;
  if(expected!==null&&snapshot.uid!==expected){clearQuantSession('অ্যাকাউন্ট বদলেছে। আবার সাইন ইন করো।');return;}
  quantIndexSnapshot=snapshot.rows;renderQuantHome(root,snapshot,generation);quantHomeDirty=false;
  if(status)status.textContent=snapshot.username+' · VPS archive';
  return snapshot;
 }catch(_){
  if(generation!==gbHomeGeneration)return;
  root.replaceChildren(ptitle('Dashboard','VPS-এর সেভ করা ডেটা পাওয়া যায়নি।'));
  if(status)status.textContent='Stored inputs unavailable';
 }
}
"""


# One authenticated navigation registry for the native sidebar, drawer and shortcuts.
_QUANT_NAV_GROUPS = (
    ("Market", (
        ("home", "Home", "Dashboard", "home"),
        ("scan", "Scan", "Scanner", "scan"),
        ("mchart", "Chart", "Advanced Charts", "chart"),
        ("intel", "Market", "Market Intelligence", "globe"),
        ("fund", "Fundamentals", "Fundamentals", "fund"),
    )),
    ("Research", (
        ("quant-labs", "Labs", "Research Workspace", "flask"),
        ("quant-analysis", "Analysis", "Instrument AI Analysis", "analytics"),
        ("sai", "AI", "GB AI", "ai"),
    )),
    ("Strategy", (
        ("quant-builder", "Builder", "Strategy Builder", "build"),
        ("res", "Results", "Backtest Results", "flask"),
        ("pre", "Library", "Strategy Library", "library"),
    )),
    ("Execution", (("paper", "Paper", "Paper / Live", "paper"),)),
    ("Portfolio", (
        ("pf", "Portfolio", "Portfolio", "wallet"),
        ("pfa", "PortfolioAnalytics", "Portfolio Analytics", "analytics"),
    )),
    ("Account &amp; System", (
        ("alerts", "Alerts", "Alerts", "bell"),
        ("data", "Data", "Data Manager", "data"),
        ("profile", "Profile", "Profile", "user"),
        ("settings", "Settings", "Settings", "gear"),
    )),
)


def _quant_menu_html():
    def group_html(group, pages, *, footer=False):
        style = ' class="quant-nav-personal"' if footer else ''
        return (
            f'<div{style} role="group" aria-label="{group}"><div class="ngrp" aria-hidden="true">{group}</div>'
            + "".join(f'<button id="quantNav{key}" type="button" class="ni"><span>{label}</span></button>'
                      for _, key, label, _ in pages)
            + "</div>"
        )

    return ('<nav id="quantNav" aria-label="Quant Lab pages" hidden>'
            '<div class="quant-nav-primary">'
            + "".join(group_html(group, pages) for group, pages in _QUANT_NAV_GROUPS[:-1])
            + "</div>"
            + group_html(*_QUANT_NAV_GROUPS[-1], footer=True)
            + "</nav>")


PAPER_REVIEW_HTML = """
<section id="t-paper" aria-label="Paper and Live" hidden>
<h2>Paper / Live</h2>
<p>Start or stop only simulations in Paper. Live shows stored broker evidence without order controls.</p>
<div class="card"><label>View <select id="quantRunMode"><option value="paper">Paper · simulated</option>
<option value="live">Live · recorded broker evidence</option></select></label>
<button class="btn" id="quantRunRefresh" type="button">Refresh stored runs</button>
<p id="quantRunStatus" role="status"></p><div id="quantRunList"></div></div>
<div class="card"><label>Saved strategy <select id="quantRunTemplate"></select></label>
<button class="btn" id="quantRunReview" type="button" disabled>Review exact revision</button>
<div id="quantRunReviewDetail" role="status"></div>
<section id="quantPaperControls" hidden><p>Only your saved primary data route is used. The execution account is not contacted for orders.</p>
<button class="btn" id="quantPaperPrepare" type="button" disabled>Check Paper readiness</button>
<button class="btn" id="quantPaperStart" type="button" disabled>Start simulation</button>
<p role="status" id="quantPaperStatus"></p></section></div>
<section class="card" id="quantRunEvidence" aria-label="Stored checkpoint evidence" hidden>
<p id="quantRunEvidenceStatus" role="status"></p><div id="quantRunChart"></div><div id="quantRunMarks"></div>
</section></section>
"""

PAPER_REVIEW_JS = r"""
const quantPaper=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t);
 const mode=$('quantRunMode'),list=$('quantRunList'),pick=$('quantRunTemplate'),review=$('quantRunReview'),
       status=$('quantRunStatus'),detail=$('quantRunReviewDetail');
 const request=quantSession.request;
 const controls=$('quantPaperControls'),prepare=$('quantPaperPrepare'),start=$('quantPaperStart'),paperStatus=$('quantPaperStatus');
 let account=null,generation=0,selection=0,reviewRevision=0,templates=[],chart=null;
 let prepared=null,warmup=false,capacity=null,reviewed=null,preparing=null,mutation=null,paperMessage=null;
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const hash=/^[a-f0-9]{64}$/;
 function clearEvidence(){
  selection++;chart?.dispose();chart=null;$('quantRunEvidence').hidden=true;
  for(const key of ['quantRunEvidenceStatus','quantRunChart','quantRunMarks'])$(key).replaceChildren();
 }
 function ui(){
  const paper=mode.value==='paper'&&!$('t-paper').hidden;
  controls.hidden=!paper;
  prepare.disabled=!paper||!reviewed||!warmup||capacity?.available<1||!capacity||!!preparing||!!mutation;
  start.disabled=prepare.disabled||prepared?.item!==reviewed||!prepared;
  if(paper&&!warmup&&!paperStatus.textContent)paperStatus.textContent='The server has not confirmed Paper startup is available.';
 }
 function discardPreparation(){
  preparing?.abort();preparing=null;prepared=null;reviewed=null;paperStatus.textContent='';ui();
 }
 function clear(){
  generation++;reviewRevision++;clearEvidence();templates=[];warmup=false;capacity=null;discardPreparation();
  list.replaceChildren();detail.replaceChildren();
  pick.replaceChildren(new Option('Select a saved strategy',''));review.disabled=true;status.replaceChildren();
  $('quantRunRefresh').disabled=false;
 }
 function presentMarks(r){
  const heading=r.execution_mode==='paper'?'Paper model trade evidence':'Recorded actual broker fills';
  const host=$('quantRunMarks');host.replaceChildren(node('h3',heading));
  if(!r.markers.length){host.append(node('p',r.execution_mode==='paper'?'No saved simulated markers.':'No confirmed actual fills.'));return;}
  const table=node('table','');table.setAttribute('aria-label','Stored fills');
  const head=table.createTHead().insertRow();
  for(const label of ['IST','Kind','Contract','Quantity','Premium']){
   const th=node('th',label);th.scope='col';head.append(th);
  }
  const body=table.createTBody(), fmt=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
  for(const m of r.markers){
   if(!Number.isSafeInteger(m?.time_ms)||!Number.isFinite(new Date(m.time_ms).valueOf()))continue;
   const row=body.insertRow();
   for(const v of [fmt.format(new Date(m.time_ms)),m.kind,m.contract_label,m.quantity,m.premium])
    row.insertCell().textContent=v==null?'Unavailable':String(v);
  }
  host.append(table);
  if(r.markers_truncated===true)host.append(node('p','Display limited to a bounded number of markers.'));
 }
 async function checkpoint(item){
  clearEvidence();const rev=selection, gen=generation,out=$('quantRunEvidenceStatus');
  $('quantRunEvidence').hidden=false;out.textContent='Reading the stored run checkpoint…';
  try{
   const r=await request('/api/workspace/trading/chart',{run_id:item.run_id});
   if(rev!==selection||gen!==generation)return;
   if(r.run_id!==item.run_id||r.instrument!==item.instrument||r.execution_mode!==item.execution_mode||
      r.live_orders_enabled!==false||r.execution_eligible!==false||!Array.isArray(r.markers)||r.markers.length>400)
    throw Error('Unexpected stored run identity');
   if(r.execution_mode==='paper'){
    if(r.markers_simulated!==true||!Array.isArray(r.bars))throw Error('Unexpected Paper chart evidence');
    out.textContent='Paper checkpoint '+r.version+' · '+r.checkpoint_status+' · Simulated, not broker fills';
    if(r.bars.length){
     chart=new DeskCandleChart($('quantRunChart'));
     chart.update({instrument:[r.instrument,'Paper checkpoint'],interval_seconds:60,run_checkpoint:true,
      run_id:r.run_id,execution_mode:r.execution_mode,data_account_id:r.data_account_id,marker_source:r.marker_source,
      chart:{closed:r.bars,current:null,generation:r.run_id},markers:r.markers});
    }else $('quantRunChart').textContent='No saved completed spot candles.';
   }else{
    const e=r.execution_evidence;
    if(r.markers_simulated!==false||!e||e.source!=='live_run_broker_evidence'||e.run_id!==r.run_id||
       e.account_id!==r.execution_account_id||e.execution_mode!=='live'||e.live_orders_enabled!==false||
       r.markers.some(m=>m.source!=='groww_order_trade_observation'))throw Error('Unexpected actual-fill evidence');
    out.textContent='Live checkpoint '+r.version+' · '+e.state+' · Existing evidence only; no broker was contacted';
   }
   presentMarks(r);
  }catch(e){if(rev===selection&&gen===generation)out.textContent='Stored run unavailable: '+e.message;}
 }
 async function refresh(preselected=null,noticeRun=null){
  if(!account)return;
  clear();const gen=generation,kind=mode.value;
  $('quantRunRefresh').disabled=true;status.textContent='Reading saved records…';
  try{
   const [runs,saved]=await Promise.all([request('/api/workspace/trading/runs'),request('/api/workspace/trading/templates')]);
   if(gen!==generation)return;
   if(runs.live_orders_enabled!==false||saved.live_orders_enabled!==false||
       !Array.isArray(runs.items)||runs.items.length>100||!Array.isArray(saved.items))
    throw Error('Unexpected run list evidence');
   templates=saved.items.filter(t=>uuid.test(t.strategy_id??'')&&hash.test(t.snapshot_hash??'')&&typeof t.name==='string');
   warmup=saved.warmup_configured===true;
   const c=runs.paper_capacity;
   if(c&&[c.available,c.active,c.limit].every(x=>Number.isInteger(x)&&x>=0)&&c.limit>=1&&c.available===Math.max(0,c.limit-c.active))
    capacity=c;
   if(kind==='paper'){
    paperStatus.textContent=paperMessage??(warmup&&!capacity?'Paper capacity could not be verified.':
     warmup&&capacity?.available===0?'Paper simulation capacity is full.':'');
    if(warmup&&capacity&&capacity.available>0&&!paperStatus.textContent)
     paperStatus.textContent='Review the exact saved strategy, then check its saved data route.';
   }
   ui();
   pick.replaceChildren(new Option('Select a saved strategy',''),...templates.map((x,i)=>new Option(x.name+' · '+x.instrument,String(i+1))));
   if(preselected){
    const i=templates.findIndex(x=>x.strategy_id===preselected.strategy_id&&x.snapshot_hash===preselected.snapshot_hash);
    if(i>=0){pick.value=String(i+1);review.disabled=false;}
    else detail.textContent='That exact saved revision is not a run review template.';
   }
   const rows=runs.items.filter(i=>i.execution_mode===kind&&uuid.test(i.run_id??''));
   status.textContent=(rows.length?rows.length+' saved '+kind+' checkpoints':'No saved '+kind+' checkpoints')+
    (runs.truncated?' · List limited':'')+' · Checkpoint state, not live quotes or process health';
   for(const item of rows){
    const block=node('article','');block.className='card';
    block.append(node('h3',item.name||item.instrument),node('p',item.instrument+' · '+item.status+
     ' · Checkpoint '+item.version+' · '+item.updated_at));
    if(item.recovery_candidate===true)block.append(node('p','Worker heartbeat expired. The saved checkpoint is retained.'));
    const open=node('button','View stored checkpoint');open.type='button';open.className='btn';
    open.onclick=()=>{if(gen===generation)checkpoint(item);};
    block.append(open);
    if(kind==='paper'&&item.status==='running'){
     const stop=node('button',item.stop_requested?'Stop requested':'Stop simulation');
     stop.type='button';stop.className='btn';stop.disabled=item.stop_requested===true||!!mutation;
     stop.onclick=()=>{if(gen===generation)stopSimulation(item,stop);};
     block.append(stop);
    }
    list.append(block);
   }
   if(noticeRun){const selected=rows.find(item=>item.run_id===noticeRun);
    if(selected)checkpoint(selected);else status.textContent='This saved run is not available in your current account and report.';}
  }catch(e){if(gen===generation)status.textContent='Stored runs unavailable: '+e.message;}
  finally{if(gen===generation)$('quantRunRefresh').disabled=false;}
 }
 pick.onchange=()=>{reviewRevision++;paperMessage=null;discardPreparation();detail.replaceChildren();review.disabled=!pick.value;};
 review.onclick=async()=>{
  const item=templates[Number(pick.value)-1];if(!item)return;
  discardPreparation();
  const rev=++reviewRevision,gen=generation;review.disabled=true;detail.textContent='Reading exact revision…';
  try{
   const r=await request('/api/workspace/strategies/review',{strategy_id:item.strategy_id,snapshot_hash:item.snapshot_hash});
   if(rev!==reviewRevision||gen!==generation)return;
   if(r.strategy_id!==item.strategy_id||r.snapshot_hash!==item.snapshot_hash||r.execution_eligible!==false||r.backtest_performed!==false||!Array.isArray(r.cases))
    throw Error('Unexpected saved revision receipt');
   if(item.source_id===item.strategy_id){reviewed=item;ui();}
   detail.replaceChildren(node('h3',item.name),node('p',r.timeframe+'m · '+r.signal_chart+' · Not a backtest or order'));
   for(const c of r.cases){
    if(!Array.isArray(c.legs))continue;
    detail.append(node('p','Case '+(c.case_index+1)+' · '+(c.enabled?'Enabled':'Disabled')+' · '+c.legs.length+' legs · '+c.entry_conditions+' entry and '+c.exit_conditions+' exit conditions'));
    for(const leg of c.legs)detail.append(node('p',[leg.action,leg.option_type,leg.expiry,leg.role,leg.lots+' lots'].join(' · ')));
   }
  }catch(e){if(rev===reviewRevision&&gen===generation)detail.textContent=e.message;}
  finally{if(rev===reviewRevision&&gen===generation)review.disabled=false;}
 };
 function scope(item){return {source_id:item.source_id,strategy_id:item.strategy_id,snapshot_hash:item.snapshot_hash};}
 const current=()=>account&&!$('t-paper').hidden&&mode.value==='paper';
 const reasons={warmup_unavailable:'The server has not enabled Paper warmup.',
  select_own_data_account_first:'Save your own primary data route first.',
  connect_saved_broker_first:'Connect the broker for the saved primary data route.',
  paper_feed_probe_unsupported:'The saved primary does not support this Paper feed.',
  paper_run_limit_reached:'Paper capacity is full. Refresh the saved runs.',
  stale_or_missing:'The saved account or route changed. Review the strategy again.',
  not_found:'The reviewed strategy or run is no longer available.'};
 prepare.onclick=async()=>{
  const item=reviewed;if(!item||prepare.disabled||!current())return;
  const gen=generation,choice=reviewRevision,check=new AbortController();
  prepared=null;preparing=check;ui();paperStatus.textContent='Checking the saved data route…';
  const active=()=>current()&&generation===gen&&reviewRevision===choice&&reviewed===item&&preparing===check;
  try{
   const r=await request('/api/workspace/trading/paper/preflight',scope(item),check.signal);
   if(!active())return;
   if(r.strategy_id!==item.strategy_id||r.snapshot_hash!==item.snapshot_hash||r.instrument!==item.instrument||
      r.state!=='prepared'||r.execution_mode!=='paper'||r.execution_eligible!==false||r.live_orders_enabled!==false||
      r.feed_sampled!==false||r.data_provider!=='groww'||!uuid.test(r.route?.id??'')||
      !Number.isSafeInteger(r.route?.routing_revision)||r.route.routing_revision<1)
    throw Error('Unexpected Paper readiness receipt.');
   prepared={item,route:{id:r.route.id,routing_revision:r.route.routing_revision}};
   paperStatus.textContent='Saved Groww data route checked. The feed is not sampled until simulation startup.';
  }catch(e){if(active())paperStatus.textContent=reasons[e.message]??'Paper readiness could not be confirmed.';}
  finally{if(active()){preparing=null;ui();}}
 };
 start.onclick=async()=>{
  const staged=prepared;
  if(!current()||start.disabled||!staged||staged.item!==reviewed||!confirm('Start a simulated run for '+staged.item.name+'? No real orders.'))return;
  const uid=account,token={};mutation=token;prepared=null;ui();
  const active=()=>account===uid&&mutation===token;
  paperMessage=null;
  paperStatus.textContent='Requesting Paper start…';
  try{
   const r=await request('/api/workspace/trading/start',{...scope(staged.item),route:staged.route});
   if(!active())return;
   if(r.live_orders_enabled!==false||r.execution_mode!=='paper'||!uuid.test(r.run_id??'')||
      r.route_binding?.data_account_id!==staged.route.id||r.route_binding?.revision!==staged.route.routing_revision)
    throw Error('Unexpected Paper startup receipt.');
   paperMessage='Saved Paper run created. Its checkpoint reports the worker state.';
   if(current()){mutation=null;await refresh(null,r.run_id);}
  }catch(e){if(active())paperMessage=reasons[e.message]??'Start was not confirmed. Refresh saved runs before trying again.';}
  finally{if(active()){mutation=null;if(current()){paperStatus.textContent=paperMessage??'';ui();}}}
 };
 async function stopSimulation(item,button){
  if(!current()||mutation||item.execution_mode!=='paper'||!confirm('Request a stop for this simulation? Its saved records are kept.'))return;
  const uid=account,token={};mutation=token;button.disabled=true;ui();
  const active=()=>account===uid&&mutation===token;
  paperMessage=null;
  try{
   const r=await request('/api/workspace/trading/paper/stop',{run_id:item.run_id});
   if(!active())return;
   if(r.run_id!==item.run_id||r.execution_mode!=='paper'||r.live_orders_enabled!==false||typeof r.stop_requested!=='boolean'||
      typeof r.worker_acknowledged!=='boolean')throw Error('Unexpected Paper stop receipt.');
   paperMessage=r.worker_acknowledged?'Paper worker confirmed stopped.':r.stop_requested
    ?'Paper stop requested. The saved checkpoint will show when the worker acknowledges.':'The run is no longer active.';
   mutation=null;if(current())await refresh();
  }catch(e){if(active()){mutation=null;if(current()&&button.isConnected)button.disabled=false;
    paperMessage=reasons[e.message]??'Stop was not confirmed. Check the stored run.';
    if(current()){paperStatus.textContent=paperMessage;ui();}}}
 }
 mode.onchange=()=>{paperMessage=null;refresh();};$('quantRunRefresh').onclick=()=>refresh();
 return {bind(uid){if(uid!==account||!uid){account=uid;mode.value='paper';mutation=null;paperMessage=null;clear();}},
  show(page){if(page==='paper')refresh();else clear();},
  fromLibrary(row){mode.value='paper';refresh(row);},
  fromAlert(row){mode.value=row.execution_mode;refresh(null,row.run_id);}};
})();
"""


PROFILE_HTML = """
<section id="t-profile" aria-label="Profile" hidden>
<h2>Profile</h2>
<div class="card"><strong id="quantProfileName"></strong><p id="quantProfileRole"></p></div>
<section class="card" aria-label="Private broker account status">
<h3>My broker account status</h3><p>Only your own saved configurations. Verify a connection only when you choose.</p>
<p id="quantPrivateUpstoxStatus" role="status" hidden></p>
<button class="btn" id="quantBrokerRefresh" type="button">Refresh account status</button>
<p id="quantBrokerStatus" role="status"></p><div id="quantBrokerRows"></div>
<details id="quantBrokerEnroll" hidden><summary>Add my broker account</summary>
<p>Only add an account you own. Green Bull verifies the broker identity and seals your credentials. This does not enable trading.</p>
<form id="quantBrokerEnrollForm" autocomplete="off"><fieldset disabled>
<label>Broker <select name="provider"><option value="upstox">Upstox</option><option value="dhan">Dhan</option>
<option value="groww">Groww</option><option value="kotak">Kotak Neo</option></select></label>
<label>Broker client ID or UCC <input name="subject" maxlength="128" required autocomplete="off" autocapitalize="characters"></label>
<label><span id="quantEnrollKeyLabel">Access token</span><input type="password" name="access_token" maxlength="4096" required autocomplete="new-password"></label>
<label id="quantEnrollTotp" hidden>TOTP secret <input type="password" name="totp_secret" maxlength="256" autocomplete="new-password" disabled></label>
<label id="quantEnrollMobile" hidden>Registered mobile <input type="tel" name="mobile" maxlength="32" autocomplete="off" disabled></label>
<label id="quantEnrollPin" hidden>MPIN <input type="password" inputmode="numeric" name="mpin" maxlength="16" autocomplete="new-password" disabled></label>
<button class="btn" type="submit">Verify and add to my profile</button></fieldset></form>
<button class="btn" id="quantUpstoxOAuth" type="button">Connect through Upstox</button>
<p id="quantBrokerEnrollStatus" role="status"></p></details>
</section><section class="card" aria-label="Saved data route"><h3>My data and execution route</h3>
<p>Saving a route does not activate trading. Paper uses a supported saved primary data account.</p>
<form id="quantRouteForm"><fieldset disabled>
<label>Primary data account<select name="data_account_id" required></select></label>
<label>Backup data account<select name="backup_account_id"></select></label>
<label>Execution account<select name="execution_account_id" required></select></label>
<button class="btn" type="submit">Save my route</button></fieldset></form>
<p id="quantRouteStatus" role="status"></p></section>
<section class="card quant-profile-session" aria-labelledby="quantProfileSessionTitle">
<h3 id="quantProfileSessionTitle">Session</h3>
<button class="btn danger" id="quantSignOut" type="button">Sign out</button>
</section></section>
"""

SETTINGS_HTML = """
<section id="t-settings" aria-label="Settings" hidden>
<h2 id="quantSettingsHeading">Settings</h2>
<section class="card" id="quantAppearance" aria-labelledby="quantAppearanceTitle">
 <h3 id="quantAppearanceTitle">Theme &amp; Language</h3>
 <fieldset id="quantTheme" class="quant-palettes">
  <legend id="quantThemeLabel">One palette at a time</legend>
  <label data-palette="amber"><input type="radio" name="quant-palette" value="amber" checked><span><b>Amber</b><small id="quantAmberCaption">Warm graphite</small><i aria-hidden="true"></i></span></label>
  <label data-palette="emerald"><input type="radio" name="quant-palette" value="emerald"><span><b>Emerald</b><small id="quantEmeraldCaption">Forest graphite</small><i aria-hidden="true"></i></span></label>
  <label data-palette="cyan"><input type="radio" name="quant-palette" value="cyan"><span><b>Cyan</b><small id="quantCyanCaption">Cool graphite</small><i aria-hidden="true"></i></span></label>
 </fieldset>
 <div class="quant-colour-density">
  <label for="quantColourDensity" id="quantColourDensityLabel">Colour intensity</label>
  <output id="quantColourValue" for="quantColourDensity">50%</output>
  <input id="quantColourDensity" type="range" min="0" max="100" step="5" value="50">
  <p id="quantColourHint">Changes highlight, selected surfaces and background only. Profit and loss colours stay the same.</p>
 </div>
 <div class="quant-appearance-fields">
  <label><span id="quantLanguageLabel">Menu language</span><select id="quantLanguage">
   <option value="en" lang="en">English</option><option value="bn" lang="bn">বাংলা</option><option value="hi" lang="hi">हिन्दी</option>
  </select></label>
  <label><span id="quantDensityLabel">Layout density</span><select id="quantDensity">
   <option value="cozy">Comfortable</option><option value="compact">Compact</option>
  </select></label>
 </div>
 <div class="quant-work-mode-settings">
  <label for="quantWorkMode" id="quantWorkModeLabel">Work mode</label>
  <select id="quantWorkMode" aria-describedby="quantWorkModeHint">
   <option value="space">More Space</option><option value="quick">Quick Work</option>
  </select>
  <p id="quantWorkModeHint">Choose a one-line header or keep search and shortcuts visible across the app.</p>
 </div>
 <p id="quantAppearanceHint">Saved in this browser. Some app pages are not fully translated.</p>
 <button class="btn" id="quantAppearanceReset" type="button">Reset appearance</button>
 <p id="quantAppearanceStatus" role="status"></p>
</section>
<section class="card" aria-label="GB AI preferences"><h3>GB AI preferences</h3>
""" + GB_POPUP_SETTINGS_FIELDS + """
<p id="gbPopupSettingsStatus" role="status"></p></form></section>
<details id="quantAdmin" class="card" hidden>
<summary>Admin Panel</summary>
<div class="seg" aria-label="Admin sections">
<button class="btn" id="quantTab-users" type="button" aria-pressed="false">Users</button>
<button class="btn" id="quantTab-data" type="button" aria-pressed="false">Data Centre</button>
<button class="btn" id="quantTab-health" type="button" aria-pressed="true">System Health</button></div>
<section id="quantAdmin-health" aria-label="System Health"><h3>Recorded system health</h3>
<p>Observer results, not a trading or recovery control.</p>
<button class="btn" id="quantAdminRefresh" type="button">Refresh recorded health</button>
<p id="quantAdminStatus" role="status"></p><div id="quantAdminChecks"></div><div id="quantAdminIncidents"></div>
<div id="quantAdminReports"></div>
<section id="quantAdminScore" aria-label="Saved GB AI outcomes"></section></section>
<section id="quantAdmin-users" aria-label="Users" hidden><h3>Community Users</h3>
<p id="quantUserStatus" role="status"></p><div id="quantAdminUsers"></div>
<button class="btn" id="quantUserMore" type="button" hidden>More members</button>
<form id="quantInviteForm"><label>New member username<input name="username" maxlength="32" required autocomplete="off"></label>
<label>Role <select name="role"><option value="trader">Trader</option><option value="researcher">Researcher</option>
<option value="team_lead">Team lead</option></select></label>
<button class="btn" type="submit">Create private invitation</button></form>
<p id="quantInviteStatus" role="status"></p><output id="quantInviteCode"></output></section>
<section id="quantAdmin-data" aria-label="Data Centre" hidden>
 <div class="dc-header"><div><h3>Data Centre</h3><p>Last stored date · 31-day window</p></div>
 <button class="btn" id="quantAdminDataRefresh" type="button" aria-label="Refresh archive dates and scheduler">Refresh</button></div>
 <div class="dc-sync"><div class="dc-sync-line"><b>Central scheduler</b><span id="quantSchedulerStatus" role="status"></span></div>
 <div class="dc-actions">
 <button class="btn" id="quantSchedulerStart" type="button" disabled>Start</button>
 <button class="btn" id="quantSchedulerPause" type="button" disabled>Pause</button>
 <button class="btn" id="quantSchedulerResume" type="button" disabled>Resume</button></div></div>
 <div class="dc-intake"><b>My Upstox intake</b><span id="quantAdminIntake" role="status"></span></div>
 <div class="dc-filters" role="group" aria-label="Dataset">
 <button type="button" aria-pressed="true" id="quantData-spot">Spot</button>
 <button type="button" aria-pressed="false" id="quantData-options">Options</button>
 <button type="button" aria-pressed="false" id="quantData-futures">Futures</button>
 <button type="button" aria-pressed="false" id="quantData-stocks">Stocks</button>
 </div>
 <div id="quantAdminDateGrid"></div>
 <p class="dc-note" id="quantAdminDateNote" role="status"></p>
 <details class="dc-explain"><summary>What do these dates mean?</summary>
 <p>Shared dates come from the central archive. Private dates come only from your selected Upstox data account. “No date” means none in the last 31 days, not no history. Dates do not verify session coverage or a live feed.</p>
 <p>The controls above apply to the central market scheduler, not trading or the separate private Upstox timer.</p></details>
 </section>
</details></section>
"""

ACCOUNT_JS = r"""
const quantAccount=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 const prefs=$('gbPopupSettings'), fields=prefs.querySelector('fieldset');
 const keys=['urgent','market','analysis','screen_context'];
 let session=null,profileRev=0,prefRev=0,adminRev=0;
 const roles=['owner','trader','researcher','team_lead'],tabs=['health','users','data'];
 const username=/^[a-z0-9_]{3,32}$/;
 const adminUsers=$('quantAdminUsers'),invite=$('quantInviteForm');
 const intakeStatus=$('quantAdminIntake'),scheduler=$('quantSchedulerStatus'),grid=$('quantAdminDateGrid'),dateNote=$('quantAdminDateNote');
 const privateDatesPath='/api/admin/data-center/private-upstox-dates';
 const dataNew=$('quantAdminDataRefresh'),older=$('quantUserMore'),inviteButton=invite.querySelector('button[type=submit]');
 const schedulerPath='/api/admin/data-center/scheduler', dataPath='/api/admin/data-center/archive-dates', usersPath='/api/admin/users';
 const controls={start:$('quantSchedulerStart'),pause:$('quantSchedulerPause'),resume:$('quantSchedulerResume')};
 const stateNames={idle:'Idle',starting:'Start requested',active:'Running',paused:'Paused',unavailable:'Unavailable'};
 let adminTab='health',adminReq=null,adminWriting=false,listedAfter=null,schedulerState=null;
 function adminReset(){
  adminReq?.abort();adminReq=null;adminWriting=false;adminRev++;listedAfter=null;schedulerState=null;
  for(const id of ['quantAdminChecks','quantAdminIncidents','quantAdminStatus','quantAdminReports','quantAdminScore','quantAdminUsers',
                   'quantUserStatus','quantInviteStatus','quantInviteCode','quantAdminDateGrid','quantAdminDateNote','quantAdminIntake','quantSchedulerStatus'])
   $(id).replaceChildren();
  invite.reset();inviteButton.disabled=false;older.hidden=true;older.disabled=false;dataNew.disabled=false;
  for(const b of Object.values(controls))b.disabled=true;
 }
 function showAdmin(key){
  if(!adminActive()||!tabs.includes(key))return;
  adminReset();adminTab=key;
  for(const name of tabs){
   $('quantAdmin-'+name).hidden=name!==key;
   $('quantTab-'+name).setAttribute('aria-pressed',String(name===key));
  }
  if(key==='health')health();
  else if(key==='users')users();
  else dataCenter();
 }
 function ticket(key){
  if(!adminActive()||adminTab!==key)return null;
  adminReq?.abort();const controller=new AbortController(),rev=++adminRev;
  const active=()=>adminActive()&&adminTab===key&&rev===adminRev&&adminReq===controller;
  adminReq=controller;
  return {active,signal:controller.signal};
 }
 async function users(more=false){
  if(adminWriting||more&&!listedAfter)return;
  const q=ticket('users');if(!q)return;
  const cursor=more?listedAfter:null,out=$('quantUserStatus');
  older.disabled=true;out.textContent='Reading community members…';
  if(!more){listedAfter=null;adminUsers.replaceChildren();older.hidden=true;}
  try{
   const r=await api(usersPath+(cursor?'?after='+encodeURIComponent(cursor):''),undefined,q.signal);
   if(!q.active())return;
   if(!Array.isArray(r.items)||r.items.length>100||
      !r.items.every((x,i)=>x&&username.test(x.username??'')&&roles.includes(x.role)&&typeof x.active==='boolean'&&
       (!cursor||x.username>cursor)&&(!i||x.username>r.items[i-1].username))||
      (r.next!==null&&(!username.test(r.next??'')||r.next!==r.items.at(-1)?.username)))throw Error('Unexpected user list.');
   for(const x of r.items)adminUsers.append(h('article',{class:'rowl'},node('b',x.username),
    node('span',x.role.replaceAll('_',' ')+' · '+(x.active?'Active':'Inactive'))));
   listedAfter=r.next;older.hidden=!listedAfter;out.textContent=r.items.length?'Community members':'No matching members.';
  }catch(_){if(q.active())out.textContent='Community members unavailable.';}
  finally{if(q.active())older.disabled=false;}
 }
 older.onclick=()=>users(true);
 invite.onsubmit=async e=>{
  e.preventDefault();const name=invite.elements.username.value.trim().toLowerCase(),role=invite.elements.role.value;
  if(adminWriting||!username.test(name)||role==='owner'||!roles.includes(role)||!adminActive()||adminTab!=='users')return;
  if(!confirm('Create a private '+role.replaceAll('_',' ')+' invitation for '+name+'? Nothing will be sent automatically.'))return;
  const q=ticket('users');if(!q)return;
  const msg=$('quantInviteStatus'),code=$('quantInviteCode');
  adminWriting=true;inviteButton.disabled=older.disabled=true;msg.textContent='Creating invitation…';code.replaceChildren();
  try{
   const r=await api('/api/admin/invites',{username:name,role},q.signal);
   if(!q.active())return;
   if(typeof r.invite!=='string'||r.invite.length<16||r.invite.length>128||!/^[A-Za-z0-9_-]+$/.test(r.invite))
    throw Error('Unexpected invitation receipt.');
   code.textContent=r.invite;
   msg.textContent='Invitation created. Share the code privately with '+name+'.';
   invite.reset();
  }catch(_){if(q.active())msg.textContent='Invitation not confirmed. Check before creating another.';}
  finally{if(q.active()){adminWriting=false;inviteButton.disabled=older.disabled=false;}}
 };
 function schedulerView(result,message=''){
  if(!result||!Object.hasOwn(stateNames,result.state)||result.live!==false||result.provider_verified!==false)
   throw Error('Unexpected scheduler receipt.');
  schedulerState=result;
  scheduler.textContent=(message?message+' · ':'')+stateNames[result.state];
  const blocked=result.legacy_running===true||result.archive_enabled===true&&result.archive_paused===true;
  controls.start.disabled=adminWriting||blocked||result.state!=='idle';
  controls.resume.disabled=adminWriting||blocked||result.state!=='paused';
  controls.pause.disabled=adminWriting||!['active','starting'].includes(result.state);
  if(result.archive_paused===true)scheduler.append(node('small','Central archive paused'));
 }

function bounded(request,ms){
  let timer;
  return Promise.race([request,new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('deadline')),ms);})])
   .finally(()=>clearTimeout(timer));
}
 // Each row pairs equivalent lanes only; the aggregate shared option lane
 // never masquerades as a per-index date, and a proxy is not an exact future.
 const indexNames={BN:'Bank Nifty',N50:'Nifty 50',FIN:'Fin Nifty',SEN:'Sensex'};
 const indexRows=(kind,shared)=>Object.entries(indexNames).map(([key,label])=>
  [label,shared?'spot_'+key.toLowerCase():null,key+':'+kind]);
 const archiveGroups={
  spot:indexRows('spot',true),
  options:[['All indices','options',null],...indexRows('expired_option',false)],
  futures:[['Exact · all venues','futures_exact',null],['Volume proxy','futures_proxy',null],
           ...indexRows('expired_future',false)],
  stocks:[['Daily','stock_daily','null:equity_daily'],['1-minute','stock_minute',null]]
 };
 const archiveKeys=[0,1].map(i=>new Set(Object.values(archiveGroups).flat().map(x=>x[i+1]).filter(Boolean)));
 const intakeLabels={stored:'Stored',not_run:'Not run',account_unavailable:'Account unavailable',
  account_unselected:'No account selected',account_missing:'Not linked',upstox_token_expired:'Token expired',
  upstox_token_rejected:'Token rejected',provider_empty:'No data returned',provider_unavailable:'Provider unavailable',
  archive_conflict:'Archive conflict',unavailable:'Unavailable'};
 function showIntake(r){
  if(!r||!Object.hasOwn(intakeLabels,r.state))throw Error('Unexpected intake status.');
  const last=r.last_success_at;
  if(last!==null&&(typeof last!=='string'||!/(?:Z|[+-]\d\d:\d\d)$/.test(last)||!Number.isFinite(Date.parse(last))))
   throw Error('Unexpected intake time.');
  intakeStatus.textContent=intakeLabels[r.state];
  if(last){
   const value=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',day:'numeric',month:'short',
    year:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(last));
   intakeStatus.append(h('small',{},'Last stored: ',h('time',{datetime:last},value+' IST')));
  }
 }
 const archiveStateLabels={loading:'Checking…',not_observed_in_window:'No date',timeout:'Timed out',
  unavailable:'Unavailable',account_unselected:'Not linked',not_reported:'—'};
 let archiveGroup='spot',archiveSources=[];
 function resetArchiveConsole(){
  archiveGroup='spot';archiveSources=[];
  for(const key of Object.keys(archiveGroups))$('quantData-'+key).setAttribute('aria-pressed',String(key==='spot'));
 }
 function checkedDay(value){
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
  const stamp=Date.parse(value);
  return Number.isFinite(stamp)&&new Date(stamp).toISOString().slice(0,10)===value;
 }
 function readArchiveDates(r,privateSource){
  if(!r||r.live!==false||r.coverage_verified!==false||!Array.isArray(r.items)||
    (privateSource?r.source!=='owner_private_upstox':r.execution_eligible!==false)||
    !checkedDay(r.first_day)||!checkedDay(r.last_checked_day)||
    Date.parse(r.last_checked_day)-Date.parse(r.first_day)!==30*86400000)
   throw Error('Unexpected archive receipt.');
  if(privateSource&&['account_unselected','timeout','unavailable'].includes(r.state)&&!r.items.length)
   return {state:r.state};
  if(privateSource&&r.state!=='observations')throw Error('Unexpected private archive state.');
  const keys=archiveKeys[Number(privateSource)],rows=new Map();
  if(r.items.length!==keys.size)throw Error('Unexpected archive lanes.');
  for(const x of r.items){
   const key=privateSource?x.instrument+':'+x.kind:x.key;
   if(!keys.has(key)||rows.has(key)||privateSource&&key==='null:equity_daily'&&x.instrument!==null)
    throw Error('Unexpected archive identity.');
   if(x.state==='observed'){
    if(!checkedDay(x.last_day)||x.last_day<r.first_day||x.last_day>r.last_checked_day)
     throw Error('Invalid observation date.');
   }else if(x.last_day!==null||!(privateSource?['not_observed_in_window']:
    ['not_observed_in_window','timeout','unavailable']).includes(x.state)){
    throw Error('Invalid archive status.');
   }
   rows.set(key,x);
  }
  return {state:'observations',rows,first:r.first_day,last:r.last_checked_day};
 }
 function archiveCell(i,key){
  const source=archiveSources[i],entry=source?.rows?.get(key);
  const state=key?(entry?.state??source?.state??'loading'):'not_reported';
  const value=state==='observed'?h('time',{datetime:entry.last_day},entry.last_day):
   h('span',state==='not_reported'?{'aria-label':'Not reported for this source'}:{},archiveStateLabels[state]);
  return h('td',{'data-date-state':state},value);
 }
 function drawArchiveConsole(){
  const fields=archiveGroups[archiveGroup],caption={
   spot:'Index spot',options:'Expired option premium',futures:'Futures archive',stocks:'Stock archive'
  }[archiveGroup];
  grid.replaceChildren(h('table',{class:'dc-table','aria-label':caption},
   h('thead',{},h('tr',{},['Dataset','Shared','My Upstox'].map(label=>h('th',{scope:'col'},label)))),
   h('tbody',{},fields.map(([label,shared,own])=>h('tr',{},h('th',{scope:'row'},label),
    archiveCell(0,shared),archiveCell(1,own))))));
  const [shared,own]=archiveSources, notes=[];
  if(shared?.first&&own?.first&&shared.first===own.first&&shared.last===own.last){
   notes.push(shared.first+' to '+shared.last+' · IST');
  }else{
   if(shared?.first)notes.push('Shared: '+shared.first+' to '+shared.last+' IST');
   if(own?.first)notes.push('Upstox: '+own.first+' to '+own.last+' IST');
  }
  if(own?.state==='account_unselected')notes.push('Select your Upstox data account in Profile.');
  if(archiveGroup==='futures')notes.push('Private futures here are exact expired contracts.');
  dateNote.textContent=notes.join(' · ');
 }
 for(const key of Object.keys(archiveGroups))$('quantData-'+key).onclick=()=>{
  if(!adminActive()||adminTab!=='data')return;
  archiveGroup=key;
  for(const tab of Object.keys(archiveGroups))$('quantData-'+tab).setAttribute('aria-pressed',String(tab===key));
  drawArchiveConsole();
 };
 async function dataCenter(){
  if(adminWriting)return;
  const q=ticket('data');if(!q)return;
  archiveSources=[];drawArchiveConsole();dataNew.disabled=true;
  intakeStatus.textContent='Checking…';scheduler.textContent='Checking…';scheduler.removeAttribute('data-state');
  schedulerState=null;for(const b of Object.values(controls))b.disabled=true;
  const reads=[dataPath,privateDatesPath].map((path,i)=>
   bounded(api(path,undefined,q.signal),4500).then(r=>{
    if(!q.active())return;
    archiveSources[i]=readArchiveDates(r,i===1);drawArchiveConsole();
   }).catch(e=>{
    if(!q.active())return;
    archiveSources[i]={state:e.message==='deadline'?'timeout':'unavailable'};drawArchiveConsole();
   }));
  await Promise.allSettled([...reads,
   bounded(api('/api/workspace/brokers/upstox-intake-status',undefined,q.signal),4500)
    .then(r=>{if(q.active())showIntake(r);}).catch(e=>{
     if(q.active())intakeStatus.textContent=e.message==='deadline'?'Timed out':'Unavailable';
    }),
   bounded(api(schedulerPath,undefined,q.signal),4500).then(r=>{if(q.active())schedulerView(r);})
    .catch(()=>{if(q.active())scheduler.textContent='Unavailable';})
  ]);
  if(q.active())dataNew.disabled=false;
 }
 dataNew.onclick=dataCenter;
 for(const [action,button] of Object.entries(controls))button.onclick=async()=>{
  if(adminWriting||!schedulerState||button.disabled||!adminActive()||adminTab!=='data')return;
  if(!confirm('Request '+action+' for server-side market data synchronization? This does not place orders.'))return;
  const q=ticket('data');if(!q)return;
  adminWriting=true;dataNew.disabled=true;schedulerView(schedulerState,'Requesting '+action);
  try{
   const r=await api(schedulerPath,{action},q.signal);
   if(!q.active())return;
   if(!['start_requested','already_requested','resume_requested','pause_requested'].includes(r.result)||
      !['recorded','request_recorded_outcome_unavailable'].includes(r.audit_state))throw Error('Unexpected scheduler outcome.');
   adminWriting=false;schedulerView(r.status,r.audit_state==='recorded'?r.result.replaceAll('_',' '):
    'Request accepted; audit result unavailable. Refresh before retrying.');
  }catch(_){if(q.active()){
   schedulerState=null;scheduler.removeAttribute('data-state');scheduler.textContent='Request not confirmed. Refresh scheduler state before retrying.';
  }}finally{if(q.active()){adminWriting=false;dataNew.disabled=false;}}
 };
 for(const name of tabs)$('quantTab-'+name).onclick=()=>showAdmin(name);

 const profileActive=()=>session&&!$('t-profile').hidden&&!document.hidden;
 const routing=$('quantRouteForm'), routeStatus=$('quantRouteStatus'), routingFields=routing.querySelector('fieldset');
 const accountId=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const routeFields=['data_account_id','backup_account_id','execution_account_id'];
 const supported=new Set(['groww','kotak','dhan','upstox']);
 const enroll=$('quantBrokerEnrollForm'),enrollHost=$('quantBrokerEnroll'),enrollStatus=$('quantBrokerEnrollStatus');
 const enrollFields=enroll.querySelector('fieldset');
 $('quantUpstoxOAuth').onclick=async()=>{
  if(!profileActive()||session.role!=='owner'||enrollHost.hidden)return;
  const uid=session.uid;
  try{
   const r=await api('/api/workspace/brokers/upstox/begin',{});
   const url=new URL(r.authorize_url);
   if(!profileActive()||session.uid!==uid||url.origin!=='https://api.upstox.com'||
      url.pathname!=='/v2/login/authorization/dialog'||url.username||url.password||url.hash)
     throw Error('Invalid authorization URL');
   location.assign(url.href);
  }catch(e){if(profileActive()&&session.uid===uid)
   enrollStatus.textContent='Hosted Upstox connection is unavailable. No account was changed.';}
 };

 let enrollWait=null;
 function enrollMode(){
  const p=enroll.elements.provider.value,k=p==='kotak',g=p==='groww';
  $('quantEnrollKeyLabel').textContent=k?'API consumer token':g?'Access token (API key if using TOTP)':'Access token';
  for(const [host,name,visible,needed] of [
   ['quantEnrollTotp','totp_secret',k||g,k],['quantEnrollMobile','mobile',k,k],['quantEnrollPin','mpin',k,k]]){
   $(host).hidden=!visible;
   const input=enroll.elements[name];input.disabled=!visible;input.required=needed;
   if(!visible)input.value='';
  }
 }
 function clearEnrollment(){
  enrollWait?.abort();enrollWait=null;enroll.reset();enrollMode();enrollFields.disabled=true;
  enrollHost.open=false;enrollHost.hidden=true;enrollStatus.textContent='';
 }
 enrollHost.addEventListener('toggle',()=>{if(!enrollHost.open&&!enrollWait){enroll.reset();enrollMode();}});
 enroll.elements.provider.onchange=()=>{for(const name of ['access_token','totp_secret','mobile','mpin'])enroll.elements[name].value='';enrollMode();};
 enroll.onsubmit=async e=>{
  e.preventDefault();if(!profileActive()||enrollHost.hidden||enrollFields.disabled||enrollWait)return;
  const uid=session.uid,n=profileRev,f=enroll.elements;
  const data={provider:f.provider.value,subject:f.subject.value.trim().toUpperCase(),
   access_token:f.access_token.value.trim(),totp_secret:f.totp_secret.value.trim(),
   mobile:f.mobile.value.trim(),mpin:f.mpin.value};
  if(!supported.has(data.provider)||!/^[A-Z0-9][A-Z0-9_.-]{0,127}$/.test(data.subject)){
   enrollStatus.textContent='Enter your exact broker client ID.';return;
  }
  if(!confirm('Verify and save this account for your profile? No orders will be placed.'))return;
  for(const name of ['access_token','totp_secret','mobile','mpin'])f[name].value='';
  const controller=new AbortController();
  const active=()=>profileActive()&&session.uid===uid&&profileRev===n&&enrollWait===controller;
  enrollWait=controller;enrollFields.disabled=true;enrollStatus.textContent='Verifying broker identity…';
  try{
   const r=await api('/api/workspace/brokers/enroll',data,controller.signal);
   if(!active())return;
   if(!accountId.test(r.id??'')||r.provider!==data.provider||r.account_verified!==true||
      r.configured!==true||r.execution_eligible!==false||r.live_orders_enabled!==false)
    throw Error('Invalid registration receipt');
   enrollWait=null;enroll.reset();enrollMode();enrollStatus.textContent='Broker identity verified and saved for this profile.';
   await brokers();
  }catch(error){if(active()){
    const reason=error.message;
    enrollStatus.textContent=reason==='rate_limited'?'Wait before trying again.':
     reason==='broker_account_verification_failed'?'Broker did not verify that identity. Check your credentials.':
     'Not confirmed. Refresh account status before retrying.';
  }}finally{if(active()){enrollWait=null;enrollFields.disabled=false;}}
 };
 let profileAccounts=new Map(),routeRevision=null,routeWait=null,brokerWait=null;
 const masked=x=>x.provider+(typeof x.account==='string'&&x.account.length>4?' · •••• '+x.account.slice(-4):'');
 function clearRoute(){
  routeWait?.abort();brokerWait?.abort();routeWait=brokerWait=null;
  profileAccounts.clear();routeRevision=null;routing.reset();routingFields.disabled=true;
  routeStatus.textContent='';for(const k of routeFields)routing.elements[k].replaceChildren(new Option('Choose account',''));
 }
 function applyRoute(r){
  if(!r||r.routing_active!==false||r.central_feed_enabled!==false||r.live_orders_enabled!==false||
     !['own','central_groww'].includes(r.data_mode)||!Number.isInteger(r.revision)||r.revision<0||
     routeFields.some(k=>r[k]!==null&&!profileAccounts.has(r[k])))
   throw Error('Unexpected routing receipt.');
  routeRevision=r.revision;
  for(const k of routeFields)routing.elements[k].value=r[k]??'';
  routingFields.disabled=!profileAccounts.size;
  routeStatus.textContent=!profileAccounts.size?'No saved broker accounts are available for routing.':
   r.data_mode==='central_groww'?'The central feed preference is inactive. Saving here explicitly selects your own data route.':
   r.revision===0?'Select your own primary data and execution accounts.':'Saved route · not active for orders.';
 }
 async function loadRoute(n){
  const req=new AbortController();routeWait=req;
  const active=()=>profileActive()&&n===profileRev&&routeWait===req;
  routeStatus.textContent='Reading saved data route…';
  try{
   const r=await api('/api/workspace/routing',undefined,req.signal);
   if(active())applyRoute(r);
  }catch(_){if(active())routeStatus.textContent='Saved routing not confirmed. Refresh your broker accounts.';}
  finally{if(active())routeWait=null;}
 }
 routing.onsubmit=async e=>{
  e.preventDefault();
  if(!profileActive()||routingFields.disabled||routeWait||routeRevision===null)return;
  const n=profileRev,rev=routeRevision,body=Object.fromEntries(routeFields.map(k=>[k,routing.elements[k].value||null]));
  if(!profileAccounts.has(body.data_account_id)||!profileAccounts.has(body.execution_account_id)||
     (body.backup_account_id!==null&&!profileAccounts.has(body.backup_account_id))||body.data_account_id===body.backup_account_id){
   routeStatus.textContent='Select your own primary and execution accounts. Backup must be different from primary.';return;
  }
  if(!confirm('Save these routing preferences? This does not start a feed or send orders.'))return;
  const req=new AbortController();routeWait=req;routingFields.disabled=true;routeStatus.textContent='Saving routing preferences…';
  const active=()=>profileActive()&&n===profileRev&&routeWait===req;
  try{
   const r=await api('/api/workspace/routing',{...body,data_mode:'own',revision:rev},req.signal);
   if(!active())return;
   if(r.revision!==rev+1||r.data_mode!=='own'||routeFields.some(k=>r[k]!==body[k]))throw Error('Route not confirmed.');
   applyRoute(r);
  }catch(_){if(active()){routeRevision=null;routeStatus.textContent='Save not confirmed. Refresh to see the current route.';}}
  finally{if(active())routeWait=null;}
 };
 function verification(account,line,button,n){
  if(!profileActive()||n!==profileRev||brokerWait||!profileAccounts.has(account.id)||!account.configured||!supported.has(account.provider))return;
  if(!confirm('Verify '+masked(account)+' using its saved read-only connection? No orders will be placed.'))return;
  const req=new AbortController();brokerWait=req;button.disabled=true;line.textContent='Checking saved connection…';
  const active=()=>profileActive()&&n===profileRev&&brokerWait===req&&line.isConnected;
  void api('/api/workspace/brokers/connect',{id:account.id},req.signal).then(r=>{
   if(!active())return;
   if(r.id!==account.id||r.provider!==account.provider||r.execution_eligible!==false||r.live_orders_enabled!==false||
      !['session_retained','connected_read_only','partial_or_unavailable'].includes(r.status)||typeof r.account_verified!=='boolean')
    throw Error('Unexpected verification receipt.');
   line.textContent=r.account_verified&&(r.status==='session_retained'||r.status==='connected_read_only')
    ?'Broker identity verified for read-only use.':'Broker identity or session not fully verified.';
  }).catch(()=>{if(active())line.textContent='Broker connection could not be verified.';})
   .finally(()=>{if(active()){brokerWait=null;button.disabled=false;}});
 }

 const prefsActive=()=>session&&!$('t-settings').hidden&&!document.hidden;
 const adminActive=()=>prefsActive()&&session.role==='owner'&&$('quantAdmin').open&&!$('quantAdmin').hidden;
 async function brokers(){
  if(!profileActive()||enrollWait)return;
  enrollFields.disabled=true;
  clearRoute();const n=++profileRev;const status=$('quantBrokerStatus'),out=$('quantBrokerRows'),btn=$('quantBrokerRefresh');
  out.replaceChildren();status.textContent='Reading my stored account configuration…';btn.disabled=true;
  const intake=$('quantPrivateUpstoxStatus');intake.hidden=true;intake.textContent='';
  if(session.role==='owner'){
   intake.hidden=false;intake.textContent='Reading private Upstox intake status…';
   const activeIntake=()=>profileActive()&&n===profileRev;
   void api('/api/workspace/brokers/upstox-intake-status').then(r=>{
    if(!activeIntake())return;
    const labels={account_missing:'No Upstox account saved.',account_unselected:'Upstox is not selected as your data account.',
     account_unavailable:'Selected Upstox account or credential unavailable.',not_run:'Intake has not run.',
     stored:'A private intake batch was stored; full coverage is not verified.',
     upstox_token_expired:'Upstox credential expired.',upstox_token_rejected:'Upstox rejected the credential (401); expiry not proven.',
     provider_empty:'Upstox returned no bars.',provider_unavailable:'Upstox data unavailable.',archive_conflict:'Archive conflict; existing data preserved.'};
    const stamp=typeof r.last_success_at==='string'?new Date(r.last_success_at):null;
    intake.textContent='Private Upstox intake: '+(Object.hasOwn(labels,r.state)?labels[r.state]:'Status unavailable.')+
     (stamp&&Number.isFinite(stamp.valueOf())?' Last successful intake: '+stamp.toLocaleString()+'.':'');
   }).catch(()=>{if(activeIntake())intake.textContent='Private Upstox intake status unavailable.';});
  }
  try{
   const r=await api('/api/workspace/brokers');
   if(!profileActive()||n!==profileRev)return;
   if(!Array.isArray(r.items)||r.items.length>100||
      r.items.some(x=>!accountId.test(x?.id??'')||x.live_orders_enabled!==false||typeof x.provider!=='string'||typeof x.configured!=='boolean')||
      new Set(r.items.map(x=>x.id)).size!==r.items.length)
    throw Error('Unexpected broker report scope');
   if(r.self_enrollment_available===true){enrollHost.hidden=false;enrollFields.disabled=false;enrollMode();}
   else clearEnrollment();
   status.textContent=r.items.length+' saved account'+(r.items.length===1?'':'s')+' · Status only';
   if(!r.items.length)out.append(node('p','No stored broker accounts for this profile.'));
   for(const x of r.items){
    profileAccounts.set(x.id,x);
    for(const k of routeFields)routing.elements[k].append(new Option(masked(x),x.id));
    const row=node('article',''),line=node('p',x.configured?'Configuration saved · not verified here':'Not configured');
    line.setAttribute('role','status');
    row.append(node('strong',masked(x)),line);
    if(x.configured&&supported.has(x.provider)){
     const button=node('button','Verify read-only connection');button.type='button';button.className='btn';
     button.onclick=()=>verification(x,line,button,n);row.append(button);
    }
    out.append(row);
   }
   await loadRoute(n);
  }catch(_){if(profileActive()&&n===profileRev)status.textContent='Stored broker status unavailable.';}
  finally{if(profileActive()&&n===profileRev)btn.disabled=false;}
 }
 function applyPrefs(r){
  if(r?.execution_eligible!==false||r.critical_inbox_unchanged!==true||
     !r.settings||!keys.every(k=>typeof r.settings[k]==='boolean'))throw Error('Unexpected preference receipt');
  quantPopup.update(r);
  for(const key of keys)prefs.elements[key].checked=r.settings[key];
 }
 async function readPrefs(){
  if(!prefsActive())return;
  const n=++prefRev,out=$('gbPopupSettingsStatus');
  fields.disabled=true;out.textContent='Reading saved preferences…';
  try{
   const r=await api('/api/workspace/gb-ai/popup-settings',{});
   if(!prefsActive()||n!==prefRev)return;
   applyPrefs(r);fields.disabled=false;out.textContent='Saved preferences for this account.';
  }catch(_){if(prefsActive()&&n===prefRev)out.textContent='Saved preferences unavailable.';}
 }
 prefs.onsubmit=async e=>{
  e.preventDefault();if(!prefsActive()||fields.disabled)return;
  const n=++prefRev,out=$('gbPopupSettingsStatus');
  const selected=Object.fromEntries(keys.map(k=>[k,prefs.elements[k].checked]));
  fields.disabled=true;
  try{
   const result=await api('/api/workspace/gb-ai/popup-settings-save',selected);
   if(!prefsActive()||n!==prefRev)return;
   applyPrefs(result);fields.disabled=false;out.textContent='Preferences saved for this account.';
  }catch(_){
   if(!prefsActive()||n!==prefRev)return;
   await readPrefs();
   if(prefsActive()&&n+1===prefRev&&!fields.disabled)out.textContent='Save was not confirmed. Showing the current saved preferences.';
  }
 };
 function clearAdmin(){
  adminReset();$('quantAdmin').open=false;
  $('quantAdminRefresh').disabled=false;
 }
 async function savedOutcomes(q){
  const host=$('quantAdminScore');
  host.replaceChildren(node('h4','Saved GB AI outcomes'),node('p','Reading this account’s scorecard…'));
  try{
   const data=await api('/api/workspace/gb-ai/scorecard',undefined,q.signal);
   if(!q.active())return;
   const c=data?.counts,limits=data?.limitations,decimal=v=>typeof v==='string'&&/^-?\d{1,12}\.\d{4}$/.test(v);
   const names=['saved','pending','completed','active','cash','profitable_active','nonprofitable_active'];
   if(data?.scope!=='latest_100_saved'||data.execution_eligible!==false||data.point_in_time_verified!==false||
      typeof data.truncated!=='boolean'||typeof data.evaluated_at!=='string'||!Number.isFinite(Date.parse(data.evaluated_at))||
      !c||!names.every(k=>Number.isInteger(c[k])&&c[k]>=0&&c[k]<=100)||
      c.pending+c.completed!==c.saved||c.active+c.cash!==c.completed||
      c.profitable_active+c.nonprofitable_active!==c.active||
      (c.active?(!decimal(data.active_profit_rate_pct)||Number(data.active_profit_rate_pct)<0||
        Number(data.active_profit_rate_pct)>100||Math.abs(Number(data.active_profit_rate_pct)-100*c.profitable_active/c.active)>0.000051)
        :data.active_profit_rate_pct!==null)||
      (c.completed?(!decimal(data.mean_rule_return_pct)||!decimal(data.mean_excess_return_pp))
        :data.mean_rule_return_pct!==null||data.mean_excess_return_pp!==null)||
      !Array.isArray(limits)||limits.length>8||!limits.every(v=>typeof v==='string'&&v.length<=250))
    throw Error('Unexpected scorecard');
   host.replaceChildren(node('h4','Saved GB AI outcomes'),
    node('p','This signed-in account only. These outcomes are not AI prediction accuracy.'),
    node('p',c.saved+' saved · '+c.completed+' evaluated · '+c.pending+' awaiting later observations'+
     (data.truncated?' · limited to the latest 100':'')));
   if(c.completed)host.append(node('p',c.active+' active periods · '+c.cash+' cash periods · '+data.mean_rule_return_pct+
     '% mean rule return · '+data.mean_excess_return_pp+' percentage points vs benchmark'));
   if(c.active)host.append(node('p',c.profitable_active+' of '+c.active+' active periods profitable ('+data.active_profit_rate_pct+'%).'));
   if(!c.saved)host.append(node('p','No evaluated evidence yet: this account has not saved any GB AI outcomes.'));
   else if(!c.completed)host.append(node('p','No result yet: waiting for the required completed candles.'));
   const info=node('details','');
   info.append(node('summary','Evidence limits'),node('p','Evaluated at '+data.evaluated_at+'.'));
   for(const limit of limits)info.append(node('p',limit));
   host.append(info);
  }catch(_){if(q.active())host.replaceChildren(node('h4','Saved GB AI outcomes'),node('p','This account’s saved outcome summary is unavailable.'));}
 }
 async function health(){
  const q=ticket('health');if(!q)return;
  const out=$('quantAdminStatus'),checks=$('quantAdminChecks'),incidents=$('quantAdminIncidents'),reports=$('quantAdminReports'),button=$('quantAdminRefresh');
  button.disabled=true;checks.replaceChildren();incidents.replaceChildren();reports.replaceChildren();out.textContent='Reading recorded health…';
  const outcomes=savedOutcomes(q);
  try{
   const r=await api('/api/admin/guardian',undefined,q.signal);
   if(!q.active())return;
   if(typeof r.supervisor_state!=='string'||!Array.isArray(r.checks)||!Array.isArray(r.incidents)||
      !Number.isSafeInteger(r.pending_delivery)||r.pending_delivery<0)throw Error('Unexpected guardian status');
   out.textContent='Observer: '+r.supervisor_state.replaceAll('_',' ')+' · '+r.pending_delivery+' pending incident deliveries';
   checks.append(node('h4','Observer checks'));
   for(const x of r.checks.slice(0,50)){
    if(typeof x.check_id!=='string'||typeof x.state!=='string')continue;
    const ms=Number.isFinite(x.evidence?.latency_ms)&&x.evidence.latency_ms>=0?' · '+x.evidence.latency_ms+' ms check latency':'';
    checks.append(node('p',x.check_id.replaceAll('_',' ')+' · '+x.state+' · '+(x.sampled_at??'No stored sample')+ms));
   }
   if(checks.childElementCount===1)checks.append(node('p','No observer samples recorded.'));
   incidents.append(node('h4','Recorded incidents'));
   for(const x of r.incidents.slice(0,25)){
    if(typeof x.check_id!=='string'||typeof x.severity!=='string')continue;
    incidents.append(node('p',x.check_id.replaceAll('_',' ')+' · '+x.severity+' · '+(x.resolved_at?'Recovered':'Open')+' · '+(x.last_seen??'Unknown')));
   }
   if(incidents.childElementCount===1)incidents.append(node('p','No recorded incidents.'));
   reports.append(node('h4','Recorded observer reports'));
   for(const day of (Array.isArray(r.daily_reports)?r.daily_reports.slice(0,7):[]))
    if(/^\d{4}-\d{2}-\d{2}$/.test(day.report_day??''))reports.append(node('p',day.report_day+' · '+(day.delivered===true?'Delivered':'Recorded')));
   if(reports.childElementCount===1)reports.append(node('p','No recorded daily reports.'));
   reports.append(node('p','Full chart and page rendering time is not measured here.'));
   const input=await api('/api/admin/quant-lab/preload',undefined,q.signal).catch(()=>null);
   if(q.active()&&input?.scope==='this_process_last_hour'&&input.preload_inputs_only===true&&input.live_orders_enabled===false){
    const prep=node('section','');prep.append(node('h4','Background input preparation'));
    for(const [key,title] of [['instrument','Instrument Home and chart inputs'],['builder','Builder Library inputs']]){
     const group=input.groups?.[key];
     if(!group||![group.ready,group.not_ready].every(n=>Number.isInteger(n)&&n>=0&&n<=128))continue;
     if(group.ready&&Number.isFinite(group.average_ready_ms)&&group.average_ready_ms>=0)
      prep.append(node('p',title+' · '+group.average_ready_ms+' ms average across '+group.ready+' ready; '+group.not_ready+' not ready'));
     else prep.append(node('p',title+' · No ready samples; '+group.not_ready+' not ready'));
    }
    prep.append(node('p','Anonymous server preparation times for the last hour in this process. Not click or rendering timings. Resets on restart.'));
    reports.append(prep);
   }
  }catch(_){if(q.active())out.textContent='Recorded system health unavailable.';}
  finally{await outcomes;if(q.active())button.disabled=false;}
 }
 $('quantBrokerRefresh').onclick=brokers;
 $('quantAdminRefresh').onclick=health;
 $('quantAdmin').addEventListener('toggle',()=>{
  if(adminActive())showAdmin('health');
  else adminReset();
 });
 function clear(){
  profileRev++;prefRev++;clearRoute();clearEnrollment();clearAdmin();prefs.reset();fields.disabled=true;
  $('quantAdmin').hidden=true;$('quantBrokerRefresh').disabled=false;
  for(const id of ['quantProfileName','quantProfileRole','quantBrokerStatus','quantBrokerRows','gbPopupSettingsStatus'])$(id).replaceChildren();
 }
 return {
  bind(next){
   if(!next||next.uid!==session?.uid||next.role!==session?.role)clear();
   session=next;
   if(!next)return;
   $('quantProfileName').textContent=next.username;$('quantProfileRole').textContent='Role: '+next.role.replaceAll('_',' ');
   $('quantAdmin').hidden=next.role!=='owner';
  },
  show(page){if(page==='profile')brokers();else{profileRev++;clearRoute();clearEnrollment();}
   if(page==='settings')readPrefs();else{prefRev++;fields.disabled=true;clearAdmin();}}
 };
})();
"""


SCAN_BRIDGE_JS = r"""
const quantSession=(()=>{
 let epoch=0,principal=null,role=null,ready=false;
 const getOperations=new Set([
  'scans/library','strategies','holdings','watchlist','brokers','routing','trading/runs','trading/templates','quant-lab/startup','quant-lab/market-intelligence',
  'research/library','research/shares','research/chart/indicators','labs/layout','labs/projects','gb-ai/scorecard',
 ]);
 const postOperations=new Set([
  'scans/run','scans/history','scans/save','scans/archive','scans/strategy-setup',
  'notifications/list','notifications/mark','quant-lab/preload',
  'instrument/research','research','research/read','research/save','research/compare','backtest/coverage',
  'research/shares/create','research/shares/read','research/shares/revoke',
  'research/chart/calendar-studies','labs/catalog','labs/data','labs/engines','labs/evidence',
  'labs/projects/read','labs/projects/save','labs/projects/history','labs/projects/revision',
  'labs/projects/chart-preferences','labs/save','labs/options/catalog','labs/options/model','labs/options/risk',
  'strategies/save','strategies/import','strategies/archive','strategies/visibility','strategies/export',
  'strategies/review','routing','brokers/connect','brokers/enroll','holdings/save','holdings/delete','watchlist/add','watchlist/delete','trading/chart','trading/paper/preflight','trading/start','trading/paper/stop','gb-ai/popup-settings','gb-ai/popup-settings-save','labs/portfolio/import','labs/scenario','labs/scenario/board','labs/dataset','labs/financial-history',
  'labs/equation','labs/cost','labs/execution-quality','labs/sheet','labs/sheet/snapshot',
  'labs/sheet/import','labs/sheet/xlsx/import','labs/sheet/xlsx/export',
 ]);
 const routeBase='/api/workspace/';
 async function request(path,body,signal){
  const method=body===undefined?'GET':'POST', operation=path.startsWith(routeBase)?path.slice(routeBase.length):null;
  const target=path.split('?',1)[0];
  const ownerAdmin=role==='owner'&&(method==='GET'
    ? ['/api/admin/guardian','/api/admin/users','/api/admin/data-center','/api/admin/data-center/archive-dates','/api/admin/data-center/private-upstox-dates','/api/admin/data-center/scheduler','/api/admin/quant-lab/preload','/api/workspace/brokers/upstox-intake-status'].includes(target)
    : ['/api/admin/invites','/api/admin/data-center/scheduler'].includes(path));
  if(!principal||!ready||(!ownerAdmin&&!(method==='GET'?getOperations:postOperations).has(operation)))
    throw Error('This data connection is unavailable in the browser test.');
  const owner=principal,requestEpoch=epoch;
  const response=await fetch(path,{method,credentials:'same-origin',mode:'same-origin',cache:'no-store',
   redirect:'error',signal,headers:{'X-GB-Principal':owner,...(method==='POST'?{'Content-Type':'application/json'}:{})},
   ...(method==='POST'?{body:JSON.stringify(body)}:{})});
  if(requestEpoch!==epoch||owner!==principal||!ready)throw Error('Session changed');
  if(response.status===401){clearQuantSession();throw Error('Session changed');}
  const result=await response.json();
  if(requestEpoch!==epoch||owner!==principal||!ready)throw Error('Session changed');
  if(response.status===409&&result?.error==='profile_session_changed'){
   clearQuantSession('অ্যাকাউন্ট বদলেছে। আবার সাইন ইন করো।');throw Error('Session changed');
  }
  if(!response.ok||result?.error)throw Error(result?.error||'Stored workspace request unavailable');
  return result;
 }
 return {request,account:()=>principal,enable(uid,nextRole=null){if(uid!==principal||nextRole!==role)epoch++;principal=uid;role=nextRole;ready=!!uid;},suspend(){ready=false;epoch++;}};
})();
const quantWarm=(()=>{
 const cached=new Map();
 let timer=null,owner=null,generation=0;
 const name=(surface,selection)=>surface==='builder'?'builder':selection?.exchange+':'+selection?.symbol;
 const allowed=()=>!document.hidden&&gbQuantPage==='home'&&navigator.onLine!==false&&
      !navigator.connection?.saveData&&!['slow-2g','2g'].includes(navigator.connection?.effectiveType);
 const stop=()=>{
  generation++;owner=null;clearTimeout(timer);timer=null;
  for(const item of cached.values())item.abort.abort();
  cached.clear();
 };
 async function background(uid,seq,surface,selection){
  if(!allowed()||owner!==uid||generation!==seq||quantSession.account()!==uid)return;
  const key=name(surface,selection),abort=new AbortController(),slot={abort,value:null,expires:0};
  if(cached.has(key))return;
  cached.set(key,slot);
  const timeout=setTimeout(()=>abort.abort(),2800);
  try{
   const r=await quantSession.request('/api/workspace/quant-lab/preload',{surface,selection},abort.signal);
   if(owner!==uid||generation!==seq||cached.get(key)!==slot||abort.signal.aborted||r.surface!==surface||
      r.outcome!=='ready'||!r.data)return;
   if(surface==='builder'&&(!Array.isArray(r.data.items)||r.data.items.length>100))return;
   if(surface==='instrument'&&(r.data.exchange!==selection.exchange||r.data.symbol!==selection.symbol||
      r.data.live!==false||r.data.execution_eligible!==false||r.data.source!=='stored_yahoo_daily'||
      !Array.isArray(r.data.bars)||!r.data.bars.length||!r.data.instrument?.id))return;
   slot.value=r.data;slot.expires=performance.now()+45000;
  }catch(_){/* Foreground reads still use the existing API. */}
  finally{clearTimeout(timeout);if(!slot.value&&cached.get(key)===slot)cached.delete(key);}
 }
 function start(snapshot){
  stop();owner=snapshot.uid;
  if(!allowed())return;
  const uid=owner,seq=generation;
  const first=snapshot.watch.state==='available'?snapshot.watch.items[0]:null;
  // A background job is independent of a navigation click. If the user
  // leaves Home before it starts, cancel rather than label that click a warm.
  timer=setTimeout(async()=>{
   timer=null;
   if(first)await background(uid,seq,'instrument',first);
   if(allowed())await background(uid,seq,'builder',null);
  },1000);
 }
 function take(surface,selection=null){
  if(!owner||quantSession.account()!==owner||document.hidden)return null;
  const key=name(surface,selection),item=cached.get(key);
  if(!item)return null;
  cached.delete(key);
  if(!item.value||performance.now()>item.expires){item.abort.abort();return null;}
  return item.value;
 }
 return {start,stop,take};
})();

const quantResearch=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t);
 let epoch=0,principal=null;
 const scanRowActions=[['Research',r=>openQuantAnalysis(r,'daily')]];
 const api=quantSession.request,researchChart=renderResearchCloseChart;
 const researchViewActive=()=>!$('t-quant-analysis').hidden;
 const deskQuickGo=id=>{if(id==='advancedScreener')showQuantPage('scan',true);};
""" + ANALYSIS_JS.replace(
    "member.append(node('strong',m.exchange+' '+m.symbol))",
    "member.append(quantInstrumentLink(m,m.exchange+' · '+m.symbol))",
) + SCAN_JS.replace(
    "for(const v of scanColumns.map(k=>r[k]))tr.insertCell().textContent=v??'Unavailable';",
    "for(const k of scanColumns){const td=tr.insertCell();"
    "if(k==='symbol')td.append(quantInstrumentLink(r));else td.textContent=r[k]??'Unavailable';}",
) + r"""

 let fundRevision=0,fundAbort=null;
 const fundForm=$('quantFundForm'), fundStatus=$('quantFundStatus'), fundEvidence=$('quantFundEvidence');
 function resetFund(clearSelection=false){
  fundRevision++;fundAbort?.abort();fundAbort=null;fundStatus.textContent='';fundEvidence.replaceChildren();
  if(clearSelection)fundForm.reset();
 }
 const financialGroups=[
  ['Valuation',['info']],['Income statement',['income_stmt','quarterly_income_stmt']],
  ['Balance sheet',['balance_sheet','quarterly_balance_sheet']],['Cash flow',['cashflow','quarterly_cashflow']],
  ['Shareholding',['ownership']]
 ];
 function renderFinancialHistory(receipt){
  const report=receipt.report, latest=new Map(), sequence=[];
  for(const event of report.events){
   if(event.kind!=='acquisition')continue;
   if(!Array.isArray(event.references))throw Error('Invalid stored fact list');
   for(const f of event.references){
    if(!f||typeof f.metric!=='string'||typeof f.dataset!=='string'||typeof f.source!=='string'||
       typeof f.period!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(f.period)||
       !Number.isFinite(Date.parse(f.observed_at))||typeof f.value!=='string'||
       typeof f.version!=='string'||!/^[a-f0-9]{64}$/.test(f.version))throw Error('Invalid stored fact');
    const key=[f.dataset,f.metric,f.source,f.unit].join('\u0000'), prev=latest.get(key);
    if(!prev||f.period>prev.period||(f.period===prev.period&&Date.parse(f.observed_at)>Date.parse(prev.observed_at)))latest.set(key,f);
    sequence.push(f);
   }
  }
  const info=node('div','');info.className='card';
  info.append(h('h3',{},quantInstrumentLink(receipt,receipt.exchange+':'+receipt.symbol)),node('p','ISIN: '+(receipt.instrument.isin??'Unavailable')),
   node('p','Evidence cutoff: '+(receipt.through_day??'Latest stored')+' · snapshot '+receipt.evidence_sha256));
  fundEvidence.append(info);
  if(!sequence.length){fundEvidence.append(node('p','No stored financial or shareholding facts for this instrument and date.'));return;}
  for(const [title,datasets] of financialGroups){
   const panel=node('section','');panel.className='card';panel.append(node('h3',title));
   const latestRows=[...latest.values()].filter(f=>datasets.includes(f.dataset))
    .sort((a,b)=>a.dataset.localeCompare(b.dataset)||a.metric.localeCompare(b.metric));
   if(!latestRows.length)panel.append(node('p','No stored facts for this section.'));
   const headers=['Dataset','Metric','Value','Unit','Period end','Published date','Acquired at','Source'];
   const row=f=>[f.dataset,f.metric,f.value,f.unit,f.period,f.published_day,f.observed_at,f.source];
   labTable(panel,headers,latestRows.map(row));
   const history=sequence.filter(f=>datasets.includes(f.dataset))
    .sort((a,b)=>b.period.localeCompare(a.period)||Date.parse(b.observed_at)-Date.parse(a.observed_at));
   if(history.length){
    const extra=node('details','');extra.append(node('summary','Stored history · '+history.length+' observations'));
    extra.addEventListener('toggle',()=>{
     if(!extra.open||extra.childElementCount!==1)return;
     // Bound DOM size while retaining every returned observation via pages.
     const pageSize=32,list=node('div',''),nav=node('div',''),label=node('span','');
     const prev=node('button','Previous'),next=node('button','Next'); prev.type=next.type='button';
     let index=0;const draw=()=>{
      const start=index*pageSize;list.replaceChildren();
      labTable(list,headers,history.slice(start,start+pageSize).map(row));
      label.textContent=' '+(start+1)+'–'+Math.min(start+pageSize,history.length)+' of '+history.length+' ';
      prev.disabled=index===0;next.disabled=start+pageSize>=history.length;
     };
     prev.onclick=()=>{if(index){index--;draw();}};
     next.onclick=()=>{if((index+1)*pageSize<history.length){index++;draw();}};
     nav.append(prev,label,next);extra.append(nav,list);draw();
    });
    panel.append(extra);
   }
   fundEvidence.append(panel);
  }
  const evidence=node('details','');evidence.className='card';
  evidence.append(node('summary','Valuation bands and evidence limits'),node('p',report.method),
   node('p',receipt.truncated.length?receipt.truncated.length+' metrics have more stored revisions than this report includes.':'No returned metric exceeded the per-metric history limit.'));
  labTable(evidence,['Ratio','Positive sample','Lower quartile','Median','Upper quartile','Evidence limit'],
   report.bands.map(b=>[b.metric,b.positive_observations,b.low,b.median,b.high,b.reason??'Comparable sample']));
  fundEvidence.append(evidence);
 }
 fundForm.oninput=()=>resetFund();
 fundForm.onsubmit=async event=>{
  event.preventDefault();resetFund();
  const symbol=$('quantFundSymbol').value.trim().toUpperCase(), exchange=$('quantFundExchange').value,
        day=$('quantFundDay').value||null;
  if(!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(symbol)||!['NSE','BSE'].includes(exchange)){
   fundStatus.textContent='Enter the exact catalog symbol.';return;
  }
  const rev=fundRevision,abort=new AbortController();fundAbort=abort;
  fundStatus.textContent='Reading stored financial evidence…';
  try{
   const data=await api('/api/workspace/labs/financial-history',
    {member:{exchange,symbol,weight:'1'},...(day?{through_day:day}:{})},abort.signal);
   if(rev!==fundRevision)return;
   if(data.symbol!==symbol||data.exchange!==exchange||data.through_day!==day||data.snapshot_atomic!==true||data.live!==false||data.execution_eligible!==false||
      !data.instrument?.id||!/^[a-f0-9]{64}$/.test(data.evidence_sha256??'')||
      !Array.isArray(data.truncated)||!Array.isArray(data.report?.events)||!Array.isArray(data.report?.bands))
    throw Error('Invalid saved instrument evidence');
   renderFinancialHistory(data);fundStatus.textContent='Stored financial evidence · '+exchange+' '+symbol;
  }catch(error){
   if(rev===fundRevision){fundEvidence.replaceChildren();fundStatus.textContent=error.message==='not_found'
    ?'Instrument not found in this exchange catalog.':'Stored financial evidence unavailable: '+error.message;}
  }finally{if(rev===fundRevision)fundAbort=null;}
 };
 return {
  enable(uid){if(!uid||uid!==principal){epoch++;clearLab(true);resetFund(true);
    $('labDetailTitle').textContent='';$('labDetailBody').replaceChildren();
   }
   principal=uid;},
  suspend(){resetFund(true);if($('labDetail').open)$('labDetail').close();},
  show(page){
   $('workspace').hidden=page!=='scan';
   if(page!=='fund'&&fundAbort)resetFund();
   if($('labDetail').open)$('labDetail').close();
  },
  analyze({symbol,exchange},frame){
   $('labExchange').value=exchange;labSourceControls();
   $('labSymbol').value=symbol;$('labTimeframe').value=frame;labWindowControls();
   $('labForm').requestSubmit();
  },
  fundamentals(item){
   if(item){resetFund(true);$('quantFundSymbol').value=item.symbol;$('quantFundExchange').value=item.exchange;fundForm.requestSubmit();}
  },
  portfolioAnalysis(host,receipt){
   const sections=[['Performance','performance',true],['Allocation','allocation',false],
    ['Concentration','concentration',false],['Interval risk','correlation',false],['Stress scenarios','stress',false]];
   for(const [title,key,open] of sections){
    if(receipt.position_book.state!=='available'&&key!=='performance')break;
    const d=node('details','');d.className='card';d.open=open;d.append(node('summary',title));
    dockBookFill(d,key,receipt);host.append(d);
   }
  },
  resetSetupScan,refresh:refreshScanLibrary
 };
})();
const quantAppearance=(()=>{
 const key='gb_ui_prefs', defaults={theme:'amber',lang:'en',density:'cozy',workMode:'quick',colourIntensity:50};
 const choices={theme:['amber','emerald','cyan'],lang:['en','bn','hi'],density:['cozy','compact'],workMode:['space','quick']};
 const root=document.documentElement;
 const fields={lang:$('#quantLanguage'),density:$('#quantDensity'),workMode:$('#quantWorkMode')};
 const workLabels={en:['Work mode','Choose a one-line header or keep search and shortcuts visible across the app.'],bn:['কাজের মোড','এক লাইনের হেডার রাখো, অথবা সব পেজে সার্চ ও শর্টকাট সামনে রাখো।'],hi:['कार्य मोड','एक पंक्ति का हेडर चुनें या पूरे ऐप में खोज और शॉर्टकट खुले रखें।']};
 const theme=$('#quantTheme'),amount=$('#quantColourDensity'),amountOutput=$('#quantColourValue');
 const pastelLabels={
  en:['One palette at a time','Warm graphite','Forest graphite','Cool graphite','Colour intensity','Changes highlight, selected surfaces and background only. Profit and loss colours stay the same.'],
  bn:['একবারে একটি প্যালেট','উষ্ণ গ্রাফাইট','সবুজাভ গ্রাফাইট','শীতল গ্রাফাইট','রঙের ঘনত্ব','হাইলাইট, নির্বাচিত অংশ ও ব্যাকগ্রাউন্ডে প্রভাব পড়ে। লাভ-ক্ষতির রং বদলায় না।'],
  hi:['एक बार में एक पैलेट','गर्म ग्रेफ़ाइट','हरापन लिए ग्रेफ़ाइट','ठंडा ग्रेफ़ाइट','रंग की तीव्रता','केवल हाइलाइट, चुनी सतह और पृष्ठभूमि बदलती हैं। लाभ और हानि के रंग नहीं बदलते।']
 };
 const labels={
  en:['Settings','Theme & Language','Accent','Menu language','Layout density','Comfortable','Compact','Saved in this browser. Some app pages are not fully translated.','Reset appearance','Saved in this browser.','Applied for this session only.'],
  bn:['সেটিংস','থিম ও ভাষা','অ্যাকসেন্ট','মেনুর ভাষা','লেআউটের ঘনত্ব','আরামদায়ক','কমপ্যাক্ট','এই ব্রাউজারে সেভ হয়। সব পেজের অনুবাদ এখনও সম্পূর্ণ নয়।','আগের সেটিংস ফেরান','এই ব্রাউজারে সেভ হয়েছে।','শুধু এই সেশনে প্রয়োগ হয়েছে।'],
  hi:['सेटिंग्स','थीम और भाषा','एक्सेंट','मेनू की भाषा','लेआउट घनत्व','आरामदायक','कॉम्पैक्ट','इस ब्राउज़र में सहेजा जाता है। कुछ पेज पूरी तरह अनुवादित नहीं हैं।','दिखावट रीसेट करें','इस ब्राउज़र में सहेजा गया।','केवल इस सत्र में लागू हुआ।']
 };
 const pages={
  bn:{home:'ড্যাশবোর্ড',scan:'স্ক্যানার',mchart:'অ্যাডভান্সড চার্ট',intel:'বাজার বিশ্লেষণ',fund:'ফান্ডামেন্টালস','quant-labs':'রিসার্চ ওয়ার্কস্পেস','quant-analysis':'ইনস্ট্রুমেন্ট AI বিশ্লেষণ','quant-builder':'স্ট্র্যাটেজি বিল্ডার',res:'ব্যাকটেস্ট ফলাফল',pre:'স্ট্র্যাটেজি লাইব্রেরি','quant-compare':'পোর্টফোলিও তুলনা',paper:'পেপার / লাইভ',pf:'পোর্টফোলিও',pfa:'পোর্টফোলিও বিশ্লেষণ',alerts:'অ্যালার্ট',data:'ডেটা ম্যানেজার',profile:'প্রোফাইল',settings:'সেটিংস',menu:'মেনু'},
  hi:{home:'डैशबोर्ड',scan:'स्कैनर',mchart:'एडवांस्ड चार्ट',intel:'बाज़ार विश्लेषण',fund:'फ़ंडामेंटल','quant-labs':'रिसर्च वर्कस्पेस','quant-analysis':'इंस्ट्रूमेंट AI विश्लेषण','quant-builder':'स्ट्रैटेजी बिल्डर',res:'बैकटेस्ट नतीजे',pre:'स्ट्रैटेजी लाइब्रेरी','quant-compare':'पोर्टफ़ोलियो तुलना',paper:'पेपर / लाइव',pf:'पोर्टफ़ोलियो',pfa:'पोर्टफ़ोलियो विश्लेषण',alerts:'अलर्ट',data:'डेटा मैनेजर',profile:'प्रोफ़ाइल',settings:'सेटिंग्स',menu:'मेनू'}
 };
 function stored(){try{const x=JSON.parse(localStorage.getItem(key));return x&&typeof x==='object'&&!Array.isArray(x)?x:{}}catch(_){return {}}}
 const clean=raw=>({...Object.fromEntries(Object.keys(choices).map(k=>[k,choices[k].includes(raw[k])?raw[k]:defaults[k]])),
  colourIntensity:Number.isInteger(raw.colourIntensity)&&raw.colourIntensity>=0&&raw.colourIntensity<=100&&raw.colourIntensity%5===0?raw.colourIntensity:defaults.colourIntensity});
 function paint(n){
  const ratio=n/100;
  for(const [key,weight] of Object.entries({wash:4+12*ratio,edge:23+15*ratio,fill:32+68*ratio,pattern:3+9*ratio}))
   root.style.setProperty('--qt-'+key+'-mix',weight+'%');
  amountOutput.value=n+'%';
 }
 let value=clean(stored());
 function apply(){
  root.dataset.theme=value.theme;root.dataset.density=value.density;root.dataset.workMode=value.workMode;root.lang=value.lang;
  for(const k of Object.keys(fields))fields[k].value=value[k];
  for(const radio of theme.querySelectorAll('input'))radio.checked=radio.value===value.theme;
  amount.value=String(value.colourIntensity);paint(value.colourIntensity);
  ['quantThemeLabel','quantAmberCaption','quantEmeraldCaption','quantCyanCaption','quantColourDensityLabel','quantColourHint']
   .forEach((id,i)=>$('#'+id).textContent=pastelLabels[value.lang][i]);
  const t=labels[value.lang];
  ['quantSettingsHeading','quantAppearanceTitle','quantLanguageLabel','quantDensityLabel'].forEach((id,i)=>$('#'+id).textContent=t[[0,1,3,4][i]]);
  fields.density.options[0].textContent=t[5];fields.density.options[1].textContent=t[6];
  $('#quantAppearanceHint').textContent=t[7];$('#quantAppearanceReset').textContent=t[8];
  const work=workLabels[value.lang];$('#quantWorkModeLabel').textContent=work[0];$('#quantWorkModeHint').textContent=work[1];
 }
 function save(next){
  value=clean(next);apply();let index=9;
  try{localStorage.setItem(key,JSON.stringify({...stored(),...value}));}catch(_){index=10;}
  $('#quantAppearanceStatus').textContent=labels[value.lang][index];
  document.dispatchEvent(new Event('gb-appearance-changed'));
 }
 for(const [k,field] of Object.entries(fields))field.onchange=()=>save({...value,[k]:field.value});
 theme.onchange=e=>{if(e.target.checked&&choices.theme.includes(e.target.value))save({...value,theme:e.target.value});};
 amount.oninput=()=>paint(Number(amount.value));
 amount.onchange=()=>save({...value,colourIntensity:Number(amount.value)});
 $('#quantAppearanceReset').onclick=()=>save(defaults);
 apply();
 return {label:(page,fallback)=>pages[value.lang]?.[page]??fallback,lang:()=>value.lang,workMode:()=>value.workMode};
})();
const quantNavigation=(()=>{
 const quick={
  home:['scan','mchart','stock','quant-labs','sai'],
  scan:['stock','mchart','fund','quant-builder','quant-labs'],
  stock:['mchart','fund','quant-analysis','scan','sai'],
  mchart:['stock','quant-labs','sai','paper','pre'],
  intel:['scan','mchart','stock','fund','sai'],
  fund:['stock','mchart','quant-analysis','quant-labs','sai'],
  'quant-labs':['scan','mchart','sai','pre','pf'],
  'quant-analysis':['stock','mchart','fund','quant-labs','sai'],
  sai:['stock','mchart','quant-labs','quant-builder','res'],
  'quant-builder':['res','pre','mchart','paper','scan'],
  res:['quant-builder','pre','mchart','paper','data'],
  pre:['quant-builder','res','paper','mchart','scan'],
  paper:['pre','res','mchart','alerts','pf'],
  pf:['pfa','quant-labs','mchart','sai','profile'],
  pfa:['pf','stock','fund','mchart','quant-labs'],
  alerts:['paper','mchart','pf','profile','settings'],
  data:['scan','quant-builder','res','mchart','settings'],
  profile:['settings','pf','alerts','home'],
  settings:['profile','data','alerts','home']
 };
 const nav=$('#quantNav'),side=$('#side'),bar=$('#gbQuickBar'),tabs=$('#gbQuickTabs'),menu=$('#menubtn'),profile=$('#quantHeaderProfile');
 const desktop=window.matchMedia('(min-width:900px)');
 let enabled=false,active=null,desktopNames=false,mobileMenu=false;
 const icon=name=>h('span',{class:'quant-nav-icon',html:ic(name),'aria-hidden':'true'});
 for(const [page,[id,label,nameIcon]] of Object.entries(quantPages)){
  const button=$('#quantNav'+id);if(button){
   button.prepend(icon(nameIcon));button.setAttribute('aria-label',label);button.title=label;button.onclick=()=>go(page);
  }
 }
 const expanded=()=>side.hasAttribute('data-expanded');
 const toggleNames={
  en:['Show menu names','Hide menu names','Open menu','Close menu'],
  bn:['মেনুর নাম দেখাও','মেনুর নাম লুকাও','মেনু খোলো','মেনু বন্ধ করো'],
  hi:['मेनू के नाम दिखाएँ','मेनू के नाम छिपाएँ','मेनू खोलें','मेनू बंद करें']
 };
 function nameToggle(){
  const index=(desktop.matches?0:2)+Number(expanded());
  const message=(toggleNames[quantAppearance.lang()]||toggleNames.en)[index];
  menu.title=message;menu.setAttribute('aria-label',message);
 }
 function syncExpanded(){
  const on=enabled&&(desktop.matches?desktopNames:mobileMenu);
  side.toggleAttribute('data-expanded',on);
  menu.setAttribute('aria-expanded',String(on));
  nameToggle();
 }
 function showNames(value){
  if(desktop.matches)desktopNames=enabled&&value;
  else mobileMenu=enabled&&value;
  syncExpanded();
 }
 desktop.addEventListener('change',()=>{
  mobileMenu=false;
  if(!desktop.matches&&side.contains(document.activeElement))menu.focus({preventScroll:true});
  syncExpanded();
 });
 menu.replaceChildren(icon('menu'));
 profile.replaceChildren(icon('user'),h('span',{},'Profile'));
 profile.onclick=()=>go('profile');
 menu.onclick=()=>showNames(!expanded());
 document.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||!expanded())return;
  if(side.contains(document.activeElement))menu.focus({preventScroll:true});
  showNames(false);
 });
 document.addEventListener('pointerdown',event=>{
  if(expanded()&&!desktop.matches&&!side.contains(event.target)&&!menu.contains(event.target))showNames(false);
 });
 const topHeader=$('header.top');
 let headerPx=-1,headerFrame=0;
 function syncHeader(){
  headerFrame=0;
  const px=topHeader.offsetHeight;
  if(px===headerPx)return;
  headerPx=px;document.documentElement.style.setProperty('--gb-header-height',px+'px');
 }
 syncHeader();
 if(typeof ResizeObserver==='function')new ResizeObserver(()=>{
  if(!headerFrame)headerFrame=requestAnimationFrame(syncHeader);
 }).observe(topHeader);
 function go(page){
  if(!enabled||!Object.hasOwn(quantPages,page)||(page==='stock'&&!quantSelectedInstrument))return;
  if(!desktop.matches){
   if(side.contains(document.activeElement))menu.focus({preventScroll:true});
   showNames(false);
  }
  if(page==='mchart')openQuantChart();
  else if(page==='scan')showQuantPage(page,gbQuantPage!=='scan');
  else if(page==='stock')openQuantInstrument(quantSelectedInstrument);
  else if(page==='home'){
   showQuantPage(page);if(quantHomeDirty)bootQuantShell();
  }else showQuantPage(page);
 }
 function show(page){
  if(!enabled||!Object.hasOwn(quantPages,page))return;
  for(const [name,[id]] of Object.entries(quantPages)){
   const button=$('#quantNav'+id),selected=name===page;if(!button)continue;
   const label=quantAppearance.label(name,quantPages[name][1]);
   button.lastElementChild.textContent=label;button.title=label;button.setAttribute('aria-label',label);
   button.classList.toggle('on',selected);
   button.setAttribute('aria-pressed',String(selected));
   if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  }
  nameToggle();
  const profileLabel=quantAppearance.label('profile','Profile');
  profile.lastElementChild.textContent=profileLabel;profile.setAttribute('aria-label',profileLabel);
  if(page==='profile')profile.setAttribute('aria-current','page');else profile.removeAttribute('aria-current');
  const selected=quantSelectedInstrument;
  const signature=page+':'+quantAppearance.lang()+':'+(selected?selected.exchange+':'+selected.symbol:'');
  if(active===signature)return;
  active=signature;
  const context=page==='stock'&&selected?selected.symbol:quantAppearance.label(page,quantPages[page][1]);
  for(const id of ['gbQuickContext','quantFocusContext','quantFocusMobileContext'])$('#'+id).textContent=context;
  const destinations=new Set(quick[page].filter(target=>target!=='stock'||selected));
  for(const target of ['scan','quant-labs','sai','home','data'])
   if(destinations.size<quick[page].length&&target!==page)destinations.add(target);
  tabs.replaceChildren(...[...destinations].map(target=>{
   const name=target==='stock'?selected.symbol:quantAppearance.label(target,quantPages[target][1]);
   const button=h('button',{type:'button','data-quick-page':target},icon(quantPages[target][2]),h('span',{class:'quant-quick-label'},name));
   button.onclick=()=>{if(button.isConnected&&active===signature){go(target);if(enabled)tabs.querySelector('button')?.focus({preventScroll:true});}};
   return button;
  }));
  tabs.scrollLeft=0;
  const jump=$('#quantCommandJumpList');
  $('#quantCommandJumpLabel').textContent=({en:'Jump to',bn:'পেজে যাও',hi:'पृष्ठ पर जाएँ'})[quantAppearance.lang()];
  jump.replaceChildren(...[...destinations].map(target=>{
   const name=target==='stock'?selected.symbol:quantAppearance.label(target,quantPages[target][1]);
   const button=h('button',{type:'button','data-command-page':target},icon(quantPages[target][2]),h('span',{},name));
   button.onclick=()=>{if(button.isConnected&&active===signature){quantSearch.closeCommand(true);go(target);}};
   return button;
  }));
 }
 function enable(value){
  enabled=value;
  document.body.classList.toggle('quant-signed-in',value);
  side.hidden=nav.hidden=bar.hidden=menu.hidden=profile.hidden=!value;
  if(!value){active=null;desktopNames=mobileMenu=false;tabs.replaceChildren();$('#gbQuickContext').textContent='';}
  syncExpanded();
  quantSearch.enable(value);
 }
 document.addEventListener('gb-appearance-changed',()=>show(gbQuantPage));
 return {enable,show};
})();
const quantLibrary=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 let epoch=0,owner=null;
 const resetSetupScan=quantResearch.resetSetupScan;
 const selectSavedTradingRevision=row=>{showQuantPage('paper',false,true);quantPaper.fromLibrary(row);};
 const options={paper:true,openBuilder(row){showQuantPage('quant-builder');quantBuilder.openSavedInBuilder(row);},
  openResults(row){showQuantPage('res',false,true);quantBuilder.openSavedInResults(row);}};
 async function refreshTradingRuns(){
  if(!owner)return;
  const gen=epoch,seq=++libraryRevision;
  $('libraryRefresh').disabled=true;
  try{
   const result=await api('/api/workspace/strategies');
   if(gen!==epoch||seq!==libraryRevision)return;
   if(!Array.isArray(result.items))throw Error('Strategy Library unavailable');
   renderStrategyLibrary(result,[],options);
  }catch(e){if(gen===epoch&&seq===libraryRevision)$('libraryStatus').textContent=e.message;}
  finally{if(gen===epoch&&seq===libraryRevision)$('libraryRefresh').disabled=false;}
 }
""" + STRATEGY_LIBRARY_JS + r"""
 return {
  bind(uid){if(uid!==owner||!uid){owner=uid;epoch++;clearStrategyLibrary();}},
  show(page){if(page==='pre')refreshTradingRuns();}
 };
})();

const quantPortfolio=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 let epoch=0,owner=null;
 const onPortfolioContext=null,afterPortfolioChange=()=>{quantHomeDirty=true;};
 const msg=content=>{$('quantPortfolioNotice').textContent=content;};
 const instrumentLink=(item,gen)=>h('button',{class:'btn',type:'button',
    on:{click:()=>{if(gen===epoch&&!$('t-pf').hidden)openQuantInstrument(item);}}},item.exchange+' · '+item.symbol);
""" + PORTFOLIO_JS + r"""
 return {
  bind(uid){
   if(!uid||uid!==owner){
    epoch++;portfolioGeneration++;portfolioMutation=null;owner=uid;
    resetPortfolioEdit();$('watch').reset();clearPortfolioValuation();
    for(const id of ['holdings','watchlist','portfolioStatus','quantPortfolioNotice'])$(id).replaceChildren();
    $('portfolioRefresh').disabled=false;
   }
  },
  show(page){if(page==='pf')portfolioRefresh();}
 };
})();

const quantPortfolioAnalytics=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 const status=$('quantPfaStatus'),output=$('quantPfaResult'),form=$('quantPfaForm'),
  list=$('quantPfaHoldings'),reload=$('quantPfaRefresh'),submit=$('quantPfaRun'),
  benchmarkSymbol=$('quantPfaBenchmark'),benchmarkExchange=$('quantPfaExchange');
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const symbol=/^[A-Z0-9][A-Z0-9&._-]{0,39}$/, digest=/^[a-f0-9]{64}$/;
 const key=r=>r.exchange+':'+r.symbol, allowed=r=>r&&['NSE','BSE'].includes(r.exchange)&&symbol.test(r.symbol??'');
 let session=null, current=null, receiptRequest=null, rows=[], checks=[];
 const selected=()=>checks.filter(c=>c.input.checked).map(c=>c.item);
 function changed(note=''){
  receiptRequest?.abort();receiptRequest=null;output.replaceChildren();
  const length=selected().length;
  status.textContent=note||(length?length+' holdings selected.':'Select up to eight holdings.');
  submit.disabled=!session||current!==null||length<1||length>8;
 }
 function reset(){
  session=null;current?.abort();current=null;rows=[];checks=[];
  form.reset();list.replaceChildren();changed('');status.textContent='';reload.disabled=false;
 }
 async function refresh(){
  current?.abort();current=null;rows=[];checks=[];list.replaceChildren();changed('Reading your manual holdings…');
  const uid=quantSession.account(),request=new AbortController();if(!uid||session!==uid)return;
  current=request;reload.disabled=submit.disabled=true;
  const active=()=>current===request&&uid===session;
  try{
   const r=await api('/api/workspace/holdings',undefined,request.signal);
   if(!active())return;
   if(r.source!=='manual_unverified'||!Array.isArray(r.items)||r.items.length>100||
      !r.items.every(x=>allowed(x)&&uuid.test(x.id??'')&&Number.isSafeInteger(x.revision)&&x.revision>0)||
      new Set(r.items.map(key)).size!==r.items.length||new Set(r.items.map(x=>x.id)).size!==r.items.length)
    throw Error('Invalid manual holdings response');
   rows=r.items;
   checks=rows.map(item=>{
    const input=node('input','');input.type='checkbox';
    input.checked=rows.length<=8;input.onchange=()=>changed();
    const label=h('label',{},input,' '+key(item));list.append(label);
    return {input,item};
   });
   current=null;
   changed(!rows.length?'No manual holdings. Add one in Portfolio first.':
    r.truncated?'Only the first 100 holdings are shown. Select up to eight.':'');
  }catch(_){if(active()){current=null;changed('Could not read your manual holdings.');}}
  finally{if(session===uid&&current===null)reload.disabled=false;}
 }
 function matchingImport(r,picked){
  const ids=new Map(picked.map(x=>[x.id,x]));
  if(r?.source!=='manual_unverified'||r.live!==false||r.execution_eligible!==false||
     !digest.test(r.evidence_sha256??'')||!Array.isArray(r.holdings)||r.holdings.length!==ids.size||
     !Array.isArray(r.members)||r.members.length!==ids.size||!Array.isArray(r.book?.positions)||
     r.book.positions.length!==ids.size||r.book.cash!=='0'||r.book.scenarios?.length!==0)return false;
  const seen=new Set(),keys=new Set();
  for(const entry of r.holdings){
   if(!entry)return false;
   const row=ids.get(entry.holding_id);
   if(!row||key(row)!==key(entry)||row.revision!==entry.revision||seen.has(entry.holding_id))return false;
   seen.add(entry.holding_id);keys.add(key(entry));
  }
  return new Set(r.members.map(key)).size===keys.size&&r.members.every(m=>allowed(m)&&keys.has(key(m)))&&
   new Set(r.book.positions.map(x=>x.instrument)).size===keys.size&&r.book.positions.every(x=>keys.has(x.instrument));
 }
 function matchingBook(r,imported,benchmark){
  const expected=imported.book.positions,b=r?.position_book;
  if(!r||r.kind!=='portfolio'||r.live!==false||r.execution_eligible!==false||
     b?.live!==false||b.execution_eligible!==false||!digest.test(b.evidence_sha256??'')||
     !digest.test(b.input_sha256??'')||!Array.isArray(b.coverage)||b.coverage.length!==expected.length||
     b.book?.cash!=='0'||b.book.scenarios?.length!==0||b.book.positions?.length!==expected.length||
     !['available','missing_common_prices'].includes(b.state)||
     !b.coverage.every((c,i)=>c.instrument===expected[i].instrument&&c.position_defined===true)||
     !b.book.positions.every((p,i)=>p.instrument===expected[i].instrument&&p.quantity===expected[i].quantity&&
       p.entry_price===expected[i].entry_price&&p.sector===expected[i].sector))return false;
  const reference=b.benchmark?.reference;
  if(b.state!=='available')return reference==null&&b.valuation===null&&b.performance===null;
  return !!b.valuation&&!!b.performance&&(benchmark?
   allowed(reference)&&key(benchmark)===key(reference):reference==null);
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  const picked=selected(),uid=session;if(!uid||current||receiptRequest||picked.length<1||picked.length>8)return;
  const s=benchmarkSymbol.value.toUpperCase().trim(), benchmark=s?{exchange:benchmarkExchange.value,symbol:s}:null;
  if(benchmark&&!allowed(benchmark)){changed('Enter the exact stored benchmark symbol.');return;}
  const request=new AbortController();receiptRequest=request;submit.disabled=true;output.replaceChildren();
  const active=()=>session===uid&&receiptRequest===request;
  status.textContent='Checking selected holdings and stored daily prices…';
  try{
   const imported=await api('/api/workspace/labs/portfolio/import',{holding_ids:picked.map(x=>x.id)},request.signal);
   if(!active())return;
   if(!matchingImport(imported,picked))throw Error('The selected holdings changed. Refresh and select again.');
   const r=await api('/api/workspace/labs/data',{kind:'portfolio',members:imported.members,strategy:null,book:imported.book,
    ...(benchmark?{benchmark}:{})},request.signal);
   if(!active())return;
   if(!matchingBook(r,imported,benchmark))throw Error('Portfolio evidence did not match the selected holdings.');
   const result=node('div','');
   result.append(node('p','Selected manual holdings only. No broker positions, cash balance or trades were used.'));
   quantResearch.portfolioAnalysis(result,r);
   output.replaceChildren(result);
   status.textContent=r.position_book.state==='available'?
    'Stored analysis · '+r.position_book.common_days+' matching daily observations.':
    'No common stored price dates were available for these holdings.';
  }catch(e){if(active())status.textContent=e.message||'Portfolio evidence unavailable.';}
  finally{if(active()){receiptRequest=null;submit.disabled=false;}}
 };
 benchmarkSymbol.oninput=benchmarkExchange.onchange=()=>changed();
 reload.onclick=refresh;
 return {show(page){if(page==='pfa'){
  if(session!==quantSession.account()){reset();session=quantSession.account();refresh();}
 }else reset();}};
})();

const quantMarket=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 const root=$('quantMarketOutput'),status=$('quantMarketStatus'),reload=$('quantMarketRefresh');
 const iso=/^\d{4}-\d{2}-\d{2}$/;
 const symbol=/^[A-Z0-9][A-Z0-9&._-]{0,39}$/;
 let scope=null,request=null;
 function clear(){request?.abort();request=null;scope=null;root.replaceChildren();status.textContent='';reload.disabled=false;}
 function marketIndexes(spot){
  const snapshots=quantSpotRows(spot),grid=h('div',{class:'idx'});
  for(const row of spot){
   const key=row.instrument,last=snapshots.get(key), trace=row.recent_observations;
   if(!Array.isArray(trace)||trace.length>24||(last===null&&trace.length!==0)||
      (last!==null&&(trace.at(-1)?.at!==last.at||trace.at(-1)?.close!==last.close))||
      trace.some((x,i)=>!validQuantObservation(x)||(i>0&&trace[i-1].at>=x.at)))
    throw Error('Stored index observation sequence did not match.');
   const within=[];
   if(last){
    let next=Date.parse(last.at)+60000;
    for(const x of [...trace].reverse()){
     const at=Date.parse(x.at);
     if(x.at.slice(0,10)!==last.at.slice(0,10)||next-at!==60000)break;
     within.unshift(x);next=at;
    }
   }
   grid.append(h('article',{class:'card icard'},quantInstrumentLink({exchange:'INDEX',symbol:key},GB_HOME_INDEX_NAMES[key]),
    node('b',last?Number(last.close).toLocaleString('en-IN',{maximumFractionDigits:4}):'—'),
    node('small',last?'Upstox archive · '+last.at.slice(0,16).replace('T',' ')+' IST':'No stored observations'),
    ...(within.length>1?[miniSpark(within.map(x=>Number(x.close))),node('small','Last '+within.length+' contiguous observed minutes')]:[])));
  }
  return grid;
 }
 function marketBreadth(b){
  const out=h('section',{class:'card'},node('h3','NSE equity breadth · archived closes'));
  if(!b||!['calendar_unavailable','catalog_unavailable','scope_exceeds_limit','no_matching_closes','observed_sample'].includes(b.state))
   throw Error('Unexpected breadth receipt.');
  if(b.state==='calendar_unavailable'){
   out.append(node('p','Two reviewed open-session dates are not available in the recent central calendar.'));return out;
  }
  if(!iso.test(b.prior??'')||!iso.test(b.day??'')||b.prior>=b.day)throw Error('Unexpected breadth date range.');
  out.append(node('p','Reviewed dates: '+b.prior+' → '+b.day+' IST'));
  if(b.state==='catalog_unavailable'||b.state==='scope_exceeds_limit'){
   out.append(node('p',b.state==='scope_exceeds_limit'?'The cohort exceeds the verified query limit.':'No suitable dated NSE EQ catalog snapshot is available.'));
   return out;
  }
  const {catalog_count:total,matched,missing,advancing,declining,unchanged}=b;
  if(!iso.test(b.cohort_day??'')||![total,matched,missing,advancing,declining,unchanged].every(x=>Number.isInteger(x)&&x>=0&&x<=5000)||
     total<1||matched+missing!==total||advancing+declining+unchanged!==matched||
     (b.state==='observed_sample')!==(matched>0))throw Error('The breadth counts did not reconcile.');
  out.append(node('p','NSE EQ catalog '+b.cohort_day+' · '+matched+' of '+total+' symbols matched both dates · '+missing+' missing a close.'));
  if(!matched){out.append(node('p','No symbols had a matching Yahoo close on both exact dates.'));return out;}
  out.append(node('p',advancing+' advancing · '+declining+' declining · '+unchanged+' unchanged among matched symbols.'));
  const render=(title,values,max)=>{
   if(!Array.isArray(values)||values.length>Math.min(8,max)||
      values.some(x=>!symbol.test(x?.symbol??'')||!/^[-]?\d+(?:\.\d{4})$/.test(x.change_pct??'')))
    throw Error('Unexpected mover evidence.');
   if(!values.length)return;
   const card=h('section',{class:'card'},node('h4',title));
   for(const x of values){
    const button=node('button',x.symbol);button.type='button';button.className='btn';
    button.onclick=()=>{if(scope&&out.isConnected&&gbQuantPage==='intel')openQuantInstrument({exchange:'NSE',symbol:x.symbol});};
    card.append(h('div',{class:'rowl'},button,node('b',x.change_pct+'%')));
   }
   out.append(card);
  };
  render('Advancers',b.leaders,advancing);render('Decliners',b.laggards,declining);
  out.append(node('p','Stored Yahoo close changes for this matched sample only. No price-basis normalization, historical membership, or total returns.'));
  return out;
 }
 async function load(){
  if(!scope)return;
  request?.abort();const token=new AbortController();request=token;
  reload.disabled=true;status.textContent='Reading central archive…';root.replaceChildren();
  try{
   const r=await api('/api/workspace/quant-lab/market-intelligence',undefined,token.signal);
   if(token!==request)return;
   if(r.live!==false||r.execution_eligible!==false||r.snapshot_atomic!==false)throw Error('Unexpected market evidence scope.');
   root.replaceChildren(node('h3','Indian indices · stored observations'),marketIndexes(r.spot),marketBreadth(r.breadth));
   status.textContent='Central archive · not live quotes.';
  }catch(_){if(token===request)status.textContent='Market archive unavailable. Try refreshing.';}
  finally{if(token===request){request=null;reload.disabled=false;}}
 }
 reload.onclick=load;
 return {show(page){
  if(page!=='intel')clear();
  else if(!scope){scope=quantSession.account();if(scope)load();}
 }};
})();

const quantData=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 const choose=$('quantArchiveRevision'), status=$('quantArchiveStatus'), output=$('quantArchiveResult');
 const overview=$('quantDataOverview'), reload=$('quantDataRefresh'), form=$('quantArchiveForm');
 const inspect=form.querySelector('button'), uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/,
   hash=/^[a-f0-9]{64}$/, iso=/^\d{4}-\d{2}-\d{2}$/;
 let current=null,revisions=[],version=0,query=null;
 function forget(){
  ++version;current?.abort();query?.abort();current=query=null;revisions=[];
  choose.replaceChildren(new Option('Select a saved revision',''));choose.disabled=true;
  inspect.disabled=true;status.textContent='';output.replaceChildren();overview.replaceChildren();
 }
 function base(stock){
  const list=node('dl','');
  for(const [id,label] of Object.entries(GB_HOME_INDEX_NAMES)){
   const s=stock.spot.find(x=>x.instrument===id);
   const valid=s.state==='stored'&&iso.test(s.first??'')&&s.last===s.last_observation.at.slice(0,10)&&s.first<=s.last;
   list.append(node('dt',label),node('dd',valid?s.first+' to '+s.last+' IST · stored Upstox one-minute observations':'Stored date range unavailable'));
  }
  overview.replaceChildren(node('p','Date ranges show the first and last observed dates, not gap-free coverage or a live feed.'),list);
 }
 async function refresh(){
  forget();const v=version,abort=new AbortController();current=abort;
  reload.disabled=true;overview.textContent='Reading the server archive…';status.textContent='Reading saved strategy revisions…';
  const active=()=>v===version&&current===abort;
  await Promise.allSettled([
   api('/api/workspace/quant-lab/startup',undefined,abort.signal).then(data=>{
    if(!active())return;
    const identity=quantHomeSnapshot(data);
    if(identity.uid!==quantSession.account()||data.manual_download_required!==false)throw Error('Invalid server source');
    base(data);
   }).catch(()=>{if(active())overview.textContent='Stored index date ranges unavailable.';}),
   api('/api/workspace/strategies',undefined,abort.signal).then(data=>{
    if(!active())return;
    if(!Array.isArray(data.items)||data.items.length>100)throw Error('Invalid saved revisions');
    revisions=data.items.filter(x=>uuid.test(x.strategy_id??'')&&hash.test(x.snapshot_hash??'')
      &&typeof x.name==='string'&&Object.hasOwn(GB_HOME_INDEX_NAMES,x.instrument));
    choose.replaceChildren(new Option('Select a saved revision',''),...revisions.map((x,i)=>
      new Option(x.name+' · '+x.instrument+' · '+x.snapshot_hash.slice(0,8),String(i+1))));
    choose.disabled=!revisions.length;
    status.textContent=revisions.length?(data.truncated?'Choose from the 100 most recent saved revisions.':'Choose a saved revision.'):'No saved index strategy revisions for this account.';
   }).catch(()=>{if(active())status.textContent='Saved strategy revisions unavailable.';})
  ]);
  if(active()){current=null;reload.disabled=false;}
 }
 choose.onchange=()=>{query?.abort();query=null;inspect.disabled=!choose.value;output.replaceChildren();};
 form.onsubmit=async event=>{
  event.preventDefault();
  const activeRevision=revisions[Number(choose.value)-1];if(!activeRevision)return;
  query?.abort();const abort=new AbortController();query=abort;inspect.disabled=true;
  output.textContent='Checking the exact saved strategy against the server archive…';
  try{
   const {strategy_id,snapshot_hash,instrument}=activeRevision;
   const r=await api('/api/workspace/backtest/coverage',{strategy_id,snapshot_hash},abort.signal);
   if(query!==abort)return;
   if(r.strategy_id!==strategy_id||r.snapshot_hash!==snapshot_hash||r.instrument!==instrument||
      r.execution_eligible!==false||r.live_orders_enabled!==false||!iso.test(r.checked_first??'')||!iso.test(r.checked_last??''))
    throw Error('Archive receipt did not match the saved revision.');
   const headings=[node('h4',activeRevision.name+' · '+instrument),
    node('p','Checked: '+r.checked_first+' to '+r.checked_last+' IST')];
   if(r.state==='unavailable'){
    const reasons={saved_revision_outside_completed_archive_window:'The saved date window ends outside completed archived sessions.',
      exact_option_archive_proof_unavailable:'Exact option archive evidence is incomplete.',
      no_complete_exact_option_archive_in_checked_window:'No complete set of the required option sides was found.',
      saved_strategy_option_scope_unverified:'The saved option leg scope could not be verified.',
      no_reviewed_fully_covered_session:'No reviewed session has complete stored spot and option evidence.',
      saved_strategy_archive_fit_unverified:'The server could not verify that this strategy fits the available archive.'};
    headings.push(node('p','Verified trading days unavailable. '+(reasons[r.reason]??'Stored spot, option or calendar evidence is incomplete.')));
   }else{
    const names={upstox_spot:'Upstox index archive',legacy_gb_spot:'Legacy index archive',owner_private_upstox:'Personal Upstox index archive'};
    if(r.state!=='verified'||!Number.isInteger(r.max_days)||r.max_days<1||r.max_days>31||
       !hash.test(r.coverage_token??'')||!iso.test(r.through_date??'')||!Object.hasOwn(names,r.spot_source)||
       !Array.isArray(r.covered_dates)||r.covered_dates.length!==r.max_days||r.covered_dates.some(d=>!iso.test(d)))
      throw Error('Archive coverage cannot be verified.');
    headings.push(node('p',r.max_days+' verified trading days through '+r.through_date+' IST · '+names[r.spot_source]),
      node('p',r.covered_dates.join(' · ')));
   }
   headings.push(node('p','Coverage only. No file download, broker request, saved backtest report or order.'));
   output.replaceChildren(...headings);
  }catch(e){if(query===abort)output.textContent=e.message;}
  finally{if(query===abort){query=null;inspect.disabled=!choose.value;}}
 };
 reload.onclick=refresh;
 return {show(page){if(page==='data')refresh();else forget();}};
})();

""" + NOTICE_LINE_JS + r"""
const quantAlerts=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 const status=$('quantNoticeStatus'),host=$('quantNoticeRows'),reload=$('quantNoticeRefresh'),older=$('quantNoticeOlder');
 const id=/^\S{1,160}$/u, uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const time=new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'});
 let generation=0,request=null,busy=false,writing=false,cursor=null,active=false;
 const seen=new Set();
 function lock(value){
  reload.disabled=older.disabled=value;
  for(const item of host.querySelectorAll('button'))item.disabled=value;
 }
 function reset(){
  generation++;request?.abort();request=null;active=false;busy=writing=false;cursor=null;seen.clear();
  host.replaceChildren();status.textContent='';older.hidden=true;lock(false);
 }
 function valid(n){
  return n&&typeof n.event_id==='string'&&id.test(n.event_id)&&typeof n.message==='string'&&n.message.length<=2000&&
   ['strategy','order','system','market'].includes(n.category)&&['info','warning','critical'].includes(n.severity)&&
   ['paper','live','informational'].includes(n.execution_mode)&&
   (n.run_id===null||uuid.test(n.run_id??''))&&Number.isFinite(Date.parse(n.recorded_at))&&
   (n.read_at===null||Number.isFinite(Date.parse(n.read_at)));
 }
 function row(item,gen){
  const card=node('article','');card.className='card';
  const mark=node('button',item.read_at===null?'Mark read':'Mark unread');mark.type='button';
  card.append(node('strong',item.message),node('p',notificationSummary(item,time.format(new Date(item.recorded_at))+' IST')),mark);
  mark.onclick=async()=>{
   if(!active||gen!==generation||busy||writing)return;
   const read=item.read_at===null,controller=new AbortController();request=controller;writing=true;lock(true);
   try{
    const answer=await api('/api/workspace/notifications/mark',{event_id:item.event_id,read},controller.signal);
    if(!active||gen!==generation)return;
    if(answer.event_id!==item.event_id||(read?!Number.isFinite(Date.parse(answer.read_at)):answer.read_at!==null))
     throw Error('Unexpected alert acknowledgement.');
    writing=false;request=null;await load(false);
   }catch(_){if(active&&gen===generation){status.textContent='Read status was not confirmed. Refresh to check.';writing=false;request=null;lock(false);}}
  };
  if(item.run_id&&['paper','live'].includes(item.execution_mode)){
   const open=node('button','View related run');open.type='button';
   open.onclick=()=>{if(active&&gen===generation&&!busy&&!writing){showQuantPage('paper',false,true);quantPaper.fromAlert(item);}};
   card.append(open);
  }
  return card;
 }
 async function load(more=false){
  if(!active||busy||writing||(more&&!cursor))return;
  const n=generation, before=more?cursor:null,controller=new AbortController();request=controller;busy=true;
  lock(true);status.textContent='Reading private notifications…';
  try{
   const result=await api('/api/workspace/notifications/list',{before},controller.signal);
   if(!active||n!==generation)return;
   if(!Array.isArray(result.items)||result.items.length>50||!result.items.every(valid)||
      !Number.isSafeInteger(result.unread)||result.unread<0||
      (result.next!==null&&(!id.test(result.next)||result.next!==result.items.at(-1)?.event_id||result.next===before)))
    throw Error('Invalid alert history');
   if(!more){host.replaceChildren();seen.clear();quantPopup.takeNotices(result.items);}
   for(const item of result.items)if(!seen.has(item.event_id)){seen.add(item.event_id);host.append(row(item,n));}
   cursor=result.next;older.hidden=!cursor;
   status.textContent=seen.size?result.unread+' unread · '+seen.size+' shown':'No recorded notifications';
  }catch(_){if(active&&n===generation)status.textContent='Private notifications unavailable. Try refreshing.';}
  finally{if(active&&n===generation){busy=false;request=null;lock(false);}}
 }
 reload.onclick=()=>load(false);older.onclick=()=>load(true);
 return {show(page){if(page==='alerts'){if(!active){active=true;load(false);}}else reset();}};
})();
""" + PAPER_REVIEW_JS + ACCOUNT_JS + r"""
let gbQuantPage='home',quantSelectedInstrument=null,quantIndexSnapshot=null,quantInstrumentReport=null,quantInstrumentChart=null,quantInstrumentRev=0,quantChartRequest=0;
function quantCopilotContext(){
 if(!['stock','mchart'].includes(gbQuantPage)||!quantInstrumentReport?.instrument?.id)return null;
 const {exchange,symbol}=quantInstrumentReport;
 return {exchange,symbol};
}

""" + DIVERGENCE_JS + r"""
const quantPopup=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 const host=$('gbPopupAlert'),preview=$('gbAlertPreview'),actions=$('gbAlertActions'),text=$('gbAlertText');
 const panel=$('gbPanel'),fields=['urgent','market','analysis','screen_context'];
 const minutes=60000;
 const ignored=new Set();
 let owner=null,lastOwner=null,prefs=null,quiet=null,view=null,viewReport=null,cached=null;
 let selected=null,notices=[],timer=null,query=null,preferencesRev=0;
 function clearPreview(){
  selected=null;host.hidden=actions.hidden=true;
  if(text.textContent)text.textContent='';
  preview.setAttribute('aria-expanded','false');
 }
 function stop(forget=false){
  owner=null;prefs=null;quiet=null;view=null;viewReport=null;cached=null;notices=[];preferencesRev++;
  query?.abort();query=null;clearTimeout(timer);timer=null;clearPreview();
  if(forget){ignored.clear();lastOwner=null;}
 }
 function update(r){
  if(!owner||r?.execution_eligible!==false||r.critical_inbox_unchanged!==true||
    !r.settings||!fields.every(k=>typeof r.settings[k]==='boolean'))throw Error('Unexpected GB AI preview preferences');
  const q=r.quiet_hours;
  if(q!=null&&(![q.start_minute,q.end_minute].every(x=>Number.isInteger(x)&&x>=0&&x<1440)||q.start_minute===q.end_minute))
   throw Error('Unexpected quiet hours');
  preferencesRev++;prefs=r.settings;quiet=q??null;
  if(!prefs.analysis||!prefs.screen_context)cached=null;
  render();
 }
 function isQuiet(now){
  if(!quiet)return false;
  const t=Math.floor((now+19800000)/minutes)%1440,{start_minute:s,end_minute:e}=quiet;
  return s<e?s<=t&&t<e:t>=s||t<e;
 }
 function viewport(bits){
  const report=bits?quantInstrumentReport:null;
  if(view?.startMs===bits?.startMs&&view?.endMs===bits?.endMs&&viewReport===report)return;
  view=bits;viewReport=report;cached=null;render();
 }
 function chart(now){
  const report=quantInstrumentReport,context=quantCopilotContext();
  if(gbQuantPage!=='mchart'||!view||!report||viewReport!==report||!context)return null;
  const istDay=Math.floor((now+19800000)/86400000);
  if(cached?.report===report&&cached?.istDay===istDay)return cached.value;
  const v=gbStoredChartRsiDivergence(report,context,view,now);
  const value=v?{key:'rsi:'+v.instrumentId+':'+v.second.day+':'+v.direction,priority:1,report,scope:v,
    title:'সম্ভাব্য '+v.direction+' RSI divergence · '+v.exchange+':'+v.symbol+' · 1D'}:null;
  cached={report,istDay,value};return value;
 }
 function render(){
  if(!owner||document.hidden||!prefs||!panel.hidden){clearPreview();return;}
  const now=Date.now(),hush=isQuiet(now);
  const visible=notices.filter(n=>!ignored.has(n.key)&&now-n.stamp<=30*minutes&&
   (n.priority===3?prefs.urgent:prefs.market&&!hush));
  if(!hush&&prefs.screen_context&&prefs.analysis){
   const item=chart(now);if(item&&!ignored.has(item.key))visible.push(item);
  }
  const next=visible.sort((a,b)=>b.priority-a.priority||(b.stamp??0)-(a.stamp??0))[0]??null;
  if(!next){clearPreview();return;}
  if(next.key!==selected?.key){actions.hidden=true;preview.setAttribute('aria-expanded','false');}
  selected=next;host.hidden=false;host.dataset.urgent=String(next.priority===3);
  const title=(next.priority===3?'Urgent · ':'')+next.title;
  if(text.textContent!==title)text.textContent=title;
 }
 function takeNotices(items){
  if(!owner||!Array.isArray(items)||items.length>50)return;
  const now=Date.now();
  notices=items.flatMap(n=>{
   const stamp=Date.parse(n?.recorded_at);
   return n?.read_at===null&&typeof n.event_id==='string'&&/^\S{1,160}$/u.test(n.event_id)&&
    typeof n.message==='string'&&['strategy','order','system','market'].includes(n.category)&&
    Number.isFinite(stamp)&&stamp<=now+minutes&&now-stamp<=30*minutes&&(n.category==='market'||n.severity==='critical')
      ? [{key:'notice:'+n.event_id,priority:n.severity==='critical'?3:2,title:n.message.slice(0,230),
          stamp,recorded:n.recorded_at,category:n.category,severity:n.severity}] : [];
  });
  render();
 }
 async function check(){
  if(!owner||document.hidden||query)return;
  const uid=owner,current=new AbortController(),prefsVersion=preferencesRev;
  query=current;
  const active=()=>uid===owner&&query===current;
  try{
   const [pref,r]=await Promise.allSettled([
    api('/api/workspace/gb-ai/popup-settings',{},current.signal),
    api('/api/workspace/notifications/list',{before:null},current.signal)
   ]);
   if(!active())return;
   if(prefsVersion===preferencesRev){
    try{if(pref.status!=='fulfilled')throw Error();update(pref.value);}
    catch(_){prefs=null;clearPreview();}
   }
   if(r.status==='fulfilled')takeNotices(r.value.items);
   else{notices=[];render();}
  }finally{if(active()){query=null;timer=setTimeout(check,minutes);}}
 }
 function bind(uid){
  if(owner===uid)return;
  stop();
  if(lastOwner!==uid){ignored.clear();lastOwner=uid;}
  owner=uid;if(uid)void check();
 }
 function ignore(){
  if(!selected)return;
  if(ignored.size>=80)ignored.delete(ignored.values().next().value);
  ignored.add(selected.key);render();
 }
 preview.onclick=()=>{if(!selected)return;actions.hidden=!actions.hidden;preview.setAttribute('aria-expanded',String(!actions.hidden));};
 $('gbAlertIgnore').onclick=ignore;
 $('gbAlertChat').onclick=()=>$('gbLauncher').click();
 $('quantResearchAskAi').onclick=()=>$('gbLauncher').click();
 $('gbAlertSee').onclick=()=>{
  render();const item=selected;if(!item)return;
  ignore();
  if(item.report){
   const v=item.scope;if(item.report!==quantInstrumentReport||gbQuantPage!=='mchart')return;
   showQuantPage('quant-analysis');
   const block=$('quantPopupEvidence');
   block.replaceChildren(node('h3',item.title),
    node('p',v.direction==='bullish'?'দামের দ্বিতীয় low নিচে, কিন্তু RSI ওপরে।':'দামের দ্বিতীয় high ওপরে, কিন্তু RSI নিচে।'),
    node('p','প্রথম pivot '+v.first.day+' · ₹'+v.first.price+' · RSI '+v.first.rsi),
    node('p','দ্বিতীয় pivot '+v.second.day+' · ₹'+v.second.price+' · RSI '+v.second.rsi),
    node('p','Confirmed '+v.confirmedDay+' · Last closed observation '+v.asOfDay+' · '+v.indicator),
    node('p','Stored Yahoo daily candles. Not a live signal; confidence and accuracy are not calibrated.'));
   block.hidden=false;block.focus({preventScroll:true});return;
  }
  $('gbLauncher').click();
  if(!panel.hidden)$('gbResult').replaceChildren(node('h3',item.title),
    node('p','Saved '+item.category+' notification · '+item.severity+' · '+item.recorded),
    node('p','No orders were sent by this preview.'));
 };
 new MutationObserver(render).observe(panel,{attributes:true,attributeFilter:['hidden']});
 return {update,bind,stop,render,viewport,takeNotices};
})();

function clearQuantChart(){
 ++quantChartRequest;quantPopup.viewport(null);quantInstrumentChart?.dispose();quantInstrumentChart=null;$('#quantChartPlot').replaceChildren();
}
function clearQuantInstrument(clearSelection=true){
 ++quantInstrumentRev;quantInstrumentReport=null;clearQuantChart();
 for(const id of ['quantChartOpen','quantSwingOpen','quantLongOpen','quantFundOpen'])$('#'+id).disabled=true;$('#quantInstrumentData').replaceChildren();
 $('#quantInstrumentStatus').textContent='';$('#quantChartStatus').textContent='';
 if(clearSelection){quantSelectedInstrument=null;$('#quantInstrumentTitle').textContent='';}
}
function showQuantPage(page,loadLibrary=false,enteredWithRevision=false){
 if(!Object.hasOwn(quantPages,page))return;
 const changed=gbQuantPage!==page;
 if(gbQuantPage==='mchart'&&page!=='mchart')clearQuantChart();
 gbQuantPage=page;document.documentElement.dataset.quantPage=page;
 if(changed)quantSearch.dismiss();
 for(const id of Object.keys(quantPages))$('#t-'+id).hidden=page!==id;
 quantResearch.show(page);if(!enteredWithRevision||page!=='res')quantBuilder.show(page);
 quantLibrary.show(page);if(!enteredWithRevision||page!=='paper')quantPaper.show(page);quantAccount.show(page);quantPortfolio.show(page);quantPortfolioAnalytics.show(page);quantMarket.show(page);quantData.show(page);quantAlerts.show(page);quantPopup.render();
 const preview=$('#quantPopupEvidence');preview.replaceChildren();preview.hidden=true;
 quantNavigation.show(page);
 if(changed){
  $('main').scrollTo({top:0,behavior:'instant'});
  window.scrollTo({top:0,behavior:'instant'});
 }
 if(page==='scan'&&loadLibrary)quantResearch.refresh();
}
const quantSymbolPattern=/^[A-Z0-9][A-Z0-9&._-]{0,39}$/;
function quantValidInstrument(item){
 return !!item&&typeof item.symbol==='string'&&
  (item.exchange==='INDEX'?Object.hasOwn(GB_HOME_INDEX_NAMES,item.symbol):
   ['NSE','BSE'].includes(item.exchange)&&quantSymbolPattern.test(item.symbol));
}
const quantSearch=(()=>{
 const bindings=[],global=$('#gs'),slot=$('.gsearch'),command=$('#quantCommandToggle'),close=$('#quantCommandClose');
 const prefixes=/^[A-Z0-9][A-Z0-9&._ -]{1,39}$/;
 let enabled=false;
 function wire(input,exchanges,choose,{multi=false,global=false}={}){
  if(!input)return;
  const box=global?$('#gsr'):h('div',{class:'quant-suggest',hidden:true}),host=global?slot:h('div',{class:'quant-symbol-field'});
  if(!global){input.after(host);host.append(input,box);}
  const list=h('div',{id:'quant-options-'+bindings.length,role:'listbox','aria-label':'Stock Universe matches'});
  const note=h('div',{class:'quant-suggest-note',role:'status'});
  box.append(note,list);
  input.setAttribute('autocomplete','off');input.setAttribute('spellcheck','false');
  input.setAttribute('autocapitalize','off');input.setAttribute('role','combobox');
  input.setAttribute('aria-autocomplete','list');input.setAttribute('aria-controls',list.id);
  input.setAttribute('aria-expanded','false');input.setAttribute('maxlength',multi?'2049':'40');
  let seq=0,timer=null,abort=null,rows=[],picked=-1;
  const read=()=>{const parts=multi?input.value.split(','):[input.value];return parts.at(-1).trim().toUpperCase().replace(/ +/g,' ');};
  const shown=()=>enabled&&quantSession.account()&&input.isConnected&&!input.closest('[hidden]')&&
    !document.hidden&&document.activeElement===input;
  function dismiss(){
   ++seq;clearTimeout(timer);abort?.abort();abort=null;picked=-1;rows=[];
   box.hidden=true;note.textContent='';list.replaceChildren();
   input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');
  }
  function show(message){
   box.hidden=false;note.textContent=message;
   input.setAttribute('aria-expanded',String(rows.length>0));
  }
  function pick(index){
   const item=rows[index];
   if(!item||!shown())return;
   dismiss();
   if(global){input.value='';input.blur();}
   else if(multi){const parts=input.value.split(',');parts[parts.length-1]=item.symbol;
    input.value=parts.map(x=>x.trim()).join(', ');input.dispatchEvent(new Event('input',{bubbles:true}));dismiss();}
   else{input.value=item.symbol;input.dispatchEvent(new Event('input',{bubbles:true}));dismiss();}
   choose?.(item);
  }
  function syncSelection(){
   for(let i=0;i<list.children.length;i++)list.children[i].setAttribute('aria-selected',String(i===picked));
   if(picked<0)input.removeAttribute('aria-activedescendant');
   else{
    input.setAttribute('aria-activedescendant',list.children[picked].id);
    list.children[picked].scrollIntoView({block:'nearest'});
   }
  }
  function queue(){
   dismiss();
   if(!shown())return;
   const prefix=read(),markets=exchanges().filter(x=>['NSE','BSE'].includes(x));
   if(!prefixes.test(prefix)||(!markets.length&&!global))return;
   const seqNow=seq,uid=quantSession.account();
   timer=setTimeout(async()=>{
    if(!shown()||seqNow!==seq)return;
    const controller=new AbortController();abort=controller;
    try{
     const results=await Promise.allSettled(markets.map(exchange=>
      quantSession.request('/api/workspace/labs/catalog',{exchange,prefix},controller.signal)));
     if(!shown()||seqNow!==seq||uid!==quantSession.account())return;
     const matches=new Map();
     if(global)for(const [symbol,name] of Object.entries(GB_HOME_INDEX_NAMES)){
      if(symbol.startsWith(prefix)||name.startsWith(prefix))matches.set('INDEX:'+symbol,{symbol,name,exchange:'INDEX'});
     }
     let responsive=0;
     for(const [i,r] of results.entries()){
      if(r.status!=='fulfilled'||!Array.isArray(r.value?.items)||r.value.items.length>30)continue;
      responsive++;
      const market=markets[i];
      for(const item of r.value.items)if(quantValidInstrument(item)&&item.exchange===market){
       const name=typeof item.name==='string'&&item.name.length<=160?item.name:'';
       if(item.symbol.startsWith(prefix)||name.toUpperCase().startsWith(prefix))
        matches.set(market+':'+item.symbol,{symbol:item.symbol,exchange:market,name,archived:item.active===false});
      }
     }
     rows=[...matches.values()].sort((a,b)=>
      Number(b.symbol===prefix)-Number(a.symbol===prefix)||Number(b.symbol.startsWith(prefix))-Number(a.symbol.startsWith(prefix))||
      a.symbol.localeCompare(b.symbol)||a.exchange.localeCompare(b.exchange)).slice(0,8);
     for(const [index,row] of rows.entries()){
      const name=row.name&&row.name!==row.symbol?h('small',{},row.name):null;
      const option=h('div',{id:list.id+'-'+index,role:'option','aria-selected':'false'},
       h('span',{},h('b',{},row.symbol),name),h('span',{class:'quant-exchange'},row.exchange+(row.archived?' · Archive':'')));
      option.addEventListener('pointerdown',e=>e.preventDefault());
      option.onclick=()=>pick(index);list.append(option);
     }
     show(rows.length?(responsive===markets.length?'Stock Universe':'Partial catalog results'):
      (responsive?'No matching instrument':'Stock Universe unavailable'));
    }finally{if(abort===controller)abort=null;}
   },170);
  }
  input.addEventListener('input',queue);
  input.addEventListener('focus',queue);
  host.addEventListener('focusout',event=>{if(!host.contains(event.relatedTarget))dismiss();});
  input.addEventListener('keydown',event=>{
   if(event.key==='Escape'){if(!box.hidden){event.preventDefault();dismiss();}return;}
   if(!rows.length)return;
   if(event.key==='ArrowDown'||event.key==='ArrowUp'){
    event.preventDefault();
    picked=event.key==='ArrowDown'?(picked+1)%rows.length:(picked<=0?rows.length-1:picked-1);
    syncSelection();
   }else if(event.key==='Enter'&&(global||picked>=0)){
    event.preventDefault();const match=rows.findIndex(row=>row.symbol===read());
    if(picked>=0)pick(picked);else if(match>=0)pick(match);else pick(0);
   }
  });
  bindings.push({dismiss,reset:()=>{dismiss();if(global)input.value='';}});
  return queue;
 }
 wire(global,()=>['NSE','BSE'],openQuantInstrument,{global:true});
 for(const [input,exchange,multi] of [
  ['quantFundSymbol','quantFundExchange'],['labSymbol','labExchange'],
  ['labLeft','labLeftExchange'],['labRight','labRightExchange'],
  ['quantPfaBenchmark','quantPfaExchange'],['scanSymbols','scanExchange',true],
  ['#holding input[name=symbol]','#holding select[name=exchange]'],
  ['#watch input[name=symbol]','#watch select[name=exchange]']
 ]){
  const field=$(input.startsWith('#')?input:'#'+input),market=$(exchange.startsWith('#')?exchange:'#'+exchange);
  const refresh=wire(field,()=>[market?.value],null,{multi});
  market?.addEventListener('change',()=>refresh?.());
 }
 slot.querySelector('.gsi').innerHTML=ic('search');
 command.querySelector('.quant-command-icon').innerHTML=ic('search');
 close.innerHTML=ic('close');
 const inSpace=()=>quantAppearance.workMode()==='space';
 const commandOpen=()=>slot.hasAttribute('data-command-open');
 function syncCommand(){
  command.hidden=!enabled||!inSpace();
  slot.hidden=!enabled||(inSpace()&&!commandOpen());
  command.setAttribute('aria-expanded',String(enabled&&inSpace()&&commandOpen()));
 }
 function closeCommand(restore=false){
  if(!commandOpen())return;
  slot.removeAttribute('data-command-open');
  bindings[0]?.reset();
  syncCommand();
  if(restore&&!command.hidden)command.focus({preventScroll:true});
 }
 function openSearch(){
  if(!enabled||!quantSession.account()||document.hidden)return;
  if(inSpace()){slot.setAttribute('data-command-open','');syncCommand();}
  global.focus({preventScroll:true});
 }
 command.onclick=()=>commandOpen()?closeCommand(true):openSearch();
 close.onclick=()=>closeCommand(true);
 document.addEventListener('gb-appearance-changed',()=>{closeCommand();syncCommand();});
 document.addEventListener('pointerdown',event=>{
  if(commandOpen()&&!slot.contains(event.target)&&!command.contains(event.target))closeCommand();
 });
 global.setAttribute('aria-keyshortcuts','/');
 slot.append(h('kbd',{class:'quant-search-key','aria-hidden':'true'},'/'));
 document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&commandOpen()){event.preventDefault();closeCommand(true);return;}
  if(event.key!=='/'||event.defaultPrevented||event.isComposing||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||
     !enabled||!quantSession.account()||document.hidden||
     event.target?.closest?.('input,textarea,select,[contenteditable]:not([contenteditable=false]),[role=dialog]'))return;
  event.preventDefault();openSearch();
 });
 return {
  closeCommand,
  dismiss(){closeCommand();for(const b of bindings)b.dismiss();},
  enable(value){enabled=value;if(!value){closeCommand();for(const b of bindings)b.reset();}syncCommand();}
 };
})();
function quantInstrumentLink(item,label=item.symbol){
 return h('button',{type:'button',class:'quant-instrument-link',
  on:{click:()=>openQuantInstrument(item)}},label);
}
function openQuantInstrument(item){
 if(!quantSession.account()||!quantValidInstrument(item))return;
 const selection={exchange:item.exchange,symbol:item.symbol};
 // Reopen the selected summary without fetching again while its verified receipt is still bound.
 if(quantSelectedInstrument?.exchange===selection.exchange&&quantSelectedInstrument.symbol===selection.symbol&&
    quantInstrumentReport){
  showQuantPage('stock');return;
 }
 quantSelectedInstrument=selection;
 $('#quantInstrumentTitle').textContent=selection.exchange==='INDEX'?GB_HOME_INDEX_NAMES[selection.symbol]:selection.symbol;
 showQuantPage('stock');
 if(selection.exchange==='INDEX'){
  clearQuantInstrument(false);
  const bar=quantIndexSnapshot?.get(selection.symbol);
  $('#quantInstrumentStatus').textContent='Index · saved Upstox archive, not live';
  $('#quantInstrumentData').replaceChildren(h('article',{class:'card quant-instrument-quote'},
   h('strong',{},bar?'₹'+Number(bar.close).toLocaleString('en-IN'):'—'),
   h('p',{},bar?'Stored observation · '+bar.at.slice(0,16).replace('T',' ')+' IST':'Stored price unavailable')));
  $('#quantChartOpen').disabled=false;$('#quantSwingOpen').disabled=false;$('#quantLongOpen').disabled=false;
  return;
 }
 loadQuantInstrument(selection);
}
async function loadQuantInstrument(selection){
 clearQuantInstrument(false);
 const rev=quantInstrumentRev,status=$('#quantInstrumentStatus');
 status.textContent='Reading the stored instrument…';
 try{
  const data=quantWarm.take('instrument',selection)??await quantSession.request('/api/workspace/instrument/research',selection);
  if(rev!==quantInstrumentRev)return;
  if(data.symbol!==selection.symbol||data.exchange!==selection.exchange||
     data.source!=='stored_yahoo_daily'||data.live!==false||data.execution_eligible!==false||
     !Array.isArray(data.bars)||typeof data.status!=='string')throw Error('Invalid stored instrument evidence');
  const last=data.bars.at(-1),host=$('#quantInstrumentData');
  status.textContent=selection.exchange+' · '+selection.symbol+' · '+data.bars.length+' stored daily observations';
  if(data.instrument?.id)$('#quantFundOpen').disabled=false;
  if(!last||!data.instrument?.id){
   host.replaceChildren(gbUIState('unavailable','No exact catalog identity or daily observations were found.'));
   return;
  }
  quantInstrumentReport=data;
  host.replaceChildren(h('article',{class:'card'},
   h('p',{},'Catalog ISIN: '+(data.instrument.isin||'Unavailable')),
   h('strong',{},'₹'+last.close),h('p',{},'Stored close · '+last.day+' · acquired '+last.fetched_at),
   h('p',{},'Stored Yahoo daily data. This is not live, and session coverage or broker mapping was not verified.')));
  const fields=[['last_observation_change_pct','Last observed change %'],['change_5_observations_pct','5-observation return %'],
   ['change_20_observations_pct','20-observation return %'],['sma20','SMA 20'],['sma50','SMA 50'],['rsi14','RSI 14'],
   ['range20_low','Prior 20-observation low'],['range20_high','Prior 20-observation high'],['atr14','ATR 14']];
  host.append(panel('Technical research',h('div',{class:'list2'},fields.map(([key,label])=>
    h('div',{class:'rowl'},h('span',{},label),h('b',{},data.metrics?.[key]??'Unavailable'))))));
  for(const id of ['quantChartOpen','quantSwingOpen','quantLongOpen'])$('#'+id).disabled=false;
 }catch(e){if(rev===quantInstrumentRev)status.textContent=e.message;}
}
async function openQuantProviderIndexChart(symbol){
 showQuantPage('mchart');clearQuantChart();
 const request=quantChartRequest,host=$('#quantChartPlot'),status=$('#quantChartStatus');
 const current=()=>request===quantChartRequest&&gbQuantPage==='mchart'&&
  quantSelectedInstrument?.exchange==='INDEX'&&quantSelectedInstrument.symbol===symbol;
 const archive=h('button',{class:'btn',type:'button',on:{click:()=>{
  if(current())openQuantAnalysis({exchange:'INDEX',symbol},'daily');
 }}},'Open stored daily archive');
 const plot=h('div',{});host.append(archive,plot);
 status.textContent='Reading stored Upstox one-minute candles…';
 try{
  const r=await quantSession.request('/api/workspace/charts/index-provider-minutes',{symbol});
  if(!current())return;
  if(r.symbol!==symbol||r.exchange!=='INDEX'||r.source!=='stored_upstox_provider_final'||
     r.live!==false||r.execution_eligible!==false||!Array.isArray(r.chart_minutes)||r.chart_minutes.length>1440)
   throw Error('Invalid stored provider minutes');
  const messages={storage_unavailable:'Provider-minute storage is unavailable.',
   calendar_unreviewed:'No reviewed NSE session for today.',calendar_stale:'The NSE session evidence could not be verified.',
   session_closed:'NSE has a reviewed closure for today.',waiting_for_first_close:'No reviewed minute has closed yet.',
   provider_minutes_unavailable:'No verified Upstox minutes have been stored for today.',
   invalid_provider_evidence:'Stored Upstox minutes failed verification.'};
  if(!r.chart_minutes.length){status.textContent=messages[r.state]||'Stored minute chart unavailable.';return;}
  const coverage={stored_behind_expected:'Behind the latest closed minute',stored_with_gaps:'Minute gaps remain',
   stored_closed_minutes:'All reviewed closed minutes present at this check'};
  if(!Object.hasOwn(coverage,r.state)||!Number.isSafeInteger(r.closed_minutes_expected)||
     r.closed_minutes_expected<r.chart_minutes.length||typeof r.latest_ist!=='string')throw Error('Invalid stored coverage');
  quantInstrumentChart=new DeskCandleChart(plot);
  quantInstrumentChart.update({instrument:['INDEX',symbol,r.source],interval_seconds:60,stored_history:true,
   chart:{generation:r.trade_day,closed:r.chart_minutes,current:null}});
  if(!quantInstrumentChart.bars.length){status.textContent='The chart could not verify the stored minutes.';return;}
  status.textContent=symbol+' · '+r.chart_minutes.length+'/'+r.closed_minutes_expected+
   ' closed Upstox minutes · Last '+r.latest_ist.slice(0,16).replace('T',' ')+' IST · '+coverage[r.state]+' · Not live';
 }catch(error){if(current())status.textContent='Stored minute chart unavailable.';}
}
function openQuantChart(){
 const data=quantInstrumentReport,host=$('#quantChartPlot'),status=$('#quantChartStatus');
 if(quantSelectedInstrument?.exchange==='INDEX'){
  const symbol=quantSelectedInstrument.symbol;
  if(symbol==='BN'||symbol==='N50')return openQuantProviderIndexChart(symbol);
  openQuantAnalysis(quantSelectedInstrument,'daily');return;
 }
 showQuantPage('mchart');clearQuantChart();
 status.textContent='Select an instrument with stored history first.';
 if(!data)return;
 quantInstrumentChart=new DeskCandleChart(host);
 quantInstrumentChart.onStoredViewport=bits=>quantPopup.viewport(quantInstrumentChart?.replaySource?null:bits);
 quantInstrumentChart.updateStored(data);
 if(!quantInstrumentChart.bars.length){
  status.textContent='The chart could not verify these stored observations.';return;
 }
 status.textContent=data.exchange+' · '+data.symbol+' · '+data.bars.length+' stored daily observations · Not live';
}
function openQuantAnalysis(item,frame){
 if(!quantValidInstrument(item)||!['daily','weekly'].includes(frame))return;
 showQuantPage('quant-analysis');quantResearch.analyze(item,frame);
}
$('#quantChartOpen').onclick=openQuantChart;
$('#quantSwingOpen').onclick=()=>openQuantAnalysis(quantSelectedInstrument,'daily');
$('#quantLongOpen').onclick=()=>openQuantAnalysis(quantSelectedInstrument,'weekly');
$('#quantPfaPortfolio').onclick=()=>showQuantPage('pf');
$('#quantCopilotPrefs').onclick=()=>showQuantPage('settings');
$('#quantFundOpen').onclick=()=>{
 const item=quantSelectedInstrument;
 if(!quantValidInstrument(item)||item.exchange==='INDEX')return;
 showQuantPage('fund');quantResearch.fundamentals(item);
};
let authAttempt=0,authBusy=false,mustSignIn=false,logoutUnconfirmed=false;
function quantAuthView(){
 return new URLSearchParams(location.search).get('access')==='signup'?'signup':'login';
}
function syncQuantAuthView(focus=false){
 const signup=quantAuthView()==='signup';
 $('#quantLoginScreen').hidden=signup;$('#quantSignupScreen').hidden=!signup;
 const title=signup?'deskSignUpTitle':'deskSignInTitle';
 $('#auth').setAttribute('aria-labelledby',title);
 if(focus&&!$('#auth').hidden){
  window.scrollTo({top:0,behavior:'instant'});
  document.getElementById(title).focus({preventScroll:true});
 }
}
function navigateQuantAuth(view,replace=false){
 const url=new URL(location.href);
 if(view==='signup')url.searchParams.set('access','signup');else url.searchParams.delete('access');
 history[replace?'replaceState':'pushState'](null,'',url);
 syncQuantAuthView(true);
}
for(const link of document.querySelectorAll('[data-auth-view]'))link.addEventListener('click',event=>{
 if(event.button!==0||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return;
 event.preventDefault();
 if(authBusy)return;
 $('#'+quantAuthView()).elements.password.value='';
 if(quantAuthView()==='signup')$('#signup').elements.invite.value='';
 $('#quantAuthNotice').textContent='';
 navigateQuantAuth(link.dataset.authView);
});
window.addEventListener('popstate',()=>{
 if($('#auth').hidden)return;
 ++authAttempt;setAuthBusy(false);
 for(const id of ['login','signup'])$('#'+id).elements.password.value='';
 $('#signup').elements.invite.value='';$('#quantAuthNotice').textContent='';
 syncQuantAuthView(true);
});
function showQuantAuth(visible,notice=''){
 $('#auth').hidden=!visible;$('#quantAuthNotice').textContent=notice;
 if(visible)syncQuantAuthView();
 else{$('#login').reset();$('#signup').reset();}
}
function setAuthBusy(busy){
 authBusy=busy;
 for(const id of ['login','signup'])$('#'+id).querySelector('button[type=submit]').disabled=busy;
 $('#quantSignOut').disabled=busy;
 const retry=$('#quantRetrySignOut');if(retry)retry.disabled=busy;
}
async function canonicalAuth(action,body){
 if(!['login','signup','logout'].includes(action))throw Error('Invalid account action');
 const r=await fetch('/api/auth/'+action,{method:'POST',credentials:'same-origin',mode:'same-origin',
   cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(action==='logout'&&r.status===401)return {ok:true};
 const data=await r.json();
 if(!r.ok||data?.error)throw Object.assign(Error('Account request rejected'),{status:r.status});
 return data;
}
function suspendQuantSession(){
 quantNavigation.enable(false);$('#quantCopilot').hidden=true;$('#t-home').hidden=false;
 for(const tab of Object.keys(quantPages))if(tab!=='home')$('#t-'+tab).hidden=true;
 quantWarm.stop();quantSession.suspend();quantBuilder.suspend();clearQuantChart();
 quantResearch.suspend();quantResearch.show(null);quantPaper.show(null);quantAccount.show(null);quantPortfolioAnalytics.show(null);quantMarket.show(null);quantData.show(null);quantAlerts.show(null);quantPopup.stop();
 $('#quantPopupEvidence').replaceChildren();$('#quantPopupEvidence').hidden=true;
}
function clearStoredAccount(){
 quantPopup.stop(true);quantSession.enable(null);quantResearch.enable(null);quantBuilder.bind(null);quantLibrary.bind(null);quantPaper.bind(null);quantAccount.bind(null);quantPortfolio.bind(null);
 clearQuantInstrument();quantIndexSnapshot=null;gbQuantPage='home';$('#dinfo').replaceChildren();
}
function clearQuantSession(notice=''){
 gbHomeGeneration++;mustSignIn=true;suspendQuantSession();clearStoredAccount();
 $('#t-home').replaceChildren(ptitle('সাইন ইন দরকার','আগের অ্যাকাউন্ট দিয়ে সাইন ইন করো।'));
 showQuantAuth(!document.hidden,notice);
}
async function bootQuantShell(expected=null){
 if(logoutUnconfirmed){if(!authBusy&&!document.hidden)showLogoutRetry();return;}
 if(mustSignIn&&expected===null){clearQuantSession($('#quantAuthNotice').textContent);return;}
 suspendQuantSession();showQuantAuth(false);
 const generation=gbHomeGeneration+1;
 const snapshot=await bootQuantHome(expected);
 if(generation!==gbHomeGeneration||document.hidden)return;
 if(!snapshot){clearStoredAccount();return;}
 if(snapshot.uid!==quantSession.account()){clearQuantInstrument();gbQuantPage='home';}
 quantIndexSnapshot=snapshot.rows;
 quantSession.enable(snapshot.uid,snapshot.role);quantResearch.enable(snapshot.uid);quantBuilder.bind(snapshot);quantLibrary.bind(snapshot.uid);quantPaper.bind(snapshot.uid);quantAccount.bind(snapshot);quantPortfolio.bind(snapshot.uid);$('#quantCopilot').hidden=false;quantPopup.bind(snapshot.uid);
 quantNavigation.enable(true);
 if(gbQuantPage==='mchart')openQuantChart();else showQuantPage(gbQuantPage,gbQuantPage==='scan');
 quantWarm.start(snapshot);
}
for(const id of ['login','signup'])$('#'+id).onsubmit=async event=>{
 event.preventDefault();
 const form=event.currentTarget;
 if(authBusy||id!==quantAuthView()||form.closest('#auth').hidden||document.hidden)return;
 const attempt=++authAttempt,fields=new FormData(form);
 form.elements.password.value='';
 if(id==='signup')form.elements.invite.value='';
 setAuthBusy(true);$('#quantAuthNotice').textContent='অ্যাকাউন্ট যাচাই চলছে…';
 try{
  const body=Object.fromEntries(fields);
  if(id==='login')body.remember_me=fields.has('remember_me');
  const data=await canonicalAuth(id,body);
  if(attempt!==authAttempt||document.hidden)return;
  form.reset();
  if(id==='signup'){
   navigateQuantAuth('login',true);
   $('#login').elements.username.value=fields.get('username');
   $('#quantAuthNotice').textContent='অ্যাকাউন্ট তৈরি হয়েছে। এখন সাইন ইন করো।';
  }else{
   if(typeof data.uid!=='string'||!data.uid)throw Error('Invalid sign-in result');
   mustSignIn=false;await bootQuantShell(data.uid);
  }
 }catch(e){
  if(attempt===authAttempt&&!document.hidden){
   $('#quantAuthNotice').textContent=e.status===429?'একটু পরে আবার চেষ্টা করো।':
    id==='login'?'সাইন ইন হয়নি। ইউজারনেম ও পাসওয়ার্ড দেখে আবার চেষ্টা করো।':
    'অ্যাকাউন্ট তৈরি হয়নি। আমন্ত্রণের তথ্য দেখে আবার চেষ্টা করো।';
  }
 }finally{if(attempt===authAttempt)setAuthBusy(false);}
};
const quantAuthInfo=$('#quantAuthInfo');
for(const opener of document.querySelectorAll('[data-quant-auth-info]')){
 opener.onclick=()=>{
  const kind=opener.dataset.quantAuthInfo;
  if(!['recovery','about','privacy','terms'].includes(kind))return;
  for(const item of quantAuthInfo.querySelectorAll('[data-auth-article]'))
   item.hidden=item.dataset.authArticle!==kind;
  $('#quantAuthInfoTitle').textContent=opener.textContent.trim();
  quantAuthInfo.showModal();
 };
}
$('#quantAuthInfoClose').onclick=()=>quantAuthInfo.close();
function showLogoutRetry(){
 const retry=h('button',{id:'quantRetrySignOut',type:'button',class:'btn'},'Retry sign out');
 retry.onclick=()=>signOut(true);
 $('#t-home').replaceChildren(ptitle('সাইন আউট নিশ্চিত হয়নি','নেটওয়ার্ক ফিরে এলে আবার চেষ্টা করো।'),retry);
}
async function signOut(retry=false){
 if(authBusy||document.hidden||(retry?!logoutUnconfirmed:logoutUnconfirmed||$('#t-profile').hidden))return;
 const attempt=++authAttempt;
 logoutUnconfirmed=true;mustSignIn=true;gbHomeGeneration++;
 suspendQuantSession();clearStoredAccount();showQuantAuth(false);setAuthBusy(true);
 $('#t-home').replaceChildren(ptitle('সাইন আউট','সেশন বন্ধ করা হচ্ছে…'));
 try{
  const result=await canonicalAuth('logout',{});
  if(result.ok!==true)throw Error('Sign-out not confirmed');
  logoutUnconfirmed=false;clearQuantSession();
 }catch(_){
  if(!document.hidden)showLogoutRetry();
 }finally{if(attempt===authAttempt)setAuthBusy(false);}
}
$('#quantSignOut').onclick=()=>signOut();
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){
  gbHomeGeneration++;
  if(!logoutUnconfirmed){authAttempt++;setAuthBusy(false);$('#t-home').replaceChildren();}
  suspendQuantSession();showQuantAuth(false);$('#dinfo').replaceChildren();
 }else bootQuantShell();
});
window.addEventListener('pageshow',e=>{if(e.persisted)bootQuantShell();});
bootQuantShell();
"""

RAIL_CSS = r"""
:root {--gb-rail-width:54px}
@media(min-width:900px){:root {--gb-rail-width:60px}}
body.quant-signed-in main {
 margin-inline-start:calc(var(--gb-rail-width) + 10px);width:auto;min-width:0;
 padding-bottom:calc(24px + env(safe-area-inset-bottom))
}
@media(min-width:900px) {
 body.quant-signed-in:has(#side[data-expanded]) main {margin-inline-start:240px}
 body.quant-signed-in:has(#side[data-expanded]) #t-quant-builder .quant-builder-runbar {inset-inline-start:244px}
}
body.quant-signed-in #side {
 display:block;position:fixed;z-index:42;inset:auto;
 top:calc(var(--gb-header-height,108px) + 8px);inset-inline-start:4px;
 bottom:max(8px,env(safe-area-inset-bottom));width:var(--gb-rail-width);
 box-sizing:border-box;overflow-x:hidden;overflow-y:auto;overscroll-behavior:contain;
 scrollbar-width:none;border:1px solid var(--qt-border);border-radius:11px;
 background:var(--qt-surface);padding:4px;margin:0
}
body.quant-signed-in #side[data-expanded] {
 width:min(228px,80vw);box-shadow:10px 12px 28px #0007
}
body.quant-signed-in #side #quantNav {display:block;margin:0;padding:0}
#side #quantNav [role=group]+[role=group] {
 border-top:1px solid var(--qt-border);margin-top:4px;padding-top:4px
}
#side #quantNav .ni {
 position:relative;display:flex;align-items:center;justify-content:center;
 min-width:44px;width:100%;min-height:44px;padding:4px;margin:0;gap:0
}
#side #quantNav .ni .quant-nav-icon {display:grid;place-items:center;flex:0 0 24px}
#side #quantNav .ni .quant-nav-icon svg {width:20px;height:20px}
#side:not([data-expanded]) #quantNav :is(.ngrp,.ni>span:last-child) {display:none}
#side[data-expanded] #quantNav .ngrp {display:block;padding:6px 8px}
#side[data-expanded] #quantNav .ni {justify-content:flex-start;gap:8px;text-align:start;padding-inline:8px}
#side[data-expanded] #quantNav .ni>span:last-child {display:block;white-space:normal;overflow-wrap:anywhere}
#side #quantNav .ni[aria-current=page] {background:var(--qt-active);color:var(--qt-focus)}
header.top #menubtn:not([hidden]) {
 display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px
}
header.top #menubtn[aria-expanded=true] {background:var(--qt-active);border-color:var(--qt-active-border)}
/* Primary pages scroll independently. The last group anchors to the rail bottom. */
body.quant-signed-in #side {overflow:hidden}
body.quant-signed-in #side #quantNav {display:flex;flex-direction:column;height:100%;min-height:0}
#side .quant-nav-primary {min-height:0;flex:1 1 auto;overflow:auto;overflow-x:hidden;scrollbar-width:none}
#side #quantNav .quant-nav-personal {
 flex:0 0 auto;max-height:58%;overflow:auto;overflow-x:hidden;scrollbar-width:none;
 border-top:1px solid var(--qt-border);padding-top:4px;margin-top:4px
}
header.top #quantHeaderProfile:not([hidden]) {
 display:inline-flex;align-items:center;justify-content:center;gap:.38rem;order:8;
 min-height:44px;min-width:44px;margin:0;padding:.35rem .65rem;
 font-size:12px;color:var(--qt-text);background:var(--qt-raised);border-color:var(--qt-border);box-shadow:none
}
header.top #quantHeaderProfile[aria-current=page] {
 background:var(--qt-active);color:var(--qt-focus);border-color:var(--qt-active-border)
}
#quantHeaderProfile .quant-nav-icon {display:grid;place-items:center}
#quantHeaderProfile svg {width:17px;height:17px}
#t-profile .quant-profile-session {border-color:var(--qt-workbench-edge)}
#t-profile .quant-profile-session .btn.danger {min-height:44px;color:var(--qt-down)}
header.top .tagl {display:none}
header.top .quant-wordmark {
 position:relative;box-sizing:border-box;isolation:isolate;min-width:0;max-width:25rem;
 min-height:50px;display:flex;align-items:center;gap:9px;padding:4px 14px 4px 5px;
 border:1px solid var(--qt-border);border-radius:11px;
 background-image:linear-gradient(100deg,#0c1419fd 0%,#0c1419ed 60%,#0a1a24b8 100%),var(--qt-studio-photo);
 background-position:center,right 23% center;background-size:cover,cover
}
header.top .quant-wordmark::after {
 content:"";position:absolute;inset:auto 9px 0;height:1px;pointer-events:none;
 background:linear-gradient(90deg,var(--qt-brand),#5fb9ff64 38%,transparent 84%);opacity:.66
}
header.top .quant-wordmark .logo {
 flex:0 0 38px;width:38px;height:38px;border-radius:8px;
 border:1px solid var(--qt-green-edge);box-shadow:none
}
header.top .quant-wordmark h1 {
 margin:0;font:800 clamp(.8rem,2.5vw,1.11rem)/1.07 var(--qt-font-display);letter-spacing:.095em;
 color:var(--qt-text);white-space:nowrap
}
header.top .quant-wordmark h1 span {color:var(--qt-focus)}
header.top .quant-wordmark .sub1 {font-size:9px;line-height:1.2;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
@media(max-width:899px){
 header.top #quantHeaderProfile:not([hidden]) {order:0;margin-inline-start:auto}
 body.quant-signed-in #side:not([data-expanded]) {display:none}
 body.quant-signed-in main {margin-inline-start:0}
 body.quant-signed-in #t-quant-builder .quant-builder-runbar {inset-inline-start:8px}
}
@media(max-width:390px){
 header.top #quantHeaderProfile:not([hidden]) {padding-inline:.45rem}
 header.top .quant-wordmark {gap:6px;padding-inline-end:6px}
}
#t-quant-builder .quant-builder-runbar {inset-inline-start:calc(var(--gb-rail-width) + 14px)}
/* Never transform an ancestor of fixed controls during page entry. */
html:has(body.quant-signed-in) {scroll-behavior:auto;overscroll-behavior:none;overflow-x:clip;scrollbar-gutter:stable}
body.quant-signed-in {isolation:isolate}
body.quant-signed-in > main::before {display:none}

body.quant-signed-in main>section[id^="t-"]:not([hidden]) {animation:none;transform:none}
body.quant-signed-in header.top {
 backdrop-filter:none;-webkit-backdrop-filter:none;background:var(--qt-surface)
}
/* A touch swipe must scroll the workspace, not the browser document.
   Keep the header, rail and bottom actions outside that scrolling layer. */
@media (pointer:coarse), (max-width:799px) {
 html:has(body.quant-signed-in) {overflow:hidden;scrollbar-gutter:auto}
 :root[data-quant-page] body.quant-signed-in > #quantLabBackdrop {height:100svh}
 body.quant-signed-in {
  position:fixed;inset:0 0 auto;height:100vh;height:100svh;display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr);overflow:hidden
 }
 body.quant-signed-in > header.top {grid-row:1;min-width:0;position:relative;top:auto}
 body.quant-signed-in > main {
  grid-row:2;min-height:0;max-width:none;overflow:auto;overscroll-behavior-y:contain;
  box-sizing:border-box;width:calc(100% - var(--gb-touch-rail,0px));margin-inline-start:var(--gb-touch-rail,0px);
  overflow-x:hidden;overflow-anchor:none;scroll-padding-bottom:calc(72px + env(safe-area-inset-bottom))
 }
 @media(min-width:900px){body.quant-signed-in {--gb-touch-rail:calc(var(--gb-rail-width) + 10px)}}
 @media(min-width:900px){body.quant-signed-in:has(#side[data-expanded]){--gb-touch-rail:240px}}
 body.quant-signed-in :is(main,header.top,#side) .btn:active {transform:none}
 body.quant-signed-in main :is(.card,.st,.kpi,.icard) {transition:none}
}

#quantCopilot #gbLauncher {bottom:max(10px,env(safe-area-inset-bottom))}
#quantCopilot #gbPopupAlert {bottom:calc(max(10px,env(safe-area-inset-bottom)) + 52px)}
#quantCopilot #gbPanel {bottom:max(10px,env(safe-area-inset-bottom));max-height:calc(100dvh - 24px)}
:root[data-quant-page=quant-builder] #quantCopilot #gbLauncher {
 bottom:calc(max(10px,env(safe-area-inset-bottom)) + 61px)
}
:root[data-quant-page=quant-builder] #quantCopilot #gbPopupAlert {
 bottom:calc(max(10px,env(safe-area-inset-bottom)) + 111px)
}
"""


COMMAND_HEADER_CSS = r"""
/* Independently align branding, the search well, and the rightmost account action. */
header.top.quant-command-header {
 display:grid;align-items:center;box-sizing:border-box;width:100%;
 grid-template-columns:44px minmax(0,clamp(176px,21vw,280px)) minmax(0,1fr) auto;
 grid-template-areas:"menu brand search profile" "shortcuts shortcuts shortcuts shortcuts";
 gap:8px 12px;padding:9px clamp(10px,1.55vw,22px) 6px;
 background:var(--qt-surface);box-shadow:none;overflow:visible
}
header.top.quant-command-header #menubtn {grid-area:menu;justify-self:start}
header.top.quant-command-header .quant-wordmark {
 grid-area:brand;width:100%;min-height:44px;padding-block:3px
}
header.top.quant-command-header .quant-wordmark .logo {width:34px;height:34px;flex-basis:34px}
header.top.quant-command-header #quantHeaderProfile:not([hidden]) {
 grid-area:profile;justify-self:end;margin:0;min-height:44px
}
header.top.quant-command-header #dinfo {
 position:absolute;width:1px;height:1px;margin:0;padding:0;overflow:hidden;clip-path:inset(50%)
}
header.top.quant-command-header .gsearch:not([hidden]) {
 grid-area:search;justify-self:center;position:relative;min-width:0;width:min(100%,500px);margin:0
}
header.top.quant-command-header #gs {
 box-sizing:border-box;width:100%;min-height:44px;height:44px;padding:0 43px 0 39px;
 background:var(--qt-bg);color:var(--qt-text);font-size:14px;font-family:var(--qt-font-body);
 border:1px solid var(--qt-border);border-radius:10px;box-shadow:inset 0 1px 2px #0003
}
header.top.quant-command-header #gs:focus-visible {
 outline:2px solid var(--qt-focus);outline-offset:1px;border-color:var(--qt-active-border)
}
header.top.quant-command-header .gsi {
 position:absolute;top:50%;left:12px;transform:translateY(-50%);z-index:1;
 display:grid;place-items:center;color:var(--qt-dim)
}
header.top.quant-command-header .gsi svg {width:17px;height:17px}
header.top.quant-command-header .quant-search-key {
 position:absolute;right:10px;top:50%;transform:translateY(-50%);display:grid;place-items:center;
 width:21px;height:21px;border:1px solid var(--qt-border);border-radius:5px;
 background:var(--qt-raised);color:var(--qt-dim);font:600 12px var(--qt-font-numeric);pointer-events:none
}
/* A place marker and flat links, rather than one outlined rectangle per link. */
header.top.quant-command-header #gbQuickBar:not([hidden]) {
 grid-area:shortcuts;display:flex;align-items:center;min-width:0;width:100%;
 gap:8px;margin:0;padding:1px 0 0;border:0;border-top:1px solid var(--qt-border);
 border-radius:0;background:transparent;box-shadow:none
}
header.top.quant-command-header #gbQuickContext {
 display:flex;gap:6px;align-items:center;min-height:42px;min-width:0;max-width:29%;
 margin:0;padding:0 8px 0 0;overflow:hidden;text-overflow:ellipsis;
 color:var(--qt-focus);font:700 .77rem var(--qt-font-body);white-space:nowrap
}
header.top.quant-command-header #gbQuickContext::before {
 content:"";width:5px;height:5px;flex:0 0 5px;border-radius:50%;background:var(--qt-fill)
}
header.top.quant-command-header #gbQuickTabs {
 min-width:0;display:flex;align-items:center;gap:2px;border-inline-start:1px solid var(--qt-border);
 padding-inline-start:5px;overscroll-behavior-inline:contain;scrollbar-width:none
}
header.top.quant-command-header #gbQuickTabs::-webkit-scrollbar {display:none}
header.top.quant-command-header #gbQuickTabs>button {
 display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:44px;padding:0 10px;
 color:var(--qt-text);background:none;border:1px solid transparent;border-radius:7px;
 box-shadow:none;font:600 .77rem var(--qt-font-body);white-space:nowrap
}
header.top.quant-command-header #gbQuickTabs>button:is(:hover,:focus-visible) {
 color:var(--qt-focus);background:var(--qt-active);border-color:var(--qt-active-border)
}
header.top.quant-command-header #gbQuickTabs .quant-nav-icon {display:grid;place-items:center;color:var(--qt-dim)}
header.top.quant-command-header #gbQuickTabs .quant-nav-icon svg {width:15px;height:15px}
@media(max-width:899px) {
 header.top.quant-command-header {
  grid-template-columns:44px minmax(0,1fr) auto;
  grid-template-areas:"menu brand profile" "search search search" "shortcuts shortcuts shortcuts";
  gap:7px 8px;padding:8px 10px 4px
 }
 header.top.quant-command-header .gsearch:not([hidden]) {width:100%}
 header.top.quant-command-header .quant-search-key {display:none}
 header.top.quant-command-header #gs {padding-right:12px;font-size:16px}
 header.top.quant-command-header #gbQuickContext {max-width:36%;padding-inline-end:2px;font-size:.74rem}
 header.top.quant-command-header #gbQuickTabs>button {padding-inline:8px}
}
"""


WORK_MODE_CSS = r"""
.quant-work-mode-settings {
 display:grid;gap:.32rem;max-width:31rem;padding:.8rem 0 0;border-top:1px solid var(--qt-border);margin-top:.8rem
}
.quant-work-mode-settings select {min-height:44px;font-size:16px}
#quantWorkModeHint {color:var(--qt-dim);font-size:.8rem;margin:.12rem 0}
#quantCommandToggle[hidden],#quantFocusContext,#quantFocusMobileContext,#quantCommandClose,#quantCommandJump {display:none}
:root[data-work-mode=space] body.quant-signed-in header.top.quant-command-header {
 grid-template-columns:44px minmax(140px,230px) minmax(0,1fr) auto auto;
 grid-template-areas:"menu brand context command profile";padding-block:7px;gap:8px 12px
}
:root[data-work-mode=space] header.top.quant-command-header #gbQuickBar {display:none!important}
:root[data-work-mode=space] body.quant-signed-in #quantFocusContext {
 display:block;grid-area:context;padding:0 0 0 12px;border-inline-start:1px solid var(--qt-border);
 white-space:nowrap;min-width:0;overflow:hidden;text-overflow:ellipsis;
 color:var(--qt-focus);font:700 .85rem var(--qt-font-display)
}
#quantCommandToggle:not([hidden]) {
 grid-area:command;display:inline-flex;align-items:center;justify-content:center;gap:8px;
 min-height:44px;min-width:44px;margin:0;border-radius:9px;padding:0 .6rem;
 color:var(--qt-text);background:var(--qt-bg);border-color:var(--qt-border);box-shadow:none
}
#quantCommandToggle .quant-command-icon {display:grid;place-items:center;color:var(--qt-focus)}
#quantCommandToggle svg,#quantCommandClose svg {width:18px;height:18px}
#quantCommandToggle kbd {font:600 .7rem var(--qt-font-numeric);color:var(--qt-dim)}
#quantCommandToggle[aria-expanded=true] {background:var(--qt-active);border-color:var(--qt-active-border)}
:root[data-work-mode=space] header.top.quant-command-header #quantGlobalSearch[data-command-open]:not([hidden]) {
 position:fixed;inset:auto;top:calc(var(--gb-header-height,58px) + 8px);inset-inline-end:10px;
 grid-area:auto;z-index:70;width:min(480px,calc(100vw - 20px));box-sizing:border-box;padding:10px;
 border:1px solid var(--qt-active-border);border-radius:14px;background:var(--qt-surface);box-shadow:0 12px 30px #000a;
 max-height:calc(100dvh - var(--gb-header-height,58px) - 28px);overflow:auto;overscroll-behavior:contain
}
#quantGlobalSearch[data-command-open] .gsi {top:32px;left:23px}
header.top.quant-command-header #quantGlobalSearch[data-command-open] #gs {
 padding-inline-end:48px
}
#quantGlobalSearch[data-command-open] .quant-search-key {display:none}
#quantGlobalSearch[data-command-open] #quantCommandClose {
 display:grid;place-items:center;position:absolute;right:11px;top:11px;min-width:42px;min-height:42px;
 background:transparent;color:var(--qt-text);border:0;border-radius:8px
}
#quantGlobalSearch[data-command-open] #gsr:not([hidden]) {position:static;width:100%;margin-top:5px;max-height:13rem;box-shadow:none}
#quantGlobalSearch[data-command-open] #quantCommandJump {display:block;padding:.65rem .15rem .12rem}
#quantCommandJumpLabel {font:700 .69rem var(--qt-font-label);letter-spacing:.1em;text-transform:uppercase;color:var(--qt-dim);padding:0 .35rem .2rem}
#quantCommandJumpList button {
 display:flex;align-items:center;gap:.55rem;width:100%;min-height:44px;padding:.25rem .42rem;
 color:var(--qt-text);background:none;border:1px solid transparent;border-radius:7px;
 text-align:start;font:600 .83rem var(--qt-font-body);overflow-wrap:anywhere
}
#quantCommandJumpList button .quant-nav-icon {flex:none;display:grid;place-items:center}
#quantCommandJumpList button svg {width:17px;height:17px;color:var(--qt-focus)}
#quantCommandJumpList button:is(:hover,:focus-visible) {background:var(--qt-active);border-color:var(--qt-active-border)}
@media(max-width:899px) {
 :root[data-work-mode=space] body.quant-signed-in header.top.quant-command-header {
  grid-template-columns:44px minmax(0,1fr) 44px 44px;
  grid-template-areas:"menu brand command profile";gap:6px;padding-inline:8px
 }
 :root[data-work-mode=space] header.top.quant-command-header #quantHeaderProfile:not([hidden]) {padding:0}
 :root[data-work-mode=space] #quantHeaderProfile>span:last-child,
 :root[data-work-mode=space] #quantCommandToggle :is(.quant-command-label,kbd),
 :root[data-work-mode=space] body.quant-signed-in #quantFocusContext,
 :root[data-work-mode=space] body.quant-signed-in header.top .quant-wordmark .sub1 {display:none}
 :root[data-work-mode=space] body.quant-signed-in #quantFocusMobileContext {
  display:block;color:var(--qt-focus);font:650 .76rem var(--qt-font-display);margin-top:2px;
  max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis
 }
}
"""


BRAND_CSS = """
/* Paint-only introduction; the normal startup request proceeds in parallel. */
#splash.quant-intro{flex-direction:column;gap:12px;padding:20px;box-sizing:border-box;
 pointer-events:none;animation:quant-intro-exit 1.3s linear both;transition:none}
#splash.quant-intro i{width:min(54vw,232px);flex:none;animation:none;
 filter:drop-shadow(0 0 14px #24df6148)}
#splash .quant-intro-advice{margin:0;color:#ebfff2;font:700 clamp(1rem,4.8vw,1.35rem)/1.6 var(--qt-font-body,system-ui);
 text-align:center;animation:quant-intro-write .62s .12s ease-out both}
@keyframes quant-intro-write {from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
@keyframes quant-intro-exit {0%,82%{opacity:1;visibility:visible}100%{opacity:0;visibility:hidden}}
@media(prefers-reduced-motion:reduce){
 #splash.quant-intro{display:none;animation:none}
 #splash .quant-intro-advice{animation:none}
}

header.top .quant-wordmark .logo{overflow:hidden}
.quant-brand-bull{display:block;width:100%;height:100%;object-fit:cover}
/* Keep branding secondary to the form on the signed-out screen. */
body:not(.quant-signed-in) header.top.quant-command-header {
 display:flex;justify-content:space-between;align-items:center;gap:12px;
 padding:9px clamp(12px,4vw,32px);min-height:58px;
 background:var(--qt-surface);border-bottom:1px solid var(--qt-border);box-shadow:none
}
body:not(.quant-signed-in) header.top.quant-command-header .quant-wordmark {
 width:auto;min-height:0;padding:0;max-width:none;border:0;border-radius:0;
 background:none;box-shadow:none
}
body:not(.quant-signed-in) header.top .quant-wordmark::after {display:none}
body:not(.quant-signed-in) header.top .quant-wordmark .logo {border-color:var(--qt-border)}
body:not(.quant-signed-in) header.top .quant-wordmark h1 span {color:var(--qt-brand)}
.quant-auth-mode {display:none}
body:not(.quant-signed-in) .quant-auth-mode {display:block;flex:none;color:var(--qt-dim);
 font-size:.62rem;font-weight:700;letter-spacing:.09em;border:1px solid var(--qt-border);
 padding:5px 8px;border-radius:99px;text-transform:uppercase}
main:has(> #auth:not([hidden])) > :is(#t-home,#quantBuildMark) {display:none}
/* Auth-only surfaces: the backdrop never participates in document flow. */
body:not(.quant-signed-in) main:has(> #auth:not([hidden])) {
 position:relative;isolation:isolate;box-sizing:border-box;max-width:none;
 padding:0 clamp(16px,4vw,70px) max(14px,env(safe-area-inset-bottom))
}
body:not(.quant-signed-in) main:has(> #auth:not([hidden]))::before {display:none}
#auth:not([hidden]) {
 position:static;display:flex;flex-direction:column;box-sizing:border-box;
 animation:none;transform:none;width:100%;max-width:1180px;min-height:calc(100svh - 68px);
 margin:0 auto;padding:0;overflow:visible;border:0;border-radius:0;background:none;box-shadow:none
}
#auth:not([hidden])::before,#auth:not([hidden])::after {display:none}
.quant-auth-scene {
 position:fixed;inset:0;overflow:hidden;z-index:-1;pointer-events:none;
 background:#060d15;
 background-image:linear-gradient(90deg,#03090edb,#05111bc9 56%,#050a10ef),var(--qt-studio-photo);
 background-size:cover;background-position:center
}
.quant-auth-layout {flex:1;display:grid;grid-template-columns:minmax(0,1.3fr) minmax(300px,.84fr);
 align-items:center;gap:clamp(20px,5vw,78px);padding:clamp(20px,6svh,64px) 0}
.quant-auth-story {min-width:0;max-width:660px;position:relative}
.quant-auth-story h2 {max-width:13ch;font-size:clamp(1.9rem,4.4vw,3.9rem);line-height:1.05;
 margin:0;color:#edf5fa;letter-spacing:-.049em}
.quant-auth-story p:not(.quant-auth-kicker) {color:#adc0ce;margin:12px 0 22px;font-size:.92rem;line-height:1.5}
.quant-auth-plot {position:relative;isolation:isolate;overflow:hidden;
 background:#091522d1;border:1px solid #41556573;border-radius:16px}
.quant-auth-spectrum {display:block;width:100%;height:auto;aspect-ratio:720 / 270}
.quant-auth-spectrum .q-grid {fill:none;stroke:#9cc5e31a;stroke-width:1}
.quant-auth-spectrum .q-up {color:#58d9a3}
.quant-auth-spectrum .q-down {color:#f1798f}
.quant-auth-spectrum .q-candle path {stroke:currentColor;stroke-width:1.5}
.quant-auth-spectrum .q-candle rect {fill:currentColor}
.quant-auth-spectrum .q-volume {fill:currentColor;opacity:.22}
.quant-auth-spectrum .q-candle {animation:quant-auth-candle 180ms ease-out both;animation-delay:var(--q-delay,0ms)}
.quant-auth-spectrum .q-average {fill:none;stroke:#69c9ff;stroke-width:2;stroke-linecap:round;
 stroke-dasharray:1;stroke-dashoffset:0;animation:quant-auth-average 180ms linear both;animation-delay:var(--q-delay,0ms)}
.quant-auth-spectrum .q-slow {stroke:#dcb4ff;opacity:.7;stroke-width:1.4}
@keyframes quant-auth-candle {from{opacity:0}to{opacity:1}}
@keyframes quant-auth-average {from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
.quant-auth-legend {display:flex;flex-wrap:wrap;align-items:center;gap:7px 16px;padding:9px 12px;border-top:1px solid #94bed123;
 color:#b6c9d6;font:600 .67rem var(--qt-font-body,system-ui)}
.quant-auth-legend .q-key {color:#8cd8ff}
.quant-auth-legend .q-key-slow {color:#e2c3ff}
#auth .quant-auth-body {position:relative;justify-self:end;box-sizing:border-box;width:min(100%,420px);min-width:0;
 padding:clamp(20px,3vw,34px);border:1px solid #5a887580;border-radius:20px;
 background:color-mix(in srgb,var(--qt-surface) 96%,transparent);box-shadow:0 20px 60px #0006}
#auth .quant-auth-body [hidden]{display:none!important}
#auth .quant-auth-kicker {margin:0 0 7px;color:var(--qt-brand);font-size:.69rem;font-weight:750;letter-spacing:.13em;text-transform:uppercase}
#auth .quant-auth-caption {margin:6px 0 18px;color:var(--qt-dim);font-size:.87rem;line-height:1.45}
#auth :is(#deskSignInTitle,#deskSignUpTitle) {margin:0;color:var(--qt-text);font-size:clamp(1.55rem,4vw,1.95rem);outline:none}
#auth #quantAuthNotice {margin:.7rem 0;font-size:.84rem}
#auth #quantAuthNotice:empty {display:none}
#auth .quant-auth-disclosure {margin:0;color:var(--qt-dim);font-size:.7rem;text-align:center}
#auth :is(button,input) {min-height:46px;border-radius:10px}
#auth input {background:#080f17de}
#auth .quant-auth-options {display:flex;align-items:center;justify-content:space-between;gap:5px 12px;flex-wrap:wrap}
#auth .quant-auth-options label {display:flex;align-items:center;gap:8px;min-height:44px}
#auth .quant-auth-options input {width:17px;height:17px;min-height:0;margin:0;accent-color:var(--qt-focus)}
#auth :is(.quant-auth-options,.quant-auth-footer) button:not(.quant-auth-close) {
 display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:4px 6px;
 background:transparent;border:0;color:var(--qt-dim);font:650 .78rem var(--qt-font-body,system-ui)
}
#auth :is(.quant-auth-options,.quant-auth-footer) button:hover:not(.quant-auth-close) {
 background:transparent;color:var(--qt-focus);text-decoration:underline
}
#auth .quant-auth-alternate {display:flex;align-items:center;justify-content:space-between;gap:2px 12px;flex-wrap:wrap;
 padding-top:8px;margin-top:13px;border-top:1px solid var(--qt-border);color:var(--qt-dim);font-size:.8rem}
#auth .quant-auth-alternate a {display:inline-flex;align-items:center;min-height:44px;color:var(--qt-focus);font-weight:700;text-underline-offset:3px}
#auth :is(a,button,input):focus-visible {outline:2px solid var(--qt-focus);outline-offset:3px}
.quant-auth-sr {position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
#auth .quant-auth-footer {position:static;box-sizing:border-box;display:grid;grid-template-columns:minmax(0,1fr) auto;
 align-items:center;gap:2px 16px;width:100%;margin:0;padding:9px 0 0;
 border:0;border-top:1px solid var(--qt-border);border-radius:0;background:none;box-shadow:none}
#auth .quant-auth-footer-links {display:flex;justify-content:center;column-gap:clamp(2px,2vw,16px);flex-wrap:wrap}
#quantAuthInfo {width:min(90vw,440px);max-height:80svh;box-sizing:border-box;padding:22px;
 color:var(--qt-text);background:var(--qt-surface);border:1px solid var(--qt-border);border-radius:16px}
#quantAuthInfo::backdrop {background:#000a}
#quantAuthInfo h2 {margin:0 0 10px}
#quantAuthInfo p {font-size:.88rem;line-height:1.55;color:var(--qt-dim);margin:0 0 13px}
#quantAuthInfo [hidden] {display:none}

@media(max-width:799px) {
 .quant-auth-layout {display:flex;flex-direction:column;justify-content:flex-start;align-items:stretch;
  gap:18px;padding:21px 0 23px}
 .quant-auth-story,#auth .quant-auth-body {width:min(100%,440px);margin-inline:auto}
 .quant-auth-story h2 {max-width:none;font-size:clamp(1.34rem,5vw,2.05rem);letter-spacing:-.035em}
 .quant-auth-story p:not(.quant-auth-kicker) {display:none}
 .quant-auth-plot {margin-top:10px;border-radius:12px}
 .quant-auth-spectrum {aspect-ratio:720 / 225}
 .quant-auth-legend {padding:6px 8px;column-gap:12px}
 #auth .quant-auth-body {padding:20px}
 #auth .quant-auth-footer {grid-template-columns:minmax(0,1fr)}
 #auth .quant-auth-disclosure {grid-row:2;padding-bottom:4px}
}
@media(max-width:340px){body:not(.quant-signed-in) .quant-auth-mode {display:none}}
@media(prefers-reduced-motion:reduce) {
 .quant-auth-spectrum :is(.q-candle,.q-average) {animation:none}
}

.quant-brand-ai-title{display:flex;align-items:center;gap:10px}
.quant-brand-ai-title h2{margin-block:0}
.quant-brand-robot{display:block;width:42px;height:42px;object-fit:cover;
 border-radius:9px;border:1px solid var(--qt-green-edge);flex:none}
#gbChatHeader .quant-brand-robot{width:28px;height:28px;border-radius:6px}
#quantAboutBrand summary{cursor:pointer;font-weight:700}
.quant-brand-about{display:block;width:min(100%,280px);height:auto;margin:12px auto 0;border-radius:12px}
"""


def _brand_image(role, dimensions, alt="", *, lazy=False):
    data=Path(__file__).with_name(f"brand_{role}.webp").read_bytes()
    encoded=base64.b64encode(data).decode("ascii")
    width,height=dimensions
    loading=' loading="lazy"' if lazy else ''
    return (f'<img class="quant-brand-{role}" alt="{alt}" width="{width}" height="{height}"'
            f'{loading} decoding="async" src="data:image/webp;base64,{encoded}">')


def _quant_auth_scene():
    # Decorative fixture, never a market feed. Segments are paired with the bar
    # that completes each rolling average; no JavaScript or timer loop is needed.
    closes = (159,148,155,131,117,134,126,159,166,147,124,135,107,92,
              109,99,118,143,133,105,84,96,111,82,60,76,52,66)
    xs = tuple(30 + 24 * index for index in range(len(closes)))
    bars = []
    averages = {5: None, 9: None}
    for index, (x, close) in enumerate(zip(xs, closes)):
        opening = closes[index-1] if index else close+12
        top, bottom = sorted((opening, close))
        direction = "q-up" if close < opening else "q-down"
        segments = []
        for window, style in ((5, ""), (9, " q-slow")):
            if index+1 < window:
                continue
            mean = sum(closes[index-window+1:index+1])/window
            previous = averages[window]
            if previous is not None:
                segments.append(
                    f'<path class="q-average{style}" pathLength="1" d="M{x-24} {previous:.2f}L{x} {mean:.2f}"/>'
                )
            averages[window] = mean
        volume = 8 + (index*17 % 38)
        bars.append(
            f'<g class="q-step" data-bar="{index}"><g class="q-candle {direction}">'
            f'<path d="M{x} {top-7-index%7}V{bottom+6+index%9}"/>'
            f'<rect x="{x-5}" y="{top}" width="10" height="{bottom-top}" rx="1"/>'
            f'<rect class="q-volume" x="{x-5}" y="{256-volume}" width="10" height="{volume}" rx="1"/>'
            '</g>' + "".join(segments) + '</g>'
        )
    return (
        '<div class="quant-auth-scene" aria-hidden="true"></div>'
        '<div class="quant-auth-layout"><div class="quant-auth-story">'
        '<p class="quant-auth-kicker">Green Bull · Quant Analysis Lab</p>'
        '<h2>Research before you trade.</h2>'
        '<p>Build strategies and test your rules against historical evidence.</p>'
        '<div class="quant-auth-plot"><svg class="quant-auth-spectrum" viewBox="0 0 720 270" '
        'aria-hidden="true" focusable="false" preserveAspectRatio="none">'
        '<path class="q-grid" d="M0 48H720M0 96H720M0 144H720M0 192H720M0 207H720M0 256H720'
        'M108 0V270M228 0V270M348 0V270M468 0V270M588 0V270M708 0V270"/>'
        + "".join(bars) + '</svg><div class="quant-auth-legend" aria-label="Illustrative chart, not market data">'
        '<span>Chart preview</span><span class="q-key">SMA 5</span><span class="q-key-slow">SMA 9</span>'
        '<span>Volume</span></div></div></div>'
    )


BRAND_CSS += "".join(
    f'.quant-auth-spectrum [data-bar="{index}"]{{--q-delay:{index*78}ms}}'
    for index in range(28)
)


def _hash(value):
    return "'sha256-"+base64.b64encode(sha256(value.encode("utf-8")).digest()).decode()+"'"


@lru_cache(maxsize=1)
def quant_lab_preview_document():
    """Assemble enabled native destinations against the canonical account and store."""
    template=(_ROOT/"index.html").read_text(encoding="utf-8")
    if template.count("@@CSS@@")!=1 or template.count("@@JS@@")!=1:
        raise RuntimeError("Original Quant Lab shell markers changed")
    splash='<div id="splash"><i></i></div>'
    if template.count(splash)!=1:
        raise RuntimeError("Original Quant Lab splash marker changed")
    template=template.replace(splash,
        '<div id="splash" class="quant-intro"><i aria-hidden="true"></i>'
        '<p class="quant-intro-advice" lang="bn">আগে যাচাই, তারপর ট্রেড।</p></div>',1)
    assets="".join(
        f":root{{--img-{p.stem}:url(data:image/webp;base64,{base64.b64encode(p.read_bytes()).decode()})}}\n"
        for p in sorted((_ROOT/"assets").glob("*.webp"))
    )
    css=assets+"\n".join(p.read_text(encoding="utf-8") for p in sorted((_ROOT/"css").glob("*.css")))
    js="\n".join((_ROOT/"js"/name).read_text(encoding="utf-8") for name in _HOME_LIBRARIES)
    # Only integrated destinations are visible in the private preview.
    page_registry = {page: [key, label, icon] for _, pages in _QUANT_NAV_GROUPS
                     for page, key, label, icon in pages}
    js+="\n"+CHART_JS+RESEARCH_CLOSE_CHART_JS+builder_javascript(managed=True)+"\n"+HOME_JS
    # Context-only destination, intentionally excluded from the primary menu.
    page_registry["stock"] = ["Instrument", "Instrument Home", "stock"]
    js+="\nconst quantPages=Object.freeze("+json.dumps(page_registry)+");\n"+SCAN_BRIDGE_JS
    if "</script" in js.lower():
        raise RuntimeError("Unexpected script element terminator in native assets")
    css+="\n#bellbtn,#fsbtn,#avatar,.bar{display:none!important}"
    css+=RESEARCH_CSS+CHART_CSS+BUILDER_CSS+AI_CSS+"""
#t-home .quant-home-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:0 0 12px}
#t-home .quant-home-index{display:grid;gap:4px;text-align:left;min-width:0;padding:9px 12px;border:1px solid #25352c;border-radius:6px;background:#131b16;color:#e6f1e9;font:inherit;cursor:pointer}
#t-home .quant-home-index[aria-pressed=true]{border-color:#42cb7a}
#t-home .quant-home-index small{font-size:.72rem;overflow-wrap:anywhere;color:#a7b9ae}
#t-home .quant-home-index b{font-variant-numeric:tabular-nums}
#t-home .quant-home-grid{display:grid;grid-template-columns:minmax(0,2fr) minmax(16rem,1fr);gap:12px;align-items:start}
#t-home .quant-home-side{display:grid;gap:10px;min-width:0}
#t-home .quant-home-grid>*{min-width:0}
#t-home .quant-home-plot{min-height:12rem;background:#101613;border:1px solid #25352c;border-radius:6px;margin:8px 0;padding:7px}
#t-home .quant-home-chart-wrap svg{display:block;width:100%;height:auto}
#t-home .quant-home-gridline{stroke:#263830;stroke-width:1}
#t-home .quant-home-trace{stroke:#42cb7a;stroke-width:2;vector-effect:non-scaling-stroke}
@media(max-width:740px){#t-home .quant-home-strip{grid-template-columns:repeat(2,minmax(0,1fr))}
 #t-home .quant-home-grid{grid-template-columns:minmax(0,1fr)}
 #t-home .quant-home-plot{min-height:8rem}}

#t-quant-builder{padding-bottom:64px}
#t-quant-builder:has(#builderEditor[hidden]) .quant-builder-runbar{display:none}
.quant-builder-runbar{position:fixed;inset-inline:calc(var(--gb-rail-width) + 14px) 8px;bottom:max(8px,env(safe-area-inset-bottom));z-index:33;
 display:flex;align-items:center;gap:12px;padding:7px 11px;background:#05110bf4;border:1px solid var(--ln2);border-radius:16px}
.quant-builder-runbar button{flex:none}
.quant-builder-runbar span{min-width:0;color:var(--mut);font-size:.78rem}
#builderSavedActions details{scroll-margin-top:calc(var(--gb-header-height,150px) + 8px)}
#auth[hidden],#quantSignOut[hidden],#quantNav[hidden],#t-home[hidden],#t-scan[hidden],#t-stock[hidden],#t-mchart[hidden],#t-quant-labs[hidden],#t-quant-analysis[hidden],#t-quant-builder[hidden],#t-res[hidden],#t-pre[hidden],#t-paper[hidden],#t-profile[hidden],#t-settings[hidden],#t-pf[hidden],#t-pfa[hidden],#t-intel[hidden],#quantAdmin[hidden],#quantAdmin [hidden],#quantRunEvidence[hidden],#t-scan #workspace[hidden]{display:none!important}
#quantAdmin-data{padding:12px;min-width:0;color:var(--qt-text,#e4f2eb)}
#quantAdmin-data :is(h3,p){margin:0}
.dc-header,.dc-sync-line,.dc-actions,.dc-intake{display:flex;align-items:center;gap:8px}
.dc-header,.dc-sync-line,.dc-intake{justify-content:space-between}
.dc-header h3{color:var(--qt-amber,#ffb000);font-size:1.18rem;line-height:1.25}
.dc-header p,.dc-note,.dc-explain{color:#9db8aa;font-size:.75rem;line-height:1.4}
.dc-header .btn,.dc-actions .btn{min-height:42px;margin:0;padding:0 10px;font-size:.76rem}
.dc-sync{margin-block:11px;padding:8px 10px;border:1px solid var(--qt-border,#274737);background:var(--qt-surface,#0d1b13);border-radius:8px;font-size:.77rem}
.dc-intake{padding:0 3px 8px;font-size:.76rem;align-items:baseline}
#quantAdminIntake{text-align:right;color:#c0d8cc}#quantAdminIntake small{display:block;color:#9db8aa}
.dc-actions{margin-top:5px;gap:5px;flex-wrap:wrap}
#quantSchedulerStatus{min-width:0;text-align:right;color:#f0d391;overflow-wrap:anywhere}
#quantSchedulerStatus[data-state=active]{color:#8be8bb}
#quantSchedulerStatus[data-state=idle]{color:#b2c8be}
#quantSchedulerStatus small{display:block;color:#f0d391}
.dc-filters{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:2px;
 padding:3px;background:var(--qt-bg,#06130d);border:1px solid var(--qt-border,#274737);border-radius:9px;margin-bottom:7px}
.dc-filters button{min-width:0;min-height:42px;border:0;background:none;color:#aec5b9;
 font:inherit;font-size:.76rem;font-weight:700;border-radius:6px;padding:0 2px;cursor:pointer}
.dc-filters button[aria-pressed=true]{background:#1b4332;color:#c5fbe0}
#quantAdmin-data :is(button,summary):focus-visible{outline:2px solid #80edb4;outline-offset:-2px}
.dc-table{width:100%;table-layout:fixed;border-collapse:collapse;font-size:.78rem;margin:0}
.dc-table :is(th,td){text-align:left;padding:8px 4px;border-bottom:1px solid var(--qt-border,#254336);line-height:1.25}
.dc-table thead th{color:#9db8aa;font-size:.71rem}
.dc-table th:first-child{width:37%;overflow-wrap:anywhere}
.dc-table td{font-variant-numeric:tabular-nums;color:#a5bcb0;overflow-wrap:anywhere}
.dc-table td[data-date-state=observed]{color:#d2f7e3;font-weight:650;white-space:nowrap}
.dc-table td:is([data-date-state=timeout],[data-date-state=unavailable],[data-date-state=account_unselected]){color:#f0d391}
#quantAdmin-data .dc-note{margin-top:7px;min-height:1em}
.dc-explain{margin-top:8px}.dc-explain summary{cursor:pointer;padding:5px 0;min-height:32px}
#quantAdmin-data .dc-explain p{margin-bottom:7px}
@media(max-width:899px){#t-settings:has(#quantAdmin[open] #quantAdmin-data:not([hidden])){padding-bottom:105px}}
@media(max-width:360px){#quantAdmin-data{padding:8px}.dc-table{font-size:.72rem}}
#side[hidden],#menubtn[hidden],#gbQuickBar[hidden]{display:none!important}
#quantNav{position:static;display:block;height:auto;width:auto;margin:0;padding:0;overflow:visible;background:transparent;border:0;border-radius:0;box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none}
#quantNav .ni{min-height:42px;margin:1px 0;flex-direction:row;justify-content:flex-start;gap:11px;font-size:13px;letter-spacing:0;padding:8px 12px;border-radius:8px}
#quantNav .ni>span:first-child{flex:none;display:grid;place-items:center}
#quantNav .ni svg{display:block;width:18px;height:18px}
#quantNav .ngrp{margin-top:16px}
#quantNav button:focus-visible,#menubtn:focus-visible{outline:2px solid var(--qt-focus);outline-offset:-2px}
header.top #gbQuickBar{margin:0;flex:0 0 100%;order:9}
header.top .hact,header.top #tick:empty,header.top .gsearch[hidden],.quant-suggest[hidden]{display:none!important}
header.top .gsearch:not([hidden]){display:block;z-index:2;order:7;min-width:0}
header.top .gsearch #gs{height:40px;padding:0 10px 0 35px;font:inherit}
header.top .gsearch .gsi{left:10px;top:10px;pointer-events:none}
header.top .gsearch #gsr{top:calc(100% + 4px);right:auto;width:100%}
.quant-symbol-field{position:relative;min-width:0;max-width:100%}
.quant-suggest{position:absolute;top:calc(100% + 4px);inset-inline:0;min-width:min(14rem,100%);max-height:15rem;overflow:auto;overscroll-behavior:contain;background:#0b1811;color:#e6f3eb;border:1px solid #32684c;border-radius:9px;z-index:30;box-shadow:0 12px 28px #0009;box-sizing:border-box}
.quant-suggest-note{padding:7px 9px;font-size:11px;letter-spacing:.04em;color:#9ab7a9}
.quant-suggest [role=option]{display:flex;align-items:center;justify-content:space-between;gap:.6rem;min-height:43px;padding:6px 10px;border-top:1px solid #1e372b;cursor:pointer}
.quant-suggest [role=option]:hover,.quant-suggest [aria-selected=true]{background:#193e2c}
.quant-suggest [role=option]>span:first-child{min-width:0;overflow-wrap:anywhere}
.quant-suggest [role=option] small{font-size:11px;display:block;color:#aac2b5}
.quant-suggest .quant-exchange{font-size:10px;color:#95d3ac;letter-spacing:.06em}
#quantFundForm{padding:.8rem}
#quantFundForm label:has(#quantFundSymbol){order:-1;flex:2 1 10rem}
#quantFundForm label{display:grid;gap:.32rem;flex:1 1 10rem;min-width:0}
#quantFundForm label :is(input,select){width:100%;min-height:42px;box-sizing:border-box}
#quantFundForm>button{align-self:end;margin:0}

header.top .sub1{display:block;font-size:10px;letter-spacing:0}
#gbQuickContext{overflow:hidden;text-overflow:ellipsis;max-width:28%}
#gbQuickTabs{scroll-padding-inline:4px}

@media(max-width:899px){
 header.top #menubtn{display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px;flex:none}
 header.top .brand{flex:1 1 0;min-width:0}
 header.top .gsearch:not([hidden]){flex:0 0 100%}
 header.top #dinfo{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 #gbQuickBar:not([hidden]){display:flex;padding:4px 6px;border-radius:7px;gap:6px;min-height:0}
 #gbQuickTabs button{min-height:38px}
}
@media(min-width:900px){
 header.top:has(#gbQuickBar:not([hidden])){height:auto;min-height:62px;flex-wrap:wrap}
 body:not(.quant-signed-in) main{max-width:760px;margin-inline:auto}
}
#auth{max-width:32rem;padding:1rem;font:inherit}
#auth form{display:grid;gap:.75rem;margin:.65rem 0}
#auth label{display:grid;gap:.3rem;min-width:0}
#auth :is(button,input),#quantSignOut{min-height:2.65rem}
#auth input{width:100%;max-width:100%;box-sizing:border-box}
#t-scan,#t-scan #workspace,#t-scan #advancedScreener{min-width:0;max-width:100%}
#t-scan #advancedScreener{padding:.8rem;background:var(--panel,#102219);border:1px solid #375544;border-radius:.65rem}
#t-scan .scan-controls>*{min-width:0;max-width:100%}
#t-scan :is(button,select,input:not([type=checkbox])){font:inherit;min-height:2.6rem;max-width:100%}
#t-scan :is(button,select,input){color:inherit;background:#0d2017;border:1px solid #42614d;border-radius:.33rem;padding:.36rem}
#t-scan fieldset{margin-block:.6rem}
#t-scan table{border-collapse:collapse}#t-scan :is(td,th){border-bottom:1px solid #375544;padding:.35rem;text-align:left}
#t-scan .evidence-scroll{overflow:auto;max-width:100%}
#t-stock .quant-instrument-summary{padding:.8rem 0 .6rem;border-bottom:1px solid var(--ln2)}
#t-stock .quant-instrument-summary>span{font-size:10px;color:#9cbeae;letter-spacing:.14em}
#quantInstrumentTitle{margin:.25rem 0;font-size:clamp(1.5rem,5vw,2.15rem)}
#quantInstrumentStatus{margin:.25rem 0;color:#a5bdb1;overflow-wrap:anywhere}
#quantInstrumentData{padding-top:.7rem}
.quant-instrument-actions{display:flex;gap:.45rem;flex-wrap:wrap;margin:.7rem 0}
.quant-instrument-quote strong{font-size:1.5rem;font-variant-numeric:tabular-nums}
.quant-instrument-link{border:0;padding:.2rem 0;color:#8de6b6;font:inherit;font-weight:650;background:none;text-align:start;text-decoration:underline;text-underline-offset:.18em;cursor:pointer}
.quant-instrument-link:focus-visible{outline:2px solid #3fe49d;outline-offset:2px}
#quantInstrumentData>.card,#t-stock .quant-instrument-research{padding:.8rem}

#t-stock,#t-mchart,#quantChartPlot,#t-fund{min-width:0;max-width:100%}
#quantCopilot{display:contents;position:static;z-index:auto}
#quantCopilot[hidden]{display:none!important}
#quantFundForm{display:flex;flex-wrap:wrap;gap:.55rem;align-items:end}
#t-fund .evidence-scroll{overflow:auto;max-height:22rem}
#t-fund :is(td,th){padding:.32rem;text-align:left;border-bottom:1px solid #375544}
#quantFundEvidence{overflow-wrap:anywhere}
#t-intel,#t-pfa{min-width:0;max-width:100%;overflow-wrap:anywhere}
#t-pfa table{border-collapse:collapse}#t-pfa :is(td,th){padding:.32rem;text-align:left;border-bottom:1px solid #375544}
#t-pfa .evidence-scroll{overflow:auto;max-height:18rem}#t-pfa label{display:block;padding:.2rem}#quantPfaHoldings{max-height:16rem;overflow:auto}
#t-pfa :is(button,select,input:not([type=checkbox])){font:inherit;min-height:2.6rem;max-width:100%}
#t-paper #quantRunMarks{max-width:100%;overflow:auto}
#t-paper #quantRunMarks :is(td,th){padding:.36rem;border-bottom:1px solid #375544;text-align:left}
#t-pre #deskLibrary{min-width:0;max-width:100%;overflow-wrap:anywhere}
#t-pre #deskLibrary :is(button,select,input,textarea){font:inherit;max-width:100%;min-height:2.6rem;color:inherit;background:#0d2017;border:1px solid #42614d;border-radius:.33rem;padding:.36rem}
#labDetail{background:#12241b;color:#e5f2e9;border:1px solid #42614d}
:is(#t-quant-labs,#t-quant-analysis){min-width:0;max-width:100%;overflow-wrap:anywhere}
:is(#t-quant-labs,#t-quant-analysis) :is(button,select,input,textarea){font:inherit;max-width:100%;min-height:2.6rem;color:inherit;background:#0d2017;border:1px solid #42614d;border-radius:.33rem;padding:.36rem}
#t-quant-analysis .research-card{margin-block:.6rem;border:1px solid #375544;border-radius:.65rem;padding:.75rem}
#t-quant-analysis table{border-collapse:collapse}#t-quant-analysis :is(td,th){border-bottom:1px solid #375544;text-align:left;padding:.35rem}
#t-quant-analysis #labEvidence[hidden],#t-quant-analysis #labXray[hidden]{display:none!important}
"""
    tag='<section id="t-scan" hidden></section>'
    home='<section id="t-home"></section>'
    if template.count(tag)!=1 or template.count(home)!=1:
        raise RuntimeError("Original Quant Lab section markers changed")
    nav=_quant_menu_html()
    side='<aside id="side"></aside>'
    mobile='<nav id="bnav"></nav>'
    drawer='<div id="drawer" hidden><div class="dbg"></div><div class="dpn"></div></div>'
    menu='<button class="ibtn mob" id="menubtn" aria-label="Menu"></button>'
    for marker in (side,mobile,drawer,menu):
        if template.count(marker)!=1:
            raise RuntimeError("Original Quant Lab navigation markers changed")
    template=template.replace(side,'<aside id="side" hidden>'+nav+'</aside>',1)
    template=template.replace(mobile,"",1).replace(drawer,"",1)
    template=template.replace(menu,
        '<button type="button" class="ibtn mob" id="menubtn" aria-label="Show menu names" '
        'aria-controls="side" aria-expanded="false" hidden></button>',1)
    template=template.replace('id="gbQuickBar" class="gb-quick-bar"','id="gbQuickBar" class="gb-quick-bar" hidden',1)
    template=template.replace('<header class="top">','<header class="top quant-command-header">',1)
    template=template.replace('<div class="gsearch">','<div class="gsearch" id="quantGlobalSearch" role="search" aria-label="Stock universe search" hidden>',1)
    template=template.replace('<div id="gsr" hidden></div></div>',
        '<button id="quantCommandClose" type="button" aria-label="Close search"></button><div id="gsr" hidden></div>'
        '<div id="quantCommandJump" role="navigation" aria-labelledby="quantCommandJumpLabel">'
        '<div id="quantCommandJumpLabel">Jump to</div><div id="quantCommandJumpList"></div></div></div>',1)
    template=template.replace('placeholder="স্টক বা পেজ খুঁজুন  ( / )"',
        'aria-label="Search Stock Universe" placeholder="Search symbol or company"',1)
    template=template.replace('id="gsr" hidden','id="gsr" class="quant-suggest" hidden',1)
    login_form=DESK_AUTH_HTML.split('<form id="login">',1)[1].split('</form>',1)[0]
    signup_form=DESK_AUTH_HTML.split('<form id="signup">',1)[1].split('</form>',1)[0]
    auth=(
        '<section id="auth" class="card" hidden aria-labelledby="deskSignInTitle">'+_quant_auth_scene()+
        '<div class="quant-auth-body">'
        '<div id="quantLoginScreen"><p class="quant-auth-kicker">Private workspace</p>'
        '<h2 id="deskSignInTitle" tabindex="-1">Sign in</h2>'
        '<p class="quant-auth-caption">Continue to your Green Bull workspace.</p>'
        '<form id="login">'+login_form+'</form>'
        '<div class="quant-auth-alternate"><span>Have an invitation?</span>'
        '<a href="/quant-lab?access=signup" data-auth-view="signup">Create an account <span aria-hidden="true"> →</span></a></div></div>'
        '<div id="quantSignupScreen" hidden><p class="quant-auth-kicker">Invitation access</p>'
        '<h2 id="deskSignUpTitle" tabindex="-1">Create your account</h2>'
        '<p class="quant-auth-caption">Use the invitation code provided by your Green Bull administrator.</p>'
        '<form id="signup">'+signup_form+'</form>'
        '<div class="quant-auth-alternate"><span>Already registered?</span>'
        '<a href="/quant-lab" data-auth-view="login"><span aria-hidden="true">← </span> Back to sign in</a></div></div>'
        '<p id="quantAuthNotice" role="status"></p></div></div></section>'
    )
    login_button='<button type="submit">Sign in</button>'
    if auth.count(login_button)!=1:
        raise RuntimeError("Original Quant Lab login submit marker changed")
    auth=auth.replace(login_button,
        '<div class="quant-auth-options"><label>'
        '<input type="checkbox" name="remember_me" value="yes" aria-describedby="quantRememberHint">'
        'Remember me</label><span id="quantRememberHint" class="quant-auth-sr">'
        'Keeps your session for up to 12 hours. Use only on a private device.</span>'
        '<button type="button" data-quant-auth-info="recovery" aria-haspopup="dialog">Forgot password?</button></div>'
        +login_button,1)
    footer=(
        '<footer class="quant-auth-footer">'
        '<p class="quant-auth-disclosure">Browser test · Live order placement disabled</p>'
        '<div class="quant-auth-footer-links" role="group" aria-label="Green Bull information">'
        '<button type="button" data-quant-auth-info="about" aria-haspopup="dialog">About Green Bull</button>'
        '<button type="button" data-quant-auth-info="privacy" aria-haspopup="dialog">Privacy Policy</button>'
        '<button type="button" data-quant-auth-info="terms" aria-haspopup="dialog">Terms of Use</button></div></footer>'
        '<dialog id="quantAuthInfo" aria-labelledby="quantAuthInfoTitle">'
        '<h2 id="quantAuthInfoTitle"></h2>'
        '<div data-auth-article="recovery" hidden><p>This invite-only browser test does not send password-reset emails. '
        'Contact the administrator who invited you for help recovering access. Do not send anyone your password or invite code.</p></div>'
        '<div data-auth-article="about" hidden><p>Green Bull is a private workspace for market research, strategy building and historical backtesting. '
        'This browser test does not place live orders.</p></div>'
        '<div data-auth-article="privacy" hidden><p>A full privacy policy has not been published in this browser test. '
        'Sign-in uses a secure session cookie. Remember me persists that session for up to 12 hours in this browser; '
        'it does not save your password in Green Bull. Sign out on shared devices.</p></div>'
        '<div data-auth-article="terms" hidden><p>Full Terms of Use have not been published in this browser test. '
        'Access is by invitation. Historical tests are simulations; this browser test does not place live orders.</p></div>'
        '<button type="button" id="quantAuthInfoClose" class="btn quant-auth-close" autofocus>Close</button></dialog>')
    auth=auth.removesuffix('</section>')+footer+'</section>'
    template=template.replace('<main>',backdrop_html()+'<main>',1)
    session_control='<button class="btn" id="quantHeaderProfile" type="button" aria-label="Profile" aria-controls="t-profile" hidden>Profile</button>'
    test_badge='<p id="quantBuildMark" class="note">BROWSER TEST BUILD · Live order placement is disabled.</p>'
    old_mark='<div class="brand"><div class="logo"><svg viewBox="0 0 64 64"><use href="#bull"/></svg></div>'
    if template.count(old_mark)!=1:
        raise RuntimeError("Original Quant Lab brand marker changed")
    template=template.replace(old_mark,
        '<div class="brand quant-wordmark"><div class="logo" aria-hidden="true">'+
        _brand_image("bull",(120,108))+'</div>',1)
    template=template.replace('<div class="sub1">The Quant Analysis Lab</div>',
        '<div class="sub1">The Quant Analysis Lab</div><div id="quantFocusMobileContext"></div>',1)
    command_control=('<div id="quantFocusContext"></div>'
        '<button class="btn" id="quantCommandToggle" type="button" aria-label="Search and jump to page" '
        'aria-controls="quantGlobalSearch" aria-expanded="false" hidden><span class="quant-command-icon" aria-hidden="true"></span>'
        '<span class="quant-command-label">Find a symbol or page</span><kbd aria-hidden="true">/</kbd></button>')
    template=template.replace('</header>',command_control+session_control+
        '<span class="quant-auth-mode">Browser test</span></header>',1)
    template=template.replace(home,test_badge+home+auth,1).replace(
        tag,'<section id="t-scan" aria-label="Scanner" hidden><div id="workspace" hidden>'+
        SCAN_HTML+'</div></section>',1)
    instrument='<section id="t-stock" aria-label="Instrument Home" hidden></section>'
    chart='<section id="t-mchart" aria-label="Advanced Charts" hidden></section>'
    if template.count('<section id="t-stock" hidden></section>')!=1 or template.count('<section id="t-mchart" hidden></section>')!=1:
        raise RuntimeError("Original instrument and chart section markers changed")
    template=template.replace('<section id="t-stock" hidden></section>',instrument.replace(
        '</section>','<header class="quant-instrument-summary"><span>INSTRUMENT OVERVIEW</span>'
        '<h2 id="quantInstrumentTitle"></h2><p id="quantInstrumentStatus" role="status"></p></header>'
        '<div id="quantInstrumentData"></div>'
        '<div class="quant-instrument-actions"><button class="btn" id="quantChartOpen" type="button" disabled>Open chart</button>'
        '<button class="btn" id="quantFundOpen" type="button" disabled>Fundamentals</button></div>'
        '<section class="card quant-instrument-research" aria-label="Instrument AI analysis"><h3>Instrument AI Analysis</h3>'
        '<button class="btn" id="quantSwingOpen" type="button" disabled>Swing evidence</button>'
        '<button class="btn" id="quantLongOpen" type="button" disabled>Long-term evidence</button></section></section>'),1)
    template=template.replace('<section id="t-mchart" hidden></section>',chart.replace(
        '</section>','<h2>Advanced Charts</h2><p id="quantChartStatus" role="status"></p><div id="quantChartPlot"></div></section>'),1)
    marker='<section id="t-stock" aria-label="Instrument Home" hidden>'
    template=template.replace(marker,
        '<section id="t-quant-labs" aria-label="Research Workspace" hidden><h2>Research Workspace</h2>'
        '<p>Uses stored inputs. Broker-backed history and depth are not connected in this test.</p>'+
        WORKSPACE_HTML+'</section>'
        '<section id="t-quant-analysis" aria-label="Instrument AI Analysis" hidden>'
        '<h2>Instrument AI Analysis</h2><p>Stored research evidence, not live signals or forecast accuracy.</p>'+
        INSTRUMENT_ANALYSIS_HTML.replace('<!-- Quant Lab AI evidence slot -->',
            '<section class="instrument-research-ai" aria-label="GB AI evidence">'
            '<h3>GB AI</h3><p>Ask about this instrument. Saved chart alerts appear here when opened.</p>'
            '<button class="btn" id="quantResearchAskAi" type="button">Open GB AI chat</button>'
            '<article id="quantPopupEvidence" tabindex="-1" hidden></article></section>',1)+
        '</section>'+DETAIL_HTML+marker,1)
    native_build='<section id="t-build" hidden></section>'
    native_library='<section id="t-pre" hidden></section>'
    if template.count(native_library)!=1:
        raise RuntimeError("Original Library section marker changed")
    template=template.replace(native_library,'<section id="t-pre" aria-label="Strategy Library" hidden>'+
                              STRATEGY_LIBRARY_HTML+'</section>',1)
    native_paper='<section id="t-paper" hidden></section>'
    if template.count(native_paper)!=1:
        raise RuntimeError("Original run review section marker changed")
    template=template.replace(native_paper,PAPER_REVIEW_HTML,1)
    about=('<details class="card" id="quantAboutBrand"><summary>About Green Bull</summary>'
        '<p>Green Bull Algo Builder · The Quant Analysis Lab</p>'+
        _brand_image("about",(480,480),lazy=True)+'</details>')
    settings=SETTINGS_HTML.replace('<details id="quantAdmin"',about+'<details id="quantAdmin"',1)
    for key,section in (("profile",PROFILE_HTML),("settings",settings)):
        slot=f'<section id="t-{key}" hidden></section>'
        if template.count(slot)!=1:
            raise RuntimeError("Original account section marker changed")
        template=template.replace(slot,section,1)
    market='<section id="t-intel" hidden></section>'
    if template.count(market)!=1:
        raise RuntimeError("Original Market Intelligence slot changed")
    template=template.replace(market,'<section id="t-intel" aria-label="Market Intelligence" hidden>'
        '<h2>Market Intelligence</h2><p>Stored market observations open automatically. Refresh only rereads the server.</p>'
        '<button class="btn" id="quantMarketRefresh" type="button">Refresh market view</button>'
        '<p id="quantMarketStatus" role="status"></p><div id="quantMarketOutput"></div>'
        '<section class="card"><h3>Other source coverage</h3>'
        '<p>Foreign indices, commodities, sector classifications, institutional flows and economic events are not wired to this verified view.</p>'
        '<p>Use GB AI for an explicit company-headline lookup. It is not a preloaded news archive.</p></section></section>',1)
    slot='<section id="t-pf" hidden></section>'
    if template.count(slot)!=1:
        raise RuntimeError("Original Portfolio slot changed")
    template=template.replace(slot,'<section id="t-pf" aria-label="Portfolio" hidden>'
        '<h2>Portfolio</h2><p id="quantPortfolioNotice" role="status"></p>'+PORTFOLIO_HEADER+PORTFOLIO_MANUAL+'</section>',1)
    analytics='<section id="t-pfa" hidden></section>'
    if template.count(analytics)!=1:
        raise RuntimeError("Original Portfolio Analytics slot changed")
    template=template.replace(analytics,'<section id="t-pfa" aria-label="Portfolio Analytics" hidden>'
        '<h2>Portfolio Analytics</h2><p>Compare fixed quantities from your manual holdings with stored daily prices. Not live P&amp;L.</p>'
        '<button class="btn" id="quantPfaPortfolio" type="button">Open Portfolio</button> '
        '<button class="btn" id="quantPfaRefresh" type="button">Refresh holdings</button>'
        '<form id="quantPfaForm"><fieldset><legend>Manual holdings (up to eight)</legend><div id="quantPfaHoldings"></div></fieldset>'
        '<label>Benchmark exchange <select id="quantPfaExchange"><option>NSE</option><option>BSE</option></select></label>'
        '<label>Exact benchmark symbol (optional) <input id="quantPfaBenchmark" maxlength="40" autocomplete="off"></label>'
        '<button class="btn" id="quantPfaRun" type="submit" disabled>Analyze selected holdings</button></form>'
        '<p id="quantPfaStatus" role="status"></p><div id="quantPfaResult"></div></section>',1)
    slot='<section id="t-sai" hidden></section>'
    if template.count(slot)!=1 or BUILDER_CONTENT.count(BUILDER_CHAT_HTML)!=1:
        raise RuntimeError("Original GB AI slot or shared chat marker changed")
    ai_avatar=_brand_image("robot",(144,136),lazy=True)
    chat=BUILDER_CHAT_HTML.replace('<h2 id="gbChatTitle">',ai_avatar+'<h2 id="gbChatTitle">',1)
    template=template.replace(slot,'<section id="t-sai" aria-label="GB AI" hidden>'
        '<div class="quant-brand-ai-title">'+ai_avatar+'<h2>GB AI</h2></div>'
        '<p>Ask about a stored instrument, company news or the draft in Strategy Builder. No wake phrase required.</p>'
        '<button class="btn" id="quantCopilotOpen" type="button">Open GB AI chat</button> '
        '<button class="btn" id="quantCopilotPrefs" type="button">GB AI settings</button></section>'
        '<div id="quantCopilot" hidden>'+GB_POPUP_PREVIEW_HTML+chat+'</div>',1)
    alerts='<section id="t-alerts" hidden></section>'
    if template.count(alerts)!=1:
        raise RuntimeError("Original Alerts slot changed")
    template=template.replace(alerts,'<section id="t-alerts" aria-label="Alerts" hidden>'
        '<h2>Alerts</h2><p>Private notifications from recorded runs and system observations. This is not an emergency push channel.</p>'
        '<button class="btn" id="quantNoticeRefresh" type="button">Refresh notifications</button>'
        '<p id="quantNoticeStatus" role="status"></p><div id="quantNoticeRows"></div>'
        '<button class="btn" id="quantNoticeOlder" type="button" hidden>Load older notifications</button></section>',1)
    data='<section id="t-data" hidden></section>'
    if template.count(data)!=1:
        raise RuntimeError("Original Data Manager slot changed")
    template=template.replace(data,'<section id="t-data" aria-label="Data Manager" hidden>'
        '<h2>Data Manager</h2><p>The browser reads the data already stored on the server. No download is needed.</p>'
        '<section class="card"><h3>Index spot archive</h3><div id="quantDataOverview" role="status"></div>'
        '<button class="btn" id="quantDataRefresh" type="button">Refresh archive status</button></section>'
        '<section class="card"><h3>Backtest data availability</h3><form id="quantArchiveForm">'
        '<label>Saved revision <select id="quantArchiveRevision" disabled></select></label>'
        '<button class="btn" type="submit" disabled>Check data availability</button></form>'
        '<p id="quantArchiveStatus" role="status"></p><div id="quantArchiveResult" role="status"></div></section></section>',1)
    fund='<section id="t-fund" hidden></section>'
    if template.count(fund)!=1:
        raise RuntimeError("Original Fundamentals slot changed")
    template=template.replace(fund,'<section id="t-fund" aria-label="Fundamentals" hidden>'
        '<h2>Fundamentals</h2><p>Stored financial statements, valuation observations and shareholding filings.</p>'
        '<form id="quantFundForm" class="card">'
        '<label>Exchange <select id="quantFundExchange"><option>NSE</option><option>BSE</option></select></label>'
        '<label>Catalog symbol <input id="quantFundSymbol" maxlength="40" required></label>'
        '<label>Evidence cutoff (optional IST date) <input id="quantFundDay" type="date"></label>'
        '<button class="btn" type="submit">Read financial evidence</button></form>'
        '<p id="quantFundStatus" role="status"></p><div id="quantFundEvidence"></div></section>',1)
    native_results='<section id="t-res" hidden><div class="note">এখনও কোনো রান হয়নি। নিচে ▶ Run চাপুন।</div></section>'
    native_footer='<div class="bar"><button class="btn p" id="run">▶ Run</button><div id="status">প্রস্তুত</div></div>'
    if any(template.count(slot)!=1 for slot in (native_build,native_results,native_footer)):
        raise RuntimeError("Original Builder section markers changed")
    template=template.replace(native_footer,"",1).replace(native_build,
        '<section id="t-quant-builder" class="gb-builder" aria-label="Strategy Builder" hidden>'
        '<h2>Strategy Builder</h2>'+BUILDER_CONTENT.replace(BUILDER_CHAT_HTML,'',1)
        + '<div class="quant-builder-runbar"><button type="button" class="btn p" id="quantBuilderBacktest" aria-controls="builderSavedActions"><svg aria-hidden="true" focusable="false" viewBox="0 0 12 12" class="quant-run-icon"><path fill="currentColor" d="M3 1.8 10 6 3 10.2Z"/></svg>Backtest</button>'
        '<span>Saved revision only</span></div></section>',1).replace(native_results,
        '<section id="t-res" class="gb-builder" aria-label="Backtest Results" hidden><h2>Backtest Results</h2>'
        '<div id="quantResultsMain"><section class="card" aria-labelledby="quantAdvisorTitle">'
        '<h3 id="quantAdvisorTitle">GB Advisor V5</h3><p id="quantAdvisorSummary" role="status">Run a saved revision to see Advisor evidence.</p>'
        '<button class="btn p" type="button" id="quantAdvisorOpen" aria-controls="quantAdvisorDetail" disabled>Open Advisor research</button>'
        '</section><p>Uses the archive already on the server. Only an exact saved strategy revision can be tested.</p>'
        '<label>Saved strategy <select id="quantResultsChoice" disabled><option>Choose a saved revision</option></select></label>'
        '<button class="btn" type="button" id="quantResultsRefresh">Refresh saved revisions</button>'
        '<p id="quantResultsStatus" role="status"></p><div id="quantResultsReport"></div></div>'
        '<section id="quantAdvisorDetail" aria-labelledby="quantAdvisorDetailTitle" hidden>'
        '<button class="btn" id="quantAdvisorBack" type="button">Back to Results</button>'
        '<h3 id="quantAdvisorDetailTitle" tabindex="-1">GB Advisor V5 · Strategy research</h3>'
        '<div id="quantAdvisorEvidence"></div></section></section>',1)
    template=template.replace("<title>Green Bull Algo Builder</title>",
                              "<title>Green Bull The Quant Analysis Lab</title>",1)
    template=template.replace("@@CSS@@",css+QUANT_TERMINAL_CSS+BACKTEST_DETAIL_CSS+RAIL_CSS+COMMAND_HEADER_CSS+WORK_MODE_CSS+BRAND_CSS+QUANT_WALL_CSS,1).replace("@@JS@@",js,1)
    script_body=template.split("<script>",1)[1].split("</script>",1)[0]
    policy=("default-src 'none'; script-src "+_hash(script_body)+"; style-src 'unsafe-inline'; font-src data:; "
            "img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return template,policy

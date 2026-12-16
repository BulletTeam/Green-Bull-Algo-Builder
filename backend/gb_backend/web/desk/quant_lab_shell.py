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

from ..desk_chart_view import CHART_CSS, CHART_JS, RESEARCH_CLOSE_CHART_JS
from ..desk_gb_ai import AI_CSS, GB_POPUP_PREVIEW_HTML
from .chart_divergence import JS as DIVERGENCE_JS
from .quant_terminal_theme import CSS as QUANT_TERMINAL_CSS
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
 }finally{$('#splash')?.remove();}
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
        ("quant-compare", "Compare", "Portfolio Compare", "analytics"),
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
    return '<nav id="quantNav" aria-label="Quant Lab pages" hidden>' + "".join(
        f'<div role="group" aria-label="{group}"><div class="ngrp" aria-hidden="true">{group}</div>' +
        "".join(f'<button id="quantNav{key}" type="button" class="ni"><span>{label}</span></button>'
                for _, key, label, _ in pages) + "</div>"
        for group, pages in _QUANT_NAV_GROUPS
    ) + "</nav>"


PORTFOLIO_COMPARE_HTML = """<section id="t-quant-compare" class="vault-portfolio" aria-label="Portfolio Compare" hidden>
<header class="vault-compare-head"><span>STRATEGY WORKSPACE</span><h2>Portfolio Compare</h2><p>Backtest saved revisions together and compare their results over the same trading sessions.</p></header>
<button class="btn" type="button" id="compareGoLibrary">← Strategy Library</button>
<form id="compareForm" class="card">
<div class="compare-picker">
<label for="compareSearch">Add saved strategies</label>
<div class="compare-search-row"><input id="compareSearch" type="search" maxlength="100" placeholder="Search by strategy name or ID" autocomplete="off" aria-describedby="compareSearchStatus" aria-controls="compareMatches">
<button class="btn" type="button" id="compareBrowse" aria-haspopup="dialog">+ Add Strategies</button></div>
<p id="compareSearchStatus" role="status"></p>
<div id="compareMatches" role="group" aria-label="Matching strategies" hidden></div>
</div>
<fieldset><legend>Selected revisions <span id="compareSelectionCount"></span></legend><div id="compareChoices"></div></fieldset>
<fieldset class="compare-mode"><legend>Backtest mode</legend>
 <label><input type="radio" name="compareMode" value="portfolio" checked>Portfolio Backtest</label>
 <label><input type="radio" name="compareMode" value="individual">Compare Backtests</label>
</fieldset>
<div class="compare-dates"><label>From date <input id="compareFrom" type="date"></label><label>Through date <input id="compareTo" type="date"></label></div>
<p class="note">Optional dates use each revision’s archive. A combined result requires identical sessions and no missing strategy results. Weights scale simulated P&amp;L only.</p>
<button class="btn p" id="compareRun" type="submit" disabled>Run portfolio backtest</button>
</form><p id="compareStatus" role="status"></p><section id="compareResult" aria-label="Portfolio analysis" hidden></section>
<dialog id="compareBrowseDialog" aria-labelledby="compareBrowseTitle">
 <header><h3 id="compareBrowseTitle">Choose from Strategy Library</h3><button type="button" class="btn" id="compareBrowseClose" autofocus>Cancel</button></header>
 <div class="compare-folder-path"><button class="btn" type="button" id="compareBrowseRoot" hidden>← All folders</button><span id="compareFolderName"></span></div>
 <p id="compareBrowseStatus" role="status"></p><div id="compareFolderEntries"></div>
 <button type="button" class="btn" id="compareBrowseMore" hidden>Load more in this folder</button>
 <footer><span id="compareBrowseCount" aria-live="polite"></span><button type="button" class="btn p" id="compareBrowseApply" disabled>Add selected</button></footer>
</dialog>
<dialog id="compareChartDialog" aria-labelledby="compareChartTitle">
 <header><h3 id="compareChartTitle">Portfolio chart</h3><button type="button" id="compareChartClose" class="btn" autofocus>Close</button></header>
 <div id="compareChartStage"></div><p id="compareChartCaption"></p>
</dialog></section>"""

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
<p id="quantRouteStatus" role="status"></p></section></section>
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
  'scans/library','strategies','strategies/organization','holdings','watchlist','brokers','routing','trading/runs','trading/templates','quant-lab/startup','quant-lab/market-intelligence',
  'research/library','research/shares','research/chart/indicators','labs/layout','labs/projects','gb-ai/scorecard',
 ]);
 const postOperations=new Set([
  'scans/run','scans/history','scans/save','scans/archive','scans/strategy-setup',
  'notifications/list','notifications/mark','quant-lab/preload',
  'instrument/research','research','research/read','research/save','research/compare','backtest/coverage','backtest/saved',
  'research/shares/create','research/shares/read','research/shares/revoke',
  'research/chart/calendar-studies','labs/catalog','labs/data','labs/engines','labs/evidence',
  'labs/projects/read','labs/projects/save','labs/projects/history','labs/projects/revision',
  'labs/projects/chart-preferences','labs/save','labs/options/catalog','labs/options/model','labs/options/risk',
  'strategies/save','strategies/import','strategies/archive','strategies/visibility','strategies/export',
  'strategies/compare-search','strategies/compare-folders','strategies/resolve-selection','strategies/bulk-trash','strategies/folders/create','strategies/folders/rename','strategies/folders/remove','strategies/organize','strategies/duplicate','strategies/restore',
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
 const key='gb_ui_prefs', defaults={theme:'amber',lang:'en',density:'cozy',colourIntensity:50};
 const choices={theme:['amber','emerald','cyan'],lang:['en','bn','hi'],density:['cozy','compact']};
 const root=document.documentElement;
 const fields={lang:$('#quantLanguage'),density:$('#quantDensity')};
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
  root.dataset.theme=value.theme;root.dataset.density=value.density;root.lang=value.lang;
  for(const k of Object.keys(fields))fields[k].value=value[k];
  for(const radio of theme.querySelectorAll('input'))radio.checked=radio.value===value.theme;
  amount.value=String(value.colourIntensity);paint(value.colourIntensity);
  ['quantThemeLabel','quantAmberCaption','quantEmeraldCaption','quantCyanCaption','quantColourDensityLabel','quantColourHint']
   .forEach((id,i)=>$('#'+id).textContent=pastelLabels[value.lang][i]);
  const t=labels[value.lang];
  ['quantSettingsHeading','quantAppearanceTitle','quantLanguageLabel','quantDensityLabel'].forEach((id,i)=>$('#'+id).textContent=t[[0,1,3,4][i]]);
  fields.density.options[0].textContent=t[5];fields.density.options[1].textContent=t[6];
  $('#quantAppearanceHint').textContent=t[7];$('#quantAppearanceReset').textContent=t[8];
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
 return {label:(page,fallback)=>pages[value.lang]?.[page]??fallback,lang:()=>value.lang};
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
  pre:['quant-builder','res','quant-compare','paper','mchart'],
  'quant-compare':['pre','res','quant-builder','paper','mchart'],
  paper:['pre','res','mchart','alerts','pf'],
  pf:['pfa','quant-labs','mchart','sai','profile'],
  pfa:['pf','stock','fund','mchart','quant-labs'],
  alerts:['paper','mchart','pf','profile','settings'],
  data:['scan','quant-builder','res','mchart','settings'],
  profile:['settings','pf','alerts','home'],
  settings:['profile','data','alerts','home']
 };
 const nav=$('#quantNav'),side=$('#side'),bar=$('#gbQuickBar'),tabs=$('#gbQuickTabs'),
       drawer=$('#drawer'),menu=$('#menubtn'),bottom=$('#bnav'),closeButton=$('#quantMenuClose');
 const desktop=window.matchMedia('(min-width:900px)');
 let enabled=false,active=null,lastMenuButton=null;
 const icon=name=>h('span',{html:ic(name),'aria-hidden':'true'});
 for(const [page,[id,,nameIcon]] of Object.entries(quantPages)){
  const button=$('#quantNav'+id);if(button){button.prepend(icon(nameIcon));button.onclick=()=>go(page);}
 }
 function close(restore=true){
  if(drawer.open)drawer.close();
  for(const button of [menu,mobileMenu])button.setAttribute('aria-expanded','false');
  const trigger=lastMenuButton;lastMenuButton=null;
  if(restore&&enabled&&!desktop.matches)trigger?.focus({preventScroll:true});
 }
 function open(trigger){
  if(!enabled||desktop.matches||drawer.open)return;
  lastMenuButton=trigger;
  for(const button of [menu,mobileMenu])button.setAttribute('aria-expanded','true');
  drawer.showModal();
  closeButton.focus({preventScroll:true});
  nav.querySelector('[aria-current="page"]')?.scrollIntoView({block:'nearest'});
 }
 const mobileMenu=h('button',{type:'button',class:'menu','aria-label':'Menu','aria-haspopup':'dialog',
  'aria-controls':'drawer','aria-expanded':'false'},icon('menu'),h('span',{},'Menu'));
 for(const [page,label] of [['home','Home'],['scan','Scanner'],['sai','GB AI'],['pf','Portfolio']]){
  const b=h('button',{type:'button',class:page==='sai'?'bull':'','data-quant-bottom':page},
   icon(quantPages[page][2]),h('span',{},label));
  b.onclick=()=>enabled&&(page==='sai'?$('#gbLauncher').click():go(page));
  bottom.append(b);
 }
 bottom.append(mobileMenu);
 menu.replaceChildren(icon('menu'));closeButton.replaceChildren(icon('close'));
 menu.onclick=()=>open(menu);mobileMenu.onclick=()=>open(mobileMenu);closeButton.onclick=()=>close();
 drawer.addEventListener('cancel',event=>{event.preventDefault();close();});
 drawer.addEventListener('click',event=>{
  if(event.target!==drawer)return;
  const box=drawer.getBoundingClientRect();
  if(event.clientX<box.left||event.clientX>=box.right||event.clientY<box.top||event.clientY>=box.bottom)close();
 });
 function layout(){
  close(false);
  (desktop.matches?side:$('#quantDrawerScroll')).append(nav);
  side.hidden=!enabled||!desktop.matches;
  bottom.hidden=!enabled||desktop.matches;
  menu.hidden=!enabled||desktop.matches;
 }
 desktop.addEventListener('change',layout);
 if(typeof ResizeObserver==='function')new ResizeObserver(([entry])=>
  document.documentElement.style.setProperty('--gb-header-height',entry.target.offsetHeight+'px')
 ).observe($('header.top'));
 function go(page){
  if(!enabled||!Object.hasOwn(quantPages,page)||(page==='stock'&&!quantSelectedInstrument))return;
  const fromDrawer=drawer.open;
  close();
  if(page==='mchart')openQuantChart();
  else if(page==='scan')showQuantPage(page,gbQuantPage!=='scan');
  else if(page==='stock')openQuantInstrument(quantSelectedInstrument);
  else if(page==='home'){
   showQuantPage(page);if(quantHomeDirty)bootQuantShell();
  }else showQuantPage(page);
  if(fromDrawer&&enabled)menu.focus({preventScroll:true});
 }
 function show(page){
  if(!enabled||!Object.hasOwn(quantPages,page))return;
  for(const [name,[id]] of Object.entries(quantPages)){
   const button=$('#quantNav'+id),selected=name===page;if(!button)continue;
   button.lastElementChild.textContent=quantAppearance.label(name,quantPages[name][1]);
   button.classList.toggle('on',selected);
   button.setAttribute('aria-pressed',String(selected));
   if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  }
  for(const b of bottom.querySelectorAll('[data-quant-bottom]')){
   const selected=b.dataset.quantBottom===page;
   const names={home:'Home',scan:'Scanner',sai:'GB AI',pf:'Portfolio'};
   b.lastElementChild.textContent=quantAppearance.label(b.dataset.quantBottom,names[b.dataset.quantBottom]);
   b.classList.toggle('on',selected);
   if(selected)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  }
  const selected=quantSelectedInstrument;
  const menuLabel=quantAppearance.label('menu','Menu');
  mobileMenu.lastElementChild.textContent=menuLabel;mobileMenu.setAttribute('aria-label',menuLabel);menu.setAttribute('aria-label',menuLabel);
  const signature=page+':'+quantAppearance.lang()+':'+(selected?selected.exchange+':'+selected.symbol:'');
  if(active===signature)return;
  active=signature;$('#gbQuickContext').textContent=page==='stock'&&selected?selected.symbol:quantAppearance.label(page,quantPages[page][1]);
  const destinations=new Set(quick[page].filter(target=>target!=='stock'||selected));
  for(const target of ['scan','quant-labs','sai','home','data'])
   if(destinations.size<quick[page].length&&target!==page)destinations.add(target);
  tabs.replaceChildren(...[...destinations].map(target=>{
   const name=target==='stock'?selected.symbol:quantAppearance.label(target,quantPages[target][1]);
   const button=h('button',{type:'button','data-quick-page':target},name);
   button.onclick=()=>{if(button.isConnected&&active===signature){go(target);if(enabled)tabs.querySelector('button')?.focus({preventScroll:true});}};
   return button;
  }));
  tabs.scrollLeft=0;
 }
 function enable(value){
  enabled=value;
  document.body.classList.toggle('quant-signed-in',value);
  nav.hidden=bar.hidden=!value;
  if(!value){active=null;tabs.replaceChildren();$('#gbQuickContext').textContent='';}
  quantSearch.enable(value);
  layout();
 }
 document.addEventListener('gb-appearance-changed',()=>show(gbQuantPage));
 return {enable,show};
})();
const quantLibrary=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 let epoch=0,owner=null;
 const resetSetupScan=quantResearch.resetSetupScan;
 const selectSavedTradingRevision=row=>{showQuantPage('paper',false,true);quantPaper.fromLibrary(row);};
 const options={paper:true,organization:true,selection(items,mode){showQuantPage('quant-compare');quantCompare.fromSelection(items,mode);},openBuilder(row){showQuantPage('quant-builder');quantBuilder.openSavedInBuilder(row);},
  openResults(row){showQuantPage('res',false,true);quantBuilder.openSavedInResults(row);}};
 async function refreshTradingRuns(){
  if(!owner)return;
  const gen=epoch,seq=++libraryRevision;
  $('libraryRefresh').disabled=true;
  try{
   const result=await api('/api/workspace/strategies/organization');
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


// Scoped comparator for /api/workspace/backtest/saved direct replies.
// A gap or mixed review basis produces blockers, never a synthetic composite.
function compareSavedRevisions(picks, replies, from, to){
 const day=/^\d{4}-\d{2}-\d{2}$/;
 const id=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const sha=/^[a-f0-9]{64}$/;
 if(!Array.isArray(picks)||!Array.isArray(replies)||picks.length<2||picks.length>4||
    replies.length!==picks.length||!day.test(from)||!day.test(to)||from>to||
    new Set(picks.map(s=>s.strategy_id)).size!==picks.length)throw Error('Invalid comparison scope');
 const blocks=[], series=[], spotByInstrument=new Map();
 let basis=null;
 for(let n=0;n<picks.length;n++){
  const p=picks[n],r=replies[n],d=r?.dataset,report=r?.result;
  const eligible=id.test(p.strategy_id)&&sha.test(p.snapshot_hash)&&
    ['BN','N50','FIN','SEN'].includes(p.instrument)&&Number.isFinite(p.weight)&&p.weight>=.1&&p.weight<=20;
  if(!eligible)throw Error('Invalid saved comparison selection');
  if(!r||r.strategy_id!==p.strategy_id||r.snapshot_hash!==p.snapshot_hash||
     r.instrument!==p.instrument||r.archive_source!=='existing_archive'||
     r.normal_dates?.first!==from||r.normal_dates?.last!==to||
     r.execution_eligible!==false||r.live_orders_enabled!==false){
   blocks.push({strategy_id:p.strategy_id,reason:'unverified_scope'});continue;
  }
  if(r.backtest_performed!==true||d?.state!=='stored_history'||!report){
   blocks.push({strategy_id:p.strategy_id,reason:d?.state||'history_unavailable',gaps:Array.isArray(d?.gaps)?d.gaps.slice(0,10):[]});
   continue;
  }
  const dates=d.reviewed_open_dates;
  if(!Array.isArray(dates)||!dates.length||dates.length>2_000||
     dates.some((x,i)=>typeof x!=='string'||!day.test(x)||x<from||x>to||(i>0&&x<=dates[i-1]))||
     d.scope?.first!==from||d.scope?.last!==to||typeof d.scope?.spot_source!=='string'){
    blocks.push({strategy_id:p.strategy_id,reason:'invalid_session_receipt'});continue;
  }
  if((basis&&(dates.length!==basis.length||dates.some((x,i)=>basis[i]!==x)))||
     (spotByInstrument.has(p.instrument)&&spotByInstrument.get(p.instrument)!==d.scope.spot_source)){
   blocks.push({strategy_id:p.strategy_id,reason:'incompatible_session_or_spot_basis'});continue;
  }
  if(!Array.isArray(report.trades)||report.trades.length>20_000||
     report.stats?.all?.n!==report.trades.length){
   blocks.push({strategy_id:p.strategy_id,reason:'incomplete_trade_result'});continue;
  }
  basis=dates;
  spotByInstrument.set(p.instrument,d.scope.spot_source);
  const pos=new Map(dates.map((x,i)=>[x,i])), daily=dates.map(()=>0);
  let wins=0,positive=0,negative=0;
  for(const t of report.trades){
   if(!pos.has(t?.date)||!Number.isFinite(t?.net)||Math.abs(t.net)>1e10)throw Error('Invalid comparison trade');
   const weighted=t.net*p.weight;
   daily[pos.get(t.date)]+=weighted;
   if(weighted>0){wins++;positive+=weighted;}else negative-=weighted;
  }
  series.push({strategy_id:p.strategy_id,name:p.name,instrument:p.instrument,weight:p.weight,
               source:d.scope.spot_source,dataset_sha256:d.dataset_sha256??null,trades:report.trades.length,
               wins,positive,negative,daily});
 }
 if(blocks.length)return {state:'unavailable',blocks};
 const summarize=(daily,positive,negative,trades,wins)=>{
  let net=0,peak=0,drawdown=0;
  const equity=daily.map(n=>{net+=n;peak=Math.max(peak,net);drawdown=Math.min(drawdown,net-peak);return net;});
  const mean=net/daily.length,sd=daily.length>1?
    Math.sqrt(daily.reduce((a,n)=>a+(n-mean)**2,0)/(daily.length-1)):0;
  let high=0;
  const underwater=equity.map(value=>{high=Math.max(high,value);return value-high;});
  return {net,drawdown,equity,underwater,daily:[...daily],positive,negative,trades,
    avg_trade:trades?net/trades:null,win_rate:trades?wins/trades:null,
    pf:negative?positive/negative:null,sharpe:sd?mean/sd*Math.sqrt(252):null,
    calmar:drawdown&&daily.length>1?net/(daily.length/252)/Math.abs(drawdown):null};
 };
 const pearson=(x,y)=>{
  const ax=x.reduce((n,v)=>n+v,0)/x.length,ay=y.reduce((n,v)=>n+v,0)/y.length;
  let xy=0,xx=0,yy=0;
  for(let i=0;i<x.length;i++){const a=x[i]-ax,b=y[i]-ay;xy+=a*b;xx+=a*a;yy+=b*b;}
  return xx&&yy?Math.max(-1,Math.min(1,xy/Math.sqrt(xx*yy))):null;
 };
 const daily=basis.map((_,i)=>series.reduce((a,s)=>a+s.daily[i],0));
 const sum=(field)=>series.reduce((n,s)=>n+s[field],0);
 const rows=series.map(s=>({strategy_id:s.strategy_id,name:s.name,instrument:s.instrument,
   weight:s.weight,source:s.source,dataset_sha256:s.dataset_sha256,
   ...summarize(s.daily,s.positive,s.negative,s.trades,s.wins)}));
 return {state:'compared',dates:basis,rows,combined:summarize(daily,sum('positive'),sum('negative'),sum('trades'),sum('wins')),
   correlation:series.map(x=>series.map(y=>pearson(x.daily,y.daily)))};
}

const quantCompare=(()=>{
 const $=id=>document.getElementById(id), node=(tag,t)=>h(tag,{},t);
 const form=$('compareForm'),choices=$('compareChoices'),run=$('compareRun'),status=$('compareStatus'),result=$('compareResult');
 const search=$('compareSearch'),matches=$('compareMatches'),searchStatus=$('compareSearchStatus');
 const chartDialog=$('compareChartDialog'),chartStage=$('compareChartStage'),browser=$('compareBrowseDialog');
 const browse=$('compareBrowse'),folderEntries=$('compareFolderEntries'),browseStatus=$('compareBrowseStatus');
 const browseApply=$('compareBrowseApply'),browseMore=$('compareBrowseMore'),browseRoot=$('compareBrowseRoot');
 let browseRequest=null,browseVersion=0,folderCurrent=null,pageOffset=null,staged=new Map(),mode='portfolio';
 $('compareChartClose').onclick=()=>chartDialog.close();
 chartDialog.addEventListener('close',()=>chartStage.replaceChildren());
 const allowed=new Set(['BN','N50','FIN','SEN']),maxSelection=4;
 let owner=null,active=false,generation=0,abort=null,busy=false,selected=new Map();
 let searchGeneration=0,searchAbort=null,searchTimer=null;
 function invalidate(){generation++;abort?.abort();abort=null;busy=false;}
 function count(){return selected.size;}
 function controls(){
  run.disabled=!active||busy||count()<2||count()>maxSelection;
  search.disabled=browse.disabled=!active||busy||count()===maxSelection;
  for(const x of form.querySelectorAll('[name=compareMode]')){x.disabled=busy;x.checked=x.value===mode;}
  run.textContent=mode==='individual'?'Run compare backtests':'Run portfolio backtest';
  for(const el of choices.querySelectorAll('input,button'))el.disabled=busy;
  for(const id of ['compareFrom','compareTo'])$(id).disabled=busy;
  $('compareSelectionCount').textContent=count()+' / '+maxSelection;
 }
 function cancelSearch(){
  searchGeneration++;clearTimeout(searchTimer);searchAbort?.abort();searchAbort=null;
  matches.replaceChildren();matches.hidden=true;
 }
 function clearResults(){
  if(chartDialog.open)chartDialog.close();
  result.replaceChildren();result.hidden=true;status.textContent='';
 }
 const reference=r=>r.name+' · '+r.instrument+' · …'+String(r.code).slice(-6);
 function stopBrowse(){browseVersion++;browseRequest?.abort();browseRequest=null;}
 function browseControls(){
  $('compareBrowseCount').textContent=staged.size+' to add · '+(maxSelection-count())+' slots available';
  browseApply.disabled=!staged.size||staged.size+count()>maxSelection;
  for(const c of folderEntries.querySelectorAll('input[type=checkbox]')){
   c.disabled=selected.has(c.value)||(!c.checked&&count()+staged.size>=maxSelection);
  }
 }
 async function browseFolder(folder,offset=0){
  stopBrowse();if(!browser.open||!active)return;
  const seq=browseVersion,request=new AbortController();browseRequest=request;
  folderCurrent=folder;pageOffset=null;browseMore.hidden=true;
  browseRoot.hidden=!folder;
  $('compareFolderName').textContent=folder?.name||'Library folders';
  if(!offset)folderEntries.replaceChildren();
  browseStatus.textContent='Loading saved folders…';
  try{
   const data=await quantSession.request('/api/workspace/strategies/compare-folders',{folder:folder?.folder_id??null,offset},request.signal);
   if(seq!==browseVersion||!browser.open||!active)return;
   if(!folder){
    if(!Array.isArray(data.folders))throw Error('invalid_folders');
    for(const f of [...data.folders,{folder_id:'unfiled',name:'Unfiled'}]){
     if(typeof f?.name!=='string'||typeof f.folder_id!=='string')continue;
     const button=node('button',f.name+' →');button.className='btn compare-folder-button';button.type='button';button.onclick=()=>browseFolder(f);
     folderEntries.append(button);
    }
    browseStatus.textContent='Open a folder. Your selection stays while switching folders.';
   }else{
    if(!Array.isArray(data.items)||data.items.length>20)throw Error('invalid_folder_entries');
    for(const row of data.items){
     if(!validRevision(row))continue;
     const label=node('label',''),check=node('input','');check.type='checkbox';check.value=row.strategy_id;
     check.checked=selected.has(row.strategy_id)||staged.has(row.strategy_id);
     check.onchange=()=>{
      if(check.checked&&count()+staged.size>=maxSelection){check.checked=false;return;}
      if(check.checked)staged.set(row.strategy_id,row);else staged.delete(row.strategy_id);
      browseControls();
     };
     label.append(check,node('span',reference(row)));folderEntries.append(label);
    }
    pageOffset=Number.isInteger(data.next_offset)&&data.next_offset===offset+20?data.next_offset:null;
    browseMore.hidden=pageOffset===null;
    browseStatus.textContent=folderEntries.children.length?'Select saved revisions from this folder.':'No supported saved revisions in this folder.';
   }
   browseControls();
  }catch(_){if(seq===browseVersion&&browser.open)browseStatus.textContent='The folder could not load. Go back and retry.';}
 }
 function closeBrowse(){stopBrowse();if(browser.open)browser.close();}
 browse.onclick=()=>{if(!active||busy||count()>=maxSelection||browser.open)return;staged.clear();browser.showModal();browseControls();browseFolder(null);};
 $('compareBrowseClose').onclick=closeBrowse;
 browser.addEventListener('close',()=>{stopBrowse();staged.clear();folderEntries.replaceChildren();});
 browseRoot.onclick=()=>browseFolder(null);
 browseMore.onclick=()=>{if(folderCurrent&&pageOffset!==null)browseFolder(folderCurrent,pageOffset);};
 browseApply.onclick=()=>{
  if(!active||busy||!browser.open||staged.size+count()>maxSelection)return;
  for(const [id,r] of staged)selected.set(id,{...r,weight:1});
  closeBrowse();clearResults();renderSelected();if(search.disabled)choices.querySelector('button')?.focus();else search.focus();
 };
 const validRevision=r=>r&&typeof r.strategy_id==='string'&&typeof r.name==='string'&&
     /^[a-f0-9]{64}$/.test(r.snapshot_hash)&&/^\d{24}$/.test(r.code)&&allowed.has(r.instrument);
 for(const field of form.querySelectorAll('[name=compareMode]'))field.onchange=()=>{
  if(!active||busy||!field.checked)return;
  mode=field.value==='individual'?'individual':'portfolio';clearResults();renderSelected();
 };

 function renderSelected(){
  const nodes=[];
  for(const [id,r] of selected){
   const inner=node('div','');inner.className='compare-pick';
   const title=node('strong',r.name);title.className='compare-identity';
   const identity=node('div','');identity.append(title,node('small',r.instrument+' · …'+r.code.slice(-6)));
   const wl=node('label','Weight × '),weight=node('input','');weight.type='number';weight.min='.1';weight.max='20';weight.step='.1';weight.value=r.weight;
   weight.setAttribute('aria-label','Weight for '+r.name);weight.oninput=()=>{r.weight=weight.valueAsNumber;clearResults();};
   const remove=node('button','Remove');remove.className='btn compare-remove';remove.type='button';remove.setAttribute('aria-label','Remove '+r.name);
   remove.onclick=()=>{if(!active||busy)return;selected.delete(id);clearResults();renderSelected();search.focus();};
   wl.append(weight);inner.append(identity);
   if(mode==='portfolio')inner.append(wl);else inner.classList.add('compare-unweighted');
   inner.append(remove);nodes.push(inner);
  }
  choices.replaceChildren(...nodes);
  if(!nodes.length)choices.append(node('p','Add 2–4 saved index strategies to compare.'));
  if(count()===maxSelection)searchStatus.textContent='Four strategies selected. Remove one to add another.';
  else if(!search.value)searchStatus.textContent='Search your saved index strategies, including older revisions.';
  controls();
 }
 function queueSearch(){
  cancelSearch();
  const query=search.value.trim(),seq=searchGeneration;
  if(!active||busy||count()>=maxSelection)return;
  if(query.length<2){
   searchStatus.textContent=query?'Type at least two characters.':'Search your saved index strategies, including older revisions.';
   return;
  }
  searchStatus.textContent='Searching saved strategies…';
  searchTimer=setTimeout(async()=>{
   if(seq!==searchGeneration||!active)return;
   const request=new AbortController();searchAbort=request;
   try{
    const data=await quantSession.request('/api/workspace/strategies/compare-search',{query},request.signal);
    if(seq!==searchGeneration||!active||request.signal.aborted)return;
    if(!Array.isArray(data.items)||data.items.length>8||typeof data.more!=='boolean')throw Error('invalid_search_receipt');
    const results=data.items.filter(r=>validRevision(r)&&!selected.has(r.strategy_id));
    searchStatus.textContent=results.length
     ? (data.more?'Showing up to eight matches. Refine your search for more.':results.length+' matching revisions.')
     : (data.more?'Try a more specific name or code.':'No additional matching revisions.');
    matches.replaceChildren(...results.map(r=>{
     const button=node('button','');button.type='button';button.className='compare-match';
     button.setAttribute('aria-label','Add '+reference(r));
     button.append(node('strong',r.name),node('span',r.instrument+' · …'+r.code.slice(-6)));
     button.onclick=()=>{
      if(!active||busy||seq!==searchGeneration||selected.has(r.strategy_id)||count()>=maxSelection)return;
      selected.set(r.strategy_id,{...r,weight:1});search.value='';cancelSearch();clearResults();renderSelected();
      if(search.disabled)choices.querySelector('button')?.focus();else search.focus();
     };
     return button;
    }));
    matches.hidden=!results.length;
   }catch(_){if(active&&seq===searchGeneration&&!request.signal.aborted)searchStatus.textContent='Saved strategy search is unavailable. Edit or retry your query.';}
   finally{if(searchAbort===request)searchAbort=null;}
  },180);
 }
 search.oninput=queueSearch;
 search.onkeydown=e=>{
  if(e.key==='Enter'){e.preventDefault();if(!matches.hidden&&matches.children.length===1)matches.firstElementChild.click();else matches.firstElementChild?.focus();}
  if(e.key==='Escape'){search.value='';queueSearch();}
 };
 for(const id of ['compareFrom','compareTo'])$(id).onchange=clearResults;
 const number=(x,digits=2)=>x===null||!Number.isFinite(x)?'—':new Intl.NumberFormat('en-IN',{maximumFractionDigits:digits}).format(x);
 const money=x=>'₹'+number(x);
 const pct=x=>x===null?'—':number(100*x)+'%';
 const fmtStatus=why=>({history_unavailable:'Historical data has gaps.',no_stored_backtest_range:'No verified stored range.',
  incompatible_session_or_spot_basis:'Trading sessions or data sources differ.',
  invalid_session_receipt:'The session receipt does not match.',
  missing_common_window:'Choose the same date range for all strategies.',
  incomplete_trade_result:'Trade results were incomplete.',
  unverified_scope:'The result was not bound to this saved revision.'}[why]||String(why).replaceAll('_',' '));
 function table(caption,cols,records){
  const box=node('div','');box.className='compare-table';
  const t=node('table','');t.setAttribute('aria-label',caption);
  const head=t.createTHead().insertRow();for(const col of cols){const th=node('th',col);th.scope='col';head.append(th);}
  for(const cells of records){const tr=t.createTBody().insertRow();for(const x of cells)tr.insertCell().textContent=String(x);}
  box.append(t);return box;
 }
 function chartPanel(a){
  const modes=node('div','');modes.className='compare-modes';modes.setAttribute('aria-label','Chart view');
  const pane=node('div','');pane.className='compare-chart';
  const blended=mode==='portfolio';
  const series=blended?[a.combined,...a.rows]:a.rows, colors=['#68ebad','#e1aa70','#70c6e8','#df90e3','#e7d265'];
  const seriesNames=blended?['Combined',...a.rows.map(r=>r.name)]:a.rows.map(r=>r.name);
  const legend=node('p','');legend.className='compare-legend';
  for(const [i,m] of seriesNames.entries()){
   const item=node('span','■ '+m);item.style.color=colors[i];legend.append(item);
  }
  const modeList=[['equity','Equity'],['underwater','Drawdown'],['daily','Daily P&L']];
  function chart(mode,label){
   for(const b of modes.children)b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
   const svgNS='http://www.w3.org/2000/svg';
   const el=(tag,props={})=>{const x=document.createElementNS(svgNS,tag);for(const [k,v] of Object.entries(props))x.setAttribute(k,String(v));return x;};
   const svg=el('svg',{viewBox:'0 0 660 250',role:'img','font-family':'system-ui, sans-serif',
    'aria-label':label+' by session, '+(blended?'combined and per strategy':'per strategy')});
   const points=series.map(row=>mode==='equity'?[0,...row[mode]]:row[mode]);
   const vals=points.flat(),ceil=Math.max(0,...vals),floor=Math.min(0,...vals);
   const spread=Math.max(ceil-floor,1), y=v=>224-(v-floor)*208/spread;
   const X=(i,len)=>75+i*576/Math.max(len-1,1);
   const ticks=[0];for(const val of [floor,ceil])if(ticks.every(other=>Math.abs(y(other)-y(val))>=17))ticks.push(val);
   for(const val of ticks){
    const level=y(val);svg.append(el('line',{x1:74,y1:level,x2:651,y2:level,stroke:val===0?'#8aa79b':'#334c42','stroke-dasharray':val===0?'5 4':'0'}));
    const text=el('text',{x:70,y:level+4,fill:'#b9cbc4','text-anchor':'end','font-size':'12'});text.textContent=money(val);svg.append(text);
   }
   for(const [i,data] of points.entries()){
    const d=data.map((v,j)=>X(j,data.length).toFixed(2)+','+y(v).toFixed(2)).join(' ');
    svg.append(el('polyline',{points:d,fill:'none',stroke:colors[i],'stroke-width':i===0?4:2,'stroke-linejoin':'round','stroke-linecap':'round'}));
   }
   for(const [j,d] of [[0,a.dates[0]],[1,a.dates.at(-1)]]){
    if(j===1&&a.dates.length===1)break;
    const text=el('text',{x:j?651:75,y:245,fill:'#b9cbc4','text-anchor':j?'end':'start','font-size':'12'});text.textContent=d;svg.append(text);
   }
   pane.replaceChildren(svg);
  }
  for(const [mode,label] of modeList){
   const b=node('button',label);b.type='button';b.className='btn';b.dataset.mode=mode;b.onclick=()=>chart(mode,label);modes.append(b);
  }
  const tools=node('div','');tools.className='compare-chart-tools';
  const expand=node('button','Expand chart'),save=node('button','Download 4K PNG'),feedback=node('small','');
  expand.type=save.type='button';expand.className=save.className='btn';
  feedback.setAttribute('role','status');
  expand.onclick=()=>{
   const svg=pane.firstElementChild;if(!svg||!expand.isConnected||!active||chartDialog.open)return;
   $('compareChartTitle').textContent=svg.getAttribute('aria-label');
   $('compareChartCaption').textContent=a.dates[0]+' to '+a.dates.at(-1)+' · Historical simulation';
   chartStage.replaceChildren(svg.cloneNode(true),legend.cloneNode(true));chartDialog.showModal();
  };
  save.onclick=async()=>{
   const version=generation,svg=pane.firstElementChild;if(!svg||!save.isConnected||!active)return;
   const valid=()=>version===generation&&active&&save.isConnected;
   save.disabled=true;feedback.textContent='Preparing 3840 × 2160 image…';
   let source=null,destination=null;
   try{
    const name=modes.querySelector('[aria-pressed=true]')?.textContent||'Equity';
    const ns='http://www.w3.org/2000/svg';
    const tag=(k,attrs={},label)=>{const n=document.createElementNS(ns,k);
     for(const [a,v] of Object.entries(attrs))n.setAttribute(a,String(v));if(label!==undefined)n.textContent=label;return n;};
    const doc=tag('svg',{viewBox:'0 0 720 405',width:3840,height:2160,'font-family':'system-ui, sans-serif'});
    doc.append(tag('rect',{width:720,height:405,fill:'#080d15'}),
     tag('text',{x:32,y:34,fill:'#f0f4fb','font-size':22,'font-weight':700},'Green Bull · '+name),
     tag('text',{x:32,y:57,fill:'#aebed1','font-size':13},a.dates[0]+' to '+a.dates.at(-1)+' · '+(blended?'Portfolio backtest':'Compare backtests')+' · Historical simulation'));
    const plot=svg.cloneNode(true);
    for(const [k,v] of Object.entries({x:12,y:65,width:696,height:250}))plot.setAttribute(k,v);
    doc.append(plot);
    for(const [i,label] of seriesNames.entries()){
     const x=32+(i%2)*350,y=333+Math.floor(i/2)*19;
     const shortened=Array.from(label).slice(0,36).join('')+(Array.from(label).length>36?'…':'');
     doc.append(tag('rect',{x,y:y-8,width:8,height:8,fill:colors[i]}),tag('text',{x:x+14,y,fill:'#d8e1eb','font-size':12},shortened));
    }
    const image=new Image();
    source=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(doc)],{type:'image/svg+xml;charset=utf-8'}));
    image.src=source;await image.decode();if(!valid())return;
    const canvas=document.createElement('canvas');canvas.width=3840;canvas.height=2160;
    const ctx=canvas.getContext('2d');if(!ctx)throw Error('no canvas');
    ctx.drawImage(image,0,0);
    const png=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
    if(!png)throw Error('export unavailable');if(!valid())return;
    destination=URL.createObjectURL(png);
    const link=document.createElement('a');link.href=destination;link.download='green-bull-portfolio-'+name.toLowerCase().replace(/[^a-z]+/g,'-')+'-4k.png';
    document.body.append(link);link.click();link.remove();feedback.textContent='4K PNG prepared.';
   }catch(_){if(valid())feedback.textContent='4K export could not finish. Try again.';}
   finally{if(source)URL.revokeObjectURL(source);if(destination)setTimeout(()=>URL.revokeObjectURL(destination),30000);if(valid())save.disabled=false;}
  };
  tools.append(expand,save,feedback);
  chart('equity','Equity');return [modes,tools,pane,legend];
 }
 function metricGrid(pairs){
  const host=node('dl','');host.className='compare-metrics';
  for(const [label,value] of pairs){const cell=node('div','');cell.append(node('dt',label),node('dd',value));host.append(cell);}
  return host;
 }
 function render(a,picks){
  result.replaceChildren();result.hidden=false;
  if(a.state!=='compared'){
   result.append(node('h3','Combined result unavailable'));
   for(const item of a.blocks){const name=picks.find(x=>x.strategy_id===item.strategy_id)?.name||'Saved strategy';
    const gap=item.gaps?.[0];result.append(node('p',name+' · '+fmtStatus(item.reason)+(gap?.date?' · '+gap.date:'')));}
   return;
  }
  if(mode==='individual'){
   result.append(node('h3','Side-by-side backtest comparison'),
    node('p',a.dates[0]+' to '+a.dates.at(-1)+' · '+a.dates.length+' common verified sessions · weights not applied'),
    table('Individual strategy results',['Strategy','Net P&L','Max drawdown','Win rate','Trades'],
      a.rows.map(r=>[r.name,money(r.net),money(r.drawdown),pct(r.win_rate),number(r.trades,0)])),
    node('h4','Performance by trading session'),...chartPanel(a));
   return;
  }
  const c=a.combined, ratio=(r,k)=>a.dates.length>=20?number(r[k]):'—';
  result.append(node('h3','Portfolio analysis'),node('p',a.dates[0]+' to '+a.dates.at(-1)+' · '+a.dates.length+' common verified sessions'),
   metricGrid([['Portfolio net',money(c.net)],['Max drawdown',money(c.drawdown)],['Trades',number(c.trades,0)],['Win rate',pct(c.win_rate)],['Profit factor',number(c.pf)],['Avg. P&L per trade',c.avg_trade===null?'—':money(c.avg_trade)]]),
   node('h4','Performance by trading session'),...chartPanel(a));
  for(const r of a.rows){
   const item=node('details','');item.className='compare-breakdown';
   const heading=node('summary','');heading.append(node('strong',r.name),node('span',money(r.net)));
   item.append(heading,node('p',r.instrument+' · Weight ×'+number(r.weight)+' · '+r.source.replaceAll('_',' ')),
    metricGrid([['Weighted net',money(r.net)],['Max drawdown',money(r.drawdown)],['Trades',number(r.trades,0)],['Win rate',pct(r.win_rate)],['Gross wins',money(r.positive)],['Gross losses',money(r.negative)],['Profit factor',number(r.pf)],['Annualized Sharpe',ratio(r,'sharpe')],['Calmar',ratio(r,'calmar')]]));
   result.append(item);
  }
  const corr=node('details','');corr.className='compare-breakdown';corr.append(node('summary','Daily P&L correlation'),
   table('Correlation matrix',['Strategy',...a.rows.map(r=>r.name)],
    a.correlation.map((vals,i)=>[a.rows[i].name,...vals.map(x=>number(x))])),
   node('p','1 = move together; −1 = move opposite. A dash means correlation cannot be calculated.'));
  result.append(corr);
  if(a.dates.length<20)result.append(node('p','Short sample: Sharpe and Calmar are withheld. Do not infer repeatable performance from this range.'));
  result.append(node('p','Historical simulations run separately. Weights scale P&L only; no shared portfolio margin or live orders.'));
 }
 $('compareGoLibrary').onclick=()=>showQuantPage('pre');
 $('libraryOpenCompare').onclick=()=>showQuantPage('quant-compare');
 form.onsubmit=async e=>{
  e.preventDefault();
  if(!active||busy||count()<2||count()>4)return;
  const picks=[...selected.values()].map(r=>({...r,weight:mode==='individual'?1:r.weight}));
  const from=$('compareFrom').value,to=$('compareTo').value;
  if(from&&to&&from>to){status.textContent='Start date must be before or equal to end date.';return;}
  if(picks.some(p=>!Number.isFinite(p.weight)||p.weight<.1||p.weight>20)){status.textContent='Each weight must be between 0.1 and 20.';return;}
  invalidate();cancelSearch();search.value='';searchStatus.textContent='';
  const gen=generation;abort=new AbortController();busy=true;controls();result.hidden=true;result.replaceChildren();
  const replies=[];
  try{
   for(let j=0;j<picks.length;j++){
    const p=picks[j];if(!active||gen!==generation)return;
    status.textContent='Running '+(j+1)+' of '+picks.length+' · '+p.name+'…';
    let r;
    try{
     r=await quantSession.request('/api/workspace/backtest/saved',
      {strategy_id:p.strategy_id,snapshot_hash:p.snapshot_hash,normal_from:from,normal_to:to},abort.signal);
    }catch(e){
     if(!active||gen!==generation)return;
     render({state:'unavailable',blocks:[{strategy_id:p.strategy_id,reason:e.message}]},picks);
     status.textContent='Comparison stopped. No combined result.';
     return;
    }
    if(!active||gen!==generation)return;
    if(r.normal_dates?.first!==from||r.normal_dates?.last!==to||r.strategy_id!==p.strategy_id||
       r.snapshot_hash!==p.snapshot_hash||r.instrument!==p.instrument||r.archive_source!=='existing_archive'||
       r.execution_eligible!==false||r.live_orders_enabled!==false||r.backtest_performed!==true){
      const matched=r.normal_dates?.first===from&&r.normal_dates?.last===to&&r.strategy_id===p.strategy_id&&r.snapshot_hash===p.snapshot_hash&&r.instrument===p.instrument&&r.archive_source==='existing_archive'&&r.execution_eligible===false&&r.live_orders_enabled===false;
      render({state:'unavailable',blocks:[{strategy_id:p.strategy_id,reason:matched?r.dataset?.state||'history_unavailable':'unverified_scope',gaps:matched&&Array.isArray(r.dataset?.gaps)?r.dataset.gaps:[]}]},picks);
      status.textContent='Comparison stopped. No combined result.';
      return;
    }
    replies.push(r);
   }
   const actualFrom=from||replies[0]?.dataset?.scope?.first, actualTo=to||replies[0]?.dataset?.scope?.last;
   if(!actualFrom||!actualTo||replies.some(r=>r.dataset?.scope?.first!==actualFrom||r.dataset?.scope?.last!==actualTo)){
    status.textContent='Archives resolved to different ranges. Choose a common From and Through date.';return;
   }
   const summary=compareSavedRevisions(picks,replies.map(r=>({...r,normal_dates:{first:actualFrom,last:actualTo}})),actualFrom,actualTo);
   render(summary,picks);status.textContent=summary.state==='compared'?'Comparison complete.':'Comparison unavailable for the selected dates.';
  }catch(e){if(active&&gen===generation)status.textContent=e.message;}
  finally{if(active&&gen===generation){busy=false;controls();}}
 };
 return {
  fromSelection(items,target){if(!active||busy||!Array.isArray(items)||items.length<2||items.length>maxSelection||!items.every(validRevision))return;
   selected=new Map(items.map(row=>[row.strategy_id,{...row,weight:1}]));
   mode=target==='individual'?'individual':'portfolio';clearResults();renderSelected();
  },
  bind(uid){if(!uid||uid!==owner){invalidate();cancelSearch();closeBrowse();owner=uid;active=false;selected.clear();mode='portfolio';choices.replaceChildren();clearResults();form.reset();searchStatus.textContent='';controls();}},
  show(page){const next=page==='quant-compare'&&!!owner;if(next===active)return;invalidate();cancelSearch();active=next;search.value='';if(next)renderSelected();else{closeBrowse();clearResults();controls();}}};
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
 quantLibrary.show(page);quantCompare.show(page);if(!enteredWithRevision||page!=='paper')quantPaper.show(page);quantAccount.show(page);quantPortfolio.show(page);quantPortfolioAnalytics.show(page);quantMarket.show(page);quantData.show(page);quantAlerts.show(page);quantPopup.render();
 const preview=$('#quantPopupEvidence');preview.replaceChildren();preview.hidden=true;
 quantNavigation.show(page);
 if(changed)window.scrollTo({top:0,behavior:'instant'});
 if(page==='scan'&&loadLibrary)quantResearch.refresh();
}
const quantSymbolPattern=/^[A-Z0-9][A-Z0-9&._-]{0,39}$/;
function quantValidInstrument(item){
 return !!item&&typeof item.symbol==='string'&&
  (item.exchange==='INDEX'?Object.hasOwn(GB_HOME_INDEX_NAMES,item.symbol):
   ['NSE','BSE'].includes(item.exchange)&&quantSymbolPattern.test(item.symbol));
}
const quantSearch=(()=>{
 const bindings=[],global=$('#gs'),slot=$('.gsearch');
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
 return {
  dismiss(){for(const b of bindings)b.dismiss();},
  enable(value){enabled=value;slot.hidden=!value;if(!value)for(const b of bindings)b.reset();}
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
function showQuantAuth(visible,notice=''){
 $('#auth').hidden=!visible;$('#quantAuthNotice').textContent=notice;
 if(!visible){$('#login').reset();$('#signup').reset();$('#deskRegistration').open=false;}
}
function setAuthBusy(busy){
 authBusy=busy;
 for(const id of ['login','signup'])$('#'+id).querySelector('button').disabled=busy;
 $('#quantSignOut').disabled=busy;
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
 quantNavigation.enable(false);$('#quantCopilot').hidden=true;$('#t-home').hidden=false;$('#quantSignOut').hidden=!logoutUnconfirmed;
 for(const tab of Object.keys(quantPages))if(tab!=='home')$('#t-'+tab).hidden=true;
 quantWarm.stop();quantSession.suspend();quantBuilder.suspend();clearQuantChart();
 quantResearch.suspend();quantResearch.show(null);quantPaper.show(null);quantCompare.show(null);quantAccount.show(null);quantPortfolioAnalytics.show(null);quantMarket.show(null);quantData.show(null);quantAlerts.show(null);quantPopup.stop();
 $('#quantPopupEvidence').replaceChildren();$('#quantPopupEvidence').hidden=true;
}
function clearStoredAccount(){
 quantPopup.stop(true);quantSession.enable(null);quantResearch.enable(null);quantBuilder.bind(null);quantLibrary.bind(null);quantCompare.bind(null);quantPaper.bind(null);quantAccount.bind(null);quantPortfolio.bind(null);
 clearQuantInstrument();quantIndexSnapshot=null;gbQuantPage='home';$('#dinfo').replaceChildren();
}
function clearQuantSession(notice=''){
 gbHomeGeneration++;mustSignIn=true;suspendQuantSession();clearStoredAccount();
 $('#t-home').replaceChildren(ptitle('সাইন ইন দরকার','আগের অ্যাকাউন্ট দিয়ে সাইন ইন করো।'));
 showQuantAuth(!document.hidden,notice);
}
async function bootQuantShell(expected=null){
 if(logoutUnconfirmed)return;
 if(mustSignIn&&expected===null){clearQuantSession($('#quantAuthNotice').textContent);return;}
 suspendQuantSession();showQuantAuth(false);
 const generation=gbHomeGeneration+1;
 const snapshot=await bootQuantHome(expected);
 if(generation!==gbHomeGeneration||document.hidden)return;
 if(!snapshot){clearStoredAccount();return;}
 if(snapshot.uid!==quantSession.account()){clearQuantInstrument();gbQuantPage='home';}
 quantIndexSnapshot=snapshot.rows;
 quantSession.enable(snapshot.uid,snapshot.role);quantResearch.enable(snapshot.uid);quantBuilder.bind(snapshot);quantLibrary.bind(snapshot.uid);quantCompare.bind(snapshot.uid);quantPaper.bind(snapshot.uid);quantAccount.bind(snapshot);quantPortfolio.bind(snapshot.uid);$('#quantCopilot').hidden=false;quantPopup.bind(snapshot.uid);
 quantNavigation.enable(true);$('#quantSignOut').hidden=false;
 if(gbQuantPage==='mchart')openQuantChart();else showQuantPage(gbQuantPage,gbQuantPage==='scan');
 quantWarm.start(snapshot);
}
for(const id of ['login','signup'])$('#'+id).onsubmit=async event=>{
 event.preventDefault();
 const form=event.currentTarget;
 if(authBusy||form.closest('#auth').hidden||document.hidden)return;
 const attempt=++authAttempt,fields=new FormData(form);
 form.elements.password.value='';
 if(id==='signup')form.elements.invite.value='';
 setAuthBusy(true);$('#quantAuthNotice').textContent='অ্যাকাউন্ট যাচাই চলছে…';
 try{
  const data=await canonicalAuth(id,Object.fromEntries(fields));
  if(attempt!==authAttempt||document.hidden)return;
  form.reset();
  if(id==='signup'){
   $('#deskRegistration').open=false;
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
$('#quantSignOut').onclick=async()=>{
 if(authBusy||$('#quantSignOut').hidden||document.hidden)return;
 const attempt=++authAttempt;
 logoutUnconfirmed=true;mustSignIn=true;gbHomeGeneration++;
 suspendQuantSession();clearStoredAccount();showQuantAuth(false);setAuthBusy(true);
 $('#t-home').replaceChildren(ptitle('সাইন আউট','সেশন বন্ধ করা হচ্ছে…'));
 try{
  const result=await canonicalAuth('logout',{});
  if(result.ok!==true)throw Error('Sign-out not confirmed');
  logoutUnconfirmed=false;clearQuantSession();
 }catch(_){
  $('#t-home').replaceChildren(ptitle('সাইন আউট নিশ্চিত হয়নি','নেটওয়ার্ক ফিরে এলে আবার সাইন আউট চাপো।'));
 }finally{if(attempt===authAttempt)setAuthBusy(false);}
};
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

def _hash(value):
    return "'sha256-"+base64.b64encode(sha256(value.encode("utf-8")).digest()).decode()+"'"


@lru_cache(maxsize=1)
def quant_lab_preview_document():
    """Assemble enabled native destinations against the canonical account and store."""
    template=(_ROOT/"index.html").read_text(encoding="utf-8")
    if template.count("@@CSS@@")!=1 or template.count("@@JS@@")!=1:
        raise RuntimeError("Original Quant Lab shell markers changed")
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
.quant-builder-runbar{position:fixed;inset-inline:8px;bottom:calc(74px + env(safe-area-inset-bottom));z-index:33;
 display:flex;align-items:center;gap:12px;padding:7px 11px;background:#05110bf4;border:1px solid var(--ln2);border-radius:16px}
.quant-builder-runbar button{flex:none}
.quant-builder-runbar span{min-width:0;color:var(--mut);font-size:.78rem}
#builderSavedActions details{scroll-margin-top:calc(var(--gb-header-height,150px) + 8px)}
@media(min-width:900px){.quant-builder-runbar{left:252px;right:22px;bottom:14px}}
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
#side[hidden],#bnav[hidden],#menubtn[hidden],#gbQuickBar[hidden],#drawer:not([open]){display:none!important}
#quantNav{position:static;display:block;height:auto;width:auto;margin:0;padding:0;overflow:visible;background:transparent;border:0;border-radius:0;box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none}
#quantNav .ni{min-height:42px;margin:1px 0;flex-direction:row;justify-content:flex-start;gap:11px;font-size:13px;letter-spacing:0;padding:8px 12px;border-radius:8px}
#quantNav .ni>span:first-child{flex:none;display:grid;place-items:center}
#quantNav .ni svg{display:block;width:18px;height:18px}
#quantNav .ngrp{margin-top:16px}
#quantNav button:focus-visible,#menubtn:focus-visible,#bnav button:focus-visible,#quantMenuClose:focus-visible{outline:2px solid #3fe49d;outline-offset:-2px}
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
#quantSignOut{margin-inline-start:auto;font-size:12px;padding-inline:8px}
#drawer{box-sizing:border-box;inset:0 auto 0 0;margin:0;width:min(310px,86vw);height:100%;height:100dvh;max-height:none;max-width:none;border:0;border-right:1px solid var(--ln2);padding:0;background:#04100a;color:inherit;overflow:hidden}
#drawer[open]{display:flex;flex-direction:column}
#drawer::backdrop{background:#000b}
#drawer .dhead{padding:10px 12px;border-bottom:1px solid var(--ln2)}
#quantMenuClose{min-width:44px;min-height:44px}
#quantDrawerScroll{min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:0 8px calc(14px + env(safe-area-inset-bottom))}
html:has(#drawer[open]){overflow:hidden}
#bnav .bull{margin:0;height:44px;flex:1 0 44px;align-self:center;border:0;box-shadow:none;border-radius:12px;background:transparent}
#bnav .bull svg{width:26px;height:26px}
@media(max-width:899px){
 header.top #menubtn{display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px;flex:none}
 header.top .brand{flex:1 1 0;min-width:0}
 header.top .gsearch:not([hidden]){flex:0 0 100%}
 header.top #dinfo{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 #gbQuickBar:not([hidden]){display:flex;padding:4px 6px;border-radius:7px;gap:6px;min-height:0}
 #gbQuickTabs button{min-height:38px}
 #quantCopilot #gbLauncher{bottom:calc(76px + env(safe-area-inset-bottom))}
 #quantCopilot #gbPopupAlert{bottom:calc(126px + env(safe-area-inset-bottom))}
 #quantCopilot #gbPanel{bottom:calc(72px + env(safe-area-inset-bottom));max-height:calc(100dvh - 86px - env(safe-area-inset-bottom))}
}
@media(min-width:900px){
 header.top:has(#gbQuickBar:not([hidden])){height:auto;min-height:62px;flex-wrap:wrap}
 body.quant-signed-in #side{display:block;top:calc(var(--gb-header-height,108px) + 12px);width:224px}
 body.quant-signed-in #side #quantNav .ngrp{display:block}
 body.quant-signed-in #side #quantNav .ni{justify-content:flex-start;padding:8px 12px}
 body.quant-signed-in #side #quantNav .ni span{display:grid}
 body.quant-signed-in main{margin-left:252px}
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
#t-pre #deskLibrary{max-width:70rem;margin-inline:auto;padding:clamp(.85rem,3vw,1.65rem);box-sizing:border-box}
#t-pre .vault-head{border:1px solid #2c5d4b;border-radius:1.1rem;padding:1.05rem 1.15rem;background:linear-gradient(120deg,#173a2e,#10221c 72%);margin-bottom:.95rem}
#t-pre .vault-head h3{font-size:clamp(1.55rem,4vw,2.25rem);line-height:1.1;margin:.35rem 0 .45rem;letter-spacing:-.025em}
#t-pre .vault-head p,#t-pre .vault-meta{margin:0;color:#bdcfc5}
#t-pre .vault-kicker{font-size:.7rem;letter-spacing:.12em;font-weight:750;color:#81eabb}
#t-pre .vault-tools{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:.55rem;align-items:start}
#t-pre :is(.vault-import,.vault-draft,.vault-card-more)>summary{cursor:pointer;padding:.55rem 0;color:#cfe3d9;min-height:1.5rem}
#t-pre .vault-tools .vault-import{min-width:0}
#t-pre .vault-draft{font-size:.85rem;margin:.25rem 0 .5rem}
#t-pre .vault-import-row{display:flex;gap:.5rem;flex-wrap:wrap}
#t-pre .vault-import-row input{width:min(100%,17rem)}
#t-pre .vault-filters{display:grid;grid-template-columns:minmax(0,1fr) minmax(7.4rem,10rem);gap:.55rem;margin:.6rem 0 .85rem}
#t-pre .vault-filters label{display:grid;gap:.32rem;min-width:0;font-size:.77rem;font-weight:650;color:#bad0c6}
#t-pre .vault-filters :is(input,select){width:100%;box-sizing:border-box}
#t-pre .vault-list-head{display:flex;justify-content:space-between;align-items:center;color:#b9cec3;margin:.35rem 0 .6rem}
#t-pre .vault-list-head h4{font-size:1rem;margin:0;color:#eef8f2}
#t-pre #libraryStatus:empty{display:none}
#t-pre .vault-list{display:grid;gap:.7rem}
#t-pre .vault-strategy{min-width:0;border:1px solid #335448;background:#0f201b;border-radius:.9rem;padding:.85rem .9rem}
#t-pre .vault-strategy[hidden],#t-pre #libraryNoMatch[hidden]{display:none!important}
#t-pre .vault-card-head{display:flex;align-items:baseline;justify-content:space-between;gap:.66rem;margin-bottom:.22rem}
#t-pre .vault-card-head h5{min-width:0;font-size:1.05rem;line-height:1.25;margin:0;color:#f1fbf6}
#t-pre .vault-privacy{white-space:nowrap;border:1px solid #406053;background:#1a3128;color:#c3ddcf;padding:.18rem .55rem;border-radius:999px;font-size:.74rem}
#t-pre [data-visibility=public] .vault-privacy{color:#8df4c6;border-color:#4da980}
#t-pre .vault-meta{font-size:.78rem}
#t-pre .vault-backtest-stats{margin:.62rem 0 .28rem;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.34rem}
#t-pre .vault-backtest-stats>div{min-width:0;padding:.36rem .43rem;border:1px solid #304e42;border-radius:.5rem;background:#172b23}
#t-pre .vault-backtest-stats dt{font-size:.68rem;color:#bbd5c7}
#t-pre .vault-backtest-stats dd{font-size:.88rem;font-weight:750;margin:.16rem 0 0;font-variant-numeric:tabular-nums}
#t-pre .vault-backtest-window{font-size:.72rem;color:#c4d3cb;margin:.3rem 0 .4rem}
#t-pre .vault-card-actions{display:flex;flex-wrap:wrap;gap:.5rem;margin:.7rem 0 .37rem}
#t-pre .vault-card-actions :is(a,button),#t-pre .vault-secondary-actions button{min-height:44px;box-sizing:border-box;padding:.48rem .62rem;display:inline-flex;align-items:center;text-align:left;border-radius:.53rem}
#t-pre .vault-card-actions .vault-primary{border:1px solid #63e2ae;background:#64e5ae;color:#09241b;text-decoration:none;font-weight:750}
#t-pre .vault-card-more{border-top:1px solid #27443a;font-size:.83rem}
#t-pre .vault-card-more>summary{font-weight:650}
#t-pre .vault-code{overflow-wrap:anywhere;color:#c7d7ce;user-select:text}
#t-pre .vault-secondary-actions{display:flex;gap:.45rem;flex-wrap:wrap}
#t-pre .vault-review{overflow:auto}
#t-pre .vault-empty{padding:.65rem .2rem;color:#ceddd4}
#t-pre .vault-list-actions{display:flex;align-items:center;gap:.65rem}
#t-pre #deskLibrary #libraryRefresh{font-size:.78rem;min-height:2.25rem;padding:.25rem .55rem}
#t-pre .vault-tools{margin-top:.7rem;grid-template-columns:1fr;border-top:1px solid #345246}
#t-pre .vault-head{display:flex;justify-content:space-between;align-items:center;gap:.6rem;padding:.85rem .9rem;margin-bottom:.72rem}
#t-pre .vault-head h3{font-size:clamp(1.25rem,4vw,2rem);margin:.22rem 0 0}
#t-pre .vault-head>div{min-width:0;overflow-wrap:normal;word-break:normal}#t-pre .vault-head .vault-kicker{display:block;line-height:1.2}
#t-pre .vault-kicker{font-size:.62rem}
#t-pre #deskLibrary #libraryOpenCompare{width:auto;min-width:0;flex:0 0 auto;margin:0;padding:.35rem .55rem;font-size:.8rem;align-items:center;min-height:2.25rem;gap:.28rem}
@media(max-width:375px){#t-pre .vault-filters{grid-template-columns:1fr}#t-pre .vault-card-actions :is(a,button){flex-grow:1}}
#t-pre .vault-folderbar{display:flex;align-items:flex-end;gap:.4rem;flex-wrap:wrap;margin:.75rem 0}
#t-pre .vault-folderbar[hidden],#t-pre .vault-foldermanage[hidden]{display:none!important}
#t-pre .vault-folderbar label{display:grid;gap:.2rem;flex:1 1 8.5rem;font-size:.77rem;color:#b9d2c6}
#t-pre .vault-folderbar button[aria-pressed=true]{color:#aff3d5;border-color:#74bc9d}
#t-pre .vault-foldermanage summary{padding:.4rem 0;font-size:.84rem;cursor:pointer}
#t-pre .vault-foldermanage p,#t-pre .vault-note{font-size:.8rem;color:#bcd1c6;margin:.35rem 0}
#t-pre .vault-organization{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:.45rem;align-items:end;margin:.6rem 0}
#t-pre .vault-organization label{display:grid;gap:.25rem;min-width:0}
#t-pre .vault-organization input,#t-pre .vault-organization select{width:100%;box-sizing:border-box}
#t-pre #deskLibrary #libraryOpenCompare{display:inline-flex;justify-content:space-between;white-space:nowrap;text-align:left;border-color:#467c66;background:#142b22;color:#a8f4ce;font-weight:700;border-radius:.6rem;min-width:max-content;min-height:44px}
#t-quant-compare{box-sizing:border-box;max-width:70rem;margin-inline:auto;padding:clamp(.85rem,3vw,1.65rem)}
#t-quant-compare .vault-compare-head{margin-bottom:.75rem;border:1px solid #2c5d4b;padding:1rem;border-radius:1rem;background:#16392d}
#t-quant-compare .vault-compare-head span{font-size:.72rem;letter-spacing:.11em;font-weight:750;color:#81eabb}
#t-quant-compare .vault-compare-head h2{margin:.4rem 0}#t-quant-compare .vault-compare-head p{margin:0;color:#c2d5cc}
#t-quant-compare fieldset{border:0;margin:0;padding:0;min-width:0}#t-quant-compare legend{font-size:1rem;font-weight:750;margin-bottom:.45rem}
#t-quant-compare .compare-pick{display:flex;align-items:center;justify-content:space-between;gap:.5rem;padding:.52rem 0;border-bottom:1px solid #345047}
#t-quant-compare .compare-pick label:first-child{display:flex;align-items:center;gap:.6rem;min-width:0;overflow-wrap:anywhere}
#t-quant-compare .compare-pick input[type=number]{width:4.3rem;margin-left:.35rem}
#t-quant-compare .compare-dates{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.55rem;margin-top:.8rem}
#t-quant-compare .compare-dates label{display:grid;gap:.35rem;min-width:0}
#t-quant-compare :is(input[type=date],input[type=number]){min-height:2.75rem;box-sizing:border-box;max-width:100%;background:#101f18;color:#edf7f0;border:1px solid #446657;border-radius:.45rem;padding:.4rem}
#t-quant-compare .compare-table{overflow-x:auto;max-width:100%;margin:.75rem 0}
#t-quant-compare table{border-collapse:collapse;width:100%;font-size:.88rem}#t-quant-compare :is(td,th){padding:.45rem;text-align:left;border-bottom:1px solid #3a574a;white-space:nowrap}
#t-quant-compare svg{display:block;width:100%;height:auto;max-height:16rem;background:#101c18;border-radius:.6rem}#t-quant-compare .compare-legend{display:flex;flex-wrap:wrap;gap:.5rem .9rem}
#t-pre .vault-folderstrip{display:grid;grid-template-columns:repeat(auto-fit,minmax(8rem,1fr));gap:.36rem;margin:.35rem 0 .8rem}
#t-pre .vault-folderstrip[hidden]{display:none!important}
#t-pre #deskLibrary .vault-folderstrip button{display:flex;align-items:center;justify-content:space-between;gap:.42rem;text-align:left;font-size:.8rem;border-radius:.58rem;min-height:2.55rem;padding:.4rem .55rem}
#t-pre #deskLibrary .vault-folderstrip button[aria-pressed=true]{border-color:#79dfae;background:#1a402f;color:#c1f7dd}
#t-pre .vault-folderstrip small{background:#294438;border-radius:999px;padding:.08rem .35rem;color:#c3ded0;font-variant-numeric:tabular-nums}
#t-quant-compare .compare-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(8rem,1fr));gap:.5rem;margin:.75rem 0}
#t-quant-compare .compare-metrics>div{border:1px solid #345448;border-radius:.65rem;background:#13251f;padding:.55rem .65rem;min-width:0}
#t-quant-compare .compare-metrics dt{color:#bbd5c8;font-size:.77rem}
#t-quant-compare .compare-metrics dd{margin:.32rem 0 0;font-weight:750;font-variant-numeric:tabular-nums}
#t-quant-compare .compare-modes{display:flex;flex-wrap:wrap;gap:.35rem;margin:.3rem 0 .55rem}
#t-quant-compare .compare-modes button[aria-pressed=true]{background:#60dba5;color:#10281e}
#t-quant-compare .compare-breakdown{border:1px solid #335448;border-radius:.7rem;background:#11221b;margin:.55rem 0;padding:.55rem .72rem}
#t-quant-compare .compare-breakdown summary{cursor:pointer;padding:.35rem 0;min-height:1.9rem;color:#e6f6ee}
#t-quant-compare .compare-breakdown summary span{margin-left:.6rem;color:#9ae7b9}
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
    template=template.replace(mobile,'<nav id="bnav" aria-label="Main shortcuts" hidden></nav>',1)
    template=template.replace(drawer,
        '<dialog id="drawer" aria-labelledby="quantDrawerTitle">'
        '<div class="dhead"><b id="quantDrawerTitle">Green Bull</b>'
        '<button type="button" class="ibtn" id="quantMenuClose" aria-label="Close menu" autofocus></button>'
        '</div><div id="quantDrawerScroll"></div></dialog>',1)
    template=template.replace(menu,
        '<button type="button" class="ibtn mob" id="menubtn" aria-label="Menu" aria-haspopup="dialog" '
        'aria-controls="drawer" aria-expanded="false" hidden></button>',1)
    template=template.replace('id="gbQuickBar" class="gb-quick-bar"','id="gbQuickBar" class="gb-quick-bar" hidden',1)
    template=template.replace('<div class="gsearch">','<div class="gsearch" hidden>',1)
    template=template.replace('placeholder="স্টক বা পেজ খুঁজুন  ( / )"',
        'aria-label="Search Stock Universe" placeholder="Search symbol or company"',1)
    template=template.replace('id="gsr" hidden','id="gsr" class="quant-suggest" hidden',1)
    auth=DESK_AUTH_HTML.replace('<section id="auth"', '<section id="auth" class="card" hidden', 1)
    auth=auth.replace('<h2 id="deskSignInTitle">Sign in</h2>',
        '<h2 id="deskSignInTitle">Sign in</h2><p id="quantAuthNotice" role="status"></p>',1)
    session_control='<button class="btn" id="quantSignOut" type="button" hidden>Sign out</button>'
    test_badge='<p id="quantBuildMark" class="note">BROWSER TEST BUILD · Live order placement is disabled.</p>'
    template=template.replace('</header>',session_control+'</header>',1)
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
    library_only, divider, _legacy_trading = STRATEGY_LIBRARY_HTML.partition(
        '<div class="desk-panel" id="deskPaper"')
    if not divider:
        raise RuntimeError("Shared Library and legacy trading boundary changed")
    template=template.replace(native_library,'<section id="t-pre" aria-label="Strategy Library" hidden>'+
                              library_only+'</section>',1)
    native_paper='<section id="t-paper" hidden></section>'
    if template.count(native_paper)!=1:
        raise RuntimeError("Original run review section marker changed")
    template=template.replace(native_paper,PORTFOLIO_COMPARE_HTML+PAPER_REVIEW_HTML,1)
    for key,section in (("profile",PROFILE_HTML),("settings",SETTINGS_HTML)):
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
    template=template.replace(slot,'<section id="t-sai" aria-label="GB AI" hidden><h2>GB AI</h2>'
        '<p>Ask about a stored instrument, company news or the draft in Strategy Builder. No wake phrase required.</p>'
        '<button class="btn" id="quantCopilotOpen" type="button">Open GB AI chat</button> '
        '<button class="btn" id="quantCopilotPrefs" type="button">GB AI settings</button></section>'
        '<div id="quantCopilot" hidden>'+GB_POPUP_PREVIEW_HTML+BUILDER_CHAT_HTML+'</div>',1)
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
        + '<div class="quant-builder-runbar"><button type="button" class="btn p" id="quantBuilderBacktest" aria-controls="builderSavedActions">▶ Backtest</button>'
        '<span>Saved revision only</span></div></section>',1).replace(native_results,
        '<section id="t-res" class="gb-builder" aria-label="Backtest Results" hidden><h2>Backtest Results</h2>'
        '<p>Uses the archive already on the server. Only an exact saved strategy revision can be tested.</p>'
        '<label>Saved strategy <select id="quantResultsChoice" disabled><option>Choose a saved revision</option></select></label>'
        '<button class="btn" type="button" id="quantResultsRefresh">Refresh saved revisions</button>'
        '<p id="quantResultsStatus" role="status"></p><div id="quantResultsReport"></div></section>',1)
    template=template.replace("<title>Green Bull Algo Builder</title>",
                              "<title>Green Bull The Quant Analysis Lab</title>",1)
    template=template.replace("@@CSS@@",css+QUANT_TERMINAL_CSS,1).replace("@@JS@@",js,1)
    script_body=template.split("<script>",1)[1].split("</script>",1)[0]
    policy=("default-src 'none'; script-src "+_hash(script_body)+"; style-src 'unsafe-inline'; font-src data:; "
            "img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return template,policy

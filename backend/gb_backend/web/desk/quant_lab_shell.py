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
from ..desk_gb_ai import AI_CSS, GB_POPUP_PREVIEW_HTML, WORKSPACE_COPILOT_HTML, WORKSPACE_COPILOT_JS
from .chart_divergence import JS as DIVERGENCE_JS
from .multicase_coordination_view import JS as MULTICASE_COORDINATION_JS
from .retained_index_stress_view import HTML as RETAINED_STRESS_HTML, JS as RETAINED_STRESS_JS
from .advanced_chart_research import HTML as ADVANCED_RESEARCH_HTML, JS as ADVANCED_RESEARCH_JS, CSS as ADVANCED_RESEARCH_CSS
from . import historical_stress_view
from .quant_terminal_theme import CSS as QUANT_TERMINAL_CSS
from .quant_route_state import JS as QUANT_ROUTE_STATE_JS
from .quant_blind_audit import HTML as BLIND_AUDIT_HTML, JS as BLIND_AUDIT_JS
from .prepared_latency_view import JS as PREPARED_LATENCY_JS
from .configured_alerts import HTML as CONFIGURED_ALERT_HTML, JS as CONFIGURED_ALERT_JS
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
function quantHomeMoverRows(b){
 const symbol=/^[A-Z0-9][A-Z0-9&._-]{0,39}$/,seen=new Set();
 if(!b||b.state!=='observed_sample')return null;
 for(const [rows,count,sign] of [[b.leaders,b.advancing,/^[0-9]+[.][0-9]{4}$/],[b.laggards,b.declining,/^-[0-9]+[.][0-9]{4}$/]]){
  if(!Array.isArray(rows)||rows.length>Math.min(8,count))return null;
  for(const row of rows){
   if(!row||typeof row.symbol!=='string'||!symbol.test(row.symbol)||typeof row.change_pct!=='string'||!sign.test(row.change_pct)||
      !Number.isFinite(Number(row.change_pct))||seen.has(row.symbol))return null;
   seen.add(row.symbol);
  }
 }
 return {leaders:b.leaders,laggards:b.laggards};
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
   const movers=quantHomeMoverRows(b);
   if(!movers)breadth.append(h('p',{class:'muted'},'Stored mover evidence unavailable.'));
   else for(const [title,rows] of [['Advancers · matched closes',movers.leaders],['Decliners · matched closes',movers.laggards]]){
    if(!rows.length)continue;
    breadth.append(h('h4',{},title));
    for(const row of rows)breadth.append(h('div',{class:'rowl'},
     h('button',{class:'btn s',type:'button',on:{click:()=>{
      if(generation===gbHomeGeneration&&root.contains(plot))openQuantInstrument({exchange:'NSE',symbol:row.symbol});
     }}},row.symbol),h('b',{},row.change_pct+'%')));
   }
   breadth.append(h('p',{class:'muted'},'Matched stored closes only; not adjusted total returns.'));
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
<p role="status" id="quantPaperStatus"></p></section>
<section id="quantLiveControls" hidden><p>Read-only readiness for the exact saved revision and saved primary route. No broker feed or Live order is started.</p>
<button class="btn" id="quantLivePrepare" type="button" disabled>Check Live readiness</button>
<p role="status" id="quantLiveStatus"></p><p role="status" id="quantLiveRisk"></p>
<button class="btn" id="quantLiveSettings" type="button" disabled>Open Advanced Order Settings</button></section></div>
<section class="card" id="quantRunEvidence" aria-label="Stored checkpoint evidence" hidden>
<p id="quantRunEvidenceStatus" role="status"></p><div id="quantRunChart"></div><div id="quantRunMarks"></div>
</section>
<section class="card" id="quantSafetyCard" aria-label="Advanced Order Settings"><h3>Advanced Order Settings</h3>
<p>Save your own assigned account limits only. This form never places orders, enables Live, or clears an emergency latch.</p>
<button class="btn" type="button" id="quantSafetyRefresh">Refresh saved limits</button>
<form id="quantSafetyForm"><label>Assigned account <select id="quantSafetyAccount"></select></label>
<fieldset id="quantSafetyFields" disabled><legend>Saved execution limits</legend>
<label>Maximum order quantity<input name="max_quantity" inputmode="numeric" required maxlength="9"></label>
<label>Maximum gross order value (INR)<input name="max_gross" inputmode="decimal" required maxlength="21"></label>
<label>Maximum account gross (INR)<input name="max_account_gross" inputmode="decimal" maxlength="21"></label>
<label>Maximum daily loss (INR)<input name="max_daily_loss" inputmode="decimal" maxlength="21"></label>
<label>Daily cost reserve (INR)<input name="daily_cost_reserve" inputmode="decimal" maxlength="21"></label>
<label>Maximum spread (bps)<input name="max_spread_bps" inputmode="decimal" maxlength="21"></label>
<p>Enter all four account risk fields together. An existing risk policy cannot be cleared through this form.</p>
<button class="btn" type="submit">Save limits</button></fieldset></form>
<p id="quantSafetyStatus" role="status"></p>
</section></section>
"""

PAPER_REVIEW_JS = r"""
const quantPaper=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t);
 const mode=$('quantRunMode'),list=$('quantRunList'),pick=$('quantRunTemplate'),review=$('quantRunReview'),
       status=$('quantRunStatus'),detail=$('quantRunReviewDetail');
 const request=quantSession.request;
 const controls=$('quantPaperControls'),prepare=$('quantPaperPrepare'),start=$('quantPaperStart'),paperStatus=$('quantPaperStatus');
 const liveControls=$('quantLiveControls'),livePrepare=$('quantLivePrepare'),liveStatus=$('quantLiveStatus'),
  liveRisk=$('quantLiveRisk'),liveSettings=$('quantLiveSettings');
 let account=null,generation=0,selection=0,reviewRevision=0,templates=[],chart=null,liveChecking=null,liveAccount=null;
 let prepared=null,warmup=false,capacity=null,reviewed=null,preparing=null,mutation=null,paperMessage=null;
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const hash=/^[a-f0-9]{64}$/;
 function clearEvidence(){
  selection++;chart?.dispose();chart=null;$('quantRunEvidence').hidden=true;
  for(const key of ['quantRunEvidenceStatus','quantRunChart','quantRunMarks'])$(key).replaceChildren();
 }
 function ui(){
  const paper=mode.value==='paper'&&!$('t-paper').hidden;
  const live=mode.value==='live'&&!$('t-paper').hidden&&!!account;
  controls.hidden=!paper;liveControls.hidden=!live;
  livePrepare.disabled=!live||!reviewed||!!liveChecking;liveSettings.disabled=!live||!liveAccount||!!liveChecking;
  prepare.disabled=!paper||!reviewed||!warmup||capacity?.available<1||!capacity||!!preparing||!!mutation;
  start.disabled=prepare.disabled||prepared?.item!==reviewed||!prepared;
  if(paper&&!warmup&&!paperStatus.textContent)paperStatus.textContent='The server has not confirmed Paper startup is available.';
 }
 function discardPreparation(){
  preparing?.abort();preparing=null;prepared=null;reviewed=null;paperStatus.textContent='';
  liveChecking?.abort();liveChecking=null;liveAccount=null;liveStatus.textContent='';liveRisk.textContent='';ui();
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
 function validatePaperLedgerMarkers(r){
  if(r.marker_source!=='paper_model_ledger')return;
  const e=r.execution_evidence,fills=e?.committed_markers,seen=new Set();
  // The server returns the retained synthetic ledger as well as its bounded
  // display projection. A changed or duplicated display marker is not proof.
  if(e?.source!=='paper_model_ledger'||e.synthetic_only!==true||e.live_orders_enabled!==false||
     !Array.isArray(fills)||fills.length>1000||e.committed_orders!==fills.length||
     r.markers.length!==Math.min(fills.length,400)||r.markers_truncated!==(fills.length>400))
   throw Error('Unexpected stored Paper fill ledger');
  const expected=fills.map(f=>{
   const time=f?.minute*60000-19800000;
   if(!f||!uuid.test(f.id??'')||seen.has(f.id)||f.source!=='paper_model_ledger'||
      !['entry','partial','exit'].includes(f.kind)||!Number.isSafeInteger(f.minute)||f.minute<=0||
      !Number.isSafeInteger(r.observed_minute)||f.minute>=r.observed_minute||
      Math.floor(f.minute/1440)!==Math.floor(r.observed_minute/1440)||
      !Number.isSafeInteger(time)||time<0||!Number.isSafeInteger(f.quantity)||f.quantity<=0||
      typeof f.premium!=='number'||!Number.isFinite(f.premium)||f.premium<=0||
      typeof f.contract_label!=='string'||!f.contract_label.length||f.contract_label.length>100)
    throw Error('Unexpected stored Paper model fill');
   seen.add(f.id);
   return {id:f.id,kind:f.kind,time_ms:time,contract_label:f.contract_label,quantity:f.quantity,
           premium:f.premium,source:f.source};
  }).slice(-400).sort((a,b)=>a.time_ms-b.time_ms);
  if(r.markers.some((m,i)=>!m||Object.keys(expected[i]).some(key=>m[key]!==expected[i][key])))
   throw Error('Unexpected stored Paper marker projection');
 }
 function validatedPaperReceipt(r,item){
  // An older server/summary may not have a revision receipt. Never display
  // the current Library hash, a guessed case or a total from a partial list.
  const q=r.paper_receipt;
  if(q===undefined)return null;
  const states=['revision_unavailable','not_sampled','model_evidence_incomplete','reconciled_model_receipt','retained_model_summary'];
  const base=['source','synthetic_only','execution_eligible','live_orders_enabled','state'];
  const identity=['strategy_id','saved_strategy_revision','engine_settings_sha256'];
  const summary=['observed_minute','closed_trade_pnl','open_trade_mtm','total_pnl','closed_count','open_count','cases','open_trades'];
  if(!q||q.source!=='persisted_paper_model'||q.synthetic_only!==true||q.execution_eligible!==false||
     q.live_orders_enabled!==false||!states.includes(q.state))throw Error('Unexpected Paper receipt provenance');
  if(q.state==='revision_unavailable'){
   if(Object.keys(q).some(k=>!base.includes(k)))throw Error('Unexpected unverified Paper revision');
   return q;
  }
  if(!uuid.test(item.strategy_id??'')||q.strategy_id!==item.strategy_id||
     !hash.test(q.saved_strategy_revision??'')||!hash.test(q.engine_settings_sha256??''))
   throw Error('Unexpected saved Paper revision');
  const complete=['reconciled_model_receipt','retained_model_summary'].includes(q.state);
  if(Object.keys(q).some(k=>![...base,...identity,...(complete?summary:[])].includes(k)))
   throw Error('Unexpected Paper receipt fields');
  if(!complete)return q;
  if(q.state==='reconciled_model_receipt'&&(r.marker_source!=='paper_model_ledger'||
     r.execution_evidence?.source!=='paper_model_ledger'||r.execution_evidence.synthetic_only!==true||
     r.execution_evidence.live_orders_enabled!==false))throw Error('Unexpected synthetic ledger evidence');
  const count=x=>Number.isSafeInteger(x)&&x>=0&&x<=1000;
  const money=x=>typeof x==='number'&&Number.isFinite(x)&&Math.abs(x)<=1e12&&
     Math.abs(x*100-Math.round(x*100))<.02;
  const cents=x=>Math.round(x*100);
  if(!Number.isSafeInteger(q.observed_minute)||q.observed_minute<=0||q.observed_minute!==r.observed_minute||
     !count(q.closed_count)||!count(q.open_count)||q.closed_count+q.open_count>1000||
     ![q.closed_trade_pnl,q.open_trade_mtm,q.total_pnl].every(money)||
     cents(q.closed_trade_pnl)+cents(q.open_trade_mtm)!==cents(q.total_pnl)||
     !Array.isArray(q.cases)||q.cases.length>32||!Array.isArray(q.open_trades)||q.open_trades.length!==q.open_count||
     q.open_trades.length>128)throw Error('Unexpected Paper model totals');
  const groups=new Map(),openCounts=new Map(),openTotals=new Map(),seen=new Set();
  let last=-1,cc=0,oc=0,cp=0,op=0;
  for(const g of q.cases){
   if(!g||!Number.isSafeInteger(g.case_index)||g.case_index<=last||g.case_index>=32||
      typeof g.case_name!=='string'||!g.case_name.length||g.case_name.length>100||
      !count(g.closed_count)||!count(g.open_count)||!g.closed_count&&!g.open_count||
      !money(g.closed_trade_pnl)||!money(g.open_trade_mtm)||
      (!g.closed_count&&g.closed_trade_pnl!==0)||(!g.open_count&&g.open_trade_mtm!==0))
    throw Error('Unexpected Paper case totals');
   last=g.case_index;groups.set(g.case_index,g);cc+=g.closed_count;oc+=g.open_count;
   cp+=cents(g.closed_trade_pnl);op+=cents(g.open_trade_mtm);
  }
  if(cc!==q.closed_count||oc!==q.open_count||cp!==cents(q.closed_trade_pnl)||op!==cents(q.open_trade_mtm))
   throw Error('Paper case totals do not reconcile');
  for(const t of q.open_trades){
   if(!t||!groups.has(t.case_index)||!money(t.net)||typeof t.side!=='string'||!t.side.length||t.side.length>100||
      !/^\d{4}-\d{2}-\d{2}$/.test(t.trade_date??'')||!/^([01]\d|2[0-3]):[0-5]\d$/.test(t.entry_time??''))
    throw Error('Unexpected stored Paper open trade');
   const key=JSON.stringify([t.case_index,t.trade_date,t.entry_time,t.side]);
   if(seen.has(key))throw Error('Duplicate stored Paper trade');
   seen.add(key);openCounts.set(t.case_index,(openCounts.get(t.case_index)||0)+1);
   openTotals.set(t.case_index,(openTotals.get(t.case_index)||0)+cents(t.net));
  }
  for(const g of q.cases)
   if((openCounts.get(g.case_index)||0)!==g.open_count||(openTotals.get(g.case_index)||0)!==cents(g.open_trade_mtm))
    throw Error('Paper open trades do not reconcile');
  return q;
 }
 function validatedPaperLifecycle(r,q,item){
  const l=r.paper_lifecycle;
  if(l===undefined)return null;
  if(!l||l.projection_version!==1||l.source!=='paper_model_ledger'||l.synthetic_only!==true||
     l.execution_eligible!==false||l.live_orders_enabled!==false||!['unavailable','reconciled'].includes(l.state))
   throw Error('Unexpected Paper lifecycle provenance');
  if(l.state==='unavailable'){
   if(Object.keys(l).length!==6)throw Error('Unexpected unavailable Paper lifecycle');
   return null;
  }
  if(q?.state!=='reconciled_model_receipt'||l.run_id!==item.run_id||l.checkpoint_version!==r.version||
     l.observed_minute!==q.observed_minute||!Array.isArray(l.cases)||l.cases.length!==q.cases.length)
   throw Error('Unexpected Paper lifecycle scope');
  const markers=new Map(r.execution_evidence.committed_markers.map(m=>[m.id,m]));
  const seen=new Set(),trades=new Set();
  const qty=x=>Number.isSafeInteger(x)&&x>=0&&x<=999999999;
  const price=x=>typeof x==='number'&&Number.isFinite(x)&&x>0;
  const minute=x=>Number.isSafeInteger(x)&&x>0&&x<q.observed_minute;
  let previousCase=-1;
  for(const g of l.cases){
   const summary=q.cases.find(x=>x.case_index===g?.case_index);
   if(!summary||g.case_index<=previousCase||g.case_name!==summary.case_name||
      !Array.isArray(g.trades)||g.trades.length!==summary.closed_count+summary.open_count)
    throw Error('Unexpected Paper lifecycle case');
   previousCase=g.case_index;
   let closed=0;
   for(const t of g.trades){
    if(!t||!uuid.test(t.trade_id??'')||trades.has(t.trade_id)||!minute(t.entry_minute)||
       typeof t.side!=='string'||!t.side.length||t.side.length>100||
       !['modeled_closed','modeled_open_mark','modeled_pending_reentry'].includes(t.state)||
       !Array.isArray(t.legs)||!t.legs.length||t.legs.length>128)
     throw Error('Unexpected Paper lifecycle trade');
    trades.add(t.trade_id);if(t.state==='modeled_closed')closed++;
    let outstanding=false;
    for(const [idx,leg] of t.legs.entries()){
     if(!leg||leg.leg_index!==idx||!uuid.test(leg.leg_id??'')||
        !['BUY','SELL'].includes(leg.side)||!['CE','PE'].includes(leg.option_type)||
        typeof leg.strike!=='string'||leg.strike.length>64||!/^\d+(?:\.\d+)?$/.test(leg.strike)||
        !price(Number(leg.strike))||!/^\d{4}-\d{2}-\d{2}$/.test(leg.expiry??'')||
        ![leg.entry_quantity,leg.exited_quantity,leg.remaining_quantity].every(qty)||
        !leg.entry_quantity||leg.entry_quantity!==leg.exited_quantity+leg.remaining_quantity||
        leg.terminal_kind!==(leg.remaining_quantity?'mark':'exit')||
        !minute(leg.terminal_minute)||!price(leg.terminal_premium)||
        typeof leg.terminal_reason!=='string'||!leg.terminal_reason.length||leg.terminal_reason.length>256||
        !Array.isArray(leg.events)||!leg.events.length||leg.events.length>1000)
      throw Error('Unexpected Paper lifecycle leg');
     outstanding ||= leg.remaining_quantity>0;
     let exited=0,last=t.entry_minute;
     for(const [i,e] of leg.events.entries()){
      const mark=markers.get(e?.id);
      const side=i?(leg.side==='BUY'?'SELL':'BUY'):leg.side;
      const label=side+' '+leg.option_type+' '+leg.strike+' '+leg.expiry;
      if(!mark||seen.has(e.id)||e.index!==i||!minute(e.minute)||e.minute<last||
         !qty(e.quantity)||!e.quantity||!price(e.premium)||
         mark.kind!==e.kind||mark.minute!==e.minute||mark.quantity!==e.quantity||
         mark.premium!==e.premium||mark.contract_label!==label)
       throw Error('Unexpected Paper lifecycle event');
      if(i===0){
       if(e.id!==leg.leg_id||e.kind!=='entry'||e.quantity!==leg.entry_quantity)
        throw Error('Unexpected Paper lifecycle entry');
      }else{
       exited+=e.quantity;
       if(exited>leg.entry_quantity||e.kind!==(exited===leg.entry_quantity?'exit':'partial'))
        throw Error('Unexpected Paper lifecycle exit');
      }
      seen.add(e.id);last=e.minute;
     }
     const end=leg.events.at(-1);
     if(exited!==leg.exited_quantity||leg.terminal_minute<last||
        (!leg.remaining_quantity&&(leg.terminal_minute!==end.minute||leg.terminal_premium!==end.premium)))
      throw Error('Paper lifecycle terminal evidence does not reconcile');
    }
    if(outstanding!==(t.state==='modeled_open_mark'))throw Error('Unexpected modeled position state');
   }
   if(closed!==summary.closed_count)throw Error('Paper lifecycle case counts do not reconcile');
  }
  if(seen.size!==markers.size)throw Error('Paper lifecycle does not account for all simulated fills');
  return l;
 }
 function presentPaperLifecycle(l){
  const host=$('quantRunMarks');
  host.append(node('h3','Case-level modeled lifecycle'));
  if(!l){host.append(node('p','Exact case-level fill and position evidence unavailable.'));return;}
  host.append(node('p','Saved synthetic ledger only. Terminal marks are observations, not fills or live prices.'));
  const clock=x=>String(Math.floor(x%1440/60)).padStart(2,'0')+':'+String(x%60).padStart(2,'0');
  for(const g of l.cases){
   host.append(node('strong','Lifecycle · Case '+(g.case_index+1)+' · '+g.case_name));
   for(const [i,t] of g.trades.entries()){
    const d=node('details');
    if(i<4)d.open=true;
    const state=t.state==='modeled_pending_reentry'?'Pending re-entry · no open model legs':
      t.state==='modeled_open_mark'?'Open model mark':'Closed model trade';
    d.append(node('summary',clock(t.entry_minute)+' · '+t.side+' · '+state));
    for(const leg of t.legs){
     d.append(node('strong','Leg '+(leg.leg_index+1)+' · '+leg.side+' '+leg.option_type+' '+leg.strike+' · '+leg.expiry),
      node('p','Entered '+leg.entry_quantity+' · Exited '+leg.exited_quantity+' · Remaining '+leg.remaining_quantity),
      node('p',(leg.terminal_kind==='mark'?'Terminal mark':'Terminal exit')+' · '+clock(leg.terminal_minute)+
       ' · ₹'+leg.terminal_premium.toFixed(2)+' · '+leg.terminal_reason));
     for(const e of leg.events)
      d.append(node('p',clock(e.minute)+' · '+e.kind+' · '+e.quantity+' × ₹'+e.premium.toFixed(2)));
    }
    host.append(d);
   }
  }
 }
 function presentPaperReceipt(q){
  const host=$('quantRunMarks');
  host.append(node('h3','Saved Paper run receipt'));
  if(!q||q.state==='revision_unavailable'){
   host.append(node('p','Saved revision evidence unavailable in this checkpoint. No current or latest revision assumed.'));return;
  }
  const saved=node('p','Saved Library revision · '+q.saved_strategy_revision);
  const engine=node('p','Normalized engine input SHA-256 · '+q.engine_settings_sha256);
  for(const line of [saved,engine])line.setAttribute('style','overflow-wrap:anywhere');
  host.append(saved,engine);
  if(q.state==='not_sampled'){host.append(node('p','No completed model sample retained yet.'));return;}
  if(q.state==='model_evidence_incomplete'){host.append(node('p','Model totals or open position evidence incomplete; no complete total inferred.'));return;}
  const money=x=>(x<0?'−':'')+'₹'+Math.abs(x).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
  host.append(node('p',q.state==='reconciled_model_receipt'?'Persisted simulated fill ledger and model MTM; not broker fills.':
    'Retained model summary only; simulated ledger proof unavailable.'),
    node('strong','Total model P&L '+money(q.total_pnl)),
    node('p','Closed trade P&L '+money(q.closed_trade_pnl)+' · Open trade MTM '+money(q.open_trade_mtm)),
    node('p','Open trade MTM includes booked portions of open baskets. Stored model values, not a live quote.'));
  for(const g of q.cases){
   host.append(node('strong','Case '+(g.case_index+1)+' · '+g.case_name),
    node('p',g.closed_count+' closed · '+g.open_count+' open · Closed '+money(g.closed_trade_pnl)+' · Open MTM '+money(g.open_trade_mtm)));
   for(const t of q.open_trades.filter(t=>t.case_index===g.case_index))
    host.append(node('p',t.trade_date+' '+t.entry_time+' · '+t.side+' · '+money(t.net)));
  }
 }
 function validatedObservationCases(e,item,r){
  // Grouped case evidence is available only for an explicitly stopped
  // observation ledger, never as a Live configuration or a send permit.
  if(e.multicase_observation_only!==true||item.status!=='interrupted'||
     r.checkpoint_status!=='interrupted'||e.checkpoint_status!=='interrupted'||
     e.stop_requested!==true||!uuid.test(item.strategy_id??'')||!hash.test(r.strategy_revision??'')||
     !Array.isArray(e.confirmed_case_groups)||e.confirmed_case_groups.length>32||
     !Array.isArray(e.legs)||e.legs.length>32)
   throw Error('Unexpected multicase observation scope');
  const states=['awaiting_reconciliation','open','flat'],byLeg=new Map();
  const number=x=>Number.isSafeInteger(x)&&x>=0&&x<=999999999;
  const validLeg=l=>l&&uuid.test(l.leg_id??'')&&number(l.entry_quantity)&&number(l.closed_quantity)&&
   number(l.remaining_quantity)&&l.entry_quantity-l.closed_quantity===l.remaining_quantity&&states.includes(l.state)&&
   (l.state==='open'?l.remaining_quantity>0:l.state==='flat'?l.remaining_quantity===0:true)&&
   typeof l.contract_identity?.trading_symbol==='string'&&l.contract_identity.trading_symbol.length>0&&
   l.contract_identity.trading_symbol.length<=100;
  for(const l of e.legs){
   if(!validLeg(l)||byLeg.has(l.leg_id))throw Error('Unexpected observed case leg');
   byLeg.set(l.leg_id,l);
  }
  const allMarkers=new Map();
  const markerId=m=>String(m.binding_id)+':'+String(m.fill_id);
  const markerFields=['binding_id','fill_id','exchange_trade_id','timestamp','quantity','premium','side','kind','source','leg_id'];
  for(const m of e.markers){
   if(!byLeg.has(m.leg_id)||allMarkers.has(markerId(m)))throw Error('Unexpected observed case fill');
   allMarkers.set(markerId(m),m);
  }
  const seenCases=new Set(),seenLegs=new Set(),seenObserved=new Set(),seenFills=new Set(),out=[];
  let revision=null,lastCase=-1,awaiting=false;
  for(const c of e.confirmed_case_groups){
   if(!c||!Number.isSafeInteger(c.case_index)||c.case_index<0||c.case_index>=32||c.case_index<=lastCase||
      seenCases.has(c.case_index)||c.strategy_id!==item.strategy_id||c.strategy_revision!==r.strategy_revision||
      (revision!==null&&c.strategy_revision!==revision)||c.live_orders_enabled!==false||c.execution_eligible!==false||
      (c.account_id!==undefined&&c.account_id!==e.account_id)||
      !Array.isArray(c.initial_leg_ids)||!c.initial_leg_ids.length||c.initial_leg_ids.length>24||
      !Array.isArray(c.missing_leg_ids)||!Array.isArray(c.legs)||!Array.isArray(c.markers)||
      c.markers.length>4096||!['awaiting_observation',...states].includes(c.state))
    throw Error('Unexpected multicase observation group');
   revision=c.strategy_revision;lastCase=c.case_index;seenCases.add(c.case_index);
   const expected=new Set(c.initial_leg_ids),missing=new Set(c.missing_leg_ids);
   if(expected.size!==c.initial_leg_ids.length||missing.size!==c.missing_leg_ids.length||
      [...expected].some(lid=>!uuid.test(lid)||seenLegs.has(lid))||
      [...missing].some(lid=>!expected.has(lid)||byLeg.has(lid))||
      (missing.size>0)!==(c.state==='awaiting_observation')||
      c.legs.length!==expected.size-missing.size||
      (c.legs.length>0&&c.account_id!==e.account_id))
    throw Error('Unexpected multicase leg membership');
   for(const lid of expected)seenLegs.add(lid);
   if(seenLegs.size>32)throw Error('Unexpected multicase leg capacity');
   const legs=[];
   for(const l of c.legs){
    const canonical=byLeg.get(l?.leg_id);
    if(!canonical||!validLeg(l)||!expected.has(l.leg_id)||missing.has(l.leg_id)||seenObserved.has(l.leg_id)||
       ['entry_quantity','closed_quantity','remaining_quantity','state'].some(k=>canonical[k]!==l[k])||
       canonical.contract_identity.trading_symbol!==l.contract_identity.trading_symbol)
     throw Error('Unexpected observed case leg');
    seenObserved.add(l.leg_id);legs.push(canonical);
   }
   for(const m of c.markers){
    if(!m)throw Error('Unexpected observed case fill');
    const ident=markerId(m),canonical=allMarkers.get(ident);
    if(!canonical||!expected.has(m.leg_id)||missing.has(m.leg_id)||seenFills.has(ident)||
       markerFields.some(k=>canonical[k]!==m[k])||canonical.contract?.symbol!==m.contract?.symbol)
     throw Error('Unexpected observed case fill');
    seenFills.add(ident);
   }
   const groupState=missing.size?'awaiting_observation':legs.some(l=>l.state==='awaiting_reconciliation')?
    'awaiting_reconciliation':legs.some(l=>l.remaining_quantity>0)?'open':'flat';
   if(c.state!==groupState)throw Error('Unexpected observed case state');
   awaiting||=missing.size>0;
   out.push({index:c.case_index,state:c.state,missing:missing.size,legs});
  }
  const expectedState=awaiting||!out.length?'awaiting_observation':
   out.some(c=>c.state==='awaiting_reconciliation')?'awaiting_reconciliation':
   out.some(c=>c.state==='open')?'open':'flat';
  if(seenObserved.size!==byLeg.size||seenFills.size!==allMarkers.size||e.state!==expectedState)
   throw Error('Incomplete multicase observation evidence');
  if(r.case_review_journal!==undefined){
   const journal=r.case_review_journal;
   if(!Array.isArray(journal)||journal.length!==out.length)throw Error('Unexpected stored case review journal');
   for(let i=0;i<journal.length;i++){
    const j=journal[i],g=out[i];
    const keys=['case_index','strategy_id','strategy_revision','current_case_evidence_sha256',
      'execution_eligible','live_orders_enabled','evidence_state'];
    const recorded=['reviewed_at','run_evidence_sha256','case_evidence_sha256','market_evidence_sha256',
      'decision_state','reason','trigger_minute'];
    if(!j||j.case_index!==g.index||j.strategy_id!==item.strategy_id||j.strategy_revision!==r.strategy_revision||
      j.execution_eligible!==false||j.live_orders_enabled!==false||!hash.test(j.current_case_evidence_sha256??'')||
      !['current','stale','not_reviewed'].includes(j.evidence_state))throw Error('Unexpected stored case review identity');
    if(j.evidence_state==='not_reviewed'){
     if(Object.keys(j).some(k=>!keys.includes(k)))throw Error('Unexpected unreviewed case journal');
    }else if(Object.keys(j).some(k=>![...keys,...recorded].includes(k))||recorded.some(k=>!(k in j))||
      typeof j.reviewed_at!=='string'||!Number.isFinite(Date.parse(j.reviewed_at))||
      !hash.test(j.run_evidence_sha256??'')||!hash.test(j.case_evidence_sha256??'')||
      (j.evidence_state==='current')!==(j.case_evidence_sha256===j.current_case_evidence_sha256)||
      (j.market_evidence_sha256!==null&&!hash.test(j.market_evidence_sha256??''))||
      !/^[a-z_]{1,100}$/.test(j.decision_state??'')||
      (j.decision_state==='observed_case_exit_signal'?
       !hash.test(j.market_evidence_sha256??'')||typeof j.reason!=='string'||!j.reason.trim()||j.reason.length>100||
         !Number.isSafeInteger(j.trigger_minute)||j.trigger_minute<=0:
       j.reason!==null||j.trigger_minute!==null))throw Error('Unexpected stored case review provenance');
    g.review=j;
   }
  }
  return out;
 }
 function presentObservationCases(groups){
  const host=$('quantRunMarks');
  host.append(node('h3','Observed strategy cases · no execution authority'));
  if(!groups.length){host.append(node('p','No case model scope pinned yet.'));return;}
  for(const c of groups){
   const card=node('section','');card.append(node('strong','Case '+(c.index+1)+' · '+c.state.replaceAll('_',' ')));
   for(const l of c.legs)
    card.append(node('p',l.contract_identity.trading_symbol+' · Entry '+l.entry_quantity+' · Remaining '+l.remaining_quantity+' · '+l.state.replaceAll('_',' ')));
   if(c.missing)card.append(node('p',c.missing+' planned leg'+(c.missing===1?'':'s')+' not observed. No fill inferred.'));
   if(c.review){
    const j=c.review;
    if(j.evidence_state==='not_reviewed')card.append(node('p','No stored case review yet.'));
    else{
     card.append(node('p',j.evidence_state==='current'?'Stored review · same confirmed case evidence; no live refresh':
       'Previous review · stale after confirmed case evidence changed'));
     card.append(node('p',j.decision_state.replaceAll('_',' ')+(j.reason?' · '+j.reason:'')+' · '+j.reviewed_at));
    }
   }
   host.append(card);
  }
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
   let observationCases=null,paperReceipt=null,paperLifecycle=null;
   if(r.execution_mode==='paper'){
    if(r.markers_simulated!==true||!Array.isArray(r.bars)||
       !Number.isSafeInteger(item.version)||item.version<1||
       !Number.isSafeInteger(r.version)||r.version<item.version)
      throw Error('Unexpected Paper chart evidence or stale checkpoint version');
    validatePaperLedgerMarkers(r);
    paperReceipt=validatedPaperReceipt(r,item);
    paperLifecycle=validatedPaperLifecycle(r,paperReceipt,item);
    out.textContent='Paper checkpoint '+r.version+' · '+r.checkpoint_status+' · Simulated, not broker fills';
    if(r.bars.length){
     chart=new DeskCandleChart($('quantRunChart'));
     chart.update({instrument:[r.instrument,'Paper checkpoint'],interval_seconds:60,run_checkpoint:true,
      run_id:r.run_id,execution_mode:r.execution_mode,data_account_id:r.data_account_id,marker_source:r.marker_source,
      chart:{closed:r.bars,current:null,generation:r.run_id},markers:r.markers});
    }else $('quantRunChart').textContent='No saved completed spot candles.';
   }else{
    const e=r.execution_evidence,route=r.route_binding,provider=e?.execution_provider;
    const multicase=e?.multicase_observation_only===true;
    if(e&&!multicase&&(Object.hasOwn(e,'multicase_observation_only')||Object.hasOwn(e,'confirmed_case_groups')))
     throw Error('Unexpected multicase observation scope');
    // The saved run's owner-bound execution provider is authoritative, not
    // today's routing preferences or the legacy top-level chart source label.
    if(r.markers_simulated!==false||!e||e.source!=='live_run_broker_evidence'||e.run_id!==r.run_id||
       !uuid.test(r.execution_account_id??'')||e.account_id!==r.execution_account_id||e.execution_mode!=='live'||
       e.live_orders_enabled!==false||e.execution_eligible!==false||!['groww','kotak'].includes(provider)||
       route?.execution_account_id!==r.execution_account_id||route.providers?.execution_account_id!==provider||
       !['primary','backup'].includes(route.source_role)||!Number.isSafeInteger(route.revision)||route.revision<1||
       !uuid.test(r.data_account_id??'')||route[route.source_role==='primary'?'data_account_id':'backup_account_id']!==r.data_account_id||
       !Number.isSafeInteger(r.version)||!Number.isSafeInteger(item.version)||r.version<item.version||
       !(multicase?['awaiting_observation','awaiting_reconciliation','open','flat']:['awaiting_reconciliation','open','flat']).includes(e.state)||!Array.isArray(e.markers)||e.markers.length>4096||
       r.markers.length!==Math.min(e.markers.length,400)||r.markers_truncated!==(e.markers.length>400))
     throw Error('Unexpected actual-fill evidence');
    const source=provider+'_order_trade_observation',seen=new Set(),fillIdentity=/^[A-Za-z0-9_-]{1,128}$/;
    // Each displayed marker must be an exact projection of retained actual
    // trade evidence. A dispatch ACK or empty observation cannot be a fill.
    const verified=e.markers.map(m=>{
     const t=typeof m?.timestamp==='string'&&/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(m.timestamp)?Date.parse(m.timestamp):NaN;
     const ident=m?.binding_id+':'+m?.fill_id;
     if(m?.source!==source||!uuid.test(m.binding_id??'')||!fillIdentity.test(m.fill_id??'')||
        !fillIdentity.test(m.exchange_trade_id??'')||seen.has(ident)||!Number.isSafeInteger(t)||t<0||
        !['entry','exit'].includes(m.kind)||!['buy','sell'].includes(m.side)||
        typeof m.contract?.symbol!=='string'||!m.contract.symbol.trim()||m.contract.symbol.length>100||
        !Number.isSafeInteger(m.quantity)||m.quantity<1||m.quantity>999999999||
        typeof m.premium!=='string'||!/^\d{1,14}(?:\.\d{1,6})?$/.test(m.premium)||Number(m.premium)<=0)
      throw Error('Unexpected actual-fill evidence');
     seen.add(ident);return {id:ident,kind:m.kind,time_ms:t,contract_label:m.side.toUpperCase()+' '+m.contract.symbol,
      quantity:m.quantity,premium:m.premium,source};
    }).slice(-400);
    if(r.markers.some((m,i)=>!m||Object.keys(verified[i]).some(key=>m[key]!==verified[i][key])))
     throw Error('Unexpected actual-fill evidence');
    if(multicase)observationCases=validatedObservationCases(e,item,r);
    out.textContent='Live checkpoint '+r.version+' · '+(provider==='kotak'?'Kotak':'Groww')+' · '+e.state+
     (multicase?' · Observation only (no send authority)':'')+' · Existing evidence only; no broker was contacted';
   }
   presentMarks(r);
   if(r.execution_mode==='paper'){presentPaperReceipt(paperReceipt);presentPaperLifecycle(paperLifecycle);}
   if(observationCases!==null){presentObservationCases(observationCases);appendMulticaseCoordination($('quantRunMarks'),r.coordination,r.strategy_revision,observationCases,node);}
   else if(Object.hasOwn(r,'coordination'))throw Error('Unexpected coordination scope');
  }catch(e){if(rev===selection&&gen===generation){
   $('quantRunMarks').replaceChildren();out.textContent='Stored run unavailable: '+e.message;
  }}
 }
 async function refresh(preselected=null,noticeRun=null){
  if(!account)return;
  clear();const gen=generation,kind=mode.value;
  $('quantRunRefresh').disabled=true;status.textContent='Reading saved records…';
  try{
   const [runs,saved]=await Promise.all([request('/api/workspace/trading/runs'),request('/api/workspace/trading/templates')]);
   if(gen!==generation)return;
   if(runs.live_orders_enabled!==false||saved.live_orders_enabled!==false||
       !Array.isArray(runs.items)||runs.items.length>100||!Array.isArray(saved.items)||saved.items.length>100)
    throw Error('Unexpected run list evidence');
   // The server exposes only owner-owned, supported canonical Library revisions.
   // An ambiguous strategy ID must not select an arbitrary revision or label.
   const counts=new Map();
   for(const t of saved.items)if(typeof t?.strategy_id==='string'&&uuid.test(t.strategy_id))
    counts.set(t.strategy_id,(counts.get(t.strategy_id)||0)+1);
   templates=saved.items.filter(t=>t&&typeof t.strategy_id==='string'&&uuid.test(t.strategy_id)&&
    t.source_id===t.strategy_id&&typeof t.snapshot_hash==='string'&&hash.test(t.snapshot_hash)&&
    typeof t.name==='string'&&t.name.trim().length>0&&['N50','BN','SEN'].includes(t.instrument)&&counts.get(t.strategy_id)===1);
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
    if(item.recovery_candidate===true)block.append(node('p',item.recovery_blocker==='paper_model_revision_incompatible'?
      'Saved Paper model revision incompatible. No automatic recovery; the old checkpoint remains available for review.':
      'Worker heartbeat expired. The saved checkpoint is retained.'));
    const open=node('button','View stored checkpoint');open.type='button';open.className='btn';
    open.onclick=()=>{if(gen===generation)checkpoint(item);};
    block.append(open);
    if(kind==='paper'&&item.status==='running'){
     const stop=node('button',item.stop_requested?'Stop requested':'Stop simulation');
     stop.type='button';stop.className='btn';stop.disabled=item.stop_requested===true||!!mutation;
     stop.onclick=()=>{if(gen===generation)stopSimulation(item,stop);};
     block.append(stop);
     if(canReleaseExpired(item)){
      const release=node('button','Release expired Paper slot');
      release.type='button';release.className='btn';release.disabled=!!mutation;
      release.onclick=()=>{if(gen===generation)releaseExpired(item,release);};
      block.append(release);
     }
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
   if(r.strategy_id!==item.strategy_id||r.snapshot_hash!==item.snapshot_hash||r.instrument!==item.instrument||
      r.execution_eligible!==false||r.backtest_performed!==false||r.live_orders_enabled!==false||!Array.isArray(r.cases))
    throw Error('Unexpected saved revision receipt');
   reviewed=item;ui();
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
 const liveReasons={live_mutations_disabled:'Host Live activation/certification unavailable.',
  not_found:'Saved strategy or account unavailable.',stale_or_missing:'Saved routing changed; refresh and review again.',
  select_own_data_account_first:'Select your own primary data account.',paper_feed_probe_unsupported:'Saved data provider unsupported.',
  connect_saved_broker_first:'Connect the saved data account.',invalid_route_override:'Invalid saved route.',
  live_execution_provider_unsupported:'Execution provider unsupported.',account_risk_limits_unconfigured:'Account risk limits unconfigured.',
  emergency_latched:'Emergency stop latched.',connect_saved_execution_account_first:'Connect the saved execution account.',
  live_provider_not_certified:'Execution provider not certified.',kotak_executor_not_certified:'Kotak executor not certified.',
  one_case_required:'Live requires exactly one enabled strategy case.',fixed_size_required:'Live requires fixed sizing.',
  strategy_or_route_unavailable:'Strategy or route unavailable.',invalid_strategy_or_route:'Invalid strategy or route.'};
 const riskFields=[['max_quantity','Order quantity'],['max_gross','Order gross'],['max_account_gross','Account gross'],
  ['max_daily_loss','Daily loss'],['daily_cost_reserve','Daily reserve'],['max_spread_bps','Spread']];
 const riskUnits=x=>{if(typeof x!=='string'||!/^\d{1,14}(?:\.\d{1,6})?$/.test(x))return null;
  const [whole,fraction='']=x.split('.'),n=BigInt(whole)*1000000n+BigInt(fraction.padEnd(6,'0'));return n>0n?n:null;};
 function riskStatus(receipt,id){
  if(receipt?.live_orders_enabled!==false||!Array.isArray(receipt.items)||receipt.items.length>100)
   return {blocked:true,text:'Saved account risk limits and emergency latch unknown.'};
  const rows=receipt.items.filter(r=>r?.id===id);
  if(rows.length!==1)return {blocked:true,text:'Saved account risk limits and emergency latch unknown.'};
  const row=rows[0],missing=riskFields.filter(([key])=>row[key]===null),invalid=riskFields.some(([key])=>
   row[key]!==null&&(key==='max_quantity'?(!Number.isSafeInteger(row[key])||row[key]<1||row[key]>999999999):riskUnits(row[key])===null));
  if(row.live_orders_enabled!==false||typeof row.emergency_latched!=='boolean'||invalid)
   return {blocked:true,text:'Saved account risk limits and emergency latch unknown.'};
  const inconsistent=(row.daily_cost_reserve!==null&&row.max_daily_loss!==null&&riskUnits(row.daily_cost_reserve)>=riskUnits(row.max_daily_loss))||
   (row.max_spread_bps!==null&&riskUnits(row.max_spread_bps)>10000n*1000000n);
  if(inconsistent)return {blocked:true,text:'Saved risk limits inconsistent; emergency latch '+(row.emergency_latched?'latched.':'not recorded in saved receipt.')};
  const latch=row.emergency_latched?'Emergency stop latched.':missing.length===riskFields.length?
   'Emergency latch unknown: no configured policy is evidenced.':'Emergency latch not recorded in saved receipt.';
  return {blocked:missing.length>0||row.emergency_latched,text:(missing.length?missing.length+' of 6 risk limits missing: '+missing.map(x=>x[1]).join(', ')+'.':
   'Six saved risk limits recorded; they are not a Live approval.')+' '+latch};
 }
 livePrepare.onclick=async()=>{
  const item=reviewed;if(!item||livePrepare.disabled||mode.value!=='live'||!account||$('t-paper').hidden)return;
  const gen=generation,choice=reviewRevision,check=new AbortController();liveChecking=check;liveAccount=null;ui();
  liveStatus.textContent='Checking selected saved strategy and route…';liveRisk.textContent='Saved risk status unknown pending verification.';
  const active=()=>account&&mode.value==='live'&&!$('t-paper').hidden&&gen===generation&&choice===reviewRevision&&reviewed===item&&liveChecking===check;
  try{
   const route=await request('/api/workspace/routing',undefined,check.signal);
   if(!active())return;
   if(route?.routing_active!==false||route.central_feed_enabled!==false||route.live_orders_enabled!==false||
      route.data_mode!=='own'||!Number.isSafeInteger(route.revision)||route.revision<1||!uuid.test(route.data_account_id??'')||
      !uuid.test(route.execution_account_id??'')||(route.backup_account_id!==null&&(!uuid.test(route.backup_account_id??'')||
      route.backup_account_id===route.data_account_id)))throw Error('Saved route unavailable');
   const [receipt,policy]=await Promise.all([request('/api/workspace/trading/live-preflight',
    {...scope(item),route:{id:route.data_account_id,routing_revision:route.revision}},check.signal),
    request('/api/workspace/safety',undefined,check.signal)]);
   if(!active())return;
   if(receipt?.strategy_id!==item.strategy_id||receipt.snapshot_hash!==item.snapshot_hash||receipt.live_orders_enabled!==false||
      receipt.execution_eligible!==false||receipt.broker_sampled!==false||
      !Array.isArray(receipt.blockers)||receipt.blockers.length>24||!receipt.blockers.every(x=>typeof x==='string')||
      !['blocked','configuration_ready'].includes(receipt.state)||(receipt.state==='configuration_ready')!==(!receipt.blockers.length))
    throw Error('Invalid readiness receipt');
   const risk=riskStatus(policy,route.execution_account_id);liveRisk.textContent=risk.text;liveAccount=route.execution_account_id;
   liveStatus.textContent=receipt.blockers.length?'Live readiness blocked: '+receipt.blockers.map(x=>liveReasons[x]||'Unrecognized blocker; readiness unavailable.').join(' '):
    risk.blocked?'Live readiness blocked: saved risk policy or emergency latch is incomplete, unavailable or blocked.':
    'Configuration receipt passed. This is not Live approval; broker, risk and operator evidence must be checked separately.';
  }catch(e){if(active()){liveStatus.textContent='Live readiness unavailable. No order sent.';liveRisk.textContent='Saved account risk limits and emergency latch unknown.';}}
  finally{if(active()){liveChecking=null;ui();}}
 };
 liveSettings.onclick=()=>{if(!liveSettings.disabled&&liveAccount&&mode.value==='live'&&!$('t-paper').hidden)quantSafety.focusAccount(liveAccount);};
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
 function canReleaseExpired(item){
  return item?.execution_mode==='paper'&&item.status==='running'&&item.recovery_candidate===true&&
    uuid.test(item.run_id??'')&&Number.isSafeInteger(item.version)&&item.version>=1&&item.version<Number.MAX_SAFE_INTEGER;
 }
 async function releaseExpired(item,button){
  if(!current()||quantSession.account()!==account||mutation||!canReleaseExpired(item)||
     !confirm('Release this expired Paper slot? Saved model positions and fills are kept for review. This will not simulate an exit or send a real order.'))return;
  const uid=account,token={};mutation=token;button.disabled=true;ui();
  const active=()=>account===uid&&quantSession.account()===uid&&mutation===token;
  paperMessage=null;
  try{
   const r=await request('/api/workspace/trading/interrupt',{run_id:item.run_id,version:item.version});
   if(!active())return;
   if(r?.run_id!==item.run_id||r.checkpoint_status!=='interrupted'||
      r.version!==item.version+1||r.live_orders_enabled!==false)
    throw Error('Unexpected Paper release receipt.');
   paperMessage='Expired Paper slot released. Saved model positions and fills are retained for review.';
  }catch(e){if(active())paperMessage=e.message==='recovery_not_available'?
   'Checkpoint changed or worker resumed. Review the refreshed saved runs.':
   'Release was not confirmed. Review the refreshed saved runs before trying again.';}
  finally{
   if(active()){mutation=null;if(current())await refresh();}
  }
 }
 mode.onchange=()=>{paperMessage=null;refresh(templates[Number(pick.value)-1]??null);};$('quantRunRefresh').onclick=()=>refresh();
 return {bind(uid){if(uid!==account||!uid){account=uid;mode.value='paper';mutation=null;paperMessage=null;clear();}},
  show(page){if(page==='paper')refresh();else clear();},
  fromLibrary(row){mode.value='paper';refresh(row);},
  fromAlert(row){mode.value=row.execution_mode;refresh(null,row.run_id);}};
})();
"""


SAFETY_SETTINGS_JS = r"""
const quantSafety=(()=>{
 const $=id=>document.getElementById(id),form=$('quantSafetyForm'),pick=$('quantSafetyAccount'),
  fieldset=$('quantSafetyFields'),status=$('quantSafetyStatus'),reload=$('quantSafetyRefresh');
 const request=quantSession.request,uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const risks=['max_account_gross','max_daily_loss','daily_cost_reserve','max_spread_bps'];
 const keys=['max_quantity','max_gross',...risks];
 let owner=null,generation=0,accounts=new Map(),policies=new Map(),baseline=null,busy=false;
 const active=()=>!!owner&&quantSession.account()===owner&&!$('t-paper').hidden;
 const validQty=x=>Number.isSafeInteger(x)&&x>=1&&x<=999999999;
 const units=x=>{
  if(typeof x!=='string'||!/^\d{1,14}(?:\.\d{1,6})?$/.test(x))return null;
  const [whole,fraction='']=x.split('.'),n=BigInt(whole)*1000000n+BigInt(fraction.padEnd(6,'0'));
  return n>0n?n:null;
 };
 const validMoney=x=>x===null||units(x)!==null;
 const sameMoney=(a,b)=>a===null||b===null?a===b:units(a)!==null&&units(a)===units(b);
 const validPolicy=r=>r&&typeof r.id==='string'&&uuid.test(r.id)&&r.live_orders_enabled===false&&
  typeof r.emergency_latched==='boolean'&&(r.max_quantity===null||validQty(r.max_quantity))&&
  ['max_gross',...risks].every(k=>validMoney(r[k]));
 const same=(a,b)=>a&&b&&a.id===b.id&&a.max_quantity===b.max_quantity&&a.emergency_latched===b.emergency_latched&&
  ['max_gross',...risks].every(k=>sameMoney(a[k],b[k]));
 function readPolicies(receipt){
  if(receipt?.live_orders_enabled!==false||!Array.isArray(receipt.items)||receipt.items.length>100||
     !receipt.items.every(validPolicy)||new Set(receipt.items.map(r=>r.id)).size!==receipt.items.length)
   throw Error('Invalid saved execution limits');
  return new Map(receipt.items.map(r=>[r.id,r]));
 }
 function state(){
  fieldset.disabled=!active()||busy||!baseline;pick.disabled=!active()||busy||!accounts.size;
  reload.disabled=busy;
 }
 function fill(){
  baseline=policies.get(pick.value)??null;
  for(const k of keys)form.elements[k].value=baseline?.[k]==null?'':String(baseline[k]);
  status.textContent=baseline?(baseline.emergency_latched?'Emergency latch recorded. It cannot be cleared here.':
   baseline.max_quantity===null?'No saved order limits. Enter your own values; emergency latch unknown if no policy exists.':'Saved limits loaded. This form does not enable Live.'):
   'Choose an assigned account.';
  state();
 }
 function clear(){
  generation++;accounts=new Map();policies=new Map();baseline=null;busy=false;
  pick.replaceChildren(new Option('Choose an assigned account',''));for(const k of keys)form.elements[k].value='';
  status.textContent='';state();
 }
 async function refresh(){
  if(!active()||busy)return;
  const previous=pick.value;clear();const seq=generation,uid=owner;busy=true;state();
  const current=()=>active()&&owner===uid&&seq===generation;
  status.textContent='Reading saved execution limits…';
  try{
   const [brokers,receipt]=await Promise.all([request('/api/workspace/brokers'),request('/api/workspace/safety')]);
   if(!current())return;
   if(!Array.isArray(brokers?.items)||brokers.items.length>100||
      !brokers.items.every(a=>a&&typeof a.id==='string'&&uuid.test(a.id)&&typeof a.provider==='string'&&
       typeof a.account==='string'&&a.live_orders_enabled===false)||new Set(brokers.items.map(a=>a.id)).size!==brokers.items.length)
    throw Error('Invalid assigned account list');
   policies=readPolicies(receipt);
   accounts=new Map(brokers.items.filter(a=>policies.has(a.id)).map(a=>[a.id,a]));
   pick.replaceChildren(new Option('Choose an assigned account',''),...Array.from(accounts.values(),a=>new Option(a.provider+' · '+a.account,a.id)));
   pick.value=accounts.has(previous)?previous:'';busy=false;fill();
   if(!accounts.size)status.textContent='No saved assigned account limits are available.';
  }catch(e){if(current()){baseline=null;accounts.clear();policies.clear();status.textContent='Saved limits unavailable.';}}
  finally{if(current()){busy=false;state();}}
 }
 pick.onchange=()=>{if(!busy)fill();};
 reload.onclick=()=>refresh();
 form.onsubmit=async event=>{
  event.preventDefault();if(!active()||busy||!baseline||!accounts.has(pick.value))return;
  const pinned=baseline,id=pick.value,a=accounts.get(id),seq=generation,uid=owner;
  const current=()=>active()&&owner===uid&&seq===generation&&pick.value===id;
  const qty=form.elements.max_quantity.value.trim(),gross=form.elements.max_gross.value.trim();
  const body={id,max_quantity:Number(qty),max_gross:gross};
  if(!/^[1-9]\d{0,8}$/.test(qty)||!validQty(body.max_quantity)||units(gross)===null){status.textContent='Enter positive order limits.';return;}
  const supplied=risks.map(k=>form.elements[k].value.trim());
  if(supplied.some(Boolean)||risks.some(k=>pinned[k]!==null)){
   if(supplied.some(x=>units(x)===null)){status.textContent='Enter all four account risk limits. Existing limits cannot be cleared here.';return;}
   for(const [i,k] of risks.entries())body[k]=supplied[i];
   if(units(body.daily_cost_reserve)>=units(body.max_daily_loss)||units(body.max_spread_bps)>10000n*1000000n){
    status.textContent='Daily reserve must be below daily loss limit and spread at most 10000 bps.';return;
   }
  }
  const matchesSaved=r=>r&&r.max_quantity===body.max_quantity&&sameMoney(r.max_gross,body.max_gross)&&
   (!pinned.emergency_latched||r.emergency_latched===true)&&
   risks.every(k=>sameMoney(r[k],Object.hasOwn(body,k)?body[k]:pinned[k]));
  busy=true;state();status.textContent='Checking saved limits…';
  try{
   const fresh=readPolicies(await request('/api/workspace/safety')).get(id);
   if(!current())return;
   if(!same(fresh,pinned))throw Error('Saved limits changed. Refresh before editing.');
   if(!confirm('Save limits for '+a.provider+' · '+a.account+'? Quantity '+body.max_quantity+' · Order gross ₹'+body.max_gross+
      (Object.hasOwn(body,risks[0])?' · Account gross ₹'+body.max_account_gross+' · Daily loss ₹'+body.max_daily_loss+
       ' · Cost reserve ₹'+body.daily_cost_reserve+' · Spread '+body.max_spread_bps+' bps':'')+'. This cannot enable Live or clear an emergency latch.')){
    status.textContent='Save cancelled.';return;
   }
   if(!current())return;
   const reply=await request('/api/workspace/safety/limits',body);
   if(!current())return;
   if(reply?.live_orders_enabled!==false||typeof reply.emergency_latched!=='boolean'||reply.max_quantity!==body.max_quantity||
      !sameMoney(reply.max_gross,body.max_gross)||pinned.emergency_latched&&!reply.emergency_latched||
      (Object.hasOwn(body,risks[0])&&!risks.every(k=>sameMoney(reply[k],body[k]))))throw Error('Save not confirmed. Refresh saved limits.');
   const rows=readPolicies(await request('/api/workspace/safety')),verified=rows.get(id);
   if(!current())return;
   if(!matchesSaved(verified))throw Error('Save not confirmed by saved readback. Refresh limits.');
   policies=rows;busy=false;fill();
   status.textContent='Saved limits verified. You can edit again. This form does not enable Live.'+(verified.emergency_latched?' Emergency latch retained.':'');
  }catch(e){if(current()){baseline=null;status.textContent=e.message||'Save not confirmed. Refresh saved limits.';}}
  finally{if(current()){busy=false;state();}}
 };
 return {bind(uid){if(uid!==owner||!uid){owner=uid;clear();}},show(page){if(page==='paper')refresh();else clear();},
  focusAccount(id){if(!active())return; $('quantSafetyCard').scrollIntoView({block:'start'});
   if(!busy&&accounts.has(id)){pick.value=id;fill();pick.focus();}}};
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
<h2>Settings</h2>
<section class="card" aria-label="Appearance"><h3>Appearance</h3>
<label for="quantAccentPalette">Accent palette <select id="quantAccentPalette">
<option value="default">Current default</option><option value="emerald">Emerald</option>
<option value="cyan">Cyan</option><option value="amber">Amber</option></select></label>
<label for="quantChartTheme">Candlestick chart appearance <select id="quantChartTheme">
<option value="dark">Dark</option><option value="light">Light</option></select></label>
<p>Appearance changes apply to this session. Chart appearance changes native candlestick surfaces, not the workspace wallpaper. Market gain/loss colors and green card borders remain unchanged.</p>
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
<section id="quantAdminScore" aria-label="Saved GB AI outcomes"></section>
""" + BLIND_AUDIT_HTML + """
</section>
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

ACCOUNT_JS = BLIND_AUDIT_JS + r"""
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
 const blindAudit=quantBlindAudit($,node,api,()=>adminActive()&&adminTab==='health'&&quantSession.isOwner(),()=>session?.uid);
 function adminReset(){
  blindAudit.reset();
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
 function brokerSlotGroups(r){
  // The server registry is the authoritative six-slot product contract. An
  // absent/invalid slot list is not a connected broker or a usable route.
  const expected=['dhan','upstox','kotak','groww',null,null];
  // Previously assigned legacy providers can still be owner-visible stored
  // account records, but are not active six-slot integrations or verifiable.
  const legacy=new Set(['angel','fyers','breeze','shoonya','zerodha','flattrade']);
  if(!Array.isArray(r.slots)||r.slots.length!==expected.length||
     r.slots.some((slot,i)=>!slot||slot.slot!==i+1||slot.provider!==expected[i]||
       slot.reserved!==(expected[i]===null)||typeof slot.display_name!=='string'||
       !slot.display_name.trim()||slot.display_name.length>64)||
     !Array.isArray(r.items)||r.items.length>100||
     r.items.some(x=>!accountId.test(x?.id??'')||x.live_orders_enabled!==false||
       (!supported.has(x.provider)&&!legacy.has(x.provider))||typeof x.configured!=='boolean')||
     new Set(r.items.map(x=>x.id)).size!==r.items.length)
   throw Error('Unexpected broker report scope');
  return {slots:r.slots.map(slot=>({slot,accounts:r.items.filter(x=>x.provider===slot.provider)})),
          legacy:r.items.filter(x=>legacy.has(x.provider))};
 }
 function renderBrokerSlots(groups,out,n){
  for(const {slot,accounts} of groups.slots){
   const card=node('section','');card.setAttribute('data-broker-slot',slot.slot);
   card.setAttribute('aria-label','Broker slot '+slot.slot+' '+slot.display_name);
   card.append(node('h4','Slot '+slot.slot+' · '+slot.display_name));
   if(slot.reserved){
    card.append(node('p','Reserved for future broker integration. No account or verification available.'));
    out.append(card);continue;
   }
   if(!accounts.length)card.append(node('p','No saved account for this slot.'));
   for(const x of accounts){
    profileAccounts.set(x.id,x);
    for(const k of routeFields)routing.elements[k].append(new Option(masked(x),x.id));
    const row=node('article',''),line=node('p',x.configured?'Configuration saved · not verified here':'Not configured');
    line.setAttribute('role','status');
    row.append(node('strong',masked(x)),line);
    if(x.configured&&supported.has(x.provider)){
     const button=node('button','Verify read-only connection');button.type='button';button.className='btn';
     button.onclick=()=>verification(x,line,button,n);row.append(button);
    }
    card.append(row);
   }
   out.append(card);
  }
  if(groups.legacy.length){
   const card=node('section','');card.setAttribute('data-broker-legacy','true');
   card.append(node('h4','Other saved accounts · Unsupported providers'),
    node('p','These are existing assigned account records, not active six-slot integrations. No verification available.'));
   for(const x of groups.legacy){
    // Preserve an existing saved route reference without presenting a
    // legacy provider as supported by Paper or Live execution.
    profileAccounts.set(x.id,x);
    for(const k of routeFields)routing.elements[k].append(new Option(masked(x)+' · Unsupported',x.id));
    const row=node('article','');row.append(node('strong',masked(x)),
     node('p',x.configured?'Configuration saved · Unsupported provider':'Not configured · Unsupported provider'));
    card.append(row);
   }
   out.append(card);
  }
 }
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
   const groups=brokerSlotGroups(r);
   if(r.self_enrollment_available===true){enrollHost.hidden=false;enrollFields.disabled=false;enrollMode();}
   else clearEnrollment();
   status.textContent=r.items.length+' saved account'+(r.items.length===1?'':'s')+' · Status only';
   renderBrokerSlots(groups,out,n);
   await loadRoute(n);
  }catch(_){if(profileActive()&&n===profileRev){
    clearRoute();clearEnrollment();out.replaceChildren();status.textContent='Stored broker status unavailable.';
  }}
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
    // A historic healthy result is not current evidence when the observer
    // marks it stale, nor when an older response omits freshness altogether.
    const state=x.stale===true?'Stale sample · last state '+x.state:
     x.stale===false?x.state:'Freshness unavailable · last state '+x.state;
    const age=Number.isFinite(x.age_seconds)&&x.age_seconds>=0?' · '+x.age_seconds+'s old':'';
    checks.append(node('p',x.check_id.replaceAll('_',' ')+' · '+state+' · '+(x.sampled_at??'No stored sample')+age+ms));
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
   if(r.prepared_math&&typeof r.prepared_math==='object'&&!Array.isArray(r.prepared_math))
    reports.append(preparedMathDiagnostics(r.prepared_math,node));
   const input=await api('/api/admin/quant-lab/preload',undefined,q.signal).catch(()=>null);
   if(q.active()&&input?.scope==='this_process_last_hour'&&input.preload_inputs_only===true&&input.live_orders_enabled===false){
    const prep=node('section','');prep.append(node('h4','Background input preparation'));
    for(const [key,title] of [['instrument','Instrument Home and chart inputs'],['builder','Builder Library inputs'],['portfolio','Manual Portfolio inputs']]){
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
  'scans/library','scans/alerts','alerts/rules','strategies','holdings','watchlist','brokers','routing','safety','trading/runs','trading/templates','quant-lab/startup','quant-lab/market-intelligence',
  'notifications/preferences','research/library','research/shares','research/chart/indicators','labs/layout','labs/projects','labs/citations/chart-drawings','gb-ai/scorecard','gb-ai/journal',
 ]);
 const postOperations=new Set([
  'scans/run','scans/snapshot','scans/history','scans/save','scans/archive','scans/alerts/set','alerts/create','scans/strategy-setup','scans/strategy-setup/export',
  'notifications/list','notifications/mark','notifications/preferences/save','notifications/quiet-hours/save','quant-lab/preload',
  'instrument/research','research','research/read','research/save','research/compare','research/xray','backtest/coverage','backtest/reports','backtest/report',
  'research/shares/create','research/shares/read','research/shares/revoke',
  'charts/stress-bundle','research/chart/calendar-studies','labs/catalog','labs/data','labs/engines','labs/evidence',
  'labs/replay/acquired/prepare','labs/replay/acquired/reopen','labs/citations/strategy','labs/citations/chart-drawing','labs/citations/scan-matches','labs/citations/scan-match',
  'charts/stress-replay',
  'labs/projects/read','labs/projects/save','labs/projects/history','labs/projects/revision','labs/projects/package',
  'labs/projects/chart-preferences','labs/save','labs/options/catalog','labs/options/model','labs/options/risk',
  'labs/options/history/expiries','labs/options/history/contracts','labs/options/history/read','labs/options/history/snapshot','labs/options/history/term',
  'labs/replay/prepare','labs/replay/reopen',
  'strategies/save','strategies/import','strategies/archive','strategies/visibility','strategies/export',
  'strategies/review','routing','safety/limits','brokers/connect','brokers/enroll','holdings/save','holdings/delete','watchlist/add','watchlist/delete','trading/chart','trading/paper/preflight','trading/live-preflight','trading/start','trading/paper/stop','gb-ai/popup-settings','gb-ai/popup-settings-save','labs/portfolio/import','labs/scenario','labs/scenario/board','labs/dataset','labs/dataset/transform','labs/dataset/correlation','labs/dataset/scan','labs/financial-history',
  'labs/equation','labs/cost','labs/execution-quality','labs/sheet','labs/sheet/snapshot','labs/sheet/graph','labs/sheet/graph/xlsx','labs/sheet/model-iv',
  'labs/sheet/import','labs/sheet/xlsx/import','labs/sheet/xlsx/preview-workbook','labs/sheet/xlsx/export',
 ]);
 if(typeof GB_LONG_BACKTEST_UI_ENABLED!=='undefined'&&GB_LONG_BACKTEST_UI_ENABLED===true){
  for(const operation of ['capability','list','start','status','cancel','retry','summary','trade-page','chart'])postOperations.add('backtest/long/'+operation);
 }
 const routeBase='/api/workspace/';
 async function request(path,body,signal){
  const method=body===undefined?'GET':'POST', operation=path.startsWith(routeBase)?path.slice(routeBase.length):null;
  const target=path.split('?',1)[0];
  if(['labs/options/history/expiries','labs/options/history/contracts','labs/options/history/read'].includes(operation)&&body?.account_id!==null)
    throw Error('Quant Lab supports explicit central archive history only.');
  const ownerAdmin=role==='owner'&&(method==='GET'
    ? ['/api/admin/guardian','/api/admin/users','/api/admin/data-center','/api/admin/data-center/archive-dates','/api/admin/data-center/private-upstox-dates','/api/admin/data-center/scheduler','/api/admin/quant-lab/preload','/api/workspace/brokers/upstox-intake-status'].includes(target)
    : ['/api/admin/invites','/api/admin/data-center/scheduler','/api/admin/announcements/create','/api/admin/announcements/withdraw','/api/admin/gb-ai/blind-research'].includes(path));
  const announcementRead=method==='GET'&&path==='/api/announcements';
  if(!principal||!ready||(!ownerAdmin&&!announcementRead&&!(method==='GET'?getOperations:postOperations).has(operation)))
    throw Error('This data connection is unavailable in the browser test.');
  if(method==='POST'){
   if(operation?.startsWith('strategies/')&&['save','import','archive','visibility','adopt'].includes(operation.split('/').pop()))quantWarm.invalidate('builder');
   if(operation?.startsWith('backtest/')&&operation!=='backtest/coverage')quantWarm.invalidate('builder');
   if(operation?.startsWith('holdings/')||operation?.startsWith('watchlist/'))quantWarm.invalidate('portfolio');
   if(operation?.startsWith('watchlist/'))quantWarm.invalidate('instrument');
  }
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
 return {request,account:()=>principal,isOwner:()=>ready&&role==='owner',enable(uid,nextRole=null){if(uid!==principal||nextRole!==role)epoch++;principal=uid;role=nextRole;ready=!!uid;},suspend(){ready=false;epoch++;}};
})();
const quantRetainedStress=quantRetainedStressController(quantSession);
const quantUnread=(()=>{
 const bell=$('#quantNoticeBell'),nav=$('#quantNavAlerts'),badge=$('#quantUnreadBadge');
 const navBadge=h('span',{class:'quant-unread-badge','aria-hidden':'true'},'?');nav.append(navBadge);
 let owner=null,revision=0;
 const paint=count=>{
  const known=Number.isSafeInteger(count)&&count>=0;
  const value=known?(count>99?'99+':String(count)):'?';
  badge.textContent=navBadge.textContent=value;
  const label=known?'Alerts · '+count+' unread notifications':'Alerts · unread count unavailable';
  bell.setAttribute('aria-label',label);nav.setAttribute('aria-label',label);
  bell.title=label;badge.dataset.state=navBadge.dataset.state=known?'known':'unknown';
 };
 function clear(){owner=null;revision++;paint(null);bell.hidden=true;}
 function bind(uid){clear();if(uid&&quantSession.account()===uid){owner=uid;bell.hidden=false;}}
 function begin(invalidate=false){if(!owner||quantSession.account()!==owner)return null;
  if(invalidate)paint(null);return {owner,revision:++revision};}
 function finish(ticket,count){if(!ticket||ticket.owner!==owner||ticket.revision!==revision||quantSession.account()!==owner||document.hidden)return;
  paint(Number.isSafeInteger(count)&&count>=0?count:null);}
 bell.onclick=()=>{if(owner&&quantSession.account()===owner)showQuantPage('alerts');};
 bell.prepend(h('span',{html:ic('bell'),'aria-hidden':'true'}));
 clear();return {bind,clear,begin,finish};
})();
const quantWarm=(()=>{
 const cached=new Map(),versions=new Map();
 let timer=null,owner=null,ownerRole=null,generation=0;
 const name=(surface,selection)=>surface==='instrument'?'instrument:'+selection?.exchange+':'+selection?.symbol:surface;
 const allowed=()=>!document.hidden&&gbQuantPage==='home'&&navigator.onLine!==false&&
      !navigator.connection?.saveData&&!['slow-2g','2g'].includes(navigator.connection?.effectiveType);
 const stop=()=>{
  generation++;owner=null;ownerRole=null;clearTimeout(timer);timer=null;
  for(const item of cached.values())item.abort.abort();
  cached.clear();versions.clear();
 };
 async function background(uid,seq,surface,selection){
  if(!allowed()||owner!==uid||generation!==seq||quantSession.account()!==uid)return;
  const key=name(surface,selection),abort=new AbortController(),slot={surface,abort,value:null,expires:0};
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
   if(surface==='portfolio'&&(r.data.holdings?.source!=='manual_unverified'||
     ![r.data.holdings,r.data.watchlist].every(x=>Array.isArray(x?.items)&&x.items.length<=100)))return;
   slot.value=r.data;slot.expires=performance.now()+(surface==='instrument'?45000:12000);
  }catch(_){/* Foreground reads still use the existing API. */}
  finally{clearTimeout(timeout);if(!slot.value&&cached.get(key)===slot)cached.delete(key);}
 }
 function start(snapshot){
  stop();
  if(!snapshot.uid||!['owner','trader','researcher','team_lead'].includes(snapshot.role))return;
  owner=snapshot.uid;ownerRole=snapshot.role;
  if(!allowed())return;
  const uid=owner,seq=generation;
  const first=snapshot.watch.state==='available'?snapshot.watch.items[0]:null;
  // A background job is independent of a navigation click. If the user
  // leaves Home before it starts, cancel rather than label that click a warm.
  timer=setTimeout(async()=>{
   timer=null;
   if(first)await background(uid,seq,'instrument',first);
   if(allowed())await background(uid,seq,'builder',null);
   if(allowed())await background(uid,seq,'portfolio',null);
  },1000);
 }
 function invalidate(surface){
  versions.set(surface,(versions.get(surface)||0)+1);
  for(const [key,item] of cached)if(item.surface===surface){item.abort.abort();cached.delete(key);}
 }
 async function take(surface,selection=null){
  if(!owner||quantSession.account()!==owner||document.hidden)return null;
  const key=name(surface,selection),item=cached.get(key);
  if(!item)return null;
  cached.delete(key);
  if(!item.value||performance.now()>item.expires){item.abort.abort();return null;}
  const uid=owner,role=ownerRole,seq=generation,version=versions.get(surface)||0,abort=new AbortController();
  const timeout=setTimeout(()=>abort.abort(),1800);
  try{
   // Cookie may have changed in a different visible tab since preload.
   const r=await fetch('/api/auth/me',{credentials:'same-origin',mode:'same-origin',cache:'no-store',
      redirect:'error',signal:abort.signal,headers:{'X-GB-Principal':uid}});
   const data=r.ok?await r.json():null;
   if(seq!==generation||owner!==uid||ownerRole!==role||quantSession.account()!==uid||document.hidden)return null;
   if(r.status===401||(r.ok&&(data?.uid!==uid||data?.role!==role))){clearQuantSession('Session changed');return null;}
   if(data?.uid!==uid||data?.role!==role||abort.signal.aborted||performance.now()>item.expires||
      version!==(versions.get(surface)||0))return null;
   return item.value;
  }catch(_){return null;}
  finally{clearTimeout(timeout);}
 }
 return {start,stop,take,invalidate};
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
) + r"""
const gbCopilotHostActive=()=>!!principal&&!document.hidden&&!$('t-quant-labs').hidden&&$('gbCopilot').open;
""" + WORKSPACE_COPILOT_JS + SCAN_JS.replace(
    "for(const v of scanColumns.map(k=>scanDisplayedValue(r,k)))tr.insertCell().textContent=v??'Unavailable';",
    "for(const k of scanColumns){const td=tr.insertCell();"
    "if(k==='symbol')td.append(quantInstrumentLink(r));else td.textContent=scanDisplayedValue(r,k)??'Unavailable';}",
) + ADVANCED_RESEARCH_JS + r"""

 function clearChartResearch(){clearAdvancedResearchCard($('quantAdvancedResearchCard'));}
 function bindChartResearch(){const selected=quantSelectedInstrument,owner=principal;bindAdvancedResearchCard($('quantAdvancedResearchCard'),selected,()=>principal===owner&&!!owner&&gbQuantPage==='mchart'&&quantSelectedInstrument===selected);}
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
  enable(uid){if(!uid||uid!==principal){epoch++;clearLab(true);resetFund(true);gbResetCopilot();
    $('labDetailTitle').textContent='';$('labDetailBody').replaceChildren();
   }
   principal=uid;},
  suspend(){dockClearLinkedHighlight();resetFund(true);if($('labDetail').open)$('labDetail').close();gbResetCopilot();},
  show(page){
   $('workspace').hidden=page!=='scan';
   if(page!=='quant-labs'){dockClearLinkedHighlight();gbResetCopilot();}
   if(page!=='fund'&&fundAbort)resetFund();
   if($('labDetail').open)$('labDetail').close();
  },
  analyze({symbol,exchange},frame,periodWindow){
   $('labExchange').value=exchange;labSourceControls();
   $('labSymbol').value=symbol;$('labTimeframe').value=frame;labWindowControls();
   if(['daily','weekly','monthly'].includes(frame)&&[20,60,120].includes(periodWindow))
    $('labWindow').value=String(periodWindow);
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
  resetSetupScan,refresh:refreshScanLibrary,clearChartResearch,bindChartResearch
 };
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
 const nav=$('#quantNav'),side=$('#side'),bar=$('#gbQuickBar'),tabs=$('#gbQuickTabs'),
       drawer=$('#drawer'),menu=$('#menubtn'),bottom=$('#bnav'),closeButton=$('#quantMenuClose'),workButton=$('#quantWorkMode');
 const desktop=window.matchMedia('(min-width:900px)');
 let enabled=false,active=null,lastMenuButton=null,workMode=false;
 const drawerLayout=()=>!desktop.matches||workMode;
 function syncWorkMode(){
  document.body.classList.toggle('quant-work-mode',enabled&&workMode);
  workButton.hidden=!enabled;workButton.setAttribute('aria-pressed',String(workMode));
 }
 function resetWorkMode(){workMode=false;syncWorkMode();layout();}
 workButton.onclick=()=>{if(enabled){workMode=!workMode;syncWorkMode();layout();}};
 // History contains page keys only: never persist an instrument, strategy,
 // report, or account identifier. A new owner gets a fresh ephemeral scope.
 const newHistoryScope=()=>globalThis.crypto?.randomUUID?.()??String(Date.now())+':'+String(Math.random());
 let historyScope=newHistoryScope(),historyPage=null,restoringHistory=false;
 function resetHistory(){historyScope=newHistoryScope();historyPage=null;restoringHistory=false;}
 function writeHistory(page,replace){
  try{
   const state={gbQuantPage:{scope:historyScope,page}};
   window.history[replace?'replaceState':'pushState'](state,'');
   historyPage=page;
  }catch(_){/* Navigation remains available if browser history is restricted. */}
 }
 function recordHistory(page){
  if(restoringHistory)return;
  if(historyPage===null){writeHistory(page,true);return;}
  if(historyPage!==page)writeHistory(page,false);
 }
 window.addEventListener('popstate',event=>{
  if(!enabled)return;
  const item=event.state?.gbQuantPage;
  if(!item||item.scope!==historyScope||typeof item.page!=='string'||!Object.hasOwn(quantPages,item.page))return;
  const page=item.page==='stock'&&!quantSelectedInstrument?'home':item.page;
  restoringHistory=true;
  try{
   go(page);historyPage=page;
   if(page!==item.page)writeHistory(page,true);
  }finally{restoringHistory=false;}
 });
 const icon=name=>h('span',{html:ic(name),'aria-hidden':'true'});
 for(const [page,[id,,nameIcon]] of Object.entries(quantPages)){
  const button=$('#quantNav'+id);if(button){button.prepend(icon(nameIcon));button.onclick=()=>go(page);}
 }
 function close(restore=true){
  if(drawer.open)drawer.close();
  for(const button of [menu,mobileMenu])button.setAttribute('aria-expanded','false');
  const trigger=lastMenuButton;lastMenuButton=null;
  if(restore&&enabled&&drawerLayout())trigger?.focus({preventScroll:true});
 }
 function open(trigger){
  if(!enabled||!drawerLayout()||drawer.open)return;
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
  (drawerLayout()?$('#quantDrawerScroll'):side).append(nav);
  side.hidden=!enabled||drawerLayout();
  bottom.hidden=!enabled||desktop.matches||workMode;
  menu.hidden=!enabled||!drawerLayout();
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
  recordHistory(page);
  for(const [name,[id]] of Object.entries(quantPages)){
   const button=$('#quantNav'+id),selected=name===page;if(!button)continue;
   button.classList.toggle('on',selected);
   button.setAttribute('aria-pressed',String(selected));
   if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  }
  for(const b of bottom.querySelectorAll('[data-quant-bottom]')){
   const selected=b.dataset.quantBottom===page;
   b.classList.toggle('on',selected);
   if(selected)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  }
  const selected=quantSelectedInstrument;
  const signature=page+':'+(selected?selected.exchange+':'+selected.symbol:'');
  if(active===signature)return;
  active=signature;$('#gbQuickContext').textContent=page==='stock'&&selected?selected.symbol:quantPages[page][1];
  const destinations=new Set(quick[page].filter(target=>target!=='stock'||selected));
  for(const target of ['scan','quant-labs','sai','home','data'])
   if(destinations.size<quick[page].length&&target!==page)destinations.add(target);
  tabs.replaceChildren(...[...destinations].map(target=>{
   const name=target==='stock'?selected.symbol:quantPages[target][1];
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
  syncWorkMode();layout();
 }
 return {enable,show,resetHistory,resetWorkMode};
})();
const quantLibrary=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 let epoch=0,owner=null;
 const resetSetupScan=quantResearch.resetSetupScan;
 const selectSavedTradingRevision=row=>{showQuantPage('paper',false,true);quantPaper.fromLibrary(row);};
 const options={paper:true,openBuilder(row){showQuantPage('quant-builder');quantBuilder.openSavedInBuilder(row);},
  openResults(row){showQuantPage('res',false,true);quantBuilder.openSavedInResults(row);}};
 async function refreshTradingRuns(warm=false){
  if(!owner)return;
  const gen=epoch,seq=++libraryRevision;
  $('libraryRefresh').disabled=true;
  try{
   const result=(warm===true?await quantWarm.take('builder'):null)??await api('/api/workspace/strategies');
   if(gen!==epoch||seq!==libraryRevision)return;
   if(!Array.isArray(result.items))throw Error('Strategy Library unavailable');
   renderStrategyLibrary(result,[],options);
  }catch(e){if(gen===epoch&&seq===libraryRevision)$('libraryStatus').textContent=e.message;}
  finally{if(gen===epoch&&seq===libraryRevision)$('libraryRefresh').disabled=false;}
 }
""" + STRATEGY_LIBRARY_JS + r"""
 return {
  bind(uid){if(uid!==owner||!uid){owner=uid;epoch++;clearStrategyLibrary();}},
  show(page){if(page==='pre')refreshTradingRuns(true);}
 };
})();

const quantPortfolio=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 let epoch=0,owner=null;
 const onPortfolioContext=null,afterPortfolioChange=()=>{quantHomeDirty=true;};
 const msg=content=>{$('quantPortfolioNotice').textContent=content;};
 const portfolioWarmInputs=async()=>{const data=await quantWarm.take('portfolio');return data?[data.holdings,data.watchlist]:null;};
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
  show(page){if(page==='pf')portfolioRefresh(true);}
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
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/,digest=/^[a-f0-9]{64}$/;
 const symbol=/^[A-Z0-9][A-Z0-9&._-]{0,39}$/;
 const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&
  Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
 let scope=null,request=null;
 function clear(){request?.abort();request=null;scope=null;root.replaceChildren();status.textContent='';reload.disabled=false;}
 const visible=()=>scope&&scope===quantSession.account()&&gbQuantPage==='intel';
 function validRow(r){
  const rule=r?.rule;
  return !!r&&typeof r.entry_id==='string'&&uuid.test(r.entry_id)&&typeof r.instrument_id==='string'&&uuid.test(r.instrument_id)&&
   typeof r.symbol==='string'&&symbol.test(r.symbol)&&['NSE','BSE'].includes(r.exchange)&&day(r.recorded_day)&&
   typeof r.created_at==='string'&&Number.isFinite(Date.parse(r.created_at))&&
   typeof r.evidence_digest==='string'&&digest.test(r.evidence_digest)&&r.source==='stored_yahoo_daily'&&
   r.execution_eligible===false&&r.evidence_count===50&&r.horizon_observations===5&&
   rule?.rule==='v5_sma20_50_v4_kaufman14_v1'&&['long','cash'].includes(rule.signal)&&
   rule.live===false&&rule.execution_eligible===false&&day(rule.as_of)&&rule.as_of<=r.recorded_day&&
   typeof rule.observation_sha256==='string'&&digest.test(rule.observation_sha256)&&
   typeof rule.efficiency_ratio14==='string'&&/^[01][.]\d{4}$/.test(rule.efficiency_ratio14)&&
   Number(rule.efficiency_ratio14)<=1&&(rule.signal!=='long'||Number(rule.efficiency_ratio14)>=.30);
 }
 function card(row){
  const rule=row.rule,long=rule.signal==='long';
  const out=h('article',{class:'card'},node('h3',row.exchange+':'+row.symbol),
   node('strong',long?'Rule condition met · long':'Cash abstention · rule condition not met'),
   node('p','Stored evidence as of '+rule.as_of+' · recorded '+row.recorded_day+' IST'),
   node('p','Rule: SMA20 > SMA50 and Kaufman ER14 ≥ 0.30. Recorded ER14 '+rule.efficiency_ratio14+
    (long?' · Both conditions met.':' · At least one condition not met; not a bearish prediction.')),
   node('p','Confidence: not calibrated. This is a frozen historical rule observation, not a live signal or recommendation.'),
   node('p','Source: Stored Yahoo daily · '+row.evidence_count+' observations · Evaluation horizon '+row.horizon_observations+' observations'),
   node('small','Evidence SHA-256 '+row.evidence_digest));
  const open=h('button',{class:'btn',type:'button',on:{click:()=>{
   if(visible()&&out.isConnected)openQuantAnalysis({exchange:row.exchange,symbol:row.symbol},'daily');
  }}},'Open current stored research');
  out.append(open);return out;
 }
 async function load(){
  if(!visible())return;
  request?.abort();const token=new AbortController(),owner=scope;request=token;
  const current=()=>token===request&&scope===owner&&visible();
  reload.disabled=true;status.textContent='Reading recorded GB AI rule observations…';root.replaceChildren();
  try{
   const r=await api('/api/workspace/gb-ai/journal',undefined,token.signal);
   if(!current())return;
   if(r?.execution_eligible!==false||typeof r.truncated!=='boolean'||!Array.isArray(r.items)||r.items.length>100||
      !r.items.every(validRow)||new Set(r.items.map(x=>x.entry_id)).size!==r.items.length)throw Error('Unexpected saved analysis evidence');
   if(!r.items.length)root.replaceChildren(node('p','No recorded GB AI rule observations are available. No current signal is inferred.'));
   else root.replaceChildren(...r.items.map(card));
   status.textContent=r.items.length+' recorded rule observations'+(r.truncated?' · List limited':'')+' · Not live';
  }catch(_){if(current()){root.replaceChildren();status.textContent='Saved analysis evidence unavailable. Try refreshing.';}}
  finally{if(current()){request=null;reload.disabled=false;}}
 }
 reload.onclick=load;
 return {show(page){
  if(page!=='intel')clear();
  else if(scope!==quantSession.account()||!scope){clear();scope=quantSession.account();if(scope)load();}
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

""" + PREPARED_LATENCY_JS + NOTICE_LINE_JS + r"""
const quantNoticePreferences=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 const panel=$('quantNoticePrefs'),host=$('quantNoticeCategories'),status=$('quantNoticePrefStatus'),
   start=$('quantQuietStart'),end=$('quantQuietEnd'),announcements=$('quantAnnouncements'),form=$('quantAnnounceForm');
 const categories=['strategy','order','system','market'],uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 let active=false,generation=0,busy=false,request=null,loaded=false;
 const validQuiet=q=>q===null||q?.tz==='Asia/Kolkata'&&[q.start_minute,q.end_minute].every(x=>Number.isInteger(x)&&x>=0&&x<1440)&&q.start_minute!==q.end_minute;
 const hhmm=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
 const minutes=value=>{const m=/^([0-9]{2}):([0-9]{2})$/.exec(value||'');return m?Number(m[1])*60+Number(m[2]):null;};
 const current=(gen,owner)=>active&&gen===generation&&owner===quantSession.account()&&panel.open;
 function lock(value){for(const control of panel.querySelectorAll('button,input,select'))control.disabled=value;}
 function clear(){generation++;request?.abort();request=null;busy=false;loaded=false;panel.open=false;active=false;host.replaceChildren();
  announcements.replaceChildren();form.reset();form.hidden=true;start.value=end.value='';status.textContent='';lock(true);}
 function showQuiet(q){if(!validQuiet(q))throw Error('Unexpected quiet hours');
  start.value=q?hhmm(q.start_minute):'';end.value=q?hhmm(q.end_minute):'';quantPopup.setQuiet(q);}
 function showAnnouncements(items,gen,owner){
  if(!Array.isArray(items)||items.length>20||!items.every(x=>uuid.test(x.id)&&typeof x.message==='string'&&x.message.length<=500&&
     ['info','warning'].includes(x.severity)&&Number.isFinite(Date.parse(x.created_at))&&(x.expires_at===null||Number.isFinite(Date.parse(x.expires_at)))))
    throw Error('Invalid announcement receipt');
  announcements.replaceChildren();
  for(const item of items){const row=node('article',''),date=new Date(item.created_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'});
   row.append(node('strong',item.severity.toUpperCase()+' · '+item.message),node('p',date+' IST'+(item.expires_at?' · until '+new Date(item.expires_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':'')));
   if(quantSession.isOwner()){
    const withdraw=node('button','Withdraw announcement');withdraw.type='button';
    withdraw.onclick=()=>{if(current(gen,owner)&&quantSession.isOwner()&&!busy&&confirm('Withdraw this announcement for all users?'))
      mutate('/api/admin/announcements/withdraw',{announcement_id:item.id},r=>{if(r.id!==item.id||r.withdrawn!==true)throw Error('Withdrawal not confirmed');},true);};
    row.append(withdraw);
   }
   announcements.append(row);
  }
  if(!items.length)announcements.append(node('p','No active announcements.'));
  form.hidden=!quantSession.isOwner();
 }
 async function load(note=''){
  if(!active||!panel.open||busy||!quantSession.account())return;
  const gen=generation,owner=quantSession.account(),controller=new AbortController();request=controller;busy=true;loaded=false;lock(true);status.textContent='Reading saved preferences…';
  try{
   const [p,a]=await Promise.all([api('/api/workspace/notifications/preferences',undefined,controller.signal),api('/api/announcements',undefined,controller.signal)]);
   if(!current(gen,owner))return;
   if(p.critical_always_delivered!==true||!Array.isArray(p.categories)||p.categories.length!==4||
     !categories.every(k=>p.categories.filter(x=>x.category===k&&typeof x.enabled==='boolean').length===1)||
     p.channels?.in_app!=='available'||!validQuiet(p.quiet_hours))throw Error('Invalid notification preferences');
   host.replaceChildren();
   for(const category of categories){
    const item=p.categories.find(x=>x.category===category),label=node('label',category+' '),box=node('input','');
    box.type='checkbox';box.checked=item.enabled;box.setAttribute('aria-label','Noncritical '+category+' notices');
    box.onchange=()=>{const enabled=box.checked;mutate('/api/workspace/notifications/preferences/save',{category,enabled},r=>{
      if(r.category!==category||r.enabled!==enabled)throw Error('Preference not confirmed');
    },true);};
    label.append(box);host.append(label);
   }
   host.append(node('p','Critical notices are always delivered. In-app available. Android background: permission and signed-in session required. External channels: Builder profile only.'));
   showQuiet(p.quiet_hours);showAnnouncements(a.items,gen,owner);loaded=true;status.textContent=(typeof note==='string'&&note?note+' · ':'')+'Saved preferences · IST';
  }catch(e){if(current(gen,owner)){host.replaceChildren();announcements.replaceChildren();form.hidden=true;start.value=end.value='';status.textContent='Preferences unavailable: '+e.message;}}
  finally{if(current(gen,owner)){busy=false;request=null;lock(!loaded);$('quantNoticePrefsRefresh').disabled=false;}}
 }
 async function mutate(path,body,check,refresh){
  if(!active||!panel.open||busy||!loaded||!quantSession.account())return;
  const gen=generation,owner=quantSession.account(),controller=new AbortController();request=controller;busy=true;lock(true);status.textContent='Saving…';
  let note='Saved · critical notices unchanged';
  try{const r=await api(path,body,controller.signal);if(!current(gen,owner))return;check(r);status.textContent='Saved · critical notices unchanged';}
  catch(e){if(current(gen,owner))note='Change not confirmed: '+e.message;}
  finally{if(current(gen,owner)){busy=false;request=null;lock(false);if(refresh)load(note);else status.textContent=note;}}
 }
 $('quantNoticePrefsRefresh').onclick=load;
 $('quantQuietSave').onclick=()=>{const a=minutes(start.value),b=minutes(end.value);if(a===null||b===null||a===b){status.textContent='Enter two different IST times.';return;}
  mutate('/api/workspace/notifications/quiet-hours/save',{start_minute:a,end_minute:b},r=>{if(r.quiet_hours?.start_minute!==a||r.quiet_hours?.end_minute!==b)throw Error('Quiet hours not confirmed');showQuiet(r.quiet_hours);},true);};
 $('quantQuietClear').onclick=()=>mutate('/api/workspace/notifications/quiet-hours/save',{start_minute:null,end_minute:null},r=>{if(r.quiet_hours!==null)throw Error('Quiet hours not cleared');showQuiet(null);},true);
 form.onsubmit=event=>{event.preventDefault();if(!quantSession.isOwner()||!active||!panel.open||busy)return;
  const f=new FormData(form),message=String(f.get('message')).trim(),severity=String(f.get('severity')),raw=f.get('hours'),expires_hours=raw===''?null:Number(raw);
  if(!message||message.length>500||!['info','warning'].includes(severity)||expires_hours!==null&&(!Number.isInteger(expires_hours)||expires_hours<1||expires_hours>720))return;
  if(!confirm('Publish this announcement to all signed-in users?'))return;
  mutate('/api/admin/announcements/create',{message,severity,expires_hours},r=>{if(!uuid.test(r.id))throw Error('Publication not confirmed');form.reset();},true);
 };
 panel.addEventListener('toggle',()=>{if(panel.open)load();else{generation++;request?.abort();request=null;busy=false;lock(true);}});
 return {show(page){if(page==='alerts'){if(!active){active=true;lock(true);}}else clear();}};
})();
""" + CONFIGURED_ALERT_JS + r"""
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
   const read=item.read_at===null,controller=new AbortController();request=controller;writing=true;lock(true);quantUnread.begin(true);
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
  const owner=quantSession.account();
  if(quantSession.isOwner())attachGuardianNoticeDetail(card,item,node,api,()=>active&&gen===generation&&quantSession.isOwner()&&owner===quantSession.account());
  return card;
 }
 async function load(more=false){
  if(!active||busy||writing||(more&&!cursor))return;
  const n=generation, before=more?cursor:null,controller=new AbortController(),unread=quantUnread.begin();request=controller;busy=true;
  lock(true);status.textContent='Reading private notifications…';
  try{
   const result=await api('/api/workspace/notifications/list',{before},controller.signal);
   if(!active||n!==generation)return;
   if(!Array.isArray(result.items)||result.items.length>50||!result.items.every(valid)||
      !Number.isSafeInteger(result.unread)||result.unread<0||
      (result.next!==null&&(!id.test(result.next)||result.next!==result.items.at(-1)?.event_id||result.next===before)))
    throw Error('Invalid alert history');
   quantUnread.finish(unread,result.unread);
   if(!more){host.replaceChildren();seen.clear();quantPopup.takeNotices(result.items);}
   for(const item of result.items)if(!seen.has(item.event_id)){seen.add(item.event_id);host.append(row(item,n));}
   cursor=result.next;older.hidden=!cursor;
   status.textContent=seen.size?result.unread+' unread · '+seen.size+' shown':'No recorded notifications';
  }catch(_){if(active&&n===generation){quantUnread.finish(unread,null);status.textContent='Private notifications unavailable. Try refreshing.';}}
  finally{if(active&&n===generation){busy=false;request=null;lock(false);}}
 }
 reload.onclick=()=>load(false);older.onclick=()=>load(true);
 return {show(page){if(page==='alerts'){if(!active){active=true;load(false);}}else reset();}};
})();
""" + PAPER_REVIEW_JS + SAFETY_SETTINGS_JS + ACCOUNT_JS + r"""
"""+QUANT_ROUTE_STATE_JS+r"""
let gbQuantPage='home',quantSelectedInstrument=null,quantIndexSnapshot=null,quantInstrumentReport=null,quantInstrumentChart=null,quantInstrumentRev=0,quantChartRequest=0;
const quantHistoricalStress=historicalStressForm('quantHistoricalStress',quantSession.request,()=>gbQuantPage==='mchart'?quantSession.account():null);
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
 function setQuiet(q){
  if(!owner||q!==null&&(![q.start_minute,q.end_minute].every(x=>Number.isInteger(x)&&x>=0&&x<1440)||q.start_minute===q.end_minute))return;
  preferencesRev++;quiet=q;render();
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
  const uid=owner,current=new AbortController(),prefsVersion=preferencesRev,unread=quantUnread.begin();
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
   if(r.status==='fulfilled'){takeNotices(r.value.items);quantUnread.finish(unread,r.value.unread);}
   else{notices=[];quantUnread.finish(unread,null);render();}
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
 return {update,bind,stop,render,viewport,takeNotices,setQuiet};
})();

function clearQuantChart(){
 ++quantChartRequest;quantPopup.viewport(null);quantInstrumentChart?.dispose();quantInstrumentChart=null;$('#quantChartPlot').replaceChildren();if(typeof quantResearch!=='undefined'){quantResearch.clearChartResearch();if(gbQuantPage==='mchart')quantResearch.bindChartResearch();}
 $('#quantChartStrategyItems')?.replaceChildren();
 const status=$('#quantChartStrategyStatus');if(status)status.textContent='Choose an index to see matching saved revisions.';
}
function clearQuantInstrument(clearSelection=true){
 ++quantInstrumentRev;quantInstrumentReport=null;quantBuilder.refreshChartContext();clearQuantChart();
 for(const id of ['quantChartOpen','quantSwingOpen','quantLongOpen','quantFundOpen'])$('#'+id).disabled=true;$('#quantInstrumentData').replaceChildren();
 $('#quantInstrumentStatus').textContent='';$('#quantChartStatus').textContent='';
 if(clearSelection){quantSelectedInstrument=null;quantChartSourceModes.clear();quantChartTimeframes.clear();quantChartArchiveFrames.clear();quantChartArchiveWindows.clear();quantChartStyles.clear();$('#quantInstrumentTitle').textContent='';}
}
function showQuantPage(page,loadLibrary=false,enteredWithRevision=false){
 if(!Object.hasOwn(quantPages,page))return;
 const changed=gbQuantPage!==page;
 const scrollReveal=quantRouteState.begin(page,quantSelectedInstrument,changed,enteredWithRevision);
 if(gbQuantPage==='mchart'&&page!=='mchart'){quantHistoricalStress.clear(true);clearQuantChart();}
 gbQuantPage=page;
 if(changed)quantSearch.dismiss();
 for(const id of Object.keys(quantPages))$('#t-'+id).hidden=page!==id;
 quantResearch.show(page);if(!enteredWithRevision||page!=='res')quantBuilder.show(page);
 quantLibrary.show(page);if(!enteredWithRevision||page!=='paper')quantPaper.show(page);quantSafety.show(page);quantAccount.show(page);quantPortfolio.show(page);quantPortfolioAnalytics.show(page);quantMarket.show(page);quantData.show(page);quantAlerts.show(page);quantConfiguredAlerts.show(page);quantNoticePreferences.show(page);quantPopup.render();
 const preview=$('#quantPopupEvidence');preview.replaceChildren();preview.hidden=true;
 quantNavigation.show(page);
 quantRetainedStress.show(page);
 quantRouteState.complete(scrollReveal);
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
  if(global)input.setAttribute('aria-keyshortcuts','/');
  let seq=0,timer=null,abort=null,rows=[],picked=-1,exactCandidate=null;
  const read=()=>{const parts=multi?input.value.split(','):[input.value];return parts.at(-1).trim().toUpperCase().replace(/ +/g,' ');};
  const shown=()=>enabled&&quantSession.account()&&input.isConnected&&!input.closest('[hidden]')&&
    !document.hidden&&document.activeElement===input;
  function dismiss(){
   ++seq;clearTimeout(timer);abort?.abort();abort=null;picked=-1;rows=[];exactCandidate=null;
   box.hidden=true;note.textContent='';list.replaceChildren();
   input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');
  }
  function show(message){
   box.hidden=false;note.textContent=message;
   input.setAttribute('aria-expanded',String(rows.length>0));
  }
  function pick(index,keyboard=false){
   const item=rows[index];
   if(!item||!shown())return;
   dismiss();
   if(global){input.value='';input.blur();}
   else if(multi){const parts=input.value.split(',');parts[parts.length-1]=item.symbol;
    input.value=parts.map(x=>x.trim()).join(', ');input.dispatchEvent(new Event('input',{bubbles:true}));dismiss();}
   else{input.value=item.symbol;input.dispatchEvent(new Event('input',{bubbles:true}));dismiss();}
   choose?.(item);
   if(global&&keyboard&&gbQuantPage==='stock')$('#quantInstrumentTitle')?.focus({preventScroll:true});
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
     const allMatches=[...matches.values()],isExact=row=>row.symbol===prefix||row.name?.toUpperCase()===prefix;
     const exact=allMatches.filter(isExact);
     // A capped response may omit another exact company label. Require
     // uncapped responses from both catalogs before automatic selection.
     exactCandidate=responsive===markets.length&&results.every(r=>r.status==='fulfilled'&&r.value.items.length<30)&&
      exact.length===1?exact[0]:null;
     rows=allMatches.sort((a,b)=>
      Number(b.symbol===prefix)-Number(a.symbol===prefix)||Number(isExact(b))-Number(isExact(a))||
      Number(b.symbol.startsWith(prefix))-Number(a.symbol.startsWith(prefix))||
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
    event.preventDefault();
    if(picked>=0){pick(picked,true);return;}
    // Global search spans both exchanges. A prefix, duplicate exact symbol,
    // or partial catalog cannot safely imply a particular instrument.
    const match=rows.indexOf(exactCandidate);
    if(match>=0)pick(match,true);
    else show('Choose the exact instrument and exchange with arrow keys or a tap.');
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
 // Restore the original Desk slash shortcut without stealing keystrokes
 // from strategy editors, searchable forms, composition, or open dialogs.
 document.addEventListener('keydown',event=>{
  if(event.key!=='/'||event.defaultPrevented||event.isComposing||event.repeat||event.ctrlKey||event.altKey||
     event.metaKey||event.shiftKey||!enabled||!quantSession.account()||document.hidden||slot.hidden||
     !global.isConnected||global.closest('[hidden]')||document.querySelector('dialog[open], [aria-modal="true"]:not([hidden])'))return;
  const target=document.activeElement;
  if(target?.isContentEditable||['INPUT','TEXTAREA','SELECT'].includes(target?.tagName)||
     target?.closest('[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="combobox"]'))return;
  event.preventDefault();global.focus({preventScroll:true});
 });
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
 if(selection.exchange==='INDEX'){
  selectQuantIndexInstrument(selection.symbol);showQuantPage('stock');return;
 }
 quantSelectedInstrument=selection;
 $('#quantInstrumentTitle').textContent=selection.symbol;
 showQuantPage('stock');
 loadQuantInstrument(selection);
}
function selectQuantIndexInstrument(symbol){
 if(!Object.hasOwn(GB_HOME_INDEX_NAMES,symbol))return false;
 quantSelectedInstrument={exchange:'INDEX',symbol};
 clearQuantInstrument(false);
 $('#quantInstrumentTitle').textContent=GB_HOME_INDEX_NAMES[symbol];
 const bar=quantIndexSnapshot?.get(symbol);
 $('#quantInstrumentStatus').textContent='Index · saved Upstox archive, not live';
 $('#quantInstrumentData').replaceChildren(h('article',{class:'card quant-instrument-quote'},
  h('strong',{},bar?'₹'+Number(bar.close).toLocaleString('en-IN'):'—'),
  h('p',{},bar?'Stored observation · '+bar.at.slice(0,16).replace('T',' ')+' IST':'Stored price unavailable')));
 $('#quantChartOpen').disabled=false;$('#quantSwingOpen').disabled=false;$('#quantLongOpen').disabled=false;
 return true;
}
async function loadQuantInstrument(selection){
 clearQuantInstrument(false);
 const rev=quantInstrumentRev,status=$('#quantInstrumentStatus');
 status.textContent='Reading the stored instrument…';
 try{
  const data=await quantWarm.take('instrument',selection)??await quantSession.request('/api/workspace/instrument/research',selection);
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
  quantInstrumentReport=data;quantBuilder.refreshChartContext();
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
 if(!current()||!['BN','N50'].includes(symbol))return;
 quantChartSourceModes.set(symbol,'provider-minutes');
 const archive=h('button',{class:'btn',type:'button',on:{click:()=>{
  if(current())return openQuantIndexArchiveChart(symbol);
 }}},'Open stored archive chart');
 const analysis=h('button',{class:'btn',type:'button',on:{click:()=>{
  if(current())openQuantAnalysis({exchange:'INDEX',symbol},'daily');
 }}},'Open research analysis');
 const refresh=h('button',{class:'btn',type:'button',disabled:true,on:{click:()=>{
  if(current()&&!refresh.disabled)return openQuantProviderIndexChart(symbol);
 }}},'Refresh stored chart');
 const plot=h('div',{});host.append(archive,analysis,refresh,plot);
 status.textContent='Reading stored Upstox one-minute candles…';
 loadQuantChartStrategies();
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
  const count=r.chart_minutes.length,expected=r.closed_minutes_expected;
  if(!Object.hasOwn(coverage,r.state)||!Number.isSafeInteger(expected)||expected<count||expected>1440||
     (r.state==='stored_closed_minutes')!==(count===expected)||
     typeof r.trade_day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(r.trade_day)||
     typeof r.latest_ist!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00\+05:30$/.test(r.latest_ist)||
     !r.latest_ist.startsWith(r.trade_day+'T'))throw Error('Invalid stored coverage');
  const day=Date.parse(r.trade_day+'T00:00:00+05:30'),latest=Date.parse(r.latest_ist);
  if(!Number.isSafeInteger(day)||!Number.isSafeInteger(latest)||
     new Date(day+19800000).toISOString().slice(0,10)!==r.trade_day)throw Error('Invalid stored coverage clock');
  let previous=day-60000,digest=null;
  for(const b of r.chart_minutes){
   if(!b||b.calendar_known!==true||typeof b.calendar_digest!=='string'||!/^[a-f0-9]{64}$/.test(b.calendar_digest)||
      (digest!==null&&b.calendar_digest!==digest)||!Number.isSafeInteger(b.start_ms)||b.start_ms%60000!==0||
      b.start_ms<=previous||b.start_ms<day||b.start_ms>=day+86400000||
      !Number.isSafeInteger(b.session_start_ms)||!Number.isSafeInteger(b.session_end_ms)||
      b.session_start_ms%60000!==0||b.session_end_ms%60000!==0||b.session_start_ms<day||
      b.session_start_ms>b.start_ms||b.session_end_ms<=b.start_ms||b.session_end_ms>day+86400000)
    throw Error('Invalid stored session evidence');
   previous=b.start_ms;digest=b.calendar_digest;
  }
  if(previous!==latest)throw Error('Invalid latest stored minute');
  const chart=new DeskCandleChart(plot,{displayStyles:true}),chosen=quantChartTimeframes.get(symbol)??60;
  quantInstrumentChart=chart;chart.enableMinuteTimeframes(chosen);
  chart.update({instrument:['INDEX',symbol,r.source],interval_seconds:60,stored_history:true,
   chart:{generation:r.trade_day,closed:r.chart_minutes,current:null}});
  // A local display bucket may be larger than one minute; verify the
  // decoded source observations, never the number of aggregated candles.
  if(chart.masterMinutes?.length!==count||!chart.bars.length){
   status.textContent='The chart could not verify the stored minutes.';return;
  }
  bindQuantChartStyle(chart,'provider-minutes');
  const timeframe=h('select',{'aria-label':'Stored minute chart timeframe'},...DESK_CHART_TIMEFRAMES.map(tf=>
   h('option',{value:String(tf)},tf===3600?'1H':tf/60+'m')));
  timeframe.value=String(chosen);
  timeframe.onchange=()=>{
   if(!current()||quantInstrumentChart!==chart)return;
   const tf=Number(timeframe.value);
   if(chart.setTimeframe(tf))quantChartTimeframes.set(symbol,tf);
   else timeframe.value=String(chart.displayInterval);
  };
  chart.toolbar.append(h('label',{class:'quant-chart-timeframe'},'Timeframe ',timeframe));
  status.textContent=symbol+' · '+r.chart_minutes.length+'/'+r.closed_minutes_expected+
   ' closed Upstox minutes · Last '+r.latest_ist.slice(0,16).replace('T',' ')+' IST · '+coverage[r.state]+' · Not live';
 }catch(error){if(current())status.textContent='Stored minute chart unavailable.';}
 finally{if(current())refresh.disabled=false;}
}
async function openQuantIndexArchiveChart(symbol,frame=quantChartArchiveFrames.get(symbol)??'daily',
 periodWindow=quantChartArchiveWindows.get(symbol+':'+frame)??120){
 if(!['daily','weekly','monthly'].includes(frame)||![20,60,120].includes(periodWindow))return;
 showQuantPage('mchart');clearQuantChart();
 const request=quantChartRequest,host=$('#quantChartPlot'),status=$('#quantChartStatus');
 const current=()=>request===quantChartRequest&&gbQuantPage==='mchart'&&
  quantSelectedInstrument?.exchange==='INDEX'&&quantSelectedInstrument.symbol===symbol;
 if(!current()||!['N50','BN','FIN','SEN'].includes(symbol))return;
 quantChartSourceModes.set(symbol,'archive');quantChartArchiveFrames.set(symbol,frame);
 quantChartArchiveWindows.set(symbol+':'+frame,periodWindow);
 if(['N50','BN'].includes(symbol))host.append(h('button',{class:'btn',type:'button',on:{click:()=>{
  if(current())return openQuantProviderIndexChart(symbol);
 }}},'Open stored provider minutes'));
 host.append(h('button',{class:'btn',type:'button',on:{click:()=>{
  if(current())openQuantAnalysis({exchange:'INDEX',symbol},frame,periodWindow);
 }}},'Open research analysis'));
 const timeframe=h('select',{'aria-label':'Stored archive chart timeframe'},...[
  ['daily','1D'],['weekly','1W'],['monthly','1M']].map(([value,label])=>h('option',{value},label)));
 timeframe.value=frame;timeframe.onchange=()=>{
  if(!current())return;
  if(['daily','weekly','monthly'].includes(timeframe.value)&&timeframe.value!==frame)
   return openQuantIndexArchiveChart(symbol,timeframe.value);
  timeframe.value=frame;
 };
 const range=h('select',{'aria-label':'Stored archive chart range'},...[20,60,120].map(value=>
  h('option',{value:String(value)},'Last '+value+' periods')));
 range.value=String(periodWindow);range.onchange=()=>{
  if(!current())return;
  const value=Number(range.value);
  if([20,60,120].includes(value)&&value!==periodWindow)return openQuantIndexArchiveChart(symbol,frame,value);
  range.value=String(periodWindow);
 };
 host.append(h('div',{class:'quant-chart-archive-controls'},
  h('label',{class:'quant-chart-timeframe'},'Timeframe ',timeframe),
  h('label',{class:'quant-chart-timeframe'},'Archive range ',range)));
 const refresh=h('button',{class:'btn',type:'button',disabled:true,on:{click:()=>{
  if(current()&&!refresh.disabled)return openQuantIndexArchiveChart(symbol,frame,periodWindow);
 }}},'Refresh stored chart');
 const plot=h('div',{});host.append(refresh,plot);
 status.textContent='Reading verified completed '+frame+' archive…';
 loadQuantChartStrategies();
 try{
  const r=await quantSession.request('/api/workspace/research',{exchange:'INDEX',symbol,timeframe:frame,window:periodWindow});
  if(!current())return;
  if(r?.symbol!==symbol||r.exchange!=='INDEX'||r.instrument_key!==symbol||r.source!=='legacy_gb_spot'||
     r.timeframe!==frame||r.window!==periodWindow||r.live!==false||r.execution_eligible!==false||r.provider_verified!==false||
     r.calendar_scope!=='regular_reviewed_sessions_only'||r.period_quality?.current_period_excluded!==true||
     !/^[a-f0-9]{64}$/.test(r.evidence_sha256??'')||!Array.isArray(r.chart_periods)||r.chart_periods.length>periodWindow)
   throw Error('Invalid stored archive evidence');
  const count=r.chart_periods.length;
  if(!count){
   if(r.status!=='no_proven_period')throw Error('Invalid stored archive coverage');
   status.textContent='No verified completed '+frame+' archive periods for '+symbol+' · Not live';return;
  }
  const digest=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
  if(r.status!=='stored_history'||!r.chart_periods.every(b=>b&&b.price_basis==='stored_index_spot'&&
      digest(b.calendar_evidence_sha256)&&(frame==='daily'?
       b.coverage_state==='complete_reviewed_minutes'&&b.expected_minutes===375&&b.source_bars===375:
       b.coverage_state==='complete_reviewed_sessions'&&Number.isSafeInteger(b.expected_sessions)&&
       b.expected_sessions>0&&b.expected_sessions<=(frame==='weekly'?7:31)&&b.source_bars===b.expected_sessions&&
       digest(b.observation_evidence_sha256))))throw Error('Invalid stored archive coverage');
  quantInstrumentChart=new DeskCandleChart(plot,{displayStyles:true});
  quantInstrumentChart.onStoredViewport=bits=>quantPopup.viewport(quantInstrumentChart?.replaySource?null:bits);
  quantInstrumentChart.updateStored(r,frame);
  if(quantInstrumentChart.bars.length!==count){status.textContent='Stored '+frame+' archive chart unavailable.';return;}
  bindQuantChartStyle(quantInstrumentChart,'archive');
  status.textContent=symbol+' · '+count+' verified completed '+frame+' archive periods · Range up to '+periodWindow+' · Original provider unverified · Not live';
 }catch(error){if(current())status.textContent='Stored '+frame+' archive chart unavailable.';}
 finally{if(current())refresh.disabled=false;}
}
// A same-account page revisit or visibility resume may reconstruct the chart,
// but should keep the user's explicit source choice. Owner reset clears it.
const quantChartSourceModes=new Map(),quantChartTimeframes=new Map(),quantChartArchiveFrames=new Map(),quantChartArchiveWindows=new Map(),quantChartStyles=new Map();
function bindQuantChartStyle(chart,source){
 if(!chart.styleSelect)return;
 const selection=quantSelectedInstrument,owner=quantSession.account(),revision=quantChartRequest;
 if(!selection||!owner)return;
 const key=JSON.stringify([selection.exchange,selection.symbol,source]);
 const current=()=>quantInstrumentChart===chart&&quantChartRequest===revision&&gbQuantPage==='mchart'&&
  quantSession.account()===owner&&quantSelectedInstrument?.exchange===selection.exchange&&
  quantSelectedInstrument.symbol===selection.symbol;
 if(!current())return;
 const saved=quantChartStyles.get(key);if(saved)chart.setDisplayStyle(saved);
 chart.styleSelect.onchange=()=>{
  if(!current()||!chart.setDisplayStyle(chart.styleSelect.value)){chart.styleSelect.value=chart.displayStyle;return;}
  quantChartStyles.set(key,chart.displayStyle);
 };
}
let quantChartStrategyRevision=0;
async function loadQuantChartStrategies(){
 const list=$('#quantChartStrategyItems'),status=$('#quantChartStrategyStatus');
 if(!list?.replaceChildren||!status)return;
 const revision=++quantChartStrategyRevision,chartRevision=quantChartRequest,owner=quantSession.account(),selection=quantSelectedInstrument;
 list.replaceChildren();
 if(!owner||gbQuantPage!=='mchart'||selection?.exchange!=='INDEX'||!['BN','N50','FIN','SEN'].includes(selection.symbol)){
  status.textContent='Choose an index to see matching saved revisions.';return;
 }
 const symbol=selection.symbol,current=()=>revision===quantChartStrategyRevision&&chartRevision===quantChartRequest&&
  gbQuantPage==='mchart'&&quantSession.account()===owner&&quantSelectedInstrument?.exchange==='INDEX'&&quantSelectedInstrument.symbol===symbol;
 status.textContent='Reading matching saved strategy revisions…';
 try{
  const receipt=await quantSession.request('/api/workspace/strategies');
  if(!current())return;
  if(!Array.isArray(receipt?.items)||receipt.items.length>100||typeof receipt.truncated!=='boolean')
   throw Error('Invalid saved strategy list');
  const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/,hash=/^[a-f0-9]{64}$/,counts=new Map();
  for(const row of receipt.items)if(typeof row?.strategy_id==='string'&&uuid.test(row.strategy_id))
   counts.set(row.strategy_id,(counts.get(row.strategy_id)||0)+1);
  const rows=receipt.items.filter(row=>row&&row.instrument===symbol&&typeof row.strategy_id==='string'&&
   uuid.test(row.strategy_id)&&row.source_id===row.strategy_id&&typeof row.snapshot_hash==='string'&&
   hash.test(row.snapshot_hash)&&typeof row.name==='string'&&row.name.trim().length>0&&row.name.length<=100&&
   counts.get(row.strategy_id)===1);
  for(const {strategy_id,source_id,snapshot_hash,instrument,name} of rows){
   const exact=Object.freeze({strategy_id,source_id,snapshot_hash,instrument,name});
   const article=h('article',{class:'card quant-chart-strategy'});
   const active=()=>current()&&article.isConnected;
   const results=h('button',{class:'btn',type:'button',on:{click:()=>{
    if(!active())return;showQuantPage('res',false,true);quantBuilder.openSavedInResults(exact);
   }}},'Backtest Results');
   const builder=h('button',{class:'btn',type:'button',on:{click:()=>{
    if(!active())return;showQuantPage('quant-builder');quantBuilder.openSavedInBuilder(exact);
   }}},'Open in Builder');
   article.append(h('strong',{},name),h('small',{},symbol+' · Revision '+snapshot_hash.slice(0,12)),results,builder);list.append(article);
  }
  status.textContent=(rows.length?rows.length+' matching saved revisions':'No matching saved revisions')+
   ' · '+symbol+(receipt.truncated?' · List limited':'');
 }catch(error){if(current()){list.replaceChildren();status.textContent='Saved strategy list unavailable.';}}
}
function openQuantChart(){
 // Opening Chart directly should be useful without requiring a previous
 // Instrument Home visit. An explicit stock context is never overwritten.
 if(!quantSelectedInstrument)selectQuantIndexInstrument('BN');
 const picker=$('#quantChartIndex');
 if(picker)picker.value=quantSelectedInstrument?.exchange==='INDEX'?quantSelectedInstrument.symbol:'';
 const data=quantInstrumentReport,host=$('#quantChartPlot'),status=$('#quantChartStatus');
 if(quantSelectedInstrument?.exchange==='INDEX'){
  const symbol=quantSelectedInstrument.symbol;
  if((symbol==='BN'||symbol==='N50')&&quantChartSourceModes.get(symbol)!=='archive')
   return openQuantProviderIndexChart(symbol);
  return openQuantIndexArchiveChart(symbol);
 }
 showQuantPage('mchart');clearQuantChart();
 status.textContent='Select an instrument with stored history first.';
 if(!data)return;
 quantInstrumentChart=new DeskCandleChart(host,{displayStyles:true});
 quantInstrumentChart.onStoredViewport=bits=>quantPopup.viewport(quantInstrumentChart?.replaySource?null:bits);
 quantInstrumentChart.updateStored(data);
 if(!quantInstrumentChart.bars.length){
  status.textContent='The chart could not verify these stored observations.';return;
 }
 bindQuantChartStyle(quantInstrumentChart,'equity-daily');
 status.textContent=data.exchange+' · '+data.symbol+' · '+data.bars.length+' stored daily observations · Not live';
}
function openQuantAnalysis(item,frame,periodWindow){
 if(!quantValidInstrument(item)||!['daily','weekly','monthly'].includes(frame))return;
 showQuantPage('quant-analysis');quantResearch.analyze(item,frame,periodWindow);
}
$('#quantChartOpen').onclick=openQuantChart;
$('#quantChartStrategyRefresh').onclick=()=>loadQuantChartStrategies();
$('#quantChartIndex').onchange=()=>{
 const picker=$('#quantChartIndex'),symbol=picker.value;
 if(!quantSession.account()||gbQuantPage!=='mchart'||!Object.hasOwn(GB_HOME_INDEX_NAMES,symbol)){
  picker.value=quantSelectedInstrument?.exchange==='INDEX'?quantSelectedInstrument.symbol:'';return;
 }
 if(quantSelectedInstrument?.exchange==='INDEX'&&quantSelectedInstrument.symbol===symbol)return;
 selectQuantIndexInstrument(symbol);openQuantChart();
};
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
const quantAppearance=(()=>{
 const picker=$('#quantAccentPalette'),chartPicker=$('#quantChartTheme'),allowed=['default','emerald','cyan','amber'];
 let palette='default',chartTheme='dark';
 function apply(value){
  if(!allowed.includes(value))return;
  palette=value;picker.value=value;
  if(value==='default')delete document.documentElement.dataset.quantPalette;
  else document.documentElement.dataset.quantPalette=value;
 }
 picker.onchange=()=>{
  if(!quantSession.account()||gbQuantPage!=='settings'||!allowed.includes(picker.value)){picker.value=palette;return;}
  apply(picker.value);
 };
 function applyChartTheme(value){
  if(!['dark','light'].includes(value))return;
  const changed=chartTheme!==value;
  chartTheme=value;chartPicker.value=value;
  if(value==='light')document.documentElement.dataset.quantChartTheme='light';
  else delete document.documentElement.dataset.quantChartTheme;
  if(changed)document.dispatchEvent(new Event('gb-chart-theme-change'));
 }
 chartPicker.onchange=()=>{
  if(!quantSession.account()||gbQuantPage!=='settings'||!['dark','light'].includes(chartPicker.value)){chartPicker.value=chartTheme;return;}
  applyChartTheme(chartPicker.value);
 };
 return {reset(){apply('default');applyChartTheme('dark');}};
})();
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
 quantHistoricalStress.clear(true);
 quantRouteState.suspend();quantRetainedStress.show(null);
 quantNavigation.enable(false);$('#quantCopilot').hidden=true;$('#t-home').hidden=false;$('#quantSignOut').hidden=!logoutUnconfirmed;
 for(const tab of Object.keys(quantPages))if(tab!=='home')$('#t-'+tab).hidden=true;
 quantUnread.clear();quantWarm.stop();quantSession.suspend();quantBuilder.suspend();clearQuantChart();
 quantResearch.suspend();quantResearch.show(null);quantPaper.show(null);quantSafety.show(null);quantAccount.show(null);quantPortfolioAnalytics.show(null);quantMarket.show(null);quantData.show(null);quantAlerts.show(null);quantConfiguredAlerts.show(null);quantNoticePreferences.show(null);quantPopup.stop();
 $('#quantPopupEvidence').replaceChildren();$('#quantPopupEvidence').hidden=true;
}
function clearStoredAccount(){
 quantRouteState.reset();quantNavigation.resetHistory();quantNavigation.resetWorkMode();quantAppearance.reset();quantPopup.stop(true);quantSession.enable(null);quantResearch.enable(null);quantBuilder.bind(null);quantLibrary.bind(null);quantPaper.bind(null);quantSafety.bind(null);quantAccount.bind(null);quantPortfolio.bind(null);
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
 if(snapshot.uid!==quantSession.account()){quantNavigation.resetHistory();quantNavigation.resetWorkMode();quantAppearance.reset();clearQuantInstrument();gbQuantPage='home';}
 quantIndexSnapshot=snapshot.rows;
 quantSession.enable(snapshot.uid,snapshot.role);quantRouteState.bind(snapshot.uid,snapshot.role);quantUnread.bind(snapshot.uid);quantResearch.enable(snapshot.uid);quantBuilder.bind(snapshot);quantLibrary.bind(snapshot.uid);quantPaper.bind(snapshot.uid);quantSafety.bind(snapshot.uid);quantAccount.bind(snapshot);quantPortfolio.bind(snapshot.uid);$('#quantCopilot').hidden=false;quantPopup.bind(snapshot.uid);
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


@lru_cache(maxsize=2)
def quant_lab_preview_document(long_backtest_test=False):
    """Assemble enabled native destinations against the canonical account and store."""
    if type(long_backtest_test) is not bool:raise ValueError("invalid long Backtest browser test flag")
    template=(_ROOT/"index.html").read_text(encoding="utf-8")
    if template.count("@@CSS@@")!=1 or template.count("@@JS@@")!=1:
        raise RuntimeError("Original Quant Lab shell markers changed")
    assets="".join(
        f":root{{--img-{p.stem}:url(data:image/webp;base64,{base64.b64encode(p.read_bytes()).decode()})}}\n"
        for p in sorted((_ROOT/"assets").glob("*.webp"))
    )
    css=assets+"\n".join(p.read_text(encoding="utf-8") for p in sorted((_ROOT/"css").glob("*.css")))
    js="\n".join((_ROOT/"js"/name).read_text(encoding="utf-8") for name in _HOME_LIBRARIES)
    js+="\n"+historical_stress_view.JS
    # Only integrated destinations are visible in the private preview.
    page_registry = {page: [key, label, icon] for _, pages in _QUANT_NAV_GROUPS
                     for page, key, label, icon in pages}
    if long_backtest_test:js+="\nconst GB_LONG_BACKTEST_UI_ENABLED=true;"
    js+="\n"+CHART_JS+RESEARCH_CLOSE_CHART_JS+builder_javascript(managed=True)+"\n"+HOME_JS
    # Context-only destination, intentionally excluded from the primary menu.
    page_registry["stock"] = ["Instrument", "Instrument Home", "stock"]
    js+="\nconst quantPages=Object.freeze("+json.dumps(page_registry)+");\n"+MULTICASE_COORDINATION_JS+RETAINED_STRESS_JS+SCAN_BRIDGE_JS
    if "</script" in js.lower():
        raise RuntimeError("Unexpected script element terminator in native assets")
    css+="\n#bellbtn,#fsbtn,#avatar,.bar{display:none!important}"
    css+=RESEARCH_CSS+CHART_CSS+BUILDER_CSS+AI_CSS+ADVANCED_RESEARCH_CSS+"""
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
#quantNoticeBell[hidden]{display:none!important}
#quantNoticeBell{display:inline-flex;align-items:center;justify-content:center;min-height:44px;min-width:44px;gap:2px;flex:none;padding:4px;order:8}
#quantNoticeBell svg{width:19px;height:19px}
.quant-unread-badge{font-size:10px;font-variant-numeric:tabular-nums;border:1px solid var(--qt-border,#254336);border-radius:12px;min-width:18px;padding:2px 3px;text-align:center}
#quantNoticeBell:focus-visible{outline:2px solid var(--qt-focus,#3fe49d);outline-offset:-2px}
.quant-unread-badge[data-state=unknown]{color:#a5bcb0}
#quantWorkMode[hidden]{display:none!important}
#quantWorkMode{font-size:12px;padding-inline:8px;min-height:42px;white-space:nowrap}
#quantWorkMode[aria-pressed=true]{border-color:var(--qt-focus);color:var(--qt-focus)}
body.quant-work-mode #bnav{display:none!important}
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
 header.top #quantWorkMode,header.top #quantSignOut{order:8}
 body.quant-signed-in #side{display:block;top:calc(var(--gb-header-height,108px) + 12px);width:224px}
 body.quant-signed-in #side #quantNav .ngrp{display:block}
 body.quant-signed-in #side #quantNav .ni{justify-content:flex-start;padding:8px 12px}
 body.quant-signed-in #side #quantNav .ni span{display:grid}
 body.quant-signed-in main{margin-left:252px}
 body:not(.quant-signed-in) main{max-width:760px;margin-inline:auto}
 body.quant-signed-in.quant-work-mode main{margin-inline:auto;max-width:none}
 body.quant-signed-in.quant-work-mode #menubtn:not([hidden]){display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px}
 body.quant-signed-in.quant-work-mode .quant-builder-runbar{left:22px}
}
@media(max-width:899px){
 body.quant-signed-in.quant-work-mode main{padding-bottom:74px}
 body.quant-signed-in.quant-work-mode .quant-builder-runbar{bottom:calc(8px + env(safe-area-inset-bottom))}
 body.quant-signed-in.quant-work-mode #quantCopilot #gbLauncher{bottom:calc(12px + env(safe-area-inset-bottom))}
 body.quant-signed-in.quant-work-mode #quantCopilot #gbPopupAlert{bottom:calc(62px + env(safe-area-inset-bottom))}
 body.quant-signed-in.quant-work-mode #quantCopilot #gbPanel{bottom:calc(12px + env(safe-area-inset-bottom));max-height:calc(100dvh - 26px - env(safe-area-inset-bottom))}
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
#quantSafetyForm{display:grid;gap:8px;margin-top:8px}
#quantSafetyFields{min-inline-size:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,12rem),1fr));gap:8px}
#quantSafetyForm label{display:grid;gap:4px;min-width:0}
#quantSafetyForm :is(input,select){width:100%;min-width:0;min-height:42px}
#quantSafetyFields :is(legend,p,button){grid-column:1/-1}
#quantSafetyStatus{overflow-wrap:anywhere}
.quant-chart-heading{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.quant-chart-heading h2{margin:0}.quant-chart-heading label{display:flex;align-items:center;gap:6px;font-size:.85rem}
#quantChartIndex{min-height:42px;max-width:100%;font:inherit}
.quant-chart-archive-controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.quant-chart-timeframe{display:inline-flex;align-items:center;gap:4px;font-size:.8rem}
.quant-chart-layout{display:grid;grid-template-columns:minmax(0,1fr);gap:10px;align-items:start}
#quantChartStrategies{min-width:0;padding:.65rem;overflow-wrap:anywhere}
#quantChartStrategies header{display:flex;gap:8px;align-items:center;justify-content:space-between;flex-wrap:wrap}
#quantChartStrategies h3{margin:0}#quantChartStrategies p{font-size:.8rem}
.quant-chart-strategy{display:grid;gap:6px;padding:8px;margin:6px 0;min-width:0}
.quant-chart-strategy small{font-size:.78rem;color:var(--mut)}
.quant-chart-strategy button{min-height:38px;max-width:100%;white-space:normal}
@media(min-width:1240px){.quant-chart-layout{grid-template-columns:minmax(0,1fr) minmax(12rem,15rem)}}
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
        'aria-label="Search Stock Universe" placeholder="Search symbol or company (/)"',1)
    template=template.replace('id="gsr" hidden','id="gsr" class="quant-suggest" hidden',1)
    auth=DESK_AUTH_HTML.replace('<section id="auth"', '<section id="auth" class="card" hidden', 1)
    auth=auth.replace('<h2 id="deskSignInTitle">Sign in</h2>',
        '<h2 id="deskSignInTitle">Sign in</h2><p id="quantAuthNotice" role="status"></p>',1)
    session_control=('<button class="btn" id="quantWorkMode" type="button" aria-pressed="false" '
                     'title="Work Mode: collapse navigation bars, keep full Menu and quick links" hidden>Work Mode</button>'
                     '<button id="quantNoticeBell" type="button" class="ibtn" aria-label="Alerts · unread count unavailable" hidden>'
                     '<span id="quantUnreadBadge" class="quant-unread-badge" aria-hidden="true">?</span></button>'
                     '<button class="btn" id="quantSignOut" type="button" hidden>Sign out</button>')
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
        '<h2 id="quantInstrumentTitle" tabindex="-1"></h2><p id="quantInstrumentStatus" role="status"></p></header>'
        '<div id="quantInstrumentData"></div>'
        '<div class="quant-instrument-actions"><button class="btn" id="quantChartOpen" type="button" disabled>Open chart</button>'
        '<button class="btn" id="quantFundOpen" type="button" disabled>Fundamentals</button></div>'
        '<section class="card quant-instrument-research" aria-label="Instrument AI analysis"><h3>Instrument AI Analysis</h3>'
        '<button class="btn" id="quantSwingOpen" type="button" disabled>Swing evidence</button>'
        '<button class="btn" id="quantLongOpen" type="button" disabled>Long-term evidence</button></section></section>'),1)
    template=template.replace('<section id="t-mchart" hidden></section>',chart.replace(
        '</section>','<div class="quant-chart-heading"><h2>Advanced Charts</h2>'
        '<label for="quantChartIndex">Index <select id="quantChartIndex">'
        '<option value="" disabled>Select index</option><option value="BN">Bank Nifty</option>'
        '<option value="N50">Nifty 50</option><option value="FIN">Fin Nifty</option>'
        '<option value="SEN">Sensex</option></select></label></div>'
        '<p id="quantChartStatus" role="status"></p><div class="quant-chart-layout"><div id="quantChartPlot"></div>'
        '<aside class="card" id="quantChartStrategies" aria-label="Matching saved strategies">'
        '<header><h3>Saved strategies</h3><button class="btn" type="button" id="quantChartStrategyRefresh">Refresh</button></header>'
        '<p>Matching saved revisions only. Not live signals or orders.</p><p id="quantChartStrategyStatus" role="status"></p>'
        '<div id="quantChartStrategyItems"></div></aside></div><div id="quantAdvancedResearchCard">'+ADVANCED_RESEARCH_HTML+'</div></section>'),1)
    # Independent current and stored-history diagnostics, not tied to a new chart lease.
    replay_marker='<div id="quantChartStrategyItems"></div></aside></div>'
    template=template.replace(replay_marker,replay_marker+historical_stress_view.html('quantHistoricalStress'),1)
    retained_marker='<p id="quantChartStatus" role="status"></p>'
    template=template.replace(retained_marker,RETAINED_STRESS_HTML+retained_marker,1)
    marker='<section id="t-stock" aria-label="Instrument Home" hidden>'
    template=template.replace(marker,
        '<section id="t-quant-labs" aria-label="Research Workspace" hidden><h2>Research Workspace</h2>'
        '<p>Uses stored inputs. Broker-backed history and depth are not connected in this test.</p>'+
        WORKSPACE_HTML+'<section class="card" aria-label="GB AI Workspace Copilot"><h3>GB AI · Workspace Copilot</h3>'+WORKSPACE_COPILOT_HTML+'</section></section>'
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
    for key,section in (("profile",PROFILE_HTML),("settings",SETTINGS_HTML)):
        slot=f'<section id="t-{key}" hidden></section>'
        if template.count(slot)!=1:
            raise RuntimeError("Original account section marker changed")
        template=template.replace(slot,section,1)
    market='<section id="t-intel" hidden></section>'
    if template.count(market)!=1:
        raise RuntimeError("Original Market Intelligence slot changed")
    template=template.replace(market,'<section id="t-intel" aria-label="Market Intelligence" hidden>'
        '<h2>Market Intelligence</h2><p>Recorded GB AI rule evidence only. Index observations and equity breadth are on Dashboard. Refresh rereads saved evidence; it does not create signals.</p>'
        '<button class="btn" id="quantMarketRefresh" type="button">Refresh saved analysis</button>'
        '<p id="quantMarketStatus" role="status"></p><div id="quantMarketOutput"></div>'
        '<section class="card"><h3>Evidence limits</h3>'
        '<p>No current live index signals, calibrated confidence, or automatic trading recommendation is established by this journal.</p></section></section>',1)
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
        '<h2>Alerts</h2><p>Private notifications from recorded runs and system observations. This is not an emergency push channel.</p>' + CONFIGURED_ALERT_HTML +
        '<button class="btn" id="quantNoticeRefresh" type="button">Refresh notifications</button>'
        '<p id="quantNoticeStatus" role="status"></p><div id="quantNoticeRows"></div>'
        '<button class="btn" id="quantNoticeOlder" type="button" hidden>Load older notifications</button>'
        '<details class="card" id="quantNoticePrefs"><summary>Notification preferences and announcements</summary>'
        '<p>Critical notices always delivered. Change noncritical categories and quiet hours only.</p>'
        '<button type="button" id="quantNoticePrefsRefresh">Refresh preferences</button><div id="quantNoticeCategories"></div>'
        '<label>Quiet from (IST)<input id="quantQuietStart" type="time"></label><label>Quiet to (IST)<input id="quantQuietEnd" type="time"></label>'
        '<button type="button" id="quantQuietSave">Save quiet hours</button><button type="button" id="quantQuietClear">Clear quiet hours</button>'
        '<p id="quantNoticePrefStatus" role="status"></p><h3>Announcements</h3><div id="quantAnnouncements"></div>'
        '<form id="quantAnnounceForm" hidden><label>Announcement message<input name="message" maxlength="500" required></label>'
        '<label>Level<select name="severity"><option value="info">Info</option><option value="warning">Warning</option></select></label>'
        '<label>Expires (hours, blank = none)<input name="hours" type="number" min="1" max="720"></label><button type="submit">Publish announcement</button></form></details></section>',1)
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
        + '<div class="quant-builder-runbar"><button type="button" class="btn p" id="quantBuilderBacktest">▶ Backtest</button>'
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
    policy=("default-src 'none'; script-src "+_hash(script_body)+"; style-src 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self' blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return template,policy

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
from .blueprint_shell_ui import STYLE as BLUEPRINT_SHELL_CSS, SCRIPT as BLUEPRINT_SHELL_JS
from .blueprint_market_ui import STYLE as BLUEPRINT_MARKET_CSS, SCRIPT as BLUEPRINT_MARKET_JS
from .blueprint_research_ui import CHART_TERMINAL_HTML, STYLE as BLUEPRINT_RESEARCH_CSS
from .blueprint_capital_ui import STYLE as BLUEPRINT_CAPITAL_CSS, SCRIPT as BLUEPRINT_CAPITAL_JS
from .blueprint_strategy_ui import STYLE as BLUEPRINT_STRATEGY_CSS, SCRIPT as BLUEPRINT_STRATEGY_JS, decorate_managed_builder
from .client import NOTICE_LINE_JS, PORTFOLIO_JS, STRATEGY_LIBRARY_JS
from .quant_broker_portfolio import HTML as BROKER_PORTFOLIO_HTML, SCRIPT as BROKER_PORTFOLIO_JS, STYLE as BROKER_PORTFOLIO_CSS
from .quant_broker_analytics import SCRIPT as BROKER_ANALYTICS_JS, STYLE as BROKER_ANALYTICS_CSS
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
const GB_VIEW_DEVICE_KEY=(()=>{
 const storageKey='gb-quant-device-view-key';
 try{
  const old=localStorage.getItem(storageKey);
  if(old&&/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(old))return old;
  const key=crypto.randomUUID();
  localStorage.setItem(storageKey,key);
  return key;
 }catch(_){return null;}
})();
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
 return {uid:user.uid,username:user.username,role:user.role,rows,watch,viewState:result.view_state??null};
}
function quantDashboardTrace(spot){
 const prices=quantSpotRows(spot), traces=new Map();
 for(const row of spot){
  const latest=prices.get(row.instrument), bars=row.recent_observations;
  if(!Array.isArray(bars)||bars.length>24||(!latest&&bars.length)||
     (latest&&(bars.at(-1)?.at!==latest.at||bars.at(-1)?.close!==latest.close))||
     bars.some((p,i)=>!validQuantObservation(p)||(i>0&&bars[i-1].at>=p.at)))
   throw Error('Inconsistent stored index series');
  const run=[];
  if(latest){
   let next=Date.parse(latest.at)+60000;
   for(let i=bars.length-1;i>=0;i--){
    const p=bars[i],at=Date.parse(p.at);
    if(p.at.slice(0,10)!==latest.at.slice(0,10)||next-at!==60000)break;
    run.unshift(p);next=at;
   }
  }
  traces.set(row.instrument,run);
 }
 return traces;
}
function quantDashboardPlot(bars){
 const ns='http://www.w3.org/2000/svg';
 function svg(tag,attrs={},label){
  const el=document.createElementNS(ns,tag);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));
  if(label!==undefined)el.textContent=label;
  return el;
 }
 const w=660,x=13,x2=565,y=14,y2=187;
 const values=bars.map(p=>Number(p.close)), lo=Math.min(...values),hi=Math.max(...values);
 const pad=Math.max((hi-lo)*.12,hi*.00003,.01), lower=lo-pad,upper=hi+pad;
 const dy=v=>y2-(v-lower)/(upper-lower)*(y2-y);
 const dx=i=>x+i/(values.length-1)*(x2-x);
 const trend=values.at(-1)>=values[0]?'up':'down';
 const chart=svg('svg',{viewBox:'0 0 '+w+' 217',role:'img','aria-label':'Stored index close chart','class':'qd-plot '+trend});
 for(let j=0;j<=4;j++){
  const level=lower+(upper-lower)*j/4, at=dy(level);
  chart.append(svg('line',{x1:x,x2,y1:at,y2:at,class:'qd-gridline'}),
   svg('text',{x:577,y:at+4,class:'qd-axis'},level.toLocaleString('en-IN',{maximumFractionDigits:2})));
 }
 for(const f of [0,.25,.5,.75,1]){
  const px=x+(x2-x)*f;
  chart.append(svg('line',{x1:px,x2:px,y1:y,y2:y2,class:'qd-gridline'}));
 }
 const points=values.map((v,i)=>dx(i)+','+dy(v)).join(' ');
 chart.append(svg('polygon',{points:x+','+y2+' '+points+' '+x2+','+y2,class:'qd-area'}),
  svg('polyline',{points,class:'qd-line','vector-effect':'non-scaling-stroke'}),
  svg('circle',{cx:x2,cy:dy(values.at(-1)),r:4,class:'qd-tip'}),
  svg('text',{x,y:208,class:'qd-axis'},bars[0].at.slice(11,16)),
  svg('text',{x:x2,y:208,'text-anchor':'end',class:'qd-axis'},bars.at(-1).at.slice(11,16)+' IST'));
 return chart;
}
function quantDashboardBreadth(b){
 if(b?.state!=='observed_sample')return [h('p',{class:'qd-muted'},'Matched archived closes are not available.')];
 const keys=['matched','advancing','declining','unchanged'];
 if(!keys.every(k=>Number.isInteger(b[k])&&b[k]>=0&&b[k]<=5000)||!b.matched||
    b.advancing+b.declining+b.unchanged!==b.matched||
    !/^\d{4}-\d{2}-\d{2}$/.test(b.day??''))throw Error('Inconsistent market breadth');
 function movers(title,list,tone){
  if(!Array.isArray(list)||list.length>8||list.some(x=>
   !/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(x?.symbol??'')||!/^[-]?\d+\.\d{4}$/.test(x.change_pct??'')))
   throw Error('Inconsistent archive movers');
  return h('div',{class:'qd-movers'},h('h4',{},title),
   ...(list.length?list.slice(0,5).map(x=>h('div',{class:'qd-row'},
    quantInstrumentLink({exchange:'NSE',symbol:x.symbol}),
    h('b',{class:tone},(Number(x.change_pct)>0?'+':'')+Number(x.change_pct).toFixed(2)+'%'))):
    [h('p',{class:'qd-muted'},'No matched symbols')]));
 }
 return [h('div',{class:'qd-breadth'},h('span',{class:'qd-up'},b.advancing+' Adv'),
   h('span',{class:'qd-down'},b.declining+' Dec'),h('span',{},b.unchanged+' Flat')),
  h('meter',{min:0,max:b.matched,value:b.advancing,'aria-label':'Advancing share of matched shares'}),
  h('p',{class:'qd-muted'},b.matched+' matched NSE stocks · '+b.day+' close'),
  h('div',{class:'qd-movers-grid'},movers('Advancers',b.leaders,'qd-up'),movers('Decliners',b.laggards,'qd-down'))];
}
let gbDashboard=null;
function resetQuantDashboard(){
 gbDashboard?.request?.abort();gbDashboard?.watchRequest?.abort();gbDashboard=null;
}
function quantHomeWatch(watch){
 return h('section',{class:'qd-panel qd-watch'},
  h('div',{class:'qd-panel-head'},h('h3',{},'ওয়াচলিস্ট'),h('small',{},'PERSONAL')),
  ...(watch.state==='unavailable'?[h('p',{class:'qd-muted'},'ওয়াচলিস্ট পড়া যায়নি')]:
   watch.items.length?watch.items.map(i=>h('div',{class:'qd-row'},quantInstrumentLink(i),h('small',{},i.exchange))):
   [h('p',{class:'qd-muted'},'ওয়াচলিস্ট খালি')]));
}
async function refreshQuantHomeWatch(){
 const view=gbDashboard;
 if(!view||!quantHomeDirty||view.watchRequest||quantSession.account()!==view.snapshot.uid)return;
 const controller=new AbortController();view.watchRequest=controller;quantHomeDirty=false;
 const active=()=>view===gbDashboard&&view.watchRequest===controller&&quantSession.account()===view.snapshot.uid;
 try{
  const res=await quantSession.request('/api/workspace/watchlist',undefined,controller.signal);
  if(!active())return;
  if(!Array.isArray(res?.items)||res.items.length>100)throw Error('Unexpected watchlist');
  const items=res.items.slice(0,8);
  if(!items.every(item=>quantValidInstrument(item)&&item.exchange!=='INDEX'))throw Error('Invalid watchlist item');
  const watch={state:'available',items};
  view.snapshot.watch=watch;
  const node=quantHomeWatch(watch);
  view.watch.replaceWith(node);view.watch=node;
 }catch(_){
  if(active())quantHomeDirty=true;
 }finally{if(active())view.watchRequest=null;}
}
function renderQuantHome(root,snapshot){
 resetQuantDashboard();
 const quotes=h('div',{class:'qd-quotes','aria-label':'Index watch'});
 for(const [id,name] of Object.entries(GB_HOME_INDEX_NAMES)){
  const item=snapshot.rows.get(id);
  quotes.append(h('article',{class:'qd-quote','data-instrument':id},
   quantInstrumentLink({exchange:'INDEX',symbol:id},name),
   h('b',{},item?'₹'+Number(item.close).toLocaleString('en-IN',{maximumFractionDigits:2}):'—'),
   h('small',{},item?item.at.slice(5,16).replace('T',' ')+' IST':'Stored price unavailable')));
 }
 const body=h('div',{class:'qd-chart-body'}),coverage=h('p',{class:'qd-muted qd-cutoff',role:'status'},'Reading stored market series…');
 const breadth=h('div',{class:'qd-breadth-body',role:'status'},h('p',{class:'qd-muted'},'Reading archived breadth…'));
 const selected=h('select',{'aria-label':'Chart index'},
  ...Object.entries(GB_HOME_INDEX_NAMES).map(([id,name])=>h('option',{value:id},name)));
 const open=h('button',{type:'button',class:'qd-action',on:{click:()=>{
  if(quantSession.account()!==snapshot.uid)return;
  openQuantAnalysis({exchange:'INDEX',symbol:selected.value},'daily');
 }}},'Index analysis');
 const watch=quantHomeWatch(snapshot.watch);
 const chart=h('section',{class:'qd-panel qd-main'},h('div',{class:'qd-panel-head'},
   h('div',{},h('small',{class:'qd-kicker'},'MARKET CHART'),h('h3',{},'Index movement')),
   h('div',{class:'qd-chart-tools'},selected,open)),body,coverage);
 const market=h('section',{class:'qd-panel qd-market'},h('div',{class:'qd-panel-head'},
   h('h3',{},'Market breadth'),h('small',{},'ARCHIVE')),breadth);
 const dash=h('div',{class:'qd-terminal'},h('div',{class:'qd-heading'},
   h('div',{},h('small',{class:'qd-kicker'},'GREEN BULL · MARKET TERMINAL'),h('h2',{},'Market Overview')),
   h('span',{class:'qd-source'},'Archive · not live')),
   quotes,h('div',{class:'qd-layout'},chart,h('aside',{class:'qd-rail'},watch,market)));
 root.replaceChildren(dash);
 const view={snapshot,coverage,selected,body,breadth,watch,traces:null,request:null,watchRequest:null,loaded:false,selectedByUser:false};
 gbDashboard=view;
 selected.onchange=()=>{view.selectedByUser=true;updateQuantDashboardPlot(view);};
}
function updateQuantDashboardPlot(view){
 const bars=view.traces?.get(view.selected.value);
 view.body.replaceChildren(bars?.length>1?(quantArchiveCandles(bars)||quantDashboardPlot(bars)):
  h('p',{class:'qd-chart-empty'},view.traces?'Not enough consecutive stored observations to draw this chart.':'Checking stored prices…'));
 view.coverage.textContent=bars?.length>1
  ?bars.at(-1).at.slice(0,10)+' · '+bars.length+' consecutive one-minute closes · Upstox archive'
  :view.traces?'No live or estimated values are shown.':'Reading stored market series…';
}
async function loadQuantDashboard(){
 const view=gbDashboard;
 if(!view||view.loaded||view.request||quantSession.account()!==view.snapshot.uid)return;
 const request=new AbortController();view.request=request;
 const active=()=>view===gbDashboard&&view.request===request&&quantSession.account()===view.snapshot.uid;
 updateQuantDashboardPlot(view);
 try{
  const r=await quantSession.request('/api/workspace/quant-lab/market-intelligence',undefined,request.signal);
  if(!active())return;
  if(r.live!==false||r.execution_eligible!==false||r.snapshot_atomic!==false)
   throw Error('Unexpected archive response');
  view.traces=quantDashboardTrace(r.spot);
  if(!view.selectedByUser&&(view.traces.get(view.selected.value)?.length??0)<2){
   const fallback=Object.keys(GB_HOME_INDEX_NAMES).find(key=>view.traces.get(key)?.length>1);
   if(fallback)view.selected.value=fallback;
  }
  updateQuantDashboardPlot(view);
  try{view.breadth.replaceChildren(...quantDashboardBreadth(r.breadth));}
  catch(_){view.breadth.replaceChildren(h('p',{class:'qd-muted'},'Market breadth evidence unavailable.'));}
  view.loaded=true;
 }catch(_){if(active()){
  view.traces=new Map();updateQuantDashboardPlot(view);
  view.coverage.textContent='Archived chart data unavailable.';
  view.breadth.replaceChildren(h('p',{class:'qd-muted'},'Market breadth unavailable.'));
 }}finally{if(active())view.request=null;}
}
let gbHomeGeneration=0,quantHomeDirty=false;
async function bootQuantHome(expected=null){
 const root=$('#t-home'), price=$('#tick'), status=$('#dinfo');
 if(!root)return;
 const generation=++gbHomeGeneration;
 // Never render the previous account's page while a session is being checked.
 root.replaceChildren(ptitle('Dashboard','VPS-এর ডেটা যাচাই চলছে…'));
 if(price)price.replaceChildren();
 if(status)status.textContent='Checking session…';
 try{
  const response=await fetch('/api/workspace/quant-lab/startup',
   {method:'GET',credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',
    headers:GB_VIEW_DEVICE_KEY?{'X-GB-View-Key':GB_VIEW_DEVICE_KEY}:{}});
  if(generation!==gbHomeGeneration)return;
  if(response.status===401){clearQuantSession();return;}
  if(!response.ok)throw new Error('Stored dashboard unavailable');
  const snapshot=quantHomeSnapshot(await response.json());
  if(generation!==gbHomeGeneration)return;
  if(expected!==null&&snapshot.uid!==expected){clearQuantSession('অ্যাকাউন্ট বদলেছে। আবার সাইন ইন করো।');return;}
  quantIndexSnapshot=snapshot.rows;renderQuantHome(root,snapshot);quantHomeDirty=false;
  if(price){
   price.replaceChildren(...Object.entries(GB_HOME_INDEX_NAMES).map(([id,name])=>{
    const row=snapshot.rows.get(id);
    return h('div',{class:'quant-ticker-item'},quantInstrumentLink({exchange:'INDEX',symbol:id},name),
     h('b',{},row?Number(row.close).toLocaleString('en-IN',{maximumFractionDigits:2}):'—'));
   }));
   price.setAttribute('aria-label','Stored index prices, not live quotes');
  }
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
    ("GB MARKET", (
        ("home", "Home", "Market Overview", "home"),
        ("scan", "Scan", "Market Screener", "scan"),
        ("mchart", "Chart", "Chart Terminal", "chart"),
        ("intel", "Market", "Market Dynamics", "globe"),
        ("fund", "Fundamentals", "Fundamentals", "fund"),
    )),
    ("GB WORKSPACE", (
        ("quant-labs", "Labs", "Research Workspace", "flask"),
        ("quant-analysis", "Analysis", "Instrument AI Analysis", "analytics"),
    )),
    ("GB QUANT", (
        ("quant-builder", "Builder", "Strategy Studio", "build"),
        ("res", "Results", "Backtest Analytics", "flask"),
        ("pre", "Library", "Strategy Vault", "library"),
    )),
    ("GB EXECUTION", (("paper", "Paper", "Execution Terminal", "paper"),)),
    ("GB CAPITAL", (
        ("pf", "Portfolio", "Portfolio", "wallet"),
        ("pfa", "PortfolioAnalytics", "Portfolio Analytics", "analytics"),
    )),
    ("PERSONAL", (
        ("alerts", "Alerts", "Alerts", "bell"),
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
<h2>Execution Terminal</h2>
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
<h3 id="quantRunEvidenceTitle" hidden></h3>
<p id="quantRunEvidenceStatus" role="status"></p><div id="quantRunChart"></div><div id="quantRunSignals"></div><div id="quantRunMarks"></div>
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
 let listRead=null,checkpointRead=null,selectedLiveRun=null;
 let prepared=null,warmup=false,capacity=null,reviewed=null,preparing=null,mutation=null,paperMessage=null;
 const uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const hash=/^[a-f0-9]{64}$/;
 function clearEvidence(){
  selection++;checkpointRead?.controller.abort();checkpointRead=null;
  chart?.dispose();chart=null;$('quantRunEvidence').hidden=true;
  $('quantRunEvidenceTitle').hidden=true;
  for(const key of ['quantRunEvidenceTitle','quantRunEvidenceStatus','quantRunChart','quantRunSignals','quantRunMarks'])$(key).replaceChildren();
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
  generation++;reviewRevision++;listRead?.abort();listRead=null;
  clearEvidence();templates=[];warmup=false;capacity=null;discardPreparation();
  list.replaceChildren();detail.replaceChildren();
  pick.replaceChildren(new Option('Select a saved strategy',''));review.disabled=true;status.replaceChildren();
  $('quantRunRefresh').disabled=false;
 }
 const ist=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short',
        hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
 const stamp=t=>Number.isSafeInteger(t)&&Number.isFinite(new Date(t).valueOf())?ist.format(t)+' IST':null;
 function validSignals(s){
  return s?.state==='observed'&&s.source==='builder_closed_bar_review'&&s.execution_eligible===false&&
   Array.isArray(s.events)&&s.events.length<=128&&s.events.every(e=>e?.kind==='entry_rule'&&
    Number.isInteger(e.case_index)&&e.case_index>=0&&e.case_index<32&&Number.isInteger(e.interval_seconds)&&
    e.interval_seconds>=60&&e.interval_seconds<=22500&&e.interval_seconds%60===0&&
    stamp(e.time_ms)&&stamp(e.bar_close_ms)&&e.bar_close_ms-e.time_ms===e.interval_seconds*1000);
 }
 function presentSignals(receipt,review){
  const host=$('quantRunSignals');host.replaceChildren(node('h3','Recorded Builder signals'));
  const events=validSignals(receipt)?receipt.events:null;
  if(events?.length){
   const rows=node('ul','');for(const e of events)rows.append(node('li',
    'Case '+(e.case_index+1)+' · Entry rule · '+e.interval_seconds/60+'m bar closed '+stamp(e.bar_close_ms)));
   host.append(rows,node('p','Closed-bar rule observations, not broker fills.'));
  }else host.append(node('p',events?'No recorded rule hits in this checkpoint.':'No verified Builder signal records for this run.'));
  if(review?.source==='server_readonly_review'&&review.execution_eligible===false&&review.live_orders_enabled===false){
   const when=stamp(Date.parse(review.reviewed_at));
   if(review.state==='last_review_recorded'&&when&&/^[a-z_]{1,100}$/.test(review.decision_state??''))
    host.append(node('p','Last server review: '+review.decision_state.replaceAll('_',' ')+' · '+when));
   else if(review.state==='evidence_changed')
    host.append(node('p','Broker evidence changed since the last server review.'));
  }
 }
 function showLiveChart(snapshot,r){
  const id=snapshot.instrument,spot=r.chart_spot;
  if(snapshot.run_id!==r.run_id||snapshot.execution_mode!=='live'||snapshot.run_checkpoint!==true||
     snapshot.execution_eligible!==false||snapshot.live_orders_enabled!==false||snapshot.data_account_id!==r.data_account_id||
     snapshot.execution_account_id!==r.execution_account_id||snapshot.mode!=='strategy_run_observation'||
     snapshot.state!=='receiving'||snapshot.interval_seconds!==60||!Array.isArray(id)||id.length!==3||
     id.some(x=>typeof x!=='string'||!x)||spot&&[spot.exchange,spot.segment,spot.exchange_token].some((v,i)=>v!==id[i])||
     !Array.isArray(snapshot.chart?.closed)||!snapshot.chart.closed.length||snapshot.chart.closed.length>2000)return false;
  const bars=snapshot.chart.closed;
  if(!deskDecodeBars(bars,60000)?.length)return false;
  const host=$('quantRunChart');host.replaceChildren(node('p','Observed 1m candle snapshot · last closed bar ended '+
   (stamp(bars.at(-1).start_ms+60000)??'at an unavailable time')+' · not a continuous live quote'));
  const mount=node('div','');host.append(mount);chart=new DeskCandleChart(mount,{liveRunTimeframes:true});
  chart.update({instrument:[r.instrument,'Observed snapshot'],interval_seconds:60,run_checkpoint:true,run_id:r.run_id,
   execution_mode:'live',data_account_id:r.data_account_id,execution_account_id:r.execution_account_id,
   marker_source:r.marker_source,markers:r.markers,builder_signals:snapshot.builder_signals,
   chart:{closed:bars,current:null,generation:snapshot.chart.generation}});
  return true;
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
  if(checkpointRead?.runId===item.run_id)return;
  clearEvidence();const rev=selection, gen=generation,out=$('quantRunEvidenceStatus');
  if(item.execution_mode==='live'){
   selectedLiveRun=item.run_id;
   const title=$('quantRunEvidenceTitle');title.hidden=false;
   title.textContent=(item.name||item.instrument)+' · '+item.instrument;
  }
  const controller=new AbortController();checkpointRead={controller,runId:item.run_id};
  $('quantRunEvidence').hidden=false;out.textContent='Reading the stored run checkpoint…';
  try{
   const r=await request('/api/workspace/trading/chart',{run_id:item.run_id},controller.signal);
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
    out.textContent='Recorded Live checkpoint '+r.version+' · '+r.checkpoint_status+
     ' · Broker evidence: '+e.state+' · not current process health';
    $('quantRunChart').textContent='No observed candle snapshot is available for this run.';
    presentSignals(r.builder_signals,r.server_review);
    presentMarks(r);
    if(r.checkpoint_status==='running'&&item.status==='running'){
     try{
      const snapshot=await request('/api/workspace/trading/stream/read',{run_id:r.run_id},controller.signal);
      if(rev!==selection||gen!==generation||controller.signal.aborted)return;
      const shown=showLiveChart(snapshot,r);
      if(shown&&validSignals(snapshot.builder_signals))presentSignals(snapshot.builder_signals,r.server_review);
     }catch{
      // Do not erase stored run evidence when its existing chart cache cannot be read.
     }
    }
    return;
   }
   presentMarks(r);
  }catch(e){if(rev===selection&&gen===generation&&!controller.signal.aborted)out.textContent='Stored run unavailable: '+e.message;}
  finally{if(checkpointRead?.controller===controller)checkpointRead=null;}
 }
 async function refresh(preselected=null,noticeRun=null){
  if(!account)return;
  clear();const gen=generation,kind=mode.value,controller=new AbortController();listRead=controller;
  $('quantRunRefresh').disabled=true;status.textContent='Reading saved records…';
  try{
   const [runs,saved]=await Promise.all([request('/api/workspace/trading/runs',undefined,controller.signal),request('/api/workspace/trading/templates',undefined,controller.signal)]);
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
   status.textContent=(rows.length?rows.length+' saved '+kind+' checkpoints':
    kind==='live'?'No saved Live runs with chart or signal evidence':'No saved '+kind+' checkpoints')+
    (runs.truncated?' · List limited':'')+' · Checkpoint state, not live quotes or process health';
   for(const item of rows){
    const block=node('article','');block.className='card';
    block.append(node('h3',item.name||item.instrument),node('p',item.instrument+' · '+item.status+
     ' · Checkpoint '+item.version+' · '+item.updated_at));
    if(item.recovery_candidate===true)block.append(node('p','Worker heartbeat expired. The saved checkpoint is retained.'));
    const open=node('button',kind==='live'?'View run chart and signals':'View stored checkpoint');
    open.type='button';open.className='btn';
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
   else if(kind==='live'){
    const running=rows.filter(item=>item.status==='running');
    const selected=rows.find(item=>item.run_id===selectedLiveRun)??(running.length===1?running[0]:null);
    if(selected)checkpoint(selected);
   }
  }catch(e){if(gen===generation&&!controller.signal.aborted){controller.abort();status.textContent='Stored runs unavailable: '+e.message;}}
  finally{if(listRead===controller){listRead=null;$('quantRunRefresh').disabled=false;}}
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
 return {bind(uid){if(uid!==account||!uid){account=uid;selectedLiveRun=null;mode.value='paper';mutation=null;paperMessage=null;clear();}},
  show(page){if(page==='paper')refresh();else clear();},
  fromLibrary(row){mode.value='paper';refresh(row);},
  fromAlert(row){mode.value=row.execution_mode;refresh(null,row.run_id);}};
})();
"""


PROFILE_HTML = """
<section id="t-profile" aria-labelledby="quantProfileHeading" hidden>
<header class="qp-heading"><div><p class="qp-eyebrow">PERSONAL / PROFILE</p>
<h2 id="quantProfileHeading">Broker Connections</h2></div>
<div class="qp-identity"><strong id="quantProfileName"></strong><span id="quantProfileRole"></span></div></header>
<section class="qp-panel" aria-label="Private broker account status">
<div class="qp-panel-head"><div><h3>Your accounts</h3><p id="quantBrokerStatus" role="status"></p></div>
<button class="btn qp-secondary" id="quantBrokerRefresh" type="button">Refresh status</button></div>
<div id="quantBrokerRows"></div>
<details id="quantBrokerEnroll" class="qp-connect" hidden>
<summary><span class="qp-plus" aria-hidden="true">+</span><span><strong>Connect a broker</strong>
<small>Verify an account you own. No orders are placed.</small></span><span class="qp-chevron" aria-hidden="true"></span></summary>
<form id="quantBrokerEnrollForm" autocomplete="off"><fieldset disabled>
<div id="quantEnrollBrokerStep" class="qp-setup">
<p class="qp-eyebrow">01 / CHOOSE BROKER</p>
<label>Broker <select name="provider"><option value="upstox">Upstox</option><option value="dhan">Dhan</option>
<option value="groww">Groww</option><option value="kotak">Kotak Neo</option></select></label>
<button class="btn p" id="quantEnrollContinue" type="button">Continue</button></div>
<div id="quantEnrollAuthStep" class="qp-setup" hidden>
<div id="quantKotakAuthHeading" hidden><p class="qp-eyebrow">02 / REGISTER AUTHENTICATOR</p><h4 tabindex="-1">Kotak Authenticator</h4></div>
<label id="quantEnrollTotp" hidden>Authenticator setup key<input type="password" name="totp_secret" maxlength="256" autocomplete="new-password" disabled aria-describedby="quantTotpHelp">
<small id="quantTotpHelp">Use the setup key, not the 6-digit code.</small></label>
<div id="quantKotakAuthenticator" class="qp-authenticator" hidden>
<small>Generate the code here, then enter it in Kotak to finish registration.</small>
<button id="quantTotpShow" class="btn qp-secondary" type="button" aria-expanded="false"
 aria-controls="quantTotpResult">Show registration code</button>
<div id="quantTotpResult" hidden><output id="quantTotpCode" aria-label="Registration code"></output>
<span id="quantTotpCountdown"></span></div>
<p id="quantTotpStatus" class="qp-status" role="status"></p></div>
<div class="qp-actions" id="quantKotakAuthNav" hidden><button class="btn qp-secondary" id="quantTotpBack" type="button">Back</button>
<button class="btn p" id="quantTotpContinue" type="button">Continue to connection</button></div></div>
<fieldset id="quantEnrollDetailsStep" class="qp-setup" hidden disabled>
<p id="quantEnrollDetailLabel" class="qp-eyebrow">02 / VERIFY IDENTITY</p><h4 id="quantEnrollBrokerName" tabindex="-1"></h4>
<div class="qp-fields">
<label>Client ID / UCC<input name="subject" maxlength="128" required autocomplete="off" autocapitalize="characters"></label>
<label id="quantEnrollMobile" hidden>Registered mobile<input type="tel" name="mobile" maxlength="32" autocomplete="off" disabled></label>
<label><span id="quantEnrollKeyLabel">Access token</span><input type="password" name="access_token" maxlength="4096" required autocomplete="new-password"></label>
<label id="quantEnrollPin" hidden>MPIN<input type="password" inputmode="numeric" name="mpin" maxlength="16" autocomplete="new-password" disabled></label>
</div><div class="qp-actions"><button class="btn qp-secondary" id="quantEnrollBack" type="button">Back</button>
<button class="btn p" type="submit">Verify &amp; connect</button></div>
</fieldset></fieldset></form>
<p id="quantBrokerEnrollStatus" class="qp-status" role="status"></p></details>
</section>
<details id="quantRoutePanel" class="qp-panel qp-routing" hidden>
<summary>Data &amp; execution preferences</summary><p>Saving preferences does not start a feed or place orders.</p>
<form id="quantRouteForm"><fieldset class="qp-setup" disabled><div class="qp-fields">
<label>Primary data account<select name="data_account_id" required></select></label>
<label>Backup data account<select name="backup_account_id"></select></label>
<label>Execution account<select name="execution_account_id" required></select></label></div>
<button class="btn p" type="submit">Save preferences</button></fieldset></form>
<p id="quantRouteStatus" class="qp-status" role="status"></p></details></section>
<div id="quantProfileResume" hidden role="status" aria-live="polite"><div>
<strong id="quantResumeSurface">Broker Connections</strong><p id="quantProfileResumeStatus">Checking your session…</p>
<button id="quantProfileResumeRetry" class="btn" type="button" hidden>Retry session check</button>
</div></div>
"""

SETTINGS_HTML = """
<section id="t-settings" aria-label="Settings" hidden>
<header class="qs-heading"><div><p class="qs-kicker">PERSONAL / CONTROL CENTRE</p><h2>Settings</h2></div>
<span id="quantSettingsRole" class="qs-chip"></span></header>
<div class="qs-row"><div>
<h3>Broker Connections</h3><p>Manage your saved accounts and routing in Profile.</p></div>
<button id="quantSettingsProfile" class="btn qs-secondary" type="button">Open Profile <span aria-hidden="true">›</span></button></div>
<section class="card" id="quantOwnerAccess" aria-labelledby="quantOwnerAccessTitle" hidden>
<h3 id="quantOwnerAccessTitle">Owner access setup</h3>
<p id="quantOwnerAccessState" role="status"></p>
<div id="quantOwnerAccessPair" hidden><label>Session reference <output id="quantOwnerAccessRef"></output></label>
<p>Share only this reference with the person setting up access, never a password. Keep this browser signed in.</p>
<button class="btn" id="quantOwnerAccessRefresh" type="button">Check approval</button></div>
<form id="quantOwnerAccessForm" autocomplete="off" hidden><div>
<label>New password <input name="password" required type="password" minlength="12" maxlength="256" autocomplete="new-password"></label>
<label>Confirm new password <input name="confirmation" required type="password" minlength="12" maxlength="256" autocomplete="new-password"></label>
</div><p>This keeps your data and signs out other browser sessions.</p>
<button class="btn p" type="submit">Set my owner login</button></form></section>
<details id="quantAdmin" class="qs-panel qs-admin" hidden>
<summary><span><strong>Admin Panel</strong><small>Users · Data Centre · System Health</small></span>
<span class="qs-chip">Owner only</span></summary>
<div class="qs-admin-inner">
<div class="qs-admin-nav" role="group" aria-label="Admin sections">
<button class="btn" id="quantTab-health" type="button" aria-controls="quantAdmin-health" aria-pressed="true">System Health</button>
<button class="btn" id="quantTab-data" type="button" aria-controls="quantAdmin-data" aria-pressed="false">Data Centre</button>
<button class="btn" id="quantTab-users" type="button" aria-controls="quantAdmin-users" aria-pressed="false">Users</button></div>
<section id="quantAdmin-health" aria-label="System Health">
<div class="qs-headline"><div><h3>Recorded system health</h3><p>Last recorded observer checks and incidents.</p></div>
<button class="btn qs-secondary" id="quantAdminRefresh" type="button">Refresh recorded health</button></div>
<p id="quantAdminStatus" class="qs-evidence" role="status"></p>
<div class="qs-health-grid"><div id="quantAdminChecks"></div><div id="quantAdminIncidents"></div>
<div id="quantAdminReports"></div><section id="quantAdminScore" aria-label="Saved GB AI outcomes"></section></div></section>
<section id="quantAdmin-users" aria-label="Users" hidden><h3>Community Users</h3>
<p id="quantUserStatus" role="status"></p><div id="quantAdminUsers"></div>
<button class="btn qs-secondary" id="quantUserMore" type="button" hidden>More members</button>
<details class="qs-sub-panel" open><summary>Invite a member</summary>
<form id="quantInviteForm"><label>New member username<input name="username" maxlength="32" required autocomplete="off"></label>
<label>Role <select name="role"><option value="trader">Trader</option><option value="researcher">Researcher</option>
<option value="team_lead">Team lead</option></select></label>
<button class="btn p" type="submit">Create private invitation</button></form>
<p id="quantInviteStatus" role="status"></p><output id="quantInviteCode"></output></details></section>
<section id="quantAdmin-data" aria-label="Data Centre" hidden>
<div class="qs-headline"><h3>Central Data Centre</h3>
<button class="btn qs-secondary" id="quantAdminDataRefresh" type="button">Refresh coverage and state</button></div>
<div id="quantAdminDataStatus" class="qs-evidence" role="status"></div>
<section class="qs-sub-panel"><h4>Server-side data scheduler</h4>
<p>Controls data collection only. Status is not proof of fresh provider data.</p>
<p id="quantSchedulerStatus" role="status"></p><div class="qs-actions">
<button class="btn qs-secondary" id="quantSchedulerStart" type="button" disabled>Start</button>
<button class="btn qs-secondary" id="quantSchedulerPause" type="button" disabled>Pause</button>
<button class="btn qs-secondary" id="quantSchedulerResume" type="button" disabled>Resume</button>
</div></section></section></div></details>
<section class="qs-panel qs-preferences" aria-label="GB AI preferences">
<div class="qs-headline"><div><h3>GB AI preferences</h3><p>Choose when GB AI can show previews or use chart context.</p></div></div>
""" + GB_POPUP_SETTINGS_FIELDS + """
<p id="gbPopupSettingsStatus" role="status"></p></form></section></section>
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
 const dataStatus=$('quantAdminDataStatus'),scheduler=$('quantSchedulerStatus');
 const dataNew=$('quantAdminDataRefresh'),older=$('quantUserMore'),inviteButton=invite.querySelector('button[type=submit]');
 const schedulerPath='/api/admin/data-center/scheduler', dataPath='/api/admin/data-center', usersPath='/api/admin/users';
 const controls={start:$('quantSchedulerStart'),pause:$('quantSchedulerPause'),resume:$('quantSchedulerResume')};
 const stateNames={idle:'Idle',starting:'Start requested',active:'Running',paused:'Paused',unavailable:'Unavailable'};
 let adminTab='health',adminReq=null,adminWriting=false,listedAfter=null,schedulerState=null;
 function adminReset(){
  adminReq?.abort();adminReq=null;adminWriting=false;adminRev++;listedAfter=null;schedulerState=null;
  for(const id of ['quantAdminChecks','quantAdminIncidents','quantAdminStatus','quantAdminReports','quantAdminScore','quantAdminUsers',
                   'quantUserStatus','quantInviteStatus','quantInviteCode','quantAdminDataStatus','quantSchedulerStatus'])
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
  if(result.archive_paused===true)scheduler.append(node('p','The archive scheduler is separately paused.'));
 }
 async function dataCenter(){
  if(adminWriting)return;
  const q=ticket('data');if(!q)return;
  const uint=x=>Number.isSafeInteger(x)&&x>=0;
  dataNew.disabled=true;dataStatus.textContent='Reading archived coverage…';scheduler.textContent='Checking scheduler…';
  schedulerState=null;for(const b of Object.values(controls))b.disabled=true;
  await Promise.allSettled([
   api(dataPath,undefined,q.signal).then(r=>{
    if(!q.active())return;
    if(r.live!==false||![r.registered_instruments,r.history_instruments,r.observations,r.instruments_on_last_day].every(uint))
     throw Error('Unexpected archive evidence.');
    dataStatus.replaceChildren(node('p',r.history_instruments+' with daily history of '+r.registered_instruments+' registered instruments'),
     node('p',r.observations+' stored daily observations · '+(r.first_day??'Unavailable')+' to '+(r.last_day??'Unavailable')),
     node('p',r.instruments_on_last_day+' on last recorded day. Rates and complete coverage are not inferred.'));
   }).catch(()=>{if(q.active())dataStatus.textContent='Stored archive coverage unavailable.';}),
   api(schedulerPath,undefined,q.signal).then(r=>{if(q.active())schedulerView(r);}).catch(()=>{if(q.active())scheduler.textContent='Scheduler status unavailable.';})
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
   if(r.audit_state!=='recorded'){
    schedulerState=null;
    scheduler.textContent='Request accepted; audit result unavailable. Refresh before retrying.';
    return;
   }
   adminWriting=false;schedulerView(r.status,r.result.replaceAll('_',' '));
  }catch(_){if(q.active()){
   schedulerState=null;scheduler.textContent='Request not confirmed. Refresh scheduler state before retrying.';
  }}finally{if(q.active()){adminWriting=false;dataNew.disabled=false;}}
 };
 for(const name of tabs)$('quantTab-'+name).onclick=()=>showAdmin(name);

 const profileActive=()=>session&&!$('t-profile').hidden&&!document.hidden;
 const routing=$('quantRouteForm'), routeStatus=$('quantRouteStatus'), routingFields=routing.querySelector('fieldset');
 const accountId=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
 const routeFields=['data_account_id','backup_account_id','execution_account_id'];
 const supported=new Set(['groww','kotak','dhan','upstox']);
 const enroll=$('quantBrokerEnrollForm'),enrollHost=$('quantBrokerEnroll'),enrollStatus=$('quantBrokerEnrollStatus');
 const enrollFields=enroll.querySelector('fieldset'),enrollDetails=$('quantEnrollDetailsStep');
 const routePanel=$('quantRoutePanel');
 const kotakAuth=$('quantKotakAuthenticator'),totpShow=$('quantTotpShow'),totpSeed=enroll.elements.totp_secret;
 const totpResult=$('quantTotpResult'),totpCode=$('quantTotpCode'),totpCountdown=$('quantTotpCountdown'),totpStatus=$('quantTotpStatus');
 let enrollWait=null,authenticatorTimer=null,authenticatorEpoch=0,enrollStage='choose';
 function clearAuthenticator(){
  ++authenticatorEpoch;clearTimeout(authenticatorTimer);authenticatorTimer=null;
  totpResult.hidden=true;totpShow.setAttribute('aria-expanded','false');totpShow.textContent='Show registration code';
  totpCode.textContent='';totpCountdown.textContent='';totpStatus.textContent='';
 }
 // Browser-local RFC 6238, same case, alphabet, canonical Base32 tail, clock and SHA-1
 // policy as the existing server implementation. Nothing here calls the broker or app server.
 function kotakBase32Secret(value){
  const raw=value.trim().toUpperCase(),bare=raw.replace(/=+$/,'');
  if(raw.length<16||raw.length>256||!/^[A-Z2-7]+={0,6}$/.test(raw)||
      (raw!==bare && raw.length%8!==0)||![0,2,4,5,7].includes(bare.length%8))
   throw Error('setup_key');
  const bytes=new Uint8Array(Math.floor(bare.length*5/8));
  let accumulator=0,bits=0,pos=0;
  for(const ch of bare){
   accumulator=(accumulator<<5)|'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(ch);bits+=5;
   if(bits>=8){bits-=8;bytes[pos++]=(accumulator>>>bits)&255;accumulator&=(1<<bits)-1;}
  }
  if(accumulator!==0||bytes.length<10){bytes.fill(0);throw Error('setup_key');}
  return bytes;
 }
 async function kotakRegistrationCode(key,step){
  const counter=new DataView(new ArrayBuffer(8));
  counter.setBigUint64(0,BigInt(step));
  const digest=new DataView(await crypto.subtle.sign('HMAC',key,counter.buffer));
  const n=(digest.getUint32(digest.getUint8(digest.byteLength-1)&15)&0x7fffffff)%1000000;
  return String(n).padStart(6,'0');
 }
 totpSeed.addEventListener('input',clearAuthenticator);
 totpShow.onclick=async()=>{
  if(!profileActive()||enroll.elements.provider.value!=='kotak'||enrollStage!=='authenticator'||
     enrollFields.disabled||!enrollHost.open||enrollWait)return;
  if(totpShow.getAttribute('aria-expanded')==='true'){clearAuthenticator();return;}
  clearAuthenticator();
  const epoch=authenticatorEpoch,active=()=>epoch===authenticatorEpoch&&profileActive()&&enrollHost.open&&enrollStage==='authenticator';
  let seed=null,previous=null;
  totpShow.setAttribute('aria-expanded','true');totpShow.textContent='Hide registration code';
  try{
   seed=kotakBase32Secret(totpSeed.value);
   if(!window.isSecureContext||!globalThis.crypto?.subtle)throw Error('secure_context');
   const key=await crypto.subtle.importKey('raw',seed,{name:'HMAC',hash:'SHA-1'},false,['sign']);
   seed.fill(0);
   const render=async()=>{
    if(!active())return;
    const now=Math.floor(Date.now()/1000),step=Math.floor(now/30);
    if(step!==previous){
     totpResult.hidden=true;
     try{
      const code=await kotakRegistrationCode(key,step);
      if(!active())return;
      if(Math.floor(Date.now()/30000)!==step){authenticatorTimer=setTimeout(render,0);return;}
      totpCode.textContent=code;previous=step;
     }catch(_){if(active()){clearAuthenticator();totpStatus.textContent='Could not generate a code here.';}return;}
    }
    totpCountdown.textContent=(30-now%30)+' s left';
    totpResult.hidden=false;
    authenticatorTimer=setTimeout(render,1000-Date.now()%1000+15);
   };
   await render();
  }catch(error){if(active()){
   clearAuthenticator();
   totpStatus.textContent=error.message==='setup_key'?'Enter the setup key from Kotak, not the 6-digit code.':
    'Code generation needs a trusted HTTPS connection.';
  }}finally{seed?.fill(0);}
 };
 function enrollStep(stage='choose',focus=false){
  const provider=enroll.elements.provider.value,k=provider==='kotak',g=provider==='groww';
  clearAuthenticator();enrollStage=stage;
  $('quantEnrollBrokerStep').hidden=stage!=='choose';
  $('quantEnrollAuthStep').hidden=!(stage==='authenticator'||g&&stage==='connection');
  enrollDetails.hidden=stage!=='connection';enrollDetails.disabled=enrollDetails.hidden;
  $('quantEnrollDetailLabel').textContent=k?'03 / VERIFY CONNECTION':'02 / VERIFY CONNECTION';
  if(stage==='connection'){
   $('quantEnrollBrokerName').textContent=enroll.elements.provider.selectedOptions[0]?.textContent??'';
   if(focus)$('quantEnrollBrokerName').focus();
  }else if(focus){
   if(stage==='authenticator')$('quantKotakAuthHeading').querySelector('h4').focus();
   else enroll.elements.provider.focus();
  }
 }
 function changeBrokerStep(){if(!enrollWait){enroll.reset();enrollMode();enrollStep('choose',true);}}
 $('quantEnrollContinue').onclick=()=>{
  if(profileActive()&&!enrollFields.disabled)enrollStep(enroll.elements.provider.value==='kotak'?'authenticator':'connection',true);
 };
 $('quantTotpBack').onclick=changeBrokerStep;
 $('quantTotpContinue').onclick=()=>{
  if(enrollStage!=='authenticator'||enrollFields.disabled||!profileActive())return;
  try{
   const seed=kotakBase32Secret(totpSeed.value);seed.fill(0);
   enrollStep('connection',true);
  }catch(_){totpStatus.textContent='Enter the setup key from Kotak, not the 6-digit code.';totpSeed.focus();}
 };
 $('quantEnrollBack').onclick=()=>{if(enrollWait)return;
  if(enroll.elements.provider.value==='kotak')enrollStep('authenticator',true);
  else changeBrokerStep();
 };
 function enrollMode(){
  const p=enroll.elements.provider.value,k=p==='kotak',g=p==='groww';
  clearAuthenticator();kotakAuth.hidden=!k;$('quantKotakAuthHeading').hidden=!k;$('quantKotakAuthNav').hidden=!k;
  $('quantEnrollKeyLabel').textContent=k?'API consumer token':g?'Access token (API key if using TOTP)':'Access token';
  for(const [host,name,visible,needed] of [
   ['quantEnrollTotp','totp_secret',k||g,k],['quantEnrollMobile','mobile',k,k],['quantEnrollPin','mpin',k,k]]){
   $(host).hidden=!visible;
   const input=enroll.elements[name];input.disabled=!visible;input.required=needed;
   if(!visible)input.value='';
  }
 }
 function clearEnrollment(){
  enrollWait?.abort();enrollWait=null;enroll.reset();enrollMode();enrollStep();enrollFields.disabled=true;
  enrollHost.open=false;enrollHost.hidden=true;enrollStatus.textContent='';
 }
 enrollHost.addEventListener('toggle',()=>{if(!enrollHost.open&&!enrollWait){enroll.reset();enrollMode();enrollStep();}});
 enroll.elements.provider.onchange=()=>{for(const name of ['access_token','totp_secret','mobile','mpin'])enroll.elements[name].value='';enrollMode();};
 enroll.onsubmit=async e=>{
  e.preventDefault();if(!profileActive()||enrollHost.hidden||enrollFields.disabled||enrollDetails.disabled||enrollWait)return;
  const uid=session.uid,n=profileRev,f=enroll.elements;
  const data={provider:f.provider.value,subject:f.subject.value.trim().toUpperCase(),
   access_token:f.access_token.value.trim(),totp_secret:f.totp_secret.value.trim(),
   mobile:f.mobile.value.trim(),mpin:f.mpin.value};
  if(!supported.has(data.provider)||!/^[A-Z0-9][A-Z0-9_.-]{0,127}$/.test(data.subject)){
   enrollStatus.textContent='Enter your exact broker client ID.';return;
  }
  if(!confirm('Verify and save this account for your profile? No orders will be placed.'))return;
   clearAuthenticator();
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
   quantBrokerPortfolio.invalidate();
   enrollWait=null;enroll.reset();enrollMode();enrollStep();enrollStatus.textContent='Broker identity verified and saved for this profile.';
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
  profileAccounts.clear();routeRevision=null;routing.reset();routingFields.disabled=true;routePanel.hidden=true;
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
 $('quantSettingsProfile').onclick=()=>{if(prefsActive())showQuantPage('profile');};
 const ownerAccess=$('quantOwnerAccess'),ownerForm=$('quantOwnerAccessForm'),
  ownerState=$('quantOwnerAccessState'),ownerPair=$('quantOwnerAccessPair');
 let ownerRead=0,ownerBusy=false;
 function clearOwnerAccess(){
  ownerRead++;ownerBusy=false;ownerAccess.hidden=true;ownerForm.hidden=true;ownerPair.hidden=true;
  ownerForm.reset();ownerForm.querySelector('button').disabled=false;ownerState.textContent='';$('quantOwnerAccessRef').textContent='';
 }
 async function ownerAccessRead(){
  if(!prefsActive()||session.role!=='owner'||ownerBusy)return;
  const n=++ownerRead,uid=session.uid;
  try{
   const r=await api('/api/auth/owner-access');
   if(n!==ownerRead||!prefsActive()||session.uid!==uid)return;
   if(!/^[a-z0-9_]{3,32}$/.test(r.username??'')||!/^[a-f0-9]{16}$/.test(r.reference??'')||typeof r.ready!=='boolean')
    throw Error('Unexpected owner access receipt');
   ownerAccess.hidden=false;ownerPair.hidden=r.ready;ownerForm.hidden=!r.ready;
   $('quantOwnerAccessRef').textContent=r.ready?'':r.reference;
   ownerState.textContent=r.ready?'Set your password for '+r.username+'.':'Waiting to match this signed-in browser.';
  }catch(_){if(n===ownerRead&&prefsActive()&&session.uid===uid)clearOwnerAccess();}
 }
 $('quantOwnerAccessRefresh').onclick=ownerAccessRead;
 ownerForm.onsubmit=async e=>{
  e.preventDefault();
  if(ownerBusy||ownerForm.hidden||!prefsActive()||session.role!=='owner')return;
  const {password,confirmation}=ownerForm.elements;
  if(password.value!==confirmation.value){ownerState.textContent='The passwords do not match.';return;}
  const n=++ownerRead,uid=session.uid,chosen=password.value;
  ownerForm.reset();ownerBusy=true;ownerForm.querySelector('button').disabled=true;
  ownerState.textContent='Updating your owner login…';
  try{
   const r=await api('/api/auth/owner-access',{password:chosen});
   if(n!==ownerRead||!prefsActive()||session.uid!==uid)return;
   if(r.uid!==uid||r.role!=='owner'||!r.username)throw Error('Unexpected owner login receipt');
   ownerBusy=false;await bootQuantShell(r.uid);
  }catch(_){if(n===ownerRead&&prefsActive()&&session.uid===uid)
   ownerState.textContent='Not confirmed. Check the new sign-in before trying again.';}
  finally{if(n===ownerRead){ownerBusy=false;ownerForm.querySelector('button').disabled=false;}}
 };
 const adminActive=()=>prefsActive()&&session.role==='owner'&&$('quantAdmin').open&&!$('quantAdmin').hidden;
 async function brokers(){
  if(!profileActive()||enrollWait)return;
  enrollFields.disabled=true;
  clearRoute();const n=++profileRev;const status=$('quantBrokerStatus'),out=$('quantBrokerRows'),btn=$('quantBrokerRefresh');
  out.replaceChildren();status.textContent='Reading my stored account configuration…';btn.disabled=true;
  try{
   const r=await api('/api/workspace/brokers');
   if(!profileActive()||n!==profileRev)return;
   if(!Array.isArray(r.items)||r.items.length>100||
      r.items.some(x=>!accountId.test(x?.id??'')||x.live_orders_enabled!==false||typeof x.provider!=='string'||typeof x.configured!=='boolean')||
      new Set(r.items.map(x=>x.id)).size!==r.items.length)
    throw Error('Unexpected broker report scope');
   if(r.self_enrollment_available===true){enrollHost.hidden=false;enrollFields.disabled=false;enrollMode();}
   else clearEnrollment();
   status.textContent=r.items.length?r.items.length+' saved account'+(r.items.length===1?'':'s'):'No broker accounts connected';
   for(const x of r.items){
    profileAccounts.set(x.id,x);
    for(const k of routeFields)routing.elements[k].append(new Option(masked(x),x.id));
    const row=node('article',''),line=node('p',x.configured?'Saved · Verify when needed':'Not configured');
    line.setAttribute('role','status');
    row.append(node('strong',masked(x)),line);
    if(x.configured&&supported.has(x.provider)){
     const button=node('button','Verify read-only connection');button.type='button';button.className='btn';
     button.onclick=()=>verification(x,line,button,n);row.append(button);
    }
    out.append(row);
   }
   if(profileAccounts.size)routePanel.hidden=false;else routePanel.open=false;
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
    for(const [key,title] of [['instrument','Instrument Home inputs'],['chart','Chart Terminal archive inputs'],['builder','Builder Library inputs']]){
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
  profileRev++;prefRev++;clearRoute();clearEnrollment();clearAdmin();clearOwnerAccess();prefs.reset();fields.disabled=true;
  $('quantAdmin').hidden=true;$('quantBrokerRefresh').disabled=false;
  for(const id of ['quantProfileName','quantProfileRole','quantSettingsRole','quantBrokerStatus','quantBrokerRows','gbPopupSettingsStatus'])$(id).replaceChildren();
 }
 return {
  bind(next){
   if(!next||next.uid!==session?.uid||next.role!==session?.role)clear();
   session=next;
   if(!next)return;
   $('quantProfileName').textContent=next.username;$('quantProfileRole').textContent=next.role.replaceAll('_',' ');
   $('quantSettingsRole').textContent=next.role.replaceAll('_',' ');
   $('quantAdmin').hidden=next.role!=='owner';
  },
   pauseProfile(){
    clearAuthenticator();
    const writePending=!!enrollWait||!!brokerWait||!!routeWait;
    const refreshing=writePending||$('quantBrokerRefresh').disabled;
    if(refreshing){
     ++profileRev;enrollWait?.abort();routeWait?.abort();brokerWait?.abort();
     enrollWait=routeWait=brokerWait=null;
     if(writePending)enrollStatus.textContent='An interrupted request was not confirmed. Check the saved status.';
    }
    return refreshing;
   },
   resumeProfile(refresh,expired){
    if(expired){enroll.reset();enrollMode();enrollStep();enrollStatus.textContent='The setup was cleared after a longer pause.';}
    if(refresh||expired)void brokers();
   },
  show(page){if(page==='profile')brokers();else{profileRev++;clearRoute();clearEnrollment();}
   if(page==='settings'){readPrefs();ownerAccessRead();}else{prefRev++;fields.disabled=true;clearAdmin();clearOwnerAccess();}}
 };
})();
"""


SCAN_BRIDGE_JS = r"""
const quantSession=(()=>{
 let epoch=0,principal=null,role=null,ready=false;
 const getOperations=new Set([
  'scans/library','strategies','holdings','watchlist','brokers','routing','trading/runs','trading/templates','quant-lab/startup','quant-lab/market-intelligence','quant-lab/portfolio-preview','quant-lab/portfolio-speed',
  'research/library','research/shares','research/chart/indicators','labs/layout','labs/projects','gb-ai/scorecard',
 ]);
 const postOperations=new Set([
  'scans/run','scans/history','scans/save','scans/archive','scans/strategy-setup',
  'notifications/list','notifications/mark','quant-lab/preload','quant-lab/view-state',
  'instrument/research','research','research/read','research/save','research/compare','backtest/coverage',
  'research/shares/create','research/shares/read','research/shares/revoke',
  'research/chart/calendar-studies','labs/catalog','labs/data','labs/engines','labs/evidence',
  'labs/projects/read','labs/projects/save','labs/projects/history','labs/projects/revision',
  'labs/projects/chart-preferences','labs/save','labs/options/catalog','labs/options/model','labs/options/risk',
  'labs/options/history/expiries','labs/options/history/contracts','labs/options/history/read',
  'strategies/save','strategies/import','strategies/archive','strategies/visibility','strategies/export',
  'strategies/review','routing','brokers/connect','brokers/enroll','brokers/portfolio','holdings/save','holdings/delete','watchlist/add','watchlist/delete','trading/chart','trading/stream/read','trading/paper/preflight','trading/start','trading/paper/stop','gb-ai/popup-settings','gb-ai/popup-settings-save','labs/portfolio/import','labs/scenario','labs/scenario/board','labs/dataset','labs/financial-history',
  'labs/equation','labs/cost','labs/execution-quality','labs/sheet','labs/sheet/snapshot',
  'labs/sheet/import','labs/sheet/xlsx/import','labs/sheet/xlsx/export',
 ]);
 const routeBase='/api/workspace/';
 async function request(path,body,signal){
  const method=body===undefined?'GET':'POST', operation=path.startsWith(routeBase)?path.slice(routeBase.length):null;
  const target=path.split('?',1)[0];
  const ownerAdmin=role==='owner'&&(method==='GET'
    ? ['/api/admin/guardian','/api/admin/users','/api/admin/data-center','/api/admin/data-center/scheduler','/api/admin/quant-lab/preload','/api/auth/owner-access'].includes(target)
    : ['/api/admin/invites','/api/admin/data-center/scheduler','/api/auth/owner-access'].includes(path));
  if(!principal||!ready||(!ownerAdmin&&!(method==='GET'?getOperations:postOperations).has(operation)))
    throw Error('This data connection is unavailable in the browser test.');
  // This browser build reads the existing central archive, not a broker.
  if(operation?.startsWith('labs/options/history/')&&(role!=='owner'||body?.account_id!==null))
   throw Error('The central option archive is owner-only in this test build.');
  const owner=principal,requestEpoch=epoch;
  const response=await fetch(path,{method,credentials:'same-origin',mode:'same-origin',cache:'no-store',
   redirect:'error',signal,headers:{'X-GB-Principal':owner,...(method==='POST'?{'Content-Type':'application/json'}:{}),
    ...(operation==='quant-lab/view-state'&&GB_VIEW_DEVICE_KEY?{'X-GB-View-Key':GB_VIEW_DEVICE_KEY}:{})},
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
 return {request,account:()=>principal,role:()=>role,enable(uid,nextRole=null){if(uid!==principal||nextRole!==role)epoch++;principal=uid;role=nextRole;ready=!!uid;},suspend(){ready=false;epoch++;}};
})();
const quantWarm=(()=>{
 const cached=new Map();
 let timer=null,owner=null,generation=0;
 const name=(surface,selection)=>surface+':'+(['builder','portfolio'].includes(surface)?'saved':selection?.exchange+':'+selection?.symbol);
 const allowed=()=>!document.hidden&&gbQuantPage==='home'&&navigator.onLine!==false&&
      !navigator.connection?.saveData&&!['slow-2g','2g'].includes(navigator.connection?.effectiveType);
 const stop=()=>{
  generation++;owner=null;clearTimeout(timer);timer=null;
  for(const item of cached.values())item.abort.abort();
  cached.clear();
 };
 async function background(uid,seq,surface,selection){
  if(!allowed()||owner!==uid||generation!==seq||quantSession.account()!==uid)return;
  const key=name(surface,selection),abort=new AbortController();
  if(cached.has(key))return;
  let settle;
  const slot={abort,value:null,expires:0,pending:new Promise(resolve=>{settle=resolve;})};
  cached.set(key,slot);
  const timeout=setTimeout(()=>abort.abort(),2800);
  try{
   const r=await quantSession.request('/api/workspace/quant-lab/preload',{surface,selection},abort.signal);
   if(owner!==uid||generation!==seq||cached.get(key)!==slot||abort.signal.aborted||r.surface!==surface||
      r.outcome!=='ready'||!r.data)return;
   if(surface==='portfolio'&&(!Array.isArray(r.data.items)||!Array.isArray(r.data.saved_reports)))return;
   if(surface==='builder'&&(!Array.isArray(r.data.items)||r.data.items.length>100))return;
   if(surface==='instrument'&&(r.data.exchange!==selection.exchange||r.data.symbol!==selection.symbol||
      r.data.live!==false||r.data.execution_eligible!==false||r.data.source!=='stored_yahoo_daily'||
      !Array.isArray(r.data.bars)||!r.data.bars.length||!r.data.instrument?.id))return;
   if(surface==='chart'&&(r.data.exchange!==selection.exchange||r.data.symbol!==selection.symbol||
      r.data.live!==false||r.data.execution_eligible!==false||r.data.timeframe!=='intraday'||
      !['upstox_spot','legacy_gb_spot'].includes(r.data.source)))return;
   slot.value=r.data;slot.expires=performance.now()+45000;
  }catch(_){/* Foreground reads still use the existing API. */}
  finally{clearTimeout(timeout);settle();if(!slot.value&&cached.get(key)===slot)cached.delete(key);}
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
   if(allowed())await Promise.all([
    background(uid,seq,'portfolio',null),background(uid,seq,'chart',{exchange:'INDEX',symbol:'N50'})]);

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
 async function takeChart(selection){
  if(!owner||quantSession.account()!==owner||document.hidden)return null;
  const uid=owner,seq=generation,item=cached.get(name('chart',selection));
  if(!item)return null;
  await item.pending;
  return owner===uid&&generation===seq?take('chart',selection):null;
 }
 return {start,stop,take,takeChart};
})();

const quantResearch=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t);
 let epoch=0,principal=null;
 const scanRowActions=[['Research',r=>openQuantAnalysis(r,scanPage?.timeframe==='weekly'?'weekly':'daily')]];
 const api=quantSession.request,researchChart=renderResearchCloseChart;
 const researchViewActive=()=>!$('t-quant-analysis').hidden;
 const dockOptionArchiveOnly=true,dockOptionArchiveAllowed=()=>quantSession.role()==='owner';
 const deskQuickGo=id=>{if(id==='advancedScreener')showQuantPage('scan',true);};
""" + ANALYSIS_JS.replace(
    "member.append(node('strong',m.exchange+' '+m.symbol))",
    "member.append(quantInstrumentLink(m,m.exchange+' · '+m.symbol))",
) + SCAN_JS.replace(
    "for(const v of scanColumns.map(k=>r[k]))tr.insertCell().textContent=v??'Unavailable';",
    "for(const k of scanColumns){const td=tr.insertCell();"
    "if(k==='symbol')td.append(quantInstrumentLink(r));else td.textContent=r[k]??'Unavailable';}",
).replace(
    "cell.append(scanButton(label,()=>action(r)));",
    "cell.append(scanButton((scanPage.cutoff_day||scanPage.criteria?.as_of)?'Latest Research':label,()=>action(r)));",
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
  analyze({symbol,exchange},frame,fromTerminal=false){
   const form=$('labForm');
   delete form.dataset.terminalArchive;
   if(fromTerminal&&exchange==='INDEX')form.dataset.terminalArchive='1';
   $('labExchange').value=exchange;labSourceControls();
   $('labSymbol').value=symbol;$('labTimeframe').value=frame;labWindowControls();
   form.requestSubmit();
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
  speed:bookSpeed,resetSetupScan,refresh:refreshScanLibrary
 };
})();
const quantNavigation=(()=>{
 const quick={
  home:['scan','mchart','stock','quant-labs','intel'],
  scan:['stock','mchart','fund','quant-builder','quant-labs'],
  stock:['mchart','fund','quant-analysis','scan','intel'],
  mchart:['home','stock','quant-labs','quant-analysis','quant-builder'],
  intel:['scan','mchart','stock','fund','quant-labs'],
  fund:['stock','mchart','quant-analysis','quant-labs','intel'],
  'quant-labs':['scan','mchart','quant-analysis','pre','pf'],
  'quant-analysis':['stock','mchart','fund','quant-labs','intel'],
  'quant-builder':['res','pre','mchart','paper','scan'],
  res:['quant-builder','pre','mchart','paper','data'],
  pre:['quant-builder','res','paper','mchart','scan'],
  paper:['pre','res','mchart','alerts','pf'],
  pf:['pfa','quant-labs','mchart','pre','profile'],
  pfa:['pf','stock','fund','mchart','quant-labs'],
  alerts:['paper','mchart','pf','profile','settings'],
  data:['scan','quant-builder','res','mchart','settings'],
  profile:['settings','pf','alerts','home'],
  settings:['profile','pfa','alerts','home']
 };
 const nav=$('#quantNav'),side=$('#side'),bar=$('#gbQuickBar'),tabs=$('#gbQuickTabs'),
       drawer=$('#drawer'),menu=$('#menubtn'),bottom=$('#bnav'),closeButton=$('#quantMenuClose');
 const desktop=window.matchMedia('(min-width:900px) and (hover:hover), (min-width:1101px)');
 let enabled=false,active=null,lastMenuButton=null,chartMode=false;
 const icon=name=>h('span',{html:ic(name),'aria-hidden':'true'});
 for(const [page,[id,,nameIcon]] of Object.entries(quantPages)){
  const button=$('#quantNav'+id);if(button){button.prepend(icon(nameIcon));button.onclick=()=>go(page);}
 }
 function close(restore=true){
  if(drawer.open)drawer.close();
  for(const button of [menu,mobileMenu])button.setAttribute('aria-expanded','false');
  const trigger=lastMenuButton;lastMenuButton=null;
  if(restore&&enabled&&(!desktop.matches||chartMode))trigger?.focus({preventScroll:true});
 }
 function open(trigger){
  if(!enabled||(desktop.matches&&!chartMode)||drawer.open)return;
  lastMenuButton=trigger;
  for(const button of [menu,mobileMenu])button.setAttribute('aria-expanded','true');
  drawer.showModal();
  closeButton.focus({preventScroll:true});
  nav.querySelector('[aria-current="page"]')?.scrollIntoView({block:'nearest'});
 }
 const mobileMenu=h('button',{type:'button',class:'menu','aria-label':'Menu','aria-haspopup':'dialog',
  'aria-controls':'drawer','aria-expanded':'false'},icon('menu'),h('span',{},'Menu'));
 for(const [page,label] of [['home','Home'],['scan','Scanner'],['mchart','Charts'],['pf','Portfolio']]){
  const b=h('button',{type:'button','data-quant-bottom':page},
   icon(quantPages[page][2]),h('span',{},label));
  b.onclick=()=>enabled&&go(page);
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
  document.body.classList.toggle('quant-compact-nav',!desktop.matches);
  (desktop.matches&&!chartMode?side:$('#quantDrawerScroll')).append(nav);
  side.hidden=!enabled||!desktop.matches||chartMode;
  bottom.hidden=!enabled||desktop.matches||chartMode;
  menu.hidden=!enabled||(desktop.matches&&!chartMode);
 }
 desktop.addEventListener('change',layout);
 if(typeof ResizeObserver==='function')new ResizeObserver(([entry])=>
  document.documentElement.style.setProperty('--gb-header-height',entry.target.offsetHeight+'px')
 ).observe($('header.top'));
 function go(page){
  if(!enabled||!Object.hasOwn(quantPages,page)||(page==='stock'&&!quantSelectedInstrument))return;
  const fromDrawer=drawer.open;
  close();
  if(page===gbQuantPage&&page==='pf'){if(fromDrawer)menu.focus({preventScroll:true});return;}
  if(page==='mchart')openQuantChart();
  else if(page==='scan')showQuantPage(page,gbQuantPage!=='scan');
  else if(page==='stock')openQuantInstrument(quantSelectedInstrument);
  else if(page==='home'){
   showQuantPage(page);if(quantHomeDirty)void refreshQuantHomeWatch();
  }else showQuantPage(page);
  if(fromDrawer&&enabled)menu.focus({preventScroll:true});
 }
 function show(page){
  if(!enabled||!Object.hasOwn(quantPages,page))return;
  const focused=page==='mchart';
  if(chartMode!==focused){
   chartMode=focused;
   document.body.classList.toggle('quant-chart-focus',chartMode);
   layout();
  }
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
  for(const target of ['scan','quant-labs','intel','home','settings'])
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
  if(!value){active=null;chartMode=false;document.body.classList.remove('quant-chart-focus');tabs.replaceChildren();$('#gbQuickContext').textContent='';}
  quantSearch.enable(value);
  layout();
 }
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

""" + BROKER_ANALYTICS_JS + BROKER_PORTFOLIO_JS + r"""
const quantPortfolio=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t),api=quantSession.request;
 let epoch=0,owner=null;
 const onPortfolioContext=null,afterPortfolioChange=()=>{quantHomeDirty=true;};
 const msg=content=>{$('quantPortfolioNotice').textContent=content;};
 const instrumentLink=(item,gen)=>h('button',{class:'btn',type:'button',
    on:{click:()=>{if(gen===epoch&&!$('t-pf').hidden)openQuantInstrument(item);}}},item.exchange+' · '+item.symbol);
""" + PORTFOLIO_JS + r"""
 return {
  loadManual:portfolioRefresh,
  bind(uid){
   if(!uid||uid!==owner){
    epoch++;portfolioGeneration++;portfolioMutation=null;owner=uid;quantBrokerAnalytics.bind(uid);quantBrokerPortfolio.bind(uid);
    resetPortfolioEdit();$('watch').reset();clearPortfolioValuation();
    for(const id of ['holdings','watchlist','portfolioStatus','quantPortfolioNotice'])$(id).replaceChildren();
    $('portfolioRefresh').disabled=false;
   }
  },
  show(page){quantBrokerAnalytics.show(page);quantBrokerPortfolio.show(page);if(page==='pf'&&quantBrokerPortfolio.manualOpen())portfolioRefresh();}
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
 let speedRequest=null;
 const speedHost=$('quantPfaObservedSpeed'),speedStatus=$('quantPfaObservedStatus'),speedOutput=$('quantPfaObservedOutput');
 const brokerLabels={kotak:'Kotak Neo',upstox:'Upstox',dhan:'Dhan',groww:'Groww'};
 const unavailable={
   no_holdings:'The saved report contains no holdings.',
   incomplete_holdings:'The saved holdings report is incomplete.',
   unmapped_holdings:'A holding could not be matched to a unique cash-equity position.',
   position_limit:'This view supports up to 24 holdings per account.',
   missing_snapshot_time:'The saved report has no valid observation time.',
   market_unavailable:'The stored daily-price archive is unavailable.',
   no_history:'No holding has at least two stored close prices as of the snapshot.',
   no_common_dates:'There are fewer than two common stored close dates.'};
 async function refreshBrokerSpeed(){
  const uid=session;
  if(!uid||uid!==quantSession.account()||$('t-pfa').hidden||!speedHost)return;
  speedRequest?.abort();const request=new AbortController();speedRequest=request;
  speedStatus.textContent='Calculating from saved holdings and stored prices…';
  const active=()=>session===uid&&request===speedRequest&&!request.signal.aborted&&!$('t-pfa').hidden;
  try{
   const report=await api('/api/workspace/quant-lab/portfolio-speed',undefined,request.signal);
   if(!active())return;
   if(report?.source!=='stored_yahoo_daily_fixed_broker_holdings'||report.live!==false||
      report.execution_eligible!==false||report.broker_refreshed!==false||!Array.isArray(report.accounts)||report.accounts.length>6)
    throw Error('Invalid saved holdings speed evidence');
   speedOutput.replaceChildren();
   speedStatus.textContent=report.accounts.length?'':'No saved broker holdings report yet.';
   for(const account of report.accounts){
    if(!uuid.test(account?.account_id??'')||!Object.hasOwn(brokerLabels,account.provider))continue;
    const card=h('article',{class:'card'},h('h4',{},brokerLabels[account.provider]));
    if(account.snapshot_at&&Number.isFinite(Date.parse(account.snapshot_at)))card.append(h('p',{},
      'Saved holdings as of '+new Date(account.snapshot_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST'));
    if(['complete','covered_subset'].includes(account.state)&&account.speed?.state==='observed'){
     card.append(h('p',{},account.covered+' of '+account.held+' holdings · '+
       (account.state==='covered_subset'?'covered holdings only; not the full portfolio.':'all saved holdings included.')));
     quantResearch.speed(card,account.speed,'Observed portfolio movement',true);
     if(account.speed.recent_intervals?.length===1)
      card.append(h('p',{},'Only one interval is available; see the measured pace above.'));
    }else card.append(h('p',{},unavailable[account.state]??'Speed is unavailable for this report.'));
    speedOutput.append(card);
   }
  }catch(_){if(active())speedStatus.textContent='Could not read Portfolio Speed from the saved report.';}
  finally{if(speedRequest===request)speedRequest=null;}
 }
 const selected=()=>checks.filter(c=>c.input.checked).map(c=>c.item);
 function changed(note=''){
  receiptRequest?.abort();receiptRequest=null;output.replaceChildren();
  const length=selected().length;
  status.textContent=note||(length?length+' holdings selected.':'Select up to eight holdings.');
  submit.disabled=!session||current!==null||length<1||length>8;
 }
 function reset(){
  session=null;current?.abort();current=null;rows=[];checks=[];
  speedRequest?.abort();speedRequest=null;speedStatus.textContent='';speedOutput.replaceChildren();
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
   result.append(node('p','Hypothetical: constant manual quantities applied to stored daily closes. This is not actual account equity, P&L or trading history.'));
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
 return {refreshBrokerSpeed,show(page){if(page==='pfa'){
  if(session!==quantSession.account()){reset();session=quantSession.account();void refreshBrokerSpeed();refresh();}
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
  // Instrument Home should open the latest already verified archive quote.
  if(quantIndexSnapshot)for(const [key,last] of snapshots){
   const known=quantIndexSnapshot.get(key);
   if(last&&(!known||last.at>=known.at))quantIndexSnapshot.set(key,last);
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
    const names={upstox_spot:'Upstox index archive',legacy_gb_spot:'Legacy index archive'};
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
let gbQuantPage='home',quantSelectedInstrument=null,quantIndexSnapshot=null,quantInstrumentReport=null,quantInstrumentChart=null,quantInstrumentRev=0;
function quantCopilotContext(){
 if(gbQuantPage==='mchart')return quantChartTerminal.context();
 if(gbQuantPage!=='stock'||!quantInstrumentReport?.instrument?.id)return null;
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

const quantChartTerminal=(()=>{
 const $=id=>document.getElementById(id),api=quantSession.request;
 const plot=$('quantChartPlot'),frames=$('ctFrames'),timeframe=$('ctTimeframe'),state=$('quantChartStatus'),index=$('ctIndex');
 const eq=[['daily','1D'],['weekly','1W'],['monthly','1M']];
 const intraday=DESK_CHART_TIMEFRAMES.map(t=>[t,t===3600?'1H':t/60+'m']);
 const defaultStudies=['volume','ema','rsi','macd','dmi','bb_width'];
 const readViews=[...document.querySelectorAll('#t-mchart [data-ct-view]')];
 const intel=$('ctIntel');
 const inspectTime=new Intl.DateTimeFormat('en-GB',{year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:'Asia/Kolkata'});
 const draw=[['ctCrosshair',null],['ctTrendline','trendline'],['ctHorizontal','horizontal']];
 let selection=null,frame=null,evidence=null,view='snapshot',modeAbort=null,revision=0,
     cache=new Map(),lastChrome='',studyInstalled=false,companionView='ai',vaultAbort=null,vaultChoice=null,vaultOpen=false;
 function facts(rows){
  return h('dl',{class:'ct-facts'},rows.map(([name,val])=>h('div',{},h('dt',{},name),h('dd',{},val??'Unavailable'))));
 }
 function clearChrome(){
  for(const id of ['ctSymbol','ctExchange','ctChange','ctRange'])$(id).textContent='';
  delete $('ctChange').dataset.direction;$('ctPrice').textContent='—';
  for(const id of ['ctEvidence','ctAiContext','ctStrategyContext','ctStrategyRows','ctMinuteResearch','ctInspectFacts','ctInspectStudyFacts'])$(id).replaceChildren();
  $('ctInspectStamp').textContent='Market Snapshot';$('ctInspectClear').hidden=true;
 }
 function reset(){
  ++revision;modeAbort?.abort();modeAbort=null;vaultAbort?.abort();vaultAbort=null;vaultChoice=null;vaultOpen=false;
  selection=null;frame=null;evidence=null;cache=new Map();lastChrome='';studyInstalled=false;state.textContent='';
  $('ctFrameSlot').append(frames);plot.after($('ctInspection'));$('ctInspectStudies').open=false;
  timeframe.replaceChildren();timeframe.disabled=true;
  $('ctExpand').replaceChildren();intel.open=false;clearChrome();updateDraw();
 }
 function updateDraw(){
  const chart=quantInstrumentChart,active=chart?.drawMode??null;
  for(const [id,mode] of draw){const b=$(id);b.disabled=!chart?.bars.length;b.setAttribute('aria-pressed',String(mode===active));}
 }
 for(const [id,mode] of draw)$(id).onclick=()=>{
  const chart=quantInstrumentChart;if(!chart?.bars.length)return;
  if(!mode||chart.drawMode===mode){chart.drawMode=null;chart.anchor=null;}else chart.beginDrawing(mode);
  updateDraw();chart.plot.focus();
 };
 index.replaceChildren(new Option('Switch index',''),...Object.entries(GB_HOME_INDEX_NAMES).map(([key,name])=>new Option(name,key)));
 index.onchange=()=>{
  if(!Object.hasOwn(GB_HOME_INDEX_NAMES,index.value))return;
  selectQuantChartInstrument({exchange:'INDEX',symbol:index.value});
 };
 $('ctResearchLink').onclick=()=>{
  if(!selection)return;
  const selectedFrame=typeof frame==='number'?'intraday':frame||'daily';
  openQuantAnalysis(selection,selectedFrame,true);
 };
 $('ctAskAi').onclick=()=>{
  if(!selection)return;
  // The one established private copilot opens on explicit click. Never
  // submit a prompt automatically or override screen-context preferences.
  $('gbLauncher').click();
 };
 $('ctOpenStudio').onclick=()=>showQuantPage('quant-builder');
 $('ctOpenVault').onclick=()=>showQuantPage('pre');
 function chartCompanion(next){
  companionView=next;
  for(const [key,tab,panel] of [['ai','ctAiTab','ctAiPanel'],['strategy','ctStrategyTab','ctStrategyPanel']]){
   $(tab).setAttribute('aria-pressed',String(next===key));$(panel).hidden=next!==key;
  }
  if(next==='strategy'&&!vaultOpen&&selection)void readChartStrategies(selection);
 }
 $('ctAiTab').onclick=()=>chartCompanion('ai');
 $('ctStrategyTab').onclick=()=>chartCompanion('strategy');
 async function readChartStrategies(instrument){
  const ctrl=new AbortController();vaultAbort?.abort();vaultAbort=ctrl;vaultOpen=true;
  const still=()=>vaultAbort===ctrl&&!ctrl.signal.aborted&&selection===instrument;
  const host=$('ctStrategyRows');
  host.textContent='Reading saved revisions for this chart…';
  try{
   const data=await api('/api/workspace/strategies',undefined,ctrl.signal);
   if(!still())return;
   if(!Array.isArray(data?.items))throw Error('Invalid Strategy Vault data');
   const rows=data.items.filter(item=>item?.instrument===instrument.symbol&&typeof item.name==='string'&&
     /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(item.strategy_id)&&
     /^[a-f0-9]{64}$/.test(item.snapshot_hash));
   vaultChoice=rows;
   host.replaceChildren();
   if(!rows.length){host.textContent='No saved revision for this instrument.';return;}
   for(const row of rows.slice(0,6)){
    const card=h('article',{class:'ct-strategy-row'},h('strong',{},row.name));
    if(instrument.exchange==='INDEX'){
     card.append(h('button',{type:'button',on:{click:()=>{
      if(!still()||gbQuantPage!=='mchart'||!vaultChoice?.includes(row))return;
      showQuantPage('quant-builder');void quantBuilder.openSavedInBuilder(row);
     }}},'Review in Studio'));
    }
    host.append(card);
   }
   if(rows.length>6||data.truncated===true)host.append(h('p',{},'Open Strategy Vault for more revisions.'));
  }catch(_){if(still()){host.textContent='Saved revisions unavailable.';vaultOpen=false;}}
 }

 function selectView(next){
  view=next;for(const b of readViews)b.setAttribute('aria-pressed',String(b.dataset.ctView===view));renderChrome(true);
 }
 for(const b of readViews)b.onclick=()=>selectView(b.dataset.ctView);
 intel.addEventListener('toggle',()=>{if(intel.open)renderChrome(true);});
 function renderChrome(force=false){
  const chart=quantInstrumentChart;if(!selection||!chart)return;
  // The retained chart can reproject a timeframe synchronously without
  // another archive request. Derive its count from the active projection
  // here, not from the initially fetched timeframe or the viewport width.
  if(evidence?.source&&chart.bars.length){
   const status=selection.exchange+' · '+selection.symbol+' · '+chart.bars.length+
     (chart.replaySource?' replay observations':' loaded observations')+
     ' · '+evidence.source.replaceAll('_',' ')+' · Not live';
   if(state.textContent!==status)state.textContent=status;
  }
  const observed=chart.inspectionTime??chart.inspectionHover;
  const selectedIndex=observed===null?-1:chart.bars.findIndex(b=>b.t===observed);
  const position=selectedIndex<0?chart.bars.length-1:selectedIndex;
  const b=chart.bars[position],previous=chart.bars[position-1],reply=chart.indicatorResponse;
  // One exact displayed candle for quote, source and synchronized studies.
  // No fallback to a later timestamp or to fabricated zeroes.
  const studyIndex=reply&&b?reply.timestamps.indexOf(b.t):-1,rows=[];
  for(const [id,item] of chart.indicatorSettings){
   if(!item.enabled)continue;
   const series=reply?.indicators.get(id)?.series;
   for(const meta of item.spec.series){
    const value=studyIndex>=0?series?.[meta.id]?.[studyIndex]:null;
    rows.push([item.spec.label+(item.spec.series.length>1?' · '+meta.label:''),Number.isFinite(value)?deskChartPrice(value):null]);
   }
  }
  const principal=selection.exchange==='INDEX'?GB_HOME_INDEX_NAMES[selection.symbol]:selection.symbol;
  const pinned=selectedIndex>=0&&chart.inspectionTime===b.t;
  const stateKey=JSON.stringify([principal,selection.exchange,frame,evidence?.source,b,previous?.c,rows,view,pinned,selectedIndex>=0,!!chart.replaySource,chart.bars.length]);
  if(lastChrome===stateKey&&!force)return;
  lastChrome=stateKey;
  $('ctSymbol').textContent=principal;$('ctExchange').textContent=selection.exchange;
  $('ctPrice').textContent=b?deskChartPrice(b.c):'—';
  const change=$('ctChange'),delta=b&&previous?b.c-previous.c:null;
  change.textContent=delta!==null?(delta>=0?'+':'')+deskChartPrice(delta)+' ('+(delta>=0?'+':'')+(100*delta/previous.c).toFixed(2)+'%)':'';
  change.dataset.direction=delta===null?'':delta<0?'down':'up';
  $('ctRange').textContent=b?'O '+deskChartPrice(b.o)+' · H '+deskChartPrice(b.h)+' · L '+deskChartPrice(b.l)+' · C '+deskChartPrice(b.c):'';
  const stamp=b?(typeof frame==='number'?
    inspectTime.format(new Date(b.t))+' IST':
    new Date(b.t).toISOString().slice(0,10)+' IST'):null;
  const name=typeof frame==='number'?intraday.find(([t])=>t===frame)?.[1]:eq.find(([t])=>t===frame)?.[1];
  const context=principal+' · '+(name??'No timeframe')+(stamp?' · '+stamp:'')+
     (chart.replaySource?' · Replay':' · Stored data');
  $('ctAiContext').textContent=context;
  $('ctStrategyContext').textContent=principal+' · Saved revisions only';
  const exact=[['Open',b?deskChartPrice(b.o):null],['High',b?deskChartPrice(b.h):null],['Low',b?deskChartPrice(b.l):null],
   ['Close',b?deskChartPrice(b.c):null],['Volume',b?.v===0?'0 reported by source':b?.v??null],['Previous observed close',previous?deskChartPrice(previous.c):null]];
  const inspectionMode=pinned?'Selected candle':selectedIndex>=0?'Cursor candle':chart.replaySource?'Replay snapshot':'Market Snapshot';
  $('ctInspectStamp').textContent=inspectionMode+(stamp?' · '+stamp:'')+(evidence?.source?' · '+evidence.source.replaceAll('_',' '):'');
  $('ctInspectClear').hidden=!pinned;
  $('ctInspectFacts').replaceChildren(facts(exact.slice(0,5)));
  $('ctInspectStudyFacts').replaceChildren(facts(rows.length?rows:[['Indicators',chart.replaySource?'Unavailable in replay':'No exact evidence for this candle']]));
  if(intel.open){
   const details=$('ctEvidence');
   if(view==='snapshot')details.replaceChildren(facts(exact));
   if(view==='studies')details.replaceChildren(facts(rows.length?rows:[['Indicator values','Unavailable for the current observation']]));
   if(view==='source')details.replaceChildren(facts([['Source',evidence?.source??null],['Display observations',chart.bars.length],
    ['Inspected observation',stamp],['Data status','Archived · not live'],['Session coverage',evidence?.chart_period_quality?.[frame]?.latest_elapsed_period_available===true?'Recent completed period verified':'Not certified here']]));
  }
  updateDraw();
 }
 function fitSession(chart){
  if(!chart.masterMinutes||!chart.bars.length)return;
  const session=chart.bars.at(-1).sessionKey,lastSession=chart.bars.filter(b=>b.sessionKey===session);
  if(!lastSession.length)return;
  const elapsed=Math.floor((lastSession.at(-1).t-lastSession[0].t)/chart.step)+1;
  // Start on the latest observed trading session, not a wide section of the
  // overnight timeline. Panning and zooming retain actual timestamps/gaps.
  chart.count=Math.max(8,Math.min(plot.clientWidth<500?36:90,elapsed));
  chart.clamp();chart.requestViewRender();
 }
 function mountTimeframes(){
  const groups=selection.exchange==='INDEX'?[['Intraday',intraday],['Calendar',eq]]:[['Calendar',eq]];
  timeframe.replaceChildren(...groups.map(([label,items])=>{
   const group=document.createElement('optgroup');group.label=label;
   group.append(...items.map(([value,name])=>new Option(name,String(value))));return group;
  }));
  timeframe.disabled=false;
 }
 timeframe.onchange=()=>{
  const item=[...intraday,...eq].find(([value])=>String(value)===timeframe.value);
  if(item)void loadFrame(item[0]);
 };
 function initStudies(chart){
  if(studyInstalled||!(chart.researchInput||chart.calendarStudyInput))return;
  studyInstalled=true;
  void chart.fetchIndicatorCatalogue().then(()=>{
   if(chart!==quantInstrumentChart)return;
   if(!chart.indicatorCatalogue){studyInstalled=false;return;}
   for(const id of defaultStudies)chart.addIndicator(id);
  });
 }
 async function loadFrame(next){
  if(!selection||!(typeof next==='number'?intraday:eq).some(([v])=>v===next))return;
  const selected=selection,chart=quantInstrumentChart,read=++revision;
  const bucket=typeof next==='number'?'intraday':next;
  modeAbort?.abort();const signal=modeAbort=new AbortController();
  const still=()=>read===revision&&signal===modeAbort&&chart===quantInstrumentChart;
  quantViewState.note();
  if(typeof next==='number'&&typeof frame==='number'&&chart.masterMinutes&&cache.has('intraday')){
   frame=next;timeframe.value=String(next);chart.clearInspection();chart.setTimeframe(next);fitSession(chart);renderChrome(true);initStudies(chart);modeAbort=null;return;
  }
  frame=next;timeframe.value=String(next);evidence=null;chart.clearData();renderChrome(true);
  state.textContent='Reading stored '+(bucket==='intraday'?'minute':bucket)+' archive…';
  try{
   let data=cache.get(bucket);
   if(!data){
    if(selected.exchange==='INDEX'){
     const warm=bucket==='intraday'?await quantWarm.takeChart(selected):null;
     if(!still()||signal.signal.aborted)return;
     data=warm??await api('/api/workspace/research',{...selected,timeframe:bucket,window:bucket==='intraday'?5:120,view:'terminal'},signal.signal);
    }else{
     let result;
     try{result=await api('/api/workspace/labs/data',{kind:'stock',members:[{...selected,weight:'1'}],strategy:null},signal.signal);}
     catch(e){if(bucket!=='daily')throw e;}
     if(!still())return;
     data=result?.kind==='stock'&&result.live===false&&result.execution_eligible===false&&result.results?.length===1?result.results[0]:null;
     if(!data&&bucket==='daily'&&quantInstrumentReport?.exchange===selected.exchange&&quantInstrumentReport?.symbol===selected.symbol)
      data=quantInstrumentReport;
    }
    if(!still())return;
    if(!data||data.symbol!==selected.symbol||data.exchange!==selected.exchange||data.live!==false||data.execution_eligible!==false||
      (selected.exchange==='INDEX'?(data.timeframe!==bucket||!['legacy_gb_spot','upstox_spot'].includes(data.source)):data.source!=='stored_yahoo_daily'))
      throw Error('No matching archive receipt for this selection.');
    if(selected.exchange==='INDEX')cache.set(bucket,data);
    else for(const [f] of eq)if(f==='daily'||data.chart_receipts?.[f])cache.set(f,data);
   }
   evidence=data;
   if(typeof next==='number'){chart.enableMinuteTimeframes(next);chart.updateStoredMinutes(data);fitSession(chart);}
   else chart.updateStored(data,next);
   if(!chart.bars.length)throw Error('No verified candles for this timeframe.');
   initStudies(chart);renderChrome(true);
  }catch(e){
   if(!still())return;
   state.textContent=e.message||'The archive is unavailable.';
   renderChrome(true);
  }finally{if(still())modeAbort=null;}
 }
 function open(item,initial=null){
  if(!quantSession.account()||!quantValidInstrument(item))return;
  selection={exchange:item.exchange,symbol:item.symbol};
  index.value=selection.exchange==='INDEX'?selection.symbol:'';
  const chart=quantInstrumentChart=new DeskCandleChart(plot,{terminal:true});
  chart.count=plot.clientWidth<500?34:62;
  const exit=h('button',{type:'button',class:'ct-exit','aria-label':'Close full-screen chart',on:{click:()=>chart.expand()}},'Close full screen');
  mountTimeframes();chart.toolbar.prepend(exit,frames);chart.info.after($('ctInspection'));$('ctExpand').append(chart.expandButton);
  // Keep the mobile toolbar one row without losing or cloning chart actions.
  const tools=h('div',{id:'ctExtraTools','data-open':'false'});
  for(const b of [...chart.toolbar.children]){
   if(b!==exit&&b!==frames&&b!==chart.styleSelect&&!['−','+'].includes(b.textContent))tools.append(b);
  }
  chart.toolbar.append(tools);
  const more=h('button',{type:'button',id:'ctMoreTools','aria-controls':tools.id,'aria-expanded':'false'},'Tools');
  chart.toolbar.insertBefore(more,tools);
  more.onclick=()=>{
   const open=tools.dataset.open!=='true';tools.dataset.open=String(open);more.setAttribute('aria-expanded',String(open));
  };
  // Move the canonical chart research control and evidence, not a copy.
  const research=$('ctMinuteResearch');research.append(chart.researchToggle,chart.layers);
  chartCompanion(companionView);

  chart.onStoredViewport=bits=>{
   const report=quantInstrumentReport;
   quantPopup.viewport(!chart.replaySource&&report?.exchange===selection?.exchange&&report?.symbol===selection?.symbol?bits:null);
  };
  chart.onTerminalEvidence=()=>renderChrome();
  $('ctInspectClear').onclick=()=>{if(chart!==quantInstrumentChart)return;chart.clearInspection();chart.render();chart.plot.focus();};
  chart.plot.addEventListener('pointerdown',updateDraw);
  selectView('snapshot');
  const preferred=(selection.exchange==='INDEX'?[...intraday,...eq]:eq).find(([v])=>String(v)===initial)?.[0];
  void loadFrame(preferred??(selection.exchange==='INDEX'?900:'daily'));
 }
 function context(){
  if(!selection||!evidence?.instrument?.id||selection.exchange==='INDEX'||
    evidence.exchange!==selection.exchange||evidence.symbol!==selection.symbol||
    quantInstrumentChart?.replaySource||!quantInstrumentChart?.bars.length)return null;
  return {exchange:selection.exchange,symbol:selection.symbol};
 }
 const matches=item=>!!(quantInstrumentChart&&selection&&item&&selection.exchange===item.exchange&&selection.symbol===item.symbol);
 function restore(item){
  const chart=quantInstrumentChart;
  if(!matches(item))return false;
  if(chart.bars.length){chart.requestViewRender();renderChrome();}
  else if(frame!==null&&!modeAbort)void loadFrame(frame);
  return true;
 }
 return {reset,open,context,restore,matches,checkpoint:()=>selection&&frame!==null?{...selection,frame:String(frame)}:null};
})();

function clearQuantChart(){
 quantPopup.viewport(null);quantChartTerminal.reset();quantInstrumentChart?.dispose();quantInstrumentChart=null;$('#quantChartPlot').replaceChildren();
}
function clearQuantInstrument(clearSelection=true){
 ++quantInstrumentRev;quantInstrumentReport=null;
 if(clearSelection||!quantChartTerminal.matches(quantSelectedInstrument))clearQuantChart();
 for(const id of ['quantChartOpen','quantSwingOpen','quantLongOpen','quantFundOpen'])$('#'+id).disabled=true;$('#quantInstrumentData').replaceChildren();
 $('#quantInstrumentStatus').textContent='';
 if(clearSelection){quantSelectedInstrument=null;$('#quantInstrumentTitle').textContent='';}
}
// A renderer eviction can restore only navigation chrome, not a private view.
const quantRestorablePages=new Set(['scan','mchart','intel','fund','quant-labs','quant-analysis',
 'quant-builder','res','pre','paper','pf','pfa','alerts','settings']);
function rememberQuantPage(page){
 try{
  const state=history.state&&typeof history.state==='object'?{...history.state}:{};
  const next=page==='profile'?'profile':quantRestorablePages.has(page)?page:null;
  if((state.gbProfile===true?'profile':state.gbPage??null)===next)return;
  delete state.gbProfile;delete state.gbPage;
  if(next==='profile')state.gbProfile=true;
  else if(next)state.gbPage=next;
  history.replaceState(state,'');
 }catch(_){}
}
function rememberedQuantPage(){
 const page=history.state?.gbPage;
 return history.state?.gbProfile===true?'profile':quantRestorablePages.has(page)?page:'home';
}
function quantValidViewCheckpoint(s){
 if(!s||!Number.isSafeInteger(s.revision)||s.revision<0||!(s.page==='home'||s.page==='profile'||quantRestorablePages.has(s.page)))return false;
 if(s.chart===null)return true;
 return quantValidInstrument(s.chart)&&typeof s.chart.frame==='string'&&
  (['daily','weekly','monthly'].includes(s.chart.frame)||
   s.chart.exchange==='INDEX'&&[60,180,300,600,900,1800,3600].some(t=>String(t)===s.chart.frame));
}
let quantChartRestoreHint=null;
const checkpointChart=c=>c?{exchange:c.exchange,symbol:c.symbol,frame:c.frame}:null;
const quantViewState=(()=>{
 let principal=null,revision=null,signature='',generation=0,timer=null,writing=false,queued=false;
 const state=()=>({
  page:gbQuantPage==='home'||gbQuantPage==='profile'||quantRestorablePages.has(gbQuantPage)?gbQuantPage:'home',
  chart:checkpointChart(quantChartTerminal.checkpoint()??quantChartRestoreHint)
 });
 function bind(owner,saved){
  if(principal!==owner||!owner){generation++;clearTimeout(timer);timer=null;writing=queued=false;}
  principal=owner;
  revision=owner&&quantValidViewCheckpoint(saved)?saved.revision:null;
  signature=revision===null?'':JSON.stringify({page:saved.page,chart:checkpointChart(saved.chart)});
  return revision===null?null:saved;
 }
 async function save(){
  if(!GB_VIEW_DEVICE_KEY||!principal||revision===null||document.hidden||quantSession.account()!==principal)return;
  if(writing){queued=true;return;}
  const value=state(),key=JSON.stringify(value);
  if(key===signature)return;
  const gen=generation,rev=revision;
  writing=true;
  try{
   const reply=await quantSession.request('/api/workspace/quant-lab/view-state',{revision:rev,...value});
   if(gen!==generation||!quantValidViewCheckpoint(reply)||![rev,rev+1].includes(reply.revision)||
      JSON.stringify({page:reply.page,chart:checkpointChart(reply.chart)})!==key)return;
   revision=reply.revision;signature=key;
  }catch(e){
   // A simultaneous update in another tab must not be overwritten.
   if(gen===generation&&e.message==='stale_or_missing')revision=null;
  }finally{if(gen===generation){writing=false;if(queued){queued=false;note();}}}
 }
 function note(){clearTimeout(timer);timer=setTimeout(()=>{void save();},650);}
 return {bind,note};
})();
function showQuantPage(page,loadLibrary=false,enteredWithRevision=false){
 if(!Object.hasOwn(quantPages,page))return;
 const changed=gbQuantPage!==page;
 if(gbQuantPage==='mchart'&&page!=='mchart'){
  quantInstrumentChart?.stopLiveMotion();
  if(quantInstrumentChart?.replayTimer!=null)quantInstrumentChart.toggleReplay();
 }
 gbQuantPage=page;rememberQuantPage(page);
 if(changed)quantSearch.dismiss();
 for(const id of Object.keys(quantPages))$('#t-'+id).hidden=page!==id;
 quantResearch.show(page);if(!enteredWithRevision||page!=='res')quantBuilder.show(page);
 quantLibrary.show(page);if(!enteredWithRevision||page!=='paper')quantPaper.show(page);quantAccount.show(page);quantPortfolio.show(page);quantPortfolioAnalytics.show(page);quantMarket.show(page);quantData.show(page);quantAlerts.show(page);quantPopup.render();
 const preview=$('#quantPopupEvidence');preview.replaceChildren();preview.hidden=true;
 quantNavigation.show(page);
 if(page==='home')void loadQuantDashboard();
 if(changed)window.scrollTo({top:0,behavior:'instant'});
 if(page==='scan'&&loadLibrary)quantResearch.refresh();
 quantViewState.note();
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
 wire(global,()=>['NSE','BSE'],item=>gbQuantPage==='mchart'?selectQuantChartInstrument(item):openQuantInstrument(item),{global:true});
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
  quantResearch.speed(host,data.metrics?.observed_speed,'Instrument speed · stored closes');
  for(const id of ['quantChartOpen','quantSwingOpen','quantLongOpen'])$('#'+id).disabled=false;
 }catch(e){if(rev===quantInstrumentRev)status.textContent=e.message;}
}
function selectQuantChartInstrument(item){
 if(!quantSession.account()||!quantValidInstrument(item))return;
 if(quantSelectedInstrument?.exchange!==item.exchange||quantSelectedInstrument?.symbol!==item.symbol){
  ++quantInstrumentRev;quantInstrumentReport=null;
 }
 quantSelectedInstrument={exchange:item.exchange,symbol:item.symbol};
 openQuantChart();
}
function openQuantChart(){
 const selection=quantSelectedInstrument||{exchange:'INDEX',symbol:'N50'};
 showQuantPage('mchart');
 if(quantChartTerminal.restore(selection))return;
 clearQuantChart();
 const hint=quantChartRestoreHint;
 const frame=hint?.exchange===selection.exchange&&hint.symbol===selection.symbol?hint.frame:null;
 quantChartRestoreHint=null;
 quantChartTerminal.open(selection,frame);
}
function openQuantAnalysis(item,frame,fromTerminal=false){
 if(!quantValidInstrument(item)||!(['daily','weekly','monthly'].includes(frame)||frame==='intraday'&&item.exchange==='INDEX'))return;
 showQuantPage('quant-analysis');quantResearch.analyze(item,frame,fromTerminal);
}
$('#quantChartOpen').onclick=openQuantChart;
$('#quantSwingOpen').onclick=()=>openQuantAnalysis(quantSelectedInstrument,'daily');
$('#quantLongOpen').onclick=()=>openQuantAnalysis(quantSelectedInstrument,'weekly');
$('#quantPfaPortfolio').onclick=()=>showQuantPage('pf');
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
 resetQuantDashboard();quantNavigation.enable(false);$('#quantCopilot').hidden=true;$('#t-home').hidden=false;$('#quantSignOut').hidden=!logoutUnconfirmed;
 for(const tab of Object.keys(quantPages))if(tab!=='home')$('#t-'+tab).hidden=true;
 quantWarm.stop();quantSession.suspend();quantBuilder.suspend();clearQuantChart();
 quantResearch.suspend();quantResearch.show(null);quantPaper.show(null);quantAccount.show(null);quantPortfolio.show(null);quantPortfolioAnalytics.show(null);quantMarket.show(null);quantData.show(null);quantAlerts.show(null);quantPopup.stop();
 $('#quantPopupEvidence').replaceChildren();$('#quantPopupEvidence').hidden=true;
}
function clearStoredAccount(){
 quantFloatingAi.reset();quantPopup.stop(true);quantSession.enable(null);quantResearch.enable(null);quantBuilder.bind(null);quantLibrary.bind(null);quantPaper.bind(null);quantAccount.bind(null);quantPortfolio.bind(null);
 clearQuantInstrument();quantViewState.bind(null,null);quantChartRestoreHint=null;quantIndexSnapshot=null;gbQuantPage='home';rememberQuantPage('home');$('#dinfo').replaceChildren();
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
 const changedAccount=snapshot.uid!==quantSession.account();
 const checkpoint=quantViewState.bind(snapshot.uid,snapshot.viewState);
 if(changedAccount){
  clearQuantInstrument();
  const local=expected===null?rememberedQuantPage():'home';
  gbQuantPage=local==='home'?(checkpoint?.page??'home'):local;
  quantChartRestoreHint=checkpoint?.chart??null;
  if(quantChartRestoreHint)quantSelectedInstrument={exchange:quantChartRestoreHint.exchange,symbol:quantChartRestoreHint.symbol};
 }
 quantIndexSnapshot=snapshot.rows;
 quantSession.enable(snapshot.uid,snapshot.role);quantResearch.enable(snapshot.uid);quantBuilder.bind(snapshot.uid);quantLibrary.bind(snapshot.uid);quantPaper.bind(snapshot.uid);quantAccount.bind(snapshot);quantPortfolio.bind(snapshot.uid);$('#quantCopilot').hidden=false;quantPopup.bind(snapshot.uid);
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
// Keep the signed-in surface and its existing scroll, chart and draft in place.
// The privacy curtain must stay up until the same principal and role are proven.
// It applies to foreground resume and back/forward cache restoration alike.
const profileCurtain=$('#quantProfileResume'),profileRetry=$('#quantProfileResumeRetry');
document.body.append(profileCurtain);
let quantPause=null;
const inertBefore=new Map();
function quantSessionShield(on){
 if(on){
  for(const element of document.body.children){
   if(element===profileCurtain||inertBefore.has(element))continue;
   inertBefore.set(element,element.inert);element.inert=true;
  }
 }else{
  for(const [element,inert] of inertBefore)element.inert=inert;
  inertBefore.clear();
 }
 document.body.classList.toggle('qp-session-paused',on);profileCurtain.hidden=!on;
}
function pauseQuantView(){
 if(quantPause){
  if(document.hidden){quantPause.check?.abort();quantPause.check=null;}
  return true;
 }
 const uid=quantSession.account(),role=quantSession.role(),page=gbQuantPage;
 if(!uid||!role||!Object.hasOwn(quantPages,page)||$('#t-'+page).hidden||authBusy||mustSignIn||logoutUnconfirmed)return false;
 gbHomeGeneration++;quantSession.suspend();quantWarm.stop();
 if(page==='home'&&gbDashboard?.request){gbDashboard.request.abort();gbDashboard.request=null;}
 const refresh=page==='profile'?quantAccount.pauseProfile():
  page==='pf'||page==='pfa'?quantBrokerPortfolio.pause():null;
 $('#quantResumeSurface').textContent=page==='profile'?'Broker Connections':quantPages[page][1];
 $('#quantProfileResumeStatus').textContent='Checking your session…';profileRetry.hidden=true;
 quantPause={uid,role,page,at:Date.now(),refresh,check:null};
 quantSessionShield(true);
 return true;
}
async function resumeQuantView(){
 const saved=quantPause;
 if(!saved||document.hidden||saved.check)return;
 const check=new AbortController();saved.check=check;
 const active=()=>saved===quantPause&&!document.hidden&&saved.check===check&&!check.signal.aborted;
 $('#quantProfileResumeStatus').textContent='Checking your session…';profileRetry.hidden=true;
 const deadline=setTimeout(()=>check.abort(),10000);
 try{
  const r=await fetch('/api/auth/me',
   {method:'GET',credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',signal:check.signal});
  if(!active())return;
  let snapshot=null;
  if(r.ok)snapshot=await r.json();
  else if(r.status!==401)throw Error('Session check unavailable');
  if(!active())return;
  if(!snapshot||snapshot.uid!==saved.uid||snapshot.role!==saved.role){
   quantPause=null;clearQuantSession('সেশন বদলেছে। আবার সাইন ইন করো।');quantSessionShield(false);return;
  }
  quantSession.enable(saved.uid,saved.role);
  quantPause=null;
  if(saved.page==='profile')quantAccount.resumeProfile(saved.refresh,Date.now()-saved.at>180000);
  else if(saved.page==='pf'||saved.page==='pfa')quantBrokerPortfolio.resume(saved.refresh);
  quantSessionShield(false);
  if(saved.page==='home'&&!gbDashboard?.loaded)void loadQuantDashboard();
  quantViewState.note();
 }catch(_){if(saved===quantPause&&saved.check===check&&!document.hidden){
  $('#quantProfileResumeStatus').textContent='Connection unavailable. This account view stays locked until the session can be checked.';
  profileRetry.hidden=false;
 }}finally{clearTimeout(deadline);if(saved.check===check)saved.check=null;}
}
profileRetry.onclick=()=>void resumeQuantView();
window.addEventListener('online',()=>{if(quantPause&&!document.hidden)void resumeQuantView();});
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){
  if(pauseQuantView())return;
  gbHomeGeneration++;
  if(!logoutUnconfirmed){authAttempt++;setAuthBusy(false);$('#t-home').replaceChildren();}
  suspendQuantSession();showQuantAuth(false);$('#dinfo').replaceChildren();
 }else if(quantPause)void resumeQuantView();
 else bootQuantShell();
});
window.addEventListener('pagehide',e=>{if(e.persisted)pauseQuantView();});
window.addEventListener('pageshow',e=>{
 if(!e.persisted)return;
 if(pauseQuantView())void resumeQuantView();
 else bootQuantShell();
});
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
    js+="\n"+CHART_JS+RESEARCH_CLOSE_CHART_JS+decorate_managed_builder(builder_javascript(managed=True))+"\n"+HOME_JS+BLUEPRINT_MARKET_JS
    # Context-only destination, intentionally excluded from the primary menu.
    page_registry["stock"] = ["Instrument", "Instrument Home", "stock"]
    page_registry["data"] = ["Data", "Archive coverage", "data"]
    js+="\nconst quantPages=Object.freeze("+json.dumps(page_registry)+");\n"+BLUEPRINT_SHELL_JS+SCAN_BRIDGE_JS+BLUEPRINT_CAPITAL_JS+BLUEPRINT_STRATEGY_JS
    if "</script" in js.lower():
        raise RuntimeError("Unexpected script element terminator in native assets")
    css+="\n#bellbtn,#fsbtn,#avatar,.bar{display:none!important}"
    css+=RESEARCH_CSS+CHART_CSS+BUILDER_CSS+AI_CSS+"""
#auth[hidden],#quantSignOut[hidden],#quantNav[hidden],#t-home[hidden],#t-scan[hidden],#t-stock[hidden],#t-mchart[hidden],#t-quant-labs[hidden],#t-quant-analysis[hidden],#t-quant-builder[hidden],#t-res[hidden],#t-pre[hidden],#t-paper[hidden],#t-profile[hidden],#t-settings[hidden],#t-pf[hidden],#t-pfa[hidden],#t-intel[hidden],#quantAdmin[hidden],#quantAdmin [hidden],#quantRunEvidence[hidden],#t-scan #workspace[hidden]{display:none!important}
#side[hidden],#bnav[hidden],#menubtn[hidden],#gbQuickBar[hidden],#drawer:not([open]){display:none!important}
.qd-terminal{--qd-bg:#11161a;--qd-border:#2a363a;--qd-muted:#a3b2b9;--qd-up:#44e09c;--qd-down:#ff7782;--qd-chart:#63d3ef;--qd-warm:#f2bd6b;color:#e6edf0;min-width:0;font-variant-numeric:tabular-nums}
.qd-heading,.qd-panel-head,.qd-row,.qd-breadth{display:flex;align-items:center;justify-content:space-between;gap:.65rem;min-width:0}
.qd-heading{padding:.5rem 0 .8rem}.qd-heading h2,.qd-panel-head h3{margin:.1rem 0;font-size:1.13rem;letter-spacing:-.02em}
.qd-heading h2{font-size:1.42rem}.qd-kicker,.qd-panel-head>small,.qd-source{font-size:.68rem;color:var(--qd-warm);letter-spacing:.07em}
.qd-source{padding:.35rem .55rem;border:1px solid #6b522f;border-radius:4px;white-space:nowrap}
.qd-quotes,.qd-layout,.qd-movers-grid{display:grid;gap:1px;background:var(--qd-border);border:1px solid var(--qd-border)}
.qd-quotes{grid-template-columns:repeat(4,minmax(0,1fr));border-radius:5px;overflow:hidden;margin-bottom:.65rem}
.qd-quote{display:grid;min-width:0;padding:.48rem .65rem;background:var(--qd-bg);gap:.11rem}
.qd-quote b,.qd-row b{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:.86rem}
.qd-quote small,.qd-row small,.qd-muted{font-size:.72rem;color:var(--qd-muted)}
.qd-quote button,.qd-row button{font-size:.78rem;overflow-wrap:anywhere;justify-self:start;text-align:left}
.qd-layout{grid-template-columns:minmax(0,2.2fr) minmax(16rem,1fr);border-radius:5px;overflow:hidden}
.qd-rail,.qd-panel{min-width:0;background:var(--qd-bg)}.qd-panel{min-height:0;padding:.62rem}
.qd-rail{display:grid;align-content:start;gap:1px}.qd-watch{border-bottom:1px solid var(--qd-border)}
.qd-panel-head{min-height:2.4rem;padding-bottom:.4rem;border-bottom:1px solid var(--qd-border)}
.qd-chart-tools{display:flex;flex-wrap:wrap;gap:.3rem;justify-content:flex-end}
.qd-chart-tools select,.qd-action{width:auto;min-width:0;max-width:100%;min-height:36px;color:#e0edf1;background:#19262b;border:1px solid #35494e;border-radius:4px;padding:.2rem .45rem;font-size:.73rem}
.qd-chart-tools :focus-visible,.qd-quote :focus-visible,.qd-row :focus-visible{outline:2px solid var(--qd-chart);outline-offset:1px}
.qd-chart-body{display:grid;align-items:center;min-height:12rem;overflow:hidden;background:#0b1114;margin-top:.45rem;border:1px solid #253137;border-radius:4px}
.qd-plot{display:block;width:100%;height:auto;--q-line:var(--qd-chart)}
.qd-plot.down{--q-line:var(--qd-down)}.qd-area{fill:var(--q-line);opacity:.13}
.qd-gridline{stroke:#243137;stroke-width:1}.qd-line{fill:none;stroke:var(--q-line);stroke-width:2;stroke-linejoin:round}
.qd-tip{fill:var(--q-line)}.qd-axis{font-family:ui-monospace,monospace;font-size:13px;fill:var(--qd-muted)}
.qd-chart-empty,.qd-cutoff{margin:.45rem .5rem;color:var(--qd-muted);font-size:.76rem}
.qd-row{padding:.31rem 0;border-bottom:1px solid #253137}.qd-breadth{margin:.38rem 0;font:600 .74rem ui-monospace,monospace}
.qd-up{color:var(--qd-up)}.qd-down{color:var(--qd-down)}.qd-panel meter{width:100%;height:.55rem;accent-color:var(--qd-up)}
.qd-movers-grid{grid-template-columns:1fr 1fr;margin-top:.35rem}
.qd-movers{min-width:0;background:var(--qd-bg);padding:0 .3rem}.qd-movers h4{font-size:.7rem;margin:.35rem 0}
@media(max-width:1050px){.qd-layout{grid-template-columns:1fr}.qd-rail{grid-template-columns:1fr 1.5fr}}
@media(max-width:600px){.qd-rail{grid-template-columns:1fr}.qd-quotes{grid-template-columns:repeat(2,minmax(0,1fr))}.qd-panel-head{flex-wrap:wrap}.qd-plot{min-height:10rem}.qd-axis{font-size:18px}.qd-chart-tools select,.qd-action{min-height:44px}.qd-chart-body{min-height:10.5rem}}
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
/* Account hub, deliberately neutral and compact. */
#t-profile{--qp-panel:#10171b;--qp-edge:#2a383d;--qp-muted:#aab9bf;--qp-text:#edf3f6;min-width:0;width:min(100%,62rem);margin-inline:auto;color:var(--qp-text)}
#t-profile [hidden],#quantProfileResume[hidden]{display:none!important}
#t-profile .qp-heading{display:flex;justify-content:space-between;align-items:center;gap:.85rem;margin:.8rem 0 1.1rem;flex-wrap:wrap}
#t-profile .qp-heading h2{margin:.18rem 0 0;font-size:clamp(1.4rem,3.2vw,1.95rem);letter-spacing:-.04em;line-height:1.13}
#t-profile .qp-eyebrow{color:#8acdaf;font-size:.66rem;font-weight:760;letter-spacing:.13em;margin:0}
#t-profile .qp-identity{display:flex;align-items:center;gap:.55rem;min-width:0;color:var(--qp-muted);font-size:.82rem}
#t-profile .qp-identity strong{color:var(--qp-text);overflow-wrap:anywhere}
#t-profile .qp-identity span{border:1px solid var(--qp-edge);border-radius:999px;padding:.2rem .55rem;text-transform:capitalize}
#t-profile .qp-panel{background:var(--qp-panel);border:1px solid var(--qp-edge);border-radius:12px;padding:clamp(.75rem,2vw,1.2rem);margin:0 0 .85rem;min-width:0}
#t-profile .qp-panel-head{display:flex;align-items:center;justify-content:space-between;gap:.65rem;flex-wrap:wrap}
#t-profile :is(h3,h4){margin:0;font-size:1.04rem;letter-spacing:-.015em}
#t-profile :is(.qp-panel-head p,.qp-routing>p){margin:.2rem 0;color:var(--qp-muted);font-size:.84rem;line-height:1.4}
#t-profile :is(.qp-secondary,.qp-actions .btn,.qp-setup>.btn){min-height:44px;border-radius:8px;margin:0;padding:.45rem .85rem;font-size:.86rem}
#t-profile .qp-secondary{background:#172229;border-color:#3b4b52}
#quantBrokerRows:not(:empty){display:grid;gap:.5rem;margin-top:.8rem}
#quantBrokerRows article{background:#0d1418;border:1px solid var(--qp-edge);border-radius:8px;padding:.7rem .8rem;min-width:0;overflow-wrap:anywhere}
#quantBrokerRows article p{margin:.3rem 0 .5rem;color:var(--qp-muted);font-size:.84rem}
#t-profile summary{list-style:none;cursor:pointer}
#t-profile summary::-webkit-details-marker{display:none}
#t-profile summary:focus-visible{outline:2px solid #00c8ff;outline-offset:3px}
#t-profile .qp-connect{margin-top:.85rem;border:1px solid #315145;border-radius:10px;background:#0c1817}
#t-profile .qp-connect summary{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:.7rem;padding:.7rem .8rem;min-height:56px}
#t-profile .qp-connect summary strong{display:block;color:#a7f2c9;font-size:.98rem}
#t-profile .qp-connect small,#t-profile label small{display:block;color:var(--qp-muted);font-size:.78rem;line-height:1.4;font-weight:400}
#t-profile .qp-plus{display:grid;place-items:center;width:36px;height:36px;color:#91f2bf;background:#15382c;border-radius:8px;font-size:1.4rem}
#t-profile .qp-chevron{width:.47rem;height:.47rem;border:solid #8acdaf;border-width:0 2px 2px 0;transform:rotate(45deg);margin:.2rem}
#t-profile .qp-connect[open] .qp-chevron{transform:rotate(225deg)}
#t-profile .qp-connect form{padding:.85rem;border-top:1px solid #253c36}
#quantEnrollAuthStep:not([hidden])+#quantEnrollDetailsStep:not([hidden]){margin-top:.85rem}
#t-profile fieldset{border:0;padding:0;margin:0;min-inline-size:0}
#t-profile .qp-setup{display:grid;gap:.8rem;align-items:start}
#t-profile .qp-setup>.btn{justify-self:start}
#t-profile .qp-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.8rem 1rem;min-width:0}
#t-profile label{display:grid;gap:.35rem;min-width:0;color:var(--qp-text);font-size:.86rem;font-weight:650;line-height:1.3}
#t-profile label :is(input,select){width:100%;max-width:100%;min-width:0;min-height:46px;margin:0;padding:.5rem .6rem;box-sizing:border-box;border-radius:8px;font-size:1rem}
#t-profile .qp-actions{display:flex;flex-wrap:wrap;gap:.55rem}
#t-profile .qp-authenticator{display:grid;gap:.55rem;align-items:center;grid-template-columns:minmax(0,1fr) auto;border:1px solid #315145;background:#111f1e;padding:.68rem;border-radius:8px}
#t-profile .qp-authenticator strong{font-size:.9rem}
#quantTotpResult{grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:.5rem;border-top:1px solid #315145;padding-top:.55rem}
#quantTotpCode{color:#9af4c7;font:800 1.55rem ui-monospace,monospace;letter-spacing:.22em}
#quantTotpCountdown{color:#b9c8ce;font-size:.82rem}
#quantTotpStatus{grid-column:1/-1;margin:0}
@media(max-width:520px){#t-profile .qp-authenticator{grid-template-columns:minmax(0,1fr)}#quantTotpShow{justify-self:start}}
#t-profile .qp-status{font-size:.86rem;line-height:1.4;color:#a5dfc5}
#t-profile .qp-status:empty{display:none}
#quantBrokerEnrollStatus{margin:.2rem .85rem .85rem}
#t-profile .qp-routing>summary{font-size:.96rem;font-weight:700}
#t-profile .qp-routing form{margin-top:.75rem}
#quantProfileResume:not([hidden]){display:grid;place-items:center;position:fixed;inset:0;z-index:2147483646;background:#090b0d;color:#edf3f6;padding:1rem;text-align:center}
#quantProfileResume>div{width:min(100%,25rem);border:1px solid #33434b;background:#10171b;border-radius:12px;padding:1.25rem}
body.qp-session-paused>:not(#quantProfileResume),body.qp-session-paused dialog,body.qp-session-paused dialog::backdrop{visibility:hidden!important}
body.quant-compact-nav.quant-signed-in main{margin-inline:0;min-width:0}
body.quant-compact-nav.quant-signed-in header.top{height:auto;min-height:52px;flex-wrap:wrap}
body.quant-compact-nav.quant-signed-in header.top #tick{display:none!important}
body.quant-compact-nav.quant-signed-in header.top #menubtn:not([hidden]){display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px}
body.quant-compact-nav.quant-signed-in header.top .brand{display:flex;flex:1 1 0;min-width:0}
body.quant-compact-nav.quant-signed-in header.top .gsearch:not([hidden]){flex:0 0 100%}
/* The legacy desktop nav selector also matches this nav at 900–1100px.
   Compact mode owns the complete bottom-bar geometry, not just display. */
body.quant-compact-nav.quant-signed-in:not(.quant-chart-focus) #bnav:not([hidden]){
 position:fixed;inset:auto 8px calc(8px + env(safe-area-inset-bottom)) 8px;width:auto;height:58px;
 display:grid;grid-template-columns:repeat(5,minmax(0,1fr));grid-auto-flow:column;align-items:stretch;
 padding:0 3px;gap:0;border-radius:18px;overflow:hidden;z-index:40;box-sizing:border-box;backdrop-filter:none
}
body.quant-compact-nav.quant-signed-in #bnav>button{
 display:flex;flex-direction:column;justify-content:center;align-items:center;gap:2px;position:relative;
 width:auto;min-width:0;min-height:44px;margin:0;padding:0 2px;line-height:1.1;font-size:clamp(9px,2.5vw,12px);
 white-space:nowrap;touch-action:manipulation
}
body.quant-compact-nav.quant-signed-in #bnav>button svg{width:21px;height:21px}
/* Keep the last page action scrollable above both the pinned bar and the
   existing GB AI alert; the narrower legacy layout reserved 200px. */
body.quant-compact-nav.quant-signed-in:not(.quant-chart-focus) main{padding-bottom:calc(216px + env(safe-area-inset-bottom))}
body.quant-compact-nav.quant-signed-in:not(.quant-chart-focus) #quantCopilot #gbLauncher{bottom:calc(76px + env(safe-area-inset-bottom))}
body.quant-compact-nav #t-profile .qp-fields{grid-template-columns:minmax(0,1fr)}
@media(max-width:520px){
 #t-profile .qp-actions .btn.p{flex:1 1 auto}
 #t-profile .qp-heading{margin-top:.55rem}
}
/* Settings: a short, responsive control centre. Keep existing actions and role fences. */
#t-settings{--qs-bg:#10171b;--qs-border:#2a393f;--qs-muted:#aab9bf;color:#edf3f6;width:min(100%,66rem);min-width:0;margin-inline:auto}
#t-settings [hidden]{display:none!important}
#t-settings .qs-heading{display:flex;align-items:center;justify-content:space-between;gap:.65rem;margin:.85rem 0 1rem}
#t-settings .qs-heading h2{margin:.13rem 0 0;color:#edf3f6;font-size:clamp(1.45rem,3vw,2.15rem);letter-spacing:-.045em;line-height:1.1}
#t-settings .qs-kicker{margin:0;color:#83c9a8;font-size:.66rem;letter-spacing:.15em;font-weight:780}
#t-settings .qs-chip{display:inline-block;flex:none;margin:0;padding:.25rem .58rem;border-radius:999px;border:1px solid #3a4b50;color:#bdcbd0;font-size:.73rem;text-transform:capitalize}
#t-settings .qs-chip:empty{display:none}
#t-settings .qs-row,#t-settings .qs-panel{min-width:0;border:1px solid var(--qs-border);border-radius:12px;background:var(--qs-bg);margin:0 0 .78rem;padding:clamp(.75rem,1.6vw,1.05rem)}
#t-settings .qs-row,#t-settings .qs-headline{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.55rem .8rem}
#t-settings :is(.qs-row p,.qs-headline p,.qs-sub-panel p){margin:.27rem 0;color:var(--qs-muted);font-size:.85rem;line-height:1.4}
#t-settings :is(h3,h4){margin:0;font-size:1.02rem}
#t-settings .qs-secondary,#t-settings .qs-actions .btn,#t-settings form button{margin:0;min-height:44px;border-radius:8px;padding:.38rem .72rem;font-size:.83rem}
#t-settings .qs-secondary{background:#162228;border-color:#3b4c54}
#t-settings .qs-secondary span{margin-inline-start:.22rem;font-size:1rem}
#t-settings .qs-panel.qs-admin{padding:0}
#t-settings summary{cursor:pointer}
#t-settings .qs-admin>summary{list-style:none;display:flex;align-items:center;justify-content:space-between;gap:.6rem;padding:.85rem 1rem;min-height:57px}
#t-settings .qs-admin>summary::-webkit-details-marker{display:none}
#t-settings .qs-admin>summary strong{display:block;color:#f0c37c;font-size:1.02rem}
#t-settings .qs-admin>summary small{display:block;margin-top:.23rem;color:var(--qs-muted);font-size:.78rem}
#t-settings .qs-admin>summary .qs-chip{color:#edc17e;border-color:#584b34}
#t-settings .qs-admin-inner{padding:.75rem min(2vw,1rem) 1rem;border-top:1px solid var(--qs-border)}
#t-settings .qs-admin-nav{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.35rem;margin:0 0 .85rem}
#t-settings .qs-admin-nav button{min-height:44px;border:1px solid #33454c;padding:.3rem .24rem;margin:0;border-radius:7px;background:#121d23;color:#cedde3;line-height:1.2;white-space:normal}
#t-settings .qs-admin-nav button[aria-pressed=true]{border-color:#3d9b71;background:#17392d;color:#aaf4ce}
#t-settings .qs-evidence,#t-settings .qs-health-grid>*{border:1px solid var(--qs-border);border-radius:8px;background:#0d1419;padding:.61rem .7rem;color:#cedde3;font-size:.82rem;line-height:1.4;min-width:0;overflow-wrap:anywhere}
#t-settings .qs-evidence:empty,#t-settings .qs-health-grid>*:empty{display:none}
#t-settings .qs-evidence p,#t-settings .qs-health-grid p{margin:.35rem 0}
#t-settings .qs-health-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.55rem}
#t-settings .qs-sub-panel{margin:.64rem 0 0;padding:.62rem .7rem;border:1px solid var(--qs-border);border-radius:8px;min-width:0}
#t-settings .qs-sub-panel>summary{font-weight:680}
#t-settings .qs-actions{display:flex;flex-wrap:wrap;gap:.45rem}
#t-settings #quantInviteForm{margin:.65rem 0;display:grid;gap:.64rem;grid-template-columns:repeat(2,minmax(0,1fr))}
#t-settings #quantInviteForm label{display:grid;min-width:0;gap:.35rem}
#t-settings #quantInviteForm :is(input,select){width:100%;min-width:0;min-height:44px;font-size:1rem}
#t-settings #quantInviteForm button{grid-column:1/-1;justify-self:start}
#t-settings #quantInviteCode{overflow-wrap:anywhere}
#t-settings #gbPopupSettings fieldset{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.45rem;border:0;min-inline-size:0;margin:.7rem 0 .3rem;padding:0}
#t-settings #gbPopupSettings legend{padding:0;margin:0 0 .35rem;color:#93aaa9;font-size:.76rem}
#t-settings #gbPopupSettings label{display:flex;gap:.58rem;align-items:center;border:1px solid var(--qs-border);border-radius:8px;padding:.45rem .6rem;min-height:44px;min-width:0;font-size:.86rem;line-height:1.35}
#t-settings #gbPopupSettings input[type=checkbox]{flex:none;width:1.14rem;height:1.14rem;accent-color:#35dc94}
#t-settings #gbPopupSettings button{grid-column:1/-1;justify-self:start;background:#12633f;border:1px solid #329e6c;color:white}
#t-settings #gbPopupSettings>p{color:var(--qs-muted);font-size:.8rem;line-height:1.45;margin:.46rem 0 0}
#t-settings #gbPopupSettingsStatus:empty{display:none}
#t-settings :is(button,summary):focus-visible{outline:2px solid #00c8ff;outline-offset:2px}
@media(max-width:580px){
 #t-settings :is(.qs-health-grid,#quantInviteForm,#gbPopupSettings fieldset){grid-template-columns:minmax(0,1fr)}
 #t-settings .qs-admin-inner{padding-inline:.6rem}
}
#quantOwnerAccess{padding:1rem;background:#111b1f}
#quantOwnerAccess[hidden],#quantOwnerAccess [hidden]{display:none!important}
#quantOwnerAccessForm>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:.8rem;margin:.6rem 0}
#quantOwnerAccessForm label{display:grid;min-width:0;gap:.32rem}
#quantOwnerAccessForm input{box-sizing:border-box;width:100%;min-height:44px;font-size:1rem}
#quantOwnerAccessRef{font:700 1rem ui-monospace,monospace;color:#93e9b8;user-select:all}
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
    template=template.replace('<section id="t-mchart" hidden></section>',CHART_TERMINAL_HTML,1)
    marker='<section id="t-stock" aria-label="Instrument Home" hidden>'
    template=template.replace(marker,
        '<section id="t-quant-labs" aria-label="Research Workspace" hidden><h2>Research Workspace</h2>'
        '<p>Uses stored inputs. Broker-backed history and depth are not connected in this test.</p>'+
        WORKSPACE_HTML+'</section>'
        '<section id="t-quant-analysis" aria-label="Instrument AI Analysis" hidden>'
        '<h2>Instrument AI Analysis</h2><p>Stored research evidence, not live signals or forecast accuracy.</p>'+
        '<article id="quantPopupEvidence" class="card" tabindex="-1" hidden></article>'+
        INSTRUMENT_ANALYSIS_HTML+'</section>'+DETAIL_HTML+marker,1)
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
        '<h2>Market Dynamics</h2><p>Stored market observations open automatically. Refresh only rereads the server.</p>'
        '<button class="btn" id="quantMarketRefresh" type="button">Refresh market view</button>'
        '<p id="quantMarketStatus" role="status"></p><div id="quantMarketOutput"></div>'
        '<section class="card"><h3>Other source coverage</h3>'
        '<p>Foreign indices, commodities, sector classifications, institutional flows and economic events are not wired to this verified view.</p>'
        '<p>Use GB AI for an explicit company-headline lookup. It is not a preloaded news archive.</p></section></section>',1)
    slot='<section id="t-pf" hidden></section>'
    if template.count(slot)!=1:
        raise RuntimeError("Original Portfolio slot changed")
    template=template.replace(slot,'<section id="t-pf" aria-label="Portfolio" hidden>'
        '<p id="quantPortfolioNotice" role="status"></p>'+BROKER_PORTFOLIO_HTML+'<div id="quantManualPortfolio" hidden>'+PORTFOLIO_HEADER+PORTFOLIO_MANUAL+'</div></section>',1)
    analytics='<section id="t-pfa" hidden></section>'
    if template.count(analytics)!=1:
        raise RuntimeError("Original Portfolio Analytics slot changed")
    template=template.replace(analytics,'<section id="t-pfa" aria-label="Portfolio Analytics" hidden>'
        '<h2>Portfolio Analytics</h2><p>Compare current broker account allocations separately. Historical scenarios below use manual holdings only.</p>'
                '<section class="card" id="quantPfaObservedSpeed" aria-labelledby="quantPfaObservedTitle">'
        '<h3 id="quantPfaObservedTitle">Portfolio Speed · saved broker holdings</h3>'
        '<p>Reprices saved quantities at matching daily closes. Excludes cash, fills, positions and live account P&amp;L.</p>'
        '<p id="quantPfaObservedStatus" role="status"></p><div id="quantPfaObservedOutput"></div></section>'
        '<button class="btn" id="quantPfaBrokerRefresh" type="button">Refresh broker snapshots</button><p id="quantPfaBrokerStatus" role="status"></p>'
        '<button class="btn" id="quantPfaPortfolio" type="button">Open Portfolio</button> '
        '<button class="btn" id="quantPfaRefresh" type="button">Refresh holdings</button>'
        '<form id="quantPfaForm"><fieldset><legend>Hypothetical historical analysis · manual holdings (up to eight)</legend><div id="quantPfaHoldings"></div></fieldset>'
        '<label>Benchmark exchange <select id="quantPfaExchange"><option>NSE</option><option>BSE</option></select></label>'
        '<label>Exact benchmark symbol (optional) <input id="quantPfaBenchmark" maxlength="40" autocomplete="off"></label>'
        '<button class="btn" id="quantPfaRun" type="submit" disabled>Analyze selected holdings</button></form>'
        '<p id="quantPfaStatus" role="status"></p><div id="quantPfaResult"></div></section>',1)
    slot='<section id="t-sai" hidden></section>'
    if template.count(slot)!=1 or BUILDER_CONTENT.count(BUILDER_CHAT_HTML)!=1:
        raise RuntimeError("Original GB AI slot or shared chat marker changed")
    template=template.replace(slot,'<div id="quantCopilot" hidden>'+GB_POPUP_PREVIEW_HTML+BUILDER_CHAT_HTML+'</div>',1)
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
    template=template.replace(data,'<section id="t-data" aria-label="Archive coverage" hidden>'
        '<h2>Archive coverage</h2><p>The browser reads the data already stored on the server. No download is needed.</p>'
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
        '<h2>Strategy Studio</h2>'+BUILDER_CONTENT.replace(BUILDER_CHAT_HTML,'',1)+'</section>',1).replace(native_results,
        '<section id="t-res" class="gb-builder" aria-label="Backtest Analytics" hidden><h2>Backtest Analytics</h2>'
        '<p>Uses the archive already on the server. Only an exact saved strategy revision can be tested.</p>'
        '<label>Saved strategy <select id="quantResultsChoice" disabled><option>Choose a saved revision</option></select></label>'
        '<button class="btn" type="button" id="quantResultsRefresh">Refresh saved revisions</button>'
        '<p id="quantResultsStatus" role="status"></p><div id="quantResultsReport"></div></section>',1)
    template=template.replace("<title>Green Bull Algo Builder</title>",
                              "<title>Green Bull The Quant Analysis Lab</title>",1)
    template=template.replace("@@CSS@@",css+BLUEPRINT_SHELL_CSS+BLUEPRINT_MARKET_CSS+BROKER_PORTFOLIO_CSS+BROKER_ANALYTICS_CSS+
        BLUEPRINT_RESEARCH_CSS+BLUEPRINT_CAPITAL_CSS+BLUEPRINT_STRATEGY_CSS,1).replace("@@JS@@",js,1)
    script_body=template.split("<script>",1)[1].split("</script>",1)[0]
    policy=("default-src 'none'; script-src "+_hash(script_body)+"; style-src 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return template,policy

"""Existing HTTPS Desk shell and assets; private data stays in the identity API."""
import ast
import copy
import json
import runpy
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from starlette.responses import HTMLResponse,Response
from starlette.routing import Route
from desk_chart_view import CHART_JS,CHART_CSS,RESEARCH_CLOSE_CHART_JS
from desk_instrument_view import INSTRUMENT_CSS
from desk_gb_ai import AI_CSS
from .markup import HTML
from .styles import CSS
from .client import JS, BACKTEST_JS
from ..desk_gb_ai import CHAT_HEADER_HTML, CHAT_CORE_JS, PROMPT_JS, VISION_CORE_JS
from .phone_vision import HTML as PHONE_VISION_HTML, JS as PHONE_VISION_JS
from .phone_blind import HTML as PHONE_BLIND_HTML, JS as PHONE_BLIND_JS
from .research import LAB_TABLE_JS

# Immutable public shell only. Compose once, not on every navigation.
DESK_ASSETS={
    "/desk.js":(CHART_JS+'\n'+JS,"application/javascript"),
    "/desk.css":(CSS+CHART_CSS+INSTRUMENT_CSS+AI_CSS,"text/css"),
}
SECURITY_HEADERS={
    "Cache-Control":"no-store",
    "X-Content-Type-Options":"nosniff",
    "Referrer-Policy":"no-referrer",
    "X-Frame-Options":"DENY",
    "Cross-Origin-Resource-Policy":"same-origin",
    "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
}

_BUILDER_ROOT = Path(__file__).resolve().parents[4] / "builder"
BUILDER_CHAT_HTML="""<button type="button" id="gbLauncher" aria-controls="gbPanel" aria-expanded="false">GB AI · Chat</button>
<section id="gbPanel" role="dialog" aria-labelledby="gbChatTitle" hidden>
""" + CHAT_HEADER_HTML + """
<form id="gbForm"><label>GB AI-কে জিজ্ঞেস করো<input id="gbCommand" maxlength="160" autocomplete="off" required placeholder="আমার স্ট্র্যাটেজিটা চেক করো"></label><button type="submit" id="gbSubmit">Send</button><label id="gbRememberLabel" hidden><input id="gbRememberResearch" type="checkbox" disabled> Save this research answer summary privately</label><label id="gbModelReviewLabel" hidden><input id="gbModelReview" type="checkbox" disabled> Highlight verified evidence with local model</label></form>
<details id="gbPrivateHistory" hidden><summary>Private saved answers</summary><p>Opt in for each exact historical instrument command. Saves answer text and verified summary evidence, not a full strategy report. No Builder draft, unsupported prompt, account secrets or chat history sent to models. Shared with your own Desk GB AI history only.</p><div class="gb-ai-quick"><button id="gbPrivateHistoryLoad" type="button">Load saved answers</button><button id="gbPrivateHistoryMore" type="button" disabled>Older saved answers</button><button id="gbPrivateHistoryForget" type="button">Forget saved GB AI answers</button></div><p id="gbPrivateHistoryStatus" role="status"></p><ol id="gbPrivateHistoryRows"></ol></details>
<div class="gb-ai-quick"><button type="button" id="gbReviewDraft">বর্তমান স্ট্র্যাটেজি দেখো</button><button type="button" id="gbTuneDraft">রিপোর্ট দেখে টিউনিং প্রস্তাব</button><button type="button" id="gbReadChart" hidden>Research this instrument</button></div>
""" + PHONE_VISION_HTML + PHONE_BLIND_HTML + """
<details id="gbResearchCommands" hidden><summary>Historical research commands</summary><p>Use an exact NSE/BSE ticker, e.g. research NSE:RELIANCE. Backtest here means a fixed historical research rule, not a Builder run or an order.</p>
<p>research · risk · regime · structure · backtest · walkforward · levels · gaps</p><p>Optional local model selects verified numeric evidence only. No question text, account details, image or saved history is sent. It cannot forecast or execute, and may be unavailable.</p></details>
<div id="gbResult" role="status" aria-live="polite"></div></section>"""

BUILDER_CONTENT = """<p id="status" role="status" aria-live="polite">সেশন যাচাই চলছে…</p>
<section id="builderEditor" hidden><p id="builderPrincipal"></p>
<div class="builder-toolbar"><label>স্ট্র্যাটেজির নাম<input id="builderName" maxlength="100" autocomplete="off" required></label>
<label>ইন্সট্রুমেন্ট<select id="builderInstrument"><option value="N50">Nifty 50</option><option value="BN">Bank Nifty</option>
<option value="FIN">Fin Nifty</option><option value="SEN">Sensex</option></select></label>
<label>Strategy Library<select id="builderLibrary"><option value="">কোনো স্ট্র্যাটেজি বাছা হয়নি</option></select></label>
<button id="builderLoad" type="button">Load into Builder</button>
<button id="builderCopyLegs" type="button" disabled title="Add compatible Library legs as independent rule groups without replacing the draft">Add Library legs</button></div>
<div id="builderSavedActions"></div><div id="t-build"></div><div id="builderPayoff"></div>
""" + BUILDER_CHAT_HTML + """</section>"""

_BUILDER_PAGE = """<!doctype html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Strategy Builder · Green Bull</title><link rel="stylesheet" href="/desk.css">
<link rel="stylesheet" href="/strategy-builder.css"><script defer src="/strategy-builder.js"></script>
<main class="gb-builder"><header class="desk-brand"><div><span class="desk-brand-kicker">GREEN BULL</span>
<h1>Strategy Builder</h1></div><a href="/">Workspace</a><a href="/#deskLibrary">Strategy Library</a></header>
""" + BUILDER_CONTENT + "</main></html>"

BUILDER_CSS = """
#gbPhoneVision canvas{display:block;max-width:100%;height:auto}#gbPhoneVision input{max-width:100%}
.gb-builder{--tx:#e4efe8;max-width:1120px;margin:0 auto;line-height:1.45}
.gb-builder .desk-brand{flex-wrap:wrap}.gb-builder .desk-brand a{color:#9eeaca;margin-left:auto}
.gb-builder .builder-toolbar,.gb-builder .body,.gb-builder .r1{display:flex;align-items:flex-start;flex-wrap:wrap;gap:.7rem}
.gb-builder .builder-toolbar,.gb-builder .card,.gb-builder .cond,.gb-builder .ind{background:#14261e;border:1px solid #385647;border-radius:.65rem;padding:.75rem;margin:.6rem 0}
.gb-builder .f{flex:1 1 12rem;min-width:0}.gb-builder .chk,.gb-builder .mini{flex:1 1 7rem}
.gb-builder .body{padding-block:.7rem .1rem}.gb-builder .note,.gb-builder .sub,.gb-builder .cond,.gb-builder .tgbox{flex:1 1 100%;min-width:0}
.gb-builder .ind{flex:1 1 17rem;min-width:0}.gb-builder .note{color:#bdd7c7}.gb-builder .warn{color:#ffd281}
.gb-builder :is(input:not([type=checkbox]),select){width:100%;max-width:100%;min-height:42px}
.gb-builder :is(button,summary){min-height:42px;cursor:pointer}.gb-builder .off{opacity:.72}
.gb-builder .tgbox{border-left:2px solid #37d6a0;padding-left:.65rem}.gb-builder .lp{margin-inline:.3rem}
.gb-builder .btn.p{background:#37d6a0;color:#092018}
.gb-builder .evidence-scroll{overflow-x:auto;position:relative}
.gb-builder .payoff-chart{width:100%;height:auto;background:#0d1c16;border-radius:.5rem}
.gb-builder #builderPayoff{scroll-margin-block:1rem}
@media(max-width:440px){.gb-builder .body{gap:.4rem}.gb-builder .f{flex-basis:100%}.gb-builder .r1 .mini{flex-basis:7rem}}
"""

# Wrap only the existing editor modules. No local service, market fetch, account
# data or job mutations are mapped from the desktop Builder onto public HTTPS.
_BUILDER_APP = r"""
const localStorage=null,sessionStorage=null;
let builderScope=null,scopeRevision=0,managedViewer=null;
const names={N50:'Nifty 50',BN:'Bank Nifty',FIN:'Fin Nifty',SEN:'Sensex'};
const editor=document.getElementById('builderEditor'),status=document.getElementById('status');
const label=document.getElementById('builderName'),instrument=document.getElementById('builderInstrument');
const library=document.getElementById('builderLibrary'),load=document.getElementById('builderLoad'),
  copyLegs=document.getElementById('builderCopyLegs');
library.onchange=()=>{copyLegs.disabled=!library.value||busy;};
const toastMsg=t=>{status.textContent=t;};
const actions=document.getElementById('builderSavedActions'),payoffBox=document.getElementById('builderPayoff');
const node=(tag,t)=>h(tag,{},t);
let user=null,items=new Map(),busy=false,dirty=false,epoch=0,savedRevision=null;
function setBuilderBusy(next){
  busy=next;
  const backtest=managedBuilder&&document.getElementById('quantBuilderBacktest');
  if(backtest)backtest.disabled=next;
}
const INAME=()=>names[instrument.value];
const discard=()=>!dirty||confirm('বর্তমান অসম্পূর্ণ ড্রাফট বদলাতে চাও?');
const clear=()=>{
  epoch++;user=null;S=null;dirty=false;items.clear();editor.hidden=true;gbCloseBuilderChat();gbChatSession();
  label.value='';instrument.value='N50';library.replaceChildren(new Option('কোনো স্ট্র্যাটেজি বাছা হয়নি',''));copyLegs.disabled=true;
  document.getElementById('builderPrincipal').textContent='';
  document.getElementById('t-build').replaceChildren();clearSavedActions();
};
async function api(path,body){
  if(managedBuilder&&!builderScope)throw Error('Workspace-এ ফিরে সাইন ইন করো।');
  const requestScope=scopeRevision;
  const headers={...(managedBuilder?{'X-GB-Principal':builderScope}:{}),
    ...(body===undefined?{}:{'Content-Type':'application/json'})};
  const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',mode:'same-origin',
    cache:'no-store',redirect:'error',headers,...(body===undefined?{}:{body:JSON.stringify(body)})});
  let out;
  try{out=JSON.parse(await response.text(),(key,value)=>{
    if(['__proto__','constructor','prototype'].includes(key))throw Error('Invalid strategy field');
    return value;
  });}catch(e){throw Error('সার্ভারের উত্তর পড়া যায়নি।');}
  if(managedBuilder&&requestScope!==scopeRevision)throw Error('অ্যাকাউন্ট বদলেছে।');
  if(response.status===401||out?.error==='profile_session_changed'){
    if(managedBuilder)clearQuantSession();else clear();
    throw Error('Workspace-এ ফিরে সাইন ইন করো।');
  }
  if(!response.ok||out?.error)throw Error(out?.error||'Workspace service unavailable');
  return out;
}
async function identity(){
  const me=await api('/api/auth/me');
  if(typeof me.uid!=='string'||typeof me.username!=='string')throw Error('সেশন যাচাই করা যায়নি।');
  return me;
}
function instrumentState(){
  META.info={inst:instrument.value,name:INAME()};
}
async function refreshLibrary(gen,{fresh=false}={}){
  const reply=(managedBuilder&&!fresh?await quantWarm.take('builder'):null)??await api('/api/workspace/strategies');
  if(gen!==epoch)return;
  if(!Array.isArray(reply.items))throw Error('Strategy Library পড়া যায়নি।');
  items=new Map(reply.items.filter(x=>Object.hasOwn(names,x.instrument)).map(x=>[x.strategy_id,x]));
  const previous=library.value;
  library.replaceChildren(new Option('কোনো স্ট্র্যাটেজি বাছা হয়নি',''),...Array.from(items.values(),
      row=>new Option(row.name+' · '+names[row.instrument],row.strategy_id)));
  if(items.has(previous))library.value=previous;
  load.disabled=!items.size;copyLegs.disabled=!library.value||busy;
  return reply;
}
async function check(){
  const me=await identity();
  if(user&&me.uid!==user.uid){clear();throw Error('অ্যাকাউন্ট বদলেছে। এই পেজটি আবার খোলো।');}
  return me;
}
function draftBacktestWindow(){
  // An explicitly selected date range belongs to this exact saved revision.
  // Blank boundaries remain the existing open-ended strategy setting.
  const first=S?.general?.from??'',last=S?.general?.to??'';
  const valid=d=>typeof d==='string'&&(d===''||/^\d{4}-\d{2}-\d{2}$/.test(d)&&
    Number.isFinite(Date.parse(d+'T00:00:00Z'))&&new Date(d+'T00:00:00Z').toISOString().slice(0,10)===d);
  if(!valid(first)||!valid(last)||first&&last&&first>last)return false;
  return first&&last?Object.freeze({first,last}):null;
}
function builderDraftFieldsValid(){
  // A blank/invalid visible field intentionally retains its last valid S
  // value for editing. Never save or open a Backtest for that hidden value.
  const invalid=document.querySelector('#t-build input[data-gb-draft-number][aria-invalid="true"]');
  if(invalid){toastMsg(GB_DRAFT_RUN_INVALID);invalid.focus();return false;}
  if(!S.cases.length||S.cases.length>32){toastMsg('১ থেকে ৩২টি Case রাখো।');return false;}
  if(S.cases.some(c=>conditionGroupSummary(c.entry).error||conditionGroupSummary(c.exit).error)){
    toastMsg('এন্ট্রি বা এক্সিট শর্তে বন্ধনী মিলছে না।');return false;
  }
  return true;
}
async function sendToSecureLibrary(){
  if(!S||!user||busy)return;
  const name=label.value.trim();
  if(!name||name.length>100){label.focus();toastMsg('স্ট্র্যাটেজির নাম লিখো।');return;}
  if(!builderDraftFieldsValid())return;
  const gen=epoch,owner=user.uid,inst=instrument.value,settings=JSON.parse(JSON.stringify(S));
  if(!confirm('এই ড্রাফটটি '+user.username+'-এর Strategy Library-তে নতুন private revision হিসেবে সেভ হবে।'))return;
  setBuilderBusy(true);toastMsg('সেভ হচ্ছে…');
  try{
    await check();
    if(gen!==epoch)return;
    const draft=JSON.stringify(settings);
    if(new TextEncoder().encode(draft).length>131072)throw Error('স্ট্র্যাটেজি সর্বোচ্চ 128 KiB হতে পারে।');
    const r=await api('/api/workspace/strategies/save',{name,instrument:inst,settings,principal_uid:owner});
    if(gen!==epoch)return;
    if(r.instrument!==inst||r.is_public!==false||typeof r.strategy_id!=='string')throw Error('সেভের রসিদ মেলেনি। Library দেখে নাও।');
    if(label.value.trim()===name&&instrument.value===inst&&JSON.stringify(S)===draft){
      dirty=false;showSavedActions(r);
    }
    toastMsg('সেভ হয়েছে · '+r.name+'. Library থেকে এই revision-এ Backtest বা Trading খোলো।');
    try{await refreshLibrary(gen);library.value=r.strategy_id;copyLegs.disabled=false;}catch(_){/* Save already confirmed. */}
  }catch(e){toastMsg(e.message);}
  finally{setBuilderBusy(false);}
}
async function loadSavedRevision(row){
  if(!row||!user||busy||!discard())return;
  const gen=epoch;setBuilderBusy(true);
  try{
    await check();
    const r=await api('/api/workspace/strategies/export',{strategy_id:row.strategy_id});
    await check();
    if(gen!==epoch)return;
    if(r.snapshot_hash!==row.snapshot_hash||r.strategy_id!==row.strategy_id||r.instrument!==row.instrument||
       !r.settings||r.settings.general?.mapped_series)throw Error('এই রিভিশনটি লোড করার আগে Library আবার খোলো।');
    const draft=fixSettings(r.settings);
    label.value=r.name;instrument.value=r.instrument;instrumentState();
    S=draft;dirty=false;renderBuild();showSavedActions(r);
    toastMsg('Library revision লোড হয়েছে। এডিট করলে আসলটা বদলাবে না।');
  }catch(e){toastMsg(e.message);}
  finally{setBuilderBusy(false);}
}
// Each original case owns its rule clock and leg set. Never append a source
// leg to an existing case: that would replace its entry/exit semantics.
function planLibraryLegCopy(current,source){
 const stable=v=>Array.isArray(v)?v.map(stable):v&&typeof v==='object'?
  Object.fromEntries(Object.keys(v).sort().map(k=>[k,stable(v[k])])):v;
 const same=(a,b)=>JSON.stringify(stable(a))===JSON.stringify(stable(b));
 if(!current||!source||!Array.isArray(current.cases)||!Array.isArray(source.cases)||!source.cases.length||
    current.cases.length+source.cases.length>32)
  throw Error('এই কপি যোগ করলে Builder-এর ৩২টি rule group সীমা পেরোবে।');
 if(!same(current.ind,source.ind))
  throw Error('Indicator সেটআপ মেলেনি। বর্তমান মডেলে এক Builder-এ আলাদা indicator সেট রাখা যায় না।');
 // These global fields change the meaning or effective size of a leg; in
 // this path we cannot vary them independently or overwrite the draft.
 for(const key of ['tf','chart','fresh','lots','size_mode','sl_first','delay']){
  if(current.general?.[key]!==source.general?.[key])
   throw Error('দুই স্ট্র্যাটেজির signal বা quantity সেটআপ মেলেনি; তোমার বর্তমান সেটিং বদলানো হয়নি।');
 }
 if(current.general.mapped_series||source.general.mapped_series||current.general.size_mode!=='fixed')
  throw Error('এই কপি একই ইন্সট্রুমেন্টের fixed-quantity ড্রাফটের জন্য।');
 const fields=['on','action','opt','strike','entry','exit','sl','tp','trail','be','time_stop','trigger',
  'entry_time','entry_start','entry_end','legs','tg'];
 const groups=source.cases.map((c,i)=>{
  if(!c||!same(c.basket,META.case.basket))
   throw Error('Library-র এই rule group-এ আলাদা basket risk আছে; শুধু লেগ কপি করলে সেটি বদলে যাবে।');
  if(!Array.isArray(c.entry)||!Array.isArray(c.exit)||conditionGroupSummary(c.entry).error||conditionGroupSummary(c.exit).error)
   throw Error('Library-র entry বা exit শর্ত যাচাই করা যায়নি।');
  const g=structuredClone(META.case);
  for(const key of fields)g[key]=structuredClone(c[key]);
  // Continue using the existing editor/engine representation, including
  // legacy single legs (null) and original ratios/risk on explicit legs.
  g.name=('Library · '+(c.name||'Rule group '+(i+1))).slice(0,72);
  return g;
 });
 return groups;
}
async function importLibraryLegs(){
 const selected=items.get(library.value);
 if(!selected||!user||!S||busy||editor.hidden)return;
 if(selected.instrument!==instrument.value){
  toastMsg('শুধু একই ইন্সট্রুমেন্টের Library লেগ যোগ করা যায়।');return;
 }
 const gen=epoch,owner=user.uid,scope=scopeRevision,into=S,inst=instrument.value,
   before=JSON.stringify(S),choice=library.value;
 setBuilderBusy(true);copyLegs.disabled=true;
 const current=()=>gen===epoch&&owner===user?.uid&&scope===scopeRevision&&
   !editor.hidden&&(!managedBuilder||gbChatPage==='quant-builder')&&
   S===into&&inst===instrument.value&&choice===library.value&&JSON.stringify(S)===before;
 try{
  await check();if(!current())return;
  const r=await api('/api/workspace/strategies/export',{strategy_id:selected.strategy_id});
  await check();if(!current())return;
  if(r.snapshot_hash!==selected.snapshot_hash||r.strategy_id!==selected.strategy_id||r.instrument!==inst||!r.settings)
   throw Error('Library revision বদলেছে। আবার বেছে নাও।');
  const groups=planLibraryLegCopy(into,fixSettings(r.settings));
  const next={...into,cases:[...into.cases,...groups]};
  if(new TextEncoder().encode(JSON.stringify(next)).length>131072)throw Error('কপি করলে Builder-এর আকার 128 KiB-এর বেশি হবে।');
  if(!current())return;
  S=next;markDraftChanged();renderBuild();
  toastMsg(groups.length+'টি পৃথক rule group যোগ হয়েছে। আগের লেগ, ড্রাফটের সাধারণ সেটিং ও Library revision বদলায়নি।');
 }catch(e){if(current())toastMsg(e.message);}
 finally{setBuilderBusy(false);copyLegs.disabled=!items.size||!library.value||editor.hidden;}
}
copyLegs.onclick=importLibraryLegs;

load.onclick=()=>loadSavedRevision(items.get(library.value));
instrument.onchange=()=>{if(S&&user){instrumentState();markDraftChanged();renderBuild();}};
label.oninput=()=>markDraftChanged();
function clearSavedActions(){
  savedRevision=null;actions.replaceChildren();payoffBox.replaceChildren();
}
function markDraftChanged(){
  if(S){dirty=true;clearSavedActions();}
}
function showSavedActions(r){
  clearSavedActions();savedRevision=r;
  actions.append(node('p','Saved revision · '+r.name),savedBacktestPanel(r,actions,null,draftBacktestWindow()||null));
}
function evidencePayoffChart(host, preview, scenario){
  const C=payoffCalc(preview,scenario);
  const vals=C.ex.concat(C.t0).filter(Number.isFinite);
  const lo=Math.min(0,...vals),hi=Math.max(0,...vals),dx=C.xs.at(-1)-C.xs[0];
  if(!dx)throw Error('Payoff range unavailable');
  const x=v=>14+332*(v-C.xs[0])/dx;
  const y=v=>12+146*(hi-v)/Math.max(hi-lo,1);
  const ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg');
  svg.setAttribute('viewBox','0 0 360 174');svg.setAttribute('class','payoff-chart');
  svg.setAttribute('role','img');svg.setAttribute('aria-label','Historical hypothetical payoff and model mark');
  const add=(arr,col,dash)=>{
    const elem=document.createElementNS(ns,'path');
    let d='',started=false;
    arr.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}
      d+=(started?'L':'M')+x(C.xs[i]).toFixed(2)+' '+y(v).toFixed(2)+' ';started=true;});
    elem.setAttribute('d',d);elem.setAttribute('stroke',col);elem.setAttribute('fill','none');
    elem.setAttribute('stroke-width','2');if(dash)elem.setAttribute('stroke-dasharray',dash);svg.append(elem);
  };
  add(C.xs.map(()=>0),'#84988d','2 3');
  add(C.ex,'#37d6a0','');add(C.t0,'#efc06a','5 3');
  host.replaceChildren(svg,node('p','সবুজ: expiry payoff · হলুদ: scenario mark · খরচের আগে'));
  labTable(host,['Strike','Leg','Qty','Archived premium','IV','Delta','Theta'],preview.legs.map(l=>[
    l.strike,l.act+' '+l.opt+' · '+l.ex,l.qty,l.premium,l.iv,l.delta,l.theta]));
  const f=v=>Number.isFinite(v)?Math.round(v).toLocaleString('en-IN'):'Unavailable';
  labTable(host,['Risk metric','Value'],[
    ['Max profit',C.unlimProfit?'Unlimited':f(C.mx)],['Max loss',C.unlimLoss?'Unlimited':f(C.mn)],
    ['Break-even',C.be.length?C.be.map(f).join(' / '):'Unavailable'],
    ['Scenario P&L',f(C.now)],['Net delta',f(C.nd)],['Net theta',f(C.nt)]]);
}
function savedPayoff(ci){
  const saved=savedRevision,gen=epoch;
  if(!saved||!S||dirty){
    toastMsg('Payoff দেখতে এই ড্রাফটটি আগে private revision হিসেবে সেভ করো।');return;
  }
  const section=node('section',''),form=node('form',''),output=node('div',''),line=node('p','Archived prices only.');
  section.className='card';section.append(node('h2','Payoff & Greeks'));
  const day=h('input',{type:'date',required:true,'aria-label':'Historical observation date'});
  const expiry=h('input',{type:'date','aria-label':'Historical expiry override'});
  const cases=h('select',{'aria-label':'Payoff case'},...S.cases.map((c,i)=>h('option',{value:i,disabled:!c.on},c.name)));
  if(S.cases[ci]?.on)cases.value=String(ci);
  const go=h('button',{type:'submit'},'Calculate from archive');
  line.setAttribute('role','status');
  form.append(F('Observation date',day),F('Expiry override (optional)',expiry),F('Case',cases),go);
  const close=h('button',{type:'button',on:{click:()=>section.remove()}},'Close Payoff');
  section.append(form,close,line,output);payoffBox.replaceChildren(section);
  section.scrollIntoView({block:'start'});
  const key={strategy_id:saved.strategy_id,snapshot_hash:saved.snapshot_hash};
  const current=()=>gen===epoch&&section.isConnected&&savedRevision===saved&&!dirty;
  api('/api/workspace/backtest/coverage',key).then(r=>{
    if(!current()||r.strategy_id!==key.strategy_id||r.snapshot_hash!==key.snapshot_hash)return;
    if(r.state==='verified'&&payoffDay(r.through_date)&&!day.value)day.value=r.through_date;
  }).catch(()=>{});
  let sequence=0;
  form.oninput=()=>{sequence++;go.disabled=false;output.replaceChildren();line.textContent='Calculate to refresh.';};
  form.onsubmit=async e=>{
    e.preventDefault();if(!current())return;
    if(!cases.value||!payoffDay(day.value)||(expiry.value&&!payoffDay(expiry.value))){
      line.textContent='Choose an enabled case and a historical observation date.';return;
    }
    const req=++sequence,selectedDay=day.value,selectedExpiry=expiry.value;
    go.disabled=true;line.textContent='Checking exact stored candles…';output.replaceChildren();
    try{
      await check();
      if(!current()||req!==sequence)return;
      const r=await api('/api/workspace/backtest/payoff',{...key,day:selectedDay,expiry:selectedExpiry||null,case:Number(cases.value)});
      if(!current()||req!==sequence)return;
      if(r.strategy_id!==key.strategy_id||r.snapshot_hash!==key.snapshot_hash||
         r.instrument!==saved.instrument||r.execution_eligible!==false||r.live_orders_enabled!==false)
        throw Error('Historical receipt scope mismatch');
      if(r.state==='unavailable'){
        line.textContent='এই তারিখ ও লেগের জন্য যাচাই করা historical spot/premium মেলেনি।';return;
      }
      if(r.state!=='observed'||!payoffPreviewMatches(r.preview,selectedDay,selectedExpiry))
        throw Error('Historical payoff evidence unavailable');
      line.textContent='Historical '+r.preview.date+' '+r.preview.time+' IST · '+r.preview.expiry+' expiry.';
      const plot=node('div',''),controls=node('div','');
      const scenario={spot:0,iv:0,day:0};
      for(const [k,title,min,max,step] of [['spot','Spot change %',-5,5,0.1],['iv','IV change %',-20,20,1],
           ['day','Days forward',0,Math.floor(r.preview.T_days),0.25]]){
        const input=h('input',{type:'range',min,max,step,value:0}),value=node('output','0');
        input.oninput=()=>{if(current()){scenario[k]=Number(input.value);value.textContent=input.value;evidencePayoffChart(plot,r.preview,scenario);}};
        controls.append(F(title,input),value);
      }
      output.append(plot,controls);evidencePayoffChart(plot,r.preview,scenario);
    }catch(e){if(current()&&req===sequence)line.textContent=e.message;}
    finally{if(current()&&req===sequence)go.disabled=false;}
  };
}
window.addEventListener('beforeunload',event=>{
  if(dirty){event.preventDefault();event.returnValue='';}
});
async function boot(){
  try{
    // The managed shell already authenticated this exact principal in startup.
    // Standalone entry and every protected save/load keep their own checks.
    const me=managedBuilder?managedViewer:await identity();
    if(!me||managedBuilder&&me.uid!==builderScope)return;
    user=me;
    const gen=epoch;setBase(1);instrumentState();S=fixSettings(null);renderBuild();
    document.getElementById('builderPrincipal').textContent=me.username+' · '+me.role;
    editor.hidden=false;toastMsg('স্ট্র্যাটেজি তৈরি করো, অথবা Strategy Library থেকে লোড করো।');
    await refreshLibrary(gen);
    if(managedBuilder||gen!==epoch||!window.location.hash)return;
    const requested=new URLSearchParams(window.location.hash.slice(1));
    const row=items.get(requested.get('revision'));
    if(!row||requested.get('snapshot')!==row.snapshot_hash){
      toastMsg('এই saved revision বর্তমান Strategy Library-তে পাওয়া যায়নি।');return;
    }
    library.value=row.strategy_id;
    await loadSavedRevision(row);
  }catch(e){toastMsg(e.message);}
}
document.addEventListener('visibilitychange',async()=>{
  if(managedBuilder||!user)return;
  editor.hidden=true;
  if(document.visibilityState!=='visible')return;
  try{await check();editor.hidden=false;}catch(e){toastMsg(e.message);}
});
window.addEventListener('pageshow',async e=>{
  if(managedBuilder||!e.persisted||!user)return;
  editor.hidden=true;
  try{await check();editor.hidden=false;}catch(err){toastMsg(err.message);}
});
"""

_BUILDER_GB_AI_JS = r"""
let gbBacktestEvidence=null,gbBuilderAsk=0,gbChatPage=null,gbChatHints=null;
const gbDraftVisible=()=>Boolean(user&&S&&!editor.hidden&&(!managedBuilder||gbChatPage==='quant-builder'));
const gbChatOwner=()=>managedBuilder?builderScope:user?.uid;
const gbReportVisible=()=>{
 const r=gbBacktestEvidence;
 return Boolean(managedBuilder&&gbChatPage==='res'&&user&&r?.gen===epoch&&r.uid===user.uid&&
   r.panel.isConnected&&r.panel.open&&resultRow?.strategy_id===r.identity.strategy_id&&
   resultRow.snapshot_hash===r.identity.snapshot_hash&&resultsReport.contains(r.panel));
};
const gbReportDraftMatches=r=>Boolean(r.draftAtReceipt!==null&&S&&savedRevision&&!dirty&&
 savedRevision.strategy_id===r.identity.strategy_id&&savedRevision.snapshot_hash===r.identity.snapshot_hash&&
 JSON.stringify(S)===r.draftAtReceipt);
const gbChartContext=()=>managedBuilder&&gbChatHints?.screen_context===true?quantCopilotContext():null;
const gbMemoryTasks=new Set(['research','risk','regime','structure','backtest','walkforward','levels','gaps']);
const gbModelTasks=new Set(['research','risk','regime','structure','levels','gaps']);
const gbModelAllowed=scope=>managedBuilder&&gbModelTasks.has(scope.task)&&!!scope.instrument;
let gbPrivateHistoryRevision=0,gbPrivateHistoryCursor=null,gbPrivateHistoryBusy=false;
const gbMemorySaving=new Map(),gbMemoryForgetting=new Map();
const gbMemoryWritePending=owner=>gbMemorySaving.has(owner)||gbMemoryForgetting.has(owner);
function gbMemoryAllowed(scope){return managedBuilder&&gbMemoryTasks.has(scope.task)&&!!scope.instrument;}
function gbRememberControl(){
 const box=gbChatEl('gbRememberResearch'),scope=gbCommandScope({command:gbChatEl('gbCommand').value,context:gbChartContext()});
 gbChatEl('gbRememberLabel').hidden=!managedBuilder;
 box.disabled=!gbMemoryAllowed(scope)||gbPrivateHistoryBusy||gbMemoryWritePending(gbChatOwner());if(box.disabled)box.checked=false;
 gbChatEl('gbPrivateHistory').hidden=!managedBuilder;
 const model=gbChatEl('gbModelReview');gbChatEl('gbModelReviewLabel').hidden=!managedBuilder;
 model.disabled=!gbModelAllowed(scope);if(model.disabled)model.checked=false;
}
function gbClearPrivateHistory(close=false){
 gbPrivateHistoryRevision++;gbPrivateHistoryCursor=null;gbPrivateHistoryBusy=false;
 gbChatEl('gbPrivateHistoryRows').replaceChildren();gbChatEl('gbPrivateHistoryStatus').textContent='';
 const owner=gbChatOwner();gbChatEl('gbPrivateHistoryMore').disabled=true;gbChatEl('gbPrivateHistoryLoad').disabled=gbMemoryForgetting.has(owner);gbChatEl('gbPrivateHistoryForget').disabled=gbMemoryWritePending(owner);
 if(close)gbChatEl('gbPrivateHistory').open=false;
}
function gbHistoryActive(gen,request,owner){
 return managedBuilder&&!gbChatPanel.hidden&&gbChatEl('gbPrivateHistory').open&&epoch===gen&&request===gbPrivateHistoryRevision&&gbChatOwner()===owner;
}
const gbMemoryUuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
async function gbLoadPrivateHistory(older=false){
 const panel=gbChatEl('gbPrivateHistory'),owner=gbChatOwner();
 if(!managedBuilder||!owner||gbChatPanel.hidden||!panel.open||gbPrivateHistoryBusy||gbMemoryForgetting.has(owner)||older&&!gbPrivateHistoryCursor)return;
 if(!older)gbClearPrivateHistory();
 const gen=epoch,request=++gbPrivateHistoryRevision,before=older?gbPrivateHistoryCursor:null,out=gbChatEl('gbPrivateHistoryStatus'),rows=gbChatEl('gbPrivateHistoryRows');
 const active=()=>gbHistoryActive(gen,request,owner);
 gbPrivateHistoryBusy=true;gbChatEl('gbPrivateHistoryLoad').disabled=gbChatEl('gbPrivateHistoryMore').disabled=gbChatEl('gbPrivateHistoryForget').disabled=true;
 out.textContent='Reading private saved answers…';
 try{
  const r=await api('/api/workspace/gb-ai/history',{before});
  if(!active())return;
  if(r.state!=='history'||r.execution_eligible!==false||!Array.isArray(r.items)||r.items.length>15||
     !r.items.every(x=>gbMemoryUuid.test(x.turn_id)&&typeof x.question==='string'&&x.question.length<=4000&&
      typeof x.answer==='string'&&x.answer.length<=12000&&Number.isFinite(Date.parse(x.created_at)))||
     (r.next!==null&&(!r.next||Object.keys(r.next).length!==2||r.next.turn_id!==r.items.at(-1)?.turn_id||r.next.created_at!==r.items.at(-1)?.created_at||
         before?.turn_id===r.next.turn_id)))throw Error('Invalid private history receipt');
  gbPrivateHistoryCursor=r.next;
  for(const x of r.items){const row=node('li','');row.append(node('strong',x.question),node('pre',x.answer),node('p',new Date(x.created_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST'));rows.append(row);}
  out.textContent=rows.children.length?'Private saved answers only.':'No saved answers.';
 }catch(e){if(active()){gbPrivateHistoryCursor=null;out.textContent='Private history unavailable: '+e.message;}}
 finally{if(active()){gbPrivateHistoryBusy=false;gbChatEl('gbPrivateHistoryLoad').disabled=gbMemoryForgetting.has(owner);gbChatEl('gbPrivateHistoryForget').disabled=gbMemoryWritePending(owner);gbChatEl('gbPrivateHistoryMore').disabled=!gbPrivateHistoryCursor;}}
}
function gbWirePrivateHistory(){
gbChatEl('gbPrivateHistoryLoad').onclick=()=>gbLoadPrivateHistory(false);
gbChatEl('gbPrivateHistoryMore').onclick=()=>gbLoadPrivateHistory(true);
gbChatEl('gbPrivateHistory').ontoggle=()=>{if(!gbChatEl('gbPrivateHistory').open)gbClearPrivateHistory();};
gbChatEl('gbPrivateHistoryForget').onclick=async()=>{
 const owner=gbChatOwner();
 if(!managedBuilder||!owner||gbChatPanel.hidden||!gbChatEl('gbPrivateHistory').open||gbPrivateHistoryBusy||gbMemoryWritePending(owner)||
    !confirm('Permanently forget all your saved GB AI chat answers (Desk and Quant)? This does not remove strategies, reports or trading records.'))return;
 gbClearPrivateHistory();const gen=epoch,request=++gbPrivateHistoryRevision,out=gbChatEl('gbPrivateHistoryStatus');
 const active=()=>gbHistoryActive(gen,request,owner);gbPrivateHistoryBusy=true;gbMemoryForgetting.set(owner,request);gbRememberControl();
 gbChatEl('gbPrivateHistoryLoad').disabled=gbChatEl('gbPrivateHistoryMore').disabled=gbChatEl('gbPrivateHistoryForget').disabled=true;
 try{const r=await api('/api/workspace/gb-ai/forget',{});if(active())out.textContent=r.state==='forgotten'&&r.execution_eligible===false?'Saved GB AI answers removed.':'Forget confirmation unavailable.';}
 catch(e){if(active())out.textContent='Could not confirm removal: '+e.message;}
 finally{
  if(gbMemoryForgetting.get(owner)===request)gbMemoryForgetting.delete(owner);
  if(active())gbPrivateHistoryBusy=false;
  if(gbChatOwner()===owner&&!gbChatPanel.hidden&&!gbPrivateHistoryBusy){
   gbChatEl('gbPrivateHistoryLoad').disabled=gbMemoryForgetting.has(owner);gbChatEl('gbPrivateHistoryForget').disabled=gbMemoryWritePending(owner);
   gbRememberControl();
  }
 }
};
gbChatEl('gbCommand').addEventListener('input',gbRememberControl);
}

function gbChatContextLabel(){
 const context=gbChartContext(),draft=gbDraftVisible(),report=gbReportVisible(),text=gbChatEl('gbContext');
 text.textContent=draft?'এই Builder-এর বর্তমান ড্রাফট · '+(label.value.trim()||'নাম দেওয়া হয়নি')+' · '+INAME()
  :report?'খোলা Backtest Results · '+resultRow.name+' · '+resultRow.snapshot_hash.slice(0,12)
  :context?'খোলা ইন্সট্রুমেন্ট · '+context.exchange+':'+context.symbol:'Selected chart context is not in use. You can type an instrument explicitly.';
 gbChatEl('gbReviewDraft').hidden=!draft;gbChatEl('gbTuneDraft').hidden=!(draft||report);
 gbChatEl('gbReadChart').hidden=!context;gbRememberControl();gbPhoneVisionRefresh();gbPhoneBlindRefresh();
 gbChatEl('gbResearchCommands').hidden=!managedBuilder;
}

function gbPopupReset(){
 gbBacktestEvidence=null;gbPhoneBlindReset();
 gbChatEl('gbResult').replaceChildren();
}
function gbCloseBuilderChat(){
 const target=gbChatReturnFocus;
 gbBuilderAsk++;gbChatHints=null;gbChatPanel.hidden=true;gbChatPointer=null;gbChatEl('gbRememberResearch').checked=false;gbChatEl('gbModelReview').checked=false;gbClearPrivateHistory(true);gbResetPhoneVision();gbPhoneBlindReset();
 gbChatEl('gbLauncher').setAttribute('aria-expanded','false');
 gbChatEl('gbSubmit').disabled=false;
 if(gbChatOwner()&&target?.isConnected&&target.getClientRects().length)target.focus({preventScroll:true});
}
function gbOpenBuilderChat(){
 const owner=gbChatOwner();
 if(!owner||(!managedBuilder&&!gbDraftVisible()))return;
 const req=++gbBuilderAsk;gbChatHints=null;
 gbChatSession();gbChatReturnFocus=document.activeElement;gbChatPanel.hidden=false;gbClearPrivateHistory(true);
 gbChatEl('gbLauncher').setAttribute('aria-expanded','true');
 gbChatContextLabel();gbChatFit();gbChatEl('gbCommand').focus({preventScroll:true});
 if(managedBuilder)api('/api/workspace/gb-ai/popup-settings',{}).then(r=>{
  if(req!==gbBuilderAsk||gbChatOwner()!==owner||gbChatPanel.hidden)return;
  if(r?.execution_eligible===false&&r.critical_inbox_unchanged===true&&typeof r.settings?.screen_context==='boolean'){
   gbChatHints={screen_context:r.settings.screen_context};gbChatContextLabel();
  }
 }).catch(()=>{});
}
function gbReviewCurrentDraft(draft){
 const issues=[],notes=[];
 const enabled=draft.cases.map((c,i)=>({c,i:i+1})).filter(({c})=>c.on);
 if(!enabled.length)issues.push('কোনো Case চালু নেই।');
 let legs=0,exitRules=0,entryRules=0;
 if(!Number.isInteger(draft.general.lots)||draft.general.lots<1)issues.push('লট সংখ্যা ঠিক করো।');
 for(const {c,i} of enabled){
  const prefix='Case '+i+' · ';
  const start=c.entry_start??c.t1,end=c.entry_end??c.t2;
  if(typeof start==='string'&&typeof end==='string'&&start>end)issues.push(prefix+'এন্ট্রির শুরু শেষের পরে।');
  const entries=c.entry.filter(r=>r.on).length,exits=c.exit.filter(r=>r.on).length;
  entryRules+=entries;exitRules+=exits;
  if(c.trigger!=='time'&&!entries)issues.push(prefix+'শর্ত-ভিত্তিক এন্ট্রি চালু, কিন্তু কোনো এন্ট্রি শর্ত চালু নেই।');
  for(const [group,items] of [['Entry',c.entry],['Exit',c.exit]]){
   const error=conditionGroupSummary(items).error;
   if(error)issues.push(prefix+group+' · '+error);
  }
  const active=Array.isArray(c.legs)&&c.legs.length?c.legs:[c];legs+=active.length;
  for(const [i0,l] of active.entries()){
   const at=prefix+'Leg '+(i0+1)+' · ';
   if(l.sl?.mode==='none')notes.push(at+'আলাদা Stop Loss নেই। Basket/exit rule থাকলে সেটাও মিলিয়ে দেখো।');
   else if(l.sl&&(!Number.isFinite(l.sl.val)||l.sl.val<=0))issues.push(at+'Stop Loss-এর মান শূন্যের বেশি হওয়া দরকার।');
   if(l.tp?.mode==='rr'&&l.sl?.mode==='none')issues.push(at+'Risk/reward target-এর জন্য Stop Loss দরকার।');
  }
 }
 return {summary:enabled.length+'টি চালু Case, '+legs+'টি leg, '+entryRules+'টি entry ও '+exitRules+'টি exit শর্ত।',
         issues:issues.slice(0,8),notes:notes.slice(0,6)};
}
function gbAcceptVisibleBacktest(identity,r,panel){
 // Use only the report currently on the same authenticated Results screen.
 // Reading it must not require loading or replacing the Builder draft.
 if(!managedBuilder||gbChatPage!=='res'||!user||!panel.isConnected||!panel.open||!resultsReport.contains(panel)||
    resultRow?.strategy_id!==identity.strategy_id||resultRow.snapshot_hash!==identity.snapshot_hash)return;
 // A rejected receipt for this exact visible revision invalidates older advice;
 // an unrelated or stale response must not clear the current report's evidence.
 const reject=()=>gbForgetVisibleBacktest(panel);
 if(!r||r.backtest_performed!==true||r.execution_eligible!==false||r.live_orders_enabled!==false||
    r.strategy_id!==identity.strategy_id||r.snapshot_hash!==identity.snapshot_hash){reject();return;}
 const a=r.result?.stats?.all,m=r.result?.meta,d=r.dataset;
 const count=x=>Number.isSafeInteger(x)&&x>=0;
 // This repository's legacy engine may emit fractional rupee totals and signed
 // drawdown. Bound the paise representation without inventing rounded results.
 const money=x=>Number.isFinite(x)&&Number.isSafeInteger(Math.round(x*100));
 const day=x=>{
  if(typeof x!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(x))return false;
  const date=new Date(x+'T00:00:00Z');
  return Number.isFinite(date.valueOf())&&date.toISOString().slice(0,10)===x;
 };
 if(!a||!m||!d||!Array.isArray(r.result.trades)||!count(a.n)||
    a.n!==r.result.trades.length||!count(m.days)||m.days<1||
    !money(a.net)||!money(a.dd)||!Number.isFinite(a.win)||a.win<0||a.win>100||
    r.result.trades.some(t=>!day(t?.date))){reject();return;}
 const tradedDays=new Set(r.result.trades.map(t=>t.date)).size;
 if(tradedDays>m.days){reject();return;}
 let skipped=0;
 if(m.skipped!=null){
  if(typeof m.skipped!=='object'||Array.isArray(m.skipped)){reject();return;}
  for(const v of Object.values(m.skipped)){
   if(!count(v)||!Number.isSafeInteger(skipped+v)){reject();return;}
   skipped+=v;
  }
 }
 gbChatSession();
 const draftAtReceipt=S&&!dirty&&savedRevision?.strategy_id===identity.strategy_id&&
    savedRevision.snapshot_hash===identity.snapshot_hash?JSON.stringify(S):null;
 gbBacktestEvidence={gen:epoch,uid:user.uid,panel,identity,draftAtReceipt,
    n:a.n,net:a.net,dd:Math.abs(a.dd),win:a.win,days:m.days,tradedDays,
    skipped};
 if(!gbChatPanel.hidden)gbChatContextLabel();
}
function gbForgetVisibleBacktest(panel){
 if(gbBacktestEvidence?.panel!==panel)return;
 gbBacktestEvidence=null;gbChatEl('gbResult').replaceChildren();
 if(!gbChatPanel.hidden)gbChatContextLabel();
}
function gbTuneVisibleBacktest(){
 const r=gbBacktestEvidence;
 if(!gbReportVisible())
  return {summary:'এই স্ক্রিনে মেলানো ব্যাকটেস্ট রিপোর্ট সামনে নেই। সেভ করা রিভিশনের Backtest Results চালিয়ে রিপোর্টটা খোলা রাখো।',notes:[]};
 const summary=r.days+' সেশনে '+r.n+'টি ট্রেড · নেট ₹'+r.net+' · ড্রডাউন ₹'+r.dd+' · জয় '+r.win+'%।';
 let note;
 if(r.skipped)note=r.skipped+'টি skip আছে। আগে কেন সেশন বাদ পড়েছে দেখো; এই রিপোর্ট থেকে সেটিং বদলানোর প্রস্তাব দিচ্ছি না।';
 else if(r.n<20||r.tradedDays<5)note='নমুনা ছোট ('+r.tradedDays+' দিনে ট্রেড)। অন্য যাচাই করা দিন যোগ করে আবার চালাও; এখন সংখ্যার ভিত্তিতে সেটিং বদলানো ঠিক হবে না।';
 else if(r.net<=0)note='এই রিপোর্টে নেট ফল ধনাত্মক নয়। আগে বর্তমান সেটআপ রেখে এন্ট্রি উইন্ডোর একটি বিকল্প তুলনা করো; একই খরচ ধরো এবং আলাদা দিনেও পরীক্ষা করো।';
 else if(r.dd>=r.net)note='ড্রডাউন নেট ফলের সমান বা বেশি। একই নিয়ম রেখে আলাদা কপিতে একবারে শুধু lot size কমানোর প্রভাব তুলনা করো; ফিল ও খরচ অপরিবর্তিত রাখো।';
 else note='নেট ফল ধনাত্মক হলেও এই রিপোর্ট একা টিউনিং প্রমাণ করে না। একটি করে পরিবর্তন নিয়ে একই খরচে এবং আলাদা দিনের রিপোর্টে তুলনা করো।';
 const notes=[note,'কোনো সেটিং, সেভ করা স্ট্র্যাটেজি বা অর্ডার বদলানো হয়নি।'];
 if(!gbReportDraftMatches(r))notes.unshift('বিশ্লেষণটা খোলা সেভ করা রিভিশনের রিপোর্টের। বর্তমান Builder ড্রাফটের নয়।');
 return {summary,notes};
}
gbWireChatMovement();
gbWirePrivateHistory();
gbWirePhoneVision();
gbWirePhoneBlind();
gbChatEl('gbLauncher').onclick=gbOpenBuilderChat;
gbChatEl('gbClose').onclick=gbCloseBuilderChat;
gbChatPanel.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();gbCloseBuilderChat();}});
for(const [id,command] of [['gbReviewDraft','আমার স্ট্র্যাটেজিটা চেক করো'],['gbTuneDraft','ব্যাকটেস্ট রিপোর্টটা দেখে স্ট্র্যাটেজি টিউন করো'],['gbReadChart','research']])
 gbChatEl(id).onclick=()=>{gbChatEl('gbCommand').value=command;gbChatEl('gbForm').requestSubmit();};
function gbRenderQuantModelReview(host,result){
 const review=result.model_review,items=review?.items;
 if(review?.state==='selected_evidence'&&Array.isArray(items)&&items.length>=1&&items.length<=3&&
    items.every(x=>typeof x.label==='string'&&typeof x.value==='string'&&/^-?\d{1,18}(?:\.\d{1,20})?$/.test(x.value)&&result.evidence.some(v=>x.label===v.label&&['string','number'].includes(typeof v.value)&&x.value===String(v.value)))&&
    new Set(items.map(x=>JSON.stringify([x.label,x.value]))).size===items.length){
  host.append(node('h3','Evidence selected by the local model'));
  for(const item of items)host.append(node('p',item.label+': '+item.value));
  host.append(node('p','Only existing verified observations were highlighted; not a forecast or order.'));
 }else{
  const states={not_configured:'Local model not configured.',no_evidence:'No verified numeric evidence to review.',busy:'Local model busy.',
    unavailable:'Local model did not respond.',invalid_configuration:'Invalid local model configuration.',invalid_response:'Local model returned invalid citations.'};
  host.append(node('p',states[review?.state]||'Local model review unavailable or citations not verified.'));
 }
}
function gbRenderHistoricalResearch(host,r){
 const line=(label,value)=>host.append(node('p',label+': '+(typeof value==='number'&&Number.isFinite(value)||typeof value==='string'||typeof value==='boolean'?value:'Unavailable')));
 const fields=(value,names)=>{for(const [key,label] of names)line(label,value?.[key]);};
 const limits=value=>{for(const warning of (Array.isArray(value?.limitations)?value.limitations.slice(0,30):[]))if(typeof warning==='string')host.append(node('p',warning));};
 const modeled=(v,title)=>{
  if(!v||v.live!==false||v.execution_eligible!==false||v.point_in_time_verified!==false)throw Error('Invalid historical review scope');
  host.append(node('h3',title),node('p','Fixed historical research rule only. Not the saved Builder strategy, a Builder run, or an order.'));
  line('Status',v.status);
  if(v.status==='insufficient_history')host.append(node('p','Insufficient history. No performance estimated.'));
 };
 if(r.task==='backtest'&&r.validation){
  const v=r.validation;modeled(v,'Fixed-rule historical replay');line('Fixed rule',v.rule);
  fields(v,[['horizon_observations','Horizon observations'],['cost_bps_per_side','Illustrative cost bps/side'],['sample_count','Non-overlapping periods'],['active_count','Active periods']]);
  if(v.status!=='insufficient_history'){
   fields(v.metrics,[['strategy_return_pct','Rule net return %'],['benchmark_return_pct','Rolling benchmark %'],['excess_return_pp','Excess return pp'],['endpoint_drawdown_pct','Endpoint drawdown %'],['active_win_rate_pct','Active win rate %']]);
   for(const item of (Array.isArray(v.cost_sensitivity)?v.cost_sensitivity.slice(0,10):[]))
    host.append(node('p','Cost '+item.cost_bps_per_side+' bps/side · Rule '+item.rule_return_pct+'% · Benchmark '+item.benchmark_return_pct+'%'));
  }
  limits(v);
 }else if(r.task==='walkforward'&&r.walkforward){
  const v=r.walkforward;modeled(v,'Chronological walk-forward');
  fields(v,[['history_count','Stored observations'],['minimum_history','Minimum observations'],['train_periods','Training periods'],['embargo_periods','Embargo periods'],['test_periods','Test periods per fold'],['cost_bps_per_side','Illustrative cost bps/side']]);
  if(v.status!=='insufficient_history'){
   fields(v.metrics,[['tested_periods','Test periods'],['active_periods','Active periods'],['net_return_pct','Test-only return %'],['benchmark_return_pct','Rolling benchmark %'],['excess_return_pp','Excess return pp'],['endpoint_drawdown_pct','Endpoint drawdown %']]);
   for(const f of (Array.isArray(v.folds)?v.folds.slice(0,100):[]))
    host.append(node('p','Test '+f.test_signal_start+'–'+f.test_end+' · Frozen ER '+f.threshold+' · Net '+f.test_return_pct+'% · Benchmark '+f.benchmark_return_pct+'%'));
  }
  if(v.bootstrap){host.append(node('h4','Historical block resampling (not a forecast)'));line('Resampling status',v.bootstrap.status);
   fields(v.bootstrap.metrics,[['return_p05_pct','Return P5 %'],['return_p50_pct','Return median %'],['return_p95_pct','Return P95 %']]);limits(v.bootstrap);}
  limits(v);
 }else if(r.task==='levels'){
  const v=r.levels_analysis;host.append(node('h3','Confirmed historical swing levels'));
  if(v?.state!=='ok'||!Array.isArray(v.levels)||!v.levels.length)host.append(node('p','No confirmed swing levels in the stored sample.'));
  else for(const x of v.levels.slice(0,30))host.append(node('p',x.kind+' · ₹'+x.price+' · '+x.touches+' observed swing points'));
  host.append(node('p','Swing confirmation uses later observations; not entry, target or stop orders.'));
 }else if(r.task==='gaps'){
  const v=r.gap_analysis;host.append(node('h3','Historical opening gap fills'));
  if(v?.state!=='ok')host.append(node('p','Gap evidence unavailable for this sample.'));
  else for(const side of ['up','down']){
   const x=v[side];line(side+' observed gaps',x?.n);
   if(x?.state==='ok'){line(side+' filled %',x.fill_rate_pct);line(side+' 95% interval lower bound %',x.fill_rate_wilson_low_pct);}
   else host.append(node('p','Insufficient '+side+' gap evidence for a fill rate.'));
  }
 }
 limits(r);
}
gbChatEl('gbForm').onsubmit=async event=>{
 event.preventDefault();
 const owner=gbChatOwner();
 if(!owner||gbChatPanel.hidden||(!managedBuilder&&!gbDraftVisible()))return;
 const command=gbChatEl('gbCommand').value.trim(),view=gbChatEl('gbResult');
 if(!command)return;
 const ask=++gbBuilderAsk,generation=epoch,accountRevision=scopeRevision,context=gbChartContext();
 const active=()=>generation===epoch&&ask===gbBuilderAsk&&owner===gbChatOwner()&&accountRevision===scopeRevision&&
   !gbChatPanel.hidden&&JSON.stringify(context)===JSON.stringify(gbChartContext());
 const scope=gbCommandScope({command,context});
 const remember=gbMemoryAllowed(scope)&&gbChatEl('gbRememberResearch').checked,explain=gbModelAllowed(scope)&&gbChatEl('gbModelReview').checked;gbChatEl('gbRememberResearch').checked=false;gbChatEl('gbModelReview').checked=false;
 if(remember&&(gbPrivateHistoryBusy||gbMemoryWritePending(owner))){gbChatBubble('assistant','Private history is busy; please retry explicitly to save the answer.');return;}
 gbChatBubble('user',command);gbChatEl('gbCommand').value='';
 view.replaceChildren();gbChatEl('gbSubmit').disabled=true;
 try{
  if(scope.task==='strategy_review'||scope.task==='backtest_tune'){
   if(!gbDraftVisible()&&!(scope.task==='backtest_tune'&&gbReportVisible())){
    gbChatBubble('assistant',scope.task==='strategy_review'?'এই কাজটা করতে Strategy Builder-এ বর্তমান ড্রাফটটা খোলো।':'একই সেভ করা স্ট্র্যাটেজির মেলানো Backtest Results খোলা রাখো।');return;
   }
   gbChatContextLabel();
   const result=scope.task==='strategy_review'?gbReviewCurrentDraft(S):gbTuneVisibleBacktest();
   gbChatBubble('assistant',result.summary);
   for(const text of [...(result.issues||[]),...result.notes])view.append(node('p',text));
   if(scope.task==='strategy_review')view.append(node('p','শুধু বর্তমান সেটিংস চেক করা হয়েছে। ব্যাকটেস্ট, সেভ বা অর্ডার নয়।'));
   return;
  }
  if(scope.task==='news'||(managedBuilder&&['research','risk','regime','structure','backtest','walkforward','levels','gaps'].includes(scope.task))){
   const route=remember||explain||['levels','gaps'].includes(scope.task)?'/api/workspace/gb-ai/query':'/api/workspace/gb-ai/command';
   const turn=remember?crypto.randomUUID():null;
   if(turn){gbMemorySaving.set(owner,ask);gbChatEl('gbPrivateHistoryForget').disabled=true;}
   const result=await api(route,{command,context:scope.instrument===context?context:null,...(turn?{remember_turn:turn}:{}),...(explain?{explain:true}:{})});
   if(!active())return;
   const same=(a,b)=>a&&b?a.exchange===b.exchange&&a.symbol===b.symbol:!a&&!b;
   if(result.task!==scope.task||result.execution_eligible!==false||result.live!==false||
      !same(result.instrument,scope.instrument)||!Array.isArray(result.evidence)||result.evidence.length>50)
     throw Error('ইন্সট্রুমেন্ট বা ডেটার রসিদ মেলেনি।');
   if(turn&&(result.memory?.state!=='saved'||result.memory?.turn_id!==turn))throw Error('Private answer save not confirmed');
   if(scope.task==='news')gbAppendNews(view,result);
   else{
    if(result.instrument)view.append(node('p',result.instrument.exchange+':'+result.instrument.symbol));
    if(result.source)view.append(node('p','Stored evidence · '+result.source+' · '+(result.as_of??'Date unavailable')));
    for(const item of result.evidence){
     if(typeof item?.label!=='string'||!['string','number','boolean'].includes(typeof item.value)&&item.value!=null)
      throw Error('ডেটার রসিদ পড়া যায়নি।');
     view.append(node('p',item.label+': '+(item.value??'Unavailable')));
    }
    gbRenderHistoricalResearch(view,result);
    if(explain)gbRenderQuantModelReview(view,result);
    if(turn){view.append(node('p','Saved to your private GB AI history.'));if(gbChatEl('gbPrivateHistory').open)gbClearPrivateHistory();}
   }
   gbChatBubble('assistant',result.message);return;
  }
  if(scope.task==='swing_review'&&managedBuilder){
   gbChatBubble('assistant','নির্দিষ্ট চার্টের Swing evidence দেখতে Instrument Home-এর Swing evidence খোলো। এই চ্যাট লাইভ এন্ট্রি নিশ্চিত করে না।');return;
  }
  gbChatBubble('assistant',managedBuilder?'Read-only commands: research, risk, regime, structure, backtest, walkforward, levels, gaps with an exact NSE/BSE ticker (e.g. walkforward NSE:RELIANCE). No order or settings change.'
   :'বর্তমান ড্রাফট চেক, খোলা ব্যাকটেস্ট রিপোর্ট বা কোনো শেয়ারের খবর নিয়ে জিজ্ঞেস করো।');
 }catch(e){if(active())gbChatBubble('assistant',e.message);}
 finally{if(gbMemorySaving.get(owner)===ask){gbMemorySaving.delete(owner);if(gbChatOwner()===owner&&!gbPrivateHistoryBusy){gbChatEl('gbPrivateHistoryForget').disabled=gbMemoryWritePending(owner);gbRememberControl();}}if(ask===gbBuilderAsk&&owner===gbChatOwner()&&!gbChatPanel.hidden){gbChatEl('gbSubmit').disabled=false;gbRememberControl();}}
};
"""

_QUANT_BUILDER_HOST = r"""
const resultsChoice=document.getElementById('quantResultsChoice'),resultsReport=document.getElementById('quantResultsReport');
const resultsStatus=document.getElementById('quantResultsStatus');
const quickBacktest=document.getElementById('quantBuilderBacktest');
function nextBacktestCopyName(name,rows){
 // The current complete Library drives its human-readable Copy N label.
 // The server still assigns the unique immutable strategy ID.
 const base=Array.from(name.replace(/ Copy [1-9]\d*$/,'').trim()||name);
 const used=new Set(rows.map(r=>r.name));
 for(let n=1;n<=rows.length+1;n++){
  const suffix=' Copy '+n;
  const candidate=base.slice(0,100-suffix.length).join('')+suffix;
  if(!used.has(candidate))return candidate;
 }
 throw Error('Backtest copy name unavailable.');
}
let unconfirmedBacktestCopy=null;
async function saveDraftBacktestCopy(){
 // Backtest click expressly creates a NEW private revision. No mutation
 // of the loaded original, no run or trading request from the draft.
 if(!builderDraftFieldsValid())return false;
 const gen=epoch,scope=scopeRevision,owner=user.uid,inst=instrument.value,labelAtStart=label.value.trim();
 const settings=JSON.parse(JSON.stringify(S)),draft=JSON.stringify(settings);
 if(new TextEncoder().encode(draft).length>131072){toastMsg('স্ট্র্যাটেজি সর্বোচ্চ 128 KiB হতে পারে।');return false;}
 const stamp=JSON.stringify([owner,scope,inst,labelAtStart,draft]);
 const sameScope=()=>gen===epoch&&scope===scopeRevision&&owner===builderScope&&user?.uid===owner;
 const sameDraft=()=>sameScope()&&!!S&&label.value.trim()===labelAtStart&&instrument.value===inst&&JSON.stringify(S)===draft&&
  !document.querySelector('#t-build input[data-gb-draft-number][aria-invalid="true"]');
 if(unconfirmedBacktestCopy===stamp){toastMsg('Backtest copy save not confirmed. Check Strategy Library before trying another copy.');return false;}
 let submitted=false,confirmed=false;
 setBuilderBusy(true);toastMsg('Saving a new private Backtest copy…');
 try{
  await check();if(!sameDraft())return false;
  const reply=await refreshLibrary(gen,{fresh:true});
  if(!sameDraft())return false;
  if(!reply||reply.truncated!==false)throw Error('Strategy Library list incomplete. Cannot choose a unique Backtest copy name.');
  const name=nextBacktestCopyName(labelAtStart||names[inst]+' Backtest',reply.items);
  const knownIds=new Set(reply.items.map(r=>r.strategy_id));
  submitted=true;
  const r=await api('/api/workspace/strategies/save',{name,instrument:inst,settings,principal_uid:owner});
  if(!sameScope())return false;
  if(r.name!==name||r.instrument!==inst||r.is_public!==false||typeof r.strategy_id!=='string'||!r.strategy_id||
     knownIds.has(r.strategy_id)||typeof r.snapshot_hash!=='string'||!/^[0-9a-f]{64}$/.test(r.snapshot_hash))
   throw Error('Invalid Backtest copy receipt. Check Strategy Library.');
  confirmed=true;unconfirmedBacktestCopy=null;
  // A user may edit the controls while the save request is pending. Keep
  // that draft unchanged; only the exact captured revision can be opened.
  if(sameDraft()){
   dirty=false;showSavedActions(r);
  }
  toastMsg('Private Backtest copy saved · '+r.name);
  try{await refreshLibrary(gen,{fresh:true});if(sameDraft()&&savedRevision===r){library.value=r.strategy_id;copyLegs.disabled=false;}}
  catch(_){/* The copy receipt is already confirmed. */}
  return sameDraft()&&savedRevision===r;
 }catch(e){
  if(sameScope()){
   if(submitted&&!confirmed)unconfirmedBacktestCopy=stamp;
   toastMsg(e.message);
  }
  return false;
 }finally{setBuilderBusy(false);}
}
quickBacktest.onclick=async()=>{
 if(!builderScope||user?.uid!==builderScope||gbChatPage!=='quant-builder'||editor.hidden||busy||!S)return;
 if(!builderDraftFieldsValid())return;
 const requested=draftBacktestWindow();
 if(requested===false){
  toastMsg('Choose valid Backtest start and end dates, in chronological order.');return;
 }
 if(requested&&(Date.parse(requested.last)-Date.parse(requested.first))/86400000+1>31&&
    !(typeof GB_LONG_BACKTEST_UI_ENABLED!=='undefined'&&GB_LONG_BACKTEST_UI_ENABLED===true)){
  toastMsg('Exact date-range Backtest is unavailable until the historical worker is admitted. No shortened run was selected.');return;
 }
 if(!savedRevision||dirty||!actions.querySelector('details')){
  if(!await saveDraftBacktestCopy())return;
 }
 if(!builderScope||user?.uid!==builderScope||gbChatPage!=='quant-builder'||editor.hidden||busy||dirty||!savedRevision)return;
 if(!builderDraftFieldsValid())return;
 const panel=actions.querySelector('details');
 if(!panel)return;
 // The explicit Builder Backtest click can start one exact historical
 // job after the private revision has been confirmed. Merely opening a
 // panel, saving a revision, or warming a draft never starts that job.
 panel.open=true;
 panel.querySelector('summary')?.focus({preventScroll:true});
 panel.scrollIntoView({block:'start',behavior:'instant'});
 if(requested&&typeof panel.gbStartExactDraftBacktest==='function')
  await panel.gbStartExactDraftBacktest(requested);
};
let resultRevision=0,bootTask=null,resultRow=null;
// Same-owner, session-local primitive evidence only. Never persist a pin or
// use it to read another report; the user still opens each retained result.
let quantCrossBaseline=null,quantCrossView=null;
const quantCrossScope=()=>builderScope&&user?.uid===builderScope&&managedViewer?.uid===builderScope&&gbChatPage==='res'?
 {uid:builderScope,epoch,scope:scopeRevision,role:managedViewer.role}:null;
const quantCrossScopeEqual=(a,b)=>!!a&&!!b&&a.uid===b.uid&&a.epoch===b.epoch&&a.scope===b.scope&&a.role===b.role;
function resetQuantCrossComparison(){
 quantCrossBaseline=null;
 const view=quantCrossView;quantCrossView=null;
 if(view)try{view();}catch(_){/* Detached presentation; primitive pin is already cleared. */}
}
function quantCrossComparisonSession(row){
 const stamp=quantCrossScope(),identity={strategy:row.strategy_id,revision:row.snapshot_hash,instrument:row.instrument};
 const available=x=>items.get(x.strategy)?.snapshot_hash===x.revision&&items.get(x.strategy)?.instrument===x.instrument;
 const prune=()=>{
  if(quantCrossBaseline&&(!quantCrossScopeEqual(quantCrossBaseline.stamp,quantCrossScope())||!available(quantCrossBaseline.summary)))
   quantCrossBaseline=null;
 };
 const valid=panel=>quantCrossScopeEqual(stamp,quantCrossScope())&&panel?.isConnected&&panel.open&&resultsReport.contains(panel)&&
  resultRow?.strategy_id===identity.strategy&&resultRow?.snapshot_hash===identity.revision&&resultRow?.instrument===identity.instrument&&available(identity);
 const describe=(panel,summary)=>{
  prune();
  if(!valid(panel)||!summary||summary.strategy!==identity.strategy||summary.revision!==identity.revision||summary.instrument!==identity.instrument)return null;
  const value={};
  for(const key of ['run','strategy','revision','instrument','archiveSource','archiveWindow','observedWindow','observedSessions',
    'sourceHash','modelArchiveHash','modelSettingsHash','trades','outcomes','gross','costs','net','drawdown','drawdownBasis']){
   const v=summary[key];
   if(v!==null&&typeof v!=='string'&&!(typeof v==='number'&&Number.isFinite(v)))return null;
   value[key]=v;
  }
  return Object.freeze({...value,strategyName:typeof row.name==='string'?row.name:null});
 };
 return Object.freeze({
  attach(panel,view){prune();if(valid(panel)&&typeof view==='function')quantCrossView=view;},
  read(panel){prune();return valid(panel)?quantCrossBaseline?.summary||null:null;},
  describe,
  pin(panel,summary){const value=describe(panel,summary);if(!value)return false;quantCrossBaseline={stamp,summary:value};return true;},
  clear(panel){prune();if(!valid(panel))return false;quantCrossBaseline=null;return true;}
 });
}
function resetQuantBacktest(){
 resetQuantCrossComparison();
 if(gbBacktestEvidence)gbForgetVisibleBacktest(gbBacktestEvidence.panel);
 ++resultRevision;resultsChoice.replaceChildren(new Option('Choose a saved revision',''));
 resultsChoice.disabled=true;resultsReport.replaceChildren();resultsStatus.textContent='';resultRow=null;
}
function quantBacktestChoice(){
 if(gbBacktestEvidence)gbForgetVisibleBacktest(gbBacktestEvidence.panel);
 const row=items.get(resultsChoice.value);quantCrossView=null;resultsReport.replaceChildren();resultRow=row||null;
 if(!row||!builderScope){resultsStatus.textContent='Choose a saved Strategy Library revision.';return;}
 resultsStatus.textContent=row.name+' · '+row.instrument+' · '+row.snapshot_hash;
 const receipt= savedBacktestPanel(row,resultsReport,quantCrossComparisonSession(row));receipt.open=true;resultsReport.append(receipt);
}
resultsChoice.onchange=quantBacktestChoice;
async function readyEditor(){
 if(!builderScope||!managedViewer)return false;
 if(user?.uid===builderScope){editor.hidden=false;return true;}
 if(!bootTask){
  const task=boot();bootTask=task;
  task.finally(()=>{if(bootTask===task)bootTask=null;});
 }
 await bootTask;
 return Boolean(builderScope&&user?.uid===builderScope);
}
async function showResults(pinned=null){
 if(!builderScope)return;
 const next=++resultRevision,gen=epoch,previous=resultRow;
 if(!await readyEditor()||next!==resultRevision)return;
 resultsStatus.textContent='Checking saved revisions…';
 try{
  await refreshLibrary(gen);
  if(next!==resultRevision||gen!==epoch)return;
  resultsChoice.replaceChildren(new Option('Choose a saved revision',''),...Array.from(items.values(),
    row=>new Option(row.name+' · '+names[row.instrument],row.strategy_id)));
  resultsChoice.disabled=!items.size;
  const savedKey=pinned||previous||savedRevision;
  if(savedKey&&items.get(savedKey.strategy_id)?.snapshot_hash===savedKey.snapshot_hash){
   resultsChoice.value=savedKey.strategy_id;
   if(pinned||!previous)quantBacktestChoice();
   else resultsStatus.textContent=previous.name+' · '+previous.instrument+' · '+previous.snapshot_hash;
  }else{
   if(gbBacktestEvidence)gbForgetVisibleBacktest(gbBacktestEvidence.panel);
   quantCrossView=null;resultsReport.replaceChildren();resultRow=null;
   resultsStatus.textContent=pinned?'Saved revision changed. Refresh Strategy Library.':'Choose a saved Strategy Library revision.';
  }
 }catch(e){if(next===resultRevision&&gen===epoch){resetQuantBacktest();resultsStatus.textContent=e.message;}}
}
async function openSavedInBuilder(row){
 if(!await readyEditor()||!builderScope)return;
 try{
  await refreshLibrary(epoch);
  const saved=items.get(row.strategy_id);
  if(!saved||saved.snapshot_hash!==row.snapshot_hash){toastMsg('Saved revision changed. Refresh Strategy Library.');return;}
  library.value=saved.strategy_id;copyLegs.disabled=false;
  await loadSavedRevision(saved);
 }catch(e){toastMsg(e.message);}
}
const followPage=page=>{
 if(gbChatPage==='res'&&page!=='res')resetQuantCrossComparison();
 if(gbChatPage!==page)gbCloseBuilderChat();
 gbChatPage=page;
};
const openSavedInResults=row=>{followPage('res');return showResults(row);};
document.getElementById('quantResultsRefresh').onclick=()=>showResults();
document.getElementById('quantCopilotOpen').onclick=gbOpenBuilderChat;
return {
 bind(snapshot){
  const valid=typeof snapshot?.uid==='string'&&snapshot.uid&&typeof snapshot.username==='string'&&
   ['owner','trader','researcher','team_lead'].includes(snapshot.role);
  const uid=valid?snapshot.uid:null;
  if(uid!==builderScope||(valid?snapshot.role:null)!==(managedViewer?.role??null))resetQuantCrossComparison();
  managedViewer=valid?{uid,username:snapshot.username,role:snapshot.role}:null;
  if(uid===builderScope)return;
  if(!uid||builderScope&&builderScope!==uid||user&&user.uid!==uid){clear();resetQuantBacktest();}
  builderScope=uid;++scopeRevision;bootTask=null;
 },
 suspend(){
  resetQuantCrossComparison();managedViewer=null;++scopeRevision;++resultRevision;bootTask=null;editor.hidden=true;gbCloseBuilderChat();
 },
 show(page){
  followPage(page);
  if(page==='quant-builder')readyEditor();
  else if(page==='res')showResults();
 },
 refreshChartContext(){if(!gbChatPanel.hidden)gbChatContextLabel();},
 openSavedInBuilder,openSavedInResults
};
"""




@lru_cache(maxsize=1)
def builder_rule_metadata():
    """Use one copy of the original Quant Analysis Lab rule definitions."""
    settings = runpy.run_path(str(_BUILDER_ROOT / "src_py/40_settings.py"),
                              init_globals={"BASE_TF": 1, "copy": copy})
    indicators = ast.parse((_BUILDER_ROOT / "src_py/20_indicators.py").read_text(encoding="utf-8"))
    choices = {node.targets[0].id.lower(): ast.literal_eval(node.value)
               for node in indicators.body if isinstance(node, ast.Assign)
               and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id in {"SOURCES", "OPS"}}
    if choices.keys() != {"sources", "ops"}:
        raise ValueError("Builder rule metadata is incomplete")
    return dict(choices, defaults=settings["default_settings"](), case=settings["default_case"](),
                slot=settings["slot"](), case_templates=settings["case_templates"]())


@lru_cache(maxsize=2)
def builder_javascript(managed=False):
    """Serve the exact controls, either standalone or managed by Quant Lab."""
    metadata = builder_rule_metadata()
    core = (_BUILDER_ROOT / "ui/js/00_core.js").read_text(encoding="utf-8")
    controls = (_BUILDER_ROOT / "ui/js/10_build.js").read_text(encoding="utf-8")
    # Document-local draft tracking; platform mutation remains owner-scoped.
    core += "\npersist = markDraftChanged;\n"
    payoff = (_BUILDER_ROOT / "ui/js/50_sell_lab.js").read_text(encoding="utf-8")
    # Quant Lab already mounts the shared chart declarations. The standalone
    # Builder loads only strategy-builder.js and needs the same read-only
    # renderer for exact saved backtest marks (no new API or feed).
    prefix=("const quantBuilder=(()=>{\nconst managedBuilder=true;\n" if managed else
            CHART_JS + "\n" + RESEARCH_CLOSE_CHART_JS + "\n(()=>{\nconst managedBuilder=false;\n")
    return (prefix + _BUILDER_APP + core + "\n" + controls + "\n" + payoff +
            "\n" + LAB_TABLE_JS + BACKTEST_JS + CHAT_CORE_JS + PROMPT_JS + VISION_CORE_JS + PHONE_VISION_JS + PHONE_BLIND_JS + _BUILDER_GB_AI_JS + "\nMETA=" +
            json.dumps(metadata, ensure_ascii=True) + ";\n" +
            "openPayoff=savedPayoff;\n" +
            (_QUANT_BUILDER_HOST if managed else "boot();\n") + "})();\n")


def panel_routes(origin):
    parsed=urlsplit(origin)
    if (parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Exact HTTPS desk origin required")
    # Validate malformed/out-of-range ports at configuration time.
    _=parsed.port
    host=parsed.netloc
    async def serve(request):
        if request.url.scheme!="https" or request.headers.get("host")!=host:
            return Response("HTTPS origin required",403,headers=SECURITY_HEADERS)
        path=request.url.path
        if path in DESK_ASSETS or path in ("/strategy-builder.js", "/strategy-builder.css"):
            if (request.headers.get("sec-fetch-site")=="cross-site"
                    or request.headers.get("origin") not in (None,origin)):
                return Response("Same-origin asset required",403,headers=SECURITY_HEADERS)
            if path == "/strategy-builder.js":
                body,media_type=builder_javascript(),"application/javascript"
            elif path == "/strategy-builder.css":
                body,media_type=BUILDER_CSS,"text/css"
            else:
                body,media_type=DESK_ASSETS[path]
            return Response(body,media_type=media_type,headers=SECURITY_HEADERS)
        if path == "/strategy-builder":
            return HTMLResponse(_BUILDER_PAGE,headers=SECURITY_HEADERS)
        # A direct link may open the public sign-in shell. It carries no
        # authenticated snapshot, user identity or implicit execution action.
        return HTMLResponse(HTML.replace(
            '<a href="#deskLibrary">Strategy Library</a>',
            '<a href="#deskLibrary">Strategy Library</a><a href="/strategy-builder">Strategy Builder</a>',
            1),headers=SECURITY_HEADERS)
    return [Route(p,serve,methods=["GET"]) for p in ("/","/desk.js","/desk.css","/strategy-builder","/strategy-builder.js","/strategy-builder.css")]

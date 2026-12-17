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
from desk_chart_view import CHART_JS,CHART_CSS
from desk_instrument_view import INSTRUMENT_CSS
from desk_gb_ai import AI_CSS
from .markup import HTML
from .styles import CSS
from .client import JS, BACKTEST_JS
from ..desk_gb_ai import CHAT_HEADER_HTML, CHAT_CORE_JS, PROMPT_JS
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
    "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
}

_BUILDER_ROOT = Path(__file__).resolve().parents[4] / "builder"
BUILDER_CHAT_HTML="""<button type="button" id="gbLauncher" aria-controls="gbPanel" aria-expanded="false">GB AI · Chat</button>
<section id="gbPanel" role="dialog" aria-labelledby="gbChatTitle" hidden>
""" + CHAT_HEADER_HTML + """
<form id="gbForm"><label>GB AI-কে জিজ্ঞেস করো<input id="gbCommand" maxlength="160" autocomplete="off" required placeholder="আমার স্ট্র্যাটেজিটা চেক করো"></label><button type="submit" id="gbSubmit">Send</button></form>
<div class="gb-ai-quick"><button type="button" id="gbReviewDraft">বর্তমান স্ট্র্যাটেজি দেখো</button><button type="button" id="gbTuneDraft">রিপোর্ট দেখে টিউনিং প্রস্তাব</button><button type="button" id="gbReadChart" hidden>Research this instrument</button></div>
<div id="gbResult" role="status" aria-live="polite"></div></section>"""

BUILDER_CONTENT = """<p id="status" role="status" aria-live="polite">সেশন যাচাই চলছে…</p>
<section id="builderEditor" hidden><p id="builderPrincipal"></p>
<div class="builder-toolbar"><label>স্ট্র্যাটেজির নাম<input id="builderName" maxlength="100" autocomplete="off" required></label>
<label>ইন্সট্রুমেন্ট<select id="builderInstrument"><option value="N50">Nifty 50</option><option value="BN">Bank Nifty</option>
<option value="FIN">Fin Nifty</option><option value="SEN">Sensex</option></select></label>
<label>Strategy Library<select id="builderLibrary"><option value="">কোনো স্ট্র্যাটেজি বাছা হয়নি</option></select></label>
<button id="builderLoad" class="btn s" type="button">Load into Builder</button>
<label>লেগ যোগ করার Case<select id="builderCopyTarget" disabled></select></label>
<button id="builderCopyLegs" class="btn s" type="button" disabled>Add Library legs</button></div>
<div id="t-build"></div><div id="builderPayoff"></div><div id="builderSavedActions" hidden></div>
""" + BUILDER_CHAT_HTML + """</section>"""

_BUILDER_PAGE = """<!doctype html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Strategy Builder · Green Bull</title><link rel="stylesheet" href="/desk.css">
<link rel="stylesheet" href="/strategy-builder.css"><script defer src="/strategy-builder.js"></script>
<main class="gb-builder"><header class="desk-brand"><div><span class="desk-brand-kicker">GREEN BULL</span>
<h1>Strategy Builder</h1></div><a href="/">Workspace</a><a href="/#deskLibrary">Strategy Library</a></header>
""" + BUILDER_CONTENT + "</main></html>"

BUILDER_CSS = """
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
.gb-builder #builderPayoff,.gb-builder #builderSavedActions{scroll-margin-block:1rem}
.gb-builder #builderSavedActions[hidden]{display:none!important}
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
  copyLegs=document.getElementById('builderCopyLegs'),target=document.getElementById('builderCopyTarget');
let copyTarget=null;
function syncLegCopy(){
  const cases=S?.cases??[],n=cases.indexOf(copyTarget);
  if(n<0)copyTarget=cases.length===1?cases[0]:null;
  target.replaceChildren(new Option('Case বাছুন',''),...cases.map((c,i)=>new Option((i+1)+'. '+c.name,i)));
  target.value=copyTarget?String(cases.indexOf(copyTarget)):'';
  target.disabled=busy||!cases.length;
  copyLegs.disabled=busy||!items.has(library.value)||!copyTarget;
}
library.onchange=syncLegCopy;
target.onchange=()=>{copyTarget=target.value===''?null:S.cases[Number(target.value)]??null;syncLegCopy();};
const toastMsg=t=>{status.textContent=t;};
const actions=document.getElementById('builderSavedActions'),payoffBox=document.getElementById('builderPayoff');
const node=(tag,t)=>h(tag,{},t);
let user=null,items=new Map(),busy=false,dirty=false,epoch=0,savedRevision=null,savedBacktestDraft=null,builderBacktestPending=null;
function setBuilderBusy(next){
  busy=next;
  const backtest=managedBuilder&&document.getElementById('quantBuilderBacktest');
  if(backtest)backtest.disabled=next;
  syncLegCopy();
}
const INAME=()=>names[instrument.value];
const discard=()=>!dirty||confirm('বর্তমান অসম্পূর্ণ ড্রাফট বদলাতে চাও?');
const clear=()=>{
  epoch++;user=null;S=null;dirty=false;resetBuilderBacktestPending();items.clear();editor.hidden=true;gbCloseBuilderChat();gbChatSession();
  label.value='';instrument.value='N50';library.replaceChildren(new Option('কোনো স্ট্র্যাটেজি বাছা হয়নি',''));syncLegCopy();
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
async function refreshLibrary(gen){
  const reply=(managedBuilder?quantWarm.take('builder'):null)??await api('/api/workspace/strategies');
  if(gen!==epoch)return;
  if(!Array.isArray(reply.items))throw Error('Strategy Library পড়া যায়নি।');
  items=new Map(reply.items.filter(x=>Object.hasOwn(names,x.instrument)).map(x=>[x.strategy_id,x]));
  const previous=library.value;
  library.replaceChildren(new Option('কোনো স্ট্র্যাটেজি বাছা হয়নি',''),...Array.from(items.values(),
      row=>new Option(row.name+' · '+names[row.instrument],row.strategy_id)));
  if(items.has(previous))library.value=previous;
  load.disabled=!items.size;syncLegCopy();
}
async function check(){
  const me=await identity();
  if(user&&me.uid!==user.uid){clear();throw Error('অ্যাকাউন্ট বদলেছে। এই পেজটি আবার খোলো।');}
  return me;
}
async function sendToSecureLibrary(){
  if(!S||!user||busy)return;
  const name=label.value.trim();
  if(!name||name.length>100){label.focus();toastMsg('স্ট্র্যাটেজির নাম লিখো।');return;}
  if(!S.cases.length||S.cases.length>32){toastMsg('১ থেকে ৩২টি Case রাখো।');return;}
  if(S.cases.some(c=>conditionGroupSummary(c.entry).error||conditionGroupSummary(c.exit).error)){
    toastMsg('এন্ট্রি বা এক্সিট শর্তে বন্ধনী মিলছে না।');return;
  }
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
    toastMsg('সেভ হয়েছে · '+r.name+(managedBuilder?'. নিচের Backtest বোতাম থেকে চালাও।':'. Library থেকে এই revision-এ Backtest বা Trading খোলো।'));
    try{await refreshLibrary(gen);library.value=r.strategy_id;syncLegCopy();}catch(_){/* Save already confirmed. */}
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
// Copy only effective legs. The target Case retains its own conditions,
// schedule and basket policy, even when a single leg becomes a basket.
function planLibraryLegCopy(current,source,destination){
 const original=current?.cases?.[destination];
 if(!original||!Array.isArray(source?.cases)||!source.cases.length)
  throw Error('Library স্ট্র্যাটেজি এবং লেগ যোগ করার Case বাছুন।');
 if(current.general?.mapped_series||source.general?.mapped_series)
  throw Error('Mapped series-এর লেগ এই index option Builder-এ যোগ করা যায় না।');
 const effective=c=>Array.isArray(c.legs)&&c.legs.length>1?structuredClone(c.legs):[legFromCaseJS(c)];
 const incoming=source.cases.flatMap(effective);
 const legs=[...effective(original),...incoming];
 if(legs.length>128)throw Error('একটি Case-এ সর্বোচ্চ ১২৮টি লেগ রাখা যায়।');
 const cases=[...current.cases];
 cases[destination]={...original,legs};
 return {next:{...current,cases},count:incoming.length};
}
async function importLibraryLegs(){
 const selected=items.get(library.value);
 if(!selected||!user||!S||!copyTarget||busy||editor.hidden)return;
 const into=S,destination=into.cases.indexOf(copyTarget);
 if(destination<0)return;
 const gen=epoch,owner=user.uid,scope=scopeRevision,inst=instrument.value,
   before=JSON.stringify(S),choice=library.value;
 if(selected.instrument!==inst&&!confirm(names[selected.instrument]+'-এর লেগ '+names[inst]+
   '-এর বর্তমান Case-এ যোগ হবে। লেগগুলো '+names[inst]+'-এ চলবে। যোগ করবেন?'))return;
 setBuilderBusy(true);
 const current=()=>gen===epoch&&owner===user?.uid&&scope===scopeRevision&&
   !editor.hidden&&(!managedBuilder||gbChatPage==='quant-builder')&&
   S===into&&copyTarget===into.cases[destination]&&inst===instrument.value&&choice===library.value&&JSON.stringify(S)===before;
 try{
  await check();if(!current())return;
  const r=await api('/api/workspace/strategies/export',{strategy_id:selected.strategy_id});
  await check();if(!current())return;
  if(r.snapshot_hash!==selected.snapshot_hash||r.strategy_id!==selected.strategy_id||r.instrument!==selected.instrument||!Array.isArray(r.settings?.cases)||!r.settings.cases.length)
   throw Error('Library revision বদলেছে। আবার বেছে নাও।');
  const {next,count}=planLibraryLegCopy(into,fixSettings(r.settings),destination);
  if(new TextEncoder().encode(JSON.stringify(next)).length>131072)throw Error('কপি করলে Builder-এর আকার 128 KiB-এর বেশি হবে।');
  if(!current())return;
  S=next;copyTarget=next.cases[destination];markDraftChanged();renderBuild();
  toastMsg(count+'টি লেগ যোগ হয়েছে · '+copyTarget.name+'। আগের লেগ ও সেটিংস বদলায়নি।');
 }catch(e){if(current())toastMsg(e.message);}
 finally{setBuilderBusy(false);}
}
copyLegs.onclick=importLibraryLegs;

load.onclick=()=>loadSavedRevision(items.get(library.value));
instrument.onchange=()=>{if(S&&user){instrumentState();markDraftChanged();renderBuild();}};
label.oninput=()=>markDraftChanged();
function backtestDraftKey(){
  if(!S)return null;
  const {from,to,...general}=S.general;
  return JSON.stringify([label.value.trim(),instrument.value,{...S,general}]);
}
function clearBuilderBacktestOutput(){
  actions.hidden=true;actions.replaceChildren();
}
function resetBuilderBacktestPending(){
  if(builderBacktestPending){builderBacktestPending=null;setBuilderBusy(false);}
}
function clearSavedActions(){
  savedRevision=null;savedBacktestDraft=null;clearBuilderBacktestOutput();payoffBox.replaceChildren();
}
function markDraftChanged(){
  if(!S)return;
  dirty=true;
  if(managedBuilder&&savedRevision&&savedBacktestDraft===backtestDraftKey()){
    clearBuilderBacktestOutput();payoffBox.replaceChildren();
  }else clearSavedActions();
}
function showSavedActions(r){
  clearSavedActions();savedRevision=r;savedBacktestDraft=backtestDraftKey();
  if(!managedBuilder){actions.append(savedBacktestPanel(r,actions));actions.hidden=false;}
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
function gbChatContextLabel(){
 const context=gbChartContext(),draft=gbDraftVisible(),report=gbReportVisible(),text=gbChatEl('gbContext');
 text.textContent=draft?'এই Builder-এর বর্তমান ড্রাফট · '+(label.value.trim()||'নাম দেওয়া হয়নি')+' · '+INAME()
  :report?'খোলা Backtest Results · '+resultRow.name+' · '+resultRow.snapshot_hash.slice(0,12)
  :context?'খোলা ইন্সট্রুমেন্ট · '+context.exchange+':'+context.symbol:'Selected chart context is not in use. You can type an instrument explicitly.';
 gbChatEl('gbReviewDraft').hidden=!draft;gbChatEl('gbTuneDraft').hidden=!(draft||report);
 gbChatEl('gbReadChart').hidden=!context;
}

function gbPopupReset(){
 gbBacktestEvidence=null;
 gbChatEl('gbResult').replaceChildren();
}
function gbCloseBuilderChat(){
 const target=gbChatReturnFocus;
 gbBuilderAsk++;gbChatHints=null;gbChatPanel.hidden=true;gbChatPointer=null;
 gbChatEl('gbLauncher').setAttribute('aria-expanded','false');
 gbChatEl('gbSubmit').disabled=false;
 if(gbChatOwner()&&target?.isConnected&&target.getClientRects().length)target.focus({preventScroll:true});
}
function gbOpenBuilderChat(){
 const owner=gbChatOwner();
 if(!owner||(!managedBuilder&&!gbDraftVisible()))return;
 const req=++gbBuilderAsk;gbChatHints=null;
 gbChatSession();gbChatReturnFocus=document.activeElement;gbChatPanel.hidden=false;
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
    resultRow?.strategy_id!==identity.strategy_id||resultRow.snapshot_hash!==identity.snapshot_hash||
    !r||r.backtest_performed!==true||r.execution_eligible!==false||r.live_orders_enabled!==false||
    r.strategy_id!==identity.strategy_id||r.snapshot_hash!==identity.snapshot_hash)return;
 const a=r.result?.stats?.all,m=r.result?.meta,d=r.dataset;
 if(!a||!m||!d||!Array.isArray(r.result.trades)||!Number.isInteger(a.n)||a.n<0||
    a.n!==r.result.trades.length||!Number.isInteger(m.days)||m.days<1||
    ![a.net,a.dd,a.win].every(Number.isFinite))return;
 const tradedDays=new Set(r.result.trades.map(t=>t.date).filter(x=>typeof x==='string')).size;
 gbChatSession();
 const draftAtReceipt=S&&!dirty&&savedRevision?.strategy_id===identity.strategy_id&&
    savedRevision.snapshot_hash===identity.snapshot_hash?JSON.stringify(S):null;
 const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)?x:null;
 const equity=r.result.equity, tradeNet=r.result.trades.map(t=>t.net);
 const snapshot=values=>Array.isArray(values)&&values.length===a.n&&values.length>0&&values.every(Number.isFinite)?values.slice():null;
 const sampleStats=x=>x&&Number.isInteger(x.n)&&x.n>=0&&Number.isFinite(x.net)?{n:x.n,net:x.net}:null;
 gbBacktestEvidence={gen:epoch,uid:user.uid,panel,identity,draftAtReceipt,
    n:a.n,net:a.net,dd:Math.abs(a.dd),win:a.win,days:m.days,tradedDays,
    datasetSha:typeof d.dataset_sha256==='string'&&/^[0-9a-f]{64}$/.test(d.dataset_sha256)?d.dataset_sha256:null,
    first:day(m.from),last:day(m.to),split:day(m.split_date),
    train:sampleStats(r.result.stats?.train),test:sampleStats(r.result.stats?.test),
    equity:snapshot(equity),tradeNet:snapshot(tradeNet),
    skipped:m.skipped&&typeof m.skipped==='object'?Object.values(m.skipped).reduce((total,v)=>total+(Number.isInteger(v)&&v>0?v:0),0):0};
 // The standalone Builder chat bridge also uses the evidence below.
 if(typeof gbAdvisorRefresh==='function')gbAdvisorRefresh();
 if(!gbChatPanel.hidden)gbChatContextLabel();
 return gbBacktestEvidence;
}
function gbForgetVisibleBacktest(panel){
 if(gbBacktestEvidence?.panel!==panel)return;
 gbBacktestEvidence=null;gbChatEl('gbResult').replaceChildren();
 if(managedBuilder&&typeof gbAdvisorRefresh==='function')gbAdvisorRefresh();
 if(!gbChatPanel.hidden)gbChatContextLabel();
}
function gbTuneVisibleBacktest(){
 const r=gbBacktestEvidence;
 if(!gbReportVisible())
  return {summary:'এই স্ক্রিনে মেলানো ব্যাকটেস্ট রিপোর্ট সামনে নেই। সেভ করা রিভিশনের Backtest Results চালিয়ে রিপোর্টটা খোলা রাখো।',notes:[]};
 const summary=(resultRow.name||'Saved revision')+' · '+r.identity.snapshot_hash.slice(0,12)+': '+r.days+' সেশনে '+r.n+'টি ট্রেড · নেট ₹'+r.net+' · ড্রডাউন ₹'+r.dd+' · জয় '+r.win+'%।';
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
gbChatEl('gbLauncher').onclick=gbOpenBuilderChat;
gbChatEl('gbClose').onclick=gbCloseBuilderChat;
gbChatPanel.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();gbCloseBuilderChat();}});
for(const [id,command] of [['gbReviewDraft','আমার স্ট্র্যাটেজিটা চেক করো'],['gbTuneDraft','ব্যাকটেস্ট রিপোর্টটা দেখে স্ট্র্যাটেজি টিউন করো'],['gbReadChart','research']])
 gbChatEl(id).onclick=()=>{gbChatEl('gbCommand').value=command;gbChatEl('gbForm').requestSubmit();};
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
  if(scope.task==='news'||(managedBuilder&&['research','risk','regime','structure'].includes(scope.task))){
   const result=await api('/api/workspace/gb-ai/command',{command,context:scope.instrument===context?context:null});
   if(!active())return;
   const same=(a,b)=>a&&b?a.exchange===b.exchange&&a.symbol===b.symbol:!a&&!b;
   if(result.task!==scope.task||result.execution_eligible!==false||result.live!==false||
      !same(result.instrument,scope.instrument)||!Array.isArray(result.evidence)||result.evidence.length>50)
     throw Error('ইন্সট্রুমেন্ট বা ডেটার রসিদ মেলেনি।');
   if(scope.task==='news')gbAppendNews(view,result);
   else{
    if(result.instrument)view.append(node('p',result.instrument.exchange+':'+result.instrument.symbol));
    if(result.source)view.append(node('p','Stored evidence · '+result.source+' · '+(result.as_of??'Date unavailable')));
    for(const item of result.evidence){
     if(typeof item?.label!=='string'||!['string','number','boolean'].includes(typeof item.value)&&item.value!=null)
      throw Error('ডেটার রসিদ পড়া যায়নি।');
     view.append(node('p',item.label+': '+(item.value??'Unavailable')));
    }
   }
   gbChatBubble('assistant',result.message);return;
  }
  if(scope.task==='swing_review'&&managedBuilder){
   gbChatBubble('assistant','নির্দিষ্ট চার্টের Swing evidence দেখতে Instrument Home-এর Swing evidence খোলো। এই চ্যাট লাইভ এন্ট্রি নিশ্চিত করে না।');return;
  }
  gbChatBubble('assistant',managedBuilder?'শেয়ারের খবর, research NSE:RELIANCE, বা Builder-এ বর্তমান ড্রাফট চেক করতে বলো।'
   :'বর্তমান ড্রাফট চেক, খোলা ব্যাকটেস্ট রিপোর্ট বা কোনো শেয়ারের খবর নিয়ে জিজ্ঞেস করো।');
 }catch(e){if(active())gbChatBubble('assistant',e.message);}
 finally{if(ask===gbBuilderAsk&&owner===gbChatOwner()&&!gbChatPanel.hidden)gbChatEl('gbSubmit').disabled=false;}
};
"""

_QUANT_BUILDER_HOST = r"""
const resultsChoice=document.getElementById('quantResultsChoice'),resultsReport=document.getElementById('quantResultsReport');
const resultsStatus=document.getElementById('quantResultsStatus');
const advisor=id=>document.getElementById('quantAdvisor'+id);
const advisorOpen=advisor('Open'),advisorBack=advisor('Back'),advisorDetail=advisor('Detail'),advisorEvidence=advisor('Evidence');
const resultsMain=document.getElementById('quantResultsMain');
function gbAdvisorClose(focus=false){
 advisorDetail.hidden=true;resultsMain.hidden=false;advisorEvidence.replaceChildren();
 if(focus&&!advisorOpen.disabled)advisorOpen.focus({preventScroll:true});
}
function gbAdvisorRefresh(){
 const r=gbReportVisible()?gbBacktestEvidence:null;
 advisorOpen.disabled=!r;
 advisor('Summary').textContent=r?resultRow.name+' · '+r.days+' sessions · '+r.n+' trades · Net ₹'+r.net+' · Drawdown ₹'+r.dd+' · Win '+r.win+'%':
  'Run a saved revision to see Advisor evidence.';
 if(!advisorDetail.hidden)gbAdvisorClose();
}
function gbAdvisorPlot(title,values){
 const section=node('section','');section.append(node('h4',title));
 if(!values){section.append(node('p','This series is unavailable in the selected result.'));return section;}
 let low=0,high=0;
 for(const v of values){low=Math.min(low,v);high=Math.max(high,v);}
 const y=v=>118-106*(v-low)/(high-low||1),x=i=>8+504*i/Math.max(1,values.length-1);
 const svgEl=(tag,attrs)=>{const e=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e;};
 const svg=svgEl('svg',{viewBox:'0 0 520 128',width:'100%',role:'img','aria-label':title+' from the selected historical simulation'});
 const step=Math.max(1,Math.ceil(values.length/600)),points=[];
 for(let i=0;i<values.length;i+=step){
  let lo=i,hi=i;
  for(let j=i+1;j<Math.min(i+step,values.length);j++){if(values[j]<values[lo])lo=j;if(values[j]>values[hi])hi=j;}
  for(const j of [...new Set([i,lo,hi,Math.min(i+step,values.length)-1])].sort((a,b)=>a-b))
   points.push(x(j)+','+y(values[j]));
 }
 svg.append(svgEl('line',{x1:8,x2:512,y1:y(0),y2:y(0),stroke:'currentColor','stroke-dasharray':'3 4',opacity:.35}),
  svgEl('polyline',{points:points.join(' '),fill:'none',stroke:'#39dc8c','stroke-width':2}));
 if(values.length===1)svg.append(svgEl('circle',{cx:x(0),cy:y(values[0]),r:3,fill:'#39dc8c'}));
 section.append(svg,node('p','₹'+low+' to ₹'+high+' · '+values.length+' trades in source order'+
  (step>1?' · plot preserves each segment’s high and low.':'.')));
 return section;
}
advisorBack.onclick=()=>gbAdvisorClose(true);
advisorOpen.onclick=()=>{
 if(!gbReportVisible())return;
 const r=gbBacktestEvidence, a=node('section','');
 a.append(node('h4','Selected historical result'),
  node('p',resultRow.name+' · '+resultRow.instrument+' · revision '+r.identity.snapshot_hash.slice(0,12)),
  node('p',(r.first&&r.last?r.first+' → '+r.last+' · ':'')+r.days+' sessions · '+r.n+' trades across '+r.tradedDays+' trade days.'),
  node('p',gbTuneVisibleBacktest().summary));
 for(const text of gbTuneVisibleBacktest().notes)a.append(node('p',text));
 const tested=node('section','');
 tested.append(node('h4','Train/test evidence in this result'));
 if(r.split&&r.train&&r.test)tested.append(node('p','Split '+r.split+' · TRAIN: '+r.train.n+' trades, net ₹'+r.train.net+
  ' · TEST: '+r.test.n+' trades, net ₹'+r.test.net+'. This is the baseline split, not candidate validation.'));
 else tested.append(node('p','A train/test split is not available for this result.'));
 const modes=node('section','');modes.append(node('h4','Advice profiles'),
  node('p','This result contains baseline evidence only. Candidate settings and Apply to Builder are unavailable until a separate profile has verified research.'));
 for(const [name,meaning] of [['Safe','Lower drawdown target'],['Balanced','Balance of return and drawdown'],
  ['Aggressive','Higher return target']]){
  const line=node('article','');line.append(node('h5',name),node('p',meaning+' · No validated profile for this result.'));modes.append(line);
 }
 advisorEvidence.replaceChildren(a,gbAdvisorPlot('Cumulative simulated net P&L',r.equity),
  gbAdvisorPlot('Simulated net P&L per trade',r.tradeNet),tested,modes);
 resultsMain.hidden=true;advisorDetail.hidden=false;advisor('DetailTitle').focus({preventScroll:true});
};
// Private handoff for a future authenticated Advisor response. Deliberately not
// reachable from a DOM event, chat text, a global object or an unverified profile.
const gbAdvisorDigest=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
function gbAdvisorProfileMatches(receipt,evidence,row,profile){
 const draft=receipt?.builder_draft;
 return Boolean(evidence&&row&&gbAdvisorDigest(evidence.datasetSha)&&gbAdvisorDigest(row.snapshot_hash)&&
  ['safe','bal','agg'].includes(profile)&&
  receipt?.owner_id===evidence.uid&&receipt.strategy_id===evidence.identity.strategy_id&&
  receipt.snapshot_hash===evidence.identity.snapshot_hash&&row.strategy_id===receipt.strategy_id&&
  row.snapshot_hash===receipt.snapshot_hash&&row.instrument===receipt.instrument&&
  receipt.dataset_sha256===evidence.datasetSha&&receipt.candidate_validated===true&&
  receipt.historical_only===true&&receipt.execution_eligible===false&&receipt.live_orders_enabled===false&&
  draft?.profile===profile&&draft.scope==='selected_case_only'&&draft.historical_only===true&&
  draft.execution_eligible===false&&gbAdvisorDigest(draft.settings_sha256)&&
  Number.isInteger(draft.case_index)&&draft.case_index>=0&&
  typeof draft.settings_json==='string'&&draft.settings_json.length>0&&draft.settings_json.length<=131072);
}
const gbAdvisorSettingsKey=value=>JSON.stringify(value,(_key,item)=>
 item&&typeof item==='object'&&!Array.isArray(item)?Object.fromEntries(Object.keys(item).sort().map(k=>[k,item[k]])):item);
async function gbAdvisorHandoffSettings(receipt,source){
 const raw=receipt.builder_draft;
 try{
  const bytes=new TextEncoder().encode(raw.settings_json);
  if(bytes.byteLength>131072)return null;
  const sha=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');
  if(sha!==raw.settings_sha256)return null;
  const decoded=JSON.parse(raw.settings_json,(key,value)=>{
   if(['__proto__','constructor','prototype'].includes(key))throw Error('Unsupported strategy field');
   return value;
  });
  const ix=raw.case_index;
  if(!decoded||Array.isArray(decoded)||Object.keys(decoded).sort().join(',')!=='cases,general,ind'||
     !decoded.general||Array.isArray(decoded.general)||typeof decoded.general!=='object'||
     !decoded.ind||Array.isArray(decoded.ind)||typeof decoded.ind!=='object'||
     !Array.isArray(decoded.cases)||!Array.isArray(source?.cases)||decoded.cases.length!==source.cases.length||
     decoded.cases.length>32||!source.cases[ix]?.on||!decoded.cases[ix]?.on||
     decoded.general.mapped_series||source.general?.mapped_series)return null;
  const previous=fixSettings(source),next=fixSettings(decoded);
  const key=gbAdvisorSettingsKey;
  if(key(previous.general)!==key(next.general)||next.cases.some((c,i)=>i!==ix&&key(c)!==key(previous.cases[i]))||
     key(next)===key(previous)||next.cases.some(c=>conditionGroupSummary(c.entry).error||conditionGroupSummary(c.exit).error))
    return null;
  return next;
 }catch(_){return null;}
}
async function gbStageAdvisorDraft(evidence,receipt,profile){
 const row=resultRow;
 if(!managedBuilder||busy||!gbReportVisible()||gbBacktestEvidence!==evidence||
    !gbAdvisorProfileMatches(receipt,evidence,row,profile))return false;
 const owner=user.uid,rev=scopeRevision,gen=epoch,original=S,before=gbAdvisorSettingsKey(S),
   oldName=label.value,oldInstrument=instrument.value,wasDirty=dirty,oldSaved=savedRevision;
 const current=()=>gbReportVisible()&&gbBacktestEvidence===evidence&&resultRow===row&&owner===user?.uid&&
  rev===scopeRevision&&gen===epoch&&original===S&&before===gbAdvisorSettingsKey(S)&&
  oldName===label.value&&oldInstrument===instrument.value&&wasDirty===dirty&&oldSaved===savedRevision&&
  gbAdvisorProfileMatches(receipt,evidence,row,profile);
 setBuilderBusy(true);
 try{
  // This route is an owner-checked immutable read, not a strategy mutation.
  const exported=await api('/api/workspace/strategies/export',{strategy_id:row.strategy_id});
  if(!current()||exported.strategy_id!==row.strategy_id||exported.snapshot_hash!==row.snapshot_hash||
     exported.instrument!==row.instrument||!exported.settings)return false;
  const next=await gbAdvisorHandoffSettings(receipt,exported.settings);
  if(!next||!current()||!discard()||!current())return false;
  label.value=row.name;instrument.value=row.instrument;instrumentState();
  S=next;dirty=true;clearSavedActions();renderBuild();gbForgetVisibleBacktest(evidence.panel);
  showQuantPage('quant-builder');toastMsg('Advisor settings are in the unsaved Builder draft. The Library revision and orders are unchanged.');
  return true;
 }catch(_){return false;}
 finally{if(gen===epoch&&rev===scopeRevision)setBuilderBusy(false);}
}
const quickBacktest=document.getElementById('quantBuilderBacktest');
quickBacktest.onclick=async()=>{
 if(!builderScope||user?.uid!==builderScope||gbChatPage!=='quant-builder'||editor.hidden||busy)return;
 const saved=savedRevision,fingerprint=backtestDraftKey();
 if(!saved||!fingerprint||fingerprint!==savedBacktestDraft){
  toastMsg('Backtest করতে আগে Strategy Library-তে ড্রাফটটা সেভ করো।');
  const save=Array.from(document.querySelectorAll('#t-build button')).find(b=>b.textContent==='Save to Secure Library');
  (save||label).focus();
  return;
 }
 const from=S.general.from??'',to=S.general.to??'';
 if((from&&!payoffDay(from))||(to&&!payoffDay(to))||(from&&to&&from>to)){
  toastMsg('সাধারণ সেটিংসে শুরুর ও শেষের তারিখ ঠিক করো।');return;
 }
 const gen=epoch,scope=scopeRevision,identity={strategy_id:saved.strategy_id,snapshot_hash:saved.snapshot_hash};
 const output=node('div','Backtest চলছে…');
 output.setAttribute('role','status');output.setAttribute('tabindex','-1');
 actions.replaceChildren(output);actions.hidden=false;builderBacktestPending=output;setBuilderBusy(true);
 const current=()=>gen===epoch&&scope===scopeRevision&&savedRevision===saved&&
   gbChatPage==='quant-builder'&&!editor.hidden&&actions.contains(output)&&
   backtestDraftKey()===fingerprint&&(S.general.from??'')===from&&(S.general.to??'')===to;
 output.focus({preventScroll:true});output.scrollIntoView({block:'start',behavior:'instant'});
 try{
  const r=await api('/api/workspace/backtest/saved',{...identity,normal_from:from,normal_to:to});
  if(!current())return;
  if(r.strategy_id!==saved.strategy_id||r.snapshot_hash!==saved.snapshot_hash||
     r.instrument!==saved.instrument||!['existing_archive','private_upstox','private_legacy'].includes(r.archive_source)||
     (r.archive_source!=='existing_archive'&&(r.dataset?.source_policy!=='owner_private_upstox'||
       r.dataset?.option_family!==(r.archive_source==='private_legacy'?'private_legacy_sqlite_paise':'private_provider_exact')||
       r.dataset?.dataset_hash_kind!=='owner_private_attested_input_v2'||r.dataset?.calendar_verified!==true||
       r.dataset?.scope?.instrument!==saved.instrument||r.dataset?.scope?.spot_source!=='owner_private_upstox'||
       (from&&r.dataset?.scope?.first!==from)||(to&&r.dataset?.scope?.last!==to)))||
     r.normal_dates?.first!==from||r.normal_dates?.last!==to||
     r.execution_eligible!==false||r.live_orders_enabled!==false||!r.dataset)
   throw Error('Invalid historical result scope');
  paintSavedBacktest(r,saved,output,identity,null);
 }catch(e){if(current())output.textContent='Backtest চালানো যায়নি: '+e.message;}
 finally{if(builderBacktestPending===output)resetBuilderBacktestPending();}
};
let resultRevision=0,bootTask=null,resultRow=null;
function resetQuantBacktest(){
 if(gbBacktestEvidence)gbForgetVisibleBacktest(gbBacktestEvidence.panel);
 ++resultRevision;resultsChoice.replaceChildren(new Option('Choose a saved revision',''));
 resultsChoice.disabled=true;resultsReport.replaceChildren();resultsStatus.textContent='';resultRow=null;
}
function quantBacktestChoice(){
 if(gbBacktestEvidence)gbForgetVisibleBacktest(gbBacktestEvidence.panel);
 const row=items.get(resultsChoice.value);resultsReport.replaceChildren();resultRow=row||null;
 if(!row||!builderScope){resultsStatus.textContent='Choose a saved Strategy Library revision.';return;}
 resultsStatus.textContent=row.name+' · '+row.instrument+' · '+row.snapshot_hash;
 const receipt= savedBacktestPanel(row,resultsReport);receipt.open=true;resultsReport.append(receipt);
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
   resultsReport.replaceChildren();resultRow=null;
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
  library.value=saved.strategy_id;syncLegCopy();
  await loadSavedRevision(saved);
 }catch(e){toastMsg(e.message);}
}
const followPage=page=>{
 if(gbChatPage!==page){if(gbChatPage==='quant-builder')clearBuilderBacktestOutput();
  if(gbChatPage==='res')gbAdvisorClose();gbCloseBuilderChat();}
 gbChatPage=page;
 if(page==='res')gbAdvisorRefresh();
};
const openSavedInResults=row=>{followPage('res');return showResults(row);};
document.getElementById('quantResultsRefresh').onclick=()=>showResults();
document.getElementById('quantCopilotOpen').onclick=gbOpenBuilderChat;
return {
 bind(snapshot){
  const valid=typeof snapshot?.uid==='string'&&snapshot.uid&&typeof snapshot.username==='string'&&
   ['owner','trader','researcher','team_lead'].includes(snapshot.role);
  const uid=valid?snapshot.uid:null;
  managedViewer=valid?{uid,username:snapshot.username,role:snapshot.role}:null;
  if(uid===builderScope)return;
  if(!uid||builderScope&&builderScope!==uid||user&&user.uid!==uid){clear();resetQuantBacktest();}
  builderScope=uid;++scopeRevision;bootTask=null;
 },
 suspend(){
  managedViewer=null;++scopeRevision;++resultRevision;bootTask=null;editor.hidden=true;resetBuilderBacktestPending();clearBuilderBacktestOutput();
  if(gbBacktestEvidence)gbForgetVisibleBacktest(gbBacktestEvidence.panel);gbAdvisorClose();gbCloseBuilderChat();
 },
 show(page){
  followPage(page);
  if(page==='quant-builder')readyEditor();
  else if(page==='res')showResults();
 },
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
    controls += "\nconst renderOriginalBuild=renderBuild;\nrenderBuild=()=>{renderOriginalBuild();syncLegCopy();};\n"
    # Document-local draft tracking; platform mutation remains owner-scoped.
    core += "\npersist = markDraftChanged;\n"
    payoff = (_BUILDER_ROOT / "ui/js/50_sell_lab.js").read_text(encoding="utf-8")
    prefix="const quantBuilder=(()=>{\nconst managedBuilder=true;\n" if managed else "(()=>{\nconst managedBuilder=false;\n"
    return (prefix + _BUILDER_APP + core + "\n" + controls + "\n" + payoff +
            "\n" + LAB_TABLE_JS + BACKTEST_JS + CHAT_CORE_JS + PROMPT_JS + _BUILDER_GB_AI_JS + "\nMETA=" +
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

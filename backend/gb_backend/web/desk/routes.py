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
_BUILDER_PAGE = """<!doctype html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Strategy Builder · Green Bull</title><link rel="stylesheet" href="/desk.css">
<link rel="stylesheet" href="/strategy-builder.css"><script defer src="/strategy-builder.js"></script>
<main class="gb-builder"><header class="desk-brand"><div><span class="desk-brand-kicker">GREEN BULL</span>
<h1>Strategy Builder</h1></div><a href="/">Workspace</a><a href="/#deskLibrary">Strategy Library</a></header>
<p id="status" role="status" aria-live="polite">সেশন যাচাই চলছে…</p>
<section id="builderEditor" hidden><p id="builderPrincipal"></p>
<div class="builder-toolbar"><label>স্ট্র্যাটেজির নাম<input id="builderName" maxlength="100" autocomplete="off" required></label>
<label>ইন্সট্রুমেন্ট<select id="builderInstrument"><option value="N50">Nifty 50</option><option value="BN">Bank Nifty</option>
<option value="FIN">Fin Nifty</option><option value="SEN">Sensex</option></select></label>
<label>Strategy Library<select id="builderLibrary"><option value="">কোনো স্ট্র্যাটেজি বাছা হয়নি</option></select></label>
<button id="builderLoad" type="button">Load into Builder</button></div>
<div id="builderSavedActions"></div><div id="t-build"></div><div id="builderPayoff"></div></section></main></html>"""
_BUILDER_CSS = """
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
const names={N50:'Nifty 50',BN:'Bank Nifty',FIN:'Fin Nifty',SEN:'Sensex'};
const editor=document.getElementById('builderEditor'),status=document.getElementById('status');
const label=document.getElementById('builderName'),instrument=document.getElementById('builderInstrument');
const library=document.getElementById('builderLibrary'),load=document.getElementById('builderLoad');
const toastMsg=t=>{status.textContent=t;};
const actions=document.getElementById('builderSavedActions'),payoffBox=document.getElementById('builderPayoff');
const node=(tag,t)=>h(tag,{},t);
let user=null,items=new Map(),busy=false,dirty=false,epoch=0,savedRevision=null;
const INAME=()=>names[instrument.value];
const discard=()=>!dirty||confirm('বর্তমান অসম্পূর্ণ ড্রাফট বদলাতে চাও?');
const clear=()=>{
  epoch++;user=null;S=null;dirty=false;items.clear();editor.hidden=true;
  label.value='';instrument.value='N50';library.replaceChildren(new Option('কোনো স্ট্র্যাটেজি বাছা হয়নি',''));
  document.getElementById('builderPrincipal').textContent='';
  document.getElementById('t-build').replaceChildren();clearSavedActions();
};
async function api(path,body){
  const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',
    cache:'no-store',redirect:'error',...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
  let out;
  try{out=JSON.parse(await response.text(),(key,value)=>{
    if(['__proto__','constructor','prototype'].includes(key))throw Error('Invalid strategy field');
    return value;
  });}catch(e){throw Error('সার্ভারের উত্তর পড়া যায়নি।');}
  if(response.status===401){clear();throw Error('Workspace-এ ফিরে সাইন ইন করো।');}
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
  const reply=await api('/api/workspace/strategies');
  if(gen!==epoch)return;
  if(!Array.isArray(reply.items))throw Error('Strategy Library পড়া যায়নি।');
  items=new Map(reply.items.filter(x=>Object.hasOwn(names,x.instrument)).map(x=>[x.strategy_id,x]));
  library.replaceChildren(new Option('কোনো স্ট্র্যাটেজি বাছা হয়নি',''),...Array.from(items.values(),
      row=>new Option(row.name+' · '+names[row.instrument],row.strategy_id)));
  load.disabled=!items.size;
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
  busy=true;toastMsg('সেভ হচ্ছে…');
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
    try{await refreshLibrary(gen);library.value=r.strategy_id;}catch(_){/* Save already confirmed. */}
  }catch(e){toastMsg(e.message);}
  finally{busy=false;}
}
async function loadSavedRevision(row){
  if(!row||!user||busy||!discard())return;
  const gen=epoch;busy=true;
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
  finally{busy=false;}
}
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
  actions.append(node('p','Saved revision · '+r.name),savedBacktestPanel(r,actions));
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
    const me=await identity();user=me;
    const gen=epoch;setBase(1);instrumentState();S=fixSettings(null);renderBuild();
    document.getElementById('builderPrincipal').textContent=me.username+' · '+me.role;
    editor.hidden=false;toastMsg('স্ট্র্যাটেজি তৈরি করো, অথবা Strategy Library থেকে লোড করো।');
    await refreshLibrary(gen);
    if(gen!==epoch||!window.location.hash)return;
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
  if(!user)return;
  editor.hidden=true;
  if(document.visibilityState!=='visible')return;
  try{await check();editor.hidden=false;}catch(e){toastMsg(e.message);}
});
window.addEventListener('pageshow',async e=>{
  if(!e.persisted||!user)return;
  editor.hidden=true;
  try{await check();editor.hidden=false;}catch(err){toastMsg(err.message);}
});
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


@lru_cache(maxsize=1)
def builder_javascript():
    """Serve the exact inputs and controls used by the existing Builder."""
    metadata = builder_rule_metadata()
    core = (_BUILDER_ROOT / "ui/js/00_core.js").read_text(encoding="utf-8")
    controls = (_BUILDER_ROOT / "ui/js/10_build.js").read_text(encoding="utf-8")
    # Document-local draft tracking; platform mutation remains owner-scoped.
    core += "\npersist = markDraftChanged;\n"
    payoff = (_BUILDER_ROOT / "ui/js/50_sell_lab.js").read_text(encoding="utf-8")
    return ("(() => {\n" + _BUILDER_APP + core + "\n" + controls + "\n" + payoff +
            "\n" + LAB_TABLE_JS + BACKTEST_JS + "\nMETA=" +
            json.dumps(metadata, ensure_ascii=True) + ";\n" +
            "openPayoff=savedPayoff;\n" +
            "boot();\n})();\n")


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
                body,media_type=_BUILDER_CSS,"text/css"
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

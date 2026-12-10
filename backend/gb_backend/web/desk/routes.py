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
from .client import JS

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
<div id="t-build"></div></section></main></html>"""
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
let user=null,items=new Map(),busy=false,dirty=false,sessionEpoch=0;
const INAME=()=>names[instrument.value];
const discard=()=>!dirty||confirm('বর্তমান অসম্পূর্ণ ড্রাফট বদলাতে চাও?');
const clear=()=>{
  sessionEpoch++;user=null;S=null;dirty=false;items.clear();editor.hidden=true;
  label.value='';instrument.value='N50';library.replaceChildren(new Option('কোনো স্ট্র্যাটেজি বাছা হয়নি',''));
  document.getElementById('builderPrincipal').textContent='';
  document.getElementById('t-build').replaceChildren();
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
  if(gen!==sessionEpoch)return;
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
  const gen=sessionEpoch,owner=user.uid,inst=instrument.value,settings=JSON.parse(JSON.stringify(S));
  if(!confirm('এই ড্রাফটটি '+user.username+'-এর Strategy Library-তে নতুন private revision হিসেবে সেভ হবে।'))return;
  busy=true;toastMsg('সেভ হচ্ছে…');
  try{
    await check();
    if(gen!==sessionEpoch)return;
    const draft=JSON.stringify(settings);
    if(new TextEncoder().encode(draft).length>131072)throw Error('স্ট্র্যাটেজি সর্বোচ্চ 128 KiB হতে পারে।');
    const r=await api('/api/workspace/strategies/save',{name,instrument:inst,settings,principal_uid:owner});
    if(gen!==sessionEpoch)return;
    if(r.instrument!==inst||r.is_public!==false||typeof r.strategy_id!=='string')throw Error('সেভের রসিদ মেলেনি। Library দেখে নাও।');
    if(label.value.trim()===name&&instrument.value===inst&&JSON.stringify(S)===draft)dirty=false;
    toastMsg('সেভ হয়েছে · '+r.name+'. Library থেকে এই revision-এ Backtest বা Trading খোলো।');
    try{await refreshLibrary(gen);library.value=r.strategy_id;}catch(_){/* Save already confirmed. */}
  }catch(e){toastMsg(e.message);}
  finally{busy=false;}
}
load.onclick=async()=>{
  const row=items.get(library.value);
  if(!row||!user||busy||!discard())return;
  const gen=sessionEpoch;busy=true;
  try{
    await check();
    const r=await api('/api/workspace/strategies/export',{strategy_id:row.strategy_id});
    await check();
    if(gen!==sessionEpoch)return;
    if(r.snapshot_hash!==row.snapshot_hash||r.strategy_id!==row.strategy_id||r.instrument!==row.instrument||
       !r.settings||r.settings.general?.mapped_series)throw Error('এই রিভিশনটি লোড করার আগে Library আবার খোলো।');
    const draft=fixSettings(r.settings);
    label.value=r.name;instrument.value=r.instrument;instrumentState();
    S=draft;dirty=false;renderBuild();
    toastMsg('Library revision লোড হয়েছে। এডিট করলে আসলটা বদলাবে না।');
  }catch(e){toastMsg(e.message);}
  finally{busy=false;}
};
instrument.onchange=()=>{if(S&&user){instrumentState();dirty=true;renderBuild();}};
editor.addEventListener('input',()=>{if(S)dirty=true;});
function markDraftChanged(){
  if(S)dirty=true;
}
window.addEventListener('beforeunload',event=>{
  if(dirty){event.preventDefault();event.returnValue='';}
});
async function boot(){
  try{
    const me=await identity();user=me;
    const gen=sessionEpoch;setBase(1);instrumentState();S=fixSettings(null);renderBuild();
    document.getElementById('builderPrincipal').textContent=me.username+' · '+me.role;
    editor.hidden=false;toastMsg('স্ট্র্যাটেজি তৈরি করো, অথবা Strategy Library থেকে লোড করো।');
    await refreshLibrary(gen);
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
def builder_javascript():
    """Serve the exact inputs and controls used by the existing Builder."""
    settings = runpy.run_path(str(_BUILDER_ROOT / "src_py/40_settings.py"),
                              init_globals={"BASE_TF": 1, "copy": copy})
    indicators = ast.parse((_BUILDER_ROOT / "src_py/20_indicators.py").read_text(encoding="utf-8"))
    choices = {node.targets[0].id.lower(): ast.literal_eval(node.value)
               for node in indicators.body if isinstance(node, ast.Assign)
               and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id in {"SOURCES", "OPS"}}
    if choices.keys() != {"sources", "ops"}:
        raise ValueError("Builder rule metadata is incomplete")
    metadata = dict(choices, defaults=settings["default_settings"](), case=settings["default_case"](),
                    slot=settings["slot"](), case_templates=settings["case_templates"]())
    core = (_BUILDER_ROOT / "ui/js/00_core.js").read_text(encoding="utf-8")
    controls = (_BUILDER_ROOT / "ui/js/10_build.js").read_text(encoding="utf-8")
    # Document-local draft tracking; platform mutation remains owner-scoped.
    core += "\npersist = markDraftChanged;\n"
    return ("(() => {\n" + _BUILDER_APP + core + "\n" + controls + "\nMETA=" +
            json.dumps(metadata, ensure_ascii=True) + ";\n" +
            "openPayoff=()=>toastMsg('Save this revision and open it in Strategy Library to check verified historical data.');\n" +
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
            '<nav id="deskNavigation" aria-label="Workspace sections">',
            '<nav id="deskNavigation" aria-label="Workspace sections"><a href="/strategy-builder">Strategy Builder</a>',
            1),headers=SECURITY_HEADERS)
    return [Route(p,serve,methods=["GET"]) for p in ("/","/desk.js","/desk.css","/strategy-builder","/strategy-builder.js","/strategy-builder.css")]

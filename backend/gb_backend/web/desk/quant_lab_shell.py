"""Original Termux shell assembly for the integrated app, not a public route.

Keep the existing brand and styles, and substitute a same-origin boot script.
The release router must not select this template until all requested views are
wired. This assembly does not serve the legacy Termux HTTP backend.
"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import base64

from .research import DETAIL_HTML, LAB_TABLE_JS, SCAN_CSS, SCAN_HTML, SCAN_JS

_ROOT = Path(__file__).resolve().parents[4] / "builder" / "ui"

# Only the established local helper code; no legacy init, catalog or workers.
_HOME_LIBRARIES = ("00_core.js", "01_icons.js", "52_mkt_common.js")
HOME_JS = r"""
const GB_HOME_INDEX_NAMES=Object.freeze({N50:'NIFTY 50',BN:'BANK NIFTY',SEN:'SENSEX',FIN:'FIN NIFTY'});
function quantHomeSnapshot(result){
 const user=result?.session, watch=result?.home?.watchlist;
 if(result?.product!=='Green Bull The Quant Analysis Lab'||result.execution_eligible!==false||
    !user||typeof user.uid!=='string'||!user.uid||typeof user.username!=='string'||
    !['owner','trader','researcher','team_lead'].includes(user.role)||result.home?.market_session!=='unverified'||
    !Array.isArray(result.spot)||result.spot.length!==4)throw new Error('Invalid Quant Lab startup evidence');
 const rows=new Map();
 for(const x of result.spot){
  if(!x||!Object.hasOwn(GB_HOME_INDEX_NAMES,x.instrument)||rows.has(x.instrument)||
     x.source!=='upstox_spot'||x.live!==false||x.coverage_verified!==false||
     !['stored','unavailable'].includes(x.state))throw new Error('Invalid Quant Lab observation source');
  const last=x.last_observation;
  if(x.state==='stored'){
   if(!last||typeof last.close!=='string'||!/^\d{1,12}(?:\.\d{1,12})?$/.test(last.close)||
      !Number.isFinite(Number(last.close))||Number(last.close)<=0||typeof last.at!=='string'||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00\+05:30$/.test(last.at)||!Number.isFinite(Date.parse(last.at)))
    throw new Error('Invalid Quant Lab observation');
  }else if(last!==null)throw new Error('Unavailable market input cannot carry a price');
  rows.set(x.instrument,last);
 }
 if(!watch||!['available','unavailable'].includes(watch.state)||!Array.isArray(watch.items)||
    watch.items.length>8||(watch.state==='unavailable'&&watch.items.length))throw new Error('Invalid watchlist snapshot');
 for(const i of watch.items){
  if(!i||!['NSE','BSE'].includes(i.exchange)||typeof i.symbol!=='string'||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(i.symbol))
   throw new Error('Invalid watchlist instrument');
 }
 return {uid:user.uid,username:user.username,rows,watch};
}
function renderQuantHome(root,snapshot){
 const cards=h('div',{class:'idx'});
 for(const [id,name] of Object.entries(GB_HOME_INDEX_NAMES)){
  const item=snapshot.rows.get(id);
  cards.append(h('article',{class:'card icard','data-instrument':id},h('small',{},name),
    h('b',{},item?'₹'+Number(item.close).toLocaleString('en-IN',{maximumFractionDigits:4}):'—'),
    h('small',{},item?'Upstox archive · '+item.at.slice(0,16).replace('T',' ')+' IST':'Stored price unavailable')));
 }
 const mine=panel('ওয়াচলিস্ট',
   snapshot.watch.state==='unavailable'?emptyBox('warn','ওয়াচলিস্ট পড়া যায়নি'):
   snapshot.watch.items.length?h('div',{class:'list2'},snapshot.watch.items.map(i=>h('div',{class:'rowl'},
       h('span',{},i.symbol),h('small',{},i.exchange)))):emptyBox('star','ওয়াচলিস্ট খালি'));
 root.replaceChildren(ptitle('Dashboard','বাজার ও নিজের ওয়াচলিস্ট'),cards,
   h('div',{class:'note'},'সেভ করা দাম · লাইভ কোট নয় · বাজার খোলা কি না যাচাই করা হয়নি।'),mine);
}
let gbHomeGeneration=0;
async function bootQuantHome(){
 const root=$('#t-home'), price=$('#tick'), status=$('#dinfo');
 if(!root)return;
 const generation=++gbHomeGeneration;
 // Never render the previous account's page while a session is being checked.
 root.replaceChildren(ptitle('Dashboard','VPS-এর ডেটা যাচাই চলছে…'));
 if(price)price.replaceChildren();
 if(status)status.textContent='Checking session…';
 try{
  const response=await fetch('/api/workspace/quant-lab/startup',
   {method:'GET',credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error'});
  if(generation!==gbHomeGeneration)return;
  if(response.status===401){ root.replaceChildren(ptitle('সাইন ইন দরকার','আগের অ্যাকাউন্ট দিয়ে সাইন ইন করো।')); return; }
  if(!response.ok)throw new Error('Stored dashboard unavailable');
  const snapshot=quantHomeSnapshot(await response.json());
  if(generation!==gbHomeGeneration)return;
  renderQuantHome(root,snapshot);
  if(status)status.textContent=snapshot.username+' · VPS archive';
  return snapshot;
 }catch(_){
  if(generation!==gbHomeGeneration)return;
  root.replaceChildren(ptitle('Dashboard','VPS-এর সেভ করা ডেটা পাওয়া যায়নি।'));
  if(status)status.textContent='Stored inputs unavailable';
 }finally{$('#splash')?.remove();}
}
"""


SCAN_BRIDGE_JS = r"""
const quantScanner=(()=>{
 const $=id=>document.getElementById(id),node=(tag,t)=>h(tag,{},t);
 let epoch=0,principal=null,ready=false,open=false;
 const scanRowActions=[];
 const operations=new Map([
  ['/api/workspace/scans/library','GET'],['/api/workspace/scans/run','POST'],
  ['/api/workspace/scans/history','POST'],['/api/workspace/scans/save','POST'],
  ['/api/workspace/scans/archive','POST'],['/api/workspace/scans/strategy-setup','POST'],
  ['/api/workspace/strategies','GET']
 ]);
 async function api(path,body){
  const method=body===undefined?'GET':'POST';
  if(!principal||!ready||!open||operations.get(path)!==method)throw Error('Scanner unavailable');
  const owner=principal,requestEpoch=epoch;
  const response=await fetch(path,{method,credentials:'same-origin',mode:'same-origin',cache:'no-store',
   redirect:'error',headers:{'X-GB-Principal':owner,...(method==='POST'?{'Content-Type':'application/json'}:{})},
   ...(method==='POST'?{body:JSON.stringify(body)}:{})});
  if(requestEpoch!==epoch||owner!==principal)throw Error('Session changed');
  if([401,409].includes(response.status)){
   clearQuantSession();
   throw Error('Session changed');
  }
  const result=await response.json();
  if(!response.ok||result?.error)throw Error(result?.error||'Scanner unavailable');
  return result;
 }
""" + LAB_TABLE_JS + SCAN_JS + r"""

 $('labDetailClose').onclick=()=>$('labDetail').close();
 return {
  enable(uid){if(!uid||uid!==principal){epoch++;clearScan();resetSetupScan();if($('labDetail').open)$('labDetail').close();}
   principal=uid;ready=!!uid;},
  suspend(){ready=false;if($('labDetail').open)$('labDetail').close();},
  show(active){open=active;$('workspace').hidden=!active;if(!active&&$('labDetail').open)$('labDetail').close();},
  refresh:refreshScanLibrary
 };
})();
let gbQuantPage='home';
function showQuantPage(page,loadLibrary=false){
 gbQuantPage=page;
 const scanning=page==='scan';
 $('#t-home').hidden=scanning;
 $('#t-scan').hidden=!scanning;
 quantScanner.show(scanning);
 $('#quantNavHome').setAttribute('aria-pressed',String(!scanning));
 $('#quantNavScan').setAttribute('aria-pressed',String(scanning));
 if(scanning&&loadLibrary)quantScanner.refresh();
}
function suspendQuantSession(){
 $('#quantNav').hidden=true;$('#t-home').hidden=false;$('#t-scan').hidden=true;
 quantScanner.suspend();quantScanner.show(false);
}
function clearQuantSession(){
 gbHomeGeneration++;suspendQuantSession();quantScanner.enable(null);
 $('#t-home').replaceChildren(ptitle('সাইন ইন দরকার','আগের অ্যাকাউন্ট দিয়ে সাইন ইন করো।'));
 $('#dinfo').replaceChildren();
}
async function bootQuantShell(){
 suspendQuantSession();
 const generation=gbHomeGeneration+1;
 const snapshot=await bootQuantHome();
 if(generation!==gbHomeGeneration||document.hidden)return;
 if(!snapshot){quantScanner.enable(null);return;}
 quantScanner.enable(snapshot.uid);
 $('#quantNav').hidden=false;
 showQuantPage(gbQuantPage,gbQuantPage==='scan');
}
$('#quantNavHome').onclick=()=>showQuantPage('home');
$('#quantNavScan').onclick=()=>showQuantPage('scan',gbQuantPage!=='scan');
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){
  gbHomeGeneration++;suspendQuantSession();$('#t-home').replaceChildren();$('#dinfo').replaceChildren();
 }else bootQuantShell();
});
window.addEventListener('pageshow',e=>{if(e.persisted)bootQuantShell();});
bootQuantShell();
"""

def _hash(value):
    return "'sha256-"+base64.b64encode(sha256(value.encode("utf-8")).digest()).decode()+"'"


@lru_cache(maxsize=1)
def quant_lab_preview_document():
    """Assemble the existing Home and Scanner against the canonical account and store."""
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
    js+="\n"+HOME_JS+"\n"+SCAN_BRIDGE_JS
    if "</script" in js.lower():
        raise RuntimeError("Unexpected script element terminator in native assets")
    css+="\n#gs,#menubtn,#bellbtn,#fsbtn,#avatar,#gbQuickBar,#side,#bnav,#drawer,.bar{display:none!important}"
    css+=SCAN_CSS+"""
#quantNav[hidden],#t-home[hidden],#t-scan[hidden],#t-scan #workspace[hidden]{display:none!important}
#quantNav:not([hidden]){display:flex;gap:.45rem;flex-wrap:wrap;margin:0 0 .65rem}
#quantNav button[aria-pressed=true]{border-color:#3fe49d}
#t-scan,#t-scan #workspace,#t-scan #advancedScreener{min-width:0;max-width:100%}
#t-scan #advancedScreener{padding:.8rem;background:var(--panel,#102219);border:1px solid #375544;border-radius:.65rem}
#t-scan .scan-controls>*{min-width:0;max-width:100%}
#t-scan :is(button,select,input:not([type=checkbox])){font:inherit;min-height:2.6rem;max-width:100%}
#t-scan :is(button,select,input){color:inherit;background:#0d2017;border:1px solid #42614d;border-radius:.33rem;padding:.36rem}
#t-scan fieldset{margin-block:.6rem}
#t-scan table{border-collapse:collapse}#t-scan :is(td,th){border-bottom:1px solid #375544;padding:.35rem;text-align:left}
#t-scan .evidence-scroll{overflow:auto;max-width:100%}
#t-scan #labDetail{background:#12241b;color:#e5f2e9;border:1px solid #42614d}
"""
    tag='<section id="t-scan" hidden></section>'
    home='<section id="t-home"></section>'
    if template.count(tag)!=1 or template.count(home)!=1:
        raise RuntimeError("Original Quant Lab section markers changed")
    nav=('<nav id="quantNav" aria-label="Quant Lab pages" hidden>'
         '<button class="btn" id="quantNavHome" type="button">Dashboard</button>'
         '<button class="btn" id="quantNavScan" type="button">Scanner</button></nav>')
    template=template.replace(home,nav+home,1).replace(
        tag,'<section id="t-scan" aria-label="Scanner" hidden><div id="workspace" hidden>'+
        SCAN_HTML+DETAIL_HTML+'</div></section>',1)
    template=template.replace("<title>Green Bull Algo Builder</title>",
                              "<title>Green Bull The Quant Analysis Lab</title>",1)
    template=template.replace("@@CSS@@",css,1).replace("@@JS@@",js,1)
    script_body=template.split("<script>",1)[1].split("</script>",1)[0]
    policy=("default-src 'none'; script-src "+_hash(script_body)+"; style-src 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return template,policy

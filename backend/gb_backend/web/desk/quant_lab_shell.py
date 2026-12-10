"""Original Termux shell assembly for the integrated app, not a public route.

Keep the existing brand and styles, and substitute a same-origin boot script.
The release router must not select this template until all requested views are
wired. This assembly does not serve the legacy Termux HTTP backend.
"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import base64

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
 return {username:user.username,rows,watch};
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
 }catch(_){
  if(generation!==gbHomeGeneration)return;
  root.replaceChildren(ptitle('Dashboard','VPS-এর সেভ করা ডেটা পাওয়া যায়নি।'));
  if(status)status.textContent='Stored inputs unavailable';
 }finally{$('#splash')?.remove();}
}
"""


def _hash(value):
    return "'sha256-"+base64.b64encode(sha256(value.encode("utf-8")).digest()).decode()+"'"


@lru_cache(maxsize=1)
def quant_lab_preview_document():
    """Assemble only the existing Home with its canonical boot, for isolated tests."""
    template=(_ROOT/"index.html").read_text(encoding="utf-8")
    if template.count("@@CSS@@")!=1 or template.count("@@JS@@")!=1:
        raise RuntimeError("Original Quant Lab shell markers changed")
    assets="".join(
        f":root{{--img-{p.stem}:url(data:image/webp;base64,{base64.b64encode(p.read_bytes()).decode()})}}\n"
        for p in sorted((_ROOT/"assets").glob("*.webp"))
    )
    css=assets+"\n".join(p.read_text(encoding="utf-8") for p in sorted((_ROOT/"css").glob("*.css")))
    js="\n".join((_ROOT/"js"/name).read_text(encoding="utf-8") for name in _HOME_LIBRARIES)
    js+="\n"+HOME_JS+r"""
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){
  gbHomeGeneration++;$('#t-home')?.replaceChildren();$('#dinfo')?.replaceChildren();
 }else bootQuantHome();
});
bootQuantHome();
"""
    if "</script" in js.lower():
        raise RuntimeError("Unexpected script element terminator in native assets")
    # Preserve the original header and dashboard section; don't expose
    # unwired buttons in an internal Home-only preview.
    css+="\n#gs,#menubtn,#bellbtn,#fsbtn,#avatar,#gbQuickBar,#side,#bnav,#drawer,.bar{display:none!important}"
    template=template.replace("<title>Green Bull Algo Builder</title>",
                              "<title>Green Bull The Quant Analysis Lab</title>",1)
    template=template.replace("@@CSS@@",css,1).replace("@@JS@@",js,1)
    script_body=template.split("<script>",1)[1].split("</script>",1)[0]
    policy=("default-src 'none'; script-src "+_hash(script_body)+"; style-src 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return template,policy

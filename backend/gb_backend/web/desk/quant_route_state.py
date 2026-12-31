"""Bounded owner-only route scroll memory; no stored business data or requests."""
JS=r"""
const quantRouteState=(()=>{
 // Contextual run/report/Builder and Chart renderers retain their existing
 // explicit opening behavior. Only safe persistent shells and an exact stock
 // selection remember scroll; no disk, browser history or network payload.
 const pages=new Set(['home','scan','intel','quant-labs','sai','pre','pf','pfa','alerts','data','profile','settings']);
 try{window.history.scrollRestoration='manual';}catch(_){}
 const saved=new Map();let principal=null,role=null,active=null,observer=null,timer=null,frame=null,generation=0,pending=false;
 const key=(page,selection)=>pages.has(page)?page:(page==='stock'&&selection&&quantValidInstrument(selection)?'stock:'+selection.exchange+':'+selection.symbol:null);
 const authorized=()=>!!principal&&quantSession.account()===principal&&!document.hidden;
 function stop(){generation++;pending=false;if(observer){observer.disconnect();observer=null;}clearTimeout(timer);timer=null;if(frame!==null)cancelAnimationFrame(frame);frame=null;}
 function capture(){
  if(!active||pending||!principal||quantSession.account()!==principal)return;
  const y=Math.max(0,Math.min(1000000,Math.round(window.scrollY||0)));
  saved.delete(active);saved.set(active,y);
  while(saved.size>24)saved.delete(saved.keys().next().value);
 }
 function reset(){stop();saved.clear();principal=null;role=null;active=null;}
 function bind(uid,nextRole){
  if(!uid||uid!==principal||nextRole!==role){reset();principal=uid;role=nextRole;}
 }
 function suspend(){capture();stop();active=null;}
 function begin(page,selection,changed,force=false){
  const next=key(page,selection);
  if(!changed&&!force&&next===active)return null;
  capture();stop();active=next;
  if(force&&next)saved.delete(next);
  return {page,next,owner:principal,seq:generation,target:next?saved.get(next)||0:0};
 }
 function complete(reveal){
  if(!reveal)return;
  window.scrollTo({top:0,behavior:'instant'});
  if(!reveal.target||!authorized())return;
  pending=true;
  const valid=()=>pending&&authorized()&&principal===reveal.owner&&generation===reveal.seq&&active===reveal.next&&gbQuantPage===reveal.page;
  const attempt=(last=false)=>{
   if(!valid())return;
   const room=Math.max(0,document.documentElement.scrollHeight-window.innerHeight);
   if(room+1<reveal.target&&!last)return;
   window.scrollTo({top:Math.min(room,reveal.target),behavior:'instant'});stop();
  };
  // A late asynchronous result may grow the visible route; restoration is
  // bounded and is cancelled before any pointer/touch/wheel/key interaction.
  frame=requestAnimationFrame(()=>{frame=null;attempt();});
  if(typeof ResizeObserver==='function'){
   observer=new ResizeObserver(()=>attempt());const section=document.getElementById('t-'+reveal.page);
   if(section)observer.observe(section);
  }
  timer=setTimeout(()=>attempt(true),1200);
 }
 for(const type of ['pointerdown','touchstart','wheel','keydown'])window.addEventListener(type,()=>{if(pending)stop();},{capture:true,passive:true});
 return {bind,suspend,reset,begin,complete};
})();
"""

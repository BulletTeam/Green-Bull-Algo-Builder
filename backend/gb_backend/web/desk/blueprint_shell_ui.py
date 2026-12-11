"""Shared, authenticated Green Bull Blueprint chrome and one floating chat control."""

STYLE = r"""
body.quant-signed-in{
 --bp-bg:#090b0d;--bp-panel:#161a1e;--bp-stroke:#283137;--bp-text:#e4e8ed;
 --bp-muted:#aab6bf;--bp-amber:#ffb000;--bp-positive:#00d084;--bp-negative:#ff4057;
 --bp-analytics:#00c8ff;--bp-research:#a78bfa;
 background:#090b0d;color:var(--bp-text);font-variant-numeric:tabular-nums
}
body.quant-signed-in::before,body.quant-signed-in::after{display:none}
body.quant-signed-in header.top{
 background:#0b1013;border-bottom:1px solid var(--bp-stroke);box-shadow:none;backdrop-filter:none
}
body.quant-signed-in header.top .brand{letter-spacing:.075em}
body.quant-signed-in header.top #tick{align-items:stretch;gap:0;border:1px solid var(--bp-stroke);border-radius:7px;background:#0b1316}
body.quant-signed-in header.top #tick .quant-ticker-item{display:grid;align-content:center;min-width:0;padding:.28rem .55rem;border-right:1px solid var(--bp-stroke)}
body.quant-signed-in header.top #tick .quant-ticker-item:last-child{border-right:0}
body.quant-signed-in header.top #tick .quant-ticker-item button{min-height:25px;color:#89d7b3;font-size:.67rem;padding:0;text-align:left;text-decoration:none}
body.quant-signed-in header.top #tick .quant-ticker-item b{font:700 .77rem ui-monospace,monospace;color:#e4e8ed}
@media(max-width:899px){body.quant-signed-in header.top #tick{display:none!important}}
body.quant-signed-in #side,body.quant-signed-in #drawer,body.quant-signed-in #bnav{
 background:#0d1215;border-color:var(--bp-stroke);box-shadow:none
}
body.quant-signed-in #quantNav .ngrp{color:#e2ad49}
body.quant-signed-in #quantNav .ni{border-radius:5px}
body.quant-signed-in #quantNav .ni.on,body.quant-signed-in #bnav button.on{
 color:#78f3b2;background:#0c3525;box-shadow:inset 2px 0 var(--bp-positive)
}
body.quant-signed-in #gbQuickBar{background:#0f171b;border:1px solid var(--bp-stroke);box-shadow:none}
body.quant-signed-in #gbQuickContext{color:var(--bp-amber)}
body.quant-signed-in main :is(input:not([type=checkbox]):not([type=radio]),select,textarea){
 color:var(--bp-text);background:#0d171b;border-color:#34484f
}
body.quant-signed-in main :is(button,select,input,textarea):focus-visible{
 outline:2px solid var(--bp-analytics);outline-offset:2px
}
body.quant-signed-in main .btn{box-shadow:none;letter-spacing:0}
body.quant-signed-in main .btn.p,body.quant-signed-in main button[type=submit].btn{
 background:#087747;color:#fff;border-color:#25c97b
}
body.quant-signed-in .qd-terminal{
 --qd-bg:#161a1e;--qd-border:#283137;--qd-chart:#00c8ff;--qd-warm:#ffb000;
 --qd-up:#00d084;--qd-down:#ff6074
}
body.quant-signed-in #quantBuildMark{font-size:.72rem;color:var(--bp-muted);letter-spacing:.025em;margin-block:.4rem}
#quantCopilot #gbLauncher{
 display:inline-flex;align-items:center;justify-content:center;gap:.4rem;
 min-width:52px;min-height:52px;padding:.45rem .7rem;border-radius:17px;border:1px solid #218c5a;
 background:#0c2921;color:#9cfccb;font-weight:700;
 box-shadow:0 8px 24px #0009,inset 0 0 18px #27e48c15;touch-action:none;user-select:none
}
#quantCopilot #gbLauncher svg{width:24px;height:24px;flex:none}
#quantCopilot #gbLauncher:focus-visible{outline:2px solid #00c8ff;outline-offset:3px}
#quantCopilot #gbLauncher[aria-expanded=true]{visibility:hidden}
#quantCopilot #gbPanel{
 width:min(430px,calc(100vw - 20px));box-sizing:border-box;padding:0;border-radius:18px;
 border:1px solid #2b7256;background:#10191e;color:#e4e8ed;box-shadow:0 18px 55px #000b;
 overflow:hidden;isolation:isolate
}
#quantCopilot #gbPanel:not([hidden]){display:flex;flex-direction:column}
#quantCopilot #gbChatHeader{
 position:relative;inset:auto;flex:none;margin:0;padding:.5rem .7rem;min-height:48px;
 border-bottom:1px solid #285343;background:linear-gradient(110deg,#102922,#102026)
}
#quantCopilot #gbChatHeader h2{font-size:1.05rem;font-weight:760;color:#a8f8cf}
#quantCopilot #gbChatHeader button{
 min-width:42px;min-height:42px;border-radius:10px;background:#172b30;border:1px solid #335054
}
#quantCopilot #gbContext{flex:none;margin:0;padding:.46rem .7rem;color:#aab6bf;font-size:.75rem;border-bottom:1px solid #253137}
#quantCopilot #gbChatThread{
 flex:1 1 10rem;min-height:3.5rem;max-height:none;margin:0;padding:.65rem .7rem;
 border-radius:0;background:#0c1519;overflow-y:auto
}
#quantCopilot #gbChatThread .gb-chat-user{background:#125239;border-radius:14px 14px 4px 14px}
#quantCopilot #gbChatThread .gb-chat-assistant{background:#1c2a35;border-radius:14px 14px 14px 4px}
#quantCopilot #gbChatThread li{padding:.52rem .64rem;font-size:.86rem}
#quantCopilot #gbForm{order:3;flex:none;align-items:end;padding:.55rem .7rem;background:#111d22;border-top:1px solid #283137}
#quantCopilot #gbForm label{flex:1 1 8rem;color:#b6c6cb;font-size:.7rem}
#quantCopilot #gbForm #gbCommand{
 min-height:44px;width:100%;padding:.4rem .6rem;border-radius:11px;background:#17272d;color:#e4e8ed;border:1px solid #3b535b
}
#quantCopilot #gbSubmit{min-height:44px;margin:0;border-radius:11px;background:#117649;color:#fff;border-color:#26ac71}
#quantCopilot #gbPanel>.gb-ai-quick{flex:none;margin:.23rem .65rem;gap:.3rem}
#quantCopilot #gbPanel>.gb-ai-quick button{margin:0;min-height:44px;border-radius:9px}
#quantCopilot #gbResult{flex:0 1 auto;overflow:auto;min-height:0;margin:.2rem .7rem;font-size:.77rem}
#quantCopilot #gbResult:empty{display:none}
#quantCopilot #gbPopupAlert{border-radius:15px;background:#101e25}
@media(max-width:899px){
 #quantCopilot #gbLauncher{right:10px;bottom:calc(76px + env(safe-area-inset-bottom))}
 #quantCopilot #gbPanel{right:10px}
}
@media(max-width:380px){
 #quantCopilot #gbLauncher{padding:.3rem .48rem;min-width:46px;min-height:46px;font-size:.72rem}
 #quantCopilot #gbPanel>.gb-ai-quick button{font-size:.73rem}
}
"""

SCRIPT = r"""
const quantFloatingAi=(()=>{
 const launcher=document.getElementById('gbLauncher');
 let position=null, drag=null, blockClickUntil=0;
 launcher.replaceChildren(h('span',{html:ic('bull'),'aria-hidden':'true'}),h('span',{},'GB AI'));
 launcher.setAttribute('aria-label','Open GB AI chat');
 function constrain(x,y){
  const v=window.visualViewport,r=launcher.getBoundingClientRect();
  const left=v?.offsetLeft||0,top=v?.offsetTop||0,w=v?.width||innerWidth,h=v?.height||innerHeight;
  const heading=document.querySelector('header.top');
  const navigation=document.getElementById('bnav');
  const topFence=Math.min(h-r.height-8,Math.max(8,heading?.getBoundingClientRect().bottom??8));
  const navSpace=navigation&&!navigation.hidden?navigation.getBoundingClientRect().height+20:8;
  position={x:Math.max(left+8,Math.min(x,left+w-r.width-8)),
            y:Math.max(top+topFence,Math.min(y,top+h-r.height-navSpace))};
  Object.assign(launcher.style,{left:position.x+'px',top:position.y+'px',right:'auto',bottom:'auto'});
 }
 launcher.addEventListener('pointerdown',e=>{
  if(!e.isPrimary||e.button!==0)return;
  const r=launcher.getBoundingClientRect();
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,dx:e.clientX-r.left,dy:e.clientY-r.top,moved:false};
  try{launcher.setPointerCapture(e.pointerId);}catch(_){drag=null;}
 });
 launcher.addEventListener('pointermove',e=>{
  if(drag?.id!==e.pointerId)return;
  if(!drag.moved&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<7)return;
  drag.moved=true;e.preventDefault();constrain(e.clientX-drag.dx,e.clientY-drag.dy);
 });
 for(const type of ['pointerup','pointercancel','lostpointercapture'])launcher.addEventListener(type,e=>{
  if(drag?.id!==e.pointerId)return;
  if(drag.moved)blockClickUntil=performance.now()+320;
  drag=null;
 });
 launcher.addEventListener('click',e=>{
  if(e.detail!==0&&performance.now()<blockClickUntil){e.preventDefault();e.stopImmediatePropagation();}
 },true);
 function fit(){if(position&&launcher.getClientRects().length)constrain(position.x,position.y);}
 window.addEventListener('resize',fit);window.visualViewport?.addEventListener('resize',fit);
 return {reset(){
  position=drag=null;blockClickUntil=0;
  for(const key of ['left','right','top','bottom'])launcher.style.removeProperty(key);
 }};
})();
"""

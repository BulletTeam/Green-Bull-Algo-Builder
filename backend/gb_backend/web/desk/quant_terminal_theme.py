"""Shared chrome and authentication theme for the Quant Lab shell."""

CSS = r"""
:root{
 --qt-bg:#090b0d;--qt-surface:#111418;--qt-raised:#191d22;--qt-border:#30363d;
 --qt-text:#e8ebee;--qt-dim:#a6afb9;--qt-amber:#ffb000;--qt-focus:#ffc454;
 --qt-up:#31ca8b;--qt-down:#ff6875;--qt-selected:#31ca8b
}
/* Accent choices deliberately leave wallpaper, green edge tokens, and
   the independent market gain/loss palette unchanged. Default surfaces are unchanged. */
:root[data-quant-palette=emerald]{--qt-amber:#19e56f;--qt-focus:#39ff8a;--em:#19e56f;--em2:#0cb356;--neon:#39ff8a}
:root[data-quant-palette=cyan]{--qt-amber:#22d3ee;--qt-focus:#67e8f9;--em:#22d3ee;--em2:#0891b2;--neon:#67e8f9}
:root[data-quant-palette=amber]{--qt-amber:#f4c03e;--qt-focus:#ffd76a;--em:#f4c03e;--em2:#d99a06;--neon:#ffd76a}
body{
 color:var(--qt-text);background-color:var(--qt-bg);
 background-image:linear-gradient(#8e9aa309 1px,transparent 1px),
                  linear-gradient(90deg,#8e9aa309 1px,transparent 1px);
 background-size:32px 32px;
}
header.top,#bnav,#drawer,#side,#gbQuickBar{
 color:var(--qt-text);background:var(--qt-surface);border-color:var(--qt-border);
 box-shadow:none
}
header.top .brand,header.top .brand strong,#drawer .dhead{color:var(--qt-text)}
header.top .sub1,#gbQuickContext{color:var(--qt-dim)}
header.top .gsearch input,#quantSignOut,#gbQuickTabs button,#bnav button:not(.bull),
#quantNav .ni,#drawer .ni{
 color:var(--qt-text);background:var(--qt-raised);border-color:var(--qt-border)
}
header.top .gsearch input::placeholder,#auth input::placeholder{color:var(--qt-dim);opacity:1}
#quantNav .ngrp,#drawer .ngrp{
 color:var(--qt-amber);font-size:10px;font-weight:750;letter-spacing:.12em
}
#quantNav .ni,#drawer .ni{
 background:transparent;border:1px solid transparent;border-radius:5px;box-shadow:none
}
#quantNav .ni:hover,#drawer .ni:hover,#gbQuickTabs button:hover{background:var(--qt-raised)}
:is(#quantNav,#drawer,#bnav,#gbQuickTabs) [aria-current=page]{
 color:var(--qt-selected);background:#272014;border-color:#644914;box-shadow:none
}
:is(#quantNav,#drawer,#bnav) [aria-current=page]>span:first-child{color:var(--qt-amber)}
:root[data-quant-palette] :is(#quantNav,#drawer,#bnav,#gbQuickTabs) [aria-current=page]{
 background:color-mix(in srgb,var(--qt-amber) 12%,var(--qt-raised));border-color:var(--ln2)
}
:root[data-quant-palette] #gbQuickContext{color:var(--qt-amber)}
#quantAccentPalette{min-height:42px;color:var(--qt-text);background:var(--qt-raised);border-color:var(--ln2)}
:is(header.top,#side,#drawer,#bnav,#auth) :is(button,input,summary):focus-visible{
 outline:2px solid var(--qt-focus);outline-offset:2px
}
#quantBuildMark{color:var(--qt-dim)}
#auth{
 box-sizing:border-box;width:min(100%,29rem);max-width:29rem;
 margin:clamp(1rem,6vh,4rem) auto 2rem;padding:clamp(1rem,4vw,1.75rem);
 background:var(--qt-surface);color:var(--qt-text);border:1px solid var(--qt-border);
 border-block-start:2px solid var(--qt-amber);border-radius:7px;box-shadow:0 14px 28px #0005
}
#auth #deskSignInTitle{margin:0 0 .7rem;color:var(--qt-text);font-size:clamp(1.4rem,5vw,1.9rem)}
#auth form{gap:.75rem;margin-block:.8rem}
#auth label{color:var(--qt-dim);font-size:.83rem;font-weight:650}
#auth input{
 min-height:44px;padding:.55rem .7rem;background:var(--qt-bg);
 border:1px solid var(--qt-border);border-radius:5px;color:var(--qt-text);font:inherit
}
#auth button{
 min-height:44px;padding:.55rem .8rem;background:var(--qt-amber);
 border:1px solid var(--qt-amber);border-radius:5px;color:#151109;font-weight:750;box-shadow:none
}
#auth button:disabled{opacity:.58}
#auth button:not(:disabled):hover{background:var(--qt-focus)}
#deskRegistration{margin-top:1rem;padding-top:.8rem;border-top:1px solid var(--qt-border)}
#deskRegistration summary{cursor:pointer;color:var(--qt-amber);min-height:32px}
#quantAuthNotice{color:var(--qt-dim);line-height:1.5;overflow-wrap:anywhere}
#quantAuthNotice:empty{display:none}
@media(max-width:899px){
 #auth{margin-block:1.25rem 2rem}
 #auth input{font-size:16px}
 #quantSignOut{min-height:44px}
}
@media(prefers-reduced-motion:reduce){
 :is(header.top,#side,#drawer,#bnav,#auth) :is(button,input,summary){transition:none}
}
"""

"""Shared chrome and authentication theme for the Quant Lab shell."""

CSS = r"""
:root{
 --qt-bg:#090b0d;--qt-surface:#111418;--qt-raised:#191d22;--qt-border:#30363d;
 --qt-text:#e8ebee;--qt-dim:#a6afb9;--qt-amber:#ffb000;--qt-focus:#ffc454;
 --qt-up:#31ca8b;--qt-down:#ff6875
}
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
 color:var(--qt-amber);background:#272014;border-color:#644914;box-shadow:none
}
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

/* Appearance preferences share a single accent; don't reuse it for gain/loss. */
:root{
 --qt-active:#272014;--qt-active-border:#644914;--qt-ink:#181007;
 --em:#ffbf48;--em2:#ce870c;--neon:#ffc454;--ln2:#684b18
}
:root[data-theme=emerald]{
 --qt-amber:#56dfa0;--qt-focus:#91efba;--qt-active:#152a22;--qt-active-border:#376b51;
 --em:#56dfa0;--em2:#23935d;--neon:#91efba;--ln2:#376b51
}
:root[data-theme=cyan]{
 --qt-amber:#50d9ee;--qt-focus:#8deafa;--qt-active:#112a30;--qt-active-border:#2c6370;
 --em:#50d9ee;--em2:#208ba0;--neon:#8deafa;--ln2:#2c6370
}
:root[data-theme=amber]{--em:#ffbf48;--em2:#ce870c;--neon:#ffc454;--ln2:#684b18}
:is(#quantNav,#drawer,#bnav,#gbQuickTabs) [aria-current=page]{
 background:var(--qt-active);border-color:var(--qt-active-border)
}
#t-pre #deskLibrary :is(button,select,input,textarea),#t-quant-compare :is(input[type=date],input[type=number]){
 color:var(--qt-text);background:var(--qt-bg);border-color:var(--qt-border)
}
#t-pre .vault-head,#t-quant-compare .vault-compare-head{
 background:linear-gradient(120deg,var(--qt-active),var(--qt-surface) 75%);
 border-color:var(--qt-active-border);border-block-start:2px solid var(--qt-amber)
}
#t-pre :is(.vault-kicker,.vault-list-head h4),#t-quant-compare .vault-compare-head span,
#quantAppearanceTitle{color:var(--qt-amber)}
#t-pre :is(.vault-strategy,.vault-backtest-stats>div,.vault-privacy),
#t-quant-compare svg,#quantAppearance{background:var(--qt-surface);border-color:var(--qt-border)}
#t-pre :is(.vault-meta,.vault-backtest-window,.vault-backtest-stats dt,.vault-filters label,.vault-note){color:var(--qt-dim)}
#t-pre :is(.vault-tools,.vault-card-more),#t-quant-compare :is(.compare-pick,td,th){border-color:var(--qt-border)}
#t-pre #deskLibrary #libraryOpenCompare,#t-pre #deskLibrary .vault-folderstrip button[aria-pressed=true],
#t-pre .vault-folderbar button[aria-pressed=true]{
 background:var(--qt-active);color:var(--qt-focus);border-color:var(--qt-active-border)
}
#t-pre .vault-card-actions .vault-primary{background:var(--qt-amber);border-color:var(--qt-amber);color:var(--qt-ink)}
:is(#t-pre,#t-quant-compare,#quantAppearance) :is(a,button,select,input,textarea,summary):focus-visible{
 outline:2px solid var(--qt-focus);outline-offset:2px
}
#quantAppearance{padding:1rem;color:var(--qt-text)}
#quantAppearanceTitle{margin:0 0 .7rem}
#quantAppearanceHint,#quantAppearanceStatus{font-size:.8rem;color:var(--qt-dim)}
#quantAppearanceStatus:empty{display:none}
.quant-appearance-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,10rem),1fr));gap:.65rem}
.quant-appearance-fields label{display:grid;min-width:0;gap:.25rem}
.quant-appearance-fields select{width:100%;min-height:44px;box-sizing:border-box;font-size:16px}
:root[data-density=compact] :is(#t-pre,#t-quant-compare) :is(.vault-head,.vault-strategy,.vault-compare-head){padding:.6rem}
:root[data-density=compact] #t-pre :is(.vault-list,.vault-filters,.vault-card-actions){gap:.35rem}
"""

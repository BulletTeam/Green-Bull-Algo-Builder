"""Shared chrome and authentication theme for the Quant Lab shell."""

CSS = r"""
:root{
 --qt-bg:#090b0d;--qt-surface:#111418;--qt-raised:#191d22;--qt-border:#30363d;
 --qt-text:#e8ebee;--qt-dim:#a6afb9;--qt-amber:#ffb000;--qt-focus:#ffc454;
 --qt-up:#31ca8b;--qt-down:#ff6875;--qt-brand:#43d591
}
body{
 color:var(--qt-text);background-color:var(--qt-bg);
 background-image:linear-gradient(#8e9aa310 1px,transparent 1px),
                  linear-gradient(90deg,#8e9aa310 1px,transparent 1px),
                  radial-gradient(ellipse at 9% 10%,color-mix(in srgb,var(--qt-brand) 11%,transparent),transparent 72%);
 background-size:32px 32px,32px 32px,100% clamp(38rem,110vh,70rem);
 background-repeat:repeat,repeat,no-repeat;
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

/* Palette boundaries: one brand accent; semantic gain/loss never inherit it. */
:root{
 --qt-wash-mix:10%;--qt-edge-mix:30.5%;--qt-fill-mix:66%;--qt-pattern-mix:7.5%;
 --qt-active:color-mix(in srgb,var(--qt-amber) var(--qt-wash-mix),var(--qt-surface));
 --qt-active-border:color-mix(in srgb,var(--qt-amber) var(--qt-edge-mix),var(--qt-border));
 --qt-fill:color-mix(in srgb,var(--qt-amber) var(--qt-fill-mix),#e8edf2);
 --qt-pattern:color-mix(in srgb,var(--qt-amber) calc(var(--qt-pattern-mix) + 5%),transparent);
}
:root[data-theme=emerald]{--qt-amber:#4bd6a8;--qt-focus:#a1f4d6;--qt-bg:#090d0d;--qt-surface:#101816;--qt-raised:#182321;--qt-border:#2a3c37;--qt-active:color-mix(in srgb,var(--qt-amber) var(--qt-wash-mix),var(--qt-surface));--qt-active-border:color-mix(in srgb,var(--qt-amber) var(--qt-edge-mix),var(--qt-border))}
:root[data-theme=cyan]{--qt-amber:#53d4ee;--qt-focus:#9ee9fb;--qt-bg:#090d12;--qt-surface:#101820;--qt-raised:#18242e;--qt-border:#2c3b49;--qt-active:color-mix(in srgb,var(--qt-amber) var(--qt-wash-mix),var(--qt-surface));--qt-active-border:color-mix(in srgb,var(--qt-amber) var(--qt-edge-mix),var(--qt-border))}
#auth button,#t-pre .vault-card-actions .vault-primary{background:var(--qt-fill);border-color:var(--qt-fill);color:var(--qt-ink)}
header.top .logo{box-shadow:0 0 0 1px color-mix(in srgb,var(--qt-brand) 30%,var(--qt-border))}
#bnav button.bull{color:var(--qt-amber);background:var(--qt-active);box-shadow:none}
main::before{
 inset:0;width:auto;height:auto;opacity:1;border-radius:0;
 background:var(--qt-pattern);
 mask-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='620' height='420' viewBox='0 0 620 420'%3E%3Cg stroke='black' stroke-width='1.2' fill='none'%3E%3Cpath opacity='.65' stroke-dasharray='3 7' d='M10 106H108L139 75H258L292 110H361 M372 312H458L486 284H600 M29 350H116L156 310H230'/%3E%3Ccircle cx='139' cy='75' r='3'/%3E%3Ccircle cx='292' cy='110' r='3'/%3E%3Ccircle cx='486' cy='284' r='3'/%3E%3Cpath d='M221 296V337M253 279V323M285 255V308M317 259V300M349 236V288M381 223V268M413 202V249M445 205V238M477 174V225M509 153V202M541 163V204'/%3E%3Cpath d='M216 308h10v15h-10z M248 290h10v16h-10z M280 270h10v21h-10z M312 277h10v15h-10z M344 252h10v20h-10z M376 233h10v19h-10z M408 221h10v14h-10z M440 219h10v10h-10z M472 186h10v21h-10z M504 166h10v19h-10z M536 179h10v14h-10z' fill='black'/%3E%3C/g%3E%3C/svg%3E");
 mask-repeat:repeat;mask-size:620px 420px;mask-position:center top;
}
@media(max-width:600px){main::before{mask-size:440px 298px}}
@media(forced-colors:active),print{main::before{display:none}}
.quant-palettes{border:0;padding:0;margin:0 0 .8rem;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.36rem}
.quant-palettes legend{padding:0 0 .45rem;color:var(--qt-dim);font-size:.8rem}
.quant-palettes label{position:relative;min-width:0;cursor:pointer}
.quant-palettes [data-palette=amber]{--swatch:#ffb000;--surface:#221a11}
.quant-palettes [data-palette=emerald]{--swatch:#4bd6a8;--surface:#14241e}
.quant-palettes [data-palette=cyan]{--swatch:#53d4ee;--surface:#12222e}
.quant-palettes input{position:absolute;opacity:0;width:1px;height:1px}
.quant-palettes label>span{height:100%;box-sizing:border-box;display:grid;gap:.14rem;padding:.45rem .38rem;border:1px solid var(--qt-border);border-radius:.5rem;background:var(--surface);color:var(--qt-text)}
.quant-palettes input:checked+span{border-color:var(--swatch);box-shadow:inset 0 0 0 1px var(--swatch)}
.quant-palettes input:focus-visible+span{outline:2px solid var(--qt-focus);outline-offset:2px}
.quant-palettes small{font-size:.65rem;color:var(--qt-dim);overflow-wrap:anywhere}
.quant-palettes i{height:.27rem;background:var(--swatch);border-radius:.2rem;margin-top:.24rem}
.quant-colour-density{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;column-gap:.4rem;margin-bottom:.75rem}
.quant-colour-density output{font-variant-numeric:tabular-nums;color:var(--qt-focus)}
.quant-colour-density input{grid-column:1/-1;width:100%;min-height:36px;margin:0;accent-color:var(--qt-amber)}
#quantColourHint{grid-column:1/-1;font-size:.75rem;color:var(--qt-dim);margin:.1rem 0}
#quantAppearance :is(select,button){color:var(--qt-text);background:var(--qt-raised);border-color:var(--qt-border)}
#t-pre .vault-folderstrip small{background:var(--qt-raised);color:var(--qt-dim)}
#t-pre .vault-folderstrip button[aria-pressed=true] small{color:var(--qt-focus)}
#t-pre [data-visibility=public] .vault-privacy{color:var(--qt-text);border-color:var(--qt-active-border)}
#t-pre .vault-backtest-stats .vault-gain{color:var(--qt-up)}
#t-pre .vault-backtest-stats .vault-loss{color:var(--qt-down)}
"""

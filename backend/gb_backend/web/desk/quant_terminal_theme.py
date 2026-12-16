"""Shared chrome and authentication theme for the Quant Lab shell."""

CSS = r"""
:root{
 --qt-bg:#090b0d;--qt-surface:#111418;--qt-raised:#191d22;--qt-border:#30363d;
 --qt-text:#e8ebee;--qt-dim:#a6afb9;--qt-amber:#ffb000;--qt-focus:#ffc454;
 --qt-up:#31ca8b;--qt-down:#ff7986;--qt-risk:#ffcf65;--qt-number:#f0f4fb;--qt-brand:#43d591;--qt-canvas:#04070b;--qt-grid:#3890ff2d;
}
body{
 color:var(--qt-text);background-color:var(--qt-canvas);
 background-image:linear-gradient(var(--qt-grid) 1px,transparent 1px),
                  linear-gradient(90deg,var(--qt-grid) 1px,transparent 1px),
                  radial-gradient(ellipse at 9% 10%,color-mix(in srgb,var(--qt-brand) 7%,transparent),transparent 72%);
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
 --qt-pattern-opacity:calc(var(--qt-pattern-mix) + 13%);
}
:root[data-theme=emerald]{--qt-amber:#4bd6a8;--qt-focus:#a1f4d6;--qt-bg:#090d0d;--qt-surface:#101816;--qt-raised:#182321;--qt-border:#2a3c37;--qt-active:color-mix(in srgb,var(--qt-amber) var(--qt-wash-mix),var(--qt-surface));--qt-active-border:color-mix(in srgb,var(--qt-amber) var(--qt-edge-mix),var(--qt-border))}
:root[data-theme=cyan]{--qt-amber:#53d4ee;--qt-focus:#9ee9fb;--qt-bg:#090d12;--qt-surface:#101820;--qt-raised:#18242e;--qt-border:#2c3b49;--qt-active:color-mix(in srgb,var(--qt-amber) var(--qt-wash-mix),var(--qt-surface));--qt-active-border:color-mix(in srgb,var(--qt-amber) var(--qt-edge-mix),var(--qt-border))}
#auth button,#t-pre .vault-card-actions .vault-primary{background:var(--qt-fill);border-color:var(--qt-fill);color:var(--qt-ink)}
header.top .logo{box-shadow:0 0 0 1px color-mix(in srgb,var(--qt-brand) 30%,var(--qt-border))}
#bnav button.bull{color:var(--qt-amber);background:var(--qt-active);box-shadow:none}
main::before{
 inset:0;width:auto;height:auto;opacity:var(--qt-pattern-opacity);border-radius:0;
 background-image:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20width%3D%22700%22%20height%3D%22460%22%20viewBox%3D%220%200%20700%20460%22%3E%3Cg%20fill%3D%22none%22%20stroke%3D%22%234387ce%22%20stroke-width%3D%221.25%22%20stroke-dasharray%3D%224%206%22%20opacity%3D%22.72%22%3E%3Cpath%20d%3D%22M12%20107H92L134%2065H262L296%2099H390%20M440%20339H515L541%20313H682%20M16%20374H117L150%20341H250%22%2F%3E%3C%2Fg%3E%3Cg%20fill%3D%22none%22%20stroke%3D%22%2368aff0%22%20stroke-width%3D%221.3%22%3E%3Ccircle%20cx%3D%22134%22%20cy%3D%2265%22%20r%3D%223.3%22%2F%3E%3Ccircle%20cx%3D%22296%22%20cy%3D%2299%22%20r%3D%223.3%22%2F%3E%3Ccircle%20cx%3D%22541%22%20cy%3D%22313%22%20r%3D%223.3%22%2F%3E%3C%2Fg%3E%3Cpath%20d%3D%22M220%20275v37%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22216%22%20y%3D%22285%22%20width%3D%228%22%20height%3D%2217%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M250%20259v39%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22246%22%20y%3D%22269%22%20width%3D%228%22%20height%3D%2219%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M280%20241v43%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22276%22%20y%3D%22251%22%20width%3D%228%22%20height%3D%2223%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M310%20267v38%22%20stroke%3D%22%23ff596e%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22306%22%20y%3D%22277%22%20width%3D%228%22%20height%3D%2218%22%20rx%3D%221%22%20fill%3D%22%23ff596e%22%2F%3E%3Cpath%20d%3D%22M340%20280v36%22%20stroke%3D%22%23ff596e%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22336%22%20y%3D%22290%22%20width%3D%228%22%20height%3D%2216%22%20rx%3D%221%22%20fill%3D%22%23ff596e%22%2F%3E%3Cpath%20d%3D%22M370%20260v43%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22366%22%20y%3D%22270%22%20width%3D%228%22%20height%3D%2223%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M400%20240v39%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22396%22%20y%3D%22250%22%20width%3D%228%22%20height%3D%2219%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M430%20224v37%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22426%22%20y%3D%22234%22%20width%3D%228%22%20height%3D%2217%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M460%20243v35%22%20stroke%3D%22%23ff596e%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22456%22%20y%3D%22253%22%20width%3D%228%22%20height%3D%2215%22%20rx%3D%221%22%20fill%3D%22%23ff596e%22%2F%3E%3Cpath%20d%3D%22M490%20254v39%22%20stroke%3D%22%23ff596e%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22486%22%20y%3D%22264%22%20width%3D%228%22%20height%3D%2219%22%20rx%3D%221%22%20fill%3D%22%23ff596e%22%2F%3E%3Cpath%20d%3D%22M520%20231v42%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22516%22%20y%3D%22241%22%20width%3D%228%22%20height%3D%2222%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M550%20214v40%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22546%22%20y%3D%22224%22%20width%3D%228%22%20height%3D%2220%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3Cpath%20d%3D%22M580%20237v36%22%20stroke%3D%22%23ff596e%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22576%22%20y%3D%22247%22%20width%3D%228%22%20height%3D%2216%22%20rx%3D%221%22%20fill%3D%22%23ff596e%22%2F%3E%3Cpath%20d%3D%22M610%20222v37%22%20stroke%3D%22%2332dba0%22%20stroke-width%3D%221.3%22%2F%3E%3Crect%20x%3D%22606%22%20y%3D%22232%22%20width%3D%228%22%20height%3D%2217%22%20rx%3D%221%22%20fill%3D%22%2332dba0%22%2F%3E%3C%2Fsvg%3E");
 background-repeat:repeat;background-size:700px 460px;background-position:center top;
}
@media(max-width:600px){main::before{background-size:495px 325px}}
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

/* Identity, evidence and actions read at three distinct typographic levels. */
#t-pre .vault-card-head h5,#quantInstrumentTitle{
 color:var(--qt-focus);font-family:system-ui,sans-serif;font-size:clamp(1.08rem,3.2vw,1.38rem);
 font-weight:790;letter-spacing:-.015em
}
#t-pre .vault-instrument{color:var(--qt-amber);font-weight:710}
#t-pre .vault-backtest-stats>div{
 background:color-mix(in srgb,var(--qt-surface) 78%,var(--qt-canvas));padding:.44rem .44rem .48rem
}
#t-pre .vault-backtest-stats dt{
 font:650 .66rem/1.22 system-ui,sans-serif;letter-spacing:.045em;text-transform:uppercase
}
#t-pre .vault-backtest-stats dd{
 color:var(--qt-number);font:750 clamp(.74rem,2.7vw,.94rem)/1.22 ui-monospace,SFMono-Regular,Consolas,monospace;
 font-variant-numeric:tabular-nums;letter-spacing:-.025em;margin:.24rem 0 0;overflow-wrap:anywhere
}
#t-pre .vault-backtest-stats .vault-gain{color:var(--qt-up)}
#t-pre .vault-backtest-stats .vault-loss{color:var(--qt-down)}
#t-pre .vault-backtest-stats .vault-risk{color:var(--qt-risk)}
#t-pre .vault-card-actions :is(a,button){font-size:.86rem}
#t-pre .vault-backtest-window{line-height:1.35}
@media(max-width:375px){
 #t-pre .vault-backtest-stats{gap:.2rem}
 #t-pre .vault-backtest-stats>div{padding:.35rem .3rem}
 #t-pre .vault-backtest-stats dt{letter-spacing:.005em}
}
"""

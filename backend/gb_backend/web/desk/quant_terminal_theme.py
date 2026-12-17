"""Shared chrome and authentication theme for the Quant Lab shell."""

CSS = r"""
:root{
 --qt-bg:#090b0d;--qt-surface:#111418;--qt-raised:#191d22;--qt-border:#30363d;
 --qt-text:#e8ebee;--qt-dim:#a6afb9;--qt-amber:#ffb000;--qt-focus:#ffc454;
 --qt-up:#31ca8b;--qt-down:#ff7986;--qt-risk:#ffcf65;--qt-number:#f0f4fb;--qt-brand:#43d591;--qt-canvas:#030506;
}
body{
 color:var(--qt-text);background-color:var(--qt-canvas);
 background-image:radial-gradient(ellipse at 9% 10%,color-mix(in srgb,var(--qt-brand) 7%,transparent),transparent 72%);
 background-size:100% clamp(38rem,110vh,70rem);
 background-repeat:no-repeat;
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
/* A Green Bull edge is the default on surfaces regardless of accent choice. */
:root{--qt-green-edge:color-mix(in srgb,var(--qt-brand) 27%,var(--qt-border))}
main :is(section.card,article.card,details.card,div.card),
#t-pre :is(.vault-strategy,.vault-backtest-stats>div,.vault-privacy),
#t-quant-compare :is(.vault-compare-head,.compare-table,svg),
#quantAppearance{border:1px solid var(--qt-green-edge)}
#t-pre .vault-head,#t-quant-compare .vault-compare-head{border-color:var(--qt-green-edge);border-block-start-color:var(--qt-amber)}
#t-pre [data-visibility=public] .vault-privacy{border-color:var(--qt-green-edge)}

"""

_FONT_ROLES = {
    "display": ("GB Display", "space-grotesk", "300 700"),
    "identity": ("GB Identity", "manrope", "200 800"),
    "body": ("GB Body", "inter", "100 900"),
    "label": ("GB Label", "ibm-plex-sans-condensed", "600"),
    "numeric": ("GB Numeric", "jetbrains-mono", "100 800"),
}


def _terminal_font_faces():
    from base64 import b64encode
    from pathlib import Path

    assets = Path(__file__).with_name("typefaces")
    for family, filename, weight in _FONT_ROLES.values():
        data = b64encode((assets / (filename + ".woff2")).read_bytes()).decode("ascii")
        yield ('@font-face{font-family:"'+family+'"; font-style:normal; font-display:swap; font-weight:'+weight
               +';src:url(data:font/woff2;base64,'+data+') format("woff2");'
               +'unicode-range:U+0000-00FF,U+2000-206F,U+20B9,U+2212;}')


CSS += "\n" + "\n".join(_terminal_font_faces()) + r"""
/* Five use-specific faces; device fonts retain native Bengali/Hindi glyphs. */
:root{
 --qt-font-display:"GB Display","Noto Sans Bengali","Noto Sans Devanagari",system-ui,sans-serif;
 --qt-font-identity:"GB Identity","Noto Sans Bengali","Noto Sans Devanagari",system-ui,sans-serif;
 --qt-font-body:"GB Body","Noto Sans Bengali","Noto Sans Devanagari",system-ui,sans-serif;
 --qt-font-label:"GB Label","Noto Sans Bengali","Noto Sans Devanagari",system-ui,sans-serif;
 --qt-font-numeric:"GB Numeric",ui-monospace,"Noto Sans Bengali","Noto Sans Devanagari",monospace;
}
body,:is(main,header.top,#drawer,#bnav,#gbQuickBar) :is(button,input,select,textarea){font-family:var(--qt-font-body)}
main :is(h1,h2,h3,h4),#auth #deskSignInTitle{font-family:var(--qt-font-display)}
#t-pre .vault-card-head h5,#t-pre .vault-instrument,#quantInstrumentTitle{font-family:var(--qt-font-identity)}
main :is(legend,dt,th),#t-pre :is(.vault-filters label,.vault-backtest-stats dt,.vault-kicker),
:is(#quantNav,#drawer) .ngrp,#t-quant-compare .vault-compare-head span{font-family:var(--qt-font-label)}
#t-pre :is(.vault-backtest-stats dd,.vault-folderstrip small),
#t-quant-compare :is(.compare-metrics dd,.compare-table td),main .qt-number{font-family:var(--qt-font-numeric);font-variant-numeric:tabular-nums}

#t-quant-compare :is(#compareRun:not(:disabled),.compare-modes button[aria-pressed=true]){
 background:var(--qt-fill);color:var(--qt-ink);border-color:var(--qt-active-border);box-shadow:none
}
#t-quant-compare .compare-metrics>div,#t-quant-compare .compare-breakdown{
 border-color:var(--qt-green-edge);background:var(--qt-surface)
}
#t-quant-compare .compare-metrics dd{color:var(--qt-number)}
"""

CSS += r"""
/* The Compare desk uses an analytics surface, not the Library wallpaper. */
:root[data-quant-page=quant-compare] body.quant-signed-in{
 background-color:#040609;
 background-image:radial-gradient(ellipse at 12% 17%,#153559a3,transparent 64%),
                  radial-gradient(ellipse at 88% 60%,#27204791,transparent 65%);
 background-size:100% max(55rem,100%),100% 100%;background-repeat:no-repeat
}
:root[data-quant-page=quant-compare] body.quant-signed-in main::before{
 opacity:calc(var(--qt-pattern-opacity) + 6%);background-size:850px 558px;background-position:right top
}
@media(max-width:600px){
 :root[data-quant-page=quant-compare] body.quant-signed-in main::before{background-size:550px 361px;background-position:center top}
}
#t-quant-compare #compareForm{padding:.75rem}
#t-quant-compare .compare-picker{margin-bottom:.9rem;display:grid;gap:.3rem}
#compareSearch{
 box-sizing:border-box;width:100%;min-height:44px;font-size:16px;
 color:var(--qt-text);background:var(--qt-canvas);border:1px solid var(--qt-green-edge);border-radius:.5rem;padding:.45rem .6rem
}
#compareSearchStatus{color:var(--qt-dim);font-size:.76rem;margin:.15rem 0 .1rem}
#compareMatches{display:grid;gap:.28rem}
#compareMatches[hidden]{display:none}
#compareMatches .compare-match{
 min-height:44px;border:1px solid var(--qt-green-edge);border-radius:.48rem;
 background:var(--qt-raised);color:var(--qt-text);text-align:start;
 display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.2rem .7rem;padding:.35rem .55rem
}
#compareMatches .compare-match:hover{background:var(--qt-active);border-color:var(--qt-active-border)}
#compareMatches .compare-match span{font-size:.72rem;color:var(--qt-dim)}
#compareSelectionCount{font:650 .8rem var(--qt-font-numeric);color:var(--qt-focus);margin-left:.4rem}
#t-quant-compare .compare-pick{display:grid;grid-template-columns:minmax(0,1fr) auto auto;align-items:center}
#t-quant-compare .compare-pick small{display:block;font-size:.72rem;color:var(--qt-dim)}
#t-quant-compare .compare-pick label{display:flex;flex-wrap:wrap;gap:.2rem;align-items:center}
#t-quant-compare .compare-identity{color:var(--qt-focus);overflow-wrap:anywhere;font-family:var(--qt-font-identity)}
#t-quant-compare .compare-remove{min-height:44px;font-size:.74rem}
#t-quant-compare .compare-chart-tools{display:flex;flex-wrap:wrap;align-items:center;gap:.4rem;margin:.15rem 0 .5rem}
#t-quant-compare .compare-chart svg{width:100%;max-height:none;height:auto}
#t-quant-compare #compareChartDialog{
 width:min(96vw,1500px);max-width:none;max-height:94dvh;overflow:auto;box-sizing:border-box;
 padding:clamp(.65rem,2vw,1.4rem);border:1px solid var(--qt-green-edge);border-radius:.8rem;
 color:var(--qt-text);background:var(--qt-bg)
}
#t-quant-compare #compareChartDialog::backdrop{background:#02040ad9}
#compareChartDialog header{display:flex;justify-content:space-between;gap:.5rem;align-items:center}
#compareChartDialog h3{margin:.35rem 0;max-width:85%}
#t-quant-compare #compareChartStage svg{width:100%;height:auto;max-height:70dvh}
@media(max-width:390px){#t-quant-compare .compare-pick{grid-template-columns:minmax(0,1fr) auto}
 #t-quant-compare .compare-pick>div{grid-column:1/-1}}
"""

CSS += r"""
#t-pre #librarySelect{min-height:44px}
#t-pre #librarySelect[aria-pressed=true],#t-pre .vault-strategy[data-bulk-selected=true]{border-color:var(--qt-active-border);background:var(--qt-active)}
#t-pre .vault-bulk{padding:.7rem;margin:.4rem 0 .75rem;background:var(--qt-surface);border:1px solid var(--qt-green-edge);border-radius:.55rem}
#t-pre .vault-bulk p{margin:.18rem 0 .35rem;color:var(--qt-dim);font-size:.8rem}
#t-pre .vault-bulk button{margin:.18rem;min-height:44px}
#t-pre #libraryBulkTrash{color:var(--qt-down);border-color:var(--qt-down)}
#t-pre .vault-bulk-check{width:1.25rem;height:1.25rem;min-height:0!important;flex:0 0 auto;accent-color:var(--qt-amber)}
#t-pre .vault-strategy[data-bulk-selected] .vault-card-head h5{margin-right:auto}
#t-quant-compare .compare-search-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:stretch;gap:.38rem}
#t-quant-compare #compareBrowse{min-height:44px;color:var(--qt-focus);padding:.35rem .48rem}
#t-quant-compare .compare-mode{margin:.75rem 0;display:flex;gap:.4rem;flex-wrap:wrap}
#t-quant-compare .compare-mode label{min-height:42px;display:inline-flex;align-items:center;gap:.3rem;padding:.15rem .43rem;border:1px solid var(--qt-green-edge);border-radius:.45rem}
#t-quant-compare .compare-mode label:has(:checked){border-color:var(--qt-active-border);background:var(--qt-active)}
#t-quant-compare .compare-mode input,#compareFolderEntries input{accent-color:var(--qt-amber)}
#t-quant-compare .compare-pick.compare-unweighted{grid-template-columns:minmax(0,1fr) auto}
#t-quant-compare #compareBrowseDialog{width:min(94vw,540px);max-height:87dvh;overflow:auto;padding:.8rem;border:1px solid var(--qt-green-edge);border-radius:.8rem;color:var(--qt-text);background:var(--qt-bg)}
#compareBrowseDialog::backdrop{background:#02040ad9}
#compareBrowseDialog :is(header,footer,.compare-folder-path){display:flex;align-items:center;justify-content:space-between;gap:.45rem;margin:.2rem 0}
#compareBrowseDialog p{color:var(--qt-dim);font-size:.8rem}
#compareFolderEntries{display:grid;gap:.3rem;margin:.5rem 0}
#compareFolderEntries :is(button,label){min-height:44px;text-align:start;border:1px solid var(--qt-green-edge);border-radius:.48rem;padding:.38rem .55rem;display:flex;gap:.7rem;align-items:center}
#compareFolderEntries button{background:var(--qt-raised)}
#compareBrowseApply:not(:disabled){background:var(--qt-fill);color:var(--qt-ink);box-shadow:none}
:root[data-quant-page=quant-compare] body.quant-signed-in{
 background-image:radial-gradient(ellipse at 12% 17%,#10243e90,transparent 64%),
                  radial-gradient(ellipse at 88% 60%,#1b163060,transparent 65%)
}
"""

CSS += r"""
/* Translucent surface only: never dim text or add a full-page blur pass. */
:root{
 --qt-card-glass:color-mix(in srgb,var(--qt-surface) 84%,transparent);
 --qt-metric-glass:color-mix(in srgb,var(--qt-surface) 97%,transparent)
}
main :is(section.card,article.card,details.card,div.card),
#t-pre article.vault-strategy,
#t-quant-compare .compare-breakdown,#quantAppearance{
 background:var(--qt-card-glass)
}
#t-pre .vault-backtest-stats>div,#t-quant-compare .compare-metrics>div{
 background:var(--qt-metric-glass)
}
#t-pre .vault-strategy[data-bulk-selected=true]{
 background:color-mix(in srgb,var(--qt-active) 90%,transparent)
}
@media(forced-colors:active),print{
 :root{--qt-card-glass:Canvas;--qt-metric-glass:Canvas}
}
"""

CSS += r"""
/* Apply the demo surfaces to the original Builder controls as well. */
#t-quant-builder :is(.builder-toolbar,.card,.cond,.ind) {
 background:var(--qt-card-glass);border-color:var(--qt-green-edge)
}
#t-quant-builder :is(#builderName,#builderInstrument) {
 color:var(--qt-focus);font-family:var(--qt-font-identity)
}
#t-quant-builder :is(input[type=number],.qt-number) {
 font-family:var(--qt-font-numeric);font-variant-numeric:tabular-nums
}
#t-quant-builder :is(summary,.builder-toolbar label) {font-family:var(--qt-font-label)}
#t-quant-builder .btn.p:not(:disabled) {
 background:var(--qt-fill);color:var(--qt-ink);border-color:var(--qt-active-border)
}
"""

CSS += r"""
/* The legacy shell adds quick-bar colours after the inserted stylesheet at the same specificity. */
header.top #gbQuickContext {color:var(--qt-focus)}
header.top #gbQuickTabs button {
 background:var(--qt-raised);color:var(--qt-text);border-color:var(--qt-border)
}
header.top #gbQuickTabs button:is(:hover,:focus-visible,[aria-current=page]) {
 background:var(--qt-active);color:var(--qt-focus);border-color:var(--qt-active-border)
}
header.top #gbQuickTabs button:hover:not(:focus-visible) {outline:none}
header.top #gbQuickTabs button:focus-visible {outline:2px solid var(--qt-focus);outline-offset:-2px}

/* The floating copilot stays themed outside the main content and on non-Builder pages. */
#quantCopilot #gbLauncher,#quantCopilot #gbPopupAlert {
 background:var(--qt-active);color:var(--qt-focus);border-color:var(--qt-active-border)
}
#quantCopilot #gbLauncher:hover {background:var(--qt-raised);border-color:var(--qt-focus)}
#quantCopilot #gbPopupAlert[data-urgent=true] {border-color:var(--qt-risk)}
#quantCopilot #gbPanel {
 background:var(--qt-surface);color:var(--qt-text);border-color:var(--qt-active-border)
}
#gbPanel .gb-ai-header {
 background:var(--qt-active);border-color:var(--qt-active-border)
}
#gbPanel .gb-ai-header h2 {color:var(--qt-focus)}
#gbPanel :is(button,input:not([type=checkbox])) {
 background:var(--qt-raised);color:var(--qt-text);border-color:var(--qt-border)
}
#gbPanel #gbSubmit:not(:disabled) {
 background:var(--qt-fill);color:var(--qt-ink);border-color:var(--qt-active-border)
}
#gbPanel #gbChatThread {background:var(--qt-bg)}
#gbPanel #gbChatThread .gb-chat-user {background:var(--qt-active);color:var(--qt-focus)}
#gbPanel #gbChatThread .gb-chat-assistant {background:var(--qt-raised);color:var(--qt-text)}
#quantCopilot :is(#gbLauncher,#gbPanel :is(button,input)):focus-visible {
 outline:2px solid var(--qt-focus);outline-offset:2px
}
"""

CSS += r"""
/* Quant workbench: one backdrop, layered cards, and distinct actions. */
:root {
 --qt-workbench-glass:color-mix(in srgb,var(--qt-surface) 72%,transparent);
 --qt-workbench-inset:color-mix(in srgb,var(--qt-bg) 89%,transparent);
 --qt-workbench-edge:color-mix(in srgb,var(--qt-brand) 33%,var(--qt-border));
 --qt-workbench-canvas:#030507
}
:root:is([data-quant-page=quant-builder],[data-quant-page=res]) body.quant-signed-in {
 background-color:var(--qt-workbench-canvas);
 background-image:radial-gradient(ellipse at 84% 6%,#10203180,transparent 68%);
 background-size:100% min(64rem,130vh);background-repeat:no-repeat
}
:root[data-quant-page=res] body.quant-signed-in {
 background-image:radial-gradient(ellipse at 75% 12%,#101d2d8a,transparent 68%)
}
:root:is([data-quant-page=quant-builder],[data-quant-page=res]) body.quant-signed-in main::before {
 background-repeat:no-repeat;background-position:top 1rem right;
 background-size:min(100%,960px) auto;
 opacity:calc(16% + var(--qt-pattern-mix))
}
#t-quant-builder,#t-res {--qt-card-glass:var(--qt-workbench-glass)}
#t-quant-builder>h2,#t-res>h2 {
 position:relative;margin:.25rem 0 .8rem;padding:.35rem 0 .72rem;
 color:var(--qt-text);font:750 clamp(1.42rem,4.7vw,2.17rem)/1.2 var(--qt-font-display);
 letter-spacing:-.025em;border-bottom:1px solid var(--qt-border)
}
#t-quant-builder>h2::after,#t-res>h2::after {
 content:"";position:absolute;bottom:-1px;inset-inline-start:0;
 width:3.1rem;height:2px;border-radius:2px;background:var(--qt-fill)
}
#t-quant-builder :is(.builder-toolbar,.card),#t-res :is(.card,.gb-backtest-card) {
 border:1px solid var(--qt-workbench-edge);border-radius:12px;
 background:var(--qt-workbench-glass);box-shadow:0 8px 24px #0002
}
#t-quant-builder .builder-toolbar {gap:.72rem;align-items:end;padding:clamp(.72rem,2vw,1.05rem)}
#t-quant-builder .builder-toolbar label {flex:1 1 12.5rem;min-width:0}
#t-quant-builder :is(.cond,.ind),#t-res .gb-backtest-kpis>div {
 background:var(--qt-workbench-inset);border:1px solid var(--qt-border);border-radius:8px
}
#t-quant-builder :is(.card summary,.builder-toolbar label),#t-res .gb-backtest-kpis small {color:var(--qt-text)}
#t-quant-builder .card summary {
 display:flex;min-height:44px;gap:.65rem;align-items:center;justify-content:space-between;
 font-size:1rem;line-height:1.38
}
#t-quant-builder .card[open]>summary {border-bottom:1px solid var(--qt-border);padding-bottom:.35rem}
:is(#t-quant-builder,#t-res) :is(input:not([type=checkbox],[type=radio],[type=range]),select,textarea) {
 min-height:44px;border:1px solid var(--qt-border);border-radius:8px;
 background:var(--qt-workbench-inset);color:var(--qt-text);color-scheme:dark
}
:is(#t-quant-builder,#t-res) :is(button,input,select,textarea,summary):focus-visible {
 outline:2px solid var(--qt-focus);outline-offset:2px
}
:is(#t-quant-builder,#t-res) :is(.btn,.gb-backtest-tabs button,button:not([class])) {
 min-height:44px;padding:.44rem .78rem;border:1px solid var(--qt-border);border-radius:8px;
 background:var(--qt-raised);color:var(--qt-text);box-shadow:none
}
:is(#t-quant-builder,#t-res) :is(.btn,.gb-backtest-tabs button,button:not([class])):hover:not(:disabled) {
 border-color:var(--qt-active-border);background:var(--qt-active);color:var(--qt-focus)
}
:is(#t-quant-builder,#t-res) :is(.btn.p,#quantBuilderBacktest,button[type=submit]):not(:disabled) {
 border-color:var(--qt-active-border);background:var(--qt-fill);color:var(--qt-ink);
 font-weight:750;box-shadow:0 2px 8px #0003
}
#t-quant-builder #quantBuilderBacktest:not(:disabled) {min-width:7.2rem}
:is(#t-quant-builder,#t-res) button:disabled {
 opacity:1;background:var(--qt-bg);border-color:var(--qt-border);color:var(--qt-dim);cursor:not-allowed
}
#t-quant-builder .quant-builder-runbar {
 background:color-mix(in srgb,var(--qt-surface) 96%,transparent);border-color:var(--qt-workbench-edge);
 border-radius:12px;box-shadow:0 8px 24px #0007
}
#t-quant-builder .quant-builder-runbar span {color:var(--qt-dim)}
#t-res #quantResultsMain label {display:block;color:var(--qt-dim)}
#t-res #quantResultsChoice {margin:.32rem 0 .45rem}
#t-res .gb-backtest-card:has(> .gb-backtest-chart) {overflow:hidden}
#t-res .gb-backtest-card>.gb-backtest-chart {display:block;width:100%;margin-inline:0}
@media(max-width:600px) {
 :root:is([data-quant-page=quant-builder],[data-quant-page=res]) body.quant-signed-in main::before {
  background-size:125% auto;background-position:top 2.4rem right
 }
 :is(#t-quant-builder,#t-res) :is(input:not([type=checkbox],[type=radio],[type=range]),select,textarea) {font-size:16px}
 #t-quant-builder .builder-toolbar label {flex:1 1 9.5rem}
 #t-quant-builder .builder-toolbar label:first-child {flex-basis:100%}
}
@media(forced-colors:active),print {
 :root {--qt-workbench-glass:Canvas;--qt-workbench-inset:Canvas;--qt-workbench-edge:CanvasText}
}
"""

CSS += r"""
/* Do not let the legacy green controls leak into a different active palette. */
header.top #menubtn,header.top #quantMenuClose {
 color:var(--qt-text);background:var(--qt-raised);border-color:var(--qt-border);box-shadow:none
}
header.top #menubtn:hover,header.top #menubtn[aria-expanded=true] {
 color:var(--qt-focus);background:var(--qt-active);border-color:var(--qt-active-border)
}
#drawer #quantMenuClose {
 color:var(--qt-text);background:var(--qt-raised);border-color:var(--qt-border)
}
header.top .gsearch .gsi {color:var(--qt-dim)}
header.top #gsr.quant-suggest {
 background:var(--qt-surface);color:var(--qt-text);border-color:var(--qt-border)
}
#gsr.quant-suggest :is(.quant-suggest-note,.quant-exchange,[role=option] small) {color:var(--qt-dim)}
#gsr.quant-suggest [role=option] {border-color:var(--qt-border)}
#gsr.quant-suggest [role=option]:is(:hover,[aria-selected=true]) {
 color:var(--qt-focus);background:var(--qt-active)
}
#quantNav .ni[aria-current=page]::before,#bnav button.on:not(.bull)::after {
 background:var(--qt-fill);box-shadow:none
}
#t-quant-builder :is(input[type=checkbox],input[type=radio]),#t-res input[type=checkbox] {
 accent-color:var(--qt-focus)
}
:is(#t-quant-builder,#t-res) .btn.danger:not(:disabled) {
 color:var(--qt-down);border-color:color-mix(in srgb,var(--qt-down) 35%,var(--qt-border));
 background:color-mix(in srgb,var(--qt-down) 9%,var(--qt-surface))
}
"""

CSS += r"""
/* Shared natural palette: slate for the surface, blue for depth, green for identity. */
:root {
 color-scheme:dark;
 --qt-sky-light:#122436;
 --qt-clay:#030507;
 --qt-card-glass:color-mix(in srgb,var(--qt-surface) 76%,transparent)
}
body.quant-signed-in {
 background-color:var(--qt-clay);
 background-image:radial-gradient(ellipse at 81% 4%,color-mix(in srgb,var(--qt-sky-light) 66%,transparent),transparent 70%);
 background-size:100% min(66rem,135vh);background-repeat:no-repeat
}
body.quant-signed-in main::before {background-repeat:no-repeat}
body.quant-signed-in main :is(section.card,article.card,details.card,div.card) {
 border-color:var(--qt-workbench-edge)
}
body.quant-signed-in main .btn:not(.p,.g,.danger,.buy,.sell,[aria-pressed=true]):not(:disabled) {
 color:var(--qt-text);background:var(--qt-raised);border-color:var(--qt-border);box-shadow:none
}
body.quant-signed-in main .btn:not(.danger,.buy,.sell):is([aria-pressed=true],[aria-current=page]):not(:disabled) {
 color:var(--qt-focus);background:var(--qt-active);border-color:var(--qt-active-border)
}
body.quant-signed-in main .btn:is(.p,.g):not(.danger,.buy,.sell):not(:disabled) {
 color:var(--qt-ink);background:var(--qt-fill);border-color:var(--qt-active-border);box-shadow:none
}
body.quant-signed-in #t-quant-builder .btn.g:not(.p):not(:disabled) {
 color:var(--qt-text);background:var(--qt-raised);border-color:var(--qt-border)
}
body.quant-signed-in #quantBuilderBacktest {display:inline-flex;gap:.32rem;align-items:center;justify-content:center}
#quantBuilderBacktest .quant-run-icon {width:13px;height:13px;flex:none}
#t-quant-builder :is(.note:not(.warn,.danger),.sub,#status),
#t-res :is(.note:not(.warn,.danger),.gb-backtest-card>p) {color:var(--qt-dim)}
@media(forced-colors:active),print {
 :root {--qt-card-glass:Canvas;--qt-clay:Canvas}
}
"""


def _studio_photo():
    """Load the single compressed decorative background; no provider, chart or live data."""
    from base64 import b64encode
    from pathlib import Path

    photo = Path(__file__).with_name("terminal_studio.webp").read_bytes()
    return 'url("data:image/webp;base64,' + b64encode(photo).decode("ascii") + '")'


CSS += ':root{--qt-studio-photo:' + _studio_photo() + '}' + r"""
/* The art is a stable, noninteractive viewport layer, not part of the scroll tree. */
:root[data-quant-page] body.quant-signed-in {background-color:var(--qt-clay);background-image:none}
:root[data-quant-page] body.quant-signed-in > #quantLabBackdrop {
 position:fixed;inset:0 0 auto;width:auto;height:100vh;height:100lvh;z-index:-1;pointer-events:none;
 transform:translateZ(0);
 background-image:linear-gradient(105deg,#030609e6 0%,#030609ab 50%,#0306094d 100%),var(--qt-studio-photo);
 background-repeat:no-repeat,no-repeat;background-position:center,center;
 background-size:cover,cover;opacity:1;
}
:root:is([data-quant-page=quant-builder],[data-quant-page=pre]) body.quant-signed-in > #quantLabBackdrop {
 background-position:center,right 32% center
}
:root:is([data-quant-page=res],[data-quant-page=quant-analysis]) body.quant-signed-in > #quantLabBackdrop {
 background-position:center,right 12% center
}
@media(max-width:700px) {
 :root[data-quant-page] body.quant-signed-in > #quantLabBackdrop {
  background-image:linear-gradient(90deg,#030609e6,#03060972),var(--qt-studio-photo);
  background-position:center,72% center
 }
}
@media(forced-colors:active),print {
 :root[data-quant-page] body.quant-signed-in > #quantLabBackdrop {display:none}
}
"""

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

# Original decorative geometry only: no prices, account fields, or provider art.
_PAGE_SCENES = {
    "home": """
        <path d="M300 246l49-40 35 20 63-62 38 13 68-64" stroke="#3ad39c"/>
        <path d="M290 315V285h30v30m28 0v-49h30v49m28 0v-33h30v33m28 0v-76h30v76m28 0v-93h30v93" fill="#2b72b5" fill-opacity=".3"/>
        <path d="M80 100h56m-56 20h105m-105 20h75" stroke="#53b1ef"/>
    """,
    "scan": """
        <circle cx="475" cy="219" r="112"/><circle cx="475" cy="219" r="82"/><circle cx="475" cy="219" r="49"/>
        <path d="M350 219h250M475 94v250M475 219l92-62" stroke-dasharray="4 9"/>
        <path d="M475 219l98-55-22 104Z" fill="#31bca6" fill-opacity=".26"/>
        <circle cx="543" cy="174" r="5" fill="#42d7a1"/><circle cx="418" cy="262" r="5" fill="#efcb70"/>
    """,
    "mchart": """
        <path d="M174 272h430M188 150v185M319 150v185M456 150v185M592 150v185" stroke-dasharray="6 8"/>
        <path d="M181 274l69-7 57-49 60 34 61-74 52 7 50-52 69 23" stroke="#45d7a0"/>
        <path d="M182 305l69-12 57-21 61 1 62-28 49-15 51-26 69-13" stroke="#edc46a"/>
        <path d="M462 124v215m-12-109h24" stroke="#a1d9fd"/>
    """,
    "intel": """
        <path d="M272 157c30-54 72-73 124-64 60-34 127-19 166 18 62 12 94 62 88 125-32 22-89 32-122 58-54 36-106 12-146-16-60 15-113-37-110-121Z" stroke-dasharray="2 6"/>
        <path d="M307 223Q428 88 601 226M340 255Q469 139 554 262M375 133Q487 228 621 171" stroke="#4bb3f0"/>
        <circle cx="307" cy="223" r="5" fill="#38dd9f"/><circle cx="554" cy="262" r="5" fill="#38dd9f"/><circle cx="621" cy="171" r="5" fill="#38dd9f"/>
    """,
    "fund": """
        <path d="M315 320V210h48v110h-48Zm62 0V168h48v152h-48Zm62 0V189h48v131h-48Zm62 0V136h48v184h-48Z" fill="#2a84be" fill-opacity=".25"/>
        <path d="M290 320h285m-276-44h268m-268-44h268m-268-44h268" stroke-dasharray="4 8"/>
        <path d="M336 199l65-53 65 31 64-70" stroke="#36d099"/>
    """,
    "quant-labs": """
        <path d="M289 249l69-82 90 62 84-91m-174 29 90 62 65 81m-224-61 224 61 79-83m-60-89 60 89" stroke="#5697da"/>
        <circle cx="289" cy="249" r="12"/><circle cx="358" cy="167" r="19" fill="#358dec" fill-opacity=".32"/>
        <circle cx="448" cy="229" r="24"/><circle cx="532" cy="138" r="14"/><circle cx="513" cy="310" r="12"/><circle cx="592" cy="227" r="16" fill="#36cba5" fill-opacity=".34"/>
    """,
    "quant-analysis": """
        <path d="M305 292l99-153 143 54 52 117-191 36Z" stroke="#3bd39b"/>
        <path d="M340 281l72-110 103 43 38 85-141 23Z"/><path d="M376 276l47-71 66 25 25 59-90 14Z"/>
        <path d="M435 257 404 139m31 118 112-64m-112 64 164 53m-164-53-27 89m27-89-130 35" stroke-dasharray="3 7"/>
    """,
    "sai": """
        <path d="M421 206h70v70h-70Zm-14-14h98v98h-98Z"/>
        <path d="M437 192v-44h-56l-43-40m137 84v-63h62l32-36m-64 126h56l55 34m-211-27h-64l-46 33m142 31v67h-71m109-67v51h69l32 30" stroke="#39cfa1"/>
        <circle cx="456" cy="241" r="18" fill="#4089c5" fill-opacity=".35"/>
    """,
    "quant-builder": """
        <rect x="287" y="142" width="102" height="48" rx="7"/><rect x="443" y="223" width="102" height="48" rx="7"/>
        <rect x="287" y="302" width="102" height="48" rx="7"/><rect x="568" y="142" width="75" height="48" rx="7"/>
        <path d="M389 167h44l27 56m85 24h60v-57m-162 57h-83l-22 55m51 25h102l40-56" stroke="#3bcda2"/>
        <circle cx="433" cy="167" r="6" fill="#e5bd5c"/><circle cx="605" cy="247" r="6" fill="#e5bd5c"/>
    """,
    "res": """
        <path d="M259 300h365M270 155v181m-11-92h365m-365-52h365" stroke-dasharray="4 9"/>
        <path d="M270 271l42-14 42 8 41-60 44-18 38 19 44-53 42 16 56-60" stroke="#38df9d" stroke-width="2.5"/>
        <path d="M270 301h42l42 30 41-30h44l38 25 44-25 42 19 56-19" stroke="#f67e8e"/>
    """,
    "quant-compare": """
        <path d="M254 315h377M274 133v210m-20-108h377" stroke-dasharray="4 9"/>
        <path d="M266 308l46-22 45 10 48-51 42-16 47-40 43 10 41-42 47-42" stroke="#3bd999" stroke-width="2.5"/>
        <path d="M266 313l46-30 45 26 48-12 42-74 47 12 43-41 41 13 47-15" stroke="#6aceff" stroke-width="2.5"/>
        <path d="M266 319l46-38 45 16 48-22 42 9 47-17 43 3 41-24 47 12" stroke="#ecc462"/>
    """,
    "paper": """
        <path d="M262 245h349" stroke-dasharray="6 9"/>
        <circle cx="321" cy="245" r="18" fill="#35ca9c" fill-opacity=".28"/><circle cx="439" cy="245" r="22"/>
        <circle cx="557" cy="245" r="18" fill="#ff7481" fill-opacity=".25"/>
        <path d="M321 227v-54h107m129 90v58h-96m-38-148 10 0-7-8m42 154-12 2 7 7" stroke="#63bae6"/>
    """,
    "pf": """
        <circle cx="458" cy="221" r="103" stroke="#2466ac" stroke-width="21"/>
        <path d="M458 118a103 103 0 0 1 95 143" stroke="#40d79e" stroke-width="21"/>
        <path d="M528 296a103 103 0 0 1-142-3" stroke="#edc86e" stroke-width="21"/>
        <path d="M458 144v-47h78m21 164h82m-253 33h-83" stroke-dasharray="4 6"/>
    """,
    "pfa": """
        <path d="M264 277C341 309 351 195 423 215S522 182 623 143L623 316C517 285 478 289 423 267S334 342 264 311Z" fill="#438de5" fill-opacity=".23"/>
        <path d="M264 295C341 328 351 214 423 241S526 232 623 225" stroke="#40d3a0"/>
        <path d="M264 301C341 337 351 245 423 259S528 275 623 281" stroke="#ecc469" stroke-dasharray="6 7"/>
    """,
    "alerts": """
        <path d="M250 268h73l32-39 23 67 31-129 36 130 24-45 30 16h120" stroke="#53c6f4" stroke-width="2.5"/>
        <path d="M272 313h330m-218-156v163" stroke-dasharray="5 7"/>
        <circle cx="409" cy="167" r="21" stroke="#f7cc61"/><circle cx="409" cy="167" r="5" fill="#f7cc61"/>
    """,
    "data": """
        <ellipse cx="342" cy="178" rx="66" ry="24"/><path d="M276 178v108c0 34 132 34 132 0V178m-132 39c0 34 132 34 132 0m-132 38c0 34 132 34 132 0"/>
        <path d="M410 233h65v-55h93m-92 56v62h92" stroke="#43d09c" stroke-dasharray="4 7"/>
        <rect x="567" y="152" width="42" height="51" rx="6"/><rect x="567" y="274" width="42" height="44" rx="6"/>
    """,
    "profile": """
        <rect x="320" y="139" width="248" height="156" rx="11"/>
        <circle cx="389" cy="192" r="21"/><path d="M351 258c0-45 76-45 76 0m34-72h65m-65 25h80m-80 25h57" stroke="#45cda2"/>
        <path d="M327 310h242m-206 13h173" stroke-dasharray="4 7"/>
    """,
    "settings": """
        <path d="M286 170h309m-309 64h309m-309 67h309" stroke="#559ce2"/>
        <circle cx="353" cy="170" r="12" fill="#469fd5"/><circle cx="515" cy="234" r="12" fill="#44ca9f"/><circle cx="416" cy="301" r="12" fill="#eac66b"/>
        <path d="M353 147v-28h-45m207 139v24h54m-153 42v23h-76" stroke-dasharray="4 7"/>
    """,
    "stock": """
        <path d="M273 218l72 10 63-51 55 33 45-70 106 36" stroke="#3fd29b" stroke-width="2.3"/>
        <circle cx="507" cy="140" r="29"/><path d="M529 162l39 40M508 110v-31m0 99v31m-30-69h-30m90 0h29" stroke-dasharray="3 6"/>
        <path d="M276 318h37l26-29h53l31-42h41" stroke="#5ab5ef"/>
    """,
}


def _page_backdrop_rules():
    from urllib.parse import quote

    for page, shapes in _PAGE_SCENES.items():
        drawing = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 700 460"><g fill="none" stroke="#5297d1" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.6">'+shapes+'</g></svg>'
        image = f'url("data:image/svg+xml,{quote(drawing)}")'
        yield f':root[data-quant-page="{page}"]{{--qt-page-decoration:{image}}}'
        yield f':root[data-quant-page="{page}"] body.quant-signed-in main::before{{background-image:{image}}}'


QUANT_BACKDROP_PAGES = frozenset(_PAGE_SCENES) | {"pre"}
CSS += "\n" + "\n".join(_page_backdrop_rules())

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


def _full_hd_art():
    """Decorative vector illustration, not a market chart or live data."""
    from urllib.parse import quote

    sky = """
<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="base" x2=".84" y2="1">
      <stop stop-color="#0a1c31"/><stop offset=".57" stop-color="#030709"/><stop offset="1" stop-color="#071810"/>
    </linearGradient>
    <radialGradient id="blue">
      <stop stop-color="#1d67af" stop-opacity=".67"/><stop offset="1" stop-color="#0b2f54" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="green">
      <stop stop-color="#1d7358" stop-opacity=".4"/><stop offset="1" stop-color="#073526" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="route">
      <stop stop-color="#4089ff" stop-opacity=".09"/><stop offset=".59" stop-color="#67befd" stop-opacity=".54"/>
      <stop offset="1" stop-color="#4ee3c5" stop-opacity=".34"/>
    </linearGradient>
  </defs>
  <path d="M0 0h1920v1080H0z" fill="url(#base)"/>
  <ellipse cx="1530" cy="225" rx="932" ry="498" fill="url(#blue)"/>
  <ellipse cx="350" cy="942" rx="687" ry="381" fill="url(#green)"/>
  <g fill="none" stroke="url(#route)" stroke-linecap="round">
    <path d="M0 840c155-34 235-146 399-139s255 108 425 67 225-210 414-231 287 32 444-58 173-118 238-137" stroke-width="2"/>
    <path d="M0 937c141-42 252-106 417-103s235 49 392 22 285-172 446-180 230 46 372-19 188-136 293-145" stroke-width="1.3"/>
    <path d="M65 935h136l126-122h156m850-322h144l83-87h146l111-99h103" stroke-width="1.5" stroke-dasharray="5 8"/>
  </g>
  <g fill="none" stroke="#87bdff" opacity=".35">
    <circle cx="1242" cy="284" r="70"/><circle cx="1242" cy="284" r="110" stroke-dasharray="2 9"/>
    <path d="M1242 152v24m0 216v24m-132-132h25m215 0h24"/>
  </g>
  <g fill="#7ebdff" opacity=".62"><circle cx="327" cy="813" r="3"/><circle cx="1560" cy="404" r="4"/><circle cx="1817" cy="305" r="3"/></g>
  <g fill="#ffc371" opacity=".65"><circle cx="399" cy="701" r="3.5"/><circle cx="1242" cy="284" r="3.5"/></g>
"""
    # A sparse ascending candlestick motif at the edge, deliberately unlabelled.
    bars = (
        (1040, 832, 32, True), (1097, 805, 46, True), (1154, 829, 40, False),
        (1211, 779, 50, True), (1268, 734, 40, True), (1325, 749, 36, False),
        (1382, 694, 53, True), (1439, 661, 48, True), (1496, 688, 37, False),
        (1553, 633, 47, True), (1610, 610, 35, True), (1667, 627, 33, False),
        (1724, 564, 49, True), (1781, 520, 38, True), (1838, 485, 49, True),
    )
    candles = ''.join(
        f'<g fill="{swatch}" stroke="{swatch}"><path d="M{x} {y-15}v{h+29}" stroke-width="2"/>'
        f'<rect x="{x-8}" y="{y}" width="16" height="{h}" rx="2"/></g>'
        for x, y, h, up in bars for swatch in ("#25896f" if up else "#b25562",)
    )
    return 'url("data:image/svg+xml,' + quote(sky + '<g opacity=".51">' + candles + '</g></svg>') + '")'


CSS += ':root{--qt-full-hd-art:' + _full_hd_art() + '}' + r"""
/* Fixed viewport plane: scrolling does not change these image coordinates. */
:root[data-quant-page] body.quant-signed-in {
 background-color:var(--qt-clay);background-image:none
}
:root[data-quant-page] body.quant-signed-in main::before {
 position:fixed;inset:0;width:auto;height:auto;z-index:0;pointer-events:none;
 background-image:var(--qt-page-decoration,none),var(--qt-full-hd-art);
 background-repeat:no-repeat,no-repeat;
 background-position:right max(2rem,9vw) top max(8rem,24vh),center center;
 background-size:min(62vw,1080px) auto,cover;
 opacity:calc(48% + var(--qt-pattern-mix));
}
@media(max-width:700px) {
 :root[data-quant-page] body.quant-signed-in main::before {
  background-position:left 44% top 26vh,right 28% center;
  background-size:134vw auto,cover
 }
}
@media(forced-colors:active),print {
 :root[data-quant-page] body.quant-signed-in main::before {display:none}
}
"""

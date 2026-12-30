"""Private Desk and Workspace base styles, responsive controls and state surfaces."""
from .research import CSS as RESEARCH_CSS
from .quick_nav import CSS as QUICK_CSS
from .market_inspector_view import CSS as MARKET_INSPECTOR_CSS
from .derivative_archive_view import CSS as DERIVATIVE_ARCHIVE_CSS

BRAND_CSS = """
:root{color-scheme:dark;--gb-night:#080f0d;--gb-surface:#101d17;--gb-raised:#14261e;--gb-line:#294237;--gb-text:#e4efe8;--gb-muted:#b4cbbf;--gb-emerald:#37d6a0}
body{background:var(--gb-night);color:var(--gb-text)}
.desk-panel,#workspace,#admin{background:var(--gb-surface);border-color:var(--gb-line)}
:is(#deskPanels,#labDock) :is(output,table,[role=status]){font-variant-numeric:tabular-nums}
.desk-brand{display:flex;align-items:center;gap:14px;margin:0;padding:14px 0 16px;border-bottom:1px solid #294237}
.desk-brand>div{min-width:0}
.desk-brand-mark{display:block;flex:0 0 auto;background:#0d1c16;border:1px solid #315144;border-radius:14px}
.desk-brand-kicker{display:block;margin:0 0 5px;color:#8dbbab;font-size:.68rem;letter-spacing:.1em;font-weight:650}
.desk-brand h1{margin:0;line-height:1.16;font-size:clamp(1.25rem,3.8vw,1.9rem);letter-spacing:-.025em;font-weight:700;overflow-wrap:anywhere}
.desk-brand-status{color:var(--gb-muted);margin:.65rem 0 .85rem;line-height:1.45;font-size:.88rem}
#auth{max-width:28rem;margin:clamp(20px,6vh,46px) auto;padding:clamp(17px,4vw,28px);background:#11231b;border-color:#315144}
#auth h2{margin:0 0 16px;line-height:1.2;letter-spacing:-.02em;font-size:1.45rem}
#auth label{margin:0 0 13px;color:#dbece4;font-size:.89rem;font-weight:600}
#auth input{display:block;min-height:46px;margin-top:6px;border-color:#547467;font-size:1rem;font-weight:400}
#auth button{width:100%;min-height:46px;margin:0;font-weight:650;border-color:#33866b;background:var(--gb-emerald);color:#092018}
#auth :is(input,button,summary):focus-visible{outline:2px solid #a5f3d6;outline-offset:2px}
#deskRegistration{margin-top:17px;padding-top:11px;border-top:1px solid #315144}
#deskRegistration summary{min-height:44px;padding-block:10px;color:#b4cbbf;cursor:pointer;line-height:1.4}
#deskRegistration form{margin-top:12px}
@media(max-width:420px){.desk-brand{padding-block:9px 12px;gap:10px}.desk-brand-mark{width:45px;height:45px}.desk-brand-kicker{font-size:.61rem}}
@media(forced-colors:active){.desk-brand-mark{border:1px solid CanvasText}}
"""

CSS="""*{box-sizing:border-box}body{margin:0;background:#0a1710;color:#e7f4ea;font:16px system-ui,sans-serif}main{max-width:780px;margin:auto;padding:24px}section{background:#13271b;border:1px solid #34513d;border-radius:14px;padding:18px;margin:16px 0}label{display:block;margin:12px 0}input,select,button{font:inherit;padding:10px;border:1px solid #64816c;border-radius:8px}input,select{width:100%;background:#0a1710;color:white}button{background:#91e5a9;color:#102418;margin:6px 8px 6px 0;cursor:pointer}button:disabled{opacity:.5}output{overflow-wrap:anywhere}article{border-top:1px solid #34513d;padding:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}[hidden]{display:none!important}
#deskNavigation{display:flex;gap:6px;flex-wrap:wrap;padding:12px 0 16px;margin-top:8px;border-top:1px solid #34513d}
#deskNavigation a{color:#b5f2c8;background:#203a2b;border:1px solid #42614a;padding:8px 12px;border-radius:8px;text-decoration:none;font-size:14px;line-height:1.3}
#deskNavigation a:focus-visible,#deskNavigation a:hover{outline:2px solid #a5edb9;outline-offset:2px}
#deskPanels{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;align-items:start}
.desk-panel{min-width:0;background:#101f17;border:1px solid #385141;border-radius:12px;padding:16px;scroll-margin-top:12px;overflow-wrap:anywhere}
.desk-panel:target{border-color:#a5edb9}
.desk-panel-head{border-bottom:1px solid #34513d;margin-bottom:14px;padding-bottom:10px}
.desk-panel-head span{font-size:11px;letter-spacing:.09em;color:#9dc5a8;font-weight:600}
.desk-panel-head h3{margin:4px 0;font-size:20px}
.desk-panel-head p{margin:5px 0 0;color:#b4c7ba;font-size:13px;line-height:1.4}
.desk-panel p{line-height:1.5}.desk-panel h4{margin:16px 0 8px}.desk-panel input[type=checkbox]{width:auto;accent-color:#91e5a9}
#deskBrokers #brokerProfile{margin-top:16px;padding-top:12px;border-top:1px solid #34513d}
#deskPanels input,#deskPanels select{min-width:0;max-width:100%}
#librarySettings{width:100%;max-width:100%;box-sizing:border-box;background:#0a1710;color:white;border:1px solid #64816c;border-radius:8px;padding:10px;font:14px monospace;resize:vertical}
/* Retained report tables must not split dates, contract identities or numbers
   into characters under the containing private panel's overflow-wrap rule. */
.saved-backtest-table{min-inline-size:0;max-inline-size:100%;overflow-x:auto;overscroll-behavior-inline:contain;margin-block:8px;scrollbar-color:#64816c #13271b}
.saved-backtest-table>table{width:max-content;min-width:100%;table-layout:auto;border-collapse:collapse;font-variant-numeric:tabular-nums}
.saved-backtest-table :is(th,td){white-space:nowrap;overflow-wrap:normal;word-break:normal;text-align:left;padding:6px 8px;border-bottom:1px solid #385141}
.saved-backtest-table:focus-visible{outline:2px solid #a5edb9;outline-offset:-2px}

.portfolio-toolbar,.portfolio-actions{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
#portfolioStatus,.portfolio-note{color:#b4c7ba;font-size:13px;margin:4px 0}
#portfolioValuation{margin:8px 0}.broker-portfolio{min-width:0;margin:8px 0;padding:10px;border:1px solid #385141;border-radius:8px;overflow-wrap:anywhere}.broker-portfolio h4{margin:0 0 8px}.broker-portfolio p{font-size:13px;margin:5px 0}.portfolio-report-link{color:#b5f2c8}.broker-portfolio details{margin:8px 0}.broker-portfolio summary{cursor:pointer}.holding-value{width:100%;font-size:12px;color:#b4c7ba}
#deskPortfolio article{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
#deskPortfolio article button:not(.instrument-link){font-size:13px;padding:6px 9px}
#holdingCancel{background:#263c30;color:#e7f4ea}
#deskPortfolio [aria-busy=true]{opacity:.7}
@media(min-width:1000px){
 main:has(>#workspace:not([hidden]):not(.instrument-open)){max-width:1440px}
 #deskPanels{grid-template-columns:repeat(2,minmax(0,1fr))}
 #deskCharts,#deskReports{grid-column:1/-1}
 #deskPortfolio form,#deskRouting form,#deskExecution form,#deskPaper form,#deskCharts form,#deskReports form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 12px;align-items:end}
 #deskPanels form button{justify-self:start}
 #deskPanels form label{min-width:0}
}
@media(max-width:600px){
 main{padding:12px}#workspace:not(.instrument-open){padding:12px}
 .desk-panel{padding:12px}#deskNavigation a{font-size:13px;padding:8px 10px}
}
"""

CSS += RESEARCH_CSS + QUICK_CSS + MARKET_INSPECTOR_CSS + DERIVATIVE_ARCHIVE_CSS + BRAND_CSS
CSS += """
/* Compose after the tool styles so keyboard and mobile behavior is consistent. */
:is(#deskPanels,#deskNavigation,#deskQuick,#labDock) {
 --desk-focus:#a5edb9;--desk-muted:#b4c7ba;--desk-surface:#0e2016;--desk-line:#42614a;
}
:is(#deskPanels,#deskNavigation,#deskQuick,#labDock) :focus-visible {
 outline:2px solid var(--desk-focus);outline-offset:2px;
}
:is(#deskPanels,#deskQuick,#labDock) button:not(:disabled) {
 transition:background-color .15s ease,border-color .15s ease,box-shadow .15s ease;
}
@media(hover:hover){
 :is(#deskPanels,#deskQuick,#labDock) button:enabled:hover{box-shadow:inset 0 0 0 1px currentColor}
}

#labDock .dock-shell > *,#labDock .dock-panel > *,#labDock .dock-body {
 min-width:0;max-width:100%;
}
#labDock .dock-panel {background:var(--desk-surface);border-color:var(--desk-line)}
#labDock .dock-panel > header {flex-wrap:wrap;overflow-wrap:anywhere}
#labDock .dock-controls label,#labDock .dock-panel :is(input,select,textarea) {min-width:0;max-width:100%}
#labDock .dock-panel table {font-variant-numeric:tabular-nums}
#labDock .dock-body :is(.evidence-scroll,.scan-results-wrap) {max-width:100%;overscroll-behavior-inline:contain}

/* State labels retain their own text and live-region semantics. */
:is(#deskPanels,#labDock) [role=status]:not(:empty) {
 color:var(--desk-muted);padding:.45rem .65rem;border-inline-start:2px solid var(--desk-line);
 background:var(--desk-surface);overflow-wrap:anywhere;
}
:is(#deskPanels,#labDock) [role=alert]:not(:empty) {
 color:#ffd0c3;border-inline-start:2px solid #ff977e;padding:.45rem .65rem;overflow-wrap:anywhere;
}
:is(#deskPanels,#labDock) [aria-busy=true] {cursor:progress}

@media(max-width:700px){
 #labDock .dock-shell,#labDock #dockCanvas{grid-template-columns:minmax(0,1fr)}
 #labDock #dockTools,#labDock .dock-controls{max-width:100%;min-width:0}
 #labDock button{max-width:100%;overflow-wrap:anywhere}
}
@media(pointer:coarse),(max-width:600px){
 :is(#deskPanels,#deskQuick,#labDock) :is(button,select,input:not([type=checkbox]):not([type=radio]),summary),
 #deskNavigation a {
  min-block-size:44px;
 }
 #labDock :is(button,select,summary),#deskNavigation a{min-inline-size:44px}
 #labDock :is(label:has(>input[type=checkbox]),label:has(>input[type=radio])){min-block-size:44px}
 #deskNavigation a{display:inline-flex;align-items:center}
}
@media(prefers-reduced-motion:reduce){
 :is(#deskPanels,#deskNavigation,#deskQuick,#labDock) *,
 :is(#deskPanels,#deskNavigation,#deskQuick,#labDock) *::before,
 :is(#deskPanels,#deskNavigation,#deskQuick,#labDock) *::after {
  animation:none!important;transition:none!important;scroll-behavior:auto!important;
 }
}
@media(forced-colors:active){
 :is(#deskPanels,#deskNavigation,#deskQuick,#labDock) :focus-visible {outline-color:Highlight}
}
"""

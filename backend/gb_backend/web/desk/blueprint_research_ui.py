"""Presentational skin for existing Chart Terminal and Research Workspace."""

STYLE = """
/* Existing chart renderer, research adapters and permission gates are unchanged. */
:is(#t-mchart,#t-quant-labs,#t-quant-analysis){
 --br-bg:#090b0d;--br-panel:#161a1e;--br-deep:#101418;--br-line:#303940;
 --br-text:#e4e8ed;--br-muted:#aab7c2;--br-amber:#ffb000;--br-cyan:#00c8ff;
 --br-green:#00d084;--br-red:#ff4057;--br-violet:#a78bfa;
 color:var(--br-text);font-variant-numeric:tabular-nums;
 min-inline-size:0;max-inline-size:100%;box-sizing:border-box;
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis)>h2{
 font-size:1.08rem;line-height:1.25;margin:0;padding:.63rem .75rem;
 background:var(--br-panel);border-block:1px solid var(--br-line);
 letter-spacing:.035em;
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis)>p,
:is(#t-quant-labs,#t-quant-analysis) :is(#dockProjectStatus,#dockRevisionStatus,#dockStatus,#dockDataStatus,#labStatus){
 font-size:.76rem;line-height:1.45;color:var(--br-muted);
 margin:0;padding:.42rem .72rem;background:var(--br-deep);overflow-wrap:anywhere;
}
:is(#t-quant-labs,#t-quant-analysis) :is(#dockProjectStatus,#dockRevisionStatus,#dockStatus,#dockDataStatus,#labStatus):empty{
 padding-block:0;
}
#t-mchart #quantChartPlot,
#t-quant-labs #labDock,
#t-quant-analysis :is(.research-card,#labXray){
 background:var(--br-bg);border:1px solid var(--br-line);border-radius:0;
 box-shadow:none;min-inline-size:0;
}
#t-mchart #quantChartPlot:empty{border:0}
#t-quant-labs #labDock{padding:0;margin:0}
#labDock>#dockHeading{
 margin:0;padding:.64rem .7rem .18rem;color:var(--br-amber);font-size:.91rem;
 letter-spacing:.045em;
}
#labDock>#dockHeading+p{margin:.12rem .7rem .52rem;font-size:.75rem;color:var(--br-muted)}
#labDock>.dock-controls,#labDock>#dockSelection,#t-quant-analysis :is(#labForm,#labCompareForm){
 margin:0;padding:.46rem .68rem;gap:.32rem .42rem;
 border-block-start:1px solid var(--br-line);background:var(--br-deep);
}
#labDock>#dockSelection:empty,#labDock>#dockTabs:empty{
 padding-block:0;
}
#labDock .dock-controls label,#labDock fieldset label,
#t-quant-analysis :is(#labForm,#labCompareForm) label{
 color:var(--br-muted);font-size:.72rem;line-height:1.3;
}
#labDock .dock-controls label :is(input,select),
#t-quant-analysis :is(#labForm,#labCompareForm) label :is(input,select){margin-top:.16rem}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) :is(button,select,input:not([type="checkbox"]):not([type="radio"]),textarea){
 color:var(--br-text);background:#1a242b;border:1px solid #38474f;border-radius:4px;
 font-size:.75rem;line-height:1.28;max-inline-size:100%;min-inline-size:0;
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) :is(button,select){
 min-block-size:34px;padding:.30rem .48rem;
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) button:not(:disabled):hover{
 border-color:var(--br-cyan);color:#fff;background:#20323a;
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) :is(button,select,input,textarea,summary):focus-visible{
 outline:2px solid var(--br-cyan);outline-offset:2px;
}
#labDock #dockTabs:not(:empty){
 background:#151b1f;overflow-x:auto;display:flex;flex-wrap:nowrap;
 align-items:center;scrollbar-width:thin;
}
#labDock #dockTabs>button{flex:0 0 auto;white-space:nowrap}
#labDock #dockTabs .dock-active,
#labDock #dockTabs button[aria-pressed=true],
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-toolbar button[aria-pressed=true]{
 outline:none;background:#332917;color:#ffd482;border-color:#ad7830;
}
#labDock :is(#dockTemplate,#dockOpenProject):not(:disabled),
#t-quant-analysis #labForm button[type=submit]:not(:disabled){
 color:#061713;background:#51dea7;border-color:#51dea7;font-weight:650;
}
#labDock #dockChartControls{margin:0;padding:.45rem .7rem;border-color:var(--br-line)}
#labDock #dockChartControls legend{font-size:.78rem;color:var(--br-cyan)}
#labDock #dockChartControls p{font-size:.75rem;color:var(--br-muted)}
#labDock .dock-shell{
 grid-template-columns:minmax(9rem,.85fr) minmax(0,4fr);gap:0;
 border-block-start:1px solid var(--br-line);
}
#labDock #dockTools{
 gap:.3rem;padding:.52rem .48rem;background:var(--br-deep);
 border-inline-end:1px solid var(--br-line);
}
#labDock #dockTools button{font-size:.70rem;flex-shrink:0;overflow-wrap:anywhere}
#labDock #dockCanvas{gap:1px;background:var(--br-line);align-content:start;min-block-size:12rem}
#labDock #dockCanvas>.dock-panel{
 border:0;border-radius:0;box-shadow:none;background:var(--br-panel);
 padding:0;min-inline-size:0;max-inline-size:100%;overflow:visible;
}
#labDock #dockCanvas>.dock-panel>header{
 margin:0;padding:.42rem;gap:.27rem;border-block-end:1px solid var(--br-line);
 background:#1a2228;
}
#labDock .dock-panel>header strong{color:var(--br-amber);font-size:.78rem}
#labDock .dock-panel>header label{font-size:.68rem;color:var(--br-muted);min-inline-size:0}
#labDock .dock-panel>header :is(button,select){font-size:.69rem}
#labDock .dock-panel .dock-context{
 margin:0;padding:.32rem .5rem;border-block-end:1px solid var(--br-line);
 color:var(--br-muted);font-size:.69rem;overflow-wrap:anywhere;
}
#labDock .dock-panel .dock-body{padding:.48rem;min-inline-size:0}
#labDock .dock-panel .dock-body :is(h4,h5){color:var(--br-amber);margin:.48rem 0 .32rem}
#labDock .dock-panel .dock-body :is(h4,h5):first-child{margin-block-start:0}
#labDock #dockCanvas>.dock-drop,#labDock #dockCanvas>p{
 border:0;border-radius:0;margin:0;padding:.68rem;color:var(--br-muted);background:var(--br-deep);font-size:.75rem;
}
#labDock #dockCanvas>p{grid-column:1/-1}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-toolbar{
 gap:.26rem;background:var(--br-panel);border-block-end:1px solid var(--br-line);
 padding:.34rem .45rem;align-items:center;
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-info{
 background:#121b20;color:#bccbd5;font: .72rem/1.4 ui-monospace,monospace;
 min-block-size:0;padding:.36rem .5rem;border-block-end:1px solid var(--br-line);
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot{background:var(--br-bg)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg>rect:first-child[fill="#131722"]{fill:var(--br-bg)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg>line[stroke="#2a2e39"]{stroke:#24323b}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg [stroke="#089981"]{stroke:var(--br-green)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg [fill="#089981"]{fill:var(--br-green)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg [stroke="#f23645"]{stroke:var(--br-red)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg [fill="#f23645"]{fill:var(--br-red)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg [data-indicator="sma50"]{stroke:var(--br-violet)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-plot svg [data-close-line]{stroke:var(--br-cyan)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) :is(.gb-chart-layers,.gb-chart-indicators){
 margin:0;border:0;border-block-start:1px solid var(--br-line);border-radius:0;
 background:var(--br-panel);padding:.40rem .5rem;
}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) :is(.gb-chart-layers,.gb-chart-indicators)>summary{color:var(--br-cyan)}
:is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-expanded{background:var(--br-bg)}
#t-quant-analysis .research-card{margin-block:.5rem;padding:.52rem}
#t-quant-analysis .research-card>h3{color:var(--br-amber);font-size:.86rem;margin:.12rem 0 .4rem}
#t-quant-analysis #labPanels{gap:1px}
#t-quant-analysis #labPanels details{border:1px solid var(--br-line);border-radius:0;background:var(--br-panel)}
#t-quant-analysis #labPanels summary{color:var(--br-cyan)}
:is(#t-quant-labs,#t-quant-analysis) .evidence-scroll{
 overflow:auto;overscroll-behavior:contain;max-inline-size:100%;
 scrollbar-width:thin;
}
:is(#t-quant-labs,#t-quant-analysis) table{border-collapse:collapse;font-size:.72rem}
:is(#t-quant-labs,#t-quant-analysis) :is(th,td){
 padding:.32rem .46rem;text-align:start;border-bottom:1px solid var(--br-line);
}
:is(#t-quant-labs,#t-quant-analysis) th{color:#b9c8d3;background:#192229}
@media(max-width:700px){
 #labDock .dock-shell{grid-template-columns:minmax(0,1fr)}
 #labDock #dockTools{
  flex-direction:row;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:thin;
  border-inline-end:0;border-block-end:1px solid var(--br-line);
 }
 #labDock #dockCanvas{grid-template-columns:minmax(0,1fr)}
 #labDock #dockTools button{white-space:nowrap}
 :is(#t-mchart,#t-quant-labs,#t-quant-analysis) :is(button,select){min-block-size:44px}
 :is(#t-mchart,#t-quant-labs,#t-quant-analysis) .gb-chart-toolbar{padding-inline:.32rem}
 #labDock .dock-controls label{flex-basis:6.3rem}
}
"""

CHART_TERMINAL_HTML = """
<section id="t-mchart" aria-label="Chart Terminal" hidden>
 <header class="ct-quote">
  <div><h2>Chart Terminal</h2><strong id="ctSymbol"></strong><span id="ctExchange"></span></div>
  <div><strong id="ctPrice">—</strong><span id="ctChange"></span></div>
  <div id="ctRange"></div>
  <div class="ct-actions"><label class="ct-switch">Index <select id="ctIndex" aria-label="Chart index"></select></label><span id="ctExpand"></span></div>
 </header>
 <div class="ct-grid">
  <div class="ct-core">
   <div id="ctFrameSlot"><label id="ctFrames"><span class="ct-frame-label">Timeframe</span><select id="ctTimeframe" aria-label="Chart timeframe" disabled></select></label></div>
   <div class="ct-chart-area">
    <div id="ctDraw" role="group" aria-label="Chart drawing tools">
     <button id="ctCrosshair" type="button" aria-label="Crosshair" title="Crosshair" aria-pressed="true">⌖</button>
     <button id="ctTrendline" type="button" aria-label="Trendline" title="Trendline" aria-pressed="false">╱</button>
     <button id="ctHorizontal" type="button" aria-label="Horizontal level" title="Horizontal level" aria-pressed="false">⊣</button>
    </div>
    <div id="quantChartPlot"></div>
    <div id="ctInspection">
     <div class="ct-inspect-head"><strong id="ctInspectStamp">Market Snapshot</strong><button id="ctInspectClear" type="button" hidden>Clear pin</button></div>
     <div id="ctInspectFacts" class="ct-inspect-facts"></div>
     <details id="ctInspectStudies"><summary>Indicators at this candle</summary><div id="ctInspectStudyFacts" class="ct-inspect-facts"></div></details>
    </div>
   </div>
   <p id="quantChartStatus" role="status"></p>
  </div>
  <aside class="ct-companion" id="ctCompanion" aria-label="Chart AI and Strategy">
   <div class="ct-companion-switch" role="group" aria-label="Chart companion views">
    <button type="button" id="ctAiTab" aria-controls="ctAiPanel" aria-pressed="true">GB AI</button>
    <button type="button" id="ctStrategyTab" aria-controls="ctStrategyPanel" aria-pressed="false">Strategy</button>
   </div>
   <div id="ctAiPanel" class="ct-companion-body">
    <p id="ctAiContext"></p>
    <div class="ct-companion-actions">
     <button id="ctAskAi" type="button">Open GB AI chat</button>
     <button id="ctResearchLink" type="button">Open instrument analysis</button>
    </div>
    <div id="ctMinuteResearch"></div>
    <details class="ct-intel" id="ctIntel">
     <summary>Chart data and indicators</summary>
     <div class="ct-view-tools" role="group" aria-label="Chart evidence views">
      <button type="button" data-ct-view="snapshot" aria-pressed="true">Market snapshot</button>
      <button type="button" data-ct-view="studies" aria-pressed="false">Indicators</button>
      <button type="button" data-ct-view="source" aria-pressed="false">Source</button>
     </div>
     <div id="ctEvidence"></div>
    </details>
   </div>
   <div id="ctStrategyPanel" class="ct-companion-body" hidden>
    <p id="ctStrategyContext"></p>
    <div id="ctStrategyRows" aria-live="polite"></div>
    <div class="ct-companion-actions">
     <button type="button" id="ctOpenStudio">Open Strategy Studio</button>
     <button type="button" id="ctOpenVault">Open Strategy Vault</button>
    </div>
   </div>
  </aside>
 </div>
</section>
"""

STYLE += """
#t-mchart{--ct-grid:#293238;--ct-panel:#0d1215;--ct-title:#ffb000}
#t-mchart :is(.ct-quote,.ct-grid,.ct-core,.ct-evidence,.ct-intel){min-width:0}
#t-mchart .ct-quote{display:flex;min-height:58px;gap:10px 17px;align-items:center;flex-wrap:wrap;
 padding:7px 10px;background:#101619;border:1px solid var(--ct-grid)}
#t-mchart .ct-quote h2{margin:0 0 3px;color:var(--ct-title);font-size:.7rem;font-weight:650;letter-spacing:.075em;text-transform:uppercase}
#t-mchart .ct-quote strong{font:700 1.13rem/1.1 system-ui,sans-serif;color:#f2f5f6}
#t-mchart #ctPrice{color:#00d084;margin-inline-end:7px}
#t-mchart #ctExchange{margin-inline-start:6px;font-size:.66rem;color:#b9c6ce}
#t-mchart #ctRange,#t-mchart #ctChange{font: .71rem/1.5 ui-monospace,monospace;color:#b9c6ce}
#t-mchart #ctChange[data-direction=up]{color:#00d084}#t-mchart #ctChange[data-direction=down]{color:#ff4057}
#t-mchart .ct-actions{margin-inline-start:auto;display:flex;align-items:center;gap:5px}
#t-mchart .ct-switch{display:flex;align-items:center;gap:5px;font-size:.7rem}
#t-mchart .ct-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(205px,24%);gap:1px;background:var(--ct-grid)}
#t-mchart .ct-core,#t-mchart .ct-intel,#t-mchart .ct-evidence{background:var(--ct-panel)}
#t-mchart .ct-evidence .ct-view-tools{display:flex;gap:4px;align-items:center;overflow-x:auto;padding:4px;background:#11181c;border-bottom:1px solid var(--ct-grid);scrollbar-width:thin}
#t-mchart .ct-evidence .ct-view-tools button{flex:0 0 auto;white-space:nowrap;min-height:28px}
#t-mchart #ctDraw button[aria-pressed=true]{
 background:#152b25;border-color:#007f61;color:#57efae}
#t-mchart .ct-evidence .ct-view-tools button[aria-pressed=true]{background:#272219;border-color:#755316;color:var(--ct-title)}
#t-mchart .ct-chart-area{display:grid;grid-template-columns:39px minmax(0,1fr);border-bottom:1px solid var(--ct-grid)}
#t-mchart #ctDraw{display:flex;flex-direction:column;align-items:stretch;gap:3px;padding:4px 3px;border-inline-end:1px solid var(--ct-grid)}
#t-mchart #ctDraw button{font-size:1rem;padding:2px;min-height:30px}
#t-mchart #quantChartPlot{border:0;min-width:0;margin:0}
#t-mchart #quantChartPlot:empty{min-height:230px}
#t-mchart .ct-exit{display:none}
#t-mchart .gb-chart-expanded .ct-exit{display:inline-block}
#t-mchart .gb-chart-toolbar{flex-wrap:nowrap;overflow:auto;scrollbar-width:thin;padding:3px 4px}
#t-mchart .gb-chart-toolbar :is(button,select,output){flex:0 0 auto;white-space:nowrap;min-height:28px;width:auto}
#t-mchart .gb-chart-toolbar select{width:fit-content;max-width:10rem}
#t-mchart #ctFrameSlot:empty{display:none}
#t-mchart #ctFrames{display:flex;gap:4px;align-items:center;flex:0 0 auto;color:#a8b7c3;font-size:.7rem;white-space:nowrap}
#t-mchart #ctTimeframe{min-width:4.15rem;background:#10231f;border-color:#2b6357;color:#64efb7;font-weight:700}
#t-mchart .gb-chart-indicators>summary{font-size:.74rem;font-weight:650;min-height:26px;padding:2px 0}
#t-mchart .gb-chart-indicators:not([open]){padding-block:3px}
#t-mchart .gb-chart-indicators[open]{max-height:250px;overflow:auto}
#t-mchart .gb-indicator-panes section{position:relative;margin:0;background:#090b0d}
#t-mchart .gb-indicator-panes section svg{width:100%}
#t-mchart .gb-indicator-panes svg text{font-size:12px}
#t-mchart .gb-indicator-panes section h4{margin:0;padding:1px 8px;color:#d3dce5;font: .66rem/1.35 ui-monospace,monospace}
#t-mchart .gb-indicator-panes rect[fill="#131722"]{fill:#090b0d}
#t-mchart #quantChartStatus{font-size:.72rem;color:#b9c6ce;margin:0;padding:6px 9px}
#t-mchart .ct-intel{align-self:stretch;border:0;margin:0;padding:0 8px 8px}
#t-mchart .ct-intel>summary{cursor:pointer;color:var(--ct-title);font-size:.8rem;font-weight:700;padding:9px 0;border-bottom:1px solid var(--ct-grid)}
#t-mchart .ct-intel h3{margin:10px 0 3px;font-size:.74rem;color:var(--ct-title)}
#t-mchart .ct-facts{margin:0;font-size:.74rem}
#t-mchart .ct-facts>div{display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-bottom:1px solid var(--ct-grid)}
#t-mchart .ct-facts :is(dt,dd){margin:0;min-width:0;overflow-wrap:anywhere}
#t-mchart .ct-facts dd{text-align:right;color:#eef4f8}
#t-mchart .ct-intel button{margin-top:9px}
#t-mchart .ct-evidence{border:1px solid var(--ct-grid);margin-top:4px}
#t-mchart #ctEvidence{padding:5px 10px;font-size:.72rem;color:#c2d0d7}
#t-mchart .ct-evidence .ct-facts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 12px}
@media(max-width:1050px){#t-mchart .ct-grid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:700px){
 #t-mchart .ct-quote{padding:5px 7px;gap:5px 8px}
 #t-mchart .ct-quote strong{font-size:.95rem}
 #t-mchart .ct-switch{font-size:0}
 #t-mchart .ct-switch select{max-width:6.1rem}
 #t-mchart #ctRange{display:none}
 #t-mchart .ct-grid{display:block}
 #t-mchart .ct-chart-area{grid-template-columns:minmax(0,1fr)}
 #t-mchart #ctDraw{grid-row:2;flex-direction:row;padding:3px;border-inline-end:0;border-block-start:1px solid var(--ct-grid)}
 #t-mchart #ctDraw button{min-width:44px}
 #t-mchart .ct-frame-label{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 #t-mchart .gb-chart-toolbar :is(button,select){min-height:40px}
 #t-mchart .gb-chart-expanded{inset:0!important;padding:3px}
 #t-mchart .ct-intel{margin-top:2px}
 #t-mchart .ct-evidence .ct-facts{grid-template-columns:repeat(2,minmax(0,1fr))}
}
"""

STYLE += """
#t-mchart .ct-grid{grid-template-columns:minmax(0,1fr) minmax(220px,23%)}
#t-mchart .ct-companion{min-width:0;background:#0c1114;align-self:start}
#t-mchart .ct-companion [hidden]{display:none!important}
#t-mchart .ct-companion-switch{display:flex;gap:2px;padding:3px;border-bottom:1px solid var(--ct-grid)}
#t-mchart .ct-companion-switch button{flex:1 1 0;background:#10171b}
#t-mchart .ct-companion-switch button[aria-pressed=true]{background:#122b24;color:#5df2b1;border-color:#28624e}
#t-mchart .ct-companion-body{padding:7px 8px;font-size:.75rem;color:#c4cdd4;overflow-wrap:anywhere}
#t-mchart :is(#ctAiContext,#ctStrategyContext){margin:0 0 5px;color:#f0f5f7;font-size:.75rem}
#t-mchart .ct-companion-actions,#t-mchart .ct-view-tools{display:flex;flex-wrap:wrap;gap:4px;margin-block:6px}
#t-mchart .ct-companion-actions button,#t-mchart .ct-view-tools button{min-height:31px}
#t-mchart .ct-view-tools button[aria-pressed=true]{color:#ffd482;border-color:#9e6e26;background:#322617}
#t-mchart .ct-strategy-row{padding:6px 0;border-top:1px solid var(--ct-grid)}
#t-mchart .ct-strategy-row strong{display:block;margin-bottom:4px}
#t-mchart #ctMinuteResearch .gb-chart-layers{margin-block:4px;padding:5px 0;background:transparent;border:0;font-size:.72rem}
#t-mchart #ctMinuteResearch>.gb-chart-layers[hidden]{display:none!important}
#t-mchart .ct-intel{padding:0;border-top:1px solid var(--ct-grid);font-size:.71rem}
#t-mchart .ct-intel>summary{padding:6px 0;font-size:.72rem}
#t-mchart .ct-intel button{margin-top:0}
#t-mchart .ct-intel .ct-facts dt{max-width:62%}
@media(max-width:1050px){
 #t-mchart .ct-grid{grid-template-columns:minmax(0,1fr)}
 #t-mchart .ct-companion{margin-top:2px}
}
@media(max-width:700px){
 #t-mchart .ct-companion-switch button,#t-mchart .ct-companion-actions button{min-height:40px}
}
"""

STYLE += """
body.quant-signed-in.quant-chart-focus{background-image:none;background:#090b0d}
body.quant-signed-in.quant-chart-focus main{
 margin-inline:0;max-width:none;width:auto;padding:5px 8px max(20px,env(safe-area-inset-bottom));
}
body.quant-chart-focus #side,body.quant-chart-focus #bnav,
body.quant-chart-focus header.top :is(.brand,.tagl,#dinfo,#tick),
body.quant-chart-focus #quantCopilot #gbLauncher{display:none!important}
body.quant-chart-focus header.top:has(#gbQuickBar:not([hidden])){
 min-height:46px;padding:3px 8px;gap:4px;flex-wrap:nowrap;
 background:#0b1115;border-bottom:1px solid #283339;
}
body.quant-chart-focus header.top #menubtn:not([hidden]){
 display:inline-flex!important;order:1;flex:none;width:38px;min-width:38px;height:36px;min-height:36px;
 align-items:center;justify-content:center;margin:0;
}
body.quant-chart-focus header.top #gbQuickBar:not([hidden]){
 order:2;flex:1 1 28rem;width:auto;min-width:0;border:0;border-radius:0;background:none;margin:0;padding:0;
}
body.quant-chart-focus header.top #gbQuickTabs{min-width:0;scrollbar-width:none}
body.quant-chart-focus header.top #gbQuickTabs button{
 border-radius:4px;white-space:nowrap;min-height:34px;margin:0;box-shadow:none;
}
body.quant-chart-focus header.top .gsearch:not([hidden]){order:3;flex:0 1 14rem;min-width:92px}
body.quant-chart-focus header.top .gsearch #gs{height:36px}
body.quant-chart-focus header.top #quantSignOut{order:4;min-height:36px;flex:none;margin:0}
body.quant-chart-focus #gbQuickContext{display:none}
body.quant-chart-focus #quantCopilot #gbPanel{bottom:max(12px,env(safe-area-inset-bottom));max-height:85dvh}
body.quant-chart-focus #t-mchart .ct-quote{min-height:43px;padding:4px 7px}
body.quant-chart-focus #t-mchart .ct-quote h2{margin:0 0 2px}
@media(max-width:730px){
 body.quant-chart-focus header.top:has(#gbQuickBar:not([hidden])){flex-wrap:wrap;padding-inline:5px}
 body.quant-chart-focus header.top #gbQuickBar:not([hidden]){flex:0 0 100%;order:5}
 body.quant-chart-focus header.top .gsearch:not([hidden]){flex:1 1 120px}
 body.quant-chart-focus #quantCopilot #gbPopupAlert{bottom:max(52px,env(safe-area-inset-bottom))}
 body.quant-chart-focus #t-mchart .ct-quote{gap:4px}
}
"""


# Chart-specific reading surface. This final style must also win against the
# generic small-screen navigation, which intentionally uses three rows elsewhere.
STYLE += """
body.quant-chart-focus #t-mchart .ct-grid{background:#10161a;gap:0}
body.quant-chart-focus #t-mchart .ct-companion{align-self:stretch;border-inline-start:1px solid #293238}
#t-mchart #ctInspection{min-width:0;padding:3px 8px;background:#11181c;border-block:1px solid #293238;font-size:.75rem;color:#c3cfd5}
#t-mchart #ctMoreTools{display:none}
#t-mchart #ctExtraTools{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
#t-mchart .ct-inspect-head{display:flex;align-items:center;gap:6px;justify-content:space-between;min-height:24px}
#t-mchart #ctInspectStamp{min-width:0;overflow-wrap:anywhere;color:#e6edf0}
#t-mchart #ctInspectClear{padding:3px 5px;margin:0;white-space:nowrap}
#t-mchart #ctInspectClear[hidden]{display:none!important}
#t-mchart #ctInspectStudies>summary{cursor:pointer;width:fit-content;padding:3px 0;color:#a6ccd5;min-height:29px}
#t-mchart .ct-inspect-facts{margin:0}
#t-mchart .ct-inspect-facts .ct-facts{display:flex;flex-wrap:wrap;gap:0 12px}
#t-mchart .ct-inspect-facts .ct-facts>div{border:0;padding:2px 0;gap:4px}
#t-mchart .ct-inspect-facts .ct-facts dd{font-variant-numeric:tabular-nums}
body.quant-signed-in.quant-chart-focus:has(#quantChartPlot.gb-chart-expanded) header.top{display:none!important}
@media(max-width:730px){
 body.quant-signed-in.quant-chart-focus header.top:has(#gbQuickBar:not([hidden])){
  display:grid!important;grid-template-columns:44px minmax(0,1fr) auto;gap:2px 4px;align-items:center;
  padding:3px 5px;min-height:0;
 }
 body.quant-signed-in.quant-chart-focus header.top #menubtn:not([hidden]){
  grid-column:1;grid-row:1;width:44px;min-width:44px;min-height:44px;
 }
 body.quant-signed-in.quant-chart-focus header.top .gsearch:not([hidden]){
  grid-column:2;grid-row:1;width:auto;min-width:0;margin:0;
 }
 body.quant-signed-in.quant-chart-focus header.top .gsearch #gs{height:44px}
 body.quant-signed-in.quant-chart-focus header.top #quantSignOut:not([hidden]){
  grid-column:3;grid-row:1;margin:0;min-height:44px;padding-inline:6px;
 }
 body.quant-signed-in.quant-chart-focus header.top #gbQuickBar:not([hidden]){
  grid-column:1/-1;grid-row:2;min-width:0;width:auto;
 }
 body.quant-signed-in.quant-chart-focus:has(#quantChartPlot.gb-chart-expanded) header.top:has(#gbQuickBar:not([hidden])){display:none!important}
 body.quant-chart-focus #t-mchart .gb-chart-toolbar{flex-wrap:wrap;overflow:visible;gap:2px;padding:2px}
 body.quant-chart-focus #t-mchart .gb-chart-toolbar :is(button,select){min-height:40px}
 #t-mchart #ctMoreTools{display:inline-block}
 #t-mchart #ctExtraTools{display:none;flex-basis:100%}
 #t-mchart #ctExtraTools[data-open=true]{display:flex;border-top:1px solid #293238;padding-block-start:3px}
 #t-mchart .gb-chart-info{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);padding:0;min-height:0}
 #t-mchart #ctInspectStudyFacts{max-block-size:5rem;overflow:auto;overscroll-behavior:contain}
 body.quant-chart-focus #t-mchart .ct-companion{border:0}
 #t-mchart #ctInspection{padding-inline:5px}
 #t-mchart #ctInspectClear,#t-mchart #ctInspectStudies>summary{min-height:36px}
}
"""

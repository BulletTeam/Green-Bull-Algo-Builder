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

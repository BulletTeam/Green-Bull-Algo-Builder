"""Authenticated desk instrument navigation and non-executable order tickets."""
from pathlib import Path

from .desk_chart_view import RESEARCH_CLOSE_CHART_JS
from .desk.multicase_coordination_view import JS as MULTICASE_COORDINATION_JS
from .desk.advanced_chart_research import HTML as ADVANCED_RESEARCH_HTML, JS as ADVANCED_RESEARCH_JS, CSS as ADVANCED_RESEARCH_CSS

INSTRUMENT_HTML = """
<section id="instrumentHome" hidden><div class="research-top"><button id="instrumentBack" type="button">← Workspace</button>
<div class="research-header"><h2 id="instrumentTitle"></h2><p id="instrumentIdentity"></p><strong id="researchPrice">—</strong><p id="researchDate">Stored history only · not live</p></div><div class="trade-actions research-trade"><button id="instrumentSell" class="sell-ticket" type="button">Sell</button><button id="instrumentBuy" class="buy-ticket" type="button">Buy</button></div></div>
<div class="instrument-mini"><div class="research-row"><strong>Price history</strong><button id="instrumentExpand" type="button">↗ Advanced chart</button></div><p>Instrument-to-feed mapping not verified. Live chart unavailable.</p><div id="researchMini"></div><div id="researchCrosshair" role="status"></div><div class="research-row"><button type="button" class="research-range" data-bars="20">20 obs.</button><button type="button" class="research-range" data-bars="60">60 obs.</button><button type="button" class="research-range" data-bars="120">All</button></div></div>
<div class="research-nav"><button id="researchLabOpen" type="button">Research Workspace</button><a href="#researchAI">AI Research</a><a href="#researchTechnical">Technical</a><a href="#researchFundamentals">Fundamentals</a><a href="#researchDerivatives">Derivatives</a><a href="#researchRisk">Risk</a><a href="#researchPosition">Position</a><a href="#researchNews">News</a></div>
<article id="researchAI" class="research-card ai-research"><div class="research-row"><h3>GB AI v5 · Research Lab</h3><span class="research-state">Not connected</span></div><button id="gbResearchOpen" type="button">Ask GB AI</button><button id="gbBacktestOpen" type="button">AI Analysis Backtest Lab</button><p>Dedicated AI research workspace · Hey GB</p><p>Deep analysis, entry/exit scenarios, multi-timeframe evidence and risk reasoning require a connected AI analysis service and verified data. No AI recommendation is generated here.</p><p id="researchAIStatus" role="status"></p><div class="research-row"><button type="button" id="researchAISwing">Swing</button>
<button type="button" id="researchAILong">Long-term</button></div><div id="researchAIEvidence" role="region" aria-label="Instrument AI analysis evidence"></div></article>
<article id="researchTechnical" class="research-card"><div class="research-row"><h3>Technical research</h3><button id="researchRefresh" type="button">Refresh</button></div><p id="researchStatus" role="status"></p><div id="researchMetrics" class="research-grid"></div><p>Returns and averages use available stored observations, not verified consecutive trading sessions. RSI is based on this bounded sample.</p></article>
<article class="research-card" id="researchPatterns"><h3>Historical DNA &amp; instrument relationships</h3><button id="researchDNA" type="button">Analyze historical patterns</button><div id="researchDNAResult" class="research-metric" role="status"></div><form id="researchCompareForm"><label>Peer exchange<select id="researchPeerExchange"><option>NSE</option><option>BSE</option></select></label><label>Peer symbol<input id="researchPeer" maxlength="40" required></label><button>Compare instrument</button></form><div id="researchPeerResult" role="status"></div></article><div class="research-bottom"><article class="research-card"><h3>Instrument details &amp; provenance</h3><div id="researchDetails"></div></article>
<article id="researchFundamentals" class="research-card"><h3>Fundamentals</h3><p>Valuation, ROE, ROCE, debt, ownership and peer comparison: source not connected.</p></article><article id="researchFinancials" class="research-card"><h3>Financials</h3><p>Revenue, earnings, cash flow and balance sheet: source not connected.</p></article>
<article id="researchDerivatives" class="research-card"><h3>Derivatives</h3><p>Option chain, Greeks, OI, IV and futures: verified data unavailable. No contract mapping inferred.</p></article><article id="researchDepth" class="research-card"><h3>Market depth</h3><p>Verified bid/ask and order book unavailable.</p></article><article id="researchNews" class="research-card"><h3>News &amp; events</h3><p>Filings, announcements and news: source not connected.</p></article></div>
<article id="researchRisk" class="research-card"><h3>Risk &amp; volatility</h3><div id="researchRiskMetrics" class="research-grid"></div><p>Historical sample only. Volatility per observed return, not annualized; drawdown is from stored closes, not portfolio P&amp;L. Corporate actions and missing sessions are unverified.</p></article>
<article id="researchPosition" class="research-card"><h3>Manual holdings</h3><div id="instrumentHolding"></div><p>Broker-confirmed positions and P&amp;L not available yet.</p></article>
</section>
<section id="instrumentAdvanced" hidden><button id="advancedBack" type="button">← Instrument</button><h2 id="advancedTitle"></h2>
<p id="advancedDiagnosticNote">Read-only chart diagnostic. Enter an exact broker instrument token independently; no verified link to the selected instrument yet. Do not use this chart to infer order identity.</p>
<section id="storedAdvancedPanel" class="research-card" hidden><h3>Stored historical chart</h3><p>PostgreSQL daily observations · SMA 20 / 50 from research engine · no verified live mapping</p><p id="storedChartStatus" role="status"></p><div id="storedChart"></div><div class="research-row"><button id="storedHorizontal" type="button" disabled>Horizontal line</button><button id="storedTrend" type="button" disabled>Trendline</button><button id="storedVertical" type="button" disabled>Vertical line</button><button id="storedRange" type="button" disabled>Price/date range</button><button id="storedRectangle" type="button" disabled>Rectangle zone</button><button id="storedFib" type="button" disabled>Fibonacci</button><button id="storedChannel" type="button" disabled>Parallel channel</button><button id="storedClear" type="button" disabled>Clear drawings</button><button id="storedSave" type="button" disabled>Save drawings</button><button id="storedGPU" type="button" aria-pressed="false">WebGL candles</button></div><p id="storedDrawingStatus" role="status"></p></section>
<div id="advancedChartMount"></div>
<div id="deskAdvancedResearchCard" hidden>""" + ADVANCED_RESEARCH_HTML + """</div>
<div id="advancedRunPanel" hidden><p id="advancedRunStatus" role="status"></p><button id="advancedRunRefresh" type="button">Refresh checkpoint</button><div id="advancedRunChart"></div><div id="advancedRunMarkers"></div><div id="runStreamPanel"><h3>Groww market observations</h3><p>One-minute observed candles, internal one-second OHLC. Not a complete tick tape, not execution prices or fills.</p><button id="runStreamStart" type="button">Start market observations</button><button id="runStreamStop" type="button" disabled>Stop observations</button><p id="runStreamStatus" role="status"></p><div id="runStreamChart"></div></div></div>
<div id="advancedTradeActions" class="trade-actions"><button id="advancedSell" class="sell-ticket" type="button">Sell</button><button id="advancedBuy" class="buy-ticket" type="button">Buy</button></div></section>
<dialog id="orderTicket" aria-labelledby="ticketTitle"><button id="ticketBack" type="button">Close order popup</button><h2 id="ticketTitle"></h2><p id="ticketIdentity"></p>
<p>Cash limit-order illustration only. Not a paper fill, live order, or verified instrument. No order is sent to a broker.</p>
<form id="ticketForm"><label>Symbol<input id="ticketSymbol" maxlength="32" required></label>
<label>Exchange<select id="ticketExchange" required><option value="">Choose exchange</option><option>NSE</option><option>BSE</option></select></label>
<label>Instrument type<select id="ticketKind"><option value="cash">Cash</option><option value="index">Index</option><option value="option">Option</option><option value="future">Future</option><option value="premium">Option premium</option></select></label>
<label>Side<select id="ticketSide" required><option value="">Choose side</option><option value="buy">Buy</option><option value="sell">Sell</option></select></label>
<label>Execution broker account<select id="ticketAccount" required></select></label>
<label>Mode<input value="Preview only" readonly></label><label>Order type<input value="Cash limit" readonly></label>
<label>Quantity<input id="ticketQuantity" type="number" min="1" max="999999999" step="1" required></label>
<label>Limit price (INR)<input id="ticketPrice" inputmode="decimal" required pattern="[0-9]{1,14}(\\.[0-9]{1,6})?"></label>
<label>Stop-loss price<input id="ticketStopLoss" inputmode="decimal" maxlength="21" pattern="[0-9]{1,14}(\\.[0-9]{1,6})?"></label>
<label>Target 1 price<input id="ticketTarget1" inputmode="decimal" maxlength="21" pattern="[0-9]{1,14}(\\.[0-9]{1,6})?"></label>
<label>Target 2 price<input id="ticketTarget2" inputmode="decimal" maxlength="21" pattern="[0-9]{1,14}(\\.[0-9]{1,6})?"></label>
<label>Trailing stop distance<input id="ticketTrail" inputmode="decimal" maxlength="21" pattern="[0-9]{1,14}(\\.[0-9]{1,6})?"></label>
<label>Break-even trigger price<input id="ticketBreakEven" inputmode="decimal" maxlength="21" pattern="[0-9]{1,14}(\\.[0-9]{1,6})?"></label>
<button id="ticketPreview" type="submit">Review preview</button></form>
<div id="ticketResult" role="status"></div></dialog>
"""
INSTRUMENT_CSS = """
.research-header h2{margin:4px 0}.research-header p{margin:6px 0;color:#a8b2c6}.research-header strong{font-size:30px;color:#e7f4ea}.research-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.research-nav{display:flex;gap:8px;overflow-x:auto;padding:12px 0}.research-nav a{white-space:nowrap;color:#adebc7;text-decoration:none;background:#20342c;border-radius:7px;padding:7px 10px;font-size:13px}.research-card{background:#171e29;border:1px solid #343e50;border-radius:10px;padding:12px;margin:12px 0}.research-card h3{margin:0 0 8px;font-size:17px}.research-card p{color:#b6c1d2;font-size:13px;line-height:1.5}.ai-research{border-color:#326f60;background:#142b29}.research-state{font-size:12px;color:#c2d2cd}.research-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.research-metric{background:#111721;border-radius:8px;padding:9px;overflow-wrap:anywhere}.research-metric span{font-size:11px;color:#a8b2c6;display:block}.research-metric strong{font-size:16px}#researchMini svg{display:block;width:100%;height:auto;touch-action:pan-y}#researchCrosshair{min-height:32px;font-size:12px;color:#b6c1d2}.research-range{font-size:12px;padding:6px 10px}#instrumentHome .trade-actions{position:sticky;bottom:0;background:#111721;padding:6px 0;border-top:1px solid #394052}

.instrument-mini{border:1px solid #394052;border-radius:8px;padding:12px;background:#131722;color:#d1d4dc}
.trade-actions{display:flex;gap:8px}.trade-actions button{flex:1;margin-right:0;color:#fff;font-weight:600}
.sell-ticket{background:#bd3446}.buy-ticket{background:#087e69}.instrument-link{background:transparent;color:#a5e6b5;border:0;text-decoration:underline;padding:4px;margin:0;text-align:left}
/* Keep the shared payoff tables/canvases inside their mobile chart column.
   Each analysis region is an independent flow root, so long text or chart
   sizing cannot cover neighboring reconciliation and stream controls. */
#instrumentAdvanced,#advancedRunPanel,#advancedRunChart,#advancedRunMarkers,#runStreamPanel,#runStreamChart{min-width:0;max-width:100%;overflow-wrap:anywhere}
#advancedRunChart,#advancedRunMarkers,#runStreamPanel{display:flow-root;overflow-x:auto}
#advancedRunChart canvas,#runStreamChart canvas{display:block;max-width:100%}
#advancedRunChart table{max-width:100%;overflow-wrap:normal}
#advancedRunChart input[type=range]{min-width:0;max-width:100%}
#workspace.instrument-open>:not(#principal):not(#logout):not(#logoutAll){display:none!important}#workspace.instrument-open~#admin{display:none!important}#ticketResult{overflow-wrap:anywhere}
#orderTicket{box-sizing:border-box;width:min(32rem,calc(100% - 24px));max-height:calc(100vh - 24px);overflow:auto;color:#eaf1f7;border:1px solid #394052;border-radius:12px;padding:16px}
#orderTicket::backdrop{background:#000a}
@media(max-width:600px){#orderTicket{width:100%;max-width:100%;margin:auto auto 0;border-radius:18px 18px 0 0;max-height:calc(100dvh - 12px);padding-bottom:max(16px,env(safe-area-inset-bottom))}}#ticketForm{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(125px,1fr))}
#ticketForm label{min-width:0}#ticketForm input,#ticketForm select{width:100%;min-width:0;box-sizing:border-box}#instrumentHome,#instrumentAdvanced,#orderTicket{background:#111721;border-color:#394052}
"""
INSTRUMENT_CSS += """
#researchPatterns{position:relative;z-index:0;isolation:isolate;min-width:0;max-width:100%;overflow-wrap:anywhere}
#researchPatterns .evidence-scroll{max-width:100%;max-height:18rem;overflow:auto}
#researchPatterns form{display:flex;flex-wrap:wrap;align-items:end;gap:8px}
#researchPatterns form label{min-width:0;flex:1 1 8rem}#researchPatterns form input,#researchPatterns form select{width:100%;box-sizing:border-box}
.research-top{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.research-top .research-header{min-width:0;flex:1}.research-top .research-header p{overflow-wrap:anywhere}.research-bottom{min-width:0}.research-top .research-trade{position:static!important;border:0!important;padding:0!important;min-width:160px}.research-bottom .research-card{min-width:0;overflow-wrap:anywhere}
@media (min-width:1100px){
 main:has(>#instrumentHome:not([hidden])){max-width:none;padding:8px 16px}
 main:has(>#instrumentHome:not([hidden]))>h1,main:has(>#instrumentHome:not([hidden]))>p:not(#message){display:none}
 #workspace.instrument-open{display:flex;align-items:center;gap:8px;padding:4px 10px;margin:0 0 6px}
 #workspace.instrument-open>#principal{font-size:13px;margin:0 auto 0 0}
 #workspace.instrument-open>button{font-size:12px;padding:5px 8px;margin:0}
 #instrumentHome:not([hidden]){display:grid;grid-template-columns:minmax(0,1.8fr) minmax(0,1fr) minmax(0,1.15fr);grid-template-areas:"head head head" "nav nav nav" "chart ai technical" "chart risk position" "patterns patterns patterns" "bottom bottom bottom";gap:8px;padding:10px;margin:0;align-items:stretch}
 #instrumentHome>.research-top{grid-area:head}#instrumentHome>.research-nav{grid-area:nav;padding:0}
 #instrumentHome>.instrument-mini{grid-area:chart;min-width:0}#researchAI{grid-area:ai}#researchTechnical{grid-area:technical}#researchRisk{grid-area:risk}#researchPosition{grid-area:position}
 #instrumentHome>#researchPatterns{grid-area:patterns}
 #instrumentHome>.research-bottom{grid-area:bottom;display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px}
 #instrumentHome .research-card{margin:0;padding:9px;min-width:0}#instrumentHome .research-card h3{font-size:14px;margin:0 0 5px}#instrumentHome .research-card p{font-size:11px;line-height:1.35;margin:5px 0}
 #instrumentHome .research-grid{gap:4px}#instrumentHome .research-metric{padding:5px}#instrumentHome .research-metric strong{font-size:13px}#instrumentHome .research-metric span{font-size:10px}
 #instrumentHome .research-header{display:flex;align-items:center;gap:12px;flex-wrap:wrap}#instrumentHome .research-header h2{font-size:19px}#instrumentHome .research-header strong{font-size:23px}
 #instrumentHome .research-header p{font-size:11px;margin:0}#instrumentHome .research-row button{font-size:11px;padding:5px 8px;margin:0}
 #instrumentHome #researchMini svg{max-height:290px}
}
@media (max-width:1099px){
 #instrumentHome .research-top{display:block}
 #instrumentHome .research-trade{position:fixed!important;bottom:0;left:0;right:0;z-index:100;padding:8px 16px calc(8px + env(safe-area-inset-bottom))!important;border-top:1px solid #394052!important}
 #instrumentHome:not([hidden]){padding-bottom:86px}
}
"""
INSTRUMENT_CSS += """
.basket-review{color:#edf4f3;background:linear-gradient(130deg,#172d2c,#111d26 68%);border:1px solid #34504f;border-radius:14px;padding:clamp(12px,3vw,22px);margin:12px 0;min-width:0}
.basket-review header{display:flex;justify-content:space-between;align-items:baseline;gap:6px 18px;flex-wrap:wrap}
.basket-review h4{font-size:17px;margin:0}.basket-review time,.basket-review small,.basket-review dt{color:#bacacb;font-size:12px}
.basket-totals{display:grid;grid-template-columns:1.2fr 1fr 1fr;gap:8px;margin:16px 0;padding:0}
.basket-totals div{min-width:0}.basket-totals dd{font-size:clamp(16px,3vw,24px);margin:4px 0 0;line-height:1.2;font-weight:650}
.basket-review [data-sign=up]{color:#89edbd}.basket-review [data-sign=down]{color:#ffa79c}
.basket-review dd,.basket-review b,.basket-review small{font-variant-numeric:tabular-nums}
.basket-legs{list-style:none;padding:0;margin:10px 0}.basket-legs li{padding:9px 0;border-top:1px solid #34494d}
.basket-legs header{align-items:center}.basket-legs strong{overflow-wrap:anywhere}
.exit-evidence{min-width:0;border-top:1px solid #34494d;padding:10px 0;overflow-wrap:anywhere}
.exit-evidence summary{cursor:pointer;font-weight:600}
.exit-evidence ol{list-style:none;padding:0;margin:8px 0}
.exit-evidence li{padding:9px;border:1px solid #34494d;border-radius:8px;margin:6px 0;min-width:0}
.exit-evidence li header{display:flex;justify-content:space-between;flex-wrap:wrap;gap:4px 12px}
.exit-evidence progress{display:block;width:100%;height:7px;accent-color:#4ebc94;margin:7px 0}
.exit-evidence small{display:block;font-variant-numeric:tabular-nums}.basket-legs small{display:block;margin-top:3px}
.basket-track{position:relative;height:5px;background:#2c4045;border-radius:4px;margin-top:8px}
.basket-track:after{content:"";position:absolute;left:50%;width:1px;height:9px;top:-2px;background:#bfd0ce}
.basket-track i{display:block;position:absolute;height:100%;border-radius:4px;background:currentColor;transform-origin:left}
.basket-track i[data-sign=down]{transform-origin:right}
@media(prefers-reduced-motion:no-preference){.basket-track i{animation:basket-reveal .24s ease-out}@keyframes basket-reveal{from{transform:scaleX(0)}to{transform:scaleX(1)}}}
@media(max-width:420px){.basket-totals{grid-template-columns:1fr 1fr}.basket-totals div:first-child{grid-column:1/-1}.basket-totals div:first-child dd{font-size:28px}}
"""
# Serve the same checked-in renderer as the standalone Builder. Backend-only
# deployments can still use chart and order history without the Builder assets.
_payoff_asset = Path(__file__).resolve().parents[3] / "builder/ui/js/50_sell_lab.js"
_payoff_view = r"""
const inr = n => '₹'+Math.round(n).toLocaleString('en-IN'), pn = inr;
function h(tag,attrs,...children){
 const e=document.createElement(tag);
 for(const [key,value] of Object.entries(attrs||{})) e.setAttribute(key,value);
 e.append(...children.flat(Infinity));return e;
}
function impliedCloseIV(spot,leg,price,rate){
 const years=leg.T_days/365;
 if(!(price>0&&years>1e-6))return null;
 const model=vol=>jP(spot,leg.strike,years,vol,leg.opt,rate);
 let low=.02,high=4;
 if(!(model(low)<price&&price<model(high)))return null;
 for(let i=0;i<48;i++){
  const mid=(low+high)/2;
  if(model(mid)<price)low=mid;else high=mid;
 }
 return 50*(low+high);
}
function tbl(headers,rows){
 const table=h('table',{},h('thead',{},h('tr',{},headers.map(v=>h('th',{},v)))),
     h('tbody',{},rows.map(row=>h('tr',{},row.map(v=>h('td',{},String(v??'–')))))));
 return h('div',{style:'overflow-x:auto'},table);
}
"""
_run_renderer = ("(() => {"+_payoff_view+_payoff_asset.read_text(encoding="utf-8")
                 +"\nreturn {drawPayoff,impliedCloseIV};})()") if _payoff_asset.is_file() else "null"
INSTRUMENT_CSS += ADVANCED_RESEARCH_CSS
INSTRUMENT_JS = "const runPayoffTools="+_run_renderer+";const drawRunPayoff=runPayoffTools?.drawPayoff;\n" + RESEARCH_CLOSE_CHART_JS + ADVANCED_RESEARCH_JS + MULTICASE_COORDINATION_JS + r"""
let instrumentSelection=null,ticketScope=null,ticketRevision=0,instrumentAccounts=[],instrumentHoldings=[],instrumentRouting=null;
const instrumentPages=['instrumentHome','instrumentAdvanced'];
let researchRevision=0,researchData=null,researchRange=60;
let storedRenderer=null,storedLayout=null,storedSaveBusy=false;
function clearStoredHistory(){
 storedRenderer?.dispose();storedRenderer=null;storedLayout=null;storedSaveBusy=false;$('storedChart').replaceChildren();
 $('storedAdvancedPanel').hidden=true;$('storedChartStatus').textContent='';$('storedDrawingStatus').textContent='';
 $('storedGPU').setAttribute('aria-pressed','false');storedDrawingControls();gbPopupChartView(null);
}
function storedDrawingControls(){
 for(const id of ['storedHorizontal','storedTrend','storedVertical','storedRange','storedRectangle','storedFib','storedChannel','storedClear','storedSave'])$(id).disabled=!storedRenderer?.bars.length||!storedLayout||storedSaveBusy;
}
function renderStoredHistory(){
 if($('instrumentAdvanced').hidden||runChartSelection||!instrumentSelection)return;
 $('storedAdvancedPanel').hidden=false;
 const r=researchData;
 if(!r||r.symbol!==instrumentSelection.symbol||r.exchange!==instrumentSelection.exchange||!r.instrument?.id||!r.bars.length){
  $('storedChartStatus').textContent=r?'No stored price history available':'Preparing stored history…';storedDrawingControls();return;
 }
 if(!storedRenderer){
  storedRenderer=new DeskCandleChart($('storedChart'));
  storedRenderer.onStoredViewport=gbPopupChartView;
  storedRenderer.onDrawingStatus=text=>{if(storedRenderer)$('storedDrawingStatus').textContent=text;};
 }
 storedRenderer.updateStored(r);
 if(storedLayout?.instrument_id===r.instrument.id&&!storedRenderer.layoutLoaded){
  storedRenderer.setDrawings(storedLayout.drawings);storedRenderer.layoutLoaded=true;
 }
 $('storedChartStatus').textContent=r.bars.length+' cached daily observations · '+r.source.replaceAll('_',' ')+' · Not live';
 storedDrawingControls();
}
function storedDrawingReceipt(layout,identity,revision=null){
 if(!layout||layout.instrument_id!==identity||!Number.isSafeInteger(layout.revision)||layout.revision<0||
    (revision!==null&&layout.revision!==revision)||!Array.isArray(layout.drawings)||layout.drawings.length>32)return false;
 return layout.drawings.every(deskDrawingValid);
}
function storedDrawingFingerprint(drawings){
 return JSON.stringify(drawings.map(d=>[d.kind,d.anchors.map(a=>[a.time_ms,a.price])]));
}
async function preloadStoredDrawings(r,gen,rev){
 if(!r.instrument?.id||!r.bars.length)return;
 try{
  const layout=await api('/api/workspace/charts/drawings/read',{instrument_id:r.instrument.id});
  if(gen!==epoch||rev!==researchRevision||researchData!==r)return;
  if(!storedDrawingReceipt(layout,r.instrument.id))throw Error('Invalid chart layout scope');
  storedLayout=layout;
  $('storedDrawingStatus').textContent='Saved drawings loaded';renderStoredHistory();
 }catch(e){if(gen===epoch&&rev===researchRevision){$('storedDrawingStatus').textContent=e.message;storedDrawingControls();}}
}
$('storedHorizontal').onclick=()=>{storedRenderer?.beginDrawing('horizontal');$('storedDrawingStatus').textContent='Tap chart to anchor horizontal price; then save.';};
$('storedTrend').onclick=()=>{storedRenderer?.beginDrawing('trendline');$('storedDrawingStatus').textContent='Tap two distinct chart timestamps; then save.';};
for(const [id,kind,hint] of [['storedVertical','vertical','Tap chart to anchor the vertical timestamp.'],['storedRange','range','Tap two distinct date/price points.'],['storedRectangle','rectangle','Tap two distinct date/price corners.'],['storedFib','fibonacci','Tap two distinct date and price anchors (levels measured from B toward A).'],['storedChannel','channel','Tap two trendline anchors, then a third point on the parallel boundary.']])$(id).onclick=()=>{storedRenderer?.beginDrawing(kind);$('storedDrawingStatus').textContent=hint+' Save to persist.';};

$('storedClear').onclick=()=>{storedRenderer?.setDrawings([],{record:true});$('storedDrawingStatus').textContent='Drawings cleared locally; save to persist.';};
$('storedGPU').onclick=()=>{if(!storedRenderer)return;storedRenderer.toggleGPU();$('storedGPU').setAttribute('aria-pressed',String(storedRenderer.gpuWanted));$('storedChartStatus').textContent=storedRenderer.gpuWanted?'WebGL candle layer requested · stored data only':'SVG candle layer · stored data only';};
$('storedSave').onclick=async()=>{
 if(!storedRenderer||!storedLayout||storedSaveBusy)return;
 const gen=epoch,rev=researchRevision,renderer=storedRenderer,layout=storedLayout;
 const drawings=structuredClone(renderer.drawings),sent=storedDrawingFingerprint(drawings);
 storedSaveBusy=true;renderer.drawMode=null;renderer.anchor=null;storedDrawingControls();
 try{
  const saved=await api('/api/workspace/charts/drawings/save',{instrument_id:layout.instrument_id,revision:layout.revision,drawings});
  if(gen!==epoch||rev!==researchRevision||renderer!==storedRenderer)return;
  if(!storedDrawingReceipt(saved,layout.instrument_id,layout.revision+1)||storedDrawingFingerprint(saved.drawings)!==sent)
   throw Error('Invalid saved drawing revision or content');
  storedLayout=saved;$('storedDrawingStatus').textContent='Drawings saved · revision '+saved.revision+
   (storedDrawingFingerprint(renderer.drawings)!==sent?' · Further local edits are unsaved':'');
 }catch(e){if(gen===epoch&&rev===researchRevision)$('storedDrawingStatus').textContent=e.message+' · Refresh instrument before retrying';}
 finally{if(gen===epoch&&rev===researchRevision){storedSaveBusy=false;storedDrawingControls();}}
};
let instrumentEvidenceRevision=0,instrumentPeerRevision=0;
function clearInstrumentEvidence(){instrumentEvidenceRevision++;instrumentPeerRevision++;$('researchDNAResult').replaceChildren();$('researchPeerResult').replaceChildren();$('researchCompareForm').reset();$('researchDNA').disabled=false;$('researchCompareForm').querySelector('button').disabled=false;}
function clearResearch(){
 clearInstrumentEvidence();
 researchRevision++;researchData=null;researchRange=60;clearStoredHistory();
 for(const id of ['researchMini','researchCrosshair','researchMetrics','researchRiskMetrics','researchDetails','researchStatus','researchAIStatus','researchAIEvidence'])$(id).replaceChildren();
 $('researchPrice').textContent='—';$('researchDate').textContent='Stored history only · not live';
}
function researchChart(bars=researchData?.bars?.slice(-researchRange),host=$('researchMini'),cursor=$('researchCrosshair'),timeframe='daily',onSelect=null){
 return renderResearchCloseChart(bars,host,cursor,timeframe,onSelect);
}
// Short-lived, one-shot intent warming of public stored historical research.
 // Never prefetch drawings, account data, orders, live data or credentials.
const instrumentWarm=new Map(),instrumentWarmTaken=new Set(),instrumentWarmTTL=4000,instrumentWarmLimit=2;
function instrumentWarmKey(item){return JSON.stringify([item.exchange,item.symbol]);}
function dropInstrumentWarm(key,entry,abort=true){
 if(instrumentWarm.get(key)!==entry)return;
 instrumentWarm.delete(key);clearTimeout(entry.timer);
 if(abort)entry.controller.abort();
}
function clearInstrumentWarm(){
 for(const [key,entry] of instrumentWarm)dropInstrumentWarm(key,entry);
 for(const entry of instrumentWarmTaken){clearTimeout(entry.timer);entry.controller.abort();}
 instrumentWarmTaken.clear();
}
function warmInstrument(item,generation){
 if(generation!==epoch||$('workspace').hidden||document.hidden)return;
 const selection={symbol:item.symbol,exchange:item.exchange};
 if(typeof selection.symbol!=='string'||typeof selection.exchange!=='string')return;
 const key=instrumentWarmKey(selection);
 if(instrumentWarm.has(key)||instrumentWarm.size+instrumentWarmTaken.size>=instrumentWarmLimit)return;
 const controller=new AbortController(),entry={generation,controller,started:performance.now()};
 instrumentWarm.set(key,entry);
 entry.timer=setTimeout(()=>dropInstrumentWarm(key,entry),instrumentWarmTTL);
 // Attach both outcomes immediately; background errors never reach global handlers.
 entry.result=api('/api/workspace/instrument/research',selection,controller.signal).then(
  value=>({value}),error=>({error}));
}
function takeInstrumentWarm(selection,generation){
 const key=instrumentWarmKey(selection),entry=instrumentWarm.get(key);
 if(!entry)return null;
 if(entry.generation!==generation||performance.now()-entry.started>=instrumentWarmTTL){
  dropInstrumentWarm(key,entry);return null;
 }
 instrumentWarm.delete(key);clearTimeout(entry.timer);instrumentWarmTaken.add(entry);
 entry.timer=setTimeout(()=>entry.controller.abort(),Math.max(0,instrumentWarmTTL-(performance.now()-entry.started)));
 return entry.result.finally(()=>{clearTimeout(entry.timer);instrumentWarmTaken.delete(entry);});
}
async function loadInstrumentResearch(useWarm=false){
 if(!instrumentSelection||$('instrumentHome').hidden)return;
 const gen=epoch,rev=++researchRevision,selection={...instrumentSelection};
 clearInstrumentEvidence();researchData=null;clearStoredHistory();$('researchMini').replaceChildren();$('researchMetrics').replaceChildren();$('researchRiskMetrics').replaceChildren();$('researchDetails').replaceChildren();$('researchCrosshair').textContent='';$('researchPrice').textContent='—';$('researchDate').textContent='Stored history only · not live';
 $('researchStatus').textContent='Loading stored research…';$('researchAIStatus').textContent='Checking source coverage…';
 try{
  const pending=useWarm===true?takeInstrumentWarm(selection,gen):null;
  const warmed=pending?await pending:null;
  if(gen!==epoch||rev!==researchRevision)return;
  const r=warmed&&!warmed.error?warmed.value:await api('/api/workspace/instrument/research',selection);
  if(gen!==epoch||rev!==researchRevision)return;
  if(r.symbol!==selection.symbol||r.exchange!==selection.exchange||r.live!==false||r.execution_eligible!==false)throw Error('Invalid research scope');
  researchData=r;updateOrderTicketChartReference();
  $('researchStatus').textContent=r.status.replaceAll('_',' ')+' · '+r.bars.length+' stored daily observations · Not live';
  $('researchAIStatus').textContent='AI not connected · '+r.bars.length+' stored observations available for research; no live analysis.';
  $('researchDetails').append(node('p','Exchange: '+r.exchange+' · Symbol: '+r.symbol),node('p','Catalog ISIN: '+(r.instrument?.isin||'Unavailable')),node('p','Source: stored Yahoo daily OHLCV. Corporate actions, session coverage and broker token mapping not verified.'));
  if(r.bars.length){const last=r.bars.at(-1);$('researchPrice').textContent='₹'+last.close;$('researchDate').textContent='Stored close · '+last.day+' · fetched '+last.fetched_at;}
  const fields=[['last_observation_change_pct','Last observed change %'],['change_5_observations_pct','5-observation return %'],['change_20_observations_pct','20-observation return %'],['sma20','SMA 20'],['sma50','SMA 50'],['rsi14','RSI 14'],['range20_high','20-observation high'],['range20_low','20-observation low']];
  for(const [key,label] of fields){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',r.metrics?.[key]??'Unavailable'));$('researchMetrics').append(box);}
  for(const [key,label] of [['atr14','ATR 14'],['bollinger20_upper','BB 20 upper'],['bollinger20_mid','BB 20 middle'],['bollinger20_lower','BB 20 lower'],['return_volatility20_pct','20-return volatility %'],['sample_max_drawdown_pct','Sample max drawdown %']]){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',r.metrics?.[key]??'Unavailable'));$('researchRiskMetrics').append(box);}
  researchChart();renderStoredHistory();preloadStoredDrawings(r,gen,rev);gbPopupUseContext(r);
 }catch(e){if(gen===epoch&&rev===researchRevision){$('researchStatus').textContent=e.message;$('researchAIStatus').textContent='Research data unavailable; AI not connected.';}}
}
$('researchDNA').onclick=async()=>{
 if(!instrumentSelection||$('instrumentHome').hidden)return;
 const gen=epoch,rev=++instrumentEvidenceRevision,selection={...instrumentSelection,timeframe:'daily',window:120},host=$('researchDNAResult');
 $('researchDNA').disabled=true;host.textContent='Loading historical patterns…';
 try{
  const r=await api('/api/workspace/research',selection);
  if(gen!==epoch||rev!==instrumentEvidenceRevision)return;
  if(r.symbol!==selection.symbol||r.exchange!==selection.exchange||r.live!==false||r.execution_eligible!==false)throw Error('Invalid evidence scope');
  host.replaceChildren();const d=r.advanced_evidence?.dna;
  if(!d){host.textContent='Historical patterns unavailable';return;}
  host.append(node('p','Historical Instrument DNA · '+d.candidates+' candidates · '+r.evidence_sha256));
  labTable(host,['Start','End','Distance (pp)','Returns (%)'],d.matches.map(x=>[x.start,x.end,x.distance_pp,x.returns_pct.join(', ')]));renderDNAValidation(host,d);
 }catch(e){if(gen===epoch&&rev===instrumentEvidenceRevision)host.textContent=e.message;}
 finally{if(gen===epoch&&rev===instrumentEvidenceRevision)$('researchDNA').disabled=false;}
};
$('researchCompareForm').onsubmit=async e=>{
 e.preventDefault();if(!instrumentSelection||$('instrumentHome').hidden)return;
 const gen=epoch,rev=++instrumentPeerRevision,host=$('researchPeerResult'),btn=$('researchCompareForm').querySelector('button');
 const left={...instrumentSelection},right={exchange:$('researchPeerExchange').value,symbol:$('researchPeer').value.trim().toUpperCase()};
 btn.disabled=true;host.textContent='Matching stored intervals…';
 try{
  const r=await api('/api/workspace/research/compare',{left,right});
  if(gen!==epoch||rev!==instrumentPeerRevision)return;
  if(r.left.symbol!==left.symbol||r.left.exchange!==left.exchange||r.right.symbol!==right.symbol||r.right.exchange!==right.exchange||r.execution_eligible!==false)throw Error('Invalid comparison scope');
  host.replaceChildren(node('p',left.symbol+' vs '+right.symbol+' · '+r.pairs+' matched pairs · Pearson '+(r.correlation??'Unavailable')));renderRelationship(host,r);
 }catch(e){if(gen===epoch&&rev===instrumentPeerRevision)host.textContent=e.message;}
 finally{if(gen===epoch&&rev===instrumentPeerRevision)btn.disabled=false;}
};
$('researchRefresh').onclick=loadInstrumentResearch;
for(const btn of document.querySelectorAll('.research-range'))btn.onclick=()=>{researchRange=Number(btn.dataset.bars);researchChart();};

let ticketPreviewController=null,ticketPreviewTimer=null,ticketPreviewCache=null;
const ticketPreviewTTL=1500;
function invalidateTicketPreview(){
 ticketRevision++;clearTimeout(ticketPreviewTimer);ticketPreviewTimer=null;ticketPreviewCache=null;
 if(ticketPreviewController){ticketPreviewController.abort();ticketPreviewController=null;}
}
function closeOrderTicket(){
 invalidateTicketPreview();ticketScope=null;
 const dialog=$('orderTicket');
 if(dialog.open)dialog.close();
 $('ticketForm').reset();$('ticketResult').replaceChildren();$('ticketAccount').replaceChildren();
 $('ticketTitle').textContent='';$('ticketIdentity').textContent='';
}
function hideInstrumentPages(){closeOrderTicket();for(const id of instrumentPages)$(id).hidden=true;clearAdvancedResearchCard($('deskAdvancedResearchCard'));$('deskAdvancedResearchCard').hidden=true;}
function restoreChartMount(){if($('chartDiagnostic').parentElement!==$('chartOriginalMount'))$('chartOriginalMount').append($('chartDiagnostic'));}
function resetInstrumentFlow(){
 clearInstrumentWarm();clearRunChart();resetGB();clearResearch();ticketRevision++;instrumentSelection=null;ticketScope=null;instrumentAccounts=[];instrumentHoldings=[];instrumentRouting=null;
 hideInstrumentPages();restoreChartMount();$('workspace').classList.remove('instrument-open');$('ticketForm').reset();$('ticketAccount').replaceChildren();
 for(const id of ['instrumentTitle','instrumentIdentity','instrumentHolding','advancedTitle','ticketTitle','ticketIdentity','ticketResult'])$(id).replaceChildren();
}
function updateInstrumentContext(holdings,accounts,routing){
 instrumentHoldings=holdings.slice();instrumentAccounts=accounts.slice();instrumentRouting=routing;
 if($('orderTicket').open){populateTicketAccounts($('ticketAccount').value);scheduleTicketPreview();}
}
function showInstrumentPage(id){
 if(!instrumentSelection||$('workspace').hidden)return;
 clearRunChart();
 if(id!=='instrumentAdvanced')clearChart();
 ticketRevision++;hideInstrumentPages();$(id).hidden=false;
 $('workspace').classList.add('instrument-open');
 if(id==='instrumentAdvanced'&&researchData)gbPopupUseContext(researchData);
 gbPopupRenderAlert();
 if(id==='instrumentAdvanced'){$('advancedChartMount').append($('chartDiagnostic'));$('advancedTitle').textContent='Advanced Chart · '+instrumentSelection.symbol;renderStoredHistory();$('deskAdvancedResearchCard').hidden=false;const selected=instrumentSelection;bindAdvancedResearchCard($('deskAdvancedResearchCard'),selected,()=>instrumentSelection===selected&&!$('instrumentAdvanced').hidden&&!$('workspace').hidden&&!runChartSelection);$('advancedBuy').textContent='Buy '+instrumentSelection.symbol+' (preview)';$('advancedSell').textContent='Sell '+instrumentSelection.symbol+' (preview)';}
 else restoreChartMount();
}
function openInstrument(item){
 if($('workspace').hidden)return;
 resetGB();
 clearChart();clearResearch();$('chartForm').reset();instrumentSelection={symbol:item.symbol,exchange:item.exchange};
 $('instrumentTitle').textContent=item.symbol;$('instrumentIdentity').textContent=item.exchange+' · Unverified symbol';
 const h=instrumentHoldings.find(x=>x.symbol===item.symbol&&x.exchange===item.exchange);
 $('instrumentHolding').textContent=h?'Manual quantity '+h.quantity+' · Average ₹'+h.average_price:'No manual holding recorded';
 showInstrumentPage('instrumentHome');loadInstrumentResearch(true);
}
function instrumentLink(item,generation){
 const btn=node('button',item.exchange+' '+item.symbol);btn.type='button';btn.className='instrument-link';
 for(const event of ['pointerenter','focus','pointerdown'])btn.addEventListener(event,()=>warmInstrument(item,generation));
 btn.onclick=()=>{if(generation===epoch)openInstrument(item);};return btn;
}
function backToWorkspace(){clearRunChart();resetGB();clearResearch();clearChart();ticketRevision++;hideInstrumentPages();restoreChartMount();$('workspace').classList.remove('instrument-open');instrumentSelection=null;}
function populateTicketAccounts(preferred){
 const sel=$('ticketAccount');sel.replaceChildren();
 const empty=node('option','Select assigned execution account');empty.value='';sel.append(empty);
 for(const a of instrumentAccounts){const option=node('option',a.provider+' · '+a.account);option.value=a.id;sel.append(option);}
 if(preferred&&instrumentAccounts.some(a=>a.id===preferred))sel.value=preferred;
 $('ticketPreview').disabled=!instrumentAccounts.length;
}
function openTicket(side=null){
 if($('workspace').hidden||(side!==null&&!['buy','sell'].includes(side)))return;
 closeOrderTicket();
 ticketScope=instrumentSelection?{...instrumentSelection,kind:'cash'}:
   runChartSelection?{symbol:runChartSelection.instrument,exchange:'NSE',kind:'index'}:null;
 const symbol=$('ticketSymbol'),exchange=$('ticketExchange'),kind=$('ticketKind');
 symbol.readOnly=!!ticketScope;exchange.disabled=!!ticketScope;kind.disabled=!!ticketScope;
 symbol.value=ticketScope?.symbol||'';exchange.value=ticketScope?.exchange||'';kind.value=ticketScope?.kind||'cash';
 $('ticketSide').value=side||'';
 $('ticketTitle').textContent=ticketScope&&side?(side==='buy'?'Buy':'Sell')+' · '+ticketScope.symbol:'Order setup';
 populateTicketAccounts(instrumentRouting?.execution_account_id);
 $('orderTicket').showModal();updateOrderTicketChartReference();scheduleTicketPreview();
}
function updateOrderTicketChartReference(){
 if(!$('orderTicket').open)return;
 const chartClose=(researchData?.symbol===ticketScope?.symbol&&researchData?.exchange===ticketScope?.exchange)
  ?researchData?.bars?.at(-1):null;
 $('ticketIdentity').textContent=ticketScope?ticketScope.exchange+' · '+ticketScope.kind+' · '+
     (chartClose?'Stored chart close ₹'+chartClose.close+' ('+chartClose.day+'); not a live quote.':'No quoted price inferred.'):'Choose the exact instrument and broker account.';
}
let runChartSelection=null,runChartRevision=0,runChartRenderer=null,runChartTimer=null;
let runStreamRevision=0,runStreamTimer=null,runStreamRenderer=null,runChartRoute=null;
function clearRunStream(){
 runStreamRevision++;clearTimeout(runStreamTimer);runStreamTimer=null;runStreamRenderer?.dispose();runStreamRenderer=null;
 $('runStreamChart').replaceChildren();$('runStreamStatus').textContent='';
 $('runStreamStart').disabled=false;$('runStreamStop').disabled=true;
}
async function runStream(action,expected=null){
 const item=runChartSelection;if(!item||$('workspace').hidden)return;
 if(expected!==null&&expected!==runStreamRevision)return;
 clearTimeout(runStreamTimer);runStreamTimer=null;
 const gen=epoch,rev=action==='read'?runStreamRevision:++runStreamRevision;
 const current=()=>gen===epoch&&rev===runStreamRevision&&runChartSelection===item;
 if(action!=='read'){$('runStreamStart').disabled=true;$('runStreamStop').disabled=true;}
 try{
  const r=await api('/api/workspace/trading/stream/'+action,{run_id:item.run_id});
  if(!current())return;
  if(r.run_id!==item.run_id||r.live_orders_enabled!==false)throw Error('Unexpected stream identity');
  if(item.execution_mode==='live'&&action!=='stop'){
   const bound=runChartRoute;
   if(!bound||r.data_account_id!==bound.data||
      (action==='read'&&(r.execution_mode!=='live'||r.execution_account_id!==bound.execution||
       r.marker_source!=='groww_order_trade_observation'||!Array.isArray(r.markers)||
       r.markers.some(m=>m.source!=='groww_order_trade_observation')||
       (r.chart&&JSON.stringify(r.instrument)!==JSON.stringify(bound.instrument)))))
     throw Error('Unexpected actual run stream scope');
  }
  if(action==='start'){
   const bound=runChartRoute;
   if(bound?.observationOnly){
    const instrument=r.instrument;
    if(r.execution_eligible!==false||r.interval_seconds!==60||!Array.isArray(instrument)||instrument.length!==3||
     !['NSE','BSE'].includes(instrument[0])||instrument[1]!=='CASH'||typeof instrument[2]!=='string'||
     !/^[0-9]{1,20}$/.test(instrument[2])||(bound.instrument&&JSON.stringify(instrument)!==JSON.stringify(bound.instrument)))
     throw Error('Verified chart instrument unavailable');
    bound.instrument=instrument;
   }
   $('runStreamStatus').textContent='Connecting to verified run data account…';$('runStreamStop').disabled=false;
   await runStream('read',rev);return;
  }
  if(action==='stop'){
   if(!r.stopped)throw Error('Stream stopping; retry stop');
   clearRunStream();$('runStreamStatus').textContent='Observations stopped';return;
  }
  if(r.chart){
   if(!runStreamRenderer)runStreamRenderer=new DeskCandleChart($('runStreamChart'),{liveRunTimeframes:item.execution_mode==='live'});
   runStreamRenderer.update(r);
   const second=r.chart.last_observed_second;
   $('runStreamStatus').textContent='Observed only · '+(second?'1s O/H/L/C '+[second.open,second.high,second.low,second.close].join(' / '):'Waiting for observation')+
     ' · No verified continuity · Account '+r.data_account_id+
     (item.execution_mode==='live'?' · Actual broker fills are time annotations; option premiums are not spot prices':'');
  }else{
   runStreamRenderer?.dispose();runStreamRenderer=null;$('runStreamChart').replaceChildren();
   $('runStreamStatus').textContent='No recent observation · '+r.state;
  }
  if(['receiving','connecting','stopping'].includes(r.state)){
   $('runStreamStop').disabled=false;runStreamTimer=setTimeout(()=>runStream('read',rev),2000);
  }else{$('runStreamStart').disabled=false;$('runStreamStop').disabled=true;}
 }catch(e){
  if(current()){runStreamRenderer?.dispose();runStreamRenderer=null;$('runStreamChart').replaceChildren();$('runStreamStatus').textContent=e.message;
   $('runStreamStart').disabled=false;$('runStreamStop').disabled=false;}
 }
}
$('runStreamStart').onclick=()=>runStream('start');
$('runStreamStop').onclick=()=>runStream('stop');
function clearRunChart(){
 runChartRevision++;clearTimeout(runChartTimer);runChartTimer=null;clearRunStream();runChartSelection=null;runChartRenderer?.dispose();runChartRenderer=null;runChartRoute=null;
 $('advancedRunPanel').hidden=true;$('advancedRunChart').replaceChildren();$('advancedRunMarkers').replaceChildren();
 $('advancedRunStatus').textContent='';$('advancedRunRefresh').disabled=false;
 $('advancedDiagnosticNote').hidden=false;$('advancedChartMount').hidden=false;$('storedAdvancedPanel').hidden=true;
 $('advancedTradeActions').hidden=false;$('advancedBack').textContent='← Instrument';
}
let runPayoffScenario={run:null,spot:0,iv:0,day:0};
function appendRunPayoff(out,r){
 const legs=r.execution_evidence?.source==='paper_model_ledger' ? r.execution_evidence.open_legs : null;
 if(!Array.isArray(legs)){out.append(node('p','Open-position payoff unavailable for this checkpoint.'));return;}
 if(!legs.length){out.append(node('p','No open simulated position'));return;}
 const spot=r.bars.at(-1)?.close;
 const age=r.observed_minute-(r.bars.at(-1)?.start_ms/60000+330);
 if(!drawRunPayoff||!Number.isFinite(spot)||spot<=0||age!==1){
  out.append(node('p','Payoff unavailable without a completed spot bar at this checkpoint.'));return;
 }
 const positions=legs.map(l=>({...l,ex:l.expiry,lots:l.qty/l.lot_size,delta:'–',theta:'–',vega:'–',
   T_days:(Date.parse(l.expiry+'T15:30:00Z')/60000-r.observed_minute)/1440}));
 if(positions.some(l=>!Number.isFinite(l.T_days)||l.T_days<0)){
  out.append(node('p','Expiry horizon unavailable for this checkpoint.'));return;
 }
 const near=positions.reduce((a,b)=>a.T_days<=b.T_days?a:b);
 const box=node('div','');
 out.append(node('h3','Open Paper position payoff'),node('p','Simulated fills at the checkpoint. Model assumes 20% IV and a 7% annual rate. Closed legs and fees excluded.'),box);
 if(runPayoffScenario.run!==r.run_id)runPayoffScenario={run:r.run_id,spot:0,iv:0,day:0};
 runPayoffScenario.day=Math.min(runPayoffScenario.day,Math.floor(near.T_days));
 drawRunPayoff(box,{recordedEntry:true,date:new Date(r.observed_minute*60000).toISOString().slice(0,10),
   spot,legs:positions,expiry:near.ex,T_days:near.T_days,rf:.07,atm_iv:20},runPayoffScenario);

}
function appendBasketReview(host,mark,anchor){
 if(!['marked','missing_contract_close','flat'].includes(mark.state))return;
 const flat=mark.state==='flat',partial=mark.state==='missing_contract_close';
 if(!flat&&(!Number.isSafeInteger(mark.anchor_ms)||mark.anchor_ms!==anchor))throw Error('Basket candle mismatch');
 const card=node('article','');card.className='basket-review';
 const head=node('header','');
 head.append(node('h4','Basket P&L'));
 if(!flat){
  const stamp=new Date(anchor);
  const time=node('time',new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'}).format(stamp)+' IST');
  time.dateTime=stamp.toISOString();head.append(time);
 }
 card.append(head);
 function amount(value){
  if(typeof value!=='string'||!Number.isFinite(Number(value)))throw Error('Invalid basket amount');
  const text=node('b',(Number(value)<0?'−₹':'₹')+value.replace(/^[-+]/,''));
  text.dataset.sign=Number(value)>0?'up':Number(value)<0?'down':'zero';return text;
 }
 if(partial){
  card.append(node('p','Basket total unavailable. A contract close is missing for this minute.'));
 }else{
  const totals=node('dl','');totals.className='basket-totals';
  const items=flat?[['Realized gross',mark.realized]]:[['Gross',mark.gross],['Realized',mark.realized],['Open',mark.unrealized]];
  for(const [label,value] of items){
   const pair=node('div',''),dd=node('dd','');dd.append(amount(value));pair.append(node('dt',label),dd);totals.append(pair);
  }
  card.append(totals);
 }
 if(!flat&&mark.legs.length){
  const list=node('ul','');list.className='basket-legs';list.setAttribute('aria-label','Open P&L by contract');
  const maximum=Math.max(...mark.legs.map(leg=>Math.abs(Number(leg.unrealized))));
  for(const leg of mark.legs){
   const row=node('li',''),heading=node('header',''),value=amount(leg.unrealized);
   heading.append(node('strong',leg.symbol),value);
   const width=maximum?50*Math.abs(Number(leg.unrealized))/maximum:0;
   const track=node('div',''),bar=node('i','');track.className='basket-track';track.setAttribute('aria-hidden','true');
   bar.dataset.sign=value.dataset.sign;bar.style.width=width+'%';bar.style[value.dataset.sign==='down'?'right':'left']='50%';track.append(bar);
   row.append(heading,node('small','Qty '+leg.quantity+' · Close ₹'+leg.close),track);list.append(row);
  }
  card.append(list);
 }
 card.append(node('small','Fees excluded'));host.append(card);
}
function appendConfirmedRunReview(host,h){
 const r=h.exit_review;
 const card=node('section','');card.className='research-card';
 card.append(node('h3','Confirmed-fill exit review'),
  node('p','Read-only shared strategy evaluator · completed option candles · not an order or live execution approval.'));
 if(!r){card.append(node('p','Review evidence unavailable.'));host.append(card);return;}
 if(r.source!=='confirmed_run_exit_review'||r.run_id!==h.run_id||r.account_id!==h.execution_account_id||
    r.session_day!==h.session_day||r.execution_eligible!==false||r.live_orders_enabled!==false||
    typeof r.state!=='string'||!Array.isArray(r.candidates)||r.candidates.length>24)
  throw Error('Unexpected exit review scope');
 const multicase=r.multicase_observation_only===true;
 if(!multicase&&(Object.hasOwn(r,'multicase_observation_only')||Object.hasOwn(r,'case_reviews')))
  throw Error('Unexpected multicase observation review scope');
 const status=node('p',r.state.replaceAll('_',' '));status.setAttribute('role','status');card.append(status);
 if(multicase){
  const hash=/^[a-f0-9]{64}$/,uuid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
  if(r.state!=='multicase_observation_review'||r.candidates.length||!hash.test(h.strategy_revision??'')||
     r.strategy_revision!==h.strategy_revision||!Array.isArray(r.case_reviews)||r.case_reviews.length>32)
   throw Error('Unexpected multicase observation review scope');
  let index=-1,strategy=null;
  const fmt=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  for(const c of r.case_reviews){
   if(!c||!Number.isSafeInteger(c.case_index)||c.case_index<=index||c.case_index>=32||
      !uuid.test(c.strategy_id??'')||(strategy!==null&&c.strategy_id!==strategy)||
      c.strategy_revision!==h.strategy_revision||c.execution_eligible!==false||c.live_orders_enabled!==false||
      !Array.isArray(c.candidates)||c.candidates.length||
      typeof c.state!=='string'||!(/^[a-z_]{1,100}$/).test(c.state))
    throw Error('Unexpected multicase observation review group');
   index=c.case_index;strategy=c.strategy_id;
   const signal=c.state==='observed_case_exit_signal';
   if(signal&&(typeof c.reason!=='string'||!c.reason.trim()||c.reason.length>100||
      !Number.isSafeInteger(c.trigger_minute)||c.trigger_minute<0||
      !Number.isFinite(new Date(c.trigger_minute*60000-19800000).valueOf()))||
      (!signal&&(Object.hasOwn(c,'reason')||Object.hasOwn(c,'trigger_minute'))))
    throw Error('Unexpected observed case trigger');
   card.append(node('p','Case '+(c.case_index+1)+' · '+c.state.replaceAll('_',' ')+
    (signal?' · '+c.reason+' · '+fmt.format(new Date(c.trigger_minute*60000-19800000))+' IST':'')+' · no order sent'));
  }
  card.append(node('p','Observation only · each immutable case reviewed separately; never a dispatch instruction.'));
  if(!r.case_reviews.length)card.append(node('p','No pinned case review available.'));
  appendMulticaseCoordination(card,r.coordination,h.strategy_revision);
  host.append(card);return;
 }
 if(Object.hasOwn(r,'coordination')){
  if(r.candidates.length||!(/^[a-f0-9]{64}$/).test(h.strategy_revision??'')||
     !['awaiting_observation','basket_recovery_required','session_changed','flat','review_evidence_unavailable','saved_revision_unavailable','broker_fill_timeline_conflict','review_contract_budget_exceeded'].includes(r.state))
   throw Error('Unexpected blocked coordination scope');
  appendMulticaseCoordination(card,r.coordination,h.strategy_revision);host.append(card);return;
 }
 if(r.condition_evidence==='completed_session_bars')card.append(node('p','Condition evidence: complete same-session bars · shared Backtest rules.'));
 if(r.reason)card.append(node('p','Observed strategy trigger: '+r.reason+
    (r.historical_trigger?' · earlier completed minute':'')+' · no order sent'));
 if(r.candidates.length){
  const list=node('ul','');list.setAttribute('aria-label','Reviewed residual exits');
  for(const x of r.candidates){
   if(!['buy','sell'].includes(x.side)||typeof x.symbol!=='string'||
      !Number.isSafeInteger(x.quantity)||x.quantity<1)throw Error('Invalid reviewed exit');
   list.append(node('li',x.side.toUpperCase()+' '+x.symbol+' · '+x.quantity+' units'+
     (x.target_tag?' · '+x.target_tag+' of '+x.target_quantity+' planned units':'')));
  }
  card.append(list);
 }
 if(r.reviewed_at)card.append(node('p','Evidence checked at '+r.reviewed_at+' · no automatic action'));
 host.append(card);
}
function appendActualRunPayoff(host,h){
 const p=h.payoff_basis;
 if(!p||p.source!=='confirmed_run_fill_basis'||p.run_id!==h.run_id||p.account_id!==h.execution_account_id||
    p.session_day!==h.session_day||p.live_orders_enabled!==false||p.execution_eligible!==false||p.fees_included!==false)
  throw Error('Unexpected actual payoff scope');
 host.replaceChildren(node('h3','Actual-fill position payoff'));
 const mark=h.basket_valuation;
 if(mark&&(mark.source!=='groww_completed_minute_history'||mark.run_id!==h.run_id||
    mark.account_id!==h.execution_account_id||mark.fees_included!==false))throw Error('Unexpected basket valuation scope');
 if(mark)appendBasketReview(host,mark,p.anchor_ms);
 const reasons={pending_reconciliation:'Pending orders must be reconciled before a position scenario.',
  flat:'No remaining confirmed open quantity in this run.',spot_unavailable:'Completed spot observation unavailable.',
  spot_precedes_fill:'Latest completed spot observation precedes a recorded fill.',
  expiry_horizon_unavailable:'Open leg expiry has passed at the observation anchor.'};
 if(p.state!=='scenario_available'){
  host.append(node('p',reasons[p.state]||'Payoff unavailable'));return;
 }
 if(!drawRunPayoff){host.append(node('p','Payoff renderer unavailable'));return;}
 const last=h.chart.closed.at(-1);
 if(!last||p.anchor_ms!==last.start_ms+60000||p.spot!==Number(last.close)||
    !Number.isFinite(p.spot)||p.spot<=0||p.assumed_iv_pct!==20||p.assumed_rate!==.07||
    !Array.isArray(p.legs)||!p.legs.length||p.legs.length>32)throw Error('Invalid actual payoff basis');
 const legs=p.legs.map(l=>({...l,strike:Number(l.strike),premium:Number(l.premium),ex:l.expiry,lots:l.qty/l.lot_size,
     delta:'–',theta:'–',vega:'–'}));
 if(legs.some(l=>!['BUY','SELL'].includes(l.act)||!['CE','PE'].includes(l.opt)||
    !Number.isSafeInteger(l.qty)||l.qty<=0||!Number.isSafeInteger(l.lot_size)||l.lot_size<=0||
    !Number.isFinite(l.strike)||l.strike<=0||!Number.isFinite(l.premium)||l.premium<=0||
    !Number.isFinite(l.T_days)||l.T_days<=0))throw Error('Invalid actual payoff leg');
 const near=legs.reduce((a,b)=>a.T_days<=b.T_days?a:b),box=node('div','');
 const anchor=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'}).format(new Date(p.anchor_ms));
 const closes=new Map((['marked','missing_contract_close'].includes(mark?.state)&&mark.anchor_ms===p.anchor_ms?mark.legs:[]).map(l=>[l.leg_id,Number(l.close)]));
 for(const leg of legs)leg.iv=runPayoffTools.impliedCloseIV(p.spot,leg,closes.get(leg.leg_id),p.assumed_rate);
 const fitted=legs.filter(leg=>leg.iv!==null).length;
 const ivText=fitted===0?'assumed 20% IV for all legs':
  fitted+' of '+legs.length+' legs use IV implied by the option close'+(fitted<legs.length?' (others assume 20%)':'');
 host.append(node('p','Confirmed remaining fills at '+anchor+' IST. Open legs only, '+ivText+'. Annual rate 7%. Probability model assumes 20% volatility. Fees excluded.'),box);
 const scenario={spot:0,iv:0,day:0};
 drawRunPayoff(box,{recordedEntry:true,date:p.session_day,spot:p.spot,legs,expiry:near.ex,T_days:near.T_days,
    rf:p.assumed_rate,atm_iv:p.assumed_iv_pct},scenario);
}

function appendExitEvidence(host,leg){
 const attempts=leg.exit_attempts;
 if(attempts===undefined)return; // Older servers do not expose attempt evidence.
 if(!Array.isArray(attempts)||attempts.length>128)throw Error('Invalid exit attempt evidence');
 if(!attempts.length)return;
 const section=node('details','');section.className='exit-evidence';section.open=true;
 section.append(node('summary',leg.contract.symbol+' · '+attempts.length+' exit attempts'));
 const list=node('ol','');list.setAttribute('aria-label','Exit attempts for '+leg.contract.symbol);
 const labels={unobserved:'Awaiting broker observation',accepted:'Working',partially_filled:'Working partial fill',
  unknown:'Reconciliation required',filled:'Filled',cancelled:'Cancelled',rejected:'Rejected'};
 const terminal=['filled','cancelled','rejected'],seen=new Set();
 const quantity=x=>Number.isSafeInteger(x)&&x>=0;
 const decimal=x=>typeof x==='string'&&/^[0-9]+(?:\.[0-9]+)?$/.test(x)&&Number.isFinite(Number(x));
 for(const [i,a] of attempts.entries()){
  if(!a||a.event_index!==i+1||typeof a.binding_id!=='string'||seen.has(a.binding_id)||
     !Object.hasOwn(labels,a.state)||a.terminal!==terminal.includes(a.state)||
     !quantity(a.requested_quantity)||a.requested_quantity===0)throw Error('Invalid exit attempt identity');
  seen.add(a.binding_id);
  const unknown=a.state==='unobserved';
  if(unknown){
   if([a.filled_quantity,a.unfilled_requested_quantity,a.filled_notional,a.average_fill_price,a.observation_version].some(x=>x!==null))
    throw Error('Unobserved exit has amounts');
  }else if(!quantity(a.filled_quantity)||!quantity(a.unfilled_requested_quantity)||
      a.filled_quantity+a.unfilled_requested_quantity!==a.requested_quantity||
      !decimal(a.filled_notional)||!Number.isSafeInteger(a.observation_version)||a.observation_version<1||
      (a.filled_quantity===0?(a.average_fill_price!==null||Number(a.filled_notional)!==0):
       (!decimal(a.average_fill_price)||Number(a.average_fill_price)<=0||Number(a.filled_notional)<=0)))
   throw Error('Invalid exit attempt quantities');
  const tag=a.target_tag??null,quota=a.target_quantity??null;
  if(tag!==null&&(!['T1','T2'].includes(tag)||!quantity(quota)||quota<a.requested_quantity))
   throw Error('Invalid designated target');
  if(tag===null&&quota!==null)throw Error('Target quota without designation');
  const row=node('li',''),head=node('header','');
  head.append(node('strong','Exit '+a.event_index+(tag?' · Designated '+tag:'')),node('span',labels[a.state]));row.append(head);
  row.append(node('small','Requested '+a.requested_quantity+' · Filled '+(unknown?'Unknown':a.filled_quantity)+
   ' · Unfilled '+(unknown?'Unknown':a.unfilled_requested_quantity)));
  if(!unknown){
   const progress=node('progress','');progress.max=a.requested_quantity;progress.value=a.filled_quantity;
   progress.setAttribute('aria-label','Exit '+a.event_index+' confirmed fill progress');row.append(progress);
   row.append(node('small','Average fill '+(a.average_fill_price===null?'—':'₹'+a.average_fill_price)+
    ' · Fill value ₹'+a.filled_notional));
   if(a.terminal&&a.unfilled_requested_quantity)row.append(node('small','Unfilled portion is no longer working.'));
  }
  list.append(row);
 }
 const targets=leg.target_progress??{};
 if(!targets||typeof targets!=='object'||Array.isArray(targets))throw Error('Invalid target progress');
 for(const [tag,p] of Object.entries(targets)){
  if(!['T1','T2'].includes(tag)||!p||!quantity(p.planned_quantity)||p.planned_quantity===0||
     !quantity(p.confirmed_filled_quantity)||!quantity(p.remaining_quantity)||
     p.confirmed_filled_quantity+p.remaining_quantity!==p.planned_quantity||
     typeof p.pending!=='boolean'||p.complete!==(p.remaining_quantity===0&&!p.pending))
   throw Error('Invalid target progress');
  section.append(node('p','Designated '+tag+' · Confirmed '+p.confirmed_filled_quantity+'/'+p.planned_quantity+
    ' · Remaining allocation '+p.remaining_quantity+(p.pending?' · Pending reconciliation':p.complete?' · Complete':'')));
 }
 section.append(list,node('small','Target designations are recorded reservations, not inferred signals.'));host.append(section);
}

async function readRunChart(){
 const item=runChartSelection;if(!item||$('workspace').hidden)return;
 clearTimeout(runChartTimer);runChartTimer=null;
 const gen=epoch,rev=++runChartRevision,btn=$('advancedRunRefresh');btn.disabled=true;
 $('advancedRunStatus').textContent='Reading saved run checkpoint…';
 try{
  const r=await api('/api/workspace/trading/chart',{run_id:item.run_id});
  if(gen!==epoch||rev!==runChartRevision||runChartSelection!==item)return;
  if(r.run_id!==item.run_id||r.instrument!==item.instrument||r.execution_mode!==item.execution_mode||
     !['paper','live'].includes(r.execution_mode)||r.live_orders_enabled!==false)throw Error('Unexpected run chart identity');
  const route=r.route_binding||{},account=route.source_role==='backup'?route.backup_account_id:route.data_account_id;
  if(r.execution_mode==='live'){
   const e=r.execution_evidence;
   if(!e||e.source!=='live_run_broker_evidence'||e.run_id!==r.run_id||e.account_id!==route.execution_account_id||
      e.execution_mode!=='live'||e.live_orders_enabled!==false||!Array.isArray(r.markers)||
      r.markers.some(m=>m.source!=='groww_order_trade_observation'))throw Error('Unexpected actual-fill scope');
   const observationOnly=r.observation_only===true;
   if(item.observation_only&&!observationOnly)throw Error('Unexpected read-only checkpoint identity');
   $('advancedRunStatus').textContent=(observationOnly?'Observe only':'Live run')+' · '+r.instrument+' · Read-only · Data account '+account+
     ' · Execution account '+e.account_id+' · '+e.state+' · Real order activation disabled';
   const spot=r.chart_spot,provider=route.providers?.[route.source_role==='backup'?'backup_account_id':'data_account_id'];
   const prior=runChartRoute;
   const exactSpot=r.chart_spot_available===true&&spot?[spot.exchange,spot.segment,spot.exchange_token]:
    observationOnly&&prior?.observationOnly&&prior.data===account&&prior.execution===e.account_id?prior.instrument:null;
   runChartRoute=provider==='groww'&&typeof account==='string'&&account&&typeof e.account_id==='string'&&e.account_id&&
    (exactSpot||observationOnly)?{data:account,execution:e.account_id,instrument:exactSpot,observationOnly}:null;
   $('runStreamPanel').hidden=!runChartRoute;
   const historyHost=$('advancedRunChart');
   historyHost.replaceChildren(node('p',observationOnly?
    'Read-only strategy review never places orders. Start market observations separately; no candles or signals appear until the data scope is verified.':
    runChartRoute?'Load completed minute history for the saved session, or start same-day market observations below to overlay exact run fills. Missing candles are not reconstructed.':
    'Verified spot candles unavailable for this saved run. Actual fill timestamps are listed below; no reconstructed candles.'));
   if(runChartRoute?.instrument){
    const historyRoute=runChartRoute,historyButton=node('button','Load session history'),historyStatus=node('p',''),plot=node('div',''),payoff=node('div','');
    historyButton.type='button';historyStatus.setAttribute('role','status');
    historyHost.append(historyButton,historyStatus,plot,payoff);
    let historyRenderer=null;
    historyButton.onclick=async()=>{
     if(gen!==epoch||rev!==runChartRevision||runChartSelection!==item)return;
     historyButton.disabled=true;historyStatus.textContent='Reading original data account…';
     try{
      const h=await api('/api/workspace/trading/history',{run_id:item.run_id});
      if(gen!==epoch||rev!==runChartRevision||runChartSelection!==item)return;
      if(h.run_id!==item.run_id||h.execution_mode!=='live'||h.live_orders_enabled!==false||
         h.data_account_id!==historyRoute.data||h.execution_account_id!==historyRoute.execution||
         JSON.stringify(h.instrument)!==JSON.stringify(historyRoute.instrument)||
         h.session_day!==e.session_day||h.source!=='groww_completed_minute_history'||
         h.marker_source!=='groww_order_trade_observation'||!Array.isArray(h.markers)||
         h.markers.some(m=>m.source!=='groww_order_trade_observation')||
         h.interval_seconds!==60||h.run_checkpoint!==true||h.continuity_verified!==false||
         !Array.isArray(h.chart?.closed)||h.chart.current!==null||
         !Number.isSafeInteger(h.expected_minutes)||!Number.isSafeInteger(h.missing_minutes)||
         h.expected_minutes<1||h.expected_minutes>375||h.missing_minutes<0||
         h.chart.closed.length+h.missing_minutes!==h.expected_minutes)
       throw Error('Unexpected actual run history scope');
      if(!historyRenderer)historyRenderer=new DeskCandleChart(plot,{liveRunTimeframes:true});
      historyRenderer.update(h);
      appendActualRunPayoff(payoff,h);
      appendConfirmedRunReview(payoff,h);
      historyStatus.textContent=h.session_day+' IST · '+h.chart.closed.length+'/'+h.expected_minutes+
       ' completed minutes · Missing '+h.missing_minutes+' · '+h.matched_markers+
       '/'+h.markers.length+' displayed fills match candles · Historical observations, no verified continuity';
     }catch(error){
      if(gen===epoch&&rev===runChartRevision&&runChartSelection===item){
       historyRenderer?.dispose();historyRenderer=null;plot.replaceChildren();payoff.replaceChildren();
       historyStatus.textContent='History unavailable: '+error.message+' · Actual fill details retained';
      }
     }finally{if(gen===epoch&&rev===runChartRevision&&runChartSelection===item)historyButton.disabled=false;}
    };
   }
   const out=$('advancedRunMarkers');out.replaceChildren(node('h3','Actual broker fill evidence'),
     node('p','Recorded order references: '+e.recorded_attempts+' · Pending reconciliation: '+e.pending_bindings.length),
     node('p','Gross realized P&L ₹'+e.realized_gross+' · Fees excluded · Selected run only'));
   for(const l of e.legs){
    out.append(node('p',l.contract.symbol+' · Confirmed entry '+l.entry_quantity+
      ' · Remaining '+l.remaining_quantity+' · '+l.state));
    appendExitEvidence(out,l);
   }
   if(e.pending_bindings.length){
    const status=node('p','Read-only lookup of saved broker references. No order is sent or cancelled.');
    status.setAttribute('role','status');
    const select=node('select','');select.setAttribute('aria-label','Pending broker order reference');
    for(const id of e.pending_bindings)select.append(new Option(id,id));
    const reconcile=node('button','Reconcile selected order');reconcile.type='button';
    reconcile.onclick=async()=>{
     if(gen!==epoch||rev!==runChartRevision||runChartSelection!==item)return;
     const attempt=select.value;reconcile.disabled=true;select.disabled=true;btn.disabled=true;
     status.textContent='Reading the original execution account…';
     try{
      const result=await api('/api/workspace/trading/reconcile',{run_id:item.run_id,attempt_id:attempt});
      if(gen!==epoch||rev!==runChartRevision||runChartSelection!==item)return;
      if(result.run_id!==item.run_id||result.attempt_id!==attempt||result.execution_mode!=='live'||
         result.source!=='live_run_broker_evidence'||result.live_orders_enabled!==false)
       throw Error('Unexpected reconciliation response');
      await readRunChart();
     }catch(error){
      if(gen===epoch&&rev===runChartRevision&&runChartSelection===item){
       status.textContent='Reconciliation unavailable: '+error.message+' · Saved evidence retained';
       reconcile.disabled=false;select.disabled=false;btn.disabled=false;
      }
     }
    };
    out.append(select,reconcile,status);
   }
   if(!r.markers.length)out.append(node('p','No confirmed actual fills'));
   for(const m of r.markers){
    const time=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short',
       hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(new Date(m.time_ms));
    out.append(node('p',time+' IST · '+m.kind+' · '+m.contract_label+' · Qty '+m.quantity+' · Actual fill premium ₹'+m.premium));
   }
   if(r.markers_truncated)out.append(node('p','Marker list limited to most recent 400 fills.'));
   return;
  }
  $('advancedRunStatus').textContent='Paper model · '+r.instrument+' · '+r.checkpoint_status+' · Checkpoint '+r.version+
    ' · Data account '+(account||'Unavailable')+' · Saved completed spot candles, not live fills or worker heartbeat';
  if(!runChartRenderer)runChartRenderer=new DeskCandleChart($('advancedRunChart'));
  runChartRenderer.update({instrument:[r.instrument,'Paper checkpoint'],interval_seconds:60,run_checkpoint:true,
    run_id:r.run_id,execution_mode:r.execution_mode,data_account_id:account,marker_source:r.marker_source,
    chart:{closed:r.bars,current:null,generation:r.run_id},markers:r.markers});
  const out=$('advancedRunMarkers');out.replaceChildren(node('h3','Paper model trade evidence'));
  if(r.execution_evidence&&r.execution_evidence.source==='paper_model_ledger')
   out.append(node('p','Committed simulated orders: '+r.execution_evidence.committed_orders+' · Not broker fills'));
  appendRunPayoff(out,r);
  if(r.marker_source==='paper_model_ledger')out.append(node('p','Markers: reconciled simulated fill ledger · Not broker fills'));
  else if(r.marker_source==='unavailable')out.append(node('p','Committed marker evidence unavailable; no model fallback'));
  else out.append(node('p','Markers: legacy model snapshot · Not reconciled fills'));
  if(!r.markers.length)out.append(node('p','No saved trade markers'));
  for(const m of r.markers){
   const time=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(m.time_ms));
   out.append(node('p',time+' IST · '+m.kind+' · '+m.contract_label+' · Qty '+m.quantity+(m.source==='paper_model_ledger'?' · Simulated fill premium ₹':' · Model premium ₹')+m.premium));
  }
  out.append(node('p','Only exact candle timestamps are marked on the underlying chart. Option premiums are not plotted on the spot price axis.'+(r.markers_truncated?' · Marker list limited.':'')));
  if(r.checkpoint_status==='running')runChartTimer=setTimeout(()=>{if(gen===epoch&&rev===runChartRevision)readRunChart();},5000);
 }catch(e){if(gen===epoch&&rev===runChartRevision){runChartRenderer?.dispose();runChartRenderer=null;$('advancedRunChart').replaceChildren();$('advancedRunMarkers').replaceChildren();$('advancedRunStatus').textContent=e.message;}}
 finally{if(gen===epoch&&rev===runChartRevision)btn.disabled=false;}
}
function openRunChart(item){
 if($('workspace').hidden||!['paper','live'].includes(item.execution_mode))return;
 backToWorkspace();runChartSelection=item;
 hideInstrumentPages();$('instrumentAdvanced').hidden=false;$('workspace').classList.add('instrument-open');
 $('advancedTitle').textContent='Advanced Chart · '+item.instrument+' · '+(item.name||item.run_id);
 $('advancedBack').textContent='← Trading';$('advancedDiagnosticNote').hidden=true;$('advancedChartMount').hidden=true;$('storedAdvancedPanel').hidden=true;
 $('advancedTradeActions').hidden=true;$('advancedRunPanel').hidden=false;
 $('runStreamPanel').hidden=item.execution_mode==='live';readRunChart();
}
$('advancedRunRefresh').onclick=readRunChart;
$('instrumentBack').onclick=backToWorkspace;
$('instrumentExpand').onclick=()=>showInstrumentPage('instrumentAdvanced');
$('advancedBack').onclick=()=>{if(runChartSelection)backToWorkspace();else showInstrumentPage('instrumentHome');};
for(const [id,side] of [['instrumentBuy','buy'],['instrumentSell','sell'],['advancedBuy','buy'],['advancedSell','sell']])$(id).onclick=()=>openTicket(side);
$('ticketBack').onclick=closeOrderTicket;
$('orderTicket').addEventListener('cancel',e=>{e.preventDefault();closeOrderTicket();});
const ticketProtectionFields={stop_loss:'ticketStopLoss',target1:'ticketTarget1',target2:'ticketTarget2',
 trail_distance:'ticketTrail',break_even_trigger:'ticketBreakEven'};
function ticketPreviewRequest(){
 const form=$('ticketForm'),asset=ticketScope?.kind||$('ticketKind').value;
 if(!$('orderTicket').open||$('workspace').hidden||asset!=='cash'||!form.checkValidity())return null;
 const account=$('ticketAccount').value,side=$('ticketSide').value;
 const symbol=ticketScope?.symbol||$('ticketSymbol').value.trim().toUpperCase(),exchange=ticketScope?.exchange||$('ticketExchange').value;
 if(!['buy','sell'].includes(side)||!symbol||!['NSE','BSE'].includes(exchange)||!instrumentAccounts.some(a=>a.id===account))return null;
 return {account_id:account,symbol,exchange,side,quantity:Number($('ticketQuantity').value),limit_price:$('ticketPrice').value.trim(),asset_kind:asset,
  protection:Object.fromEntries(Object.entries(ticketProtectionFields).map(([key,id])=>[key,$(id).value.trim()||null]))};
}
function paintTicketPreview(result){
 const panel=$('ticketResult');
 panel.replaceChildren(node('p','Illustrative gross value ₹'+result.gross_value),node('p',result.safety.configured_limits_pass?'Configured quantity/gross checks passed':'Configured risk checks blocked'),
  node('p','Policy: '+(result.safety.policy_blockers.join(', ')||'No configured-limit blocker')),node('p','Execution blocked: '+result.safety.execution_blockers.join(', ')),node('p','Not sent to broker'));
 if(result.protection_preview){
  const names={stop_loss:'Stop-loss',target1:'Target 1',target2:'Target 2',trail_distance:'Trailing distance',break_even_trigger:'Break-even trigger'};
  const configured=Object.entries(names).filter(([k])=>result.protection_preview[k]!=null)
   .map(([k,name])=>name+' ₹'+result.protection_preview[k]);
  if(configured.length)panel.append(node('p','Reviewed settings (not placed): '+configured.join(' · ')));
 }
}
async function fetchTicketPreview(){
 clearTimeout(ticketPreviewTimer);ticketPreviewTimer=null;
 const body=ticketPreviewRequest();if(!body)return;
 const gen=epoch,rev=ticketRevision,key=JSON.stringify(body),button=$('ticketPreview');
 if(ticketPreviewCache?.key===key&&performance.now()-ticketPreviewCache.at<ticketPreviewTTL){
  paintTicketPreview(ticketPreviewCache.result);return;
 }
 if(ticketPreviewController)return;
 const controller=new AbortController();ticketPreviewController=controller;
 $('ticketResult').textContent='Checking read-only preview…';
 try{
  const result=await api('/api/workspace/orders/preview',body,controller.signal);
  if(gen!==epoch||rev!==ticketRevision||!$('orderTicket').open||ticketPreviewController!==controller)return;
  if(result.live_orders_enabled!==false||result.safety.execution_eligible!==false||result.symbol!==body.symbol||result.exchange!==body.exchange||
     result.side!==body.side||result.account_id!==body.account_id||(Object.values(body.protection).some(Boolean)&&!result.protection_preview)){
   throw Error('Unexpected preview response');}
  ticketPreviewCache={key,result,at:performance.now()};paintTicketPreview(result);
 }catch(e){if(gen===epoch&&rev===ticketRevision&&ticketPreviewController===controller)$('ticketResult').textContent=e.message;}
 finally{if(ticketPreviewController===controller){ticketPreviewController=null;if($('orderTicket').open)button.disabled=!ticketPreviewRequest();}}
}
function scheduleTicketPreview(){
 invalidateTicketPreview();$('ticketResult').replaceChildren();const asset=ticketScope?.kind||$('ticketKind').value;
 if(asset!=='cash')$('ticketResult').textContent='This instrument type needs a verified broker contract route. Cash fallback is blocked.';
 const body=ticketPreviewRequest();$('ticketPreview').disabled=!body;
 if(body)ticketPreviewTimer=setTimeout(fetchTicketPreview,180);
}
$('ticketForm').addEventListener('input',scheduleTicketPreview);
$('ticketForm').addEventListener('change',scheduleTicketPreview);
$('ticketForm').onsubmit=e=>{e.preventDefault();fetchTicketPreview();};
"""

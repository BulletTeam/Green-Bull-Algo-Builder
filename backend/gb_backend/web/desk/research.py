"""The authenticated research panel shares Instrument Home's chart renderer."""
from . import lab_dock, setup_scan_view, index_archive_replay, option_archive_replay, option_term_compare
SCAN_HTML = """
<section id="advancedScreener" class="research-card" aria-labelledby="scanHeading">
<h3 id="scanHeading">Advanced Screener · Reverse Market Search</h3><p>Stored daily observations only. Historical dates use acquisition-time cutoff; catalog membership and exchange sessions are not historically certified. Unknown evidence is not a match. No trading action.</p>
<div class="scan-controls"><label>Exchange<select id="scanExchange"><option>NSE</option><option>BSE</option></select></label><label>Timeframe<select id="scanTimeframe"><option value="daily">Daily</option><option value="weekly">Completed weeks</option></select></label><label>Explicit symbols (optional, comma-separated)<input id="scanSymbols" maxlength="2049" placeholder="RELIANCE, INFY"></label><label>Historical cutoff day (optional)<input type="date" id="scanDay"></label><label>Scan name<input id="scanName" maxlength="100" placeholder="Name this scan"></label></div>
<div class="scan-controls"><label>Observed behavior<select id="scanBehavior"><option value="trend">Rising trend: close above SMA20</option><option value="breakout">Break above previous 20-observation range</option><option value="momentum">RSI crosses above 50</option><option value="expansion">Close crosses above upper Bollinger Band</option><option value="pattern">Draw or upload price pattern</option></select></label><button id="scanBehaviorDraft" type="button">Load editable behavior draft</button></div><p>Behavior drafts are descriptive filters, not recommended trades. Review or edit every condition before running.</p><div id="scanFilters"></div><div class="scan-controls"><label>Scan tags (comma-separated)<input id="scanTags" maxlength="199" placeholder="Momentum, Swing"></label></div><fieldset id="scanColumns"><legend>Result columns</legend></fieldset><div class="scan-controls"><button id="scanRun" type="button">Run scan</button><button id="scanSave" type="button">Save scan revision</button><button id="scanReset" type="button">Reset filters</button><button id="scanLibraryRefresh" type="button">Refresh saved scans</button></div><p id="scanStatus" role="status"></p><div id="scanLibrary"></div>
<div class="scan-controls"><label>Result search<input id="scanSearch" maxlength="40"></label><label>State<select id="scanState"><option value="match">Matches</option><option value="all">All states</option><option value="unknown">Unknown</option><option value="no_match">No match</option></select></label><label>Sort<select id="scanSort"><option value="symbol">Symbol</option><option value="close">Close descending</option><option value="change_pct">Change descending</option><option value="volume">Volume descending</option></select></label><button id="scanCSV" type="button" disabled>Export displayed page CSV</button><button id="scanXLSX" type="button" disabled>Export displayed page Excel</button><button id="scanEvidence" type="button" disabled>Export exact page evidence</button><button id="scanPrevious" type="button" disabled>Previous catalog page</button><button id="scanNext" type="button" disabled>Next catalog page</button><button id="scanDatasetSave" type="button" disabled>Save selected rows to Workbench</button></div><p id="scanDatasetStatus" role="status"></p><div id="scanResults"></div><section><h4>Historical scan snapshots</h4><p>Select up to 366 calendar days. Each request evaluates at most seven cutoff days per catalog page. The same filter runs on data acquired before each cutoff. A match is not a trade or necessarily a new occurrence.</p><div class="scan-controls"><label>From cutoff day<input type="date" id="scanHistoryStart"></label><label>Through cutoff day<input type="date" id="scanHistoryEnd"></label><button id="scanHistoryRun" type="button">Run historical scan</button><button id="scanHistoryPrevious" type="button" disabled>Previous retained historical result</button><button id="scanHistoryNext" type="button" disabled>Next historical catalog page</button><button id="scanHistoryNextDates" type="button" disabled>Next date window</button><label>Historical result day<select id="scanHistoryDay"></select></label></div><p id="scanHistoryStatus" role="status"></p><div id="scanHistorySummary"></div><button id="scanHistoryEvidence" type="button" disabled>Export historical window evidence</button></section>
""" + setup_scan_view.HTML + """
</section>
"""
DETAIL_HTML = """<dialog id="labDetail"><h3 id="labDetailTitle">Movement calculation</h3><div id="labDetailBody"></div><button id="labDetailClose" type="button">Close calculation</button></dialog>""" + index_archive_replay.HTML + option_archive_replay.HTML

INSTRUMENT_ANALYSIS_HTML = """
<form id="labForm" class="instrument-research-controls"><label>Exchange<select id="labExchange"><option>NSE</option><option>BSE</option><option value="INDEX">Index-minute archive</option></select></label>
<label>Catalog symbol<input id="labSymbol" required maxlength="40" autocapitalize="characters"></label>
<label>Timeframe<select id="labTimeframe"><option value="daily">1D</option><option value="weekly">1W</option><option value="monthly">1M</option></select></label>
<label>Observations<select id="labWindow"><option>20</option><option>60</option><option selected>120</option></select></label>
<button>Run research</button></form><p id="labIndexHint" hidden>Index archive keys: N50, BN, FIN, SEN. The window covers calendar days ending at the last stored session.</p><p id="labStatus" role="status"></p>

<div class="instrument-research-terminal">
 <section class="instrument-research-price" aria-label="Stored price chart">
  <div id="labChart"></div><output id="labCursor"></output>
  <section id="labXray" aria-label="Market X-Ray" hidden></section>
 </section>
 <aside class="instrument-research-aside" aria-label="Research evidence">
  <!-- Quant Lab AI evidence slot -->
  <section class="instrument-research-tech" aria-label="Technical and research metrics">
   <h3>Technical &amp; research metrics</h3><div id="labPanels"></div>
  </section>
 </aside>
</div>
<section id="labEvidence" hidden class="research-card"><h3>Market Evidence Workbench</h3><p id="labEvidenceStatus" role="status"></p><div id="labEvidenceViews"></div><button id="labSave" type="button" disabled>Save exact research snapshot</button><button id="labExport" type="button" disabled>Export saved report (JSON)</button></section>
<section class="research-card"><h3>Instrument relationships</h3><p>Exact matched daily return intervals; no filled gaps, no causal inference.</p><form id="labCompareForm"><label>Left exchange<select id="labLeftExchange"><option>NSE</option><option>BSE</option></select></label><label>Left symbol<input id="labLeft" required maxlength="40"></label><label>Right exchange<select id="labRightExchange"><option>NSE</option><option>BSE</option></select></label><label>Right symbol<input id="labRight" required maxlength="40"></label><button>Compare observed returns</button></form><p id="labCompareStatus" role="status"></p><div id="labCompareResults"></div></section>
<section class="research-card"><h3>Private Research Library</h3><p>Immutable server-computed snapshots · private to your account · up to 100 reports.</p><button id="labLibraryRefresh" type="button">Refresh research library</button><label>Reopen retained minute checkpoint<input id="indexReplayImport" type="file" accept=".json,application/json"></label><label>Reopen retained option checkpoint<input id="optionReplayImport" type="file" accept=".json,application/json"></label><p id="labLibraryStatus" role="status"></p><div id="labLibrary"></div><h4>Explicit research sharing</h4><p>Recipient-bound read-only snapshots expire within 24 hours. Share only data you are permitted to redistribute; revocation prevents future access, not copies already viewed.</p><button id="labSharesRefresh" type="button">Refresh research shares</button><p id="labSharesStatus" role="status"></p><div id="labShares"></div></section>
"""

WORKSPACE_HTML = lab_dock.HTML
HTML = """
<div class="desk-panel" id="deskResearch" role="region" aria-labelledby="labHeading">
<header class="desk-panel-head"><h3 id="labHeading">Research Workspace</h3></header>
""" + WORKSPACE_HTML + "<h3>Standalone research and screener</h3>" + SCAN_HTML + (
    INSTRUMENT_ANALYSIS_HTML + DETAIL_HTML + "</div>"
)

SCAN_CSS = """
.scan-pattern-editor{min-width:0;max-width:100%;display:grid;gap:5px}.scan-pattern-editor textarea{width:100%;box-sizing:border-box}.scan-pattern-editor canvas{border:1px solid currentColor;max-width:100%}#advancedScreener{min-width:0;margin:10px 0}.scan-controls,.scan-condition{display:flex;gap:6px;flex-wrap:wrap;align-items:end}.scan-controls label,.scan-condition label{flex:1 1 7rem;min-width:0}.scan-controls input,.scan-controls select,.scan-condition input,.scan-condition select{width:100%;box-sizing:border-box}#scanColumns{display:flex;flex-wrap:wrap;gap:8px;min-width:0}#scanColumns label{display:inline-flex;align-items:center;gap:4px}#scanColumns input[type=checkbox]{width:auto;min-width:16px;min-height:16px}.scan-condition>.scan-controls{min-width:0;max-width:100%;flex:1 1 12rem}.scan-group{border:1px solid currentColor;border-radius:6px;padding:6px;margin:5px 0;min-width:0}.scan-condition{border-bottom:1px solid #64748b;padding:5px 0}.scan-condition button,.scan-group button{margin:2px}.scan-results-wrap{overflow:auto;max-height:24rem}#scanLibrary article{overflow-wrap:anywhere}#labDetail pre{white-space:pre-wrap;overflow-wrap:anywhere}#labDetail{max-width:min(90vw,40rem);max-height:80vh;overflow:auto}
"""

CSS = SCAN_CSS + """
#deskResearch{grid-column:1/-1;min-width:0}#labForm{display:flex;align-items:end;flex-wrap:wrap;gap:8px}
#labForm label{flex:1 1 8rem;min-width:0}#labForm input,#labForm select{width:100%;box-sizing:border-box}
#labPanels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,20rem),1fr));gap:8px;align-items:start}
#labPanels details{padding:10px;margin:0;min-width:0;overflow-wrap:anywhere}#labPanels summary{cursor:pointer;font-weight:600}
#labPanels .evidence-scroll{overflow:auto;max-height:22rem}#labPanels table{font-variant-numeric:tabular-nums}
#labPanels th,#labPanels td{padding:5px;text-align:left}#labChart svg{display:block;width:100%;max-height:16rem}#labChart .gb-chart-plot svg{max-height:none}

#t-quant-analysis .instrument-research-terminal{display:grid;min-width:0;grid-template-columns:minmax(0,1fr);gap:12px;align-items:start}
#t-quant-analysis .instrument-research-aside{min-width:0;display:grid;gap:10px}
#t-quant-analysis :is(.instrument-research-price,.instrument-research-ai,.instrument-research-tech){min-width:0;padding:8px;border:1px solid #294235;border-radius:6px;background:#0b1612}
#t-quant-analysis :is(.instrument-research-ai,.instrument-research-tech)>h3{margin:.2rem 0 .5rem}
#t-quant-analysis .instrument-research-controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin-bottom:8px}
#t-quant-analysis .instrument-research-controls>button{grid-column:1/-1}
#t-quant-analysis #labPanels{display:grid;grid-template-columns:minmax(0,1fr);gap:6px}
#t-quant-analysis #quantPopupEvidence{margin:.35rem 0;padding:.45rem}
#t-quant-analysis #quantPopupEvidence[hidden]{display:none}
#t-quant-analysis #labChart .gb-chart-plot{min-height:250px;min-width:0}
#t-quant-analysis #labCursor{overflow-wrap:anywhere;margin:.4rem 0 0}
#t-quant-analysis #labXray:not([hidden]){margin-top:.65rem}
@media (min-width:1000px){
 #t-quant-analysis .instrument-research-terminal{grid-template-columns:minmax(0, 2.35fr) minmax(18rem, 1fr)}
 #t-quant-analysis .instrument-research-controls{grid-template-columns:minmax(7rem,1fr) minmax(11rem,1.7fr) minmax(5rem,.65fr) minmax(6rem,.8fr) auto}
 #t-quant-analysis .instrument-research-controls>button{grid-column:auto}
 #t-quant-analysis #labChart .gb-chart-plot{min-height:360px}
}
#labCursor{display:block;margin-bottom:10px}#labStatus{overflow-wrap:anywhere}#labEvidenceViews,#labCompareResults,#labLibrary{min-width:0;overflow-wrap:anywhere}#labCompareForm{display:flex;flex-wrap:wrap;gap:8px;align-items:end}#labCompareForm label{flex:1 1 7rem;min-width:0}#labCompareForm input,#labCompareForm select{width:100%;box-sizing:border-box}#labEvidenceViews .evidence-scroll,#labCompareResults .evidence-scroll{overflow:auto;max-height:18rem}
"""

LAB_TABLE_JS = r"""
function labTable(panel,headers,rows){
 if(!rows.length)return;
 const table=node('table',''),head=table.createTHead().insertRow();
 for(const label of headers){const th=node('th',label);th.scope='col';head.append(th);}
 const body=table.createTBody();
 for(const values of rows){
  const row=body.insertRow();
  for(const value of values)row.insertCell().textContent=value??'Unavailable';
 }
 const scroll=node('div','');scroll.className='evidence-scroll';scroll.append(table);panel.append(scroll);
}
"""

# The same controls and evidence renderer are mounted in both shells.
SCAN_JS = r"""
const SCAN_FIELDS=['open','high','low','close','volume','last_observation_change_pct','change_5_observations_pct','change_20_observations_pct','sma20','sma50','rsi14','range20_high','range20_low','atr14','bollinger20_mid','bollinger20_upper','bollinger20_lower','return_volatility20_pct'];
const SCAN_DISPLAY=[['symbol','Symbol'],['state','State'],['exchange','Exchange'],['close','Close'],['change_pct','Change (%)'],['volume','Volume'],['day','Last observed day'],['fetched_at','Source acquired'],['matched_conditions','Matched leaf condition values']];
const SCAN_DEFAULT_COLUMNS=['symbol','state','close','change_pct','volume','day'];
let scanColumns=[...SCAN_DEFAULT_COLUMNS];
const SCAN_INDICATORS={rsi:{period:[14,2,60]},adx:{period:[14,2,60],smooth:[14,2,60]},bb_upper:{period:[20,2,60],width:[2,.1,5]},bb_mid:{period:[20,2,60],width:[2,.1,5]},bb_lower:{period:[20,2,60],width:[2,.1,5]},macd:{fast:[12,2,40],slow:[26,3,80],signal:[9,2,30]},macd_signal:{fast:[12,2,40],slow:[26,3,80],signal:[9,2,30]},macd_hist:{fast:[12,2,40],slow:[26,3,80],signal:[9,2,30]}};
const scanIndicator=v=>({indicator:v,params:Object.fromEntries(Object.entries(SCAN_INDICATORS[v]).map(([k,p])=>[k,p[0]])),offset:0});
const SCAN_MATH=[['add','+'],['subtract','−'],['multiply','×'],['divide','÷']];
const SCAN_OPS=[['gt','>'],['gte','≥'],['lt','<'],['lte','≤'],['eq','='],['cross_above','Crosses above'],['cross_below','Crosses below']];
let scanRevision=0,scanLibraryRev=0,scanPage=null,scanSaved=null,scanSavedCriteria=null,scanBusy=false;
// Keep the server-normalized immutable saved criteria separate from the raw editor signature.
let scanSavedCanonical=null;
const scanSavedRequestPins=new WeakMap(),SCAN_SAVED_SCOPE_PIN=Symbol('exact saved criteria pin');
let scanHistory=null,scanHistoryRev=0,scanPageRequest=null,scanHistoryRequest=null,scanHistoryBusy=false;
let scanTimelineOpen=null;
let scanCatalogOpen=null;
function scanTimelineReset(){if(scanTimelineOpen||scanCatalogOpen){scanTimelineOpen=null;scanCatalogOpen=null;if($('labDetail').open)$('labDetail').close();}}
const SCAN_HISTORY_PREVIOUS_LIMIT=8;let scanHistoryPrevious=[],scanHistoryEpoch=null,scanHistoryRangeStart=null,scanHistoryRangeEnd=null,scanHistoryWindowStart=null,scanHistoryCursor=null;
let scanDatasetSelected=new Set(),scanDatasetCursor=null,scanDatasetBusy=false;
let scanDatasetCarry=null,scanDatasetOfferSerial=0;
const SCAN_PREVIOUS_PAGE_LIMIT=32;let scanPreviousPages=[],scanPageEpoch=null;
function scanDatasetReset(){scanDatasetOfferSerial++;scanDatasetSelected.clear();scanDatasetCursor=null;scanDatasetBusy=false;$('scanDatasetSave').disabled=true;$('scanDatasetStatus').textContent='';}
function scanDatasetReady(){return scanPageRequest!==null&&!!scanPage&&!scanPage.cutoff_day&&/^[a-f0-9]{64}$/.test(scanPage.evidence_sha256||'');}
function scanDatasetRefresh(){ $('scanDatasetSave').disabled=scanDatasetBusy||!scanDatasetReady()||!scanDatasetSelected.size;$('scanDatasetStatus').textContent=scanDatasetSelected.size?scanDatasetSelected.size+' selected exact rows (maximum 12)':''; }

function scanHistoryResetPrevious(){scanHistoryPrevious=[];scanHistoryEpoch=null;scanHistoryRangeStart=scanHistoryRangeEnd=scanHistoryWindowStart=scanHistoryCursor=null;$('scanHistoryPrevious').disabled=true;}
function clearScanHistory(){
 scanTimelineReset();scanHistoryResetPrevious();scanHistoryRev++;scanHistoryRequest=null;scanHistoryBusy=false;$('scanHistoryEvidence').disabled=true;$('scanRun').disabled=scanBusy;
 if(scanHistory?.days.includes(scanPage)){$('scanXLSX').disabled=true;$('scanEvidence').disabled=true;scanPage=null;$('scanResults').replaceChildren();$('scanStatus').textContent='';$('scanCSV').disabled=true;$('scanNext').disabled=true;}
 scanHistory=null;$('scanHistoryRun').disabled=false;$('scanHistoryNext').disabled=true;$('scanHistoryNextDates').disabled=true;$('scanHistoryDay').replaceChildren();$('scanHistorySummary').replaceChildren();$('scanHistoryStatus').textContent='';
}
const scanCondition=()=>({left:{field:'close',offset:0},op:'gt',right:{number:'100'}});
const scanDefault=()=>({group:'all',children:[scanCondition()]});
let scanTree=scanDefault();
function scanSelect(options,value,change){
 const e=node('select','');for(const [v,l] of options)e.append(new Option(l,v));e.value=value;e.onchange=()=>change(e.value);return e;
}
function scanLabel(label,control){const e=node('label',label);control.setAttribute('aria-label',label);e.append(control);return e;}
function scanButton(label,callback){const e=node('button',label);e.type='button';e.onclick=callback;return e;}
function invalidateScan(){clearScanHistory();scanDatasetReset();scanResetPreviousPages();scanRevision++;$('scanXLSX').disabled=true;$('scanEvidence').disabled=true;scanPage=null;scanPageRequest=null;scanSaved=null;scanSavedCriteria=null;scanSavedCanonical=null;scanBusy=false;$('scanResults').replaceChildren();$('scanNext').disabled=true;$('scanCSV').disabled=true;$('scanRun').disabled=false;$('scanSave').disabled=false;$('scanStatus').textContent='';}
function editScan(){invalidateScan();renderScanFilters();}
function scanOperand(parent,key,label,depth=0){
 const value=parent[key],host=node('div','');host.className='scan-controls';
 const choices=[['number','Number'],['pattern','Pattern shape distance (0–1)'],...SCAN_FIELDS.map(x=>[x,x.replaceAll('_',' ')]),...Object.keys(SCAN_INDICATORS).map(x=>['indicator:'+x,x.toUpperCase().replaceAll('_',' ')+' (configurable)'])];
 if(depth<2)choices.push(['expression','Arithmetic expression']);
 host.append(scanLabel(label,scanSelect(choices,value.math?'expression':value.pattern?'pattern':value.indicator?'indicator:'+value.indicator:value.field||'number',v=>{
  parent[key]=v==='expression'?{math:'add',left:structuredClone(value),right:{number:'0'}}:v==='number'?{number:'0'}:v==='pattern'?{pattern:[],offset:0}:v.startsWith('indicator:')?scanIndicator(v.slice(10)):{field:v,offset:0};editScan();
 })));
 if('math' in value){
  const box=node('div','');box.className='scan-controls';
  box.append(scanOperand(value,'left','Left arithmetic operand',depth+1),scanLabel('Arithmetic operator',scanSelect(SCAN_MATH,value.math,v=>{value.math=v;invalidateScan();})),scanOperand(value,'right','Right arithmetic operand',depth+1));host.append(box);
 }else if('pattern' in value){
  host.append(scanPatternEditor(value));
 }else if('number' in value){
  const input=node('input','');input.type='number';input.step='any';input.value=value.number;input.oninput=()=>{value.number=input.value;invalidateScan();};
  host.append(scanLabel('Value',input));
 }else{
  const input=node('input','');input.type='number';input.min='0';input.max='10';input.step='1';input.value=String(value.offset);input.oninput=()=>{value.offset=input.value===''?-1:Number(input.value);invalidateScan();};
  host.append(scanLabel('Observation offset',input));
  if(value.indicator)for(const [k,limits] of Object.entries(SCAN_INDICATORS[value.indicator])){const n=node('input','');n.type='number';n.min=String(limits[1]);n.max=String(limits[2]);n.step=k==='width'?'any':'1';n.value=String(value.params[k]);n.oninput=()=>{value.params[k]=n.value===''?null:Number(n.value);invalidateScan();};host.append(scanLabel(k+' ('+value.indicator+')',n));}
 }return host;
}

function scanPatternEditor(value){
 const box=node('div','');box.className='scan-pattern-editor';
 box.append(node('p','Shape distance: independently scale the query and the latest equal-length close window to 0–1; mean absolute distance. Lower is closer. Use ≤ an explicit threshold (e.g. 0.1). Equal stored observations, not equal verified sessions; not prediction or execution.'));
 const status=node('p','4–60 numeric points required; upload a JSON array of numbers or draw a left-to-right shape.');
 status.setAttribute('role','status');
 const input=node('textarea','');input.maxLength=4096;input.value=value.pattern.join(', ');input.rows=3;
 const offset=node('input','');offset.type='number';offset.min='0';offset.max='10';offset.step='1';offset.value=String(value.offset);
 offset.oninput=()=>{value.offset=offset.value===''?-1:Number(offset.value);invalidateScan();};
 const canvas=node('canvas','');canvas.width=300;canvas.height=120;canvas.style.width='100%';canvas.style.maxWidth='300px';canvas.style.touchAction='none';
 canvas.setAttribute('aria-label','Draw pattern left to right; alternatively enter numeric values');
 const ctx=canvas.getContext('2d');
 function render(points){
  if(!ctx)return;
  ctx.clearRect(0,0,canvas.width,canvas.height);if(points.length<2)return;
  const lo=Math.min(...points),hi=Math.max(...points);ctx.strokeStyle='#35d399';ctx.lineWidth=2;ctx.beginPath();
  points.forEach((p,i)=>{const x=2+i*(canvas.width-4)/(points.length-1),y=hi===lo?canvas.height/2:2+(hi-p)*(canvas.height-4)/(hi-lo);if(i)ctx.lineTo(x,y);else ctx.moveTo(x,y);});ctx.stroke();
 }
 function apply(points,origin){
  if(!Array.isArray(points)||points.length<4||points.length>60||points.some(x=>!['number','string'].includes(typeof x)||!/^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/.test(String(x).trim())||String(x).length>48||!Number.isFinite(Number(x))||Math.abs(Number(x))>1e12||(Number(x)!==0&&Math.abs(Number(x))<1e-12))){
   value.pattern=[];render([]);invalidateScan();status.textContent='Invalid pattern. Enter 4–60 finite numeric points within ±1e12.';return false;
  }
  value.pattern=points.map(x=>String(x).trim());input.value=value.pattern.join(', ');render(value.pattern.map(Number));invalidateScan();status.textContent=origin+' · '+points.length+' points; review threshold and run scan.';return true;
 }
 input.oninput=()=>apply(input.value.split(',').map(s=>s.trim()),'Numeric query');
 const file=node('input','');file.type='file';file.accept='.json,application/json';
 file.onchange=async()=>{
  const f=file.files?.[0],generation=scanRevision;file.value='';if(!f)return;
  if(f.size<1||f.size>8192){value.pattern=[];input.value='';render([]);invalidateScan();status.textContent='JSON file must be 1–8192 bytes; no pattern loaded.';return;}
  try{const points=JSON.parse(await f.text());if(generation!==scanRevision||!box.isConnected)return;
   if(!Array.isArray(points)||points.some(p=>typeof p!=='number'))throw Error('JSON array of numbers required');apply(points,'Uploaded JSON query');
  }catch(e){if(generation===scanRevision&&box.isConnected){value.pattern=[];input.value='';render([]);invalidateScan();status.textContent='Invalid JSON sequence; no pattern loaded.';}}
 };
 let stroke=null,pointer=null;
 const position=e=>{const r=canvas.getBoundingClientRect();return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,1-(e.clientY-r.top)/r.height))};};
 function collect(e){const p=position(e);if(!stroke.length||p.x>stroke.at(-1).x+.002){if(stroke.length<501)stroke.push(p);}render(stroke.map(p=>p.y));}
 canvas.onpointerdown=e=>{if(pointer!==null)return;pointer=e.pointerId;stroke=[];canvas.setPointerCapture(pointer);collect(e);};
 canvas.onpointermove=e=>{if(e.pointerId===pointer)collect(e);};
 canvas.onpointercancel=e=>{if(e.pointerId!==pointer)return;stroke=null;pointer=null;render(value.pattern.map(Number));};
 canvas.onpointerup=e=>{
  if(e.pointerId!==pointer)return;collect(e);pointer=null;const samples=stroke;stroke=null;
  if(samples.length<3||samples.at(-1).x-samples[0].x<.15){status.textContent='Draw a longer left-to-right shape.';render(value.pattern.map(Number));return;}
  const first=samples[0].x,span=samples.at(-1).x-first,points=[];let j=0;
  for(let i=0;i<20;i++){const x=first+span*i/19;while(j+1<samples.length-1&&samples[j+1].x<x)j++;const a=samples[j],b=samples[j+1];points.push(Number((a.y+(b.y-a.y)*(x-a.x)/(b.x-a.x)).toFixed(6)));}
  apply(points,'Drawn query resampled to 20 equal positions');
 };
 render(value.pattern.map(Number));box.append(scanLabel('Numeric pattern (comma-separated)',input),scanLabel('Upload numeric JSON pattern',file),canvas,status,scanLabel('Observation offset',offset));return box;
}
function renderScanFilters(){
 const host=$('scanFilters');host.replaceChildren();
 function render(tree,parent,index,depth){
  const group='group' in tree,e=node('div','');e.className=group?'scan-group':'scan-condition';
  if(group){
   e.append(scanLabel('Match',scanSelect([['all','ALL (AND)'],['any','ANY (OR)']],tree.group,v=>{tree.group=v;invalidateScan();})));
   tree.children.forEach((x,i)=>e.append(render(x,tree,i,depth+1)));
   if(tree.children.length<12&&depth<3){
    e.append(scanButton('Add condition',()=>{tree.children.push(scanCondition());editScan();}));
    if(depth<2)e.append(scanButton('Add group',()=>{tree.children.push(scanDefault());editScan();}));
   }
  }else{
   e.append(scanOperand(tree,'left','Left operand'),scanLabel('Operator',scanSelect(SCAN_OPS,tree.op,v=>{tree.op=v;invalidateScan();})),scanOperand(tree,'right','Right operand'));
   if(parent){e.append(scanButton(tree.enabled===false?'Enable condition':'Disable condition',()=>{if(tree.enabled===false)delete tree.enabled;else tree.enabled=false;editScan();}));if(tree.enabled===false)e.append(node('strong','Disabled · excluded from matching'));}
  }
  if(parent){
   if(!group&&parent.children.length<12)e.append(scanButton('Clone',()=>{parent.children.splice(index+1,0,structuredClone(tree));editScan();}));
   if(parent.children.length>1)e.append(scanButton('Remove',()=>{parent.children.splice(index,1);editScan();}));
  }return e;
 }
 host.append(render(scanTree,null,0,0));
}
function scanView(){return {tags:$('scanTags').value.split(',').map(t=>t.trim()).filter(Boolean),columns:[...scanColumns],sort:$('scanSort').value,state:$('scanState').value};}
function renderScanColumns(){
 const host=$('scanColumns');host.replaceChildren(node('legend','Result columns'));
 for(const [key,label] of SCAN_DISPLAY){const input=node('input','');input.type='checkbox';input.checked=scanColumns.includes(key);input.disabled=key==='symbol'||key==='state';
  input.onchange=()=>{scanColumns=SCAN_DISPLAY.map(x=>x[0]).filter(x=>x===key?input.checked:scanColumns.includes(x));renderScanResults();};
  const wrap=scanLabel(label,input);wrap.style.marginInlineEnd='0.7rem';host.append(wrap);}
}
function setScanView(view){
 scanColumns=[...(view?.columns??SCAN_DEFAULT_COLUMNS)];$('scanTags').value=(view?.tags??[]).join(', ');$('scanSort').value=view?.sort??'symbol';$('scanState').value=view?.state??'match';renderScanColumns();
}
function scanCriteria(){return {exchange:$('scanExchange').value,as_of:$('scanDay').value||null,filters:structuredClone(scanTree),view:scanView(),timeframe:$('scanTimeframe').value,symbols:$('scanSymbols').value.toUpperCase().split(',').map(x=>x.trim()).filter(Boolean)};}
// A loaded/saved revision is reusable only while the complete visible criteria
// remain unchanged. Display-only interactions keep the current page, but a new
// run must use the edited draft. Continuation callers retain their pinned request.
function scanRequest(){
 const criteria=scanCriteria(),saved=scanSaved&&scanSavedCriteria===JSON.stringify(criteria);
 const request={criteria:saved?null:criteria,scan_id:saved?scanSaved:null};
 if(saved&&scanSavedCanonical?.ownerEpoch===epoch&&scanSavedCanonical.scan_id===scanSaved)
  scanSavedRequestPins.set(request,scanSavedCanonical);
 return request;
}
function duplicateScanName(name,items){
 const used=new Set(items.map(item=>item.name));
 let i=1,result;
 do{
  const suffix=i===1?' copy':' copy '+i;
  // Reserve room for the suffix before truncating. Never cut a surrogate pair.
  result=name.slice(0,100-suffix.length).replace(/[\uD800-\uDBFF]$/,'').trimEnd()+suffix;
  i++;
 }while(used.has(result));
 return result;
}

function setScanScope(criteria){$('scanExchange').value=criteria.exchange;$('scanDay').value=criteria.as_of||'';$('scanTimeframe').value=criteria.timeframe||'daily';$('scanSymbols').value=(criteria.symbols||[]).join(', ');}
function clearScan(){
 scanDatasetCarry=null;invalidateScan();scanLibraryRev++;scanTree=scanDefault();setScanScope({exchange:'NSE'});$('scanHistoryStart').value='';$('scanHistoryEnd').value='';$('scanName').value='';$('scanSearch').value='';setScanView(null);$('scanLibrary').replaceChildren();$('scanLibraryRefresh').disabled=false;renderScanFilters();
}
// Retained counts and prices can be exact decimal strings beyond the safe
// Number integer/precision boundary. Compare the lexical decimal magnitude,
// not a rounded JS float. No value in the sealed response is changed.
function scanNumericKey(value){
 if(typeof value==='number'){
  if(!Number.isFinite(value)||(Number.isInteger(value)&&!Number.isSafeInteger(value)))return null;
  value=String(value);
 }
 if(typeof value!=='string'||value.length>128)return null;
 const m=/^([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([+-]?\d{1,4}))?$/.exec(value);
 if(!m)return null;
 const exponent=Number(m[5]||0);if(Math.abs(exponent)>1000)return null;
 const whole=m[2]||'',fraction=m[3]??m[4]??'',all=whole+fraction;
 const digits=all.replace(/^0+/,'');
 if(!digits)return {sign:0,scale:0,digits:''};
 return {sign:m[1]==='-'?-1:1,scale:whole.length+exponent-(all.length-digits.length),digits:digits.replace(/0+$/,'')};
}
function scanNumericDescending(a,b){
 if(a===null||b===null)return a===null?(b===null?0:1):-1;
 if(a.sign!==b.sign)return b.sign-a.sign;
 if(!a.sign)return 0;
 const magnitude=b.scale-a.scale||(a.digits===b.digits?0:a.digits<b.digits?1:-1);
 return a.sign*magnitude;
}
function visibleScanRows(){
 if(!scanPage)return [];
 const query=$('scanSearch').value.trim().toUpperCase(),state=$('scanState').value,sort=$('scanSort').value;
 return scanPage.items.filter(r=>(state==='all'||r.state===state)&&r.symbol.includes(query)).sort((a,b)=>{
  if(sort==='symbol')return a.symbol.localeCompare(b.symbol);
  return scanNumericDescending(scanNumericKey(a[sort]),scanNumericKey(b[sort]))||a.symbol.localeCompare(b.symbol);
 });
}
function scanOperandText(value){if(!value)return 'Unavailable';if('number' in value)return value.number;if('pattern' in value)return 'Min-max mean absolute shape distance ('+value.pattern.length+' points, offset '+value.offset+'): '+value.pattern.join(', ');if('field' in value)return value.field+' ['+value.offset+']';if('indicator' in value)return value.indicator+' '+JSON.stringify(value.params)+' ['+value.offset+']';return '('+scanOperandText(value.left)+' '+(SCAN_MATH.find(x=>x[0]===value.math)?.[1]??'?')+' '+scanOperandText(value.right)+')';}
// This optional display-only column uses the same sealed leaf operands as the
// Conditions detail, never recalculating a match or converting decimal strings
// to Number. In a nested group a matched leaf is not the overall scan state.
function scanDisplayedValue(row,key){
 if(key!=='matched_conditions')return row[key];
 if(!Array.isArray(row.conditions)||!row.conditions.length)return 'Unavailable';
 if(row.conditions.some(c=>!c||typeof c!=='object'||(c.disabled!==true&&![true,false,null].includes(c.matched))))return 'Unavailable — incomplete matched leaf evidence';
 const enabled=row.conditions.filter(c=>c.disabled!==true);
 const matched=enabled.filter(c=>c.matched===true);
 if(!matched.length)return enabled.some(c=>c.matched===null)?'No matched leaf values; unknown conditions remain':'No matched leaf values';
 try{
  const decimal=x=>typeof x==='string'&&/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(x);
  const values=matched.map(c=>{
   if(!Array.isArray(c.path)||c.path.some(i=>!Number.isSafeInteger(i)||i<0)||!decimal(c.left)||!decimal(c.right)||
      !c.left_operand||typeof c.left_operand!=='object'||!c.right_operand||typeof c.right_operand!=='object'||
      !['gt','gte','lt','lte','eq','cross_above','cross_below'].includes(c.op))throw Error('Incomplete matched leaf evidence');
   const cross=c.op==='cross_above'||c.op==='cross_below';
   if(cross&&(!decimal(c.previous_left)||!decimal(c.previous_right)))throw Error('Incomplete crossing evidence');
   return 'Rule '+(c.path.length?c.path.join('.'):'root')+': '+scanOperandText(c.left_operand)+' = '+c.left+' · '+c.op+' · '+scanOperandText(c.right_operand)+' = '+c.right+
     (cross?' (prior operands '+c.previous_left+' / '+c.previous_right+')':'');
  });
  return values.join(' | ');
 }catch(_){return 'Unavailable — incomplete matched leaf evidence';}
}
function scanRowCurrent(page,r,ownerEpoch){
 return ownerEpoch===epoch&&page===scanPage&&Array.isArray(page?.items)&&page.items.includes(r)&&
    (page.cutoff_day?scanHistoryEpoch===epoch&&scanHistory?.days.includes(page):scanPageEpoch===epoch);
}
function renderScanConditions(page,r,ownerEpoch){
 if(!scanRowCurrent(page,r,ownerEpoch))return false;
 scanTimelineReset();return renderScanConditionContent(page,r,false);
}
function renderScanConditionContent(page,r,earlier){
   $('labDetailTitle').textContent=r.exchange+' '+r.symbol+' · '+r.state+(page.cutoff_day?' · retained cutoff '+page.cutoff_day:'');
   const d=$('labDetailBody');d.replaceChildren(node('p','Source acquired: '+(r.fetched_at||'Unavailable')+' · Observations '+r.observations),node('p','Observation input SHA-256: '+(r.observation_sha256||'Unavailable')));
   if(earlier==='catalog')d.append(node('p','Exact retained catalog page SHA-256 '+page.evidence_sha256+'; the active Scanner page is unchanged. Not a new query.'));
   else if(earlier)d.append(node('p','Earlier compatible retained window only. The active Scanner page is unchanged; not a new query.'));
   if(page.cutoff_day)d.append(node('p','Historical cutoff '+page.cutoff_day+' · page SHA-256 '+page.evidence_sha256+' · exact retained row only; no current observation substituted.'));
   labTable(d,['Condition path','Left expression','Left value','Operator','Right expression','Right value','Prior left','Prior right','Result'],r.conditions.map(x=>[x.path.join('.'),scanOperandText(x.left_operand),x.left,x.op,scanOperandText(x.right_operand),x.right,x.previous_left,x.previous_right,x.disabled?'Disabled':x.matched===null?'Unknown':x.matched?'Match':'No match']));
   const patternWindows=r.conditions.flatMap(x=>(x.pattern_windows||[]).map(p=>[x.path.join('.'),p.path.join('.'),p.method,p.requested_observations,p.available_observations,p.first_day,p.last_day,p.candidate_sha256]));
   if(patternWindows.length)labTable(d,['Condition','Operand','Distance method','Query points','Candidate points','First observed','Last observed','Candidate input SHA-256'],patternWindows);
   if(r.transition){d.append(node('p','Adjacent cutoff: '+r.transition.state.replaceAll('_',' ')+' · prior state '+r.transition.prior_state+' · prior observation '+(r.transition.prior_observation_day||'Unavailable')));labTable(d,['Prior condition path','Prior left','Prior right','Prior result'],r.transition.prior_conditions.map(x=>[x.path.join('.'),x.left,x.right,x.disabled?'Disabled':x.matched===null?'Unknown':x.matched?'Match':'No match']));}
   if(!$('labDetail').open)$('labDetail').showModal();

 return true;
}
// These are references to already reviewed receipt objects; there is no
// fetching, extrapolation, relabelled current chart or cross-page lookup.
function scanTimelineFor(history,page,row){
 if(!history||!Array.isArray(history.days)||history.days.length<1||history.days.length>7||
    !history.days.includes(page)||!Array.isArray(page?.items)||!page.items.includes(row)||!SCAN_RECEIPT_HASH.test(history.evidence_sha256??''))return null;
 const entries=[];let prior='';
 for(const d of history.days){
  if(!SCAN_RECEIPT_HASH.test(d.evidence_sha256??'')||typeof d.cutoff_day!=='string'||d.cutoff_day<=prior||!Array.isArray(d.items))return null;
  const matched=d.items.filter(x=>x&&x.instrument_id===row.instrument_id);
  if(matched.length!==1||matched[0].symbol!==row.symbol||matched[0].exchange!==row.exchange||
     !SCAN_RECEIPT_HASH.test(matched[0].observation_sha256??'')||
     !['match','no_match','unknown'].includes(matched[0].state))return null;
  entries.push({page:d,row:matched[0]});prior=d.cutoff_day;
 }
 return entries;
}
function scanTimelineCurrent(witness){
 return witness===scanTimelineOpen&&witness.ownerEpoch===epoch&&witness.history===scanHistory&&
    witness.revision===scanHistoryRev&&witness.request===scanHistoryRequest&&witness.cursor===scanHistoryCursor&&
    scanHistoryEpoch===epoch&&scanRowCurrent(witness.anchorPage,witness.anchorRow,witness.ownerEpoch);
}
function scanTimelineSelect(witness,entry){
 if(!witness||!scanTimelineCurrent(witness)||!witness.entries.includes(entry))return false;
 $('scanHistoryDay').value=entry.page.cutoff_day;
 showScanHistoryDay();
 return scanPage===entry.page&&renderScanConditions(entry.page,entry.row,witness.ownerEpoch);
}
// Explicit optional prior windows. Same exact catalog identity vector and
// cursor, same retained owner/request/range; no fetch or cross-page stitching.
function scanTimelinePriorEntries(witness){
 const result={entries:[],conflicts:[],excluded:0,compatible:0};
 if(!scanTimelineCurrent(witness))return result;
 const anchor=witness.anchorPage,history=witness.history;
 const vector=page=>Array.isArray(page?.items)?JSON.stringify(page.items.map(x=>[x.instrument_id,x.symbol,x.exchange])):null;
 const expected=vector(anchor),dates=new Map(),conflict=new Set();
 for(const retained of scanHistoryPrevious.slice(-SCAN_HISTORY_PREVIOUS_LIMIT)){
  const h=retained.history;
  if(!h||retained.epoch!==epoch||retained.request!==witness.request||retained.start!==scanHistoryRangeStart||
     retained.end!==scanHistoryRangeEnd||retained.cursor!==witness.cursor||h.criteria_sha256!==history.criteria_sha256||
     h.range_end!==history.range_end||h.next!==history.next||retained.windowStart!==h.window_start||
     h.window_end>=history.window_start||!Array.isArray(h.days)||!h.days.length||!expected||
     h.days.some(p=>vector(p)!==expected||p.next!==anchor.next)){
   result.excluded++;continue;
  }
  const first=h.days[0],found=first.items.filter(x=>x.instrument_id===witness.anchorRow.instrument_id);
  const exact=found.length===1?scanTimelineFor(h,first,found[0]):null;
  if(!exact||exact[0].row.symbol!==witness.anchorRow.symbol||exact[0].row.exchange!==witness.anchorRow.exchange){
   result.excluded++;continue;
  }
  result.compatible++;
  for(const entry of exact){
   const date=entry.page.cutoff_day;
   if(date<scanHistoryRangeStart||date>=history.window_start||conflict.has(date))continue;
   const old=dates.get(date);
   if(old&&(old.page.evidence_sha256!==entry.page.evidence_sha256||JSON.stringify(old.row)!==JSON.stringify(entry.row))){dates.delete(date);conflict.add(date);continue;}
   if(!old)dates.set(date,{...entry,retained});
  }
 }
 result.entries=[...dates.values()].sort((a,b)=>a.page.cutoff_day.localeCompare(b.page.cutoff_day));
 result.conflicts=[...conflict].sort();
 return result;
}
function scanTimelineSelectPrior(witness,entry){
 if(!scanTimelineCurrent(witness)||!witness.priorEntries?.includes(entry))return false;
 const fresh=scanTimelinePriorEntries(witness);
 if(!fresh.entries.some(x=>x.retained===entry.retained&&x.page===entry.page&&x.row===entry.row))return false;
 scanTimelineReset();return renderScanConditionContent(entry.page,entry.row,true);
}
function scanTimelineIncludePrior(witness,host){
 if(!scanTimelineCurrent(witness))return false;
 const prior=scanTimelinePriorEntries(witness);witness.priorEntries=prior.entries;
 host.replaceChildren(node('p',prior.entries.length+' earlier retained cutoff dates from '+prior.compatible+' compatible cached windows. '+prior.excluded+' incompatible windows excluded. Different windows were acquired separately (not atomic); missing dates are not filled. Maximum 63 retained cutoff dates including the current window, not full requested-range or universe coverage.'));
 if(prior.conflicts.length)host.append(node('p','Conflicting retained cutoff evidence withheld: '+prior.conflicts.join(', ')));
 if(!prior.entries.length)return true;
 labTable(host,['Earlier cutoff','Retained window','State','Transition','Observed day','Source acquired','Close','Change (%)','Volume','Observations','Observation SHA-256','Page SHA-256'],
   prior.entries.map(({page:p,row:r,retained})=>[p.cutoff_day,retained.history.window_start+' to '+retained.history.window_end,r.state.replaceAll('_',' '),r.transition?.state?.replaceAll('_',' ')||'unknown',
      r.day,r.fetched_at,r.close,r.change_pct,r.volume,r.observations,r.observation_sha256,p.evidence_sha256]));
 const buttons=node('div','');buttons.className='scan-controls';buttons.setAttribute('aria-label','Inspect earlier retained cutoff conditions without changing current page');
 for(const entry of prior.entries)buttons.append(scanButton(entry.page.cutoff_day+' · '+entry.row.state.replaceAll('_',' '),()=>scanTimelineSelectPrior(witness,entry)));
 host.append(buttons);return true;
}
function renderScanTimeline(page,row,ownerEpoch){
 if(!page.cutoff_day||!scanRowCurrent(page,row,ownerEpoch))return false;
 const entries=scanTimelineFor(scanHistory,page,row);
 if(!entries)return false;
 scanTimelineReset();
 const witness={ownerEpoch,history:scanHistory,revision:scanHistoryRev,request:scanHistoryRequest,cursor:scanHistoryCursor,anchorPage:page,anchorRow:row,entries};
 scanTimelineOpen=witness;
 $('labDetailTitle').textContent=row.exchange+' '+row.symbol+' · retained cutoff history';
 const d=$('labDetailBody');
 d.replaceChildren(node('p','Exactly this retained catalog page and date window '+scanHistory.window_start+' to '+scanHistory.window_end+'. Not a new market query, trade or fresh signal.'),
   node('p','History receipt SHA-256 '+scanHistory.evidence_sha256));
 labTable(d,['Cutoff','State','Transition','Observed day','Source acquired','Close','Change (%)','Volume','Observations','Observation SHA-256','Page SHA-256'],
   entries.map(({page:p,row:r})=>[p.cutoff_day,r.state.replaceAll('_',' '),r.transition?.state?.replaceAll('_',' ')||'unknown',
      r.day,r.fetched_at,r.close,r.change_pct,r.volume,r.observations,r.observation_sha256,p.evidence_sha256]));
 const actions=node('div','');actions.className='scan-controls';
 actions.setAttribute('aria-label','Open exact retained instrument conditions by cutoff');
 for(const entry of entries)actions.append(scanButton(entry.page.cutoff_day+' · '+entry.row.state.replaceAll('_',' '),()=>scanTimelineSelect(witness,entry)));
 d.append(actions);
 const earlier=node('section','');
 d.append(scanButton('Include compatible earlier retained windows',()=>scanTimelineIncludePrior(witness,earlier)),earlier);
 if(!$('labDetail').open)$('labDetail').showModal();
 return true;
}
// Search only exact retained receipts for the active scan and cutoff.
const SCAN_CATALOG_LOCAL_PAGE=50;
function scanCatalogCurrent(w){
 if(!w||w!==scanCatalogOpen||w.ownerEpoch!==epoch||w.anchor!==scanPage)return false;
 if(w.historical)return w.history===scanHistory&&scanHistoryEpoch===epoch&&w.revision===scanHistoryRev&&
   w.request===scanHistoryRequest&&w.cursor===scanHistoryCursor&&w.cutoff===scanPage.cutoff_day&&
   w.start===scanHistoryRangeStart&&w.end===scanHistoryRangeEnd;
 return scanPageEpoch===epoch&&w.revision===scanRevision&&w.request===scanPageRequest&&w.cursor===scanDatasetCursor;
}
function scanCatalogRows(w){
 const result={entries:[],pages:0,excluded:0,conflictingCursors:0,withheldRows:0,openLinks:0,firstPageRetained:false};
 if(!scanCatalogCurrent(w))return result;
 const anchor=w.anchor,expected=anchor.criteria,candidates=[{page:anchor,cursor:w.cursor}];
 if(w.historical){
  for(const cached of scanHistoryPrevious.slice(-SCAN_HISTORY_PREVIOUS_LIMIT)){
   const h=cached.history;
   if(cached.epoch!==epoch||cached.request!==w.request||cached.start!==w.start||cached.end!==w.end||
      !h||h.criteria_sha256!==w.history.criteria_sha256||h.range_end!==w.end||!Array.isArray(h.days)){
    result.excluded++;continue;
   }
   const pages=h.days.filter(p=>p.cutoff_day===w.cutoff);
   if(pages.length!==1){result.excluded++;continue;}
   candidates.push({page:pages[0],cursor:cached.cursor});
  }
 }else for(const cached of scanPreviousPages.slice(-SCAN_PREVIOUS_PAGE_LIMIT)){
  if(cached.epoch!==epoch||cached.request!==w.request){result.excluded++;continue;}
  candidates.push({page:cached.page,cursor:cached.cursor});
 }
 const byCursor=new Map(),conflicts=new Set();
 for(const entry of candidates){
  const p=entry.page,key=entry.cursor;
  if(!p||p.criteria_sha256!==anchor.criteria_sha256||p.source!==anchor.source||p.timeframe!==anchor.timeframe||
     p.as_of_cutoff_exclusive!==anchor.as_of_cutoff_exclusive||(p.cutoff_day??null)!==w.cutoff||
     !scanPageReceiptMatches(p,expected,key,expected.as_of??null)){result.excluded++;continue;}
  if(conflicts.has(key))continue;
  const previous=byCursor.get(key);
  if(previous&&(previous.page.evidence_sha256!==p.evidence_sha256||JSON.stringify(previous.page.items)!==JSON.stringify(p.items))){
   byCursor.delete(key);conflicts.add(key);continue;
  }
  if(!previous)byCursor.set(key,entry);
 }
 result.conflictingCursors=conflicts.size;result.pages=byCursor.size;result.firstPageRetained=byCursor.has(null);
 const rows=[],identities=new Map(),symbols=new Map(),withheld=new Set();
 for(const [cursor,entry] of byCursor){
  if(entry.page.next!==null&&!byCursor.has(entry.page.next))result.openLinks++;
  for(const row of entry.page.items){
   const selected={page:entry.page,cursor,row},key=row.exchange+':'+row.symbol;
   if(identities.has(row.instrument_id)){withheld.add(identities.get(row.instrument_id));withheld.add(selected);}
   if(symbols.has(key)){withheld.add(symbols.get(key));withheld.add(selected);}
   identities.set(row.instrument_id,selected);symbols.set(key,selected);rows.push(selected);
  }
 }
 result.withheldRows=withheld.size;result.entries=rows.filter(x=>!withheld.has(x));return result;
}
function scanCatalogSelect(w,entry){
 if(!scanCatalogCurrent(w)||!w.displayed?.includes(entry))return false;
 const fresh=scanCatalogRows(w);
 if(!fresh.entries.some(x=>x.page===entry.page&&x.row===entry.row&&x.cursor===entry.cursor))return false;
 scanTimelineReset();return renderScanConditionContent(entry.page,entry.row,'catalog');
}
// Explicitly hand one already returned ordinary row to the existing page-scoped
// Workbench selection. Never save, fetch, export or reinterpret historical data.
function scanCatalogPrepareWorkbench(w,entry){
 if(!scanCatalogCurrent(w)||w.historical||!w.displayed?.includes(entry)||entry.page.cutoff_day||
    !SCAN_RECEIPT_UUID.test(entry.row.instrument_id??'')||!scanDatasetReady()||scanDatasetBusy||scanBusy||scanHistoryBusy)return false;
 const fresh=scanCatalogRows(w);
 if(!fresh.entries.some(x=>x.page===entry.page&&x.row===entry.row&&x.cursor===entry.cursor))return false;
 const id=entry.row.instrument_id,current=entry.page===scanPage&&entry.cursor===scanDatasetCursor;
 if(current){
  if(!scanDatasetSelected.has(id)&&scanDatasetSelected.size>=12){
   if(w.handoffStatus)w.handoffStatus.textContent='Current source page already has 12 selected rows. Clear one before selecting another.';
   return false;
  }
  scanTimelineReset();scanDatasetSelected.add(id);renderScanResults();
 }else{
  // A jump is equivalent to using Previous repeatedly. Preserve any unsaved
  // active-page selection until the user explicitly clears or saves it.
  if(scanDatasetSelected.size){
   if(w.handoffStatus)w.handoffStatus.textContent='Current source page has selected rows. Clear or save them before moving to an earlier retained page.';
   return false;
  }
  const matches=scanPreviousPages.map((cached,i)=>({cached,i})).filter(({cached})=>
   cached.page===entry.page&&cached.cursor===entry.cursor&&cached.request===w.request&&cached.epoch===w.ownerEpoch);
  if(matches.length!==1)return false;
  const {cached,i}=matches[0];
  scanTimelineReset();scanPreviousPages.splice(i);scanRevision++;scanDatasetReset();scanSetPage(cached,true);
  scanDatasetSelected.add(id);renderScanResults();
 }
 $('scanDatasetStatus').textContent=scanDatasetSelected.size+' selected exact row'+(scanDatasetSelected.size===1?'':'s')+' · '+entry.row.symbol+' selected on its retained source page. Click Save selected rows to Workbench to recheck the exact page before saving. No save yet.';
 return true;
}
function scanCatalogFiltered(entries,query,state,sort){
 const q=query.trim().toUpperCase(),allowed=['all','match','no_match','unknown'];
 if(!allowed.includes(state)||!['symbol','close','change_pct','volume'].includes(sort))return [];
 return entries.filter(x=>(state==='all'||x.row.state===state)&&x.row.symbol.includes(q)).sort((a,b)=>{
  if(sort!=='symbol'){
   const n=scanNumericDescending(scanNumericKey(a.row[sort]),scanNumericKey(b.row[sort]));if(n)return n;
  }
  return a.row.symbol.localeCompare(b.row.symbol)||a.row.instrument_id.localeCompare(b.row.instrument_id);
 });
}
function renderScanCatalogLocal(w,host,query,state,sort,offset){
 if(!scanCatalogCurrent(w))return false;
 const r=scanCatalogRows(w),rows=scanCatalogFiltered(r.entries,query,state,sort);
 const last=Math.max(0,Math.ceil(rows.length/SCAN_CATALOG_LOCAL_PAGE)-1);
 const page=Math.min(last,Math.max(0,Number.isSafeInteger(offset)?offset:0));
 w.displayed=rows.slice(page*SCAN_CATALOG_LOCAL_PAGE,(page+1)*SCAN_CATALOG_LOCAL_PAGE);
 const max=w.historical?(SCAN_HISTORY_PREVIOUS_LIMIT+1)*50:(SCAN_PREVIOUS_PAGE_LIMIT+1)*50;
 host.replaceChildren(node('p',r.pages+' compatible retained catalog pages · '+r.entries.length+' distinct retained rows · '+rows.length+' matching display filter. Maximum '+max+' cached rows; pages acquired separately (not atomic), not complete universe coverage.'),
  node('p',r.excluded+' incompatible pages/windows excluded · '+r.conflictingCursors+' conflicting cursors withheld · '+r.withheldRows+' duplicate identity rows withheld · '+r.openLinks+' unresolved next links · starting page '+(r.firstPageRetained?'retained':'not retained')+'.'),
  node('p',rows.length?'Displaying retained rows '+(page*SCAN_CATALOG_LOCAL_PAGE+1)+'–'+(page*SCAN_CATALOG_LOCAL_PAGE+w.displayed.length)+' of '+rows.length:'No rows in selected retained display filter.'));
 if(w.displayed.length){
  labTable(host,['Symbol','State','Close','Change (%)','Volume','Observed day','Source acquired','Observation SHA-256','Source page SHA-256'],
    w.displayed.map(({page:p,row:x})=>[x.symbol,x.state.replaceAll('_',' '),x.close,x.change_pct,x.volume,x.day,x.fetched_at,x.observation_sha256,p.evidence_sha256]));
  const actions=node('div','');actions.className='scan-controls';actions.setAttribute('aria-label','Inspect exact retained catalog row conditions');
  for(const entry of w.displayed){
   actions.append(scanButton(entry.row.symbol+' · Conditions',()=>scanCatalogSelect(w,entry)));
   if(!w.historical)actions.append(scanButton(entry.row.symbol+' · Select on source page for Workbench',()=>scanCatalogPrepareWorkbench(w,entry)));
  }
  host.append(actions);
 }
 const nav=node('div','');nav.className='scan-controls';
 const prev=scanButton('Previous local retained results',()=>renderScanCatalogLocal(w,host,query,state,sort,page-1)),
       next=scanButton('Next local retained results',()=>renderScanCatalogLocal(w,host,query,state,sort,page+1));
 prev.disabled=page===0;next.disabled=page===last;nav.append(prev,next);host.append(nav);return true;
}
function renderScanCatalog(page,ownerEpoch){
 if(!page||page!==scanPage||ownerEpoch!==epoch||!(page.cutoff_day?scanHistoryEpoch===epoch:scanPageEpoch===epoch))return false;
 const historical=!!page.cutoff_day,request=historical?scanHistoryRequest:scanPageRequest;
 if(!request)return false;
 scanTimelineReset();
 const w={ownerEpoch,anchor:page,historical,history:historical?scanHistory:null,request,
   revision:historical?scanHistoryRev:scanRevision,cursor:historical?scanHistoryCursor:scanDatasetCursor,
   start:scanHistoryRangeStart,end:scanHistoryRangeEnd,cutoff:page.cutoff_day??null,displayed:[]};
 scanCatalogOpen=w;
 $('labDetailTitle').textContent='Search retained catalog pages'+(w.cutoff?' · cutoff '+w.cutoff:'');
 const d=$('labDetailBody'),controls=node('div',''),output=node('div','');controls.className='scan-controls';
 const handoffStatus=node('p','');handoffStatus.setAttribute('role','status');w.handoffStatus=handoffStatus;
 const query=node('input','');query.value=$('scanSearch').value||'';query.maxLength=40;
 const state=node('select',''),sort=node('select','');
 for(const [value,label] of [['all','All states'],['match','Match'],['no_match','No match'],['unknown','Unknown']]){const opt=node('option',label);opt.value=value;state.append(opt);}
 for(const [value,label] of [['symbol','Symbol'],['close','Close descending'],['change_pct','Change descending'],['volume','Volume descending']]){const opt=node('option',label);opt.value=value;sort.append(opt);}
 state.value=$('scanState').value||'match';sort.value=$('scanSort').value||'symbol';
 const refresh=()=>renderScanCatalogLocal(w,output,query.value,state.value,sort.value,0);
 query.oninput=state.onchange=sort.onchange=refresh;
 controls.append(scanLabel('Retained symbol search',query),scanLabel('Retained result state',state),scanLabel('Retained result sort',sort));
 d.replaceChildren(node('p','Only exact already returned pages for this active request and cutoff. Conditions do not switch the active page. No new market query, bulk export or trade action.'),
  node('p',historical?'Historical source rows are not eligible for this existing Workbench selection flow; no current-page substitute.':'Explicit Workbench selection returns to the same retained source page, preserving existing current-page selections, or requires clearing/saving them before switching earlier pages. Selection only; existing Save control performs the separate exact page recheck.'),
  controls,handoffStatus,output);
 refresh();if(!$('labDetail').open)$('labDetail').showModal();return true;
}
function renderScanResults(){
 const host=$('scanResults');host.replaceChildren();$('scanXLSX').disabled=true;$('scanEvidence').disabled=true;scanDatasetRefresh();if(!scanPage)return;
 const rows=visibleScanRows(),catalogPage=scanPage,catalogEpoch=epoch;host.append(scanButton('Search retained catalog pages',()=>renderScanCatalog(catalogPage,catalogEpoch)),node('p','Displayed '+rows.length+' of '+scanPage.scanned+' scanned on this catalog page. Filters only change the display, not sealed evidence.'));$('scanCSV').disabled=!rows.length;$('scanXLSX').disabled=!rows.length;$('scanEvidence').disabled=false;
 const table=node('table',''),head=table.createTHead().insertRow();
 for(const h of [...scanColumns.map(k=>SCAN_DISPLAY.find(x=>x[0]===k)[1]),...(scanPage.cutoff_day?['Cutoff transition']:[]),'Evidence']){const th=node('th',h);th.scope='col';head.append(th);}
 const body=table.createTBody();for(const r of rows){
  const tr=body.insertRow();
  for(const v of scanColumns.map(k=>scanDisplayedValue(r,k)))tr.insertCell().textContent=v??'Unavailable';
  if(scanPage.cutoff_day)tr.insertCell().textContent=(r.transition?.state||'unknown').replaceAll('_',' ');
  const page=scanPage,ownerEpoch=epoch,cell=tr.insertCell();
  cell.append(scanButton('Conditions',()=>renderScanConditions(page,r,ownerEpoch)));
  if(page.cutoff_day)cell.append(scanButton('Instrument cutoff history',()=>renderScanTimeline(page,r,ownerEpoch)));
  for(const [label,action] of scanRowActions){
   const displayed=page.cutoff_day?({Instrument:'Instrument (current)',Research:'Research (latest)','Add match to active Lab':'Add historical match to Lab'}[label]??label):label;
   cell.append(scanButton(displayed,()=>{if(scanRowCurrent(page,r,ownerEpoch))action(r);}));
  }
  if(scanDatasetReady()&&/^[a-f0-9-]{36}$/.test(r.instrument_id||'')){
   const pin=node('input','');pin.type='checkbox';pin.checked=scanDatasetSelected.has(r.instrument_id);pin.setAttribute('aria-label','Select '+r.symbol+' for Workbench');
   pin.onchange=()=>{if(pin.checked&&scanDatasetSelected.size>=12){pin.checked=false;return;}if(pin.checked)scanDatasetSelected.add(r.instrument_id);else scanDatasetSelected.delete(r.instrument_id);scanDatasetRefresh();};
   cell.append(scanLabel('Workbench row',pin));
  }

 }
 if(!rows.length)host.append(node('p','No rows in the selected display filter.'));
 const wrap=node('div','');wrap.className='scan-results-wrap';wrap.append(table);host.append(wrap);
}
function scanDateKey(value){
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return null;
 const ms=Date.parse(value+'T00:00:00Z');return Number.isFinite(ms)&&new Date(ms).toISOString().slice(0,10)===value?ms:null;
}
function scanNextDay(value){const ms=scanDateKey(value);return ms===null?null:new Date(ms+86400000).toISOString().slice(0,10);}
function scanScope(request){
 if(request?.criteria!=null)return request.criteria;
 const pin=request&&scanSavedRequestPins.get(request);
 if(!pin||pin.ownerEpoch!==epoch||pin.scan_id!==request.scan_id||!pin.criteria||
    typeof pin.criteria!=='object'||Array.isArray(pin.criteria))return null;
 return {...pin.criteria,[SCAN_SAVED_SCOPE_PIN]:true};
}
// Compare the already-normalized saved server object exactly, ignoring only
// object key order. Preserve array order, types and every nested rule value;
// historical evaluation intentionally replaces only the as_of key.
function scanCanonicalEqual(a,b,depth=0){
 if(a===b)return true;
 if(depth>32||a===null||b===null||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
 if(Array.isArray(a))return a.length===b.length&&a.every((x,i)=>scanCanonicalEqual(x,b[i],depth+1));
 const ka=Object.keys(a).sort(),kb=Object.keys(b).sort();
 return ka.length===kb.length&&ka.every((k,i)=>k===kb[i]&&scanCanonicalEqual(a[k],b[k],depth+1));
}
function scanScopeMatches(criteria,expected,asOf){
 if(!criteria||!expected||!['NSE','BSE'].includes(criteria.exchange)||criteria.exchange!==expected.exchange||
    (criteria.timeframe??'daily')!==(expected.timeframe??'daily')||criteria.as_of!==asOf||!criteria.filters||typeof criteria.filters!=='object')return false;
 const a=criteria.symbols??[],b=expected.symbols??[];
 if(!Array.isArray(a)||!Array.isArray(b)||a.length!==b.length||JSON.stringify([...a].sort())!==JSON.stringify([...b].sort()))return false;
 return !expected[SCAN_SAVED_SCOPE_PIN]||scanCanonicalEqual(criteria,{...expected,as_of:asOf});
}
const SCAN_RECEIPT_HASH=/^[a-f0-9]{64}$/,SCAN_RECEIPT_UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
function scanPageReceiptMatches(r,expected,after,asOf=expected?.as_of??null){
 if(!r||r.live!==false||r.execution_eligible!==false||!SCAN_RECEIPT_HASH.test(r.criteria_sha256??'')||
    !SCAN_RECEIPT_HASH.test(r.evidence_sha256??'')||!scanScopeMatches(r.criteria,expected,asOf)||
    r.timeframe!==(expected.timeframe??'daily')||r.source!=='stored_yahoo_daily'||
    scanDateKey(r.as_of_cutoff_exclusive)===null||(asOf!==null&&r.as_of_cutoff_exclusive!==scanNextDay(asOf))||
    !Array.isArray(r.items)||r.items.length>50||r.scanned!==r.items.length||!r.counts||
    !Array.isArray(r.missing_catalog_symbols))return false;
 if(after!==null&&!SCAN_RECEIPT_UUID.test(after))return false;
 const counts={match:0,no_match:0,unknown:0},symbols=expected.symbols??[],seen=new Set();
 let previous=after??'';
 for(const row of r.items){
  if(!row||!SCAN_RECEIPT_UUID.test(row.instrument_id??'')||row.instrument_id<=previous||
     !/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(row.symbol??'')||seen.has(row.symbol)||
     row.exchange!==expected.exchange||(symbols.length&&!symbols.includes(row.symbol))||
     !Object.hasOwn(counts,row.state)||!SCAN_RECEIPT_HASH.test(row.observation_sha256??'')||
     !Array.isArray(row.conditions)||!Number.isSafeInteger(row.observations)||row.observations<0||row.observations>131)return false;
  if(row.day===null){
   if(row.state!=='unknown'||row.observations!==0||row.fetched_at!==null)return false;
  }else{
   if(scanDateKey(row.day)===null||row.day>=r.as_of_cutoff_exclusive||row.observations===0||
     typeof row.fetched_at!=='string'||!Number.isFinite(Date.parse(row.fetched_at))||
     (asOf!==null&&Date.parse(row.fetched_at)>=Date.parse(r.as_of_cutoff_exclusive+'T00:00:00+05:30')))return false;
  }
  counts[row.state]++;seen.add(row.symbol);previous=row.instrument_id;
 }
 if(Object.keys(r.counts).length!==3||Object.keys(counts).some(k=>r.counts[k]!==counts[k]))return false;
 if(r.next!==null&&(r.items.length!==50||r.next!==previous))return false;
 const missing=after===null?symbols.filter(x=>!seen.has(x)).sort():[];
 return JSON.stringify([...r.missing_catalog_symbols].sort())===JSON.stringify(missing);
}
function scanHistoryReceiptMatches(r,expected,after,start,end){
 const first=scanDateKey(start),last=scanDateKey(end);
 if(first===null||last===null||last<first||!r||r.live!==false||r.execution_eligible!==false||
   !SCAN_RECEIPT_HASH.test(r.criteria_sha256??'')||!SCAN_RECEIPT_HASH.test(r.evidence_sha256??'')||
   !scanScopeMatches(r.criteria,expected,expected?.as_of??null)||r.window_start!==start||r.range_end!==end||
   !Array.isArray(r.days)||r.days.length!==Math.min(7,(last-first)/86400000+1))return false;
 const finish=new Date(first+(r.days.length-1)*86400000).toISOString().slice(0,10);
 if(r.window_end!==finish||r.next_start!==(finish<end?scanNextDay(finish):null))return false;
 let identity=null;
 for(const [i,page] of r.days.entries()){
  const date=new Date(first+i*86400000).toISOString().slice(0,10);
  if(page?.cutoff_day!==date||!scanPageReceiptMatches(page,expected,after,date)||page.next!==r.next||!page.coverage||!page.transition_counts)return false;
  const ids=JSON.stringify(page.items.map(x=>[x.instrument_id,x.symbol]));
  if(identity!==null&&identity!==ids)return false;identity=ids;
  const coverage={observed_on_cutoff:0,older_observation:0,unavailable:0,matched_on_cutoff:0,matched_older:0};
  const transitions={new_observation_match:0,continuing_match:0,prior_unknown_match:0,older_match:0,no_match:0,unknown:0};
  for(const row of page.items){
   if(row.day===null)coverage.unavailable++;
   else if(row.day===date){coverage.observed_on_cutoff++;if(row.state==='match')coverage.matched_on_cutoff++;}
   else{coverage.older_observation++;if(row.state==='match')coverage.matched_older++;}
   const t=row.transition;
   if(!t||!Object.hasOwn(transitions,t.state)||!Array.isArray(t.prior_conditions)||
      (row.state==='match'?['no_match','unknown'].includes(t.state):t.state!==row.state))return false;
   transitions[t.state]++;
  }
  if(Object.keys(coverage).some(k=>page.coverage[k]!==coverage[k])||Object.keys(transitions).some(k=>page.transition_counts[k]!==transitions[k]))return false;
 }
 return true;
}
function scanResetPreviousPages(){scanPreviousPages=[];scanPageEpoch=null;$('scanPrevious').disabled=true;}
function scanPreviousControls(){
 $('scanPrevious').disabled=scanBusy||scanHistoryBusy||scanPageEpoch!==epoch||!scanDatasetReady()||!scanPreviousPages.length;
}
function scanPageEntry(){
 if(scanPageEpoch!==epoch||!scanDatasetReady()||! /^[a-f0-9]{64}$/.test(scanPage.criteria_sha256||''))return null;
 return {page:scanPage,request:scanPageRequest,cursor:scanDatasetCursor,epoch:scanPageEpoch};
}
function scanSetPage(entry,retained=false){
 scanTimelineReset();const r=entry.page;scanPage=r;scanPageRequest=entry.request;scanDatasetCursor=entry.cursor;scanPageEpoch=entry.epoch;
 $('scanStatus').textContent=(retained?'Retained previous page: ':'Page: ')+r.scanned+' scanned · '+r.counts.match+' matched · '+r.counts.no_match+' no match · '+r.counts.unknown+' unknown · cutoff '+r.as_of_cutoff_exclusive+' exclusive · '+(r.timeframe||'daily')+'. Separate page snapshot; catalog history unverified.'+(r.missing_catalog_symbols?.length?' Unknown catalog symbols: '+r.missing_catalog_symbols.join(', '):'');
 $('scanNext').disabled=!r.next;renderScanResults();scanPreviousControls();
}
function previousScanPage(){
 if(scanBusy||scanHistoryBusy||$('workspace').hidden||!scanDatasetReady()||!scanPreviousPages.length)return;
 const entry=scanPreviousPages.at(-1);
 if(scanPageEpoch!==epoch||entry.epoch!==epoch||entry.request!==scanPageRequest||entry.page.criteria_sha256!==scanPage.criteria_sha256){scanResetPreviousPages();return;}
 scanPreviousPages.pop();scanRevision++;scanDatasetReset();scanSetPage(entry,true);
}
async function runScan(after=null){
 if(scanBusy||scanHistoryBusy||$('workspace').hidden)return;
 const prior=after?scanPageEntry():null;
 if(after&&(!prior||prior.page.next!==after)){scanResetPreviousPages();return;}
 if(!after)scanResetPreviousPages();
 const request=prior?prior.request:scanRequest();
 const previousHash=prior?.page.criteria_sha256;
 clearScanHistory();scanDatasetReset();scanPageRequest=null;$('scanXLSX').disabled=true;$('scanEvidence').disabled=true;$('scanPrevious').disabled=true;
 const gen=epoch,rev=++scanRevision;scanBusy=true;$('scanRun').disabled=true;$('scanNext').disabled=true;$('scanCSV').disabled=true;$('scanResults').replaceChildren();scanPage=null;
 $('scanStatus').textContent='Scanning bounded catalog page…';
 try{
  const expected=scanScope(request);
  if(!expected)throw Error('Exact saved scan criteria unavailable: reload the saved revision.');
  const r=await api('/api/workspace/scans/run',{...request,after});
  if(gen!==epoch||rev!==scanRevision)return;
  if(!scanPageReceiptMatches(r,expected,after))throw Error('Invalid scan response: incomplete or mismatched receipt');
  if(previousHash&&r.criteria_sha256!==previousHash)throw Error('Scan criteria changed; restart from the first page.');
  scanSetPage({page:r,request,cursor:after,epoch:gen});
  if(prior){scanPreviousPages.push(prior);if(scanPreviousPages.length>SCAN_PREVIOUS_PAGE_LIMIT)scanPreviousPages.shift();}
 }catch(e){if(gen===epoch&&rev===scanRevision){
  if(prior){scanSetPage(prior,true);$('scanStatus').textContent='Next page unavailable: '+e.message+' · '+$('scanStatus').textContent;}
  else{scanPage=null;scanPageRequest=null;$('scanStatus').textContent=e.message;}
 }}
 finally{if(gen===epoch&&rev===scanRevision){scanBusy=false;$('scanRun').disabled=false;scanPreviousControls();}}
}
// Explicit in-memory handoff only; no report lookup, project mutation or map.
function scanDatasetCarryCurrent(){
 const r=scanDatasetCarry;
 if(!r||r.ownerEpoch!==epoch||!SCAN_RECEIPT_UUID.test(r.report_id??'')||
    !SCAN_RECEIPT_HASH.test(r.digest??'')||!SCAN_RECEIPT_HASH.test(r.page_sha256??'')||
    !Number.isSafeInteger(r.selected_rows)||r.selected_rows<1||r.selected_rows>12){scanDatasetCarry=null;return null;}
 return r;
}
function scanDatasetCarryClear(marker){if(marker&&scanDatasetCarry===marker){scanDatasetCarry=null;return true;}return false;}
function scanDatasetCarryOffer(receipt,ownerEpoch,revision,page,request,offerSerial){
 if(offerSerial!==scanDatasetOfferSerial||ownerEpoch!==epoch||revision!==scanRevision||page!==scanPage||request!==scanPageRequest||
    !receipt||receipt.live!==false||receipt.execution_eligible!==false||
    !SCAN_RECEIPT_UUID.test(receipt.report_id??'')||!SCAN_RECEIPT_HASH.test(receipt.evidence_sha256??'')||
    !SCAN_RECEIPT_HASH.test(receipt.scan_page_sha256??'')||receipt.scan_page_sha256!==page.evidence_sha256||
    !Number.isSafeInteger(receipt.selected_rows)||receipt.selected_rows<1||receipt.selected_rows>12)return false;
 scanDatasetCarry=Object.freeze({ownerEpoch,report_id:receipt.report_id,digest:receipt.evidence_sha256,
   page_sha256:receipt.scan_page_sha256,selected_rows:receipt.selected_rows});
 $('scanDatasetStatus').textContent='Exact saved '+receipt.selected_rows+'-row dataset carried to Workbench · SHA-256 '+receipt.evidence_sha256+'. Open a Stock or Portfolio Lab with the selected instruments, then use Load selected scan datasets. No automatic load or mapping.';
 return true;
}
$('scanDatasetSave').onclick=async()=>{
 if(scanDatasetBusy||!scanDatasetReady()||!scanDatasetSelected.size)return;
 const gen=epoch,rev=scanRevision,page=scanPage,request=scanPageRequest,selected=[...scanDatasetSelected],cursor=scanDatasetCursor,offerSerial=++scanDatasetOfferSerial;
 scanDatasetBusy=true;$('scanDatasetSave').disabled=true;$('scanDatasetStatus').textContent='Rechecking exact stored scan page before saving…';
 try{const r=await api('/api/workspace/scans/snapshot',{...request,after:cursor,expected_page_sha256:page.evidence_sha256,selected_ids:selected});
  if(gen!==epoch||rev!==scanRevision||scanPage!==page||scanPageRequest!==request)return;
  if(r.live!==false||r.execution_eligible!==false||r.scan_page_sha256!==page.evidence_sha256||r.selected_rows!==selected.length||!/^[a-f0-9]{64}$/.test(r.evidence_sha256||''))throw Error('Scan dataset receipt mismatch');
  const unchanged=selected.length===scanDatasetSelected.size&&selected.every(id=>scanDatasetSelected.has(id));
  if(unchanged)scanDatasetSelected.clear();scanDatasetBusy=false;renderScanResults();$('scanDatasetStatus').textContent='Private selected scan dataset saved · '+r.evidence_sha256+(unchanged?'':' · Current selection has not been saved')+' · Open Workbench in a Lab containing the selected instruments.';
  if(typeof scanDatasetCarryOffer==='function'&&SCAN_RECEIPT_UUID.test(r.report_id??''))$('scanDatasetStatus').append(scanButton('Carry exact saved dataset to Workbench',()=>scanDatasetCarryOffer(r,gen,rev,page,request,offerSerial)));
 }catch(e){if(gen===epoch&&rev===scanRevision&&scanPage===page){scanDatasetBusy=false;scanDatasetRefresh();$('scanDatasetStatus').textContent=e.message+' · Re-run the scan if its evidence changed.';}}
};
$('scanRun').onclick=()=>runScan();$('scanPrevious').onclick=previousScanPage;$('scanNext').onclick=()=>{if(scanPage?.next)runScan(scanPage.next);};
$('scanReset').onclick=()=>{scanTree=scanDefault();editScan();};
$('scanBehaviorDraft').onclick=()=>{
 const field=(field,offset=0)=>({field,offset}),rule=(left,op,right)=>({left,op,right});
 const drafts={trend:rule(field('close'),'gt',field('sma20')),breakout:rule(field('close'),'gt',field('range20_high',1)),momentum:rule(scanIndicator('rsi'),'cross_above',{number:'50'}),expansion:rule(field('close'),'cross_above',scanIndicator('bb_upper')),pattern:rule({pattern:[],offset:0},'lte',{number:'0.1'})};
 scanTree={group:'all',children:[drafts[$('scanBehavior').value]]};editScan();$('scanStatus').textContent='Behavior draft loaded. Review editable conditions; no scan run yet.';
};
$('scanExchange').onchange=invalidateScan;$('scanDay').onchange=invalidateScan;$('scanTimeframe').onchange=invalidateScan;$('scanSymbols').oninput=invalidateScan;
function showScanHistoryDay(){
 const page=scanHistory?.days.find(x=>x.cutoff_day===$('scanHistoryDay').value);
 if(!page)return;scanTimelineReset();scanPage=page;$('scanNext').disabled=true;
 const c=page.coverage;
 $('scanStatus').textContent='Historical cutoff '+page.cutoff_day+' · '+page.counts.match+' matched · '+page.counts.no_match+' no match · '+page.counts.unknown+' unknown · '+page.scanned+' scanned. Matched cutoff observations: '+c.matched_on_cutoff+'; older matches: '+c.matched_older+'; no observations: '+c.unavailable+'. Not trades or verified new signals.'+(page.missing_catalog_symbols.length?' Missing catalog: '+page.missing_catalog_symbols.join(', '):'');renderScanResults();
}
// Retain only exact already returned historical windows for this owner/range.
 // A previous action never fetches new data or implies a fresh observation.
function scanHistoryRetainedEntry(){
 const r=scanHistory,day=$('scanHistoryDay').value;
 if(!r||!scanHistoryRequest||scanHistoryEpoch!==epoch||scanHistoryRangeStart!==$('scanHistoryStart').value||
    scanHistoryRangeEnd!==$('scanHistoryEnd').value||r.range_end!==scanHistoryRangeEnd||
    ! /^[a-f0-9]{64}$/.test(r.criteria_sha256||'')||! /^[a-f0-9]{64}$/.test(r.evidence_sha256||'')||
    r.window_start!==scanHistoryWindowStart||!Array.isArray(r.days)||!r.days.length||r.days.length>7||!r.days.some(x=>x.cutoff_day===day))return null;
 const begin=Date.parse(r.window_start+'T00:00:00Z'),last=Date.parse(r.window_end+'T00:00:00Z'),step=86400000;
 if(!Number.isFinite(begin)||!Number.isFinite(last)||new Date(begin).toISOString().slice(0,10)!==r.window_start||
    new Date(last).toISOString().slice(0,10)!==r.window_end||r.window_start<scanHistoryRangeStart||r.window_end>scanHistoryRangeEnd||
    last<begin||r.days.length!==(last-begin)/step+1||
    r.days.some((x,i)=>x.cutoff_day!==new Date(begin+i*step).toISOString().slice(0,10)||! /^[a-f0-9]{64}$/.test(x.evidence_sha256||'')))return null;
 return {history:r,request:scanHistoryRequest,day,epoch:scanHistoryEpoch,start:scanHistoryRangeStart,end:scanHistoryRangeEnd,windowStart:scanHistoryWindowStart,cursor:scanHistoryCursor};
}
function scanHistoryPreviousAllowed(entry){
 return !!entry&&entry.epoch===epoch&&entry.start===$('scanHistoryStart').value&&entry.end===$('scanHistoryEnd').value&&
   (!scanHistory||(scanHistoryEpoch===epoch&&entry.request===scanHistoryRequest&&entry.history.criteria_sha256===scanHistory.criteria_sha256));
}
function scanHistoryPreviousControls(){
 $('scanHistoryPrevious').disabled=scanHistoryBusy||scanBusy||!scanHistoryPreviousAllowed(scanHistoryPrevious.at(-1));
}
function scanShowHistory(entry,retained=false){
 scanTimelineReset();const r=entry.history;scanHistory=r;scanHistoryRequest=entry.request;scanHistoryEpoch=entry.epoch;scanHistoryRangeStart=entry.start;scanHistoryRangeEnd=entry.end;scanHistoryWindowStart=entry.windowStart;scanHistoryCursor=entry.cursor??null;
 $('scanHistoryEvidence').disabled=false;$('scanHistoryDay').replaceChildren();$('scanHistorySummary').replaceChildren();
 for(const day of r.days)$('scanHistoryDay').append(new Option(day.cutoff_day,day.cutoff_day));
 labTable($('scanHistorySummary'),['Cutoff day','Scanned','Matched','No match','Unknown','Matched cutoff observation','Matched older observation','No observations','New observation match','Continuing match','Prior unknown match'],r.days.map(d=>[d.cutoff_day,d.scanned,d.counts.match,d.counts.no_match,d.counts.unknown,d.coverage.matched_on_cutoff,d.coverage.matched_older,d.coverage.unavailable,d.transition_counts?.new_observation_match,d.transition_counts?.continuing_match,d.transition_counts?.prior_unknown_match]));
 const bars=node('div','');bars.setAttribute('aria-label','Select cutoff by match count');bars.className='scan-controls';
 for(const d of r.days){const b=scanButton(d.cutoff_day+' · '+d.counts.match+' matches',()=>{$('scanHistoryDay').value=d.cutoff_day;showScanHistoryDay();});const bar=node('progress','');bar.max=Math.max(1,d.scanned);bar.value=d.counts.match;bar.setAttribute('aria-label',d.cutoff_day+' matched instruments');b.append(bar);bars.append(b);} $('scanHistorySummary').prepend(bars);
 $('scanHistoryStatus').textContent=(retained?'Retained historical window ':'Window ')+r.window_start+' to '+r.window_end+' · requested end '+r.range_end+'. '+r.method;
 $('scanHistoryNext').disabled=!r.next;$('scanHistoryNextDates').disabled=!r.next_start;
 if(entry.day&&r.days.some(d=>d.cutoff_day===entry.day))$('scanHistoryDay').value=entry.day;
 showScanHistoryDay();
}
function previousScanHistory(){
 if(scanHistoryBusy||scanBusy||$('workspace').hidden||!scanHistoryPrevious.length)return;
 const entry=scanHistoryPrevious.at(-1);
 if(!scanHistoryPreviousAllowed(entry)){scanHistoryResetPrevious();return;}
 scanHistoryPrevious.pop();scanHistoryRev++;scanDatasetReset();scanResetPreviousPages();scanPage=null;scanPageRequest=null;
 scanShowHistory(entry,true);scanHistoryPreviousControls();
}
async function runScanHistory(after=null,windowStart=null){
 if($('workspace').hidden||scanBusy||scanHistoryBusy)return;
 const start=windowStart||$('scanHistoryStart').value,end=$('scanHistoryEnd').value;
 if(!start||!end||start>end){$('scanHistoryStatus').textContent='Select an ordered historical date range.';return;}
 const continuing=!!(after||windowStart),request=continuing&&scanHistoryRequest?scanHistoryRequest:scanRequest();
 const previousHash=continuing?scanHistory?.criteria_sha256:null;
 const rangeStart=$('scanHistoryStart').value,prior=continuing?scanHistoryRetainedEntry():null;
 if(!continuing)scanHistoryResetPrevious();
 if(prior){scanHistoryPrevious.push(prior);if(scanHistoryPrevious.length>SCAN_HISTORY_PREVIOUS_LIMIT)scanHistoryPrevious.shift();}
 scanTimelineReset();const gen=epoch,rev=++scanHistoryRev;scanDatasetReset();scanResetPreviousPages();scanHistoryBusy=true;$('scanRun').disabled=true;scanHistory=null;scanHistoryRequest=null;scanPage=null;scanPageRequest=null;$('scanStatus').textContent='';$('scanXLSX').disabled=true;$('scanEvidence').disabled=true;$('scanHistoryEvidence').disabled=true;$('scanResults').replaceChildren();$('scanCSV').disabled=true;$('scanNext').disabled=true;
 $('scanHistoryRun').disabled=true;$('scanHistoryPrevious').disabled=true;$('scanHistoryNext').disabled=true;$('scanHistoryNextDates').disabled=true;$('scanHistoryDay').replaceChildren();$('scanHistorySummary').replaceChildren();$('scanHistoryStatus').textContent='Evaluating historical cutoff snapshots…';
 try{
  const expected=scanScope(request);
  if(!expected)throw Error('Exact saved scan criteria unavailable: reload the saved revision.');
  const r=await api('/api/workspace/scans/history',{...request,after,start,end});
  if(gen!==epoch||rev!==scanHistoryRev||rangeStart!==$('scanHistoryStart').value||end!==$('scanHistoryEnd').value)return;
  if(!scanHistoryReceiptMatches(r,expected,after,start,end))throw Error('Invalid scan history: incomplete or mismatched receipt');
  if(previousHash&&r.criteria_sha256!==previousHash)throw Error('Historical criteria changed; restart the scan.');
  scanShowHistory({history:r,request,day:null,epoch:gen,start:rangeStart,end,windowStart:start,cursor:after});
 }catch(e){if(gen===epoch&&rev===scanHistoryRev)$('scanHistoryStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===scanHistoryRev){scanHistoryBusy=false;$('scanRun').disabled=scanBusy;$('scanHistoryRun').disabled=false;scanHistoryPreviousControls();}}
}
$('scanHistoryRun').onclick=()=>runScanHistory();$('scanHistoryPrevious').onclick=previousScanHistory;$('scanHistoryNext').onclick=()=>{if(scanHistory?.next)runScanHistory(scanHistory.next,scanHistory.window_start);};$('scanHistoryNextDates').onclick=()=>{if(scanHistory?.next_start)runScanHistory(null,scanHistory.next_start);};$('scanHistoryDay').onchange=showScanHistoryDay;
$('scanHistoryStart').onchange=$('scanHistoryEnd').onchange=clearScanHistory;
for(const id of ['scanSearch','scanState','scanSort'])$(id).oninput=renderScanResults;
$('scanSave').onclick=async()=>{
 const gen=epoch,rev=scanRevision,name=$('scanName').value.trim(),criteria=scanCriteria(),signature=JSON.stringify(criteria);$('scanSave').disabled=true;
 try{const r=await api('/api/workspace/scans/save',{name,criteria});
 if(gen!==epoch||rev!==scanRevision)return;
 if(name===$('scanName').value.trim()&&signature===JSON.stringify(scanCriteria())){
  scanSaved=r.scan_id;scanSavedCriteria=signature;
  scanSavedCanonical={ownerEpoch:gen,scan_id:r.scan_id,criteria:structuredClone(r.criteria)};
  $('scanStatus').textContent='Saved immutable scan '+r.name+' · '+r.digest;
 }else $('scanStatus').textContent='Saved previous draft as '+r.name+'; current edits are not saved.';
 refreshScanLibrary();}
 catch(e){if(gen===epoch&&rev===scanRevision)$('scanStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===scanRevision)$('scanSave').disabled=false;}
};
async function refreshScanLibrary(){
 if($('workspace').hidden)return;
 const gen=epoch,rev=++scanLibraryRev;$('scanLibraryRefresh').disabled=true;
 try{
  const r=await api('/api/workspace/scans/library');if(gen!==epoch||rev!==scanLibraryRev)return;
  let alertRules=null;
  try{const a=await api('/api/workspace/scans/alerts');alertRules=new Map(a.items.map(x=>[x.scan_id,x]));}catch(_){}
  if(gen!==epoch||rev!==scanLibraryRev)return;
  const host=$('scanLibrary');host.replaceChildren();
  for(const item of r.items){
   const paperRule=item.criteria.timeframe==='paper_run',minuteRule=item.criteria.timeframe==='intraday';
   const row=node('article','');row.append(node('strong',item.name),node('p',paperRule?'Synthetic Paper run '+item.criteria.run_id+' · '+item.created_at:item.criteria.exchange+' · '+(item.criteria.timeframe||'daily')+' · '+(item.criteria.as_of||'Latest stored')+' · '+item.created_at));
   if(!minuteRule&&!paperRule)row.append(scanButton('Load saved scan',()=>{if(gen!==epoch)return;invalidateScan();scanTree=structuredClone(item.criteria.filters);setScanScope(item.criteria);$('scanName').value=item.name;setScanView(item.criteria.view);scanSaved=item.scan_id;scanSavedCriteria=JSON.stringify(scanCriteria());scanSavedCanonical={ownerEpoch:gen,scan_id:item.scan_id,criteria:structuredClone(item.criteria)};renderScanFilters();$('scanStatus').textContent='Loaded immutable saved revision';}));
   if(item.criteria.view?.tags?.length)row.append(node('p','Tags: '+item.criteria.view.tags.join(', ')));
   const alert=alertRules?.get(item.scan_id);
   const canAlert=item.criteria.as_of===null&&(item.criteria.timeframe||'daily')==='daily'&&Array.isArray(item.criteria.symbols)&&item.criteria.symbols.length>=1&&item.criteria.symbols.length<=8;
   if(canAlert&&alertRules!==null){
    row.append(node('p','Stored daily match alert: '+(alert?.enabled?'enabled':'off')+(alert?.latest?' · last check '+alert.latest.state+' · '+(alert.latest.observed_day||'session unverified'):'')));
    if(alert?.digest&&alert.digest!==item.digest)row.append(node('p','Alert revision mismatch; cannot change.'));
    else{
     const button=scanButton(alert?.enabled?'Disable daily match alert':'Enable daily match alert',async()=>{
      if(gen!==epoch||rev!==scanLibraryRev)return;
      const enabled=!alert?.enabled;
      if(enabled&&!confirm('Enable private daily match alerts for this exact saved scan revision? Stored completed daily observations only, no execution.'))return;
      button.disabled=true;
      try{await api('/api/workspace/scans/alerts/set',{scan_id:item.scan_id,digest:item.digest,enabled});if(gen===epoch&&rev===scanLibraryRev)refreshScanLibrary();}
      catch(e){if(gen===epoch&&rev===scanLibraryRev){button.disabled=false;$('scanStatus').textContent=e.message;}}
     });
     row.append(button);
    }
   }else if(paperRule)row.append(node('p','Stored Paper model P&L rule '+(alert?.enabled?'enabled':alert?'off':'status unavailable')+' · manage in Alerts Center; not a market scan.'));
   else if(minuteRule)row.append(node('p','Retained equity 1-minute rule '+(alert?.enabled?'enabled':alert?'off':'status unavailable')+' · manage in Alerts Center; not a daily or weekly scan.'));
   else if(!canAlert&&item.criteria.timeframe==='weekly'&&alert)row.append(node('p','Reviewed weekly configured rule '+(alert.enabled?'enabled':'off')+' · manage in Alerts Center.'));
   else if(!canAlert)row.append(node('p','Daily match alert requires latest daily scan with 1–8 explicit symbols. Configure verified weekly or retained equity minute rules in Alerts Center.'));
   else row.append(node('p','Daily match alert service unavailable.'));
   if(!minuteRule&&!paperRule)row.append(scanButton('Duplicate scan',()=>{invalidateScan();scanTree=structuredClone(item.criteria.filters);setScanScope(item.criteria);$('scanName').value=duplicateScanName(item.name,r.items);setScanView(item.criteria.view);renderScanFilters();$('scanStatus').textContent='Editable duplicate; save as a new revision.';}));
   row.append(scanButton('Archive scan',async()=>{if(gen!==epoch||!confirm('Archive this scan revision?'))return;try{await api('/api/workspace/scans/archive',{scan_id:item.scan_id});if(gen===epoch){if(scanSaved===item.scan_id)invalidateScan();refreshScanLibrary();}}catch(e){if(gen===epoch)$('scanStatus').textContent=e.message;}}));host.append(row);
  }
  if(!r.items.length)host.append(node('p','No saved scan revisions.'));
 }catch(e){if(gen===epoch&&rev===scanLibraryRev)$('scanStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===scanLibraryRev)$('scanLibraryRefresh').disabled=false;}
}
$('scanLibraryRefresh').onclick=refreshScanLibrary;
$('scanCSV').onclick=()=>{
 if(!scanPage)return;
 const quote=value=>{let t=String(value??'');if(('=+-@'.includes(t[0])||[9,13].includes(t.charCodeAt(0)))&&! /^-?[0-9]+([.][0-9]+)?$/.test(t))t="'"+t;return '"'+t.replaceAll('"','""')+'"';};
 const fields=[...new Set(['exchange',...scanColumns,'fetched_at'])];
 const lines=[fields.concat(['criteria_sha256','cutoff_exclusive','evidence_sha256','observation_sha256','cutoff_transition']).map(quote).join(',')];
 for(const r of visibleScanRows())lines.push(fields.map(k=>quote(scanDisplayedValue(r,k))).concat([quote(scanPage.criteria_sha256),quote(scanPage.as_of_cutoff_exclusive),quote(scanPage.evidence_sha256),quote(r.observation_sha256),quote(r.transition?.state)]).join(','));
 const url=URL.createObjectURL(new Blob([lines.join(String.fromCharCode(13,10))],{type:'text/csv;charset=utf-8'}));
 try{const a=node('a','');a.href=url;a.download='greenbull-scan-page.csv';document.body.append(a);a.click();a.remove();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
};
// Macro-free XLSX; all cell values are literal strings, never executable formulas.
function scanWorkbook(sheets){
 const enc=new TextEncoder(),xml=v=>Array.from(String(v??'')).filter(c=>c.charCodeAt(0)>=32||[9,10,13].includes(c.charCodeAt(0))).join('').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&apos;');
 const ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main',rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships',pkg='http://schemas.openxmlformats.org/package/2006/relationships';
 const col=i=>{let s='';for(i++;i>0;i=Math.floor((i-1)/26))s=String.fromCharCode(65+(i-1)%26)+s;return s;};
 const files={
  '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'+sheets.map((_,i)=>'<Override PartName="/xl/worksheets/sheet'+(i+1)+'.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>').join('')+'</Types>',
  '_rels/.rels':'<Relationships xmlns="'+pkg+'"><Relationship Id="rId1" Type="'+rel+'/officeDocument" Target="xl/workbook.xml"/></Relationships>',
  'xl/workbook.xml':'<workbook xmlns="'+ns+'" xmlns:r="'+rel+'"><sheets>'+sheets.map((s,i)=>'<sheet name="'+xml(s.name)+'" sheetId="'+(i+1)+'" r:id="rId'+(i+1)+'"/>').join('')+'</sheets></workbook>',
  'xl/_rels/workbook.xml.rels':'<Relationships xmlns="'+pkg+'">'+sheets.map((_,i)=>'<Relationship Id="rId'+(i+1)+'" Type="'+rel+'/worksheet" Target="worksheets/sheet'+(i+1)+'.xml"/>').join('')+'</Relationships>'
 };
 sheets.forEach((s,i)=>{files['xl/worksheets/sheet'+(i+1)+'.xml']='<worksheet xmlns="'+ns+'"><sheetData>'+s.rows.map((row,j)=>'<row r="'+(j+1)+'">'+row.map((v,k)=>'<c r="'+col(k)+(j+1)+'" t="inlineStr"><is><t xml:space="preserve">'+xml(v)+'</t></is></c>').join('')+'</row>').join('')+'</sheetData></worksheet>';});
 const crc=data=>{let c=0xffffffff;for(const b of data){c^=b;for(let i=0;i<8;i++)c=(c>>>1)^((c&1)?0xedb88320:0);}return (c^0xffffffff)>>>0;};
 const header=n=>{const a=new Uint8Array(n),v=new DataView(a.buffer);return {a,u16:(o,x)=>v.setUint16(o,x,true),u32:(o,x)=>v.setUint32(o,x,true)};};
 const local=[],central=[];let offset=0,centralSize=0;
 for(const [name,body] of Object.entries(files)){const n=enc.encode(name),b=enc.encode('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'+body),c=crc(b),l=header(30),d=header(46);
  l.u32(0,0x04034b50);l.u16(4,20);l.u16(6,0x800);l.u16(12,33);l.u32(14,c);l.u32(18,b.length);l.u32(22,b.length);l.u16(26,n.length);
  d.u32(0,0x02014b50);d.u16(4,20);d.u16(6,20);d.u16(8,0x800);d.u16(14,33);d.u32(16,c);d.u32(20,b.length);d.u32(24,b.length);d.u16(28,n.length);d.u32(42,offset);
  local.push(l.a,n,b);central.push(d.a,n);offset+=30+n.length+b.length;centralSize+=46+n.length;
 }
 const e=header(22),count=Object.keys(files).length;e.u32(0,0x06054b50);e.u16(8,count);e.u16(10,count);e.u32(12,centralSize);e.u32(16,offset);
 return new Blob([...local,...central,e.a],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
}
function scanDownloadBlob(name,blob){
 const url=URL.createObjectURL(blob);try{const a=node('a','');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
}
$('scanXLSX').onclick=()=>{
 if(!scanPage)return;
 const fields=[...new Set(['exchange',...scanColumns,'fetched_at'])],rows=visibleScanRows(),conditionRows=[['Symbol','Condition path','Left expression','Left','Operator','Right expression','Right','Prior left','Prior right','State']];
 for(const r of rows)for(const c of r.conditions)conditionRows.push([r.symbol,c.path.join('.'),scanOperandText(c.left_operand),c.left,c.op,scanOperandText(c.right_operand),c.right,c.previous_left,c.previous_right,c.disabled?'disabled':c.matched===null?'unknown':c.matched?'match':'no_match']);
 const data=[fields.concat(['Cutoff transition','Observation SHA256']),...rows.map(r=>fields.map(k=>scanDisplayedValue(r,k)).concat([r.transition?.state||'',r.observation_sha256||'']))];
 const meta=[['Field','Value'],['Criteria SHA256',scanPage.criteria_sha256],['Page evidence SHA256',scanPage.evidence_sha256],['Cutoff exclusive',scanPage.as_of_cutoff_exclusive],['Source',scanPage.source],['Method',scanPage.method],['Scanned',scanPage.scanned],['Matched',scanPage.counts.match],['No match',scanPage.counts.no_match],['Unknown',scanPage.counts.unknown],['Displayed',rows.length],['Coverage','Bounded catalog page; no trade, historical catalog or session guarantee']];
 scanDownloadBlob('greenbull-scan-page.xlsx',scanWorkbook([{name:'Results',rows:data},{name:'Conditions',rows:conditionRows},{name:'Provenance',rows:meta}]));
};
$('scanEvidence').onclick=()=>{if(scanPage)scanDownloadBlob('greenbull-scan-evidence.json',new Blob([JSON.stringify(scanPage,null,2)],{type:'application/json'}));};
$('scanHistoryEvidence').onclick=()=>{if(scanHistory)scanDownloadBlob('greenbull-scan-history.json',new Blob([JSON.stringify(scanHistory,null,2)],{type:'application/json'}));};
renderScanFilters();renderScanColumns();
""" + setup_scan_view.JS

DESK_SCAN_ACTIONS_JS = r"""
const scanRowActions=[
 ['Instrument',r=>openInstrument(r)],
 ['Research',r=>{$('labExchange').value=r.exchange;labSourceControls();$('labSymbol').value=r.symbol;$('labForm').requestSubmit();}],
 ['Add match to active Lab',r=>{
  if(r.state!=='match'){ $('scanStatus').textContent='Only a matched instrument can be added from this action.';return;}
  if(!dockState||!['stock','portfolio'].includes(dockCurrent().kind)){ $('scanStatus').textContent='Open a Stock or Portfolio Lab first.';return;}
  const l=dockCurrent();if(l.members.some(m=>m.exchange===r.exchange&&m.symbol===r.symbol)){ $('scanStatus').textContent='Instrument already selected.';return;}
  if(l.members.length>=8){$('scanStatus').textContent='Lab selection limit reached.';return;}
  l.members.push({exchange:r.exchange,symbol:r.symbol,weight:'1'});dockChange();$('scanStatus').textContent='Matched instrument added to research selection; no order.';
 }]
];
"""

ANALYSIS_JS = """
let labRequest=0,labStoredRenderer=null,labReport=null,labSaved=null,labComparison=0,labLibraryRevision=0,labShareRevision=0;
function clearLab(reset=false){
 indexReplayReset();if(typeof optionReplayReset==='function')optionReplayReset();
 if(reset){clearScan();clearDock();resetSetupScan();}
 labRequest++;labStoredRenderer?.dispose();labStoredRenderer=null;labReport=null;labSaved=null;
 $('labEvidence').hidden=true;$('labEvidenceStatus').textContent='';$('labEvidenceViews').replaceChildren();$('labSave').disabled=true;$('labExport').disabled=true;
 if($('labDetail').open)$('labDetail').close();
 $('labXray').hidden=true;
 for(const id of ['labStatus','labChart','labCursor','labXray','labPanels'])$(id).replaceChildren();
 if(reset){$('labForm').reset();labSourceControls();labComparison++;labLibraryRevision++;labShareRevision++;$('labShares').replaceChildren();$('labSharesStatus').textContent='';$('labSharesRefresh').disabled=false;$('labCompareForm').reset();for(const id of ['labCompareStatus','labCompareResults','labLibraryStatus','labLibrary'])$(id).replaceChildren();$('labCompareForm').querySelector('button').disabled=false;$('labLibraryRefresh').disabled=false;}
}
function labPanel(title,note){
 const details=node('details','');details.className='research-card';
 details.append(node('summary',title),node('p',note));$('labPanels').append(details);return details;
}
""" + LAB_TABLE_JS + """
function evidenceSection(host,title,note){
 const part=node('section','');part.append(node('h4',title),node('p',note));host.append(part);return part;
}
function movementDetail(m,component){
 $('labDetailTitle').textContent=component.name+' · '+component.contribution_pp+' percentage points';
 $('labDetailBody').replaceChildren(node('p',component.formula),
 node('p','Previous close '+m.previous_close+' · Open '+m.open+' · Close '+m.close),
 node('p','Previous observation '+m.previous_day+' · Current observation '+m.day),
 node('p','Total return '+m.total_pct+'% · Rounding residual '+m.rounding_residual_pp+' pp'),
 node('p','Source acquisition: '+(m.fetched_at||'Unavailable')),node('p',m.method));
 if(!$('labDetail').open)$('labDetail').showModal();
}
$('labDetailClose').onclick=()=>{scanTimelineOpen=null;scanCatalogOpen=null;$('labDetail').close();};
function renderDNAValidation(host,d){
 const v=d?.validation;if(!v)return;
 host.append(node('p','Chronological holdouts: '+v.samples+' · pattern MAE (pp) '+(v.mae_pp??'Unavailable')+' · prior-mean MAE (pp) '+(v.baseline_mae_pp??'Unavailable')),node('p',v.method));
 labTable(host,['Target start','Target end','Outcome end','Prior samples','Pattern estimate (%)','Observed (%)','Prior mean (%)'],v.folds.map(x=>[x.target_start,x.target_end,x.outcome_end,x.candidates,x.estimated_pct,x.actual_pct,x.baseline_pct]));
}
function renderRelationship(host,r){
 host.append(node('p',r.method),node('p','Separate stored snapshots; corporate actions and calendar not verified.'));
 labTable(host,['Lag (matched observations)','Pairs','Correlation'],r.lags.map(x=>[x.lag,x.pairs,x.correlation]));
 labTable(host,['Matched observations','Start','End','Left (%)','Right (%)','Relative strength (%)'],r.relative_strength.map(x=>[x.observations,x.start,x.end,x.left_pct,x.right_pct,x.relative_pct]));
 labTable(host,['Start','End','Left return (%)','Right return (%)'],r.observations.map(x=>[x.start,x.end,x.left_pct,x.right_pct]));
}
function renderEvidence(r){
 const e=r.advanced_evidence;if(!e||!r.instrument||!r.bars.length)return;
 labReport=r;labSaved=null;$('labEvidence').hidden=false;$('labSave').disabled=false;$('labExport').disabled=true;
 $('labEvidenceStatus').textContent='Evidence SHA-256 '+r.evidence_sha256+' · '+e.version;
 const host=$('labEvidenceViews');host.replaceChildren();
 const m=e.movement;
 if(m){
  const part=evidenceSection(host,'Market movement decomposition','Arithmetic attribution in percentage points, not causal market attribution. Select a contribution to inspect the calculation.');
  part.append(node('p','Observed total '+m.total_pct+'% · Rounding residual '+m.rounding_residual_pp+' pp'));
  for(const c of m.components){const btn=node('button',c.name+': '+c.contribution_pp+' pp');btn.type='button';btn.onclick=()=>movementDetail(m,c);part.append(btn);}
 }
 const micro=e.microscope;
 if(micro){
  const part=evidenceSection(host,'Market Microscope · latest observed bar','OHLC anatomy; close location is unavailable for a zero range.');
  labTable(part,['Measure','Value'],Object.entries(micro));
 }
 const telescope=evidenceSection(host,'Market Telescope','Close-to-close observed horizon returns; not annualized.');
 labTable(telescope,['Observations','Start','End','Return (%)'],e.telescope.map(x=>[x.observations,x.start,x.end,x.return_pct]));
 const dna=evidenceSection(host,'Historical Instrument DNA','Five-return vector matches against disjoint older windows; no future outcome forecast. Candidates: '+e.dna.candidates);
 labTable(dna,['Start','End','RMS distance (pp)','Observed returns (%)'],e.dna.matches.map(x=>[x.start,x.end,x.distance_pp,x.returns_pct.join(', ')]));
 renderDNAValidation(dna,e.dna);
 const dist=evidenceSection(host,'Historical return distribution','Empirical frequencies, not calibrated future probabilities. Samples: '+e.distribution.samples);
 renderDistributionEvidence(dist,e.distribution);
 const fin=evidenceSection(host,'Matched financial ratios','Only same-period, same-source, matching known units; no division by nonpositive denominator.');
 labTable(fin,['Measure','Frequency','Period','Value','Unit','Evidence status'],e.financial_ratios.map(x=>[x.metric,x.frequency,x.period,x.value,x.unit,x.reason??'Matched']));
 const timeline=evidenceSection(host,'Historical evidence timeline','Exact source acquisition timestamps, no fabricated observations.');
 labTable(timeline,['Observation','Close','Volume','Acquired'],e.timeline.map(x=>[x.day,x.close,x.volume,x.fetched_at]));
 for(const note of e.limitations)host.append(node('p',note));
}
function exportResearch(saved){
 const data={format:'green-bull-research-v1',report_id:saved.report_id,created_at:saved.created_at,evidence_sha256:saved.evidence_sha256,canonical_json:saved.canonical_json};
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
 try{const a=node('a','');a.href=url;a.download='greenbull-research-'+saved.report_id+'.json';document.body.append(a);a.click();a.remove();}
 finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
}
const labReceiptId=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const labReceiptDigest=/^[a-f0-9]{64}$/;
function validLabReceipt(r,digest){
 return !!r&&typeof r.report_id==='string'&&labReceiptId.test(r.report_id)&&
  typeof digest==='string'&&labReceiptDigest.test(digest)&&r.evidence_sha256===digest&&
  typeof r.created_at==='string'&&Number.isFinite(Date.parse(r.created_at));
}
async function exactLabRead(receipt,expected,selection){
 const hash=expected.evidence_sha256??expected.digest;
 if(!validLabReceipt(receipt,hash)||receipt.report_id!==expected.report_id||
    receipt.created_at!==expected.created_at||receipt.private!==true||typeof receipt.canonical_json!=='string'||
    !selection)throw Error('Invalid immutable research receipt');
 const bytes=new TextEncoder().encode(receipt.canonical_json);
 if(bytes.length>524288||!globalThis.crypto?.subtle)throw Error('Research snapshot integrity unavailable');
 const digest=Array.from(new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
 if(digest!==hash)throw Error('Research snapshot digest mismatch');
 const report=JSON.parse(receipt.canonical_json);
 if(report?.symbol!==selection.symbol||report.exchange!==selection.exchange||report.timeframe!==selection.timeframe||
    (selection.window!==undefined&&report.window!==selection.window)||(selection.as_of!==undefined&&report.as_of!==selection.as_of)||
    report.live!==false||report.execution_eligible!==false||!Array.isArray(report.bars))throw Error('Invalid immutable research scope');
 return report;
}
$('labSave').onclick=async()=>{
 if(!labReport||!researchViewActive())return;
 const report=labReport,gen=epoch,rev=labRequest;$('labSave').disabled=true;
 labSaved=null;$('labExport').disabled=true;
 const current=()=>gen===epoch&&rev===labRequest&&labReport===report&&researchViewActive();
 try{
  const selection={symbol:report.symbol,exchange:report.exchange,timeframe:report.timeframe,window:report.window};
  const saved=await api('/api/workspace/research/save',{selection,evidence_sha256:report.evidence_sha256});
  if(!current())return;
  if(!validLabReceipt(saved,report.evidence_sha256))throw Error('Invalid immutable research save receipt');
  labSaved=saved;$('labExport').disabled=false;$('labEvidenceStatus').textContent='Immutable snapshot saved · '+saved.evidence_sha256;
  refreshResearchLibrary();
 }catch(e){if(current())$('labEvidenceStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===labRequest)$('labSave').disabled=false;}
};
$('labExport').onclick=async()=>{
 if(!labSaved||!labReport||!researchViewActive())return;
 const gen=epoch,rev=labRequest,saved=labSaved,report=labReport;
 const current=()=>gen===epoch&&rev===labRequest&&labSaved===saved&&labReport===report&&researchViewActive();
 try{
  const r=await api('/api/workspace/research/read',{report_id:saved.report_id});
  if(!current())return;
  await exactLabRead(r,saved,report);
  if(current())exportResearch(r);
 }catch(e){if(current())$('labEvidenceStatus').textContent=e.message;}
};
async function refreshResearchLibrary(){
 if(!researchViewActive())return;
 indexReplayReset();if(typeof optionReplayReset==='function')optionReplayReset();
 const gen=epoch,rev=++labLibraryRevision;$('labLibraryRefresh').disabled=true;
 try{
  const r=await api('/api/workspace/research/library');if(gen!==epoch||rev!==labLibraryRevision||!researchViewActive())return;
  if(r.private!==true||!Array.isArray(r.items)||r.items.length>100||
     !r.items.every(item=>item&&labReceiptId.test(item.report_id??'')&&labReceiptDigest.test(item.digest??'')&&
       typeof item.created_at==='string'&&Number.isFinite(Date.parse(item.created_at)))||
     new Set(r.items.map(item=>item.report_id)).size!==r.items.length)throw Error('Invalid private research library receipt');
  $('labLibrary').replaceChildren();$('labLibraryStatus').textContent=r.items.length+' private reports';
  optionTermControls($('labLibrary'),r.items,()=>gen===epoch&&rev===labLibraryRevision&&researchViewActive());
  for(const item of r.items){
   const row=node('article','');row.append(node('strong',item.exchange+' '+item.symbol+' · '+item.timeframe+' · '+item.as_of),node('p',item.created_at+' · '+item.digest));
   const btn=node('button','Export immutable report');btn.type='button';btn.onclick=async()=>{
    const current=()=>gen===epoch&&rev===labLibraryRevision&&row.isConnected&&researchViewActive();
    if(!current())return;btn.disabled=true;
    try{
     const receipt=await api('/api/workspace/research/read',{report_id:item.report_id});if(!current())return;
     await exactLabRead(receipt,item,item);if(current())exportResearch(receipt);
    }catch(e){if(current())$('labLibraryStatus').textContent=e.message;}
    finally{btn.disabled=false;}
   };
   const view=node('button','View saved evidence');view.type='button';view.onclick=async()=>{
    const current=()=>gen===epoch&&rev===labLibraryRevision&&row.isConnected&&researchViewActive();
    if(!current())return;view.disabled=true;
    try{
     const saved=await api('/api/workspace/research/read',{report_id:item.report_id});
     if(!current())return;
     const report=await exactLabRead(saved,item,item);if(!current())return;
     $('labDetailTitle').textContent='Saved evidence · '+report.exchange+' '+report.symbol;
     $('labDetailBody').replaceChildren(node('p','Immutable snapshot · '+saved.created_at),node('p','SHA-256 '+saved.evidence_sha256),
        node('p',report.snapshot_kind==='scan_result_snapshot_v1'?report.bars.length+' selected scan rows · '+report.as_of:report.snapshot_kind==='option_archive_snapshot_v1'?report.timeline.length+' shared observed minutes · '+report.series.length+' exact option contracts':report.bars.length+' observed bars · '+report.timeframe+' · '+report.as_of),node('p','Original report; not recalculated or live.'));
     if(report.snapshot_kind==='selected_lab_project_package_v1')$('labDetailBody').replaceChildren(node('p','Immutable selected project package · '+report.artifacts.length+' panels · '+report.source_reports.length+' typed pinned-source projections'),node('p','SHA-256 '+saved.evidence_sha256),node('p','Selected visible panels only; not the entire project.'));
     const pre=node('pre',JSON.stringify(report,null,2));$('labDetailBody').append(pre);
     if(!$('labDetail').open)$('labDetail').showModal();
    }catch(e){if(current())$('labLibraryStatus').textContent=e.message;}
    finally{view.disabled=false;}
   };
   if(item.exchange==='OPTION_ARCHIVE'&&item.timeframe==='intraday'){
    const replay=node('button','Replay retained option session');replay.type='button';replay.onclick=async()=>{
     const selection=labRequest,current=()=>gen===epoch&&rev===labLibraryRevision&&selection===labRequest&&row.isConnected&&researchViewActive();
     if(!current())return;replay.disabled=true;
     try{await optionReplayOpenItem(item,current);}finally{replay.disabled=false;}
    };row.append(replay);
   }
   if(item.exchange==='INDEX'&&item.timeframe==='intraday'){
    const replay=node('button','Replay retained minutes');replay.type='button';replay.onclick=async()=>{
     const selection=labRequest,current=()=>gen===epoch&&rev===labLibraryRevision&&selection===labRequest&&row.isConnected&&researchViewActive();
     if(!current())return;replay.disabled=true;
     try{await indexReplayOpenItem(item,current);}finally{replay.disabled=false;}
    };
    row.append(replay);
   }
   const recipient=node('input','');recipient.maxLength=64;recipient.setAttribute('aria-label','Research recipient '+item.symbol);
   const share=dockButton('Share saved evidence',async()=>{
    if(gen!==epoch||rev!==labLibraryRevision||!recipient.value.trim())return;
    const name=recipient.value.trim();
    if(!confirm(item.timeframe==='project_package'?'Share this exact selected package, reviewed selected authored text and included typed source projections with '+name+' for up to 24 hours? Confirm you have reviewed the packet and may redistribute its data.':'Share this exact saved report with '+name+' for up to 24 hours? Confirm you may redistribute its source data.'))return;
    share.disabled=true;
    try{const grant=await api('/api/workspace/research/shares/create',{report_id:item.report_id,recipient:name});if(gen!==epoch||rev!==labLibraryRevision)return;
     $('labLibraryStatus').textContent='Shared read-only with '+grant.recipient+' · expires '+grant.expires_at;recipient.value='';refreshResearchShares();
    }catch(e){if(gen===epoch&&rev===labLibraryRevision)$('labLibraryStatus').textContent=e.message;}
    finally{if(row.isConnected)share.disabled=false;}
   });
   const recipientLabel=node('label','Recipient username');recipientLabel.append(recipient);
   row.append(view,btn,recipientLabel,share);$('labLibrary').append(row);
  }
 }catch(e){if(gen===epoch&&rev===labLibraryRevision)$('labLibraryStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===labLibraryRevision)$('labLibraryRefresh').disabled=false;}
}
$('labLibraryRefresh').onclick=refreshResearchLibrary;
async function refreshResearchShares(){
 if(!researchViewActive())return;
 const gen=epoch,rev=++labShareRevision,host=$('labShares'),status=$('labSharesStatus');host.replaceChildren();$('labSharesRefresh').disabled=true;
 const valid=()=>gen===epoch&&rev===labShareRevision;
 try{
  const r=await api('/api/workspace/research/shares');if(!valid())return;
  status.textContent=r.items.length+' active read-only research shares';
  for(const item of r.items){
   const row=node('article','');row.append(node('strong',item.direction+' · '+item.exchange+':'+item.symbol),node('p','Expires '+item.expires_at+' · '+item.evidence_sha256));
   if(item.direction==='outgoing'){
    row.append(node('p','Recipient ID '+item.recipient_id),dockButton('Revoke research share',async()=>{
     if(!valid()||!confirm('Revoke future access to this saved research?'))return;
     try{await api('/api/workspace/research/shares/revoke',{share_id:item.share_id});if(valid())refreshResearchShares();}
     catch(e){if(valid())status.textContent=e.message;}
    }));
   }else{
    row.append(dockButton('Read shared evidence',async()=>{
     if(!valid())return;
     try{const receipt=await api('/api/workspace/research/shares/read',{share_id:item.share_id});if(!valid())return;
      if(receipt.permission!=='read_only'||receipt.execution_eligible!==false||receipt.evidence_sha256!==item.evidence_sha256)throw Error('Invalid research share receipt');
      $('labDetailTitle').textContent='Shared read-only evidence · '+receipt.report.symbol;
      $('labDetailBody').replaceChildren(node('p','Immutable saved report · '+receipt.created_at+' · expires '+receipt.expires_at),node('p','SHA-256 '+receipt.evidence_sha256),node('pre',JSON.stringify(receipt.report,null,2)));
      if(!$('labDetail').open)$('labDetail').showModal();
     }catch(e){if(valid())status.textContent=e.message;}
    }));
   }host.append(row);
  }
 }catch(e){if(valid())status.textContent=e.message;}
 finally{if(valid())$('labSharesRefresh').disabled=false;}
}
$('labSharesRefresh').onclick=refreshResearchShares;
$('labCompareForm').oninput=()=>{labComparison++;$('labCompareResults').replaceChildren();$('labCompareStatus').textContent='';$('labCompareForm').querySelector('button').disabled=false;};
const labSameMember=(a,b)=>a?.symbol===b.symbol&&a.exchange===b.exchange;
function validLabComparison(r,selection){
 const count=n=>Number.isSafeInteger(n)&&n>=0&&n<=119;
 const number=v=>typeof v==='string'&&/^-?[0-9]+(?:[.][0-9]+)?$/.test(v)&&Number.isFinite(Number(v));
 const correlation=(v,n)=>v===null||(n>=10&&number(v)&&Math.abs(Number(v))<=1);
 const day=s=>typeof s==='string'&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(s)&&
  Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
 if(!r||!labSameMember(r.left,selection.left)||!labSameMember(r.right,selection.right)||
    r.source!=='stored_yahoo_daily'||r.snapshot_atomic!==false||r.corporate_actions_verified!==false||r.calendar_verified!==false||
    r.live!==false||r.execution_eligible!==false||!count(r.pairs)||!count(r.left_returns)||!count(r.right_returns)||
    r.pairs>Math.min(r.left_returns,r.right_returns)||!correlation(r.correlation,r.pairs)||
    !Array.isArray(r.observations)||r.observations.length!==r.pairs||typeof r.method!=='string'||
    !Array.isArray(r.lags)||r.lags.length!==7||!Array.isArray(r.relative_strength)||r.relative_strength.length!==4)
  return false;
 let previous=null;
 for(const row of r.observations){
  if(!row||!day(row.start)||!day(row.end)||row.start>=row.end||(previous!==null&&row.start<previous)||
     !number(row.left_pct)||!number(row.right_pct))return false;
  previous=row.end;
 }
 return r.lags.every((row,i)=>row&&row.lag===[-5,-2,-1,0,1,2,5][i]&&count(row.pairs)&&row.pairs<=r.pairs&&
  (row.lag!==0||(row.pairs===r.pairs&&row.correlation===r.correlation))&&correlation(row.correlation,row.pairs))&&
  r.relative_strength.every((row,i)=>row&&row.observations===[1,5,20,60][i]&&
   ((row.start===null&&row.end===null&&row.left_pct===null&&row.right_pct===null&&row.relative_pct===null)||
    (row.observations<=r.pairs&&day(row.start)&&day(row.end)&&row.start<row.end&&
      number(row.left_pct)&&number(row.right_pct)&&number(row.relative_pct))));
}
$('labCompareForm').onsubmit=async event=>{
 event.preventDefault();if(!researchViewActive())return;
 const gen=epoch,rev=++labComparison,button=$('labCompareForm').querySelector('button');
 const selection={left:{symbol:$('labLeft').value.trim().toUpperCase(),exchange:$('labLeftExchange').value},right:{symbol:$('labRight').value.trim().toUpperCase(),exchange:$('labRightExchange').value}};
 const valid=x=>['NSE','BSE'].includes(x.exchange)&&/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(x.symbol);
 const status=$('labCompareStatus'),host=$('labCompareResults'),current=()=>gen===epoch&&rev===labComparison&&researchViewActive();
 host.replaceChildren();button.disabled=false;
 if(!valid(selection.left)||!valid(selection.right)||labSameMember(selection.left,selection.right)){
  status.textContent='Choose two distinct valid exchange instruments.';return;
 }
 button.disabled=true;status.textContent='Matching observed return intervals…';
 try{
  const r=await api('/api/workspace/research/compare',selection);if(!current())return;
  if(!validLabComparison(r,selection))throw Error('Invalid stored comparison evidence');
  renderRelationship(host,r);
  status.textContent=r.left.exchange+':'+r.left.symbol+' vs '+r.right.exchange+':'+r.right.symbol+' · '+r.pairs+' matched pairs · Pearson '+(r.correlation??'Unavailable');
 }catch(e){if(current()){host.replaceChildren();status.textContent=e.message;}}
 finally{if(gen===epoch&&rev===labComparison)button.disabled=false;}
};
""" + """
function labWindowControls(){
 const minute=$('labTimeframe').value==='intraday';
 const choices=minute?[5,10,20]:[20,60,120];
 $('labWindow').replaceChildren(...choices.map(n=>new Option(n,n)));
 $('labWindow').value=minute?'5':'120';
}
function labSourceControls(){
 const index=$('labExchange').value==='INDEX';
 $('labIndexHint').hidden=!index;
 const choices=DESK_CALENDAR_FRAMES.map(([value,label])=>new Option(label,value));
 if(index)choices.unshift(new Option('1 minute','intraday'));
 $('labTimeframe').replaceChildren(...choices);
 labWindowControls();
}
$('labExchange').onchange=()=>{clearLab();labSourceControls();};
$('labTimeframe').onchange=()=>{clearLab();labWindowControls();};
function renderDistributionEvidence(host,d){
 labTable(host,['Lower (%)','Upper (%)','Count','Frequency (%)','Wilson low (%)','Wilson high (%)'],d.bins.map(x=>[x.lower??'−∞',x.upper??'+∞',x.count,x.frequency_pct,x.wilson_low_pct,x.wilson_high_pct]));
 if(!d.calibration){host.append(node('p','Calibration unavailable for this older saved snapshot.'));return;}
 const c=d.calibration;host.append(node('p',d.uncertainty),node('h4','Chronological probability reliability'),node('p',c.method),node('p','Holdouts '+c.samples+' · Brier '+(c.brier??'Unavailable')+' · uniform baseline '+(c.uniform_brier??'Unavailable')+' · not a calibrated forecast.'));
 labTable(host,['Probability lower (%)','Upper (%)','Count','Mean model probability (%)','Observed frequency (%)'],c.reliability.map(x=>[x.lower_pct,x.upper_pct,x.count,x.mean_probability_pct,x.observed_frequency_pct]));
}
function renderChartXray(r){
 const host=$('labXray'),rows=r.advanced_evidence?.xray||[];
 const useCandles=$('labChart').closest('#t-quant-analysis')&&Array.isArray(r.bars)&&r.bars.length>0;
 const chart=(inspect)=>{
  if(!useCandles)return researchChart(r.bars,$('labChart'),$('labCursor'),r.timeframe,inspect);
  const root=$('labChart'),plot=node('div',''),byTime=new Map();
  root.replaceChildren(plot);
  for(const [i,b] of r.bars.entries()){
   const t=deskIsoDay(r.timeframe==='daily'?b.day:b.period_start);
   if(t!==null)byTime.set(t,[b,i]);
  }
  const select=(b,i)=>{
   $('labCursor').textContent=(b.day??b.period_start)+' · O '+b.open+' H '+b.high+' L '+b.low+' C '+b.close+
      ' · Volume '+(b.volume??'Unavailable');
   inspect?.(b,i);
  };
  labStoredRenderer=new DeskCandleChart(plot,{onCursor:t=>{const row=byTime.get(t);if(row)select(...row);}});
  labStoredRenderer.updateStored(r,r.timeframe);
  if(!labStoredRenderer.bars.length){
   labStoredRenderer.dispose();labStoredRenderer=null;
   return researchChart(r.bars,root,$('labCursor'),r.timeframe,inspect);
  }
  return i=>{const b=r.bars[i];if(!b)return;select(b,i);
   const t=deskIsoDay(r.timeframe==='daily'?b.day:b.period_start);
   if(t!==null)labStoredRenderer?.setLinkedCursor(t);
  };
 };
 host.replaceChildren();host.hidden=!rows.length;
 if(!rows.length){chart(null);return;}
 const pick=node('select',''),label=node('label','Inspect observation');pick.setAttribute('aria-label','X-Ray observation');
 for(const [i,row] of rows.entries())pick.append(new Option(row.day,String(i)));
 label.append(pick);const detail=node('div','');detail.setAttribute('aria-live','polite');
 host.append(node('h4','Market X-Ray'),node('p','Select a chart point or date. Latest stored revisions, not a point-in-time claim.'),label,detail);
 let selectedIndex=-1,insightVersion=0;
 const inspect=(bar,i)=>{
  const x=rows[i];if(i===selectedIndex&&x?.day===bar.day)return;selectedIndex=i;insightVersion++;detail.replaceChildren();if(!x||x.day!==bar.day){detail.textContent='Exact observation evidence unavailable';return;}
  pick.value=String(i);detail.append(node('p',r.exchange+':'+r.symbol+' · '+r.timeframe+' · '+x.day+' · '+r.source),node('p','Source acquired '+(x.anatomy.fetched_at??'Unavailable')+' · Evidence SHA-256 '+r.evidence_sha256));
  labTable(detail,['OHLC anatomy','Value'],Object.entries(x.anatomy));
  labTable(detail,['Volume evidence','Value'],[['Relative to prior 20 observed bars',x.relative_volume20],['Prior observation count',x.prior_volume_samples],['Prior volume mean',x.prior_volume_mean]]);
  labTable(detail,['Horizon observations','Start','End','Return (%)'],x.horizons.map(h=>[h.observations,h.start,h.end,h.return_pct]));
  if(x.movement)for(const component of x.movement.components)detail.append(scanButton(component.name+': '+component.contribution_pp+' pp',()=>movementDetail(x.movement,component)));
  else detail.append(node('p','No prior observation available for movement decomposition.'));
  const read=node('button','Read selected prefix metrics'),out=node('div','');read.type='button';out.setAttribute('role','status');out.setAttribute('data-xray-prefix','');
  detail.append(node('p','Optional explicit read: 30 canonical descriptive context metrics for this selected observation only, not 30 independent trading indicators.'),read,out);
  read.onclick=async()=>{
   const gen=epoch,rev=labRequest,request=++insightVersion,day=x.day,selected=i;
   const current=()=>gen===epoch&&rev===labRequest&&request===insightVersion&&selectedIndex===selected&&labReport===r&&researchViewActive()&&out.isConnected;
   if(!current())return;read.disabled=true;out.textContent='Calculating exact selected prefix…';
   const selection={exchange:r.exchange,symbol:r.symbol,timeframe:r.timeframe,window:r.window},saved=labSaved?.evidence_sha256===r.evidence_sha256&&labReceiptId.test(labSaved.report_id??'')?labSaved.report_id:null;
   try{
    const v=await api('/api/workspace/research/xray',{selection,evidence_sha256:r.evidence_sha256,report_id:saved,day});
    if(!current())return;
    if(v?.version!=='selected_prefix_metrics_v1'||v.live!==false||v.execution_eligible!==false||v.source!==r.source||v.report_id!==saved||v.source_report_sha256!==r.evidence_sha256||v.selected_day!==day||v.prefix_observations!==i+1||!labReceiptDigest.test(v.prefix_sha256??'')||!labReceiptDigest.test(v.evidence_sha256??'')||Object.keys(selection).some(k=>v[k]!==selection[k])||!Array.isArray(v.metrics)||v.metrics.length!==30||new Set(v.metrics.map(m=>m.key)).size!==30||!v.metrics.every(m=>m&&typeof m.label==='string'&&['available','unavailable'].includes(m.state)&&(m.state==='unavailable'?m.value===null:m.value!==null))||!Number.isSafeInteger(v.available)||!Number.isSafeInteger(v.unavailable)||v.available!==v.metrics.filter(m=>m.state==='available').length||v.unavailable!==v.metrics.filter(m=>m.state==='unavailable').length||v.available+v.unavailable!==30)throw Error('Invalid selected prefix evidence');
    out.replaceChildren(node('h4','Selected prefix metrics · '+day),node('p',v.prefix_observations+' observations · '+v.available+' available · '+v.unavailable+' unavailable'),node('p','Prefix SHA-256 '+v.prefix_sha256),node('p',v.method));
    labTable(out,['Group','Canonical metric','Value','Unit','State'],v.metrics.map(m=>[m.group,m.label,m.value,m.unit,m.state]));
    out.append(node('p','Session-dependent studies unavailable: '+(v.session_studies?.studies||[]).join(', ')+'. Reviewed intraday observations required.'));
    for(const note of v.context_limits||[])out.append(node('p',note));
   }catch(e){if(current())out.textContent='Selected prefix unavailable · '+(e.message==='research_changed_refresh'?'Stored evidence changed; refresh research first.':e.message==='xray_observation_unavailable'?'No exact selected observation is retained in this report.':e.message);}
   finally{if(current())read.disabled=false;}
  };
 };
 const select=chart(inspect);pick.onchange=()=>select?.(Number(pick.value));
}
function renderIndexArchiveEvidence(r){
 const host=$('labEvidenceViews'),status=$('labEvidenceStatus'),scope=r.source_scope;
 labReport=null;labSaved=null;$('labEvidence').hidden=false;$('labSave').disabled=true;$('labExport').disabled=true;
 host.replaceChildren();
 const last=r.chart_minutes?.at?.(-1),first=r.chart_minutes?.[0];
 const valid=r.snapshot_kind==='index_archive_snapshot_v1'&&r.snapshot_saveable===true&&
  r.exchange==='INDEX'&&r.timeframe==='intraday'&&['N50','BN','FIN','SEN'].includes(r.symbol)&&[5,10,20].includes(r.window)&&
  r.source==='legacy_gb_spot'&&r.live===false&&r.execution_eligible===false&&r.point_in_time_verified===false&&
  typeof r.evidence_sha256==='string'&&labReceiptDigest.test(r.evidence_sha256)&&
  typeof r.source_snapshot_sha256==='string'&&labReceiptDigest.test(r.source_snapshot_sha256)&&
  Array.isArray(r.bars)&&r.bars.length>0&&r.bars.length<=120&&
  Array.isArray(r.chart_minutes)&&r.chart_minutes.length>0&&r.chart_minutes.length<=480&&
  typeof r.as_of==='string'&&/(?:Z|[+]00:00)$/.test(r.as_of)&&Number.isSafeInteger(last?.close_ms)&&
  Date.parse(r.as_of)===last.close_ms&&scope?.exchange===r.exchange&&scope.symbol===r.symbol&&
  scope.source===r.source&&scope.interval_seconds===60&&scope.window_days===r.window&&
  scope.retained_chart_only===true&&scope.source_acquisition_available===false&&
  scope.observation_basis==='completed_minute_close_retrospective'&&
  scope.retained_chart_observations===r.chart_minutes.length&&Number.isSafeInteger(scope.archive_observations)&&
  scope.archive_observations>=scope.retained_chart_observations&&scope.last_observed_close_ms===last.close_ms&&
  Number.isSafeInteger(first?.close_ms)&&scope.first_observed_close_ms===first.close_ms;
 if(!valid){
  status.textContent='Exact archived minute snapshot unavailable for saving. No saved evidence receipt.';
  return;
 }
 labReport=r;$('labSave').disabled=false;
 status.textContent='Archived minute snapshot · Evidence SHA-256 '+r.evidence_sha256;
 const part=evidenceSection(host,'Immutable index-minute research evidence',
   'Retrospective retained archive only. Original source acquisition timestamps unavailable; not point-in-time verified, live, or execution eligible.');
 labTable(part,['Measure','Evidence'],[
  ['Instrument',r.exchange+' '+r.symbol],['Source',r.source],['Archive days requested',r.window],
  ['Observed archive minutes',scope.archive_observations],['Retained chart rows',scope.retained_chart_observations],
  ['Scope first day',scope.scope_first_day],['Scope last day',scope.scope_last_day],['Last observed close (UTC)',r.as_of],
  ['Source snapshot SHA-256',r.source_snapshot_sha256],['Evidence SHA-256',r.evidence_sha256]]);
}
function renderLab(r){
 if(r.timeframe==='intraday'){
  $('labStatus').textContent=[r.symbol,r.source,r.observations+' stored minutes',r.sessions+' observed sessions',
    r.first&&r.first+' to '+r.last+' IST'].filter(Boolean).join(' · ');
  const host=$('labChart');host.replaceChildren();
  const selector=document.createElement('select');selector.setAttribute('aria-label','Stored chart timeframe');
  for(const tf of DESK_CHART_TIMEFRAMES)selector.append(new Option(tf===3600?'1H':tf/60+'m',String(tf)));
  const plot=node('div','');host.append(selector,plot);
  labStoredRenderer=new DeskCandleChart(plot);labStoredRenderer.updateStoredMinutes(r);
  selector.onchange=()=>labStoredRenderer?.setTimeframe(Number(selector.value));
  $('labCursor').textContent='Latest '+(r.chart_minutes?.length||0)+' stored minute observations · source '+r.source+' · no live mapping';
  const time=labPanel('Time & Cycle','Observed one-minute open-to-close returns grouped into half-hour IST buckets. Each observed minute counts once. The candle chart uses up to 480 stored minutes, with local timeframe switching. Calendar completeness and original provider identity are unverified. Multiple comparisons and uneven samples limit inference.');
  time.open=true;
  labTable(time,['Bucket (IST)','Sample','Mean (%)','Minimum (%)','Maximum (%)'],r.buckets.map(b=>[b.start,b.count,b.mean_pct,b.min_pct,b.max_pct]));
  const cycle=r.cycle_evidence;
  if(cycle){
   time.append(node('p',cycle.method));
   labTable(time,['Calendar basis','Bucket IST','Sessions','Sample','Mean %','Median %','Std dev %','Known volume','Missing volume','Reported volume'],
    cycle.buckets.map(x=>[x.calendar,x.start,x.sessions,x.count,x.mean_pct,x.median_pct,x.std_pct,x.known_volume,x.missing_volume,x.observed_volume]));
   labTable(time,['Calendar basis','Contiguous minutes','Pairs','Mean %','Median %','Std dev %','Positive','Negative'],
    cycle.horizons.map(x=>[x.calendar,x.lag_minutes,x.count,x.mean_pct,x.median_pct,x.std_pct,x.positive,x.negative]));
   labTable(time,['Observed day','Calendar basis','Observed minutes','Reviewed expected','Missing'],
    cycle.coverage.map(x=>[x.day,x.calendar,x.observations,x.expected_minutes,x.missing_minutes]));
   time.append(node('p',cycle.excluded_minutes+' observations outside reviewed or nominal spans; not used in cycle calculations.'));
  }
  const replay=r.stress_replay;
  if(replay){
   const stress=labPanel('Historical price stress replay','Archive only · observed 1/5 minute bucket returns, nominal session, warning 0.75%, critical 1.50%. Gaps are unavailable for the affected window; source coverage unverified. Not a live alert or protection action.');
   labTable(stress,['Sample classification','Count'],Object.entries(replay.counts));
   labTable(stress,['Time (IST)','Direction','Severity','Observed return (%)','Minute buckets'],replay.events.map(e=>[new Date(e.last_ms).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}),e.direction,e.state,e.return_pct,e.minutes]));
  }
  renderIndexArchiveEvidence(r);
  return;
 }
 if(r.exchange==='INDEX'){
  const host=$('labChart'),count=r.chart_periods?.length??0;host.replaceChildren();
  $('labStatus').textContent=[r.symbol,r.source,r.timeframe,count+' verified stored periods','Not live'].join(' · ');
  $('labCursor').textContent=count?'Completed regular reviewed archive only · no live instrument or contract mapping.':'No verified completed periods for this stored index.';
  if(!count)return;
  const plot=node('div','');host.append(plot);labStoredRenderer=new DeskCandleChart(plot);
  labStoredRenderer.updateStored(r,r.timeframe);
  const t=labPanel('Period-matched historical research','Uses the latest contiguous verified periods only. Incomplete periods, option contracts, and the current period are not used.');
  t.open=true;
  labTable(t,['Measure','Value'],Object.entries(r.technical??{}));
  return;
 }
 const quality=r.quality, id=r.instrument;
 $('labStatus').textContent=[r.exchange+' '+r.symbol,id?.isin??r.status.replaceAll('_',' '),
   r.source.replaceAll('_',' '),r.timeframe,quality.observations+' observations',
   quality.first_day&&quality.first_day+' to '+quality.last_day,
   quality.calendar_age_days!==null&&quality.calendar_age_days+' days since last observation'].filter(x=>x!==null&&x!==false).join(' · ');
 if(!id)return;
 if(r.period_quality&&!r.bars.length)$('labCursor').textContent='No verified completed periods for this instrument.';
 renderChartXray(r);
 const t=r.technical;
 const trend=labPanel('Technical & Trend Genesis','Support and resistance use the previous 20 observed lows and highs. The closing price tests that range. SMA uses closing prices and Wilder RSI uses 14 changes. The 90-observation trend fits log closes by least squares.');
 labTable(trend,['Measure','Value'],[
  ['Prior support',t.prior20_low],['Prior resistance',t.prior20_high],['Closing breakout',t.breakout],
  ['5-observation momentum (%)',t.change_5_observations_pct],['SMA 20',t.sma20],['SMA 50',t.sma50],['RSI 14',t.rsi14],
  ['Log trend slope (% per observation)',t.trend90_log_slope_pct],['Log trend R²',t.trend90_r2]]);
 if($('labChart').closest('#t-quant-analysis'))trend.open=true;
 renderTrendGenesis(trend,r.trend_genesis);
 const financial=labPanel('Fundamental & Financial','Latest stored value for each metric and reporting frequency. Period end, acquisition and publication can differ. Provider-native statement units are shown only when known.');
 if(!r.financial.length)financial.append(node('p','No stored financial or ownership facts for this instrument.'));
 labTable(financial,['Dataset','Metric','Value','Unit','Period','Published','Observed','Source','Revision'],r.financial.map(f=>[f.dataset,f.metric,f.value,f.unit,f.period,f.published_day,f.observed_at,f.source,f.version]));
 renderFundamentalEvidence(financial,r.fundamental_evidence);
 const v=r.volume,liquidity=labPanel('Volume & Liquidity','Relative volume divides the latest 5-observation mean by the 50-observation mean. The profile assigns each bar’s reported volume to its closing-price bin. Trade-level volume at price, order flow and market depth are unavailable.');
 labTable(liquidity,['Measure','Value'],[['5/50 relative volume',v.volume_ratio5_50],['Mean close × volume (60)',v.mean_turnover_proxy60],
  ['Amihud proxy × 10⁹ (60)',v.amihud60_scaled],['Missing volume',v.missing],['Observed zero volume',v.zero]]);
 labTable(liquidity,['Lower price','Upper price','Known bars','Unknown bars','Observed volume'],v.profile.map(b=>[b.lower,b.upper,b.known,b.missing,b.volume]));
 renderParticipationEvidence(liquidity,v);
 const time=labPanel('Time & Cycle','Buckets summarize observed open-to-close changes by weekday (daily) or month of the last observation (weekly). Return autocorrelation uses paired observation lags with at least 10 pairs. Gaps, short samples and multiple comparisons limit interpretation. For minute distributions, select the index-minute archive and its exact index key.');
 renderCycleEvidence(time,r.time);
 const vol=r.volatility,dist=vol.distribution;
 const regime=labPanel('Volatility & Regime','Realized volatility uses the sample deviation of 20 observed returns. Expansion uses the mean true-range ratio over 10 and 50 observations. Regime and rolling log-volatility percentiles require 120 observations. Contract-matched implied volatility is unavailable.');
 labTable(regime,['Measure','Value'],[['Realized volatility per observation (%)',vol.realized20_pct],
  ['Range expansion / contraction (10/50)',vol.range_ratio10_50],['Regime',vol.regime],
  ['Rolling log-volatility median (%)',dist?.log_vol_median_pct],['Rolling log-volatility P70 (%)',dist?.log_vol_p70_pct]]);
 renderRegimeEvidence(regime,vol);
 const fusion=labPanel('Master Research Fusion','Independent readings from the selected observations and the latest available financial facts. Sample windows and filing dates differ. Session coverage and corporate actions are unverified.');
 fusion.open=true;
 const e=r.fusion.evidence;
 labTable(fusion,['Evidence','Reading'],[['Closing breakout',e.technical],['Financial facts available',e.financial],
  ['Relative volume (5/50)',e.volume],['Seasonality buckets',e.time],['Realized volatility (%)',e.volatility]]);
 if(r.fusion.price_volume)fusion.append(node('p',r.fusion.price_volume));
 fusion.append(node('p',r.fusion.available+' of 5 readings available · '+r.fusion.seasonal_samples+' seasonality observations.'));
 if(r.fusion.regime)fusion.append(node('p','Historical regime: '+r.fusion.regime));
 if(r.fusion.financial_datasets.length)fusion.append(node('p','Financial coverage: '+r.fusion.financial_datasets.join(', ')));
 renderFusionEvidence(fusion,r.fusion);
 renderEvidence(r);
}
$('labForm').oninput=()=>clearLab();
$('labForm').onsubmit=async event=>{
 event.preventDefault();if(!researchViewActive())return;
 clearLab();const request=labRequest,gen=epoch;
 const selection={symbol:$('labSymbol').value.trim().toUpperCase(),exchange:$('labExchange').value,timeframe:$('labTimeframe').value,window:Number($('labWindow').value)};
 $('labStatus').textContent='Loading stored research…';
 try{
  const r=await api('/api/workspace/research',selection);
  if(request!==labRequest||gen!==epoch)return;
  if(r.symbol!==selection.symbol||r.exchange!==selection.exchange||r.timeframe!==selection.timeframe||r.window!==selection.window||r.live!==false||r.execution_eligible!==false)throw Error('Invalid research context');
  renderLab(r);
 }catch(error){if(request===labRequest&&gen===epoch){clearLab();$('labStatus').textContent=error.message;}}
};
""" + lab_dock.JS + index_archive_replay.JS + option_archive_replay.JS + option_term_compare.JS

JS = """
const researchViewActive=()=>!$('workspace').hidden;
""" + DESK_SCAN_ACTIONS_JS + SCAN_JS + ANALYSIS_JS + """
function openCurrentInstrumentResearch(timeframe){
 if(!instrumentSelection||$('workspace').hidden)return;
 const {exchange,symbol}=instrumentSelection;backToWorkspace();
 $('labExchange').value=exchange;labSourceControls();$('labSymbol').value=symbol;
 if(['daily','weekly'].includes(timeframe))$('labTimeframe').value=timeframe;
 $('labForm').requestSubmit();
 $('deskResearch').scrollIntoView({block:'start'});$('labSymbol').focus({preventScroll:true});
}
$('researchLabOpen').onclick=()=>openCurrentInstrumentResearch();
$('researchAISwing').onclick=()=>openCurrentInstrumentResearch('daily');
$('researchAILong').onclick=()=>openCurrentInstrumentResearch('weekly');
"""
CSS += lab_dock.CSS + index_archive_replay.CSS + option_archive_replay.CSS

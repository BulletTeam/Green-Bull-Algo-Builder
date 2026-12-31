"""Owner-scoped canonical math drawing controls on Quant's normal chart."""
HTML = """
<p id="quantDrawingScopeHelp">Saved drawing layouts require an exact catalog instrument identity. Index/contract archive drawing persistence is not available here; no guessed identity or duplicated layout.</p>
<section class="card" id="quantMathDrawings" aria-label="Mathematical chart drawings" hidden>
<h3>Mathematical drawings</h3><p>Anchors are stored as exact price and UTC milliseconds, independent of display style. Touches use loaded observed candle ranges only; not fills or forecast evidence. Current saved layout, not historical edit replay.</p>
<div class="seg" aria-label="Drawing tools">
<button id="quantDrawHorizontal" type="button" class="btn" disabled>Horizontal line</button>
<button id="quantDrawVertical" type="button" class="btn" disabled>Vertical line</button>
<button id="quantDrawTrend" type="button" class="btn" disabled>Trendline</button>
<button id="quantDrawRange" type="button" class="btn" disabled>Price/date range</button>
<button id="quantDrawRectangle" type="button" class="btn" disabled>Rectangle zone</button>
<button id="quantDrawFib" type="button" class="btn" disabled>Fibonacci</button>
<button id="quantDrawChannel" type="button" class="btn" disabled>Parallel channel</button>
<button id="quantDrawClear" type="button" class="btn" disabled>Clear local drawings</button>
<button id="quantDrawSave" type="button" class="btn" disabled>Save drawings</button>
</div><p id="quantDrawStatus" role="status"></p>
</section>
"""
JS = r"""
const quantMathDrawings=(()=>{
 const el=id=>document.getElementById(id),panel=el('quantMathDrawings'),status=el('quantDrawStatus');
 const tools=[['quantDrawHorizontal','horizontal','Tap chart for a price anchor.'],['quantDrawVertical','vertical','Tap chart for a time anchor.'],
  ['quantDrawTrend','trendline','Tap two distinct chart timestamps.'],['quantDrawRange','range','Tap two date/price anchors.'],
  ['quantDrawRectangle','rectangle','Tap two distinct date/price corners.'],['quantDrawFib','fibonacci','Tap two distinct date/price anchors. Levels measure from B toward A.'],
  ['quantDrawChannel','channel','Tap two trendline anchors, then a third point on the parallel boundary.']];
 let active=null,layout=null,busy=false;
 const current=item=>!!item&&active===item&&item.current();
 const fingerprint=drawings=>JSON.stringify(drawings.map(d=>[d.kind,d.anchors.map(a=>[a.time_ms,a.price])]));
 const receipt=(r,id,rev=null)=>!!r&&r.instrument_id===id&&Number.isSafeInteger(r.revision)&&r.revision>=0&&
  (rev===null||r.revision===rev)&&Array.isArray(r.drawings)&&r.drawings.length<=32&&r.drawings.every(deskDrawingValid);
 function controls(){const disabled=!current(active)||!layout||busy;for(const [id] of tools)el(id).disabled=disabled;el('quantDrawClear').disabled=disabled;el('quantDrawSave').disabled=disabled;}
 function clear(){if(active)active.chart.onDrawingStatus=null;active=null;layout=null;busy=false;panel.hidden=true;status.textContent='';controls();}
 async function bind(chart,id,isCurrent){
  clear();
  // Unmapped index/archive identities cannot use the equity UUID layout.
  if(typeof id!=='string'||! /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(id)||!chart?.stored||!chart.bars.length)return;
  const scope={chart,id,current:isCurrent};active=scope;panel.hidden=false;status.textContent='Reading saved drawing revision…';controls();
  try{
   const r=await quantSession.request('/api/workspace/charts/drawings/read',{instrument_id:id});
   if(!current(scope))return;
   if(!receipt(r,id))throw Error('Invalid drawing scope or anchors.');
   layout=r;chart.setDrawings(r.drawings);chart.onDrawingStatus=text=>{if(current(scope))status.textContent=text;};
   status.textContent='Saved drawings loaded · revision '+r.revision;
  }catch(e){if(current(scope))status.textContent=e.message;}
  finally{if(current(scope))controls();}
 }
 for(const [id,kind,hint] of tools)el(id).onclick=()=>{if(!current(active)||busy||!layout)return;active.chart.beginDrawing(kind);status.textContent=hint+' Save to persist.';};
 el('quantDrawClear').onclick=()=>{if(!current(active)||busy||!layout)return;active.chart.setDrawings([],{record:true});status.textContent='Drawings cleared locally; save to persist.';};
 el('quantDrawSave').onclick=async()=>{
  if(!current(active)||busy||!layout)return;
  const scope=active,chart=scope.chart,version=layout.revision,drawings=structuredClone(chart.drawings),sent=fingerprint(drawings);
  chart.drawMode=null;chart.anchor=null;busy=true;controls();
  try{
   const r=await quantSession.request('/api/workspace/charts/drawings/save',{instrument_id:scope.id,revision:version,drawings});
   if(!current(scope))return;
   if(!receipt(r,scope.id,version+1)||fingerprint(r.drawings)!==sent)throw Error('Invalid saved drawing revision or content.');
   layout=r;status.textContent='Drawings saved · revision '+r.revision+(fingerprint(chart.drawings)!==sent?' · Further local edits unsaved':'');
  }catch(e){if(current(scope))status.textContent=e.message+' · Refresh chart before retrying.';}
  finally{if(current(scope)){busy=false;controls();}}
 };
 return {clear,bind};
})();
"""

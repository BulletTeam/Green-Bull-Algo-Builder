// Shared pane lifecycle for the Builder's native chart renderers.
const GBChartEngine = (() => {
  const panes = new WeakMap(), replay = new WeakMap();
  const barLimit = 4096, seriesLimit = 32;
  const finite = Number.isFinite;
  function validBar(b) {
    return b && Number.isSafeInteger(b.time) && [b.open,b.high,b.low,b.close].every(finite) &&
      b.low <= Math.min(b.open,b.close) && b.high >= Math.max(b.open,b.close);
  }
  function sma(bars, period, interval) {
    if (!Number.isSafeInteger(period) || period < 1 || period > barLimit || !Number.isSafeInteger(interval) || interval <= 0)
      throw new RangeError('Invalid indicator window');
    const output=[], ring=new Array(period);
    let count=0, sum=0, last=null;
    for (const b of bars) {
      if (!validBar(b)) { count=0; sum=0; last=null; continue; }
      if (last!==null && b.time<=last) throw new RangeError('Expected ascending observations');
      if (b.time!==last+interval) { count=0; sum=0; }
      const slot=count%period;
      if (count>=period) sum-=ring[slot];
      ring[slot]=b.close; sum+=b.close; count++; last=b.time;
      if (count>=period) output.push({time:b.time,value:sum/period});
    }
    return output;
  }
  // Category-axis candle centres, using the already-visible slice after pan/zoom.
  function anchor(bars, point, view) {
    if (!point || !view || ![point.time,point.price,view.low,view.high,view.width,view.height,view.interval].every(finite) ||
        view.high<=view.low || view.width<=0 || view.height<=0 || view.interval<=0) return null;
    let lo=0, hi=bars.length;
    while (lo<hi) {const mid=(lo+hi)>>>1; if (bars[mid].time<=point.time) lo=mid+1; else hi=mid;}
    if (!lo || point.time>=bars[lo-1].time+view.interval) return null;
    return {x:(lo-0.5)*view.width/bars.length,y:(view.high-point.price)*view.height/(view.high-view.low)};
  }
  function percentiles(samples) {
    const sorted=[...samples].sort((a,b)=>a-b);
    const at=p=>sorted.length ? sorted[Math.ceil(sorted.length*p)-1] : null;
    return {p50:at(.5),p95:at(.95),p99:at(.99)};
  }
  function sample(list,value) { if(list.length===128) list.shift(); list.push(value); }
  const ordered=m=>Array.from(m.values()).sort((a,b)=>a.time-b.time);
  function pane(host, create, options={}) {
    if (panes.has(host)) return panes.get(host);
    const renderer=create(), now=options.now || (()=>performance.now());
    const schedule=options.schedule || ((f,ms)=>setTimeout(f,ms)), cancel=options.cancel || clearTimeout;
    const history=new Map(), dirty=new Map(), indicators=new Map(), changed=new Set();
    let markers=[],timer=null,disposed=false,lastPaint=-Infinity,queuedAt=null,paints=0,replace=false;
    const renderTimes=[],queueTimes=[];
    function flush() {
      timer=null;
      if (disposed) return;
      const start=now();
      if (replace) renderer.setData(ordered(history));
      else if (dirty.size) renderer.update(ordered(dirty));
      for (const id of changed) {
        const s=indicators.get(id);
        if (replace || s.replace) renderer.setInd(id,s.color,ordered(s.points));
        else renderer.updInd(id,s.color,ordered(s.delta));
        s.replace=false; s.delta.clear();
      }
      dirty.clear(); changed.clear(); replace=false; lastPaint=start; paints++;
      sample(renderTimes,now()-start); sample(queueTimes,start-queuedAt); queuedAt=null;
    }
    function enqueue() {
      if (timer!==null) return;
      queuedAt=now(); timer=schedule(flush,Math.max(0,lastPaint+100-queuedAt));
    }
    function trim(m) {
      if(m.size<=barLimit) return false;
      for (const key of [...m.keys()].sort((a,b)=>a-b).slice(0,m.size-barLimit+128)) m.delete(key);
      return true;
    }
    function updateIndicator(id,color,pts,reset) {
      if(disposed || !Array.isArray(pts) || (!indicators.has(id)&&indicators.size>=seriesLimit)) return;
      let s=indicators.get(id);
      if (!s) {s={points:new Map(),delta:new Map()};indicators.set(id,s);}
      if(reset){s.points.clear();s.delta.clear();s.replace=true;}
      s.color=color;
      for (const pt of pts.slice(-barLimit)) {
        if(!pt || !Number.isSafeInteger(pt.time)) continue;
        if(finite(pt.value)) s.points.set(pt.time,{...pt}); else s.points.delete(pt.time);
        s.delta.set(pt.time,{time:pt.time,value:finite(pt.value)?pt.value:null});
      }
      if(trim(s.points) || s.delta.size>barLimit){s.delta.clear();s.replace=true;}
      changed.add(id);enqueue();
    }
    function setMarkers(mk) {
      if(disposed) return;
      markers=mk.slice(-barLimit).filter(m=>m && Number.isSafeInteger(m.time)).map(m=>({...m}));
      renderer.setMarkers(markers);
    }
    const api={
      kind:renderer.kind,
      setData(rows) {
        if(disposed) return;
        history.clear();dirty.clear();replace=false;
        for(const b of rows.slice(-barLimit)) if(validBar(b)) history.set(b.time,{...b});
        renderer.setData(ordered(history));
      },
      update(rows) {
        if(disposed) return;
        for(const b of rows.slice(-barLimit)) if(validBar(b)){const v={...b};history.set(b.time,v);dirty.set(b.time,v);}
        if(trim(history)){replace=true;dirty.clear(); for(const id of indicators.keys()) changed.add(id);}
        if(dirty.size || replace) enqueue();
      },
      setInd:(id,c,v)=>updateIndicator(id,c,v,true), updInd:(id,c,v)=>updateIndicator(id,c,v,false),
      setMarkers, addMarkers:mk=>setMarkers(markers.concat(mk)),
      probe:()=>!disposed && (renderer.probe ? renderer.probe() : true),
      dump:()=>({bars:ordered(history), ind:new Map([...indicators].map(([k,s])=>[k,ordered(s.points)])), mk:markers.slice()}),
      stats:()=>({renderer:renderer.kind,paints,render_ms:percentiles(renderTimes),queue_ms:percentiles(queueTimes)}),
      destroy(){
        if(disposed)return; disposed=true;if(timer!==null)cancel(timer);
        panes.delete(host);history.clear();dirty.clear();indicators.clear();changed.clear();markers=[];renderer.destroy();
      }
    };
    panes.set(host,api);return api;
  }
  function stats(host) {
    return panes.get(host)?.stats() || (replay.has(host) ? {renderer:'canvas',render_ms:percentiles(replay.get(host))} : null);
  }
  // Builder concatenates the scripts. Keep the existing chart libraries and
  // interaction handlers, and install once after both consumers are present.
  let installed=false;
  function install() {
    if (installed) return;
    installed=true;
    if (typeof makeChartWrap==='function') {
      const nativeRenderer=makeChartWrap;
      makeChartWrap=(host,lw)=>pane(host,()=>nativeRenderer(host,lw));
    }
    if (typeof drawPane==='function') {
      const draw=drawPane;
      drawPane=(canvas,options,viewport)=>{
        const start=performance.now();
        draw(canvas,options,viewport);
        if(!replay.has(canvas)) replay.set(canvas,[]);
        sample(replay.get(canvas),performance.now()-start);
      };
    }
  }
  return {pane,anchor,sma,stats,install};
})();
if (typeof document!=='undefined') {
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',GBChartEngine.install,{once:true});
  else queueMicrotask(GBChartEngine.install);
}

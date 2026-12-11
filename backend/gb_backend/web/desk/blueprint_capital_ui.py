"""Capital and instrument workbench styling for the authenticated Quant Lab shell."""

STYLE = r"""
:is(#t-pf,#t-pfa,#t-stock,#t-fund){
 --gb-cap-surface:#161a1e;--gb-cap-line:#2a373b;--gb-cap-copy:#e4e8ed;--gb-cap-muted:#aabac1;
 --gb-cap-up:#00d084;--gb-cap-down:#ff6375;--gb-cap-amber:#ffb000;--gb-cap-cyan:#00c8ff;
 color:var(--gb-cap-copy);min-width:0;font-variant-numeric:tabular-nums;
}
#t-pf #deskPortfolio,:is(#t-pfa,#t-stock,#t-fund) :is(.card,.desk-panel,.gb-cap-chart){
 background:var(--gb-cap-surface);border:1px solid var(--gb-cap-line);border-radius:5px;box-shadow:none;
}
:is(#t-pf,#t-pfa,#t-stock,#t-fund) :is(h2,h3,h4){line-height:1.22;letter-spacing:-.015em}
:is(#t-pf,#t-pfa,#t-stock,#t-fund) h2{font-size:clamp(1.25rem,2.2vw,1.65rem);margin:.2rem 0 .55rem}
:is(#t-pf,#t-pfa,#t-stock,#t-fund) h3{font-size:1rem;margin:.2rem 0 .45rem}
:is(#t-pf,#t-pfa,#t-stock,#t-fund) :is(.desk-panel-head>span,.quant-instrument-summary>span,.gb-cap-eyebrow){
 color:var(--gb-cap-amber);font-size:.67rem;letter-spacing:.12em;font-weight:650;
}
:is(#t-pf,#t-pfa,#t-stock,#t-fund) :is(.portfolio-note,[role=status],.gb-cap-source){color:var(--gb-cap-muted);font-size:.75rem}
:is(#t-pf,#t-pfa,#t-stock,#t-fund) :is(button,summary):focus-visible{outline:2px solid var(--gb-cap-cyan);outline-offset:2px}
:is(#holdingSave,#quantPfaRun,#quantFundForm>button,#quantChartOpen):not(:disabled){
 background:#113525;color:#8df5bf;border-color:#27845c;box-shadow:none;
}
#t-pf .portfolio-toolbar{display:flex;gap:.55rem;align-items:center;flex-wrap:wrap}
#t-pf #portfolioValuation:not(:empty){display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;background:var(--gb-cap-line);border:1px solid var(--gb-cap-line);padding:0;border-radius:5px;overflow:hidden}
#t-pf #portfolioValuation:empty{display:none}
#t-pf #portfolioValuation .research-metric{
 border:0;border-radius:0;padding:.6rem .75rem;min-width:0;background:#111a1d;
}
#t-pf #portfolioValuation .research-metric span{color:var(--gb-cap-muted);font-size:.74rem}
#t-pf #portfolioValuation .research-metric strong{text-align:start;color:var(--gb-cap-copy);font:650 clamp(.86rem,1.5vw,1.28rem) ui-monospace,monospace;overflow-wrap:anywhere}
#t-pf #portfolioValuation .research-metric:nth-child(2) strong{color:#7ae5ff}
#t-pf #holding,#t-pf #watch{
 display:flex;flex-wrap:wrap;align-items:end;gap:.45rem;padding:.5rem;
 border:1px solid var(--gb-cap-line);border-radius:4px;background:#12191e;
}
#t-pf :is(#holding,#watch) label{min-width:0;flex:1 1 8.5rem;display:grid;gap:.25rem;position:relative}
#t-pf :is(#holdings,#watchlist){margin:.45rem 0 .75rem}
#t-pf :is(#holdings,#watchlist)>article{
 margin:0;padding:.36rem .55rem;min-width:0;background:#11191e;border:0;border-bottom:1px solid var(--gb-cap-line);border-radius:0;
 font-family:ui-monospace,monospace;font-size:.77rem;overflow-wrap:anywhere;
}
#t-pf :is(#holdings,#watchlist)>article:nth-child(even){background:#182025}
#t-pf :is(#holdings,#watchlist)>article button{margin:.18rem .28rem .18rem 0;min-height:33px}
#t-pf :is(#holdings,#watchlist)>article button:first-child{color:#8df5bf}
#t-pf .holding-value{padding:.24rem 0;margin:0;font-size:.72rem;color:var(--gb-cap-muted)}
#quantPfaForm{display:flex;flex-wrap:wrap;gap:.5rem;align-items:end;padding:.65rem;background:var(--gb-cap-surface);border:1px solid var(--gb-cap-line);border-radius:5px}
#quantPfaForm fieldset{flex:1 1 100%;margin:0;min-width:0;border-color:var(--gb-cap-line);border-radius:4px}
#quantPfaForm>label{flex:1 1 10rem;min-width:0}
#quantPfaHoldings{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,9rem),1fr));gap:.2rem .45rem}
#quantPfaHoldings label{padding:.3rem .4rem;background:#10181d;line-height:1.3;overflow-wrap:anywhere}
#quantPfaHoldings input{width:auto;margin:0 .25rem 0 0;accent-color:var(--gb-cap-up)}
#quantPfaResult>div{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.45rem}
#quantPfaResult>div>:first-child,#quantPfaResult details:first-of-type,#quantPfaResult details[open]{grid-column:1/-1}
#quantPfaResult details>summary,#quantFundEvidence details>summary{cursor:pointer;color:var(--gb-cap-amber);padding:.34rem 0}
#quantPfaResult .research-metric{min-width:0}
#t-stock .quant-instrument-summary{padding:.4rem 0 .52rem}
#quantInstrumentData:not(:empty){display:grid;grid-template-columns:minmax(0,2.2fr) minmax(16rem,1fr);gap:.55rem;align-items:start}
#quantInstrumentData>.card:first-child{grid-column:1/-1}
#quantInstrumentData>.card:first-child strong{font:650 clamp(1.24rem,2.5vw,1.82rem) ui-monospace,monospace;color:#8df5bf}
#quantInstrumentData>.card:first-child p{margin:.14rem 0;color:var(--gb-cap-muted);font-size:.76rem}
#quantInstrumentData .rowl{gap:.5rem;border-bottom:1px solid var(--gb-cap-line);font-size:.77rem}
#quantInstrumentData .rowl b{font-family:ui-monospace,monospace;text-align:end;color:#e4e8ed}
#quantInstrumentData .gb-cap-chart{min-width:0;grid-row:2;grid-column:1;padding:.6rem;align-self:stretch}
#quantInstrumentData:has(.gb-cap-chart)>:nth-child(2){grid-row:2;grid-column:2}
#quantInstrumentData:not(:has(.gb-cap-chart))>:nth-child(2){grid-column:1/-1}
#quantInstrumentData .gb-cap-chart svg{display:block;width:100%;height:auto;background:#0d1418;border:1px solid var(--gb-cap-line);margin:.38rem 0}
#quantInstrumentData .gb-cap-chart svg text{fill:var(--gb-cap-muted);font:13px ui-monospace,monospace}
#quantInstrumentData .gb-cap-chart .gb-cap-grid{stroke:#26343a;stroke-width:1}
#quantInstrumentData .gb-cap-chart :is(.gb-cap-wick,.gb-cap-body){stroke:var(--gb-cap-up);fill:var(--gb-cap-up)}
#quantInstrumentData .gb-cap-chart .gb-cap-fall :is(.gb-cap-wick,.gb-cap-body){stroke:var(--gb-cap-down);fill:var(--gb-cap-down)}
#quantInstrumentData .gb-cap-source{margin:0}
#t-stock .quant-instrument-actions{gap:.4rem}
#quantFundEvidence:not(:empty){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.45rem}
#quantFundEvidence>:first-child,#quantFundEvidence>details,#quantFundEvidence>section:has(table){grid-column:1/-1}
#quantFundEvidence>.card{min-width:0;padding:.55rem .7rem;margin:0}
#quantFundEvidence>section>h3{color:var(--gb-cap-amber);border-bottom:1px solid var(--gb-cap-line);padding-bottom:.35rem}
:is(#t-pfa,#t-fund) .evidence-scroll{max-width:100%;border:1px solid var(--gb-cap-line);background:#12191e}
:is(#t-pfa,#t-fund) table{width:100%;font:.75rem ui-monospace,monospace;border-collapse:collapse}
:is(#t-pfa,#t-fund) :is(td,th){border-bottom-color:var(--gb-cap-line);padding:.34rem .47rem;overflow-wrap:normal}
:is(#t-pfa,#t-fund) th{position:sticky;top:0;background:#20292e;color:var(--gb-cap-copy);z-index:1}
:is(#t-pfa,#t-fund) tr:nth-child(even) td{background:#182128}
@media(max-width:700px){
 #t-pf #portfolioValuation:not(:empty){grid-template-columns:repeat(2,minmax(0,1fr))}
 #t-pf #portfolioValuation .research-metric:first-child{grid-column:1/-1}
 #quantInstrumentData:not(:empty),#quantFundEvidence:not(:empty),#quantPfaResult>div{grid-template-columns:minmax(0,1fr)}
 #quantInstrumentData .gb-cap-chart{grid-row:2;grid-column:1}
 #quantInstrumentData:has(.gb-cap-chart)>:nth-child(2){grid-row:3;grid-column:1}
 #quantInstrumentData .gb-cap-chart svg text{font-size:16px}
 :is(#t-pf,#t-pfa,#t-stock,#t-fund) button:not(.quant-instrument-link){min-height:44px}
}
"""

SCRIPT = r"""
(()=>{
 const host=document.getElementById('quantInstrumentData');
 if(!host)return;
 const ns='http://www.w3.org/2000/svg',day=/^\d{4}-\d{2}-\d{2}$/;
 const money=x=>typeof x==='string'&&/^\d{1,12}(?:\.\d{1,8})?$/.test(x)?Number(x):NaN;
 function make(tag,attrs={},text){
  const node=document.createElementNS(ns,tag);
  for(const [name,value] of Object.entries(attrs))node.setAttribute(name,String(value));
  if(text!==undefined)node.textContent=text;
  return node;
 }
 function enhance(){
  if(host.querySelector('.gb-cap-chart')||!host.querySelector(':scope > article.card'))return;
  const report=quantInstrumentReport,selected=quantSelectedInstrument;
  if(report?.source!=='stored_yahoo_daily'||report.live!==false||report.execution_eligible!==false||
     !report.instrument?.id||report.symbol!==selected?.symbol||report.exchange!==selected?.exchange||
     !Array.isArray(report.bars))return;
  const bars=report.bars.slice(-48).map(b=>({day:b.day,o:money(b.open),hi:money(b.high),lo:money(b.low),c:money(b.close)}));
  if(bars.length<2||bars.some((b,i)=>!day.test(b.day)||(i&&b.day<=bars[i-1].day)||
     ![b.o,b.c,b.lo,b.hi].every(x=>Number.isFinite(x)&&x>0)||b.lo>Math.min(b.o,b.c)||b.hi<Math.max(b.o,b.c)))return;
  const x0=12,x1=530,y0=14,y1=181;
  const low=Math.min(...bars.map(b=>b.lo)),high=Math.max(...bars.map(b=>b.hi));
  const pad=Math.max((high-low)*.08,high*.0001,.01),min=low-pad,max=high+pad;
  const y=price=>y1-(price-min)/(max-min)*(y1-y0), spacing=(x1-x0)/bars.length;
  const chart=make('svg',{viewBox:'0 0 619 213',role:'img','aria-label':report.symbol+' stored daily candlestick chart'});
  const title=make('title',{},report.symbol+' · '+bars.length+' stored daily candles, not live');
  chart.append(title);
  for(let i=0;i<5;i++){
   const v=min+(max-min)*i/4,py=y(v);
   chart.append(make('line',{x1:x0,x2:x1,y1:py,y2:py,class:'gb-cap-grid'}),
    make('text',{x:x1+7,y:py+4},v.toLocaleString('en-IN',{maximumFractionDigits:2})));
  }
  for(let i=0;i<bars.length;i++){
   const b=bars[i],x=x0+spacing*(i+.5),w=Math.max(2,spacing*.58);
   const g=make('g',{class:b.c<b.o?'gb-cap-fall':'gb-cap-rise'});
   g.append(make('title',{},b.day+' · O '+b.o+' · H '+b.hi+' · L '+b.lo+' · C '+b.c),
    make('line',{x1:x,x2:x,y1:y(b.hi),y2:y(b.lo),class:'gb-cap-wick'}),
    make('rect',{x:x-w/2,y:y(Math.max(b.o,b.c)),width:w,height:Math.max(1,Math.abs(y(b.o)-y(b.c))),class:'gb-cap-body'}));
   chart.append(g);
  }
  chart.append(make('text',{x:x0,y:202},bars[0].day),make('text',{x:x1,y:202,'text-anchor':'end'},bars.at(-1).day));
  const wrap=document.createElement('section'),label=document.createElement('p'),source=document.createElement('p');
  wrap.className='gb-cap-chart';label.className='gb-cap-eyebrow';label.textContent='STORED DAILY PRICE';
  source.className='gb-cap-source';source.textContent=bars.length+' observed trading days · Yahoo archive · Not live';
  wrap.append(label,chart,source);host.append(wrap);
 }
 new MutationObserver(enhance).observe(host,{childList:true});
 enhance();
})();
"""

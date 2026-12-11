"""Shared visual system for the existing authenticated Studio and Backtest views."""

STYLE = r"""
#t-quant-builder.gb-builder,#t-res.gb-builder{
 --qb-bg:#161a1e;--qb-line:#2b393f;--qb-text:#e4e8ed;--qb-muted:#a5b2ba;
 --qb-good:#00d084;--qb-bad:#ff4057;--qb-amber:#ffb000;--qb-cyan:#00c8ff;
 max-width:none;min-width:0;color:var(--qb-text);font-variant-numeric:tabular-nums;line-height:1.4;
}
#t-quant-builder>h2,#t-res>h2{margin:0;padding:.45rem .65rem;font-size:1.15rem;color:var(--qb-text);border-inline-start:2px solid var(--qb-good);background:#0e1418}
#t-quant-builder #status,#t-res>p{color:var(--qb-muted);font-size:.77rem;overflow-wrap:anywhere}
#t-quant-builder #builderPrincipal:not(:empty){margin:.2rem 0;color:var(--qb-muted);font:500 .72rem ui-monospace,monospace}
#t-quant-builder .builder-toolbar,#t-quant-builder #t-build .card,
#t-quant-builder #builderPayoff>.card,#t-res #quantResultsReport>details{
 background:var(--qb-bg);border:1px solid var(--qb-line);border-radius:5px;box-shadow:none;
}
#t-quant-builder .builder-toolbar{display:grid;grid-template-columns:minmax(8rem,1.4fr) minmax(7rem,.75fr) minmax(9rem,1.1fr) auto auto;align-items:end;gap:.45rem;padding:.55rem;margin:.35rem 0}
#t-quant-builder .builder-toolbar label,#t-res>label{display:grid;gap:.25rem;min-width:0;color:var(--qb-muted);font-size:.73rem}
#t-quant-builder #t-build>.card,#t-quant-builder #builderPayoff>.card,#t-res #quantResultsReport>details{margin:.35rem 0;padding:.6rem}
#t-quant-builder #t-build .card>summary,#t-quant-builder #builderSavedActions summary,#t-res #quantResultsReport>details>summary{
 color:var(--qb-text);font-size:.87rem;font-weight:700;min-height:2rem;padding:.32rem .4rem;border-inline-start:2px solid var(--qb-line)
}
#t-quant-builder #t-build .card[open]>summary,#t-res #quantResultsReport>details[open]>summary{border-inline-start-color:var(--qb-good);background:#111e20}
#t-quant-builder #t-build .body{gap:.42rem;padding-block:.45rem .1rem}
#t-quant-builder #t-build .body .f{min-width:0;flex:1 1 9.8rem}
#t-quant-builder #t-build .body .ind{background:#10171b;border-color:var(--qb-line);border-radius:4px}
#t-quant-builder #t-build .sub{color:var(--qb-amber);border-bottom:1px solid var(--qb-line);margin:0;padding-block:.35rem}
#t-quant-builder .qb-stages{display:flex;align-items:stretch;gap:.28rem;margin:.35rem 0;min-width:0;flex-wrap:wrap}
#t-quant-builder .qb-stage,#t-res #quantResultsRefresh,#t-res form button,#t-quant-builder .builder-toolbar button,#t-quant-builder #builderPayoff form button{
 border:1px solid #385257;background:#18262b;color:var(--qb-text);border-radius:4px;font-size:.76rem;min-height:38px;padding:.3rem .55rem
}
#t-quant-builder .qb-stage[aria-current=true]{background:#11362c;color:#d4ffef;border-color:var(--qb-good)}
#t-quant-builder :is(.qb-stage,.builder-toolbar button,#builderPayoff button):focus-visible,#t-res :is(button,select,input,summary):focus-visible{outline:2px solid var(--qb-cyan);outline-offset:2px}
#t-quant-builder :is(input:not([type=checkbox]),select),#t-res :is(select,input){min-height:38px;background:#0d151b;color:var(--qb-text);border:1px solid #3a5059;border-radius:4px}
#t-quant-builder :is(.btn.p,#builderPayoff form button),#t-res form button[type=submit]{background:var(--qb-good);color:#07241a;border-color:var(--qb-good);font-weight:700}
#t-quant-builder button:disabled,#t-res button:disabled{opacity:.55;cursor:not-allowed}
#t-quant-builder #builderPayoff:empty,#t-quant-builder #builderSavedActions:empty,#t-res #quantResultsReport:empty{display:none}
#t-quant-builder #builderPayoff>section h2{font-size:1rem;margin:.1rem 0 .5rem}
#t-quant-builder #builderPayoff form,#t-res #quantResultsReport form{display:flex;flex-wrap:wrap;align-items:end;gap:.45rem;border-bottom:1px solid var(--qb-line);padding-bottom:.55rem}
#t-quant-builder #builderPayoff form label,#t-res #quantResultsReport form label{min-width:0;flex:0 1 10rem;font-size:.76rem;color:var(--qb-muted)}
#t-quant-builder #builderPayoff form+[type=button]{margin-top:.4rem}
#t-quant-builder #builderPayoff .payoff-chart{background:#0b1218;border:1px solid var(--qb-line);border-radius:4px}
#t-quant-builder #builderPayoff .payoff-chart path{vector-effect:non-scaling-stroke}
#t-quant-builder :is(#t-build,#builderPayoff,#builderSavedActions){min-width:0}
#t-quant-builder #t-build details{scroll-margin-top:var(--gb-header-height,105px)}
#t-res>label{display:inline-grid;min-width:min(100%,13rem);vertical-align:bottom;margin-inline-end:.35rem}
#t-res #quantResultsStatus{margin:.48rem 0;color:var(--qb-muted);font:.72rem ui-monospace,monospace}
#t-res #quantResultsReport form>p{flex-basis:100%;margin:.3rem 0;color:var(--qb-muted);font-size:.76rem}
#t-res #quantResultsReport h4{font-size:.96rem;margin:.55rem 0 .3rem}
#t-res #quantResultsReport form+div>p{color:var(--qb-muted);font-size:.76rem;overflow-wrap:anywhere}
#t-res .qb-summary{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:1px;background:var(--qb-line);border:1px solid var(--qb-line);border-radius:4px;overflow:hidden;margin:.65rem 0}
#t-res .qb-metric{min-width:0;background:#10191e;padding:.55rem}
#t-res .qb-metric small{display:block;color:var(--qb-muted);font-size:.71rem}
#t-res .qb-metric strong{font:700 clamp(.9rem,1.6vw,1.3rem) ui-monospace,monospace;overflow-wrap:anywhere}
#t-res .qb-metric .qb-gain{color:var(--qb-good)}#t-res .qb-metric .qb-loss{color:var(--qb-bad)}
#t-res .qb-curve{margin:.55rem 0;min-width:0;border:1px solid var(--qb-line);border-radius:4px;background:#0b1218}
#t-res .qb-curve figcaption,#t-res .qb-curve-note{padding:.42rem .55rem;color:var(--qb-muted);font:.73rem ui-monospace,monospace}
#t-res .qb-curve svg{display:block;width:100%;height:auto;min-height:95px}
#t-res .qb-grid{stroke:#273740;stroke-width:1}
#t-res .qb-zero{stroke:#486173;stroke-dasharray:4 4}
#t-res .qb-area{fill:#00d084;fill-opacity:.13}#t-res .qb-area.qb-under{fill:#ff4057}
#t-res .qb-line{fill:none;stroke:#00d084;stroke-width:1.7;vector-effect:non-scaling-stroke}
#t-res .qb-line.qb-under{stroke:#ff4057}
#t-res .qb-axis{fill:#adbdc5;font:13px ui-monospace,monospace}
#t-res #quantResultsReport :is(.evidence-scroll,.lab-table-scroll){overflow:auto;max-width:100%}
#t-res #quantResultsReport :is(th,td){padding:.32rem .5rem;border-color:var(--qb-line);font-variant-numeric:tabular-nums}
@media(min-width:1200px){
 #t-quant-builder #builderEditor:not([hidden]):has(#builderPayoff>section){display:grid;column-gap:.6rem;grid-template-columns:minmax(0,1.12fr) minmax(0,1fr);align-items:start}
 #t-quant-builder #builderEditor:not([hidden]):has(#builderPayoff>section)>:is(#builderPrincipal,.builder-toolbar,.qb-stages,#builderSavedActions){grid-column:1/-1}
 #t-quant-builder #builderEditor:not([hidden]):has(#builderPayoff>section)>#builderPayoff{grid-column:2}
}
@media(max-width:850px){
 #t-quant-builder .builder-toolbar{grid-template-columns:repeat(2,minmax(0,1fr))}
 #t-quant-builder .builder-toolbar label:has(#builderLibrary){grid-column:1/-1}
 #t-quant-builder :is(.qb-stage,.builder-toolbar button),#t-res :is(button,select,input),#t-quant-builder #builderPayoff form button{min-height:44px}
 #t-res .qb-summary{grid-template-columns:repeat(2,minmax(0,1fr))}
 #t-res .qb-axis{font-size:18px}
}
"""


SCRIPT = r"""
function gbBlueprintStudioStages(){
 const editor=document.getElementById('builderEditor'),build=document.getElementById('t-build');
 if(!editor||!build)return;
 const stages=document.createElement('nav');stages.className='qb-stages';
 stages.setAttribute('aria-label','Strategy Studio sections');stages.hidden=true;
 editor.insertBefore(stages,build);
 const setActive=target=>{
  for(const button of stages.children)button.setAttribute('aria-current',String(button._gbTarget===target));
 };
 function refresh(){
  const sections=[...build.children].filter(el=>el.tagName==='DETAILS');
  const general=sections.find(el=>el.firstElementChild?.textContent.trim().startsWith('①'));
  const costs=sections.find(el=>el.firstElementChild?.textContent.trim().startsWith('②'));
  const indicators=sections.find(el=>el.firstElementChild?.textContent.trim().startsWith('③'));
  const cases=sections.filter(el=>el.classList.contains('case'));
  const entries=[['Setup',general],['Costs',costs],['Indicators',indicators],['Cases and legs',cases[0]]];
  const payoff=build.querySelector('#strategy_payoff');if(payoff)entries.push(['Payoff & risk',payoff]);
  const buttons=entries.filter(([,target])=>target).map(([label,target])=>{
   const button=document.createElement('button');button.type='button';button.textContent=label;
   button.className='qb-stage';button._gbTarget=target;
   button.setAttribute('aria-current','false');
   if(target===payoff)button.disabled=target.disabled;
   button.addEventListener('click',()=>{
    if(!target.isConnected||editor.hidden)return;
    setActive(target);
    if(target===payoff){target.click();return;}
    target.open=true;const summary=target.querySelector(':scope > summary');
    summary?.focus({preventScroll:true});target.scrollIntoView({block:'start',behavior:'instant'});
   });
   if(target!==payoff)target.addEventListener('toggle',()=>{if(target.open&&target.isConnected)setActive(target);},{once:true});
   return button;
  });
  stages.replaceChildren(...buttons);stages.hidden=!buttons.length;
  setActive(entries.find(([,target])=>target?.open)?.[1]??null);
 }
 new MutationObserver(refresh).observe(build,{childList:true});
 refresh();
}
gbBlueprintStudioStages();

function gbBlueprintBacktestAnalytics(host,result){
 if(!host.closest('#t-res')||!result||!Array.isArray(result.trades))return;
 const n=result.trades.length,a=result.stats?.all??{},cap=3100;
 const h=(tag,cls,content)=>{
  const x=document.createElement(tag);if(cls)x.className=cls;if(content!==undefined)x.textContent=content;return x;
 };
 const dec=new Intl.NumberFormat('en-IN',{maximumFractionDigits:2});
 const money=v=>Number.isFinite(v)?(v<0?'−':'')+'₹'+dec.format(Math.abs(v)):'Unavailable';
 const grid=h('div','qb-summary');
 const pf=a.profit_factor_state==='finite'&&Number.isFinite(a.pf)?dec.format(a.pf):
  a.profit_factor_state==='capped'?'>99':a.profit_factor_state==='unbounded'?'No losing trades':'Unavailable';
 const metrics=[['Net result',money(a.net),Number.isFinite(a.net)?(a.net>=0?'qb-gain':'qb-loss'):''],
  ['Win rate',n&&Number.isFinite(a.win)?dec.format(a.win)+'%':'Unavailable',''],
  ['Profit factor',pf,''],['Max drawdown',n?money(a.dd):'Unavailable',a.dd<0?'qb-loss':''],['Simulated trades',dec.format(n),'']];
 for(const [title,value,color] of metrics){
  const tile=h('div','qb-metric');tile.append(h('small','',title),h('strong',color,value));grid.append(tile);
 }
 const chart=points=>{
  const ns='http://www.w3.org/2000/svg';
  const elem=(tag,attrs,label)=>{
   const z=document.createElementNS(ns,tag);
   for(const [k,v] of Object.entries(attrs))z.setAttribute(k,String(v));
   if(label!==undefined)z.textContent=label;return z;
  };
  return {elem,points};
 };
 function panel(title,series,under=false){
  const {elem,points}=chart(series), width=680,height=177,x0=12,x1=573,y0=12,y1=143;
  const lo=Math.min(0,...points),hi=Math.max(0,...points),pad=Math.max((hi-lo)*.05,.01);
  const low=lo-pad,high=hi+pad;
  const y=v=>y1-(v-low)*(y1-y0)/(high-low);
  const x=i=>x0+i*(x1-x0)/(points.length-1);
  const base=y(0), coords=points.map((p,i)=>x(i).toFixed(2)+','+y(p).toFixed(2)).join(' ');
  const end=points.at(-1);
  const fig=h('figure','qb-curve');fig.append(h('figcaption','',title+' · '+money(end)+' at last trade'));
  const svg=elem('svg',{viewBox:'0 0 '+width+' '+height,role:'img','aria-label':title+' in rupees, by simulated trade order'});
  for(let j=0;j<=4;j++){
   const level=low+(high-low)*j/4, at=y(level), xp=x0+(x1-x0)*j/4;
   svg.append(elem('line',{x1:x0,x2:x1,y1:at,y2:at,class:'qb-grid'}),
    elem('line',{x1:xp,x2:xp,y1:y0,y2:y1,class:'qb-grid'}),
    elem('text',{x:580,y:at+4,class:'qb-axis'},money(level)));
  }
  svg.append(elem('line',{x1:x0,x2:x1,y1:base,y2:base,class:'qb-zero'}),
   elem('polygon',{points:x0+','+base+' '+coords+' '+x1+','+base,class:'qb-area'+(under?' qb-under':'')}),
   elem('polyline',{points:coords,class:'qb-line'+(under?' qb-under':'')}),
   elem('text',{x:x0,y:167,class:'qb-axis'},'Start'),
   elem('text',{x:x1,y:167,'text-anchor':'end',class:'qb-axis'},'Trade '+n));
  fig.append(svg);return fig;
 }
 const vals=result.equity;
 if(!Array.isArray(vals)||!n||n>cap||vals.length!==n||
    !vals.every(v=>Number.isFinite(v)&&Math.abs(v)<=1e14)){
  host.append(grid,h('p','qb-curve-note','No verified cumulative trade series to plot.'));return;
 }
 const equity=[0,...vals];let peak=0;
 const draw=equity.map(v=>{peak=Math.max(peak,v);return v-peak;});
 host.append(grid,panel('Cumulative simulated net P&L',equity),
  panel('Drawdown from running peak',draw,true),
  h('p','qb-curve-note','Historical simulation only. Curves show trade order, not continuous time or live account equity.'));
}
"""


def decorate_managed_builder(source):
    """Hook only the existing signed-in, scope-validated backtest report."""
    anchor = "   const tradeHost=node('div',''),pager=node('div','');let offset=0;"
    if source.count(anchor) != 1:
        raise ValueError("managed Builder historical report anchor changed")
    return source.replace(anchor, "   gbBlueprintBacktestAnalytics(output,r.result);\n" + anchor, 1)

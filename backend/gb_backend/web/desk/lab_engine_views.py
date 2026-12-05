"""Read-only panels for the shared five-engine report."""
JS=r"""
const DOCK_ENGINE_TOOLS=['trend_engine','fundamental_engine','participation_engine','cycle_engine','regime_engine','research_fusion'];
function dockEngineView(host,tool,receipt){
 const items=receipt?.items||[];if(!items.length){host.append(node('p','Select an instrument in this research context.'));return;}
 const [label,pick]=dockChoice('Research instrument',items.map((r,i)=>[String(i),r.exchange+':'+r.symbol]),'0'),out=node('div','');host.append(label,out);
 const render=()=>{const r=items[Number(pick.value)];if(!r)return;out.replaceChildren();
 out.append(node('p',r.timeframe+' · '+r.observations+' observations · as of '+(r.as_of||'Unavailable')+' · acquired '+(r.acquired_at||'Unavailable')),node('p','Source '+r.source+' · '+r.status+' · '+r.source_evidence_sha256));
 const table=(o)=>labTable(out,['Measure','Value'],Object.entries(o).filter(([k,v])=>v===null||typeof v!=='object'));
 if(tool==='trend_engine'){table(r.trend);}
 if(tool==='fundamental_engine'){
  out.append(node('p',r.financial.method));for(const [dataset,facts] of Object.entries(r.financial.groups)){out.append(node('h4',dataset));labTable(out,['Metric','Reported value','Unit','Period','Published','Acquired','Source'],facts.map(f=>[f.metric,f.value,f.unit,f.period,f.published_day,f.observed_at,f.source]));}
  labTable(out,['Ratio','Frequency','Value','Unit','Reason'],r.financial.ratios.map(x=>[x.metric,x.frequency,x.value,x.unit,x.reason]));if(!Object.keys(r.financial.groups).length)out.append(node('p','No reported financial facts available.'));
 }
 if(tool==='participation_engine'){table(r.volume);labTable(out,['Close-price bin lower','Upper','Observed volume','Known','Missing'],r.volume.profile.map(b=>[b.lower,b.upper,b.volume,b.known,b.missing]));}
 if(tool==='cycle_engine'){labTable(out,['Bucket','Samples','Mean open-to-close (%)'],r.cycle.seasonality.map(x=>[x.bucket,x.count,x.mean_pct]));labTable(out,['Observation lag','Pairs','Correlation'],r.cycle.periodicity.map(x=>[x.lag,x.pairs,x.correlation]));}
 if(tool==='regime_engine'){table(r.regime);table(r.regime.distribution||{});}
 if(tool==='research_fusion'){table(r.fusion.evidence);table(r.fusion);out.append(node('p','Descriptive research only; missing evidence is not a neutral score.'));}
 out.append(dockButton('Export engine evidence',()=>dockDownload('greenbull-engine-evidence.json',JSON.stringify(r,null,2))));
 };pick.onchange=render;render();
}
"""

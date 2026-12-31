"""Owner Guardian view of bounded process-local public scheduler measurements."""
JS=r"""
function preparedMathDiagnostics(stats,node){
 const a=node('article',''),safe=n=>typeof n==='number'&&Number.isFinite(n)&&n>=0?n:'—';
 const aggregate=['hit','miss','joined','evicted','bypassed','rejected','deferred','peak_running','compute_count','compute_ms','queue_wait_ms','entries','bytes','inflight','running','pending','foreground_queued','durable_enabled','durable_hits','durable_writes','domain_sample_limit'];
 a.append(node('strong','Prepared research math · this process'),
  node('p',aggregate.filter(k=>k==='durable_enabled'?typeof stats[k]==='boolean':safe(stats[k])!=='—').map(k=>k+' '+stats[k]).join(' · ')),
  node('p','Rolling process-local scheduler measurements only: cold, warm and joined completed requests; admission includes scheduler lock/queue decisions, including rejection and deferral. Excludes source acquisition, network, rendering and device latency. Cold leaders can include optional durable public numerical cache reads. Latency samples: No durable history or latency guarantee.'));
 const allowed={'daily-metrics-v1':'Daily summary/risk','chart-sma-v1':'Chart SMA','workspace-calendar-periods-v6':'Workspace research','lab-evidence-v4':'Lab observed evidence','scan-configurable-indicator-v1':'Scanner indicator'};
 const dist=(name,d)=>name+' n='+safe(d?.samples)+' p50 '+safe(d?.p50_ms)+' ms · p95 '+safe(d?.p95_ms)+' ms · p99 '+safe(d?.p99_ms)+' ms';
 for(const [key,label] of Object.entries(allowed)){
  const d=stats.domains?.[key];
  if(!d||!Number.isSafeInteger(d.requests)||d.requests<=0)continue;
  a.append(node('h4',label),
   node('p','Requests '+safe(d.requests)+' · warm '+safe(d.warm_hits)+' · cold leaders '+safe(d.cold_leaders)+' · joined '+safe(d.joined)+' · durable hits '+safe(d.durable_hits)+' · durable writes '+safe(d.durable_writes)+' · rejected '+safe(d.rejected)+' · deferred '+safe(d.deferred)+' · errors '+safe(d.errors)),
   node('p',dist('Cold',d.cold)),node('p',dist('Warm',d.warm)),node('p',dist('Joined',d.joined_latency)),node('p',dist('Admission/queue',d.admission)));
 }
 return a;
}
"""

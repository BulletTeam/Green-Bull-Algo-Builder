"""Shared owner-only Guardian display of fixed public method timing summaries."""
JS=r"""
function preparedMathDiagnostics(stats,node){const a=node('article','');
   const aggregate=['hit','miss','joined','evicted','bypassed','rejected','deferred','peak_running','compute_count','compute_ms','queue_wait_ms','entries','bytes','inflight','running','pending','foreground_queued','durable_enabled','durable_hits','durable_writes','domain_sample_limit'];
   a.append(node('strong','Prepared research math · this process'),node('p',aggregate.filter(k=>typeof stats[k]==='boolean'||typeof stats[k]==='number'&&Number.isFinite(stats[k])&&stats[k]>=0).map(k=>k+' '+stats[k]).join(' · ')),node('p','Measured process scheduler only; excludes PostgreSQL/source read, network, rendering and physical device latency. Rolling bounded public method samples; cold leaders may include optional durable cache reads.'));
   const allowed={'daily-metrics-v1':'Stored daily summary/risk','chart-sma-v1':'Stored chart SMA','workspace-calendar-periods-v6':'Workspace research report','lab-evidence-v4':'Lab observed evidence','scan-configurable-indicator-v1':'Scanner indicator'};
   const safe=n=>typeof n==='number'&&Number.isFinite(n)&&n>=0?n:'—';
   const distribution=(name,d)=>name+' n='+safe(d?.samples)+' p50 '+safe(d?.p50_ms)+' ms · p95 '+safe(d?.p95_ms)+' ms · p99 '+safe(d?.p99_ms)+' ms';
   for(const [key,label] of Object.entries(allowed)){const d=stats.domains?.[key];if(!d||!Number.isSafeInteger(d.requests)||d.requests<=0)continue;
    a.append(node('h4',label),node('p','Requests '+safe(d.requests)+' · warm '+safe(d.warm_hits)+' · cold leaders '+safe(d.cold_leaders)+' · joined '+safe(d.joined)+' · durable hits '+safe(d.durable_hits)+' · rejected '+safe(d.rejected)+' · deferred '+safe(d.deferred)+' · errors '+safe(d.errors)),node('p',distribution('Cold',d.cold)),node('p',distribution('Warm',d.warm)),node('p',distribution('Joined',d.joined_latency)),node('p',distribution('Admission/queue',d.admission)));}
   return a;}
"""

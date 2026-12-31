"""Owner-only reviewed archive evidence, no action/strategy controls."""
JS=r"""
function dockReviewedActionReplay(out,a){
 const section=node('section','');section.append(node('h4','Reviewed corporate action replay'));
 const labels={owner_scope_required:'Owner-only reviewed archive; unavailable to this workspace role.',exchange_source_unavailable:'Reviewed NSE EQ archive only; unavailable for this exchange.',no_stored_price_window:'No stored price window available.',no_retained_actions:'No matching retained reviewed action observations in the selected price window and acquisition cutoff.'};
 if(!a){section.append(node('p','Reviewed action archive unavailable.'));out.append(section);return;}
 section.append(node('p',a.method));
 if(a.status!=='available'){section.append(node('p',labels[a.status]||'Reviewed action archive unavailable.'));out.append(section);return;}
 section.append(node('p',a.window_first+' through '+a.window_last+' · acquisition/import cutoff '+a.cutoff+' · '+a.retained_observations+' retained source observations · '+a.unknown_ex_date_observations+' without exact ex-date · '+(a.truncated?'bounded page; additional observations not returned':'bounded matching page')));
 if(!a.events.length){section.append(node('p','No exact ex-date replayable action in this retained page.'));out.append(section);return;}
 const [label,pick]=dockChoice('Reviewed corporate action event',a.events.map((e,i)=>[String(i),e.ex_day+' · '+e.purpose]),'0'),view=node('div','');
 pick.setAttribute('aria-label','Reviewed corporate action event');
 function render(){view.replaceChildren();const e=a.events[Number(pick.value)];if(!e)return;
  view.append(node('p',e.symbol+' '+e.series+' · ex-date '+e.ex_day+' · record date '+(e.record_day??'Unavailable')+' · '+e.status),node('p','Exact event payload SHA-256 '+e.event_digest));
  labTable(view,['Report SHA-256','Source URL','Observed at','Imported at','Batch SHA-256'],e.references.map(r=>[r.report_digest,r.source_url,r.observed_at,r.imported_at,r.batch_digest]));
  labTable(view,['Prior observed date','Prior stored close','Same-day stored close (timing unknown)'],[[e.pre_event?.day,e.pre_event?.close,e.same_day?.close]]);
  dockNumericChart(view,e.after,[['Strictly later stored close',x=>x.close]],'Stored closes after exact ex-date');
  labTable(view,['Later observed day','Stored close','Price basis','Raw close difference (%)','Acquired'],e.after.map(x=>[x.day,x.close,x.price_basis,x.raw_close_change_pct,x.fetched_at]));
 }
 pick.onchange=render;section.append(label,view);render();out.append(section);
}
"""

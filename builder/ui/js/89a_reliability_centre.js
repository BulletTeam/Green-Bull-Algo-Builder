/* ---------- Admin Reliability Centre (GB-16-10) ----------
   Owner-only view over GET /api/admin/guardian and POST /api/admin/guardian/acknowledge.
   Read-only observer data: the Guardian has NO recovery authority (recovery_authority:false).
   Capabilities the backend does not provide yet are shown as explicit "unavailable". */
function relModel(d) {
  d = d || {};
  const inc = d.incidents || [], open = inc.filter(i => !i.resolved_at);
  const sev = {critical: 0, warning: 0, other: 0};
  open.forEach(i => { sev[i.severity === 'critical' || i.severity === 'warning' ? i.severity : 'other']++; });
  const hb = d.heartbeat || null;
  const series = {};
  (d.resource_samples || []).forEach(s => { const v = s.evidence || {}; const y = s.check_id === 'disk' ? v.free_pct : s.check_id === 'memory' ? v.available_pct : v.load_1m; if (typeof y === 'number') (series[s.check_id] = series[s.check_id] || []).push(y); });
  return {
    supervisor: d.supervisor_state || 'not_observed',
    heartbeatState: hb ? hb.state : 'not_observed',
    heartbeatAge: hb && typeof hb.age_seconds === 'number' ? hb.age_seconds : null,
    checks: d.checks || [], open, resolved: inc.length - open.length, sev,
    unacknowledged: open.filter(i => !i.acknowledged_at).length,
    pendingDelivery: d.pending_delivery || 0, series, reports: d.daily_reports || [],
    recoveryAuthority: d.recovery_authority === true
  };
}
const REL_STATE = {healthy: 'ok', warning: 'warn', critical: 'bad', unavailable: 'off'};
function relSpark(vals) {
  if (!vals || vals.length < 2) return h('small', {}, 'ডেটা অপর্যাপ্ত');
  const lo = Math.min(...vals), hi = Math.max(...vals), w = 160, ht = 34, sp = hi - lo || 1;
  const pts = vals.map((v, i) => (i * w / (vals.length - 1)).toFixed(1) + ',' + (ht - (v - lo) / sp * (ht - 4) - 2).toFixed(1)).join(' ');
  return h('span', {html: '<svg width="' + w + '" height="' + ht + '" viewBox="0 0 ' + w + ' ' + ht + '"><polyline fill="none" stroke="currentColor" stroke-width="1.5" points="' + pts + '"/></svg>'});
}
function relUnavailable(title, why) { return panel(title, emptyBox('warn', 'অনুপলব্ধ', why)); }
async function renderReliabilityCentre(box) {
  box.innerHTML = '';
  let d;
  try { d = await api('/api/admin/guardian'); } catch (e) { d = null; }
  if (!d || d.error) { box.append(emptyBox('warn', 'Reliability তথ্য পাওয়া যায়নি', 'শুধু মালিক (owner) দেখতে পারেন; সার্ভার বা Guardian পাওয়া না গেলে এখানে কিছুই অনুমান করা হয় না।')); return; }
  const m = relModel(d);
  box.append(h('div', {class: 'sg'}, kpi('bolt', 'Guardian', m.supervisor === 'observed' ? 'পর্যবেক্ষণে' : m.supervisor === 'stale' ? 'পুরনো (stale)' : 'দেখা যাচ্ছে না', m.heartbeatAge == null ? 'heartbeat: ' + m.heartbeatState : 'heartbeat বয়স ' + m.heartbeatAge + 's'),
    kpi('warn', 'খোলা ঘটনা', m.open.length, 'critical ' + m.sev.critical + ' · warning ' + m.sev.warning, m.sev.critical ? 'r' : m.open.length ? 'y' : ''),
    kpi('bell', 'অস্বীকৃত (unack)', m.unacknowledged, 'ডেলিভারি বাকি ' + m.pendingDelivery), kpi('check', 'সমাধান হয়েছে', m.resolved)));
  box.append(panel('সার্ভিস স্ট্যাটাস', m.checks.length ? h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['চেক', 'অবস্থা', 'বয়স', 'প্রমাণ'].map(x => h('th', {}, x)))),
    h('tbody', {}, m.checks.map(c => h('tr', {}, h('td', {}, c.check_id), h('td', {}, badge(c.state + (c.stale ? ' · stale' : ''), c.stale ? 'warn' : REL_STATE[c.state] || 'off')), h('td', {}, c.age_seconds + 's'), h('td', {}, h('small', {}, JSON.stringify(c.evidence || {}).slice(0, 120)))))))) : emptyBox('warn', 'কোনো চেক নেই', 'Guardian এখনো কোনো নমুনা লেখেনি।')));
  box.append(panel('ঘটনা (Incidents)', m.open.length + m.resolved ? h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['চেক', 'তীব্রতা', 'প্রথম/শেষ', 'বার', 'অবস্থা', ''].map(x => h('th', {}, x)))),
    h('tbody', {}, (d.incidents || []).map(i => h('tr', {}, h('td', {}, i.check_id), h('td', {}, sevBadge(i.severity)), h('td', {}, h('small', {}, tsFmt(i.first_seen) + ' → ' + tsFmt(i.last_seen))), h('td', {}, i.occurrences),
      h('td', {}, i.resolved_at ? badge('সমাধান', 'ok') : badge(i.acknowledged_at ? 'স্বীকৃত' : 'খোলা', i.acknowledged_at ? 'warn' : 'bad')),
      h('td', {}, !i.resolved_at && !i.acknowledged_at ? h('button', {class: 'btn', on: {click: async () => { const r = await api('/api/admin/guardian/acknowledge', {incident_id: i.incident_id}); if (r && r.error) return alert(r.error); renderReliabilityCentre(box); }}}, 'Acknowledge') : null)))))) : emptyBox('check', 'কোনো ঘটনা নেই', 'রেকর্ড করা incident শূন্য।')));
  const names = {disk: 'ডিস্ক ফাঁকা %', memory: 'মেমরি ফাঁকা %', load: 'লোড (1m)'};
  box.append(panel('রিসোর্স (শেষ ৬ ঘণ্টা)', h('div', {class: 'grid3'}, ...['disk', 'memory', 'load'].map(k => h('div', {}, h('small', {}, names[k]), h('div', {}, relSpark(m.series[k])))))));
  box.append(panel('দৈনিক রিপোর্ট', m.reports.length ? h('div', {class: 'kv'}, ...m.reports.flatMap(r => [h('span', {}, r.report_day), h('span', {}, r.delivered ? 'পাঠানো হয়েছে' : 'ডেলিভারি বাকি')])) : emptyBox('warn', 'রিপোর্ট নেই', 'দৈনিক সারাংশ এখনো তৈরি হয়নি।')));
  box.append(h('div', {class: 'grid2'},
    relUnavailable('Assign / Resolve ও recovery attempts', 'ব্যাকএন্ড এখনো incident assign/resolve বা recovery-attempt ইতিহাস দেয় না। Guardian শুধু পর্যবেক্ষক (recovery_authority=' + m.recoveryAuthority + ').'),
    relUnavailable('Recovery playbook বন্ধ/চালু ও action history', 'playbook registry সার্ভিসে সংযুক্ত নয়; এখানে কোনো playbook নিয়ন্ত্রণ দেখানো হয় না।'),
    relUnavailable('সার্ভিস টপোলজি ও লগ', 'টপোলজি/লগ এন্ডপয়েন্ট নেই; উপরের সার্ভিস স্ট্যাটাস ও heartbeat-ই একমাত্র যাচাই করা তথ্য।')));
}

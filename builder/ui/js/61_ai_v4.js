/* ---------- GB AI Strategy Research: Promotion Gate, ঝুঁকি-পরিসংখ্যান, ব্লক-বুটস্ট্র্যাপ MC, অ্যাসিড টেস্ট ---------- */
const AIV4 = {res: null, req: '', busy: false, signature: null, dataset: null, error: ''};
function advisorSignature() { return JSON.stringify([S, AIOPT.case, AIV4.req]); }
function advisorCurrent() { return AIV4.signature === advisorSignature() && AIV4.dataset === META; }
// Keep context and transport behind the existing authenticated GB AI entry.
function gbAdvisorContext() {
  if (!advisorCurrent() || !AIV4.res || AIV4.busy) return null;
  const gate = AIV4.res.promotion_gate || {};
  if (!['VERIFIED', 'SANDBOX', 'REJECTED'].includes(gate.status)) return null;
  const dq = AIV4.res.quant?.dsr?.dsr;
  return {status: gate.status, dsr: Number.isFinite(dq) ? dq : null,
    failed: (Array.isArray(gate.checks) ? gate.checks : []).filter(x => x && x.ok === false)
      .slice(0, 12).map(x => ({rule: String(x.rule ?? '').slice(0, 150),
        value: typeof x.value === 'number' && Number.isFinite(x.value) ? x.value : 'not_available'}))};
}
function gbAIChatRequest(message, context, {allowPublicModel = false, remember = false} = {}) {
  const question = typeof message === 'string' ? message.trim() : '';
  if (!question || question.length > 2000) return Promise.reject(new Error('১ থেকে ২০০০ অক্ষরের প্রশ্ন দিন।'));
  // The server gets owner identity/credentials only from its authenticated session.
  return api('/api/ai/chat', {message: question, ui_context: context || {},
    allow_llm: allowPublicModel === true, remember: remember === true});
}
const GATE_UI = {VERIFIED: ['ঐতিহাসিক যাচাই পাস', 'up'], SANDBOX: ['স্যান্ডবক্স — শুধু পেপার-ট্রেডিং', 'warn'], REJECTED: ['প্রত্যাখ্যাত', 'dn']};
async function runAdviseV4() {
  if (AIV4.busy || BUSY) return;
  const on = (S.cases || []).map((c, i) => [i, c]).filter(x => x[1].on);
  if (!on.length) { toastMsg('কোনো Case চালু নেই'); return; }
  if (!on.some(x => x[0] === AIOPT.case)) AIOPT.case = on[0][0];
  const signature = advisorSignature(), dataset = META;
  const settings = JSON.parse(JSON.stringify(S)), caseIndex = AIOPT.case, request = AIV4.req;
  AIV4.busy = true; AIV4.error = ''; AIV4.res = null;
  if (CUR_TAB === 'sai' && GBAI.sub === 'advisor') renderScreenAI();
  try {
    // The engine already parses the request; no duplicate network/LLM call
    // is required to start the offline quantitative analysis.
    const r = await runJob({kind: 'advise_v4', settings, opts: {case: caseIndex, req: request}}, 'GB AI Advisor');
    if (!r) { AIV4.error = 'Analysis unavailable. Check job status and dataset.'; return; }
    if (signature !== advisorSignature() || dataset !== META) {
      AIV4.error = 'Settings or dataset changed during analysis. Run again.';
      return;
    }
    AIV4.signature = signature; AIV4.dataset = dataset; AIV4.res = r;
  } catch (e) { AIV4.error = 'Strategy Research চালানো যায়নি। আবার চেষ্টা করুন।'; }
  finally {
    AIV4.busy = false;
    if (CUR_TAB === 'sai' && GBAI.sub === 'advisor') renderScreenAI();
  }
}
function mcFan(mc) {
  if (!mc || !mc.paths) return h('div', {class: 'note'}, 'Monte-Carlo ফ্যান: ট্রেডিং-দিন অপর্যাপ্ত।');
  const W = 560, H = 180, P = mc.paths, ks = ['p5', 'p25', 'p50', 'p75', 'p95'], all = ks.flatMap(k => P[k]), lo = Math.min(0, ...all), hi = Math.max(1, ...all), n = P.p50.length;
  const X = i => 8 + i * (W - 16) / Math.max(1, n - 1), Y = v => H - 10 - (v - lo) / (hi - lo) * (H - 20);
  const pl = k => P[k].map((v, i) => X(i).toFixed(1) + ',' + Y(v).toFixed(1)).join(' ');
  const band = (a, b, op) => '<polygon fill="#19e56f" fill-opacity="' + op + '" points="' + pl(a) + ' ' + P[b].map((v, i) => [X(n - 1 - i), Y(P[b][n - 1 - i])]).map(q => q[0].toFixed(1) + ',' + q[1].toFixed(1)).join(' ') + '"/>';
  const svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto" role="img" aria-label="Monte-Carlo ইক্যুইটি-পরিসর">' + band('p5', 'p95', .10) + band('p25', 'p75', .18) +
    '<line x1="8" x2="' + (W - 8) + '" y1="' + Y(0) + '" y2="' + Y(0) + '" stroke="#6d8678" stroke-dasharray="3 4"/><polyline fill="none" stroke="#39ff8a" stroke-width="2" points="' + pl('p50') + '"/></svg>';
  return h('div', {}, h('div', {html: svg}), h('div', {class: 'note'}, 'ব্লক-বুটস্ট্র্যাপ (' + mc.N + ' পথ, ' + mc.block_days + '-দিনের ব্লক): ছায়া = P5–P95 ও P25–P75, রেখা = মধ্যক। P50 ড্রডাউন ' + inr(mc.dd_p50) + ', P95 ড্রডাউন ' + inr(mc.dd_p95) + ', লাভে শেষ হওয়া simulated পথ ' + mc.p_profit.toFixed(1) + '%, ৫০% capital-এর সমান বা বেশি peak-to-trough drawdown হওয়া পথ ' + mc.p_ruin.toFixed(2) + '%। এটি historical resampling, ভবিষ্যতের probability নয়।'));
}
function drawAdviseV4(root, A) {
  const g = A.promotion_gate || {}, gu = GATE_UI[g.status] || [g.status, 'neu'], q = A.quant || {}, rp = A.recommended_plan || {}, pt = A.perturb || {}, mc = (A.block_mc || {}).final;
  const kv = (k, v, t) => h('div', {class: 'pcell', title: t || ''}, h('small', {}, k), h('b', {}, v == null ? '—' : v));
  const dsr = (q.dsr || {}).dsr, tail = q.tail || {};
  root.append(h('div', {class: 'card'}, h('div', {class: 'body', style: 'flex-direction:column;align-items:stretch'},
    h('div', {class: 'ohead'}, h('span', {class: 'vpill ' + gu[1]}, 'Promotion Gate: ' + gu[0]), h('span', {class: 'olens'}, 'GB AI')),
    h('p', {class: 'osum'}, g.message || ''),
    h('table', {class: 'xray'}, h('tbody', {}, (g.checks || []).map(c => h('tr', {}, h('td', {}, c.rule), h('td', {style: 'width:80px;text-align:right'}, c.value), h('td', {style: 'width:70px;text-align:right;color:var(' + (c.ok ? '--up' : '--dn') + ')'}, c.ok ? 'পাস' : 'ব্যর্থ'))))),
    h('div', {class: 'plangrid'}, kv('Deflated Sharpe', dsr != null ? dsr.toFixed(2) : null, 'কতগুলো সেটিং চেষ্টা হয়েছে তা বাদ দিয়ে Sharpe-এর সম্ভাব্যতা'), kv('স্বতন্ত্র settings পরীক্ষা', q.n_trials), kv('নতুন backtest গণনা', A.computed_runs), kv('সময় (সেকেন্ড)', A.secs == null ? null : Number(A.secs).toFixed(1)), kv('Skew (ট্রেড)', q.skew != null ? Number(q.skew).toFixed(2) : null),
      kv('CVaR 95% / ট্রেড', q.cvar95_trade != null ? inr(q.cvar95_trade) : null), kv('Quarter-Kelly', q.kelly_q != null ? (q.kelly_q * 100).toFixed(1) + '%' : null), kv('২০% DD-র সমতুল্য মূলধন (simulation)', rp.min_capital_for_20pct_dd != null ? inr(rp.min_capital_for_20pct_dd) : null),
      kv('Excess Kurtosis', tail.kurt != null ? Number(tail.kurt).toFixed(2) : null), kv('২× স্লিপেজে নেট', A.slip2x_net != null ? inr(A.slip2x_net) : null)),
    h('h4', {}, 'ঝুঁকির পরিসর (Monte-Carlo)'), mcFan(mc),
    h('h4', {}, 'অ্যাসিড টেস্ট (প্যারামিটার ±১০–১৫%)'),
    pt.runs ? h('div', {class: 'plangrid'}, kv('সম্পন্ন রান', pt.runs), kv('চেষ্টা', pt.attempted), kv('ব্যর্থ রান', pt.failed), kv('লাভজনক', pt.profitable_pct.toFixed(0) + '%'), kv('মধ্যক নেট', inr(pt.median)), kv('সবচেয়ে খারাপ', inr(pt.worst)), kv('রায়', {rock: 'স্থিতিশীল', ok: 'গ্রহণযোগ্য', fragile: 'ভঙ্গুর'}[pt.verdict] || '—')) : h('div', {class: 'note'}, 'সংখ্যাসূচক প্যারামিটার না থাকায় অ্যাসিড টেস্ট প্রযোজ্য নয়।'),
    h('h4', {}, 'সুপারিশকৃত পদক্ষেপ'), h('ul', {class: 'plist'}, (rp.steps || []).map(s => h('li', {}, s))))));
}
// Render detailed analysis from the SAME V4 response. No second engine/job.
function drawAdvisorEvidence(root, A) {
  const cell = v => v == null || (typeof v === 'number' && !Number.isFinite(v)) ? '—' : String(v);
  const money = v => typeof v === 'number' && Number.isFinite(v) ? inr(v) : '—';
  const table = (headers, rows) => h('div', {style:'overflow-x:auto'}, h('table', {class:'xray'},
    h('thead', {}, h('tr', {}, headers.map(x => h('th', {}, x)))),
    h('tbody', {}, rows.map(row => h('tr', {}, row.map(x => h('td', {}, cell(x))))))));
  const panel = (name, children, open=false) => h('details', {class:'card', open},
    h('summary', {style:'padding:14px;font-weight:700;cursor:pointer'}, name),
    h('div', {style:'padding:12px;min-width:0'}, children));
  const unavailable = () => h('p', {class:'note'}, 'এই analysis-এর পর্যাপ্ত evidence নেই।');
  const scope = A.analysis_scope || {};
  root.append(h('h3', {}, 'Strategy Intelligence — ' + cell(A.case)),
    h('p', {class:'note'}, 'একটি নির্বাচিত Case-এর বিশ্লেষণ; পুরো portfolio নয়। Active cases: ' + cell(scope.active_case_count) +
      ' · TRAIN/TEST split: ' + cell(A.split_date) + ' · Historical sessions: ' + cell(scope.observed_session_count) + ' (exchange coverage not certified).'));
  const H = A.health || {}, V = A.validation || {};
  root.append(panel('01 · Quant Health & Diagnosis', [
    h('p', {}, 'Health score: ' + cell(H.score) + ' / 100 · Grade ' + cell(H.grade)),
    table(['Component','Score','Weight %'], (H.parts || []).map(p => [p.k,p.v,p.w])),
    H.dsr_warning ? h('p', {class:'note'}, H.dsr_warning) : null,
    (V.msgs || []).map(m => h('p', {class:'note'}, m)),
    (A.diagnosis || []).length ? (A.diagnosis || []).map(d => h('article', {style:'margin:12px 0'},
      h('b', {}, '[' + d.flag + '] ' + d.k + ' · ' + cell(d.val)), h('p', {}, d.txt))) : unavailable()
  ], true));
  const pack = (name,p) => [name,p?.all?.n,money(p?.all?.net),money(p?.all?.dd),money(p?.train?.net),money(p?.test?.net)];
  root.append(panel('02 · Current vs Suggested Strategy', [
    table(['Profile','Trades','Net','Drawdown','TRAIN','TEST'], [pack('Current',A.base), ...(A.profiles || []).map(p => pack(p.label,p.pack))]),
    ...(A.profiles || []).map(p => h('section', {}, h('h4', {}, p.label),
      p.changes?.length ? table(['Parameter','Current','Suggested'],p.changes.map(c => [c.label,JSON.stringify(c.from),JSON.stringify(c.to)])) : h('p',{},'No changes reported.'))),
    h('p',{class:'note'},'Suggestions are for manual review; no automatic strategy modification or live approval.')
  ]));
  const ablation = rows => rows?.length ? table(['Rule','Trades','TRAIN Δ','TEST Δ','All Δ','TRAIN pick'], rows.map(r => [r.rule,r.n,money(r.d_train),money(r.d_test),money(r.d_net),r.pick?'Candidate':'Keep / inconclusive'])) : unavailable();
  root.append(panel('03 · Entry Rule Contribution', ablation(A.ablation)),
    panel('04 · Exit Rule Contribution', ablation(A.ablation_exit)),
    panel('05 · Indicator & Threshold Research', [
      A.ind_search?.length ? table(['Parameter','Current','Tested','TRAIN Δ','TEST Δ','Selected'],A.ind_search.map(r => [r.param,r.from,r.to,money(r.d_train),money(r.d_test),r.chosen?'Yes':'No'])) : unavailable(),
      A.filters?.length ? table(['Filter','Trades','TRAIN Δ','TEST Δ','Selected'],A.filters.map(r => [r.rule,r.n,money(r.d_train),money(r.d_test),r.chosen?'Yes':'No'])) : unavailable()
    ]),
    panel('06 · Walk-Forward & Out-of-Sample Evidence', [
      h('p',{},'OOS net ' + money(A.wfo?.oos?.net) + ' · Baseline ' + money(A.wfo?.base?.net)),
      A.wfo?.windows?.length ? table(['TRAIN','OOS','OOS net','Baseline','Trades'],A.wfo.windows.map(w => [w.train,w.test,money(w.net_oos),money(w.net_base),w.n_oos])) : unavailable(),
      ...(A.warnings || []).map(w => h('p',{class:'note'},w))
    ]));
}
function advV4Card(root, invalidateExplanation) {
  const ta = h('textarea', {rows: 2, placeholder: 'শর্ত (ঐচ্ছিক): যেমন ড্রডাউন ৮% এর মধ্যে, ব্রেকইভেন অপরিবর্তিত, SL সর্বোচ্চ ২৫%', style: 'width:100%', on: {input: () => { AIV4.req = ta.value; AIV4.res = null; const old = $('#advisorEvidence', root); if (old) old.remove(); invalidateExplanation?.(); }}}); ta.value = AIV4.req;
  const cs = h('select', {on: {change: e => { AIOPT.case = parseInt(e.target.value); renderScreenAI(); }}}); (S.cases || []).forEach((c, i) => { if (c.on) cs.append(h('option', {value: i, selected: i === AIOPT.case}, c.name)); });
  root.append(h('div', {class: 'h2'}, 'Strategy Research'), h('div', {class: 'note'}, 'নির্বাচন শুধু TRAIN-ডেটায়; TEST-ডেটা, ২× স্লিপেজ, Deflated Sharpe ও প্যারামিটার-পারটারবেশনে যাচাই। ফল VERIFIED, SANDBOX বা REJECTED। ঐতিহাসিক ফল; অর্ডার পাঠায় না বা Live অনুমতি দেয় না।'),
    h('div', {class: 'card'}, h('div', {class: 'body', style: 'flex-direction:column;align-items:stretch'}, F('Case', cs), F('শর্ত', ta), h('button', {class: 'btn p', disabled: AIV4.busy, on: {click: runAdviseV4}}, AIV4.busy ? 'বিশ্লেষণ চলছে…' : 'বিশ্লেষণ চালান'))));
  if (AIV4.error) root.append(h('p', {class:'note', role:'status'}, AIV4.error));
  if (AIV4.res && advisorCurrent()) {
    const evidence = h('div', {id:'advisorEvidence'});
    root.append(evidence);
    drawAdviseV4(evidence, AIV4.res);
    drawAdvisorEvidence(evidence, AIV4.res);
  } else if (AIV4.res) root.append(h('p',{class:'note'},'Settings changed. Run again to see current evidence.'));
}

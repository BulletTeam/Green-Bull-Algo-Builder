/* ---------- AI Advisor v4: Promotion Gate, ঝুঁকি-পরিসংখ্যান, ব্লক-বুটস্ট্র্যাপ MC, অ্যাসিড টেস্ট ---------- */
const AIV4 = {res: null, req: '', busy: false};
const GATE_UI = {VERIFIED: ['যাচাইকৃত', 'up'], SANDBOX: ['স্যান্ডবক্স — শুধু পেপার-ট্রেডিং', 'warn'], REJECTED: ['প্রত্যাখ্যাত', 'dn']};
async function runAdviseV4() {
  const on = (S.cases || []).map((c, i) => [i, c]).filter(x => x[1].on);
  if (!on.length) { toastMsg('কোনো Case চালু নেই'); return; }
  if (!on.some(x => x[0] === AIOPT.case)) AIOPT.case = on[0][0];
  let cons = null;
  try { const p = await api('/api/copilot', {mode: 'constraints', text: AIV4.req}); cons = p.constraints || null; } catch (e) {}
  const r = await runJob({kind: 'advise_v4', settings: S, opts: {case: AIOPT.case, req: AIV4.req, constraints: cons}}, 'AI Advisor v4');
  if (r) { AIV4.res = r; if (CUR_TAB === 'ai') renderAI(); }
}
function mcFan(mc) {
  if (!mc || !mc.paths) return h('div', {class: 'note'}, 'Monte-Carlo ফ্যান: ট্রেডিং-দিন অপর্যাপ্ত।');
  const W = 560, H = 180, P = mc.paths, ks = ['p5', 'p25', 'p50', 'p75', 'p95'], all = ks.flatMap(k => P[k]), lo = Math.min(0, ...all), hi = Math.max(1, ...all), n = P.p50.length;
  const X = i => 8 + i * (W - 16) / Math.max(1, n - 1), Y = v => H - 10 - (v - lo) / (hi - lo) * (H - 20);
  const pl = k => P[k].map((v, i) => X(i).toFixed(1) + ',' + Y(v).toFixed(1)).join(' ');
  const band = (a, b, op) => '<polygon fill="#19e56f" fill-opacity="' + op + '" points="' + pl(a) + ' ' + P[b].map((v, i) => [X(n - 1 - i), Y(P[b][n - 1 - i])]).map(q => q[0].toFixed(1) + ',' + q[1].toFixed(1)).join(' ') + '"/>';
  const svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto" role="img" aria-label="Monte-Carlo ইক্যুইটি-পরিসর">' + band('p5', 'p95', .10) + band('p25', 'p75', .18) +
    '<line x1="8" x2="' + (W - 8) + '" y1="' + Y(0) + '" y2="' + Y(0) + '" stroke="#6d8678" stroke-dasharray="3 4"/><polyline fill="none" stroke="#39ff8a" stroke-width="2" points="' + pl('p50') + '"/></svg>';
  return h('div', {}, h('div', {html: svg}), h('div', {class: 'note'}, 'ব্লক-বুটস্ট্র্যাপ (' + mc.N + ' পথ, ' + mc.block_days + '-দিনের ব্লক): ছায়া = P5–P95 ও P25–P75, রেখা = মধ্যক। P50 ড্রডাউন ' + inr(mc.dd_p50) + ', P95 ড্রডাউন ' + inr(mc.dd_p95) + ', লাভের সম্ভাবনা ' + mc.p_profit.toFixed(1) + '%, মূলধনের ৫০% ক্ষয়ের সম্ভাবনা ' + mc.p_ruin.toFixed(2) + '%।'));
}
function drawAdviseV4(root, A) {
  const g = A.promotion_gate || {}, gu = GATE_UI[g.status] || [g.status, 'neu'], q = A.quant || {}, rp = A.recommended_plan || {}, pt = A.perturb || {}, mc = (A.block_mc || {}).final;
  const kv = (k, v, t) => h('div', {class: 'pcell', title: t || ''}, h('small', {}, k), h('b', {}, v == null ? '—' : v));
  const dsr = (q.dsr || {}).dsr, tail = q.tail || {};
  root.append(h('div', {class: 'card'}, h('div', {class: 'body', style: 'flex-direction:column;align-items:stretch'},
    h('div', {class: 'ohead'}, h('span', {class: 'vpill ' + gu[1]}, 'Promotion Gate: ' + gu[0]), h('span', {class: 'olens'}, A.engine || 'GB-QAI v4')),
    h('p', {class: 'osum'}, g.message || ''),
    h('table', {class: 'xray'}, h('tbody', {}, (g.checks || []).map(c => h('tr', {}, h('td', {}, c.rule), h('td', {style: 'width:80px;text-align:right'}, c.value), h('td', {style: 'width:70px;text-align:right;color:var(' + (c.ok ? '--up' : '--dn') + ')'}, c.ok ? 'পাস' : 'ব্যর্থ'))))),
    h('div', {class: 'plangrid'}, kv('Deflated Sharpe', dsr != null ? dsr.toFixed(2) : null, 'কতগুলো সেটিং চেষ্টা হয়েছে তা বাদ দিয়ে Sharpe-এর সম্ভাব্যতা'), kv('চেষ্টা-সংখ্যা', q.n_trials), kv('Skew (ট্রেড)', q.skew != null ? Number(q.skew).toFixed(2) : null),
      kv('CVaR 95% / ট্রেড', q.cvar95_trade != null ? inr(q.cvar95_trade) : null), kv('Quarter-Kelly', q.kelly_q != null ? (q.kelly_q * 100).toFixed(1) + '%' : null), kv('২০% DD-র জন্য ন্যূনতম মূলধন', rp.min_capital_for_20pct_dd != null ? inr(rp.min_capital_for_20pct_dd) : null),
      kv('Excess Kurtosis', tail.kurt != null ? Number(tail.kurt).toFixed(2) : null), kv('২× স্লিপেজে নেট', A.slip2x_net != null ? inr(A.slip2x_net) : null)),
    h('h4', {}, 'ঝুঁকির পরিসর (Monte-Carlo)'), mcFan(mc),
    h('h4', {}, 'অ্যাসিড টেস্ট (প্যারামিটার ±১০–১৫%)'),
    pt.runs ? h('div', {class: 'plangrid'}, kv('রান', pt.runs), kv('লাভজনক', pt.profitable_pct.toFixed(0) + '%'), kv('মধ্যক নেট', inr(pt.median)), kv('সবচেয়ে খারাপ', inr(pt.worst)), kv('রায়', {rock: 'স্থিতিশীল', ok: 'গ্রহণযোগ্য', fragile: 'ভঙ্গুর'}[pt.verdict] || '—')) : h('div', {class: 'note'}, 'সংখ্যাসূচক প্যারামিটার না থাকায় অ্যাসিড টেস্ট প্রযোজ্য নয়।'),
    h('h4', {}, 'সুপারিশকৃত পদক্ষেপ'), h('ul', {class: 'plist'}, (rp.steps || []).map(s => h('li', {}, s))),
    h('div', {class: 'oacts'}, h('button', {class: 'btn p', on: {click: () => { const f = (g.failed || []).map(x => x.rule).join('; '); OMNI.advisor = {status: g.status, failed: g.failed || [], dsr, steps: rp.steps || []}; openOmniAI('Advisor ফলাফল ব্যাখ্যা করো' + (f ? ' — ব্যর্থ গেট: ' + f : '')); }}}, 'Omni-AI দিয়ে ব্যাখ্যা করো')))));
}
function advV4Card(root) {
  const ta = h('textarea', {rows: 2, placeholder: 'শর্ত (ঐচ্ছিক): যেমন ড্রডাউন ৮% এর মধ্যে, ব্রেকইভেন অপরিবর্তিত, SL সর্বোচ্চ ২৫%', style: 'width:100%', on: {input: () => AIV4.req = ta.value}}); ta.value = AIV4.req;
  const cs = h('select', {on: {change: e => AIOPT.case = parseInt(e.target.value)}}); (S.cases || []).forEach((c, i) => { if (c.on) cs.append(h('option', {value: i, selected: i === AIOPT.case}, c.name)); });
  root.append(h('div', {class: 'h2'}, 'AI Advisor v4 — Promotion Gate'), h('div', {class: 'note'}, 'নির্বাচন শুধু TRAIN-ডেটায়; TEST-ডেটা, ২× স্লিপেজ, Deflated Sharpe ও প্যারামিটার-পারটারবেশনে যাচাই। ফল VERIFIED, SANDBOX বা REJECTED। এই বিশ্লেষণ কোনো অর্ডার পাঠায় না।'),
    h('div', {class: 'card'}, h('div', {class: 'body', style: 'flex-direction:column;align-items:stretch'}, F('Case', cs), F('শর্ত', ta), h('button', {class: 'btn p', on: {click: runAdviseV4}}, 'v4 বিশ্লেষণ চালান'))));
  if (AIV4.res) drawAdviseV4(root, AIV4.res);
}

/* ---------- Omni-AI: সবপাতার জন্য একক সহকারী (ড্রয়ার) + পূর্ণ-পর্দার Screen AI ---------- */
const OMNI = {log: [], busy: false, open: false, prefill: ''};
const OMNI_VERDICT = {BUY_NOW: ['এন্ট্রি-যোগ্য', 'up'], SELL_NOW: ['বিক্রয়-কাঠামো', 'up'], BUY_ON_PULLBACK: ['পুলব্যাকে এন্ট্রি', 'warn'], HOLD: ['হোল্ড', 'neu'], TRAIL: ['ট্রেইল-SL', 'info'], BOOK_PARTIAL: ['আংশিক বুক', 'info'],
  EXIT: ['প্রস্থান', 'dn'], AVOID: ['এড়িয়ে চলুন', 'dn'], NO_TRADE: ['ট্রেড নয়', 'neu'], GUIDE: ['নির্দেশিকা', 'neu'], AUDIT: ['নিরীক্ষা', 'info']};
const OMNI_CHIPS = {
  home: ['বাজারের বর্তমান অবস্থা', 'এই পাতায় কী কী আছে'], scan: ['শীর্ষ স্কোরের স্টক কোনগুলো', 'স্ক্যানার কীভাবে ব্যবহার করব'], stock: ['এই স্টকের সুইং প্ল্যান', 'এই স্টকের দীর্ঘমেয়াদি প্ল্যান'],
  mchart: ['এই স্টকের প্ল্যান', 'চার্টে ইন্ডিকেটর কীভাবে যোগ করব'], intel: ['এই পাতার তথ্য কীভাবে পড়ব'], fund: ['এই স্টকের মূল্যায়ন ও প্ল্যান'],
  pf: ['পোর্টফোলিওর ঝুঁকি যাচাই', 'কোন হোল্ডিংয়ে SL নেই'], pfa: ['পোর্টফোলিও রিব্যালান্স প্রস্তাব', 'ঝুঁকি-অবদান ব্যাখ্যা করো'],
  build: ['আয়রন কন্ডর বানাও', 'ড্রডাউন ৮% এর মধ্যে রাখো'], res: ['এই ব্যাকটেস্টের দুর্বলতা', 'Risk Lab কীভাবে পড়ব'], tune: ['অপটিমাইজার কীভাবে চালাব'], ai: ['Promotion Gate কীভাবে কাজ করে', 'আয়রন কন্ডর বানাও'],
  paper: ['আমার ট্রেডিং-আচরণ যাচাই', 'টিল্ট বলতে কী বোঝায়'], pre: ['লাইব্রেরি থেকে স্ট্র্যাটেজি কীভাবে লোড করব'], data: ['ডেমো থেকে লাইভ ডেটায় কীভাবে যাব'], alerts: ['অ্যালার্ট কীভাবে সেট করব'],
  profile: ['LLM Key কোথায় দেব'], settings: ['সেটিংসে কী কী বদলানো যায়'], sai: ['আমার ট্রেডিং-আচরণ যাচাই', 'পোর্টফোলিওর ঝুঁকি যাচাই']};
function collectAIContext() {
  const c = {active_tab: CUR_TAB, lang: (typeof LP !== 'undefined' && LP.lang) || 'bn'};
  try { if (CUR_TAB === 'stock') c.symbol = SK.sym; else if (CUR_TAB === 'mchart') c.symbol = MC.sym; else if (CUR_TAB === 'fund' && typeof FD !== 'undefined' && FD.sym) c.symbol = FD.sym; } catch (e) {}
  try { c.instrument_type = (META && META.info && META.info.name) ? 'FNO' : ''; c.instrument = INAME(); } catch (e) {}
  try { c.settings_snapshot = {cases: (S.cases || []).map(x => ({name: x.name, action: x.action, opt: x.opt, legs: (x.legs || []).length}))}; } catch (e) {}
  if (OMNI.advisor && CUR_TAB === 'ai') c.advisor = OMNI.advisor;
  try { if (LAST && LAST.stats && LAST.stats.all) { const a = LAST.stats.all; c.last_backtest = {n: a.n, net: a.net, dd: a.dd, dd_pct: a.dd_pct, pf: a.pf, win: a.win}; } } catch (e) {}
  return c;
}
function omniHighlight(sel) {
  if (!sel) return; setTimeout(() => { try { const e = document.querySelector(sel); if (e) { e.scrollIntoView({block: 'center', behavior: 'smooth'}); e.classList.add('aihl'); setTimeout(() => e.classList.remove('aihl'), 3200); } } catch (x) {} }, 350);
}
function omniDo(a) {
  try {
    if (a.type === 'navigate') { closeOmniAI(); showTab(a.tab); omniHighlight(a.highlight); }
    else if (a.type === 'open_stock') { closeOmniAI(); SK.sym = a.sym; showTab('stock'); }
    else if (a.type === 'apply_settings') { (a.patches || []).forEach(p => setp(p.path, p.value)); persist(); renderBuild(); toastMsg('সেটিং প্রয়োগ হয়েছে (' + a.patches.length + ' পরিবর্তন)'); }
    else if (a.type === 'load_case') { S.cases.push(a.case); persist(); renderBuild(); closeOmniAI(); showTab('build'); toastMsg('Case লোড হয়েছে: ' + (a.case.name || '')); }
    else if (a.type === 'run_job') {
      closeOmniAI();
      if (a.kind === 'run') { showTab('build'); $('#run').click(); }
      else if (a.kind === 'advise_v4') { showTab('ai'); if (typeof runAdviseV4 === 'function') runAdviseV4(); }
      else if (a.kind === 'stress') showTab('res');
      else if (a.kind === 'portfolio') showTab('pf');
    }
  } catch (e) { toastMsg('অ্যাকশন সম্পন্ন করা যায়নি: ' + e); }
}
function fmtN(v) { return v == null ? '—' : (typeof v === 'number' ? v.toLocaleString('en-IN', {maximumFractionDigits: 2}) : String(v)); }
function planGrid(ep) {
  const cell = (k, v, cls) => h('div', {class: 'pcell ' + (cls || '')}, h('small', {}, k), h('b', {}, v == null || v === '' ? '—' : (typeof v === 'number' ? '₹' + fmtN(v) : String(v))));
  const g = h('div', {class: 'plangrid'});
  g.append(cell('এন্ট্রি', ep.entry), cell('স্টপ-লস', ep.sl, 'dn'), cell('টার্গেট ১', ep.t1, 'up'), cell('টার্গেট ২', ep.t2, 'up'), cell('চূড়ান্ত টার্গেট', ep.tg, 'up'),
    cell('ব্রেকইভেন-ট্রিগার', ep.be_trigger), cell('ট্রেইল', ep.trail_level != null ? ep.trail_level : ep.trail_rule), cell('টাইম-স্টপ', ep.time_stop));
  const q = ep.lots != null ? ep.lots + ' লট' : (ep.qty != null ? ep.qty + ' শেয়ার' : null);
  g.append(cell('সাইজ', q), cell('ঝুঁকির পরিমাণ', ep.risk_amount), cell('R:R (T1 / T2)', ep.rr_t1 != null ? ep.rr_t1 + ' / ' + ep.rr_t2 : null));
  const wrap = h('div', {class: 'planbox'}, g);
  const ls = (t, a) => a && a.length ? h('div', {class: 'plist'}, h('b', {}, t), h('ul', {}, a.map(x => h('li', {}, x)))) : null;
  [ls('হোল্ড-শর্ত', ep.hold_conditions), ls('প্রস্থানের ট্রিগার', ep.exit_triggers), ls('টীকা', ep.notes)].forEach(x => x && wrap.append(x));
  if (ep.be_rule || ep.trail_rule || ep.tg_rule) wrap.append(h('div', {class: 'note'}, [ep.be_rule, ep.trail_rule && 'ট্রেইল: ' + ep.trail_rule, ep.tg_rule].filter(Boolean).join(' · ')));
  if (ep.disclaimer) wrap.append(h('div', {class: 'note dis'}, ep.disclaimer));
  return wrap;
}
function xrayTable(x) {
  const rows = [];
  const walk = (o, p, d) => { Object.keys(o || {}).forEach(k => { const v = o[k], key = p ? p + ' › ' + k : k;
    if (v && typeof v === 'object' && !Array.isArray(v) && d < 3) walk(v, key, d + 1);
    else if (Array.isArray(v)) rows.push([key, v.length && typeof v[0] === 'object' ? v.length + ' এন্ট্রি' : v.join(', ')]);
    else if (v != null && v !== '') rows.push([key, typeof v === 'number' ? fmtN(v) : String(v)]); }); };
  walk(x, '', 0);
  return h('table', {class: 'xray'}, h('tbody', {}, rows.slice(0, 90).map(r => h('tr', {}, h('td', {}, r[0]), h('td', {}, r[1])))));
}
function renderAIMessage(r) {
  const box = h('div', {class: 'omsg'});
  if (r.error) { box.append(h('div', {class: 'obanner dn'}, 'ত্রুটি: ' + r.error)); return box; }
  if (r.demo_blocked) {
    box.append(h('div', {class: 'obanner dn'}, h('b', {}, 'ডেমো ডেটা — বিশ্লেষণ স্থগিত'), h('p', {}, r.summary_bn || ''), h('button', {class: 'btn', on: {click: () => { closeOmniAI(); showTab('data'); }}}, 'Data Manager খুলুন')));
    return box;
  }
  const vv = OMNI_VERDICT[r.verdict] || [r.verdict || '', 'neu'];
  box.append(h('div', {class: 'ohead'}, r.verdict ? h('span', {class: 'vpill ' + vv[1]}, vv[0]) : null, h('span', {class: 'olens'}, (r.lenses || [r.lens]).join(' · ').replace(/_/g, ' '))));
  box.append(h('p', {class: 'osum'}, r.summary_bn || ''));
  if (r.behavioral_note) box.append(h('div', {class: 'obanner warn'}, h('b', {}, 'আচরণগত শিল্ড'), h('p', {}, r.behavioral_note)));
  if (r.execution_plan) {
    const plans = r.execution_plans || {}, ks = Object.keys(plans).filter(k => plans[k]);
    if (ks.length > 1) {
      const host = h('div', {}), draw = k => { host.innerHTML = ''; host.append(planGrid(plans[k])); };
      box.append(tabs(ks.map(k => [k, k === 'swing' ? 'সুইং' : 'দীর্ঘমেয়াদি']), ks[0], draw), host); draw(ks[0]);
    } else box.append(planGrid(r.execution_plan));
  }
  if ((r.memory_recall || []).length) box.append(h('div', {class: 'mchips'}, h('small', {}, 'স্মৃতি: '), r.memory_recall.map(m => h('span', {class: 'mchip', title: m.text}, (m.symbol || m.kind) + (m.regime_tag ? ' · ' + m.regime_tag : '')))));
  if (r.quant_xray && Object.keys(r.quant_xray).length) {
    const d = h('details', {class: 'xr'}, h('summary', {}, 'Quant X-Ray'), xrayTable(r.quant_xray)); box.append(d);
  }
  if ((r.ui_actions || []).length) box.append(h('div', {class: 'oacts'}, r.ui_actions.map(a => h('button', {class: 'btn', on: {click: () => omniDo(a)}}, a.label || a.type))));
  box.append(h('div', {class: 'omet'}, r.llm_used ? 'ভাষা: LLM-মার্জিত · সংখ্যা: গণনা-ইঞ্জিন' : 'নিয়ম-ভিত্তিক গণনা'));
  return box;
}
async function omniAsk(q) {
  if (OMNI.busy || !q) return; OMNI.busy = true; OMNI.log.push({w: 'u', t: q}); omniPaint();
  let key = ''; try { key = (document.querySelector('#aikey') || {}).value || ''; } catch (e) {}
  try { const r = await api('/api/ai/chat', {message: q, ui_context: collectAIContext(), key}); OMNI.log.push({w: 'a', r}); }
  catch (e) { OMNI.log.push({w: 'a', r: {error: String(e)}}); }
  OMNI.busy = false; omniPaint();
}
function omniPaint() {
  document.querySelectorAll('.omni-log').forEach(box => {
    box.innerHTML = '';
    if (!OMNI.log.length) box.append(h('div', {class: 'note'}, 'প্রশ্ন লিখুন: স্টক/F&O প্ল্যান, পোর্টফোলিও যাচাই, স্ট্র্যাটেজি গঠন বা অ্যাপ ব্যবহার। সংখ্যা সবসময় গণনা-ইঞ্জিনের; ডেমো ডেটায় কোনো রায় দেওয়া হয় না।'));
    OMNI.log.forEach(m => box.append(m.w === 'u' ? h('div', {class: 'msg u'}, m.t) : renderAIMessage(m.r)));
    if (OMNI.busy) box.append(h('div', {class: 'msg a'}, 'বিশ্লেষণ চলছে…'));
    box.scrollTop = box.scrollHeight;
  });
  document.querySelectorAll('.omni-chips').forEach(c => { c.innerHTML = ''; (OMNI_CHIPS[CUR_TAB] || OMNI_CHIPS.home).forEach(t => c.append(h('button', {class: 'chipb', on: {click: () => omniAsk(t)}}, t))); });
}
function omniBody() {
  const inp = h('input', {class: 'omni-in', placeholder: 'প্রশ্ন লিখুন…', value: OMNI.prefill, on: {keydown: e => { if (e.key === 'Enter' && inp.value.trim()) { omniAsk(inp.value.trim()); inp.value = ''; } }}});
  OMNI.prefill = '';
  const send = h('button', {class: 'btn p', 'aria-label': 'পাঠান', html: ic('send'), on: {click: () => { if (inp.value.trim()) { omniAsk(inp.value.trim()); inp.value = ''; } }}});
  return h('div', {class: 'omni-wrap'}, h('div', {class: 'omni-log chat'}), h('div', {class: 'omni-chips chips'}), h('div', {class: 'frow omni-input'}, inp, send));
}
function mountOmniAI() {
  if ($('#omni')) return;
  const dr = h('aside', {id: 'omni', hidden: true, 'aria-label': 'Omni-AI'},
    h('div', {class: 'obg', on: {click: closeOmniAI}}),
    h('div', {class: 'opn'},
      h('div', {class: 'ohd'}, h('span', {class: 'obull', html: '<svg viewBox="0 0 64 64"><use href="#bull"/></svg>'}), h('div', {}, h('b', {}, 'GB-QAI · Omni-AI'), h('small', {id: 'octx'}, '')),
        h('button', {class: 'ibtn', title: 'পূর্ণ পর্দা', 'aria-label': 'পূর্ণ পর্দা', html: ic('expand'), on: {click: () => { closeOmniAI(); showTab('sai'); }}}),
        h('button', {class: 'ibtn', title: 'বন্ধ', 'aria-label': 'বন্ধ', html: ic('close'), on: {click: closeOmniAI}})),
      omniBody()));
  document.body.append(dr);
}
function openOmniAI(prefill) {
  mountOmniAI(); OMNI.open = true; if (prefill) { const i = document.querySelector('#omni .omni-in'); if (i) i.value = prefill; }
  const d = $('#omni'); d.hidden = false; const c = $('#octx'); if (c) { const pg = PAGES.find(p => p[0] === CUR_TAB); c.textContent = 'প্রসঙ্গ: ' + (pg ? pg[1] : '') + (collectAIContext().symbol ? ' · ' + collectAIContext().symbol : ''); }
  omniPaint(); setTimeout(() => { const i = d.querySelector('.omni-in'); if (i) i.focus(); }, 60);
}
function closeOmniAI() { const d = $('#omni'); if (d) d.hidden = true; OMNI.open = false; }
/* পূর্ণ-পর্দা পেজ (sai) — একই কথোপকথন-অবস্থা */
function renderScreenAI() {
  const root = $('#t-sai'); root.innerHTML = '';
  root.append(h('div', {class: 'aihero'}, h('div', {class: 'aiart'}), h('div', {}, h('h3', {}, 'GB-QAI · Quant Analysis Assistant'), h('p', {}, 'ইকুইটি ও F&O প্ল্যান, পোর্টফোলিও, স্ট্র্যাটেজি গঠন এবং অ্যাপ-নির্দেশিকা একই জায়গায়'))), h('div', {class: 'card', style: 'padding:10px'}, omniBody()));
  omniPaint();
}

/* ---------- Screen AI: Ask Anything / Chart Explainer / Trading Ideas / Strategy Doctor ---------- */
const SAI = {mode: 'ask', sym: '', log: []};
const SAI_MODES = [['ask', 'Ask Anything'], ['chart', 'Chart Explainer'], ['ideas', 'Trading Ideas'], ['doctor', 'Strategy Doctor']];
const SAI_CHIPS = {ask: ['আজ বাজার কেমন?', 'কোন সেক্টর শক্তিশালী?', 'RSI ও MACD কী?'], chart: ['এই চার্ট ব্যাখ্যা করো'], ideas: ['আজকের ২টি আইডিয়া'], doctor: ['শেষ ব্যাকটেস্টের দুর্বলতা']};
async function renderScreenAI() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const root = $('#t-sai'); root.innerHTML = ''; const logBox = h('div', {class: 'chat'});
  const ask = async q => { SAI.log.push(['u', q]); paint(); let key = ''; try { key = (document.querySelector('#aikey') || {}).value || ''; } catch (e) {}
    try { const r = await mk('ai', {mode: SAI.mode, q, sym: SAI.sym, key}); SAI.log.push(['a', r.text + (r.rule_based ? '' : '')]); } catch (e) { SAI.log.push(['a', 'ত্রুটি: ' + e]); } paint(); };
  const paint = () => {
    logBox.innerHTML = ''; SAI.log.forEach(([w, t]) => logBox.append(h('div', {class: 'msg ' + w}, t))); if (!SAI.log.length) logBox.append(h('div', {class: 'note'}, 'প্রশ্ন লিখুন বা নিচের চিপ চাপুন। উত্তর গণনা-করা ডেটার ওপর ভিত্তি করে; প্রোফাইলে LLM Key থাকলে ব্যাখ্যা আরও বিস্তারিত, না থাকলে নিয়ম-ভিত্তিক সারাংশ।'));
    logBox.scrollTop = 1e9; chips.innerHTML = ''; (SAI_CHIPS[SAI.mode] || []).forEach(c => chips.append(h('button', {class: 'chipb', on: {click: () => ask(c)}}, c)));
  };
  const chips = h('div', {class: 'chips'}), inp = h('input', {placeholder: 'Ask anything…', style: 'flex:1', on: {keydown: e => { if (e.key === 'Enter' && inp.value.trim()) { ask(inp.value.trim()); inp.value = ''; } }}});
  root.append(h('div', {class: 'aihero'}, h('div', {class: 'aiart'}), h('div', {}, h('h3', {}, 'Screen AI — Green Bull Quant Copilot'), h('p', {}, 'চার্ট ব্যাখ্যা, ট্রেডিং আইডিয়া ও স্ট্র্যাটেজি ডক্টর'), h('span', {class: 'on'}, 'Online'))),
    tabs(SAI_MODES, SAI.mode, k => { SAI.mode = k; renderScreenAI(); }),
    h('div', {class: 'frow'}, h('label', {}, 'স্টক (ঐচ্ছিক)', h('select', {on: {change: e => SAI.sym = e.target.value}}, [''].concat(UNI_LIST()).map(s => h('option', {value: s, selected: s === SAI.sym}, s || 'পুরো বাজার'))))),
    h('div', {class: 'card', style: 'padding:10px'}, logBox, chips, h('div', {class: 'frow'}, inp, h('button', {class: 'btn', on: {click: () => { if (inp.value.trim()) { ask(inp.value.trim()); inp.value = ''; } }}}, '➤'))));
  paint();
}

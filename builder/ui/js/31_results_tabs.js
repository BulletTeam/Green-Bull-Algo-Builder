/* ---------- Backtest Results: লম্বা এক-কলাম → ৬ ট্যাবের ওয়ার্কস্পেস (রেন্ডার-পরবর্তী গ্রুপিং) ---------- */
const RES_TABS = [['ov', 'Overview', 'chart'], ['st', 'Statistics', 'analytics'], ['bk', 'Breakdown', 'data'], ['rk', 'Risk Lab', 'bulb'], ['hm', 'Heatmaps', 'scan'], ['tr', 'Trades', 'paper']];
const RES_MAP = [[/পুরো পরিসংখ্যান|রিস্ক-অ্যাডজাস্টেড|টপ-৫ ড্রডাউন/, 'st'], [/টাইমিং|সপ্তাহের দিন|এক্সিটের কারণ|Case অনুযায়ী|CE \/ PE|DTE|হোল্ডিং|প্রিমিয়াম \(|বছর অনুযায়ী|মাস অনুযায়ী/, 'bk'],
  [/SL \/ টার্গেট|মার্কেট রেজিম|ই-রেশিও|E-Ratio|MAE বনাম|স্ট্রেস টেস্ট/i, 'rk'], [/হিটম্যাপ/, 'hm'], [/ট্রেড তালিকা/, 'tr'], [/ইকুইটি|ড্রডাউন কার্ভ/, 'ov']];
let RES_CUR = 'ov';
function tabifyResults() {
  const root = $('#t-res'); if (!root || root.querySelector('.rtabs')) return;
  const kids = [...root.children], panels = {}; RES_TABS.forEach(([k]) => panels[k] = h('div', {class: 'rpanel', 'data-p': k}));
  let cur = 'ov';
  kids.forEach(e => { if (e.tagName === 'H3') { const t = e.textContent; const m = RES_MAP.find(([re]) => re.test(t)); cur = m ? m[1] : 'bk'; } panels[cur].append(e); });
  // Overview-এ মূল সূচক ছাড়া কিছু না থাকলে ফাঁকা থাকবে না
  const bar = h('div', {class: 'seg rtabs'}); const pick = k => { RES_CUR = k; bar.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.k === k)); Object.entries(panels).forEach(([x, p]) => p.hidden = x !== k); if (k === 'ov' && typeof drawEq === 'function') setTimeout(drawEq, 0); if (k === 'rk' && SCAT_REDRAW) setTimeout(SCAT_REDRAW, 0); };
  RES_TABS.forEach(([k, l, i]) => bar.append(h('button', {'data-k': k, html: ic(i) + '<span>' + l + '</span>', on: {click: () => pick(k)}})));
  root.innerHTML = ''; root.append(bar, ...Object.values(panels)); pick(RES_CUR);
}
(function () { const _rr = renderResults; window.renderResults = function (res) { _rr(res); try { tabifyResults(); } catch (e) { console.error(e); } }; })();

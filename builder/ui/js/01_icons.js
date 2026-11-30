/* ---------- Green Bull আইকন সেট (লাইন-আইকন, ২৪ গ্রিড) + ইমোজি→আইকন রূপান্তর ---------- */
const ICO = {
  home: 'M4 11l8-7 8 7M6 10v10h12V10M10 20v-6h4v6',
  scan: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-5-5M8 11h6M11 8v6',
  stock: 'M4 20h16M6 20V10M11 20V5M16 20v-7M21 20V8',
  chart: 'M4 4v16h16M7 15l4-5 3 3 5-7',
  globe: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18',
  ai: 'M12 3l1.8 4.6L18.5 9l-4.7 1.4L12 15l-1.8-4.6L5.5 9l4.7-1.4zM18 15l.9 2.1L21 18l-2.1.9L18 21l-.9-2.1L15 18l2.1-.9z',
  fund: 'M5 3h14v18H5zM9 8h6M9 12h6M9 16h3',
  wallet: 'M3 7h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 7l2-3h12M16 14h2',
  analytics: 'M12 12m-8 0a8 8 0 1 0 16 0 8 8 0 1 0-16 0M12 12V4M12 12l6 5',
  build: 'M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4',
  flask: 'M9 3h6M10 3v6L5 19a1.5 1.5 0 0 0 1.4 2h11.2a1.5 1.5 0 0 0 1.4-2l-5-10V3M8 15h8',
  tune: 'M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1',
  paper: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5',
  library: 'M6 3h12v18l-6-4-6 4z',
  data: 'M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4',
  user: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c0-4 3.6-6 8-6s8 2 8 6',
  gear: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-5-5',
  expand: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
  menu: 'M4 7h16M4 12h16M4 17h16',
  close: 'M6 6l12 12M18 6L6 18',
  bolt: 'M13 2L4 14h7l-1 8 9-12h-7z',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  warn: 'M12 3l10 18H2zM12 10v5M12 18v.5',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  checkc: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12.5l3 3 5-6',
  xc: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9 9l6 6M15 9l-6 6',
  stop: 'M8 3h8l5 5v8l-5 5H8l-5-5V8zM9 9l6 6M15 9l-6 6',
  plus: 'M12 5v14M5 12h14',
  trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6',
  save: 'M5 3h12l3 3v15H5zM8 3v6h8V3M8 21v-7h8v7',
  refresh: 'M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2',
  calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  target: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM12 11a1 1 0 1 0 0 2 1 1 0 0 0 0-2z',
  flame: 'M12 3c1 4 5 6 5 11a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-4-1-6 1-10z',
  bulb: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10c1 1 1 2 1 3h6c0-1 0-2 1-3a6 6 0 0 0-4-10z',
  folder: 'M3 6h6l2 2h10v11H3z',
  lock: 'M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4M12 15v2',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
  download: 'M12 4v11M7 11l5 5 5-5M4 20h16',
  upload: 'M12 16V5M7 9l5-5 5 5M4 20h16',
  send: 'M21 3L3 11l7 3 3 7zM10 14l4-4',
  chat: 'M4 5h16v11H9l-5 4z',
  news: 'M4 4h13v16H6a2 2 0 0 1-2-2zM17 8h3v10a2 2 0 0 1-2 2M8 8h5M8 12h5M8 16h3',
  coin: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2 0 0 1 5 0c0 2-5 1.5-5 4a2.5 2 0 0 0 5 0M12 7v10',
  building: 'M4 21V6l8-3 8 3v15M9 21v-5h6v5M8 9h2M14 9h2M8 13h2M14 13h2',
  pin: 'M9 3h6l-1 6 3 3H7l3-3zM12 12v9',
  star: 'M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z',
  trophy: 'M7 4h10v5a5 5 0 0 1-10 0zM7 6H4v2a3 3 0 0 0 3 3M17 6h3v2a3 3 0 0 1-3 3M12 14v4M8 21h8M10 18h4',
  scale: 'M12 3v18M6 21h12M5 7h14M5 7l-3 7a3 3 0 0 0 6 0zM19 7l-3 7a3 3 0 0 0 6 0z',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19',
  plug: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4',
  ruler: 'M3 17L17 3l4 4L7 21zM8 10l2 2M11 7l2 2M5 13l2 2',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  dots: 'M5 12h.01M12 12h.01M19 12h.01',
  pulse: 'M3 12h4l2-6 4 12 2-6h6',
  bull: null
};
const ic = (n, s) => { const p = ICO[n]; return p ? '<svg class="ic" viewBox="0 0 24 24"' + (s ? ' width="' + s + '" height="' + s + '"' : '') + '><path d="' + p + '"/></svg>' : ''; };
const icEl = (n, s) => { const w = document.createElement('span'); w.className = 'icw'; w.innerHTML = ic(n, s); return w; };
const EMO = {'📈': 'chart', '📉': 'chart', '💹': 'chart', '📊': 'analytics', '✅': 'checkc', '🟢': '.g', '🟩': '.g', '🟡': '.y', '🔴': '.r', '⛔': 'stop', '🛑': 'stop', '🎯': 'target', '❌': 'xc', '🤖': 'ai', '🧠': 'ai', '🗣': 'ai',
  '💾': 'save', '🗑': 'trash', '🛡': 'shield', '🏥': 'shield', '🩺': 'shield', '⚖': 'scale', '📄': 'paper', '🧾': 'paper', '⬇': 'download', '⬆': 'upload', '🔁': 'refresh', '🔄': 'refresh', '👤': 'user', '🔌': 'plug', '🔗': 'link',
  '📂': 'folder', '📁': 'folder', '🗂': 'folder', '🌐': 'globe', '🌦': 'globe', '💼': 'wallet', '🏆': 'trophy', '⭐': 'star', '🧩': 'build', '📐': 'ruler', '📏': 'ruler', '📌': 'pin', '⚡': 'bolt', '🚀': 'bolt', '➕': 'plus', '➤': 'send', '📨': 'send',
  '🧪': 'flask', '🔬': 'flask', '⚙': 'gear', '👁': 'eye', '🏦': 'building', '🏢': 'building', '🔔': 'bell', '🎛': 'tune', '☀': 'sun', '🗄': 'data', '🕳': 'data', '🪨': 'data', '🌫': 'data', '🔍': 'search', '🔎': 'search', '📆': 'calendar', '📅': 'calendar',
  '⏱': 'clock', '⏰': 'clock', '🔥': 'flame', '📚': 'library', '💰': 'coin', '👌': 'check', '🔒': 'lock', '💡': 'bulb', '💬': 'chat', '⚠': 'warn'};
const EMO_RX = /[\u{1F000}-\u{1FAFF}⛔✅❌⚠⚖⚙☀⭐⏰⏱⬇⬆➕➤️]/gu;
function deemoji(root) {
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), hits = [];
  for (let n; (n = w.nextNode());) { EMO_RX.lastIndex = 0; if (EMO_RX.test(n.nodeValue)) hits.push(n); }
  hits.forEach(n => {
    const par = n.parentNode; if (!par) return; const tag = par.nodeName;
    EMO_RX.lastIndex = 0; const t = n.nodeValue;
    if (tag === 'OPTION' || tag === 'TEXTAREA' || tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TITLE') { n.nodeValue = t.replace(EMO_RX, '').replace(/^\s+/, ''); return; }
    const f = document.createDocumentFragment(); let last = 0, m; EMO_RX.lastIndex = 0;
    while ((m = EMO_RX.exec(t))) { if (m.index > last) f.append(t.slice(last, m.index)); const k = EMO[m[0]];
      if (k && k[0] === '.') { const d = document.createElement('i'); d.className = 'sdot ' + k.slice(1); f.append(d); } else if (k) f.append(icEl(k)); last = m.index + m[0].length; }
    f.append(t.slice(last).replace(/^️/, '')); par.replaceChild(f, n);
  });
}
let DEMO_Q = 0;
new MutationObserver(() => { if (DEMO_Q) return; DEMO_Q = requestAnimationFrame(() => { DEMO_Q = 0; deemoji(document.body); }); }).observe(document.documentElement, {childList: true, subtree: true, characterData: true});

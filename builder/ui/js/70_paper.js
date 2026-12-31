/* ---------- 📄 Paper (রিপ্লে + লাইভ) ---------- */
let PP = {revisionKey: '', library: [], pendingRevision: null, selected: '', sessions: [], generation: 0, mode: 'replay', from: '', to: '', step: 30, delay: 0, band: 3, feed: '', timer: null, last: null, test: null, sig: '', run: null, stopping: false};
// A Library strategy can have multiple immutable snapshots. A choice is an
// exact (strategy_id, snapshot_hash) tuple, not the current mutable row.
function paperRevisionOptions(items,inst){
  const valid=[];
  for(const item of Array.isArray(items)?items:[]){
    if(!item||typeof item.id!=='string'||!item.id||!Array.isArray(item.paper_revisions))continue;
    for(const rev of item.paper_revisions){
      if(!rev||typeof rev.name!=='string'||!rev.name.trim()||rev.inst!==inst||
         typeof rev.snapshot_hash!=='string'||!/^[0-9a-f]{64}$/.test(rev.snapshot_hash))continue;
      valid.push({key:JSON.stringify([item.id,rev.snapshot_hash]),strategy_id:item.id,snapshot_hash:rev.snapshot_hash,name:rev.name});
    }
  }
  const counts=new Map();for(const v of valid)counts.set(v.key,(counts.get(v.key)||0)+1);
  return valid.filter(v=>counts.get(v.key)===1);
}
function paperOpenRevision(choice){
  PP.pendingRevision=choice.key;PM.tab='strat';showTab('paper');
}
function selectedPaperRevision(){
  return paperRevisionOptions(PP.library,META?.info?.inst).find(v=>v.key===PP.revisionKey)||null;
}
function ppRun() { return !!(PP.last && PP.last.running); }
function paperStatusPath() { return '/api/paper/status' + (PP.selected ? '?id='+encodeURIComponent(PP.selected) : ''); }
function updatePaperSessions(r) {
  PP.last=r.sess; PP.sessions=r.sessions||[];
  if(PP.last) PP.selected=PP.last.id||PP.selected;
  else if(PP.selected && !PP.sessions.some(s=>s.id===PP.selected) && PP.sessions.length) {
    PP.selected=PP.sessions[PP.sessions.length-1].id; PP.generation++;
  }
  const root=$('#pp-active'); if(!root)return;
  root.replaceChildren();
  if(!PP.sessions.length)return;
  const select=h('select',{'aria-label':'Paper session'},PP.sessions.map(s=>h('option',{value:s.id},(s.name||s.id)+' · '+s.status)));
  select.value=PP.selected;
  select.onchange=()=>{PP.selected=select.value;PP.generation++;PP.sig='';paperPoll();};
  root.append(h('div',{class:'note'},'Paper sessions · '+PP.sessions.filter(s=>s.running).length+' running'),select);
}
function paperPoll() {
  clearInterval(PP.timer);
  const tick = async () => {
    if ($('#t-paper').hidden || (window.PP_ROOT && !PP_ROOT.isConnected)) { clearInterval(PP.timer); return; }
    try {
      const gen=PP.generation;
      const r = await api(paperStatusPath()); if(gen!==PP.generation)return; updatePaperSessions(r);
      const rn = ppRun();
      if (PP.run !== rn) { PP.run = rn; PP.stopping = false; drawPaperForm(); loadPaperList(); }
      drawPaperStat();
      if (!rn && !PP.sessions.some(s=>s.running)) clearInterval(PP.timer);
    } catch (e) {}
  };
  PP.timer = setInterval(tick, PP.stopping ? 600 : 1500); tick();
}
function renderPaper() {
  const root = window.PP_ROOT || $('#t-paper'); root.innerHTML = '';
  root.append(h('div', {class: 'h2'}, '📄 Paper Trading'),
    h('div', {class: 'note'}, 'শুধু Strategy Library-তে সংরক্ষিত স্ট্র্যাটেজি একই ব্যাকটেস্ট-কোডে চালিয়ে "এখন পর্যন্ত জানা ডেটা" দিয়ে ট্রেড দেখায়; আসল অর্ডার যায় না। রিপ্লে = পুরনো দিন লাইভের মতো চালানো (ফিড ছাড়া); লাইভ = আপনার নির্বাচিত সমর্থিত ডেটা ব্রোকার থেকে আজকের বাজার।'),
    h('div', {class: 'h2'}, '📈 লাইভ চার্ট'), liveChartCard({open: false}),
    h('div', {id: 'pp-active'}), h('div', {id: 'pp-form'}), h('div', {id: 'pp-stat'}), h('div', {id: 'pp-list'}));
  const gen=++PP.generation;
  const requested=PP.pendingRevision; PP.pendingRevision=null;
  PP.selected=''; PP.revisionKey=''; PP.library=[];
  Promise.all([api(paperStatusPath()),api('/api/vault/list',{})]).then(([r,library]) => { if(gen!==PP.generation)return; PP.library=Array.isArray(library.items)?library.items:[]; PP.revisionKey=requested||''; if(!selectedPaperRevision())PP.revisionKey=''; updatePaperSessions(r); PP.run = ppRun(); drawPaperForm(); drawPaperStat(); loadPaperList(); if (PP.run||PP.sessions.some(s=>s.running)) paperPoll(); });
}
function drawPaperForm() {
  const f = $('#pp-form'); if (!f) return; f.innerHTML = '';
  if (PP.sessions.filter(s=>s.running).length>=4) {f.append(h('div',{class:'note'},'4 paper sessions running. Stop one before starting another.'));return;}
  const i = META.info, dEnd = i.spot_to, d0 = new Date(dEnd); d0.setDate(d0.getDate() - 28);
  if (!PP.from) PP.from = d0.toISOString().slice(0, 10); if (!PP.to) PP.to = dEnd;
  const ms = h('select', {}, h('option', {value: 'replay'}, '🔁 রিপ্লে (পুরনো দিন)'), h('option', {value: 'live'}, '🟢 লাইভ (আজকের বাজার)')); ms.value = PP.mode;
  ms.addEventListener('change', () => { PP.mode = ms.value; drawPaperForm(); });
  const choices=paperRevisionOptions(PP.library,i.inst);
  const chosen = h('select', {'aria-label':'Saved strategy revision'}, h('option',{value:''},'Strategy Library revision বাছুন'),
    choices.map(item=>h('option',{value:item.key},item.name+' · '+item.snapshot_hash.slice(0,12))));
  chosen.value=PP.revisionKey;
  chosen.onchange=()=>{PP.revisionKey=chosen.value;};
  const box = h('div', {class: 'body'}, F('সংরক্ষিত স্ট্র্যাটেজি', chosen), F('মোড', ms));
  if(!choices.length)box.append(h('div',{class:'note'},'No explicit saved revision for this instrument. Save a new revision in Strategy Library; legacy entries cannot run automatically.'));
  box.append(h('button',{class:'btn s',on:{click:async()=>{const gen=PP.generation;try{const r=await api('/api/vault/list',{});if(gen!==PP.generation||!f.isConnected)return;if(r.error)throw Error(r.error);PP.library=r.items||[];if(!selectedPaperRevision())PP.revisionKey='';drawPaperForm();}catch(e){alert(String(e));}}}},'Refresh Library'));
  if (PP.mode === 'replay') {
    const a = h('input', {type: 'date', value: PP.from}), b = h('input', {type: 'date', value: PP.to});
    a.addEventListener('change', () => PP.from = a.value); b.addEventListener('change', () => PP.to = b.value);
    const sp = h('select', {}, h('option', {value: 0}, 'তাৎক্ষণিক'), h('option', {value: 0.05}, 'দ্রুত'), h('option', {value: 0.4}, 'ধীরে')); sp.value = PP.delay;
    sp.addEventListener('change', () => PP.delay = parseFloat(sp.value));
    const stp = h('select', {}, h('option', {value: 30}, 'প্রতি ৩০ মিনিটে (দ্রুত)'), h('option', {value: 15}, 'প্রতি ১৫ মিনিটে'), h('option', {value: 0}, 'প্রতি চার্ট-বারে (ধীর)')); stp.value = PP.step;
    stp.addEventListener('change', () => PP.step = parseInt(stp.value));
    box.append(F('শুরু', a), F('শেষ', b), F('টিক-ধাপ', stp), F('গতি', sp));
  } else {
    const pv = h('select', {}, h('option', {value: ''}, 'ডেটা ব্রোকার বাছুন'), h('option', {value: 'upstox'}, 'Upstox'), h('option', {value: 'groww'}, 'Groww (পরীক্ষামূলক পেপার)'), h('option', {value: 'kotak', disabled: true}, 'Kotak (পেপার অ্যাডাপ্টার বাকি)'), h('option', {value: 'zerodha', disabled: true}, 'Zerodha (শীঘ্রই)'), h('option', {value: 'angel', disabled: true}, 'Angel One (শীঘ্রই)'), h('option', {value: 'dhan', disabled: true}, 'Dhan (শীঘ্রই)'));
    pv.value = PP.feed;
    pv.addEventListener('change', () => { PP.feed = pv.value; PP.test = null; drawPaperForm(); });
    const bn = h('input', {type: 'number', value: PP.band, min: 1, max: 8}); bn.addEventListener('change', () => PP.band = parseInt(bn.value) || 3);
    const out = h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'});
    const showTest = () => { out.innerHTML = !PP.test ? '' : PP.test === 'run' ? 'টেস্ট চলছে…' : PP.test.checks.map(c => (c.ok ? '✅ ' : '❌ ') + c.name + ' — ' + String(c.detail).replace(/</g, '&lt;')).join('<br>') + (PP.test.all_ok ? '<br><b>স্পট ও ATM কলের আজকের ক্যান্ডেল পাওয়া গেছে।</b>' : '<br><b style="color:#f5c542">কিছু ধাপ ব্যর্থ। ছুটি/বাজার বন্ধে ক্যান্ডেল ০ স্বাভাবিক; নয়তো এই লেখা আমাকে পাঠান।</b>'); };
    box.append(F('ব্রোকার ফিড', pv), F('ATM-এর দুই পাশে স্ট্রাইক', bn),
      h('button', {class: 'btn s', on: {click: async () => { if (!PP.feed) { alert('ডেটা ব্রোকার বাছুন'); return; } const source = PP.feed; PP.test = 'run'; showTest(); try { const result = await api('/api/live/test', {inst: (META.info.inst || 'N50'), provider: source}); if (source === PP.feed && out.isConnected) PP.test = result; } catch (e) { if (source === PP.feed && out.isConnected) PP.test = {checks: [{name: 'ত্রুটি', ok: false, detail: String(e)}]}; } if (out.isConnected) showTest(); }}}, '🔌 লাইভ কানেকশন টেস্ট'), out);
    showTest();
  }
  const kl = h('input', {type: 'number', min: 0, placeholder: '0 = প্রোফাইল ডিফল্ট', value: PP.kill_loss || ''}); kl.addEventListener('change', () => PP.kill_loss = parseFloat(kl.value) || 0);
  box.append(F('⛔ Kill-Switch: দৈনিক সর্বোচ্চ লস ₹', kl));
  if (PP.mode === 'live') {
    const kf = h('input', {type: 'number', min: 0, placeholder: '0 = বন্ধ', value: PP.kill_feed || ''}); kf.addEventListener('change', () => PP.kill_feed = parseInt(kf.value) || 0);
    box.append(F('ফিড টানা ব্যর্থ হলে বন্ধ (বার)', kf), profStrip());
  }
  box.append(h('button', {class: 'btn g', on: {click: async e => {
    if (PP.mode === 'live' && !PP.feed) { alert('ডেটা ব্রোকার বাছুন'); return; }
    const choice=selectedPaperRevision();
    if (!choice) { alert('Select an exact saved Strategy Library revision'); return; }
    if(PP.starting)return;
    PP.starting=true; e.currentTarget.disabled=true;
    const btn=e.currentTarget;
    let r;
    try { r = await api('/api/paper/start', {mode: PP.mode, strategy_id: choice.strategy_id, snapshot_hash: choice.snapshot_hash, from: PP.from, to: PP.to, delay: PP.delay, step: PP.step, band: PP.band, feed: PP.mode === 'live' ? PP.feed : null, kill_loss: PP.kill_loss || 0, kill_feed: PP.kill_feed || 0}); }
    catch(err) { alert(String(err)); return; }
    finally { PP.starting=false;btn.disabled=false; }
    if (r.error) { alert(r.error); return; }
    PP.selected=r.id; PP.generation++;
    PP.last = {id:r.id,saved_strategy_revision:choice.snapshot_hash,running: true, status: 'running', msg: 'শুরু হচ্ছে…', stats: {n: 0, win: 0, pf: 0, dd: 0}, trades: [], events: [], live_pnl: 0}; PP.run = true; PP.sig = '';
    drawPaperForm(); drawPaperStat(); paperPoll();
  }}}, '▶ পেপার শুরু'));
  f.append(h('div', {class: 'card'}, box));
}

/* সাধারণ লাইন-চার্ট (মিনিট-অক্ষ, মার্কারসহ) */
function drawSeries(cv, ys, ts, marks, zero) {
  const W = cv.clientWidth || 340, H = cv.clientHeight || 160, dpr = Math.min(window.devicePixelRatio || 1, 2);
  cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
  let mn = Math.min(...ys), mx = Math.max(...ys); if (zero) { mn = Math.min(mn, 0); mx = Math.max(mx, 0); } if (mx === mn) { mx += 1; mn -= 1; }
  const L = 6, R = 48, T = 8, B = 16, X = i => L + (W - L - R) * i / Math.max(ys.length - 1, 1), Y = v => T + (H - T - B) * (1 - (v - mn) / (mx - mn));
  g.font = '10px sans-serif'; g.fillStyle = '#7d889b'; g.strokeStyle = '#1c2431';
  for (let k = 0; k <= 3; k++) { const v = mn + (mx - mn) * k / 3, y = Y(v); g.beginPath(); g.moveTo(L, y); g.lineTo(W - R, y); g.stroke(); g.textAlign = 'left'; g.fillText(Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-IN') : v.toFixed(1), W - R + 4, y + 3); }
  if (zero) { g.strokeStyle = '#4d5a70'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke(); g.setLineDash([]); }
  const up = ys[ys.length - 1] >= ys[0]; g.strokeStyle = zero ? (ys[ys.length - 1] >= 0 ? '#26c281' : '#ff5d5d') : (up ? '#26c281' : '#ff5d5d'); g.lineWidth = 1.8; g.beginPath();
  ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
  const hmm = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
  [0, Math.floor(ys.length / 2), ys.length - 1].forEach(i => { g.fillStyle = '#7d889b'; g.textAlign = i === 0 ? 'left' : i === ys.length - 1 ? 'right' : 'center'; g.fillText(hmm(ts[i]), X(i), H - 4); });
  (marks || []).forEach(m => { const mm = parseInt(m.t.slice(0, 2)) * 60 + parseInt(m.t.slice(3, 5)); let bi = 0, bd = 1e9; ts.forEach((t, i) => { const d = Math.abs(t - mm); if (d < bd) { bd = d; bi = i; } });
    g.fillStyle = m.k === 'ENTRY' ? '#26c281' : m.k === 'EXIT' ? '#ff5d5d' : '#f5c542'; g.beginPath(); g.arc(X(bi), Y(ys[bi]), 5, 0, 7); g.fill(); g.fillStyle = '#fff'; g.font = 'bold 8px sans-serif'; g.textAlign = 'center'; g.fillText(m.k[0], X(bi), Y(ys[bi]) + 3); });
}
function drawPaperStat() {
  const root = $('#pp-stat'); if (!root) return;
  const P = PP.last;
  const opens = Array.isArray(P?.open_trades) ? P.open_trades : P?.open ? [P.open] : [];
  const sig = JSON.stringify([P && P.status, P && P.msg, P && P.now, P && P.stats && P.stats.n, P && P.live_pnl, opens, P?.open_trade_coverage, P && P.events && P.events.length, P && P.mtm && P.mtm.length, PP.stopping, P && P.days_done, P && P.feed_recovery]);
  if (sig === PP.sig) return; PP.sig = sig;
  root.innerHTML = '';
  if (!P) return;
  const st = P.stats, run = P.running;
  const col = {running: '#26c281', done: '#8fb7ff', interrupted: '#f5c542', stopped: '#f5c542', error: '#ff5d5d'}[P.status] || '#8b96a8';
  const stopBtn = run ? h('button', {class: 'btn s', on: {click: async e => { PP.stopping = true; e.target.disabled = true; e.target.textContent = '… থামছে'; await api('/api/paper/stop', {id:P.id}); paperPoll(); }}}, PP.stopping ? '… থামছে' : '■ থামান')
    : h('button', {class: 'btn s', on: {click: async () => { await api('/api/paper/reset', {id:P.id}); PP.selected=''; PP.generation++; PP.last = null; PP.sig = ''; PP.run = false; drawPaperStat(); loadPaperList(); paperPoll(); }}}, '✕ সেশন বন্ধ করুন');
  root.append(h('div', {class: 'card', style: 'border-color:' + col}, h('div', {class: 'body'},
    h('div', {style: 'flex:1 1 100%'}, h('b', {style: 'color:' + col}, PP.stopping ? '… থামছে' : ({running: '● চলছে', done: '✔ শেষ', interrupted: '■ ফিডের ধারাবাহিকতা ভেঙেছে', stopped: '■ থামানো', error: '✕ ত্রুটি'}[P.status] || P.status)), h('span', {class: 'pill'}, P.mode === 'live' ? 'লাইভ · ' + (P.feed || 'উৎস অযাচাইকৃত') : 'রিপ্লে'),
      h('span', {class: 'pill'}, (P.day || '') + (P.now ? ' ' + String(Math.floor((P.now % 1440) / 60)).padStart(2, '0') + ':' + String(P.now % 60).padStart(2, '0') : ''))),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, (P.msg || '') + (P.mode === 'replay' && P.n_days ? ' | দিন ' + P.days_done + '/' + P.n_days : '')), stopBtn)));
  if(P.saved_strategy_revision)root.append(h('div',{class:'note'},'Saved revision · '+P.saved_strategy_revision));
  if (P.feed_recovery) {
    const r = P.feed_recovery;
    // Builder stores IST wall-clock minutes relative to the epoch.
    const stamp = minute => new Date(minute * 60000).toISOString().slice(0, 16).replace('T', ' ') + ' IST';
    const result = {matched: 'আগের ট্রেডের হিসাব মিলেছে', revised: 'আগের ট্রেডের হিসাব বদলেছে',
      time_gap: 'ফিডের সময় মেলেনি', source_unverified: 'ফিডের উৎস মেলেনি', unchecked: 'আগের হিসাব যাচাই হয়নি'};
    const info = ['সংরক্ষিত টিক ' + stamp(r.checkpoint_minute), r.had_position ? 'পজিশন খোলা ছিল' : 'খোলা পজিশন ছিল না'];
    if (r.day_pnl != null) info.push('তখন দিনের P&L ' + inr(r.day_pnl));
    if (r.observed_minute != null) info.push('ফিড পরীক্ষা ' + stamp(r.observed_minute));
    root.append(h('h3', {}, 'সর্বশেষ পেপার রিস্টার্ট'), h('b', {}, result[r.result]), h('p', {}, info.join(' · ')));
  }
  root.append(h('div', {class: 'kpis'},
    h('div', {class: 'kpi hero ' + (P.live_pnl >= 0 ? 'up' : 'dn')}, h('small', {}, 'মোট P&L (খোলা ট্রেড সহ)'), h('b', {class: cls(P.live_pnl)}, inr(P.live_pnl))),
    [['বন্ধ ট্রেড', st.n], ['Win%', st.win.toFixed(0) + '%'], ['PF', f2(st.pf)], ['সর্বোচ্চ DD', inr(st.dd)]].map(([k, v]) => h('div', {class: 'kpi'}, h('small', {}, k), h('b', {}, String(v))))));
  if (typeof P.closed_trade_pnl === 'number' && typeof P.open_trade_mtm === 'number')
    root.append(h('div', {class:'note'}, 'Closed trade P&L '+inr(P.closed_trade_pnl)+' · Open trade MTM '+inr(P.open_trade_mtm)+' (includes booked portions of open baskets)'));
  if (P.open_trade_coverage === 'legacy_single' || (!Array.isArray(P.open_trades) && P.open))
    root.append(h('div', {class:'note'}, 'Legacy receipt: only one saved open-trade summary; total/open coverage may be incomplete.'));
  if (P.spot && P.spot.length > 1) {
    root.append(h('h3', {}, '📈 লাইভ স্পট (আজ) ও এন্ট্রি/এক্সিট'));
    const c1 = h('canvas', {style: 'width:100%;height:170px;background:#10151d;border-radius:10px'}); root.append(c1);
    setTimeout(() => drawSeries(c1, P.spot.map(x => x[1]), P.spot.map(x => x[0]), (P.events || []).filter(e => e.day === P.day && (e.k === 'ENTRY' || e.k === 'EXIT' || e.k === 'KILL')).map(e => ({t: e.t, k: e.k})), false), 0);
  }
  if (P.mtm && P.mtm.length > 1) {
    root.append(h('h3', {}, '💹 লাইভ MTM ইকুইটি (বন্ধ + খোলা ট্রেড)'));
    const c2 = h('canvas', {style: 'width:100%;height:150px;background:#10151d;border-radius:10px'}); root.append(c2);
    setTimeout(() => drawSeries(c2, P.mtm.map(x => x[1]), P.mtm.map(x => x[0] % 1440), [], true), 0);
  }
  if (opens.length) {
    root.append(h('h3', {}, '🟢 চলমান ট্রেড ('+opens.length+')'));
    const headings=['Case', 'ট্রেড', 'ইন', 'এন্ট্রি', 'বাকি লট', 'Lots × size', 'Qty', 'Prev vol', 'OI', 'Liquidity', 'SL', 'টার্গেট', 'MTM নেট ₹'];
    const rows=opens.map(o=>[
      Number.isSafeInteger(o.case_index)&&o.case_index>=0?'Case '+(o.case_index+1)+' · '+(o.case||''):(o.case||'Legacy case'),
      o.side, o.in, o.entry, o.rem + '/' + o.lots, liqLots(o), liqNum(o.qty), liqVol(o.liquidity), liqNum(o.liquidity?.oi),
      liqText(o.liquidity), o.slx == null ? '–' : o.slx.toFixed(1), o.tpx == null ? '–' : o.tpx.toFixed(1), inr(o.net)]);
    // Display stored case labels as text, never executable HTML.
    root.append(h('div',{class:'scroll'},h('table',{},h('thead',{},h('tr',{},headings.map(x=>h('th',{},x)))),
      h('tbody',{},rows.map((row,i)=>h('tr',{'data-case-index':opens[i].case_index},row.map((cell,j)=>h('td',
        j===row.length-1?{class:cls(opens[i].net)}:{},String(cell??'–')))))))));
    root.append(h('div', {class: 'note'}, 'MTM = এখনই বেরোলে যা হতো (খরচ সহ)। SL/টার্গেট = এই মুহূর্তের স্তর।'));
  }
  if (P.events && P.events.length) {
    root.append(h('h3', {}, 'ঘটনা-লগ'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {class: 'scroll', style: 'flex:1 1 100%;max-height:230px', html: P.events.slice(-40).reverse().map(e => '<div style="margin:2px 0"><span style="color:var(--mut)">' + e.day.slice(5) + ' ' + e.t + '</span> <b style="color:' + ({ENTRY: '#7fe0a8', EXIT: '#ff9aa4', PARTIAL: '#f5c542'}[e.k] || '#fff') + '">' + e.k + '</b> ' + e.msg + '</div>').join('')}))));
  }
  if (P.trades && P.trades.length) {
    root.append(h('h3', {}, 'বন্ধ হওয়া ট্রেড (' + P.trades.length + ')'));
    root.append(tbl(['তারিখ', 'ট্রেড', 'ইন', 'আউট', 'Lots × size', 'Qty', 'Prev vol', 'OI', 'Liquidity', 'কারণ', 'নেট ₹'], P.trades.slice(-80).reverse().map(t => [t.date.slice(5), t.side, t.in, t.out, liqLots(t), liqNum(t.qty), liqVol(t.liquidity), liqNum(t.liquidity?.oi), liqText(t.liquidity), legTxt(t), pn(t.net)]), '320px'));
    if (P.mode === 'replay' && P.status === 'done' && P.saved_strategy_snapshot) {
      const cmp = h('div', {class: 'note'});
      root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('button', {class: 'btn p', on: {click: async () => {
        const s2 = JSON.parse(JSON.stringify(P.saved_strategy_snapshot)); s2.general.from = P.from; s2.general.to = P.to;
        const r = await runJob({kind: 'run', settings: s2}, 'ব্যাকটেস্ট (তুলনা)'); if (!r) return;
        const a = r.stats.all, same = a.n === st.n && Math.abs(a.net - st.net) < 1;
        cmp.innerHTML = same ? '✅ <b>পেপার ও ব্যাকটেস্ট হুবহু মিলেছে</b> (' + a.n + ' ট্রেড, নেট ' + inr(a.net) + ')।' : '⚠ মেলেনি: ব্যাকটেস্ট ' + a.n + ' ট্রেড / ' + inr(a.net) + ', পেপার ' + st.n + ' ট্রেড / ' + inr(st.net) + ' (সেটিংস বদলেছে কিনা দেখুন)।';
      }}}, '⚖ ব্যাকটেস্টের সাথে মিলিয়ে দেখুন'), cmp)));
    }
  }
}
async function loadPaperList() {
  const root = $('#pp-list'); if (!root) return; root.innerHTML = '';
  if (ppRun()) return;
  try {
    const l = (await api('/api/paper/list')).list; if (!l || !l.length) return;
    root.append(h('h3', {}, 'আগের সেশন'));
    const box = h('div', {class: 'card'}, h('div', {class: 'body'}));
    l.slice(0, 8).forEach(x => box.firstChild.append(h('div', {style: 'flex:1 1 100%;display:flex;align-items:center;gap:8px;justify-content:space-between'},
      h('div', {style: 'font-size:12.5px'}, h('b', {}, (x.mode === 'live' ? '🟢 ' : '🔁 ') + (x.from || '').slice(5) + ' → ' + (x.to || '').slice(5)), h('div', {class: 'note', style: 'margin:0', html: x.n + ' ট্রেড | ' + pn(x.net)})),
      h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/paper/load', {id: x.id}); if (r.error) alert(r.error); else { PP.sig = ''; PP.selected=x.id;PP.generation++;const s = await api(paperStatusPath()); updatePaperSessions(s); drawPaperStat(); window.scrollTo(0, 0); } }}}, 'খুলুন'))));
    root.append(box);
  } catch (e) {}
}


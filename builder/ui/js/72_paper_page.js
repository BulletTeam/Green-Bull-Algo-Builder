/* ---------- Paper Trading ওয়ার্কস্টেশন: ম্যানুয়াল ভার্চুয়াল অ্যাকাউন্ট + স্ট্র্যাটেজি রিপ্লে/লাইভ ---------- */
const PM = {tab: 'term', generation: 0, side: 'BUY', f: {sym: 'RELIANCE', product: 'MIS', otype: 'MARKET', qty: 1, price: '', trigger: '', sl: '', target: ''}, q: null, jr: null, risk: 1};
const PMT = [['term', 'Terminal', 'chart'], ['hist', 'Trade History', 'data'], ['jour', 'Journal', 'paper'], ['perf', 'Analytics', 'analytics'], ['cost', 'Cost & Execution', 'data'], ['strat', 'Strategy Replay / Live', 'flask']];
const pmApi = (p, b) => homeRequest('/api/pm/' + p,b||{},20000);
async function renderPaperPage() {
  const root=$('#t-paper'),generation=++PM.generation,tab=PM.tab;
  const active=()=>PM.generation===generation&&PM.tab===tab&&CUR_TAB==='paper';
  root.replaceChildren();
  if(!UNI_CACHE){try{UNI_CACHE=(await mk('universe')).items.map(x=>x.sym);}catch(_){}}
  if(!active())return;
  const body=h('div',{}),notice=aiPsychStrip(),stage=h('div',{role:'status'});
  root.append(h('div',{class:'simban'},h('span',{html:ic('shield')}),h('b',{},'SIMULATED'),
      h('span',{},'এটি ভার্চুয়াল অ্যাকাউন্ট; এখান থেকে আসল ব্রোকার অর্ডার যায় না।')),
    h('div',{class:'seg'},PMT.map(([k,l,i])=>h('button',{class:tab===k?'on':'','aria-pressed':String(tab===k),
        html:ic(i)+'<span>'+l+'</span>',on:{click:()=>{PM.tab=k;renderPaperPage();}}}))),notice,body);
  if(tab==='strat'){
    const box=h('div',{}),evidence=paperRunEvidenceCard(active);body.append(evidence,box);
    box.addEventListener('change',event=>{if(event.target.matches('#pp-active select'))evidence.clearEvidence();});
    window.PP_ROOT=box;renderPaper();paperPoll();return;
  }
  window.PP_ROOT=null;
  stage.textContent='লোড হচ্ছে…';body.append(stage);
  try{
    const state=await pmApi('status');
    if(!active()||!body.isConnected)return;
    if(!state?.account||!Array.isArray(state.orders)||!Array.isArray(state.positions)||!Array.isArray(state.trades))
      throw new Error('Invalid status payload');
    body.replaceChildren();
    ({term:pmTerm,hist:pmHist,jour:pmJour,perf:pmPerf,cost:pmCost})[tab](body,state);
  }catch(_){
    if(active()&&body.isConnected)body.replaceChildren(emptyState('Paper স্টোর পাওয়া যায়নি','এই ট্যাবটি আবার খুলে চেষ্টা করুন।'));
  }
}
function paperRunMarkers(run,id){
  if(!run||run.id!==id||run.execution_mode!=='paper'||run.live_orders_enabled!==false||
     !['replay','live'].includes(run.mode)||typeof run.inst!=='string'||!run.inst)
    throw new Error('Run evidence unavailable for this Paper session');
  const events=[];let missing=0;
  const clock=s=>typeof s==='string'&&/^([01]\d|2[0-3]):[0-5]\d$/.test(s);
  const numberMinute=s=>Number(s.slice(0,2))*60+Number(s.slice(3));
  const price=p=>Number.isFinite(p)&&p>=0;
  const qty=n=>Number.isSafeInteger(n)&&n>0;
  const validDay=day=>typeof day==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(day)&&
    Number.isFinite(Date.parse(day+'T00:00:00Z'))&&new Date(day+'T00:00:00Z').toISOString().slice(0,10)===day;
  const closed=Array.isArray(run.trades)?run.trades:[];
  const data=closed.slice(-100).concat(run.open?[run.open]:[]);missing+=closed.length-Math.min(closed.length,100);
  for(const [index,t] of data.entries()){
    if(!t||!validDay(t.date)){missing++;continue;}
    const legs=t.basket===true?(Array.isArray(t.legs)?t.legs:[]):[t];
    if(!legs.length||legs.length>24){missing++;continue;}
    for(const [j,l] of legs.entries()){
      if(!l||!clock(l.in)||!price(l.entry)||!qty(l.qty)||!validDay(l.expiry)||l.expiry<t.date){missing++;continue;}
      const label=t.basket===true?[l.act,l.opt,l.strike].join(' '):l.side;
      if(typeof label!=='string'||!/^(BUY|SELL) (CE|PE) \d+(\.\d+)?$/.test(label)){missing++;continue;}
      const entryMin=numberMinute(l.in),utc=Date.parse(t.date+'T00:00:00Z')/60000;
      if(Number.isSafeInteger(l.entry_minute)&&l.entry_minute!==utc+entryMin){missing++;continue;}
      const add=(kind,tm,px,units)=>events.push({day:t.date,t:tm,price:px,qty:units,kind,contract:label,
        expiry:l.expiry,leg:(index+1)+'.'+(j+1)});
      add('Entry',l.in,l.entry,l.qty);
      const exits=Array.isArray(l.exit_details)?l.exit_details:[];
      if(!exits.length){
        // Older single-leg snapshots may contain only the aggregate terminal
        // price. Do not turn it or open-position MTM into a fill receipt.
        if(!t.open||l.exit!==undefined)missing++;
        continue;
      }
      if(exits.length>40){missing++;continue;}
      let units=0,prev=entryMin;
      for(const ev of exits){
        if(!ev||!['exit','mark'].includes(ev.kind)||!clock(ev.time)||!price(ev.price)||!qty(ev.quantity)||
           numberMinute(ev.time)<prev||units+ev.quantity>l.qty||
           (Number.isSafeInteger(ev.minute)&&ev.minute!==utc+numberMinute(ev.time))){missing++;continue;}
        prev=numberMinute(ev.time);
        if(ev.kind==='exit')units+=ev.quantity;
        add(ev.kind==='mark'?'MTM, not a fill':units===l.qty?'Exit':'Partial exit',ev.time,ev.price,ev.quantity);
      }
    }
  }
  return {events:events.slice(-500),missing:missing+Math.max(0,events.length-500)};
}
function paperRunPlot(events,day){
  const visible=events.filter(e=>e.day===day),svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 520 180');svg.setAttribute('role','img');
  svg.setAttribute('aria-label','Recorded Paper premium events for '+day);
  svg.style.cssText='width:100%;display:block;background:#101a17;border-radius:8px';
  const add=(tag,attrs,label)=>{
    const e=document.createElementNS(svg.namespaceURI,tag);
    for(const [key,val] of Object.entries(attrs))e.setAttribute(key,String(val));
    if(label)e.textContent=label;svg.append(e);return e;
  };
  const values=visible.map(e=>e.price),lo=Math.min(...values),hi=Math.max(...values);
  const left=42,right=505,top=18,bottom=146;
  const X=t=>left+Math.max(0,Math.min(375,t-555))*(right-left)/375;
  const Y=v=>bottom-(v-lo)*(bottom-top)/Math.max(hi-lo,.01);
  [555,660,780,930].forEach(t=>{
    add('line',{x1:X(t),x2:X(t),y1:top,y2:bottom,stroke:'#3e5c4d'});
    add('text',{x:X(t),y:166,fill:'#b1c9bd','font-size':11,'text-anchor':'middle'},
      String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0'));
  });
  for(const e of visible){
    const [hh,mm]=e.t.split(':').map(Number);
    if(hh*60+mm<555||hh*60+mm>930)continue;
    const c=add('circle',{cx:X(hh*60+mm),cy:Y(e.price),r:4,
      fill:e.kind==='Entry'?'#21e296':e.kind.startsWith('MTM')?'#bfa8ff':'#ffc76a'});
    const title=document.createElementNS(svg.namespaceURI,'title');
    title.textContent=e.t+' IST · '+e.contract+' · '+e.expiry+' · '+e.kind+' · ₹'+e.price+' × '+e.qty;c.append(title);
  }
  return svg;
}
function paperRunEvidenceCard(active){
  const card=h('section',{class:'card','aria-label':'Paper run evidence'}),out=h('div',{role:'status'});
  let revision=0;
  const button=h('button',{class:'btn',on:{click:async()=>{
    const id=typeof PP==='object'?PP.selected:'',token=++revision;
    if(!/^[A-Za-z0-9_-]{1,64}$/.test(id)){out.textContent='আগে নির্দিষ্ট Paper session বাছুন।';return;}
    const current=()=>active()&&card.isConnected&&token===revision&&PP.selected===id;
    out.textContent='নির্বাচিত Paper run যাচাই হচ্ছে…';
    try{
      const res=await homeRequest('/api/paper/status?id='+encodeURIComponent(id),undefined,10000);
      if(!current())return;
      const run=res.sess,{events,missing}=paperRunMarkers(run,id);
      const validAccount=x=>typeof x==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(x);
      const binding=run.feed_binding||{},route=binding.route||{};
      const account=route.source_role==='backup'?route.backup_account_id:route.data_account_id;
      const mode=run.mode==='live'?'Paper · live market data':'Paper · historical replay';
      out.replaceChildren(h('p',{class:'note'},id+' · '+run.inst+' · '+mode+' · '+String(run.status||'Unknown')+
        ' · Data account '+(validAccount(account)?account:'unverified')+' · This is not broker execution.'));
      if(!events.length){out.append(h('p',{class:'note'},'এই রানটির যাচাই করা ট্রেড-মার্কার পাওয়া যায়নি।'));return;}
      if(missing)out.append(h('p',{class:'note'},'কিছু মার্কার বাদ গেছে: পুরনো বা অসম্পূর্ণ রেকর্ডকে ফিল হিসেবে দেখানো হয় না।'));
      const holder=h('div',{}),days=[...new Set(events.map(e=>e.day))].sort().reverse();
      const draw=day=>{
        if(!current())return;
        const trs=events.filter(e=>e.day===day).sort((a,b)=>a.t.localeCompare(b.t));
        holder.replaceChildren(paperRunPlot(trs,day),h('p',{class:'note'},'রেকর্ড করা সিমুলেটেড প্রিমিয়াম; বাজারের ক্যান্ডেল বা আসল ফিল নয়।'),
          h('div',{class:'scroll'},h('table',{},h('thead',{},h('tr',{},['Leg','Contract','Expiry','IST','Event','Price','Qty'].map(x=>h('th',{},x)))),
          h('tbody',{},trs.map(e=>h('tr',{},[e.leg,e.contract,e.expiry,e.t,e.kind,e.price,e.qty].map(x=>h('td',{},x))))))));
      };
      out.append(h('label',{},'Session date ',h('select',{'aria-label':'Paper session chart date',on:{change:e=>draw(e.target.value)}},
        days.map(day=>h('option',{value:day},day)))),holder);
      draw(days[0]);
    }catch(_){if(current())out.textContent='নির্বাচিত Paper run-এর চার্ট প্রমাণ অনুপলব্ধ।';}
  }}},'Show selected Paper trades on chart');
  card.append(h('h3',{},'Paper run evidence'),button,
    h('p',{class:'note'},'Live fills ও প্রাপক-নির্দিষ্ট, মেয়াদযুক্ত read-only share: authenticated Trading workspace।'),out);
  card.clearEvidence=()=>{revision++;out.replaceChildren();};
  return card;
}
function emptyState(t, s) { return h('div', {class: 'empty'}, h('b', {}, t), h('span', {}, s || '')); }
const pmInr = v => Number.isFinite(v)?(v < 0 ? '−' : '') + '₹' + Math.abs(v).toLocaleString('en-IN', {maximumFractionDigits: 0}):'—';
function pmKpis(a) {
  const k = (l, v, c) => h('div', {class: 'kpi'}, h('small', {}, l), h('b', {class: c || ''}, v));
  return h('div', {class: 'kpirow'}, k('Equity', pmInr(a.equity)), k('Cash', pmInr(a.cash)), k('Margin used', pmInr(a.margin_used)), k('Available', pmInr(a.available)), k('Unrealized', pmInr(a.unrealized), pctCls(a.unrealized)), k('Realized', pmInr(a.realized), pctCls(a.realized)));
}
function pmTerm(body, st) {
  const a = st.account, F_ = PM.f, side = PM.side, tgt = h('div', {class: 'tgt'});
  body.append(pmKpis(a));
  if(st.risk){
    const r=st.risk;
    const changeRisk=async payload=>{try{await pmApi('risk',payload);renderPaperPage();}catch(e){toastMsg(String(e.message||e));}};
    body.append(h('div',{class:'card',style:'padding:12px'},h('b',{},'Manual Paper Risk Controls'),
      h('div',{class:'note'},'Local day '+r.day+' · Closed-trade net '+pmInr(r.realized_today)+' · Limit '+(r.daily_loss_limit==null?'Not configured':pmInr(r.daily_loss_limit))),
      r.block_new_orders?h('div',{class:'warnb'},'New tickets blocked: '+r.reason+' · Existing positions can still be closed.'):null,
      h('div',{class:'frow'},
        h('button',{class:'btn s',on:{click:()=>{const v=prompt('Daily realized loss limit ₹ (blank disables)',r.daily_loss_limit??'');if(v===null)return;const limit=v.trim()===''?null:Number(v);if(limit!==null&&(!Number.isFinite(limit)||limit<=0||limit>1e12)){toastMsg('Enter a valid positive loss limit');return;}changeRisk({daily_loss_limit:limit});}}},'Daily loss limit'),
        h('button',{class:'btn danger',on:{click:()=>{if(confirm(r.paused?'Resume manual paper tickets?':'Pause manual paper tickets and cancel pending orders?'))changeRisk({paused:!r.paused});}}},r.paused?'Resume paper':'Emergency paper pause')),
      h('div',{class:'note'},'Manual stored-daily simulation only; not a broker kill switch or mark-to-market risk limit.')));
  }
  body.append(h('div',{class:'note'},'Stored daily simulation · Not live · Open entry fees '+pmInr(a.open_entry_fees)));
  if(st.accounting?.complete===false)body.append(h('div',{class:'warnb'},st.accounting.legacy_fee_basis?'Legacy fee basis unknown · net realized P&L withheld':'Cash reconciliation failed · net realized P&L withheld'));
  if(st.valuation_complete===false)body.append(h('div',{class:'warnb'},'Stored price unavailable: '+(st.missing_prices||[]).join(', ')+' · Total valuation withheld'));
  if (st.src && st.src.pref === 'demo' || (PM.q && PM.q.demo)) body.append(h('div', {class: 'warnb'}, h('span', {class: 'demo'}, 'DEMO ডেটা'), ' বাজার-ডেটা আসল নয়, তাই অর্ডার ডিফল্টে বন্ধ। ',
    h('label', {class: 'tg'}, h('input', {type: 'checkbox', checked: a.allow_demo, on: {change: async e => { await pmApi('settings', {allow_demo: e.target.checked}); renderPaperPage(); }}}), h('i', {}), ' প্র্যাকটিস মোড (ডেমো দামে ফিল, ট্রেডে demo চিহ্ন)')));
  const inp = (k, l, ph) => h('label', {class: 'f'}, l, h('input', {value: F_[k], placeholder: ph || '', inputmode: 'decimal', on: {input: e => { F_[k] = e.target.value; est(); }}}));
  const sel = (k, l, opts) => h('label', {class: 'f'}, l, h('select', {on: {change: e => { F_[k] = e.target.value; renderPaperPage(); }}}, opts.map(o => h('option', {value: o, selected: o === F_[k]}, o))));
  let quoteError='Checking stored quote…',quoteGeneration=0,submitting=false;
  // Keep the same request ID when retrying the same ticket after an ambiguous timeout.
  let pendingRequest=null;
  PM.q=null;
  const validQuote=()=>PM.q&&Number.isFinite(PM.q.ltp)&&PM.q.ltp>0&&(!PM.q.demo||a.allow_demo);
  const est = () => {
    const px=+F_.price||(PM.q?PM.q.ltp:0),q=+F_.qty||0,m=F_.product==='MIS'?.2:1;
    submit.disabled=submitting||!validQuote()||!!st.risk?.block_new_orders;
    tgt.textContent=validQuote()?'Stored close '+fmtP(PM.q.ltp)+' · '+(PM.q.day||'date unavailable')+' · Not live · Margin '+pmInr(px*q*m)+(F_.sl?' · SL risk '+pmInr(Math.abs(PM.q.ltp-+F_.sl)*q):''):quoteError;
  };
  const submit=h('button',{class:'btn p full '+side.toLowerCase(),disabled:true,on:{click:async()=>{
    if(!validQuote()||submitting||st.risk?.block_new_orders)return;
    submitting=true;est();
    try{
      const payload=Object.assign({side},F_);
      const fingerprint=JSON.stringify(payload);
      if(!pendingRequest||pendingRequest.fingerprint!==fingerprint)pendingRequest={fingerprint,id:crypto.randomUUID()};
      const r=await pmApi('order',Object.assign(payload,{request_id:pendingRequest.id}));
      pendingRequest=null;
      if(!r.ok||!r.order||!['OPEN','FILLED'].includes(r.order.status))throw new Error('Order not accepted');
      toastMsg(side+' · '+r.order.status+' (simulated)');renderPaperPage();
    }catch(e){toastMsg(String(e.message||e));}
    finally{submitting=false;est();}
  }}},side+' · সিমুলেটেড');
  const ticket = h('div', {class: 'card tick2'}, h('div', {class: 'bs'}, ['BUY', 'SELL'].map(s => h('button', {class: (side === s ? 'on ' : '') + s.toLowerCase(), on: {click: () => { PM.side = s; renderPaperPage(); }}}, s))),
    h('label', {class: 'f'}, 'Symbol', h('select', {on: {change: e => { F_.sym = e.target.value; loadQ(); }}}, UNI_LIST().map(s => h('option', {value: s, selected: s === F_.sym}, s)))),
    h('div', {class: 'two'}, sel('product', 'Product', ['MIS', 'CNC']), sel('otype', 'Order type', ['MARKET', 'LIMIT', 'SL', 'SL-M'])),
    h('div', {class: 'two'}, inp('qty', 'পরিমাণ', '1'), F_.otype === 'LIMIT' || F_.otype === 'SL' ? inp('price', 'লিমিট দাম') : h('div', {})),
    F_.otype === 'SL' || F_.otype === 'SL-M' ? inp('trigger', 'ট্রিগার দাম') : null,
    h('div', {class: 'two'}, inp('sl', 'Stop-loss', 'ঐচ্ছিক'), inp('target', 'Target', 'ঐচ্ছিক')),
    h('div', {class: 'two'}, h('label', {class: 'f'}, 'ঝুঁকি % (সাইজিং)', h('input', {value: PM.risk, inputmode: 'decimal', on: {input: e => PM.risk = e.target.value}})),
      h('button', {class: 'btn ghost', on: {click: () => { const px = PM.q ? PM.q.ltp : 0, sl = +F_.sl; if (!px || !sl || px === sl) { toastMsg('আগে SL দিন'); return; } F_.qty = Math.max(1, Math.floor(a.capital * (+PM.risk || 1) / 100 / Math.abs(px - sl))); renderPaperPage(); }}}, 'পজিশন সাইজ হিসাব')),
    tgt,submit);
  async function loadQ() {
    const generation=++quoteGeneration,sym=F_.sym;
    PM.q=null;quoteError='Checking stored quote…';est();
    try{
      const r=await pmApi('quote',{sym});
      if(!Number.isFinite(r.ltp)||r.ltp<=0)throw new Error('Invalid stored price');
      if(generation!==quoteGeneration||!ticket.isConnected)return;
      PM.q=r;quoteError='Demo practice mode required';
    }catch(e){if(generation!==quoteGeneration||!ticket.isConnected)return;quoteError='Quote unavailable: '+e.message;}
    est();
  }
  const pos = st.positions.length ? h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Symbol', 'Qty', 'Avg', 'LTP', 'P&L', 'SL / Tgt', ''].map(x => h('th', {}, x)))), h('tbody', {}, st.positions.map(p => h('tr', {}, h('td', {}, h('b', {}, p.sym), h('small', {}, p.product + (p.demo ? ' · DEMO' : ''))), h('td', {}, p.qty), h('td', {}, fmtP(p.avg)), h('td', {}, fmtP(p.ltp)), h('td', {class: pctCls(p.upnl)}, pmInr(p.upnl)),
    h('td', {}, h('input', {class: 'mini', value: p.sl || '', placeholder: 'SL', on: {change: e => { p.sl = e.target.value; pmApi('setrisk', {sym: p.sym, product: p.product, sl: p.sl, target: p.target}); }}}), h('input', {class: 'mini', value: p.target || '', placeholder: 'Tgt', on: {change: e => { p.target = e.target.value; pmApi('setrisk', {sym: p.sym, product: p.product, sl: p.sl, target: p.target}); }}})),
    h('td', {}, h('button', {class: 'btn ghost danger sm', on: {click: async () => { try { await pmApi('close', {sym: p.sym, product: p.product}); renderPaperPage(); } catch (e) { toastMsg(String(e.message || e)); } }}}, 'Close')))))))
    : emptyState('কোনো ওপেন পজিশন নেই', 'বাঁ দিকের টিকেট থেকে সিমুলেটেড অর্ডার দিন।');
  const od = st.orders.length ? h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Time', 'Order', 'Qty', 'Price', 'Status', ''].map(x => h('th', {}, x)))), h('tbody', {}, st.orders.slice(0, 20).map(o => h('tr', {}, h('td', {}, (o.ts || '').slice(5, 16)), h('td', {}, h('span', {class: 'sig ' + o.side.toLowerCase()}, o.side), ' ' + o.sym, h('small', {}, o.otype + ' · ' + o.product)), h('td', {}, o.qty), h('td', {}, fmtP(o.fill_price || o.price || o.trigger_p)), h('td', {}, h('span', {class: 'st-' + o.status.toLowerCase()}, o.status)),
    h('td', {}, o.status === 'OPEN' ? h('button', {class: 'btn ghost sm', on: {click: async () => { try { await pmApi('cancel', {id: o.id}); toastMsg('Order cancelled (simulated)'); } catch(e) { toastMsg(String(e.message||e)); } renderPaperPage(); }}}, 'Cancel') : '')))))) : emptyState('অর্ডার বুক ফাঁকা', '');
  body.append(h('div', {class: 'pmgrid'}, ticket, h('div', {}, h('div', {class: 'h2'}, 'Open positions'), pos, h('div', {class: 'h2'}, 'Order book'), od)),
    h('div', {class: 'h2'}, 'অ্যাকাউন্ট'), h('div', {class: 'frow'}, h('button', {class: 'btn ghost danger', on: {click: async () => { const c = prompt('ভার্চুয়াল মূলধন ₹ (রিসেটে সব পজিশন/ট্রেড মুছবে):', a.capital); if (c && +c > 0) { await pmApi('reset', {capital: +c}); renderPaperPage(); } }}}, 'Reset virtual account')));
  loadQ();
}
function pmHist(body, st) {
  if (!st.trades.length) return body.append(emptyState('এখনও কোনো ক্লোজড ট্রেড নেই', 'পজিশন ক্লোজ হলে এখানে আসবে।'));
  body.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Exit', 'Symbol', 'Side', 'Qty', 'Entry', 'Exit', 'Net P&L', 'কারণ'].map(x => h('th', {}, x)))), h('tbody', {}, st.trades.map(t => h('tr', {}, h('td', {}, (t.exit_ts || '').slice(5, 16)), h('td', {}, h('b', {}, t.sym), t.demo ? h('small', {}, 'DEMO') : ''), h('td', {}, t.side), h('td', {}, t.qty), h('td', {}, fmtP(t.entry)), h('td', {}, fmtP(t.exit_p)), h('td', {class: pctCls(t.pnl)}, pmInr(t.pnl)), h('td', {}, t.reason)))))));
}
function pmJour(body, st) {
  if (!st.trades.length) return body.append(emptyState('জার্নালে লেখার মতো ট্রেড নেই', 'ট্রেড ক্লোজ হলে নোট, ট্যাগ ও রেটিং দিতে পারবেন।'));
  st.trades.slice(0, 30).forEach(t => { let note = t.note || '', tags = t.tags || '', rating = t.rating || 0;
    body.append(h('div', {class: 'card jr'}, h('div', {class: 'jh'}, h('b', {}, t.sym + ' ' + t.side), h('span', {class: pctCls(t.pnl)}, pmInr(t.pnl)), h('small', {}, (t.exit_ts || '').slice(0, 16))),
      h('textarea', {rows: 2, placeholder: 'কেন ঢুকলাম / কী শিখলাম…', on: {input: e => note = e.target.value}}, note), h('div', {class: 'frow'}, h('input', {value: tags, placeholder: 'ট্যাগ (কমা দিয়ে)', on: {input: e => tags = e.target.value}}),
        h('select', {on: {change: e => rating = +e.target.value}}, [0, 1, 2, 3, 4, 5].map(n => h('option', {value: n, selected: n === rating}, n ? '★'.repeat(n) : 'রেটিং'))), h('button', {class: 'btn sm', on: {click: async () => { await pmApi('journal', {id: t.id, note, tags, rating}); toastMsg('সেভ হয়েছে'); }}}, 'সেভ')))); });
}
function pmPerf(body, st) {
  const p = st.perf; if(p.unavailable)return body.append(emptyState('Net performance unavailable','Legacy fee basis or cash reconciliation incomplete')); if (!p.n) return body.append(emptyState('অ্যানালিটিক্সের জন্য ট্রেড দরকার', ''));
  const k = (l, v, c) => h('div', {class: 'kpi'}, h('small', {}, l), h('b', {class: c || ''}, v));
  const cv = h('canvas', {class: 'spark', style: 'height:140px'}); setTimeout(() => spark(cv, p.curve, '#2cf27c'), 30);
  const dn = st.exposure.length ? donut(st.exposure.map(x => ({v: x.value})), 150) : null;
  body.append(h('div', {class: 'kpirow'}, k('ট্রেড', p.n), k('Win %', p.win.toFixed(1) + '%'), k('Net', pmInr(p.net), pctCls(p.net)), k('PF', p.pf == null ? '—' : p.pf.toFixed(2)), k('Max DD', pmInr(p.maxdd), 'dn'), k('Best / Worst', pmInr(p.best) + ' / ' + pmInr(p.worst))),
    h('div', {class: 'pmgrid'}, h('div', {class: 'card', style: 'padding:10px'}, h('b', {}, 'Realized P&L কার্ভ'), cv),
      h('div', {class: 'card', style: 'padding:12px;display:flex;gap:12px;align-items:center'}, dn ? [dn.cv, h('div', {}, st.exposure.map((x, i) => h('div', {class: 'rowl'}, h('span', {style: 'color:' + dn.cols[i % 8]}, '● ' + x.name), h('span', {}, x.pct.toFixed(0) + '%'))))] : emptyState('Exposure নেই'))));
}

// Cost & Execution (GB-04-11): user-supplied charge schedule + slippage on observed-reference market orders.
async function pmCost(body) {
  let q, c;
  try { [q, c] = await Promise.all([pmApi('execq'), pmApi('costsched')]); } catch (e) { return body.append(emptyState('Cost data unavailable', String(e.message || e))); }
  const sc = c.schedule || {rules: {}}, R = sc.rules || {}, v = (k, f) => (R[k] && R[k][f] != null) ? R[k][f] : '';
  const F = {source: sc.source || '', eff: sc.effective_from || '', gst: sc.gst_pct == null ? '' : sc.gst_pct};
  const inp = (key, label, ph) => h('label', {class: 'f'}, label, h('input', {value: F[key] == null ? '' : F[key], placeholder: ph || '', inputmode: 'decimal', on: {input: e => { F[key] = e.target.value; }}}));
  [['brokerage', 'flat'], ['brokerage', 'pct'], ['brokerage', 'cap'], ['stt', 'pct'], ['exchange', 'pct'], ['sebi', 'pct'], ['stamp', 'pct']].forEach(([k, f]) => { F[k + '_' + f] = v(k, f); });
  const num = (k, f, label) => inp(k + '_' + f, label);
  const save = async () => {
    const rules = {};
    const add = (k, o, sides, gst) => { const r = {}; if (o.pct !== '' && o.pct != null) r.pct = o.pct; if (o.flat !== '' && o.flat != null) r.flat = o.flat; if (o.cap !== '' && o.cap != null) r.cap = o.cap; if (!Object.keys(r).length) return; if (sides) r.sides = sides; if (gst) r.gst = true; rules[k] = r; };
    add('brokerage', {pct: F.brokerage_pct, flat: F.brokerage_flat, cap: F.brokerage_cap}, null, F.gst !== '');
    add('stt', {pct: F.stt_pct}, ['SELL'], false);
    add('exchange', {pct: F.exchange_pct}, null, F.gst !== '');
    add('sebi', {pct: F.sebi_pct}, null, F.gst !== '');
    add('stamp', {pct: F.stamp_pct}, ['BUY'], false);
    try {
      if (!Object.keys(rules).length) { await pmApi('costsched', {schedule: {}}); toastMsg('Schedule cleared'); }
      else {
        if (!F.source.trim() || !F.eff.trim()) { toastMsg('Source and effective date are required'); return; }
        const sch = {source: F.source.trim(), effective_from: F.eff.trim(), rules}; if (F.gst !== '') sch.gst_pct = F.gst;
        await pmApi('costsched', {schedule: sch}); toastMsg('Schedule saved');
      }
      renderPaperPage();
    } catch (e) { toastMsg(String(e.message || e)); }
  };
  const bps = x => x == null ? '—' : x.toFixed(2) + ' bps';
  body.append(h('div', {class: 'kpirow'},
    h('div', {class: 'kpi'}, h('small', {}, 'Orders measured'), h('b', {}, q.orders)),
    h('div', {class: 'kpi'}, h('small', {}, 'Avg slippage (qty-wtd)'), h('b', {}, bps(q.qty_weighted_slippage_bps))),
    h('div', {class: 'kpi'}, h('small', {}, 'Slippage amount'), h('b', {}, pmInr(q.total_slippage_amount))),
    h('div', {class: 'kpi'}, h('small', {}, 'Explicit costs'), h('b', {}, pmInr(q.total_explicit_cost)))));
  body.append(h('div', {class: 'note'}, q.schedule ? 'Charges follow your schedule below.' : 'No schedule set: charges use the flat brokerage and percentage from Settings. Components not in a schedule are shown as unknown, never as zero.'));
  body.append(h('div', {class: 'card', style: 'padding:12px'}, h('b', {}, 'Charge schedule (percent of turnover unless flat)'),
    h('div', {class: 'grid2'}, inp('source', 'Source (document / circular)'), inp('eff', 'Effective from (YYYY-MM-DD)'), num('brokerage', 'flat', 'Brokerage flat per fill'), num('brokerage', 'pct', 'Brokerage %'), num('brokerage', 'cap', 'Brokerage cap per fill'), num('stt', 'pct', 'STT % (sell side)'), num('exchange', 'pct', 'Exchange transaction %'), num('sebi', 'pct', 'SEBI %'), num('stamp', 'pct', 'Stamp duty % (buy side)'), inp('gst', 'GST % on brokerage, exchange and SEBI')),
    h('div', {style: 'margin-top:8px'}, h('button', {class: 'btn p', on: {click: save}}, 'Save schedule'))));
  if (!q.rows.length) return body.append(emptyState('No measured orders yet', 'Market orders with a stored-quote reference appear here. ' + q.scope));
  body.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Time', 'Symbol', 'Side', 'Qty', 'Reference', 'Fill', 'Slippage', 'Cost'].map(x => h('th', {}, x)))),
    h('tbody', {}, q.rows.map(r => h('tr', {}, h('td', {}, String(r.ts).slice(0, 16).replace('T', ' ')), h('td', {}, r.sym), h('td', {}, r.side), h('td', {}, r.qty), h('td', {}, fmtP(r.ref_price)), h('td', {}, fmtP(r.fill_price)), h('td', {}, bps(r.slippage_bps)), h('td', {}, pmInr(r.explicit_cost))))))));
  body.append(h('div', {class: 'note'}, q.scope));
}

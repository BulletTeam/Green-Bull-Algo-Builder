/* ---------- উন্নত অ্যানালিটিক্স ও চার্ট ---------- */
function heatCell(v, mx) {
  const a = Math.min(1, Math.abs(v) / (mx || 1)) * 0.75;
  return '<td style="background:' + (v >= 0 ? 'rgba(38,194,129,' : 'rgba(255,93,93,') + a.toFixed(2) + ');text-align:center;font-size:10.5px;padding:3px 2px">' + (v === 0 ? '' : (Math.abs(v) >= 1000 ? (v / 1000).toFixed(1) + 'k' : Math.round(v))) + '</td>';
}
let SCAT_REDRAW = null;
function backtestScenarioInput(name,slippage,brokerage,charges,extra,baselineDelay) {
  const title=name.trim();
  if(!title || title.length>60 || title.toLowerCase()==='baseline') throw new Error('পরিস্থিতির আলাদা নাম দিন।');
  if([slippage,brokerage,charges].some(x=>!Number.isFinite(x)||x<0||x>10)) throw new Error('গুণক ০ থেকে ১০-এর মধ্যে দিন।');
  if(!Number.isInteger(extra)||extra<0||!Number.isInteger(baselineDelay)||extra+baselineDelay>5)
    throw new Error('মোট এন্ট্রি দেরি সর্বোচ্চ ৫টি সোর্স বার।');
  return {name:title,slippage_multiplier:slippage,brokerage_multiplier:brokerage,
    charges_multiplier:charges,extra_delay_bars:extra};
}

function backtestClosedPnlCard(evidence) {
  if(!evidence) return null;
  const cash=x=>Number.isFinite(x)?inr(x):'–';
  const {basket,single,distribution:d,leg_gross:legs}=evidence;
  const row=(heading,...cells)=>h('tr',{},h('th',{scope:'row'},heading),cells.map(c=>h('td',{},c)));
  const box=h('section',{'data-result-panel':'st','aria-label':'Historical modeled P&L'},
    h('h3',{},'বন্ধ হওয়া ট্রেড: P&L ও খরচ'),
    h('div',{class:'scroll'},h('table',{},
      h('thead',{},h('tr',{},['ধরন','ট্রেড','গ্রস','মডেল খরচ','নেট'].map(x=>h('th',{},x)))),
      h('tbody',{},[row('বাস্কেট',basket.count,cash(basket.gross),cash(basket.costs),cash(basket.net)),
        row('এক লেগ',single.count,cash(single.gross),cash(single.costs),cash(single.net))]))),
    h('p',{class:'note'},'প্রতি ট্রেড নেট P&L · P10 '+cash(d.p10)+' · Median '+cash(d.median)+' · P90 '+cash(d.p90)+
      '। খোলা ট্রেড বাদ: '+evidence.open_excluded+'। খরচ মডেলভিত্তিক, ব্রোকারের চার্জ নয়।'));
  if(legs.status!=='not_applicable'){
    box.append(h('p',{class:'note'},'লেগ গ্রস মিলেছে '+legs.observed_baskets+' বাস্কেটে। প্রমাণ নেই '+legs.missing_baskets+
      'টিতে, গ্রস মেলেনি '+legs.unreconciled_baskets+'টিতে। লেগ-ভিত্তিক ফি ভাগ ধরে নেওয়া হয়নি।'));
    if(legs.groups.length)box.append(h('div',{class:'scroll'},h('table',{},
      h('thead',{},h('tr',{},['লেগ','সংখ্যা','গ্রস'].map(x=>h('th',{},x)))),
      h('tbody',{},legs.groups.map(l=>row([l.action,l.option,l.role].join(' · '),l.count,cash(l.gross)))))));
  }
  return box;
}

function backtestCostScenarioCard(result) {
  const box=h('section',{'data-result-panel':'rk',class:'card','aria-label':'Cost scenario comparison'},
    h('h3',{},'খরচের পরিস্থিতি তুলনা'));
  const settings=result?.report?.settings;
  if(!settings) {
    box.append(h('p',{class:'note'},'রান সেটিং পাওয়া যায়নি। আবার ব্যাকটেস্ট চালিয়ে তুলনা করুন।'));
    return box;
  }
  const name=h('input',{required:true,value:'Higher costs',maxlength:60}),
    slip=h('input',{type:'number',required:true,min:0,max:10,step:.1,value:2}),
    brokerage=h('input',{type:'number',required:true,min:0,max:10,step:.1,value:1}),
    charges=h('input',{type:'number',required:true,min:0,max:10,step:.1,value:1}),
    delay=h('input',{type:'number',required:true,min:0,max:5-settings.general.delay,step:1,value:0});
  const response=h('div',{'aria-live':'polite'}),button=h('button',{type:'submit',class:'btn p'},'পরিস্থিতি চালিয়ে তুলনা');
  const field=(label,entry)=>h('label',{},h('span',{},label),entry);
  const form=h('form',{class:'body'},
    field('নাম',name),field('স্লিপেজ ×',slip),field('ব্রোকারেজ ×',brokerage),
    field('অন্যান্য চার্জ ×',charges),field('অতিরিক্ত সোর্স বার',delay),button);
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(LAST!==result){response.textContent='এই রিপোর্ট আর নির্বাচিত নেই।';return;}
    let scenario;
    try{scenario=backtestScenarioInput(name.value,slip.valueAsNumber,brokerage.valueAsNumber,charges.valueAsNumber,
        delay.valueAsNumber,settings.general.delay);}
    catch(err){response.textContent=err.message;return;}
    button.disabled=true;response.textContent='তুলনা চলছে…';
    try {
      const r=await runJob({kind:'stress',settings,opts:{scenarios:[scenario]}},'খরচ তুলনা');
      if(LAST!==result)return;
      if(r?.basis!=='same_archive_shared_backtest_model'||!Array.isArray(r.rows)) {
        response.textContent='তুলনার ফল পাওয়া যায়নি।';return;
      }
      const cell=x=>h('td',{},x);
      response.replaceChildren(h('div',{class:'scroll'},h('table',{},
        h('thead',{},h('tr',{},['পরিস্থিতি','ট্রেড','গ্রস','খরচ','নেট','নেট বদল','Max DD','দেরি'].map(x=>h('th',{},x)))),
        h('tbody',{},r.rows.map(x=>h('tr',{},
          h('th',{scope:'row'},x.k),[x.n,inr(x.gross),inr(x.costs),inr(x.net),inr(x.delta_net),
            inr(x.dd),x.assumptions.delay].map(cell)))))));
    } finally {button.disabled=false;}
  });
  box.append(h('p',{class:'note'},'রিপোর্টের সেটিং ও বর্তমানে লোড করা আর্কাইভে বেসলাইন এবং নির্বাচিত পরিস্থিতি আলাদা করে চলে। এটি অপ্টিমাইজার বা লাইভ ফিলের প্রমাণ নয়।'),form,response);
  return box;
}

function drawAdv(root, V) {
  const closed=backtestClosedPnlCard(LAST?.an?.pnl_evidence);if(closed)root.append(closed);
  root.append(h('h3', {}, '📐 রিস্ক-অ্যাডজাস্টেড মেট্রিক্স'));
  const coverage=V.sample_scope;
  if(coverage)root.append(h('div',{class:'note'},'Eligible dataset days: '+coverage.eligible_days+' · traded days: '+coverage.traded_days+' · no model trade: '+coverage.zero_trade_days+' · 252-session annualization assumption, not independently verified exchange coverage.'));
  root.append(tbl(['মেট্রিক', 'মান', 'মানে'], [
    ['Sharpe (দৈনিক P&L, ×√252)', f2(V.sharpe), '১+ ভালো, ২+ খুব ভালো'],
    ['Sortino', f2(V.sortino), 'শুধু লসের ওঠানামা ধরে'],
    ['Calmar (বার্ষিক নেট ÷ Max DD)', f2(V.calmar), '১+ গ্রহণযোগ্য'],
    ['SQN', f2(V.sqn), '২+ ভালো, ৩+ খুব ভালো (১০০+ ট্রেডে অর্থপূর্ণ)'],
    ['E-ratio (গড় MFE ÷ গড় MAE)', (V.excursion_evidence||legacySingleExcursions(LAST?.trades))?f2(V.eratio):'Unavailable', 'Comparable modeled excursion basis only; not proven entry edge'],
    ['বার্ষিক নেট (আনুমানিক)', pn(V.ann_net) + ' (' + V.ann_pct.toFixed(0) + '% মূলধনের)', V.days + ' ট্রেডিং-দিনের ভিত্তিতে'],
    ['সবচেয়ে লম্বা আন্ডারওয়াটার', V.uw_max + ' দিন', 'এখন: ' + V.uw_now + ' দিন'],
    ['গড় নথিভুক্ত মডেল বিনিয়োগ', V.avg_deployed==null?'Unavailable':inr(V.avg_deployed), 'ROI: '+(V.roi_deployed==null?'Unavailable':V.roi_deployed.toFixed(1)+'%')+(V.deployment_coverage?' · '+V.deployment_coverage.observed+'/'+V.deployment_coverage.total+' trades with deployment evidence':'')],
    ['লাভজনক দিন (ট্রেড হওয়া দিনের)', V.daily_win.toFixed(0) + '%', '']]));
  const R = V.regime || {}, keys = Object.keys(R);
  if (keys.length) {
    root.append(h('h3', {}, '🌦 মার্কেট রেজিম অনুযায়ী (সিগন্যালের সময়ের মান)'));
    keys.forEach(k => root.append(tbl(['রেজিম', 'ট্রেড', 'Win%', 'নেট ₹', 'PF', 'গড়/ট্রেড'], R[k].map(r => [r.k, r.n, r.win.toFixed(0) + '%', pn(r.net), statsRatio(r,'pf'), pn(r.exp)]))));
    root.append(h('div', {class: 'note'}, 'Entry-time observed regimes are descriptive; ATR uses preceding observations only. Changing rules after inspecting these results requires independent validation.'));
  }
  if (V.sync) {
    root.append(h('h3', {}, '📈 ইকুইটি + আন্ডারওয়াটার DD + স্পট বেঞ্চমার্ক'));
    const c3 = h('canvas', {style: 'width:100%;height:260px;background:#10151d;border-radius:10px'}); root.append(c3);
    root.append(h('div', {class: 'note'}, 'সবুজ = model daily net P&L; ধূসর = spot benchmark from first exact available date; লাল = drawdown. Missing benchmark dates remain gaps.'));
    if(V.sync.benchmark_observed!==undefined)root.append(h('div',{class:'note'},'Exact benchmark dates: '+V.sync.benchmark_observed+' / '+V.days+' · base: '+(V.sync.benchmark_base_date||'Unavailable')));
    setTimeout(() => {
      const W = c3.clientWidth || 340, H = 260, dpr = Math.min(window.devicePixelRatio || 1, 2); c3.width = W * dpr; c3.height = H * dpr; const g = c3.getContext('2d'); g.scale(dpr, dpr);
      const Y1 = V.sync, n = Y1.eq.length, L = 8, R = 8, top = 8, split = H * 0.68, bot = H - 14;
      const a1 = Y1.eq.concat(Y1.spot,[0]).filter(Number.isFinite), mx = Math.max(...a1), mn = Math.min(...a1), dm = Math.min(...Y1.dd, -1);
      const X = i => L + (W - L - R) * i / Math.max(n - 1, 1), Ya = v => top + (split - top - 6) * (1 - (v - mn) / Math.max(mx - mn, 1)), Yb = v => split + 8 + (bot - split - 8) * (v / dm);
      g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(L, Ya(0)); g.lineTo(W - R, Ya(0)); g.stroke();
      const ln = (arr,col,f,w)=>{g.strokeStyle=col;g.lineWidth=w;g.beginPath();let started=false;arr.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}if(started)g.lineTo(X(i),f(v));else{g.moveTo(X(i),f(v));started=true;}});g.stroke();};
      ln(Y1.spot, '#8b96a8', Ya, 1.2); ln(Y1.eq, '#26c281', Ya, 2);
      g.fillStyle = 'rgba(255,93,93,.35)'; g.beginPath(); g.moveTo(X(0), Yb(0)); Y1.dd.forEach((v, i) => g.lineTo(X(i), Yb(v))); g.lineTo(X(n - 1), Yb(0)); g.closePath(); g.fill();
      g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'left'; g.fillText(Y1.dates[0], L, H - 2); g.textAlign = 'right'; g.fillText(Y1.dates[n - 1], W - R, H - 2);
      g.textAlign = 'left'; g.fillText(Math.round(mx).toLocaleString('en-IN'), L + 2, top + 8); g.fillText(Math.round(dm).toLocaleString('en-IN'), L + 2, bot - 2);
    }, 0);
  }
  if (V.top_dd && V.top_dd.length) {
    root.append(h('h3', {}, '🕳 টপ-৫ ড্রডাউন পিরিয়ড ও স্থবিরতা'));
    root.append(tbl(['শুরু', 'তলা', 'পুনরুদ্ধার', 'DD ₹', 'দিন'], V.top_dd.map(d => [d.from, d.trough, d.to || 'এখনও হয়নি', pn(d.dd), d.days])));
    root.append(h('div', {class: 'note'}, 'ইকুইটি নতুন শিখর না ছুঁয়ে সর্বোচ্চ ' + V.stagnation_days + ' ক্যালেন্ডার দিন কেটেছে — এই ধৈর্য আপনার আছে কি না আগে ভেবে নিন।'));
  }
  if (V.eratio_decay && V.eratio_decay.length) {
    root.append(h('h3', {}, '⏱ টাইম-ডিকে E-Ratio (এন্ট্রির পর গড় MFE ÷ MAE)'));
    root.append(tbl(['এন্ট্রির পর','Complete horizon / trades','গড় MFE %','গড় MAE %','E-ratio'],V.eratio_decay.map(e=>[e.min+' মিনিট',e.n+' / '+(e.total??'–'),e.mfe.toFixed(1),e.mae.toFixed(1),e.ratio==null?'Unavailable':f2(e.ratio)])));
    root.append(h('div', {class: 'note'}, 'Counterfactual post-entry excursion, not actual trade P&L. Only complete observed horizons are included. Selecting a time-stop here does not establish an out-of-sample edge.'));
  }
  /* MAE/MFE scatter: independent denominators, no aggregate overlay. */
  root.append(h('h3', {}, '🎯 MAE বনাম MFE (প্রতি ট্রেড)'));
  const ev=V.excursion_evidence;
  const groups=Array.isArray(ev?.groups)?ev.groups:(legacySingleExcursions(LAST?.trades)&&Array.isArray(V.scatter)?[
    {basis:'single_entry_premium_pct',scatter:V.scatter,eratio:V.eratio,observed:V.scatter.length,legacy:true}]:[]);
  const draws=[];
  if(ev)root.append(h('div',{class:'note'},'Observed '+ev.observed+' / '+ev.total+' trades · unknown '+ev.unknown+'.'));
  if(!groups.length)root.append(h('div',{class:'note'},'Comparable excursion evidence unavailable.'));
  for(const group of groups){
    root.append(h('h4',{},excursionBasisLabel(group.basis)+' · E-ratio '+f2(group.eratio)+' · '+group.observed+' observations'));
    const cv=h('canvas',{style:'width:100%;height:230px;background:#10151d;border-radius:10px',role:'img','aria-label':excursionBasisLabel(group.basis)+' MAE/MFE scatter'});
    root.append(cv,h('div',{class:'note'},'Horizontal MAE %, vertical MFE %. Green = win, red = loss, gray = flat'+(group.legacy?' (legacy loss/flat distinction unavailable)':'')+'. Display up to 1500 observations per group; historical model only.'));
    const draw=()=>{
      if(!cv.isConnected||!cv.clientWidth)return;
      const W=cv.clientWidth||340,H=230,dpr=Math.min(window.devicePixelRatio||1,2);cv.width=W*dpr;cv.height=H*dpr;
      const g=cv.getContext('2d');g.scale(dpr,dpr);
      const P=group.scatter,L=34,B=20;
      let slv=null,tpv=null;
      // A single active single-leg strategy has comparable premium controls;
      // never overlay the first case's limits onto heterogeneous strategies.
      try{
        const cases=JSON.parse(LASTRUN||JSON.stringify(S)).cases.filter(c=>c.on);
        const c=cases.length===1?cases[0]:null;
        if(group.basis==='single_entry_premium_pct'&&c&&!(c.legs?.length>1)){
          if(c.sl?.mode==='pct'&&Number.isFinite(+c.sl.val)&&+c.sl.val>0)slv=+c.sl.val;
          if(c.tp?.mode==='pct'&&Number.isFinite(+c.tp.val)&&+c.tp.val>0)tpv=+c.tp.val;
        }
      }catch(e){}
      const mx=Math.max(10,slv||0,...P.map(p=>p[0]))*1.05,my=Math.max(10,tpv||0,...P.map(p=>p[1]))*1.05;
      g.strokeStyle='#1c2431';g.fillStyle='#7d889b';g.font='10px sans-serif';
      for(let i=0;i<=4;i++){
        const x=L+(W-L-6)*i/4,y=6+(H-B-6)*(1-i/4);
        g.beginPath();g.moveTo(x,6);g.lineTo(x,H-B);g.stroke();g.beginPath();g.moveTo(L,y);g.lineTo(W-6,y);g.stroke();
        g.textAlign='center';g.fillText((mx*i/4).toFixed(0),x,H-6);g.textAlign='right';g.fillText((my*i/4).toFixed(0),L-3,y+3);
      }
      const XX=v=>L+v/mx*(W-L-6),YY=v=>6+(H-B-6)*(1-v/my);
      P.forEach(p=>{g.fillStyle=p[2]===1?'rgba(38,194,129,.55)':p[2]===-1?'rgba(255,93,93,.55)':'rgba(160,170,180,.55)';g.beginPath();g.arc(XX(p[0]),YY(p[1]),2.6,0,6.3);g.fill();});
      g.setLineDash([5,3]);g.lineWidth=1.3;g.font='bold 10px sans-serif';
      if(slv){g.strokeStyle='#ff5d5d';g.beginPath();g.moveTo(XX(slv),6);g.lineTo(XX(slv),H-B);g.stroke();g.fillStyle='#ff5d5d';g.textAlign='left';g.fillText('SL '+slv+'%',XX(slv)+3,16);}
      if(tpv){g.strokeStyle='#26c281';g.beginPath();g.moveTo(L,YY(tpv));g.lineTo(W-6,YY(tpv));g.stroke();g.fillStyle='#26c281';g.textAlign='right';g.fillText('TP '+tpv+'%',W-8,YY(tpv)-3);}
      g.setLineDash([]);
    };
    draws.push(draw);
  }
  SCAT_REDRAW=()=>draws.forEach(draw=>draw());setTimeout(SCAT_REDRAW,0);
  /* হিটম্যাপ: দিন × সময় */
  const slots = [...new Set(V.heat_slot.map(x => x.slot))].sort(), dows = ['সোম', 'মঙ্গল', 'বুধ', 'বৃহ', 'শুক্র'];
  const hm = {}; let m1 = 1; V.heat_slot.forEach(x => { hm[x.dow + x.slot] = x.net; m1 = Math.max(m1, Math.abs(x.net)); });
  root.append(h('h3', {}, '🔥 হিটম্যাপ: সময়-স্লট × সপ্তাহের দিন (নেট ₹)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + dows.map(d => '<th>' + d + '</th>').join('') + '</tr>' + slots.map(sl => '<tr><th>' + sl + '</th>' + dows.map(d => heatCell(hm[d + sl] || 0, m1)).join('') + '</tr>').join('') + '</table>'}));
  /* হিটম্যাপ: বছর × মাস */
  const ys = [...new Set(V.heat_month.map(x => x.y))], hmm = {}; let m2 = 1; V.heat_month.forEach(x => { hmm[x.y + '-' + x.m] = x.net; m2 = Math.max(m2, Math.abs(x.net)); });
  const MN = ['জানু', 'ফেব্রু', 'মার্চ', 'এপ্রি', 'মে', 'জুন', 'জুলা', 'আগ', 'সেপ্টে', 'অক্টো', 'নভে', 'ডিসে'];
  root.append(h('h3', {}, '📅 মাসিক হিটম্যাপ (নেট ₹)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + MN.map(m => '<th>' + m + '</th>').join('') + '</tr>' + ys.map(y => '<tr><th>' + y + '</th>' + MN.map((m, i) => hmm[y + '-' + (i + 1)] == null ? '<td></td>' : heatCell(hmm[y + '-' + (i + 1)], m2)).join('') + '</tr>').join('') + '</table>'}));
  root.append(backtestCostScenarioCard(LAST));
}

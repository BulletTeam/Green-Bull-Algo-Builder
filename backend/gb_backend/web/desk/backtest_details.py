"""Read-only presentation of the legacy Builder analytics on the Results page."""

BACKTEST_DETAIL_JS = r"""
function appendBacktestDetails(host,r){
 const a=r.stats?.all||{},an=r.an||{},adv=an.adv||{},meta=r.meta||{};
 const f=x=>typeof x==='number'&&Number.isFinite(x);
 const fmt=(x,unit='')=>f(x)?(unit==='₹'?'₹':'')+x.toLocaleString('en-IN',{maximumFractionDigits:2})+(unit==='₹'?'':unit):'—';
 const ratio=(x,k)=>{
  const st=x[k==='pf'?'profit_factor_state':'payoff_ratio_state'];
  return st==='unbounded'?'∞':st==='capped'?'≥ '+fmt(x[k]):st&&st!=='finite'?'—':fmt(x[k]);
 };
 const p=(text)=>node('p',text);
 const sec=(title)=>{const e=node('section','');e.className='gb-backtest-card';e.append(node('h4',title));return e;};
 const fields=(target,obj,defs)=>{
  const rows=defs.filter(([,k])=>Object.prototype.hasOwnProperty.call(obj,k)).map(([label,k,unit])=>
   [label,k==='pf'||k==='rr'?ratio(obj,k):fmt(obj[k],unit)]);
  if(!rows.length){target.append(p('এই হিসাব রানটিতে নেই।'));return;}
  labTable(target,['হিসাব','মান'],rows);
 };
 const series=(xs)=>Array.isArray(xs)&&xs.length>0&&xs.some(f)&&xs.every(x=>x===null||f(x));
 const svgNode=(tag,attrs={})=>{const e=document.createElementNS('http://www.w3.org/2000/svg',tag);
   for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e;};
 function chart(title,curves,labels,note){
  const e=sec(title),valid=curves.filter(c=>series(c.values));
  if(!valid.length){e.append(p('এই চার্টের ডেটা রানটিতে নেই।'));return e;}
  let low=0,high=0;
  for(const c of valid)for(const v of c.values)if(f(v)){low=Math.min(low,v);high=Math.max(high,v);}
  const n=Math.max(...valid.map(c=>c.values.length)),W=700,H=240,L=55,R=7,T=9,B=25;
  const x=i=>L+i*(W-L-R)/Math.max(1,n-1),y=v=>T+(high-v)*(H-T-B)/(high-low||1);
  const svg=svgNode('svg',{viewBox:'0 0 '+W+' '+H,role:'img','aria-label':title,preserveAspectRatio:'none',class:'gb-backtest-chart'});
  for(const value of [...new Set([low,0,high])]){
   svg.append(svgNode('line',{x1:L,x2:W-R,y1:y(value),y2:y(value),stroke:'currentColor',opacity:.21}));
   const t=svgNode('text',{x:L-4,y:y(value)+4,'text-anchor':'end',fill:'currentColor','font-size':11});t.textContent=fmt(value);svg.append(t);
  }
  const last=Array.isArray(labels)?labels.at(-1):String(n),first=Array.isArray(labels)?labels[0]:'1';
  for(const [anchor,lab,xx] of [['start',first,L],['end',last,W-R]]){
   const t=svgNode('text',{x:xx,y:H-4,'text-anchor':anchor,fill:'currentColor','font-size':11});t.textContent=lab??'';svg.append(t);
  }
  for(const c of valid){
   // Preserve endpoints and extrema per contiguous run; nulls are real gaps.
   const step=Math.max(1,Math.ceil(n/520));let path='',run=[],count=0,isolated=[];
   const flush=()=>{
    for(let i=0;i<run.length;i+=step){
     const ids=run.slice(i,i+step);let lo=ids[0],hi=lo;
     for(const j of ids){if(c.values[j]<c.values[lo])lo=j;if(c.values[j]>c.values[hi])hi=j;}
     for(const j of [...new Set([ids[0],lo,hi,ids.at(-1)])].sort((a,b)=>a-b)){
      path+=(count++?'L':'M')+x(j).toFixed(2)+' '+y(c.values[j]).toFixed(2)+' ';
     }
    }
    if(run.length===1)isolated.push(run[0]);run=[];count=0;
   };
   for(let i=0;i<c.values.length;i++){if(f(c.values[i]))run.push(i);else if(run.length)flush();}
   if(run.length)flush();
   svg.append(svgNode('path',{d:path,fill:'none',stroke:c.color,'stroke-width':2.2,'vector-effect':'non-scaling-stroke'}));
   for(const i of isolated)svg.append(svgNode('circle',{cx:x(i),cy:y(c.values[i]),r:3,fill:c.color}));
  }
  e.append(svg,p(valid.map(c=>c.label).join(' · ')+(note?' · '+note:'')));return e;
 }
 const line=(label,values,color='var(--qt-up,#31ca8b)')=>({label,values,color});
 const signed=x=>f(x)?fmt(x,'₹'):'—';
 const grouped=(title,rows)=>{
  if(!Array.isArray(rows)||!rows.length)return null;
  const e=sec(title);labTable(e,['গ্রুপ','ট্রেড','Win %','নেট ₹','PF','Drawdown ₹','গড়/ট্রেড ₹'],rows.slice(0,400).map(q=>
   [String(q.k??'—'),fmt(q.n),fmt(q.win,'%'),signed(q.net),ratio(q,'pf'),signed(q.dd),signed(q.exp)]));return e;
 };
 const monthly=Array.isArray(r.monthly)?r.monthly:[];
 const ov=sec('ব্যাকটেস্টের হিসাব');
 const cards=node('div','');cards.className='gb-backtest-kpis';
 for(const [label,key,unit] of [['নেট P&L','net','₹'],['Max Drawdown','dd','₹'],['Win Rate','win','%'],['Trades','n',''],['Profit Factor','pf',''],['মোট খরচ','costs','₹']]){
  const card=node('div','');card.append(node('small',label));const value=node('strong',key==='pf'?ratio(a,key):fmt(a[key],unit));
  if(key==='net'&&f(a.net))value.dataset.sign=a.net<0?'loss':a.net>0?'gain':'neutral';
  if(key==='dd')value.dataset.sign='risk';card.append(value);cards.append(card);
 }
 ov.append(cards);
 const periods=[['মাস অনুযায়ী',r.monthly],['বছর অনুযায়ী',r.yearly]];
 const stats=sec('পুরো পরিসংখ্যান');
 fields(stats,a,[['ট্রেড','n'],['জয়','wins'],['হার','losses'],['সমান','flat'],['Gross P&L','gross','₹'],['খরচ','costs','₹'],
 ['নেট P&L','net','₹'],['Win Rate','win','%'],['Profit Factor','pf'],['Payoff ratio','rr'],['গড় লাভ','avg_w','₹'],
 ['গড় লস','avg_l','₹'],['গড় R','avg_r','R'],['Expectancy','exp','₹'],['সেরা ট্রেড','best','₹'],['খারাপ ট্রেড','worst','₹'],
 ['টানা জয়','mcw'],['টানা হার','mcl'],['গড় হোল্ড','hold',' মিনিট'],['Max Drawdown','dd','₹'],['Drawdown %','dd_pct','%'],
 ['সবচেয়ে লম্বা DD (ট্রেড)','dd_len'],['Recovery Factor','rec'],['লাভজনক মাস','pm','%'],['মাস','nm'],['Skew','skew'],
 ['CVaR 95% / trade','cvar95_trade','₹']]);
 const tr=sec('Train / Test');
 if(meta.split_date&&r.stats?.train&&r.stats?.test){
  const keys=[['ট্রেড','n'],['নেট','net','₹'],['Win Rate','win','%'],['Drawdown','dd','₹'],['Profit Factor','pf']];
  labTable(tr,['হিসাব','Train','Test'],keys.map(([l,k,u])=>[l,...['train','test'].map(t=>k==='pf'?ratio(r.stats[t],k):fmt(r.stats[t][k],u))]));
  tr.append(p('ভাগের তারিখ: '+meta.split_date));
 }else tr.append(p('এই রান Train/Test ভাগ ছাড়া হয়েছে।'));
 const daily=sec('দৈনিক ফল ও ড্রডাউন পুনরুদ্ধার');
 fields(daily,an.days||{},[['ট্রেড হওয়া দিন','n'],['লাভজনক দিন','win','%'],['সেরা দিন','best','₹'],['সবচেয়ে খারাপ দিন','worst','₹'],
 ['গড় দিন','avg','₹'],['টানা লসের দিন','mcl'],['গড় ট্রেড / ট্রেডিং দিন','tpd']]);
 if(an.dd_info){const q=an.dd_info;
  daily.append(p('শিখর: '+(q.peak_at_initial_capital?'শুরুর মূলধন':q.peak_date??'—')+' · তলা: '+(q.trough_date??'—')+
   ' · পুনরুদ্ধার: '+(q.rec_date??(q.state==='unrecovered'?'হয়নি':'—'))));}
 const risk=sec('Risk-adjusted মেট্রিক্স');
 fields(risk,adv,[['Sharpe','sharpe'],['Sortino','sortino'],['Calmar','calmar'],['SQN','sqn'],['E-ratio','eratio'],
 ['বার্ষিক নেট (মডেল)','ann_net','₹'],['বার্ষিক রিটার্ন (মডেল)','ann_pct','%'],['দীর্ঘতম underwater','uw_max',' দিন'],
 ['গড় নথিভুক্ত বিনিয়োগ','avg_deployed','₹'],['ROI (নথিভুক্ত বিনিয়োগ)','roi_deployed','%'],['লাভজনক ট্রেডিং দিন','daily_win','%']]);
 if(adv.sample_scope)risk.append(p('প্রযোজ্য সেশন '+fmt(adv.sample_scope.eligible_days)+' · ট্রেড হওয়া '+fmt(adv.sample_scope.traded_days)+
  ' · বার্ষিকীকরণের ভিত্তি '+fmt(adv.sample_scope.annualization_sessions)+' সেশন।'));
 const excursion=sec('MAE / MFE');
 const exc=an.exc||{};
 labTable(excursion,['নমুনা','সংখ্যা','MAE: P50/P75/P90/Max %','MFE: P25/P50/P75/P90 %'],[
  ['জয়',fmt(exc.nw),f(exc.nw)&&exc.nw>0&&Array.isArray(exc.mae_w)?exc.mae_w.map(x=>fmt(x)).join(' / '):'—',f(exc.nw)&&exc.nw>0&&Array.isArray(exc.mfe_w)?exc.mfe_w.map(x=>fmt(x)).join(' / '):'—'],
  ['হার',fmt(exc.nl),f(exc.nl)&&exc.nl>0&&Array.isArray(exc.mae_l)?exc.mae_l.map(x=>fmt(x)).join(' / '):'—',f(exc.nl)&&exc.nl>0&&Array.isArray(exc.mfe_l)?exc.mfe_l.map(x=>fmt(x)).join(' / '):'—']]);
 excursion.append(p('Single leg-এ premium %, basket-এ margin-relative হতে পারে। আলাদা ভিত্তি সরাসরি তুলনীয় নয়।'));
 const closed=sec('Closed-trade P&L ও লেগের প্রমাণ');
 const ev=an.pnl_evidence;
 if(ev){
  labTable(closed,['ধরন','ট্রেড','Gross ₹','খরচ ₹','Net ₹'],[['Single',ev.single],['Basket',ev.basket]].filter(x=>x[1]).map(([l,q])=>[l,fmt(q.count),signed(q.gross),signed(q.costs),signed(q.net)]));
  if(Array.isArray(ev.leg_gross?.groups)&&ev.leg_gross.groups.length)labTable(closed,['কাজ','অপশন','ভূমিকা','লেগ','Gross ₹'],ev.leg_gross.groups.map(g=>[g.action,g.option,g.role,fmt(g.count),signed(g.gross)]));
  closed.append(p('লেগে খরচ বরাদ্দ দেখা যায়নি। বাদ পড়া খোলা ট্রেড: '+fmt(ev.open_excluded)));
 }else closed.append(p('Closed-trade evidence নেই।'));
 const scatter=sec('MAE বনাম MFE');
 const pts=Array.isArray(adv.scatter)?adv.scatter.filter(q=>Array.isArray(q)&&f(q[0])&&f(q[1])&&q[0]>=0&&q[1]>=0).slice(0,1500):[];
 if(pts.length){
  const maxX=Math.max(1,...pts.map(q=>q[0])),maxY=Math.max(1,...pts.map(q=>q[1]));
  const svg=svgNode('svg',{viewBox:'0 0 700 240',role:'img','aria-label':'MAE ও MFE-এর মডেলড ট্রেড নমুনা',class:'gb-backtest-chart'});
  svg.append(svgNode('path',{d:'M52 8 V210 H691',stroke:'currentColor',opacity:.45,fill:'none'}));
  for(const point of pts)svg.append(svgNode('circle',{cx:52+point[0]*629/maxX,cy:210-point[1]*198/maxY,r:2.4,
   fill:point[2]===1?'var(--qt-up,#31ca8b)':'var(--qt-down,#ff7986)',opacity:.6}));
  for(const [label,x,y] of [['MAE '+fmt(maxX,'%'),615,232],['MFE '+fmt(maxY,'%'),5,12]]){
   const t=svgNode('text',{x,y,fill:'currentColor','font-size':11});t.textContent=label;svg.append(t);}
  scatter.append(svg,p('ঐতিহাসিক ট্রেডের '+pts.length+'টি engine-supplied নমুনা; নমুনা মিশ্র হলে premium % ও margin-relative % সরাসরি তুলনীয় নয়।'));
 }else scatter.append(p('এই রানটিতে scatter evidence নেই।'));
 const regime=Object.entries(adv.regime||{}).filter(([k])=>['adx','atr','rsi','gap'].includes(k)).map(([k,v])=>grouped('Market regime · '+k.toUpperCase(),v)).filter(Boolean);
 const scenarios=sec('Cost ও slippage stress');
 scenarios.append(p('এই Backtest-এর খরচ উপরে engine থেকে দেখানো হয়েছে। পরিবর্তিত slippage বা বিলম্বের জন্য নতুন simulation দরকার; এই রানে তা করা হয়নি।'));
 const dd=sec('সবচেয়ে বড় ড্রডাউন পর্ব');
 if(Array.isArray(adv.top_dd)&&adv.top_dd.length)labTable(dd,['শুরু','তলা','পুনরুদ্ধার','DD ₹','দিন'],adv.top_dd.map(q=>[q.from??'—',q.trough??'—',q.to??'হয়নি',signed(q.dd),fmt(q.days)]));
 else dd.append(p('ড্রডাউন পর্বের তালিকা নেই।'));
 const decay=sec('Entry-পরবর্তী E-ratio');
 if(Array.isArray(adv.eratio_decay)&&adv.eratio_decay.length)labTable(decay,['মিনিট','নমুনা','পুরো নমুনা','MFE %','MAE %','E-ratio'],
  adv.eratio_decay.map(q=>[fmt(q.min),fmt(q.n),fmt(q.total),fmt(q.mfe,'%'),fmt(q.mae,'%'),fmt(q.ratio)]));
 else decay.append(p('সম্পূর্ণ observation window নেই।'));
 decay.append(p('এটা বর্ণনামূলক বিশ্লেষণ, actual post-exit P&L নয়।'));
 function heat(title,rows,xKey,yKey){
  const e=sec(title),valid=Array.isArray(rows)?rows.filter(q=>f(q.net)&&q[xKey]!=null&&q[yKey]!=null):[];
  if(!valid.length){e.append(p('এই হিটম্যাপের ডেটা নেই।'));return e;}
  const order=(a,b)=>String(a).localeCompare(String(b),'en',{numeric:true});
  const xs=[...new Set(valid.map(q=>q[xKey]))].sort(order),ys=[...new Set(valid.map(q=>q[yKey]))].sort(order);
  const values=new Map(valid.map(q=>[JSON.stringify([q[xKey],q[yKey]]),q.net])),t=node('table',''),thead=node('thead',''),tbody=node('tbody','');
  const header=node('tr','');header.append(node('th',''),...xs.map(x=>node('th',String(x))));thead.append(header);
  for(const y of ys){const row=node('tr','');row.append(node('th',String(y)));
   for(const x of xs){const v=values.get(JSON.stringify([x,y])),td=node('td',signed(v));if(f(v))td.dataset.sign=v<0?'loss':v>0?'gain':'neutral';row.append(td);}
   tbody.append(row);}
  t.append(thead,tbody);const wrap=node('div','');wrap.className='gb-backtest-table';wrap.append(t);e.append(wrap);return e;
 }
 const sync=adv.sync||{};
 const breakdown=[['এন্ট্রির সময়',an.by_slot],['সপ্তাহের দিন',an.by_dow],['এক্সিটের কারণ',an.by_reason],
 ['Case',an.by_case],['CE / PE / Basket',an.by_type],['DTE',an.by_dte],['হোল্ডিং সময়',an.by_hold],['এন্ট্রি প্রিমিয়াম',an.by_prem],...periods]
 .map(([l,v])=>grouped(l,v)).filter(Boolean);
 const panels=[['চার্ট',[ov,chart('ইকুইটি কার্ভ',[line('কিউমুলেটিভ নেট P&L',r.equity)],null,'ট্রেডের ক্রম'),
  chart('ড্রডাউন কার্ভ',[line('কিউমুলেটিভ ট্রেড P&L ড্রডাউন',an.dd,'var(--qt-down,#ff7986)')],null,'Intraday mark-to-market নয়'),
  chart('দৈনিক ইকুইটি ও স্পট বেঞ্চমার্ক',[line('দৈনিক নেট P&L',sync.eq),line('স্পট বেঞ্চমার্ক',sync.spot,'var(--qt-dim,#a6afb9)')],sync.dates,'মিসিং বেঞ্চমার্ক ফাঁকা'),
  chart('মাসিক নেট P&L',[line('মাসিক নেট',monthly.map(x=>x.net??null))],monthly.map(x=>x.k))]],
  ['পরিসংখ্যান',[stats,tr,daily,closed]],['ব্রেকডাউন',breakdown],
  ['ঝুঁকি',[risk,excursion,scatter,dd,decay,scenarios,...regime]],['হিটম্যাপ',[
   heat('এন্ট্রি স্লট × সপ্তাহের দিন',adv.heat_slot,'dow','slot'),heat('মাস × বছর',adv.heat_month,'m','y')]]];
 const wrap=node('div','');wrap.className='gb-backtest-details';
 const bar=node('div','');bar.className='gb-backtest-tabs';bar.setAttribute('aria-label','Backtest details');
 const parts=panels.map(([label,children])=>{
  const btn=node('button',label);btn.type='button';
  const panel=node('div','');panel.className='gb-backtest-grid';
  if(children.length)panel.append(...children);else panel.append(p('এই রানটিতে হিসাব নেই।'));
  bar.append(btn);
  btn.onclick=()=>select(parts.indexOf(part));
  const part={btn,panel};return part;
 });
 function select(index){for(const [i,part] of parts.entries()){part.btn.setAttribute('aria-pressed',String(index===i));part.panel.hidden=index!==i;}}
 wrap.append(bar,...parts.map(x=>x.panel));select(0);host.append(wrap);
}
"""

BACKTEST_DETAIL_CSS = r"""
#t-res .gb-backtest-details{margin:12px 0;min-width:0}
#t-res .gb-backtest-tabs{display:flex;gap:6px;overflow-x:auto;padding:4px 1px;margin-bottom:8px}
#t-res .gb-backtest-tabs button{min-height:44px;flex:0 0 auto;border:1px solid var(--qt-border,#275440);color:var(--qt-text,#e4f2eb);background:var(--qt-surface,#0d1b13);font:inherit}
#t-res .gb-backtest-tabs button[aria-pressed=true]{color:var(--qt-amber,#ffbf48);border-color:var(--qt-amber,#ffbf48);background:var(--qt-active,#202015)}
#t-res .gb-backtest-grid:not([hidden]){display:grid;grid-template-columns:minmax(0,1fr);gap:10px}
#t-res .gb-backtest-card{min-width:0;border:1px solid var(--qt-green-edge,color-mix(in srgb,var(--qt-brand,#43d591) 42%,transparent));border-radius:12px;
 background:var(--qt-card-glass,color-mix(in srgb,var(--qt-surface,#101618) 84%,transparent));padding:12px;overflow-wrap:anywhere}
#t-res .gb-backtest-card h4{margin:0 0 .55rem;color:var(--qt-amber,#ffbf48)}
#t-res .gb-backtest-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px}
#t-res .gb-backtest-kpis>div{display:grid;min-width:0;gap:4px;padding:8px;border-radius:8px;background:var(--qt-metric-glass,color-mix(in srgb,var(--qt-raised,#142018) 97%,transparent))}
#t-res .gb-backtest-kpis small,#t-res .gb-backtest-card th{font-family:var(--qt-font-label,inherit)}
#t-res .gb-backtest-kpis strong,#t-res .gb-backtest-card table td{font-family:var(--qt-font-numeric,inherit);font-variant-numeric:tabular-nums}
#t-res .gb-backtest-card [data-sign=gain]{color:var(--qt-up,#31ca8b)}
#t-res .gb-backtest-card [data-sign=loss]{color:var(--qt-down,#ff7986)}
#t-res .gb-backtest-card [data-sign=risk]{color:var(--qt-risk,#ffcf65)}
#t-res .gb-backtest-card :is(.gb-backtest-table,.evidence-scroll){max-width:100%;overflow:auto}
#t-res .gb-backtest-chart{display:block;width:100%;height:clamp(160px,30vw,285px);color:var(--qt-dim,#a6afb9)}
@media(min-width:840px){#t-res .gb-backtest-grid:not([hidden]){grid-template-columns:repeat(2,minmax(0,1fr))}
 #t-res .gb-backtest-grid>.gb-backtest-card:first-child{grid-column:1/-1}}
"""

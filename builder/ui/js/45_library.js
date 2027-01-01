/* ---------- প্রিসেট ---------- */

// Explicit one-way transfer. No Desk cookies, credentials or private data ever
// cross back to this unauthenticated local Builder origin.
function builderLibraryDraft(name=''){
  if(S?.general?.mapped_series) throw Error('Save this instrument-bound strategy in the private Builder Vault.');
  if(!S||!META?.info||!['N50','BN','SEN','FIN'].includes(META.info.inst))
    throw Error('Select an instrument and load the Builder first.');
  const active=(META.vault?.items||[]).find(x=>x.id===VLT.active);
  const draft={name:(String(name||active?.name||'Builder strategy').trim()).slice(0,100),
    instrument:META.info.inst,settings:{general:S.general,ind:S.ind,cases:S.cases}};
  const raw=JSON.stringify(draft);
  if(new TextEncoder().encode(raw).length>132000)throw Error('Strategy exceeds the secure import size limit.');
  return raw;
}
let secureLibraryTransfer=null;
function sendToSecureLibrary(name=''){
  let raw;
  try{raw=builderLibraryDraft(name);}catch(e){alert(e.message);return;}
  if(location.origin!=='http://127.0.0.1:8001'){
    alert('Open the local Builder at http://127.0.0.1:8001 for secure Library transfer.');return;
  }
  if(!confirm('Send this configuration to the HTTPS Desk for review? It will not start a run or save automatically.'))return;
  const origin='https://127.0.0.1:8443';
  const target=window.open(origin+'/','_blank');
  if(!target){alert('Open Secure Private Desk in the app, or allow the browser popup.');return;}
  if(secureLibraryTransfer)secureLibraryTransfer();
  const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
  const until=Date.now()+120000;
  let timer=null;
  const stop=()=>{clearInterval(timer);window.removeEventListener('message',reply);if(secureLibraryTransfer===stop)secureLibraryTransfer=null;raw='';};
  const reply=e=>{
    if(e.origin!==origin||e.source!==target||e.data?.type!=='gb-library-draft-result'||e.data.nonce!==nonce)return;
    if(e.data.status==='authentication_required')return;
    const status=e.data.status;stop();
    $('#status').textContent=status==='staged'?'Review and save the strategy in Secure Private Desk.':'Secure Desk did not accept the draft; review any existing draft and retry.';
  };
  const send=()=>{
    if(target.closed||Date.now()>=until){stop();return;}
    target.postMessage({type:'gb-library-draft',nonce,raw},origin);
  };
  secureLibraryTransfer=stop;
  window.addEventListener('message',reply);
  timer=setInterval(send,1000);send();
  $('#status').textContent='Secure Desk opened. Sign in there, review the strategy, then Save private strategy.';
}

/* ---------- 📊 পোর্টফোলিও: একাধিক স্ট্র্যাটেজি একসাথে + কোরিলেশন ---------- */
let PORT={scope:null,scopeGeneration:0,sel:Object.create(null),w:Object.create(null),from:'',to:'',open:false,res:null,snapshot:null,compare:null,pending:false,message:'',sellOn:false};
function bindPortfolioWorkspace(scope){
  // loadDS replaces META when a dataset changes. Prior results belong to the
  // original workspace, not to the new one, even if strategy IDs overlap.
  if(PORT.scope===scope)return;
  const changed=PORT.scope!==null;
  PORT.scope=scope;PORT.scopeGeneration++;PORT.res=null;PORT.snapshot=null;
  if(changed)PORT.message='Workspace changed. Run a new portfolio backtest.';
}
const portfolioWeight=id=>Object.prototype.hasOwnProperty.call(PORT.w,id)?PORT.w[id]:1;
const portfolioDay=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&
  Number.isFinite(Date.parse(d+'T00:00:00Z'))&&new Date(d+'T00:00:00Z').toISOString().slice(0,10)===d;
function portfolioDraft(items){
  const selected=items.filter(x=>PORT.sel[x.id]).map(x=>({id:x.id,name:x.name,type:'buy',weight:portfolioWeight(x.id),updated:x.updated??null}));
  if(selected.length<2)return {error:'Select at least two saved strategies.'};
  if(selected.some(x=>typeof x.id!=='string'||!x.id.trim()||typeof x.name!=='string'||!x.name.trim()||!Number.isFinite(x.weight)||x.weight<.1)||
     new Set(selected.map(x=>x.id)).size!==selected.length)return {error:'Enter valid weights of at least 0.1 for every selected strategy.'};
  if((PORT.from&&!portfolioDay(PORT.from))||(PORT.to&&!portfolioDay(PORT.to))||(PORT.from&&PORT.to&&PORT.from>PORT.to))
    return {error:'Select a valid date range.'};
  const identity=selected.map(x=>[x.id,x.name,x.weight,x.updated]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);
  return {selected,from:PORT.from,to:PORT.to,fingerprint:JSON.stringify([identity,PORT.from,PORT.to])};
}
function portfolioResultMatches(r,snapshot){
  const n=snapshot.selected.length,days=r?.days,C=r?.combined;
  if(!Array.isArray(days)||days.length<5||days.some((d,i)=>!portfolioDay(d)||(i>0&&d<=days[i-1])||
     (snapshot.from&&d<snapshot.from)||(snapshot.to&&d>snapshot.to)))return false;
  if(!Array.isArray(r.names)||r.names.length!==n||!Array.isArray(r.rows)||r.rows.length!==n||
     !r.rows.every((row,i)=>row&&r.names[i]===snapshot.selected[i].name&&row.name===snapshot.selected[i].name&&
       row.w===snapshot.selected[i].weight&&Number.isSafeInteger(row.n)&&row.n>=0&&Number.isFinite(row.net)&&Number.isFinite(row.dd)&&row.dd<=0))return false;
  const line=x=>Array.isArray(x)&&x.length===days.length&&x.every(Number.isFinite);
  if(!line(r.equity)||!Array.isArray(r.series)||r.series.length!==n||!r.series.every(line)||
     !Array.isArray(r.corr)||r.corr.length!==n||!r.corr.every(row=>Array.isArray(row)&&row.length===n))return false;
  const count=r.rows.reduce((a,x)=>a+x.n,0),net=r.rows.reduce((a,x)=>a+x.net,0);
  if(!C||!Number.isSafeInteger(C.n)||C.n!==count||!Number.isFinite(C.net)||!Number.isFinite(net)||
     Math.abs(C.net-net)>.0051||!Number.isFinite(C.dd)||C.dd>0)return false;
  // Engine returns rounded cumulative series: compare at its actual paise
  // precision, never substitute a different equity series for the receipt.
  if(r.rows.some((row,i)=>Math.abs(r.series[i].at(-1)-row.net)>.0051)||
     Math.abs(r.equity.at(-1)-C.net)>.0051)return false;
  return r.equity.every((value,j)=>Math.abs(value-r.series.reduce((sum,series)=>sum+series[j],0))<=.0051*(n+1));
}
function portfolioVariation(series){
  // The existing response rounds cumulative equity to paise and may encode
  // undefined correlation as zero. Withhold when no variation is observable
  // at that precision rather than treating a placeholder as diversification.
  if(!Array.isArray(series)||series.length<2)return false;
  let prev=0,first=null,changed=false;
  for(const v of series){
    const cents=Math.round(v*100);if(!Number.isSafeInteger(cents))return false;
    const delta=cents-prev;if(!Number.isSafeInteger(delta))return false;
    if(first===null)first=delta;else if(delta!==first)changed=true;
    prev=cents;
  }
  return changed;
}
function portfolioWorkspaceKey(meta){
  const i=meta?.info||{};return JSON.stringify([i.inst??null,i.name??null,i.base??null,i.spot_from??null,i.spot_to??null]);
}
// Saved-strategy comparison is read-only: it uses existing Library summaries,
// not a fresh backtest, and cannot attest to exact data, cost or revision parity.
function savedComparisonDraft(items){
  const selected=items.filter(x=>PORT.sel[x.id]);
  if(selected.length<2)return {error:'Select at least two saved strategies to compare.'};
  if(selected.some(x=>typeof x.id!=='string'||!x.id.trim()||typeof x.name!=='string'||!x.name.trim())||
     new Set(selected.map(x=>x.id)).size!==selected.length)return {error:'Selected strategy identities unavailable.'};
  const safeNumber=v=>Number.isFinite(v)?v:null;
  const rows=selected.map(x=>{
    const summary=x.summary&&typeof x.summary==='object'&&!Array.isArray(x.summary)?{
      n:Number.isSafeInteger(x.summary.n)&&x.summary.n>=0?x.summary.n:null,
      net:safeNumber(x.summary.net),pf:safeNumber(x.summary.pf),win:safeNumber(x.summary.win),dd:safeNumber(x.summary.dd),
      from:typeof x.summary.from==='string'?x.summary.from:null,to:typeof x.summary.to==='string'?x.summary.to:null
    }:null;
    return {id:x.id,name:x.name,folder:typeof x.folder==='string'?x.folder:null,updated:typeof x.updated==='string'?x.updated:null,
      summary:summary&&Object.values(summary).some(v=>v!==null)?summary:null};
  });
  const fingerprint=JSON.stringify(rows.slice().sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0));
  return {rows,fingerprint};
}
function comparisonAvailable(snap){
  const items=META?.vault?.items;
  return META===snap.scope&&Array.isArray(items)&&snap.rows.every(r=>items.some(x=>x.id===r.id));
}
function comparisonPeriod(summary){
  return portfolioDay(summary?.from)&&portfolioDay(summary?.to)&&summary.from<=summary.to?summary.from+' → '+summary.to:null;
}
function comparisonMoney(v){
  return Number.isFinite(v)?(v<0?'−':'')+'₹'+Math.abs(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}):'Unavailable';
}
function renderSavedStrategyComparison(root,snap){
  const rows=snap.rows,status=h('div',{class:'note',role:'status'}),periods=rows.map(r=>comparisonPeriod(r.summary));
  const available=rows.filter(r=>r.summary).length,knownPeriods=periods.filter(Boolean);
  const coverage=knownPeriods.length!==rows.length?'At least one reported range unavailable.':
    new Set(knownPeriods).size>1?'Different reported backtest periods; totals are not normalized or directly comparable.':
    'Same reported dates; exact dataset, costs and saved revision parity are not verified.';
  const section=h('section',{id:'gbSavedStrategyComparison',class:'card gb-saved-compare','aria-label':'Saved strategy summaries'},
    h('div',{class:'body'},h('h3',{},'Saved strategy summaries'),status,
      h('div',{class:'note'},available+' of '+rows.length+' saved summaries available. No strategy was re-run. Values are shown as saved; missing fields are unavailable. '+coverage)));
  const metrics=[
    ['Strategy ID',r=>r.id],['Folder',r=>r.folder||'Unavailable'],['Library updated',r=>r.updated||'Unavailable'],
    ['Reported backtest range',r=>comparisonPeriod(r.summary)||'Range unavailable'],
    ['Trades',r=>r.summary?.n??'Unavailable'],['Net P&L',r=>comparisonMoney(r.summary?.net)],
    ['Stored drawdown',r=>comparisonMoney(r.summary?.dd)],
    ['Win rate',r=>r.summary?.n>0&&Number.isFinite(r.summary.win)&&r.summary.win>=0&&r.summary.win<=100?r.summary.win.toFixed(1)+'%':'Unavailable'],
    ['Profit factor',r=>r.summary?.n>0&&Number.isFinite(r.summary.pf)&&r.summary.pf>=0&&r.summary.pf<99&&
      !(r.summary.win===0&&r.summary.net===0)?r.summary.pf.toFixed(2):'Unavailable']
  ];
  section.append(h('div',{class:'scroll'},h('table',{'aria-label':'Saved comparison metrics'},
    h('thead',{},h('tr',{},h('th',{scope:'col'},'Metric'),rows.map(r=>h('th',{scope:'col'},r.name)))),
    h('tbody',{},metrics.map(([label,value])=>h('tr',{},h('th',{scope:'row'},label),rows.map(r=>h('td',{},String(value(r))))))))));
  section.append(h('div',{class:'note'},'Legacy saved summaries do not distinguish capped/unbounded profit factor or prove the complete result, chart, execution or data coverage. No winner or trading recommendation is inferred.'));
  root.append(section);return {section,status};
}
function refreshSavedStrategyComparison(view,snap){
  if(!view||!snap)return;
  if(!comparisonAvailable(snap)){
    view.section.hidden=true;PORT.compare=null;return;
  }
  const current=savedComparisonDraft(META.vault.items);
  view.status.textContent=!current.error&&current.fingerprint===snap.fingerprint?
    'Comparison matches current selected saved summaries.':'Previous comparison · selection or recorded Library summary changed. Compare again to refresh.';
}
function renderPortfolio(root){
  const scope=META;bindPortfolioWorkspace(scope);
  const generation=PORT.scopeGeneration,vault=scope.vault,vitems=Array.isArray(vault?.items)?vault.items:[];
  const currentWorkspace=()=>META===scope&&PORT.scopeGeneration===generation;
  const box=h('details',{class:'card',open:PORT.open}),b=h('div',{class:'body'}),status=h('div',{class:'note',role:'status'});
  let context=null,compareView=null;
  const refresh=()=>{
    if(!currentWorkspace())return;
    status.textContent=PORT.message;
    refreshSavedStrategyComparison(compareView,PORT.compare);
    if(!context||!PORT.snapshot)return;
    const current=portfolioDraft(Array.isArray(META?.vault?.items)?META.vault.items:[]),snap=PORT.snapshot;
    const matches=META===snap.scope&&META.info===snap.info&&portfolioWorkspaceKey(META)===snap.workspaceKey&&!current.error&&current.fingerprint===snap.fingerprint;
    context.replaceChildren(
      h('b',{},matches?'Completed portfolio result matches current selection.':'Previous portfolio result · current workspace, date range, weights or Library selection changed.'),
      h('div',{},'Submitted workspace: '+snap.instrument+' · '+(snap.from||'Strategy start dates')+' → '+(snap.to||'Strategy end dates')),
      h('div',{},'Submitted strategies: '+snap.selected.map(x=>x.name+' × '+x.weight).join(' · ')),
      h('div',{},'Observed trade dates: '+PORT.res.days[0]+' → '+PORT.res.days.at(-1)+' · '+PORT.res.days.length+' distinct dates (not complete session coverage).'),
      h('div',{class:'note'},'Result names, weights and observed dates checked. Exact saved revision identity is not independently verified by this legacy result endpoint.'));
  };
  box.addEventListener('toggle',()=>{PORT.open=box.open;});
  box.append(h('summary',{style:'padding:11px 12px;font-weight:600;display:block'},'Portfolio Backtest & comparison'));
  if(vitems.length<2)b.append(h('div',{class:'note'},'Save at least two strategies to run a portfolio backtest.'));
  for(const it of vitems){
    const id=it.id,cb=h('input',{type:'checkbox','aria-label':'Select '+it.name+' for portfolio'});
    cb.checked=!!PORT.sel[id];cb.addEventListener('change',()=>{if(!currentWorkspace())return;PORT.sel[id]=cb.checked;refresh();});
    const weight=portfolioWeight(id),w=h('input',{type:'number',value:weight??'',min:.1,step:.5,style:'width:82px','aria-label':'Portfolio weight '+it.name});
    const weightSync=()=>{
      if(!currentWorkspace())return;
      const value=w.valueAsNumber;
      PORT.w[id]=w.value.trim()&&Number.isFinite(value)&&value>=.1&&!w.validity?.badInput?value:null;
      w.setAttribute('aria-invalid',String(PORT.w[id]===null));refresh();
    };
    if(weight===null)w.setAttribute('aria-invalid','true');
    w.addEventListener('input',weightSync);w.addEventListener('change',weightSync);
    b.append(h('div',{class:'gb-portfolio-strategy-choice'},cb,h('span',{},it.name),h('span',{class:'note'},'Weight ×'),w));
  }
  const fa=h('input',{type:'date',value:PORT.from,'aria-label':'Portfolio from date'}),fb=h('input',{type:'date',value:PORT.to,'aria-label':'Portfolio to date'});
  const dateSync=()=>{if(!currentWorkspace())return;PORT.from=fa.value;PORT.to=fb.value;refresh();};
  for(const field of [fa,fb]){field.addEventListener('input',dateSync);field.addEventListener('change',dateSync);}
  const run=h('button',{class:'btn p',type:'button','aria-label':'Run portfolio backtest',disabled:PORT.pending,on:{click:async()=>{
    if(PORT.pending||!currentWorkspace())return;
    if(META.vault!==vault){PORT.message='Library or workspace changed. Reopen Portfolio Backtest before running.';refresh();return;}
    if(fa.validity?.badInput||fb.validity?.badInput){PORT.message='Finish the invalid date input before running.';refresh();return;}
    dateSync();const draft=portfolioDraft(vitems);
    if(draft.error){PORT.message=draft.error;refresh();return;}
    const snapshot={...draft,scope,info:scope.info,workspaceKey:portfolioWorkspaceKey(scope),instrument:scope.info?.name||scope.info?.inst||'Loaded workspace'};
    const payload={kind:'portfolio',settings:{items:draft.selected.map(({id,name,type,weight})=>({id,name,type,weight})),from:draft.from,to:draft.to}};
    PORT.pending=true;run.disabled=true;PORT.message='Running submitted portfolio…';refresh();
    try{
      const r=await runJob(payload,'Portfolio backtest');
      if(!currentWorkspace())return;
      if(META.info!==snapshot.info||portfolioWorkspaceKey(META)!==snapshot.workspaceKey){
        PORT.message='Workspace changed during the run. Run a new portfolio backtest.';return;
      }
      if(r&&portfolioResultMatches(r,snapshot)){PORT.res=r;PORT.snapshot=snapshot;PORT.message='Portfolio result completed.';}
      else PORT.message=r?'Portfolio response not matched to submitted selection; previous result retained.':'Portfolio run unavailable or failed; previous result retained.';
    }catch(_){
      if(currentWorkspace())PORT.message=META.info===snapshot.info&&portfolioWorkspaceKey(META)===snapshot.workspaceKey?
        'Portfolio run failed; previous result retained.':'Workspace changed during the run. Run a new portfolio backtest.';
    }
    finally{
      // Do not let an old callback publish a result, status or chart into a
      // new workspace. The single job is settled, so release the busy guard.
      bindPortfolioWorkspace(META);PORT.pending=false;run.disabled=false;
      if(CUR_TAB==='pre')renderPresets();else if(currentWorkspace())refresh();
    }
  }}},'Run portfolio');
  const compare=h('button',{class:'btn s',type:'button','aria-label':'Compare saved strategies',on:{click:()=>{
    if(!currentWorkspace())return;
    if(META.vault!==vault){PORT.message='Library changed. Reopen the selection before comparing.';refresh();return;}
    const draft=savedComparisonDraft(vitems);
    if(draft.error){PORT.message=draft.error;refresh();return;}
    PORT.compare={...draft,scope};PORT.message='Saved-summary comparison ready. No backtest was re-run.';
    if(CUR_TAB==='pre')renderPresets();else refresh();
  }}},'Compare saved strategies');
  b.append(F('From (optional)',fa),F('To (optional)',fb),compare,run,status);box.append(b);root.append(box);
  if(PORT.compare){
    if(comparisonAvailable(PORT.compare))compareView=renderSavedStrategyComparison(root,PORT.compare);
    else{PORT.compare=null;root.append(h('div',{class:'note'},'Earlier comparison is no longer available in this Library scope. Select strategies again.'));}
  }
  const R=PORT.res;
  if(!R){refresh();return;}
  if(!PORT.snapshot){root.append(h('div',{class:'warn'},'Previous portfolio result lacks submitted context. Run again.'));refresh();return;}
  const C=R.combined,metric=v=>Number.isFinite(v)?f2(v):'Unavailable';
  context=h('section',{id:'gbPortfolioResultContext',class:'gb-portfolio-result-context','aria-label':'Submitted portfolio scope'});root.append(context);refresh();
  root.append(h('h3',{},'Combined portfolio result'));
  root.append(h('div',{class:'kpis'},kpiBox('Combined net',inr(C.net),cls(C.net)),kpiBox('Daily P&L Max DD',inr(C.dd),'neg'),
    kpiBox('Sharpe',portfolioVariation(R.equity)?metric(C.sharpe):'Unavailable'),
    kpiBox('Calmar',C.dd<0?metric(C.calmar):'Unavailable'),
    kpiBox('DD saving vs standalone',C.sum_dd<0&&Number.isFinite(C.dd_benefit_pct)?C.dd_benefit_pct.toFixed(0)+'%':'Unavailable'),
    kpiBox('Trades / PF',C.n+' / '+(Number.isFinite(C.pf)&&C.pf>=0&&C.pf<99&&C.n>0&&!(C.win===0&&C.net===0)?f2(C.pf):'Unavailable'))));
  root.append(h('div',{class:'note'},'Unavailable ratios lack an observable or distinguishable basis in this legacy response. PF display caps are not treated as measured ratios.'));
  const heads=['Strategy','Weight','Trades','Net P&L','Daily P&L DD','Sharpe','Calmar'];
  root.append(h('div',{class:'scroll'},h('table',{},h('thead',{},h('tr',{},heads.map(x=>h('th',{},x)))),
    h('tbody',{},R.rows.map((r,i)=>h('tr',{},h('td',{},r.name),h('td',{},r.w),h('td',{},r.n),
      h('td',{class:cls(r.net)},inr(r.net)),h('td',{},inr(r.dd)),
      h('td',{},portfolioVariation(R.series[i])?metric(r.sharpe):'Unavailable'),h('td',{},r.dd<0?metric(r.calmar):'Unavailable')))))));
  root.append(h('h3', {}, 'যৌথ ইকুইটি বনাম প্রতিটি স্ট্র্যাটেজি'));
  const cv = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); root.append(cv);
  setTimeout(() => {
    const W = cv.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    const all = [R.equity].concat(R.series), mn = Math.min(0, ...all.map(a => Math.min(...a))), mx = Math.max(0, ...all.map(a => Math.max(...a))), n = R.equity.length, Lm = 6, Rm = 50, Tm = 8, Bm = 14;
    const X = i => Lm + (W - Lm - Rm) * i / Math.max(n - 1, 1), Y = v => Tm + (H - Tm - Bm) * (1 - (v - mn) / Math.max(mx - mn, 1));
    g.strokeStyle = '#1c2431'; g.fillStyle = '#7d889b'; g.font = '10px sans-serif';
    for (let k = 0; k <= 3; k++) { const v = mn + (mx - mn) * k / 3; g.beginPath(); g.moveTo(Lm, Y(v)); g.lineTo(W - Rm, Y(v)); g.stroke(); g.fillText(Math.round(v / 1000) + 'k', W - Rm + 4, Y(v) + 3); }
    const cols = ['#f1c40f', '#c678dd', '#56b6c2', '#e5894f', '#98c379', '#e06c9f'];
    R.series.forEach((a, k) => { g.strokeStyle = cols[k % 6]; g.globalAlpha = .75; g.lineWidth = 1.2; g.beginPath(); a.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); });
    g.globalAlpha = 1; g.strokeStyle = '#26c281'; g.lineWidth = 2.4; g.beginPath(); R.equity.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
  }, 0);
  const cols=['#f1c40f','#c678dd','#56b6c2','#e5894f','#98c379','#e06c9f'];
  root.append(h('div',{class:'note'},'Green = combined. ',R.names.map((name,i)=>h('span',{style:'color:'+cols[i%cols.length]},'■ '+name+' '))));
  root.append(h('h3',{},'Daily P&L correlation matrix'));
  const variation=R.series.map(portfolioVariation);
  root.append(h('div',{class:'scroll'},h('table',{'aria-label':'Daily P&L correlation matrix'},
    h('thead',{},h('tr',{},h('th',{},'Strategy'),R.names.map((_,i)=>h('th',{},'S'+(i+1))))),
    h('tbody',{},R.corr.map((row,i)=>h('tr',{},h('th',{},'S'+(i+1)+' '+R.names[i]),row.map((v,j)=>{
      if(!variation[i]||!variation[j]||!Number.isFinite(v)||Math.abs(v)>1||R.corr[j][i]!==v)return h('td',{},'Unavailable');
      const bg=i===j?'rgba(125,136,155,.25)':v>=0?'rgba(255,93,93,'+(Math.abs(v)*.7).toFixed(2)+')':'rgba(38,194,129,'+(Math.abs(v)*.7).toFixed(2)+')';
      return h('td',{style:'text-align:center;background:'+bg},v.toFixed(2));
    })))))));
  root.append(h('div',{class:'note'},'Pearson correlation of modeled daily P&L. Unavailable if variation cannot be observed at returned price precision; zero is not substituted. Correlation is not a guarantee of risk reduction. '+(typeof R.note==='string'?R.note:'')));

}
function kpiBox(l, v, c) { return h('div', {class: 'kpi ' + (c === 'neg' ? 'bad' : c === 'pos' ? 'good' : '')}, h('small', {}, l), h('b', {class: c || ''}, v)); }
// Only the presentation preference is retained locally, not strategy or results.
let libraryLayout='grid';
try { if(localStorage.getItem('gb_library_layout')==='list')libraryLayout='list'; } catch (_) {}
// Selection is scoped to visible active Library cards, never hidden search
// results or trash. The existing single-strategy move endpoint is reused.
const librarySelection={scope:null,folder:null,mode:false,ids:new Set(),destination:'',busy:false,refreshRequired:false,message:''};
function libraryListReceipt(r){
  return !!r&&!r.error&&Array.isArray(r.folders)&&r.folders.every(f=>typeof f==='string')&&Array.isArray(r.items)&&
    r.items.every(x=>x&&typeof x.id==='string'&&typeof x.name==='string'&&typeof x.folder==='string')&&
    new Set(r.items.map(x=>x.id)).size===r.items.length&&Number.isSafeInteger(r.trash)&&r.trash>=0;
}
function lockLibraryMoveControls(root){if(librarySelection.busy)for(const control of root.querySelectorAll('button,input,select,textarea'))control.disabled=true;}
function renderPresets() {
  const root = $('#t-pre'), previousFolderScroll=root.querySelector('.gb-library-folders')?.scrollLeft||0; root.innerHTML = '';
  const V = META.vault || {folders: [], items: [], trash: 0, dir: ''};
  if(librarySelection.scope!==META){
    librarySelection.scope=META;librarySelection.folder=VLT.folder;librarySelection.mode=false;librarySelection.ids.clear();
    librarySelection.destination='';librarySelection.refreshRequired=false;librarySelection.message='';
  }else if(librarySelection.folder!==VLT.folder){
    librarySelection.folder=VLT.folder;librarySelection.ids.clear();librarySelection.destination='';
  }
  if(VLT.folder==='__trash'){librarySelection.mode=false;librarySelection.ids.clear();}
  const act = V.items.find(x => x.id === VLT.active);
  if (VLT.active && !act) setActive(null);
  /* --- Smart Save --- */
  const nm = h('input', {type: 'text', placeholder: 'স্ট্র্যাটেজির নাম'}), nt = h('input', {type: 'text', placeholder: 'নোট (ঐচ্ছিক)'});
  const fsel = h('select', {}, ...V.folders.map(f => h('option', {value: f}, f)));
  if (act) fsel.value = act.folder;
  const sb = h('div', {class: 'body', style: 'padding-top:12px'});
  if (act) sb.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, '📌 লোড করা আছে: ', h('b', {}, act.name)), h('button', {class: 'btn p', on: {click: updateActive}}, '🔄 আপডেট করুন'));
  sb.append(F(act ? 'নতুন কপি হিসেবে সেভ (নাম)' : 'বর্তমান সেটিং সেভ করুন', nm), F('নোট', nt), F('ফোল্ডার', fsel),
    h('button', {class: 'btn ' + (act ? 's' : 'p'), style: 'align-self:flex-end', on: {click: () => saveStrategy(nm.value, nt.value, fsel.value)}}, act ? '💾 নতুন কপি সেভ' : '💾 সেভ'));
  sb.append(h('button',{class:'btn g',disabled:!!S.general.mapped_series,on:{click:()=>sendToSecureLibrary(nm.value)}},'Save to Secure Library'));
  root.append(h('div', {class: 'card'}, sb));
  /* --- পোর্টফোলিও --- */
  renderPortfolio(root);
  /* --- ফোল্ডার চিপ বার --- */
  const chips = h('div', {class:'gb-library-folders','aria-label':'Strategy folders'});
  const chip = (label, key, extra) => h('button', {class: 'btn s' + (VLT.folder === key ? ' p' : ''), style: 'white-space:nowrap;flex:0 0 auto;padding:5px 11px', on: {click: async () => { VLT.folder = key; if (key === '__trash') { const r = await api('/api/vault/trash_list', {}); VLT.trashItems = r.items || []; } renderPresets(); }}}, label);
  chips.append(chip('সব (' + V.items.length + ')', 'all'));
  V.folders.forEach(f => chips.append(chip(f + ' (' + V.items.filter(x => x.folder === f).length + ')', f)));
  chips.append(h('button', {class: 'btn s', style: 'white-space:nowrap;flex:0 0 auto;padding:5px 11px', on: {click: async () => { const n = prompt('নতুন ফোল্ডারের নাম'); if (!n) return; const r = await api('/api/vault/folder_create', {name: n}); if (r.error) { alert(r.error); return; } META.vault = r; renderPresets(); }}}, '＋ ফোল্ডার'));
  chips.append(chip('🗑 ট্র্যাশ (' + V.trash + ')', '__trash'));
  root.append(chips); chips.scrollLeft=previousFolderScroll;
  if (VLT.folder !== 'all' && VLT.folder !== '__trash' && VLT.folder !== 'সাধারণ') {
    root.append(h('div', {style: 'display:flex;gap:6px;margin-bottom:6px'},
      h('button', {class: 'btn s', on: {click: async () => { const n = prompt('ফোল্ডারের নতুন নাম', VLT.folder); if (!n || n === VLT.folder) return; const r = await api('/api/vault/folder_rename', {old: VLT.folder, new: n}); if (r.error) { alert(r.error); return; } VLT.folder = n; META.vault = r; renderPresets(); }}}, '✎ নাম বদলান'),
      h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + VLT.folder + '" ফোল্ডার মুছবেন? ভেতরের স্ট্র্যাটেজি মুছবে না — "সাধারণ"-এ সরে যাবে।')) return; const r = await api('/api/vault/folder_delete', {name: VLT.folder}); if (r.error) { alert(r.error); return; } VLT.folder = 'all'; META.vault = r; renderPresets(); }}}, '✕ ফোল্ডার মুছুন')));
  }
  /* --- সার্চ + সর্ট --- */
  const q=h('input',{type:'search',placeholder:'Search strategies',value:VLT.q,'aria-label':'Search strategies'});
  const so=h('select',{'aria-label':'Sort strategies'},h('option',{value:'upd'},'Recently updated'),h('option',{value:'net'},'Highest net P&L'),h('option',{value:'pf'},'Highest PF'));so.value=VLT.sort;
  q.addEventListener('input',()=>{VLT.q=q.value;drawList();});so.addEventListener('change',()=>{VLT.sort=so.value;drawList();});
  const grid=h('button',{class:'btn s',type:'button','aria-label':'Grid view',on:{click:()=>setLayout('grid')}},'Grid');
  const list=h('button',{class:'btn s',type:'button','aria-label':'List view',on:{click:()=>setLayout('list')}},'List');
  const mode=h('div',{class:'gb-library-view-mode',role:'group','aria-label':'Strategy layout'},list,grid);
  const selectMode=h('button',{class:'btn s',type:'button','aria-label':'Select strategies','aria-pressed':String(librarySelection.mode),disabled:VLT.folder==='__trash',on:{click:()=>{
    if(librarySelection.busy||VLT.folder==='__trash')return;
    librarySelection.mode=!librarySelection.mode;librarySelection.ids.clear();librarySelection.destination='';drawList();
  }}},'Select');
  root.append(h('div',{class:'gb-library-toolbar'},q,so,mode,selectMode));
  let visibleItems=[];
  const selectionStatus=h('div',{id:'gbLibrarySelectionStatus',class:'note',role:'status'});
  const selectionActions=h('div',{class:'gb-library-selection-actions'});
  const previewHost=h('div',{class:'gb-library-preview-host'});
  root.append(selectionActions,selectionStatus,previewHost);
  const box=h('div',{class:'gb-library-cards'});root.append(box);
  function updateSelectionActions(){
    selectMode.textContent=librarySelection.mode?'Exit selection':'Select';selectMode.setAttribute('aria-pressed',String(librarySelection.mode));
    const ids=new Set(visibleItems.map(x=>x.id));let hidden=0;
    for(const id of [...librarySelection.ids])if(!ids.has(id)){librarySelection.ids.delete(id);hidden++;}
    selectionActions.replaceChildren();
    selectionStatus.textContent=(librarySelection.mode?librarySelection.ids.size+' selected (visible active strategies only). ':'')+
      (hidden?hidden+' hidden or unavailable selection(s) cleared. ':'')+librarySelection.message;
    const refresh=h('button',{class:'btn s',type:'button','aria-label':'Refresh Library after move',disabled:librarySelection.busy,on:{click:refreshMoveLibrary}},'Refresh Library');
    if(librarySelection.refreshRequired)selectionActions.append(refresh);
    if(!librarySelection.mode||VLT.folder==='__trash'){lockLibraryMoveControls(root);return;}
    if(!V.folders.includes(librarySelection.destination))librarySelection.destination='';
    const dest=h('select',{'aria-label':'Move destination folder',on:{change:e=>{
      librarySelection.destination=V.folders.includes(e.target.value)?e.target.value:'';
      updateSelectionActions();
    }}},h('option',{value:''},'Choose destination folder'),V.folders.map(f=>h('option',{value:f},f)));
    dest.value=librarySelection.destination;
    const chooseAll=h('button',{class:'btn s',type:'button','aria-label':'Select all visible strategies',on:{click:()=>{
      if(librarySelection.busy)return;
      librarySelection.ids=new Set(visibleItems.map(x=>x.id));drawList();
    }}},'Select all visible');
    const clear=h('button',{class:'btn s',type:'button','aria-label':'Clear strategy selection',on:{click:()=>{
      if(librarySelection.busy)return;librarySelection.ids.clear();drawList();
    }}},'Clear');
    const move=h('button',{class:'btn p',type:'button','aria-label':'Move selected strategies',
      disabled:librarySelection.busy||librarySelection.refreshRequired||!librarySelection.ids.size||!dest.value,on:{click:moveSelected}},'Move selected');
    selectionActions.append(chooseAll,clear,dest,move);
    lockLibraryMoveControls(root);
  }
  async function refreshMoveLibrary(){
    if(librarySelection.busy)return;
    const scope=META,listRef=META.vault;librarySelection.busy=true;librarySelection.message='Refreshing Library…';updateSelectionActions();
    try{
      const r=await api('/api/vault/list',{});
      if(META!==scope||META.vault!==listRef||!libraryListReceipt(r))throw new Error('Readback not confirmed');
      META.vault=r;librarySelection.refreshRequired=false;librarySelection.message='Library refreshed. Review the visible selection before moving again.';
    }catch(_){if(META===scope){librarySelection.refreshRequired=true;librarySelection.message='Library refresh not confirmed. Move remains blocked.';}}
    finally{librarySelection.busy=false;if(CUR_TAB==='pre')renderPresets();}
  }
  async function moveSelected(){
    if(librarySelection.busy||librarySelection.refreshRequired||!librarySelection.mode||VLT.folder==='__trash')return;
    const scope=META,destination=librarySelection.destination;
    if(META.vault!==V||!libraryListReceipt(V)||!V.folders.includes(destination)){librarySelection.message='Choose a current destination folder.';updateSelectionActions();return;}
    const selected=visibleItems.filter(x=>librarySelection.ids.has(x.id)).map(x=>({id:x.id,name:x.name,folder:x.folder}));
    if(!selected.length){librarySelection.message='Select visible strategies first.';updateSelectionActions();return;}
    const already=selected.filter(x=>x.folder===destination).length,targets=selected.filter(x=>x.folder!==destination);
    if(!targets.length){librarySelection.message='All '+already+' selected strategies are already in '+destination+'. No move requested.';updateSelectionActions();return;}
    const preview=targets.slice(0,20).map(x=>x.name).join(', ')+(targets.length>20?' and '+(targets.length-20)+' more visible selections':'');
    if(!confirm('Move '+targets.length+' selected strategies ('+preview+') to folder '+destination+'? '+already+' already there. No deletion or settings change.'))return;
    librarySelection.busy=true;librarySelection.message='Moving selected strategies…';updateSelectionActions();
    let listRef=V,confirmed=0,attempted=0,unconfirmed='',stopped=false;
    try{
      for(const item of targets){
        if(META!==scope||META.vault!==listRef||!listRef.folders.includes(destination)){stopped=true;break;}
        const current=listRef.items.filter(x=>x.id===item.id);
        if(current.length!==1||current[0].name!==item.name||current[0].folder!==item.folder){stopped=true;break;}
        attempted++;
        try{
          const r=await api('/api/vault/move',{id:item.id,folder:destination});
          const moved=libraryListReceipt(r)?r.items.filter(x=>x.id===item.id):[];
          if(META!==scope||META.vault!==listRef||moved.length!==1||moved[0].name!==item.name||moved[0].folder!==destination)
            throw new Error('Move receipt unavailable');
          META.vault=r;listRef=r;confirmed++;librarySelection.ids.delete(item.id);
          librarySelection.message=confirmed+' confirmed moved to '+destination+'. Processing selected strategies…';
          selectionStatus.textContent=librarySelection.message;
        }catch(_){unconfirmed=item.name;stopped=true;break;}
      }
    }catch(_){stopped=true;}finally{
      librarySelection.busy=false;
      if(META===scope){
        librarySelection.refreshRequired=stopped;
        librarySelection.message=confirmed+' confirmed moved to '+destination+'. '+already+' already there. '+
          (unconfirmed?'Move of '+unconfirmed+' unconfirmed. ':'')+(stopped?(targets.length-attempted)+' not attempted. Refresh Library before another move.':'Move complete.');
      }
      if(CUR_TAB==='pre')renderPresets();
    }
  }
  // Build a standalone local print snapshot from the selected saved receipt.
  // Browser print owns the destination; we cannot claim a PDF was saved.
  function printSavedStrategy(identity,rows,json){
    const popup=window.open('about:blank','_blank');
    if(!popup)return false;
    try{
      popup.opener=null;
      const doc=popup.document;
      const el=(tag,text)=>{const n=doc.createElement(tag);if(text!=null)n.textContent=String(text);return n;};
      doc.documentElement.setAttribute('lang','en');
      const style=el('style',`@page{size:A4;margin:15mm}
        html{font-family:system-ui,Arial,sans-serif;color:#17251a;background:#fff;font-size:11pt}
        body{margin:0 auto;max-width:190mm;padding:12px}
        h1,h2{color:#13643a;break-after:avoid;overflow-wrap:anywhere}
        h1{font-size:22pt;margin-bottom:5px} h2{font-size:15pt;margin-top:18px}
        p{line-height:1.4;overflow-wrap:anywhere}
        table{border-collapse:collapse;width:100%;table-layout:fixed} th,td{padding:6px;border-bottom:1px solid #d3ddd5;text-align:left;vertical-align:top;overflow-wrap:anywhere}
        th{width:34%;color:#13643a} tr{break-inside:avoid}
        pre{font:9pt/1.4 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;break-inside:auto;color:#17251a}
        @media print{body{padding:0;max-width:none}}`);
      doc.head.replaceChildren(style);
      doc.title='Green Bull · Saved strategy '+identity.id;
      const table=el('table'),tbody=el('tbody');
      for(const [key,value] of rows){
        const tr=el('tr'),th=el('th',key);th.setAttribute('scope','row');
        tr.append(th,el('td',value));tbody.append(tr);
      }
      table.append(tbody);
      doc.body.replaceChildren(el('p','GREEN BULL · SAVED STRATEGY CONFIGURATION'),
        el('h1',identity.name),el('h2','Saved record and reported summary'),table,
        el('p','Private configuration snapshot. Reported summary is not an independently verified complete backtest result or a revision-hash attestation.'),
        el('h2','Full saved strategy settings'),el('pre',json));
      // No network fetches, HTML interpolation, or live controls.
      popup.focus?.();popup.print();
      return true;
    }catch(e){try{popup.close();}catch(_){}throw e;}
  }
  async function openSavedStrategyDraft(item,button,copy){
    const action=copy?'Copy':'Load';
    const say=message=>{librarySelection.message=message;selectionStatus.textContent=message;};
    if(librarySelection.busy||librarySelection.mode||button.disabled||META.vault!==V||
      VLT.folder==='__trash'||!visibleItems.includes(item))return;
    if(typeof GB_DRAFT_RECOVERY!=='undefined'&&GB_DRAFT_RECOVERY){say('Resolve browser draft recovery before opening another editable draft.');return;}
    const scope=META,priorDraft=S,priorJson=JSON.stringify(S),priorActive=VLT.active;
    const origin={id:item.id,name:item.name,folder:item.folder,updated:item.updated};
    if(typeof origin.updated!=='string'||!origin.updated){say('Saved record identity unavailable. Refresh Library first.');return;}
    const prompt=copy?'Copy and edit '+origin.name+' as a new draft? This replaces the current working draft; the saved original is unchanged.':
      'Load '+origin.name+' for editing? This replaces the current working draft. The saved strategy changes only if you explicitly update it.';
    if(!confirm(prompt))return;
    let raw,activeRaw;
    try{raw=localStorage.getItem('ab_S2');activeRaw=localStorage.getItem('gb_active_id');}
    catch(_){say('Browser draft storage unavailable; current draft unchanged.');return;}
    button.disabled=true;
    try{
      const receipt=await api('/api/vault/get',{id:origin.id});
      if(META!==scope||META.vault!==V||CUR_TAB!=='pre'||S!==priorDraft||JSON.stringify(S)!==priorJson||
        VLT.active!==priorActive||!root.contains(button)||!visibleItems.includes(item)||librarySelection.busy||librarySelection.mode||
        (typeof GB_DRAFT_RECOVERY!=='undefined'&&GB_DRAFT_RECOVERY)){
        say(action+' not opened: the draft or Library changed.');return;
      }
      if(!receipt||receipt.error||receipt.deleted||receipt.id!==origin.id||receipt.name!==origin.name||
        receipt.folder!==origin.folder||receipt.updated!==origin.updated||!receipt.settings||
        typeof receipt.settings!=='object'||Array.isArray(receipt.settings)||
        !receipt.settings.general||typeof receipt.settings.general!=='object'||Array.isArray(receipt.settings.general)||
        !receipt.settings.ind||typeof receipt.settings.ind!=='object'||Array.isArray(receipt.settings.ind)||!Array.isArray(receipt.settings.cases)){
        say(action+' not opened: saved strategy receipt does not match. Refresh Library.');return;
      }
      const opened=fixSettings(JSON.parse(JSON.stringify(receipt.settings)));
      if(typeof gbDraftCompatible==='function'&&!gbDraftCompatible(opened,META.defaults)){
        say(action+' not opened: saved strategy settings cannot be restored.');return;
      }
      const candidate=JSON.stringify(opened);
      if(localStorage.getItem('ab_S2')!==raw||localStorage.getItem('gb_active_id')!==activeRaw){
        say(action+' not opened: browser draft changed in another window.');return;
      }
      // Before replacing the draft, detach the old saved identity. An active
      // ID may be attached only after the exact replacement is stored.
      localStorage.removeItem('gb_active_id');
      if(localStorage.getItem('gb_active_id')!==null)throw Error('Active pointer not cleared');
      VLT.active=null;VLT.copyOrigin=null;VLT.copyDraft=null;
      localStorage.setItem('ab_S2',candidate);
      if(localStorage.getItem('ab_S2')!==candidate)throw Error('Draft write not confirmed');
      S=opened;
      let pointerUncertain=false;
      if(copy){VLT.copyOrigin=origin;VLT.copyDraft=opened;VLT.folder=origin.folder;}
      else{
        // If another window changes either value, leave the draft detached.
        // Only attach the active ID after both storage values are confirmed.
        let attemptedPointerWrite=false;
        try{
          if(localStorage.getItem('ab_S2')===candidate&&localStorage.getItem('gb_active_id')===null){
            attemptedPointerWrite=true;
            localStorage.setItem('gb_active_id',origin.id);
            if(localStorage.getItem('gb_active_id')===origin.id&&localStorage.getItem('ab_S2')===candidate)VLT.active=origin.id;
          }
        }catch(_){}
        if(attemptedPointerWrite&&VLT.active!==origin.id){
          // Our write may have succeeded before readback failed. Do not
          // leave that pointer attached to a different draft on reload,
          // and never remove a different ID selected in another window.
          try{
            if(localStorage.getItem('gb_active_id')===origin.id){
              localStorage.removeItem('gb_active_id');
              if(localStorage.getItem('gb_active_id')===origin.id)pointerUncertain=true;
            }
          }catch(_){pointerUncertain=true;}
        }
      }
      renderBuild();showTab('build');
      $('#status').textContent=copy?'Editing a new draft from '+origin.name+'. Saved original unchanged.':
        VLT.active===origin.id?'Loaded '+origin.name+'. Saved settings unchanged until you update.':
          pointerUncertain?'Loaded a detached draft from '+origin.name+'. Browser active identity could not be cleared or verified. Update unavailable; keep this page open and resolve storage before reloading.':
          'Loaded a detached draft from '+origin.name+'. Browser active identity could not be confirmed; update unavailable.';
    }catch(_){say(action+' not confirmed. Current saved strategy is unchanged; check browser draft storage before retrying.');}
    finally{button.disabled=false;}
  }
  async function showSavedStrategy(item){
    if(librarySelection.busy||META.vault!==V||VLT.folder==='__trash'||!visibleItems.includes(item))return;
    const scope=META,identity={id:item.id,name:item.name,folder:item.folder,updated:item.updated};
    const panel=h('section',{class:'card gb-library-preview','aria-label':'Saved strategy details'});
    const status=h('div',{class:'note',role:'status','aria-live':'polite'},'Reading saved strategy…');
    const content=h('div',{class:'gb-library-preview-content'});
    const close=h('button',{class:'btn s',type:'button','aria-label':'Close saved strategy details',on:{click:()=>{
      if(previewHost.contains(panel))previewHost.replaceChildren();
    }}},'Close');
    panel.append(h('div',{class:'gb-library-preview-header'},h('h3',{},'Saved strategy: '+identity.name),close),status,content);
    previewHost.replaceChildren(panel);
    panel.scrollIntoView?.({block:'nearest'});
    const sameIdentity=r=>r&&r.id===identity.id&&r.name===identity.name&&r.folder===identity.folder&&
      typeof identity.updated==='string'&&identity.updated&&r.updated===identity.updated&&!r.deleted;
    const current=()=>META===scope&&META.vault===V&&CUR_TAB==='pre'&&root.contains(panel)&&
      previewHost.contains(panel)&&!librarySelection.mode&&VLT.folder!=='__trash'&&visibleItems.some(x=>sameIdentity(x));
    const fail=message=>{content.replaceChildren();status.textContent=message;};
    try{
      const receipt=await api('/api/vault/get',{id:identity.id});
      if(!current()){fail('Saved strategy is no longer current. Reopen it from the Library.');return;}
      const settings=receipt?.settings;
      if(!sameIdentity(receipt)||receipt.error||!settings||typeof settings!=='object'||Array.isArray(settings)||
        !settings.general||Array.isArray(settings.general)||typeof settings.general!=='object'||
        !settings.ind||Array.isArray(settings.ind)||typeof settings.ind!=='object'||!Array.isArray(settings.cases)){
        fail('Saved strategy receipt does not match the selected record or settings are unavailable. Refresh Library and reopen it.');return;
      }
      // Preserve the returned saved settings exactly, without normalizing from
      // current Builder defaults or using the unsaved draft. Legacy receipts
      // provide an updated timestamp, not an immutable revision hash.
      const json=JSON.stringify(settings,null,2),sm=receipt.summary;
      const metric=(v,fmt=String)=>typeof v==='number'&&Number.isFinite(v)?fmt(v):'Unavailable';
      const money=v=>v.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})+' INR';
      const summary=sm&&typeof sm==='object'?[
        ['Period',typeof sm.from==='string'&&typeof sm.to==='string'?sm.from+' → '+sm.to:'Unavailable'],
        ['Trades',metric(sm.n)],['Net P&L',metric(sm.net,money)],['Drawdown',metric(sm.dd,money)],
        ['Win rate',sm.n>0?metric(sm.win,v=>v+'%'):'Unavailable'],
        ['Profit factor',sm.n>0&&sm.pf>=0&&sm.pf<99&&!(sm.net===0&&sm.pf===0)?metric(sm.pf):'Unavailable']
      ]:[['Backtest summary','Unavailable']];
      const download=h('button',{type:'button',class:'btn p','aria-label':'Download saved strategy settings JSON',on:{click:()=>{
        if(!current()){fail('Saved strategy is no longer current. Reopen it from the Library.');return;}
        const safe=v=>String(v).replace(/[^A-Za-z0-9_-]+/g,'_').slice(0,80);
        let url,link;
        try{
          url=URL.createObjectURL(new Blob([json],{type:'application/json'}));
          link=h('a',{href:url,download:'gb-strategy-'+safe(identity.name)+'-'+safe(identity.id)+'.json'});
          document.body.append(link);link.click();
          status.textContent='Download requested. No strategy or Builder settings changed.';
        }catch(_){status.textContent='Download failed. Saved settings are unchanged and can still be reviewed.';}
        finally{if(link)link.remove();if(url)setTimeout(()=>URL.revokeObjectURL(url),1000);}
      }}},'Download settings JSON');
      const rows=[['Strategy ID',identity.id],['Folder',identity.folder],['Last updated',identity.updated],['Note',typeof receipt.note==='string'&&receipt.note?receipt.note:'—'],...summary];
      const print=h('button',{type:'button',class:'btn s','aria-label':'Print or save saved strategy as PDF',on:{click:()=>{
        if(!current()){fail('Saved strategy is no longer current. Reopen it from the Library.');return;}
        try{
          status.textContent=printSavedStrategy(identity,rows,json)?
            'Print dialog requested. Choose Save as PDF if available; no PDF has been confirmed saved.':
            'Print window was blocked. Allow pop-ups for this app or use Download settings JSON.';
        }catch(_){status.textContent='Unable to open print dialog. Download settings JSON is still available.';}
      }}},'Print / Save as PDF');
      if(receipt.run_id){
        const openRun=h('button',{class:'btn p',type:'button','aria-label':'Open saved backtest report'});
        openRun.textContent='Open completed backtest report';
        openRun.addEventListener('click',async()=>{
          if(openRun.disabled||!current())return;
          openRun.disabled=true;status.textContent='Opening stored report…';
          try{
            const saved=await api('/api/vault/run',{run_id:receipt.run_id});
            if(!current())return;
            const result=saved?.result;
            if(saved?.run_id!==receipt.run_id||result?.saved_run?.run_id!==receipt.run_id||
               result.saved_run.strategy_id!==identity.id||result.saved_run.snapshot_hash!==saved.snapshot_hash||
               result.report?.settings_sha256!==saved.snapshot_hash||!saved.settings||!Array.isArray(result.trades)||
               !result.stats?.all||!result.meta)throw Error('Invalid report identity');
            // Preserve the working draft. The renderer uses the recorded run settings.
            LASTRUN=JSON.stringify(saved.settings);LASTCOPYORIGIN=null;
            renderResults(result);showTab('res');
          }catch(_){if(current())status.textContent='Saved report unavailable. No backtest was rerun.';}
          finally{openRun.disabled=false;}
        });
        content.append(openRun);
      }
      content.append(h('dl',{class:'gb-library-preview-summary'},
        ...rows.flatMap(([k,v])=>[h('dt',{},k),h('dd',{},v)])),
        h('p',{class:'note'},receipt.run_id?'Completed report available above.':'Saved summary only; not a complete backtest report or revision-hash verification.'),
        h('div',{class:'gb-library-print-actions'},download,print),h('details',{},h('summary',{},'Full saved strategy settings'),h('pre',{class:'gb-library-preview-json'},json)),
        h('p',{class:'note'},'JSON contains the returned strategy configuration for manual import, not a complete backtest result or trade chart archive. Keep this private configuration file secure.'));
      status.textContent='Read-only saved settings. Builder draft and Library record are unchanged.';
    }catch(_){fail('Saved strategy unavailable. Refresh Library and reopen it.');}
  }
  function setLayout(value){
    libraryLayout=value;
    try{localStorage.setItem('gb_library_layout',value);}catch(_){}
    applyLayout();
  }
  function applyLayout(){
    box.className='gb-library-cards'+(libraryLayout==='grid'?' gb-library-grid':'');
    for(const [button,value] of [[grid,'grid'],[list,'list']]){
      const active=libraryLayout===value;button.setAttribute('aria-pressed',String(active));button.className='btn s'+(active?' p':'');
    }
  }
  applyLayout();
  function drawList() {
    previewHost.replaceChildren();
    box.innerHTML = '';
    const trash = VLT.folder === '__trash';
    let items = trash ? VLT.trashItems : V.items.filter(x => VLT.folder === 'all' || x.folder === VLT.folder);
    const qq = VLT.q.trim().toLowerCase(); if (qq) items = items.filter(x => (x.name + ' ' + (x.note || '')).toLowerCase().includes(qq));
    const key=x=>{
      if(VLT.sort==='net'||VLT.sort==='pf'){
        const metric=x.summary?.[VLT.sort];return Number.isFinite(metric)?metric:null;
      }
      return typeof x.updated==='string'&&x.updated?x.updated:null;
    };
    items=items.slice().sort((a,b)=>{
      const pinned=Number(!!b.pinned)-Number(!!a.pinned);if(pinned)return pinned;
      const av=key(a),bv=key(b);if(av===null||bv===null)return av===bv?0:av===null?1:-1;
      return av<bv?1:av>bv?-1:0;
    });
    visibleItems=trash?[]:items;updateSelectionActions();
    if(!items.length)box.append(h('div',{class:'note'},qq?'No matching strategies':trash?'Trash is empty':'No strategies in this folder'));
    items.forEach(it => {
      const sm = it.summary;
      const card=h('div',{class:'card gb-library-card'+(librarySelection.mode&&librarySelection.ids.has(it.id)?' gb-library-selected':''),style:it.id===VLT.active?'border-color:var(--neon,#26c281)':''});
      const b = h('div', {class: 'body'});
      const selectedInput=!trash&&librarySelection.mode?h('input',{type:'checkbox','aria-label':'Select strategy '+it.name,checked:librarySelection.ids.has(it.id)}):null;
      selectedInput?.addEventListener('change',()=>{
        if(librarySelection.busy||!librarySelection.mode)return;
        if(selectedInput.checked)librarySelection.ids.add(it.id);else librarySelection.ids.delete(it.id);
        card.className='card gb-library-card'+(selectedInput.checked?' gb-library-selected':'');updateSelectionActions();
      });
      b.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px;align-items:center'},
        trash ? h('span', {}, '🗑') : librarySelection.mode?selectedInput:h('button', {class: 'btn s', style: 'padding:2px 8px;color:' + (it.pinned ? '#f5c542' : '#7d889b'), on: {click: async () => { const r = await api('/api/vault/pin', {id: it.id, on: !it.pinned}); META.vault = r; renderPresets(); }}}, it.pinned ? '★' : '☆'),
        h('b', {style: 'flex:1'}, it.name), h('span', {class: 'pill'}, it.folder)));
      const metric=(value,format=String)=>Number.isFinite(value)?format(value):'Unavailable';
      b.append(h('div',{class:'note',style:'flex:1 1 100%;margin:0'},sm?
        'Trades '+metric(sm.n)+' | Net '+metric(sm.net,inr)+' | PF '+metric(sm.pf)+' | Win '+metric(sm.win,v=>v+'%')+' | DD '+metric(sm.dd,inr):
        'Backtest summary unavailable',it.note?' — '+it.note:''));
      const row = h('div', {style: 'flex:1 1 100%;display:flex;gap:6px;flex-wrap:wrap'});
      if (trash) {
        row.append(h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/vault/restore', {id: it.id}); META.vault = r; const t = await api('/api/vault/trash_list', {}); VLT.trashItems = t.items || []; renderPresets(); }}}, '↩ ফিরিয়ে আনুন'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + it.name + '" স্থায়ীভাবে মুছবেন? আর ফেরানো যাবে না।')) return; await api('/api/vault/purge', {id: it.id}); const r = await api('/api/vault/list', {}); META.vault = r; const t = await api('/api/vault/trash_list', {}); VLT.trashItems = t.items || []; renderPresets(); }}}, '✕ স্থায়ী মুছুন'));
      } else if(!librarySelection.mode) {
        if(typeof paperRevisionOptions==='function'){
          const revisions=paperRevisionOptions([it],META?.info?.inst);
          if(revisions.length){
            const pick=h('select',{'aria-label':'Paper revision '+it.name},
              h('option',{value:''},'Choose saved revision'),
              revisions.map(r=>h('option',{value:r.key},r.name+' · '+r.snapshot_hash.slice(0,12))));
            pick.value='';
            const paper=h('button',{class:'btn s',type:'button',disabled:true,'aria-label':'Select for Paper '+it.name,on:{click:()=>{
              const choice=revisions.find(r=>r.key===pick.value);
              if(choice&&META.vault===V&&visibleItems.includes(it))paperOpenRevision(choice);
            }}},'Select for Paper');
            pick.addEventListener('change',()=>{paper.disabled=!revisions.some(r=>r.key===pick.value);});
            row.append(pick,paper);
          }else row.append(h('span',{class:'note'},'Paper: save a new revision for this instrument.'));
        }
        const copyEdit=h('button',{class:'btn p s',type:'button','aria-label':'Copy and edit strategy '+it.name,on:{click:()=>openSavedStrategyDraft(it,copyEdit,true)}},'Copy & Edit');
        const load=h('button',{class:'btn p s',type:'button','aria-label':'Load strategy '+it.name,on:{click:()=>openSavedStrategyDraft(it,load,false)}},'লোড');
        row.append(copyEdit,h('button',{class:'btn s',type:'button','aria-label':'Show strategy '+it.name,on:{click:()=>showSavedStrategy(it)}},'Show Strategy'),load,
          h('button',{class:'btn s',type:'button','aria-label':'Move strategy '+it.name,disabled:librarySelection.busy||librarySelection.refreshRequired,on:{click:()=>{
            // Use exactly the same confirmed move and readback flow as a bulk
            // selection; the old free-text prompt bypassed receipt verification.
            if(librarySelection.busy||librarySelection.refreshRequired||librarySelection.mode||
              librarySelection.scope!==META||META.vault!==V||VLT.folder==='__trash'||!visibleItems.includes(it))return;
            librarySelection.mode=true;librarySelection.ids=new Set([it.id]);librarySelection.destination='';
            librarySelection.message='Choose the destination folder for '+it.name+'.';
            drawList();
          }}},'Move'),
          h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/vault/duplicate', {id: it.id}); META.vault = r; renderPresets(); }}}, '⎘ কপি'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + it.name + '" ট্র্যাশে পাঠাবেন? (পরে ফিরিয়ে আনা যাবে)')) return; const r = await api('/api/vault/delete', {id: it.id}); if (it.id === VLT.active) setActive(null); META.vault = r; renderPresets(); }}}, '🗑 মুছুন'));
      }
      b.append(row); card.append(b); box.append(card);
    });
  }
  drawList();
  root.append(h('div', {class: 'note'}, '📂 ভল্ট ফোল্ডার (ব্যাকআপ নিতে এটা কপি করুন): ', h('code', {}, V.dir || META.vault_dir || ''), ' — কোড আপডেট/git pull-এ এটা মোছে না।'));
  /* --- নমুনা টেমপ্লেট --- */
  const tb = h('div', {class: 'card'}, h('summary', {style: 'padding:11px 12px;font-weight:600;display:block'}, 'নমুনা টেমপ্লেট (শুধু উদাহরণ, নিজের মতো বদলান)')), tbd = h('div', {class: 'body'});
  Object.keys(META.presets.builtin).forEach(k => tbd.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:6px;align-items:center'}, h('span', {style: 'flex:1'}, k), h('button', {class: 'btn s', on: {click: () => { S = fixSettings(META.presets.builtin[k]); persist(); setActive(null); renderBuild(); showTab('build'); }}}, 'লোড'))));
  tb.append(tbd); root.append(tb);
  const ta = h('textarea', {rows: 6, placeholder: 'এখানে JSON পেস্ট করে Import করুন', style: 'font-family:monospace;font-size:11px'});
  root.append(h('div', {class: 'card'}, h('div', {class: 'body', style: 'padding-top:12px'}, ta,
    h('button', {class: 'btn s', on: {click: () => { ta.value = JSON.stringify(S, null, 1); }}}, 'Export (বর্তমান সেটিং)'),
    h('button',{class:'btn s',type:'button','aria-label':'Import settings as new draft',on:{click:()=>{
      if(librarySelection.busy||librarySelection.mode||META.vault!==V||CUR_TAB!=='pre'||!root.contains(ta))return;
      const say=message=>{librarySelection.message=message;selectionStatus.textContent=message;};
      if(typeof GB_DRAFT_RECOVERY!=='undefined'&&GB_DRAFT_RECOVERY){say('Resolve browser draft recovery before importing settings.');return;}
      const scope=META,priorDraft=S,priorJson=JSON.stringify(S),priorActive=VLT.active;
      let imported,candidate,raw,activeRaw;
      try{
        const parsed=JSON.parse(ta.value),object=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
        if(!object(parsed)||!['general','ind','cases'].some(k=>Object.hasOwn(parsed,k))||
          ['general','ind'].some(k=>Object.hasOwn(parsed,k)&&!object(parsed[k]))||
          (Object.hasOwn(parsed,'cases')&&(!Array.isArray(parsed.cases)||parsed.cases.some(c=>!object(c)||
            ['entry','exit'].some(k=>Object.hasOwn(c,k)&&(!Array.isArray(c[k])||c[k].some(v=>!object(v))))))))
          throw Error('Invalid settings shape');
        if(typeof gbDraftCompatible==='function'&&(!gbDraftCompatible(parsed,META.defaults)||
          (parsed.cases||[]).some(c=>!gbDraftCompatible(c,META.case)||
            ['entry','exit'].some(k=>(c[k]||[]).some(v=>!gbDraftCompatible(v,META.slot))))))
          throw Error('Invalid settings type');
        imported=fixSettings(parsed);
        candidate=JSON.stringify(imported);
      }catch(_){say('Import not opened: invalid strategy JSON. Current draft unchanged.');return;}
      try{raw=localStorage.getItem('ab_S2');activeRaw=localStorage.getItem('gb_active_id');}
      catch(_){say('Browser draft storage unavailable; current draft unchanged.');return;}
      if(!confirm('Import as a new working draft? This replaces the current draft without updating any saved strategy.'))return;
      try{
        if(META!==scope||META.vault!==V||CUR_TAB!=='pre'||!root.contains(ta)||S!==priorDraft||JSON.stringify(S)!==priorJson||
          VLT.active!==priorActive||librarySelection.busy||librarySelection.mode||
          (typeof GB_DRAFT_RECOVERY!=='undefined'&&GB_DRAFT_RECOVERY)||
          localStorage.getItem('ab_S2')!==raw||localStorage.getItem('gb_active_id')!==activeRaw){
          say('Import not opened: the working draft or Library changed.');return;
        }
        // An imported configuration is a new draft, not an edit of the
        // previously selected Library record. Clear identity before writing.
        localStorage.removeItem('gb_active_id');
        if(localStorage.getItem('gb_active_id')!==null)throw Error('Active pointer not cleared');
        VLT.active=null;VLT.copyOrigin=null;VLT.copyDraft=null;
        localStorage.setItem('ab_S2',candidate);
        if(localStorage.getItem('ab_S2')!==candidate||localStorage.getItem('gb_active_id')!==null)throw Error('Draft write not confirmed');
        S=imported;renderBuild();showTab('build');
        $('#status').textContent='Imported new draft. Saved strategies unchanged.';
      }catch(_){say('Import not confirmed. Saved strategies unchanged; keep this page open and resolve browser draft storage before retrying or reloading.');}
    }}},'Import'),
    h('button', {class: 'btn d s', on: {click: () => { if (confirm('সব সেটিং ডিফল্টে ফেরাবেন?')) { S = fixSettings(META.defaults); persist(); setActive(null); renderBuild(); showTab('build'); } }}}, 'ডিফল্টে ফেরান'))));
  lockLibraryMoveControls(root);
}



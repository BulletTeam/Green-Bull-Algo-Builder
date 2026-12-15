/* ---------- আংশিক প্রফিট বুকিং (T1/T2) ---------- */
function lotPlan(L, tg) {
  if (L < 2) return null;
  let left = L - 1; const parts = [];
  const spec = [['T1', tg.t1.qty]].concat(tg.t2.on ? [['T2', tg.t2.qty]] : []);
  spec.forEach(([tag, q]) => { if (left <= 0) return; const n = Math.max(1, Math.min(Math.floor(L * q / 100 + 0.4999), left)); parts.push([tag, n]); left -= n; });
  return {parts, runner: L - parts.reduce((a, x) => a + x[1], 0)};
}
function tgBlock(c, p, L=S.general.lots) {
  const tg = c.tg, box = h('div', {class: 'tgbox'});
  box.append(h('div', {class: 'tgh'}, '🎯 আংশিক প্রফিট বুকিং (Scale-out)'));
  box.append(FC('চালু: Target ছুঁলে কিছু লট বেচে SL সরান', chkCtl(p + '.tg.on', () => renderBuild())));
  if (!tg.on) { box.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'যেমন ২ লটে T1-এ ১ লট বেচে SL এন্ট্রিতে আনলে ঝুঁকিহীন রানার বাকি থাকে। লট কমপক্ষে ২ লাগবে।')); return [box]; }
  box.append(F('টার্গেটের একক', selCtl(p + '.tg.unit', [['pct', '% প্রিমিয়াম'], ['pts', 'পয়েন্ট ₹'], ['rr', 'RR × SL']], () => renderBuild())));
  box.append(F('Target 1 মান', numCtl(p + '.tg.t1.val', c.name + ' T1', 1)), F('T1-এ কত % লট বেচবেন', numCtl(p + '.tg.t1.qty', c.name + ' T1 লট%', 5)));
  box.append(F('T1 ছুঁলে SL কোথায় যাবে?', selCtl(p + '.tg.a1.mode', [['none', 'সরবে না'], ['be', 'এন্ট্রিতে (ব্রেকইভেন)'], ['lock', 'এন্ট্রির ওপরে লাভ লক']], () => renderBuild())));
  if (tg.a1.mode === 'lock') box.append(F('লক লাভ % (এন্ট্রির)', numCtl(p + '.tg.a1.val', c.name + ' লক%', 1)));
  box.append(FC('Target 2-ও ব্যবহার করুন', chkCtl(p + '.tg.t2.on', () => renderBuild())));
  if (tg.t2.on) {
    box.append(F('Target 2 মান (T1-এর চেয়ে বড়)', numCtl(p + '.tg.t2.val', c.name + ' T2', 1)), F('T2-তে কত % লট বেচবেন', numCtl(p + '.tg.t2.qty', c.name + ' T2 লট%', 5)));
    box.append(F('T2 ছুঁলে SL কোথায় যাবে?', selCtl(p + '.tg.a2.mode', [['none', 'সরবে না'], ['t1', 'T1-এর দামে'], ['be', 'এন্ট্রিতে']])));
  }
  const plan = lotPlan(L, tg), lp = h('div', {class: 'lotplan'});
  if (!plan) lp.append(h('div', {class: 'warn', style: 'flex:1 1 100%;margin:0'}, 'এখন লট ' + L + ' — ভাগ করা যায় না, তাই বুকিং কাজ করবে না। "লট সংখ্যা" কমপক্ষে ২ দিন।'));
  else {
    lp.append('লট ' + L + ' →');
    plan.parts.forEach(([tag, n]) => lp.append(h('span', {class: 'lp ' + tag.toLowerCase()}, tag + ': ' + n + ' লট')));
    lp.append(h('span', {class: 'lp rn'}, 'রানার: ' + plan.runner + ' লট'));
    lp.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:2px 0 0'}, 'রানার বাকি লট শেষ টার্গেট / SL / ট্রেইলিং / সিগন্যাল এক্সিট / টাইম স্টপে বেরোয়। প্রতিটি আংশিক বিক্রিতে ব্রোকারেজ আলাদা ধরা হয়। লট পূর্ণসংখ্যায় ভাগ হয়, তাই % আনুমানিক।'));
  }
  box.append(lp);
  return [box];
}

/* ---------- বিল্ড ট্যাব ---------- */
const OPEN = (() => { try { return JSON.parse(sessionStorage.getItem('ab_open') || '{}'); } catch (e) { return {}; } })();
function dtl(key, def, ...kids) {
  const e = h('details', {class: key.startsWith('case') ? 'card case' : 'card', open: key in OPEN ? OPEN[key] : def}, ...kids);
  e.addEventListener('toggle', () => { OPEN[key] = e.open; try { sessionStorage.setItem('ab_open', JSON.stringify(OPEN)); } catch (_) {} });
  return e;
}
// The historical subject is independent of the active options workspace.
const mappedDraft = {asset:'EQUITY', segment:'NSE_EQ', security_id:'', interval:'15', day:''};
function mappedSessionPanel() {
  const segments = {EQUITY:['NSE_EQ','BSE_EQ'], INDEX:['IDX_I'], FUTIDX:['NSE_FNO','BSE_FNO'],
    FUTSTK:['NSE_FNO','BSE_FNO'], OPTIDX:['NSE_FNO','BSE_FNO'], OPTSTK:['NSE_FNO','BSE_FNO']};
  const labels = {EQUITY:'Equity', INDEX:'Index', FUTIDX:'Index future', FUTSTK:'Stock future',
    OPTIDX:'Index option', OPTSTK:'Stock option'};
  const binding = S.general.mapped_series;
  if (binding) Object.assign(mappedDraft,{asset:binding.instrument,segment:binding.segment,
    security_id:binding.security_id,interval:String(binding.interval)});
  const output = h('div',{class:'note',role:'status',style:'flex:1 1 100%'});
  const subject = h('select',{'aria-label':'Instrument',disabled:!!binding}, ...Object.entries(labels).map(([k,v]) =>
    h('option',{value:k,selected:mappedDraft.asset===k},v)));
  const exchange = h('select',{'aria-label':'Segment',disabled:!!binding});
  function exchanges() {
    exchange.replaceChildren(...segments[subject.value].map(k =>
      h('option',{value:k,selected:k===mappedDraft.segment},k)));
    mappedDraft.segment = exchange.value;
  }
  exchanges();
  const security = h('input',{type:'text',disabled:!!binding,inputmode:'numeric',maxlength:20,value:mappedDraft.security_id});
  const date = h('input',{type:'date',value:mappedDraft.day});
  const interval = h('select',{'aria-label':'Source candle interval',disabled:!!binding}, ...[1,5,15,25].map(n =>
    h('option',{value:n,selected:String(n)===mappedDraft.interval},n+' min')));
  subject.onchange = () => { mappedDraft.asset=subject.value; exchanges(); };
  let revision = 0;
  const button = h('button',{class:'btn g',type:'button'},'Review draft conditions');
  const body = h('div',{class:'body'},F('Instrument',subject),F('Segment',exchange),
    F('Dhan security ID',security),F('Source candle interval',interval),F('Historical date (IST)',date),
    button,output,h('div',{class:'note'},'Uses the selected instrument’s historical candles for entry and exit conditions. Counts are signal observations. Position sizing and simulated fills are outside this review.'));
  if (binding) body.append(h('button',{type:'button',class:'btn s',on:{click:()=>{
    delete S.general.mapped_series; setActive(null); persist(); renderBuild();
  }}},'Detach instrument from draft'));
  body.addEventListener('input', () => {
    Object.assign(mappedDraft,{security_id:security.value,day:date.value,interval:interval.value,segment:exchange.value});
    revision++; output.replaceChildren(); button.disabled=false;
  });
  button.onclick = async () => {
    if (!/^[0-9]{1,20}$/.test(security.value) || !date.value) {
      output.textContent='Enter a security ID and historical date.'; return;
    }
    const version=++revision, snapshot=JSON.stringify(S);
    button.disabled=true; output.textContent='Reading historical session…';
    try {
      const r=await api('/api/strategy/mapped-session',{instrument:subject.value,segment:exchange.value,
        security_id:security.value,interval:Number(interval.value),day:date.value,settings:JSON.parse(snapshot)});
      if (version!==revision) return;
      if (snapshot!==JSON.stringify(S)) { output.textContent='Draft changed. Review again.'; return; }
      if (r.error) throw new Error(r.error);
      if (r.state!=='reviewed') { output.textContent=r.state.replaceAll('_',' '); return; }
      output.replaceChildren(h('b',{},r.instrument+' · '+r.segment+' '+r.security_id+' · '+r.day+' IST'),
        h('div',{},r.bars+' historical candles · Dhan · '+r.interval+' min'));
      if (!binding) output.append(h('button',{type:'button',class:'btn g',on:{click:()=>{
        if (snapshot!==JSON.stringify(S)) { output.textContent='Draft changed. Review again.'; return; }
        S.general.mapped_series=r.binding; setActive(null); persist(); renderBuild();
      }}},'Bind this instrument to draft'));
      if (!r.cases.length) output.append(h('div',{},'No enabled cases.'));
      for (const c of r.cases) {
        output.append(h('b',{},c.name));
        for (const part of ['entry','exit']) {
          const state=c[part+'_state'];
          output.append(h('div',{},part+' · '+(state==='evaluated' ?
            c[part+'_matches']+' matches / '+c[part+'_unknown']+' unknown' : state.replaceAll('_',' '))));
          if (c[part+'_times']?.length) output.append(h('div',{},c[part+'_times'].join(', ')));
        }
      }
    } catch (err) { if (version===revision) output.textContent=err.message; }
    finally { if (version===revision) button.disabled=false; }
  };
  const title = binding ? 'Bound instrument · '+binding.instrument+' · '+binding.segment+' '+binding.security_id :
    'Historical instrument rule review';
  return dtl('mapped-session', !!binding, h('summary',{},title), body);
}
// One settings card per indicator family, even when several outputs are used.
const GB_INDICATOR_SETTINGS = [
  ...['ma1','ma2','ma3'].map((key,i)=>[key,'Moving Average '+(i+1),[key],
    [['type','টাইপ','ma'],['len','Length',1],['tf','Timeframe','tf'],['src','Source','price']]]),
  ['rsi','RSI',['rsi'],[['len','Length',1],['tf','Timeframe','tf'],['src','Source','price']]],
  ['adx','ADX / DI',['adx','dip','dim'],[['len','DI Length',1],['smooth','Smoothing',1],['tf','Timeframe','tf']]],
  ['atr','ATR',['atr','bodyatr'],[['len','Length',1],['tf','Timeframe','tf']]],
  ...['st1','st2'].map((key,i)=>[key,'Supertrend '+(i+1),[key,key+'dir'],
    [['len','Length',1],['mult','Multiplier',0.5],['tf','Timeframe','tf']]]),
  ['macd','MACD',['macd_l','macd_s','macd_h'],[['fast','Fast',1],['slow','Slow',1],['sig','Signal',1],['tf','Timeframe','tf']]],
  ['bb','Bollinger Bands',['bbup','bbmid','bblow','bbw'],
    [['len','Length',1],['mult','Multiplier',0.1],['tf','Timeframe','tf'],['src','Source','price']]],
  ['orb','Opening Range Breakout (ORB)',['orbh','orbl','orbm','orbr'],[['mins','ORB সময় (মিনিট)',5]]],
  ['vol','Volume SMA / Relative Volume',['volsma','rvol'],[['len','Volume SMA Length',1]]],
  ['don','Donchian Range',['donhi','donlo'],[['n','Highest/Lowest N',1]]],
  ['vwap','VWAP',['vwap'],[]],
  ['pivot','Pivot Points',['pivp','r1','r2','r3','s1','s2','s3'],[]],
  ['cpr','CPR',['cprt','cprb','cprw'],[]],
  ['swing','Swing High / Low',['swh','swl'],[]],
  ['structure','BOS / CHoCH',['bos','choch'],[]],
  ['fvg','Fair Value Gap (FVG)',['fvgb','fvgs'],[]],
  ['insb','Inside Bar',['insb'],[]], ['nr7','NR7',['nr7'],[]], ['vrpz','VRP Z-score',['vrpz'],[]],
];
function gbStrategyIndicatorSelection(draft,catalog=GB_INDICATOR_SETTINGS){
  const bySource = new Map(catalog.flatMap(([id,,sources])=>sources.map(source=>[source,id])));
  const valid = new Set(catalog.map(([id])=>id));
  const manual = new Set((Array.isArray(draft.general?.indicator_selection)?
    draft.general.indicator_selection:[]).filter(id=>valid.has(id)));
  const used = new Set();
  for(const c of draft.cases||[]) for(const rules of [c.entry,c.exit]){
    for(const rule of rules||[]){
      if(!rule.on)continue;
      const operands=rule.op==='rising'||rule.op==='falling'?[rule.l]:[rule.l,rule.r];
      for(const operand of operands){
        const id=bySource.get(operand); if(id)used.add(id);
      }
    }
  }
  return {manual,used,selected:new Set([...manual,...used])};
}
// Price, clock and candle fields are signals, not entries in the indicator catalogue.
const GB_BASE_RULE_SOURCES = [
  'open','high','low','close','hl2','hlc3','ohlc4','body','bodyp','rng',
  'uw','lw','uwp','lwp','cdir','volume','minsopen','dayo','dayh','dayl','pdh','pdl','pdc','gap',
];
function gbAllowedRuleSources(draft,current,noNumber,catalog=GB_INDICATOR_SETTINGS){
  const {selected}=gbStrategyIndicatorSelection(draft,catalog);
  const allowed=new Set(GB_BASE_RULE_SOURCES);
  if(!noNumber)allowed.add('number');
  for(const [id,,sources] of catalog)if(selected.has(id))for(const source of sources)allowed.add(source);
  // Never erase an operand in a retained revision, even in a disabled rule.
  if(current&&!(noNumber&&current==='number'))allowed.add(current);
  return allowed;
}
let gbVisibleRuleSources=new Set();
function gbFillRuleSources(select,path,noNumber){
  const value=getp(path);
  const groups=new Map();
  for(const [id,label,group] of [...META.sources,...gbInstanceRuleOptions(S)]){
    if((noNumber&&id==='number')||(id!==value&&!gbVisibleRuleSources.has(id)&&group!=='বাছা ইন্ডিকেটর'))continue;
    if(!groups.has(group))groups.set(group,h('optgroup',{label:group}));
    groups.get(group).append(h('option',{value:id},label));
  }
  select.replaceChildren(...groups.values());
  select.value=value;
}
function gbRefreshRuleSources(changed,force=false){
  const next=gbAllowedRuleSources(S,null,false);
  const different=next.size!==gbVisibleRuleSources.size||[...next].some(id=>!gbVisibleRuleSources.has(id));
  gbVisibleRuleSources=next;
  const controls=different||force?document.querySelectorAll('#t-build select[data-builder-rule]'):changed?[changed]:[];
  for(const control of controls){
    gbFillRuleSources(control,control.dataset.builderRule,control.dataset.noNumber==='true');
  }
}
let gbRefreshIndicatorSettings=()=>{};
const GB_INSTANCE_CAP=128;
const GB_INSTANCE_MENU=GB_INDICATOR_SETTINGS.filter(([id])=>!['ma1','ma2','ma3','st2'].includes(id))
  .map(([family,title])=>({family,title}));
for(const [type] of MATYPES)GB_INSTANCE_MENU.push({family:'ma1',type,title:type.toUpperCase()});
function gbInstanceRows(draft){
  return Array.isArray(draft.ind?.instances)?draft.ind.instances:[];
}
function gbInstanceTitle(item,spec){
  const name=item.family==='ma1'?String(item.params.type).toUpperCase():
    item.family==='st1'?'Supertrend':spec[1];
  return name+' #'+item.ordinal;
}
function gbInstanceRuleOptions(draft){
  const aliases=[];
  const labels=new Map(META.sources.map(([id,label])=>[id,label]));
  for(const item of gbInstanceRows(draft)){
    const spec=GB_INDICATOR_SETTINGS.find(([id])=>id===item.family);
    if(!spec)continue;
    const title=gbInstanceTitle(item,spec);
    for(const output of spec[2]){
      const label=spec[2].length===1?title:title+' · '+(labels.get(output)||output);
      aliases.push([item.id+':'+output,label,'বাছা ইন্ডিকেটর']);
    }
  }
  return aliases;
}
function gbStrategyIndicatorPanel(){
  const draft=S;
  const search=h('input',{type:'search',placeholder:'RSI, EMA, MACD…','aria-label':'Search indicators',
    'aria-controls':'gbIndicatorSearchResults'});
  const results=h('div',{id:'gbIndicatorSearchResults',hidden:true},h('div',{class:'body'}));
  const resultList=results.firstElementChild;
  const cards=h('div',{class:'body','data-indicator-cards':''});
  const notice=h('p',{role:'status',class:'note'});
  const labels=new Map(META.sources.map(([id,label])=>[id,label]));
  const catalog=GB_INDICATOR_SETTINGS.filter(([, ,sources])=>sources.some(id=>labels.has(id)));
  const specs=new Map(catalog.map(spec=>[spec[0],spec]));
  const menu=GB_INSTANCE_MENU.filter(({family})=>specs.has(family)&&
    (!catalog.find(([id])=>id===family)[3].length||Object.hasOwn(draft.ind,family)))
    .map(x=>x.family==='st1'?{...x,title:'Supertrend'}:x);
  for(const [id,,,fields] of catalog)for(const [key,label,kind] of fields)
    if(typeof kind==='number')SW.push({path:'ind.'+id+'.'+key,label:label+' ['+id.toUpperCase()+']'});
  function fieldsOn(card,id,fields,prefix,isInstance){
    for(const [key,label,kind] of fields){
      const path=prefix+'.'+key;
      const ctrl=typeof kind==='number'?numCtl(path,label,kind,true):
        selCtl(path,{ma:MATYPES,tf:TFS,price:PSRC}[kind],isInstance&&kind==='ma'?()=>{
          paint();gbRefreshRuleSources(null,true);
        }:null,kind==='tf');
      card.append(F(label,ctrl));
    }
    if(!fields.length)card.append(h('div',{class:'note'},'এই ইন্ডিকেটরের আলাদা প্যারামিটার নেই।'));
  }
  function usedInstance(id){
    return draft.cases.some(c=>[c.entry,c.exit].some(rows=>(rows||[]).some(r=>
      [r.l,r.r].some(key=>typeof key==='string'&&key.startsWith(id+':')))));
  }
  function paint(){
    if(draft!==S)return;
    const {manual,used,selected}=gbStrategyIndicatorSelection(draft,catalog);
    cards.replaceChildren();
    gbInstanceRows(draft).forEach((item,index)=>{
      const spec=specs.get(item.family);
      if(!spec)return;
      const [id,, ,fields]=spec,title=gbInstanceTitle(item,spec);
      const inRule=usedInstance(item.id);
      const card=h('section',{class:'ind','data-indicator':id,'data-indicator-instance':item.id},
        h('b',{},title),h('div',{class:'note'},inRule?'শর্তে ব্যবহৃত':'শর্তে যোগ করার জন্য বাছা'));
      fieldsOn(card,id,fields,'ind.instances.'+index+'.params',true);
      if(!inRule)card.append(h('button',{type:'button',class:'btn s','aria-label':'Remove '+title,on:{click:()=>{
        if(draft!==S||usedInstance(item.id))return;
        draft.ind.instances=gbInstanceRows(draft).filter(row=>row.id!==item.id);
        if(!draft.ind.instances.length)delete draft.ind.instances;
        persist();paint();gbRefreshRuleSources(null,true);search.focus();
      }}},'সরান'));
      cards.append(card);
    });
    // Legacy strategies retain their original source IDs and parameter slots.
    for(const [id,title,,fields] of catalog){
      if(!selected.has(id))continue;
      const card=h('section',{class:'ind','data-indicator':id},h('b',{},title),
        h('div',{class:'note'},used.has(id)?'পুরোনো শর্তে ব্যবহৃত':'আগে বাছা'));
      fieldsOn(card,id,fields,'ind.'+id,false);
      if(manual.has(id)&&!used.has(id))card.append(h('button',{type:'button',class:'btn s',
        'aria-label':'Remove '+title,on:{click:()=>{
          if(draft!==S||gbStrategyIndicatorSelection(draft,catalog).used.has(id))return;
          const chosen=gbStrategyIndicatorSelection(draft,catalog).manual;
          chosen.delete(id);if(chosen.size)draft.general.indicator_selection=[...chosen];
          else delete draft.general.indicator_selection;
          persist();paint();gbRefreshRuleSources();search.focus();
        }}},'সরান'));
      cards.append(card);
    }
    if(!cards.childElementCount)cards.append(h('p',{class:'note'},'সার্চ থেকে ইন্ডিকেটর যোগ করো।'));
    notice.textContent=(gbInstanceRows(draft).length+selected.size)+'টি ইন্ডিকেটর বাছা আছে।';
  }
  function add(choice){
    if(draft!==S||!choice)return;
    const rows=gbInstanceRows(draft);
    if(rows.length>=GB_INSTANCE_CAP){notice.textContent='এই স্ট্র্যাটেজিতে সর্বোচ্চ '+GB_INSTANCE_CAP+'টি ইন্ডিকেটর কপি।';return;}
    const ordinal=Math.max(0,...rows.map(row=>row.ordinal))+1;
    if(ordinal>100000){notice.textContent='আর ইন্ডিকেটর নম্বর খালি নেই।';return;}
    const params=structuredClone((META.defaults?.ind||{})[choice.family]||{});
    if(choice.type)params.type=choice.type;
    const id='i'+crypto.randomUUID().replaceAll('-','');
    if(rows.some(row=>row.id===id))return;
    draft.ind.instances=[...rows,{id,family:choice.family,ordinal,params}];
    persist();paint();gbRefreshRuleSources(null,true);
  }
  function matches(){
    const term=search.value.trim().toLowerCase();
    if(!term)return [];
    return menu.filter(({family,title,type})=>[title,family,type||'',...specs.get(family)[2].map(k=>labels.get(k)||k)]
      .some(x=>x.toLowerCase().includes(term))).slice(0,12);
  }
  function showMatches(){
    const term=search.value.trim();
    const choices=matches();
    results.hidden=!term;
    resultList.replaceChildren();
    for(const choice of choices)resultList.append(h('button',{type:'button',class:'btn s',
      'aria-label':'Add '+choice.title,on:{click:()=>{add(choice);search.focus();}}},'＋ '+choice.title));
    if(term&&!choices.length)resultList.append(h('div',{class:'note'},'কোনো ইন্ডিকেটর মেলেনি।'));
  }
  search.addEventListener('input',showMatches);
  search.addEventListener('keydown',event=>{
    if(event.key==='Enter'){event.preventDefault();add(matches()[0]);}
    if(event.key==='Escape'){event.preventDefault();search.value='';showMatches();}
  });
  gbRefreshIndicatorSettings=paint;
  paint();
  return dtl('ind',false,h('summary',{},'③ ইন্ডিকেটর সেটিংস'),
    h('div',{class:'body'},F('ইন্ডিকেটর খুঁজে যোগ করো',search),notice),results,cards);
}

function renderBuild() {
  SW = [];
  gbVisibleRuleSources=gbAllowedRuleSources(S,null,false);
  const root = $('#t-build');
  root.innerHTML = '';
  const G = (k, l, st) => F(l, numCtl('general.' + k, l, st));

  root.append(h('div', {class: 'card'}, h('div', {class: 'body'},
    h('b', {}, 'Strategy Workspace'),
    S.general.mapped_series ? h('button',{class:'btn p',on:{click:()=>showTab('pre')}},'Save in private Builder Vault') :
      h('button',{class:'btn p',on:{click:()=>sendToSecureLibrary()}},'Save to Secure Library'),
    h('button', {id:'strategy_payoff', class:'btn g', disabled:!S.cases.length || !!S.general.mapped_series, on:{click:()=>openPayoff(Math.max(0,S.cases.findIndex(c=>c.on)))}}, 'Payoff & Risk'),
    h('div', {class:'note', style:'flex:1 1 100%'}, 'Single BUY/SELL বা multi-leg case বেছে hypothetical payoff দেখুন। Historical preview; live expiry/quote নয়।'))));
  if (document.body.dataset.privateBuilder) root.append(mappedSessionPanel());
  root.append(dtl('gen', true, h('summary', {}, '① সাধারণ সেটিংস'),
    h('div', {class: 'body'},
      META.datasets ? F('ইনডেক্স (কোন ডেটায় ব্যাকটেস্ট)', h('select', {on: {change: async ev => { ev.target.disabled = true; const ok = await loadDS(ev.target.value); if (!ok) renderBuild(); }}}, ...META.datasets.map(d => h('option', {value: d.inst, selected: d.inst === META.info.inst}, d.name + (d.contracts ? '' : ' (অপশন নেই)'))))) : null,
      F('সিগন্যাল কোন চার্টে?', selCtl('general.chart', [['spot', 'স্পট (' + INAME() + ' ইনডেক্স)'], ['prem', 'প্রিমিয়াম (অপশনের নিজের চার্ট)']], () => renderBuild())),
      F('চার্ট টাইমফ্রেম', selCtl('general.tf', CTFS, null, true)),
      F('লট সংখ্যা', numCtl('general.lots', 'লট সংখ্যা', 1)),
      F('সাইজিং মোড', selCtl('general.size_mode', [['fixed', 'ফিক্সড লট'], ['compound', 'কম্পাউন্ডিং (মূলধন বাড়লে লট বাড়ে)'], ['risk', 'মূলধনের % ঝুঁকি (SL ধরে লট)']])),
      F('ঝুঁকি % প্রতি ট্রেড (risk মোডে)', numCtl('general.risk_pct', 'ঝুঁকি %', 0.25)),
      F('সর্বোচ্চ লট (কম্পাউন্ড/risk মোডে)', numCtl('general.max_lots', 'সর্বোচ্চ লট', 1)),
      F('মূলধন ₹ (DD% এর জন্য)', numCtl('general.capital', 'মূলধন', 1000, true)),
      F('ডেটা শুরু (YYYY-MM-DD)', txtCtl('general.from', 'খালি = সব')),
      F('ডেটা শেষ', txtCtl('general.to', 'খালি = সব')),
      F('Train/Test ভাগ (ঐচ্ছিক)', selCtl('general.split', [[0,'বন্ধ — পুরো ডেটায় ফাইনাল'],[50,'50 / 50'],[60,'60 / 40'],[70,'70 / 30'],[80,'80 / 20']], null, true)),
      F('এন্ট্রি শুরু (HH:MM)', txtCtl('general.win_from')),
      F('এন্ট্রি শেষ', txtCtl('general.win_to')),
      F('স্কয়ার-অফ', txtCtl('general.sqoff')),
      G('max_trades', 'দিনে সর্বোচ্চ ট্রেড', 1),
      G('day_loss', 'দৈনিক লস লিমিট ₹ (0=বন্ধ)', 100),
      G('day_profit', 'দৈনিক প্রফিট লিমিট ₹ (0=বন্ধ)', 100),
      G('min_dte', 'এক্সপায়ারি কত দিন দূরে (min DTE)', 1),
      G('max_dte', 'সর্বোচ্চ DTE (এর বেশি দূরে ট্রেড নয়)', 1),
      F('ট্রেডের বার', dowCtl()),
      G('ivp_min', 'IV Percentile ন্যূনতম (0=বন্ধ)', 5),
      G('ivp_max', 'IV Percentile সর্বোচ্চ (100=বন্ধ)', 5),
      G('gap_max', 'সর্বোচ্চ গ্যাপ % (0=বন্ধ)', 0.1),
      G('margin_naked', 'নেকেড সেলিং মার্জিন ₹/লট (ROI-র হিসাবে)', 5000),
      G('margin_hedged', 'হেজড সেলিং মার্জিন ₹/লট', 5000),
      FC('এক্সপায়ারির দিন ট্রেড নয়', chkCtl('general.skip_expiry_day')),
      FC('নতুন সিগন্যাল লাগবে (শর্ত false→true হলে তবেই এন্ট্রি)', chkCtl('general.fresh')),
      FC('একই বারে SL ও টার্গেট দুটোই ছুঁলে SL ধরা (রক্ষণশীল)', chkCtl('general.sl_first')))));

  root.append(dtl('cost', false, h('summary', {}, '② খরচ (বাস্তব করুন)'),
    h('div', {class: 'body'},
      G('brokerage', 'ব্রোকারেজ ₹/অর্ডার', 1),
      G('slip', 'স্লিপেজ (প্রিমিয়াম পয়েন্ট/সাইড)', 0.1),
      G('charges_pct', 'চার্জ % (বিক্রয় টার্নওভারে, আনুমানিক)', 0.01),
      h('div', {class: 'note', style: 'flex:1 1 100%'}, 'চার্জ % = STT + এক্সচেঞ্জ + GST ইত্যাদির আনুমানিক যোগফল। নিজের ব্রোকারের চার্জ দেখে ঠিক করুন।'))));

  root.append(gbStrategyIndicatorPanel());

  S.cases.forEach((c, ci) => root.append(caseCard(ci)));
  root.append(h('button', {class: 'btn', style: 'width:100%', on: {click: () => {
    S.cases.push(merge(META.case, {name: 'Case ' + (S.cases.length + 1)})); persist(); renderBuild(); }}}, '＋ নতুন Case যোগ করুন'));

}

function srcSel(path, noNumber) {
  const select=h('select',{'data-builder-rule':path,'data-no-number':String(noNumber)});
  gbFillRuleSources(select,path,noNumber);
  return select;
}

function conditionGroupSummary(list) {
  let depth=0, expression='', count=0;
  for(let i=0;i<list.length;i++){
    const sl=list[i],a=sl.group_open??0,b=sl.group_close??0;
    if(!Number.isInteger(a)||!Number.isInteger(b)||a<0||b<0||a>8||b>8)return {error:'Invalid parentheses count'};
    if(!sl.on){if(a||b)return {error:'Clear parentheses on disabled rule '+(i+1)};continue;}
    if(count++)expression+=' '+sl.join+' ';
    depth+=a;
    if(depth>8)return {error:'Maximum group depth is eight'};
    expression+='('.repeat(a)+'#'+(i+1)+')'.repeat(b);
    depth-=b;
    if(depth<0)return {error:'Unmatched closing parenthesis on rule '+(i+1)};
  }
  if(depth)return {error:'Unclosed condition group'};
  return {expression:expression||'No enabled conditions'};
}

function condRow(cpath, list, i, cname, part) {
  const p = cpath + '.' + i, sl = list[i];
  const tag = cname + ' ' + part + '#' + (i + 1);
  const row = h('div', {class: 'cond' + (sl.on ? '' : ' off')});
  const on = chkCtl(p + '.on', () => renderBuild());
  const join = selCtl(p + '.join', [['AND', 'AND'], ['OR', 'OR']], () => renderBuild()); join.className = 'jn';
  if (!list.slice(0,i).some(r=>r.on)) join.style.visibility='hidden';
  const L = srcSel(p + '.l', true); L.addEventListener('change', () => { setp(p + '.l', L.value); gbRefreshIndicatorSettings(); gbRefreshRuleSources(L); });
  const op = selCtl(p + '.op', META.ops, () => renderBuild());
  const noR = (sl.op === 'rising' || sl.op === 'falling');
  const isNum = sl.r === 'number';
  const R = srcSel(p + '.r', false); R.addEventListener('change', () => { setp(p + '.r', R.value); renderBuild(); });
  const mini = (label, ctl) => h('label', {class: 'f mini'}, h('span', {}, label), ctl);
  const ls = numCtl(p + '.ls', tag + ' বাম shift', 1); ls.min = 0;
  const r3 = h('div', {class: 'r1'}, mini('বাম shift (বার আগে)', ls));
  if (!noR) {
    if (!isNum) { const rs = numCtl(p + '.rs', tag + ' ডান shift', 1); rs.min = 0; r3.append(mini('ডান shift', rs)); }
    r3.append(mini(isNum ? 'সংখ্যা' : 'গুণক ×', isNum ? numCtl(p + '.num', tag + ' সংখ্যা', 'any') : numCtl(p + '.mul', tag + ' গুণক', 0.05)));
  }
  const bracket=(key,mark)=>{
    const ctl=h('select',{'aria-label':tag+' '+key});
    for(let n=0;n<=8;n++)ctl.append(h('option',{value:n},n?mark.repeat(n):'None'));
    ctl.value=String(sl[key]??0);
    ctl.addEventListener('change',()=>{setp(p+'.'+key,Number(ctl.value));renderBuild();});
    return ctl;
  };
  r3.append(h('button', {class: 'btn d s', on: {click: () => { list.splice(i, 1); persist(); renderBuild(); }}}, '✕'));
  row.append(h('div',{class:'r1'},on,join,L),h('div',{class:'r1'},op,noR?null:R),r3,
    h('div',{class:'r1'},mini('Open group (',bracket('group_open','(')),mini('Close group )',bracket('group_close',')'))));
  return row;
}

function condBlock(ci, part, title, hint) {
  const c = S.cases[ci], list = c[part], cpath = 'cases.' + ci + '.' + part;
  const wrap = h('div', {style: 'flex:1 1 100%;display:flex;flex-direction:column;gap:6px'});
  wrap.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, title), h('span', {}, hint)));
  const grouped=conditionGroupSummary(list);
  wrap.append(h('div',{class:grouped.error?'warn':'note',role:'status'},grouped.error||('Rule order: '+grouped.expression+' · explicit groups; ungrouped joins evaluate left to right.')));
  list.forEach((_,i)=>wrap.append(condRow(cpath,list,i,c.name,part==='entry'?'Entry':'Exit')));
  wrap.append(h('button', {class: 'btn s', style: 'align-self:flex-start', on: {click: () => {
    list.push(merge(META.slot, {join: part === 'exit' ? 'OR' : 'AND'})); persist(); renderBuild(); }}}, '＋ শর্ত যোগ'));
  return wrap;
}


const MIR_SWAP = {orbh: 'orbl', orbl: 'orbh', donhi: 'donlo', donlo: 'donhi', bbup: 'bblow', bblow: 'bbup', pdh: 'pdl', pdl: 'pdh', swh: 'swl', swl: 'swh', fvgb: 'fvgs', fvgs: 'fvgb', r1: 's1', s1: 'r1', r2: 's2', s2: 'r2', r3: 's3', s3: 'r3', cprt: 'cprb', cprb: 'cprt'};
const MIR_OP = {cross_above: 'cross_below', cross_below: 'cross_above', above: 'below', below: 'above', rising: 'falling', falling: 'rising'};
const MIR_NEUTRAL = new Set(['adx', 'atr', 'volume', 'volsma', 'bbw', 'rng', 'body', 'bodyp', 'bodyatr', 'uw', 'lw', 'uwp', 'lwp', 'minsopen', 'cprw', 'orbr', 'gap', 'insb', 'nr7', 'rvol', 'number']);
function mirrorCase(c) {
  const m = JSON.parse(JSON.stringify(c));
  m.opt = c.opt === 'CE' ? 'PE' : 'CE'; m.name = c.name + ' → ' + m.opt + ' মিরর';
  const fl = s => {
    if (MIR_NEUTRAL.has(s.l)) return;
    s.op = MIR_OP[s.op] || s.op;
    if (MIR_SWAP[s.l]) s.l = MIR_SWAP[s.l];
    if (MIR_SWAP[s.r]) s.r = MIR_SWAP[s.r];
    if (s.l === 'rsi' && s.r === 'number') s.num = Math.round((100 - s.num) * 100) / 100;
    if ((s.l === 'cdir' || s.l === 'bos' || s.l === 'choch') && s.r === 'number') s.num = -s.num;
  };
  (m.entry || []).forEach(fl); (m.exit || []).forEach(fl);
  if (m.legs) m.legs.forEach(l => { l.opt = l.opt === 'CE' ? 'PE' : 'CE'; });
  return m;
}


/* ---------- Tier-1: ট্রেডের বার (Mon-Fri) ---------- */
function dowCtl() {
  const wrap = h('div', {style: 'display:flex;gap:6px;flex-wrap:wrap'});
  ['সোম', 'মঙ্গল', 'বুধ', 'বৃহ', 'শুক্র'].forEach((n, i) => {
    const cb = h('input', {type: 'checkbox'}); cb.checked = (S.general.dows || [0, 1, 2, 3, 4]).includes(i);
    cb.addEventListener('change', () => { const cur = new Set(S.general.dows || [0, 1, 2, 3, 4]); cb.checked ? cur.add(i) : cur.delete(i); S.general.dows = [...cur].sort(); persist(); });
    wrap.append(h('label', {style: 'font-size:12px;display:flex;align-items:center;gap:3px'}, cb, n));
  });
  return wrap;
}

/* ---------- Tier-2/3: টেমপ্লেট, লেগ, বাস্কেট ---------- */
const isMulti = c => !!(c.legs && c.legs.length > 1);
const JJ = x => JSON.parse(JSON.stringify(x));
function legFromCaseJS(c) {
  const st = JJ(c.strike); if (st.delta == null) st.delta = 0.25;
  return {action: c.action, opt: c.opt, role: 'main', exp: 'near', lots: 1, strike: st, sl: JJ(c.sl), tp: JJ(c.tp), trail: JJ(c.trail), be: JJ(c.be), tg: JJ(c.tg)};
}
function applyTemplate(ci, key) {
  const T = META.case_templates[key]; if (!T) return;
  const c = S.cases[ci];
  c.name = T.name; c.trigger = T.trigger; c.basket = JJ(T.basket); if (T.entry_time) c.entry_time = T.entry_time;
  if (T.legs.length === 1) {
    const l = T.legs[0]; c.legs = null; c.action = l.action; c.opt = l.opt; c.strike = JJ(l.strike); c.sl = JJ(l.sl); c.tp = JJ(l.tp); c.trail = JJ(l.trail); c.be = JJ(l.be);
  } else { c.legs = JJ(T.legs); c.action = c.legs[0].action; c.opt = c.legs[0].opt; }
  persist(); renderBuild(); $('#status').textContent = '✓ টেমপ্লেট বসেছে: ' + T.name + ' — এবার Run দিন';
}
function singleLegRepresentable(l) {
  // The legacy single-leg runtime has one near-expiry unit and no hedge role.
  return !!l && l.exp==='near' && Number(l.lots)===1 && l.role==='main';
}
function backToSingle(c) {
  const l = c.legs[0];
  if (!singleLegRepresentable(l)) {
    toastMsg('একক লেগে ফেরার আগে কাছের এক্সপায়ারি, লট ×১ এবং মূল ভূমিকা বাছুন।');
    return false;
  }
  c.action = l.action; c.opt = l.opt; c.strike = JJ(l.strike); c.sl = JJ(l.sl); c.tp = JJ(l.tp); c.trail = JJ(l.trail); c.be = JJ(l.be); c.tg = JJ(l.tg || c.tg); c.legs = null;
  return true;
}
function legCard(ci, k) {
  const c = S.cases[ci], lg = c.legs[k], p = 'cases.' + ci + '.legs.' + k;
  const rb = () => renderBuild();
  const box = h('div', {class: 'ind'}, h('b', {}, 'লেগ ' + (k + 1) + ': ' + lg.action + ' ' + lg.opt + (lg.role === 'hedge' ? ' (হেজ)' : '')));
  box.append(F('Action', selCtl(p + '.action', [['BUY', 'BUY'], ['SELL', 'SELL']], rb)), F('অপশন', selCtl(p + '.opt', [['CE', 'CE'], ['PE', 'PE']], rb)),
    F('ভূমিকা', selCtl(p + '.role', [['main', 'মূল (main)'], ['hedge', 'হেজ']], rb)), F('এক্সপায়ারি', selCtl(p + '.exp', [['near', 'কাছের'], ['next', 'পরের']])),
    F('লট ×', numCtl(p + '.lots', 'লেগ লট', 1)),
    F('স্ট্রাইক বাছাই', selCtl(p + '.strike.mode', [['offset', 'ATM / ITM / OTM'], ['prem', 'প্রিমিয়াম কাছাকাছি'], ['delta', 'ডেল্টা কাছাকাছি']], rb)));
  if (lg.strike.mode === 'offset') box.append(F('স্ট্রাইক', selCtl(p + '.strike.off', OFFS, null, true)));
  else if (lg.strike.mode === 'prem') box.append(F('প্রিমিয়াম ≈ ₹', numCtl(p + '.strike.prem', 'লেগ প্রিমিয়াম', 5)));
  else box.append(F('|ডেল্টা| ≈', numCtl(p + '.strike.delta', 'লেগ ডেল্টা', 0.05)));
  if (lg.strike.mode === 'prem' || lg.strike.mode === 'delta') {
    const range = h('input', {type:'number', min:0, max:45, step:1, value:lg.strike.search_steps ?? 45, 'aria-label':'ATM strike search steps'});
    range.addEventListener('change', () => {
      const n = Number(range.value);
      if (!range.value.trim() || !Number.isInteger(n) || n<0 || n>45) {
        range.value = lg.strike.search_steps ?? 45; return;
      }
      setp(p + '.strike.search_steps', n);
    });
    box.append(F('ATM search ± strikes', range), h('div', {class:'note'}, 'Same search range in Backtest and Paper. Paper needs complete candles for the window; its total 24-contract budget is not silently widened or truncated.'));
  }
  box.append(F('Stop Loss', selCtl(p + '.sl.mode', [['none', 'নেই'], ['pct', '%'],['pts','Points']], rb)));
  if (lg.sl.mode !== 'none') box.append(F('SL '+lg.sl.mode, numCtl(p + '.sl.val', 'লেগ SL', 1)));
  box.append(F('Target', selCtl(p + '.tp.mode', [['none', 'নেই'], ['pct', '%'],['pts','Points'],['rr','Risk reward × SL']], rb)));
  if (lg.tp.mode !== 'none') box.append(F('TP '+lg.tp.mode+(lg.action==='SELL'&&lg.tp.mode==='pct'?' (সর্বোচ্চ ৯৫)':''), numCtl(p + '.tp.val', 'লেগ TP', 1)));
  box.append(F('Trailing SL', selCtl(p + '.trail.mode', [['none', 'নেই'], ['pct', 'পিক থেকে % পিছনে'],['step','Step trailing']], rb)));
  if (lg.trail.mode === 'pct') box.append(F('দূরত্ব %', numCtl(p + '.trail.val', 'লেগ Trail %', 1)), F('শুরু লাভ ≥ %', numCtl(p + '.trail.act', 'লেগ Trail শুরু', 1)));
  if (lg.trail.mode === 'step') box.append(F('Step unit',selCtl(p+'.trail.unit',[['pct','%'],['pts','Points']],rb)),
      F('Favourable move X',numCtl(p+'.trail.trig','লেগ Trail X',1)),
      F('SL shift Y (≤ X)',numCtl(p+'.trail.move','লেগ Trail Y',1)));
  box.append(FC('Breakeven', chkCtl(p + '.be.on', rb)));
  if (lg.be.on) box.append(F('BE ট্রিগার %', numCtl(p + '.be.val', 'লেগ BE', 1)));
  box.append(...tgBlock({...lg,name:c.name+' leg '+(k+1)},p,Number(S.general.lots)*Number(lg.lots)));
  box.append(h('button', {class: 'btn d s', on: {click: () => {
    if (c.legs.length===2 && !singleLegRepresentable(c.legs[1-k])) {
      toastMsg('অবশিষ্ট লেগের পরের এক্সপায়ারি, লট বা হেজ একক-লেগে রাখা যায় না। আগে লেগের সেটিং বদলান।');
      return;
    }
    c.legs.splice(k,1);
    if (c.legs.length===1) backToSingle(c);
    persist();renderBuild();
  }}}, '🗑 লেগ মুছুন'));
  return box;
}
function payoffDay(value) {
  if (typeof value!=='string' || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value)) return false;
  const ms=Date.parse(value);
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0,10)===value;
}
function payoffPreviewMatches(r, day, expiry) {
  return !!r && r.source==='historical_dataset' && r.date===day &&
    payoffDay(day) && payoffDay(r.expiry) && r.expiry>=day && (!expiry || r.expiry===expiry) &&
    typeof r.time==='string' && /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(r.time) &&
    Array.isArray(r.legs) && r.legs.length>0 && r.legs.every(l=>l &&
      (l.act==='BUY'||l.act==='SELL') && (l.opt==='CE'||l.opt==='PE') &&
      payoffDay(l.ex) && l.ex>=r.expiry && Number.isSafeInteger(l.qty) && l.qty>0 &&
      Number.isFinite(l.premium) && l.premium>0);
}
function payoffCatalogExpiries(r, instrument) {
  if (!r || r.error || r.instrument!==instrument || !Array.isArray(r.expiries) ||
      !r.expiries.length || r.expiries.length>120 || !r.expiries.every(payoffDay) ||
      new Set(r.expiries).size!==r.expiries.length) return null;
  const dates=[...r.expiries].sort();
  return dates[0]===r.default_expiry ? dates : null;
}
async function openPayoff(ci) {
  let ov = $('#payoff_ov'); if (ov) ov.remove();
  if (!S?.cases?.length || !META?.info) return;
  if (S.general?.mapped_series) {
    toastMsg('এই mapped research series-এর জন্য যাচাইকৃত option payoff নেই।');
    return;
  }
  const info = META.info, settings = JSON.parse(JSON.stringify(S));
  ov = h('div', {id:'payoff_ov', style:'position:fixed;inset:0;z-index:60;background:#0b0f14;overflow:auto;padding:10px'});
  const cs = h('select', {'aria-label':'Payoff case'}, ...settings.cases.map((c,k)=>h('option',{value:String(k)},c.name+(c.on?'':' (disabled case)'))));
  cs.value=String(ci);
  const pd=h('input',{type:'date',value:info.spot_to||'',min:info.spot_from||'',max:info.spot_to||'','aria-label':'Historical observation date'});
  const ep=h('select', {'aria-label':'Historical expiry'});
  const box=h('div',{id:'sell_pay'}), notice=h('div',{class:'note',role:'status','aria-live':'polite'});
  const goBtn=h('button',{class:'btn p s'},'Calculate');
  let busy=false;
  const choices=()=>{
    ep.innerHTML='';
    ep.append(h('option',{value:''},'Auto — nearest eligible historical expiry'));
    const day=pd.value;
    (info.expiries||[]).filter(e=>payoffDay(day)&&payoffDay(e?.expiry)&&payoffDay(e.from)&&payoffDay(e.to)&&e.expiry>=day&&e.from<=day&&e.to>=day)
      .sort((a,b)=>a.expiry.localeCompare(b.expiry)).forEach(e=>ep.append(h('option',{value:e.expiry},e.expiry)));
    ep.value='';
    box.innerHTML='';
    notice.textContent='Historical dataset coverage only; current exchange expiry is not verified. Cases are separate hypothetical entries, not simultaneous fills. Auto respects minimum DTE.';
  };
  const go=async()=>{
    if(busy||!ov.isConnected||META.info!==info)return;
    if(!payoffDay(pd.value)){notice.textContent='Select a historical observation date';return;}
    const day=pd.value,expiry=ep.value,caseIndex=Number(cs.value);
    busy=true; [cs,pd,ep,goBtn].forEach(x=>x.disabled=true);
    box.textContent='Calculating…';
    try{
      const r=await runJob({kind:'sellprev',settings,opts:{case:caseIndex,date:day,expiry:expiry||null}},'Payoff');
      if(!ov.isConnected)return;
      if(!r||META.info!==info){box.textContent='Preview unavailable; no current or historical quote was substituted.';return;}
      if(day!==pd.value||expiry!==ep.value||caseIndex!==Number(cs.value)||!payoffPreviewMatches(r,day,expiry)){
        box.textContent='Historical preview evidence is invalid or does not match the selected case/date/expiry.';
        return;
      }
      notice.textContent='Historical '+r.date+' '+r.time+' IST · Selected expiry '+r.expiry+' · Hypothetical open-position payoff before costs; not actual fills.'+
        (r.size_mode&&r.size_mode!=='fixed'?' · '+r.size_mode+' sizing at configured starting capital: '+r.basket_units+' basket units.':
          r.size_mode==='fixed'&&settings.general.size_mode!=='fixed'?' · Single-leg preview uses configured lots, not simulated dynamic trade size.':'');
      SELLP=r; SELLW={spot:0,iv:0,day:0}; drawPayoff();
    }catch(_){if(ov.isConnected)box.textContent='Historical preview unavailable; no quote was substituted.';}
    finally{busy=false;[cs,pd,ep,goBtn].forEach(x=>x.disabled=false);}
  };
  pd.addEventListener('change',choices);
  cs.addEventListener('change',()=>{box.innerHTML='';notice.textContent='Case changed — Calculate to refresh.';});
  ep.addEventListener('change',()=>{box.innerHTML='';notice.textContent='Expiry changed — Calculate to refresh.';});
  goBtn.addEventListener('click',go);
  ov.append(h('div',{style:'display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px'},
    h('b',{},'Strategy Payoff & Risk — '+(info.name||info.inst||'')),F('Case',cs),F('Observation date',pd),F('Expiry override',ep),goBtn,
    h('button',{class:'btn d s',on:{click:()=>ov.remove()}},'✕ বন্ধ')),notice,box);
  const currentSource=h('select',{'aria-label':'Current expiry catalog'},
    h('option',{value:''},'Select current expiry source'),
    h('option',{value:'groww_public_csv'},'Groww public instrument catalog'));
  const currentExpiry=h('select',{'aria-label':'Current expiry',disabled:true},h('option',{value:''},'Unavailable'));
  const currentStatus=h('div',{class:'note'},'Current listed expiry is separate from the historical payoff scenario. Select a source to load.');
  let currentRev=0, manualExpiry='';
  let catalogStatus='';
  currentExpiry.addEventListener('change',()=>{
    manualExpiry=currentExpiry.value;
    if(manualExpiry)currentStatus.textContent=catalogStatus;
  });
  const loadCurrent=async()=>{
    const rev=++currentRev, source=currentSource.value;
    currentExpiry.innerHTML='';currentExpiry.disabled=true;
    if(!source){currentStatus.textContent='No current catalog selected.';return;}
    currentStatus.textContent='Fetching current listed expiries…';
    try{
      const r=await api('/api/payoff/current-expiries',{source,instrument:info.inst});
      if(rev!==currentRev||!ov.isConnected||META.info!==info)return;
      const dates=payoffCatalogExpiries(r,info.inst);
      if(!dates){
        currentStatus.textContent='Current catalog unavailable; no historical expiry substituted.';return;
      }
      dates.forEach(e=>currentExpiry.append(h('option',{value:e},e)));
      catalogStatus='Listed expiry from Groww public catalog · '+r.as_of_ist+' · nominal 15:30 IST cutoff; master freshness and exchange calendar not independently verified. Live premiums are not loaded. Current selection does not change historical settings.';
      currentExpiry.disabled=false;
      if(manualExpiry && !dates.includes(manualExpiry)){
        currentExpiry.prepend(h('option',{value:''},'Choose a listed expiry'));
        currentExpiry.value='';
        currentStatus.textContent='Previously selected expiry '+manualExpiry+' is no longer listed. Choose another expiry.';
        return;
      }
      currentExpiry.value=manualExpiry||r.default_expiry;
      currentStatus.textContent=catalogStatus;
    }catch(_){
      if(rev===currentRev&&ov.isConnected)currentStatus.textContent='Current catalog unavailable; no historical expiry substituted.';
    }
  };
  currentSource.addEventListener('change',()=>{manualExpiry='';try{sessionStorage.setItem('gb_payoff_catalog',currentSource.value);}catch(_){}loadCurrent();});
  currentSource.value='groww_public_csv';
  try {
    const saved=sessionStorage.getItem('gb_payoff_catalog');
    if(saved==='')currentSource.value='';
  } catch(_){}
  const currentPanel=h('div',{class:'card'},h('div',{class:'body'},h('b',{},'Current Market Expiry'),F('Catalog source',currentSource),F('Current listed expiry',currentExpiry),h('button',{class:'btn s',on:{click:loadCurrent}},'Refresh catalog'),currentStatus));
  ov.insertBefore(currentPanel,notice);
  document.body.append(ov); choices(); go(); if(currentSource.value)loadCurrent();
}

function caseCard(ci) {
  const c = S.cases[ci], p = 'cases.' + ci;
  const body = h('div', {class: 'body'});
  body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:7px;flex-wrap:wrap'},
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, JSON.parse(JSON.stringify(c))); S.cases[ci + 1].name += ' copy'; persist(); renderBuild(); $('#status').textContent = '✓ Case কপি হয়েছে (নিচে)'; }}}, '⎘ হুবহু কপি'),
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, mirrorCase(c)); persist(); renderBuild(); $('#status').textContent = '✓ ' + (c.opt === 'CE' ? 'PE' : 'CE') + ' মিরর তৈরি — শর্তগুলো চোখে দেখে নিন'; }}}, '🔁 ' + (c.opt === 'CE' ? 'PE' : 'CE') + ' মিরর কপি')),
    F('Case নাম', txtCtl(p + '.name')),
    FC('চালু', chkCtl(p + '.on')),
    F('⚡ Quick Template', (() => { const sl = h('select', {}, h('option', {value: ''}, '— বেছে নিন —'), ...Object.keys(META.case_templates).map(k => h('option', {value: k}, META.case_templates[k].name))); sl.addEventListener('change', () => { if (sl.value && confirm('এই Case-এর ট্রিগার/বাস্কেট/লেগ টেমপ্লেট দিয়ে বদলাবে। চালিয়ে যাবেন?')) applyTemplate(ci, sl.value); else sl.value = ''; }); return sl; })()),
    F('এন্ট্রি ট্রিগার', selCtl(p + '.trigger', [['cond', 'ইন্ডিকেটর শর্ত'], ['time', 'নির্দিষ্ট সময়'], ['both', 'সময়ের পর + শর্ত']], () => renderBuild())),
    h('div',{style:'flex:1 1 100%;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px'},
      c.trigger==='cond' ? F('এন্ট্রি শুরু (HH:MM)',txtCtl(p+'.entry_start',S.general.win_from)) : F('এন্ট্রি শুরু (HH:MM)',txtCtl(p+'.entry_time')),
      F('এন্ট্রি শেষ (HH:MM)',txtCtl(p+'.entry_end',c.trigger==='time'?S.general.sqoff:S.general.win_to))),
    h('div',{class:'note',style:'flex:1 1 100%'},'শেষ সময় পর্যন্ত নতুন এন্ট্রি। খালি রাখলে আগের global/trigger নিয়ম। SL, Target ও Square-off চলবে।'),
    ...(isMulti(c) ? [] : [
      F('Action', selCtl(p + '.action', [['BUY', 'BUY (কেনা)'], ['SELL', 'SELL (বিক্রি)']], () => renderBuild())),
      F('অপশন', selCtl(p + '.opt', [['CE', 'CE'], ['PE', 'PE']])),
      F('স্ট্রাইক বাছাই', selCtl(p + '.strike.mode', [['offset', 'ATM / ITM / OTM'], ['prem', 'প্রিমিয়াম কাছাকাছি'], ...(S.general.chart==='prem'?[]:[['delta','ডেল্টা কাছাকাছি']])], () => renderBuild()))])
  );
  if (isMulti(c)) {
    body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'লেগ (' + c.legs.length + 'টি)'), h('span', {})));
    c.legs.forEach((lg, k) => body.append(legCard(ci, k)));
    body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:7px;flex-wrap:wrap'},
      h('button', {class: 'btn s', on: {click: () => { c.legs.push(Object.assign(JJ(c.legs[c.legs.length - 1]), {role: 'hedge', action: 'BUY'})); persist(); renderBuild(); }}}, '➕ লেগ যোগ'),
      h('button', {class: 'btn s', on: {click: () => { if (confirm('শুধু প্রথম লেগ রেখে একক-লেগে ফিরবেন?') && backToSingle(c)) { persist(); renderBuild(); } }}}, '◀ একক-লেগে ফিরুন')));
    body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'বাস্কেট নিয়ম (সব লেগ একসাথে)'), h('span', {})));
    body.append(F('বাস্কেট MTM SL ₹/লট (0=বন্ধ)', numCtl(p + '.basket.mtm_sl', c.name + ' বাস্কেট SL', 100)), F('বাস্কেট MTM টার্গেট ₹/লট (0=বন্ধ)', numCtl(p + '.basket.mtm_tp', c.name + ' বাস্কেট TP', 100)),
      F('মূল লেগ SL হলে', selCtl(p + '.basket.on_leg_sl', [['none', 'কিছু নয়'], ['cost', 'বাকি মূল লেগের SL = কস্ট'], ['exit_all', 'সব লেগ স্কোয়ার-অফ']])),
      F('রি-এন্ট্রি (বার, 0=বন্ধ)', numCtl(p + '.basket.reentry', c.name + ' রি-এন্ট্রি', 1)),
      F('Re-entry mode',selCtl(p+'.basket.reentry_mode',[['asap','Next observed open'],['recost','Original entry cost']])),
      F('Basket profit lock trigger ₹/unit',numCtl(p+'.basket.lock_at',c.name+' Lock trigger',100)),
      F('Basket locked profit ₹/unit',numCtl(p+'.basket.lock_to',c.name+' Locked profit',100)),
      F('Basket trailing profit step ₹/unit',numCtl(p+'.basket.trail_step',c.name+' Profit step',100)),
      F('Basket lock increment ₹/unit',numCtl(p+'.basket.trail_lock',c.name+' Lock increment',100)),
      FC('Auto strike roll',chkCtl(p+'.basket.adjust')),
      F('Roll premium ratio',numCtl(p+'.basket.adj_ratio',c.name+' Roll ratio',0.1)),
      F('Roll net delta threshold (0=off)',numCtl(p+'.basket.adj_delta',c.name+' Roll delta',0.05)),
      F('Maximum rolls',numCtl(p+'.basket.adj_max',c.name+' Max rolls',1)),
      FC('Auto protective hedge at entry',chkCtl(p+'.basket.auto_hedge')),
      F('Hedge target premium ₹',numCtl(p+'.basket.hedge_prem',c.name+' Hedge premium',1)),
      F('Adjustment ATM search ± strikes',numCtl(p+'.basket.adjust_search_steps',c.name+' Adjustment window',1)),
      F('টাইম স্টপ (মিনিট, 0=বন্ধ)', numCtl(p + '.time_stop', c.name + ' টাইম স্টপ', 5)),
      h('div', {class: 'note', style: 'flex:1 1 100%'}, 'মাল্টি-লেগে লেগ-লেভেল SL (%/points), TP (%/points/RR), trailing (%/step), BE ও T1/T2 চলে; partial booking ও re-entry একসঙ্গে চলে; re-entry-তে নতুন entry price থেকে target ও stop আবার শুরু হয়। Auto roll: completed candle signal, next observed open, remaining whole quantity; auto hedge: entry-time same-expiry protective wing. Paper requires complete selected candidate windows within 24-contract budget; no fallback if hedge unavailable। Fixed: সাধারণ লট × লেগ লট। Compound: পূর্বের closed case P&L অনুযায়ী basket units। Risk: basket SL আবশ্যক; budget-এর মধ্যে পূর্ণ basket units, max-lots সীমা। এটি portfolio-level risk limit নয়; gap ও fees-এ loss বেশি হতে পারে। Authenticated Paper: supported intraday baskets only; broker Live remains disabled.'));
  } else {
    if (c.strike.mode === 'offset') body.append(F('স্ট্রাইক', selCtl(p + '.strike.off', OFFS, null, true)));
    else if(c.strike.mode==='delta') body.append(F('|ডেল্টা| ≈',numCtl(p+'.strike.delta',c.name+' Delta',0.05)));
    else body.append(F('প্রিমিয়াম ≈ ₹', numCtl(p + '.strike.prem', c.name + ' প্রিমিয়াম লক্ষ্য', 10)));
    if (S.general.chart!=='prem' && ['prem','delta'].includes(c.strike.mode)) {
      const range=h('input',{type:'number',min:0,max:45,step:1,value:c.strike.search_steps??45,'aria-label':'Single leg ATM strike search steps'});
      range.addEventListener('change',()=>{const n=Number(range.value);if(!range.value.trim()||!Number.isInteger(n)||n<0||n>45){range.value=c.strike.search_steps??45;return;}setp(p+'.strike.search_steps',n);});
      body.append(F('ATM search ± strikes',range),h('div',{class:'note'},'Spot-signal Backtest and bound Paper use this window. Paper requires complete data within its shared 24-contract budget.'));
    }
    if (c.strike.mode === 'prem' && S.general.chart === 'prem') body.append(F('প্রিমিয়াম সীমা ± % (সিগন্যালের সময়)', numCtl(p + '.strike.band', c.name + ' ব্যান্ড', 5)));
    body.append(h('button', {class: 'btn s', style: 'align-self:flex-start', on: {click: () => { c.legs = [legFromCaseJS(c), Object.assign(legFromCaseJS(c), {role: 'hedge', action: c.action === 'SELL' ? 'BUY' : 'SELL'})]; persist(); renderBuild(); }}}, '➕ লেগ যোগ করুন (মাল্টি-লেগ বানান)'));
  }
  body.append(h('button', {class: 'btn g s', style: 'align-self:flex-start', on: {click: () => openPayoff(ci)}}, '📊 Payoff ও Greeks দেখুন'));
  body.append(condBlock(ci, 'entry', 'এন্ট্রি শর্ত', 'সিগন্যাল ক্যান্ডেল ক্লোজে, এন্ট্রি পরের বারের ওপেনে'));
  body.append(condBlock(ci, 'exit', 'এক্সিট শর্ত (ঐচ্ছিক)', 'ফাঁকা = শুধু SL/টার্গেট/স্কয়ার-অফ'));
  const pr = '(প্রিমিয়ামের উপর)';
  body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'SL / টার্গেট ' + pr), h('span', {})));
  body.append(...[
    F('Stop Loss', selCtl(p + '.sl.mode', [['none', 'নেই'], ['pct', '% '], ['pts', 'পয়েন্ট']], () => renderBuild())),
    c.sl.mode !== 'none' ? F('SL মান', numCtl(p + '.sl.val', c.name + ' SL মান', 1)) : null,
    F('Target', selCtl(p + '.tp.mode', [['none', 'নেই'], ['pct', '%'], ['pts', 'পয়েন্ট'], ['rr', 'RR (×SL)']], () => renderBuild())),
    c.tp.mode !== 'none' ? F('টার্গেট মান', numCtl(p + '.tp.val', c.name + ' টার্গেট মান', 1)) : null,
    F('Trailing SL', selCtl(p + '.trail.mode', [['none', 'নেই'], ['step', 'স্টেপ: দাম X সরলে SL Y সরবে'], ['pct', 'পিক থেকে % পিছনে']], () => renderBuild())),
    c.trail.mode === 'pct' ? F('পিক থেকে দূরত্ব %', numCtl(p + '.trail.val', c.name + ' Trail %', 1)) : null,
    c.trail.mode === 'pct' ? F('শুরু হবে লাভ ≥ % (0=সাথে সাথে)', numCtl(p + '.trail.act', c.name + ' Trail শুরু %', 1)) : null,
    c.trail.mode === 'step' ? F('একক', selCtl(p + '.trail.unit', [['pct', '% (এন্ট্রি প্রিমিয়ামের)'], ['pts', 'পয়েন্ট (₹)']], () => renderBuild())) : null,
    c.trail.mode === 'step' ? F('দাম এগোলে (X)', numCtl(p + '.trail.trig', c.name + ' Trail X', 1)) : null,
    c.trail.mode === 'step' ? F('SL সরবে (Y)', numCtl(p + '.trail.move', c.name + ' Trail Y', 1)) : null,
    c.trail.mode === 'step' ? h('div', {class: 'note', style: 'flex:1 1 100%'}, 'উদাহরণ X=10, Y=5: প্রিমিয়াম এন্ট্রি থেকে ১০ এগোলে SL ৫ ওপরে ওঠে, ২০ এগোলে ১০ ওপরে… (শুরুর SL থেকে গোনা)। Y ≤ X রাখুন। হিসাব হয় প্রতিটি বারের শেষে, SL পরের বার থেকে কার্যকর।') : null,
    FC('Breakeven (লাভ এত % হলে SL = এন্ট্রি)', chkCtl(p + '.be.on', () => renderBuild())),
    c.be.on ? F('BE ট্রিগার %', numCtl(p + '.be.val', c.name + ' BE %', 1)) : null,
    F('টাইম স্টপ (মিনিট, 0=বন্ধ)', numCtl(p + '.time_stop', c.name + ' টাইম স্টপ', 5))].filter(Boolean));
  if (!isMulti(c)) body.append(...tgBlock(c, p));
  body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px'},
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, JSON.parse(JSON.stringify(c))); S.cases[ci + 1].name += ' copy'; persist(); renderBuild(); }}}, '⎘ কপি'),
    h('button', {class: 'btn d s', on: {click: () => { if (S.cases.length > 1 || confirm('শেষ Case মুছবেন?')) { S.cases.splice(ci, 1); persist(); renderBuild(); } }}}, '🗑 মুছুন')));
  return dtl('case' + ci, ci === 0, h('summary', {}, '④ ' + c.name + ' — ' + c.action + ' ' + c.opt + (c.on ? '' : ' (বন্ধ)')), body);
}


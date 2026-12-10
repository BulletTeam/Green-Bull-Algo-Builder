/* ---------- Backtest Results: Overview, evidence, and detailed panels ---------- */
const RES_TABS = [['ov', 'Overview', 'chart'], ['st', 'Statistics', 'analytics'], ['bk', 'Breakdown', 'data'], ['rk', 'Risk Lab', 'bulb'], ['hm', 'Heatmaps', 'scan'], ['tr', 'Trades', 'paper']];
const RES_KEYS = new Set(RES_TABS.map(([key])=>key));
const RES_MAP = [[/পুরো পরিসংখ্যান|রিস্ক-অ্যাডজাস্টেড|টপ-৫ ড্রডাউন|Train \/ Test/, 'st'],
  [/টাইমিং|সপ্তাহের দিন|এক্সিটের কারণ|Case অনুযায়ী|CE \/ PE|DTE|হোল্ডিং|প্রিমিয়াম \(|বছর অনুযায়ী|মাস অনুযায়ী/, 'bk'],
  [/SL \/ টার্গেট|মার্কেট রেজিম|ই-রেশিও|E-Ratio|MAE|MFE|স্ট্রেস টেস্ট|Cost scenario/i, 'rk'],
  [/হিটম্যাপ/, 'hm'], [/ট্রেড তালিকা|Daily Trade Details/i, 'tr'], [/ইকুইটি|ড্রডাউন কার্ভ|ব্যাকটেস্ট রিপোর্ট/, 'ov']];
let RES_CUR='ov';

function backtestResultPanel(node,current) {
  const explicit=node.dataset?.resultPanel;
  if(RES_KEYS.has(explicit)) return explicit;
  if(node.tagName==='H3') return RES_MAP.find(([re])=>re.test(node.textContent))?.[1]||'bk';
  return current;
}

function tabifyResults() {
  const root=$('#t-res');
  if(!root||root.querySelector('.rtabs')) return;
  const nodes=[...root.children],panels={},buttons={};
  for(const [key] of RES_TABS) panels[key]=h('div',{class:'rpanel','data-p':key,
    id:'gb-result-panel-'+key,role:'tabpanel','aria-labelledby':'gb-result-tab-'+key,tabindex:0});
  let current='ov';
  for(const node of nodes) {
    const target=backtestResultPanel(node,current);
    if(node.tagName==='H3') current=target;
    panels[target].append(node);
  }
  const available=RES_TABS.filter(([key])=>panels[key].childElementCount>0);
  if(!available.length) return;
  const bar=h('div',{class:'seg rtabs',role:'tablist','aria-label':'Backtest results'});
  const pick=(key,focus=false)=>{
    if(!buttons[key]) return;
    RES_CUR=key;
    for(const [x,button] of Object.entries(buttons)){
      const selected=x===key;
      button.classList.toggle('on',selected);
      button.setAttribute('aria-selected',String(selected));
      button.tabIndex=selected?0:-1;
      panels[x].hidden=!selected;
    }
    if(focus) buttons[key].focus();
    if(key==='ov'&&typeof drawEq==='function') setTimeout(drawEq,0);
    if(key==='rk'&&typeof SCAT_REDRAW==='function') setTimeout(SCAT_REDRAW,0);
  };
  const keys=available.map(([key])=>key);
  for(const [key,label,icon] of available) {
    const button=h('button',{type:'button',id:'gb-result-tab-'+key,'data-k':key,role:'tab',
      'aria-label':label,'aria-controls':'gb-result-panel-'+key,html:ic(icon)+'<span>'+label+'</span>',
      on:{click:()=>pick(key),keydown:event=>{
        const i=keys.indexOf(key), last=keys.length-1;
        const next=({ArrowLeft:(i+last)%keys.length,ArrowRight:(i+1)%keys.length,Home:0,End:last})[event.key];
        if(!Number.isInteger(next)) return;
        event.preventDefault();pick(keys[next],true);
      }}});
    buttons[key]=button;bar.append(button);
  }
  root.replaceChildren(bar,...keys.map(key=>panels[key]));
  pick(keys.includes(RES_CUR)?RES_CUR:keys[0]);
}

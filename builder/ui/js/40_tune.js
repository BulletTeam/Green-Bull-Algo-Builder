/* Explicit historical comparison only; no parameter optimizer or automatic selection. */
function compareIndexScope(){
  return {meta:META,info:META?.info,mode:META?.info?.mode,inst:META?.info?.inst};
}
function compareIndexScopeCurrent(s){
  return !!s&&s.meta===META&&s.info===META?.info&&s.mode===META?.info?.mode&&s.inst===META?.info?.inst;
}
function renderBacktestComparison(){
  const root=$('#t-res'); if(!root)return;
  const existing=$('#gbComparison');
  if(existing&&compareIndexScopeCurrent(existing.gbComparisonScope))return;
  if(existing)existing.remove();
  const scope=compareIndexScope(),box=h('details',{id:'gbComparison',class:'card'},h('summary',{},'Compare unchanged strategy across selected indices'));
  box.gbComparisonScope=scope;
  const ds=(META?.info?.mode==='db'?META.datasets||[]:[]).filter(d=>d.contracts>0&&typeof d.inst==='string'&&d.inst&&typeof d.name==='string');
  const seen=new Set(),controls=[];
  for(const d of ds){
    if(seen.has(d.inst))continue;
    seen.add(d.inst);
    const input=h('input',{type:'checkbox',value:d.inst});
    controls.push([input,h('label',{},input,d.name),d.name]);
  }
  if(!controls.length){box.append(h('p',{class:'note'},'No mapped historical options datasets available for comparison.'));root.append(box);return;}
  const result=h('div',{class:'body'}),status=h('p',{class:'note',role:'status','aria-live':'polite'},'Select indices and explicitly run the same current draft. No settings are changed; no best strategy is selected.');
  const button=h('button',{class:'btn',type:'button'},'Compare selected indices');
  const setBusy=busy=>{button.disabled=busy;for(const [input] of controls)input.disabled=busy;};
  let running=false;
  button.addEventListener('click',async()=>{
    if(running)return;
    if(typeof GB_DRAFT_RECOVERY!=='undefined'&&GB_DRAFT_RECOVERY){status.textContent='Resolve browser draft recovery before comparing this temporary draft.';return;}
    if(!compareIndexScopeCurrent(scope)){result.replaceChildren();status.textContent='Comparison unavailable: workspace changed. Reopen Results.';return;}
    if($('#t-build input[data-gb-draft-number][aria-invalid="true"]')){status.textContent='Finish the invalid numeric input before comparing the draft.';return;}
    const selected=controls.filter(([input])=>input.checked).map(([input,,name])=>({inst:input.value,name}));
    if(!selected.length){status.textContent='Select at least one index.';return;}
    const settings=JSON.parse(JSON.stringify(S)),insts=selected.map(d=>d.inst),from=settings?.general?.from,to=settings?.general?.to;
    const validDate=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T00:00:00Z'))&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
    if(!validDate(from)||!validDate(to)||from>to){
      status.textContent='Choose a valid Backtest date range.';return;
    }
    running=true;setBusy(true);result.replaceChildren();status.textContent='Comparing frozen draft…';
    try{
      const response=await runJob({kind:'multi',settings,insts,from,to},'Explicit comparison');
      if(!compareIndexScopeCurrent(scope)||$('#gbComparison')!==box){status.textContent='Comparison not applied: workspace changed.';return;}
      if(!response){status.textContent='Comparison unavailable.';return;}
      const count=renderMulti(result,response,{selected,from,to});
      status.textContent=count===null?'Comparison receipt does not match the selected indices. No results shown.':
        count+' of '+selected.length+' indices reported trade summaries. Historical comparison only; coverage, execution assumptions and costs are not independently verified.';
    }catch(e){status.textContent='Comparison failed: '+(e?.message||'Unknown error');}
    finally{running=false;setBusy(false);}
  });
  box.append(h('div',{class:'body'},controls.map(x=>x[1]),button),status,result);root.append(box);
}
function renderMulti(box,r,submitted) {
  const selected=submitted.selected,expected=new Set(selected.map(d=>d.inst)),rows=new Map(),na='Unavailable',finite=v=>typeof v==='number'&&Number.isFinite(v);
  if(!Array.isArray(r?.rows))return null;
  for(const row of r.rows){
    if(!row||!expected.has(row.inst)||rows.has(row.inst))return null;
    rows.set(row.inst,row);
  }
  if(rows.size!==expected.size)return null;
  const money=v=>finite(v)?(v<0?'−':'')+'₹'+Math.abs(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}):na;
  const ratio=v=>finite(v)?v.toFixed(2):na,pct=v=>finite(v)&&v>=0&&v<=100?v.toFixed(1)+'%':na;
  const table=h('table',{},h('thead',{},h('tr',{},['Index','Observed span','Trades','Net P&L','PF','Win rate','Drawdown','Recovery','Profitable months'].map(x=>h('th',{scope:'col'},x)))));
  const body=h('tbody',{});let reported=0;
  const td=(v,attrs)=>h('td',attrs||{},v);
  for(const d of selected){
    const x=rows.get(d.inst);
    if(x.note||!Number.isInteger(x.n)||x.n<0||!finite(x.net)||(x.n===0&&x.net!==0)){
      body.append(h('tr',{},h('th',{scope:'row'},d.name),td(typeof x.note==='string'&&x.note?x.note:'Trade summary unavailable',{colspan:8,class:'note'})));continue;
    }
    reported++;
    const span=typeof x.span==='string'&&x.span.trim()?x.span:na,nonempty=x.n>0;
    // Legacy multi-index receipts contain a capped PF, not the loss-basis state.
    // A value of 99 may be a cap or a finite 99; a zero with no P&L can be undefined.
    const pf=nonempty&&finite(x.pf)&&x.pf>=0&&x.pf<99&&!(x.pf===0&&x.net===0)?ratio(x.pf):na;
    body.append(h('tr',{},h('th',{scope:'row'},d.name),td(span),td(x.n),td(money(x.net),{class:cls(x.net)}),td(pf),
      td(nonempty?pct(x.win):na),td(finite(x.dd)&&x.dd<=0?money(x.dd):na),
      td(nonempty&&finite(x.dd)&&x.dd<0?ratio(x.rec):na),td(nonempty?pct(x.pm):na)));
  }
  table.append(body);
  box.replaceChildren(h('p',{class:'note'},'Submitted draft snapshot: requested '+submitted.from+' → '+submitted.to+
    '. Subsequent Builder edits do not alter these results. Observed spans are reported dataset bounds, not proof of complete sessions.'),
    h('div',{class:'scroll'},table),h('p',{class:'note'},'Unavailable ratios include no-trade cases, ambiguous or capped PF, and zero-drawdown recovery. No automatic ranking or selection.'));
  return reported;
}

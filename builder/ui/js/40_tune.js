/* Explicit comparison only; no parameter optimizer or automatic selection. */
function renderBacktestComparison(){
  const root=$('#t-res'); if(!root||$('#gbComparison'))return;
  const box=h('details',{id:'gbComparison',class:'card'},h('summary',{},'Compare unchanged strategy across selected indices'));
  const ds=(META?.info?.mode==='db'?META.datasets||[]:[]).filter(d=>d.contracts>0);
  if(!ds.length){box.append(h('p',{class:'note'},'No mapped historical options datasets available for comparison.'));root.append(box);return;}
  const controls=ds.map(d=>{const input=h('input',{type:'checkbox',value:d.inst});return [input,h('label',{},input,d.name)];});
  const result=h('div',{class:'body'}),status=h('p',{class:'note'},'Select indices and explicitly run the same current draft. No settings are changed; no best strategy is selected.');
  const button=h('button',{class:'btn',type:'button'},'Compare selected indices');
  button.addEventListener('click',async()=>{
    const insts=controls.filter(([input])=>input.checked).map(([input])=>input.value);
    if(!insts.length){status.textContent='Select at least one index.';return;}
    const settings=JSON.parse(JSON.stringify(S));button.disabled=true;result.replaceChildren();status.textContent='Comparing frozen draft…';
    try{const response=await runJob({kind:'multi',settings,insts,from:settings.general.from,to:settings.general.to},'Explicit comparison');
      if(response){renderMulti(result,response);status.textContent='Historical comparison only; coverage and costs depend on the selected datasets.';}
      else status.textContent='Comparison unavailable.';
    }catch(e){status.textContent=e.message;}finally{button.disabled=false;}
  });
  box.append(h('div',{class:'body'},controls.map(x=>x[1]),button),status,result);root.append(box);
}
function renderMulti(box, r) {
  const rows = r.rows.map(x => x.note ? '<tr><td>' + x.name + '</td><td colspan="7" class="note">' + x.note + '</td></tr>'
    : '<tr><td>' + x.name + '</td><td>' + x.n + '</td><td class="' + cls(x.net) + '">' + inr(x.net) + '</td><td>' + x.pf.toFixed(2) + '</td><td>' + x.win.toFixed(0) + '%</td><td>' + inr(x.dd) + '</td><td>' + x.rec.toFixed(2) + '</td><td>' + x.pm.toFixed(0) + '%</td></tr>').join('');
  box.innerHTML = '<div class="card"><div class="body"><div class="scroll"><table><tr><th>ইনডেক্স</th><th>ট্রেড</th><th>নেট</th><th>PF</th><th>Win</th><th>DD</th><th>Recov.</th><th>লাভের মাস</th></tr>' + rows + '</table></div></div></div>';
}

/* Add Data Engine actions to the existing Settings > Broker pane. */
const bcOldSettings=renderSettings;
renderSettings=async function(){
  await bcOldSettings();
  if(SET.sec!=='broker'||!PROF) return;
  const pane=$('#t-settings .setpane'); if(!pane) return;
  const names=['upstox','dhan','angel','kotak','fyers','breeze','shoonya'];
  const run=async (action,k,msg,button)=>{
    button.disabled=true;
    try {
      if(action!=='disable' && !await saveProf(true)){msg.textContent='Save failed';return;}
      const res=await api('/api/profile/data-broker-'+action,{broker:k});
      msg.textContent=res.status||res.error||'Unknown result';
      // saveProf replaces PD; rerender to avoid stale form objects on later edits.
      await renderSettings();
      const target=$('#bc-result-'+k); if(target) target.textContent=msg.textContent;
    } catch(e){msg.textContent='Broker operation failed';}
    finally{button.disabled=false;}
  };
  pane.append(panel('Market Data Engine — Broker connections',
    h('div',{class:'note'},'Save credentials above. Upstox prefers Analytics Token for data when present. Use for Data Engine writes a private local token file; it does not place orders. Test checks only a historical sample. Removing the local token does not revoke it at the broker; stop active sync first.'),
    names.map(k=>{
      const supported=k==='upstox'||k==='dhan';
      const msg=h('div',{class:'note',id:'bc-result-'+k},supported?'Not tested in this session':'Credentials can be saved; data adapter pending');
      return h('div',{class:'card',style:'padding:12px'},h('b',{},BROKERS[k][0]),msg,supported?h('div',{class:'frow'},
        h('button',{class:'btn',on:{click:e=>run('test',k,msg,e.currentTarget)}},'Save & Test'),
        h('button',{class:'btn p',on:{click:e=>run('activate',k,msg,e.currentTarget)}},'Save & Use for Data Engine'),
        h('button',{class:'btn',on:{click:e=>{if(confirm('Remove the local data token? Unsaved edits will be discarded.')) run('disable',k,msg,e.currentTarget);}}},'Remove Data Token')):null);
    })));
};

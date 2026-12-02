/* Installable local app; no offline financial cache or real order routing. */
let appPrompt=null, appWorkerStatus='Browser installation support not verified';
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();appPrompt=e;});
window.addEventListener('appinstalled',()=>{appPrompt=null;});
if(window.isSecureContext&&'serviceWorker' in navigator){
  navigator.serviceWorker.register('/app-sw.js',{scope:'/'}).then(()=>{appWorkerStatus='Local app shell registered';}).catch(()=>{appWorkerStatus='App shell registration unavailable';});
}
async function openAppPanel(){
  const old=$('#app-panel');if(old)old.remove();
  const dlg=h('dialog',{id:'app-panel',style:'background:var(--s1);color:var(--tx);border:1px solid var(--ln2);border-radius:16px;width:min(92vw,420px);max-height:85vh;overflow:auto;padding:16px'});
  const details=h('div',{class:'note'},'Checking local configuration…');
  const status=h('div',{class:'note'},appWorkerStatus);
  const install=h('button',{class:'btn p',on:{click:async()=>{
    if(!appPrompt){status.textContent='Chrome menu → Add to Home screen / Install app. Availability depends on browser.';return;}
    const prompt=appPrompt;appPrompt=null;
    try{await prompt.prompt();const choice=await prompt.userChoice;status.textContent=choice.outcome==='accepted'?'Install accepted by browser':'Installation dismissed';}catch(e){status.textContent='Use Chrome menu to install if available';}
  }}},'Install Green Bull');
  dlg.append(h('h2',{},'Green Bull App'),h('p',{},'Local app · Termux server must remain running. No offline market data.'),install,status,
    h('h3',{},'Live readiness'),details,h('button',{class:'btn',on:{click:()=>{dlg.close();showTab('settings');}}},'Broker settings'),
    h('button',{class:'btn',on:{click:()=>dlg.close()}},'Close'));
  document.body.append(dlg);dlg.addEventListener('close',()=>dlg.remove());dlg.showModal();
  try{
    const r=await homeRequest('/api/app/status',undefined,5000);
    if(!dlg.isConnected)return;
    details.replaceChildren(h('p',{},'Upstox: '+(r.upstox_configured?'Configured — not verified':'Not configured')),
      h('p',{},'Dhan: '+(r.dhan_configured?'Configured — not verified':'Not configured')),
      h('p',{},r.market_hours),h('b',{},'Real order execution: DISABLED'),
      h('p',{},r.reason));
  }catch(e){if(dlg.isConnected)details.textContent='Readiness unavailable: '+e.message;}
}


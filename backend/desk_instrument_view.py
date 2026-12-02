"""Authenticated desk instrument navigation and non-executable order tickets."""
INSTRUMENT_HTML = """
<section id="instrumentHome" hidden><button id="instrumentBack" type="button">← Workspace</button>
<h2 id="instrumentTitle"></h2><p id="instrumentIdentity"></p>
<div class="instrument-mini"><strong>Price chart</strong><button id="instrumentExpand" type="button">↗ Advanced chart</button><p>Instrument-to-feed mapping not verified. Price and mini chart unavailable.</p></div>
<h3>Manual holdings</h3><div id="instrumentHolding"></div>
<p>Market depth and broker-confirmed positions are not available on this page yet.</p>
<div class="trade-actions"><button id="instrumentSell" class="sell-ticket" type="button">Sell</button><button id="instrumentBuy" class="buy-ticket" type="button">Buy</button></div></section>
<section id="instrumentAdvanced" hidden><button id="advancedBack" type="button">← Instrument</button><h2 id="advancedTitle"></h2>
<p>Read-only chart diagnostic. Enter an exact broker instrument token independently; no verified link to the selected instrument yet. Do not use this chart to infer order identity.</p>
<div id="advancedChartMount"></div>
<div class="trade-actions"><button id="advancedSell" class="sell-ticket" type="button">Sell</button><button id="advancedBuy" class="buy-ticket" type="button">Buy</button></div></section>
<section id="orderTicket" hidden><button id="ticketBack" type="button">← Back</button><h2 id="ticketTitle"></h2><p id="ticketIdentity"></p>
<p>Cash limit-order illustration only. Not a paper fill, live order, or verified instrument. No order is sent to a broker.</p>
<form id="ticketForm"><label>Execution broker account<select id="ticketAccount" required></select></label>
<label>Mode<input value="Preview only" readonly></label><label>Order type<input value="Cash limit" readonly></label>
<label>Quantity<input id="ticketQuantity" type="number" min="1" max="999999999" step="1" required></label>
<label>Limit price (INR)<input id="ticketPrice" inputmode="decimal" required pattern="[0-9]{1,14}(\\.[0-9]{1,6})?"></label>
<button id="ticketPreview" type="submit">Review preview</button></form>
<div id="ticketResult" role="status"></div></section>
"""
INSTRUMENT_CSS = """
.instrument-mini{border:1px solid #394052;border-radius:8px;padding:12px;background:#131722;color:#d1d4dc}
.trade-actions{display:flex;gap:8px}.trade-actions button{flex:1;margin-right:0;color:#fff;font-weight:600}
.sell-ticket{background:#bd3446}.buy-ticket{background:#087e69}.instrument-link{background:transparent;color:#a5e6b5;border:0;text-decoration:underline;padding:4px;margin:0;text-align:left}
#workspace.instrument-open>:not(#principal):not(#logout):not(#logoutAll){display:none!important}#workspace.instrument-open~#admin{display:none!important}#ticketResult{overflow-wrap:anywhere}#instrumentHome,#instrumentAdvanced,#orderTicket{background:#111721;border-color:#394052}
"""
INSTRUMENT_JS = r"""
let instrumentSelection=null,ticketSide=null,ticketOrigin='home',ticketRevision=0,instrumentAccounts=[],instrumentHoldings=[],instrumentRouting=null;
const instrumentPages=['instrumentHome','instrumentAdvanced','orderTicket'];
function hideInstrumentPages(){for(const id of instrumentPages)$(id).hidden=true;}
function restoreChartMount(){if($('chartDiagnostic').parentElement!==$('chartOriginalMount'))$('chartOriginalMount').append($('chartDiagnostic'));}
function resetInstrumentFlow(){
 ticketRevision++;instrumentSelection=null;ticketSide=null;ticketOrigin='home';instrumentAccounts=[];instrumentHoldings=[];instrumentRouting=null;
 hideInstrumentPages();restoreChartMount();$('workspace').classList.remove('instrument-open');$('ticketForm').reset();$('ticketAccount').replaceChildren();
 for(const id of ['instrumentTitle','instrumentIdentity','instrumentHolding','advancedTitle','ticketTitle','ticketIdentity','ticketResult'])$(id).replaceChildren();
}
function updateInstrumentContext(holdings,accounts,routing){
 instrumentHoldings=holdings.slice();instrumentAccounts=accounts.slice();instrumentRouting=routing;
}
function showInstrumentPage(id){
 if(!instrumentSelection||$('workspace').hidden)return;
 if(id!=='instrumentAdvanced')clearChart();
 ticketRevision++;hideInstrumentPages();$(id).hidden=false;
 $('workspace').classList.add('instrument-open');
 if(id==='instrumentAdvanced'){$('advancedChartMount').append($('chartDiagnostic'));$('advancedTitle').textContent='Advanced chart diagnostic';$('advancedBuy').textContent='Buy '+instrumentSelection.symbol+' (preview)';$('advancedSell').textContent='Sell '+instrumentSelection.symbol+' (preview)';}
 else restoreChartMount();
}
function openInstrument(item){
 if($('workspace').hidden)return;
 clearChart();$('chartForm').reset();instrumentSelection={symbol:item.symbol,exchange:item.exchange};ticketSide=null;
 $('instrumentTitle').textContent=item.symbol;$('instrumentIdentity').textContent=item.exchange+' · Unverified symbol';
 const h=instrumentHoldings.find(x=>x.symbol===item.symbol&&x.exchange===item.exchange);
 $('instrumentHolding').textContent=h?'Manual quantity '+h.quantity+' · Average ₹'+h.average_price:'No manual holding recorded';
 showInstrumentPage('instrumentHome');
}
function instrumentLink(item,generation){
 const btn=node('button',item.exchange+' '+item.symbol);btn.type='button';btn.className='instrument-link';
 btn.onclick=()=>{if(generation===epoch)openInstrument(item);};return btn;
}
function backToWorkspace(){clearChart();ticketRevision++;hideInstrumentPages();restoreChartMount();$('workspace').classList.remove('instrument-open');instrumentSelection=null;ticketSide=null;$('ticketForm').reset();$('ticketResult').replaceChildren();}
function openTicket(side,origin){
 if(!instrumentSelection||!['buy','sell'].includes(side))return;
 ticketSide=side;ticketOrigin=origin;$('ticketForm').reset();$('ticketResult').replaceChildren();
 $('ticketTitle').textContent=(side==='buy'?'Buy':'Sell')+' · '+instrumentSelection.symbol;
 $('ticketIdentity').textContent=instrumentSelection.exchange+' · Cash limit preview';
 const sel=$('ticketAccount');sel.replaceChildren();const empty=node('option','Select assigned execution account');empty.value='';sel.append(empty);
 for(const a of instrumentAccounts){const option=node('option',a.provider+' · '+a.account);option.value=a.id;sel.append(option);}
 const preferred=instrumentRouting?.execution_account_id;
 if(instrumentAccounts.some(a=>a.id===preferred))sel.value=preferred;
 $('ticketPreview').disabled=!instrumentAccounts.length;
 showInstrumentPage('orderTicket');
}
$('instrumentBack').onclick=backToWorkspace;
$('instrumentExpand').onclick=()=>showInstrumentPage('instrumentAdvanced');
$('advancedBack').onclick=()=>showInstrumentPage('instrumentHome');
for(const [id,side,origin] of [['instrumentBuy','buy','home'],['instrumentSell','sell','home'],['advancedBuy','buy','advanced'],['advancedSell','sell','advanced']])$(id).onclick=()=>openTicket(side,origin);
$('ticketBack').onclick=()=>{ticketSide=null;$('ticketForm').reset();$('ticketResult').replaceChildren();showInstrumentPage(ticketOrigin==='advanced'?'instrumentAdvanced':'instrumentHome');};
$('ticketForm').oninput=()=>{ticketRevision++;$('ticketResult').replaceChildren();$('ticketPreview').disabled=!instrumentAccounts.length;};
$('ticketForm').onsubmit=async e=>{
 e.preventDefault();if(!instrumentSelection||!ticketSide||$('orderTicket').hidden||$('workspace').hidden)return;
 const gen=epoch,rev=++ticketRevision,btn=$('ticketPreview'),side=ticketSide;
 const body={account_id:$('ticketAccount').value,symbol:instrumentSelection.symbol,exchange:instrumentSelection.exchange,side,quantity:Number($('ticketQuantity').value),limit_price:$('ticketPrice').value};
 btn.disabled=true;$('ticketResult').textContent='Checking preview…';
 try{
  const result=await api('/api/workspace/orders/preview',body);
  if(gen!==epoch||rev!==ticketRevision||$('orderTicket').hidden)return;
  if(result.live_orders_enabled!==false||result.safety.execution_eligible!==false||result.symbol!==body.symbol||result.exchange!==body.exchange||result.side!==body.side||result.account_id!==body.account_id){throw Error('Unexpected preview response');}
  $('ticketResult').replaceChildren(node('p','Illustrative gross value ₹'+result.gross_value),node('p',result.safety.configured_limits_pass?'Configured quantity/gross checks passed':'Configured risk checks blocked'),node('p','Policy: '+(result.safety.policy_blockers.join(', ')||'No configured-limit blocker')),node('p','Execution blocked: '+result.safety.execution_blockers.join(', ')),node('p','Not sent to broker'));
 }catch(e){if(gen===epoch&&rev===ticketRevision)$('ticketResult').textContent=e.message;}
 finally{if(gen===epoch&&rev===ticketRevision)btn.disabled=false;}
};
"""

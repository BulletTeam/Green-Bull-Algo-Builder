"""Research panels mounted inside both canonical Advanced Chart surfaces.

No independent math/data engine; explicit selection and canonical Lab adapters.
"""
HTML = r"""<section class="research-card gb-advanced-research" aria-label="Advanced chart research"><h3>Comparative &amp; options charts</h3><p>Derived close series and model evidence are separate from observed candlesticks. No orders or implicit contract mapping.</p><button type="button" data-chart-research-open>Open chart research</button><div data-chart-research-host hidden></div></section>"""
CSS = r"""
.gb-advanced-research{min-width:0;max-width:100%;overflow-wrap:anywhere}
.gb-advanced-research [data-chart-research-host]{min-width:0;max-width:100%}
.gb-advanced-research [data-chart-research-host][hidden]{display:none!important}
.gb-advanced-research .evidence-scroll{overflow:auto;max-height:20rem;max-width:100%}
.gb-advanced-research label{max-width:100%;min-width:0}
.gb-advanced-research input,.gb-advanced-research select{max-width:100%;box-sizing:border-box}
"""
JS = r"""
function clearAdvancedResearchCard(card){
 if(!card)return;const host=card.querySelector('[data-chart-research-host]');host.replaceChildren();host.hidden=true;
 card.querySelector('[data-chart-research-open]').textContent='Open chart research';
}
function bindAdvancedResearchCard(card,selection,active){
 if(!card)return;clearAdvancedResearchCard(card);const host=card.querySelector('[data-chart-research-host]'),button=card.querySelector('[data-chart-research-open]');
 button.onclick=()=>{if(!active())return;if(!host.hidden){clearAdvancedResearchCard(card);return;}
  host.hidden=false;button.textContent='Close chart research';mountAdvancedResearch(host,selection,active);
 };
}
function mountAdvancedResearch(host,selection,active){
 const root=node('div','');host.append(root);let members=[],revision=0;
 const valid=x=>x&&['NSE','BSE'].includes(x.exchange)&&typeof x.symbol==='string'&&/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(x.symbol);
 if(valid(selection))members=[{exchange:selection.exchange,symbol:selection.symbol,weight:'1'}];
 const [modeLabel,mode]=dockChoice('Chart research view',[['comparative','Compare rebased closes'],['price_equation','Synthetic signed price equation'],['straddle_chart','Option straddle / synthetic pair'],['historical_options','Observed premium / model IV'],['oi_timeflow','Reported open interest / model IV']],'comparative');
 mode.setAttribute('aria-label','Chart research view');
 const status=node('p',''),selectionBox=node('div',''),searchResults=node('div',''),selected=node('div',''),content=node('div','');
 const [exchangeLabel,exchange]=dockChoice('Chart comparison exchange',[['NSE','NSE'],['BSE','BSE']],'NSE'),[searchLabel,prefix]=dockField('Chart comparison symbol','text','',{maxlength:'40'});
 exchange.setAttribute('aria-label','Chart comparison exchange');prefix.setAttribute('aria-label','Chart comparison symbol');
 function current(gen,r){return gen===epoch&&r===revision&&root.isConnected&&active();}
 function render(){
  revision++;searchResults.replaceChildren();selected.replaceChildren();content.replaceChildren();
  const equity=['comparative','price_equation'].includes(mode.value);selectionBox.hidden=!equity;
  if(equity){
   for(const member of members){selected.append(node('p','Selected '+member.exchange+':'+member.symbol),dockButton('Remove chart member '+member.symbol,()=>{members=members.filter(m=>m!==member);render();}));}
   if(!members.length){content.textContent='Select exact catalog equity members. Index candles are not silently converted into equity symbols.';return;}
   const panel=node('section','');content.append(panel);dockEquation(panel,{kind:'portfolio',members:members.map(x=>({...x}))},mode.value);
  }else{
   // Selection may initialize an underlying label, never a contract identity.
   const underlying=selection?.exchange==='INDEX'?({BN:'BANKNIFTY',N50:'NIFTY',SEN:'SENSEX',FIN:'FINNIFTY'})[selection.symbol]:null;
   const panel=node('section','');content.append(panel);dockHistoricalResearch(panel,{kind:'options',draft:underlying?{underlying}:null},mode.value,false);
  }
 }
 exchange.onchange=prefix.oninput=()=>{revision++;searchResults.replaceChildren();status.textContent='Search explicit catalog members.';};
 const search=dockButton('Find chart comparison members',async()=>{const gen=epoch,r=++revision,symbol=prefix.value.trim().toUpperCase(),ex=exchange.value;searchResults.replaceChildren();
  if(!/^[A-Z0-9][A-Z0-9&._ -]{0,39}$/.test(symbol)){status.textContent='Enter a valid catalog symbol or prefix.';return;}
  try{const response=await api('/api/workspace/labs/catalog',{exchange:ex,prefix:symbol});if(!current(gen,r))return;
   if(!Array.isArray(response.items)||response.items.length>30)throw Error('Invalid catalog response');
   for(const m of response.items.filter(x=>valid(x)&&x.exchange===ex)){const b=dockButton('Add chart member '+m.symbol,()=>{
    if(!current(gen,r)||members.length>=4||members.some(x=>x.exchange===m.exchange&&x.symbol===m.symbol))return;
    members.push({exchange:m.exchange,symbol:m.symbol,weight:'1'});render();});b.disabled=members.length>=4||members.some(x=>x.exchange===m.exchange&&x.symbol===m.symbol);searchResults.append(b);}
   status.textContent=searchResults.childElementCount?'Select up to four exact catalog members.':'No matching catalog members.';
  }catch(e){if(current(gen,r))status.textContent=e.message;}
 });
 selectionBox.append(node('p','Latest stored exact common close dates only. No forward fill or tradable price.'),exchangeLabel,searchLabel,search,status,searchResults,selected);
 root.append(modeLabel,selectionBox,content);mode.onchange=render;render();
}
"""

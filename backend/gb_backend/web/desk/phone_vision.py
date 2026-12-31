"""Phone Chart Vision controls. Pixel geometry is shared with the existing Desk."""
HTML = r"""
<details id="gbPhoneVision" hidden><summary>Chart Vision · local image</summary><p>Choose one clean red/green candlestick screenshot (PNG or JPEG, up to 5 MB). Image bytes never leave this tab. Geometry alone cannot establish instrument, price or indicator.</p>
<label>Candlestick screenshot<input id="gbPhoneVisionFile" type="file" accept="image/png,image/jpeg"></label><button id="gbPhoneVisionScan" type="button" disabled>Analyze screenshot</button><div id="gbPhoneVisionResult" role="status"></div>
<p id="gbPhoneVisionScope"></p><label>Last visible daily candle (IST)<input id="gbPhoneVisionLast" type="date"></label><button id="gbPhoneVisionMatch" type="button" disabled>Compare with stored daily chart</button><div id="gbPhoneVisionMarket" role="status"></div></details>
"""
JS = r"""
let gbPhoneVisionRevision=0,gbPhoneVisionMatchRevision=0,gbPhoneVisionCandidate=null,gbPhoneVisionMatchScope=null,gbPhoneVisionMatchBusy=false;
function gbPhoneVisionScope(){
 if(!managedBuilder||!gbChatOwner()||gbChatPanel.hidden)return null;
 const c=quantCopilotContext();
 return c&&['NSE','BSE'].includes(c.exchange)&&/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(c.symbol)?c:null;
}
function gbPhoneVisionRefresh(){
 const member=gbPhoneVisionScope(),last=gbChatEl('gbPhoneVisionLast').value;
 gbChatEl('gbPhoneVision').hidden=!managedBuilder;
 const matchScope=member?JSON.stringify([epoch,gbChatOwner(),gbVisionKey(member)]):null;
 if(matchScope!==gbPhoneVisionMatchScope){gbPhoneVisionMatchScope=matchScope;gbPhoneVisionMatchRevision++;gbPhoneVisionMatchBusy=false;gbChatEl('gbPhoneVisionMarket').replaceChildren();}
 gbChatEl('gbPhoneVisionScope').textContent=member?'Compare only with visible instrument '+gbVisionKey(member)+'; choose its last visible daily candle.':'For exact daily match, open an equity Instrument Home or chart first.';
 gbChatEl('gbPhoneVisionMatch').disabled=gbPhoneVisionMatchBusy||!gbPhoneVisionCandidate||!member||!gbVisionDay(last);
}
function gbResetPhoneVision(){
 gbPhoneVisionRevision++;gbPhoneVisionMatchRevision++;gbPhoneVisionCandidate=null;gbPhoneVisionMatchScope=null;gbPhoneVisionMatchBusy=false;gbChatEl('gbPhoneVisionFile').value='';gbChatEl('gbPhoneVisionLast').value='';
 gbChatEl('gbPhoneVisionScan').disabled=true;gbChatEl('gbPhoneVisionMatch').disabled=true;
 gbChatEl('gbPhoneVisionResult').replaceChildren();gbChatEl('gbPhoneVisionMarket').replaceChildren();gbChatEl('gbPhoneVisionScope').textContent='';
 gbChatEl('gbPhoneVision').open=false;
}
function gbWirePhoneVision(){
 gbChatEl('gbPhoneVision').ontoggle=()=>{if(gbChatEl('gbPhoneVision').open)gbPhoneVisionRefresh();else gbResetPhoneVision();};
gbChatEl('gbPhoneVisionLast').oninput=()=>{gbPhoneVisionMatchRevision++;gbPhoneVisionMatchBusy=false;gbChatEl('gbPhoneVisionMarket').replaceChildren();gbPhoneVisionRefresh();};
gbChatEl('gbPhoneVisionFile').onchange=()=>{
 gbPhoneVisionRevision++;gbPhoneVisionMatchRevision++;gbPhoneVisionCandidate=null;gbPhoneVisionMatchBusy=false;gbChatEl('gbPhoneVisionResult').replaceChildren();gbChatEl('gbPhoneVisionMarket').replaceChildren();
 gbChatEl('gbPhoneVisionScan').disabled=!gbChatEl('gbPhoneVisionFile').files?.length;gbPhoneVisionRefresh();
};
gbChatEl('gbPhoneVisionScan').onclick=async()=>{
 const file=gbChatEl('gbPhoneVisionFile').files?.[0],owner=gbChatOwner(),gen=epoch,req=++gbPhoneVisionRevision,out=gbChatEl('gbPhoneVisionResult');
 if(!managedBuilder||!file||!owner||gbChatPanel.hidden)return;
 const active=()=>gen===epoch&&req===gbPhoneVisionRevision&&gbChatOwner()===owner&&!gbChatPanel.hidden;
 gbPhoneVisionCandidate=null;gbPhoneVisionMatchRevision++;gbPhoneVisionMatchBusy=false;gbChatEl('gbPhoneVisionMarket').replaceChildren();gbPhoneVisionRefresh();
 gbChatEl('gbPhoneVisionScan').disabled=true;out.textContent='Analyzing candles locally…';let bitmap=null;
 try{
  if(!file.size||file.size>GB_VISION_MAX_FILE)throw Error('Screenshot must be 5 MB or less');
  const header=gbVisionHeader(new Uint8Array(await file.slice(0,65536).arrayBuffer()));
  if(!active())return;
  bitmap=await createImageBitmap(file,{imageOrientation:'none'});
  if(!active())return;
  if(bitmap.width!==header.width||bitmap.height!==header.height)throw Error('Screenshot dimensions do not match its header');
  const scale=Math.min(1,960/bitmap.width,680/bitmap.height),canvas=document.createElement('canvas');
  canvas.width=Math.floor(bitmap.width*scale);canvas.height=Math.floor(bitmap.height*scale);
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  if(!ctx)throw Error('Local screenshot analysis is unavailable in this browser');
  ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
  const result=gbVisionGeometry(canvas.width,canvas.height,ctx.getImageData(0,0,canvas.width,canvas.height).data);
  if(result.state!=='image_structure_only'){out.textContent=result.reason+'. No analysis or indicators shown.';return;}
  const structure={rising_swings:'Recent visible swings rise',falling_swings:'Recent visible swings fall',mixed_or_insufficient:'Direction unclear from recent visible swings'}[result.structure];
  out.replaceChildren(node('p',structure+' · '+result.candles.length+' visible candles'),node('p','Image geometry only. Instrument, timeframe and stored market-data match are unverified. No prices, indicators, entry signals or orders.'));
  for(const p of result.pivots){ctx.beginPath();ctx.strokeStyle=p.kind==='high'?'#ffd36e':'#80ddff';ctx.lineWidth=2;ctx.arc(p.x,p.y,4,0,Math.PI*2);ctx.stroke();}
  gbPhoneVisionCandidate=result.candles;gbPhoneVisionRefresh();
  canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Selected screenshot with labeled visual swing points');
  out.append(canvas,node('p','Gold rings: local highs. Blue rings: local lows. Not tradable levels.'));
 }catch(e){if(active())out.textContent=e.message||'Screenshot could not be analyzed';}
 finally{bitmap?.close();if(active())gbChatEl('gbPhoneVisionScan').disabled=false;}
};
gbChatEl('gbPhoneVisionMatch').onclick=async()=>{
 gbPhoneVisionRefresh();
 const member=gbPhoneVisionScope(),last=gbChatEl('gbPhoneVisionLast').value,candidate=gbPhoneVisionCandidate,owner=gbChatOwner();
 if(!member||!gbVisionDay(last)||!candidate||!owner||gbChatPanel.hidden||gbPhoneVisionMatchBusy)return;
 const gen=epoch,req=++gbPhoneVisionMatchRevision,out=gbChatEl('gbPhoneVisionMarket');
 const active=()=>gen===epoch&&req===gbPhoneVisionMatchRevision&&gbChatOwner()===owner&&!gbChatPanel.hidden&&
  candidate===gbPhoneVisionCandidate&&last===gbChatEl('gbPhoneVisionLast').value&&gbVisionKey(member)===gbVisionKey(gbPhoneVisionScope());
 gbPhoneVisionMatchBusy=true;gbChatEl('gbPhoneVisionMatch').disabled=true;out.textContent='Comparing stored daily candles. Image stays in this tab.';
 try{
  const report=await api('/api/workspace/instrument/research',member);
  if(!active())return;
  const matched=gbMatchDaily(candidate,report,member,last);
  out.replaceChildren(node('p',gbVisionKey(member)+' · '+matched.count+' daily candles match the selected stored window ('+matched.first+' to '+matched.last+'). Shape match only; screenshot labels unverified.'),
   node('p','Source: stored Yahoo daily data · Acquired '+matched.fetched+' · unadjusted price basis · SMA 20: '+(matched.sma20===null?'insufficient matching observations':matched.sma20.toFixed(4))),
   node('p','Historical range '+matched.low+' to '+matched.high+'. Verify new prices and costs. No trade signal or execution.'));
 }catch(e){if(active())out.textContent=e.message+'. No indicators shown.';}
 finally{if(active()){gbPhoneVisionMatchBusy=false;gbPhoneVisionRefresh();}}
};
}
"""

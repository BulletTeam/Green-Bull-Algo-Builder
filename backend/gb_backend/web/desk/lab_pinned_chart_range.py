"""Visual source-exact chart selection for existing pinned dataset transfer."""
JS=r"""
function dockPinnedChartRange(host,l,picker,apply,selectionChanged){
 const box=node('section',''),status=node('p',''),chart=node('div','');status.setAttribute('role','status');
 const controls=node('div','');controls.className='dock-controls';
 const [firstLabel,first]=dockField('Chart range first observed row','range','0',{min:'0',max:'0',step:'1'});
 const [lastLabel,last]=dockField('Chart range last observed row','range','0',{min:'0',max:'0',step:'1'});
 let snapshot=null,revision=0;
 const active=(id,gen,req)=>gen===epoch&&req===revision&&host.isConnected&&picker.select.value===id;
 const use=dockButton('Use exact chart range',()=>{
  if(!snapshot||picker.select.value!==snapshot.id||!host.isConnected)return;
  const a=Number(first.value),b=Number(last.value),rows=snapshot.rows.slice(a,b+1);
  if(a>b||rows.length<1||rows.length>12){status.textContent='Select one to twelve observed rows.';return;}
  apply({report_id:snapshot.id,evidence_sha256:snapshot.digest,rows});
  status.textContent=rows.length+' exact chart rows selected for dataset preview · '+snapshot.digest;
 });
 use.disabled=true;first.disabled=true;last.disabled=true;
 function invalidate(){revision++;snapshot=null;chart.replaceChildren();first.disabled=last.disabled=use.disabled=true;status.textContent='';}
 function render(){
  if(!snapshot)return;const a=Number(first.value),b=Number(last.value),rows=snapshot.rows,ok=a<=b&&b-a+1<=12;
  use.disabled=!ok||picker.select.value!==snapshot.id;
  const days=new Set(ok?rows.slice(a,b+1).map(x=>x.day):[]);
  chart.replaceChildren();dockNumericChart(chart,rows,[['Retained close',x=>x.close],['Selected close',x=>days.has(x.day)?x.close:null]],'Exact saved report chart selection');
  status.textContent=ok?rows[a].day+' through '+rows[b].day+' · '+days.size+' selected observed rows · source '+snapshot.digest:'Select one to twelve observed rows in chronological order.';
  first.setAttribute('aria-valuetext',rows[a].day);last.setAttribute('aria-valuetext',rows[b].day);
 }
 first.oninput=last.oninput=()=>{selectionChanged();render();};
 const load=dockButton('Load exact saved chart range',async()=>{
  const id=picker.select.value;if(!id){status.textContent='Choose authorized saved daily snapshot.';return;}
  invalidate();selectionChanged();const gen=epoch,req=++revision;status.textContent='Reading immutable saved chart…';load.disabled=true;
  try{
   const saved=await api('/api/workspace/research/read',{report_id:id});if(!active(id,gen,req))return;
   if(saved.private!==true||saved.report_id!==id||!/^[0-9a-f]{64}$/.test(saved.evidence_sha256||'')||typeof saved.canonical_json!=='string'||saved.canonical_json.length>524288)throw Error('Invalid private chart receipt');
   const bytes=new TextEncoder().encode(saved.canonical_json),digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');
   const r=JSON.parse(saved.canonical_json);
   if(!active(id,gen,req))return;
   if(digest!==saved.evidence_sha256||replayCanonicalJSON(r)!==replayCanonicalJSON(saved.report)||r.timeframe!=='daily'||r.live!==false||r.execution_eligible!==false||!l.members.some(m=>m.exchange===r.exchange&&m.symbol===r.symbol)||
       !Array.isArray(r.bars)||!r.bars.length||r.bars.length>4096||r.as_of!==r.bars.at(-1).day||r.bars.some((x,i)=>typeof x.day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(x.day)||i>0&&x.day<=r.bars[i-1].day||!Number.isFinite(Number(x.close))||Number(x.close)<=0))throw Error('Saved chart scope or digest mismatch');
   snapshot={id,digest,rows:r.bars};
   for(const x of [first,last]){x.max=String(r.bars.length-1);x.disabled=false;}
   first.value='0';last.value=String(Math.min(11,r.bars.length-1));render();
  }catch(e){if(active(id,gen,req))status.textContent=e.message;}
  finally{if(host.isConnected)load.disabled=false;}
 });
 box.append(node('h4','Map a saved chart selection'),node('p','Choose actual observed rows from an immutable owned daily chart, then preview the selected range before mapping to a sheet. No latest chart data or filled missing sessions.'),load,controls,status,chart,use);
 controls.append(firstLabel,lastLabel);host.append(box);return {invalidate};
}
"""

"""Exact owner-pinned scan Sheet range → typed cross-sectional Workbench chart."""
JS=r"""
const dockScanCrossFields={C:{field:'close',unit:'INR',label:'Stored close'},D:{field:'change_pct',unit:'percent',label:'Stored change (%)'},E:{field:'volume',unit:'reported_volume',label:'Reported volume'}};
const dockScanCrossColumns=[['instrument','instrument_identity'],['state','descriptive_state'],['close','INR'],['change_pct','percent'],['volume','reported_volume'],['day','observation_date']];
const dockScanCrossSHA=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const dockScanCrossDay=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&x>='0001-01-01'&&
 Number.isFinite(Date.parse(x+'T00:00:00Z'))&&new Date(x+'T00:00:00Z').toISOString().slice(0,10)===x;
function dockScanCrossNumber(value){
 // Literal decimal parser, no loss of precision through JS Number.
 if(typeof value!=='string'||!/^[-+]?\d{1,49}(?:\.\d{1,128})?$/.test(value))return null;
 const sign=value.startsWith('-')?-1n:1n,[a,b='']=value.replace(/^[-+]/,'').split('.');
 return {n:sign*BigInt(a+b),scale:b.length};
}
function dockScanCrossEqual(a,b){
 const x=dockScanCrossNumber(a),y=dockScanCrossNumber(b);if(!x||!y)return false;
 const scale=Math.max(x.scale,y.scale);
 return x.n*10n**BigInt(scale-x.scale)===y.n*10n**BigInt(scale-y.scale);
}
function dockScanCrossRawDecimal(value){
 if(typeof value==='number'){if(!Number.isSafeInteger(value))throw Error('Lossless scan value unavailable');value=String(value);}
 if(typeof value!=='string'||value.length>48)throw Error('Invalid scan source number');
 const m=/^([-+]?)(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d{1,3}))?$/.exec(value);
 if(!m)throw Error('Invalid scan source Decimal');const frac=m[3]||'',e=Number(m[4]||0),scale=frac.length-e;
 if(scale>128||scale<-128)throw Error('Scan source Decimal exceeds bounds');
 let digits=(m[2]+frac).replace(/^0+(?=\d)/,'');
 if(scale<=0)return m[1]+digits+'0'.repeat(-scale);
 digits=digits.padStart(scale+1,'0');return m[1]+digits.slice(0,-scale)+'.'+digits.slice(-scale);
}
async function dockScanCrossCapture(mapped,p,ctx,checked,column,first,last,current){
 const spec=dockScanCrossFields[column];
 if(!spec||!mapped||mapped.live!==false||mapped.execution_eligible!==false||!dockScanCrossSHA(mapped.evidence_sha256)||!dockScanCrossSHA(mapped.scan_page_sha256)||
    !Array.isArray(mapped.rows)||!mapped.rows.length||mapped.rows.length>12||!Array.isArray(p?.sheet_pins)||p.sheet_pins.length!==1||p.sheet_pins[0]!==mapped.report_id||
    checked?.snapshot_mode!==true||checked.live!==false||checked.execution_eligible!==false||
    replayCanonicalJSON(checked.report_ids)!==replayCanonicalJSON([mapped.report_id])||
    !Number.isSafeInteger(first)||!Number.isSafeInteger(last)||first<1||last<first||last>mapped.rows.length||!Array.isArray(ctx?.members))
  throw Error('Select exact pinned scan Sheet and original row range');
 const members=new Set(ctx.members.map(x=>x.exchange+':'+x.symbol)),seen=new Set(),rows=[];let commonDay=null;
 for(let index=first;index<=last;index++){
  const row=mapped.rows[index-1],key=row?.exchange+':'+row?.symbol;
  if(!row||!['NSE','BSE'].includes(row.exchange)||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(row.symbol)||!members.has(key)||seen.has(key)||
     !['match','no_match','unknown'].includes(row.state)||!dockScanCrossSHA(row.observation_sha256)||
     row.day!==null&&!dockScanCrossDay(row.day)||!dockLinkedHighlightMatches(mapped,p,index-1,'scan',checked))
   throw Error('Selected mapped scan row is foreign, ambiguous or changed');
  seen.add(key);const rowSHA=await dockSheetReturnDigest(row);if(!current())return null;
  const fields={};
  for(const [j,[field,unit]] of dockScanCrossColumns.entries()){
   const cell='ABCDEF'[j]+index,expected=mapped.cells[cell],refs=mapped.lineage?.[cell],verified=checked.lineage?.[cell],v=checked.cells?.[cell];
   const ref={exchange:row.exchange,symbol:row.symbol,field:'SCAN_'+field.toUpperCase(),unit,day:row.day??null,fetched_at:row.fetched_at??null,
    report_id:mapped.report_id,evidence_sha256:mapped.evidence_sha256,scan_page_sha256:mapped.scan_page_sha256,scan_row_sha256:rowSHA,observation_sha256:row.observation_sha256};
   if(!Array.isArray(refs)||refs.length!==1||replayCanonicalJSON(refs[0])!==replayCanonicalJSON(ref)||
      !Array.isArray(verified)||verified.length!==1||replayCanonicalJSON(verified[0])!==replayCanonicalJSON(ref)||
      v?.error!==null||typeof expected!=='string')throw Error('Exact scan cell lineage no longer matches');
   const raw=field==='instrument'?key:field==='state'?row.state:row[field];
   if(raw===null||raw===undefined){
    if(expected!=='Unavailable'||v.value!=='Unavailable')throw Error('Unavailable scan cell cannot carry a value');
   }else if(['close','change_pct','volume'].includes(field)){
    if(!dockScanCrossEqual(expected,dockScanCrossRawDecimal(raw))||!dockScanCrossEqual(expected,v.value))throw Error('Exact scan Decimal no longer matches');
   }else if(expected!==raw||v.value!==raw)throw Error('Exact scan identity or date changed');
   fields[field]={cell,source_sha256:await dockSheetReturnDigest({ref,literal:expected})};if(!current())return null;
  }
  const value=row[spec.field]===null||row[spec.field]===undefined?null:mapped.cells[column+index];
  if(value!==null){
   const q=dockScanCrossNumber(value);
   if(!q||!dockScanCrossDay(row.day)||spec.field==='close'&&q.n<=0n||
      spec.field==='volume'&&(q.n<0n||q.n%10n**BigInt(q.scale)!==0n))throw Error('Selected scan measure unavailable in the stated unit');
   if(commonDay!==null&&row.day!==commonDay)throw Error('Known observations have different retained days; no comparable cross-section');
   commonDay=row.day;
  }
  rows.push({original_row:index,instrument:key,state:row.state,day:row.day??null,acquired_at:row.fetched_at??null,value,
    cell:column+index,scan_row_sha256:rowSHA,observation_sha256:row.observation_sha256,fields});
 }
 const receipt={version:'typed_scan_cross_section_v1',report_id:mapped.report_id,source_evidence_sha256:mapped.evidence_sha256,
  scan_page_sha256:mapped.scan_page_sha256,sheet_id:p.id,column,field:spec.field,unit:spec.unit,first,last,observed_day:commonDay,rows,
  known_count:rows.filter(x=>x.value!==null).length,unavailable_count:rows.filter(x=>x.value===null).length,live:false,execution_eligible:false,
  method:'Exact selected mapped scan rows, one measure and one retained known observation day. Descriptive cross-section only, no aggregate, whole-market, current quote or session certification.'};
 return {...receipt,evidence_sha256:await dockSheetReturnDigest(receipt)};
}
function dockScanCrossChart(host,r){
 const spec=dockScanCrossFields[r.column],rows=r.rows,values=rows.filter(x=>x.value!==null).map(x=>dockScanCrossNumber(x.value));
 host.append(node('h4',spec.label+' · '+r.unit),node('p',r.method),
  node('p','Retained known day '+(r.observed_day??'Unavailable')+' · '+r.known_count+' known / '+r.unavailable_count+' unavailable'),
  node('p','Source receipt SHA-256 '+r.source_evidence_sha256),node('p','Scan page SHA-256 '+r.scan_page_sha256),node('p','Selected cross-section SHA-256 '+r.evidence_sha256));
 if(values.length){
  const scale=Math.max(...values.map(x=>x.scale)),exact=q=>q.n*10n**BigInt(scale-q.scale),nums=values.map(exact);
  const lo=nums.reduce((a,b)=>a<b?a:b,0n),hi=nums.reduce((a,b)=>a>b?a:b,0n),span=hi-lo||1n;
  const x=v=>164+Number((v-lo)*42000n/span)/100;
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 620 '+(rows.length*32+28));svg.setAttribute('role','img');svg.setAttribute('aria-label','Exact selected pinned scan cross-section '+spec.label);
  svg.classList.add('dock-curve');
  function elem(tag,attrs,txt){const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(txt!==undefined)e.textContent=txt;svg.append(e);return e;}
  const zero=x(0n);elem('line',{x1:zero,x2:zero,y1:4,y2:rows.length*32+10,stroke:'currentColor','stroke-opacity':'.35'});
  rows.forEach((row,i)=>{
   const y=20+i*32;elem('text',{x:2,y:y+4,fill:'currentColor','font-size':10},row.instrument);
   if(row.value===null){elem('text',{x:166,y:y+4,fill:'currentColor','font-size':10},'Unavailable');return;}
   const n=exact(dockScanCrossNumber(row.value)),v=x(n),color=n<0n?'#f87171':'#10b981';
   const mark=n===0n||v===zero?elem('circle',{cx:zero,cy:y,r:3,fill:color}):
    elem('rect',{x:Math.min(v,zero),y:y-7,width:Math.abs(v-zero),height:14,fill:color});
   const title=document.createElementNS('http://www.w3.org/2000/svg','title');title.textContent=row.instrument+' · '+row.value+' '+r.unit;mark.append(title);
  });host.append(svg);
 }else host.append(node('p','No known selected values; no chart or synthetic zero.'));
 labTable(host,['Original row','Instrument','Scan state',spec.label+' ('+r.unit+')','Observed day','Acquired','Sheet cell','Source row SHA-256','Observation SHA-256'],
  rows.map(x=>[x.original_row,x.instrument,x.state,x.value??'Unavailable',x.day??'Unavailable',x.acquired_at??'Unavailable',x.cell,x.scan_row_sha256,x.observation_sha256]));
}
function dockScanCrossView(host,l,dest,mapped,stillSelected){
 const box=node('section',''),status=node('p',''),out=node('div','');status.setAttribute('role','status');
 box.append(node('h4','Capture mapped scan range as typed cross-section'),node('p','Read-only; choose an original pinned scan Sheet and one measure. Same retained observation day for all known rows; missing values never become zero.'));
 if(typeof dockCurrent!=='function'||typeof dockTypedPivotViews==='undefined'){box.append(node('p','Typed capture requires mounted Workbench.'));host.append(box);return;}
 const measure=node('select',''),first=node('input',''),last=node('input','');
 measure.setAttribute('aria-label','Scan cross-section measure');
 measure.append(...Object.entries(dockScanCrossFields).map(([key,v])=>new Option(v.label+' ('+v.unit+')',key)));
 for(const [el,label,value] of [[first,'First original scan row','1'],[last,'Last original scan row',String(mapped.rows.length)]]){
  el.type='number';el.min='1';el.max=String(mapped.rows.length);el.step='1';el.value=value;el.setAttribute('aria-label',label);
 }
 const gen=epoch,mutation=dockMutation;
 let rev=0,busy=false,retired=false;
 const active=()=>!retired&&gen===epoch&&mutation===dockMutation&&dockCurrent()===l&&stillSelected()&&box.isConnected&&box.getClientRects().length&&!document.hidden;
 const target=()=>l.panels.find(p=>p.tool==='sheet'&&p.id===dest.value);
 const selected=()=>[measure.value,first.value,last.value];
 const stamp=p=>replayCanonicalJSON([p.cells,p.sheet_pins,p.sheet_settings??null,dockPanelContext(p,l)]);
 function invalidate(){rev++;out.replaceChildren();status.textContent='Choose exact pinned Sheet and original row range, then capture.';}
 function clear(){retired=true;invalidate();status.textContent='Research selection changed; preview exact mapping again.';capture.disabled=true;}
 const capture=dockButton('Capture exact pinned scan cross-section',async()=>{
  if(busy||!active())return;invalidate();
  const p=target();if(!p||!Array.isArray(p.sheet_pins)||p.sheet_pins.length!==1||p.sheet_pins[0]!==mapped.report_id){status.textContent='Choose original exact pinned scan Sheet; no mutation.';return;}
  const [column,a,b]=selected(),f=Number(a),z=Number(b),q=++rev,s=stamp(p),ctx=dockPanelContext(p,l);
  const current=()=>q===rev&&active()&&target()===p&&stamp(p)===s&&replayCanonicalJSON(selected())===replayCanonicalJSON([column,a,b]);
  if(!a||!b||!Number.isSafeInteger(f)||!Number.isSafeInteger(z)||f<1||z<f||z>mapped.rows.length){status.textContent='Choose valid original scan row indices.';return;}
  busy=true;capture.disabled=true;
  try{
   status.textContent='Rechecking exact existing owner Sheet evidence…';
   const body={kind:l.kind,members:ctx.members,cells:structuredClone(p.cells),report_ids:[mapped.report_id]};
   if(p.sheet_settings!==undefined)body.sheet_settings=structuredClone(p.sheet_settings);
   const checked=await api('/api/workspace/labs/sheet/snapshot',body);if(!current())return;
   const receipt=await dockScanCrossCapture(mapped,p,ctx,checked,column,f,z,current);if(!receipt||!current())return;
   dockScanCrossChart(out,receipt);status.textContent='Verified '+receipt.rows.length+' selected typed scan rows · no source or Sheet edits.';
  }catch(e){if(current())status.textContent=e.message;}
  finally{busy=false;if(box.isConnected&&!retired)capture.disabled=false;}
 });
 measure.onchange=first.oninput=last.oninput=invalidate;
 const labeled=(text,el)=>{const label=node('label',text);label.append(el);return label;};
 box.append(labeled('Measure',measure),labeled('First original scan row',first),labeled('Last original scan row',last),capture,status,out);host.append(box);invalidate();
 for(const view of dockTypedPivotViews)if(!view.box.isConnected)dockTypedPivotViews.delete(view);dockTypedPivotViews.add({box,clear});
}
"""

"""Browser controls for private saved research artifacts; no trading endpoints."""
from .lab_workbook_import import JS as VISIBLE_WORKBOOK_JS
from .lab_linked_highlights import JS as LINKED_HIGHLIGHTS_JS
from .lab_sheet_model_iv import JS as SHEET_MODEL_IV_JS
from .lab_pinned_chart_range import JS as PINNED_CHART_RANGE_JS
from .lab_notebook_search import JS as NOTEBOOK_SEARCH_JS
from . import lab_portfolio_scenario_risk
JS = r"""
function dockReportPicker(host,action,filter=()=>true){
 const select=node('select',''),status=node('p','');select.setAttribute('aria-label','Saved research snapshot');
 const load=dockButton('Load saved research snapshots',async()=>{
  const gen=epoch;load.disabled=true;
  try{const r=await api('/api/workspace/research/library');if(gen!==epoch||!host.isConnected)return;
   select.replaceChildren(new Option('Select saved research',''));
   for(const x of r.items.filter(filter))select.append(new Option(x.exchange+':'+x.symbol+' · '+x.timeframe+' · '+(x.as_of||'unknown'),x.report_id));
   status.textContent='Authorized saved reports only';
  }catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}
  finally{if(host.isConnected)load.disabled=false;}
 });
 host.append(load,select,status);return {select,status,choose:()=>{if(select.value)action(select.value,status);}};
}
function dockNotebookBlocks(host,m,touch){
 const region=node('section',''),list=node('div',''),status=node('p','');region.append(node('h4','Structured notebook'),node('p','Literal text only; headings and tables never execute Markdown, HTML or formulas.'));
 function add(block){if((m.blocks||[]).length>=8){status.textContent='Maximum eight blocks';return;}m.blocks=[...(m.blocks||[]),block];touch();show();}
 function show(){list.replaceChildren();for(const [i,b] of (m.blocks||[]).entries()){
  const box=node('fieldset','');box.append(node('legend',b.kind+' '+(i+1)));
  if(b.kind==='table'){
   const wrapper=node('div','');wrapper.style.overflowX='auto';const table=node('table','');
   for(const [r,row] of b.rows.entries()){const tr=table.insertRow();for(const [c,value] of row.entries()){
    const cell=tr.insertCell(),input=node('input','');input.type='text';input.maxLength=80;input.value=value;input.setAttribute('aria-label','Table '+(i+1)+' row '+(r+1)+' column '+(c+1));input.dataset.notebookFindKey='block-'+i+'-r-'+r+'-c-'+c;input.oninput=()=>{row[c]=input.value;touch();};cell.append(input);
   }}wrapper.append(table);box.append(wrapper,dockButton('Add table row',()=>{if(b.rows.length<8){b.rows.push(Array(b.rows[0].length).fill(''));touch();show();}}),dockButton('Add table column',()=>{if(b.rows[0].length<4){b.rows.forEach(r=>r.push(''));touch();show();}}),dockButton('Remove last row',()=>{if(b.rows.length>1){b.rows.pop();touch();show();}}),dockButton('Remove last column',()=>{if(b.rows[0].length>1){b.rows.forEach(r=>r.pop());touch();show();}}));
  }else{const input=node(b.kind==='heading'?'input':'textarea','');input.maxLength=b.kind==='heading'?120:500;input.value=b.text;input.setAttribute('aria-label',(b.kind==='heading'?'Heading ':'Paragraph ')+(i+1));input.dataset.notebookFindKey='block-'+i;input.oninput=()=>{b.text=input.value;touch();};box.append(input);}
  box.append(dockButton('Remove block '+(i+1),()=>{m.blocks.splice(i,1);touch();show();}));list.append(box);
 }}
 region.append(dockButton('Add heading',()=>add({kind:'heading',text:''})),dockButton('Add paragraph',()=>add({kind:'paragraph',text:''})),dockButton('Add table',()=>add({kind:'table',rows:[['',''],['','']]})),status,list);host.append(region);show();
}
const DOCK_ATTACHMENT_TYPES={txt:'text/plain',csv:'text/csv',pdf:'application/pdf',png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg'};
const DOCK_ATTACHMENT_BASE='/api/workspace/labs/attachments';
function dockAttachmentMeta(m,scope){
 return m&&m.project_id===scope.project_id&&m.lab_id===scope.lab_id&&m.panel_id===scope.panel_id&&
  /^[a-f0-9-]{36}$/.test(m.attachment_id||'')&&typeof m.filename==='string'&&m.filename.length<=120&&
  !/[\\/]/.test(m.filename)&&DOCK_ATTACHMENT_TYPES[m.filename.split('.').at(-1).toLowerCase()]===m.content_type&&
  Number.isSafeInteger(m.size_bytes)&&m.size_bytes>0&&m.size_bytes<=262144&&
  /^[a-f0-9]{64}$/.test(m.sha256||'')&&Number.isSafeInteger(m.layout_revision)&&m.layout_revision>0;
}
function dockAttachmentBase64(bytes){let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(binary);}
async function dockAttachmentHash(bytes){return [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');}
function dockNotebookAttachments(host,p){
 const region=node('section','');region.dataset.notebookAttachments='true';const list=node('div',''),status=node('p','');status.setAttribute('role','status');
 const file=node('input','');file.type='file';file.accept='.txt,.csv,.pdf,.png,.jpg,.jpeg';file.setAttribute('aria-label','Notebook attachment file');
 region.append(node('h4','Private notebook attachments'),node('p','Save this workspace or named project first. TXT/CSV/PDF/PNG/JPEG, max 256 KiB each. Download only; do not attach secrets.'),file);
 let busy=false,viewKey=null,pending=null;
 const scope=()=>({project_id:dockProject?.project_id??null,lab_id:dockCurrent()?.id,panel_id:p.id});
 const revision=()=>dockProject?.revision??dockVersion;
 const key=()=>JSON.stringify([scope(),revision()]);
 const current=(gen,k)=>gen===epoch&&region.isConnected&&key()===k;
 const reset=()=>{const k=key();if(k!==viewKey){viewKey=k;list.replaceChildren();status.textContent='Refresh attachments for the saved notebook scope.';pending=null;file.value='';}};
 region.addEventListener('dock-attachment-scope',reset);
 async function refresh(){reset();if(busy)return;busy=true;const gen=epoch,k=key(),selected=scope();
  try{const r=await api(DOCK_ATTACHMENT_BASE+'/list',selected);if(!current(gen,k))return;
   if(!Array.isArray(r.items)||r.items.length>8||r.items.some(m=>!dockAttachmentMeta(m,selected)))throw Error('Attachment scope mismatch');
   list.replaceChildren();for(const m of r.items){const row=node('div','');row.append(node('p',m.filename+' · '+m.size_bytes+' bytes · saved revision '+m.layout_revision),node('code',m.sha256),dockButton('Download '+m.filename,async()=>{
    if(busy||!current(gen,k))return;busy=true;try{const r=await api(DOCK_ATTACHMENT_BASE+'/read',{attachment_id:m.attachment_id});if(!current(gen,k))return;
     if(!dockAttachmentMeta(r,selected)||r.attachment_id!==m.attachment_id||r.sha256!==m.sha256||r.filename!==m.filename||r.content_type!==m.content_type||r.layout_revision!==m.layout_revision||r.size_bytes!==m.size_bytes||r.download_only!==true||typeof r.data!=='string'||r.data.length>349528)throw Error('Attachment receipt mismatch');
     const bytes=Uint8Array.from(atob(r.data),c=>c.charCodeAt(0));if(bytes.length!==m.size_bytes||await dockAttachmentHash(bytes)!==m.sha256)throw Error('Attachment checksum mismatch');
     if(current(gen,k))dockVerifiedNotebookDownload(m,bytes);
    }catch(e){if(current(gen,k))status.textContent=e.message;}finally{busy=false;}
   }),dockButton('Delete '+m.filename,async()=>{
    if(busy||!current(gen,k)||!confirm('Permanently delete this private notebook attachment?'))return;busy=true;
    try{const r=await api(DOCK_ATTACHMENT_BASE+'/delete',{attachment_id:m.attachment_id,sha256:m.sha256});if(current(gen,k)){if(r?.deleted!==true||r.attachment_id!==m.attachment_id)throw Error('Attachment deletion receipt mismatch');row.remove();status.textContent='Attachment deleted';}}
    catch(e){if(current(gen,k))status.textContent=e.message;}finally{busy=false;}
   }));list.append(row);}status.textContent=r.items.length+' private attachment(s)';
  }catch(e){if(current(gen,k))status.textContent=e.message;}finally{busy=false;}
 }
 region.append(dockButton('Upload selected attachment',async()=>{
  if(busy)return;const chosen=file.files?.[0],gen=epoch,k=key(),selected=scope(),rev=revision();if(!chosen)return;
  if(!Number.isSafeInteger(rev)||rev<1){status.textContent='Save the notebook before uploading.';return;}
  const type=DOCK_ATTACHMENT_TYPES[chosen.name.split('.').at(-1).toLowerCase()];if(!type||chosen.type&&chosen.type!==type||chosen.size<1||chosen.size>262144){status.textContent='Unsupported file or size';return;}
  busy=true;let uploaded=false;try{const bytes=new Uint8Array(await chosen.arrayBuffer()),hash=await dockAttachmentHash(bytes);if(!current(gen,k)||file.files?.[0]!==chosen)return;
   const idKey=JSON.stringify([k,chosen.name,type,hash]);if(pending?.key!==idKey)pending={key:idKey,id:dockId()};
   const r=await api(DOCK_ATTACHMENT_BASE+'/create',{...selected,revision:rev,attachment_id:pending.id,filename:chosen.name,content_type:type,data:dockAttachmentBase64(bytes)});
   if(!current(gen,k))return;if(!dockAttachmentMeta(r,selected)||r.attachment_id!==pending.id||r.sha256!==hash||r.filename!==chosen.name||r.content_type!==type||r.size_bytes!==bytes.length||r.layout_revision!==rev)throw Error('Attachment upload receipt mismatch');
   pending=null;file.value='';uploaded=true;
  }catch(e){if(current(gen,k))status.textContent=e.message+' · refresh before retrying.';}
  finally{busy=false;if(uploaded&&current(gen,k))await refresh();}
 }),dockButton('Refresh attachments',refresh),status,list);host.append(region);reset();
}
const dockCitationStrategyKey=x=>x.strategy_id+'|'+x.snapshot_hash;
const dockCitationStrategySelected=(items,key)=>items.find(x=>dockCitationStrategyKey(x)===key)||null;
function dockNotebookCitations(host,m,touch){
 const region=node('section',''),list=node('div',''),status=node('p','');region.append(node('h4','Exact saved citations'),node('p','Private read-only identities. Retained scan matches are not scan definitions, market forecasts or trades. Chart annotations are exact saved revisions, not market evidence; pre-retention history is unavailable.'));
 const key=x=>JSON.stringify(Object.keys(x).sort().map(k=>[k,x[k]])),hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x),uuid=x=>typeof x==='string'&&/^[a-f0-9-]{36}$/.test(x),stamp=x=>typeof x==='string'&&Number.isFinite(Date.parse(x));
 const caption=x=>x.kind==='strategy_revision'?'Strategy revision '+x.strategy_id+' · '+x.snapshot_hash:
  x.kind==='backtest_run'?'Completed historical run '+x.run_id+' · '+x.snapshot_hash+' · '+x.created_at:
  x.kind==='scan_definition'?'Saved scan definition (not match) '+x.scan_id+' · '+x.digest+' · '+x.created_at:
  x.kind==='scan_match'?'Retained scan match '+x.instrument_id+' · '+x.report_id+' · '+x.row_sha256:
  x.kind==='chart_drawing_revision'?'Chart drawing revision '+x.instrument_id+' · '+x.revision+' · '+x.evidence_sha256:
  (x.kind==='research_range'?'Stored daily range '+x.first+' to '+x.last:'Saved research snapshot')+' · '+x.report_id+' · '+x.evidence_sha256+' · '+x.created_at;
 function add(x){if((m.citations||[]).length>=8){status.textContent='Maximum eight citations';return;}if((m.citations||[]).some(r=>key(r)===key(x)))return;
  m.citations=[...(m.citations||[]),x];touch();show();status.textContent='Linked exact saved identity';}
 function show(){list.replaceChildren();for(const [i,x] of (m.citations||[]).entries()){
  const detail=node('p','');list.append(node('p',caption(x)),dockButton('Inspect citation '+(i+1),async()=>{const gen=epoch,ref=x;
   const current=()=>gen===epoch&&host.isConnected&&detail.isConnected&&(m.citations||[]).includes(ref);
   try{let message;
    if(x.kind==='strategy_revision'){const r=await api('/api/workspace/labs/citations/strategy',{strategy_id:x.strategy_id,snapshot_hash:x.snapshot_hash});if(r.strategy_id!==x.strategy_id||r.snapshot_hash!==x.snapshot_hash||r.execution_eligible!==false)throw Error('Citation scope mismatch');message='Read-only saved identity · '+r.instrument+' · '+r.case_count+' case(s)'+(r.archived?' · archived':'')+' · execution not evaluated';}
    else if(x.kind==='backtest_run'){const r=await api('/api/workspace/backtest/report',{run_id:x.run_id});if(r.run_id!==x.run_id||r.strategy_id!==x.strategy_id||r.snapshot_hash!==x.snapshot_hash||r.execution_eligible!==false)throw Error('Citation scope mismatch');message='Retained historical simulation · '+(r.result?.stats?.all?.trades??'unknown')+' trades · no live fill claim';}
    else if(x.kind==='scan_definition'){const r=await api('/api/workspace/scans/library'),item=r.items.find(y=>y.scan_id===x.scan_id&&y.digest===x.digest&&y.created_at===x.created_at);if(!item)throw Error('Definition archived or unavailable');message='Saved criteria only: '+item.name;}
    else if(x.kind==='chart_drawing_revision'){const r=await inspectTyped(x);message='Historical drawing annotations · revision '+x.revision+' · '+r.drawings.length+' drawing(s) · '+r.drawings.map(d=>d.kind+': '+d.anchors.map(a=>a.time_ms+' @ '+a.price).join(', ')).join('; ')+' · not market evidence';}
    else if(x.kind==='scan_match'){const r=await inspectTyped(x);message='Retained exact scan match · '+r.row.exchange+':'+r.row.symbol+' · '+(r.row.day||'unknown day')+' · observation SHA-256 '+r.row.observation_sha256+' · page SHA-256 '+r.scan_page_sha256+' · no rescan or trade';}
    else{const r=await api('/api/workspace/research/read',{report_id:x.report_id});if(r.report_id!==x.report_id||r.evidence_sha256!==x.evidence_sha256||r.created_at!==x.created_at)throw Error('Citation scope mismatch');
     if(x.kind==='research_range'){const rows=r.report?.bars;if(r.report?.timeframe!=='daily'||!rows?.some(b=>b.day===x.first)||!rows?.some(b=>b.day===x.last))throw Error('Citation range mismatch');message='Stored daily range · '+rows.filter(b=>b.day>=x.first&&b.day<=x.last).length+' observed bars · no gap filling';}
     else message='Immutable saved source · '+r.report.exchange+':'+r.report.symbol+' · '+r.report.timeframe;}
    if(current())detail.textContent=message;
   }catch(e){if(current())detail.textContent=e.message;}
  }),dockButton('Unlink citation '+(i+1),()=>{m.citations=m.citations.filter(r=>r!==x);touch();show();}),detail);
 }}
 async function inspectTyped(x){
  const {kind,...body}=x,r=await api('/api/workspace/labs/citations/'+(kind==='scan_match'?'scan-match':'chart-drawing'),body);
  if(!r.ref||key(r.ref)!==key(x)||r.private!==true||r.execution_eligible!==false)throw Error('Citation scope mismatch');
  if(kind==='scan_match'&&(!r.row||r.row.state!=='match'||r.row.instrument_id!==x.instrument_id||!hash(r.scan_page_sha256)))throw Error('Match mismatch');
  if(kind==='chart_drawing_revision'&&(!Array.isArray(r.drawings)||r.drawings.length>32))throw Error('Drawing mismatch');
  return r;
 }
 const [firstLabel,first]=dockField('Citation first observed day','date',''),[lastLabel,last]=dockField('Citation last observed day','date','');
 const report=dockReportPicker(region,async(id,info)=>{const gen=epoch,start=first.value,end=last.value;try{const r=await api('/api/workspace/research/read',{report_id:id});if(gen!==epoch||!host.isConnected||report.select.value!==id||first.value!==start||last.value!==end)return;
  if(r.report_id!==id||!hash(r.evidence_sha256)||!stamp(r.created_at))throw Error('Citation scope mismatch');
  const base={report_id:id,evidence_sha256:r.evidence_sha256,created_at:r.created_at};
  if(start||end){const rows=r.report?.bars;if(!start||!end||start>end||r.report?.timeframe!=='daily'||!rows?.some(b=>b.day===start)||!rows?.some(b=>b.day===end))throw Error('Choose exact observed first/last daily dates');add({kind:'research_range',...base,first:start,last:end});}
  else add({kind:'research_snapshot',...base});
 }catch(e){if(gen===epoch&&host.isConnected)info.textContent=e.message;}});
 region.querySelector('button').textContent='Load citation research snapshots';report.select.setAttribute('aria-label','Citation saved research snapshot');region.append(firstLabel,lastLabel,dockButton('Link exact research citation',report.choose));
 const strategy=node('select',''),runs=node('select',''),scan=node('select','');strategy.setAttribute('aria-label','Citation saved strategy revision');runs.setAttribute('aria-label','Citation completed run');scan.setAttribute('aria-label','Citation saved scan definition');
 let strategies=[],runItems=[],scanItems=[],request=0;
 const charts=node('select',''),scanReport=node('select',''),matches=node('select','');
 charts.setAttribute('aria-label','Citation chart drawing revision');scanReport.setAttribute('aria-label','Citation retained scan dataset');matches.setAttribute('aria-label','Citation retained scan match');
 let chartItems=[],scanReports=[],matchItems=[];
 const chartKey=x=>x.instrument_id+'|'+x.revision+'|'+x.evidence_sha256;
 const matchKey=x=>x.instrument_id+'|'+x.row_sha256;
 const chartChoice=()=>chartItems.find(x=>chartKey(x)===charts.value),matchChoice=()=>matchItems.find(x=>matchKey(x)===matches.value);
 charts.onchange=matches.onchange=()=>{request++;};
 scanReport.onchange=()=>{request++;matchItems=[];matches.replaceChildren();};
 async function linkTyped(selected){const x=selected();if(!x)return;const gen=epoch,rq=++request;
  try{await inspectTyped(x);if(gen===epoch&&rq===request&&host.isConnected&&selected()===x)add(x);}
  catch(e){if(gen===epoch&&rq===request&&host.isConnected)status.textContent=e.message;}
 }
 const selected=()=>dockCitationStrategySelected(strategies,strategy.value);
 strategy.onchange=()=>{request++;runs.replaceChildren();runItems=[];};
 region.append(dockButton('Load citation strategies',async()=>{const gen=epoch,rq=++request;try{const r=await api('/api/workspace/strategies');if(gen!==epoch||rq!==request||!host.isConnected)return;
  strategies=(r.items||[]).filter(x=>uuid(x.strategy_id)&&hash(x.snapshot_hash)).slice(0,100);strategy.replaceChildren(new Option('Choose saved revision',''),...strategies.map(x=>new Option(x.name+' · '+x.snapshot_hash.slice(0,12),dockCitationStrategyKey(x))));runs.replaceChildren();runItems=[];
 }catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}}),strategy,dockButton('Link strategy citation',async()=>{const x=selected();if(!x)return;const gen=epoch,rq=++request;try{const r=await api('/api/workspace/labs/citations/strategy',{strategy_id:x.strategy_id,snapshot_hash:x.snapshot_hash});if(gen!==epoch||rq!==request||!host.isConnected||selected()!==x)return;
  if(r.strategy_id!==x.strategy_id||r.snapshot_hash!==x.snapshot_hash||r.execution_eligible!==false)throw Error('Citation scope mismatch');add({kind:'strategy_revision',strategy_id:x.strategy_id,snapshot_hash:x.snapshot_hash});
 }catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}}),dockButton('Load citation completed runs',async()=>{const x=selected();if(!x)return;const gen=epoch,rq=++request;try{const r=await api('/api/workspace/backtest/reports',{strategy_id:x.strategy_id,snapshot_hash:x.snapshot_hash});if(gen!==epoch||rq!==request||!host.isConnected||selected()!==x)return;
  runItems=(r.items||[]).filter(y=>uuid(y.run_id)&&stamp(y.created_at)).slice(0,100);runs.replaceChildren(new Option('Choose completed historical run',''),...runItems.map(y=>new Option(y.created_at+' · '+y.run_id,y.run_id)));
 }catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}}),runs,dockButton('Link completed run citation',()=>{const x=selected(),r=runItems.find(y=>y.run_id===runs.value);if(x&&r)add({kind:'backtest_run',run_id:r.run_id,strategy_id:x.strategy_id,snapshot_hash:x.snapshot_hash,created_at:r.created_at});}),dockButton('Load citation saved scans',async()=>{const gen=epoch,rq=++request;try{const r=await api('/api/workspace/scans/library');if(gen!==epoch||rq!==request||!host.isConnected)return;
  scanItems=(r.items||[]).filter(x=>uuid(x.scan_id)&&hash(x.digest)&&stamp(x.created_at)).slice(0,100);scan.replaceChildren(new Option('Choose saved definition',''),...scanItems.map(x=>new Option(x.name,x.scan_id)));
 }catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}}),scan,dockButton('Link saved scan definition citation',()=>{const x=scanItems.find(y=>y.scan_id===scan.value);if(x)add({kind:'scan_definition',scan_id:x.scan_id,digest:x.digest,created_at:x.created_at});}),status,list);
 region.append(dockButton('Load citation chart revisions',async()=>{const gen=epoch,rq=++request;try{
  const r=await api('/api/workspace/labs/citations/chart-drawings');if(gen!==epoch||rq!==request||!host.isConnected)return;
  if(r.private!==true||r.execution_eligible!==false||!Array.isArray(r.items)||r.items.length>100)throw Error('Invalid chart revision library');
  chartItems=r.items.filter(x=>x.kind==='chart_drawing_revision'&&uuid(x.instrument_id)&&Number.isSafeInteger(x.revision)&&x.revision>0&&hash(x.evidence_sha256)&&stamp(x.created_at));
  charts.replaceChildren(new Option('Choose chart revision',''),...chartItems.map(x=>new Option(x.instrument_id+' · revision '+x.revision+' · '+x.created_at,chartKey(x))));
 }catch(e){if(gen===epoch&&rq===request&&host.isConnected)status.textContent=e.message;}}),charts,dockButton('Link chart revision citation',()=>linkTyped(chartChoice)),
 dockButton('Load citation retained scan datasets',async()=>{const gen=epoch,rq=++request;try{
  const r=await api('/api/workspace/research/library');if(gen!==epoch||rq!==request||!host.isConnected)return;
  scanReports=(r.items||[]).filter(x=>x.timeframe==='scan_result'&&uuid(x.report_id)&&hash(x.digest)).slice(0,100);
  scanReport.replaceChildren(new Option('Choose retained dataset',''),...scanReports.map(x=>new Option(x.symbol+' · '+x.created_at,x.report_id)));matchItems=[];matches.replaceChildren();
 }catch(e){if(gen===epoch&&rq===request&&host.isConnected)status.textContent=e.message;}}),scanReport,
 dockButton('Load citation retained matches',async()=>{const id=scanReport.value,src=scanReports.find(x=>x.report_id===id);if(!src)return;const gen=epoch,rq=++request;
  try{const r=await api('/api/workspace/labs/citations/scan-matches',{report_id:id});if(gen!==epoch||rq!==request||!host.isConnected||scanReport.value!==id)return;
   if(r.private!==true||r.execution_eligible!==false||!Array.isArray(r.items)||r.items.length>12)throw Error('Invalid retained matches');
   const exact=r.items.filter(m=>m.ref?.kind==='scan_match'&&m.ref.report_id===id&&m.ref.evidence_sha256===src.digest&&uuid(m.ref.instrument_id)&&hash(m.ref.row_sha256)&&stamp(m.ref.created_at)&&m.row?.state==='match'&&m.row.instrument_id===m.ref.instrument_id);
   if(exact.length!==r.items.length)throw Error('Match scope mismatch');
   matchItems=exact.map(m=>m.ref);matches.replaceChildren(new Option('Choose retained match',''),...exact.map(m=>new Option(m.row.exchange+':'+m.row.symbol+' · '+m.row.day+' · '+m.ref.row_sha256.slice(0,12),matchKey(m.ref))));
   status.textContent=matchItems.length?matchItems.length+' exact retained match(es)':'No match in this retained selected dataset';
  }catch(e){if(gen===epoch&&rq===request&&host.isConnected)status.textContent=e.message;}}),matches,dockButton('Link retained scan match citation',()=>linkTyped(matchChoice)));
 host.append(region);show();
}
function dockNotebook(host,p){
 const area=node('textarea','');area.maxLength=1000;area.value=p.note;area.setAttribute('aria-label','Research note');area.dataset.notebookFindKey='note';area.oninput=()=>{p.note=area.value;dockTouch();find.refresh();};host.append(area);
 const m=p.notebook??{title:'',tags:[],hypothesis:'',decision:'',tasks:[],reports:[]};
 const find=dockNotebookSearch(host,p,m);
 const touch=()=>{p.notebook=m;dockTouch();find.refresh();};
 const [titleLabel,title]=dockField('Notebook title','text',m.title,{maxlength:'80'}),[tagsLabel,tags]=dockField('Notebook tags','text',m.tags.join(', '),{maxlength:'263'});
 title.dataset.notebookFindKey='title';tags.dataset.notebookFindKey='tags';title.onchange=()=>{m.title=title.value;touch();};tags.onchange=()=>{const t=tags.value.split(',').map(x=>x.trim()).filter(Boolean);if(t.length<=8&&t.every(x=>x.length<=32)&&new Set(t.map(x=>x.toLowerCase())).size===t.length){m.tags=t;touch();}else tags.value=m.tags.join(', ');};host.append(titleLabel,tagsLabel);
 for(const [key,label] of [['hypothesis','Research hypothesis'],['decision','Decision journal']]){
  const a=node('textarea','');a.maxLength=500;a.value=m[key];a.setAttribute('aria-label',label);a.dataset.notebookFindKey=key;a.oninput=()=>{m[key]=a.value;touch();};const box=node('label',label);box.append(a);host.append(box);
 }
 const tasks=node('div',''),[taskLabel,task]=dockField('Checklist item','text','',{maxlength:'120'});
 function showTasks(){tasks.replaceChildren();for(const [i,t] of m.tasks.entries()){
  const c=node('input','');c.type='checkbox';c.checked=t.done;c.setAttribute('aria-label',t.text);c.dataset.notebookFindKey='task-'+i;c.onchange=()=>{t.done=c.checked;touch();};const label=node('label',t.text);label.prepend(c);tasks.append(label,dockButton('Remove task '+(i+1),()=>{m.tasks.splice(i,1);touch();showTasks();}));}}
 host.append(taskLabel,dockButton('Add checklist item',()=>{if(task.value.trim()&&m.tasks.length<10){m.tasks.push({text:task.value.trim(),done:false});task.value='';touch();showTasks();}}),tasks);showTasks();
 dockNotebookBlocks(host,m,touch);
 dockNotebookAttachments(host,p);
 dockNotebookCitations(host,m,touch);
 const refs=node('div','');
 function showRefs(){refs.replaceChildren();for(const id of m.reports){const detail=node('div','');refs.append(node('p','Saved evidence '+id),dockButton('Open evidence '+id.slice(0,8),async()=>{
  const gen=epoch;try{const r=await api('/api/workspace/research/read',{report_id:id});if(gen!==epoch||!host.isConnected||!detail.isConnected)return;detail.replaceChildren();labTable(detail,['Instrument','As of','Evidence hash'],[[r.report.symbol,r.report.as_of,r.evidence_sha256]]);}catch(e){if(gen===epoch&&detail.isConnected)detail.textContent=e.message;}
 }),dockButton('Unlink '+id.slice(0,8),()=>{m.reports=m.reports.filter(x=>x!==id);touch();showRefs();}),detail);}}
 const picker=dockReportPicker(host,async(id,status)=>{const gen=epoch;try{const r=await api('/api/workspace/research/read',{report_id:id});if(gen!==epoch||!host.isConnected||picker.select.value!==id)return;if(r?.report_id!==id||!/^[a-f0-9]{64}$/.test(r.evidence_sha256||''))throw Error('Saved evidence scope mismatch');if(!m.reports.includes(id)&&m.reports.length<8){m.reports.push(id);touch();showRefs();}}catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}});
 host.append(dockButton('Link saved evidence',picker.choose),refs,dockButton('Export notebook JSON',()=>dockDownload('greenbull-notebook.json',JSON.stringify({note:p.note,...m},null,2))),node('p','Private plain text · saved with workspace/project.'));showRefs();
}
function dockSheetArtifacts(host,p,l,invalidate,inputs){
 const [nameLabel,name]=dockField('Sheet name','text',p.sheet_name||'Sheet',{maxlength:'60'});name.onchange=()=>{if(name.value.trim()){p.sheet_name=name.value.trim();dockTouch();}};host.append(nameLabel);
 const pins=node('div','');let busy=false;
 function show(){pins.replaceChildren(node('p',p.sheet_pins?.length?'Pinned immutable reports; no current-data substitution':'Current stored observations'));
  for(const id of p.sheet_pins||[])pins.append(node('code',id),dockButton('Remove snapshot '+id.slice(0,8),()=>{if(busy)return;p.sheet_pins=p.sheet_pins.filter(x=>x!==id);invalidate();dockTouch();show();}));}
 const picker=dockReportPicker(host,async(id,status)=>{
  if(busy)return;busy=true;const gen=epoch,ids=[...new Set([...(p.sheet_pins||[]),id])];
  try{await api('/api/workspace/labs/sheet/snapshot',{kind:l.kind,members:l.members,cells:{},report_ids:ids});if(gen!==epoch||!host.isConnected)return;p.sheet_pins=ids;invalidate();dockTouch();show();}catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}finally{busy=false;}
 },x=>x.exchange==='OPTION_MODEL_IV'&&x.timeframe==='model_iv'||x.timeframe==='daily'&&l.members.some(m=>m.exchange===x.exchange&&m.symbol===x.symbol));
 host.append(dockButton('Pin selected snapshot',picker.choose),pins);show();
 dockSheetModelIv(host,p,l,invalidate,inputs,show);
 const csv=node('textarea',''),status=node('p','');csv.maxLength=6000;csv.setAttribute('aria-label','CSV literal values');
 const imp=dockButton('Import CSV values',async()=>{if(Object.keys(p.cells).length&&!confirm('Replace sheet cells with literal CSV?'))return;const gen=epoch,old=JSON.stringify(p.cells);imp.disabled=true;
  try{const r=await api('/api/workspace/labs/sheet/import',{csv:csv.value});if(gen!==epoch||!host.isConnected||JSON.stringify(p.cells)!==old)return;p.cells=r.cells;for(const [k,input] of Object.entries(inputs))input.value=p.cells[k]||'';invalidate();dockTouch();status.textContent='Literal CSV imported';}catch(e){if(gen===epoch&&host.isConnected)status.textContent=e.message;}finally{if(host.isConnected)imp.disabled=false;}});
 const [aLabel,a]=dockField('Fill literal from','text','A1',{maxlength:'3'}),[bLabel,b]=dockField('Fill literal through','text','A1',{maxlength:'3'});
 host.append(csv,imp,aLabel,bLabel,dockButton('Fill literal range',()=>{const x=a.value.toUpperCase(),y=b.value.toUpperCase(),v=p.cells[x];if(!inputs[x]||!inputs[y]||!v||v.startsWith('=')){status.textContent='Choose a literal source and valid rectangle';return;}if(!confirm('Replace the selected rectangle?'))return;
  for(let row=Math.min(Number(x.slice(1)),Number(y.slice(1)));row<=Math.max(Number(x.slice(1)),Number(y.slice(1)));row++)for(let col=Math.min(x.charCodeAt(0),y.charCodeAt(0));col<=Math.max(x.charCodeAt(0),y.charCodeAt(0));col++){const k=String.fromCharCode(col)+row;p.cells[k]=v;inputs[k].value=v;}invalidate();dockTouch();}),status);
}
function dockDatasetMatches(receipt,id,start,end,members){
 if(!receipt||receipt.report_id!==id||receipt.live!==false||receipt.execution_eligible!==false||
    typeof receipt.evidence_sha256!=='string'||!/^[a-f0-9]{64}$/.test(receipt.evidence_sha256)||
    !Array.isArray(receipt.rows)||receipt.rows.length<1||receipt.rows.length>12||
    !receipt.cells||typeof receipt.cells!=='object'||Array.isArray(receipt.cells))return false;
 const allowed=new Set(Array.isArray(members)?members.map(m=>m.exchange+':'+m.symbol):[]);
 let previous=null,symbol=null;
 for(const [i,row] of receipt.rows.entries()){
  const n=i+1,day=row?.day,key=receipt.cells['A'+n];
  if(typeof day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(day)||day<start||day>end||(previous!==null&&day<=previous)||
     typeof key!=='string'||!/^(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(key)||(symbol!==null&&key!==symbol)||
     !allowed.has(key)||typeof row.fetched_at!=='string'||!Number.isFinite(Date.parse(row.fetched_at))||
     receipt.cells['B'+n]!==day||receipt.cells['C'+n]!=='=GB.CLOSEAT(A'+n+',B'+n+')'||
     receipt.cells['D'+n]!=='=GB.VOLUMEAT(A'+n+',B'+n+')')return false;
  previous=day;symbol=key;
 }
 return Object.keys(receipt.cells).length===receipt.rows.length*4;
}
function dockTransfer(host,l){
 const [startLabel,start]=dockField('Dataset first observation','date',''),[endLabel,end]=dockField('Dataset last observation','date','');
 const target=node('select','');target.setAttribute('aria-label','Destination research sheet');for(const p of l.panels.filter(p=>p.tool==='sheet'))target.append(new Option(p.sheet_name||('Sheet '+p.id.slice(0,8)),p.id));
 let data=null,chartPin=null,rev=0,mapRev=0;const preview=node('div','');
 const picker=dockReportPicker(host,async(id,status)=>{const gen=epoch,rq=++rev,first=start.value,last=end.value;dockClearLinkedHighlight();mapRev++;data=null;preview.replaceChildren();try{const r=await api('/api/workspace/labs/dataset',{report_id:id,start:first,end:last});if(gen!==epoch||rq!==rev||!host.isConnected)return;if(!dockDatasetMatches(r,id,first,last,l.members)||chartPin&&(chartPin.report_id!==id||chartPin.evidence_sha256!==r.evidence_sha256||replayCanonicalJSON(chartPin.rows)!==replayCanonicalJSON(r.rows)))throw Error('Dataset evidence scope mismatch');data=r;labTable(preview,['Date','Close','Volume','Acquired'],r.rows.map(x=>[x.day,x.close,x.volume,x.fetched_at]));dockLinkedRowActions(preview,r,'daily',(i,button)=>dockHighlightMappedRow(preview,l,target,r,i,'daily',status,button,()=>data===r));status.textContent='Saved evidence '+r.evidence_sha256;}catch(e){if(gen===epoch&&rq===rev&&host.isConnected)status.textContent=e.message;}},x=>x.timeframe==='daily'&&l.members.some(m=>m.exchange===x.exchange&&m.symbol===x.symbol));
 const resetPreview=()=>{dockClearLinkedHighlight();rev++;mapRev++;data=null;preview.replaceChildren();};
 const chart=dockPinnedChartRange(host,l,picker,pin=>{resetPreview();chartPin=pin;start.value=pin.rows[0].day;end.value=pin.rows.at(-1).day;picker.status.textContent='Chart rows selected; preview exact dataset.';},()=>{chartPin=null;resetPreview();});
 start.oninput=end.oninput=()=>{chartPin=null;resetPreview();};
 picker.select.onchange=()=>{chartPin=null;chart.invalidate();resetPreview();};
 target.onchange=()=>{dockClearLinkedHighlight();mapRev++;};
 host.append(startLabel,endLabel,target,dockButton('Preview saved dataset',picker.choose),preview,dockButton('Map dataset to sheet',async()=>{const p=l.panels.find(x=>x.id===target.value&&x.tool==='sheet'),r=data;if(!p||!r){picker.status.textContent='Choose sheet and preview data';return;}if(!confirm('Replace destination sheet and pin exact saved report?'))return;const gen=epoch,rq=++mapRev,old=JSON.stringify([p.cells||{},p.sheet_pins||[]]),context=dockPanelContext(p,l),contextKey=JSON.stringify(context);
  try{const result=await api('/api/workspace/labs/sheet/snapshot',{kind:l.kind,members:context.members,cells:r.cells,report_ids:[r.report_id]});if(gen!==epoch||rq!==mapRev||!host.isConnected||r!==data||target.value!==p.id||!l.panels.includes(p)||JSON.stringify([p.cells||{},p.sheet_pins||[]])!==old||JSON.stringify(dockPanelContext(p,l))!==contextKey)return;if(result.execution_eligible!==false||result.live!==false||result.snapshot_mode!==true)throw Error('Invalid snapshot validation response');p.cells={...r.cells};p.sheet_pins=[r.report_id];dockChange();}catch(e){if(gen===epoch&&rq===mapRev&&host.isConnected)picker.status.textContent=e.message;}}));
}
function dockBranchBoard(host,l,p,controls){
 const [nameLabel,name]=dockField('Scenario branch name','text','',{maxlength:'60'}),status=node('p',''),list=node('div',''),result=node('div','');
 const shocks={},typed={},weights={},legs=[];let rev=0;let portfolioRisk=null;
 const optional=(target,key,title,min,max,step='any')=>{
  const [label,input]=dockField(title,'number','',{min:String(min),max:String(max),step});
  target[key]=input;host.append(label);
 };
 if(l.kind!=='options')for(const m of l.members){
  const k=m.exchange+':'+m.symbol;optional(shocks,k,'Shock override '+k+' (%)',-90,200);
  if(l.kind==='portfolio')optional(weights,k,'Hypothetical weight '+k,0,100);
 }
 if(l.kind==='stock'&&l.members.length===1){
  host.append(node('p','Optional equity valuation scenario: explicitly supplied EPS, PE and volume; no inferred quote.'));
  for(const [key,title,min,max] of [['eps','Baseline EPS',.000001,10000000],['pe','Baseline PE',.000001,10000000],
   ['volume','Baseline volume (units)',0,1000000000000],['earnings_shift_pct','Earnings shock (%)',-90,200],
   ['multiple_shift_pct','Valuation multiple shock (%)',-90,200],['volume_shift_pct','Volume shock (%)',-100,1000]])
   optional(typed,key,title,min,max);
 }else if(l.kind==='portfolio'){
  host.append(node('p','Optional hypothetical portfolio allocation and cash. Exact pinned synchronized correlation is descriptive; executable liquidity remains unknown.'));
  optional(typed,'cash_weight_pct','Cash weight (%)',0,100);
  optional(typed,'cash_shock_pct','Cash shock (%)',-100,200);
  portfolioRisk=dockPortfolioRiskInputs(host,l);
 }else if(l.kind==='options'){
  host.append(node('p','Optional leg overrides. Changed strike requires an explicit hypothetical entry premium; no broker contract or trade is created.'));
  for(const [i,leg] of (l.draft?.legs||[]).entries()){
   const fields={};optional(fields,'strike','Leg '+(i+1)+' hypothetical strike',.01,10000000);
   optional(fields,'quantity','Leg '+(i+1)+' hypothetical quantity',1,1000000,'1');
   optional(fields,'entry','Leg '+(i+1)+' hypothetical entry premium',0,10000000);
   legs.push(fields);
  }
 }
 const values=fields=>Object.fromEntries(Object.entries(fields).filter(([,v])=>v.value!=='').map(([k,v])=>[k,Number(v.value)]));
 // The server returns normalized numbers; JSON object key order is immaterial.
 const same=(a,b)=>a===b||(a!==null&&b!==null&&typeof a==='object'&&typeof b==='object'&&
  Array.isArray(a)===Array.isArray(b)&&Object.keys(a).length===Object.keys(b).length&&
  Object.keys(a).every(k=>Object.hasOwn(b,k)&&same(a[k],b[k])));
 function show(){list.replaceChildren();for(const [i,b] of (p.branches||[]).entries())list.append(node('p',b.name+' · '+JSON.stringify(b.assumptions)+' · '+JSON.stringify(b.shocks)),dockButton('Remove branch '+(i+1),()=>{p.branches.splice(i,1);rev++;dockTouch();result.replaceChildren();show();}));}
 host.append(nameLabel,dockButton('Add scenario branch',()=>{
  if(!name.value.trim()||(p.branches||[]).length>=6||(p.branches||[]).some(x=>x.name.toLowerCase()===name.value.trim().toLowerCase())||
   Object.values(controls).some(x=>!x.checkValidity()||x.value==='')||
   [shocks,typed,weights,...legs].some(fields=>Object.values(fields).some(x=>!x.checkValidity()))){
   status.textContent='Enter unique branch name and valid values';return;
  }
  const assumptions=values(controls),inputs=values(typed),memberWeights=values(weights);
  if(portfolioRisk){try{Object.assign(inputs,portfolioRisk());}catch(e){status.textContent=e.message;return;}}
  let memberShocks=values(shocks);
  if(l.kind==='stock'&&Object.keys(inputs).length){
   if(Object.keys(memberShocks).length){status.textContent='Use either equity inputs or individual shock override';return;}
   assumptions.equity_inputs=inputs;
  }else if(l.kind==='portfolio'&&(Object.keys(inputs).length||Object.keys(memberWeights).length)){
   assumptions.portfolio_inputs={...inputs,member_shocks:memberShocks,member_weights:memberWeights};memberShocks={};
  }else if(l.kind==='options'){
   const overrides=legs.map((fields,i)=>({leg:i+1,...values(fields)})).filter(x=>Object.keys(x).length>1);
   if(overrides.length)assumptions.option_overrides=overrides;
  }
  p.branches??=[];p.branches.push({name:name.value.trim(),assumptions,shocks:memberShocks});
  rev++;name.value='';dockTouch();result.replaceChildren();show();
 }),list,dockButton('Compare saved branches',async()=>{
  const gen=epoch,rq=++rev,body={kind:l.kind,members:l.members,draft:l.draft??null,branches:p.branches||[]},stamp=JSON.stringify(body);result.replaceChildren();
  try{const r=await api('/api/workspace/labs/scenario/board',JSON.parse(stamp));
   if(gen!==epoch||rq!==rev||!host.isConnected||JSON.stringify({kind:l.kind,members:l.members,draft:l.draft??null,branches:p.branches||[]})!==stamp)return;
   if(r?.live!==false||r.execution_eligible!==false||!Array.isArray(r.branches)||r.branches.length!==body.branches.length||r.branches.some((x,i)=>x?.live!==false||x.execution_eligible!==false||!same(x.branch,body.branches[i])||!/^[a-f0-9]{64}$/.test(x.evidence_sha256||'')))throw Error('Scenario evidence scope mismatch');
   labTable(result,['Branch','Baseline','Scenario','Difference','Receipt'],r.branches.map(x=>[x.branch.name,x.result.before_pnl??x.result.before_return_pct,x.result.after_pnl??x.result.after_return_pct,x.result.delta_pnl??x.result.delta_return_pct,x.evidence_sha256]));
   for(const x of r.branches){
    result.append(node('h4',x.branch.name),node('p',x.result.method));
    if(x.result.valuation)labTable(result,['Model field','Value'],Object.entries(x.result.valuation).map(([k,v])=>[k,v??'Unavailable']));
    if(x.result.contributions)labTable(result,['Member','Weight (%)','Shock (%)','Contribution (pp)'],x.result.contributions.map(y=>[y.instrument,y.weight_pct,y.shock_pct,y.contribution_pp]));
    if(x.result.correlation_state)result.append(node('p','Correlation: '+x.result.correlation_state));
    const riskView=node('div','');await dockPortfolioScenarioEvidence(riskView,x.result,x.branch.assumptions);if(gen!==epoch||rq!==rev||!host.isConnected||JSON.stringify({kind:l.kind,members:l.members,draft:l.draft??null,branches:p.branches||[]})!==stamp)return;result.append(riskView);
    if(x.result.waterfall)labTable(result,['Leg','Before strike','After strike','Before quantity','After quantity','P&L difference'],x.result.waterfall.map(y=>[y.leg??y.component,y.before_strike??'—',y.after_strike??'—',y.before_quantity??'—',y.after_quantity??'—',y.delta_pnl]));
   }
   result.append(dockButton('Export comparison receipts',()=>dockDownload('greenbull-scenarios.json',JSON.stringify(r,null,2))));status.textContent='Hypothetical results only';
  }catch(e){if(gen===epoch&&rq===rev&&host.isConnected){result.replaceChildren();status.textContent=e.message;}}
 }),status,result);show();
}
"""

JS = lab_portfolio_scenario_risk.JS + NOTEBOOK_SEARCH_JS + JS + PINNED_CHART_RANGE_JS + VISIBLE_WORKBOOK_JS + LINKED_HIGHLIGHTS_JS + SHEET_MODEL_IV_JS

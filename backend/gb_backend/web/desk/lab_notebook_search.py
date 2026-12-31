"""Local literal search for one authorized, already loaded notebook."""
JS = r"""
const DOCK_NOTEBOOK_SEARCH_MAX=50;
function dockNotebookFind(note,m,query){
 if(typeof query!=='string'||[...query].length>80)return {state:'query_limit',total:0,items:[]};
 const fold=text=>text.normalize('NFC').toLowerCase(),needle=fold(query.trim());
 if(!needle)return {state:'empty',total:0,items:[]};
 const hits=[];
 const add=(key,label,value,max)=>{
  if(typeof value!=='string'||[...value].length>max)throw Error('Invalid notebook text');
  if(fold(value).includes(needle))hits.push({key,label,text:value});
 };
 const array=(v,max)=>{if(!Array.isArray(v)||v.length>max)throw Error('Invalid notebook fields');return v;};
 try{
  if(!m||typeof m!=='object')throw Error('Invalid notebook');
  add('note','Research note',note,1000);
  add('title','Notebook title',m.title,80);
  array(m.tags,8).forEach((tag,i)=>add('tags','Tag '+(i+1),tag,32));
  add('hypothesis','Research hypothesis',m.hypothesis,500);
  add('decision','Decision journal',m.decision,500);
  array(m.tasks,10).forEach((task,i)=>{
   if(!task||typeof task.done!=='boolean')throw Error('Invalid checklist');
   add('task-'+i,'Checklist '+(i+1)+(task.done?' · done':' · open'),task.text,120);
  });
  array(m.blocks??[],8).forEach((block,i)=>{
   if(!block)throw Error('Invalid block');
   if(block.kind==='heading'||block.kind==='paragraph'){
    const heading=block.kind==='heading';
    add('block-'+i,(heading?'Heading ':'Paragraph ')+(i+1),block.text,heading?120:500);
   }else if(block.kind==='table'){
    const rows=array(block.rows,8);if(!rows.length)throw Error('Invalid table');
    const width=array(rows[0],4).length;if(!width)throw Error('Invalid table');
    rows.forEach((row,r)=>{
     if(array(row,4).length!==width)throw Error('Invalid table width');
     row.forEach((value,c)=>add('block-'+i+'-r-'+r+'-c-'+c,'Table '+(i+1)+' row '+(r+1)+' column '+(c+1),value,80));
    });
   }else throw Error('Invalid block kind');
  });
 }catch(_){return {state:'invalid_notebook',total:0,items:[]};}
 return {state:'ready',total:hits.length,items:hits.slice(0,DOCK_NOTEBOOK_SEARCH_MAX)};
}
function dockNotebookSearch(host,p,m){
 const gen=epoch,region=node('section',''),label=node('label','Search this notebook'),query=node('input',''),
  status=node('p','Enter text to find matching fields.'),results=node('div','');
 query.type='search';query.maxLength=80;query.setAttribute('aria-label','Search this notebook');
 label.append(query);status.setAttribute('role','status');
 region.append(node('h4','Find in notebook'),node('p','Only this loaded notebook’s authored text is searched locally; linked reports and attachments are not opened.'),label,status,results);
 host.append(region);let revision=0;
 const current=()=>gen===epoch&&host.isConnected&&region.isConnected;
 function refresh(){
  if(!current())return;
  const rev=++revision;results.replaceChildren();
  const found=dockNotebookFind(p.note,m,query.value);
  if(found.state==='empty'){status.textContent='Enter text to find matching fields.';return;}
  if(found.state==='query_limit'){status.textContent='Use up to 80 characters.';return;}
  if(found.state!=='ready'){status.textContent='Notebook unavailable for search · no partial results shown.';return;}
  status.textContent=found.total+' matching field'+(found.total===1?'':'s')+(found.total>found.items.length?' · showing first '+found.items.length:'');
  for(const item of found.items){
   const row=node('div','');
   const jump=dockButton('Go to '+item.label,()=>{
    if(!current()||revision!==rev||!row.isConnected)return;
    const target=[...host.querySelectorAll('[data-notebook-find-key]')].find(x=>x.dataset.notebookFindKey===item.key);
    if(target){target.focus();target.scrollIntoView?.({block:'nearest'});}
   });
   // Literal text nodes: never interpret notes, Markdown, HTML or formulas.
   const literal=node('p','');literal.textContent=item.text;row.append(jump,literal);results.append(row);
  }
 }
 query.oninput=refresh;
 return {refresh};
}
"""

"""Authenticated desk GB AI read-only command interface."""
AI_HTML = """
<section id="gbPanel" hidden>
<div class="gb-ai-header"><h2>GB AI</h2><button id="gbClose" type="button" aria-label="Close GB AI">Close</button></div>
<p>Green Bull AI · Hey GB</p><p id="gbContext"></p>
<p>Read-only command assistant. AI model and voice activation are not connected. No microphone access.</p>
<form id="gbForm"><label>Command<input id="gbCommand" maxlength="160" autocomplete="off" required placeholder="Hey GB research"></label><button id="gbSubmit" type="submit">Ask GB</button></form>
<div class="gb-ai-quick"><button type="button" id="gbHelp">Help</button><button type="button" id="gbResearch">Research</button><button type="button" id="gbRisk">Risk</button></div>
<div id="gbResult" role="status" aria-live="polite"></div>
</section>
"""
AI_CSS = """
#gbLauncher,#gbResearchOpen{background:#183c32;color:#a5e6cc;border-color:#367762}
#workspace.instrument-open>#gbLauncher{display:inline-block!important}
#gbPanel{background:#121d24;color:#e7f4ea;border:1px solid #367762}
.gb-ai-header{display:flex;align-items:center;justify-content:space-between;gap:12px}.gb-ai-header h2{margin:0;color:#80e2bc}
.gb-ai-quick{display:flex;gap:6px;flex-wrap:wrap}.gb-ai-quick button{font-size:13px}
#gbResult{overflow-wrap:anywhere}#gbResult p{margin:8px 0}#gbResult ul{padding-left:22px}
"""
AI_JS = r"""
let gbRevision=0;
function resetGB(){
 gbRevision++;$('gbPanel').hidden=true;$('gbForm').reset();$('gbResult').replaceChildren();$('gbContext').textContent='';$('gbSubmit').disabled=false;
}
function openGB(){
 if($('workspace').hidden)return;
 resetGB();$('gbPanel').hidden=false;
 const c=instrumentSelection;
 $('gbContext').textContent=c?'Instrument context: '+c.exchange+' '+c.symbol:'Desk context · use an exact exchange:symbol';
 $('gbCommand').value=c?'Hey GB research':'Hey GB';
 $('gbPanel').scrollIntoView({block:'start'});$('gbCommand').focus();
}
$('gbLauncher').onclick=openGB;
$('gbResearchOpen').onclick=openGB;
$('gbClose').onclick=resetGB;
for(const [id,cmd] of [['gbHelp','Hey GB help'],['gbResearch','Hey GB research'],['gbRisk','Hey GB risk']])$(id).onclick=()=>{$('gbCommand').value=cmd;$('gbForm').requestSubmit();};
$('gbCommand').oninput=()=>{gbRevision++;$('gbResult').replaceChildren();$('gbSubmit').disabled=false;};
$('gbForm').onsubmit=async e=>{
 e.preventDefault();if($('workspace').hidden||$('gbPanel').hidden)return;
 const gen=epoch,rev=++gbRevision,context=instrumentSelection?{...instrumentSelection}:null;
 $('gbSubmit').disabled=true;$('gbResult').textContent='Checking stored evidence…';
 try{
  const r=await api('/api/workspace/gb-ai/command',{command:$('gbCommand').value,context});
  if(gen!==epoch||rev!==gbRevision||$('gbPanel').hidden||JSON.stringify(context)!==JSON.stringify(instrumentSelection))return;
  if(r.brand!=='GB AI'||r.mode!=='deterministic_read_only'||r.model_connected!==false||r.voice_enabled!==false||r.live!==false||r.execution_eligible!==false)throw Error('Unexpected command response');
  const result=$('gbResult');result.replaceChildren(node('p',r.message));
  if(r.instrument)result.append(node('p',r.instrument.exchange+' '+r.instrument.symbol));
  if(r.source)result.append(node('p','Source: '+r.source+' · As of: '+(r.as_of||'Unavailable')));
  if(r.fetched_at)result.append(node('p','Fetched: '+r.fetched_at));
  if(r.evidence.length){const list=node('ul','');for(const v of r.evidence)list.append(node('li',v.label+': '+(v.value??'Unavailable')));result.append(list);}
  for(const warning of r.limitations||[])result.append(node('p',warning));
  if(r.task==='help'||r.task==='unsupported'){const list=node('ul','');for(const cmd of r.commands)list.append(node('li',cmd));result.append(list);}
 }catch(e){if(gen===epoch&&rev===gbRevision)$('gbResult').textContent=e.message;}
 finally{if(gen===epoch&&rev===gbRevision)$('gbSubmit').disabled=false;}
};
"""

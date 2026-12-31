"""Limited phone blind research UI using existing exact private receipt operations."""
HTML = """
<details id="gbPhoneBlind" hidden><summary>Blind Market Research</summary>
<p>Lock only completed historical observations, then reveal a later completed day. Both explicit actions save private evidence. Not a forecast or trade; later data is not requested until Reveal.</p>
<label>Exact instrument (NSE/BSE)<input id="gbPhoneBlindInstrument" type="text" maxlength="72" autocomplete="off" placeholder="NSE:RELIANCE"></label>
<label>Analysis cutoff (IST)<input id="gbPhoneBlindCutoff" type="date"></label>
<button id="gbPhoneBlindLock" type="button" disabled>Lock and save private evidence</button>
<p id="gbPhoneBlindBaseline" role="status"></p>
<label>Reveal through (IST)<input id="gbPhoneBlindDay" type="date" disabled></label>
<button id="gbPhoneBlindReveal" type="button" disabled>Reveal and save later evidence</button>
<p id="gbPhoneBlindResult" role="status"></p>
</details>
"""
JS = r"""
let gbPhoneBlindRev=0,gbPhoneBlindReceipt=null,gbPhoneBlindReceiptScope=null;
const gbPhoneBlindPending=new Map();
const gbPhoneBlindUUID=x=>typeof x==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x);
const gbPhoneBlindSHA=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
const gbPhoneBlindSame=(a,b)=>!!a&&!!b&&a.exchange===b.exchange&&a.symbol===b.symbol;
function gbPhoneBlindToday(){
 const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(x=>[x.type,x.value]));
 return parts.year+'-'+parts.month+'-'+parts.day;
}
function gbPhoneBlindCompleted(day){
 if(typeof day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(day)||day<'0001-01-01'||day>=gbPhoneBlindToday())return false;
 const ms=Date.parse(day+'T00:00:00Z');
 return Number.isFinite(ms)&&new Date(ms).toISOString().slice(0,10)===day;
}
function gbPhoneBlindWindow(cutoff,day){
 return gbPhoneBlindCompleted(cutoff)&&gbPhoneBlindCompleted(day)&&day>cutoff&&
  Date.parse(day+'T00:00:00Z')-Date.parse(cutoff+'T00:00:00Z')<=90*86400000;
}
function gbPhoneBlindMember(raw){
 if(typeof raw!=='string'||raw.length>72)return null;
 const exact=raw.trim().toUpperCase(),scope=gbCommandScope({command:'research '+exact,context:null});
 return scope.task==='research'&&scope.instrument&&exact===scope.instrument.exchange+':'+scope.instrument.symbol?
  {exchange:scope.instrument.exchange,symbol:scope.instrument.symbol}:null;
}
function gbPhoneBlindEvidence(r,member,cutoff){
 if(!r||r.task!=='research'||r.brand!=='GB AI'||r.mode!=='deterministic_read_only'||
    r.model_connected!==false||r.voice_enabled!==false||r.live!==false||r.execution_eligible!==false||
    !gbPhoneBlindSame(r.instrument,member)||r.through_day!==cutoff||
    !gbPhoneBlindCompleted(r.as_of)||r.as_of>cutoff||typeof r.source!=='string'||!/^[a-z][a-z0-9_-]{0,79}$/i.test(r.source)||
    !gbPhoneBlindUUID(r.receipt_id)||!gbPhoneBlindSHA(r.evidence_sha256)||!Array.isArray(r.evidence)||r.evidence.length>50)
  throw Error('Blind research receipt scope was not verified');
 const closes=r.evidence.filter(x=>x?.label==='Stored close'),v=closes[0]?.value;
 if(closes.length!==1||typeof v!=='string'||!/^\d{1,18}(?:\.\d{1,18})?$/.test(v)||!/[1-9]/.test(v))
  throw Error('No verified stored close for that date');
 const [whole,frac='']=v.split('.');
 const rule=r.rule_analysis;
 if(rule&&(rule.as_of!==r.as_of||!['long','cash'].includes(rule.signal)))throw Error('Historical rule scope mismatch');
 return Object.freeze({member:Object.freeze({...member}),cutoff,day:r.as_of,source:r.source,close:v,
  integer:BigInt(whole+frac.padEnd(18,'0')),rule:rule?.signal??null,receipt:r.receipt_id,digest:r.evidence_sha256});
}
function gbPhoneBlindRevealEvidence(r,baseline,day){
 if(!baseline||!gbPhoneBlindWindow(baseline.cutoff,day))throw Error('Choose a completed reveal day within 90 days after lock');
 const later=gbPhoneBlindEvidence(r,baseline.member,day);
 if(later.day<=baseline.cutoff||later.source!==baseline.source||later.receipt!==baseline.receipt||
    r.baseline_sha256!==baseline.digest)throw Error('Reveal did not match the locked evidence');
 return {...later,direction:later.integer>baseline.integer?'higher':later.integer<baseline.integer?'lower':'unchanged'};
}
function gbPhoneBlindActive(){
 const details=gbChatEl('gbPhoneBlind');
 return managedBuilder&&!!gbChatOwner()&&!gbChatPanel.hidden&&!details.hidden&&details.open;
}
function gbPhoneBlindClear(){
 gbPhoneBlindRev++;gbPhoneBlindReceipt=null;gbPhoneBlindReceiptScope=null;gbChatEl('gbPhoneBlindDay').value='';
 gbChatEl('gbPhoneBlindBaseline').textContent='';gbChatEl('gbPhoneBlindResult').textContent='';
 gbPhoneBlindRefresh();
}
function gbPhoneBlindReset(){
 const details=gbChatEl('gbPhoneBlind');
 gbChatEl('gbPhoneBlindInstrument').value='';gbChatEl('gbPhoneBlindCutoff').value='';
 details.open=false;gbPhoneBlindClear();
}
function gbPhoneBlindRefresh(){
 const details=gbChatEl('gbPhoneBlind'),owner=gbChatOwner();
 details.hidden=!managedBuilder||!owner;
 const active=gbPhoneBlindActive(),busy=gbPhoneBlindPending.has(owner),
  member=gbPhoneBlindMember(gbChatEl('gbPhoneBlindInstrument').value),cutoff=gbChatEl('gbPhoneBlindCutoff').value;
 const bound=gbPhoneBlindReceiptScope;
 if(gbPhoneBlindReceipt&&(!bound||bound.owner!==owner||bound.gen!==epoch||bound.account!==scopeRevision||!gbPhoneBlindSame(member,gbPhoneBlindReceipt.member)||cutoff!==gbPhoneBlindReceipt.cutoff)){
  gbPhoneBlindRev++;gbPhoneBlindReceipt=null;gbPhoneBlindReceiptScope=null;gbChatEl('gbPhoneBlindDay').value='';
  gbChatEl('gbPhoneBlindBaseline').textContent='';gbChatEl('gbPhoneBlindResult').textContent='';
 }
 const day=gbChatEl('gbPhoneBlindDay').value;
 gbChatEl('gbPhoneBlindLock').disabled=!active||busy||!member||!gbPhoneBlindCompleted(cutoff);
 gbChatEl('gbPhoneBlindDay').disabled=!active||!gbPhoneBlindReceipt;
 gbChatEl('gbPhoneBlindReveal').disabled=!active||busy||!gbPhoneBlindReceipt||!gbPhoneBlindWindow(gbPhoneBlindReceipt.cutoff,day);
}
function gbPhoneBlindScope(member,cutoff,day=null){
 return {owner:gbChatOwner(),gen:epoch,account:scopeRevision,rev:gbPhoneBlindRev,member,cutoff,day};
}
function gbPhoneBlindCurrent(s){
 return gbPhoneBlindActive()&&s.owner===gbChatOwner()&&s.gen===epoch&&s.account===scopeRevision&&s.rev===gbPhoneBlindRev&&
  gbPhoneBlindSame(s.member,gbPhoneBlindMember(gbChatEl('gbPhoneBlindInstrument').value))&&s.cutoff===gbChatEl('gbPhoneBlindCutoff').value&&
  (s.day===null||s.day===gbChatEl('gbPhoneBlindDay').value);
}
async function gbPhoneBlindLock(){
 if(!gbPhoneBlindActive()||gbPhoneBlindPending.has(gbChatOwner()))return;
 const member=gbPhoneBlindMember(gbChatEl('gbPhoneBlindInstrument').value),cutoff=gbChatEl('gbPhoneBlindCutoff').value;
 if(!member||!gbPhoneBlindCompleted(cutoff))return;
 gbPhoneBlindClear();const scope=gbPhoneBlindScope(member,cutoff),out=gbChatEl('gbPhoneBlindBaseline');
 gbPhoneBlindPending.set(scope.owner,scope);gbPhoneBlindRefresh();out.textContent='Locking exact historical evidence…';
 try{
  const r=await api('/api/workspace/gb-ai/blind-lock',{context:member,through_day:cutoff});
  if(!gbPhoneBlindCurrent(scope))return;
  const b=gbPhoneBlindEvidence(r,member,cutoff);gbPhoneBlindReceipt=b;gbPhoneBlindReceiptScope=scope;
  const model=r.blind_calibration;
  const modelState=model?.version==='blind_prior_signed_return_frequency_v1'&&model.cutoff===cutoff&&model.baseline_sha256===b.digest&&
   ['ready','abstained'].includes(model.state)&&Number.isSafeInteger(model.training_count)&&model.training_count>=0?
   ' · Historical calibration '+model.state+' · training observations '+model.training_count:'';
  out.textContent=member.exchange+':'+member.symbol+' · locked through '+cutoff+' · stored close '+b.close+' ('+b.day+') · '+b.source+
   ' · '+(b.rule?'Historical rule '+b.rule:'Historical rule unavailable')+' · SHA-256 '+b.digest+modelState+' · Later data not requested.';
 }catch(e){if(gbPhoneBlindCurrent(scope))out.textContent=e.message;}
 finally{
  if(gbPhoneBlindPending.get(scope.owner)===scope)gbPhoneBlindPending.delete(scope.owner);
  gbPhoneBlindRefresh();
 }
}
async function gbPhoneBlindReveal(){
 gbPhoneBlindRefresh();const baseline=gbPhoneBlindReceipt,day=gbChatEl('gbPhoneBlindDay').value;
 if(!gbPhoneBlindActive()||gbPhoneBlindPending.has(gbChatOwner())||!baseline||!gbPhoneBlindWindow(baseline.cutoff,day))return;
 gbPhoneBlindRev++;const scope=gbPhoneBlindScope(baseline.member,baseline.cutoff,day),out=gbChatEl('gbPhoneBlindResult');
 gbPhoneBlindPending.set(scope.owner,scope);gbPhoneBlindRefresh();out.textContent='Reading later completed observation…';
 try{
  const r=await api('/api/workspace/gb-ai/blind-reveal',{receipt_id:baseline.receipt,through_day:day});
  if(!gbPhoneBlindCurrent(scope)||gbPhoneBlindReceipt!==baseline)return;
  const later=gbPhoneBlindRevealEvidence(r,baseline,day);
  out.textContent='Revealed through '+day+' · stored close '+later.close+' ('+later.day+') · '+later.direction+' than locked '+baseline.close+
   ' · '+later.source+' · SHA-256 '+later.digest+'. Retrospective evidence only, not an executable quote or forecast.';
 }catch(e){if(gbPhoneBlindCurrent(scope))out.textContent=e.message;}
 finally{
  if(gbPhoneBlindPending.get(scope.owner)===scope)gbPhoneBlindPending.delete(scope.owner);
  gbPhoneBlindRefresh();
 }
}
function gbWirePhoneBlind(){
 const details=gbChatEl('gbPhoneBlind');
 details.ontoggle=()=>{if(!details.open)gbPhoneBlindClear();else gbPhoneBlindRefresh();};
 for(const id of ['gbPhoneBlindInstrument','gbPhoneBlindCutoff'])gbChatEl(id).oninput=gbPhoneBlindClear;
 gbChatEl('gbPhoneBlindDay').oninput=()=>{gbPhoneBlindRev++;gbChatEl('gbPhoneBlindResult').textContent='';gbPhoneBlindRefresh();};
 gbChatEl('gbPhoneBlindLock').onclick=gbPhoneBlindLock;
 gbChatEl('gbPhoneBlindReveal').onclick=gbPhoneBlindReveal;
}
"""
